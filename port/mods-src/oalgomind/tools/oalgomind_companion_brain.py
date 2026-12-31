#!/usr/bin/env python3
"""Real-time Voice-to-AI-to-Voice and Chat co-op brain daemon for OalgoMind.

Subscribes to OalgoMind SSE ``/events`` (``companion.chat``, ``companion.alert``,
``companion.voice_heard``, ``companion.voice_ptt``) and dispatches companion actions +
spoken Simple Voice Chat replies via ``OalgoMindClient`` and ``oalgomind_voice_io``.

Providers (zero hardcoded API keys — secrets strictly read from env vars):
  - ``local``: Zero-API-key bilingual Italian/English planner.
  - ``openai``: Any OpenAI-compatible ``/v1/chat/completions`` endpoint with tool calling
    (OpenAI, Gemini OpenAI endpoint, Ollama, LM Studio, vLLM, local KAIRA).
  - ``player2``: Player2 desktop local compatibility (``http://127.0.0.1:4315``).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time
from typing import Any, Callable
import urllib.error
import urllib.request

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from oalgomind_sdk import (  # noqa: E402
    OalgoMindClient,
    OalgoMindError,
)
import oalgomind_voice_io as voice_io  # noqa: E402

SCHEMA_PATH = TOOLS_DIR / "ai_tool_schemas.json"
DEFAULT_SUBSCRIBED_TOPICS = (
    "companion.chat,companion.alert,companion.voice_heard,companion.voice_ptt,companion.tts_request"
)
DEFAULT_PLAYER2_URL = "http://127.0.0.1:4315"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_SYSTEM_PROMPT_IT = (
    "Sei Kaira, una compagna AI embodied in Minecraft 26.4 (OalgoCraft). "
    "Rispondi in modo naturale, conciso (1-2 frasi adatte alla voce), e usa i tool per agire nel mondo."
)
DEFAULT_SYSTEM_PROMPT_EN = (
    "You are Kaira, an embodied AI companion in Minecraft 26.4 (OalgoCraft). "
    "Reply naturally and concisely (1-2 short sentences ideal for voice chat), and use tools to act in-world."
)

_COUNT_RE = re.compile(r"\b(\d{1,3})\b")
_COORDS_RE = re.compile(r"(-?\d+)\s+(-?\d+)\s+(-?\d+)")

_ORE_ALIASES = {
    "diamante": "diamond_ore",
    "diamanti": "diamond_ore",
    "diamond": "diamond_ore",
    "diamonds": "diamond_ore",
    "ferro": "iron_ore",
    "iron": "iron_ore",
    "oro": "gold_ore",
    "gold": "gold_ore",
    "carbone": "coal_ore",
    "coal": "coal_ore",
    "rame": "copper_ore",
    "copper": "copper_ore",
    "pietra": "stone",
    "stone": "stone",
    "legno": "log",
    "wood": "log",
    "redstone": "redstone_ore",
    "smeraldo": "emerald_ore",
    "emerald": "emerald_ore",
}

_MOB_ALIASES = {
    "zombie": "zombie",
    "zombi": "zombie",
    "scheletro": "skeleton",
    "skeleton": "skeleton",
    "creeper": "creeper",
    "ragno": "spider",
    "spider": "spider",
    "enderman": "enderman",
    "strega": "witch",
    "witch": "witch",
    "slime": "slime",
    "hostile": "hostile",
    "ostile": "hostile",
    "mostro": "hostile",
    "mob": "hostile",
}


def _log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    sys.stderr.write(f"[{ts}] [companion-brain] {msg}\n")
    sys.stderr.flush()


def _extract_count(low: str, default: int = 8) -> int:
    m = _COUNT_RE.search(low)
    if not m:
        return default
    return max(1, min(64, int(m.group(1))))


def _is_italian(lang: str) -> bool:
    return (lang or "it").strip().lower().startswith("it")


def _extract_after_keywords(text: str, keywords: tuple[str, ...]) -> str:
    low = text.lower()
    for kw in keywords:
        idx = low.find(kw)
        if idx >= 0:
            tail = text[idx + len(kw) :].strip(" :,.!?")
            tail = re.sub(r"^\d+\s+", "", tail).strip()
            if tail:
                return tail
    return ""


def _strip_mentions(text: str) -> str:
    return re.sub(r"@[A-Za-z0-9_]+", "", text).strip()


def plan_local(
    text: str,
    *,
    lang: str = "it",
    companion_name: str | None = None,
) -> dict[str, Any]:
    """Zero-API-key bilingual Italian/English planner returning ``{reply, tool_calls}``."""
    it = _is_italian(lang)
    clean = _strip_mentions(text)
    low = clean.lower().strip()
    target = {"name": companion_name} if companion_name else {}

    if not low:
        return {
            "reply": "Eccomi, dimmi pure cosa devo fare." if it else "I'm here, tell me what to do.",
            "tool_calls": [],
        }

    # Mute / silence / stop speech
    if any(k in low for k in ("zitto", "zitta", "silenzio", "smetti di parlare", "mute", "shut up", "be quiet")):
        return {
            "reply": "",
            "mute_tts": True,
            "tool_calls": [{"name": "mc_companion_voice_stop", "arguments": dict(target)}],
        }

    # Stop / cancel all tasks
    if any(k in low for k in ("basta", "ferma tutto", "annulla", "cancel", "stop all", "stop")) and not any(
        k in low for k in ("parlare", "stay", "resta")
    ):
        return {
            "reply": "Fermo tutto subito." if it else "Stopping all tasks right now.",
            "tool_calls": [{"name": "mc_companion_stop", "arguments": dict(target)}],
        }

    # Follow
    if any(k in low for k in ("seguimi", "vienimi dietro", "follow me", "follow")):
        return {
            "reply": "Ti seguo!" if it else "Following you!",
            "tool_calls": [{"name": "mc_companion_follow", "arguments": dict(target)}],
        }

    # Stay
    if any(k in low for k in ("fermati", "resta qui", "aspetta", "rimani qui", "stay here", "stay", "wait here")):
        return {
            "reply": "Resto qui in attesa." if it else "Staying right here.",
            "tool_calls": [{"name": "mc_companion_stay", "arguments": dict(target)}],
        }

    # Come / teleport
    if any(k in low for k in ("vieni", "raggiungimi", "teletrasporta", "come here", "come", "teleport", "tp")):
        m = _COORDS_RE.search(clean)
        if m:
            args = dict(target, x=float(m.group(1)), y=float(m.group(2)), z=float(m.group(3)))
            return {
                "reply": f"Vado alle coordinate {m.group(1)} {m.group(2)} {m.group(3)}." if it else f"Heading to {m.group(1)} {m.group(2)} {m.group(3)}.",
                "tool_calls": [{"name": "mc_companion_goto", "arguments": args}],
            }
        return {
            "reply": "Arrivo subito da te!" if it else "On my way to you!",
            "tool_calls": [{"name": "mc_companion_teleport", "arguments": dict(target, to_player=True)}],
        }

    # Chop wood
    if any(k in low for k in ("taglia legna", "tagliare legna", "abbatti", "legna", "chop wood", "chop trees", "chop")):
        cnt = _extract_count(low, default=12)
        return {
            "reply": f"Vado a tagliare {cnt} blocchi di legna." if it else f"Chopping {cnt} logs now.",
            "tool_calls": [{"name": "mc_companion_chop", "arguments": dict(target, count=cnt, replant=True)}],
        }

    # Mine ore / blocks
    if any(k in low for k in ("scava", "mina", "estrai", "mine ", "dig ")):
        cnt = _extract_count(low, default=8)
        query = "iron_ore"
        for alias, block_name in _ORE_ALIASES.items():
            if alias in low:
                query = block_name
                break
        return {
            "reply": f"Scavo fino a {cnt} di {query}." if it else f"Mining up to {cnt} {query}.",
            "tool_calls": [{"name": "mc_companion_mine", "arguments": dict(target, query=query, count=cnt)}],
        }

    # Guard / defend
    if any(k in low for k in ("difendimi", "proteggimi", "guardia", "guard me", "defend me", "protect me", "guard")):
        return {
            "reply": "Attivo la modalità guardia intorno a te." if it else "Guarding your perimeter.",
            "tool_calls": [{"name": "mc_companion_guard", "arguments": dict(target, radius=16.0)}],
        }

    # Attack
    if any(k in low for k in ("attacca", "colpisci", "uccidi", "attack", "kill", "fight")):
        mob = "hostile"
        for alias, mob_name in _MOB_ALIASES.items():
            if alias in low:
                mob = mob_name
                break
        return {
            "reply": f"Attacco il bersaglio {mob}!" if it else f"Engaging {mob}!",
            "tool_calls": [{"name": "mc_companion_attack", "arguments": dict(target, entity_type=mob)}],
        }

    # Craft
    if any(k in low for k in ("crafta", "crea ", "fabbrica", "craft ")):
        cnt = _extract_count(low, default=1)
        item = _extract_after_keywords(clean, ("crafta", "fabbrica", "craft", "crea"))
        item_id = item.lower().replace(" ", "_") if item else "torch"
        return {
            "reply": f"Provo a craftare {cnt} {item_id}." if it else f"Crafting {cnt} {item_id}.",
            "tool_calls": [{"name": "mc_companion_craft", "arguments": dict(target, item=item_id, count=cnt)}],
        }

    # Give item
    if any(k in low for k in ("dammi", "passami", "give me", "give ")):
        cnt = _extract_count(low, default=1)
        query = _extract_after_keywords(clean, ("dammi", "passami", "give me", "give")) or "torch"
        return {
            "reply": f"Ti passo {cnt} {query}." if it else f"Passing you {cnt} {query}.",
            "tool_calls": [{"name": "mc_companion_give", "arguments": dict(target, query=query, count=cnt)}],
        }

    # Equip
    if any(k in low for k in ("equipaggia", "armati", "equip")):
        query = _extract_after_keywords(clean, ("equipaggia", "equip")) or "auto"
        return {
            "reply": "Aggiorno l'equipaggiamento." if it else "Updating my equipment.",
            "tool_calls": [{"name": "mc_companion_equip", "arguments": dict(target, query=query)}],
        }

    # Server perf / lag audit
    if any(k in low for k in ("lag", "tps", "mspt", "perf", "audit", "prestazioni")):
        return {
            "reply": "Controllo TPS, MSPT e carico del server." if it else "Checking server TPS, MSPT, and load.",
            "tool_calls": [{"name": "mc_debug_server_perf", "arguments": {}}],
        }

    # Inspect area / block
    if any(k in low for k in ("area", "dintorni", "hotspot", "spawner", "entità intorno")):
        return {
            "reply": "Ispeziono l'area intorno a noi." if it else "Inspecting the surrounding area.",
            "tool_calls": [{"name": "mc_debug_inspect_area", "arguments": {"radius": 24}}],
        }

    # Inventory
    if any(k in low for k in ("inventario", "cosa hai", "inventory", "items")):
        return {
            "reply": "Controllo il mio inventario." if it else "Checking my inventory.",
            "tool_calls": [{"name": "mc_companion_inventory", "arguments": dict(target)}],
        }

    # Status
    if any(k in low for k in ("stato", "come stai", "vita", "salute", "status", "how are you", "hp")):
        return {
            "reply": "Controllo il mio stato attuale." if it else "Checking my current status.",
            "tool_calls": [{"name": "mc_companion_status", "arguments": dict(target)}],
        }

    # Greeting / help
    if any(k in low for k in ("ciao", "salve", "ehi", "buongiorno", "hello", "hey", "hi ", "help", "aiuto")) or low == "hi":
        if it:
            return {
                "reply": "Ciao! Posso seguirti, scavare, tagliare legna, difenderti, craftare o controllare lag e TPS.",
                "tool_calls": [],
            }
        return {
            "reply": "Hey! I can follow, mine, chop wood, guard you, craft items, or audit server TPS and lag.",
            "tool_calls": [],
        }

    # Fallback: forward natural language order to in-game companion router
    return {
        "reply": f"Ricevuto: {clean}" if it else f"Got it: {clean}",
        "tool_calls": [{"name": "mc_companion_order", "arguments": dict(target, order=clean, lang=lang)}],
    }


def _load_companion_openai_tools() -> list[dict[str, Any]]:
    if not SCHEMA_PATH.is_file():
        return []
    bundle = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    allowed_prefixes = ("mc_companion_", "mc_debug_")
    allowed_exact = {"mc_state", "mc_vitals", "mc_hazards", "mc_entities", "mc_raycast"}
    tools: list[dict[str, Any]] = []
    for entry in bundle.get("openai", []):
        fn = entry.get("function", {})
        name = fn.get("name", "")
        if name.startswith(allowed_prefixes) or name in allowed_exact:
            tools.append(entry)
    return tools


def _summarize_tool_result(tool_name: str, result: Any, *, lang: str) -> str:
    it = _is_italian(lang)
    if not isinstance(result, dict):
        return ""
    if result.get("ok") is False:
        err = result.get("message") or result.get("error") or "errore"
        return f"Non ci sono riuscita: {err}" if it else f"I could not complete that: {err}"
    if tool_name == "mc_debug_server_perf":
        tps = result.get("tps")
        mspt = result.get("msptMean") or result.get("mspt")
        if tps is not None:
            if mspt is not None:
                return f"TPS {tps}, MSPT medio {mspt}." if it else f"TPS {tps}, mean MSPT {mspt}."
            return f"TPS attuale {tps}." if it else f"Current TPS is {tps}."
    if tool_name == "mc_companion_status":
        hp = result.get("health")
        task = result.get("activeTask") or result.get("statusText")
        if hp is not None:
            extra = f", task: {task}" if task else ""
            return f"Salute {hp}{extra}." if it else f"Health {hp}{extra}."
    return ""


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"LLM HTTP {exc.code}: {detail}") from exc
    return json.loads(raw.decode("utf-8", errors="replace"))


class ToolDispatcher:
    """Executes MCP-style tool calls directly against an :class:`OalgoMindClient`."""

    def __init__(self, client: OalgoMindClient, *, default_name: str | None = None) -> None:
        self.client = client
        self.default_name = default_name

    def call(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = dict(arguments or {})
        name = args.get("name") or self.default_name
        c = self.client

        dispatch_map: dict[str, Callable[[], dict[str, Any]]] = {
            "mc_companion_spawn": lambda: c.companion_spawn(
                preset=args.get("preset"),
                name=name,
                role=args.get("role"),
                skin_id=args.get("skin_id"),
                slim=args.get("slim"),
                personality=args.get("personality"),
                ai_mode=args.get("ai_mode"),
                auto_chat=args.get("auto_chat"),
                voice_enabled=args.get("voice_enabled"),
                x=args.get("x"),
                y=args.get("y"),
                z=args.get("z"),
            ),
            "mc_companion_dismiss": lambda: c.companion_dismiss(name=name, uuid=args.get("uuid"), all=bool(args.get("all", False))),
            "mc_companion_list": lambda: c.companion_list(all=bool(args.get("all", False))),
            "mc_companion_status": lambda: c.companion_status(name=name, uuid=args.get("uuid")),
            "mc_companion_say": lambda: c.companion_say(str(args.get("text", "")), name=name, uuid=args.get("uuid")),
            "mc_companion_order": lambda: c.companion_order(str(args.get("order", "")), name=name, uuid=args.get("uuid"), lang=args.get("lang")),
            "mc_companion_mode": lambda: c.companion_mode(str(args.get("mode", "hybrid")), name=name, uuid=args.get("uuid")),
            "mc_companion_teleport": lambda: c.companion_teleport(
                name=name, uuid=args.get("uuid"), x=args.get("x"), y=args.get("y"), z=args.get("z"), to_player=args.get("to_player")
            ),
            "mc_companion_follow": lambda: c.companion_follow(
                name=name, uuid=args.get("uuid"), target=args.get("target"), min_dist=args.get("min_dist"), max_dist=args.get("max_dist")
            ),
            "mc_companion_stay": lambda: c.companion_stay(name=name, uuid=args.get("uuid")),
            "mc_companion_goto": lambda: c.companion_goto(
                float(args["x"]), float(args["y"]), float(args["z"]), name=name, uuid=args.get("uuid"), tolerance=args.get("tolerance")
            ),
            "mc_companion_mine": lambda: c.companion_mine(
                str(args.get("query", "iron_ore")), count=int(args.get("count", 16)), radius=int(args.get("radius", 24)), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_chop": lambda: c.companion_chop(
                count=int(args.get("count", 16)), radius=int(args.get("radius", 24)), replant=bool(args.get("replant", True)), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_break": lambda: c.companion_break_block(int(args["x"]), int(args["y"]), int(args["z"]), name=name, uuid=args.get("uuid")),
            "mc_companion_place": lambda: c.companion_place_block(
                int(args["x"]), int(args["y"]), int(args["z"]), str(args["item"]), face=args.get("face"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_interact": lambda: c.companion_interact_block(
                int(args["x"]), int(args["y"]), int(args["z"]), face=args.get("face"), hand=args.get("hand"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_craft": lambda: c.companion_craft(str(args["item"]), count=int(args.get("count", 1)), name=name, uuid=args.get("uuid")),
            "mc_companion_store": lambda: c.companion_store(int(args["x"]), int(args["y"]), int(args["z"]), filter=args.get("filter"), name=name, uuid=args.get("uuid")),
            "mc_companion_take": lambda: c.companion_take(
                int(args["x"]), int(args["y"]), int(args["z"]), str(args["query"]), count=int(args.get("count", 64)), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_give": lambda: c.companion_give(
                str(args["query"]), count=int(args.get("count", 1)), name=name, uuid=args.get("uuid"), target=args.get("target")
            ),
            "mc_companion_equip": lambda: c.companion_equip(str(args.get("query", "auto")), name=name, uuid=args.get("uuid")),
            "mc_companion_attack": lambda: c.companion_attack(
                target_uuid=args.get("target_uuid"), entity_type=args.get("entity_type"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_guard": lambda: c.companion_guard(radius=float(args.get("radius", 16.0)), name=name, uuid=args.get("uuid"), target=args.get("target")),
            "mc_companion_build_schematic": lambda: c.companion_build_schematic(
                int(args["origin_x"]),
                int(args["origin_y"]),
                int(args["origin_z"]),
                schematic=args.get("schematic"),
                path=args.get("path"),
                dry_run=bool(args.get("dry_run", False)),
                name=name,
                uuid=args.get("uuid"),
            ),
            "mc_companion_inventory": lambda: c.companion_inventory(name=name, uuid=args.get("uuid")),
            "mc_companion_stop": lambda: c.companion_stop(name=name, uuid=args.get("uuid"), all=bool(args.get("all", False))),
            "mc_companion_voice_status": lambda: c.companion_voice_status(),
            "mc_companion_voice_recent": lambda: c.companion_voice_recent(limit=int(args.get("limit", 20)), since=args.get("since")),
            "mc_companion_voice_stop": lambda: c.companion_voice_stop(name=name, uuid=args.get("uuid"), all=bool(args.get("all", False))),
            "mc_companion_voice_config": lambda: c.companion_voice_config(
                hearing_enabled=args.get("hearing_enabled"),
                hearing_radius=args.get("hearing_radius"),
                voice_distance=args.get("voice_distance"),
                allow_group_chat=args.get("allow_group_chat"),
                muted=args.get("muted"),
                player_uuid=args.get("player_uuid"),
            ),
            "mc_debug_inspect_block": lambda: c.debug_inspect_block(int(args["x"]), int(args["y"]), int(args["z"]), dimension=args.get("dimension")),
            "mc_debug_inspect_entity": lambda: c.debug_inspect_entity(entity_uuid=args.get("entity_uuid"), entity_id=args.get("entity_id"), name=args.get("name")),
            "mc_debug_inspect_area": lambda: c.debug_inspect_area(
                x=args.get("x"), y=args.get("y"), z=args.get("z"), radius=int(args.get("radius", 24)), dimension=args.get("dimension")
            ),
            "mc_debug_test_block": lambda: c.debug_test_block(
                str(args["block_id"]),
                x=args.get("x"),
                y=args.get("y"),
                z=args.get("z"),
                interact=bool(args.get("interact", True)),
                cleanup=bool(args.get("cleanup", True)),
                name=name,
            ),
            "mc_debug_test_item": lambda: c.debug_test_item(str(args["item_id"]), action=str(args.get("action", "inspect")), name=name),
            "mc_debug_test_recipe": lambda: c.debug_test_recipe(str(args["recipe_or_item"])),
            "mc_debug_test_entity": lambda: c.debug_test_entity(str(args["entity_type"]), cleanup=bool(args.get("cleanup", True)), name=name),
            "mc_debug_audit_mod": lambda: c.debug_audit_mod(str(args["mod_id"]), radius=int(args.get("radius", 32))),
            "mc_debug_server_perf": lambda: c.debug_server_perf(),
            "mc_debug_server_logs": lambda: c.debug_server_logs(limit=int(args.get("limit", 50)), level=args.get("level"), search=args.get("search")),
            "mc_state": lambda: c.state(include_inventory=bool(args.get("include_inventory", False))),
            "mc_vitals": lambda: c.vitals(),
            "mc_hazards": lambda: c.hazards(radius=int(args.get("radius", 8))),
            "mc_entities": lambda: c.entities(radius=float(args.get("radius", 48.0)), filter=args.get("filter")),
            "mc_raycast": lambda: c.raycast(distance=float(args.get("distance", 32.0))),
        }

        fn = dispatch_map.get(tool_name)
        if fn is None:
            return {"ok": False, "error": "UNKNOWN_TOOL", "tool": tool_name}
        try:
            return fn()
        except OalgoMindError as exc:
            return {"ok": False, "error": "RPC_ERROR", "message": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": "TOOL_ERROR", "message": str(exc)}


class CompanionBrain:
    """Real-time Voice-to-AI-to-Voice & Chat orchestrator over OalgoMind SSE events."""

    def __init__(
        self,
        client: OalgoMindClient,
        *,
        provider: str = "local",
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        stt_backend: str = "auto",
        tts_backend: str = "windows",
        voice: str | None = None,
        lang: str = "it",
        companion_name: str = "Kaira",
        preset: str = "kaira",
        barge_in: bool = False,
        speak_enabled: bool = True,
        system_prompt: str | None = None,
        alert_cooldown_s: float = 8.0,
        tts_fn: Callable[..., dict[str, Any]] | None = None,
        stt_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.client = client
        self.provider = provider.strip().lower()
        self.stt_backend = stt_backend.strip().lower()
        self.tts_backend = tts_backend.strip().lower()
        self.voice = voice
        self.lang = lang.strip().lower() or "it"
        self.companion_name = companion_name
        self.preset = preset
        self.barge_in = bool(barge_in)
        self.speak_enabled = bool(speak_enabled)
        self.alert_cooldown_s = float(alert_cooldown_s)
        self.dispatcher = ToolDispatcher(client, default_name=companion_name)
        self.tts_fn = tts_fn or voice_io.synthesize_speech
        self.stt_fn = stt_fn or voice_io.transcribe_audio

        if self.provider == "player2":
            self.base_url = (base_url or os.environ.get("PLAYER2_URL") or DEFAULT_PLAYER2_URL).rstrip("/")
            self.api_key_env = "PLAYER2_API_KEY"
            self.model = model or "default"
        else:
            self.base_url = (
                base_url
                or os.environ.get("OPENAI_BASE_URL")
                or os.environ.get("LLM_BASE_URL")
                or DEFAULT_OPENAI_BASE_URL
            ).rstrip("/")
            self.api_key_env = api_key_env
            self.model = model or os.environ.get("OPENAI_MODEL") or os.environ.get("LLM_MODEL") or DEFAULT_OPENAI_MODEL

        self.system_prompt = system_prompt or (
            DEFAULT_SYSTEM_PROMPT_IT if _is_italian(self.lang) else DEFAULT_SYSTEM_PROMPT_EN
        )
        self._tools_schema = _load_companion_openai_tools() if self.provider in ("openai", "player2") else []
        self._history: list[dict[str, Any]] = []
        self._seen_ids: set[str] = set()
        self._last_alert_ts: dict[str, float] = {}
        self.stats = {
            "events_processed": 0,
            "voice_heard": 0,
            "chat_events": 0,
            "alerts": 0,
            "ptt_events": 0,
            "tool_calls": 0,
            "replies_sent": 0,
            "tts_sent": 0,
            "tts_requests": 0,
            "barge_ins": 0,
        }

    def ensure_spawned(self) -> dict[str, Any]:
        """Spawn the configured companion if not already active."""
        try:
            listing = self.client.companion_list()
            items = listing.get("companions") or listing.get("list") or []
            for entry in items:
                if isinstance(entry, dict) and str(entry.get("name", "")).lower() == self.companion_name.lower():
                    return {"ok": True, "alreadySpawned": True, "name": self.companion_name}
        except Exception:
            pass
        return self.client.companion_spawn(preset=self.preset, name=self.companion_name, ai_mode="external")

    def _read_api_key(self) -> str:
        for env_name in (self.api_key_env, "OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def _maybe_barge_in(self) -> None:
        if not self.barge_in:
            return
        try:
            self.client.companion_voice_stop(name=self.companion_name)
            self.stats["barge_ins"] += 1
        except Exception as exc:
            _log(f"barge-in stop failed: {exc}")

    def _respond(self, text: str, *, companion_name: str | None = None, interrupt: bool = False) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        target = companion_name or self.companion_name
        try:
            self.client.companion_say(clean, name=target)
            self.stats["replies_sent"] += 1
        except Exception as exc:
            _log(f"companion.say failed: {exc}")

        if self.speak_enabled:
            tts_res = self.tts_fn(clean, backend=self.tts_backend, lang=self.lang, voice=self.voice)
            if tts_res.get("ok") and tts_res.get("wav_base64"):
                try:
                    self.client.companion_speak_audio(
                        tts_res["wav_base64"],
                        fmt="wav",
                        label=clean[:120],
                        interrupt=interrupt or self.barge_in,
                        name=target,
                    )
                    self.stats["tts_sent"] += 1
                except Exception as exc:
                    _log(f"companion.speak_audio failed: {exc}")
            elif not tts_res.get("ok"):
                _log(f"TTS unavailable ({tts_res.get('error')}): {tts_res.get('message')}")

    def _ask_openai_compat(self, user_text: str, *, context: dict[str, Any] | None = None) -> tuple[str, list[dict[str, Any]]]:
        api_key = self._read_api_key()
        headers: dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if self.provider == "player2":
            headers["player2-game-key"] = "oalgomind"

        messages: list[dict[str, Any]] = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self._history[-8:])
        user_content = user_text
        if context:
            ctx_json = json.dumps(context, ensure_ascii=False)[:600]
            user_content = f"{user_text}\n\n[context: {ctx_json}]"
        messages.append({"role": "user", "content": user_content})

        endpoint = (
            f"{self.base_url}/chat/completions"
            if self.base_url.endswith("/v1")
            else f"{self.base_url}/v1/chat/completions"
        )
        executed: list[dict[str, Any]] = []
        final_reply = ""

        for _round in range(4):
            payload: dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "temperature": 0.4,
            }
            if self._tools_schema and self.provider == "openai":
                payload["tools"] = self._tools_schema
                payload["tool_choice"] = "auto"

            resp = _http_post_json(endpoint, payload, headers=headers, timeout=45.0)
            choices = resp.get("choices") or []
            if not choices:
                break
            msg = choices[0].get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            content = msg.get("content") or ""
            if tool_calls:
                messages.append(msg)
                for tc in tool_calls:
                    fn = tc.get("function") or {}
                    t_name = str(fn.get("name") or "")
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        t_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except json.JSONDecodeError:
                        t_args = {}
                    res = self.dispatcher.call(t_name, t_args)
                    self.stats["tool_calls"] += 1
                    executed.append({"tool": t_name, "result": res})
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", t_name),
                            "content": json.dumps(res, ensure_ascii=False)[:1800],
                        }
                    )
                continue
            final_reply = str(content).strip()
            break

        self._history.append({"role": "user", "content": user_text})
        if final_reply:
            self._history.append({"role": "assistant", "content": final_reply})
        return final_reply, executed

    def process_user_input(
        self,
        text: str,
        *,
        speaker: str = "player",
        companion_name: str | None = None,
        context: dict[str, Any] | None = None,
        interrupt: bool = False,
    ) -> dict[str, Any]:
        """Plan and execute a single chat or transcribed-voice utterance."""
        clean = (text or "").strip()
        if not clean:
            return {"ok": True, "skipped": True}
        target = companion_name or self.companion_name

        if self.provider == "local":
            plan = plan_local(clean, lang=self.lang, companion_name=target)
            reply = str(plan.get("reply") or "")
            executed: list[dict[str, Any]] = []
            for tc in plan.get("tool_calls", []):
                res = self.dispatcher.call(tc["name"], tc.get("arguments"))
                self.stats["tool_calls"] += 1
                executed.append({"tool": tc["name"], "result": res})
                extra = _summarize_tool_result(tc["name"], res, lang=self.lang)
                if extra and tc["name"] in ("mc_debug_server_perf", "mc_companion_status"):
                    reply = extra
                elif res.get("ok") is False and extra:
                    reply = extra
            if not plan.get("mute_tts") and reply:
                self._respond(reply, companion_name=target, interrupt=interrupt)
            return {"ok": True, "provider": "local", "reply": reply, "executed": executed}

        try:
            reply, executed = self._ask_openai_compat(f"{speaker}: {clean}", context=context)
        except Exception as exc:
            _log(f"Provider {self.provider!r} failed ({exc}); falling back to local planner")
            fallback = plan_local(clean, lang=self.lang, companion_name=target)
            reply = str(fallback.get("reply") or "")
            executed = []
            for tc in fallback.get("tool_calls", []):
                res = self.dispatcher.call(tc["name"], tc.get("arguments"))
                self.stats["tool_calls"] += 1
                executed.append({"tool": tc["name"], "result": res})
        if reply:
            self._respond(reply, companion_name=target, interrupt=interrupt)
        return {"ok": True, "provider": self.provider, "reply": reply, "executed": executed}

    def handle_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Handle a single SSE event dictionary from ``/events``."""
        topic = str(event.get("topic") or "").lower()
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        self.stats["events_processed"] += 1

        if topic == "companion.chat":
            self.stats["chat_events"] += 1
            msg_id = str(data.get("id") or data.get("messageId") or event.get("seq") or "")
            if msg_id and f"chat:{msg_id}" in self._seen_ids:
                return {"ok": True, "duplicate": True}
            if msg_id:
                self._seen_ids.add(f"chat:{msg_id}")
            sender = str(data.get("playerName") or data.get("sender") or data.get("player") or "player")
            text = str(data.get("message") or data.get("text") or data.get("rawText") or "")
            target = data.get("companionName") or data.get("name") or self.companion_name
            ctx = data.get("nearbyContext") if isinstance(data.get("nearbyContext"), dict) else data.get("context")
            if not text.strip():
                return {"ok": True, "skipped": True}
            self._maybe_barge_in()
            return self.process_user_input(
                text,
                speaker=sender,
                companion_name=str(target),
                context=ctx if isinstance(ctx, dict) else None,
            )

        if topic == "companion.voice_heard":
            self.stats["voice_heard"] += 1
            utt_id = str(data.get("utterance_id") or data.get("utteranceId") or data.get("id") or "")
            if utt_id and f"utt:{utt_id}" in self._seen_ids:
                return {"ok": True, "duplicate": True}
            if utt_id:
                self._seen_ids.add(f"utt:{utt_id}")

            self._maybe_barge_in()
            transcript = str(data.get("transcript") or data.get("text") or "").strip()
            if not transcript:
                raw_b64 = data.get("audioBase64") or data.get("wavBase64") or data.get("audio_base64")
                if not raw_b64 and utt_id:
                    try:
                        audio_res = self.client.companion_voice_audio(utt_id)
                        raw_b64 = (
                            audio_res.get("audioBase64")
                            or audio_res.get("base64")
                            or audio_res.get("data")
                        )
                    except Exception as exc:
                        return {"ok": False, "error": "AUDIO_FETCH_FAILED", "message": str(exc)}
                if not raw_b64 or not isinstance(raw_b64, str):
                    return {"ok": False, "error": "MISSING_AUDIO", "utterance_id": utt_id}
                try:
                    wav_bytes = base64.b64decode(raw_b64)
                except Exception as exc:
                    return {"ok": False, "error": "INVALID_AUDIO_BASE64", "message": str(exc)}
                stt_res = self.stt_fn(wav_bytes, backend=self.stt_backend, lang=self.lang)
                if not stt_res.get("ok"):
                    return {"ok": False, "error": stt_res.get("error", "STT_FAILED"), "message": stt_res.get("message")}
                transcript = str(stt_res.get("text") or "").strip()
            if not transcript:
                return {"ok": True, "silent": True, "utterance_id": utt_id}
            speaker = str(data.get("speaker_name") or data.get("speakerName") or data.get("speaker") or "player")
            target = data.get("companionName") or data.get("companion_name") or self.companion_name
            return self.process_user_input(
                transcript,
                speaker=speaker,
                companion_name=str(target),
                context={"utterance_id": utt_id, "whispering": bool(data.get("whispering", False))},
                interrupt=self.barge_in,
            )

        if topic == "companion.tts_request":
            self.stats["tts_requests"] += 1
            text = str(data.get("text") or "").strip()
            if not text:
                return {"ok": True, "skipped": True}
            if not self.speak_enabled:
                return {"ok": True, "skipped": True, "reason": "speak_disabled"}
            target_name = data.get("companionName") or data.get("name") or self.companion_name
            target_uuid = data.get("companionUuid") or data.get("uuid")
            tts_res = self.tts_fn(text, backend=self.tts_backend, lang=self.lang, voice=self.voice)
            if not tts_res.get("ok") or not tts_res.get("wav_base64"):
                return {
                    "ok": False,
                    "error": tts_res.get("error", "TTS_FAILED"),
                    "message": tts_res.get("message", "TTS synthesis failed"),
                }
            try:
                self.client.companion_speak_audio(
                    tts_res["wav_base64"],
                    fmt="wav",
                    label=text[:120],
                    interrupt=bool(data.get("interrupt", self.barge_in)),
                    name=str(target_name) if target_name else None,
                    uuid=str(target_uuid) if target_uuid else None,
                )
                self.stats["tts_sent"] += 1
                return {"ok": True, "tts_only": True, "companionName": target_name}
            except Exception as exc:
                return {"ok": False, "error": "SPEAK_AUDIO_FAILED", "message": str(exc)}

        if topic == "companion.voice_ptt":
            self.stats["ptt_events"] += 1
            state = str(data.get("state") or data.get("action") or "").lower()
            if state == "start":
                self._maybe_barge_in()
            return {"ok": True, "ptt_state": state}

        if topic == "companion.alert":
            self.stats["alerts"] += 1
            kind = str(data.get("kind") or data.get("type") or "alert")
            now = time.monotonic()
            prev = self._last_alert_ts.get(kind, 0.0)
            if now - prev < self.alert_cooldown_s:
                return {"ok": True, "throttled": True, "kind": kind}
            self._last_alert_ts[kind] = now
            msg = str(data.get("message") or data.get("text") or "").strip()
            if msg:
                target = data.get("companionName") or self.companion_name
                self._respond(msg, companion_name=str(target), interrupt=False)
            return {"ok": True, "alert": kind, "message": msg}

        return {"ok": True, "ignored": topic}

    def run_forever(self, *, stop_event: threading.Event | None = None, auto_spawn: bool = False) -> int:
        if auto_spawn:
            try:
                _log(f"Ensuring companion '{self.companion_name}' ({self.preset}) is spawned...")
                res = self.ensure_spawned()
                _log(f"Spawn status: ok={res.get('ok', True)} already={res.get('alreadySpawned', False)}")
            except Exception as exc:
                _log(f"Auto-spawn warning: {exc}")

        _log(
            f"Listening on {self.client.base_url}/events "
            f"(provider={self.provider}, stt={self.stt_backend}, tts={self.tts_backend}, lang={self.lang}, barge_in={self.barge_in})"
        )
        for ev in self.client.stream_events(
            topics=DEFAULT_SUBSCRIBED_TOPICS,
            reconnect=True,
            stop_event=stop_event,
        ):
            try:
                out = self.handle_event(dict(ev))
                if out.get("ok") is False:
                    _log(f"Event {ev.topic} error: {out.get('error')} {out.get('message', '')}")
            except Exception as exc:
                _log(f"Error handling event {ev.topic}: {exc}")
        return 0


def run_self_test() -> int:
    """Run offline self-test exercising SSE handling, IT/EN local planner, barge-in, and mock RPC dispatch."""
    import http.server

    calls: list[tuple[str, dict[str, Any]]] = []
    fake_wav = voice_io.generate_sine_wav(440.0, 0.2, 16000, 0.2)
    fake_wav_b64 = base64.b64encode(fake_wav).decode("ascii")
    token = "selftest-token"

    sse_events = [
        {
            "seq": 1,
            "topic": "companion.chat",
            "data": {
                "companionUuid": "comp-1",
                "companionName": "Kaira",
                "playerName": "tester",
                "message": "seguimi",
                "rawText": "@Kaira seguimi",
                "nearbyContext": {"dimension": "minecraft:overworld", "x": 1.0, "y": 64.0, "z": 2.0},
            },
        },
        {
            "seq": 2,
            "topic": "companion.voice_heard",
            "data": {
                "utterance_id": "u1",
                "speaker_name": "tester",
                "speaker_uuid": "p-1",
                "duration_ms": 600,
                "rms": 1200.0,
                "whispering": False,
                "timestamp_ms": 1700000002000,
                "audio_bytes": len(fake_wav),
                "companion_ids": ["comp-1"],
            },
        },
        {"seq": 3, "topic": "companion.voice_ptt", "data": {"state": "start"}},
        {"seq": 4, "topic": "companion.alert", "data": {"kind": "low_hp", "message": "Attenzione, salute bassa!"}},
        {
            "seq": 5,
            "topic": "companion.chat",
            "data": {
                "companionUuid": "comp-1",
                "companionName": "Kaira",
                "playerName": "tester",
                "message": "check server lag",
            },
        },
        {
            "seq": 6,
            "topic": "companion.tts_request",
            "data": {"companionUuid": "comp-1", "companionName": "Kaira", "text": "Test voce da web console"},
        },
    ]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/events"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for ev in sse_events:
                    frame = f"id: {ev['seq']}\nevent: {ev['topic']}\ndata: {json.dumps(ev)}\n\n"
                    self.wfile.write(frame.encode("utf-8"))
                self.wfile.flush()
                return
            self._send_json(404, {"ok": False})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            method = body.get("method", "")
            params = body.get("params") or {}
            calls.append((method, params))
            if method == "companion.voice_audio":
                self._send_json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"ok": True, "utteranceId": params.get("utteranceId"), "format": "wav", "sampleRate": 16000, "bytes": len(fake_wav), "audioBase64": fake_wav_b64}})
            elif method == "debug.server_perf":
                self._send_json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"ok": True, "tps": 20.0, "msptMean": 4.5}})
            else:
                self._send_json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"ok": True}})

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = int(server.server_address[1])
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        client = OalgoMindClient(base_url=f"http://127.0.0.1:{port}", token=token, timeout=5.0, max_retries=0)
        brain = CompanionBrain(
            client,
            provider="local",
            lang="it",
            companion_name="Kaira",
            barge_in=True,
            tts_fn=lambda text, **kw: {"ok": True, "wav_base64": fake_wav_b64, "backend": "mock"},
            stt_fn=lambda wav, **kw: {"ok": True, "text": "scava 6 diamanti", "backend": "mock"},
        )
        for ev in client.stream_events(topics=DEFAULT_SUBSCRIBED_TOPICS, reconnect=False, timeout=5.0):
            brain.handle_event(dict(ev))

        methods = [m for m, _ in calls]
        assert "companion.follow" in methods, methods
        assert "companion.voice_audio" in methods, methods
        assert "companion.mine" in methods, methods
        assert "companion.voice_stop" in methods, methods
        assert "companion.say" in methods, methods
        assert "companion.speak_audio" in methods, methods
        assert "debug.server_perf" in methods, methods
        assert brain.stats["tts_requests"] == 1, brain.stats
        # tts_request must send speak_audio WITHOUT duplicating companion.say
        assert methods.count("companion.speak_audio") == 5, methods
        assert methods.count("companion.say") == 4, methods
        tts_call = [p for m, p in calls if m == "companion.speak_audio"][-1]
        assert tts_call.get("uuid") == "comp-1" and tts_call.get("label") == "Test voce da web console", tts_call

        # Quick English planner verification
        en_chop = plan_local("chop 10 wood please", lang="en", companion_name="Kaira")
        assert en_chop["tool_calls"][0]["name"] == "mc_companion_chop"
        assert en_chop["tool_calls"][0]["arguments"]["count"] == 10
        it_mute = plan_local("zitta un attimo", lang="it", companion_name="Kaira")
        assert it_mute.get("mute_tts") is True

        print(
            json.dumps(
                {
                    "ok": True,
                    "self_test": "PASS",
                    "stats": brain.stats,
                    "dispatched_methods": methods,
                },
                indent=2,
            )
        )
        return 0
    finally:
        server.shutdown()
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoMind real-time Voice-to-AI-to-Voice & Chat companion brain.")
    parser.add_argument("--game-dir", default=None, help="Game directory containing .oalgomind-session.json.")
    parser.add_argument("--url", default=None, help="Explicit OalgoMind HTTP base URL.")
    parser.add_argument("--token", default=None, help="Explicit Bearer token (prefer session auto-discovery).")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--provider", choices=("openai", "player2", "local"), default="local")
    parser.add_argument("--model", default=None, help="Model name for openai-compatible provider.")
    parser.add_argument("--base-url", default=None, help="Base URL for OpenAI-compatible/Ollama/LM Studio/KAIRA/Player2.")
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY", help="Env var holding API key (never pass secret on CLI).")
    parser.add_argument("--stt", choices=voice_io.STT_BACKENDS, default="auto")
    parser.add_argument("--tts", choices=voice_io.TTS_BACKENDS, default="windows")
    parser.add_argument("--voice", default=None, help="Preferred TTS voice name.")
    parser.add_argument("--lang", choices=("it", "en"), default="it")
    parser.add_argument("--name", default="Kaira", help="Companion display name.")
    parser.add_argument("--preset", default="kaira", help="Preset used by --auto-spawn.")
    parser.add_argument("--barge-in", action="store_true", help="Interrupt active companion speech on new voice/chat.")
    parser.add_argument("--auto-spawn", action="store_true", help="Auto-spawn companion if not already present.")
    parser.add_argument("--no-speak", action="store_true", help="Chat replies only (disable TTS synthesis).")
    parser.add_argument("--self-test", action="store_true", help="Run offline mock SSE + planner self-test.")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if args.url:
        client = OalgoMindClient(base_url=args.url, token=args.token or "", timeout=args.timeout, game_dir=args.game_dir)
    else:
        client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=args.timeout)
        if args.token:
            client.token = args.token

    stop_event = threading.Event()

    def _handle_sig(_sig: int, _frame: Any) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sig)

    brain = CompanionBrain(
        client,
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        stt_backend=args.stt,
        tts_backend=args.tts,
        voice=args.voice,
        lang=args.lang,
        companion_name=args.name,
        preset=args.preset,
        barge_in=args.barge_in,
        speak_enabled=not args.no_speak,
    )
    try:
        return brain.run_forever(stop_event=stop_event, auto_spawn=args.auto_spawn)
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
