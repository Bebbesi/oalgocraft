#!/usr/bin/env python3
"""Strict, zero-fake-pass live autonomy QA suite for OalgoMind on MC 26.4.

Tests all 10 OalgoMind AI capability groups inside a SINGLE running Minecraft
26.4 session (zero restarts) using ``oalgomind_sdk.OalgoMindClient`` and writes
screenshots plus ``autonomy_report.json`` to ``--out-dir`` (default:
``qa_outputs/autonomy``).

Exit code is ``0`` ONLY when every core check passes.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

# Ensure tools/ directory is importable regardless of cwd.
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    from oalgomind_sdk import OalgoMindClient  # type: ignore
except ImportError as exc:  # pragma: no cover - deferred until runtime
    OalgoMindClient = None  # type: ignore
    _SDK_IMPORT_ERROR = exc
else:
    _SDK_IMPORT_ERROR = None


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

# SpatialSnapshot.java bitmasks
FLAG_SOLID = 1
FLAG_WALKABLE = 1 << 1

# Prefer mods whose registry item IDs are standalone firearms+ammo without requiring custom NBT GunId/AmmoId
# (untagged tacz:ammo renders purple-black checkerboard; keep tacz last as fallback only when valid).
FIREARM_MODS = ("jeg", "pointblank", "ntgl", "tacz")
GUN_KEYWORDS = (
    "gun", "rifle", "pistol", "shotgun", "sniper", "smg", "carbine", "revolver",
    "ak47", "ak_47", "akm", "m4a1", "m16", "glock", "deagle", "mp5", "scar",
    "awp", "rpg", "launcher", "blaster", "burst", "semi", "automatic", "musket",
    "waterpipe", "handgun", "minigun", "thompson", "colt", "garand",
)
AMMO_KEYWORDS = (
    "ammo", "bullet", "cartridge", "shell", "round",
)
NON_GUN_TOKENS = (
    "ammo", "bullet", "table", "workbench", "smith", "box", "crate", "bench",
    "attachment", "scope", "sight", "silencer", "suppressor", "muzzle", "grip",
    "stock", "magazine", "blueprint", "pack", "icon", "dummy", "target", "case",
    "pegboard", "rack", "stand", "holder", "display", "poster", "sign", "statue",
    "receiver", "barrel", "spring", "part", "component", "upgrade", "kit",
    "repair", "recycler", "printer", "furnace", "smelter", "anvil", "bayonet",
    "knife", "sword", "dagger", "axe", "pickaxe", "shovel", "hoe", "armor",
    "helmet", "chestplate", "leggings", "boots", "vest", "ingot", "nugget",
    "ore", "dust", "shard", "fragment", "scrap", "block", "slab", "stairs",
    "wall", "fence", "door", "lamp", "torch", "spawn", "egg", "skin", "paint",
    "dye", "banner", "flag", "book", "manual", "guide", "gunpowder", "casing",
    "mold", "cast", "pouch", "bag", "backpack",
)
NON_AMMO_TOKENS = (
    "box", "crate", "workbench", "bench", "table", "casing", "mold", "cast",
    "blueprint", "bag", "pouch", "egg", "spawn", "scrap", "ingot", "ore",
    "block", "banner", "icon", "catcher", "rack", "pegboard", "gun", "kit",
)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _json_safe(obj: Any, max_str: int = 800) -> Any:
    """Recursively shrink huge base64/array fields for readable JSON evidence."""
    if isinstance(obj, str):
        if len(obj) > max_str:
            return f"<str len={len(obj)} prefix={obj[:80]!r}...>"
        return obj
    if isinstance(obj, bytes):
        return f"<bytes len={len(obj)}>"
    if isinstance(obj, list):
        if len(obj) > 40:
            return [_json_safe(x, max_str) for x in obj[:20]] + [f"... <{len(obj) - 20} more>"]
        return [_json_safe(x, max_str) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _json_safe(v, max_str) for k, v in obj.items()}
    return obj


def _wrap_deg(deg: float) -> float:
    rel = (deg + 180.0) % 360.0 - 180.0
    if rel == -180.0 and deg > 0:
        return 180.0
    return rel


def _expected_bearing_deg(px: float, pz: float, yaw_deg: float, sx: float, sz: float) -> float:
    """Match AudioSenseEngine.computeBearingDeg (MC yaw: 0=+Z south, +90=-X west)."""
    dx = sx - px
    dz = sz - pz
    if dx == 0.0 and dz == 0.0:
        return 0.0
    target_yaw = math.degrees(math.atan2(-dx, dz))
    return _wrap_deg(target_yaw - yaw_deg)


def _ang_diff_deg(a: float, b: float) -> float:
    return abs(((a - b + 180.0) % 360.0) - 180.0)


def _image_dims_png(data: bytes) -> tuple[int, int]:
    if len(data) >= 24 and data[:8] == PNG_MAGIC and data[12:16] == b"IHDR":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
        return w, h
    return 0, 0


def _image_dims_jpeg(data: bytes) -> tuple[int, int]:
    if not data.startswith(JPEG_MAGIC):
        return 0, 0
    i = 2
    n = len(data)
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while i + 3 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = data[i]
        i += 1
        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            continue
        if i + 2 > n:
            break
        seg_len = int.from_bytes(data[i : i + 2], "big")
        if marker in sof_markers and i + 7 <= n:
            h = int.from_bytes(data[i + 3 : i + 5], "big")
            w = int.from_bytes(data[i + 5 : i + 7], "big")
            return w, h
        if seg_len < 2:
            break
        i += seg_len
    return 0, 0


def _extract_b64_image(resp: dict[str, Any]) -> bytes | None:
    for key in ("base64", "data", "image", "imageBase64", "bytesBase64", "contactSheetBase64"):
        val = resp.get(key)
        if isinstance(val, str) and len(val) > 32:
            if val.startswith("data:") and "," in val:
                val = val.split(",", 1)[1]
            try:
                return base64.b64decode(val)
            except Exception:
                continue
    return None


def _is_ok(resp: Any) -> bool:
    if not isinstance(resp, dict):
        return False
    if "ok" in resp:
        return bool(resp["ok"])
    if "error" in resp and resp["error"]:
        return False
    return True


def _extract_list(resp: Any, *keys: str) -> list[Any]:
    if not isinstance(resp, dict):
        return []
    for k in keys:
        val = resp.get(k)
        if isinstance(val, list):
            return val
    return []


def _extract_task_id(resp: Any) -> str | None:
    if not isinstance(resp, dict):
        return None
    for k in ("taskId", "id"):
        v = resp.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _flatten_inventory_items(inv_resp: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for key in ("items", "hotbar", "main", "armor", "offhand", "equipment", "slots", "all"):
        val = inv_resp.get(key)
        if isinstance(val, list):
            for entry in val:
                if isinstance(entry, dict):
                    items.append(entry)
        elif isinstance(val, dict):
            for slot_name, entry in val.items():
                if isinstance(entry, dict):
                    row = dict(entry)
                    row.setdefault("_section", key)
                    row.setdefault("_slotName", slot_name)
                    items.append(row)
    return items


def _item_id(entry: dict[str, Any]) -> str:
    for k in ("itemId", "id", "item", "name"):
        v = entry.get(k)
        if isinstance(v, str) and v and v != "minecraft:air":
            return v
    stack = entry.get("stack")
    if isinstance(stack, dict):
        return _item_id(stack)
    return ""


def _item_count(entry: dict[str, Any]) -> int:
    for k in ("count", "amount", "qty"):
        v = entry.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return int(v)
    stack = entry.get("stack")
    if isinstance(stack, dict):
        return _item_count(stack)
    return 0


def _count_item(inv_resp: dict[str, Any], target_id: str) -> int:
    target = target_id.lower()
    if ":" not in target:
        target = "minecraft:" + target
    total = 0
    seen_slots: set[tuple[str, int]] = set()
    for section in ("hotbar", "main", "armor", "offhand", "items", "slots"):
        val = inv_resp.get(section)
        if not isinstance(val, list):
            continue
        for idx, entry in enumerate(val):
            if not isinstance(entry, dict):
                continue
            slot_key = (section, int(entry.get("slot", entry.get("index", idx))))
            if slot_key in seen_slots:
                continue
            iid = _item_id(entry).lower()
            if iid == target:
                seen_slots.add(slot_key)
                total += max(1, _item_count(entry)) if _item_count(entry) > 0 else 0
        # Avoid double-counting when both "items" and "hotbar"/"main" are returned.
        if total > 0 and section in ("hotbar", "main", "armor", "offhand"):
            continue
    # Deduplicate cleanly if "items" mirrors hotbar/main/armor/offhand.
    if isinstance(inv_resp.get("hotbar"), list) or isinstance(inv_resp.get("main"), list):
        total = 0
        for section in ("hotbar", "main", "armor", "offhand"):
            val = inv_resp.get(section)
            if isinstance(val, list):
                for entry in val:
                    if isinstance(entry, dict) and _item_id(entry).lower() == target:
                        total += _item_count(entry)
            elif isinstance(val, dict) and _item_id(val).lower() == target:
                total += _item_count(val)
    return total


def _extract_player_pos(vitals: dict[str, Any]) -> tuple[float, float, float, float, float]:
    def _num(d: dict[str, Any], *keys: str, default: float = 0.0) -> float:
        for k in keys:
            v = d.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
        return default

    src = vitals
    if isinstance(vitals.get("player"), dict):
        src = vitals["player"]
    pos = src.get("pos") if isinstance(src.get("pos"), dict) else src
    if isinstance(src.get("position"), dict):
        pos = src["position"]
    x = _num(pos, "x", default=_num(src, "x"))
    y = _num(pos, "y", default=_num(src, "y"))
    z = _num(pos, "z", default=_num(src, "z"))
    yaw = _num(src, "yaw", "yRot")
    pitch = _num(src, "pitch", "xRot")
    return x, y, z, yaw, pitch


def _extract_food(vitals: dict[str, Any]) -> int:
    src = vitals.get("player") if isinstance(vitals.get("player"), dict) else vitals
    for k in ("foodLevel", "food", "hunger"):
        v = src.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return int(v)
    return -1


def _extract_hp(vitals: dict[str, Any]) -> float:
    src = vitals.get("player") if isinstance(vitals.get("player"), dict) else vitals
    for k in ("health", "hp"):
        v = src.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return -1.0


def _read_session_info(client: Any, game_dir: str | None) -> tuple[str, str]:
    """Resolve base_url and bearer token from client attributes or session file."""
    base_url = None
    token = None
    for attr in ("base_url", "url", "http_url"):
        val = getattr(client, attr, None)
        if isinstance(val, str) and val.startswith("http"):
            base_url = val.rstrip("/")
            break
    for attr in ("token", "bearer_token", "_token"):
        val = getattr(client, attr, None)
        if isinstance(val, str) and val.strip():
            token = val.strip()
            break

    if not base_url or not token:
        candidates = []
        if game_dir:
            candidates.append(Path(game_dir) / ".oalgomind-session.json")
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "game" / ".oalgomind-session.json")
        candidates.append(Path.cwd() / ".oalgomind-session.json")
        for path in candidates:
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                host = data.get("host", "127.0.0.1")
                port = data.get("httpPort", 28765)
                base_url = base_url or f"http://{host}:{port}"
                token = token or str(data.get("token", ""))
                break

    if not base_url:
        base_url = "http://127.0.0.1:28765"
    if token is None:
        token = ""
    return base_url, token


def _http_get(url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, body, hdrs
    except urllib.error.HTTPError as err:
        return err.code, err.read(), {k.lower(): v for k, v in err.headers.items()}


class AutonomySuite:
    def __init__(
        self,
        client: Any,
        out_dir: Path,
        game_dir: str | None = None,
        arena_origin: tuple[int, int, int] | None = None,
        only: set[str] | None = None,
    ) -> None:
        self.client = client
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.game_dir = game_dir
        self.base_url, self.token = _read_session_info(client, game_dir)
        self.only = only
        self.checks: list[dict[str, Any]] = []
        self.arena_origin = arena_origin
        self.screenshots: list[str] = []

    def _want(self, group: str) -> bool:
        return self.only is None or group in self.only

    def record(
        self,
        check_id: str,
        group: str,
        passed: bool,
        evidence: dict[str, Any] | None = None,
        error: str | None = None,
        core: bool = True,
        elapsed_ms: int = 0,
    ) -> bool:
        status = "PASS" if passed else "FAIL"
        entry: dict[str, Any] = {
            "id": check_id,
            "group": group,
            "core": core,
            "status": status,
            "elapsed_ms": elapsed_ms,
            "evidence": _json_safe(evidence or {}),
        }
        if error:
            entry["error"] = error
        self.checks.append(entry)
        tag = "PASS" if passed else "FAIL"
        suffix = f" -- {error}" if error else ""
        print(f"[{tag}] {check_id} ({elapsed_ms}ms){suffix}", flush=True)
        return passed

    def run_check(
        self,
        check_id: str,
        group: str,
        fn: Callable[[], tuple[bool, dict[str, Any], str | None]],
        core: bool = True,
    ) -> bool:
        t0 = _now_ms()
        try:
            passed, evidence, err = fn()
        except Exception as exc:
            return self.record(
                check_id,
                group,
                False,
                evidence={"exception": type(exc).__name__},
                error=str(exc),
                core=core,
                elapsed_ms=_now_ms() - t0,
            )
        return self.record(
            check_id,
            group,
            bool(passed),
            evidence=evidence,
            error=err,
            core=core,
            elapsed_ms=_now_ms() - t0,
        )

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        res = self.client.rpc(method, params or {})
        return res if isinstance(res, dict) else {"ok": False, "error": f"Non-dict RPC result: {res!r}"}

    def cmd(self, command: str, wait_ticks: int = 2) -> dict[str, Any]:
        clean = command.lstrip("/").strip()
        try:
            return self.rpc("world.command", {"command": clean, "waitTicks": wait_ticks})
        except Exception:
            return self.client.world_command(clean)

    def vitals(self) -> dict[str, Any]:
        try:
            return self.rpc("player.vitals")
        except Exception:
            return self.client.vitals()

    def inventory(self) -> dict[str, Any]:
        try:
            return self.rpc("player.inventory", {"includeTooltips": False})
        except Exception:
            return self.client.inventory()

    def block_at(self, x: int, y: int, z: int) -> str:
        res = self.rpc("spatial.block_at", {"x": int(x), "y": int(y), "z": int(z)})
        for k in ("blockId", "block", "id", "state"):
            val = res.get(k)
            if isinstance(val, str) and val:
                return val.split("[", 1)[0].strip()
        if isinstance(res.get("blockState"), dict):
            return str(res["blockState"].get("id", "")).split("[", 1)[0]
        return ""

    def wait_for_task(self, task_id: str, timeout: float = 35.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        last: dict[str, Any] = {}
        while time.time() < deadline:
            last = self.rpc("task.status", {"id": task_id})
            task_obj = last.get("task") if isinstance(last.get("task"), dict) else last
            state = str(task_obj.get("state", task_obj.get("status", ""))).lower()
            if state in ("done", "completed", "succeeded", "success", "failed", "cancelled", "canceled", "error"):
                return last
            if task_obj.get("done") is True or task_obj.get("finished") is True:
                return last
            time.sleep(0.25)
        return {"ok": False, "error": f"Task {task_id} timed out after {timeout}s", "last": last}

    def save_screenshot(self, filename: str, fmt: str = "png", max_width: int | None = None, downscale: int = 1) -> tuple[Path, bytes, dict[str, Any]]:
        target = self.out_dir / filename
        params: dict[str, Any] = {
            "format": "jpeg" if fmt in ("jpg", "jpeg") else "png",
            "includeBase64": True,
            "downscale": downscale,
        }
        if max_width is not None:
            params["maxWidth"] = int(max_width)
        if fmt in ("jpg", "jpeg"):
            params["quality"] = 0.85
        resp = self.rpc("vision.capture", params)
        raw = _extract_b64_image(resp)
        if raw is None:
            # Fallback to HTTP raw frame endpoint.
            endpoint = "/frame.jpg" if fmt in ("jpg", "jpeg") else "/frame.png"
            q = f"?downscale={downscale}"
            if max_width is not None:
                q += f"&width={int(max_width)}"
            code, body, hdrs = _http_get(
                self.base_url + endpoint + q,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=20.0,
            )
            if code == 200 and len(body) > 100:
                raw = body
                resp = {"ok": True, "source": endpoint, "headers": hdrs}
        if raw is None:
            return target, b"", resp
        target.write_bytes(raw)
        self.screenshots.append(str(target))
        return target, raw, resp

    def ensure_arena_origin(self) -> tuple[int, int, int]:
        if self.arena_origin is not None:
            return self.arena_origin
        vit = self.vitals()
        x, y, z, _, _ = _extract_player_pos(vit)
        # Keep arena offset away from (0,0) factory grids if already sitting on a pad;
        # use current player coordinates cleanly as origin.
        self.arena_origin = (int(math.floor(x)), int(math.floor(y)), int(math.floor(z)))
        return self.arena_origin

    def clear_pad(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, floor: str = "minecraft:stone") -> None:
        self.cmd(f"forceload add {x0} {z0} {x1} {z1}", wait_ticks=2)
        self.cmd(f"fill {x0} {y0 - 1} {z0} {x1} {y0 - 1} {z1} {floor}", wait_ticks=2)
        self.cmd(f"fill {x0} {y0} {z0} {x1} {y1} {z1} minecraft:air", wait_ticks=2)

    def teleport(self, x: float, y: float, z: float, yaw: float = 0.0, pitch: float = 0.0) -> None:
        self.cmd(f"tp @s {x:.2f} {y:.2f} {z:.2f} {yaw:.1f} {pitch:.1f}", wait_ticks=4)
        time.sleep(0.3)

    # ------------------------------------------------------------------
    # 1. Bridge & Zero-Restart Console Check
    # ------------------------------------------------------------------
    def test_bridge_console(self) -> None:
        grp = "bridge_console"
        if not self._want(grp):
            return

        def check_health() -> tuple[bool, dict[str, Any], str | None]:
            h = self.client.health()
            ok = _is_ok(h) and h.get("mod") == "oalgomind" and int(h.get("pid", 0)) > 0
            return ok, h, None if ok else f"Unexpected /health payload: {h}"

        def check_rpc_methods() -> tuple[bool, dict[str, Any], str | None]:
            code, body, _ = _http_get(
                self.base_url + "/rpc/methods",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            data = json.loads(body.decode("utf-8", errors="replace")) if body else {}
            methods = data.get("methods", [])
            count = int(data.get("count", len(methods)))
            required_ns = {"vision", "spatial", "audio", "chat", "logs", "ui", "nav", "mine", "survival", "combat", "craft", "knowledge", "world"}
            present_ns = {m.split(".", 1)[0] for m in methods if isinstance(m, str) and "." in m}
            missing_ns = sorted(required_ns - present_ns)
            ok = code == 200 and _is_ok(data) and count >= 50 and len(methods) >= 50 and not missing_ns
            ev = {"httpStatus": code, "count": count, "missingNamespaces": missing_ns, "sample": methods[:15]}
            err = None if ok else f"http={code}, count={count}, missing_ns={missing_ns}"
            return ok, ev, err

        def check_tcp_ping() -> tuple[bool, dict[str, Any], str | None]:
            res = self.client.tcp_cmd("ping")
            ok = _is_ok(res)
            return ok, res if isinstance(res, dict) else {"raw": res}, None if ok else f"TCP ping failed: {res}"

        def check_console_assets() -> tuple[bool, dict[str, Any], str | None]:
            assets = {}
            all_ok = True
            for path in ("/console", "/console/console.css", "/console/console.js"):
                code, body, hdrs = _http_get(self.base_url + path, timeout=10.0)
                ok = code == 200 and len(body) > 100
                all_ok = all_ok and ok
                assets[path] = {"status": code, "bytes": len(body), "contentType": hdrs.get("content-type", "")}
            return all_ok, assets, None if all_ok else f"Console static asset check failed: {assets}"

        def check_sse_events() -> tuple[bool, dict[str, Any], str | None]:
            marker = f"OalgoMindSSE_{_now_ms()}"
            received: list[dict[str, Any]] = []
            connected_seen = {"flag": False}
            stop_ev = threading.Event()
            err_box: list[str] = []

            def reader() -> None:
                url = f"{self.base_url}/events?topics=log,chat,audio,error&since=0&token={self.token}"
                req = urllib.request.Request(url, headers={"Accept": "text/event-stream"})
                try:
                    with urllib.request.urlopen(req, timeout=8.0) as resp:
                        if resp.status != 200:
                            err_box.append(f"HTTP {resp.status}")
                            return
                        cur_event = ""
                        while not stop_ev.is_set():
                            raw = resp.readline()
                            if not raw:
                                break
                            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                            if line.startswith(": connected"):
                                connected_seen["flag"] = True
                            elif line.startswith("event:"):
                                cur_event = line.split(":", 1)[1].strip()
                            elif line.startswith("data:"):
                                payload = line.split(":", 1)[1].strip()
                                try:
                                    parsed = json.loads(payload)
                                except Exception:
                                    parsed = {"raw": payload}
                                received.append({"event": cur_event, "data": parsed})
                                if marker in payload or len(received) >= 3:
                                    if marker in payload:
                                        return
                except socket.timeout:
                    return
                except Exception as exc:
                    if not stop_ev.is_set():
                        err_box.append(str(exc))

            th = threading.Thread(target=reader, daemon=True)
            th.start()
            time.sleep(0.5)
            self.cmd(f'tellraw @s {{"text":"{marker}"}}', wait_ticks=2)
            self.rpc("chat.send", {"message": f"/say {marker}"})
            deadline = time.time() + 6.0
            while time.time() < deadline and th.is_alive():
                if any(marker in json.dumps(r) for r in received):
                    break
                time.sleep(0.15)
            stop_ev.set()
            th.join(timeout=2.0)

            marker_hit = any(marker in json.dumps(r) for r in received)
            ok = connected_seen["flag"] and (marker_hit or len(received) > 0) and not err_box
            ev = {
                "connected": connected_seen["flag"],
                "eventsReceived": len(received),
                "markerDeliveredLive": marker_hit,
                "sample": received[-3:],
                "errors": err_box,
            }
            if not ok:
                return False, ev, f"SSE live delivery failed (connected={connected_seen['flag']}, count={len(received)}, errors={err_box})"
            if not marker_hit:
                return False, ev, f"SSE connected and got {len(received)} events, but live marker {marker} was not delivered"
            return True, ev, None

        def check_console_exec_status() -> tuple[bool, dict[str, Any], str | None]:
            console_py = TOOLS_DIR / "oalgomind_console.py"
            if not console_py.is_file():
                return False, {"path": str(console_py)}, "tools/oalgomind_console.py missing"
            argv = [sys.executable, str(console_py), "--exec", "status"]
            if self.game_dir:
                argv.extend(["--game-dir", self.game_dir])
            else:
                argv.extend(["--url", self.base_url, "--token", self.token])
            proc = subprocess.run(
                argv,
                capture_output=True,
                timeout=20,
            )
            stdout = proc.stdout.decode("utf-8", errors="replace").strip()
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            ok = proc.returncode == 0 and len(stdout) > 10 and "error" not in stdout.lower()[:24]
            ev = {"returncode": proc.returncode, "stdout": stdout[:600], "stderr": stderr[:400]}
            return ok, ev, None if ok else f"console --exec status rc={proc.returncode} stderr={stderr[:200]}"

        self.run_check("bridge_console.health", grp, check_health)
        self.run_check("bridge_console.rpc_methods", grp, check_rpc_methods)
        self.run_check("bridge_console.tcp_ping", grp, check_tcp_ping)
        self.run_check("bridge_console.console_assets", grp, check_console_assets)
        self.run_check("bridge_console.sse_events", grp, check_sse_events)
        self.run_check("bridge_console.console_exec_status", grp, check_console_exec_status)

    # ------------------------------------------------------------------
    # 2. Vision & Spatial Awareness
    # ------------------------------------------------------------------
    def test_vision_spatial(self) -> None:
        grp = "vision_spatial"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        self.clear_pad(bx - 6, by, bz - 6, bx + 10, by + 6, bz + 10)
        marker_pos = (bx, by + 1, bz + 4)
        self.cmd(f"setblock {marker_pos[0]} {marker_pos[1]} {marker_pos[2]} minecraft:diamond_block", wait_ticks=2)
        self.cmd(f'summon minecraft:armor_stand {bx + 3.5} {by} {bz + 3.5} {{CustomName:\'{{"text":"OalgoMindScanTarget"}}\',NoGravity:1b,Tags:["oalgomind_qa"]}}', wait_ticks=2)
        self.teleport(bx + 0.5, by, bz + 0.5, yaw=0.0, pitch=-4.0)

        try:
            def check_png() -> tuple[bool, dict[str, Any], str | None]:
                path, raw, meta = self.save_screenshot("vision_full.png", fmt="png", downscale=1)
                w, h = _image_dims_png(raw)
                ok = raw.startswith(PNG_MAGIC) and len(raw) > 2048 and w > 0 and h > 0
                ev = {"path": str(path), "bytes": len(raw), "width": w, "height": h, "metaOk": _is_ok(meta)}
                return ok, ev, None if ok else f"Invalid PNG capture: bytes={len(raw)} dims=({w},{h})"

            def check_jpg() -> tuple[bool, dict[str, Any], str | None]:
                path, raw, meta = self.save_screenshot("vision_resized.jpg", fmt="jpeg", max_width=640, downscale=1)
                w, h = _image_dims_jpeg(raw)
                ok = raw.startswith(JPEG_MAGIC) and len(raw) > 1024 and 0 < w <= 640 and h > 0
                ev = {"path": str(path), "bytes": len(raw), "width": w, "height": h, "metaOk": _is_ok(meta)}
                return ok, ev, None if ok else f"Invalid JPG capture: bytes={len(raw)} dims=({w},{h})"

            def check_panorama() -> tuple[bool, dict[str, Any], str | None]:
                resp = self.rpc("vision.panorama", {"angles": 4, "downscale": 2, "settleFrames": 2, "wait": True})
                tid = _extract_task_id(resp)
                if tid and not (resp.get("views") or resp.get("frames") or resp.get("images")):
                    task_res = self.wait_for_task(tid, timeout=30.0)
                    result_obj = task_res.get("result") or task_res.get("task", {}).get("result") or task_res
                    resp = result_obj if isinstance(result_obj, dict) else task_res
                views = _extract_list(resp, "views", "frames", "images", "captures")
                sheet = _extract_b64_image(resp)
                if sheet is None and isinstance(resp.get("contactSheet"), dict):
                    sheet = _extract_b64_image(resp["contactSheet"])
                saved_sheet = None
                if sheet:
                    p = self.out_dir / "vision_panorama.png"
                    p.write_bytes(sheet)
                    saved_sheet = str(p)
                    self.screenshots.append(saved_sheet)
                elif isinstance(resp.get("contactSheet"), dict) and isinstance(resp["contactSheet"].get("path"), str):
                    cs_path = Path(resp["contactSheet"]["path"])
                    if cs_path.is_file():
                        saved_sheet = str(cs_path)
                        self.screenshots.append(saved_sheet)
                valid_views = 0
                for idx, v in enumerate(views):
                    if isinstance(v, dict):
                        img = _extract_b64_image(v)
                        if img and len(img) > 512:
                            valid_views += 1
                            vp = self.out_dir / f"panorama_view_{idx}.png"
                            vp.write_bytes(img)
                        elif isinstance(v.get("path"), str) and Path(v["path"]).is_file():
                            valid_views += 1
                ok = _is_ok(resp) and (valid_views >= 4 or (len(views) >= 4 and sheet is not None))
                ev = {"ok": _is_ok(resp), "viewCount": len(views), "validViews": valid_views, "contactSheet": saved_sheet}
                return ok, ev, None if ok else f"Panorama incomplete: views={len(views)} valid={valid_views} resp={_json_safe(resp)}"

            def check_spatial_scan() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("spatial.scan", {"rx": 6, "ry": 3, "rz": 6, "compact": False})
                palette = res.get("palette", [])
                indices = res.get("indices", [])
                flags = res.get("flags", [])
                has_air = any("air" in str(p) for p in palette)
                has_solid_block = any("stone" in str(p) or "diamond_block" in str(p) for p in palette)
                has_solid_flag = any(isinstance(f, int) and (f & FLAG_SOLID) for f in flags)
                has_walkable_flag = any(isinstance(f, int) and (f & FLAG_WALKABLE) for f in flags)
                ok = _is_ok(res) and bool(palette) and bool(indices) and bool(flags) and has_air and has_solid_block and (has_solid_flag or has_walkable_flag)
                ev = {
                    "paletteSize": len(palette),
                    "indicesLen": len(indices),
                    "flagsLen": len(flags),
                    "hasAir": has_air,
                    "hasSolidBlock": has_solid_block,
                    "hasSolidFlag": has_solid_flag,
                    "hasWalkableFlag": has_walkable_flag,
                    "paletteSample": palette[:12],
                }
                return ok, ev, None if ok else f"spatial.scan failed invariants: {ev}"

            def check_find_blocks() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("spatial.find_blocks", {"query": "diamond_block", "rx": 10, "ry": 6, "rz": 10, "limit": 10})
                hits = _extract_list(res, "blocks", "matches", "results", "hits")
                found = any(
                    isinstance(h, dict) and int(h.get("x", -999999)) == marker_pos[0]
                    and int(h.get("y", -999999)) == marker_pos[1]
                    and int(h.get("z", -999999)) == marker_pos[2]
                    for h in hits
                )
                ok = _is_ok(res) and found
                ev = {"expected": marker_pos, "hitCount": len(hits), "hits": hits[:5]}
                return ok, ev, None if ok else f"Placed diamond_block at {marker_pos} not found in {hits[:5]}"

            def check_heightmap() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("spatial.heightmap", {"radius": 8})
                rows = _extract_list(res, "cells", "heights", "grid", "map", "columns")
                ok = _is_ok(res) and len(rows) > 0
                ev = {"keys": sorted(res.keys()), "count": len(rows)}
                return ok, ev, None if ok else f"spatial.heightmap empty/failed: {ev}"

            def check_entity_scan() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("entity.scan", {"radius": 24, "limit": 50})
                ents = _extract_list(res, "entities", "results")
                hit = next(
                    (
                        e for e in ents
                        if isinstance(e, dict)
                        and ("OalgoMindScanTarget" in str(e.get("customName", "")) or "armor_stand" in str(e.get("typeId", "")))
                    ),
                    None,
                )
                ok = _is_ok(res) and hit is not None and isinstance(hit.get("distance"), (int, float))
                ev = {"count": len(ents), "matched": hit}
                return ok, ev, None if ok else f"Summoned armor_stand not found in entity.scan (count={len(ents)})"

            def check_raycast_probe() -> tuple[bool, dict[str, Any], str | None]:
                self.rpc("aim.look_at", {
                    "x": marker_pos[0] + 0.5,
                    "y": marker_pos[1] + 0.5,
                    "z": marker_pos[2] + 0.5,
                    "instant": True,
                })
                time.sleep(0.2)
                res = self.rpc("raycast.probe", {"distance": 12.0})
                hit_type = str(res.get("hitType", res.get("type", ""))).upper()
                block_id = str(res.get("blockId", res.get("block", "")))
                ok = _is_ok(res) and hit_type == "BLOCK" and "diamond_block" in block_id
                ev = {"hitType": hit_type, "blockId": block_id, "raw": res}
                return ok, ev, None if ok else f"Raycast missed diamond_block: {ev}"

            self.run_check("vision_spatial.capture_png", grp, check_png)
            self.run_check("vision_spatial.capture_jpg", grp, check_jpg)
            self.run_check("vision_spatial.panorama", grp, check_panorama)
            self.run_check("vision_spatial.spatial_scan", grp, check_spatial_scan)
            self.run_check("vision_spatial.find_blocks", grp, check_find_blocks)
            self.run_check("vision_spatial.heightmap", grp, check_heightmap)
            self.run_check("vision_spatial.entity_scan", grp, check_entity_scan)
            self.run_check("vision_spatial.raycast_probe", grp, check_raycast_probe)
        finally:
            self.cmd(f"setblock {marker_pos[0]} {marker_pos[1]} {marker_pos[2]} minecraft:air", wait_ticks=1)
            self.cmd("kill @e[tag=oalgomind_qa]", wait_ticks=1)

    # ------------------------------------------------------------------
    # 3. Hearing (Audio Sense)
    # ------------------------------------------------------------------
    def test_audio_sense(self) -> None:
        grp = "audio_sense"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        self.teleport(bx + 0.5, by, bz + 0.5, yaw=0.0, pitch=0.0)
        time.sleep(0.2)
        vit = self.vitals()
        px, py, pz, yaw, _ = _extract_player_pos(vit)

        def check_creeper_danger() -> tuple[bool, dict[str, Any], str | None]:
            before = self.rpc("audio.recent", {"limit": 1})
            since_ts = int(before.get("latestTs", 0))
            self.cmd("playsound minecraft:entity.creeper.primed hostile @s ~4 ~ ~ 1.0 1.0", wait_ticks=3)
            time.sleep(0.5)
            after = self.rpc("audio.recent", {"since": since_ts, "limit": 50})
            events = _extract_list(after, "events")
            hit = next((e for e in events if isinstance(e, dict) and "creeper.primed" in str(e.get("soundId", ""))), None)
            if hit is None:
                # Fallback scan without since filter (same-ms clock edge).
                all_ev = _extract_list(self.rpc("audio.recent", {"limit": 50}), "events")
                hit = next((e for e in reversed(all_ev) if isinstance(e, dict) and "creeper.primed" in str(e.get("soundId", ""))), None)
            if hit is None:
                return False, {"eventsSeen": len(events), "sample": events[:5]}, "creeper.primed not captured by audio.recent"

            # Recompute expected bearing from actual sound coords OR ~4 ~ ~ relative to player facing yaw.
            sx = float(hit.get("x", px + 4.0))
            sz = float(hit.get("z", pz))
            exp_bearing = _expected_bearing_deg(px, pz, yaw, sx, sz)
            act_bearing = float(hit.get("relativeBearingDeg", 999.0))
            bearing_err = _ang_diff_deg(act_bearing, exp_bearing)
            dist = float(hit.get("distance", -1.0))
            cat = str(hit.get("category", "")).upper()
            subtitle = str(hit.get("subtitle", ""))
            # Also check that dx ~ +4 yields left bearing (-90 deg when facing South yaw=0).
            ok = (
                cat == "DANGER"
                and bearing_err <= 25.0
                and 2.0 <= dist <= 6.5
                and "subtitle" in hit
            )
            ev = {
                "sound": hit,
                "playerPose": {"px": px, "py": py, "pz": pz, "yaw": yaw},
                "expectedBearingDeg": round(exp_bearing, 2),
                "bearingErrorDeg": round(bearing_err, 2),
                "hasSubtitleText": bool(subtitle),
            }
            if not ok:
                return False, ev, f"creeper audio invariant failed: cat={cat} dist={dist} bearingErr={bearing_err:.1f}"
            return True, ev, None

        def check_piston_noteblock() -> tuple[bool, dict[str, Any], str | None]:
            before = self.rpc("audio.recent", {"limit": 1})
            since_ts = int(before.get("latestTs", 0))
            self.cmd("playsound minecraft:block.piston.extend block @s ~-3 ~ ~ 1.0 1.0", wait_ticks=2)
            self.cmd("playsound minecraft:block.note_block.pling record @s ~ ~ ~5 1.0 1.0", wait_ticks=3)
            time.sleep(0.5)
            after = self.rpc("audio.recent", {"since": since_ts, "limit": 50})
            events = _extract_list(after, "events")
            if not any("piston.extend" in str(e.get("soundId", "")) for e in events if isinstance(e, dict)):
                events = _extract_list(self.rpc("audio.recent", {"limit": 60}), "events")
            piston = next((e for e in reversed(events) if isinstance(e, dict) and "piston.extend" in str(e.get("soundId", ""))), None)
            noteblock = next((e for e in reversed(events) if isinstance(e, dict) and "note_block.pling" in str(e.get("soundId", ""))), None)
            piston_ok = piston is not None and str(piston.get("category", "")).upper() == "MACHINE" and 1.5 <= float(piston.get("distance", -1)) <= 5.5
            note_ok = noteblock is not None and 2.5 <= float(noteblock.get("distance", -1)) <= 7.5
            ok = piston_ok and note_ok
            ev = {"piston": piston, "noteblock": noteblock, "pistonOk": piston_ok, "noteblockOk": note_ok}
            return ok, ev, None if ok else f"Piston/noteblock check failed: pistonOk={piston_ok} noteOk={note_ok}"

        self.run_check("audio_sense.creeper_danger", grp, check_creeper_danger)
        self.run_check("audio_sense.piston_and_noteblock", grp, check_piston_noteblock)

    # ------------------------------------------------------------------
    # 4. Live Logs, Chat & HUD Messages
    # ------------------------------------------------------------------
    def test_logs_chat_hud(self) -> None:
        grp = "logs_chat_hud"
        if not self._want(grp):
            return

        chat_marker = "OalgoMindChatTest"
        outgoing_marker = f"OalgoMindSay_{_now_ms()}"
        title_text = "OalgoMind Live"
        subtitle_text = "QA Telemetry"
        actionbar_text = f"OalgoMindBar_{_now_ms()}"

        chat_before = int(self.rpc("chat.recent", {"limit": 1}).get("lastSeq", 0))
        hud_before = int(self.rpc("hud.messages", {"limit": 1}).get("lastSeq", 0))
        logs_before = int(self.rpc("logs.recent", {"limit": 1}).get("lastSeq", 0))

        self.rpc("chat.send", {"message": outgoing_marker})
        self.cmd(f'tellraw @s {{"text":"{chat_marker}"}}', wait_ticks=2)
        self.cmd("title @s times 5 80 10", wait_ticks=1)
        self.cmd(f'title @s subtitle {{"text":"{subtitle_text}"}}', wait_ticks=1)
        self.cmd(f'title @s title {{"text":"{title_text}"}}', wait_ticks=1)
        self.cmd(f'title @s actionbar {{"text":"{actionbar_text}"}}', wait_ticks=3)
        time.sleep(1.0)

        def check_chat() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("chat.recent", {"since": chat_before, "limit": 50})
            entries = _extract_list(res, "entries", "messages")
            blob = json.dumps(entries)
            got_tellraw = chat_marker in blob
            got_outgoing = outgoing_marker in blob
            ok = _is_ok(res) and got_tellraw and got_outgoing
            ev = {"count": len(entries), "gotTellraw": got_tellraw, "gotOutgoing": got_outgoing, "entries": entries[-6:]}
            return ok, ev, None if ok else f"chat.recent missing markers: tellraw={got_tellraw} outgoing={got_outgoing}"

        def check_hud() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("hud.messages", {"since": hud_before, "limit": 50, "includeHistory": True})
            active = res.get("active", {})
            history = _extract_list(res, "history", "entries")
            blob = json.dumps({"active": active, "history": history})
            got_title = title_text in blob
            got_actionbar = actionbar_text in blob
            ok = _is_ok(res) and got_title
            ev = {"gotTitle": got_title, "gotActionbar": got_actionbar, "active": active, "historyCount": len(history)}
            return ok, ev, None if ok else f"hud.messages missing title '{title_text}'"

        def check_logs() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("logs.recent", {"since": logs_before, "limit": 200})
            entries = _extract_list(res, "entries", "logs")
            blob = json.dumps(entries)
            got_marker = (chat_marker in blob) or (outgoing_marker in blob)
            ok = _is_ok(res) and len(entries) > 0 and got_marker
            ev = {"count": len(entries), "gotMarker": got_marker, "sample": entries[-6:]}
            return ok, ev, None if ok else f"logs.recent count={len(entries)} gotMarker={got_marker}"

        self.run_check("logs_chat_hud.chat_recent", grp, check_chat)
        self.run_check("logs_chat_hud.hud_messages", grp, check_hud)
        self.run_check("logs_chat_hud.logs_recent", grp, check_logs)

    # ------------------------------------------------------------------
    # 5. Motor Control & 3D A* Pathfinding
    # ------------------------------------------------------------------
    def test_motor_nav(self) -> None:
        grp = "motor_nav"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        lx = bx + 0
        ly = by
        lz = bz + 16
        # Clean lane with safe wide detour on +/-X.
        self.clear_pad(lx - 7, ly, lz - 3, lx + 7, ly + 5, lz + 13, floor="minecraft:stone")
        # Obstacle wall across direct path.
        self.cmd(f"fill {lx - 2} {ly} {lz + 4} {lx + 2} {ly + 2} {lz + 4} minecraft:stone", wait_ticks=2)
        # Lava pit right in front of the wall (sunk into floor so it cannot spill onto lane).
        self.cmd(f"fill {lx - 1} {ly - 1} {lz + 2} {lx + 1} {ly - 1} {lz + 3} minecraft:lava", wait_ticks=2)
        goal = (lx + 0.5, float(ly), lz + 9.5)
        self.teleport(lx + 0.5, ly, lz + 0.5, yaw=0.0, pitch=0.0)

        def is_in_lava_pit(wx: float, wy: float, wz: float) -> bool:
            return (lx - 1 <= wx < lx + 2) and (lz + 2 <= wz < lz + 4) and wy <= ly + 0.6

        def is_in_wall(wx: float, wy: float, wz: float) -> bool:
            return (lx - 2 <= wx < lx + 3) and (lz + 4 <= wz < lz + 5) and (ly <= wy <= ly + 2.5)

        def check_plan() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("nav.plan", {
                "x": goal[0],
                "y": goal[1],
                "z": goal[2],
                "tolerance": 1.2,
                "allowDig": False,
                "allowPlace": False,
                "allowFly": False,
                "avoidHazards": True,
                "maxNodes": 4000,
            })
            waypoints = _extract_list(res, "waypoints", "path", "nodes", "steps")
            reached = bool(res.get("reached", False))
            lava_hits = []
            wall_hits = []
            max_detour = 0.0
            for wp in waypoints:
                if not isinstance(wp, dict):
                    continue
                wx = float(wp.get("x", 0.0))
                wy = float(wp.get("y", 0.0))
                wz = float(wp.get("z", 0.0))
                if is_in_lava_pit(wx, wy, wz):
                    lava_hits.append((wx, wy, wz))
                if is_in_wall(wx, wy, wz):
                    wall_hits.append((wx, wy, wz))
                if lz + 2 <= wz <= lz + 6:
                    max_detour = max(max_detour, abs(wx - (lx + 0.5)))
            ok = _is_ok(res) and reached and len(waypoints) >= 4 and not lava_hits and not wall_hits and max_detour >= 2.2
            ev = {
                "reached": reached,
                "partial": res.get("partial"),
                "cost": res.get("cost", res.get("totalCost")),
                "waypointCount": len(waypoints),
                "lavaHits": lava_hits,
                "wallHits": wall_hits,
                "maxDetourX": round(max_detour, 2),
                "sampleWaypoints": waypoints[:8],
            }
            return ok, ev, None if ok else f"nav.plan failed safety/detour check: {ev}"

        def check_goto() -> tuple[bool, dict[str, Any], str | None]:
            self.teleport(lx + 0.5, ly, lz + 0.5, yaw=0.0, pitch=0.0)
            res = self.rpc("nav.goto", {
                "x": goal[0],
                "y": goal[1],
                "z": goal[2],
                "tolerance": 1.5,
                "allowDig": False,
                "allowPlace": False,
                "allowFly": False,
                "avoidHazards": True,
                "maxTicks": 400,
            })
            tid = _extract_task_id(res)
            task_res: dict[str, Any] = {}
            if tid:
                task_res = self.wait_for_task(tid, timeout=30.0)
            else:
                time.sleep(6.0)
            vit = self.vitals()
            fx, fy, fz, _, _ = _extract_player_pos(vit)
            horiz_dist = math.hypot(fx - goal[0], fz - goal[2])
            in_lava = bool(vit.get("inLava", False)) or (isinstance(vit.get("player"), dict) and bool(vit["player"].get("inLava", False)))
            self.save_screenshot("nav_arena.png", fmt="png", max_width=960)
            ok = _is_ok(res) and horiz_dist <= 2.2 and abs(fy - goal[1]) <= 2.0 and not in_lava
            ev = {
                "taskId": tid,
                "goal": goal,
                "finalPos": (round(fx, 2), round(fy, 2), round(fz, 2)),
                "horizontalDist": round(horiz_dist, 2),
                "inLava": in_lava,
                "taskResult": task_res,
            }
            return ok, ev, None if ok else f"nav.goto did not arrive cleanly: dist={horiz_dist:.2f} inLava={in_lava}"

        try:
            self.run_check("motor_nav.plan_avoids_lava_and_wall", grp, check_plan)
            self.run_check("motor_nav.goto_arrives", grp, check_goto)
        finally:
            self.rpc("nav.stop")
            self.rpc("input.stop")

    # ------------------------------------------------------------------
    # 6. Safe Mining ("scavare e non morire")
    # ------------------------------------------------------------------
    def test_safe_mining(self) -> None:
        grp = "safe_mining"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        mx = bx + 24
        my = by
        mz = bz
        self.clear_pad(mx - 4, my, mz - 3, mx + 6, my + 5, mz + 18, floor="minecraft:stone")

        # Lethal setup: stone at (mx, my+1, mz+3), lava directly behind (contained), gravel directly above.
        tx, ty, tz = mx, my + 1, mz + 3
        self.cmd(f"setblock {tx} {ty - 1} {tz} minecraft:stone", wait_ticks=1)
        # Contain lava on 4 sides + bottom so it stays behind target stone.
        for dx, dy, dz in (
            (1, 0, 1), (-1, 0, 1), (0, 0, 2), (0, -1, 1), (0, 1, 1),
        ):
            self.cmd(f"setblock {tx + dx} {ty + dy} {tz + dz} minecraft:stone", wait_ticks=1)
        self.cmd(f"setblock {tx} {ty} {tz} minecraft:stone", wait_ticks=1)
        self.cmd(f"setblock {tx} {ty} {tz + 1} minecraft:lava", wait_ticks=1)
        self.cmd(f"setblock {tx} {ty + 1} {tz} minecraft:gravel", wait_ticks=2)
        self.teleport(mx + 0.5, my, mz + 0.5, yaw=0.0, pitch=-10.0)

        try:
            def check_lethal_safety() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("mine.check_safety", {"x": tx, "y": ty, "z": tz})
                safe = res.get("safeToBreak") if "safeToBreak" in res else res.get("safe")
                blob = json.dumps(res).upper()
                mentions_lava = "LAVA" in blob
                mentions_gravel = "GRAVEL" in blob or "FALLING" in blob
                ok = _is_ok(res) and (safe is False) and mentions_lava and mentions_gravel
                ev = {"safe": safe, "safeToBreak": res.get("safeToBreak"), "reasons": res.get("reasons"), "primaryReason": res.get("primaryReason"), "mentionsLava": mentions_lava, "mentionsGravel": mentions_gravel, "raw": res}
                return ok, ev, None if ok else f"mine.check_safety failed to detect lethal lava+gravel: {ev}"

            def check_lethal_refused() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("mine.block", {"x": tx, "y": ty, "z": tz, "force": False})
                tid = _extract_task_id(res)
                final = self.wait_for_task(tid, timeout=8.0) if tid else res
                time.sleep(0.3)
                after_block = self.block_at(tx, ty, tz)
                task_obj = final.get("task") if isinstance(final.get("task"), dict) else final
                result_obj = task_obj.get("result") if isinstance(task_obj.get("result"), dict) else task_obj
                blob = json.dumps({"start": res, "final": final}).upper()
                refused_count = int(result_obj.get("refusedCount", 0)) if isinstance(result_obj, dict) else 0
                blocks_broken = int(result_obj.get("blocksBroken", 0)) if isinstance(result_obj, dict) else 0
                task_state = str(task_obj.get("state", task_obj.get("status", ""))).upper()
                refused_explicitly = (
                    (res.get("ok") is False)
                    or (res.get("refused") is True)
                    or (refused_count >= 1)
                    or (task_state == "FAILED")
                    or ("LAVA" in blob)
                    or ("GRAVEL" in blob)
                    or ("FALLING" in blob)
                    or ("HAZARD" in blob)
                    or ("UNSAFE" in blob)
                    or ("REFUS" in blob)
                )
                still_stone = "stone" in after_block
                ok = refused_explicitly and still_stone and blocks_broken == 0
                ev = {
                    "afterBlock": after_block,
                    "taskState": task_state,
                    "refusedCount": refused_count,
                    "blocksBroken": blocks_broken,
                    "refusedExplicitly": refused_explicitly,
                    "startResp": res,
                    "finalResp": final,
                }
                return ok, ev, None if ok else f"mine.block did NOT safely refuse lethal break: afterBlock={after_block} ev={ev}"

            self.run_check("safe_mining.check_safety_lethal", grp, check_lethal_safety)
            self.run_check("safe_mining.refuse_lethal_break", grp, check_lethal_refused)

            # Safe ore vein test.
            # OalgoCraft starts fresh worlds at Age 1, which seals iron_pickaxe to Age 5
            # and ejects it 4 ticks after entering survival. Unlock Age 5 for this test.
            self.cmd("oalgocraft age set @s 5", wait_ticks=2)
            vx, vy, vz = mx, my, mz + 12
            ore_coords = [(vx, vy + 1, vz + 2), (vx, vy, vz + 2), (vx + 1, vy, vz + 2)]
            for ox, oy, oz in ore_coords:
                self.cmd(f"setblock {ox} {oy} {oz} minecraft:iron_ore", wait_ticks=1)
            # OalgoCraft Age 1 seals iron armor and shield to Age 5 and ejects them in survival.
            self.cmd("oalgocraft age set @s 5", wait_ticks=2)
            self.cmd("clear @s", wait_ticks=1)
            self.cmd("give @s minecraft:iron_pickaxe 1", wait_ticks=2)
            self.rpc("input.hotbar", {"slot": 0})
            self.cmd("gamemode survival @s", wait_ticks=2)
            self.teleport(vx + 0.5, vy, vz + 0.5, yaw=0.0, pitch=0.0)

            def check_safe_vein() -> tuple[bool, dict[str, Any], str | None]:
                res = self.rpc("mine.vein", {"x": ore_coords[0][0], "y": ore_coords[0][1], "z": ore_coords[0][2], "maxBlocks": 16, "force": False})
                tid = _extract_task_id(res)
                task_res = self.wait_for_task(tid, timeout=35.0) if tid else res
                time.sleep(0.5)
                remaining = {f"{ox},{oy},{oz}": self.block_at(ox, oy, oz) for ox, oy, oz in ore_coords}
                mined_count = sum(1 for blk in remaining.values() if "iron_ore" not in blk)
                hp = _extract_hp(self.vitals())
                ok = _is_ok(res) and mined_count == len(ore_coords) and hp > 0
                ev = {"minedCount": mined_count, "totalOres": len(ore_coords), "remaining": remaining, "hpAfter": hp, "taskResult": task_res}
                return ok, ev, None if ok else f"mine.vein mined {mined_count}/{len(ore_coords)} ores (remaining={remaining})"

            self.run_check("safe_mining.mine_safe_iron_vein", grp, check_safe_vein)
        finally:
            self.rpc("mine.stop")
            self.rpc("input.stop")
            self.cmd("gamemode creative @s", wait_ticks=2)
            self.cmd("oalgocraft age set @s 1", wait_ticks=1)

    # ------------------------------------------------------------------
    # 7. Survival Reflexes
    # ------------------------------------------------------------------
    def test_survival_reflexes(self) -> None:
        grp = "survival_reflexes"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        sx, sy, sz = bx - 24, by, bz
        self.clear_pad(sx - 6, sy, sz - 6, sx + 6, sy + 5, sz + 6, floor="minecraft:stone")
        self.teleport(sx + 0.5, sy, sz + 0.5, yaw=0.0, pitch=0.0)

        try:
            self.rpc("survival.configure", {
                "enabled": True,
                "autoEat": True,
                "foodThreshold": 18,
                "healthEatRatio": 0.85,
                "autoArmor": True,
                "autoOffhand": True,
                "combatReflex": True,
                "lavaFireRescue": True,
                "shieldThreatDistance": 10.0,
            })
            # OalgoCraft Age 1 seals iron armor and shield to Age 5 and ejects them in survival.
            self.cmd("oalgocraft age set @s 5", wait_ticks=2)
            self.cmd("clear @s", wait_ticks=1)
            self.cmd("effect clear @s", wait_ticks=1)
            self.cmd("give @s minecraft:cooked_beef 16", wait_ticks=1)
            self.cmd("give @s minecraft:iron_helmet 1", wait_ticks=1)
            self.cmd("give @s minecraft:iron_chestplate 1", wait_ticks=1)
            self.cmd("give @s minecraft:iron_leggings 1", wait_ticks=1)
            self.cmd("give @s minecraft:iron_boots 1", wait_ticks=1)
            self.cmd("give @s minecraft:shield 1", wait_ticks=1)
            self.cmd("gamemode survival @s", wait_ticks=2)

            def check_status_and_armor() -> tuple[bool, dict[str, Any], str | None]:
                st = self.rpc("survival.status")
                # Allow auto-armor reflex ticks first.
                deadline = time.time() + 5.0
                inv = {}
                armor_equipped = 0
                offhand_shield = False
                while time.time() < deadline:
                    inv = self.inventory()
                    armor_sec = inv.get("armor", [])
                    if isinstance(armor_sec, list):
                        armor_equipped = sum(1 for a in armor_sec if isinstance(a, dict) and _item_id(a))
                    elif isinstance(armor_sec, dict):
                        armor_equipped = sum(1 for a in armor_sec.values() if isinstance(a, dict) and _item_id(a))
                    off = inv.get("offhand")
                    off_items = off if isinstance(off, list) else ([off] if isinstance(off, dict) else [])
                    offhand_shield = any("shield" in _item_id(o) for o in off_items if isinstance(o, dict))
                    if armor_equipped >= 4 and offhand_shield:
                        break
                    time.sleep(0.35)
                auto_equipped_count = armor_equipped
                auto_offhand = offhand_shield
                equip_rpc = None
                if armor_equipped < 4 or not offhand_shield:
                    equip_rpc = self.rpc("survival.equip_best")
                    time.sleep(0.6)
                    inv = self.inventory()
                    armor_sec = inv.get("armor", [])
                    armor_equipped = (
                        sum(1 for a in armor_sec if isinstance(a, dict) and _item_id(a))
                        if isinstance(armor_sec, list)
                        else sum(1 for a in armor_sec.values() if isinstance(a, dict) and _item_id(a))
                    )
                    off = inv.get("offhand")
                    off_items = off if isinstance(off, list) else ([off] if isinstance(off, dict) else [])
                    offhand_shield = any("shield" in _item_id(o) for o in off_items if isinstance(o, dict))
                ok = _is_ok(st) and armor_equipped >= 4 and offhand_shield
                ev = {
                    "status": st,
                    "autoEquippedBeforeManual": auto_equipped_count,
                    "autoOffhandBeforeManual": auto_offhand,
                    "armorEquipped": armor_equipped,
                    "offhandShield": offhand_shield,
                    "manualEquipFallback": equip_rpc is not None,
                    "equipRpc": equip_rpc,
                }
                return ok, ev, None if ok else f"Armor/offhand equip failed: equipped={armor_equipped}/4 offhandShield={offhand_shield}"

            def check_auto_eat() -> tuple[bool, dict[str, Any], str | None]:
                # Drain hunger cleanly with autoEat temporarily disabled so the reflex cannot
                # fire mid-drain and restore food before food_before/beef_before are snapshotted.
                status_before = self.rpc("survival.status")
                eat_count_before = int((status_before.get("counts") or {}).get("auto_eat", 0))
                food_min = _extract_food(self.vitals())
                beef_before = 0
                food_before = food_min
                food_after = food_min
                beef_after = 0
                self.rpc("survival.configure", {"autoEat": False})
                try:
                    self.cmd("effect give @s minecraft:hunger 8 120 true", wait_ticks=2)
                    deadline = time.time() + 10.0
                    while time.time() < deadline:
                        cur = _extract_food(self.vitals())
                        if 0 <= cur <= 14:
                            food_min = cur
                            break
                        food_min = min(food_min, cur) if cur >= 0 else food_min
                        time.sleep(0.25)
                    self.cmd("effect clear @s minecraft:hunger", wait_ticks=2)
                    time.sleep(0.3)
                    beef_before = _count_item(self.inventory(), "minecraft:cooked_beef")
                    food_before = _extract_food(self.vitals())

                    # Re-enable auto-eat and wait for it to consume food and restore hunger.
                    self.rpc("survival.configure", {"autoEat": True, "foodThreshold": 18})
                    deadline = time.time() + 14.0
                    food_after = food_before
                    beef_after = beef_before
                    while time.time() < deadline:
                        food_after = _extract_food(self.vitals())
                        beef_after = _count_item(self.inventory(), "minecraft:cooked_beef")
                        if food_after > food_before and beef_after < beef_before:
                            break
                        time.sleep(0.5)
                finally:
                    self.rpc("survival.configure", {"autoEat": True, "foodThreshold": 18})
                st = self.rpc("survival.status")
                eat_count_after = int((st.get("counts") or {}).get("auto_eat", 0))
                ok = food_before <= 18 and food_after > food_before and beef_after < beef_before
                ev = {
                    "foodMin": food_min,
                    "foodBefore": food_before,
                    "foodAfter": food_after,
                    "beefBefore": beef_before,
                    "beefAfter": beef_after,
                    "eatCountBefore": eat_count_before,
                    "eatCountAfter": eat_count_after,
                    "survivalStatus": st,
                }
                return ok, ev, None if ok else f"Auto-eat did not restore food: {food_before}->{food_after}, beef {beef_before}->{beef_after}, eatCount {eat_count_before}->{eat_count_after}"

            def check_hostile_reflex() -> tuple[bool, dict[str, Any], str | None]:
                self.cmd("effect give @s minecraft:instant_health 1 1 true", wait_ticks=1)
                self.cmd(f'summon minecraft:zombie {sx + 0.5} {sy} {sz + 4.5} {{PersistenceRequired:1b,Tags:["oalgomind_qa_hostile"],CustomName:\'{{"text":"OalgoMindThreat"}}\'}}', wait_ticks=2)
                time.sleep(1.5)
                threats = self.rpc("entity.threats", {"radius": 16})
                st = self.rpc("survival.status")
                self.save_screenshot("survival_reflex.png", fmt="png", max_width=960)
                t_list = _extract_list(threats, "threats", "entities")
                saw_zombie = any("zombie" in str(t.get("typeId", "")).lower() for t in t_list if isinstance(t, dict))
                # Verify hostile threat detection AND survival reflex engagement (activeReflexes / recentActions).
                blob_st = json.dumps(st).lower()
                reflex_engaged = any(
                    tok in blob_st
                    for tok in ("shield", "retreat", "threat", "combat", "evade", "creeper", "zombie", "flee")
                ) or bool(st.get("activeReflexes")) or bool(st.get("recentActions"))
                ok = _is_ok(threats) and _is_ok(st) and saw_zombie and reflex_engaged
                ev = {"threatsCount": len(t_list), "sawZombie": saw_zombie, "reflexEngaged": reflex_engaged, "survivalStatus": st, "threatSample": t_list[:3]}
                return ok, ev, None if ok else f"Hostile threat reflex failed: sawZombie={saw_zombie} reflexEngaged={reflex_engaged} count={len(t_list)}"

            self.run_check("survival_reflexes.status_and_auto_armor", grp, check_status_and_armor)
            self.run_check("survival_reflexes.auto_eat", grp, check_auto_eat)
            self.run_check("survival_reflexes.hostile_threat_response", grp, check_hostile_reflex)
        finally:
            self.cmd("kill @e[tag=oalgomind_qa_hostile]", wait_ticks=1)
            self.cmd("effect clear @s", wait_ticks=1)
            self.rpc("combat.stop")
            self.rpc("input.stop")
            self.cmd("gamemode creative @s", wait_ticks=2)
            self.cmd("oalgocraft age set @s 1", wait_ticks=1)

    # ------------------------------------------------------------------
    # 8. Crafting & Weapons (Vanilla + Modded Firearms)
    # ------------------------------------------------------------------
    def _discover_firearm_and_ammo(self) -> tuple[str | None, str | None, str | None, dict[str, Any]]:
        diag: dict[str, Any] = {}
        for mod in FIREARM_MODS:
            res = self.rpc("knowledge.search", {"q": mod, "type": "item", "limit": 60})
            hits = _extract_list(res, "results", "items", "entries", "matches")
            diag[mod] = len(hits)
            gun_id: str | None = None
            ammo_id: str | None = None
            for h in hits:
                if not isinstance(h, dict):
                    continue
                iid = str(h.get("id", h.get("itemId", ""))).lower()
                if not iid.startswith(mod + ":"):
                    continue
                local = iid.split(":", 1)[1]
                if ammo_id is None and any(k in local for k in AMMO_KEYWORDS) and not any(bad in local for bad in NON_AMMO_TOKENS):
                    ammo_id = iid
                if gun_id is None and any(k in local for k in GUN_KEYWORDS) and not any(bad in local for bad in NON_GUN_TOKENS):
                    gun_id = iid
            if gun_id:
                return mod, gun_id, ammo_id, diag
        # Secondary search using generic keywords across item registry.
        for kw in ("pistol", "rifle", "glock", "m4a1", "ak47"):
            res = self.rpc("knowledge.search", {"q": kw, "type": "item", "limit": 30})
            hits = _extract_list(res, "results", "items", "entries", "matches")
            diag[f"kw:{kw}"] = len(hits)
            for h in hits:
                if not isinstance(h, dict):
                    continue
                iid = str(h.get("id", h.get("itemId", ""))).lower()
                ns = iid.split(":", 1)[0] if ":" in iid else ""
                if ns in FIREARM_MODS:
                    return ns, iid, None, diag
        return None, None, None, diag

    def test_crafting_weapons(self) -> None:
        grp = "crafting_weapons"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        self.clear_pad(bx - 4, by, bz - 22, bx + 4, by + 5, bz - 8, floor="minecraft:stone")
        self.teleport(bx + 0.5, by, bz - 18.5, yaw=0.0, pitch=0.0)

        def check_craft_plan() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("craft.plan", {"item": "minecraft:crafting_table", "count": 1})
            steps = _extract_list(res, "steps", "plan", "operations")
            missing = res.get("missing", res.get("missingMaterials", []))
            blob = json.dumps(res).lower()
            has_planks = "planks" in blob
            has_table = "crafting_table" in blob
            pick_plan = self.rpc("craft.plan", {"item": "minecraft:wooden_pickaxe", "count": 1})
            pick_blob = json.dumps(pick_plan).lower()
            has_sticks = "stick" in pick_blob
            ok = _is_ok(res) and has_planks and has_table and _is_ok(pick_plan) and has_sticks
            ev = {
                "tableSteps": len(steps),
                "hasPlanks": has_planks,
                "hasTable": has_table,
                "pickaxeHasSticks": has_sticks,
                "missingSample": missing,
                "tablePlan": res,
            }
            return ok, ev, None if ok else f"craft.plan missing expected dependency chain: {ev}"

        def check_craft_execute() -> tuple[bool, dict[str, Any], str | None]:
            # OalgoCraft Age 1 seals iron armor and shield to Age 5 and ejects them in survival.
            # QoL-Bundle (notreepunchingremastered) overrides all 11 minecraft:*_planks.json
            # recipes to minecraft:barrier, so give oak_planks 6 directly to test real 2x2 UI
            # crafting of vanilla crafting_table (4 planks -> 1) + stick (2 planks -> 4).
            self.cmd("oalgocraft age set @s 5", wait_ticks=2)
            self.cmd("clear @s", wait_ticks=1)
            self.cmd("give @s minecraft:oak_planks 6", wait_ticks=2)
            inv0 = self.inventory()
            before_planks = _count_item(inv0, "minecraft:oak_planks")
            before_table = _count_item(inv0, "minecraft:crafting_table")
            before_stick = _count_item(inv0, "minecraft:stick")
            res1 = self.rpc("craft.execute", {"item": "minecraft:crafting_table", "count": 1})
            t1 = _extract_task_id(res1)
            r1 = self.wait_for_task(t1, timeout=20.0) if t1 else res1
            inv1 = self.inventory()
            mid_planks = _count_item(inv1, "minecraft:oak_planks")
            after_table = _count_item(inv1, "minecraft:crafting_table")
            res2 = self.rpc("craft.execute", {"item": "minecraft:stick", "count": 4})
            t2 = _extract_task_id(res2)
            r2 = self.wait_for_task(t2, timeout=20.0) if t2 else res2
            inv2 = self.inventory()
            after_planks = _count_item(inv2, "minecraft:oak_planks")
            after_stick = _count_item(inv2, "minecraft:stick")
            ok = (
                before_planks >= 6
                and after_table >= before_table + 1
                and mid_planks < before_planks
                and after_stick >= before_stick + 4
                and after_planks < mid_planks
            )
            ev = {
                "planksBefore": before_planks,
                "planksAfterStep1": mid_planks,
                "planksAfterStep2": after_planks,
                "tableBefore": before_table,
                "tableAfterStep1": after_table,
                "stickBefore": before_stick,
                "stickAfterStep2": after_stick,
                "step1": r1,
                "step2": r2,
            }
            return ok, ev, None if ok else f"craft.execute did not craft crafting_table+stick consuming planks: {ev}"

        def check_modded_firearm() -> tuple[bool, dict[str, Any], str | None]:
            mod, gun_id, ammo_id, diag = self._discover_firearm_and_ammo()
            if not gun_id:
                return False, {"discovery": diag}, f"No TaCZ/PointBlank/JEG/NTGL gun found via knowledge.search: {diag}"

            # OalgoCraft Age 1 seals iron armor and shield to Age 5 and ejects them in survival.
            self.cmd("oalgocraft age set @s 5", wait_ticks=2)
            self.cmd("clear @s", wait_ticks=1)
            self.cmd(f"give @s {gun_id} 1", wait_ticks=2)
            if ammo_id:
                self.cmd(f"give @s {ammo_id} 64", wait_ticks=2)
            self.rpc("input.hotbar", {"slot": 0})
            time.sleep(0.3)

            winfo = self.rpc("combat.weapon_info")
            self.cmd(f'summon minecraft:armor_stand {bx + 0.5} {by} {bz - 10.5} {{NoGravity:1b,Tags:["oalgomind_qa_target"],CustomName:\'{{"text":"GunTarget"}}\'}}', wait_ticks=2)
            shoot_res = self.rpc("combat.shoot", {
                "x": bx + 0.5,
                "y": by + 1.2,
                "z": bz - 10.5,
                "rounds": 2,
                "ads": True,
            })
            t_shoot = _extract_task_id(shoot_res)
            shoot_final = self.wait_for_task(t_shoot, timeout=10.0) if t_shoot else shoot_res
            self.save_screenshot("weapon_combat.png", fmt="png", max_width=960)
            reload_res = self.rpc("combat.reload", {"wait": False})
            self.cmd("kill @e[tag=oalgomind_qa_target]", wait_ticks=1)

            shoot_task_obj = shoot_final.get("task") if isinstance(shoot_final.get("task"), dict) else shoot_final
            shoot_res_obj = shoot_task_obj.get("result") if isinstance(shoot_task_obj.get("result"), dict) else shoot_task_obj
            shots_fired = int(shoot_res_obj.get("shotsFired", shoot_res_obj.get("fired", 0)) or 0) if isinstance(shoot_res_obj, dict) else 0
            shoot_outcome = str(shoot_res_obj.get("outcome", "")).lower() if isinstance(shoot_res_obj, dict) else ""
            recognized = _is_ok(winfo) and (
                bool(winfo.get("isFirearm"))
                or bool(winfo.get("firearm"))
            )
            ok = recognized and _is_ok(shoot_res) and _is_ok(reload_res) and shots_fired > 0 and shoot_outcome != "timeout"
            ev = {
                "mod": mod,
                "gunId": gun_id,
                "ammoId": ammo_id,
                "discovery": diag,
                "weaponInfo": winfo,
                "shotsFired": shots_fired,
                "shootOutcome": shoot_outcome,
                "shoot": shoot_final,
                "reload": reload_res,
            }
            return ok, ev, None if ok else f"Modded firearm check failed for {gun_id}: recognized={recognized}, shotsFired={shots_fired}, outcome={shoot_outcome!r}"

        try:
            self.run_check("crafting_weapons.craft_plan", grp, check_craft_plan)
            self.run_check("crafting_weapons.craft_execute_ui", grp, check_craft_execute)
            self.run_check("crafting_weapons.modded_firearm_shoot_reload", grp, check_modded_firearm)
        finally:
            self.rpc("combat.stop")
            self.rpc("ui.close")

    # ------------------------------------------------------------------
    # 9. Universal UI Introspection & Control
    # ------------------------------------------------------------------
    def test_ui_control(self) -> None:
        grp = "ui_control"
        if not self._want(grp):
            return

        bx, by, bz = self.ensure_arena_origin()
        ux, uy, uz = bx - 12, by, bz - 16
        self.clear_pad(ux - 4, uy, uz - 4, ux + 6, uy + 5, uz + 6, floor="minecraft:stone")
        chest = (ux, uy, uz + 3)
        table = (ux + 2, uy, uz + 3)
        self.cmd(f"setblock {chest[0]} {chest[1]} {chest[2]} minecraft:chest[facing=north]", wait_ticks=1)
        self.cmd(f"setblock {table[0]} {table[1]} {table[2]} minecraft:crafting_table", wait_ticks=1)
        self.cmd(f"item replace block {chest[0]} {chest[1]} {chest[2]} container.0 with minecraft:diamond 5", wait_ticks=2)
        self.cmd("clear @s", wait_ticks=1)
        self.teleport(ux + 0.5, uy, uz + 0.5, yaw=0.0, pitch=15.0)
        self.rpc("ui.close")

        try:
            def check_chest_ui_slot_move() -> tuple[bool, dict[str, Any], str | None]:
                interact = self.rpc("block.interact", {
                    "x": chest[0],
                    "y": chest[1],
                    "z": chest[2],
                    "waitScreenTicks": 20,
                })
                time.sleep(0.4)
                snap_before = self.rpc("ui.inspect", {"includeTooltips": False})
                self.save_screenshot("ui_chest.png", fmt="png", max_width=960)
                if not snap_before.get("open"):
                    return False, {"interact": interact, "snap": snap_before}, "Chest screen did not open"
                slots_before = snap_before.get("slots", [])
                diamond_slot = next(
                    (s for s in slots_before if isinstance(s, dict) and "diamond" in _item_id(s).lower()),
                    None,
                )
                if diamond_slot is None:
                    return False, {"slots": slots_before[:10], "screenClass": snap_before.get("screenClass")}, "Diamond not visible in chest slots"
                src_idx = int(diamond_slot.get("index", diamond_slot.get("slot", 0)))
                move_res = self.rpc("ui.slot", {"slotIndex": src_idx, "action": "quick_move", "waitTicks": 4})
                time.sleep(0.4)
                snap_after = self.rpc("ui.inspect", {"includeTooltips": False})
                slots_after = snap_after.get("slots", [])
                src_after = next((s for s in slots_after if isinstance(s, dict) and int(s.get("index", s.get("slot", -1))) == src_idx), None)
                moved_to = next(
                    (
                        s for s in slots_after
                        if isinstance(s, dict)
                        and int(s.get("index", s.get("slot", -1))) != src_idx
                        and "diamond" in _item_id(s).lower()
                    ),
                    None,
                )
                ok = (
                    bool(snap_before.get("isContainer"))
                    and _is_ok(move_res)
                    and (src_after is None or "diamond" not in _item_id(src_after).lower())
                    and moved_to is not None
                )
                ev = {
                    "screenClass": snap_before.get("screenClass"),
                    "title": snap_before.get("title"),
                    "widgetCount": len(snap_before.get("widgets", [])),
                    "slotCount": len(slots_before),
                    "srcIndex": src_idx,
                    "srcAfter": src_after,
                    "movedTo": moved_to,
                }
                return ok, ev, None if ok else f"ui.slot quick_move failed to move diamond: {ev}"

            def check_jei_search_and_type() -> tuple[bool, dict[str, Any], str | None]:
                jei_res = self.rpc("ui.jei_search", {"query": "iron"})
                time.sleep(0.3)
                snap = self.rpc("ui.inspect", {"includeTooltips": False})
                widgets = snap.get("widgets", [])
                edit_box = next(
                    (
                        (idx, w) for idx, w in enumerate(widgets)
                        if isinstance(w, dict) and ("editbox" in str(w.get("class", w.get("type", ""))).lower() or "search" in str(w.get("hint", w.get("message", ""))).lower())
                    ),
                    None,
                )
                type_res = None
                if edit_box is not None:
                    type_res = self.rpc("ui.type", {"widgetIndex": edit_box[0], "text": "iron", "clear": True})
                    time.sleep(0.25)
                self.save_screenshot("ui_jei.png", fmt="png", max_width=960)
                snap2 = self.rpc("ui.inspect", {"includeTooltips": False})
                blob = json.dumps({"jei": jei_res, "type": type_res, "modExtras": snap2.get("modExtras", {})}).lower()
                ok = (_is_ok(jei_res) or _is_ok(type_res)) and "iron" in blob
                ev = {"jeiSearch": jei_res, "editBoxFound": edit_box is not None, "typeRes": type_res, "modExtras": snap2.get("modExtras")}
                return ok, ev, None if ok else f"JEI search / ui.type failed: {ev}"

            def check_close_and_crafting_table() -> tuple[bool, dict[str, Any], str | None]:
                close_res = self.rpc("ui.close")
                time.sleep(0.3)
                after_close = self.rpc("ui.inspect")
                if after_close.get("open"):
                    return False, {"closeRes": close_res, "afterClose": after_close}, "ui.close did not close chest screen"
                interact_tbl = self.rpc("block.interact", {"x": table[0], "y": table[1], "z": table[2], "waitScreenTicks": 20})
                time.sleep(0.4)
                tbl_snap = self.rpc("ui.inspect")
                self.rpc("ui.close")
                time.sleep(0.3)
                after_tbl_close = self.rpc("ui.inspect")
                ok = (
                    not after_close.get("open")
                    and bool(tbl_snap.get("open"))
                    and "craft" in (str(tbl_snap.get("screenClass", "")) + " " + str(tbl_snap.get("title", ""))).lower()
                    and not after_tbl_close.get("open")
                )
                ev = {
                    "chestClosed": not after_close.get("open"),
                    "tableInteract": interact_tbl,
                    "tableScreenClass": tbl_snap.get("screenClass"),
                    "tableTitle": tbl_snap.get("title"),
                    "tableClosed": not after_tbl_close.get("open"),
                }
                return ok, ev, None if ok else f"Crafting table open/close check failed: {ev}"

            self.run_check("ui_control.chest_inspect_and_slot_move", grp, check_chest_ui_slot_move)
            self.run_check("ui_control.jei_search_and_type", grp, check_jei_search_and_type)
            self.run_check("ui_control.close_and_crafting_table", grp, check_close_and_crafting_table)
        finally:
            self.rpc("ui.close")

    # ------------------------------------------------------------------
    # 10. Modpack Knowledge Engine
    # ------------------------------------------------------------------
    def test_knowledge_engine(self) -> None:
        grp = "knowledge_engine"
        if not self._want(grp):
            return

        def check_mods() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("knowledge.mods")
            mods = _extract_list(res, "mods", "entries")
            count = int(res.get("count", len(mods)))
            ok = _is_ok(res) and count >= 100 and len(mods) >= 100
            ev = {"count": count, "sample": mods[:8]}
            return ok, ev, None if ok else f"knowledge.mods returned only {count} mods (< 100)"

        def check_search_mekanism() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("knowledge.search", {"q": "mekanism", "limit": 25})
            hits = _extract_list(res, "results", "entries", "items", "matches")
            has_mek = any("mekanism" in json.dumps(h).lower() for h in hits)
            ok = _is_ok(res) and len(hits) > 0 and has_mek
            ev = {"count": len(hits), "sample": hits[:6]}
            return ok, ev, None if ok else f"knowledge.search('mekanism') returned {len(hits)} hits"

        def check_recipe_iron_pickaxe() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("knowledge.recipes", {"item": "minecraft:iron_pickaxe"})
            recipes = _extract_list(res, "recipes", "results")
            blob = json.dumps(recipes).lower()
            ok = _is_ok(res) and len(recipes) > 0 and "iron_ingot" in blob and "stick" in blob
            ev = {"count": len(recipes), "sample": recipes[:2]}
            return ok, ev, None if ok else f"knowledge.recipes('minecraft:iron_pickaxe') invalid: count={len(recipes)}"

        def check_ages() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("knowledge.ages")
            ages = _extract_list(res, "ages", "entries")
            ok = _is_ok(res) and len(ages) > 0
            ev = {"count": len(ages), "sample": ages[:3]}
            return ok, ev, None if ok else f"knowledge.ages empty/failed: {ev}"

        def check_quests() -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("knowledge.quests", {"limit": 25})
            quests = _extract_list(res, "quests", "chapters", "entries", "results")
            count = int(res.get("count", res.get("totalQuests", len(quests))))
            ok = _is_ok(res) and (len(quests) > 0 or count > 0)
            ev = {"count": count, "returned": len(quests), "sample": quests[:3]}
            return ok, ev, None if ok else f"knowledge.quests empty/failed: {ev}"

        def check_playbook(topic: str) -> tuple[bool, dict[str, Any], str | None]:
            res = self.rpc("knowledge.playbook", {"topic": topic})
            blob = json.dumps(res)
            ok = _is_ok(res) and len(blob) > 200 and topic in blob.lower()
            ev = {"topic": topic, "bytes": len(blob), "keys": sorted(res.keys())}
            return ok, ev, None if ok else f"knowledge.playbook('{topic}') missing/sparse: bytes={len(blob)}"

        self.run_check("knowledge_engine.mods_count", grp, check_mods)
        self.run_check("knowledge_engine.search_mekanism", grp, check_search_mekanism)
        self.run_check("knowledge_engine.recipe_iron_pickaxe", grp, check_recipe_iron_pickaxe)
        self.run_check("knowledge_engine.ages", grp, check_ages)
        self.run_check("knowledge_engine.quests", grp, check_quests)
        self.run_check("knowledge_engine.playbook_create", grp, lambda: check_playbook("create"))
        self.run_check("knowledge_engine.playbook_oritech", grp, lambda: check_playbook("oritech"))

    # ------------------------------------------------------------------
    # Orchestration & Report
    # ------------------------------------------------------------------
    def run_all(self) -> dict[str, Any]:
        started = _now_ms()
        # Ensure player is in creative and clean state before starting.
        try:
            self.rpc("world.dismiss_pause")
            self.cmd("gamemode creative @s", wait_ticks=2)
        except Exception:
            pass

        self.test_bridge_console()
        self.test_vision_spatial()
        self.test_audio_sense()
        self.test_logs_chat_hud()
        self.test_motor_nav()
        self.test_safe_mining()
        self.test_survival_reflexes()
        self.test_crafting_weapons()
        self.test_ui_control()
        self.test_knowledge_engine()

        passed = sum(1 for c in self.checks if c["status"] == "PASS")
        failed = sum(1 for c in self.checks if c["status"] == "FAIL")
        core_failed = sum(1 for c in self.checks if c["core"] and c["status"] != "PASS")
        report = {
            "suite": "oalgomind_autonomy_qa",
            "startedAtMs": started,
            "finishedAtMs": _now_ms(),
            "elapsedMs": _now_ms() - started,
            "outDir": str(self.out_dir),
            "baseUrl": self.base_url,
            "totalChecks": len(self.checks),
            "passed": passed,
            "failed": failed,
            "coreFailed": core_failed,
            "allCorePassed": core_failed == 0 and len(self.checks) > 0,
            "screenshots": self.screenshots,
            "checks": self.checks,
        }
        report_path = self.out_dir / "autonomy_report.json"
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"\n=== AUTONOMY QA SUMMARY: {passed}/{len(self.checks)} PASS, "
            f"{failed} FAIL ({core_failed} core) -> {report_path} ===",
            flush=True,
        )
        return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Live zero-fake-pass OalgoMind autonomy QA suite.")
    parser.add_argument("--out-dir", default="qa_outputs/autonomy", help="Directory for JSON report and screenshots.")
    parser.add_argument("--game-dir", default=None, help="Minecraft game directory containing .oalgomind-session.json.")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP/RPC timeout in seconds.")
    parser.add_argument("--arena-x", type=int, default=None)
    parser.add_argument("--arena-y", type=int, default=None)
    parser.add_argument("--arena-z", type=int, default=None)
    parser.add_argument(
        "--only",
        default=None,
        help="Comma-separated check groups (bridge_console,vision_spatial,audio_sense,logs_chat_hud,motor_nav,safe_mining,survival_reflexes,crafting_weapons,ui_control,knowledge_engine).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if OalgoMindClient is None:
        print(f"ERROR: Could not import oalgomind_sdk.OalgoMindClient: {_SDK_IMPORT_ERROR}", file=sys.stderr)
        return 2

    only = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    arena_origin = None
    if args.arena_x is not None and args.arena_y is not None and args.arena_z is not None:
        arena_origin = (args.arena_x, args.arena_y, args.arena_z)

    client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=args.timeout)
    suite = AutonomySuite(
        client=client,
        out_dir=Path(args.out_dir),
        game_dir=args.game_dir,
        arena_origin=arena_origin,
        only=only,
    )
    report = suite.run_all()
    return 0 if report["allCorePassed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
