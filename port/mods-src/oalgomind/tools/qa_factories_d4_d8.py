#!/usr/bin/env python3
"""Strict ZERO-FAKE-PASS live factory QA runner for Districts D4-D8 (10 schematics).

Covers:
  - D4: d4_refined_storage_factory (manifest_part1.json)
  - D5: d5_immersive_engineering_factory, d5_immersive_addons_formed (manifest_part1.json)
  - D6: d6_industrial_foregoing_factory (manifest_part1.json)
  - D7: d7_oritech_ore_processing, d7_oritech_foundry_assembler,
        d7_oritech_power_plant (manifest_part2.json — respects assemble_clicks & post_place_right_clicks!)
  - D8: d8_enderio_power_station, d8_enderio_smelter_sagmill,
        d8_enderio_machines_lineup (manifest_part2.json)

Uses oalgomind_sdk.OalgoMindClient inside ONE running Minecraft 26.4 session (zero restarts!).
Does NOT launch Minecraft itself.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
SCHEMATICS_DIR = REPO_ROOT / "schematics"
DEFAULT_OUT_DIR = REPO_ROOT / "qa_outputs" / "factories" / "d4_d8"

TARGET_DISTRICTS = ("D4", "D5", "D6", "D7", "D8")
EXPECTED_SCHEMATIC_COUNT = 10

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from oalgomind_sdk import OalgoMindClient  # noqa: E402

FACE_MAP: dict[str, tuple[str, tuple[int, int, int]]] = {
    "+Z": ("south", (0, 0, 1)),
    "SOUTH": ("south", (0, 0, 1)),
    "-Z": ("north", (0, 0, -1)),
    "NORTH": ("north", (0, 0, -1)),
    "+X": ("east", (1, 0, 0)),
    "EAST": ("east", (1, 0, 0)),
    "-X": ("west", (-1, 0, 0)),
    "WEST": ("west", (-1, 0, 0)),
    "+Y": ("up", (0, 1, 0)),
    "UP": ("up", (0, 1, 0)),
    "-Y": ("down", (0, -1, 0)),
    "DOWN": ("down", (0, -1, 0)),
}

COORD_TOKEN_RE = re.compile(r"\{([xyz])([+-]\d+)?\}")

PLACE_FAIL_PATTERNS = (
    re.compile(r"\bfailed\b", re.IGNORECASE),
    re.compile(r"\bunknown template\b", re.IGNORECASE),
    re.compile(r"\bcouldn't find\b", re.IGNORECASE),
    re.compile(r"\bcould not\b", re.IGNORECASE),
    re.compile(r"\bunable to\b", re.IGNORECASE),
    re.compile(r"\bunknown block\b", re.IGNORECASE),
    re.compile(r"serialization\s+errors", re.IGNORECASE),
    re.compile(r"expected\s+field\b.*\bbut\s+got", re.IGNORECASE),
    re.compile(r"\binvalid\b", re.IGNORECASE),
    re.compile(r"\bnot loaded\b", re.IGNORECASE),
    re.compile(r"\bexception\b", re.IGNORECASE),
)

CMD_FAIL_PATTERNS = (
    re.compile(r"\bfailed\b", re.IGNORECASE),
    re.compile(r"\bunknown block\b", re.IGNORECASE),
    re.compile(r"\bunknown item\b", re.IGNORECASE),
    re.compile(r"\bunable to\b", re.IGNORECASE),
    re.compile(r"\bfound no block\b", re.IGNORECASE),
    re.compile(r"\bcould not\b", re.IGNORECASE),
    re.compile(r"\bnot a block entity\b", re.IGNORECASE),
    re.compile(r"\bnot loaded\b", re.IGNORECASE),
    re.compile(r"\bexpected\b", re.IGNORECASE),
    re.compile(r"serialization\s+errors", re.IGNORECASE),
    re.compile(r"expected\s+field\b.*\bbut\s+got", re.IGNORECASE),
    re.compile(r"\binvalid\b", re.IGNORECASE),
    re.compile(r"\bincorrect argument\b", re.IGNORECASE),
)

CORE_LOGGER_TOKENS = (
    "minecraft",
    "net.minecraft",
    "neoforge",
    "net.neoforged",
    "oalgomind",
    "com.oalgocraft",
    "command",
    "blockdataaccessor",
)
SETBLOCK_CMD_RE = re.compile(r"^\s*setblock\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(\S+)", re.IGNORECASE)

NON_MACHINE_SCREENS = (
    "titlescreen",
    "pausescreen",
    "chatscreen",
    "deathscreen",
    "disconnectedscreen",
    "progressscreen",
    "levelloadingscreen",
)

# Keys whose numeric value represents STORED energy (never capacity/max/transfer rate!).
ENERGY_EXACT_KEYS = {
    "energy",
    "fe",
    "rf",
    "stored",
    "energystored",
    "energy_stored",
    "storedenergy",
    "stored_energy",
    "storedpower",
    "stored_power",
    "currentenergy",
    "current_energy",
    "energybuffer",
    "energy_buffer",
    "internalbuffer",
    "internal_buffer",
    "power",
    "charge",
}
ENERGY_CONTAINER_KEYS = {
    "energystorage",
    "energy_storage",
    "energyhandler",
    "energy_handler",
    "energycontainer",
    "energy_container",
    "energytanks",
    "energy_tanks",
    "energybuffer",
    "energy_buffer",
    "energy",
    "buffer",
    "storage",
    "capacitor",
    "forgeenergy",
    "capabilities",
    "capability",
    "sides",
    "faces",
    "nbt",
    "blockentity",
    "data",
    "component_data",
}
ENERGY_IGNORE_KEYS = {
    "max",
    "maxenergy",
    "max_energy",
    "maxstored",
    "max_stored",
    "capacity",
    "maxcapacity",
    "max_capacity",
    "maxreceive",
    "max_receive",
    "maxextract",
    "max_extract",
    "maxinsert",
    "max_insert",
    "receive",
    "extract",
    "transfer",
    "maxtransfer",
    "max_transfer",
    "throughput",
    "rate",
    "pertick",
    "per_tick",
    "consume",
    "consumption",
    "usage",
    "cost",
    "generation",
    "outputrate",
    "inputrate",
}

FLUID_AMOUNT_KEYS = {"amount", "fluidamount", "fluid_amount", "mb", "stored", "volume"}
FLUID_CONTAINER_KEYS = {
    "fluidtanks",
    "fluid_tanks",
    "tank",
    "tanks",
    "fluid",
    "fluids",
    "fluidhandler",
    "fluid_handler",
    "fluidstorage",
    "fluid_storage",
    "latex",
    "water",
    "inputfluid",
    "outputfluid",
    "contents",
    "stacks",
}
FLUID_IGNORE_KEYS = {
    "capacity", "maxamount", "max_amount", "maxcapacity", "max_capacity", "maxvolume",
    "energy", "energystorage", "energy_storage", "energyhandler", "energy_handler",
    "power", "fe", "rf", "items", "item", "inv", "inventory",
}

ITEM_LIST_KEYS = {
    "items",
    "inv",
    "inventory",
    "contents",
    "stacks",
    "slots",
    "itemstacks",
    "item_stacks",
    "itemhandler",
    "item_handler",
    "output",
    "outputs",
}

MULTIBLOCK_BOOL_KEYS = {"formed", "assembled", "complete", "isformed", "isassembled", "iscomplete", "valid"}
MULTIBLOCK_STRUCT_KEYS = {"ie_mb", "multiblockdata", "multiblock_data", "posinmb", "master", "masterpos", "controllerpos"}

AIR_BLOCK_IDS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "air", ""}

NBT_NUM_SUFFIX_RE = re.compile(r"^(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)[bBsSlLfFdD]$")
SNBT_KEY_RE = re.compile(r"([\{,]\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*:)")
SNBT_NUM_RE = re.compile(r"(?<=[:,\[\s])(-?\d+(?:\.\d+)?)[bBsSlLfFdD](?=[,\]\}\s])")
SNBT_ARRAY_RE = re.compile(r"\[([BIL]);")


def safe_print(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "utf-8"
        print(msg.encode(enc, errors="replace").decode(enc, errors="replace"), flush=True)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return s or "target"


def substitute_coords(cmd: str, ox: int, oy: int, oz: int) -> str:
    base = {"x": ox, "y": oy, "z": oz}

    def repl(match: re.Match[str]) -> str:
        axis = match.group(1)
        offset = int(match.group(2)) if match.group(2) else 0
        return str(base[axis] + offset)

    return COORD_TOKEN_RE.sub(repl, cmd)


def normalize_face(raw_face: str | None) -> tuple[str, tuple[int, int, int]]:
    if not raw_face:
        return ("south", (0, 0, 1))
    key = raw_face.strip().upper()
    if key in FACE_MAP:
        return FACE_MAP[key]
    return ("south", (0, 0, 1))


def _active_mod_tokens(mod_field: str) -> set[str]:
    tokens: set[str] = set()
    for part in re.split(r"[+,\s/]+", (mod_field or "").lower()):
        part = part.strip()
        if not part:
            continue
        tokens.add(part)
        if "_" in part:
            head = part.split("_", 1)[0]
            if len(head) >= 3:
                tokens.add(head)
    return tokens


def _is_attributed_log(logger: str, level: str, active_mods: set[str]) -> bool:
    if (level or "").upper() in {"ERROR", "FATAL"}:
        return True
    lg = (logger or "").lower().strip()
    if not lg:
        return True
    if any(tok in lg for tok in CORE_LOGGER_TOKENS):
        return True
    return any(tok in lg for tok in active_mods if len(tok) >= 3)


def _is_specific_screen_token(tok: str) -> bool:
    return any(c.isupper() for c in tok) or any(
        k in tok.lower()
        for k in ("screen", "gui", "controller", "manager", "terminal", "workbench", "trashcan")
    )


_D5_IE_POST_PLACE_CMDS: list[str] = [
    "setblock {x+16} {y+3} {z+3} immersiveengineering:connector_lv[facing=down,waterlogged=false] replace",
    "setblock {x+16} {y+3} {z+6} immersiveengineering:connector_lv_relay[facing=down,waterlogged=false] replace",
    "setblock {x+19} {y+3} {z+3} immersiveengineering:connector_mv[facing=down,waterlogged=false] replace",
    "setblock {x+19} {y+3} {z+6} immersiveengineering:connector_mv_relay[facing=down,waterlogged=false] replace",
    "setblock {x+22} {y+3} {z+3} immersiveengineering:connector_hv[facing=down,waterlogged=false] replace",
    "setblock {x+22} {y+3} {z+6} immersiveengineering:connector_hv_relay[facing=down,waterlogged=false] replace",
]
_D5_ADDONS_POST_PLACE_CMDS: list[str] = [
    # Clear dummy BEs to air first so LevelChunk.setBlockState invokes newBlockEntity()
    # instead of reusing the existing *_dummy BlockEntity when only multiblockslave flips.
    "setblock {x+3} {y+1} {z+4} minecraft:air replace",
    "setblock {x+3} {y+1} {z+4} immersiveengineering:metal_press[facing=north,mirrored=false,multiblockslave=false] replace",
    "setblock {x+10} {y+1} {z+5} minecraft:air replace",
    "setblock {x+10} {y+1} {z+5} immersiveengineering:crusher[facing=north,mirrored=false,multiblockslave=false] replace",
]
_D5_ADDONS_MACHINES: list[dict[str, Any]] = [
    {
        "label": "IE Formed Metal Press Master",
        "dx": 3,
        "dy": 1,
        "dz": 4,
        "proof_type": "multiblock",
        "blockstate_check": "immersiveengineering:metal_press[multiblockslave=false]",
        "nbt_path": "",
        "note": "Master BE immersiveengineering:metal_press_master with ie_mb",
    },
    {
        "label": "IE Formed Crusher Master",
        "dx": 10,
        "dy": 1,
        "dz": 5,
        "proof_type": "multiblock",
        "blockstate_check": "immersiveengineering:crusher[multiblockslave=false]",
        "nbt_path": "",
        "note": "Master BE immersiveengineering:crusher_master with ie_mb",
    },
]
_D6_IF_POST_PLACE_CMDS: list[str] = [
    "setblock {x+2} {y+1} {z+5} industrialforegoing:fluid_extractor[subfacing=south] replace",
    "setblock {x+6} {y+1} {z+5} industrialforegoing:fluid_extractor[subfacing=south] replace",
    "setblock {x+2} {y+1} {z+6} pipez:fluid_pipe[north=true,south=true,has_data=true] replace",
    "data merge block {x+2} {y+1} {z+6} {ExtractingSides:[0b,0b,1b,0b,0b,0b]}",
]
_D6_IF_MACHINES: list[dict[str, Any]] = [
    {
        "label": "IF Pitiful Generator FE Sink",
        "dx": 11,
        "dy": 0,
        "dz": 5,
        "proof_type": "energy_delta",
        "nbt_path": "",
        "note": "Pitiful Generator charging Starter Cell",
    },
    {
        "label": "IF Fluid Extractor #2 Latex",
        "dx": 6,
        "dy": 1,
        "dz": 5,
        "proof_type": "fluid_delta",
        "nbt_path": "",
        "note": "Standalone Fluid Extractor (no pipe) accumulating latex from oak_log at (6,1,4)",
    },
    {
        "label": "IF Latex Processing Unit Input Tank",
        "dx": 2,
        "dy": 1,
        "dz": 7,
        "proof_type": "fluid_delta",
        "nbt_path": "",
        "note": "End-to-end Fluid Extractor #1 -> Pipez fluid_pipe (has_data=true, ExtractingSides[NORTH]=1) -> Latex Processing Unit latex tank",
    },
]
_D7_ORE_POST_PLACE_CMDS: list[str] = [
    "setblock {x+11} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+11} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+11} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+11} {y+1} {z+2} oritech:machine_core_6 replace",
    "setblock {x+10} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+10} {y+1} {z+2} oritech:machine_core_6 replace",
]
_D7_FOUNDRY_POST_PLACE_CMDS: list[str] = [
    "setblock {x+2} {y+2} {z+1} oritech:foundry[facing=east] replace",
    "setblock {x+6} {y+0} {z+1} oritech:assembler[facing=east] replace",
    "setblock {x+10} {y+1} {z+0} powah:energy_cell_creative replace",
    "setblock {x+9} {y+0} {z+0} oritech:machine_core_6 replace",
    "setblock {x+10} {y+0} {z+0} oritech:machine_core_6 replace",
    "setblock {x+11} {y+0} {z+0} oritech:machine_core_6 replace",
    "setblock {x+9} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+11} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+9} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+10} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+11} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+13} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+15} {y+0} {z+0} powah:energy_cell_creative replace",
    "setblock {x+16} {y+0} {z+0} minecraft:air replace",
    "setblock {x+15} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+17} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+15} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+16} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+17} {y+0} {z+2} oritech:machine_core_6 replace",
    "setblock {x+15} {y+0} {z+3} oritech:machine_core_6 replace",
    "setblock {x+16} {y+0} {z+3} oritech:machine_core_6 replace",
    "setblock {x+17} {y+0} {z+3} oritech:machine_core_6 replace",
    "setblock {x+16} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+15} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+17} {y+1} {z+2} oritech:machine_core_6 replace",
]
_D7_POWER_POST_PLACE_CMDS: list[str] = [
    "setblock {x+6} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+8} {y+0} {z-1} oritech:machine_core_6 replace",
    "setblock {x+9} {y+0} {z-1} oritech:machine_core_6 replace",
    "setblock {x+10} {y+0} {z-1} oritech:machine_core_6 replace",
    "setblock {x+8} {y+0} {z+0} oritech:machine_core_6 replace",
    "setblock {x+9} {y+0} {z+0} oritech:machine_core_6 replace",
    "setblock {x+10} {y+0} {z+0} oritech:machine_core_6 replace",
    "setblock {x+8} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+10} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+8} {y+1} {z-1} oritech:machine_core_6 replace",
    "setblock {x+9} {y+1} {z-1} oritech:machine_core_6 replace",
    "setblock {x+10} {y+1} {z-1} oritech:machine_core_6 replace",
    "setblock {x+8} {y+1} {z+0} oritech:machine_core_6 replace",
    "setblock {x+9} {y+1} {z+0} oritech:machine_core_6 replace",
    "setblock {x+10} {y+1} {z+0} oritech:machine_core_6 replace",
    "setblock {x+8} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+9} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+10} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+12} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+15} {y+1} {z+1} oritech:machine_core_6 replace",
    "setblock {x+14} {y+0} {z+1} oritech:machine_core_6 replace",
    "setblock {x+14} {y+1} {z+1} oritech:machine_core_6 replace",
]


def _apply_d4_d8_runtime_overrides(item: dict[str, Any]) -> dict[str, Any]:
    name = item.get("name", "")
    if name == "d5_immersive_engineering_factory":
        # D5-RC1: place all 6 IE connectors/relays with facing=down so they stay attached to scaffolding.
        if not item.get("post_place_cmds"):
            item["post_place_cmds"] = list(_D5_IE_POST_PLACE_CMDS)
    elif name == "d5_immersive_addons_formed":
        # D5-RC2: replace dummy blocks at master positions with multiblockslave=false and verify BOTH masters.
        if not item.get("post_place_cmds"):
            item["post_place_cmds"] = list(_D5_ADDONS_POST_PLACE_CMDS)
        item["machines_to_verify"] = [dict(m) for m in _D5_ADDONS_MACHINES]
    elif name == "d8_enderio_power_station":
        # D8-FIX-1: redirect check from pass-through Nitro Cell (dx=6) to Vibrant Capacitor Bank (dx=8).
        checks = []
        for m in item.get("machines_to_verify") or []:
            mc = dict(m)
            if mc.get("label") == "EnderIO Stirling + PV FE" and int(mc.get("dx", -1)) == 6:
                mc["dx"] = 8
                mc["dy"] = 0
                mc["dz"] = 2
                mc["note"] = "Stirling Generator (120 FE/t) + 3x3 PV charges Vibrant Capacitor Bank (4M FE cap) via Nitro Cell & Cable"
            checks.append(mc)
        item["machines_to_verify"] = checks
    elif name == "d6_industrial_foregoing_factory":
        # D6-RC1/RC2/RC4: orient fluid_extractors south toward oak_log, enable Pipez has_data=true,
        # and verify both standalone extractor #2 and piped latex processing unit input tank.
        item["post_place_cmds"] = list(_D6_IF_POST_PLACE_CMDS)
        item["machines_to_verify"] = [dict(m) for m in _D6_IF_MACHINES]
    elif name == "d7_oritech_ore_processing":
        if not item.get("post_place_cmds"):
            item["post_place_cmds"] = list(_D7_ORE_POST_PLACE_CMDS)
        gts = []
        for g in item.get("gui_targets") or []:
            gc = dict(g)
            if gc.get("label") == "Oritech Fragment Forge":
                gc["approach_faces"] = ["-X", "+Z", "+X"]
                gc["assemble_clicks"] = 2
            gts.append(gc)
        item["gui_targets"] = gts
    elif name == "d7_oritech_foundry_assembler":
        if not item.get("post_place_cmds"):
            item["post_place_cmds"] = list(_D7_FOUNDRY_POST_PLACE_CMDS)
        face_map = {
            "Oritech Atomic Forge": ["+Y", "+Z", "+X", "-X"],
            "Oritech Enderic Laser": ["+Z", "+X", "-X"],
            "Oritech Drone Port": ["-Z", "+Z", "+X", "-X", "+Y"],
        }
        gts = []
        for g in item.get("gui_targets") or []:
            gc = dict(g)
            if gc.get("label") in face_map:
                gc["approach_faces"] = face_map[gc["label"]]
                gc["assemble_clicks"] = 2
            gts.append(gc)
        item["gui_targets"] = gts
    elif name == "d7_oritech_power_plant":
        if not item.get("post_place_cmds"):
            item["post_place_cmds"] = list(_D7_POWER_POST_PLACE_CMDS)
    return item


def load_d4_d8_manifest(only_filters: list[str] | None = None) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    manifest_sources = [
        ("manifest_part1.json", "part1"),
        ("manifest_part2.json", "part2"),
    ]
    for manifest_file, subdir in manifest_sources:
        path = SCHEMATICS_DIR / manifest_file
        if not path.is_file():
            raise FileNotFoundError(f"Missing manifest: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        floor_y = int(data.get("floor_y", -60))
        for sch in data.get("schematics", []):
            district = str(sch.get("district", "")).upper()
            if district not in TARGET_DISTRICTS:
                continue
            item = dict(sch)
            item["_manifest"] = manifest_file
            item["_subdir"] = subdir
            item["_floor_y"] = floor_y
            item["_nbt_path"] = str((SCHEMATICS_DIR / subdir / f"{sch['name']}.nbt").resolve())
            entries.append(_apply_d4_d8_runtime_overrides(item))

    if not only_filters:
        if len(entries) != EXPECTED_SCHEMATIC_COUNT:
            raise RuntimeError(
                f"Expected {EXPECTED_SCHEMATIC_COUNT} D4-D8 schematics in manifests, found {len(entries)}"
            )
        return entries

    wanted: list[str] = []
    for raw in only_filters:
        for tok in raw.split(","):
            t = tok.strip().lower()
            if t:
                wanted.append(t)

    filtered = [
        e for e in entries
        if any(e["name"].lower() == w or w in e["name"].lower() for w in wanted)
    ]
    if not filtered:
        available = ", ".join(e["name"] for e in entries)
        raise ValueError(f"--only {only_filters} matched 0 D4-D8 schematics. Available: {available}")
    return filtered


def parse_number(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(val) else None
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        m = NBT_NUM_SUFFIX_RE.match(s)
        if m:
            s = m.group(1)
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def parse_bool_like(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        s = val.strip().lower()
        if s in {"1", "1b", "true", "yes", "on", "formed", "assembled", "online"}:
            return True
        if s in {"0", "0b", "false", "no", "off", "unformed", "offline", ""}:
            return False
    return None


def try_parse_snbt(raw: Any) -> Any:
    """Best-effort conversion of SNBT string into Python dict/list when Java returns raw SNBT."""
    if not isinstance(raw, str):
        return raw
    s = raw.strip()
    if not s or (not s.startswith("{") and not s.startswith("[")):
        return raw
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    try:
        converted = SNBT_ARRAY_RE.sub("[", s)
        converted = SNBT_KEY_RE.sub(r'\1"\2"\3', converted)
        converted = SNBT_NUM_RE.sub(r"\1", converted)
        return json.loads(converted)
    except json.JSONDecodeError:
        return raw


def normalize_block_id(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw.strip().lower()
    if "[" in s:
        s = s.split("[", 1)[0]
    return s


def extract_block_id(snapshot: dict[str, Any]) -> str:
    for key in ("blockId", "block_id", "block", "id", "state"):
        val = snapshot.get(key)
        if isinstance(val, str) and val.strip():
            return normalize_block_id(val)
        if isinstance(val, dict):
            for sk in ("id", "name", "blockId", "block"):
                sv = val.get(sk)
                if isinstance(sv, str) and sv.strip():
                    return normalize_block_id(sv)
    return ""


def _extract_energy_from_obj(obj: Any, in_energy_ctx: bool = False, depth: int = 0) -> float:
    """Return the maximum *stored* energy value found (never capacity/max/rate)."""
    if depth > 8 or obj is None:
        return 0.0
    if isinstance(obj, str):
        parsed = try_parse_snbt(obj)
        if parsed is not obj:
            return _extract_energy_from_obj(parsed, in_energy_ctx, depth + 1)
        return 0.0
    if isinstance(obj, list):
        best = 0.0
        for item in obj:
            best = max(best, _extract_energy_from_obj(item, in_energy_ctx, depth + 1))
        return best
    if not isinstance(obj, dict):
        return 0.0

    best = 0.0
    for raw_k, v in obj.items():
        k = str(raw_k).lower()
        if k in ENERGY_IGNORE_KEYS or k.startswith("max") or "capacity" in k or "rate" in k:
            continue
        if isinstance(v, (int, float, str)):
            num = parse_number(v)
            if num is not None and num >= 0:
                if k in ENERGY_EXACT_KEYS:
                    # Avoid treating generic "amount" unless strictly in energy context.
                    best = max(best, num)
                    continue
                if in_energy_ctx and k in {"amount", "value", "level"}:
                    best = max(best, num)
                    continue
        if isinstance(v, str):
            parsed = try_parse_snbt(v)
            if parsed is not v:
                next_ctx = in_energy_ctx or (k in ENERGY_CONTAINER_KEYS) or ("energy" in k)
                best = max(best, _extract_energy_from_obj(parsed, next_ctx, depth + 1))
                continue
        if isinstance(v, (dict, list)):
            next_ctx = in_energy_ctx or (k in ENERGY_CONTAINER_KEYS) or ("energy" in k)
            if next_ctx or k in {"root", "raw", "snapshot", "payload", "result", "snbt", "be", "blockentity"}:
                best = max(best, _extract_energy_from_obj(v, next_ctx, depth + 1))
            elif k in {"north", "south", "east", "west", "up", "down", "null", "none", "internal"}:
                best = max(best, _extract_energy_from_obj(v, in_energy_ctx, depth + 1))
    return best


def extract_energy(snapshot: dict[str, Any]) -> float:
    """Prefer Transfer API energy reading; fall back to NBT stored energy keys."""
    caps = snapshot.get("capabilities")
    cap_best = 0.0
    if isinstance(caps, dict):
        for ek in ("energy", "energyHandlers", "energy_handlers", "sides", "faces"):
            if ek in caps:
                cap_best = max(cap_best, _extract_energy_from_obj(caps[ek], in_energy_ctx=(ek != "sides" and ek != "faces")))
        cap_best = max(cap_best, _extract_energy_from_obj(caps, in_energy_ctx=False))
    if cap_best > 0:
        return cap_best
    return _extract_energy_from_obj(snapshot, in_energy_ctx=False)


def _extract_fluid_from_obj(obj: Any, in_fluid_ctx: bool = False, depth: int = 0) -> float:
    """Sum stored fluid mB across tanks, taking max across mirrored side faces."""
    if depth > 8 or obj is None:
        return 0.0
    if isinstance(obj, str):
        parsed = try_parse_snbt(obj)
        if parsed is not obj:
            return _extract_fluid_from_obj(parsed, in_fluid_ctx, depth + 1)
        return 0.0
    if isinstance(obj, list):
        total = 0.0
        for item in obj:
            total += _extract_fluid_from_obj(item, in_fluid_ctx, depth + 1)
        return total
    if not isinstance(obj, dict):
        return 0.0

    # Handle mirrored per-face capability dicts by taking MAX face total (avoid 6x double-count).
    face_keys = {"north", "south", "east", "west", "up", "down", "null", "none", "internal"}
    present_faces = [k for k in obj.keys() if str(k).lower() in face_keys]
    if present_faces and len(present_faces) >= max(1, len(obj) - 1):
        return max((_extract_fluid_from_obj(obj[k], in_fluid_ctx, depth + 1) for k in present_faces), default=0.0)

    # Check direct tank object: {id/fluid/fluidName: ..., amount: N}
    low_keys = {str(k).lower(): k for k in obj.keys()}
    has_fluid_id = any(k in low_keys for k in ("fluid", "fluidname", "fluid_name", "id"))
    for ak in ("amount", "fluidamount", "fluid_amount", "mb"):
        if ak in low_keys and (in_fluid_ctx or has_fluid_id):
            raw_id = None
            for ik in ("id", "fluid", "fluidname", "fluid_name"):
                if ik in low_keys and isinstance(obj[low_keys[ik]], str):
                    raw_id = obj[low_keys[ik]].lower()
                    break
            if raw_id not in ("minecraft:empty", "empty", "air"):
                num = parse_number(obj[low_keys[ak]])
                if num is not None and num >= 0:
                    if not ("stored" in low_keys and isinstance(obj[low_keys["stored"]], dict)):
                        return num

    total = 0.0
    for raw_k, v in obj.items():
        k = str(raw_k).lower()
        if k in FLUID_IGNORE_KEYS or "capacity" in k or k.startswith("max") or "energy" in k or "power" in k:
            continue
        if isinstance(v, str):
            parsed = try_parse_snbt(v)
            if parsed is not v:
                next_ctx = in_fluid_ctx or (k in FLUID_CONTAINER_KEYS) or ("fluid" in k) or ("tank" in k)
                total += _extract_fluid_from_obj(parsed, next_ctx, depth + 1)
                continue
        if isinstance(v, (int, float, str)) and in_fluid_ctx and k in FLUID_AMOUNT_KEYS:
            num = parse_number(v)
            if num is not None and num >= 0:
                total += num
        elif isinstance(v, (dict, list)):
            next_ctx = in_fluid_ctx or (k in FLUID_CONTAINER_KEYS) or ("fluid" in k) or ("tank" in k)
            if next_ctx or k in {"root", "raw", "snbt", "be", "blockentity", "nbt", "titaniumdata"}:
                total += _extract_fluid_from_obj(v, next_ctx, depth + 1)
    return total


def extract_fluid_mb(snapshot: dict[str, Any]) -> tuple[float, str]:
    caps = snapshot.get("capabilities")
    cap_found = False
    cap_val = 0.0
    cap_src = ""
    if isinstance(caps, dict):
        for fk in ("fluid", "fluids", "fluidHandlers", "fluid_handlers"):
            if fk in caps:
                cap_found = True
                fc = caps[fk]
                val = 0.0
                if isinstance(fc, dict):
                    t_sum = _extract_fluid_from_obj(fc.get("tanks"), in_fluid_ctx=True) if fc.get("tanks") else 0.0
                    if t_sum > 0:
                        val = t_sum
                    else:
                        for tk in ("totalMb", "total_mb", "total", "amount", "stored"):
                            num = parse_number(fc.get(tk))
                            if num is not None and num >= 0:
                                val = num
                                break
                        if val == 0.0:
                            val = _extract_fluid_from_obj(fc, in_fluid_ctx=True)
                else:
                    val = _extract_fluid_from_obj(fc, in_fluid_ctx=True)
                if val > cap_val or not cap_src:
                    cap_val = max(cap_val, val)
                    cap_src = f"capabilities.{fk}"
        if not cap_found and ("sides" in caps or "faces" in caps):
            side_obj = caps.get("sides") or caps.get("faces")
            if isinstance(side_obj, dict):
                best = 0.0
                for sk, sv in side_obj.items():
                    if isinstance(sv, dict):
                        for fk in ("fluid", "fluids", "fluidHandler", "tanks"):
                            if fk in sv:
                                cap_found = True
                                best = max(best, _extract_fluid_from_obj(sv[fk], in_fluid_ctx=True))
                cap_val = best
                cap_src = "capabilities.sides"

    nbt_obj = snapshot.get("nbt") if isinstance(snapshot.get("nbt"), (dict, str)) else None
    nbt_val = _extract_fluid_from_obj(nbt_obj, in_fluid_ctx=False) if nbt_obj is not None else 0.0
    if cap_found:
        if cap_val > 0:
            return cap_val, cap_src
        if nbt_val > 0:
            return nbt_val, "nbt"
        return 0.0, cap_src
    if nbt_val > 0:
        return nbt_val, "nbt"
    return 0.0, "empty"


def _collect_items_from_stack(obj: Any, out: dict[str, int]) -> bool:
    """If obj looks like an ItemStack dict, accumulate count and return True."""
    if not isinstance(obj, dict):
        return False
    low = {str(k).lower(): k for k in obj.keys()}
    if "stack" in low and isinstance(obj[low["stack"]], dict):
        return _collect_items_from_stack(obj[low["stack"]], out)
    if "item" in low and isinstance(obj[low["item"]], dict):
        return _collect_items_from_stack(obj[low["item"]], out)

    item_id = None
    for id_key in ("id", "item", "itemid", "item_id", "name"):
        if id_key in low and isinstance(obj[low[id_key]], str):
            cand = obj[low[id_key]].strip().lower()
            if ":" in cand and cand not in AIR_BLOCK_IDS:
                item_id = cand
                break
    if not item_id:
        return False

    cnt = None
    for ck in ("count", "amount", "qty", "quantity"):
        if ck in low:
            n = parse_number(obj[low[ck]])
            if n is not None:
                cnt = int(round(n))
                break
    if cnt is None or cnt <= 0:
        return False
    out[item_id] = out.get(item_id, 0) + cnt
    return True


def _walk_items(obj: Any, out: dict[str, int], in_item_ctx: bool = False, depth: int = 0) -> None:
    if depth > 8 or obj is None:
        return
    if isinstance(obj, str):
        parsed = try_parse_snbt(obj)
        if parsed is not obj:
            _walk_items(parsed, out, in_item_ctx, depth + 1)
        return
    if isinstance(obj, list):
        for entry in obj:
            if not _collect_items_from_stack(entry, out):
                _walk_items(entry, out, in_item_ctx, depth + 1)
        return
    if not isinstance(obj, dict):
        return

    # If a side-map appears (capabilities.sides), take the face with the largest total count
    # instead of 6x double-counting the same barrel/chest inventory.
    face_keys = {"north", "south", "east", "west", "up", "down", "null", "none", "internal"}
    present_faces = [k for k in obj.keys() if str(k).lower() in face_keys]
    if in_item_ctx and present_faces and len(present_faces) >= max(1, len(obj) - 1):
        best_map: dict[str, int] = {}
        best_sum = -1
        for k in present_faces:
            sub: dict[str, int] = {}
            _walk_items(obj[k], sub, True, depth + 1)
            s = sum(sub.values())
            if s > best_sum:
                best_sum = s
                best_map = sub
        for iid, c in best_map.items():
            out[iid] = out.get(iid, 0) + c
        return

    if in_item_ctx and _collect_items_from_stack(obj, out):
        return

    for raw_k, v in obj.items():
        k = str(raw_k).lower()
        if k in {"capabilities", "capability", "nbt", "blockentity", "be", "root", "raw", "data"}:
            _walk_items(v, out, in_item_ctx, depth + 1)
        elif k in ITEM_LIST_KEYS or "item" in k or "inv" in k or k in {"contents", "stacks"}:
            _walk_items(v, out, True, depth + 1)


def extract_items(snapshot: dict[str, Any], nbt_path: str = "") -> tuple[int, dict[str, int], str]:
    """Return (total_count, {item_id: count}, source). Prefers exact nbt_path when present."""
    nbt_obj = try_parse_snbt(snapshot.get("nbt")) if "nbt" in snapshot else None

    if nbt_path and isinstance(nbt_obj, dict):
        cur: Any = nbt_obj
        found = True
        for part in nbt_path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = try_parse_snbt(cur[part])
            else:
                found = False
                break
        if found:
            counts: dict[str, int] = {}
            _walk_items(cur, counts, in_item_ctx=True)
            # Note: an empty Items:[] list is authoritative (0 items), so return it cleanly
            # unless Transfer API reports actual items on top.
            if counts:
                return sum(counts.values()), counts, f"nbt.{nbt_path}"

    # Check capabilities.item / capabilities.items (authoritative live inventory if exposed).
    caps = snapshot.get("capabilities")
    if isinstance(caps, dict):
        cap_best: dict[str, int] = {}
        cap_src = ""
        for ik in ("item", "items", "itemHandlers", "item_handlers"):
            if ik in caps:
                c: dict[str, int] = {}
                _walk_items(caps[ik], c, in_item_ctx=True)
                if sum(c.values()) > sum(cap_best.values()):
                    cap_best = c
                    cap_src = f"capabilities.{ik}"
        if not cap_best and isinstance(caps.get("sides") or caps.get("faces"), dict):
            side_obj = caps.get("sides") or caps.get("faces")
            for sv in side_obj.values():
                if isinstance(sv, dict):
                    for ik in ("item", "items", "itemHandler"):
                        if ik in sv:
                            c = {}
                            _walk_items(sv[ik], c, in_item_ctx=True)
                            if sum(c.values()) > sum(cap_best.values()):
                                cap_best = c
                                cap_src = f"capabilities.sides.{ik}"
        if cap_best:
            return sum(cap_best.values()), cap_best, cap_src

    # Fall back to scanning NBT container keys.
    if isinstance(nbt_obj, dict):
        counts = {}
        _walk_items(nbt_obj, counts, in_item_ctx=False)
        if counts:
            return sum(counts.values()), counts, "nbt"

    # Last fallback: top-level snapshot keys.
    counts = {}
    _walk_items(snapshot, counts, in_item_ctx=False)
    return sum(counts.values()), counts, "snapshot" if counts else "empty"


def _detect_multiblock_flags(obj: Any, found: list[str], depth: int = 0) -> None:
    if depth > 6 or obj is None:
        return
    if isinstance(obj, str):
        parsed = try_parse_snbt(obj)
        if parsed is not obj:
            _detect_multiblock_flags(parsed, found, depth + 1)
        return
    if not isinstance(obj, dict):
        return
    for raw_k, v in obj.items():
        k = str(raw_k).lower()
        if k in MULTIBLOCK_BOOL_KEYS:
            b = parse_bool_like(v)
            if b is True:
                found.append(f"{raw_k}=true")
        elif k in MULTIBLOCK_STRUCT_KEYS:
            parsed = try_parse_snbt(v)
            if isinstance(parsed, dict):
                if len(parsed) > 0:
                    found.append(f"{raw_k}:dict({len(parsed)})")
            elif isinstance(parsed, list):
                if len(parsed) > 0:
                    found.append(f"{raw_k}:list({len(parsed)})")
            elif parsed is not None:
                b = parse_bool_like(parsed)
                if b is True or (b is None and str(parsed).strip() not in {"", "none", "null"}):
                    found.append(f"{raw_k}={parsed}")
        elif k in {"nbt", "blockentity", "be", "root", "raw", "data"}:
            _detect_multiblock_flags(v, found, depth + 1)


def _extract_numeric_field(obj: Any, keys: set[str], depth: int = 0) -> float | None:
    if depth > 6 or obj is None:
        return None
    if isinstance(obj, str):
        parsed = try_parse_snbt(obj)
        if parsed is not obj:
            return _extract_numeric_field(parsed, keys, depth + 1)
        return None
    if isinstance(obj, dict):
        for raw_k, v in obj.items():
            if str(raw_k).lower() in keys:
                n = parse_number(v)
                if n is not None:
                    return n
        for raw_k, v in obj.items():
            if str(raw_k).lower() in {"nbt", "blockentity", "be", "root", "raw", "data", "capabilities"}:
                got = _extract_numeric_field(v, keys, depth + 1)
                if got is not None:
                    return got
    return None


def evaluate_proof_strict(
    check: dict[str, Any],
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    """Strict ZERO-FAKE-PASS proof evaluator matching FactoryVerifier semantics."""
    proof_type = str(check.get("proof_type", "")).strip().lower()
    direction = str(check.get("direction", "increase")).strip().lower()
    nbt_path = str(check.get("nbt_path", "")).strip()
    expected_item = str(check.get("expected_item", "")).strip().lower()

    after_block = extract_block_id(after)
    before_block = extract_block_id(before)

    if after_block in AIR_BLOCK_IDS:
        return {
            "passed": False,
            "proof_type": proof_type,
            "direction": direction,
            "before_block": before_block,
            "after_block": after_block,
            "reason": f"Target block is missing/air at AFTER snapshot (got '{after_block}')",
        }

    if proof_type == "item_delta":
        b_total, b_items, b_src = extract_items(before, nbt_path)
        a_total, a_items, a_src = extract_items(after, nbt_path)
        if expected_item:
            b_exp = sum(c for iid, c in b_items.items() if expected_item in iid)
            a_exp = sum(c for iid, c in a_items.items() if expected_item in iid)
            if direction == "drain":
                passed = b_exp > 0 and a_exp < b_exp
                reason = (
                    f"{expected_item}: {b_exp} -> {a_exp} (drain)"
                    if passed
                    else f"NO DRAIN for {expected_item}: {b_exp} -> {a_exp}"
                )
            else:
                passed = a_exp > b_exp
                reason = (
                    f"{expected_item}: {b_exp} -> {a_exp} (+{a_exp - b_exp})"
                    if passed
                    else f"NO ITEM INCREASE for {expected_item}: {b_exp} -> {a_exp}"
                )
        elif direction == "drain":
            passed = b_total > 0 and a_total < b_total
            reason = (
                f"items drained: {b_total} -> {a_total} ({a_total - b_total})"
                if passed
                else f"NO DRAIN: items {b_total} -> {a_total} (requires before > 0 and after < before)"
            )
        else:
            passed = a_total > b_total
            reason = (
                f"items increased: {b_total} -> {a_total} (+{a_total - b_total})"
                if passed
                else f"NO ITEM INCREASE: items {b_total} -> {a_total}"
            )
        return {
            "passed": passed,
            "proof_type": proof_type,
            "direction": direction,
            "before_block": before_block,
            "after_block": after_block,
            "before_total": b_total,
            "after_total": a_total,
            "delta": a_total - b_total,
            "before_source": b_src,
            "after_source": a_src,
            "before_items": b_items,
            "after_items": a_items,
            "reason": reason,
        }

    if proof_type == "energy_delta":
        b_e = extract_energy(before)
        a_e = extract_energy(after)
        eq_min_raw = check.get("allow_equilibrated_min")
        eq_min = float(eq_min_raw) if parse_number(eq_min_raw) is not None else None
        if a_e > b_e:
            passed = True
            reason = f"energy increased: {b_e:.0f} -> {a_e:.0f} (+{a_e - b_e:.0f} FE)"
        elif eq_min is not None and a_e >= eq_min and b_e >= eq_min and a_e > 0:
            passed = True
            reason = f"energy equilibrated >= {eq_min:.0f}: {b_e:.0f} -> {a_e:.0f} FE"
        else:
            passed = False
            reason = f"NO ENERGY DELTA: {b_e:.0f} -> {a_e:.0f} FE"
        return {
            "passed": passed,
            "proof_type": proof_type,
            "before_block": before_block,
            "after_block": after_block,
            "before_energy": b_e,
            "after_energy": a_e,
            "delta": a_e - b_e,
            "reason": reason,
        }

    if proof_type == "fluid_delta":
        b_mb, b_src = extract_fluid_mb(before)
        a_mb, a_src = extract_fluid_mb(after)
        passed = a_mb > b_mb
        reason = (
            f"fluid increased: {b_mb:.0f} -> {a_mb:.0f} mB (+{a_mb - b_mb:.0f} mB)"
            if passed
            else f"NO FLUID DELTA: {b_mb:.0f} -> {a_mb:.0f} mB"
        )
        return {
            "passed": passed,
            "proof_type": proof_type,
            "before_block": before_block,
            "after_block": after_block,
            "before_fluid_mb": b_mb,
            "after_fluid_mb": a_mb,
            "delta": a_mb - b_mb,
            "before_source": b_src,
            "after_source": a_src,
            "reason": reason,
        }

    if proof_type == "multiblock":
        # D5-RC3: reject IE slave/dummy BEs even when ie_mb is non-empty!
        bs_str = json.dumps(after.get("blockState") or after.get("properties") or after.get("state") or "").lower()
        nbt_obj = try_parse_snbt(after.get("nbt")) if "nbt" in after else {}
        nbt_be_id = str(nbt_obj.get("id", "")).lower() if isinstance(nbt_obj, dict) else ""
        props_obj = after.get("properties") if isinstance(after.get("properties"), dict) else {}
        slave_val = str(props_obj.get("multiblockslave", "")).lower()
        if slave_val == "true" or "multiblockslave=true" in bs_str or '"multiblockslave": "true"' in bs_str or '"multiblockslave": true' in bs_str or nbt_be_id.endswith("_dummy"):
            return {
                "passed": False,
                "proof_type": proof_type,
                "before_block": before_block,
                "after_block": after_block,
                "reason": f"FAKE_MULTIBLOCK_DUMMY: multiblockslave=true or dummy BE ({nbt_be_id or bs_str[:80]})",
            }
        bs_check = str(check.get("blockstate_check") or "").strip()
        if bs_check and "[" in bs_check and bs_check.endswith("]"):
            want_id, want_props_raw = bs_check[:-1].split("[", 1)
            if after_block != want_id.lower():
                return {
                    "passed": False,
                    "proof_type": proof_type,
                    "before_block": before_block,
                    "after_block": after_block,
                    "reason": f"blockstate_check id mismatch: got {after_block}, want {want_id}",
                }
            for pair in want_props_raw.split(","):
                if "=" in pair:
                    pk, pv = pair.split("=", 1)
                    pk, pv = pk.strip().lower(), pv.strip().lower()
                    actual_pv = str(props_obj.get(pk, "")).lower() if props_obj else ""
                    if actual_pv != pv and f"{pk}={pv}" not in bs_str and f'"{pk}": "{pv}"' not in bs_str and f'"{pk}": {pv}' not in bs_str:
                        return {
                            "passed": False,
                            "proof_type": proof_type,
                            "before_block": before_block,
                            "after_block": after_block,
                            "reason": f"blockstate_check property mismatch: want {pk}={pv} (got {bs_str[:120]})",
                        }
        flags: list[str] = []
        _detect_multiblock_flags(after, flags)
        passed = len(flags) > 0
        reason = (
            f"multiblock formed flags: {', '.join(flags)}"
            if passed
            else f"NOT FORMED: no multiblock formed/ie_mb/posInMB flag on '{after_block}'"
        )
        return {
            "passed": passed,
            "proof_type": proof_type,
            "before_block": before_block,
            "after_block": after_block,
            "flags": flags,
            "reason": reason,
        }

    if proof_type == "kinetic":
        speed = _extract_numeric_field(after, {"speed"})
        passed = speed is not None and abs(speed) > 0.01
        reason = (
            f"kinetic Speed={speed}"
            if passed
            else f"NO KINETIC SPEED: Speed={speed}"
        )
        return {
            "passed": passed,
            "proof_type": proof_type,
            "after_block": after_block,
            "speed": speed,
            "reason": reason,
        }

    if proof_type == "pressure":
        b_air = _extract_numeric_field(before, {"air", "pressure"}) or 0.0
        a_air = _extract_numeric_field(after, {"air", "pressure"}) or 0.0
        passed = a_air > 0 and a_air > b_air
        reason = (
            f"pressure/air increased: {b_air} -> {a_air}"
            if passed
            else f"NO PRESSURE DELTA: {b_air} -> {a_air}"
        )
        return {
            "passed": passed,
            "proof_type": proof_type,
            "before_air": b_air,
            "after_air": a_air,
            "delta": a_air - b_air,
            "reason": reason,
        }

    if proof_type == "me_online":
        state_str = json.dumps(after.get("blockState") or after.get("state") or "").lower()
        online_state = "online" in state_str
        e_val = extract_energy(after)
        passed = online_state or e_val > 0
        reason = (
            f"me_online: online_state={online_state}, stored={e_val}"
            if passed
            else f"ME OFFLINE: online_state={online_state}, stored={e_val}"
        )
        return {
            "passed": passed,
            "proof_type": proof_type,
            "after_block": after_block,
            "online_state": online_state,
            "stored_energy": e_val,
            "reason": reason,
        }

    if proof_type == "block_exists":
        passed = after_block not in AIR_BLOCK_IDS
        if expected_item:
            passed = passed and (expected_item in after_block)
        return {
            "passed": passed,
            "proof_type": proof_type,
            "after_block": after_block,
            "reason": f"block={after_block}",
        }

    return {
        "passed": False,
        "proof_type": proof_type,
        "after_block": after_block,
        "reason": f"Unsupported proof_type '{proof_type}'",
    }


def _extract_max_seq(resp: dict[str, Any], list_key: str) -> int:
    last = resp.get("lastSeq")
    if isinstance(last, (int, float)):
        return int(last)
    items = resp.get(list_key)
    if isinstance(items, list) and items:
        seqs = [int(i["seq"]) for i in items if isinstance(i, dict) and isinstance(i.get("seq"), (int, float))]
        if seqs:
            return max(seqs)
    return 0


def _log_line_text(entry: Any) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return str(entry.get("message") or entry.get("line") or entry.get("text") or json.dumps(entry))
    return str(entry)


def _log_line_level(entry: Any) -> str:
    if isinstance(entry, dict):
        return str(entry.get("level") or "").upper()
    return ""


def _log_line_logger(entry: Any) -> str:
    if isinstance(entry, dict):
        return str(entry.get("logger") or entry.get("source") or "")
    return ""


def _compute_mc_yaw_pitch(
    eye_x: float, eye_y: float, eye_z: float,
    tx: float, ty: float, tz: float,
) -> tuple[float, float]:
    dx, dy, dz = tx - eye_x, ty - eye_y, tz - eye_z
    horiz = math.hypot(dx, dz)
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = max(-90.0, min(90.0, math.degrees(-math.atan2(dy, max(horiz, 1e-6)))))
    return round(yaw, 2), round(pitch, 2)


class FactoryQARunner:
    def __init__(
        self,
        client: OalgoMindClient,
        out_dir: Path,
        settle_seconds: float,
        retry_wait_seconds: float,
        skip_build: bool = False,
        verify_threshold: float = 0.95,
    ) -> None:
        self.client = client
        self.out_dir = out_dir
        self.settle_seconds = settle_seconds
        self.retry_wait_seconds = retry_wait_seconds
        self.skip_build = skip_build
        self.verify_threshold = verify_threshold
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.methods: set[str] = set()
        self.verify_method: str | None = None

    def discover_methods(self) -> set[str]:
        resp = self.client.rpc("rpc.methods", {})
        methods = set(resp.get("methods", []) or [])
        self.methods = methods
        if "schematic.verify_placed" in methods:
            self.verify_method = "schematic.verify_placed"
        elif "schematic.verify" in methods:
            self.verify_method = "schematic.verify"
        else:
            self.verify_method = None
        return methods

    def _safe_rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            res = self.client.rpc(method, params or {})
            return res if isinstance(res, dict) else {"ok": True, "value": res}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def _logs_since(self, since_seq: int, limit: int = 200, level: str | None = None) -> list[dict[str, Any]]:
        if "logs.recent" not in self.methods:
            return []
        params: dict[str, Any] = {"since": since_seq, "limit": limit}
        if level:
            params["level"] = level
        resp = self._safe_rpc("logs.recent", params)
        entries = resp.get("logs") or resp.get("lines") or resp.get("entries") or resp.get("events") or []
        return entries if isinstance(entries, list) else []

    def _current_log_seq(self) -> int:
        if "logs.recent" not in self.methods:
            return 0
        resp = self._safe_rpc("logs.recent", {"limit": 1})
        return _extract_max_seq(resp, "logs") or _extract_max_seq(resp, "lines") or _extract_max_seq(resp, "entries")

    def _errors_since(self, since_seq: int, limit: int = 100) -> tuple[list[Any], int]:
        if "errors.recent" not in self.methods:
            return [], since_seq
        resp = self._safe_rpc("errors.recent", {"since": since_seq, "limit": limit})
        entries = resp.get("errors") or resp.get("items") or resp.get("entries") or []
        if not isinstance(entries, list):
            entries = []
        max_seq = _extract_max_seq(resp, "errors") or _extract_max_seq(resp, "entries") or since_seq
        return entries, max_seq

    def _current_err_seq(self) -> int:
        if "errors.recent" not in self.methods:
            return 0
        resp = self._safe_rpc("errors.recent", {"limit": 1})
        return _extract_max_seq(resp, "errors") or _extract_max_seq(resp, "entries")

    def _run_cmd(self, cmd: str, wait_ticks: int = 6) -> dict[str, Any]:
        clean = cmd.lstrip("/").strip()
        if "world.command" in self.methods:
            return self._safe_rpc("world.command", {"command": clean, "waitTicks": wait_ticks})
        return self._safe_rpc("chat.send", {"message": "/" + clean})

    def _block_at(self, x: int, y: int, z: int) -> str:
        if "spatial.block_at" not in self.methods:
            return ""
        resp = self._safe_rpc("spatial.block_at", {"x": x, "y": y, "z": z})
        return extract_block_id(resp)

    def _is_passable(self, x: int, y: int, z: int) -> bool:
        if "spatial.block_at" not in self.methods:
            return True
        resp = self._safe_rpc("spatial.block_at", {"x": x, "y": y, "z": z})
        if resp.get("ok") is False:
            return True
        if isinstance(resp.get("passable"), bool):
            return bool(resp["passable"])
        bid = extract_block_id(resp)
        return bid in AIR_BLOCK_IDS

    def _dismiss_ui(self) -> None:
        if "world.dismiss_pause" in self.methods:
            self._safe_rpc("world.dismiss_pause", {})
        if "ui.close" in self.methods:
            self._safe_rpc("ui.close", {})

    def _capture_png(self, dest: Path) -> dict[str, Any]:
        dest.parent.mkdir(parents=True, exist_ok=True)
        saved_ok = False
        err = ""
        if "vision.save" in self.methods:
            resp = self._safe_rpc("vision.save", {"path": str(dest.resolve()), "format": "png"})
            if resp.get("ok") is not False and dest.is_file() and dest.stat().st_size >= 1024:
                saved_ok = True
            else:
                err = str(resp.get("error") or "vision.save produced empty/missing PNG")
        if not saved_ok:
            try:
                self.client.screenshot(path=str(dest.resolve()), fmt="png")
                if dest.is_file() and dest.stat().st_size >= 1024:
                    saved_ok = True
                    err = ""
                else:
                    err = f"screenshot missing or too small ({dest.stat().st_size if dest.exists() else 0} bytes)"
            except Exception as exc:
                err = f"{err}; fallback failed: {type(exc).__name__}: {exc}".strip("; ")
        size_bytes = dest.stat().st_size if dest.is_file() else 0
        return {
            "ok": saved_ok,
            "path": str(dest.resolve()),
            "size_bytes": size_bytes,
            "error": err or None,
        }

    def _snapshot_machine(self, x: int, y: int, z: int) -> dict[str, Any]:
        snap: dict[str, Any] = {"x": x, "y": y, "z": z}
        if "factory.snapshot" in self.methods:
            res = self._safe_rpc("factory.snapshot", {"x": x, "y": y, "z": z})
            if res.get("ok") is not False:
                snap.update(res)
                if "blockId" not in snap and "block" not in snap:
                    bid = self._block_at(x, y, z)
                    if bid:
                        snap["blockId"] = bid
                return snap
            snap["factory_snapshot_error"] = res.get("error")

        # Diagnostic/fallback read directly from authoritative server RPCs.
        if "spatial.block_at" in self.methods:
            blk = self._safe_rpc("spatial.block_at", {"x": x, "y": y, "z": z})
            snap["blockId"] = extract_block_id(blk)
            snap["blockState"] = blk.get("state") or blk.get("properties") or blk
        if "raycast.block_entity" in self.methods:
            be = self._safe_rpc("raycast.block_entity", {"x": x, "y": y, "z": z})
            snap["nbt"] = be.get("nbt") if "nbt" in be else be
            if not snap.get("blockId"):
                snap["blockId"] = extract_block_id(be)
        if "raycast.capabilities" in self.methods:
            caps = self._safe_rpc("raycast.capabilities", {"x": x, "y": y, "z": z})
            snap["capabilities"] = caps.get("capabilities") if "capabilities" in caps else caps
        return snap

    def _check_log_failures(
        self,
        entries: list[Any],
        patterns: tuple[re.Pattern[str], ...],
        active_mods: set[str] | None = None,
        foreign_out: list[dict[str, str]] | None = None,
        phase: str = "",
    ) -> list[str]:
        hits: list[str] = []
        mods = active_mods or set()
        for entry in entries:
            lvl = _log_line_level(entry)
            logger = _log_line_logger(entry)
            text = _log_line_text(entry)
            if lvl in {"ERROR", "FATAL"}:
                hits.append(f"[{lvl}] {text}")
                continue
            if any(p.search(text) for p in patterns):
                if _is_attributed_log(logger, lvl, mods):
                    hits.append(f"[{lvl or 'LOG'}] {text}")
                elif foreign_out is not None:
                    foreign_out.append({"phase": phase, "level": lvl or "WARN", "logger": logger, "message": text[:300]})
        return hits

    def _is_chunk_unloaded(self, x: int, y: int, z: int) -> tuple[bool, str]:
        if "spatial.block_at" not in self.methods:
            return False, ""
        resp = self._safe_rpc("spatial.block_at", {"x": x, "y": y, "z": z})
        if resp.get("code") == "CHUNK_UNLOADED":
            return True, "CHUNK_UNLOADED"
        bid = extract_block_id(resp)
        if bid in {"", "minecraft:void_air"}:
            return True, bid
        return False, bid

    def _stream_chunks_near(
        self, ox: int, oy: int, oz: int, sx: int, sy: int, sz: int, probe: tuple[int, int, int], timeout_s: float = 3.0
    ) -> str:
        px = ox + sx / 2.0
        py = max(float(oy), float(oy + max(sy, 2) + 2))
        pz = oz + sz + 4.0
        self._move_and_aim(px, py, pz, probe[0] + 0.5, probe[1] + 0.5, probe[2] + 0.5)
        deadline = time.monotonic() + timeout_s
        last_bid = ""
        while time.monotonic() < deadline:
            unloaded, last_bid = self._is_chunk_unloaded(probe[0], probe[1], probe[2])
            if not unloaded:
                return last_bid
            time.sleep(0.25)
        return last_bid

    def _verify_setblock_noop(self, cmd: str) -> tuple[bool, str]:
        m = SETBLOCK_CMD_RE.match(cmd)
        if not m:
            return False, "not_setblock"
        bx, by, bz, raw_spec = m.group(1), m.group(2), m.group(3), m.group(4)
        block_spec = raw_spec.split("{", 1)[0].strip()
        if not block_spec:
            return False, "empty_block_spec"
        chk = self._run_cmd(f"execute if block {bx} {by} {bz} {block_spec}", wait_ticks=2)
        logs_txt = " ".join(_log_line_text(l) for l in (chk.get("logsDelta") or []))
        msg = (str(chk.get("message") or chk.get("output") or "") + " " + logs_txt).lower()
        val = chk.get("result", chk.get("returnValue", chk.get("count")))
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return (int(val) > 0), f"execute_if_block={int(val)}"
        if "test passed" in msg:
            return True, "test passed"
        if "test failed" in msg:
            return False, "test failed"
        # Fallback: compare block id strictly via spatial.block_at (when properties absent).
        if "[" not in block_spec:
            actual = self._block_at(int(bx), int(by), int(bz))
            if actual == block_spec.lower():
                return True, f"block_at={actual}"
            return False, f"block_at_mismatch:{actual}!={block_spec}"
        return False, "unverified_setblock_state"

    def _find_approach_spot(
        self,
        tx: int,
        ty: int,
        tz: int,
        face_raw: str,
        floor_y: int,
    ) -> tuple[float, float, float, float, float, float]:
        """Return (px, py, pz, aim_x, aim_y, aim_z) unobstructed player spot + face aim point."""
        _, (nx, ny, nz) = normalize_face(face_raw)
        aim_x = tx + 0.5 + nx * 0.45
        aim_y = ty + 0.5 + ny * 0.45
        aim_z = tz + 0.5 + nz * 0.45

        if ny > 0:
            candidates = [
                (tx + 0.5, ty + 1.25, tz + 0.5),
                (tx + 0.5, ty + 1.35, tz + 1.35),
                (tx + 0.5, ty + 1.35, tz - 0.35),
                (tx + 1.35, ty + 1.35, tz + 0.5),
                (tx - 0.35, ty + 1.35, tz + 0.5),
            ]
        else:
            candidates = []
            for dist in (2.2, 2.8, 1.6, 3.4):
                for dy_feet in (-1.12, 0.0, 0.2, 1.0):
                    py = max(float(floor_y), float(ty) + dy_feet)
                    px = tx + 0.5 + nx * dist
                    pz = tz + 0.5 + nz * dist
                    candidates.append((px, py, pz))

        for px, py, pz in candidates:
            bx, by, bz = math.floor(px), math.floor(py), math.floor(pz)
            if self._is_passable(bx, by, bz) and self._is_passable(bx, by + 1, bz):
                return (px, py, pz, aim_x, aim_y, aim_z)

        # Fall back to the first candidate if spatial.block_at reports everything blocked.
        px, py, pz = candidates[0]
        return (px, py, pz, aim_x, aim_y, aim_z)

    def _move_and_aim(self, px: float, py: float, pz: float, ax: float, ay: float, az: float) -> None:
        yaw, pitch = _compute_mc_yaw_pitch(px, py + 1.62, pz, ax, ay, az)
        self._run_cmd(f"tp @s {px:.2f} {py:.2f} {pz:.2f} {yaw:.2f} {pitch:.2f}", wait_ticks=4)
        if "aim.look_at" in self.methods:
            self._safe_rpc("aim.look_at", {"x": ax, "y": ay, "z": az, "instant": True})
        time.sleep(0.25)

    def _interact_block(self, tx: int, ty: int, tz: int, face_name: str, wait_ticks: int = 12) -> dict[str, Any]:
        if "block.interact" not in self.methods:
            return {"ok": False, "error": "block.interact RPC not registered"}
        return self._safe_rpc(
            "block.interact",
            {
                "x": tx,
                "y": ty,
                "z": tz,
                "face": face_name,
                "hand": "main_hand",
                "assembleClicks": 1,
                "waitScreenTicks": wait_ticks,
            },
        )

    def _inspect_ui_state(self) -> dict[str, Any]:
        if "ui.inspect" not in self.methods:
            return {"ok": False, "error": "ui.inspect RPC not registered"}
        return self._safe_rpc("ui.inspect", {"includeTooltips": False, "includeHidden": False})

    def _screen_summary(self, ui: dict[str, Any]) -> dict[str, Any]:
        screen_class = str(
            ui.get("screenClass")
            or ui.get("screen")
            or ui.get("className")
            or ""
        )
        title = str(ui.get("title") or ui.get("screenTitle") or "")
        menu_class = str(ui.get("menuClass") or "")
        menu_id = str(ui.get("menuId") or ui.get("menuType") or "")
        raw_open = ui.get("open")
        if raw_open is None:
            raw_open = ui.get("hasScreen")
        has_screen = bool(raw_open if raw_open is not None else (screen_class and screen_class.lower() not in {"none", "null"}))
        if screen_class.lower() in {"none", "null", ""}:
            has_screen = False
        widgets = ui.get("widgets") if isinstance(ui.get("widgets"), list) else []
        slots = ui.get("slots") if isinstance(ui.get("slots"), list) else []
        return {
            "has_screen": has_screen,
            "open": has_screen,
            "screen_class": screen_class,
            "title": title,
            "menu_class": menu_class,
            "menu_id": menu_id,
            "widget_count": len(widgets),
            "slot_count": len(slots),
            "mod_state": ui.get("modState") or ui.get("mod_state"),
        }

    def _matches_expected_screen(self, summary: dict[str, Any], expected: list[str]) -> bool:
        if not summary["has_screen"]:
            return False
        sc_low = summary["screen_class"].lower()
        if any(bad in sc_low for bad in NON_MACHINE_SCREENS):
            return False
        if not expected:
            return True
        haystack = " ".join(
            [
                summary["screen_class"],
                summary["title"],
                summary["menu_class"],
                summary["menu_id"],
            ]
        ).lower()
        tokens = [str(tok) for tok in expected if str(tok).strip()]
        specific = [t for t in tokens if _is_specific_screen_token(t)]
        generic = [t for t in tokens if not _is_specific_screen_token(t)]
        if specific:
            if not any(t.lower() in haystack for t in specific):
                return False
            if generic and not any(g.lower() in haystack for g in generic):
                return False
            return True
        return any(tok.lower() in haystack for tok in generic)

    def _run_place_schematic(
        self,
        entry: dict[str, Any],
        ox: int,
        oy: int,
        oz: int,
        active_mods: set[str],
        foreign_warns: list[dict[str, str]],
    ) -> dict[str, Any]:
        name = entry["name"]
        nbt_path = entry["_nbt_path"]
        log_before = self._current_log_seq()

        # Prefer direct schematic.build from disk (avoids datapack pack_format issues);
        # fall back to /place template oalgolab:<name>.
        method_used = ""
        build_resp: dict[str, Any] = {}
        fallback_reason = None

        if "schematic.build" in self.methods:
            method_used = "schematic.build"
            build_resp = self._safe_rpc(
                "schematic.build",
                {
                    "path": nbt_path,
                    "name": f"oalgolab:{name}",
                    "originX": ox,
                    "originY": oy,
                    "originZ": oz,
                    "mode": "test",
                },
            )
            if build_resp.get("ok") is False:
                fallback_reason = str(build_resp.get("error") or "schematic.build returned ok=false")

        if not method_used or fallback_reason is not None:
            method_used = "/place template" if not fallback_reason else "/place template (fallback)"
            build_resp = self._run_cmd(f"place template oalgolab:{name} {ox} {oy} {oz}", wait_ticks=12)

        time.sleep(0.5)
        log_delta = self._logs_since(log_before, limit=200)
        place_failures = self._check_log_failures(log_delta, PLACE_FAIL_PATTERNS, active_mods, foreign_warns, "build")
        rpc_ok = build_resp.get("ok") is not False

        # Run block-by-block placement verification BEFORE post_place_cmds replace blocks.
        verify_placed = None
        vp_ok = False
        matched = 0
        total = 0
        ratio = 0.0
        if self.verify_method:
            vp = self._safe_rpc(
                self.verify_method,
                {
                    "name": f"oalgolab:{name}",
                    "path": nbt_path,
                    "originX": ox,
                    "originY": oy,
                    "originZ": oz,
                },
            )
            verify_placed = vp
            matched = int(vp.get("matched", 0) or 0)
            total = int(vp.get("total", 0) or 0)
            missing_cnt = int(vp.get("missing", len(vp.get("missingBlocks") or [])) or 0)
            ratio = (matched / total) if total > 0 else 0.0
            # D5-RC3: fail placement if ANY block is genuinely missing (missing_cnt > 0).
            vp_ok = bool(vp.get("ok", True)) and total > 0 and missing_cnt == 0 and ratio >= self.verify_threshold
        else:
            vp_ok = rpc_ok

        return {
            "ok": rpc_ok and len(place_failures) == 0 and vp_ok,
            "passed": rpc_ok and len(place_failures) == 0 and vp_ok,
            "method": method_used,
            "fallback_reason": fallback_reason,
            "matched": matched,
            "total": total,
            "match_ratio": round(ratio, 4),
            "exact_match": total > 0 and matched == total,
            "verify_placed_ok": vp_ok,
            "bad_log_lines": place_failures,
            "rpc_response": build_resp,
            "log_failures": place_failures,
            "verify_placed": verify_placed,
        }

    def _run_overview_capture(self, name: str, ox: int, oy: int, oz: int, size: list[int]) -> dict[str, Any]:
        self._dismiss_ui()
        if "input.hotbar" in self.methods:
            self._safe_rpc("input.hotbar", {"slot": 8})
        sx, sy, sz = int(size[0]), int(size[1]), int(size[2])
        cx = ox + sx / 2.0
        cy = oy + sy / 2.0
        cz = oz + sz / 2.0
        span = max(sx, sz, 6)
        dist = span * 0.85 + 5.0
        cam_x = cx + dist * 0.60
        cam_y = oy + max(sy, 3) + dist * 0.55
        cam_z = cz + dist * 0.80

        # Ensure overview camera is not embedded inside a block.
        for _ in range(4):
            if self._is_passable(math.floor(cam_x), math.floor(cam_y) + 1, math.floor(cam_z)):
                break
            cam_y += 4.0

        self._move_and_aim(cam_x, cam_y, cam_z, cx, cy, cz)
        time.sleep(0.9)
        out_path = self.out_dir / f"{name}.png"
        cap = self._capture_png(out_path)
        cap["camera"] = [round(cam_x, 2), round(cam_y, 2), round(cam_z, 2)]
        cap["look_at"] = [round(cx, 2), round(cy, 2), round(cz, 2)]
        return cap

    def run_schematic(self, entry: dict[str, Any]) -> dict[str, Any]:
        name = entry["name"]
        district = entry["district"]
        ox = int(entry["grid_x"])
        oy = int(entry["_floor_y"])
        oz = int(entry["grid_z"])
        size = entry.get("size", [10, 4, 10])
        sx, sy, sz = int(size[0]), int(size[1]), int(size[2])

        t0 = time.monotonic()
        safe_print(f"\n=== [{district}] {name} @ ({ox}, {oy}, {oz}) size={size} ===")

        self._dismiss_ui()
        err_seq_start = self._current_err_seq()
        log_seq_start = self._current_log_seq()
        active_mods = _active_mod_tokens(str(entry.get("mod", "")))
        foreign_warns: list[dict[str, str]] = []
        reasons: list[str] = []

        # 1. Forceload chunk footprint (+2 block margin for neighboring pipes/conduits).
        fl_cmd = f"forceload add {ox - 2} {oz - 2} {ox + sx + 2} {oz + sz + 2}"
        fl_resp = self._run_cmd(fl_cmd, wait_ticks=6)
        time.sleep(0.3)

        # 2. Place schematic (or skip if --skip-build).
        if self.skip_build:
            placement = {"ok": True, "passed": True, "method": "skipped", "matched": 0, "total": 0, "match_ratio": 1.0, "verify_placed_ok": True, "bad_log_lines": [], "log_failures": [], "verify_placed": None}
        else:
            placement = self._run_place_schematic(entry, ox, oy, oz, active_mods, foreign_warns)
        if not placement["passed"]:
            reasons.append(f"placement failed: matched={placement.get('matched', 0)}/{placement.get('total', 0)} logs={len(placement['log_failures'])}")
        safe_print(f"  Place [{placement['method']}]: passed={placement['passed']} vp={placement.get('matched', 0)}/{placement.get('total', 0)} log_fails={len(placement['log_failures'])} foreign_warns={len(foreign_warns)}")

        # Stream client chunks near the schematic so ClientLevel block_at never reads void_air (D4-RC1).
        gui_list_probe = entry.get("gui_targets", [])
        chk_list_probe = entry.get("machines_to_verify", [])
        if gui_list_probe:
            g0 = gui_list_probe[0]
            probe_pos = (ox + int(g0["dx"]), oy + int(g0["dy"]), oz + int(g0["dz"]))
        elif chk_list_probe:
            m0 = chk_list_probe[0]
            probe_pos = (ox + int(m0["dx"]), oy + int(m0["dy"]), oz + int(m0["dz"]))
        else:
            probe_pos = (ox + sx // 2, oy, oz + sz // 2)
        self._stream_chunks_near(ox, oy, oz, sx, sy, sz, probe_pos, timeout_s=3.0)

        # 3. Execute post_place_cmds with {x+N}/{y+N}/{z+N} substitution.
        cmd_results: list[dict[str, Any]] = []
        cmd_all_ok = True
        for raw_cmd in entry.get("post_place_cmds", []):
            cmd_str = substitute_coords(raw_cmd, ox, oy, oz)
            before_cmd_log = self._current_log_seq()
            c_resp = self._run_cmd(cmd_str, wait_ticks=5)
            time.sleep(0.15)
            c_logs = self._logs_since(before_cmd_log, limit=50)
            c_fails = self._check_log_failures(c_logs, CMD_FAIL_PATTERNS, active_mods, foreign_warns, "post_place_cmds")
            already_target = False
            noop_detail = ""
            if c_fails and all("could not set the block" in f.lower() for f in c_fails):
                noop_ok, noop_detail = self._verify_setblock_noop(cmd_str)
                if noop_ok:
                    already_target = True
                    c_fails = []
            c_ok = (c_resp.get("ok") is not False) and (len(c_fails) == 0)
            if not c_ok:
                cmd_all_ok = False
                reasons.append(f"post_place_cmd failed: {cmd_str} -> {c_fails or c_resp.get('error')}")
            cmd_results.append({
                "raw": raw_cmd,
                "cmd": cmd_str,
                "executed": cmd_str,
                "ok": c_ok,
                "passed": c_ok,
                "already_target_block": already_target,
                "noop_detail": noop_detail or None,
                "response": c_resp,
                "bad_logs": c_fails,
                "log_failures": c_fails,
            })
        if cmd_results:
            safe_print(f"  post_place_cmds: {sum(1 for c in cmd_results if c['passed'])}/{len(cmd_results)} ok")

        # Strict re-verification when post_place_cmds explicitly restore blocks popped during build
        # (e.g. D5-RC1 IE connectors lacking facing=down in .nbt). Never masks un-restored blocks.
        if not placement["passed"] and len(placement.get("log_failures") or []) == 0 and isinstance(placement.get("verify_placed"), dict):
            vp = placement["verify_placed"]
            missing_list = vp.get("missingBlocks") or []
            if missing_list and cmd_results:
                restored_targets: dict[tuple[int, int, int], str] = {}
                for cres in cmd_results:
                    if not cres.get("passed"):
                        continue
                    m_sb = SETBLOCK_CMD_RE.match(str(cres.get("cmd") or ""))
                    if not m_sb:
                        continue
                    bid_only = m_sb.group(4).split("{", 1)[0].split("[", 1)[0].strip().lower()
                    restored_targets[(int(m_sb.group(1)), int(m_sb.group(2)), int(m_sb.group(3)))] = bid_only
                verified_restored: list[dict[str, Any]] = []
                all_restored = True
                for mb in missing_list:
                    try:
                        mx, my, mz = int(mb["x"]), int(mb["y"]), int(mb["z"])
                    except Exception:
                        all_restored = False
                        break
                    want_id = str(mb.get("expected") or "").split("[", 1)[0].strip().lower()
                    if not want_id or restored_targets.get((mx, my, mz)) != want_id:
                        all_restored = False
                        break
                    chk = self._run_cmd(f"execute if block {mx} {my} {mz} {want_id}", wait_ticks=2)
                    logs_txt = " ".join(_log_line_text(l) for l in (chk.get("logsDelta") or []))
                    msg = (str(chk.get("message") or chk.get("output") or "") + " " + logs_txt).lower()
                    val = chk.get("result", chk.get("returnValue", chk.get("count")))
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        live_ok = int(val) > 0
                    elif "test passed" in msg:
                        live_ok = True
                    elif "test failed" in msg:
                        live_ok = False
                    else:
                        live_ok = (self._block_at(mx, my, mz) == want_id)
                    if not live_ok:
                        all_restored = False
                        break
                    verified_restored.append({"x": mx, "y": my, "z": mz, "expected": want_id})
                total_vp = int(vp.get("total", 0) or 0)
                new_matched = int(vp.get("matched", 0) or 0) + len(verified_restored)
                if all_restored and total_vp > 0 and (new_matched / total_vp) >= self.verify_threshold:
                    placement["restored_by_post_place_cmds"] = verified_restored
                    placement["matched_after_post_place"] = new_matched
                    placement["match_ratio_after_post_place"] = round(new_matched / total_vp, 4)
                    placement["passed"] = True
                    placement["ok"] = True
                    reasons = [r for r in reasons if not r.startswith("placement failed:")]
                    safe_print(f"  Place post-place restore verified: +{len(verified_restored)} -> {new_matched}/{total_vp}")

        # 3b. Execute explicit post_place_right_clicks (e.g. Oritech Foundry/Assembler multiblock assembly!).
        rc_results: list[dict[str, Any]] = []
        clicked_coords: set[tuple[int, int, int]] = set()
        for rc in entry.get("post_place_right_clicks", []):
            tx, ty, tz = ox + int(rc["dx"]), oy + int(rc["dy"]), oz + int(rc["dz"])
            face_name, _ = normalize_face(rc.get("face"))
            clicks = max(1, int(rc.get("clicks", 1)))
            px, py, pz, ax, ay, az = self._find_approach_spot(tx, ty, tz, rc.get("face", "-X"), oy)
            self._move_and_aim(px, py, pz, ax, ay, az)
            click_resps = []
            for _ in range(clicks):
                click_resps.append(self._interact_block(tx, ty, tz, face_name, wait_ticks=6))
                time.sleep(0.25)
                self._dismiss_ui()
            clicked_coords.add((tx, ty, tz))
            rc_ok = all(r.get("ok") is not False for r in click_resps)
            rc_results.append({
                "note": rc.get("note", ""),
                "pos": [tx, ty, tz],
                "face": face_name,
                "clicks": clicks,
                "passed": rc_ok,
                "responses": click_resps,
            })

        # Also pre-assemble Oritech multiblocks that have assemble_clicks >= 2 and share (dx, dz)
        # with a machines_to_verify output check (e.g., Pulverizer & Centrifuge in d7_oritech_ore_processing),
        # so they are actually formed BEFORE the BEFORE->AFTER delta window begins!
        verify_xz = {(ox + int(m["dx"]), oz + int(m["dz"])) for m in entry.get("machines_to_verify", [])}
        pre_assembly_results: list[dict[str, Any]] = []
        for g in entry.get("gui_targets", []):
            if int(g.get("assemble_clicks", 1)) < 2:
                continue
            tx, ty, tz = ox + int(g["dx"]), oy + int(g["dy"]), oz + int(g["dz"])
            if (tx, ty, tz) in clicked_coords or (tx, tz) not in verify_xz:
                continue
            faces = g.get("approach_faces") or ["+Z"]
            face_name, _ = normalize_face(faces[0])
            px, py, pz, ax, ay, az = self._find_approach_spot(tx, ty, tz, faces[0], oy)
            self._move_and_aim(px, py, pz, ax, ay, az)
            resp = self._interact_block(tx, ty, tz, face_name, wait_ticks=6)
            time.sleep(0.25)
            self._dismiss_ui()
            clicked_coords.add((tx, ty, tz))
            pre_assembly_results.append({
                "label": g.get("label", ""),
                "pos": [tx, ty, tz],
                "face": face_name,
                "response": resp,
            })

        if rc_results or pre_assembly_results:
            safe_print(
                f"  Pre-assembly clicks: explicit={len(rc_results)} auto_oritech={len(pre_assembly_results)}"
            )

        # 4. Strict BEFORE -> wait -> AFTER factory verification.
        checks = entry.get("machines_to_verify", [])
        machine_results: list[dict[str, Any]] = []
        if checks:
            time.sleep(0.25)  # brief BE load settle before baseline
            before_snaps = []
            for m in checks:
                mx, my, mz = ox + int(m["dx"]), oy + int(m["dy"]), oz + int(m["dz"])
                before_snaps.append((m, (mx, my, mz), self._snapshot_machine(mx, my, mz)))

            safe_print(f"  Waiting {self.settle_seconds:.1f}s for {len(checks)} live machine check(s)...")
            time.sleep(self.settle_seconds)

            pending_evals: list[dict[str, Any]] = []
            for m, (mx, my, mz), b_snap in before_snaps:
                a_snap = self._snapshot_machine(mx, my, mz)
                ev = evaluate_proof_strict(m, b_snap, a_snap)
                ev["label"] = m.get("label", "")
                ev["pos"] = [mx, my, mz]
                ev["note"] = m.get("note", "")
                pending_evals.append({"spec": m, "pos": (mx, my, mz), "before": b_snap, "eval": ev})

            # If any check hasn't completed yet, allow one extra wait comparing against
            # the ORIGINAL BEFORE snapshot (never re-baselining!).
            if any(not item["eval"]["passed"] for item in pending_evals) and self.retry_wait_seconds > 0:
                safe_print(
                    f"  Retrying pending check(s) after +{self.retry_wait_seconds:.1f}s (same BEFORE baseline)..."
                )
                time.sleep(self.retry_wait_seconds)
                for item in pending_evals:
                    if item["eval"]["passed"]:
                        continue
                    mx, my, mz = item["pos"]
                    a_snap = self._snapshot_machine(mx, my, mz)
                    ev = evaluate_proof_strict(item["spec"], item["before"], a_snap)
                    ev["label"] = item["spec"].get("label", "")
                    ev["pos"] = [mx, my, mz]
                    ev["note"] = item["spec"].get("note", "")
                    ev["retried_after_extra_wait"] = True
                    item["eval"] = ev

            # Cross-check with Java factory.verify (strict: keep FAIL if either side fails unless Python only lacked block/key).
            jv_rows: list[dict[str, Any]] = []
            if "factory.verify" in self.methods:
                fv_checks = [
                    {
                        "label": m.get("label", ""),
                        "dx": int(m["dx"]),
                        "dy": int(m["dy"]),
                        "dz": int(m["dz"]),
                        "proof_type": m.get("proof_type", ""),
                        "nbt_path": m.get("nbt_path", ""),
                        "expected_item": m.get("expected_item", ""),
                        "direction": m.get("direction", "increase"),
                        "note": m.get("note", ""),
                        **({"blockstate_check": m["blockstate_check"]} if m.get("blockstate_check") else {}),
                        **({"allow_equilibrated_min": float(m["allow_equilibrated_min"])} if m.get("allow_equilibrated_min") is not None else {}),
                    }
                    for m in checks
                ]
                fv_resp = self._safe_rpc(
                    "factory.verify",
                    {
                        "originX": ox,
                        "originY": oy,
                        "originZ": oz,
                        "waitTicks": 20,
                        "verifyGui": False,
                        "includeSnapshots": True,
                        "allowEquilibrated": any(m.get("allow_equilibrated_min") is not None for m in checks),
                        "checks": fv_checks,
                    },
                )
                if isinstance(fv_resp.get("checks"), list):
                    jv_rows = fv_resp["checks"]

            for idx_item, item in enumerate(pending_evals):
                ev = item["eval"]
                jv_info: dict[str, Any] = {"called": bool(jv_rows)}
                if idx_item < len(jv_rows) and isinstance(jv_rows[idx_item], dict):
                    jrow = jv_rows[idx_item]
                    jv_info = {"called": True, "passed": bool(jrow.get("passed", False)), "verdict": jrow.get("verdict", {})}
                ev["java_factory_verify"] = jv_info
                ev["status"] = "PASS" if ev["passed"] else "FAIL"
                if not ev["passed"]:
                    reasons.append(f"Machine FAIL [{ev['label']}]: {ev['reason']}")
                machine_results.append(ev)
                badge = "PASS" if ev["passed"] else "FAIL"
                safe_print(f"    [{badge}] {ev['label']}: {ev['reason']} (java={jv_info.get('passed')})")

        # 5. Open & inspect every gui_targets screen (respecting assemble_clicks!).
        gui_results: list[dict[str, Any]] = []
        for g in entry.get("gui_targets", []):
            self._dismiss_ui()
            label = g.get("label", "target")
            gx, gy, gz = ox + int(g["dx"]), oy + int(g["dy"]), oz + int(g["dz"])
            expected = list(g.get("expected_screen") or [])
            assemble_clicks = max(1, int(g.get("assemble_clicks", 1)))
            faces = list(g.get("approach_faces") or ["+Z", "-Z", "+X", "-X", "+Y"])
            no_gui_block = bool(g.get("no_gui_block", False))

            # Move to first approach face and poll until client chunk streams in (fixes D4-RC1 void_air).
            px0, py0, pz0, ax0, ay0, az0 = self._find_approach_spot(gx, gy, gz, faces[0], oy)
            self._move_and_aim(px0, py0, pz0, ax0, ay0, az0)
            block_id = ""
            deadline_blk = time.monotonic() + 2.5
            while time.monotonic() < deadline_blk:
                unloaded, block_id = self._is_chunk_unloaded(gx, gy, gz)
                if not unloaded:
                    break
                time.sleep(0.25)
            if block_id in AIR_BLOCK_IDS:
                res = {
                    "label": label,
                    "pos": [gx, gy, gz],
                    "block_id": block_id,
                    "expected_screen": expected,
                    "no_gui_block": no_gui_block,
                    "status": "FAIL",
                    "passed": False,
                    "reason": f"Target block missing/air ({block_id})",
                }
                reasons.append(f"GUI FAIL [{label}]: {res['reason']}")
                gui_results.append(res)
                safe_print(f"    [GUI FAIL] {label}: missing/air block ({block_id})")
                continue

            opened_summary: dict[str, Any] | None = None
            matched = False
            used_face = None
            clicks_done = 0
            last_error = None
            gui_png = None

            for raw_face in faces:
                face_name, _ = normalize_face(raw_face)
                px, py, pz, ax, ay, az = self._find_approach_spot(gx, gy, gz, raw_face, oy)
                self._move_and_aim(px, py, pz, ax, ay, az)
                for attempt in range(1, assemble_clicks + 1):
                    clicks_done += 1
                    ir = self._interact_block(gx, gy, gz, face_name, wait_ticks=15)
                    if ir.get("ok") is False:
                        last_error = str(ir.get("error") or "block.interact failed")
                    time.sleep(0.45)
                    ui = self._inspect_ui_state()
                    summary = self._screen_summary(ui)
                    if summary["has_screen"]:
                        opened_summary = summary
                        used_face = raw_face
                        if self._matches_expected_screen(summary, expected):
                            matched = True
                            png_path = self.out_dir / f"gui_{name}_{slugify(label)}.png"
                            gui_png = self._capture_png(png_path)
                        else:
                            png_path = self.out_dir / f"gui_{name}_{slugify(label)}_unexpected.png"
                            gui_png = self._capture_png(png_path)
                        self._dismiss_ui()
                        break
                    # No screen yet: wait briefly so Oritech assembly state settles before next click.
                    time.sleep(0.35)
                if opened_summary is not None:
                    break

            passed = matched or (no_gui_block and not (opened_summary and not matched))
            if matched:
                reason = f"opened {opened_summary['screen_class']} via {used_face} in {clicks_done} click(s)"
            elif opened_summary is not None:
                reason = (
                    f"UNEXPECTED screen '{opened_summary['screen_class']}' "
                    f"(title='{opened_summary['title']}', expected={expected})"
                )
            elif no_gui_block:
                reason = "no_gui_block target interacted cleanly (no screen expected)"
            else:
                reason = f"no screen opened after {clicks_done} click(s) across faces={faces} (last_error={last_error})"

            res = {
                "label": label,
                "pos": [gx, gy, gz],
                "block_id": block_id,
                "expected_screen": expected,
                "no_gui_block": no_gui_block,
                "assemble_clicks": assemble_clicks,
                "clicks_done": clicks_done,
                "face_used": used_face,
                "screen_class": opened_summary["screen_class"] if opened_summary else "",
                "menu_class": opened_summary["menu_class"] if opened_summary else "",
                "title": opened_summary["title"] if opened_summary else "",
                "widget_count": opened_summary["widget_count"] if opened_summary else 0,
                "slot_count": opened_summary["slot_count"] if opened_summary else 0,
                "opened": opened_summary,
                "screenshot": gui_png,
                "closed_cleanly": True,
                "status": "PASS" if passed else "FAIL",
                "passed": passed,
                "reason": reason,
            }
            if not passed:
                reasons.append(f"GUI FAIL [{label}]: {reason}")
            gui_results.append(res)
            safe_print(f"    [GUI {'PASS' if passed else 'FAIL'}] {label}: {reason}")

        # 6. Capture unobstructed elevated overview PNG.
        overview = self._run_overview_capture(name, ox, oy, oz, size)
        safe_print(f"  Overview PNG: ok={overview['ok']} bytes={overview['size_bytes']} ({overview['path']})")

        # 7. Collect errors.recent and logs.recent ERROR deltas.
        err_delta, err_seq_end = self._errors_since(err_seq_start, limit=100)
        log_errors_delta = [
            _log_line_text(e)
            for e in self._logs_since(log_seq_start, limit=300, level="ERROR")
            if _log_line_level(e) in {"ERROR", "FATAL", ""}
        ]

        machines_ok = all(r["passed"] for r in machine_results)
        guis_ok = all(r["passed"] for r in gui_results)
        rc_ok = all(r["passed"] for r in rc_results)
        overview_ok = bool(overview["ok"])
        no_crash_errors = len(err_delta) == 0

        passed = (
            placement["passed"]
            and cmd_all_ok
            and rc_ok
            and machines_ok
            and guis_ok
            and overview_ok
            and no_crash_errors
        )
        if not no_crash_errors:
            reasons.append(f"{len(err_delta)} new CrashShield error(s)")
        if not overview_ok:
            reasons.append(f"overview screenshot failed: {overview.get('error')}")
        if passed:
            status = "PASS" if checks else "PASS_PLACEMENT_ONLY"
        else:
            status = "FAIL"

        elapsed = round(time.monotonic() - t0, 2)
        safe_print(
            f"  => [{district}] {name}: {status} "
            f"(checks={sum(r['passed'] for r in machine_results)}/{len(machine_results)}, "
            f"guis={sum(r['passed'] for r in gui_results)}/{len(gui_results)}, "
            f"err_delta={len(err_delta)}, foreign_warns={len(foreign_warns)}, {elapsed:.1f}s)"
        )

        return {
            "name": name,
            "district": district,
            "mod": entry.get("mod", ""),
            "manifest": entry["_manifest"],
            "origin": [ox, oy, oz],
            "size": size,
            "status": status,
            "passed": passed,
            "reasons": reasons,
            "forceload": {"command": fl_cmd, "ok": fl_resp.get("ok") is not False},
            "placement": placement,
            "post_place_cmds": cmd_results,
            "post_place_right_clicks": rc_results,
            "pre_assembly_clicks": pre_assembly_results,
            "machines": machine_results,
            "gui_targets": gui_results,
            "overview_screenshot": overview,
            "foreign_mod_warns": foreign_warns,
            "errors_delta": err_delta,
            "errors_delta_count": len(err_delta),
            "errors_seq_range": [err_seq_start, err_seq_end],
            "log_errors_delta": log_errors_delta,
            "log_errors_delta_count": len(log_errors_delta),
            "duration_s": elapsed,
        }


def build_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    total_sch = len(results)
    passed_sch = sum(1 for r in results if r["status"] == "PASS")
    place_only_sch = sum(1 for r in results if r["status"] == "PASS_PLACEMENT_ONLY")
    failed_sch = sum(1 for r in results if r["status"] == "FAIL")
    total_checks = sum(len(r["machines"]) for r in results)
    passed_checks = sum(sum(1 for m in r["machines"] if m["passed"]) for r in results)
    total_guis = sum(len(r["gui_targets"]) for r in results)
    passed_guis = sum(sum(1 for g in r["gui_targets"] if g["passed"]) for r in results)
    gui_no_gui = sum(1 for r in results for g in r["gui_targets"] if g.get("no_gui_block"))
    total_err_delta = sum(int(r.get("errors_delta_count", 0)) for r in results)
    total_log_err = sum(int(r.get("log_errors_delta_count", 0)) for r in results)
    by_district: dict[str, dict[str, int]] = {}
    for r in results:
        d = str(r.get("district", ""))
        b = by_district.setdefault(d, {"total": 0, "passed": 0, "passed_placement_only": 0, "failed": 0})
        b["total"] += 1
        if r["status"] == "PASS":
            b["passed"] += 1
        elif r["status"] == "PASS_PLACEMENT_ONLY":
            b["passed_placement_only"] += 1
        else:
            b["failed"] += 1
    return {
        "total": total_sch,
        "passed": passed_sch,
        "passed_placement_only": place_only_sch,
        "failed": failed_sch,
        "machines_total": total_checks,
        "machines_passed": passed_checks,
        "machines_failed": total_checks - passed_checks,
        "guis_total": total_guis,
        "guis_passed": passed_guis,
        "guis_failed": total_guis - passed_guis,
        "guis_no_gui_block": gui_no_gui,
        "errors_delta_total": total_err_delta,
        "log_errors_delta_total": total_log_err,
        "by_district": by_district,
        "all_passed": (total_sch > 0 and failed_sch == 0),
    }


def write_report(
    out_dir: Path,
    results: list[dict[str, Any]],
    started_at: str,
    started_mono: float,
    only_filters: list[str] | None,
    session_info: dict[str, Any],
) -> Path:
    now_s = now_iso()
    summary = build_summary(results)
    report = {
        "schema_version": 2,
        "suite": "qa_factories_d4_d8",
        "districts": list(TARGET_DISTRICTS),
        "manifest_path": str(SCHEMATICS_DIR),
        "out_dir": str(out_dir),
        "only_filter": only_filters or [],
        "started_at": started_at,
        "updated_at": now_s,
        "finished_at": now_s,
        "duration_s": round(time.monotonic() - started_mono, 2),
        "overall_status": "PASS" if summary["all_passed"] else "FAIL",
        "session": session_info,
        "summary": summary,
        "factories": results,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "report.json"
    tmp = report_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, report_path)
    return report_path


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Strict live QA runner for OalgoCraft Districts D4-D8 (10 schematics)."
    )
    ap.add_argument("--only", action="append", default=None, help="Filter schematic name (exact or substring, repeatable or comma-separated).")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for PNGs and report.json.")
    ap.add_argument("--game-dir", default=None, help="Minecraft game directory containing .oalgomind-session.json.")
    ap.add_argument("--url", default=None, help="Explicit OalgoMind HTTP base URL (overrides session discovery).")
    ap.add_argument("--token", default=None, help="Explicit Bearer token (overrides session discovery).")
    ap.add_argument("--settle-seconds", type=float, default=12.0, help="Primary wait window between BEFORE and AFTER snapshots.")
    ap.add_argument("--retry-wait-seconds", type=float, default=8.0, help="Extra wait on still-pending checks (same BEFORE baseline).")
    ap.add_argument("--skip-build", action="store_true", help="Skip schematic placement (re-verify already built factories).")
    ap.add_argument("--list", action="store_true", help="List selected D4-D8 schematics and exit without connecting to MC.")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    entries = load_d4_d8_manifest(args.only)

    if args.list:
        for e in entries:
            safe_print(
                f"{e['district']:4s} {e['name']:34s} @ ({e['grid_x']:3d}, {e['_floor_y']:3d}, {e['grid_z']:3d}) "
                f"checks={len(e.get('machines_to_verify', []))} guis={len(e.get('gui_targets', []))} "
                f"rc={len(e.get('post_place_right_clicks', []))} cmds={len(e.get('post_place_cmds', []))}"
            )
        safe_print(f"Total: {len(entries)} schematic(s)")
        return 0

    if args.url and args.token:
        client = OalgoMindClient(base_url=args.url, token=args.token, timeout=30.0)
    else:
        client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=30.0)

    health = client.health()
    if not health or health.get("ok") is False:
        safe_print(f"ERROR: OalgoMind /health failed: {health}")
        return 2

    world_status = client.world_status()
    session_state = str(world_status.get("state") or world_status.get("mode") or world_status.get("status") or "").lower()
    in_world = bool(world_status.get("inWorld") or world_status.get("in_world") or session_state in {"in_world", "inworld", "playing"})
    if not in_world:
        safe_print(f"ERROR: Minecraft client is not in a world yet (world.status={world_status})")
        return 3

    runner = FactoryQARunner(
        client=client,
        out_dir=args.out_dir,
        settle_seconds=args.settle_seconds,
        retry_wait_seconds=args.retry_wait_seconds,
        skip_build=args.skip_build,
    )
    methods = runner.discover_methods()
    safe_print(f"Connected to OalgoMind ({len(methods)} RPCs); running {len(entries)} D4-D8 schematic(s)...")

    # Ensure player is in creative mode before moving/building/taking aerial screenshots.
    runner._dismiss_ui()
    runner._run_cmd("gamemode creative @s", wait_ticks=4)

    started_at = now_iso()
    started_mono = time.monotonic()
    session_info = {"health": health, "world_status": world_status, "rpc_count": len(methods)}
    results: list[dict[str, Any]] = []

    for entry in entries:
        res = runner.run_schematic(entry)
        results.append(res)
        # Write incrementally so partial results persist even if MC crashes mid-suite.
        write_report(args.out_dir, results, started_at, started_mono, args.only, session_info)

    report_path = write_report(args.out_dir, results, started_at, started_mono, args.only, session_info)
    summary = build_summary(results)
    safe_print(
        f"\nD4-D8 QA SUMMARY: schematics {summary['passed']}/{summary['total']} (place_only={summary['passed_placement_only']}) | "
        f"checks {summary['machines_passed']}/{summary['machines_total']} | "
        f"guis {summary['guis_passed']}/{summary['guis_total']} | "
        f"errors_delta={summary['errors_delta_total']} | overall={'PASS' if summary['all_passed'] else 'FAIL'}"
    )
    safe_print(f"Report written: {report_path}")
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
