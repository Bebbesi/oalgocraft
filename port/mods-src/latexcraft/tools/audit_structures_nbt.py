#!/usr/bin/env python3
"""
Reusable Minecraft 26.4 NBT structure auditor for LatexCraft.

Parses .nbt structure templates using lossless pure-stdlib nbt_io.py and detects:
  1) NON_FULL_FLOOR_SUPPORT   - railings/bars/doors/props/plants above non-full blocks
                                (grates, catwalks, bottom slabs, stairs, carpets, panes, etc.)
  2) ISOLATED_OR_UNFRAMED_DOOR - doors missing flanking wall/frame blocks (like isolated doors
                                in wide openings), missing upper/lower half, missing lintel,
                                non-solid/air floor, or blocked doorway; includes 3x3 cross-section.
  3) FLOATING_PROP            - ground-expected props/doors/furniture/plants above air/fluid,
                                plus detached ceiling-hanging and wall-mounted props.
  4) WALL_OVERLAY_CHECKERBOARD - jarring glowing cracked/veined/infused voronoi-web blocks
                                scattered across clean brick/stone/slate walls in single-block
                                patches or excessive ratios.
  5) STACKED_PLANT_CLIPPING   - tall/stacked plants & mushrooms/vines clipping ceilings/walls/
                                bounds, floating, or seated on unnatural base blocks.
  6) DOUBLE_CHECK_ALL_BLOCKS  - exact alphabetical inventory of all 240 .nbt paths split into
                                4 standalone shards + 2 mega-folder lists, unknown block IDs,
                                unpaired multi-blocks, and top offending block IDs.

Usage:
  python audit_structures_nbt.py
  python audit_structures_nbt.py --shard 1 --strict
  python audit_structures_nbt.py --only latex_prison_fortress.nbt --json-out out.json
"""

from __future__ import annotations

import argparse
import collections
import datetime
import json
import pathlib
import re
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nbt_io  # noqa: E402

MOD_ROOT = SCRIPT_DIR.parent
DEFAULT_STRUCT_DIR = MOD_ROOT / "src" / "main" / "resources" / "data" / "latexcraft" / "structure"
DEFAULT_ASSETS_DIR = MOD_ROOT / "src" / "main" / "resources" / "assets" / "latexcraft"

# Exact mega-folder ownership matching swarm briefs
MEGA_M1_DIRS = [
    "crimson_rose_basilica_ruin",
    "grand_obsidian_viaduct_bridge",
    "mega_abyssal_brood_hive",
    "mega_abyssal_labyrinth_vault",
    "mega_abyssal_trench_cathedral",
    "mega_bioluminescent_geode_basilica",
    "mega_crimson_seraph_sanctuary",
    "mega_grand_latex_refinery_complex",
    "mega_obsidian_eclipse_citadel",
    "mega_obsidian_empress_palace",
]

MEGA_M2_DIRS = [
    "mega_obsidian_sovereign_colosseum",
    "mega_prime_containment_nexus",
    "mega_prismatic_geode_nexus",
    "mega_sunken_sovereign_basilica",
    "mega_velvet_abyss_sanctum",
    "mega_velvet_imperial_palace",
    "mega_vulcanized_titan_foundry",
    "marsh_lantern_pier_village",
    "rubber_harvester_hamlet",
]

# ---------------------------------------------------------------------------
# Block Classification Constants
# ---------------------------------------------------------------------------

AIR_BLOCKS = {
    "minecraft:air",
    "minecraft:cave_air",
    "minecraft:void_air",
}

IGNORED_META_BLOCKS = {
    "minecraft:structure_void",
    "minecraft:jigsaw",
    "minecraft:barrier",
    "minecraft:light",
}

FLUID_BLOCKS = {
    "minecraft:water",
    "minecraft:lava",
    "minecraft:bubble_column",
    "latexcraft:liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:liquid_goo_block",
}

# Glowing voronoi/web cracked & veined wall overlay blocks spotted in screenshots
GLOWING_OVERLAY_BLOCKS = {
    "latexcraft:cracked_amethyst_basalt",
    "latexcraft:cracked_rose_quartz_basalt",
    "latexcraft:goo_infused_basalt",
    "latexcraft:resin_veined_slate",
    "latexcraft:rose_quartz_veined_slate",
}

# Secondary subtle cracked masonry (tracked separately for visibility)
SECONDARY_CRACKED_BLOCKS = {
    "latexcraft:cracked_vulcanized_basalt_bricks",
    "minecraft:cracked_stone_bricks",
    "minecraft:cracked_deepslate_bricks",
    "minecraft:cracked_deepslate_tiles",
    "minecraft:cracked_polished_blackstone_bricks",
    "minecraft:cracked_nether_bricks",
}

MASONRY_PAT = re.compile(
    r"(brick|slate|basalt|obsidian|masonry|stone|cobble|padded_cell_wall|reinforced_prison_wall|"
    r"deepslate|blackstone|quartz|planks|concrete|terracotta|prismarine|andesite|diorite|granite|"
    r"vulcanized|latex_block|rubber_block|steel_block|rubber_waste_rock|striated_rubber_strata|"
    r"padded_latex_block|quilted_obsidian_latex|latex_panel|latex_tiles|citadel_slate|hazard_)"
)

GRATE_CATWALK_BLOCKS = {
    "latexcraft:drain_grate",
    "latexcraft:industrial_catwalk",
    "latexcraft:rubber_steel_grate",
    "latexcraft:bioluminescent_floor_grate",
}

# Full solid cube blocks whose names end in '_wall' (NOT thin fence-like walls!)
FULL_CUBE_WALL_BLOCKS = {
    "latexcraft:reinforced_prison_wall",
    "latexcraft:padded_cell_wall",
}

# Ground-placed floating-on-fluid blocks (valid directly above fluid, invalid above air)
WATER_SURFACE_BLOCKS = {
    "latexcraft:bioluminescent_lily_pad",
    "latexcraft:floating_lotus_lantern",
    "latexcraft:resin_lotus",
    "latexcraft:rubber_lily_cluster",
    "minecraft:lily_pad",
}

# Ceiling-anchored hanging blocks (valid when solid block at y+1 or same chain/vine above)
# Note: bioluminescent_hanging_lantern & dripping_latex_stalactite use hanging=true|false (checked in is_hanging_prop).
HANGING_BLOCKS = {
    "latexcraft:latex_crystal_chandelier",
    "latexcraft:obsidian_rose_chandelier_grand",
    "latexcraft:glowing_spore_blossom_hanging",
    "latexcraft:hanging_goo_tendril",
    "latexcraft:crimson_hanging_lantern_vine",
    "latexcraft:weeping_crystal_curtain",
    "latexcraft:weeping_rose_willow_vines",
    "latexcraft:glowing_banyan_roots",
    "latexcraft:latex_tree_fruit_block",
    "latexcraft:hanging_velvet_drape_arch",
    "minecraft:chain",
    "minecraft:iron_chain",
    "minecraft:hanging_roots",
    "minecraft:spore_blossom",
    "minecraft:glow_berries",
    "minecraft:cave_vines",
    "minecraft:cave_vines_plant",
    "minecraft:weeping_vines",
    "minecraft:weeping_vines_plant",
    "minecraft:pointed_dripstone",
}

# Wall-mounted fixtures (check facing/wall backing instead of y-1 floor)
# Note: obsidian_gargoyle_statue, chrome_eagle_banner & chrome_observation_monitor are floor-standing (y=0..15.8).
WALL_MOUNTED_BLOCKS = {
    "latexcraft:cell_light_strip",
    "latexcraft:gilded_wall_sconce",
    "latexcraft:neon_containment_sign",
    "latexcraft:industrial_pressure_gauge",
    "latexcraft:latex_valve_wheel",
    "latexcraft:latex_tap",
    "latexcraft:velvet_curtain_drape",
    "latexcraft:bioluminescent_shelf_fungus",
    "latexcraft:rose_neon_tube",
    "latexcraft:cyan_neon_tube",
    "latexcraft:violet_neon_tube",
    "minecraft:wall_torch",
    "minecraft:soul_wall_torch",
    "minecraft:redstone_wall_torch",
    "minecraft:ladder",
    "minecraft:tripwire_hook",
    "minecraft:vine",
    "minecraft:glow_lichen",
    "minecraft:item_frame",
    "minecraft:glow_item_frame",
    "minecraft:painting",
    "minecraft:lever",
}

# Tall / stacked / ground flora
TALL_OR_STACKED_PLANTS = {
    "latexcraft:goo_reed",
    "latexcraft:crystal_reed_stalk",
    "latexcraft:abyssal_kelp_frond",
    "latexcraft:abyssal_sea_fan_tall",
    "latexcraft:black_latex_mushroom",
    "latexcraft:crimson_spore_cap",
    "latexcraft:luminous_jelly_cap_mushroom",
    "latexcraft:crimson_velvet_cap_fungus",
    "latexcraft:bioluminescent_tall_fern",
    "latexcraft:glossy_tall_grass",
    "latexcraft:latex_bulb_plant",
    "latexcraft:latex_pitcher_plant",
    "latexcraft:metallic_bramble",
    "latexcraft:metallic_fern",
    "latexcraft:rubber_bush",
    "latexcraft:rubber_fern",
    "latexcraft:glowing_resin_bush",
    "latexcraft:velvet_orchid_cluster",
    "latexcraft:velvet_rubber_blossom",
    "latexcraft:chrome_orchid",
    "latexcraft:chrome_latex_sapling",
    "latexcraft:crimson_resin_sapling",
    "latexcraft:crimson_resin_sapling_cluster",
    "latexcraft:latex_tree_sapling",
    "latexcraft:glowing_latex_coral_fan",
    "latexcraft:bioluminescent_sea_anemone",
    "latexcraft:giant_crystal_anemone",
    "latexcraft:abyssal_tube_worm_colony",
    "minecraft:sugar_cane",
    "minecraft:bamboo",
    "minecraft:kelp",
    "minecraft:kelp_plant",
    "minecraft:tall_grass",
    "minecraft:large_fern",
    "minecraft:short_grass",
    "minecraft:fern",
    "minecraft:rose_bush",
    "minecraft:lilac",
    "minecraft:peony",
    "minecraft:sunflower",
    "minecraft:seagrass",
    "minecraft:tall_seagrass",
    "minecraft:red_mushroom",
    "minecraft:brown_mushroom",
    "minecraft:crimson_fungus",
    "minecraft:warped_fungus",
    "minecraft:pitcher_plant",
    "minecraft:torchflower",
    "minecraft:poppy",
    "minecraft:dandelion",
    "minecraft:blue_orchid",
    "minecraft:allium",
    "minecraft:azure_bluet",
    "minecraft:oxeye_daisy",
    "minecraft:cornflower",
    "minecraft:lily_of_the_valley",
    "minecraft:wither_rose",
    "minecraft:sweet_berry_bush",
    "minecraft:dead_bush",
    "minecraft:nether_sprouts",
    "minecraft:warped_roots",
    "minecraft:crimson_roots",
    "minecraft:azalea",
    "minecraft:flowering_azalea",
}

HANGING_VINES = {
    "latexcraft:spiral_latex_vine",
    "latexcraft:hanging_goo_tendril",
    "latexcraft:weeping_crystal_curtain",
    "latexcraft:weeping_rose_willow_vines",
    "latexcraft:crimson_hanging_lantern_vine",
    "latexcraft:glowing_banyan_roots",
    "minecraft:cave_vines",
    "minecraft:cave_vines_plant",
    "minecraft:weeping_vines",
    "minecraft:weeping_vines_plant",
}

# Aquatic plants valid underwater (not clipping water)
AQUATIC_PLANTS = {
    "latexcraft:abyssal_kelp_frond",
    "latexcraft:abyssal_sea_fan_tall",
    "latexcraft:glowing_latex_coral_fan",
    "latexcraft:bioluminescent_sea_anemone",
    "latexcraft:giant_crystal_anemone",
    "latexcraft:abyssal_tube_worm_colony",
    "minecraft:kelp",
    "minecraft:kelp_plant",
    "minecraft:seagrass",
    "minecraft:tall_seagrass",
}

MUSHROOM_STEMS = {
    "latexcraft:giant_latex_mushroom_stem",
    "latexcraft:giant_rose_mushroom_stem",
    "minecraft:mushroom_stem",
}

MUSHROOM_CAPS = {
    "latexcraft:giant_latex_mushroom_cap",
    "latexcraft:giant_rose_mushroom_cap",
    "minecraft:red_mushroom_block",
    "minecraft:brown_mushroom_block",
}

NATURAL_PLANT_SOILS = {
    "minecraft:grass_block",
    "minecraft:dirt",
    "minecraft:coarse_dirt",
    "minecraft:rooted_dirt",
    "minecraft:podzol",
    "minecraft:mycelium",
    "minecraft:mud",
    "minecraft:muddy_mangrove_roots",
    "minecraft:moss_block",
    "minecraft:sand",
    "minecraft:red_sand",
    "minecraft:gravel",
    "minecraft:clay",
    "minecraft:soul_sand",
    "minecraft:soul_soil",
    "minecraft:crimson_nylium",
    "minecraft:warped_nylium",
    "minecraft:farmland",
    "minecraft:sculk",
    "minecraft:calcite",
    "minecraft:dripstone_block",
    "minecraft:tuff",
    "minecraft:stone",
    "minecraft:deepslate",
    "minecraft:basalt",
    "minecraft:blackstone",
    "minecraft:amethyst_block",
    "minecraft:budding_amethyst",
    "minecraft:mossy_cobblestone",
    "minecraft:prismarine",
    "minecraft:dark_prismarine",
    "minecraft:sponge",
    "minecraft:wet_sponge",
    "latexcraft:glowing_mycelium_turf",
    "latexcraft:glossy_obsidian_turf",
    "latexcraft:dim_rubber_grass",
    "latexcraft:latex_basin_mud",
    "latexcraft:mossy_rubber_slate",
    "latexcraft:mossy_vulcanized_cobble",
    "latexcraft:velvet_mossy_obsidian",
    "latexcraft:striated_rubber_strata",
    "latexcraft:metallic_rubber_shale",
    "latexcraft:pearlescent_latex_shale",
    "latexcraft:rubber_waste_rock",
    "latexcraft:vulcanized_basalt",
    "latexcraft:vulcanized_cobble",
    "latexcraft:citadel_slate_block",
    "latexcraft:crimson_resin_stone",
    "latexcraft:amethyst_latex_geode_core",
    "latexcraft:solid_goo_block",
    "latexcraft:rubber_block",
    "latexcraft:black_latex_block",
    "latexcraft:white_latex_block",
    "latexcraft:pink_latex_block",
    "latexcraft:crimson_latex_block",
    "latexcraft:cyan_latex_block",
    "latexcraft:resin_veined_slate",
    "latexcraft:rose_quartz_veined_slate",
    "latexcraft:velvet_obsidian_masonry",
}

# Explicit ground-supported props / furniture / structural fixtures (excludes hanging/wall-only)
SUPPORT_NEEDED_PAT = re.compile(
    r"(railing|balustrade|_bars$|_fence$|_fence_gate$|_door$|rubber_cage|"
    r"chest|barrel|shulker_box|crate|pedestal|display_case|display_plinth|trophy_display_shelf|"
    r"bookshelf|anvil|throne|altar|brazier|candelabra|cauldron|hearth|fireplace|pipe_organ|"
    r"console|terminal|desk|sofa|ottoman|canopy_bed|_bed$|lounge|table|lectern|crafting_table|"
    r"furnace|smoker|blast_furnace|brewing_stand|enchanting_table|smithing_table|stonecutter|"
    r"grindstone|loom|cartography_table|composter|bell|campfire|lantern_post|prism_lamp|"
    r"crystal_globe|hologram_globe|holo_projector|jukebox|specimen_tube|specimen_jar|"
    r"latex_tank|latex_vat|latex_vacbed|st_andrews_cross|latex_fountain_basin|tentacle_fountain|"
    r"resonance_beacon|resonance_obelisk|portal_waystone|vulcanizer|bonsai_pot|flower_pot|"
    r"pet_bowl|tether_post|rubber_stake|sculpted_rose_urn|incense_censer|obsidian_crystal_cluster|"
    r"crimson_crystal_cluster|rose_crystal_spire|luminous_amber_stalagmite|hydrothermal_vent_chimney|"
    r"volcanic_obsidian_vent_cap|pressure_goo_mine|latex_goo_trap|glossy_pebble_cluster|"
    r"pearlescent_river_pebbles|pearlescent_shell_cluster|chrome_mineral_cluster|glowing_resin_geode_bud|"
    r"velvet_banner_pillar|obsidian_crystal_step_stone|carpet|moss_carpet|rubber_clover_carpet|"
    r"pressure_plate|detector_rail|powered_rail|activator_rail|_rail$|skull|head|candle|"
    r"armor_stand|beacon|conduit|end_rod|spore_cap|mushroom|reed|kelp|fern|grass|bush|"
    r"sapling|orchid|blossom|coral|anemone|bramble|lily_cluster|pitcher_plant|bulb_plant|"
    r"tube_worm|rose_bush|lilac|peony|sunflower|sugar_cane|bamboo)"
)

# Blocks that validly stack on themselves vertically (check only base of stack!)
VERTICAL_STACKABLE = {
    "latexcraft:industrial_steel_railing",
    "latexcraft:obsidian_balustrade_railing",
    "latexcraft:steel_prison_bars",
    "latexcraft:rubber_prison_bars",
    "latexcraft:latex_prison_bars",
    "latexcraft:rubber_cage",
    "latexcraft:gilded_obsidian_fence",
    "latexcraft:gilded_obsidian_wall",
    "latexcraft:amethyst_crystal_wall",
    "latexcraft:vulcanized_basalt_wall",
    "latexcraft:velvet_banner_pillar",
    "latexcraft:bubbling_specimen_tube",
    "latexcraft:obsidian_resonance_obelisk",
    "latexcraft:latex_tank_small",
    "latexcraft:latex_tank_medium",
    "latexcraft:latex_tank_large",
    "latexcraft:latex_tank_giant",
    "latexcraft:goo_reed",
    "latexcraft:crystal_reed_stalk",
    "latexcraft:abyssal_kelp_frond",
    "latexcraft:abyssal_sea_fan_tall",
    "latexcraft:giant_latex_mushroom_stem",
    "latexcraft:giant_rose_mushroom_stem",
    "latexcraft:luminous_crystal_lantern_post",
    "latexcraft:obsidian_pipe_organ",
    "latexcraft:obsidian_brazier_obelisk",
    "latexcraft:gilded_bookshelf_archive",
    "latexcraft:rose_crystal_spire",
    "latexcraft:obsidian_crystal_cluster_tall",
    "latexcraft:hydrothermal_vent_chimney",
    "latexcraft:dripping_latex_stalactite",
    "latexcraft:velvet_curtain_drape",
    "minecraft:iron_bars",
    "minecraft:sugar_cane",
    "minecraft:bamboo",
    "minecraft:kelp",
    "minecraft:kelp_plant",
    "minecraft:tall_seagrass",
    "minecraft:mushroom_stem",
}

FACING_OFFSETS = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "west": (-1, 0, 0),
    "east": (1, 0, 0),
    "up": (0, 1, 0),
    "down": (0, -1, 0),
}

PERP_DIRS = {
    "north": ((-1, 0, 0), (1, 0, 0)),  # west, east
    "south": ((1, 0, 0), (-1, 0, 0)),  # east, west
    "east": ((0, 0, -1), (0, 0, 1)),   # north, south
    "west": ((0, 0, 1), (0, 0, -1)),   # south, north
}

# ---------------------------------------------------------------------------
# Block Model Inspector (Dynamic Full-Top Detection)
# ---------------------------------------------------------------------------


class BlockModelCatalog:
    """Reads assets/latexcraft blockstates & block models to identify non-full blocks dynamically."""

    def __init__(self, assets_dir: pathlib.Path) -> None:
        self.assets_dir = assets_dir
        self.blockstates_dir = assets_dir / "blockstates"
        self.models_dir = assets_dir / "models" / "block"
        self.known_latexcraft_ids: set[str] = set()
        self.model_non_full_top: set[str] = set()
        self.model_max_y: dict[str, float] = {}
        self.model_min_y: dict[str, float] = {}
        self._model_cache: dict[str, dict[str, Any]] = {}
        self._scan()

    def _load_model(self, ref: str) -> dict[str, Any]:
        if ref in self._model_cache:
            return self._model_cache[ref]
        if ref.startswith("minecraft:"):
            p = ref.split(":", 1)[1]
            if p in (
                "block/cube_all",
                "block/cube",
                "block/cube_column",
                "block/cube_bottom_top",
                "block/cube_top",
                "block/orientable",
                "block/cube_directional",
            ):
                return {"elements": [{"from": [0, 0, 0], "to": [16, 16, 16]}]}
            if "slab_top" in p:
                return {"elements": [{"from": [0, 8, 0], "to": [16, 16, 16]}]}
            if "slab" in p:
                return {"elements": [{"from": [0, 0, 0], "to": [16, 8, 16]}]}
            if "carpet" in p:
                return {"elements": [{"from": [0, 0, 0], "to": [16, 1, 16]}]}
            if "cross" in p:
                return {"elements": [{"from": [0, 0, 8], "to": [16, 16, 8]}]}
            return {"elements": []}
        rel = ref.split(":", 1)[1] if ":" in ref else ref
        if rel.startswith("block/"):
            rel = rel[6:]
        f = self.models_dir / f"{rel}.json"
        if not f.exists():
            return {"elements": []}
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return {"elements": []}
        self._model_cache[ref] = data
        if "elements" not in data and "parent" in data:
            return self._load_model(data["parent"])
        return data

    def _scan(self) -> None:
        if not self.blockstates_dir.exists():
            return
        for bs in sorted(self.blockstates_dir.glob("*.json")):
            bid = f"latexcraft:{bs.stem}"
            self.known_latexcraft_ids.add(bid)
            try:
                data = json.loads(bs.read_text(encoding="utf-8"))
            except Exception:
                continue
            model_name: str | None = None
            variants = data.get("variants")
            if isinstance(variants, dict) and variants:
                # Prefer closed/bottom/default-like variant if present
                chosen = variants.get("") or variants.get("type=bottom") or next(iter(variants.values()))
                if isinstance(chosen, list):
                    chosen = chosen[0]
                if isinstance(chosen, dict):
                    model_name = chosen.get("model")
            elif isinstance(data.get("multipart"), list) and data["multipart"]:
                ap = data["multipart"][0].get("apply")
                if isinstance(ap, list):
                    ap = ap[0]
                if isinstance(ap, dict):
                    model_name = ap.get("model")
            if not model_name:
                continue
            md = self._load_model(model_name)
            els = md.get("elements") or []
            if not els:
                continue
            min_y = min(float(e["from"][1]) for e in els)
            max_y = max(float(e["to"][1]) for e in els)
            top_area = sum(
                (float(e["to"][0]) - float(e["from"][0])) * (float(e["to"][2]) - float(e["from"][2]))
                for e in els
                if float(e["to"][1]) >= 15.99
            )
            self.model_min_y[bid] = min_y
            self.model_max_y[bid] = max_y
            if max_y < 15.99 or top_area < 200.0:
                self.model_non_full_top.add(bid)


# ---------------------------------------------------------------------------
# Classification Helpers
# ---------------------------------------------------------------------------


def is_door_block(bid: str) -> bool:
    return bid.endswith("_door") and not bid.endswith("_trapdoor")


def is_plant_block(bid: str) -> bool:
    return bid in TALL_OR_STACKED_PLANTS


def is_hanging_vine(bid: str) -> bool:
    return bid in HANGING_VINES


def is_wall_mounted(bid: str, props: dict[str, str]) -> bool:
    if bid in WALL_MOUNTED_BLOCKS:
        return True
    if props.get("face") == "wall":
        return True
    if bid == "minecraft:bell" and props.get("attachment") in ("single_wall", "double_wall"):
        return True
    if bid.endswith("_wall_sign") or bid.endswith("_wall_hanging_sign") or bid.endswith("_wall_banner"):
        return True
    if bid.endswith("_wall_head") or bid.endswith("_wall_skull") or bid.endswith("_wall_fan"):
        return True
    return False


def is_hanging_prop(bid: str, props: dict[str, str]) -> bool:
    if bid in HANGING_BLOCKS:
        return True
    if bid == "latexcraft:dripping_latex_stalactite":
        return props.get("hanging", "true") == "true"
    if props.get("hanging") == "true":
        return True
    if props.get("face") == "ceiling":
        return True
    if bid == "minecraft:bell" and props.get("attachment") == "ceiling":
        return True
    return False


def classify_floor_non_full(
    bid: str | None,
    props: dict[str, str],
    catalog: BlockModelCatalog,
) -> str | None:
    """Return non-full floor subtype if block cannot provide a full solid y=16 deck, else None."""
    if bid is None:
        return None  # Omitted structure void — leave world block untouched
    if bid in IGNORED_META_BLOCKS:
        return None
    if bid in AIR_BLOCKS:
        return "air"
    if bid in FLUID_BLOCKS:
        return "fluid"
    if bid in FULL_CUBE_WALL_BLOCKS:
        return None
    if bid in GRATE_CATWALK_BLOCKS or "grate" in bid or "catwalk" in bid or "walkway" in bid:
        min_y = catalog.model_min_y.get(bid, 0.0)
        max_y = catalog.model_max_y.get(bid, 16.0)
        if min_y <= 0.01 and max_y >= 15.99:
            return "grate_or_catwalk_full_0_16"
        return "grate_or_catwalk_non_full"
    if bid.endswith("_slab"):
        stype = props.get("type", "bottom")
        if stype == "bottom":
            return "slab_bottom"
        return None  # top slab & double slab have flush y=16 top surface
    if bid.endswith("_stairs"):
        if props.get("half", "bottom") == "bottom":
            return "stairs_bottom"
        return None  # upside-down stairs have full top face
    if bid.endswith("_trapdoor"):
        if props.get("open", "false") == "true" or props.get("half", "bottom") == "bottom":
            return "trapdoor_non_full"
        return None
    if "carpet" in bid or bid == "minecraft:snow" or bid.endswith("_pressure_plate") or bid == "latexcraft:latex_goo_trap" or bid == "latexcraft:obsidian_crystal_step_stone":
        if bid == "minecraft:snow" and props.get("layers") == "8":
            return None
        return "carpet_or_thin_layer"
    if (
        bid.endswith("_pane")
        or bid.endswith("_bars")
        or bid.endswith("_railing")
        or bid.endswith("_balustrade")
        or bid.endswith("_fence")
        or bid.endswith("_fence_gate")
        or bid.endswith("_wall")
        or bid in ("latexcraft:rubber_cage", "minecraft:chain", "minecraft:iron_chain")
    ):
        return "pane_bar_rail_fence"
    if is_door_block(bid):
        return "door"
    if bid in TALL_OR_STACKED_PLANTS or bid in HANGING_VINES or bid in WATER_SURFACE_BLOCKS:
        return "plant"
    if bid in (
        "minecraft:chest",
        "minecraft:trapped_chest",
        "minecraft:ender_chest",
        "minecraft:anvil",
        "minecraft:chipped_anvil",
        "minecraft:damaged_anvil",
        "minecraft:enchanting_table",
        "minecraft:brewing_stand",
        "minecraft:lectern",
        "minecraft:cauldron",
        "minecraft:water_cauldron",
        "minecraft:lava_cauldron",
        "minecraft:hopper",
        "minecraft:campfire",
        "minecraft:soul_campfire",
        "minecraft:lantern",
        "minecraft:soul_lantern",
        "minecraft:torch",
        "minecraft:soul_torch",
        "minecraft:redstone_torch",
        "minecraft:end_rod",
        "minecraft:ladder",
        "minecraft:cobweb",
        "minecraft:scaffolding",
        "minecraft:bell",
    ):
        return "prop_or_utility"
    if bid.endswith("_bed") or bid.endswith("_button") or bid == "minecraft:lever" or bid.endswith("_rail") or bid.endswith("_candle") or bid.endswith("_sign") or bid.endswith("_banner") or bid.endswith("_skull") or bid.endswith("_head") or bid.endswith("_pot"):
        return "prop_or_utility"
    if bid in catalog.model_non_full_top:
        # Check if solid decorative block like glass/slabs already handled
        return "model_non_full_top"
    return None


def is_solid_frame_block(
    bid: str | None,
    props: dict[str, str],
    catalog: BlockModelCatalog,
) -> bool:
    """True if block acts as a sturdy solid wall/pillar/frame/lintel around a door."""
    if bid is None:
        return False
    if bid in AIR_BLOCKS or bid in FLUID_BLOCKS or bid in IGNORED_META_BLOCKS:
        return False
    if is_door_block(bid):
        return False
    if bid in GRATE_CATWALK_BLOCKS or "grate" in bid or "catwalk" in bid:
        return False
    if bid.endswith("_pane") or bid.endswith("_bars") or bid.endswith("_railing") or bid.endswith("_balustrade") or bid.endswith("_fence") or bid.endswith("_fence_gate") or bid.endswith("_trapdoor"):
        return False
    if bid in TALL_OR_STACKED_PLANTS or bid in HANGING_VINES or bid in WATER_SURFACE_BLOCKS or bid in WALL_MOUNTED_BLOCKS or bid in HANGING_BLOCKS:
        return False
    if "carpet" in bid or bid.endswith("_pressure_plate") or bid == "minecraft:ladder":
        return False
    if bid.endswith("_slab") and props.get("type", "bottom") != "double":
        return False
    if bid.endswith("_stairs"):
        return False
    # Pillars, walls, glass blocks, masonry, obsidian, bricks, frames are all valid door frames
    if bid in FULL_CUBE_WALL_BLOCKS:
        return True
    if bid.endswith("_wall") or bid.endswith("_pillar") or "arch_trim" in bid or "window_frame" in bid or "portal_frame" in bid:
        return True
    if bid in catalog.model_non_full_top:
        return False
    return True


def is_solid_anchor_block(
    bid: str | None,
    props: dict[str, str],
    catalog: BlockModelCatalog,
) -> bool:
    """True if block can solidly anchor a wall-mounted or ceiling-hanging fixture."""
    if bid is None:
        return False
    if bid in AIR_BLOCKS or bid in FLUID_BLOCKS or bid in IGNORED_META_BLOCKS:
        return False
    if bid in TALL_OR_STACKED_PLANTS or bid in WATER_SURFACE_BLOCKS:
        return False
    if "carpet" in bid or bid.endswith("_pressure_plate") or bid.endswith("_rail"):
        return False
    if bid.endswith("_slab") and props.get("type", "bottom") == "bottom":
        return False
    return True


def needs_floor_support(bid: str, props: dict[str, str]) -> bool:
    """True if this block is expected to sit on a full solid floor (not hanging/wall-mounted)."""
    if bid in AIR_BLOCKS or bid in FLUID_BLOCKS or bid in IGNORED_META_BLOCKS:
        return False
    if bid in FULL_CUBE_WALL_BLOCKS or bid == "latexcraft:dim_rubber_grass":
        return False
    if bid in MUSHROOM_CAPS or bid in MUSHROOM_STEMS:
        return False
    if is_wall_mounted(bid, props) or is_hanging_prop(bid, props):
        return False
    if bid in WATER_SURFACE_BLOCKS:
        return False  # Checked separately (must have water OR solid, never air)
    if is_door_block(bid):
        return props.get("half", "lower") == "lower"
    if bid == "latexcraft:st_andrews_cross":
        return props.get("half", "lower") == "lower"
    if bid in ("latexcraft:latex_vacbed",):
        return True
    if bid in TALL_OR_STACKED_PLANTS:
        return True
    if bid in (
        "latexcraft:bioluminescent_hanging_lantern",
        "minecraft:lantern",
        "minecraft:soul_lantern",
        "minecraft:torch",
        "minecraft:soul_torch",
        "minecraft:redstone_torch",
        "minecraft:bell",
    ):
        return props.get("hanging", "false") != "true"
    if bid.endswith("_wall") and bid not in FULL_CUBE_WALL_BLOCKS:
        return True
    if bid.startswith("latexcraft:") and bid in (
        "latexcraft:industrial_steel_railing",
        "latexcraft:obsidian_balustrade_railing",
        "latexcraft:steel_prison_bars",
        "latexcraft:rubber_prison_bars",
        "latexcraft:latex_prison_bars",
        "latexcraft:rubber_cage",
        "latexcraft:gilded_obsidian_fence",
        "latexcraft:gilded_obsidian_fence_gate",
    ):
        return True
    if SUPPORT_NEEDED_PAT.search(bid):
        # Skip structural solid blocks that merely contain 'table'/'crate' false hits (none here)
        return True
    return False


def is_valid_plant_soil(bid: str | None, props: dict[str, str], plant_id: str) -> bool:
    if bid is None:
        return True  # structure void — unknown world block
    if bid in NATURAL_PLANT_SOILS:
        return True
    if plant_id in AQUATIC_PLANTS and bid in ("minecraft:sand", "minecraft:gravel", "minecraft:clay", "minecraft:mud", "minecraft:stone", "minecraft:deepslate", "minecraft:prismarine", "minecraft:dark_prismarine", "latexcraft:vulcanized_basalt", "latexcraft:obsidian_crystal_step_stone"):
        return True
    if plant_id in ("latexcraft:goo_reed", "latexcraft:crystal_reed_stalk"):
        return bid in NATURAL_PLANT_SOILS or bid in ("minecraft:clay", "minecraft:mud", "minecraft:sand")
    if plant_id in ("latexcraft:black_latex_mushroom", "latexcraft:crimson_spore_cap", "latexcraft:luminous_jelly_cap_mushroom", "latexcraft:crimson_velvet_cap_fungus", "minecraft:red_mushroom", "minecraft:brown_mushroom", "minecraft:crimson_fungus", "minecraft:warped_fungus"):
        if bid in ("minecraft:netherrack", "minecraft:obsidian", "minecraft:crying_obsidian", "latexcraft:velvet_mossy_obsidian", "latexcraft:velvet_obsidian_masonry", "latexcraft:gilded_obsidian_bricks", "latexcraft:vulcanized_basalt_bricks"):
            return True
    if bid in ("minecraft:flower_pot", "latexcraft:bioluminescent_bonsai_pot"):
        return True
    return False


def is_masonry_wall_block(bid: str) -> bool:
    if bid in AIR_BLOCKS or bid in FLUID_BLOCKS or bid in IGNORED_META_BLOCKS:
        return False
    if bid in GLOWING_OVERLAY_BLOCKS or bid in SECONDARY_CRACKED_BLOCKS:
        return False
    if bid in GRATE_CATWALK_BLOCKS or is_door_block(bid):
        return False
    if bid.endswith("_slab") or bid.endswith("_stairs") or bid.endswith("_railing") or bid.endswith("_bars") or bid.endswith("_pane"):
        return False
    return bool(MASONRY_PAT.search(bid))


# ---------------------------------------------------------------------------
# Shard Computation
# ---------------------------------------------------------------------------


def compute_shards(struct_dir: pathlib.Path) -> dict[str, list[str]]:
    all_rel = sorted(p.relative_to(struct_dir).as_posix() for p in struct_dir.rglob("*.nbt"))
    standalone = [r for r in all_rel if "/" not in r]
    # Split standalone into 4 balanced alphabetical shards
    n = len(standalone)
    base_sz, rem = divmod(n, 4)
    shards: dict[str, list[str]] = {}
    idx = 0
    for i in range(4):
        take = base_sz + (1 if i < rem else 0)
        shards[f"shard_{i + 1}"] = standalone[idx : idx + take]
        idx += take

    m1_set = set(MEGA_M1_DIRS)
    m2_set = set(MEGA_M2_DIRS)
    shards["mega_m1"] = [r for r in all_rel if "/" in r and r.split("/", 1)[0] in m1_set]
    shards["mega_m2"] = [r for r in all_rel if "/" in r and r.split("/", 1)[0] in m2_set]
    unassigned = [r for r in all_rel if "/" in r and r.split("/", 1)[0] not in (m1_set | m2_set)]
    if unassigned:
        shards["unassigned_subdirs"] = unassigned
    shards["all_files"] = all_rel
    return shards


# ---------------------------------------------------------------------------
# Per-Structure Auditor
# ---------------------------------------------------------------------------


def _is_overhead_anchored_bars(
    st: nbt_io.StructureNbt,
    x: int,
    y: int,
    z: int,
    bid: str,
    catalog: BlockModelCatalog,
) -> bool:
    """True if prison/iron bars hang continuously from an overhead solid lintel AND tie into a jamb or adjacent bar."""
    sy = st.sy
    anchored_top = False
    cy = y + 1
    while cy < sy:
        ce = st.get(x, cy, z)
        if ce is None:
            break
        if ce[0] == bid:
            cy += 1
            continue
        anchored_top = is_solid_anchor_block(ce[0], ce[1], catalog)
        break
    if not anchored_top:
        return False
    for ox, _, oz in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
        if st.in_bounds(x + ox, y, z + oz):
            ne = st.get(x + ox, y, z + oz)
            if ne is not None and (ne[0] == bid or is_solid_anchor_block(ne[0], ne[1], catalog)):
                return True
    return False


def _slice_char(bid: str | None) -> str:
    if bid is None:
        return "?"
    if bid in AIR_BLOCKS:
        return "."
    if bid in FLUID_BLOCKS:
        return "~"
    if is_door_block(bid):
        return "D"
    if bid in GRATE_CATWALK_BLOCKS or "grate" in bid or "catwalk" in bid:
        return "G"
    if bid.endswith("_pane") or bid.endswith("_bars") or bid.endswith("_railing") or bid.endswith("_balustrade"):
        return "|"
    return "#"


def audit_structure(
    path: pathlib.Path,
    rel_path: str,
    catalog: BlockModelCatalog,
    per_file_cap: int = 200,
) -> dict[str, Any]:
    st = nbt_io.load_structure(path)
    sx, sy, sz = st.size

    findings: dict[str, list[dict[str, Any]]] = {
        "NON_FULL_FLOOR_SUPPORT": [],
        "ISOLATED_OR_UNFRAMED_DOOR": [],
        "FLOATING_PROP": [],
        "WALL_OVERLAY_CHECKERBOARD": [],
        "STACKED_PLANT_CLIPPING": [],
        "UNKNOWN_BLOCK": [],
        "MULTIBLOCK_UNPAIRED": [],
        "FULL_GRATE_SUPPORT_INFO": [],
    }
    counts: dict[str, int] = {k: 0 for k in findings}
    subtype_counts: dict[str, collections.Counter[str]] = {
        k: collections.Counter() for k in findings
    }
    offender_blocks: collections.Counter[str] = collections.Counter()
    offender_by_cat: dict[str, collections.Counter[str]] = {
        k: collections.Counter() for k in findings
    }
    overlay_positions: dict[str, list[tuple[int, int, int]]] = collections.defaultdict(list)
    secondary_cracked_counts: collections.Counter[str] = collections.Counter()
    masonry_count = 0
    seen_unknown_ids: set[str] = set()

    def add_finding(cat: str, subtype: str, entry: dict[str, Any], offender_id: str) -> None:
        counts[cat] += 1
        subtype_counts[cat][subtype] += 1
        if cat != "FULL_GRATE_SUPPORT_INFO":
            offender_blocks[offender_id] += 1
        offender_by_cat[cat][offender_id] += 1
        entry["subtype"] = subtype
        if len(findings[cat]) < per_file_cap:
            findings[cat].append(entry)

    # Check unknown palette IDs first
    for pname, _ in st._palette_cache:
        if pname.startswith("latexcraft:") and pname not in catalog.known_latexcraft_ids:
            if pname not in seen_unknown_ids:
                seen_unknown_ids.add(pname)
                add_finding(
                    "UNKNOWN_BLOCK",
                    "missing_blockstate_json",
                    {"block": pname, "message": f"Palette references missing blockstate {pname}"},
                    pname,
                )

    for (x, y, z), bid, props, _be in st.iter_blocks():
        if bid in AIR_BLOCKS or bid in IGNORED_META_BLOCKS:
            continue

        if is_masonry_wall_block(bid):
            masonry_count += 1
        if bid in GLOWING_OVERLAY_BLOCKS:
            overlay_positions[bid].append((x, y, z))
        elif bid in SECONDARY_CRACKED_BLOCKS:
            secondary_cracked_counts[bid] += 1

        # ------------------------------------------------------------------
        # 2) ISOLATED_OR_UNFRAMED_DOOR
        # ------------------------------------------------------------------
        if is_door_block(bid):
            half = props.get("half", "lower")
            facing = props.get("facing", "north")
            hinge = props.get("hinge", "left")
            if half == "upper":
                below = st.get(x, y - 1, z) if y > 0 else None
                if below is None or below[0] != bid or below[1].get("half") != "lower":
                    add_finding(
                        "ISOLATED_OR_UNFRAMED_DOOR",
                        "missing_lower_half",
                        {
                            "pos": [x, y, z],
                            "block": bid,
                            "facing": facing,
                            "hinge": hinge,
                            "below": below[0] if below else None,
                        },
                        bid,
                    )
                continue

            # half == "lower"
            above = st.get(x, y + 1, z) if y + 1 < sy else None
            door_issues: list[str] = []
            if above is None or above[0] != bid or above[1].get("half") != "upper":
                door_issues.append("missing_upper_half")

            # Floor beneath door
            floor_entry = st.get(x, y - 1, z) if y > 0 else None
            if y > 0 and floor_entry is not None:
                fl_id, fl_props = floor_entry
                fl_sub = classify_floor_non_full(fl_id, fl_props, catalog)
                if fl_sub in ("air", "fluid"):
                    door_issues.append("floating_door")
                elif fl_sub == "grate_or_catwalk_full_0_16":
                    add_finding(
                        "FULL_GRATE_SUPPORT_INFO",
                        "door_on_full_grate",
                        {"pos": [x, y, z], "block": bid, "below": fl_id, "below_props": fl_props},
                        bid,
                    )
                elif fl_sub is not None:
                    door_issues.append(f"door_on_{fl_sub}")

            # Perpendicular flanking frame check (accounting for double doors)
            perp_a, perp_b = PERP_DIRS.get(facing, PERP_DIRS["north"])
            side_info: dict[str, Any] = {}
            is_double_door = False
            for side_name, (dx, _, dz) in (("left", perp_a), ("right", perp_b)):
                nx, nz = x + dx, z + dz
                # Step past matching adjacent door to find outer jamb
                step = 1
                partner = st.get(nx, y, nz) if st.in_bounds(nx, y, nz) else None
                if partner is not None and is_door_block(partner[0]) and partner[1].get("half", "lower") == "lower":
                    is_double_door = True
                    side_info[f"{side_name}_partner"] = {"pos": [nx, y, nz], "block": partner[0]}
                    # Outer jamb is checked from the partner side, not duplicated if we're the inner side
                    step = 2
                jx, jz = x + dx * step, z + dz * step
                low_j = st.get(jx, y, jz) if st.in_bounds(jx, y, jz) else None
                up_j = st.get(jx, y + 1, jz) if st.in_bounds(jx, y + 1, jz) else None
                low_ok = is_solid_frame_block(low_j[0], low_j[1], catalog) if low_j else False
                up_ok = is_solid_frame_block(up_j[0], up_j[1], catalog) if up_j else False
                side_info[side_name] = {
                    "pos": [jx, y, jz],
                    "lower": low_j[0] if low_j else "OUT_OF_BOUNDS_OR_VOID",
                    "upper": up_j[0] if up_j else "OUT_OF_BOUNDS_OR_VOID",
                    "framed": low_ok and up_ok,
                }
                if not low_ok or not up_ok:
                    # Distinguish air vs non-solid frame vs out-of-bounds
                    low_id = low_j[0] if low_j else None
                    up_id = up_j[0] if up_j else None
                    if (low_id in AIR_BLOCKS) or (up_id in AIR_BLOCKS):
                        door_issues.append(f"unframed_{side_name}_air")
                    elif low_j is None or up_j is None:
                        door_issues.append(f"unframed_{side_name}_void_or_oob")
                    else:
                        door_issues.append(f"unframed_{side_name}_non_solid")

            # Lintel at y+2
            lintel = st.get(x, y + 2, z) if y + 2 < sy else None
            lintel_ok = is_solid_frame_block(lintel[0], lintel[1], catalog) if lintel else False
            if not lintel_ok:
                if lintel is not None and lintel[0] in AIR_BLOCKS:
                    door_issues.append("missing_lintel_air")
                elif lintel is None:
                    door_issues.append("missing_lintel_void_or_oob")
                else:
                    door_issues.append("missing_lintel_non_solid")

            # Blocked doorway check (both front & back blocked solidly)
            fdx, _, fdz = FACING_OFFSETS.get(facing, (0, 0, -1))
            f_low = st.get(x + fdx, y, z + fdz) if st.in_bounds(x + fdx, y, z + fdz) else None
            b_low = st.get(x - fdx, y, z - fdz) if st.in_bounds(x - fdx, y, z - fdz) else None
            f_up = st.get(x + fdx, y + 1, z + fdz) if st.in_bounds(x + fdx, y + 1, z + fdz) else None
            b_up = st.get(x - fdx, y + 1, z - fdz) if st.in_bounds(x - fdx, y + 1, z - fdz) else None
            front_blocked = (f_low is not None and is_solid_frame_block(f_low[0], f_low[1], catalog)) or (
                f_up is not None and is_solid_frame_block(f_up[0], f_up[1], catalog)
            )
            back_blocked = (b_low is not None and is_solid_frame_block(b_low[0], b_low[1], catalog)) or (
                b_up is not None and is_solid_frame_block(b_up[0], b_up[1], catalog)
            )
            if front_blocked and back_blocked:
                door_issues.append("blocked_both_sides")

            if door_issues:
                # Build readable 3x4 doorway plane cross-section (dy=+2 down to -1, perp -1..+1)
                xsec: list[str] = []
                for dy in (2, 1, 0, -1):
                    row = []
                    for s in (-1, 0, 1):
                        cx = x + perp_b[0] * s
                        cy = y + dy
                        cz = z + perp_b[2] * s
                        if st.in_bounds(cx, cy, cz):
                            ce = st.get(cx, cy, cz)
                            row.append(_slice_char(ce[0] if ce else None))
                        else:
                            row.append("x")
                    xsec.append("".join(row))
                primary_sub = door_issues[0]
                if any(i.startswith("unframed_") and i.endswith("_air") for i in door_issues):
                    primary_sub = "unframed_side_air"
                add_finding(
                    "ISOLATED_OR_UNFRAMED_DOOR",
                    primary_sub,
                    {
                        "pos": [x, y, z],
                        "block": bid,
                        "facing": facing,
                        "hinge": hinge,
                        "double_door": is_double_door,
                        "issues": door_issues,
                        "floor": floor_entry[0] if floor_entry else None,
                        "lintel": lintel[0] if lintel else None,
                        "sides": side_info,
                        "cross_section_3x4": xsec,
                    },
                    bid,
                )

        # ------------------------------------------------------------------
        # Multi-block integrity checks (vacbed, st_andrews_cross, tank_small)
        # ------------------------------------------------------------------
        if bid == "latexcraft:st_andrews_cross":
            if props.get("half") == "lower":
                ab = st.get(x, y + 1, z) if y + 1 < sy else None
                if ab is None or ab[0] != bid or ab[1].get("half") != "upper":
                    add_finding("MULTIBLOCK_UNPAIRED", "cross_missing_upper", {"pos": [x, y, z], "block": bid}, bid)
            elif props.get("half") == "upper":
                bl = st.get(x, y - 1, z) if y > 0 else None
                if bl is None or bl[0] != bid or bl[1].get("half") != "lower":
                    add_finding("MULTIBLOCK_UNPAIRED", "cross_missing_lower", {"pos": [x, y, z], "block": bid}, bid)
        elif bid == "latexcraft:latex_vacbed":
            part = props.get("part")
            facing = props.get("facing", "north")
            if part in ("foot", "head") and facing in FACING_OFFSETS:
                dx, _, dz = FACING_OFFSETS[facing]
                if part == "foot":
                    px, pz, want = x + dx, z + dz, "head"
                else:
                    px, pz, want = x - dx, z - dz, "foot"
                mate = st.get(px, y, pz) if st.in_bounds(px, y, pz) else None
                if mate is None or mate[0] != bid or mate[1].get("part") != want:
                    add_finding(
                        "MULTIBLOCK_UNPAIRED",
                        f"vacbed_missing_{want}",
                        {"pos": [x, y, z], "block": bid, "facing": facing, "part": part},
                        bid,
                    )

        # ------------------------------------------------------------------
        # Water-surface blocks (lily pads, floating lotus lantern)
        # ------------------------------------------------------------------
        if bid in WATER_SURFACE_BLOCKS and y > 0:
            below = st.get(x, y - 1, z)
            if below is not None and below[0] in AIR_BLOCKS:
                add_finding(
                    "FLOATING_PROP",
                    "floating_water_surface_block",
                    {"pos": [x, y, z], "block": bid, "below": below[0]},
                    bid,
                )

        # ------------------------------------------------------------------
        # Hanging props / ceiling-anchored vines
        # ------------------------------------------------------------------
        if is_hanging_prop(bid, props) and bid not in WATER_SURFACE_BLOCKS:
            if y + 1 < sy:
                above = st.get(x, y + 1, z)
                if above is not None:
                    ab_id, ab_props = above
                    same_chain = (
                        ab_id == bid
                        or ab_id in HANGING_BLOCKS
                        or ab_id in ("minecraft:chain", "minecraft:iron_chain")
                        or (bid == "latexcraft:latex_tree_fruit_block" and "leaves" in ab_id)
                        or (bid == "latexcraft:weeping_rose_willow_vines" and ("leaves" in ab_id or "log" in ab_id or "vine" in ab_id))
                        or (bid == "latexcraft:glowing_banyan_roots" and ("leaves" in ab_id or "log" in ab_id or "root" in ab_id))
                    )
                    if not same_chain and not is_solid_anchor_block(ab_id, ab_props, catalog):
                        cat = "STACKED_PLANT_CLIPPING" if bid in HANGING_VINES else "FLOATING_PROP"
                        add_finding(
                            cat,
                            "hanging_vine_detached" if bid in HANGING_VINES else "floating_hanging_prop",
                            {"pos": [x, y, z], "block": bid, "above": ab_id},
                            bid,
                        )
            if bid in HANGING_VINES and y > 0:
                below = st.get(x, y - 1, z)
                if below is not None and below[0] != bid and below[0] not in AIR_BLOCKS and below[0] not in FLUID_BLOCKS and below[0] not in IGNORED_META_BLOCKS:
                    # Only flag if truly colliding into a solid non-vine block (some hanging vines intentionally reach the floor? Let's flag distinctly as info/warning)
                    if is_solid_frame_block(below[0], below[1], catalog) and bid not in ("latexcraft:glowing_banyan_roots",):
                        add_finding(
                            "STACKED_PLANT_CLIPPING",
                            "hanging_vine_floor_clip",
                            {"pos": [x, y, z], "block": bid, "below": below[0]},
                            bid,
                        )
            continue

        # ------------------------------------------------------------------
        # Wall-mounted fixtures
        # ------------------------------------------------------------------
        if is_wall_mounted(bid, props):
            facing = props.get("facing")
            if facing in ("north", "south", "east", "west"):
                fdx, _, fdz = FACING_OFFSETS[facing]
                # Wall-mounted block faces AWAY from its supporting wall
                wx, wz = x - fdx, z - fdz
                if st.in_bounds(wx, y, wz):
                    wall = st.get(wx, y, wz)
                    if wall is not None and not is_solid_anchor_block(wall[0], wall[1], catalog):
                        # Secondary fallback: check all 4 horizontal sides in case facing is inverted convention
                        any_adj = False
                        for ox, _, oz in FACING_OFFSETS.values():
                            if ox == 0 and oz == 0:
                                continue
                            if st.in_bounds(x + ox, y, z + oz):
                                ne = st.get(x + ox, y, z + oz)
                                if ne is not None and is_solid_anchor_block(ne[0], ne[1], catalog):
                                    any_adj = True
                                    break
                        if not any_adj:
                            # Allow multi-block velvet_curtain_drape hanging directly beneath another curtain drape
                            if bid == "latexcraft:velvet_curtain_drape" and y + 1 < sy:
                                ab_curtain = st.get(x, y + 1, z)
                                if ab_curtain is not None and ab_curtain[0] == bid:
                                    continue
                            add_finding(
                                "FLOATING_PROP",
                                "detached_wall_prop",
                                {"pos": [x, y, z], "block": bid, "facing": facing, "behind": wall[0]},
                                bid,
                            )
            continue

        # ------------------------------------------------------------------
        # 1) NON_FULL_FLOOR_SUPPORT & 3) FLOATING_PROP
        # ------------------------------------------------------------------
        is_floor_checked = needs_floor_support(bid, props)
        if is_floor_checked and y > 0:
            below = st.get(x, y - 1, z)
            if below is not None:
                bl_id, bl_props = below
                # Skip vertical continuations of the same stackable block (bars, railings, reeds, stems, tanks)
                if bl_id == bid and bid in VERTICAL_STACKABLE:
                    pass
                elif bid == "minecraft:kelp" and bl_id == "minecraft:kelp_plant":
                    pass
                elif bid == "minecraft:tall_seagrass" and bl_id == "minecraft:tall_seagrass":
                    pass
                elif bid == "latexcraft:bioluminescent_tall_fern" and bl_id == bid:
                    pass
                elif bid == "latexcraft:glossy_tall_grass" and bl_id == bid:
                    pass
                elif bid in ("minecraft:tall_grass", "minecraft:large_fern", "minecraft:rose_bush", "minecraft:lilac", "minecraft:peony", "minecraft:sunflower", "minecraft:pitcher_plant") and props.get("half") == "upper" and bl_id == bid:
                    pass
                elif bid == "latexcraft:obsidian_crystal_cluster_tall" and bl_id == bid:
                    pass
                elif bid == "latexcraft:velvet_banner_pillar" and bl_id == bid:
                    pass
                elif bid.endswith("_door"):
                    # Handled in ISOLATED_OR_UNFRAMED_DOOR, ALSO record NON_FULL_FLOOR_SUPPORT for non-air grate/slab floors
                    fl_sub = classify_floor_non_full(bl_id, bl_props, catalog)
                    if fl_sub in ("air", "fluid"):
                        add_finding(
                            "FLOATING_PROP",
                            f"{fl_sub}_below",
                            {"pos": [x, y, z], "block": bid, "below": bl_id},
                            bid,
                        )
                    elif fl_sub == "grate_or_catwalk_full_0_16":
                        add_finding(
                            "FULL_GRATE_SUPPORT_INFO",
                            fl_sub,
                            {"pos": [x, y, z], "block": bid, "below": bl_id, "below_props": bl_props},
                            bid,
                        )
                    elif fl_sub is not None:
                        add_finding(
                            "NON_FULL_FLOOR_SUPPORT",
                            fl_sub,
                            {"pos": [x, y, z], "block": bid, "below": bl_id, "below_props": bl_props},
                            bid,
                        )
                else:
                    fl_sub = classify_floor_non_full(bl_id, bl_props, catalog)
                    if fl_sub in ("air", "fluid"):
                        # For aquatic plants sitting directly on water, check bottom of column later
                        if bid in AQUATIC_PLANTS and bl_id == "minecraft:water":
                            pass
                        # Raised gatehouse portcullis / bar transom anchored overhead to a solid lintel
                        elif bid in (
                            "latexcraft:steel_prison_bars",
                            "latexcraft:rubber_prison_bars",
                            "latexcraft:latex_prison_bars",
                            "minecraft:iron_bars",
                        ) and _is_overhead_anchored_bars(st, x, y, z, bid, catalog):
                            pass
                        else:
                            add_finding(
                                "FLOATING_PROP",
                                f"{fl_sub}_below",
                                {"pos": [x, y, z], "block": bid, "below": bl_id},
                                bid,
                            )
                            if bid in TALL_OR_STACKED_PLANTS:
                                add_finding(
                                    "STACKED_PLANT_CLIPPING",
                                    "floating_plant",
                                    {"pos": [x, y, z], "block": bid, "below": bl_id},
                                    bid,
                                )
                    elif fl_sub == "grate_or_catwalk_full_0_16":
                        add_finding(
                            "FULL_GRATE_SUPPORT_INFO",
                            fl_sub,
                            {"pos": [x, y, z], "block": bid, "below": bl_id, "below_props": bl_props},
                            bid,
                        )
                    elif fl_sub is not None:
                        # Allow railings/bars/walls to stack on pillars/solid; flag non-full grates/catwalks/slabs/stairs/carpets/etc.
                        if bid in ("latexcraft:industrial_steel_railing", "latexcraft:obsidian_balustrade_railing") and bl_id in ("latexcraft:industrial_steel_railing", "latexcraft:obsidian_balustrade_railing"):
                            pass
                        elif bid in ("latexcraft:latex_prison_bars", "latexcraft:rubber_prison_bars", "latexcraft:steel_prison_bars", "minecraft:iron_bars") and bl_id in ("latexcraft:latex_prison_bars", "latexcraft:rubber_prison_bars", "latexcraft:steel_prison_bars", "minecraft:iron_bars"):
                            pass
                        elif (
                            bid in ("minecraft:lantern", "minecraft:soul_lantern", "latexcraft:bioluminescent_hanging_lantern")
                            and props.get("hanging", "false") == "false"
                            and bl_id.endswith("_wall")
                            and bl_id not in FULL_CUBE_WALL_BLOCKS
                            and bl_props.get("up", "true") == "true"
                        ):
                            pass
                        else:
                            add_finding(
                                "NON_FULL_FLOOR_SUPPORT",
                                fl_sub,
                                {"pos": [x, y, z], "block": bid, "below": bl_id, "below_props": bl_props},
                                bid,
                            )

        # ------------------------------------------------------------------
        # 5) STACKED_PLANT_CLIPPING (base soil, ceiling/glass/bounds clip, wall pinch)
        # ------------------------------------------------------------------
        if bid in TALL_OR_STACKED_PLANTS:
            below = st.get(x, y - 1, z) if y > 0 else None
            is_base = (below is None) or (below[0] != bid and not (bid == "minecraft:kelp" and below[0] == "minecraft:kelp_plant"))
            if is_base and y > 0 and below is not None:
                bl_id, bl_props = below
                if bl_id not in AIR_BLOCKS and bl_id not in FLUID_BLOCKS and bl_id not in IGNORED_META_BLOCKS:
                    if not is_valid_plant_soil(bl_id, bl_props, bid):
                        add_finding(
                            "STACKED_PLANT_CLIPPING",
                            "bad_base_soil",
                            {"pos": [x, y, z], "block": bid, "below": bl_id},
                            bid,
                        )
            elif is_base and bid in AQUATIC_PLANTS and below is not None and below[0] == "minecraft:water":
                add_finding(
                    "STACKED_PLANT_CLIPPING",
                    "floating_aquatic_plant",
                    {"pos": [x, y, z], "block": bid, "below": below[0]},
                    bid,
                )

            # Check top of plant column for ceiling/glass/catwalk/bounds clipping
            above = st.get(x, y + 1, z) if y + 1 < sy else None
            is_top = (above is None) or (above[0] != bid and not (bid == "minecraft:kelp_plant" and above[0] == "minecraft:kelp"))
            if is_top:
                if y + 1 >= sy:
                    add_finding(
                        "STACKED_PLANT_CLIPPING",
                        "bounds_top_clip",
                        {"pos": [x, y, z], "block": bid, "sy": sy},
                        bid,
                    )
                elif above is not None:
                    ab_id, ab_props = above
                    if ab_id not in AIR_BLOCKS and ab_id not in FLUID_BLOCKS and ab_id not in IGNORED_META_BLOCKS:
                        # Giant mushroom stem meeting its cap is expected!
                        if bid in MUSHROOM_STEMS and ab_id in MUSHROOM_CAPS:
                            pass
                        elif bid in AQUATIC_PLANTS and ab_id in ("minecraft:water", "latexcraft:liquid_goo_block", "latexcraft:liquid_latex_block"):
                            pass
                        elif ab_id in TALL_OR_STACKED_PLANTS or ab_id in HANGING_VINES or ab_id in WATER_SURFACE_BLOCKS:
                            pass
                        elif "leaves" in ab_id and bid.endswith("_sapling"):
                            pass
                        else:
                            # Solid block, glass, catwalk, slab, ceiling directly touching plant top!
                            add_finding(
                                "STACKED_PLANT_CLIPPING",
                                "ceiling_clip",
                                {"pos": [x, y, z], "block": bid, "above": ab_id},
                                bid,
                            )

            # Check if plant is pinched/embedded inside solid walls/glass (>=3 solid horizontal neighbors)
            solid_horiz = []
            for ox, _, oz in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
                if st.in_bounds(x + ox, y, z + oz):
                    ne = st.get(x + ox, y, z + oz)
                    if ne is not None and is_solid_frame_block(ne[0], ne[1], catalog):
                        solid_horiz.append(ne[0])
            if len(solid_horiz) >= 3:
                add_finding(
                    "STACKED_PLANT_CLIPPING",
                    "wall_enclosed_clip",
                    {"pos": [x, y, z], "block": bid, "solid_neighbors": len(solid_horiz), "neighbors": solid_horiz},
                    bid,
                )

    # ------------------------------------------------------------------
    # 4) WALL_OVERLAY_CHECKERBOARD (per glowing overlay ID)
    # ------------------------------------------------------------------
    all_overlay_set = {p for ps in overlay_positions.values() for p in ps}
    overlay_summary: dict[str, Any] = {}
    for oid, positions in sorted(overlay_positions.items()):
        pos_set = set(positions)
        isolated_same: list[list[int]] = []
        isolated_any: list[list[int]] = []
        adj_masonry: collections.Counter[str] = collections.Counter()
        for ox, oy, oz in positions:
            same_n = 0
            any_n = 0
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nb = (ox + dx, oy + dy, oz + dz)
                if nb in pos_set:
                    same_n += 1
                if nb in all_overlay_set:
                    any_n += 1
                elif st.in_bounds(*nb):
                    ne = st.get(*nb)
                    if ne is not None and is_masonry_wall_block(ne[0]):
                        adj_masonry[ne[0]] += 1
            if same_n == 0:
                isolated_same.append([ox, oy, oz])
            if any_n == 0:
                isolated_any.append([ox, oy, oz])

        ratio = round(len(positions) / max(1, masonry_count + len(all_overlay_set)), 4)
        top_adj = [{"block": k, "count": v} for k, v in adj_masonry.most_common(5)]
        overlay_summary[oid] = {
            "count": len(positions),
            "isolated_same_id": len(isolated_same),
            "isolated_any_overlay": len(isolated_any),
            "ratio_of_masonry": ratio,
            "top_adjacent_walls": top_adj,
            "sample_isolated": isolated_same[:12],
        }
        if isolated_same or ratio >= 0.04 or len(positions) >= 8:
            sub = "isolated_single_block_patch" if len(isolated_same) >= len(positions) * 0.5 else "excessive_wall_overlay"
            add_finding(
                "WALL_OVERLAY_CHECKERBOARD",
                sub,
                {
                    "block": oid,
                    "count": len(positions),
                    "isolated_same_id": len(isolated_same),
                    "isolated_any_overlay": len(isolated_any),
                    "ratio_of_masonry": ratio,
                    "top_adjacent_walls": top_adj,
                    "sample_isolated": isolated_same[:12],
                    "all_positions_count": len(positions),
                },
                oid,
            )

    return {
        "file": rel_path,
        "size": [sx, sy, sz],
        "data_version": st.data_version,
        "block_cells": len(st.blocks),
        "masonry_count": masonry_count,
        "counts": counts,
        "subtype_counts": {k: dict(v) for k, v in subtype_counts.items() if v},
        "offender_blocks": dict(offender_blocks.most_common(20)),
        "offender_by_category": {k: dict(v.most_common(15)) for k, v in offender_by_cat.items() if v},
        "overlay_summary": overlay_summary,
        "secondary_cracked_counts": dict(secondary_cracked_counts),
        "findings": findings,
    }


# ---------------------------------------------------------------------------
# Report Generation
# ---------------------------------------------------------------------------


def write_markdown_report(report: dict[str, Any], md_path: pathlib.Path) -> None:
    s = report["summary"]
    lines: list[str] = [
        "# LatexCraft NBT Structure Audit Report",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Structures scanned: **{s['structures_scanned']}**",
        f"- Structures with any defect: **{s['structures_with_defects']}**",
        f"- Structures with critical defects (non-full floor / doors / floating / plants / unknown / unpaired): **{s['structures_with_critical_defects']}**",
        "",
        "## Category Counts (Total Instances)",
        "",
        "| Category | Total Findings | Affected Files |",
        "|---|---:|---:|",
    ]
    for cat, total in s["category_totals"].items():
        lines.append(f"| `{cat}` | {total:,} | {s['category_affected_files'][cat]} |")

    lines.extend(["", "## Top Subtypes by Category", ""])
    for cat, subs in s["category_subtypes"].items():
        if not subs:
            continue
        lines.append(f"### `{cat}`")
        for sub, cnt in sorted(subs.items(), key=lambda kv: -kv[1])[:20]:
            lines.append(f"- `{sub}`: {cnt:,}")
        lines.append("")

    lines.extend(["## Top Offending Block IDs (Overall)", ""])
    for bid, cnt in s["top_offending_block_ids"][:35]:
        lines.append(f"- `{bid}`: {cnt:,}")

    lines.extend(["", "## Glowing Wall Overlay Totals", ""])
    for oid, info in s["glowing_overlay_totals"].items():
        lines.append(
            f"- `{oid}`: {info['total_blocks']:,} blocks across {info['files']} files "
            f"(isolated same-ID: {info['isolated_same_id']:,}; top walls: "
            + ", ".join(f"`{w['block']}` ({w['count']})" for w in info["top_adjacent_walls"][:3])
            + ")"
        )

    lines.extend(["", "## Shards (Exact Alphabetical Splits)", ""])
    for k in ("shard_1", "shard_2", "shard_3", "shard_4", "mega_m1", "mega_m2"):
        lst = report["shards"].get(k, [])
        lines.append(f"- **{k}**: {len(lst)} files (`{lst[0]}` .. `{lst[-1]}`)" if lst else f"- **{k}**: 0 files")

    lines.extend(["", "## Top 30 Worst Structures (by critical finding count)", ""])
    worst = sorted(
        report["files"],
        key=lambda f: (
            f["counts"]["NON_FULL_FLOOR_SUPPORT"]
            + f["counts"]["ISOLATED_OR_UNFRAMED_DOOR"]
            + f["counts"]["FLOATING_PROP"]
            + f["counts"]["STACKED_PLANT_CLIPPING"]
            + f["counts"]["UNKNOWN_BLOCK"]
            + f["counts"]["MULTIBLOCK_UNPAIRED"]
        ),
        reverse=True,
    )[:30]
    lines.append("| File | NonFullFloor | Doors | Floating | Plants | Overlay | Unk/Multi |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for f in worst:
        c = f["counts"]
        lines.append(
            f"| `{f['file']}` | {c['NON_FULL_FLOOR_SUPPORT']} | {c['ISOLATED_OR_UNFRAMED_DOOR']} | "
            f"{c['FLOATING_PROP']} | {c['STACKED_PLANT_CLIPPING']} | {c['WALL_OVERLAY_CHECKERBOARD']} | "
            f"{c['UNKNOWN_BLOCK'] + c['MULTIBLOCK_UNPAIRED']} |"
        )

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Minecraft 26.4 .nbt structures for LatexCraft defects.")
    parser.add_argument("--structure-dir", type=pathlib.Path, default=DEFAULT_STRUCT_DIR)
    parser.add_argument("--assets-dir", type=pathlib.Path, default=DEFAULT_ASSETS_DIR)
    parser.add_argument("--shard", choices=("1", "2", "3", "4", "m1", "m2"), default=None)
    parser.add_argument("--only", nargs="*", default=None, help="Specific relative paths or glob patterns.")
    parser.add_argument("--per-file-cap", type=int, default=200, help="Max detailed finding rows stored per category per file.")
    parser.add_argument("--json-out", type=pathlib.Path, default=None)
    parser.add_argument("--md-out", type=pathlib.Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any critical finding is detected.")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    sdir: pathlib.Path = args.structure_dir
    catalog = BlockModelCatalog(args.assets_dir)
    shards = compute_shards(sdir)
    all_rel = shards["all_files"]

    selected_rel = list(all_rel)
    if args.shard is not None:
        key = f"shard_{args.shard}" if args.shard in ("1", "2", "3", "4") else f"mega_{args.shard}"
        selected_rel = shards[key]
    elif args.only:
        sel_set: set[str] = set()
        for pat in args.only:
            norm = pat.replace("\\", "/")
            if norm in all_rel:
                sel_set.add(norm)
            else:
                for p in sdir.glob(norm):
                    if p.is_file() and p.suffix == ".nbt":
                        sel_set.add(p.relative_to(sdir).as_posix())
        selected_rel = sorted(sel_set)

    file_reports: list[dict[str, Any]] = []
    category_totals: collections.Counter[str] = collections.Counter()
    category_files: collections.Counter[str] = collections.Counter()
    category_subtypes: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    global_offenders: collections.Counter[str] = collections.Counter()
    global_offenders_by_cat: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    overlay_totals: dict[str, dict[str, Any]] = {}
    secondary_totals: collections.Counter[str] = collections.Counter()
    files_with_defects = 0
    files_with_critical = 0

    cats = (
        "NON_FULL_FLOOR_SUPPORT",
        "ISOLATED_OR_UNFRAMED_DOOR",
        "FLOATING_PROP",
        "WALL_OVERLAY_CHECKERBOARD",
        "STACKED_PLANT_CLIPPING",
        "UNKNOWN_BLOCK",
        "MULTIBLOCK_UNPAIRED",
        "FULL_GRATE_SUPPORT_INFO",
    )
    critical_cats = (
        "NON_FULL_FLOOR_SUPPORT",
        "ISOLATED_OR_UNFRAMED_DOOR",
        "FLOATING_PROP",
        "STACKED_PLANT_CLIPPING",
        "UNKNOWN_BLOCK",
        "MULTIBLOCK_UNPAIRED",
    )

    for rel in selected_rel:
        fr = audit_structure(sdir / rel, rel, catalog, per_file_cap=args.per_file_cap)
        file_reports.append(fr)
        has_any = False
        has_crit = False
        for cat in cats:
            c = fr["counts"][cat]
            category_totals[cat] += c
            if c > 0:
                category_files[cat] += 1
                has_any = True
                if cat in critical_cats:
                    has_crit = True
        if has_any:
            files_with_defects += 1
        if has_crit:
            files_with_critical += 1
        for cat, smap in fr["subtype_counts"].items():
            for sk, sv in smap.items():
                category_subtypes[cat][sk] += sv
        for bid, cnt in fr["offender_blocks"].items():
            global_offenders[bid] += cnt
        for cat, cmap in fr["offender_by_category"].items():
            for bid, cnt in cmap.items():
                global_offenders_by_cat[cat][bid] += cnt
        for oid, info in fr["overlay_summary"].items():
            ot = overlay_totals.setdefault(
                oid,
                {
                    "total_blocks": 0,
                    "files": 0,
                    "isolated_same_id": 0,
                    "isolated_any_overlay": 0,
                    "adj_walls": collections.Counter(),
                },
            )
            ot["total_blocks"] += info["count"]
            ot["files"] += 1
            ot["isolated_same_id"] += info["isolated_same_id"]
            ot["isolated_any_overlay"] += info["isolated_any_overlay"]
            for w in info["top_adjacent_walls"]:
                ot["adj_walls"][w["block"]] += w["count"]
        for sc, cnt in fr["secondary_cracked_counts"].items():
            secondary_totals[sc] += cnt

    formatted_overlays = {
        oid: {
            "total_blocks": ot["total_blocks"],
            "files": ot["files"],
            "isolated_same_id": ot["isolated_same_id"],
            "isolated_any_overlay": ot["isolated_any_overlay"],
            "top_adjacent_walls": [{"block": k, "count": v} for k, v in ot["adj_walls"].most_common(10)],
        }
        for oid, ot in sorted(overlay_totals.items())
    }

    report: dict[str, Any] = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "structure_dir": str(sdir),
        "assets_dir": str(args.assets_dir),
        "filter_shard": args.shard,
        "filter_only": args.only,
        "summary": {
            "structures_total_in_dir": len(all_rel),
            "structures_scanned": len(file_reports),
            "structures_with_defects": files_with_defects,
            "structures_with_critical_defects": files_with_critical,
            "non_full_floor_support_plus_floating": category_totals["NON_FULL_FLOOR_SUPPORT"] + category_totals["FLOATING_PROP"],
            "category_totals": {c: category_totals[c] for c in cats},
            "category_affected_files": {c: category_files[c] for c in cats},
            "category_subtypes": {c: dict(category_subtypes[c].most_common()) for c in cats},
            "top_offending_block_ids": global_offenders.most_common(50),
            "top_offending_by_category": {c: global_offenders_by_cat[c].most_common(25) for c in cats},
            "glowing_overlay_totals": formatted_overlays,
            "secondary_cracked_totals": dict(secondary_totals.most_common()),
        },
        "shards": shards,
        "files": file_reports,
    }

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.md_out is not None:
        write_markdown_report(report, args.md_out)

    if not args.quiet:
        print(f"Scanned {len(file_reports)}/{len(all_rel)} structures | with_defects={files_with_defects} | with_critical={files_with_critical}")
        for c in cats:
            print(f"  {c:28s}: {category_totals[c]:7,} findings in {category_files[c]:3d} files")
        print(f"  Combined NON_FULL + FLOATING: {category_totals['NON_FULL_FLOOR_SUPPORT'] + category_totals['FLOATING_PROP']:7,}")
        print("\nTop 15 offending block IDs:")
        for bid, cnt in global_offenders.most_common(15):
            print(f"  {cnt:7,}  {bid}")
        print("\nGlowing overlay totals:")
        for oid, info in formatted_overlays.items():
            print(f"  {oid:42s}: {info['total_blocks']:6,} blocks | {info['files']:3d} files | isolated={info['isolated_same_id']:6,}")
        print("\nShards:")
        for k in ("shard_1", "shard_2", "shard_3", "shard_4", "mega_m1", "mega_m2"):
            lst = shards.get(k, [])
            print(f"  {k:10s}: {len(lst):3d} files" + (f"  ({lst[0]} .. {lst[-1]})" if lst else ""))
        if args.json_out:
            print(f"\nJSON report: {args.json_out}")
        if args.md_out:
            print(f"MD report:   {args.md_out}")

    if args.strict and files_with_critical > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
