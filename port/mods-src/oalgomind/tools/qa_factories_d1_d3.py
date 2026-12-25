#!/usr/bin/env python3
"""Strict ZERO-FAKE-PASS live factory QA suite for Districts D1, D1_COMM, D2, and D3.

Covers all 19 schematics from ``schematics/manifest_part1.json`` belonging to:
- D1      (3): d1_create_core_factory, d1_create_addons_energy, d1_create_addons_extra
- D1_COMM (12): all community Create factories
- D2      (2): d2_mekanism_core_factory, d2_mekanism_extras_endgame
- D3      (2): d3_ae2_core_automation, d3_ae2_addons_showcase

Uses ``oalgomind_sdk.OalgoMindClient`` inside a single zero-restart Minecraft 26.4 session.
Never launches or restarts Minecraft itself.

Contract per factory:
1. ``/forceload add`` padded chunk area around ``(grid_x, -60, grid_z)``.
2. Build via ``schematic.build`` (fallback ``/place template oalgolab:<name>`` only on -32601),
   verify ZERO Failed/Unknown placement log lines, and run ``schematic.verify_placed``
   BEFORE ``post_place_cmds`` mutate blocks.
3. Run every command in ``post_place_cmds`` substituting ``{x}``, ``{y}``, ``{z}``,
   ``{x+N}``, ``{x-N}``, ``{y+N}``, ``{y-N}``, ``{z+N}``, ``{z-N}``.
4. Take BEFORE ``factory.snapshot`` (+ blockstate) on every ``machines_to_verify`` entry,
   wait settle duration (default 10s), then take AFTER snapshot + call ``factory.verify``,
   cross-checking strictly in Python with zero fake passes.
5. For every ``gui_targets`` entry: move to an unobstructed floor-safe viewpoint
   (eye target ``ty + 0.2``, feet clamped >= ``floor_y``), right-click via ``block.interact``,
   verify ``ui.inspect`` shows ``open=True`` matching ``expected_screen``, save GUI PNG,
   and close screen via ``ui.close`` in ``finally``.
6. Capture an unobstructed elevated 3/4 overview PNG at
   ``qa_outputs/factories/d1_d3/<name>.png``.
7. Record every new ``logs.recent`` ERROR/FATAL and ``errors.recent`` CrashShield entry.

Writes incremental atomic ``qa_outputs/factories/d1_d3/report.json``.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

TARGET_DISTRICTS: tuple[str, ...] = ("D1", "D1_COMM", "D2", "D3")
EXPECTED_DEFAULT_COUNT = 19
DEFAULT_FLOOR_Y = -60
DEFAULT_MANIFEST = REPO_ROOT / "schematics" / "manifest_part1.json"
DEFAULT_SCHEMATICS_DIR = REPO_ROOT / "schematics" / "part1"
DEFAULT_OUT_DIR = REPO_ROOT / "qa_outputs" / "factories" / "d1_d3"

_COORD_PLACEHOLDER_RE = re.compile(r"\{(x|y|z)(?:\s*([+-])\s*(\d+))?\}")
_LEFTOVER_PLACEHOLDER_RE = re.compile(r"\{[xyzXYZ][^}]*\}")
_BLOCKSTATE_RE = re.compile(r"^([a-z0-9_.\-]+:[a-z0-9_./\-]+)(?:\[([^\]]*)\])?$")
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9_]+")

_PLACEMENT_BAD_RE = re.compile(
    r"(?:"
    r"failed\s+to|failed:|template\s+not\s+found|structure\s+not\s+found|"
    r"unknown\s+(?:block|item|entity|command|template|structure|function|tag)|"
    r"could\s+not\s+(?:place|load|set|find|parse)|"
    r"incorrect\s+argument|expected\s+whitespace|missing\s+palette|"
    r"serialization\s+errors|expected\s+field\b.*\bbut\s+got|failed\s+to\s+decode\s+field|"
    r"no\s+block\s+entity|invalid\s+(?:nbt|block|state|snbt)|"
    r"nullpointerexception|classcastexception|nosuchmethoderror|exception\b|"
    r"\bfailed\b|\bunknown\b"
    r")",
    re.IGNORECASE,
)
_BENIGN_BAD_RE = re.compile(
    r"\b(?:0\s+failed|failed\s*[:=]\s*0|unknown\s*[:=]\s*0|0\s+errors?)\b",
    re.IGNORECASE,
)

_CMD_BAD_RE = re.compile(
    r"(?:"
    r"unknown|incorrect\s+argument|expected\s+|invalid|failed|"
    r"serialization\s+errors|expected\s+field\b.*\bbut\s+got|failed\s+to\s+decode\s+field|"
    r"could\s+not\s+set\s+the\s+block|"
    r"no\s+block\s+entity|not\s+a\s+block\s+entity|unable\s+to|cannot\b|"
    r"not\s+found|unrecognized|error"
    r")",
    re.IGNORECASE,
)

_NON_MACHINE_SCREENS = (
    "titlescreen",
    "pausescreen",
    "chatscreen",
    "deathscreen",
    "disconnectedscreen",
    "progressscreen",
    "levelloadingscreen",
)

_SETBLOCK_CMD_RE = re.compile(
    r"^\s*setblock\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(\S+)",
    re.IGNORECASE,
)
_CORE_LOGGER_TOKENS = (
    "minecraft",
    "net.minecraft",
    "neoforge",
    "net.neoforged",
    "oalgomind",
    "com.oalgocraft",
    "command",
    "blockdataaccessor",
)

_FACE_NORMALS: dict[str, tuple[int, int, int]] = {
    "+Z": (0, 0, 1),
    "-Z": (0, 0, -1),
    "+X": (1, 0, 0),
    "-X": (-1, 0, 0),
    "+Y": (0, 1, 0),
    "-Y": (0, -1, 0),
    "SOUTH": (0, 0, 1),
    "NORTH": (0, 0, -1),
    "EAST": (1, 0, 0),
    "WEST": (-1, 0, 0),
    "UP": (0, 1, 0),
    "DOWN": (0, -1, 0),
}
_FACE_MC_NAME: dict[str, str] = {
    "+Z": "south",
    "-Z": "north",
    "+X": "east",
    "-X": "west",
    "+Y": "up",
    "-Y": "down",
    "SOUTH": "south",
    "NORTH": "north",
    "EAST": "east",
    "WEST": "west",
    "UP": "up",
    "DOWN": "down",
}

_PASSABLE_BLOCK_SUBSTRINGS = (
    "minecraft:air",
    "minecraft:cave_air",
    "minecraft:void_air",
    "minecraft:light",
    "minecraft:short_grass",
    "minecraft:tall_grass",
    "minecraft:snow",
    "minecraft:water",
)


# ---------------------------------------------------------------------------
# Pure helpers (unit-testable offline without Minecraft)
# ---------------------------------------------------------------------------

def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def slugify(text: str) -> str:
    cleaned = _SAFE_SLUG_RE.sub("_", (text or "target").lower()).strip("_")
    return cleaned[:48] or "target"


def substitute_coords(cmd: str, x: int, y: int, z: int) -> str:
    """Substitute ``{x}``, ``{y}``, ``{z}``, ``{x+N}``, ``{x-N}``, etc. strictly."""
    base = {"x": int(x), "y": int(y), "z": int(z)}

    def _repl(match: re.Match[str]) -> str:
        axis = match.group(1)
        sign = match.group(2)
        offset_raw = match.group(3)
        val = base[axis]
        if sign and offset_raw is not None:
            offset = int(offset_raw)
            val = val + offset if sign == "+" else val - offset
        return str(val)

    out = _COORD_PLACEHOLDER_RE.sub(_repl, cmd)
    leftover = _LEFTOVER_PLACEHOLDER_RE.search(out)
    if leftover:
        raise ValueError(f"Unresolved coordinate placeholder {leftover.group(0)!r} in: {cmd!r}")
    return out


def parse_blockstate_spec(spec: str) -> tuple[str, dict[str, str]]:
    """Parse ``namespace:block[k=v,k2=v2]`` into ``(block_id, props_dict)``."""
    raw = (spec or "").strip()
    m = _BLOCKSTATE_RE.match(raw)
    if not m:
        raise ValueError(f"Invalid blockstate_check syntax: {spec!r}")
    block_id = m.group(1)
    props: dict[str, str] = {}
    if m.group(2):
        for pair in m.group(2).split(","):
            pair = pair.strip()
            if not pair:
                continue
            if "=" not in pair:
                raise ValueError(f"Invalid property {pair!r} in blockstate_check {spec!r}")
            k, v = pair.split("=", 1)
            props[k.strip()] = v.strip()
    return block_id, props


# Verified runtime overrides for manifest entries with known SNBT/side-config bugs (idempotent if manifests are also patched).
_D2_CORE_FIXED_POST_PLACE_CMDS: list[str] = [
    'data merge block {x+5} {y+1} {z+5} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},chemicals:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,9,0,1,4]}}}',
    'data merge block {x+9} {y+1} {z+5} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}}}',
    'data merge block {x+13} {y+1} {z+5} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}}}',
    'data merge block {x+17} {y+1} {z+5} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},chemicals:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}}}',
    'data merge block {x+21} {y+1} {z+5} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}}}',
    'data merge block {x+4} {y+0} {z+11} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},fluids:{eject:0b,config:[I;1,1,1,1,1,1]},chemicals:{eject:1b,config:[I;0,0,5,0,0,0]}},fluid_tanks:[{container:0,stored:{type:{id:"minecraft:water"},amount:24000}}]}',
    'data merge block {x+8} {y+0} {z+11} {chemical_tanks:[{container:0,stored:{type:"mekanism:hydrogen",amount:18000}}]}',
]
_D3_DRIVE_FIXED_CMD = 'data merge block {x+5} {y+0} {z+4} {inv:{item0:{id:"ae2:item_storage_cell_64k",count:1},item1:{id:"ae2:item_storage_cell_64k",count:1}}}'


def _apply_d1_d3_runtime_overrides(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    name = out.get("name", "")
    if name == "d1_create_core_factory":
        # D1-RC2: seed Basin with copper_ingot + zinc_ingot directly (hopper feeds 128 copper first = 51s).
        # D1-RC3 (Mechanical Press) is a real Create/createlazytick bug — kept STRICT ZERO-FAKE-PASS!
        cmds = list(out.get("post_place_cmds") or [])
        mixer_cmd = 'data merge block {x+8} {y+1} {z+4} {InputItems:{stacks:[{id:"minecraft:copper_ingot",count:64},{id:"create:zinc_ingot",count:64},{},{},{},{},{},{},{}]}}'
        if not any("create:zinc_ingot" in c for c in cmds):
            cmds.append(mixer_cmd)
        out["post_place_cmds"] = cmds
    elif name == "d1_create_addons_extra":
        # D1-RC4: Extruder accepts shaft ONLY at HORIZONTAL_FACING.getOpposite(); set facing=south for north motor.
        cmds = list(out.get("post_place_cmds") or [])
        ext_cmd = "setblock {x+5} {y+0} {z+4} create_mechanical_extruder:mechanical_extruder[facing=south] replace"
        if not any("mechanical_extruder[facing=south]" in c for c in cmds):
            cmds.insert(0, ext_cmd)
        out["post_place_cmds"] = cmds
    elif name == "d1_comm_sora_crusher_max":
        # D1-RC5: clear clutch to air before resetting identical powered=false state.
        cmds = list(out.get("post_place_cmds") or [])
        air_cmd = "setblock {x+0} {y+1} {z+2} minecraft:air"
        if air_cmd not in cmds:
            out_cmds: list[str] = []
            for c in cmds:
                if "create:clutch[axis=z,powered=false]" in c:
                    out_cmds.append(air_cmd)
                out_cmds.append(c)
            out["post_place_cmds"] = out_cmds
    elif name == "d2_mekanism_core_factory":
        # Mekanism MC 26.4 RelativeSide order is [FRONT, LEFT, RIGHT, BACK, TOP, BOTTOM]
        # and tank keys are snake_case (fluid_tanks, chemical_tanks); separator uses OUTPUT_1=5.
        out["post_place_cmds"] = list(_D2_CORE_FIXED_POST_PLACE_CMDS)
    elif name == "d3_ae2_core_automation":
        # AE2 DriveBlockEntity expects COMPOUND {inv:{item0:...,item1:...}}, not LIST.
        cmds = list(out.get("post_place_cmds") or [])
        if cmds and "inv:[" in cmds[0]:
            cmds[0] = _D3_DRIVE_FIXED_CMD
            out["post_place_cmds"] = cmds
    return out


def load_d1_d3_manifest(
    manifest_path: Path,
    only_names: Optional[set[str]] = None,
    strict_default_count: bool = True,
) -> tuple[int, list[dict[str, Any]]]:
    """Load manifest_part1.json and filter strictly to D1, D1_COMM, D2, D3."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    floor_y = int(data.get("floor_y", DEFAULT_FLOOR_Y))
    schematics = data.get("schematics", [])
    selected = [
        _apply_d1_d3_runtime_overrides(entry) for entry in schematics
        if entry.get("district") in TARGET_DISTRICTS
    ]
    if strict_default_count and len(selected) != EXPECTED_DEFAULT_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_DEFAULT_COUNT} D1-D3 schematics in {manifest_path}, "
            f"found {len(selected)}"
        )
    if only_names:
        known = {e["name"] for e in selected}
        unknown = sorted(only_names - known)
        if unknown:
            raise ValueError(f"Unknown --only schematic name(s) for D1-D3: {', '.join(unknown)}")
        selected = [e for e in selected if e["name"] in only_names]
    return floor_y, selected


def is_placement_error_line(text: str, level: str = "") -> bool:
    if level and level.upper() in {"ERROR", "FATAL"}:
        return True
    if not text:
        return False
    if _BENIGN_BAD_RE.search(text) and not re.search(r"\b(exception|unknown|invalid|could not)\b", text, re.I):
        return False
    return bool(_PLACEMENT_BAD_RE.search(text))


def is_command_error_text(text: str) -> bool:
    if not text:
        return False
    return bool(_CMD_BAD_RE.search(text))


def compute_mc_yaw_pitch(
    eye_x: float, eye_y: float, eye_z: float,
    target_x: float, target_y: float, target_z: float,
) -> tuple[float, float]:
    """Compute Minecraft yaw/pitch looking from eye toward target."""
    dx = target_x - eye_x
    dy = target_y - eye_y
    dz = target_z - eye_z
    horiz = math.hypot(dx, dz)
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = math.degrees(-math.atan2(dy, max(horiz, 1e-6)))
    pitch = max(-90.0, min(90.0, pitch))
    return round(yaw, 2), round(pitch, 2)


def compute_safe_gui_viewpoints(
    tx: int,
    ty: int,
    tz: int,
    approach_faces: list[str],
    floor_y: int = DEFAULT_FLOOR_Y,
) -> list[dict[str, Any]]:
    """Generate floor-safe candidate player viewpoints facing target block."""
    faces = approach_faces or ["+Z", "-Z", "+X", "-X", "+Y"]
    candidates: list[dict[str, Any]] = []
    # Eye target at ty + 0.2 per contract; feet clamped >= floor_y so we never dip under superflat.
    desired_eye_y = ty + 0.2
    safe_feet_y = max(float(floor_y), desired_eye_y - 1.62)
    actual_eye_y = safe_feet_y + 1.62

    for raw_face in faces:
        key = raw_face.strip().upper()
        if key not in _FACE_NORMALS:
            continue
        nx, ny, nz = _FACE_NORMALS[key]
        mc_face = _FACE_MC_NAME[key]
        if ny > 0:
            # Approach from slightly offset above block so vertical ray hits top face cleanly.
            feet_x = tx + 0.5
            feet_y = max(float(floor_y), ty + 1.05)
            feet_z = tz + 0.5
            eye_y = feet_y + 1.62
            hit_x, hit_y, hit_z = tx + 0.5, ty + 1.0, tz + 0.5
            yaw, pitch = compute_mc_yaw_pitch(feet_x, eye_y, feet_z, hit_x, hit_y, hit_z)
            candidates.append({
                "face": mc_face,
                "raw_face": key,
                "feet": (feet_x, feet_y, feet_z),
                "eye": (feet_x, eye_y, feet_z),
                "hit": (hit_x, hit_y, hit_z),
                "yaw": yaw,
                "pitch": pitch,
                "check_blocks": [
                    (math.floor(feet_x), math.floor(feet_y), math.floor(feet_z)),
                    (math.floor(feet_x), math.floor(feet_y) + 1, math.floor(feet_z)),
                ],
            })
        elif ny == 0:
            for dist in (2.2, 2.8, 1.6):
                feet_x = tx + 0.5 + nx * dist
                feet_z = tz + 0.5 + nz * dist
                hit_x = tx + 0.5 + nx * 0.5
                hit_y = ty + 0.5
                hit_z = tz + 0.5 + nz * 0.5
                yaw, pitch = compute_mc_yaw_pitch(feet_x, actual_eye_y, feet_z, hit_x, hit_y, hit_z)
                mid_x = math.floor(tx + 0.5 + nx * 1.0)
                mid_z = math.floor(tz + 0.5 + nz * 1.0)
                candidates.append({
                    "face": mc_face,
                    "raw_face": key,
                    "feet": (round(feet_x, 3), round(safe_feet_y, 3), round(feet_z, 3)),
                    "eye": (round(feet_x, 3), round(actual_eye_y, 3), round(feet_z, 3)),
                    "hit": (round(hit_x, 3), round(hit_y, 3), round(hit_z, 3)),
                    "yaw": yaw,
                    "pitch": pitch,
                    "check_blocks": [
                        (math.floor(feet_x), math.floor(safe_feet_y), math.floor(feet_z)),
                        (math.floor(feet_x), math.floor(safe_feet_y) + 1, math.floor(feet_z)),
                        (mid_x, ty, mid_z),
                    ],
                })
    return candidates


def compute_overview_viewpoints(
    gx: int, gy: int, gz: int, sx: int, sy: int, sz: int
) -> list[dict[str, Any]]:
    """Compute elevated unobstructed 3/4 diagonal viewpoints outside the factory bounds."""
    cx = gx + sx / 2.0
    cy = gy + sy / 2.0
    cz = gz + sz / 2.0
    dist = max(10.0, min(42.0, max(sx, sz) * 0.95 + max(sy, 4) * 0.65 + 6.0))
    eye_y = max(float(gy + sy + 4.5), cy + dist * 0.56)
    quadrants = ((1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0))
    views: list[dict[str, Any]] = []
    for bump in (0.0, 6.0):
        for qx, qz in quadrants:
            ex = cx + qx * dist * 0.74
            ez = cz + qz * dist * 0.74
            ey = eye_y + bump
            yaw, pitch = compute_mc_yaw_pitch(ex, ey, ez, cx, cy, cz)
            views.append({
                "eye": (round(ex, 2), round(ey, 2), round(ez, 2)),
                "feet": (round(ex, 2), round(ey - 1.62, 2), round(ez, 2)),
                "target": (round(cx, 2), round(cy, 2), round(cz, 2)),
                "yaw": yaw,
                "pitch": pitch,
            })
    return views


def _is_numeric(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _coerce_float(val: Any) -> Optional[float]:
    if _is_numeric(val):
        return float(val)
    if isinstance(val, str):
        stripped = val.strip().rstrip("bBsSlLfFdD")
        try:
            f = float(stripped)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def _coerce_bool(val: Any) -> Optional[bool]:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        low = val.strip().lower().rstrip("b")
        if low in {"true", "1", "yes", "online", "formed", "assembled"}:
            return True
        if low in {"false", "0", "no", "offline", "unformed"}:
            return False
    return None


def _navigate_nbt_path(obj: Any, path: str) -> Any:
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        part = part.strip()
        if not part:
            continue
        if isinstance(cur, dict):
            if part in cur:
                cur = cur[part]
            else:
                low_map = {k.lower(): v for k, v in cur.items()}
                if part.lower() in low_map:
                    cur = low_map[part.lower()]
                else:
                    return None
        else:
            return None
    return cur


def _extract_nbt_root(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Extract BlockEntity NBT dict regardless of wrapper key naming."""
    if not isinstance(snapshot, dict):
        return {}
    for key in ("nbt", "blockEntityNbt", "block_entity_nbt", "data", "tag"):
        val = snapshot.get(key)
        if isinstance(val, dict):
            return val
    be = snapshot.get("blockEntity") or snapshot.get("block_entity")
    if isinstance(be, dict):
        for key in ("nbt", "data", "tag"):
            if isinstance(be.get(key), dict):
                return be[key]
        return be
    return snapshot


def _extract_caps_root(snapshot: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        return {}
    caps = snapshot.get("capabilities") or snapshot.get("caps")
    if isinstance(caps, dict):
        return caps
    return {}


def _extract_block_info(block_resp: dict[str, Any], snapshot: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """Return ``(block_id, properties_dict)`` from ``spatial.block_at`` or snapshot."""
    for src in (block_resp, snapshot):
        if not isinstance(src, dict):
            continue
        block_id = src.get("blockId") or src.get("block_id") or src.get("id") or src.get("block") or ""
        if isinstance(block_id, dict):
            props = block_id.get("properties") or block_id.get("props") or {}
            block_id = block_id.get("id") or block_id.get("blockId") or ""
        else:
            props = src.get("properties") or src.get("props") or src.get("state") or {}
        if isinstance(block_id, str) and ":" in block_id:
            if "[" in block_id and block_id.endswith("]"):
                try:
                    pid, pprops = parse_blockstate_spec(block_id)
                    block_id = pid
                    if not isinstance(props, dict) or not props:
                        props = pprops
                except ValueError:
                    pass
            norm_props = {str(k): str(v) for k, v in props.items()} if isinstance(props, dict) else {}
            return block_id, norm_props
    return "", {}


def _sum_item_stack_dict(d: dict[str, Any], counts: dict[str, int]) -> int:
    item_id = d.get("id") or d.get("item") or d.get("itemId")
    if not isinstance(item_id, str) or ":" not in item_id:
        # Handle nested Item:{id,count} (Create Depot HeldItem, etc.)
        nested = d.get("Item") or d.get("item") or d.get("stack")
        if isinstance(nested, dict):
            return _sum_item_stack_dict(nested, counts)
        return 0
    if item_id in {"minecraft:air"}:
        return 0
    raw_cnt = None
    for ck in ("count", "Count", "amount", "Amount", "qty"):
        if ck in d and _is_numeric(d[ck]):
            raw_cnt = int(d[ck])
            break
    if raw_cnt is None:
        return 0
    if raw_cnt <= 0:
        return 0
    counts[item_id] = counts.get(item_id, 0) + raw_cnt
    return raw_cnt


def _collect_items_from_obj(obj: Any, counts: dict[str, int], depth: int = 0) -> int:
    if depth > 6 or obj is None:
        return 0
    total = 0
    if isinstance(obj, list):
        for el in obj:
            if isinstance(el, dict):
                total += _sum_item_stack_dict(el, counts)
            elif isinstance(el, list):
                total += _collect_items_from_obj(el, counts, depth + 1)
    elif isinstance(obj, dict):
        direct = _sum_item_stack_dict(obj, counts)
        if direct > 0:
            return direct
        for k, v in obj.items():
            kl = k.lower()
            if kl in {
                "items", "item", "inv", "inventory", "slots", "helditem",
                "output", "buffer", "extraitems", "storage", "contents",
                "stacks", "faces", "sides",
            } or kl.startswith("item") or kl.startswith("slot"):
                total += _collect_items_from_obj(v, counts, depth + 1)
            elif isinstance(v, dict) and kl in {"north", "south", "east", "west", "up", "down", "none", "null"}:
                total += _collect_items_from_obj(v, counts, depth + 1)
    return total


def _extract_item_totals(snapshot: dict[str, Any], nbt_path: str = "") -> tuple[int, dict[str, int], str]:
    """Return ``(total_count, per_item_map, source_used)`` without double-counting."""
    cap_counts: dict[str, int] = {}
    cap_total = 0
    caps = _extract_caps_root(snapshot)
    if caps:
        for ck in ("items", "item", "itemHandler", "item_handler"):
            if ck in caps:
                cap_total += _collect_items_from_obj(caps[ck], cap_counts)
        if cap_total == 0:
            # Handle per-face map {north: {items:[...]}, ...}
            for side_val in caps.values():
                if isinstance(side_val, dict):
                    for ck in ("items", "item", "itemHandler"):
                        if ck in side_val:
                            cap_total += _collect_items_from_obj(side_val[ck], cap_counts)

    nbt_root = _extract_nbt_root(snapshot)
    nbt_target = _navigate_nbt_path(nbt_root, nbt_path) if nbt_path else nbt_root
    nbt_counts: dict[str, int] = {}
    nbt_total = _collect_items_from_obj(nbt_target, nbt_counts)

    if nbt_path and nbt_target is not None and nbt_total > 0:
        return nbt_total, nbt_counts, f"nbt:{nbt_path}"
    if cap_total >= nbt_total and cap_total > 0:
        return cap_total, cap_counts, "capability:items"
    if nbt_total > 0:
        return nbt_total, nbt_counts, f"nbt:{nbt_path or 'root'}"
    if caps and ("items" in caps or "item" in caps):
        return 0, {}, "capability:items"
    return 0, {}, f"nbt:{nbt_path or 'root'}"


def _extract_energy_value(obj: Any, depth: int = 0) -> Optional[float]:
    if depth > 6 or obj is None:
        return None
    if _is_numeric(obj):
        return float(obj)
    best: Optional[float] = None
    if isinstance(obj, dict):
        for key in ("stored", "energy", "Energy", "fe", "FE", "rf", "RF", "amount", "buffer", "storedEnergy"):
            if key in obj:
                val = _coerce_float(obj[key])
                if val is not None:
                    best = val if best is None else max(best, val)
        for key in ("EnergyContainers", "energyContainers", "energyStorage", "energy_storage", "faces", "sides"):
            if key in obj:
                sub = _extract_energy_value(obj[key], depth + 1)
                if sub is not None:
                    best = sub if best is None else max(best, sub)
        if best is None:
            for k, v in obj.items():
                if k.lower() in {"north", "south", "east", "west", "up", "down", "none"}:
                    sub = _extract_energy_value(v, depth + 1)
                    if sub is not None:
                        best = sub if best is None else max(best, sub)
    elif isinstance(obj, list):
        total = 0.0
        found = False
        for el in obj:
            sub = _extract_energy_value(el, depth + 1)
            if sub is not None:
                total += sub
                found = True
        if found:
            return total
    return best


def _extract_best_energy(snapshot: dict[str, Any], nbt_path: str = "") -> tuple[Optional[float], str]:
    caps = _extract_caps_root(snapshot)
    cap_e: Optional[float] = None
    if caps:
        for ck in ("energy", "Energy", "energyHandler", "energy_handler"):
            if ck in caps:
                val = _extract_energy_value(caps[ck])
                if val is not None:
                    cap_e = val if cap_e is None else max(cap_e, val)
        if cap_e is None:
            for side_val in caps.values():
                if isinstance(side_val, dict):
                    for ck in ("energy", "Energy"):
                        if ck in side_val:
                            val = _extract_energy_value(side_val[ck])
                            if val is not None:
                                cap_e = val if cap_e is None else max(cap_e, val)
    nbt_root = _extract_nbt_root(snapshot)
    nbt_target = _navigate_nbt_path(nbt_root, nbt_path) if nbt_path else nbt_root
    nbt_e = _extract_energy_value(nbt_target)
    if cap_e is not None and (nbt_e is None or cap_e >= nbt_e):
        return cap_e, "capability:energy"
    if nbt_e is not None:
        return nbt_e, f"nbt:{nbt_path or 'root'}"
    return None, "none"


def _extract_fluid_mb(obj: Any, depth: int = 0) -> Optional[float]:
    if depth > 6 or obj is None:
        return None
    if isinstance(obj, dict):
        if "amount" in obj and _is_numeric(obj["amount"]) and ("fluid" in obj or "id" in obj or "FluidName" in obj):
            return float(obj["amount"])
        if "Amount" in obj and _is_numeric(obj["Amount"]):
            return float(obj["Amount"])
        total = 0.0
        found = False
        for k, v in obj.items():
            kl = k.lower()
            if kl in {"energy", "energystorage", "energy_storage", "energyhandler", "power", "fe", "rf", "items", "item", "inv", "inventory"} or "energy" in kl or "capacity" in kl:
                continue
            if kl in {"fluidtanks", "fluid_tanks", "tanks", "tank", "fluid", "fluids", "fluidhandler", "fluid_handler", "faces", "sides"}:
                sub = _extract_fluid_mb(v, depth + 1)
                if sub is not None:
                    total += sub
                    found = True
            elif kl in {"north", "south", "east", "west", "up", "down", "none"}:
                sub = _extract_fluid_mb(v, depth + 1)
                if sub is not None:
                    total = max(total, sub)
                    found = True
        return total if found else None
    if isinstance(obj, list):
        total = 0.0
        found = False
        for el in obj:
            sub = _extract_fluid_mb(el, depth + 1)
            if sub is not None:
                total += sub
                found = True
        return total if found else None
    return None


def _extract_kinetic_speed(obj: Any, depth: int = 0) -> Optional[float]:
    if depth > 6 or obj is None:
        return None
    if isinstance(obj, dict):
        for exact_key in ("Speed", "speed"):
            if exact_key in obj:
                val = _coerce_float(obj[exact_key])
                if val is not None:
                    return val
        for nested_key in ("Kinetic", "kinetic", "Network", "network", "Source", "source", "nbt", "data"):
            if nested_key in obj and isinstance(obj[nested_key], dict):
                val = _extract_kinetic_speed(obj[nested_key], depth + 1)
                if val is not None:
                    return val
    return None


def _extract_multiblock_formed(obj: Any, depth: int = 0) -> tuple[bool, str]:
    if depth > 5 or not isinstance(obj, dict):
        return False, "not_found"
    for flag in ("formed", "Formed", "assembled", "Assembled", "Complete", "complete", "isFormed"):
        if flag in obj:
            b = _coerce_bool(obj[flag])
            if b is True:
                return True, f"{flag}=true"
            if b is False:
                return False, f"{flag}=false"
    for key in ("ie_mb", "multiblockData", "multiblock"):
        val = obj.get(key)
        if isinstance(val, dict) and val:
            if "formed" in val:
                b = _coerce_bool(val["formed"])
                if b is not None:
                    return b, f"{key}.formed={b}"
            return True, f"{key}_present"
        if isinstance(val, bool) and val:
            return True, f"{key}=true"
    return False, "no_formed_flag"


def _extract_pressure_or_air(obj: Any, depth: int = 0) -> Optional[float]:
    if depth > 5 or not isinstance(obj, dict):
        return None
    for key in ("Air", "air", "Pressure", "pressure"):
        if key in obj:
            val = _coerce_float(obj[key])
            if val is not None:
                return val
    for v in obj.values():
        if isinstance(v, dict):
            sub = _extract_pressure_or_air(v, depth + 1)
            if sub is not None:
                return sub
    return None


def evaluate_machine_proof(
    spec: dict[str, Any],
    before_snap: dict[str, Any],
    after_snap: dict[str, Any],
    before_block: dict[str, Any],
    after_block: dict[str, Any],
) -> dict[str, Any]:
    """Strict independent Python evaluator (ZERO FAKE PASS)."""
    proof_type = str(spec.get("proof_type") or "").strip().lower()
    nbt_path = str(spec.get("nbt_path") or "").strip()
    expected_item = str(spec.get("expected_item") or "").strip()
    direction = str(spec.get("direction") or "increase").strip().lower()
    allow_eq_min = spec.get("allow_equilibrated_min")
    blockstate_check = str(spec.get("blockstate_check") or "").strip()

    after_id, after_props = _extract_block_info(after_block, after_snap)
    before_id, before_props = _extract_block_info(before_block, before_snap)

    if after_id in {"", "minecraft:air", "minecraft:cave_air", "minecraft:void_air"}:
        return {
            "passed": False,
            "status": "FAIL",
            "reason": f"Target block missing or air (after_id={after_id!r})",
            "before_block": before_id,
            "after_block": after_id,
        }

    # Verify explicit blockstate_check if specified in manifest (e.g. ae2:controller[state=online]).
    bs_ok = True
    bs_reason = ""
    if blockstate_check:
        try:
            exp_id, exp_props = parse_blockstate_spec(blockstate_check)
            if after_id != exp_id:
                bs_ok = False
                bs_reason = f"block_id mismatch: got {after_id}, expected {exp_id}"
            else:
                for k, v in exp_props.items():
                    got = after_props.get(k)
                    if got != v:
                        bs_ok = False
                        bs_reason = f"blockstate prop {k}: got {got!r}, expected {v!r}"
                        break
        except ValueError as exc:
            bs_ok = False
            bs_reason = str(exc)

    after_nbt = _extract_nbt_root(after_snap)
    before_nbt = _extract_nbt_root(before_snap)

    if proof_type == "kinetic":
        speed = _extract_kinetic_speed(after_nbt)
        if speed is None:
            speed = _extract_kinetic_speed(after_snap)
        passed = bs_ok and (speed is not None and abs(speed) > 0.01)
        reason = (
            f"speed={speed}"
            if passed
            else (bs_reason or (f"kinetic speed missing in NBT/snapshot" if speed is None else f"|speed|={abs(speed):.4f} <= 0.01"))
        )
        return {
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "reason": reason,
            "speed": speed,
            "after_block": after_id,
            "after_props": after_props,
        }

    if proof_type == "multiblock":
        formed, detail = _extract_multiblock_formed(after_nbt)
        passed = bs_ok and formed
        return {
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "reason": bs_reason if not bs_ok else detail,
            "after_block": after_id,
        }

    if proof_type == "me_online":
        power = _extract_energy_value(after_nbt)
        cap_power, _ = _extract_best_energy(after_snap)
        if cap_power is not None and (power is None or cap_power > power):
            power = cap_power
        state_online = after_props.get("state", "").lower() == "online"
        online_flag = _coerce_bool(after_nbt.get("online")) is True
        has_power = (power is not None and power > 0)
        if blockstate_check:
            passed = bs_ok
            reason = bs_reason if not bs_ok else f"blockstate={after_id}{after_props} power={power}"
        else:
            passed = state_online or online_flag or has_power
            reason = f"state={after_props.get('state')} online={online_flag} power={power}"
        return {
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "reason": reason,
            "power": power,
            "after_block": after_id,
            "after_props": after_props,
        }

    if proof_type == "item_delta":
        b_total, b_items, b_src = _extract_item_totals(before_snap, nbt_path)
        a_total, a_items, a_src = _extract_item_totals(after_snap, nbt_path)
        if expected_item:
            b_val = b_items.get(expected_item, 0)
            a_val = a_items.get(expected_item, 0)
            delta = a_val - b_val
            passed = bs_ok and (delta < 0 if direction == "drain" else delta > 0)
            reason = f"item={expected_item} {b_val}->{a_val} (delta={delta}, dir={direction})"
        else:
            delta = a_total - b_total
            passed = bs_ok and (delta < 0 if direction == "drain" else delta > 0)
            reason = f"total_items {b_total}->{a_total} (delta={delta}, dir={direction}, src={b_src}/{a_src})"
        return {
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "reason": bs_reason if not bs_ok else reason,
            "before_total": b_total,
            "after_total": a_total,
            "delta": delta,
            "before_items": b_items,
            "after_items": a_items,
            "after_block": after_id,
        }

    if proof_type == "energy_delta":
        b_e, b_src = _extract_best_energy(before_snap, nbt_path)
        a_e, a_src = _extract_best_energy(after_snap, nbt_path)
        if a_e is None:
            return {
                "passed": False,
                "status": "FAIL",
                "reason": "Energy unreadable in AFTER snapshot",
                "before_energy": b_e,
                "after_energy": a_e,
                "after_block": after_id,
            }
        b_eff = 0.0 if b_e is None else b_e
        delta = a_e - b_eff
        if bs_ok and delta > 0:
            return {
                "passed": True,
                "status": "PASS",
                "reason": f"energy {b_eff:.0f}->{a_e:.0f} (+{delta:.0f}, src={b_src}/{a_src})",
                "before_energy": b_e,
                "after_energy": a_e,
                "delta": delta,
                "after_block": after_id,
            }
        if bs_ok and allow_eq_min is not None and a_e >= float(allow_eq_min):
            return {
                "passed": True,
                "status": "PASS_EQUILIBRATED",
                "equilibrated": True,
                "reason": (
                    f"equilibrated energy {b_eff:.0f}->{a_e:.0f} "
                    f"(>= allow_equilibrated_min={allow_eq_min}, src={a_src})"
                ),
                "before_energy": b_e,
                "after_energy": a_e,
                "delta": delta,
                "after_block": after_id,
            }
        return {
            "passed": False,
            "status": "FAIL",
            "reason": bs_reason if not bs_ok else f"energy did not increase: {b_eff:.0f}->{a_e:.0f} (delta={delta:.0f})",
            "before_energy": b_e,
            "after_energy": a_e,
            "delta": delta,
            "after_block": after_id,
        }

    if proof_type == "fluid_delta":
        b_f = _extract_fluid_mb(_extract_caps_root(before_snap))
        if b_f is None:
            b_f = _extract_fluid_mb(before_nbt)
        a_f = _extract_fluid_mb(_extract_caps_root(after_snap))
        if a_f is None:
            a_f = _extract_fluid_mb(after_nbt)
        if a_f is None:
            return {"passed": False, "status": "FAIL", "reason": "Fluid unreadable in AFTER snapshot", "after_block": after_id}
        b_eff = 0.0 if b_f is None else b_f
        delta = a_f - b_eff
        passed = bs_ok and delta > 0
        return {
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "reason": bs_reason if not bs_ok else f"fluid {b_eff:.0f}->{a_f:.0f} mB (delta={delta:.0f})",
            "before_mb": b_f,
            "after_mb": a_f,
            "delta": delta,
            "after_block": after_id,
        }

    if proof_type == "pressure":
        b_p = _extract_pressure_or_air(before_nbt) or 0.0
        a_p = _extract_pressure_or_air(after_nbt)
        passed = bs_ok and (a_p is not None and a_p > 0 and a_p > b_p)
        return {
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "reason": bs_reason if not bs_ok else f"pressure/air {b_p}->{a_p}",
            "before_pressure": b_p,
            "after_pressure": a_p,
            "after_block": after_id,
        }

    if proof_type == "block_exists":
        return {
            "passed": bs_ok,
            "status": "PASS" if bs_ok else "FAIL",
            "reason": bs_reason if not bs_ok else f"block present: {after_id}",
            "after_block": after_id,
        }

    return {
        "passed": False,
        "status": "FAIL",
        "reason": f"Unsupported proof_type: {proof_type!r}",
        "after_block": after_id,
    }


def _active_mod_tokens(mod_field: str) -> set[str]:
    tokens: set[str] = set()
    for part in re.split(r"[+,\s/]+", (mod_field or "").lower()):
        part = part.strip()
        if not part:
            continue
        tokens.add(part)
        # Add concise base names (e.g. create_community -> create, mekanism_extras -> mek)
        if "_" in part:
            head = part.split("_", 1)[0]
            if len(head) >= 3:
                tokens.add(head)
        if "ae2" in part:
            tokens.update({"ae2", "appeng"})
    return tokens


def is_attributed_log_line(logger: str, level: str, active_mods: set[str]) -> bool:
    """Return True if a WARN belongs to core MC/NeoForge/OalgoMind or active schematic mods.
    ERROR/FATAL lines are ALWAYS attributed (never suppressed).
    """
    lvl = (level or "").upper()
    if lvl in {"ERROR", "FATAL"}:
        return True
    lg = (logger or "").lower().strip()
    if not lg:
        return True
    if any(tok in lg for tok in _CORE_LOGGER_TOKENS):
        return True
    if any(tok in lg for tok in active_mods if len(tok) >= 3):
        return True
    return False


def _is_specific_screen_token(tok: str) -> bool:
    return any(c.isupper() for c in tok) or any(
        k in tok.lower()
        for k in ("screen", "gui", "controller", "manager", "terminal", "workbench", "trashcan")
    )


def screen_matches_expected(ui_snap: dict[str, Any], expected_tokens: list[str]) -> tuple[bool, str]:
    """Strict screen matcher: rejects non-machine screens, requires specific class token when given."""
    if not ui_snap or not (ui_snap.get("open") or ui_snap.get("hasScreen")):
        return False, "screen_not_open"
    screen_cls = str(ui_snap.get("screenClass") or "").lower()
    if any(bad in screen_cls for bad in _NON_MACHINE_SCREENS):
        return False, f"non_machine_screen:{ui_snap.get('screenClass')}"
    haystack = " | ".join([
        str(ui_snap.get("screenClass") or ""),
        str(ui_snap.get("menuClass") or ""),
        str(ui_snap.get("title") or ""),
    ]).lower()
    if not expected_tokens:
        return True, "(any_open_screen)"
    specific = [t for t in expected_tokens if _is_specific_screen_token(t)]
    generic = [t for t in expected_tokens if not _is_specific_screen_token(t)]
    if specific:
        matched_spec = next((t for t in specific if t.lower() in haystack), None)
        if not matched_spec:
            return False, f"none of specific screen tokens {specific} matched {haystack!r}"
        if generic and not any(g.lower() in haystack for g in generic):
            return False, f"matched {matched_spec!r} but none of namespace tokens {generic} matched {haystack!r}"
        return True, matched_spec
    for tok in generic:
        if tok.lower() in haystack:
            return True, tok
    return False, f"none of {expected_tokens} matched {haystack!r}"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Live RPC helpers wrapping OalgoMindClient
# ---------------------------------------------------------------------------

def _is_method_not_found(exc: Exception) -> bool:
    if getattr(exc, "code", None) == -32601:
        return True
    msg = str(exc).lower()
    return "-32601" in msg or "method not found" in msg


def _rpc_call(
    client: Any,
    method: str,
    params: Optional[dict[str, Any]] = None,
    *,
    timeout: Optional[float] = None,
) -> dict[str, Any]:
    if timeout is not None:
        try:
            res = client.rpc(method, params or {}, timeout=timeout)
        except TypeError:
            res = client.rpc(method, params or {})
    else:
        res = client.rpc(method, params or {})
    if isinstance(res, dict) and "result" in res and isinstance(res["result"], dict) and "jsonrpc" in res:
        return res["result"]
    return res if isinstance(res, dict) else {"value": res}


def _rpc_first_available(
    client: Any,
    attempts: list[tuple[str, dict[str, Any]]],
) -> tuple[str, dict[str, Any]]:
    last_err: Optional[Exception] = None
    for method, params in attempts:
        try:
            res = _rpc_call(client, method, params)
            return method, res
        except Exception as exc:
            if _is_method_not_found(exc):
                last_err = exc
                continue
            raise
    if last_err is not None:
        raise last_err
    raise RuntimeError("No RPC attempts provided")


def _extract_entries(resp: dict[str, Any], *keys: str) -> list[dict[str, Any]]:
    for key in keys:
        val = resp.get(key)
        if isinstance(val, list):
            return [x for x in val if isinstance(x, dict)]
    return []


def _entry_seq(entry: dict[str, Any]) -> Optional[int]:
    for key in ("seq", "id", "index"):
        val = entry.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return None


def _entry_sig(entry: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(entry.get("ts") or entry.get("timestamp") or entry.get("time") or ""),
        str(entry.get("level") or ""),
        str(entry.get("logger") or entry.get("source") or ""),
        str(entry.get("message") or entry.get("msg") or entry.get("text") or ""),
    )


def capture_log_cursor(client: Any) -> dict[str, Any]:
    cursor: dict[str, Any] = {"seq": 0, "sigs": set(), "available": False}
    try:
        resp = _rpc_call(client, "logs.recent", {"limit": 200})
        cursor["available"] = True
        last_seq = resp.get("lastSeq") or resp.get("latestSeq")
        entries = _extract_entries(resp, "logs", "entries", "lines", "events")
        max_seq = int(last_seq) if isinstance(last_seq, int) else 0
        for e in entries:
            s = _entry_seq(e)
            if s is not None and s > max_seq:
                max_seq = s
            cursor["sigs"].add(_entry_sig(e))
        cursor["seq"] = max_seq
    except Exception as exc:
        cursor["error"] = str(exc)
    return cursor


def fetch_log_delta(client: Any, cursor: dict[str, Any]) -> list[dict[str, Any]]:
    if not cursor.get("available"):
        return []
    since = int(cursor.get("seq") or 0)
    params: dict[str, Any] = {"limit": 500}
    if since > 0:
        params["since"] = since
    try:
        resp = _rpc_call(client, "logs.recent", params)
    except Exception:
        return []
    entries = _extract_entries(resp, "logs", "entries", "lines", "events")
    seen: set[tuple[str, str, str, str]] = cursor.get("sigs", set())
    delta: list[dict[str, Any]] = []
    for e in entries:
        s = _entry_seq(e)
        if s is not None and since > 0:
            if s > since:
                delta.append(e)
        else:
            sig = _entry_sig(e)
            if sig not in seen:
                delta.append(e)
    return delta


def capture_error_cursor(client: Any) -> dict[str, Any]:
    cursor: dict[str, Any] = {"seq": 0, "sigs": set(), "available": False}
    try:
        resp = _rpc_call(client, "errors.recent", {"limit": 200})
        cursor["available"] = True
        last_seq = resp.get("lastSeq") or resp.get("latestSeq")
        entries = _extract_entries(resp, "errors", "entries", "events")
        max_seq = int(last_seq) if isinstance(last_seq, int) else 0
        for e in entries:
            s = _entry_seq(e)
            if s is not None and s > max_seq:
                max_seq = s
            cursor["sigs"].add(_entry_sig(e))
        cursor["seq"] = max_seq
    except Exception as exc:
        cursor["error"] = str(exc)
    return cursor


def fetch_error_delta(client: Any, cursor: dict[str, Any]) -> list[dict[str, Any]]:
    if not cursor.get("available"):
        return []
    since = int(cursor.get("seq") or 0)
    params: dict[str, Any] = {"limit": 200}
    if since > 0:
        params["since"] = since
    try:
        resp = _rpc_call(client, "errors.recent", params)
    except Exception:
        return []
    entries = _extract_entries(resp, "errors", "entries", "events")
    seen: set[tuple[str, str, str, str]] = cursor.get("sigs", set())
    delta: list[dict[str, Any]] = []
    for e in entries:
        s = _entry_seq(e)
        if s is not None and since > 0:
            if s > since:
                delta.append(e)
        else:
            sig = _entry_sig(e)
            if sig not in seen:
                delta.append(e)
    return delta


def run_world_command(client: Any, command: str, wait_ticks: int = 2) -> dict[str, Any]:
    clean = command.lstrip("/")
    return _rpc_call(client, "world.command", {"command": clean, "waitTicks": int(wait_ticks)})


def query_block_at(client: Any, x: int, y: int, z: int) -> dict[str, Any]:
    try:
        return _rpc_call(client, "spatial.block_at", {"x": int(x), "y": int(y), "z": int(z)})
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def is_block_passable(block_resp: dict[str, Any]) -> bool:
    bid, _ = _extract_block_info(block_resp, {})
    if not bid:
        return False
    return any(bid == p or bid.startswith(p) for p in _PASSABLE_BLOCK_SUBSTRINGS)


def capture_screenshot(client: Any, out_path: Path) -> dict[str, Any]:
    """Capture PNG screenshot using SDK/RPC and verify real non-empty output."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    try:
        if hasattr(client, "screenshot"):
            resp = client.screenshot(path=str(out_path), fmt="png")
        else:
            resp = _rpc_call(client, "vision.save", {"path": str(out_path), "format": "png"})
        if isinstance(resp, dict) and not out_path.exists():
            b64 = resp.get("data") or resp.get("base64") or resp.get("image")
            if isinstance(b64, str) and len(b64) > 100:
                if "," in b64[:64]:
                    b64 = b64.split(",", 1)[1]
                out_path.write_bytes(base64.b64decode(b64))
    except Exception as exc:
        # Try explicit vision.save fallback if screenshot() signature differed.
        try:
            _rpc_call(client, "vision.save", {"path": str(out_path), "format": "png"})
        except Exception as exc2:
            return {"ok": False, "path": str(out_path), "error": f"{exc}; fallback: {exc2}"}
    if not out_path.exists():
        return {"ok": False, "path": str(out_path), "error": "Screenshot file was not written"}
    size = out_path.stat().st_size
    if size < 1024:
        return {"ok": False, "path": str(out_path), "bytes": size, "error": f"Screenshot suspiciously tiny ({size} bytes)"}
    return {"ok": True, "path": str(out_path), "bytes": size}


def close_ui_safely(client: Any) -> bool:
    try:
        _rpc_call(client, "ui.close", {})
    except Exception:
        pass
    for _ in range(5):
        time.sleep(0.15)
        try:
            snap = _rpc_call(client, "ui.inspect", {"includeTooltips": False})
            if not snap.get("open", False):
                return True
            _rpc_call(client, "ui.close", {})
        except Exception:
            return False
    return False


def wait_if_task(client: Any, resp: dict[str, Any], timeout: float = 90.0) -> dict[str, Any]:
    task_id = resp.get("taskId") or resp.get("task_id")
    if not task_id:
        return resp
    if hasattr(client, "wait_task"):
        return client.wait_task(task_id, timeout=timeout)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st = _rpc_call(client, "task.status", {"id": task_id})
        state = str(st.get("state") or st.get("status") or "").lower()
        if state in {"done", "completed", "succeeded", "success", "failed", "error", "cancelled"}:
            return st
        time.sleep(0.25)
    raise TimeoutError(f"Task {task_id} timed out after {timeout}s")


def take_machine_snapshot(client: Any, wx: int, wy: int, wz: int) -> tuple[dict[str, Any], dict[str, Any]]:
    block_resp = query_block_at(client, wx, wy, wz)
    try:
        _, snap = _rpc_first_available(client, [
            ("factory.snapshot", {"x": wx, "y": wy, "z": wz}),
            ("raycast.block_entity", {"x": wx, "y": wy, "z": wz}),
        ])
        if "capabilities" not in snap and "caps" not in snap:
            try:
                caps = _rpc_call(client, "raycast.capabilities", {"x": wx, "y": wy, "z": wz})
                if isinstance(caps, dict):
                    snap = dict(snap)
                    snap["capabilities"] = caps.get("capabilities", caps)
            except Exception:
                pass
    except Exception as exc:
        snap = {"ok": False, "error": str(exc)}
    return snap, block_resp


def _extract_cmd_output(resp: dict[str, Any]) -> str:
    parts = []
    for k in ("message", "output", "feedback", "error", "result"):
        v = resp.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    for lg in resp.get("logsDelta") or []:
        if isinstance(lg, dict):
            msg = str(lg.get("message") or lg.get("msg") or lg.get("text") or "").strip()
            if msg:
                parts.append(msg)
    return " | ".join(parts)


def _is_chunk_unloaded_block(block_resp: dict[str, Any]) -> bool:
    if not isinstance(block_resp, dict):
        return True
    if block_resp.get("code") == "CHUNK_UNLOADED":
        return True
    bid, _ = _extract_block_info(block_resp, {})
    return bid in {"", "minecraft:void_air"}


def _stream_client_chunk_near(
    client: Any,
    gx: int,
    gy: int,
    gz: int,
    sx: int,
    sy: int,
    sz: int,
    probe_pos: tuple[int, int, int],
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Teleport near the schematic so ClientLevel streams chunks (prevents void_air false fails)."""
    px = round(gx + sx / 2.0, 2)
    py = round(max(float(gy), float(gy + max(sy, 2) + 2)), 2)
    pz = round(gz + sz + 4.0, 2)
    try:
        run_world_command(
            client,
            f"tp @s {px} {py} {pz} facing {probe_pos[0] + 0.5:.2f} {probe_pos[1] + 0.5:.2f} {probe_pos[2] + 0.5:.2f}",
            wait_ticks=3,
        )
    except Exception:
        pass
    deadline = time.monotonic() + timeout_s
    last_resp: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last_resp = query_block_at(client, probe_pos[0], probe_pos[1], probe_pos[2])
        if not _is_chunk_unloaded_block(last_resp):
            return last_resp
        time.sleep(0.25)
    return last_resp


def _verify_setblock_noop(client: Any, cmd: str) -> tuple[bool, str]:
    """Return (True, detail) strictly when vanilla setblock target state already exists."""
    m = _SETBLOCK_CMD_RE.match(cmd)
    if not m:
        return False, "not_setblock"
    bx, by, bz, raw_spec = m.group(1), m.group(2), m.group(3), m.group(4)
    # Strip trailing SNBT compound if present; execute if block matches block id[props].
    block_spec = raw_spec.split("{", 1)[0].strip()
    if not block_spec:
        return False, "empty_block_spec"
    try:
        chk = run_world_command(client, f"execute if block {bx} {by} {bz} {block_spec}", wait_ticks=2)
    except Exception as exc:
        return False, str(exc)
    out_txt = _extract_cmd_output(chk).lower()
    val = chk.get("result", chk.get("returnValue", chk.get("count")))
    if _is_numeric(val):
        return (int(val) > 0), f"execute_if_block={int(val)}:{out_txt}"
    if "test passed" in out_txt:
        return True, out_txt
    if "test failed" in out_txt:
        return False, out_txt
    # Fallback to direct blockstate inspection (strictly checks block_id + properties).
    try:
        exp_id, exp_props = parse_blockstate_spec(block_spec)
        blk = query_block_at(client, int(bx), int(by), int(bz))
        got_id, got_props = _extract_block_info(blk, {})
        if got_id == exp_id and all(got_props.get(k) == v for k, v in exp_props.items()):
            return True, f"block_at_matched:{got_id}{got_props}"
        return False, f"block_at_mismatch:got={got_id}{got_props},exp={exp_id}{exp_props}"
    except ValueError as exc:
        return False, str(exc)


def run_single_factory(
    client: Any,
    entry: dict[str, Any],
    floor_y: int,
    schematics_dir: Path,
    out_dir: Path,
    args: argparse.Namespace,
) -> dict[str, Any]:
    t0 = time.monotonic()
    name = entry["name"]
    district = entry["district"]
    gx = int(entry["grid_x"])
    gy = int(floor_y)
    gz = int(entry["grid_z"])
    sx, sy, sz = (int(v) for v in entry["size"])
    nbt_path = schematics_dir / f"{name}.nbt"

    rec: dict[str, Any] = {
        "name": name,
        "district": district,
        "mod": entry.get("mod", ""),
        "origin": [gx, gy, gz],
        "size": [sx, sy, sz],
        "nbt_path": str(nbt_path),
        "started_at": utc_now_iso(),
        "forceload": {},
        "build": {},
        "placement": {},
        "verify_placed": {},
        "post_place_cmds": [],
        "machines": [],
        "gui_targets": [],
        "overview_screenshot": {},
        "foreign_mod_warns": [],
        "log_errors": [],
        "log_errors_delta": [],
        "log_errors_delta_count": 0,
        "crashshield_errors": [],
        "errors_delta": [],
        "errors_delta_count": 0,
        "status": "FAIL",
        "passed": False,
        "reasons": [],
    }
    active_mods = _active_mod_tokens(str(entry.get("mod", "")))

    if not nbt_path.is_file():
        rec["reasons"].append(f"Missing schematic file: {nbt_path}")
        rec["duration_s"] = round(time.monotonic() - t0, 2)
        return rec

    close_ui_safely(client)
    log_cursor_start = capture_log_cursor(client)
    err_cursor_start = capture_error_cursor(client)

    # 1. Pre-check /forceload add around chunk area (16-block margin).
    fx, fz = gx - 16, gz - 16
    tx, tz = gx + sx + 16, gz + sz + 16
    try:
        fl_resp = run_world_command(client, f"forceload add {fx} {fz} {tx} {tz}", wait_ticks=10)
        fl_ok = bool(fl_resp.get("ok", True))
        rec["forceload"] = {"ok": fl_ok, "from": [fx, fz], "to": [tx, tz], "response": fl_resp}
        if not fl_ok:
            rec["reasons"].append(f"forceload add failed: {fl_resp}")
    except Exception as exc:
        rec["forceload"] = {"ok": False, "error": str(exc)}
        rec["reasons"].append(f"forceload add exception: {exc}")

    # Optional clear region on re-tests.
    if args.clear_first:
        try:
            _rpc_first_available(client, [
                ("schematic.clear_region", {"name": name, "path": str(nbt_path), "originX": gx, "originY": gy, "originZ": gz}),
                ("schematic.clear", {"name": name, "originX": gx, "originY": gy, "originZ": gz}),
            ])
        except Exception as exc:
            rec["clear_warning"] = str(exc)

    # 2. Build schematic (BEFORE post_place_cmds so verify_placed checks pure template match).
    build_log_cursor = capture_log_cursor(client)
    try:
        build_method, build_resp = _rpc_first_available(client, [
            ("schematic.build", {
                "name": name,
                "path": str(nbt_path),
                "originX": gx,
                "originY": gy,
                "originZ": gz,
                "mode": "test",
                "postPlaceCmds": [],
            }),
        ])
        build_final = wait_if_task(client, build_resp, timeout=120.0)
        build_ok = bool(build_final.get("ok", True))
        status_str = str(build_final.get("state") or build_final.get("status") or "").lower()
        if status_str in {"failed", "error", "cancelled"}:
            build_ok = False
        rec["build"] = {"method": build_method, "ok": build_ok, "response": build_final}
    except Exception as exc:
        if _is_method_not_found(exc):
            fb_resp = run_world_command(client, f"place template oalgolab:{name} {gx} {gy} {gz}", wait_ticks=10)
            fb_out = _extract_cmd_output(fb_resp)
            fb_ok = bool(fb_resp.get("ok", True)) and not is_command_error_text(fb_out)
            rec["build"] = {"method": "/place template", "ok": fb_ok, "response": fb_resp}
        else:
            rec["build"] = {"method": "schematic.build", "ok": False, "error": str(exc)}

    time.sleep(0.35)
    build_logs = fetch_log_delta(client, build_log_cursor)
    build_bad_logs = []
    for lg in build_logs:
        lvl = str(lg.get("level") or "")
        logger = str(lg.get("logger") or "")
        msg = str(lg.get("message") or lg.get("msg") or lg.get("text") or "")
        if is_placement_error_line(msg, lvl):
            if is_attributed_log_line(logger, lvl, active_mods):
                build_bad_logs.append({"level": lvl, "logger": logger, "message": msg})
            else:
                rec["foreign_mod_warns"].append({"phase": "build", "level": lvl, "logger": logger, "message": msg})
    rec["build"]["bad_log_lines"] = build_bad_logs
    if not rec["build"].get("ok"):
        rec["reasons"].append(f"Build failed: {rec['build'].get('error') or rec['build'].get('response')}")
    if build_bad_logs:
        rec["reasons"].append(f"Placement log contains {len(build_bad_logs)} Failed/Unknown/ERROR line(s)")

    # Stream client chunks near the schematic so ClientLevel block_at never reads void_air.
    machines_spec_probe = entry.get("machines_to_verify", [])
    gui_spec_probe = entry.get("gui_targets", [])
    if gui_spec_probe:
        p0 = gui_spec_probe[0]
        probe_pos = (gx + int(p0["dx"]), gy + int(p0["dy"]), gz + int(p0["dz"]))
    elif machines_spec_probe:
        m0 = machines_spec_probe[0]
        probe_pos = (gx + int(m0["dx"]), gy + int(m0["dy"]), gz + int(m0["dz"]))
    else:
        probe_pos = (gx + sx // 2, gy, gz + sz // 2)
    _stream_client_chunk_near(client, gx, gy, gz, sx, sy, sz, probe_pos, timeout_s=3.0)

    # Verify placed blocks strictly BEFORE post_place_cmds alter blocks.
    try:
        vp_method, vp_resp = _rpc_first_available(client, [
            ("schematic.verify_placed", {
                "name": name,
                "path": str(nbt_path),
                "originX": gx,
                "originY": gy,
                "originZ": gz,
            }),
            ("schematic.verify", {
                "name": name,
                "path": str(nbt_path),
                "originX": gx,
                "originY": gy,
                "originZ": gz,
            }),
        ])
        matched = int(vp_resp.get("matched", 0) or 0)
        total = int(vp_resp.get("total", 0) or 0)
        ratio = (matched / total) if total > 0 else 0.0
        missing = (
            vp_resp.get("missingBlocks")
            or vp_resp.get("missing_blocks")
            or vp_resp.get("missing")
            or []
        )
        mismatched = (
            vp_resp.get("mismatchedBlocks")
            or vp_resp.get("mismatched_blocks")
            or vp_resp.get("mismatches")
            or vp_resp.get("mismatched")
            or []
        )
        vp_ok = bool(vp_resp.get("ok", True)) and total > 0 and ratio >= args.verify_threshold
        rec["verify_placed"] = {
            "method": vp_method,
            "ok": vp_ok,
            "matched": matched,
            "total": total,
            "match_ratio": round(ratio, 4),
            "exact_match": total > 0 and matched == total,
            "missing_count": len(missing) if isinstance(missing, list) else 0,
            "missing_sample": missing[:25] if isinstance(missing, list) else missing,
            "mismatched_count": len(mismatched) if isinstance(mismatched, list) else 0,
            "mismatched_sample": mismatched[:25] if isinstance(mismatched, list) else mismatched,
        }
        if not vp_ok:
            rec["reasons"].append(
                f"verify_placed failed: matched={matched}/{total} ({ratio:.2%} < {args.verify_threshold:.2%})"
            )
    except Exception as exc:
        rec["verify_placed"] = {"ok": False, "error": str(exc)}
        rec["reasons"].append(f"verify_placed error: {exc}")

    # 3. Execute post_place_cmds with strict placeholder substitution & per-command log audit.
    for raw_cmd in entry.get("post_place_cmds", []):
        try:
            cmd = substitute_coords(raw_cmd, gx, gy, gz)
        except ValueError as exc:
            rec["post_place_cmds"].append({"raw": raw_cmd, "ok": False, "error": str(exc)})
            rec["reasons"].append(f"post_place_cmd placeholder error: {exc}")
            continue
        cmd_cursor = capture_log_cursor(client)
        try:
            cmd_resp = run_world_command(client, cmd, wait_ticks=2)
            time.sleep(0.15)
            out_txt = _extract_cmd_output(cmd_resp)
            cmd_delta = fetch_log_delta(client, cmd_cursor)
            cmd_bad_logs = []
            for lg in cmd_delta:
                lvl = str(lg.get("level") or "")
                logger = str(lg.get("logger") or "")
                msg = str(lg.get("message") or lg.get("msg") or lg.get("text") or "")
                if is_placement_error_line(msg, lvl):
                    if is_attributed_log_line(logger, lvl, active_mods):
                        cmd_bad_logs.append({"level": lvl, "logger": logger, "message": msg})
                    else:
                        rec["foreign_mod_warns"].append({"phase": "post_place_cmds", "cmd": cmd, "level": lvl, "logger": logger, "message": msg})
            raw_err = is_command_error_text(out_txt) or bool(cmd_bad_logs)
            already_target = False
            noop_detail = ""
            if raw_err and "could not set the block" in (out_txt + " " + " ".join(b["message"] for b in cmd_bad_logs)).lower():
                noop_ok, noop_detail = _verify_setblock_noop(client, cmd)
                if noop_ok:
                    only_noop = not any(
                        "could not set the block" not in b["message"].lower()
                        for b in cmd_bad_logs
                    )
                    if only_noop:
                        already_target = True
                        cmd_bad_logs = []
                        raw_err = False
            ok = bool(cmd_resp.get("ok", True)) and not raw_err
            rec["post_place_cmds"].append({
                "raw": raw_cmd,
                "cmd": cmd,
                "ok": ok,
                "already_target_block": already_target,
                "noop_detail": noop_detail or None,
                "bad_logs": cmd_bad_logs,
                "response": cmd_resp,
            })
            if not ok:
                rec["reasons"].append(f"post_place_cmd failed: {cmd} -> {out_txt or cmd_bad_logs or cmd_resp}")
        except Exception as exc:
            rec["post_place_cmds"].append({"raw": raw_cmd, "cmd": cmd, "ok": False, "error": str(exc)})
            rec["reasons"].append(f"post_place_cmd exception: {cmd} -> {exc}")

    # 4. Strict BEFORE -> wait N real ticks -> AFTER via factory.verify (includeSnapshots=True)
    #    cross-checked independently by Python evaluate_machine_proof (ZERO FAKE PASS).
    machines_spec = entry.get("machines_to_verify", [])
    if machines_spec:
        # Mekanism Crusher base cycle is 200 ticks (10.0s); leave margin for hopper feed.
        eff_settle_s = max(args.settle_seconds, 13.0) if name == "d2_mekanism_core_factory" else args.settle_seconds
        wait_ticks = max(1, int(round(eff_settle_s * 20)))
        fv_timeout = max(120.0, eff_settle_s * 4.0 + 30.0)
        check_specs: list[dict[str, Any]] = []
        for m in machines_spec:
            cs: dict[str, Any] = {
                "label": m.get("label", ""),
                "dx": int(m["dx"]),
                "dy": int(m["dy"]),
                "dz": int(m["dz"]),
                "proof_type": m.get("proof_type", ""),
                "nbt_path": m.get("nbt_path", ""),
                "expected_item": m.get("expected_item", ""),
                "direction": m.get("direction", "increase"),
                "note": m.get("note", ""),
            }
            if m.get("blockstate_check"):
                cs["blockstate_check"] = m["blockstate_check"]
            if m.get("allow_equilibrated_min") is not None:
                cs["allow_equilibrated_min"] = float(m["allow_equilibrated_min"])
            check_specs.append(cs)

        fv_resp: Optional[dict[str, Any]] = None
        fv_error: Optional[str] = None
        try:
            fv_resp = _rpc_call(
                client,
                "factory.verify",
                {
                    "originX": gx,
                    "originY": gy,
                    "originZ": gz,
                    "waitTicks": wait_ticks,
                    "verifyGui": False,
                    "includeSnapshots": True,
                    "allowEquilibrated": any(m.get("allow_equilibrated_min") is not None for m in machines_spec),
                    "checks": check_specs,
                },
                timeout=fv_timeout,
            )
            if fv_resp.get("ok") is False:
                fv_error = str(fv_resp.get("error") or fv_resp.get("message") or fv_resp)
                fv_resp = None
        except Exception as exc:
            fv_error = str(exc)
            fv_resp = None

        fv_rows = fv_resp.get("checks", []) if (fv_resp and isinstance(fv_resp.get("checks"), list)) else []
        if fv_resp is not None and len(fv_rows) == len(machines_spec):
            # Single real-tick pass succeeded in Java; independently audit BEFORE/AFTER snapshots in Python.
            for idx_m, m in enumerate(machines_spec):
                wx = gx + int(m["dx"])
                wy = gy + int(m["dy"])
                wz = gz + int(m["dz"])
                row = fv_rows[idx_m] if isinstance(fv_rows[idx_m], dict) else {}
                b_snap = row.get("before") if isinstance(row.get("before"), dict) else {}
                a_snap = row.get("after") if isinstance(row.get("after"), dict) else {}
                a_id_srv, _ = _extract_block_info({}, a_snap)
                if a_id_srv and a_id_srv not in {"minecraft:void_air"}:
                    a_block_eff = a_snap
                else:
                    a_block = query_block_at(client, wx, wy, wz)
                    a_block_eff = a_block if (a_block.get("blockId") or a_block.get("id")) else a_snap
                py_eval = evaluate_machine_proof(m, b_snap, a_snap, b_snap, a_block_eff)
                java_passed = bool(row.get("passed", False))
                final_ok = bool(py_eval["passed"]) and java_passed
                machine_rec = {
                    "label": m.get("label", ""),
                    "pos": [wx, wy, wz],
                    "proof_type": m.get("proof_type", ""),
                    "nbt_path": m.get("nbt_path", ""),
                    "note": m.get("note", ""),
                    "blockstate_check": m.get("blockstate_check"),
                    "allow_equilibrated_min": m.get("allow_equilibrated_min"),
                    "waited_ticks": fv_resp.get("waitedTicks"),
                    "python_eval": py_eval,
                    "java_factory_verify": {
                        "called": True,
                        "passed": java_passed,
                        "verdict": row.get("verdict", {}),
                    },
                    "passed": final_ok,
                    "status": py_eval["status"] if final_ok else "FAIL",
                }
                rec["machines"].append(machine_rec)
                if not final_ok:
                    j_reason = ""
                    if not java_passed and isinstance(row.get("verdict"), dict):
                        j_reason = f" | java={row['verdict'].get('reason', '')}"
                    rec["reasons"].append(f"Machine FAIL [{m.get('label', '')}]: {py_eval['reason']}{j_reason}")
        else:
            # Fallback only when factory.verify RPC failed/unavailable: run manual BEFORE -> sleep -> AFTER snapshot audit.
            before_snaps: list[tuple[dict[str, Any], int, int, int, dict[str, Any], dict[str, Any]]] = []
            for m in machines_spec:
                wx = gx + int(m["dx"])
                wy = gy + int(m["dy"])
                wz = gz + int(m["dz"])
                b_snap, b_block = take_machine_snapshot(client, wx, wy, wz)
                before_snaps.append((m, wx, wy, wz, b_snap, b_block))
            if eff_settle_s > 0:
                time.sleep(eff_settle_s)
            for m, wx, wy, wz, b_snap, b_block in before_snaps:
                a_snap, a_block = take_machine_snapshot(client, wx, wy, wz)
                py_eval = evaluate_machine_proof(m, b_snap, a_snap, b_block, a_block)
                final_ok = bool(py_eval["passed"])
                machine_rec = {
                    "label": m.get("label", ""),
                    "pos": [wx, wy, wz],
                    "proof_type": m.get("proof_type", ""),
                    "nbt_path": m.get("nbt_path", ""),
                    "note": m.get("note", ""),
                    "blockstate_check": m.get("blockstate_check"),
                    "allow_equilibrated_min": m.get("allow_equilibrated_min"),
                    "python_eval": py_eval,
                    "java_factory_verify": {"called": False, "error": fv_error or "snapshot_mismatch"},
                    "passed": final_ok,
                    "status": py_eval["status"] if final_ok else "FAIL",
                }
                rec["machines"].append(machine_rec)
                if not final_ok:
                    rec["reasons"].append(f"Machine FAIL [{m.get('label', '')}]: {py_eval['reason']}")

    # 5. GUI targets: floor-safe unobstructed approach + block.interact + ui.inspect + screenshot + ui.close.
    gui_dir = out_dir / "gui"
    for g in entry.get("gui_targets", []):
        tx_g = gx + int(g["dx"])
        ty_g = gy + int(g["dy"])
        tz_g = gz + int(g["dz"])
        label = g.get("label", f"gui_{tx_g}_{ty_g}_{tz_g}")
        expected = list(g.get("expected_screen") or [])
        faces = list(g.get("approach_faces") or ["+Z", "-Z", "+X", "-X", "+Y"])
        candidates = compute_safe_gui_viewpoints(tx_g, ty_g, tz_g, faces, floor_y=floor_y)

        chosen = None
        for cand in candidates:
            if all(is_block_passable(query_block_at(client, bx, by, bz)) for bx, by, bz in cand["check_blocks"]):
                chosen = cand
                break
        if chosen is None and candidates:
            chosen = candidates[0]

        if chosen is not None:
            fx_p, fy_p, fz_p = chosen["feet"]
            run_world_command(
                client,
                f"tp @s {fx_p} {fy_p} {fz_p} {chosen['yaw']} {chosen['pitch']}",
                wait_ticks=3,
            )
            deadline_blk = time.monotonic() + 2.5
            while time.monotonic() < deadline_blk:
                if not _is_chunk_unloaded_block(query_block_at(client, tx_g, ty_g, tz_g)):
                    break
                time.sleep(0.25)

        g_rec: dict[str, Any] = {
            "label": label,
            "pos": [tx_g, ty_g, tz_g],
            "expected_screen": expected,
            "no_gui_block": bool(g.get("no_gui_block", False)),
            "assemble_clicks": int(g.get("assemble_clicks") or 1),
            "viewpoint": chosen,
            "interact": {},
            "ui_inspect": {},
            "screenshot": {},
            "closed_cleanly": False,
            "status": "FAIL",
            "passed": False,
            "reason": "",
        }
        try:
            close_ui_safely(client)
            if chosen is not None:
                fx_p, fy_p, fz_p = chosen["feet"]
                run_world_command(
                    client,
                    f"tp @s {fx_p} {fy_p} {fz_p} {chosen['yaw']} {chosen['pitch']}",
                    wait_ticks=3,
                )
                try:
                    _rpc_call(client, "aim.look_at", {
                        "x": chosen["hit"][0],
                        "y": chosen["hit"][1],
                        "z": chosen["hit"][2],
                        "instant": True,
                    })
                except Exception:
                    pass
                time.sleep(0.2)
            interact_params: dict[str, Any] = {
                "x": tx_g,
                "y": ty_g,
                "z": tz_g,
                "face": chosen["face"] if chosen else "south",
                "hand": "main",
                "waitScreenTicks": int(args.gui_wait_ticks),
            }
            if g.get("assemble_clicks"):
                interact_params["assembleClicks"] = int(g["assemble_clicks"])
            g_rec["interact"] = _rpc_call(client, "block.interact", interact_params)
            time.sleep(0.3)
            ui_snap = _rpc_call(client, "ui.inspect", {"includeTooltips": False})
            g_rec["ui_inspect"] = {
                "open": bool(ui_snap.get("open", False)),
                "screenClass": ui_snap.get("screenClass", ""),
                "menuClass": ui_snap.get("menuClass", ""),
                "title": ui_snap.get("title", ""),
                "widgetCount": len(ui_snap.get("widgets") or []),
                "slotCount": len(ui_snap.get("slots") or []),
            }
            matched_ok, match_detail = screen_matches_expected(ui_snap, expected)
            g_rec["matched_token"] = match_detail
            if ui_snap.get("open") and not args.skip_screenshots:
                g_png = gui_dir / f"{name}_{slugify(label)}.png"
                g_rec["screenshot"] = capture_screenshot(client, g_png)
            if matched_ok:
                g_rec["passed"] = True
                g_rec["status"] = "PASS"
                g_rec["reason"] = f"matched={match_detail}"
            else:
                g_rec["status"] = "FAIL"
                g_rec["reason"] = match_detail
                rec["reasons"].append(f"GUI FAIL [{label}]: {match_detail}")
        except Exception as exc:
            g_rec["status"] = "FAIL"
            g_rec["reason"] = str(exc)
            rec["reasons"].append(f"GUI exception [{label}]: {exc}")
        finally:
            g_rec["closed_cleanly"] = close_ui_safely(client)
            if not g_rec["closed_cleanly"]:
                g_rec["passed"] = False
                g_rec["status"] = "FAIL"
                rec["reasons"].append(f"GUI failed to close cleanly [{label}]")
        rec["gui_targets"].append(g_rec)

    # 6. Capture unobstructed elevated overview screenshot.
    close_ui_safely(client)
    if not args.skip_screenshots:
        ov_views = compute_overview_viewpoints(gx, gy, gz, sx, sy, sz)
        chosen_ov = ov_views[0]
        for v in ov_views:
            ex, ey, ez = v["eye"]
            if is_block_passable(query_block_at(client, math.floor(ex), math.floor(ey), math.floor(ez))):
                chosen_ov = v
                break
        try:
            _rpc_call(client, "input.hotbar", {"slot": 8})
        except Exception:
            pass
        try:
            fx_o, fy_o, fz_o = chosen_ov["feet"]
            run_world_command(
                client,
                f"tp @s {fx_o} {fy_o} {fz_o} {chosen_ov['yaw']} {chosen_ov['pitch']}",
                wait_ticks=6,
            )
            try:
                _rpc_call(client, "aim.look_at", {
                    "x": chosen_ov["target"][0],
                    "y": chosen_ov["target"][1],
                    "z": chosen_ov["target"][2],
                    "instant": True,
                })
            except Exception:
                pass
            # Verify player actually moved to overview viewpoint before capture (prevents stale frames).
            pos_deadline = time.monotonic() + 2.5
            while time.monotonic() < pos_deadline:
                try:
                    vit = _rpc_call(client, "player.vitals", {})
                    p_obj = vit.get("player") if isinstance(vit.get("player"), dict) else vit
                    pos_obj = p_obj.get("pos") or p_obj.get("position") or {}
                    px_v = float(pos_obj.get("x", 1e9))
                    pz_v = float(pos_obj.get("z", 1e9))
                    if math.hypot(px_v - fx_o, pz_v - fz_o) <= 0.5:
                        break
                except Exception:
                    break
                time.sleep(0.2)
            time.sleep(1.0)
            ov_path = out_dir / f"{name}.png"
            ov_res = capture_screenshot(client, ov_path)
            ov_res["viewpoint"] = chosen_ov
            rec["overview_screenshot"] = ov_res
            if not ov_res.get("ok"):
                rec["reasons"].append(f"Overview screenshot failed: {ov_res.get('error')}")
        except Exception as exc:
            rec["overview_screenshot"] = {"ok": False, "error": str(exc)}
            rec["reasons"].append(f"Overview screenshot exception: {exc}")
    else:
        rec["overview_screenshot"] = {"ok": True, "skipped": True}

    # 7. Collect new logs.recent ERROR/FATAL and errors.recent CrashShield deltas.
    all_new_logs = fetch_log_delta(client, log_cursor_start)
    rec["log_errors"] = [
        {
            "level": str(lg.get("level") or ""),
            "logger": str(lg.get("logger") or ""),
            "message": str(lg.get("message") or lg.get("msg") or lg.get("text") or ""),
        }
        for lg in all_new_logs
        if str(lg.get("level") or "").upper() in {"ERROR", "FATAL"}
    ]
    rec["log_errors_delta"] = rec["log_errors"]
    rec["log_errors_delta_count"] = len(rec["log_errors"])
    rec["crashshield_errors"] = fetch_error_delta(client, err_cursor_start)
    rec["errors_delta"] = rec["crashshield_errors"]
    rec["errors_delta_count"] = len(rec["crashshield_errors"])
    if rec["crashshield_errors"]:
        rec["reasons"].append(f"{len(rec['crashshield_errors'])} new CrashShield error(s)")

    rec["placement"] = {
        "ok": bool(rec["build"].get("ok", False))
        and not rec["build"].get("bad_log_lines")
        and bool(rec["verify_placed"].get("ok", False)),
        "method": rec["build"].get("method", ""),
        "matched": rec["verify_placed"].get("matched", 0),
        "total": rec["verify_placed"].get("total", 0),
        "match_ratio": rec["verify_placed"].get("match_ratio", 0.0),
        "verify_placed_ok": bool(rec["verify_placed"].get("ok", False)),
        "bad_log_lines": rec["build"].get("bad_log_lines", []),
        "verify_placed": rec["verify_placed"],
        "response": rec["build"].get("response", {}),
    }

    # Determine strict honest verdict.
    core_ok = (
        rec["forceload"].get("ok", False)
        and rec["placement"]["ok"]
        and all(c.get("ok", False) for c in rec["post_place_cmds"])
        and all(m.get("passed", False) for m in rec["machines"])
        and all(g.get("passed", False) for g in rec["gui_targets"])
        and rec["overview_screenshot"].get("ok", False)
        and not rec["crashshield_errors"]
    )
    if core_ok:
        if not machines_spec:
            rec["status"] = "PASS_PLACEMENT_ONLY"
            rec["machine_verification"] = "NO_MACHINE_SPECS_IN_MANIFEST"
        else:
            rec["status"] = "PASS"
            rec["machine_verification"] = "VERIFIED"
        rec["passed"] = True
    else:
        rec["status"] = "FAIL"
        rec["passed"] = False

    rec["finished_at"] = utc_now_iso()
    rec["duration_s"] = round(time.monotonic() - t0, 2)
    return rec


def build_report(
    started_at: str,
    t_start: float,
    records: list[dict[str, Any]],
    *,
    manifest_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    only_filter: Optional[list[str]] = None,
) -> dict[str, Any]:
    now_iso = utc_now_iso()
    passed = sum(1 for r in records if r["status"] == "PASS")
    passed_place_only = sum(1 for r in records if r["status"] == "PASS_PLACEMENT_ONLY")
    failed = sum(1 for r in records if r["status"] == "FAIL")
    machines_total = sum(len(r["machines"]) for r in records)
    machines_passed = sum(1 for r in records for m in r["machines"] if m["passed"])
    gui_total = sum(len(r["gui_targets"]) for r in records)
    gui_passed = sum(1 for r in records for g in r["gui_targets"] if g["passed"])
    gui_no_gui = sum(1 for r in records for g in r["gui_targets"] if g.get("no_gui_block"))
    err_total = sum(len(r["crashshield_errors"]) for r in records)
    log_err_total = sum(len(r["log_errors"]) for r in records)
    all_passed = bool(records) and failed == 0 and (machines_total == machines_passed) and (gui_total == gui_passed)
    by_district: dict[str, dict[str, int]] = {}
    for r in records:
        d = str(r.get("district", ""))
        b = by_district.setdefault(d, {"total": 0, "passed": 0, "passed_placement_only": 0, "failed": 0})
        b["total"] += 1
        if r["status"] == "PASS":
            b["passed"] += 1
        elif r["status"] == "PASS_PLACEMENT_ONLY":
            b["passed_placement_only"] += 1
        else:
            b["failed"] += 1
    summary = {
        "total": len(records),
        "passed": passed,
        "passed_placement_only": passed_place_only,
        "failed": failed,
        "machines_total": machines_total,
        "machines_passed": machines_passed,
        "machines_failed": machines_total - machines_passed,
        "guis_total": gui_total,
        "guis_passed": gui_passed,
        "guis_failed": gui_total - gui_passed,
        "guis_no_gui_block": gui_no_gui,
        "errors_delta_total": err_total,
        "log_errors_delta_total": log_err_total,
        "all_passed": all_passed,
        "by_district": by_district,
    }
    return {
        "schema_version": 2,
        "suite": "qa_factories_d1_d3",
        "districts": list(TARGET_DISTRICTS),
        "manifest_path": str(manifest_path or DEFAULT_MANIFEST),
        "out_dir": str(out_dir or DEFAULT_OUT_DIR),
        "only_filter": sorted(only_filter or []),
        "started_at": started_at,
        "updated_at": now_iso,
        "finished_at": now_iso,
        "duration_s": round(time.monotonic() - t_start, 2),
        "overall_status": "PASS" if all_passed else "FAIL",
        "summary": summary,
        "factories": records,
    }


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Strict live QA suite for D1, D1_COMM, D2, D3 factories (19 schematics).")
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    p.add_argument("--schematics-dir", type=Path, default=DEFAULT_SCHEMATICS_DIR)
    p.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    p.add_argument("--game-dir", type=str, default=None, help="Game dir containing .oalgomind-session.json")
    p.add_argument("--url", type=str, default=None, help="Optional direct HTTP base URL override")
    p.add_argument("--token", type=str, default=None, help="Optional bearer token override")
    p.add_argument("--only", action="append", default=[], help="Schematic name filter (repeatable or comma-separated)")
    p.add_argument("--settle-seconds", type=float, default=10.0, help="Wait between BEFORE and AFTER snapshots (default 10s)")
    p.add_argument("--gui-wait-ticks", type=int, default=20)
    p.add_argument("--verify-threshold", type=float, default=0.95, help="Minimum schematic.verify_placed match ratio")
    p.add_argument("--clear-first", action="store_true", help="Clear region before rebuilding schematic")
    p.add_argument("--skip-screenshots", action="store_true")
    p.add_argument("--list", action="store_true", help="List matched schematics offline and exit 0")
    return p.parse_args(argv)


def _create_client(args: argparse.Namespace) -> Any:
    from oalgomind_sdk import OalgoMindClient  # noqa: PLC0415

    if args.url:
        return OalgoMindClient(base_url=args.url, token=args.token or "")
    if args.game_dir:
        return OalgoMindClient.from_session(game_dir=args.game_dir)
    return OalgoMindClient.from_session()


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    only_names: set[str] = set()
    for raw in args.only:
        for item in raw.split(","):
            if item.strip():
                only_names.add(item.strip())

    floor_y, entries = load_d1_d3_manifest(
        args.manifest,
        only_names=only_names or None,
        strict_default_count=(args.manifest.resolve() == DEFAULT_MANIFEST.resolve()),
    )

    if args.list:
        for e in entries:
            print(
                f"{e['district']:8s} {e['name']:34s} "
                f"pos=({e['grid_x']},{floor_y},{e['grid_z']}) "
                f"machines={len(e.get('machines_to_verify', []))} "
                f"gui={len(e.get('gui_targets', []))}"
            )
        print(f"Total: {len(entries)} schematic(s)")
        return 0

    args.out_dir.mkdir(parents=True, exist_ok=True)
    report_path = args.out_dir / "report.json"

    started_at = utc_now_iso()
    t_start = time.monotonic()
    client = _create_client(args)

    # Confirm live health & ensure creative mode for safe flying/GUI interaction.
    health = client.health()
    if not isinstance(health, dict) or not health.get("ok", False):
        print(f"[FAIL] OalgoMind health check failed: {health}", file=sys.stderr)
        return 2

    try:
        run_world_command(client, "gamemode creative", wait_ticks=2)
    except Exception:
        pass

    records: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries, start=1):
        name = entry["name"]
        print(f"[{idx}/{len(entries)}] {entry['district']} {name} @ ({entry['grid_x']},{floor_y},{entry['grid_z']})", flush=True)
        rec = run_single_factory(client, entry, floor_y, args.schematics_dir, args.out_dir, args)
        records.append(rec)
        print(
            f"    -> {rec['status']} "
            f"verify={rec['verify_placed'].get('matched', 0)}/{rec['verify_placed'].get('total', 0)} "
            f"machines={sum(1 for m in rec['machines'] if m['passed'])}/{len(rec['machines'])} "
            f"gui={sum(1 for g in rec['gui_targets'] if g['passed'])}/{len(rec['gui_targets'])} "
            f"errs={len(rec['log_errors'])}/{len(rec['crashshield_errors'])} "
            f"({rec['duration_s']}s)",
            flush=True,
        )
        if rec["reasons"]:
            for r in rec["reasons"]:
                print(f"       ! {r}", flush=True)
        _atomic_write_json(
            report_path,
            build_report(started_at, t_start, records, manifest_path=args.manifest, out_dir=args.out_dir, only_filter=sorted(only_names)),
        )

    final_report = build_report(started_at, t_start, records, manifest_path=args.manifest, out_dir=args.out_dir, only_filter=sorted(only_names))
    _atomic_write_json(report_path, final_report)
    s = final_report["summary"]
    print(
        f"DONE D1-D3: PASS={s['passed']} "
        f"PLACE_ONLY={s['passed_placement_only']} "
        f"FAIL={s['failed']} "
        f"machines={s['machines_passed']}/{s['machines_total']} "
        f"guis={s['guis_passed']}/{s['guis_total']} "
        f"report={report_path}",
        flush=True,
    )
    return 0 if s["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
