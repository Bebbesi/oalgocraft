#!/usr/bin/env python3
"""Targeted live verification script for Bebbesii/oalgocraft crash 4N5K6yk.

Proves that ``jegn-1.8.5+neoforge26.4.jar`` (Just Enough Guns) no longer crashes
on ``AnimatedGunRenderer$VanillaStateAccess`` (``IllegalAccessException`` /
``ExceptionInInitializerError``) during live inventory rendering, 1st-person
hand rendering, weapon inspection, shooting, and reloading in MC 26.4.

Does NOT launch Minecraft itself. Run against an active in-world client with
OalgoMind loaded (``oalgomind_sdk.OalgoMindClient.from_session``).

Exit code is ``0`` ONLY when every check passes with zero forbidden errors.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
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
JEG_NAMESPACES = ("jeg", "jegn")
DEFAULT_OUT_DIR = REPO_ROOT / "qa_outputs" / "jeg_verify"

FORBIDDEN_ERROR_TOKENS = (
    "ExceptionInInitializerError",
    "VanillaStateAccess",
    "IllegalAccessException",
    "crash-shield",
)

# Token-level filters avoid false negatives on names like waterpipe_shotgun,
# flare_gun, rocket_launcher, or grenade_launcher while rejecting parts/blocks.
STRONG_GUN_SUFFIXES = (
    "_rifle",
    "_pistol",
    "_shotgun",
    "_revolver",
    "_smg",
    "_lmg",
    "_dmr",
    "_carbine",
    "_launcher",
    "_blaster",
    "_cannon",
    "_minigun",
    "_musket",
    "_handgun",
    "_gun",
    "_mk2",
    "_mk3",
)
GUN_TOKENS = frozenset({
    "gun", "rifle", "pistol", "shotgun", "revolver", "smg", "lmg", "dmr",
    "carbine", "sniper", "handgun", "blaster", "cannon", "minigun", "launcher",
    "musket", "flintlock", "blunderbuss", "waterpipe", "typer", "submachine",
    "ak47", "akm", "m4", "m4a1", "m16", "mp5", "glock", "deagle", "scar",
    "uzi", "p90", "famas", "aug", "awp", "barrett", "colt", "thompson",
    "winchester", "mossberg", "garand", "hollenfire", "soulhunter", "blossom",
})
DEFINITE_NON_GUN_TOKENS = frozenset({
    "ammo", "bullet", "bullets", "round", "rounds", "shell", "shells",
    "cartridge", "cartridges", "casing", "casings", "magazine", "mag", "clip",
    "scope", "optic", "sight", "silencer", "suppressor", "muzzle", "grip",
    "stock", "barrel", "receiver", "spring", "blueprint", "pattern", "template",
    "workbench", "bench", "table", "recycler", "printer", "furnace", "smelter",
    "anvil", "pegboard", "rack", "stand", "holder", "crate", "box", "case",
    "bag", "pouch", "backpack", "kit", "repair", "part", "component", "upgrade",
    "attachment", "laser", "flashlight", "bayonet", "knife", "melee", "sword",
    "dagger", "axe", "pickaxe", "shovel", "hoe", "armor", "helmet",
    "chestplate", "leggings", "boots", "vest", "gloves", "hat", "mask",
    "goggles", "ingot", "nugget", "ore", "dust", "shard", "fragment", "scrap",
    "metal", "gunmetal", "raw", "block", "slab", "stairs", "wall", "fence",
    "door", "trapdoor", "lamp", "light", "torch", "lantern", "banner", "poster",
    "sign", "flag", "icon", "dummy", "target", "egg", "spawn", "coin", "medal",
    "trophy", "book", "manual", "guide", "disc", "record", "key", "card",
    "ticket", "paint", "skin", "dye", "ectoplasm", "gunpowder", "sulfur",
    "brimstone", "powder", "trash", "cloth", "leather", "plastic", "rubber",
    "oil", "fuel", "battery", "circuit", "chip", "core",
})
NON_GUN_SUFFIXES = (
    "_ammo", "_bullet", "_round", "_shell", "_cartridge", "_casing",
    "_magazine", "_mag", "_clip", "_scope", "_sight", "_silencer",
    "_suppressor", "_muzzle", "_grip", "_stock", "_barrel", "_receiver",
    "_blueprint", "_workbench", "_bench", "_table", "_pegboard", "_rack",
    "_crate", "_box", "_case", "_bag", "_pouch", "_kit", "_part",
    "_component", "_attachment", "_bayonet", "_knife", "_spawn_egg",
    "_ingot", "_nugget", "_ore", "_dust", "_shard", "_scrap", "_block",
    "_armor", "_helmet", "_chestplate", "_leggings", "_boots", "_vest",
    "_skin", "_paint", "_dye", "_icon", "_ammo_box", "_ammo_crate",
)
# Standalone projectiles/throwables (allowed only when paired with "_launcher").
THROWABLE_TOKENS = frozenset({"grenade", "rocket", "missile", "bomb", "mine", "c4", "flare"})

AMMO_TOKENS = frozenset({"ammo", "bullet", "bullets", "round", "rounds", "shell", "shells", "cartridge"})
AMMO_BAD_TOKENS = frozenset({
    "box", "crate", "workbench", "bench", "table", "casing", "casings", "mold", "cast",
    "blueprint", "bag", "pouch", "egg", "spawn", "scrap", "ingot", "ore", "block",
    "banner", "icon", "catcher", "rack", "pegboard", "gun", "kit",
})

TARGET_TAG = "oalgomind_jeg_verify"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _json_safe(obj: Any, max_str: int = 800) -> Any:
    if isinstance(obj, str):
        if len(obj) > max_str:
            return f"<str len={len(obj)} prefix={obj[:80]!r}...>"
        return obj
    if isinstance(obj, bytes):
        return f"<bytes len={len(obj)}>"
    if isinstance(obj, list):
        if len(obj) > 50:
            return [_json_safe(x, max_str) for x in obj[:25]] + [f"... <{len(obj) - 25} more>"]
        return [_json_safe(x, max_str) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _json_safe(v, max_str) for k, v in obj.items()}
    return obj


def _is_ok(resp: Any) -> bool:
    if not isinstance(resp, dict):
        return False
    if "ok" in resp:
        return bool(resp["ok"])
    if resp.get("error"):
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


def _extract_b64_image(resp: dict[str, Any]) -> bytes | None:
    for key in ("base64", "data", "image", "imageBase64", "bytesBase64"):
        val = resp.get(key)
        if isinstance(val, str) and len(val) > 32:
            if val.startswith("data:") and "," in val:
                val = val.split(",", 1)[1]
            try:
                return base64.b64decode(val)
            except Exception:
                continue
    return None


def _png_dims(data: bytes) -> tuple[int, int]:
    if len(data) >= 24 and data[:8] == PNG_MAGIC and data[12:16] == b"IHDR":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
        return w, h
    return 0, 0


def _item_id(entry: dict[str, Any]) -> str:
    for k in ("id", "itemId", "item", "name"):
        v = entry.get(k)
        if isinstance(v, str) and v and v != "minecraft:air":
            return v
    stack = entry.get("stack")
    if isinstance(stack, dict):
        return _item_id(stack)
    return ""


def _extract_player_pos(vitals: dict[str, Any]) -> tuple[float, float, float, float, float]:
    def _num(d: dict[str, Any], *keys: str, default: float = 0.0) -> float:
        for k in keys:
            v = d.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
        return default

    src = vitals.get("player") if isinstance(vitals.get("player"), dict) else vitals
    pos = src.get("pos") if isinstance(src.get("pos"), dict) else src
    if isinstance(src.get("position"), dict):
        pos = src["position"]
    x = _num(pos, "x", default=_num(src, "x"))
    y = _num(pos, "y", default=_num(src, "y"))
    z = _num(pos, "z", default=_num(src, "z"))
    yaw = _num(src, "yaw", "yRot")
    pitch = _num(src, "pitch", "xRot")
    return x, y, z, yaw, pitch


def _inventory_slot_for_item(inv: dict[str, Any], target_id: str) -> tuple[str | None, int | None]:
    target = target_id.lower()
    for section in ("hotbar", "main", "offhand", "items", "slots"):
        entries = inv.get(section)
        if not isinstance(entries, list):
            continue
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            if _item_id(entry).lower() == target:
                raw_slot = entry.get("slot", entry.get("index", idx))
                try:
                    slot = int(raw_slot)
                except (TypeError, ValueError):
                    slot = idx
                if section == "hotbar" and 36 <= slot <= 44:
                    slot -= 36
                elif section == "hotbar" and not (0 <= slot <= 8) and 0 <= idx <= 8:
                    slot = idx
                return section, slot
    return None, None


def _score_gun_candidate(item_id: str, display_name: str = "") -> int:
    """Return >0 score for likely real JEG firearms, <=0 for non-gun items."""
    iid = item_id.strip().lower()
    if ":" not in iid:
        return -100
    ns, local = iid.split(":", 1)
    if ns not in JEG_NAMESPACES or not local:
        return -100

    tokens = [t for t in local.split("_") if t]
    tok_set = set(tokens)
    if any(local.endswith(suf) for suf in NON_GUN_SUFFIXES):
        return -50
    if tok_set & DEFINITE_NON_GUN_TOKENS:
        # Allow composite gun names like "custom_smg" or "iron_pistol"; reject
        # anything carrying explicit part/ammo/block/station tokens.
        return -50
    if (tok_set & THROWABLE_TOKENS) and "launcher" not in tok_set and "gun" not in tok_set:
        return -40

    score = 0
    if ns == "jeg":
        score += 15
    if any(local.endswith(suf) for suf in STRONG_GUN_SUFFIXES):
        score += 50
    elif tok_set & GUN_TOKENS:
        score += 35
    else:
        name_toks = set(display_name.lower().replace("-", " ").split())
        if name_toks & GUN_TOKENS:
            score += 20
        else:
            return 0

    # Prefer iconic, distinct firearm families for thorough coverage.
    if "rifle" in tok_set:
        score += 10
    if "pistol" in tok_set or "revolver" in tok_set:
        score += 9
    if "shotgun" in tok_set:
        score += 8
    if "smg" in tok_set or "submachine" in tok_set:
        score += 7
    if "special" in tok_set or "creative" in tok_set or "debug" in tok_set:
        score -= 25
    return score


def _score_ammo_candidate(item_id: str, display_name: str = "") -> int:
    iid = item_id.strip().lower()
    if ":" not in iid:
        return -100
    ns, local = iid.split(":", 1)
    if ns not in JEG_NAMESPACES or not local:
        return -100
    tok_set = set(t for t in local.split("_") if t)
    if tok_set & AMMO_BAD_TOKENS:
        return -50
    score = 0
    if ns == "jeg":
        score += 10
    if tok_set & AMMO_TOKENS:
        score += 40
    elif any(k in local for k in ("ammo", "bullet", "round", "shell", "cartridge")):
        score += 25
    else:
        return 0
    if "rifle" in tok_set or "pistol" in tok_set or "shotgun" in tok_set:
        score += 8
    if "spectre" in tok_set or "creative" in tok_set or "flare" in tok_set:
        score -= 5
    return score


def _find_forbidden_hits(text: str) -> list[str]:
    low = text.lower()
    return [tok for tok in FORBIDDEN_ERROR_TOKENS if tok.lower() in low]


def _read_entry_text(entry: dict[str, Any]) -> str:
    parts = []
    for k in ("level", "logger", "thread", "message", "stacktrace", "exception", "class", "method", "detail", "modHint"):
        v = entry.get(k)
        if isinstance(v, str) and v:
            parts.append(v)
    return "\n".join(parts)


class JegLiveVerifier:
    def __init__(
        self,
        client: Any,
        out_dir: Path,
        *,
        max_guns: int = 3,
        settle_seconds: float = 1.5,
        keep_items: bool = False,
    ) -> None:
        self.client = client
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.max_guns = max(2, min(5, int(max_guns)))
        self.settle_seconds = max(0.3, float(settle_seconds))
        self.keep_items = bool(keep_items)
        self.checks: list[dict[str, Any]] = []
        self.screenshots: list[str] = []
        self.metadata: dict[str, Any] = {}

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.client.rpc(method, params or {})

    def cmd(self, command: str, wait_ticks: int = 2) -> dict[str, Any]:
        return self.rpc("world.command", {"command": command, "waitTicks": wait_ticks})

    def wait_for_task(self, task_id: str, timeout: float = 15.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        last: dict[str, Any] = {}
        while time.time() < deadline:
            last = self.rpc("task.status", {"id": task_id})
            task_obj = last.get("task") if isinstance(last.get("task"), dict) else last
            status = str(task_obj.get("status", task_obj.get("state", ""))).upper()
            if status in ("SUCCEEDED", "DONE", "COMPLETED", "FAILED", "CANCELLED", "CANCELED", "ERROR"):
                return last
            if task_obj.get("done") is True or task_obj.get("finished") is True:
                return last
            time.sleep(0.2)
        return {"ok": False, "error": f"Task {task_id} timed out after {timeout}s", "last": last}

    def task_succeeded(self, res: dict[str, Any]) -> bool:
        if not isinstance(res, dict):
            return False
        task_obj = res.get("task") if isinstance(res.get("task"), dict) else res
        status = str(task_obj.get("status", task_obj.get("state", ""))).upper()
        if status in ("FAILED", "CANCELLED", "CANCELED", "ERROR"):
            return False
        if status in ("SUCCEEDED", "DONE", "COMPLETED"):
            return True
        return _is_ok(res)

    def run_check(
        self,
        check_id: str,
        fn: Callable[[], tuple[bool, dict[str, Any], str | None]],
    ) -> bool:
        t0 = _now_ms()
        try:
            ok, evidence, err = fn()
        except Exception as exc:
            ok = False
            evidence = {}
            err = f"{type(exc).__name__}: {exc}"
        elapsed = _now_ms() - t0
        entry: dict[str, Any] = {
            "id": check_id,
            "status": "PASS" if ok else "FAIL",
            "elapsedMs": elapsed,
            "evidence": _json_safe(evidence),
        }
        if err:
            entry["error"] = err
        self.checks.append(entry)
        tag = "PASS" if ok else "FAIL"
        suffix = f" -- {err}" if err else ""
        print(f"[{tag}] {check_id} ({elapsed} ms){suffix}", flush=True)
        return ok

    def save_screenshot(self, filename: str) -> tuple[Path, bytes, dict[str, Any]]:
        target = self.out_dir / filename
        raw: bytes | None = None
        resp: dict[str, Any] = {}

        try:
            resp = self.rpc("vision.capture", {
                "format": "png",
                "includeBase64": True,
                "downscale": 1,
            })
            raw = _extract_b64_image(resp)
        except Exception as exc:
            resp = {"ok": False, "error": f"vision.capture failed: {exc}"}

        if raw is None:
            url = f"{self.client.base_url}/frame.png?downscale=1"
            headers = {"Authorization": f"Bearer {self.client.token}"} if getattr(self.client, "token", "") else {}
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=20.0) as http_resp:
                    body = http_resp.read()
                    if len(body) > 100:
                        raw = body
                        resp = {"ok": True, "source": "/frame.png", "bytes": len(body)}
            except (urllib.error.URLError, OSError) as exc:
                resp = {"ok": False, "error": f"/frame.png fallback failed: {exc}", "previous": resp}

        if raw is None:
            return target, b"", resp

        target.write_bytes(raw)
        self.screenshots.append(str(target))
        return target, raw, resp

    def discover_jeg_items(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """Dynamically discover real jeg:* firearms and ammo via knowledge.search."""
        queries: list[dict[str, Any]] = [
            {"q": "jeg", "type": "item", "limit": 200},
            {"q": "", "modId": "jeg", "type": "item", "limit": 200},
            {"q": "", "modId": "jegn", "type": "item", "limit": 100},
            {"q": "rifle", "modId": "jeg", "type": "item", "limit": 60},
            {"q": "pistol", "modId": "jeg", "type": "item", "limit": 60},
            {"q": "shotgun", "modId": "jeg", "type": "item", "limit": 60},
            {"q": "ammo", "modId": "jeg", "type": "item", "limit": 60},
            {"q": "round", "modId": "jeg", "type": "item", "limit": 60},
            {"q": "shell", "modId": "jeg", "type": "item", "limit": 60},
        ]
        seen: dict[str, dict[str, Any]] = {}
        query_counts: dict[str, int] = {}

        for params in queries:
            label = f"q={params.get('q', '')!r},mod={params.get('modId', '')!r}"
            try:
                res = self.rpc("knowledge.search", params)
            except Exception as exc:
                query_counts[label] = -1
                print(f"[WARN] knowledge.search({label}) failed: {exc}", flush=True)
                continue
            hits = _extract_list(res, "results", "items", "entries", "matches")
            query_counts[label] = len(hits)
            for h in hits:
                if not isinstance(h, dict):
                    continue
                kind = str(h.get("kind", "item")).lower()
                if kind and kind != "item":
                    continue
                iid = _item_id(h).lower()
                if not iid or ":" not in iid:
                    continue
                ns = iid.split(":", 1)[0]
                if ns not in JEG_NAMESPACES:
                    continue
                seen.setdefault(iid, {
                    "id": iid,
                    "displayName": str(h.get("displayName", h.get("name", ""))),
                    "modId": str(h.get("modId", ns)),
                })

        gun_candidates: list[dict[str, Any]] = []
        ammo_candidates: list[dict[str, Any]] = []
        for entry in seen.values():
            gs = _score_gun_candidate(entry["id"], entry["displayName"])
            if gs > 0:
                row = dict(entry)
                row["score"] = gs
                gun_candidates.append(row)
            am = _score_ammo_candidate(entry["id"], entry["displayName"])
            if am > 0:
                row = dict(entry)
                row["score"] = am
                ammo_candidates.append(row)

        gun_candidates.sort(key=lambda r: (-r["score"], r["id"]))
        ammo_candidates.sort(key=lambda r: (-r["score"], r["id"]))

        diag = {
            "queryCounts": query_counts,
            "totalJegItemsSeen": len(seen),
            "gunCandidatesFound": len(gun_candidates),
            "ammoCandidatesFound": len(ammo_candidates),
            "topGunCandidates": gun_candidates[:10],
            "topAmmoCandidates": ammo_candidates[:8],
        }
        return gun_candidates, ammo_candidates, diag

    def _collect_new_logs(self, since_seq: int, max_pages: int = 40) -> tuple[list[dict[str, Any]], int, bool]:
        entries: list[dict[str, Any]] = []
        cursor = max(0, int(since_seq))
        last_seq = cursor
        truncated = False
        for _ in range(max_pages):
            res = self.rpc("logs.recent", {"since": cursor, "limit": 500})
            batch = _extract_list(res, "entries", "logs")
            last_seq = max(last_seq, int(res.get("lastSeq", cursor) or cursor))
            for item in batch:
                if isinstance(item, dict):
                    entries.append(item)
                    seq = int(item.get("seq", cursor) or cursor)
                    if seq > cursor:
                        cursor = seq
            next_since = int(res.get("nextSince", cursor) or cursor)
            if next_since > cursor:
                cursor = next_since
            if not res.get("hasMore") or not batch:
                break
        else:
            truncated = True
        return entries, last_seq, truncated

    def _open_inventory_screen(self) -> tuple[bool, dict[str, Any]]:
        """Open player inventory via E keybind (with direct screen fallback)."""
        attempts: list[dict[str, Any]] = []

        def _check_open() -> dict[str, Any]:
            time.sleep(0.35)
            return self.rpc("ui.inspect", {"includeTooltips": False})

        # 1. Preferred: keyInventory keybind (E).
        r1 = self.rpc("ui.open_inventory", {"useKeybind": True})
        snap = _check_open()
        attempts.append({"method": "ui.open_inventory(useKeybind=true)", "resp": r1, "open": bool(snap.get("open")), "screenClass": snap.get("screenClass")})
        if snap.get("open") and "inventory" in str(snap.get("screenClass", "")).lower():
            return True, {"attempts": attempts, "snap": snap}

        # 2. Raw key tap 'e'.
        r2 = self.rpc("ui.key", {"key": "e", "action": "tap"})
        snap = _check_open()
        attempts.append({"method": "ui.key(e)", "resp": r2, "open": bool(snap.get("open")), "screenClass": snap.get("screenClass")})
        if snap.get("open") and "inventory" in str(snap.get("screenClass", "")).lower():
            return True, {"attempts": attempts, "snap": snap}

        # 3. Direct InventoryScreen open.
        r3 = self.rpc("ui.open_inventory", {"useKeybind": False})
        snap = _check_open()
        attempts.append({"method": "ui.open_inventory(useKeybind=false)", "resp": r3, "open": bool(snap.get("open")), "screenClass": snap.get("screenClass")})
        if snap.get("open"):
            return True, {"attempts": attempts, "snap": snap}

        return False, {"attempts": attempts, "snap": snap}

    def run(self) -> dict[str, Any]:
        started_ms = _now_ms()
        logs_baseline_seq = 0
        errors_baseline_seq = 0
        placed_target_pos: tuple[int, int, int] | None = None
        orig_target_block: str | None = None

        try:
            # Ensure clean in-world starting state.
            try:
                self.rpc("world.dismiss_pause")
                self.rpc("ui.close")
            except Exception:
                pass

            # Record baselines before touching JEG items.
            try:
                logs_baseline_seq = int(self.rpc("logs.recent", {"limit": 1}).get("lastSeq", 0) or 0)
            except Exception:
                logs_baseline_seq = 0
            try:
                errors_baseline_seq = int(self.rpc("errors.recent", {"limit": 1}).get("latestSeq", 0) or 0)
            except Exception:
                errors_baseline_seq = 0

            self.metadata["logsBaselineSeq"] = logs_baseline_seq
            self.metadata["errorsBaselineSeq"] = errors_baseline_seq

            # 1. Discover real JEG firearm items and ammo.
            gun_candidates: list[dict[str, Any]] = []
            ammo_candidates: list[dict[str, Any]] = []
            discovery_diag: dict[str, Any] = {}

            def check_discover() -> tuple[bool, dict[str, Any], str | None]:
                nonlocal gun_candidates, ammo_candidates, discovery_diag
                gun_candidates, ammo_candidates, discovery_diag = self.discover_jeg_items()
                ok = len(gun_candidates) >= 2 and len(ammo_candidates) >= 1
                err = None
                if len(gun_candidates) < 2:
                    err = f"Found only {len(gun_candidates)} JEG firearm candidate(s) (need >=2)"
                elif len(ammo_candidates) < 1:
                    err = "Found 0 JEG ammo items via knowledge.search"
                return ok, discovery_diag, err

            discovered = self.run_check("jeg.discover_items_and_ammo", check_discover)
            if not discovered and not gun_candidates:
                # Still run log/error audit below so report captures any crash evidence.
                pass

            # 2. /give 2-3 firearms + ammo into hotbar & inventory, open Inventory (E), capture inventory_jeg.png.
            given_guns: list[str] = []
            given_ammo: list[str] = []
            verified_guns: list[dict[str, Any]] = []
            primary_gun: str | None = None
            primary_slot: int = 0

            def check_give_and_inventory_render() -> tuple[bool, dict[str, Any], str | None]:
                nonlocal given_guns, given_ammo
                if not gun_candidates:
                    return False, {"reason": "no_candidates"}, "No JEG gun candidates to /give"

                self.cmd("gamemode creative @s", wait_ticks=2)
                self.cmd("clear @s", wait_ticks=2)

                chosen_guns = [c["id"] for c in gun_candidates[: self.max_guns]]
                chosen_ammo = [c["id"] for c in ammo_candidates[:3]]
                give_results: list[dict[str, Any]] = []

                for gid in chosen_guns:
                    r = self.cmd(f"give @s {gid} 1", wait_ticks=2)
                    give_results.append({"item": gid, "count": 1, "resp": r})
                    if _is_ok(r):
                        given_guns.append(gid)

                for aid in chosen_ammo:
                    r = self.cmd(f"give @s {aid} 64", wait_ticks=2)
                    give_results.append({"item": aid, "count": 64, "resp": r})
                    if _is_ok(r):
                        given_ammo.append(aid)

                # Also place a duplicate of the first firearm inside main inventory row
                # so GuiItemAtlas.drawToSlot renders it in both hotbar and main inventory grid.
                main_inv_copy: dict[str, Any] | None = None
                if given_guns:
                    try:
                        main_inv_copy = self.cmd(f"item replace entity @s inventory.0 with {given_guns[0]} 1", wait_ticks=2)
                    except Exception as exc:
                        main_inv_copy = {"ok": False, "error": str(exc)}

                time.sleep(0.35)
                inv = self.rpc("player.inventory", {"includeTooltips": False})
                present_guns = [g for g in given_guns if _inventory_slot_for_item(inv, g)[0] is not None]
                present_ammo = [a for a in given_ammo if _inventory_slot_for_item(inv, a)[0] is not None]

                opened, open_ev = self._open_inventory_screen()
                # Let Render thread execute GuiItemAtlas.drawToSlot -> AnimatedGunRenderer.submit across many frames.
                time.sleep(self.settle_seconds)
                snap_settled = self.rpc("ui.inspect", {"includeTooltips": False})
                slots = _extract_list(snap_settled, "slots")
                rendered_slot_ids = {
                    _item_id(s).lower() for s in slots if isinstance(s, dict) and _item_id(s)
                }
                guns_in_screen = [g for g in present_guns if g.lower() in rendered_slot_ids]

                shot_path, raw_png, shot_meta = self.save_screenshot("inventory_jeg.png")
                w, h = _png_dims(raw_png)
                shot_ok = raw_png.startswith(PNG_MAGIC) and len(raw_png) >= 2048 and w >= 200 and h >= 120

                # Close check happens in step 3; leave evidence complete here.
                ok = (
                    len(present_guns) >= 2
                    and opened
                    and len(guns_in_screen) >= 2
                    and shot_ok
                )
                ev = {
                    "givenGuns": given_guns,
                    "givenAmmo": given_ammo,
                    "presentGuns": present_guns,
                    "presentAmmo": present_ammo,
                    "mainInvCopy": main_inv_copy,
                    "giveResults": give_results,
                    "inventoryOpen": opened,
                    "openDetails": open_ev,
                    "screenClass": snap_settled.get("screenClass"),
                    "slotCount": len(slots),
                    "gunsVisibleInInventoryScreen": guns_in_screen,
                    "screenshotPath": str(shot_path),
                    "screenshotBytes": len(raw_png),
                    "screenshotDims": [w, h],
                    "screenshotOk": shot_ok,
                    "screenshotMeta": shot_meta,
                }
                err = None
                if not ok:
                    err = (
                        f"presentGuns={len(present_guns)} opened={opened} "
                        f"gunsInScreen={len(guns_in_screen)} shotOk={shot_ok} ({w}x{h}, {len(raw_png)}B)"
                    )
                return ok, ev, err

            self.run_check("jeg.give_and_inventory_render", check_give_and_inventory_render)

            # 3. Close inventory, select each firearm in hand, aim at safe target dummy,
            #    capture hand_jeg.png, and call combat.weapon_info / combat.shoot / combat.reload.
            def check_hand_render_and_combat() -> tuple[bool, dict[str, Any], str | None]:
                nonlocal verified_guns, primary_gun, primary_slot, placed_target_pos, orig_target_block

                close_res = self.rpc("ui.close")
                time.sleep(0.3)
                after_close = self.rpc("ui.inspect", {"includeTooltips": False})
                closed_ok = not bool(after_close.get("open"))

                # Fallback: if a stray screen stayed open, try Escape tap once.
                if not closed_ok:
                    self.rpc("ui.key", {"key": "escape", "action": "tap"})
                    time.sleep(0.3)
                    after_close = self.rpc("ui.inspect", {"includeTooltips": False})
                    closed_ok = not bool(after_close.get("open"))

                # Select every given gun in hotbar briefly so 1st-person render executes for each.
                inv = self.rpc("player.inventory", {"includeTooltips": False})
                per_gun_info: list[dict[str, Any]] = []
                for gid in given_guns:
                    section, slot = _inventory_slot_for_item(inv, gid)
                    if section != "hotbar" or slot is None or not (0 <= slot <= 8):
                        per_gun_info.append({"id": gid, "section": section, "slot": slot, "skipped": True})
                        continue
                    self.rpc("input.hotbar", {"slot": slot})
                    time.sleep(0.55)
                    winfo = self.rpc("combat.weapon_info")
                    is_jeg = (
                        _is_ok(winfo)
                        and (
                            bool(winfo.get("isFirearm"))
                            or str(winfo.get("weaponType", "")).upper() == "JEG_FIREARM"
                            or str(winfo.get("mod", "")).lower() in JEG_NAMESPACES
                        )
                    )
                    per_gun_info.append({
                        "id": gid,
                        "slot": slot,
                        "isJegFirearm": is_jeg,
                        "weaponInfo": winfo,
                    })
                    if is_jeg:
                        verified_guns.append({"id": gid, "slot": slot, "weaponInfo": winfo})

                if not verified_guns:
                    # Try backup candidates beyond the initial max_guns slice.
                    tried = set(given_guns)
                    for cand in gun_candidates[self.max_guns : self.max_guns + 3]:
                        gid = cand["id"]
                        if gid in tried:
                            continue
                        tried.add(gid)
                        self.cmd(f"item replace entity @s hotbar.0 with {gid} 1", wait_ticks=2)
                        self.rpc("input.hotbar", {"slot": 0})
                        time.sleep(0.55)
                        winfo = self.rpc("combat.weapon_info")
                        if _is_ok(winfo) and bool(winfo.get("isFirearm")):
                            verified_guns.append({"id": gid, "slot": 0, "weaponInfo": winfo})
                            per_gun_info.append({"id": gid, "slot": 0, "backup": True, "isJegFirearm": True, "weaponInfo": winfo})
                            break

                if not verified_guns:
                    return (
                        False,
                        {"closed": closed_ok, "perGunInfo": per_gun_info},
                        "No given JEG item was recognized as a firearm by combat.weapon_info",
                    )

                primary = verified_guns[0]
                primary_gun = primary["id"]
                primary_slot = int(primary["slot"])
                self.rpc("input.hotbar", {"slot": primary_slot})
                time.sleep(0.3)

                # Set up a safe target block + tagged armor stand 6 blocks ahead of player.
                vitals = self.rpc("player.vitals")
                px, py, pz, _, _ = _extract_player_pos(vitals)
                bx, by, bz = math.floor(px), math.floor(py), math.floor(pz)
                target_block_pos = (bx, by + 1, bz + 7)
                tx, ty, tz = bx + 0.5, by + 1.2, bz + 6.5

                try:
                    b_res = self.rpc("spatial.block_at", {"x": target_block_pos[0], "y": target_block_pos[1], "z": target_block_pos[2]})
                    orig_target_block = str(b_res.get("blockId", b_res.get("id", "minecraft:air")))
                except Exception:
                    orig_target_block = "minecraft:air"

                self.cmd(f"setblock {target_block_pos[0]} {target_block_pos[1]} {target_block_pos[2]} minecraft:target", wait_ticks=1)
                placed_target_pos = target_block_pos
                self.cmd(f"kill @e[tag={TARGET_TAG}]", wait_ticks=1)
                self.cmd(
                    f'summon minecraft:armor_stand {bx + 0.5} {by} {bz + 6.5} '
                    f'{{NoGravity:1b,Tags:["{TARGET_TAG}"],CustomName:\'{{"text":"JegVerifyTarget"}}\'}}',
                    wait_ticks=2,
                )

                aim_res = self.rpc("aim.look_at", {"x": tx, "y": ty, "z": tz, "instant": True})
                # Let 1st-person AnimatedGunRenderer render multiple frames cleanly.
                time.sleep(self.settle_seconds)

                shot_path, raw_png, shot_meta = self.save_screenshot("hand_jeg.png")
                w, h = _png_dims(raw_png)
                hand_shot_ok = raw_png.startswith(PNG_MAGIC) and len(raw_png) >= 2048 and w >= 200 and h >= 120

                winfo_primary = self.rpc("combat.weapon_info")
                winfo_ok = _is_ok(winfo_primary) and bool(winfo_primary.get("isFirearm"))

                shoot_res = self.rpc("combat.shoot", {
                    "x": tx,
                    "y": ty,
                    "z": tz,
                    "rounds": 2,
                    "ads": True,
                })
                shoot_tid = _extract_task_id(shoot_res)
                shoot_final = self.wait_for_task(shoot_tid, timeout=15.0) if shoot_tid else shoot_res
                shoot_ok = _is_ok(shoot_res) and self.task_succeeded(shoot_final)

                time.sleep(0.3)
                reload_res = self.rpc("combat.reload", {"wait": True})
                reload_tid = _extract_task_id(reload_res)
                reload_final = self.wait_for_task(reload_tid, timeout=15.0) if reload_tid else reload_res
                reload_ok = _is_ok(reload_res) and self.task_succeeded(reload_final)

                # Wait briefly for any async render/audio/log events to settle.
                time.sleep(0.8)

                ok = closed_ok and hand_shot_ok and winfo_ok and shoot_ok and reload_ok
                ev = {
                    "inventoryClosed": closed_ok,
                    "closeRes": close_res,
                    "primaryGun": primary_gun,
                    "primarySlot": primary_slot,
                    "verifiedGunsCount": len(verified_guns),
                    "perGunInfo": per_gun_info,
                    "targetPos": [tx, ty, tz],
                    "targetBlockPos": list(target_block_pos),
                    "aimRes": aim_res,
                    "weaponInfo": winfo_primary,
                    "weaponInfoOk": winfo_ok,
                    "shootInit": shoot_res,
                    "shootFinal": shoot_final,
                    "shootOk": shoot_ok,
                    "reloadInit": reload_res,
                    "reloadFinal": reload_final,
                    "reloadOk": reload_ok,
                    "screenshotPath": str(shot_path),
                    "screenshotBytes": len(raw_png),
                    "screenshotDims": [w, h],
                    "screenshotOk": hand_shot_ok,
                    "screenshotMeta": shot_meta,
                }
                err = None
                if not ok:
                    err = (
                        f"closed={closed_ok} handShot={hand_shot_ok} ({w}x{h}) "
                        f"winfo={winfo_ok} shoot={shoot_ok} reload={reload_ok}"
                    )
                return ok, ev, err

            self.run_check("jeg.hand_render_weapon_shoot_reload", check_hand_render_and_combat)

            # 4. Assert ZERO ExceptionInInitializerError, VanillaStateAccess,
            #    IllegalAccessException, crash-shield in logs.recent & errors.recent.
            def check_zero_crash_errors() -> tuple[bool, dict[str, Any], str | None]:
                new_logs, last_seq, logs_truncated = self._collect_new_logs(logs_baseline_seq)
                new_log_hits: list[dict[str, Any]] = []
                for entry in new_logs:
                    blob = _read_entry_text(entry)
                    matched = _find_forbidden_hits(blob)
                    if matched:
                        new_log_hits.append({
                            "seq": entry.get("seq"),
                            "level": entry.get("level"),
                            "logger": entry.get("logger"),
                            "matchedTokens": matched,
                            "message": str(entry.get("message", ""))[:300],
                        })

                # Also search the entire 10,000-entry ring buffer for any earlier occurrence (e.g. startup).
                full_buffer_hits: dict[str, list[dict[str, Any]]] = {}
                for token in FORBIDDEN_ERROR_TOKENS:
                    res = self.rpc("logs.recent", {"since": 0, "limit": 100, "search": token})
                    rows = _extract_list(res, "entries", "logs")
                    if rows:
                        full_buffer_hits[token] = [
                            {
                                "seq": r.get("seq"),
                                "level": r.get("level"),
                                "logger": r.get("logger"),
                                "message": str(r.get("message", ""))[:300],
                            }
                            for r in rows[:20]
                            if isinstance(r, dict)
                        ]

                # Also scan WARN+ buffer entries directly so stacktrace-only matches cannot slip past search().
                warn_res = self.rpc("logs.recent", {"since": 0, "limit": 2000, "level": "WARN"})
                for row in _extract_list(warn_res, "entries", "logs"):
                    if not isinstance(row, dict):
                        continue
                    blob = _read_entry_text(row)
                    for tok in _find_forbidden_hits(blob):
                        bucket = full_buffer_hits.setdefault(tok, [])
                        seq_val = row.get("seq")
                        if not any(existing.get("seq") == seq_val for existing in bucket) and len(bucket) < 20:
                            bucket.append({
                                "seq": seq_val,
                                "level": row.get("level"),
                                "logger": row.get("logger"),
                                "message": str(row.get("message", ""))[:300],
                            })

                # Check errors.recent (entire Crash Shield registry + new since baseline).
                err_resp = self.rpc("errors.recent", {"since": 0, "limit": 500, "includeStacktrace": True})
                err_rows = _extract_list(err_resp, "errors", "entries")
                new_err_rows = [
                    r for r in err_rows
                    if isinstance(r, dict) and int(r.get("seq", 0) or 0) > errors_baseline_seq
                ]
                err_token_hits: list[dict[str, Any]] = []
                for r in err_rows:
                    if not isinstance(r, dict):
                        continue
                    blob = _read_entry_text(r)
                    matched = _find_forbidden_hits(blob)
                    if matched or "animatedgunrenderer" in blob.lower() or str(r.get("modHint", "")).lower() in JEG_NAMESPACES:
                        err_token_hits.append({
                            "seq": r.get("seq"),
                            "modHint": r.get("modHint"),
                            "exception": r.get("exception"),
                            "class": r.get("class"),
                            "method": r.get("method"),
                            "count": r.get("count"),
                            "matchedTokens": matched,
                            "message": str(r.get("message", ""))[:300],
                        })

                errors_stats: dict[str, Any] = {}
                try:
                    errors_stats = self.rpc("errors.stats")
                except Exception as exc:
                    errors_stats = {"ok": False, "error": str(exc)}

                total_caught = int(err_resp.get("totalCaught", len(err_rows)) or 0)
                ok = (
                    not logs_truncated
                    and len(new_log_hits) == 0
                    and len(full_buffer_hits) == 0
                    and len(err_token_hits) == 0
                    and len(new_err_rows) == 0
                    and total_caught == 0
                )
                ev = {
                    "forbiddenTokens": list(FORBIDDEN_ERROR_TOKENS),
                    "logsBaselineSeq": logs_baseline_seq,
                    "logsLastSeq": last_seq,
                    "newLogsScanned": len(new_logs),
                    "logsTruncated": logs_truncated,
                    "newLogForbiddenHitsCount": len(new_log_hits),
                    "newLogForbiddenHits": new_log_hits[:20],
                    "fullBufferSearchHits": full_buffer_hits,
                    "errorsBaselineSeq": errors_baseline_seq,
                    "errorsReturned": len(err_rows),
                    "errorsTotalCaught": total_caught,
                    "newCrashShieldErrorsCount": len(new_err_rows),
                    "newCrashShieldErrors": _json_safe(new_err_rows[:10]),
                    "errorTokenOrJegHitsCount": len(err_token_hits),
                    "errorTokenOrJegHits": err_token_hits[:20],
                    "errorsStats": errors_stats,
                }
                err = None
                if not ok:
                    err = (
                        f"newLogHits={len(new_log_hits)} fullBufferHitTokens={sorted(full_buffer_hits.keys())} "
                        f"errTokenOrJegHits={len(err_token_hits)} newCrashShield={len(new_err_rows)} "
                        f"totalCaught={total_caught} logsTruncated={logs_truncated}"
                    )
                return ok, ev, err

            self.run_check("jeg.zero_forbidden_errors_and_crash_shield", check_zero_crash_errors)
        finally:
            try:
                self.rpc("combat.stop")
            except Exception:
                pass
            try:
                self.rpc("aim.stop")
            except Exception:
                pass
            try:
                self.rpc("ui.close")
            except Exception:
                pass
            try:
                self.cmd(f"kill @e[tag={TARGET_TAG}]", wait_ticks=1)
            except Exception:
                pass
            if placed_target_pos is not None:
                tx_b, ty_b, tz_b = placed_target_pos
                restore = orig_target_block if orig_target_block and ":" in orig_target_block else "minecraft:air"
                try:
                    self.cmd(f"setblock {tx_b} {ty_b} {tz_b} {restore}", wait_ticks=1)
                except Exception:
                    pass
            if not self.keep_items:
                try:
                    self.cmd("clear @s", wait_ticks=1)
                except Exception:
                    pass

        finished_ms = _now_ms()
        passed = sum(1 for c in self.checks if c["status"] == "PASS")
        failed = sum(1 for c in self.checks if c["status"] == "FAIL")
        all_passed = failed == 0 and len(self.checks) == 4

        report = {
            "suite": "oalgomind_jeg_4N5K6yk_verify",
            "issue": "https://p.kdan.dev/4N5K6yk",
            "targetFix": "jegn-1.8.5+neoforge26.4.jar AnimatedGunRenderer$VanillaStateAccess IllegalAccessException",
            "startedAtMs": started_ms,
            "finishedAtMs": finished_ms,
            "elapsedMs": finished_ms - started_ms,
            "baseUrl": getattr(self.client, "base_url", ""),
            "outDir": str(self.out_dir),
            "totalChecks": len(self.checks),
            "passed": passed,
            "failed": failed,
            "allPassed": all_passed,
            "screenshots": self.screenshots,
            "metadata": self.metadata,
            "checks": self.checks,
        }
        report_path = self.out_dir / "report.json"
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"\n=== JEG 4N5K6yk VERIFY: {passed}/{len(self.checks)} PASS, {failed} FAIL -> {report_path} ===",
            flush=True,
        )
        return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Live verification that JEG AnimatedGunRenderer$VanillaStateAccess crash (4N5K6yk) is fixed."
    )
    parser.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT_DIR),
        help="Output directory for inventory_jeg.png, hand_jeg.png, and report.json.",
    )
    parser.add_argument(
        "--game-dir",
        default=None,
        help="Minecraft game directory containing .oalgomind-session.json.",
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP/RPC timeout in seconds.")
    parser.add_argument("--max-guns", type=int, default=3, help="Number of distinct JEG firearms to give/render (2-5).")
    parser.add_argument(
        "--settle-seconds",
        type=float,
        default=1.5,
        help="Seconds to let the Render thread draw inventory and 1st-person gun frames.",
    )
    parser.add_argument(
        "--keep-items",
        action="store_true",
        help="Do not clear given JEG items at cleanup.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "report.json"

    if OalgoMindClient is None:
        err = f"Could not import oalgomind_sdk.OalgoMindClient: {_SDK_IMPORT_ERROR}"
        print(f"ERROR: {err}", file=sys.stderr)
        report_path.write_text(
            json.dumps({"suite": "oalgomind_jeg_4N5K6yk_verify", "allPassed": False, "error": err}, indent=2),
            encoding="utf-8",
        )
        return 2

    try:
        client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=args.timeout)
    except Exception as exc:
        err = f"Failed to initialize OalgoMindClient session: {type(exc).__name__}: {exc}"
        print(f"ERROR: {err}", file=sys.stderr)
        report_path.write_text(
            json.dumps({"suite": "oalgomind_jeg_4N5K6yk_verify", "allPassed": False, "error": err}, indent=2),
            encoding="utf-8",
        )
        return 2

    try:
        verifier = JegLiveVerifier(
            client=client,
            out_dir=out_dir,
            max_guns=args.max_guns,
            settle_seconds=args.settle_seconds,
            keep_items=args.keep_items,
        )
        report = verifier.run()
        return 0 if report["allPassed"] else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
