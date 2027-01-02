#!/usr/bin/env python3
"""
Deterministic MC 26.4 generator for 20 Handcrafted Small V3 Structures (`v3_str_sm_*`)
distributed across all 50 new LatexCraft V3 biomes (4 per theme: Volcanic, Lush,
Aquatic, Crystal/Fanatic, Cavern).

Generates and exhaustively validates:
  - 20 `.nbt` structure templates (`data/latexcraft/structure/v3_str_sm_*.nbt`, DataVersion 5136,
    lowercase `id`/`properties`, footprints 9x9..13x11, deep 5-block terrain-hugging foundation
    skirts on surface & aquatic structures, enclosed vaulted shells on cavern structures, strictly
    fluid-logged underwater/coastal aquatic structures with 0 air-pocket cubes)
  - 20 `worldgen/template_pool/v3_str_sm_*.json`
  - 20 `worldgen/structure/v3_str_sm_*.json`
  - 5 balanced `worldgen/structure_set/v3_str_sm_*.json` (unique 32-bit salts, spacing 22..26,
    separation 10..12)
  - 20 valid singular MC 26.4 chest loot tables (`loot_table/chests/v3_str_sm_*.json` using
    `modifier` — zero legacy `functions`/`conditions`)
  - Fragment `tools/v3_fragments/lc2_str_small_20.json` with `structure_biome_tags`,
    `structure_tags`, and full `structures_catalog` / `structure_sets_catalog` for
    `lc2-str-balance` CristelLib parity and `lc2-integrator` fragment merge.
"""

from __future__ import annotations

import collections
import gzip
import io
import json
import pathlib
import re
import sys
from dataclasses import dataclass
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nbt_io  # noqa: E402

DATA_VERSION = 5136
MOD_ID = "latexcraft"

MOD_ROOT = SCRIPT_DIR.parent
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / MOD_ID
ASSETS_ROOT = RES_ROOT / "assets" / MOD_ID
FRAGMENT_PATH = SCRIPT_DIR / "v3_fragments" / "lc2_str_small_20.json"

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

# Exact blockstate property contracts for every block family used in our templates.
# Used to validate every emitted palette entry against MC 26.4 & Wave 1 Java definitions.
AQUATIC_FLUIDLOGGED_DECOR = {
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
}

V3_DECOR_STANDARD = {
    "latexcraft:v3_decor_obsidian_brazier_black",
    "latexcraft:v3_decor_obsidian_brazier_crimson",
    "latexcraft:v3_decor_obsidian_brazier_cyan",
    "latexcraft:v3_decor_fanatic_banner_totem",
    "latexcraft:v3_decor_emissive_rune_pedestal",
    "latexcraft:v3_decor_chain_censer",
    "latexcraft:v3_decor_rose_window",
    "latexcraft:v3_decor_fanatic_effigy_statue",
    "latexcraft:v3_decor_ritual_offering_basin",
    "latexcraft:v3_decor_conduit_obelisk",
    "latexcraft:v3_decor_wall_sconce_molten",
    "latexcraft:v3_decor_wall_sconce_biolum",
    "latexcraft:v3_decor_suspended_cage_lantern",
    "latexcraft:v3_decor_ornate_temple_lectern",
    "latexcraft:v3_decor_velvet_altar_carpet",
    "latexcraft:v3_decor_pressurized_pipe_straight",
    "latexcraft:v3_decor_pressurized_pipe_elbow",
    "latexcraft:v3_decor_pressurized_pipe_valve",
    "latexcraft:v3_decor_industrial_floor_grate",
    "latexcraft:v3_decor_specimen_tube",
    "latexcraft:v3_decor_control_console",
    "latexcraft:v3_decor_hazard_beacon",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:v3_decor_hanging_hook_rack",
    "latexcraft:v3_decor_steel_strut",
    "latexcraft:v3_decor_vent_fan_louver",
    "latexcraft:v3_decor_fluid_manifold_hub",
    "latexcraft:v3_decor_crystal_resonance_bell",
    "latexcraft:v3_decor_molten_crucible_vat",
    "latexcraft:v3_decor_petrified_tendril_arch",
    "latexcraft:v3_decor_ancient_seal_monolith",
    "latexcraft:v3_decor_boss_trophy_plinth",
    "latexcraft:v3_decor_bone_rubber_chandelier",
    "latexcraft:v3_decor_cracked_vault_lockbox",
    "latexcraft:v3_decor_illuminated_waystone",
}

POINTED_STALACTITES = {
    "latexcraft:v3_geo_spire_emissive_obsidian_needle",
    "latexcraft:v3_geo_spire_rubber_stalactite",
    "latexcraft:v3_geo_spire_rubber_stalagmite",
    "latexcraft:v3_geo_spire_abyssal_glow_fang",
}

TAPERED_SPIRES = {
    "latexcraft:v3_geo_spire_vulcanized_base",
    "latexcraft:v3_geo_spire_vulcanized_shaft",
    "latexcraft:v3_geo_spire_vulcanized_tip",
    "latexcraft:v3_geo_spire_molten_vein_spike",
    "latexcraft:v3_geo_spire_crystal_crowned_pinnacle",
    "latexcraft:v3_geo_spire_twisted_basalt_fang",
    "latexcraft:v3_geo_spire_thermal_chimney_vent",
    "latexcraft:v3_geo_spire_emissive_vein_shaft",
}

STACKED_OR_VINE_FLORA = {
    "latexcraft:v3_flora_aqua_neon_kelp",
    "latexcraft:v3_flora_aqua_phosphor_sea_fan",
    "latexcraft:v3_flora_spire_sulfur_reed",
    "latexcraft:v3_flora_vine_dripping_black",
    "latexcraft:v3_flora_vine_white_silk",
    "latexcraft:v3_flora_vine_glowing_spore",
    "latexcraft:v3_flora_vine_crystal_beaded",
    "latexcraft:v3_flora_vine_thorny_rubber",
    "latexcraft:v3_flora_vine_biolum_curtain",
    "latexcraft:banyan_rubber_aerial_root",
    "latexcraft:weeping_white_latex_vine",
}

SIMPLE_FLUIDLOG_FLORA = {
    "latexcraft:v3_flora_aqua_abyssal_anemone",
    "latexcraft:v3_flora_aqua_glowing_coral_branch",
    "latexcraft:v3_flora_aqua_jelly_bloom",
    "latexcraft:v3_flora_aqua_opalescent_seagrass",
    "latexcraft:v3_flora_aqua_star_polyp_mat",
    "latexcraft:v3_flora_aqua_thermal_tube_worm",
    "latexcraft:v3_flora_bush_amber_bud",
    "latexcraft:v3_flora_bush_glossy_thorn",
    "latexcraft:v3_flora_bush_rubber_berry",
    "latexcraft:v3_flora_bush_velvet_hedgerow",
    "latexcraft:v3_flora_bush_volcanic_cinder",
    "latexcraft:v3_flora_bush_weeping_sap",
    "latexcraft:v3_flora_fern_crimson",
    "latexcraft:v3_flora_fern_curled",
    "latexcraft:v3_flora_fern_dewy",
    "latexcraft:v3_flora_fern_ivory",
    "latexcraft:v3_flora_fern_short",
    "latexcraft:v3_flora_fern_tall",
    "latexcraft:v3_flora_fungi_biolum_cluster",
    "latexcraft:v3_flora_fungi_cave_umbrella",
    "latexcraft:v3_flora_fungi_cyan_lantern",
    "latexcraft:v3_flora_fungi_molten_cap",
    "latexcraft:v3_flora_fungi_violet_parasol",
    "latexcraft:v3_flora_spire_ash_succulent",
    "latexcraft:v3_flora_spire_ember_thistle",
    "latexcraft:v3_flora_spire_glass_orchid",
    "latexcraft:v3_flora_spire_magma_bloom",
    "latexcraft:v3_flora_spire_obsidian_thorn",
    "latexcraft:tendril_mangrove_roots",
}

LIQUID_BLOCKS = {
    "latexcraft:molten_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
    "latexcraft:liquid_latex_block",
    "minecraft:water",
}

PILLAR_BLOCKS = {
    "latexcraft:v3_struct_abyssal_sanctuary_pillar",
    "latexcraft:v3_struct_caldera_arena_pillar",
    "latexcraft:v3_struct_citadel_reinforced_column",
    "latexcraft:v3_struct_fluted_temple_column",
    "latexcraft:v3_struct_hazard_steel_girder",
    "minecraft:bone_block",
}

WALL_MOUNTED_DECOR = {
    "latexcraft:v3_decor_wall_sconce_molten",
    "latexcraft:v3_decor_wall_sconce_biolum",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:v3_decor_vent_fan_louver",
    "latexcraft:v3_decor_emergency_shutoff_lever",
    "latexcraft:v3_flora_fungi_crimson_shelf",
}

HANGING_DECOR = {
    "latexcraft:v3_decor_chain_censer",
    "latexcraft:v3_decor_suspended_cage_lantern",
    "latexcraft:v3_decor_bone_rubber_chandelier",
    "latexcraft:v3_decor_hanging_hook_rack",
}

VALID_VANILLA_BLOCKS = {
    "minecraft:air",
    "minecraft:structure_void",
    "minecraft:chest",
    "minecraft:iron_chain",
    "minecraft:lantern",
    "minecraft:soul_lantern",
    "minecraft:anvil",
    "minecraft:cauldron",
    "minecraft:bone_block",
    "minecraft:lightning_rod",
    "minecraft:iron_bars",
    "minecraft:obsidian",
    "minecraft:crying_obsidian",
    "minecraft:gilded_blackstone",
    "minecraft:tinted_glass",
}

VALID_VANILLA_ITEMS = {
    "minecraft:iron_ingot",
    "minecraft:gold_ingot",
    "minecraft:copper_ingot",
    "minecraft:diamond",
    "minecraft:emerald",
    "minecraft:amethyst_shard",
    "minecraft:prismarine_crystals",
    "minecraft:prismarine_shard",
    "minecraft:glow_ink_sac",
    "minecraft:obsidian",
    "minecraft:crying_obsidian",
    "minecraft:bone",
    "minecraft:bone_meal",
    "minecraft:coal",
    "minecraft:quartz",
    "minecraft:redstone",
    "minecraft:lapis_lazuli",
    "minecraft:blaze_powder",
    "minecraft:magma_cream",
    "minecraft:slime_ball",
    "minecraft:glow_berries",
    "minecraft:moss_block",
    "minecraft:soul_lantern",
    "minecraft:lantern",
    "minecraft:iron_chain",
    "minecraft:spyglass",
    "minecraft:compass",
    "minecraft:clock",
    "minecraft:golden_apple",
    "minecraft:experience_bottle",
    "minecraft:name_tag",
    "minecraft:nautilus_shell",
    "minecraft:heart_of_the_sea",
    "minecraft:sea_lantern",
    "minecraft:honeycomb",
    "minecraft:book",
    "minecraft:paper",
    "minecraft:ender_pearl",
    "minecraft:phantom_membrane",
    "minecraft:fire_charge",
    "minecraft:bucket",
    "minecraft:raw_iron",
    "minecraft:raw_gold",
    "minecraft:raw_copper",
    "minecraft:echo_shard",
    "minecraft:glowstone_dust",
}

FORBIDDEN_BOSS_ITEMS = {
    "latexcraft:latex_tree_seeds",
    "latexcraft:latex_tree_sapling",
    "latexcraft:latex_tree_fruit_block",
    "latexcraft:sovereign_abyssal_crown",
    "latexcraft:broodmother_crystal_heart",
    "latexcraft:architect_prime_core",
    "latexcraft:crimson_seraph_halo",
}


def is_full_solid_cube(bid: str, props: dict[str, str]) -> bool:
    if bid in ("minecraft:air", "minecraft:structure_void") or bid in LIQUID_BLOCKS:
        return False
    if bid in AQUATIC_FLUIDLOGGED_DECOR or bid in V3_DECOR_STANDARD:
        return False
    if bid in POINTED_STALACTITES or bid in TAPERED_SPIRES or bid in STACKED_OR_VINE_FLORA or bid in SIMPLE_FLUIDLOG_FLORA:
        return False
    if bid in ("latexcraft:v3_decor_pressurized_pipe", "latexcraft:v3_decor_bulkhead_door", "latexcraft:v3_decor_emergency_shutoff_lever"):
        return False
    if bid in ("latexcraft:v3_flora_fungi_crimson_shelf", "latexcraft:latex_goo_trap", "latexcraft:pressure_goo_mine"):
        return False
    if bid in ("minecraft:chest", "minecraft:iron_chain", "minecraft:lantern", "minecraft:soul_lantern", "minecraft:anvil", "minecraft:cauldron", "minecraft:lightning_rod", "minecraft:iron_bars"):
        return False
    if bid.startswith("latexcraft:v3_geo_gem_") and not bid.endswith("_budding_core"):
        return False
    if bid.endswith("_stairs") or bid.endswith("_wall") or bid.endswith("_fence") or bid.endswith("_fence_gate") or bid.endswith("_door") or bid.endswith("_trapdoor"):
        return False
    if bid.endswith("_slab"):
        return props.get("type") == "double"
    if bid == "latexcraft:v3_struct_scorched_chrome_grating":
        return False
    return True


def is_pipe_connectable(bid: str) -> bool:
    return bid in (
        "latexcraft:v3_decor_pressurized_pipe",
        "latexcraft:v3_decor_pressurized_pipe_straight",
        "latexcraft:v3_decor_pressurized_pipe_elbow",
        "latexcraft:v3_decor_pressurized_pipe_valve",
        "latexcraft:v3_decor_fluid_manifold_hub",
        "latexcraft:v3_decor_specimen_tube",
    )


class SmallStructureBuilder:
    """Voxel builder with automatic wall/fence/bar/pipe solvers and strict fluid-logging."""

    def __init__(self, name: str, sx: int, sy: int, sz: int, *, aquatic: bool = False, underground: bool = False):
        self.name = name
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.aquatic = aquatic
        self.underground = underground
        self.grid: dict[tuple[int, int, int], tuple[str, dict[str, str], nbt_io.NbtTag | None]] = {}

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

    def clear(self, x: int, y: int, z: int) -> None:
        self.grid.pop((x, y, z), None)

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
            raise IndexError(f"{self.name}: ({x},{y},{z}) out of bounds ({self.sx},{self.sy},{self.sz})")
        p = dict(props or {})
        # Enforce default properties on known stateful blocks so palette is always 100% complete
        if bid in LIQUID_BLOCKS:
            p.setdefault("level", "0")
        elif bid in PILLAR_BLOCKS or bid.endswith("_log") or bid.endswith("_wood"):
            p.setdefault("axis", "y")
        elif bid.endswith("_leaves"):
            p.setdefault("distance", "7")
            p.setdefault("persistent", "true")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid.endswith("_stairs"):
            p.setdefault("facing", "north")
            p.setdefault("half", "bottom")
            p.setdefault("shape", "straight")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid.endswith("_slab"):
            p.setdefault("type", "bottom")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid.endswith("_wall"):
            p.setdefault("north", "none")
            p.setdefault("south", "none")
            p.setdefault("east", "none")
            p.setdefault("west", "none")
            p.setdefault("up", "true")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid.endswith("_fence"):
            p.setdefault("north", "false")
            p.setdefault("south", "false")
            p.setdefault("east", "false")
            p.setdefault("west", "false")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid.endswith("_trapdoor"):
            p.setdefault("facing", "north")
            p.setdefault("half", "bottom")
            p.setdefault("open", "false")
            p.setdefault("powered", "false")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid == "latexcraft:v3_struct_scorched_chrome_grating":
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid == "latexcraft:v3_struct_arena_sealed_trim":
            p.setdefault("sealed", "false")
        elif bid in AQUATIC_FLUIDLOGGED_DECOR:
            p.setdefault("facing", "north")
            p.setdefault("mode", "1")
            if self.aquatic:
                p.setdefault("waterlogged", "false")
                p.setdefault("latex_fluid", "black_latex")
            else:
                p.setdefault("waterlogged", "false")
                p.setdefault("latex_fluid", "none")
        elif bid in V3_DECOR_STANDARD:
            p.setdefault("facing", "north")
            p.setdefault("mode", "1")
            p.setdefault("waterlogged", "false")
        elif bid == "latexcraft:v3_decor_pressurized_pipe":
            for d in ("north", "south", "east", "west", "up", "down"):
                p.setdefault(d, "false")
            p.setdefault("pressurized", "true")
            p.setdefault("waterlogged", "false")
        elif bid == "latexcraft:v3_decor_emergency_shutoff_lever":
            p.setdefault("facing", "north")
            p.setdefault("powered", "false")
            p.setdefault("waterlogged", "false")
        elif bid in POINTED_STALACTITES:
            p.setdefault("hanging", "false")
            p.setdefault("waterlogged", "false")
            p.setdefault("latex_fluid", "black_latex" if self.aquatic else "none")
        elif bid in TAPERED_SPIRES or bid in SIMPLE_FLUIDLOG_FLORA:
            p.setdefault("waterlogged", "false")
            p.setdefault("latex_fluid", "black_latex" if self.aquatic else "none")
        elif bid in STACKED_OR_VINE_FLORA:
            p.setdefault("part", "single")
            p.setdefault("waterlogged", "false")
            p.setdefault("latex_fluid", "black_latex" if self.aquatic else "none")
        elif bid == "latexcraft:v3_flora_fungi_crimson_shelf":
            p.setdefault("facing", "north")
            p.setdefault("waterlogged", "false")
            p.setdefault("latex_fluid", "black_latex" if self.aquatic else "none")
        elif bid.startswith("latexcraft:v3_geo_gem_") and not bid.endswith("_budding_core"):
            p.setdefault("facing", "up")
            p.setdefault("waterlogged", "false")
            p.setdefault("latex_fluid", "black_latex" if self.aquatic else "none")
        elif bid == "latexcraft:latex_goo_trap":
            p.setdefault("temporary", "false")
        elif bid == "minecraft:iron_chain":
            p.setdefault("axis", "y")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid in ("minecraft:lantern", "minecraft:soul_lantern"):
            p.setdefault("hanging", "false")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid == "minecraft:lightning_rod":
            p.setdefault("facing", "up")
            p.setdefault("powered", "false")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid == "minecraft:anvil":
            p.setdefault("facing", "north")
        elif bid == "minecraft:iron_bars":
            for d in ("north", "south", "east", "west"):
                p.setdefault(d, "false")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")
        elif bid == "minecraft:chest":
            p.setdefault("facing", "south")
            p.setdefault("type", "single")
            p.setdefault("waterlogged", "true" if self.aquatic else "false")

        self.grid[(x, y, z)] = (bid, p, be_nbt)

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str]] | None:
        cell = self.grid.get((x, y, z))
        if cell is None:
            return None
        return cell[0], cell[1]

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
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                for x in range(x0, x1 + 1):
                    self.set(x, y, z, bid, props)

    def fill_air(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                for x in range(x0, x1 + 1):
                    if self.aquatic:
                        self.clear(x, y, z)
                    else:
                        self.set(x, y, z, "minecraft:air")

    def place_chest(self, x: int, y: int, z: int, facing: str, loot_table_id: str) -> None:
        be = nbt_io.nbt_compound({
            "id": nbt_io.nbt_str("minecraft:chest"),
            "LootTable": nbt_io.nbt_str(loot_table_id),
        })
        self.set(
            x,
            y,
            z,
            "minecraft:chest",
            {"facing": facing, "type": "single", "waterlogged": "true" if self.aquatic else "false"},
            be_nbt=be,
        )

    def place_door(self, x: int, y: int, z: int, bid: str, facing: str, hinge: str = "left") -> None:
        self.set(x, y, z, bid, {"facing": facing, "half": "lower", "hinge": hinge, "open": "false", "powered": "false"})
        self.set(x, y + 1, z, bid, {"facing": facing, "half": "upper", "hinge": hinge, "open": "false", "powered": "false"})

    def place_stacked_flora(self, x: int, y_bottom: int, z: int, bid: str, height: int) -> None:
        if height <= 1:
            self.set(x, y_bottom, z, bid, {"part": "single"})
            return
        for i in range(height):
            part = "bottom" if i == 0 else ("top" if i == height - 1 else "middle")
            self.set(x, y_bottom + i, z, bid, {"part": part})

    def place_hanging_vine(self, x: int, y_top: int, z: int, bid: str, length: int) -> None:
        if length <= 1:
            self.set(x, y_top, z, bid, {"part": "single"})
            return
        for i in range(length):
            part = "top" if i == 0 else ("bottom" if i == length - 1 else "middle")
            self.set(x, y_top - i, z, bid, {"part": part})

    def build_skirt_rect(
        self,
        x0: int,
        z0: int,
        x1: int,
        z1: int,
        top_y: int,
        outer_block: str,
        core_block: str,
        accent_block: str | None = None,
    ) -> None:
        """Builds a solid terrain-hugging foundation skirt from y=0..top_y (depth = top_y + 1)."""
        for y in range(0, top_y + 1):
            for z in range(z0, z1 + 1):
                for x in range(x0, x1 + 1):
                    on_edge = x in (x0, x1) or z in (z0, z1)
                    if on_edge:
                        if accent_block and ((x + y + z) % 3 == 0) and y < top_y:
                            self.set(x, y, z, accent_block)
                        else:
                            self.set(x, y, z, outer_block)
                    else:
                        self.set(x, y, z, core_block)

    def build_skirt_octagon(
        self,
        cx: int,
        cz: int,
        radius: int,
        top_y: int,
        outer_block: str,
        core_block: str,
        accent_block: str | None = None,
    ) -> None:
        """Builds a solid octagonal foundation skirt from y=0..top_y."""
        for y in range(0, top_y + 1):
            for z in range(cz - radius, cz + radius + 1):
                for x in range(cx - radius, cx + radius + 1):
                    dx, dz = abs(x - cx), abs(z - cz)
                    if dx + dz <= int(radius * 1.55):
                        on_edge = dx == radius or dz == radius or (dx + dz == int(radius * 1.55))
                        if on_edge:
                            if accent_block and ((x + y + z) % 3 == 0) and y < top_y:
                                self.set(x, y, z, accent_block)
                            else:
                                self.set(x, y, z, outer_block)
                        else:
                            self.set(x, y, z, core_block)

    def solve_connections(self) -> None:
        """Solves exact MC 26.4 neighbor connections for walls, fences, bars, and pipes."""
        snapshot = dict(self.grid)
        for (x, y, z), (bid, props, be_nbt) in snapshot.items():
            if bid.endswith("_wall"):
                new_p = dict(props)
                above = snapshot.get((x, y + 1, z))
                above_solid = above is not None and is_full_solid_cube(above[0], above[1])
                conns = []
                for d in ("north", "south", "east", "west"):
                    dx, dy, dz = DIR_DELTA[d]
                    nb = snapshot.get((x + dx, y + dy, z + dz))
                    if nb is not None and (is_full_solid_cube(nb[0], nb[1]) or nb[0].endswith("_wall")):
                        new_p[d] = "tall" if above_solid else "low"
                        conns.append(d)
                    else:
                        new_p[d] = "none"
                straight = (set(conns) == {"north", "south"}) or (set(conns) == {"east", "west"})
                has_post_above = above is not None and above[0] not in ("minecraft:air", "minecraft:structure_void")
                new_p["up"] = "true" if (not straight or has_post_above) else "false"
                self.grid[(x, y, z)] = (bid, new_p, be_nbt)
            elif bid.endswith("_fence") or bid == "minecraft:iron_bars":
                new_p = dict(props)
                for d in ("north", "south", "east", "west"):
                    dx, dy, dz = DIR_DELTA[d]
                    nb = snapshot.get((x + dx, y + dy, z + dz))
                    connects = nb is not None and (
                        is_full_solid_cube(nb[0], nb[1])
                        or nb[0] == bid
                        or nb[0].endswith("_fence")
                        or nb[0].endswith("_fence_gate")
                    )
                    new_p[d] = "true" if connects else "false"
                self.grid[(x, y, z)] = (bid, new_p, be_nbt)
            elif bid == "latexcraft:v3_decor_pressurized_pipe":
                new_p = dict(props)
                for d in ("north", "south", "east", "west", "up", "down"):
                    dx, dy, dz = DIR_DELTA[d]
                    nb = snapshot.get((x + dx, y + dy, z + dz))
                    connects = nb is not None and (is_pipe_connectable(nb[0]) or is_full_solid_cube(nb[0], nb[1]))
                    new_p[d] = "true" if connects else "false"
                self.grid[(x, y, z)] = (bid, new_p, be_nbt)

    def to_nbt_file(self) -> nbt_io.NbtFile:
        self.solve_connections()
        palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        palette_tags: list[nbt_io.NbtTag] = []

        def ensure_pal(bid: str, props: dict[str, str]) -> int:
            key = (bid, tuple(sorted((k, str(v)) for k, v in props.items())))
            if key in palette_index:
                return palette_index[key]
            entry: dict[str, nbt_io.NbtTag] = {"id": nbt_io.nbt_str(bid)}
            if props:
                entry["properties"] = nbt_io.nbt_compound(
                    {k: nbt_io.nbt_str(str(v)) for k, v in sorted(props.items())}
                )
            idx = len(palette_tags)
            palette_tags.append(nbt_io.nbt_compound(entry))
            palette_index[key] = idx
            return idx

        block_tags: list[nbt_io.NbtTag] = []
        for (x, y, z) in sorted(self.grid.keys(), key=lambda p: (p[1], p[2], p[0])):
            bid, props, be_nbt = self.grid[(x, y, z)]
            st = ensure_pal(bid, props)
            bm: dict[str, nbt_io.NbtTag] = {
                "pos": nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(x), nbt_io.nbt_int(y), nbt_io.nbt_int(z)]),
                "state": nbt_io.nbt_int(st),
            }
            if be_nbt is not None:
                bm["nbt"] = be_nbt
            block_tags.append(nbt_io.nbt_compound(bm))

        root = nbt_io.nbt_compound({
            "DataVersion": nbt_io.nbt_int(DATA_VERSION),
            "size": nbt_io.nbt_list(nbt_io.TAG_INT, [nbt_io.nbt_int(self.sx), nbt_io.nbt_int(self.sy), nbt_io.nbt_int(self.sz)]),
            "palette": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, palette_tags),
            "blocks": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, block_tags),
            "entities": nbt_io.nbt_list(nbt_io.TAG_COMPOUND, []),
        })
        return nbt_io.NbtFile(root_name="", root=root, compressed=True)


# =============================================================================
# 20 HANDCRAFTED SMALL STRUCTURE ARCHITECTURES (4 PER THEME x 5 THEMES)
# =============================================================================

# --- VOLCANIC (4) ---

def build_molten_vent_shrine(loot: str) -> SmallStructureBuilder:
    # 11x14x11, 5-block deep skirt (y=0..4), shrine floor at y=5
    b = SmallStructureBuilder("v3_str_sm_molten_vent_shrine", 11, 14, 11)
    # Deep stepped foundation skirt y=0..4
    b.build_skirt_rect(1, 1, 9, 9, 4, "latexcraft:v3_struct_obsidian_latex_fortress_brick", "latexcraft:v3_geo_rock_basalt_rubber", "latexcraft:v3_geo_rock_fractured_basalt")
    # Outer buttress corners anchored from y=0..5
    for cx in (0, 10):
        for cz in (2, 8):
            b.fill(cx, 0, cz, cx, 4, cz, "latexcraft:v3_geo_rock_basalt_rubber")
            b.set(cx, 5, cz, "latexcraft:v3_struct_obsidian_fortress_slab", {"type": "bottom"})
    for cz in (0, 10):
        for cx in (2, 8):
            b.fill(cx, 0, cz, cx, 4, cz, "latexcraft:v3_geo_rock_basalt_rubber")
            b.set(cx, 5, cz, "latexcraft:v3_struct_obsidian_fortress_slab", {"type": "bottom"})

    # Floor paving at y=4..5
    b.fill(1, 5, 1, 9, 5, 9, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.fill(2, 5, 2, 8, 5, 8, "latexcraft:v3_struct_molten_veined_basalt_brick")
    b.fill(3, 5, 3, 7, 5, 7, "latexcraft:v3_struct_crimson_rune_tile")
    # Recessed molten latex crucible pool at y=5 (solid floor below at y=4)
    for x in range(4, 7):
        for z in range(4, 7):
            b.set(x, 5, z, "latexcraft:molten_latex_block", {"level": "0"})
    # Central pedestal rising out of molten pool
    b.set(5, 5, 5, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.set(5, 6, 5, "latexcraft:v3_decor_molten_crucible_vat", {"facing": "south", "mode": "1"})
    # Safety grating walkways over molten edges
    for x, z in ((5, 4), (5, 6), (4, 5), (6, 5)):
        b.set(x, 6, z, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "false"})

    # 4 corner Caldera Arena Pillars (y=6..10)
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.fill(cx, 6, cz, cx, 10, cz, "latexcraft:v3_struct_caldera_arena_pillar", {"axis": "y"})
        b.set(cx, 11, cz, "latexcraft:v3_struct_chiseled_sovereign_keystone")
        b.set(cx, 12, cz, "latexcraft:v3_geo_spire_molten_vein_spike")

    # Cardinal low parapet walls + entry steps
    for x in (3, 7):
        b.set(x, 6, 2, "latexcraft:v3_struct_obsidian_fortress_wall")
        b.set(x, 6, 8, "latexcraft:v3_struct_obsidian_fortress_wall")
    for z in (3, 7):
        b.set(2, 6, z, "latexcraft:v3_struct_obsidian_fortress_wall")
        b.set(8, 6, z, "latexcraft:v3_struct_obsidian_fortress_wall")
    # Stepped entrance stairs on all 4 sides
    for x in (4, 5, 6):
        b.set(x, 5, 1, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "south", "half": "bottom"})
        b.set(x, 5, 9, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "north", "half": "bottom"})
    for z in (4, 5, 6):
        b.set(1, 5, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "east", "half": "bottom"})
        b.set(9, 5, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "west", "half": "bottom"})

    # Canopy beam frame y=10..11 + pyramidal roof + thermal chimney apex
    for x in range(2, 9):
        b.set(x, 10, 2, "latexcraft:v3_struct_gothic_arch_trim")
        b.set(x, 10, 8, "latexcraft:v3_struct_gothic_arch_trim")
    for z in range(2, 9):
        b.set(2, 10, z, "latexcraft:v3_struct_gothic_arch_trim")
        b.set(8, 10, z, "latexcraft:v3_struct_gothic_arch_trim")
    # Re-stamp pillar tops at corners so pillars stay continuous
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.set(cx, 10, cz, "latexcraft:v3_struct_caldera_arena_pillar", {"axis": "y"})

    # Roof ring at y=11 (stairs sloping inward)
    for x in range(3, 8):
        b.set(x, 11, 2, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "south", "half": "bottom"})
        b.set(x, 11, 8, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "north", "half": "bottom"})
    for z in range(3, 8):
        b.set(2, 11, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "east", "half": "bottom"})
        b.set(8, 11, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "west", "half": "bottom"})
    b.fill(3, 11, 3, 7, 11, 7, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.fill(4, 12, 4, 6, 12, 6, "latexcraft:v3_struct_molten_veined_basalt_brick")
    b.set(5, 13, 5, "latexcraft:v3_geo_spire_thermal_chimney_vent")

    # Hanging chain censer beneath roof & wall sconces on pillars
    b.set(5, 10, 5, "minecraft:iron_chain", {"axis": "y"})
    b.set(5, 9, 5, "latexcraft:v3_decor_chain_censer", {"facing": "south", "mode": "1"})
    b.set(3, 8, 2, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "east", "mode": "1"})
    b.set(7, 8, 2, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "west", "mode": "1"})
    # Corner braziers & vulcanite gem accents
    b.set(1, 6, 1, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "south", "mode": "1"})
    b.set(9, 6, 9, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "north", "mode": "1"})
    b.set(1, 6, 9, "latexcraft:v3_geo_gem_vulcanite_cluster_medium", {"facing": "up"})
    b.set(9, 6, 1, "latexcraft:v3_geo_gem_vulcanite_cluster_medium", {"facing": "up"})

    # Offering chest on raised north dais (clear headroom above)
    b.set(5, 6, 2, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.place_chest(5, 7, 2, "south", loot)
    return b


def build_emissive_spire_waystone(loot: str) -> SmallStructureBuilder:
    # 9x17x9, 5-block deep octagonal volcanic mound + towering glowing needle spire
    b = SmallStructureBuilder("v3_str_sm_emissive_spire_waystone", 9, 17, 9)
    b.build_skirt_octagon(4, 4, 4, 4, "latexcraft:v3_geo_rock_fractured_basalt", "latexcraft:v3_geo_rock_rough_vulcanized", "latexcraft:v3_geo_rock_molten_veined")
    # Stepped terrace y=5
    b.fill(2, 5, 2, 6, 5, 6, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.fill(3, 5, 3, 5, 5, 5, "latexcraft:v3_struct_molten_veined_basalt_brick")
    for x in (3, 4, 5):
        b.set(x, 5, 1, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "south", "half": "bottom"})
        b.set(x, 5, 7, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "north", "half": "bottom"})
    for z in (3, 4, 5):
        b.set(1, 5, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "east", "half": "bottom"})
        b.set(7, 5, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "west", "half": "bottom"})

    # Central stepped basalt-obsidian monolith core y=6..10
    b.fill(3, 6, 3, 5, 7, 5, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.set(4, 6, 4, "latexcraft:v3_geo_rock_emissive_cracked")
    b.set(4, 7, 4, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    b.set(4, 8, 4, "latexcraft:v3_struct_caldera_arena_pillar", {"axis": "y"})
    b.set(4, 9, 4, "latexcraft:v3_struct_caldera_arena_pillar", {"axis": "y"})
    b.set(4, 10, 4, "latexcraft:v3_struct_crimson_rune_tile")
    # Towering sculpted V3 spire pinnacle y=11..16
    b.set(4, 11, 4, "latexcraft:v3_geo_spire_vulcanized_base")
    b.set(4, 12, 4, "latexcraft:v3_geo_spire_emissive_vein_shaft")
    b.set(4, 13, 4, "latexcraft:v3_geo_spire_emissive_vein_shaft")
    b.set(4, 14, 4, "latexcraft:v3_geo_spire_vulcanized_shaft")
    b.set(4, 15, 4, "latexcraft:v3_geo_spire_emissive_obsidian_needle", {"hanging": "false"})
    b.set(4, 16, 4, "latexcraft:v3_geo_spire_vulcanized_tip")

    # 4 buttress fins & side crystal fangs
    for dx, dz, face in ((0, -1, "north"), (0, 1, "south"), (1, 0, "east"), (-1, 0, "west")):
        b.set(4 + dx, 8, 4 + dz, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        b.set(4 + dx, 9, 4 + dz, "latexcraft:v3_struct_obsidian_fortress_wall")
        b.set(4 + dx, 10, 4 + dz, "latexcraft:v3_geo_spire_molten_vein_spike")
    # Diagonal obsidian needles & cinnabar clusters
    for cx, cz in ((2, 2), (6, 2), (2, 6), (6, 6)):
        b.set(cx, 6, cz, "latexcraft:v3_struct_obsidian_fortress_wall")
        b.set(cx, 7, cz, "latexcraft:v3_geo_spire_twisted_basalt_fang")

    # Front waystone altar & rear seal monolith
    b.set(4, 6, 6, "latexcraft:v3_decor_illuminated_waystone", {"facing": "south", "mode": "1"})
    b.set(4, 6, 2, "latexcraft:v3_decor_ancient_seal_monolith", {"facing": "north", "mode": "1"})
    b.set(2, 6, 4, "latexcraft:v3_decor_obsidian_brazier_black", {"facing": "west", "mode": "1"})
    b.set(6, 6, 4, "latexcraft:v3_decor_obsidian_brazier_black", {"facing": "east", "mode": "1"})
    b.set(3, 8, 3, "latexcraft:v3_geo_gem_cinnabar_cluster_large", {"facing": "up"})
    b.set(5, 8, 5, "latexcraft:v3_geo_gem_cinnabar_cluster_large", {"facing": "up"})

    # Traveler's stash chest tucked cleanly on south-east plinth
    b.place_chest(6, 6, 5, "east", loot)
    return b


def build_obsidian_lava_obelisk(loot: str) -> SmallStructureBuilder:
    # 9x16x9, 5-block deep skirt, sunken molten-latex moat bridged by grating, tall rune obelisk
    b = SmallStructureBuilder("v3_str_sm_obsidian_lava_obelisk", 9, 16, 9)
    b.build_skirt_rect(0, 0, 8, 8, 4, "latexcraft:v3_struct_obsidian_latex_fortress_brick", "latexcraft:v3_geo_rock_basalt_rubber", "latexcraft:v3_geo_rock_obsidian_cobble")

    # Outer rim y=5
    for i in range(9):
        b.set(i, 5, 0, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        b.set(i, 5, 8, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        b.set(0, 5, i, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        b.set(8, 5, i, "latexcraft:v3_struct_obsidian_latex_fortress_brick")

    # Recessed molten black latex channel at y=5 (solid floor at y=4)
    for x in range(1, 8):
        for z in range(1, 8):
            b.set(x, 5, z, "latexcraft:molten_latex_block", {"level": "0"})

    # Central 3x3 obelisk island y=5..7
    b.fill(3, 5, 3, 5, 6, 5, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    # 4 cardinal safe scorched-chrome grating bridges across the molten moat
    for x, z in ((4, 1), (4, 2), (4, 6), (4, 7), (1, 4), (2, 4), (6, 4), (7, 4)):
        b.set(x, 5, z, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
        b.set(x, 6, z, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "false"})

    # Central obelisk shaft y=7..15 with alcove at y=7..8 facing south for chest
    b.fill(3, 7, 3, 5, 9, 5, "latexcraft:v3_struct_obsidian_latex_fortress_brick")
    b.set(4, 7, 5, "minecraft:air")
    b.set(4, 8, 5, "minecraft:air")
    b.place_chest(4, 7, 5, "south", loot)
    b.set(4, 9, 5, "latexcraft:v3_struct_gothic_arch_trim")

    # Glowing rune ring y=10 + tapered upper monolith y=11..15
    for x in range(3, 6):
        for z in range(3, 6):
            if (x, z) in ((3, 3), (5, 3), (3, 5), (5, 5)):
                b.set(x, 10, z, "latexcraft:v3_struct_obsidian_fortress_stairs", {"facing": "south" if z == 3 else "north", "half": "bottom"})
            else:
                b.set(x, 10, z, "latexcraft:v3_struct_crimson_rune_tile")
    b.set(4, 11, 4, "latexcraft:v3_struct_temple_monolith_block")
    b.set(4, 12, 4, "latexcraft:v3_struct_molten_veined_basalt_brick")
    b.set(4, 13, 4, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    b.set(4, 14, 4, "latexcraft:v3_geo_spire_vulcanized_shaft")
    b.set(4, 15, 4, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")

    # Side conduit obelisk & ritual props on rim corners
    b.set(0, 6, 0, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "south", "mode": "1"})
    b.set(8, 6, 0, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "south", "mode": "1"})
    b.set(0, 6, 8, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "north", "mode": "1"})
    b.set(8, 6, 8, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "north", "mode": "1"})
    b.set(4, 6, 0, "latexcraft:v3_decor_conduit_obelisk", {"facing": "north", "mode": "1"})
    b.set(0, 6, 4, "latexcraft:v3_decor_ritual_offering_basin", {"facing": "west", "mode": "1"})
    b.set(8, 6, 4, "latexcraft:v3_decor_ritual_offering_basin", {"facing": "east", "mode": "1"})
    return b


def build_cinder_explorer_camp(loot: str) -> SmallStructureBuilder:
    # 13x12x11, 5-block deep battered ash/cobble terrace, reinforced expedition lean-to + forge
    b = SmallStructureBuilder("v3_str_sm_cinder_explorer_camp", 13, 12, 11)
    b.build_skirt_rect(0, 0, 12, 10, 4, "latexcraft:v3_geo_rock_obsidian_cobble", "latexcraft:v3_geo_rock_ash_dusted", "latexcraft:v3_geo_rock_fractured_basalt")
    # Camp ground paving at y=5
    b.fill(0, 5, 0, 12, 5, 10, "latexcraft:v3_geo_rock_ash_dusted")
    b.fill(1, 5, 1, 11, 5, 9, "latexcraft:v3_geo_rock_obsidian_cobble")
    b.fill(2, 5, 2, 7, 5, 8, "latexcraft:v3_struct_chrome_deck_tile")

    # Reinforced expedition shelter on west side (x=1..6, z=1..8)
    # Corner girders & ash pine log posts y=6..9
    for cx, cz in ((1, 1), (6, 1), (1, 8), (6, 8)):
        b.fill(cx, 6, cz, cx, 9, cz, "latexcraft:v3_struct_hazard_steel_girder", {"axis": "y"})
    # Solid west & north & south back/side walls y=6..8
    b.fill(1, 6, 2, 1, 8, 7, "latexcraft:v3_struct_riveted_ferro_plating")
    b.set(1, 7, 4, "latexcraft:v3_struct_armored_blast_window")
    b.set(1, 7, 5, "latexcraft:v3_struct_armored_blast_window")
    b.fill(2, 6, 1, 5, 8, 1, "latexcraft:ash_rubber_pine_planks")
    b.fill(2, 6, 8, 5, 8, 8, "latexcraft:ash_rubber_pine_planks")
    # Front east wall with properly framed obsidian_spirewood_door at (6, 6..7, 4)
    b.fill(6, 6, 2, 6, 8, 3, "latexcraft:obsidian_spirewood_planks")
    b.fill(6, 6, 5, 6, 8, 7, "latexcraft:obsidian_spirewood_planks")
    b.set(6, 8, 4, "latexcraft:obsidian_spirewood_planks")  # Solid lintel above door
    b.place_door(6, 6, 4, "latexcraft:obsidian_spirewood_door", "east", "left")
    b.set(6, 7, 6, "latexcraft:v3_struct_armored_blast_window")

    # Slanted riveted ferro blast roof y=9..11
    for z in range(1, 9):
        b.set(1, 10, z, "latexcraft:v3_struct_riveted_ferro_plating")
        b.set(2, 10, z, "latexcraft:v3_struct_riveted_ferro_stairs", {"facing": "west", "half": "bottom"})
        b.set(3, 10, z, "latexcraft:v3_struct_riveted_ferro_slab", {"type": "bottom"})
        b.set(4, 9, z, "latexcraft:v3_struct_riveted_ferro_plating")
        b.set(5, 9, z, "latexcraft:v3_struct_riveted_ferro_plating")
        b.set(6, 9, z, "latexcraft:v3_struct_riveted_ferro_stairs", {"facing": "west", "half": "bottom"})
        b.set(7, 9, z, "latexcraft:v3_struct_riveted_ferro_slab", {"type": "top"})
    # Roof interior ceiling support at x=2..3, y=9
    b.fill(2, 9, 1, 3, 9, 8, "latexcraft:v3_struct_acoustic_rubber_panel")

    # Interior props (x=2..5, z=2..7)
    b.place_chest(2, 6, 2, "east", loot)
    b.set(2, 6, 7, "latexcraft:v3_decor_cracked_vault_lockbox", {"facing": "east", "mode": "1"})
    b.set(4, 6, 2, "latexcraft:v3_decor_control_console", {"facing": "south", "mode": "1"})
    b.set(2, 7, 6, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "east", "mode": "1"})
    b.set(4, 8, 5, "latexcraft:v3_decor_suspended_cage_lantern", {"facing": "south", "mode": "1"})

    # Exterior camp hearth & field anvil yard (x=8..11, z=1..9)
    b.set(9, 6, 5, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "west", "mode": "1"})
    b.set(10, 6, 3, "latexcraft:v3_decor_molten_crucible_vat", {"facing": "south", "mode": "1"})
    b.set(10, 6, 7, "minecraft:anvil", {"facing": "west"})
    b.set(11, 6, 1, "latexcraft:v3_struct_hazard_steel_girder", {"axis": "y"})
    b.set(11, 7, 1, "latexcraft:v3_decor_hazard_beacon", {"facing": "south", "mode": "1"})
    b.set(11, 6, 9, "latexcraft:v3_flora_bush_volcanic_cinder")
    b.set(8, 6, 9, "latexcraft:v3_geo_rock_cinder_slab", {"type": "bottom"})
    b.set(8, 6, 1, "latexcraft:v3_flora_spire_ember_thistle")
    return b


# --- LUSH (4) ---

def build_rubber_tapper_shack(loot: str) -> SmallStructureBuilder:
    # 11x13x11, 5-block mossy stone + banyan log piling foundation, timber cabin + tapped tree
    b = SmallStructureBuilder("v3_str_sm_rubber_tapper_shack", 11, 13, 11)
    b.build_skirt_rect(1, 1, 9, 9, 4, "latexcraft:v3_geo_rock_mossy_vulcanized", "latexcraft:v3_geo_rock_rough_vulcanized", "latexcraft:banyan_rubber_log")
    b.fill(1, 5, 1, 9, 5, 9, "latexcraft:banyan_rubber_planks")

    # Cabin walls (x=2..7, z=2..8), front porch along z=8..9 and east side x=8..9
    for cx, cz in ((2, 2), (7, 2), (2, 7), (7, 7)):
        b.fill(cx, 6, cz, cx, 9, cz, "latexcraft:banyan_rubber_log", {"axis": "y"})
    b.fill(3, 6, 2, 6, 9, 2, "latexcraft:stripped_banyan_rubber_log", {"axis": "x"})
    b.fill(2, 6, 3, 2, 9, 6, "latexcraft:banyan_rubber_planks")
    b.fill(7, 6, 3, 7, 9, 6, "latexcraft:banyan_rubber_planks")
    # Front wall z=7 with framed banyan_rubber_door at x=4
    b.fill(3, 6, 7, 3, 9, 7, "latexcraft:banyan_rubber_planks")
    b.fill(5, 6, 7, 6, 9, 7, "latexcraft:banyan_rubber_planks")
    b.set(4, 8, 7, "latexcraft:stripped_banyan_rubber_log", {"axis": "x"})
    b.set(4, 9, 7, "latexcraft:banyan_rubber_planks")
    b.place_door(4, 6, 7, "latexcraft:banyan_rubber_door", "south", "left")
    # Small shuttered windows
    b.set(2, 7, 4, "latexcraft:v3_struct_abyssal_dome_glass")
    b.set(7, 7, 4, "latexcraft:v3_struct_abyssal_dome_glass")

    # Pitched gable roof y=9..12
    for z in range(1, 9):
        b.set(1, 9, z, "latexcraft:banyan_rubber_stairs", {"facing": "east", "half": "bottom"})
        b.set(8, 9, z, "latexcraft:banyan_rubber_stairs", {"facing": "west", "half": "bottom"})
        b.set(2, 10, z, "latexcraft:banyan_rubber_stairs", {"facing": "east", "half": "bottom"})
        b.set(7, 10, z, "latexcraft:banyan_rubber_stairs", {"facing": "west", "half": "bottom"})
        b.set(3, 11, z, "latexcraft:banyan_rubber_stairs", {"facing": "east", "half": "bottom"})
        b.set(6, 11, z, "latexcraft:banyan_rubber_stairs", {"facing": "west", "half": "bottom"})
        b.set(4, 11, z, "latexcraft:banyan_rubber_planks")
        b.set(5, 11, z, "latexcraft:banyan_rubber_planks")
        b.set(4, 12, z, "latexcraft:banyan_rubber_slab", {"type": "bottom"})
        b.set(5, 12, z, "latexcraft:banyan_rubber_slab", {"type": "bottom"})
    # Gable end fill at z=2 & z=7
    b.fill(3, 10, 2, 6, 10, 2, "latexcraft:banyan_rubber_planks")
    b.fill(3, 10, 7, 6, 10, 7, "latexcraft:banyan_rubber_planks")

    # Front porch railing & steps
    b.set(2, 6, 9, "latexcraft:banyan_rubber_fence")
    b.set(2, 6, 8, "latexcraft:banyan_rubber_fence")
    b.set(7, 6, 9, "latexcraft:banyan_rubber_fence")
    b.set(7, 6, 8, "latexcraft:banyan_rubber_fence")
    b.set(6, 6, 9, "latexcraft:banyan_rubber_fence")
    b.set(4, 5, 10, "latexcraft:banyan_rubber_stairs", {"facing": "north", "half": "bottom"})
    b.set(5, 5, 10, "latexcraft:banyan_rubber_stairs", {"facing": "north", "half": "bottom"})
    b.fill(4, 0, 10, 5, 4, 10, "latexcraft:v3_geo_rock_mossy_vulcanized")

    # Tapped rubber tree on east side (x=9, z=3) + sap pipe manifold & cauldron
    b.fill(9, 6, 3, 9, 10, 3, "latexcraft:banyan_rubber_log", {"axis": "y"})
    b.fill(8, 10, 2, 10, 11, 4, "latexcraft:banyan_rubber_leaves")
    b.set(9, 10, 3, "latexcraft:banyan_rubber_log", {"axis": "y"})
    b.set(8, 7, 3, "latexcraft:v3_decor_pressurized_pipe_elbow", {"facing": "west", "mode": "1"})
    b.set(8, 6, 3, "latexcraft:v3_decor_fluid_manifold_hub", {"facing": "south", "mode": "1"})
    b.set(8, 6, 4, "minecraft:cauldron")

    # Interior & lush flora detailing
    b.place_chest(3, 6, 3, "south", loot)
    b.set(6, 6, 3, "latexcraft:v3_decor_specimen_tube", {"facing": "south", "mode": "1"})
    b.set(5, 10, 5, "latexcraft:v3_decor_suspended_cage_lantern", {"facing": "south", "mode": "1"})
    b.set(3, 7, 8, "latexcraft:v3_decor_wall_sconce_biolum", {"facing": "south", "mode": "1"})
    b.set(5, 7, 8, "latexcraft:v3_decor_wall_sconce_biolum", {"facing": "south", "mode": "1"})
    b.set(1, 6, 8, "latexcraft:v3_flora_bush_rubber_berry")
    b.set(9, 6, 7, "latexcraft:v3_flora_fern_dewy")
    return b


def build_weeping_canopy_shrine(loot: str) -> SmallStructureBuilder:
    # 11x15x11, 5-block mossy ashlar base, white-bark pagoda pavilion draped with weeping vines
    b = SmallStructureBuilder("v3_str_sm_weeping_canopy_shrine", 11, 15, 11)
    b.build_skirt_octagon(5, 5, 4, 4, "latexcraft:v3_struct_vulcanized_ashlar_bricks", "latexcraft:v3_geo_rock_mossy_vulcanized", "latexcraft:v3_struct_weathered_temple_bricks")
    b.fill(2, 5, 2, 8, 5, 8, "latexcraft:v3_struct_temple_flagstone_paving")
    b.fill(3, 5, 3, 7, 5, 7, "latexcraft:weeping_white_latex_planks")
    # Stepped approaches
    for i in (4, 5, 6):
        b.set(i, 5, 1, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "south", "half": "bottom"})
        b.set(i, 5, 9, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "north", "half": "bottom"})
        b.set(1, 5, i, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "east", "half": "bottom"})
        b.set(9, 5, i, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "west", "half": "bottom"})

    # 4 weeping white latex corner columns y=6..10
    for cx, cz in ((3, 3), (7, 3), (3, 7), (7, 7)):
        b.fill(cx, 6, cz, cx, 10, cz, "latexcraft:weeping_white_latex_log", {"axis": "y"})

    # Pagoda eaves & living white leaf canopy y=10..14
    for x in range(2, 9):
        b.set(x, 10, 2, "latexcraft:weeping_white_latex_stairs", {"facing": "south", "half": "bottom"})
        b.set(x, 10, 8, "latexcraft:weeping_white_latex_stairs", {"facing": "north", "half": "bottom"})
    for z in range(3, 8):
        b.set(2, 10, z, "latexcraft:weeping_white_latex_stairs", {"facing": "east", "half": "bottom"})
        b.set(8, 10, z, "latexcraft:weeping_white_latex_stairs", {"facing": "west", "half": "bottom"})
    b.fill(3, 11, 3, 7, 11, 7, "latexcraft:weeping_white_latex_planks")
    b.fill(2, 11, 2, 8, 11, 8, "latexcraft:weeping_white_latex_leaves")
    # Re-stamp inner structural deck under leaves
    b.fill(3, 11, 3, 7, 11, 7, "latexcraft:weeping_white_latex_planks")
    b.fill(4, 12, 4, 6, 12, 6, "latexcraft:weeping_white_latex_leaves")
    b.set(5, 12, 5, "latexcraft:weeping_white_latex_log", {"axis": "y"})
    b.set(5, 13, 5, "latexcraft:weeping_white_latex_slab", {"type": "bottom"})
    b.set(5, 14, 5, "latexcraft:v3_decor_illuminated_waystone", {"facing": "south", "mode": "1"})

    # Hanging white latex vines from eaves (anchored directly under leaves/stairs!)
    for vx, vz, length in ((2, 2, 3), (8, 2, 3), (2, 8, 3), (8, 8, 3)):
        b.set(vx, 10, vz, "latexcraft:weeping_white_latex_leaves")
        b.place_hanging_vine(vx, 9, vz, "latexcraft:weeping_white_latex_vine", length)

    # Central sanctuary altar, velvet carpet, hanging censer, and chest
    b.set(5, 6, 5, "latexcraft:v3_decor_ritual_offering_basin", {"facing": "south", "mode": "1"})
    for cx, cz in ((4, 5), (6, 5), (5, 4), (5, 6)):
        b.set(cx, 6, cz, "latexcraft:v3_decor_velvet_altar_carpet", {"facing": "south", "mode": "1"})
    b.set(5, 10, 5, "latexcraft:v3_decor_chain_censer", {"facing": "south", "mode": "1"})
    b.place_chest(5, 6, 3, "south", loot)
    b.set(2, 6, 4, "latexcraft:v3_flora_fern_ivory")
    b.set(8, 6, 6, "latexcraft:v3_flora_bush_weeping_sap")
    return b


def build_amber_sap_collecting_post(loot: str) -> SmallStructureBuilder:
    # 11x13x9, 5-block deep mangrove pier foundation with root bracing, amber resin extraction rig
    b = SmallStructureBuilder("v3_str_sm_amber_sap_collecting_post", 11, 13, 9)
    b.build_skirt_rect(1, 1, 9, 7, 4, "latexcraft:v3_geo_rock_mossy_vulcanized", "latexcraft:tendril_mangrove_log", "latexcraft:tendril_mangrove_roots")
    b.fill(1, 5, 1, 9, 5, 7, "latexcraft:tendril_mangrove_planks")

    # Timber frame corner posts y=6..9
    for cx, cz in ((1, 1), (9, 1), (1, 7), (9, 7), (5, 1)):
        b.fill(cx, 6, cz, cx, 9, cz, "latexcraft:tendril_mangrove_log", {"axis": "y"})
    # Rear shelter wall z=1
    b.fill(2, 6, 1, 4, 8, 1, "latexcraft:tendril_mangrove_planks")
    b.fill(6, 6, 1, 8, 8, 1, "latexcraft:tendril_mangrove_planks")
    # Perimeter fence deck railings (leaving front center x=4..6 open)
    for z in range(2, 7):
        b.set(1, 6, z, "latexcraft:tendril_mangrove_fence")
        b.set(9, 6, z, "latexcraft:tendril_mangrove_fence")
    for x in (2, 3, 7, 8):
        b.set(x, 6, 7, "latexcraft:tendril_mangrove_fence")
    # Front step approach
    b.fill(4, 0, 8, 6, 4, 8, "latexcraft:v3_geo_rock_mossy_vulcanized")
    for x in (4, 5, 6):
        b.set(x, 5, 8, "latexcraft:tendril_mangrove_stairs", {"facing": "north", "half": "bottom"})

    # Sloped cinnabar-canopy awning roof y=9..12
    for x in range(1, 10):
        b.set(x, 10, 1, "latexcraft:cinnabar_canopy_planks")
        b.set(x, 11, 2, "latexcraft:cinnabar_canopy_stairs", {"facing": "south", "half": "bottom"})
        b.set(x, 10, 2, "latexcraft:cinnabar_canopy_planks")
        b.set(x, 11, 3, "latexcraft:cinnabar_canopy_slab", {"type": "bottom"})
        b.set(x, 10, 3, "latexcraft:cinnabar_canopy_planks")
        b.set(x, 10, 4, "latexcraft:cinnabar_canopy_planks")
        b.set(x, 10, 5, "latexcraft:cinnabar_canopy_stairs", {"facing": "north", "half": "bottom"})
        b.set(x, 9, 6, "latexcraft:cinnabar_canopy_planks")
        b.set(x, 9, 7, "latexcraft:cinnabar_canopy_stairs", {"facing": "north", "half": "bottom"})
    b.set(5, 10, 1, "latexcraft:tendril_mangrove_log", {"axis": "y"})

    # Amber sap-collecting apparatus: amber resin column + pressurized pipe manifold + specimen tube
    b.set(3, 6, 2, "latexcraft:cured_resin_amber_block")
    b.set(3, 7, 2, "latexcraft:cured_resin_amber_block")
    b.set(3, 8, 2, "latexcraft:v3_decor_pressurized_pipe")
    b.set(4, 8, 2, "latexcraft:v3_decor_pressurized_pipe")
    b.set(5, 8, 2, "latexcraft:v3_decor_pressurized_pipe")
    b.set(5, 7, 2, "latexcraft:v3_decor_pressurized_pipe")
    b.set(5, 6, 2, "latexcraft:v3_decor_fluid_manifold_hub", {"facing": "south", "mode": "1"})
    b.set(6, 6, 2, "latexcraft:v3_decor_specimen_tube", {"facing": "south", "mode": "1"})
    b.set(7, 7, 2, "latexcraft:v3_decor_pressure_gauge_panel", {"facing": "south", "mode": "1"})
    b.set(2, 7, 2, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "south", "mode": "1"})
    b.set(8, 7, 2, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "south", "mode": "1"})

    # Harvester chest & lush fen flora
    b.place_chest(8, 6, 3, "west", loot)
    b.set(2, 6, 5, "latexcraft:v3_flora_bush_amber_bud")
    b.set(8, 6, 6, "latexcraft:v3_flora_fern_curled")
    return b


def build_mossy_vine_gazebo(loot: str) -> SmallStructureBuilder:
    # 11x14x11, 5-block mossy temple-brick octagonal terrace, open gazebo rotunda + overgrown dome
    b = SmallStructureBuilder("v3_str_sm_mossy_vine_gazebo", 11, 14, 11)
    b.build_skirt_octagon(5, 5, 4, 4, "latexcraft:v3_struct_weathered_temple_bricks", "latexcraft:v3_geo_rock_mossy_vulcanized", "latexcraft:v3_struct_cracked_temple_bricks")
    # Paving y=5
    for z in range(1, 10):
        for x in range(1, 10):
            if abs(x - 5) + abs(z - 5) <= 6:
                b.set(x, 5, z, "latexcraft:v3_struct_temple_flagstone_paving")
    b.fill(3, 5, 3, 7, 5, 7, "latexcraft:hollow_root_giant_planks")

    # 8 perimeter columns y=6..9 + fence balustrades between diagonal faces
    cols = [(2, 3), (3, 2), (7, 2), (8, 3), (8, 7), (7, 8), (3, 8), (2, 7)]
    for cx, cz in cols:
        b.fill(cx, 6, cz, cx, 9, cz, "latexcraft:hollow_root_giant_log", {"axis": "y"})
    # Side balustrades on east/west/north (leave south entry wide open!)
    for x in (4, 6):
        b.set(x, 6, 2, "latexcraft:hollow_root_giant_fence")
    for z in (4, 6):
        b.set(2, 6, z, "latexcraft:hollow_root_giant_fence")
        b.set(8, 6, z, "latexcraft:hollow_root_giant_fence")

    # Octagonal dome roof y=10..13 with overgrown banyan leaves & hanging aerial roots
    for z in range(2, 9):
        for x in range(2, 9):
            d = abs(x - 5) + abs(z - 5)
            if d <= 5:
                b.set(x, 10, z, "latexcraft:hollow_root_giant_planks")
            if d <= 3:
                b.set(x, 11, z, "latexcraft:hollow_root_giant_planks")
            if d <= 2:
                b.set(x, 12, z, "latexcraft:banyan_rubber_leaves")
    b.set(5, 12, 5, "latexcraft:hollow_root_giant_log", {"axis": "y"})
    b.set(5, 13, 5, "latexcraft:hollow_root_giant_slab", {"type": "bottom"})
    # Mossy leaf fringe + hanging biolum & aerial root vines
    for vx, vz, vine_id in ((2, 3, "latexcraft:banyan_rubber_aerial_root"), (8, 3, "latexcraft:v3_flora_vine_biolum_curtain"), (2, 7, "latexcraft:v3_flora_vine_biolum_curtain"), (8, 7, "latexcraft:banyan_rubber_aerial_root")):
        b.set(vx, 10, vz, "latexcraft:banyan_rubber_leaves")
        if vx == 2:
            b.set(vx - 1, 10, vz, "latexcraft:banyan_rubber_leaves")
            b.place_hanging_vine(vx - 1, 9, vz, vine_id, 3)
        else:
            b.set(vx + 1, 10, vz, "latexcraft:banyan_rubber_leaves")
            b.place_hanging_vine(vx + 1, 9, vz, vine_id, 3)

    # Interior lectern, hanging lantern, chest, and botanical accents
    b.set(5, 6, 5, "latexcraft:v3_decor_ornate_temple_lectern", {"facing": "south", "mode": "1"})
    b.set(5, 9, 5, "latexcraft:v3_decor_suspended_cage_lantern", {"facing": "south", "mode": "1"})
    b.place_chest(5, 6, 3, "south", loot)
    b.set(3, 6, 4, "latexcraft:v3_flora_bush_velvet_hedgerow")
    b.set(7, 6, 4, "latexcraft:v3_flora_fern_tall")
    return b


# --- AQUATIC (4, STRICTLY FLUID-LOGGED UNDERWATER/COASTAL, 0 AIR CUBES!) ---

def build_sunken_phosphor_buoy(loot: str) -> SmallStructureBuilder:
    # 9x16x9, strictly fluid-logged (aquatic=True -> 0 minecraft:air, all LatexFluidLoggable=black_latex)
    b = SmallStructureBuilder("v3_str_sm_sunken_phosphor_buoy", 9, 16, 9, aquatic=True)
    b.build_skirt_octagon(4, 4, 3, 4, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_sunken_phosphor_bricks", "latexcraft:v3_struct_coral_veined_masonry")
    # Weighted seabed anchor plinth y=5
    b.fill(2, 5, 2, 6, 5, 6, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.fill(3, 5, 3, 5, 5, 5, "latexcraft:v3_struct_luminous_mosaic_floor")
    # 4 corner mooring anchor pillars
    for cx, cz in ((2, 2), (6, 2), (2, 6), (6, 6)):
        b.set(cx, 6, cz, "latexcraft:v3_decor_sunken_anchor_pillar", {"facing": "south", "mode": "1"})

    # Central anchored tether column y=6..10
    b.fill(4, 6, 4, 4, 8, 4, "latexcraft:v3_struct_abyssal_sanctuary_pillar", {"axis": "y"})
    b.set(4, 9, 4, "minecraft:iron_chain", {"axis": "y"})
    b.set(4, 10, 4, "minecraft:iron_chain", {"axis": "y"})

    # Buoyant phosphor beacon lantern hull y=11..15
    b.fill(3, 11, 3, 5, 11, 5, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.fill(3, 12, 3, 5, 13, 5, "latexcraft:v3_struct_abyssal_dome_glass")
    b.set(4, 12, 4, "latexcraft:v3_struct_luminous_mosaic_floor")
    b.set(4, 13, 4, "latexcraft:v3_geo_gem_phosphor_budding_core")
    b.fill(3, 14, 3, 5, 14, 5, "latexcraft:v3_struct_opalescent_tile")
    b.set(4, 15, 4, "latexcraft:v3_decor_abyssal_sonar_buoy", {"facing": "south", "mode": "1"})
    # 4 hanging jelly lanterns beneath buoy hull corners
    for cx, cz in ((3, 3), (5, 3), (3, 5), (5, 5)):
        b.set(cx, 10, cz, "latexcraft:v3_decor_jelly_lantern", {"facing": "south", "mode": "1"})

    # Seabed kelp, coral, jelly blooms, and waterlogged salvage chest
    b.set(1, 5, 4, "latexcraft:v3_flora_aqua_neon_kelp", {"part": "single"})
    b.set(7, 5, 4, "latexcraft:v3_flora_aqua_glowing_coral_branch")
    b.set(4, 5, 1, "latexcraft:v3_flora_aqua_opalescent_seagrass")
    b.set(4, 5, 7, "latexcraft:v3_flora_aqua_abyssal_anemone")
    b.set(4, 6, 2, "latexcraft:v3_flora_aqua_jelly_bloom")
    b.set(3, 6, 6, "latexcraft:v3_geo_gem_phosphor_cluster_medium", {"facing": "up"})
    b.place_chest(4, 6, 6, "south", loot)
    return b


def build_reef_lantern_shrine(loot: str) -> SmallStructureBuilder:
    # 11x13x11, strictly fluid-logged submerged reef pavilion
    b = SmallStructureBuilder("v3_str_sm_reef_lantern_shrine", 11, 13, 11, aquatic=True)
    b.build_skirt_rect(1, 1, 9, 9, 4, "latexcraft:v3_struct_coral_veined_masonry", "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.fill(1, 5, 1, 9, 5, 9, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.fill(3, 5, 3, 7, 5, 7, "latexcraft:v3_struct_luminous_mosaic_floor")
    # Stepped underwater stair edging
    for i in (4, 5, 6):
        b.set(i, 5, 1, "latexcraft:v3_struct_sunken_phosphor_stairs", {"facing": "south", "half": "bottom"})
        b.set(i, 5, 9, "latexcraft:v3_struct_sunken_phosphor_stairs", {"facing": "north", "half": "bottom"})
        b.set(1, 5, i, "latexcraft:v3_struct_sunken_phosphor_stairs", {"facing": "east", "half": "bottom"})
        b.set(9, 5, i, "latexcraft:v3_struct_sunken_phosphor_stairs", {"facing": "west", "half": "bottom"})

    # 4 abyssal sanctuary pillars y=6..9
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.fill(cx, 6, cz, cx, 9, cz, "latexcraft:v3_struct_abyssal_sanctuary_pillar", {"axis": "y"})
        b.set(cx, 10, cz, "latexcraft:v3_struct_opalescent_tile")
        b.set(cx, 11, cz, "latexcraft:v3_geo_gem_phosphor_cluster_large", {"facing": "up"})

    # Arched canopy ring & opalescent dome cupola y=10..12
    for x in range(3, 8):
        b.set(x, 10, 2, "latexcraft:v3_struct_coral_veined_masonry")
        b.set(x, 10, 8, "latexcraft:v3_struct_coral_veined_masonry")
        b.set(x, 10, 3, "latexcraft:v3_struct_sunken_phosphor_bricks")
        b.set(x, 10, 7, "latexcraft:v3_struct_sunken_phosphor_bricks")
    for z in range(3, 8):
        b.set(2, 10, z, "latexcraft:v3_struct_coral_veined_masonry")
        b.set(8, 10, z, "latexcraft:v3_struct_coral_veined_masonry")
        b.set(3, 10, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
        b.set(7, 10, z, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.fill(3, 11, 3, 7, 11, 7, "latexcraft:v3_struct_abyssal_dome_glass")
    b.fill(4, 12, 4, 6, 12, 6, "latexcraft:v3_struct_opalescent_tile")
    b.set(5, 12, 5, "latexcraft:v3_struct_luminous_mosaic_floor")

    # Central glowing tide-brazier, hanging jelly lanterns, reef flora & chest
    b.set(5, 6, 5, "latexcraft:v3_decor_tide_brazier", {"facing": "south", "mode": "1"})
    b.set(5, 10, 5, "latexcraft:v3_decor_jelly_lantern", {"facing": "south", "mode": "1"})
    b.set(3, 9, 3, "latexcraft:v3_decor_jelly_lantern", {"facing": "south", "mode": "1"})
    b.set(7, 9, 7, "latexcraft:v3_decor_jelly_lantern", {"facing": "north", "mode": "1"})
    b.place_chest(5, 6, 3, "south", loot)

    # Rich underwater reef flora (all fluid-logged black_latex!)
    b.set(1, 6, 2, "latexcraft:v3_flora_aqua_glowing_coral_branch")
    b.set(9, 6, 8, "latexcraft:v3_flora_aqua_glowing_coral_branch")
    b.place_stacked_flora(2, 6, 5, "latexcraft:v3_flora_aqua_phosphor_sea_fan", 2)
    b.place_stacked_flora(8, 6, 5, "latexcraft:v3_flora_aqua_phosphor_sea_fan", 2)
    b.set(3, 6, 7, "latexcraft:v3_flora_aqua_abyssal_anemone")
    b.set(7, 6, 3, "latexcraft:v3_flora_aqua_abyssal_anemone")
    return b


def build_tidal_coral_cairn(loot: str) -> SmallStructureBuilder:
    # 9x13x9, strictly fluid-logged coastal/tidal stone cairn crowned with abyssal glow fang
    b = SmallStructureBuilder("v3_str_sm_tidal_coral_cairn", 9, 13, 9, aquatic=True)
    b.build_skirt_octagon(4, 4, 4, 4, "latexcraft:v3_geo_rock_layered_shale", "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_coral_veined_masonry")

    # Tier 1 shoal plinth y=5
    b.fill(2, 5, 2, 6, 5, 6, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.set(4, 5, 4, "latexcraft:v3_struct_luminous_mosaic_floor")
    # Tier 2 stacked cairn y=6..8
    b.fill(3, 6, 3, 5, 7, 5, "latexcraft:v3_struct_coral_veined_masonry")
    b.set(4, 8, 4, "latexcraft:v3_struct_opalescent_tile")
    b.set(4, 9, 4, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.set(4, 10, 4, "latexcraft:v3_struct_sunken_phosphor_wall")
    b.set(4, 11, 4, "latexcraft:v3_geo_spire_abyssal_glow_fang", {"hanging": "false"})
    # Flanking cairn shoulders & crystal buds
    for dx, dz, face in ((0, -1, "north"), (0, 1, "south"), (1, 0, "east"), (-1, 0, "west")):
        b.set(4 + dx, 8, 4 + dz, "latexcraft:v3_struct_sunken_phosphor_slab", {"type": "bottom"})
    b.set(3, 8, 3, "latexcraft:v3_geo_gem_phosphor_cluster_medium", {"facing": "up"})
    b.set(5, 8, 5, "latexcraft:v3_geo_gem_silicone_cluster_medium", {"facing": "up"})

    # Tide braziers, jelly lanterns, coastal flora, and treasure chest
    b.set(2, 6, 2, "latexcraft:v3_decor_tide_brazier", {"facing": "south", "mode": "1"})
    b.set(6, 6, 6, "latexcraft:v3_decor_tide_brazier", {"facing": "north", "mode": "1"})
    b.set(2, 6, 6, "latexcraft:v3_decor_jelly_lantern", {"facing": "east", "mode": "1"})
    b.set(6, 6, 2, "latexcraft:v3_decor_jelly_lantern", {"facing": "west", "mode": "1"})
    b.set(1, 5, 4, "latexcraft:v3_flora_aqua_star_polyp_mat")
    b.set(7, 5, 4, "latexcraft:v3_flora_aqua_opalescent_seagrass")
    b.set(4, 5, 1, "latexcraft:v3_flora_aqua_glowing_coral_branch")
    b.place_chest(4, 6, 6, "south", loot)
    return b


def build_abyssal_sonar_marker(loot: str) -> SmallStructureBuilder:
    # 9x15x9, strictly fluid-logged deep-trench acoustic relay pylon + thermal tube-worm vents
    b = SmallStructureBuilder("v3_str_sm_abyssal_sonar_marker", 9, 15, 9, aquatic=True)
    b.build_skirt_rect(1, 1, 7, 7, 4, "latexcraft:v3_geo_rock_abyssal_stone", "latexcraft:v3_struct_ribbed_bulkhead", "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.fill(1, 5, 1, 7, 5, 7, "latexcraft:v3_struct_ribbed_bulkhead")
    b.fill(2, 5, 2, 6, 5, 6, "latexcraft:v3_struct_chrome_deck_tile")

    # Armored deep-sea pylon core y=6..14
    b.fill(3, 6, 3, 5, 7, 5, "latexcraft:v3_struct_sunken_phosphor_bricks")
    b.set(4, 8, 4, "latexcraft:v3_struct_citadel_reinforced_column", {"axis": "y"})
    b.set(4, 9, 4, "latexcraft:v3_struct_citadel_reinforced_column", {"axis": "y"})
    # Instrument ring collar y=10
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.set(4 + dx, 10, 4 + dz, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "true"})
    b.set(4, 10, 4, "latexcraft:v3_struct_led_strip_paneling")
    # Glass sensor dome & apex sonar dish y=11..14
    b.set(4, 11, 4, "latexcraft:v3_struct_abyssal_dome_glass")
    b.set(4, 12, 4, "latexcraft:v3_struct_luminous_mosaic_floor")
    b.set(4, 13, 4, "latexcraft:v3_struct_abyssal_sanctuary_pillar", {"axis": "y"})
    b.set(4, 14, 4, "latexcraft:v3_decor_abyssal_sonar_buoy", {"facing": "south", "mode": "1"})

    # Stabilizer anchor pillars, thermal vent, tube worms, jelly beacons, and data-cache chest
    b.set(2, 6, 2, "latexcraft:v3_decor_sunken_anchor_pillar", {"facing": "east", "mode": "1"})
    b.set(6, 6, 6, "latexcraft:v3_decor_sunken_anchor_pillar", {"facing": "west", "mode": "1"})
    b.set(2, 6, 6, "latexcraft:v3_geo_spire_thermal_chimney_vent")
    b.set(6, 6, 2, "latexcraft:v3_flora_aqua_thermal_tube_worm")
    b.set(3, 8, 3, "latexcraft:v3_decor_jelly_lantern", {"facing": "south", "mode": "1"})
    b.set(5, 8, 5, "latexcraft:v3_decor_jelly_lantern", {"facing": "north", "mode": "1"})
    b.set(5, 8, 3, "latexcraft:v3_geo_gem_phosphor_cluster_large", {"facing": "up"})
    b.place_chest(4, 6, 6, "south", loot)
    return b


# --- CRYSTAL / FANATIC (4) ---

def build_fanatic_roadside_totem(loot: str) -> SmallStructureBuilder:
    # 9x15x9, 5-block deep ashlar foundation, gothic fanatic wayside stela + rose window
    b = SmallStructureBuilder("v3_str_sm_fanatic_roadside_totem", 9, 15, 9)
    b.build_skirt_rect(1, 1, 7, 7, 4, "latexcraft:v3_struct_vulcanized_ashlar_bricks", "latexcraft:v3_geo_rock_gloss_polished", "latexcraft:v3_struct_carved_fanatic_relief_bricks")
    b.fill(1, 5, 1, 7, 5, 7, "latexcraft:v3_struct_temple_flagstone_paving")
    for x in (3, 4, 5):
        b.set(x, 5, 8, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "north", "half": "bottom"})
        b.fill(x, 0, 8, x, 4, 8, "latexcraft:v3_struct_vulcanized_ashlar_bricks")

    # Gothic stela backdrop wall along z=2..3
    b.fill(2, 6, 2, 6, 11, 2, "latexcraft:v3_struct_carved_fanatic_relief_bricks")
    for cx in (2, 6):
        b.fill(cx, 6, 2, cx, 11, 2, "latexcraft:v3_struct_fluted_temple_column", {"axis": "y"})
        b.set(cx, 12, 2, "latexcraft:v3_struct_vulcanized_ashlar_wall")
        b.set(cx, 13, 2, "latexcraft:v3_geo_spire_emissive_obsidian_needle", {"hanging": "false"})
    # Recessed rose window & gothic arch gable y=9..14
    b.set(4, 9, 2, "latexcraft:v3_decor_rose_window", {"facing": "south", "mode": "1"})
    b.set(3, 11, 2, "latexcraft:v3_struct_gothic_arch_trim")
    b.set(4, 11, 2, "latexcraft:v3_struct_chiseled_sovereign_keystone")
    b.set(5, 11, 2, "latexcraft:v3_struct_gothic_arch_trim")
    b.fill(3, 12, 2, 5, 12, 2, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    b.set(3, 12, 2, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "east", "half": "bottom"})
    b.set(5, 12, 2, "latexcraft:v3_struct_vulcanized_ashlar_stairs", {"facing": "west", "half": "bottom"})
    b.set(4, 13, 2, "latexcraft:v3_struct_temple_monolith_block")
    b.set(4, 14, 2, "latexcraft:v3_decor_conduit_obelisk", {"facing": "south", "mode": "1"})

    # Altar carpet, effigy statue, banners, braziers, lectern, and offering chest
    for z in (4, 5, 6):
        b.set(4, 6, z, "latexcraft:v3_decor_velvet_altar_carpet", {"facing": "south", "mode": "1"})
    b.set(4, 6, 3, "latexcraft:v3_decor_fanatic_effigy_statue", {"facing": "south", "mode": "1"})
    b.set(2, 6, 4, "latexcraft:v3_decor_fanatic_banner_totem", {"facing": "east", "mode": "1"})
    b.set(6, 6, 4, "latexcraft:v3_decor_fanatic_banner_totem", {"facing": "west", "mode": "1"})
    b.set(2, 6, 6, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "south", "mode": "1"})
    b.set(6, 6, 6, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "south", "mode": "1"})
    b.set(3, 6, 3, "latexcraft:v3_decor_ornate_temple_lectern", {"facing": "south", "mode": "1"})
    b.place_chest(5, 6, 3, "south", loot)
    return b


def build_prismatic_crystal_cairn(loot: str) -> SmallStructureBuilder:
    # 11x15x11, 5-block deep glossy monolith octagon cradling an erupting prismatic crystal geode
    b = SmallStructureBuilder("v3_str_sm_prismatic_crystal_cairn", 11, 15, 11)
    b.build_skirt_octagon(5, 5, 4, 4, "latexcraft:v3_struct_temple_monolith_block", "latexcraft:v3_geo_rock_gloss_polished", "latexcraft:v3_struct_luminous_mosaic_floor")
    for z in range(1, 10):
        for x in range(1, 10):
            if abs(x - 5) + abs(z - 5) <= 6:
                b.set(x, 5, z, "latexcraft:v3_geo_rock_gloss_polished")
    b.fill(3, 5, 3, 7, 5, 7, "latexcraft:v3_struct_luminous_mosaic_floor")

    # Erupting central budding crystal core y=6..12
    b.fill(4, 6, 4, 6, 7, 6, "latexcraft:v3_geo_gem_amethyst_budding_core")
    b.set(5, 6, 5, "latexcraft:v3_geo_gem_prismatic_budding_core")
    b.set(5, 7, 5, "latexcraft:v3_geo_gem_prismatic_budding_core")
    b.set(5, 8, 5, "latexcraft:v3_geo_gem_prismatic_budding_core")
    b.set(5, 9, 5, "latexcraft:v3_geo_gem_prismatic_budding_core")
    b.set(5, 10, 5, "latexcraft:v3_geo_spire_emissive_vein_shaft")
    b.set(5, 11, 5, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
    b.set(5, 12, 5, "latexcraft:v3_geo_gem_prismatic_cluster_large", {"facing": "up"})

    # Directional crystal clusters bristling out from budding core
    b.set(5, 8, 4, "latexcraft:v3_geo_gem_prismatic_cluster_large", {"facing": "north"})
    b.set(5, 8, 6, "latexcraft:v3_geo_gem_prismatic_cluster_large", {"facing": "south"})
    b.set(4, 8, 5, "latexcraft:v3_geo_gem_amethyst_cluster_medium", {"facing": "west"})
    b.set(6, 8, 5, "latexcraft:v3_geo_gem_amethyst_cluster_medium", {"facing": "east"})
    b.set(4, 8, 4, "latexcraft:v3_geo_gem_cinnabar_cluster_medium", {"facing": "up"})
    b.set(6, 8, 6, "latexcraft:v3_geo_gem_cinnabar_cluster_medium", {"facing": "up"})
    b.set(4, 8, 6, "latexcraft:v3_geo_gem_prismatic_bud_small", {"facing": "up"})
    b.set(6, 8, 4, "latexcraft:v3_geo_gem_prismatic_bud_small", {"facing": "up"})

    # 4 corner monolith bell-posts & rune pedestals
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.set(cx, 6, cz, "latexcraft:v3_struct_temple_monolith_block")
        b.set(cx, 7, cz, "latexcraft:v3_struct_fluted_temple_column", {"axis": "y"})
        b.set(cx, 8, cz, "latexcraft:v3_decor_crystal_resonance_bell", {"facing": "south", "mode": "1"})

    b.set(5, 6, 8, "latexcraft:v3_decor_emissive_rune_pedestal", {"facing": "south", "mode": "1"})
    b.set(2, 6, 5, "latexcraft:v3_flora_spire_glass_orchid")
    b.set(8, 6, 5, "latexcraft:v3_flora_spire_glass_orchid")
    b.place_chest(5, 6, 2, "south", loot)
    return b


def build_chrome_relay_pylon(loot: str) -> SmallStructureBuilder:
    # 9x17x9, 5-block ferro-bulkhead footing, industrial chrome telemetry mast + console
    b = SmallStructureBuilder("v3_str_sm_chrome_relay_pylon", 9, 17, 9)
    b.build_skirt_rect(1, 1, 7, 7, 4, "latexcraft:v3_struct_ribbed_bulkhead", "latexcraft:v3_struct_riveted_ferro_plating", "latexcraft:v3_struct_acoustic_rubber_panel")
    b.fill(1, 5, 1, 7, 5, 7, "latexcraft:v3_struct_chrome_deck_tile")
    for x in (3, 4, 5):
        b.set(x, 5, 8, "latexcraft:v3_struct_riveted_ferro_stairs", {"facing": "north", "half": "bottom"})
        b.fill(x, 0, 8, x, 4, 8, "latexcraft:v3_struct_ribbed_bulkhead")

    # Central reinforced telemetry mast y=6..16
    b.fill(3, 6, 3, 5, 7, 5, "latexcraft:v3_struct_ribbed_bulkhead")
    b.set(4, 8, 4, "latexcraft:v3_struct_citadel_reinforced_column", {"axis": "y"})
    b.set(4, 9, 4, "latexcraft:v3_struct_led_strip_paneling")
    b.set(4, 10, 4, "latexcraft:v3_struct_citadel_reinforced_column", {"axis": "y"})
    b.set(4, 11, 4, "latexcraft:v3_struct_crimson_led_paneling")
    b.set(4, 12, 4, "latexcraft:v3_struct_armored_blast_window")
    b.set(4, 13, 4, "latexcraft:v3_struct_hazard_steel_girder", {"axis": "y"})
    b.set(4, 14, 4, "latexcraft:v3_struct_hazard_steel_girder", {"axis": "y"})
    b.set(4, 15, 4, "latexcraft:v3_decor_hazard_beacon", {"facing": "south", "mode": "1"})
    b.set(4, 16, 4, "minecraft:lightning_rod", {"facing": "up"})

    # Lattice antenna cross-arms at y=13
    for dx, dz, axis in ((1, 0, "x"), (-1, 0, "x"), (0, 1, "z"), (0, -1, "z")):
        b.set(4 + dx, 13, 4 + dz, "latexcraft:v3_struct_hazard_steel_girder", {"axis": axis})
        b.set(4 + dx, 14, 4 + dz, "minecraft:lightning_rod", {"facing": "up"})

    # 4 corner bulkhead bumper bollards & side pressurized conduit pipes
    for cx, cz in ((1, 1), (7, 1), (1, 7), (7, 7)):
        b.set(cx, 6, cz, "latexcraft:v3_struct_ribbed_bulkhead_wall")
    b.set(2, 6, 4, "latexcraft:v3_decor_pressurized_pipe")
    b.set(2, 7, 4, "latexcraft:v3_decor_pressurized_pipe")
    b.set(3, 8, 4, "latexcraft:v3_decor_steel_strut", {"facing": "east", "mode": "1"})
    b.set(5, 8, 4, "latexcraft:v3_decor_steel_strut", {"facing": "west", "mode": "1"})

    # Control console, wall gauge, shutoff lever, and maintenance chest
    b.set(4, 6, 6, "latexcraft:v3_decor_control_console", {"facing": "south", "mode": "1"})
    b.set(6, 7, 4, "latexcraft:v3_decor_pressure_gauge_panel", {"facing": "east", "mode": "1"})
    b.set(4, 7, 2, "latexcraft:v3_decor_emergency_shutoff_lever", {"facing": "north", "powered": "false"})
    b.place_chest(4, 6, 2, "north", loot)
    return b


def build_mirror_flat_altar(loot: str) -> SmallStructureBuilder:
    # 11x13x11, 5-block deep high-gloss mirror terrace with starburst mosaic & cyan braziers
    b = SmallStructureBuilder("v3_str_sm_mirror_flat_altar", 11, 13, 11)
    b.build_skirt_rect(1, 1, 9, 9, 4, "latexcraft:v3_geo_rock_gloss_polished", "latexcraft:v3_struct_opalescent_tile", "latexcraft:v3_struct_temple_monolith_block")
    b.fill(1, 5, 1, 9, 5, 9, "latexcraft:v3_struct_opalescent_tile")
    # Starburst mosaic inlay at y=5
    for i in range(2, 9):
        b.set(i, 5, 5, "latexcraft:v3_struct_luminous_mosaic_floor")
        b.set(5, 5, i, "latexcraft:v3_struct_luminous_mosaic_floor")
    b.fill(4, 5, 4, 6, 5, 6, "latexcraft:v3_geo_rock_gloss_polished")
    b.set(5, 5, 5, "latexcraft:v3_struct_chiseled_sovereign_keystone")

    # 4 cardinal entry stairs
    for i in (4, 5, 6):
        b.set(i, 5, 0, "latexcraft:v3_struct_temple_monolith_stairs", {"facing": "south", "half": "bottom"})
        b.fill(i, 0, 0, i, 4, 0, "latexcraft:v3_geo_rock_gloss_polished")
        b.set(i, 5, 10, "latexcraft:v3_struct_temple_monolith_stairs", {"facing": "north", "half": "bottom"})
        b.fill(i, 0, 10, i, 4, 10, "latexcraft:v3_geo_rock_gloss_polished")

    # 4 slender crystal-blossom & fluted corner obelisks y=6..11
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.set(cx, 6, cz, "latexcraft:v3_struct_temple_monolith_block")
        b.fill(cx, 7, cz, cx, 9, cz, "latexcraft:v3_struct_fluted_temple_column", {"axis": "y"})
        b.set(cx, 10, cz, "latexcraft:crystal_blossom_log", {"axis": "y"})
        b.set(cx, 11, cz, "latexcraft:v3_decor_obsidian_brazier_cyan", {"facing": "south", "mode": "1"})

    # Center ceremonial dais, trophy plinth, conduit obelisk, corner silicone crystals & chest
    b.set(5, 6, 5, "latexcraft:v3_struct_temple_monolith_block")
    b.set(5, 7, 5, "latexcraft:v3_decor_conduit_obelisk", {"facing": "south", "mode": "1"})
    b.set(5, 6, 7, "latexcraft:v3_decor_boss_trophy_plinth", {"facing": "south", "mode": "1"})
    b.set(5, 6, 2, "latexcraft:v3_decor_ancient_seal_monolith", {"facing": "south", "mode": "1"})
    for cx, cz in ((1, 1), (9, 1), (1, 9), (9, 9)):
        b.set(cx, 6, cz, "latexcraft:v3_geo_gem_silicone_cluster_large", {"facing": "up"})
    b.place_chest(5, 6, 3, "south", loot)
    return b


# --- CAVERN (4, UNDERGROUND ENCLOSED VAULTED CHAMBERS!) ---

def _build_enclosed_cavern_shell(
    b: SmallStructureBuilder,
    wall_block: str,
    accent_block: str,
    floor_block: str,
    trim_block: str,
) -> None:
    """Constructs a complete solid floor (y=0..1), walls (y=2..sy-2), and vaulted ceiling (y=sy-2..sy-1)
    with clean 3-wide open arched entry portals on north (z=0) and south (z=sz-1)."""
    sx, sy, sz = b.sx, b.sy, b.sz
    cx = sx // 2
    # Solid 2-block bedrock/cavern floor (y=0..1)
    b.fill(0, 0, 0, sx - 1, 0, sz - 1, wall_block)
    b.fill(0, 1, 0, sx - 1, 1, sz - 1, floor_block)
    # Interior hollow cavity y=2..sy-3
    b.fill_air(1, 2, 1, sx - 2, sy - 3, sz - 2)
    # Perimeter stone walls y=2..sy-2
    for y in range(2, sy - 1):
        for x in range(sx):
            b.set(x, y, 0, accent_block if (x + y) % 4 == 0 else wall_block)
            b.set(x, y, sz - 1, accent_block if (x + y) % 4 == 0 else wall_block)
        for z in range(sz):
            b.set(0, y, z, accent_block if (z + y) % 4 == 0 else wall_block)
            b.set(sx - 1, y, z, accent_block if (z + y) % 4 == 0 else wall_block)
    # Solid vaulted roof (y=sy-2 inner rib band + y=sy-1 solid cap)
    b.fill(0, sy - 1, 0, sx - 1, sy - 1, sz - 1, wall_block)
    for x in range(1, sx - 1):
        b.set(x, sy - 2, 1, trim_block)
        b.set(x, sy - 2, sz - 2, trim_block)
    for z in range(1, sz - 1):
        b.set(1, sy - 2, z, trim_block)
        b.set(sx - 2, sy - 2, z, trim_block)
    # Clean 3-wide arched entrances on north & south walls (y=2..4)
    for z_portal in (0, sz - 1):
        for x in range(cx - 1, cx + 2):
            for y in range(2, 5):
                b.set(x, y, z_portal, "minecraft:air")
        b.set(cx - 1, 5, z_portal, trim_block)
        b.set(cx, 5, z_portal, trim_block)
        b.set(cx + 1, 5, z_portal, trim_block)


def build_cavern_drill_cache(loot: str) -> SmallStructureBuilder:
    # 11x10x11 enclosed subterranean polymer-core drilling outpost
    b = SmallStructureBuilder("v3_str_sm_cavern_drill_cache", 11, 10, 11, underground=True)
    _build_enclosed_cavern_shell(
        b,
        wall_block="latexcraft:v3_geo_rock_fractured_basalt",
        accent_block="latexcraft:v3_struct_ribbed_bulkhead",
        floor_block="latexcraft:v3_struct_chrome_deck_tile",
        trim_block="latexcraft:v3_struct_hazard_steel_girder",
    )
    # Structural interior girder ribs
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.fill(cx, 2, cz, cx, 8, cz, "latexcraft:v3_struct_hazard_steel_girder", {"axis": "y"})

    # Central vertical core-drill bore rig (x=5, z=5) with grating floor surround
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.set(5 + dx, 1, 5 + dz, "latexcraft:v3_struct_scorched_chrome_grating", {"waterlogged": "false"})
    b.set(5, 2, 5, "latexcraft:v3_decor_fluid_manifold_hub", {"facing": "south", "mode": "1"})
    b.fill(5, 3, 5, 5, 8, 5, "latexcraft:v3_decor_pressurized_pipe")
    b.set(4, 5, 5, "latexcraft:v3_decor_steel_strut", {"facing": "west", "mode": "1"})
    b.set(6, 5, 5, "latexcraft:v3_decor_steel_strut", {"facing": "east", "mode": "1"})

    # Workbay console, lockbox, vulcanite ore vein, sconces, and mining cache chest
    b.set(2, 2, 5, "latexcraft:v3_decor_control_console", {"facing": "east", "mode": "1"})
    b.set(8, 2, 5, "latexcraft:v3_decor_cracked_vault_lockbox", {"facing": "west", "mode": "1"})
    b.set(8, 2, 3, "latexcraft:v3_decor_hazard_beacon", {"facing": "west", "mode": "1"})
    b.set(1, 4, 4, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "east", "mode": "1"})
    b.set(9, 4, 6, "latexcraft:v3_decor_wall_sconce_molten", {"facing": "west", "mode": "1"})
    b.set(2, 2, 7, "latexcraft:v3_geo_gem_vulcanite_cluster_medium", {"facing": "up"})
    b.place_chest(2, 2, 3, "east", loot)
    return b


def build_spore_lantern_shrine(loot: str) -> SmallStructureBuilder:
    # 11x11x11 enclosed bioluminescent subterranean fungal grotto shrine
    b = SmallStructureBuilder("v3_str_sm_spore_lantern_shrine", 11, 11, 11, underground=True)
    _build_enclosed_cavern_shell(
        b,
        wall_block="latexcraft:v3_geo_rock_mossy_vulcanized",
        accent_block="latexcraft:v3_struct_sunken_phosphor_bricks",
        floor_block="latexcraft:v3_struct_temple_flagstone_paving",
        trim_block="latexcraft:v3_struct_sunken_phosphor_bricks",
    )
    # Recessed luminous white-latex spring basin in center (y=1, solid floor at y=0)
    for x in range(4, 7):
        for z in range(4, 7):
            if (x, z) != (5, 5):
                b.set(x, 1, z, "latexcraft:white_liquid_latex_block", {"level": "0"})
    b.set(5, 1, 5, "latexcraft:v3_struct_luminous_mosaic_floor")
    b.set(5, 2, 5, "latexcraft:v3_decor_emissive_rune_pedestal", {"facing": "south", "mode": "1"})

    # 4 mossy corner pillars with shelf fungi
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.fill(cx, 2, cz, cx, 9, cz, "latexcraft:v3_struct_abyssal_sanctuary_pillar", {"axis": "y"})
    b.set(3, 5, 2, "latexcraft:v3_flora_fungi_crimson_shelf", {"facing": "east"})
    b.set(7, 5, 8, "latexcraft:v3_flora_fungi_crimson_shelf", {"facing": "west"})

    # Hanging stalactites & glowing spore vines from solid vaulted ceiling (y=9)
    b.set(5, 9, 5, "latexcraft:v3_decor_suspended_cage_lantern", {"facing": "south", "mode": "1"})
    for vx, vz in ((3, 3), (7, 7)):
        b.place_hanging_vine(vx, 9, vz, "latexcraft:v3_flora_vine_glowing_spore", 3)
    for sx, sz in ((7, 3), (3, 7)):
        b.set(sx, 9, sz, "latexcraft:v3_geo_spire_rubber_stalactite", {"hanging": "true"})

    # Rich cave fungi floor garden, wall sconces, and reliquary chest
    b.set(2, 2, 5, "latexcraft:v3_flora_fungi_cyan_lantern")
    b.set(8, 2, 5, "latexcraft:v3_flora_fungi_violet_parasol")
    b.set(3, 2, 8, "latexcraft:v3_flora_fungi_biolum_cluster")
    b.set(7, 2, 2, "latexcraft:v3_flora_fungi_cave_umbrella")
    b.set(1, 5, 5, "latexcraft:v3_decor_wall_sconce_biolum", {"facing": "east", "mode": "1"})
    b.set(9, 5, 5, "latexcraft:v3_decor_wall_sconce_biolum", {"facing": "west", "mode": "1"})
    b.place_chest(8, 2, 3, "west", loot)
    return b


def build_subterranean_goo_trap_alcove(loot: str) -> SmallStructureBuilder:
    # 11x10x11 enclosed cavern ambush alcove with goo moat, goo traps & bait chest
    b = SmallStructureBuilder("v3_str_sm_subterranean_goo_trap_alcove", 11, 10, 11, underground=True)
    _build_enclosed_cavern_shell(
        b,
        wall_block="latexcraft:v3_geo_rock_rough_vulcanized",
        accent_block="latexcraft:v3_struct_cracked_temple_bricks",
        floor_block="latexcraft:v3_geo_rock_obsidian_cobble",
        trim_block="latexcraft:v3_struct_gothic_arch_trim",
    )
    # Recessed liquid goo moat ring around central treasure dais (y=1, solid rock y=0)
    for x in range(3, 8):
        for z in range(3, 8):
            if not (4 <= x <= 6 and 4 <= z <= 6):
                b.set(x, 1, z, "latexcraft:liquid_goo_block", {"level": "0"})
    # Narrow stone stepping bridges north/south onto central dais
    b.set(5, 1, 3, "latexcraft:v3_struct_temple_flagstone_paving")
    b.set(5, 1, 7, "latexcraft:v3_struct_temple_flagstone_paving")
    b.fill(4, 1, 4, 6, 1, 6, "latexcraft:v3_struct_temple_flagstone_paving")
    # Classic LatexCraft traps guarding approach (placed on solid full-cube paving!)
    b.set(5, 2, 3, "latexcraft:latex_goo_trap", {"temporary": "false"})
    b.set(5, 2, 7, "latexcraft:pressure_goo_mine")

    # Bait reward chest on center dais + petrified tendril arches framing it
    b.place_chest(5, 2, 5, "south", loot)
    b.set(4, 2, 5, "latexcraft:v3_decor_petrified_tendril_arch", {"facing": "east", "mode": "1"})
    b.set(6, 2, 5, "latexcraft:v3_decor_petrified_tendril_arch", {"facing": "west", "mode": "1"})

    # Corner braziers, amethyst crystals, ceiling stalactites & dripping black vines
    b.set(2, 2, 2, "latexcraft:v3_decor_obsidian_brazier_black", {"facing": "south", "mode": "1"})
    b.set(8, 2, 8, "latexcraft:v3_decor_obsidian_brazier_black", {"facing": "north", "mode": "1"})
    b.set(2, 2, 8, "latexcraft:v3_geo_gem_amethyst_cluster_medium", {"facing": "up"})
    b.set(8, 2, 2, "latexcraft:v3_geo_gem_amethyst_cluster_medium", {"facing": "up"})
    b.set(5, 8, 5, "latexcraft:v3_decor_suspended_cage_lantern", {"facing": "south", "mode": "1"})
    for vx, vz in ((2, 5), (8, 5)):
        b.place_hanging_vine(vx, 8, vz, "latexcraft:v3_flora_vine_dripping_black", 3)
    for sx, sz in ((3, 2), (7, 8)):
        b.set(sx, 8, sz, "latexcraft:v3_geo_spire_rubber_stalactite", {"hanging": "true"})
    return b


def build_catacomb_bone_reliquary(loot: str) -> SmallStructureBuilder:
    # 11x11x11 enclosed gothic fanatic ossuary crypt with bone niches & bone-rubber chandelier
    b = SmallStructureBuilder("v3_str_sm_catacomb_bone_reliquary", 11, 11, 11, underground=True)
    _build_enclosed_cavern_shell(
        b,
        wall_block="latexcraft:v3_struct_vulcanized_ashlar_bricks",
        accent_block="latexcraft:v3_struct_carved_fanatic_relief_bricks",
        floor_block="latexcraft:v3_struct_temple_flagstone_paving",
        trim_block="latexcraft:v3_struct_gothic_arch_trim",
    )
    # Recessed ossuary bone-block columns inlaid in east & west crypt walls (x=1, x=9)
    for z in (3, 5, 7):
        b.fill(1, 2, z, 1, 5, z, "minecraft:bone_block", {"axis": "y"})
        b.fill(9, 2, z, 9, 5, z, "minecraft:bone_block", {"axis": "y"})
    for cx, cz in ((2, 2), (8, 2), (2, 8), (8, 8)):
        b.fill(cx, 2, cz, cx, 9, cz, "latexcraft:v3_struct_fluted_temple_column", {"axis": "y"})

    # Velvet carpet runner down central nave + bone-rubber chandelier overhead
    for z in range(2, 9):
        b.set(5, 2, z, "latexcraft:v3_decor_velvet_altar_carpet", {"facing": "south", "mode": "1"})
    b.set(5, 9, 5, "minecraft:iron_chain", {"axis": "y"})
    b.set(5, 8, 5, "latexcraft:v3_decor_bone_rubber_chandelier", {"facing": "south", "mode": "1"})
    b.set(3, 9, 5, "latexcraft:v3_decor_chain_censer", {"facing": "east", "mode": "1"})
    b.set(7, 9, 5, "latexcraft:v3_decor_chain_censer", {"facing": "west", "mode": "1"})

    # Reliquary altar dais (north alcove x=4..6, z=2), guardian effigies, lockbox & chest
    b.set(5, 2, 2, "latexcraft:v3_struct_vulcanized_ashlar_bricks")
    b.place_chest(5, 3, 2, "south", loot)
    b.set(3, 2, 2, "latexcraft:v3_decor_fanatic_effigy_statue", {"facing": "south", "mode": "1"})
    b.set(7, 2, 2, "latexcraft:v3_decor_fanatic_effigy_statue", {"facing": "south", "mode": "1"})
    b.set(2, 2, 6, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "east", "mode": "1"})
    b.set(8, 2, 6, "latexcraft:v3_decor_obsidian_brazier_crimson", {"facing": "west", "mode": "1"})
    b.set(2, 2, 4, "latexcraft:v3_decor_cracked_vault_lockbox", {"facing": "east", "mode": "1"})
    b.set(8, 2, 4, "latexcraft:v3_decor_ancient_seal_monolith", {"facing": "west", "mode": "1"})
    return b


# =============================================================================
# METADATA SPECS: ALL 20 SMALL STRUCTURES + 50 V3 BIOME COVERAGE + 5 SETS
# =============================================================================

@dataclass(frozen=True)
class SmallStructureSpec:
    slug: str
    theme: str
    structure_set: str
    builder_fn: Any
    biomes: tuple[str, ...]
    start_height: dict[str, Any]
    heightmap: str | None
    step: str
    terrain_adaptation: str
    liquid_settings: str
    dimension_padding: int | None
    spawn_overrides: dict[str, Any]
    loot_pools: list[dict[str, Any]]
    skirt_depth: int


def _item(name: str, weight: int, min_c: int | None = None, max_c: int | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"type": "minecraft:item", "name": name, "weight": weight}
    if min_c is not None and max_c is not None:
        e["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": min_c, "max": max_c},
        }
    return e


def _pool(min_r: int, max_r: int, entries: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "rolls": {"type": "minecraft:uniform", "min": min_r, "max": max_r},
        "entries": entries,
    }


def _spawns_monster(*entries: tuple[str, int, int]) -> dict[str, Any]:
    return {
        "monster": {
            "bounding_box": "full",
            "spawns": [{"type": t, "weight": w, "count": c} for t, w, c in entries],
        }
    }


def _spawns_aquatic(monsters: list[tuple[str, int, int]], water: list[tuple[str, int, int]]) -> dict[str, Any]:
    return {
        "monster": {
            "bounding_box": "full",
            "spawns": [{"type": t, "weight": w, "count": c} for t, w, c in monsters],
        },
        "water_creature": {
            "bounding_box": "full",
            "spawns": [{"type": t, "weight": w, "count": c} for t, w, c in water],
        },
    }


STRUCTURE_SETS: list[dict[str, Any]] = [
    {
        "id": "v3_str_sm_volcanic",
        "theme": "volcanic",
        "spacing": 24,
        "separation": 11,
        "salt": 1304117231,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
    },
    {
        "id": "v3_str_sm_lush",
        "theme": "lush",
        "spacing": 24,
        "separation": 11,
        "salt": 1304228347,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
    },
    {
        "id": "v3_str_sm_aquatic",
        "theme": "aquatic",
        "spacing": 26,
        "separation": 12,
        "salt": 1304339463,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
    },
    {
        "id": "v3_str_sm_crystal",
        "theme": "crystal",
        "spacing": 24,
        "separation": 11,
        "salt": 1304450579,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
    },
    {
        "id": "v3_str_sm_cavern",
        "theme": "cavern",
        "spacing": 22,
        "separation": 10,
        "salt": 1304561693,
        "exclusion_zone": {"chunk_count": 4, "other_set": "latexcraft:leviathan_citadel"},
    },
]

SPECS: list[SmallStructureSpec] = [
    # ==================== VOLCANIC (4) ====================
    SmallStructureSpec(
        slug="molten_vent_shrine",
        theme="volcanic",
        structure_set="v3_str_sm_volcanic",
        builder_fn=build_molten_vent_shrine,
        biomes=(
            "latexcraft:v3_volc_molten_latex_caldera",
            "latexcraft:v3_volc_sulfur_vent_basin",
            "latexcraft:v3_volc_black_lava_cascade_chasm",
            "latexcraft:v3_volc_magma_vein_pillars",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:spire_sentinel", 7, 1),
            ("latexcraft:vulcanized_juggernaut", 4, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:raw_vulcanite", 12, 2, 5),
                _item("latexcraft:vulcanite_ingot", 8, 1, 3),
                _item("latexcraft:carbon_black_dust", 10, 3, 7),
                _item("minecraft:obsidian", 9, 2, 5),
            ]),
            _pool(1, 2, [
                _item("latexcraft:molten_latex_bucket", 6),
                _item("latexcraft:v3_decor_obsidian_brazier_crimson", 8, 1, 2),
                _item("latexcraft:v3_struct_molten_veined_basalt_brick", 9, 4, 10),
                _item("minecraft:magma_cream", 8, 2, 4),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:vulcanite_crystal", 7, 1, 3),
                _item("minecraft:fire_charge", 8, 2, 4),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="emissive_spire_waystone",
        theme="volcanic",
        structure_set="v3_str_sm_volcanic",
        builder_fn=build_emissive_spire_waystone,
        biomes=(
            "latexcraft:v3_volc_emissive_needle_badlands",
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:v3_volc_shattered_gloss_monoliths",
            "latexcraft:v3_volc_magma_vein_pillars",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:spire_sentinel", 8, 1),
            ("latexcraft:goo_swooper", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:cinnabar_crystal", 11, 2, 5),
                _item("latexcraft:obsidian_quartz_shard", 10, 2, 6),
                _item("latexcraft:vulcanite_dust", 9, 2, 5),
                _item("minecraft:crying_obsidian", 7, 1, 3),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_illuminated_waystone", 6),
                _item("latexcraft:v3_geo_spire_emissive_obsidian_needle", 8, 2, 4),
                _item("minecraft:compass", 7),
                _item("minecraft:ender_pearl", 6, 1, 2),
            ]),
            _pool(1, 1, [
                _item("latexcraft:rubber_steel_ingot", 9, 2, 4),
                _item("latexcraft:polished_obsidian_quartz", 8, 2, 4),
                _item("minecraft:experience_bottle", 7, 2, 4),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="obsidian_lava_obelisk",
        theme="volcanic",
        structure_set="v3_str_sm_volcanic",
        builder_fn=build_obsidian_lava_obelisk,
        biomes=(
            "latexcraft:v3_volc_obsidian_spire_wastes",
            "latexcraft:v3_volc_black_lava_cascade_chasm",
            "latexcraft:v3_volc_molten_latex_caldera",
            "latexcraft:v3_volc_charred_polymer_canyon",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:latex_cultist", 7, 2),
            ("latexcraft:spire_sentinel", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:vulcanite_ingot", 10, 1, 3),
                _item("latexcraft:obsidian_quartz_shard", 11, 2, 5),
                _item("latexcraft:v3_struct_obsidian_latex_fortress_brick", 10, 4, 10),
                _item("minecraft:blaze_powder", 8, 2, 4),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_conduit_obelisk", 6),
                _item("latexcraft:v3_decor_ritual_offering_basin", 7),
                _item("latexcraft:v3_struct_crimson_rune_tile", 9, 2, 6),
                _item("minecraft:gold_ingot", 8, 2, 5),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:molten_latex_bucket", 5),
                _item("minecraft:diamond", 4, 1, 2),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="cinder_explorer_camp",
        theme="volcanic",
        structure_set="v3_str_sm_volcanic",
        builder_fn=build_cinder_explorer_camp,
        biomes=(
            "latexcraft:v3_volc_cinder_rubber_crags",
            "latexcraft:v3_volc_vulcanized_ash_flats",
            "latexcraft:v3_volc_charred_polymer_canyon",
            "latexcraft:v3_volc_sulfur_vent_basin",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:latex_prowler", 7, 1),
            ("latexcraft:goo_slime_stalker", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:ferro_polymer_ingot", 10, 2, 4),
                _item("latexcraft:carbon_shale_chunk", 12, 3, 7),
                _item("latexcraft:rubber_steel_ingot", 9, 1, 3),
                _item("minecraft:coal", 10, 4, 10),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_hazard_beacon", 7),
                _item("latexcraft:v3_decor_cracked_vault_lockbox", 7),
                _item("minecraft:iron_ingot", 10, 3, 6),
                _item("minecraft:bucket", 8, 1, 2),
            ]),
            _pool(1, 1, [
                _item("latexcraft:tactical_gas_mask", 4),
                _item("latexcraft:rubber_steel_boots", 5),
                _item("latexcraft:rubber_steel_baton", 6),
                _item("minecraft:golden_apple", 5),
            ]),
        ],
        skirt_depth=5,
    ),

    # ==================== LUSH (4) ====================
    SmallStructureSpec(
        slug="rubber_tapper_shack",
        theme="lush",
        structure_set="v3_str_sm_lush",
        builder_fn=build_rubber_tapper_shack,
        biomes=(
            "latexcraft:v3_lush_primeval_rubber_rainforest",
            "latexcraft:v3_lush_emerald_gloss_jungle",
            "latexcraft:v3_lush_silkbark_oldgrowth",
            "latexcraft:v3_lush_dewdrop_latex_meadow",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:rubber_weaver", 7, 1),
            ("latexcraft:latex_prowler", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:elastium_ingot", 9, 1, 3),
                _item("latexcraft:banyan_rubber_log", 12, 4, 10),
                _item("latexcraft:latex_tap", 10, 1, 3),
                _item("minecraft:slime_ball", 9, 2, 5),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_fluid_manifold_hub", 7),
                _item("latexcraft:latex_tank_small", 6),
                _item("latexcraft:v3_decor_pressurized_pipe", 9, 3, 6),
                _item("minecraft:bucket", 8, 1, 2),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:elastium_sheet", 8, 2, 4),
                _item("minecraft:emerald", 6, 1, 3),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="weeping_canopy_shrine",
        theme="lush",
        structure_set="v3_str_sm_lush",
        builder_fn=build_weeping_canopy_shrine,
        biomes=(
            "latexcraft:v3_lush_weeping_white_canopy",
            "latexcraft:v3_lush_giant_canopy_sanctuary",
            "latexcraft:v3_lush_velvet_moss_highlands",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:velvet_tentacle_mimic", 6, 1),
            ("latexcraft:rubber_weaver", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:weeping_white_latex_log", 11, 4, 10),
                _item("latexcraft:silicone_beryl_crystal", 9, 2, 4),
                _item("latexcraft:aether_elastomer_shard", 7, 1, 3),
                _item("minecraft:glow_berries", 10, 3, 7),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_chain_censer", 7),
                _item("latexcraft:v3_decor_velvet_altar_carpet", 9, 2, 5),
                _item("latexcraft:v3_decor_illuminated_waystone", 6),
                _item("minecraft:lantern", 8, 1, 3),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("minecraft:golden_apple", 6),
                _item("minecraft:experience_bottle", 8, 2, 4),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="amber_sap_collecting_post",
        theme="lush",
        structure_set="v3_str_sm_lush",
        builder_fn=build_amber_sap_collecting_post,
        biomes=(
            "latexcraft:v3_lush_amber_sap_fen",
            "latexcraft:v3_lush_elastomer_mangroves",
            "latexcraft:v3_lush_dewdrop_latex_meadow",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:goo_slime_stalker", 7, 1),
            ("latexcraft:rubber_weaver", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:candied_resin_amber", 11, 2, 5),
                _item("latexcraft:prismatic_amber_gem", 8, 1, 3),
                _item("latexcraft:cured_resin_amber_block", 9, 2, 5),
                _item("minecraft:honeycomb", 10, 3, 6),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_specimen_tube", 7),
                _item("latexcraft:v3_decor_pressure_gauge_panel", 8, 1, 2),
                _item("latexcraft:tendril_mangrove_log", 9, 4, 8),
                _item("minecraft:copper_ingot", 9, 3, 6),
            ]),
            _pool(1, 1, [
                _item("latexcraft:elastium_ingot", 8, 1, 3),
                _item("latexcraft:prismatic_amber_dust", 9, 2, 5),
                _item("minecraft:spyglass", 5),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="mossy_vine_gazebo",
        theme="lush",
        structure_set="v3_str_sm_lush",
        builder_fn=build_mossy_vine_gazebo,
        biomes=(
            "latexcraft:v3_lush_overgrown_vine_gorge",
            "latexcraft:v3_lush_velvet_moss_highlands",
            "latexcraft:v3_lush_giant_canopy_sanctuary",
            "latexcraft:v3_lush_emerald_gloss_jungle",
            "latexcraft:v3_lush_silkbark_oldgrowth",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:velvet_lasher_polyp", 6, 1),
            ("latexcraft:latex_prowler", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:hollow_root_giant_log", 10, 4, 8),
                _item("latexcraft:raw_elastium", 10, 2, 5),
                _item("minecraft:moss_block", 11, 4, 8),
                _item("minecraft:book", 8, 1, 3),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_ornate_temple_lectern", 7),
                _item("latexcraft:v3_decor_suspended_cage_lantern", 8, 1, 2),
                _item("latexcraft:v3_struct_weathered_temple_bricks", 9, 4, 10),
                _item("minecraft:paper", 8, 3, 6),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("minecraft:name_tag", 6),
                _item("minecraft:emerald", 7, 1, 3),
            ]),
        ],
        skirt_depth=5,
    ),

    # ==================== AQUATIC (4, STRICTLY FLUID-LOGGED) ====================
    SmallStructureSpec(
        slug="sunken_phosphor_buoy",
        theme="aquatic",
        structure_set="v3_str_sm_aquatic",
        builder_fn=build_sunken_phosphor_buoy,
        biomes=(
            "latexcraft:v3_aqua_midnight_jellyfish_sea",
            "latexcraft:v3_aqua_luminous_kelp_abyss",
            "latexcraft:v3_aqua_sunken_resin_atoll",
            "latexcraft:v3_aqua_opalescent_latex_lagoon",
        ),
        start_height={"absolute": -5},
        heightmap="OCEAN_FLOOR_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="apply_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_aquatic(
            [("latexcraft:abyssal_goo_hound", 6, 1)],
            [("latexcraft:latex_manta_ray", 6, 1), ("latexcraft:pearlescent_jelly_leviathan", 4, 1)],
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:phosphor_crystal", 12, 2, 5),
                _item("latexcraft:phosphor_dust", 10, 3, 6),
                _item("minecraft:prismarine_crystals", 10, 2, 5),
                _item("minecraft:glow_ink_sac", 9, 2, 4),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_jelly_lantern", 8, 1, 2),
                _item("latexcraft:v3_decor_abyssal_sonar_buoy", 6),
                _item("latexcraft:v3_struct_abyssal_dome_glass", 9, 3, 6),
                _item("minecraft:iron_chain", 8, 3, 6),
            ]),
            _pool(1, 1, [
                _item("latexcraft:abyssal_latexite_ingot", 8, 1, 3),
                _item("minecraft:nautilus_shell", 7, 1, 2),
                _item("minecraft:sea_lantern", 7, 1, 2),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="reef_lantern_shrine",
        theme="aquatic",
        structure_set="v3_str_sm_aquatic",
        builder_fn=build_reef_lantern_shrine,
        biomes=(
            "latexcraft:v3_aqua_neon_coral_goo_reef",
            "latexcraft:v3_aqua_sunken_resin_atoll",
            "latexcraft:v3_aqua_luminous_kelp_abyss",
            "latexcraft:v3_aqua_midnight_jellyfish_sea",
        ),
        start_height={"absolute": -5},
        heightmap="OCEAN_FLOOR_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="apply_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_aquatic(
            [("latexcraft:coral_mimic_crab", 7, 1)],
            [("latexcraft:abyssal_seahorse_drake", 6, 1), ("latexcraft:obsidian_eel_serpent", 5, 1)],
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:phosphor_crystal", 11, 2, 5),
                _item("latexcraft:raw_abyssal_latexite", 10, 2, 5),
                _item("latexcraft:v3_struct_coral_veined_masonry", 9, 4, 10),
                _item("minecraft:prismarine_shard", 10, 3, 6),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_tide_brazier", 8),
                _item("latexcraft:v3_decor_jelly_lantern", 8, 1, 2),
                _item("latexcraft:v3_struct_opalescent_tile", 9, 4, 8),
                _item("minecraft:gold_ingot", 7, 2, 4),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:abyssal_latexite_ingot", 8, 1, 2),
                _item("minecraft:heart_of_the_sea", 2),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="tidal_coral_cairn",
        theme="aquatic",
        structure_set="v3_str_sm_aquatic",
        builder_fn=build_tidal_coral_cairn,
        biomes=(
            "latexcraft:v3_aqua_phosphor_tidepools",
            "latexcraft:v3_aqua_crystal_shore_sea",
            "latexcraft:v3_aqua_glowing_estuary",
            "latexcraft:v3_aqua_opalescent_latex_lagoon",
            "latexcraft:v3_aqua_neon_coral_goo_reef",
        ),
        start_height={"absolute": -5},
        heightmap="OCEAN_FLOOR_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="apply_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_aquatic(
            [("latexcraft:coral_mimic_crab", 7, 1)],
            [("latexcraft:latex_manta_ray", 6, 1)],
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:silicone_beryl_crystal", 11, 2, 4),
                _item("latexcraft:phosphor_dust", 10, 2, 6),
                _item("latexcraft:biolum_coralwood_log", 9, 4, 8),
                _item("minecraft:nautilus_shell", 8, 1, 2),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_tide_brazier", 7),
                _item("latexcraft:v3_struct_sunken_phosphor_bricks", 10, 4, 10),
                _item("latexcraft:refined_silicone", 8, 2, 4),
                _item("minecraft:lapis_lazuli", 8, 3, 6),
            ]),
            _pool(1, 1, [
                _item("latexcraft:phosphor_crystal", 9, 2, 4),
                _item("minecraft:spyglass", 6),
                _item("minecraft:emerald", 6, 1, 3),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="abyssal_sonar_marker",
        theme="aquatic",
        structure_set="v3_str_sm_aquatic",
        builder_fn=build_abyssal_sonar_marker,
        biomes=(
            "latexcraft:v3_aqua_bioluminescent_trench",
            "latexcraft:v3_aqua_abyssal_thermal_chimneys",
            "latexcraft:v3_aqua_luminous_kelp_abyss",
            "latexcraft:v3_aqua_midnight_jellyfish_sea",
        ),
        start_height={"absolute": -5},
        heightmap="OCEAN_FLOOR_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="apply_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_aquatic(
            [("latexcraft:abyssal_kraken_spawn", 6, 1)],
            [("latexcraft:abyssal_angler_leviathan", 5, 1), ("latexcraft:obsidian_eel_serpent", 6, 1)],
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:abyssal_latexite_ingot", 10, 1, 3),
                _item("latexcraft:abyssal_latexite_dust", 10, 2, 5),
                _item("latexcraft:ferro_polymer_plate", 9, 2, 4),
                _item("minecraft:redstone", 9, 4, 8),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_abyssal_sonar_buoy", 8),
                _item("latexcraft:v3_decor_sunken_anchor_pillar", 7, 1, 2),
                _item("latexcraft:v3_struct_led_strip_paneling", 8, 2, 5),
                _item("minecraft:compass", 7),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:phosphor_crystal", 8, 2, 4),
                _item("minecraft:diamond", 4, 1, 2),
            ]),
        ],
        skirt_depth=5,
    ),

    # ==================== CRYSTAL / FANATIC (4) ====================
    SmallStructureSpec(
        slug="fanatic_roadside_totem",
        theme="crystal",
        structure_set="v3_str_sm_crystal",
        builder_fn=build_fanatic_roadside_totem,
        biomes=(
            "latexcraft:v3_crys_fanatic_cathedral_wastes",
            "latexcraft:v3_crys_cinnabar_crystal_steppe",
            "latexcraft:v3_crys_sovereign_crown_plateau",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:latex_cultist", 8, 2),
            ("latexcraft:spire_sentinel", 4, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:cinnabar_crystal", 11, 2, 5),
                _item("latexcraft:cinnabar_dust", 10, 3, 6),
                _item("latexcraft:v3_struct_vulcanized_ashlar_bricks", 9, 4, 10),
                _item("minecraft:gold_ingot", 8, 2, 5),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_fanatic_banner_totem", 8),
                _item("latexcraft:v3_decor_rose_window", 6),
                _item("latexcraft:v3_decor_velvet_altar_carpet", 8, 2, 5),
                _item("latexcraft:reinforced_collar", 6),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:rubber_steel_ingot", 8, 2, 4),
                _item("minecraft:golden_apple", 5),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="prismatic_crystal_cairn",
        theme="crystal",
        structure_set="v3_str_sm_crystal",
        builder_fn=build_prismatic_crystal_cairn,
        biomes=(
            "latexcraft:v3_crys_prismatic_quartz_spirelands",
            "latexcraft:v3_crys_violet_resonant_dunes",
            "latexcraft:v3_crys_cinnabar_crystal_steppe",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_thin",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:prismatic_crystal_wraith", 7, 1),
            ("latexcraft:amethyst_mimic_sentinel", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:prismatic_amber_gem", 11, 1, 4),
                _item("latexcraft:obsidian_quartz_shard", 10, 2, 6),
                _item("minecraft:amethyst_shard", 11, 4, 9),
                _item("minecraft:quartz", 9, 4, 8),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_crystal_resonance_bell", 7),
                _item("latexcraft:v3_decor_emissive_rune_pedestal", 7),
                _item("latexcraft:v3_geo_gem_prismatic_cluster_medium", 8, 1, 3),
                _item("minecraft:glowstone_dust", 8, 3, 7),
            ]),
            _pool(1, 1, [
                _item("latexcraft:aether_elastomer_shard", 8, 1, 3),
                _item("latexcraft:polished_obsidian_quartz", 9, 2, 4),
                _item("minecraft:echo_shard", 4, 1, 2),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="chrome_relay_pylon",
        theme="crystal",
        structure_set="v3_str_sm_crystal",
        builder_fn=build_chrome_relay_pylon,
        biomes=(
            "latexcraft:v3_crys_chrome_monolith_plains",
            "latexcraft:v3_crys_shattered_containment_grounds",
            "latexcraft:v3_crys_electro_polymer_marsh",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:latex_drone", 8, 2),
            ("latexcraft:crystal_mantis_stalker", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:chrome_ferrite_ingot", 11, 2, 4),
                _item("latexcraft:chrome_ferrite_plate", 9, 2, 4),
                _item("latexcraft:ferro_polymer_ingot", 10, 2, 4),
                _item("minecraft:redstone", 10, 4, 10),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_control_console", 7),
                _item("latexcraft:v3_decor_emergency_shutoff_lever", 8, 1, 2),
                _item("latexcraft:v3_struct_chrome_deck_tile", 9, 4, 10),
                _item("minecraft:clock", 6),
            ]),
            _pool(1, 1, [
                _item("latexcraft:rubber_steel_ingot", 9, 2, 4),
                _item("latexcraft:rubber_steel_helmet", 4),
                _item("latexcraft:gas_mask", 5),
            ]),
        ],
        skirt_depth=5,
    ),
    SmallStructureSpec(
        slug="mirror_flat_altar",
        theme="crystal",
        structure_set="v3_str_sm_crystal",
        builder_fn=build_mirror_flat_altar,
        biomes=(
            "latexcraft:v3_crys_mirror_gloss_salt_flats",
            "latexcraft:v3_crys_alabaster_rubber_terraces",
            "latexcraft:v3_crys_sovereign_crown_plateau",
            "latexcraft:v3_crys_violet_resonant_dunes",
        ),
        start_height={"absolute": -5},
        heightmap="WORLD_SURFACE_WG",
        step="surface_structures",
        terrain_adaptation="beard_box",
        liquid_settings="ignore_waterlogging",
        dimension_padding=None,
        spawn_overrides=_spawns_monster(
            ("latexcraft:prismatic_crystal_wraith", 6, 1),
            ("latexcraft:latex_cultist", 6, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:silicone_beryl_crystal", 11, 2, 5),
                _item("latexcraft:refined_silicone", 10, 2, 4),
                _item("latexcraft:aether_elastomer_ingot", 7, 1, 2),
                _item("minecraft:quartz", 10, 4, 8),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_boss_trophy_plinth", 6),
                _item("latexcraft:v3_decor_obsidian_brazier_cyan", 8, 1, 2),
                _item("latexcraft:v3_struct_luminous_mosaic_floor", 9, 4, 8),
                _item("minecraft:ender_pearl", 7, 1, 2),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("minecraft:diamond", 5, 1, 2),
                _item("minecraft:experience_bottle", 8, 2, 5),
            ]),
        ],
        skirt_depth=5,
    ),

    # ==================== CAVERN (4, UNDERGROUND ENCLOSED) ====================
    SmallStructureSpec(
        slug="cavern_drill_cache",
        theme="cavern",
        structure_set="v3_str_sm_cavern",
        builder_fn=build_cavern_drill_cache,
        biomes=(
            "latexcraft:v3_cave_deep_elastomer_core",
            "latexcraft:v3_cave_molten_latex_magma_vault",
            "latexcraft:v3_cave_vulcanized_dripstone_chasm",
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
        ),
        start_height={
            "type": "minecraft:uniform",
            "min_inclusive": {"absolute": -42},
            "max_inclusive": {"absolute": -22},
        },
        heightmap=None,
        step="underground_structures",
        terrain_adaptation="encapsulate",
        liquid_settings="ignore_waterlogging",
        dimension_padding=8,
        spawn_overrides=_spawns_monster(
            ("latexcraft:basalt_burrower", 7, 1),
            ("latexcraft:cavern_obsidian_beetle_titan", 4, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:raw_ferro_polymer", 11, 2, 6),
                _item("latexcraft:raw_chrome_ferrite", 10, 2, 5),
                _item("latexcraft:raw_vulcanite", 10, 2, 5),
                _item("minecraft:raw_iron", 9, 3, 7),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_pressurized_pipe", 9, 4, 8),
                _item("latexcraft:v3_decor_hazard_beacon", 7),
                _item("latexcraft:v3_struct_hazard_steel_girder", 9, 3, 6),
                _item("minecraft:raw_gold", 8, 2, 5),
            ]),
            _pool(1, 1, [
                _item("latexcraft:rubber_steel_ingot", 9, 2, 4),
                _item("latexcraft:ferro_polymer_plate", 8, 2, 4),
                _item("minecraft:diamond", 5, 1, 2),
            ]),
        ],
        skirt_depth=2,
    ),
    SmallStructureSpec(
        slug="spore_lantern_shrine",
        theme="cavern",
        structure_set="v3_str_sm_cavern",
        builder_fn=build_spore_lantern_shrine,
        biomes=(
            "latexcraft:v3_cave_spore_lantern_hollows",
            "latexcraft:v3_cave_flooded_biolum_grotto",
            "latexcraft:v3_cave_hanging_tendril_caverns",
            "latexcraft:v3_cave_liquid_white_aquifers",
        ),
        start_height={
            "type": "minecraft:uniform",
            "min_inclusive": {"absolute": -14},
            "max_inclusive": {"absolute": 2},
        },
        heightmap=None,
        step="underground_structures",
        terrain_adaptation="encapsulate",
        liquid_settings="ignore_waterlogging",
        dimension_padding=8,
        spawn_overrides=_spawns_monster(
            ("latexcraft:cavern_spore_stalker", 8, 2),
            ("latexcraft:stalactite_lurker", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:phosphor_crystal", 11, 2, 5),
                _item("latexcraft:elastium_dust", 10, 3, 6),
                _item("minecraft:glow_berries", 10, 3, 7),
                _item("minecraft:amethyst_shard", 9, 3, 6),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_wall_sconce_biolum", 8, 1, 3),
                _item("latexcraft:v3_decor_emissive_rune_pedestal", 7),
                _item("latexcraft:v3_flora_fungi_cyan_lantern", 9, 2, 5),
                _item("minecraft:soul_lantern", 8, 1, 3),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 2),
                _item("latexcraft:silicone_beryl_crystal", 8, 2, 4),
                _item("minecraft:experience_bottle", 7, 2, 4),
            ]),
        ],
        skirt_depth=2,
    ),
    SmallStructureSpec(
        slug="subterranean_goo_trap_alcove",
        theme="cavern",
        structure_set="v3_str_sm_cavern",
        builder_fn=build_subterranean_goo_trap_alcove,
        biomes=(
            "latexcraft:v3_cave_hanging_tendril_caverns",
            "latexcraft:v3_cave_obsidian_root_tunnels",
            "latexcraft:v3_cave_vulcanized_dripstone_chasm",
            "latexcraft:v3_cave_flooded_biolum_grotto",
        ),
        start_height={
            "type": "minecraft:uniform",
            "min_inclusive": {"absolute": -30},
            "max_inclusive": {"absolute": -10},
        },
        heightmap=None,
        step="underground_structures",
        terrain_adaptation="encapsulate",
        liquid_settings="ignore_waterlogging",
        dimension_padding=8,
        spawn_overrides=_spawns_monster(
            ("latexcraft:latex_tendril_horror", 6, 1),
            ("latexcraft:obsidian_cave_centipede", 6, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("latexcraft:raw_elastium", 11, 2, 5),
                _item("latexcraft:latex_goo_trap", 9, 2, 4),
                _item("latexcraft:pressure_goo_mine", 8, 1, 3),
                _item("minecraft:slime_ball", 10, 3, 6),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_petrified_tendril_arch", 7),
                _item("latexcraft:v3_decor_obsidian_brazier_black", 8, 1, 2),
                _item("latexcraft:rubber_rope_launcher", 5),
                _item("minecraft:phantom_membrane", 7, 1, 3),
            ]),
            _pool(1, 1, [
                _item("latexcraft:processed_latex_orb", 9, 1, 3),
                _item("latexcraft:elastium_ingot", 8, 2, 4),
                _item("minecraft:golden_apple", 5),
            ]),
        ],
        skirt_depth=2,
    ),
    SmallStructureSpec(
        slug="catacomb_bone_reliquary",
        theme="cavern",
        structure_set="v3_str_sm_cavern",
        builder_fn=build_catacomb_bone_reliquary,
        biomes=(
            "latexcraft:v3_cave_sunken_fanatic_catacombs",
            "latexcraft:v3_cave_obsidian_root_tunnels",
            "latexcraft:v3_cave_abyssal_geode_labyrinth",
            "latexcraft:v3_cave_deep_elastomer_core",
        ),
        start_height={
            "type": "minecraft:uniform",
            "min_inclusive": {"absolute": -36},
            "max_inclusive": {"absolute": -18},
        },
        heightmap=None,
        step="underground_structures",
        terrain_adaptation="encapsulate",
        liquid_settings="ignore_waterlogging",
        dimension_padding=8,
        spawn_overrides=_spawns_monster(
            ("latexcraft:latex_cultist", 7, 2),
            ("latexcraft:crimson_cavern_serpent", 5, 1),
        ),
        loot_pools=[
            _pool(2, 4, [
                _item("minecraft:bone", 11, 4, 9),
                _item("latexcraft:cinnabar_crystal", 10, 2, 4),
                _item("latexcraft:obsidian_quartz_shard", 10, 2, 5),
                _item("minecraft:gold_ingot", 9, 2, 5),
            ]),
            _pool(1, 2, [
                _item("latexcraft:v3_decor_bone_rubber_chandelier", 7),
                _item("latexcraft:v3_decor_ancient_seal_monolith", 7),
                _item("latexcraft:v3_decor_cracked_vault_lockbox", 8),
                _item("minecraft:bone_meal", 8, 4, 8),
            ]),
            _pool(1, 1, [
                _item("latexcraft:aether_elastomer_ingot", 7, 1, 2),
                _item("latexcraft:processed_latex_orb", 9, 1, 3),
                _item("minecraft:echo_shard", 5, 1, 2),
            ]),
        ],
        skirt_depth=2,
    ),
]


# =============================================================================
# WRITERS & STRICT INTEGRITY VALIDATORS
# =============================================================================

def write_json_no_bom(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def load_valid_disk_registries() -> tuple[set[str], set[str], set[str]]:
    blocks = {f"{MOD_ID}:{p.stem}" for p in (ASSETS_ROOT / "blockstates").glob("*.json")}
    items = {f"{MOD_ID}:{p.stem}" for p in (ASSETS_ROOT / "items").glob("*.json")}
    biomes = {f"{MOD_ID}:{p.stem}" for p in (DATA_ROOT / "worldgen" / "biome").glob("*.json") if not p.stem.startswith("_")}
    return blocks, items, biomes


def validate_palette_properties(struct_name: str, bid: str, props: dict[str, str], aquatic: bool) -> list[str]:
    errs: list[str] = []
    if bid == "minecraft:chain":
        errs.append(f"{struct_name}: forbidden legacy minecraft:chain")
    if bid in AQUATIC_FLUIDLOGGED_DECOR:
        expected = {"facing", "waterlogged", "latex_fluid", "mode"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
        if aquatic and props.get("latex_fluid") != "black_latex":
            errs.append(f"{struct_name}: aquatic {bid} must set latex_fluid=black_latex")
    elif bid in V3_DECOR_STANDARD:
        expected = {"facing", "waterlogged", "mode"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
    elif bid == "latexcraft:v3_decor_pressurized_pipe":
        expected = {"north", "south", "east", "west", "up", "down", "waterlogged", "pressurized"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
    elif bid == "latexcraft:v3_decor_emergency_shutoff_lever":
        expected = {"facing", "waterlogged", "powered"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
    elif bid in POINTED_STALACTITES:
        expected = {"hanging", "waterlogged", "latex_fluid"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
        if aquatic and props.get("latex_fluid") != "black_latex":
            errs.append(f"{struct_name}: aquatic {bid} must set latex_fluid=black_latex")
    elif bid in TAPERED_SPIRES or bid in SIMPLE_FLUIDLOG_FLORA:
        expected = {"waterlogged", "latex_fluid"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
        if aquatic and props.get("latex_fluid") != "black_latex":
            errs.append(f"{struct_name}: aquatic {bid} must set latex_fluid=black_latex")
    elif bid in STACKED_OR_VINE_FLORA:
        expected = {"part", "waterlogged", "latex_fluid"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
        if aquatic and props.get("latex_fluid") != "black_latex":
            errs.append(f"{struct_name}: aquatic {bid} must set latex_fluid=black_latex")
    elif bid.startswith("latexcraft:v3_geo_gem_") and not bid.endswith("_budding_core"):
        expected = {"facing", "waterlogged", "latex_fluid"}
        if set(props.keys()) != expected:
            errs.append(f"{struct_name}: {bid} props {set(props.keys())} != {expected}")
        if aquatic and props.get("latex_fluid") != "black_latex":
            errs.append(f"{struct_name}: aquatic {bid} must set latex_fluid=black_latex")
    elif bid in ("minecraft:chest", "latexcraft:v3_struct_scorched_chrome_grating", "minecraft:iron_chain") or bid.endswith(("_stairs", "_slab", "_wall")):
        if aquatic and props.get("waterlogged") != "true":
            errs.append(f"{struct_name}: aquatic {bid} must set waterlogged=true")
    return errs


def validate_structure(spec: SmallStructureSpec, b: SmallStructureBuilder, valid_blocks: set[str], valid_items: set[str]) -> list[str]:
    errs: list[str] = []
    full_name = f"v3_str_sm_{spec.slug}"
    loot_id = f"{MOD_ID}:chests/{full_name}"

    # 1. Footprint check
    if not (7 <= b.sx <= 13 and 7 <= b.sz <= 13):
        errs.append(f"{full_name}: footprint {b.sx}x{b.sz} outside 7..13")

    # 2. Aquatic zero-air rule
    if b.aquatic:
        air_blocks = [pos for pos, (bid, _, _) in b.grid.items() if bid == "minecraft:air"]
        if air_blocks:
            errs.append(f"{full_name}: aquatic structure must have 0 minecraft:air blocks, found {len(air_blocks)}")

    # 3. Palette block IDs + properties
    chests = 0
    for pos, (bid, props, be_nbt) in b.grid.items():
        if bid.startswith(f"{MOD_ID}:"):
            if bid not in valid_blocks:
                errs.append(f"{full_name}: unknown latexcraft block {bid} at {pos}")
        elif bid.startswith("minecraft:"):
            if bid not in VALID_VANILLA_BLOCKS:
                errs.append(f"{full_name}: unverified vanilla block {bid} at {pos}")
        else:
            errs.append(f"{full_name}: unexpected namespace {bid}")
        errs.extend(validate_palette_properties(full_name, bid, props, b.aquatic))

        if bid == "minecraft:chest":
            chests += 1
            if be_nbt is None or be_nbt.value.get("LootTable").value != loot_id:
                errs.append(f"{full_name}: chest at {pos} missing matching LootTable {loot_id}")
            above = b.get(pos[0], pos[1] + 1, pos[2])
            if above is not None and is_full_solid_cube(above[0], above[1]):
                errs.append(f"{full_name}: chest at {pos} blocked above by {above[0]}")

        # Wall-mounted backing check
        if bid in WALL_MOUNTED_DECOR:
            face = props.get("facing", "north")
            opp = OPPOSITE_DIR[face]
            dx, dy, dz = DIR_DELTA[opp]
            back = b.get(pos[0] + dx, pos[1] + dy, pos[2] + dz)
            if back is None or not is_full_solid_cube(back[0], back[1]):
                errs.append(f"{full_name}: wall-mounted {bid} at {pos} (facing={face}) lacks solid wall backing at {(pos[0]+dx,pos[1]+dy,pos[2]+dz)}")

        # Hanging prop anchor check
        if bid in HANGING_DECOR or (bid in POINTED_STALACTITES and props.get("hanging") == "true"):
            above = b.get(pos[0], pos[1] + 1, pos[2])
            if above is None or above[0] in ("minecraft:air", "minecraft:structure_void"):
                errs.append(f"{full_name}: hanging {bid} at {pos} has no ceiling anchor above")

        # Door integrity check
        if bid.endswith("_door") and props.get("half") == "lower":
            up = b.get(pos[0], pos[1] + 1, pos[2])
            if up is None or up[0] != bid or up[1].get("half") != "upper":
                errs.append(f"{full_name}: door lower at {pos} missing upper half")
            floor = b.get(pos[0], pos[1] - 1, pos[2])
            if floor is None or not is_full_solid_cube(floor[0], floor[1]):
                errs.append(f"{full_name}: door at {pos} lacks solid floor below")
            lintel = b.get(pos[0], pos[1] + 2, pos[2])
            if lintel is None or not is_full_solid_cube(lintel[0], lintel[1]):
                errs.append(f"{full_name}: door at {pos} lacks solid lintel above")

    if chests < 1:
        errs.append(f"{full_name}: has 0 chests")

    # 4. 6-neighbor connectivity BFS from y=0 foundation (ZERO floating blocks!)
    non_air = {pos for pos, (bid, _, _) in b.grid.items() if bid not in ("minecraft:air", "minecraft:structure_void")}
    y0 = [pos for pos in non_air if pos[1] == 0]
    if len(y0) < min(b.sx, b.sz):
        errs.append(f"{full_name}: weak y=0 foundation ({len(y0)} blocks)")
    q = collections.deque(y0)
    visited = set(y0)
    while q:
        cx, cy, cz = q.popleft()
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in non_air and nb not in visited:
                visited.add(nb)
                q.append(nb)
    floating = non_air - visited
    if floating:
        sample = [(p, b.grid[p][0]) for p in sorted(floating)[:5]]
        errs.append(f"{full_name}: {len(floating)} floating blocks: {sample}")

    # 5. Loot table validation
    seen_items: set[str] = set()
    if len(spec.loot_pools) < 2:
        errs.append(f"{full_name}: loot table must have >=2 pools")
    for pi, pool in enumerate(spec.loot_pools):
        for entry in pool["entries"]:
            item_id = entry["name"]
            if item_id in FORBIDDEN_BOSS_ITEMS:
                errs.append(f"{full_name}: forbidden boss item {item_id}")
            if item_id in seen_items:
                errs.append(f"{full_name}: duplicate item {item_id} across loot pools")
            seen_items.add(item_id)
            if item_id.startswith(f"{MOD_ID}:"):
                if item_id not in valid_items:
                    errs.append(f"{full_name}: unknown latexcraft loot item {item_id}")
            elif item_id.startswith("minecraft:"):
                if item_id not in VALID_VANILLA_ITEMS:
                    errs.append(f"{full_name}: unverified vanilla loot item {item_id}")
            else:
                errs.append(f"{full_name}: bad loot item namespace {item_id}")

    return errs


def verify_salts_globally() -> list[str]:
    errs: list[str] = []
    existing_salts: dict[int, str] = {}
    ss_dir = DATA_ROOT / "worldgen" / "structure_set"
    for p in ss_dir.glob("*.json"):
        if p.stem.startswith("v3_str_sm_"):
            continue
        d = json.loads(p.read_text("utf-8"))
        s = d.get("placement", {}).get("salt")
        if isinstance(s, int):
            existing_salts[s] = f"worldgen/structure_set/{p.name}"

    repo_root = MOD_ROOT.parents[2]
    cristel_dir = repo_root / "config" / "cristellib"
    if cristel_dir.is_dir():
        for p in cristel_dir.rglob("*.json5"):
            txt = p.read_text("utf-8", errors="replace")
            for m in re.finditer(r'"salt"\s*:\s*(\d+)', txt):
                s = int(m.group(1))
                existing_salts.setdefault(s, str(p.relative_to(repo_root)))

    own_salts: set[int] = set()
    for ss in STRUCTURE_SETS:
        salt = ss["salt"]
        if salt in own_salts:
            errs.append(f"Duplicate salt within small sets: {salt}")
        own_salts.add(salt)
        if salt in existing_salts:
            errs.append(f"Salt {salt} for {ss['id']} collides with {existing_salts[salt]}")
    return errs


def main() -> int:
    valid_blocks, valid_items, valid_biomes = load_valid_disk_registries()
    v3_biomes_on_disk = {b for b in valid_biomes if b.startswith(f"{MOD_ID}:v3_")}
    assert len(SPECS) == 20, f"Expected 20 small structures, got {len(SPECS)}"

    all_errors: list[str] = []
    all_errors.extend(verify_salts_globally())

    covered_v3_biomes: set[str] = set()
    structure_biome_tags: dict[str, list[str]] = {}
    all_structure_ids: list[str] = []
    structures_catalog: list[dict[str, Any]] = []
    set_members: dict[str, list[str]] = {ss["id"]: [] for ss in STRUCTURE_SETS}

    nbt_summary_lines: list[str] = []

    for spec in SPECS:
        full_name = f"v3_str_sm_{spec.slug}"
        full_id = f"{MOD_ID}:{full_name}"
        loot_id = f"{MOD_ID}:chests/{full_name}"
        all_structure_ids.append(full_id)
        set_members[spec.structure_set].append(full_id)

        # Verify biomes exist
        for bio in spec.biomes:
            if bio not in valid_biomes:
                all_errors.append(f"{full_name}: unknown biome {bio}")
            if bio.startswith(f"{MOD_ID}:v3_"):
                covered_v3_biomes.add(bio)
        structure_biome_tags[full_name] = list(spec.biomes)

        # 1. Build & validate NBT
        builder = spec.builder_fn(loot_id)
        builder.solve_connections()
        all_errors.extend(validate_structure(spec, builder, valid_blocks, valid_items))

        nbt_file = builder.to_nbt_file()
        nbt_path = DATA_ROOT / "structure" / f"{full_name}.nbt"
        nbt_io.save_nbt(nbt_path, nbt_file, compress=True)
        # Round-trip decode verification
        rt = nbt_io.load_structure(nbt_path)
        assert rt.data_version == DATA_VERSION, f"{full_name}: DataVersion roundtrip mismatch"
        assert rt.palette_name_key == "id" and rt.palette_props_key == "properties", f"{full_name}: palette key mismatch"
        nbt_bytes = nbt_path.stat().st_size

        # 2. Write template_pool/v3_str_sm_<slug>.json
        pool_json = {
            "fallback": "minecraft:empty",
            "elements": [
                {
                    "weight": 1,
                    "element": {
                        "element_type": "minecraft:single_pool_element",
                        "location": full_id,
                        "processors": {"processors": []},
                        "projection": "rigid",
                    },
                }
            ],
        }
        write_json_no_bom(DATA_ROOT / "worldgen" / "template_pool" / f"{full_name}.json", pool_json)

        # 3. Write worldgen/structure/v3_str_sm_<slug>.json
        struct_json: dict[str, Any] = {
            "type": "minecraft:jigsaw",
            "biomes": f"#{MOD_ID}:has_structure/{full_name}",
            "liquid_settings": spec.liquid_settings,
            "max_distance_from_center": 64,
            "size": 1,
            "spawn_overrides": spec.spawn_overrides,
            "start_height": spec.start_height,
            "start_pool": full_id,
            "step": spec.step,
            "terrain_adaptation": spec.terrain_adaptation,
            "use_expansion_hack": False,
        }
        if spec.heightmap is not None:
            struct_json["project_start_to_heightmap"] = spec.heightmap
        if spec.dimension_padding is not None:
            struct_json["dimension_padding"] = spec.dimension_padding
        write_json_no_bom(DATA_ROOT / "worldgen" / "structure" / f"{full_name}.json", struct_json)

        # 4. Write loot_table/chests/v3_str_sm_<slug>.json (MC 26.4 singular 'modifier')
        loot_json = {
            "type": "minecraft:chest",
            "random_sequence": loot_id,
            "pools": spec.loot_pools,
        }
        write_json_no_bom(DATA_ROOT / "loot_table" / "chests" / f"{full_name}.json", loot_json)

        structures_catalog.append({
            "id": full_id,
            "slug": full_name,
            "theme": spec.theme,
            "tier": "small",
            "structure_set": f"{MOD_ID}:{spec.structure_set}",
            "size": [builder.sx, builder.sy, builder.sz],
            "nbt_bytes": nbt_bytes,
            "palette_size": len(rt.palette_tags),
            "block_count": len(rt.blocks),
            "skirt_depth": spec.skirt_depth,
            "fluid_logged": builder.aquatic,
            "underground": builder.underground,
            "loot_table": loot_id,
            "biome_tag": f"#{MOD_ID}:has_structure/{full_name}",
            "biomes": list(spec.biomes),
        })
        nbt_summary_lines.append(
            f"  {full_name:38s} {builder.sx:2d}x{builder.sy:2d}x{builder.sz:2d}  "
            f"pal={len(rt.palette_tags):2d}  blks={len(rt.blocks):4d}  {nbt_bytes:5d}B  [{spec.theme}]"
        )

    # 5. Write 5 balanced structure_sets
    structure_sets_catalog: list[dict[str, Any]] = []
    for ss in STRUCTURE_SETS:
        members = set_members[ss["id"]]
        assert len(members) == 4, f"Expected 4 members in {ss['id']}, got {len(members)}"
        ss_json = {
            "placement": {
                "type": "minecraft:random_spread",
                "exclusion_zone": ss["exclusion_zone"],
                "salt": ss["salt"],
                "separation": ss["separation"],
                "spacing": ss["spacing"],
            },
            "structures": [{"structure": sid, "weight": 3} for sid in members],
        }
        write_json_no_bom(DATA_ROOT / "worldgen" / "structure_set" / f"{ss['id']}.json", ss_json)
        structure_sets_catalog.append({
            "id": f"{MOD_ID}:{ss['id']}",
            "slug": ss["id"],
            "tier": "small",
            "theme": ss["theme"],
            "spacing": ss["spacing"],
            "separation": ss["separation"],
            "salt": ss["salt"],
            "structures": members,
        })

    # Verify 100% coverage of all 50 new V3 biomes
    missing_v3_biomes = sorted(v3_biomes_on_disk - covered_v3_biomes)
    if missing_v3_biomes:
        all_errors.append(f"Uncovered V3 biomes ({len(missing_v3_biomes)}): {missing_v3_biomes}")

    # 6. Write fragment tools/v3_fragments/lc2_str_small_20.json
    fragment = {
        "schema_version": 1,
        "worker": "lc2-str-small-20",
        "structure_biome_tags": structure_biome_tags,
        "structure_tags": {
            "v3_small_structures": all_structure_ids,
        },
        "structures_catalog": structures_catalog,
        "structure_sets_catalog": structure_sets_catalog,
    }
    write_json_no_bom(FRAGMENT_PATH, fragment)

    print("=== GENERATED 20 V3 SMALL STRUCTURES ===")
    for line in nbt_summary_lines:
        print(line)
    print(f"V3 biome coverage: {len(covered_v3_biomes)}/{len(v3_biomes_on_disk)} biomes covered")
    print(f"Structure sets written: {len(STRUCTURE_SETS)} (salts: {[ss['salt'] for ss in STRUCTURE_SETS]})")
    print(f"Fragment written: {FRAGMENT_PATH.relative_to(MOD_ROOT).as_posix()}")

    if all_errors:
        print(f"\nVALIDATION FAILED ({len(all_errors)} errors):", file=sys.stderr)
        for e in all_errors:
            print("  -", e, file=sys.stderr)
        return 1

    print("ALL BUILT-IN VALIDATIONS PASSED: 0 errors, 0 invalid palette blocks, 0 floating blocks!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
