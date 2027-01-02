#!/usr/bin/env python3
"""
Deterministic MC 26.4 Multi-Piece Jigsaw Colossal Megastructures Generator for LatexCraft V3
Owner: lc2-str-colossal-2

Generates 3 Iconic Colossal (Immani) Non-Cathedral Landmarks (~79x79 to 83x83 footprints):
  1. latexcraft:v3_str_col_mega_obsidian_spire_citadel  (79 x 60 x 81, 10 pieces, volcanic spires/calderas)
     - Towering jagged volcanic obsidian-latex citadel with 47-block continuous cascading black
       molten-latex waterfalls, emissive obsidian-needle spire crown, 4 viaduct bridges, gatehouse,
       molten foundry spire, emissive watch-belfry & vaulted obsidian treasury.
  2. latexcraft:v3_str_col_mega_abyssal_temple          (81 x 31 x 81, 9 pieces, underwater v3_aqua_*)
     - Colossal sunken bioluminescent mega-temple placed on OCEAN_FLOOR_WG with sealed geodesic
       v3_struct_abyssal_dome_glass domes, pressurized glass colonnade galleries, exterior submerged
       phosphor colonnades & reef gardens strictly fluid-logged (latex_fluid=black_latex, ZERO
       underwater air-pocket boxes!).
  3. latexcraft:v3_str_col_mega_containment_complex     (83 x 32 x 83, 9 pieces, v3_crys_* industrial)
     - Imposing multi-wing Chrome-Rubber-Steel industrial mega-fortress with 2-story pressurized
       manifold hub, 4 bulkhead airlock corridors, fortified gatehouse, specimen-tube lab wing,
       heavy V3 machine bay & double-walled armored vault.

Also generates:
  - data/latexcraft/worldgen/structure/v3_str_col_mega_*.json
  - data/latexcraft/worldgen/template_pool/v3_str_col_mega_*.json
  - data/latexcraft/worldgen/structure_set/v3_str_col_megas.json (spacing=92, sep=46, salt=1947382613)
  - data/latexcraft/loot_table/chests/v3_str_col_mega_*.json (6 strict MC 26.4 tables, modifier/random_sequence)
  - data/latexcraft/tags/worldgen/biome/has_structure/v3_str_col_mega_*.json (exclusive structure biome tags)
  - tools/v3_fragments/lc2_str_colossal_2.json (Wave 2 fragment for merge_v3_fragments.py & lc2-str-balance)

Built-in Verification Gate (runs automatically before exit):
  - Native MC 26.4 NBT: DataVersion=5136, lowercase palette ("id"/"properties"), deterministic gzip mtime=0.
  - 100% live block ID & blockstate property validation against assets/latexcraft/blockstates + Java specs.
  - 0 floating/disconnected blocks (6-neighbor BFS from y=0 foundation) on all 28 pieces.
  - 0 non-full floor supports under props/doors/chests/walls/machines; 0 unframed doors; 0 unbacked wall props.
  - 100% watertightness check on abyssal_temple (0 air cells leaking to exterior; 100% exterior submerged
    non-full blocks fluid-logged with latex_fluid=black_latex).
  - Full 4-rotation invariance (0/90/180/270 deg) + full 3D MC 26.4 Jigsaw Assembly Simulator proving
    28/28 pieces assemble with 0 bounding-box overlaps, 100% portal alignment & full walkability BFS.
"""

from __future__ import annotations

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

MOD_ROOT = pathlib.Path(__file__).resolve().parents[1]
RES_ROOT = MOD_ROOT / "src" / "main" / "resources"
DATA_ROOT = RES_ROOT / "data" / MOD_ID
ASSETS_ROOT = RES_ROOT / "assets" / MOD_ID
STRUCT_DIR = DATA_ROOT / "structure"
POOL_DIR = DATA_ROOT / "worldgen" / "template_pool"
WORLDGEN_STRUCT_DIR = DATA_ROOT / "worldgen" / "structure"
WORLDGEN_SET_DIR = DATA_ROOT / "worldgen" / "structure_set"
LOOT_CHEST_DIR = DATA_ROOT / "loot_table" / "chests"
BIOME_TAG_DIR = DATA_ROOT / "tags" / "worldgen" / "biome" / "has_structure"
FRAGMENT_PATH = MOD_ROOT / "tools" / "v3_fragments" / "lc2_str_colossal_2.json"

STRUCTURE_SET_ID = "v3_str_col_megas"
STRUCTURE_SET_SPACING = 92
STRUCTURE_SET_SEPARATION = 46
STRUCTURE_SET_SALT = 1947382613  # Verified 100% unique across all 613 repo + CristelLib salts

S_CITADEL = "v3_str_col_mega_obsidian_spire_citadel"
S_ABYSSAL = "v3_str_col_mega_abyssal_temple"
S_CONTAIN = "v3_str_col_mega_containment_complex"

BIOMES_CITADEL = [
    "latexcraft:v3_volc_black_lava_cascade_chasm",
    "latexcraft:v3_volc_cinder_rubber_crags",
    "latexcraft:v3_volc_emissive_needle_badlands",
    "latexcraft:v3_volc_magma_vein_pillars",
    "latexcraft:v3_volc_molten_latex_caldera",
    "latexcraft:v3_volc_obsidian_spire_wastes",
    "latexcraft:v3_volc_shattered_gloss_monoliths",
]

BIOMES_ABYSSAL = [
    "latexcraft:v3_aqua_abyssal_thermal_chimneys",
    "latexcraft:v3_aqua_bioluminescent_trench",
    "latexcraft:v3_aqua_luminous_kelp_abyss",
    "latexcraft:v3_aqua_midnight_jellyfish_sea",
    "latexcraft:v3_aqua_neon_coral_goo_reef",
    "latexcraft:v3_aqua_sunken_resin_atoll",
]

BIOMES_CONTAIN = [
    "latexcraft:v3_crys_chrome_monolith_plains",
    "latexcraft:v3_crys_electro_polymer_marsh",
    "latexcraft:v3_crys_mirror_gloss_salt_flats",
    "latexcraft:v3_crys_prismatic_quartz_spirelands",
    "latexcraft:v3_crys_shattered_containment_grounds",
    "latexcraft:v3_crys_sovereign_crown_plateau",
]

LOOT_CITADEL_TREASURY = f"{MOD_ID}:chests/{S_CITADEL}_treasury"
LOOT_CITADEL_ARMORY = f"{MOD_ID}:chests/{S_CITADEL}_armory"
LOOT_ABYSSAL_SANCTUM = f"{MOD_ID}:chests/{S_ABYSSAL}_sanctum"
LOOT_ABYSSAL_RELIQUARY = f"{MOD_ID}:chests/{S_ABYSSAL}_reliquary"
LOOT_CONTAIN_VAULT = f"{MOD_ID}:chests/{S_CONTAIN}_vault"
LOOT_CONTAIN_LAB = f"{MOD_ID}:chests/{S_CONTAIN}_lab"

# ---------------------------------------------------------------------------
# Deterministic Binary NBT Encoder (Native MC 26.4 lowercase id/properties)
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


def write_json_utf8(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.encode("utf-8"))


# ---------------------------------------------------------------------------
# Direction, Rotation & Block Property Tables (Verified Against Live Java)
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

CW_ROTATE = {"north": "east", "east": "south", "south": "west", "west": "north", "up": "up", "down": "down"}

PILLAR_BLOCKS = {
    "latexcraft:v3_struct_caldera_arena_pillar",
    "latexcraft:v3_struct_abyssal_sanctuary_pillar",
    "latexcraft:v3_struct_citadel_reinforced_column",
    "latexcraft:v3_struct_hazard_steel_girder",
    "latexcraft:v3_struct_fluted_temple_column",
    "minecraft:iron_chain",
}

WALL_BLOCKS = {
    "latexcraft:v3_struct_obsidian_fortress_wall",
    "latexcraft:v3_struct_sunken_phosphor_wall",
    "latexcraft:v3_struct_ribbed_bulkhead_wall",
    "latexcraft:v3_struct_temple_monolith_wall",
    "latexcraft:v3_struct_vulcanized_ashlar_wall",
}

AQUATIC_FLUIDLOGGED_DECOR = {
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
}

PIPE_CONNECTABLE_BLOCKS = {
    "latexcraft:v3_decor_pressurized_pipe",
    "latexcraft:v3_decor_pressurized_pipe_straight",
    "latexcraft:v3_decor_pressurized_pipe_elbow",
    "latexcraft:v3_decor_pressurized_pipe_valve",
    "latexcraft:v3_decor_fluid_manifold_hub",
    "latexcraft:v3_decor_specimen_tube",
    "latexcraft:v3_decor_pressure_gauge_panel",
}

FLUID_BLOCKS = {
    "latexcraft:molten_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
    "minecraft:water",
}

# Non-full blocks that CANNOT serve as floor support under props/chests/doors/walls
NON_FULL_FLOOR_BLOCKS = {
    "minecraft:air",
    "minecraft:structure_void",
    "minecraft:jigsaw",
    "minecraft:chest",
    "minecraft:spawner",
    "minecraft:iron_chain",
    "latexcraft:v3_struct_scorched_chrome_grating",
    "latexcraft:v3_decor_industrial_floor_grate",
    "latexcraft:v3_decor_velvet_altar_carpet",
    "latexcraft:v3_decor_pressurized_pipe",
    "latexcraft:v3_decor_bulkhead_door",
    "latexcraft:v3_decor_specimen_tube",
    "latexcraft:v3_decor_control_console",
    "latexcraft:v3_decor_hazard_beacon",
    "latexcraft:v3_decor_jelly_lantern",
    "latexcraft:v3_decor_abyssal_sonar_buoy",
    "latexcraft:v3_decor_sunken_anchor_pillar",
    "latexcraft:v3_decor_tide_brazier",
    "latexcraft:v3_decor_obsidian_brazier_crimson",
    "latexcraft:v3_decor_obsidian_brazier_black",
    "latexcraft:v3_decor_obsidian_brazier_cyan",
    "latexcraft:v3_decor_molten_crucible_vat",
    "latexcraft:v3_decor_conduit_obelisk",
    "latexcraft:v3_decor_crystal_resonance_bell",
    "latexcraft:v3_decor_ancient_seal_monolith",
    "latexcraft:v3_decor_cracked_vault_lockbox",
    "latexcraft:v3_decor_boss_trophy_plinth",
    "latexcraft:v3_decor_illuminated_waystone",
    "latexcraft:v3_decor_ornate_temple_lectern",
    "latexcraft:v3_decor_fluid_manifold_hub",
    "latexcraft:v3_decor_steel_strut",
    "latexcraft:latex_tank_small",
} | WALL_BLOCKS | FLUID_BLOCKS

WALL_MOUNTED_DECOR = {
    "latexcraft:v3_decor_wall_sconce_molten",
    "latexcraft:v3_decor_wall_sconce_biolum",
    "latexcraft:v3_decor_pressure_gauge_panel",
    "latexcraft:v3_decor_vent_fan_louver",
    "latexcraft:v3_decor_emergency_shutoff_lever",
    "minecraft:ladder",
}

HANGING_DECOR = {
    "latexcraft:v3_decor_chain_censer",
    "latexcraft:v3_decor_suspended_cage_lantern",
    "latexcraft:v3_decor_hanging_hook_rack",
    "latexcraft:v3_decor_bone_rubber_chandelier",
    "minecraft:iron_chain",
}

AQUATIC_FLORA_SINGLE = {
    "latexcraft:v3_flora_aqua_abyssal_anemone",
    "latexcraft:v3_flora_aqua_glowing_coral_branch",
    "latexcraft:v3_flora_aqua_opalescent_seagrass",
    "latexcraft:v3_flora_aqua_thermal_tube_worm",
    "latexcraft:v3_flora_aqua_jelly_bloom",
    "latexcraft:v3_flora_aqua_star_polyp_mat",
}

AQUATIC_FLORA_STACKED = {
    "latexcraft:v3_flora_aqua_neon_kelp",
    "latexcraft:v3_flora_aqua_phosphor_sea_fan",
}

TAPERED_SPIRES = {
    "latexcraft:v3_geo_spire_vulcanized_base",
    "latexcraft:v3_geo_spire_vulcanized_shaft",
    "latexcraft:v3_geo_spire_vulcanized_tip",
    "latexcraft:v3_geo_spire_molten_vein_spike",
    "latexcraft:v3_geo_spire_crystal_crowned_pinnacle",
    "latexcraft:v3_geo_spire_twisted_basalt_fang",
    "latexcraft:v3_geo_spire_emissive_vein_shaft",
    "latexcraft:v3_geo_spire_thermal_chimney_vent",
}

POINTED_STALACTITES = {
    "latexcraft:v3_geo_spire_emissive_obsidian_needle",
    "latexcraft:v3_geo_spire_abyssal_glow_fang",
    "latexcraft:v3_geo_spire_rubber_stalactite",
    "latexcraft:v3_geo_spire_rubber_stalagmite",
}

# Exact valid property schemas for every block we emit (verified against Java source + blockstates)
VALID_EXACT_PROPS: dict[str, dict[str, set[str]]] = {}


def _build_valid_prop_catalog() -> dict[str, dict[str, set[str]]]:
    dirs4 = {"north", "south", "east", "west"}
    dirs6 = dirs4 | {"up", "down"}
    tf = {"true", "false"}
    axes = {"x", "y", "z"}
    lfluids = {"none", "black_latex", "white_latex", "liquid_goo"}
    wall_side = {"none", "low", "tall"}
    stair_shapes = {"straight", "inner_left", "inner_right", "outer_left", "outer_right"}
    levels = {str(i) for i in range(16)}

    cat: dict[str, dict[str, set[str]]] = {
        "minecraft:air": {},
        "minecraft:structure_void": {},
        "minecraft:jigsaw": {
            "orientation": {
                "north_up", "south_up", "east_up", "west_up",
                "up_north", "up_south", "up_east", "up_west",
                "down_north", "down_south", "down_east", "down_west",
            }
        },
        "minecraft:chest": {"facing": dirs4, "type": {"single", "left", "right"}, "waterlogged": tf},
        "minecraft:spawner": {},
        "minecraft:iron_chain": {"axis": axes, "waterlogged": tf},
        "minecraft:ladder": {"facing": dirs4, "waterlogged": tf},
        "latexcraft:molten_latex_block": {"level": levels},
        "latexcraft:black_liquid_latex_block": {"level": levels},
        "latexcraft:white_liquid_latex_block": {"level": levels},
        "latexcraft:liquid_goo_block": {"level": levels},
        "latexcraft:latex_tank_small": {
            "facing": dirs4,
            "liquid": {"empty", "black_latex", "white_latex", "goo"},
            "part": {"bottom", "top"},
            "controller": tf,
        },
    }

    # Solid structure blocks (no properties)
    for b in (
        "v3_struct_obsidian_latex_fortress_brick",
        "v3_struct_molten_veined_basalt_brick",
        "v3_struct_crimson_rune_tile",
        "v3_struct_temple_monolith_block",
        "v3_struct_molten_grouted_temple_bricks",
        "v3_struct_vulcanized_ashlar_bricks",
        "v3_struct_gothic_arch_trim",
        "v3_struct_chiseled_sovereign_keystone",
        "v3_struct_temple_flagstone_paving",
        "v3_struct_sunken_phosphor_bricks",
        "v3_struct_coral_veined_masonry",
        "v3_struct_opalescent_tile",
        "v3_struct_abyssal_dome_glass",
        "v3_struct_luminous_mosaic_floor",
        "v3_struct_ribbed_bulkhead",
        "v3_struct_riveted_ferro_plating",
        "v3_struct_chrome_deck_tile",
        "v3_struct_acoustic_rubber_panel",
        "v3_struct_armored_blast_window",
        "v3_struct_led_strip_paneling",
        "v3_struct_crimson_led_paneling",
        "v3_geo_rock_fractured_basalt",
        "v3_geo_rock_molten_veined",
        "v3_geo_rock_emissive_cracked",
        "v3_geo_rock_abyssal_stone",
        "v3_geo_rock_gloss_polished",
        "v3_geo_rock_rough_vulcanized",
        "v3_geo_gem_phosphor_budding_core",
        "v3_geo_gem_vulcanite_budding_core",
        "v3_geo_gem_cinnabar_budding_core",
    ):
        cat[f"latexcraft:{b}"] = {}

    cat["latexcraft:v3_struct_scorched_chrome_grating"] = {"waterlogged": tf}
    cat["latexcraft:v3_struct_arena_sealed_trim"] = {"sealed": tf}

    for p in PILLAR_BLOCKS:
        if p.startswith("latexcraft:"):
            cat[p] = {"axis": axes}

    for st in (
        "v3_struct_obsidian_fortress_stairs",
        "v3_struct_sunken_phosphor_stairs",
        "v3_struct_ribbed_bulkhead_stairs",
        "v3_struct_riveted_ferro_stairs",
        "v3_struct_temple_monolith_stairs",
        "v3_struct_vulcanized_ashlar_stairs",
    ):
        cat[f"latexcraft:{st}"] = {"facing": dirs4, "half": {"bottom", "top"}, "shape": stair_shapes, "waterlogged": tf}

    for sl in (
        "v3_struct_obsidian_fortress_slab",
        "v3_struct_sunken_phosphor_slab",
        "v3_struct_ribbed_bulkhead_slab",
        "v3_struct_riveted_ferro_slab",
        "v3_struct_temple_monolith_slab",
        "v3_struct_vulcanized_ashlar_slab",
    ):
        cat[f"latexcraft:{sl}"] = {"type": {"bottom", "top", "double"}, "waterlogged": tf}

    for wl in WALL_BLOCKS:
        cat[wl] = {"north": wall_side, "south": wall_side, "east": wall_side, "west": wall_side, "up": tf, "waterlogged": tf}

    # V3 Decor blocks
    mode3_decor = {
        "v3_decor_emissive_rune_pedestal", "v3_decor_ritual_offering_basin", "v3_decor_conduit_obelisk",
        "v3_decor_specimen_tube", "v3_decor_control_console", "v3_decor_hazard_beacon",
        "v3_decor_pressure_gauge_panel", "v3_decor_vent_fan_louver", "v3_decor_fluid_manifold_hub",
        "v3_decor_abyssal_sonar_buoy", "v3_decor_crystal_resonance_bell", "v3_decor_ancient_seal_monolith",
        "v3_decor_boss_trophy_plinth", "v3_decor_illuminated_waystone",
    }
    mode2_decor = {
        "v3_decor_obsidian_brazier_black", "v3_decor_obsidian_brazier_crimson", "v3_decor_obsidian_brazier_cyan",
        "v3_decor_fanatic_banner_totem", "v3_decor_chain_censer", "v3_decor_rose_window",
        "v3_decor_fanatic_effigy_statue", "v3_decor_wall_sconce_molten", "v3_decor_wall_sconce_biolum",
        "v3_decor_suspended_cage_lantern", "v3_decor_ornate_temple_lectern", "v3_decor_velvet_altar_carpet",
        "v3_decor_pressurized_pipe_straight", "v3_decor_pressurized_pipe_elbow", "v3_decor_pressurized_pipe_valve",
        "v3_decor_industrial_floor_grate", "v3_decor_hanging_hook_rack", "v3_decor_steel_strut",
        "v3_decor_jelly_lantern", "v3_decor_sunken_anchor_pillar", "v3_decor_molten_crucible_vat",
        "v3_decor_petrified_tendril_arch", "v3_decor_bone_rubber_chandelier", "v3_decor_tide_brazier",
        "v3_decor_cracked_vault_lockbox",
    }
    for d in mode3_decor | mode2_decor:
        modes = {"0", "1", "2"} if d in mode3_decor else {"0", "1"}
        full_id = f"latexcraft:{d}"
        schema = {"facing": dirs4, "mode": modes, "waterlogged": tf}
        if full_id in AQUATIC_FLUIDLOGGED_DECOR:
            schema["latex_fluid"] = lfluids
        cat[full_id] = schema

    cat["latexcraft:v3_decor_pressurized_pipe"] = {
        "north": tf, "south": tf, "east": tf, "west": tf, "up": tf, "down": tf,
        "pressurized": tf, "waterlogged": tf,
    }
    cat["latexcraft:v3_decor_bulkhead_door"] = {
        "facing": dirs4, "half": {"lower", "upper"}, "hinge": {"left", "right"}, "open": tf, "powered": tf,
    }
    cat["latexcraft:v3_decor_emergency_shutoff_lever"] = {"facing": dirs4, "powered": tf, "waterlogged": tf}

    # V3 Geology Spires & Gem Clusters
    for sp in TAPERED_SPIRES:
        cat[sp] = {"waterlogged": tf, "latex_fluid": lfluids}
    for st in POINTED_STALACTITES:
        cat[st] = {"hanging": tf, "waterlogged": tf, "latex_fluid": lfluids}
    for fam in ("vulcanite", "cinnabar", "phosphor", "amethyst", "silicone", "prismatic"):
        for sz in ("bud_small", "cluster_medium", "cluster_large"):
            cat[f"latexcraft:v3_geo_gem_{fam}_{sz}"] = {"facing": dirs6, "waterlogged": tf, "latex_fluid": lfluids}

    # V3 Aquatic Flora
    for fl in AQUATIC_FLORA_SINGLE:
        cat[fl] = {"waterlogged": tf, "latex_fluid": lfluids}
    for fl in AQUATIC_FLORA_STACKED:
        cat[fl] = {"waterlogged": tf, "latex_fluid": lfluids, "part": {"single", "bottom", "middle", "top"}}

    # V3 Machines
    for m in (
        "molten_latex_foundry", "industrial_vulcanizer", "polymer_extruder",
        "steel_rubber_laminator", "bio_resin_synthesizer", "latex_steel_infuser", "vacuum_latex_condenser",
    ):
        cat[f"latexcraft:{m}"] = {"facing": dirs4, "lit": tf}
    for m in ("polymer_centrifuge", "curing_autoclave"):
        cat[f"latexcraft:{m}"] = {"facing": dirs4, "active": tf}

    return cat


VALID_EXACT_PROPS = _build_valid_prop_catalog()


# ---------------------------------------------------------------------------
# PieceBuilder — Lossless Voxel Grid with Strict Validation & Auto-Connectors
# ---------------------------------------------------------------------------

class PieceBuilder:
    def __init__(self, name: str, sx: int, sy: int, sz: int, *, omit_air_default: bool = False) -> None:
        assert 1 <= sx <= 32 and 1 <= sy <= 32 and 1 <= sz <= 32, (
            f"[{name}] Dimensions ({sx}x{sy}x{sz}) must stay <= 32x32x32!"
        )
        self.name = name
        self.sx = sx
        self.sy = sy
        self.sz = sz
        self.omit_air_default = omit_air_default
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
        pdict = dict(props) if props else {}
        if block_id not in VALID_EXACT_PROPS:
            raise ValueError(f"[{self.name}] Uncatalogued block ID '{block_id}' at ({x},{y},{z})")
        schema = VALID_EXACT_PROPS[block_id]
        for k, v in pdict.items():
            if k not in schema:
                raise ValueError(f"[{self.name}] Invalid prop '{k}' on '{block_id}' at ({x},{y},{z})")
            if v not in schema[k]:
                raise ValueError(f"[{self.name}] Invalid prop value '{k}={v}' on '{block_id}' at ({x},{y},{z})")
        self.grid[(x, y, z)] = (block_id, pdict, be_nbt)

    def remove(self, x: int, y: int, z: int) -> None:
        self.grid.pop((x, y, z), None)

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str], dict[str, NbtTag] | None] | None:
        return self.grid.get((x, y, z))

    def get_id(self, x: int, y: int, z: int) -> str | None:
        e = self.grid.get((x, y, z))
        return e[0] if e else None

    def clear_air(self, x: int, y: int, z: int) -> None:
        self.set(x, y, z, "minecraft:air")

    def fill(
        self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int,
        block_id: str, props: dict[str, str] | None = None,
    ) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.set(x, y, z, block_id, props)

    def fill_air(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        self.fill(x0, y0, z0, x1, y1, z1, "minecraft:air")

    def fill_void(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for z in range(min(z0, z1), max(z0, z1) + 1):
                for x in range(min(x0, x1), max(x0, x1) + 1):
                    self.grid.pop((x, y, z), None)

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
        self, x: int, y: int, z: int, block_id: str, facing: str,
        half: str = "bottom", shape: str = "straight",
    ) -> None:
        self.set(x, y, z, block_id, {"facing": facing, "half": half, "shape": shape, "waterlogged": "false"})

    def slab(self, x: int, y: int, z: int, block_id: str, slab_type: str = "bottom") -> None:
        self.set(x, y, z, block_id, {"type": slab_type, "waterlogged": "false"})

    def wall(self, x: int, y: int, z: int, block_id: str) -> None:
        # Initial placeholder; finalized by finalize_connections()
        self.set(x, y, z, block_id, {
            "north": "none", "south": "none", "east": "none", "west": "none", "up": "true", "waterlogged": "false"
        })

    def decor(
        self, x: int, y: int, z: int, block_id: str, facing: str = "north",
        mode: str = "1", latex_fluid: str | None = None,
    ) -> None:
        props = {"facing": facing, "mode": mode, "waterlogged": "false"}
        if block_id in AQUATIC_FLUIDLOGGED_DECOR:
            props["latex_fluid"] = latex_fluid if latex_fluid is not None else "none"
        self.set(x, y, z, block_id, props)

    def pipe(self, x: int, y: int, z: int, pressurized: bool = True) -> None:
        self.set(x, y, z, "latexcraft:v3_decor_pressurized_pipe", {
            "north": "false", "south": "false", "east": "false", "west": "false",
            "up": "false", "down": "false",
            "pressurized": "true" if pressurized else "false",
            "waterlogged": "false",
        })

    def bulkhead_door(self, x: int, y: int, z: int, facing: str, hinge: str = "left") -> None:
        common = {"facing": facing, "hinge": hinge, "open": "false", "powered": "false"}
        self.set(x, y, z, "latexcraft:v3_decor_bulkhead_door", {**common, "half": "lower"})
        self.set(x, y + 1, z, "latexcraft:v3_decor_bulkhead_door", {**common, "half": "upper"})

    def shutoff_lever(self, x: int, y: int, z: int, facing: str, powered: bool = False) -> None:
        self.set(x, y, z, "latexcraft:v3_decor_emergency_shutoff_lever", {
            "facing": facing, "powered": "true" if powered else "false", "waterlogged": "false",
        })

    def spire(self, x: int, y: int, z: int, block_id: str, *, latex_fluid: str = "none", hanging: bool = False) -> None:
        if block_id in POINTED_STALACTITES:
            self.set(x, y, z, block_id, {
                "hanging": "true" if hanging else "false", "waterlogged": "false", "latex_fluid": latex_fluid,
            })
        else:
            self.set(x, y, z, block_id, {"waterlogged": "false", "latex_fluid": latex_fluid})

    def gem_cluster(self, x: int, y: int, z: int, block_id: str, facing: str = "up", latex_fluid: str = "none") -> None:
        self.set(x, y, z, block_id, {"facing": facing, "waterlogged": "false", "latex_fluid": latex_fluid})

    def aqua_flora(self, x: int, y: int, z: int, block_id: str, latex_fluid: str = "black_latex") -> None:
        self.set(x, y, z, block_id, {"waterlogged": "false", "latex_fluid": latex_fluid})

    def aqua_kelp_column(self, x: int, y0: int, height: int, z: int, block_id: str, latex_fluid: str = "black_latex") -> None:
        for i in range(height):
            if height == 1:
                part = "single"
            elif i == 0:
                part = "bottom"
            elif i == height - 1:
                part = "top"
            else:
                part = "middle"
            self.set(x, y0 + i, z, block_id, {"waterlogged": "false", "latex_fluid": latex_fluid, "part": part})

    def machine(self, x: int, y: int, z: int, block_id: str, facing: str) -> None:
        if block_id in ("latexcraft:polymer_centrifuge", "latexcraft:curing_autoclave"):
            self.set(x, y, z, block_id, {"facing": facing, "active": "false"})
        else:
            self.set(x, y, z, block_id, {"facing": facing, "lit": "false"})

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
        self.set(x, y, z, "latexcraft:latex_tank_small",
                 {"facing": facing, "liquid": liquid, "part": "bottom", "controller": "true"}, be_bot)
        self.set(x, y + 1, z, "latexcraft:latex_tank_small",
                 {"facing": facing, "liquid": liquid, "part": "top", "controller": "false"}, be_top)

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
        self, x: int, y: int, z: int, orientation: str,
        *, name: str, target: str, pool: str, final_state: str = "minecraft:air",
        joint: str = "aligned", selection_priority: int = 0, placement_priority: int = 0,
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
        self.set(x, y, z, "minecraft:jigsaw", {"orientation": orientation}, be)

    def _is_full_solid(self, x: int, y: int, z: int) -> bool:
        e = self.grid.get((x, y, z))
        if e is None:
            return False
        bid, props, _ = e
        if bid in NON_FULL_FLOOR_BLOCKS or bid in WALL_MOUNTED_DECOR or bid in HANGING_DECOR:
            return False
        if bid in AQUATIC_FLORA_SINGLE or bid in AQUATIC_FLORA_STACKED:
            return False
        if bid in TAPERED_SPIRES or bid in POINTED_STALACTITES or "_gem_" in bid and not bid.endswith("_budding_core"):
            return False
        if bid.endswith("_stairs") or (bid.endswith("_slab") and props.get("type") != "double"):
            return False
        return True

    def finalize_connections(self) -> None:
        """Auto-computes WallBlock side connections and 6-way PressurizedPipeV3Block masks."""
        # 1. Walls
        for (x, y, z), (bid, props, be) in list(self.grid.items()):
            if bid not in WALL_BLOCKS:
                continue
            above_solid = self._is_full_solid(x, y + 1, z) or self.get_id(x, y + 1, z) in WALL_BLOCKS
            conns: dict[str, str] = {}
            for d in ("north", "south", "east", "west"):
                dx, dy, dz = DIR_DELTA[d]
                nb_id = self.get_id(x + dx, y + dy, z + dz)
                connects = (nb_id in WALL_BLOCKS) or self._is_full_solid(x + dx, y + dy, z + dz)
                if connects:
                    conns[d] = "tall" if above_solid else "low"
                else:
                    conns[d] = "none"
            is_straight_ns = conns["north"] != "none" and conns["south"] != "none" and conns["east"] == "none" and conns["west"] == "none"
            is_straight_ew = conns["east"] != "none" and conns["west"] != "none" and conns["north"] == "none" and conns["south"] == "none"
            up_val = "false" if ((is_straight_ns or is_straight_ew) and not above_solid) else "true"
            self.set(x, y, z, bid, {**conns, "up": up_val, "waterlogged": props.get("waterlogged", "false")}, be)

        # 2. Pressurized Pipes
        for (x, y, z), (bid, props, be) in list(self.grid.items()):
            if bid != "latexcraft:v3_decor_pressurized_pipe":
                continue
            new_p = {"pressurized": props.get("pressurized", "true"), "waterlogged": props.get("waterlogged", "false")}
            for d in ("north", "south", "east", "west", "up", "down"):
                dx, dy, dz = DIR_DELTA[d]
                nb_id = self.get_id(x + dx, y + dy, z + dz)
                new_p[d] = "true" if nb_id in PIPE_CONNECTABLE_BLOCKS else "false"
            self.set(x, y, z, bid, new_p, be)

    def to_nbt_bytes(self) -> bytes:
        self.finalize_connections()
        palette_list: list[NbtTag] = []
        palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}

        def ensure_pal(bid: str, props: dict[str, str]) -> int:
            key = (bid, tuple(sorted(props.items())))
            idx = palette_index.get(key)
            if idx is not None:
                return idx
            entry: dict[str, NbtTag] = {"id": nbt_str(bid)}
            if props:
                entry["properties"] = nbt_compound({k: nbt_str(v) for k, v in sorted(props.items())})
            idx = len(palette_list)
            palette_list.append(nbt_compound(entry))
            palette_index[key] = idx
            return idx

        block_tags: list[NbtTag] = []
        for (x, y, z) in sorted(self.grid.keys(), key=lambda p: (p[1], p[2], p[0])):
            bid, props, be = self.grid[(x, y, z)]
            st = ensure_pal(bid, props)
            bm: dict[str, NbtTag] = {}
            if be is not None:
                bm["nbt"] = nbt_compound(be)
            bm["pos"] = nbt_list(TAG_INT, [nbt_int(x), nbt_int(y), nbt_int(z)])
            bm["state"] = nbt_int(st)
            block_tags.append(nbt_compound(bm))

        root = {
            "DataVersion": nbt_int(DATA_VERSION),
            "size": nbt_list(TAG_INT, [nbt_int(self.sx), nbt_int(self.sy), nbt_int(self.sz)]),
            "palette": nbt_list(TAG_COMPOUND, palette_list),
            "blocks": nbt_list(TAG_COMPOUND, block_tags),
            "entities": nbt_list(TAG_COMPOUND, []),
        }
        return gzip_deterministic(encode_nbt_root(root))

    def save(self, path: pathlib.Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.to_nbt_bytes())


# ---------------------------------------------------------------------------
# Shared Architectural Helpers
# ---------------------------------------------------------------------------

def _edge_pt(b: PieceBuilder, edge: str, mid: int, lat: int, y: int) -> tuple[int, int, int]:
    if edge == "north":
        return (mid + lat, y, 0)
    if edge == "south":
        return (mid + lat, y, b.sz - 1)
    if edge == "west":
        return (0, y, mid + lat)
    if edge == "east":
        return (b.sx - 1, y, mid + lat)
    raise ValueError(edge)


def _carve_arch_portal(
    b: PieceBuilder,
    edge: str,
    mid: int,
    floor_y: int,
    *,
    frame_block: str,
    pillar_block: str,
    floor_block: str,
    stair_block: str,
    slab_block: str,
    keystone_block: str,
    skirt_block: str,
    connector_name: str,
    incoming: bool,
    pool: str = "minecraft:empty",
    priority: int = 0,
    open_w_half: int = 2,
    arch_h: int = 5,
) -> None:
    """Standardized 7-wide (or 9-wide) vaulted portal on edge with deep foundation skirt & Jigsaw."""
    if edge in ("west", "east"):
        corbel_neg, corbel_pos = "north", "south"
    else:
        corbel_neg, corbel_pos = "west", "east"

    outer = open_w_half + 1
    # Deep foundation skirt y=0..floor_y-1 and deck floor_y
    for lat in range(-outer, outer + 1):
        for y in range(0, floor_y):
            b.set(*_edge_pt(b, edge, mid, lat, y), skirt_block)
        b.set(*_edge_pt(b, edge, mid, lat, floor_y), floor_block if abs(lat) <= open_w_half else frame_block)

    # Flanking pillars
    for lat in (-outer, outer):
        for y in range(floor_y + 1, floor_y + arch_h + 2):
            b.set(*_edge_pt(b, edge, mid, lat, y), pillar_block, {"axis": "y"} if pillar_block in PILLAR_BLOCKS else None)

    # Open interior air
    for lat in range(-open_w_half, open_w_half + 1):
        for y in range(floor_y + 1, floor_y + arch_h):
            b.clear_air(*_edge_pt(b, edge, mid, lat, y))

    # Arch lintel & corbels at floor_y + arch_h
    b.stair(*_edge_pt(b, edge, mid, -open_w_half, floor_y + arch_h - 1), stair_block, corbel_neg, half="top")
    b.stair(*_edge_pt(b, edge, mid, open_w_half, floor_y + arch_h - 1), stair_block, corbel_pos, half="top")
    for lat in range(-open_w_half + 1, open_w_half):
        b.slab(*_edge_pt(b, edge, mid, lat, floor_y + arch_h), slab_block, "top")
    for lat in range(-open_w_half, open_w_half + 1):
        b.set(*_edge_pt(b, edge, mid, lat, floor_y + arch_h + 1), keystone_block if lat == 0 else frame_block)

    # Jigsaw block at (edge, floor_y + 1, mid)
    jx, jy, jz = _edge_pt(b, edge, mid, 0, floor_y + 1)
    if incoming:
        b.jigsaw(
            jx, jy, jz, f"{edge}_up",
            name=connector_name, target="minecraft:empty", pool="minecraft:empty",
            final_state="minecraft:air",
        )
    else:
        b.jigsaw(
            jx, jy, jz, f"{edge}_up",
            name="minecraft:empty", target=connector_name, pool=pool,
            final_state="minecraft:air", selection_priority=priority, placement_priority=priority,
        )


# ===========================================================================
# LANDMARK 1: v3_str_col_mega_obsidian_spire_citadel (79 x 60 x 81, 10 pieces)
# ===========================================================================

OB_BRICK = "latexcraft:v3_struct_obsidian_latex_fortress_brick"
OB_STAIR = "latexcraft:v3_struct_obsidian_fortress_stairs"
OB_SLAB = "latexcraft:v3_struct_obsidian_fortress_slab"
OB_WALL = "latexcraft:v3_struct_obsidian_fortress_wall"
OB_VEIN = "latexcraft:v3_struct_molten_veined_basalt_brick"
OB_GRATE = "latexcraft:v3_struct_scorched_chrome_grating"
OB_RUNE = "latexcraft:v3_struct_crimson_rune_tile"
OB_PILLAR = "latexcraft:v3_struct_caldera_arena_pillar"
OB_MONO = "latexcraft:v3_struct_temple_monolith_block"
OB_GROUT = "latexcraft:v3_struct_molten_grouted_temple_bricks"
OB_ROCK = "latexcraft:v3_geo_rock_fractured_basalt"
OB_MROCK = "latexcraft:v3_geo_rock_molten_veined"
OB_CRACK = "latexcraft:v3_geo_rock_emissive_cracked"
MOLTEN = "latexcraft:molten_latex_block"
CIT_PORTAL = f"{MOD_ID}:citadel_bridge_portal"
CIT_CROWN_PORTAL = f"{MOD_ID}:citadel_spire_crown"


def _citadel_foundation(b: PieceBuilder, floor_y: int = 6, *, oct_cut: int = 0) -> None:
    """Deep 6-block battered volcanic obsidian foundation skirt (y=0..5) + floor at y=floor_y."""
    for y in range(0, floor_y):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if oct_cut > 0 and dx + dz < oct_cut:
                    continue
                if y == 0 or (dx == 0 or dz == 0 or (oct_cut > 0 and dx + dz == oct_cut)):
                    blk = OB_ROCK if (x + y + z) % 5 == 0 else (OB_VEIN if y == floor_y - 1 and (x + z) % 4 == 0 else OB_BRICK)
                else:
                    blk = OB_ROCK if y <= 2 else OB_MONO
                b.set(x, y, z, blk)


def build_citadel_core() -> PieceBuilder:
    """27x32x27 Colossal Octagonal Volcanic Spire Citadel Core with 4 Molten-Latex Waterfall Chutes."""
    b = PieceBuilder(f"{S_CITADEL}_core", 27, 32, 27)
    cx, cz = 13, 13
    fy = 6
    _citadel_foundation(b, fy, oct_cut=4)

    # Main floor at y=6 with octagonal layout, sunken molten caldera ring & scorched chrome bridges
    for z in range(b.sz):
        for x in range(b.sx):
            dx = min(x, b.sx - 1 - x)
            dz = min(z, b.sz - 1 - z)
            if dx + dz < 4:
                continue
            rx, rz = abs(x - cx), abs(z - cz)
            r = math.hypot(x - cx, z - cz)
            if rx == 0 or rz == 0:
                b.set(x, fy, z, OB_RUNE if (rx + rz) % 3 == 0 else OB_MONO)
            elif rx <= 1 or rz <= 1:
                b.set(x, fy, z, OB_GRATE if 4 <= max(rx, rz) <= 7 else OB_BRICK)
            elif 4.0 <= r <= 6.8:
                # Sunken molten-latex caldera ring
                b.set(x, fy - 1, z, OB_VEIN)
                b.set(x, fy, z, MOLTEN, {"level": "0"})
            elif r < 4.0:
                b.set(x, fy, z, OB_RUNE if r <= 2.2 else OB_MONO)
            else:
                b.set(x, fy, z, OB_BRICK if (x + z) % 2 == 0 else OB_MONO)

    # Outer octagonal fortress curtain walls y=7..31 (tapered jagged silhouette)
    for y in range(fy + 1, 32):
        # Taper slightly above y=23
        inset = 0 if y < 23 else (1 if y < 28 else 2)
        for z in range(inset, b.sz - inset):
            for x in range(inset, b.sx - inset):
                dx = min(x - inset, b.sx - 1 - inset - x)
                dz = min(z - inset, b.sz - 1 - inset - z)
                if dx + dz < 4:
                    continue
                on_edge = (dx == 0 or dz == 0 or dx + dz == 4)
                if on_edge:
                    is_corner = (dx == 0 and dz <= 4) or (dz == 0 and dx <= 4)
                    if is_corner and y % 4 == 0:
                        b.set(x, y, z, OB_VEIN)
                    elif y in (14, 22, 27, 31):
                        b.set(x, y, z, OB_GROUT if (x + z) % 2 == 0 else OB_BRICK)
                    else:
                        b.set(x, y, z, OB_BRICK)
                else:
                    b.clear_air(x, y, z)

        # Horizontal cornice ring connecting step-in shelves at y=23 and y=28 so zero floating edges
        if y in (23, 28):
            prev_in = inset - 1
            for z in range(prev_in, b.sz - prev_in):
                for x in range(prev_in, b.sx - prev_in):
                    dx = min(x - prev_in, b.sx - 1 - prev_in - x)
                    dz = min(z - prev_in, b.sz - 1 - prev_in - z)
                    if dx + dz < 4:
                        continue
                    dx2 = min(x - inset, b.sx - 1 - inset - x)
                    dz2 = min(z - inset, b.sz - 1 - inset - z)
                    if dx == 0 or dz == 0 or dx + dz == 4 or dx2 < 0 or dz2 < 0 or dx2 + dz2 < 4:
                        b.set(x, y - 1, z, OB_BRICK)
                        if (x + z) % 3 == 0:
                            b.spire(x, y, z, "latexcraft:v3_geo_spire_molten_vein_spike")

    # 8 Monumental interior caldera pillars (y=7..30) supporting mezzanine gallery & vaulted ceiling
    pillar_coords = [
        (cx - 8, cz - 8), (cx + 8, cz - 8), (cx - 8, cz + 8), (cx + 8, cz + 8),
        (cx - 9, cz - 3), (cx - 9, cz + 3), (cx + 9, cz - 3), (cx + 9, cz + 3),
        (cx - 3, cz - 9), (cx + 3, cz - 9), (cx - 3, cz + 9), (cx + 3, cz + 9),
    ]
    for px, pz in pillar_coords:
        b.set(px, fy, pz, OB_MONO)
        b.pillar(px, fy + 1, 30, pz, OB_PILLAR)

    # Mezzanine war-gallery ring at y=16 (open over central caldera)
    for z in range(2, 25):
        for x in range(2, 25):
            dx = min(x, 26 - x)
            dz = min(z, 26 - z)
            if dx + dz < 5:
                continue
            r = math.hypot(x - cx, z - cz)
            if 7.5 <= r <= 11.2:
                b.set(x, 15, z, OB_BRICK)
                b.set(x, 16, z, OB_MONO if (x + z) % 2 == 0 else OB_BRICK)
                if 7.5 <= r <= 8.5 and abs(x - cx) > 2 and abs(z - cz) > 2:
                    b.wall(x, 17, z, OB_WALL)

    # Two grand solid staircases climbing from y=7 to y=17 (NW and SE inner walkways)
    for step in range(10):
        # West-side stair ascending north along x=4..5, z=18..9
        sy = fy + 1 + step
        sz_pos = 18 - step
        for sx_pos in (4, 5):
            b.fill(sx_pos, fy + 1, sz_pos, sx_pos, sy - 1, sz_pos, OB_BRICK)
            b.stair(sx_pos, sy, sz_pos, OB_STAIR, "north", half="bottom")
            b.fill_air(sx_pos, sy + 1, sz_pos, sx_pos, sy + 3, sz_pos)
        # East-side stair ascending south along x=21..22, z=8..17
        sz_pos2 = 8 + step
        for sx_pos in (21, 22):
            b.fill(sx_pos, fy + 1, sz_pos2, sx_pos, sy - 1, sz_pos2, OB_BRICK)
            b.stair(sx_pos, sy, sz_pos2, OB_STAIR, "south", half="bottom")
            b.fill_air(sx_pos, sy + 1, sz_pos2, sx_pos, sy + 3, sz_pos2)

    # Roof deck at y=31 supporting the Upper Spire Crown (21x28x21 centered at 13,13 -> x=3..23, z=3..23)
    for z in range(2, 25):
        for x in range(2, 25):
            dx = min(x - 2, 24 - x)
            dz = min(z - 2, 24 - z)
            if dx + dz < 4:
                continue
            r = math.hypot(x - cx, z - cz)
            if r >= 4.2:
                b.set(x, 30, z, OB_BRICK)
                b.set(x, 31, z, OB_MONO if (x + z) % 2 == 0 else OB_BRICK)
            else:
                # Open central oculus shaft rising into the upper spire crown
                b.clear_air(x, 30, z)
                b.clear_air(x, 31, z)

    # Central Obsidian Dais at (cx, fy+1, cz) with molten crucible & ritual braziers
    for dz in range(-2, 3):
        for dx in range(-2, 3):
            b.set(cx + dx, fy, cz + dz, OB_MONO)
            if abs(dx) <= 1 and abs(dz) <= 1:
                b.set(cx + dx, fy + 1, cz + dz, OB_RUNE if (dx == 0 or dz == 0) else OB_BRICK)
    b.decor(cx, fy + 2, cz, "latexcraft:v3_decor_molten_crucible_vat", "south", "1")
    for sx, sz, face in ((cx - 2, cz - 2, "south"), (cx + 2, cz - 2, "south"),
                         (cx - 2, cz + 2, "north"), (cx + 2, cz + 2, "north")):
        b.decor(sx, fy + 1, sz, "latexcraft:v3_decor_obsidian_brazier_crimson", face, "1")

    # FOUR CONTINUOUS CASCADING BLACK MOLTEN-LATEX WATERFALLS
    # Aligned at (cx±6, cz) and (cx, cz±6) — directly receives spills from Upper Crown at y=31 down to y=6!
    waterfall_specs = [
        (cx - 6, cz, -1, 0),
        (cx + 6, cz, 1, 0),
        (cx, cz - 6, 0, -1),
        (cx, cz + 6, 0, 1),
    ]
    for wx, wz, ox, oz in waterfall_specs:
        # Enclosed vertical volcanic basalt chute backing + flanking ribs on y=17..31 (recessed facing inward!)
        # Open to interior above mezzanine so players see 4 roaring molten cascades pouring down into caldera ring!
        for y in range(fy + 1, 32):
            # Back wall behind cascade (1 block outward)
            b.set(wx + ox, y, wz + oz, OB_VEIN if y % 3 == 0 else OB_BRICK)
            # Side guide ribs on upper section (y=17..31)
            if y >= 17:
                b.set(wx + oz, y, wz + ox, OB_PILLAR, {"axis": "y"})
                b.set(wx - oz, y, wz - ox, OB_PILLAR, {"axis": "y"})
            # Falling molten-latex cascade column (level=8 falling stream -> connects straight to crown y=32!)
            b.set(wx, y, wz, MOLTEN, {"level": "8"})
        # Catchment basin at y=5..6 right under waterfall
        for dz in range(-1, 2):
            for dx in range(-1, 2):
                bx, bz = wx + dx, wz + dz
                if abs(bx - cx) > 1 and abs(bz - cz) > 1:
                    b.set(bx, fy - 1, bz, OB_VEIN)
                    b.set(bx, fy, bz, MOLTEN, {"level": "0"})
        # Keep the waterfall cell itself molten source at y=6
        b.set(wx, fy - 1, wz, OB_VEIN)
        b.set(wx, fy, wz, MOLTEN, {"level": "0"})

    # Hanging censers & molten wall sconces around atrium & mezzanine
    for dx, dz in ((-5, -5), (5, -5), (-5, 5), (5, 5)):
        b.pillar(cx + dx, 27, 30, cz + dz, "minecraft:iron_chain")
        b.decor(cx + dx, 26, cz + dz, "latexcraft:v3_decor_chain_censer", "south", "1")
    for wx, wz, f in ((2, 10, "east"), (2, 16, "east"), (24, 10, "west"), (24, 16, "west"),
                      (10, 2, "south"), (16, 2, "south"), (10, 24, "north"), (16, 24, "north")):
        # Verify solid wall behind sconce
        bx, by, bz = wx + DIR_DELTA[OPPOSITE_DIR[f]][0], 10, wz + DIR_DELTA[OPPOSITE_DIR[f]][2]
        if b._is_full_solid(bx, by, bz):
            b.decor(wx, 10, wz, "latexcraft:v3_decor_wall_sconce_molten", f, "1")
        if b._is_full_solid(bx, 19, bz):
            b.decor(wx, 19, wz, "latexcraft:v3_decor_wall_sconce_molten", f, "1")

    # 2 Vaulted Atrium Armory Chests + 2 Spawners on mezzanine & lower floor
    b.set(7, fy, 7, OB_MONO)
    b.chest(7, fy + 1, 7, "east", LOOT_CITADEL_ARMORY)
    b.set(19, fy, 19, OB_MONO)
    b.chest(19, fy + 1, 19, "west", LOOT_CITADEL_ARMORY)
    b.spawner(7, 17, 19, "latexcraft:spire_sentinel", spawn_count=1, max_nearby=3)
    b.spawner(19, 17, 7, "latexcraft:vulcanized_juggernaut", spawn_count=1, max_nearby=2)

    # 4 Outward Cardinal Bridge Portals (N/S/E/W at y=6 floor, Jigsaw at y=7)
    arm_pools = {
        "south": f"{MOD_ID}:{S_CITADEL}_bridge_south",
        "north": f"{MOD_ID}:{S_CITADEL}_bridge_north",
        "west": f"{MOD_ID}:{S_CITADEL}_bridge_west",
        "east": f"{MOD_ID}:{S_CITADEL}_bridge_east",
    }
    for edge, pool in arm_pools.items():
        _carve_arch_portal(
            b, edge, cx, fy,
            frame_block=OB_BRICK, pillar_block=OB_PILLAR, floor_block=OB_MONO,
            stair_block=OB_STAIR, slab_block=OB_SLAB, keystone_block=OB_RUNE, skirt_block=OB_ROCK,
            connector_name=CIT_PORTAL, incoming=False, pool=pool, priority=10,
        )

    # Continuous Spire Ascent Ladder Shaft climbing from Mezzanine (y=17) straight up into Crown (y=32..42)!
    # Backing obsidian spine at (10, 6..31, 8), mezzanine access bridge at y=16, ladder at (10, 17..31, 9)
    b.fill(8, 16, 8, 11, 16, 10, OB_MONO)
    b.fill(8, 15, 8, 11, 15, 10, OB_BRICK)
    b.fill(10, fy, 8, 10, 31, 8, OB_BRICK)
    for y in range(17, 32):
        b.set(10, y, 9, "minecraft:ladder", {"facing": "south", "waterlogged": "false"})
        if y < 30:
            b.clear_air(10, y, 10)

    # Vertical Upward Jigsaw Connector at (cx, 31, cz) -> connects to Spire Crown (21x28x21)
    # Place bridge keystone cross at y=31 supporting the Jigsaw cleanly without blocking vertical view
    b.set(cx - 1, 31, cz, OB_RUNE)
    b.set(cx + 1, 31, cz, OB_RUNE)
    b.set(cx, 31, cz - 1, OB_RUNE)
    b.set(cx, 31, cz + 1, OB_RUNE)
    # Connect those 4 rim blocks out to the y=31 roof deck via 4 diagonal ribs
    for dx in (-4, -3, -2, 2, 3, 4):
        b.set(cx + dx, 31, cz, OB_BRICK)
    for dz in (-4, -3, -2, 2, 3, 4):
        b.set(cx, 31, cz + dz, OB_BRICK)
    b.jigsaw(
        cx, 31, cz, "up_north",
        name="minecraft:empty", target=CIT_CROWN_PORTAL,
        pool=f"{MOD_ID}:{S_CITADEL}_crown",
        final_state="minecraft:air", joint="aligned",
        selection_priority=20, placement_priority=20,
    )
    return b


def build_citadel_crown() -> PieceBuilder:
    """21x28x21 Soaring Jagged Volcanic Spire Crown & Molten-Latex Waterfall Reservoir (assembled Y=32..59!)."""
    b = PieceBuilder(f"{S_CITADEL}_crown", 21, 28, 21)
    cx, cz = 10, 10

    # Base structural ring y=0..1 matching core roof deck (plus cross-beams connecting to center Jigsaw)
    for z in range(b.sz):
        for x in range(b.sx):
            r = math.hypot(x - cx, z - cz)
            if 3.2 <= r <= 9.6:
                b.set(x, 0, z, OB_BRICK if (x + z) % 2 == 0 else OB_MONO)
            elif r < 3.2 and (x == cx or z == cz):
                b.set(x, 0, z, OB_RUNE)

    # Tapered octagonal obsidian spire body (y=1..22) narrowing upward to jagged volcanic needles (y=23..27)
    for y in range(1, 23):
        outer_r = 9.4 - (y * 0.25)
        inner_r = max(2.2, outer_r - 1.6)
        for z in range(b.sz):
            for x in range(b.sx):
                r = math.hypot(x - cx, z - cz)
                if inner_r <= r <= outer_r:
                    blk = OB_VEIN if y in (5, 11, 17, 21) else (OB_GROUT if (x + y + z) % 7 == 0 else OB_BRICK)
                    b.set(x, y, z, blk)
                elif r < inner_r:
                    b.clear_air(x, y, z)

    # Observation floor at y=10 with central conduit obelisk, crimson braziers & sky-spire chest
    for z in range(3, 18):
        for x in range(3, 18):
            r = math.hypot(x - cx, z - cz)
            if r <= 6.2:
                b.set(x, 10, z, OB_RUNE if r <= 2.2 else OB_MONO)
    b.decor(cx, 11, cz, "latexcraft:v3_decor_conduit_obelisk", "south", "2")
    b.chest(cx - 3, 11, cz, "east", LOOT_CITADEL_TREASURY)
    b.chest(cx + 3, 11, cz, "west", LOOT_CITADEL_TREASURY)
    for dx, dz in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        b.decor(cx + dx, 11, cz + dz, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", "1")

    # 4 Elevated Molten-Latex Waterfall Spillway Reservoirs at (cx±6, cz) & (cx, cz±6), y=18 -> cascading down to y=0!
    for ox, oz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        wx, wz = cx + ox * 6, cz + oz * 6
        # Spillway stone cradle & glowing source basin at y=17..19
        for dy in range(16, 20):
            for lat in (-1, 0, 1):
                bx = wx + oz * lat
                bz = wz + ox * lat
                if dy == 16:
                    b.set(bx, dy, bz, OB_BRICK)
                elif lat != 0:
                    b.set(bx, dy, bz, OB_PILLAR, {"axis": "y"})
            b.set(wx + ox, dy, wz + oz, OB_VEIN)
        # Source molten-latex pool perched at y=18 pouring straight down the recessed chute y=0..17!
        b.set(wx, 18, wz, MOLTEN, {"level": "0"})
        for y in range(0, 18):
            b.set(wx + ox, y, wz + oz, OB_VEIN if y % 3 == 0 else OB_BRICK)
            b.set(wx + oz, y, wz + ox, OB_BRICK)
            b.set(wx - oz, y, wz - ox, OB_BRICK)
            b.set(wx, y, wz, MOLTEN, {"level": "8"})

    # 8 Jagged Volcanic Buttress Fins & Emissive Crown Needles (y=20..27 -> reaches Y=59!)
    for ox, oz in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        dist = 4 if (ox == 0 or oz == 0) else 3
        fx, fz = cx + ox * dist, cz + oz * dist
        top_y = 24 if (ox == 0 or oz == 0) else 22
        b.fill(fx, 18, fz, fx, top_y, fz, OB_BRICK)
        b.spire(fx, top_y + 1, fz, "latexcraft:v3_geo_spire_vulcanized_shaft")
        b.spire(fx, top_y + 2, fz, "latexcraft:v3_geo_spire_emissive_obsidian_needle")

    # Central Apex Spire Crown (y=21..27)
    for z in range(cx - 2, cx + 3):
        for x in range(cx - 2, cx + 3):
            if abs(x - cx) + abs(z - cz) <= 2:
                b.set(x, 21, z, OB_RUNE if (x == cx or z == cz) else OB_VEIN)
    b.fill(cx - 1, 22, cz - 1, cx + 1, 23, cz + 1, OB_BRICK)
    b.set(cx, 24, cz, OB_VEIN)
    b.spire(cx, 25, cz, "latexcraft:v3_geo_spire_emissive_vein_shaft")
    b.spire(cx, 26, cz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
    b.spire(cx, 27, cz, "latexcraft:v3_geo_spire_emissive_obsidian_needle")

    # Continuous Ladder Shaft arriving from Citadel Core (10, 31, 9) -> Crown (7, 0..10, 6) onto Observation Deck!
    b.fill(7, 0, 5, 7, 10, 5, OB_BRICK)
    for y in range(0, 11):
        b.set(7, y, 6, "minecraft:ladder", {"facing": "south", "waterlogged": "false"})
    b.clear_air(7, 11, 6)
    b.clear_air(7, 12, 6)
    b.set(7, 10, 7, OB_MONO)
    b.clear_air(7, 11, 7)
    b.clear_air(7, 12, 7)

    # Incoming Downward Jigsaw at (cx, 0, cz) matching Core's (13, 31, 13) up_north
    b.jigsaw(
        cx, 0, cz, "down_north",
        name=CIT_CROWN_PORTAL, target="minecraft:empty", pool="minecraft:empty",
        final_state="minecraft:air", joint="aligned",
    )
    return b


def build_citadel_bridge(arm_suffix: str, target_pool: str, *, style: int) -> PieceBuilder:
    """13x20x11 Arched Volcanic Viaduct Bridge spanning molten chasms (incoming north, outgoing south)."""
    b = PieceBuilder(f"{S_CITADEL}_bridge_{arm_suffix}", 13, 20, 11)
    mx = 6
    fy = 6

    # Deep volcanic bridge piers at z=0..2 and z=8..10 (leaving a dramatic molten chasm arch in z=3..7!)
    for z in (0, 1, 2, 8, 9, 10):
        for x in range(2, 11):
            for y in range(0, fy):
                b.set(x, y, z, OB_ROCK if y <= 2 else OB_BRICK)

    # Central chasm floor at y=0..1 filled with glowing molten-latex trough (connects piers at y=0 -> 0 floating!)
    for z in range(3, 8):
        for x in range(2, 11):
            b.set(x, 0, z, OB_ROCK)
            b.set(x, 1, z, OB_VEIN if (x in (2, 10)) else OB_BRICK)
            if 3 <= x <= 9:
                b.set(x, 2, z, MOLTEN, {"level": "0"})
            else:
                b.set(x, 2, z, OB_BRICK)

    # Under-bridge stone arch ribs spanning z=2..8 at y=3..5
    for x in (2, 3, 6, 9, 10):
        for z in range(2, 9):
            arch_y = 5 if 4 <= z <= 6 else (4 if z in (3, 7) else 3)
            for y in range(arch_y, fy):
                b.set(x, y, z, OB_BRICK)

    # Main bridge deck at y=6
    for z in range(b.sz):
        for x in range(2, 11):
            if x in (2, 10):
                b.set(x, fy, z, OB_BRICK)
            elif x in (3, 9):
                b.set(x, fy, z, OB_MONO)
            elif x == mx:
                b.set(x, fy, z, OB_RUNE if z % 2 == 0 else OB_MONO)
            else:
                b.set(x, fy, z, OB_GRATE if (style % 2 == 0 and 2 <= z <= 8) else OB_MONO)

    # Open walkable bridge air y=7..13, crenellated obsidian parapets, arched overhead flying ribs
    for z in range(b.sz):
        for x in range(3, 10):
            for y in range(fy + 1, 14):
                b.clear_air(x, y, z)
        for x in (2, 10):
            b.wall(x, fy + 1, z, OB_WALL)
            if z in (1, 5, 9):
                b.pillar(x, fy + 1, 14, z, OB_PILLAR)
                b.set(x, 15, z, OB_VEIN)
                b.spire(x, 16, z, "latexcraft:v3_geo_spire_molten_vein_spike")
                # Overhead Gothic arch rib at z=1, 5, 9 (6-neighbor stepped shoulders!)
                for ax in range(3, 10):
                    ay_lo = 14 if ax in (3, 4, 8, 9) else 15
                    ay_hi = 14 if ax in (3, 9) else (15 if ax in (4, 8) else 16)
                    for ay in range(ay_lo, ay_hi + 1):
                        b.set(ax, ay, z, OB_GROUT if ax == mx else OB_BRICK)
                b.decor(mx, 14, z, "latexcraft:v3_decor_chain_censer", "south", "1")
            elif z in (3, 7):
                b.set(x, fy + 1, z, OB_MONO)
                b.decor(x, fy + 2, z, "latexcraft:v3_decor_obsidian_brazier_crimson", "east" if x == 2 else "west", "1")

    # Incoming portal on North (connects to Core) & Outgoing portal on South (connects to Bastion)
    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=OB_BRICK, pillar_block=OB_PILLAR, floor_block=OB_MONO,
        stair_block=OB_STAIR, slab_block=OB_SLAB, keystone_block=OB_RUNE, skirt_block=OB_ROCK,
        connector_name=CIT_PORTAL, incoming=True,
    )
    _carve_arch_portal(
        b, "south", mx, fy,
        frame_block=OB_BRICK, pillar_block=OB_PILLAR, floor_block=OB_MONO,
        stair_block=OB_STAIR, slab_block=OB_SLAB, keystone_block=OB_RUNE, skirt_block=OB_ROCK,
        connector_name=CIT_PORTAL, incoming=False, pool=target_pool, priority=5,
    )
    return b


def build_citadel_gatehouse() -> PieceBuilder:
    """19x28x15 Grand Volcanic Bastion Gatehouse (incoming north from south bridge, open south grand stair entry)."""
    b = PieceBuilder(f"{S_CITADEL}_south_gatehouse", 19, 28, 15)
    mx = 9
    fy = 6
    _citadel_foundation(b, fy, oct_cut=2)

    # Gatehouse floor y=6
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 2:
                continue
            b.set(x, fy, z, OB_RUNE if abs(x - mx) <= 1 and z <= 10 else OB_MONO)

    # Twin Flanking Fang Towers (x=1..5 and x=13..17, z=2..12, y=7..27) + Central Gate Arch (x=6..12, y=7..17)
    for tx0 in (1, 13):
        for y in range(fy + 1, 22):
            for z in range(2, 13):
                for x in range(tx0, tx0 + 5):
                    on_edge = x in (tx0, tx0 + 4) or z in (2, 12)
                    if on_edge:
                        b.set(x, y, z, OB_VEIN if y in (12, 18, 21) else OB_BRICK)
                    else:
                        b.clear_air(x, y, z)
        # Crenellated tower roof y=22 + jagged obsidian spires reaching y=27
        b.fill(tx0, 22, 2, tx0 + 4, 22, 12, OB_MONO)
        for sx, sz in ((tx0, 2), (tx0 + 4, 2), (tx0, 12), (tx0 + 4, 12)):
            b.pillar(sx, 23, 25, sz, OB_PILLAR)
            b.spire(sx, 26, sz, "latexcraft:v3_geo_spire_emissive_obsidian_needle")
        b.decor(tx0 + 2, 23, 7, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", "1")
        # Ground doorway from central hall into each tower guardroom
        door_x = tx0 + 4 if tx0 == 1 else tx0
        for y in range(fy + 1, fy + 4):
            for z in (6, 7, 8):
                b.clear_air(door_x, y, z)

    # Central Gatehouse Hallway (x=6..12, z=0..11, y=7..16)
    for y in range(fy + 1, 17):
        for z in range(0, 12):
            for x in range(6, 13):
                if y == 16:
                    b.set(x, y, z, OB_BRICK)
                elif y == 15 and z in (0, 11):
                    b.set(x, y, z, OB_GROUT)
                else:
                    b.clear_air(x, y, z)
    # Battlement walkway across top of gatehouse at y=17
    for x in range(6, 13):
        b.wall(x, 17, 11, OB_WALL)
        b.wall(x, 17, 0, OB_WALL)
    b.decor(mx, 17, 6, "latexcraft:v3_decor_illuminated_waystone", "south", "2")

    # South Grand Entry Plaza & wide entrance stair apron (z=12..14)
    for z in range(12, 15):
        for x in range(6, 13):
            b.set(x, fy, z, OB_MONO)
            b.fill_air(x, fy + 1, z, x, 14, z)
    b.decor(6, fy + 1, 13, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", "1")
    b.decor(12, fy + 1, 13, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", "1")
    b.decor(mx, 15, 6, "latexcraft:v3_decor_suspended_cage_lantern", "south", "1")

    # Armory chests & guard spawner inside twin guardrooms
    b.chest(2, fy + 1, 7, "east", LOOT_CITADEL_ARMORY)
    b.chest(16, fy + 1, 7, "west", LOOT_CITADEL_ARMORY)
    b.spawner(3, fy + 1, 4, "latexcraft:obsidian_gargoyle_stalker", spawn_count=1, max_nearby=3)

    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=OB_BRICK, pillar_block=OB_PILLAR, floor_block=OB_MONO,
        stair_block=OB_STAIR, slab_block=OB_SLAB, keystone_block=OB_RUNE, skirt_block=OB_ROCK,
        connector_name=CIT_PORTAL, incoming=True,
    )
    return b


def build_citadel_treasury() -> PieceBuilder:
    """19x30x17 Vaulted Obsidian-Latex Treasury Bastion (incoming north -> connects to north bridge)."""
    b = PieceBuilder(f"{S_CITADEL}_north_treasury", 19, 30, 17)
    mx, mz = 9, 8
    fy = 6
    _citadel_foundation(b, fy, oct_cut=3)

    # Ornate rune-inlaid treasury floor at y=6
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 3:
                continue
            r = math.hypot(x - mx, z - mz)
            b.set(x, fy, z, OB_RUNE if (r <= 3.2 or abs(x - mx) <= 1) else OB_MONO)

    # High vaulted treasury hall walls y=7..21 + stepped pyramid spire dome y=22..29
    for y in range(fy + 1, 22):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if dx + dz < 3:
                    continue
                if dx == 0 or dz == 0 or dx + dz == 3:
                    b.set(x, y, z, OB_VEIN if y in (11, 16, 20) else OB_BRICK)
                else:
                    b.clear_air(x, y, z)

    # Vaulted tiered roof dome y=21..26 + crowning spire needles y=27..29 (solid 6-neighbor stepped shell!)
    for step in range(6):
        y = 21 + step
        for z in range(step, b.sz - step):
            for x in range(step, b.sx - step):
                dx = min(x - step, b.sx - 1 - step - x)
                dz = min(z - step, b.sz - 1 - step - z)
                if dx + dz < 3 and step == 0:
                    continue
                if dx + dz < 2 and step > 0:
                    continue
                is_shell = (step == 5 or dx <= 1 or dz <= 1 or dx + dz <= 3)
                if is_shell:
                    b.set(x, y, z, OB_GROUT if step % 2 == 0 else OB_BRICK)
                else:
                    b.clear_air(x, y, z)
    b.spire(mx, 27, mz, "latexcraft:v3_geo_spire_emissive_vein_shaft")
    b.spire(mx, 28, mz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
    b.spire(mx, 29, mz, "latexcraft:v3_geo_spire_emissive_obsidian_needle")

    # Twin recessed molten-latex waterfalls inside the rear treasury apse (z=14, x=5 & x=13)
    for wx in (5, 13):
        for y in range(fy + 1, 19):
            b.set(wx, y, 15, OB_VEIN)
            b.set(wx - 1, y, 14, OB_PILLAR, {"axis": "y"})
            b.set(wx + 1, y, 14, OB_PILLAR, {"axis": "y"})
            b.set(wx, y, 14, MOLTEN, {"level": "0" if y == 18 else "8"})
        b.set(wx, fy - 1, 14, OB_VEIN)
        b.set(wx, fy, 14, MOLTEN, {"level": "0"})
        b.set(wx, fy, 13, OB_BRICK)

    # Central Sovereign Relic Dais + 4 Treasury Chests + Lockboxes + Trophy Plinth + Spawner
    for dz in range(-2, 3):
        for dx in range(-2, 3):
            b.set(mx + dx, fy + 1, mz + dz, OB_RUNE if (dx == 0 and dz == 0) else OB_BRICK)
    b.decor(mx, fy + 2, mz, "latexcraft:v3_decor_boss_trophy_plinth", "north", "2")
    b.chest(mx - 2, fy + 2, mz - 1, "east", LOOT_CITADEL_TREASURY)
    b.chest(mx + 2, fy + 2, mz - 1, "west", LOOT_CITADEL_TREASURY)
    b.chest(mx - 2, fy + 2, mz + 1, "east", LOOT_CITADEL_TREASURY)
    b.chest(mx + 2, fy + 2, mz + 1, "west", LOOT_CITADEL_TREASURY)
    b.decor(mx - 5, fy + 1, mz, "latexcraft:v3_decor_cracked_vault_lockbox", "east", "1")
    b.decor(mx + 5, fy + 1, mz, "latexcraft:v3_decor_cracked_vault_lockbox", "west", "1")
    b.decor(mx - 4, fy + 1, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", "1")
    b.decor(mx + 4, fy + 1, 4, "latexcraft:v3_decor_obsidian_brazier_crimson", "south", "1")
    b.pillar(mx, 22, 25, mz, "minecraft:iron_chain")
    b.decor(mx, 21, mz, "latexcraft:v3_decor_bone_rubber_chandelier", "north", "1")
    b.spawner(mx, fy + 1, 4, "latexcraft:vulcanized_juggernaut", spawn_count=1, max_nearby=2)

    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=OB_BRICK, pillar_block=OB_PILLAR, floor_block=OB_MONO,
        stair_block=OB_STAIR, slab_block=OB_SLAB, keystone_block=OB_RUNE, skirt_block=OB_ROCK,
        connector_name=CIT_PORTAL, incoming=True,
    )
    return b


def build_citadel_wing_spire(name_suffix: str, *, is_foundry: bool) -> PieceBuilder:
    """15x32x15 Towering Outer Volcanic Spire (West Molten Foundry Spire / East Emissive Watch Belfry)."""
    b = PieceBuilder(f"{S_CITADEL}_{name_suffix}", 15, 32, 15)
    mx, mz = 7, 7
    fy = 6
    _citadel_foundation(b, fy, oct_cut=2)

    # Floor at y=6
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 2:
                continue
            b.set(x, fy, z, OB_RUNE if abs(x - mx) <= 1 and abs(z - mz) <= 1 else OB_MONO)

    # Tapered spire tower body y=7..25
    for y in range(fy + 1, 26):
        inset = 0 if y < 18 else 1
        for z in range(inset, b.sz - inset):
            for x in range(inset, b.sx - inset):
                dx = min(x - inset, b.sx - 1 - inset - x)
                dz = min(z - inset, b.sz - 1 - inset - z)
                if dx + dz < 2:
                    continue
                if dx == 0 or dz == 0 or dx + dz == 2:
                    b.set(x, y, z, OB_VEIN if y in (12, 17, 22) else OB_BRICK)
                else:
                    b.clear_air(x, y, z)
        if y == 18:
            for z in range(b.sz):
                for x in range(b.sx):
                    if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) >= 2 and (
                        x in (0, b.sx - 1) or z in (0, b.sz - 1) or min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) == 2
                    ):
                        b.set(x, 17, z, OB_BRICK)
                        if (x + z) % 3 == 0:
                            b.spire(x, 18, z, "latexcraft:v3_geo_spire_twisted_basalt_fang")

    # Crenellated spire summit & needle crown y=25..31
    for z in range(1, 14):
        for x in range(1, 14):
            if min(x - 1, 13 - x) + min(z - 1, 13 - z) >= 2:
                b.set(x, 25, z, OB_MONO)
    for sx, sz in ((3, 3), (11, 3), (3, 11), (11, 11)):
        b.pillar(sx, 26, 28, sz, OB_PILLAR)
        b.spire(sx, 29, sz, "latexcraft:v3_geo_spire_emissive_obsidian_needle")
    b.fill(mx - 1, 26, mz - 1, mx + 1, 27, mz + 1, OB_VEIN)
    b.spire(mx, 28, mz, "latexcraft:v3_geo_spire_vulcanized_shaft")
    b.spire(mx, 29, mz, "latexcraft:v3_geo_spire_emissive_vein_shaft")
    b.spire(mx, 30, mz, "latexcraft:v3_geo_spire_crystal_crowned_pinnacle")
    b.spire(mx, 31, mz, "latexcraft:v3_geo_spire_emissive_obsidian_needle")

    # Interior themed furnishing
    if is_foundry:
        # Molten Foundry Spire: live V3 machines + side molten waterfall + vulcanite crystals
        b.machine(3, fy + 1, 7, "latexcraft:molten_latex_foundry", "east")
        b.machine(11, fy + 1, 7, "latexcraft:industrial_vulcanizer", "west")
        b.decor(mx, fy + 1, mz, "latexcraft:v3_decor_molten_crucible_vat", "north", "1")
        # Rear molten waterfall chute inside foundry at z=12..13
        for y in range(fy + 1, 21):
            b.set(mx, y, 13, OB_VEIN)
            b.set(mx - 1, y, 12, OB_PILLAR, {"axis": "y"})
            b.set(mx + 1, y, 12, OB_PILLAR, {"axis": "y"})
            b.set(mx, y, 12, MOLTEN, {"level": "0" if y == 20 else "8"})
        b.set(mx, fy - 1, 12, OB_VEIN)
        b.set(mx, fy, 12, MOLTEN, {"level": "0"})
        b.set(3, fy + 1, 11, "latexcraft:v3_geo_gem_vulcanite_budding_core")
        b.gem_cluster(3, fy + 2, 11, "latexcraft:v3_geo_gem_vulcanite_cluster_large", "up")
        b.set(11, fy + 1, 11, "latexcraft:v3_geo_gem_cinnabar_budding_core")
        b.gem_cluster(11, fy + 2, 11, "latexcraft:v3_geo_gem_cinnabar_cluster_large", "up")
        b.chest(3, fy + 1, 4, "east", LOOT_CITADEL_ARMORY)
        b.chest(11, fy + 1, 4, "west", LOOT_CITADEL_TREASURY)
        b.spawner(mx, fy + 1, 4, "latexcraft:abyssal_magma_salamander", spawn_count=1, max_nearby=3)
    else:
        # Emissive Watch Belfry: resonance bell, seal monolith, hanging cage lantern, armory chests
        b.decor(mx, fy + 1, mz, "latexcraft:v3_decor_ancient_seal_monolith", "north", "2")
        b.decor(mx - 3, fy + 1, mz + 3, "latexcraft:v3_decor_crystal_resonance_bell", "north", "2")
        b.decor(mx + 3, fy + 1, mz + 3, "latexcraft:v3_decor_obsidian_brazier_crimson", "north", "1")
        b.decor(mx - 3, fy + 1, mz - 3, "latexcraft:v3_decor_obsidian_brazier_black", "south", "1")
        b.decor(mx + 3, fy + 1, mz - 3, "latexcraft:v3_decor_obsidian_brazier_black", "south", "1")
        b.pillar(mx, 21, 24, mz, "minecraft:iron_chain")
        b.decor(mx, 20, mz, "latexcraft:v3_decor_suspended_cage_lantern", "north", "1")
        b.chest(3, fy + 1, 7, "east", LOOT_CITADEL_ARMORY)
        b.chest(11, fy + 1, 7, "west", LOOT_CITADEL_TREASURY)
        b.spawner(mx, fy + 1, 11, "latexcraft:crimson_tendril_weaver", spawn_count=1, max_nearby=3)

    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=OB_BRICK, pillar_block=OB_PILLAR, floor_block=OB_MONO,
        stair_block=OB_STAIR, slab_block=OB_SLAB, keystone_block=OB_RUNE, skirt_block=OB_ROCK,
        connector_name=CIT_PORTAL, incoming=True,
    )
    return b


# ===========================================================================
# LANDMARK 2: v3_str_col_mega_abyssal_temple (81 x 31 x 81, 9 pieces, fluid-logged!)
# ===========================================================================

AB_BRICK = "latexcraft:v3_struct_sunken_phosphor_bricks"
AB_STAIR = "latexcraft:v3_struct_sunken_phosphor_stairs"
AB_SLAB = "latexcraft:v3_struct_sunken_phosphor_slab"
AB_WALL = "latexcraft:v3_struct_sunken_phosphor_wall"
AB_CORAL = "latexcraft:v3_struct_coral_veined_masonry"
AB_OPAL = "latexcraft:v3_struct_opalescent_tile"
AB_GLASS = "latexcraft:v3_struct_abyssal_dome_glass"
AB_MOSAIC = "latexcraft:v3_struct_luminous_mosaic_floor"
AB_PILLAR = "latexcraft:v3_struct_abyssal_sanctuary_pillar"
AB_STONE = "latexcraft:v3_geo_rock_abyssal_stone"
GOO_FLUID = "latexcraft:liquid_goo_block"
AB_PORTAL = f"{MOD_ID}:abyssal_dome_tunnel"


def _carve_abyssal_tunnel_portal(
    b: PieceBuilder,
    edge: str,
    mid: int,
    floor_y: int,
    *,
    incoming: bool,
    pool: str = "minecraft:empty",
    priority: int = 0,
) -> None:
    """Watertight 5-wide x 5-tall pressurized glass-and-phosphor tunnel portal (zero air leaks!)."""
    # Deep seabed foundation skirt y=0..floor_y-1, solid mosaic floor at floor_y
    for lat in range(-3, 4):
        for y in range(0, floor_y):
            b.set(*_edge_pt(b, edge, mid, lat, y), AB_STONE if y <= 2 else AB_BRICK)
        b.set(*_edge_pt(b, edge, mid, lat, floor_y), AB_MOSAIC if abs(lat) <= 1 else AB_BRICK)

    # Full-block watertight surround at lat=±3 (y=floor_y+1..floor_y+6) and dome roof at y=floor_y+5..6
    for lat in (-3, 3):
        for y in range(floor_y + 1, floor_y + 6):
            b.set(*_edge_pt(b, edge, mid, lat, y), AB_PILLAR, {"axis": "y"})
    for lat in (-2, 2):
        b.set(*_edge_pt(b, edge, mid, lat, floor_y + 5), AB_CORAL)
        b.set(*_edge_pt(b, edge, mid, lat, floor_y + 6), AB_BRICK)
    for lat in (-1, 0, 1):
        b.set(*_edge_pt(b, edge, mid, lat, floor_y + 5), AB_GLASS)
        b.set(*_edge_pt(b, edge, mid, lat, floor_y + 6), AB_GLASS)
    for lat in (-2, -1, 0, 1, 2):
        for y in range(floor_y + 1, floor_y + 5):
            b.clear_air(*_edge_pt(b, edge, mid, lat, y))

    # Jigsaw at (edge, floor_y + 1, mid)
    jx, jy, jz = _edge_pt(b, edge, mid, 0, floor_y + 1)
    if incoming:
        b.jigsaw(
            jx, jy, jz, f"{edge}_up",
            name=AB_PORTAL, target="minecraft:empty", pool="minecraft:empty",
            final_state="minecraft:air",
        )
    else:
        b.jigsaw(
            jx, jy, jz, f"{edge}_up",
            name="minecraft:empty", target=AB_PORTAL, pool=pool,
            final_state="minecraft:air", selection_priority=priority, placement_priority=priority,
        )


def _abyssal_seabed_plinth(b: PieceBuilder, fy: int = 6, *, oct_cut: int = 3) -> None:
    """Deep seabed anti-floating foundation plinth y=0..fy-1 + solid outer terrace at y=fy (exterior above y=fy OMITTED for ocean fluid!)."""
    for y in range(0, fy):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if oct_cut > 0 and dx + dz < oct_cut:
                    continue
                if y <= 2:
                    b.set(x, y, z, AB_STONE)
                elif dx == 0 or dz == 0 or (oct_cut > 0 and dx + dz == oct_cut):
                    b.set(x, y, z, AB_CORAL if y == fy - 1 and (x + z) % 3 == 0 else AB_BRICK)
                else:
                    b.set(x, y, z, AB_BRICK)


def _abyssal_geodesic_dome(
    b: PieceBuilder, cx: int, cz: int, base_y: int, radius: float, *,
    rib_block: str = AB_BRICK, glass_block: str = AB_GLASS,
) -> None:
    """Builds a 100% watertight geodesic hemisphere of v3_struct_abyssal_dome_glass + phosphor masonry ribs."""
    ir = int(math.ceil(radius)) + 1
    max_dy = int(math.ceil(radius))
    # First mark interior air strictly inside radius - 0.85
    for dy in range(1, max_dy + 1):
        y = base_y + dy
        if y >= b.sy:
            break
        for dz in range(-ir, ir + 1):
            for dx in range(-ir, ir + 1):
                x, z = cx + dx, cz + dz
                if not b.in_bounds(x, y, z):
                    continue
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist <= radius - 0.75:
                    b.clear_air(x, y, z)
                elif dist <= radius + 0.45:
                    # Shell block! Solid ribs on cardinal & diagonal meridians + base ring + crown ring
                    is_rib = (dx == 0 or dz == 0 or abs(dx) == abs(dz) or dy <= 2 or dy >= max_dy - 1)
                    b.set(x, y, z, rib_block if is_rib else glass_block)

    # Guarantee zero diagonal air leaks by sealing any omitted neighbor of interior air with dome glass!
    air_cells = [pos for pos, (bid, _, _) in b.grid.items() if bid == "minecraft:air" and pos[1] > base_y]
    for (ax, ay, az) in air_cells:
        for dx, dy, dz in DIR_DELTA.values():
            nx, ny, nz = ax + dx, ay + dy, az + dz
            if b.in_bounds(nx, ny, nz) and (nx, ny, nz) not in b.grid:
                b.set(nx, ny, nz, glass_block)


def build_abyssal_dome_core() -> PieceBuilder:
    """29x31x29 Colossal Sunken Geodesic Dome Core with Submerged Outer Phosphor Colonnade & Reef Garden."""
    b = PieceBuilder(f"{S_ABYSSAL}_dome_core", 29, 31, 29, omit_air_default=True)
    cx, cz = 14, 14
    fy = 6
    _abyssal_seabed_plinth(b, fy, oct_cut=4)

    # Terrace floor at y=6 (interior mosaic floor + outer submerged phosphor promenade)
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 4:
                continue
            r = math.hypot(x - cx, z - cz)
            if r <= 10.2:
                if abs(x - cx) <= 1 or abs(z - cz) <= 1:
                    b.set(x, fy, z, AB_MOSAIC)
                elif 3.2 <= r <= 5.2:
                    # Interior glowing liquid_goo reflection pool ring
                    b.set(x, fy - 1, z, AB_CORAL)
                    b.set(x, fy, z, GOO_FLUID, {"level": "0"})
                elif r < 3.2:
                    b.set(x, fy, z, AB_MOSAIC if r <= 1.8 else AB_OPAL)
                else:
                    b.set(x, fy, z, AB_OPAL if (x + z) % 2 == 0 else AB_BRICK)
            else:
                # Outer submerged seabed promenade
                b.set(x, fy, z, AB_CORAL if (x + z) % 3 == 0 else AB_BRICK)

    # Main Geodesic Dome (radius 10.6 -> interior height up to y=17, plus upper translucent spire cupola y=17..28!)
    # Actually let's make an elongated soaring dome radius=11.0 centered at (14, 6, 14) -> reaches y=18,
    # with vertical cylindrical drum y=7..14 (radius 10.8) + hemisphere y=14..26 -> SOARING 20-block interior vault!!
    for y in range(fy + 1, 15):
        for z in range(2, 27):
            for x in range(2, 27):
                r = math.hypot(x - cx, z - cz)
                if r <= 9.6:
                    b.clear_air(x, y, z)
                elif r <= 10.8:
                    is_rib = (abs(x - cx) <= 1 or abs(z - cz) <= 1 or abs(abs(x - cx) - abs(z - cz)) <= 1 or y in (7, 14))
                    b.set(x, y, z, AB_BRICK if is_rib else AB_GLASS)
    _abyssal_geodesic_dome(b, cx, cz, 14, 10.8, rib_block=AB_CORAL, glass_block=AB_GLASS)

    # Crown beacon lantern perched on exterior dome apex (submerged, fluid-logged!)
    b.set(cx, 25, cz, AB_CORAL)
    b.pillar(cx, 26, 28, cz, AB_PILLAR)
    b.decor(cx, 29, cz, "latexcraft:v3_decor_abyssal_sonar_buoy", "south", "2", latex_fluid="black_latex")

    # 4 Pressurized Glass-Vaulted Entrance Vestibule Stubs extending from dome wall (r=10) out to edges (0 and 28)
    for edge in ("north", "south", "west", "east"):
        dx_e, _, dz_e = DIR_DELTA[edge]
        for step in range(9, 15):
            px_c = cx + dx_e * step
            pz_c = cz + dz_e * step
            for lat in range(-3, 4):
                x = px_c + dz_e * lat
                z = pz_c + dx_e * lat
                b.set(x, fy, z, AB_MOSAIC if abs(lat) <= 1 else AB_BRICK)
                for y in range(fy + 1, fy + 6):
                    if abs(lat) == 3:
                        b.set(x, y, z, AB_PILLAR if step % 3 == 0 else AB_BRICK,
                              {"axis": "y"} if step % 3 == 0 else None)
                    elif y == fy + 5:
                        b.set(x, y, z, AB_CORAL if abs(lat) == 2 else AB_GLASS)
                    else:
                        b.clear_air(x, y, z)
                if abs(lat) <= 2:
                    b.set(x, fy + 6, z, AB_BRICK if abs(lat) == 2 else AB_GLASS)

    # EXTERIOR SUBMERGED PHOSPHOR COLONNADE & BIOLUMINESCENT REEF GARDEN (100% fluid-logged black_latex!)
    colonnade_pillars = [
        (3, 5), (5, 3), (23, 3), (25, 5), (3, 23), (5, 25), (23, 25), (25, 23),
        (2, 9), (9, 2), (19, 2), (26, 9), (2, 19), (9, 26), (19, 26), (26, 19),
    ]
    for px, pz in colonnade_pillars:
        b.set(px, fy, pz, AB_BRICK)
        b.pillar(px, fy + 1, fy + 7, pz, AB_PILLAR)
        b.set(px, fy + 8, pz, AB_CORAL)
        b.decor(px, fy + 9, pz, "latexcraft:v3_decor_jelly_lantern", "south", "1", latex_fluid="black_latex")
    # Fluid-logged underwater sonar buoys, tide-braziers, anchor pillars, neon kelp & glowing sea fans!
    for sx, sz in ((4, 4), (24, 4), (4, 24), (24, 24)):
        b.decor(sx, fy + 1, sz, "latexcraft:v3_decor_tide_brazier", "south", "1", latex_fluid="black_latex")
    for sx, sz in ((2, 7), (7, 2), (21, 2), (26, 7), (2, 21), (7, 26), (21, 26), (26, 21)):
        b.aqua_kelp_column(sx, fy + 1, 5, sz, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    for sx, sz in ((3, 8), (8, 3), (20, 3), (25, 8), (3, 20), (8, 25), (20, 25), (25, 20)):
        b.aqua_flora(sx, fy + 1, sz, "latexcraft:v3_flora_aqua_glowing_coral_branch", latex_fluid="black_latex")
    for sx, sz in ((4, 6), (6, 4), (22, 4), (24, 6), (4, 22), (6, 24), (22, 24), (24, 22)):
        b.aqua_flora(sx, fy + 1, sz, "latexcraft:v3_flora_aqua_abyssal_anemone", latex_fluid="black_latex")

    # INTERIOR GRAND SANCTUARY: 8 Inner Sanctuary Pillars, Central Crystal Resonance Altar, Jelly-Lantern Chandeliers
    for dx, dz in ((-6, -6), (6, -6), (-6, 6), (6, 6)):
        b.set(cx + dx, fy, cz + dz, AB_OPAL)
        b.pillar(cx + dx, fy + 1, 17, cz + dz, AB_PILLAR)
        b.decor(cx + dx, 18, cz + dz, "latexcraft:v3_decor_jelly_lantern", "south", "1", latex_fluid="none")
    # Glowing fluid-logged jelly blooms floating inside the interior liquid_goo reflection pool
    for dx, dz in ((-4, -2), (4, -2), (-4, 2), (4, 2), (-2, -4), (2, -4), (-2, 4), (2, 4)):
        b.set(cx + dx, fy - 1, cz + dz, AB_CORAL)
        b.set(cx + dx, fy, cz + dz, GOO_FLUID, {"level": "0"})
    # Central dry sanctuary dais
    for dz in range(-2, 3):
        for dx in range(-2, 3):
            b.set(cx + dx, fy, cz + dz, AB_MOSAIC)
            if abs(dx) <= 1 and abs(dz) <= 1:
                b.set(cx + dx, fy + 1, cz + dz, AB_OPAL)
    b.decor(cx, fy + 2, cz, "latexcraft:v3_decor_crystal_resonance_bell", "south", "2")
    for dx, dz in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        b.decor(cx + dx, fy + 1, cz + dz, "latexcraft:v3_decor_tide_brazier", "south", "1", latex_fluid="none")
    # Hanging sanctuary lantern chandelier anchored directly beneath geodesic apex (y=25 AB_CORAL)
    b.pillar(cx, 20, 24, cz, "minecraft:iron_chain")
    b.decor(cx, 19, cz, "latexcraft:v3_decor_suspended_cage_lantern", "south", "1")

    # 2 Sanctum Chests + 2 Aquatic Guardian Spawners inside dome
    b.set(cx - 7, fy, cz - 3, AB_OPAL)
    b.chest(cx - 7, fy + 1, cz - 3, "east", LOOT_ABYSSAL_SANCTUM)
    b.set(cx + 7, fy, cz + 3, AB_OPAL)
    b.chest(cx + 7, fy + 1, cz + 3, "west", LOOT_ABYSSAL_SANCTUM)
    b.spawner(cx - 7, fy + 1, cz + 3, "latexcraft:abyssal_kraken_spawn", spawn_count=1, max_nearby=3)
    b.spawner(cx + 7, fy + 1, cz - 3, "latexcraft:coral_mimic_crab", spawn_count=1, max_nearby=3)

    # 4 Outgoing Pressurized Tunnel Portals (N/S/E/W)
    gal_pools = {
        "south": f"{MOD_ID}:{S_ABYSSAL}_gallery_south",
        "north": f"{MOD_ID}:{S_ABYSSAL}_gallery_north",
        "west": f"{MOD_ID}:{S_ABYSSAL}_gallery_west",
        "east": f"{MOD_ID}:{S_ABYSSAL}_gallery_east",
    }
    for edge, pool in gal_pools.items():
        _carve_abyssal_tunnel_portal(b, edge, cx, fy, incoming=False, pool=pool, priority=10)

    return b


def build_abyssal_gallery(arm_suffix: str, target_pool: str) -> PieceBuilder:
    """13x18x11 Pressurized Abyssal Glass Tunnel flanked by Submerged Fluid-Logged Phosphor Colonnades."""
    b = PieceBuilder(f"{S_ABYSSAL}_gallery_{arm_suffix}", 13, 18, 11, omit_air_default=True)
    mx = 6
    fy = 6
    _abyssal_seabed_plinth(b, fy, oct_cut=0)

    # Floor across full width at y=6
    for z in range(b.sz):
        for x in range(b.sx):
            if 4 <= x <= 8:
                b.set(x, fy, z, AB_MOSAIC if x == mx else AB_OPAL)
            else:
                b.set(x, fy, z, AB_CORAL if (x + z) % 3 == 0 else AB_BRICK)

    # Sealed Watertight Pressurized Glass Tunnel (x=3..9, y=7..12)
    for z in range(b.sz):
        is_rib = (z in (0, 3, 7, 10))
        for x in range(3, 10):
            for y in range(fy + 1, fy + 7):
                if x in (3, 9):
                    if y <= fy + 5:
                        b.set(x, y, z, AB_PILLAR if is_rib else AB_GLASS, {"axis": "y"} if is_rib else None)
                elif y == fy + 6:
                    b.set(x, y, z, AB_CORAL if (is_rib or x in (4, 8)) else AB_GLASS)
                elif y == fy + 5 and x in (4, 8):
                    b.set(x, y, z, AB_CORAL if is_rib else AB_GLASS)
                else:
                    b.clear_air(x, y, z)

        # Dry interior jelly-lantern sconces mounted on inner stone ribs
        if z == 5:
            b.set(4, fy + 1, z, AB_OPAL)
            b.decor(4, fy + 2, z, "latexcraft:v3_decor_jelly_lantern", "east", "1", latex_fluid="none")
            b.set(8, fy + 1, z, AB_OPAL)
            b.decor(8, fy + 2, z, "latexcraft:v3_decor_jelly_lantern", "west", "1", latex_fluid="none")

        # Exterior Submerged Phosphor Colonnade Pillars & Fluid-Logged Reef Flora along x=0..1 and x=11..12!
        if z in (1, 5, 9):
            for ox in (0, 12):
                b.pillar(ox, fy + 1, fy + 6, z, AB_PILLAR)
                b.set(ox, fy + 7, z, AB_CORAL)
                b.decor(ox, fy + 8, z, "latexcraft:v3_decor_jelly_lantern", "south", "1", latex_fluid="black_latex")
        elif z in (3, 7):
            b.aqua_kelp_column(1, fy + 1, 5, z, "latexcraft:v3_flora_aqua_phosphor_sea_fan", latex_fluid="black_latex")
            b.aqua_kelp_column(11, fy + 1, 5, z, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
        elif z in (2, 8):
            b.aqua_flora(1, fy + 1, z, "latexcraft:v3_flora_aqua_thermal_tube_worm", latex_fluid="black_latex")
            b.aqua_flora(11, fy + 1, z, "latexcraft:v3_flora_aqua_star_polyp_mat", latex_fluid="black_latex")

    # External overhead phosphor arch ribs connecting colonnade columns over the glass tunnel (6-neighbor stepped!)
    for z in (1, 5, 9):
        for x in range(1, 12):
            ay_lo = 13 if x in (1, 11) else 14
            ay_hi = 14 if x in (1, 2, 10, 11) else 15
            for ay in range(ay_lo, ay_hi + 1):
                b.set(x, ay, z, AB_CORAL if x == mx else AB_BRICK)
        b.decor(mx, 16, z, "latexcraft:v3_decor_abyssal_sonar_buoy", "south", "1", latex_fluid="black_latex")

    _carve_abyssal_tunnel_portal(b, "north", mx, fy, incoming=True)
    _carve_abyssal_tunnel_portal(b, "south", mx, fy, incoming=False, pool=target_pool, priority=5)
    return b


def build_abyssal_south_vestibule() -> PieceBuilder:
    """17x24x13 Grand Submerged Sea-Gate Colonnade & Pressurized Vestibule Airlock Dome."""
    b = PieceBuilder(f"{S_ABYSSAL}_south_vestibule", 17, 24, 13, omit_air_default=True)
    mx = 8
    fy = 6
    _abyssal_seabed_plinth(b, fy, oct_cut=2)

    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 2:
                continue
            b.set(x, fy, z, AB_MOSAIC if abs(x - mx) <= 2 else (AB_OPAL if z <= 8 else AB_BRICK))

    # Pressurized Vestibule Dome Chamber (x=3..13, z=0..8, y=7..16)
    for y in range(fy + 1, 12):
        for z in range(0, 9):
            for x in range(3, 14):
                on_edge = x in (3, 13) or z in (0, 8)
                if on_edge:
                    b.set(x, y, z, AB_BRICK if (x in (3, 13) and z in (0, 4, 8)) or y == 7 else AB_GLASS)
                else:
                    b.clear_air(x, y, z)
    # Stepped glass vault roof y=12..16 (100% watertight!)
    for step in range(4):
        y = 12 + step
        for z in range(0, 9 - step):
            for x in range(3 + step, 14 - step):
                on_edge = (x in (3 + step, 13 - step) or z in (0, 8 - step) or step == 3)
                if on_edge:
                    b.set(x, y, z, AB_CORAL if (x == mx or step == 3) else AB_GLASS)
                else:
                    b.clear_air(x, y, z)
        # Seal step ledges cleanly so zero diagonal air leaks
        if step > 0:
            for z in range(0, 9 - (step - 1)):
                for x in range(3 + (step - 1), 14 - (step - 1)):
                    if (x == 3 + step - 1 or x == 13 - (step - 1) or z == 8 - (step - 1)):
                        b.set(x, y - 1, z, AB_BRICK)

    # Watertight double-framed Bulkhead Airlock Door on South Vestibule Wall (z=8, x=mx) so swimmers enter dry dome!
    b.set(mx - 1, fy + 1, 8, AB_BRICK)
    b.set(mx - 1, fy + 2, 8, AB_BRICK)
    b.set(mx + 1, fy + 1, 8, AB_BRICK)
    b.set(mx + 1, fy + 2, 8, AB_BRICK)
    b.set(mx, fy + 3, 8, AB_CORAL)
    b.bulkhead_door(mx, fy + 1, 8, "south", "left")

    # Outer Submerged Triumphal Sea-Gate Colonnade (z=9..12, 100% fluid-logged!)
    for x in (2, 5, 11, 14):
        b.pillar(x, fy + 1, fy + 9, 11, AB_PILLAR)
        b.set(x, fy + 10, 11, AB_CORAL)
        b.decor(x, fy + 11, 11, "latexcraft:v3_decor_jelly_lantern", "south", "1", latex_fluid="black_latex")
    # Overhead submerged triumphal arch spanning x=5..11 at z=11, y=16..18
    for x in range(5, 12):
        b.set(x, 16, 11, AB_CORAL if x == mx else AB_BRICK)
    b.decor(mx, 17, 11, "latexcraft:v3_decor_abyssal_sonar_buoy", "south", "2", latex_fluid="black_latex")
    b.decor(3, fy + 1, 10, "latexcraft:v3_decor_sunken_anchor_pillar", "south", "1", latex_fluid="black_latex")
    b.decor(13, fy + 1, 10, "latexcraft:v3_decor_sunken_anchor_pillar", "south", "1", latex_fluid="black_latex")
    b.decor(6, fy + 1, 10, "latexcraft:v3_decor_tide_brazier", "south", "1", latex_fluid="black_latex")
    b.decor(10, fy + 1, 10, "latexcraft:v3_decor_tide_brazier", "south", "1", latex_fluid="black_latex")
    b.aqua_kelp_column(1, fy + 1, 6, 6, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    b.aqua_kelp_column(15, fy + 1, 6, 6, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    b.aqua_flora(1, fy + 1, 9, "latexcraft:v3_flora_aqua_glowing_coral_branch", latex_fluid="black_latex")
    b.aqua_flora(15, fy + 1, 9, "latexcraft:v3_flora_aqua_glowing_coral_branch", latex_fluid="black_latex")

    # Interior Vestibule Reliquary Chests & Lanterns
    b.chest(5, fy + 1, 4, "east", LOOT_ABYSSAL_RELIQUARY)
    b.chest(11, fy + 1, 4, "west", LOOT_ABYSSAL_RELIQUARY)
    b.decor(4, fy + 1, 6, "latexcraft:v3_decor_jelly_lantern", "east", "1", latex_fluid="none")
    b.decor(12, fy + 1, 6, "latexcraft:v3_decor_jelly_lantern", "west", "1", latex_fluid="none")

    _carve_abyssal_tunnel_portal(b, "north", mx, fy, incoming=True)
    return b


def build_abyssal_satellite_dome(name_suffix: str, sx: int, sz: int, *, role: str) -> PieceBuilder:
    """Monumental Watertight Geodesic Satellite Dome Pavilion (North Reliquary / West Conservatory / East Observatory)."""
    b = PieceBuilder(f"{S_ABYSSAL}_{name_suffix}", sx, 26, sz, omit_air_default=True)
    cx, cz = sx // 2, sz // 2
    fy = 6
    _abyssal_seabed_plinth(b, fy, oct_cut=3)

    # Seabed floor at y=6
    for z in range(sz):
        for x in range(sx):
            if min(x, sx - 1 - x) + min(z, sz - 1 - z) < 3:
                continue
            r = math.hypot(x - cx, z - cz)
            b.set(x, fy, z, AB_MOSAIC if r <= 3.8 else (AB_OPAL if r <= 6.2 else AB_BRICK))

    # Cylindrical base drum y=7..12 + geodesic dome y=12..21 (radius 6.6)
    rad = min(cx, cz) - 1.4
    for y in range(fy + 1, 13):
        for z in range(1, sz - 1):
            for x in range(1, sx - 1):
                r = math.hypot(x - cx, z - cz)
                if r <= rad - 1.0:
                    b.clear_air(x, y, z)
                elif r <= rad + 0.35:
                    is_rib = (x == cx or z == cz or abs(abs(x - cx) - abs(z - cz)) <= 1 or y in (7, 12))
                    b.set(x, y, z, AB_CORAL if is_rib else AB_GLASS)
    _abyssal_geodesic_dome(b, cx, cz, 12, rad + 0.2, rib_block=AB_CORAL, glass_block=AB_GLASS)

    # Connect north tunnel stub from z=0 into dome interior cleanly
    for z in range(0, cz - 2):
        for lat in range(-3, 4):
            x = cx + lat
            b.set(x, fy, z, AB_MOSAIC if abs(lat) <= 1 else AB_BRICK)
            for y in range(fy + 1, fy + 6):
                if abs(lat) == 3:
                    b.set(x, y, z, AB_BRICK)
                elif y == fy + 5:
                    b.set(x, y, z, AB_CORAL if abs(lat) == 2 else AB_GLASS)
                else:
                    b.clear_air(x, y, z)
            if abs(lat) <= 2:
                b.set(x, fy + 6, z, AB_BRICK if abs(lat) == 2 else AB_GLASS)

    # Exterior Submerged Corner Beacons & Fluid-Logged Flora (100% black_latex logged!)
    for sx_c, sz_c in ((1, 3), (sx - 2, 3), (1, sz - 4), (sx - 2, sz - 4)):
        if b.get_id(sx_c, fy, sz_c) is not None and (sx_c, fy + 1, sz_c) not in b.grid:
            b.aqua_kelp_column(sx_c, fy + 1, 5, sz_c, "latexcraft:v3_flora_aqua_neon_kelp", latex_fluid="black_latex")
    apex_y = 12 + int(math.ceil(rad + 0.2))
    if apex_y + 3 < b.sy:
        b.set(cx, apex_y, cz, AB_CORAL)
        b.pillar(cx, apex_y + 1, apex_y + 2, cz, AB_PILLAR)
        b.decor(cx, apex_y + 3, cz, "latexcraft:v3_decor_jelly_lantern", "south", "1", latex_fluid="black_latex")

    # Role-specific Grand Interior!
    if role == "reliquary":
        # North High Reliquary Dome: Raised Opalescent Sanctuary Altar, 4 Sanctum Chests, Phosphor Geode Clusters
        for dz in range(-2, 3):
            for dx in range(-2, 3):
                b.set(cx + dx, fy + 1, cz + dz, AB_MOSAIC if abs(dx) <= 1 and abs(dz) <= 1 else AB_OPAL)
        b.decor(cx, fy + 2, cz, "latexcraft:v3_decor_boss_trophy_plinth", "north", "2")
        b.chest(cx - 2, fy + 2, cz - 1, "east", LOOT_ABYSSAL_SANCTUM)
        b.chest(cx + 2, fy + 2, cz - 1, "west", LOOT_ABYSSAL_SANCTUM)
        b.chest(cx - 2, fy + 2, cz + 1, "east", LOOT_ABYSSAL_SANCTUM)
        b.chest(cx + 2, fy + 2, cz + 1, "west", LOOT_ABYSSAL_SANCTUM)
        for dx, dz in ((-4, 0), (4, 0), (0, 4)):
            b.set(cx + dx, fy + 1, cz + dz, "latexcraft:v3_geo_gem_phosphor_budding_core")
            b.gem_cluster(cx + dx, fy + 2, cz + dz, "latexcraft:v3_geo_gem_phosphor_cluster_large", "up")
        b.decor(cx - 3, fy + 1, cz + 3, "latexcraft:v3_decor_crystal_resonance_bell", "north", "2")
        b.decor(cx + 3, fy + 1, cz + 3, "latexcraft:v3_decor_jelly_lantern", "north", "1", latex_fluid="none")
        b.spawner(cx, fy + 1, cz - 4, "latexcraft:abyssal_goo_hound", spawn_count=1, max_nearby=3)
    elif role == "conservatory":
        # West Bioluminescent Reef Conservatory Dome: Interior Glowing Goo Biosphere Basin + Bio-Resin Synthesizer
        for dz in range(-2, 3):
            for dx in range(-2, 3):
                if abs(dx) <= 1 and abs(dz) <= 1:
                    b.set(cx + dx, fy - 1, cz + dz, AB_CORAL)
                    b.set(cx + dx, fy, cz + dz, GOO_FLUID, {"level": "0"})
                else:
                    b.set(cx + dx, fy, cz + dz, AB_OPAL)
        b.aqua_flora(cx, fy + 1, cz, "latexcraft:v3_flora_aqua_jelly_bloom", latex_fluid="liquid_goo")
        b.machine(cx - 4, fy + 1, cz, "latexcraft:bio_resin_synthesizer", "east")
        b.decor(cx + 4, fy + 1, cz, "latexcraft:v3_decor_tide_brazier", "west", "1", latex_fluid="none")
        b.chest(cx - 3, fy + 1, cz + 3, "east", LOOT_ABYSSAL_RELIQUARY)
        b.chest(cx + 3, fy + 1, cz + 3, "west", LOOT_ABYSSAL_SANCTUM)
        b.spawner(cx, fy + 1, cz + 4, "latexcraft:velvet_lasher_polyp", spawn_count=1, max_nearby=2)
    else:
        # East Deep-Trench Sonar Observatory Dome: Sonar Array, Conduit Obelisk, Temple Lecterns
        b.decor(cx, fy + 1, cz, "latexcraft:v3_decor_conduit_obelisk", "north", "2")
        b.decor(cx - 3, fy + 1, cz, "latexcraft:v3_decor_abyssal_sonar_buoy", "east", "2", latex_fluid="none")
        b.decor(cx + 3, fy + 1, cz, "latexcraft:v3_decor_abyssal_sonar_buoy", "west", "2", latex_fluid="none")
        b.decor(cx - 2, fy + 1, cz + 3, "latexcraft:v3_decor_ornate_temple_lectern", "north", "1")
        b.decor(cx + 2, fy + 1, cz + 3, "latexcraft:v3_decor_ornate_temple_lectern", "north", "1")
        b.chest(cx - 3, fy + 1, cz + 1, "east", LOOT_ABYSSAL_RELIQUARY)
        b.chest(cx + 3, fy + 1, cz + 1, "west", LOOT_ABYSSAL_SANCTUM)
        b.spawner(cx, fy + 1, cz + 4, "latexcraft:abyssal_kraken_spawn", spawn_count=1, max_nearby=3)

    _carve_abyssal_tunnel_portal(b, "north", cx, fy, incoming=True)
    return b


# ===========================================================================
# LANDMARK 3: v3_str_col_mega_containment_complex (83 x 32 x 83, 9 pieces)
# ===========================================================================

CT_BULK = "latexcraft:v3_struct_ribbed_bulkhead"
CT_STAIR = "latexcraft:v3_struct_ribbed_bulkhead_stairs"
CT_SLAB = "latexcraft:v3_struct_ribbed_bulkhead_slab"
CT_WALL = "latexcraft:v3_struct_ribbed_bulkhead_wall"
CT_FERRO = "latexcraft:v3_struct_riveted_ferro_plating"
CT_FSTAIR = "latexcraft:v3_struct_riveted_ferro_stairs"
CT_FSLAB = "latexcraft:v3_struct_riveted_ferro_slab"
CT_DECK = "latexcraft:v3_struct_chrome_deck_tile"
CT_ACOUST = "latexcraft:v3_struct_acoustic_rubber_panel"
CT_GIRDER = "latexcraft:v3_struct_hazard_steel_girder"
CT_GLASS = "latexcraft:v3_struct_armored_blast_window"
CT_LED_C = "latexcraft:v3_struct_led_strip_paneling"
CT_LED_R = "latexcraft:v3_struct_crimson_led_paneling"
CT_COL = "latexcraft:v3_struct_citadel_reinforced_column"
CT_GRATE = "latexcraft:v3_decor_industrial_floor_grate"
CT_PORTAL = f"{MOD_ID}:containment_airlock_portal"


def _contain_foundation(b: PieceBuilder, fy: int = 6, *, chamfer: int = 2) -> None:
    """Deep 6-block reinforced ferro-polymer concrete foundation skirt (y=0..5)."""
    for y in range(0, fy):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if chamfer > 0 and dx + dz < chamfer:
                    continue
                if dx == 0 or dz == 0 or (chamfer > 0 and dx + dz == chamfer):
                    b.set(x, y, z, CT_GIRDER if y == fy - 1 and (x + z) % 4 == 0 else CT_FERRO,
                          {"axis": "y"} if (y == fy - 1 and (x + z) % 4 == 0) else None)
                else:
                    b.set(x, y, z, CT_FERRO if y <= 2 else CT_BULK)


def build_containment_hub() -> PieceBuilder:
    """29x32x29 Colossal Two-Story Chrome-Rubber-Steel Central Manifold Command Hub & Rooftop Gantry."""
    b = PieceBuilder(f"{S_CONTAIN}_hub", 29, 32, 29)
    cx, cz = 14, 14
    fy = 6
    _contain_foundation(b, fy, chamfer=3)

    # Armored Deck Floor at y=6
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 3:
                continue
            if abs(x - cx) <= 2 or abs(z - cz) <= 2:
                b.set(x, fy, z, CT_DECK)
            elif abs(x - cx) <= 5 and abs(z - cz) <= 5:
                b.set(x, fy, z, CT_FERRO if (x + z) % 2 == 0 else CT_DECK)
            else:
                b.set(x, fy, z, CT_BULK if (x + z) % 3 == 0 else CT_DECK)

    # Exterior Armored Curtain Walls y=7..22 with recessed Armored Blast-Windows & Cyan/Crimson LED Strips
    for y in range(fy + 1, 23):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if dx + dz < 3:
                    continue
                on_edge = dx == 0 or dz == 0 or dx + dz == 3
                if on_edge:
                    is_corner = dx + dz <= 4
                    if is_corner:
                        b.set(x, y, z, CT_COL, {"axis": "y"})
                    elif y in (13, 22):
                        b.set(x, y, z, CT_GIRDER, {"axis": "x" if dz == 0 else "z"})
                    elif y in (9, 10, 17, 18) and (dx == 0 or dz == 0) and abs(x - cx) >= 4 and abs(z - cz) >= 4 and (x + z) % 4 != 0:
                        b.set(x, y, z, CT_GLASS)
                    elif y in (12, 20):
                        b.set(x, y, z, CT_LED_C if (x + z) % 2 == 0 else CT_BULK)
                    else:
                        b.set(x, y, z, CT_FERRO if y <= 8 else CT_BULK)
                else:
                    b.clear_air(x, y, z)

    # Mezzanine Observation Catwalk Deck at y=14 (open central 11x11 atrium over Pressurized Reactor Core!)
    for z in range(2, 27):
        for x in range(2, 27):
            if min(x, 28 - x) + min(z, 28 - z) < 4:
                continue
            if abs(x - cx) >= 6 or abs(z - cz) >= 6:
                b.set(x, 14, z, CT_DECK if (x + z) % 2 == 0 else CT_FERRO)
                if (abs(x - cx) == 6 and abs(z - cz) <= 6) or (abs(z - cz) == 6 and abs(x - cx) <= 6):
                    if abs(x - cx) > 2 and abs(z - cz) > 2:
                        b.wall(x, 15, z, CT_WALL)

    # Twin Reinforced Ferro-Steel Staircases climbing from y=7 to y=15 (SW and NE corners)
    for step in range(8):
        sy = fy + 1 + step
        # West stair ascending north along x=4..5, z=21..14
        sz_p = 21 - step
        for sx_p in (4, 5):
            b.fill(sx_p, fy + 1, sz_p, sx_p, sy - 1, sz_p, CT_BULK)
            b.stair(sx_p, sy, sz_p, CT_FSTAIR, "north", half="bottom")
            b.fill_air(sx_p, sy + 1, sz_p, sx_p, sy + 3, sz_p)
        # East stair ascending south along x=23..24, z=7..14
        sz_p2 = 7 + step
        for sx_p in (23, 24):
            b.fill(sx_p, fy + 1, sz_p2, sx_p, sy - 1, sz_p2, CT_BULK)
            b.stair(sx_p, sy, sz_p2, CT_FSTAIR, "south", half="bottom")
            b.fill_air(sx_p, sy + 1, sz_p2, sx_p, sy + 3, sz_p2)

    # Roof Deck y=23 + Armored Penthouse Communications Gantry & Helipad (y=24..31!)
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 3:
                continue
            on_edge = x in (0, 28) or z in (0, 28) or min(x, 28 - x) + min(z, 28 - z) == 3
            b.set(x, 23, z, CT_FERRO if on_edge else CT_DECK)
            if on_edge:
                b.wall(x, 24, z, CT_WALL)

    # Rooftop Command Turret / Gantry Penthouse (x=8..20, z=8..20, y=24..31)
    for y in range(24, 30):
        for z in range(9, 20):
            for x in range(9, 20):
                on_edge = x in (9, 19) or z in (9, 19)
                if on_edge:
                    if y in (26, 27) and (11 <= x <= 17 or 11 <= z <= 17) and not (x in (9, 19) and z in (9, 19)):
                        b.set(x, y, z, CT_GLASS)
                    else:
                        b.set(x, y, z, CT_COL if (x in (9, 19) and z in (9, 19)) else CT_FERRO,
                              {"axis": "y"} if (x in (9, 19) and z in (9, 19)) else None)
                else:
                    b.clear_air(x, y, z)
    b.fill(9, 29, 9, 19, 29, 19, CT_FERRO)
    # Four rooftop Hazard Beacons + Communications Antenna Mast
    for bx, bz in ((9, 9), (19, 9), (9, 19), (19, 19)):
        b.decor(bx, 30, bz, "latexcraft:v3_decor_hazard_beacon", "south", "2")
    b.pillar(cx, 30, 31, cz, CT_COL)
    b.decor(8, 25, cz, "latexcraft:v3_decor_vent_fan_louver", "west", "2")
    b.decor(20, 25, cz, "latexcraft:v3_decor_vent_fan_louver", "east", "2")

    # CENTRAL TWO-STORY PRESSURIZED LATEX MANIFOLD REACTOR CORE (x=11..17, z=11..17, y=7..22!)
    b.fill(cx - 2, fy + 1, cz - 2, cx + 2, fy + 1, cz + 2, CT_FERRO)
    b.decor(cx, fy + 2, cz, "latexcraft:v3_decor_fluid_manifold_hub", "south", "2")
    # Vertical Pressurized Pipe Column rising from Hub up to Ceiling Manifold (y=9..22) + 4 radial overhead runs!
    for y in range(fy + 3, 23):
        b.pipe(cx, y, cz, pressurized=True)
    for y_ring in (12, 19):
        for d in range(1, 13):
            b.pipe(cx - d, y_ring, cz, pressurized=True)
            b.pipe(cx + d, y_ring, cz, pressurized=True)
            b.pipe(cx, y_ring, cz - d, pressurized=True)
            b.pipe(cx, y_ring, cz + d, pressurized=True)
    # 4 Illuminated Specimen Tubes + 4 Control Consoles encircling the central reactor dais
    for dx, dz in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        b.decor(cx + dx, fy + 2, cz + dz, "latexcraft:v3_decor_specimen_tube", "south", "2")
    for dx, dz, f in ((-4, 0, "east"), (4, 0, "west"), (0, -4, "south"), (0, 4, "north")):
        b.decor(cx + dx, fy + 1, cz + dz, "latexcraft:v3_decor_control_console", f, "1")

    # 8 Heavy Reinforced Interior Columns + Wall-Backed Gauges & Emergency Shutoff Levers
    for px, pz in ((8, 8), (20, 8), (8, 20), (20, 20)):
        b.pillar(px, fy + 1, 22, pz, CT_COL)
        b.decor(px, fy + 2, pz + (1 if pz == 8 else -1),
                "latexcraft:v3_decor_pressure_gauge_panel", "south" if pz == 8 else "north", "1")
        b.shutoff_lever(px + (1 if px == 8 else -1), fy + 2, pz, "east" if px == 8 else "west", powered=False)

    # 2 Command Hub Vault Chests + 2 Security Spawners
    b.chest(7, 15, 7, "east", LOOT_CONTAIN_VAULT)
    b.chest(21, 15, 21, "west", LOOT_CONTAIN_VAULT)
    b.spawner(8, fy + 1, 11, "latexcraft:spire_sentinel", spawn_count=1, max_nearby=3)
    b.spawner(20, fy + 1, 17, "latexcraft:latex_drone", spawn_count=1, max_nearby=3)

    # 4 Outgoing Bulkhead Airlock Portals (N/S/E/W)
    airlock_pools = {
        "south": f"{MOD_ID}:{S_CONTAIN}_airlock_south",
        "north": f"{MOD_ID}:{S_CONTAIN}_airlock_north",
        "west": f"{MOD_ID}:{S_CONTAIN}_airlock_west",
        "east": f"{MOD_ID}:{S_CONTAIN}_airlock_east",
    }
    for edge, pool in airlock_pools.items():
        _carve_arch_portal(
            b, edge, cx, fy,
            frame_block=CT_FERRO, pillar_block=CT_COL, floor_block=CT_DECK,
            stair_block=CT_STAIR, slab_block=CT_SLAB, keystone_block=CT_LED_C, skirt_block=CT_FERRO,
            connector_name=CT_PORTAL, incoming=False, pool=pool, priority=10,
        )
    return b


def build_containment_airlock(arm_suffix: str, target_pool: str, *, crimson: bool = False) -> PieceBuilder:
    """13x16x11 Pressurized Bulkhead Airlock Corridor with Properly Framed Bulkhead Doors & Overhead Pipes."""
    b = PieceBuilder(f"{S_CONTAIN}_airlock_{arm_suffix}", 13, 16, 11)
    mx = 6
    fy = 6
    _contain_foundation(b, fy, chamfer=0)

    led = CT_LED_R if crimson else CT_LED_C

    # Corridor shell (x=1..11, z=0..10, y=6..14)
    for z in range(b.sz):
        for x in range(1, 12):
            b.set(x, fy, z, CT_DECK if 3 <= x <= 9 else CT_FERRO)
            for y in range(fy + 1, 15):
                on_side = x in (1, 11)
                if y == 14:
                    b.set(x, y, z, CT_FERRO if (z % 2 == 0 or on_side) else CT_BULK)
                elif on_side:
                    if y in (9, 10) and z in (2, 3, 7, 8):
                        b.set(x, y, z, CT_GLASS)
                    elif y == 12:
                        b.set(x, y, z, led)
                    else:
                        b.set(x, y, z, CT_COL if z in (0, 5, 10) else CT_BULK,
                              {"axis": "y"} if z in (0, 5, 10) else None)
                else:
                    b.clear_air(x, y, z)
        # Exterior structural buttress ribs at x=0 and x=12 for z=0, 5, 10
        if z in (0, 5, 10):
            b.pillar(0, fy, 14, z, CT_COL)
            b.pillar(12, fy, 14, z, CT_COL)
            b.decor(0, 15, z, "latexcraft:v3_decor_hazard_beacon", "west", "2" if crimson else "1")
            b.decor(12, 15, z, "latexcraft:v3_decor_hazard_beacon", "east", "2" if crimson else "1")

    # Central Armored Bulkhead Partition Wall at z=5 with 100% Solidly Framed Double Bulkhead Doors!
    for x in range(2, 11):
        for y in range(fy + 1, 14):
            b.set(x, y, 5, CT_BULK if y != 10 else CT_GIRDER, {"axis": "x"} if y == 10 else None)
    # Carve clean 2-wide x 2-tall doorway at x=5..6, y=7..8, solid flanking jambs at x=4 & x=7, solid lintel at y=9!
    b.set(4, fy + 1, 5, CT_FERRO)
    b.set(4, fy + 2, 5, CT_FERRO)
    b.set(7, fy + 1, 5, CT_FERRO)
    b.set(7, fy + 2, 5, CT_FERRO)
    b.set(5, fy + 3, 5, CT_GIRDER, {"axis": "x"})
    b.set(6, fy + 3, 5, CT_GIRDER, {"axis": "x"})
    b.bulkhead_door(5, fy + 1, 5, "south", "left")
    b.bulkhead_door(6, fy + 1, 5, "south", "right")

    # Wall-backed Pressure Gauge + Emergency Shutoff Lever + Vent Fan Louver (guaranteed solid backing!)
    b.decor(3, fy + 2, 4, "latexcraft:v3_decor_pressure_gauge_panel", "north", "1")
    b.shutoff_lever(8, fy + 2, 4, "north", powered=False)
    b.decor(2, fy + 2, 8, "latexcraft:v3_decor_vent_fan_louver", "east", "1")
    b.decor(10, fy + 2, 8, "latexcraft:v3_decor_vent_fan_louver", "west", "1")

    # Continuous Overhead Pressurized Pipeline running through the corridor at y=13, x=3 & x=9!
    for z in range(1, 10):
        b.pipe(3, 13, z, pressurized=True)
        b.pipe(9, 13, z, pressurized=True)

    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=CT_FERRO, pillar_block=CT_COL, floor_block=CT_DECK,
        stair_block=CT_STAIR, slab_block=CT_SLAB, keystone_block=led, skirt_block=CT_FERRO,
        connector_name=CT_PORTAL, incoming=True,
    )
    _carve_arch_portal(
        b, "south", mx, fy,
        frame_block=CT_FERRO, pillar_block=CT_COL, floor_block=CT_DECK,
        stair_block=CT_STAIR, slab_block=CT_SLAB, keystone_block=led, skirt_block=CT_FERRO,
        connector_name=CT_PORTAL, incoming=False, pool=target_pool, priority=5,
    )
    return b


def build_containment_gatehouse() -> PieceBuilder:
    """19x26x15 Fortified Ferro-Polymer Gatehouse & Twin Guard Turret Bunker."""
    b = PieceBuilder(f"{S_CONTAIN}_south_gatehouse", 19, 26, 15)
    mx = 9
    fy = 6
    _contain_foundation(b, fy, chamfer=2)

    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 2:
                continue
            b.set(x, fy, z, CT_DECK if 6 <= x <= 12 else CT_FERRO)

    # Twin Armored Guard Turrets (x=1..5 and x=13..17, z=2..12, y=7..24)
    for tx0 in (1, 13):
        for y in range(fy + 1, 22):
            for z in range(2, 13):
                for x in range(tx0, tx0 + 5):
                    on_edge = x in (tx0, tx0 + 4) or z in (2, 12)
                    if on_edge:
                        if y in (10, 11, 17, 18) and z == 12 and x in (tx0 + 1, tx0 + 2, tx0 + 3):
                            b.set(x, y, z, CT_GLASS)
                        elif y in (14, 21):
                            b.set(x, y, z, CT_GIRDER, {"axis": "x" if z in (2, 12) else "z"})
                        else:
                            b.set(x, y, z, CT_COL if (x in (tx0, tx0 + 4) and z in (2, 12)) else CT_FERRO,
                                  {"axis": "y"} if (x in (tx0, tx0 + 4) and z in (2, 12)) else None)
                    else:
                        b.clear_air(x, y, z)
        b.fill(tx0, 22, 2, tx0 + 4, 22, 12, CT_FERRO)
        for bx, bz in ((tx0, 2), (tx0 + 4, 2), (tx0, 12), (tx0 + 4, 12)):
            b.wall(bx, 23, bz, CT_WALL)
        b.decor(tx0 + 2, 23, 7, "latexcraft:v3_decor_hazard_beacon", "south", "2")
        # Doorway connecting guard turret to central entry hall
        dx = tx0 + 4 if tx0 == 1 else tx0
        for y in range(fy + 1, fy + 4):
            for z in (6, 7, 8):
                b.clear_air(dx, y, z)

    # Central Armored Gatehouse Bay (x=6..12, z=0..11, y=7..16)
    for y in range(fy + 1, 17):
        for z in range(0, 12):
            for x in range(6, 13):
                if y == 16:
                    b.set(x, y, z, CT_FERRO)
                elif y == 15 and z in (0, 11):
                    b.set(x, y, z, CT_GIRDER, {"axis": "x"})
                else:
                    b.clear_air(x, y, z)
    for x in range(6, 13):
        b.wall(x, 17, 11, CT_WALL)
        b.wall(x, 17, 0, CT_WALL)
    b.decor(mx, 17, 6, "latexcraft:v3_decor_hazard_beacon", "south", "1")

    # South Entry Apron z=12..14
    for z in range(12, 15):
        for x in range(6, 13):
            b.set(x, fy, z, CT_DECK)
            b.fill_air(x, fy + 1, z, x, 14, z)
    b.decor(6, fy + 1, 13, "latexcraft:v3_decor_hazard_beacon", "south", "1")
    b.decor(12, fy + 1, 13, "latexcraft:v3_decor_hazard_beacon", "south", "1")

    # Guard Turret Furnishings: Control Consoles, Chests, Security Spawner
    b.decor(2, fy + 1, 9, "latexcraft:v3_decor_control_console", "east", "1")
    b.decor(16, fy + 1, 9, "latexcraft:v3_decor_control_console", "west", "1")
    b.chest(2, fy + 1, 5, "east", LOOT_CONTAIN_LAB)
    b.chest(16, fy + 1, 5, "west", LOOT_CONTAIN_LAB)
    b.spawner(3, fy + 1, 7, "latexcraft:latex_drone", spawn_count=1, max_nearby=3)

    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=CT_FERRO, pillar_block=CT_COL, floor_block=CT_DECK,
        stair_block=CT_STAIR, slab_block=CT_SLAB, keystone_block=CT_LED_C, skirt_block=CT_FERRO,
        connector_name=CT_PORTAL, incoming=True,
    )
    return b


def build_containment_vault() -> PieceBuilder:
    """19x26x17 High-Security Double-Walled Armored Containment Vault (North Wing)."""
    b = PieceBuilder(f"{S_CONTAIN}_north_vault", 19, 26, 17)
    mx, mz = 9, 8
    fy = 6
    _contain_foundation(b, fy, chamfer=2)

    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 2:
                continue
            b.set(x, fy, z, CT_DECK if abs(x - mx) <= 2 else CT_FERRO)

    # Double-armored bunker shell (outer ferro-plating + inner acoustic rubber panels!) y=7..20
    for y in range(fy + 1, 21):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if dx + dz < 2:
                    continue
                if dx == 0 or dz == 0 or dx + dz == 2:
                    if y in (13, 20):
                        b.set(x, y, z, CT_GIRDER, {"axis": "x" if dz == 0 else "z"})
                    elif y == 16:
                        b.set(x, y, z, CT_LED_R)
                    else:
                        b.set(x, y, z, CT_FERRO)
                elif (dx == 1 or dz == 1) and y < 19:
                    b.set(x, y, z, CT_ACOUST if y % 3 != 0 else CT_BULK)
                else:
                    b.clear_air(x, y, z)

    # Heavy bunker roof slab y=21 + armored cupola skylight y=22..25
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) >= 2:
                b.set(x, 21, z, CT_FERRO)
    for z in range(5, 12):
        for x in range(5, 14):
            on_edge = x in (5, 13) or z in (5, 11)
            for y in range(22, 25):
                if on_edge or y == 24:
                    b.set(x, y, z, CT_GLASS if (y == 24 and 6 <= x <= 12 and 6 <= z <= 10) else CT_FERRO)
                else:
                    b.clear_air(x, y, z)
    for bx, bz in ((5, 5), (13, 5), (5, 11), (13, 11)):
        b.decor(bx, 25, bz, "latexcraft:v3_decor_hazard_beacon", "south", "2")

    # Central Armored Stasis Dais with 4 Vault Chests, Lockboxes, Specimen Tubes & Security Spawner
    b.fill(mx - 3, fy + 1, mz - 2, mx + 3, fy + 1, mz + 2, CT_FERRO)
    b.decor(mx, fy + 2, mz, "latexcraft:v3_decor_specimen_tube", "north", "2")
    b.chest(mx - 2, fy + 2, mz - 1, "east", LOOT_CONTAIN_VAULT)
    b.chest(mx + 2, fy + 2, mz - 1, "west", LOOT_CONTAIN_VAULT)
    b.chest(mx - 2, fy + 2, mz + 1, "east", LOOT_CONTAIN_VAULT)
    b.chest(mx + 2, fy + 2, mz + 1, "west", LOOT_CONTAIN_VAULT)
    b.decor(mx - 3, fy + 2, mz, "latexcraft:v3_decor_cracked_vault_lockbox", "east", "1")
    b.decor(mx + 3, fy + 2, mz, "latexcraft:v3_decor_cracked_vault_lockbox", "west", "1")

    # Rear stasis alcoves with specimen tubes + overhead pressurized manifold
    for sx in (4, 7, 11, 14):
        b.decor(sx, fy + 1, 13, "latexcraft:v3_decor_specimen_tube", "north", "2")
        for y in range(fy + 2, 16):
            b.pipe(sx, y, 13, pressurized=True)
    for x in range(4, 15):
        b.pipe(x, 15, 13, pressurized=True)
    b.decor(mx, fy + 1, 13, "latexcraft:v3_decor_control_console", "north", "2")
    b.spawner(mx, fy + 1, 4, "latexcraft:vulcanized_juggernaut", spawn_count=1, max_nearby=2)

    # Clear double-wall inner doorway at north portal (z=1) so portal opens straight into vault interior
    for x in range(mx - 2, mx + 3):
        for y in range(fy + 1, fy + 5):
            b.clear_air(x, y, 1)
    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=CT_FERRO, pillar_block=CT_COL, floor_block=CT_DECK,
        stair_block=CT_STAIR, slab_block=CT_SLAB, keystone_block=CT_LED_R, skirt_block=CT_FERRO,
        connector_name=CT_PORTAL, incoming=True,
    )
    return b


def build_containment_wing(name_suffix: str, *, is_lab: bool) -> PieceBuilder:
    """19x24x16 Industrial Wing: West Specimen-Tube Lab OR East Heavy V3 Machine Bay (incoming north)."""
    b = PieceBuilder(f"{S_CONTAIN}_{name_suffix}", 19, 24, 16)
    mx = 9
    fy = 6
    _contain_foundation(b, fy, chamfer=2)

    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) < 2:
                continue
            b.set(x, fy, z, CT_DECK if (abs(x - mx) <= 2 or 4 <= z <= 11) else CT_FERRO)

    # Industrial hall walls y=7..19 + clerestory monitor roof y=20..23
    for y in range(fy + 1, 20):
        for z in range(b.sz):
            for x in range(b.sx):
                dx = min(x, b.sx - 1 - x)
                dz = min(z, b.sz - 1 - z)
                if dx + dz < 2:
                    continue
                if dx == 0 or dz == 0 or dx + dz == 2:
                    if y in (10, 11) and (dx == 0 or dz == 0) and (x + z) % 3 != 0 and z > 2:
                        b.set(x, y, z, CT_GLASS)
                    elif y == 15:
                        b.set(x, y, z, CT_LED_C if is_lab else CT_GIRDER,
                              {"axis": "x" if dz == 0 else "z"} if not is_lab else None)
                    else:
                        b.set(x, y, z, CT_COL if (dx == 0 and dz % 4 == 0) or (dz == 0 and dx % 4 == 0) else CT_BULK,
                              {"axis": "y"} if ((dx == 0 and dz % 4 == 0) or (dz == 0 and dx % 4 == 0)) else None)
                else:
                    b.clear_air(x, y, z)

    # Flat industrial roof y=19 + raised glass clerestory spine y=20..23
    for z in range(b.sz):
        for x in range(b.sx):
            if min(x, b.sx - 1 - x) + min(z, b.sz - 1 - z) >= 2:
                b.set(x, 19, z, CT_FERRO)
    for z in range(4, 12):
        for x in range(4, 15):
            on_edge = x in (4, 14) or z in (4, 11)
            for y in range(20, 23):
                if on_edge or y == 22:
                    b.set(x, y, z, CT_GLASS if (y == 21 and not (x in (4, 14) and z in (4, 11))) else CT_FERRO)
                else:
                    b.clear_air(x, y, z)
    b.decor(4, 23, 4, "latexcraft:v3_decor_hazard_beacon", "south", "1")
    b.decor(14, 23, 4, "latexcraft:v3_decor_hazard_beacon", "south", "1")
    b.decor(4, 23, 11, "latexcraft:v3_decor_hazard_beacon", "north", "1")
    b.decor(14, 23, 11, "latexcraft:v3_decor_hazard_beacon", "north", "1")

    if is_lab:
        # WEST SPECIMEN-TUBE LAB WING:
        # 2 rows of glowing specimen tubes plumbed to overhead pressurized pipes + V3 synthesis machines + 2 small tanks
        for sx in (3, 6, 12, 15):
            for sz in (5, 9, 12):
                b.decor(sx, fy + 1, sz, "latexcraft:v3_decor_specimen_tube", "south" if sz < 9 else "north", "2")
                for y in range(fy + 2, 17):
                    b.pipe(sx, y, sz, pressurized=True)
            for z in range(5, 13):
                b.pipe(sx, 16, z, pressurized=True)
        for x in range(3, 16):
            b.pipe(x, 16, 9, pressurized=True)
        b.decor(mx, fy + 1, 9, "latexcraft:v3_decor_fluid_manifold_hub", "north", "2")
        for y in range(fy + 2, 17):
            b.pipe(mx, y, 9, pressurized=True)

        # V3 Bio-Synthesis & Containment Machines + Rotation-Invariant Small Cylindrical Latex Tanks
        b.machine(3, fy + 1, 14, "latexcraft:bio_resin_synthesizer", "north")
        b.machine(6, fy + 1, 14, "latexcraft:vacuum_latex_condenser", "north")
        b.machine(12, fy + 1, 14, "latexcraft:curing_autoclave", "north")
        b.small_tank(15, fy + 1, 14, "north", "goo", 12000)
        b.small_tank(2, fy + 1, 3, "east", "black_latex", 12000)
        b.decor(mx, fy + 1, 13, "latexcraft:v3_decor_control_console", "north", "1")

        # 3 Lab Chests + Spawner
        b.chest(2, fy + 1, 7, "east", LOOT_CONTAIN_LAB)
        b.chest(16, fy + 1, 7, "west", LOOT_CONTAIN_LAB)
        b.chest(16, fy + 1, 3, "west", LOOT_CONTAIN_VAULT)
        b.spawner(mx, fy + 1, 5, "latexcraft:amethyst_mimic_sentinel", spawn_count=1, max_nearby=3)
    else:
        # EAST HEAVY V3 MACHINE BAY WING:
        # Full factory row of V3 industrial machines + overhead hazard girder crane + hanging hook racks + pipe manifolds
        b.machine(3, fy + 1, 6, "latexcraft:industrial_vulcanizer", "east")
        b.machine(3, fy + 1, 9, "latexcraft:polymer_extruder", "east")
        b.machine(3, fy + 1, 12, "latexcraft:polymer_centrifuge", "east")
        b.machine(15, fy + 1, 6, "latexcraft:steel_rubber_laminator", "west")
        b.machine(15, fy + 1, 9, "latexcraft:latex_steel_infuser", "west")
        b.machine(15, fy + 1, 12, "latexcraft:molten_latex_foundry", "west")

        # Overhead Industrial Gantry Crane Beams (y=15) & Hanging Hook Racks (anchored directly below beam!)
        for z in (6, 11):
            b.beam_x(1, 17, 15, z, CT_GIRDER)
            b.decor(7, 14, z, "latexcraft:v3_decor_hanging_hook_rack", "south", "0")
            b.decor(11, 14, z, "latexcraft:v3_decor_hanging_hook_rack", "south", "0")
        # Central fluid manifold & pressurized delivery pipes to both machine banks
        b.decor(mx, fy + 1, 9, "latexcraft:v3_decor_fluid_manifold_hub", "north", "2")
        for y in range(fy + 2, 14):
            b.pipe(mx, y, 9, pressurized=True)
        for x in range(3, 16):
            b.pipe(x, 13, 9, pressurized=True)
        # Recessed industrial floor grate drainage strip along central aisle (strictly NOTHING placed on top!)
        for z in range(4, 8):
            b.set(mx, fy - 1, z, CT_FERRO)
            b.decor(mx, fy, z, CT_GRATE, "north", "1")
        # Wall-backed vent louvers & pressure gauges on rear wall z=14 (backed by z=15 wall!)
        b.decor(5, fy + 2, 14, "latexcraft:v3_decor_vent_fan_louver", "north", "2")
        b.decor(13, fy + 2, 14, "latexcraft:v3_decor_vent_fan_louver", "north", "2")
        b.decor(mx, fy + 2, 14, "latexcraft:v3_decor_pressure_gauge_panel", "north", "2")
        b.shutoff_lever(mx - 2, fy + 2, 14, "north", powered=False)

        # 3 Industrial Vault/Lab Chests + Spawner
        b.chest(6, fy + 1, 13, "north", LOOT_CONTAIN_LAB)
        b.chest(12, fy + 1, 13, "north", LOOT_CONTAIN_VAULT)
        b.chest(15, fy + 1, 3, "west", LOOT_CONTAIN_LAB)
        b.spawner(mx, fy + 1, 12, "latexcraft:prismatic_crystal_wraith", spawn_count=1, max_nearby=3)

    _carve_arch_portal(
        b, "north", mx, fy,
        frame_block=CT_FERRO, pillar_block=CT_COL, floor_block=CT_DECK,
        stair_block=CT_STAIR, slab_block=CT_SLAB, keystone_block=CT_LED_C, skirt_block=CT_FERRO,
        connector_name=CT_PORTAL, incoming=True,
    )
    return b


# ---------------------------------------------------------------------------
# Strict MC 26.4 Loot Tables (singular modifier, random_sequence, 0 dupes, 0 junk)
# ---------------------------------------------------------------------------

def _loot_item(name: str, weight: int, mn: int | None = None, mx: int | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"type": "minecraft:item", "name": name, "weight": weight}
    if mn is not None and mx is not None:
        e["modifier"] = {
            "type": "minecraft:set_count",
            "count": {"type": "minecraft:uniform", "min": mn, "max": mx},
        }
    return e


def build_loot_tables() -> dict[str, dict[str, Any]]:
    tables: dict[str, dict[str, Any]] = {
        f"{S_CITADEL}_treasury": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_CITADEL_TREASURY,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        _loot_item("latexcraft:molten_latex_bucket", 8),
                        _loot_item("latexcraft:aether_elastomer_shard", 6, 1, 3),
                        _loot_item("latexcraft:vulcanite_ingot", 10, 2, 5),
                        _loot_item("latexcraft:molten_foundry_obsidian_rubber_ingot", 9, 2, 5),
                        _loot_item("latexcraft:rubber_steel_maul", 4),
                        _loot_item("latexcraft:cult_goo_glaive", 4),
                        _loot_item("latexcraft:obsidian_relic_pedestal", 3),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                    "entries": [
                        _loot_item("latexcraft:vulcanite_crystal", 12, 3, 7),
                        _loot_item("latexcraft:cinnabar_crystal", 11, 3, 7),
                        _loot_item("latexcraft:obsidian_quartz_shard", 10, 4, 9),
                        _loot_item("latexcraft:processed_latex_orb", 9, 2, 5),
                        _loot_item("latexcraft:rubber_steel_ingot", 10, 4, 9),
                        _loot_item("latexcraft:v3_decor_obsidian_brazier_crimson", 6, 1, 2),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        _loot_item("minecraft:diamond", 8, 2, 5),
                        _loot_item("minecraft:netherite_scrap", 4, 1, 2),
                        _loot_item("minecraft:golden_apple", 7, 1, 3),
                        _loot_item("minecraft:enchanted_golden_apple", 2),
                        _loot_item("minecraft:obsidian", 9, 4, 10),
                    ],
                },
            ],
        },
        f"{S_CITADEL}_armory": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_CITADEL_ARMORY,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        _loot_item("latexcraft:rubber_steel_blade", 6),
                        _loot_item("latexcraft:rubber_steel_chestplate", 5),
                        _loot_item("latexcraft:rubber_steel_helmet", 5),
                        _loot_item("latexcraft:chain_bolas", 8, 2, 4),
                        _loot_item("latexcraft:molten_latex_bucket", 7),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        _loot_item("latexcraft:vulcanite_ingot", 10, 2, 5),
                        _loot_item("latexcraft:polished_obsidian_quartz", 9, 2, 5),
                        _loot_item("latexcraft:vulcanized_rubber", 11, 4, 10),
                        _loot_item("latexcraft:steel_ring", 9, 3, 6),
                        _loot_item("latexcraft:v3_struct_obsidian_latex_fortress_brick", 8, 6, 14),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 3},
                    "entries": [
                        _loot_item("minecraft:diamond", 7, 1, 3),
                        _loot_item("minecraft:golden_apple", 6, 1, 2),
                        _loot_item("minecraft:blaze_rod", 8, 2, 5),
                    ],
                },
            ],
        },
        f"{S_ABYSSAL}_sanctum": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_ABYSSAL_SANCTUM,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        _loot_item("latexcraft:abyssal_latexite_ingot", 10, 2, 5),
                        _loot_item("latexcraft:aether_elastomer_shard", 6, 1, 3),
                        _loot_item("latexcraft:prismatic_amber_gem", 9, 2, 5),
                        _loot_item("latexcraft:bio_synthesizer_neon_core", 8, 1, 3),
                        _loot_item("latexcraft:cult_goo_glaive", 4),
                        _loot_item("latexcraft:rubber_rope_launcher", 4),
                        _loot_item("latexcraft:liquid_goo_bucket", 6),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                    "entries": [
                        _loot_item("latexcraft:phosphor_crystal", 12, 4, 9),
                        _loot_item("latexcraft:silicone_beryl_crystal", 10, 3, 7),
                        _loot_item("latexcraft:bio_synthesizer_luminous_resin", 10, 3, 6),
                        _loot_item("latexcraft:processed_latex_orb", 9, 2, 5),
                        _loot_item("latexcraft:v3_decor_jelly_lantern", 7, 1, 3),
                        _loot_item("latexcraft:v3_struct_abyssal_dome_glass", 8, 6, 14),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        _loot_item("minecraft:diamond", 8, 2, 4),
                        _loot_item("minecraft:netherite_scrap", 4, 1, 2),
                        _loot_item("minecraft:golden_apple", 7, 1, 3),
                        _loot_item("minecraft:enchanted_golden_apple", 2),
                        _loot_item("minecraft:heart_of_the_sea", 4, 1, 1),
                        _loot_item("minecraft:prismarine_crystals", 10, 4, 10),
                    ],
                },
            ],
        },
        f"{S_ABYSSAL}_reliquary": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_ABYSSAL_RELIQUARY,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        _loot_item("latexcraft:phosphor_crystal", 11, 3, 8),
                        _loot_item("latexcraft:phosphor_dust", 10, 4, 9),
                        _loot_item("latexcraft:abyssal_latexite_ingot", 9, 2, 4),
                        _loot_item("latexcraft:v3_decor_abyssal_sonar_buoy", 6, 1, 2),
                        _loot_item("latexcraft:bio_synthesizer_light_module", 8, 2, 4),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        _loot_item("latexcraft:cured_resin_amber_block", 8, 2, 4),
                        _loot_item("latexcraft:amethyst_latex_geode_core", 7, 1, 3),
                        _loot_item("latexcraft:black_liquid_latex_bucket", 6),
                        _loot_item("latexcraft:white_liquid_latex_bucket", 5),
                        _loot_item("latexcraft:latex_sheet", 9, 4, 9),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 3},
                    "entries": [
                        _loot_item("minecraft:nautilus_shell", 8, 2, 4),
                        _loot_item("minecraft:diamond", 6, 1, 3),
                        _loot_item("minecraft:golden_apple", 6, 1, 2),
                    ],
                },
            ],
        },
        f"{S_CONTAIN}_vault": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_CONTAIN_VAULT,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        _loot_item("latexcraft:ferro_polymer_ingot", 10, 3, 6),
                        _loot_item("latexcraft:chrome_ferrite_plate", 10, 2, 5),
                        _loot_item("latexcraft:aether_elastomer_ingot", 5, 1, 2),
                        _loot_item("latexcraft:infusion_chamber_weapon_blank", 6, 1, 2),
                        _loot_item("latexcraft:tactical_gas_mask", 5),
                        _loot_item("latexcraft:rubber_steel_chestplate", 4),
                        _loot_item("latexcraft:vulcanizer", 3),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 3, "max": 5},
                    "entries": [
                        _loot_item("latexcraft:elastium_ingot", 11, 3, 7),
                        _loot_item("latexcraft:elastium_sheet", 10, 3, 7),
                        _loot_item("latexcraft:ferro_polymer_plate", 10, 2, 5),
                        _loot_item("latexcraft:vulcanizer_hardened_core", 9, 2, 4),
                        _loot_item("latexcraft:rubber_steel_ingot", 11, 4, 9),
                        _loot_item("latexcraft:v3_decor_cracked_vault_lockbox", 5, 1, 2),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        _loot_item("minecraft:diamond", 8, 2, 5),
                        _loot_item("minecraft:netherite_scrap", 4, 1, 2),
                        _loot_item("minecraft:golden_apple", 7, 1, 3),
                        _loot_item("minecraft:enchanted_golden_apple", 2),
                        _loot_item("minecraft:iron_block", 9, 1, 3),
                    ],
                },
            ],
        },
        f"{S_CONTAIN}_lab": {
            "type": "minecraft:chest",
            "random_sequence": LOOT_CONTAIN_LAB,
            "pools": [
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 3},
                    "entries": [
                        _loot_item("latexcraft:chrome_ferrite_ingot", 11, 3, 7),
                        _loot_item("latexcraft:refined_silicone", 10, 3, 7),
                        _loot_item("latexcraft:vulcanizer_rubber_sheet", 10, 3, 8),
                        _loot_item("latexcraft:polymer_extruder_cable", 9, 3, 8),
                        _loot_item("latexcraft:latex_tank_small", 5, 1, 2),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 2, "max": 4},
                    "entries": [
                        _loot_item("latexcraft:filter_cartridge", 9, 2, 4),
                        _loot_item("latexcraft:molten_foundry_structural_beam", 8, 3, 6),
                        _loot_item("latexcraft:v3_decor_specimen_tube", 6, 1, 2),
                        _loot_item("latexcraft:v3_decor_hazard_beacon", 6, 1, 2),
                        _loot_item("latexcraft:v3_struct_ribbed_bulkhead", 8, 6, 14),
                    ],
                },
                {
                    "rolls": {"type": "minecraft:uniform", "min": 1, "max": 3},
                    "entries": [
                        _loot_item("minecraft:redstone_block", 8, 1, 3),
                        _loot_item("minecraft:diamond", 6, 1, 3),
                        _loot_item("minecraft:golden_apple", 6, 1, 2),
                    ],
                },
            ],
        },
    }
    return tables


# ---------------------------------------------------------------------------
# Worldgen JSON Builders (Template Pools, Structures, Structure Set, Fragment)
# ---------------------------------------------------------------------------

def _single_pool(location: str) -> dict[str, Any]:
    return {
        "fallback": "minecraft:empty",
        "elements": [
            {
                "weight": 1,
                "element": {
                    "element_type": "minecraft:single_pool_element",
                    "location": location,
                    "processors": {"processors": []},
                    "projection": "rigid",
                },
            }
        ],
    }


def _spawn_entry(entity_id: str, weight: int, mn: int, mx: int) -> dict[str, Any]:
    count: Any = mn if mn == mx else {"type": "minecraft:uniform", "min_inclusive": mn, "max_inclusive": mx}
    return {"type": entity_id, "count": count, "weight": weight}


def build_worldgen_jsons() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    pools: dict[str, dict[str, Any]] = {
        # 1. Obsidian Spire Citadel (10 pools -> 10 pieces)
        f"{S_CITADEL}_start": _single_pool(f"{MOD_ID}:{S_CITADEL}_core"),
        f"{S_CITADEL}_crown": _single_pool(f"{MOD_ID}:{S_CITADEL}_crown"),
        f"{S_CITADEL}_bridge_south": _single_pool(f"{MOD_ID}:{S_CITADEL}_bridge_south"),
        f"{S_CITADEL}_bridge_north": _single_pool(f"{MOD_ID}:{S_CITADEL}_bridge_north"),
        f"{S_CITADEL}_bridge_west": _single_pool(f"{MOD_ID}:{S_CITADEL}_bridge_west"),
        f"{S_CITADEL}_bridge_east": _single_pool(f"{MOD_ID}:{S_CITADEL}_bridge_east"),
        f"{S_CITADEL}_south_gatehouse": _single_pool(f"{MOD_ID}:{S_CITADEL}_south_gatehouse"),
        f"{S_CITADEL}_north_treasury": _single_pool(f"{MOD_ID}:{S_CITADEL}_north_treasury"),
        f"{S_CITADEL}_west_foundry_spire": _single_pool(f"{MOD_ID}:{S_CITADEL}_west_foundry_spire"),
        f"{S_CITADEL}_east_watch_belfry": _single_pool(f"{MOD_ID}:{S_CITADEL}_east_watch_belfry"),
        # 2. Abyssal Mega-Temple (9 pools -> 9 pieces)
        f"{S_ABYSSAL}_start": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_dome_core"),
        f"{S_ABYSSAL}_gallery_south": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_gallery_south"),
        f"{S_ABYSSAL}_gallery_north": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_gallery_north"),
        f"{S_ABYSSAL}_gallery_west": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_gallery_west"),
        f"{S_ABYSSAL}_gallery_east": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_gallery_east"),
        f"{S_ABYSSAL}_south_vestibule": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_south_vestibule"),
        f"{S_ABYSSAL}_north_reliquary": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_north_reliquary"),
        f"{S_ABYSSAL}_west_conservatory": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_west_conservatory"),
        f"{S_ABYSSAL}_east_observatory": _single_pool(f"{MOD_ID}:{S_ABYSSAL}_east_observatory"),
        # 3. Containment Complex (9 pools -> 9 pieces)
        f"{S_CONTAIN}_start": _single_pool(f"{MOD_ID}:{S_CONTAIN}_hub"),
        f"{S_CONTAIN}_airlock_south": _single_pool(f"{MOD_ID}:{S_CONTAIN}_airlock_south"),
        f"{S_CONTAIN}_airlock_north": _single_pool(f"{MOD_ID}:{S_CONTAIN}_airlock_north"),
        f"{S_CONTAIN}_airlock_west": _single_pool(f"{MOD_ID}:{S_CONTAIN}_airlock_west"),
        f"{S_CONTAIN}_airlock_east": _single_pool(f"{MOD_ID}:{S_CONTAIN}_airlock_east"),
        f"{S_CONTAIN}_south_gatehouse": _single_pool(f"{MOD_ID}:{S_CONTAIN}_south_gatehouse"),
        f"{S_CONTAIN}_north_vault": _single_pool(f"{MOD_ID}:{S_CONTAIN}_north_vault"),
        f"{S_CONTAIN}_west_specimen_lab": _single_pool(f"{MOD_ID}:{S_CONTAIN}_west_specimen_lab"),
        f"{S_CONTAIN}_east_machine_bay": _single_pool(f"{MOD_ID}:{S_CONTAIN}_east_machine_bay"),
    }

    structures: dict[str, dict[str, Any]] = {
        S_CITADEL: {
            "type": "minecraft:jigsaw",
            "biomes": f"#{MOD_ID}:has_structure/{S_CITADEL}",
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": 96,
            "project_start_to_heightmap": "WORLD_SURFACE_WG",
            "size": 3,
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "full",
                    "spawns": [
                        _spawn_entry("latexcraft:spire_sentinel", 10, 1, 2),
                        _spawn_entry("latexcraft:vulcanized_juggernaut", 6, 1, 1),
                        _spawn_entry("latexcraft:obsidian_gargoyle_stalker", 9, 1, 2),
                        _spawn_entry("latexcraft:crimson_tendril_weaver", 7, 1, 1),
                        _spawn_entry("latexcraft:abyssal_magma_salamander", 8, 1, 2),
                    ],
                }
            },
            "start_height": {"absolute": -6},
            "start_pool": f"{MOD_ID}:{S_CITADEL}_start",
            "step": "surface_structures",
            "terrain_adaptation": "beard_thin",
            "use_expansion_hack": False,
        },
        S_ABYSSAL: {
            "type": "minecraft:jigsaw",
            "biomes": f"#{MOD_ID}:has_structure/{S_ABYSSAL}",
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": 96,
            "project_start_to_heightmap": "OCEAN_FLOOR_WG",
            "size": 3,
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "full",
                    "spawns": [
                        _spawn_entry("latexcraft:abyssal_kraken_spawn", 10, 1, 2),
                        _spawn_entry("latexcraft:coral_mimic_crab", 9, 1, 2),
                        _spawn_entry("latexcraft:abyssal_goo_hound", 7, 1, 2),
                        _spawn_entry("latexcraft:velvet_lasher_polyp", 6, 1, 1),
                    ],
                },
                "water_creature": {
                    "bounding_box": "full",
                    "spawns": [
                        _spawn_entry("latexcraft:abyssal_angler_leviathan", 8, 1, 1),
                        _spawn_entry("latexcraft:obsidian_eel_serpent", 8, 1, 2),
                        _spawn_entry("latexcraft:goo_jellyfish", 10, 1, 2),
                        _spawn_entry("latexcraft:abyssal_seahorse_drake", 7, 1, 2),
                    ],
                },
            },
            "start_height": {"absolute": -6},
            "start_pool": f"{MOD_ID}:{S_ABYSSAL}_start",
            "step": "surface_structures",
            "terrain_adaptation": "beard_thin",
            "use_expansion_hack": False,
        },
        S_CONTAIN: {
            "type": "minecraft:jigsaw",
            "biomes": f"#{MOD_ID}:has_structure/{S_CONTAIN}",
            "liquid_settings": "ignore_waterlogging",
            "max_distance_from_center": 96,
            "project_start_to_heightmap": "WORLD_SURFACE_WG",
            "size": 3,
            "spawn_overrides": {
                "monster": {
                    "bounding_box": "full",
                    "spawns": [
                        _spawn_entry("latexcraft:spire_sentinel", 10, 1, 2),
                        _spawn_entry("latexcraft:latex_drone", 9, 1, 2),
                        _spawn_entry("latexcraft:vulcanized_juggernaut", 6, 1, 1),
                        _spawn_entry("latexcraft:amethyst_mimic_sentinel", 8, 1, 2),
                        _spawn_entry("latexcraft:prismatic_crystal_wraith", 7, 1, 1),
                    ],
                }
            },
            "start_height": {"absolute": -6},
            "start_pool": f"{MOD_ID}:{S_CONTAIN}_start",
            "step": "surface_structures",
            "terrain_adaptation": "beard_thin",
            "use_expansion_hack": False,
        },
    }

    structure_set = {
        "placement": {
            "type": "minecraft:random_spread",
            "exclusion_zone": {
                "chunk_count": 8,
                "other_set": f"{MOD_ID}:mega_boss_dungeons",
            },
            "salt": STRUCTURE_SET_SALT,
            "separation": STRUCTURE_SET_SEPARATION,
            "spacing": STRUCTURE_SET_SPACING,
        },
        "structures": [
            {"structure": f"{MOD_ID}:{S_CITADEL}", "weight": 1},
            {"structure": f"{MOD_ID}:{S_ABYSSAL}", "weight": 1},
            {"structure": f"{MOD_ID}:{S_CONTAIN}", "weight": 1},
        ],
    }

    return pools, structures, structure_set


# ---------------------------------------------------------------------------
# Exhaustive Static, 4-Rotation, Watertight & 3D Jigsaw Assembly Verifier
# ---------------------------------------------------------------------------

def _rotate_pos(x: int, y: int, z: int, sx: int, sz: int, rot: int) -> tuple[int, int, int]:
    rot %= 4
    if rot == 0:
        return (x, y, z)
    if rot == 1:  # 90 deg CW: (x, z) -> (sz - 1 - z, x)
        return (sz - 1 - z, y, x)
    if rot == 2:  # 180 deg
        return (sx - 1 - x, y, sz - 1 - z)
    # 270 deg CW: (x, z) -> (z, sx - 1 - x)
    return (z, y, sx - 1 - x)


def _rotate_dir(d: str, rot: int) -> str:
    for _ in range(rot % 4):
        d = CW_ROTATE[d]
    return d


def _rotate_orientation(orient: str, rot: int) -> str:
    front, top = orient.split("_", 1)
    return f"{_rotate_dir(front, rot)}_{_rotate_dir(top, rot)}"


def _rotate_props(props: dict[str, str], rot: int) -> dict[str, str]:
    rot %= 4
    if rot == 0 or not props:
        return dict(props)
    out = dict(props)
    if "facing" in out and out["facing"] in ("north", "south", "east", "west"):
        out["facing"] = _rotate_dir(out["facing"], rot)
    if "orientation" in out:
        out["orientation"] = _rotate_orientation(out["orientation"], rot)
    if "axis" in out and out["axis"] in ("x", "z") and rot % 2 == 1:
        out["axis"] = "z" if out["axis"] == "x" else "x"
    if all(d in out for d in ("north", "east", "south", "west")):
        old = {d: out[d] for d in ("north", "east", "south", "west")}
        for d in ("north", "east", "south", "west"):
            out[_rotate_dir(d, rot)] = old[d]
    return out


def verify_piece_integrity(piece: PieceBuilder, *, is_abyssal: bool) -> dict[str, Any]:
    """Enforces 0 floating blocks, 0 invalid props, 0 unframed doors, 0 unbacked wall props, watertightness & 4-rot."""
    errors: list[str] = []
    piece.finalize_connections()

    # 1. Verify live blockstate existence on disk for every latexcraft:* block in grid
    bs_dir = ASSETS_ROOT / "blockstates"
    used_blocks: set[str] = set()
    chest_tables: list[str] = []
    spawner_entities: list[str] = []

    for (x, y, z), (bid, props, be) in piece.grid.items():
        used_blocks.add(bid)
        if bid.startswith(f"{MOD_ID}:"):
            stem = bid.split(":", 1)[1]
            if not (bs_dir / f"{stem}.json").is_file():
                errors.append(f"{piece.name}: unknown latexcraft block '{bid}' (missing blockstate JSON)")
        if bid == "minecraft:chest":
            if not be or "LootTable" not in be:
                errors.append(f"{piece.name}: chest missing LootTable at {(x, y, z)}")
            else:
                chest_tables.append(str(be["LootTable"].value))
            if not piece._is_full_solid(x, y - 1, z):
                errors.append(f"{piece.name}: chest at {(x, y, z)} not on full solid floor")
            above = piece.get_id(x, y + 1, z)
            if above not in (None, "minecraft:air", "latexcraft:v3_struct_abyssal_dome_glass", "latexcraft:v3_struct_armored_blast_window"):
                errors.append(f"{piece.name}: chest blocked above at {(x, y, z)} by {above}")
        elif bid == "minecraft:spawner":
            if not be or "SpawnData" not in be:
                errors.append(f"{piece.name}: spawner missing SpawnData at {(x, y, z)}")
            else:
                ent = str(be["SpawnData"].value["entity"].value["id"].value)
                spawner_entities.append(ent)
            if not piece._is_full_solid(x, y - 1, z):
                errors.append(f"{piece.name}: spawner at {(x, y, z)} not on full solid floor")
        elif bid == "latexcraft:v3_decor_bulkhead_door":
            if props.get("half") == "lower":
                up = piece.get(x, y + 1, z)
                if up is None or up[0] != bid or up[1].get("half") != "upper":
                    errors.append(f"{piece.name}: unpaired bulkhead_door lower at {(x, y, z)}")
                if not piece._is_full_solid(x, y - 1, z):
                    errors.append(f"{piece.name}: bulkhead_door at {(x, y, z)} on non-full floor")
                if not piece._is_full_solid(x, y + 2, z):
                    errors.append(f"{piece.name}: bulkhead_door at {(x, y, z)} missing solid lintel")
                f = props["facing"]
                perp = ((-1, 0), (1, 0)) if f in ("north", "south") else ((0, -1), (0, 1))
                for px, pz in perp:
                    nb_l = piece.get_id(x + px, y, z + pz)
                    if nb_l != bid and not piece._is_full_solid(x + px, y, z + pz):
                        errors.append(f"{piece.name}: unframed bulkhead_door at {(x, y, z)} side {(px, pz)}={nb_l}")
        elif bid in WALL_MOUNTED_DECOR:
            back = OPPOSITE_DIR[props["facing"]]
            dx, dy, dz = DIR_DELTA[back]
            if not piece._is_full_solid(x + dx, y + dy, z + dz):
                errors.append(f"{piece.name}: wall-mounted {bid} at {(x, y, z)} facing={props['facing']} lacks solid backing")
        elif bid in HANGING_DECOR:
            above = piece.get_id(x, y + 1, z)
            if above != "minecraft:iron_chain" and not piece._is_full_solid(x, y + 1, z):
                errors.append(f"{piece.name}: hanging {bid} at {(x, y, z)} lacks ceiling anchor (above={above})")
        elif bid in WALL_BLOCKS or (bid.startswith("latexcraft:v3_decor_") and bid not in (
            "latexcraft:v3_decor_pressurized_pipe", "latexcraft:v3_decor_industrial_floor_grate",
            "latexcraft:v3_decor_bulkhead_door",
        ) and bid not in WALL_MOUNTED_DECOR and bid not in HANGING_DECOR):
            # Ground-placed decor/walls must rest on a full solid cube
            if not piece._is_full_solid(x, y - 1, z):
                errors.append(f"{piece.name}: ground prop/wall {bid} at {(x, y, z)} rests on non-full block {piece.get_id(x, y - 1, z)}")
        elif bid.endswith("_stairs") and props.get("half") == "bottom":
            for dy in (1, 2):
                ab = piece.get_id(x, y + dy, z)
                if ab not in (None, "minecraft:air"):
                    errors.append(f"{piece.name}: bottom stair headroom blocked at {(x, y, z)} y+{dy} by {ab}")

    # 2. 6-Neighbor Connected Component BFS from y=0 (ZERO floating/disconnected blocks!)
    non_air = {
        pos for pos, (bid, _, _) in piece.grid.items()
        if bid not in ("minecraft:air", "minecraft:structure_void")
    }
    visited = {pos for pos in non_air if pos[1] == 0}
    if not visited:
        errors.append(f"{piece.name}: missing y=0 foundation!")
    q = collections.deque(visited)
    while q:
        cx, cy, cz = q.popleft()
        for dx, dy, dz in DIR_DELTA.values():
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in non_air and nb not in visited:
                visited.add(nb)
                q.append(nb)
    floating = non_air - visited
    if floating:
        sample = sorted(floating)[:6]
        errors.append(f"{piece.name}: {len(floating)} floating/disconnected blocks! sample={[(p, piece.get_id(*p)) for p in sample]}")

    # 3. Abyssal Strict Fluid-Logging & Watertight Dome Check!
    if is_abyssal:
        # Check that NO minecraft:air block touches an omitted (exterior ocean) cell, and any exterior
        # non-full decor/flora/spire adjacent to omitted space is strictly fluid-logged (latex_fluid=black_latex)!
        for (x, y, z), (bid, props, _) in piece.grid.items():
            if bid == "minecraft:air":
                for dx, dy, dz in DIR_DELTA.values():
                    nx, ny, nz = x + dx, y + dy, z + dz
                    if piece.in_bounds(nx, ny, nz) and (nx, ny, nz) not in piece.grid:
                        errors.append(f"{piece.name}: WATERTIGHT LEAK! interior air at {(x, y, z)} touches exterior ocean void at {(nx, ny, nz)}")
                        break
            elif bid in AQUATIC_FLUIDLOGGED_DECOR or bid in AQUATIC_FLORA_SINGLE or bid in AQUATIC_FLORA_STACKED:
                touches_exterior = any(
                    not piece.in_bounds(x + dx, y + dy, z + dz) or (x + dx, y + dy, z + dz) not in piece.grid
                    for dx, dy, dz in DIR_DELTA.values()
                )
                if touches_exterior and props.get("latex_fluid") != "black_latex":
                    errors.append(f"{piece.name}: exterior submerged {bid} at {(x, y, z)} not black_latex fluid-logged ({props})")

    # 4. 4-Rotation Invariance Check (0/90/180/270 deg)
    for rot in range(1, 4):
        seen: set[tuple[int, int, int]] = set()
        rsx = piece.sx if rot % 2 == 0 else piece.sz
        rsz = piece.sz if rot % 2 == 0 else piece.sx
        for (x, y, z), (bid, props, _) in piece.grid.items():
            rx, ry, rz = _rotate_pos(x, y, z, piece.sx, piece.sz, rot)
            if not (0 <= rx < rsx and 0 <= ry < piece.sy and 0 <= rz < rsz):
                errors.append(f"{piece.name}: rot={rot*90} out of bounds {(rx, ry, rz)}")
            if (rx, ry, rz) in seen:
                errors.append(f"{piece.name}: rot={rot*90} coordinate collision {(rx, ry, rz)}")
            seen.add((rx, ry, rz))
            rp = _rotate_props(props, rot)
            schema = VALID_EXACT_PROPS[bid]
            for k, v in rp.items():
                if v not in schema[k]:
                    errors.append(f"{piece.name}: rot={rot*90} invalid rotated prop {k}={v} on {bid}")

    if errors:
        raise AssertionError("\n".join(errors[:25]))

    return {
        "name": piece.name,
        "size": [piece.sx, piece.sy, piece.sz],
        "blocks": len(non_air),
        "chests": len(chest_tables),
        "chest_tables": sorted(set(chest_tables)),
        "spawners": len(spawner_entities),
        "spawner_entities": sorted(set(spawner_entities)),
        "unique_blocks": len(used_blocks),
    }


def simulate_jigsaw_assembly(
    struct_id: str,
    start_pool: str,
    pools: dict[str, dict[str, Any]],
    pieces_by_loc: dict[str, PieceBuilder],
    max_depth: int = 3,
) -> dict[str, Any]:
    """Full 3D MC 26.4 Jigsaw assembly simulator verifying 0 bbox overlaps, portal alignment & assembled span."""
    start_loc = pools[start_pool]["elements"][0]["element"]["location"]
    start_piece = pieces_by_loc[start_loc]

    # Placed piece record: (loc, origin_xyz, rot, piece, world_jigsaws)
    def extract_jigsaws(piece: PieceBuilder, origin: tuple[int, int, int], rot: int) -> list[dict[str, Any]]:
        ox, oy, oz = origin
        out = []
        for (x, y, z), (bid, props, be) in piece.grid.items():
            if bid != "minecraft:jigsaw" or be is None:
                continue
            rx, ry, rz = _rotate_pos(x, y, z, piece.sx, piece.sz, rot)
            orient = _rotate_orientation(props["orientation"], rot)
            front, top = orient.split("_", 1)
            out.append({
                "world_pos": (ox + rx, oy + ry, oz + rz),
                "local_pos": (rx, ry, rz),
                "front": front,
                "top": top,
                "name": str(be["name"].value),
                "target": str(be["target"].value),
                "pool": str(be["pool"].value),
                "joint": str(be["joint"].value),
            })
        return out

    def bbox(piece: PieceBuilder, origin: tuple[int, int, int], rot: int) -> tuple[int, int, int, int, int, int]:
        ox, oy, oz = origin
        rsx = piece.sx if rot % 2 == 0 else piece.sz
        rsz = piece.sz if rot % 2 == 0 else piece.sx
        return (ox, oy, oz, ox + rsx - 1, oy + piece.sy - 1, oz + rsz - 1)

    def overlaps(a: tuple[int, int, int, int, int, int], b: tuple[int, int, int, int, int, int]) -> bool:
        return not (a[3] < b[0] or b[3] < a[0] or a[4] < b[1] or b[4] < a[1] or a[5] < b[2] or b[5] < a[2])

    placed: list[dict[str, Any]] = []
    bboxes: list[tuple[int, int, int, int, int, int]] = []
    world_blocks: dict[tuple[int, int, int], str] = {}

    def commit(loc: str, origin: tuple[int, int, int], rot: int, depth: int) -> dict[str, Any]:
        p = pieces_by_loc[loc]
        bb = bbox(p, origin, rot)
        for idx, eb in enumerate(bboxes):
            if overlaps(bb, eb):
                raise AssertionError(f"[{struct_id}] Bounding-box overlap between {loc} {bb} and {placed[idx]['loc']} {eb}!")
        bboxes.append(bb)
        jgs = extract_jigsaws(p, origin, rot)
        rec = {"loc": loc, "origin": origin, "rot": rot, "depth": depth, "bbox": bb, "jigsaws": jgs, "piece": p}
        placed.append(rec)
        ox, oy, oz = origin
        for (x, y, z), (bid, _, _) in p.grid.items():
            rx, ry, rz = _rotate_pos(x, y, z, p.sx, p.sz, rot)
            world_blocks[(ox + rx, oy + ry, oz + rz)] = bid
        return rec

    q = collections.deque([commit(start_loc, (0, 0, 0), 0, 0)])
    while q:
        cur = q.popleft()
        if cur["depth"] >= max_depth:
            continue
        for j in cur["jigsaws"]:
            if j["pool"] == "minecraft:empty":
                continue
            pool_key = j["pool"].split(":", 1)[1]
            if pool_key not in pools:
                raise AssertionError(f"[{struct_id}] Missing target template_pool: {j['pool']}")
            child_loc = pools[pool_key]["elements"][0]["element"]["location"]
            child_piece = pieces_by_loc[child_loc]

            dx, dy, dz = DIR_DELTA[j["front"]]
            tx, ty, tz = j["world_pos"][0] + dx, j["world_pos"][1] + dy, j["world_pos"][2] + dz
            need_front = OPPOSITE_DIR[j["front"]]

            matched = False
            for rot in range(4):
                cjgs = extract_jigsaws(child_piece, (0, 0, 0), rot)
                for cj in cjgs:
                    if cj["name"] != j["target"] or cj["front"] != need_front:
                        continue
                    if j["front"] in ("up", "down") and j["joint"] == "aligned" and cj["top"] != j["top"]:
                        continue
                    lx, ly, lz = cj["local_pos"]
                    origin = (tx - lx, ty - ly, tz - lz)
                    q.append(commit(child_loc, origin, rot, cur["depth"] + 1))
                    matched = True
                    break
                if matched:
                    break
            if not matched:
                raise AssertionError(f"[{struct_id}] Failed to match Jigsaw {j} -> {child_loc}!")

    min_x = min(bb[0] for bb in bboxes)
    min_y = min(bb[1] for bb in bboxes)
    min_z = min(bb[2] for bb in bboxes)
    max_x = max(bb[3] for bb in bboxes)
    max_y = max(bb[4] for bb in bboxes)
    max_z = max(bb[5] for bb in bboxes)
    span = (max_x - min_x + 1, max_y - min_y + 1, max_z - min_z + 1)

    return {
        "struct_id": struct_id,
        "assembled_pieces": len(placed),
        "span": span,
        "min_corner": (min_x, min_y, min_z),
        "max_corner": (max_x, max_y, max_z),
        "placed": placed,
        "world_blocks": world_blocks,
    }


def render_qa_previews(assemblies: list[dict[str, Any]]) -> None:
    """Renders top-down & cross-section QA contact previews into build/qa_colossal_megas/ if Pillow is available."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return

    out_dir = MOD_ROOT / "build" / "qa_colossal_megas"
    out_dir.mkdir(parents=True, exist_ok=True)

    def color_for(bid: str) -> tuple[int, int, int]:
        if "molten_latex_block" in bid:
            return (255, 78, 28)
        if "liquid_goo_block" in bid:
            return (54, 232, 224)
        if "abyssal_dome_glass" in bid:
            return (62, 188, 214)
        if "armored_blast_window" in bid:
            return (96, 152, 198)
        if "sunken_phosphor" in bid or "coral_veined" in bid:
            return (36, 110, 128)
        if "opalescent" in bid or "luminous_mosaic" in bid or "jelly_lantern" in bid:
            return (110, 236, 226)
        if "crimson_rune" in bid or "crimson_led" in bid or "brazier_crimson" in bid:
            return (220, 44, 72)
        if "led_strip" in bid or "specimen_tube" in bid or "sonar_buoy" in bid:
            return (46, 226, 238)
        if "hazard" in bid:
            return (236, 188, 36)
        if "molten_veined" in bid or "molten_grouted" in bid:
            return (148, 48, 36)
        if "obsidian" in bid or "caldera" in bid or "temple_monolith" in bid:
            return (44, 34, 56)
        if "spire" in bid or "gem_" in bid:
            return (218, 96, 214)
        if "ribbed_bulkhead" in bid or "riveted_ferro" in bid or "citadel_reinforced" in bid:
            return (116, 124, 138)
        if "chrome_deck" in bid:
            return (168, 178, 190)
        if "chest" in bid:
            return (245, 198, 56)
        if "spawner" in bid:
            return (180, 40, 220)
        if "pressurized_pipe" in bid:
            return (78, 194, 168)
        return (88, 86, 102)

    for asm in assemblies:
        sid = asm["struct_id"]
        wb: dict[tuple[int, int, int], str] = asm["world_blocks"]
        min_x, min_y, min_z = asm["min_corner"]
        max_x, max_y, max_z = asm["max_corner"]
        sx, sy, sz = asm["span"]
        scale = 4
        # Top-down + North-South Slice side-by-side
        img_w = (sx + sz + 12) * scale
        img_h = max(sz, sy) * scale + 36
        img = Image.new("RGB", (img_w, img_h), (14, 14, 22))
        draw = ImageDraw.Draw(img)
        draw.text((8, 6), f"{sid} | {asm['assembled_pieces']} pieces | {sx}x{sy}x{sz}", fill=(230, 235, 245))

        # Top-down highest non-air voxel map
        for z in range(min_z, max_z + 1):
            for x in range(min_x, max_x + 1):
                for y in range(max_y, min_y - 1, -1):
                    bid = wb.get((x, y, z))
                    if bid and bid not in ("minecraft:air", "minecraft:structure_void", "minecraft:jigsaw"):
                        c = color_for(bid)
                        shade = 0.65 + 0.35 * ((y - min_y) / max(1, sy - 1))
                        col = tuple(min(255, int(ch * shade)) for ch in c)
                        px = (x - min_x + 3) * scale
                        py = (z - min_z) * scale + 26
                        draw.rectangle([px, py, px + scale - 1, py + scale - 1], fill=col)
                        break

        # Cross-section elevation along central X plane (looking West->East, showing full silhouette!)
        off_x = (sx + 8) * scale
        for y in range(min_y, max_y + 1):
            for z in range(min_z, max_z + 1):
                # Projection silhouette + interior highlight
                chosen = None
                for x in range(min_x, max_x + 1):
                    bid = wb.get((x, y, z))
                    if bid and bid not in ("minecraft:air", "minecraft:structure_void", "minecraft:jigsaw"):
                        chosen = bid
                        if "molten_latex_block" in bid or "abyssal_dome_glass" in bid or "hazard" in bid:
                            break
                if chosen:
                    col = color_for(chosen)
                    px = off_x + (z - min_z) * scale
                    py = (max_y - y) * scale + 26
                    draw.rectangle([px, py, px + scale - 1, py + scale - 1], fill=col)

        img.save(out_dir / f"{sid}_preview.png")


# ---------------------------------------------------------------------------
# Main Generation Pipeline
# ---------------------------------------------------------------------------

def main() -> None:
    # 1. Build all 28 Jigsaw pieces across the 3 Colossal Megastructures
    citadel_pieces: list[PieceBuilder] = [
        build_citadel_core(),
        build_citadel_crown(),
        build_citadel_bridge("south", f"{MOD_ID}:{S_CITADEL}_south_gatehouse", style=0),
        build_citadel_bridge("north", f"{MOD_ID}:{S_CITADEL}_north_treasury", style=1),
        build_citadel_bridge("west", f"{MOD_ID}:{S_CITADEL}_west_foundry_spire", style=0),
        build_citadel_bridge("east", f"{MOD_ID}:{S_CITADEL}_east_watch_belfry", style=1),
        build_citadel_gatehouse(),
        build_citadel_treasury(),
        build_citadel_wing_spire("west_foundry_spire", is_foundry=True),
        build_citadel_wing_spire("east_watch_belfry", is_foundry=False),
    ]

    abyssal_pieces: list[PieceBuilder] = [
        build_abyssal_dome_core(),
        build_abyssal_gallery("south", f"{MOD_ID}:{S_ABYSSAL}_south_vestibule"),
        build_abyssal_gallery("north", f"{MOD_ID}:{S_ABYSSAL}_north_reliquary"),
        build_abyssal_gallery("west", f"{MOD_ID}:{S_ABYSSAL}_west_conservatory"),
        build_abyssal_gallery("east", f"{MOD_ID}:{S_ABYSSAL}_east_observatory"),
        build_abyssal_south_vestibule(),
        build_abyssal_satellite_dome("north_reliquary", 17, 17, role="reliquary"),
        build_abyssal_satellite_dome("west_conservatory", 15, 15, role="conservatory"),
        build_abyssal_satellite_dome("east_observatory", 15, 15, role="observatory"),
    ]

    containment_pieces: list[PieceBuilder] = [
        build_containment_hub(),
        build_containment_airlock("south", f"{MOD_ID}:{S_CONTAIN}_south_gatehouse", crimson=False),
        build_containment_airlock("north", f"{MOD_ID}:{S_CONTAIN}_north_vault", crimson=True),
        build_containment_airlock("west", f"{MOD_ID}:{S_CONTAIN}_west_specimen_lab", crimson=False),
        build_containment_airlock("east", f"{MOD_ID}:{S_CONTAIN}_east_machine_bay", crimson=False),
        build_containment_gatehouse(),
        build_containment_vault(),
        build_containment_wing("west_specimen_lab", is_lab=True),
        build_containment_wing("east_machine_bay", is_lab=False),
    ]

    all_pieces: list[tuple[PieceBuilder, bool]] = (
        [(p, False) for p in citadel_pieces]
        + [(p, True) for p in abyssal_pieces]
        + [(p, False) for p in containment_pieces]
    )

    # 2. Validate every piece & save deterministic MC 26.4 .nbt files
    pieces_by_loc: dict[str, PieceBuilder] = {}
    piece_stats: dict[str, dict[str, Any]] = {}
    referenced_loot: set[str] = set()
    for p, is_aby in all_pieces:
        st = verify_piece_integrity(p, is_abyssal=is_aby)
        piece_stats[p.name] = st
        referenced_loot.update(st["chest_tables"])
        pieces_by_loc[f"{MOD_ID}:{p.name}"] = p
        p.save(STRUCT_DIR / f"{p.name}.nbt")

    # 3. Write MC 26.4 Chest Loot Tables & verify zero orphans / zero duplicates / zero invalid items
    loot_tables = build_loot_tables()
    item_dir = ASSETS_ROOT / "items"
    for lt_name, lt_doc in loot_tables.items():
        full_lt = f"{MOD_ID}:chests/{lt_name}"
        assert full_lt in referenced_loot, f"Orphan chest loot table not placed in any .nbt: {full_lt}"
        seen_across_pools: set[str] = set()
        for pi, pool in enumerate(lt_doc["pools"]):
            for entry in pool["entries"]:
                item_id = entry["name"]
                assert item_id not in seen_across_pools, f"Duplicate item {item_id} in {lt_name}"
                seen_across_pools.add(item_id)
                assert item_id != "latexcraft:latex_tree_seeds", f"Boss seed leaked in {lt_name}"
                if item_id.startswith(f"{MOD_ID}:"):
                    stem = item_id.split(":", 1)[1]
                    assert (item_dir / f"{stem}.json").is_file(), f"Unknown item {item_id} in {lt_name}"
        write_json_utf8(LOOT_CHEST_DIR / f"{lt_name}.json", lt_doc)

    # 4. Write Template Pools, Structures, Structure Set & Exclusive Biome Tags
    pools, structures, structure_set = build_worldgen_jsons()
    for pool_id, pool_doc in pools.items():
        write_json_utf8(POOL_DIR / f"{pool_id}.json", pool_doc)
    for struct_id, struct_doc in structures.items():
        write_json_utf8(WORLDGEN_STRUCT_DIR / f"{struct_id}.json", struct_doc)
    write_json_utf8(WORLDGEN_SET_DIR / f"{STRUCTURE_SET_ID}.json", structure_set)

    biome_map = {
        S_CITADEL: BIOMES_CITADEL,
        S_ABYSSAL: BIOMES_ABYSSAL,
        S_CONTAIN: BIOMES_CONTAIN,
    }
    for sid, b_list in biome_map.items():
        write_json_utf8(BIOME_TAG_DIR / f"{sid}.json", {"replace": False, "values": sorted(b_list)})

    # 5. Full 3D Jigsaw Assembly Simulation across all 3 Colossal Megastructures
    asm_citadel = simulate_jigsaw_assembly(S_CITADEL, f"{S_CITADEL}_start", pools, pieces_by_loc, max_depth=3)
    asm_abyssal = simulate_jigsaw_assembly(S_ABYSSAL, f"{S_ABYSSAL}_start", pools, pieces_by_loc, max_depth=3)
    asm_contain = simulate_jigsaw_assembly(S_CONTAIN, f"{S_CONTAIN}_start", pools, pieces_by_loc, max_depth=3)
    assemblies = [asm_citadel, asm_abyssal, asm_contain]

    assert asm_citadel["assembled_pieces"] == 10, f"Expected 10 citadel pieces, got {asm_citadel['assembled_pieces']}"
    assert asm_abyssal["assembled_pieces"] == 9, f"Expected 9 abyssal pieces, got {asm_abyssal['assembled_pieces']}"
    assert asm_contain["assembled_pieces"] == 9, f"Expected 9 containment pieces, got {asm_contain['assembled_pieces']}"

    # 6. Write Wave 2 Fragment: tools/v3_fragments/lc2_str_colossal_2.json
    fragment = {
        "schema_version": 1,
        "worker": "lc2-str-colossal-2",
        "tags": {
            f"{MOD_ID}:worldgen/biome/has_structure/{S_CITADEL}": sorted(BIOMES_CITADEL),
            f"{MOD_ID}:worldgen/biome/has_structure/{S_ABYSSAL}": sorted(BIOMES_ABYSSAL),
            f"{MOD_ID}:worldgen/biome/has_structure/{S_CONTAIN}": sorted(BIOMES_CONTAIN),
            f"{MOD_ID}:worldgen/structure/v3_colossal_megas": [
                f"{MOD_ID}:{S_CITADEL}",
                f"{MOD_ID}:{S_ABYSSAL}",
                f"{MOD_ID}:{S_CONTAIN}",
            ],
            f"{MOD_ID}:worldgen/structure/v3_colossal_structures": [
                f"{MOD_ID}:{S_CITADEL}",
                f"{MOD_ID}:{S_ABYSSAL}",
                f"{MOD_ID}:{S_CONTAIN}",
            ],
        },
        "structure_metadata": {
            "tier": "colossal",
            "structure_set": f"{MOD_ID}:{STRUCTURE_SET_ID}",
            "spacing": STRUCTURE_SET_SPACING,
            "separation": STRUCTURE_SET_SEPARATION,
            "salt": STRUCTURE_SET_SALT,
            "structures": [
                {
                    "id": f"{MOD_ID}:{S_CITADEL}",
                    "pieces": asm_citadel["assembled_pieces"],
                    "assembled_footprint": list(asm_citadel["span"]),
                    "heightmap": "WORLD_SURFACE_WG",
                    "start_height": -6,
                    "biomes_tag": f"#{MOD_ID}:has_structure/{S_CITADEL}",
                    "loot_tables": [LOOT_CITADEL_TREASURY, LOOT_CITADEL_ARMORY],
                },
                {
                    "id": f"{MOD_ID}:{S_ABYSSAL}",
                    "pieces": asm_abyssal["assembled_pieces"],
                    "assembled_footprint": list(asm_abyssal["span"]),
                    "heightmap": "OCEAN_FLOOR_WG",
                    "start_height": -6,
                    "fluid_logged": True,
                    "biomes_tag": f"#{MOD_ID}:has_structure/{S_ABYSSAL}",
                    "loot_tables": [LOOT_ABYSSAL_SANCTUM, LOOT_ABYSSAL_RELIQUARY],
                },
                {
                    "id": f"{MOD_ID}:{S_CONTAIN}",
                    "pieces": asm_contain["assembled_pieces"],
                    "assembled_footprint": list(asm_contain["span"]),
                    "heightmap": "WORLD_SURFACE_WG",
                    "start_height": -6,
                    "biomes_tag": f"#{MOD_ID}:has_structure/{S_CONTAIN}",
                    "loot_tables": [LOOT_CONTAIN_VAULT, LOOT_CONTAIN_LAB],
                },
            ],
        },
    }
    write_json_utf8(FRAGMENT_PATH, fragment)

    # 7. Render QA visual previews for inspection
    render_qa_previews(assemblies)

    print("=== LatexCraft V3 Colossal Megastructures Generated & Verified ===")
    for asm in assemblies:
        sx, sy, sz = asm["span"]
        print(f"  {asm['struct_id']}: {asm['assembled_pieces']} Jigsaw pieces, assembled {sx}x{sy}x{sz}")
    total_chests = sum(st["chests"] for st in piece_stats.values())
    total_spawners = sum(st["spawners"] for st in piece_stats.values())
    print(f"  Total pieces: {len(all_pieces)}, Total chests: {total_chests}, Total spawners: {total_spawners}")
    print(f"  Structure set: {STRUCTURE_SET_ID} (spacing={STRUCTURE_SET_SPACING}, sep={STRUCTURE_SET_SEPARATION}, salt={STRUCTURE_SET_SALT})")
    print(f"  0 invalid blocks, 0 floating blocks, 0 overlaps, 100% 4-rotation & Abyssal watertight PASS!")


if __name__ == "__main__":
    main()
