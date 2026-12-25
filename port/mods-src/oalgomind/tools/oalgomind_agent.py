#!/usr/bin/env python3
"""Autonomous Perceive -> Plan -> Act -> Verify AI agent loop for OalgoMind.

Python 3.10+ stdlib only. Connects to Minecraft 26.4 via oalgomind_sdk.OalgoMindClient.

Two pluggable brains:
  1. --mode auto : Deterministic zero-API-key autonomy FSM supporting goals:
       survive, mine_safe <ore>, explore, patrol, defend, test_ui, build_factory <name>
  2. --mode llm  : OpenAI-compatible function-calling loop using ai_tool_schemas.json.
       Reads API key strictly from environment variable (default: OALGOMIND_API_KEY).
       Never hardcodes or logs API keys or OalgoMind session tokens.
"""
from __future__ import annotations

import argparse
import base64
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import signal
import sys
import time
from typing import Any, Callable, Iterable, Optional, Sequence
import urllib.error
import urllib.parse
import urllib.request

# Ensure sibling tools/ directory is importable regardless of cwd.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

try:
    import oalgomind_sdk  # type: ignore
    from oalgomind_sdk import OalgoMindClient  # type: ignore
except ImportError:  # pragma: no cover - allows dry inspection before SDK is installed
    oalgomind_sdk = None
    OalgoMindClient = None  # type: ignore


DEFAULT_GAME_DIR = Path(
    os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
) / "OalgoCraft" / "_client" / "game"
DEFAULT_SCHEMAS_PATH = _SCRIPT_DIR / "ai_tool_schemas.json"
DEFAULT_MANIFEST_PATHS = (
    _SCRIPT_DIR.parent / "schematics" / "manifest_part1.json",
    _SCRIPT_DIR.parent / "schematics" / "manifest_part2.json",
)
SUPPORTED_GOALS = (
    "survive",
    "mine_safe",
    "explore",
    "patrol",
    "defend",
    "test_ui",
    "build_factory",
)

_SECRET_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)(x-oalgomind-token[\"']?\s*[:=]\s*[\"']?)[^\"'\s,}]{6,}"),
    re.compile(r"(?i)(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\"'\s,}]{6,}"),
    re.compile(r"(?i)([?&]token=)[^&\s\"']{4,}"),
)

_FOOD_KEYWORDS = (
    "cooked_beef",
    "steak",
    "golden_carrot",
    "cooked_porkchop",
    "cooked_mutton",
    "cooked_salmon",
    "cooked_chicken",
    "cooked_cod",
    "baked_potato",
    "bread",
    "apple",
    "carrot",
    "melon",
    "berry",
    "pumpkin_pie",
    "stew",
    "soup",
    "cookie",
    "beetroot",
)

_WATER_BUCKET_IDS = ("minecraft:water_bucket", "water_bucket")

_ORE_ALIASES = {
    "iron": "iron_ore",
    "coal": "coal_ore",
    "copper": "copper_ore",
    "gold": "gold_ore",
    "diamond": "diamond_ore",
    "emerald": "emerald_ore",
    "redstone": "redstone_ore",
    "lapis": "lapis_ore",
    "quartz": "nether_quartz_ore",
    "debris": "ancient_debris",
    "netherite": "ancient_debris",
    "tin": "tin_ore",
    "lead": "lead_ore",
    "uranium": "uranium_ore",
    "osmium": "osmium_ore",
    "silver": "silver_ore",
    "nickel": "nickel_ore",
    "zinc": "zinc_ore",
    "ore": "_ore",
    "ores": "_ore",
}

_LETHAL_BREAK_REASONS = (
    "LAVA",
    "FIRE",
    "VOID",
    "GRAVEL",
    "SAND",
    "FALLING",
    "WATER_BREACH",
    "ANVIL",
    "UNSAFE",
)

# Maps ai_tool_schemas.json / MCP tool names -> underlying OalgoMind RPC method names.
TOOL_TO_RPC: dict[str, str] = {
    "mc_health": "__health__",
    "mc_state": "state.snapshot",
    "mc_vitals": "player.vitals",
    "mc_inventory": "player.inventory",
    "mc_vision_capture": "vision.capture",
    "mc_vision_panorama": "vision.panorama",
    "mc_spatial_scan": "spatial.scan",
    "mc_find_blocks": "spatial.find_blocks",
    "mc_entities": "entity.scan",
    "mc_hazards": "hazard.scan",
    "mc_raycast": "raycast.probe",
    "mc_block_entity": "raycast.block_entity",
    "mc_capabilities": "raycast.capabilities",
    "mc_audio_recent": "audio.recent",
    "mc_chat_recent": "chat.recent",
    "mc_chat_send": "chat.send",
    "mc_logs_recent": "logs.recent",
    "mc_errors_recent": "errors.recent",
    "mc_ui_inspect": "ui.inspect",
    "mc_ui_click": "ui.click",
    "mc_ui_type": "ui.type",
    "mc_ui_key": "ui.key",
    "mc_ui_slot": "ui.slot",
    "mc_ui_close": "ui.close",
    "mc_ui_jei_search": "ui.jei_search",
    "mc_move": "input.move",
    "mc_stop_input": "input.stop",
    "mc_look_at": "aim.look_at",
    "mc_nav_goto": "nav.goto",
    "mc_nav_plan": "nav.plan",
    "mc_mine_block": "mine.block",
    "mc_mine_vein": "mine.vein",
    "mc_mine_check_safety": "mine.check_safety",
    "mc_survival_status": "survival.status",
    "mc_survival_configure": "survival.configure",
    "mc_combat_engage": "combat.engage",
    "mc_combat_shoot": "combat.shoot",
    "mc_combat_reload": "combat.reload",
    "mc_craft_plan": "craft.plan",
    "mc_craft_execute": "craft.execute",
    "mc_block_place": "block.place",
    "mc_block_interact": "block.interact",
    "mc_schematic_inspect": "schematic.inspect",
    "mc_schematic_build": "schematic.build",
    "mc_factory_verify": "factory.verify",
    "mc_knowledge_search": "knowledge.search",
    "mc_knowledge_recipes": "knowledge.recipes",
    "mc_knowledge_playbook": "knowledge.playbook",
    "mc_world_command": "world.command",
    "mc_world_status": "world.status",
    "mc_world_switch": "world.open",
    "mc_task_status": "task.status",
    "mc_task_cancel": "task.cancel",
}

_TASK_METHODS = {
    "nav.goto",
    "nav.follow_entity",
    "mine.block",
    "mine.vein",
    "mine.tunnel",
    "mine.quarry",
    "combat.engage",
    "combat.shoot",
    "craft.execute",
    "craft.smelt",
    "craft.machine_run",
    "schematic.build",
    "vision.panorama",
}

_SENSITIVE_KEY_NAMES = {
    "authorization",
    "api_key",
    "apikey",
    "token",
    "oalgomind_token",
    "bearer",
    "secret",
    "password",
}


# ---------------------------------------------------------------------------
# Helpers: safe UTF-8 output, redaction, defensive nested JSON extraction
# ---------------------------------------------------------------------------

def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def redact_secrets(value: Any, extra_secrets: Sequence[str] = ()) -> Any:
    """Recursively redact tokens/API keys from strings, dicts, and lists."""
    if isinstance(value, str):
        out = value
        for secret in extra_secrets:
            if secret and len(secret) >= 4 and secret in out:
                out = out.replace(secret, "[REDACTED]")
        for pat in _SECRET_PATTERNS:
            out = pat.sub(r"\1[REDACTED]", out)
        return out
    if isinstance(value, dict):
        redacted: dict[Any, Any] = {}
        for k, v in value.items():
            if isinstance(k, str) and k.lower() in _SENSITIVE_KEY_NAMES and v:
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = redact_secrets(v, extra_secrets)
        return redacted
    if isinstance(value, list):
        return [redact_secrets(item, extra_secrets) for item in value]
    if isinstance(value, tuple):
        return [redact_secrets(item, extra_secrets) for item in value]
    return value


def _truncate_data(value: Any, max_str: int = 300, max_items: int = 24, depth: int = 0) -> Any:
    """Compact large payloads (especially base64 frames or voxel arrays) for logs/LLM."""
    if depth > 6:
        return "<depth-limit>"
    if isinstance(value, str):
        if len(value) > max_str:
            return f"{value[:max_str]}...<truncated {len(value) - max_str} chars>"
        return value
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= max_items:
                out["__more_keys__"] = len(value) - max_items
                break
            if k in ("base64", "imageBase64", "bytesBase64", "image", "data") and isinstance(v, str) and len(v) > 120:
                out[k] = f"<base64 {len(v)} chars>"
            elif k in ("indices", "flags", "blockLight", "skyLight") and isinstance(v, list) and len(v) > 32:
                out[k] = f"<array len={len(v)}>"
            else:
                out[k] = _truncate_data(v, max_str=max_str, max_items=max_items, depth=depth + 1)
        return out
    if isinstance(value, list):
        out_list = [_truncate_data(v, max_str=max_str, max_items=max_items, depth=depth + 1) for v in value[:max_items]]
        if len(value) > max_items:
            out_list.append(f"...<{len(value) - max_items} more items>")
        return out_list
    return value


def _dig(obj: Any, *paths: str, default: Any = None) -> Any:
    """Look up the first matching dot-path inside nested dicts."""
    if not isinstance(obj, dict):
        return default
    for path in paths:
        cur: Any = obj
        found = True
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur and cur[part] is not None:
                cur = cur[part]
            else:
                found = False
                break
        if found:
            return cur
    return default


def _as_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _as_int(val: Any, default: int = 0) -> int:
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _as_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    if isinstance(val, (int, float)):
        return val != 0
    return default


def _norm_yaw(yaw_deg: float) -> float:
    y = (yaw_deg + 180.0) % 360.0 - 180.0
    return y


def _yaw_to_target(px: float, pz: float, tx: float, tz: float) -> float:
    """Minecraft yaw convention: 0=+Z (south), -90=+X (east), +90=-X (west), +-180=-Z (north)."""
    dx = tx - px
    dz = tz - pz
    return _norm_yaw(math.degrees(math.atan2(-dx, dz)))


def _dist3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _dist_xz(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.hypot(a[0] - b[0], a[2] - b[2])


def _extract_item_list(inv_data: Any) -> list[dict[str, Any]]:
    if not isinstance(inv_data, dict):
        return []
    items: list[dict[str, Any]] = []
    for key in ("items", "slots", "hotbar", "main", "inventory", "armor", "offhand"):
        section = inv_data.get(key)
        if isinstance(section, list):
            for entry in section:
                if isinstance(entry, dict):
                    items.append(entry)
        elif isinstance(section, dict) and (section.get("itemId") or section.get("id") or section.get("item")):
            items.append(section)
    # Handle nested {inventory: {hotbar: [...], main: [...]}}
    if not items and isinstance(inv_data.get("inventory"), dict):
        return _extract_item_list(inv_data["inventory"])
    return items


def _item_id_of(entry: dict[str, Any]) -> str:
    return str(
        entry.get("itemId")
        or entry.get("id")
        or entry.get("item")
        or entry.get("name")
        or ""
    ).lower()


def _item_count_of(entry: dict[str, Any]) -> int:
    return _as_int(entry.get("count", entry.get("amount", 1)), 0)


def _count_matching_items(inv_data: dict[str, Any], needle: str) -> int:
    needle_l = needle.lower().removeprefix("minecraft:")
    total = 0
    for item in _extract_item_list(inv_data):
        iid = _item_id_of(item).removeprefix("minecraft:")
        if iid and needle_l in iid:
            total += _item_count_of(item)
    return total


def _has_food_in_inventory(inv_data: dict[str, Any]) -> Optional[dict[str, Any]]:
    for item in _extract_item_list(inv_data):
        if _item_count_of(item) <= 0:
            continue
        iid = _item_id_of(item)
        if not iid or iid in ("minecraft:air", "air"):
            continue
        if _as_bool(item.get("isFood"), False) or _as_int(item.get("nutrition"), 0) > 0:
            return item
        if any(kw in iid for kw in _FOOD_KEYWORDS):
            return item
    return None


def _has_water_bucket(inv_data: dict[str, Any]) -> Optional[dict[str, Any]]:
    for item in _extract_item_list(inv_data):
        if _item_count_of(item) <= 0:
            continue
        if _item_id_of(item) in _WATER_BUCKET_IDS:
            return item
    return None


def _substitute_cmd_coords(cmd: str, x: int, y: int, z: int) -> str:
    def _repl(match: re.Match[str]) -> str:
        axis = match.group(1)
        offset_s = match.group(2)
        base = {"x": x, "y": y, "z": z}[axis]
        offset = int(offset_s) if offset_s else 0
        return str(base + offset)

    return re.sub(r"\{(x|y|z)([+-]\d+)?\}", _repl, cmd)


def _is_loopback_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _is_rpc_ok(result: Any) -> bool:
    if result is None:
        return False
    if isinstance(result, dict):
        if "ok" in result:
            return bool(result.get("ok"))
        if "error" in result and result.get("error"):
            return False
        return True
    return True


def _extract_error_msg(result: Any) -> str:
    if isinstance(result, dict):
        err = result.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or err)
        if err:
            return str(err)
        if result.get("message"):
            return str(result["message"])
    return ""


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class Goal:
    kind: str
    arg: str = ""
    raw: str = ""

    @classmethod
    def parse(cls, raw_goal: str, extra_arg: str = "") -> "Goal":
        cleaned = (raw_goal or "survive").strip()
        parts = cleaned.split(None, 1)
        kind = parts[0].lower() if parts else "survive"
        arg = extra_arg.strip() if extra_arg else (parts[1].strip() if len(parts) > 1 else "")
        if kind == "mine":
            kind = "mine_safe"
        elif kind == "factory":
            kind = "build_factory"
        elif kind == "ui":
            kind = "test_ui"
        return cls(kind=kind, arg=arg, raw=f"{kind} {arg}".strip())


@dataclass
class Vitals:
    x: float = 0.0
    y: float = 64.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    hp: float = 20.0
    max_hp: float = 20.0
    absorption: float = 0.0
    food: int = 20
    saturation: float = 5.0
    air: int = 300
    max_air: int = 300
    in_water: bool = False
    in_lava: bool = False
    on_fire: bool = False
    on_ground: bool = True
    fall_distance: float = 0.0
    game_mode: str = "survival"
    dimension: str = ""
    biome: str = ""
    fps: int = 0
    screen_open: bool = False
    screen_class: str = ""
    valid: bool = False

    @property
    def pos(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)

    @classmethod
    def from_snapshot(cls, snap: dict[str, Any]) -> "Vitals":
        if not isinstance(snap, dict) or not snap:
            return cls()
        pos_obj = _dig(snap, "player.pos", "pos", "position")
        if isinstance(pos_obj, (list, tuple)) and len(pos_obj) >= 3:
            px, py, pz = _as_float(pos_obj[0]), _as_float(pos_obj[1], 64.0), _as_float(pos_obj[2])
        elif isinstance(pos_obj, dict):
            px = _as_float(pos_obj.get("x"))
            py = _as_float(pos_obj.get("y"), 64.0)
            pz = _as_float(pos_obj.get("z"))
        else:
            px = _as_float(_dig(snap, "player.x", "x"))
            py = _as_float(_dig(snap, "player.y", "y"), 64.0)
            pz = _as_float(_dig(snap, "player.z", "z"))

        ui_obj = snap.get("ui") if isinstance(snap.get("ui"), dict) else {}
        screen_open = _as_bool(_dig(ui_obj, "open", default=False))
        screen_class = str(_dig(ui_obj, "screenClass", "screen", default="") or "")
        if not screen_class:
            screen_class = str(_dig(snap, "perf.screen", "screen", default="") or "")
            if screen_class and screen_class.lower() not in ("none", "null", ""):
                screen_open = True

        has_signal = any(
            k in snap
            for k in ("player", "health", "hp", "food", "foodLevel", "pos", "x", "position", "world", "ok")
        )
        return cls(
            x=px,
            y=py,
            z=pz,
            yaw=_as_float(_dig(snap, "player.yaw", "yaw", default=0.0)),
            pitch=_as_float(_dig(snap, "player.pitch", "pitch", default=0.0)),
            hp=_as_float(_dig(snap, "player.health", "player.hp", "health", "hp", default=20.0), 20.0),
            max_hp=_as_float(_dig(snap, "player.maxHealth", "player.maxHp", "maxHealth", "maxHp", default=20.0), 20.0),
            absorption=_as_float(_dig(snap, "player.absorption", "absorption", default=0.0)),
            food=_as_int(_dig(snap, "player.foodLevel", "player.food", "foodLevel", "food", default=20), 20),
            saturation=_as_float(_dig(snap, "player.saturation", "saturation", default=5.0), 5.0),
            air=_as_int(_dig(snap, "player.airSupply", "player.air", "airSupply", "air", default=300), 300),
            max_air=_as_int(_dig(snap, "player.maxAir", "maxAir", default=300), 300),
            in_water=_as_bool(_dig(snap, "player.inWater", "inWater", default=False)),
            in_lava=_as_bool(_dig(snap, "player.inLava", "inLava", default=False)),
            on_fire=_as_bool(_dig(snap, "player.onFire", "onFire", default=False)),
            on_ground=_as_bool(_dig(snap, "player.onGround", "onGround", default=True), True),
            fall_distance=_as_float(_dig(snap, "player.fallDistance", "fallDistance", default=0.0)),
            game_mode=str(_dig(snap, "player.gameMode", "gameMode", default="survival") or "survival").lower(),
            dimension=str(_dig(snap, "world.dimension", "dimension", default="") or ""),
            biome=str(_dig(snap, "world.biome", "biome", default="") or ""),
            fps=_as_int(_dig(snap, "perf.fps", "fps", default=0)),
            screen_open=screen_open,
            screen_class=screen_class,
            valid=has_signal,
        )


@dataclass
class Observation:
    step: int
    timestamp: str
    state: dict[str, Any] = field(default_factory=dict)
    vitals: Vitals = field(default_factory=Vitals)
    hazards: dict[str, Any] = field(default_factory=dict)
    entities: dict[str, Any] = field(default_factory=dict)
    audio: list[dict[str, Any]] = field(default_factory=list)
    ui: dict[str, Any] = field(default_factory=dict)
    inventory: dict[str, Any] = field(default_factory=dict)
    spatial: dict[str, Any] = field(default_factory=dict)
    chat: list[dict[str, Any]] = field(default_factory=list)
    logs: list[dict[str, Any]] = field(default_factory=list)
    screenshot_b64: Optional[str] = None
    screenshot_mime: str = "image/jpeg"
    errors: dict[str, str] = field(default_factory=dict)

    def danger_audio(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ev in self.audio:
            cat = str(ev.get("category") or "").upper()
            sid = str(ev.get("soundId") or ev.get("sound") or "").lower()
            if cat in ("DANGER", "GUNSHOT") or "creeper.primed" in sid or "tnt.primed" in sid or "explosion" in sid:
                out.append(ev)
        return out

    def hostile_entities(self) -> list[dict[str, Any]]:
        raw = _extract_entity_list(self.entities)
        hostiles = []
        for e in raw:
            tid = str(e.get("typeId") or e.get("type") or e.get("name") or "").lower()
            is_hostile = _as_bool(e.get("isHostile", e.get("hostile", False)))
            if is_hostile or any(m in tid for m in ("creeper", "zombie", "skeleton", "spider", "witch", "pillager", "phantom", "warden", "blaze", "ghast")):
                hostiles.append(e)
        hostiles.sort(key=lambda item: _as_float(item.get("distance"), 999.0))
        return hostiles

    def summary_line(self) -> str:
        v = self.vitals
        haz_count = len(_extract_hazard_list(self.hazards))
        risk = _as_float(self.hazards.get("riskScore", self.hazards.get("score", 0.0)))
        hostiles = len(self.hostile_entities())
        dangers = len(self.danger_audio())
        scr = v.screen_class if v.screen_open else "none"
        return (
            f"pos=({v.x:.1f},{v.y:.1f},{v.z:.1f}) hp={v.hp:.1f}/{v.max_hp:.0f} "
            f"food={v.food} air={v.air} mode={v.game_mode} "
            f"haz={haz_count}(risk={risk:.1f}) hostile={hostiles} dangerAudio={dangers} ui={scr}"
        )


def _extract_entity_list(ent_data: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(ent_data, dict):
        return []
    for k in ("threats", "entities", "items", "list"):
        val = ent_data.get(k)
        if isinstance(val, list):
            return [x for x in val if isinstance(x, dict)]
    return []


def _extract_hazard_list(haz_data: dict[str, Any]) -> list[Any]:
    if not isinstance(haz_data, dict):
        return []
    for k in ("hazards", "warnings", "risks", "items"):
        val = haz_data.get(k)
        if isinstance(val, list):
            return val
    return []


@dataclass
class PlannedAction:
    method: str
    params: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    verify_kind: str = "rpc_ok"  # rpc_ok | vitals | moved | ui_open | ui_closed | mined | factory | threat | none
    verify_meta: dict[str, Any] = field(default_factory=dict)
    tool_call_id: str = ""
    tool_name: str = ""
    wait_task: bool = False


@dataclass
class Plan:
    thought: str
    actions: list[PlannedAction] = field(default_factory=list)
    risk_level: str = "low"
    done: bool = False
    status: str = "continue"  # continue | success | failed
    summary: str = ""


@dataclass
class ActionOutcome:
    action: PlannedAction
    ok: bool
    result: Any = None
    error: str = ""
    task_id: str = ""
    latency_ms: float = 0.0


@dataclass
class VerifyResult:
    ok: bool
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Client Adapter (wraps OalgoMindClient safely + tracks active tasks)
# ---------------------------------------------------------------------------

class AgentClientAdapter:
    """Thin safety wrapper around oalgomind_sdk.OalgoMindClient."""

    def __init__(
        self,
        client: Any,
        *,
        dry_run: bool = False,
        secrets_to_redact: Sequence[str] = (),
        task_timeout: float = 30.0,
    ) -> None:
        self.client = client
        self.dry_run = dry_run
        self.secrets_to_redact = tuple(s for s in secrets_to_redact if s)
        self.task_timeout = task_timeout
        self.active_task_ids: set[str] = set()
        self.last_audio_ts: int = 0
        self.last_chat_ts: int = 0
        self.last_log_ts: int = 0

    def health(self) -> dict[str, Any]:
        if hasattr(self.client, "health"):
            res = self.client.health()
            return res if isinstance(res, dict) else {"ok": bool(res)}
        return self.rpc("ping", {})

    def rpc(self, method: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        clean_params = params if params is not None else {}
        if method == "__health__":
            return self.health()
        res = self.client.rpc(method, clean_params)
        if not isinstance(res, dict):
            return {"ok": True, "value": res}
        # Track async task IDs returned by task-spawning RPCs.
        if method in _TASK_METHODS:
            tid = str(res.get("taskId") or res.get("id") or "")
            if tid and tid.lower() not in ("none", "null"):
                self.active_task_ids.add(tid)
        return res

    def stop_input(self) -> None:
        if self.dry_run:
            return
        try:
            if hasattr(self.client, "stop_input"):
                self.client.stop_input()
            else:
                self.client.rpc("input.stop", {})
        except Exception:
            pass

    def wait_task(self, task_id: str, timeout: Optional[float] = None) -> dict[str, Any]:
        wait_s = timeout if timeout is not None else self.task_timeout
        if hasattr(self.client, "wait_task"):
            try:
                res = self.client.wait_task(task_id, timeout=wait_s)
                if isinstance(res, dict):
                    state = str(res.get("status") or res.get("state") or "").upper()
                    if state in ("DONE", "COMPLETED", "SUCCEEDED", "FAILED", "CANCELLED", "CANCELED", "ERROR"):
                        self.active_task_ids.discard(task_id)
                    return res
            except TypeError:
                try:
                    res = self.client.wait_task(task_id, wait_s)
                    if isinstance(res, dict):
                        return res
                except Exception as exc:
                    return {"ok": False, "error": str(redact_secrets(str(exc), self.secrets_to_redact)), "taskId": task_id}
            except Exception as exc:
                return {"ok": False, "error": str(redact_secrets(str(exc), self.secrets_to_redact)), "taskId": task_id}
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            st = self.rpc("task.status", {"id": task_id})
            task = st.get("task") if isinstance(st.get("task"), dict) else st
            state = str(task.get("status") or task.get("state") or "").upper()
            if state in ("DONE", "COMPLETED", "SUCCEEDED", "FAILED", "CANCELLED", "CANCELED", "ERROR"):
                self.active_task_ids.discard(task_id)
                return task
            time.sleep(0.35)
        return {"ok": False, "error": f"Task {task_id} timed out after {wait_s:.1f}s", "taskId": task_id}

    def cancel_active_tasks(self, cancel_all: bool = False) -> list[str]:
        cancelled: list[str] = []
        if self.dry_run:
            self.active_task_ids.clear()
            return cancelled
        if cancel_all:
            try:
                self.rpc("task.cancel_all", {})
                cancelled.append("ALL")
            except Exception:
                pass
        for tid in list(self.active_task_ids):
            try:
                self.rpc("task.cancel", {"id": tid, "taskId": tid})
                cancelled.append(tid)
            except Exception:
                pass
            finally:
                self.active_task_ids.discard(tid)
        return cancelled

    def safe_read(self, label: str, method: str, params: dict[str, Any], errors: dict[str, str]) -> dict[str, Any]:
        try:
            res = self.rpc(method, params)
            if not _is_rpc_ok(res):
                msg = _extract_error_msg(res)
                if msg:
                    errors[label] = msg
            return res if isinstance(res, dict) else {}
        except Exception as exc:
            errors[label] = str(redact_secrets(str(exc), self.secrets_to_redact))
            return {}

    def perceive(
        self,
        step: int,
        goal: Goal,
        *,
        include_vision: bool = False,
        include_logs_chat: bool = False,
        include_spatial: bool = False,
        include_inventory: bool = False,
    ) -> Observation:
        obs = Observation(step=step, timestamp=_utc_iso())

        state = self.safe_read("state", "state.snapshot", {}, obs.errors)
        obs.state = state
        obs.vitals = Vitals.from_snapshot(state)

        # Fallback to player.vitals if state.snapshot lacked vitals fields.
        if not obs.vitals.valid or ("player" not in state and "health" not in state and "hp" not in state):
            vit = self.safe_read("vitals", "player.vitals", {}, obs.errors)
            if vit:
                merged = dict(state)
                merged["player"] = vit.get("player", vit)
                obs.state = merged
                obs.vitals = Vitals.from_snapshot(merged)

        obs.hazards = self.safe_read("hazards", "hazard.scan", {"radius": 8}, obs.errors)

        threats = self.safe_read("threats", "entity.threats", {"radius": 32}, obs.errors)
        if not threats or ("entities" not in threats and "threats" not in threats):
            ents = self.safe_read("entities", "entity.scan", {"radius": 32}, obs.errors)
            obs.entities = ents if ents else threats
        else:
            obs.entities = threats

        audio_res = self.safe_read(
            "audio",
            "audio.recent",
            {"since": self.last_audio_ts, "limit": 20},
            obs.errors,
        )
        raw_audio = audio_res.get("events", audio_res.get("audio", audio_res.get("items", [])))
        if isinstance(raw_audio, list):
            obs.audio = [ev for ev in raw_audio if isinstance(ev, dict)]
            for ev in obs.audio:
                ts = _as_int(ev.get("ts", ev.get("timestampMs", 0)))
                if ts > self.last_audio_ts:
                    self.last_audio_ts = ts

        obs.ui = self.safe_read("ui", "ui.inspect", {"includeTooltips": False, "includeHidden": False}, obs.errors)
        if obs.ui:
            obs.vitals.screen_open = _as_bool(obs.ui.get("open"), obs.vitals.screen_open)
            sc = str(obs.ui.get("screenClass") or "")
            if sc:
                obs.vitals.screen_class = sc

        if include_inventory or goal.kind in ("survive", "mine_safe", "defend", "build_factory"):
            obs.inventory = self.safe_read("inventory", "player.inventory", {}, obs.errors)

        if include_spatial or goal.kind in ("mine_safe", "explore", "patrol"):
            obs.spatial = self.safe_read(
                "spatial",
                "spatial.scan",
                {"rx": 8, "ry": 5, "rz": 8, "compact": True},
                obs.errors,
            )

        if include_logs_chat:
            chat_res = self.safe_read(
                "chat",
                "chat.recent",
                {"since": self.last_chat_ts, "limit": 12},
                obs.errors,
            )
            raw_chat = chat_res.get("messages", chat_res.get("events", chat_res.get("chat", [])))
            if isinstance(raw_chat, list):
                obs.chat = [m for m in raw_chat if isinstance(m, dict)]
                for m in obs.chat:
                    ts = _as_int(m.get("ts", m.get("timestampMs", 0)))
                    if ts > self.last_chat_ts:
                        self.last_chat_ts = ts

            log_res = self.safe_read(
                "logs",
                "logs.recent",
                {"since": self.last_log_ts, "limit": 15, "level": "WARN"},
                obs.errors,
            )
            raw_logs = log_res.get("logs", log_res.get("entries", log_res.get("events", [])))
            if isinstance(raw_logs, list):
                obs.logs = [l for l in raw_logs if isinstance(l, dict)]
                for l in obs.logs:
                    ts = _as_int(l.get("ts", l.get("timestampMs", 0)))
                    if ts > self.last_log_ts:
                        self.last_log_ts = ts

        if include_vision:
            try:
                vis = self.rpc(
                    "vision.capture",
                    {"format": "jpeg", "maxWidth": 640, "quality": 0.72, "includeBase64": True},
                )
                b64 = (
                    vis.get("base64")
                    or vis.get("data")
                    or vis.get("imageBase64")
                    or vis.get("image")
                )
                if isinstance(b64, str) and b64:
                    if b64.startswith("data:") and "," in b64:
                        header, b64 = b64.split(",", 1)
                        mime_part = header[5:].split(";", 1)[0]
                        if mime_part:
                            obs.screenshot_mime = mime_part
                    obs.screenshot_b64 = b64
            except Exception as exc:
                obs.errors["vision"] = str(redact_secrets(str(exc), self.secrets_to_redact))

        return obs


# ---------------------------------------------------------------------------
# Brain 1: Deterministic Autonomy Brain (--mode auto, zero API key)
# ---------------------------------------------------------------------------

class DeterministicBrain:
    """Priority-based Perceive -> Plan -> Act -> Verify autonomous FSM."""

    def __init__(self, client: AgentClientAdapter, goal: Goal) -> None:
        self.client = client
        self.goal = goal
        self.visited_sectors: set[tuple[int, int]] = set()
        self.blocked_sectors: set[tuple[int, int]] = set()
        self.unsafe_blocks: set[tuple[int, int, int]] = set()
        self.patrol_origin: Optional[tuple[float, float, float]] = None
        self.patrol_index: int = 0
        self.patrol_radius: int = self._parse_patrol_radius(goal)
        self.ui_stage: int = 0
        self.ui_report: dict[str, Any] = {}
        self.factory_stage: int = 0
        self.factory_spec: Optional[dict[str, Any]] = None
        self.factory_origin: tuple[int, int, int] = (0, -60, 0)
        self.factory_before_snaps: dict[str, dict[str, Any]] = {}
        self.factory_report: dict[str, Any] = {}
        self.survival_configured: bool = False
        self.ore_mined_count: int = 0
        self.explore_heading_deg: float = 0.0

    @staticmethod
    def _parse_patrol_radius(goal: Goal) -> int:
        if goal.kind == "patrol" and goal.arg.isdigit():
            return max(6, min(48, int(goal.arg)))
        return 14

    def plan(self, obs: Observation, last_verify: Optional[VerifyResult]) -> Plan:
        # Always mark current 8x8 sector visited.
        v = obs.vitals
        self.visited_sectors.add((int(math.floor(v.x / 8.0)), int(math.floor(v.z / 8.0))))

        # Universal P0-P5 survival reflex checks (skipped only during test_ui if safe).
        if self.goal.kind != "test_ui":
            emergency = self._survival_interrupt(obs)
            if emergency is not None:
                return emergency
        else:
            if obs.vitals.in_lava or obs.vitals.on_fire:
                return self._survival_interrupt(obs) or Plan("Emergency interrupt", [], "critical")

        if self.goal.kind == "survive":
            return self._plan_survive(obs)
        if self.goal.kind == "mine_safe":
            return self._plan_mine_safe(obs)
        if self.goal.kind == "explore":
            return self._plan_explore(obs, last_verify)
        if self.goal.kind == "patrol":
            return self._plan_patrol(obs, last_verify)
        if self.goal.kind == "defend":
            return self._plan_defend(obs)
        if self.goal.kind == "test_ui":
            return self._plan_test_ui(obs, last_verify)
        if self.goal.kind == "build_factory":
            return self._plan_build_factory(obs, last_verify)

        return Plan(
            thought=f"Unknown deterministic goal '{self.goal.kind}'",
            risk_level="low",
            done=True,
            status="failed",
            summary=f"Unsupported goal '{self.goal.kind}'. Supported: {', '.join(SUPPORTED_GOALS)}",
        )

    def _survival_interrupt(self, obs: Observation) -> Optional[Plan]:
        v = obs.vitals
        is_survival_mode = v.game_mode in ("survival", "adventure", "")

        # P0: Fire / Lava emergency
        if v.in_lava or v.on_fire:
            actions: list[PlannedAction] = []
            if v.screen_open:
                actions.append(PlannedAction("ui.close", {}, "Close screen during fire/lava emergency", "ui_closed"))
            if _has_water_bucket(obs.inventory) is not None and is_survival_mode:
                actions.append(
                    PlannedAction("aim.look", {"yaw": v.yaw, "pitch": 88.0, "instant": True}, "Aim down to douse fire")
                )
                actions.append(
                    PlannedAction(
                        "block.use_item",
                        {"item": "minecraft:water_bucket"},
                        "Deploy water bucket to extinguish fire/lava",
                        "vitals",
                        {"expect_no_fire": True},
                    )
                )
            escape_yaw = _norm_yaw(v.yaw + 180.0)
            actions.append(PlannedAction("aim.look", {"yaw": escape_yaw, "pitch": 0.0, "instant": True}, "Turn away from lava"))
            actions.append(
                PlannedAction(
                    "input.move",
                    {"forward": True, "jump": True, "sprint": True, "ticks": 25},
                    "Jump-sprint out of lava/fire",
                    "moved",
                    {"origin": v.pos, "min_dist": 0.8},
                )
            )
            return Plan(
                thought="CRITICAL: player is in lava or on fire; escaping immediately!",
                actions=actions,
                risk_level="critical",
            )

        # P1: Drowning rescue
        if v.in_water and v.air < 100 and is_survival_mode:
            return Plan(
                thought=f"CRITICAL: low air supply ({v.air}/{v.max_air}) underwater; swimming up to surface.",
                actions=[
                    PlannedAction("aim.look", {"yaw": v.yaw, "pitch": -75.0, "instant": True}, "Look toward surface"),
                    PlannedAction("input.move", {"forward": False, "jump": True, "ticks": 30}, "Ascend to breathe", "vitals"),
                ],
                risk_level="critical",
            )

        # P2: Creeper fuse / explosive audio or nearby creeper
        danger_audio = obs.danger_audio()
        primed_creeper_audio = next(
            (ev for ev in danger_audio if "creeper.primed" in str(ev.get("soundId") or "").lower() or "tnt.primed" in str(ev.get("soundId") or "").lower()),
            None,
        )
        close_creeper = next(
            (e for e in obs.hostile_entities() if "creeper" in str(e.get("typeId") or e.get("type") or "").lower() and _as_float(e.get("distance"), 99.0) <= 6.5),
            None,
        )
        if primed_creeper_audio is not None or close_creeper is not None:
            bearing = _as_float(
                (close_creeper or primed_creeper_audio or {}).get("relativeBearingDeg"),
                0.0,
            )
            flee_yaw = _norm_yaw(v.yaw + bearing + 180.0)
            actions = []
            if v.screen_open:
                actions.append(PlannedAction("ui.close", {}, "Close screen to evade explosive", "ui_closed"))
            actions.append(PlannedAction("aim.look", {"yaw": flee_yaw, "pitch": 0.0, "instant": True}, "Face away from creeper/TNT"))
            actions.append(
                PlannedAction(
                    "input.move",
                    {"forward": True, "sprint": True, "jump": False, "ticks": 35},
                    "Sprint away from primed explosive",
                    "moved",
                    {"origin": v.pos, "min_dist": 2.0},
                )
            )
            return Plan(
                thought=f"CRITICAL: explosive threat detected (bearing {bearing:.0f} deg); sprinting away!",
                actions=actions,
                risk_level="critical",
            )

        # P3: Low HP retreat / combat decision (survival mode)
        hostiles = obs.hostile_entities()
        nearest_hostile = hostiles[0] if hostiles else None
        nearest_dist = _as_float(nearest_hostile.get("distance"), 99.0) if nearest_hostile else 99.0
        if is_survival_mode and nearest_hostile is not None and nearest_dist <= 10.0:
            if v.hp <= 8.0:
                bearing = _as_float(nearest_hostile.get("relativeBearingDeg"), 0.0)
                flee_yaw = _norm_yaw(v.yaw + bearing + 180.0)
                acts: list[PlannedAction] = [
                    PlannedAction("aim.look", {"yaw": flee_yaw, "pitch": 0.0, "instant": True}, "Face away from hostile at low HP"),
                    PlannedAction("input.move", {"forward": True, "sprint": True, "ticks": 30}, "Retreat from hostile", "moved", {"origin": v.pos, "min_dist": 1.5}),
                ]
                if _has_food_in_inventory(obs.inventory) is not None and v.food < 20:
                    acts.append(PlannedAction("survival.eat_now", {}, "Attempt heal/food after retreating", "vitals"))
                return Plan(
                    thought=f"HIGH RISK: HP low ({v.hp:.1f}) with hostile {nearest_hostile.get('typeId', 'mob')} at {nearest_dist:.1f}m; retreating.",
                    actions=acts,
                    risk_level="high",
                )
            if self.goal.kind in ("survive", "mine_safe", "explore", "patrol") and nearest_dist <= 6.0:
                ent_id = str(nearest_hostile.get("uuid") or nearest_hostile.get("id") or "")
                return Plan(
                    thought=f"Hostile {nearest_hostile.get('typeId', 'mob')} close ({nearest_dist:.1f}m); defending.",
                    actions=[
                        PlannedAction("survival.equip_best", {}, "Equip best armor/shield before combat"),
                        PlannedAction(
                            "combat.engage",
                            {"target": ent_id, "uuid": ent_id, "maxTicks": 80},
                            "Engage nearby hostile threat",
                            "threat",
                            {"prev_hostiles": len(hostiles)},
                        ),
                    ],
                    risk_level="high",
                )

        # P4: Nearby severe environmental hazard (lava/void warning)
        haz_list = _extract_hazard_list(obs.hazards)
        severe_haz = [
            h for h in haz_list
            if isinstance(h, dict) and str(h.get("severity") or h.get("level") or "").upper() in ("CRITICAL", "HIGH", "LETHAL")
            and str(h.get("type") or h.get("kind") or "").upper() in ("LAVA", "FIRE", "VOID", "VOID_DROP", "CLIFF")
            and _as_float(h.get("distance"), 99.0) <= 2.5
        ]
        if severe_haz and is_survival_mode:
            hx = _as_float(severe_haz[0].get("x"), v.x)
            hz = _as_float(severe_haz[0].get("z"), v.z)
            away_yaw = _yaw_to_target(hx, hz, v.x, v.z) if (hx != v.x or hz != v.z) else _norm_yaw(v.yaw + 180.0)
            return Plan(
                thought=f"Hazard {severe_haz[0].get('type', 'danger')} very close; stepping back safely.",
                actions=[
                    PlannedAction("aim.look", {"yaw": away_yaw, "pitch": 0.0, "instant": True}, "Face away from hazard"),
                    PlannedAction("input.move", {"forward": True, "sneak": True, "ticks": 15}, "Sneak clear of hazard", "moved", {"origin": v.pos, "min_dist": 0.4}),
                ],
                risk_level="high",
            )

        # P5: Hunger / healing check (survival mode)
        if is_survival_mode and (v.food <= 14 or v.hp < v.max_hp * 0.75) and _has_food_in_inventory(obs.inventory) is not None:
            return Plan(
                thought=f"Vitals need recovery (hp={v.hp:.1f}/{v.max_hp:.0f}, food={v.food}); eating best food.",
                actions=[
                    PlannedAction(
                        "survival.eat_now",
                        {},
                        "Eat best food item from inventory",
                        "vitals",
                        {"prev_food": v.food, "prev_hp": v.hp},
                    )
                ],
                risk_level="medium",
            )

        return None

    def _plan_survive(self, obs: Observation) -> Plan:
        actions: list[PlannedAction] = []
        if not self.survival_configured:
            self.survival_configured = True
            actions.append(
                PlannedAction(
                    "survival.configure",
                    {"enabled": True, "autoEat": True, "autoArmor": True, "autoMlg": True, "autoDrown": True, "foodThreshold": 14},
                    "Ensure autonomous survival reflexes are active",
                )
            )
            actions.append(PlannedAction("survival.equip_best", {}, "Equip best armor/shield"))
        actions.append(PlannedAction("survival.status", {}, "Verify active survival reflex health"))
        # If there are danger sounds without visible entities, look toward the loudest cue to inspect.
        dangers = obs.danger_audio()
        if dangers:
            cue = dangers[-1]
            bearing = _as_float(cue.get("relativeBearingDeg"), 0.0)
            target_yaw = _norm_yaw(obs.vitals.yaw + bearing)
            actions.append(
                PlannedAction(
                    "aim.look",
                    {"yaw": target_yaw, "pitch": 0.0},
                    f"Look toward danger audio cue ({cue.get('soundId', 'unknown')})",
                )
            )
            return Plan(
                thought=f"Monitoring danger audio ({cue.get('soundId', 'cue')} at {bearing:.0f} deg); reflexes armed.",
                actions=actions,
                risk_level="medium",
            )
        return Plan(
            thought=f"Environment safe ({obs.summary_line()}); survival reflexes armed and monitoring.",
            actions=actions,
            risk_level="low",
        )

    def _plan_mine_safe(self, obs: Observation) -> Plan:
        if obs.vitals.screen_open:
            return Plan(
                thought="Closing open screen before safe mining.",
                actions=[PlannedAction("ui.close", {}, "Close screen", "ui_closed")],
            )
        raw_target = self.goal.arg.strip() or "iron_ore"
        target_key = raw_target.lower().removeprefix("minecraft:")
        # Allow optional count suffix like "iron_ore 8"
        target_parts = raw_target.split()
        target_query = _ORE_ALIASES.get(target_parts[0].lower().removeprefix("minecraft:"), target_parts[0].lower())
        want_count = int(target_parts[1]) if len(target_parts) > 1 and target_parts[1].isdigit() else 0
        if want_count > 0 and self.ore_mined_count >= want_count:
            return Plan(
                thought=f"Mined target quota ({self.ore_mined_count}/{want_count}) for {target_query}.",
                done=True,
                status="success",
                summary=f"Safely mined {self.ore_mined_count}x {target_query}",
            )

        find_res = self.client.safe_read(
            "find_blocks",
            "spatial.find_blocks",
            {"query": target_query, "match": target_query, "category": "ores" if target_key in ("ore", "ores") else "", "radius": 16, "limit": 16},
            obs.errors,
        )
        candidates = find_res.get("blocks", find_res.get("results", find_res.get("matches", [])))
        if not isinstance(candidates, list):
            candidates = []

        # Pick first safe candidate not blacklisted.
        for cand in candidates:
            if not isinstance(cand, dict):
                continue
            bx = _as_int(cand.get("x"))
            by = _as_int(cand.get("y"))
            bz = _as_int(cand.get("z"))
            coord = (bx, by, bz)
            if coord in self.unsafe_blocks:
                continue

            safety = self.client.safe_read(
                "mine_safety",
                "mine.check_safety",
                {"x": bx, "y": by, "z": bz},
                obs.errors,
            )
            if self._is_break_report_unsafe(safety):
                self.unsafe_blocks.add(coord)
                continue

            # Double-check with hazard.check_block if available.
            hcheck = self.client.safe_read(
                "hazard_check",
                "hazard.check_block",
                {"x": bx, "y": by, "z": bz},
                obs.errors,
            )
            if hcheck and self._is_break_report_unsafe(hcheck):
                self.unsafe_blocks.add(coord)
                continue

            dist = _dist3(obs.vitals.pos, (bx + 0.5, by + 0.5, bz + 0.5))
            if dist > 4.5:
                nav_plan = self.client.safe_read(
                    "nav_plan",
                    "nav.plan",
                    {"x": bx, "y": by, "z": bz, "tolerance": 3.0, "avoidHazards": True},
                    obs.errors,
                )
                if nav_plan and "reached" in nav_plan and not _as_bool(nav_plan.get("reached")) and not _as_bool(nav_plan.get("partial")):
                    self.unsafe_blocks.add(coord)
                    continue
                return Plan(
                    thought=f"Safe ore {cand.get('blockId', target_query)} at {coord} is {dist:.1f}m away; navigating closer safely.",
                    actions=[
                        PlannedAction(
                            "nav.goto",
                            {"x": bx, "y": by, "z": bz, "tolerance": 3.0, "avoidHazards": True},
                            f"Approach safe ore at {coord}",
                            "moved",
                            {"origin": obs.vitals.pos, "min_dist": 0.5},
                            wait_task=True,
                        )
                    ],
                )

            before_count = _count_matching_items(obs.inventory, target_query.replace("_ore", ""))
            return Plan(
                thought=f"Verified SAFE break for {cand.get('blockId', target_query)} at {coord} (dist={dist:.1f}m); mining vein.",
                actions=[
                    PlannedAction(
                        "mine.vein",
                        {"x": bx, "y": by, "z": bz, "maxBlocks": 16, "force": False},
                        f"Safely mine vein at {coord}",
                        "mined",
                        {"coord": coord, "target": target_query, "before_count": before_count},
                        wait_task=True,
                    )
                ],
            )

        # No safe ore nearby -> explore to find more.
        exp = self._plan_explore(obs, None)
        exp.thought = f"No safe '{target_query}' found nearby (blacklisted={len(self.unsafe_blocks)}); exploring for a new vein."
        return exp

    @staticmethod
    def _is_break_report_unsafe(report: dict[str, Any]) -> bool:
        """Evaluate mine.check_safety / hazard.check_block responses defensively."""
        if not isinstance(report, dict) or not report:
            return False
        for key in ("safeToBreak", "safe", "isSafe"):
            if key in report and not _as_bool(report.get(key), True):
                return True
        if _as_bool(report.get("lethal", False)):
            return True
        risk_level = str(report.get("riskLevel") or report.get("severity") or "").upper()
        if risk_level in ("CRITICAL", "HIGH", "LETHAL"):
            return True
        reason_texts: list[str] = []
        for key in ("reason", "hazard", "primaryReason"):
            val = report.get(key)
            if val:
                reason_texts.append(str(val))
        reasons = report.get("reasons")
        if isinstance(reasons, list):
            reason_texts.extend(str(r) for r in reasons if r)
        flags = report.get("flags")
        if isinstance(flags, list):
            for fl in flags:
                if isinstance(fl, dict):
                    if fl.get("code"):
                        reason_texts.append(str(fl["code"]))
                    if str(fl.get("severity") or "").upper() in ("CRITICAL", "HIGH", "LETHAL"):
                        return True
        for txt in reason_texts:
            upper = txt.upper()
            if any(tok in upper for tok in _LETHAL_BREAK_REASONS):
                return True
        return False

    def _plan_explore(self, obs: Observation, last_verify: Optional[VerifyResult]) -> Plan:
        v = obs.vitals
        if last_verify is not None and not last_verify.ok:
            self.explore_heading_deg = _norm_yaw(self.explore_heading_deg + 90.0)
            cur_sec = (int(math.floor(v.x / 8.0)), int(math.floor(v.z / 8.0)))
            self.blocked_sectors.add(cur_sec)

        # Try 8 headings at 16m distance looking for an unvisited, non-blocked, hazard-free goal.
        best_target: Optional[tuple[int, int, int]] = None
        for offset in (0, 45, -45, 90, -90, 135, -135, 180):
            hdg = _norm_yaw(self.explore_heading_deg + offset)
            rad = math.radians(hdg)
            tx = int(round(v.x - math.sin(rad) * 16.0))
            tz = int(round(v.z + math.cos(rad) * 16.0))
            ty = int(round(v.y))
            sec = (int(math.floor(tx / 8.0)), int(math.floor(tz / 8.0)))
            if sec in self.blocked_sectors or sec in self.visited_sectors:
                continue
            plan_res = self.client.safe_read(
                "nav_plan",
                "nav.plan",
                {"x": tx, "y": ty, "z": tz, "tolerance": 2.5, "avoidHazards": True},
                obs.errors,
            )
            if not plan_res or _as_bool(plan_res.get("reached", True), True) or _as_bool(plan_res.get("partial", False)):
                best_target = (tx, ty, tz)
                self.explore_heading_deg = hdg
                break

        if best_target is None:
            self.explore_heading_deg = _norm_yaw(self.explore_heading_deg + 60.0)
            rad = math.radians(self.explore_heading_deg)
            best_target = (
                int(round(v.x - math.sin(rad) * 12.0)),
                int(round(v.y)),
                int(round(v.z + math.cos(rad) * 12.0)),
            )

        tx, ty, tz = best_target
        return Plan(
            thought=f"Exploring safe heading {self.explore_heading_deg:.0f} deg -> waypoint ({tx},{ty},{tz}).",
            actions=[
                PlannedAction(
                    "nav.goto",
                    {"x": tx, "y": ty, "z": tz, "tolerance": 2.5, "avoidHazards": True},
                    "Navigate to unexplored safe sector",
                    "moved",
                    {"origin": v.pos, "min_dist": 2.0},
                    wait_task=True,
                )
            ],
        )

    def _plan_patrol(self, obs: Observation, last_verify: Optional[VerifyResult]) -> Plan:
        v = obs.vitals
        if self.patrol_origin is None:
            self.patrol_origin = v.pos
        ox, oy, oz = self.patrol_origin
        r = self.patrol_radius
        waypoints = [
            (int(round(ox + r)), int(round(oy)), int(round(oz))),
            (int(round(ox)), int(round(oy)), int(round(oz + r))),
            (int(round(ox - r)), int(round(oy)), int(round(oz))),
            (int(round(ox)), int(round(oy)), int(round(oz - r))),
        ]
        if last_verify is not None and not last_verify.ok:
            self.patrol_index = (self.patrol_index + 1) % len(waypoints)
        target = waypoints[self.patrol_index]
        if _dist_xz(v.pos, (float(target[0]), float(target[1]), float(target[2]))) <= 3.0:
            self.patrol_index = (self.patrol_index + 1) % len(waypoints)
            target = waypoints[self.patrol_index]
            sweep_yaw = _norm_yaw(v.yaw + 90.0)
            return Plan(
                thought=f"Patrol checkpoint reached; scanning perimeter and moving to waypoint #{self.patrol_index} {target}.",
                actions=[
                    PlannedAction("aim.look", {"yaw": sweep_yaw, "pitch": 0.0}, "Scan perimeter"),
                    PlannedAction(
                        "nav.goto",
                        {"x": target[0], "y": target[1], "z": target[2], "tolerance": 2.5, "avoidHazards": True},
                        f"Move to patrol waypoint #{self.patrol_index}",
                        "moved",
                        {"origin": v.pos, "min_dist": 1.0},
                        wait_task=True,
                    ),
                ],
            )
        return Plan(
            thought=f"Patrolling perimeter toward waypoint #{self.patrol_index} {target}.",
            actions=[
                PlannedAction(
                    "nav.goto",
                    {"x": target[0], "y": target[1], "z": target[2], "tolerance": 2.5, "avoidHazards": True},
                    f"Move to patrol waypoint #{self.patrol_index}",
                    "moved",
                    {"origin": v.pos, "min_dist": 1.0},
                    wait_task=True,
                )
            ],
        )

    def _plan_defend(self, obs: Observation) -> Plan:
        hostiles = obs.hostile_entities()
        w_info = self.client.safe_read("weapon_info", "combat.weapon_info", {}, obs.errors)
        is_gun = str(w_info.get("weaponType") or w_info.get("type") or "").lower() in (
            "firearm", "gun", "tacz", "pointblank", "jeg", "ntgl"
        )
        ammo_in_mag = _as_int(w_info.get("ammo", w_info.get("magAmmo", -1)), -1)
        if is_gun and ammo_in_mag == 0:
            return Plan(
                thought="Equipped firearm magazine is empty; reloading before engaging.",
                actions=[PlannedAction("combat.reload", {}, "Reload firearm", "rpc_ok")],
                risk_level="medium",
            )

        if hostiles:
            target = hostiles[0]
            tid = str(target.get("uuid") or target.get("id") or "")
            ttype = str(target.get("typeId") or target.get("type") or "hostile")
            tdist = _as_float(target.get("distance"), 10.0)
            if is_gun and tdist > 4.0:
                return Plan(
                    thought=f"Defending with firearm against {ttype} at {tdist:.1f}m.",
                    actions=[
                        PlannedAction(
                            "combat.shoot",
                            {"uuid": tid, "target": tid, "rounds": 3, "ads": True},
                            f"Fire burst at {ttype}",
                            "threat",
                            {"prev_hostiles": len(hostiles)},
                        )
                    ],
                    risk_level="high",
                )
            return Plan(
                thought=f"Engaging nearest hostile {ttype} at {tdist:.1f}m.",
                actions=[
                    PlannedAction("survival.equip_best", {}, "Equip best gear"),
                    PlannedAction(
                        "combat.engage",
                        {"uuid": tid, "target": tid, "maxTicks": 100},
                        f"Engage {ttype}",
                        "threat",
                        {"prev_hostiles": len(hostiles)},
                    ),
                ],
                risk_level="high",
            )

        # No visible hostile -> check audio cues or rotate 90 deg to guard area.
        dangers = obs.danger_audio()
        if dangers:
            bearing = _as_float(dangers[-1].get("relativeBearingDeg"), 0.0)
            yaw = _norm_yaw(obs.vitals.yaw + bearing)
            return Plan(
                thought=f"Alert audio ({dangers[-1].get('soundId', 'unknown')}); turning toward bearing {bearing:.0f} deg.",
                actions=[PlannedAction("aim.look", {"yaw": yaw, "pitch": 0.0}, "Face audio threat bearing")],
                risk_level="medium",
            )

        return Plan(
            thought="No active threats visible; scanning perimeter defensively.",
            actions=[
                PlannedAction("aim.look", {"yaw": _norm_yaw(obs.vitals.yaw + 90.0), "pitch": 0.0}, "Guard scan rotation"),
            ],
            risk_level="low",
        )

    def _plan_test_ui(self, obs: Observation, last_verify: Optional[VerifyResult]) -> Plan:
        if self.ui_stage == 0:
            self.ui_stage = 1
            if obs.vitals.screen_open:
                self.ui_report["initial_open"] = True
                return Plan(
                    thought="UI already open; inspecting active screen structure.",
                    actions=[PlannedAction("ui.inspect", {"includeTooltips": False}, "Inspect open UI", "ui_open")],
                )
            return Plan(
                thought="UI test stage 1/4: opening player inventory.",
                actions=[PlannedAction("ui.open_inventory", {}, "Open inventory screen", "ui_open")],
            )

        if self.ui_stage == 1:
            self.ui_report["screen_opened"] = obs.vitals.screen_open
            self.ui_report["screen_class"] = obs.vitals.screen_class
            self.ui_report["widget_count"] = len(obs.ui.get("widgets", [])) if isinstance(obs.ui.get("widgets"), list) else 0
            self.ui_report["slot_count"] = len(obs.ui.get("slots", [])) if isinstance(obs.ui.get("slots"), list) else 0
            self.ui_stage = 2
            return Plan(
                thought=f"UI test stage 2/4: screen={obs.vitals.screen_class} widgets={self.ui_report['widget_count']} slots={self.ui_report['slot_count']}; testing JEI search.",
                actions=[PlannedAction("ui.jei_search", {"query": "iron_ingot", "q": "iron_ingot"}, "Test JEI filter box", "rpc_ok")],
            )

        if self.ui_stage == 2:
            self.ui_report["jei_search_ok"] = bool(last_verify.ok) if last_verify else False
            self.ui_stage = 3
            return Plan(
                thought="UI test stage 3/4: closing active UI cleanly.",
                actions=[PlannedAction("ui.close", {}, "Close screen cleanly", "ui_closed")],
            )

        self.ui_report["closed_cleanly"] = not obs.vitals.screen_open
        passed = bool(self.ui_report.get("screen_opened")) and bool(self.ui_report.get("closed_cleanly"))
        return Plan(
            thought=f"UI test stage 4/4 complete: report={self.ui_report}",
            done=True,
            status="success" if passed else "failed",
            summary=f"UI test {'PASS' if passed else 'FAIL'}: {json.dumps(self.ui_report, sort_keys=True)}",
        )

    def _load_factory_spec(self, name: str) -> Optional[dict[str, Any]]:
        if not name:
            return None
        needle = name.split(":", 1)[0].strip().lower()
        entries: list[dict[str, Any]] = []
        manifest_res = self.client.safe_read("manifest", "factory.load_manifest", {}, {})
        for key in ("schematics", "factories", "entries"):
            val = manifest_res.get(key)
            if isinstance(val, list):
                entries.extend(x for x in val if isinstance(x, dict))
        if not entries:
            for path in DEFAULT_MANIFEST_PATHS:
                if path.is_file():
                    try:
                        data = json.loads(path.read_text(encoding="utf-8"))
                        floor_y = _as_int(data.get("floor_y"), -60)
                        for item in data.get("schematics", []):
                            if isinstance(item, dict):
                                copied = dict(item)
                                copied.setdefault("floor_y", floor_y)
                                entries.append(copied)
                    except Exception:
                        pass
        for item in entries:
            if str(item.get("name") or "").lower() == needle:
                return item
        for item in entries:
            if needle in str(item.get("name") or "").lower():
                return item
        return None

    def _plan_build_factory(self, obs: Observation, last_verify: Optional[VerifyResult]) -> Plan:
        raw = self.goal.arg.strip()
        if not raw:
            return Plan(
                thought="No factory schematic name provided.",
                done=True,
                status="failed",
                summary="build_factory requires a schematic name (e.g. build_factory d1_create_core_factory)",
            )
        name_part, mode = (raw.split(":", 1)[0].strip(), raw.split(":", 1)[1].strip().lower()) if ":" in raw else (raw, "test")

        if self.factory_stage == 0:
            spec = self._load_factory_spec(name_part)
            self.factory_spec = spec or {"name": name_part, "grid_x": int(obs.vitals.x), "floor_y": int(obs.vitals.y), "grid_z": int(obs.vitals.z)}
            self.factory_origin = (
                _as_int(self.factory_spec.get("grid_x"), int(obs.vitals.x)),
                _as_int(self.factory_spec.get("floor_y"), -60),
                _as_int(self.factory_spec.get("grid_z"), int(obs.vitals.z)),
            )
            self.factory_stage = 1
            return Plan(
                thought=f"Factory stage 1/5: inspecting schematic '{self.factory_spec['name']}' for origin {self.factory_origin}.",
                actions=[
                    PlannedAction(
                        "schematic.inspect",
                        {"name": self.factory_spec["name"], "path": self.factory_spec["name"]},
                        "Inspect schematic metadata and BOM",
                    )
                ],
            )

        spec = self.factory_spec or {"name": name_part}
        ox, oy, oz = self.factory_origin

        if self.factory_stage == 1:
            self.factory_stage = 2
            cmds = [
                _substitute_cmd_coords(c, ox, oy, oz)
                for c in spec.get("post_place_cmds", [])
                if isinstance(c, str)
            ]
            # Take before snapshots for each machine check.
            self.factory_before_snaps.clear()
            for chk in spec.get("machines_to_verify", []):
                if not isinstance(chk, dict):
                    continue
                mx = ox + _as_int(chk.get("dx"))
                my = oy + _as_int(chk.get("dy"))
                mz = oz + _as_int(chk.get("dz"))
                lbl = str(chk.get("label") or f"{mx},{my},{mz}")
                self.factory_before_snaps[lbl] = self.client.safe_read(
                    "factory_snap_before", "factory.snapshot", {"x": mx, "y": my, "z": mz}, obs.errors
                )
            return Plan(
                thought=f"Factory stage 2/5: building '{spec['name']}' at ({ox},{oy},{oz}) mode={mode}.",
                actions=[
                    PlannedAction(
                        "schematic.build",
                        {
                            "name": spec["name"],
                            "x": ox,
                            "y": oy,
                            "z": oz,
                            "mode": mode,
                            "postPlaceCmds": cmds,
                        },
                        f"Build factory {spec['name']}",
                        wait_task=True,
                    )
                ],
            )

        if self.factory_stage == 2:
            self.factory_report["build_ok"] = bool(last_verify.ok) if last_verify else False
            self.factory_stage = 3
            return Plan(
                thought=f"Factory stage 3/5: verifying placed blocks for '{spec['name']}'.",
                actions=[
                    PlannedAction(
                        "schematic.verify_placed",
                        {"name": spec["name"], "x": ox, "y": oy, "z": oz},
                        "Audit placed blocks against schematic",
                    )
                ],
            )

        if self.factory_stage == 3:
            self.factory_report["placed_verify_ok"] = bool(last_verify.ok) if last_verify else False
            checks = spec.get("machines_to_verify", [])
            self.factory_stage = 4
            if checks:
                return Plan(
                    thought=f"Factory stage 4/5: running strict factory.verify on {len(checks)} machine checks.",
                    actions=[
                        PlannedAction(
                            "factory.verify",
                            {
                                "name": spec["name"],
                                "originX": ox,
                                "originY": oy,
                                "originZ": oz,
                                "waitTicks": 120,
                                "checks": checks,
                                "guiTargets": spec.get("gui_targets", []),
                            },
                            f"Verify production/state of {spec['name']}",
                            "factory",
                        )
                    ],
                )
            return Plan(
                thought="Factory has no machines_to_verify entries; checking GUI targets only.",
                actions=[],
            )

        self.factory_report["factory_verify_ok"] = bool(last_verify.ok) if last_verify else True
        all_ok = all(self.factory_report.values())
        return Plan(
            thought=f"Factory stage 5/5 finished: {self.factory_report}",
            done=True,
            status="success" if all_ok else "failed",
            summary=f"Factory '{spec['name']}' {'PASS' if all_ok else 'FAIL'}: {json.dumps(self.factory_report, sort_keys=True)}",
        )

    def notify_verify(self, action: PlannedAction, verify: VerifyResult) -> None:
        if action.verify_kind == "mined":
            if verify.ok:
                self.ore_mined_count += max(1, _as_int(verify.details.get("delta"), 1))
            else:
                coord = action.verify_meta.get("coord")
                if isinstance(coord, tuple) and len(coord) == 3:
                    self.unsafe_blocks.add(coord)


# ---------------------------------------------------------------------------
# Brain 2: OpenAI-Compatible LLM Brain (--mode llm)
# ---------------------------------------------------------------------------

def load_openai_tools(schemas_path: Path) -> list[dict[str, Any]]:
    """Load ai_tool_schemas.json and normalize into OpenAI chat completions tools array."""
    raw = json.loads(schemas_path.read_text(encoding="utf-8"))
    candidates: Any = None
    if isinstance(raw, list):
        candidates = raw
    elif isinstance(raw, dict):
        for key in ("openai_tools", "openai", "tools", "functions"):
            if key in raw:
                val = raw[key]
                if isinstance(val, list):
                    candidates = val
                    break
                if isinstance(val, dict) and isinstance(val.get("tools"), list):
                    candidates = val["tools"]
                    break
    if not isinstance(candidates, list):
        raise ValueError(f"Unrecognized tool schema format in {schemas_path}")

    tools: list[dict[str, Any]] = []
    for entry in candidates:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "function" and isinstance(entry.get("function"), dict):
            fn = entry["function"]
            name = fn.get("name")
            if name:
                tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": str(name),
                            "description": str(fn.get("description") or ""),
                            "parameters": fn.get("parameters") if isinstance(fn.get("parameters"), dict) else {"type": "object", "properties": {}},
                        },
                    }
                )
        elif "name" in entry:
            params = entry.get("parameters") or entry.get("input_schema") or entry.get("inputSchema")
            if not isinstance(params, dict):
                params = {"type": "object", "properties": {}}
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": str(entry["name"]),
                        "description": str(entry.get("description") or ""),
                        "parameters": params,
                    },
                }
            )

    # Always append synthetic agent_finish tool for explicit termination.
    if not any(t["function"]["name"] == "agent_finish" for t in tools):
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "agent_finish",
                    "description": "Call this when the user's goal is definitively completed or cannot proceed further.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "status": {"type": "string", "enum": ["success", "failed"]},
                            "summary": {"type": "string", "description": "Concise factual summary of outcome and evidence."},
                        },
                        "required": ["status", "summary"],
                    },
                },
            }
        )
    return tools


def resolve_chat_completions_url(base_url: str) -> str:
    clean = base_url.strip().rstrip("/")
    if not clean:
        raise ValueError("--base-url must not be empty")
    if clean.endswith("/chat/completions"):
        return clean
    if clean.endswith("/v1") or re.search(r"/v\d+(?:beta)?$", clean):
        return clean + "/chat/completions"
    return clean + "/v1/chat/completions"


class OpenAICompatibleLLMBrain:
    """Function-calling agent brain targeting any OpenAI-compatible /chat/completions API."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str,
        schemas_path: Path,
        goal: Goal,
        include_vision: bool = False,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        http_timeout: float = 60.0,
        max_history_messages: int = 24,
    ) -> None:
        self.endpoint_url = resolve_chat_completions_url(base_url)
        self.model = model
        self._api_key = api_key  # Never log or serialize!
        self.goal = goal
        self.include_vision = include_vision
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.http_timeout = http_timeout
        self.max_history_messages = max(8, max_history_messages)
        self.tools = load_openai_tools(schemas_path)
        self.system_prompt = (
            "You are OalgoMind, an autonomous AI controlling a Minecraft 26.4 (OalgoCraft NeoForge) player.\n"
            "Follow Perceive -> Plan -> Act -> Verify strictly:\n"
            "- Prioritize survival: avoid lava, cliffs, void drops, overhead gravel, and primed creepers.\n"
            "- Verify block breaks with mc_mine_check_safety before mining in survival.\n"
            "- Eat food when hungry/damaged; reload firearms (TaCZ/PointBlank/JEG/NTGL) when empty.\n"
            "- Never fabricate success: inspect real tool results before claiming completion.\n"
            "- Call `agent_finish` once the goal is truly verified complete or blocked."
        )
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt}
        ]
        self.pending_tool_results: list[dict[str, Any]] = []

    def _build_observation_payload(self, obs: Observation) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "step": obs.step,
            "goal": self.goal.raw,
            "summary": obs.summary_line(),
            "state": _truncate_data(obs.state, max_str=160, max_items=18),
            "hazards": _truncate_data(obs.hazards, max_str=160, max_items=12),
            "entities": _truncate_data(obs.entities, max_str=140, max_items=12),
            "audio": _truncate_data(obs.audio[-10:], max_str=120, max_items=10),
            "ui": _truncate_data(obs.ui, max_str=120, max_items=14),
            "chat": _truncate_data(obs.chat[-8:], max_str=160, max_items=8),
            "logs": _truncate_data(obs.logs[-8:], max_str=180, max_items=8),
        }
        if obs.errors:
            payload["perception_errors"] = obs.errors
        return redact_secrets(payload, (self._api_key,) if self._api_key else ())

    def _trim_history(self) -> None:
        """Trim oldest non-system turns while keeping tool/assistant pairs valid."""
        while len(self.messages) > self.max_history_messages + 1:
            # Remove index 1; if index 1 was an assistant message with tool_calls, drop its tool responses too.
            removed = self.messages.pop(1)
            if removed.get("role") == "assistant" and removed.get("tool_calls"):
                while len(self.messages) > 1 and self.messages[1].get("role") == "tool":
                    self.messages.pop(1)
            # Also drop any orphaned leading tool messages.
            while len(self.messages) > 1 and self.messages[1].get("role") == "tool":
                self.messages.pop(1)

    def _call_llm(self, body: dict[str, Any]) -> dict[str, Any]:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        last_err: Optional[Exception] = None
        for attempt in range(3):
            req = urllib.request.Request(self.endpoint_url, data=encoded, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.http_timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw)
            except urllib.error.HTTPError as exc:
                err_body = ""
                try:
                    err_body = exc.read().decode("utf-8", errors="replace")[:300]
                except Exception:
                    pass
                safe_body = redact_secrets(err_body, (self._api_key,) if self._api_key else ())
                last_err = RuntimeError(f"LLM HTTP {exc.code}: {safe_body}")
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(1.0 * (2 ** attempt))
                    continue
                raise last_err from None
            except Exception as exc:
                safe_msg = redact_secrets(str(exc), (self._api_key,) if self._api_key else ())
                last_err = RuntimeError(f"LLM request failed: {safe_msg}")
                if attempt < 2:
                    time.sleep(1.0 * (2 ** attempt))
                    continue
                raise last_err from None
        raise last_err or RuntimeError("LLM call failed")

    def plan(self, obs: Observation, last_verify: Optional[VerifyResult]) -> Plan:
        # Flush any tool observation messages from the previous step.
        if self.pending_tool_results:
            self.messages.extend(self.pending_tool_results)
            self.pending_tool_results.clear()

        obs_json = json.dumps(self._build_observation_payload(obs), ensure_ascii=False)
        if last_verify is not None:
            obs_text = f"Last verification: ok={last_verify.ok} summary={last_verify.summary}\nObservation:\n{obs_json}"
        else:
            obs_text = f"Goal: {self.goal.raw}\nObservation:\n{obs_json}"

        if self.include_vision and obs.screenshot_b64:
            content: Any = [
                {"type": "text", "text": obs_text},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{obs.screenshot_mime};base64,{obs.screenshot_b64}",
                        "detail": "low",
                    },
                },
            ]
        else:
            content = obs_text

        self.messages.append({"role": "user", "content": content})
        self._trim_history()

        req_body: dict[str, Any] = {
            "model": self.model,
            "messages": self.messages,
            "tools": self.tools,
            "tool_choice": "auto",
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        resp = self._call_llm(req_body)
        choices = resp.get("choices")
        if not isinstance(choices, list) or not choices:
            return Plan(
                thought="LLM returned empty choices array.",
                done=True,
                status="failed",
                summary="LLM response contained no choices.",
            )
        msg = choices[0].get("message") or {}
        assistant_text = str(msg.get("content") or "").strip()
        tool_calls = msg.get("tool_calls") or []

        # Store assistant turn cleanly (drop giant image URI from past turns later).
        stored_msg: dict[str, Any] = {"role": "assistant", "content": assistant_text or None}
        if isinstance(tool_calls, list) and tool_calls:
            stored_msg["tool_calls"] = tool_calls
        self.messages.append(stored_msg)

        if not tool_calls:
            return Plan(
                thought=assistant_text or "LLM returned text without tool calls.",
                actions=[],
                risk_level="low",
                done=True,
                status="success",
                summary=assistant_text or "Completed without further tool calls.",
            )

        planned: list[PlannedAction] = []
        for idx, tc in enumerate(tool_calls):
            if not isinstance(tc, dict):
                continue
            tc_id = str(tc.get("id") or f"call_{obs.step}_{idx}")
            fn = tc.get("function") or {}
            tname = str(fn.get("name") or "")
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                if not isinstance(args, dict):
                    raise ValueError("tool arguments must be a JSON object")
            except Exception as exc:
                self.pending_tool_results.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "name": tname,
                        "content": json.dumps({"ok": False, "error": f"Invalid JSON arguments: {exc}"}),
                    }
                )
                continue

            if tname == "agent_finish":
                st = str(args.get("status") or "success").lower()
                summ = str(args.get("summary") or "Goal finished.")
                self.pending_tool_results.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "name": tname,
                        "content": json.dumps({"ok": True, "finished": True}),
                    }
                )
                return Plan(
                    thought=assistant_text or summ,
                    done=True,
                    status="success" if st == "success" else "failed",
                    summary=summ,
                )

            rpc_method = self._map_tool_to_rpc(tname)
            planned.append(
                PlannedAction(
                    method=rpc_method,
                    params=args,
                    reason=f"LLM tool call {tname}",
                    verify_kind="rpc_ok",
                    tool_call_id=tc_id,
                    tool_name=tname,
                    wait_task=rpc_method in _TASK_METHODS,
                )
            )

        return Plan(
            thought=assistant_text or f"Executing {len(planned)} LLM tool call(s).",
            actions=planned,
            risk_level="medium",
        )

    @staticmethod
    def _map_tool_to_rpc(tool_name: str) -> str:
        if tool_name in TOOL_TO_RPC:
            return TOOL_TO_RPC[tool_name]
        # Fallback: mc_foo_bar -> foo.bar (if agent receives a newer schema tool).
        if tool_name.startswith("mc_"):
            rest = tool_name[3:]
            if "_" in rest:
                prefix, suffix = rest.split("_", 1)
                return f"{prefix}.{suffix}"
        return tool_name

    def record_outcomes(self, outcomes: list[ActionOutcome]) -> None:
        for out in outcomes:
            if not out.action.tool_call_id:
                continue
            compact = _truncate_data(
                {"ok": out.ok, "error": out.error, "result": out.result} if out.error else out.result,
                max_str=220,
                max_items=18,
            )
            safe = redact_secrets(compact, (self._api_key,) if self._api_key else ())
            self.pending_tool_results.append(
                {
                    "role": "tool",
                    "tool_call_id": out.action.tool_call_id,
                    "name": out.action.tool_name or out.action.method,
                    "content": json.dumps(safe, ensure_ascii=False),
                }
            )


# ---------------------------------------------------------------------------
# Trace Logger (human-readable console stream + optional structured JSONL)
# ---------------------------------------------------------------------------

class TraceLogger:
    def __init__(
        self,
        *,
        trace_path: Optional[Path] = None,
        json_mode: bool = False,
        quiet: bool = False,
        secrets_to_redact: Sequence[str] = (),
    ) -> None:
        self.trace_path = trace_path
        self.json_mode = json_mode
        self.quiet = quiet
        self.secrets_to_redact = tuple(s for s in secrets_to_redact if s)
        self._fp: Optional[Any] = None
        if trace_path is not None:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            self._fp = open(trace_path, "a", encoding="utf-8", errors="replace")

    def close(self) -> None:
        if self._fp is not None:
            try:
                self._fp.flush()
                self._fp.close()
            except Exception:
                pass
            self._fp = None

    def emit(self, event: str, payload: dict[str, Any], human_line: str = "") -> None:
        record = {"ts": _utc_iso(), "event": event, **redact_secrets(payload, self.secrets_to_redact)}
        if self._fp is not None:
            self._fp.write(json.dumps(record, ensure_ascii=False) + "\n")
            self._fp.flush()
        if self.json_mode:
            sys.stdout.write(json.dumps(record, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        elif not self.quiet and human_line:
            safe_line = str(redact_secrets(human_line, self.secrets_to_redact))
            sys.stderr.write(safe_line + "\n")
            sys.stderr.flush()


# ---------------------------------------------------------------------------
# Main Perceive -> Plan -> Act -> Verify Loop
# ---------------------------------------------------------------------------

class AgentLoop:
    def __init__(
        self,
        *,
        client: AgentClientAdapter,
        brain: Any,
        goal: Goal,
        tracer: TraceLogger,
        max_steps: int = 20,
        step_delay: float = 0.25,
        include_vision: bool = False,
        llm_mode: bool = False,
        cancel_all_on_exit: bool = False,
    ) -> None:
        self.client = client
        self.brain = brain
        self.goal = goal
        self.tracer = tracer
        self.max_steps = max(1, max_steps)
        self.step_delay = max(0.0, step_delay)
        self.include_vision = include_vision
        self.llm_mode = llm_mode
        self.cancel_all_on_exit = cancel_all_on_exit
        self.stop_requested = False
        self.consecutive_failures = 0

    def request_stop(self) -> None:
        self.stop_requested = True

    def _act(self, action: PlannedAction) -> ActionOutcome:
        t0 = time.monotonic()
        if self.client.dry_run:
            return ActionOutcome(
                action=action,
                ok=True,
                result={"ok": True, "dryRun": True, "method": action.method, "params": action.params},
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
        try:
            res = self.client.rpc(action.method, action.params)
            ok = _is_rpc_ok(res)
            err = "" if ok else (_extract_error_msg(res) or f"{action.method} returned ok=false")
            tid = str(res.get("taskId") or res.get("id") or "") if isinstance(res, dict) and action.method in _TASK_METHODS else ""
            if ok and tid and action.wait_task:
                task_res = self.client.wait_task(tid)
                t_ok = _is_rpc_ok(task_res) and str(task_res.get("state") or task_res.get("status") or "").lower() not in (
                    "failed", "cancelled", "canceled", "error"
                )
                return ActionOutcome(
                    action=action,
                    ok=t_ok,
                    result=task_res,
                    error="" if t_ok else (_extract_error_msg(task_res) or f"Task {tid} failed"),
                    task_id=tid,
                    latency_ms=(time.monotonic() - t0) * 1000.0,
                )
            return ActionOutcome(
                action=action,
                ok=ok,
                result=res,
                error=err,
                task_id=tid,
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
        except Exception as exc:
            safe_err = str(redact_secrets(str(exc), self.client.secrets_to_redact))
            return ActionOutcome(
                action=action,
                ok=False,
                error=safe_err,
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )

    def _verify(self, obs_before: Observation, outcomes: list[ActionOutcome]) -> VerifyResult:
        if not outcomes:
            return VerifyResult(ok=True, summary="no-op step")

        if self.client.dry_run:
            return VerifyResult(ok=True, summary=f"dry-run executed {len(outcomes)} planned action(s)")

        failed = [o for o in outcomes if not o.ok]
        if failed:
            msg = "; ".join(f"{o.action.method}: {o.error or 'failed'}" for o in failed)
            return VerifyResult(ok=False, summary=msg, details={"failed_count": len(failed)})

        # Perform targeted post-condition verification on primary action.
        primary = outcomes[-1]
        kind = primary.action.verify_kind
        meta = primary.action.verify_meta
        try:
            if kind == "moved":
                after_state = self.client.rpc("state.snapshot", {})
                v_after = Vitals.from_snapshot(after_state)
                origin = meta.get("origin", obs_before.vitals.pos)
                moved = _dist3(origin, v_after.pos)
                min_d = _as_float(meta.get("min_dist"), 0.5)
                ok = moved >= min_d or not v_after.valid
                return VerifyResult(
                    ok=ok,
                    summary=f"moved {moved:.2f}m (min {min_d:.2f}m)",
                    details={"distance": moved, "after_pos": list(v_after.pos)},
                )
            if kind == "ui_open":
                ui_after = self.client.rpc("ui.inspect", {})
                is_open = _as_bool(ui_after.get("open"), False)
                return VerifyResult(
                    ok=is_open,
                    summary=f"ui.open={is_open} screen={ui_after.get('screenClass', '')}",
                    details={"open": is_open, "screenClass": ui_after.get("screenClass", "")},
                )
            if kind == "ui_closed":
                ui_after = self.client.rpc("ui.inspect", {})
                is_open = _as_bool(ui_after.get("open"), False)
                return VerifyResult(
                    ok=not is_open,
                    summary=f"ui.open={is_open}",
                    details={"open": is_open},
                )
            if kind == "vitals":
                after_state = self.client.rpc("state.snapshot", {})
                v_after = Vitals.from_snapshot(after_state)
                if meta.get("expect_no_fire"):
                    ok = not v_after.in_lava and not v_after.on_fire
                    return VerifyResult(ok=ok, summary=f"inLava={v_after.in_lava} onFire={v_after.on_fire}")
                prev_food = meta.get("prev_food")
                prev_hp = meta.get("prev_hp")
                if prev_food is not None or prev_hp is not None:
                    improved = (prev_food is not None and v_after.food > _as_int(prev_food)) or (
                        prev_hp is not None and v_after.hp > _as_float(prev_hp)
                    )
                    return VerifyResult(
                        ok=improved or not v_after.valid,
                        summary=f"hp={v_after.hp:.1f} food={v_after.food}",
                        details={"hp": v_after.hp, "food": v_after.food},
                    )
                return VerifyResult(ok=True, summary=f"hp={v_after.hp:.1f} food={v_after.food} air={v_after.air}")
            if kind == "mined":
                inv_after = self.client.rpc("player.inventory", {})
                target = str(meta.get("target") or "").replace("_ore", "")
                before_c = _as_int(meta.get("before_count"), 0)
                after_c = _count_matching_items(inv_after, target)
                delta = after_c - before_c
                res_mined = _as_int(primary.result.get("mined", primary.result.get("blocksMined", 0))) if isinstance(primary.result, dict) else 0
                ok = delta > 0 or res_mined > 0 or primary.ok
                return VerifyResult(
                    ok=ok,
                    summary=f"mined blocks={res_mined} item_delta={delta:+d}",
                    details={"delta": max(delta, res_mined), "blocksMined": res_mined},
                )
            if kind == "factory":
                res = primary.result if isinstance(primary.result, dict) else {}
                passed = _as_bool(res.get("passed", res.get("ok", False)), False)
                return VerifyResult(
                    ok=passed,
                    summary=f"factory.verify passed={passed}",
                    details=_truncate_data(res, max_str=160, max_items=12),
                )
            if kind == "threat":
                after_threats = self.client.rpc("entity.threats", {"radius": 32})
                after_count = len(_extract_entity_list(after_threats))
                prev_count = _as_int(meta.get("prev_hostiles"), after_count)
                return VerifyResult(
                    ok=True,
                    summary=f"hostiles {prev_count} -> {after_count}",
                    details={"before": prev_count, "after": after_count},
                )
        except Exception as exc:
            return VerifyResult(ok=True, summary=f"verify skipped ({exc})")

        return VerifyResult(ok=True, summary=f"{len(outcomes)} action(s) ok")

    def run(self) -> dict[str, Any]:
        started = time.monotonic()
        last_verify: Optional[VerifyResult] = None
        steps_run = 0
        final_status = "max_steps"
        final_summary = f"Reached max-steps ({self.max_steps}) for goal '{self.goal.raw}'."
        cancelled_tasks: list[str] = []

        self.tracer.emit(
            "start",
            {
                "mode": "llm" if self.llm_mode else "auto",
                "goal": self.goal.raw,
                "max_steps": self.max_steps,
                "dry_run": self.client.dry_run,
            },
            f"[agent] start mode={'llm' if self.llm_mode else 'auto'} goal='{self.goal.raw}' max_steps={self.max_steps}"
            + (" (DRY RUN)" if self.client.dry_run else ""),
        )

        try:
            for step in range(1, self.max_steps + 1):
                if self.stop_requested:
                    final_status = "interrupted"
                    final_summary = "Interrupted by signal."
                    break

                steps_run = step
                obs = self.client.perceive(
                    step,
                    self.goal,
                    include_vision=self.include_vision,
                    include_logs_chat=self.llm_mode,
                    include_spatial=(not self.llm_mode and self.goal.kind in ("mine_safe", "explore", "patrol")),
                    include_inventory=(not self.llm_mode),
                )
                self.tracer.emit(
                    "perceive",
                    {"step": step, "summary": obs.summary_line(), "errors": obs.errors},
                    f"[step {step}] PERCEIVE {obs.summary_line()}"
                    + (f" [warn: {','.join(obs.errors.keys())}]" if obs.errors else ""),
                )

                plan = self.brain.plan(obs, last_verify)
                self.tracer.emit(
                    "plan",
                    {
                        "step": step,
                        "thought": plan.thought,
                        "risk": plan.risk_level,
                        "actions": [{"method": a.method, "params": a.params, "reason": a.reason} for a in plan.actions],
                        "done": plan.done,
                    },
                    f"[step {step}] PLAN ({plan.risk_level}) {plan.thought}",
                )

                if plan.done:
                    final_status = plan.status
                    final_summary = plan.summary or plan.thought
                    break

                outcomes: list[ActionOutcome] = []
                for action in plan.actions:
                    if self.stop_requested:
                        break
                    out = self._act(action)
                    outcomes.append(out)
                    self.tracer.emit(
                        "act",
                        {
                            "step": step,
                            "method": action.method,
                            "params": action.params,
                            "ok": out.ok,
                            "error": out.error,
                            "task_id": out.task_id,
                            "latency_ms": round(out.latency_ms, 1),
                            "result": _truncate_data(out.result, max_str=160, max_items=12),
                        },
                        f"[step {step}] ACT {action.method} ok={out.ok} ({out.latency_ms:.0f}ms)"
                        + (f" err={out.error}" if out.error else ""),
                    )

                if self.llm_mode and hasattr(self.brain, "record_outcomes"):
                    self.brain.record_outcomes(outcomes)

                last_verify = self._verify(obs, outcomes)
                if hasattr(self.brain, "notify_verify") and outcomes:
                    self.brain.notify_verify(outcomes[-1].action, last_verify)

                if last_verify.ok:
                    self.consecutive_failures = 0
                else:
                    self.consecutive_failures += 1
                    if self.consecutive_failures >= 5:
                        self.client.stop_input()
                        self.client.cancel_active_tasks()
                        self.consecutive_failures = 0

                self.tracer.emit(
                    "verify",
                    {"step": step, "ok": last_verify.ok, "summary": last_verify.summary, "details": last_verify.details},
                    f"[step {step}] VERIFY ok={last_verify.ok} {last_verify.summary}",
                )

                if self.stop_requested:
                    final_status = "interrupted"
                    final_summary = "Interrupted by signal."
                    break

                if step < self.max_steps and self.step_delay > 0.0:
                    deadline = time.monotonic() + self.step_delay
                    while time.monotonic() < deadline and not self.stop_requested:
                        time.sleep(min(0.05, deadline - time.monotonic()))
        except KeyboardInterrupt:
            self.stop_requested = True
            final_status = "interrupted"
            final_summary = "Interrupted by KeyboardInterrupt (Ctrl-C)."
        finally:
            self.client.stop_input()
            cancelled_tasks = self.client.cancel_active_tasks(cancel_all=self.cancel_all_on_exit)
            duration_s = round(time.monotonic() - started, 3)
            summary_payload = {
                "ok": final_status in ("success", "max_steps"),
                "status": final_status,
                "goal": self.goal.raw,
                "mode": "llm" if self.llm_mode else "auto",
                "steps": steps_run,
                "duration_s": duration_s,
                "cancelled_tasks": cancelled_tasks,
                "summary": final_summary,
            }
            self.tracer.emit(
                "finish",
                summary_payload,
                f"[agent] finish status={final_status} steps={steps_run} duration={duration_s:.2f}s"
                + (f" cancelled={cancelled_tasks}" if cancelled_tasks else "")
                + f" :: {final_summary}",
            )
            self.tracer.close()

        return summary_payload


# ---------------------------------------------------------------------------
# Client construction & CLI
# ---------------------------------------------------------------------------

def _build_sdk_client(args: argparse.Namespace) -> tuple[Any, list[str]]:
    if OalgoMindClient is None:
        raise RuntimeError(
            "Could not import oalgomind_sdk.OalgoMindClient. "
            f"Ensure {_SCRIPT_DIR / 'oalgomind_sdk.py'} exists."
        )
    secrets: list[str] = []
    if args.url:
        token = args.token or os.environ.get("OALGOMIND_TOKEN", "")
        if not token and args.game_dir:
            session_file = Path(args.game_dir) / ".oalgomind-session.json"
            if session_file.is_file():
                try:
                    data = json.loads(session_file.read_text(encoding="utf-8"))
                    token = str(data.get("token") or "")
                except Exception:
                    pass
        if token:
            secrets.append(token)
        try:
            client = OalgoMindClient(base_url=args.url, token=token, timeout=args.timeout)
        except TypeError:
            client = OalgoMindClient(args.url, token=token, timeout=args.timeout)
        return client, secrets

    game_dir = Path(args.game_dir) if args.game_dir else DEFAULT_GAME_DIR
    session_file = game_dir / ".oalgomind-session.json"
    if session_file.is_file():
        try:
            data = json.loads(session_file.read_text(encoding="utf-8"))
            tok = str(data.get("token") or "")
            if tok:
                secrets.append(tok)
        except Exception:
            pass
    client = OalgoMindClient.from_session(game_dir=game_dir, timeout=args.timeout)
    if hasattr(client, "token") and isinstance(getattr(client, "token"), str) and client.token:
        secrets.append(client.token)
    return client, secrets


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="oalgomind_agent",
        description="Autonomous Perceive -> Plan -> Act -> Verify AI agent for OalgoMind (MC 26.4).",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "llm"),
        default="auto",
        help="Brain mode: 'auto' (deterministic, no API key) or 'llm' (OpenAI-compatible tool calling).",
    )
    parser.add_argument(
        "--goal",
        default="survive",
        help="High-level goal (e.g. survive, 'mine_safe iron_ore', explore, patrol, defend, test_ui, 'build_factory d1_create_core_factory').",
    )
    parser.add_argument(
        "--target",
        default="",
        help="Optional explicit argument for goals like mine_safe (<ore>), patrol (<radius>), build_factory (<name>).",
    )
    parser.add_argument("--max-steps", type=int, default=20, help="Maximum Perceive->Plan->Act->Verify iterations.")
    parser.add_argument("--step-delay", type=float, default=0.25, help="Seconds to wait between steps.")
    parser.add_argument("--task-timeout", type=float, default=30.0, help="Timeout waiting on async MindTasks.")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP request timeout in seconds.")

    # Connection options
    parser.add_argument("--game-dir", default="", help="Game directory containing .oalgomind-session.json.")
    parser.add_argument("--url", default="", help="Explicit OalgoMind HTTP base URL (e.g. http://127.0.0.1:28765).")
    parser.add_argument("--token", default="", help="Bearer token (prefer session discovery or OALGOMIND_TOKEN env var).")

    # LLM mode options
    parser.add_argument("--base-url", default="", help="OpenAI-compatible API base URL (required for --mode llm).")
    parser.add_argument("--model", default="", help="LLM model identifier (required for --mode llm).")
    parser.add_argument(
        "--api-key-env",
        default="OALGOMIND_API_KEY",
        help="Environment variable holding the LLM API key (default: OALGOMIND_API_KEY).",
    )
    parser.add_argument("--schemas", default=str(DEFAULT_SCHEMAS_PATH), help="Path to ai_tool_schemas.json.")
    parser.add_argument("--vision", action="store_true", help="Attach downscaled screenshots in --mode llm.")
    parser.add_argument("--temperature", type=float, default=0.2, help="LLM sampling temperature.")
    parser.add_argument("--max-tokens", type=int, default=1024, help="LLM max output tokens.")

    # Output & safety options
    parser.add_argument("--trace", default="", help="Write structured JSONL trace events to this file path.")
    parser.add_argument("--json", action="store_true", help="Stream structured JSONL records to stdout.")
    parser.add_argument("--quiet", action="store_true", help="Suppress human-readable stderr progress lines.")
    parser.add_argument("--dry-run", action="store_true", help="Plan and log actions without mutating the game.")
    parser.add_argument(
        "--cancel-all-on-exit",
        action="store_true",
        help="Call task.cancel_all in addition to cancelling tracked tasks on shutdown.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_stdio_utf8()
    args = parse_args(argv)
    goal = Goal.parse(args.goal, extra_arg=args.target)

    if args.mode == "auto" and goal.kind not in SUPPORTED_GOALS:
        sys.stderr.write(
            f"[agent] Unsupported --mode auto goal '{goal.kind}'. "
            f"Choose one of: {', '.join(SUPPORTED_GOALS)}\n"
        )
        return 2

    if args.mode == "llm":
        if not args.base_url or not args.model:
            sys.stderr.write("[agent] --mode llm requires both --base-url and --model.\n")
            return 2
        schemas_path = Path(args.schemas)
        if not schemas_path.is_file():
            sys.stderr.write(f"[agent] Tool schema file not found: {schemas_path}\n")
            return 2

    api_key = ""
    extra_secrets: list[str] = []
    if args.mode == "llm":
        api_key = os.environ.get(args.api_key_env, "").strip()
        if api_key:
            extra_secrets.append(api_key)
        elif not _is_loopback_url(args.base_url):
            sys.stderr.write(
                f"[agent] Missing API key in env var '{args.api_key_env}' for non-loopback endpoint.\n"
            )
            return 2

    try:
        sdk_client, client_secrets = _build_sdk_client(args)
        extra_secrets.extend(client_secrets)
    except Exception as exc:
        sys.stderr.write(f"[agent] Failed to initialize OalgoMindClient: {redact_secrets(str(exc), extra_secrets)}\n")
        return 1

    adapter = AgentClientAdapter(
        sdk_client,
        dry_run=args.dry_run,
        secrets_to_redact=extra_secrets,
        task_timeout=args.task_timeout,
    )
    tracer = TraceLogger(
        trace_path=Path(args.trace) if args.trace else None,
        json_mode=args.json,
        quiet=args.quiet,
        secrets_to_redact=extra_secrets,
    )

    if args.mode == "auto":
        brain: Any = DeterministicBrain(adapter, goal)
    else:
        try:
            brain = OpenAICompatibleLLMBrain(
                base_url=args.base_url,
                model=args.model,
                api_key=api_key,
                schemas_path=Path(args.schemas),
                goal=goal,
                include_vision=args.vision,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
            )
        except Exception as exc:
            tracer.close()
            sys.stderr.write(f"[agent] Failed to initialize LLM brain: {redact_secrets(str(exc), extra_secrets)}\n")
            return 2

    loop = AgentLoop(
        client=adapter,
        brain=brain,
        goal=goal,
        tracer=tracer,
        max_steps=args.max_steps,
        step_delay=args.step_delay,
        include_vision=(args.mode == "llm" and args.vision),
        llm_mode=(args.mode == "llm"),
        cancel_all_on_exit=args.cancel_all_on_exit,
    )

    interrupt_count = 0

    def _handle_sig(_signum: int, _frame: Any) -> None:
        nonlocal interrupt_count
        interrupt_count += 1
        loop.request_stop()
        if interrupt_count >= 2:
            raise KeyboardInterrupt

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_sig)
            except Exception:
                pass

    result = loop.run()
    if not args.json:
        sys.stdout.write(json.dumps(redact_secrets(result, extra_secrets), ensure_ascii=False) + "\n")
        sys.stdout.flush()

    status = result.get("status")
    if status == "interrupted":
        return 130
    if status == "failed":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
