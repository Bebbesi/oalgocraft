#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Piece Jigsaw Boss Mega-Arena Generator (Wave 2 — lc2-str-boss-2)

Builds 2 colossal, combat-playable Boss Mega-Structures for LatexCraft V3:
  1) latexcraft:v3_boss_arena_abyssal_maw    (for latexcraft:v3_abyssal_kraken_empress)
     - Assembled footprint: 73 x 38 x 73 across 9 interlocking Jigsaw .nbt pieces (all <= 43x38x43)
     - Center summon altar: latexcraft:v3_kraken_summon_altar (facing=south, waterlogged=false,
       latex_fluid=black_latex) at canvas (36, 8, 36) / core-local (21, 8, 21)
     - Gigantic sunken bioluminescent deep-sea colosseum framed by phosphor masonry ribs,
       watertight v3_struct_abyssal_dome_glass air-pocket observation galleries & dry reward vault,
       8 glowing coral pillars, fluid-logged thermal vents & double jelly-lantern rings,
       34-diameter x 19-deep unobstructed black-latex swimming cylinder for 3D underwater combat!
     - Routed to v3_aqua_* deep trench & bioluminescent reef biomes via OCEAN_FLOOR_WG.

  2) latexcraft:v3_boss_arena_titan_foundry  (for latexcraft:v3_ferro_juggernaut)
     - Assembled footprint: 73 x 38 x 73 across 9 interlocking Jigsaw .nbt pieces (all <= 43x38x43)
     - Center summon altar: latexcraft:v3_juggernaut_summon_altar (facing=south, waterlogged=false)
       at canvas (36, 8, 36) / core-local (21, 8, 21)
     - Colossal steel-rubber industrial mech-foundry hall with overhead steel gantry girders &
       crane bridge, recessed molten-latex forge pits under scorched chrome grating bridges,
       6-way connected pressurized pipe manifolds, armored blast windows, hazard beacons,
       reinforced ferro-polymer 41x41 arena floor (18 blocks vertical clearance!), south blast
       gatehouse, east/west forge & manifold wings, north reactor core & sovereign reward vault!
     - Routed to v3_crys_* chrome/containment/monolith biomes via WORLD_SURFACE_WG.

Also generates:
  - data/latexcraft/structure/v3_boss_arena_{abyssal,foundry}_*.nbt (18 pieces)
  - data/latexcraft/worldgen/template_pool/v3_boss_arena_{abyssal_maw,titan_foundry}/*.json (18 pools)
  - data/latexcraft/worldgen/structure/v3_boss_arena_{abyssal_maw,titan_foundry}.json (2 structures)
  - data/latexcraft/worldgen/structure_set/v3_boss_arenas_2.json (spacing=104, sep=54, salt=1847293617)
  - data/latexcraft/tags/worldgen/biome/has_structure/v3_boss_arena_{abyssal_maw,titan_foundry}.json
  - data/latexcraft/loot_table/chests/v3_boss_arena_{abyssal_maw,titan_foundry}/{vault,gallery|armory}.json
  - tools/v3_fragments/lc2_str_boss_2.json (UTF-8 no BOM, LF, singular tags incl. #latexcraft:v3_boss_arenas)

Self-verifies every engineering invariant before exit:
  - MC 26.4 native NBT (DataVersion=5136, lowercase id/properties, mtime=0 gzip)
  - 0 invalid block IDs or blockstate properties
  - 0 floating/disconnected blocks per individual piece (6-neighbor BFS from y=0)
  - Full 4-rotation 3D Jigsaw assembly simulation (0 bounding-box overlaps, exact 73x38x73 span)
  - 100% v3_struct_arena_sealed_trim containment inside each boss's unsealArenaBox
  - Generous unobstructed boss combat clearance & 3D player reachability to altar + all chests
  - Strict MC 26.4 loot table schema (modifier, random_sequence, >=3 pools, 0 dupes, 0 junk)
"""

from __future__ import annotations

import collections
import gzip
import io
import json
import math
import pathlib
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nbt_io  # noqa: E402

MOD_ROOT = SCRIPT_DIR.parent
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / "latexcraft"
ASSETS_ROOT = RES_ROOT / "assets" / "latexcraft"

DATA_VERSION = 5136  # Minecraft 26.4
STRUCTURE_SET_ID = "v3_boss_arenas_2"
STRUCTURE_SET_SALT = 1847293617
STRUCTURE_SET_SPACING = 104
STRUCTURE_SET_SEPARATION = 54

CANVAS_SX = 73
CANVAS_SY = 38
CANVAS_SZ = 73
CENTER_X = 36
CENTER_Z = 36
FLOOR_Y = 6
ALTAR_Y = 8

# Slice definitions across the 73x38x73 unified canvas:
#   X bands: [0..14] (15), [15..57] (43), [58..72] (15)
#   Z bands: [0..14] (15), [15..57] (43), [58..72] (15)
SLICE_LAYOUT: list[tuple[str, str, int, int, int, int, int]] = [
    # (role, pool_name, x0, x1_incl, z0, z1_incl, sy)
    ("core", "start", 15, 57, 15, 57, 38),
    ("north", "north_vault", 15, 57, 0, 14, 36),
    ("south", "south_gate", 15, 57, 58, 72, 36),
    ("west", "west_wing", 0, 14, 15, 57, 36),
    ("east", "east_wing", 58, 72, 15, 57, 36),
    ("nw", "nw_bastion", 0, 14, 0, 14, 34),
    ("ne", "ne_bastion", 58, 72, 0, 14, 34),
    ("sw", "sw_bastion", 0, 14, 58, 72, 34),
    ("se", "se_bastion", 58, 72, 58, 72, 34),
]

ABYSSAL_BIOMES = [
    "latexcraft:v3_aqua_bioluminescent_trench",
    "latexcraft:v3_aqua_luminous_kelp_abyss",
    "latexcraft:v3_aqua_abyssal_thermal_chimneys",
    "latexcraft:v3_aqua_midnight_jellyfish_sea",
    "latexcraft:v3_aqua_neon_coral_goo_reef",
    "latexcraft:v3_aqua_sunken_resin_atoll",
]

FOUNDRY_BIOMES = [
    "latexcraft:v3_crys_chrome_monolith_plains",
    "latexcraft:v3_crys_shattered_containment_grounds",
    "latexcraft:v3_crys_electro_polymer_marsh",
    "latexcraft:v3_crys_sovereign_crown_plateau",
    "latexcraft:v3_crys_mirror_gloss_salt_flats",
    "latexcraft:v3_crys_fanatic_cathedral_wastes",
]

# Confirmed Wave 2 Boss Altar Contracts (#3354 & #3355)
BOSS_ALTAR_CONTRACTS: dict[str, dict[str, set[str]]] = {
    "latexcraft:v3_kraken_summon_altar": {
        "facing": {"north", "south", "east", "west"},
        "waterlogged": {"false", "true"},
        "latex_fluid": {"none", "black_latex", "white_latex", "liquid_goo"},
    },
    "latexcraft:v3_juggernaut_summon_altar": {
        "facing": {"north", "south", "east", "west"},
        "waterlogged": {"false", "true"},
    },
}

VANILLA_ALLOWED_BLOCKS: dict[str, dict[str, set[str]]] = {
    "minecraft:air": {},
    "minecraft:structure_void": {},
    "minecraft:jigsaw": {
        "orientation": {
            "north_up", "south_up", "east_up", "west_up",
            "up_north", "up_south", "up_east", "up_west",
            "down_north", "down_south", "down_east", "down_west",
        }
    },
    "minecraft:chest": {
        "facing": {"north", "south", "east", "west"},
        "type": {"single", "left", "right"},
        "waterlogged": {"false", "true"},
    },
    "minecraft:iron_chain": {
        "axis": {"x", "y", "z"},
        "waterlogged": {"false", "true"},
    },
}


# ---------------------------------------------------------------------------
# Unified 3D Voxel Canvas
# ---------------------------------------------------------------------------


class VoxelCanvas:
    """73x38x73 3D architectural canvas storing (block_id, props_dict, be_nbt)."""

    def __init__(self, sx: int = CANVAS_SX, sy: int = CANVAS_SY, sz: int = CANVAS_SZ) -> None:
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.cells: dict[tuple[int, int, int], tuple[str, dict[str, str], nbt_io.NbtTag | None]] = {}

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

    def set(
        self,
        x: int,
        y: int,
        z: int,
        bid: str,
        props: dict[str, str] | None = None,
        be_nbt: nbt_io.NbtTag | None = None,
    ) -> None:
        if not self.in_bounds(x, y, z):
            return
        self.cells[(x, y, z)] = (bid, dict(props) if props else {}, be_nbt)

    def clear(self, x: int, y: int, z: int) -> None:
        self.cells.pop((x, y, z), None)

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str], nbt_io.NbtTag | None] | None:
        return self.cells.get((x, y, z))

    def get_id(self, x: int, y: int, z: int) -> str | None:
        c = self.cells.get((x, y, z))
        return c[0] if c is not None else None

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
        p = dict(props) if props else {}
        for y in range(max(0, y0), min(self.sy - 1, y1) + 1):
            for z in range(max(0, z0), min(self.sz - 1, z1) + 1):
                for x in range(max(0, x0), min(self.sx - 1, x1) + 1):
                    self.cells[(x, y, z)] = (bid, dict(p), None)

    def fill_air(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        self.fill(x0, y0, z0, x1, y1, z1, "minecraft:air")

    def place_chest(self, x: int, y: int, z: int, facing: str, loot_table: str) -> None:
        be = nbt_io.nbt_compound({
            "id": nbt_io.nbt_str("minecraft:chest"),
            "LootTable": nbt_io.nbt_str(loot_table),
        })
        self.set(
            x,
            y,
            z,
            "minecraft:chest",
            {"facing": facing, "type": "single", "waterlogged": "false"},
            be_nbt=be,
        )

    def place_bulkhead_door(self, x: int, y: int, z: int, facing: str, hinge: str = "left") -> None:
        self.set(
            x, y, z, "latexcraft:v3_decor_bulkhead_door",
            {"facing": facing, "half": "lower", "hinge": hinge, "open": "false", "powered": "false"},
        )
        self.set(
            x, y + 1, z, "latexcraft:v3_decor_bulkhead_door",
            {"facing": facing, "half": "upper", "hinge": hinge, "open": "false", "powered": "false"},
        )


def make_jigsaw_be(
    name: str,
    target: str,
    pool: str,
    final_state: str,
    joint: str = "aligned",
) -> nbt_io.NbtTag:
    return nbt_io.nbt_compound({
        "id": nbt_io.nbt_str("minecraft:jigsaw"),
        "name": nbt_io.nbt_str(name),
        "target": nbt_io.nbt_str(target),
        "pool": nbt_io.nbt_str(pool),
        "final_state": nbt_io.nbt_str(final_state),
        "joint": nbt_io.nbt_str(joint),
        "selection_priority": nbt_io.nbt_int(0),
        "placement_priority": nbt_io.nbt_int(0),
    })


def auto_connect_walls_and_pipes(canvas: VoxelCanvas) -> None:
    """Auto-compute exact wall (north/south/east/west/up) and pressurized pipe (6-way) states."""
    wall_ids = {
        "latexcraft:v3_struct_sunken_phosphor_wall",
        "latexcraft:v3_struct_ribbed_bulkhead_wall",
        "latexcraft:v3_struct_obsidian_fortress_wall",
    }
    pipe_connect_ids = {
        "latexcraft:v3_decor_pressurized_pipe",
        "latexcraft:v3_decor_pressurized_pipe_straight",
        "latexcraft:v3_decor_pressurized_pipe_elbow",
        "latexcraft:v3_decor_pressurized_pipe_valve",
        "latexcraft:v3_decor_fluid_manifold_hub",
        "latexcraft:v3_decor_specimen_tube",
        "latexcraft:v3_decor_pressure_gauge_panel",
    }
    non_wall_attach = {
        None,
        "minecraft:air",
        "minecraft:structure_void",
        "latexcraft:black_liquid_latex_block",
        "latexcraft:molten_latex_block",
        "minecraft:chest",
        "latexcraft:v3_decor_bulkhead_door",
    }

    updates: list[tuple[tuple[int, int, int], str, dict[str, str]]] = []
    for (x, y, z), (bid, props, _be) in canvas.cells.items():
        if bid in wall_ids:
            conns: dict[str, str] = {}
            above_id = canvas.get_id(x, y + 1, z)
            tall_above = above_id not in non_wall_attach and above_id not in wall_ids
            for dname, (dx, dz) in (("north", (0, -1)), ("south", (0, 1)), ("east", (1, 0)), ("west", (-1, 0))):
                nb = canvas.get_id(x + dx, y, z + dz)
                if nb not in non_wall_attach and not (nb and nb.startswith("latexcraft:v3_decor_")) and not (nb and nb.startswith("latexcraft:v3_flora_")):
                    conns[dname] = "tall" if tall_above else "low"
                else:
                    conns[dname] = "none"
            straight_ns = conns["north"] != "none" and conns["south"] != "none" and conns["east"] == "none" and conns["west"] == "none"
            straight_ew = conns["east"] != "none" and conns["west"] != "none" and conns["north"] == "none" and conns["south"] == "none"
            post_up = not (straight_ns or straight_ew) or above_id in wall_ids
            new_props = {
                "east": conns["east"],
                "north": conns["north"],
                "south": conns["south"],
                "up": "true" if post_up else "false",
                "waterlogged": props.get("waterlogged", "false"),
                "west": conns["west"],
            }
            updates.append(((x, y, z), bid, new_props))
        elif bid == "latexcraft:v3_decor_pressurized_pipe":
            new_props = {
                "down": "true" if canvas.get_id(x, y - 1, z) in pipe_connect_ids else "false",
                "east": "true" if canvas.get_id(x + 1, y, z) in pipe_connect_ids else "false",
                "north": "true" if canvas.get_id(x, y, z - 1) in pipe_connect_ids else "false",
                "pressurized": props.get("pressurized", "true"),
                "south": "true" if canvas.get_id(x, y, z + 1) in pipe_connect_ids else "false",
                "up": "true" if canvas.get_id(x, y + 1, z) in pipe_connect_ids else "false",
                "waterlogged": "false",
                "west": "true" if canvas.get_id(x - 1, y, z) in pipe_connect_ids else "false",
            }
            updates.append(((x, y, z), bid, new_props))

    for (x, y, z), bid, new_props in updates:
        canvas.set(x, y, z, bid, new_props)


# ---------------------------------------------------------------------------
# ARENA #1: v3_boss_arena_abyssal_maw (Kraken-Empress Sunken Colosseum)
# ---------------------------------------------------------------------------


def build_abyssal_maw_canvas() -> VoxelCanvas:
    """Sculpts the colossal 73x38x73 sunken bioluminescent colosseum for Kraken-Empress."""
    c = VoxelCanvas()

    # Palette constants
    PHOS_BRICK = "latexcraft:v3_struct_sunken_phosphor_bricks"
    PHOS_STAIRS = "latexcraft:v3_struct_sunken_phosphor_stairs"
    PHOS_SLAB = "latexcraft:v3_struct_sunken_phosphor_slab"
    PHOS_WALL = "latexcraft:v3_struct_sunken_phosphor_wall"
    CORAL_MASON = "latexcraft:v3_struct_coral_veined_masonry"
    OPAL_TILE = "latexcraft:v3_struct_opalescent_tile"
    DOME_GLASS = "latexcraft:v3_struct_abyssal_dome_glass"
    MOSAIC = "latexcraft:v3_struct_luminous_mosaic_floor"
    SANC_PILLAR = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
    SEALED_TRIM = "latexcraft:v3_struct_arena_sealed_trim"
    ABYSS_ROCK = "latexcraft:v3_geo_rock_abyssal_stone"
    PHOS_BLOCK = "latexcraft:phosphor_latexite_block"
    BLACK_LATEX = "latexcraft:black_liquid_latex_block"
    AIR = "minecraft:air"

    # Fluid-logged aquatic decor/geology/flora
    JELLY_LANTERN = "latexcraft:v3_decor_jelly_lantern"
    SONAR_BUOY = "latexcraft:v3_decor_abyssal_sonar_buoy"
    ANCHOR_PILLAR = "latexcraft:v3_decor_sunken_anchor_pillar"
    TIDE_BRAZIER = "latexcraft:v3_decor_tide_brazier"
    THERMAL_VENT = "latexcraft:v3_geo_spire_thermal_chimney_vent"
    PHOS_GEM_LG = "latexcraft:v3_geo_gem_phosphor_cluster_large"
    PHOS_GEM_MD = "latexcraft:v3_geo_gem_phosphor_cluster_medium"
    KELP = "latexcraft:v3_flora_aqua_neon_kelp"
    SEA_FAN = "latexcraft:v3_flora_aqua_phosphor_sea_fan"
    ANEMONE = "latexcraft:v3_flora_aqua_abyssal_anemone"
    CORAL_BRANCH = "latexcraft:v3_flora_aqua_glowing_coral_branch"
    TUBE_WORM = "latexcraft:v3_flora_aqua_thermal_tube_worm"
    JELLY_BLOOM = "latexcraft:v3_flora_aqua_jelly_bloom"

    # Dry dome-gallery decor
    RES_BELL = "latexcraft:v3_decor_crystal_resonance_bell"
    TROPHY_PLINTH = "latexcraft:v3_decor_boss_trophy_plinth"
    SEAL_MONO = "latexcraft:v3_decor_ancient_seal_monolith"
    CONDUIT_OB = "latexcraft:v3_decor_conduit_obelisk"
    SCONCE_BIOLUM = "latexcraft:v3_decor_wall_sconce_biolum"
    LECTERN = "latexcraft:v3_decor_ornate_temple_lectern"
    WAYSTONE = "latexcraft:v3_decor_illuminated_waystone"

    KRAKEN_ALTAR = "latexcraft:v3_kraken_summon_altar"
    FLUID_TOP_Y = 25  # 19 blocks deep fluid from y=7..25

    def logged_decor(facing: str = "north", mode: str = "1") -> dict[str, str]:
        return {"facing": facing, "latex_fluid": "black_latex", "mode": mode, "waterlogged": "false"}

    def dry_decor(facing: str = "north", mode: str = "1") -> dict[str, str]:
        return {"facing": facing, "mode": mode, "waterlogged": "false"}

    # 1. Deep Anti-Floating Foundation Skirt (y=0..6) covering colosseum + all 4 wings + 4 bastions
    for z in range(CANVAS_SZ):
        for x in range(CANVAS_SX):
            dx = x - CENTER_X
            dz = z - CENTER_Z
            r = math.hypot(dx, dz)
            in_main = r <= 35.2
            in_cardinal = (abs(dx) <= 18 and abs(dz) <= 35) or (abs(dz) <= 18 and abs(dx) <= 35)
            in_corner = (abs(dx) >= 22 and abs(dx) <= 34 and abs(dz) >= 22 and abs(dz) <= 34)
            if not (in_main or in_cardinal or in_corner):
                continue
            for y in range(0, FLOOR_Y):
                if y <= 2:
                    blk = ABYSS_ROCK if (x + z + y) % 3 != 0 else PHOS_BRICK
                elif y <= 4:
                    blk = PHOS_BRICK if (x + z) % 4 != 0 else CORAL_MASON
                else:
                    blk = PHOS_BRICK
                c.set(x, y, z, blk)

            # Floor surface y = FLOOR_Y (6): luminous concentric mosaic arena floor
            if r <= 21.5:
                # 8 radial phosphor rays + concentric rings
                ang = math.atan2(dz, dx)
                ray_dist = min(abs(math.sin(ang * 4.0)) * r, 99.0)
                if r <= 4.5 or (10.5 <= r <= 12.2) or (18.2 <= r <= 19.6) or ray_dist < 0.75:
                    floor_blk = MOSAIC
                elif int(r) % 3 == 0:
                    floor_blk = OPAL_TILE
                elif (x + z) % 5 == 0:
                    floor_blk = CORAL_MASON
                else:
                    floor_blk = PHOS_BRICK
                c.set(x, FLOOR_Y, z, floor_blk)
            else:
                # Outer rim / wing / bastion deck
                c.set(x, FLOOR_Y, z, OPAL_TILE if (x + z) % 2 == 0 and r < 26.5 else PHOS_BRICK)

    # 2. Fill the Sunken Colosseum Basin (r <= 21.8, y=7..FLUID_TOP_Y) with Black Liquid Latex
    for y in range(FLOOR_Y + 1, FLUID_TOP_Y + 1):
        for z in range(13, 60):
            for x in range(13, 60):
                r = math.hypot(x - CENTER_X, z - CENTER_Z)
                if r <= 21.8:
                    c.set(x, y, z, BLACK_LATEX, {"level": "0"})

    # 3. Monumental Colosseum Inner & Outer Ring Walls (r in 21.8..25.0, y=7..26)
    # Leave wide cardinal portals open: South gate (Z>36, |dx|<=5, y=7..19),
    # North Vault airlock (Z<36, |dx|<=3, y=7..13), East/West Dome Gallery airlocks (|dz|<=3, y=7..13)
    for y in range(FLOOR_Y + 1, 27):
        for z in range(8, 65):
            for x in range(8, 65):
                dx = x - CENTER_X
                dz = z - CENTER_Z
                r = math.hypot(dx, dz)
                if not (21.8 < r <= 25.0):
                    continue
                # South grand sea-gate portal opening (wide 11x13 triumphal arch!)
                if dz > 18 and abs(dx) <= 5 and y <= 19:
                    if y <= 15 or (abs(dx) ** 2 + (y - 15) ** 2 <= 26):
                        c.set(x, y, z, BLACK_LATEX, {"level": "0"})
                        continue
                # North reward vault approach channel (submerged entry -> dry airlock step!)
                if dz < -18 and abs(dx) <= 3 and 7 <= y <= 11:
                    c.set(x, y, z, BLACK_LATEX, {"level": "0"})
                    continue
                # East & West dome gallery submerged airlock entry tunnels
                if abs(dx) > 18 and abs(dz) <= 2 and 7 <= y <= 10:
                    c.set(x, y, z, BLACK_LATEX, {"level": "0"})
                    continue

                # Architectural banding along colosseum drum wall
                is_inner = r <= 22.9
                if is_inner and y in (7, 13, 19, 25):
                    c.set(x, y, z, SEALED_TRIM, {"sealed": "false"})
                elif is_inner and y in (10, 16, 22) and ((x + z) % 3 == 0):
                    c.set(x, y, z, CORAL_MASON)
                elif y == 26:
                    c.set(x, y, z, OPAL_TILE if (x + z) % 2 == 0 else PHOS_BRICK)
                elif is_inner and 14 <= y <= 18 and abs(abs(dx) - abs(dz)) > 3:
                    # Viewing gallery windows of Abyssal Dome Glass into the E/W air pockets & N vault
                    if (abs(dx) > 18 and abs(dz) <= 10) or (dz < -18 and abs(dx) <= 8):
                        c.set(x, y, z, DOME_GLASS)
                    else:
                        c.set(x, y, z, PHOS_BRICK if y % 2 == 0 else CORAL_MASON)
                else:
                    c.set(x, y, z, PHOS_BRICK if (y % 4 != 0) else CORAL_MASON)

    # 4. Exact Center Summon Dais & Fluid-Logged Kraken Summon Altar at (36, 8, 36)
    for dz in range(-4, 5):
        for dx in range(-4, 5):
            r = math.hypot(dx, dz)
            if r <= 3.6:
                blk = MOSAIC if r <= 1.6 else (OPAL_TILE if r <= 2.6 else PHOS_BRICK)
                c.set(CENTER_X + dx, FLOOR_Y + 1, CENTER_Z + dz, blk)
    # Exact Summon Altar!
    c.set(
        CENTER_X,
        ALTAR_Y,
        CENTER_Z,
        KRAKEN_ALTAR,
        {"facing": "south", "latex_fluid": "black_latex", "waterlogged": "false"},
    )
    # 4 diagonal glowing Tide-Braziers around dais (fluid-logged!)
    for sx, sz, face in ((-3, -3, "south"), (3, -3, "south"), (-3, 3, "north"), (3, 3, "north")):
        c.set(CENTER_X + sx, FLOOR_Y + 1, CENTER_Z + sz, CORAL_MASON)
        c.set(CENTER_X + sx, FLOOR_Y + 2, CENTER_Z + sz, TIDE_BRAZIER, logged_decor(face, "1"))

    # 5. Eight Towering Glowing Coral Pillars + Thermal Vents + Aquatic Flora Ring (r = 19.0)
    # Placed at 22.5 + k*45 deg so ALL 4 cardinal lanes stay wide open and r < 17 is 100% clear!
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        px = int(round(CENTER_X + math.cos(ang) * 19.0))
        pz = int(round(CENTER_Z + math.sin(ang) * 19.0))
        # Pillar base plinth (3x3 cross, y=7)
        for ox, oz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            c.set(px + ox, FLOOR_Y + 1, pz + oz, CORAL_MASON if (ox == 0 and oz == 0) else PHOS_BRICK)
        # Pillar shaft (y=8..24) with glowing bands
        for y in range(FLOOR_Y + 2, 25):
            if y in (12, 18, 24):
                c.set(px, y, pz, PHOS_BLOCK)
            elif y % 2 == 0:
                c.set(px, y, pz, SANC_PILLAR, {"axis": "y"})
            else:
                c.set(px, y, pz, CORAL_MASON)
        # Capital & Jelly-Lantern ring crown on top (y=25)
        c.set(px, 25, pz, JELLY_LANTERN, logged_decor("south", "1"))
        # Fluid-logged phosphor crystal buds mounted outward/inward on shaft
        for face, (ox, oz) in (("north", (0, -1)), ("south", (0, 1)), ("east", (1, 0)), ("west", (-1, 0))):
            if c.get_id(px + ox, 14, pz + oz) == BLACK_LATEX:
                c.set(px + ox, 14, pz + oz, PHOS_GEM_MD, {"facing": face, "latex_fluid": "black_latex", "waterlogged": "false"})
        # Thermal Chimney Vent flanking pillar at r=17.5 (2-3 blocks tall, fluid-logged!)
        vx = int(round(CENTER_X + math.cos(ang + 0.14) * 17.8))
        vz = int(round(CENTER_Z + math.sin(ang + 0.14) * 17.8))
        c.set(vx, FLOOR_Y, vz, ABYSS_ROCK)
        vent_h = 2 + (k % 2)
        for vy in range(FLOOR_Y + 1, FLOOR_Y + 1 + vent_h):
            c.set(vx, vy, vz, THERMAL_VENT, {"latex_fluid": "black_latex", "waterlogged": "false"})
        # Tall glowing kelp / sea-fan cluster on other flank at r=18.2
        fx = int(round(CENTER_X + math.cos(ang - 0.14) * 18.2))
        fz = int(round(CENTER_Z + math.sin(ang - 0.14) * 18.2))
        c.set(fx, FLOOR_Y, fz, ABYSS_ROCK)
        plant_blk = KELP if k % 2 == 0 else SEA_FAN
        h_plant = 4 + (k % 3)
        for i in range(h_plant):
            part = "bottom" if i == 0 else ("top" if i == h_plant - 1 else "middle")
            c.set(fx, FLOOR_Y + 1 + i, fz, plant_blk, {"latex_fluid": "black_latex", "part": part, "waterlogged": "false"})
        # Low bioluminescent floor flora around pillar base (fluid-logged)
        for off_ang, flora_blk in ((0.22, ANEMONE), (-0.22, CORAL_BRANCH), (0.08, TUBE_WORM), (-0.08, JELLY_BLOOM)):
            bx = int(round(CENTER_X + math.cos(ang + off_ang) * 20.2))
            bz = int(round(CENTER_Z + math.sin(ang + off_ang) * 20.2))
            if c.get_id(bx, FLOOR_Y + 1, bz) == BLACK_LATEX and c.get_id(bx, FLOOR_Y, bz) not in (None, AIR, BLACK_LATEX):
                c.set(bx, FLOOR_Y + 1, bz, flora_blk, {"latex_fluid": "black_latex", "waterlogged": "false"})

    # 6. Double Ring of Bioluminescent Jelly-Lanterns & Sonar Buoys on Arena Wall Shelves
    for k in range(16):
        ang = math.radians(11.25 + k * 22.5)
        # Skip cardinal archway openings
        if abs(math.cos(ang)) > 0.94 or abs(math.sin(ang)) > 0.94:
            continue
        lx = int(round(CENTER_X + math.cos(ang) * 21.4))
        lz = int(round(CENTER_Z + math.sin(ang) * 21.4))
        face = "south" if lz < CENTER_Z else ("north" if lz > CENTER_Z else ("east" if lx < CENTER_X else "west"))
        # Lower shelf (y=13) + Jelly-Lantern at y=14 (fluid-logged!)
        if c.get_id(lx, 13, lz) == BLACK_LATEX:
            c.set(lx, 13, lz, CORAL_MASON)
            c.set(lx, 14, lz, JELLY_LANTERN if k % 2 == 0 else SONAR_BUOY, logged_decor(face, "1"))
        # Upper dry crown lantern ring at y=27 on top of colosseum rim (r=23.2)
        ux = int(round(CENTER_X + math.cos(ang) * 23.2))
        uz = int(round(CENTER_Z + math.sin(ang) * 23.2))
        if c.get_id(ux, 26, uz) not in (None, AIR, BLACK_LATEX):
            c.set(ux, 27, uz, JELLY_LANTERN if k % 2 == 0 else TIDE_BRAZIER, {"facing": face, "latex_fluid": "none", "mode": "1", "waterlogged": "false"})

    # 7. Twelve Colossal Phosphor Masonry Arching Ribs (8 primary + 4 cardinal secondary ribs,
    # spanning y=24..37, converging toward glowing oculus r=14.5!)
    # Anchored strictly into the colosseum rim (r=24) with dense Manhattan stepping (0 floating!).
    rib_angles = [22.5 + k * 45.0 for k in range(8)] + [0.0, 90.0, 180.0, 270.0]
    for idx_rib, ang_deg in enumerate(rib_angles):
        is_primary = idx_rib < 8
        ang = math.radians(ang_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        start_y = 24.0 if is_primary else 26.0
        peak_h = 12.0 if is_primary else 9.0
        prev_pt: tuple[int, int, int] | None = None
        for s in range(61):
            t = s / 60.0
            r = 24.0 - 9.5 * t
            y = start_y + peak_h * math.sin(t * math.pi * 0.5)
            rx = int(round(CENTER_X + ca * r))
            ry = int(round(y))
            rz = int(round(CENTER_Z + sa * r))
            if prev_pt is not None:
                # Bridge Manhattan steps so every voxel shares a 6-neighbor face!
                px, py, pz = prev_pt
                while (px, py, pz) != (rx, ry, rz):
                    if px != rx:
                        px += 1 if rx > px else -1
                    elif pz != rz:
                        pz += 1 if rz > pz else -1
                    elif py != ry:
                        py += 1 if ry > py else -1
                    blk = CORAL_MASON if (py % 3 == 0) else PHOS_BRICK
                    c.set(px, py, pz, blk)
                    if py > 25:
                        c.set(px, py - 1, pz, OPAL_TILE if py % 4 == 0 else PHOS_BRICK)
            c.set(rx, ry, rz, CORAL_MASON if ry % 3 == 0 else PHOS_BRICK)
            if ry > 25:
                c.set(rx, ry - 1, rz, PHOS_BRICK)
            prev_pt = (rx, ry, rz)
        # Tip lantern / phosphor crystal crown at primary rib apex (r=14.5, y=36)
        if is_primary:
            tx = int(round(CENTER_X + ca * 14.5))
            tz = int(round(CENTER_Z + sa * 14.5))
            c.set(tx, 37, tz, PHOS_GEM_LG, {"facing": "up", "latex_fluid": "none", "waterlogged": "false"})

    # Connect rib tips around upper crown ring (r=14..15, y=35) for majestic colosseum oculus!
    prev_ring: tuple[int, int] | None = None
    for s in range(181):
        ang = math.radians(s * 2.0)
        rx = int(round(CENTER_X + math.cos(ang) * 14.5))
        rz = int(round(CENTER_Z + math.sin(ang) * 14.5))
        if prev_ring is not None:
            px, pz = prev_ring
            while (px, pz) != (rx, rz):
                if px != rx:
                    px += 1 if rx > px else -1
                else:
                    pz += 1 if rz > pz else -1
                c.set(px, 35, pz, OPAL_TILE if (px + pz) % 2 == 0 else PHOS_BRICK)
        c.set(rx, 35, rz, CORAL_MASON if s % 5 == 0 else PHOS_BRICK)
        prev_ring = (rx, rz)

    # 8. West & East Watertight Abyssal Dome Glass Air-Pocket Galleries
    # West Gallery: X in [2..13], Z in [23..49]; East Gallery: X in [59..70], Z in [23..49]
    for side, gx0, gx1, inner_x, face_arena in (("west", 2, 13, 14, "east"), ("east", 59, 70, 58, "west")):
        # Solid lower hull & stepped airlock entry (y=6..11)
        c.fill(gx0, FLOOR_Y, 23, gx1, FLOOR_Y + 3, 49, PHOS_BRICK)
        # Dry air pocket floor at y=10 (above the underwater swim-up entrance at y=7..9!)
        c.fill(gx0 + 1, 10, 24, gx1 - 1, 10, 48, MOSAIC)
        # Watertight, 6-neighbor face-connected curved Abyssal Dome Glass vault (y=11..20)
        for y in range(11, 21):
            prev_inset = max(0, (y - 1) - 16)
            inset = max(0, y - 16)
            for z in range(23 + prev_inset, 50 - prev_inset):
                for x in range(gx0 + prev_inset, gx1 + 1 - prev_inset):
                    in_interior = (
                        (gx0 + inset < x < gx1 - inset)
                        and (23 + inset < z < 49 - inset)
                        and (y < 20)
                    )
                    if not in_interior:
                        if (z in (23 + prev_inset, 49 - prev_inset) and x in (gx0 + prev_inset, gx1 - prev_inset)) or (z % 6 == 0 and y < 20):
                            c.set(x, y, z, CORAL_MASON)
                        elif y == 11 and (x == gx0 or x == gx1 or z == 23 or z == 49):
                            c.set(x, y, z, SEALED_TRIM, {"sealed": "false"})
                        else:
                            c.set(x, y, z, DOME_GLASS)
                    else:
                        c.set(x, y, z, AIR)
        # Swim-up airlock entrance tunnel from arena (Z=34..38):
        # Outer arena mouth at y=7..10 connects into a vertical dry shaft rising onto y=10 floor!
        if side == "west":
            # Submerged tunnel from x=15..11 at y=7..9, then dry swim-up well at x=10..12, z=35..37
            c.fill(11, 7, 35, 16, 9, 37, BLACK_LATEX, {"level": "0"})
            c.fill(10, 10, 35, 12, 14, 37, AIR)
            # Seal top of submerged tunnel at y=10, x=13..15 so water stays strictly below air pocket!
            c.fill(13, 10, 34, 15, 10, 38, PHOS_BRICK)
            # Airlock threshold frame
            c.fill(13, 11, 34, 13, 15, 38, DOME_GLASS)
            c.set(13, 11, 34, CORAL_MASON)
            c.set(13, 11, 38, CORAL_MASON)
            # Dry gallery furnishings & 2 gallery chests (strictly on full solid y=10 MOSAIC floor!)
            c.place_chest(4, 11, 27, "east", "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery")
            c.place_chest(4, 11, 45, "east", "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery")
            c.set(4, 11, 36, RES_BELL, dry_decor("east", "1"))
            c.set(6, 11, 29, LECTERN, dry_decor("east", "1"))
            c.set(6, 11, 43, WAYSTONE, dry_decor("east", "1"))
            c.set(3, 13, 32, SCONCE_BIOLUM, dry_decor("east", "1"))
            c.set(3, 13, 40, SCONCE_BIOLUM, dry_decor("east", "1"))
            # Benches of dry phosphor stairs (solid floor below, clear above)
            for bz in (30, 31, 41, 42):
                c.set(4, 11, bz, PHOS_STAIRS, {"facing": "west", "half": "bottom", "shape": "straight", "waterlogged": "false"})
        else:
            c.fill(56, 7, 35, 61, 9, 37, BLACK_LATEX, {"level": "0"})
            c.fill(60, 10, 35, 62, 14, 37, AIR)
            c.fill(57, 10, 34, 59, 10, 38, PHOS_BRICK)
            c.fill(59, 11, 34, 59, 15, 38, DOME_GLASS)
            c.set(59, 11, 34, CORAL_MASON)
            c.set(59, 11, 38, CORAL_MASON)
            c.place_chest(68, 11, 27, "west", "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery")
            c.place_chest(68, 11, 45, "west", "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery")
            c.set(68, 11, 36, RES_BELL, dry_decor("west", "1"))
            c.set(66, 11, 29, LECTERN, dry_decor("west", "1"))
            c.set(66, 11, 43, WAYSTONE, dry_decor("west", "1"))
            c.set(69, 13, 32, SCONCE_BIOLUM, dry_decor("west", "1"))
            c.set(69, 13, 40, SCONCE_BIOLUM, dry_decor("west", "1"))
            for bz in (30, 31, 41, 42):
                c.set(68, 11, bz, PHOS_STAIRS, {"facing": "east", "half": "bottom", "shape": "straight", "waterlogged": "false"})

    # 9. North Wing — Watertight Abyssal Sovereign Reward Vault & Apse (X:22..50, Z:2..14)
    c.fill(22, FLOOR_Y, 2, 50, FLOOR_Y + 3, 14, PHOS_BRICK)
    c.fill(23, 10, 3, 49, 10, 13, MOSAIC)
    for y in range(11, 22):
        prev_inset = max(0, (y - 1) - 17)
        inset = max(0, y - 17)
        for z in range(2 + prev_inset, 15 - prev_inset):
            for x in range(22 + prev_inset, 51 - prev_inset):
                in_interior = (
                    (22 + inset < x < 50 - inset)
                    and (2 + inset < z < 14 - inset)
                    and (y < 21)
                )
                if not in_interior:
                    if y == 11 and (x in (22, 50) or z in (2, 14)):
                        c.set(x, y, z, SEALED_TRIM, {"sealed": "false"})
                    elif x in (22 + prev_inset, 30, 42, 50 - prev_inset) and y < 21:
                        c.set(x, y, z, CORAL_MASON)
                    else:
                        c.set(x, y, z, DOME_GLASS)
                else:
                    c.set(x, y, z, AIR)
    # Submerged swim-up airlock from North arena channel into dry Reward Vault!
    c.fill(34, 7, 10, 38, 9, 16, BLACK_LATEX, {"level": "0"})
    c.fill(34, 10, 10, 38, 15, 12, AIR)
    c.fill(33, 10, 13, 39, 10, 15, PHOS_BRICK)
    # Reward Vault centerpiece & 4 Sovereign Vault Chests (strictly on full solid MOSAIC floor!)
    c.set(CENTER_X, 11, 5, OPAL_TILE)
    c.set(CENTER_X, 12, 5, TROPHY_PLINTH, dry_decor("south", "2"))
    c.set(CENTER_X - 4, 11, 4, SEAL_MONO, dry_decor("south", "1"))
    c.set(CENTER_X + 4, 11, 4, SEAL_MONO, dry_decor("south", "1"))
    c.set(CENTER_X - 8, 11, 5, CONDUIT_OB, dry_decor("south", "1"))
    c.set(CENTER_X + 8, 11, 5, CONDUIT_OB, dry_decor("south", "1"))
    c.place_chest(CENTER_X - 6, 11, 4, "south", "latexcraft:chests/v3_boss_arena_abyssal_maw/vault")
    c.place_chest(CENTER_X - 2, 11, 4, "south", "latexcraft:chests/v3_boss_arena_abyssal_maw/vault")
    c.place_chest(CENTER_X + 2, 11, 4, "south", "latexcraft:chests/v3_boss_arena_abyssal_maw/vault")
    c.place_chest(CENTER_X + 6, 11, 4, "south", "latexcraft:chests/v3_boss_arena_abyssal_maw/vault")
    # Flanking biolum sconces on North solid wall piers
    c.set(30, 13, 3, SCONCE_BIOLUM, dry_decor("south", "1"))
    c.set(42, 13, 3, SCONCE_BIOLUM, dry_decor("south", "1"))
    # Twin tall flanking apse spires rising on North Wing outside the vault (Z=3..8, X=17..20 & 52..55)
    for sx0 in (17, 52):
        c.fill(sx0, FLOOR_Y, 4, sx0 + 3, 28, 7, PHOS_BRICK)
        for y in (10, 16, 22, 28):
            c.fill(sx0, y, 4, sx0 + 3, y, 7, CORAL_MASON)
        c.fill(sx0 + 1, 29, 5, sx0 + 2, 33, 6, SANC_PILLAR, {"axis": "y"})
        c.set(sx0 + 1, 34, 5, PHOS_BLOCK)
        c.set(sx0 + 1, 35, 5, PHOS_GEM_LG, {"facing": "up", "latex_fluid": "none", "waterlogged": "false"})

    # 10. South Wing — Grand Abyssal Sea-Gatehouse & Triumphal Causeway (X:19..53, Z:58..71)
    # Wide submerged causeway floor (X:30..42, Z:58..71, y=6)
    c.fill(30, FLOOR_Y, 58, 42, FLOOR_Y, 71, MOSAIC)
    c.fill(31, FLOOR_Y + 1, 58, 41, 19, 71, BLACK_LATEX, {"level": "0"})
    # Twin monumental sea-gate pylons (X:22..29 & X:43..50, Z:59..69, y=7..31)
    for px0, px1 in ((22, 29), (43, 50)):
        c.fill(px0, FLOOR_Y + 1, 60, px1, 27, 68, PHOS_BRICK)
        for y in (7, 13, 19, 25):
            c.fill(px0, y, 60, px1, y, 68, SEALED_TRIM, {"sealed": "false"})
        for y in (10, 16, 22):
            c.fill(px0, y, 60, px1, y, 68, CORAL_MASON)
        # Crown turret on pylon
        c.fill(px0 + 2, 28, 62, px1 - 2, 32, 66, OPAL_TILE)
        c.set((px0 + px1) // 2, 33, 64, PHOS_BLOCK)
        c.set((px0 + px1) // 2, 34, 64, PHOS_GEM_LG, {"facing": "up", "latex_fluid": "none", "waterlogged": "false"})
        # Dry recessed guard alcove inside pylon facing gatehouse causeway? Keep submerged anchor pillars + sonar buoys outside!
    # Massive Sea-Gate Triumphal Lintel Arch spanning X:28..44, Z:61..67, y=20..26
    c.fill(28, 20, 61, 44, 26, 67, PHOS_BRICK)
    c.fill(29, 20, 61, 43, 20, 67, SEALED_TRIM, {"sealed": "false"})
    c.fill(30, 23, 61, 42, 24, 67, CORAL_MASON)
    c.fill(32, 27, 62, 40, 29, 66, OPAL_TILE)
    # Gatepost anchor pillars & sonar buoys lining the South entrance approach (fluid-logged!)
    for gx, face in ((30, "east"), (42, "west")):
        for gz in (61, 66, 70):
            c.set(gx, FLOOR_Y + 1, gz, ANCHOR_PILLAR, logged_decor(face, "1"))
            c.set(gx, FLOOR_Y + 2, gz, SONAR_BUOY if gz == 70 else JELLY_LANTERN, logged_decor(face, "1"))

    # 11. Four Corner Colossal Abyssal Buttress Bastions (NW, NE, SW, SE — each independently grounded to y=0!)
    for bx0, bz0 in ((3, 3), (61, 3), (3, 61), (61, 61)):
        bx1, bz1 = bx0 + 8, bz0 + 8
        cx_b, cz_b = bx0 + 4, bz0 + 4
        # Heavy stepped monolith tower (y=6..24)
        c.fill(bx0, FLOOR_Y, bz0, bx1, 14, bz1, PHOS_BRICK)
        c.fill(bx0 + 1, 15, bz0 + 1, bx1 - 1, 23, bz1 - 1, CORAL_MASON)
        c.fill(bx0 + 2, 24, bz0 + 2, bx1 - 2, 29, bz1 - 2, OPAL_TILE)
        c.fill(cx_b - 1, 30, cz_b - 1, cx_b + 1, 31, cz_b + 1, PHOS_BRICK)
        # Emissive spire tip & perimeter sealed band
        c.fill(bx0, 10, bz0, bx1, 10, bz1, SEALED_TRIM, {"sealed": "false"})
        c.set(cx_b, 32, cz_b, PHOS_BLOCK)
        c.set(cx_b, 33, cz_b, PHOS_GEM_LG, {"facing": "up", "latex_fluid": "none", "waterlogged": "false"})
        # Corner lantern turrets at y=15
        for ox, oz in ((bx0, bz0), (bx1, bz0), (bx0, bz1), (bx1, bz1)):
            c.set(ox, 15, oz, JELLY_LANTERN, {"facing": "south", "latex_fluid": "none", "mode": "1", "waterlogged": "false"})
        # Hollow out a small illuminated exterior phosphor window niche on each bastion face
        for oy in (16, 17, 18, 19):
            c.set(cx_b, oy, bz0 + 1, DOME_GLASS)
            c.set(cx_b, oy, bz1 - 1, DOME_GLASS)
            c.set(bx0 + 1, oy, cz_b, DOME_GLASS)
            c.set(bx1 - 1, oy, cz_b, DOME_GLASS)
            c.set(cx_b, oy, cz_b, PHOS_BLOCK)

    # 12. Ensure ZERO floating artifacts and clean wall connections
    auto_connect_walls_and_pipes(c)
    return c


# ---------------------------------------------------------------------------
# ARENA #2: v3_boss_arena_titan_foundry (Ferro-Polymer Juggernaut Mech-Foundry)
# ---------------------------------------------------------------------------


def build_titan_foundry_canvas() -> VoxelCanvas:
    """Sculpts the colossal 73x38x73 industrial mech-foundry hall for Ferro-Polymer Juggernaut."""
    c = VoxelCanvas()

    # Palette constants
    BULKHEAD = "latexcraft:v3_struct_ribbed_bulkhead"
    BULK_STAIRS = "latexcraft:v3_struct_ribbed_bulkhead_stairs"
    BULK_SLAB = "latexcraft:v3_struct_ribbed_bulkhead_slab"
    BULK_WALL = "latexcraft:v3_struct_ribbed_bulkhead_wall"
    FERRO_PLATE = "latexcraft:v3_struct_riveted_ferro_plating"
    FERRO_STAIRS = "latexcraft:v3_struct_riveted_ferro_stairs"
    FERRO_SLAB = "latexcraft:v3_struct_riveted_ferro_slab"
    CHROME_DECK = "latexcraft:v3_struct_chrome_deck_tile"
    ACOUSTIC_RUBBER = "latexcraft:v3_struct_acoustic_rubber_panel"
    HAZARD_GIRDER = "latexcraft:v3_struct_hazard_steel_girder"
    BLAST_WINDOW = "latexcraft:v3_struct_armored_blast_window"
    LED_CYAN = "latexcraft:v3_struct_led_strip_paneling"
    LED_CRIMSON = "latexcraft:v3_struct_crimson_led_paneling"
    CITADEL_COL = "latexcraft:v3_struct_citadel_reinforced_column"
    OBS_BRICK = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    MOLTEN_BASALT = "latexcraft:v3_struct_molten_veined_basalt_brick"
    GRATING = "latexcraft:v3_struct_scorched_chrome_grating"
    RUNE_TILE = "latexcraft:v3_struct_crimson_rune_tile"
    SEALED_TRIM = "latexcraft:v3_struct_arena_sealed_trim"
    CALDERA_PILLAR = "latexcraft:v3_struct_caldera_arena_pillar"
    FERRO_BLOCK = "latexcraft:ferro_polymer_block"
    CHROME_BLOCK = "latexcraft:chrome_ferrite_block"
    MOLTEN_LATEX = "latexcraft:molten_latex_block"
    AIR = "minecraft:air"

    # Industrial Decor V3
    PIPE = "latexcraft:v3_decor_pressurized_pipe"
    MANIFOLD = "latexcraft:v3_decor_fluid_manifold_hub"
    BEACON = "latexcraft:v3_decor_hazard_beacon"
    CONSOLE = "latexcraft:v3_decor_control_console"
    GAUGE = "latexcraft:v3_decor_pressure_gauge_panel"
    VENT_FAN = "latexcraft:v3_decor_vent_fan_louver"
    CRUCIBLE_VAT = "latexcraft:v3_decor_molten_crucible_vat"
    SPECIMEN = "latexcraft:v3_decor_specimen_tube"
    STRUT = "latexcraft:v3_decor_steel_strut"
    CAGE_LANTERN = "latexcraft:v3_decor_suspended_cage_lantern"
    HOOK_RACK = "latexcraft:v3_decor_hanging_hook_rack"
    SHUTOFF = "latexcraft:v3_decor_emergency_shutoff_lever"
    SCONCE_MOLTEN = "latexcraft:v3_decor_wall_sconce_molten"
    TROPHY_PLINTH = "latexcraft:v3_decor_boss_trophy_plinth"
    BRAZIER_CYAN = "latexcraft:v3_decor_obsidian_brazier_cyan"

    JUGGERNAUT_ALTAR = "latexcraft:v3_juggernaut_summon_altar"

    def ind_decor(facing: str = "north", mode: str = "1") -> dict[str, str]:
        return {"facing": facing, "mode": mode, "waterlogged": "false"}

    # 1. Deep Armored Industrial Foundation Skirt (y=0..6) covering full 73x73 fortress footprint
    for z in range(1, CANVAS_SZ - 1):
        for x in range(1, CANVAS_SX - 1):
            for y in range(0, FLOOR_Y):
                if y <= 2:
                    blk = OBS_BRICK if (x + z) % 3 != 0 else BULKHEAD
                elif y <= 4:
                    blk = BULKHEAD if (x + z) % 4 != 0 else FERRO_PLATE
                else:
                    blk = FERRO_PLATE
                c.set(x, y, z, blk)

            # Heavy Ferro-Polymer Arena & Foundry Deck at y=FLOOR_Y (6)
            dx = x - CENTER_X
            dz = z - CENTER_Z
            adx, adz = abs(dx), abs(dz)
            if adx <= 20 and adz <= 20:
                # Reinforced Ferro-Polymer Combat Hall Floor with tactical lanes & hazard crosshairs
                if adx == 0 or adz == 0:
                    c.set(x, FLOOR_Y, z, HAZARD_GIRDER, {"axis": "z" if adx == 0 else "x"})
                elif (adx == 1 and adz <= 19) or (adz == 1 and adx <= 19):
                    c.set(x, FLOOR_Y, z, CHROME_DECK)
                elif adx == 14 or adz == 14:
                    c.set(x, FLOOR_Y, z, LED_CRIMSON if (adx + adz) % 4 == 0 else CHROME_DECK)
                elif adx == 8 or adz == 8:
                    c.set(x, FLOOR_Y, z, LED_CYAN if (adx + adz) % 4 == 0 else CHROME_DECK)
                elif (adx + adz) % 2 == 0 and adx % 4 in (1, 2) and adz % 4 in (1, 2):
                    c.set(x, FLOOR_Y, z, ACOUSTIC_RUBBER)
                else:
                    c.set(x, FLOOR_Y, z, FERRO_PLATE)
            else:
                c.set(x, FLOOR_Y, z, CHROME_DECK if (x + z) % 2 == 0 else BULKHEAD)

    # 2. Carve Main Industrial Mech-Foundry Hall Interior Air (X:16..56, Z:16..56, y=7..33)
    c.fill_air(16, FLOOR_Y + 1, 16, 56, 33, 56)

    # 3. Monumental Hall Perimeter Walls (X=15,57 and Z=15,57, y=7..34)
    # Leave wide 9x11 South Entrance Portal (Z=57, X=32..40, y=7..17),
    # North Vault Portal (Z=15, X=32..40, y=7..15),
    # East & West Foundry Wing Archways (X=15,57, Z=31..41, y=7..15)
    for y in range(FLOOR_Y + 1, 35):
        for i in range(15, 58):
            for wx, wz, is_ns in ((i, 15, True), (i, 57, True), (15, i, False), (57, i, False)):
                dx = wx - CENTER_X
                dz = wz - CENTER_Z
                # Open cardinal colossal blast portals
                if wz == 57 and abs(dx) <= 4 and y <= 17:
                    continue
                if wz == 15 and abs(dx) <= 4 and y <= 14:
                    continue
                if wx in (15, 57) and abs(dz) <= 5 and y <= 14:
                    continue

                # Structural wall bands
                if y in (7, 15, 23):
                    c.set(wx, y, wz, SEALED_TRIM, {"sealed": "false"})
                elif (i - 15) % 6 == 0:
                    c.set(wx, y, wz, CITADEL_COL, {"axis": "y"})
                elif 18 <= y <= 22 or 26 <= y <= 30:
                    # Armored Blast Windows along upper clerestory bays!
                    c.set(wx, y, wz, BLAST_WINDOW)
                elif y in (11, 24, 31):
                    c.set(wx, y, wz, HAZARD_GIRDER, {"axis": "x" if is_ns else "z"})
                elif y == 13 and (i % 3 == 0):
                    c.set(wx, y, wz, LED_CRIMSON if is_ns else LED_CYAN)
                else:
                    c.set(wx, y, wz, BULKHEAD if y % 2 == 0 else FERRO_PLATE)

    # 4. Exact Center Juggernaut Summon Platform & Altar at (36, 8, 36)
    # Beveled 7x7 reactor dais at y=7 with ferro stairs perimeter + solid core
    for dz in range(-3, 4):
        for dx in range(-3, 4):
            adx, adz = abs(dx), abs(dz)
            if adx == 3 and adz == 3:
                c.set(CENTER_X + dx, FLOOR_Y + 1, CENTER_Z + dz, CHROME_BLOCK)
                c.set(CENTER_X + dx, FLOOR_Y + 2, CENTER_Z + dz, BEACON, ind_decor("south", "2"))
            elif adx == 3:
                face = "east" if dx < 0 else "west"
                c.set(CENTER_X + dx, FLOOR_Y + 1, CENTER_Z + dz, FERRO_STAIRS, {"facing": face, "half": "bottom", "shape": "straight", "waterlogged": "false"})
            elif adz == 3:
                face = "south" if dz < 0 else "north"
                c.set(CENTER_X + dx, FLOOR_Y + 1, CENTER_Z + dz, FERRO_STAIRS, {"facing": face, "half": "bottom", "shape": "straight", "waterlogged": "false"})
            elif adx <= 1 and adz <= 1:
                c.set(CENTER_X + dx, FLOOR_Y + 1, CENTER_Z + dz, FERRO_BLOCK if (adx == 0 and adz == 0) else RUNE_TILE)
            else:
                c.set(CENTER_X + dx, FLOOR_Y + 1, CENTER_Z + dz, CHROME_DECK)
    # Exact Juggernaut Summon Altar!
    c.set(
        CENTER_X,
        ALTAR_Y,
        CENTER_Z,
        JUGGERNAUT_ALTAR,
        {"facing": "south", "waterlogged": "false"},
    )

    # 5. Four Heavy Tactical Cover Columns at Outer Diagonals (±14, ±14)
    # Leaves central 26x26 box 100% open & >= 11-block wide lanes everywhere for 3.2x5.5 Juggernaut!
    for sx in (-14, 14):
        for sz in (-14, 14):
            px, pz = CENTER_X + sx, CENTER_Z + sz
            # 3x3 reinforced armor base (y=7..8) + column rising all the way to gantry roof (y=9..33)
            c.fill(px - 1, FLOOR_Y + 1, pz - 1, px + 1, FLOOR_Y + 2, pz + 1, FERRO_PLATE)
            for ox, oz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                c.set(px + ox, FLOOR_Y + 2, pz + oz, HAZARD_GIRDER, {"axis": "y"})
            for y in range(FLOOR_Y + 3, 34):
                c.set(px, y, pz, CITADEL_COL, {"axis": "y"})
                for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    if y in (12, 18, 24, 30):
                        c.set(px + ox, y, pz + oz, HAZARD_GIRDER, {"axis": "y"})
                    elif y % 3 == 0:
                        c.set(px + ox, y, pz + oz, BULKHEAD)
                    else:
                        c.set(px + ox, y, pz + oz, FERRO_PLATE)
            # Mounted hazard beacons seated on solid chrome bracket shelves on column inner faces
            bz_off = 2 if sz < 0 else -2
            c.set(px, 12, pz + bz_off, CHROME_BLOCK)
            c.set(px, 13, pz + bz_off, BEACON, ind_decor("south" if sz < 0 else "north", "2"))

    # 6. Recessed Molten-Latex Forge Pits along Inner Arena Flanks (Covered by Walkable Scorched Grating!)
    # Recessed channels at X=17..19 & X=53..55 (Z=20..30 and Z=42..52) — glowing molten latex at y=4..5,
    # walkable Scorched Chrome Grating flush at y=6 so players NEVER fall into inescapable pits!
    for fx0, fx1 in ((17, 19), (53, 55)):
        for fz0, fz1 in ((20, 29), (43, 52)):
            c.fill(fx0 - 1, 3, fz0 - 1, fx1 + 1, 5, fz1 + 1, MOLTEN_BASALT)
            c.fill(fx0, 4, fz0, fx1, 5, fz1, MOLTEN_LATEX, {"level": "0"})
            c.fill(fx0, FLOOR_Y, fz0, fx1, FLOOR_Y, fz1, GRATING, {"waterlogged": "false"})
            # Solid ferro safety curbs along outer ends
            c.fill(fx0 - 1, FLOOR_Y, fz0 - 1, fx1 + 1, FLOOR_Y, fz0 - 1, HAZARD_GIRDER, {"axis": "x"})
            c.fill(fx0 - 1, FLOOR_Y, fz1 + 1, fx1 + 1, FLOOR_Y, fz1 + 1, HAZARD_GIRDER, {"axis": "x"})

    # 7. Colossal Overhead Steel Gantry Girders, Roof Trusses & Crane Trolley (y=25..37)
    # 18 full blocks clear vertical headroom (y=7..24) above combat floor!
    # Roof perimeter cornice at y=34..36
    c.fill(15, 34, 15, 57, 35, 57, BULKHEAD)
    c.fill_air(18, 34, 18, 54, 35, 54)
    # Giant industrial skylight clerestory of Armored Blast Window (y=35) spanning central hall
    for z in range(18, 55):
        for x in range(18, 55):
            if x in (18, 26, 36, 46, 54) or z in (18, 26, 36, 46, 54):
                c.set(x, 35, z, HAZARD_GIRDER, {"axis": "x" if z in (18, 26, 36, 46, 54) else "z"})
            else:
                c.set(x, 35, z, BLAST_WINDOW)
    # 4 Colossal East-West Overhead Gantry Trusses at Z = 19, 28, 44, 53 (y=26..34)
    for tz in (19, 28, 44, 53):
        for x in range(16, 57):
            c.set(x, 26, tz, HAZARD_GIRDER, {"axis": "x"})
            c.set(x, 31, tz, HAZARD_GIRDER, {"axis": "x"})
            if x % 4 == 0:
                for y in range(27, 35):
                    c.set(x, y, tz, CITADEL_COL, {"axis": "y"})
            elif x % 2 == 0:
                c.set(x, 28, tz, STRUT, ind_decor("north", "1"))
                c.set(x, 29, tz, STRUT, ind_decor("north", "1"))
                c.set(x, 30, tz, FERRO_PLATE)
            # Suspended industrial cage lanterns & hook-racks hanging cleanly under solid girder at y=25
            if x in (22, 30, 42, 50):
                c.set(x, 25, tz, CAGE_LANTERN, ind_decor("south", "1"))
            elif x in (26, 46):
                c.set(x, 25, tz, HOOK_RACK, ind_decor("south", "1"))
    # Twin North-South Overhead Crane Rails (X=24, X=48, y=27..29) + Central Moving Crane Bridge (Z=34..38, y=29..33)
    for rx in (24, 48):
        for z in range(16, 57):
            c.set(rx, 27, z, FERRO_PLATE)
            c.set(rx, 28, z, HAZARD_GIRDER, {"axis": "z"})
        # Armored crane bogie carriages at y=29 connecting rails solidly to crane bridge
        for cz in range(34, 39):
            c.set(rx, 29, cz, CITADEL_COL, {"axis": "y"})
    for x in range(23, 50):
        for cz in (34, 38):
            c.set(x, 30, cz, HAZARD_GIRDER, {"axis": "x"})
            c.set(x, 31, cz, FERRO_PLATE)
        # Solid bridge deck cross-ties at y=31 every 4 blocks + center spine at y=32
        if x % 4 == 0 or x in (24, 36, 48):
            for cz in range(35, 38):
                c.set(x, 31, cz, FERRO_PLATE)
        c.set(x, 32, 36, BULKHEAD)
        c.set(x, 31, 36, FERRO_PLATE)
    # Central crane winch block above altar (y=28..32, still 20 blocks above altar!)
    c.fill(34, 29, 34, 38, 33, 38, FERRO_PLATE)
    c.fill(35, 28, 35, 37, 28, 37, LED_CRIMSON)
    c.set(CENTER_X, 27, CENTER_Z, CAGE_LANTERN, ind_decor("south", "2"))

    # 8. West Wing — Molten-Latex Crucible Forge Bay (X:2..14, Z:16..56, y=6..28)
    c.fill(2, FLOOR_Y, 16, 14, 27, 56, BULKHEAD)
    c.fill_air(4, FLOOR_Y + 1, 18, 14, 24, 54)
    # Open grand connecting archway from arena at X=14..15, Z=31..41, y=7..14
    c.fill_air(14, FLOOR_Y + 1, 31, 15, 14, 41)
    # Deep Molten-Latex Forge Pit along West Foundry Back Wall (X=5..8, Z=21..51)
    c.fill(4, 3, 20, 9, 5, 52, MOLTEN_BASALT)
    c.fill(5, 4, 21, 8, 5, 51, MOLTEN_LATEX, {"level": "0"})
    # Walkable grating walkway bridges across forge pit at Z=34..38 & flanking solid deck at X=9..14
    c.fill(5, FLOOR_Y, 34, 8, FLOOR_Y, 38, GRATING, {"waterlogged": "false"})
    c.fill(9, FLOOR_Y, 18, 14, FLOOR_Y, 54, CHROME_DECK)
    # Low bulkhead safety curb along forge trench edge (X=9) outside grating bridge & crucible vats
    for fz in range(21, 52):
        if not (34 <= fz <= 38) and fz not in (24, 31, 41, 48):
            c.set(9, FLOOR_Y + 1, fz, BULK_WALL)
    # Molten Crucible Vats on solid basalt pedestals along the forge pit (Z=24, 31, 41, 48)
    for vz in (24, 31, 41, 48):
        c.set(9, FLOOR_Y, vz, MOLTEN_BASALT)
        c.set(9, FLOOR_Y + 1, vz, CRUCIBLE_VAT, ind_decor("east", "2"))
        # Pressurized overhead supply pipe dropping vertically into each vat!
        for py in range(FLOOR_Y + 2, 22):
            c.set(9, py, vz, PIPE, {"pressurized": "true"})
    # Horizontal pressurized feeder header running along West Wing ceiling (X=9, y=21, Z=22..50)
    for pz in range(22, 51):
        c.set(9, 21, pz, PIPE, {"pressurized": "true"})
    c.set(9, 21, 36, MANIFOLD, ind_decor("east", "2"))
    # Vertical steel roof-truss hanger bracing central manifold hub cleanly to West Wing ceiling
    for hy in range(22, 26):
        c.set(9, hy, 36, CITADEL_COL, {"axis": "y"})
    # Upper blast windows & perimeter sealed trim on West Wing outer wall (X=2..3)
    for y in (12, 13, 14, 15, 16, 17, 18):
        for z in range(22, 51):
            if z % 6 != 0:
                c.set(2, y, z, BLAST_WINDOW)
                c.set(3, y, z, BLAST_WINDOW)
    for z in range(17, 56):
        c.set(3, 7, z, SEALED_TRIM, {"sealed": "false"})
        c.set(3, 24, z, SEALED_TRIM, {"sealed": "false"})
    # West Wing Armory Chests & Control Station (strictly on full solid CHROME_DECK floor!)
    c.place_chest(11, FLOOR_Y + 1, 20, "south", "latexcraft:chests/v3_boss_arena_titan_foundry/armory")
    c.place_chest(11, FLOOR_Y + 1, 52, "north", "latexcraft:chests/v3_boss_arena_titan_foundry/armory")
    c.set(12, FLOOR_Y + 1, 26, CONSOLE, ind_decor("east", "1"))
    c.set(12, FLOOR_Y + 1, 46, CONSOLE, ind_decor("east", "1"))
    c.set(11, FLOOR_Y + 2, 18, GAUGE, ind_decor("south", "1"))
    c.set(11, FLOOR_Y + 2, 54, GAUGE, ind_decor("north", "1"))
    c.set(13, FLOOR_Y + 2, 18, SHUTOFF, {"facing": "south", "powered": "false", "waterlogged": "false"})

    # 9. East Wing — Pressurized Pipe Manifold & Specimen Containment Hall (X:58..70, Z:16..56, y=6..28)
    c.fill(58, FLOOR_Y, 16, 70, 27, 56, BULKHEAD)
    c.fill_air(58, FLOOR_Y + 1, 18, 68, 24, 54)
    c.fill_air(57, FLOOR_Y + 1, 31, 58, 14, 41)
    c.fill(58, FLOOR_Y, 18, 68, FLOOR_Y, 54, CHROME_DECK)
    # Recessed molten coolant trough along East outer wall (X=65..67, Z=21..51) under grating!
    c.fill(64, 3, 20, 68, 5, 52, MOLTEN_BASALT)
    c.fill(65, 4, 21, 67, 5, 51, MOLTEN_LATEX, {"level": "0"})
    c.fill(65, FLOOR_Y, 21, 67, FLOOR_Y, 51, GRATING, {"waterlogged": "false"})
    # Pressurized Pipe Manifold Array & Specimen Tubes along East Hall (X=63, Z=22..50)
    for pz in range(22, 51):
        c.set(63, 18, pz, PIPE, {"pressurized": "true"})
        c.set(63, 21, pz, PIPE, {"pressurized": "true"})
    for mz in (24, 30, 36, 42, 48):
        c.set(63, FLOOR_Y + 1, mz, MANIFOLD if mz == 36 else SPECIMEN, ind_decor("west", "2" if mz == 36 else "1"))
        for py in range(FLOOR_Y + 2, 22):
            c.set(63, py, mz, PIPE, {"pressurized": "true"})
    # Outer East blast windows & sealed trim
    for y in range(12, 19):
        for z in range(22, 51):
            if z % 6 != 0:
                c.set(69, y, z, BLAST_WINDOW)
                c.set(70, y, z, BLAST_WINDOW)
    for z in range(17, 56):
        c.set(69, 7, z, SEALED_TRIM, {"sealed": "false"})
        c.set(69, 24, z, SEALED_TRIM, {"sealed": "false"})
    # East Wing Armory Chests, Consoles, Vent Fans & Gauges (strictly on solid CHROME_DECK!)
    c.place_chest(61, FLOOR_Y + 1, 20, "south", "latexcraft:chests/v3_boss_arena_titan_foundry/armory")
    c.place_chest(61, FLOOR_Y + 1, 52, "north", "latexcraft:chests/v3_boss_arena_titan_foundry/armory")
    c.set(60, FLOOR_Y + 1, 26, CONSOLE, ind_decor("west", "1"))
    c.set(60, FLOOR_Y + 1, 46, CONSOLE, ind_decor("west", "1"))
    c.set(61, FLOOR_Y + 2, 18, VENT_FAN, ind_decor("south", "1"))
    c.set(61, FLOOR_Y + 2, 54, VENT_FAN, ind_decor("north", "1"))
    c.set(59, FLOOR_Y + 2, 54, SHUTOFF, {"facing": "north", "powered": "false", "waterlogged": "false"})

    # 10. North Wing — Reactor Overdrive Hearth & Titan Sovereign Reward Vault (X:16..56, Z:2..14)
    c.fill(16, FLOOR_Y, 2, 56, 30, 14, BULKHEAD)
    c.fill_air(19, FLOOR_Y + 1, 4, 53, 25, 13)
    # Open grand vault archway from North arena wall (X:32..40, Z:14..15, y=7..14)
    c.fill_air(32, FLOOR_Y + 1, 13, 40, 14, 15)
    c.fill(19, FLOOR_Y, 4, 53, FLOOR_Y, 13, CHROME_DECK)
    # Glowing Molten Reactor Hearth recessed behind blast glass in the North Apse (X:31..41, Z:3..5, y=7..22)
    c.fill(31, FLOOR_Y + 1, 3, 41, 22, 5, MOLTEN_BASALT)
    c.fill(33, FLOOR_Y + 1, 4, 39, 19, 4, MOLTEN_LATEX, {"level": "0"})
    c.fill(33, FLOOR_Y + 1, 5, 39, 19, 5, BLAST_WINDOW)
    c.fill(32, FLOOR_Y + 1, 5, 32, 20, 5, HAZARD_GIRDER, {"axis": "y"})
    c.fill(40, FLOOR_Y + 1, 5, 40, 20, 5, HAZARD_GIRDER, {"axis": "y"})
    # Vault Perimeter Sealed Trim
    for x in range(18, 55):
        c.set(x, 7, 3, SEALED_TRIM, {"sealed": "false"})
        c.set(x, 25, 3, SEALED_TRIM, {"sealed": "false"})
    # Trophy Plinth centerpiece + 4 Sovereign Boss Vault Chests (strictly on solid CHROME_DECK!)
    c.set(CENTER_X, FLOOR_Y + 1, 7, FERRO_BLOCK)
    c.set(CENTER_X, FLOOR_Y + 2, 7, TROPHY_PLINTH, ind_decor("south", "2"))
    c.place_chest(24, FLOOR_Y + 1, 5, "south", "latexcraft:chests/v3_boss_arena_titan_foundry/vault")
    c.place_chest(28, FLOOR_Y + 1, 5, "south", "latexcraft:chests/v3_boss_arena_titan_foundry/vault")
    c.place_chest(44, FLOOR_Y + 1, 5, "south", "latexcraft:chests/v3_boss_arena_titan_foundry/vault")
    c.place_chest(48, FLOOR_Y + 1, 5, "south", "latexcraft:chests/v3_boss_arena_titan_foundry/vault")
    # Vault instrumentation, beacons & sconces
    c.set(22, FLOOR_Y + 1, 5, MANIFOLD, ind_decor("south", "2"))
    c.set(50, FLOOR_Y + 1, 5, MANIFOLD, ind_decor("south", "2"))
    c.set(26, FLOOR_Y + 1, 9, CONSOLE, ind_decor("south", "1"))
    c.set(46, FLOOR_Y + 1, 9, CONSOLE, ind_decor("south", "1"))
    c.set(31, FLOOR_Y + 1, 6, BEACON, ind_decor("south", "2"))
    c.set(41, FLOOR_Y + 1, 6, BEACON, ind_decor("south", "2"))
    c.set(19, FLOOR_Y + 3, 8, SCONCE_MOLTEN, ind_decor("east", "1"))
    c.set(53, FLOOR_Y + 3, 8, SCONCE_MOLTEN, ind_decor("west", "1"))
    # North Roof Industrial Exhaust Crown (Z=4..12, y=31..35)
    c.fill(26, 31, 5, 46, 33, 11, FERRO_PLATE)
    c.fill(30, 34, 6, 42, 35, 10, HAZARD_GIRDER, {"axis": "x"})

    # 11. South Wing — Heavy Armored Blast Gatehouse & Control Booths (X:16..56, Z:58..71)
    c.fill(16, FLOOR_Y, 58, 56, 28, 70, BULKHEAD)
    # Wide 9x11 Grand Open Entrance Tunnel straight into Arena Center (X:32..40, Z:57..71, y=7..17)
    c.fill_air(32, FLOOR_Y + 1, 57, 40, 17, 71)
    c.fill(32, FLOOR_Y, 58, 40, FLOOR_Y, 71, CHROME_DECK)
    for z in range(58, 72):
        c.set(CENTER_X, FLOOR_Y, z, HAZARD_GIRDER, {"axis": "z"})
    # Frame the colossal South Blast Portal with Hazard Girders, Sealed Trim & Beacons
    for y in range(FLOOR_Y + 1, 19):
        c.set(31, y, 70, HAZARD_GIRDER, {"axis": "y"})
        c.set(41, y, 70, HAZARD_GIRDER, {"axis": "y"})
        c.set(31, y, 58, SEALED_TRIM, {"sealed": "false"})
        c.set(41, y, 58, SEALED_TRIM, {"sealed": "false"})
    c.fill(31, 18, 58, 41, 19, 70, HAZARD_GIRDER, {"axis": "x"})
    c.fill(31, 20, 70, 41, 21, 70, LED_CRIMSON)
    c.set(30, FLOOR_Y + 1, 71, FERRO_PLATE)
    c.set(30, FLOOR_Y + 2, 71, BEACON, ind_decor("south", "2"))
    c.set(42, FLOOR_Y + 1, 71, FERRO_PLATE)
    c.set(42, FLOOR_Y + 2, 71, BEACON, ind_decor("south", "2"))
    # Twin Flanking Security Control Booths with Framed Bulkhead Doors (X:20..29 & X:43..52, Z:60..68)
    for bx0, bx1, door_x, door_face in ((20, 29, 30, "west"), (43, 52, 42, "east")):
        c.fill_air(bx0 + 1, FLOOR_Y + 1, 61, bx1 - 1, 14, 67)
        c.fill(bx0 + 1, FLOOR_Y, 61, bx1 - 1, FLOOR_Y, 67, CHROME_DECK)
        # Properly framed bulkhead doorway opening into the gatehouse tunnel (at Z=64)
        # Solid wall jambs at Z=63 & Z=65, solid lintel at y=9, solid floor at y=6!
        c.set(door_x, FLOOR_Y, 64, CHROME_DECK)
        c.set(door_x, FLOOR_Y + 3, 64, BULKHEAD)
        c.set(door_x, FLOOR_Y + 1, 63, BULKHEAD)
        c.set(door_x, FLOOR_Y + 2, 63, BULKHEAD)
        c.set(door_x, FLOOR_Y + 1, 65, BULKHEAD)
        c.set(door_x, FLOOR_Y + 2, 65, BULKHEAD)
        # Clear passage directly on both sides of the door
        c.fill_air(door_x - 1, FLOOR_Y + 1, 64, door_x - 1, FLOOR_Y + 2, 64)
        c.fill_air(door_x + 1, FLOOR_Y + 1, 64, door_x + 1, FLOOR_Y + 2, 64)
        c.place_bulkhead_door(door_x, FLOOR_Y + 1, 64, door_face, "left")
        # Blast observation window looking south
        c.fill(bx0 + 2, FLOOR_Y + 2, 70, bx1 - 2, FLOOR_Y + 5, 70, BLAST_WINDOW)
        c.fill(bx0 + 2, FLOOR_Y + 2, 68, bx1 - 2, FLOOR_Y + 5, 69, AIR)
        # Booth furnishings
        mid_x = (bx0 + bx1) // 2
        c.set(mid_x, FLOOR_Y + 1, 66, CONSOLE, ind_decor("north", "1"))
        c.set(mid_x - 2, FLOOR_Y + 1, 62, SPECIMEN, ind_decor("south", "1"))
        c.set(mid_x + 2, FLOOR_Y + 1, 62, BRAZIER_CYAN, ind_decor("south", "1"))
        c.set(bx0 + 1 if bx0 == 20 else bx1 - 1, FLOOR_Y + 3, 64, VENT_FAN, ind_decor("east" if bx0 == 20 else "west", "1"))
    # Gatehouse Twin Roof Parapet Towers (y=29..35)
    for tx0 in (21, 45):
        c.fill(tx0, 29, 61, tx0 + 6, 33, 67, FERRO_PLATE)
        c.fill(tx0 + 1, 34, 62, tx0 + 5, 34, 66, HAZARD_GIRDER, {"axis": "x"})
        c.set(tx0 + 3, 35, 64, BEACON, ind_decor("south", "2"))

    # 12. Four Corner Colossal Industrial Cooling-Stack Bastions (NW, NE, SW, SE — grounded to y=0!)
    for sx0, sz0 in ((2, 2), (60, 2), (2, 60), (60, 60)):
        sx1, sz1 = sx0 + 10, sz0 + 10
        cx_s, cz_s = sx0 + 5, sz0 + 5
        # Massive armored square base (y=6..18)
        c.fill(sx0, FLOOR_Y, sz0, sx1, 18, sz1, BULKHEAD)
        c.fill(sx0, 7, sz0, sx1, 7, sz1, SEALED_TRIM, {"sealed": "false"})
        c.fill(sx0, 14, sz0, sx1, 14, sz1, HAZARD_GIRDER, {"axis": "x"})
        # Corner vertical reinforced steel columns
        for ox, oz in ((sx0, sz0), (sx1, sz0), (sx0, sz1), (sx1, sz1)):
            for y in range(FLOOR_Y + 1, 22):
                c.set(ox, y, oz, CITADEL_COL, {"axis": "y"})
            c.set(ox, 22, oz, BEACON, ind_decor("south", "2"))
        # Rising smokestack shaft (y=19..33) with glowing molten exhaust core
        c.fill(sx0 + 2, 19, sz0 + 2, sx1 - 2, 32, sz1 - 2, FERRO_PLATE)
        c.fill(sx0 + 2, 26, sz0 + 2, sx1 - 2, 26, sz1 - 2, LED_CRIMSON)
        c.fill(sx0 + 2, 31, sz0 + 2, sx1 - 2, 31, sz1 - 2, HAZARD_GIRDER, {"axis": "x"})
        # Hollow chimney core with glowing molten basin inside stack top (enclosed by masonry!)
        c.fill_air(cx_s - 1, 24, cz_s - 1, cx_s + 1, 33, cz_s + 1)
        c.fill(cx_s - 1, 22, cz_s - 1, cx_s + 1, 23, cz_s + 1, MOLTEN_LATEX, {"level": "0"})
        # Blast window vertical slits on stack faces
        for oy in range(20, 26):
            c.set(cx_s, oy, sz0 + 2, BLAST_WINDOW)
            c.set(cx_s, oy, sz1 - 2, BLAST_WINDOW)
            c.set(sx0 + 2, oy, cz_s, BLAST_WINDOW)
            c.set(sx1 - 2, oy, cz_s, BLAST_WINDOW)
        # Crown exhaust vents on top rim (y=33)
        for ox, oz in ((cx_s - 2, cz_s), (cx_s + 2, cz_s), (cx_s, cz_s - 2), (cx_s, cz_s + 2)):
            c.set(ox, 33, oz, VENT_FAN, ind_decor("south", "2"))

    # 13. Auto-connect walls and 6-way pressurized pipes
    auto_connect_walls_and_pipes(c)
    return c


# ---------------------------------------------------------------------------
# Jigsaw Slicing & MC 26.4 Native NBT Serialization
# ---------------------------------------------------------------------------


def build_piece_nbt(
    canvas: VoxelCanvas,
    x0: int,
    x1: int,
    z0: int,
    z1: int,
    sy: int,
    jigsaw_placements: list[tuple[int, int, int, str, nbt_io.NbtTag]],
) -> nbt_io.NbtFile:
    """Slices a sub-box from canvas into a native MC 26.4 StructureTemplate (.nbt)."""
    sx = x1 - x0 + 1
    sz = z1 - z0 + 1

    palette_list: list[nbt_io.NbtTag] = []
    palette_idx: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}

    def intern_state(bid: str, props: dict[str, str]) -> int:
        key = (bid, tuple(sorted(props.items())))
        if key in palette_idx:
            return palette_idx[key]
        entry: dict[str, nbt_io.NbtTag] = {"id": nbt_io.nbt_str(bid)}
        if props:
            entry["properties"] = nbt_io.nbt_compound({k: nbt_io.nbt_str(v) for k, v in sorted(props.items())})
        idx = len(palette_list)
        palette_list.append(nbt_io.nbt_compound(entry))
        palette_idx[key] = idx
        return idx

    jigsaw_map: dict[tuple[int, int, int], tuple[str, nbt_io.NbtTag]] = {
        (lx, ly, lz): (orient, be) for lx, ly, lz, orient, be in jigsaw_placements
    }

    blocks_tags: list[nbt_io.NbtTag] = []
    for ly in range(sy):
        for lz in range(sz):
            cz = z0 + lz
            for lx in range(sx):
                cx = x0 + lx
                if (lx, ly, lz) in jigsaw_map:
                    orient, be = jigsaw_map[(lx, ly, lz)]
                    st = intern_state("minecraft:jigsaw", {"orientation": orient})
                    blocks_tags.append(nbt_io.nbt_compound({
                        "nbt": be.copy(),
                        "pos": nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(lx), nbt_io.nbt_int(ly), nbt_io.nbt_int(lz)]),
                        "state": nbt_io.nbt_int(st),
                    }))
                    continue
                cell = canvas.get(cx, ly, cz)
                if cell is None:
                    continue
                bid, props, be = cell
                st = intern_state(bid, props)
                bm: dict[str, nbt_io.NbtTag] = {}
                if be is not None:
                    bm["nbt"] = be.copy()
                bm["pos"] = nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(lx), nbt_io.nbt_int(ly), nbt_io.nbt_int(lz)])
                bm["state"] = nbt_io.nbt_int(st)
                blocks_tags.append(nbt_io.nbt_compound(bm))

    root = nbt_io.nbt_compound({
        "DataVersion": nbt_io.nbt_int(DATA_VERSION),
        "size": nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(sx), nbt_io.nbt_int(sy), nbt_io.nbt_int(sz)]),
        "palette": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, palette_list),
        "blocks": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, blocks_tags),
        "entities": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, []),
    })
    return nbt_io.NbtFile(root_name="", root=root, compressed=True)


def slice_arena_to_jigsaw_pieces(
    canvas: VoxelCanvas,
    struct_id: str,
    file_prefix: str,
    role_names: dict[str, str],
    tag_prefix: str,
    seam_final_state: str,
) -> dict[str, tuple[str, str, nbt_io.NbtFile, tuple[int, int, int, int, int]]]:
    """Slices a 73x38x73 arena canvas into 9 deterministic Jigsaw .nbt pieces.

    Returns dict[role] = (piece_stem, pool_name, NbtFile, (x0, x1, z0, z1, sy)).
    All 8 Jigsaw pairs sit at y=5 inside the solid masonry sub-floor so seams are
    100% invisible once replaced by `seam_final_state` and uniquely rotation-locked!
    """
    jy = 5
    pool_prefix = f"latexcraft:{struct_id}"

    # Per-role Jigsaw placements in piece-local coordinates
    jigsaws_by_role: dict[str, list[tuple[int, int, int, str, nbt_io.NbtTag]]] = {
        "core": [
            (21, jy, 0, "north_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_north_in", f"{pool_prefix}/north_vault", seam_final_state)),
            (21, jy, 42, "south_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_south_in", f"{pool_prefix}/south_gate", seam_final_state)),
            (0, jy, 21, "west_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_west_in", f"{pool_prefix}/west_wing", seam_final_state)),
            (42, jy, 21, "east_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_east_in", f"{pool_prefix}/east_wing", seam_final_state)),
        ],
        "north": [
            (21, jy, 14, "south_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_north_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
            (0, jy, 7, "west_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_nw_in", f"{pool_prefix}/nw_bastion", seam_final_state)),
            (42, jy, 7, "east_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_ne_in", f"{pool_prefix}/ne_bastion", seam_final_state)),
        ],
        "south": [
            (21, jy, 0, "north_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_south_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
            (0, jy, 7, "west_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_sw_in", f"{pool_prefix}/sw_bastion", seam_final_state)),
            (42, jy, 7, "east_up", make_jigsaw_be("minecraft:empty", f"latexcraft:{tag_prefix}_se_in", f"{pool_prefix}/se_bastion", seam_final_state)),
        ],
        "west": [
            (14, jy, 21, "east_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_west_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
        ],
        "east": [
            (0, jy, 21, "west_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_east_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
        ],
        "nw": [
            (14, jy, 7, "east_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_nw_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
        ],
        "ne": [
            (0, jy, 7, "west_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_ne_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
        ],
        "sw": [
            (14, jy, 7, "east_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_sw_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
        ],
        "se": [
            (0, jy, 7, "west_up", make_jigsaw_be(f"latexcraft:{tag_prefix}_se_in", "minecraft:empty", "minecraft:empty", seam_final_state)),
        ],
    }

    pieces: dict[str, tuple[str, str, nbt_io.NbtFile, tuple[int, int, int, int, int]]] = {}
    for role, pool_name, x0, x1, z0, z1, sy in SLICE_LAYOUT:
        piece_stem = f"{file_prefix}_{role_names[role]}"
        # Guarantee seam_final_state cell exists on canvas at y=5 for smooth connectivity
        nbt_file = build_piece_nbt(canvas, x0, x1, z0, z1, sy, jigsaws_by_role[role])
        pieces[role] = (piece_stem, pool_name, nbt_file, (x0, x1, z0, z1, sy))
    return pieces


# ---------------------------------------------------------------------------
# JSON Generators (Template Pools, Structures, Structure Set, Biome Tags, Loot)
# ---------------------------------------------------------------------------


def write_json_lf(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def make_loot_entry(name: str, weight: int, min_c: int | None = None, max_c: int | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"type": "minecraft:item", "name": name, "weight": weight}
    if min_c is not None and max_c is not None:
        e["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": min_c, "max": max_c},
        }
    return e


def build_loot_tables() -> dict[str, dict[str, Any]]:
    """Builds 4 strict MC 26.4 Age 9+ Boss Arena chest loot tables (0 dupes, 0 junk, 0 seeds)."""
    tables: dict[str, dict[str, Any]] = {}

    # 1. Abyssal Maw Sovereign Reward Vault (4 chests in North Dome Vault)
    tables["chests/v3_boss_arena_abyssal_maw/vault"] = {
        "type": "minecraft:chest",
        "random_sequence": "latexcraft:chests/v3_boss_arena_abyssal_maw/vault",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    make_loot_entry("latexcraft:processed_latex_orb", 10, 3, 6),
                    make_loot_entry("latexcraft:abyssal_latexite_ingot", 9, 2, 5),
                    make_loot_entry("latexcraft:aether_elastomer_shard", 5, 1, 3),
                    make_loot_entry("latexcraft:cult_goo_glaive", 4),
                    make_loot_entry("latexcraft:rubber_rope_launcher", 4),
                    make_loot_entry("latexcraft:obsidian_relic_pedestal", 4),
                    make_loot_entry("latexcraft:latex_tank_large", 4),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                "entries": [
                    make_loot_entry("latexcraft:phosphor_crystal", 12, 4, 10),
                    make_loot_entry("latexcraft:silicone_beryl_crystal", 10, 3, 7),
                    make_loot_entry("latexcraft:elastium_ingot", 10, 3, 7),
                    make_loot_entry("latexcraft:rubber_steel_ingot", 10, 4, 8),
                    make_loot_entry("latexcraft:v3_struct_abyssal_dome_glass", 8, 4, 12),
                    make_loot_entry("latexcraft:v3_decor_jelly_lantern", 7, 2, 4),
                    make_loot_entry("latexcraft:liquid_goo_bucket", 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    make_loot_entry("minecraft:diamond", 7, 2, 4),
                    make_loot_entry("minecraft:netherite_scrap", 3, 1, 2),
                    make_loot_entry("minecraft:golden_apple", 6, 1, 3),
                    make_loot_entry("minecraft:enchanted_golden_apple", 1),
                    make_loot_entry("minecraft:heart_of_the_sea", 4, 1, 1),
                    make_loot_entry("minecraft:prismarine_crystals", 9, 6, 14),
                ],
            },
        ],
    }

    # 2. Abyssal Maw Dome Gallery Supply Chests (4 chests in E/W air-pocket domes)
    tables["chests/v3_boss_arena_abyssal_maw/gallery"] = {
        "type": "minecraft:chest",
        "random_sequence": "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    make_loot_entry("latexcraft:phosphor_crystal", 12, 3, 8),
                    make_loot_entry("latexcraft:phosphor_dust", 10, 4, 10),
                    make_loot_entry("latexcraft:abyssal_latexite_dust", 8, 2, 5),
                    make_loot_entry("latexcraft:tactical_gas_mask", 4),
                    make_loot_entry("latexcraft:filter_cartridge", 9, 2, 4),
                    make_loot_entry("latexcraft:black_liquid_latex_bucket", 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    make_loot_entry("latexcraft:vulcanized_rubber", 12, 4, 10),
                    make_loot_entry("latexcraft:latex_sheet", 10, 4, 8),
                    make_loot_entry("latexcraft:v3_struct_sunken_phosphor_bricks", 8, 6, 14),
                    make_loot_entry("latexcraft:v3_decor_abyssal_sonar_buoy", 5, 1, 2),
                    make_loot_entry("minecraft:golden_apple", 6, 1, 2),
                    make_loot_entry("minecraft:ender_pearl", 7, 2, 4),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                "entries": [
                    make_loot_entry("minecraft:diamond", 6, 1, 3),
                    make_loot_entry("minecraft:nautilus_shell", 9, 2, 4),
                    make_loot_entry("minecraft:amethyst_shard", 10, 4, 10),
                    make_loot_entry("minecraft:sea_lantern", 8, 2, 6),
                ],
            },
        ],
    }

    # 3. Titan Foundry Sovereign Reward Vault (4 chests in North Reactor Vault)
    tables["chests/v3_boss_arena_titan_foundry/vault"] = {
        "type": "minecraft:chest",
        "random_sequence": "latexcraft:chests/v3_boss_arena_titan_foundry/vault",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    make_loot_entry("latexcraft:ferro_polymer_ingot", 11, 3, 6),
                    make_loot_entry("latexcraft:ferro_polymer_plate", 9, 2, 5),
                    make_loot_entry("latexcraft:aether_elastomer_ingot", 5, 1, 2),
                    make_loot_entry("latexcraft:rubber_steel_maul", 4),
                    make_loot_entry("latexcraft:rubber_steel_chestplate", 4),
                    make_loot_entry("latexcraft:vulcanizer", 4),
                    make_loot_entry("latexcraft:molten_latex_bucket", 7),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                "entries": [
                    make_loot_entry("latexcraft:chrome_ferrite_ingot", 12, 4, 9),
                    make_loot_entry("latexcraft:chrome_ferrite_plate", 10, 3, 6),
                    make_loot_entry("latexcraft:vulcanite_ingot", 10, 3, 7),
                    make_loot_entry("latexcraft:rubber_steel_ingot", 10, 4, 10),
                    make_loot_entry("latexcraft:processed_latex_orb", 9, 2, 5),
                    make_loot_entry("latexcraft:prismatic_amber_gem", 7, 2, 4),
                    make_loot_entry("latexcraft:v3_struct_riveted_ferro_plating", 8, 6, 14),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    make_loot_entry("minecraft:diamond", 7, 2, 4),
                    make_loot_entry("minecraft:netherite_scrap", 3, 1, 2),
                    make_loot_entry("minecraft:golden_apple", 6, 1, 3),
                    make_loot_entry("minecraft:enchanted_golden_apple", 1),
                    make_loot_entry("minecraft:iron_block", 8, 1, 3),
                    make_loot_entry("minecraft:obsidian", 9, 4, 10),
                ],
            },
        ],
    }

    # 4. Titan Foundry Industrial Armory Chests (4 chests in E/W foundry bays)
    tables["chests/v3_boss_arena_titan_foundry/armory"] = {
        "type": "minecraft:chest",
        "random_sequence": "latexcraft:chests/v3_boss_arena_titan_foundry/armory",
        "pools": [
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                "entries": [
                    make_loot_entry("latexcraft:chrome_ferrite_plate", 11, 2, 5),
                    make_loot_entry("latexcraft:ferro_polymer_dust", 10, 3, 7),
                    make_loot_entry("latexcraft:vulcanite_crystal", 9, 2, 6),
                    make_loot_entry("latexcraft:rubber_steel_blade", 4),
                    make_loot_entry("latexcraft:rubber_steel_helmet", 4),
                    make_loot_entry("latexcraft:molten_latex_bucket", 6),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                "entries": [
                    make_loot_entry("latexcraft:steel_ring", 11, 3, 8),
                    make_loot_entry("latexcraft:vulcanized_rubber", 12, 4, 10),
                    make_loot_entry("latexcraft:elastium_sheet", 9, 2, 6),
                    make_loot_entry("latexcraft:v3_decor_pressurized_pipe", 7, 4, 8),
                    make_loot_entry("latexcraft:v3_decor_hazard_beacon", 6, 1, 3),
                    make_loot_entry("latexcraft:filter_cartridge", 8, 2, 4),
                ],
            },
            {
                "rolls": {"type": "minecraft:uniform", "min": 1, "max": 2},
                "entries": [
                    make_loot_entry("minecraft:diamond", 6, 1, 3),
                    make_loot_entry("minecraft:golden_apple", 7, 1, 2),
                    make_loot_entry("minecraft:redstone_block", 8, 1, 3),
                    make_loot_entry("minecraft:blaze_rod", 8, 2, 5),
                ],
            },
        ],
    }

    return tables


def build_structure_jsons() -> dict[str, dict[str, Any]]:
    abyssal = {
        "type": "minecraft:jigsaw",
        "biomes": "#latexcraft:has_structure/v3_boss_arena_abyssal_maw",
        "liquid_settings": "ignore_waterlogging",
        "max_distance_from_center": 80,
        "project_start_to_heightmap": "OCEAN_FLOOR_WG",
        "size": 2,
        "spawn_overrides": {
            "monster": {
                "bounding_box": "piece",
                "spawns": [
                    {
                        "type": "latexcraft:abyssal_kraken_spawn",
                        "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2},
                        "weight": 10,
                    },
                    {
                        "type": "latexcraft:coral_mimic_crab",
                        "count": 1,
                        "weight": 7,
                    },
                    {
                        "type": "latexcraft:latex_tendril_horror",
                        "count": 1,
                        "weight": 5,
                    },
                ],
            }
        },
        "start_height": {"absolute": -7},
        "start_pool": "latexcraft:v3_boss_arena_abyssal_maw/start",
        "step": "surface_structures",
        "terrain_adaptation": "beard_thin",
        "use_expansion_hack": False,
    }

    foundry = {
        "type": "minecraft:jigsaw",
        "biomes": "#latexcraft:has_structure/v3_boss_arena_titan_foundry",
        "liquid_settings": "ignore_waterlogging",
        "max_distance_from_center": 80,
        "project_start_to_heightmap": "WORLD_SURFACE_WG",
        "size": 2,
        "spawn_overrides": {
            "monster": {
                "bounding_box": "piece",
                "spawns": [
                    {
                        "type": "latexcraft:vulcanized_juggernaut",
                        "count": 1,
                        "weight": 8,
                    },
                    {
                        "type": "latexcraft:latex_drone",
                        "count": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2},
                        "weight": 9,
                    },
                    {
                        "type": "latexcraft:spire_sentinel",
                        "count": 1,
                        "weight": 6,
                    },
                ],
            }
        },
        "start_height": {"absolute": -7},
        "start_pool": "latexcraft:v3_boss_arena_titan_foundry/start",
        "step": "surface_structures",
        "terrain_adaptation": "beard_thin",
        "use_expansion_hack": False,
    }
    return {
        "v3_boss_arena_abyssal_maw": abyssal,
        "v3_boss_arena_titan_foundry": foundry,
    }


def build_structure_set_json() -> dict[str, Any]:
    return {
        "placement": {
            "type": "minecraft:random_spread",
            "salt": STRUCTURE_SET_SALT,
            "separation": STRUCTURE_SET_SEPARATION,
            "spacing": STRUCTURE_SET_SPACING,
        },
        "structures": [
            {"structure": "latexcraft:v3_boss_arena_abyssal_maw", "weight": 1},
            {"structure": "latexcraft:v3_boss_arena_titan_foundry", "weight": 1},
        ],
    }


def build_template_pool_json(nbt_location: str) -> dict[str, Any]:
    return {
        "fallback": "minecraft:empty",
        "elements": [
            {
                "weight": 1,
                "element": {
                    "element_type": "minecraft:single_pool_element",
                    "location": nbt_location,
                    "processors": {"processors": []},
                    "projection": "rigid",
                },
            }
        ],
    }


# ---------------------------------------------------------------------------
# Exhaustive Automated Verification Suite
# ---------------------------------------------------------------------------


def load_known_latexcraft_blocks_and_items() -> tuple[set[str], set[str]]:
    bs_dir = ASSETS_ROOT / "blockstates"
    blocks = {f"latexcraft:{p.stem}" for p in bs_dir.glob("*.json")}
    blocks.update(BOSS_ALTAR_CONTRACTS.keys())
    items_dir = ASSETS_ROOT / "items"
    items = {f"latexcraft:{p.stem}" for p in items_dir.glob("*.json")}
    return blocks, items


def rotate_pos_xz(x: int, z: int, sx: int, sz: int, rot_steps: int) -> tuple[int, int]:
    """Clockwise 90-deg rotation matching MC Rotation (0, 1=CW90, 2=180, 3=CCW90)."""
    r = rot_steps % 4
    if r == 0:
        return x, z
    if r == 1:
        return sz - 1 - z, x
    if r == 2:
        return sx - 1 - x, sz - 1 - z
    return z, sx - 1 - x


def rotate_dir(d: str, rot_steps: int) -> str:
    order = ["north", "east", "south", "west"]
    if d not in order:
        return d
    return order[(order.index(d) + rot_steps) % 4]


def opp_dir(d: str) -> str:
    return {"north": "south", "south": "north", "east": "west", "west": "east"}[d]


DIR_XZ = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


def verify_all(
    arena_specs: list[dict[str, Any]],
    loot_tables: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    known_blocks, known_items = load_known_latexcraft_blocks_and_items()
    non_structural = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void"}
    low_tier_junk = {"minecraft:torch", "minecraft:stick", "minecraft:dirt", "minecraft:cobblestone"}

    report: dict[str, Any] = {"arenas": {}, "invalid_blocks": 0, "floating_blocks": 0, "overlap_errors": 0}

    # 1. Verify loot tables strictly
    for rel, lt in loot_tables.items():
        assert lt["type"] == "minecraft:chest", f"{rel}: wrong type"
        assert lt["random_sequence"] == f"latexcraft:{rel}", f"{rel}: mismatched random_sequence"
        raw = json.dumps(lt)
        assert '"functions"' not in raw and '"function"' not in raw and '"conditions"' not in raw, f"{rel}: legacy keys!"
        assert len(lt["pools"]) >= 3, f"{rel}: needs >=3 pools"
        seen_across: set[str] = set()
        for pi, pool in enumerate(lt["pools"]):
            seen_pool: set[str] = set()
            for entry in pool["entries"]:
                item = entry["name"]
                assert item != "latexcraft:latex_tree_seeds", f"{rel}: forbidden seeds"
                assert item not in low_tier_junk, f"{rel}: forbidden junk {item}"
                if item.startswith("latexcraft:"):
                    assert item in known_items, f"{rel}: unknown latexcraft item {item}"
                assert item not in seen_pool, f"{rel} pool {pi}: duplicate {item}"
                assert item not in seen_across, f"{rel}: cross-pool duplicate {item}"
                seen_pool.add(item)
                seen_across.add(item)

    # 2. Verify every arena & its 9 Jigsaw pieces
    for spec in arena_specs:
        struct_id = spec["struct_id"]
        pieces = spec["pieces"]
        altar_id = spec["altar_id"]
        unseal_xz = spec["unseal_xz"]
        unseal_y_min, unseal_y_max = spec["unseal_y"]

        # Load back from disk to guarantee GZIP round-trip perfection
        loaded_pieces: dict[str, nbt_io.StructureNbt] = {}
        piece_stats: dict[str, Any] = {}
        for role, (stem, pool_name, _nbt, _bounds) in pieces.items():
            nbt_path = DATA_ROOT / "structure" / f"{stem}.nbt"
            st = nbt_io.load_structure(nbt_path)
            loaded_pieces[role] = st
            assert st.data_version == DATA_VERSION, f"{stem}: bad DataVersion {st.data_version}"
            assert st.palette_name_key == "id" and st.palette_props_key == "properties", f"{stem}: legacy palette keys!"
            assert max(st.size) <= 48, f"{stem}: exceeds 48 cube: {st.size}"

            # Palette audit
            for bid, props in st._palette_cache:
                if bid.startswith("latexcraft:"):
                    if bid not in known_blocks:
                        report["invalid_blocks"] += 1
                        raise AssertionError(f"{stem}: unknown block {bid}")
                    if bid in BOSS_ALTAR_CONTRACTS:
                        contract = BOSS_ALTAR_CONTRACTS[bid]
                        assert set(props.keys()) == set(contract.keys()), f"{stem}: altar props mismatch {props} vs {contract}"
                        for k, v in props.items():
                            assert v in contract[k], f"{stem}: invalid altar prop {k}={v}"
                elif bid.startswith("minecraft:"):
                    assert bid in VANILLA_ALLOWED_BLOCKS, f"{stem}: unexpected vanilla block {bid}"
                    allowed_p = VANILLA_ALLOWED_BLOCKS[bid]
                    for k, v in props.items():
                        assert k in allowed_p and v in allowed_p[k], f"{stem}: invalid vanilla prop {bid} {k}={v}"
                else:
                    raise AssertionError(f"{stem}: unexpected namespace {bid}")

            # 6-neighbor BFS from y=0 foundation skirt PER PIECE (0 floating blocks!)
            structural: set[tuple[int, int, int]] = set()
            q: collections.deque[tuple[int, int, int]] = collections.deque()
            visited: set[tuple[int, int, int]] = set()
            y0_cnt = y1_cnt = y2_cnt = 0
            for pos, bid, _props, _be in st.iter_blocks():
                if bid not in non_structural:
                    structural.add(pos)
                    if pos[1] == 0:
                        y0_cnt += 1
                        visited.add(pos)
                        q.append(pos)
                    elif pos[1] == 1:
                        y1_cnt += 1
                    elif pos[1] == 2:
                        y2_cnt += 1
            min_y0 = max(4, min(st.sx, st.sz))
            assert y0_cnt >= min_y0 and y1_cnt > 0 and y2_cnt > 0, (
                f"{stem}: weak skirt y0={y0_cnt} y1={y1_cnt} y2={y2_cnt} min={min_y0}"
            )
            while q:
                cx, cy, cz = q.popleft()
                for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                    nb = (cx + dx, cy + dy, cz + dz)
                    if nb in structural and nb not in visited:
                        visited.add(nb)
                        q.append(nb)
            floating = structural - visited
            if floating:
                sample = [(p, st.get_id(*p)) for p in sorted(floating)[:8]]
                report["floating_blocks"] += len(floating)
                raise AssertionError(f"{stem}: {len(floating)} floating blocks! sample={sample}")

            piece_stats[stem] = {
                "size": list(st.size),
                "blocks": len(st.blocks),
                "palette": len(st._palette_cache),
                "y0_solid": y0_cnt,
            }

        # 3. Full 4-rotation 3D MC 26.4 Jigsaw Assembly Simulation
        pool_to_role = {pool_name: role for role, (_stem, pool_name, _nbt, _b) in pieces.items()}
        for start_rot in range(4):
            placed: list[tuple[str, tuple[int, int, int], int, tuple[int, int, int]]] = []
            # Origin of core at (0, 0, 0)
            core_st = loaded_pieces["core"]
            csx, csy, csz = core_st.size
            rsx, rsz = (csz, csx) if start_rot % 2 == 1 else (csx, csz)
            placed.append(("core", (0, 0, 0), start_rot, (rsx, csy, rsz)))
            boxes: list[tuple[int, int, int, int, int, int, str]] = [(0, 0, 0, rsx - 1, csy - 1, rsz - 1, "core")]
            queue = collections.deque([("core", (0, 0, 0), start_rot, 0)])

            while queue:
                p_role, (ox, oy, oz), p_rot, depth = queue.popleft()
                if depth >= 2:
                    continue
                p_st = loaded_pieces[p_role]
                for (lx, ly, lz), bid, props, be in p_st.iter_blocks():
                    if bid != "minecraft:jigsaw" or be is None:
                        continue
                    pool_full = str(be.value["pool"].value)
                    target_name = str(be.value["target"].value)
                    if pool_full == "minecraft:empty" or target_name == "minecraft:empty":
                        continue
                    pool_short = pool_full.split("/")[-1]
                    child_role = pool_to_role[pool_short]
                    child_st = loaded_pieces[child_role]

                    p_front_local = props["orientation"].split("_")[0]
                    p_front_world = rotate_dir(p_front_local, p_rot)
                    rx, rz = rotate_pos_xz(lx, lz, p_st.sx, p_st.sz, p_rot)
                    wx, wy, wz = ox + rx, oy + ly, oz + rz
                    dx, dz = DIR_XZ[p_front_world]
                    attach_x, attach_y, attach_z = wx + dx, wy, wz + dz
                    needed_front = opp_dir(p_front_world)

                    # Find unique valid child rotation matching target_name & opposite front
                    matched = None
                    for c_rot in range(4):
                        for (clx, cly, clz), cbid, cprops, cbe in child_st.iter_blocks():
                            if cbid != "minecraft:jigsaw" or cbe is None:
                                continue
                            if str(cbe.value["name"].value) != target_name:
                                continue
                            c_front_local = cprops["orientation"].split("_")[0]
                            if rotate_dir(c_front_local, c_rot) == needed_front:
                                crx, crz = rotate_pos_xz(clx, clz, child_st.sx, child_st.sz, c_rot)
                                cox, coy, coz = attach_x - crx, attach_y - cly, attach_z - crz
                                matched = (c_rot, (cox, coy, coz))
                                break
                        if matched is not None:
                            break
                    assert matched is not None, f"{struct_id} rot={start_rot}: failed to match {p_role}->{child_role}"
                    c_rot, (cox, coy, coz) = matched
                    crsx, crsz = (child_st.sz, child_st.sx) if c_rot % 2 == 1 else (child_st.sx, child_st.sz)
                    nb_box = (cox, coy, coz, cox + crsx - 1, coy + child_st.sy - 1, coz + crsz - 1, child_role)
                    for ex0, ey0, ez0, ex1, ey1, ez1, erole in boxes:
                        overlap = not (
                            nb_box[3] < ex0 or nb_box[0] > ex1
                            or nb_box[4] < ey0 or nb_box[1] > ey1
                            or nb_box[5] < ez0 or nb_box[2] > ez1
                        )
                        if overlap:
                            report["overlap_errors"] += 1
                            raise AssertionError(f"{struct_id} rot={start_rot}: overlap {child_role} {nb_box} vs {erole}")
                    boxes.append(nb_box)
                    placed.append((child_role, (cox, coy, coz), c_rot, (crsx, child_st.sy, crsz)))
                    queue.append((child_role, (cox, coy, coz), c_rot, depth + 1))

            assert len(placed) == 9, f"{struct_id} rot={start_rot}: expected 9 assembled pieces, got {len(placed)}"
            min_x = min(b[0] for b in boxes)
            max_x = max(b[3] for b in boxes)
            min_y = min(b[1] for b in boxes)
            max_y = max(b[4] for b in boxes)
            min_z = min(b[2] for b in boxes)
            max_z = max(b[5] for b in boxes)
            span = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)
            assert span == (CANVAS_SX, CANVAS_SY, CANVAS_SZ), f"{struct_id} rot={start_rot}: wrong assembled span {span}"

        # 4. Verify Altar Exact Coords, ArenaSealedTrimBox Containment, Chest Reachability & Boss Clearance
        canvas: VoxelCanvas = spec["canvas"]
        altars = [pos for pos, (bid, _p, _be) in canvas.cells.items() if bid == altar_id]
        assert altars == [(CENTER_X, ALTAR_Y, CENTER_Z)], f"{struct_id}: expected 1 altar at {(CENTER_X, ALTAR_Y, CENTER_Z)}, got {altars}"

        sealed_positions = [pos for pos, (bid, _p, _be) in canvas.cells.items() if bid == "latexcraft:v3_struct_arena_sealed_trim"]
        assert len(sealed_positions) >= 200, f"{struct_id}: expected >=200 sealed trim blocks, got {len(sealed_positions)}"
        for sx, sy, sz in sealed_positions:
            dx, dy, dz = sx - CENTER_X, sy - ALTAR_Y, sz - CENTER_Z
            assert abs(dx) <= unseal_xz and abs(dz) <= unseal_xz and unseal_y_min <= dy <= unseal_y_max, (
                f"{struct_id}: sealed trim at {(sx, sy, sz)} outside boss unsealArenaBox!"
            )

        chests = [pos for pos, (bid, _p, _be) in canvas.cells.items() if bid == "minecraft:chest"]
        assert len(chests) == 8, f"{struct_id}: expected 8 chests, got {len(chests)}"

        # 3D Player Reachability BFS from South Entrance (36, 7, 71) to Altar adjacent & all 8 Chests adjacent
        passable = {"minecraft:air", "latexcraft:black_liquid_latex_block", "latexcraft:v3_decor_bulkhead_door", None}
        start_pt = (CENTER_X, FLOOR_Y + 1, 71)
        vis_nav = {start_pt}
        q_nav = collections.deque([start_pt])
        while q_nav:
            nx, ny, nz = q_nav.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                px, py, pz = nx + dx, ny + dy, nz + dz
                if not (0 <= px < CANVAS_SX and FLOOR_Y <= py <= 26 and 0 <= pz < CANVAS_SZ):
                    continue
                if (px, py, pz) in vis_nav:
                    continue
                b0 = canvas.get_id(px, py, pz)
                b1 = canvas.get_id(px, py + 1, pz)
                if b0 in passable and b1 in passable:
                    # For dry arena, ensure player can walk or climb steps (max step up from floor/fluid)
                    if struct_id == "v3_boss_arena_titan_foundry" and py > FLOOR_Y + 2:
                        continue
                    vis_nav.add((px, py, pz))
                    q_nav.append((px, py, pz))

        altar_reached = any(
            (CENTER_X + ox, ALTAR_Y + oy, CENTER_Z + oz) in vis_nav
            for ox, oy, oz in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, -1, 2), (0, 0, 2), (0, 1, 0))
        )
        assert altar_reached, f"{struct_id}: summon altar NOT reachable from South entrance!"
        for ch_pos in chests:
            ch_reached = any(
                (ch_pos[0] + ox, ch_pos[1] + oy, ch_pos[2] + oz) in vis_nav
                for ox, oy, oz in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0))
            )
            assert ch_reached, f"{struct_id}: chest at {ch_pos} NOT reachable from South entrance!"

        # Boss clear combat volume check
        if struct_id == "v3_boss_arena_abyssal_maw":
            for y in range(FLOOR_Y + 3, 25):
                for z in range(CENTER_Z - 15, CENTER_Z + 16):
                    for x in range(CENTER_X - 15, CENTER_X + 16):
                        if math.hypot(x - CENTER_X, z - CENTER_Z) <= 15.5:
                            assert canvas.get_id(x, y, z) == "latexcraft:black_liquid_latex_block", (
                                f"Abyssal Maw combat volume obstructed at {(x, y, z)}={canvas.get_id(x, y, z)}"
                            )
        else:
            for y in range(FLOOR_Y + 3, 24):
                for z in range(CENTER_Z - 11, CENTER_Z + 12):
                    for x in range(CENTER_X - 11, CENTER_X + 12):
                        assert canvas.get_id(x, y, z) == "minecraft:air", (
                            f"Titan Foundry combat volume obstructed at {(x, y, z)}={canvas.get_id(x, y, z)}"
                        )

        report["arenas"][struct_id] = {
            "assembled_footprint": [CANVAS_SX, CANVAS_SY, CANVAS_SZ],
            "piece_count": 9,
            "altar_block": altar_id,
            "altar_canvas_coords": [CENTER_X, ALTAR_Y, CENTER_Z],
            "altar_core_local_coords": [21, ALTAR_Y, 21],
            "sealed_trim_count": len(sealed_positions),
            "chest_count": len(chests),
            "pieces": piece_stats,
        }

    return report


def render_qa_previews(arena_specs: list[dict[str, Any]]) -> list[str]:
    """Renders crisp top-down + E-W cross-section PNG previews into build/qa_structures_v3/."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return []

    out_dir = MOD_ROOT / "build" / "qa_structures_v3"
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[str] = []

    color_map = {
        "latexcraft:v3_struct_sunken_phosphor_bricks": (28, 72, 92),
        "latexcraft:v3_struct_coral_veined_masonry": (38, 168, 178),
        "latexcraft:v3_struct_opalescent_tile": (146, 210, 224),
        "latexcraft:v3_struct_abyssal_dome_glass": (110, 232, 245),
        "latexcraft:v3_struct_luminous_mosaic_floor": (66, 212, 228),
        "latexcraft:v3_struct_abyssal_sanctuary_pillar": (52, 140, 162),
        "latexcraft:v3_geo_rock_abyssal_stone": (22, 34, 48),
        "latexcraft:phosphor_latexite_block": (80, 255, 240),
        "latexcraft:black_liquid_latex_block": (18, 22, 34),
        "latexcraft:v3_struct_arena_sealed_trim": (225, 62, 82),
        "latexcraft:v3_kraken_summon_altar": (255, 230, 80),
        "latexcraft:v3_juggernaut_summon_altar": (255, 200, 50),
        "latexcraft:v3_struct_ribbed_bulkhead": (54, 58, 66),
        "latexcraft:v3_struct_riveted_ferro_plating": (78, 86, 98),
        "latexcraft:v3_struct_chrome_deck_tile": (132, 144, 158),
        "latexcraft:v3_struct_acoustic_rubber_panel": (32, 34, 40),
        "latexcraft:v3_struct_hazard_steel_girder": (232, 172, 38),
        "latexcraft:v3_struct_armored_blast_window": (112, 168, 214),
        "latexcraft:v3_struct_led_strip_paneling": (46, 230, 242),
        "latexcraft:v3_struct_crimson_led_paneling": (235, 58, 72),
        "latexcraft:v3_struct_citadel_reinforced_column": (94, 102, 114),
        "latexcraft:v3_struct_obsidian_latex_fortress_brick": (36, 30, 44),
        "latexcraft:v3_struct_molten_veined_basalt_brick": (145, 56, 32),
        "latexcraft:v3_struct_scorched_chrome_grating": (188, 128, 72),
        "latexcraft:v3_struct_crimson_rune_tile": (220, 48, 88),
        "latexcraft:molten_latex_block": (255, 110, 24),
        "latexcraft:v3_decor_pressurized_pipe": (76, 198, 212),
        "latexcraft:v3_decor_jelly_lantern": (128, 255, 232),
        "latexcraft:v3_decor_hazard_beacon": (255, 142, 30),
        "minecraft:chest": (218, 165, 52),
    }

    def color_for(bid: str | None) -> tuple[int, int, int]:
        if bid is None or bid == "minecraft:air":
            return (14, 16, 22)
        if bid in color_map:
            return color_map[bid]
        if "decor" in bid:
            return (240, 190, 90)
        if "flora" in bid or "gem" in bid:
            return (90, 245, 190)
        return (110, 118, 130)

    scale = 6
    for spec in arena_specs:
        sid = spec["struct_id"]
        cv: VoxelCanvas = spec["canvas"]
        w_top = CANVAS_SX * scale
        h_top = CANVAS_SZ * scale
        w_sec = CANVAS_SX * scale
        h_sec = CANVAS_SY * scale
        pad = 24
        img = Image.new("RGB", (w_top + w_sec + pad * 3, max(h_top, h_sec * 2 + pad) + pad * 2 + 28), (12, 14, 20))
        dr = ImageDraw.Draw(img)
        dr.text((pad, 8), f"{sid} (73x38x73) | Left: Floor Plan (y=6..11) | Top-Right: Z=36 Cross-Section | Bot-Right: X=36 Cross-Section", fill=(230, 240, 255))

        # 1. Floor plan (highest non-air/non-fluid block in y=6..11, showing arena floor + walls + altar + chests)
        ox, oy = pad, 34
        for z in range(CANVAS_SZ):
            for x in range(CANVAS_SX):
                chosen = None
                for y in range(11, FLOOR_Y - 1, -1):
                    b = cv.get_id(x, y, z)
                    if b not in (None, "minecraft:air", "latexcraft:black_liquid_latex_block"):
                        chosen = b
                        break
                if chosen is None:
                    chosen = cv.get_id(x, FLOOR_Y + 1, z)
                col = color_for(chosen)
                dr.rectangle([ox + x * scale, oy + z * scale, ox + (x + 1) * scale - 1, oy + (z + 1) * scale - 1], fill=col)

        # 2. E-W Cross section at Z=CENTER_Z
        sx_o, sy_o = pad * 2 + w_top, 34
        for y in range(CANVAS_SY):
            py = sy_o + (CANVAS_SY - 1 - y) * scale
            for x in range(CANVAS_SX):
                b = cv.get_id(x, y, CENTER_Z)
                dr.rectangle([sx_o + x * scale, py, sx_o + (x + 1) * scale - 1, py + scale - 1], fill=color_for(b))

        # 3. N-S Cross section at X=CENTER_X
        sy_o2 = 34 + h_sec + pad
        for y in range(CANVAS_SY):
            py = sy_o2 + (CANVAS_SY - 1 - y) * scale
            for z in range(CANVAS_SZ):
                b = cv.get_id(CENTER_X, y, z)
                dr.rectangle([sx_o + z * scale, py, sx_o + (z + 1) * scale - 1, py + scale - 1], fill=color_for(b))

        out_path = out_dir / f"{sid}_preview.png"
        img.save(out_path)
        rendered.append(str(out_path))
    return rendered


# ---------------------------------------------------------------------------
# Main Entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    print("[lc2-str-boss-2] Building colossal Boss Mega-Arenas (73x38x73, 9 Jigsaw pieces each)...")

    abyssal_canvas = build_abyssal_maw_canvas()
    foundry_canvas = build_titan_foundry_canvas()

    abyssal_roles = {
        "core": "core",
        "north": "north_vault",
        "south": "south_gate",
        "west": "west_gallery",
        "east": "east_gallery",
        "nw": "nw_bastion",
        "ne": "ne_bastion",
        "sw": "sw_bastion",
        "se": "se_bastion",
    }
    foundry_roles = {
        "core": "core",
        "north": "north_vault",
        "south": "south_gate",
        "west": "west_forge",
        "east": "east_manifold",
        "nw": "nw_stack",
        "ne": "ne_stack",
        "sw": "sw_stack",
        "se": "se_stack",
    }

    abyssal_pieces = slice_arena_to_jigsaw_pieces(
        abyssal_canvas,
        struct_id="v3_boss_arena_abyssal_maw",
        file_prefix="v3_boss_arena_abyssal",
        role_names=abyssal_roles,
        tag_prefix="abyssal_maw",
        seam_final_state="latexcraft:v3_struct_sunken_phosphor_bricks",
    )
    foundry_pieces = slice_arena_to_jigsaw_pieces(
        foundry_canvas,
        struct_id="v3_boss_arena_titan_foundry",
        file_prefix="v3_boss_arena_foundry",
        role_names=foundry_roles,
        tag_prefix="titan_foundry",
        seam_final_state="latexcraft:v3_struct_riveted_ferro_plating",
    )

    arena_specs = [
        {
            "struct_id": "v3_boss_arena_abyssal_maw",
            "boss_id": "latexcraft:v3_abyssal_kraken_empress",
            "altar_id": "latexcraft:v3_kraken_summon_altar",
            "canvas": abyssal_canvas,
            "pieces": abyssal_pieces,
            "biomes": ABYSSAL_BIOMES,
            "unseal_xz": 42,
            "unseal_y": (-18, 34),
            "heightmap": "OCEAN_FLOOR_WG",
            "loot_tables": [
                "latexcraft:chests/v3_boss_arena_abyssal_maw/vault",
                "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery",
            ],
        },
        {
            "struct_id": "v3_boss_arena_titan_foundry",
            "boss_id": "latexcraft:v3_ferro_juggernaut",
            "altar_id": "latexcraft:v3_juggernaut_summon_altar",
            "canvas": foundry_canvas,
            "pieces": foundry_pieces,
            "biomes": FOUNDRY_BIOMES,
            "unseal_xz": 44,
            "unseal_y": (-14, 36),
            "heightmap": "WORLD_SURFACE_WG",
            "loot_tables": [
                "latexcraft:chests/v3_boss_arena_titan_foundry/vault",
                "latexcraft:chests/v3_boss_arena_titan_foundry/armory",
            ],
        },
    ]

    # 1. Write 18 .nbt files + 18 template_pool JSONs
    for spec in arena_specs:
        sid = spec["struct_id"]
        for _role, (stem, pool_name, nbt_file, _bounds) in spec["pieces"].items():
            nbt_out = DATA_ROOT / "structure" / f"{stem}.nbt"
            nbt_io.save_nbt(nbt_out, nbt_file, compress=True)
            pool_out = DATA_ROOT / "worldgen" / "template_pool" / sid / f"{pool_name}.json"
            write_json_lf(pool_out, build_template_pool_json(f"latexcraft:{stem}"))

    # 2. Write 2 worldgen/structure/*.json files
    for sid, sjson in build_structure_jsons().items():
        write_json_lf(DATA_ROOT / "worldgen" / "structure" / f"{sid}.json", sjson)

    # 3. Write worldgen/structure_set/v3_boss_arenas_2.json
    write_json_lf(DATA_ROOT / "worldgen" / "structure_set" / f"{STRUCTURE_SET_ID}.json", build_structure_set_json())

    # 4. Write exclusive has_structure biome tag JSONs
    write_json_lf(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / "v3_boss_arena_abyssal_maw.json",
        {"replace": False, "values": ABYSSAL_BIOMES},
    )
    write_json_lf(
        DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / "v3_boss_arena_titan_foundry.json",
        {"replace": False, "values": FOUNDRY_BIOMES},
    )

    # 5. Write 4 strict MC 26.4 chest loot tables
    loot_tables = build_loot_tables()
    for rel, lt in loot_tables.items():
        write_json_lf(DATA_ROOT / "loot_table" / f"{rel}.json", lt)

    # 6. Run exhaustive verification suite BEFORE writing fragment
    report = verify_all(arena_specs, loot_tables)

    # 7. Write tools/v3_fragments/lc2_str_boss_2.json
    fragment = {
        "schema_version": 1,
        "worker": "lc2-str-boss-2",
        "lang_en": {
            "structure.latexcraft.v3_boss_arena_abyssal_maw": "Abyssal Maw Sunken Colosseum",
            "structure.latexcraft.v3_boss_arena_titan_foundry": "Titan Ferro-Polymer Foundry Hall",
        },
        "lang_it": {
            "structure.latexcraft.v3_boss_arena_abyssal_maw": "Colosseo Sommerso delle Fauci Abissali",
            "structure.latexcraft.v3_boss_arena_titan_foundry": "Fonderia Colossale del Titano Ferro-Polimerico",
        },
        "tags": {
            "latexcraft:worldgen/structure/v3_boss_arenas": [
                "latexcraft:v3_boss_arena_abyssal_maw",
                "latexcraft:v3_boss_arena_titan_foundry",
            ],
            "latexcraft:worldgen/biome/has_structure/v3_boss_arena_abyssal_maw": ABYSSAL_BIOMES,
            "latexcraft:worldgen/biome/has_structure/v3_boss_arena_titan_foundry": FOUNDRY_BIOMES,
        },
        "structure_metadata": {
            "tier": "boss_mega_arena",
            "structure_set": f"latexcraft:{STRUCTURE_SET_ID}",
            "spacing": STRUCTURE_SET_SPACING,
            "separation": STRUCTURE_SET_SEPARATION,
            "salt": STRUCTURE_SET_SALT,
            "structures": [
                {
                    "id": "latexcraft:v3_boss_arena_abyssal_maw",
                    "boss": "latexcraft:v3_abyssal_kraken_empress",
                    "summon_altar": "latexcraft:v3_kraken_summon_altar",
                    "altar_assembled_coords": [CENTER_X, ALTAR_Y, CENTER_Z],
                    "altar_core_local_coords": [21, ALTAR_Y, 21],
                    "assembled_footprint": [CANVAS_SX, CANVAS_SY, CANVAS_SZ],
                    "piece_count": 9,
                    "pieces": [f"latexcraft:v3_boss_arena_abyssal_{v}" for v in abyssal_roles.values()],
                    "heightmap": "OCEAN_FLOOR_WG",
                    "foundation_depth": 7,
                    "fluid_logged": True,
                    "sealed_trim_blocks": report["arenas"]["v3_boss_arena_abyssal_maw"]["sealed_trim_count"],
                    "chest_count": 8,
                    "loot_tables": [
                        "latexcraft:chests/v3_boss_arena_abyssal_maw/vault",
                        "latexcraft:chests/v3_boss_arena_abyssal_maw/gallery",
                    ],
                },
                {
                    "id": "latexcraft:v3_boss_arena_titan_foundry",
                    "boss": "latexcraft:v3_ferro_juggernaut",
                    "summon_altar": "latexcraft:v3_juggernaut_summon_altar",
                    "altar_assembled_coords": [CENTER_X, ALTAR_Y, CENTER_Z],
                    "altar_core_local_coords": [21, ALTAR_Y, 21],
                    "assembled_footprint": [CANVAS_SX, CANVAS_SY, CANVAS_SZ],
                    "piece_count": 9,
                    "pieces": [f"latexcraft:v3_boss_arena_foundry_{v}" for v in foundry_roles.values()],
                    "heightmap": "WORLD_SURFACE_WG",
                    "foundation_depth": 7,
                    "fluid_logged": False,
                    "sealed_trim_blocks": report["arenas"]["v3_boss_arena_titan_foundry"]["sealed_trim_count"],
                    "chest_count": 8,
                    "loot_tables": [
                        "latexcraft:chests/v3_boss_arena_titan_foundry/vault",
                        "latexcraft:chests/v3_boss_arena_titan_foundry/armory",
                    ],
                },
            ],
        },
    }
    write_json_lf(SCRIPT_DIR / "v3_fragments" / "lc2_str_boss_2.json", fragment)

    # 8. Render visual QA preview sheets into build/qa_structures_v3/
    previews = render_qa_previews(arena_specs)

    print(json.dumps({"status": "PASS", "report": report, "previews": previews}, indent=2))


if __name__ == "__main__":
    main()
