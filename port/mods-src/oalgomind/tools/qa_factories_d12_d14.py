#!/usr/bin/env python3
"""Strict zero-fake-pass live factory QA runner for Districts D12, D13, and D14.

Covers all 11 schematics in Districts D12-D14 from schematics/manifest_part2.json:
  - D12: sfm, fluxnetworks/pipez, xnet/modularrouters/trashcans/waystones/chunkloaders (3)
  - D13: ironfurnaces/storage, botanypots, mysticalagriculture, productivebees/mobfarm/compact (4)
  - D14: computercraft, rftools/storage, draconic_evolution, avaritia/extended/tinkers (4)

Runs inside ONE already-running Minecraft 26.4 client session via oalgomind_sdk.OalgoMindClient
(zero MC restarts!). Writes elevated overview PNGs, GUI PNGs, and incremental report.json to
qa_outputs/factories/d12_d14/.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from oalgomind_sdk import OalgoMindClient  # noqa: E402

TARGET_DISTRICTS = ("D12", "D13", "D14")
EXPECTED_SCHEMATIC_COUNT = 11
DEFAULT_MANIFEST = REPO_ROOT / "schematics" / "manifest_part2.json"
DEFAULT_SCHEMATICS_DIR = REPO_ROOT / "schematics" / "part2"
DEFAULT_OUT_DIR = REPO_ROOT / "qa_outputs" / "factories" / "d12_d14"

FACE_TO_NORMAL: dict[str, tuple[int, int, int]] = {
    "+Z": (0, 0, 1),
    "-Z": (0, 0, -1),
    "+X": (1, 0, 0),
    "-X": (-1, 0, 0),
    "+Y": (0, 1, 0),
    "-Y": (0, -1, 0),
}

FACE_TO_MC: dict[str, str] = {
    "+Z": "south",
    "-Z": "north",
    "+X": "east",
    "-X": "west",
    "+Y": "up",
    "-Y": "down",
}

PLACEMENT_ERROR_RE = re.compile(
    r"(?:Failed to load|Failed to place|Unknown template|Unknown structure|Unknown block|"
    r"Couldn't load|Couldn't find|Unable to place|No such structure|Invalid syntax|"
    r"Serialization\s+errors|Expected\s+field\b.*\bbut\s+got|Could\s+not\s+set\s+the\s+block|"
    r"Expected whitespace|Unclosed quoted|Exception|NullPointerException|"
    r"ClassCastException|IllegalStateException|IllegalArgumentException)",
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
SETBLOCK_CMD_RE = re.compile(r"^\s*setblock\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(\S+)", re.IGNORECASE)

CMD_PLACEHOLDER_RE = re.compile(r"\{([xyz])([+-]\d+)?\}")

SNBT_BOOL_TRUE_RE = re.compile(
    r"\b(?:formed|assembled|isFormed|complete|valid|active|structureFormed|"
    r"multiblockFormed|coreFormed|built|isValid)\s*[:=]\s*(?:1b|true)\b",
    re.IGNORECASE,
)
SNBT_ENERGY_KEYS = (
    "Energy",
    "energy",
    "FE",
    "fe",
    "RF",
    "rf",
    "OP",
    "op",
    "stored",
    "Stored",
    "energyStored",
    "EnergyStored",
    "energy_stored",
    "buffer",
    "charge",
)
SNBT_FLUID_KEYS = ("amount", "Amount", "fluidAmount", "FluidAmount")
SNBT_PRESSURE_KEYS = ("air", "Air", "pressure", "Pressure")
SNBT_PROGRESS_KEYS = (
    "progress",
    "Progress",
    "timer",
    "Timer",
    "cookTime",
    "CookTime",
    "processTime",
    "ProcessTime",
    "work",
    "Work",
)
MULTIBLOCK_TRUE_KEYS = (
    "formed",
    "Formed",
    "assembled",
    "Assembled",
    "isFormed",
    "Complete",
    "complete",
    "valid",
    "Valid",
    "active",
    "Active",
    "structureFormed",
    "multiblockFormed",
    "coreFormed",
    "built",
    "isValid",
    "mboFormed",
    "formedStructure",
)


@dataclass
class RpcResult:
    ok: bool
    data: Any
    error: str = ""
    method_missing: bool = False


def safe_print(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "utf-8"
        print(msg.encode(enc, errors="replace").decode(enc, errors="replace"), flush=True)


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "target"


def substitute_coords(cmd: str, origin_x: int, origin_y: int, origin_z: int) -> str:
    """Substitute {x}, {y}, {z}, {x+N}, {x-N} while preserving SNBT escapes verbatim."""
    base = {"x": origin_x, "y": origin_y, "z": origin_z}

    def repl(match: re.Match[str]) -> str:
        axis = match.group(1)
        offset = int(match.group(2)) if match.group(2) else 0
        return str(base[axis] + offset)

    return CMD_PLACEHOLDER_RE.sub(repl, cmd)


def call_rpc(client: OalgoMindClient, method: str, params: dict[str, Any] | None = None) -> RpcResult:
    """Invoke JSON-RPC safely, surfacing real failures and detecting missing methods."""
    try:
        res = client.rpc(method, params or {})
    except Exception as exc:  # noqa: BLE001
        err_s = str(exc)
        low = err_s.lower()
        missing = (
            "method not found" in low
            or "unknown method" in low
            or "no handler" in low
            or "-32601" in low
        )
        return RpcResult(ok=False, data=None, error=err_s, method_missing=missing)

    if isinstance(res, dict):
        if "error" in res and res["error"]:
            err_obj = res["error"]
            err_s = json.dumps(err_obj, ensure_ascii=False) if isinstance(err_obj, (dict, list)) else str(err_obj)
            low = err_s.lower()
            missing = (
                "method not found" in low
                or "unknown method" in low
                or "no handler" in low
                or "-32601" in low
            )
            return RpcResult(ok=False, data=res, error=err_s, method_missing=missing)
        if res.get("ok") is False:
            err_s = str(res.get("message") or res.get("reason") or res.get("error") or "ok=false")
            return RpcResult(ok=False, data=res, error=err_s, method_missing=False)
        return RpcResult(ok=True, data=res)

    return RpcResult(ok=True, data=res)


def run_cmd(client: OalgoMindClient, command: str) -> RpcResult:
    """Execute a Minecraft command via world.command (or SDK wrapper)."""
    raw = command.lstrip("/")
    res = call_rpc(client, "world.command", {"command": raw})
    if res.method_missing:
        try:
            out = client.world_command(raw)
            if isinstance(out, dict) and out.get("ok") is False:
                return RpcResult(ok=False, data=out, error=str(out.get("error") or out.get("message") or "ok=false"))
            return RpcResult(ok=True, data=out)
        except Exception as exc:  # noqa: BLE001
            return RpcResult(ok=False, data=None, error=str(exc))
    return res


def close_ui_safely(client: OalgoMindClient) -> bool:
    """Close any open screen and confirm closed."""
    res = call_rpc(client, "ui.close", {})
    if res.method_missing:
        try:
            client.ui_close()
        except Exception:  # noqa: BLE001
            pass
    time.sleep(0.12)
    insp = call_rpc(client, "ui.inspect", {})
    if insp.ok and isinstance(insp.data, dict) and insp.data.get("open"):
        call_rpc(client, "ui.key", {"key": "key.keyboard.escape"})
        time.sleep(0.15)
        insp2 = call_rpc(client, "ui.inspect", {})
        if insp2.ok and isinstance(insp2.data, dict):
            return not bool(insp2.data.get("open"))
    return True


def fetch_logs_state(client: OalgoMindClient, since: int = 0, limit: int = 500) -> tuple[int, list[dict[str, Any]]]:
    res = call_rpc(client, "logs.recent", {"since": since, "limit": limit})
    if not res.ok or not isinstance(res.data, dict):
        return since, []
    entries = res.data.get("entries")
    if not isinstance(entries, list):
        entries = res.data.get("logs") if isinstance(res.data.get("logs"), list) else []
    last_seq = int(res.data.get("lastSeq") or res.data.get("nextSince") or since)
    for e in entries:
        if isinstance(e, dict) and isinstance(e.get("seq"), (int, float)):
            last_seq = max(last_seq, int(e["seq"]))
    return last_seq, [e for e in entries if isinstance(e, dict)]


def fetch_errors_snapshot(client: OalgoMindClient) -> list[dict[str, Any]]:
    res = call_rpc(client, "errors.recent", {"limit": 500})
    if not res.ok:
        return []
    data = res.data
    if isinstance(data, list):
        return [e for e in data if isinstance(e, dict)]
    if isinstance(data, dict):
        for key in ("entries", "errors", "events", "items"):
            val = data.get(key)
            if isinstance(val, list):
                return [e for e in val if isinstance(e, dict)]
    return []


def error_signature(entry: dict[str, Any]) -> tuple[Any, ...]:
    if "seq" in entry and entry["seq"] is not None:
        return ("seq", entry["seq"])
    if "id" in entry and entry["id"] is not None:
        return ("id", entry["id"])
    return (
        "sig",
        entry.get("ts") or entry.get("timestamp") or entry.get("time"),
        entry.get("level"),
        entry.get("logger") or entry.get("source"),
        str(entry.get("message") or entry.get("error") or "")[:240],
    )


def diff_errors(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = {error_signature(e) for e in before}
    return [e for e in after if error_signature(e) not in seen]


def as_number(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[bBsSlLfFdD]?\s*$", val)
        if m:
            try:
                f = float(m.group(1))
                return f if math.isfinite(f) else None
            except ValueError:
                return None
    return None


def as_bool(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("true", "1", "1b", "yes"):
            return True
        if s in ("false", "0", "0b", "no"):
            return False
    return None


def unwrap_nbt_dict(snap: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Return (parsed_dict, raw_snbt_string) from a factory.snapshot / block.entity payload."""
    nbt_obj: Any = None
    snbt_parts: list[str] = []
    for key in ("nbt", "blockEntity", "data", "entityNbt", "compound"):
        val = snap.get(key)
        if isinstance(val, dict):
            if nbt_obj is None:
                nbt_obj = val
        elif isinstance(val, str) and val.strip():
            snbt_parts.append(val)
    if nbt_obj is None:
        nbt_obj = snap
    for key in ("snbt", "rawNbt", "raw"):
        val = snap.get(key)
        if isinstance(val, str) and val.strip():
            snbt_parts.append(val)
    return nbt_obj, "\n".join(snbt_parts)


def get_by_path(obj: Any, dotted_path: str) -> Any:
    if not dotted_path:
        return obj
    cur = obj
    for part in dotted_path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def accumulate_items_from_obj(obj: Any, counts: dict[str, int], depth: int = 0) -> int:
    """Extract real item counts from container lists/NBT stacks/Transfer API structures."""
    if depth > 6 or obj is None:
        return 0
    total = 0
    if isinstance(obj, list):
        for elem in obj:
            total += accumulate_items_from_obj(elem, counts, depth + 1)
        return total
    if isinstance(obj, dict):
        # Nested Stack wrapper (e.g. EnderIO Contents:[{Stack:{id,count},Index:0}])
        if isinstance(obj.get("Stack"), dict):
            return accumulate_items_from_obj(obj["Stack"], counts, depth + 1)
        item_id = obj.get("id") or obj.get("item") or obj.get("itemId")
        raw_cnt = obj.get("count")
        if raw_cnt is None:
            raw_cnt = obj.get("Count")
        if raw_cnt is None:
            raw_cnt = obj.get("amount")
        if raw_cnt is None:
            raw_cnt = obj.get("qty")
        if isinstance(item_id, str) and ":" in item_id and raw_cnt is not None:
            n = as_number(raw_cnt)
            if n is not None and n > 0:
                c_int = int(n)
                counts[item_id] = counts.get(item_id, 0) + c_int
                return c_int
        for key in ("items", "Items", "slots", "Slots", "stacks", "Stacks", "contents", "Contents", "inventory", "Inventory"):
            if key in obj:
                total += accumulate_items_from_obj(obj[key], counts, depth + 1)
        return total
    return 0


def extract_items(snap: dict[str, Any], nbt_path: str = "") -> tuple[int, dict[str, int]]:
    """Combine exact nbt_path / Transfer API / NBT container item totals without double-counting."""
    nbt_dict, raw_snbt = unwrap_nbt_dict(snap)

    # 1. Prefer explicit Transfer API item capability summary if present.
    cap_counts: dict[str, int] = {}
    caps = snap.get("capabilities") or snap.get("transfer") or {}
    if isinstance(caps, dict):
        item_cap = caps.get("items") or caps.get("item") or caps.get("itemHandler")
        if isinstance(item_cap, dict):
            if isinstance(item_cap.get("byId"), dict):
                for k, v in item_cap["byId"].items():
                    nv = as_number(v)
                    if nv is not None and nv > 0:
                        cap_counts[str(k)] = cap_counts.get(str(k), 0) + int(nv)
            elif isinstance(item_cap.get("items"), list):
                accumulate_items_from_obj(item_cap["items"], cap_counts)
            elif isinstance(item_cap.get("slots"), list):
                accumulate_items_from_obj(item_cap["slots"], cap_counts)
            cap_total = as_number(item_cap.get("totalCount") or item_cap.get("total") or item_cap.get("count"))
            if cap_total is not None and (not cap_counts or int(cap_total) >= sum(cap_counts.values())):
                if not cap_counts:
                    return int(cap_total), cap_counts
                return max(int(cap_total), sum(cap_counts.values())), cap_counts
            if cap_counts:
                return sum(cap_counts.values()), cap_counts

    # 2. Explicit nbt_path if supplied.
    path_counts: dict[str, int] = {}
    if nbt_path:
        sub = get_by_path(nbt_dict, nbt_path)
        if sub is None:
            sub = get_by_path(snap, nbt_path)
        if sub is not None:
            accumulate_items_from_obj(sub, path_counts)
            if path_counts:
                return sum(path_counts.values()), path_counts

    # 3. Direct NBT container scan.
    nbt_counts: dict[str, int] = {}
    accumulate_items_from_obj(nbt_dict, nbt_counts)
    if nbt_counts:
        return sum(nbt_counts.values()), nbt_counts

    # 4. Raw SNBT fallback scan (e.g. {id:"minecraft:copper_ingot",count:3}).
    if raw_snbt:
        snbt_counts: dict[str, int] = {}
        for m in re.finditer(
            r'id\s*:\s*"([^"]+)"[^{}]{0,60}?(?:count|Count)\s*:\s*(\d+)[bBsSlL]?',
            raw_snbt,
        ):
            item_id = m.group(1)
            cnt = int(m.group(2))
            if cnt > 0:
                snbt_counts[item_id] = snbt_counts.get(item_id, 0) + cnt
        for m in re.finditer(
            r'(?:count|Count)\s*:\s*(\d+)[bBsSlL]?[^{}]{0,60}?id\s*:\s*"([^"]+)"',
            raw_snbt,
        ):
            cnt = int(m.group(1))
            item_id = m.group(2)
            if cnt > 0 and item_id not in snbt_counts:
                snbt_counts[item_id] = cnt
        if snbt_counts:
            return sum(snbt_counts.values()), snbt_counts

    return 0, {}


def find_numeric_by_keys(obj: Any, keys: tuple[str, ...], depth: int = 0) -> list[tuple[str, float]]:
    found: list[tuple[str, float]] = []
    if depth > 5 or obj is None:
        return found
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys:
                num = as_number(v)
                if num is not None:
                    found.append((k, num))
            elif isinstance(v, (dict, list)):
                found.extend(find_numeric_by_keys(v, keys, depth + 1))
    elif isinstance(obj, list):
        for elem in obj:
            found.extend(find_numeric_by_keys(elem, keys, depth + 1))
    return found


def extract_energy(snap: dict[str, Any]) -> tuple[float | None, str]:
    caps = snap.get("capabilities") or snap.get("transfer") or {}
    if isinstance(caps, dict):
        ecap = caps.get("energy") or caps.get("fe") or caps.get("energyHandler")
        if isinstance(ecap, dict):
            for k in ("stored", "energy", "amount", "value", "fe"):
                num = as_number(ecap.get(k))
                if num is not None:
                    return num, f"cap.energy.{k}"
        elif ecap is not None:
            num = as_number(ecap)
            if num is not None:
                return num, "cap.energy"

    nbt_dict, raw_snbt = unwrap_nbt_dict(snap)
    matches = find_numeric_by_keys(nbt_dict, SNBT_ENERGY_KEYS)
    if matches:
        # Prefer explicit Energy/energy/stored keys over generic buffer/charge.
        matches.sort(key=lambda kv: SNBT_ENERGY_KEYS.index(kv[0]))
        return matches[0][1], f"nbt.{matches[0][0]}"

    if raw_snbt:
        for k in SNBT_ENERGY_KEYS:
            m = re.search(rf"\b{re.escape(k)}\s*:\s*(-?\d+(?:\.\d+)?)[bBsSlLfFdD]?", raw_snbt)
            if m:
                return float(m.group(1)), f"snbt.{k}"
    return None, "missing"


def extract_fluid(snap: dict[str, Any]) -> tuple[float | None, str]:
    caps = snap.get("capabilities") or snap.get("transfer") or {}
    if isinstance(caps, dict):
        fcap = caps.get("fluid") or caps.get("fluids") or caps.get("fluidHandler")
        if isinstance(fcap, dict):
            for k in ("totalMb", "total", "amount", "stored"):
                num = as_number(fcap.get(k))
                if num is not None:
                    return num, f"cap.fluid.{k}"
            if isinstance(fcap.get("tanks"), list):
                tot = 0.0
                for t in fcap["tanks"]:
                    if isinstance(t, dict):
                        n = as_number(t.get("amount") or t.get("Amount"))
                        if n is not None:
                            tot += n
                return tot, "cap.fluid.tanks"
    nbt_dict, raw_snbt = unwrap_nbt_dict(snap)
    matches = find_numeric_by_keys(nbt_dict, SNBT_FLUID_KEYS)
    if matches:
        return sum(v for _, v in matches), f"nbt.{matches[0][0]}"
    if raw_snbt:
        vals = [float(m.group(1)) for m in re.finditer(r"\b[Aa]mount\s*:\s*(\d+)[bBsSlL]?", raw_snbt)]
        if vals:
            return sum(vals), "snbt.amount"
    return None, "missing"


def extract_pressure(snap: dict[str, Any]) -> tuple[float | None, str]:
    nbt_dict, raw_snbt = unwrap_nbt_dict(snap)
    matches = find_numeric_by_keys(nbt_dict, SNBT_PRESSURE_KEYS)
    if matches:
        matches.sort(key=lambda kv: SNBT_PRESSURE_KEYS.index(kv[0]))
        return matches[0][1], f"nbt.{matches[0][0]}"
    if raw_snbt:
        for k in SNBT_PRESSURE_KEYS:
            m = re.search(rf"\b{re.escape(k)}\s*:\s*(-?\d+(?:\.\d+)?)[bBsSlLfFdD]?", raw_snbt)
            if m:
                return float(m.group(1)), f"snbt.{k}"
    return None, "missing"


def extract_progress(snap: dict[str, Any]) -> dict[str, float]:
    nbt_dict, raw_snbt = unwrap_nbt_dict(snap)
    out: dict[str, float] = {}
    for k, v in find_numeric_by_keys(nbt_dict, SNBT_PROGRESS_KEYS):
        if k not in out:
            out[k] = v
    if raw_snbt:
        for k in SNBT_PROGRESS_KEYS:
            if k not in out:
                m = re.search(rf"\b{re.escape(k)}\s*:\s*(-?\d+(?:\.\d+)?)[bBsSlLfFdD]?", raw_snbt)
                if m:
                    out[k] = float(m.group(1))
    return out


def extract_block_id(snap: dict[str, Any]) -> str:
    for k in ("blockId", "block", "id", "blockName"):
        v = snap.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


def check_blockstate_spec(snap: dict[str, Any], spec: str) -> tuple[bool, str]:
    """Verify manifest blockstate_check like 'bigreactors:basic_reactorcontroller[assembled=true]'."""
    if not spec:
        return True, ""
    m = re.match(r"^([^\[]+)(?:\[([^\]]+)\])?$", spec.strip())
    if not m:
        return False, f"invalid blockstate_check syntax: {spec}"
    want_id, props_str = m.group(1), m.group(2)
    actual_id = extract_block_id(snap)
    if actual_id and want_id and actual_id.split("[")[0] != want_id:
        return False, f"block mismatch: want={want_id} got={actual_id}"
    if not props_str:
        return actual_id.split("[")[0] == want_id, f"block={actual_id}"
    props = snap.get("properties") or snap.get("blockProperties")
    state_str = str(snap.get("blockState") or snap.get("state") or "")
    for pair in props_str.split(","):
        if "=" not in pair:
            continue
        pk, pv = pair.split("=", 1)
        pk, pv = pk.strip(), pv.strip().lower()
        matched = False
        if isinstance(props, dict) and pk in props:
            matched = str(props[pk]).strip().lower() == pv
        elif state_str:
            matched = f"{pk}={pv}" in state_str.lower()
        if not matched:
            return False, f"property mismatch: want {pk}={pv} (state={state_str or props})"
    return True, f"matched {spec}"


def evaluate_strict_proof(
    check: dict[str, Any],
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    """Pure strict BEFORE -> AFTER evaluator. NEVER fabricates a pass."""
    proof_type = str(check.get("proof_type") or "").strip().lower()
    nbt_path = str(check.get("nbt_path") or "")
    expected_item = str(check.get("expected_item") or "")
    direction = str(check.get("direction") or "increase").strip().lower()
    blockstate_check = str(check.get("blockstate_check") or "")

    after_block = extract_block_id(after)
    if not after_block or after_block in ("minecraft:air", "minecraft:void_air", "minecraft:cave_air"):
        return {
            "passed": False,
            "proof_type": proof_type,
            "reason": f"target block is air/missing ({after_block!r})",
            "block": after_block,
        }

    # Always enforce blockstate_check if declared in manifest.
    if blockstate_check:
        bs_ok, bs_reason = check_blockstate_spec(after, blockstate_check)
        if not bs_ok:
            return {
                "passed": False,
                "proof_type": proof_type,
                "reason": bs_reason,
                "block": after_block,
            }

    if proof_type == "item_delta":
        # D14-RC5: support scalar numeric nbt_path comparison (e.g. Neutron Collector 'progress').
        if nbt_path and not expected_item:
            bn_dict, _ = unwrap_nbt_dict(before)
            an_dict, _ = unwrap_nbt_dict(after)
            b_raw = get_by_path(bn_dict, nbt_path)
            if b_raw is None:
                b_raw = get_by_path(before, nbt_path)
            a_raw = get_by_path(an_dict, nbt_path)
            if a_raw is None:
                a_raw = get_by_path(after, nbt_path)
            b_num = as_number(b_raw)
            a_num = as_number(a_raw)
            if b_num is not None and a_num is not None:
                ok = (a_num < b_num) if direction == "drain" else (a_num > b_num)
                return {
                    "passed": ok,
                    "proof_type": proof_type,
                    "reason": f"scalar {nbt_path}: {b_num} -> {a_num} (delta={a_num - b_num})",
                    "block": after_block,
                    "before_value": b_num,
                    "after_value": a_num,
                    "delta": a_num - b_num,
                }
        b_tot, b_map = extract_items(before, nbt_path)
        a_tot, a_map = extract_items(after, nbt_path)
        prog_b = extract_progress(before)
        prog_a = extract_progress(after)
        prog_delta = {
            k: round(prog_a[k] - prog_b.get(k, 0.0), 4)
            for k in prog_a
            if k in prog_b and prog_a[k] != prog_b[k]
        }
        if expected_item:
            bv = b_map.get(expected_item, 0)
            av = a_map.get(expected_item, 0)
            ok = (av < bv) if direction == "drain" else (av > bv)
            reason = f"{expected_item}: {bv} -> {av}"
        else:
            ok = (a_tot < b_tot) if direction == "drain" else (a_tot > b_tot)
            reason = f"items total: {b_tot} -> {a_tot}"
        out: dict[str, Any] = {
            "passed": ok,
            "proof_type": proof_type,
            "reason": reason,
            "block": after_block,
            "before_total": b_tot,
            "after_total": a_tot,
            "before_items": b_map,
            "after_items": a_map,
        }
        if prog_delta:
            # Diagnostic only — never converts an unchanged item_delta into PASS!
            out["diagnostic_progress_delta"] = prog_delta
        return out

    if proof_type == "energy_delta":
        be, bsrc = extract_energy(before)
        ae, asrc = extract_energy(after)
        eq_min_raw = check.get("allow_equilibrated_min")
        eq_min = as_number(eq_min_raw) if eq_min_raw is not None else None
        if be is None or ae is None:
            return {
                "passed": False,
                "proof_type": proof_type,
                "reason": f"energy unavailable (before={be} [{bsrc}], after={ae} [{asrc}])",
                "block": after_block,
                "before_energy": be,
                "after_energy": ae,
            }
        ok = (ae < be) if direction == "drain" else (ae > be or (eq_min is not None and be >= eq_min and ae >= eq_min and ae > 0))
        return {
            "passed": ok,
            "proof_type": proof_type,
            "reason": f"energy: {be} -> {ae} (delta={ae - be}, eq_min={eq_min}, src={asrc})",
            "block": after_block,
            "before_energy": be,
            "after_energy": ae,
            "delta": ae - be,
        }

    if proof_type == "fluid_delta":
        bf, bsrc = extract_fluid(before)
        af, asrc = extract_fluid(after)
        if bf is None or af is None:
            return {
                "passed": False,
                "proof_type": proof_type,
                "reason": f"fluid unavailable (before={bf} [{bsrc}], after={af} [{asrc}])",
                "block": after_block,
                "before_mb": bf,
                "after_mb": af,
            }
        ok = (af < bf) if direction == "drain" else (af > bf)
        return {
            "passed": ok,
            "proof_type": proof_type,
            "reason": f"fluid mB: {bf} -> {af} (delta={af - bf}, src={asrc})",
            "block": after_block,
            "before_mb": bf,
            "after_mb": af,
            "delta": af - bf,
        }

    if proof_type == "pressure":
        bp, bsrc = extract_pressure(before)
        ap, asrc = extract_pressure(after)
        if bp is None or ap is None:
            return {
                "passed": False,
                "proof_type": proof_type,
                "reason": f"pressure unavailable (before={bp} [{bsrc}], after={ap} [{asrc}])",
                "block": after_block,
                "before_air": bp,
                "after_air": ap,
            }
        ok = ap > 0 and ap > bp
        return {
            "passed": ok,
            "proof_type": proof_type,
            "reason": f"pressure/air: {bp} -> {ap} (src={asrc})",
            "block": after_block,
            "before_air": bp,
            "after_air": ap,
            "delta": ap - bp,
        }

    if proof_type == "kinetic":
        nbt_dict, raw_snbt = unwrap_nbt_dict(after)
        matches = find_numeric_by_keys(nbt_dict, ("Speed", "speed"))
        speed = matches[0][1] if matches else None
        if speed is None and raw_snbt:
            m = re.search(r"\b[Ss]peed\s*:\s*(-?\d+(?:\.\d+)?)[fFdD]?", raw_snbt)
            if m:
                speed = float(m.group(1))
        ok = speed is not None and abs(speed) > 0.01
        return {
            "passed": ok,
            "proof_type": proof_type,
            "reason": f"kinetic Speed={speed}",
            "block": after_block,
            "speed": speed,
        }

    if proof_type == "multiblock":
        nbt_dict, raw_snbt = unwrap_nbt_dict(after)
        evidence_hits: list[str] = []
        if blockstate_check:
            evidence_hits.append(f"blockstate:{blockstate_check}")
        # D14-RC4: Draconic Energy Core strict check: (coreValid && stabilizersValid) || active == true.
        if after_block.split("[")[0] == "draconicevolution:energy_core":
            cv = as_bool(nbt_dict.get("coreValid"))
            sv = as_bool(nbt_dict.get("stabilizersValid"))
            act = as_bool(nbt_dict.get("active"))
            props = after.get("properties") or after.get("blockProperties") or {}
            if act is None and isinstance(props, dict):
                act = as_bool(props.get("active"))
            if cv is True and sv is True:
                evidence_hits.append("draconic:coreValid=true&stabilizersValid=true")
            elif act is True:
                evidence_hits.append("draconic:active=true")
            ok = len(evidence_hits) > 0
            return {
                "passed": ok,
                "proof_type": proof_type,
                "reason": f"multiblock evidence={evidence_hits}" if ok else f"draconic energy_core unformed (coreValid={cv}, stabilizersValid={sv}, active={act})",
                "block": after_block,
                "evidence": evidence_hits,
            }
        # Check explicit boolean/byte keys.
        def scan_mb(obj: Any, path: str = "", depth: int = 0) -> None:
            if depth > 4:
                return
            if isinstance(obj, dict):
                for k, v in obj.items():
                    kp = f"{path}.{k}" if path else k
                    if k in MULTIBLOCK_TRUE_KEYS and k != "active":
                        bv = as_bool(v)
                        if bv is True:
                            evidence_hits.append(f"{kp}={v}")
                    elif k == "structure" and isinstance(v, dict) and v:
                        # Tinkers Construct HeatingStructureBlockEntity stores formed bounds in `structure`.
                        if any(sk in v for sk in ("min", "max", "size", "capacity", "minPos", "maxPos")):
                            evidence_hits.append(f"{kp}({','.join(sorted(v.keys()))})")
                    elif k in ("multiblockData", "multiblock") and isinstance(v, dict) and v:
                        # D14-RC6: Tinkers writes CompoundTag under 'multiblock'.
                        if as_bool(v.get("formed")) is not False:
                            evidence_hits.append(f"{kp}=present")
                    elif k == "tier" and "draconic" in after_block:
                        tv = as_number(v)
                        if tv is not None and tv >= 1 and as_bool(obj.get("built")) is True:
                            evidence_hits.append(f"{kp}={v}")
                    elif isinstance(v, dict):
                        scan_mb(v, kp, depth + 1)

        scan_mb(nbt_dict)
        if not evidence_hits and raw_snbt and SNBT_BOOL_TRUE_RE.search(raw_snbt):
            m = SNBT_BOOL_TRUE_RE.search(raw_snbt)
            if m:
                evidence_hits.append(f"snbt:{m.group(0)}")
        ok = len(evidence_hits) > 0
        return {
            "passed": ok,
            "proof_type": proof_type,
            "reason": f"multiblock evidence={evidence_hits}" if ok else "no formed/assembled multiblock flag in NBT or blockstate",
            "block": after_block,
            "evidence": evidence_hits,
        }

    if proof_type == "block_exists":
        ok = (not expected_item) or (after_block == expected_item)
        return {
            "passed": ok,
            "proof_type": proof_type,
            "reason": f"block={after_block} expected={expected_item or '*'}",
            "block": after_block,
        }

    return {
        "passed": False,
        "proof_type": proof_type,
        "reason": f"unsupported proof_type: {proof_type!r}",
        "block": after_block,
    }


def snapshot_machine(client: OalgoMindClient, x: int, y: int, z: int) -> dict[str, Any]:
    """Capture real NBT + Transfer API capabilities via factory.snapshot (fallback raycast.block_entity + raycast.capabilities)."""
    res = call_rpc(client, "factory.snapshot", {"x": x, "y": y, "z": z})
    if res.ok and isinstance(res.data, dict):
        return res.data
    merged: dict[str, Any] = {"x": x, "y": y, "z": z, "_snapshot_error": res.error}
    be = call_rpc(client, "raycast.block_entity", {"x": x, "y": y, "z": z})
    if be.ok and isinstance(be.data, dict):
        merged.update(be.data)
    cap = call_rpc(client, "raycast.capabilities", {"x": x, "y": y, "z": z})
    if cap.ok and isinstance(cap.data, dict):
        merged["capabilities"] = cap.data
    return merged


def capture_png(client: OalgoMindClient, out_path: Path) -> dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    try:
        res = client.screenshot(path=str(out_path), fmt="png")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "path": str(out_path), "bytes": 0, "error": str(exc)}
    # Some SDK versions return raw bytes instead of writing path directly.
    if isinstance(res, (bytes, bytearray)) and not out_path.exists():
        out_path.write_bytes(bytes(res))
    exists = out_path.exists()
    size = out_path.stat().st_size if exists else 0
    ok = exists and size > 1024
    return {
        "ok": ok,
        "path": str(out_path),
        "bytes": size,
        "error": "" if ok else f"screenshot missing or too small ({size} bytes)",
    }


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


def _is_attributed_log(entry: dict[str, Any], active_mods: set[str]) -> bool:
    if str(entry.get("level", "")).upper() in ("ERROR", "FATAL"):
        return True
    lg = str(entry.get("logger") or entry.get("source") or "").lower().strip()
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


def _apply_d12_d14_runtime_overrides(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    if out.get("name") == "d12_xnet_routers_utilities":
        # D12-RC1: Advanced Chunk Loader requires shift-right-click to claim owner before GUI opens.
        rcs = list(out.get("post_place_right_clicks") or [])
        if not any(int(r.get("dx", -1)) == 14 and int(r.get("dz", -1)) == 5 and r.get("sneak") for r in rcs):
            rcs.append({
                "dx": 14,
                "dy": 0,
                "dz": 5,
                "face": "+Z",
                "clicks": 1,
                "sneak": True,
                "note": "Shift-right-click Advanced Chunk Loader to claim owner (ChunkLoaderBlock.interact requires hasOwner())",
            })
        out["post_place_right_clicks"] = rcs
        # D12-RC2: ChunkLoaderScreen renders inside SuperMartijn642Core WidgetScreen wrapper.
        gts = []
        for g in out.get("gui_targets") or []:
            gc = dict(g)
            if gc.get("label") == "Advanced Chunk Loader" and gc.get("expected_screen") == ["chunkloaders"]:
                gc["expected_screen"] = ["WidgetScreen", "supermartijn642"]
            gts.append(gc)
        out["gui_targets"] = gts
    elif out.get("name") == "d13_ironfurnaces_storage_vault":
        # D13-RC1: Pipez defaults to Distribution.NEAREST, starving farthest chest (4,-60,444).
        # Install pipez:advanced_upgrade (slot 4 = WEST) with ROUND_ROBIN (distribution:2b).
        out["post_place_cmds"] = [
            'setblock {x+1} {y+0} {z+5} pipez:item_pipe[east=true,west=true,has_data=true]{ExtractingSides:[0b,0b,0b,0b,1b,0b],Upgrades:[{Slot:4b,id:"pipez:advanced_upgrade",count:1,components:{"pipez:item":{filter_mode:0b,redstone_mode:0b,distribution:2b,Filters:[]}}}]} replace',
            "item replace block {x+0} {y+0} {z+5} container.0 with minecraft:cobblestone 64",
            "item replace block {x+0} {y+0} {z+5} container.1 with minecraft:iron_ingot 64",
            "item replace block {x+0} {y+0} {z+5} container.2 with minecraft:gold_ingot 64",
            "item replace block {x+0} {y+0} {z+5} container.3 with minecraft:diamond 64",
        ]
    elif out.get("name") == "d14_avaritia_extended_tinkers":
        # D14-RC5: NeutronCollectorTile.saveAdditional writes scalar int NBT key 'progress'.
        mvs = []
        for m in out.get("machines_to_verify") or []:
            mc = dict(m)
            if mc.get("label") == "Avaritia Neutron Collector progress" and not mc.get("nbt_path"):
                mc["nbt_path"] = "progress"
            mvs.append(mc)
        out["machines_to_verify"] = mvs
    return out


def _verify_setblock_noop(client: OalgoMindClient, cmd: str) -> bool:
    m = SETBLOCK_CMD_RE.match(cmd)
    if not m:
        return False
    bx, by, bz, raw_spec = m.group(1), m.group(2), m.group(3), m.group(4)
    block_spec = raw_spec.split("{", 1)[0].strip()
    if not block_spec:
        return False
    res = run_cmd(client, f"execute if block {bx} {by} {bz} {block_spec}")
    if not res.ok:
        return False
    data = res.data if isinstance(res.data, dict) else {}
    val = data.get("result", data.get("returnValue", data.get("count")))
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return int(val) > 0
    txt = json.dumps(data, ensure_ascii=False).lower()
    return "test passed" in txt


def _stream_client_chunks(
    client: OalgoMindClient,
    gx: int,
    gy: int,
    gz: int,
    sx: int,
    sy: int,
    sz: int,
    probe: tuple[int, int, int],
    timeout_s: float = 3.0,
) -> None:
    px = gx + sx / 2.0
    py = max(float(gy), float(gy + max(sy, 2) + 2))
    pz = gz + sz + 4.0
    teleport_and_aim(client, px, py, pz, probe[0] + 0.5, probe[1] + 0.5, probe[2] + 0.5, settle=0.2)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        br = call_rpc(client, "spatial.block_at", {"x": probe[0], "y": probe[1], "z": probe[2]})
        if br.ok and isinstance(br.data, dict) and br.data.get("code") != "CHUNK_UNLOADED":
            bid = str(br.data.get("blockId") or br.data.get("block") or "")
            if bid and bid != "minecraft:void_air":
                return
        time.sleep(0.25)


def teleport_and_aim(
    client: OalgoMindClient,
    sx: float,
    sy: float,
    sz: float,
    tx: float,
    ty: float,
    tz: float,
    settle: float = 0.2,
) -> RpcResult:
    yaw, pitch = _compute_mc_yaw_pitch(sx, sy + 1.62, sz, tx, ty, tz)
    res = run_cmd(client, f"tp @s {sx:.3f} {sy:.3f} {sz:.3f} {yaw:.2f} {pitch:.2f}")
    call_rpc(client, "aim.look_at", {"x": tx, "y": ty, "z": tz, "instant": True})
    if settle > 0:
        time.sleep(settle)
    return res


def compute_face_standoff(
    tx: int,
    ty: int,
    tz: int,
    face: str,
    floor_y: int,
    dist: float = 2.3,
) -> tuple[float, float, float, float, float, float]:
    """Return (stand_x, stand_y, stand_z, aim_x, aim_y, aim_z) with floor-safe camera."""
    nx, ny, nz = FACE_TO_NORMAL.get(face, (0, 0, 1))
    aim_x = tx + 0.5
    aim_y = ty + 0.2  # Floor-safe camera target Y
    aim_z = tz + 0.5
    if face == "+Y":
        return tx + 0.5, ty + 2.5, tz + 1.05, aim_x, ty + 0.5, aim_z
    if face == "-Y":
        return tx + 0.5, max(float(floor_y), ty - 1.5), tz + 1.05, aim_x, aim_y, aim_z
    stand_x = tx + 0.5 + nx * dist
    stand_y = max(float(floor_y), float(ty))
    stand_z = tz + 0.5 + nz * dist
    return stand_x, stand_y, stand_z, aim_x, aim_y, aim_z


def matches_expected_screen(ui_data: dict[str, Any], expected_tokens: list[str]) -> tuple[bool, str]:
    sc_low = str(ui_data.get("screenClass") or "").lower()
    if any(bad in sc_low for bad in NON_MACHINE_SCREENS):
        return False, f"non-machine screen {ui_data.get('screenClass')!r}"
    if not expected_tokens:
        return True, "no expected_screen filter"
    hay_parts = [
        str(ui_data.get("screenClass") or ""),
        str(ui_data.get("menuClass") or ""),
        str(ui_data.get("title") or ""),
        json.dumps(ui_data.get("modExtras") or {}, ensure_ascii=False),
    ]
    hay = " ".join(hay_parts).lower()
    specific = [t for t in expected_tokens if _is_specific_screen_token(t)]
    generic = [t for t in expected_tokens if not _is_specific_screen_token(t)]
    if specific:
        matched_spec = next((t for t in specific if t.lower() in hay), None)
        if not matched_spec:
            return False, f"none of specific tokens {specific} matched {ui_data.get('screenClass')!r} / {ui_data.get('title')!r}"
        if generic and not any(g.lower() in hay for g in generic):
            return False, f"matched {matched_spec!r} but no namespace token in {generic} matched"
        return True, f"matched token {matched_spec!r}"
    for tok in generic:
        if tok.lower() in hay:
            return True, f"matched token {tok!r}"
    return False, f"screen {ui_data.get('screenClass')!r} / {ui_data.get('title')!r} did not match {expected_tokens}"


def test_gui_target(
    client: OalgoMindClient,
    schematic_name: str,
    origin_x: int,
    floor_y: int,
    origin_z: int,
    target: dict[str, Any],
    gui_dir: Path,
) -> dict[str, Any]:
    label = str(target.get("label") or "unknown")
    dx = int(target.get("dx", 0))
    dy = int(target.get("dy", 0))
    dz = int(target.get("dz", 0))
    tx, ty, tz = origin_x + dx, floor_y + dy, origin_z + dz
    faces = list(target.get("approach_faces") or ["+Z", "-Z", "+X", "-X", "+Y"])
    expected_screen = list(target.get("expected_screen") or [])
    clicks = int(target.get("assemble_clicks") or 1)
    no_gui_block = bool(target.get("no_gui_block", False))

    if no_gui_block:
        return {
            "label": label,
            "pos": [tx, ty, tz],
            "expected_screen": expected_screen,
            "no_gui_block": True,
            "status": "SKIP",
            "passed": True,
            "reason": "no_gui_block=true in manifest",
        }

    slug = slugify(label)
    gui_png = gui_dir / f"{schematic_name}_{slug}.png"
    attempts: list[dict[str, Any]] = []
    best_open_ui: dict[str, Any] | None = None
    best_screenshot: dict[str, Any] | None = None

    for face in faces:
        close_ui_safely(client)
        sx, sy, sz, ax, ay, az = compute_face_standoff(tx, ty, tz, face, floor_y)
        teleport_and_aim(client, sx, sy, sz, ax, ay, az, settle=0.18)

        mc_face = FACE_TO_MC.get(face, "south")
        interact_res = call_rpc(
            client,
            "block.interact",
            {
                "x": tx,
                "y": ty,
                "z": tz,
                "face": mc_face,
                "clicks": clicks,
                "assembleClicks": clicks,
                "assemble_clicks": clicks,
                "waitScreenTicks": 10,
                "waitTicks": 10,
            },
        )
        time.sleep(0.32)
        insp = call_rpc(client, "ui.inspect", {})
        ui_data = insp.data if (insp.ok and isinstance(insp.data, dict)) else {}
        if not ui_data.get("open"):
            # Brief retry for modded container packet lag.
            time.sleep(0.28)
            insp = call_rpc(client, "ui.inspect", {})
            ui_data = insp.data if (insp.ok and isinstance(insp.data, dict)) else {}

        is_open = bool(ui_data.get("open"))
        matched, match_reason = (False, "screen not open")
        if is_open:
            matched, match_reason = matches_expected_screen(ui_data, expected_screen)
            best_open_ui = {
                "face": face,
                "screenClass": ui_data.get("screenClass", ""),
                "menuClass": ui_data.get("menuClass", ""),
                "title": ui_data.get("title", ""),
                "isContainer": bool(ui_data.get("isContainer", False)),
                "slotCount": len(ui_data.get("slots") or []),
                "widgetCount": len(ui_data.get("widgets") or []),
                "match_reason": match_reason,
            }
            best_screenshot = capture_png(client, gui_png)

        attempts.append(
            {
                "face": face,
                "mc_face": mc_face,
                "stand": [round(sx, 2), round(sy, 2), round(sz, 2)],
                "clicks": clicks,
                "interact_ok": interact_res.ok,
                "interact_error": interact_res.error,
                "open": is_open,
                "screenClass": ui_data.get("screenClass", ""),
                "title": ui_data.get("title", ""),
                "matched": matched,
                "reason": match_reason,
            }
        )

        close_ui_safely(client)
        if is_open and matched:
            return {
                "label": label,
                "pos": [tx, ty, tz],
                "expected_screen": expected_screen,
                "clicks": clicks,
                "status": "PASS",
                "passed": True,
                "face": face,
                "ui": best_open_ui,
                "screenshot": best_screenshot,
                "attempts": attempts,
            }

    return {
        "label": label,
        "pos": [tx, ty, tz],
        "expected_screen": expected_screen,
        "clicks": clicks,
        "status": "FAIL",
        "passed": False,
        "reason": best_open_ui["match_reason"] if best_open_ui else "failed to open screen from any approach face",
        "ui": best_open_ui,
        "screenshot": best_screenshot,
        "attempts": attempts,
    }


def load_schematics(manifest_path: Path, only_filter: str | None) -> list[dict[str, Any]]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    all_entries = [
        _apply_d12_d14_runtime_overrides(s) for s in data.get("schematics", [])
        if str(s.get("district") or "") in TARGET_DISTRICTS
    ]
    if len(all_entries) != EXPECTED_SCHEMATIC_COUNT:
        raise RuntimeError(
            f"Expected {EXPECTED_SCHEMATIC_COUNT} D12-D14 schematics in {manifest_path}, found {len(all_entries)}"
        )
    if not only_filter:
        return all_entries

    tokens = [t.strip() for t in only_filter.split(",") if t.strip()]
    selected = [
        s for s in all_entries if s["name"] in tokens or s.get("district") in tokens
    ]
    if not selected:
        valid = ", ".join(s["name"] for s in all_entries)
        raise ValueError(f"--only {only_filter!r} matched 0 schematics. Valid names: {valid}")
    return selected


def run_factory_qa(
    client: OalgoMindClient,
    spec: dict[str, Any],
    floor_y: int,
    schematics_dir: Path,
    out_dir: Path,
    settle_seconds: float,
    max_wait_seconds: float,
    poll_interval: float,
    java_verify_ticks: int,
) -> dict[str, Any]:
    t0 = time.monotonic()
    name = str(spec["name"])
    district = str(spec["district"])
    mod = str(spec.get("mod") or "")
    gx = int(spec["grid_x"])
    gz = int(spec["grid_z"])
    sx, sy, sz = (int(v) for v in spec["size"])
    nbt_path = schematics_dir / f"{name}.nbt"
    machines_spec = list(spec.get("machines_to_verify") or [])
    gui_specs = list(spec.get("gui_targets") or [])
    post_cmds = list(spec.get("post_place_cmds") or [])
    post_clicks = list(spec.get("post_place_right_clicks") or [])

    safe_print(f"\n=== [{district}] {name} @ ({gx}, {floor_y}, {gz}) size={sx}x{sy}x{sz} ===")

    result: dict[str, Any] = {
        "name": name,
        "district": district,
        "mod": mod,
        "origin": [gx, floor_y, gz],
        "size": [sx, sy, sz],
        "nbt_path": str(nbt_path),
        "nbt_exists": nbt_path.exists(),
    }

    if not nbt_path.exists():
        result["status"] = "FAIL"
        result["passed"] = False
        result["error"] = f"missing schematic file: {nbt_path}"
        return result

    close_ui_safely(client)

    # D14-RC2 guard: abort factory cleanly if player was disconnected to MainMenu/DisconnectedScreen.
    ws_check = call_rpc(client, "world.status", {})
    ws_data = ws_check.data if (ws_check.ok and isinstance(ws_check.data, dict)) else {}
    ws_state = str(ws_data.get("state") or "").lower()
    ws_screen = str(ws_data.get("screenClass") or "").lower()
    if ws_check.ok and (ws_data.get("inWorld") is False or "disconnected" in ws_screen or ws_state == "title_screen"):
        result["status"] = "FAIL"
        result["passed"] = False
        result["disconnected"] = True
        result["reasons"] = [f"DISCONNECTED: client not in world (state={ws_state}, screen={ws_data.get('screenClass')})"]
        result["error"] = result["reasons"][0]
        result["duration_s"] = round(time.monotonic() - t0, 2)
        safe_print(f"  [FAIL] DISCONNECTED before starting {name}: {result['error']}")
        return result

    # 1. Baseline logs & errors snapshot.
    log_since, _ = fetch_logs_state(client, since=0, limit=1)
    errors_before = fetch_errors_snapshot(client)

    # 2. Forceload padded chunk area.
    fl_cmd = f"forceload add {gx - 2} {gz - 2} {gx + sx + 2} {gz + sz + 2}"
    fl_res = run_cmd(client, fl_cmd)
    time.sleep(0.25)
    result["forceload"] = {"command": fl_cmd, "ok": fl_res.ok, "error": fl_res.error}

    # 3. Clear exact schematic bounding box without touching floor (y = floor_y - 1).
    clear_res = call_rpc(
        client,
        "schematic.clear_region",
        {
            "name": name,
            "path": str(nbt_path),
            "originX": gx,
            "originY": floor_y,
            "originZ": gz,
            "x": gx,
            "y": floor_y,
            "z": gz,
            "origin": {"x": gx, "y": floor_y, "z": gz},
            "sizeX": sx,
            "sizeY": sy,
            "sizeZ": sz,
            "x2": gx + sx - 1,
            "y2": floor_y + sy - 1,
            "z2": gz + sz - 1,
        },
    )
    if clear_res.method_missing:
        clear_res = run_cmd(
            client,
            f"fill {gx} {floor_y} {gz} {gx + sx - 1} {floor_y + sy - 1} {gz + sz - 1} minecraft:air",
        )
    time.sleep(0.15)

    # Pre-seed ComputerCraft Lua startup scripts into the active world save BEFORE placing computers!
    if name == "d14_computercraft_peripherals":
        try:
            ws = call_rpc(client, "world.status", {})
            wname = ""
            if ws.ok and isinstance(ws.data, dict):
                wname = str(ws.data.get("worldName") or ws.data.get("levelName") or ws.data.get("saveName") or "").strip()
            client_gd = getattr(client, "game_dir", None)
            game_dir = Path(client_gd) if client_gd else (Path(os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "game")
            saves_dir = game_dir / "saves"
            target_saves = []
            if wname and (saves_dir / wname).is_dir():
                target_saves.append(saves_dir / wname)
            elif saves_dir.is_dir():
                # Fallback: most recently modified save folder
                cands = sorted([p for p in saves_dir.iterdir() if p.is_dir()], key=lambda p: p.stat().st_mtime, reverse=True)
                if cands:
                    target_saves.append(cands[0])
            for sv in target_saves:
                c201 = sv / "computercraft" / "computer" / "201"
                c202 = sv / "computercraft" / "computer" / "202"
                c201.mkdir(parents=True, exist_ok=True)
                c202.mkdir(parents=True, exist_ok=True)
                (c201 / "startup.lua").write_text(
                    'local m = peripheral.find("monitor")\n'
                    'if m then m.setTextScale(1); m.clear(); m.setCursorPos(1,1); m.write("OALGOCRAFT 26.4 OK") end\n'
                    'print("MegaTech_Hub startup OK")\n',
                    encoding="utf-8",
                )
                (c202 / "startup.lua").write_text(
                    'while true do\n'
                    '  if turtle.suckUp(1) then turtle.dropDown() end\n'
                    '  sleep(0.35)\n'
                    'end\n',
                    encoding="utf-8",
                )
                safe_print(f"  [CC:Tweaked] Seeded startup.lua for computers 201 & 202 in {sv.name}")
        except Exception as exc:  # noqa: BLE001
            safe_print(f"  [CC:Tweaked WARN] Failed seeding startup.lua: {exc}")

    # 4. Place schematic via schematic.build (fallback /place template ONLY if method missing).
    placement_method = "schematic.build"
    place_res = call_rpc(
        client,
        "schematic.build",
        {
            "name": name,
            "path": str(nbt_path),
            "originX": gx,
            "originY": floor_y,
            "originZ": gz,
            "x": gx,
            "y": floor_y,
            "z": gz,
            "origin": {"x": gx, "y": floor_y, "z": gz},
            "mode": "test",
            "postPlaceCmds": [],
        },
    )
    if place_res.method_missing:
        placement_method = "/place template"
        place_res = run_cmd(client, f"place template oalgolab:{name} {gx} {floor_y} {gz}")

    time.sleep(0.6)
    active_mods = _active_mod_tokens(mod)
    foreign_warns: list[dict[str, Any]] = []
    _, place_logs = fetch_logs_state(client, since=log_since, limit=250)
    place_log_errors = []
    for e in place_logs:
        lvl = str(e.get("level", "")).upper()
        msg = str(e.get("message", ""))
        if lvl in ("ERROR", "FATAL") or PLACEMENT_ERROR_RE.search(msg):
            if _is_attributed_log(e, active_mods):
                place_log_errors.append(e)
            else:
                foreign_warns.append({"phase": "build", "level": lvl, "logger": e.get("logger"), "message": msg[:300]})

    # Stream client chunks near the schematic so ClientLevel block_at never reads void_air.
    if gui_specs:
        g0 = gui_specs[0]
        probe_pos = (gx + int(g0.get("dx", 0)), floor_y + int(g0.get("dy", 0)), gz + int(g0.get("dz", 0)))
    elif machines_spec:
        m0 = machines_spec[0]
        probe_pos = (gx + int(m0.get("dx", 0)), floor_y + int(m0.get("dy", 0)), gz + int(m0.get("dz", 0)))
    else:
        probe_pos = (gx + sx // 2, floor_y, gz + sz // 2)
    _stream_client_chunks(client, gx, floor_y, gz, sx, sy, sz, probe_pos, timeout_s=3.0)

    # Audit placed block match BEFORE post_place_cmds alter NBT/blocks.
    vp_res = call_rpc(
        client,
        "schematic.verify_placed",
        {
            "name": name,
            "path": str(nbt_path),
            "originX": gx,
            "originY": floor_y,
            "originZ": gz,
            "x": gx,
            "y": floor_y,
            "z": gz,
            "origin": {"x": gx, "y": floor_y, "z": gz},
        },
    )
    vp_data = vp_res.data if (vp_res.ok and isinstance(vp_res.data, dict)) else {}
    matched = int(vp_data.get("matched") or vp_data.get("matchedBlocks") or 0)
    total = int(vp_data.get("total") or vp_data.get("totalBlocks") or 0)
    missing_blocks = vp_data.get("missingBlocks") or vp_data.get("mismatches") or []
    mismatched_blocks = vp_data.get("mismatchedBlocks") or []
    # D14-RC3: allow ONLY the verified TileEnergyPylon runtime transform
    # (minecraft:glass -> draconicevolution:structure_block directly above energy_pylon in d14_draconic_evolution_core).
    allowed_transforms = 0
    unexpected_mismatched = []
    for mm in (mismatched_blocks if isinstance(mismatched_blocks, list) else []):
        if (
            name == "d14_draconic_evolution_core"
            and isinstance(mm, dict)
            and mm.get("expected") == "minecraft:glass"
            and mm.get("actual") == "draconicevolution:structure_block"
            and int(mm.get("x", -999999)) == gx + 4
            and int(mm.get("y", -999999)) == floor_y + 1
            and int(mm.get("z", -999999)) in (gz + 8, gz + 10)
        ):
            allowed_transforms += 1
        else:
            unexpected_mismatched.append(mm)
    verify_placed_ok = False
    if vp_res.ok and total > 0:
        verify_placed_ok = (matched + allowed_transforms == total) and (len(missing_blocks) == 0) and (len(unexpected_mismatched) == 0)
    elif vp_res.method_missing:
        # If server lacks schematic.verify_placed, do NOT pretend it matched.
        verify_placed_ok = False

    placement_ok = bool(place_res.ok) and len(place_log_errors) == 0 and verify_placed_ok
    result["placement"] = {
        "method": placement_method,
        "ok": placement_ok,
        "rpc_ok": place_res.ok,
        "rpc_error": place_res.error,
        "verify_placed_ok": verify_placed_ok,
        "verify_placed_error": vp_res.error,
        "matched": matched,
        "total": total,
        "allowed_transforms": allowed_transforms,
        "ratio": round((matched + allowed_transforms) / total, 4) if total > 0 else 0.0,
        "missing_blocks": missing_blocks[:50] if isinstance(missing_blocks, list) else missing_blocks,
        "mismatched_blocks": unexpected_mismatched[:50],
        "mismatched_blocks_raw": mismatched_blocks[:50] if isinstance(mismatched_blocks, list) else mismatched_blocks,
        "placement_log_errors": [
            {"level": e.get("level"), "message": str(e.get("message", ""))[:300]}
            for e in place_log_errors[:20]
        ],
    }

    # 5. Execute post_place_cmds with coordinate substitution & per-command log audit.
    post_cmd_results: list[dict[str, Any]] = []
    post_place_ok = True
    for raw_cmd in post_cmds:
        resolved = substitute_coords(raw_cmd, gx, floor_y, gz)
        cmd_log_since, _ = fetch_logs_state(client, since=0, limit=1)
        cres = run_cmd(client, resolved)
        time.sleep(0.15)
        _, cmd_logs = fetch_logs_state(client, since=cmd_log_since, limit=100)
        cmd_bad = []
        for e in cmd_logs:
            lvl = str(e.get("level", "")).upper()
            msg = str(e.get("message", ""))
            if lvl in ("ERROR", "FATAL") or PLACEMENT_ERROR_RE.search(msg):
                if _is_attributed_log(e, active_mods):
                    cmd_bad.append(e)
                else:
                    foreign_warns.append({"phase": "post_place_cmds", "cmd": resolved, "level": lvl, "logger": e.get("logger"), "message": msg[:300]})
        already_target = False
        if cmd_bad and all("could not set the block" in str(e.get("message", "")).lower() for e in cmd_bad):
            if _verify_setblock_noop(client, resolved):
                already_target = True
                cmd_bad = []
        ok_cmd = bool(cres.ok) and not cmd_bad
        if not ok_cmd:
            post_place_ok = False
        post_cmd_results.append({
            "raw": raw_cmd,
            "cmd": resolved,
            "ok": ok_cmd,
            "already_target_block": already_target,
            "bad_logs": [{"level": e.get("level"), "message": str(e.get("message", ""))[:300]} for e in cmd_bad[:10]],
            "error": cres.error,
        })
    result["post_place_cmds"] = {
        "ok": post_place_ok,
        "commands": post_cmd_results,
        "log_errors": [b for c in post_cmd_results for b in c.get("bad_logs", [])][:20],
    }

    # 6. Execute post_place_right_clicks (e.g. Draconic stabilizer, Chunk Loader sneak ownership claim).
    click_results: list[dict[str, Any]] = []
    for rc in post_clicks:
        rx = gx + int(rc.get("dx", 0))
        ry = floor_y + int(rc.get("dy", 0))
        rz = gz + int(rc.get("dz", 0))
        rface = str(rc.get("face") or "+Z")
        rclicks = int(rc.get("clicks") or 1)
        rc_sneak = bool(rc.get("sneak", False))
        rc_expect = (not rc_sneak) and bool(rc.get("expect_screen", False))
        sx_r, sy_r, sz_r, ax_r, ay_r, az_r = compute_face_standoff(rx, ry, rz, rface, floor_y)
        teleport_and_aim(client, sx_r, sy_r, sz_r, ax_r, ay_r, az_r, settle=0.15)
        cres = call_rpc(
            client,
            "block.interact",
            {
                "x": rx,
                "y": ry,
                "z": rz,
                "face": FACE_TO_MC.get(rface, "south"),
                "clicks": rclicks,
                "assembleClicks": rclicks,
                "assemble_clicks": rclicks,
                "sneak": rc_sneak,
                "allowSneak": rc_sneak,
                "expectScreen": rc_expect,
                "waitScreenTicks": 5,
                "waitTicks": 5,
            },
        )
        time.sleep(0.25)
        close_ui_safely(client)
        click_results.append(
            {
                "pos": [rx, ry, rz],
                "face": rface,
                "clicks": rclicks,
                "sneak": rc_sneak,
                "note": rc.get("note", ""),
                "ok": cres.ok,
                "error": cres.error,
            }
        )
        if not cres.ok:
            post_place_ok = False
    result["post_place_right_clicks"] = click_results

    # D14 Draconic Energy Core: click "Activate" button inside EnergyCoreGui$Screen so Tier 1 Core turns ON!
    if name == "d14_draconic_evolution_core":
        try:
            ec_x, ec_y, ec_z = gx + 4, floor_y + 2, gz + 12
            sx_e, sy_e, sz_e, ax_e, ay_e, az_e = compute_face_standoff(ec_x, ec_y, ec_z, "+Z", floor_y)
            teleport_and_aim(client, sx_e, sy_e, sz_e, ax_e, ay_e, az_e, settle=0.25)
            call_rpc(client, "block.interact", {"x": ec_x, "y": ec_y, "z": ec_z, "face": "south", "waitScreenTicks": 10})
            time.sleep(0.5)
            insp = call_rpc(client, "ui.inspect", {})
            if insp.ok and isinstance(insp.data, dict) and insp.data.get("open"):
                widgets = insp.data.get("widgets") or []
                # Brandon's Core ModularGui puts inventory panel (width=162) right below the Activate button.
                inv_panel = next((w for w in widgets if int(w.get("width", 0)) >= 150 and int(w.get("y", 0)) >= 80), None)
                if inv_panel:
                    ax_btn = int(inv_panel["x"]) + int(inv_panel["width"]) // 2
                    ay_btn = int(inv_panel["y"]) - 24
                else:
                    ax_btn, ay_btn = 213, 114
                call_rpc(client, "ui.click", {"x": ax_btn, "y": ay_btn, "button": 0})
                time.sleep(1.0)
                safe_print(f"  [DE Core] Clicked Activate button at ({ax_btn}, {ay_btn})")
            close_ui_safely(client)
        except Exception as exc:  # noqa: BLE001
            safe_print(f"  [DE Core WARN] Activate click failed: {exc}")

    # 7. Strict BEFORE -> WAIT -> AFTER machine verification.
    before_snaps: dict[int, dict[str, Any]] = {}
    for idx, mcheck in enumerate(machines_spec):
        mx = gx + int(mcheck.get("dx", 0))
        my = floor_y + int(mcheck.get("dy", 0))
        mz = gz + int(mcheck.get("dz", 0))
        before_snaps[idx] = snapshot_machine(client, mx, my, mz)

    java_verify_report: dict[str, Any] = {}
    machine_results: list[dict[str, Any]] = []
    if machines_spec:
        # Exercise native Java factory.verify RPC right after BEFORE snapshot so real NBT + Transfer API runs.
        check_payloads = [
            {
                "label": str(m.get("label") or ""),
                "dx": int(m.get("dx", 0)),
                "dy": int(m.get("dy", 0)),
                "dz": int(m.get("dz", 0)),
                "proof_type": str(m.get("proof_type") or ""),
                "nbt_path": str(m.get("nbt_path") or ""),
                "expected_item": str(m.get("expected_item") or ""),
                "direction": str(m.get("direction") or "increase"),
                "note": str(m.get("note") or ""),
                **({"blockstate_check": m["blockstate_check"]} if m.get("blockstate_check") else {}),
                **({"allow_equilibrated_min": float(m["allow_equilibrated_min"])} if m.get("allow_equilibrated_min") is not None else {}),
            }
            for m in machines_spec
        ]
        eff_jv_ticks = java_verify_ticks
        eff_settle_s = max(settle_seconds, 12.0) if name == "d14_avaritia_extended_tinkers" else settle_seconds
        jv_res = call_rpc(
            client,
            "factory.verify",
            {
                "originX": gx,
                "originY": floor_y,
                "originZ": gz,
                "x": gx,
                "y": floor_y,
                "z": gz,
                "origin": {"x": gx, "y": floor_y, "z": gz},
                "settleTicks": eff_jv_ticks,
                "waitTicks": eff_jv_ticks,
                "verifyGui": False,
                "includeSnapshots": True,
                "allowEquilibrated": any(m.get("allow_equilibrated_min") is not None for m in machines_spec),
                "checks": check_payloads,
            },
        )
        java_verify_report = {
            "ok": jv_res.ok,
            "error": jv_res.error,
            "data": jv_res.data if isinstance(jv_res.data, dict) else None,
        }

        elapsed_after_jv = eff_jv_ticks / 20.0
        remaining_initial = max(0.0, eff_settle_s - elapsed_after_jv)
        if remaining_initial > 0:
            time.sleep(remaining_initial)

        poll_deadline = time.monotonic() + max(0.0, max_wait_seconds - settle_seconds)
        eval_by_idx: dict[int, dict[str, Any]] = {}
        while True:
            all_now_pass = True
            for idx, mcheck in enumerate(machines_spec):
                if eval_by_idx.get(idx, {}).get("passed"):
                    continue
                mx = gx + int(mcheck.get("dx", 0))
                my = floor_y + int(mcheck.get("dy", 0))
                mz = gz + int(mcheck.get("dz", 0))
                after_snap = snapshot_machine(client, mx, my, mz)
                ev = evaluate_strict_proof(mcheck, before_snaps[idx], after_snap)
                ev["label"] = str(mcheck.get("label") or "")
                ev["pos"] = [mx, my, mz]
                ev["note"] = str(mcheck.get("note") or "")
                ev["status"] = "PASS" if ev["passed"] else "FAIL"
                eval_by_idx[idx] = ev
                if not ev["passed"]:
                    all_now_pass = False
            if all_now_pass or time.monotonic() >= poll_deadline:
                break
            time.sleep(poll_interval)

        # Attach Java factory.verify per-check verdict if returned (strict: NEVER overrides real failure with fake ok).
        jv_checks: list[dict[str, Any]] = []
        if isinstance(java_verify_report.get("data"), dict):
            raw_c = java_verify_report["data"].get("checks") or java_verify_report["data"].get("results") or []
            if isinstance(raw_c, list):
                jv_checks = [c for c in raw_c if isinstance(c, dict)]

        for idx, mcheck in enumerate(machines_spec):
            ev = eval_by_idx[idx]
            jv_match = None
            for jc in jv_checks:
                if jc.get("label") == mcheck.get("label"):
                    jv_match = jc
                    break
            if jv_match is not None:
                v_obj = jv_match.get("verdict") if isinstance(jv_match.get("verdict"), dict) else jv_match
                ev["java_verify"] = {
                    "passed": bool(jv_match.get("passed") or jv_match.get("ok")),
                    "reason": str(v_obj.get("reason") or v_obj.get("detail") or ""),
                    "before": v_obj.get("before") if "before" in v_obj else v_obj.get("beforeValue"),
                    "after": v_obj.get("after") if "after" in v_obj else v_obj.get("afterValue"),
                }
                # Cross-check: if our snapshot parser missed a capability key that Java verified with a genuine boolean pass,
                # preserve transparency by recording BOTH verdicts; only trust Java verify if our evaluator did NOT find
                # an explicit contradiction (e.g. unchanged item count 0 -> 0 or air block).
                if not ev["passed"] and ev["java_verify"]["passed"]:
                    r_low = str(ev.get("reason") or "").lower()
                    explicit_unchanged = "unavailable" not in r_low and "missing" not in r_low
                    if explicit_unchanged:
                        ev["verdict_note"] = "java_verify passed while python strict delta did not — kept FAIL for zero-fake-pass audit"
                    else:
                        ev["passed"] = True
                        ev["status"] = "PASS"
                        ev["verdict_note"] = "accepted java_verify real Transfer API/NBT pass (python lacked key)"
            machine_results.append(ev)

    all_machines_ok = all(m["passed"] for m in machine_results)
    result["java_verify_ok"] = java_verify_report.get("ok") if machines_spec else None
    result["java_verify_error"] = java_verify_report.get("error", "") if machines_spec else ""
    result["machines"] = machine_results
    result["machines_passed"] = sum(1 for m in machine_results if m["passed"])
    result["machines_total"] = len(machine_results)

    # 8. Capture unobstructed elevated overview PNG.
    close_ui_safely(client)
    call_rpc(client, "input.hotbar", {"slot": 8})
    cx = gx + sx / 2.0
    cy = floor_y + sy / 2.0
    cz = gz + sz / 2.0
    scale_bump = 1.25 if name == "d13_ironfurnaces_storage_vault" else 1.0
    dist = (max(sx, sz) * 0.90 + 6.5) * scale_bump
    ov_x = cx - dist * 0.42
    ov_z = gz + sz + max(6.5, max(sx, sz) * 0.55) * scale_bump
    ov_y = max(floor_y + sy + 5.5, floor_y + dist * 0.65)
    run_cmd(client, "effect give @s minecraft:slow_falling 20 0 true")
    teleport_and_aim(client, ov_x, ov_y, ov_z, cx, cy, cz, settle=0.85)
    overview_shot = capture_png(client, out_dir / f"{name}.png")
    run_cmd(client, "effect clear @s minecraft:slow_falling")
    result["overview_screenshot"] = overview_shot

    # 9. Open & inspect every gui_targets screen.
    gui_dir = out_dir / "gui"
    gui_results: list[dict[str, Any]] = []
    for gt in gui_specs:
        gui_results.append(test_gui_target(client, name, gx, floor_y, gz, gt, gui_dir))
    all_guis_ok = all(g["passed"] for g in gui_results)
    result["gui_targets"] = gui_results
    result["guis_passed"] = sum(1 for g in gui_results if g["passed"])
    result["guis_total"] = len(gui_results)

    # 10. Collect log & error deltas for this factory.
    _, all_logs_delta = fetch_logs_state(client, since=log_since, limit=1000)
    log_errors_delta = [
        {"seq": e.get("seq"), "level": e.get("level"), "logger": e.get("logger"), "message": str(e.get("message", ""))[:400]}
        for e in all_logs_delta
        if str(e.get("level", "")).upper() in ("ERROR", "FATAL")
    ]
    warn_count = sum(1 for e in all_logs_delta if str(e.get("level", "")).upper() == "WARN")
    errors_after = fetch_errors_snapshot(client)
    errors_delta = diff_errors(errors_before, errors_after)

    result["foreign_mod_warns"] = foreign_warns
    result["errors_delta_count"] = len(errors_delta)
    result["errors_delta"] = errors_delta[:50]
    result["log_errors_delta_count"] = len(log_errors_delta)
    result["log_errors_delta"] = log_errors_delta[:50]
    result["log_warns_delta_count"] = warn_count

    # 11. Strict final factory verdict.
    reasons: list[str] = []
    if not placement_ok:
        reasons.append(f"placement failed ({matched}/{total})")
    if not post_place_ok:
        reasons.append("post_place_cmds or right_clicks failed")
    for m in machine_results:
        if not m["passed"]:
            reasons.append(f"machine FAIL [{m.get('label', '')}]: {m.get('reason', '')}")
    for g in gui_results:
        if not g["passed"]:
            reasons.append(f"gui FAIL [{g.get('label', '')}]: {g.get('reason', '')}")
    if not bool(overview_shot.get("ok")):
        reasons.append(f"overview screenshot failed: {overview_shot.get('error', '')}")
    if errors_delta:
        reasons.append(f"{len(errors_delta)} new CrashShield error(s)")
    passed = not reasons
    result["passed"] = passed
    result["status"] = ("PASS" if machines_spec else "PASS_PLACEMENT_ONLY") if passed else "FAIL"
    result["reasons"] = reasons
    result["duration_s"] = round(time.monotonic() - t0, 2)
    result["duration_seconds"] = result["duration_s"]

    safe_print(
        f"  [{result['status']}] place={'OK' if placement_ok else 'FAIL'}({matched}/{total}) "
        f"cmds={'OK' if post_place_ok else 'FAIL'} "
        f"machines={result['machines_passed']}/{result['machines_total']} "
        f"guis={result['guis_passed']}/{result['guis_total']} "
        f"shot={'OK' if overview_shot.get('ok') else 'FAIL'} "
        f"errs={len(errors_delta)} log_errs={len(log_errors_delta)} "
        f"({result['duration_s']}s)"
    )
    for m in machine_results:
        if not m["passed"]:
            safe_print(f"    MACHINE FAIL: {m['label']} -> {m.get('reason')}")
    for g in gui_results:
        if not g["passed"]:
            safe_print(f"    GUI FAIL: {g['label']} -> {g.get('reason')}")

    return result


def write_report(out_dir: Path, report: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "report.json"
    tmp = report_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, report_path)
    return report_path


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Strict zero-fake-pass live QA for Districts D12-D14 (11 schematics)."
    )
    p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    p.add_argument("--schematics-dir", type=Path, default=DEFAULT_SCHEMATICS_DIR)
    p.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    p.add_argument("--game-dir", type=str, default=None, help="MC gameDir containing .oalgomind-session.json")
    p.add_argument("--only", type=str, default=None, help="Comma-separated schematic name(s) or district (D12/D13/D14)")
    p.add_argument("--settle-seconds", type=float, default=10.0)
    p.add_argument("--max-wait-seconds", type=float, default=24.0)
    p.add_argument("--poll-interval", type=float, default=2.0)
    p.add_argument("--java-verify-ticks", type=int, default=80)
    p.add_argument("--timeout", type=float, default=45.0)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    try:
        schematics = load_schematics(args.manifest, args.only)
        manifest_meta = json.loads(args.manifest.read_text(encoding="utf-8"))
        floor_y = int(manifest_meta.get("floor_y", -60))
    except Exception as exc:  # noqa: BLE001
        safe_print(f"[ERROR] Failed loading manifest: {exc}")
        return 2

    safe_print(
        f"[INFO] Connecting to live OalgoMind session for {len(schematics)} schematic(s) "
        f"(districts D12-D14, floor_y={floor_y})..."
    )
    try:
        client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=args.timeout)
        health = client.health()
    except Exception as exc:  # noqa: BLE001
        safe_print(f"[ERROR] Cannot connect to OalgoMind bridge: {exc}")
        return 2

    if isinstance(health, dict) and health.get("ok") is False:
        safe_print(f"[ERROR] OalgoMind /health returned not ok: {health}")
        return 2

    # Clean daytime superflat conditions for visual inspection and solar machines.
    run_cmd(client, "gamemode creative @s")
    run_cmd(client, "time set 1000")
    run_cmd(client, "weather clear")

    t_start = time.monotonic()
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    report: dict[str, Any] = {
        "schema_version": 2,
        "suite": "qa_factories_d12_d14",
        "districts": list(TARGET_DISTRICTS),
        "only_filter": [t.strip() for t in args.only.split(",") if t.strip()] if args.only else [],
        "manifest_path": str(args.manifest),
        "out_dir": str(args.out_dir),
        "floor_y": floor_y,
        "started_at": started_at,
        "updated_at": started_at,
        "finished_at": started_at,
        "duration_s": 0.0,
        "overall_status": "FAIL",
        "factories": [],
        "summary": {},
    }

    try:
        for spec in schematics:
            f_res = run_factory_qa(
                client=client,
                spec=spec,
                floor_y=floor_y,
                schematics_dir=args.schematics_dir,
                out_dir=args.out_dir,
                settle_seconds=args.settle_seconds,
                max_wait_seconds=args.max_wait_seconds,
                poll_interval=args.poll_interval,
                java_verify_ticks=args.java_verify_ticks,
            )
            report["factories"].append(f_res)
            write_report(args.out_dir, report)
    finally:
        try:
            close_ui_safely(client)
        except Exception:  # noqa: BLE001
            pass
        try:
            run_cmd(client, "effect clear @s minecraft:slow_falling")
        except Exception:  # noqa: BLE001
            pass
        try:
            client.stop_input()
        except Exception:  # noqa: BLE001
            pass

    factories = report["factories"]
    passed_count = sum(1 for f in factories if f.get("status") == "PASS")
    place_only_count = sum(1 for f in factories if f.get("status") == "PASS_PLACEMENT_ONLY")
    failed_count = sum(1 for f in factories if f.get("status") == "FAIL")
    by_district: dict[str, dict[str, int]] = {}
    for f in factories:
        d = f["district"]
        entry = by_district.setdefault(d, {"passed": 0, "passed_placement_only": 0, "failed": 0, "total": 0})
        entry["total"] += 1
        if f.get("status") == "PASS":
            entry["passed"] += 1
        elif f.get("status") == "PASS_PLACEMENT_ONLY":
            entry["passed_placement_only"] += 1
        else:
            entry["failed"] += 1

    now_s = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    all_passed = failed_count == 0 and len(factories) == len(schematics)
    report["updated_at"] = now_s
    report["finished_at"] = now_s
    report["duration_s"] = round(time.monotonic() - t_start, 2)
    report["overall_status"] = "PASS" if all_passed else "FAIL"
    report["summary"] = {
        "total": len(factories),
        "passed": passed_count,
        "passed_placement_only": place_only_count,
        "failed": failed_count,
        "all_passed": all_passed,
        "machines_passed": sum(int(f.get("machines_passed", 0)) for f in factories),
        "machines_total": sum(int(f.get("machines_total", 0)) for f in factories),
        "machines_failed": sum(int(f.get("machines_total", 0)) - int(f.get("machines_passed", 0)) for f in factories),
        "guis_passed": sum(int(f.get("guis_passed", 0)) for f in factories),
        "guis_total": sum(int(f.get("guis_total", 0)) for f in factories),
        "guis_failed": sum(int(f.get("guis_total", 0)) - int(f.get("guis_passed", 0)) for f in factories),
        "guis_no_gui_block": sum(1 for f in factories for g in f.get("gui_targets", []) if g.get("no_gui_block")),
        "errors_delta_total": sum(int(f.get("errors_delta_count", 0)) for f in factories),
        "log_errors_delta_total": sum(int(f.get("log_errors_delta_count", 0)) for f in factories),
        "by_district": by_district,
    }
    report_path = write_report(args.out_dir, report)
    safe_print(
        f"\n[DONE] D12-D14 QA: {passed_count}/{len(factories)} factories PASS | "
        f"machines {report['summary']['machines_passed']}/{report['summary']['machines_total']} | "
        f"guis {report['summary']['guis_passed']}/{report['summary']['guis_total']} | "
        f"report={report_path}"
    )
    return 0 if report["summary"]["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
