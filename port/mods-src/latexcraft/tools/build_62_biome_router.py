#!/usr/bin/env python3
"""LatexCraft V3 62-Biome 6D Multi-Noise Router & Material Rule Builder.

Constructs a mathematically balanced, zero-hole, zero-overlap 6D multi-noise
climate partition across all 62 Latex Dimension biomes (12 existing + 50 V3):
  - 50 Surface Biomes at depth = 0.0, geographically coupled to v3 terrain splines:
      * Region A1 (6):  Deep Bioluminescent Oceans & Trenches      C in [-1.00, -0.56]
      * Region A2 (6):  Shallow Lagoons, Tidepools, Marshes        C in [-0.56, -0.32]
      * Region B1 (12): Towering Obsidian Spires & Molten Calderas C in [-0.32,  1.00], E in [-1.00, -0.26]
      * Region B2 (16): Lush Forests, Valleys, Canyons & Badlands  C in [-0.32,  1.00], E in [-0.26,  0.30]
      * Region B3 (10): Surreal Mirror Flats, Dunes & Meadows      C in [-0.32,  1.00], E in [ 0.30,  1.00]
  - 12 Subterranean Cavern Biomes routed strictly underground (zero surface bleed):
      * Region C1 (6):  Upper/Mid Vaulted Caverns                  depth in [0.25, 0.65]
      * Region C2 (6):  Abyssal Deep Core & Molten Magma Vaults    depth in [0.65, 1.10]

Also generates complete MC 26.4 surface rules for all 62 biomes in:
  - src/main/resources/data/latexcraft/worldgen/material_rule/latex_dimension.json
using ONLY verified #minecraft:blocks_motion_no_leaves solid LatexCraft terrain
blocks (ZERO vanilla grey stone, deepslate, dirt, grass, or orange lava).

Ingests optional surface_rules_hints / metadata from tools/v3_fragments/lc1_bio_*.json
and runs a deterministic 6D Monte Carlo verification suite proving:
  - 62/62 biomes reachable (0 dead biomes)
  - 100.0% zero-distance exact climate coverage (0 holes)
  - 62/62 midpoint ownership (0 shadowed biomes)
  - No single biome exceeds 10.0% of surface or full 3D world area
  - 0.00% subterranean cavern bleed onto surface (depth = 0.0)
  - 0.00% surface biome bleed into deep cavern layers (depth >= 0.35)
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MOD_ID = "latexcraft"

# Quantile-calibrated rectilinear partition boundaries for [-1.0, 1.0]^5.
# Tuned for simultaneous balance under realistic Perlin NormalNoise Gaussian
# (sigma = 0.42..0.45) and Uniform [-1, 1]^5 sampling.
C_DEEP = -0.56
C_OCEAN = -0.32
E_PEAK = -0.26
E_FLAT = 0.30

T3 = 0.19
T4 = 0.30
H3 = 0.19
H4 = 0.30
T5_INNER = 0.12
T5_OUTER = 0.38

DEPTH_SURFACE = 0.0
DEPTH_CAVE_UPPER = [0.25, 0.65]
DEPTH_CAVE_DEEP = [0.65, 1.1]

FORBIDDEN_VANILLA_BLOCKS = frozenset({
    "minecraft:stone",
    "minecraft:deepslate",
    "minecraft:dirt",
    "minecraft:grass_block",
    "minecraft:gravel",
    "minecraft:sand",
    "minecraft:cobblestone",
    "minecraft:netherrack",
    "minecraft:lava",
    "minecraft:water",
})


@dataclass(frozen=True)
class SurfacePalette:
    """Verified solid-block surface & subsurface rule palette for one biome."""

    top: str
    top_alt: str
    subsurface: str
    deep: str
    steep: str
    ceiling: str = "latexcraft:vulcanized_basalt"
    shore: str = "latexcraft:latex_basin_mud"
    peak_top: str | None = None
    peak_y: int = 148
    is_ocean_or_marsh: bool = False
    is_cavern: bool = False


@dataclass(frozen=True)
class BiomeSpec:
    slug: str
    region: str  # deep_ocean | coastal | peaks | valleys | flats | cave_upper | cave_deep
    continentalness: list[float]
    erosion: list[float]
    temperature: list[float]
    humidity: list[float]
    weirdness: list[float]
    depth: float | list[float]
    palette: SurfacePalette

    @property
    def full_id(self) -> str:
        return f"{MOD_ID}:{self.slug}"


def _b(name: str) -> str:
    return name if ":" in name else f"{MOD_ID}:{name}"


def build_canonical_62_specs() -> list[BiomeSpec]:
    """Returns all 62 canonical biomes in a zero-hole, zero-overlap 6D partition."""
    t3_bands = [[-1.0, -T3], [-T3, T3], [T3, 1.0]]
    h2_bands = [[-1.0, 0.0], [0.0, 1.0]]
    t4_bands = [[-1.0, -T4], [-T4, 0.0], [0.0, T4], [T4, 1.0]]
    h3_bands = [[-1.0, -H3], [-H3, H3], [H3, 1.0]]
    h4_bands = [[-1.0, -H4], [-H4, 0.0], [0.0, H4], [H4, 1.0]]
    t5_bands = [
        [-1.0, -T5_OUTER],
        [-T5_OUTER, -T5_INNER],
        [-T5_INNER, T5_INNER],
        [T5_INNER, T5_OUTER],
        [T5_OUTER, 1.0],
    ]

    full = [-1.0, 1.0]
    land_c = [C_OCEAN, 1.0]
    specs: list[BiomeSpec] = []

    # -------------------------------------------------------------------------
    # REGION A1: Deep Bioluminescent Oceans & Abyssal Trenches (6 biomes)
    # C in [-1.0, -0.56], E in [-1.0, 1.0], 3 T x 2 H
    # -------------------------------------------------------------------------
    deep_ocean_defs: list[tuple[str, int, int, SurfacePalette]] = [
        (
            "v3_aqua_midnight_jellyfish_sea", 0, 0,
            SurfacePalette(
                top=_b("latex_basin_mud"), top_alt=_b("velvet_mossy_obsidian"),
                subsurface=_b("citadel_slate_block"), deep=_b("vulcanized_basalt"),
                steep=_b("striated_rubber_strata"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_bioluminescent_trench", 0, 1,
            SurfacePalette(
                top=_b("glowing_mycelium_turf"), top_alt=_b("latex_basin_mud"),
                subsurface=_b("velvet_mossy_obsidian"), deep=_b("vulcanized_basalt"),
                steep=_b("goo_infused_basalt"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_neon_coral_goo_reef", 1, 0,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("glowing_mycelium_turf"),
                subsurface=_b("latex_basin_mud"), deep=_b("striated_rubber_strata"),
                steep=_b("pearlescent_latex_shale"), shore=_b("pearlescent_latex_shale"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_luminous_kelp_abyss", 1, 1,
            SurfacePalette(
                top=_b("velvet_mossy_obsidian"), top_alt=_b("mossy_rubber_slate"),
                subsurface=_b("latex_basin_mud"), deep=_b("vulcanized_basalt"),
                steep=_b("mossy_rubber_slate"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_abyssal_thermal_chimneys", 2, 0,
            SurfacePalette(
                top=_b("goo_infused_basalt"), top_alt=_b("vulcanized_basalt"),
                subsurface=_b("vulcanized_basalt"), deep=_b("iridescent_obsidian_pillar_rock"),
                steep=_b("cracked_rose_quartz_basalt"), shore=_b("vulcanized_basalt"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_sunken_resin_atoll", 2, 1,
            SurfacePalette(
                top=_b("crimson_resin_stone"), top_alt=_b("latex_basin_mud"),
                subsurface=_b("resin_veined_slate"), deep=_b("vulcanized_basalt"),
                steep=_b("crimson_resin_stone"), shore=_b("pearlescent_latex_shale"),
                is_ocean_or_marsh=True,
            ),
        ),
    ]
    for slug, ti, hi, pal in deep_ocean_defs:
        specs.append(BiomeSpec(
            slug=slug, region="deep_ocean",
            continentalness=[-1.0, C_DEEP], erosion=full,
            temperature=t3_bands[ti], humidity=h2_bands[hi],
            weirdness=full, depth=DEPTH_SURFACE, palette=pal,
        ))

    # -------------------------------------------------------------------------
    # REGION A2: Shallow Lagoons, Tidepools, Estuaries & Marshes (6 biomes)
    # C in [-0.56, -0.32], E in [-1.0, 1.0], 3 T x 2 H
    # -------------------------------------------------------------------------
    coastal_defs: list[tuple[str, int, int, SurfacePalette]] = [
        (
            "v3_aqua_crystal_shore_sea", 0, 0,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("rose_quartz_veined_slate"),
                subsurface=_b("pearlescent_latex_shale"), deep=_b("striated_rubber_strata"),
                steep=_b("rose_quartz_veined_slate"), shore=_b("pearlescent_latex_shale"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_phosphor_tidepools", 0, 1,
            SurfacePalette(
                top=_b("glowing_mycelium_turf"), top_alt=_b("pearlescent_latex_shale"),
                subsurface=_b("latex_basin_mud"), deep=_b("mossy_rubber_slate"),
                steep=_b("pearlescent_latex_shale"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "latex_basin", 1, 0,
            SurfacePalette(
                top=_b("dim_rubber_grass"), top_alt=_b("glossy_obsidian_turf"),
                subsurface=_b("latex_basin_mud"), deep=_b("rubber_waste_rock"),
                steep=_b("vulcanized_basalt"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "pearlescent_latex_marsh", 1, 1,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("dim_rubber_grass"),
                subsurface=_b("latex_basin_mud"), deep=_b("pearlescent_latex_shale"),
                steep=_b("pearlescent_latex_shale"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_opalescent_latex_lagoon", 2, 0,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("glossy_obsidian_turf"),
                subsurface=_b("pearlescent_latex_shale"), deep=_b("metallic_rubber_shale"),
                steep=_b("pearlescent_latex_shale"), shore=_b("pearlescent_latex_shale"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_aqua_glowing_estuary", 2, 1,
            SurfacePalette(
                top=_b("mossy_vulcanized_cobble"), top_alt=_b("glowing_mycelium_turf"),
                subsurface=_b("latex_basin_mud"), deep=_b("striated_rubber_strata"),
                steep=_b("mossy_rubber_slate"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
    ]
    for slug, ti, hi, pal in coastal_defs:
        specs.append(BiomeSpec(
            slug=slug, region="coastal",
            continentalness=[C_DEEP, C_OCEAN], erosion=full,
            temperature=t3_bands[ti], humidity=h2_bands[hi],
            weirdness=full, depth=DEPTH_SURFACE, palette=pal,
        ))

    # -------------------------------------------------------------------------
    # REGION B1: Towering Obsidian Spire Peaks, Volcanic Calderas & Highlands (12 biomes)
    # C in [-0.32, 1.0], E in [-1.0, -0.26], 4 T x 3 H
    # -------------------------------------------------------------------------
    peaks_defs: list[tuple[str, int, int, SurfacePalette]] = [
        # T0: [-1.0, -0.30] (Cold crystalline / alabaster / overgrown peaks)
        (
            "v3_crys_prismatic_quartz_spirelands", 0, 0,
            SurfacePalette(
                top=_b("rose_quartz_veined_slate"), top_alt=_b("cracked_amethyst_basalt"),
                subsurface=_b("amethyst_geode_bricks"), deep=_b("iridescent_obsidian_pillar_rock"),
                steep=_b("iridescent_obsidian_pillar_rock"), peak_top=_b("amethyst_latex_geode_core"), peak_y=156,
            ),
        ),
        (
            "v3_crys_alabaster_rubber_terraces", 0, 1,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("metallic_rubber_shale"),
                subsurface=_b("pearlescent_latex_shale"), deep=_b("citadel_slate_block"),
                steep=_b("pearlescent_latex_shale"), peak_top=_b("pearlescent_latex_shale"), peak_y=152,
            ),
        ),
        (
            "v3_lush_overgrown_vine_gorge", 0, 2,
            SurfacePalette(
                top=_b("velvet_mossy_obsidian"), top_alt=_b("dim_rubber_grass"),
                subsurface=_b("mossy_rubber_slate"), deep=_b("vulcanized_basalt"),
                steep=_b("mossy_vulcanized_cobble"), peak_top=_b("velvet_mossy_obsidian"), peak_y=156,
            ),
        ),
        # T1: [-0.30, 0.0] (Obsidian spire highlands, sovereign crown plateau, velvet moss highlands)
        (
            "obsidian_spire_highlands", 1, 0,
            SurfacePalette(
                top=_b("vulcanized_cobble"), top_alt=_b("resin_veined_slate"),
                subsurface=_b("vulcanized_basalt"), deep=_b("striated_rubber_strata"),
                steep=_b("vulcanized_basalt"), peak_top=_b("metallic_rubber_shale"), peak_y=132,
            ),
        ),
        (
            "v3_crys_sovereign_crown_plateau", 1, 1,
            SurfacePalette(
                top=_b("iridescent_obsidian_pillar_rock"), top_alt=_b("citadel_slate_block"),
                subsurface=_b("vulcanized_basalt"), deep=_b("striated_rubber_strata"),
                steep=_b("iridescent_obsidian_pillar_rock"), peak_top=_b("cracked_amethyst_basalt"), peak_y=148,
            ),
        ),
        (
            "v3_lush_velvet_moss_highlands", 1, 2,
            SurfacePalette(
                top=_b("velvet_mossy_obsidian"), top_alt=_b("glossy_obsidian_turf"),
                subsurface=_b("mossy_vulcanized_cobble"), deep=_b("vulcanized_basalt"),
                steep=_b("mossy_rubber_slate"), peak_top=_b("velvet_mossy_obsidian"), peak_y=156,
            ),
        ),
        # T2: [0.0, 0.30] (Warm volcanic spires, cinder crags, shattered gloss monoliths)
        (
            "v3_volc_obsidian_spire_wastes", 2, 0,
            SurfacePalette(
                top=_b("vulcanized_basalt"), top_alt=_b("iridescent_obsidian_pillar_rock"),
                subsurface=_b("vulcanized_basalt"), deep=_b("striated_rubber_strata"),
                steep=_b("iridescent_obsidian_pillar_rock"), peak_top=_b("iridescent_obsidian_pillar_rock"), peak_y=138,
            ),
        ),
        (
            "v3_volc_cinder_rubber_crags", 2, 1,
            SurfacePalette(
                top=_b("vulcanized_cobble"), top_alt=_b("vulcanized_basalt"),
                subsurface=_b("rubber_waste_rock"), deep=_b("vulcanized_basalt"),
                steep=_b("striated_rubber_strata"), peak_top=_b("goo_infused_basalt"), peak_y=144,
            ),
        ),
        (
            "v3_volc_shattered_gloss_monoliths", 2, 2,
            SurfacePalette(
                top=_b("iridescent_obsidian_pillar_rock"), top_alt=_b("metallic_rubber_shale"),
                subsurface=_b("citadel_slate_block"), deep=_b("vulcanized_basalt"),
                steep=_b("iridescent_obsidian_pillar_rock"), peak_top=_b("cracked_rose_quartz_basalt"), peak_y=142,
            ),
        ),
        # T3: [0.30, 1.0] (Hottest volcanic calderas, black lava cascade chasms, magma vein pillars)
        (
            "v3_volc_molten_latex_caldera", 3, 0,
            SurfacePalette(
                top=_b("vulcanized_basalt"), top_alt=_b("goo_infused_basalt"),
                subsurface=_b("vulcanized_basalt"), deep=_b("cracked_rose_quartz_basalt"),
                steep=_b("vulcanized_basalt"), ceiling=_b("crimson_resin_stone"),
                peak_top=_b("cracked_rose_quartz_basalt"), peak_y=136,
            ),
        ),
        (
            "v3_volc_black_lava_cascade_chasm", 3, 1,
            SurfacePalette(
                top=_b("goo_infused_basalt"), top_alt=_b("crimson_resin_stone"),
                subsurface=_b("vulcanized_basalt"), deep=_b("striated_rubber_strata"),
                steep=_b("goo_infused_basalt"), ceiling=_b("crimson_resin_stone"),
                peak_top=_b("iridescent_obsidian_pillar_rock"), peak_y=140,
            ),
        ),
        (
            "v3_volc_magma_vein_pillars", 3, 2,
            SurfacePalette(
                top=_b("cracked_rose_quartz_basalt"), top_alt=_b("vulcanized_basalt"),
                subsurface=_b("resin_veined_slate"), deep=_b("vulcanized_basalt"),
                steep=_b("cracked_rose_quartz_basalt"), ceiling=_b("goo_infused_basalt"),
                peak_top=_b("goo_infused_basalt"), peak_y=140,
            ),
        ),
    ]
    for slug, ti, hi, pal in peaks_defs:
        specs.append(BiomeSpec(
            slug=slug, region="peaks",
            continentalness=land_c, erosion=[-1.0, E_PEAK],
            temperature=t4_bands[ti], humidity=h3_bands[hi],
            weirdness=full, depth=DEPTH_SURFACE, palette=pal,
        ))

    # -------------------------------------------------------------------------
    # REGION B2: Rolling Lush Forests, Jungles, Canyons & Volcanic Badlands (16 biomes)
    # C in [-0.32, 1.0], E in [-0.26, 0.30], 4 T x 4 H
    # -------------------------------------------------------------------------
    valleys_defs: list[tuple[str, int, int, SurfacePalette]] = [
        # T0: [-1.0, -0.30]
        (
            "v3_crys_cinnabar_crystal_steppe", 0, 0,
            SurfacePalette(
                top=_b("crimson_resin_stone"), top_alt=_b("rose_quartz_veined_slate"),
                subsurface=_b("crimson_resin_stone"), deep=_b("striated_rubber_strata"),
                steep=_b("crimson_resin_stone"),
            ),
        ),
        (
            "velvet_rubber_forest", 0, 1,
            SurfacePalette(
                top=_b("glossy_obsidian_turf"), top_alt=_b("dim_rubber_grass"),
                subsurface=_b("rubber_waste_rock"), deep=_b("vulcanized_cobble"),
                steep=_b("vulcanized_basalt"),
            ),
        ),
        (
            "bioluminescent_abyss_canyon", 0, 2,
            SurfacePalette(
                top=_b("glossy_obsidian_turf"), top_alt=_b("mossy_vulcanized_cobble"),
                subsurface=_b("striated_rubber_strata"), deep=_b("vulcanized_basalt"),
                steep=_b("goo_infused_basalt"), ceiling=_b("goo_infused_basalt"),
            ),
        ),
        (
            "v3_lush_weeping_white_canopy", 0, 3,
            SurfacePalette(
                top=_b("dim_rubber_grass"), top_alt=_b("pearlescent_latex_shale"),
                subsurface=_b("mossy_rubber_slate"), deep=_b("pearlescent_latex_shale"),
                steep=_b("pearlescent_latex_shale"),
            ),
        ),
        # T1: [-0.30, 0.0]
        (
            "rubber_wastes", 1, 0,
            SurfacePalette(
                top=_b("rubber_waste_rock"), top_alt=_b("vulcanized_basalt"),
                subsurface=_b("vulcanized_basalt"), deep=_b("vulcanized_cobble"),
                steep=_b("vulcanized_basalt"),
            ),
        ),
        (
            "v3_crys_fanatic_cathedral_wastes", 1, 1,
            SurfacePalette(
                top=_b("citadel_slate_block"), top_alt=_b("iridescent_obsidian_pillar_rock"),
                subsurface=_b("vulcanized_basalt"), deep=_b("citadel_slate_block"),
                steep=_b("iridescent_obsidian_pillar_rock"),
            ),
        ),
        (
            "v3_lush_silkbark_oldgrowth", 1, 2,
            SurfacePalette(
                top=_b("glossy_obsidian_turf"), top_alt=_b("velvet_mossy_obsidian"),
                subsurface=_b("mossy_rubber_slate"), deep=_b("rubber_waste_rock"),
                steep=_b("mossy_vulcanized_cobble"),
            ),
        ),
        (
            "v3_lush_primeval_rubber_rainforest", 1, 3,
            SurfacePalette(
                top=_b("dim_rubber_grass"), top_alt=_b("velvet_mossy_obsidian"),
                subsurface=_b("mossy_vulcanized_cobble"), deep=_b("rubber_waste_rock"),
                steep=_b("mossy_rubber_slate"),
            ),
        ),
        # T2: [0.0, 0.30]
        (
            "v3_volc_charred_polymer_canyon", 2, 0,
            SurfacePalette(
                top=_b("vulcanized_basalt"), top_alt=_b("striated_rubber_strata"),
                subsurface=_b("vulcanized_basalt"), deep=_b("rubber_waste_rock"),
                steep=_b("striated_rubber_strata"),
            ),
        ),
        (
            "containment_citadel_grounds", 2, 1,
            SurfacePalette(
                top=_b("citadel_slate_block"), top_alt=_b("metallic_rubber_shale"),
                subsurface=_b("vulcanized_cobble"), deep=_b("metallic_rubber_shale"),
                steep=_b("metallic_rubber_shale"),
            ),
        ),
        (
            "metallic_canopy_glades", 2, 2,
            SurfacePalette(
                top=_b("dim_rubber_grass"), top_alt=_b("glossy_obsidian_turf"),
                subsurface=_b("metallic_rubber_shale"), deep=_b("vulcanized_cobble"),
                steep=_b("metallic_rubber_shale"),
            ),
        ),
        (
            "v3_lush_emerald_gloss_jungle", 2, 3,
            SurfacePalette(
                top=_b("dim_rubber_grass"), top_alt=_b("glowing_mycelium_turf"),
                subsurface=_b("velvet_mossy_obsidian"), deep=_b("mossy_rubber_slate"),
                steep=_b("mossy_vulcanized_cobble"),
            ),
        ),
        # T3: [0.30, 1.0]
        (
            "v3_volc_sulfur_vent_basin", 3, 0,
            SurfacePalette(
                top=_b("vulcanized_basalt"), top_alt=_b("resin_veined_slate"),
                subsurface=_b("vulcanized_cobble"), deep=_b("striated_rubber_strata"),
                steep=_b("goo_infused_basalt"),
            ),
        ),
        (
            "v3_volc_emissive_needle_badlands", 3, 1,
            SurfacePalette(
                top=_b("striated_rubber_strata"), top_alt=_b("cracked_rose_quartz_basalt"),
                subsurface=_b("vulcanized_basalt"), deep=_b("crimson_resin_stone"),
                steep=_b("cracked_rose_quartz_basalt"),
            ),
        ),
        (
            "crimson_resin_grottos", 3, 2,
            SurfacePalette(
                top=_b("crimson_resin_stone"), top_alt=_b("glossy_obsidian_turf"),
                subsurface=_b("crimson_resin_stone"), deep=_b("vulcanized_basalt"),
                steep=_b("crimson_resin_stone"), ceiling=_b("crimson_resin_stone"),
            ),
        ),
        (
            "v3_lush_giant_canopy_sanctuary", 3, 3,
            SurfacePalette(
                top=_b("glossy_obsidian_turf"), top_alt=_b("glowing_mycelium_turf"),
                subsurface=_b("velvet_mossy_obsidian"), deep=_b("vulcanized_cobble"),
                steep=_b("mossy_rubber_slate"),
            ),
        ),
    ]
    for slug, ti, hi, pal in valleys_defs:
        specs.append(BiomeSpec(
            slug=slug, region="valleys",
            continentalness=land_c, erosion=[E_PEAK, E_FLAT],
            temperature=t4_bands[ti], humidity=h4_bands[hi],
            weirdness=full, depth=DEPTH_SURFACE, palette=pal,
        ))

    # -------------------------------------------------------------------------
    # REGION B3: Surreal Flat Mirror Plains, Salt Flats, Dunes, Meadows & Fens (10 biomes)
    # C in [-0.32, 1.0], E in [0.30, 1.0], 5 T x 2 H
    # -------------------------------------------------------------------------
    flats_defs: list[tuple[str, int, int, SurfacePalette]] = [
        (
            "v3_crys_mirror_gloss_salt_flats", 0, 0,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("metallic_rubber_shale"),
                subsurface=_b("pearlescent_latex_shale"), deep=_b("citadel_slate_block"),
                steep=_b("pearlescent_latex_shale"), shore=_b("pearlescent_latex_shale"),
            ),
        ),
        (
            "v3_lush_dewdrop_latex_meadow", 0, 1,
            SurfacePalette(
                top=_b("dim_rubber_grass"), top_alt=_b("glossy_obsidian_turf"),
                subsurface=_b("mossy_rubber_slate"), deep=_b("rubber_waste_rock"),
                steep=_b("mossy_vulcanized_cobble"),
            ),
        ),
        (
            "v3_crys_chrome_monolith_plains", 1, 0,
            SurfacePalette(
                top=_b("metallic_rubber_shale"), top_alt=_b("citadel_slate_block"),
                subsurface=_b("metallic_rubber_shale"), deep=_b("vulcanized_basalt"),
                steep=_b("metallic_rubber_shale"),
            ),
        ),
        (
            "v3_lush_amber_sap_fen", 1, 1,
            SurfacePalette(
                top=_b("mossy_vulcanized_cobble"), top_alt=_b("cured_resin_amber_block"),
                subsurface=_b("latex_basin_mud"), deep=_b("resin_veined_slate"),
                steep=_b("resin_veined_slate"), shore=_b("latex_basin_mud"),
            ),
        ),
        (
            "v3_crys_shattered_containment_grounds", 2, 0,
            SurfacePalette(
                top=_b("citadel_slate_block"), top_alt=_b("vulcanized_cobble"),
                subsurface=_b("metallic_rubber_shale"), deep=_b("vulcanized_basalt"),
                steep=_b("citadel_slate_block"),
            ),
        ),
        (
            "v3_lush_elastomer_mangroves", 2, 1,
            SurfacePalette(
                top=_b("latex_basin_mud"), top_alt=_b("dim_rubber_grass"),
                subsurface=_b("latex_basin_mud"), deep=_b("mossy_rubber_slate"),
                steep=_b("mossy_vulcanized_cobble"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_crys_violet_resonant_dunes", 3, 0,
            SurfacePalette(
                top=_b("rose_quartz_veined_slate"), top_alt=_b("cracked_amethyst_basalt"),
                subsurface=_b("resin_veined_slate"), deep=_b("striated_rubber_strata"),
                steep=_b("cracked_amethyst_basalt"),
            ),
        ),
        (
            "v3_crys_electro_polymer_marsh", 3, 1,
            SurfacePalette(
                top=_b("glowing_mycelium_turf"), top_alt=_b("metallic_rubber_shale"),
                subsurface=_b("latex_basin_mud"), deep=_b("citadel_slate_block"),
                steep=_b("metallic_rubber_shale"), shore=_b("latex_basin_mud"),
                is_ocean_or_marsh=True,
            ),
        ),
        (
            "v3_volc_vulcanized_ash_flats", 4, 0,
            SurfacePalette(
                top=_b("vulcanized_basalt"), top_alt=_b("rubber_waste_rock"),
                subsurface=_b("vulcanized_cobble"), deep=_b("striated_rubber_strata"),
                steep=_b("vulcanized_basalt"),
            ),
        ),
        (
            "amethyst_crystal_savanna", 4, 1,
            SurfacePalette(
                top=_b("crimson_resin_stone"), top_alt=_b("dim_rubber_grass"),
                subsurface=_b("crimson_resin_stone"), deep=_b("striated_rubber_strata"),
                steep=_b("resin_veined_slate"),
            ),
        ),
    ]
    for slug, ti, hi, pal in flats_defs:
        specs.append(BiomeSpec(
            slug=slug, region="flats",
            continentalness=land_c, erosion=[E_FLAT, 1.0],
            temperature=t5_bands[ti], humidity=h2_bands[hi],
            weirdness=full, depth=DEPTH_SURFACE, palette=pal,
        ))

    # -------------------------------------------------------------------------
    # REGION C1: Upper/Mid Vaulted Subterranean Caverns (6 biomes)
    # depth in [0.25, 0.65], 3 T x 2 H
    # -------------------------------------------------------------------------
    cave_upper_defs: list[tuple[str, int, int, SurfacePalette]] = [
        (
            "v3_cave_liquid_white_aquifers", 0, 0,
            SurfacePalette(
                top=_b("pearlescent_latex_shale"), top_alt=_b("latex_basin_mud"),
                subsurface=_b("pearlescent_latex_shale"), deep=_b("citadel_slate_block"),
                steep=_b("pearlescent_latex_shale"), ceiling=_b("pearlescent_latex_shale"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_flooded_biolum_grotto", 0, 1,
            SurfacePalette(
                top=_b("glowing_mycelium_turf"), top_alt=_b("velvet_mossy_obsidian"),
                subsurface=_b("mossy_rubber_slate"), deep=_b("vulcanized_basalt"),
                steep=_b("mossy_rubber_slate"), ceiling=_b("velvet_mossy_obsidian"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_vulcanized_dripstone_chasm", 1, 0,
            SurfacePalette(
                top=_b("striated_rubber_strata"), top_alt=_b("vulcanized_cobble"),
                subsurface=_b("resin_veined_slate"), deep=_b("vulcanized_basalt"),
                steep=_b("striated_rubber_strata"), ceiling=_b("vulcanized_cobble"),
                is_cavern=True,
            ),
        ),
        (
            "bioluminescent_geode_caverns", 1, 1,
            SurfacePalette(
                top=_b("velvet_mossy_obsidian"), top_alt=_b("pearlescent_latex_shale"),
                subsurface=_b("pearlescent_latex_shale"), deep=_b("velvet_mossy_obsidian"),
                steep=_b("velvet_mossy_obsidian"), ceiling=_b("amethyst_geode_bricks"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_hanging_tendril_caverns", 2, 0,
            SurfacePalette(
                top=_b("glossy_obsidian_turf"), top_alt=_b("mossy_vulcanized_cobble"),
                subsurface=_b("rubber_waste_rock"), deep=_b("vulcanized_basalt"),
                steep=_b("velvet_mossy_obsidian"), ceiling=_b("velvet_mossy_obsidian"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_spore_lantern_hollows", 2, 1,
            SurfacePalette(
                top=_b("glowing_mycelium_turf"), top_alt=_b("mossy_rubber_slate"),
                subsurface=_b("velvet_mossy_obsidian"), deep=_b("vulcanized_basalt"),
                steep=_b("mossy_vulcanized_cobble"), ceiling=_b("mossy_rubber_slate"),
                is_cavern=True,
            ),
        ),
    ]
    for slug, ti, hi, pal in cave_upper_defs:
        specs.append(BiomeSpec(
            slug=slug, region="cave_upper",
            continentalness=full, erosion=full,
            temperature=t3_bands[ti], humidity=h2_bands[hi],
            weirdness=full, depth=list(DEPTH_CAVE_UPPER), palette=pal,
        ))

    # -------------------------------------------------------------------------
    # REGION C2: Abyssal Deep Core & Molten Magma Vault Caverns (6 biomes)
    # depth in [0.65, 1.1], 3 T x 2 H
    # -------------------------------------------------------------------------
    cave_deep_defs: list[tuple[str, int, int, SurfacePalette]] = [
        (
            "v3_cave_sunken_fanatic_catacombs", 0, 0,
            SurfacePalette(
                top=_b("citadel_slate_block"), top_alt=_b("cracked_amethyst_basalt"),
                subsurface=_b("metallic_rubber_shale"), deep=_b("vulcanized_basalt"),
                steep=_b("citadel_slate_block"), ceiling=_b("metallic_rubber_shale"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_abyssal_geode_labyrinth", 0, 1,
            SurfacePalette(
                top=_b("rose_quartz_veined_slate"), top_alt=_b("cracked_amethyst_basalt"),
                subsurface=_b("amethyst_geode_bricks"), deep=_b("iridescent_obsidian_pillar_rock"),
                steep=_b("cracked_amethyst_basalt"), ceiling=_b("amethyst_geode_bricks"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_deep_elastomer_core", 1, 0,
            SurfacePalette(
                top=_b("iridescent_obsidian_pillar_rock"), top_alt=_b("goo_infused_basalt"),
                subsurface=_b("cracked_amethyst_basalt"), deep=_b("vulcanized_basalt"),
                steep=_b("iridescent_obsidian_pillar_rock"), ceiling=_b("iridescent_obsidian_pillar_rock"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_obsidian_root_tunnels", 1, 1,
            SurfacePalette(
                top=_b("glossy_obsidian_turf"), top_alt=_b("iridescent_obsidian_pillar_rock"),
                subsurface=_b("striated_rubber_strata"), deep=_b("vulcanized_basalt"),
                steep=_b("iridescent_obsidian_pillar_rock"), ceiling=_b("striated_rubber_strata"),
                is_cavern=True,
            ),
        ),
        (
            "v3_cave_molten_latex_magma_vault", 2, 0,
            SurfacePalette(
                top=_b("goo_infused_basalt"), top_alt=_b("cracked_rose_quartz_basalt"),
                subsurface=_b("vulcanized_basalt"), deep=_b("iridescent_obsidian_pillar_rock"),
                steep=_b("cracked_rose_quartz_basalt"), ceiling=_b("crimson_resin_stone"),
                is_cavern=True,
            ),
        ),
        (
            "obsidian_magma_abyss", 2, 1,
            SurfacePalette(
                top=_b("goo_infused_basalt"), top_alt=_b("rose_quartz_veined_slate"),
                subsurface=_b("resin_veined_slate"), deep=_b("vulcanized_basalt"),
                steep=_b("vulcanized_basalt"), ceiling=_b("crimson_resin_stone"),
                is_cavern=True,
            ),
        ),
    ]
    for slug, ti, hi, pal in cave_deep_defs:
        specs.append(BiomeSpec(
            slug=slug, region="cave_deep",
            continentalness=full, erosion=full,
            temperature=t3_bands[ti], humidity=h2_bands[hi],
            weirdness=full, depth=list(DEPTH_CAVE_DEEP), palette=pal,
        ))

    assert len(specs) == 62, f"Expected 62 canonical biomes, got {len(specs)}"
    assert len({s.slug for s in specs}) == 62, "Duplicate canonical biome slug!"
    return specs


def load_motion_blocking_blocks(mod_root: Path) -> set[str]:
    """Loads all solid block IDs registered in #minecraft:blocks_motion_no_leaves."""
    allowed: set[str] = set()
    tag_path = mod_root / "src/main/resources/data/minecraft/tags/block/blocks_motion_no_leaves.json"
    if tag_path.is_file():
        data = json.loads(tag_path.read_text(encoding="utf-8"))
        for v in data.get("values", []):
            if isinstance(v, str) and not v.startswith("#"):
                allowed.add(v)
    return allowed


def ingest_fragment_hints(
    mod_root: Path,
    specs: list[BiomeSpec],
    allowed_solid_blocks: set[str],
) -> tuple[list[BiomeSpec], dict[str, Any]]:
    """Reads tools/v3_fragments/lc1_bio_*.json and safely applies verified surface_rules_hints."""
    frag_dir = mod_root / "tools/v3_fragments"
    hints_by_slug: dict[str, dict[str, str]] = {}
    fragments_read: list[str] = []
    fragment_biomes_found: set[str] = set()
    skipped_unverified_blocks: list[str] = []

    if frag_dir.is_dir():
        for frag_path in sorted(frag_dir.glob("lc1_bio_*.json")):
            raw = frag_path.read_bytes()
            if raw.startswith(b"\xef\xbb\xbf"):
                raw = raw[3:]
            doc = json.loads(raw.decode("utf-8"))
            fragments_read.append(frag_path.name)

            # Top-level surface_rules_hints map (optional)
            top_hints = doc.get("surface_rules_hints")
            if isinstance(top_hints, dict):
                for b_id, hint_obj in top_hints.items():
                    if isinstance(hint_obj, dict):
                        slug = b_id.split(":", 1)[-1]
                        hints_by_slug[slug] = {str(k): str(v) for k, v in hint_obj.items() if isinstance(v, str)}

            # Per-biome entries
            for entry in doc.get("biome_entries", []):
                if not isinstance(entry, dict):
                    continue
                b_id = str(entry.get("biome", "")).strip()
                if not b_id:
                    continue
                slug = b_id.split(":", 1)[-1]
                fragment_biomes_found.add(slug)
                nested = entry.get("surface_rules_hints") or entry.get("surface_rules")
                if isinstance(nested, dict):
                    hints_by_slug[slug] = {str(k): str(v) for k, v in nested.items() if isinstance(v, str)}

    def pick(hint_map: dict[str, str], key: str, fallback: str) -> str:
        candidate = hint_map.get(key)
        if not candidate:
            return fallback
        if candidate in FORBIDDEN_VANILLA_BLOCKS:
            skipped_unverified_blocks.append(f"{key}={candidate} (forbidden vanilla)")
            return fallback
        if candidate in allowed_solid_blocks:
            return candidate
        skipped_unverified_blocks.append(f"{key}={candidate} (not in blocks_motion_no_leaves)")
        return fallback

    updated: list[BiomeSpec] = []
    applied_hints = 0
    for sp in specs:
        hm = hints_by_slug.get(sp.slug)
        if not hm:
            updated.append(sp)
            continue
        p = sp.palette
        new_pal = SurfacePalette(
            top=pick(hm, "top", p.top),
            top_alt=pick(hm, "top_alt", p.top_alt),
            subsurface=pick(hm, "subsurface", p.subsurface),
            deep=pick(hm, "deep", p.deep),
            steep=pick(hm, "steep", p.steep),
            ceiling=pick(hm, "ceiling", p.ceiling),
            shore=pick(hm, "shore", p.shore),
            peak_top=p.peak_top,
            peak_y=p.peak_y,
            is_ocean_or_marsh=p.is_ocean_or_marsh,
            is_cavern=p.is_cavern,
        )
        if new_pal != p:
            applied_hints += 1
        updated.append(BiomeSpec(
            slug=sp.slug,
            region=sp.region,
            continentalness=sp.continentalness,
            erosion=sp.erosion,
            temperature=sp.temperature,
            humidity=sp.humidity,
            weirdness=sp.weirdness,
            depth=sp.depth,
            palette=new_pal,
        ))

    meta = {
        "fragments_read": fragments_read,
        "fragment_biomes_count": len(fragment_biomes_found),
        "surface_hint_overrides_applied": applied_hints,
        "skipped_unverified_hint_blocks": skipped_unverified_blocks,
    }
    return updated, meta


def build_dimension_json(specs: list[BiomeSpec]) -> dict[str, Any]:
    """Builds MC 26.4 data/latexcraft/dimension/latex_dimension.json."""
    biomes_list: list[dict[str, Any]] = []
    for sp in specs:
        biomes_list.append({
            "biome": sp.full_id,
            "parameters": {
                "continentalness": sp.continentalness,
                "depth": sp.depth,
                "erosion": sp.erosion,
                "humidity": sp.humidity,
                "offset": 0.0,
                "temperature": sp.temperature,
                "weirdness": sp.weirdness,
            },
        })
    return {
        "type": f"{MOD_ID}:latex_dimension",
        "generator": {
            "type": "minecraft:noise",
            "biome_source": {
                "type": "minecraft:multi_noise",
                "biomes": biomes_list,
            },
            "settings": f"{MOD_ID}:latex_dimension",
        },
    }


def _block_rule(block_id: str) -> dict[str, Any]:
    return {"type": "minecraft:block", "result_state": block_id}


def _y_above(y: int) -> dict[str, Any]:
    return {
        "type": "minecraft:y_above",
        "add_stone_depth": False,
        "anchor": {"absolute": y},
        "surface_depth_multiplier": 0,
    }


def _y_below_or_eq(y: int) -> dict[str, Any]:
    return {"type": "minecraft:not", "invert": _y_above(y)}


def _cond(if_true: Any, then_run: Any) -> dict[str, Any]:
    return {"type": "minecraft:condition", "if_true": if_true, "then_run": then_run}


def _seq(rules: list[Any]) -> dict[str, Any]:
    return {"type": "minecraft:sequence", "sequence": rules}


def _noise_cond(noise: str, lo: float, hi: float, is_3d: bool = False) -> dict[str, Any]:
    c: dict[str, Any] = {
        "type": "minecraft:noise_threshold",
        "max_threshold": hi,
        "min_threshold": lo,
        "noise": noise,
    }
    if is_3d:
        c["is_3d"] = True
    return c


def _build_cavern_biome_rule(sp: BiomeSpec) -> dict[str, Any]:
    p = sp.palette
    ceiling_seq = _seq([
        _cond(_noise_cond("minecraft:calcite", -0.15, 0.15, is_3d=True), _block_rule(p.ceiling)),
        _block_rule(p.steep),
    ])
    floor_seq = _seq([
        _cond(_noise_cond("minecraft:surface", 0.20, 1.0), _block_rule(p.top)),
        _cond(_noise_cond("minecraft:surface_secondary", -0.22, 0.20), _block_rule(p.top_alt)),
        _block_rule(p.subsurface),
    ])
    return _cond(
        {"type": "minecraft:biome", "biome_is": sp.full_id},
        _seq([
            _cond("minecraft:on_ceiling", ceiling_seq),
            _cond("minecraft:on_floor", floor_seq),
            _cond("minecraft:under_floor", _block_rule(p.subsurface)),
            _block_rule(p.deep),
        ]),
    )


def _build_surface_biome_rule(sp: BiomeSpec) -> dict[str, Any]:
    p = sp.palette
    branch_steps: list[Any] = []

    if p.ceiling != _b("vulcanized_basalt"):
        branch_steps.append(_cond("minecraft:on_ceiling", _block_rule(p.ceiling)))

    branch_steps.append(
        _cond(
            {"type": "minecraft:steep"},
            _seq([
                _cond(_noise_cond("minecraft:surface_secondary", 0.16, 1.0), _block_rule(p.deep)),
                _block_rule(p.steep),
            ]),
        )
    )

    on_floor_inner: list[Any] = []
    if p.is_ocean_or_marsh:
        # Coastal/ocean/marsh: emergent above Y=67 blends top/top_alt; submerged seabed uses shore/top blend
        on_floor_inner.append(
            _cond(
                _y_above(67),
                _seq([
                    _cond(_noise_cond("minecraft:surface_swamp", 0.14, 1.0), _block_rule(p.top_alt)),
                    _block_rule(p.top),
                ]),
            )
        )
        on_floor_inner.append(
            _cond(
                _noise_cond("minecraft:surface", 0.22, 1.0),
                _block_rule(p.top),
            )
        )
        on_floor_inner.append(_block_rule(p.shore))
    else:
        # Shoreline / riverbeds below Y=66 use shore mud/silt
        on_floor_inner.append(_cond(_y_below_or_eq(66), _block_rule(p.shore)))

        # High-altitude volcanic/obsidian spire peak crown
        if p.peak_top is not None:
            on_floor_inner.append(
                _cond(
                    _y_above(p.peak_y),
                    _seq([
                        _cond(_noise_cond("minecraft:surface", 0.08, 1.0), _block_rule(p.peak_top)),
                        _block_rule(p.steep),
                    ]),
                )
            )

        # Dry surface soil blend (strictly above water)
        on_floor_inner.append(
            _cond(
                "minecraft:not_underwater",
                _seq([
                    _cond(_noise_cond("minecraft:surface", 0.22, 1.0), _block_rule(p.top_alt)),
                    _block_rule(p.top),
                ]),
            )
        )
        on_floor_inner.append(_block_rule(p.shore))

    # Deep-cave cutoff guard (y_above 24) ensures surface grass/mud NEVER coats underground caves
    branch_steps.append(
        _cond(
            "minecraft:on_floor",
            _cond(_y_above(24), _seq(on_floor_inner)),
        )
    )
    branch_steps.append(
        _cond(
            "minecraft:under_floor",
            _cond(_y_above(24), _block_rule(p.subsurface)),
        )
    )
    branch_steps.append(
        _cond(
            "minecraft:deep_under_floor",
            _cond(_y_above(20), _block_rule(p.deep)),
        )
    )

    return _cond({"type": "minecraft:biome", "biome_is": sp.full_id}, _seq(branch_steps))


def build_material_rule_json(specs: list[BiomeSpec]) -> dict[str, Any]:
    """Builds complete 62-biome MC 26.4 material_rule/latex_dimension.json (zero vanilla stone)."""
    seq: list[Any] = [
        # 1. Bedrock floor at Y = -64..-60 (above_bottom 0..5)
        "minecraft:bedrock_floor",
        # 2. Obsidian-Rubber Deep Bedrock Crust (Y = -60..-52)
        _cond(
            {
                "type": "minecraft:vertical_gradient",
                "false_at_and_above": {"absolute": -51},
                "random_name": f"{MOD_ID}:obsidian_rubber_bedrock_crust",
                "true_at_and_below": {"absolute": -57},
            },
            _seq([
                _cond(_noise_cond("minecraft:calcite", -0.10, 0.10, is_3d=True), _block_rule(_b("cracked_amethyst_basalt"))),
                _cond(_noise_cond("minecraft:surface_secondary", 0.15, 1.0, is_3d=True), _block_rule(_b("iridescent_obsidian_pillar_rock"))),
                _block_rule(_b("vulcanized_basalt")),
            ]),
        ),
    ]

    # 3. All 12 Subterranean Cavern Biomes (explicit 3D ceiling/floor/wall strata)
    for sp in specs:
        if sp.palette.is_cavern:
            seq.append(_build_cavern_biome_rule(sp))

    # 4. Global subterranean cave walls & deep abyssal rubberstone strata (below preliminary surface & Y <= 48)
    seq.append(
        _cond(
            {"type": "minecraft:not", "invert": {"type": "minecraft:above_preliminary_surface"}},
            _cond(
                _y_below_or_eq(48),
                _seq([
                    _cond(
                        "minecraft:on_ceiling",
                        _seq([
                            _cond(_noise_cond("minecraft:calcite", -0.08, 0.08, is_3d=True), _block_rule(_b("crimson_resin_stone"))),
                            _cond(_noise_cond("minecraft:surface_secondary", 0.08, 1.0, is_3d=True), _block_rule(_b("resin_veined_slate"))),
                            _block_rule(_b("vulcanized_basalt")),
                        ]),
                    ),
                    _cond(
                        "minecraft:on_floor",
                        _cond(
                            _y_below_or_eq(46),
                            _seq([
                                _cond(
                                    _y_below_or_eq(-16),
                                    _cond(_noise_cond("minecraft:patch", -0.18, 0.24), _block_rule(_b("goo_infused_basalt"))),
                                ),
                                _cond(_noise_cond("minecraft:surface", 0.25, 1.0), _block_rule(_b("velvet_mossy_obsidian"))),
                                _cond(_noise_cond("minecraft:surface_swamp", 0.24, 1.0), _block_rule(_b("latex_basin_mud"))),
                                _cond(_noise_cond("minecraft:surface_secondary", -0.22, 0.32), _block_rule(_b("mossy_vulcanized_cobble"))),
                            ]),
                        ),
                    ),
                    # Deep Abyssal Rubberstone strata below Y = -8
                    _cond(
                        {
                            "type": "minecraft:vertical_gradient",
                            "false_at_and_above": {"absolute": -6},
                            "random_name": f"{MOD_ID}:abyssal_rubberstone_strata",
                            "true_at_and_below": {"absolute": -16},
                        },
                        _seq([
                            _cond(_noise_cond("minecraft:calcite", -0.075, 0.075, is_3d=True), _block_rule(_b("goo_infused_basalt"))),
                            _cond(_noise_cond("minecraft:ore_vein_a", 0.14, 1.0, is_3d=True), _block_rule(_b("resin_veined_slate"))),
                            _cond(_noise_cond("minecraft:surface_secondary", 0.20, 1.0, is_3d=True), _block_rule(_b("citadel_slate_block"))),
                            _block_rule(_b("vulcanized_basalt")),
                        ]),
                    ),
                    # Upper underground stratified bands (Y = -16..48)
                    _seq([
                        _cond(_noise_cond("minecraft:calcite", 0.12, 0.42, is_3d=True), _block_rule(_b("pearlescent_latex_shale"))),
                        _cond(_noise_cond("minecraft:surface_secondary", 0.20, 1.0, is_3d=True), _block_rule(_b("metallic_rubber_shale"))),
                        _cond(_noise_cond("minecraft:patch", 0.24, 1.0, is_3d=True), _block_rule(_b("mossy_vulcanized_cobble"))),
                        _cond(_noise_cond("minecraft:cave_layer", -0.26, 0.26, is_3d=True), _block_rule(_b("striated_rubber_strata"))),
                    ]),
                ]),
            ),
        )
    )

    # 5. All 50 Surface Biomes
    for sp in specs:
        if not sp.palette.is_cavern:
            seq.append(_build_surface_biome_rule(sp))

    # 6. Global deep abyssal basalt transition for solid rock below Y = -8
    seq.append(
        _cond(
            {
                "type": "minecraft:vertical_gradient",
                "false_at_and_above": {"absolute": -6},
                "random_name": f"{MOD_ID}:vulcanized_basalt",
                "true_at_and_below": {"absolute": -18},
            },
            _seq([
                _cond(_noise_cond("minecraft:calcite", -0.045, 0.045), _block_rule(_b("crimson_resin_stone"))),
                _cond(_noise_cond("minecraft:surface_secondary", 0.16, 1.0), _block_rule(_b("metallic_rubber_shale"))),
                _block_rule(_b("vulcanized_basalt")),
            ]),
        )
    )

    # 7. Unconditional fallback rock: vulcanized dimension stone (NEVER vanilla grey stone!)
    seq.append(_block_rule(_b("rubber_waste_rock")))

    return _seq(seq)


# -----------------------------------------------------------------------------
# 6D Multi-Noise Climate Distance & Monte Carlo Verification
# -----------------------------------------------------------------------------

def _to_range(v: float | list[float]) -> tuple[float, float]:
    if isinstance(v, list):
        return (float(v[0]), float(v[1]))
    f = float(v)
    return (f, f)


def _axis_dist(val: float, lo: float, hi: float) -> float:
    if val < lo:
        return lo - val
    if val > hi:
        return val - hi
    return 0.0


def _compile_boxes(dim_json: dict[str, Any]) -> list[tuple[str, tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], float]]:
    boxes = []
    for entry in dim_json["generator"]["biome_source"]["biomes"]:
        p = entry["parameters"]
        boxes.append((
            entry["biome"],
            _to_range(p["continentalness"]),
            _to_range(p["erosion"]),
            _to_range(p["temperature"]),
            _to_range(p["humidity"]),
            _to_range(p["weirdness"]),
            _to_range(p["depth"]),
            float(p["offset"]),
        ))
    return boxes


def _nearest_biome(
    boxes: list[tuple[str, tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], float]],
    c: float, e: float, t: float, h: float, w: float, d: float,
) -> tuple[str, float]:
    best_name = ""
    best_sq = math.inf
    for name, cr, er, tr, hr, wr, dr, off in boxes:
        dc = _axis_dist(c, cr[0], cr[1])
        de = _axis_dist(e, er[0], er[1])
        dt = _axis_dist(t, tr[0], tr[1])
        dh = _axis_dist(h, hr[0], hr[1])
        dw = _axis_dist(w, wr[0], wr[1])
        dd = _axis_dist(d, dr[0], dr[1])
        sq = dc * dc + de * de + dt * dt + dh * dh + dw * dw + dd * dd + off * off
        if sq < best_sq:
            best_sq = sq
            best_name = name
            if sq == 0.0:
                break
    return best_name, best_sq


def run_monte_carlo_verification(
    dim_json: dict[str, Any],
    samples: int = 50_000,
    seed: int = 0x62B10E33,
) -> dict[str, Any]:
    """Runs deterministic 6D Monte Carlo sampling verifying reachability, zero holes, and area balance."""
    boxes = _compile_boxes(dim_json)
    surface_ids = {b[0] for b in boxes if b[6][0] <= 0.0 <= b[6][1]}
    upper_cave_ids = {b[0] for b in boxes if b[6][0] <= 0.45 <= b[6][1]}
    deep_cave_ids = {b[0] for b in boxes if b[6][0] <= 0.85 <= b[6][1]}
    all_cave_ids = upper_cave_ids | deep_cave_ids

    # 1. Midpoint ownership proof (zero shadowing)
    shadowed: list[str] = []
    for name, cr, er, tr, hr, wr, dr, _ in boxes:
        winner, dsq = _nearest_biome(
            boxes,
            0.5 * (cr[0] + cr[1]),
            0.5 * (er[0] + er[1]),
            0.5 * (tr[0] + tr[1]),
            0.5 * (hr[0] + hr[1]),
            0.5 * (wr[0] + wr[1]),
            0.5 * (dr[0] + dr[1]),
        )
        if winner != name or dsq != 0.0:
            shadowed.append(f"{name} -> {winner} (d^2={dsq:.6f})")

    # 2. Pairwise interior overlap proof (zero overlap across all 62 boxes!)
    overlaps: list[str] = []
    eps = 1e-9
    for i in range(len(boxes)):
        n1 = boxes[i][0]
        r1 = boxes[i][1:7]
        for j in range(i + 1, len(boxes)):
            n2 = boxes[j][0]
            r2 = boxes[j][1:7]
            # Two boxes have overlapping interior iff on EVERY axis either both are identical point ranges
            # or their open intervals intersect (max(lo) + eps < min(hi)).
            all_axes_overlap = True
            for k in range(6):
                lo1, hi1 = r1[k]
                lo2, hi2 = r2[k]
                if lo1 == hi1 and lo2 == hi2:
                    if abs(lo1 - lo2) > eps:
                        all_axes_overlap = False
                        break
                elif max(lo1, lo2) + eps >= min(hi1, hi2):
                    all_axes_overlap = False
                    break
            if all_axes_overlap:
                overlaps.append(f"{n1} <-> {n2}")

    rng = random.Random(seed)

    def sample_layer(n: int, mode: str, depth_mode: str) -> dict[str, Any]:
        counts = {b[0]: 0 for b in boxes}
        exact_hits = 0
        for _ in range(n):
            if mode == "uniform":
                c = rng.uniform(-1.0, 1.0)
                e = rng.uniform(-1.0, 1.0)
                t = rng.uniform(-1.0, 1.0)
                h = rng.uniform(-1.0, 1.0)
                w = rng.uniform(-1.0, 1.0)
            else:
                sigma = float(mode.split("_")[1])
                c = max(-1.0, min(1.0, rng.gauss(0.0, sigma)))
                e = max(-1.0, min(1.0, rng.gauss(0.0, sigma)))
                t = max(-1.0, min(1.0, rng.gauss(0.0, sigma)))
                h = max(-1.0, min(1.0, rng.gauss(0.0, sigma)))
                w = max(-1.0, min(1.0, rng.gauss(0.0, sigma)))

            if depth_mode == "surface":
                d = 0.0
            elif depth_mode == "cave_upper":
                d = 0.45
            elif depth_mode == "cave_deep":
                d = 0.85
            elif depth_mode == "mixed_3d":
                # Realistic vertical mix: 65% surface, 17.5% upper cavern, 17.5% deep cavern
                u = rng.random()
                if u < 0.65:
                    d = 0.0
                elif u < 0.825:
                    d = rng.uniform(0.25, 0.6499)
                else:
                    d = rng.uniform(0.6501, 1.1)
            else:
                raise ValueError(depth_mode)

            winner, dsq = _nearest_biome(boxes, c, e, t, h, w, d)
            if dsq == 0.0:
                exact_hits += 1
            counts[winner] += 1

        shares = {k: round(v / n * 100.0, 4) for k, v in counts.items()}
        active_shares = {k: v for k, v in shares.items() if v > 0.0}
        return {
            "samples": n,
            "exact_zero_dist_hits": exact_hits,
            "holes": n - exact_hits,
            "active_biomes": len(active_shares),
            "min_share_pct": min(active_shares.values()) if active_shares else 0.0,
            "max_share_pct": max(active_shares.values()) if active_shares else 0.0,
            "shares_pct": shares,
        }

    surf_g45 = sample_layer(samples, "gauss_0.45", "surface")
    surf_g42 = sample_layer(samples, "gauss_0.42", "surface")
    surf_uni = sample_layer(samples, "uniform", "surface")
    cave_up = sample_layer(max(20_000, samples // 2), "gauss_0.45", "cave_upper")
    cave_dp = sample_layer(max(20_000, samples // 2), "gauss_0.45", "cave_deep")
    mixed_3d = sample_layer(samples, "gauss_0.45", "mixed_3d")

    failures: list[str] = []
    if len(boxes) != 62:
        failures.append(f"Expected 62 biomes, got {len(boxes)}")
    if shadowed:
        failures.append(f"Shadowed midpoints: {shadowed}")
    if overlaps:
        failures.append(f"Overlapping biome boxes: {overlaps}")

    # Surface invariants (all 50 surface biomes active, 0 cavern bleed, 0 holes, max < 10%)
    for label, res in [("surface_gauss_0.45", surf_g45), ("surface_gauss_0.42", surf_g42), ("surface_uniform", surf_uni)]:
        if res["holes"] != 0:
            failures.append(f"{label}: {res['holes']} uncovered holes")
        dead_surf = [b for b in sorted(surface_ids) if res["shares_pct"][b] == 0.0]
        if dead_surf:
            failures.append(f"{label}: dead surface biomes: {dead_surf}")
        bleed_cave = {b: res["shares_pct"][b] for b in sorted(all_cave_ids) if res["shares_pct"][b] > 0.0}
        if bleed_cave:
            failures.append(f"{label}: subterranean cavern bleed onto surface: {bleed_cave}")
        over_10 = {b: s for b, s in res["shares_pct"].items() if s > 10.0}
        if over_10:
            failures.append(f"{label}: biome exceeds 10% cap: {over_10}")

    # Cavern layer invariants (0 surface bleed, all 6 upper & all 6 deep active, 0 holes)
    for label, res, expected_set in [
        ("cave_upper_d0.45", cave_up, upper_cave_ids),
        ("cave_deep_d0.85", cave_dp, deep_cave_ids),
    ]:
        if res["holes"] != 0:
            failures.append(f"{label}: {res['holes']} uncovered holes")
        dead_c = [b for b in sorted(expected_set) if res["shares_pct"][b] == 0.0]
        if dead_c:
            failures.append(f"{label}: dead cavern biomes: {dead_c}")
        surf_bleed = {b: res["shares_pct"][b] for b in sorted(surface_ids) if res["shares_pct"][b] > 0.0}
        if surf_bleed:
            failures.append(f"{label}: surface biome bled into deep cavern: {surf_bleed}")

    # Full 3D mixed invariants: ALL 62/62 reachable, 0 holes, NO single biome > 10%
    if mixed_3d["holes"] != 0:
        failures.append(f"mixed_3d: {mixed_3d['holes']} uncovered holes")
    if mixed_3d["active_biomes"] != 62:
        dead_all = [b for b, s in mixed_3d["shares_pct"].items() if s == 0.0]
        failures.append(f"mixed_3d: expected 62 active biomes, dead={dead_all}")
    over_10_3d = {b: s for b, s in mixed_3d["shares_pct"].items() if s > 10.0}
    if over_10_3d:
        failures.append(f"mixed_3d: biome exceeds 10% cap: {over_10_3d}")

    return {
        "total_biomes": len(boxes),
        "surface_biomes": len(surface_ids),
        "cave_upper_biomes": len(upper_cave_ids),
        "cave_deep_biomes": len(deep_cave_ids),
        "shadowed_midpoints": shadowed,
        "overlapping_pairs": overlaps,
        "surface_gauss_0.45": surf_g45,
        "surface_gauss_0.42": surf_g42,
        "surface_uniform": surf_uni,
        "cave_upper_d0.45": cave_up,
        "cave_deep_d0.85": cave_dp,
        "mixed_3d_world": mixed_3d,
        "failures": failures,
        "passed": len(failures) == 0,
    }


def write_json_no_bom(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").replace("\r\n", "\n")
    path.write_bytes(rendered.encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build & verify LatexCraft 62-biome 6D multi-noise router and material rules.")
    parser.add_argument("--mod-root", type=Path, default=Path(__file__).resolve().parent.parent, help="Path to latexcraft mod root")
    parser.add_argument("--check-only", action="store_true", help="Verify router without modifying resource files")
    parser.add_argument("--samples", type=int, default=60_000, help="Monte Carlo sample count per distribution")
    parser.add_argument("--report", type=Path, default=None, help="Output JSON report path")
    args = parser.parse_args(argv)

    mod_root: Path = args.mod_root.resolve()
    allowed_blocks = load_motion_blocking_blocks(mod_root)
    canonical_specs = build_canonical_62_specs()
    specs, frag_meta = ingest_fragment_hints(mod_root, canonical_specs, allowed_blocks)

    dim_json = build_dimension_json(specs)
    mat_rule_json = build_material_rule_json(specs)

    # Verify zero forbidden vanilla blocks anywhere in generated material_rule
    mat_raw = json.dumps(mat_rule_json)
    for bad in sorted(FORBIDDEN_VANILLA_BLOCKS):
        if f'"{bad}"' in mat_raw:
            print(f"[FAIL] Forbidden vanilla block '{bad}' found in generated material_rule!", file=sys.stderr)
            return 2

    mc_report = run_monte_carlo_verification(dim_json, samples=args.samples)
    mc_report["fragments"] = frag_meta

    report_path = args.report or (mod_root / "build/qa_worldgen/biome_router_62_report.json")
    write_json_no_bom(report_path, mc_report)

    if not args.check_only:
        dim_path = mod_root / "src/main/resources/data/latexcraft/dimension/latex_dimension.json"
        mat_path = mod_root / "src/main/resources/data/latexcraft/worldgen/material_rule/latex_dimension.json"
        write_json_no_bom(dim_path, dim_json)
        write_json_no_bom(mat_path, mat_rule_json)
        print(f"[OK] Wrote {dim_path.relative_to(mod_root).as_posix()} (62 biomes)")
        print(f"[OK] Wrote {mat_path.relative_to(mod_root).as_posix()} (62 biome surface rules + deep abyssal strata)")

    print(
        f"[MC6D] biomes={mc_report['total_biomes']} "
        f"(50 surface + 6 upper-cave + 6 deep-cave) | "
        f"overlaps={len(mc_report['overlapping_pairs'])} | "
        f"shadowed={len(mc_report['shadowed_midpoints'])}"
    )
    for key in ("surface_gauss_0.45", "surface_gauss_0.42", "surface_uniform", "cave_upper_d0.45", "cave_deep_d0.85", "mixed_3d_world"):
        r = mc_report[key]
        print(
            f"  - {key:20s}: active={r['active_biomes']:2d} | holes={r['holes']} | "
            f"min={r['min_share_pct']:.2f}% | max={r['max_share_pct']:.2f}%"
        )
    print(f"[OK] Report saved to {report_path.relative_to(mod_root).as_posix()}")

    if not mc_report["passed"]:
        for err in mc_report["failures"]:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
