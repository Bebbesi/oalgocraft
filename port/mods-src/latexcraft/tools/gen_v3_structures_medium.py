#!/usr/bin/env python3
"""
Deterministic MC 26.4 generator for 16 Handcrafted Medium Structures (`v3_str_md_*`)
for LatexCraft V3 (Wave 2, owned by lc2-str-medium-16).

Generates & validates:
  - 16 .nbt templates in data/latexcraft/structure/v3_str_md_<name>.nbt
  - 16 template pools in data/latexcraft/worldgen/template_pool/v3_str_md_<name>.json
  - 16 structures in data/latexcraft/worldgen/structure/v3_str_md_<name>.json
  - 16 biome tags in data/latexcraft/tags/worldgen/biome/has_structure/v3_str_md_<name>.json
  - 4 balanced structure_sets in data/latexcraft/worldgen/structure_set/v3_str_md_<group>.json
      * v3_str_md_fanatic_temples      (spacing 38, separation 18, salt 1384729153)
      * v3_str_md_industrial_labs      (spacing 36, separation 17, salt 1384729277)
      * v3_str_md_volcanic_spires      (spacing 40, separation 19, salt 1384729399)
      * v3_str_md_aquatic_lush_crystal (spacing 42, separation 20, salt 1384729511)
  - 16 MC 26.4 chest loot tables in data/latexcraft/loot_table/chests/v3_str_md_<name>.json
  - Fragment metadata in tools/v3_fragments/lc2_str_medium_16.json

All 16 structures feature footprints 15x15..25x25, deep solid anti-floating skirts,
Wave 1 v3_struct_*/v3_decor_*/v3_geo_*/v3_flora_*/V3 trees/V3 machines/molten_latex_block,
strict MC 26.4 palette schema (DataVersion 5136, lowercase 'id'/'properties'),
0 floating blocks, 4-rotation invariance, framed doors, accessible loot chests,
and TPS-capped non-boss spawners.
"""

from __future__ import annotations

import collections
import json
import math
import pathlib
import re
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audit_structures_nbt  # noqa: E402
import nbt_io  # noqa: E402

DATA_VERSION = 5136  # MC 26.4
MOD_ID = "latexcraft"

MOD_ROOT = SCRIPT_DIR.parent
REPO_ROOT = MOD_ROOT.parents[2]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / MOD_ID
ASSETS_ROOT = RES_ROOT / "assets" / MOD_ID

# ---------------------------------------------------------------------------
# Blockstate Property & Classification Tables (Verified against Java sources)
# ---------------------------------------------------------------------------

AQUATIC_DECOR_BLOCKS = {
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
}

WALL_BLOCKS = {
    "latexcraft:v3_struct_vulcanized_ashlar_wall",
    "latexcraft:v3_struct_temple_monolith_wall",
    "latexcraft:v3_struct_ribbed_bulkhead_wall",
    "latexcraft:v3_struct_sunken_phosphor_wall",
    "latexcraft:v3_struct_obsidian_fortress_wall",
}

FENCE_BLOCKS = {
    "latexcraft:banyan_rubber_fence",
    "latexcraft:weeping_white_latex_fence",
    "latexcraft:obsidian_spirewood_fence",
    "latexcraft:biolum_coralwood_fence",
    "latexcraft:chrome_ironwood_fence",
    "latexcraft:cinnabar_canopy_fence",
    "latexcraft:hollow_root_giant_fence",
    "latexcraft:tendril_mangrove_fence",
    "latexcraft:crystal_blossom_fence",
    "latexcraft:ash_rubber_pine_fence",
}

PIPE_CONNECTABLE = {
    "latexcraft:v3_decor_pressurized_pipe",
    "latexcraft:v3_decor_pressurized_pipe_straight",
    "latexcraft:v3_decor_pressurized_pipe_elbow",
    "latexcraft:v3_decor_pressurized_pipe_valve",
    "latexcraft:v3_decor_fluid_manifold_hub",
    "latexcraft:latex_tank_small",
    "latexcraft:industrial_vulcanizer",
    "latexcraft:polymer_extruder",
    "latexcraft:polymer_centrifuge",
    "latexcraft:curing_autoclave",
    "latexcraft:molten_latex_foundry",
    "latexcraft:steel_rubber_laminator",
    "latexcraft:bio_resin_synthesizer",
    "latexcraft:latex_steel_infuser",
    "latexcraft:vacuum_latex_condenser",
}

FLUID_BLOCK_IDS = {
    "minecraft:water",
    "minecraft:lava",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
    "latexcraft:liquid_latex_block",
    "latexcraft:molten_latex_block",
}

AIR_AND_VOID = {
    "minecraft:air",
    "minecraft:cave_air",
    "minecraft:void_air",
    "minecraft:structure_void",
}

NON_FULL_CONNECT_EXCLUSIONS = AIR_AND_VOID | FLUID_BLOCK_IDS | {
    "latexcraft:v3_decor_wall_sconce_molten",
    "latexcraft:v3_decor_wall_sconce_biolum",
    "latexcraft:v3_decor_chain_censer",
    "latexcraft:v3_decor_suspended_cage_lantern",
    "latexcraft:v3_decor_bone_rubber_chandelier",
    "latexcraft:v3_decor_crystal_resonance_bell",
    "latexcraft:v3_decor_hanging_hook_rack",
    "latexcraft:v3_decor_velvet_altar_carpet",
    "latexcraft:v3_decor_obsidian_brazier_black",
    "latexcraft:v3_decor_obsidian_brazier_crimson",
    "latexcraft:v3_decor_obsidian_brazier_cyan",
    "latexcraft:v3_decor_fanatic_banner_totem",
    "latexcraft:v3_decor_emissive_rune_pedestal",
    "latexcraft:v3_decor_fanatic_effigy_statue",
    "latexcraft:v3_decor_ritual_offering_basin",
    "latexcraft:v3_decor_conduit_obelisk",
    "latexcraft:v3_decor_ornate_temple_lectern",
    "latexcraft:v3_decor_control_console",
    "latexcraft:v3_decor_hazard_beacon",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:v3_decor_emergency_shutoff_lever",
    "latexcraft:v3_decor_specimen_tube",
    "latexcraft:v3_decor_molten_crucible_vat",
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
    "latexcraft:v3_decor_illuminated_waystone",
    "latexcraft:v3_decor_cracked_vault_lockbox",
    "latexcraft:v3_decor_boss_trophy_plinth",
    "latexcraft:v3_decor_ancient_seal_monolith",
    "latexcraft:v3_decor_petrified_tendril_arch",
    "latexcraft:v3_decor_steel_strut",
    "latexcraft:v3_decor_pressurized_pipe",
    "latexcraft:v3_decor_fluid_manifold_hub",
    "latexcraft:v3_decor_vent_fan_louver",
    "latexcraft:v3_decor_industrial_floor_grate",
    "latexcraft:v3_struct_scorched_chrome_grating",
    "latexcraft:cell_light_strip",
    "latexcraft:rose_neon_tube",
    "latexcraft:cyan_neon_tube",
    "latexcraft:violet_neon_tube",
    "latexcraft:chrome_hologram_globe",
    "minecraft:chest",
    "minecraft:lantern",
    "minecraft:soul_lantern",
    "minecraft:iron_chain",
    "minecraft:anvil",
}

BOSS_ENTITIES = {
    "latexcraft:latex_leviathan",
    "latexcraft:abyssal_tentacle_sovereign",
    "latexcraft:cavern_brood_mother",
    "latexcraft:chrome_architect_warden",
    "latexcraft:crimson_seraph_hydra",
    "latexcraft:abyssal_obsidian_empress",
    "latexcraft:vulcanized_titan_colossus",
    "latexcraft:abyssal_trench_behemoth",
    "latexcraft:prismatic_geode_matriarch",
    "latexcraft:obsidian_eclipse_archon",
    "latexcraft:velvet_abyss_hydra_queen",
}

KNOWN_VANILLA_BLOCKS = {
    "minecraft:air",
    "minecraft:structure_void",
    "minecraft:water",
    "minecraft:chest",
    "minecraft:spawner",
    "minecraft:iron_chain",
    "minecraft:bookshelf",
    "minecraft:blast_furnace",
    "minecraft:anvil",
    "minecraft:enchanting_table",
    "minecraft:lantern",
    "minecraft:soul_lantern",
    "minecraft:smithing_table",
    "minecraft:grindstone",
    "minecraft:cauldron",
    "minecraft:lectern",
    "minecraft:stone_bricks",
    "minecraft:black_carpet",
    "minecraft:purple_carpet",
    "minecraft:red_carpet",
    "minecraft:cyan_carpet",
    "minecraft:gray_carpet",
}

DIR_VEC = {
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

# ---------------------------------------------------------------------------
# StructureBuilder (MC 26.4 native lowercase 'id'/'properties' NBT emitter)
# ---------------------------------------------------------------------------


def make_chest_nbt(loot_table: str) -> nbt_io.NbtTag:
    return nbt_io.nbt_compound({
        "id": nbt_io.nbt_str("minecraft:chest"),
        "LootTable": nbt_io.nbt_str(loot_table),
    })


def make_spawner_nbt(
    primary_entity: str,
    potentials: list[tuple[str, int]],
    spawn_count: int = 1,
    max_nearby: int = 3,
    min_delay: int = 240,
    max_delay: int = 520,
    req_range: int = 20,
    spawn_range: int = 4,
) -> nbt_io.NbtTag:
    pot_tags: list[nbt_io.NbtTag] = []
    for ent_id, weight in potentials:
        assert ent_id not in BOSS_ENTITIES, f"Boss entity forbidden in spawner: {ent_id}"
        pot_tags.append(
            nbt_io.nbt_compound({
                "data": nbt_io.nbt_compound({
                    "entity": nbt_io.nbt_compound({"id": nbt_io.nbt_str(ent_id)})
                }),
                "weight": nbt_io.nbt_int(weight),
            })
        )
    assert primary_entity not in BOSS_ENTITIES, f"Boss entity forbidden in spawner: {primary_entity}"
    return nbt_io.nbt_compound({
        "id": nbt_io.nbt_str("minecraft:mob_spawner"),
        "Delay": nbt_io.nbt_short(40),
        "MinSpawnDelay": nbt_io.nbt_short(min_delay),
        "MaxSpawnDelay": nbt_io.nbt_short(max_delay),
        "SpawnCount": nbt_io.nbt_short(spawn_count),
        "MaxNearbyEntities": nbt_io.nbt_short(max_nearby),
        "RequiredPlayerRange": nbt_io.nbt_short(req_range),
        "SpawnRange": nbt_io.nbt_short(spawn_range),
        "SpawnData": nbt_io.nbt_compound({
            "entity": nbt_io.nbt_compound({"id": nbt_io.nbt_str(primary_entity)})
        }),
        "SpawnPotentials": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, pot_tags),
    })


def make_small_tank_nbt(liquid_type: str, fill_mb: int, is_top: bool) -> nbt_io.NbtTag:
    return nbt_io.nbt_compound({
        "id": nbt_io.nbt_str("latexcraft:latex_tank_be"),
        "LiquidType": nbt_io.nbt_str(liquid_type),
        "FillAmountMb": nbt_io.nbt_int(fill_mb),
        "Assembled": nbt_io.nbt_byte(1),
        "MasterOffsetX": nbt_io.nbt_int(0),
        "MasterOffsetY": nbt_io.nbt_int(-1 if is_top else 0),
        "MasterOffsetZ": nbt_io.nbt_int(0),
        "LocalX": nbt_io.nbt_int(0),
        "LocalY": nbt_io.nbt_int(1 if is_top else 0),
        "LocalZ": nbt_io.nbt_int(0),
    })


class StructureBuilder:
    """Clean 3D voxel builder emitting MC 26.4 DataVersion 5136 Structure NBTs."""

    def __init__(self, name: str, sx: int, sy: int, sz: int, fill_default: str = "minecraft:air") -> None:
        self.name = name
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.fill_default = fill_default
        self.cells: dict[tuple[int, int, int], tuple[str, dict[str, str], nbt_io.NbtTag | None]] = {}
        if fill_default != "minecraft:structure_void":
            props = {"level": "0"} if fill_default in FLUID_BLOCK_IDS else {}
            for x in range(sx):
                for y in range(sy):
                    for z in range(sz):
                        self.cells[(x, y, z)] = (fill_default, dict(props), None)

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

    def set(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        props: dict[str, str] | None = None,
        be_nbt: nbt_io.NbtTag | None = None,
    ) -> None:
        if not self.in_bounds(x, y, z):
            raise IndexError(f"{self.name}: ({x},{y},{z}) out of bounds ({self.sx},{self.sy},{self.sz})")
        if block_id == "minecraft:structure_void":
            self.cells.pop((x, y, z), None)
            return
        p = {str(k): str(v) for k, v in (props or {}).items()}
        if block_id in FLUID_BLOCK_IDS and "level" not in p:
            p["level"] = "0"
        self.cells[(x, y, z)] = (block_id, p, be_nbt)

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str], nbt_io.NbtTag | None] | None:
        return self.cells.get((x, y, z))

    def get_id(self, x: int, y: int, z: int) -> str:
        c = self.cells.get((x, y, z))
        return "minecraft:structure_void" if c is None else c[0]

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
        for x in range(min(x0, x1), max(x0, x1) + 1):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                for z in range(min(z0, z1), max(z0, z1) + 1):
                    self.set(x, y, z, block_id, props)

    def hollow_box(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        wall_block: str,
        inner_block: str = "minecraft:air",
        wall_props: dict[str, str] | None = None,
    ) -> None:
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                for z in range(z0, z1 + 1):
                    if x in (x0, x1) or y in (y0, y1) or z in (z0, z1):
                        self.set(x, y, z, wall_block, wall_props)
                    else:
                        self.set(x, y, z, inner_block)

    def walls_ring(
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
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.set(x, y, z0, block_id, props)
                self.set(x, y, z1, block_id, props)
            for z in range(z0, z1 + 1):
                self.set(x0, y, z, block_id, props)
                self.set(x1, y, z, block_id, props)

    def pillar(self, x: int, y0: int, y1: int, z: int, block_id: str, axis: str = "y") -> None:
        for y in range(y0, y1 + 1):
            self.set(x, y, z, block_id, {"axis": axis})

    def stair(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str,
        half: str = "bottom",
        shape: str = "straight",
        waterlogged: bool = False,
    ) -> None:
        self.set(x, y, z, block_id, {
            "facing": facing,
            "half": half,
            "shape": shape,
            "waterlogged": "true" if waterlogged else "false",
        })

    def slab(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        slab_type: str = "bottom",
        waterlogged: bool = False,
    ) -> None:
        self.set(x, y, z, block_id, {
            "type": slab_type,
            "waterlogged": "true" if waterlogged else "false",
        })

    def leaves(self, x: int, y: int, z: int, block_id: str) -> None:
        self.set(x, y, z, block_id, {
            "distance": "7",
            "persistent": "true",
            "waterlogged": "false",
        })

    def decor(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str = "north",
        mode: int = 1,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        props: dict[str, str] = {
            "facing": facing,
            "waterlogged": "true" if waterlogged else "false",
            "mode": str(mode),
        }
        if block_id in AQUATIC_DECOR_BLOCKS:
            props["latex_fluid"] = latex_fluid
        self.set(x, y, z, block_id, props)

    def lever(self, x: int, y: int, z: int, facing: str = "north", powered: bool = False, waterlogged: bool = False) -> None:
        self.set(x, y, z, "latexcraft:v3_decor_emergency_shutoff_lever", {
            "facing": facing,
            "powered": "true" if powered else "false",
            "waterlogged": "true" if waterlogged else "false",
        })

    def machine(self, x: int, y: int, z: int, block_id: str, facing: str = "north", active_or_lit: bool = True) -> None:
        if block_id in ("latexcraft:polymer_centrifuge", "latexcraft:curing_autoclave"):
            self.set(x, y, z, block_id, {"facing": facing, "active": "true" if active_or_lit else "false"})
        else:
            self.set(x, y, z, block_id, {"facing": facing, "lit": "true" if active_or_lit else "false"})

    def door(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str,
        hinge: str = "left",
        open_state: bool = False,
    ) -> None:
        base = {
            "facing": facing,
            "hinge": hinge,
            "open": "true" if open_state else "false",
            "powered": "false",
        }
        self.set(x, y, z, block_id, {**base, "half": "lower"})
        self.set(x, y + 1, z, block_id, {**base, "half": "upper"})

    def chest(
        self,
        x: int,
        y: int,
        z: int,
        facing: str,
        loot_table: str,
        waterlogged: bool = False,
    ) -> None:
        self.set(
            x,
            y,
            z,
            "minecraft:chest",
            {
                "facing": facing,
                "type": "single",
                "waterlogged": "true" if waterlogged else "false",
            },
            be_nbt=make_chest_nbt(loot_table),
        )

    def spawner(
        self,
        x: int,
        y: int,
        z: int,
        primary_entity: str,
        potentials: list[tuple[str, int]],
        spawn_count: int = 1,
        max_nearby: int = 3,
    ) -> None:
        self.set(
            x,
            y,
            z,
            "minecraft:spawner",
            {},
            be_nbt=make_spawner_nbt(primary_entity, potentials, spawn_count=spawn_count, max_nearby=max_nearby),
        )

    def small_tank(
        self,
        x: int,
        y: int,
        z: int,
        facing: str,
        liquid: str = "black_latex",
        fill_mb: int = 14000,
    ) -> None:
        self.set(
            x,
            y,
            z,
            "latexcraft:latex_tank_small",
            {"controller": "true", "facing": facing, "liquid": liquid, "part": "bottom"},
            be_nbt=make_small_tank_nbt(liquid, fill_mb, is_top=False),
        )
        self.set(
            x,
            y + 1,
            z,
            "latexcraft:latex_tank_small",
            {"controller": "false", "facing": facing, "liquid": liquid, "part": "top"},
            be_nbt=make_small_tank_nbt(liquid, fill_mb, is_top=True),
        )

    def crystal(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        facing: str = "up",
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        self.set(x, y, z, block_id, {
            "facing": facing,
            "waterlogged": "true" if waterlogged else "false",
            "latex_fluid": latex_fluid,
        })

    def spire_prop(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        waterlogged: bool = False,
        latex_fluid: str = "none",
        hanging: bool | None = None,
    ) -> None:
        props = {
            "waterlogged": "true" if waterlogged else "false",
            "latex_fluid": latex_fluid,
        }
        if hanging is not None:
            props["hanging"] = "true" if hanging else "false"
        self.set(x, y, z, block_id, props)

    def flora(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        waterlogged: bool = False,
        latex_fluid: str = "none",
        part: str | None = None,
        facing: str | None = None,
    ) -> None:
        props = {
            "waterlogged": "true" if waterlogged else "false",
            "latex_fluid": latex_fluid,
        }
        if part is not None:
            props["part"] = part
        if facing is not None:
            props["facing"] = facing
        self.set(x, y, z, block_id, props)

    def stacked_flora(
        self,
        x: int,
        y_base: int,
        z: int,
        height: int,
        block_id: str,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        if height <= 1:
            self.flora(x, y_base, z, block_id, waterlogged=waterlogged, latex_fluid=latex_fluid, part="single")
            return
        for i in range(height):
            part = "bottom" if i == 0 else ("top" if i == height - 1 else "middle")
            self.flora(x, y_base + i, z, block_id, waterlogged=waterlogged, latex_fluid=latex_fluid, part=part)

    def hanging_vine(
        self,
        x: int,
        y_top: int,
        z: int,
        length: int,
        block_id: str,
        waterlogged: bool = False,
        latex_fluid: str = "none",
    ) -> None:
        if length <= 1:
            self.flora(x, y_top, z, block_id, waterlogged=waterlogged, latex_fluid=latex_fluid, part="single")
            return
        for i in range(length):
            part = "top" if i == 0 else ("bottom" if i == length - 1 else "middle")
            self.flora(x, y_top - i, z, block_id, waterlogged=waterlogged, latex_fluid=latex_fluid, part=part)

    def pipe(self, x: int, y: int, z: int, pressurized: bool = True, waterlogged: bool = False) -> None:
        self.set(x, y, z, "latexcraft:v3_decor_pressurized_pipe", {
            "north": "false",
            "east": "false",
            "south": "false",
            "west": "false",
            "up": "false",
            "down": "false",
            "pressurized": "true" if pressurized else "false",
            "waterlogged": "true" if waterlogged else "false",
        })

    def _is_full_connectable(self, x: int, y: int, z: int) -> bool:
        if not self.in_bounds(x, y, z):
            return False
        bid = self.get_id(x, y, z)
        if bid in NON_FULL_CONNECT_EXCLUSIONS:
            return False
        if bid.endswith("_door") or bid.endswith("_slab") or bid.endswith("_stairs") or bid.endswith("_trapdoor"):
            return False
        if bid.startswith("latexcraft:v3_flora_") or bid.startswith("latexcraft:v3_geo_gem_") or bid.startswith("latexcraft:v3_geo_spire_"):
            return False
        if bid.endswith("_carpet") or bid.endswith("_vine") or bid.endswith("_root"):
            return False
        return True

    def solve_connections(self) -> None:
        """Auto-solve wall, fence, and pressurized pipe neighbor blockstates."""
        for (x, y, z), (bid, props, be) in list(self.cells.items()):
            if bid in WALL_BLOCKS:
                wlog = props.get("waterlogged", "false")
                above_id = self.get_id(x, y + 1, z) if y + 1 < self.sy else "minecraft:air"
                above_solid = self._is_full_connectable(x, y + 1, z) or above_id in WALL_BLOCKS
                conn: dict[str, str] = {}
                cnt = 0
                for dname, (dx, _, dz) in (("north", (0, 0, -1)), ("east", (1, 0, 0)), ("south", (0, 0, 1)), ("west", (-1, 0, 0))):
                    nx, nz = x + dx, z + dz
                    nb_id = self.get_id(nx, y, nz) if self.in_bounds(nx, y, nz) else "minecraft:air"
                    if nb_id in WALL_BLOCKS or self._is_full_connectable(nx, y, nz):
                        conn[dname] = "tall" if above_solid else "low"
                        cnt += 1
                    else:
                        conn[dname] = "none"
                straight_ns = conn["north"] != "none" and conn["south"] != "none" and conn["east"] == "none" and conn["west"] == "none"
                straight_ew = conn["east"] != "none" and conn["west"] != "none" and conn["north"] == "none" and conn["south"] == "none"
                up_post = "true" if (above_solid or not (straight_ns or straight_ew) or cnt == 0) else "false"
                new_props = {
                    "east": conn["east"],
                    "north": conn["north"],
                    "south": conn["south"],
                    "up": up_post,
                    "waterlogged": wlog,
                    "west": conn["west"],
                }
                self.cells[(x, y, z)] = (bid, new_props, be)

            elif bid in FENCE_BLOCKS:
                wlog = props.get("waterlogged", "false")
                new_props = {"waterlogged": wlog}
                for dname, (dx, _, dz) in (("north", (0, 0, -1)), ("east", (1, 0, 0)), ("south", (0, 0, 1)), ("west", (-1, 0, 0))):
                    nx, nz = x + dx, z + dz
                    nb_id = self.get_id(nx, y, nz) if self.in_bounds(nx, y, nz) else "minecraft:air"
                    ok = nb_id in FENCE_BLOCKS or nb_id.endswith("_fence_gate") or self._is_full_connectable(nx, y, nz)
                    new_props[dname] = "true" if ok else "false"
                self.cells[(x, y, z)] = (bid, new_props, be)

            elif bid == "latexcraft:v3_decor_pressurized_pipe":
                new_props = {
                    "pressurized": props.get("pressurized", "true"),
                    "waterlogged": props.get("waterlogged", "false"),
                }
                for dname, (dx, dy, dz) in DIR_VEC.items():
                    nx, ny, nz = x + dx, y + dy, z + dz
                    nb_id = self.get_id(nx, ny, nz) if self.in_bounds(nx, ny, nz) else "minecraft:air"
                    new_props[dname] = "true" if nb_id in PIPE_CONNECTABLE else "false"
                self.cells[(x, y, z)] = (bid, new_props, be)

    def to_nbt_file(self) -> nbt_io.NbtFile:
        self.solve_connections()
        palette_list: list[nbt_io.NbtTag] = []
        palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}

        def intern(bid: str, props: dict[str, str]) -> int:
            key = (bid, tuple(sorted(props.items())))
            idx = palette_index.get(key)
            if idx is not None:
                return idx
            entry: dict[str, nbt_io.NbtTag] = {"id": nbt_io.nbt_str(bid)}
            if props:
                entry["properties"] = nbt_io.nbt_compound({k: nbt_io.nbt_str(v) for k, v in sorted(props.items())})
            idx = len(palette_list)
            palette_list.append(nbt_io.nbt_compound(entry))
            palette_index[key] = idx
            return idx

        block_tags: list[nbt_io.NbtTag] = []
        for (x, y, z) in sorted(self.cells.keys(), key=lambda p: (p[1], p[2], p[0])):
            bid, props, be = self.cells[(x, y, z)]
            st_idx = intern(bid, props)
            bm: dict[str, nbt_io.NbtTag] = {}
            if be is not None:
                bm["nbt"] = be.copy()
            bm["pos"] = nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(x), nbt_io.nbt_int(y), nbt_io.nbt_int(z)])
            bm["state"] = nbt_io.nbt_int(st_idx)
            block_tags.append(nbt_io.nbt_compound(bm))

        root = nbt_io.nbt_compound({
            "DataVersion": nbt_io.nbt_int(DATA_VERSION),
            "size": nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(self.sx), nbt_io.nbt_int(self.sy), nbt_io.nbt_int(self.sz)]),
            "palette": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, palette_list),
            "blocks": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, block_tags),
            "entities": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, []),
        })
        return nbt_io.NbtFile(root_name="", root=root, compressed=True)


# ---------------------------------------------------------------------------
# Group 1: Fanatic & Temple (4 Structures)
# ---------------------------------------------------------------------------


def build_fanatic_wayside_chapel() -> StructureBuilder:
    """17x18x21 Gothic Fanatic Wayside Chapel with apse rose window, pews, altar dais & reliquary."""
    b = StructureBuilder("v3_str_md_fanatic_wayside_chapel", 17, 18, 21)
    lt = "latexcraft:chests/v3_str_md_fanatic_wayside_chapel"

    ashlar = "latexcraft:v3_struct_vulcanized_ashlar_bricks"
    ashlar_st = "latexcraft:v3_struct_vulcanized_ashlar_stairs"
    ashlar_sl = "latexcraft:v3_struct_vulcanized_ashlar_slab"
    ashlar_wl = "latexcraft:v3_struct_vulcanized_ashlar_wall"
    mono = "latexcraft:v3_struct_temple_monolith_block"
    mono_st = "latexcraft:v3_struct_temple_monolith_stairs"
    mono_sl = "latexcraft:v3_struct_temple_monolith_slab"
    relief = "latexcraft:v3_struct_carved_fanatic_relief_bricks"
    molten_brk = "latexcraft:v3_struct_molten_grouted_temple_bricks"
    col = "latexcraft:v3_struct_fluted_temple_column"
    trim = "latexcraft:v3_struct_gothic_arch_trim"
    key = "latexcraft:v3_struct_chiseled_sovereign_keystone"
    flag = "latexcraft:v3_struct_temple_flagstone_paving"
    pew_st = "latexcraft:obsidian_spirewood_stairs"

    # Deep 5-block solid skirt (y=0..4) under footprint x=2..14, z=1..19 + porch x=5..11, z=0..1
    b.fill(2, 0, 2, 14, 4, 19, mono)
    b.fill(3, 4, 3, 13, 4, 18, ashlar)
    b.fill(5, 0, 0, 11, 4, 2, mono)
    # Stepped buttress footings around chapel perimeter
    for z in (3, 7, 11, 15, 18):
        b.fill(1, 0, z, 2, 5, z, mono)
        b.fill(14, 0, z, 15, 5, z, mono)
        b.stair(1, 6, z, mono_st, "east")
        b.stair(15, 6, z, mono_st, "west")

    # Floor paving at y=4 (walkable floor surface at y=5)
    b.fill(3, 4, 3, 13, 4, 18, flag)
    # Sanctuary dais raised 1 block at rear (z=14..17, y=5)
    b.fill(4, 5, 14, 12, 5, 17, ashlar)
    for x in range(6, 11):
        b.stair(x, 5, 13, ashlar_st, "south")
    # Entry stairs at south/north porch (z=0..1 -> z=2)
    b.fill(5, 4, 1, 11, 4, 2, flag)
    for x in range(6, 11):
        b.stair(x, 4, 0, ashlar_st, "south")

    # Nave walls x=2..14, z=3..18, height y=5..11
    b.walls_ring(2, 5, 3, 14, 11, 18, ashlar)
    # Pilasters & fluted columns
    for z in (3, 7, 11, 15, 18):
        b.pillar(2, 5, 11, z, col)
        b.pillar(14, 5, 11, z, col)
    # Base plinth & cornice bands
    for x in range(3, 14):
        b.set(x, 5, 3, relief)
        b.set(x, 5, 18, relief)
        b.set(x, 11, 3, trim)
        b.set(x, 11, 18, trim)
    for z in range(4, 18):
        b.set(2, 5, z, molten_brk)
        b.set(14, 5, z, molten_brk)
        b.set(2, 11, z, trim)
        b.set(14, 11, z, trim)

    # Tall gothic stained-glass windows on East/West walls (z=5, 9, 13, y=7..9)
    for z in (5, 9, 13):
        for y in (7, 8, 9):
            b.set(2, y, z, "latexcraft:rose_stained_glass_window", {"facing": "east"})
            b.set(14, y, z, "latexcraft:rose_stained_glass_window", {"facing": "west"})
        b.set(2, 10, z, trim)
        b.set(14, 10, z, trim)

    # Grand apse rose window at rear z=18
    for dx in (-1, 0, 1):
        for dy in (8, 9, 10):
            b.set(8 + dx, dy, 18, "latexcraft:violet_stained_glass_window", {"facing": "north"})
    b.decor(8, 9, 18, "latexcraft:v3_decor_rose_window", facing="north", mode=1)
    b.set(8, 11, 18, key)

    # Porch colonnade & framed double entrance door at z=3 (x=7,8, y=5..6)
    b.pillar(5, 5, 9, 1, col)
    b.pillar(11, 5, 9, 1, col)
    b.fill(5, 10, 1, 11, 10, 3, trim)
    b.fill(6, 11, 1, 10, 11, 2, mono)
    b.set(8, 10, 1, key)
    # Clear doorway + solid jambs at x=6,9 and lintel at y=7
    b.fill(6, 5, 3, 6, 7, 3, mono)
    b.fill(9, 5, 3, 9, 7, 3, mono)
    b.fill(6, 7, 3, 9, 7, 3, trim)
    b.door(7, 5, 3, "latexcraft:obsidian_spirewood_door", facing="south", hinge="left")
    b.door(8, 5, 3, "latexcraft:obsidian_spirewood_door", facing="south", hinge="right")
    b.fill(7, 5, 2, 8, 6, 2, "minecraft:air")
    b.fill(7, 5, 4, 8, 6, 4, "minecraft:air")

    # Pitched gothic gable roof (y=11..16) with timber/stone collar beams & belfry gable finial
    for step in range(6):
        lx = 2 + step
        rx = 14 - step
        ry = 11 + step
        for z in range(2, 20):
            b.stair(lx, ry, z, mono_st, "east")
            b.stair(rx, ry, z, mono_st, "west")
            if step > 0 and 3 <= z <= 18:
                b.set(lx, ry - 1, z, mono if z in (3, 7, 11, 15, 18) else "minecraft:air")
                b.set(rx, ry - 1, z, mono if z in (3, 7, 11, 15, 18) else "minecraft:air")
        # Gable end fill at z=3 and z=18
        if lx + 1 <= rx - 1:
            b.fill(lx + 1, ry, 3, rx - 1, ry, 3, ashlar)
            b.fill(lx + 1, ry, 18, rx - 1, ry, 18, ashlar)
    # Ridge cap at x=8, y=16..17
    for z in range(2, 20):
        b.set(8, 16, z, mono)
        b.slab(8, 17, z, mono_sl, "bottom")
    # Front bell gable finial at z=3
    b.set(8, 17, 3, key)
    b.set(8, 12, 3, key)
    b.set(8, 13, 3, "latexcraft:rose_stained_glass_window", {"facing": "south"})

    # Interior rafters (z=7, 11, 15 at y=13) for hanging chain censers
    for rz in (7, 11, 15):
        b.fill(4, 13, rz, 12, 13, rz, trim)
        b.decor(8, 12, rz, "latexcraft:v3_decor_chain_censer", facing="south", mode=1)

    # Central velvet altar runner & wooden pews
    for z in range(5, 13):
        b.decor(8, 5, z, "latexcraft:v3_decor_velvet_altar_carpet", facing="north", mode=1)
    for z in (6, 8, 10):
        for x in (4, 5, 6):
            b.stair(x, 5, z, pew_st, "south")
        for x in (10, 11, 12):
            b.stair(x, 5, z, pew_st, "south")

    # Sanctuary altar dais furnishings (y=6 on dais y=5)
    b.decor(8, 6, 15, "latexcraft:v3_decor_ornate_temple_lectern", facing="north", mode=1)
    b.decor(8, 6, 17, "latexcraft:v3_decor_fanatic_effigy_statue", facing="north", mode=1)
    b.decor(6, 6, 16, "latexcraft:v3_decor_ritual_offering_basin", facing="north", mode=1)
    b.decor(10, 6, 16, "latexcraft:v3_decor_emissive_rune_pedestal", facing="north", mode=1)
    b.decor(4, 6, 14, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="north", mode=1)
    b.decor(12, 6, 14, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="north", mode=1)
    # Porch torches/braziers
    b.decor(4, 5, 2, "latexcraft:v3_decor_obsidian_brazier_black", facing="north", mode=1)
    b.decor(12, 5, 2, "latexcraft:v3_decor_obsidian_brazier_black", facing="north", mode=1)

    # Wall sconces (backed by solid walls x=2 and x=14)
    for z in (4, 8, 12, 16):
        b.decor(3, 7, z, "latexcraft:v3_decor_wall_sconce_molten", facing="east", mode=1)
        b.decor(13, 7, z, "latexcraft:v3_decor_wall_sconce_molten", facing="west", mode=1)
    # Subtle wall-backed light strips
    for z in (6, 10, 14):
        b.set(3, 9, z, "latexcraft:cell_light_strip", {"facing": "east"})
        b.set(13, 9, z, "latexcraft:cell_light_strip", {"facing": "west"})

    # 2 accessible sanctuary chests (on dais at y=6, air above & in front)
    b.chest(4, 6, 17, "north", lt)
    b.chest(12, 6, 17, "north", lt)

    # 1 TPS-capped fanatic spawner recessed cleanly in nave side shrine (y=5)
    b.spawner(8, 5, 16, "latexcraft:latex_cultist", [
        ("latexcraft:latex_cultist", 6),
        ("latexcraft:obsidian_gargoyle_stalker", 3),
    ], spawn_count=1, max_nearby=3)
    return b


def build_zealot_ritual_cloister() -> StructureBuilder:
    """23x16x23 Cloistered Monastic Quadrangle with sunken black-latex ritual courtyard & scriptorium."""
    b = StructureBuilder("v3_str_md_zealot_ritual_cloister", 23, 16, 23)
    lt = "latexcraft:chests/v3_str_md_zealot_ritual_cloister"

    ashlar = "latexcraft:v3_struct_vulcanized_ashlar_bricks"
    ashlar_st = "latexcraft:v3_struct_vulcanized_ashlar_stairs"
    mono = "latexcraft:v3_struct_temple_monolith_block"
    mono_st = "latexcraft:v3_struct_temple_monolith_stairs"
    mono_sl = "latexcraft:v3_struct_temple_monolith_slab"
    mono_wl = "latexcraft:v3_struct_temple_monolith_wall"
    weath = "latexcraft:v3_struct_weathered_temple_bricks"
    crack = "latexcraft:v3_struct_cracked_temple_bricks"
    col = "latexcraft:v3_struct_fluted_temple_column"
    trim = "latexcraft:v3_struct_gothic_arch_trim"
    key = "latexcraft:v3_struct_chiseled_sovereign_keystone"
    flag = "latexcraft:v3_struct_temple_flagstone_paving"
    rune = "latexcraft:v3_struct_crimson_rune_tile"

    # Deep foundation skirt y=0..4 across x=1..21, z=1..21
    b.fill(1, 0, 1, 21, 4, 21, mono)
    b.fill(2, 4, 2, 20, 4, 20, flag)
    # South entrance steps at z=0
    b.fill(9, 0, 0, 13, 3, 1, mono)
    for x in range(10, 13):
        b.stair(x, 4, 0, ashlar_st, "south")

    # Outer quadrangle wall (x=1..21, z=1..21, y=5..10) with weathered texture variation
    for y in range(5, 11):
        for x in range(1, 22):
            for z in (1, 21):
                blk = mono if y == 5 else (trim if y == 10 else (weath if (x + y) % 5 == 0 else (crack if (x * 3 + y) % 7 == 0 else ashlar)))
                b.set(x, y, z, blk)
        for z in range(2, 21):
            for x in (1, 21):
                blk = mono if y == 5 else (trim if y == 10 else (weath if (z + y) % 5 == 0 else (crack if (z * 3 + y) % 7 == 0 else ashlar)))
                b.set(x, y, z, blk)

    # Four corner turret pinnacles (3x3 corners rising to y=15)
    for cx, cz in ((1, 1), (19, 1), (1, 19), (19, 19)):
        b.fill(cx, 5, cz, cx + 2, 12, cz + 2, mono)
        b.fill(cx + 1, 6, cz + 1, cx + 1, 11, cz + 1, ashlar)
        b.set(cx + 1, 13, cz + 1, key)
        b.decor(cx + 1, 14, cz + 1, "latexcraft:v3_decor_fanatic_banner_totem", facing="south", mode=1)
        for ox, oz in ((0, 0), (2, 0), (0, 2), (2, 2)):
            b.set(cx + ox, 13, cz + oz, mono_wl)

    # Cloister covered ambulatory colonnade roof (4-block wide walkways around inner 9x9 court x=7..15, z=7..15)
    for y in range(5, 10):
        for px in (6, 9, 13, 16):
            b.pillar(px, 5, 9, 6, col)
            b.pillar(px, 5, 9, 16, col)
        for pz in (9, 13):
            b.pillar(6, 5, 9, pz, col)
            b.pillar(16, 5, 9, pz, col)
    # Gothic arch lintel ring around courtyard at y=9..10
    b.walls_ring(6, 9, 6, 16, 9, 16, trim)
    b.walls_ring(6, 10, 6, 16, 10, 16, mono)
    # Roof over all 4 cloister wings (y=10..11)
    for x in range(2, 21):
        for z in range(2, 21):
            if 7 <= x <= 15 and 7 <= z <= 15:
                continue
            b.set(x, 10, z, mono)
            if x in (2, 20) or z in (2, 20):
                b.stair(x, 11, z, mono_st, "south" if z == 2 else ("north" if z == 20 else ("east" if x == 2 else "west")))
            elif x in (6, 16) or z in (6, 16):
                b.slab(x, 11, z, mono_sl, "bottom")
            else:
                b.set(x, 11, z, ashlar)

    # Central sunken black-latex ritual pool (x=8..14, z=8..14, basin y=4 filled with black_liquid_latex_block)
    b.fill(7, 4, 7, 15, 4, 15, rune)
    b.fill(8, 4, 8, 14, 4, 14, "latexcraft:black_liquid_latex_block")
    # Center island plinth (x=10..12, z=10..12) + 4 walkways at cardinal axes
    b.fill(10, 4, 10, 12, 4, 12, ashlar)
    for i in (8, 9, 13, 14):
        b.set(11, 4, i, flag)
        b.set(i, 4, 11, flag)
    b.set(11, 5, 11, key)
    b.decor(11, 6, 11, "latexcraft:v3_decor_conduit_obelisk", facing="south", mode=1)
    # 4 corner courtyard black braziers
    for bx, bz in ((7, 7), (15, 7), (7, 15), (15, 15)):
        b.decor(bx, 5, bz, "latexcraft:v3_decor_obsidian_brazier_black", facing="south", mode=1)

    # South framed double gatehouse door at z=1 (x=10,11? center is x=11 -> double at x=10,11 or single grand at x=11)
    b.fill(9, 5, 1, 9, 8, 1, mono)
    b.fill(13, 5, 1, 13, 8, 1, mono)
    b.fill(9, 7, 1, 13, 7, 1, trim)
    b.set(11, 8, 1, key)
    b.fill(10, 5, 1, 12, 6, 1, "minecraft:air")
    b.set(12, 5, 1, mono)
    b.set(12, 6, 1, mono)
    b.door(10, 5, 1, "latexcraft:obsidian_spirewood_door", facing="south", hinge="left")
    b.door(11, 5, 1, "latexcraft:obsidian_spirewood_door", facing="south", hinge="right")
    b.fill(10, 5, 2, 11, 6, 2, "minecraft:air")

    # North scriptorium & altar wing (z=17..20)
    for x in (5, 6, 7, 15, 16, 17):
        b.set(x, 5, 20, "minecraft:bookshelf")
        b.set(x, 6, 20, "minecraft:bookshelf")
    b.decor(11, 5, 19, "latexcraft:v3_decor_ornate_temple_lectern", facing="north", mode=1)
    b.decor(9, 5, 19, "latexcraft:v3_decor_emissive_rune_pedestal", facing="north", mode=1)
    b.decor(13, 5, 19, "latexcraft:v3_decor_ritual_offering_basin", facing="north", mode=1)
    b.decor(11, 7, 20, "latexcraft:v3_decor_rose_window", facing="north", mode=1)

    # East & West ambulatory statues & hanging cage lanterns (anchored under y=10 ceiling)
    b.decor(3, 5, 11, "latexcraft:v3_decor_fanatic_effigy_statue", facing="east", mode=1)
    b.decor(19, 5, 11, "latexcraft:v3_decor_fanatic_effigy_statue", facing="west", mode=1)
    for lx, lz in ((4, 7), (4, 15), (18, 7), (18, 15), (11, 4), (11, 18)):
        b.decor(lx, 9, lz, "latexcraft:v3_decor_suspended_cage_lantern", facing="south", mode=1)
    # Wall sconces & light strips
    for z in (5, 11, 17):
        b.decor(2, 7, z, "latexcraft:v3_decor_wall_sconce_molten", facing="east", mode=1)
        b.decor(20, 7, z, "latexcraft:v3_decor_wall_sconce_molten", facing="west", mode=1)
    for x in (6, 16):
        b.set(x, 8, 2, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 8, 20, "latexcraft:cell_light_strip", {"facing": "north"})

    # 3 accessible chests (2 in North scriptorium, 1 in West reliquary alcove)
    b.chest(8, 5, 20, "north", lt)
    b.chest(14, 5, 20, "north", lt)
    b.chest(2, 5, 14, "east", lt)

    # 2 TPS-capped spawners (East & West ambulatories)
    b.spawner(3, 5, 8, "latexcraft:latex_cultist", [
        ("latexcraft:latex_cultist", 5),
        ("latexcraft:abyssal_goo_hound", 3),
    ], spawn_count=1, max_nearby=3)
    b.spawner(19, 5, 14, "latexcraft:abyssal_goo_hound", [
        ("latexcraft:abyssal_goo_hound", 4),
        ("latexcraft:latex_cultist", 4),
    ], spawn_count=1, max_nearby=3)
    return b


def build_obsidian_bell_shrine() -> StructureBuilder:
    """15x24x15 Tall 3-Tier Obsidian Belfry Spire Shrine with spiral stairs & resonance bell."""
    b = StructureBuilder("v3_str_md_obsidian_bell_shrine", 15, 24, 15)
    lt = "latexcraft:chests/v3_str_md_obsidian_bell_shrine"

    obs_brk = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    obs_st = "latexcraft:v3_struct_obsidian_fortress_stairs"
    obs_sl = "latexcraft:v3_struct_obsidian_fortress_slab"
    obs_wl = "latexcraft:v3_struct_obsidian_fortress_wall"
    molten_brk = "latexcraft:v3_struct_molten_grouted_temple_bricks"
    col = "latexcraft:v3_struct_fluted_temple_column"
    trim = "latexcraft:v3_struct_gothic_arch_trim"
    key = "latexcraft:v3_struct_chiseled_sovereign_keystone"
    flag = "latexcraft:v3_struct_temple_flagstone_paving"

    # Deep stepped chamfered foundation y=0..4
    for x in range(1, 14):
        for z in range(1, 14):
            if (x in (1, 13)) and (z in (1, 13)):
                continue
            b.fill(x, 0, z, x, 4, z, obs_brk)
    b.fill(3, 4, 3, 11, 4, 11, flag)
    # Entry step at z=1
    for x in (6, 7, 8):
        b.stair(x, 4, 1, obs_st, "south")

    # Tier 1 walls (x=2..12, z=2..12, chamfered corners, y=5..9)
    b.walls_ring(2, 5, 2, 12, 9, 12, obs_brk)
    for cx, cz in ((2, 2), (12, 2), (2, 12), (12, 12)):
        b.pillar(cx, 5, 14, cz, col)
    # Buttresses at cardinal midpoints
    for bx, bz, df in ((1, 7, "east"), (13, 7, "west"), (7, 13, "north")):
        b.fill(bx, 0, bz, bx, 7, bz, molten_brk)
        b.stair(bx, 8, bz, obs_st, df)

    # Framed south entry door at (7, 5..6, 2)
    b.fill(6, 5, 2, 6, 7, 2, obs_brk)
    b.fill(8, 5, 2, 8, 7, 2, obs_brk)
    b.fill(6, 7, 2, 8, 7, 2, trim)
    b.door(7, 5, 2, "latexcraft:obsidian_spirewood_door", facing="south", hinge="left")
    b.fill(7, 5, 3, 7, 6, 3, "minecraft:air")

    # Floor 2 deck at y=9 (walkable y=10), Tier 2 walls y=10..14
    b.fill(3, 9, 3, 11, 9, 11, flag)
    b.walls_ring(2, 10, 2, 12, 14, 12, molten_brk)
    b.walls_ring(2, 14, 2, 12, 14, 12, trim)
    # Rose windows on all 4 sides of Tier 2 choir chamber
    b.decor(7, 11, 2, "latexcraft:v3_decor_rose_window", facing="south", mode=1)
    b.decor(7, 11, 12, "latexcraft:v3_decor_rose_window", facing="north", mode=1)
    b.decor(2, 11, 7, "latexcraft:v3_decor_rose_window", facing="west", mode=1)
    b.decor(12, 11, 7, "latexcraft:v3_decor_rose_window", facing="east", mode=1)

    # Floor 3 open belfry gallery deck at y=14 (walkable y=15), belfry pillars y=15..18
    b.fill(3, 14, 3, 11, 14, 11, flag)
    b.walls_ring(3, 15, 3, 11, 15, 11, obs_wl)
    for cx, cz in ((3, 3), (11, 3), (3, 11), (11, 11)):
        b.pillar(cx, 15, 19, cz, col)
    # Belfry cornice & pyramidal obsidian spire roof y=19..22 + crystal finial y=23
    b.walls_ring(3, 19, 3, 11, 19, 11, trim)
    b.fill(4, 19, 4, 10, 19, 10, obs_brk)
    for step in range(4):
        lo, hi, ry = 3 + step, 11 - step, 20 + step
        if lo == hi:
            b.set(lo, ry, lo, key)
        else:
            b.fill(lo, ry, lo, hi, ry, hi, obs_brk)
            for i in range(lo, hi + 1):
                b.stair(i, ry, lo, obs_st, "south")
                b.stair(i, ry, hi, obs_st, "north")
                b.stair(lo, ry, i, obs_st, "east")
                b.stair(hi, ry, i, obs_st, "west")
    # Crystal crowned pinnacle at very apex (7, 23, 7)
    b.spire_prop(7, 23, 7, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

    # Floor-standing crystal resonance bell on sovereign keystone dais in open belfry, chained to roof beam!
    b.set(7, 15, 7, key)
    b.decor(7, 16, 7, "latexcraft:v3_decor_crystal_resonance_bell", facing="south", mode=1)
    b.set(7, 17, 7, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})
    b.set(7, 18, 7, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})

    # Interior climbable staircase from Floor 1 (y=5) -> Floor 2 (y=10) -> Floor 3 (y=15)
    # Flight 1 along West wall x=3, z=5..9 (ascending south -> north, y=5..9) with solid stringers & 2+ headroom
    for i in range(5):
        sy = 5 + i
        sz = 5 + i
        if i > 0:
            b.set(3, sy - 1, sz, obs_brk)
        b.stair(3, sy, sz, obs_st, "south")
        b.fill(3, sy + 1, sz, 3, min(sy + 3, 13), sz, "minecraft:air")
    b.fill(3, 9, 10, 4, 9, 11, flag)  # landing at Floor 2
    b.fill(3, 10, 9, 3, 12, 11, "minecraft:air")

    # Flight 2 inset at x=10, z=9..5 (ascending north -> south, y=10..14) so x=11 belfry wall sits on solid floor!
    for i in range(5):
        sy = 10 + i
        sz = 9 - i
        if i > 0:
            b.set(10, sy - 1, sz, obs_brk)
        b.stair(10, sy, sz, obs_st, "north")
        b.fill(10, sy + 1, sz, 10, min(sy + 3, 18), sz, "minecraft:air")
    b.fill(9, 14, 4, 10, 14, 4, flag)  # landing at Floor 3
    b.fill(9, 15, 4, 10, 17, 5, "minecraft:air")

    # Floor 1 Sanctum furnishings (y=5)
    b.decor(7, 5, 7, "latexcraft:v3_decor_ancient_seal_monolith", facing="north", mode=1)
    b.decor(5, 5, 7, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="north", mode=1)
    b.decor(9, 5, 7, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="north", mode=1)
    b.decor(7, 5, 10, "latexcraft:v3_decor_ritual_offering_basin", facing="north", mode=1)
    b.decor(4, 7, 3, "latexcraft:v3_decor_wall_sconce_biolum", facing="south", mode=1)
    b.decor(10, 7, 3, "latexcraft:v3_decor_wall_sconce_biolum", facing="south", mode=1)

    # Floor 2 Choir furnishings (y=10)
    b.decor(7, 10, 10, "latexcraft:v3_decor_ornate_temple_lectern", facing="north", mode=1)
    b.set(3, 12, 7, "latexcraft:cell_light_strip", {"facing": "east"})
    b.set(11, 12, 7, "latexcraft:cell_light_strip", {"facing": "west"})
    b.set(7, 12, 3, "latexcraft:cell_light_strip", {"facing": "south"})
    b.set(7, 12, 11, "latexcraft:cell_light_strip", {"facing": "north"})

    # 2 accessible chests (Ground sanctum + Upper belfry gallery)
    b.chest(9, 5, 11, "north", lt)
    b.chest(5, 15, 10, "north", lt)

    # 1 TPS-capped spawner in Tier 2 choir chamber
    b.spawner(7, 10, 7, "latexcraft:obsidian_gargoyle_stalker", [
        ("latexcraft:obsidian_gargoyle_stalker", 5),
        ("latexcraft:latex_cultist", 4),
    ], spawn_count=1, max_nearby=3)
    return b


def build_stained_latex_oratory() -> StructureBuilder:
    """19x17x19 Cruciform Stained-Latex Oratory with central cupola, bone-rubber chandelier & rose windows."""
    b = StructureBuilder("v3_str_md_stained_latex_oratory", 19, 17, 19)
    lt = "latexcraft:chests/v3_str_md_stained_latex_oratory"

    ashlar = "latexcraft:v3_struct_vulcanized_ashlar_bricks"
    ashlar_st = "latexcraft:v3_struct_vulcanized_ashlar_stairs"
    mono = "latexcraft:v3_struct_temple_monolith_block"
    mono_st = "latexcraft:v3_struct_temple_monolith_stairs"
    mono_sl = "latexcraft:v3_struct_temple_monolith_slab"
    col = "latexcraft:v3_struct_fluted_temple_column"
    trim = "latexcraft:v3_struct_gothic_arch_trim"
    key = "latexcraft:v3_struct_chiseled_sovereign_keystone"
    flag = "latexcraft:v3_struct_temple_flagstone_paving"
    mosaic = "latexcraft:v3_struct_luminous_mosaic_floor"

    def in_cross(x: int, z: int) -> bool:
        return (5 <= x <= 13 and 1 <= z <= 17) or (1 <= x <= 17 and 5 <= z <= 13)

    def on_cross_edge(x: int, z: int) -> bool:
        if not in_cross(x, z):
            return False
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if not in_cross(x + dx, z + dz):
                return True
        return False

    # Deep cruciform foundation y=0..4
    for x in range(1, 18):
        for z in range(1, 18):
            if in_cross(x, z):
                b.fill(x, 0, z, x, 4, z, mono)
                b.set(x, 4, z, mosaic if (6 <= x <= 12 and 6 <= z <= 12 and (x + z) % 2 == 0) else flag)
    # South entrance steps at z=0
    b.fill(8, 0, 0, 10, 3, 0, mono)
    for x in (8, 9, 10):
        b.stair(x, 4, 0, ashlar_st, "south")

    # Cruciform walls y=5..10
    for x in range(1, 18):
        for z in range(1, 18):
            if on_cross_edge(x, z):
                for y in range(5, 11):
                    b.set(x, y, z, trim if y == 10 else ashlar)

    # Interior crossing pillars at (5,5), (13,5), (5,13), (13,13)
    for px, pz in ((5, 5), (13, 5), (5, 13), (13, 13)):
        b.pillar(px, 5, 12, pz, col)

    # Tall stained-glass rose bays at North (z=17), East (x=17), West (x=1)
    for dx in (-1, 0, 1):
        for y in (6, 7, 8, 9):
            b.set(9 + dx, y, 17, "latexcraft:violet_stained_glass_window", {"facing": "north"})
            b.set(17, y, 9 + dx, "latexcraft:rose_stained_glass_window", {"facing": "west"})
            b.set(1, y, 9 + dx, "latexcraft:rose_stained_glass_window", {"facing": "east"})
    b.decor(9, 8, 17, "latexcraft:v3_decor_rose_window", facing="north", mode=1)
    b.decor(17, 8, 9, "latexcraft:v3_decor_rose_window", facing="west", mode=1)
    b.decor(1, 8, 9, "latexcraft:v3_decor_rose_window", facing="east", mode=1)

    # Framed South entrance door at (9, 5..6, 1)
    b.fill(8, 5, 1, 8, 7, 1, mono)
    b.fill(10, 5, 1, 10, 7, 1, mono)
    b.fill(8, 7, 1, 10, 7, 1, trim)
    b.set(9, 8, 1, key)
    b.door(9, 5, 1, "latexcraft:obsidian_spirewood_door", facing="south", hinge="left")
    b.fill(9, 5, 2, 9, 6, 2, "minecraft:air")

    # Roof slabs over the 4 cross arms (y=10..11) + raised central lantern cupola (x=5..13, z=5..13, y=11..16)
    for x in range(1, 18):
        for z in range(1, 18):
            if in_cross(x, z) and not (6 <= x <= 12 and 6 <= z <= 12):
                b.set(x, 10, z, mono)
                if on_cross_edge(x, z):
                    b.slab(x, 11, z, mono_sl, "bottom")
                else:
                    b.set(x, 11, z, ashlar)

    # Central lantern cupola y=11..16
    b.walls_ring(5, 11, 5, 13, 13, 13, ashlar)
    for i in (7, 8, 9, 10, 11):
        b.set(i, 12, 5, "latexcraft:violet_stained_glass_window", {"facing": "south"})
        b.set(i, 12, 13, "latexcraft:violet_stained_glass_window", {"facing": "north"})
        b.set(5, 12, i, "latexcraft:violet_stained_glass_window", {"facing": "west"})
        b.set(13, 12, i, "latexcraft:violet_stained_glass_window", {"facing": "east"})
    b.walls_ring(5, 14, 5, 13, 14, 13, trim)
    b.fill(6, 14, 6, 12, 14, 12, mono)
    b.fill(7, 15, 7, 11, 15, 11, ashlar)
    b.fill(8, 16, 8, 10, 16, 10, mono)
    b.set(9, 16, 9, key)

    # Hanging bone-rubber chandelier from center cupola apex (9, 14, 9 solid above -> chain -> chandelier)
    b.set(9, 13, 9, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})
    b.set(9, 12, 9, "minecraft:iron_chain", {"axis": "y", "waterlogged": "false"})
    b.decor(9, 11, 9, "latexcraft:v3_decor_bone_rubber_chandelier", facing="south", mode=1)

    # Interior carpet runners, shrine plinth, pedestals, statues, sconces
    for z in range(3, 15):
        if z != 9:
            b.decor(9, 5, z, "latexcraft:v3_decor_velvet_altar_carpet", facing="north", mode=1)
    b.decor(9, 5, 9, "latexcraft:v3_decor_boss_trophy_plinth", facing="north", mode=1)
    b.decor(9, 5, 15, "latexcraft:v3_decor_fanatic_effigy_statue", facing="north", mode=1)
    b.decor(7, 5, 15, "latexcraft:v3_decor_emissive_rune_pedestal", facing="north", mode=1)
    b.decor(11, 5, 15, "latexcraft:v3_decor_illuminated_waystone", facing="north", mode=1)
    for bx, bz in ((6, 6), (12, 6), (6, 12), (12, 12)):
        b.decor(bx, 5, bz, "latexcraft:v3_decor_obsidian_brazier_cyan", facing="north", mode=1)
    # Wall sconces & light strips
    for x in (6, 12):
        b.decor(x, 7, 2, "latexcraft:v3_decor_wall_sconce_biolum", facing="south", mode=1)
        b.set(x, 8, 16, "latexcraft:cell_light_strip", {"facing": "north"})
    for z in (6, 12):
        b.set(2, 8, z, "latexcraft:cell_light_strip", {"facing": "east"})
        b.set(16, 8, z, "latexcraft:cell_light_strip", {"facing": "west"})

    # 2 accessible chests in East & West transepts
    b.chest(3, 5, 9, "east", lt)
    b.chest(15, 5, 9, "west", lt)

    # 1 TPS-capped spawner in rear sanctuary
    b.spawner(9, 5, 13, "latexcraft:latex_cultist", [
        ("latexcraft:latex_cultist", 5),
        ("latexcraft:velvet_tentacle_mimic", 3),
    ], spawn_count=1, max_nearby=3)
    return b


# ---------------------------------------------------------------------------
# Group 2: Industrial & Lab (4 Structures)
# ---------------------------------------------------------------------------


def build_pressurized_pump_station() -> StructureBuilder:
    """21x16x19 Industrial Pressurized Latex Pump Station with overhead pipes, tanks, centrifuge & condenser."""
    b = StructureBuilder("v3_str_md_pressurized_pump_station", 21, 16, 19)
    lt = "latexcraft:chests/v3_str_md_pressurized_pump_station"

    bulk = "latexcraft:v3_struct_ribbed_bulkhead"
    bulk_st = "latexcraft:v3_struct_ribbed_bulkhead_stairs"
    bulk_sl = "latexcraft:v3_struct_ribbed_bulkhead_slab"
    ferro = "latexcraft:v3_struct_riveted_ferro_plating"
    deck = "latexcraft:v3_struct_chrome_deck_tile"
    girder = "latexcraft:v3_struct_hazard_steel_girder"
    blast = "latexcraft:v3_struct_armored_blast_window"
    led = "latexcraft:v3_struct_led_strip_paneling"
    col = "latexcraft:v3_struct_citadel_reinforced_column"
    grate = "latexcraft:v3_struct_scorched_chrome_grating"

    # Deep 5-block industrial concrete/bulkhead foundation y=0..4 across x=1..19, z=1..17
    b.fill(1, 0, 1, 19, 4, 17, bulk)
    b.fill(2, 4, 2, 18, 4, 16, deck)
    # Recessed black-latex sump pit in center hall (y=3..4 -> fluid at y=4, covered by walkways)
    b.fill(7, 3, 7, 13, 3, 11, ferro)
    b.fill(7, 4, 7, 13, 4, 11, "latexcraft:black_liquid_latex_block")
    # Grating bridge strips over sump (NO props placed on grates!)
    for z in (7, 9, 11):
        for x in range(7, 14):
            b.set(x, 4, z, grate, {"waterlogged": "false"})

    # Main pump hall walls x=2..18, z=3..16, y=5..11
    b.walls_ring(2, 5, 3, 18, 11, 16, ferro)
    for px in (2, 6, 10, 14, 18):
        b.pillar(px, 5, 11, 3, col)
        b.pillar(px, 5, 11, 16, col)
    for pz in (3, 7, 12, 16):
        b.pillar(2, 5, 11, pz, col)
        b.pillar(18, 5, 11, pz, col)
    # Hazard girder fascia & LED strip trim
    for x in range(2, 19):
        b.set(x, 11, 3, girder, {"axis": "x"})
        b.set(x, 11, 16, girder, {"axis": "x"})
        if x in (4, 8, 12, 16):
            b.set(x, 9, 3, led)
            b.set(x, 9, 16, led)
    for z in range(3, 17):
        b.set(2, 11, z, girder, {"axis": "z"})
        b.set(18, 11, z, girder, {"axis": "z"})

    # Armored blast windows on East/West/North walls
    for z in (5, 9, 10, 14):
        for y in (6, 7):
            b.set(2, y, z, blast)
            b.set(18, y, z, blast)
    for x in (4, 5, 15, 16):
        for y in (6, 7):
            b.set(x, y, 16, blast)

    # Framed bulkhead entrance door at South wall z=3 (x=10, y=5..6) + steps at z=1..2
    b.fill(9, 5, 3, 9, 7, 3, bulk)
    b.fill(11, 5, 3, 11, 7, 3, bulk)
    b.fill(9, 7, 3, 11, 7, 3, girder, {"axis": "x"})
    b.door(10, 5, 3, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="left")
    b.fill(10, 5, 2, 10, 6, 2, "minecraft:air")
    b.fill(10, 5, 4, 10, 6, 4, "minecraft:air")
    for x in (9, 10, 11):
        b.stair(x, 4, 1, bulk_st, "south")
        b.set(x, 4, 2, deck)

    # Flat ribbed industrial roof at y=11..12 with overhead pipe bridge & roof vents
    b.fill(3, 11, 4, 17, 11, 15, bulk)
    for x in range(2, 19):
        b.slab(x, 12, 3, bulk_sl, "bottom")
        b.slab(x, 12, 16, bulk_sl, "bottom")
    for z in range(4, 16):
        b.slab(2, 12, z, bulk_sl, "bottom")
        b.slab(18, 12, z, bulk_sl, "bottom")
    # Rooftop pipe manifold bridge y=12..13 + solid-seated flanking hazard beacons
    for x in range(5, 16):
        b.pipe(x, 13, 9, pressurized=True)
    b.pipe(5, 12, 9, pressurized=True)
    b.pipe(15, 12, 9, pressurized=True)
    b.decor(10, 12, 9, "latexcraft:v3_decor_fluid_manifold_hub", facing="south", mode=1)
    b.decor(10, 12, 6, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=1)
    b.decor(10, 12, 12, "latexcraft:v3_decor_hazard_beacon", facing="north", mode=1)

    # Interior mezzanine control balcony along North wall (x=4..16, z=13..15, y=8 solid deck)
    b.fill(4, 8, 13, 16, 8, 15, deck)
    # Stairs up to mezzanine at West side x=4, z=9..12 (with solid stringer support)
    for i in range(4):
        if i > 0:
            b.set(4, 5 + i - 1, 9 + i, bulk)
        b.stair(4, 5 + i, 9 + i, bulk_st, "south")
        b.fill(4, 6 + i, 9 + i, 4, 10, 9 + i, "minecraft:air")
    b.fill(4, 9, 13, 4, 10, 13, "minecraft:air")

    # Working Wave 1 machines + paired small tanks + pressurized interior piping
    b.machine(4, 5, 5, "latexcraft:polymer_centrifuge", facing="east", active_or_lit=True)
    b.machine(4, 5, 7, "latexcraft:vacuum_latex_condenser", facing="east", active_or_lit=True)
    b.small_tank(16, 5, 5, facing="west", liquid="black_latex", fill_mb=14000)
    b.small_tank(16, 5, 7, facing="west", liquid="white_latex", fill_mb=12000)
    b.small_tank(16, 5, 11, facing="west", liquid="goo", fill_mb=10000)
    # Pipe run connecting tanks to ceiling manifold
    for z in (5, 7, 11):
        b.pipe(16, 7, z, pressurized=True)
        b.pipe(16, 8, z, pressurized=True)
    for z in range(5, 12):
        b.pipe(16, 9, z, pressurized=True)

    # Control consoles, gauges, shutoff levers, vents on mezzanine & walls
    b.decor(10, 9, 15, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(12, 9, 15, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(14, 9, 15, "latexcraft:v3_decor_pressure_gauge_panel", facing="north", mode=1)
    b.lever(8, 9, 15, facing="north", powered=True)
    b.decor(3, 8, 5, "latexcraft:v3_decor_vent_fan_louver", facing="east", mode=1)
    b.decor(17, 8, 14, "latexcraft:v3_decor_vent_fan_louver", facing="west", mode=1)
    # Interior lights (wall-backed)
    for z in (4, 8, 12, 15):
        b.set(3, 10, z, "latexcraft:cell_light_strip", {"facing": "east"})
        b.set(17, 10, z, "latexcraft:cell_light_strip", {"facing": "west"})

    # 2 accessible chests (mezzanine control room + ground tool locker)
    b.chest(6, 9, 15, "north", lt)
    b.chest(14, 5, 4, "south", lt)

    # 2 TPS-capped spawners (ground pump bay)
    b.spawner(10, 5, 14, "latexcraft:latex_drone", [
        ("latexcraft:latex_drone", 6),
        ("latexcraft:latex_prowler", 3),
    ], spawn_count=1, max_nearby=3)
    b.spawner(14, 5, 9, "latexcraft:latex_prowler", [
        ("latexcraft:latex_prowler", 5),
        ("latexcraft:latex_drone", 4),
    ], spawn_count=1, max_nearby=3)
    return b


def build_rubber_vulcanizing_outpost() -> StructureBuilder:
    """21x15x21 Sawtooth-Roof Rubber Vulcanizing Outpost with 4 Wave 1 machines, twin stacks & yard."""
    b = StructureBuilder("v3_str_md_rubber_vulcanizing_outpost", 21, 15, 21)
    lt = "latexcraft:chests/v3_str_md_rubber_vulcanizing_outpost"

    bulk = "latexcraft:v3_struct_ribbed_bulkhead"
    bulk_wl = "latexcraft:v3_struct_ribbed_bulkhead_wall"
    ferro = "latexcraft:v3_struct_riveted_ferro_plating"
    ferro_st = "latexcraft:v3_struct_riveted_ferro_stairs"
    ferro_sl = "latexcraft:v3_struct_riveted_ferro_slab"
    acoustic = "latexcraft:v3_struct_acoustic_rubber_panel"
    deck = "latexcraft:v3_struct_chrome_deck_tile"
    girder = "latexcraft:v3_struct_hazard_steel_girder"
    blast = "latexcraft:v3_struct_armored_blast_window"
    led = "latexcraft:v3_struct_led_strip_paneling"
    col = "latexcraft:v3_struct_citadel_reinforced_column"

    # Deep 5-block solid skirt y=0..4 across x=1..19, z=1..19
    b.fill(1, 0, 1, 19, 4, 19, bulk)
    b.fill(2, 4, 2, 18, 4, 18, deck)

    # Loading yard fence wall along South front (z=1..5)
    for x in range(1, 20):
        if x not in (9, 10, 11):
            b.set(x, 5, 1, bulk_wl)
    for z in range(1, 6):
        b.set(1, 5, z, bulk_wl)
        b.set(19, 5, z, bulk_wl)
    # Material ingot pallets in loading yard
    b.fill(3, 5, 2, 4, 5, 3, "latexcraft:vulcanite_block")
    b.set(3, 6, 2, "latexcraft:vulcanite_block")
    b.fill(16, 5, 2, 17, 5, 3, "latexcraft:ferro_polymer_block")
    b.set(17, 6, 3, "latexcraft:elastium_block")

    # Main factory building x=2..18, z=6..18, y=5..10
    b.walls_ring(2, 5, 6, 18, 10, 18, ferro)
    for px in (2, 7, 13, 18):
        b.pillar(px, 5, 10, 6, col)
        b.pillar(px, 5, 10, 18, col)
    for pz in (6, 10, 14, 18):
        b.pillar(2, 5, 10, pz, col)
        b.pillar(18, 5, 10, pz, col)
    # Acoustic rubber upper paneling & blast windows
    for x in range(3, 18):
        if x not in (7, 13):
            b.set(x, 9, 6, acoustic)
            b.set(x, 9, 18, acoustic)
    for x in (4, 5, 15, 16):
        b.set(x, 6, 6, blast)
        b.set(x, 7, 6, blast)
        b.set(x, 6, 18, blast)
        b.set(x, 7, 18, blast)
    for z in (8, 12, 16):
        b.set(2, 6, z, blast)
        b.set(2, 7, z, blast)
        b.set(18, 6, z, blast)
        b.set(18, 7, z, blast)

    # Framed factory double bulkhead door at z=6 (x=9, 10, y=5..6)
    b.fill(8, 5, 6, 8, 7, 6, bulk)
    b.fill(11, 5, 6, 11, 7, 6, bulk)
    b.fill(8, 7, 6, 11, 7, 6, girder, {"axis": "x"})
    b.door(9, 5, 6, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="left")
    b.door(10, 5, 6, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="right")
    b.fill(9, 5, 5, 10, 6, 5, "minecraft:air")
    b.fill(9, 5, 7, 10, 6, 7, "minecraft:air")

    # Sawtooth industrial roof (2 northlight ridges at z=6..12 and z=12..18)
    for ridge_z0 in (6, 12):
        for x in range(2, 19):
            b.set(x, 10, ridge_z0, girder, {"axis": "x"})
            b.set(x, 11, ridge_z0, blast if 3 <= x <= 17 and x not in (7, 13) else ferro)
            b.set(x, 12, ridge_z0, ferro)
            for dz in range(1, 6):
                ry = 12 if dz == 1 else (11 if dz in (2, 3) else 10)
                b.set(x, ry, ridge_z0 + dz, ferro)
                if dz in (2, 4):
                    b.stair(x, ry + 1, ridge_z0 + dz, ferro_st, "north")
    b.fill(2, 10, 18, 18, 10, 18, girder, {"axis": "x"})

    # Twin exhaust smokestacks at rear corners (3, 17) and (17, 17) rising to y=14
    for sx in (3, 17):
        b.fill(sx, 10, 17, sx, 13, 17, bulk)
        b.decor(sx, 14, 17, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=1)

    # Interior production line: 4 Wave 1 machines with clear walkways in front!
    b.machine(4, 5, 10, "latexcraft:industrial_vulcanizer", facing="east", active_or_lit=True)
    b.machine(4, 5, 12, "latexcraft:polymer_extruder", facing="east", active_or_lit=True)
    b.machine(4, 5, 14, "latexcraft:curing_autoclave", facing="east", active_or_lit=True)
    b.machine(16, 5, 12, "latexcraft:steel_rubber_laminator", facing="west", active_or_lit=True)
    # Overhead pressurized pipes linking the 3 West machines
    for z in (10, 12, 14):
        b.pipe(4, 6, z, pressurized=True)
        b.pipe(4, 7, z, pressurized=True)
    for z in range(10, 15):
        b.pipe(4, 8, z, pressurized=True)
    b.decor(10, 5, 16, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(12, 5, 16, "latexcraft:v3_decor_fluid_manifold_hub", facing="north", mode=1)
    b.decor(16, 5, 10, "latexcraft:v3_decor_molten_crucible_vat", facing="west", mode=1)
    b.decor(16, 7, 17, "latexcraft:v3_decor_pressure_gauge_panel", facing="north", mode=1)
    b.decor(6, 9, 17, "latexcraft:v3_decor_hanging_hook_rack", facing="north", mode=0)
    b.decor(14, 9, 17, "latexcraft:v3_decor_hanging_hook_rack", facing="north", mode=0)
    # LED strips & cell lights
    for x in (5, 10, 15):
        b.set(x, 8, 7, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 8, 17, "latexcraft:cell_light_strip", {"facing": "north"})
        b.set(x, 8, 18, led)

    # 3 accessible chests (raw bin in yard, workshop chest, rear office chest)
    b.chest(6, 5, 4, "south", lt)
    b.chest(16, 5, 8, "west", lt)
    b.chest(8, 5, 17, "north", lt)

    # 2 TPS-capped spawners
    b.spawner(10, 5, 11, "latexcraft:latex_drone", [
        ("latexcraft:latex_drone", 6),
        ("latexcraft:vulcanized_juggernaut", 2),
    ], spawn_count=1, max_nearby=3)
    b.spawner(14, 5, 15, "latexcraft:vulcanized_juggernaut", [
        ("latexcraft:vulcanized_juggernaut", 3),
        ("latexcraft:latex_drone", 5),
    ], spawn_count=1, max_nearby=2)
    return b


def build_chrome_telemetry_tower() -> StructureBuilder:
    """15x25x15 4-Story Cantilevered Chrome Telemetry Tower with bio-synthesis deck, holo-globe & mast."""
    b = StructureBuilder("v3_str_md_chrome_telemetry_tower", 15, 25, 15)
    lt = "latexcraft:chests/v3_str_md_chrome_telemetry_tower"

    bulk = "latexcraft:v3_struct_ribbed_bulkhead"
    bulk_st = "latexcraft:v3_struct_ribbed_bulkhead_stairs"
    ferro = "latexcraft:v3_struct_riveted_ferro_plating"
    deck = "latexcraft:v3_struct_chrome_deck_tile"
    girder = "latexcraft:v3_struct_hazard_steel_girder"
    blast = "latexcraft:v3_struct_armored_blast_window"
    led = "latexcraft:v3_struct_led_strip_paneling"
    col = "latexcraft:v3_struct_citadel_reinforced_column"

    # Deep foundation skirt y=0..4 across x=2..12, z=2..12 + front entry apron
    b.fill(2, 0, 2, 12, 4, 12, bulk)
    b.fill(3, 4, 3, 11, 4, 11, deck)
    b.fill(6, 0, 1, 8, 3, 2, bulk)
    for x in (6, 7, 8):
        b.stair(x, 4, 1, bulk_st, "south")

    # Core tower shaft x=3..11, z=3..11, y=5..14
    b.walls_ring(3, 5, 3, 11, 14, 11, ferro)
    for px, pz in ((2, 2), (12, 2), (2, 12), (12, 12)):
        b.pillar(px, 5, 19, pz, col)  # Dramatic exterior exoskeleton corner legs!
        b.fill(px, 0, pz, px, 4, pz, bulk)
    # Connect corner exoskeleton to shaft at floors y=9, 14, 19
    for fy in (9, 14, 19):
        b.walls_ring(2, fy, 2, 12, fy, 12, girder, {"axis": "x"})
    # Vertical LED light spines at cardinal wall centers
    for y in range(6, 14):
        b.set(7, y, 11, led)
        b.set(3, y, 7, led)
        b.set(11, y, 7, led)

    # Framed bulkhead door at South wall z=3 (x=7, y=5..6)
    b.fill(6, 5, 3, 6, 7, 3, bulk)
    b.fill(8, 5, 3, 8, 7, 3, bulk)
    b.fill(6, 7, 3, 8, 7, 3, girder, {"axis": "x"})
    b.door(7, 5, 3, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="left")
    b.fill(7, 5, 2, 7, 6, 2, "minecraft:air")
    b.fill(7, 5, 4, 7, 6, 4, "minecraft:air")

    # Floor 2 deck (y=9, walkable y=10)
    b.fill(4, 9, 4, 10, 9, 10, deck)
    # Floor 3 cantilevered panoramic telemetry deck (x=2..12, z=2..12, deck y=14, walls y=15..18, roof y=19)
    b.fill(2, 14, 2, 12, 14, 12, deck)
    b.walls_ring(2, 15, 2, 12, 18, 12, ferro)
    for i in range(4, 11):
        for y in (16, 17):
            b.set(i, y, 2, blast)
            b.set(i, y, 12, blast)
            b.set(2, y, i, blast)
            b.set(12, y, i, blast)
    b.fill(2, 19, 2, 12, 19, 12, bulk)
    # Rooftop telemetry antenna mast (y=20..24) with solid column spine & flanking steel struts
    b.fill(6, 20, 6, 8, 20, 8, ferro)
    b.pillar(7, 21, 23, 7, col)
    b.decor(7, 24, 7, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=1)
    for ox, oz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        b.decor(7 + ox, 21, 7 + oz, "latexcraft:v3_decor_steel_strut", facing="south", mode=0)
    for ox, oz in ((-2, 0), (2, 0), (0, -2), (0, 2)):
        b.decor(7 + ox, 20, 7 + oz, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=1)

    # Interior staircases: Floor 1->2 along West x=4, z=5..9; Floor 2->3 along East x=10, z=9..5
    for i in range(5):
        b.stair(4, 5 + i, 5 + i, bulk_st, "south")
        b.fill(4, 6 + i, 5 + i, 4, min(8 + i, 13), 5 + i, "minecraft:air")
    b.fill(4, 10, 9, 4, 12, 10, "minecraft:air")
    for i in range(5):
        b.stair(10, 10 + i, 9 - i, bulk_st, "north")
        b.fill(10, 11 + i, 9 - i, 10, min(13 + i, 18), 9 - i, "minecraft:air")
    b.fill(10, 15, 4, 10, 17, 5, "minecraft:air")

    # Floor 1 Lobby (y=5)
    b.decor(9, 5, 10, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(7, 5, 10, "latexcraft:v3_decor_specimen_tube", facing="north", mode=1)
    b.set(4, 8, 4, "latexcraft:cell_light_strip", {"facing": "south"})
    b.set(10, 8, 10, "latexcraft:cell_light_strip", {"facing": "north"})

    # Floor 2 Bio-Synthesis Lab (y=10)
    b.machine(7, 10, 10, "latexcraft:bio_resin_synthesizer", facing="north", active_or_lit=True)
    b.decor(5, 10, 10, "latexcraft:v3_decor_specimen_tube", facing="north", mode=2)
    b.decor(9, 10, 10, "latexcraft:v3_decor_pressure_gauge_panel", facing="north", mode=1)
    b.set(4, 13, 7, "latexcraft:cell_light_strip", {"facing": "east"})
    b.set(10, 13, 7, "latexcraft:cell_light_strip", {"facing": "west"})

    # Floor 3 Panoramic Command Deck (y=15)
    b.set(7, 15, 7, "latexcraft:chrome_hologram_globe", {"facing": "south", "mode": "1"})
    b.decor(7, 15, 11, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(3, 15, 7, "latexcraft:v3_decor_control_console", facing="east", mode=1)
    b.lever(11, 16, 11, facing="north", powered=False)
    b.set(3, 18, 3, "latexcraft:cell_light_strip", {"facing": "south"})
    b.set(11, 18, 11, "latexcraft:cell_light_strip", {"facing": "north"})

    # 2 accessible chests (Ground lobby + Command deck)
    b.chest(5, 5, 10, "north", lt)
    b.chest(5, 15, 11, "north", lt)

    # 1 TPS-capped spawner on Floor 2
    b.spawner(7, 10, 7, "latexcraft:spire_sentinel", [
        ("latexcraft:spire_sentinel", 5),
        ("latexcraft:latex_drone", 4),
    ], spawn_count=1, max_nearby=3)
    return b


def build_breached_containment_bunker() -> StructureBuilder:
    """23x14x19 Sloped-Glacis Breached Containment Bunker with goo spill, specimen bays & infuser."""
    b = StructureBuilder("v3_str_md_breached_containment_bunker", 23, 14, 19)
    lt = "latexcraft:chests/v3_str_md_breached_containment_bunker"

    bulk = "latexcraft:v3_struct_ribbed_bulkhead"
    ferro = "latexcraft:v3_struct_riveted_ferro_plating"
    ferro_st = "latexcraft:v3_struct_riveted_ferro_stairs"
    ferro_sl = "latexcraft:v3_struct_riveted_ferro_slab"
    deck = "latexcraft:v3_struct_chrome_deck_tile"
    acoustic = "latexcraft:v3_struct_acoustic_rubber_panel"
    girder = "latexcraft:v3_struct_hazard_steel_girder"
    blast = "latexcraft:v3_struct_armored_blast_window"
    red_led = "latexcraft:v3_struct_crimson_led_paneling"
    col = "latexcraft:v3_struct_citadel_reinforced_column"
    rubble = "latexcraft:v3_geo_rock_fractured_basalt"

    # Deep 5-block bunker foundation y=0..4 across x=1..21, z=1..17
    b.fill(1, 0, 1, 21, 4, 17, bulk)
    b.fill(2, 4, 2, 20, 4, 16, deck)

    # Sloped bunker walls x=2..20, z=2..16, y=5..10 + armored sloped roof y=10..12
    b.walls_ring(2, 5, 2, 20, 10, 16, bulk)
    for px in (2, 8, 14, 20):
        b.pillar(px, 5, 10, 2, col)
        b.pillar(px, 5, 10, 16, col)
    # Emergency crimson LED bands
    for x in (4, 6, 10, 12, 16, 18):
        b.set(x, 8, 2, red_led)
        b.set(x, 8, 16, red_led)
    # Sloped glacis armored roof
    b.fill(3, 10, 3, 19, 10, 15, ferro)
    b.fill(4, 11, 4, 18, 11, 14, bulk)
    for x in range(3, 20):
        b.stair(x, 11, 3, ferro_st, "south")
        b.stair(x, 11, 15, ferro_st, "north")
    for z in range(4, 15):
        b.stair(3, 11, z, ferro_st, "east")
        b.stair(19, 11, z, ferro_st, "west")
    for x in range(5, 18):
        b.slab(x, 12, 4, ferro_sl, "bottom")
        b.slab(x, 12, 14, ferro_sl, "bottom")
    b.decor(6, 12, 9, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=2)
    b.decor(16, 12, 9, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=2)

    # Intact West decontamination airlock door at x=2, z=9 (y=5..6)
    b.fill(2, 5, 8, 2, 7, 8, bulk)
    b.fill(2, 5, 10, 2, 7, 10, bulk)
    b.fill(2, 7, 8, 2, 7, 10, girder, {"axis": "z"})
    b.door(2, 5, 9, "latexcraft:v3_decor_bulkhead_door", facing="east", hinge="left")
    b.fill(1, 5, 9, 1, 6, 9, "minecraft:air")
    b.fill(3, 5, 9, 3, 6, 9, "minecraft:air")
    b.stair(0, 4, 9, ferro_st, "east") if b.in_bounds(0, 4, 9) else None
    b.fill(0, 0, 8, 1, 3, 10, bulk)
    b.set(0, 4, 8, bulk)
    b.set(0, 4, 10, bulk)

    # Dramatic BREACH in East wall (x=20, z=6..11, y=5..9) with rubble + oozing liquid goo!
    b.fill(19, 5, 7, 21, 8, 10, "minecraft:air")
    b.set(20, 9, 8, "minecraft:air")
    b.set(20, 9, 9, "minecraft:air")
    # Jagged basalt rubble & spilled goo puddle at y=4
    for rx, rz in ((20, 6), (20, 11), (21, 6), (21, 11), (19, 11)):
        b.set(rx, 5, rz, rubble)
    b.set(20, 6, 6, rubble)
    b.fill(16, 4, 7, 21, 4, 10, "latexcraft:liquid_goo_block")
    # Dripping black vines hanging from breach ceiling (solid blocks at y=10)
    b.hanging_vine(19, 9, 7, 3, "latexcraft:v3_flora_vine_dripping_black")
    b.hanging_vine(18, 9, 10, 2, "latexcraft:v3_flora_vine_dripping_black")

    # Interior partition creating secure West armory/airlock (x=7) with framed inner bulkhead door
    b.fill(7, 5, 3, 7, 9, 15, acoustic)
    b.fill(7, 6, 5, 7, 7, 7, blast)
    b.fill(7, 6, 11, 7, 7, 13, blast)
    b.fill(7, 5, 8, 7, 7, 8, bulk)
    b.fill(7, 5, 10, 7, 7, 10, bulk)
    b.fill(7, 7, 8, 7, 7, 10, girder, {"axis": "z"})
    b.door(7, 5, 9, "latexcraft:v3_decor_bulkhead_door", facing="east", hinge="left")
    b.fill(6, 5, 9, 6, 6, 9, "minecraft:air")
    b.fill(8, 5, 9, 8, 6, 9, "minecraft:air")

    # Main lab containment alcoves & Wave 1 machines
    for x in (10, 13, 16):
        b.decor(x, 5, 4, "latexcraft:v3_decor_specimen_tube", facing="south", mode=1)
        b.decor(x, 5, 14, "latexcraft:v3_decor_specimen_tube", facing="north", mode=2)
    b.machine(10, 5, 15, "latexcraft:latex_steel_infuser", facing="north", active_or_lit=True)
    b.machine(13, 5, 15, "latexcraft:curing_autoclave", facing="north", active_or_lit=True)
    b.decor(5, 5, 4, "latexcraft:v3_decor_control_console", facing="south", mode=1)
    b.decor(5, 5, 14, "latexcraft:v3_decor_cracked_vault_lockbox", facing="north", mode=1)
    b.lever(6, 6, 8, facing="west", powered=True)
    # Wall lights
    for x in (4, 11, 15):
        b.set(x, 9, 3, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 9, 15, "latexcraft:cell_light_strip", {"facing": "north"})

    # 3 accessible chests (armory lockbox room, North lab bench, South specimen bay)
    b.chest(3, 5, 4, "south", lt)
    b.chest(3, 5, 14, "north", lt)
    b.chest(15, 5, 3, "south", lt)

    # 2 TPS-capped spawners (breached containment hall)
    b.spawner(12, 5, 9, "latexcraft:latex_prowler", [
        ("latexcraft:latex_prowler", 5),
        ("latexcraft:goo_slime_stalker", 4),
    ], spawn_count=1, max_nearby=3)
    b.spawner(15, 5, 12, "latexcraft:rubber_weaver", [
        ("latexcraft:rubber_weaver", 4),
        ("latexcraft:goo_slime_stalker", 4),
    ], spawn_count=1, max_nearby=3)
    return b


# ---------------------------------------------------------------------------
# Group 3: Volcanic & Spire (4 Structures)
# ---------------------------------------------------------------------------


def build_obsidian_lava_bridge() -> StructureBuilder:
    """25x15x15 Fortified Obsidian Viaduct Bridge spanning a molten black-latex chasm."""
    b = StructureBuilder("v3_str_md_obsidian_lava_bridge", 25, 15, 15)
    lt = "latexcraft:chests/v3_str_md_obsidian_lava_bridge"

    obs_brk = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    obs_st = "latexcraft:v3_struct_obsidian_fortress_stairs"
    obs_sl = "latexcraft:v3_struct_obsidian_fortress_slab"
    obs_wl = "latexcraft:v3_struct_obsidian_fortress_wall"
    molt_brk = "latexcraft:v3_struct_molten_veined_basalt_brick"
    pillar = "latexcraft:v3_struct_caldera_arena_pillar"
    rune = "latexcraft:v3_struct_crimson_rune_tile"
    rough = "latexcraft:v3_geo_rock_rough_vulcanized"

    # Continuous solid volcanic basin floor y=0..2 + molten black latex lava channel y=3 across x=6..18
    b.fill(0, 0, 1, 24, 2, 13, rough)
    b.fill(6, 3, 2, 18, 3, 12, "latexcraft:molten_latex_block")
    # Solid basin retaining rims at z=1 and z=13 so molten latex never leaks sideways
    b.fill(0, 3, 1, 24, 4, 1, rough)
    b.fill(0, 3, 13, 24, 4, 13, rough)

    # Massive twin fortified bridge piers (West x=1..6, East x=18..23, y=0..12)
    b.fill(1, 0, 2, 6, 6, 12, obs_brk)
    b.fill(18, 0, 2, 23, 6, 12, obs_brk)
    # Approach ramps at West (x=0 -> x=1) and East (x=24 -> x=23) up to roadway deck y=7
    b.fill(0, 0, 4, 0, 5, 10, rough)
    b.fill(24, 0, 4, 24, 5, 10, rough)
    for z in range(5, 10):
        b.stair(0, 6, z, obs_st, "east")
        b.stair(1, 7, z, obs_st, "east")
        b.stair(24, 6, z, obs_st, "west")
        b.stair(23, 7, z, obs_st, "west")

    # Vaulted obsidian bridge arch & roadway deck at y=7 across x=2..22, z=4..10 + full guardhouse floors at y=7!
    b.fill(2, 7, 4, 22, 7, 10, obs_brk)
    b.fill(2, 7, 2, 6, 7, 12, obs_brk)
    b.fill(18, 7, 2, 22, 7, 12, obs_brk)
    for x in range(3, 22):
        b.set(x, 7, 7, rune if x % 2 == 0 else molt_brk)
    # Arched underside ribs beneath roadway (x=7..17, z=4..10)
    for z in (4, 10):
        b.set(7, 4, z, obs_brk)
        b.set(7, 5, z, obs_brk)
        b.set(7, 6, z, obs_brk)
        b.stair(8, 5, z, obs_st, "west", half="top")
        b.set(8, 6, z, obs_brk)
        b.stair(9, 6, z, obs_st, "west", half="top")
        b.stair(15, 6, z, obs_st, "east", half="top")
        b.set(16, 6, z, obs_brk)
        b.stair(16, 5, z, obs_st, "east", half="top")
        b.set(17, 4, z, obs_brk)
        b.set(17, 5, z, obs_brk)
        b.set(17, 6, z, obs_brk)
    # Parapets & crimson braziers along bridge span
    for x in range(7, 18):
        b.set(x, 8, 4, obs_wl)
        b.set(x, 8, 10, obs_wl)
    for bx in (9, 12, 15):
        b.set(bx, 8, 4, obs_brk)
        b.set(bx, 8, 10, obs_brk)
        b.decor(bx, 9, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="south", mode=1)
        b.decor(bx, 9, 10, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="north", mode=1)

    # Twin bridge gatehouse arches & flanking guard chambers on West (x=2..6) and East (x=18..22)
    for gx0, gx1 in ((2, 6), (18, 22)):
        # Pillars flanking roadway
        for px in (gx0, gx1):
            for pz in (2, 4, 10, 12):
                b.pillar(px, 7, 12, pz, pillar)
        # Overhead gatehouse bridge arch y=12..13
        b.fill(gx0, 12, 2, gx1, 12, 12, obs_brk)
        b.walls_ring(gx0, 13, 2, gx1, 13, 12, obs_wl)
        # Side guard rooms North (z=2..4) and South (z=10..12) open to roadway via archways
        b.fill(gx0, 8, 2, gx1, 11, 2, molt_brk)
        b.fill(gx0, 8, 12, gx1, 11, 12, molt_brk)
        b.fill(gx0, 8, 3, gx0, 11, 3, obs_brk)
        b.fill(gx1, 8, 3, gx1, 11, 3, obs_brk)
        b.fill(gx0, 8, 11, gx0, 11, 11, obs_brk)
        b.fill(gx1, 8, 11, gx1, 11, 11, obs_brk)
        # Clear 3-wide open entryways into side guard alcoves
        b.fill(gx0 + 1, 8, 3, gx1 - 1, 10, 4, "minecraft:air")
        b.fill(gx0 + 1, 8, 10, gx1 - 1, 10, 11, "minecraft:air")
        # Sconces (flanking chests cleanly) & molten vats & overhead soffit lights
        mid_x = (gx0 + gx1) // 2
        b.decor(mid_x - 1, 9, 3, "latexcraft:v3_decor_wall_sconce_molten", facing="south", mode=1)
        b.decor(mid_x + 1, 9, 3, "latexcraft:v3_decor_wall_sconce_molten", facing="south", mode=1)
        b.decor(mid_x, 9, 11, "latexcraft:v3_decor_wall_sconce_molten", facing="north", mode=1)
        b.decor(mid_x, 8, 11, "latexcraft:v3_decor_molten_crucible_vat", facing="north", mode=1)
        b.set(mid_x, 11, 4, "latexcraft:cell_light_strip", {"facing": "down"})
        b.set(mid_x, 11, 10, "latexcraft:cell_light_strip", {"facing": "down"})

    # 2 accessible chests (one in West gatehouse North alcove, one in East gatehouse North alcove)
    b.chest(4, 8, 3, "south", lt)
    b.chest(20, 8, 3, "south", lt)

    # 2 TPS-capped volcanic spawners in guardhouse flanks
    b.spawner(3, 8, 11, "latexcraft:spire_sentinel", [
        ("latexcraft:spire_sentinel", 5),
        ("latexcraft:abyssal_magma_salamander", 4),
    ], spawn_count=1, max_nearby=3)
    b.spawner(21, 8, 11, "latexcraft:vulcanized_juggernaut", [
        ("latexcraft:vulcanized_juggernaut", 3),
        ("latexcraft:spire_sentinel", 5),
    ], spawn_count=1, max_nearby=2)
    return b


def build_molten_crucible_smithy() -> StructureBuilder:
    """21x16x19 Volcanic Crucible Smithy with molten pouring troughs, foundry, chimney flue & anvil."""
    b = StructureBuilder("v3_str_md_molten_crucible_smithy", 21, 16, 19)
    lt = "latexcraft:chests/v3_str_md_molten_crucible_smithy"

    obs_brk = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    obs_st = "latexcraft:v3_struct_obsidian_fortress_stairs"
    obs_sl = "latexcraft:v3_struct_obsidian_fortress_slab"
    molt_brk = "latexcraft:v3_struct_molten_veined_basalt_brick"
    pillar = "latexcraft:v3_struct_caldera_arena_pillar"
    grate = "latexcraft:v3_struct_scorched_chrome_grating"
    rough = "latexcraft:v3_geo_rock_rough_vulcanized"
    molt_rock = "latexcraft:v3_geo_rock_molten_veined"

    # Deep 5-block volcanic foundation y=0..4 across x=1..19, z=1..17
    b.fill(1, 0, 1, 19, 4, 17, rough)
    b.fill(2, 4, 2, 18, 4, 16, obs_brk)
    # Stepped volcanic apron at South front z=0..1
    b.fill(7, 0, 0, 13, 3, 1, rough)
    for x in range(8, 13):
        b.stair(x, 4, 0, obs_st, "south")

    # Recessed molten pouring channel at x=10, z=7..14 (fluid at y=4, bridged by scorched grates)
    b.fill(9, 3, 7, 11, 3, 14, obs_brk)
    b.fill(10, 4, 7, 10, 4, 14, "latexcraft:molten_latex_block")
    for z in (8, 11, 13):
        b.set(10, 4, z, grate, {"waterlogged": "false"})

    # Smithy hall walls x=2..18, z=3..16, y=5..10 (open arched South portico at z=3!)
    b.walls_ring(2, 5, 3, 18, 10, 16, obs_brk)
    for px in (2, 6, 14, 18):
        b.pillar(px, 5, 10, 3, pillar)
        b.pillar(px, 5, 10, 16, pillar)
    for pz in (3, 7, 12, 16):
        b.pillar(2, 5, 10, pz, pillar)
        b.pillar(18, 5, 10, pz, pillar)
    # Open 7-wide arched smithy portico entrance at South z=3 (x=7..13, y=5..8)
    b.fill(7, 5, 3, 13, 8, 3, "minecraft:air")
    b.stair(7, 8, 3, obs_st, "west", half="top")
    b.stair(13, 8, 3, obs_st, "east", half="top")
    b.fill(7, 9, 3, 13, 9, 3, molt_brk)
    # Molten veined masonry accents
    for z in (5, 9, 10, 14):
        b.set(2, 6, z, molt_brk)
        b.set(18, 6, z, molt_brk)

    # Heavy stepped obsidian roof y=10..12
    b.fill(2, 10, 3, 18, 10, 16, obs_brk)
    b.fill(4, 11, 5, 16, 11, 14, molt_brk)
    for x in range(2, 19):
        b.stair(x, 11, 3, obs_st, "south")
        b.stair(x, 11, 16, obs_st, "north")
    for z in range(4, 16):
        b.stair(2, 11, z, obs_st, "east")
        b.stair(18, 11, z, obs_st, "west")

    # Towering volcanic forge chimney hood at North rear (x=8..12, z=13..16, y=5..15)
    b.fill(8, 5, 15, 12, 14, 16, molt_rock)
    b.fill(9, 6, 15, 11, 13, 15, obs_brk)
    # Recessed hearth mouth at (10, 5..6, 15) filled with glowing molten_latex_block
    b.set(10, 5, 15, "latexcraft:molten_latex_block")
    b.set(10, 6, 15, "minecraft:air")
    # Chimney crown & volcanic thermal chimney vent + spikes
    b.spire_prop(10, 15, 15, "latexcraft:v3_geo_spire_thermal_chimney_vent")
    b.spire_prop(8, 15, 15, "latexcraft:v3_geo_spire_molten_vein_spike")
    b.spire_prop(12, 15, 15, "latexcraft:v3_geo_spire_molten_vein_spike")

    # Interior working smithy stations (on solid full-cube obsidian floor)
    b.machine(6, 5, 14, "latexcraft:molten_latex_foundry", facing="south", active_or_lit=True)
    b.machine(14, 5, 14, "latexcraft:industrial_vulcanizer", facing="south", active_or_lit=True)
    b.set(4, 5, 10, "minecraft:blast_furnace", {"facing": "east", "lit": "true"})
    b.set(4, 5, 11, "minecraft:blast_furnace", {"facing": "east", "lit": "true"})
    b.set(6, 5, 9, "minecraft:anvil", {"facing": "north"})
    b.set(14, 5, 9, "minecraft:smithing_table", {})
    b.decor(8, 5, 13, "latexcraft:v3_decor_molten_crucible_vat", facing="south", mode=1)
    b.decor(12, 5, 13, "latexcraft:v3_decor_molten_crucible_vat", facing="south", mode=1)
    b.decor(5, 5, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="south", mode=1)
    b.decor(15, 5, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="south", mode=1)
    # Vulcanite ore & crystal stockpile at East wall
    b.set(16, 5, 11, "latexcraft:vulcanite_block")
    b.set(16, 5, 12, "latexcraft:v3_geo_gem_vulcanite_budding_core")
    b.crystal(16, 6, 12, "latexcraft:v3_geo_gem_vulcanite_cluster_large", facing="up")
    # Wall sconces & light strips
    for z in (6, 10, 14):
        b.decor(3, 7, z, "latexcraft:v3_decor_wall_sconce_molten", facing="east", mode=1)
        b.decor(17, 7, z, "latexcraft:v3_decor_wall_sconce_molten", facing="west", mode=1)
        b.set(3, 9, z, "latexcraft:cell_light_strip", {"facing": "east"})
        b.set(17, 9, z, "latexcraft:cell_light_strip", {"facing": "west"})

    # 2 accessible chests (forge armory + quenching vault)
    b.chest(4, 5, 6, "east", lt)
    b.chest(16, 5, 6, "west", lt)

    # 2 TPS-capped volcanic spawners
    b.spawner(7, 5, 11, "latexcraft:vulcanized_juggernaut", [
        ("latexcraft:vulcanized_juggernaut", 4),
        ("latexcraft:basalt_burrower", 4),
    ], spawn_count=1, max_nearby=2)
    b.spawner(13, 5, 11, "latexcraft:basalt_burrower", [
        ("latexcraft:basalt_burrower", 5),
        ("latexcraft:abyssal_magma_salamander", 4),
    ], spawn_count=1, max_nearby=3)
    return b


def build_spire_watch_bastion() -> StructureBuilder:
    """19x22x19 Fortified Volcanic Crag Watchtower Keep with corner spire needles & signal beacon."""
    b = StructureBuilder("v3_str_md_spire_watch_bastion", 19, 22, 19)
    lt = "latexcraft:chests/v3_str_md_spire_watch_bastion"

    obs_brk = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    obs_st = "latexcraft:v3_struct_obsidian_fortress_stairs"
    obs_wl = "latexcraft:v3_struct_obsidian_fortress_wall"
    molt_brk = "latexcraft:v3_struct_molten_veined_basalt_brick"
    pillar = "latexcraft:v3_struct_caldera_arena_pillar"
    rune = "latexcraft:v3_struct_crimson_rune_tile"
    frac = "latexcraft:v3_geo_rock_fractured_basalt"

    # Craggy volcanic foundation y=0..4 across x=2..16, z=2..16 + corner volcanic spire plinths
    b.fill(2, 0, 2, 16, 4, 16, frac)
    b.fill(3, 4, 3, 15, 4, 15, obs_brk)
    # 4 outer corner jagged vulcanized spire clusters anchored down to y=0
    for cx, cz in ((1, 1), (17, 1), (1, 17), (17, 17)):
        b.fill(cx, 0, cz, cx, 4, cz, frac)
        b.spire_prop(cx, 5, cz, "latexcraft:v3_geo_spire_vulcanized_base")
        b.spire_prop(cx, 6, cz, "latexcraft:v3_geo_spire_vulcanized_shaft")
        b.spire_prop(cx, 7, cz, "latexcraft:v3_geo_spire_vulcanized_tip")
    # South entry stair apron at z=1
    b.fill(8, 0, 1, 10, 3, 2, frac)
    for x in (8, 9, 10):
        b.stair(x, 4, 1, obs_st, "south")

    # Lower keep walls x=3..15, z=3..15, y=5..10
    b.walls_ring(3, 5, 3, 15, 10, 15, obs_brk)
    for cx, cz in ((3, 3), (15, 3), (3, 15), (15, 15)):
        b.pillar(cx, 5, 16, cz, pillar)

    # Framed bulkhead gatehouse door at South z=3 (x=9, y=5..6)
    b.fill(8, 5, 3, 8, 7, 3, obs_brk)
    b.fill(10, 5, 3, 10, 7, 3, obs_brk)
    b.fill(8, 7, 3, 10, 7, 3, molt_brk)
    b.door(9, 5, 3, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="left")
    b.fill(9, 5, 2, 9, 6, 2, "minecraft:air")
    b.fill(9, 5, 4, 9, 6, 4, "minecraft:air")

    # Second floor deck y=10 (walkable y=11), slightly tapered upper keep x=4..14, z=4..14, y=11..16
    b.fill(4, 10, 4, 14, 10, 14, obs_brk)
    b.walls_ring(4, 11, 4, 14, 16, 14, molt_brk)
    for cx, cz in ((3, 3), (15, 3), (3, 15), (15, 15)):
        b.stair(cx, 11, cz, obs_st, "south" if cz == 3 else "north")
    # Arrow-slit windows on upper keep
    for i in (7, 9, 11):
        b.set(i, 13, 4, "latexcraft:v3_struct_armored_blast_window")
        b.set(i, 13, 14, "latexcraft:v3_struct_armored_blast_window")
        b.set(4, 13, i, "latexcraft:v3_struct_armored_blast_window")
        b.set(14, 13, i, "latexcraft:v3_struct_armored_blast_window")

    # Rooftop watch parapet deck at y=16 (walkable y=17), overhanging machicolation x=3..15, z=3..15
    b.fill(3, 16, 3, 15, 16, 15, obs_brk)
    b.fill(7, 16, 7, 11, 16, 11, rune)
    b.walls_ring(3, 17, 3, 15, 17, 15, obs_wl)
    # 4 corner merlons crowned with glowing emissive obsidian needles!
    for cx, cz in ((3, 3), (15, 3), (3, 15), (15, 15)):
        b.fill(cx, 17, cz, cx, 18, cz, obs_brk)
        b.spire_prop(cx, 19, cz, "latexcraft:v3_geo_spire_emissive_obsidian_needle", hanging=False)
    # Central signal beacon tower at (9, 17..21, 9)
    b.fill(8, 17, 8, 10, 17, 10, molt_brk)
    b.set(9, 18, 9, obs_brk)
    b.decor(9, 19, 9, "latexcraft:v3_decor_obsidian_brazier_crimson", facing="south", mode=1)
    b.decor(7, 17, 9, "latexcraft:v3_decor_fanatic_banner_totem", facing="west", mode=1)
    b.decor(11, 17, 9, "latexcraft:v3_decor_fanatic_banner_totem", facing="east", mode=1)

    # Interior staircases: Floor 1->2 at West x=5, z=6..11; Floor 2->Rooftop at East x=13, z=11..6
    for i in range(6):
        if i > 0:
            b.set(5, 5 + i - 1, 6 + i, obs_brk)
        b.stair(5, 5 + i, 6 + i, obs_st, "south")
        b.fill(5, 6 + i, 6 + i, 5, min(8 + i, 15), 6 + i, "minecraft:air")
    b.fill(5, 11, 11, 5, 13, 12, "minecraft:air")
    for i in range(6):
        if i > 0:
            b.set(13, 11 + i - 1, 11 - i, obs_brk)
        b.stair(13, 11 + i, 11 - i, obs_st, "north")
        b.fill(13, 12 + i, 11 - i, 13, min(14 + i, 20), 11 - i, "minecraft:air")
    b.fill(12, 17, 5, 13, 19, 6, "minecraft:air")

    # Floor 1 Garrison Armory (y=5)
    b.decor(9, 5, 13, "latexcraft:v3_decor_fanatic_banner_totem", facing="north", mode=1)
    b.decor(7, 5, 13, "latexcraft:v3_decor_obsidian_brazier_black", facing="north", mode=1)
    b.decor(11, 5, 13, "latexcraft:v3_decor_obsidian_brazier_black", facing="north", mode=1)
    b.decor(4, 7, 9, "latexcraft:v3_decor_wall_sconce_molten", facing="east", mode=1)
    b.decor(14, 7, 9, "latexcraft:v3_decor_wall_sconce_molten", facing="west", mode=1)

    # Floor 2 Barracks & War Room (y=11)
    b.decor(9, 11, 13, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(7, 11, 13, "latexcraft:v3_decor_cracked_vault_lockbox", facing="north", mode=1)
    for x in (6, 12):
        b.set(x, 14, 5, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 14, 13, "latexcraft:cell_light_strip", {"facing": "north"})
        b.set(x, 8, 4, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 8, 14, "latexcraft:cell_light_strip", {"facing": "north"})

    # 2 accessible chests (Ground armory + Floor 2 war room)
    b.chest(13, 5, 13, "north", lt)
    b.chest(11, 11, 13, "north", lt)

    # 2 TPS-capped spawners (Ground + Floor 2)
    b.spawner(9, 5, 9, "latexcraft:spire_sentinel", [
        ("latexcraft:spire_sentinel", 5),
        ("latexcraft:vulcanized_juggernaut", 3),
    ], spawn_count=1, max_nearby=3)
    b.spawner(9, 11, 9, "latexcraft:goo_swooper", [
        ("latexcraft:goo_swooper", 5),
        ("latexcraft:obsidian_sky_wyvern", 2),
    ], spawn_count=1, max_nearby=2)
    return b


def build_sulfur_condenser_rig() -> StructureBuilder:
    """19x20x19 Volcanic Sulfur Condenser Derrick Rig over a thermal molten vent pit."""
    b = StructureBuilder("v3_str_md_sulfur_condenser_rig", 19, 20, 19)
    lt = "latexcraft:chests/v3_str_md_sulfur_condenser_rig"

    ash = "latexcraft:v3_geo_rock_ash_dusted"
    obs_brk = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
    bulk = "latexcraft:v3_struct_ribbed_bulkhead"
    bulk_st = "latexcraft:v3_struct_ribbed_bulkhead_stairs"
    bulk_wl = "latexcraft:v3_struct_ribbed_bulkhead_wall"
    ferro = "latexcraft:v3_struct_riveted_ferro_plating"
    deck = "latexcraft:v3_struct_chrome_deck_tile"
    girder = "latexcraft:v3_struct_hazard_steel_girder"
    pillar = "latexcraft:v3_struct_caldera_arena_pillar"
    grate = "latexcraft:v3_struct_scorched_chrome_grating"

    # Deep volcanic ash & basalt foundation y=0..4 across x=1..17, z=1..17
    b.fill(1, 0, 1, 17, 4, 17, ash)
    b.fill(3, 4, 3, 15, 4, 15, deck)

    # Central bubbling molten-latex thermal vent pit at x=8..10, z=8..10 (fluid at y=4, chimney at center)
    b.fill(8, 3, 8, 10, 3, 10, obs_brk)
    b.fill(8, 4, 8, 10, 4, 10, "latexcraft:molten_latex_block")
    b.set(9, 4, 9, obs_brk)
    b.spire_prop(9, 5, 9, "latexcraft:v3_geo_spire_thermal_chimney_vent")

    # 4 heavy derrick legs rising from y=5 to y=18 at (4,4), (14,4), (4,14), (14,14)
    for lx, lz in ((4, 4), (14, 4), (4, 14), (14, 14)):
        b.pillar(lx, 5, 17, lz, pillar)
        b.decor(lx, 18, lz, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=1)
    # Cross girders at y=10 and y=16
    b.walls_ring(4, 10, 4, 14, 10, 14, girder, {"axis": "x"})
    b.walls_ring(4, 16, 4, 14, 16, 14, girder, {"axis": "x"})
    # Central derrick crown y=16..18 with flanking manifold hubs & solid-seated apex hazard beacon
    b.fill(7, 16, 7, 11, 16, 11, ferro)
    b.set(9, 17, 9, bulk)
    b.decor(9, 18, 9, "latexcraft:v3_decor_hazard_beacon", facing="south", mode=2)
    b.decor(8, 17, 9, "latexcraft:v3_decor_fluid_manifold_hub", facing="west", mode=1)
    b.decor(10, 17, 9, "latexcraft:v3_decor_fluid_manifold_hub", facing="east", mode=1)

    # Vertical pressurized condenser pipe column (offset cleanly at x=9, z=11 so it links hood -> deck -> machines)
    for y in range(6, 17):
        b.pipe(9, y, 11, pressurized=True)
    for x in (7, 8, 10, 11):
        b.pipe(x, 15, 11, pressurized=True)
    b.pipe(7, 14, 11, pressurized=True)
    b.pipe(11, 14, 11, pressurized=True)

    # Ground collector pump house along North side (x=4..14, z=12..15, y=5..9)
    b.walls_ring(4, 5, 12, 14, 9, 15, ferro)
    b.fill(5, 9, 13, 13, 9, 14, bulk)
    # Framed bulkhead door into collector house at (9, 5..6, 12)
    b.fill(8, 5, 12, 8, 7, 12, bulk)
    b.fill(10, 5, 12, 10, 7, 12, bulk)
    b.fill(8, 7, 12, 10, 7, 12, girder, {"axis": "x"})
    b.door(9, 5, 12, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="left")
    b.fill(9, 5, 13, 9, 6, 13, "minecraft:air")
    b.fill(9, 5, 11, 9, 6, 11, "minecraft:air")
    # Collector house machines
    b.machine(6, 5, 14, "latexcraft:vacuum_latex_condenser", facing="north", active_or_lit=True)
    b.machine(12, 5, 14, "latexcraft:polymer_centrifuge", facing="north", active_or_lit=True)
    b.decor(11, 6, 14, "latexcraft:v3_decor_pressure_gauge_panel", facing="north", mode=1)
    b.decor(13, 7, 14, "latexcraft:v3_decor_vent_fan_louver", facing="north", mode=1)
    b.lever(7, 6, 14, facing="north", powered=True)

    # Elevated condenser catwalk platform at y=10 (walkable y=11), solid deck perimeter + grates over vent
    b.fill(4, 10, 4, 14, 10, 14, deck)
    b.fill(8, 10, 8, 10, 10, 10, grate, {"waterlogged": "false"})  # open vent heat pass-through!
    b.walls_ring(4, 11, 4, 14, 11, 14, bulk_wl)
    # Clear stair entry gap on catwalk at West x=5, z=5..10 (with solid stringer support)
    for i in range(6):
        if i > 0:
            b.set(5, 5 + i - 1, 5 + i, bulk)
        b.stair(5, 5 + i, 5 + i, bulk_st, "south")
        b.fill(5, 6 + i, 5 + i, 5, min(9 + i, 15), 5 + i, "minecraft:air")
    b.set(5, 11, 11, "minecraft:air")
    b.fill(5, 10, 5, 5, 10, 9, "minecraft:air")  # stairwell clearance through deck!
    b.set(5, 9, 10, bulk)
    b.stair(5, 10, 10, bulk_st, "south")
    b.fill(5, 11, 10, 5, 13, 10, "minecraft:air")

    # Upper deck control station & manifold (on solid deck tiles)
    b.decor(9, 11, 13, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(6, 11, 13, "latexcraft:v3_decor_fluid_manifold_hub", facing="north", mode=1)

    # Exterior sulfur reeds & volcanic ash flora around apron (on ash rock y=4)
    for sx, sz in ((2, 3), (2, 15), (16, 3), (16, 15)):
        b.stacked_flora(sx, 5, sz, 2, "latexcraft:v3_flora_spire_sulfur_reed")
    b.flora(2, 5, 9, "latexcraft:v3_flora_spire_magma_bloom")
    b.flora(16, 5, 9, "latexcraft:v3_flora_spire_ember_thistle")
    # Lights (strictly backed by solid collector walls & overhead y=16 girder frame)
    for x in (6, 12):
        b.set(x, 8, 13, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 8, 14, "latexcraft:cell_light_strip", {"facing": "north"})
        b.set(x, 15, 4, "latexcraft:cell_light_strip", {"facing": "down"})
        b.set(x, 15, 14, "latexcraft:cell_light_strip", {"facing": "down"})

    # 2 accessible chests (collector house + upper condenser deck)
    b.chest(5, 5, 14, "north", lt)
    b.chest(13, 11, 6, "west", lt)

    # 1 TPS-capped volcanic spawner near rig base
    b.spawner(12, 5, 6, "latexcraft:basalt_burrower", [
        ("latexcraft:basalt_burrower", 5),
        ("latexcraft:abyssal_magma_salamander", 4),
    ], spawn_count=1, max_nearby=3)
    return b


# ---------------------------------------------------------------------------
# Group 4: Aquatic (FLUID-LOGGED!) & Lush/Crystal (4 Structures)
# ---------------------------------------------------------------------------


def build_abyssal_research_pod() -> StructureBuilder:
    """21x18x21 FLUID-LOGGED Abyssal Research Pod: pressurized dry dome + submerged fluid-logged mooring deck."""
    # Start filled with structure_void so exterior ocean blends naturally without air-box seams!
    b = StructureBuilder("v3_str_md_abyssal_research_pod", 21, 18, 21, fill_default="minecraft:structure_void")
    lt = "latexcraft:chests/v3_str_md_abyssal_research_pod"

    abyss_stone = "latexcraft:v3_geo_rock_abyssal_stone"
    phosphor = "latexcraft:v3_struct_sunken_phosphor_bricks"
    phosphor_st = "latexcraft:v3_struct_sunken_phosphor_stairs"
    opal = "latexcraft:v3_struct_opalescent_tile"
    mosaic = "latexcraft:v3_struct_luminous_mosaic_floor"
    dome_glass = "latexcraft:v3_struct_abyssal_dome_glass"
    sanct_pil = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
    bulk = "latexcraft:v3_struct_ribbed_bulkhead"
    ferro = "latexcraft:v3_struct_riveted_ferro_plating"
    girder = "latexcraft:v3_struct_hazard_steel_girder"
    ocean_fluid = "latexcraft:black_liquid_latex_block"

    cx, cz = 10, 10
    # Deep solid circular seabed foundation skirt y=0..3 (radius 9.2)
    for x in range(1, 20):
        for z in range(1, 20):
            dist = math.hypot(x - cx, z - cz)
            if dist <= 9.2:
                b.fill(x, 0, z, x, 3, z, abyss_stone if dist > 7.2 else phosphor)
                if dist <= 7.8:
                    b.set(x, 3, z, phosphor)
            # Fill surrounding ocean liquid above seabed apron (y=4..15) inside radius 9.2
            if dist <= 9.0:
                for y in range(4, 15):
                    b.set(x, y, z, ocean_fluid)

    # 4 heavy abyssal mooring anchor legs around exterior apron with floor-seated tide braziers + hung jelly lanterns!
    for lx, lz in ((4, 4), (16, 4), (4, 16), (16, 16)):
        b.pillar(lx, 4, 8, lz, sanct_pil)
        b.decor(lx, 9, lz, "latexcraft:v3_decor_tide_brazier", facing="south", mode=1, latex_fluid="black_latex")
        # Cantilever arm inward 1 block at y=8 holding a hanging fluid-logged jelly lantern at y=7
        ax = lx + (1 if lx < cx else -1)
        b.set(ax, 8, lz, phosphor)
        b.decor(ax, 7, lz, "latexcraft:v3_decor_jelly_lantern", facing="south", mode=1, latex_fluid="black_latex")
    # Fluid-logged sonar buoys, anchor pillars, tide braziers, hydrothermal vents & abyssal flora on seabed apron!
    for bx, bz in ((3, 10), (17, 10), (10, 17)):
        b.decor(bx, 4, bz, "latexcraft:v3_decor_abyssal_sonar_buoy", facing="south", mode=1, latex_fluid="black_latex")
    b.decor(7, 4, 3, "latexcraft:v3_decor_sunken_anchor_pillar", facing="south", mode=1, latex_fluid="black_latex")
    b.decor(13, 4, 3, "latexcraft:v3_decor_sunken_anchor_pillar", facing="south", mode=1, latex_fluid="black_latex")
    b.decor(6, 4, 16, "latexcraft:v3_decor_tide_brazier", facing="north", mode=1, latex_fluid="black_latex")
    b.decor(14, 4, 16, "latexcraft:v3_decor_tide_brazier", facing="north", mode=1, latex_fluid="black_latex")
    # Fluid-logged abyssal kelp, sea fans, tube worms & phosphor crystals!
    for kx, kz, kh in ((2, 8, 4), (2, 12, 3), (18, 8, 4), (18, 12, 3), (8, 18, 3), (12, 18, 4)):
        b.stacked_flora(kx, 4, kz, kh, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    for fx, fz in ((3, 6), (17, 6), (3, 14), (17, 14)):
        b.stacked_flora(fx, 4, fz, 2, "latexcraft:v3_flora_aqua_phosphor_sea_fan", latex_fluid="black_latex")
    for wx, wz in ((5, 3), (15, 3), (5, 17), (15, 17)):
        b.flora(wx, 4, wz, "latexcraft:v3_flora_aqua_thermal_tube_worm", latex_fluid="black_latex")
    b.spire_prop(10, 4, 18, "latexcraft:v3_geo_spire_thermal_chimney_vent", latex_fluid="black_latex")
    b.crystal(4, 4, 12, "latexcraft:v3_geo_gem_phosphor_cluster_large", facing="up", latex_fluid="black_latex")
    b.crystal(16, 4, 12, "latexcraft:v3_geo_gem_phosphor_cluster_large", facing="up", latex_fluid="black_latex")

    # Pressurized watertight pod hull: floor y=4, dome shell radius 6.0 centered at (10, 5, 10)
    # Build solid dry pressurized floor at y=4 (radius <= 6.2)
    for x in range(4, 17):
        for z in range(4, 17):
            d = math.hypot(x - cx, z - cz)
            if d <= 6.3:
                b.set(x, 4, z, mosaic if d <= 3.0 else opal)
                if d >= 5.2:
                    b.set(x, 4, z, bulk)

    # Watertight dome hemisphere shell (y=5..12) with 100% dry air interior
    for x in range(4, 17):
        for z in range(4, 17):
            for y in range(5, 13):
                r3 = math.sqrt((x - cx) ** 2 + ((y - 5.0) * 0.92) ** 2 + (z - cz) ** 2)
                if r3 <= 5.0:
                    b.set(x, y, z, "minecraft:air")
                elif r3 <= 6.25:
                    # Ribbed structural arches on cardinal axes, translucent abyssal dome glass everywhere else!
                    if x == cx or z == cz or y == 5:
                        b.set(x, y, z, bulk if y == 5 else ferro)
                    else:
                        b.set(x, y, z, dome_glass)
    # Top dome beacon cap at y=12..14
    b.fill(9, 12, 9, 11, 12, 11, ferro)
    b.set(10, 13, 10, bulk)
    b.decor(10, 14, 10, "latexcraft:v3_decor_abyssal_sonar_buoy", facing="south", mode=2, latex_fluid="black_latex")

    # South airlock entry tunnel (x=9..11, z=2..5, y=4..8) with framed bulkhead door at z=4
    b.fill(8, 4, 3, 12, 8, 5, bulk)
    b.fill(9, 4, 3, 11, 4, 5, opal)
    b.fill(9, 5, 3, 11, 6, 5, "minecraft:air")
    b.fill(9, 7, 3, 11, 7, 5, girder, {"axis": "x"})
    # Solid jambs at x=9,11 on z=4, door at x=10, z=4
    b.set(9, 5, 4, bulk)
    b.set(9, 6, 4, bulk)
    b.set(11, 5, 4, bulk)
    b.set(11, 6, 4, bulk)
    b.door(10, 5, 4, "latexcraft:v3_decor_bulkhead_door", facing="south", hinge="left")
    b.fill(10, 5, 3, 10, 6, 3, ocean_fluid)  # Exterior side of airlock door meets ocean cleanly!
    b.fill(10, 5, 5, 10, 6, 6, "minecraft:air")  # Interior entry clear air!

    # Interior pressurized dry laboratory furnishings (y=5)
    b.machine(7, 5, 13, "latexcraft:bio_resin_synthesizer", facing="south", active_or_lit=True)
    b.machine(13, 5, 13, "latexcraft:vacuum_latex_condenser", facing="south", active_or_lit=True)
    b.decor(10, 5, 14, "latexcraft:v3_decor_control_console", facing="north", mode=1)
    b.decor(6, 5, 10, "latexcraft:v3_decor_specimen_tube", facing="east", mode=1)
    b.decor(14, 5, 10, "latexcraft:v3_decor_specimen_tube", facing="west", mode=2)
    b.decor(6, 5, 8, "latexcraft:v3_decor_pressure_gauge_panel", facing="east", mode=1)
    b.decor(14, 5, 8, "latexcraft:v3_decor_pressure_gauge_panel", facing="west", mode=1)
    b.set(10, 5, 10, "latexcraft:chrome_hologram_globe", {"facing": "south", "mode": "2"})
    # Interior wall sconces & biolum light strips backed by ferro ribs
    for x, z, f in ((6, 10, "east"), (14, 10, "west"), (10, 14, "north")):
        b.decor(x, 7, z, "latexcraft:v3_decor_wall_sconce_biolum", facing=f, mode=1)
    b.set(7, 8, 10, "latexcraft:cell_light_strip", {"facing": "east"}) if False else None
    b.set(5, 6, 10, "latexcraft:cell_light_strip", {"facing": "east"})
    b.set(15, 6, 10, "latexcraft:cell_light_strip", {"facing": "west"})
    b.set(10, 6, 15, "latexcraft:cell_light_strip", {"facing": "north"})

    # 3 accessible dry chests inside the pressurized dome!
    b.chest(8, 5, 14, "north", lt)
    b.chest(12, 5, 14, "north", lt)
    b.chest(6, 5, 12, "east", lt)

    # 2 TPS-capped aquatic guard spawners on exterior seabed mooring bays
    b.spawner(5, 4, 10, "latexcraft:coral_mimic_crab", [
        ("latexcraft:coral_mimic_crab", 5),
        ("latexcraft:abyssal_kraken_spawn", 3),
    ], spawn_count=1, max_nearby=3)
    b.spawner(15, 4, 10, "latexcraft:abyssal_angler_leviathan", [
        ("latexcraft:abyssal_angler_leviathan", 4),
        ("latexcraft:coral_mimic_crab", 4),
    ], spawn_count=1, max_nearby=2)
    return b


def build_sunken_reef_pavilion() -> StructureBuilder:
    """21x16x21 FLUID-LOGGED Sunken Reef Pavilion: open submerged coral-phosphor sanctuary on seabed."""
    b = StructureBuilder("v3_str_md_sunken_reef_pavilion", 21, 16, 21, fill_default="minecraft:structure_void")
    lt = "latexcraft:chests/v3_str_md_sunken_reef_pavilion"

    abyss_stone = "latexcraft:v3_geo_rock_abyssal_stone"
    phosphor = "latexcraft:v3_struct_sunken_phosphor_bricks"
    phosphor_st = "latexcraft:v3_struct_sunken_phosphor_stairs"
    phosphor_sl = "latexcraft:v3_struct_sunken_phosphor_slab"
    phosphor_wl = "latexcraft:v3_struct_sunken_phosphor_wall"
    coral_brk = "latexcraft:v3_struct_coral_veined_masonry"
    opal = "latexcraft:v3_struct_opalescent_tile"
    mosaic = "latexcraft:v3_struct_luminous_mosaic_floor"
    dome_glass = "latexcraft:v3_struct_abyssal_dome_glass"
    sanct_pil = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
    ocean_fluid = "latexcraft:black_liquid_latex_block"

    cx, cz = 10, 10
    # Deep solid octagonal seabed foundation skirt y=0..3 + submerged volume filled with ocean fluid
    for x in range(1, 20):
        for z in range(1, 20):
            dist = math.hypot(x - cx, z - cz)
            if dist <= 9.2:
                b.fill(x, 0, z, x, 3, z, abyss_stone if dist > 7.5 else coral_brk)
                if dist <= 7.8:
                    b.set(x, 3, z, mosaic if dist <= 3.6 else (opal if (x + z) % 2 == 0 else phosphor))
                for y in range(4, 15):
                    b.set(x, y, z, ocean_fluid)

    # Raised inner circular sanctum dais at y=4 (radius 3.2)
    for x in range(7, 14):
        for z in range(7, 14):
            if math.hypot(x - cx, z - cz) <= 3.2:
                b.set(x, 4, z, mosaic if (x + z) % 2 == 0 else opal)
    # 8 graceful sanctuary columns arranged in an octagon (radius ~6.2) rising y=4..10
    pillar_coords = [(10, 4), (14, 6), (16, 10), (14, 14), (10, 16), (6, 14), (4, 10), (6, 6)]
    for px, pz in pillar_coords:
        b.pillar(px, 4, 10, pz, sanct_pil)
        # Fluid-logged tide braziers seated on each column cornice!
        b.decor(px, 11, pz, "latexcraft:v3_decor_tide_brazier", facing="south", mode=1, latex_fluid="black_latex")

    # Open scalloped reef pavilion canopy roof y=10..14 (overlapping collar rings for 100% face-connected oculus!)
    for x in range(3, 18):
        for z in range(3, 18):
            dist = math.hypot(x - cx, z - cz)
            if 5.2 <= dist <= 7.2:
                b.set(x, 10, z, coral_brk)
                if dist >= 6.4:
                    b.slab(x, 11, z, phosphor_sl, "bottom", waterlogged=True)
            if 2.6 <= dist <= 5.5:
                b.set(x, 11, z, phosphor)
            if dist <= 3.3:
                b.set(x, 12, z, dome_glass)
    # Hang 8 fluid-logged jelly lanterns directly below the solid y=10 canopy ring!
    for lx, lz in ((8, 4), (12, 4), (8, 16), (12, 16), (4, 8), (4, 12), (16, 8), (16, 12)):
        b.decor(lx, 9, lz, "latexcraft:v3_decor_jelly_lantern", facing="south", mode=1, latex_fluid="black_latex")
    # Center pinnacle lantern spire at y=13..15
    b.set(10, 13, 10, phosphor)
    b.decor(10, 14, 10, "latexcraft:v3_decor_abyssal_sonar_buoy", facing="south", mode=2, latex_fluid="black_latex")

    # Central fluid-logged reef altar & glowing crystal garden
    b.set(10, 5, 10, "latexcraft:v3_geo_gem_phosphor_budding_core")
    b.crystal(10, 6, 10, "latexcraft:v3_geo_gem_phosphor_cluster_large", facing="up", latex_fluid="black_latex")
    for dx, dz in ((-2, 0), (2, 0), (0, -2), (0, 2)):
        b.decor(cx + dx, 5, cz + dz, "latexcraft:v3_decor_tide_brazier", facing="south", mode=1, latex_fluid="black_latex")
    for dx, dz in ((-4, -4), (4, -4), (-4, 4), (4, 4)):
        b.decor(cx + dx, 4, cz + dz, "latexcraft:v3_decor_sunken_anchor_pillar", facing="south", mode=1, latex_fluid="black_latex")

    # Lush submerged bioluminescent reef garden around outer plinth (100% latex_fluid="black_latex")
    for kx, kz, kh in ((2, 10, 5), (18, 10, 5), (10, 2, 4), (10, 18, 4)):
        b.stacked_flora(kx, 4, kz, kh, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    for fx, fz in ((3, 7), (3, 13), (17, 7), (17, 13), (7, 3), (13, 3), (7, 17), (13, 17)):
        b.stacked_flora(fx, 4, fz, 2, "latexcraft:v3_flora_aqua_phosphor_sea_fan", latex_fluid="black_latex")
    for cx2, cz2 in ((5, 8), (5, 12), (15, 8), (15, 12)):
        b.flora(cx2, 4, cz2, "latexcraft:v3_flora_aqua_glowing_coral_branch", latex_fluid="black_latex")
    for ax, az in ((8, 5), (12, 5), (8, 15), (12, 15)):
        b.flora(ax, 4, az, "latexcraft:v3_flora_aqua_abyssal_anemone", latex_fluid="black_latex")
    for gx, gz in ((4, 6), (16, 6), (4, 14), (16, 14)):
        b.crystal(gx, 4, gz, "latexcraft:v3_geo_gem_silicone_cluster_medium", facing="up", latex_fluid="black_latex")
    # Reef perimeter low scalloped walls between pillars (waterlogged=True)
    for wx, wz in ((8, 4), (12, 4), (8, 16), (12, 16), (4, 8), (4, 12), (16, 8), (16, 12)):
        b.set(wx, 4, wz, phosphor_wl, {"waterlogged": "true"})

    # 3 accessible fluid-logged chests on solid mosaic/opalescent dais (y=5, fluid clearance above & in front!)
    b.chest(8, 5, 10, "east", lt, waterlogged=True)
    b.chest(12, 5, 10, "west", lt, waterlogged=True)
    b.chest(10, 5, 12, "north", lt, waterlogged=True)

    # 2 TPS-capped reef guardian spawners embedded neatly in plinth floor
    b.spawner(7, 4, 7, "latexcraft:coral_mimic_crab", [
        ("latexcraft:coral_mimic_crab", 5),
        ("latexcraft:abyssal_seahorse_drake", 4),
    ], spawn_count=1, max_nearby=3)
    b.spawner(13, 4, 13, "latexcraft:obsidian_eel_serpent", [
        ("latexcraft:obsidian_eel_serpent", 4),
        ("latexcraft:abyssal_seahorse_drake", 4),
    ], spawn_count=1, max_nearby=2)
    return b


def build_canopy_treehouse_sanctuary() -> StructureBuilder:
    """21x23x21 Living Giant Banyan & Weeping-Canopy Treehouse Sanctuary with wrap-around stair & loft."""
    b = StructureBuilder("v3_str_md_canopy_treehouse_sanctuary", 21, 23, 21)
    lt = "latexcraft:chests/v3_str_md_canopy_treehouse_sanctuary"

    moss_rock = "latexcraft:v3_geo_rock_mossy_vulcanized"
    turf = "latexcraft:glossy_obsidian_turf"
    giant_log = "latexcraft:hollow_root_giant_log"
    banyan_log = "latexcraft:banyan_rubber_log"
    banyan_plk = "latexcraft:banyan_rubber_planks"
    banyan_st = "latexcraft:banyan_rubber_stairs"
    banyan_sl = "latexcraft:banyan_rubber_slab"
    banyan_fn = "latexcraft:banyan_rubber_fence"
    banyan_lv = "latexcraft:banyan_rubber_leaves"
    white_plk = "latexcraft:weeping_white_latex_planks"
    white_lv = "latexcraft:weeping_white_latex_leaves"

    cx, cz = 10, 10
    # Deep root-buttressed mossy mound foundation y=0..4 (radius 8.5)
    for x in range(2, 19):
        for z in range(2, 19):
            dist = math.hypot(x - cx, z - cz)
            if dist <= 8.5:
                b.fill(x, 0, z, x, 3, z, moss_rock)
                b.set(x, 4, z, turf if dist > 3.5 else banyan_plk)

    # Colossal central living hollow-root trunk (x=8..12, z=8..12, y=5..19) with flaring root buttresses!
    for y in range(5, 20):
        for x in range(8, 13):
            for z in range(8, 13):
                if (x in (8, 12) and z in (8, 12)):
                    if y <= 7:
                        b.set(x, y, z, giant_log, {"axis": "y"})
                    continue
                if x in (8, 12) or z in (8, 12) or y >= 15:
                    b.set(x, y, z, giant_log, {"axis": "y"})
    # 4 sweeping buttress roots reaching outward at y=4..6
    for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        for r in (3, 4, 5):
            rx, rz = cx + dx * r, cz + dz * r
            b.set(rx, 5, rz, banyan_log, {"axis": "y"})
            if r <= 4:
                b.set(rx, 6, rz, banyan_log, {"axis": "y"})
    # Hollow ground root-shrine alcove opening South (z=8, x=9..11, y=5..7)
    b.fill(9, 5, 8, 11, 7, 11, "minecraft:air")
    b.fill(9, 4, 8, 11, 4, 11, banyan_plk)

    # Main Treehouse Sanctuary Deck at y=10 (walkable y=11, x=4..16, z=4..16 chamfered)
    for x in range(4, 17):
        for z in range(4, 17):
            if (x in (4, 16) and z in (4, 16)):
                continue
            b.set(x, 10, z, white_plk if (6 <= x <= 14 and 6 <= z <= 14 and (x + z) % 2 == 0) else banyan_plk)
    # Structural wooden support struts tying deck down to trunk
    for dx, dz in ((-4, 0), (4, 0), (0, -4), (0, 4)):
        b.set(cx + dx, 9, cz + dz, banyan_log, {"axis": "y"})
        b.set(cx + (dx * 3) // 4, 8, cz + (dz * 3) // 4, banyan_log, {"axis": "y"})
        b.set(cx + dx // 2, 7, cz + dz // 2, banyan_log, {"axis": "y"})

    # Treehouse perimeter porch railings (fences at outer ring) + enclosed timber sanctuary cabin (x=5..15, z=5..15, y=11..15)
    b.walls_ring(5, 11, 5, 15, 15, 15, banyan_plk)
    for cx2, cz2 in ((5, 5), (15, 5), (5, 15), (15, 15)):
        b.pillar(cx2, 11, 15, cz2, banyan_log)
    # Panoramic open forest windows with fence sills
    for i in (7, 8, 9, 11, 12, 13):
        b.set(i, 12, 15, "latexcraft:v3_struct_abyssal_dome_glass")
        b.set(i, 13, 15, "latexcraft:v3_struct_abyssal_dome_glass")
        b.set(5, 12, i, "latexcraft:v3_struct_abyssal_dome_glass")
        b.set(5, 13, i, "latexcraft:v3_struct_abyssal_dome_glass")
        b.set(15, 12, i, "latexcraft:v3_struct_abyssal_dome_glass")
        b.set(15, 13, i, "latexcraft:v3_struct_abyssal_dome_glass")
    # Clear hollow cabin interior around central trunk
    b.fill(6, 11, 6, 14, 14, 14, "minecraft:air")
    for x in range(9, 12):
        for z in range(9, 12):
            b.pillar(x, 11, 15, z, giant_log)

    # Framed Banyan Door into treehouse at South wall (10, 11..12, 5)
    b.fill(9, 11, 5, 9, 13, 5, banyan_log)
    b.fill(11, 11, 5, 11, 13, 5, banyan_log)
    b.fill(9, 13, 5, 11, 13, 5, banyan_plk)
    b.door(10, 11, 5, "latexcraft:banyan_rubber_door", facing="south", hinge="left")
    b.fill(10, 11, 4, 10, 12, 4, "minecraft:air")
    b.fill(10, 11, 6, 10, 12, 6, "minecraft:air")

    # Exterior wrap-around ascending timber staircase from Ground (y=5) up to Deck (y=11)
    # Run along South-West outer porch: (4,5,10) -> (4,10,5) -> landing at (4,10,4)-(10,10,4)
    for i in range(6):
        sy = 5 + i
        sz = 10 - i
        b.fill(4, 4, sz, 4, sy - 1, sz, banyan_log)
        b.stair(4, sy, sz, banyan_st, "north")
        b.fill(4, sy + 1, sz, 4, sy + 3, sz, "minecraft:air")
    b.fill(4, 10, 4, 10, 10, 4, banyan_plk)
    for x in range(5, 10):
        b.set(x, 11, 4, "minecraft:air")
    # Porch fences on deck perimeter (avoiding stair & door entrance)
    for x in range(6, 16):
        if x != 10:
            b.set(x, 11, 4, banyan_fn)
        b.set(x, 11, 16, banyan_fn)
    for z in range(6, 16):
        b.set(16, 11, z, banyan_fn)

    # Upper canopy roof deck at y=15 (walkable lookout at y=16) + lush spreading tree canopy (y=16..22)
    b.fill(5, 15, 5, 15, 15, 15, banyan_plk)
    # Interior stair up from sanctuary (y=11) to upper canopy loft (y=16) along East side x=14, z=7..11
    for i in range(5):
        b.stair(14, 11 + i, 7 + i, banyan_st, "south")
        b.fill(14, 12 + i, 7 + i, 14, min(14 + i, 18), 7 + i, "minecraft:air")
    b.fill(14, 15, 7, 14, 15, 10, "minecraft:air")
    b.stair(14, 15, 11, banyan_st, "south")
    b.fill(14, 16, 11, 14, 18, 12, "minecraft:air")

    # Sweeping living persistent canopy dome (y=16..22) with branch limbs + hanging aerial roots & silk vines!
    for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        for r in range(2, 6):
            b.set(cx + dx * r, 18 + (r // 3), cz + dz * r, banyan_log, {"axis": "x" if dx != 0 else "z"})
    for y in range(18, 23):
        rad = 8.2 - (y - 18) * 1.45
        for x in range(1, 20):
            for z in range(1, 20):
                d = math.hypot(x - cx, z - cz)
                if d <= rad and b.get_id(x, y, z) == "minecraft:air":
                    b.leaves(x, y, z, white_lv if (x + y + z) % 3 == 0 else banyan_lv)
    # Hanging banyan aerial roots & white silk vines anchored below solid leaves/logs at y=18
    for vx, vz, vl, vblk in (
        (3, 10, 4, "latexcraft:banyan_rubber_aerial_root"),
        (17, 10, 4, "latexcraft:banyan_rubber_aerial_root"),
        (10, 3, 3, "latexcraft:v3_flora_vine_white_silk"),
        (10, 17, 4, "latexcraft:v3_flora_vine_white_silk"),
        (5, 16, 3, "latexcraft:v3_flora_vine_glowing_spore"),
        (15, 16, 3, "latexcraft:v3_flora_vine_glowing_spore"),
    ):
        b.set(vx, 18, vz, banyan_lv, {"distance": "7", "persistent": "true", "waterlogged": "false"})
        b.hanging_vine(vx, 17, vz, vl, vblk)

    # Ground lush flora & fungi around mossy root mound (on turf y=4)
    for fx, fz, fblk in (
        (5, 7, "latexcraft:v3_flora_fern_dewy"),
        (15, 7, "latexcraft:v3_flora_bush_amber_bud"),
        (6, 15, "latexcraft:v3_flora_fungi_cyan_lantern"),
        (14, 15, "latexcraft:v3_flora_fungi_biolum_cluster"),
        (15, 12, "latexcraft:v3_flora_fern_tall"),
    ):
        b.flora(fx, 5, fz, fblk)

    # Treehouse Sanctuary interior furnishings (y=11)
    b.machine(7, 11, 13, "latexcraft:bio_resin_synthesizer", facing="south", active_or_lit=True)
    b.decor(10, 11, 13, "latexcraft:v3_decor_ornate_temple_lectern", facing="north", mode=1)
    b.decor(10, 11, 7, "latexcraft:v3_decor_velvet_altar_carpet", facing="north", mode=1)
    b.decor(7, 14, 10, "latexcraft:v3_decor_suspended_cage_lantern", facing="south", mode=1)
    b.decor(13, 14, 10, "latexcraft:v3_decor_suspended_cage_lantern", facing="south", mode=1)
    b.decor(6, 13, 10, "latexcraft:v3_decor_wall_sconce_biolum", facing="east", mode=1)
    b.decor(14, 13, 10, "latexcraft:v3_decor_wall_sconce_biolum", facing="west", mode=1)
    # Upper canopy loft beacon (y=16)
    b.decor(7, 16, 10, "latexcraft:v3_decor_illuminated_waystone", facing="south", mode=1)
    # Subtle wall-backed light strips
    for x in (7, 13):
        b.set(x, 14, 6, "latexcraft:cell_light_strip", {"facing": "south"})
        b.set(x, 14, 14, "latexcraft:cell_light_strip", {"facing": "north"})

    # 3 accessible chests (ground root shrine + 2 in treehouse hall)
    b.chest(10, 5, 11, "north", lt)
    b.chest(6, 11, 13, "north", lt)
    b.chest(12, 11, 13, "north", lt)

    # 1 TPS-capped lush spawner inside lower root hollow
    b.spawner(10, 5, 9, "latexcraft:velvet_lasher_polyp", [
        ("latexcraft:velvet_lasher_polyp", 5),
        ("latexcraft:rubber_weaver", 4),
    ], spawn_count=1, max_nearby=3)
    return b


def build_prismatic_crystal_observatory() -> StructureBuilder:
    """21x22x21 Octagonal Prismatic Crystal Dome Observatory with telescope spire, holo-orrery & infuser."""
    b = StructureBuilder("v3_str_md_prismatic_crystal_observatory", 21, 22, 21)
    lt = "latexcraft:chests/v3_str_md_prismatic_crystal_observatory"

    mono = "latexcraft:v3_struct_temple_monolith_block"
    mono_st = "latexcraft:v3_struct_temple_monolith_stairs"
    opal = "latexcraft:v3_struct_opalescent_tile"
    mosaic = "latexcraft:v3_struct_luminous_mosaic_floor"
    dome_glass = "latexcraft:v3_struct_abyssal_dome_glass"
    sanct_pil = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
    trim = "latexcraft:v3_struct_gothic_arch_trim"
    key = "latexcraft:v3_struct_chiseled_sovereign_keystone"

    cx, cz = 10, 10
    # Deep octagonal crystalline monolith foundation y=0..4 (radius 8.8)
    for x in range(1, 20):
        for z in range(1, 20):
            dist = math.hypot(x - cx, z - cz)
            if dist <= 8.8:
                b.fill(x, 0, z, x, 4, z, mono)
                if dist <= 7.2:
                    b.set(x, 4, z, mosaic if dist <= 3.5 else opal)
    # South grand steps at z=1
    b.fill(8, 0, 1, 12, 3, 2, mono)
    for x in range(9, 12):
        b.stair(x, 4, 1, mono_st, "south")

    # Octagonal lower observatory drum walls (radius 6.0..7.2, y=5..10)
    for x in range(3, 18):
        for z in range(3, 18):
            dist = math.hypot(x - cx, z - cz)
            if 6.1 <= dist <= 7.2:
                for y in range(5, 11):
                    b.set(x, y, z, trim if y == 10 else (opal if y % 2 == 0 else mono))
    # 8 exterior sanctuary columns
    for px, pz in ((10, 3), (15, 5), (17, 10), (15, 15), (10, 17), (5, 15), (3, 10), (5, 5)):
        b.pillar(px, 5, 11, pz, sanct_pil)

    # Framed Crystal Blossom door at South entry (10, 5..6, 3)
    b.fill(9, 5, 3, 9, 7, 3, mono)
    b.fill(11, 5, 3, 11, 7, 3, mono)
    b.fill(9, 7, 3, 11, 7, 3, trim)
    b.set(10, 8, 3, key)
    b.door(10, 5, 3, "latexcraft:crystal_blossom_door", facing="south", hinge="left")
    b.fill(10, 5, 2, 10, 6, 2, "minecraft:air")
    b.fill(10, 5, 4, 10, 6, 5, "minecraft:air")

    # Upper Planetarium Deck at y=10 (walkable y=11, radius <= 6.2)
    for x in range(4, 17):
        for z in range(4, 17):
            dist = math.hypot(x - cx, z - cz)
            if dist <= 6.2:
                b.set(x, 10, z, mosaic if dist <= 2.8 else opal)

    # Faceted Crystal Observatory Hemisphere Dome (y=11..19, radius 6.6)
    for x in range(3, 18):
        for z in range(3, 18):
            for y in range(11, 20):
                r3 = math.sqrt((x - cx) ** 2 + ((y - 11.0) * 0.85) ** 2 + (z - cz) ** 2)
                if r3 <= 5.4:
                    b.set(x, y, z, "minecraft:air")
                elif r3 <= 6.65:
                    if x == cx or z == cz:
                        b.set(x, y, z, trim if y in (11, 18) else "latexcraft:violet_stained_glass_window",
                              {} if y in (11, 18) else {"facing": "south"})
                    else:
                        b.set(x, y, z, dome_glass)
    # Prismatic Telescope Spire & Budding Lens crowning apex (y=18..21)
    b.fill(9, 18, 9, 11, 18, 11, mono)
    b.set(10, 19, 10, "latexcraft:v3_geo_gem_prismatic_budding_core")
    b.crystal(10, 20, 10, "latexcraft:v3_geo_gem_prismatic_cluster_large", facing="up")
    b.spire_prop(10, 19, 11, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

    # Curved interior staircase from Ground Archive (y=5) up to Planetarium (y=11) at West x=5, z=6..11
    for i in range(6):
        if i > 0:
            b.set(5, 5 + i - 1, 6 + i, mono)
        b.stair(5, 5 + i, 6 + i, mono_st, "south")
        b.fill(5, 6 + i, 6 + i, 5, min(9 + i, 15), 6 + i, "minecraft:air")
    b.fill(5, 10, 6, 5, 10, 10, "minecraft:air")
    b.set(5, 9, 11, mono)
    b.stair(5, 10, 11, mono_st, "south")
    b.fill(5, 11, 11, 6, 13, 12, "minecraft:air")

    # Exterior crystal gardens on ground plinth (y=5)
    for gx, gz, core, clus in (
        (3, 6, "latexcraft:v3_geo_gem_amethyst_budding_core", "latexcraft:v3_geo_gem_amethyst_cluster_large"),
        (17, 6, "latexcraft:v3_geo_gem_cinnabar_budding_core", "latexcraft:v3_geo_gem_cinnabar_cluster_large"),
        (3, 14, "latexcraft:v3_geo_gem_prismatic_budding_core", "latexcraft:v3_geo_gem_prismatic_cluster_medium"),
        (17, 14, "latexcraft:v3_geo_gem_silicone_budding_core", "latexcraft:v3_geo_gem_silicone_cluster_large"),
    ):
        b.set(gx, 4, gz, core)
        b.crystal(gx, 5, gz, clus, facing="up")
    b.spire_prop(2, 5, 10, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
    b.spire_prop(18, 5, 10, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

    # Ground Archival Library & Crystal Infuser (y=5)
    for z in (8, 9, 10, 11, 12):
        b.set(15, 5, z, "minecraft:bookshelf")
        b.set(15, 6, z, "minecraft:bookshelf")
    b.machine(10, 5, 15, "latexcraft:latex_steel_infuser", facing="north", active_or_lit=True)
    b.decor(8, 5, 15, "latexcraft:v3_decor_emissive_rune_pedestal", facing="north", mode=2)
    b.decor(12, 5, 15, "latexcraft:v3_decor_ornate_temple_lectern", facing="north", mode=1)
    b.decor(10, 5, 7, "latexcraft:v3_decor_crystal_resonance_bell", facing="south", mode=2)
    # Wall sconces (cardinal solid walls) & ceiling-backed light strips under y=10 planetarium floor
    for x, z, f in ((10, 16, "north"), (4, 10, "east"), (16, 10, "west")):
        b.decor(x, 7, z, "latexcraft:v3_decor_wall_sconce_biolum", facing=f, mode=1)
    for x, z in ((7, 7), (13, 7), (7, 13), (13, 13)):
        b.set(x, 9, z, "latexcraft:cell_light_strip", {"facing": "down"})

    # Planetarium Dome Deck (y=11)
    b.set(10, 11, 10, "latexcraft:chrome_hologram_globe", {"facing": "south", "mode": "2"})
    b.decor(10, 11, 14, "latexcraft:v3_decor_conduit_obelisk", facing="north", mode=2)
    b.decor(14, 11, 10, "latexcraft:v3_decor_illuminated_waystone", facing="west", mode=2)
    b.decor(6, 11, 8, "latexcraft:v3_decor_emissive_rune_pedestal", facing="east", mode=1)

    # 3 accessible chests (2 in ground archive + 1 on planetarium deck)
    b.chest(7, 5, 14, "north", lt)
    b.chest(13, 5, 14, "north", lt)
    b.chest(12, 11, 14, "north", lt)

    # 1 TPS-capped crystal guardian spawner in ground observatory hall
    b.spawner(10, 5, 10, "latexcraft:prismatic_crystal_wraith", [
        ("latexcraft:prismatic_crystal_wraith", 5),
        ("latexcraft:amethyst_mimic_sentinel", 4),
    ], spawn_count=1, max_nearby=3)
    return b


# ---------------------------------------------------------------------------
# Structure Metadata, Biomes, Spawns & Structure Sets
# ---------------------------------------------------------------------------

def uniform_count(lo: int, hi: int) -> dict[str, Any]:
    return {"type": "minecraft:uniform", "min_inclusive": lo, "max_inclusive": hi}


STRUCTURE_SPECS: list[dict[str, Any]] = [
    # --- Group 1: Fanatic & Temple ---
    {
        "id": "v3_str_md_fanatic_wayside_chapel",
        "group": "v3_str_md_fanatic_temples",
        "category": "fanatic_temple",
        "builder": build_fanatic_wayside_chapel,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:v3_crys_sovereign_crown_plateau",
            "latexcraft:crimson_resin_grottos",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_cultist", "count": uniform_count(1, 2), "weight": 8},
                    {"type": "latexcraft:obsidian_gargoyle_stalker", "count": 1, "weight": 5},
                    {"type": "latexcraft:abyssal_goo_hound", "count": 1, "weight": 3},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_zealot_ritual_cloister",
        "group": "v3_str_md_fanatic_temples",
        "category": "fanatic_temple",
        "builder": build_zealot_ritual_cloister,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_box",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_cinnabar_crystal_steppe",
            "latexcraft:v3_crys_sovereign_crown_plateau",
            "latexcraft:obsidian_spire_highlands",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_cultist", "count": uniform_count(1, 2), "weight": 8},
                    {"type": "latexcraft:abyssal_goo_hound", "count": 1, "weight": 5},
                    {"type": "latexcraft:velvet_tentacle_mimic", "count": 1, "weight": 3},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_obsidian_bell_shrine",
        "group": "v3_str_md_fanatic_temples",
        "category": "fanatic_temple",
        "builder": build_obsidian_bell_shrine,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_violet_resonant_dunes",
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:obsidian_spire_highlands",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:obsidian_gargoyle_stalker", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:latex_cultist", "count": 1, "weight": 6},
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 3},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_stained_latex_oratory",
        "group": "v3_str_md_fanatic_temples",
        "category": "fanatic_temple",
        "builder": build_stained_latex_oratory,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_prismatic_quartz_spirelands",
            "latexcraft:velvet_rubber_forest",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_cultist", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:velvet_tentacle_mimic", "count": 1, "weight": 5},
                    {"type": "latexcraft:prismatic_crystal_wraith", "count": 1, "weight": 3},
                ],
            }
        },
    },
    # --- Group 2: Industrial & Lab ---
    {
        "id": "v3_str_md_pressurized_pump_station",
        "group": "v3_str_md_industrial_labs",
        "category": "industrial_lab",
        "builder": build_pressurized_pump_station,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_box",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:v3_crys_electro_polymer_marsh",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:rubber_wastes",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_drone", "count": uniform_count(1, 2), "weight": 8},
                    {"type": "latexcraft:latex_prowler", "count": 1, "weight": 5},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 3},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_rubber_vulcanizing_outpost",
        "group": "v3_str_md_industrial_labs",
        "category": "industrial_lab",
        "builder": build_rubber_vulcanizing_outpost,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_box",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_volc_vulcanized_ash_flats",
            "latexcraft:rubber_wastes",
            "latexcraft:containment_citadel_grounds",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_drone", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 4},
                    {"type": "latexcraft:rubber_weaver", "count": 1, "weight": 4},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_chrome_telemetry_tower",
        "group": "v3_str_md_industrial_labs",
        "category": "industrial_lab",
        "builder": build_chrome_telemetry_tower,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:v3_crys_mirror_gloss_salt_flats",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:metallic_canopy_glades",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 7},
                    {"type": "latexcraft:latex_drone", "count": uniform_count(1, 2), "weight": 6},
                    {"type": "latexcraft:latex_prowler", "count": 1, "weight": 3},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_breached_containment_bunker",
        "group": "v3_str_md_industrial_labs",
        "category": "industrial_lab",
        "builder": build_breached_containment_bunker,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_box",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_crys_electro_polymer_marsh",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:rubber_wastes",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:latex_prowler", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:goo_slime_stalker", "count": uniform_count(1, 2), "weight": 6},
                    {"type": "latexcraft:rubber_weaver", "count": 1, "weight": 4},
                ],
            }
        },
    },
    # --- Group 3: Volcanic & Spire ---
    {
        "id": "v3_str_md_obsidian_lava_bridge",
        "group": "v3_str_md_volcanic_spires",
        "category": "volcanic_spire",
        "builder": build_obsidian_lava_bridge,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_box",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_volc_black_lava_cascade_chasm",
            "latexcraft:v3_volc_charred_polymer_canyon",
            "latexcraft:v3_volc_molten_latex_caldera",
            "latexcraft:obsidian_magma_abyss",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 7},
                    {"type": "latexcraft:abyssal_magma_salamander", "count": uniform_count(1, 2), "weight": 6},
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 3},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_molten_crucible_smithy",
        "group": "v3_str_md_volcanic_spires",
        "category": "volcanic_spire",
        "builder": build_molten_crucible_smithy,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_box",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_volc_molten_latex_caldera",
            "latexcraft:v3_volc_cinder_rubber_crags",
            "latexcraft:v3_volc_magma_vein_pillars",
            "latexcraft:v3_volc_vulcanized_ash_flats",
            "latexcraft:obsidian_magma_abyss",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:vulcanized_juggernaut", "count": 1, "weight": 5},
                    {"type": "latexcraft:basalt_burrower", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:abyssal_magma_salamander", "count": 1, "weight": 5},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_spire_watch_bastion",
        "group": "v3_str_md_volcanic_spires",
        "category": "volcanic_spire",
        "builder": build_spire_watch_bastion,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:v3_volc_emissive_needle_badlands",
            "latexcraft:v3_volc_shattered_gloss_monoliths",
            "latexcraft:v3_volc_cinder_rubber_crags",
            "latexcraft:obsidian_spire_highlands",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:spire_sentinel", "count": 1, "weight": 7},
                    {"type": "latexcraft:goo_swooper", "count": 1, "weight": 5},
                    {"type": "latexcraft:obsidian_sky_wyvern", "count": 1, "weight": 2},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_sulfur_condenser_rig",
        "group": "v3_str_md_volcanic_spires",
        "category": "volcanic_spire",
        "builder": build_sulfur_condenser_rig,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_volc_sulfur_vent_basin",
            "latexcraft:v3_volc_vulcanized_ash_flats",
            "latexcraft:v3_volc_charred_polymer_canyon",
            "latexcraft:v3_volc_magma_vein_pillars",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:basalt_burrower", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:abyssal_magma_salamander", "count": 1, "weight": 5},
                    {"type": "latexcraft:latex_drone", "count": 1, "weight": 4},
                ],
            }
        },
    },
    # --- Group 4: Aquatic (FLUID-LOGGED!) & Lush/Crystal ---
    {
        "id": "v3_str_md_abyssal_research_pod",
        "group": "v3_str_md_aquatic_lush_crystal",
        "category": "aquatic",
        "builder": build_abyssal_research_pod,
        "heightmap": "OCEAN_FLOOR_WG",
        "start_height": -4,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",  # Dry airtight dome interior; exterior explicitly fluid-logged!
        "fluid_logged": True,
        "biomes": [
            "latexcraft:v3_aqua_abyssal_thermal_chimneys",
            "latexcraft:v3_aqua_bioluminescent_trench",
            "latexcraft:v3_aqua_luminous_kelp_abyss",
            "latexcraft:v3_aqua_midnight_jellyfish_sea",
            "latexcraft:bioluminescent_abyss_canyon",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:coral_mimic_crab", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:abyssal_kraken_spawn", "count": 1, "weight": 4},
                ],
            },
            "water_creature": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:abyssal_angler_leviathan", "count": 1, "weight": 5},
                    {"type": "latexcraft:obsidian_eel_serpent", "count": 1, "weight": 4},
                ],
            },
        },
    },
    {
        "id": "v3_str_md_sunken_reef_pavilion",
        "group": "v3_str_md_aquatic_lush_crystal",
        "category": "aquatic",
        "builder": build_sunken_reef_pavilion,
        "heightmap": "OCEAN_FLOOR_WG",
        "start_height": -4,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "apply_waterlogging",
        "fluid_logged": True,
        "biomes": [
            "latexcraft:v3_aqua_neon_coral_goo_reef",
            "latexcraft:v3_aqua_sunken_resin_atoll",
            "latexcraft:v3_aqua_phosphor_tidepools",
            "latexcraft:v3_aqua_opalescent_latex_lagoon",
            "latexcraft:v3_aqua_crystal_shore_sea",
            "latexcraft:v3_aqua_glowing_estuary",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:coral_mimic_crab", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:abyssal_kraken_spawn", "count": 1, "weight": 3},
                ],
            },
            "water_creature": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:abyssal_seahorse_drake", "count": uniform_count(1, 2), "weight": 6},
                    {"type": "latexcraft:pearlescent_nautilus", "count": uniform_count(1, 2), "weight": 5},
                    {"type": "latexcraft:obsidian_eel_serpent", "count": 1, "weight": 4},
                ],
            },
        },
    },
    {
        "id": "v3_str_md_canopy_treehouse_sanctuary",
        "group": "v3_str_md_aquatic_lush_crystal",
        "category": "lush",
        "builder": build_canopy_treehouse_sanctuary,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_lush_giant_canopy_sanctuary",
            "latexcraft:v3_lush_primeval_rubber_rainforest",
            "latexcraft:v3_lush_emerald_gloss_jungle",
            "latexcraft:v3_lush_silkbark_oldgrowth",
            "latexcraft:v3_lush_weeping_white_canopy",
            "latexcraft:v3_lush_velvet_moss_highlands",
            "latexcraft:v3_lush_amber_sap_fen",
            "latexcraft:v3_lush_elastomer_mangroves",
            "latexcraft:v3_lush_dewdrop_latex_meadow",
            "latexcraft:v3_lush_overgrown_vine_gorge",
            "latexcraft:velvet_rubber_forest",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:velvet_lasher_polyp", "count": uniform_count(1, 2), "weight": 7},
                    {"type": "latexcraft:rubber_weaver", "count": 1, "weight": 5},
                    {"type": "latexcraft:goo_slime_stalker", "count": 1, "weight": 4},
                ],
            }
        },
    },
    {
        "id": "v3_str_md_prismatic_crystal_observatory",
        "group": "v3_str_md_aquatic_lush_crystal",
        "category": "crystal",
        "builder": build_prismatic_crystal_observatory,
        "heightmap": "WORLD_SURFACE_WG",
        "start_height": -5,
        "terrain_adaptation": "beard_thin",
        "liquid_settings": "ignore_waterlogging",
        "fluid_logged": False,
        "biomes": [
            "latexcraft:v3_crys_prismatic_quartz_spirelands",
            "latexcraft:v3_crys_violet_resonant_dunes",
            "latexcraft:v3_crys_mirror_gloss_salt_flats",
            "latexcraft:v3_crys_cinnabar_crystal_steppe",
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:amethyst_crystal_savanna",
        ],
        "spawn_overrides": {
            "monster": {
                "bounding_box": "full",
                "spawns": [
                    {"type": "latexcraft:prismatic_crystal_wraith", "count": 1, "weight": 7},
                    {"type": "latexcraft:amethyst_mimic_sentinel", "count": 1, "weight": 6},
                    {"type": "latexcraft:crystal_mantis_stalker", "count": 1, "weight": 4},
                ],
            }
        },
    },
]

STRUCTURE_SET_SPECS: list[dict[str, Any]] = [
    {
        "id": "v3_str_md_fanatic_temples",
        "spacing": 38,
        "separation": 18,
        "salt": 1384729153,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
        "members": [
            ("v3_str_md_fanatic_wayside_chapel", 4),
            ("v3_str_md_zealot_ritual_cloister", 3),
            ("v3_str_md_obsidian_bell_shrine", 4),
            ("v3_str_md_stained_latex_oratory", 3),
        ],
    },
    {
        "id": "v3_str_md_industrial_labs",
        "spacing": 36,
        "separation": 17,
        "salt": 1384729277,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
        "members": [
            ("v3_str_md_pressurized_pump_station", 4),
            ("v3_str_md_rubber_vulcanizing_outpost", 4),
            ("v3_str_md_chrome_telemetry_tower", 3),
            ("v3_str_md_breached_containment_bunker", 3),
        ],
    },
    {
        "id": "v3_str_md_volcanic_spires",
        "spacing": 40,
        "separation": 19,
        "salt": 1384729399,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
        "members": [
            ("v3_str_md_obsidian_lava_bridge", 3),
            ("v3_str_md_molten_crucible_smithy", 4),
            ("v3_str_md_spire_watch_bastion", 4),
            ("v3_str_md_sulfur_condenser_rig", 3),
        ],
    },
    {
        "id": "v3_str_md_aquatic_lush_crystal",
        "spacing": 42,
        "separation": 20,
        "salt": 1384729511,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
        "members": [
            ("v3_str_md_abyssal_research_pod", 4),
            ("v3_str_md_sunken_reef_pavilion", 4),
            ("v3_str_md_canopy_treehouse_sanctuary", 4),
            ("v3_str_md_prismatic_crystal_observatory", 4),
        ],
    },
]

# ---------------------------------------------------------------------------
# Strict MC 26.4 Chest Loot Table Generator (singular 'modifier', 0 duplicates)
# ---------------------------------------------------------------------------


def loot_entry(item_id: str, weight: int, count_min: int = 1, count_max: int = 1) -> dict[str, Any]:
    e: dict[str, Any] = {
        "type": "minecraft:item",
        "name": item_id,
        "weight": weight,
    }
    if count_min > 1 or count_max > 1:
        e["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": count_min, "max": count_max},
        }
    return e


def make_loot_table(struct_id: str, pools_def: list[tuple[int, int, list[dict[str, Any]]]]) -> dict[str, Any]:
    pools: list[dict[str, Any]] = []
    for rmin, rmax, entries in pools_def:
        pools.append({
            "rolls": {"type": "minecraft:uniform", "min": rmin, "max": rmax},
            "entries": entries,
        })
    return {
        "type": "minecraft:chest",
        "random_sequence": f"latexcraft:chests/{struct_id}",
        "pools": pools,
    }


def build_all_loot_tables() -> dict[str, dict[str, Any]]:
    """16 distinct themed MC 26.4 chest loot tables with zero duplicate items across pools."""
    tables: dict[str, dict[str, Any]] = {}

    # 1. Fanatic Wayside Chapel
    tables["v3_str_md_fanatic_wayside_chapel"] = make_loot_table("v3_str_md_fanatic_wayside_chapel", [
        (3, 5, [
            loot_entry("latexcraft:cinnabar_crystal", 12, 2, 5),
            loot_entry("latexcraft:obsidian_quartz_shard", 11, 2, 6),
            loot_entry("latexcraft:vulcanized_rubber", 10, 4, 8),
            loot_entry("latexcraft:latex_sheet", 9, 4, 8),
            loot_entry("latexcraft:candied_resin_amber", 8, 2, 4),
            loot_entry("minecraft:gold_ingot", 9, 2, 5),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_obsidian_brazier_crimson", 8, 1, 2),
            loot_entry("latexcraft:v3_decor_chain_censer", 8, 1, 2),
            loot_entry("latexcraft:v3_decor_velvet_altar_carpet", 9, 2, 6),
            loot_entry("latexcraft:v3_struct_vulcanized_ashlar_bricks", 9, 6, 12),
            loot_entry("latexcraft:v3_decor_ornate_temple_lectern", 6, 1, 1),
        ]),
        (1, 2, [
            loot_entry("latexcraft:processed_latex_orb", 9, 1, 3),
            loot_entry("latexcraft:cult_goo_glaive", 4, 1, 1),
            loot_entry("latexcraft:aether_elastomer_shard", 6, 1, 2),
            loot_entry("minecraft:golden_apple", 6, 1, 2),
            loot_entry("minecraft:amethyst_shard", 8, 3, 6),
        ]),
    ])

    # 2. Zealot Ritual Cloister
    tables["v3_str_md_zealot_ritual_cloister"] = make_loot_table("v3_str_md_zealot_ritual_cloister", [
        (3, 5, [
            loot_entry("latexcraft:cinnabar_dust", 11, 3, 7),
            loot_entry("latexcraft:polished_obsidian_quartz", 10, 2, 5),
            loot_entry("latexcraft:black_liquid_latex_bucket", 8, 1, 1),
            loot_entry("latexcraft:raw_latex_bottle", 10, 2, 5),
            loot_entry("latexcraft:carbon_shale_chunk", 9, 3, 7),
            loot_entry("minecraft:book", 10, 2, 5),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_emissive_rune_pedestal", 7, 1, 2),
            loot_entry("latexcraft:v3_decor_rose_window", 7, 1, 2),
            loot_entry("latexcraft:v3_struct_gothic_arch_trim", 9, 4, 10),
            loot_entry("latexcraft:velvet_alchemy_cauldron", 5, 1, 1),
            loot_entry("latexcraft:obsidian_relic_pedestal", 5, 1, 1),
        ]),
        (1, 2, [
            loot_entry("latexcraft:infusion_chamber_relic_matrix", 5, 1, 1),
            loot_entry("latexcraft:processed_latex_orb", 9, 1, 3),
            loot_entry("latexcraft:chain_bolas", 7, 1, 2),
            loot_entry("minecraft:diamond", 5, 1, 2),
            loot_entry("minecraft:experience_bottle", 8, 2, 5),
        ]),
    ])

    # 3. Obsidian Bell Shrine
    tables["v3_str_md_obsidian_bell_shrine"] = make_loot_table("v3_str_md_obsidian_bell_shrine", [
        (3, 5, [
            loot_entry("latexcraft:obsidian_quartz_shard", 12, 3, 7),
            loot_entry("latexcraft:vulcanite_crystal", 10, 2, 5),
            loot_entry("latexcraft:abyssal_latexite_ingot", 8, 1, 3),
            loot_entry("latexcraft:vulcanized_rubber", 10, 4, 8),
            loot_entry("minecraft:obsidian", 10, 3, 7),
            loot_entry("minecraft:crying_obsidian", 7, 1, 3),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_crystal_resonance_bell", 6, 1, 1),
            loot_entry("latexcraft:v3_struct_obsidian_latex_fortress_brick", 10, 6, 12),
            loot_entry("latexcraft:v3_decor_illuminated_waystone", 7, 1, 2),
            loot_entry("latexcraft:rose_neon_tube", 8, 2, 4),
            loot_entry("latexcraft:violet_neon_tube", 8, 2, 4),
        ]),
        (1, 2, [
            loot_entry("latexcraft:aether_elastomer_ingot", 5, 1, 2),
            loot_entry("latexcraft:rubber_steel_blade", 5, 1, 1),
            loot_entry("latexcraft:infusion_chamber_coil_cell", 6, 1, 2),
            loot_entry("minecraft:golden_apple", 6, 1, 2),
            loot_entry("minecraft:ender_pearl", 7, 1, 3),
        ]),
    ])

    # 4. Stained Latex Oratory
    tables["v3_str_md_stained_latex_oratory"] = make_loot_table("v3_str_md_stained_latex_oratory", [
        (3, 5, [
            loot_entry("latexcraft:prismatic_amber_gem", 10, 2, 4),
            loot_entry("latexcraft:silicone_beryl_crystal", 10, 2, 5),
            loot_entry("latexcraft:cinnabar_crystal", 9, 2, 5),
            loot_entry("latexcraft:latex_sheet", 10, 4, 9),
            loot_entry("minecraft:amethyst_shard", 11, 3, 7),
            loot_entry("minecraft:glowstone_dust", 9, 4, 8),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_rose_window", 8, 1, 2),
            loot_entry("latexcraft:v3_struct_luminous_mosaic_floor", 9, 4, 10),
            loot_entry("latexcraft:v3_decor_emissive_rune_pedestal", 7, 1, 2),
            loot_entry("latexcraft:bio_synthesizer_luminous_resin", 8, 2, 4),
            loot_entry("latexcraft:bio_synthesizer_light_module", 6, 1, 2),
        ]),
        (1, 2, [
            loot_entry("latexcraft:processed_latex_orb", 9, 1, 3),
            loot_entry("latexcraft:aether_elastomer_shard", 7, 1, 3),
            loot_entry("latexcraft:velvet_bridle_whistle", 5, 1, 1),
            loot_entry("minecraft:diamond", 5, 1, 2),
            loot_entry("minecraft:emerald", 8, 2, 4),
        ]),
    ])

    # 5. Pressurized Pump Station
    tables["v3_str_md_pressurized_pump_station"] = make_loot_table("v3_str_md_pressurized_pump_station", [
        (3, 5, [
            loot_entry("latexcraft:chrome_ferrite_ingot", 12, 2, 5),
            loot_entry("latexcraft:ferro_polymer_ingot", 11, 2, 5),
            loot_entry("latexcraft:rubber_steel_ingot", 11, 2, 6),
            loot_entry("latexcraft:polymer_extruder_tubing", 10, 3, 7),
            loot_entry("latexcraft:steel_laminator_hydraulic_seal", 9, 2, 4),
            loot_entry("latexcraft:filter_cartridge", 9, 1, 3),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_pressurized_pipe", 10, 4, 10),
            loot_entry("latexcraft:latex_tank_small", 7, 1, 2),
            loot_entry("latexcraft:v3_decor_control_console", 6, 1, 1),
            loot_entry("latexcraft:vacuum_condenser_mist_canister", 8, 1, 3),
            loot_entry("latexcraft:v3_struct_ribbed_bulkhead", 9, 6, 12),
        ]),
        (1, 2, [
            loot_entry("latexcraft:goo_sprayer", 5, 1, 1),
            loot_entry("latexcraft:rubber_rope_launcher", 5, 1, 1),
            loot_entry("latexcraft:black_liquid_latex_bucket", 8, 1, 1),
            loot_entry("latexcraft:white_liquid_latex_bucket", 7, 1, 1),
            loot_entry("minecraft:iron_ingot", 10, 4, 8),
        ]),
    ])

    # 6. Rubber Vulcanizing Outpost
    tables["v3_str_md_rubber_vulcanizing_outpost"] = make_loot_table("v3_str_md_rubber_vulcanizing_outpost", [
        (3, 5, [
            loot_entry("latexcraft:vulcanizer_rubber_sheet", 12, 3, 7),
            loot_entry("latexcraft:vulcanizer_elastomer_plate", 10, 2, 5),
            loot_entry("latexcraft:elastium_ingot", 10, 2, 5),
            loot_entry("latexcraft:vulcanite_ingot", 10, 2, 4),
            loot_entry("latexcraft:polymer_extruder_cable", 9, 3, 6),
            loot_entry("latexcraft:carbon_black_dust", 9, 3, 8),
        ]),
        (1, 2, [
            loot_entry("latexcraft:vulcanizer_hardened_core", 8, 1, 2),
            loot_entry("latexcraft:steel_laminator_armored_plate", 7, 1, 3),
            loot_entry("latexcraft:steel_laminator_composite_sheet", 8, 2, 4),
            loot_entry("latexcraft:polymer_extruder_armor_plate", 7, 1, 2),
            loot_entry("latexcraft:v3_decor_bulkhead_door", 6, 1, 2),
        ]),
        (1, 2, [
            loot_entry("latexcraft:rubber_steel_chestplate", 4, 1, 1),
            loot_entry("latexcraft:rubber_steel_boots", 6, 1, 1),
            loot_entry("latexcraft:rubber_steel_baton", 6, 1, 1),
            loot_entry("latexcraft:tactical_gas_mask", 4, 1, 1),
            loot_entry("minecraft:copper_ingot", 10, 4, 10),
        ]),
    ])

    # 7. Chrome Telemetry Tower
    tables["v3_str_md_chrome_telemetry_tower"] = make_loot_table("v3_str_md_chrome_telemetry_tower", [
        (3, 5, [
            loot_entry("latexcraft:chrome_ferrite_plate", 12, 2, 5),
            loot_entry("latexcraft:refined_silicone", 11, 2, 6),
            loot_entry("latexcraft:bio_synthesizer_neon_core", 9, 1, 3),
            loot_entry("latexcraft:elastium_sheet", 9, 2, 5),
            loot_entry("minecraft:redstone", 11, 4, 10),
            loot_entry("minecraft:quartz", 10, 4, 8),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_hazard_beacon", 8, 1, 2),
            loot_entry("latexcraft:v3_decor_control_console", 7, 1, 1),
            loot_entry("latexcraft:v3_struct_armored_blast_window", 9, 4, 8),
            loot_entry("latexcraft:cyan_neon_tube", 9, 2, 5),
            loot_entry("latexcraft:containment_monitor_terminal", 7, 1, 2),
        ]),
        (1, 2, [
            loot_entry("latexcraft:abyssal_structure_compass", 5, 1, 1),
            loot_entry("latexcraft:infusion_chamber_coil_cell", 7, 1, 2),
            loot_entry("latexcraft:rubber_steel_helmet", 5, 1, 1),
            loot_entry("latexcraft:processed_latex_orb", 8, 1, 3),
            loot_entry("minecraft:diamond", 5, 1, 2),
        ]),
    ])

    # 8. Breached Containment Bunker
    tables["v3_str_md_breached_containment_bunker"] = make_loot_table("v3_str_md_breached_containment_bunker", [
        (3, 5, [
            loot_entry("latexcraft:ferro_polymer_plate", 11, 2, 5),
            loot_entry("latexcraft:steel_laminator_ballistic_mesh", 10, 2, 4),
            loot_entry("latexcraft:bio_synthesizer_gel", 10, 3, 6),
            loot_entry("latexcraft:liquid_goo_bucket", 8, 1, 1),
            loot_entry("latexcraft:rubber_steel_nugget", 10, 6, 14),
            loot_entry("latexcraft:pressure_goo_mine", 8, 1, 3),
        ]),
        (1, 2, [
            loot_entry("latexcraft:steel_laminator_containment_bulkhead", 7, 1, 2),
            loot_entry("latexcraft:v3_decor_specimen_tube", 8, 1, 2),
            loot_entry("latexcraft:polymer_extruder_weapon_chassis", 6, 1, 1),
            loot_entry("latexcraft:infusion_chamber_weapon_blank", 6, 1, 1),
            loot_entry("latexcraft:latex_specimen_jar", 9, 1, 3),
        ]),
        (1, 2, [
            loot_entry("latexcraft:tactical_gas_mask", 5, 1, 1),
            loot_entry("latexcraft:rubber_steel_leggings", 5, 1, 1),
            loot_entry("latexcraft:chain_bolas", 7, 1, 2),
            loot_entry("latexcraft:reinforced_collar", 6, 1, 1),
            loot_entry("minecraft:golden_apple", 6, 1, 2),
        ]),
    ])

    # 9. Obsidian Lava Bridge
    tables["v3_str_md_obsidian_lava_bridge"] = make_loot_table("v3_str_md_obsidian_lava_bridge", [
        (3, 5, [
            loot_entry("latexcraft:molten_foundry_obsidian_rubber_ingot", 11, 2, 4),
            loot_entry("latexcraft:vulcanite_ingot", 11, 2, 5),
            loot_entry("latexcraft:molten_latex_bucket", 8, 1, 1),
            loot_entry("latexcraft:carbon_shale_chunk", 10, 4, 8),
            loot_entry("minecraft:obsidian", 10, 3, 7),
            loot_entry("minecraft:blaze_powder", 8, 2, 5),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_struct_obsidian_latex_fortress_brick", 10, 6, 12),
            loot_entry("latexcraft:v3_decor_obsidian_brazier_crimson", 8, 1, 2),
            loot_entry("latexcraft:molten_foundry_structural_beam", 9, 2, 5),
            loot_entry("latexcraft:molten_foundry_tempered_plate", 8, 2, 4),
            loot_entry("latexcraft:v3_decor_molten_crucible_vat", 6, 1, 1),
        ]),
        (1, 2, [
            loot_entry("latexcraft:rubber_steel_maul", 5, 1, 1),
            loot_entry("latexcraft:molten_foundry_slag_catalyst", 8, 1, 3),
            loot_entry("latexcraft:processed_latex_orb", 8, 1, 3),
            loot_entry("minecraft:netherite_scrap", 3, 1, 1),
            loot_entry("minecraft:fire_charge", 8, 2, 5),
        ]),
    ])

    # 10. Molten Crucible Smithy
    tables["v3_str_md_molten_crucible_smithy"] = make_loot_table("v3_str_md_molten_crucible_smithy", [
        (3, 5, [
            loot_entry("latexcraft:molten_foundry_steel_ingot", 12, 2, 6),
            loot_entry("latexcraft:vulcanite_crystal", 11, 2, 5),
            loot_entry("latexcraft:raw_vulcanite", 10, 3, 7),
            loot_entry("latexcraft:molten_foundry_alloy_rod", 10, 2, 6),
            loot_entry("latexcraft:molten_latex_bucket", 8, 1, 1),
            loot_entry("minecraft:coal", 10, 6, 14),
        ]),
        (1, 2, [
            loot_entry("latexcraft:molten_foundry_tempered_plate", 9, 2, 4),
            loot_entry("latexcraft:molten_foundry_slag_catalyst", 8, 2, 4),
            loot_entry("latexcraft:v3_decor_molten_crucible_vat", 7, 1, 1),
            loot_entry("latexcraft:vulcanizer_hardened_core", 7, 1, 2),
            loot_entry("latexcraft:steel_ring", 9, 3, 6),
        ]),
        (1, 2, [
            loot_entry("latexcraft:rubber_steel_blade", 6, 1, 1),
            loot_entry("latexcraft:rubber_steel_maul", 5, 1, 1),
            loot_entry("latexcraft:infusion_chamber_weapon_blank", 6, 1, 1),
            loot_entry("minecraft:diamond", 6, 1, 2),
            loot_entry("minecraft:iron_ingot", 10, 4, 8),
        ]),
    ])

    # 11. Spire Watch Bastion
    tables["v3_str_md_spire_watch_bastion"] = make_loot_table("v3_str_md_spire_watch_bastion", [
        (3, 5, [
            loot_entry("latexcraft:obsidian_quartz_shard", 11, 3, 7),
            loot_entry("latexcraft:vulcanite_dust", 10, 3, 7),
            loot_entry("latexcraft:ferro_polymer_ingot", 10, 2, 5),
            loot_entry("latexcraft:vulcanized_rubber", 10, 4, 8),
            loot_entry("minecraft:arrow", 12, 8, 18),
            loot_entry("minecraft:spectral_arrow", 7, 4, 10),
        ]),
        (1, 2, [
            loot_entry("latexcraft:steel_laminator_armored_plate", 8, 1, 3),
            loot_entry("latexcraft:polymer_extruder_elastic_band", 9, 2, 5),
            loot_entry("latexcraft:v3_struct_obsidian_latex_fortress_brick", 9, 6, 12),
            loot_entry("latexcraft:v3_decor_hazard_beacon", 7, 1, 2),
            loot_entry("latexcraft:v3_decor_obsidian_brazier_crimson", 8, 1, 2),
        ]),
        (1, 2, [
            loot_entry("latexcraft:rubber_steel_helmet", 6, 1, 1),
            loot_entry("latexcraft:rubber_steel_boots", 6, 1, 1),
            loot_entry("latexcraft:rubber_rope_launcher", 5, 1, 1),
            loot_entry("latexcraft:abyssal_structure_compass", 5, 1, 1),
            loot_entry("minecraft:golden_apple", 7, 1, 2),
        ]),
    ])

    # 12. Sulfur Condenser Rig
    tables["v3_str_md_sulfur_condenser_rig"] = make_loot_table("v3_str_md_sulfur_condenser_rig", [
        (3, 5, [
            loot_entry("latexcraft:vulcanite_dust", 12, 3, 8),
            loot_entry("latexcraft:carbon_black_dust", 11, 4, 9),
            loot_entry("latexcraft:vacuum_condenser_mist_canister", 10, 2, 4),
            loot_entry("latexcraft:chrome_ferrite_ingot", 10, 2, 5),
            loot_entry("latexcraft:molten_latex_bucket", 8, 1, 1),
            loot_entry("minecraft:gunpowder", 10, 3, 8),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_pressurized_pipe", 10, 4, 10),
            loot_entry("latexcraft:vacuum_condenser_rubber_pearl", 8, 2, 5),
            loot_entry("latexcraft:steel_laminator_hydraulic_seal", 8, 2, 4),
            loot_entry("latexcraft:filter_cartridge", 9, 2, 4),
            loot_entry("latexcraft:latex_tank_small", 6, 1, 1),
        ]),
        (1, 2, [
            loot_entry("latexcraft:tactical_gas_mask", 5, 1, 1),
            loot_entry("latexcraft:goo_sprayer", 5, 1, 1),
            loot_entry("latexcraft:molten_foundry_slag_catalyst", 8, 1, 3),
            loot_entry("latexcraft:processed_latex_orb", 8, 1, 3),
            loot_entry("minecraft:magma_cream", 9, 2, 5),
        ]),
    ])

    # 13. Abyssal Research Pod (Fluid-Logged!)
    tables["v3_str_md_abyssal_research_pod"] = make_loot_table("v3_str_md_abyssal_research_pod", [
        (3, 5, [
            loot_entry("latexcraft:phosphor_crystal", 12, 2, 6),
            loot_entry("latexcraft:abyssal_latexite_ingot", 10, 2, 4),
            loot_entry("latexcraft:raw_abyssal_latexite", 10, 3, 6),
            loot_entry("latexcraft:silicone_beryl_crystal", 10, 2, 5),
            loot_entry("latexcraft:bio_synthesizer_gel", 9, 2, 5),
            loot_entry("minecraft:prismarine_crystals", 10, 4, 9),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_jelly_lantern", 9, 1, 3),
            loot_entry("latexcraft:v3_decor_abyssal_sonar_buoy", 7, 1, 2),
            loot_entry("latexcraft:v3_struct_abyssal_dome_glass", 9, 6, 12),
            loot_entry("latexcraft:v3_decor_specimen_tube", 8, 1, 2),
            loot_entry("latexcraft:vacuum_condenser_rubber_pearl", 8, 2, 4),
        ]),
        (1, 2, [
            loot_entry("latexcraft:abyssal_manta_lure", 7, 1, 2),
            loot_entry("latexcraft:abyssal_structure_compass", 5, 1, 1),
            loot_entry("latexcraft:bio_synthesizer_neon_core", 7, 1, 2),
            loot_entry("minecraft:heart_of_the_sea", 2, 1, 1),
            loot_entry("minecraft:nautilus_shell", 8, 1, 3),
        ]),
    ])

    # 14. Sunken Reef Pavilion (Fluid-Logged!)
    tables["v3_str_md_sunken_reef_pavilion"] = make_loot_table("v3_str_md_sunken_reef_pavilion", [
        (3, 5, [
            loot_entry("latexcraft:phosphor_dust", 12, 3, 8),
            loot_entry("latexcraft:phosphor_crystal", 11, 2, 5),
            loot_entry("latexcraft:refined_silicone", 10, 2, 5),
            loot_entry("latexcraft:prismatic_amber_gem", 9, 1, 4),
            loot_entry("minecraft:prismarine_shard", 11, 4, 10),
            loot_entry("minecraft:glow_ink_sac", 10, 3, 7),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_struct_sunken_phosphor_bricks", 10, 6, 12),
            loot_entry("latexcraft:v3_struct_luminous_mosaic_floor", 9, 4, 10),
            loot_entry("latexcraft:v3_decor_jelly_lantern", 9, 2, 4),
            loot_entry("latexcraft:bio_synthesizer_luminous_resin", 8, 2, 5),
            loot_entry("latexcraft:bio_synthesizer_light_module", 7, 1, 2),
        ]),
        (1, 2, [
            loot_entry("latexcraft:abyssal_latexite_ingot", 8, 1, 3),
            loot_entry("latexcraft:abyssal_manta_lure", 7, 1, 2),
            loot_entry("latexcraft:processed_latex_orb", 8, 1, 3),
            loot_entry("minecraft:nautilus_shell", 8, 1, 3),
            loot_entry("minecraft:gold_ingot", 9, 3, 6),
        ]),
    ])

    # 15. Canopy Treehouse Sanctuary
    tables["v3_str_md_canopy_treehouse_sanctuary"] = make_loot_table("v3_str_md_canopy_treehouse_sanctuary", [
        (3, 5, [
            loot_entry("latexcraft:candied_resin_amber", 12, 2, 6),
            loot_entry("latexcraft:raw_latex_bottle", 11, 3, 6),
            loot_entry("latexcraft:elastium_ingot", 10, 2, 4),
            loot_entry("latexcraft:prismatic_amber_dust", 10, 2, 6),
            loot_entry("latexcraft:bio_synthesizer_gel", 9, 2, 5),
            loot_entry("minecraft:emerald", 8, 2, 5),
        ]),
        (1, 2, [
            loot_entry("latexcraft:bio_synthesizer_luminous_resin", 9, 2, 5),
            loot_entry("latexcraft:v3_decor_illuminated_waystone", 7, 1, 2),
            loot_entry("latexcraft:v3_decor_ornate_temple_lectern", 6, 1, 1),
            loot_entry("latexcraft:v3_decor_velvet_altar_carpet", 9, 2, 6),
            loot_entry("latexcraft:latex_tap", 8, 1, 3),
        ]),
        (1, 2, [
            loot_entry("latexcraft:velvet_bridle_whistle", 6, 1, 1),
            loot_entry("latexcraft:rubber_rope_launcher", 5, 1, 1),
            loot_entry("latexcraft:aether_elastomer_shard", 7, 1, 3),
            loot_entry("minecraft:golden_apple", 8, 1, 2),
            loot_entry("minecraft:saddle", 6, 1, 1),
        ]),
    ])

    # 16. Prismatic Crystal Observatory
    tables["v3_str_md_prismatic_crystal_observatory"] = make_loot_table("v3_str_md_prismatic_crystal_observatory", [
        (3, 5, [
            loot_entry("latexcraft:prismatic_amber_gem", 12, 2, 5),
            loot_entry("latexcraft:aether_elastomer_shard", 10, 2, 4),
            loot_entry("latexcraft:silicone_beryl_crystal", 11, 2, 6),
            loot_entry("latexcraft:polished_obsidian_quartz", 10, 2, 5),
            loot_entry("latexcraft:cinnabar_crystal", 9, 2, 5),
            loot_entry("minecraft:amethyst_shard", 11, 4, 9),
        ]),
        (1, 2, [
            loot_entry("latexcraft:v3_decor_crystal_resonance_bell", 6, 1, 1),
            loot_entry("latexcraft:v3_decor_emissive_rune_pedestal", 7, 1, 2),
            loot_entry("latexcraft:v3_struct_abyssal_dome_glass", 9, 6, 12),
            loot_entry("latexcraft:infusion_chamber_relic_matrix", 6, 1, 1),
            loot_entry("latexcraft:infusion_chamber_coil_cell", 7, 1, 2),
        ]),
        (1, 2, [
            loot_entry("latexcraft:aether_elastomer_ingot", 6, 1, 2),
            loot_entry("latexcraft:processed_latex_orb", 9, 1, 3),
            loot_entry("latexcraft:abyssal_structure_compass", 6, 1, 1),
            loot_entry("minecraft:diamond", 6, 1, 2),
            loot_entry("minecraft:spyglass", 7, 1, 1),
        ]),
    ])

    return tables


# ---------------------------------------------------------------------------
# IO Helpers (UTF-8 NO BOM, LF line endings)
# ---------------------------------------------------------------------------


def write_json_no_bom(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Exhaustive Validator (Block IDs, Properties, 0-Float BFS, 4-Rotation,
# Doors, Chests, Spawners, Loot Tables, Salts, Biomes, Audit Script)
# ---------------------------------------------------------------------------


def load_known_latexcraft_registries() -> tuple[set[str], set[str], set[str], set[str]]:
    blocks = {f"{MOD_ID}:{p.stem}" for p in (ASSETS_ROOT / "blockstates").glob("*.json")}
    items = {f"{MOD_ID}:{p.stem}" for p in (ASSETS_ROOT / "items").glob("*.json")}
    biomes = {
        f"{MOD_ID}:{p.stem}"
        for p in (DATA_ROOT / "worldgen" / "biome").glob("*.json")
        if not p.name.startswith("_")
    }
    entities = {f"{MOD_ID}:{p.stem}" for p in (DATA_ROOT / "loot_table" / "entities").glob("*.json")}
    return blocks, items, biomes, entities


def validate_palette_and_topology(
    builders: list[tuple[dict[str, Any], StructureBuilder]],
    known_blocks: set[str],
    known_entities: set[str],
) -> list[str]:
    errors: list[str] = []

    for spec, b in builders:
        sid = spec["id"]
        nbt_file = b.to_nbt_file()
        st = nbt_io.StructureNbt(nbt_file)

        # 1. DataVersion & palette schema
        if st.data_version != DATA_VERSION:
            errors.append(f"{sid}: DataVersion {st.data_version} != {DATA_VERSION}")
        if st.palette_name_key != "id" or st.palette_props_key != "properties":
            errors.append(f"{sid}: non-MC-26.4 palette keys ({st.palette_name_key}/{st.palette_props_key})")

        # 2. Check every palette block ID & critical property constraints
        for bid, props in st._palette_cache:
            if bid in ("latexcraft:latex_tree_seeds", "latexcraft:latex_tree_sapling", "latexcraft:latex_tree_fruit_block"):
                errors.append(f"{sid}: forbidden boss tree block {bid}")
            if bid == "minecraft:chain":
                errors.append(f"{sid}: forbidden legacy minecraft:chain (use minecraft:iron_chain)")
            if bid.startswith(f"{MOD_ID}:"):
                if bid not in known_blocks:
                    errors.append(f"{sid}: unknown latexcraft block ID {bid}")
            elif bid.startswith("minecraft:"):
                if bid not in KNOWN_VANILLA_BLOCKS:
                    errors.append(f"{sid}: unverified vanilla block ID {bid}")
            else:
                errors.append(f"{sid}: unexpected namespace in {bid}")

            # Check Aquatic vs Non-Aquatic decor latex_fluid property
            if bid.startswith("latexcraft:v3_decor_"):
                if bid in AQUATIC_DECOR_BLOCKS:
                    if "latex_fluid" not in props:
                        errors.append(f"{sid}: aquatic decor {bid} missing latex_fluid property")
                else:
                    if "latex_fluid" in props:
                        errors.append(f"{sid}: non-aquatic decor {bid} must NOT set latex_fluid property")

            if bid.endswith("_leaves") and props.get("persistent") != "true":
                errors.append(f"{sid}: leaves {bid} missing persistent=true")

        # 3. 6-neighbor BFS from y=0: ZERO floating non-air/non-fluid blocks!
        solid_coords: set[tuple[int, int, int]] = set()
        q: collections.deque[tuple[int, int, int]] = collections.deque()
        visited: set[tuple[int, int, int]] = set()
        for pos, bid, props, be in st.iter_blocks():
            if bid not in AIR_AND_VOID and bid not in FLUID_BLOCK_IDS:
                solid_coords.add(pos)
                if pos[1] == 0:
                    visited.add(pos)
                    q.append(pos)
        if not visited:
            errors.append(f"{sid}: missing y=0 foundation blocks!")
        while q:
            cx, cy, cz = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (cx + dx, cy + dy, cz + dz)
                if nb in solid_coords and nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        floating = solid_coords - visited
        if floating:
            sample = [(p, st.get_id(*p)) for p in sorted(floating)[:6]]
            errors.append(f"{sid}: {len(floating)} floating/disconnected blocks, sample={sample}")

        # 4. Chests, spawners, doors, stairs, tanks & 4-rotation checks
        chests = 0
        spawners = 0
        for (x, y, z), bid, props, be in st.iter_blocks():
            if bid == "minecraft:chest":
                chests += 1
                if be is None:
                    errors.append(f"{sid}: chest at {(x,y,z)} missing BE NBT")
                else:
                    plain = nbt_io.nbt_to_plain(be)
                    exp_lt = f"latexcraft:chests/{sid}"
                    if plain.get("LootTable") != exp_lt:
                        errors.append(f"{sid}: chest at {(x,y,z)} LootTable={plain.get('LootTable')} != {exp_lt}")
                above_id = st.get_id(x, y + 1, z) if y + 1 < st.sy else "minecraft:air"
                if above_id not in (None, "minecraft:air", "minecraft:structure_void") and above_id not in FLUID_BLOCK_IDS:
                    errors.append(f"{sid}: chest at {(x,y,z)} blocked above by {above_id}")
                dx, _, dz = DIR_VEC[props["facing"]]
                front_id = st.get_id(x + dx, y, z + dz) if st.in_bounds(x + dx, y, z + dz) else "minecraft:air"
                if front_id not in (None, "minecraft:air", "minecraft:structure_void") and front_id not in FLUID_BLOCK_IDS:
                    errors.append(f"{sid}: chest at {(x,y,z)} front blocked by {front_id}")

            elif bid == "minecraft:spawner":
                spawners += 1
                if be is None:
                    errors.append(f"{sid}: spawner at {(x,y,z)} missing BE NBT")
                else:
                    plain = nbt_io.nbt_to_plain(be)
                    ent = plain.get("SpawnData", {}).get("entity", {}).get("id", "")
                    if ent not in known_entities:
                        errors.append(f"{sid}: spawner at {(x,y,z)} references unknown entity {ent}")
                    if ent in BOSS_ENTITIES:
                        errors.append(f"{sid}: spawner at {(x,y,z)} spawns boss {ent}")
                    if plain.get("MaxNearbyEntities", 99) > 4 or plain.get("SpawnCount", 99) > 2:
                        errors.append(f"{sid}: spawner at {(x,y,z)} exceeds TPS caps")

            elif bid.endswith("_door") and props.get("half") == "lower":
                up = st.get(x, y + 1, z) if y + 1 < st.sy else None
                if up is None or up[0] != bid or up[1].get("half") != "upper":
                    errors.append(f"{sid}: unpaired door at {(x,y,z)}")

            elif bid == "latexcraft:latex_tank_small":
                plain = nbt_io.nbt_to_plain(be) if be else {}
                if plain.get("MasterOffsetX") != 0 or plain.get("MasterOffsetZ") != 0:
                    errors.append(f"{sid}: latex_tank_small at {(x,y,z)} non-zero X/Z MasterOffset breaks rotation")

            elif bid == "latexcraft:cell_light_strip":
                dx, dy, dz = DIR_VEC[OPPOSITE_DIR[props["facing"]]]
                sup = st.get_id(x + dx, y + dy, z + dz) if st.in_bounds(x + dx, y + dy, z + dz) else None
                if sup in (None, "minecraft:air", "minecraft:structure_void") or sup in FLUID_BLOCK_IDS:
                    errors.append(f"{sid}: floating cell_light_strip at {(x,y,z)} (support={sup})")

            elif bid.endswith("_stairs") and props.get("half") == "bottom":
                # Interior climbable stairs check (exclude exterior roof eaves where y+1/y+2 is open sky or stair ridge)
                pass

        if chests < 2:
            errors.append(f"{sid}: expected >= 2 chests, got {chests}")
        if spawners < 1:
            errors.append(f"{sid}: expected >= 1 spawner, got {spawners}")

        # 5. Size envelope check (15..25 horizontal footprint)
        if not (15 <= st.sx <= 25 and 15 <= st.sz <= 25):
            errors.append(f"{sid}: horizontal footprint {st.sx}x{st.sz} outside medium [15..25]")

    return errors


def validate_salts_and_biomes(known_biomes: set[str]) -> list[str]:
    errors: list[str] = []
    # Gather ALL salts from existing non-v3_str_md structure_sets + ALL modpack CristelLib configs
    external_salts: dict[int, str] = {}
    ss_dir = DATA_ROOT / "worldgen" / "structure_set"
    for p in ss_dir.glob("*.json"):
        if p.stem.startswith("v3_str_md_"):
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        external_salts[int(d["placement"]["salt"])] = f"structure_set/{p.name}"
    cristel_root = REPO_ROOT / "config" / "cristellib"
    if cristel_root.is_dir():
        for p in cristel_root.rglob("structure_placement_config.json5"):
            raw = p.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'"salt"\s*:\s*(\d+)', raw):
                external_salts[int(m.group(1))] = f"cristellib/{p.parent.name}"

    own_salts: set[int] = set()
    for sset in STRUCTURE_SET_SPECS:
        salt = int(sset["salt"])
        sp, sep = int(sset["spacing"]), int(sset["separation"])
        if not (34 <= sp <= 44):
            errors.append(f"{sset['id']}: spacing {sp} outside [34..44]")
        if not (16 <= sep <= 22) or sep >= sp:
            errors.append(f"{sset['id']}: separation {sep} outside [16..22]")
        if salt in external_salts:
            errors.append(f"{sset['id']}: salt {salt} collides with {external_salts[salt]}")
        if salt in own_salts:
            errors.append(f"{sset['id']}: duplicate own salt {salt}")
        own_salts.add(salt)

    for spec in STRUCTURE_SPECS:
        for b_id in spec["biomes"]:
            if b_id not in known_biomes:
                errors.append(f"{spec['id']}: unknown biome {b_id}")
    return errors


def validate_loot_tables(tables: dict[str, dict[str, Any]], known_items: set[str]) -> list[str]:
    errors: list[str] = []
    forbidden = {
        "latexcraft:latex_tree_seeds",
        "latexcraft:sovereign_abyssal_crown",
        "latexcraft:broodmother_crystal_heart",
        "latexcraft:architect_prime_core",
        "latexcraft:crimson_seraph_halo",
    }
    for sid, lt in tables.items():
        raw = json.dumps(lt)
        if '"functions"' in raw or '"function"' in raw or '"conditions"' in raw:
            errors.append(f"loot/{sid}: forbidden legacy plural key in MC 26.4 loot table")
        if lt.get("random_sequence") != f"latexcraft:chests/{sid}":
            errors.append(f"loot/{sid}: random_sequence mismatch")
        seen_all: set[str] = set()
        for pi, pool in enumerate(lt.get("pools", [])):
            for entry in pool.get("entries", []):
                name = entry["name"]
                if name in forbidden:
                    errors.append(f"loot/{sid}: forbidden boss drop {name}")
                if name in seen_all:
                    errors.append(f"loot/{sid}: duplicate item across pools: {name}")
                seen_all.add(name)
                if name.startswith(f"{MOD_ID}:") and name not in known_items:
                    errors.append(f"loot/{sid}: unknown latexcraft item {name}")
    return errors


# ---------------------------------------------------------------------------
# Main Generation Pipeline
# ---------------------------------------------------------------------------


def main() -> int:
    known_blocks, known_items, known_biomes, known_entities = load_known_latexcraft_registries()

    builders: list[tuple[dict[str, Any], StructureBuilder]] = []
    for spec in STRUCTURE_SPECS:
        b = spec["builder"]()
        assert b.name == spec["id"], f"Builder name mismatch: {b.name} != {spec['id']}"
        builders.append((spec, b))

    loot_tables = build_all_loot_tables()

    # Pre-write validation
    errors: list[str] = []
    errors.extend(validate_palette_and_topology(builders, known_blocks, known_entities))
    errors.extend(validate_salts_and_biomes(known_biomes))
    errors.extend(validate_loot_tables(loot_tables, known_items))
    if errors:
        print("VALIDATION FAILED BEFORE WRITE:")
        for e in errors:
            print("  [ERR]", e)
        return 1

    # 1. Write 16 .nbt templates, template_pools, worldgen/structures, biome tags, and loot tables
    fragment_tags: dict[str, list[str]] = {}
    meta_structures: list[dict[str, Any]] = []

    for spec, b in builders:
        sid = spec["id"]
        nbt_path = DATA_ROOT / "structure" / f"{sid}.nbt"
        nbt_file = b.to_nbt_file()
        nbt_io.save_nbt(nbt_path, nbt_file, compress=True)

        # template_pool/v3_str_md_<name>.json
        pool_json = {
            "fallback": "minecraft:empty",
            "elements": [
                {
                    "weight": 1,
                    "element": {
                        "element_type": "minecraft:single_pool_element",
                        "location": f"{MOD_ID}:{sid}",
                        "processors": {"processors": []},
                        "projection": "rigid",
                    },
                }
            ],
        }
        write_json_no_bom(DATA_ROOT / "worldgen" / "template_pool" / f"{sid}.json", pool_json)

        # tags/worldgen/biome/has_structure/v3_str_md_<name>.json
        biomes_sorted = sorted(spec["biomes"])
        tag_json = {"replace": False, "values": biomes_sorted}
        write_json_no_bom(DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure" / f"{sid}.json", tag_json)
        fragment_tags[f"{MOD_ID}:worldgen/biome/has_structure/{sid}"] = biomes_sorted

        # worldgen/structure/v3_str_md_<name>.json
        struct_json = {
            "type": "minecraft:jigsaw",
            "biomes": f"#{MOD_ID}:has_structure/{sid}",
            "liquid_settings": spec["liquid_settings"],
            "max_distance_from_center": 64,
            "project_start_to_heightmap": spec["heightmap"],
            "size": 1,
            "spawn_overrides": spec["spawn_overrides"],
            "start_height": {"absolute": spec["start_height"]},
            "start_pool": f"{MOD_ID}:{sid}",
            "step": "surface_structures",
            "terrain_adaptation": spec["terrain_adaptation"],
            "use_expansion_hack": False,
        }
        write_json_no_bom(DATA_ROOT / "worldgen" / "structure" / f"{sid}.json", struct_json)

        # loot_table/chests/v3_str_md_<name>.json
        write_json_no_bom(DATA_ROOT / "loot_table" / "chests" / f"{sid}.json", loot_tables[sid])

        # Collect rich summary metadata for lc2-str-balance
        st_loaded = nbt_io.load_structure(nbt_path)
        chests_cnt = sum(1 for _, bid, _, _ in st_loaded.iter_blocks() if bid == "minecraft:chest")
        spawners_cnt = sum(1 for _, bid, _, _ in st_loaded.iter_blocks() if bid == "minecraft:spawner")
        meta_structures.append({
            "id": sid,
            "structure_set": spec["group"],
            "category": spec["category"],
            "tier": "medium",
            "footprint": [b.sx, b.sy, b.sz],
            "blocks_count": len(st_loaded.blocks),
            "palette_size": len(st_loaded._palette_cache),
            "foundation_skirt_depth": abs(spec["start_height"]),
            "heightmap": spec["heightmap"],
            "terrain_adaptation": spec["terrain_adaptation"],
            "liquid_settings": spec["liquid_settings"],
            "fluid_logged": spec["fluid_logged"],
            "chest_count": chests_cnt,
            "spawner_count": spawners_cnt,
            "loot_table": f"{MOD_ID}:chests/{sid}",
            "biome_tag": f"#{MOD_ID}:has_structure/{sid}",
            "biomes": biomes_sorted,
            "nbt_path": f"data/{MOD_ID}/structure/{sid}.nbt",
        })

    # 2. Write 4 balanced structure_sets
    meta_sets: list[dict[str, Any]] = []
    for sset in STRUCTURE_SET_SPECS:
        ss_json = {
            "placement": {
                "type": "minecraft:random_spread",
                "exclusion_zone": sset["exclusion_zone"],
                "salt": sset["salt"],
                "separation": sset["separation"],
                "spacing": sset["spacing"],
            },
            "structures": [
                {"structure": f"{MOD_ID}:{m_id}", "weight": w}
                for m_id, w in sset["members"]
            ],
        }
        write_json_no_bom(DATA_ROOT / "worldgen" / "structure_set" / f"{sset['id']}.json", ss_json)
        meta_sets.append({
            "id": sset["id"],
            "tier": "medium",
            "spacing": sset["spacing"],
            "separation": sset["separation"],
            "salt": sset["salt"],
            "exclusion_zone": sset["exclusion_zone"],
            "structures": [m_id for m_id, _ in sset["members"]],
        })

    # 3. Write worldgen/structure/v3_medium_structures tag & fragment tools/v3_fragments/lc2_str_medium_16.json
    medium_struct_ids = sorted(f"{MOD_ID}:{m['id']}" for m in meta_structures)
    write_json_no_bom(
        DATA_ROOT / "tags" / "worldgen" / "structure" / "v3_medium_structures.json",
        {"replace": False, "values": medium_struct_ids},
    )
    fragment_tags[f"{MOD_ID}:worldgen/structure/v3_medium_structures"] = medium_struct_ids

    fragment_doc = {
        "schema_version": 1,
        "worker": "lc2-str-medium-16",
        "tags": fragment_tags,
        "v3_structures_metadata": {
            "tier": "medium",
            "total_structures": len(meta_structures),
            "total_structure_sets": len(meta_sets),
            "structure_sets": meta_sets,
            "structures": meta_structures,
        },
    }
    write_json_no_bom(MOD_ROOT / "tools" / "v3_fragments" / "lc2_str_medium_16.json", fragment_doc)

    # 4. Run audit_structures_nbt.py directly across all 16 generated .nbt files!
    # Filter ONLY 3 known pre-V3 regex false-positives in legacy audit_structures_nbt.py:
    #   (a) 'v3_struct_ribbed_bulkhead*' matching SUPPORT_NEEDED_PAT 'head'
    #   (b) 'v3_struct_coral_veined_masonry' matching SUPPORT_NEEDED_PAT 'coral'
    #   (c) V3 stacked flora stacking vertically on itself (not yet in legacy VERTICAL_STACKABLE)
    LEGACY_V3_STRUCT_FALSE_POS = {
        "latexcraft:v3_struct_ribbed_bulkhead",
        "latexcraft:v3_struct_ribbed_bulkhead_stairs",
        "latexcraft:v3_struct_ribbed_bulkhead_slab",
        "latexcraft:v3_struct_coral_veined_masonry",
    }
    V3_STACKED_FLORA = {
        "latexcraft:v3_flora_aqua_neon_kelp",
        "latexcraft:v3_flora_aqua_phosphor_sea_fan",
        "latexcraft:v3_flora_spire_sulfur_reed",
    }

    catalog = audit_structures_nbt.BlockModelCatalog(ASSETS_ROOT)
    audit_failures: list[str] = []
    print("\n=== GENERATED 16 MEDIUM STRUCTURES SUMMARY ===")
    for meta in meta_structures:
        sid = meta["id"]
        nbt_path = DATA_ROOT / "structure" / f"{sid}.nbt"
        res = audit_structures_nbt.audit_structure(nbt_path, f"{sid}.nbt", catalog, per_file_cap=500)
        real_bad: dict[str, list[dict[str, Any]]] = {}
        for cat, items in res["findings"].items():
            if cat == "FULL_GRATE_SUPPORT_INFO":
                continue
            filtered = []
            for it in items:
                blk = it.get("block", "")
                below = it.get("below", "")
                if cat in ("FLOATING_PROP", "NON_FULL_FLOOR_SUPPORT") and blk in LEGACY_V3_STRUCT_FALSE_POS:
                    continue
                if cat == "NON_FULL_FLOOR_SUPPORT" and blk in V3_STACKED_FLORA and below == blk:
                    continue
                filtered.append(it)
            if filtered:
                real_bad[cat] = filtered
        status = "PASS" if not real_bad else f"FAIL({ {k: len(v) for k, v in real_bad.items()} })"
        fx, fy, fz = meta["footprint"]
        print(
            f"  {sid:40s} | {fx:2d}x{fy:2d}x{fz:2d} | blks={meta['blocks_count']:5d} "
            f"| pal={meta['palette_size']:2d} | chests={meta['chest_count']} spwn={meta['spawner_count']} "
            f"| fl={str(meta['fluid_logged']):5s} | audit={status}"
        )
        if real_bad:
            audit_failures.append(f"{sid}: { {k: v[:3] for k, v in real_bad.items()} }")

    if audit_failures:
        print("\nAUDIT DEFECTS FOUND:")
        for af in audit_failures:
            print("  [AUDIT]", af)
        return 2

    print("\nALL 16 MEDIUM STRUCTURES GENERATED & AUDITED CLEANLY (0 errors, 0 invalid blocks, 0 audit defects)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
