#!/usr/bin/env python3
"""Strict ZERO-FAKE-PASS live factory QA runner for Districts D9, D10, and D11.

Covers 8 schematics from schematics/manifest_part2.json inside ONE running
Minecraft 26.4 session (zero MC restarts) via oalgomind_sdk.OalgoMindClient:
  - D9  (Powah): d9_powah_nitro_reactor, d9_powah_thermo_furnator_solar,
                 d9_powah_energizing_setup
  - D10 (PneumaticCraft): d10_pnc_pressure_chamber, d10_pnc_compressors_charging,
                          d10_pnc_refinery_thermo
  - D11 (BigReactors/ExtremeReactors): d11_bigreactors_basic_reactor,
                                       d11_bigreactors_basic_turbine
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    from oalgomind_sdk import OalgoMindClient
except ImportError as exc:  # pragma: no cover - runtime guard
    raise SystemExit(
        f"Failed to import oalgomind_sdk.OalgoMindClient from {SCRIPT_DIR}: {exc}"
    ) from exc

TARGET_DISTRICTS = ("D9", "D10", "D11")
DEFAULT_MANIFEST = REPO_ROOT / "schematics" / "manifest_part2.json"
DEFAULT_OUT_DIR = REPO_ROOT / "qa_outputs" / "factories" / "d9_d11"

FACE_NORMALS: dict[str, tuple[float, float, float]] = {
    "+X": (1.0, 0.0, 0.0),
    "-X": (-1.0, 0.0, 0.0),
    "+Y": (0.0, 1.0, 0.0),
    "-Y": (0.0, -1.0, 0.0),
    "+Z": (0.0, 0.0, 1.0),
    "-Z": (0.0, 0.0, -1.0),
}

PLACEMENT_ERROR_PATTERNS = (
    re.compile(r"failed to load", re.IGNORECASE),
    re.compile(r"unknown template", re.IGNORECASE),
    re.compile(r"unknown structure", re.IGNORECASE),
    re.compile(r"unknown block", re.IGNORECASE),
    re.compile(r"unable to place", re.IGNORECASE),
    re.compile(r"cannot place", re.IGNORECASE),
    re.compile(r"serialization\s+errors", re.IGNORECASE),
    re.compile(r"expected\s+field\b.*\bbut\s+got", re.IGNORECASE),
    re.compile(r"invalid block", re.IGNORECASE),
    re.compile(r"no such", re.IGNORECASE),
    re.compile(r"\bfailed\b", re.IGNORECASE),
)

FATAL_LOG_PATTERN = re.compile(
    r"(exception|error\b|fatal\b|crash|nosuchmethod|classnotfound|nullpointer)",
    re.IGNORECASE,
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
NON_MACHINE_SCREENS = (
    "titlescreen",
    "pausescreen",
    "chatscreen",
    "deathscreen",
    "disconnectedscreen",
    "progressscreen",
    "levelloadingscreen",
)

COORD_TOKEN_RE = re.compile(r"\{([xyz])([+-]\d+)?\}")
BLOCKSTATE_SPEC_RE = re.compile(r"^([a-z0-9_.:-]+)(?:\[([^\]]*)\])?$", re.IGNORECASE)

ENERGY_KEYS = (
    "energy_stored_main_energy",
    "energy_stored",
    "storedEnergy",
    "energyStored",
    "ForgeEnergy",
    "energy",
    "Energy",
    "fe",
    "FE",
    "rf",
    "RF",
    "stored",
    "buffer",
    "Buffer",
)
SKIP_BRANCH_KEYS = frozenset({
    "before",
    "after",
    "expected",
    "min",
    "max",
    "capacity",
    "maxEnergy",
    "max_energy",
    "tank",
    "TankContent",
    "fluid",
    "fluids",
    "Fluid",
    "FluidTank",
})
AIR_KEYS = ("Air", "air", "baseAir", "airAmount", "air_amount")
PRESSURE_KEYS = ("Pressure", "pressure", "currentPressure", "current_pressure")
VOLUME_KEYS = ("Volume", "volume", "baseVolume")
HEAT_KEYS = (
    "heat",
    "Heat",
    "temperature",
    "Temperature",
    "fuelTemperature",
    "casingTemperature",
    "temp",
    "Temp",
)
FORMED_KEYS = (
    "assembled",
    "formed",
    "Formed",
    "isFormed",
    "Complete",
    "complete",
    "built",
    "isBuilt",
)
REACTOR_EXTRA_KEYS = (
    "active",
    "Active",
    "assembled",
    "formed",
    "fuelTemperature",
    "casingTemperature",
    "energyStored",
    "fuel",
    "Fuel",
    "carbon",
    "redstone",
    "heat",
    "rotorSpeed",
    "rpm",
    "steam",
    "steamStored",
    "coilsEngaged",
    "efficiency",
    "stacks",
    "Items",
)


def substitute_coords(cmd: str, ox: int, oy: int, oz: int) -> str:
    """Substitute {x}, {y}, {z}, {x+N}, {y-N}, etc. in manifest commands."""
    base = {"x": ox, "y": oy, "z": oz}

    def repl(match: re.Match[str]) -> str:
        axis = match.group(1)
        offset = int(match.group(2)) if match.group(2) else 0
        return str(base[axis] + offset)

    return COORD_TOKEN_RE.sub(repl, cmd).strip()


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return slug or "target"


def is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def safe_unwrap_rpc(resp: Any) -> tuple[bool, Any, str]:
    """Normalize RPC response dictionaries without masking errors."""
    if resp is None:
        return False, None, "null_response"
    if isinstance(resp, dict):
        if "error" in resp and resp["error"]:
            err = resp["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            return False, resp, msg
        if resp.get("ok") is False or resp.get("success") is False:
            msg = str(
                resp.get("message")
                or resp.get("reason")
                or resp.get("error")
                or "rpc_returned_false"
            )
            return False, resp, msg
        if "result" in resp and len(resp) <= 3 and ("jsonrpc" in resp or "id" in resp):
            return safe_unwrap_rpc(resp["result"])
    return True, resp, ""


def rpc_call(client: OalgoMindClient, method: str, params: dict[str, Any] | None = None) -> tuple[bool, Any, str]:
    try:
        raw = client.rpc(method, params or {})
    except Exception as exc:
        return False, None, f"{type(exc).__name__}: {exc}"
    return safe_unwrap_rpc(raw)


def run_mc_command(client: OalgoMindClient, cmd: str) -> tuple[bool, Any, str]:
    clean = cmd.strip()
    if clean.startswith("/"):
        clean = clean[1:]
    try:
        if hasattr(client, "world_command"):
            raw = client.world_command(clean)
            return safe_unwrap_rpc(raw)
    except Exception as exc:
        return False, None, f"{type(exc).__name__}: {exc}"
    return rpc_call(client, "world.command", {"command": clean, "cmd": clean})


def _extract_entries(payload: Any, list_keys: tuple[str, ...]) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in list_keys:
            val = payload.get(key)
            if isinstance(val, list):
                return val
    return []


def _entry_key(entry: Any) -> str:
    if isinstance(entry, dict):
        for id_key in ("seq", "id", "index"):
            if id_key in entry and entry[id_key] is not None:
                return f"{id_key}:{entry[id_key]}"
        return json.dumps(entry, sort_keys=True, ensure_ascii=True, default=str)
    return str(entry)


def _entry_text(entry: Any) -> str:
    if isinstance(entry, dict):
        parts = [
            str(entry.get("level", "")),
            str(entry.get("logger", "")),
            str(entry.get("message", entry.get("msg", entry.get("text", "")))),
        ]
        detail = entry.get("exception") or entry.get("stacktrace") or entry.get("error")
        if detail:
            parts.append(str(detail))
        joined = " ".join(p for p in parts if p).strip()
        return joined or json.dumps(entry, ensure_ascii=True, default=str)
    return str(entry)


def _entry_is_error_level(entry: Any) -> bool:
    if isinstance(entry, dict):
        lvl = str(entry.get("level", entry.get("severity", ""))).upper()
        if lvl in ("ERROR", "FATAL", "SEVERE"):
            return True
    txt = _entry_text(entry)
    return bool(FATAL_LOG_PATTERN.search(txt))


def fetch_logs_recent(client: OalgoMindClient, limit: int = 200) -> tuple[bool, list[Any], str]:
    try:
        if hasattr(client, "logs_recent"):
            raw = client.logs_recent(limit=limit)
            ok, data, err = safe_unwrap_rpc(raw)
            if ok:
                return True, _extract_entries(data, ("logs", "entries", "lines", "items")), ""
    except TypeError:
        try:
            raw = client.logs_recent()
            ok, data, err = safe_unwrap_rpc(raw)
            if ok:
                return True, _extract_entries(data, ("logs", "entries", "lines", "items")), ""
        except Exception as exc:
            return False, [], f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        return False, [], f"{type(exc).__name__}: {exc}"
    ok, data, err = rpc_call(client, "logs.recent", {"limit": limit})
    return ok, _extract_entries(data, ("logs", "entries", "lines", "items")), err


def fetch_errors_recent(client: OalgoMindClient, limit: int = 100) -> tuple[bool, list[Any], str]:
    try:
        if hasattr(client, "errors_recent"):
            raw = client.errors_recent()
            ok, data, err = safe_unwrap_rpc(raw)
            if ok:
                return True, _extract_entries(data, ("errors", "entries", "lines", "items")), ""
    except Exception as exc:
        return False, [], f"{type(exc).__name__}: {exc}"
    ok, data, err = rpc_call(client, "errors.recent", {"limit": limit})
    return ok, _extract_entries(data, ("errors", "entries", "lines", "items")), err


def compute_delta(before: list[Any], after: list[Any]) -> list[Any]:
    seen_keys = {_entry_key(e) for e in before}
    # If entries have monotonically increasing seq/id keys, filter strictly unseen.
    has_seq = all(
        isinstance(e, dict) and ("seq" in e or "id" in e) for e in (before[-1:] + after[-1:])
    ) and (before or after)
    if has_seq:
        return [e for e in after if _entry_key(e) not in seen_keys]
    # Otherwise align longest overlap suffix(before) == prefix(after).
    b_keys = [_entry_key(e) for e in before]
    a_keys = [_entry_key(e) for e in after]
    max_ov = min(len(b_keys), len(a_keys))
    for ov in range(max_ov, 0, -1):
        if b_keys[-ov:] == a_keys[:ov]:
            return after[ov:]
    return [e for e in after if _entry_key(e) not in seen_keys]


def _parse_snbt_number(raw: str) -> int | float | None:
    m = re.match(r"^(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)[bBsSlLfFdD]?$", raw.strip())
    if not m:
        return None
    s = m.group(1)
    try:
        if "." in s or "e" in s or "E" in s:
            return float(s)
        return int(s)
    except ValueError:
        return None


def _find_numeric_in_obj(obj: Any, keys: tuple[str, ...], depth: int = 0) -> tuple[str | None, float | None]:
    """Search dicts (and embedded SNBT strings) recursively in key-priority order."""
    if depth > 7 or obj is None:
        return None, None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj:
                val = obj[k]
                if is_real_number(val):
                    return k, float(val)
                if isinstance(val, str):
                    num = _parse_snbt_number(val)
                    if num is not None and math.isfinite(float(num)):
                        return k, float(num)
                if isinstance(val, dict):
                    sub_k, sub_v = _find_numeric_in_obj(val, ("stored", "energy", "amount", "Air", "air", "pressure", "Pressure", "value"), depth + 1)
                    if sub_v is not None:
                        return f"{k}.{sub_k}", sub_v
        for k, val in obj.items():
            if isinstance(val, (dict, list, str)):
                if k in SKIP_BRANCH_KEYS:
                    continue
                if isinstance(val, str) and "{" not in val:
                    continue
                sub_k, sub_v = _find_numeric_in_obj(val, keys, depth + 1)
                if sub_v is not None:
                    return f"{k}.{sub_k}", sub_v
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            sub_k, sub_v = _find_numeric_in_obj(item, keys, depth + 1)
            if sub_v is not None:
                return f"[{idx}].{sub_k}", sub_v
    elif isinstance(obj, str) and ("{" in obj or ":" in obj):
        for k in keys:
            # Match SNBT key:12345L or key:4.5f or "key": 123
            m = re.search(
                rf'(?:"?{re.escape(k)}"?)\s*:\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)[bBsSlLfFdD]?\b',
                obj,
            )
            if m:
                val = float(m.group(1))
                if math.isfinite(val):
                    return f"snbt.{k}", val
    return None, None


def _find_bool_in_obj(obj: Any, keys: tuple[str, ...], depth: int = 0) -> tuple[str | None, bool | None]:
    if depth > 7 or obj is None:
        return None, None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj:
                val = obj[k]
                if isinstance(val, bool):
                    return k, val
                if isinstance(val, (int, float)) and val in (0, 1):
                    return k, bool(val)
                if isinstance(val, str):
                    low = val.strip().lower()
                    if low in ("true", "1b", "1"):
                        return k, True
                    if low in ("false", "0b", "0"):
                        return k, False
        for k, val in obj.items():
            if isinstance(val, (dict, str)):
                if isinstance(val, str) and "{" not in val:
                    continue
                sub_k, sub_v = _find_bool_in_obj(val, keys, depth + 1)
                if sub_v is not None:
                    return f"{k}.{sub_k}", sub_v
    elif isinstance(obj, str) and (":" in obj or "[" in obj):
        for k in keys:
            m = re.search(rf'\b{re.escape(k)}\s*[:=]\s*(true|false|1b|0b)\b', obj, re.IGNORECASE)
            if m:
                low = m.group(1).lower()
                return f"snbt.{k}", low in ("true", "1b")
    return None, None


def _extract_energy(snap: Any) -> tuple[str | None, float | None]:
    if not isinstance(snap, dict):
        return None, None
    caps = snap.get("capabilities")
    if isinstance(caps, dict):
        energy_cap = caps.get("energy") or caps.get("energyStorage") or caps.get("fe")
        if energy_cap is not None:
            k, v = _find_numeric_in_obj(energy_cap, ("stored", "energy", "amount", "Energy", "fe", "value"))
            if v is not None:
                return f"capabilities.energy.{k}", v
        for ck in ("energyStored", "storedEnergy", "energy", "fe"):
            if ck in caps and is_real_number(caps[ck]):
                return f"capabilities.{ck}", float(caps[ck])
    # Direct top-level energy summary if provided by factory.snapshot
    for tk in ("energy", "energyStored", "storedEnergy"):
        if tk in snap:
            val = snap[tk]
            if is_real_number(val):
                return tk, float(val)
            if isinstance(val, dict):
                k, v = _find_numeric_in_obj(val, ("stored", "energy", "amount", "Energy", "fe", "value"))
                if v is not None:
                    return f"{tk}.{k}", v
    return _find_numeric_in_obj(snap, ENERGY_KEYS)


def _extract_pressure(snap: Any) -> dict[str, Any]:
    """Return separate air (mL) and pressure (bar) readings without mixing units."""
    out: dict[str, Any] = {
        "air": None,
        "air_key": None,
        "pressure": None,
        "pressure_key": None,
        "volume": None,
    }
    if snap is None:
        return out
    ak, av = _find_numeric_in_obj(snap, AIR_KEYS)
    pk, pv = _find_numeric_in_obj(snap, PRESSURE_KEYS)
    vk, vv = _find_numeric_in_obj(snap, VOLUME_KEYS)
    if av is not None:
        out["air"] = av
        out["air_key"] = ak
    if pv is not None:
        out["pressure"] = pv
        out["pressure_key"] = pk
    if vv is not None and vv > 0:
        out["volume"] = vv
    return out


def _extract_block_id_and_state(snap: Any) -> tuple[str, str]:
    block_id = ""
    block_state = ""
    if isinstance(snap, dict):
        for k in ("blockId", "block_id", "block", "id", "name"):
            v = snap.get(k)
            if isinstance(v, str) and v:
                if "[" in v:
                    block_state = v
                    block_id = v.split("[", 1)[0]
                else:
                    block_id = v
                break
        for k in ("blockState", "block_state", "state", "stateString"):
            v = snap.get(k)
            if isinstance(v, str) and v:
                block_state = v
                if not block_id:
                    block_id = v.split("[", 1)[0]
                break
        props = snap.get("properties")
        if block_id and "[" not in block_state and isinstance(props, dict) and props:
            pstr = ",".join(f"{pk}={str(pv).lower() if isinstance(pv, bool) else pv}" for pk, pv in sorted(props.items()))
            block_state = f"{block_id}[{pstr}]"
    return block_id, block_state


def _extract_extra_telemetry(snap: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(snap, dict):
        return out
    bid, bstate = _extract_block_id_and_state(snap)
    if bid:
        out["block_id"] = bid
    if bstate:
        out["block_state"] = bstate
    for key in HEAT_KEYS:
        k, v = _find_numeric_in_obj(snap, (key,))
        if v is not None:
            out[f"heat:{k}"] = v
            break
    fk, fv = _find_bool_in_obj(snap, FORMED_KEYS)
    if fv is not None:
        out[f"formed:{fk}"] = fv
    ek, ev = _extract_energy(snap)
    if ev is not None:
        out[f"energy:{ek}"] = ev
    pres = _extract_pressure(snap)
    if pres["air"] is not None:
        out[f"air:{pres['air_key']}"] = pres["air"]
    if pres["pressure"] is not None:
        out[f"pressure:{pres['pressure_key']}"] = pres["pressure"]
    if pres["volume"] is not None:
        out["volume"] = pres["volume"]
    mb = snap.get("multiblock")
    if isinstance(mb, dict):
        for mk in (
            "provider", "assembled", "active", "fuelAmount", "wasteAmount",
            "fuelHeat", "reactorHeat", "rotorSpeedRpm", "coilsEngaged",
            "energyPerTick", "rotorEfficiency", "energyStored",
        ):
            if mk in mb:
                out[f"mb.{mk}"] = mb[mk]
    # Grab raw key subset if present in NBT dict
    nbt = snap.get("nbt") if isinstance(snap.get("nbt"), dict) else None
    if nbt:
        for k in REACTOR_EXTRA_KEYS:
            if k in nbt:
                val = nbt[k]
                if is_real_number(val) or isinstance(val, (bool, str)):
                    out[f"nbt.{k}"] = val
                elif isinstance(val, list):
                    out[f"nbt.{k}_count"] = len(val)
    return out


def take_factory_snapshot(client: OalgoMindClient, x: int, y: int, z: int) -> dict[str, Any]:
    """Capture combined NBT + Transfer API snapshot at (x, y, z)."""
    merged: dict[str, Any] = {"pos": [x, y, z], "ok": False, "sources": []}
    ok, data, err = rpc_call(client, "factory.snapshot", {"x": x, "y": y, "z": z})
    if ok and isinstance(data, dict):
        merged.update(data)
        merged["ok"] = True
        merged["sources"].append("factory.snapshot")
    else:
        merged["factory_snapshot_error"] = err

    # Always enrich with raw block entity & capabilities if missing or snapshot failed
    if not merged["ok"] or "nbt" not in merged:
        for be_method in ("spatial.block_entity", "world.block_entity", "block.entity"):
            ok_be, be_data, _ = rpc_call(client, be_method, {"x": x, "y": y, "z": z})
            if ok_be and isinstance(be_data, dict):
                if "nbt" not in merged:
                    merged["nbt"] = be_data.get("nbt", be_data)
                for k in ("blockId", "block_id", "blockState", "block_state", "id", "properties"):
                    if k in be_data and k not in merged:
                        merged[k] = be_data[k]
                merged["ok"] = True
                merged["sources"].append(be_method)
                break
    if not merged["ok"] or "capabilities" not in merged:
        for cap_method in ("spatial.capabilities", "world.capabilities", "block.capabilities"):
            ok_c, cap_data, _ = rpc_call(client, cap_method, {"x": x, "y": y, "z": z})
            if ok_c and isinstance(cap_data, dict):
                merged["capabilities"] = cap_data
                merged["ok"] = True
                merged["sources"].append(cap_method)
                break
    return merged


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


def _entry_logger(entry: Any) -> str:
    if isinstance(entry, dict):
        return str(entry.get("logger") or entry.get("source") or "")
    return ""


def _entry_level(entry: Any) -> str:
    if isinstance(entry, dict):
        return str(entry.get("level") or entry.get("severity") or "").upper()
    return ""


def _is_attributed_log(entry: Any, active_mods: set[str]) -> bool:
    if _entry_level(entry) in ("ERROR", "FATAL", "SEVERE"):
        return True
    lg = _entry_logger(entry).lower().strip()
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


def _compute_mc_yaw_pitch(
    eye_x: float, eye_y: float, eye_z: float,
    tx: float, ty: float, tz: float,
) -> tuple[float, float]:
    dx, dy, dz = tx - eye_x, ty - eye_y, tz - eye_z
    horiz = math.hypot(dx, dz)
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = max(-90.0, min(90.0, math.degrees(-math.atan2(dy, max(horiz, 1e-6)))))
    return round(yaw, 2), round(pitch, 2)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


_D9_REACTOR_POST_PLACE_CMDS: list[str] = [
    'data merge block {x+5} {y+0} {z+2} {tank:{stacks:[{id:"minecraft:lava",amount:4000}]}}',
    # Clear existing ReactorPartBlockEntity to air first so MC 26.4 invokes newBlockEntity()
    # for core=true -> ReactorBlockEntity instead of reusing ReactorPartBlockEntity (#1269).
    "setblock {x+2} {y+0} {z+2} minecraft:air replace",
    'setblock {x+2} {y+0} {z+2} powah:reactor_nitro[core=true]{built:1b,fuel_ticks:400.0d,fuel_max_ticks:1000.0d,carbon_ticks:100.0d,carbon_max_ticks:200.0d,redstone_ticks:100.0d,redstone_max_ticks:200.0d,running:1b,tank:{stacks:[{id:"minecraft:water",amount:1000}]}} replace',
    "data merge block {x+1} {y+0} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+0} {z+2} {built:1b,extractor:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+0} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+1} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+1} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+1} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+2} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+2} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+2} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+3} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+3} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+1} {y+3} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+0} {z+1} {built:1b,extractor:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+0} {z+3} {built:1b,extractor:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+1} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+1} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+1} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+2} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+2} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+2} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+3} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+3} {z+2} {built:1b,extractor:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+2} {y+3} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+0} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+0} {z+2} {built:1b,extractor:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+0} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+1} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+1} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+1} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+2} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+2} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+2} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+3} {z+1} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+3} {z+2} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
    "data merge block {x+3} {y+3} {z+3} {built:1b,core_pos:{x:{x+2},y:{y+0},z:{z+2}}}",
]


def _apply_d9_d11_runtime_overrides(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    name = out.get("name", "")
    if name == "d9_powah_nitro_reactor":
        # D9-RC1/RC2: clamp Magmator lava tank to real 4000 mB capacity (not 40000!) and
        # form all 36 Powah Reactor blocks (core=true + 35 built parts + 5 extractors).
        out["post_place_cmds"] = list(_D9_REACTOR_POST_PLACE_CMDS)
    elif name == "d10_pnc_compressors_charging":
        # D10-FIX-1: .nbt already has facing=north sealed to charging_station + security_upgrade + wrench in manifest.
        pass
    elif name == "d10_pnc_refinery_thermo":
        # Match actual PNC MC 26.4 screen class names strictly.
        gts = []
        for g in out.get("gui_targets") or []:
            gc = dict(g)
            exp = list(gc.get("expected_screen") or [])
            exp = ["RefineryControllerScreen" if x == "RefineryScreen" else x for x in exp]
            exp = ["ThermoPlantScreen" if x == "ThermopneumaticProcessingPlantScreen" else x for x in exp]
            gc["expected_screen"] = exp
            gts.append(gc)
        out["gui_targets"] = gts
    elif name in ("d11_bigreactors_basic_reactor", "d11_bigreactors_basic_turbine"):
        # D11-RC1: ExtremeReactors MC 26.4 controller blocks have NO 'assembled' blockstate property.
        # Strip '[assembled=true]' while STRICTLY requiring assembled==true via ZeroCore2 live API.
        mvs = []
        for m in out.get("machines_to_verify") or []:
            mc = dict(m)
            bsc = str(mc.get("blockstate_check") or "")
            if "[assembled=true]" in bsc:
                mc["blockstate_check"] = bsc.split("[", 1)[0]
            mvs.append(mc)
        out["machines_to_verify"] = mvs
    return out


def lookup_block_id_at(client: OalgoMindClient, x: int, y: int, z: int) -> str:
    """Best-effort live block ID query via spatial.block_at (fallback spatial.scan)."""
    ok_b, b_data, _ = rpc_call(client, "spatial.block_at", {"x": x, "y": y, "z": z})
    if ok_b and isinstance(b_data, dict) and b_data.get("code") != "CHUNK_UNLOADED":
        bid, _ = _extract_block_id_and_state(b_data)
        if bid and bid != "minecraft:void_air":
            return bid
    ok, data, _ = rpc_call(client, "spatial.scan", {"x": x, "y": y, "z": z, "rx": 0, "ry": 0, "rz": 0, "compact": False})
    if ok and isinstance(data, dict):
        blocks = data.get("blocks")
        palette = data.get("palette")
        if isinstance(blocks, list) and blocks:
            b0 = blocks[0]
            if isinstance(b0, dict):
                bid = b0.get("id") or b0.get("block") or b0.get("name")
                if isinstance(bid, str) and bid:
                    return bid
                pidx = b0.get("p")
                if isinstance(pidx, int) and isinstance(palette, list) and 0 <= pidx < len(palette):
                    return str(palette[pidx])
            elif isinstance(b0, int) and isinstance(palette, list) and 0 <= b0 < len(palette):
                return str(palette[b0])
        if isinstance(palette, list) and len(palette) == 1:
            return str(palette[0])
    return ""


def check_blockstate_exact(client: OalgoMindClient, x: int, y: int, z: int, spec: str, snap: dict[str, Any]) -> tuple[bool, str]:
    """Strictly verify a manifest blockstate_check (e.g. bigreactors:basic_reactorcontroller[assembled=true])."""
    m = BLOCKSTATE_SPEC_RE.match(spec.strip())
    if not m:
        return False, f"invalid_blockstate_spec:{spec}"
    expected_id = m.group(1)
    expected_props: dict[str, str] = {}
    if m.group(2):
        for pair in m.group(2).split(","):
            if "=" in pair:
                pk, pv = pair.split("=", 1)
                expected_props[pk.strip()] = pv.strip().lower()

    # Check live snapshot blockState/properties first
    bid, bstate = _extract_block_id_and_state(snap)
    if bid == expected_id:
        if not expected_props:
            return True, f"snapshot_matched:{bstate or bid}"
        props_map: dict[str, str] = {}
        pm = re.search(r"\[([^\]]*)\]", bstate)
        if pm:
            for pair in pm.group(1).split(","):
                if "=" in pair:
                    pk, pv = pair.split("=", 1)
                    props_map[pk.strip()] = pv.strip().lower()
        if isinstance(snap.get("properties"), dict):
            for pk, pv in snap["properties"].items():
                props_map[str(pk)] = str(pv).lower()
        if props_map and all(props_map.get(pk) == pv for pk, pv in expected_props.items()):
            return True, f"snapshot_matched:{bstate or props_map}"
        if props_map:
            return False, f"snapshot_mismatch:expected={spec},actual={bstate or props_map}"

    # Fallback: vanilla Minecraft /execute if block check
    ok_cmd, resp, err = run_mc_command(client, f"execute if block {x} {y} {z} {spec}")
    if ok_cmd:
        if isinstance(resp, dict):
            val = resp.get("result", resp.get("returnValue", resp.get("count")))
            msg = str(resp.get("message", resp.get("output", "")))
            if is_real_number(val):
                return (int(val) > 0), f"execute_if_block_result={int(val)}:{msg}"
            low = msg.lower()
            if "test passed" in low:
                return True, f"execute_if_block_passed:{msg}"
            if "test failed" in low:
                return False, f"execute_if_block_failed:{msg}"
        elif isinstance(resp, str):
            low = resp.lower()
            if "test passed" in low:
                return True, f"execute_if_block_passed:{resp}"
            if "test failed" in low:
                return False, f"execute_if_block_failed:{resp}"
    return False, f"blockstate_unverified:expected={spec},snap={bstate or bid},cmd_err={err}"


def evaluate_machine_strict(
    client: OalgoMindClient,
    spec: dict[str, Any],
    origin: tuple[int, int, int],
    before_snap: dict[str, Any],
    after_snap: dict[str, Any],
    factory_verify_raw: Any,
    factory_verify_ok: bool,
    factory_verify_err: str,
) -> dict[str, Any]:
    """Strict ZERO-FAKE-PASS evaluation for energy_delta, pressure, multiblock, etc."""
    ox, oy, oz = origin
    tx = ox + int(spec["dx"])
    ty = oy + int(spec["dy"])
    tz = oz + int(spec["dz"])
    proof_type = str(spec.get("proof_type", "")).strip().lower()
    eq_min_raw = spec.get("allow_equilibrated_min")
    eq_min = float(eq_min_raw) if is_real_number(eq_min_raw) else None
    blockstate_check = str(spec.get("blockstate_check", "")).strip()

    res: dict[str, Any] = {
        "label": spec.get("label", ""),
        "pos": [tx, ty, tz],
        "proof_type": proof_type,
        "allow_equilibrated_min": eq_min,
        "blockstate_check": blockstate_check or None,
        "status": "FAIL",
        "mode": None,
        "metric": None,
        "before_value": None,
        "after_value": None,
        "delta": None,
        "reason": "",
        "blockstate_ok": None,
        "blockstate_detail": None,
        "factory_verify_ok": factory_verify_ok,
        "factory_verify_err": factory_verify_err or None,
        "factory_verify_raw": factory_verify_raw,
        "before_telemetry": _extract_extra_telemetry(before_snap),
        "after_telemetry": _extract_extra_telemetry(after_snap),
    }

    if proof_type == "energy_delta":
        bk, bv = _extract_energy(before_snap)
        ak, av = _extract_energy(after_snap)
        res["metric"] = ak or bk or "energy"
        res["before_value"] = bv
        res["after_value"] = av
        if bv is not None and av is not None:
            res["delta"] = av - bv
            if av > 0 and av > bv:
                res["status"] = "PASS"
                res["mode"] = "positive_energy_delta"
                res["reason"] = f"energy increased {bv:.0f} -> {av:.0f} (+{av - bv:.0f})"
            elif eq_min is not None and bv >= eq_min and av >= eq_min and av > 0:
                res["status"] = "PASS"
                res["mode"] = "equilibrated_energy_verified"
                res["reason"] = f"energy equilibrated >= {eq_min:.0f} ({bv:.0f} -> {av:.0f})"
            else:
                res["reason"] = f"energy did not rise (before={bv:.0f}, after={av:.0f}, eq_min={eq_min})"
        elif factory_verify_ok and isinstance(factory_verify_raw, dict) and factory_verify_raw.get("passed") is True:
            # Accept Java factory.verify ONLY if it carries real numeric before/after proving positive delta
            vb, va = _extract_numeric_pair_from_verify(factory_verify_raw)
            if vb is not None and va is not None and va > 0 and va > vb:
                res["before_value"] = vb
                res["after_value"] = va
                res["delta"] = va - vb
                res["status"] = "PASS"
                res["mode"] = "factory_verify_positive_delta"
                res["reason"] = f"factory.verify proved energy delta {vb:.0f} -> {va:.0f}"
            else:
                res["reason"] = "missing_numeric_energy_telemetry"
        else:
            res["reason"] = f"missing_energy_telemetry (before={bv}, after={av}, verify_err={factory_verify_err})"

    elif proof_type == "pressure":
        bp = _extract_pressure(before_snap)
        ap = _extract_pressure(after_snap)
        # Prefer air (mL) for unit consistency with manifest allow_equilibrated_min
        if bp["air"] is not None or ap["air"] is not None:
            bv = bp["air"]
            av = ap["air"]
            res["metric"] = ap["air_key"] or bp["air_key"] or "air"
            res["before_value"] = bv
            res["after_value"] = av
            if bv is not None and av is not None:
                res["delta"] = av - bv
                if av > 0 and av > bv:
                    res["status"] = "PASS"
                    res["mode"] = "positive_pressure_delta"
                    res["reason"] = f"air increased {bv:.0f} -> {av:.0f} mL (+{av - bv:.0f})"
                elif eq_min is not None and bv >= eq_min and av >= eq_min and av > 0:
                    res["status"] = "PASS"
                    res["mode"] = "equilibrated_pressure_verified"
                    res["reason"] = f"air equilibrated >= {eq_min:.0f} mL ({bv:.0f} -> {av:.0f})"
                else:
                    res["reason"] = f"air did not rise or <= 0 (before={bv}, after={av}, eq_min={eq_min})"
            elif av is not None and av > 0 and eq_min is not None and av >= eq_min:
                res["reason"] = f"missing_before_air_telemetry (after={av})"
            else:
                res["reason"] = f"incomplete_air_telemetry (before={bv}, after={av})"
        elif bp["pressure"] is not None or ap["pressure"] is not None:
            bv = bp["pressure"]
            av = ap["pressure"]
            vol = ap["volume"] or bp["volume"]
            res["metric"] = ap["pressure_key"] or bp["pressure_key"] or "pressure"
            res["before_value"] = bv
            res["after_value"] = av
            if bv is not None and av is not None:
                res["delta"] = av - bv
                if av > 0.0 and av > bv:
                    res["status"] = "PASS"
                    res["mode"] = "positive_pressure_bar_delta"
                    res["reason"] = f"pressure increased {bv:.3f} -> {av:.3f} bar"
                elif (
                    eq_min is not None
                    and vol is not None
                    and (bv * vol) >= eq_min
                    and (av * vol) >= eq_min
                    and av > 0.0
                ):
                    res["status"] = "PASS"
                    res["mode"] = "equilibrated_pressure_bar_verified"
                    res["reason"] = f"pressure*volume equilibrated >= {eq_min:.0f} mL ({bv:.3f} -> {av:.3f} bar)"
                else:
                    res["reason"] = f"pressure did not rise or <= 0 (before={bv}, after={av}, vol={vol}, eq_min={eq_min})"
            else:
                res["reason"] = f"incomplete_pressure_telemetry (before={bv}, after={av})"
        else:
            # No air/pressure found in snapshots; check numeric pair from factory.verify
            vb, va = _extract_numeric_pair_from_verify(factory_verify_raw)
            if factory_verify_ok and vb is not None and va is not None and va > 0 and va > vb:
                res["metric"] = "factory_verify_pressure"
                res["before_value"] = vb
                res["after_value"] = va
                res["delta"] = va - vb
                res["status"] = "PASS"
                res["mode"] = "factory_verify_positive_pressure"
                res["reason"] = f"factory.verify proved pressure increase {vb} -> {va}"
            else:
                res["reason"] = f"missing_pressure_telemetry (verify_err={factory_verify_err})"

    elif proof_type == "multiblock":
        mb_root = after_snap.get("multiblock") if isinstance(after_snap.get("multiblock"), dict) else None
        zc_assembled: bool | None = None
        if mb_root is not None and isinstance(mb_root.get("assembled"), bool):
            zc_assembled = bool(mb_root["assembled"])
        fk, fv = _find_bool_in_obj(after_snap, FORMED_KEYS)
        if zc_assembled is not None:
            fk = "multiblock.assembled"
            fv = zc_assembled
        bs_ok = True
        bs_detail = "no_blockstate_check_specified"
        if blockstate_check:
            bs_ok, bs_detail = check_blockstate_exact(client, tx, ty, tz, blockstate_check, after_snap)
        res["blockstate_ok"] = bs_ok
        res["blockstate_detail"] = bs_detail
        res["metric"] = fk or "blockstate"
        res["after_value"] = fv

        fv_passed = _verify_entry_passed(factory_verify_raw) if factory_verify_ok else False
        # Strict ZERO-FAKE-PASS: if blockstate_check has no '[...]' properties (e.g. D11 controllers),
        # NEVER pass on block ID alone — require real assembled==true from ZeroCore2/NBT/factory.verify!
        has_bs_props = "[" in blockstate_check
        formed_flag_ok = fv is True
        if zc_assembled is False:
            res["reason"] = f"zerocore multiblock.assembled=false ({bs_detail})"
        elif blockstate_check and has_bs_props:
            if bs_ok and (fv is not False):
                res["status"] = "PASS"
                res["mode"] = "multiblock_blockstate_verified"
                res["reason"] = f"blockstate verified ({bs_detail}), nbt_formed={fv}, factory_verify={fv_passed}"
            else:
                res["reason"] = f"multiblock check failed ({bs_detail}, nbt_formed={fv}, factory_verify={fv_passed})"
        elif bs_ok and (formed_flag_ok or fv_passed):
            res["status"] = "PASS"
            res["mode"] = "multiblock_zerocore_or_nbt_verified"
            res["reason"] = f"multiblock formed={fv} ({fk}), factory_verify={fv_passed}, {bs_detail}"
        else:
            res["reason"] = f"multiblock not formed (formed={fv}, {bs_detail}, verify_err={factory_verify_err})"

    elif proof_type == "item_delta":
        def _extract_item_counts(snap: Any) -> tuple[int, dict[str, int]]:
            counts: dict[str, int] = {}
            if not isinstance(snap, dict):
                return 0, counts
            caps = snap.get("capabilities")
            if isinstance(caps, dict):
                ic = caps.get("items") or caps.get("item")
                if isinstance(ic, dict):
                    if isinstance(ic.get("byId"), dict):
                        for k, v in ic["byId"].items():
                            if is_real_number(v) and int(v) > 0:
                                counts[str(k)] = counts.get(str(k), 0) + int(v)
                    for lst_k in ("items", "slots", "stacks"):
                        if isinstance(ic.get(lst_k), list) and not counts:
                            for elem in ic[lst_k]:
                                if isinstance(elem, dict):
                                    iid = elem.get("id") or elem.get("item")
                                    cnt = elem.get("count", elem.get("Count", elem.get("amount")))
                                    if isinstance(iid, str) and ":" in iid and is_real_number(cnt) and int(cnt) > 0:
                                        counts[iid] = counts.get(iid, 0) + int(cnt)
            if not counts:
                nbt = snap.get("nbt")
                if isinstance(nbt, dict):
                    for lst_k in ("Items", "items", "stacks", "Stacks"):
                        if isinstance(nbt.get(lst_k), list):
                            for elem in nbt[lst_k]:
                                if isinstance(elem, dict):
                                    iid = elem.get("id") or elem.get("item")
                                    cnt = elem.get("count", elem.get("Count", elem.get("amount")))
                                    if isinstance(iid, str) and ":" in iid and is_real_number(cnt) and int(cnt) > 0:
                                        counts[iid] = counts.get(iid, 0) + int(cnt)
            return sum(counts.values()), counts

        expected_item = str(spec.get("expected_item") or "").strip()
        direction = str(spec.get("direction") or "increase").strip().lower()
        b_tot, b_map = _extract_item_counts(before_snap)
        a_tot, a_map = _extract_item_counts(after_snap)
        if expected_item:
            bv_i = b_map.get(expected_item, 0)
            av_i = a_map.get(expected_item, 0)
            ok_i = (av_i < bv_i) if direction == "drain" else (av_i > bv_i or (av_i > 0 and bv_i == 0))
            res["metric"] = expected_item
            res["before_value"] = bv_i
            res["after_value"] = av_i
            res["delta"] = av_i - bv_i
            if ok_i:
                res["status"] = "PASS"
                res["mode"] = "item_delta_verified"
                res["reason"] = f"{expected_item}: {bv_i} -> {av_i}"
            else:
                res["reason"] = f"{expected_item} did not change ({bv_i} -> {av_i}, after_map={a_map})"
        else:
            ok_i = (a_tot < b_tot) if direction == "drain" else (a_tot > b_tot)
            res["metric"] = "items_total"
            res["before_value"] = b_tot
            res["after_value"] = a_tot
            res["delta"] = a_tot - b_tot
            if ok_i:
                res["status"] = "PASS"
                res["mode"] = "item_delta_verified"
                res["reason"] = f"items total: {b_tot} -> {a_tot}"
            else:
                res["reason"] = f"items total did not change ({b_tot} -> {a_tot}, after_map={a_map})"

    else:
        res["reason"] = f"unsupported_proof_type:{proof_type}"

    # Enforce explicit blockstate_check even on non-multiblock checks if present
    if proof_type != "multiblock" and blockstate_check:
        bs_ok, bs_detail = check_blockstate_exact(client, tx, ty, tz, blockstate_check, after_snap)
        res["blockstate_ok"] = bs_ok
        res["blockstate_detail"] = bs_detail
        if not bs_ok:
            res["status"] = "FAIL"
            res["reason"] = f"{res['reason']}; blockstate_failed={bs_detail}"

    return res


def _extract_numeric_pair_from_verify(verify_obj: Any) -> tuple[float | None, float | None]:
    if not isinstance(verify_obj, dict):
        return None, None
    b = verify_obj.get("beforeValue", verify_obj.get("before_value", verify_obj.get("before")))
    a = verify_obj.get("afterValue", verify_obj.get("after_value", verify_obj.get("after")))
    if is_real_number(b) and is_real_number(a):
        return float(b), float(a)
    if isinstance(verify_obj.get("results"), list) and len(verify_obj["results"]) == 1:
        return _extract_numeric_pair_from_verify(verify_obj["results"][0])
    return None, None


def _verify_entry_passed(verify_obj: Any) -> bool:
    if not isinstance(verify_obj, dict):
        return False
    if verify_obj.get("passed") is True or verify_obj.get("pass") is True:
        return True
    if str(verify_obj.get("status", "")).upper() == "PASS":
        return True
    if isinstance(verify_obj.get("results"), list) and verify_obj["results"]:
        return all(_verify_entry_passed(r) for r in verify_obj["results"])
    return False


def call_factory_verify(
    client: OalgoMindClient,
    spec: dict[str, Any],
    origin: tuple[int, int, int],
    before_snap: dict[str, Any],
    wait_ticks: int,
    allow_equilibrated: bool = False,
) -> tuple[bool, Any, str]:
    ox, oy, oz = origin
    chk: dict[str, Any] = {
        "label": spec.get("label", ""),
        "dx": int(spec["dx"]),
        "dy": int(spec["dy"]),
        "dz": int(spec["dz"]),
        "proof_type": spec.get("proof_type", ""),
        "nbt_path": spec.get("nbt_path", ""),
        "expected_item": spec.get("expected_item", ""),
        "direction": spec.get("direction", "increase"),
        "note": spec.get("note", ""),
    }
    if spec.get("blockstate_check"):
        chk["blockstate_check"] = spec["blockstate_check"]
    if spec.get("allow_equilibrated_min") is not None:
        chk["allow_equilibrated_min"] = float(spec["allow_equilibrated_min"])
    params = {
        "originX": ox,
        "originY": oy,
        "originZ": oz,
        "waitTicks": wait_ticks,
        "verifyGui": False,
        "includeSnapshots": True,
        "allowEquilibrated": allow_equilibrated or (spec.get("allow_equilibrated_min") is not None),
        "checks": [chk],
    }
    return rpc_call(client, "factory.verify", params)


def _stream_client_chunks(
    client: OalgoMindClient,
    ox: int,
    oy: int,
    oz: int,
    sx: int,
    sy: int,
    sz: int,
    probe: tuple[int, int, int],
    timeout_s: float = 3.0,
) -> str:
    px = ox + sx / 2.0
    py = max(float(oy), float(oy + max(sy, 2) + 2))
    pz = oz + sz + 4.0
    yaw, pitch = _compute_mc_yaw_pitch(px, py + 1.62, pz, probe[0] + 0.5, probe[1] + 0.5, probe[2] + 0.5)
    run_mc_command(client, f"tp @s {px:.2f} {py:.2f} {pz:.2f} {yaw:.2f} {pitch:.2f}")
    rpc_call(client, "aim.look_at", {"x": probe[0] + 0.5, "y": probe[1] + 0.5, "z": probe[2] + 0.5, "instant": True})
    deadline = time.monotonic() + timeout_s
    last = ""
    while time.monotonic() < deadline:
        last = lookup_block_id_at(client, probe[0], probe[1], probe[2])
        if last and last != "minecraft:void_air":
            return last
        time.sleep(0.25)
    return last


def place_schematic(
    client: OalgoMindClient,
    entry: dict[str, Any],
    manifest_dir: Path,
    floor_y: int,
    place_mode: str,
) -> dict[str, Any]:
    name = entry["name"]
    ox = int(entry["grid_x"])
    oy = floor_y
    oz = int(entry["grid_z"])
    nbt_path = (manifest_dir / "part2" / f"{name}.nbt").resolve()
    result: dict[str, Any] = {
        "name": name,
        "nbt_path": str(nbt_path),
        "nbt_exists": nbt_path.exists(),
        "method": None,
        "ok": False,
        "response": None,
        "verify_placed": None,
        "error": None,
    }
    if not nbt_path.exists():
        result["error"] = f"missing_nbt_file:{nbt_path}"
        return result

    # Try schematic.build first unless explicitly forced to template command
    if place_mode in ("auto", "schematic"):
        ok, resp, err = rpc_call(
            client,
            "schematic.build",
            {
                "path": str(nbt_path),
                "name": name,
                "x": ox,
                "y": oy,
                "z": oz,
                "originX": ox,
                "originY": oy,
                "originZ": oz,
                "mode": "test",
                "postPlaceCmds": [],
            },
        )
        if ok:
            # If async task id returned, wait for it
            if isinstance(resp, dict) and resp.get("taskId") and hasattr(client, "wait_task"):
                try:
                    t_resp = client.wait_task(resp["taskId"], timeout=45)
                    t_ok, t_data, t_err = safe_unwrap_rpc(t_resp)
                    resp = t_data
                    ok = t_ok
                    err = t_err
                except Exception as exc:
                    ok = False
                    err = f"wait_task_failed: {exc}"
            if ok:
                result["method"] = "schematic.build"
                result["ok"] = True
                result["response"] = resp
        else:
            result["schematic_build_error"] = err

    if not result["ok"] and place_mode in ("auto", "template"):
        ok_tpl, resp_tpl, err_tpl = run_mc_command(
            client, f"place template oalgolab:{name} {ox} {oy} {oz}"
        )
        result["response"] = resp_tpl
        if ok_tpl:
            result["method"] = "place_template"
            result["ok"] = True
        else:
            result["error"] = err_tpl or result.get("schematic_build_error") or "placement_failed"

    if not result["ok"] and not result["error"]:
        result["error"] = result.get("schematic_build_error") or "placement_failed"

    # Run schematic.verify_placed if supported
    ok_vp, vp_data, vp_err = rpc_call(
        client,
        "schematic.verify_placed",
        {
            "path": str(nbt_path),
            "name": name,
            "x": ox,
            "y": oy,
            "z": oz,
            "originX": ox,
            "originY": oy,
            "originZ": oz,
        },
    )
    if ok_vp and isinstance(vp_data, dict):
        result["verify_placed"] = vp_data
        matched = vp_data.get("matched", vp_data.get("matchedBlocks"))
        total = vp_data.get("total", vp_data.get("totalBlocks"))
        missing = vp_data.get("missingBlocks", vp_data.get("missing", []))
        if is_real_number(matched) and is_real_number(total) and int(total) > 0:
            if int(matched) < int(total) or (isinstance(missing, list) and len(missing) > 0):
                result["verify_placed_ok"] = False
            else:
                result["verify_placed_ok"] = True
    else:
        result["verify_placed_error"] = vp_err
    return result


def capture_png(client: OalgoMindClient, out_path: Path) -> dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    info: dict[str, Any] = {"path": str(out_path), "ok": False, "size_bytes": 0, "error": None}
    try:
        if hasattr(client, "screenshot"):
            raw = client.screenshot(path=str(out_path), fmt="png")
            if isinstance(raw, (bytes, bytearray)) and len(raw) > 0 and not out_path.exists():
                out_path.write_bytes(bytes(raw))
            elif isinstance(raw, dict):
                b64 = raw.get("base64") or raw.get("data") or raw.get("png")
                if isinstance(b64, str) and b64 and not out_path.exists():
                    out_path.write_bytes(base64.b64decode(b64))
    except Exception as exc:
        info["screenshot_method_error"] = f"{type(exc).__name__}: {exc}"

    if not out_path.exists() or out_path.stat().st_size < 1024:
        ok, data, err = rpc_call(client, "vision.capture", {"format": "png", "path": str(out_path)})
        if ok and isinstance(data, dict):
            b64 = data.get("base64") or data.get("data") or data.get("image")
            if isinstance(b64, str) and b64:
                out_path.write_bytes(base64.b64decode(b64))
        elif not ok:
            info["error"] = err or info.get("screenshot_method_error")

    if out_path.exists():
        raw_head = out_path.read_bytes()[:8]
        size = out_path.stat().st_size
        info["size_bytes"] = size
        if raw_head != b"\x89PNG\r\n\x1a\n":
            info["error"] = f"invalid_png_magic:{raw_head!r}"
        elif size >= 1024:
            info["ok"] = True
            info["error"] = None
        else:
            info["error"] = f"png_too_small:{size}"
    elif not info["error"]:
        info["error"] = "png_not_written"
    return info


def capture_overview(
    client: OalgoMindClient,
    entry: dict[str, Any],
    floor_y: int,
    out_path: Path,
) -> dict[str, Any]:
    ox = int(entry["grid_x"])
    oy = floor_y
    oz = int(entry["grid_z"])
    sx, sy, sz = (int(v) for v in entry["size"])
    cx = ox + sx / 2.0
    cy = oy + sy / 2.0
    cz = oz + sz / 2.0
    span = max(sx, sz, 4)
    dist = max(6.5, span * 0.95)
    eye_y = oy + max(sy + 4.0, span * 0.52)
    feet_y = eye_y - 1.62
    # Show controller front (-Z side) for D11; show +Z front side for D9/D10
    z_sign = -1.0 if entry.get("district") == "D11" else 1.0
    cam_x = cx + dist * 0.65
    cam_z = cz + z_sign * dist * 0.85
    yaw, pitch = _compute_mc_yaw_pitch(cam_x, eye_y, cam_z, cx, cy, cz)

    run_mc_command(client, "gamemode creative @s")
    rpc_call(client, "input.hotbar", {"slot": 8})
    run_mc_command(client, f"tp @s {cam_x:.2f} {feet_y:.2f} {cam_z:.2f} {yaw:.2f} {pitch:.2f}")
    rpc_call(client, "aim.look_at", {"x": cx, "y": cy, "z": cz, "instant": True})
    time.sleep(0.85)
    return capture_png(client, out_path)


def close_ui_safely(client: OalgoMindClient) -> None:
    try:
        if hasattr(client, "ui_close"):
            client.ui_close()
            return
    except Exception:
        pass
    rpc_call(client, "ui.close", {})


def inspect_ui_safely(client: OalgoMindClient) -> tuple[bool, dict[str, Any], str]:
    try:
        if hasattr(client, "ui_inspect"):
            raw = client.ui_inspect()
            ok, data, err = safe_unwrap_rpc(raw)
            if ok and isinstance(data, dict):
                return True, data, ""
            return False, {}, err
    except Exception as exc:
        return False, {}, f"{type(exc).__name__}: {exc}"
    ok, data, err = rpc_call(client, "ui.inspect", {})
    return ok, data if isinstance(data, dict) else {}, err


def matches_expected_screen(ui_data: dict[str, Any], expected: list[str]) -> bool:
    if not ui_data.get("open"):
        return False
    sc_low = str(ui_data.get("screenClass", "")).lower()
    if any(bad in sc_low for bad in NON_MACHINE_SCREENS):
        return False
    if not expected:
        return True
    haystack = " ".join(
        str(ui_data.get(k, ""))
        for k in ("screenClass", "menuClass", "title", "screen")
    ).lower()
    tokens = [str(e) for e in expected if str(e).strip()]
    specific = [t for t in tokens if _is_specific_screen_token(t)]
    generic = [t for t in tokens if not _is_specific_screen_token(t)]
    if specific:
        if not any(t.lower() in haystack for t in specific):
            return False
        if generic and not any(g.lower() in haystack for g in generic):
            return False
        return True
    return any(tok.lower() in haystack for tok in generic)


def test_gui_target(
    client: OalgoMindClient,
    factory_name: str,
    target: dict[str, Any],
    origin: tuple[int, int, int],
    floor_y: int,
    out_dir: Path,
    no_screenshots: bool,
) -> dict[str, Any]:
    ox, oy, oz = origin
    tx = ox + int(target["dx"])
    ty = oy + int(target["dy"])
    tz = oz + int(target["dz"])
    label = str(target.get("label", ""))
    expected = [str(e) for e in target.get("expected_screen", [])]
    no_gui_block = bool(target.get("no_gui_block", False))
    assemble_clicks = int(target.get("assemble_clicks", 0))
    approach_faces = [str(f) for f in target.get("approach_faces", ["+Z", "-Z", "+X", "-X", "+Y"])]

    res: dict[str, Any] = {
        "label": label,
        "pos": [tx, ty, tz],
        "expected_screen": expected,
        "no_gui_block": no_gui_block,
        "status": "FAIL",
        "face_used": None,
        "screen_class": "",
        "menu_class": "",
        "title": "",
        "widget_count": 0,
        "slot_count": 0,
        "gui_png": None,
        "attempts": [],
        "reason": "",
    }

    if no_gui_block:
        # Do NOT right-click Energizing Orb (could pop out iron/gold ingots needed for recipe!)
        snap = take_factory_snapshot(client, tx, ty, tz)
        bid, bstate = _extract_block_id_and_state(snap)
        if not bid:
            bid = lookup_block_id_at(client, tx, ty, tz)
        is_air = not bid or bid.endswith(":air")
        ns_ok = (not expected) or any(tok.lower() in bid.lower() for tok in expected)
        if is_air and "energizing orb" in label.lower():
            orb_ok, orb_detail = check_blockstate_exact(client, tx, ty, tz, "powah:energizing_orb", snap)
            if orb_ok:
                bid = "powah:energizing_orb"
                is_air = False
                ns_ok = True
                res["blockstate_detail"] = orb_detail
        res["block_id"] = bid
        res["block_state"] = bstate
        res["extra_telemetry"] = _extract_extra_telemetry(snap)
        if not is_air and ns_ok:
            res["status"] = "PASS"
            res["reason"] = f"no_gui_block_present:{bid}"
        else:
            res["reason"] = f"no_gui_block_missing_or_mismatch:block={bid},expected={expected}"
        return res

    close_ui_safely(client)
    time.sleep(0.15)

    for face in approach_faces:
        nx, ny, nz = FACE_NORMALS.get(face, (0.0, 0.0, 1.0))
        stand_x = tx + 0.5 + nx * 1.9
        stand_z = tz + 0.5 + nz * 1.9
        eye_y = (ty + 2.1) if face == "+Y" else (ty + 0.25)
        feet_y = max(float(floor_y), eye_y - 1.62)
        yaw, pitch = _compute_mc_yaw_pitch(stand_x, feet_y + 1.62, stand_z, tx + 0.5, ty + 0.5, tz + 0.5)
        run_mc_command(client, f"tp @s {stand_x:.2f} {feet_y:.2f} {stand_z:.2f} {yaw:.2f} {pitch:.2f}")
        rpc_call(client, "aim.look_at", {"x": tx + 0.5, "y": ty + 0.5, "z": tz + 0.5, "instant": True})
        time.sleep(0.2)

        params: dict[str, Any] = {
            "x": tx,
            "y": ty,
            "z": tz,
            "face": face,
            "waitScreenTicks": 15,
            "waitTicks": 15,
            "expectScreen": True,
        }
        if assemble_clicks > 0:
            params["assembleClicks"] = assemble_clicks
            params["assemble_clicks"] = assemble_clicks

        # Always call block.interact RPC directly so assembleClicks is never dropped.
        ok_i, data_i, err_i = rpc_call(client, "block.interact", params)

        attempt: dict[str, Any] = {
            "face": face,
            "interact_ok": ok_i,
            "interact_err": err_i or None,
        }

        ui_data: dict[str, Any] = {}
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            ok_u, u_resp, u_err = inspect_ui_safely(client)
            attempt["ui_err"] = u_err or None
            if ok_u and u_resp:
                ui_data = u_resp
                if ui_data.get("open"):
                    break
            time.sleep(0.2)

        attempt["open"] = bool(ui_data.get("open"))
        attempt["screen_class"] = str(ui_data.get("screenClass", ""))
        attempt["menu_class"] = str(ui_data.get("menuClass", ""))
        attempt["title"] = str(ui_data.get("title", ""))
        res["attempts"].append(attempt)

        if ui_data.get("open"):
            res["face_used"] = face
            res["screen_class"] = str(ui_data.get("screenClass", ""))
            res["menu_class"] = str(ui_data.get("menuClass", ""))
            res["title"] = str(ui_data.get("title", ""))
            res["widget_count"] = len(ui_data.get("widgets", [])) if isinstance(ui_data.get("widgets"), list) else 0
            res["slot_count"] = len(ui_data.get("slots", [])) if isinstance(ui_data.get("slots"), list) else 0

            if not no_screenshots:
                gui_path = out_dir / f"{factory_name}__gui_{slugify(label)}.png"
                res["gui_png"] = capture_png(client, gui_path)

            close_ui_safely(client)
            time.sleep(0.15)

            if matches_expected_screen(ui_data, expected):
                res["status"] = "PASS"
                res["reason"] = f"screen_matched:{res['screen_class'] or res['menu_class']}"
                return res
            res["reason"] = (
                f"wrong_screen_opened:screen={res['screen_class']},menu={res['menu_class']},"
                f"title={res['title']},expected={expected}"
            )
            return res

    if not res["reason"]:
        res["reason"] = f"screen_did_not_open_across_faces:{approach_faces}"
    close_ui_safely(client)
    return res


def collect_extra_probes(client: OalgoMindClient, entry: dict[str, Any], origin: tuple[int, int, int]) -> list[dict[str, Any]]:
    """Collect mod-specific extra telemetry probes without fabricating passes."""
    ox, oy, oz = origin
    name = entry["name"]
    probes: list[dict[str, Any]] = []
    if name == "d9_powah_nitro_reactor":
        snap = take_factory_snapshot(client, ox + 2, oy + 1, oz + 1)
        probes.append({
            "label": "Powah Nitro Reactor controller probe",
            "pos": [ox + 2, oy + 1, oz + 1],
            "telemetry": _extract_extra_telemetry(snap),
        })
    elif name == "d9_powah_energizing_setup":
        snap = take_factory_snapshot(client, ox + 2, oy + 2, oz + 2)
        probes.append({
            "label": "Powah Energizing Orb probe",
            "pos": [ox + 2, oy + 2, oz + 2],
            "telemetry": _extract_extra_telemetry(snap),
        })
    elif name == "d11_bigreactors_basic_reactor":
        snap = take_factory_snapshot(client, ox + 2, oy + 1, oz + 1)
        probes.append({
            "label": "ExtremeReactors Basic Reactor controller probe",
            "pos": [ox + 2, oy + 1, oz + 1],
            "telemetry": _extract_extra_telemetry(snap),
        })
    elif name == "d11_bigreactors_basic_turbine":
        snap = take_factory_snapshot(client, ox + 2, oy + 1, oz + 2)
        probes.append({
            "label": "ExtremeReactors Basic Turbine controller probe",
            "pos": [ox + 2, oy + 1, oz + 2],
            "telemetry": _extract_extra_telemetry(snap),
        })
    return probes


def run_factory_qa(
    client: OalgoMindClient,
    entry: dict[str, Any],
    manifest_dir: Path,
    floor_y: int,
    out_dir: Path,
    settle_seconds: float,
    place_mode: str,
    no_screenshots: bool,
) -> dict[str, Any]:
    t0 = time.monotonic()
    name = entry["name"]
    ox = int(entry["grid_x"])
    oy = floor_y
    oz = int(entry["grid_z"])
    sx, sy, sz = (int(v) for v in entry["size"])
    origin = (ox, oy, oz)

    print(f"\n[{entry['district']}] === {name} @ ({ox}, {oy}, {oz}) size=({sx},{sy},{sz}) ===", flush=True)
    close_ui_safely(client)

    _, logs_before, _ = fetch_logs_recent(client, limit=250)
    _, errs_before, _ = fetch_errors_recent(client, limit=100)

    # 1. Forceload chunk area (padded by 1 chunk margin on each side)
    fx1, fz1 = ox - 16, oz - 16
    fx2, fz2 = ox + sx + 16, oz + sz + 16
    fl_ok, fl_resp, fl_err = run_mc_command(client, f"forceload add {fx1} {fz1} {fx2} {fz2}")
    time.sleep(0.25)

    # 2. Place schematic & check placement logs delta (foreign-mod WARN attribution D10-FIX-2)
    active_mods = _active_mod_tokens(str(entry.get("mod", "")))
    foreign_warns: list[dict[str, str]] = []
    _, place_logs_before, _ = fetch_logs_recent(client, limit=250)
    placement = place_schematic(client, entry, manifest_dir, floor_y, place_mode)
    time.sleep(0.25)
    _, place_logs_after, _ = fetch_logs_recent(client, limit=250)
    place_delta = compute_delta(place_logs_before, place_logs_after)
    placement_errors = []
    for e in place_delta:
        txt = _entry_text(e)
        if any(pat.search(txt) for pat in PLACEMENT_ERROR_PATTERNS):
            if _is_attributed_log(e, active_mods):
                placement_errors.append(txt)
            else:
                foreign_warns.append({"phase": "build", "level": _entry_level(e) or "WARN", "logger": _entry_logger(e), "message": txt[:300]})
    placement["placement_errors"] = placement_errors
    placement["bad_log_lines"] = placement_errors

    # Stream client chunks near the schematic so ClientLevel block_at never reads void_air.
    machines_probe = entry.get("machines_to_verify", [])
    guis_probe = entry.get("gui_targets", [])
    if guis_probe:
        probe_pos = (ox + int(guis_probe[0]["dx"]), oy + int(guis_probe[0]["dy"]), oz + int(guis_probe[0]["dz"]))
    elif machines_probe:
        probe_pos = (ox + int(machines_probe[0]["dx"]), oy + int(machines_probe[0]["dy"]), oz + int(machines_probe[0]["dz"]))
    else:
        probe_pos = (ox + sx // 2, oy, oz + sz // 2)
    _stream_client_chunks(client, ox, oy, oz, sx, sy, sz, probe_pos, timeout_s=3.0)

    # 3. Execute post_place_cmds with {x}/{y}/{z}/{x+N} substitution + serialization/log audit
    post_cmds_results: list[dict[str, Any]] = []
    for raw_cmd in entry.get("post_place_cmds", []):
        cmd = substitute_coords(str(raw_cmd), ox, oy, oz)
        _, cmd_logs_before, _ = fetch_logs_recent(client, limit=100)
        c_ok, c_resp, c_err = run_mc_command(client, cmd)
        time.sleep(0.15)
        _, cmd_logs_after, _ = fetch_logs_recent(client, limit=100)
        cmd_delta = compute_delta(cmd_logs_before, cmd_logs_after)
        cmd_bad: list[str] = []
        for e in cmd_delta:
            txt = _entry_text(e)
            if any(pat.search(txt) for pat in PLACEMENT_ERROR_PATTERNS):
                if _is_attributed_log(e, active_mods):
                    cmd_bad.append(txt)
                else:
                    foreign_warns.append({"phase": "post_place_cmds", "cmd": cmd, "level": _entry_level(e) or "WARN", "logger": _entry_logger(e), "message": txt[:300]})
        already_target = False
        # Vanilla /setblock returns result=0 ("Could not set the block") if block already matches.
        if (not c_ok or any("could not set the block" in b.lower() for b in cmd_bad)) and cmd.startswith("setblock "):
            parts = cmd.split()
            if len(parts) >= 5 and all(re.match(r"^-?\d+$", p) for p in parts[1:4]):
                sb_ok, sb_detail = check_blockstate_exact(
                    client, int(parts[1]), int(parts[2]), int(parts[3]), parts[4], {}
                )
                if sb_ok:
                    c_ok = True
                    already_target = True
                    c_err = ""
                    cmd_bad = [b for b in cmd_bad if "could not set the block" not in b.lower()]
                    c_resp = {"note": "already_target_block", "detail": sb_detail, "orig": c_resp}
        c_ok = c_ok and not cmd_bad
        post_cmds_results.append({
            "raw": raw_cmd,
            "cmd": cmd,
            "ok": c_ok,
            "already_target_block": already_target,
            "bad_logs": cmd_bad,
            "error": c_err or ("; ".join(cmd_bad) if cmd_bad else None),
            "response": c_resp,
        })

    # 4-6. Single-pass real-tick BEFORE -> wait -> AFTER via factory.verify (includeSnapshots=True),
    #      falling back to manual snapshot + sleep only when factory.verify fails.
    machines = entry.get("machines_to_verify", [])
    wait_ticks = max(20, int(round(settle_seconds * 20)))
    machine_results: list[dict[str, Any]] = []
    if machines:
        print(f"  running factory.verify ({wait_ticks} ticks / {settle_seconds:.1f}s) for {len(machines)} machine(s)...", flush=True)
        fv_checks = []
        for m in machines:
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
            fv_checks.append(cs)
        fv_ok, fv_resp, fv_err = rpc_call(
            client,
            "factory.verify",
            {
                "originX": ox,
                "originY": oy,
                "originZ": oz,
                "waitTicks": wait_ticks,
                "verifyGui": False,
                "includeSnapshots": True,
                "allowEquilibrated": any(m.get("allow_equilibrated_min") is not None for m in machines),
                "checks": fv_checks,
            },
        )
        fv_rows = fv_resp.get("checks", []) if (fv_ok and isinstance(fv_resp, dict) and isinstance(fv_resp.get("checks"), list)) else []
        if len(fv_rows) == len(machines):
            for m, row in zip(machines, fv_rows):
                b_snap = row.get("before") if isinstance(row.get("before"), dict) else {}
                a_snap = row.get("after") if isinstance(row.get("after"), dict) else {}
                m_res = evaluate_machine_strict(client, m, origin, b_snap, a_snap, row, True, "")
                m_res["passed"] = m_res["status"] == "PASS"
                machine_results.append(m_res)
                print(f"  [MACHINE {m_res['status']}] {m_res['label']}: {m_res['reason']}", flush=True)
        else:
            before_snaps = [take_factory_snapshot(client, ox + int(m["dx"]), oy + int(m["dy"]), oz + int(m["dz"])) for m in machines]
            if settle_seconds > 0:
                print(f"  factory.verify unavailable ({fv_err}); waiting {settle_seconds:.1f}s...", flush=True)
                time.sleep(settle_seconds)
            for m, b_snap in zip(machines, before_snaps):
                a_snap = take_factory_snapshot(client, ox + int(m["dx"]), oy + int(m["dy"]), oz + int(m["dz"]))
                m_res = evaluate_machine_strict(client, m, origin, b_snap, a_snap, fv_resp, False, fv_err)
                m_res["passed"] = m_res["status"] == "PASS"
                machine_results.append(m_res)
                print(f"  [MACHINE {m_res['status']}] {m_res['label']}: {m_res['reason']}", flush=True)

    # 7. Extra non-fake telemetry probes (reactor controller / energizing orb)
    extra_probes = collect_extra_probes(client, entry, origin)

    # 8. Open & inspect every gui_targets machine screen
    gui_results: list[dict[str, Any]] = []
    for gt in entry.get("gui_targets", []):
        g_res = test_gui_target(client, name, gt, origin, floor_y, out_dir, no_screenshots)
        g_res["passed"] = g_res["status"] == "PASS"
        g_res["screenshot"] = g_res.get("gui_png")
        gui_results.append(g_res)
        print(f"  [GUI {g_res['status']}] {g_res['label']}: {g_res['reason']}", flush=True)

    # 9. Capture elevated overview PNG
    overview_png = None
    if not no_screenshots:
        overview_png = capture_overview(client, entry, floor_y, out_dir / f"{name}.png")
        print(
            f"  [OVERVIEW {'OK' if overview_png['ok'] else 'FAIL'}] {overview_png['path']} ({overview_png['size_bytes']} B)",
            flush=True,
        )

    # 10. Collect log & errors.recent deltas
    _, logs_after, _ = fetch_logs_recent(client, limit=250)
    _, errs_after, _ = fetch_errors_recent(client, limit=100)
    log_errors_delta = [_entry_text(e) for e in compute_delta(logs_before, logs_after) if _entry_is_error_level(e)]
    errors_recent_delta = [_entry_text(e) for e in compute_delta(errs_before, errs_after)]

    # 11. Strict verdict aggregation
    failure_reasons: list[str] = []
    if not fl_ok:
        failure_reasons.append(f"forceload_failed:{fl_err}")
    if not placement["ok"]:
        failure_reasons.append(f"placement_failed:{placement.get('error')}")
    if placement.get("verify_placed_ok") is False:
        failure_reasons.append("schematic_verify_placed_mismatch")
    if placement_errors:
        failure_reasons.append(f"placement_log_errors:{len(placement_errors)}")
    failed_cmds = [c["cmd"] for c in post_cmds_results if not c["ok"]]
    if failed_cmds:
        failure_reasons.append(f"post_place_cmds_failed:{len(failed_cmds)}")
    for m_res in machine_results:
        if m_res["status"] != "PASS":
            failure_reasons.append(f"machine_fail:{m_res['label']}")
    for g_res in gui_results:
        if g_res["status"] != "PASS":
            failure_reasons.append(f"gui_fail:{g_res['label']}")
    if overview_png is not None and not overview_png["ok"]:
        failure_reasons.append(f"overview_png_fail:{overview_png.get('error')}")
    if errors_recent_delta:
        failure_reasons.append(f"errors_recent_delta:{len(errors_recent_delta)}")

    passed = not failure_reasons
    status = ("PASS" if machines else "PASS_PLACEMENT_ONLY") if passed else "FAIL"
    print(f"  => FACTORY {status} ({', '.join(failure_reasons) if failure_reasons else 'all checks green'})", flush=True)

    return {
        "name": name,
        "district": entry["district"],
        "mod": entry.get("mod", ""),
        "origin": [ox, oy, oz],
        "size": [sx, sy, sz],
        "status": status,
        "passed": passed,
        "reasons": failure_reasons,
        "failure_reasons": failure_reasons,
        "forceload": {"ok": fl_ok, "area": [fx1, fz1, fx2, fz2], "error": fl_err or None, "response": fl_resp},
        "placement": placement,
        "post_place_cmds": post_cmds_results,
        "post_place_right_clicks": [],
        "machines": machine_results,
        "gui_targets": gui_results,
        "extra_probes": extra_probes,
        "overview_screenshot": overview_png or {"ok": True, "skipped": True},
        "overview_png": overview_png,
        "foreign_mod_warns": foreign_warns,
        "log_errors_delta": log_errors_delta,
        "log_errors_delta_count": len(log_errors_delta),
        "errors_delta": errors_recent_delta,
        "errors_delta_count": len(errors_recent_delta),
        "errors_recent_delta": errors_recent_delta,
        "duration_s": round(time.monotonic() - t0, 3),
    }


def load_target_schematics(manifest_path: Path, only_filter: set[str]) -> tuple[int, list[dict[str, Any]]]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    floor_y = int(data.get("floor_y", -60))
    selected = [
        _apply_d9_d11_runtime_overrides(s) for s in data.get("schematics", [])
        if str(s.get("district", "")) in TARGET_DISTRICTS
    ]
    if only_filter:
        selected = [s for s in selected if s.get("name") in only_filter]
    return floor_y, selected


def _build_d9_d11_report(
    factory_reports: list[dict[str, Any]],
    started_at: str,
    t_start: float,
    manifest_path: Path,
    out_dir: Path,
    settle_seconds: float,
    only_filter: set[str],
) -> dict[str, Any]:
    now_s = datetime.now(timezone.utc).isoformat()
    machines_all = [m for f in factory_reports for m in f["machines"]]
    guis_all = [g for f in factory_reports for g in f["gui_targets"]]
    passed_cnt = sum(1 for f in factory_reports if f["status"] == "PASS")
    place_only_cnt = sum(1 for f in factory_reports if f["status"] == "PASS_PLACEMENT_ONLY")
    failed_cnt = sum(1 for f in factory_reports if f["status"] == "FAIL")
    by_district: dict[str, dict[str, int]] = {}
    for f in factory_reports:
        d = str(f.get("district", ""))
        b = by_district.setdefault(d, {"total": 0, "passed": 0, "passed_placement_only": 0, "failed": 0})
        b["total"] += 1
        if f["status"] == "PASS":
            b["passed"] += 1
        elif f["status"] == "PASS_PLACEMENT_ONLY":
            b["passed_placement_only"] += 1
        else:
            b["failed"] += 1
    all_passed = failed_cnt == 0 and len(factory_reports) > 0
    summary = {
        "total": len(factory_reports),
        "passed": passed_cnt,
        "passed_placement_only": place_only_cnt,
        "failed": failed_cnt,
        "machines_total": len(machines_all),
        "machines_passed": sum(1 for m in machines_all if m["status"] == "PASS"),
        "machines_failed": sum(1 for m in machines_all if m["status"] != "PASS"),
        "guis_total": len(guis_all),
        "guis_passed": sum(1 for g in guis_all if g["status"] == "PASS"),
        "guis_failed": sum(1 for g in guis_all if g["status"] != "PASS"),
        "guis_no_gui_block": sum(1 for g in guis_all if g.get("no_gui_block")),
        "errors_delta_total": sum(int(f.get("errors_delta_count", 0)) for f in factory_reports),
        "log_errors_delta_total": sum(int(f.get("log_errors_delta_count", 0)) for f in factory_reports),
        "by_district": by_district,
        "all_passed": all_passed,
    }
    return {
        "schema_version": 2,
        "suite": "qa_factories_d9_d11",
        "districts": list(TARGET_DISTRICTS),
        "started_at": started_at,
        "updated_at": now_s,
        "finished_at": now_s,
        "duration_s": round(time.monotonic() - t_start, 3),
        "manifest_path": str(manifest_path),
        "out_dir": str(out_dir),
        "settle_seconds": settle_seconds,
        "only_filter": sorted(only_filter),
        "overall_status": "PASS" if all_passed else "FAIL",
        "summary": summary,
        "factories": factory_reports,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Live ZERO-FAKE-PASS factory QA for D9-D11 (Powah, PNC, ExtremeReactors)")
    parser.add_argument("--only", action="append", default=[], help="Run only schematic(s) matching name (repeatable or comma-separated)")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="Path to schematics/manifest_part2.json")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for PNGs and report.json")
    parser.add_argument("--game-dir", type=str, default=None, help="Minecraft game dir containing .oalgomind-session.json")
    parser.add_argument("--settle-seconds", type=float, default=10.0, help="Wait window between BEFORE and AFTER snapshots")
    parser.add_argument("--place-mode", choices=("auto", "schematic", "template"), default="auto", help="Placement backend")
    parser.add_argument("--no-screenshots", action="store_true", help="Skip PNG captures")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    only_filter: set[str] = set()
    for item in args.only:
        for part in item.split(","):
            if part.strip():
                only_filter.add(part.strip())

    manifest_path = args.manifest.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    floor_y, schematics = load_target_schematics(manifest_path, only_filter)
    if not schematics:
        print(f"ERROR: No D9-D11 schematics matched in {manifest_path} (only={sorted(only_filter)})", file=sys.stderr)
        return 1

    print(f"Connecting to OalgoMind session (game_dir={args.game_dir or 'default'})...", flush=True)
    client = OalgoMindClient.from_session(game_dir=args.game_dir)
    h_ok, h_data, h_err = safe_unwrap_rpc(client.health())
    if not h_ok:
        print(f"ERROR: /health failed: {h_err} ({h_data})", file=sys.stderr)
        return 1

    started_at = datetime.now(timezone.utc).isoformat()
    t_start = time.monotonic()
    report_path = out_dir / "report.json"
    factory_reports: list[dict[str, Any]] = []
    for entry in schematics:
        rep = run_factory_qa(
            client=client,
            entry=entry,
            manifest_dir=manifest_path.parent,
            floor_y=floor_y,
            out_dir=out_dir,
            settle_seconds=args.settle_seconds,
            place_mode=args.place_mode,
            no_screenshots=args.no_screenshots,
        )
        factory_reports.append(rep)
        _atomic_write_json(
            report_path,
            _build_d9_d11_report(factory_reports, started_at, t_start, manifest_path, out_dir, args.settle_seconds, only_filter),
        )

    report = _build_d9_d11_report(factory_reports, started_at, t_start, manifest_path, out_dir, args.settle_seconds, only_filter)
    _atomic_write_json(report_path, report)
    summary = report["summary"]
    overall_status = report["overall_status"]

    print(
        f"\nD9-D11 QA COMPLETE: {overall_status} | "
        f"factories={summary['passed']}/{summary['total']} (place_only={summary['passed_placement_only']}) | "
        f"machines={summary['machines_passed']}/{summary['machines_total']} | "
        f"guis={summary['guis_passed']}/{summary['guis_total']} | "
        f"report={report_path}",
        flush=True,
    )
    return 0 if overall_status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
