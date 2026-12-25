#!/usr/bin/env python3
"""Comprehensive zero-fake-pass live QA suite for ALL non-tech mods in OalgoCraft 26.4.

Covers every content mod NOT already tested by the D1-D14 tech factory suites:
  1. dimensions          - Live teleportation, chunk load, terrain scan & render across custom realms
  2. magic               - Magic & occult workstations, BlockEntities, GUIs, items & summons
  3. bosses_mobs         - Bosses, monsters & wildlife live spawn, AI tick, render, damage & cleanup
  4. combat_armor_ui     - Firearms (TaCZ/PointBlank/JEG/NTGL), melee, armor, Curios & special mod UIs
  5. vehicles            - Valkyrien Skies / Eureka ships, Immersive Aircraft / Machinery, MTS benches
  6. cooking_food        - Farmer's Delight (+ addons), Let's Do, Cooking/Farming for Blockheads, eating
  7. deco_utilities      - Supplementaries, Quark, FramedBlocks, Macaw's, Waystones, Easy Villagers, etc.
  8. sweep_all_remaining - Dynamic catch-all sweep of every remaining non-tech content mod in registries
  9. worldgen_normal     - Zero-restart normal Overworld creation + biome/structure locate probes

Uses OalgoMind's stdlib-only Python SDK (`oalgomind_sdk.OalgoMindClient`).
Never launches or kills Minecraft itself; runs against a live local OalgoMind session.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from oalgomind_sdk import OalgoMindClient, OalgoMindError  # noqa: E402

DEFAULT_FLOOR_Y = -60
DEFAULT_OUT_DIR = REPO_ROOT / "qa_outputs" / "nontech"

# Mods already covered by the D1-D14 tech factory QA suites (plus core runtime namespaces).
TECH_AND_CORE_MODS: frozenset[str] = frozenset({
    "minecraft", "neoforge", "oalgomind",
    # D1 Create + addons
    "create", "createaddition", "createdieselgenerators", "createnuclear", "create_new_age",
    "create_connected", "sliceanddice", "create_enchantment_industry", "create_mechanical_extruder",
    "createsifter", "create_power_loader", "createutilities", "createcasing", "createdeco",
    "create_bb", "create_access_denied", "create_dragons_plus", "createoreexcavation",
    "createthreadedtrains", "direct_chute", "garnished", "railways", "smart_bounds", "cccbridge",
    "extra_gauges", "interiors", "pretty_in_pink", "createshufflefilter", "createlazytick",
    "numismatics", "extendedwrenches", "create_hypertube", "mechanicals", "createrailwaysnavigator",
    "createbionics", "create_train_parts", "dndesires", "trading_floor", "create_central_kitchen",
    "createfood", "bellsandwhistles", "copycats",
    # D2 Mekanism + addons
    "mekanism", "mekanismadditions", "mekanismgenerators", "mekanismtools", "mekanismcurios",
    "morenucleosynthesizerrecipes", "mekanism_unleashed", "mekagenjei", "compactmekanismmachinesplus",
    "mekajadeupgrade", "mekanism_lasers", "mekanism_turrets", "mekanismaaa", "mekanisticrouters",
    "mekaweapons", "moremekanismprocessing", "jei_mekanism_multiblocks", "mekanism_extras",
    # D3 AE2 + addons
    "ae2", "ae2wtlib", "aeinfinitybooster", "appflux", "extendedae", "glodium", "megacells",
    "merequester", "ae2netanalyser", "advanced_ae", "appmek", "arseng", "ae2_auto_pattern_upload",
    "ae2cs", "ae2helpers", "ae2lt", "ae2omnicells", "ae2_toggleable_view_cell", "wcwt", "appex",
    "appliedtacz", "createstockbridge", "extendedae_plus", "fulleng", "schematicenergistics",
    "thunderbolt", "ae2importexportcard", "ae2tb", "guideme", "ae2jeiintegration", "appgen",
    "omni_upgrades", "ae2ltpp", "neoecoae", "ae2addonlib",
    # D4 Refined Storage
    "refinedstorage", "refinedstorage_curios_integration", "refinedstorage_mekanism_integration",
    # D5 Immersive Engineering + addons
    "immersiveengineering", "almostunified_ie", "engineered_schematics", "tmted", "ie_pb_processing",
    "iaie", "immeng", "immersiveconvergence", "immersivegeology", "immersivepetroleum",
    "immersiveposts", "jeimultiblocks", "immersivetechnology", "more_immersive_wires",
    "mystical_garden_cloches",
    # D6-D14 Tech / Logistics / Resource Farms / Endgame
    "industrialforegoing", "titanium", "oritech", "enderio", "endercore", "powah", "pneumaticcraft",
    "bigreactors", "zerocore", "sfm", "fluxnetworks", "pipez", "xnet", "xnetgases",
    "modularrouters", "chunkloaders", "ironfurnaces", "storagedrawers", "sophisticatedstorage",
    "sophisticatedbackpacks", "sophisticatedcore", "sophisticatedbackpackscreateintegration",
    "functionalstorage", "toms_storage", "storagenetwork", "trashcans", "itemcollectors",
    "botanypots", "botanytrees", "botanypotstiers", "mysticalagriculture", "mysticalagradditions",
    "productivebees", "productivelib", "easy_mob_farm", "compactmachines",
    "computercraft", "advancedperipherals", "rftoolsbase", "rftoolsbuilder", "rftoolsutility",
    "draconicevolution", "brandonscore", "codechickenlib", "avaritia", "extendedcrafting",
    "tconstruct", "mantle", "cucumber",
})

CUSTOM_DIMENSIONS: tuple[str, ...] = (
    "aether:the_aether",
    "twilightforest:twilight_forest",
    "undergarden:undergarden",
    "deeperdarker:otherside",
    "eternal_starlight:starlight",
    "the_bumblezone:the_bumblezone",
    "bloxysstructures:adventure_realm",
    "arphex:the_webrooms",
    "arphex:the_crawling",
    "macabre:the_pit",
    "macabre:limbo",
    "crimson_curse:drill",
    "minecraft:the_nether",
    "minecraft:the_end",
    "oalgocraft:age07",
    "oalgocraft:age09",
    "oalgocraft:age13",
    "oalgocraft:age14",
    "oalgocraft:age15",
    "oalgocraft:age16",
)

MAGIC_MODS: dict[str, list[str]] = {
    "ars_nouveau": ["imbuement_chamber", "enchanting_apparatus", "scribes_table", "source_jar"],
    "ars_additions": ["ender_source_jar", "source_spawner", "warp_nexus"],
    "ars_ocultas": ["spirit_attuned_crystal", "altar"],
    "irons_spellbooks": ["inscription_table", "scroll_forge", "arcane_anvil", "alchemist_cauldron"],
    "cataclysm_spellbooks": ["spell", "staff"],
    "aces_spell_utils": ["spell", "staff"],
    "occultism": ["golden_sacrificial_bowl", "sacrificial_bowl", "storage_controller", "dimensional_mineshaft"],
    "theurgy": ["calcination_oven", "liquefaction_cauldron", "distiller", "pyromantic_brazier"],
    "malum": ["spirit_altar", "runic_workbench", "spirit_crucible", "totem_base"],
    "forbidden_arcanus": ["hephaestus_forge", "clibano_core", "arcane_crystal_obelisk"],
    "naturesaura": ["nature_altar", "offering_table", "wood_stand", "animal_spawner"],
    "goety": ["dark_altar", "cursed_cage", "soul_absorber", "grim_infuser"],
    "hexerei": ["mixing_cauldron", "herb_drying_rack", "pestle_and_mortar", "dipper"],
    "eidolon_repraised": ["crucible", "worktable", "brazier", "research_table"],
    "summoningrituals": ["altar"],
}

BOSS_AND_MOB_TARGETS: dict[str, list[str]] = {
    "cataclysm": [
        "cataclysm:ignis", "cataclysm:netherite_monstrosity", "cataclysm:ender_guardian",
        "cataclysm:ancient_remnant", "cataclysm:the_harbinger", "cataclysm:maledictus",
        "cataclysm:scylla", "cataclysm:the_leviathan",
    ],
    "bosses_of_mass_destruction": [
        "bosses_of_mass_destruction:lich", "bosses_of_mass_destruction:obsidilith",
        "bosses_of_mass_destruction:gauntlet", "bosses_of_mass_destruction:void_blossom",
    ],
    "mowziesmobs": [
        "mowziesmobs:ferrous_wroughtnaut", "mowziesmobs:frostmaw",
        "mowziesmobs:umvuthi", "mowziesmobs:sculptor", "mowziesmobs:foliaath",
    ],
    "iceandfire": [
        "iceandfire:fire_dragon", "iceandfire:ice_dragon", "iceandfire:lightning_dragon",
        "iceandfire:hippogryph", "iceandfire:gorgon", "iceandfire:cyclops", "iceandfire:hydra",
    ],
    "alexsmobs": [],
    "alexscaves": [],
    "naturalist": [],
    "mutantmonsters": [],
    "friendsandfoes": [],
    "macabre": [],
    "arphex": [],
    "guardvillagers": [],
    "aether": [],
    "deep_aether": [],
    "twilightforest": [],
    "undergarden": [],
    "deeperdarker": [],
    "eternal_starlight": [],
    "the_bumblezone": [],
    "wildernature": [],
    "ecologics": [],
    "environmental": [],
    "upgrade_aquatic": [],
    "atmospheric": [],
    "autumnity": [],
    "neapolitan": [],
    "dungeonsdelight": [],
    "bloxysstructures": [],
}

FIREARM_MODS: tuple[str, ...] = ("tacz", "pointblank", "jeg", "ntgl")
ARMOR_AND_WEAPON_MODS: tuple[str, ...] = (
    "magistuarmory", "armoroftheages", "immersive_armors", "advancednetherite",
    "oalgocraft", "spearsmod", "justhammers", "artifacts", "ironjetpacks",
)
VEHICLE_MODS: tuple[str, ...] = (
    "vs_eureka", "valkyrienskies", "immersive_aircraft", "man_of_many_planes",
    "immersive_machinery", "mts",
)
COOKING_WORKSTATION_MODS: dict[str, list[str]] = {
    "farmersdelight": ["stove", "cooking_pot", "cutting_board", "skillet"],
    "brewinandchewin": ["keg"],
    "cookingforblockheads": ["cooking_table", "oven", "fridge", "sink"],
    "farmingforblockheads": ["market"],
    "vinery": ["grapevine_pot", "fermentation_barrel", "apple_press"],
    "meadow": ["cheese_form", "woodcutter", "cooking_cauldron"],
    "farm_and_charm": ["cooking_pot", "roaster", "stove", "silo"],
    "herbalbrews": ["tea_kettle", "cauldron"],
    "beachparty": ["tiki_bar", "mini_fridge", "palm_bar"],
    "aquaculture": ["tackle_box"],
    "ceramics": ["kiln", "terracotta_bricks", "porcelain_bricks"],
    "bronze": ["bronze_block"],
}
DELIGHT_ADDON_MODS: tuple[str, ...] = (
    "aquaculturedelight", "barbequesdelight", "chefsdelight", "corn_delight", "cratedelight",
    "cuisinedelight", "culturaldelights", "delightful", "dungeonsdelight", "endersdelight",
    "ends_delight", "expandeddelight", "farmersrespite", "fruitsdelight", "minersdelight",
    "moredelight", "mynethersdelight", "oceansdelight", "rusticdelight", "storagedelight",
    "ubesdelight", "veggiesdelight",
)
DECO_UTIL_MODS: dict[str, list[str]] = {
    "supplementaries": ["globe", "notice_board", "safe", "jar", "turn_table"],
    "suppsquared": ["gold_candle_holder", "sack"],
    "amendments": ["carpet_stairs", "double_cake"],
    "spelunkery": ["grindstone", "wooden_rail", "rock_salt_block"],
    "quark": ["crate", "feeding_trough", "chute", "matrix"],
    "framedblocks": ["framing_saw", "framed_cube"],
    "rechiseled": ["chisel"],
    "waystones": ["waystone", "warp_plate"],
    "easy_villagers": ["trader", "auto_trader", "breeder", "iron_farm", "converter", "incubator"],
    "gravestone": ["gravestone"],
    "torchmaster": ["megatorch", "dreadlamp"],
    "buildinggadgets2": ["template_manager"],
    "simplemagnets": ["basic_demagnetization_coil"],
    "comforts": ["sleeping_bag_red", "hammock_red"],
    "connectedglass": ["clear_glass"],
    "cluttered": ["table", "chair"],
    "dramaticdoors": ["tall_oak_door"],
    "mcwbridges": ["oak_log_bridge_middle"],
    "mcwdoors": ["oak_modern_door"],
    "mcwfences": ["oak_picket_fence"],
    "mcwfurnitures": ["oak_desk", "oak_wardrobe"],
    "mcwlights": ["oak_tiki_torch", "street_lamp"],
    "mcwpaintings": ["painting"],
    "mcwpaths": ["andesite_clover_paving"],
    "mcwroofs": ["oak_roof"],
    "mcwstairs": ["oak_compact_stairs"],
    "mcwtrpdoors": ["oak_barn_trapdoor"],
    "mcwwindows": ["oak_window"],
    "lootr": ["lootr_chest"],
    "sereneseasons": ["season_sensor"],
    "notreepunchingremastered": ["flint_knife"],
    "primity": ["block"],
    "effortlessbuilding": ["randomizer_bag"],
    "constructionstick": ["diamond_stick"],
    "wands": ["diamond_wand"],
    "xpbook": ["xp_tome"],
    "antiqueatlas": ["antique_atlas"],
    "naturescompass": ["naturescompass"],
    "explorerscompass": ["explorerscompass"],
    "simple_flint_tools": ["flint_pickaxe"],
}

BLOCK_SKIP_KEYWORDS = (
    "air", "water", "lava", "fire", "portal", "fluid", "flowing", "liquid", "potted_",
    "wall_sign", "wall_banner", "wall_torch", "wall_head", "wall_skull",
    "bed", "door", "double_plant", "tall_", "vine", "kelp", "seagrass",
    "coral_fan", "bubble_column", "moving_piston", "technical", "dummy", "part",
    "dynamic_light", "light_source", "cistern", "experience",
    "placeholder", "invisible", "hitbox", "multiblock_part", "cable_part",
)

ENTITY_SKIP_KEYWORDS = (
    "arrow", "bolt", "bullet", "projectile", "missile", "fireball", "wave", "spark",
    "beam", "blast", "explosion", "particle", "effect", "cloud", "slash", "strike",
    "orb", "falling", "thrown", "egg", "potion", "tnt", "minecart", "hook", "bobber",
    "marker", "dummy", "seat", "chair", "render", "laser", "shockwave", "ring",
    "quake", "rift", "tornado", "vortex", "trail", "breath", "spit", "fang", "spike",
    "crystal", "lightning", "flame", "ember", "nova", "portal", "meteor", "bomb",
    "winch", "hitbox", "multipart", "part", "segment", "tentacle",
)

WORLDGEN_LOCATE_PROBES: tuple[tuple[str, str], ...] = (
    ("biome", "biomesoplenty:lavender_field"),
    ("biome", "terralith:alpha_islands"),
    ("biome", "alexscaves:magnetic_caves"),
    ("biome", "atmospheric:aspen_parkland"),
    ("biome", "autumnity:maple_forest"),
    ("biome", "environmental:pine_barrens"),
    ("structure", "betterdungeons:small_dungeon"),
    ("structure", "betterdeserttemples:desert_temple"),
    ("structure", "betterstrongholds:stronghold"),
    ("structure", "dungeons_arise:foundry"),
    ("structure", "ctov:village_plains"),
    ("structure", "explorify:watchtower_plains"),
    ("structure", "structory:ruin_grassy"),
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", (text or "item").lower()).strip("_")[:56] or "item"


def log(msg: str) -> None:
    ts = dt.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def parse_png_magenta_fraction(png_path: Path) -> dict[str, Any]:
    """Stdlib PNG decoder checking for Nourished/MarieLib #FF00FF magenta UI regression."""
    data = png_path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return {"ok": False, "error": "not_png"}
    pos = 8
    width = height = bit_depth = color_type = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", body[:10])
        elif kind == b"IDAT":
            idat.extend(body)
        elif kind == b"IEND":
            break
    if bit_depth != 8 or color_type not in (2, 6) or width <= 0 or height <= 0:
        return {"ok": True, "width": width, "height": height, "skipped": True}
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    prev = bytearray(stride)
    magenta = 0
    non_black = 0
    total = 0
    step_y = max(1, height // 180)
    step_x = max(1, width // 240)
    idx = 0
    for y in range(height):
        filt = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if filt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        prev = row
        if y % step_y != 0:
            continue
        for x in range(0, width, step_x):
            off = x * bpp
            r, g, b = row[off], row[off + 1], row[off + 2]
            total += 1
            if r > 5 or g > 5 or b > 5:
                non_black += 1
            if r >= 245 and g <= 10 and b >= 245:
                magenta += 1
    return {
        "ok": True,
        "width": width,
        "height": height,
        "sampled": total,
        "nonBlackPct": round(100.0 * non_black / max(1, total), 2),
        "magentaPixels": magenta,
        "magentaPct": round(100.0 * magenta / max(1, total), 3),
    }


class NonTechQA:
    def __init__(
        self,
        client: OalgoMindClient,
        out_dir: Path,
        save_screenshots: bool = True,
        extra_exclude: set[str] | None = None,
    ) -> None:
        self.c = client
        self.out_dir = out_dir
        self.shots_dir = out_dir / "screenshots"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.save_screenshots = save_screenshots
        self.excluded_mods: set[str] = set(TECH_AND_CORE_MODS) | (extra_exclude or set())
        self.tested_mods: set[str] = set()
        self.all_mods_map: dict[str, dict[str, Any]] = {}
        self.report: dict[str, Any] = {
            "startedAt": utc_now(),
            "suite": "qa_nontech_suite",
            "phases": {},
            "summary": {},
        }
        self._cursor_x = 12
        self._cursor_z = 12

    def save_report(self) -> None:
        tmp = self.out_dir / "report.json.tmp"
        dst = self.out_dir / "report.json"
        tmp.write_text(json.dumps(self.report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, dst)

    def next_pad(self, step: int = 6) -> tuple[int, int]:
        x, z = self._cursor_x, self._cursor_z
        self._cursor_x += step
        if self._cursor_x > 260:
            self._cursor_x = 12
            self._cursor_z += step
        return x, z

    def cmd(self, command: str, wait_ticks: int = 2) -> dict[str, Any]:
        try:
            return self.c.rpc("world.command", {"command": command, "waitTicks": wait_ticks}, timeout=30.0)
        except OalgoMindError as exc:
            return {"ok": False, "command": command, "error": str(exc)}

    def error_cursor(self) -> dict[str, int]:
        ls = self.c.rpc("logs.stats", {})
        es = self.c.rpc("errors.stats", {})
        return {
            "logSeq": int(ls.get("lastSeq", 0) or 0),
            "errSeq": int(es.get("latestSeq", 0) or 0),
            "totalCaught": int(es.get("totalCaught", 0) or 0),
        }

    def error_delta(self, before: dict[str, int]) -> dict[str, Any]:
        new_logs: list[dict[str, Any]] = []
        try:
            lr = self.c.rpc("logs.recent", {"sinceSeq": before["logSeq"], "minLevel": "ERROR", "limit": 50})
            for entry in lr.get("entries", lr.get("logs", [])) or []:
                seq = int(entry.get("seq", 0) or 0)
                if seq <= before["logSeq"]:
                    continue
                if entry.get("noiseTag") == "offline_auth":
                    continue
                lvl = str(entry.get("level", "")).upper()
                if lvl in ("ERROR", "FATAL"):
                    new_logs.append({
                        "seq": seq,
                        "level": lvl,
                        "logger": entry.get("logger"),
                        "message": str(entry.get("message", ""))[:260],
                    })
        except Exception:
            pass
        new_cs: list[dict[str, Any]] = []
        try:
            er = self.c.rpc("errors.recent", {"sinceSeq": before["errSeq"], "limit": 50})
            for entry in er.get("entries", er.get("errors", [])) or []:
                seq = int(entry.get("seq", 0) or 0)
                if seq <= before["errSeq"]:
                    continue
                new_cs.append({
                    "seq": seq,
                    "mod": entry.get("mod"),
                    "method": entry.get("method"),
                    "exception": str(entry.get("exception", entry.get("message", "")))[:260],
                })
        except Exception:
            pass
        return {
            "newErrors": new_logs,
            "newCrashShield": new_cs,
            "errorCount": len(new_logs),
            "crashShieldCount": len(new_cs),
        }

    def snap(self, name: str) -> dict[str, Any]:
        if not self.save_screenshots:
            return {"ok": True, "skipped": True}
        path = self.shots_dir / f"{slugify(name)}.png"
        try:
            res = self.c.rpc("vision.save", {"path": str(path)}, timeout=20.0)
            return {"ok": bool(res.get("ok")), "path": str(path), "bytes": res.get("bytes", 0)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def close_ui_safe(self) -> None:
        try:
            ui = self.c.rpc("ui.inspect", {})
            if ui.get("open"):
                self.c.rpc("ui.close", {})
                time.sleep(0.15)
        except Exception:
            pass

    def load_all_mods(self) -> None:
        mods: list[dict[str, Any]] = []
        for offset in (0, 500, 1000):
            res = self.c.rpc("knowledge.mods", {"limit": 500, "offset": offset})
            chunk = res.get("mods", []) if isinstance(res, dict) else []
            mods.extend(chunk)
            if len(chunk) < 500:
                break
        self.all_mods_map = {m["modId"]: m for m in mods if isinstance(m, dict) and m.get("modId")}
        log(f"Loaded live registry catalog: {len(self.all_mods_map)} total mods.")

    def search_mod(self, mod_id: str, kind: str, query: str = "", limit: int = 40) -> list[dict[str, Any]]:
        try:
            res = self.c.rpc("knowledge.search", {
                "modId": mod_id, "type": kind, "query": query, "limit": limit,
            })
            return list(res.get("results", []) or [])
        except Exception:
            return []

    def pick_blocks_for_mod(self, mod_id: str, preferred: list[str], count: int = 3) -> list[dict[str, Any]]:
        chosen: list[dict[str, Any]] = []
        seen: set[str] = set()
        for kw in preferred:
            for item in self.search_mod(mod_id, "block", kw, limit=12):
                bid = item.get("id", "")
                if not bid or bid in seen:
                    continue
                low = bid.split(":", 1)[-1].lower()
                if any(s in low for s in BLOCK_SKIP_KEYWORDS):
                    continue
                chosen.append(item)
                seen.add(bid)
                break
            if len(chosen) >= count:
                return chosen
        # Fallback: prefer block-entity blocks, then any normal solid block
        pool = self.search_mod(mod_id, "block", "", limit=60)
        be_first = sorted(pool, key=lambda r: (0 if r.get("hasBlockEntity") else 1, len(r.get("id", ""))))
        for item in be_first:
            bid = item.get("id", "")
            if not bid or bid in seen:
                continue
            low = bid.split(":", 1)[-1].lower()
            if any(s in low for s in BLOCK_SKIP_KEYWORDS):
                continue
            chosen.append(item)
            seen.add(bid)
            if len(chosen) >= count:
                break
        return chosen

    def pick_items_for_mod(self, mod_id: str, query: str = "", count: int = 2) -> list[dict[str, Any]]:
        pool = self.search_mod(mod_id, "item", query, limit=40)
        if not pool and query:
            pool = self.search_mod(mod_id, "item", "", limit=40)
        chosen: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in pool:
            iid = item.get("id", "")
            if not iid or iid in seen or "spawn_egg" in iid:
                continue
            chosen.append(item)
            seen.add(iid)
            if len(chosen) >= count:
                break
        return chosen

    def pick_entities_for_mod(self, mod_id: str, preferred_ids: list[str] | None = None, count: int = 2) -> list[str]:
        pool = self.search_mod(mod_id, "entity", "", limit=120)
        by_id = {e.get("id", ""): e for e in pool if e.get("id")}
        chosen: list[str] = []
        for pid in (preferred_ids or []):
            if pid in by_id and by_id[pid].get("canSummon", True):
                chosen.append(pid)
            elif pid in by_id:
                chosen.append(pid)
        if chosen:
            return chosen[:max(count, len(chosen))]
        # Filter summonable living mobs (monster / creature / water_creature / underground_water_creature / ambient)
        good_cats = {"monster", "creature", "water_creature", "underground_water_creature", "axolotls", "ambient"}
        candidates = [
            e for e in pool
            if e.get("canSummon", True)
            and str(e.get("category", "")).lower() in good_cats
            and not any(bad in e.get("id", "").lower() for bad in ENTITY_SKIP_KEYWORDS)
        ]
        # Prefer monster/boss/creature with clean display names
        candidates.sort(key=lambda e: (
            0 if str(e.get("category", "")).lower() == "monster" else 1,
            1 if str(e.get("displayName", "")).startswith("entity.") else 0,
            e.get("id", ""),
        ))
        for e in candidates[:count]:
            chosen.append(e["id"])
        return chosen

    def place_and_test_block(
        self,
        block_id: str,
        x: int,
        y: int,
        z: int,
        try_gui: bool = True,
        shot_name: str | None = None,
    ) -> dict[str, Any]:
        """Place block via setblock, verify via spatial.block_at, inspect BE, optionally open GUI."""
        self.close_ui_safe()
        # Move near the target pad first so chunks at far X/Z coordinates are always loaded.
        self.cmd(f"tp @s {x + 0.5} {y} {z + 2.4} 180 18", wait_ticks=2)
        # Clear a 3x3x3 buffer and build a 3x3 solid floor so adjacent fluids cannot wash away blocks.
        self.cmd(f"fill {x - 1} {y - 1} {z - 1} {x + 1} {y - 1} {z + 1} minecraft:stone replace", wait_ticks=1)
        self.cmd(f"fill {x - 1} {y} {z - 1} {x + 1} {y + 2} {z + 1} minecraft:air replace", wait_ticks=1)
        low_id = block_id.lower()
        if any(k in low_id for k in ("drying_rack", "hanging", "chandelier")):
            self.cmd(f"setblock {x} {y + 1} {z} minecraft:oak_planks replace", wait_ticks=1)
        setblock_spec = block_id
        if block_id.startswith("lootr:") and any(k in low_id for k in ("chest", "barrel", "shulker")):
            setblock_spec = f'{block_id}{{LootTable:"minecraft:chests/simple_dungeon"}}'
        r = self.cmd(f"setblock {x} {y} {z} {setblock_spec} replace", wait_ticks=3)
        at = self.c.rpc("spatial.block_at", {"x": x, "y": y, "z": z})
        placed_id = str(at.get("id", ""))
        placed_ok = (placed_id == block_id)
        out: dict[str, Any] = {
            "block": block_id,
            "pos": [x, y, z],
            "placed": placed_ok,
            "actualBlock": placed_id,
            "hasBlockEntity": bool(at.get("hasBlockEntity")),
            "guiOpened": False,
            "screenClass": "",
        }
        if not placed_ok:
            out["cmdResult"] = str(r.get("logsDelta") or r.get("output") or r.get("error") or "")[:160]
            return out

        if out["hasBlockEntity"]:
            try:
                be = self.c.rpc("raycast.block_entity", {"x": x, "y": y, "z": z})
                out["beOk"] = bool(be.get("ok"))
                out["beType"] = be.get("type") or be.get("id") or ""
            except Exception as exc:
                out["beOk"] = False
                out["beError"] = str(exc)[:120]

        if try_gui:
            # Move next to the block and clear path
            self.cmd(f"setblock {x} {y} {z + 2} minecraft:air replace", wait_ticks=1)
            self.cmd(f"setblock {x} {y + 1} {z + 2} minecraft:air replace", wait_ticks=1)
            self.cmd(f"tp @s {x + 0.5} {y} {z + 2.4} 180 18", wait_ticks=2)
            try:
                self.c.rpc("aim.look_at", {"x": x + 0.5, "y": y + 0.5, "z": z + 0.5})
                time.sleep(0.15)
                self.c.rpc("block.interact", {"x": x, "y": y, "z": z, "face": "south", "hand": "main"})
                time.sleep(0.35)
                ui = self.c.rpc("ui.inspect", {})
                if ui.get("open"):
                    out["guiOpened"] = True
                    out["screenClass"] = str(ui.get("screenClass", ""))
                    out["screenTitle"] = str(ui.get("title", ""))
                    out["slotCount"] = int(ui.get("slotCount", 0) or 0)
                    if shot_name:
                        out["guiShot"] = self.snap(shot_name)
                    self.c.rpc("ui.close", {})
                    time.sleep(0.15)
            except Exception as exc:
                out["interactError"] = str(exc)[:140]
                self.close_ui_safe()
        return out

    def give_and_hold_item(self, item_id: str, slot: int = 0, use_item: bool = False) -> dict[str, Any]:
        self.close_ui_safe()
        r = self.cmd(f"item replace entity @s hotbar.{slot} with {item_id} 1", wait_ticks=2)
        try:
            self.c.rpc("input.hotbar", {"slot": slot})
            time.sleep(0.12)
        except Exception:
            pass
        inv = self.c.rpc("player.inventory", {})
        held = ""
        selected = inv.get("selectedItem") or inv.get("mainHand") or inv.get("heldItem") or {}
        if isinstance(selected, dict):
            held = str(selected.get("itemId") or selected.get("id") or selected.get("item") or "")
        if not held:
            for s in inv.get("hotbar", []) or []:
                if isinstance(s, dict) and s.get("slot") == slot:
                    held = str(s.get("itemId") or s.get("id") or s.get("item") or "")
                    break
        base_item_id = item_id.split("[", 1)[0].strip()
        cmd_blob = str(r.get("logsDelta") or r.get("output") or "").lower()
        ok = (held == base_item_id) or (bool(r.get("ok")) and "unknown" not in cmd_blob and "expected" not in cmd_blob)
        out: dict[str, Any] = {"item": item_id, "given": ok, "held": held}
        if use_item and ok:
            try:
                self.c.rpc("block.use_item", {"hand": "main"})
                time.sleep(0.25)
                ui = self.c.rpc("ui.inspect", {})
                if ui.get("open"):
                    out["openedScreen"] = str(ui.get("screenClass", ""))
            except Exception as exc:
                out["useError"] = str(exc)[:120]
            finally:
                self.close_ui_safe()
        return out

    def wait_for_gamemode(self, expected: str, timeout_s: float = 4.0) -> str:
        deadline = time.monotonic() + timeout_s
        actual = ""
        target = expected.strip().lower()
        while time.monotonic() < deadline:
            try:
                st = self.c.rpc("player.vitals", {})
                if st.get("ok") is not False:
                    actual = str(st.get("gameMode", "")).strip().lower()
                    if actual == target:
                        return actual
            except Exception:
                pass
            time.sleep(0.2)
        return actual

    def compute_forward_target(self, distance: float = 16.0) -> dict[str, float]:
        try:
            st = self.c.rpc("player.vitals", {})
            if st.get("ok") is False:
                return {"x": 0.0, "y": float(DEFAULT_FLOOR_Y) + 1.62, "z": -distance}
            pos = st.get("position") or st.get("pos") or {}
            px = float(pos.get("x", 0.0))
            py = float(pos.get("eyeY", float(pos.get("y", DEFAULT_FLOOR_Y)) + 1.62))
            pz = float(pos.get("z", 0.0))
            yaw_rad = math.radians(float(st.get("yaw", 180.0)))
            return {
                "x": round(px - math.sin(yaw_rad) * distance, 2),
                "y": round(py, 2),
                "z": round(pz + math.cos(yaw_rad) * distance, 2),
            }
        except Exception:
            return {"x": 0.0, "y": float(DEFAULT_FLOOR_Y) + 1.62, "z": -distance}

    def spawn_render_damage_cleanup_entity(
        self,
        entity_id: str,
        x: int,
        y: int,
        z: int,
        save_shot: bool = False,
        do_damage: bool = True,
    ) -> dict[str, Any]:
        """Spawn entity live, verify via entity.scan, force render via look+capture, damage, clean up."""
        self.close_ui_safe()
        # Keep player safe distance away on loaded ground facing the spawn point
        self.cmd(f"tp @s {x + 0.5} {y + 3} {z + 8.5} 180 15", wait_ticks=4)
        self.cmd(f"fill {x - 1} {y - 1} {z - 1} {x + 1} {y - 1} {z + 1} minecraft:stone replace", wait_ticks=1)
        r = self.cmd(f"summon {entity_id} {x + 0.5} {y + 0.5} {z + 0.5}", wait_ticks=6)
        time.sleep(0.35)
        scan = self.c.rpc("entity.scan", {"radius": 48})
        matched = [
            e for e in (scan.get("entities") or [])
            if str(e.get("typeId") or e.get("type") or "") == entity_id
        ]
        spawned = len(matched) > 0
        out: dict[str, Any] = {
            "entity": entity_id,
            "spawned": spawned,
            "foundCount": len(matched),
        }
        if spawned:
            ent = matched[0]
            out["entityPos"] = [ent.get("x"), ent.get("y"), ent.get("z")]
            out["className"] = ent.get("className", "")
            try:
                self.c.rpc("aim.look_at", {
                    "x": float(ent.get("x", x + 0.5)),
                    "y": float(ent.get("y", y + 1.0)) + 0.8,
                    "z": float(ent.get("z", z + 0.5)),
                })
                time.sleep(0.25)
                if save_shot:
                    out["shot"] = self.snap(f"entity_{entity_id}")
                else:
                    cap = self.c.rpc("vision.capture", {"downscale": 4, "format": "jpeg"}, timeout=15.0)
                    out["renderCaptured"] = bool(cap.get("ok"))
            except Exception as exc:
                out["renderError"] = str(exc)[:120]
            if do_damage:
                self.cmd(f"damage @e[type={entity_id},distance=..40,limit=1] 4 minecraft:generic", wait_ticks=4)
            # Clean removal (teleport into void + kill so no death explosions/loot spam)
            self.cmd(f"tp @e[type={entity_id},distance=..60] 0 -300 0", wait_ticks=2)
            self.cmd(f"kill @e[type={entity_id},distance=..350]", wait_ticks=2)
            self.cmd("kill @e[type=minecraft:item,distance=..40]", wait_ticks=1)
        else:
            out["cmdOutput"] = str(r.get("logsDelta") or r.get("output") or r.get("error") or "")[:160]
        return out

    # ------------------------------------------------------------------
    # Phase 1: Custom Dimensions
    # ------------------------------------------------------------------
    def phase_dimensions(self) -> dict[str, Any]:
        log("=== PHASE 1: DIMENSIONS ===")
        results: list[dict[str, Any]] = []
        passed = 0
        for dim in CUSTOM_DIMENSIONS:
            ns = dim.split(":", 1)[0]
            if ns != "minecraft" and ns in self.excluded_mods:
                continue
            cur = self.error_cursor()
            self.close_ui_safe()
            # Some dimensions use y=80..120; player is in creative so hovering is safe
            target_y = 70 if dim == "minecraft:the_nether" else 110
            cmd_res = self.cmd(f"execute in {dim} run tp @s 0 {target_y} 0", wait_ticks=12)
            entered = False
            actual_dim = ""
            dim_deadline = time.monotonic() + 12.0
            while time.monotonic() < dim_deadline:
                st = self.c.world_status()
                actual_dim = str(st.get("dimension", ""))
                if actual_dim == dim:
                    entered = True
                    time.sleep(1.5)
                    break
                time.sleep(0.5)
            non_air = 0
            shot = None
            if entered:
                try:
                    # Scan a generous column around player (some sky dims have islands nearby)
                    scan = self.c.rpc("spatial.scan", {"radius": 8, "heightDown": 24, "heightUp": 12})
                    non_air = int(scan.get("nonAirCount", scan.get("solidCount", 0)) or 0)
                    if non_air == 0 and scan.get("palette"):
                        non_air = max(0, len(scan.get("palette", [])) - 1)
                except Exception:
                    pass
                shot = self.snap(f"dim_{dim}")
                # Return safely to Overworld
                self.cmd(f"execute in minecraft:overworld run tp @s 0 {DEFAULT_FLOOR_Y} 0", wait_ticks=8)
                time.sleep(1.0)
            delta = self.error_delta(cur)
            ok = entered and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
            if ok:
                passed += 1
            if ns != "minecraft":
                self.tested_mods.add(ns)
            rec = {
                "dimension": dim,
                "entered": entered,
                "actualDimension": actual_dim,
                "nonAirBlocksNear": non_air,
                "shot": shot,
                "cmdOk": cmd_res.get("ok"),
                **delta,
                "pass": ok,
            }
            results.append(rec)
            log(f"  DIM {dim:36s} entered={entered} nonAir={non_air:4d} errs={delta['errorCount']} cs={delta['crashShieldCount']}")
        # Wait briefly for Overworld chunks around the test pad to mesh before subsequent phases.
        time.sleep(2.0)
        phase = {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "results": results,
        }
        self.report["phases"]["dimensions"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 2: Magic & Occult Mods
    # ------------------------------------------------------------------
    def phase_magic(self) -> dict[str, Any]:
        log("=== PHASE 2: MAGIC & OCCULT MODS ===")
        results: list[dict[str, Any]] = []
        passed = 0
        for mod_id, prefs in MAGIC_MODS.items():
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            blocks = self.pick_blocks_for_mod(mod_id, prefs, count=3)
            block_res: list[dict[str, Any]] = []
            for idx, b in enumerate(blocks):
                px, pz = self.next_pad(5)
                shot_name = f"magic_{mod_id}_{idx}" if b.get("hasBlockEntity") else None
                block_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=True, shot_name=shot_name))

            items = self.pick_items_for_mod(mod_id, query="", count=2)
            item_res = [self.give_and_hold_item(it["id"], slot=i % 8, use_item=(i == 0)) for i, it in enumerate(items)]

            ents = self.pick_entities_for_mod(mod_id, count=1)
            ent_res = []
            for eid in ents:
                ex, ez = self.next_pad(10)
                ent_res.append(self.spawn_render_damage_cleanup_entity(eid, ex, DEFAULT_FLOOR_Y, ez, save_shot=False))

            delta = self.error_delta(cur)
            blocks_ok = all(r["placed"] for r in block_res) if block_res else True
            items_ok = all(r["given"] for r in item_res) if item_res else True
            ents_ok = all(r["spawned"] for r in ent_res) if ent_res else True
            ok = blocks_ok and items_ok and ents_ok and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
            if ok:
                passed += 1
            guis = sum(1 for r in block_res if r.get("guiOpened"))
            rec = {
                "modId": mod_id,
                "blocks": block_res,
                "items": item_res,
                "entities": ent_res,
                "guisOpened": guis,
                **delta,
                "pass": ok,
            }
            results.append(rec)
            log(f"  MAGIC {mod_id:24s} blk={sum(r['placed'] for r in block_res)}/{len(block_res)} "
                f"gui={guis} itm={sum(r['given'] for r in item_res)}/{len(item_res)} "
                f"ent={sum(r['spawned'] for r in ent_res)}/{len(ent_res)} "
                f"err={delta['errorCount']} cs={delta['crashShieldCount']} pass={ok}")
        phase = {"total": len(results), "passed": passed, "failed": len(results) - passed, "results": results}
        self.report["phases"]["magic"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 3: Bosses, Monsters & Wildlife
    # ------------------------------------------------------------------
    def phase_bosses_mobs(self) -> dict[str, Any]:
        log("=== PHASE 3: BOSSES, MONSTERS & WILDLIFE ===")
        results: list[dict[str, Any]] = []
        passed = 0
        total_entities = 0
        spawned_entities = 0
        for mod_id, curated in BOSS_AND_MOB_TARGETS.items():
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            target_count = len(curated) if curated else (4 if mod_id in ("alexsmobs", "alexscaves", "mutantmonsters", "macabre", "arphex", "friendsandfoes", "naturalist") else 2)
            ents = self.pick_entities_for_mod(mod_id, preferred_ids=curated, count=target_count)
            ent_res: list[dict[str, Any]] = []
            for idx, eid in enumerate(ents):
                # Use dedicated boss pad far from placed structures
                bx = -120 - (idx % 4) * 18
                bz = 20 + (len(results) % 12) * 18
                save_shot = bool(curated and idx < 2)
                r = self.spawn_render_damage_cleanup_entity(eid, bx, DEFAULT_FLOOR_Y, bz, save_shot=save_shot)
                ent_res.append(r)
                total_entities += 1
                if r["spawned"]:
                    spawned_entities += 1
            # For Ice & Fire also place a Dragon Forge block!
            extra_blocks = []
            if mod_id == "iceandfire":
                for b in self.pick_blocks_for_mod(mod_id, ["dragonforge_fire_core", "lectern"], count=2):
                    px, pz = self.next_pad(5)
                    extra_blocks.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=True))
            delta = self.error_delta(cur)
            ok = (all(r["spawned"] for r in ent_res) if ent_res else True) and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
            if ok:
                passed += 1
            rec = {
                "modId": mod_id,
                "entities": ent_res,
                "extraBlocks": extra_blocks,
                **delta,
                "pass": ok,
            }
            results.append(rec)
            log(f"  MOBS  {mod_id:28s} spawned={sum(r['spawned'] for r in ent_res)}/{len(ent_res)} "
                f"err={delta['errorCount']} cs={delta['crashShieldCount']} pass={ok}")
        phase = {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "totalEntitiesTested": total_entities,
            "entitiesSpawned": spawned_entities,
            "results": results,
        }
        self.report["phases"]["bosses_mobs"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 4: Combat, Firearms, Weapons, Armor & Special Mod UIs
    # ------------------------------------------------------------------
    def phase_combat_armor_ui(self) -> dict[str, Any]:
        log("=== PHASE 4: COMBAT, FIREARMS, ARMOR & SPECIAL UIS ===")
        firearms_res: list[dict[str, Any]] = []
        for mod_id in FIREARM_MODS:
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            benches = self.pick_blocks_for_mod(mod_id, ["gun_smith_table", "printer", "gunmetal_workbench", "workbench"], count=2)
            bench_res = []
            for idx, b in enumerate(benches):
                px, pz = self.next_pad(5)
                bench_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=True, shot_name=f"gun_gui_{mod_id}_{idx}"))
            # Pick a real gun/weapon item (avoid pegboards, benches, ammo, magazines).
            non_gun_words = ("pegboard", "bench", "table", "printer", "loader", "ammo", "bullet", "magazine", "attachment", "blueprint", "box", "case", "block")
            pool_items = self.search_mod(mod_id, "item", "", limit=80)
            gun_test: dict[str, Any] = {}
            if mod_id == "tacz":
                tacz_spec = 'tacz:modern_kinetic_gun[minecraft:custom_data={GunId:"tacz:ak47",GunFireMode:"AUTO",GunCurrentAmmoCount:30,HasBulletInBarrel:1b}]'
                gun_test = self.give_and_hold_item(tacz_spec, slot=0, use_item=False)
                if not gun_test.get("given"):
                    gun_test = self.give_and_hold_item("tacz:modern_kinetic_gun", slot=0, use_item=False)
                gun_test["item"] = "tacz:modern_kinetic_gun(tacz:ak47)"
            else:
                weapons = [
                    i for i in pool_items
                    if not any(bad in i.get("id", "").lower() for bad in non_gun_words)
                    and (
                        i.get("weapon")
                        or any(k in i.get("id", "").lower() for k in ("gun", "rifle", "pistol", "shotgun", "glock", "ak", "m4", "revolver", "minigun", "sniper", "smg"))
                    )
                ]
                if not weapons:
                    weapons = self.pick_items_for_mod(mod_id, "", count=1)
                if weapons:
                    gun_test = self.give_and_hold_item(weapons[0]["id"], slot=0, use_item=False)
            if gun_test:
                try:
                    gun_test["weaponInfo"] = self.c.rpc("combat.weapon_info", {})
                except Exception as exc:
                    gun_test["weaponInfoError"] = str(exc)[:120]
                gun_test["firstPersonShot"] = self.snap(f"gun_fp_{mod_id}")
                try:
                    target = self.compute_forward_target(16.0)
                    gun_test["shootResult"] = self.c.rpc(
                        "combat.shoot",
                        {**target, "rounds": 2, "reloadIfEmpty": False},
                        timeout=10.0,
                    )
                    time.sleep(0.25)
                    gun_test["reloadResult"] = self.c.rpc("combat.reload", {}, timeout=10.0)
                    time.sleep(0.2)
                except Exception as exc:
                    gun_test["fireError"] = str(exc)[:120]
            delta = self.error_delta(cur)
            ok = (all(r["placed"] for r in bench_res) if bench_res else True) and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
            rec = {"modId": mod_id, "workbenches": bench_res, "gun": gun_test, **delta, "pass": ok}
            firearms_res.append(rec)
            log(f"  GUN   {mod_id:18s} benches={sum(r['placed'] for r in bench_res)}/{len(bench_res)} "
                f"gun={gun_test.get('item', 'none')} err={delta['errorCount']} cs={delta['crashShieldCount']}")

        armor_res: list[dict[str, Any]] = []
        for mod_id in ARMOR_AND_WEAPON_MODS:
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            pool = self.search_mod(mod_id, "item", "", limit=80)
            equipped = []
            for slot_name, kw in (("armor.chest", "chestplate"), ("armor.head", "helmet"), ("armor.legs", "leggings"), ("armor.feet", "boots")):
                match = next((x["id"] for x in pool if kw in x.get("id", "").lower()), None)
                if match:
                    r = self.cmd(f"item replace entity @s {slot_name} with {match} 1", wait_ticks=1)
                    equipped.append({"slot": slot_name, "item": match, "ok": bool(r.get("ok"))})
            # Also hold a weapon/tool/artifact
            weap = next((x["id"] for x in pool if x.get("weapon") or x.get("tool") or any(k in x.get("id", "") for k in ("sword", "spear", "hammer", "axe", "jetpack"))), None)
            if not weap and pool:
                weap = pool[0]["id"]
            held_res = self.give_and_hold_item(weap, slot=1, use_item=False) if weap else {}
            cap = self.c.rpc("vision.capture", {"downscale": 4, "format": "jpeg"}, timeout=15.0)
            delta = self.error_delta(cur)
            ok = delta["crashShieldCount"] == 0 and delta["errorCount"] == 0 and bool(cap.get("ok"))
            armor_res.append({"modId": mod_id, "equipped": equipped, "held": held_res, **delta, "pass": ok})
            log(f"  GEAR  {mod_id:20s} equipped={len(equipped)} held={held_res.get('item', 'none')} err={delta['errorCount']} cs={delta['crashShieldCount']}")
        # Clear test armor
        for slot_name in ("armor.head", "armor.chest", "armor.legs", "armor.feet"):
            self.cmd(f"item replace entity @s {slot_name} with minecraft:air", wait_ticks=1)

        # Special Mod UIs (uses ui.list_keys + ui.press_keybind so unfocused windows still work)
        special_uis: list[dict[str, Any]] = []
        key_mappings: list[dict[str, Any]] = []
        try:
            kr = self.c.rpc("ui.list_keys", {})
            key_mappings = list(kr.get("keys", kr.get("keyMappings", [])) or [])
        except Exception:
            key_mappings = []

        def _find_keybind(terms: tuple[str, ...], exclude_terms: tuple[str, ...] = ()) -> dict[str, Any] | None:
            for km in key_mappings:
                if km.get("isUnbound"):
                    continue
                blob = " ".join(str(km.get(f, "")) for f in ("name", "category", "categoryLabel")).lower()
                if any(ex in blob for ex in exclude_terms):
                    continue
                if any(t in blob for t in terms):
                    return km
            return None

        def _test_keybind_ui(
            ui_name: str,
            mod_ids: tuple[str, ...],
            search_terms: tuple[str, ...],
            shot_name: str,
            check_magenta: bool = False,
            exclude_terms: tuple[str, ...] = (),
            expected_screen_substr: str = "",
        ) -> None:
            if not any(m in self.all_mods_map for m in mod_ids):
                return
            if any(m in self.excluded_mods for m in mod_ids):
                return
            for m in mod_ids:
                if m in self.all_mods_map:
                    self.tested_mods.add(m)
            cur = self.error_cursor()
            self.close_ui_safe()
            km = _find_keybind(search_terms, exclude_terms=exclude_terms)
            if not km:
                delta = self.error_delta(cur)
                special_uis.append({
                    "name": ui_name,
                    "opened": False,
                    "keybind": None,
                    "reason": "keybind_not_found_or_unbound",
                    **delta,
                    "pass": False,
                })
                log(f"  UI    {ui_name:20s} keybind not found/unbound")
                return
            try:
                self.c.rpc("ui.press_keybind", {"name": km["name"], "action": "tap"})
                time.sleep(0.6)
                ui = self.c.rpc("ui.inspect", {})
                opened = bool(ui.get("open"))
                shot = self.snap(shot_name) if opened else None
                magenta_check = (
                    parse_png_magenta_fraction(Path(shot["path"]))
                    if (check_magenta and shot and shot.get("ok") and shot.get("path"))
                    else {}
                )
                self.close_ui_safe()
                delta = self.error_delta(cur)
                screen_cls = str(ui.get("screenClass", ""))
                screen_matches = (not expected_screen_substr) or (expected_screen_substr.lower() in screen_cls.lower())
                no_magenta = (magenta_check.get("magentaPixels", 0) == 0) if magenta_check.get("ok") else True
                ok = opened and screen_matches and no_magenta and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
                special_uis.append({
                    "name": ui_name,
                    "keybind": km["name"],
                    "opened": opened,
                    "screenClass": screen_cls,
                    "screenMatchesExpected": screen_matches,
                    "shot": shot,
                    "magentaCheck": magenta_check,
                    **delta,
                    "pass": ok,
                })
                mag_val = magenta_check.get("magentaPixels", -1) if check_magenta else "n/a"
                log(f"  UI    {ui_name:20s} key={km['name']} opened={opened} screen={ui.get('screenClass','')} magenta={mag_val} err={delta['errorCount']}")
            except Exception as exc:
                self.close_ui_safe()
                special_uis.append({"name": ui_name, "keybind": km["name"], "opened": False, "error": str(exc), "pass": False})

        # 1. Nourished Diet screen + zero #FF00FF magenta pixel check
        _test_keybind_ui(
            "nourished_diet",
            ("nourished", "marieslib"),
            ("nourished", "diet"),
            "ui_nourished_diet",
            check_magenta=True,
        )
        # 2. JourneyMap fullscreen map
        _test_keybind_ui(
            "journeymap_map",
            ("journeymap",),
            ("key.journeymap.map_toggle", "key.journeymap.map_toggle_alt"),
            "ui_journeymap",
            exclude_terms=("minimap", "waypoint", "zoom", "preset"),
        )
        # 3. Pufferfish's Skills skill tree
        _test_keybind_ui(
            "puffish_skills",
            ("puffish_skills",),
            ("puffish_skills", "skills"),
            "ui_puffish_skills",
            expected_screen_substr="puffish",
        )
        # 4. Curios screen
        _test_keybind_ui(
            "curios_gui",
            ("curios",),
            ("key.curios.open", "curios"),
            "ui_curios",
        )
        # 5. Better Advancements screen
        _test_keybind_ui(
            "betteradvancements",
            ("betteradvancements",),
            ("key.advancements", "advancements"),
            "ui_advancements",
        )

        # 6. FTB Quests Book
        if "ftbquests" in self.all_mods_map and "ftbquests" not in self.excluded_mods:
            self.tested_mods.add("ftbquests")
            if "ftblibrary" in self.all_mods_map:
                self.tested_mods.add("ftblibrary")
            cur = self.error_cursor()
            self.close_ui_safe()
            self.give_and_hold_item("ftbquests:book", slot=2, use_item=False)
            try:
                self.c.rpc("block.use_item", {"hand": "main"})
                time.sleep(0.6)
                ui = self.c.rpc("ui.inspect", {})
                opened = bool(ui.get("open"))
                shot = self.snap("ui_ftbquests") if opened else None
                self.close_ui_safe()
                delta = self.error_delta(cur)
                special_uis.append({
                    "name": "ftbquests_book",
                    "opened": opened,
                    "screenClass": ui.get("screenClass", ""),
                    "shot": shot,
                    **delta,
                    "pass": opened and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0,
                })
                log(f"  UI    ftbquests_book      opened={opened} screen={ui.get('screenClass','')} err={delta['errorCount']}")
            except Exception as exc:
                self.close_ui_safe()
                special_uis.append({"name": "ftbquests_book", "opened": False, "error": str(exc), "pass": False})

        # 7. JEI live search inside survival inventory screen
        if "jei" in self.all_mods_map and "jei" not in self.excluded_mods:
            self.tested_mods.add("jei")
            cur = self.error_cursor()
            self.close_ui_safe()
            self.cmd("gamemode survival", wait_ticks=2)
            actual_mode = self.wait_for_gamemode("survival", timeout_s=4.0)
            try:
                jei_res = self.c.rpc("ui.jei_search", {"query": "diamond", "openInventory": True})
                time.sleep(0.45)
                ui = self.c.rpc("ui.inspect", {})
                shot = self.snap("ui_jei_search")
                self.close_ui_safe()
                delta = self.error_delta(cur)
                ok = bool(jei_res.get("ok")) and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
                special_uis.append({
                    "name": "jei_search",
                    "gameModeBefore": actual_mode,
                    "opened": bool(ui.get("open")),
                    "jeiOk": bool(jei_res.get("ok")),
                    "method": jei_res.get("method", ""),
                    "code": jei_res.get("code", ""),
                    "error": jei_res.get("error", ""),
                    "screenClass": ui.get("screenClass", ""),
                    "shot": shot,
                    **delta,
                    "pass": ok,
                })
                log(f"  UI    jei_search          mode={actual_mode} ok={jei_res.get('ok')} method={jei_res.get('method','')} err={delta['errorCount']}")
            except Exception as exc:
                self.close_ui_safe()
                special_uis.append({"name": "jei_search", "opened": False, "error": str(exc), "pass": False})
            finally:
                self.cmd("gamemode creative", wait_ticks=2)
                self.wait_for_gamemode("creative", timeout_s=3.0)

        all_items = firearms_res + armor_res + special_uis
        passed = sum(1 for x in all_items if x.get("pass"))
        phase = {
            "total": len(all_items),
            "passed": passed,
            "failed": len(all_items) - passed,
            "firearms": firearms_res,
            "armorAndWeapons": armor_res,
            "specialUis": special_uis,
        }
        self.report["phases"]["combat_armor_ui"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 5: Vehicles & Physics
    # ------------------------------------------------------------------
    def phase_vehicles(self) -> dict[str, Any]:
        log("=== PHASE 5: VEHICLES & PHYSICS ===")
        results: list[dict[str, Any]] = []
        passed = 0
        for mod_id in VEHICLE_MODS:
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            block_res: list[dict[str, Any]] = []
            ent_res: list[dict[str, Any]] = []
            item_res: list[dict[str, Any]] = []

            if mod_id == "vs_eureka":
                blocks = self.pick_blocks_for_mod(mod_id, ["oak_ship_helm", "engine", "floater", "balloon", "anchor"], count=4)
                for idx, b in enumerate(blocks):
                    px, pz = self.next_pad(5)
                    block_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=True, shot_name=f"veh_{mod_id}_{idx}"))
            elif mod_id == "mts":
                # MTS tile-entity benches require pack-definition NBT when placed via raw /setblock;
                # test real MTS items in-hand so we verify mod integration without bogus empty-NBT MTSERRORs.
                for it in self.pick_items_for_mod(mod_id, "", count=4):
                    item_res.append(self.give_and_hold_item(it["id"], slot=3, use_item=False))
            elif mod_id in ("immersive_aircraft", "man_of_many_planes", "immersive_machinery"):
                pool = self.search_mod(mod_id, "entity", "", limit=30)
                veh_ids = [e["id"] for e in pool if e.get("canSummon", True) and not any(bad in e["id"].lower() for bad in ("bullet", "bomb", "arrow", "hook", "projectile"))][:4]
                for idx, vid in enumerate(veh_ids):
                    vx, vz = self.next_pad(10)
                    ent_res.append(self.spawn_render_damage_cleanup_entity(vid, vx, DEFAULT_FLOOR_Y, vz, save_shot=(idx == 0), do_damage=False))
                for it in self.pick_items_for_mod(mod_id, "", count=2):
                    item_res.append(self.give_and_hold_item(it["id"], slot=3, use_item=False))
            else:
                for it in self.pick_items_for_mod(mod_id, "", count=2):
                    item_res.append(self.give_and_hold_item(it["id"], slot=3, use_item=False))

            delta = self.error_delta(cur)
            ok = (
                (all(r["placed"] for r in block_res) if block_res else True)
                and (all(r["spawned"] for r in ent_res) if ent_res else True)
                and (all(r["given"] for r in item_res) if item_res else True)
                and delta["crashShieldCount"] == 0
                and delta["errorCount"] == 0
            )
            if ok:
                passed += 1
            results.append({
                "modId": mod_id,
                "blocks": block_res,
                "entities": ent_res,
                "items": item_res,
                **delta,
                "pass": ok,
            })
            log(f"  VEH   {mod_id:22s} blk={sum(r['placed'] for r in block_res)}/{len(block_res)} "
                f"ent={sum(r['spawned'] for r in ent_res)}/{len(ent_res)} "
                f"err={delta['errorCount']} cs={delta['crashShieldCount']} pass={ok}")
        phase = {"total": len(results), "passed": passed, "failed": len(results) - passed, "results": results}
        self.report["phases"]["vehicles"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 6: Cooking, Farming, Food & Nutrition
    # ------------------------------------------------------------------
    def phase_cooking_food(self) -> dict[str, Any]:
        log("=== PHASE 6: COOKING, FARMING & FOOD ===")
        results: list[dict[str, Any]] = []
        passed = 0
        for mod_id, prefs in COOKING_WORKSTATION_MODS.items():
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            blocks = self.pick_blocks_for_mod(mod_id, prefs, count=3)
            block_res = []
            for idx, b in enumerate(blocks):
                px, pz = self.next_pad(5)
                shot_name = f"cook_{mod_id}_{idx}" if b.get("hasBlockEntity") else None
                block_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=True, shot_name=shot_name))
            items = self.pick_items_for_mod(mod_id, "", count=2)
            item_res = [self.give_and_hold_item(it["id"], slot=4, use_item=False) for it in items]
            delta = self.error_delta(cur)
            ok = (all(r["placed"] for r in block_res) if block_res else True) and delta["crashShieldCount"] == 0 and delta["errorCount"] == 0
            if ok:
                passed += 1
            results.append({"modId": mod_id, "blocks": block_res, "items": item_res, **delta, "pass": ok})
            log(f"  COOK  {mod_id:22s} blk={sum(r['placed'] for r in block_res)}/{len(block_res)} "
                f"gui={sum(1 for r in block_res if r.get('guiOpened'))} err={delta['errorCount']} cs={delta['crashShieldCount']}")

        # Delight addons: 1 block + 1 food/item per addon
        for mod_id in DELIGHT_ADDON_MODS:
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            blocks = self.pick_blocks_for_mod(mod_id, [], count=1)
            block_res = []
            for b in blocks:
                px, pz = self.next_pad(4)
                block_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=False))
            items = self.pick_items_for_mod(mod_id, "", count=2)
            item_res = [self.give_and_hold_item(it["id"], slot=5, use_item=False) for it in items]
            delta = self.error_delta(cur)
            ok = (
                (all(r["placed"] for r in block_res) if block_res else True)
                and (all(r["given"] for r in item_res) if item_res else True)
                and delta["crashShieldCount"] == 0
                and delta["errorCount"] == 0
            )
            if ok:
                passed += 1
            results.append({"modId": mod_id, "blocks": block_res, "items": item_res, **delta, "pass": ok})
        log(f"  DELIGHT ADDONS tested: {sum(1 for r in results if r['modId'] in DELIGHT_ADDON_MODS)}")

        # Live food eating check (Farmer's Delight burger/stew in Survival)
        eat_cur = self.error_cursor()
        self.cmd("gamemode survival", wait_ticks=2)
        self.cmd("effect give @s minecraft:hunger 2 60 true", wait_ticks=25)
        self.give_and_hold_item("farmersdelight:hamburger", slot=0, use_item=False)
        try:
            eat_res = self.c.rpc("survival.eat_now", {"force": True}, timeout=20.0)
        except Exception as exc:
            eat_res = {"ok": False, "error": str(exc)}
        self.cmd("effect clear @s", wait_ticks=1)
        self.cmd("gamemode creative", wait_ticks=2)
        eat_delta = self.error_delta(eat_cur)
        log(f"  EAT   farmersdelight:hamburger -> ok={eat_res.get('ok')} err={eat_delta['errorCount']} cs={eat_delta['crashShieldCount']}")

        phase = {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "eatTest": {"result": eat_res, **eat_delta},
            "results": results,
        }
        self.report["phases"]["cooking_food"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 7: Decoration, Building, Utilities & QoL
    # ------------------------------------------------------------------
    def phase_deco_utilities(self) -> dict[str, Any]:
        log("=== PHASE 7: DECORATION, BUILDING & UTILITIES ===")
        results: list[dict[str, Any]] = []
        passed = 0
        for mod_id, prefs in DECO_UTIL_MODS.items():
            if mod_id not in self.all_mods_map or mod_id in self.excluded_mods:
                continue
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            blocks = self.pick_blocks_for_mod(mod_id, prefs, count=2)
            block_res = []
            for idx, b in enumerate(blocks):
                px, pz = self.next_pad(4)
                try_gui = bool(b.get("hasBlockEntity")) or mod_id in ("framedblocks", "waystones", "easy_villagers", "supplementaries", "quark", "buildinggadgets2")
                shot_name = f"deco_{mod_id}_{idx}" if (try_gui and idx == 0) else None
                block_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=try_gui, shot_name=shot_name))
            items = self.pick_items_for_mod(mod_id, prefs[0] if prefs else "", count=1)
            item_res = [self.give_and_hold_item(it["id"], slot=6, use_item=(mod_id in ("rechiseled", "xpbook"))) for it in items]
            delta = self.error_delta(cur)
            ok = (
                (all(r["placed"] for r in block_res) if block_res else True)
                and (all(r["given"] for r in item_res) if item_res else True)
                and delta["crashShieldCount"] == 0
                and delta["errorCount"] == 0
            )
            if ok:
                passed += 1
            results.append({"modId": mod_id, "blocks": block_res, "items": item_res, **delta, "pass": ok})
            log(f"  DECO  {mod_id:24s} blk={sum(r['placed'] for r in block_res)}/{len(block_res)} "
                f"gui={sum(1 for r in block_res if r.get('guiOpened'))} itm={sum(r['given'] for r in item_res)}/{len(item_res)} "
                f"err={delta['errorCount']} cs={delta['crashShieldCount']}")
        phase = {"total": len(results), "passed": passed, "failed": len(results) - passed, "results": results}
        self.report["phases"]["deco_utilities"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 8: Exhaustive Catch-All Sweep of EVERY Remaining Non-Tech Mod
    # ------------------------------------------------------------------
    def phase_sweep_remaining(self) -> dict[str, Any]:
        log("=== PHASE 8: EXHAUSTIVE SWEEP OF REMAINING NON-TECH CONTENT MODS ===")
        remaining: list[tuple[str, dict[str, Any]]] = []
        for mod_id, info in sorted(self.all_mods_map.items()):
            if mod_id in self.excluded_mods or mod_id in self.tested_mods:
                continue
            cnt = info.get("counts") or {}
            tot = int(cnt.get("blocks", 0)) + int(cnt.get("items", 0)) + int(cnt.get("entities", 0)) + int(cnt.get("menus", 0))
            if tot > 0:
                remaining.append((mod_id, info))
        log(f"  Remaining untested non-tech content mods: {len(remaining)}")
        results: list[dict[str, Any]] = []
        passed = 0
        for mod_id, info in remaining:
            self.tested_mods.add(mod_id)
            cur = self.error_cursor()
            blocks = self.pick_blocks_for_mod(mod_id, [], count=2)
            block_res = []
            for b in blocks:
                px, pz = self.next_pad(4)
                block_res.append(self.place_and_test_block(b["id"], px, DEFAULT_FLOOR_Y, pz, try_gui=bool(b.get("hasBlockEntity"))))
            items = self.pick_items_for_mod(mod_id, "", count=2)
            item_res = [self.give_and_hold_item(it["id"], slot=7, use_item=False) for it in items]
            ents = self.pick_entities_for_mod(mod_id, count=1)
            ent_res = []
            for eid in ents:
                ex, ez = self.next_pad(10)
                ent_res.append(self.spawn_render_damage_cleanup_entity(eid, ex, DEFAULT_FLOOR_Y, ez, save_shot=False))
            delta = self.error_delta(cur)
            ok = (
                (all(r["placed"] for r in block_res) if block_res else True)
                and (all(r["given"] for r in item_res) if item_res else True)
                and (all(r["spawned"] for r in ent_res) if ent_res else True)
                and delta["crashShieldCount"] == 0
                and delta["errorCount"] == 0
            )
            if ok:
                passed += 1
            results.append({
                "modId": mod_id,
                "displayName": info.get("displayName", ""),
                "blocks": block_res,
                "items": item_res,
                "entities": ent_res,
                **delta,
                "pass": ok,
            })
            log(f"  SWEEP {mod_id:28s} blk={sum(r['placed'] for r in block_res)}/{len(block_res)} "
                f"itm={sum(r['given'] for r in item_res)}/{len(item_res)} "
                f"ent={sum(r['spawned'] for r in ent_res)}/{len(ent_res)} "
                f"err={delta['errorCount']} cs={delta['crashShieldCount']}")
        phase = {"total": len(results), "passed": passed, "failed": len(results) - passed, "results": results}
        self.report["phases"]["sweep_all_remaining"] = phase
        self.save_report()
        return phase

    # ------------------------------------------------------------------
    # Phase 9: Zero-Restart Normal Overworld Worldgen & Structure Probe
    # ------------------------------------------------------------------
    def phase_worldgen_normal(self) -> dict[str, Any]:
        log("=== PHASE 9: NORMAL OVERWORLD WORLDGEN & STRUCTURE PROBE ===")
        cur = self.error_cursor()
        self.close_ui_safe()
        res = self.c.rpc(
            "world.create_flat",
            {
                "name": "OalgoMind_NonTech_Worldgen",
                "displayName": "OalgoMind_NonTech_Worldgen",
                "overwrite": True,
                "disconnectFirst": True,
                "allowCommands": True,
                "generateStructures": True,
                "bonusChest": False,
                "hardcore": False,
                "gameMode": "creative",
                "difficulty": "normal",
                "preset": "normal",
            },
            timeout=180.0,
        )
        entered = False
        deadline = time.monotonic() + 180.0
        while time.monotonic() < deadline:
            try:
                st = self.c.world_status()
                scr = str(st.get("screenClass") or st.get("screen") or "")
                if (st.get("inWorld") or st.get("hasPlayer")) and "Loading" not in scr and "Progress" not in scr:
                    entered = True
                    break
            except Exception:
                pass
            time.sleep(2.0)
        time.sleep(4.0)
        try:
            self.c.rpc("world.dismiss_pause", {})
        except Exception:
            pass

        probes: list[dict[str, Any]] = []
        shot = None
        if entered:
            self.cmd("oalgocraft age set @s 16", wait_ticks=4)
            self.cmd("oalgocraft boss unlock @s", wait_ticks=2)
            self.cmd("gamemode creative", wait_ticks=2)
            self.cmd("time set noon", wait_ticks=2)
            self.cmd("weather clear", wait_ticks=2)
            shot = self.snap("worldgen_normal_overworld")
            for kind, target in WORLDGEN_LOCATE_PROBES:
                pcur = self.error_cursor()
                before_chat_len = 0
                try:
                    c0 = self.c.rpc("chat.recent", {"limit": 50})
                    msgs0 = c0.get("messages") or c0.get("entries") or []
                    before_chat_len = max((int(m.get("seq", 0) or 0) for m in msgs0 if isinstance(m, dict)), default=len(msgs0))
                except Exception:
                    pass
                lr = self.cmd(f"locate {kind} {target}", wait_ticks=10)
                reply_text = ""
                poll_deadline = time.monotonic() + 5.0
                while time.monotonic() < poll_deadline:
                    chunks: list[str] = []
                    for entry in (lr.get("logsDelta") or []):
                        if isinstance(entry, dict):
                            chunks.append(str(entry.get("message", "")))
                        else:
                            chunks.append(str(entry))
                    try:
                        c1 = self.c.rpc("chat.recent", {"limit": 30})
                        msgs1 = c1.get("messages") or c1.get("entries") or []
                        for m in msgs1:
                            if isinstance(m, dict):
                                mseq = int(m.get("seq", 0) or 0)
                                if mseq > before_chat_len:
                                    chunks.append(str(m.get("text") or m.get("message") or m.get("raw") or ""))
                    except Exception:
                        pass
                    joined = " | ".join(s.strip() for s in chunks if s and s.strip())
                    low = joined.lower()
                    if any(k in low for k in ("nearest", "blocks away", "is at", "could not find", "there is no", "unknown")):
                        reply_text = joined
                        break
                    time.sleep(0.35)
                low_out = reply_text.lower()
                found = ("nearest" in low_out or "blocks away" in low_out or "is at" in low_out)
                unknown = ("could not find" in low_out or "unknown" in low_out or "there is no" in low_out)
                pdelta = self.error_delta(pcur)
                ns = target.split(":", 1)[0]
                if found and ns in self.all_mods_map:
                    self.tested_mods.add(ns)
                probes.append({
                    "kind": kind,
                    "target": target,
                    "found": found,
                    "notFoundOrUnknown": unknown,
                    "output": reply_text[:240],
                    **pdelta,
                })
                log(f"  LOCATE {kind:9s} {target:36s} found={found} out={reply_text[:80]!r} err={pdelta['errorCount']}")
        delta = self.error_delta(cur)
        phase = {
            "enteredNormalWorld": entered,
            "createResult": res,
            "shot": shot,
            "locateProbes": probes,
            "locateFound": sum(1 for p in probes if p["found"]),
            "locateTotal": len(probes),
            **delta,
            "pass": entered and delta["crashShieldCount"] == 0,
        }
        self.report["phases"]["worldgen_normal"] = phase
        self.save_report()
        return phase

    def run(self, phases: list[str] | None = None) -> dict[str, Any]:
        self.load_all_mods()
        # Unlock all Ages and boss progression so dimension/item/entity tests are not Age-gated
        self.cmd("oalgocraft age set @s 16", wait_ticks=4)
        self.cmd("oalgocraft boss unlock @s", wait_ticks=2)
        self.cmd("gamemode creative", wait_ticks=2)
        self.cmd("difficulty normal", wait_ticks=2)
        self.cmd("gamerule mob_griefing false", wait_ticks=2)
        self.cmd("gamerule spawn_mobs false", wait_ticks=2)
        self.cmd("time set noon", wait_ticks=1)
        self.cmd("weather clear", wait_ticks=1)
        self.cmd("kill @e[type=!minecraft:player,distance=..160]", wait_ticks=2)
        ordered: list[tuple[str, Any]] = [
            ("dimensions", self.phase_dimensions),
            ("magic", self.phase_magic),
            ("bosses_mobs", self.phase_bosses_mobs),
            ("combat_armor_ui", self.phase_combat_armor_ui),
            ("vehicles", self.phase_vehicles),
            ("cooking_food", self.phase_cooking_food),
            ("deco_utilities", self.phase_deco_utilities),
            ("sweep_all_remaining", self.phase_sweep_remaining),
            ("worldgen_normal", self.phase_worldgen_normal),
        ]
        selected = set(phases) if phases else None
        for name, fn in ordered:
            if selected and name not in selected:
                continue
            t0 = time.monotonic()
            fn()
            self.report["phases"][name]["durationSec"] = round(time.monotonic() - t0, 2)
            self.save_report()

        perf = self.c.rpc("perf.stats", {})
        ls = self.c.rpc("logs.stats", {})
        es = self.c.rpc("errors.stats", {})
        self.report["finishedAt"] = utc_now()
        self.report["summary"] = {
            "uniqueNonTechModsTested": len(self.tested_mods),
            "testedModsList": sorted(self.tested_mods),
            "finalPerf": {
                "fps": perf.get("fps"),
                "tps": perf.get("tps"),
                "mspt": perf.get("mspt"),
                "heapUsedMb": perf.get("heapUsedMb"),
                "heapMaxMb": perf.get("heapMaxMb"),
            },
            "logCounts": ls.get("countsByLevel"),
            "crashShieldTotal": es.get("totalCaught"),
            "crashShieldByMod": es.get("byMod"),
        }
        self.save_report()
        log(f"DONE! Unique non-tech mods tested: {len(self.tested_mods)} | "
            f"CrashShield total: {es.get('totalCaught')} | Report: {self.out_dir / 'report.json'}")
        return self.report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Live OalgoMind QA suite for all non-tech mods in OalgoCraft 26.4.")
    p.add_argument("--game-dir", type=Path, default=None, help="Path to Minecraft game directory containing .oalgomind-session.json.")
    p.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for report.json and screenshots.")
    p.add_argument("--phases", type=str, default=None, help="Optional comma-separated list of phase names to run.")
    p.add_argument("--exclude-mods", type=str, default="", help="Optional comma-separated extra mod IDs to skip.")
    p.add_argument("--no-screenshots", action="store_true", help="Skip saving PNG screenshots.")
    p.add_argument("--strict-exit", action="store_true", help="Exit with code 1 if any phase reports failures or CrashShield catches.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=60.0)
    h = client.health()
    if not h.get("ok"):
        raise RuntimeError(f"OalgoMind /health not OK: {h}")
    phases = [s.strip() for s in args.phases.split(",") if s.strip()] if args.phases else None
    extra_excl = {s.strip() for s in args.exclude_mods.split(",") if s.strip()}
    runner = NonTechQA(client, args.out_dir, save_screenshots=not args.no_screenshots, extra_exclude=extra_excl)
    report = runner.run(phases=phases)
    if args.strict_exit:
        total_failed = sum(int(p.get("failed", 0) or 0) for p in report.get("phases", {}).values() if isinstance(p, dict))
        cs_total = int((report.get("summary") or {}).get("crashShieldTotal", 0) or 0)
        if total_failed > 0 or cs_total > 0:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
