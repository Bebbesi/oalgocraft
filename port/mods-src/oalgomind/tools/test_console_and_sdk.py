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
        self.assertGreaterEqual(len(mcp_names), 40)
        self.assertEqual(set(mcp_names), set(openai_names))
        self.assertEqual(set(mcp_names), set(anth_names))
        self.assertEqual(set(mcp_names), set(gem_names))
        self.assertEqual(set(mcp_names), set(tools_names))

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
        self.assertEqual(len(by_id[3]["result"]["tools"]), 52)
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


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
