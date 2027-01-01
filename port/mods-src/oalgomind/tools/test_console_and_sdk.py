#!/usr/bin/env python3
"""Comprehensive offline verification suite for OalgoMind Thread 5 (`t-console`).

Spins up lightweight local loopback mock HTTP + SSE + TCP NDJSON servers (ephemeral
ports `127.0.0.1:0` — zero Minecraft boot, zero port collisions) and tests:
  1. Static/contract gates:
     - `console.js` / `console.css` / `index.html`: zero external CDN links,
       isolated `<canvas>` (`position: absolute; inset: 0`), `Math.round(w*dpr)`,
       NaN guards, `world.set_state` contract, and `node --check`.
     - `python -m py_compile` on ALL `tools/*.py`.
     - `launch_oalgomind.py` `--dry-run --json`: zero `-XX:+UseCompactObjectHeaders`
       and zero `-XX:+UseStringDeduplication`, plus hard rejection (exit 2) if passed.
     - `ai_tool_schemas.json`: valid JSON, 52/52 parity across providers & MCP server.
  2. `OalgoMindClient` (`tools/oalgomind_sdk.py`): auth, token rotation reload, RPC,
     out-of-order batch reordering, TCP NDJSON (auth + async event skip + retry),
     SSE streaming & gap-free reconnect (`Last-Event-ID`), HTTP retry resilience,
     raw PNG/JPG + base64 screenshot, `wait_task`.
  3. `oalgomind_cli.py`: commands, negative coords, PNG save, and typed exit codes
     (0, 1, 2, 3, 4, 6).
  4. `oalgomind_mcp_server.py`: real stdio subprocess JSON-RPC 2.0 (`initialize`,
     `notifications/initialized`, `ping`, `tools/list`, `tools/call` incl. `image`
     content block for capture & panorama, `resources/list`/`read`, offline graceful
     error, zero stdout pollution).
  5. `oalgomind_console.py`: `--exec` single-command mode, `--script` macro mode,
     cp1252 UTF-8 safety, PNG snap, unreachable exit code with zero traceback.
  6. `oalgomind_agent.py`: `--mode auto` mock perceive->plan->act->verify loops
     (`survive`, `mine_safe`, `test_ui`), JSONL trace verification, zero secret leak.

Run:
    python tools/test_console_and_sdk.py
"""

from __future__ import annotations

import base64
import http.server
import json
import os
from pathlib import Path
import py_compile
import re
import shutil
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import unittest
import urllib.parse
import zlib

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
WEB_DIR = REPO_ROOT / "src" / "main" / "resources" / "assets" / "oalgomind" / "web"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import oalgomind_sdk  # noqa: E402
from oalgomind_sdk import (  # noqa: E402
    OalgoMindAuthError,
    OalgoMindClient,
    OalgoMindConnectionError,
    OalgoMindRpcError,
)


def _make_png_1x1() -> bytes:
    """Build a valid 1x1 RGB PNG byte sequence using stdlib zlib/struct only."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + ctype
            + data
            + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw = b"\x00\x20\x80\xff"  # filter=0, RGB=(32,128,255)
    idat = zlib.compress(raw)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _make_jpeg_stub() -> bytes:
    """Minimal JPEG SOI + APP0 + EOI bytes recognizable by MIME sniffers."""
    return (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xdb\x00C\x00" + b"\x08" * 64
        + b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00"
        + b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\x7f\xff\xd9"
    )


PNG_1X1 = _make_png_1x1()
PNG_1X1_B64 = base64.b64encode(PNG_1X1).decode("ascii")
JPG_STUB = _make_jpeg_stub()
JPG_STUB_B64 = base64.b64encode(JPG_STUB).decode("ascii")


def _unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class MockState:
    """Shared mutable state for the loopback HTTP + SSE + TCP mock server."""

    def __init__(self, token: str = "test-secret-token-123456") -> None:
        self.lock = threading.Lock()
        self.token = token
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []
        self.tcp_calls: list[tuple[str, dict[str, Any]]] = []
        self.sse_requests: list[dict[str, Any]] = []
        self.fail_next_http_resets = 0
        self.fail_next_tcp_resets = 0
        self.task_polls: dict[str, int] = {}
        self.commands: list[str] = []
        self.chats: list[str] = []
        self.agent_scenario = "survive"  # survive | mine_safe | test_ui
        self.mine_safe_mined: list[tuple[int, int, int]] = []
        self.events: list[dict[str, Any]] = [
            {
                "seq": 1,
                "ts": 1700000001000,
                "topic": "log",
                "severity": "INFO",
                "data": {"message": "OalgoMind mock ready ✓"},
            },
            {
                "seq": 2,
                "ts": 1700000002000,
                "topic": "chat",
                "severity": "INFO",
                "data": {"sender": "tester", "message": "Ciao mondo èàò"},
            },
            {
                "seq": 3,
                "ts": 1700000003000,
                "topic": "audio",
                "severity": "WARN",
                "data": {
                    "soundId": "minecraft:entity.creeper.primed",
                    "category": "DANGER",
                    "relativeBearingDeg": 15.0,
                    "distance": 4.2,
                    "subtitle": "Creeper hisses",
                },
            },
            {
                "seq": 4,
                "ts": 1700000004000,
                "topic": "log",
                "severity": "INFO",
                "data": {"message": "Post-reconnect event #4"},
            },
        ]
        self.sse_drop_after_first = False
        self.sse_conn_count = 0

    def reset_calls(self) -> None:
        with self.lock:
            self.rpc_calls.clear()
            self.tcp_calls.clear()
            self.sse_requests.clear()
            self.commands.clear()
            self.chats.clear()
            self.mine_safe_mined.clear()
            self.task_polls.clear()
            self.fail_next_http_resets = 0
            self.fail_next_tcp_resets = 0
            self.sse_drop_after_first = False
            self.sse_conn_count = 0

    def check_token(self, provided: str | None) -> bool:
        with self.lock:
            return bool(provided) and provided == self.token

    def dispatch_rpc(self, method: str, params: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        with self.lock:
            self.rpc_calls.append((method, dict(params)))
            scenario = self.agent_scenario

        if method == "ping":
            return {"ok": True, "pong": True, "ts": int(time.time() * 1000)}, None

        if method == "session.info":
            return {"ok": True, "mcVersion": "26.4", "modVersion": "1.0.0-mc26.4"}, None

        if method == "rpc.methods":
            return {
                "ok": True,
                "methods": [
                    "ping", "state.snapshot", "player.vitals", "player.inventory",
                    "vision.capture", "vision.panorama", "spatial.scan", "spatial.find_blocks",
                    "spatial.block_at", "entity.scan", "entity.threats", "hazard.scan",
                    "hazard.check_block", "raycast.probe", "audio.recent", "chat.recent",
                    "chat.send", "logs.recent", "errors.recent", "ui.inspect", "ui.click",
                    "ui.type", "ui.key", "ui.slot", "ui.close", "ui.open_inventory",
                    "ui.jei_search", "input.move", "input.stop", "aim.look", "aim.look_at",
                    "mine.check_safety", "mine.block", "mine.vein", "survival.status",
                    "survival.configure", "combat.shoot", "combat.reload", "factory.load_manifest",
                    "factory.verify", "knowledge.search", "knowledge.recipes", "knowledge.playbook",
                    "world.command", "world.status", "task.status", "task.list", "task.cancel",
                    "task.cancel_all",
                ],
            }, None

        if method == "state.snapshot":
            if scenario == "survive":
                return {
                    "ok": True,
                    "inWorld": True,
                    "player": {
                        "name": "tester",
                        "health": 10.0,
                        "maxHealth": 20.0,
                        "foodLevel": 6,
                        "saturation": 0.0,
                        "airSupply": 300,
                        "maxAir": 300,
                        "gameMode": "survival",
                        "x": 0.0, "y": 64.0, "z": 0.0,
                        "pos": {"x": 0.0, "y": 64.0, "z": 0.0},
                        "yaw": 0.0, "pitch": 0.0,
                        "onFire": False, "inLava": False, "underwater": False,
                    },
                    "world": {"dimension": "minecraft:overworld", "worldName": "MockArena"},
                    "perf": {"fps": 60, "tps": 20.0, "mspt": 4.2, "heapUsedMb": 1024, "heapMaxMb": 12288},
                    "ui": {"open": False},
                    "threats": [
                        {
                            "id": 99,
                            "typeId": "minecraft:creeper",
                            "x": 2.5, "y": 64.0, "z": 2.5,
                            "distance": 3.5,
                            "isHostile": True,
                            "hp": 20.0,
                            "swelling": True,
                        }
                    ],
                }, None
            if scenario == "mine_safe":
                return {
                    "ok": True,
                    "inWorld": True,
                    "player": {
                        "name": "tester",
                        "health": 20.0,
                        "maxHealth": 20.0,
                        "foodLevel": 20,
                        "saturation": 5.0,
                        "airSupply": 300,
                        "maxAir": 300,
                        "gameMode": "survival",
                        "x": 0.0, "y": 16.0, "z": 0.0,
                        "pos": {"x": 0.0, "y": 16.0, "z": 0.0},
                        "yaw": 0.0, "pitch": 0.0,
                        "onFire": False, "inLava": False, "underwater": False,
                    },
                    "world": {"dimension": "minecraft:overworld", "worldName": "MockArena"},
                    "perf": {"fps": 60, "tps": 20.0},
                    "ui": {"open": False},
                    "threats": [],
                }, None
            return {
                "ok": True,
                "inWorld": True,
                "player": {
                    "name": "tester",
                    "health": 20.0,
                    "maxHealth": 20.0,
                    "foodLevel": 20,
                    "airSupply": 300,
                    "maxAir": 300,
                    "gameMode": "creative",
                    "x": 12.5, "y": -59.0, "z": -4.5,
                    "pos": {"x": 12.5, "y": -59.0, "z": -4.5},
                    "yaw": 90.0, "pitch": 0.0,
                },
                "world": {"dimension": "minecraft:overworld", "worldName": "MockArena"},
                "perf": {"fps": 120, "tps": 20.0, "mspt": 2.1},
                "ui": {"open": True, "screenClass": "InventoryScreen", "title": "Inventory"},
                "threats": [],
            }, None

        if method == "player.vitals":
            return {
                "ok": True,
                "health": 18.0,
                "maxHealth": 20.0,
                "foodLevel": 19,
                "airSupply": 300,
                "gameMode": "creative",
                "pos": {"x": 12.5, "y": -59.0, "z": -4.5},
                "dimension": "minecraft:overworld",
            }, None

        if method == "player.inventory":
            return {
                "ok": True,
                "selectedSlot": 0,
                "items": [
                    {"slot": 0, "itemId": "minecraft:cooked_beef", "count": 16},
                    {"slot": 1, "itemId": "minecraft:iron_pickaxe", "count": 1},
                    {"slot": 2, "itemId": "minecraft:water_bucket", "count": 1},
                ],
                "hotbar": [
                    {"slot": 0, "itemId": "minecraft:cooked_beef", "count": 16},
                    {"slot": 1, "itemId": "minecraft:iron_pickaxe", "count": 1},
                    {"slot": 2, "itemId": "minecraft:water_bucket", "count": 1},
                ],
            }, None

        if method == "vision.capture":
            fmt = str(params.get("format", "png")).lower()
            is_jpg = fmt in ("jpg", "jpeg")
            return {
                "ok": True,
                "format": "jpeg" if is_jpg else "png",
                "mimeType": "image/jpeg" if is_jpg else "image/png",
                "width": 640 if is_jpg else 1,
                "height": 360 if is_jpg else 1,
                "base64": JPG_STUB_B64 if is_jpg else PNG_1X1_B64,
            }, None

        if method == "vision.panorama":
            return {
                "ok": True,
                "views": [
                    {"direction": "north", "yaw": 180.0, "mimeType": "image/jpeg", "base64": JPG_STUB_B64},
                    {"direction": "east", "yaw": -90.0, "mimeType": "image/jpeg", "base64": JPG_STUB_B64},
                ],
            }, None

        if method == "spatial.scan":
            return {
                "ok": True,
                "originX": 0, "originY": 64, "originZ": 0,
                "palette": ["minecraft:air", "minecraft:stone", "minecraft:iron_ore"],
                "compact": bool(params.get("compact", True)),
            }, None

        if method == "spatial.find_blocks":
            if scenario == "mine_safe":
                return {
                    "ok": True,
                    "blocks": [
                        {"x": 2, "y": 16, "z": 0, "blockId": "minecraft:iron_ore", "distance": 2.0},
                        {"x": 3, "y": 16, "z": 0, "blockId": "minecraft:iron_ore", "distance": 3.0},
                    ],
                }, None
            return {"ok": True, "blocks": []}, None

        if method == "spatial.block_at":
            return {"ok": True, "x": params.get("x"), "y": params.get("y"), "z": params.get("z"), "blockId": "minecraft:stone"}, None

        if method == "hazard.scan":
            return {"ok": True, "hazards": [], "explosiveEntities": []}, None

        if method == "hazard.check_block":
            bx = int(params.get("x", 0))
            if scenario == "mine_safe" and bx == 2:
                # Exact HazardAnalyzer schema: uses safeToBreak + riskLevel (no 'safe' or 'lethal').
                return {"ok": True, "safeToBreak": False, "riskLevel": "CRITICAL", "riskScore": 85, "reasons": ["LAVA_BELOW"]}, None
            return {"ok": True, "safeToBreak": True, "riskLevel": "SAFE", "riskScore": 0, "reasons": []}, None

        if method == "mine.check_safety":
            bx = int(params.get("x", 0))
            if scenario == "mine_safe" and bx == 2:
                # Deliberately return safe=True here so hazard.check_block's safeToBreak=False must still block!
                return {"ok": True, "safe": True, "safeToBreak": True, "reasons": []}, None
            return {"ok": True, "safe": True, "safeToBreak": True, "reasons": []}, None

        if method == "mine.block":
            bx, by, bz = int(params.get("x", 0)), int(params.get("y", 0)), int(params.get("z", 0))
            with self.lock:
                self.mine_safe_mined.append((bx, by, bz))
            return {"ok": True, "blocksBroken": 1, "x": bx, "y": by, "z": bz}, None

        if method == "mine.vein":
            bx, by, bz = int(params.get("x", 0)), int(params.get("y", 0)), int(params.get("z", 0))
            with self.lock:
                self.mine_safe_mined.append((bx, by, bz))
            return {"ok": True, "blocksBroken": 3, "x": bx, "y": by, "z": bz}, None

        if method == "entity.scan":
            return {"ok": True, "entities": []}, None

        if method == "entity.threats":
            if scenario == "survive":
                return {
                    "ok": True,
                    "threats": [
                        {
                            "id": 99,
                            "typeId": "minecraft:creeper",
                            "x": 2.5, "y": 64.0, "z": 2.5,
                            "distance": 3.5,
                            "isHostile": True,
                            "hp": 20.0,
                            "swelling": True,
                        }
                    ],
                }, None
            return {"ok": True, "threats": []}, None

        if method == "audio.recent":
            return {"ok": True, "entries": [self.events[2]["data"]]}, None

        if method == "chat.recent":
            return {"ok": True, "entries": [self.events[1]["data"]]}, None

        if method == "chat.send":
            msg = str(params.get("message") or params.get("text") or "")
            with self.lock:
                self.chats.append(msg)
            return {"ok": True, "sent": msg}, None

        if method == "logs.recent":
            return {"ok": True, "entries": [self.events[0]["data"]]}, None

        if method == "errors.recent":
            return {"ok": True, "entries": []}, None

        if method == "world.command":
            cmd = str(params.get("command") or params.get("cmd") or "")
            with self.lock:
                self.commands.append(cmd)
            return {"ok": True, "command": cmd}, None

        if method == "world.status":
            return {"ok": True, "inWorld": True, "worldName": "MockArena"}, None

        if method == "ui.inspect":
            if scenario == "mine_safe":
                return {"ok": True, "open": False}, None
            return {
                "ok": True,
                "open": True,
                "screenClass": "net.minecraft.client.gui.screens.inventory.InventoryScreen",
                "title": "Inventory",
                "isContainer": True,
                "containerId": 0,
                "screenWidth": 480,
                "screenHeight": 270,
                "widgets": [
                    {"index": 0, "simpleClass": "Button", "message": "Done", "x": 10, "y": 10, "width": 60, "height": 20, "active": True},
                    {"index": 1, "simpleClass": "EditBox", "value": "", "x": 80, "y": 10, "width": 100, "height": 20, "active": True},
                ],
                "slots": [
                    {"index": 0, "itemId": "minecraft:cooked_beef", "count": 16, "section": "hotbar"},
                ],
            }, None

        if method in ("ui.open_inventory", "ui.close", "ui.click", "ui.type", "ui.key", "ui.slot", "ui.jei_search"):
            return {"ok": True, "method": method, "params": params}, None

        if method in ("input.move", "input.stop", "input.hotbar", "input.action", "aim.look", "aim.look_at", "aim.stop"):
            return {"ok": True, "method": method}, None

        if method in ("survival.status", "survival.configure", "survival.eat_now", "survival.equip_best"):
            return {"ok": True, "enabled": True, "method": method}, None

        if method == "knowledge.search":
            return {
                "ok": True,
                "results": [{"id": "mekanism:metallurgic_infuser", "kind": "block", "displayName": "Metallurgic Infuser"}],
            }, None

        if method == "factory.load_manifest":
            return {
                "ok": True,
                "floor_y": -60,
                "factories": [
                    {"name": "d1_create_core_factory", "district": "D1", "mod": "create", "grid_x": 0, "grid_z": 0},
                    {"name": "d2_mekanism_core_factory", "district": "D2", "mod": "mekanism", "grid_x": 64, "grid_z": 0},
                ],
            }, None

        if method == "task.status":
            tid = str(params.get("id") or params.get("taskId") or "t1")
            with self.lock:
                n = self.task_polls.get(tid, 0) + 1
                self.task_polls[tid] = n
            if n == 1:
                return {"ok": True, "id": tid, "status": "PENDING", "progress": 0.0}, None
            if n == 2:
                return {"ok": True, "id": tid, "status": "RUNNING", "progress": 0.5}, None
            return {"ok": True, "id": tid, "status": "SUCCEEDED", "progress": 1.0, "result": {"ok": True, "done": True}}, None

        if method in ("task.list", "task.cancel", "task.cancel_all"):
            return {"ok": True, "tasks": []}, None

        if method == "app.fail":
            return {"ok": False, "error": "MOCK_APP_FAILURE"}, None

        # Embodied companion, voice & debug mocks
        if method == "companion.spawn":
            return {"ok": True, "uuid": "comp-uuid-1", "name": params.get("name") or "Kaira", "preset": params.get("preset") or "kaira"}, None
        if method == "companion.list":
            return {"ok": True, "companions": [{"uuid": "comp-uuid-1", "name": "Kaira", "role": "assistant", "health": 20.0}]}, None
        if method == "companion.status":
            return {"ok": True, "uuid": "comp-uuid-1", "name": params.get("name") or "Kaira", "health": 20.0, "activeTask": "idle"}, None
        if method == "companion.pov":
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "format": "jpeg",
                "mimeType": "image/jpeg",
                "width": 640,
                "height": 360,
                "base64": JPG_STUB_B64,
            }, None
        if method == "companion.voice_status":
            return {"ok": True, "available": True, "hearingEnabled": True, "speaking": False}, None
        if method == "companion.voice_profile":
            vp = {
                "voiceId": params.get("voiceId", ""),
                "voiceLang": params.get("voiceLang", "it"),
                "voiceSpeed": params.get("voiceSpeed", 1.0),
                "voicePitch": params.get("voicePitch", 0.0),
                "voiceVolume": params.get("voiceVolume", 1.0),
                "voiceStyle": params.get("voiceStyle", "natural"),
                "bargeInEnabled": params.get("bargeInEnabled", True),
            }
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "updated": any(k in params for k in ("voiceId", "voiceLang", "voiceSpeed", "voicePitch", "voiceVolume", "voiceStyle", "bargeInEnabled")),
                "voiceProfile": vp,
                "prosody": {"emotion": params.get("emotion") or "neutral", "effectiveSpeed": vp["voiceSpeed"]},
            }, None
        if method == "companion.voice_test":
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "emotion": params.get("emotion") or "neutral",
                "queued": True,
                "duration_ms": 1150,
                "wav_bytes": 55244,
                "sink_available": True,
            }, None
        if method == "companion.voice_recent":
            # Exact Java snake_case contract from CompanionVoiceManager.utteranceToMetaJson()
            return {
                "ok": True,
                "count": 1,
                "utterances": [
                    {
                        "utterance_id": "utt-1",
                        "speaker_uuid": "player-uuid-1",
                        "speaker_name": "tester",
                        "duration_ms": 600,
                        "rms": 1200.0,
                        "whispering": False,
                        "timestamp_ms": 1700000006000,
                        "audio_bytes": 6444,
                        "companion_ids": ["comp-uuid-1"],
                    }
                ],
            }, None
        if method == "companion.voice_audio":
            import oalgomind_voice_io as _vio

            raw_wav = _vio.generate_sine_wav(440.0, 0.2, 16000, 0.25)
            wav_b64 = base64.b64encode(raw_wav).decode("ascii")
            return {
                "ok": True,
                "utteranceId": params.get("utteranceId"),
                "format": "wav",
                "sampleRate": 16000,
                "bytes": len(raw_wav),
                "audioBase64": wav_b64,
            }, None
        if method == "companion.speak_audio":
            return {
                "ok": True,
                "queued": True,
                "label": params.get("label"),
                "interrupt": bool(params.get("interrupt", False)),
                "b64Len": len(str(params.get("audioBase64") or "")),
            }, None
        if method == "companion.list_avatars":
            return {
                "ok": True,
                "fbxAvailable": True,
                "defaultFbxModel": "",
                "models": ["DemoAvatar"],
                "count": 1,
                "poses": ["off", "sit_crossed"],
            }, None
        if method == "companion.list_outfits":
            return {
                "ok": True,
                "fbxAvailable": True,
                "model": params.get("model") or "DemoAvatar",
                "items": ["Outfit Sets/Streetwear", "Outfit Sets/Cyber Suit", "Outfit/Suit", "Outfit/Mask", "Expressions/Smile"],
                "count": 5,
                "outfitSets": [
                    {"path": "Outfit Sets/Streetwear", "label": "Streetwear", "active": False},
                    {"path": "Outfit Sets/Cyber Suit", "label": "Cyber Suit", "active": True},
                ],
                "activeOutfitSet": "Outfit Sets/Cyber Suit",
                "activeOverrides": {"Outfit/Suit": 1.0},
            }, None
        if method == "companion.get_avatar_catalog":
            return {
                "ok": True,
                "model": params.get("model") or "DemoAvatar",
                "name": params.get("name") or "Kaira",
                "activeOutfitSet": "Outfit Sets/Cyber Suit",
                "outfitSets": [
                    {"path": "Outfit Sets/Streetwear", "label": "Streetwear", "active": False, "setValues": {"Outfit/Suit": 0.0}},
                    {"path": "Outfit Sets/Cyber Suit", "label": "Cyber Suit", "active": True, "setValues": {"Outfit/Suit": 1.0}},
                ],
                "toggles": [{"path": "Outfit/Suit", "value": 1.0, "defaultOn": False, "group": "suit"}],
                "sliders": [{"path": "Colors/Hue", "value": 0.0, "min": 0.0, "max": 1.0}],
                "expressions": [{"path": "Expressions/Smile", "value": 0.0, "defaultOn": False}],
                "materialSwaps": [{"path": "Materials/Glossy", "value": 1.0, "group": "finish"}],
                "groups": {"suit": ["Outfit/Suit"], "finish": ["Materials/Glossy"]},
                "gogoloco": {"pose": "sit_crossed", "heightOffset": 0.25, "poseLock": True, "autoStand": True},
                "includeRaw": bool(params.get("includeRaw", False)),
            }, None
        if method == "companion.apply_outfit_set":
            preset = str(params.get("preset") or "")
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "requestedPreset": preset,
                "preset": "Outfit Sets/Cyber Suit" if "cyber" in preset.lower() else preset,
                "activeOutfitSet": "Outfit Sets/Cyber Suit" if "cyber" in preset.lower() else preset,
                "applied": {"Outfit/Suit": 1.0, "Outfit/Mask": 0.0},
                "fbxMenu": {"Outfit/Suit": 1.0, "Outfit/Mask": 0.0},
            }, None
        if method == "companion.set_outfit_batch":
            vals = params.get("values") if isinstance(params.get("values"), dict) else {}
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "resetFirst": bool(params.get("resetFirst", False)),
                "applied": dict(vals),
                "unresolved": [],
                "fbxMenu": dict(vals),
            }, None
        if method == "companion.reset_outfit":
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "reset": True,
                "fbxMenuJson": "{}",
                "fbxMenu": {},
            }, None
        if method == "companion.set_gogoloco":
            reset = bool(params.get("reset", False))
            raw_h = params.get("height_offset", params.get("heightOffset", 0.0))
            h = 0.0 if reset else max(-1.0, min(1.5, float(raw_h if raw_h is not None else 0.0)))
            lock = False if reset else bool(params.get("pose_lock", params.get("poseLock", False)))
            auto_stand = True if reset else bool(params.get("auto_stand", params.get("autoStand", True)))
            pose = "" if reset else str(params.get("pose") or "sit_crossed")
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "fbxPose": pose,
                "pose": pose or "off",
                "heightOffset": h,
                "poseLock": lock,
                "autoStand": auto_stand,
                "gogoloco": {"pose": pose or "off", "heightOffset": h, "poseLock": lock, "autoStand": auto_stand},
            }, None
        if method == "companion.list_gogoloco":
            cat = params.get("category")
            poses_by_cat = {
                "stand": [{"id": "stand_relaxed", "label": "Stand Relaxed"}],
                "sit": [{"id": "sit_crossed", "label": "Sit Crossed"}],
                "crouch": [{"id": "kneel", "label": "Kneel"}],
                "lay": [{"id": "lay_cozy", "label": "Lay Cozy"}],
                "float": [{"id": "float_meditate", "label": "Float Meditate"}],
                "dance": [{"id": "dance_1", "label": "Dance 1"}],
                "afk": [{"id": "afk_sit", "label": "AFK Sit"}],
            }
            if cat and str(cat).lower() in poses_by_cat:
                poses_by_cat = {str(cat).lower(): poses_by_cat[str(cat).lower()]}
            return {
                "ok": True,
                "categories": list(poses_by_cat.keys()),
                "posesByCategory": poses_by_cat,
                "options": {"heightOffset": {"min": -1.0, "max": 1.5, "default": 0.0}, "poseLock": {"default": False}, "autoStand": {"default": True}},
                "current": {"pose": "sit_crossed", "heightOffset": 0.25, "poseLock": True, "autoStand": True},
            }, None
        if method == "companion.compound_appearance":
            toggles = params.get("toggles") if isinstance(params.get("toggles"), dict) else {}
            expr = str(params.get("expression") or "")
            pose = str(params.get("pose") or "off")
            h = float(params.get("height_offset", params.get("heightOffset", 0.0)) or 0.0)
            lock = bool(params.get("pose_lock", params.get("poseLock", False)))
            auto_stand = bool(params.get("auto_stand", params.get("autoStand", True)))
            preset = str(params.get("outfit_set") or params.get("outfitSet") or "")
            active_set = "Outfit Sets/Cyber Suit" if "cyber" in preset.lower() else preset
            active_expr = "" if expr.lower() in ("", "clear", "none") else f"Expressions/{expr.title()}"
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "activeOutfitSet": active_set,
                "activeExpression": active_expr,
                "applied": dict(toggles),
                "unresolved": [],
                "fbxPose": "" if pose == "off" else pose,
                "pose": pose,
                "heightOffset": h,
                "poseLock": lock,
                "autoStand": auto_stand,
                "gogoloco": {"pose": pose, "heightOffset": h, "poseLock": lock, "autoStand": auto_stand},
                "fbxMenu": dict(toggles),
            }, None
        if method == "companion.set_expression":
            expr = str(params.get("expression") or "")
            cleared = expr.lower() in ("", "clear", "none", "off", "neutral")
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "requestedExpression": expr,
                "expression": "" if cleared else expr,
                "activeExpression": "" if cleared else f"Expressions/{expr}",
                "cleared": cleared,
                "durationSec": 0 if cleared else int(params.get("duration_sec", params.get("durationSec", 0)) or 0),
            }, None
        if method == "companion.set_auto_emote":
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "autoEmotes": bool(params.get("auto_emotes", params.get("autoEmotes", True))),
                "autoIdlePose": bool(params.get("auto_idle_pose", params.get("autoIdlePose", True))),
                "idleDelaySec": int(params.get("idle_delay_sec", params.get("idleDelaySec", 20)) or 20),
            }, None
        if method == "companion.save_favorite_outfit":
            slot = str(params.get("slot") or "default").strip().lower()
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "slot": slot,
                "saved": True,
                "favoriteSlots": [slot],
                "count": 1,
            }, None
        if method == "companion.apply_favorite_outfit":
            slot = str(params.get("slot") or "default").strip().lower()
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "slot": slot,
                "restored": True,
                "includePose": bool(params.get("include_pose", params.get("includePose", True))),
                "activeOutfitSet": "Outfit Sets/Cyber Suit",
                "gogoloco": {"pose": "sit_crossed", "heightOffset": 0.25, "poseLock": True, "autoStand": True},
            }, None
        if method == "companion.set_outfit":
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "requestedPath": params.get("path"),
                "path": "Outfit/Suit" if params.get("path") else "",
                "value": 1.0 if params.get("enabled") else float(params.get("value") or 0.0),
                "fbxMenu": {"Outfit/Suit": 1.0},
            }, None
        if method == "companion.set_pose":
            pose = str(params.get("pose") or "")
            return {
                "ok": True,
                "name": params.get("name") or "Kaira",
                "requestedPose": pose,
                "fbxPose": pose,
                "pose": pose or "off",
                "gogoloco": {"pose": pose or "off", "heightOffset": 0.0, "poseLock": False, "autoStand": True},
            }, None
        if method.startswith("companion."):
            return {"ok": True, "method": method, "params": params}, None
        if method == "debug.server_perf":
            return {"ok": True, "tps": 20.0, "msptMean": 4.2, "msptP95": 6.1, "msptMax": 9.8}, None
        if method == "debug.server_logs":
            return {"ok": True, "entries": [{"level": "WARN", "message": "mock warn"}]}, None
        if method.startswith("debug."):
            return {"ok": True, "method": method, "params": params}, None

        if method == "unknown.boom":
            return None, {"code": -32601, "message": f"Method not found: {method}"}

        return None, {"code": -32601, "message": f"Method not found: {method}"}


class _ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_http_handler(state: MockState):
    class MockHttpHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _extract_token(self, query: dict[str, list[str]]) -> str | None:
            auth = self.headers.get("Authorization", "")
            if auth.lower().startswith("bearer "):
                return auth[7:].strip()
            hdr = self.headers.get("X-OalgoMind-Token")
            if hdr:
                return hdr.strip()
            toks = query.get("token")
            if toks:
                return toks[0].strip()
            return None

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, status: int, content_type: str, body: bytes, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _require_auth(self, query: dict[str, list[str]]) -> bool:
            if not state.check_token(self._extract_token(query)):
                self._send_json(401, {"ok": False, "error": "UNAUTHORIZED"})
                return False
            return True

        def _maybe_reset(self) -> bool:
            with state.lock:
                if state.fail_next_http_resets > 0:
                    state.fail_next_http_resets -= 1
                    try:
                        self.connection.close()
                    except OSError:
                        pass
                    return True
            return False

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/health":
                self._send_json(200, {"ok": True, "mod": "oalgomind", "version": "1.0.0-mc26.4", "uptimeMs": 1234, "rpcCount": len(state.rpc_calls)})
                return
            if not self._require_auth(query):
                return
            if parsed.path == "/rpc/methods":
                res, _ = state.dispatch_rpc("rpc.methods", {})
                self._send_json(200, res)
                return
            if parsed.path == "/state":
                res, _ = state.dispatch_rpc("state.snapshot", {})
                self._send_json(200, res)
                return
            if parsed.path == "/frame.png":
                self._send_bytes(200, "image/png", PNG_1X1, {"X-OalgoMind-Width": "1", "X-OalgoMind-Height": "1"})
                return
            if parsed.path in ("/frame.jpg", "/frame.jpeg"):
                self._send_bytes(200, "image/jpeg", JPG_STUB, {"X-OalgoMind-Width": "1", "X-OalgoMind-Height": "1"})
                return
            if parsed.path == "/events":
                last_id_hdr = self.headers.get("Last-Event-ID")
                since_str = (query.get("since") or [last_id_hdr or "0"])[0]
                try:
                    since = int(since_str)
                except ValueError:
                    since = 0
                topics_raw = (query.get("topics") or ["*"])[0]
                topic_set = {t.strip().lower() for t in topics_raw.split(",") if t.strip()}
                with state.lock:
                    state.sse_conn_count += 1
                    conn_idx = state.sse_conn_count
                    drop_early = state.sse_drop_after_first and conn_idx == 1
                    state.sse_requests.append({"since": since, "topics": topics_raw, "lastEventId": last_id_hdr, "connIdx": conn_idx})
                    events = list(state.events)

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    self.wfile.write(b": connected\n\n")
                    self.wfile.flush()
                    emitted = 0
                    for ev in events:
                        if int(ev["seq"]) <= since:
                            continue
                        if "*" not in topic_set and "all" not in topic_set and ev["topic"].lower() not in topic_set:
                            continue
                        frame = (
                            f"id: {ev['seq']}\n"
                            f"event: {ev['topic']}\n"
                            f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                        ).encode("utf-8")
                        self.wfile.write(frame)
                        self.wfile.flush()
                        emitted += 1
                        if drop_early and emitted >= 2:
                            break
                except OSError:
                    pass
                return
            self._send_json(404, {"ok": False, "error": "NOT_FOUND"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if not self._require_auth(query):
                return
            if self._maybe_reset():
                return
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            if parsed.path != "/rpc":
                self._send_json(404, {"ok": False, "error": "NOT_FOUND"})
                return
            try:
                body = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                return

            if isinstance(body, list):
                # Deliberately return batch items in reverse order to verify SDK reordering.
                replies = []
                for req in reversed(body):
                    method = req.get("method", "")
                    params = req.get("params") or {}
                    req_id = req.get("id")
                    if req_id is None:
                        continue
                    res, err = state.dispatch_rpc(method, params)
                    if err is not None:
                        replies.append({"jsonrpc": "2.0", "id": req_id, "error": err})
                    else:
                        replies.append({"jsonrpc": "2.0", "id": req_id, "result": res})
                self._send_json(200, replies)
                return

            method = body.get("method", "")
            params = body.get("params") or {}
            req_id = body.get("id", 1)
            res, err = state.dispatch_rpc(method, params)
            if err is not None:
                self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "error": err})
            else:
                self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": res})

    return MockHttpHandler


class _ReusableTcpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_tcp_handler(state: MockState):
    class MockTcpHandler(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            while True:
                raw_line = self.rfile.readline()
                if not raw_line:
                    return
                with state.lock:
                    if state.fail_next_tcp_resets > 0:
                        state.fail_next_tcp_resets -= 1
                        return
                try:
                    msg = json.loads(raw_line.decode("utf-8"))
                except json.JSONDecodeError:
                    self.wfile.write(b'{"ok":false,"error":"PARSE_ERROR"}\n')
                    self.wfile.flush()
                    continue

                if not state.check_token(msg.get("token")):
                    resp = {"id": msg.get("id"), "ok": False, "code": "UNAUTHORIZED", "error": "UNAUTHORIZED"}
                    self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))
                    self.wfile.flush()
                    continue

                cmd = str(msg.get("cmd", ""))
                args = msg.get("args") or {}
                with state.lock:
                    state.tcp_calls.append((cmd, dict(args)))

                # Emit an interleaved async event line that OalgoMindClient.tcp_cmd must skip.
                ev_line = json.dumps({"type": "event", "topic": "audio", "data": {"soundId": "minecraft:note.pling"}}) + "\n"
                self.wfile.write(ev_line.encode("utf-8"))
                self.wfile.flush()

                resp = {"id": msg.get("id"), "ok": True, "cmd": cmd, "echo": args}
                self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))
                self.wfile.flush()

    return MockTcpHandler


class MockOalgoMindCluster:
    """Lifecycle manager for the local loopback mock HTTP + SSE + TCP NDJSON servers."""

    def __init__(self) -> None:
        self.state = MockState()
        self.http_srv = _ReusableThreadingHTTPServer(("127.0.0.1", 0), _make_http_handler(self.state))
        self.tcp_srv = _ReusableTcpServer(("127.0.0.1", 0), _make_tcp_handler(self.state))
        self.http_port = int(self.http_srv.server_address[1])
        self.tcp_port = int(self.tcp_srv.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.http_port}"
        self._http_thread = threading.Thread(target=self.http_srv.serve_forever, daemon=True)
        self._tcp_thread = threading.Thread(target=self.tcp_srv.serve_forever, daemon=True)

    def start(self) -> None:
        self._http_thread.start()
        self._tcp_thread.start()

    def stop(self) -> None:
        try:
            self.http_srv.shutdown()
            self.http_srv.server_close()
        except Exception:
            pass
        try:
            self.tcp_srv.shutdown()
            self.tcp_srv.server_close()
        except Exception:
            pass

    def write_session(self, game_dir: Path, token: str | None = None) -> Path:
        game_dir.mkdir(parents=True, exist_ok=True)
        tok = self.state.token if token is None else token
        payload = {
            "pid": os.getpid(),
            "host": "127.0.0.1",
            "httpPort": self.http_port,
            "tcpPort": self.tcp_port,
            "token": tok,
            "mcVersion": "26.4",
            "modVersion": "1.0.0-mc26.4",
        }
        path = game_dir / ".oalgomind-session.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path


def _run_py(script: Path, args: list[str], env: dict[str, str] | None = None, input_data: bytes | None = None, timeout: float = 20.0) -> subprocess.CompletedProcess[bytes]:
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    return subprocess.run(
        [sys.executable, str(script), *args],
        input=input_data,
        capture_output=True,
        env=run_env,
        timeout=timeout,
    )


class StaticAndContractTests(unittest.TestCase):
    """Static gates across web console, Python compilation, launcher, and tool schemas."""

    def test_console_web_zero_cdn_and_canvas_guards(self) -> None:
        for fn in ("index.html", "console.css", "console.js"):
            path = WEB_DIR / fn
            self.assertTrue(path.is_file(), f"Missing web asset: {path}")
            txt = path.read_text(encoding="utf-8")
            urls = re.findall(r'https?://[^\s"\'<>)]+', txt, re.I)
            self.assertEqual(urls, [], f"External URL(s) found in {fn}: {urls}")
            proto_rel = re.findall(r'(?:src|href)\s*=\s*["\']//[^\s"\']+', txt, re.I)
            self.assertEqual(proto_rel, [], f"Protocol-relative URL(s) found in {fn}: {proto_rel}")
            css_imp = re.findall(r'@import\s+[^\n;]+', txt, re.I)
            self.assertEqual(css_imp, [], f"@import found in {fn}: {css_imp}")

        css = (WEB_DIR / "console.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.radar-canvas-wrap\s+canvas\s*\{[^}]*position:\s*absolute;[^}]*inset:\s*0;", "Radar canvas must be isolated with position: absolute; inset: 0;")

        js = (WEB_DIR / "console.js").read_text(encoding="utf-8")
        self.assertIn("Math.round(w * dpr)", js, "Canvas sizing must use Math.round(w * dpr)")
        self.assertIn("Math.round(h * dpr)", js, "Canvas sizing must use Math.round(h * dpr)")
        self.assertIn("Number.isFinite", js, "Canvas radar must guard numeric reads with Number.isFinite")
        self.assertNotIn(".innerHTML", js, "console.js should avoid innerHTML")
        # Contract check: WorldSessionController.buildSetStateCommands does NOT accept `command`.
        self.assertNotRegex(
            js,
            r'callRpc\(\s*"world\.set_state"\s*,\s*\{\s*command\s*:',
            "console.js calls world.set_state with unsupported 'command' key",
        )

    def test_console_js_node_check(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node, "node must be installed to run node --check")
        res = subprocess.run([node, "--check", str(WEB_DIR / "console.js")], capture_output=True, timeout=15)
        self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", errors="replace"))

    def test_all_tools_py_compile(self) -> None:
        py_files = sorted(TOOLS_DIR.glob("*.py"))
        self.assertGreaterEqual(len(py_files), 6)
        for p in py_files:
            py_compile.compile(str(p), doraise=True)

    def test_launcher_dry_run_and_forbidden_flags(self) -> None:
        launcher = TOOLS_DIR / "launch_oalgomind.py"
        with tempfile.TemporaryDirectory(prefix="oalgomind_client_fixture_") as tmp:
            root = Path(tmp)
            java_name = "java.exe" if os.name == "nt" else "java"
            (root / "runtime" / "java-25" / "bin").mkdir(parents=True)
            (root / "runtime" / "java-25" / "bin" / java_name).write_bytes(b"")
            (root / "game").mkdir(parents=True)
            (root / "libraries" / "com" / "example" / "demo" / "1.0").mkdir(parents=True)
            (root / "libraries" / "com" / "example" / "demo" / "1.0" / "demo-1.0.jar").write_bytes(b"")
            (root / "natives").mkdir(parents=True)
            (root / "assets" / "indexes").mkdir(parents=True)
            (root / "assets" / "objects").mkdir(parents=True)
            (root / "assets" / "indexes" / "36.json").write_text("{}", encoding="utf-8")
            (root / "versions" / "26.4").mkdir(parents=True)
            (root / "versions" / "26.4" / "26.4.jar").write_bytes(b"")
            (root / "versions" / "26.4" / "26.4.json").write_text(
                json.dumps({
                    "id": "26.4",
                    "assetIndex": {"id": "36"},
                    "mainClass": "net.minecraft.client.main.Main",
                    "libraries": [
                        {
                            "name": "com.example:demo:1.0",
                            "downloads": {"artifact": {"path": "com/example/demo/1.0/demo-1.0.jar"}},
                        }
                    ],
                    "arguments": {
                        "jvm": ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"],
                        "game": ["--version", "${version_name}", "--gameDir", "${game_directory}"],
                    },
                }),
                encoding="utf-8",
            )
            nf_dir = root / "versions" / "neoforge-26.4.0.32-beta"
            nf_dir.mkdir(parents=True)
            (nf_dir / "neoforge-26.4.0.32-beta.jar").write_bytes(b"")
            (nf_dir / "neoforge-26.4.0.32-beta.json").write_text(
                json.dumps({
                    "id": "neoforge-26.4.0.32-beta",
                    "mainClass": "net.neoforged.fml.startup.Client",
                    "libraries": [],
                    "arguments": {"jvm": [], "game": ["--fml.neoForgeVersion", "26.4.0.32-beta"]},
                }),
                encoding="utf-8",
            )

            res = _run_py(launcher, ["--client-root", str(root), "--dry-run", "--json"])
            self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", errors="replace"))
            data = json.loads(res.stdout.decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(data["forbidden_flags_found"], [])
            self.assertEqual(data["forbidden_flags_check"], "PASS")
            self.assertTrue(data["win_cmdline_limit_ok"])
            full_cmd_str = " ".join(data["full_cmd"])
            self.assertNotIn("UseCompactObjectHeaders", full_cmd_str)
            self.assertNotIn("UseStringDeduplication", full_cmd_str)
            self.assertIn("-XX:+UseG1GC", data["jvm_flags"])
            self.assertIn("-Doalgomind.enabled=true", data["jvm_flags"])
            self.assertIn("-Doalgomind.autoStart=true", data["jvm_flags"])

            for bad_flag in ("-XX:+UseCompactObjectHeaders", "-XX:+UseStringDeduplication"):
                bad = _run_py(launcher, ["--client-root", str(root), "--dry-run", f"--jvm-arg={bad_flag}"])
                self.assertEqual(bad.returncode, 2, f"Expected exit 2 for forbidden flag {bad_flag}, got {bad.returncode}")

    def test_ai_tool_schemas_alignment_with_mcp(self) -> None:
        schema_path = TOOLS_DIR / "ai_tool_schemas.json"
        bundle = json.loads(schema_path.read_text(encoding="utf-8"))
        mcp_names = [t["name"] for t in bundle["mcp"]]
        openai_names = [t["function"]["name"] for t in bundle["openai"]]
        anth_names = [t["name"] for t in bundle["anthropic"]]
        gem_names = [d["name"] for d in bundle["gemini"][0]["function_declarations"]]
        tools_names = [t["name"] for t in bundle["tools"]]

        self.assertEqual(len(mcp_names), len(set(mcp_names)), "Duplicate tool names in ai_tool_schemas.json")
        self.assertEqual(len(mcp_names), 113, f"Expected 113 tools (52 core + 61 companion/voice/fbx/gogoloco/v3/v4/debug), got {len(mcp_names)}")
        self.assertEqual(bundle["tool_count"], 113)
        for required_tool in (
            "mc_companion_speak",
            "mc_companion_voice_recent",
            "mc_companion_voice_profile",
            "mc_companion_voice_test",
            "mc_companion_pov",
            "mc_companion_set_avatar",
            "mc_companion_list_avatars",
            "mc_companion_set_outfit",
            "mc_companion_list_outfits",
            "mc_companion_set_pose",
            "mc_companion_get_avatar_catalog",
            "mc_companion_apply_outfit_set",
            "mc_companion_set_outfit_batch",
            "mc_companion_reset_outfit",
            "mc_companion_set_gogoloco",
            "mc_companion_list_gogoloco",
            "mc_companion_compound_appearance",
            "mc_companion_set_expression",
            "mc_companion_set_auto_emote",
            "mc_companion_save_favorite_outfit",
            "mc_companion_apply_favorite_outfit",
            "mc_debug_server_perf",
        ):
            self.assertIn(required_tool, mcp_names)
        self.assertEqual(mcp_names, openai_names)
        self.assertEqual(mcp_names, anth_names)
        self.assertEqual(mcp_names, gem_names)
        self.assertEqual(mcp_names, tools_names)
        # Strict 1:1 deep parameter & description parity across openai, anthropic, gemini, mcp, tools.
        for idx, tool_entry in enumerate(bundle["tools"]):
            oa_fn = bundle["openai"][idx]["function"]
            an_fn = bundle["anthropic"][idx]
            gm_fn = bundle["gemini"][0]["function_declarations"][idx]
            mc_fn = bundle["mcp"][idx]
            self.assertEqual(oa_fn["description"], tool_entry["description"], f"openai desc mismatch on {tool_entry['name']}")
            self.assertEqual(an_fn["description"], tool_entry["description"], f"anthropic desc mismatch on {tool_entry['name']}")
            self.assertEqual(gm_fn["description"], tool_entry["description"], f"gemini desc mismatch on {tool_entry['name']}")
            self.assertEqual(mc_fn["description"], tool_entry["description"], f"mcp desc mismatch on {tool_entry['name']}")
            self.assertEqual(oa_fn["parameters"], tool_entry["parameters"], f"openai params mismatch on {tool_entry['name']}")
            self.assertEqual(an_fn["input_schema"], tool_entry["parameters"], f"anthropic params mismatch on {tool_entry['name']}")
            self.assertEqual(gm_fn["parameters"], tool_entry["parameters"], f"gemini params mismatch on {tool_entry['name']}")
            self.assertEqual(mc_fn["inputSchema"], tool_entry["parameters"], f"mcp params mismatch on {tool_entry['name']}")

        import oalgomind_mcp_server as mcp_mod
        srv = mcp_mod.OalgoMindMcpServer(mcp_mod.SessionBridge())
        self.assertEqual(set(srv._tool_handlers.keys()), set(mcp_names))


class MockServerIntegrationTests(unittest.TestCase):
    """Live loopback mock HTTP + SSE + TCP NDJSON tests for SDK, CLI, MCP, Console, and Agent."""

    cluster: MockOalgoMindCluster
    tmpdir_obj: tempfile.TemporaryDirectory[str]
    game_dir: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.cluster = MockOalgoMindCluster()
        cls.cluster.start()
        cls.tmpdir_obj = tempfile.TemporaryDirectory(prefix="oalgomind_t5_")
        cls.game_dir = Path(cls.tmpdir_obj.name) / "game"
        cls.cluster.write_session(cls.game_dir)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.cluster.stop()
        cls.tmpdir_obj.cleanup()

    def setUp(self) -> None:
        self.cluster.state.reset_calls()
        self.cluster.state.token = "test-secret-token-123456"
        self.cluster.state.agent_scenario = "survive"
        self.cluster.write_session(self.game_dir)

    def _client(self, *, retries: int = 3, token: str | None = None) -> OalgoMindClient:
        if token is not None:
            return OalgoMindClient(
                base_url=self.cluster.base_url,
                token=token,
                tcp_port=self.cluster.tcp_port,
                timeout=5.0,
                max_retries=retries,
                retry_delay=0.05,
                auto_reload_session=False,
            )
        return OalgoMindClient.from_session(
            game_dir=self.game_dir,
            timeout=5.0,
            max_retries=retries,
            retry_delay=0.05,
        )

    def test_sdk_auth_and_token_rotation(self) -> None:
        with self._client() as c:
            h = c.health()
            self.assertTrue(h["ok"])
            self.assertEqual(h["mod"], "oalgomind")

        with self._client(token="wrong-token") as bad:
            with self.assertRaises(OalgoMindAuthError):
                bad.rpc("ping")

        with self._client() as c:
            # Rotate token on server AND session file; SDK must transparently reload & succeed.
            new_tok = "rotated-token-654321"
            self.cluster.state.token = new_tok
            self.cluster.write_session(self.game_dir, token=new_tok)
            res = c.ping()
            self.assertTrue(res["pong"])
            self.assertEqual(c.token, new_tok)

    def test_sdk_rpc_batch_and_error(self) -> None:
        with self._client() as c:
            with self.assertRaises(OalgoMindRpcError) as ctx:
                c.rpc("unknown.boom")
            self.assertEqual(ctx.exception.code, -32601)

            batch = c.rpc_batch([
                ("ping", {}),
                ("player.vitals", {}),
                ("spatial.block_at", {"x": -10, "y": -60, "z": 5}),
            ])
            self.assertEqual(len(batch), 3)
            # Server replied in reverse order; SDK must restore original call order.
            self.assertTrue(batch[0]["result"]["pong"])
            self.assertEqual(batch[1]["result"]["health"], 18.0)
            self.assertEqual(batch[2]["result"]["x"], -10)

    def test_sdk_http_retry_and_screenshot_and_wait_task(self) -> None:
        with self._client(retries=2) as c:
            self.cluster.state.fail_next_http_resets = 1
            res = c.ping()
            self.assertTrue(res["pong"])

            out_png = self.game_dir / "shot.png"
            meta_png = c.screenshot(path=out_png, fmt="png")
            self.assertTrue(meta_png["ok"])
            self.assertEqual(out_png.read_bytes(), PNG_1X1)

            meta_b64 = c.screenshot(path=None, fmt="jpeg")
            self.assertEqual(meta_b64["base64"], JPG_STUB_B64)

            done = c.wait_task("task-42", timeout=5.0, poll_interval=0.02)
            self.assertEqual(done.get("status"), "SUCCEEDED")

    def test_sdk_tcp_ndjson_auth_event_skip_and_retry(self) -> None:
        with self._client(token="bad-token") as bad:
            with self.assertRaises(OalgoMindAuthError):
                bad.tcp_cmd("ping")

        with self._client(retries=2) as c:
            self.cluster.state.fail_next_tcp_resets = 1
            resp = c.tcp_cmd("status", {"detail": True})
            self.assertTrue(resp["ok"])
            self.assertEqual(resp["cmd"], "status")
            self.assertEqual(resp["echo"], {"detail": True})
            self.assertEqual(self.cluster.state.tcp_calls[-1][0], "status")

    def test_sdk_sse_streaming_and_gap_free_reconnect(self) -> None:
        self.cluster.state.sse_drop_after_first = True
        stop = threading.Event()
        seen: list[dict[str, Any]] = []
        with self._client(retries=2) as c:
            for ev in c.stream_events(topics="log,chat,audio", since=0, reconnect=True, stop_event=stop, timeout=5.0):
                seen.append(dict(ev))
                if len(seen) >= 4:
                    stop.set()
                    break

        self.assertEqual([e["seq"] for e in seen], [1, 2, 3, 4])
        self.assertGreaterEqual(len(self.cluster.state.sse_requests), 2)
        self.assertEqual(self.cluster.state.sse_requests[1]["since"], 2)
        self.assertEqual(self.cluster.state.sse_requests[1]["lastEventId"], "2")

    def test_cli_commands_and_exit_codes(self) -> None:
        cli = TOOLS_DIR / "oalgomind_cli.py"
        base = ["--game-dir", str(self.game_dir)]

        r_health = _run_py(cli, [*base, "health"])
        self.assertEqual(r_health.returncode, 0, r_health.stderr.decode("utf-8", errors="replace"))
        self.assertTrue(json.loads(r_health.stdout.decode("utf-8"))["ok"])

        r_neg = _run_py(cli, [*base, "block-at", "--", "-10", "-60", "5"])
        self.assertEqual(r_neg.returncode, 0, r_neg.stderr.decode("utf-8", errors="replace"))
        neg_data = json.loads(r_neg.stdout.decode("utf-8"))
        self.assertEqual((neg_data["x"], neg_data["y"], neg_data["z"]), (-10, -60, 5))

        r_tcp = _run_py(cli, [*base, "tcp", "ping", '{"n":1}'])
        self.assertEqual(r_tcp.returncode, 0, r_tcp.stderr.decode("utf-8", errors="replace"))
        self.assertTrue(json.loads(r_tcp.stdout.decode("utf-8"))["ok"])

        snap_path = self.game_dir / "cli_snap.png"
        r_snap = _run_py(cli, [*base, "screenshot", "--path", str(snap_path), "--fmt", "png"])
        self.assertEqual(r_snap.returncode, 0, r_snap.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(snap_path.read_bytes(), PNG_1X1)

        r_app_err = _run_py(cli, [*base, "rpc", "app.fail", "{}"])
        self.assertEqual(r_app_err.returncode, 1)

        r_bad_args = _run_py(cli, [*base, "nonexistent-cmd"])
        self.assertEqual(r_bad_args.returncode, 2)

        dead_port = _unused_port()
        r_conn = _run_py(cli, ["--url", f"http://127.0.0.1:{dead_port}", "--token", "x", "ping" if False else "vitals"])
        self.assertEqual(r_conn.returncode, 3)

        r_auth = _run_py(cli, ["--url", self.cluster.base_url, "--token", "bad", "vitals"])
        self.assertEqual(r_auth.returncode, 4)

        r_rpc_err = _run_py(cli, [*base, "rpc", "unknown.boom", "{}"])
        self.assertEqual(r_rpc_err.returncode, 6)

    def test_mcp_server_stdio_protocol_and_image_blocks(self) -> None:
        mcp_script = TOOLS_DIR / "oalgomind_mcp_server.py"
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "verify", "version": "1.0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "mc_health", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "mc_vitals", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "mc_vision_capture", "arguments": {"format": "png"}}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "mc_vision_panorama", "arguments": {"angles": 2}}},
            {"jsonrpc": "2.0", "id": 8, "method": "resources/list"},
            {"jsonrpc": "2.0", "id": 9, "method": "resources/read", "params": {"uri": "oalgomind://frame/latest.png"}},
        ]
        wire = ("\n".join(json.dumps(r) for r in requests) + "\n").encode("utf-8")
        res = _run_py(mcp_script, ["--game-dir", str(self.game_dir)], input_data=wire)
        self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", errors="replace"))

        # Every single stdout line must be pure JSON (zero stdout pollution!).
        lines = [ln for ln in res.stdout.decode("utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(lines), 9, f"Expected 9 responses (notification silent), got {len(lines)}: {lines}")
        by_id = {obj["id"]: obj for obj in (json.loads(ln) for ln in lines)}

        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "oalgomind")
        self.assertIn("result", by_id[2])
        self.assertEqual(len(by_id[3]["result"]["tools"]), 113)
        self.assertFalse(by_id[4]["result"]["isError"])
        self.assertFalse(by_id[5]["result"]["isError"])

        cap = by_id[6]["result"]
        self.assertFalse(cap["isError"])
        self.assertEqual(cap["content"][0]["type"], "image")
        self.assertEqual(cap["content"][0]["mimeType"], "image/png")
        self.assertEqual(base64.b64decode(cap["content"][0]["data"]), PNG_1X1)
        self.assertEqual(cap["content"][1]["type"], "text")

        pano = by_id[7]["result"]
        self.assertFalse(pano["isError"])
        img_blocks = [b for b in pano["content"] if b["type"] == "image"]
        self.assertEqual(len(img_blocks), 2)
        self.assertEqual(img_blocks[0]["mimeType"], "image/jpeg")

        self.assertGreaterEqual(len(by_id[8]["result"]["resources"]), 1)
        res_png = by_id[9]["result"]["contents"][0]
        self.assertEqual(res_png["mimeType"], "image/png")
        self.assertEqual(base64.b64decode(res_png["blob"]), PNG_1X1)

        # Offline resilience: missing session file must return isError=true, NOT crash.
        missing_dir = self.game_dir / "does_not_exist"
        offline_wire = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "mc_vitals", "arguments": {}}}) + "\n"
        ).encode("utf-8")
        off = _run_py(mcp_script, ["--game-dir", str(missing_dir)], input_data=offline_wire)
        self.assertEqual(off.returncode, 0)
        off_by_id = {obj["id"]: obj for obj in (json.loads(ln) for ln in off.stdout.decode("utf-8").splitlines() if ln.strip())}
        self.assertTrue(off_by_id[2]["result"]["isError"])

    def test_console_exec_script_and_cp1252_safety(self) -> None:
        console = TOOLS_DIR / "oalgomind_console.py"
        cp1252_env = {"PYTHONIOENCODING": "cp1252"}
        base = ["--game-dir", str(self.game_dir), "--color", "never"]

        for cmd in ("status", "vitals", "/time set day", "say Ciao èàò ✓", "rpc state.snapshot {}", "factories"):
            res = _run_py(console, [*base, "--exec", cmd], env=cp1252_env)
            self.assertEqual(res.returncode, 0, f"--exec {cmd!r} failed: {res.stderr.decode('utf-8', errors='replace')}")

        self.assertIn("time set day", self.cluster.state.commands)
        self.assertTrue(any("Ciao" in c for c in self.cluster.state.chats))

        snap_file = self.game_dir / "console_snap.png"
        r_snap = _run_py(console, [*base, "--exec", f"snap {snap_file}"], env=cp1252_env)
        self.assertEqual(r_snap.returncode, 0, r_snap.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(snap_file.read_bytes(), PNG_1X1)

        macro_file = self.game_dir / "macro.txt"
        macro_file.write_text("# test macro\nstatus\n/weather clear\n", encoding="utf-8")
        r_script = _run_py(console, [*base, "--script", str(macro_file)], env=cp1252_env)
        self.assertEqual(r_script.returncode, 0, r_script.stderr.decode("utf-8", errors="replace"))
        self.assertIn("weather clear", self.cluster.state.commands)

        dead_port = _unused_port()
        r_off = _run_py(console, ["--url", f"http://127.0.0.1:{dead_port}", "--token", "x", "--exec", "status"], env=cp1252_env)
        self.assertNotEqual(r_off.returncode, 0)
        combined = (r_off.stdout + r_off.stderr).decode("utf-8", errors="replace")
        self.assertNotIn("Traceback (most recent call last)", combined)

    def test_agent_auto_perceive_plan_act_verify(self) -> None:
        agent = TOOLS_DIR / "oalgomind_agent.py"

        # 1. survive: low HP/food + swelling creeper -> emergency reflex step + zero secret leak
        self.cluster.state.agent_scenario = "survive"
        trace_survive = self.game_dir / "trace_survive.jsonl"
        r_surv = _run_py(
            agent,
            [
                "--game-dir", str(self.game_dir),
                "--mode", "auto",
                "--goal", "survive",
                "--max-steps", "2",
                "--step-delay", "0",
                "--trace", str(trace_survive),
            ],
        )
        self.assertEqual(r_surv.returncode, 0, r_surv.stderr.decode("utf-8", errors="replace"))
        summary = json.loads(r_surv.stdout.decode("utf-8"))
        self.assertEqual(summary["mode"], "auto")
        self.assertEqual(summary["steps"], 2)
        self.assertTrue(summary["ok"])
        trace_text = trace_survive.read_text(encoding="utf-8")
        self.assertNotIn(self.cluster.state.token, trace_text)
        phases = [json.loads(ln)["event"] for ln in trace_text.splitlines() if ln.strip()]
        for expected_phase in ("start", "perceive", "plan", "act", "verify", "finish"):
            self.assertIn(expected_phase, phases)

        # 2. mine_safe: x=2 ore is blocked by LAVA_BEHIND -> must refuse x=2 and mine safe x=3!
        self.cluster.state.reset_calls()
        self.cluster.state.agent_scenario = "mine_safe"
        r_mine = _run_py(
            agent,
            [
                "--game-dir", str(self.game_dir),
                "--mode", "auto",
                "--goal", "mine_safe iron_ore",
                "--max-steps", "3",
                "--step-delay", "0",
            ],
        )
        self.assertEqual(r_mine.returncode, 0, r_mine.stderr.decode("utf-8", errors="replace"))
        mined_xs = [coords[0] for coords in self.cluster.state.mine_safe_mined]
        self.assertNotIn(2, mined_xs, "Agent mined unsafe lava-adjacent ore at x=2!")
        self.assertIn(3, mined_xs, "Agent did not mine safe ore at x=3!")
        hchecks = [p.get("x") for m, p in self.cluster.state.rpc_calls if m == "hazard.check_block"]
        self.assertIn(2, hchecks, "Agent must double-check candidate block via hazard.check_block")

        # 3. test_ui: exercises UI inspection/control actions
        self.cluster.state.reset_calls()
        self.cluster.state.agent_scenario = "test_ui"
        r_ui = _run_py(
            agent,
            [
                "--game-dir", str(self.game_dir),
                "--mode", "auto",
                "--goal", "test_ui",
                "--max-steps", "3",
                "--step-delay", "0",
            ],
        )
        self.assertEqual(r_ui.returncode, 0, r_ui.stderr.decode("utf-8", errors="replace"))
        called_methods = {m for m, _ in self.cluster.state.rpc_calls}
        self.assertIn("ui.inspect", called_methods)

    def test_sdk_companion_voice_and_debug_methods(self) -> None:
        import oalgomind_voice_io as voice_io

        wav_b64 = base64.b64encode(voice_io.generate_sine_wav(440.0, 0.15, 16000, 0.25)).decode("ascii")
        with self._client() as c:
            self.assertTrue(c.companion_spawn(preset="kaira", name="Kaira", ai_mode="hybrid")["ok"])
            self.assertTrue(c.companion_list()["ok"])
            self.assertTrue(c.companion_status(name="Kaira")["ok"])
            self.assertTrue(c.companion_say("Ciao!", name="Kaira")["ok"])
            self.assertTrue(c.companion_order("seguimi", name="Kaira", lang="it")["ok"])
            self.assertTrue(c.companion_mode("external", name="Kaira")["ok"])
            self.assertTrue(c.companion_teleport(name="Kaira", to_player=True)["ok"])
            self.assertTrue(c.companion_follow(name="Kaira", min_dist=2.0, max_dist=5.0)["ok"])
            self.assertTrue(c.companion_stay(name="Kaira")["ok"])
            self.assertTrue(c.companion_goto(1.0, 64.0, 2.0, name="Kaira")["ok"])
            self.assertTrue(c.companion_mine("iron_ore", count=8, name="Kaira")["ok"])
            self.assertTrue(c.companion_chop(count=6, replant=True, name="Kaira")["ok"])
            self.assertTrue(c.companion_break_block(1, 64, 2, name="Kaira")["ok"])
            self.assertTrue(c.companion_place_block(1, 64, 2, "minecraft:stone", face="up", name="Kaira")["ok"])
            self.assertTrue(c.companion_interact_block(1, 64, 2, face="north", name="Kaira")["ok"])
            self.assertTrue(c.companion_craft("torch", count=4, name="Kaira")["ok"])
            self.assertTrue(c.companion_store(1, 64, 2, filter="ore", name="Kaira")["ok"])
            self.assertTrue(c.companion_take(1, 64, 2, "iron", count=16, name="Kaira")["ok"])
            self.assertTrue(c.companion_give("torch", count=4, name="Kaira")["ok"])
            self.assertTrue(c.companion_equip("auto", name="Kaira")["ok"])
            self.assertTrue(c.companion_attack(entity_type="zombie", name="Kaira")["ok"])
            self.assertTrue(c.companion_guard(radius=12.0, name="Kaira")["ok"])
            self.assertTrue(c.companion_build_schematic(0, 64, 0, schematic="demo", dry_run=True, name="Kaira")["ok"])
            self.assertTrue(c.companion_inventory(name="Kaira")["ok"])
            self.assertTrue(c.companion_stop(name="Kaira")["ok"])
            self.assertEqual(c.companion_pov(name="Kaira")["base64"], JPG_STUB_B64)
            self.assertTrue(c.companion_speak_audio(wav_b64, fmt="wav", label="hello", interrupt=True, name="Kaira")["ok"])
            self.assertTrue(c.companion_voice_status()["available"])
            self.assertEqual(len(c.companion_voice_recent()["utterances"]), 1)
            self.assertTrue(c.companion_voice_audio("utt-1")["ok"])
            self.assertTrue(c.companion_voice_stop(name="Kaira")["ok"])
            self.assertTrue(c.companion_voice_config(hearing_enabled=True, muted=False)["ok"])
            vp_res = c.companion_voice_profile(name="Kaira", voice_lang="it", voice_speed=1.15, voice_pitch=1.5, voice_volume=1.1, voice_style="cheerful", barge_in_enabled=True, emotion="happy")
            self.assertTrue(vp_res["ok"])
            self.assertEqual(vp_res["voiceProfile"]["voiceLang"], "it")
            vt_res = c.companion_voice_test(name="Kaira", emotion="happy", interrupt=True)
            self.assertTrue(vt_res["ok"])
            self.assertTrue(vt_res["queued"])
            self.assertTrue(c.companion_set_avatar("DemoAvatar", name="Kaira")["ok"])
            self.assertEqual(c.companion_list_avatars()["models"], ["DemoAvatar"])
            self.assertTrue(c.companion_set_outfit(path="Outfit/Suit", enabled=True, name="Kaira")["ok"])
            self.assertEqual(c.companion_list_outfits(name="Kaira")["count"], 5)
            self.assertTrue(c.companion_set_pose("sit_crossed", name="Kaira")["ok"])
            cat = c.companion_get_avatar_catalog(name="Kaira", include_raw=True)
            self.assertTrue(cat["ok"])
            self.assertEqual(cat["activeOutfitSet"], "Outfit Sets/Cyber Suit")
            self.assertTrue(cat["includeRaw"])
            applied_set = c.companion_apply_outfit_set("cyber", name="Kaira")
            self.assertTrue(applied_set["ok"])
            self.assertEqual(applied_set["preset"], "Outfit Sets/Cyber Suit")
            batch_res = c.companion_set_outfit_batch({"Outfit/Suit": 1.0, "Outfit/Mask": 0.0}, reset_first=True, name="Kaira")
            self.assertTrue(batch_res["ok"])
            self.assertTrue(batch_res["resetFirst"])
            self.assertTrue(c.companion_reset_outfit(name="Kaira")["ok"])
            gogo_set = c.companion_set_gogoloco(pose="sit_crossed", height_offset=0.25, pose_lock=True, auto_stand=False, name="Kaira")
            self.assertTrue(gogo_set["ok"])
            self.assertEqual(gogo_set["heightOffset"], 0.25)
            self.assertTrue(gogo_set["poseLock"])
            self.assertFalse(gogo_set["autoStand"])
            gogo_list = c.companion_list_gogoloco(category="sit", name="Kaira")
            self.assertTrue(gogo_list["ok"])
            self.assertEqual(gogo_list["categories"], ["sit"])
            comp_app = c.companion_compound_appearance(
                outfit_set="cyber",
                toggles={"Outfit/Suit": 1.0},
                expression="Smile",
                duration_sec=15,
                pose="sit_crossed",
                height_offset=0.25,
                pose_lock=True,
                auto_stand=False,
                name="Kaira",
            )
            self.assertTrue(comp_app["ok"])
            self.assertEqual(comp_app["activeOutfitSet"], "Outfit Sets/Cyber Suit")
            self.assertEqual(comp_app["activeExpression"], "Expressions/Smile")
            expr_res = c.companion_set_expression("Angry", duration_sec=10, name="Kaira")
            self.assertTrue(expr_res["ok"])
            self.assertEqual(expr_res["durationSec"], 10)
            expr_clr = c.companion_set_expression("clear", name="Kaira")
            self.assertTrue(expr_clr["cleared"])
            auto_em = c.companion_set_auto_emote(auto_emotes=True, auto_idle_pose=False, idle_delay_sec=30, name="Kaira")
            self.assertTrue(auto_em["ok"])
            self.assertFalse(auto_em["autoIdlePose"])
            self.assertEqual(auto_em["idleDelaySec"], 30)
            fav_save = c.companion_save_favorite_outfit("combat", name="Kaira")
            self.assertTrue(fav_save["saved"])
            self.assertEqual(fav_save["slot"], "combat")
            fav_apply = c.companion_apply_favorite_outfit("combat", include_pose=True, name="Kaira")
            self.assertTrue(fav_apply["restored"])
            self.assertEqual(fav_apply["slot"], "combat")
            self.assertTrue(c.companion_dismiss(name="Kaira")["ok"])

            self.assertTrue(c.debug_inspect_block(0, 64, 0)["ok"])
            self.assertTrue(c.debug_inspect_entity(entity_uuid="e1")["ok"])
            self.assertTrue(c.debug_inspect_area(radius=16)["ok"])
            self.assertTrue(c.debug_test_block("minecraft:stone", interact=True, cleanup=True)["ok"])
            self.assertTrue(c.debug_test_item("minecraft:stick")["ok"])
            self.assertTrue(c.debug_test_recipe("minecraft:torch")["ok"])
            self.assertTrue(c.debug_test_entity("minecraft:cow")["ok"])
            self.assertTrue(c.debug_audit_mod("minecraft", radius=16)["ok"])
            self.assertEqual(c.debug_server_perf()["tps"], 20.0)
            self.assertTrue(c.debug_server_logs(limit=10, level="WARN")["ok"])

        seen_methods = {m for m, _ in self.cluster.state.rpc_calls}
        expected_43 = {
            "companion.spawn", "companion.dismiss", "companion.list", "companion.status",
            "companion.say", "companion.order", "companion.mode", "companion.teleport",
            "companion.follow", "companion.stay", "companion.goto", "companion.mine",
            "companion.chop", "companion.break", "companion.place", "companion.interact",
            "companion.craft", "companion.store", "companion.take", "companion.give",
            "companion.equip", "companion.attack", "companion.guard", "companion.build_schematic",
            "companion.inventory", "companion.stop", "companion.pov",
            "companion.speak_audio", "companion.voice_status", "companion.voice_recent",
            "companion.voice_audio", "companion.voice_stop", "companion.voice_config",
            "companion.voice_profile", "companion.voice_test",
            "companion.set_avatar", "companion.list_avatars", "companion.set_outfit",
            "companion.list_outfits", "companion.set_pose",
            "companion.get_avatar_catalog", "companion.apply_outfit_set",
            "companion.set_outfit_batch", "companion.reset_outfit",
            "companion.set_gogoloco", "companion.list_gogoloco",
            "companion.compound_appearance", "companion.set_expression",
            "companion.set_auto_emote", "companion.save_favorite_outfit",
            "companion.apply_favorite_outfit",
            "debug.inspect_block", "debug.inspect_entity", "debug.inspect_area",
            "debug.test_block", "debug.test_item", "debug.test_recipe", "debug.test_entity",
            "debug.audit_mod", "debug.server_perf", "debug.server_logs",
        }
        self.assertTrue(expected_43.issubset(seen_methods), f"Missing RPC calls: {sorted(expected_43 - seen_methods)}")

    def test_mcp_companion_speak_voice_recent_and_pov(self) -> None:
        import oalgomind_mcp_server as mcp_mod
        import oalgomind_voice_io as voice_io
        from unittest import mock

        bridge = mcp_mod.SessionBridge(game_dir=str(self.game_dir))
        srv = mcp_mod.OalgoMindMcpServer(bridge)
        fake_wav = voice_io.generate_sine_wav(440.0, 0.2, 16000, 0.25)
        fake_b64 = base64.b64encode(fake_wav).decode("ascii")

        # 1. mc_companion_speak synthesizes TTS -> companion.speak_audio + companion.say
        with mock.patch.object(
            voice_io,
            "synthesize_speech",
            return_value={
                "ok": True,
                "backend": "mock_tts",
                "voice": "test-voice",
                "sample_rate": 16000,
                "duration_ms": 200,
                "bytes": len(fake_wav),
                "wav_bytes": fake_wav,
                "wav_base64": fake_b64,
            },
        ) as m_tts:
            resp = srv.handle_request({
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "mc_companion_speak",
                    "arguments": {"name": "Kaira", "text": "Ciao dal server!", "speak": True, "chat": True, "lang": "it", "interrupt": True},
                },
            })
            assert resp is not None
            self.assertFalse(resp["result"]["isError"])
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertTrue(payload["audioSent"])
            self.assertTrue(payload["chatSent"])
            self.assertEqual(payload["ttsBackend"], "mock_tts")
            m_tts.assert_called_once()
        seen = [m for m, _ in self.cluster.state.rpc_calls]
        self.assertIn("companion.speak_audio", seen)
        self.assertIn("companion.say", seen)

        # 2. mc_companion_voice_recent with transcribe=True fetches audio & attaches transcript
        with mock.patch.object(
            voice_io,
            "transcribe_audio",
            return_value={"ok": True, "backend": "mock_stt", "text": "seguimi subito", "silent": False},
        ) as m_stt:
            resp = srv.handle_request({
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "mc_companion_voice_recent",
                    "arguments": {"limit": 5, "transcribe": True, "stt_backend": "openai", "lang": "it"},
                },
            })
            assert resp is not None
            self.assertFalse(resp["result"]["isError"])
            data = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(data["utterances"][0]["transcript"], "seguimi subito")
            self.assertEqual(data["utterances"][0]["sttBackend"], "mock_stt")
            m_stt.assert_called_once()

        # 3. mc_companion_pov returns MCP image content block just like mc_vision_capture
        resp = srv.handle_request({
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "mc_companion_pov", "arguments": {"name": "Kaira", "format": "jpeg"}},
        })
        assert resp is not None
        self.assertFalse(resp["result"]["isError"])
        self.assertEqual(resp["result"]["content"][0]["type"], "image")
        self.assertEqual(resp["result"]["content"][0]["mimeType"], "image/jpeg")
        self.assertEqual(resp["result"]["content"][0]["data"], JPG_STUB_B64)

        # 4. New resources reachable
        res_comp = srv.handle_request({"jsonrpc": "2.0", "id": 13, "method": "resources/read", "params": {"uri": "oalgomind://companions"}})
        assert res_comp is not None
        self.assertIn("Kaira", res_comp["result"]["contents"][0]["text"])

        # 5. New avatar catalog, outfit set, batch, reset, and GoGoLoco MCP tools + resources
        avatar_calls = [
            (14, "mc_companion_get_avatar_catalog", {"name": "Kaira", "include_raw": True}),
            (15, "mc_companion_apply_outfit_set", {"name": "Kaira", "preset": "cyber"}),
            (16, "mc_companion_set_outfit_batch", {"name": "Kaira", "values": {"Outfit/Suit": 1.0, "Outfit/Mask": 0.0}, "reset_first": True}),
            (17, "mc_companion_reset_outfit", {"name": "Kaira"}),
            (18, "mc_companion_set_gogoloco", {"name": "Kaira", "pose": "sit_crossed", "height_offset": 0.5, "pose_lock": True, "auto_stand": False}),
            (19, "mc_companion_list_gogoloco", {"name": "Kaira", "category": "sit"}),
            (22, "mc_companion_compound_appearance", {"name": "Kaira", "outfit_set": "cyber", "toggles": {"Outfit/Suit": 1.0}, "expression": "Smile", "pose": "sit_crossed", "height_offset": 0.25, "pose_lock": True, "auto_stand": False}),
            (23, "mc_companion_set_expression", {"name": "Kaira", "expression": "Smile", "duration_sec": 12}),
            (24, "mc_companion_set_auto_emote", {"name": "Kaira", "auto_emotes": True, "auto_idle_pose": True, "idle_delay_sec": 25}),
            (25, "mc_companion_save_favorite_outfit", {"name": "Kaira", "slot": "party"}),
            (26, "mc_companion_apply_favorite_outfit", {"name": "Kaira", "slot": "party", "include_pose": True}),
        ]
        for req_id, tool_name, tool_args in avatar_calls:
            r = srv.handle_request({
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": tool_args},
            })
            assert r is not None
            self.assertFalse(r["result"]["isError"], f"{tool_name} failed: {r}")
            body = json.loads(r["result"]["content"][0]["text"])
            self.assertTrue(body["ok"], f"{tool_name} returned ok=False: {body}")

        # Verify required-argument validation on new tools
        for req_id, tool_name in (
            (20, "mc_companion_apply_outfit_set"),
            (27, "mc_companion_set_expression"),
            (28, "mc_companion_save_favorite_outfit"),
            (29, "mc_companion_apply_favorite_outfit"),
        ):
            missing_req = srv.handle_request({
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": {"name": "Kaira"}},
            })
            assert missing_req is not None
            self.assertTrue(missing_req["result"]["isError"], f"{tool_name} should reject missing required args")

        res_gogo = srv.handle_request({"jsonrpc": "2.0", "id": 21, "method": "resources/read", "params": {"uri": "oalgomind://companion/gogoloco"}})
        assert res_gogo is not None
        self.assertIn("posesByCategory", res_gogo["result"]["contents"][0]["text"])

    def test_voice_io_and_brain_self_tests_and_live_mock(self) -> None:
        r_vio = _run_py(TOOLS_DIR / "oalgomind_voice_io.py", ["--self-test"])
        self.assertEqual(r_vio.returncode, 0, r_vio.stderr.decode("utf-8", errors="replace"))
        self.assertTrue(json.loads(r_vio.stdout.decode("utf-8"))["ok"])

        r_brain = _run_py(TOOLS_DIR / "oalgomind_companion_brain.py", ["--self-test"])
        self.assertEqual(r_brain.returncode, 0, r_brain.stderr.decode("utf-8", errors="replace"))
        self.assertTrue(json.loads(r_brain.stdout.decode("utf-8"))["ok"])

        # Live mock cluster SSE + CompanionBrain event handling
        import oalgomind_companion_brain as brain_mod
        import oalgomind_voice_io as voice_io

        fake_wav = voice_io.generate_sine_wav(440.0, 0.15, 16000, 0.2)
        fake_b64 = base64.b64encode(fake_wav).decode("ascii")
        self.cluster.state.events.append({
            "seq": 5,
            "ts": 1700000005000,
            "topic": "companion.chat",
            "severity": "INFO",
            "data": {
                "companionUuid": "comp-uuid-1",
                "companionName": "Kaira",
                "playerUuid": "player-uuid-1",
                "playerName": "tester",
                "rawText": "@Kaira seguimi",
                "message": "seguimi",
                "nearbyContext": {"dimension": "minecraft:overworld", "x": 1.0, "y": 64.0, "z": 2.0},
            },
        })
        self.cluster.state.events.append({
            "seq": 6,
            "ts": 1700000006000,
            "topic": "companion.voice_heard",
            "severity": "INFO",
            "data": {
                "utterance_id": "utt-1",
                "speaker_uuid": "player-uuid-1",
                "speaker_name": "tester",
                "duration_ms": 600,
                "rms": 1200.0,
                "whispering": False,
                "timestamp_ms": 1700000006000,
                "audio_bytes": len(fake_wav),
                "companion_ids": ["comp-uuid-1"],
            },
        })
        self.cluster.state.events.append({
            "seq": 7,
            "ts": 1700000007000,
            "topic": "companion.alert",
            "severity": "WARN",
            "data": {"kind": "creeper", "message": "Attenzione creeper!"},
        })
        self.cluster.state.events.append({
            "seq": 8,
            "ts": 1700000008000,
            "topic": "companion.tts_request",
            "severity": "INFO",
            "data": {"companionUuid": "comp-uuid-1", "companionName": "Kaira", "text": "Ciao dalla console!"},
        })
        try:
            with self._client() as c:
                brain = brain_mod.CompanionBrain(
                    c,
                    provider="local",
                    lang="it",
                    companion_name="Kaira",
                    barge_in=True,
                    tts_fn=lambda text, **kw: {"ok": True, "wav_base64": fake_b64, "backend": "mock"},
                    stt_fn=lambda wav, **kw: {"ok": True, "text": "controlla lag server", "backend": "mock"},
                )
                stop = threading.Event()
                for ev in c.stream_events(topics=brain_mod.DEFAULT_SUBSCRIBED_TOPICS, since=4, reconnect=False, stop_event=stop, timeout=5.0):
                    brain.handle_event(dict(ev))
                self.assertEqual(brain.stats["chat_events"], 1)
                self.assertEqual(brain.stats["voice_heard"], 1)
                self.assertEqual(brain.stats["alerts"], 1)
                self.assertEqual(brain.stats["tts_requests"], 1)
                self.assertEqual(brain.stats["tts_sent"], 4)
                self.assertEqual(brain.stats["replies_sent"], 3)
                self.assertGreaterEqual(brain.stats["barge_ins"], 2)
        finally:
            self.cluster.state.events[:] = [e for e in self.cluster.state.events if e["seq"] <= 4]

        methods = {m for m, _ in self.cluster.state.rpc_calls}
        self.assertIn("companion.follow", methods)
        self.assertIn("debug.server_perf", methods)
        self.assertIn("companion.speak_audio", methods)

    def test_cli_companion_and_debug_subcommands(self) -> None:
        cli = TOOLS_DIR / "oalgomind_cli.py"
        base = ["--game-dir", str(self.game_dir)]
        cases = [
            ["companion", "spawn", "--preset", "kaira", "--name", "Kaira"],
            ["companion", "list"],
            ["companion", "say", "Ciao", "--name", "Kaira"],
            ["companion", "order", "seguimi", "--name", "Kaira"],
            ["companion", "voice", "status"],
            ["companion", "voice", "recent"],
            ["companion", "voice", "mute"],
            ["debug", "inspect", "0", "64", "0"],
            ["debug", "area", "--radius", "16"],
            ["debug", "perf"],
            ["debug", "logs", "--level", "WARN"],
        ]
        for sub_args in cases:
            r = _run_py(cli, [*base, *sub_args])
            self.assertEqual(r.returncode, 0, f"CLI {sub_args} failed: {r.stderr.decode('utf-8', errors='replace')} {r.stdout.decode('utf-8', errors='replace')}")
            self.assertTrue(json.loads(r.stdout.decode("utf-8"))["ok"], f"CLI {sub_args} returned ok=False")

        # companion speak (mocked TTS via OALGOMIND_TTS_CMD writing a synthetic sine WAV)
        import oalgomind_voice_io as voice_io

        with tempfile.TemporaryDirectory(prefix="oalgomind_cli_tts_") as tmp:
            helper = Path(tmp) / "fake_tts.py"
            helper.write_text(
                "import sys; from pathlib import Path; "
                f"sys.path.insert(0, {str(TOOLS_DIR)!r}); "
                "import oalgomind_voice_io as v; "
                "Path(sys.argv[1]).write_bytes(v.generate_sine_wav(440.0, 0.1, 16000, 0.2))\n",
                encoding="utf-8",
            )
            fake_cmd = f'"{sys.executable}" "{helper}" "{{output}}"'
            r_spk = _run_py(
                cli,
                [*base, "companion", "speak", "Test voce", "--tts", "custom", "--chat"],
                env={"OALGOMIND_TTS_CMD": fake_cmd},
            )
            self.assertEqual(r_spk.returncode, 0, r_spk.stderr.decode("utf-8", errors="replace"))
            spk_data = json.loads(r_spk.stdout.decode("utf-8"))
            self.assertTrue(spk_data["ok"])
            self.assertEqual(spk_data["backend"], "custom")
            self.assertTrue(spk_data["chat"]["ok"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
