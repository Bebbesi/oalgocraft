#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Piece Jigsaw Colossal Boss Mega-Arena Generator (Wave 2 — lc2-str-boss-1).

Builds 2 unforgettable, combat-playable Colossal Boss Mega-Arenas:
  1. latexcraft:v3_boss_arena_caldera_crucible  (69 x 32 x 69, 9 Jigsaw pieces <= 27x32x27)
     - Dedicated arena for Giant Boss #1: The Obsidian Latex Leviathan (latexcraft:v3_obsidian_leviathan)
     - Exact summon altar: latexcraft:v3_leviathan_summon_altar at global (0, 8, 0) / core local (13, 8, 13)
     - Colossal open-sky circular obsidian-latex caldera amphitheater with 43x43 unobstructed inner fighting
       floor, 4 tactical volcanic cover monoliths, 8 cascading black molten-latex waterfalls pouring into
       curbed obsidian colonnade catch basins, 8 towering emissive needle spires (to Y=31), elevated
       scorched-chrome catwalk galleries with twin stairs, continuous v3_struct_arena_sealed_trim perimeter,
       deep Y=0..5 volcanic crater foundation skirt, monumental 11-wide South Grand Portal, and North Obsidian
       Crucible Treasure Sanctum.
     - Routed to 8 volcanic caldera / spire biomes.

  2. latexcraft:v3_boss_arena_fanatic_basilica  (69 x 32 x 75, 9 Jigsaw pieces <= 27x32x27)
     - Dedicated arena for Giant Boss #2: Arch-Zealot High Inquisitor of Latex (latexcraft:v3_arch_inquisitor)
     - Exact summon altar: latexcraft:v3_inquisitor_summon_altar at global (0, 8, 0) / crossing local (13, 8, 13)
     - Monumental vaulted gothic fanatic grand sanctum with 44x48+ unobstructed cruciform combat hall,
       soaring 9x9 stained-latex rose windows on all 4 cardinal facades, towering crimson braziers on carved
       pedestals, high-vaulted suspended chain-censers & bone-rubber chandeliers (clear above combat height),
       carved fanatic relief friezes, velvet ritual processional aisles, exterior flying buttresses & twin
       Y=31 bell-spires, continuous v3_struct_arena_sealed_trim perimeter, deep Y=0..5 temple plinth skirt,
       monumental 11-wide South Gothic Grand Portal, and North High-Choir Reliquary Treasure Sanctum.
     - Routed to 6 fanatic cathedral / crystalline biomes.

Also generates:
  - 18 MC 26.4 native .nbt templates (DataVersion=5136, strictly lowercase id/properties, mtime=0 gzip)
  - 18 template_pool JSONs
  - 2 worldgen/structure JSONs
  - 1 worldgen/structure_set/v3_boss_arenas_1.json (spacing=104, separation=54, unique salt=1914702311)
  - 2 exclusive tags/worldgen/biome/has_structure/*.json biome routing tags
  - 4 strict MC 26.4 chest loot tables (singular modifier, random_sequence, zero duplicates, Age 9+ endgame)
  - 1 V3 fragment tools/v3_fragments/lc2_str_boss_1.json (#latexcraft:v3_boss_arenas + biome tags + EN/IT lang)

Runs an automatic self-audit before exiting:
  - Palette validation against live assets/latexcraft/blockstates + vanilla MC 26.4 + Wave 2 summon altars
  - Per-piece 6-neighbor BFS connectivity from Y=0 foundation skirt (0 floating blocks per piece)
  - Full 4-rotation (0/90/180/270) MC 26.4 Jigsaw assembly simulation (9/9 pieces, 0 bounding-box overlaps)
  - Wall-block auto-connection & non-full floor support verification
  - Loot table MC 26.4 schema + item ID verification + global salt uniqueness check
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

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
MOD_ROOT = SCRIPT_DIR.parent
REPO_ROOT = MOD_ROOT.parents[2]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / "latexcraft"
ASSETS_ROOT = RES_ROOT / "assets" / "latexcraft"

DATA_VERSION = 5136  # Minecraft 26.4 native world_version
STRUCTURE_SET_SALT = 1914702311  # Globally unique 32-bit positive salt

CALDERA_ID = "v3_boss_arena_caldera_crucible"
BASILICA_ID = "v3_boss_arena_fanatic_basilica"

CALDERA_ALTAR = "latexcraft:v3_leviathan_summon_altar"
BASILICA_ALTAR = "latexcraft:v3_inquisitor_summon_altar"

WAVE2_SUMMON_ALTARS = {CALDERA_ALTAR, BASILICA_ALTAR}

CALDERA_BIOMES = [
    "latexcraft:obsidian_spire_highlands",
    "latexcraft:v3_volc_black_lava_cascade_chasm",
    "latexcraft:v3_volc_emissive_needle_badlands",
    "latexcraft:v3_volc_magma_vein_pillars",
    "latexcraft:v3_volc_molten_latex_caldera",
    "latexcraft:v3_volc_obsidian_spire_wastes",
    "latexcraft:v3_volc_shattered_gloss_monoliths",
    "latexcraft:v3_volc_sulfur_vent_basin",
]

BASILICA_BIOMES = [
    "latexcraft:crimson_resin_grottos",
    "latexcraft:v3_crys_alabaster_rubber_terraces",
    "latexcraft:v3_crys_cinnabar_crystal_steppe",
    "latexcraft:v3_crys_fanatic_cathedral_wastes",
    "latexcraft:v3_crys_sovereign_crown_plateau",
    "latexcraft:v3_crys_violet_resonant_dunes",
]

# ---------------------------------------------------------------------------
# Deterministic Big-Endian Binary NBT Encoder (MC 26.4 Native)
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


def write_json_clean(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(rendered.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Block Constants & Metadata
# ---------------------------------------------------------------------------

AIR = "minecraft:air"

# V3 Structural Suite — Volcanic Caldera & Boss Arena
S_OBS_BRICK = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
S_OBS_STAIR = "latexcraft:v3_struct_obsidian_fortress_stairs"
S_OBS_SLAB = "latexcraft:v3_struct_obsidian_fortress_slab"
S_OBS_WALL = "latexcraft:v3_struct_obsidian_fortress_wall"
S_MOLTEN_BRICK = "latexcraft:v3_struct_molten_veined_basalt_brick"
S_GRATING = "latexcraft:v3_struct_scorched_chrome_grating"
S_RUNE_TILE = "latexcraft:v3_struct_crimson_rune_tile"
S_SEALED_TRIM = "latexcraft:v3_struct_arena_sealed_trim"
S_CALDERA_PILLAR = "latexcraft:v3_struct_caldera_arena_pillar"
S_HAZARD_GIRDER = "latexcraft:v3_struct_hazard_steel_girder"

# V3 Structural Suite — Vulcanized Temple Masonry (Fanatic Basilica)
S_ASHLAR = "latexcraft:v3_struct_vulcanized_ashlar_bricks"
S_ASHLAR_STAIR = "latexcraft:v3_struct_vulcanized_ashlar_stairs"
S_ASHLAR_SLAB = "latexcraft:v3_struct_vulcanized_ashlar_slab"
S_ASHLAR_WALL = "latexcraft:v3_struct_vulcanized_ashlar_wall"
S_MONOLITH = "latexcraft:v3_struct_temple_monolith_block"
S_MONOLITH_STAIR = "latexcraft:v3_struct_temple_monolith_stairs"
S_MONOLITH_SLAB = "latexcraft:v3_struct_temple_monolith_slab"
S_MONOLITH_WALL = "latexcraft:v3_struct_temple_monolith_wall"
S_RELIEF = "latexcraft:v3_struct_carved_fanatic_relief_bricks"
S_WEATHERED = "latexcraft:v3_struct_weathered_temple_bricks"
S_CRACKED = "latexcraft:v3_struct_cracked_temple_bricks"
S_MOLTEN_GROUT = "latexcraft:v3_struct_molten_grouted_temple_bricks"
S_FLUTED_COL = "latexcraft:v3_struct_fluted_temple_column"
S_GOTHIC_TRIM = "latexcraft:v3_struct_gothic_arch_trim"
S_KEYSTONE = "latexcraft:v3_struct_chiseled_sovereign_keystone"
S_FLAGSTONE = "latexcraft:v3_struct_temple_flagstone_paving"

# V3 Fluid
F_MOLTEN_LATEX = "latexcraft:molten_latex_block"

# V3 Geology & Spires
G_ROUGH_VULC = "latexcraft:v3_geo_rock_rough_vulcanized"
G_FRAC_BASALT = "latexcraft:v3_geo_rock_fractured_basalt"
G_BASALT_RUBBER = "latexcraft:v3_geo_rock_basalt_rubber"
G_MOLTEN_ROCK = "latexcraft:v3_geo_rock_molten_veined"
G_EMISSIVE_CRACK = "latexcraft:v3_geo_rock_emissive_cracked"
G_GLOSS_OBS = "latexcraft:v3_geo_rock_gloss_polished"
G_SPIRE_BASE = "latexcraft:v3_geo_spire_vulcanized_base"
G_SPIRE_SHAFT = "latexcraft:v3_geo_spire_vulcanized_shaft"
G_SPIRE_VEIN_SHAFT = "latexcraft:v3_geo_spire_emissive_vein_shaft"
G_SPIRE_MOLTEN_SPIKE = "latexcraft:v3_geo_spire_molten_vein_spike"
G_SPIRE_NEEDLE = "latexcraft:v3_geo_spire_emissive_obsidian_needle"
G_SPIRE_PINNACLE = "latexcraft:v3_geo_spire_crystal_crowned_pinnacle"
G_THERMAL_VENT = "latexcraft:v3_geo_spire_thermal_chimney_vent"
G_VULC_CORE = "latexcraft:v3_geo_gem_vulcanite_budding_core"
G_VULC_CLUSTER_L = "latexcraft:v3_geo_gem_vulcanite_cluster_large"
G_CINN_CORE = "latexcraft:v3_geo_gem_cinnabar_budding_core"
G_CINN_CLUSTER_L = "latexcraft:v3_geo_gem_cinnabar_cluster_large"

# V3 Decor Props
D_BRAZIER_CRIMSON = "latexcraft:v3_decor_obsidian_brazier_crimson"
D_BRAZIER_BLACK = "latexcraft:v3_decor_obsidian_brazier_black"
D_BANNER_TOTEM = "latexcraft:v3_decor_fanatic_banner_totem"
D_RUNE_PEDESTAL = "latexcraft:v3_decor_emissive_rune_pedestal"
D_CHAIN_CENSER = "latexcraft:v3_decor_chain_censer"
D_ROSE_WINDOW = "latexcraft:v3_decor_rose_window"
D_EFFIGY_STATUE = "latexcraft:v3_decor_fanatic_effigy_statue"
D_OFFERING_BASIN = "latexcraft:v3_decor_ritual_offering_basin"
D_CONDUIT_OBELISK = "latexcraft:v3_decor_conduit_obelisk"
D_SCONCE_MOLTEN = "latexcraft:v3_decor_wall_sconce_molten"
D_CAGE_LANTERN = "latexcraft:v3_decor_suspended_cage_lantern"
D_LECTERN = "latexcraft:v3_decor_ornate_temple_lectern"
D_VELVET_CARPET = "latexcraft:v3_decor_velvet_altar_carpet"
D_CRUCIBLE_VAT = "latexcraft:v3_decor_molten_crucible_vat"
D_SEAL_MONOLITH = "latexcraft:v3_decor_ancient_seal_monolith"
D_TROPHY_PLINTH = "latexcraft:v3_decor_boss_trophy_plinth"
D_BONE_CHANDELIER = "latexcraft:v3_decor_bone_rubber_chandelier"
D_LOCKBOX = "latexcraft:v3_decor_cracked_vault_lockbox"
D_RESONANCE_BELL = "latexcraft:v3_decor_crystal_resonance_bell"

# Vanilla MC 26.4 blocks
V_CHAIN = "minecraft:iron_chain"
V_CHEST = "minecraft:chest"
V_JIGSAW = "minecraft:jigsaw"
V_RED_GLASS = "minecraft:red_stained_glass"
V_PURPLE_GLASS = "minecraft:purple_stained_glass"
V_MAGENTA_GLASS = "minecraft:magenta_stained_glass"
V_BLACK_GLASS = "minecraft:black_stained_glass"

WALL_IDS = {S_OBS_WALL, S_ASHLAR_WALL, S_MONOLITH_WALL}
GLASS_IDS = {V_RED_GLASS, V_PURPLE_GLASS, V_MAGENTA_GLASS, V_BLACK_GLASS}

NON_FULL_WALL_NEIGHBORS = {
    AIR,
    F_MOLTEN_LATEX,
    V_CHAIN,
    V_CHEST,
    V_JIGSAW,
    S_GRATING,
    D_BRAZIER_CRIMSON,
    D_BRAZIER_BLACK,
    D_BANNER_TOTEM,
    D_RUNE_PEDESTAL,
    D_CHAIN_CENSER,
    D_ROSE_WINDOW,
    D_EFFIGY_STATUE,
    D_OFFERING_BASIN,
    D_CONDUIT_OBELISK,
    D_SCONCE_MOLTEN,
    D_CAGE_LANTERN,
    D_LECTERN,
    D_VELVET_CARPET,
    D_CRUCIBLE_VAT,
    D_SEAL_MONOLITH,
    D_TROPHY_PLINTH,
    D_BONE_CHANDELIER,
    D_LOCKBOX,
    D_RESONANCE_BELL,
    G_SPIRE_BASE,
    G_SPIRE_SHAFT,
    G_SPIRE_VEIN_SHAFT,
    G_SPIRE_MOLTEN_SPIKE,
    G_SPIRE_NEEDLE,
    G_SPIRE_PINNACLE,
    G_THERMAL_VENT,
    G_VULC_CLUSTER_L,
    G_CINN_CLUSTER_L,
    CALDERA_ALTAR,
    BASILICA_ALTAR,
}

# Exact allowed property sets for runtime validation inside generator
VALID_VANILLA_BLOCKS = {
    AIR,
    V_CHAIN,
    V_CHEST,
    V_JIGSAW,
    V_RED_GLASS,
    V_PURPLE_GLASS,
    V_MAGENTA_GLASS,
    V_BLACK_GLASS,
}

DIR_DELTA = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
}
OPPOSITE_DIR = {"north": "south", "south": "north", "east": "west", "west": "east"}
CW_DIR = {"north": "east", "east": "south", "south": "west", "west": "north"}


# ---------------------------------------------------------------------------
# Global Voxel Canvas -> 9-Piece Seamless Jigsaw Slicer
# ---------------------------------------------------------------------------


class GlobalArenaCanvas:
    """Global 3D voxel canvas allowing seamless sculptural design across a 3x3 Jigsaw assembly."""

    def __init__(self, name: str, x_min: int, x_max: int, sy: int, z_min: int, z_max: int) -> None:
        self.name = name
        self.x_min = x_min
        self.x_max = x_max
        self.sy = sy
        self.z_min = z_min
        self.z_max = z_max
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return self.x_min <= x <= self.x_max and 0 <= y < self.sy and self.z_min <= z <= self.z_max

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

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str], dict[str, NbtTag] | None] | None:
        return self.grid.get((x, y, z))

    def get_id(self, x: int, y: int, z: int) -> str:
        e = self.grid.get((x, y, z))
        return e[0] if e else AIR

    def clear(self, x: int, y: int, z: int) -> None:
        if self.in_bounds(x, y, z):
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

    def clear_box(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.clear(x, y, z)

    def pillar(self, x: int, y0: int, y1: int, z: int, block_id: str) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, z, block_id, {"axis": "y"})

    def beam_x(self, x0: int, x1: int, y: int, z: int, block_id: str) -> None:
        for x in range(min(x0, x1), max(x0, x1) + 1):
            self.set(x, y, z, block_id, {"axis": "x"})

    def beam_z(self, x: int, y: int, z0: int, z1: int, block_id: str) -> None:
        for z in range(min(z0, z1), max(z0, z1) + 1):
            self.set(x, y, z, block_id, {"axis": "z"})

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

    def wall(self, x: int, y: int, z: int, block_id: str) -> None:
        # Connections auto-computed in finalize_walls()
        self.set(
            x,
            y,
            z,
            block_id,
            {"east": "none", "north": "none", "south": "none", "up": "true", "waterlogged": "false", "west": "none"},
        )

    def sealed_trim(self, x: int, y: int, z: int, sealed: bool = False) -> None:
        # Starts unsealed (sealed=false) so summoning the boss via the central altar dramatically
        # ignites the entire arena perimeter to sealed=true (light 10) until boss defeat unseals it!
        self.set(x, y, z, S_SEALED_TRIM, {"sealed": "true" if sealed else "false"})

    def grating(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, S_GRATING, {"waterlogged": "false"})

    def molten(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, F_MOLTEN_LATEX, {"level": "0"})

    def decor(self, x: int, y: int, z: int, block_id: str, facing: str = "north", mode: int = 1) -> None:
        self.set(x, y, z, block_id, {"facing": facing, "mode": str(mode), "waterlogged": "false"})

    def spire_block(self, x: int, y: int, z: int, block_id: str) -> None:
        self.set(x, y, z, block_id, {"latex_fluid": "none", "waterlogged": "false"})

    def needle(self, x: int, y: int, z: int, hanging: bool = False) -> None:
        self.set(
            x,
            y,
            z,
            G_SPIRE_NEEDLE,
            {"hanging": "true" if hanging else "false", "latex_fluid": "none", "waterlogged": "false"},
        )

    def gem_cluster(self, x: int, y: int, z: int, block_id: str, facing: str = "up") -> None:
        self.set(x, y, z, block_id, {"facing": facing, "latex_fluid": "none", "waterlogged": "false"})

    def chain(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, V_CHAIN, {"axis": "y", "waterlogged": "false"})

    def chest(self, x: int, y: int, z: int, facing: str, loot_table: str) -> None:
        be = {"id": nbt_str("minecraft:chest"), "LootTable": nbt_str(loot_table)}
        self.set(x, y, z, V_CHEST, {"facing": facing, "type": "single", "waterlogged": "false"}, be)

    def summon_altar(self, x: int, y: int, z: int, block_id: str, facing: str = "south") -> None:
        # Matches exact LeviathanSummonAltarBlock & InquisitorSummonAltarBlock state definition
        # (FACING + WATERLOGGED), facing south toward the grand entrance portal!
        self.set(x, y, z, block_id, {"facing": facing, "waterlogged": "false"}, None)

    def finalize_walls(self) -> None:
        """Auto-computes accurate Minecraft WallBlock east/north/south/west/up connections."""
        wall_coords = [pos for pos, (bid, _, _) in self.grid.items() if bid in WALL_IDS]
        for x, y, z in wall_coords:
            bid, _, be = self.grid[(x, y, z)]
            above = self.get_id(x, y + 1, z)
            above_solid = above not in NON_FULL_WALL_NEIGHBORS and not above.endswith("_slab") and not above.endswith("_stairs")
            conn: dict[str, str] = {}
            for dname, (dx, dy, dz) in DIR_DELTA.items():
                nid = self.get_id(x + dx, y, z + dz)
                if nid in WALL_IDS or (
                    nid not in NON_FULL_WALL_NEIGHBORS
                    and not nid.endswith("_slab")
                    and not nid.endswith("_stairs")
                    and nid not in GLASS_IDS
                ):
                    conn[dname] = "tall" if above_solid else "low"
                else:
                    conn[dname] = "none"
            straight_ns = conn["north"] != "none" and conn["south"] != "none" and conn["east"] == "none" and conn["west"] == "none"
            straight_ew = conn["east"] != "none" and conn["west"] != "none" and conn["north"] == "none" and conn["south"] == "none"
            up_post = "true" if (above_solid or not (straight_ns or straight_ew)) else "false"
            self.grid[(x, y, z)] = (
                bid,
                {
                    "east": conn["east"],
                    "north": conn["north"],
                    "south": conn["south"],
                    "up": up_post,
                    "waterlogged": "false",
                    "west": conn["west"],
                },
                be,
            )


def _piece_to_nbt_bytes(
    piece_name: str,
    sx: int,
    sy: int,
    sz: int,
    local_blocks: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]],
) -> bytes:
    """Encodes a single <=32x32x32 local piece to deterministic MC 26.4 native GZIP NBT."""
    assert 1 <= sx <= 32 and 1 <= sy <= 32 and 1 <= sz <= 32, f"{piece_name}: dim ({sx},{sy},{sz}) > 32!"
    palette_map: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
    palette_tags: list[NbtTag] = []

    def get_state_idx(bid: str, props: dict[str, str]) -> int:
        key = (bid, tuple(sorted(props.items())))
        idx = palette_map.get(key)
        if idx is None:
            idx = len(palette_tags)
            palette_map[key] = idx
            entry: dict[str, NbtTag] = {"id": nbt_str(bid)}
            if props:
                entry["properties"] = nbt_compound({k: nbt_str(v) for k, v in sorted(props.items())})
            palette_tags.append(nbt_compound(entry))
        return idx

    # Ensure minecraft:air is palette[0] for crisp canonical ordering
    get_state_idx(AIR, {})

    block_tags: list[NbtTag] = []
    # Only emit non-air blocks + explicit air only where needed (interior carved air to clear terrain!).
    # IMPORTANT: Emit explicit minecraft:air inside the piece's carved structure envelope so surface
    # terrain never bleeds into the fighting floor or cathedral hall, while leaving exterior sky air
    # omitted? Better yet: emit ALL blocks in local_blocks (we populate carved interior air explicitly!).
    for (x, y, z) in sorted(local_blocks.keys(), key=lambda p: (p[1], p[2], p[0])):
        bid, props, be_nbt = local_blocks[(x, y, z)]
        st = get_state_idx(bid, props)
        bmap: dict[str, NbtTag] = {
            "pos": nbt_list(TAG_INT, [nbt_int(x), nbt_int(y), nbt_int(z)]),
            "state": nbt_int(st),
        }
        if be_nbt is not None:
            bmap["nbt"] = nbt_compound(be_nbt)
        block_tags.append(nbt_compound(bmap))

    root = {
        "DataVersion": nbt_int(DATA_VERSION),
        "size": nbt_list(TAG_INT, [nbt_int(sx), nbt_int(sy), nbt_int(sz)]),
        "palette": nbt_list(TAG_COMPOUND, palette_tags),
        "blocks": nbt_list(TAG_COMPOUND, block_tags),
        "entities": nbt_list(TAG_COMPOUND, []),
    }
    return gzip_deterministic(encode_nbt_root(root))


# ---------------------------------------------------------------------------
# Reusable Architectural Helpers
# ---------------------------------------------------------------------------


def build_tapered_volcanic_spire(
    c: GlobalArenaCanvas,
    cx: int,
    cz: int,
    y_base: int,
    y_top: int,
    base_radius: float = 3.2,
) -> None:
    """Builds a dramatic jagged obsidian-latex spire crowned with emissive obsidian needles."""
    h = max(4, y_top - y_base)
    for y in range(y_base, y_top + 1):
        t = (y - y_base) / float(h)
        r = max(0.0, base_radius * (1.0 - t * 0.92))
        if y == y_top:
            c.needle(cx, y, cz, hanging=False)
            continue
        if y == y_top - 1:
            c.spire_block(cx, y, cz, G_SPIRE_MOLTEN_SPIKE)
            continue
        if y == y_top - 2:
            c.spire_block(cx, y, cz, G_SPIRE_VEIN_SHAFT)
            continue
        if y == y_top - 3:
            c.spire_block(cx, y, cz, G_SPIRE_BASE)
            continue

        ir = int(math.ceil(r))
        for dz in range(-ir, ir + 1):
            for dx in range(-ir, ir + 1):
                dist = math.hypot(dx, dz)
                if dist <= r + 0.15:
                    if dist >= r - 0.7 and (abs(dx) + abs(dz) + y) % 3 == 0:
                        bid = G_EMISSIVE_CRACK
                    elif (dx == 0 or dz == 0) and t > 0.35:
                        bid = S_MOLTEN_BRICK
                    else:
                        bid = S_OBS_BRICK
                    c.set(cx + dx, y, cz + dz, bid)

        # Flanking miniature needle tips around mid-upper spire shoulders
        if y == y_base + int(h * 0.45):
            for dx, dz in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                if c.get_id(cx + dx, y - 1, cz + dz) != AIR:
                    c.spire_block(cx + dx, y, cz + dz, G_SPIRE_VEIN_SHAFT)
                    if y + 1 < y_top:
                        c.needle(cx + dx, y + 1, cz + dz, hanging=False)


def build_gothic_pinnacle_spire(
    c: GlobalArenaCanvas,
    cx: int,
    cz: int,
    y_base: int,
    y_top: int,
    with_bell: bool = False,
) -> None:
    """Builds a soaring gothic cathedral turret spire with arched belfry & crystal pinnacle."""
    for y in range(y_base, y_top - 4):
        for dz in range(-2, 3):
            for dx in range(-2, 3):
                is_corner = abs(dx) == 2 and abs(dz) == 2
                is_edge = abs(dx) == 2 or abs(dz) == 2
                if is_corner:
                    c.pillar(cx + dx, y, y, cz + dz, S_FLUTED_COL)
                elif is_edge:
                    # Open belfry lancets near upper shaft
                    if with_bell and y_top - 10 <= y <= y_top - 6 and (dx == 0 or dz == 0):
                        c.clear(cx + dx, y, cz + dz)
                    elif y == y_base or y == y_top - 5:
                        c.set(cx + dx, y, cz + dz, S_GOTHIC_TRIM)
                    elif y % 4 == 0:
                        c.set(cx + dx, y, cz + dz, S_RELIEF)
                    else:
                        c.set(cx + dx, y, cz + dz, S_ASHLAR)
                else:
                    if with_bell and y_top - 10 <= y <= y_top - 6:
                        c.clear(cx + dx, y, cz + dz)
                    else:
                        c.set(cx + dx, y, cz + dz, S_MONOLITH)

    if with_bell and y_top - 10 >= y_base + 1:
        c.fill(cx - 1, y_top - 11, cz - 1, cx + 1, y_top - 11, cz + 1, S_MONOLITH)
        c.decor(cx, y_top - 10, cz, D_RESONANCE_BELL, facing="south", mode=2)

    # Stepped pyramidal gothic roof + pinnacle tip
    y_cap = y_top - 4
    c.fill(cx - 2, y_cap, cz - 2, cx + 2, y_cap, cz + 2, S_MONOLITH)
    for dx, dz in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        c.spire_block(cx + dx, y_cap + 1, cz + dz, G_SPIRE_MOLTEN_SPIKE)
    c.fill(cx - 1, y_cap + 1, cz - 1, cx + 1, y_cap + 1, cz + 1, S_GOTHIC_TRIM)
    c.set(cx, y_cap + 2, cz, S_KEYSTONE)
    c.spire_block(cx, y_cap + 3, cz, G_SPIRE_PINNACLE)
    c.needle(cx, y_cap + 4, cz, hanging=False)


# ---------------------------------------------------------------------------
# MEGA-ARENA #1: CALDERA CRUCIBLE (69 x 32 x 69) — Obsidian Latex Leviathan
# ---------------------------------------------------------------------------


def build_caldera_crucible() -> tuple[GlobalArenaCanvas, dict[str, Any]]:
    """
    Constructs latexcraft:v3_boss_arena_caldera_crucible in global space X=[-34..+34], Y=[0..31], Z=[-34..+34].
    """
    c = GlobalArenaCanvas(CALDERA_ID, -34, 34, 32, -34, 34)
    loot_sanctum = f"latexcraft:chests/{CALDERA_ID}/sanctum"
    loot_cache = f"latexcraft:chests/{CALDERA_ID}/crucible_cache"

    # 1. Deep Volcanic Crater Foundation Skirt (Y=0..5) + Stepped Volcanic Talus
    for z in range(-34, 35):
        for x in range(-34, 35):
            r = math.hypot(x, z)
            # Extend square apron for South Grand Portal and North Treasure Sanctum
            in_south_portal = abs(x) <= 10 and 20 <= z <= 34
            in_north_sanctum = abs(x) <= 11 and -34 <= z <= -20
            in_crater = r <= 33.6 or in_south_portal or in_north_sanctum
            if not in_crater:
                continue

            # Sloped outer talus skirt at outer rim (r > 30.5) so arena blends into volcanic cliffs
            if not in_south_portal and not in_north_sanctum and r > 30.8:
                max_skirt_y = 5 if r <= 31.8 else (4 if r <= 32.8 else 3)
            else:
                max_skirt_y = 5

            for y in range(0, max_skirt_y + 1):
                if y == 0:
                    bid = G_ROUGH_VULC if (x + z) % 3 == 0 else S_OBS_BRICK
                elif y <= 2:
                    bid = G_FRAC_BASALT if (x * 7 + z * 13 + y) % 5 == 0 else S_OBS_BRICK
                elif y <= 4:
                    bid = G_BASALT_RUBBER if r > 28.0 else S_OBS_BRICK
                else:
                    bid = S_OBS_BRICK
                c.set(x, y, z, bid)

    # 2. Carve Clear Open-Sky Fighting Volume (explicit air over inner arena Y=6..31)
    #    and lay the grand 43x43 circular volcanic combat floor at Y=6!
    for z in range(-34, 35):
        for x in range(-34, 35):
            r = math.hypot(x, z)
            in_south_portal = abs(x) <= 9 and 18 <= z <= 34
            in_north_sanctum = abs(x) <= 9 and -33 <= z <= -18
            if r <= 31.2 or in_south_portal or in_north_sanctum:
                for y in range(6, 32):
                    c.set(x, y, z, AIR)

            if r <= 23.2:
                # Radial volcanic mosaic floor at Y=6
                ang = math.atan2(z, x)
                on_spoke = abs(x) <= 1 or abs(z) <= 1 or abs(abs(x) - abs(z)) <= 1
                if r <= 6.3:
                    floor_bid = S_OBS_BRICK
                elif 12.2 <= r <= 13.4:
                    floor_bid = S_RUNE_TILE if (abs(x) + abs(z)) % 2 == 0 else S_MOLTEN_BRICK
                elif 21.6 <= r <= 23.2:
                    floor_bid = S_OBS_BRICK
                elif on_spoke and r <= 21.5:
                    floor_bid = S_MOLTEN_BRICK if int(r) % 2 == 0 else S_OBS_BRICK
                else:
                    floor_bid = S_FLAGSTONE if (x + z) % 2 == 0 else S_OBS_BRICK
                c.set(x, 6, z, floor_bid)

    # 3. Central Ceremonial Summon Dais (R <= 5.5, Y=7) + Exact Boss Summon Altar at (0, 8, 0)
    for z in range(-6, 7):
        for x in range(-6, 7):
            r = math.hypot(x, z)
            if r <= 4.6:
                if abs(x) <= 1 and abs(z) <= 1:
                    c.set(x, 7, z, S_KEYSTONE if (x == 0 and z == 0) else S_RUNE_TILE)
                elif abs(x) == 4 or abs(z) == 4 or r >= 3.9:
                    c.set(x, 7, z, S_MOLTEN_BRICK)
                else:
                    c.set(x, 7, z, S_OBS_BRICK)

    # Wide 5-block cardinal stairs stepping seamlessly onto the central dais
    for d in range(-2, 3):
        c.stair(d, 7, 5, S_OBS_STAIR, "north")
        c.stair(d, 7, -5, S_OBS_STAIR, "south")
        c.stair(5, 7, d, S_OBS_STAIR, "west")
        c.stair(-5, 7, d, S_OBS_STAIR, "east")

    # 4 corner sealed-trim keystone blocks & crimson obsidian braziers flanking the altar dais
    for sx, sz in ((-3, -3), (3, -3), (-3, 3), (3, 3)):
        c.sealed_trim(sx, 7, sz)
        c.decor(sx, 8, sz, D_BRAZIER_CRIMSON, facing="south" if sz < 0 else "north", mode=1)

    # EXACT BOSS #1 SUMMON ALTAR AT CENTER (0, 8, 0) -> local (13, 8, 13) in caldera_core!
    c.summon_altar(0, 8, 0, CALDERA_ALTAR, facing="south")

    # 4. 4 Tactical Volcanic Cover Monoliths inside Core at (±10, ±10) — R=14.1, zero seam split!
    #    Wide 17-block central corridor and 11-block gaps so giant 3.2x serpentine Leviathan glides freely!
    for px, pz in ((-10, -10), (10, -10), (-10, 10), (10, 10)):
        # 3x3 heavy plinth at Y=7
        c.fill(px - 1, 7, pz - 1, px + 1, 7, pz + 1, S_OBS_BRICK)
        c.set(px, 7, pz, S_MOLTEN_BRICK)
        # Central 1x1 + cross buttresses Y=8..13
        c.pillar(px, 8, 13, pz, S_CALDERA_PILLAR)
        for dx, dz, f in ((1, 0, "west"), (-1, 0, "east"), (0, 1, "north"), (0, -1, "south")):
            c.set(px + dx, 8, pz + dz, S_OBS_BRICK)
            c.set(px + dx, 9, pz + dz, S_MOLTEN_BRICK)
            c.set(px + dx, 10, pz + dz, S_OBS_BRICK)
            c.stair(px + dx, 11, pz + dz, S_OBS_STAIR, f, half="bottom")
            c.stair(px + dx, 13, pz + dz, S_OBS_STAIR, f, half="top")
        # Crown at Y=14 + glowing void brazier at Y=15
        c.fill(px - 1, 14, pz - 1, px + 1, 14, pz + 1, S_OBS_BRICK)
        c.set(px, 14, pz, S_RUNE_TILE)
        c.decor(px, 15, pz, D_BRAZIER_BLACK, facing="south", mode=1)
        for dx, dz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            c.spire_block(px + dx, 15, pz + dz, G_SPIRE_MOLTEN_SPIKE)

    # 5. Colossal Circular Amphitheater Perimeter Wall, Molten-Veined Colonnade,
    #    Sealed Arena Trim Ring (v3_struct_arena_sealed_trim), & Scorched Chrome Catwalk (Y=13)!
    for z in range(-34, 35):
        for x in range(-34, 35):
            r = math.hypot(x, z)
            in_south_opening = abs(x) <= 5 and z > 18
            in_north_opening = abs(x) <= 4 and z < -18

            # Inner Sealed Arena Trim Ring (R = 22.3..23.3, Y=6..7) — ignites crimson when boss awakens!
            if 22.1 <= r <= 23.3 and not in_south_opening and not in_north_opening:
                c.sealed_trim(x, 6, z)
                # Alternating solid obsidian parapet posts at Y=7 (leaving sightlines to colonnade)
                if (abs(x) + abs(z)) % 3 == 0:
                    c.sealed_trim(x, 7, z)

            # Elevated Scorched-Chrome Catwalk Gallery (Y=13, R=22.4..27.8 — cantilevered solidly into outer wall!)
            if 22.4 <= r <= 27.8 and not in_south_opening and not in_north_opening:
                if r <= 23.3:
                    # Solid rim curb carrying sealed trim parapet (NEVER place parapet on grating!)
                    c.set(x, 13, z, S_OBS_BRICK)
                    c.sealed_trim(x, 14, z)
                elif r <= 25.0:
                    # Scorched Chrome Grating walkway (walkable, transparent to molten pools below!)
                    c.grating(x, 13, z)
                    # Structural girder support under grating at regular angular intervals
                    if (abs(x) % 4 == 0 or abs(z) % 4 == 0):
                        c.set(x, 12, z, S_HAZARD_GIRDER, {"axis": "x" if abs(x) > abs(z) else "z"})
                else:
                    # Solid cantilevered deck tying directly into the outer amphitheater wall (R=27.6+)!
                    c.set(x, 13, z, S_OBS_BRICK)
                    if r >= 26.2 and (abs(x) % 4 == 0 or abs(z) % 4 == 0):
                        c.set(x, 12, z, S_HAZARD_GIRDER, {"axis": "x" if abs(x) > abs(z) else "z"})

            # Outer Amphitheater Fortress Shell Wall (R = 27.6..30.6, Y=6..21)
            if 27.6 <= r <= 30.6 and not in_south_opening and not in_north_opening:
                for y in range(6, 22):
                    if y in (6, 7):
                        bid = S_SEALED_TRIM if r <= 28.6 else S_OBS_BRICK
                    elif y in (13, 14):
                        bid = S_MOLTEN_BRICK if r <= 28.8 else S_OBS_BRICK
                    elif y == 20:
                        bid = S_SEALED_TRIM if r <= 28.8 else S_OBS_BRICK
                    elif y == 21:
                        # Battlement crenellations along top rim
                        if (x + z) % 3 == 0:
                            bid = S_OBS_BRICK
                        else:
                            continue
                    elif y % 4 == 0 and r <= 28.6:
                        bid = S_MOLTEN_BRICK
                    else:
                        bid = G_MOLTEN_ROCK if (r >= 29.8 and (x + y + z) % 5 == 0) else S_OBS_BRICK
                    if bid == S_SEALED_TRIM:
                        c.sealed_trim(x, y, z)
                    else:
                        c.set(x, y, z, bid)

            # Colonnade Gallery Floor (R = 23.4..27.6, Y=6) & Vaulted Roof Ring (Y=20..21)
            if 23.4 <= r <= 27.6 and not in_south_opening and not in_north_opening:
                c.set(x, 6, z, S_OBS_BRICK if int(r) % 2 == 0 else S_MOLTEN_BRICK)
                if r >= 25.2:
                    c.set(x, 20, z, S_OBS_BRICK)
                    if r >= 26.2:
                        c.set(x, 21, z, S_OBS_BRICK)

    # 6. Molten-Veined Basalt Colonnade Pillars around Amphitheater Ring (R = 25.5)
    #    Placed cleanly INSIDE pieces (never split by piece boundaries at ±13.5!)
    colonnade_pillars = [
        # West Colonnade (X=-25..-26, Z in [-11..+11])
        (-25, -10), (-25, -5), (-25, 0), (-25, 5), (-25, 10),
        # East Colonnade (X=+25..+26, Z in [-11..+11])
        (25, -10), (25, -5), (25, 0), (25, 5), (25, 10),
        # North Rim Flanking (Z=-25, X in [-11..-6] and [+6..+11])
        (-10, -25), (-6, -25), (6, -25), (10, -25),
        # South Rim Flanking (Z=+25, X in [-11..-7] and [+7..+11])
        (-10, 25), (-7, 25), (7, 25), (10, 25),
        # 4 Corner Quadrants (each well inside ±14..±34)
        (-22, -16), (-16, -22),
        (22, -16), (16, -22),
        (-22, 16), (-16, 22),
        (22, 16), (16, 22),
    ]
    for cx, cz in colonnade_pillars:
        c.fill(cx - 1, 6, cz - 1, cx + 1, 6, cz + 1, S_OBS_BRICK)
        c.pillar(cx, 7, 19, cz, S_CALDERA_PILLAR)
        c.set(cx, 12, cz, S_MOLTEN_BRICK)
        c.set(cx, 19, cz, S_KEYSTONE)
        # Anchor top of column cleanly to outer rim wall (within same piece!)
        vx = 1 if cx > 0 else (-1 if cx < 0 else 0)
        vz = 1 if cz > 0 else (-1 if cz < 0 else 0)
        for step in range(1, 4):
            tx, tz = cx + vx * step, cz + vz * step
            if math.hypot(tx, tz) <= 29.5:
                c.set(tx, 19, tz, S_OBS_BRICK)
                c.set(tx, 20, tz, S_OBS_BRICK)
        # Ground-level crimson brazier on inward face if clear
        ix = cx - vx
        iz = cz - vz
        if math.hypot(ix, iz) >= 22.0 and c.get_id(ix, 7, iz) == AIR:
            c.set(ix, 6, iz, S_OBS_BRICK)
            c.decor(ix, 7, iz, D_BRAZIER_CRIMSON, facing="south", mode=1)

    # 7. 8 Cascading 2-Wide Black Molten-Latex Waterfalls (4 Corner Bastion Cascades + 2 West + 2 East)
    #    Each waterfall pours as a dramatic 2-block-wide black molten-latex curtain from sculpted crucible
    #    spouts at Y=19 down into curbed obsidian catch basins at Y=5 (100% contained, ZERO floor flooding!).
    waterfalls = [
        # (list of spout (x,z) columns, inward_dx, inward_dz) — all strictly inside a single piece!
        ([(-20, -19), (-19, -20)],  1,  1),   # NW Bastion 2-Wide Cascade
        ([( 20, -19), ( 19, -20)], -1,  1),   # NE Bastion 2-Wide Cascade
        ([(-20,  19), (-19,  20)],  1, -1),   # SW Bastion 2-Wide Cascade
        ([( 20,  19), ( 19,  20)], -1, -1),   # SE Bastion 2-Wide Cascade
        ([(-27,  -8), (-27,  -7)],  1,  0),   # West North 2-Wide Cascade
        ([(-27,   7), (-27,   8)],  1,  0),   # West South 2-Wide Cascade
        ([( 27,  -8), ( 27,  -7)], -1,  0),   # East North 2-Wide Cascade
        ([( 27,   7), ( 27,   8)], -1,  0),   # East South 2-Wide Cascade
    ]
    for spouts, idx, idz in waterfalls:
        spout_set = set(spouts)
        basin_set: set[tuple[int, int]] = set()
        for wx, wz in spouts:
            bx, bz = wx - idx, wz - idz
            # Solid obsidian chute backing behind every spout column (Y=5..22)
            for y in range(5, 22):
                c.set(bx, y, bz, S_MOLTEN_BRICK if y % 4 == 0 else S_OBS_BRICK)
            c.set(wx, 21, wz, S_KEYSTONE)
            c.set(wx, 20, wz, S_MOLTEN_BRICK)
            c.decor(bx, 22, bz, D_CRUCIBLE_VAT, facing="south", mode=1)
            # Clear front sightline above basin so the blazing curtain is unmistakable from the arena!
            fx, fz = wx + idx, wz + idz
            for y in range(7, 12):
                if c.get_id(fx, y, fz) not in (S_CALDERA_PILLAR,):
                    c.clear(fx, y, fz)
            # Vertical molten black latex curtain Y=6..19
            for y in range(6, 20):
                c.molten(wx, y, wz)
            # Recessed curbed catch basin at Y=5 (strictly contained!)
            c.set(wx, 4, wz, S_OBS_BRICK)
            c.molten(wx, 5, wz)
            c.set(fx, 4, fz, S_OBS_BRICK)
            c.molten(fx, 5, fz)
            c.clear(fx, 6, fz)
            basin_set.add((wx, wz))
            basin_set.add((fx, fz))
        # Solid obsidian curb framing the catch basin & side cheeks of the chute
        for tx0, tz0 in list(basin_set):
            for dx in range(-1, 2):
                for dz in range(-1, 2):
                    tx, tz = tx0 + dx, tz0 + dz
                    if (tx, tz) not in basin_set:
                        if c.get_id(tx, 5, tz) != F_MOLTEN_LATEX:
                            c.set(tx, 5, tz, S_OBS_BRICK)
                        if c.get_id(tx, 6, tz) == AIR:
                            c.set(tx, 6, tz, S_OBS_BRICK)
        # Side masonry cheeks flanking the vertical curtain at Y=7..20
        for wx, wz in spouts:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cx_, cz_ = wx + dx, wz + dz
                if (cx_, cz_) not in spout_set and (cx_, cz_) != (wx + idx, wz + idz) and (cx_, cz_) != (wx - idx, wz - idz):
                    # Side neighbor of spout: place solid obsidian cheek backing
                    if math.hypot(cx_, cz_) >= 26.2:
                        for y in range(6, 21):
                            if c.get_id(cx_, y, cz_) == AIR:
                                c.set(cx_, y, cz_, S_MOLTEN_BRICK if y % 4 == 0 else S_OBS_BRICK)

    # 8. Twin Catwalk Staircases in West & East Colonnades (Y=6 -> Y=13) + Colonnade Cache Chests!
    for side in (-1, 1):
        # Straight staircase tucked along X = side * 26 from Z = -4 up to Z = +3 (inside West/East piece!)
        sx = side * 26
        for i in range(7):
            zy = -3 + i
            yy = 7 + i
            # Solid step support down to Y=6
            c.fill(sx, 6, zy, sx, yy - 1, zy, S_OBS_BRICK)
            c.stair(sx, yy, zy, S_OBS_STAIR, "south")
            # Clear headroom above every stair (Y+1..Y+3)!
            c.clear_box(sx, yy + 1, zy, sx, min(19, yy + 3), zy)
        # Landing at top Z=+4 connects cleanly to Y=13 scorched-chrome catwalk!
        c.fill(sx - (1 if side > 0 else 0), 13, 4, sx + (0 if side > 0 else 1), 13, 5, S_OBS_BRICK)
        c.clear_box(sx - (1 if side > 0 else 0), 14, 4, sx + (0 if side > 0 else 1), 17, 5)

        # Colonnade Armory/Crucible Cache Vault Alcove tucked at X = side * 27, Z = 0 (Y=6)
        vx = side * 27
        c.fill(vx - 1, 6, -2, vx + 1, 6, 2, S_OBS_BRICK)
        c.clear_box(vx, 7, -1, vx, 10, 1)
        chest_face = "east" if side < 0 else "west"
        c.chest(vx, 7, 0, chest_face, loot_cache)
        c.decor(vx, 7, -1, D_CRUCIBLE_VAT, facing=chest_face, mode=1)
        c.decor(vx, 7, 1, D_LOCKBOX, facing=chest_face, mode=1)
        # Emissive molten sconce mounted on solid back wall
        c.set(vx + side, 9, 0, S_OBS_BRICK)
        c.decor(vx, 9, 0, D_SCONCE_MOLTEN, facing=chest_face, mode=1)

    # 9. Monumental South Grand Entrance Portal (Z=+21..+34, X=-10..+10) — 11-wide x 12-tall clear opening!
    # Floor & ceremonial stepped basalt approach
    for z in range(20, 35):
        for x in range(-10, 11):
            if abs(x) <= 5:
                if z <= 30:
                    c.set(x, 6, z, S_MOLTEN_BRICK if abs(x) == 5 else (S_RUNE_TILE if abs(x) <= 1 and z % 2 == 0 else S_OBS_BRICK))
                elif z == 31:
                    c.stair(x, 6, z, S_OBS_STAIR, "north")
                elif z == 32:
                    c.set(x, 5, z, S_OBS_BRICK)
                    c.clear(x, 6, z)
                elif z == 33:
                    c.stair(x, 5, z, S_OBS_STAIR, "north")
                    c.clear(x, 6, z)
                else:
                    c.set(x, 4, z, S_OBS_BRICK)
                    c.clear_box(x, 5, z, x, 6, z)
            else:
                c.set(x, 6, z, S_OBS_BRICK)

    # Twin Colossal Portal Pylons (X=±6..±10, Z=+23..+30, Y=6..23) + towering needles to Y=31!
    for side in (-1, 1):
        x0, x1 = (6, 10) if side > 0 else (-10, -6)
        c.fill(x0, 6, 23, x1, 21, 30, S_OBS_BRICK)
        # Carved inner portal reveals with sealed trim & molten veining
        inner_x = 6 if side > 0 else -6
        for z in range(24, 30):
            for y in range(7, 19):
                if z in (24, 29):
                    c.sealed_trim(inner_x, y, z)
                elif y % 4 == 0:
                    c.set(inner_x, y, z, S_MOLTEN_BRICK)
            c.pillar(inner_x + side, 7, 21, z, S_CALDERA_PILLAR)
        # Flanking seal monoliths & blazing crimson pyres at portal threshold
        c.set(inner_x, 6, 31, S_OBS_BRICK)
        c.set(inner_x, 7, 31, S_MOLTEN_BRICK)
        c.decor(inner_x, 8, 31, D_BRAZIER_CRIMSON, facing="south", mode=1)
        c.set(inner_x + side * 2, 6, 31, S_OBS_BRICK)
        c.decor(inner_x + side * 2, 7, 31, D_SEAL_MONOLITH, facing="south", mode=2)
        # Crown each portal pylon with a towering emissive needle spire up to Y=31
        build_tapered_volcanic_spire(c, side * 8, 27, 21, 31, base_radius=2.4)

    # Grand Jagged Portal Arch Lintel spanning X=-6..+6 at Y=18..22 (leaving Y=7..17 = 11 blocks clear!)
    for x in range(-6, 7):
        arch_y = 18 + (2 if abs(x) <= 2 else (1 if abs(x) <= 4 else 0))
        for z in range(24, 30):
            for y in range(arch_y, 23):
                if y == arch_y and z in (24, 29):
                    c.sealed_trim(x, y, z)
                elif y == 22:
                    c.set(x, y, z, S_KEYSTONE if x == 0 else S_MOLTEN_BRICK)
                else:
                    c.set(x, y, z, S_OBS_BRICK)
        if abs(x) in (0, 3, 5):
            c.spire_block(x, 23, 27, G_SPIRE_MOLTEN_SPIKE)
            c.needle(x, 24, 27, hanging=False)

    # Ensure entire 11-wide x 11-tall South Portal passageway is 100% open air
    c.clear_box(-5, 7, 20, 5, 17, 33)

    # 10. North Obsidian Crucible Treasure Sanctum (Z=-34..-22, X=-10..+10, Y=6..24)
    #     Grand vaulted reward chamber behind the arena rim with 4 Sanctum Chests & Trophy Plinth!
    c.fill(-10, 6, -34, 10, 6, -21, S_OBS_BRICK)
    c.fill(-8, 6, -32, 8, 6, -22, S_FLAGSTONE)
    # Sanctum thick vaulted walls (X=±9..±10, Z=-34..-22) and back apse wall (Z=-33..-34)
    for y in range(7, 21):
        for z in range(-34, -21):
            for side in (-1, 1):
                if y in (7, 14):
                    c.sealed_trim(side * 9, y, z)
                else:
                    c.set(side * 9, y, z, S_OBS_BRICK)
                c.set(side * 10, y, z, S_OBS_BRICK)
        for x in range(-10, 11):
            c.set(x, y, -33, S_MOLTEN_BRICK if y in (9, 13, 17) else S_OBS_BRICK)
            c.set(x, y, -34, S_OBS_BRICK)

    # Vaulted Sanctum Roof (Y=19..23) + Stepped Obsidian Ridge Spine & Central Emissive Needle Crown!
    for x in range(-10, 11):
        vault_y = 21 if abs(x) <= 4 else (20 if abs(x) <= 7 else 19)
        for z in range(-34, -22):
            c.set(x, vault_y, z, S_OBS_BRICK)
            c.set(x, vault_y + 1, z, S_OBS_BRICK)
            if abs(x) <= 2:
                c.set(x, vault_y + 2, z, S_KEYSTONE if x == 0 and z in (-32, -28, -24) else S_OBS_BRICK)
    # Central Sanctum Crown Spire at (0, 23..29, -28)
    build_tapered_volcanic_spire(c, 0, -28, 23, 29, base_radius=1.8)

    # Wide 9-block Sanctum Entrance Archway at Z=-22 (X=-4..+4, Y=7..16 open!)
    for x in range(-8, 9):
        for y in range(7, 20):
            if abs(x) >= 5 or y >= 17:
                if abs(x) == 5 and y <= 17:
                    c.sealed_trim(x, y, -22)
                else:
                    c.set(x, y, -22, S_OBS_BRICK)
    c.clear_box(-4, 7, -23, 4, 16, -21)

    # Sanctum Interior Treasures & Ritual Pedestals (all seated on solid Y=6/7 masonry!)
    c.fill(-5, 7, -31, 5, 7, -27, S_OBS_BRICK)
    for x in range(-4, 5):
        c.stair(x, 7, -26, S_OBS_STAIR, "north")
    c.set(0, 7, -29, S_KEYSTONE)
    c.decor(0, 8, -29, D_TROPHY_PLINTH, facing="south", mode=2)
    # 4 Rich Sanctum Treasure Chests flanking the Trophy Plinth
    for cx, cz in ((-4, -30), (-2, -31), (2, -31), (4, -30)):
        c.set(cx, 7, cz, S_RUNE_TILE)
        c.chest(cx, 8, cz, "south", loot_sanctum)
    # Twin glowing conduit obelisks, lockboxes, and budding vulcanite crystal veins!
    for side in (-1, 1):
        c.decor(side * 5, 8, -28, D_CONDUIT_OBELISK, facing="south", mode=2)
        c.decor(side * 7, 7, -31, D_BRAZIER_CRIMSON, facing="south", mode=1)
        c.decor(side * 7, 7, -25, D_BRAZIER_CRIMSON, facing="south", mode=1)
        c.set(side * 7, 7, -28, G_VULC_CORE)
        c.gem_cluster(side * 7, 8, -28, G_VULC_CLUSTER_L, facing="up")
        c.decor(side * 8, 10, -28, D_SCONCE_MOLTEN, facing="east" if side < 0 else "west", mode=1)

    # Crown the North Sanctum roof with 2 colossal emissive needle spires!
    build_tapered_volcanic_spire(c, -8, -30, 21, 31, base_radius=2.3)
    build_tapered_volcanic_spire(c, 8, -30, 21, 31, base_radius=2.3)

    # 11. 4 Colossal Corner Bastion Emissive Needle Spires (NW, NE, SW, SE — rising to Y=31!)
    #     PLUS 2 Flanking Mid-Rim Thermal Spires on West & East outer bastions!
    for sx, sz in ((-23, -23), (23, -23), (-23, 23), (23, 23)):
        # Solid bastion tower base from Y=6..21 inside corner quadrant
        c.fill(sx - 3, 6, sz - 3, sx + 3, 20, sz + 3, S_OBS_BRICK)
        for y in (8, 12, 16, 20):
            c.set(sx - 3, y, sz, S_MOLTEN_BRICK)
            c.set(sx + 3, y, sz, S_MOLTEN_BRICK)
            c.set(sx, y, sz - 3, S_MOLTEN_BRICK)
            c.set(sx, y, sz + 3, S_MOLTEN_BRICK)
        build_tapered_volcanic_spire(c, sx, sz, 21, 31, base_radius=2.8)

    # West & East Cardinal Caldera Rim Spires at (±29, 0)
    for side in (-1, 1):
        c.fill(side * 29 - 1, 6, -2, side * 29 + 1, 21, 2, S_OBS_BRICK)
        build_tapered_volcanic_spire(c, side * 29, 0, 21, 31, base_radius=2.2)
        # Thermal chimney vents flanking the caldera rim
        c.set(side * 29, 21, -5, S_OBS_BRICK)
        c.spire_block(side * 29, 22, -5, G_THERMAL_VENT)
        c.set(side * 29, 21, 5, S_OBS_BRICK)
        c.spire_block(side * 29, 22, 5, G_THERMAL_VENT)

    c.finalize_walls()

    # Slice definitions: 3x3 exact grid covering X=[-34..+34], Z=[-34..+34] (69 x 32 x 69!)
    # Every piece is <= 27 x 32 x 27!
    slices = {
        "core":            (-13, 13, -13, 13),  # 27 x 32 x 27 (Start, Depth 0)
        "north_sanctum":   (-13, 13, -34, -14), # 27 x 32 x 21 (Depth 1 off core N)
        "south_portal":    (-13, 13,  14,  34), # 27 x 32 x 21 (Depth 1 off core S)
        "west_colonnade":  (-34, -14, -13, 13), # 21 x 32 x 27 (Depth 1 off core W)
        "east_colonnade":  ( 14,  34, -13, 13), # 21 x 32 x 27 (Depth 1 off core E)
        "nw_spire":        (-34, -14, -34, -14),# 21 x 32 x 21 (Depth 2 off north_sanctum W)
        "ne_spire":        ( 14,  34, -34, -14),# 21 x 32 x 21 (Depth 2 off north_sanctum E)
        "sw_spire":        (-34, -14,  14,  34),# 21 x 32 x 21 (Depth 2 off south_portal W)
        "se_spire":        ( 14,  34,  14,  34),# 21 x 32 x 21 (Depth 2 off south_portal E)
    }

    # Tree of Jigsaw connections hidden cleanly at Y=2 inside solid foundation skirt!
    # Format: (parent_piece, child_piece, parent_face, global_parent_jigsaw_xyz)
    connections = [
        ("core", "north_sanctum",  "north", (0, 2, -13)),
        ("core", "south_portal",   "south", (0, 2,  13)),
        ("core", "west_colonnade", "west",  (-13, 2, 0)),
        ("core", "east_colonnade", "east",  ( 13, 2, 0)),
        ("north_sanctum", "nw_spire", "west", (-13, 2, -24)),
        ("north_sanctum", "ne_spire", "east", ( 13, 2, -24)),
        ("south_portal",  "sw_spire", "west", (-13, 2,  24)),
        ("south_portal",  "se_spire", "east", ( 13, 2,  24)),
    ]

    meta = {
        "structure_id": CALDERA_ID,
        "nbt_prefix": "v3_boss_arena_caldera",
        "start_piece": "core",
        "slices": slices,
        "connections": connections,
        "jigsaw_final_state": S_OBS_BRICK,
        "altar_block": CALDERA_ALTAR,
        "altar_global": (0, 8, 0),
        "footprint": (69, 32, 69),
    }
    return c, meta


# ---------------------------------------------------------------------------
# MEGA-ARENA #2: FANATIC BASILICA (69 x 32 x 75) — Arch-Zealot High Inquisitor
# ---------------------------------------------------------------------------


def build_fanatic_basilica() -> tuple[GlobalArenaCanvas, dict[str, Any]]:
    """
    Constructs latexcraft:v3_boss_arena_fanatic_basilica in global space X=[-34..+34], Y=[0..31], Z=[-37..+37].
    """
    c = GlobalArenaCanvas(BASILICA_ID, -34, 34, 32, -37, 37)
    loot_sanctum = f"latexcraft:chests/{BASILICA_ID}/sanctum"
    loot_reliquary = f"latexcraft:chests/{BASILICA_ID}/choir_reliquary"

    def in_cathedral_plan(x: int, z: int, margin: int = 0) -> bool:
        """Octagonal-cruciform grand cathedral footprint spanning 69 x 75."""
        ax, az = abs(x), abs(z)
        # Main nave (X <= 15, Z <= 35) + Transept (X <= 32, Z <= 15) + Octagonal ambulatory (ax + az <= 45)
        in_nave = ax <= (15 - margin) and az <= (35 - margin)
        in_transept = ax <= (32 - margin) and az <= (15 - margin)
        in_oct = ax <= (28 - margin) and az <= (30 - margin) and (ax + az) <= (46 - margin)
        return in_nave or in_transept or in_oct

    # 1. Deep Monumental Gothic Temple Plinth Skirt (Y=0..5) + Stepped Buttress Apron
    for z in range(-37, 38):
        for x in range(-34, 35):
            in_main = in_cathedral_plan(x, z, margin=0)
            in_apron = in_cathedral_plan(x, z, margin=-2) or (abs(x) <= 9 and 34 <= z <= 37)
            if not in_apron:
                continue
            max_y = 5 if in_main or (abs(x) <= 9 and 34 <= z <= 36) else 4
            for y in range(0, max_y + 1):
                if y == 0:
                    bid = S_MONOLITH if (x + z) % 3 == 0 else S_ASHLAR
                elif y <= 2:
                    bid = S_WEATHERED if (x * 5 + z * 11 + y) % 6 == 0 else S_ASHLAR
                elif y <= 4:
                    bid = S_MONOLITH if not in_main else S_ASHLAR
                else:
                    bid = S_ASHLAR
                c.set(x, y, z, bid)

    # 2. Carve Grand Cathedral Interior Volume (Y=6..28) & Lay Temple Flagstone + Velvet Ritual Aisles!
    for z in range(-37, 38):
        for x in range(-34, 35):
            if in_cathedral_plan(x, z, margin=0) or (abs(x) <= 9 and 32 <= z <= 37):
                for y in range(6, 32):
                    c.set(x, y, z, AIR)

            if in_cathedral_plan(x, z, margin=1):
                # Geometric inlaid gothic sanctuary floor at Y=6
                on_ns_aisle = abs(x) <= 3 and -28 <= z <= 33
                on_ew_aisle = abs(z) <= 2 and -27 <= x <= 27
                if (abs(x) == 4 and -27 <= z <= 31) or (abs(z) == 3 and -26 <= x <= 26):
                    bid = S_RUNE_TILE if (abs(x) + abs(z)) % 2 == 0 else S_MONOLITH
                elif on_ns_aisle or on_ew_aisle:
                    bid = S_MONOLITH if (abs(x) == 3 or abs(z) == 2) else S_FLAGSTONE
                elif (x % 4 == 0) or (z % 4 == 0):
                    bid = S_MONOLITH
                else:
                    bid = S_FLAGSTONE
                c.set(x, 6, z, bid)

    # 3. Velvet Ritual Processional Carpets (walkable, zero collision, glowing mode=1!)
    #    Runs straight from South Grand Portal (Z=+31) to Central Dais & onward to North High-Choir!
    for z in range(-25, 32):
        if abs(z) <= 6:
            continue
        for x in range(-2, 3):
            c.decor(x, 7, z, D_VELVET_CARPET, facing="north", mode=1)
    # East-West Transept Velvet Runner
    for x in range(-25, 26):
        if abs(x) <= 6:
            continue
        for z in range(-1, 2):
            c.decor(x, 7, z, D_VELVET_CARPET, facing="east", mode=1)

    # 4. Central Octagonal Sanctuary Dais (R <= 5.6, Y=7) + Exact Inquisitor Summon Altar at (0, 8, 0)!
    for z in range(-6, 7):
        for x in range(-6, 7):
            r = math.hypot(x, z)
            if r <= 4.7:
                if x == 0 and z == 0:
                    c.set(x, 7, z, S_KEYSTONE)
                elif abs(x) <= 1 and abs(z) <= 1:
                    c.set(x, 7, z, S_RUNE_TILE)
                elif r >= 3.8:
                    c.set(x, 7, z, S_GOTHIC_TRIM)
                else:
                    c.set(x, 7, z, S_MONOLITH)

    # Wide 5-block Ashlar stairs on all 4 cardinal sides of the central dais
    for d in range(-2, 3):
        c.stair(d, 7, 5, S_ASHLAR_STAIR, "north")
        c.stair(d, 7, -5, S_ASHLAR_STAIR, "south")
        c.stair(5, 7, d, S_ASHLAR_STAIR, "west")
        c.stair(-5, 7, d, S_ASHLAR_STAIR, "east")

    # Flanking Ritual Offering Basins, Emissive Rune Pedestals, and Crimson Braziers on dais diagonals
    for sx, sz in ((-3, -3), (3, -3), (-3, 3), (3, 3)):
        c.sealed_trim(sx, 7, sz)
        c.decor(sx, 8, sz, D_RUNE_PEDESTAL, facing="south" if sz < 0 else "north", mode=2)
    for sx, sz in ((-2, -4), (2, -4), (-2, 4), (2, 4)):
        if c.get_id(sx, 7, sz) != AIR:
            c.decor(sx, 8, sz, D_OFFERING_BASIN, facing="south" if sz < 0 else "north", mode=2)

    # EXACT BOSS #2 SUMMON ALTAR AT CENTER (0, 8, 0) -> local (13, 8, 13) in basilica_crossing!
    c.summon_altar(0, 8, 0, BASILICA_ALTAR, facing="south")

    # 5. Grand Gothic Perimeter Walls, Carved Fanatic Reliefs, Arena Sealed Trim Collar,
    #    & Exterior Flying Buttresses (leaving South Grand Portal wide open 11x11!)
    for z in range(-36, 37):
        for x in range(-33, 34):
            if not in_cathedral_plan(x, z, margin=0):
                continue
            # Perimeter thickness = 2 blocks (inside margin 0, outside margin 2)
            is_outer_wall = not in_cathedral_plan(x, z, margin=2)
            is_inner_face = is_outer_wall and in_cathedral_plan(x, z, margin=1)
            if not is_outer_wall:
                continue

            # Leave monumental 11-wide x 11-tall South Grand Portal open!
            if abs(x) <= 5 and z >= 30:
                continue

            for y in range(6, 25):
                if y in (6, 7):
                    if is_inner_face:
                        c.sealed_trim(x, y, z)
                    else:
                        c.set(x, y, z, S_MONOLITH)
                elif y == 15:
                    if is_inner_face:
                        c.sealed_trim(x, y, z)
                    else:
                        c.set(x, y, z, S_GOTHIC_TRIM)
                elif y in (10, 11, 18, 19):
                    c.set(x, y, z, S_RELIEF if is_inner_face else S_ASHLAR)
                elif y in (14, 22):
                    c.set(x, y, z, S_GOTHIC_TRIM)
                elif y in (8, 16, 21) and (abs(x) + abs(z)) % 3 == 0:
                    c.set(x, y, z, S_MOLTEN_GROUT)
                elif y == 24:
                    # Gothic parapet cornice
                    if (abs(x) + abs(z)) % 2 == 0 or not is_inner_face:
                        c.set(x, y, z, S_MONOLITH)
                else:
                    c.set(x, y, z, S_CRACKED if (x * 13 + y * 7 + z * 3) % 17 == 0 else S_ASHLAR)

    # 6. FOUR SOARING STAINED-LATEX ROSE WINDOWS (North Apse, South Portal Gable, West & East Transepts!)
    def carve_rose_window_z(z_wall: int, yc: int, radius: float, facing: str) -> None:
        """Sculpts a towering circular stained-latex rose window into an East-West wall at z_wall."""
        # Ensure solid surround gable wall up to Y=27
        for x in range(-7, 8):
            for y in range(yc - 5, min(29, yc + 6)):
                if math.hypot(x, y - yc) <= radius + 2.5:
                    c.set(x, y, z_wall, S_ASHLAR)
                    c.set(x, y, z_wall + (1 if z_wall > 0 else -1), S_MONOLITH)
        for dy in range(-5, 6):
            for dx in range(-5, 6):
                d = math.hypot(dx, dy)
                wx, wy = dx, yc + dy
                if d <= radius + 0.25:
                    # Clear outer backing so stained rose glass glows from both inside and outside!
                    c.clear(wx, wy, z_wall + (1 if z_wall > 0 else -1))
                    if d <= 1.2 or (abs(dx) == 0 or abs(dy) == 0 or abs(dx) == abs(dy)):
                        c.decor(wx, wy, z_wall, D_ROSE_WINDOW, facing=facing, mode=1)
                    elif d <= 2.7:
                        c.set(wx, wy, z_wall, V_RED_GLASS)
                    else:
                        c.set(wx, wy, z_wall, V_PURPLE_GLASS if (dx + dy) % 2 == 0 else V_MAGENTA_GLASS)
                elif d <= radius + 1.35:
                    c.set(wx, wy, z_wall, S_GOTHIC_TRIM)

    def carve_rose_window_x(x_wall: int, yc: int, radius: float, facing: str) -> None:
        """Sculpts a towering circular stained-latex rose window into a North-South wall at x_wall."""
        for z in range(-7, 8):
            for y in range(yc - 5, min(29, yc + 6)):
                if math.hypot(z, y - yc) <= radius + 2.5:
                    c.set(x_wall, y, z, S_ASHLAR)
                    c.set(x_wall + (1 if x_wall > 0 else -1), y, z, S_MONOLITH)
        for dy in range(-5, 6):
            for dz in range(-5, 6):
                d = math.hypot(dz, dy)
                wz, wy = dz, yc + dy
                if d <= radius + 0.25:
                    c.clear(x_wall + (1 if x_wall > 0 else -1), wy, wz)
                    if d <= 1.2 or (abs(dz) == 0 or abs(dy) == 0 or abs(dz) == abs(dy)):
                        c.decor(x_wall, wy, wz, D_ROSE_WINDOW, facing=facing, mode=1)
                    elif d <= 2.7:
                        c.set(x_wall, wy, wz, V_RED_GLASS)
                    else:
                        c.set(x_wall, wy, wz, V_PURPLE_GLASS if (dz + dy) % 2 == 0 else V_MAGENTA_GLASS)
                elif d <= radius + 1.35:
                    c.set(x_wall, wy, wz, S_GOTHIC_TRIM)

    # North High-Choir Rose Window (Z=-34, Y=14..22, center Y=18, R=4.2 -> 9x9!)
    carve_rose_window_z(-34, yc=18, radius=4.2, facing="south")
    # South Narthex Portal Rose Window (Z=+34, Y=19..25, center Y=22, R=3.2 -> 7x7 above portal arch!)
    carve_rose_window_z(34, yc=22, radius=3.2, facing="north")
    # West Transept Rose Window (X=-31, Y=14..22, center Y=18, R=4.2 -> 9x9!)
    carve_rose_window_x(-31, yc=18, radius=4.2, facing="east")
    # East Transept Rose Window (X=+31, Y=14..22, center Y=18, R=4.2 -> 9x9!)
    carve_rose_window_x(31, yc=18, radius=4.2, facing="west")

    # Tall Gothic Lancet Stained-Glass Windows along the 4 diagonal cloister walls!
    for sx in (-1, 1):
        for sz in (-1, 1):
            # Each corner cloister sits around (sx*22, sz*22) along the diagonal x+z = 44
            for offset in (-2, 0, 2):
                lx = sx * (22 + offset)
                lz = sz * (22 - offset)
                # Ensure it's on the inner perimeter wall
                if not in_cathedral_plan(lx, lz, margin=2) and in_cathedral_plan(lx, lz, margin=0):
                    for y in range(11, 17):
                        if y == 11 or y == 16:
                            c.set(lx, y, lz, S_GOTHIC_TRIM)
                        else:
                            c.decor(lx, y, lz, D_ROSE_WINDOW, facing="south" if sz < 0 else "north", mode=1)

    # 7. Colossal Crossing Piers (inside crossing at ±10, ±10), Nave Piers, & Transept Piers!
    #    Every pier rises solidly from Y=6 to Y=28, supporting vaulted gothic ribs & suspended censers
    #    strictly inside its own Jigsaw piece (ZERO floating blocks per piece!).
    def build_gothic_column(px: int, pz: int, y_top: int, with_braziers: bool = True) -> None:
        c.fill(px - 1, 6, pz - 1, px + 1, 7, pz + 1, S_MONOLITH)
        c.pillar(px, 8, y_top, pz, S_FLUTED_COL)
        for dx, dz, f in ((1, 0, "west"), (-1, 0, "east"), (0, 1, "north"), (0, -1, "south")):
            c.set(px + dx, 8, pz + dz, S_RELIEF)
            c.stair(px + dx, 9, pz + dz, S_ASHLAR_STAIR, f, half="bottom")
            c.pillar(px + dx, 10, y_top - 3, pz + dz, S_FLUTED_COL) if (abs(px) == 10 and abs(pz) == 10) else None
            c.stair(px + dx, y_top - 2, pz + dz, S_ASHLAR_STAIR, f, half="top")
        c.fill(px - 1, y_top - 1, pz - 1, px + 1, y_top, pz + 1, S_GOTHIC_TRIM)
        if with_braziers:
            # Place glowing crimson brazier on inward-facing solid pedestal block
            ix = px + (-1 if px > 0 else 1)
            iz = pz + (-1 if pz > 0 else 1)
            c.set(ix, 7, iz, S_MONOLITH)
            c.set(ix, 8, iz, S_RELIEF)
            c.decor(ix, 9, iz, D_BRAZIER_CRIMSON, facing="south" if pz < 0 else "north", mode=1)

    # 4 Grand Crossing Piers (100% inside crossing piece [-13..+13])
    for px, pz in ((-10, -10), (10, -10), (-10, 10), (10, 10)):
        build_gothic_column(px, pz, y_top=27, with_braziers=True)

    # 4 Nave Piers (inside north_apse & south_narthex at X=±9, Z=±20 — leaving 17-wide central nave!)
    for px, pz in ((-9, -20), (9, -20), (-9, 20), (9, 20)):
        build_gothic_column(px, pz, y_top=25, with_braziers=True)

    # 4 Transept Piers (inside west_transept & east_transept at X=±20, Z=±9 — leaving 17-wide transept!)
    for px, pz in ((-20, -9), (-20, 9), (20, -9), (20, 9)):
        build_gothic_column(px, pz, y_top=25, with_braziers=True)

    # 8. Soaring Vaulted Gothic Ribbed Roof & Central Crossing Lantern Crown (Y=24..31)!
    #    Each piece's roof vault connects directly to its own piers/walls so per-piece BFS = 100% connected!

    # 8a. Crossing Lantern Vault (inside crossing X=-13..+13, Z=-13..+13)
    #     4 massive gothic arches linking the 4 Crossing Piers at X=±10, Z=±10!
    for d in range(-10, 11):
        arch_rise = int(round(2.5 * (1.0 - (d / 10.0) ** 2)))
        y_arch = 24 + arch_rise
        for z_rib in (-10, 10):
            c.set(d, y_arch, z_rib, S_GOTHIC_TRIM)
            c.set(d, y_arch + 1, z_rib, S_ASHLAR)
        for x_rib in (-10, 10):
            c.set(x_rib, y_arch, d, S_GOTHIC_TRIM)
            c.set(x_rib, y_arch + 1, d, S_ASHLAR)
    # Full vaulted crossing ceiling shell spanning X=-13..+13, Z=-13..+13 (connected to the 4 arches!)
    for z in range(-13, 14):
        for x in range(-13, 14):
            r = math.hypot(x, z)
            if r <= 5.5:
                # Raised octagonal cathedral crossing lantern tower (Y=28..31) with glowing glass oculus!
                if r >= 4.2:
                    for y in range(26, 31):
                        if y == 28 and (x == 0 or z == 0 or abs(x) == abs(z)):
                            c.decor(x, y, z, D_ROSE_WINDOW, facing="south", mode=1)
                        elif y == 30:
                            c.set(x, y, z, S_GOTHIC_TRIM)
                        else:
                            c.set(x, y, z, S_ASHLAR)
                else:
                    c.set(x, 30, z, V_RED_GLASS if r <= 2.2 else S_GOTHIC_TRIM)
                    if x == 0 and z == 0:
                        c.set(0, 30, 0, S_KEYSTONE)
                        c.spire_block(0, 31, 0, G_SPIRE_PINNACLE)
            else:
                y_roof = 26 if max(abs(x), abs(z)) <= 10 else 25
                is_diag_rib = abs(abs(x) - abs(z)) <= 1
                c.set(x, y_roof, z, S_GOTHIC_TRIM if is_diag_rib else S_ASHLAR)
                if y_roof == 26 and (abs(x) == 10 or abs(z) == 10):
                    c.set(x, 27, z, S_MONOLITH)

    # 8b. North Apse & South Narthex Pointed Gothic Barrel Vaults (X=-13..+13, Z in [-34..-14] & [+14..+34])
    for z_range in (range(-34, -13), range(14, 35)):
        for z in z_range:
            is_rib = (z % 4 == 0)
            for x in range(-13, 14):
                if not in_cathedral_plan(x, z, margin=0):
                    continue
                ax = abs(x)
                y_vault = 28 - min(5, int(ax * 0.36))
                if ax <= 13:
                    c.set(x, y_vault, z, S_GOTHIC_TRIM if is_rib else S_ASHLAR)
                    if y_vault + 1 <= 29:
                        c.set(x, y_vault + 1, z, S_MONOLITH if ax == 0 else S_ASHLAR)
            # Connect roof directly down to side walls at X=±13 on non-window bays so piece is 100% anchored
            if abs(z) <= 33 and z % 4 == 0:
                for sx in (-13, 13):
                    if in_cathedral_plan(sx, z, margin=0):
                        for y in range(23, 25):
                            c.set(sx, y, z, S_ASHLAR)

    # 8c. West & East Transept Pointed Gothic Barrel Vaults (X in [-32..-14] & [+14..+32], Z=-13..+13)
    for x_range in (range(-32, -13), range(14, 33)):
        for x in x_range:
            is_rib = (x % 4 == 0)
            for z in range(-13, 14):
                if not in_cathedral_plan(x, z, margin=0):
                    continue
                az = abs(z)
                y_vault = 28 - min(5, int(az * 0.36))
                c.set(x, y_vault, z, S_GOTHIC_TRIM if is_rib else S_ASHLAR)
                if y_vault + 1 <= 29:
                    c.set(x, y_vault + 1, z, S_MONOLITH if az == 0 else S_ASHLAR)

    # 8d. 4 Corner Cloister Ambulatory Vaults (NW, NE, SW, SE — strictly connected to each corner's outer walls!)
    for sx in (-1, 1):
        for sz in (-1, 1):
            xr = range(14, 34) if sx > 0 else range(-33, -13)
            zr = range(14, 36) if sz > 0 else range(-35, -13)
            for z in zr:
                for x in xr:
                    if in_cathedral_plan(x, z, margin=0):
                        c.set(x, 24, z, S_GOTHIC_TRIM if (abs(x) + abs(z)) % 4 == 0 else S_ASHLAR)
            # Corner Cloister Corner Gothic Pinnacle Spire (inside each corner quadrant!)
            sp_x, sp_z = sx * 23, sz * 23
            build_gothic_pinnacle_spire(c, sp_x, sp_z, y_base=6, y_top=31, with_bell=False)

    # 9. Suspended Chain-Censers & Bone-Rubber Chandeliers (hanging cleanly from vaulted ribs at Y=17..29!)
    #    Well above 4.5-block Arch-Inquisitor combat clearance (Y=6..15 completely unobstructed!)
    def hang_censer(hx: int, hz: int, y_bottom: int, lamp_block: str = D_CHAIN_CENSER) -> None:
        # Find ceiling solid block directly above hx, hz within this piece
        y_ceil = None
        for y in range(y_bottom + 2, 31):
            bid = c.get_id(hx, y, hz)
            if bid != AIR and bid not in GLASS_IDS:
                y_ceil = y
                break
        if y_ceil is None:
            return
        for y in range(y_bottom + 1, y_ceil):
            c.chain(hx, y, hz)
        c.decor(hx, y_bottom, hz, lamp_block, facing="south", mode=1)

    # Grand central crossing chandelier suspended beneath the crossing lantern (at Y=18, 11 blocks above altar!)
    # Wait: (0, 30, 0) is keystone -> chains down from Y=29..19, chandelier at Y=18!
    hang_censer(0, 0, y_bottom=19, lamp_block=D_BONE_CHANDELIER)
    # 4 Crossing Diagonal Chain-Censers (inside crossing at ±6, ±6, hanging from Y=26 vault to Y=17)
    for cx, cz in ((-6, -6), (6, -6), (-6, 6), (6, 6)):
        hang_censer(cx, cz, y_bottom=17, lamp_block=D_CHAIN_CENSER)
    # Nave & Apse Suspended Chain-Censers & Cage Lanterns (inside north_apse & south_narthex)
    for cx, cz, lamp in (
        (-5, -18, D_CHAIN_CENSER), (5, -18, D_CHAIN_CENSER),
        (0, -24, D_BONE_CHANDELIER),
        (-5, 18, D_CHAIN_CENSER), (5, 18, D_CHAIN_CENSER),
        (0, 24, D_CAGE_LANTERN),
    ):
        hang_censer(cx, cz, y_bottom=17, lamp_block=lamp)
    # West & East Transept Suspended Chain-Censers
    for cx, cz, lamp in (
        (-18, -5, D_CHAIN_CENSER), (-18, 5, D_CHAIN_CENSER), (-24, 0, D_BONE_CHANDELIER),
        (18, -5, D_CHAIN_CENSER), (18, 5, D_CHAIN_CENSER), (24, 0, D_BONE_CHANDELIER),
    ):
        hang_censer(cx, cz, y_bottom=17, lamp_block=lamp)

    # 10. Towering Crimson Braziers & Carved Fanatic Effigy Statues along Processional Nave & Cloisters!
    def towering_brazier(bx: int, bz: int, height: int = 3, facing: str = "south") -> None:
        c.set(bx, 6, bz, S_MONOLITH)
        c.set(bx, 7, bz, S_RELIEF)
        for y in range(8, 7 + height):
            c.pillar(bx, y, y, bz, S_FLUTED_COL)
        c.set(bx, 7 + height, bz, S_GOTHIC_TRIM)
        c.decor(bx, 8 + height, bz, D_BRAZIER_CRIMSON, facing=facing, mode=1)

    for bx, bz in (
        (-6, 25), (6, 25), (-6, 16), (6, 16),
        (-6, -16), (6, -16), (-6, -25), (6, -25),
        (-25, -6), (-25, 6), (25, -6), (25, 6),
        (-18, -18), (18, -18), (-18, 18), (18, 18),
    ):
        towering_brazier(bx, bz, height=2, facing="south" if bz < 0 else "north")

    # Carved Fanatic Banner Totems & Effigy Statues flanking the nave aisles (never obstructing combat!)
    for sx in (-1, 1):
        c.decor(sx * 11, 7, 23, D_BANNER_TOTEM, facing="west" if sx > 0 else "east", mode=1)
        c.decor(sx * 11, 7, -23, D_BANNER_TOTEM, facing="west" if sx > 0 else "east", mode=1)
        c.decor(sx * 12, 7, 17, D_EFFIGY_STATUE, facing="west" if sx > 0 else "east", mode=1)
        c.decor(sx * 12, 7, -17, D_EFFIGY_STATUE, facing="west" if sx > 0 else "east", mode=1)
        # Wall-mounted molten sconces backed cleanly against the solid Nave Piers (±9, 11, ±20) & Transept Piers!
        c.decor(sx * 8, 11, 20, D_SCONCE_MOLTEN, facing="west" if sx > 0 else "east", mode=1)
        c.decor(sx * 8, 11, -20, D_SCONCE_MOLTEN, facing="west" if sx > 0 else "east", mode=1)
        c.decor(sx * 20, 11, 8, D_SCONCE_MOLTEN, facing="north", mode=1)
        c.decor(sx * 20, 11, -8, D_SCONCE_MOLTEN, facing="south", mode=1)

    # 11. Monumental South Gothic Grand Entrance Portal (Z=+30..+37, X=-12..+12) + Twin Y=31 Bell-Spires!
    # Broad 11-block ceremonial stone staircase descending from Y=6 to Y=4 at Z=34..37
    for x in range(-5, 6):
        c.set(x, 6, 33, S_FLAGSTONE if abs(x) > 2 else S_MONOLITH)
        c.stair(x, 6, 34, S_ASHLAR_STAIR, "north")
        c.set(x, 5, 35, S_ASHLAR)
        c.clear(x, 6, 35)
        c.stair(x, 5, 36, S_ASHLAR_STAIR, "north")
        c.clear(x, 6, 36)
        c.set(x, 4, 37, S_ASHLAR)
        c.clear_box(x, 5, 37, x, 6, 37)

    # Pointed Gothic Archivolt Frame around the 11-wide x 11-tall Entrance Portal (Z=33..35, Y=7..18)
    for side in (-1, 1):
        # Flanking Guardian Statues & Banners on threshold pedestals
        c.fill(side * 6, 6, 34, side * 8, 6, 36, S_MONOLITH)
        c.set(side * 6, 7, 35, S_RELIEF)
        c.decor(side * 6, 8, 35, D_BRAZIER_CRIMSON, facing="south", mode=1)
        c.decor(side * 8, 7, 35, D_EFFIGY_STATUE, facing="south", mode=1)
        # Twin towering Gothic Narthex Bell-Spires at (±10, +32) rising to Y=31!
        build_gothic_pinnacle_spire(c, side * 10, 32, y_base=6, y_top=31, with_bell=True)

    # Pointed portal arch lintel at Z=33..35, Y=17..18 (leaving X=-5..+5, Y=7..16 completely unobstructed!)
    for x in range(-6, 7):
        y_arch = 17 + (1 if abs(x) <= 2 else 0)
        for z in (33, 34, 35):
            c.set(x, y_arch, z, S_GOTHIC_TRIM if z == 35 else S_ASHLAR)
            if y_arch == 17:
                c.set(x, 18, z, S_ASHLAR)
    c.clear_box(-5, 7, 30, 5, 16, 35)

    # 12. North High-Choir Reliquary Treasure Sanctum (Z=-33..-26, X=-11..+11, Y=6..26)
    #     Elevated choir sanctuary beneath the 9x9 North Rose Window with 4 High-Choir Chests!
    c.fill(-8, 7, -33, 8, 7, -28, S_MONOLITH)
    c.fill(-6, 7, -32, 6, 7, -29, S_FLAGSTONE)
    for x in range(-5, 6):
        c.stair(x, 7, -27, S_ASHLAR_STAIR, "north")
    c.set(0, 7, -31, S_KEYSTONE)
    c.decor(0, 8, -31, D_TROPHY_PLINTH, facing="south", mode=2)
    # Ornate Temple Lecterns flanking the High-Choir Plinth
    c.decor(-3, 8, -29, D_LECTERN, facing="south", mode=1)
    c.decor(3, 8, -29, D_LECTERN, facing="south", mode=1)
    # 4 High-Choir Sanctum Treasury Chests
    for cx, cz in ((-5, -31), (-2, -32), (2, -32), (5, -31)):
        c.set(cx, 7, cz, S_RUNE_TILE)
        c.chest(cx, 8, cz, "south", loot_sanctum)
    # Glowing Cinnabar Crystal Clusters & Relic Lockboxes
    for side in (-1, 1):
        c.set(side * 7, 8, -31, G_CINN_CORE)
        c.gem_cluster(side * 7, 9, -31, G_CINN_CLUSTER_L, facing="up")
        c.decor(side * 7, 8, -29, D_LOCKBOX, facing="south", mode=1)
        # Crown North Apse corners with soaring gothic spires to Y=31!
        build_gothic_pinnacle_spire(c, side * 10, -32, y_base=6, y_top=31, with_bell=False)

    # 13. West & East Transept Choir Reliquary Alcoves (2 Transept Reliquary Chests!)
    for side in (-1, 1):
        rx = side * 28
        c.fill(rx - 1, 7, -3, rx + 1, 7, 3, S_MONOLITH)
        c.stair(rx - side * 2, 7, -1, S_ASHLAR_STAIR, "west" if side < 0 else "east")
        c.stair(rx - side * 2, 7, 0, S_ASHLAR_STAIR, "west" if side < 0 else "east")
        c.stair(rx - side * 2, 7, 1, S_ASHLAR_STAIR, "west" if side < 0 else "east")
        c.set(rx, 7, 0, S_RUNE_TILE)
        face_in = "east" if side < 0 else "west"
        c.chest(rx, 8, 0, face_in, loot_reliquary)
        c.decor(rx, 8, -2, D_LECTERN, facing=face_in, mode=1)
        c.decor(rx, 8, 2, D_OFFERING_BASIN, facing=face_in, mode=2)
        c.decor(rx, 8, -3, D_BRAZIER_CRIMSON, facing=face_in, mode=1)
        c.decor(rx, 8, 3, D_BRAZIER_CRIMSON, facing=face_in, mode=1)

        # Exterior Gothic Flying Buttresses on West & East Transepts (X = side * 32..33)
        for bz in (-10, -5, 5, 10):
            c.fill(side * 32, 6, bz, side * 33, 18, bz, S_MONOLITH)
            c.stair(side * 33, 19, bz, S_MONOLITH_STAIR, "west" if side > 0 else "east")
            c.set(side * 32, 19, bz, S_GOTHIC_TRIM)
            c.set(side * 32, 20, bz, S_ASHLAR)
            c.spire_block(side * 32, 21, bz, G_SPIRE_MOLTEN_SPIKE)

    c.finalize_walls()

    # Slice definitions: 3x3 exact grid covering X=[-34..+34], Z=[-37..+37] (69 x 32 x 75!)
    # Every piece is <= 27 x 32 x 27!
    slices = {
        "crossing":       (-13, 13, -13, 13),  # 27 x 32 x 27 (Start, Depth 0)
        "north_apse":     (-13, 13, -37, -14), # 27 x 32 x 24 (Depth 1 off crossing N)
        "south_narthex":  (-13, 13,  14,  37), # 27 x 32 x 24 (Depth 1 off crossing S)
        "west_transept":  (-34, -14, -13, 13), # 21 x 32 x 27 (Depth 1 off crossing W)
        "east_transept":  ( 14,  34, -13, 13), # 21 x 32 x 27 (Depth 1 off crossing E)
        "nw_cloister":    (-34, -14, -37, -14),# 21 x 32 x 24 (Depth 2 off north_apse W)
        "ne_cloister":    ( 14,  34, -37, -14),# 21 x 32 x 24 (Depth 2 off north_apse E)
        "sw_cloister":    (-34, -14,  14,  37),# 21 x 32 x 24 (Depth 2 off south_narthex W)
        "se_cloister":    ( 14,  34,  14,  37),# 21 x 32 x 24 (Depth 2 off south_narthex E)
    }

    connections = [
        ("crossing", "north_apse",    "north", (0, 2, -13)),
        ("crossing", "south_narthex", "south", (0, 2,  13)),
        ("crossing", "west_transept", "west",  (-13, 2, 0)),
        ("crossing", "east_transept", "east",  ( 13, 2, 0)),
        ("north_apse",    "nw_cloister", "west", (-13, 2, -25)),
        ("north_apse",    "ne_cloister", "east", ( 13, 2, -25)),
        ("south_narthex", "sw_cloister", "west", (-13, 2,  25)),
        ("south_narthex", "se_cloister", "east", ( 13, 2,  25)),
    ]

    meta = {
        "structure_id": BASILICA_ID,
        "nbt_prefix": "v3_boss_arena_basilica",
        "start_piece": "crossing",
        "slices": slices,
        "connections": connections,
        "jigsaw_final_state": S_ASHLAR,
        "altar_block": BASILICA_ALTAR,
        "altar_global": (0, 8, 0),
        "footprint": (69, 32, 75),
    }
    return c, meta


# ---------------------------------------------------------------------------
# Slicing, Jigsaw Injection, Per-Piece Validation & 4-Rotation Assembly Check
# ---------------------------------------------------------------------------


def slice_and_inject_jigsaws(
    canvas: GlobalArenaCanvas,
    meta: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Slices a global arena canvas into 9 <=32x32x32 Jigsaw pieces with hidden Y=2 connectors."""
    struct_id = meta["structure_id"]
    nbt_prefix = meta["nbt_prefix"]
    slices: dict[str, tuple[int, int, int, int]] = meta["slices"]
    final_state: str = meta["jigsaw_final_state"]

    pieces: dict[str, dict[str, Any]] = {}
    for pname, (x0, x1, z0, z1) in slices.items():
        sx = x1 - x0 + 1
        sy = canvas.sy
        sz = z1 - z0 + 1
        local: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}
        for y in range(sy):
            for z in range(z0, z1 + 1):
                for x in range(x0, x1 + 1):
                    val = canvas.grid.get((x, y, z))
                    if val is not None:
                        local[(x - x0, y, z - z0)] = val
        pieces[pname] = {
            "name": pname,
            "nbt_name": f"{nbt_prefix}_{pname}",
            "bounds": (x0, x1, z0, z1),
            "size": (sx, sy, sz),
            "blocks": local,
            "jigsaws": [],
        }

    # Inject paired outgoing/incoming Jigsaw blocks at Y=2 inside solid foundation skirt!
    for idx, (parent, child, face, (gx, gy, gz)) in enumerate(meta["connections"]):
        dx, _, dz = DIR_DELTA[face]
        cgx, cgy, cgz = gx + dx, gy, gz + dz
        conn_tag = f"latexcraft:{nbt_prefix}_link_{idx}"
        child_pool = f"latexcraft:{struct_id}/{child}"

        p = pieces[parent]
        px0, _, pz0, _ = p["bounds"]
        plx, ply, plz = gx - px0, gy, gz - pz0
        assert 0 <= plx < p["size"][0] and 0 <= ply < p["size"][1] and 0 <= plz < p["size"][2], (
            f"Parent jigsaw out of bounds in {parent}: {(plx, ply, plz)}"
        )
        # Verify parent jigsaw lies strictly on the expected face
        if face == "north":
            assert plz == 0
        elif face == "south":
            assert plz == p["size"][2] - 1
        elif face == "west":
            assert plx == 0
        elif face == "east":
            assert plx == p["size"][0] - 1

        p_be = {
            "id": nbt_str("minecraft:jigsaw"),
            "name": nbt_str("minecraft:empty"),
            "target": nbt_str(conn_tag),
            "pool": nbt_str(child_pool),
            "final_state": nbt_str(final_state),
            "joint": nbt_str("aligned"),
            "selection_priority": nbt_int(10 - idx),
            "placement_priority": nbt_int(10 - idx),
        }
        p["blocks"][(plx, ply, plz)] = (V_JIGSAW, {"orientation": f"{face}_up"}, p_be)
        p["jigsaws"].append({
            "pos": (plx, ply, plz),
            "facing": face,
            "name": "minecraft:empty",
            "target": conn_tag,
            "pool": child_pool,
        })

        ch = pieces[child]
        cx0, _, cz0, _ = ch["bounds"]
        clx, cly, clz = cgx - cx0, cgy, cgz - cz0
        opp = OPPOSITE_DIR[face]
        assert 0 <= clx < ch["size"][0] and 0 <= cly < ch["size"][1] and 0 <= clz < ch["size"][2], (
            f"Child jigsaw out of bounds in {child}: {(clx, cly, clz)}"
        )
        if opp == "north":
            assert clz == 0
        elif opp == "south":
            assert clz == ch["size"][2] - 1
        elif opp == "west":
            assert clx == 0
        elif opp == "east":
            assert clx == ch["size"][0] - 1

        c_be = {
            "id": nbt_str("minecraft:jigsaw"),
            "name": nbt_str(conn_tag),
            "target": nbt_str("minecraft:empty"),
            "pool": nbt_str("minecraft:empty"),
            "final_state": nbt_str(final_state),
            "joint": nbt_str("aligned"),
            "selection_priority": nbt_int(0),
            "placement_priority": nbt_int(0),
        }
        ch["blocks"][(clx, cly, clz)] = (V_JIGSAW, {"orientation": f"{opp}_up"}, c_be)
        ch["jigsaws"].append({
            "pos": (clx, cly, clz),
            "facing": opp,
            "name": conn_tag,
            "target": "minecraft:empty",
            "pool": "minecraft:empty",
        })

    return pieces


def validate_piece_connectivity(pieces: dict[str, dict[str, Any]], struct_id: str) -> None:
    """Enforces 100% 6-neighbor connectivity to Y=0 foundation skirt on EVERY individual piece."""
    for pname, p in pieces.items():
        sx, sy, sz = p["size"]
        blocks = p["blocks"]
        non_air = {pos for pos, (bid, _, _) in blocks.items() if bid != AIR}
        y0 = {pos for pos in non_air if pos[1] == 0}
        min_y0 = max(4, min(sx, sz))
        assert len(y0) >= min_y0, f"[{struct_id}/{pname}] weak y=0 skirt: {len(y0)} < {min_y0}"

        visited = set(y0)
        q = collections.deque(y0)
        while q:
            x, y, z = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (x + dx, y + dy, z + dz)
                if nb in non_air and nb not in visited:
                    visited.add(nb)
                    q.append(nb)

        floating = sorted(non_air - visited)
        if floating:
            sample = [(pos, blocks[pos][0]) for pos in floating[:8]]
            raise AssertionError(
                f"[{struct_id}/{pname}] Found {len(floating)} floating/disconnected blocks in piece! Sample={sample}"
            )


def validate_palettes(pieces: dict[str, dict[str, Any]], struct_id: str) -> set[str]:
    """Verifies every palette block ID exists in assets/latexcraft/blockstates, vanilla, or Wave 2 altars."""
    known_latex = {f"latexcraft:{p.stem}" for p in (ASSETS_ROOT / "blockstates").glob("*.json")}
    known_latex |= WAVE2_SUMMON_ALTARS
    used_blocks: set[str] = set()
    for pname, p in pieces.items():
        for pos, (bid, props, _) in p["blocks"].items():
            used_blocks.add(bid)
            if bid.startswith("latexcraft:"):
                assert bid in known_latex, f"[{struct_id}/{pname}] Unknown latexcraft block at {pos}: {bid}"
            elif bid.startswith("minecraft:"):
                assert bid in VALID_VANILLA_BLOCKS, f"[{struct_id}/{pname}] Unexpected vanilla block at {pos}: {bid}"
                assert bid != "minecraft:chain", f"[{struct_id}/{pname}] Forbidden legacy minecraft:chain!"
            else:
                raise AssertionError(f"[{struct_id}/{pname}] Unexpected namespace at {pos}: {bid}")
            # Verify no prop/brazier/chest/wall sits directly atop scorched chrome grating or non-full blocks
            if bid in {
                D_BRAZIER_CRIMSON, D_BRAZIER_BLACK, D_BANNER_TOTEM, D_RUNE_PEDESTAL,
                D_EFFIGY_STATUE, D_OFFERING_BASIN, D_CONDUIT_OBELISK, D_LECTERN,
                D_CRUCIBLE_VAT, D_SEAL_MONOLITH, D_TROPHY_PLINTH, D_LOCKBOX,
                D_RESONANCE_BELL, V_CHEST, CALDERA_ALTAR, BASILICA_ALTAR,
            } | WALL_IDS:
                below = p["blocks"].get((pos[0], pos[1] - 1, pos[2]))
                below_id = below[0] if below else AIR
                assert below_id not in (AIR, S_GRATING, F_MOLTEN_LATEX, D_VELVET_CARPET) and not below_id.endswith("_stairs") and not below_id.endswith("_slab"), (
                    f"[{struct_id}/{pname}] Block {bid} at {pos} rests on non-full block {below_id}!"
                )
    return used_blocks


def _rot_dir(d: str, rot: int) -> str:
    for _ in range(rot % 4):
        d = CW_DIR[d]
    return d


def _rot_pos(x: int, y: int, z: int, sx: int, sz: int, rot: int) -> tuple[int, int, int]:
    """Minecraft StructureTemplate Rotation around Y (CLOCKWISE_90 = rot 1, etc.)."""
    r = rot % 4
    if r == 0:
        return (x, y, z)
    if r == 1:
        return (sz - 1 - z, y, x)
    if r == 2:
        return (sx - 1 - x, y, sz - 1 - z)
    return (z, y, sx - 1 - x)


def _rot_size(sx: int, sy: int, sz: int, rot: int) -> tuple[int, int, int]:
    return (sx, sy, sz) if rot % 2 == 0 else (sz, sy, sx)


def simulate_jigsaw_assembly_all_rotations(
    pieces: dict[str, dict[str, Any]],
    meta: dict[str, Any],
) -> None:
    """Simulates MC 26.4 JigsawPlacement across all 4 start rotations (0/90/180/270) verifying 9/9 placement & 0 overlaps."""
    struct_id = meta["structure_id"]
    start_name = meta["start_piece"]
    pool_to_piece = {f"latexcraft:{struct_id}/{pname}": pname for pname in pieces}
    exp_w, exp_h, exp_l = meta["footprint"]

    for start_rot in range(4):
        placed: dict[str, tuple[tuple[int, int, int], int, tuple[int, int, int]]] = {}
        # (origin_xyz, rot, rot_size)
        s0 = pieces[start_name]
        placed[start_name] = ((0, 0, 0), start_rot, _rot_size(*s0["size"], start_rot))
        queue = collections.deque([start_name])

        while queue:
            cur_name = queue.popleft()
            cur_p = pieces[cur_name]
            (ox, oy, oz), crot, _ = placed[cur_name]
            sx, sy, sz = cur_p["size"]

            for j in cur_p["jigsaws"]:
                if j["pool"] == "minecraft:empty":
                    continue
                child_name = pool_to_piece[j["pool"]]
                child_p = pieces[child_name]
                csx, csy, csz = child_p["size"]

                # World position & facing of parent jigsaw
                rx, ry, rz = _rot_pos(*j["pos"], sx, sz, crot)
                wx, wy, wz = ox + rx, oy + ry, oz + rz
                wface = _rot_dir(j["facing"], crot)
                dx, _, dz = DIR_DELTA[wface]
                target_world = (wx + dx, wy, wz + dz)
                needed_child_face = OPPOSITE_DIR[wface]

                # Find matching incoming jigsaw on child
                incoming = [cj for cj in child_p["jigsaws"] if cj["name"] == j["target"]]
                assert len(incoming) == 1, f"{struct_id}: expected 1 incoming jigsaw for {j['target']} in {child_name}"
                cj = incoming[0]

                # Find rotation of child so _rot_dir(cj["facing"], ch_rot) == needed_child_face
                matched_rot = None
                for cand_rot in range(4):
                    if _rot_dir(cj["facing"], cand_rot) == needed_child_face:
                        matched_rot = cand_rot
                        break
                assert matched_rot is not None
                crx, cry, crz = _rot_pos(*cj["pos"], csx, csz, matched_rot)
                ch_origin = (target_world[0] - crx, target_world[1] - cry, target_world[2] - crz)
                ch_rsize = _rot_size(csx, csy, csz, matched_rot)

                # Check AABB non-overlap against every already-placed piece
                ax0, ay0, az0 = ch_origin
                ax1, ay1, az1 = ax0 + ch_rsize[0] - 1, ay0 + ch_rsize[1] - 1, az0 + ch_rsize[2] - 1
                for other_name, ((bx0, by0, bz0), _, (bsx, bsy, bsz)) in placed.items():
                    bx1, by1, bz1 = bx0 + bsx - 1, by0 + bsy - 1, bz0 + bsz - 1
                    overlap = not (ax1 < bx0 or ax0 > bx1 or ay1 < by0 or ay0 > by1 or az1 < bz0 or az0 > bz1)
                    assert not overlap, (
                        f"[{struct_id} rot={start_rot}] Overlap between {child_name} and {other_name}!"
                    )

                placed[child_name] = (ch_origin, matched_rot, ch_rsize)
                queue.append(child_name)

        assert len(placed) == len(pieces), (
            f"[{struct_id} rot={start_rot}] Placed {len(placed)}/{len(pieces)} pieces!"
        )
        # Check assembled global bounding box matches expected colossal footprint!
        min_x = min(o[0] for o, _, _ in placed.values())
        min_y = min(o[1] for o, _, _ in placed.values())
        min_z = min(o[2] for o, _, _ in placed.values())
        max_x = max(o[0] + sz[0] - 1 for o, _, sz in placed.values())
        max_y = max(o[1] + sz[1] - 1 for o, _, sz in placed.values())
        max_z = max(o[2] + sz[2] - 1 for o, _, sz in placed.values())
        span = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)
        expected_span = (exp_w, exp_h, exp_l) if start_rot % 2 == 0 else (exp_l, exp_h, exp_w)
        assert span == expected_span, f"[{struct_id} rot={start_rot}] Span {span} != expected {expected_span}"


# ---------------------------------------------------------------------------
# Strict MC 26.4 Chest Loot Tables (Zero Duplicates, Singular modifier)
# ---------------------------------------------------------------------------


def _item_entry(item_id: str, weight: int, min_c: int | None = None, max_c: int | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"type": "minecraft:item", "name": item_id, "weight": weight}
    if min_c is not None and max_c is not None:
        e["modifier"] = {
            "type": "minecraft:set_count",
            "count": min_c if min_c == max_c else {"type": "minecraft:uniform", "min": min_c, "max": max_c},
        }
    return e


def build_loot_tables() -> dict[str, dict[str, Any]]:
    tables: dict[str, dict[str, Any]] = {}

    # 1. Caldera Crucible — North Sanctum Treasury (Age 9+ Apex Boss Arena Reward)
    tables[f"chests/{CALDERA_ID}/sanctum"] = {
        "type": "minecraft:chest",
        "random_sequence": f"latexcraft:chests/{CALDERA_ID}/sanctum",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    _item_entry("latexcraft:vulcanite_ingot", 12, 3, 7),
                    _item_entry("latexcraft:abyssal_latexite_ingot", 10, 2, 5),
                    _item_entry("latexcraft:aether_elastomer_shard", 6, 1, 3),
                    _item_entry("latexcraft:obsidian_quartz_shard", 10, 3, 6),
                    _item_entry("latexcraft:molten_latex_bucket", 8),
                    _item_entry("latexcraft:rubber_steel_blade", 5),
                    _item_entry("latexcraft:rubber_steel_maul", 5),
                    _item_entry("latexcraft:rubber_steel_chestplate", 4),
                    _item_entry("latexcraft:obsidian_relic_pedestal", 4),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
                "entries": [
                    _item_entry("latexcraft:processed_latex_orb", 12, 3, 6),
                    _item_entry("latexcraft:rubber_steel_ingot", 12, 5, 10),
                    _item_entry("latexcraft:ferro_polymer_plate", 10, 2, 5),
                    _item_entry("latexcraft:vulcanite_crystal", 10, 3, 6),
                    _item_entry("latexcraft:vulcanized_rubber", 10, 6, 12),
                    _item_entry("latexcraft:black_liquid_latex_bucket", 6),
                    _item_entry("latexcraft:v3_struct_arena_sealed_trim", 6, 2, 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    _item_entry("minecraft:diamond", 8, 2, 4),
                    _item_entry("minecraft:netherite_scrap", 4, 1, 2),
                    _item_entry("minecraft:golden_apple", 8, 1, 3),
                    _item_entry("minecraft:enchanted_golden_apple", 2),
                    _item_entry("minecraft:blaze_rod", 8, 3, 6),
                    _item_entry("minecraft:obsidian", 10, 6, 12),
                ],
            },
        ],
    }

    # 2. Caldera Crucible — Colonnade Crucible Cache
    tables[f"chests/{CALDERA_ID}/crucible_cache"] = {
        "type": "minecraft:chest",
        "random_sequence": f"latexcraft:chests/{CALDERA_ID}/crucible_cache",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    _item_entry("latexcraft:raw_vulcanite", 12, 4, 8),
                    _item_entry("latexcraft:ferro_polymer_ingot", 10, 3, 6),
                    _item_entry("latexcraft:chrome_ferrite_plate", 8, 2, 5),
                    _item_entry("latexcraft:chain_bolas", 8, 2, 4),
                    _item_entry("latexcraft:tactical_gas_mask", 4),
                    _item_entry("latexcraft:molten_latex_bucket", 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    _item_entry("latexcraft:latex_sheet", 12, 5, 10),
                    _item_entry("latexcraft:steel_ring", 10, 3, 7),
                    _item_entry("latexcraft:filter_cartridge", 8, 1, 3),
                    _item_entry("latexcraft:vulcanite_block", 5, 1, 2),
                    _item_entry("minecraft:diamond", 6, 1, 3),
                    _item_entry("minecraft:golden_apple", 6, 1, 2),
                ],
            },
        ],
    }

    # 3. Fanatic Basilica — North High-Choir Sanctum Treasury (Age 9+ Apex Boss Arena Reward)
    tables[f"chests/{BASILICA_ID}/sanctum"] = {
        "type": "minecraft:chest",
        "random_sequence": f"latexcraft:chests/{BASILICA_ID}/sanctum",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    _item_entry("latexcraft:cinnabar_crystal", 12, 3, 7),
                    _item_entry("latexcraft:prismatic_amber_gem", 10, 2, 5),
                    _item_entry("latexcraft:aether_elastomer_shard", 6, 1, 3),
                    _item_entry("latexcraft:elastium_ingot", 10, 3, 6),
                    _item_entry("latexcraft:cult_goo_glaive", 5),
                    _item_entry("latexcraft:rubber_rope_launcher", 5),
                    _item_entry("latexcraft:rubber_steel_helmet", 4),
                    _item_entry("latexcraft:obsidian_relic_pedestal", 4),
                    _item_entry("latexcraft:v3_decor_boss_trophy_plinth", 4),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 3, "max": 4},
                "entries": [
                    _item_entry("latexcraft:processed_latex_orb", 12, 3, 6),
                    _item_entry("latexcraft:rubber_steel_ingot", 12, 5, 10),
                    _item_entry("latexcraft:cured_resin_amber_block", 10, 2, 5),
                    _item_entry("latexcraft:amethyst_latex_geode_core", 8, 1, 3),
                    _item_entry("latexcraft:polished_obsidian_quartz", 10, 3, 6),
                    _item_entry("latexcraft:crimson_crystal_cluster", 8, 2, 5),
                    _item_entry("latexcraft:v3_struct_crimson_rune_tile", 6, 2, 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    _item_entry("minecraft:diamond", 8, 2, 4),
                    _item_entry("minecraft:netherite_scrap", 4, 1, 2),
                    _item_entry("minecraft:golden_apple", 8, 1, 3),
                    _item_entry("minecraft:enchanted_golden_apple", 2),
                    _item_entry("minecraft:amethyst_shard", 10, 5, 10),
                    _item_entry("minecraft:gold_ingot", 10, 5, 10),
                ],
            },
        ],
    }

    # 4. Fanatic Basilica — Transept Choir Reliquary
    tables[f"chests/{BASILICA_ID}/choir_reliquary"] = {
        "type": "minecraft:chest",
        "random_sequence": f"latexcraft:chests/{BASILICA_ID}/choir_reliquary",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    _item_entry("latexcraft:cinnabar_dust", 12, 4, 8),
                    _item_entry("latexcraft:elastium_sheet", 10, 3, 6),
                    _item_entry("latexcraft:phosphor_crystal", 8, 2, 5),
                    _item_entry("latexcraft:v3_decor_chain_censer", 6, 1, 2),
                    _item_entry("latexcraft:v3_decor_rose_window", 6, 1, 2),
                    _item_entry("latexcraft:liquid_goo_bucket", 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    _item_entry("latexcraft:vulcanized_rubber", 12, 5, 10),
                    _item_entry("latexcraft:rose_crystal_spire", 10, 2, 4),
                    _item_entry("latexcraft:chain_bolas", 8, 2, 4),
                    _item_entry("latexcraft:cinnabar_resin_block", 6, 1, 2),
                    _item_entry("minecraft:diamond", 6, 1, 3),
                    _item_entry("minecraft:golden_apple", 6, 1, 2),
                ],
            },
        ],
    }

    # Validate zero duplicate items within/across pools and 100% existing latex items
    valid_latex_items = {f"latexcraft:{p.stem}" for p in (ASSETS_ROOT / "items").glob("*.json")}
    for rel, doc in tables.items():
        raw = json.dumps(doc)
        assert '"functions"' not in raw and '"function"' not in raw and '"conditions"' not in raw
        seen_all: set[str] = set()
        for pool in doc["pools"]:
            for e in pool["entries"]:
                nm = e["name"]
                assert nm not in seen_all, f"Duplicate item {nm} in loot table {rel}"
                seen_all.add(nm)
                assert nm != "latexcraft:latex_tree_seeds", f"Forbidden seed leak in {rel}"
                if nm.startswith("latexcraft:"):
                    assert nm in valid_latex_items, f"Unknown latexcraft item {nm} in {rel}"

    return tables


# ---------------------------------------------------------------------------
# Worldgen Structure, Template Pools, Structure Set, Biome Tags & Fragment
# ---------------------------------------------------------------------------


def write_arena_worldgen(
    pieces: dict[str, dict[str, Any]],
    meta: dict[str, Any],
    spawn_overrides: dict[str, Any],
) -> None:
    struct_id = meta["structure_id"]
    start_piece = meta["start_piece"]

    # 1. Write all 9 .nbt files directly under data/latexcraft/structure/v3_boss_arena_{caldera,basilica}_*.nbt
    struct_dir = DATA_ROOT / "structure"
    struct_dir.mkdir(parents=True, exist_ok=True)
    for pname, p in pieces.items():
        nbt_bytes = _piece_to_nbt_bytes(p["nbt_name"], *p["size"], p["blocks"])
        (struct_dir / f"{p['nbt_name']}.nbt").write_bytes(nbt_bytes)

    # 2. Write all 9 template_pool JSONs
    pool_dir = DATA_ROOT / "worldgen" / "template_pool" / struct_id
    pool_dir.mkdir(parents=True, exist_ok=True)
    for pname, p in pieces.items():
        pool_file_name = "start.json" if pname == start_piece else f"{pname}.json"
        pool_doc = {
            "fallback": "minecraft:empty",
            "elements": [
                {
                    "weight": 1,
                    "element": {
                        "element_type": "minecraft:single_pool_element",
                        "location": f"latexcraft:{p['nbt_name']}",
                        "processors": {"processors": []},
                        "projection": "rigid",
                    },
                }
            ],
        }
        write_json_clean(pool_dir / pool_file_name, pool_doc)

    # 3. Write worldgen/structure/<struct_id>.json
    struct_doc = {
        "type": "minecraft:jigsaw",
        "biomes": f"#latexcraft:has_structure/{struct_id}",
        "liquid_settings": "ignore_waterlogging",
        "max_distance_from_center": 80,
        "project_start_to_heightmap": "WORLD_SURFACE_WG",
        "size": 3,
        "spawn_overrides": spawn_overrides,
        "start_height": {"absolute": -6},
        "start_pool": f"latexcraft:{struct_id}/start",
        "step": "surface_structures",
        "terrain_adaptation": "beard_thin",
        "use_expansion_hack": False,
    }
    write_json_clean(DATA_ROOT / "worldgen" / "structure" / f"{struct_id}.json", struct_doc)


def write_structure_set_and_fragment() -> None:
    # Verify salt uniqueness across all existing structure_sets & CristelLib configs
    existing_salts: set[int] = set()
    for base in (DATA_ROOT / "worldgen" / "structure_set", REPO_ROOT / "config" / "cristellib"):
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.name != "v3_boss_arenas_1.json":
                txt = p.read_text(encoding="utf-8", errors="ignore")
                for m in re.finditer(r'salt"?\s*:\s*(\d+)', txt):
                    existing_salts.add(int(m.group(1)))
    assert STRUCTURE_SET_SALT not in existing_salts, f"Salt collision: {STRUCTURE_SET_SALT}!"

    # Verify all routed biomes exist on disk
    disk_biomes = {
        f"latexcraft:{p.stem}"
        for p in (DATA_ROOT / "worldgen" / "biome").glob("*.json")
        if not p.name.startswith("_")
    }
    for b in CALDERA_BIOMES + BASILICA_BIOMES:
        assert b in disk_biomes, f"Routed biome missing on disk: {b}"

    # Write worldgen/structure_set/v3_boss_arenas_1.json
    ss_doc = {
        "placement": {
            "type": "minecraft:random_spread",
            "exclusion_zone": {
                "chunk_count": 8,
                "other_set": "latexcraft:mega_boss_dungeons",
            },
            "salt": STRUCTURE_SET_SALT,
            "separation": 54,
            "spacing": 104,
        },
        "structures": [
            {"structure": f"latexcraft:{CALDERA_ID}", "weight": 1},
            {"structure": f"latexcraft:{BASILICA_ID}", "weight": 1},
        ],
    }
    write_json_clean(DATA_ROOT / "worldgen" / "structure_set" / "v3_boss_arenas_1.json", ss_doc)

    # Write exclusive has_structure biome tags directly (also declared in lc2_str_boss_1.json!)
    write_json_clean(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{CALDERA_ID}.json",
        {"replace": False, "values": sorted(CALDERA_BIOMES)},
    )
    write_json_clean(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{BASILICA_ID}.json",
        {"replace": False, "values": sorted(BASILICA_BIOMES)},
    )

    # Write fragment tools/v3_fragments/lc2_str_boss_1.json (strictly V3_FRAGMENT_SCHEMA.md compliant!)
    frag_doc = {
        "schema_version": 1,
        "worker": "lc2-str-boss-1",
        "lang_en": {
            f"structure.latexcraft.{CALDERA_ID}": "Caldera Crucible Boss Arena",
            f"structure.latexcraft.{BASILICA_ID}": "Grand Fanatic Basilica Boss Arena",
        },
        "lang_it": {
            f"structure.latexcraft.{CALDERA_ID}": "Arena del Boss Crogiolo della Caldera in Lattice",
            f"structure.latexcraft.{BASILICA_ID}": "Grande Basilica Fanatica Arena del Boss in Lattice",
        },
        "tags": {
            "latexcraft:worldgen/structure/v3_boss_arenas": [
                f"latexcraft:{CALDERA_ID}",
                f"latexcraft:{BASILICA_ID}",
            ],
            f"latexcraft:worldgen/biome/has_structure/{CALDERA_ID}": sorted(CALDERA_BIOMES),
            f"latexcraft:worldgen/biome/has_structure/{BASILICA_ID}": sorted(BASILICA_BIOMES),
        },
    }
    write_json_clean(SCRIPT_DIR / "v3_fragments" / "lc2_str_boss_1.json", frag_doc)


def main() -> None:
    print("=== Generating LatexCraft Wave 2 Colossal Boss Mega-Arenas (lc2-str-boss-1) ===")

    # 1. Build & validate loot tables first
    loot_tables = build_loot_tables()
    for rel, doc in loot_tables.items():
        write_json_clean(DATA_ROOT / "loot_table" / f"{rel}.json", doc)
    print(f"Wrote {len(loot_tables)} strict MC 26.4 chest loot tables.")

    # 2. Build Caldera Crucible (Obsidian Latex Leviathan)
    caldera_canvas, caldera_meta = build_caldera_crucible()
    caldera_pieces = slice_and_inject_jigsaws(caldera_canvas, caldera_meta)
    validate_piece_connectivity(caldera_pieces, CALDERA_ID)
    caldera_palette = validate_palettes(caldera_pieces, CALDERA_ID)
    simulate_jigsaw_assembly_all_rotations(caldera_pieces, caldera_meta)

    caldera_spawns = {
        "monster": {
            "bounding_box": "piece",
            "spawns": [
                {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 6},
                {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 5},
                {"type": "latexcraft:abyssal_goo_hound", "count": 1, "weight": 4},
            ],
        }
    }
    write_arena_worldgen(caldera_pieces, caldera_meta, caldera_spawns)

    # Verify altar exists in core piece
    caldera_core = caldera_pieces["core"]["blocks"]
    caldera_altar_local = [pos for pos, (bid, _, _) in caldera_core.items() if bid == CALDERA_ALTAR]
    assert caldera_altar_local == [(13, 8, 13)], f"Unexpected Caldera altar coords: {caldera_altar_local}"
    caldera_sealed_cnt = sum(
        1 for p in caldera_pieces.values() for bid, _, _ in p["blocks"].values() if bid == S_SEALED_TRIM
    )
    caldera_molten_cnt = sum(
        1 for p in caldera_pieces.values() for bid, _, _ in p["blocks"].values() if bid == F_MOLTEN_LATEX
    )
    caldera_chest_cnt = sum(
        1 for p in caldera_pieces.values() for bid, _, _ in p["blocks"].values() if bid == V_CHEST
    )
    print(
        f"[OK] {CALDERA_ID}: footprint={caldera_meta['footprint']}, pieces={len(caldera_pieces)}, "
        f"altar_local={caldera_altar_local[0]} (global={caldera_meta['altar_global']}), "
        f"sealed_trim={caldera_sealed_cnt}, molten_blocks={caldera_molten_cnt}, "
        f"chests={caldera_chest_cnt}, unique_blocks={len(caldera_palette)}"
    )

    # 3. Build Fanatic Basilica (Arch-Zealot High Inquisitor)
    basilica_canvas, basilica_meta = build_fanatic_basilica()
    basilica_pieces = slice_and_inject_jigsaws(basilica_canvas, basilica_meta)
    validate_piece_connectivity(basilica_pieces, BASILICA_ID)
    basilica_palette = validate_palettes(basilica_pieces, BASILICA_ID)
    simulate_jigsaw_assembly_all_rotations(basilica_pieces, basilica_meta)

    basilica_spawns = {
        "monster": {
            "bounding_box": "piece",
            "spawns": [
                {
                    "type": "latexcraft:latex_cultist",
                    "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2},
                    "weight": 7,
                },
                {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 5},
                {"type": "latexcraft:abyssal_goo_hound", "count": 1, "weight": 4},
            ],
        }
    }
    write_arena_worldgen(basilica_pieces, basilica_meta, basilica_spawns)

    basilica_crossing = basilica_pieces["crossing"]["blocks"]
    basilica_altar_local = [pos for pos, (bid, _, _) in basilica_crossing.items() if bid == BASILICA_ALTAR]
    assert basilica_altar_local == [(13, 8, 13)], f"Unexpected Basilica altar coords: {basilica_altar_local}"
    basilica_sealed_cnt = sum(
        1 for p in basilica_pieces.values() for bid, _, _ in p["blocks"].values() if bid == S_SEALED_TRIM
    )
    basilica_rose_cnt = sum(
        1 for p in basilica_pieces.values() for bid, _, _ in p["blocks"].values() if bid == D_ROSE_WINDOW
    )
    basilica_censer_cnt = sum(
        1 for p in basilica_pieces.values() for bid, _, _ in p["blocks"].values() if bid in (D_CHAIN_CENSER, D_BONE_CHANDELIER, D_CAGE_LANTERN)
    )
    basilica_chest_cnt = sum(
        1 for p in basilica_pieces.values() for bid, _, _ in p["blocks"].values() if bid == V_CHEST
    )
    print(
        f"[OK] {BASILICA_ID}: footprint={basilica_meta['footprint']}, pieces={len(basilica_pieces)}, "
        f"altar_local={basilica_altar_local[0]} (global={basilica_meta['altar_global']}), "
        f"sealed_trim={basilica_sealed_cnt}, rose_window={basilica_rose_cnt}, "
        f"suspended_censers={basilica_censer_cnt}, chests={basilica_chest_cnt}, unique_blocks={len(basilica_palette)}"
    )

    # 4. Write structure_set, biome tags & fragment
    write_structure_set_and_fragment()
    print(f"[OK] structure_set v3_boss_arenas_1.json (spacing=104, sep=54, salt={STRUCTURE_SET_SALT}) & lc2_str_boss_1.json written.")
    print("=== ALL CHECKS PASSED: 0 floating blocks, 0 overlap across 4 rotations, 0 invalid palette blocks! ===")


if __name__ == "__main__":
    main()
