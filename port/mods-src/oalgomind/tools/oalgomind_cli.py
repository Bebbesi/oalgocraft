"""Scriptable JSON-output CLI wrapping :class:`oalgomind_sdk.OalgoMindClient`.

Stdlib only. Always emits clean UTF-8 JSON to stdout and returns meaningful exit codes:
  0: success
  1: application error (``{"ok": false}``) or invalid payload
  2: CLI usage error
  3: connection error
  4: authentication error
  5: timeout
  6: JSON-RPC protocol error
  130: interrupted
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

try:
    from oalgomind_sdk import (
        DEFAULT_TCP_PORT,
        DEFAULT_TIMEOUT,
        OalgoMindAuthError,
        OalgoMindClient,
        OalgoMindConnectionError,
        OalgoMindError,
        OalgoMindRpcError,
        OalgoMindTimeoutError,
    )
except ImportError:
    from tools.oalgomind_sdk import (
        DEFAULT_TCP_PORT,
        DEFAULT_TIMEOUT,
        OalgoMindAuthError,
        OalgoMindClient,
        OalgoMindConnectionError,
        OalgoMindError,
        OalgoMindRpcError,
        OalgoMindTimeoutError,
    )


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _emit_json(data: Any, *, compact: bool = False) -> None:
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _parse_json_arg(raw: str | None, default: Any, label: str) -> Any:
    if raw is None or not raw.strip():
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON for {label}: {exc}") from exc


def _build_client(args: argparse.Namespace) -> OalgoMindClient:
    if args.url:
        return OalgoMindClient(
            base_url=args.url,
            token=args.token or "",
            tcp_port=args.tcp_port if args.tcp_port is not None else DEFAULT_TCP_PORT,
            timeout=args.timeout,
            game_dir=args.game_dir,
            auto_reload_session=bool(args.game_dir),
        )
    client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=args.timeout)
    if args.token:
        client.token = args.token
    if args.tcp_port is not None:
        client.tcp_port = args.tcp_port
    return client


def _maybe_wait(client: OalgoMindClient, res: dict[str, Any], should_wait: bool, timeout: float) -> dict[str, Any]:
    if not should_wait:
        return res
    task_id = res.get("taskId") or res.get("id")
    if isinstance(res.get("task"), dict):
        task_id = task_id or res["task"].get("id")
    if not task_id:
        return res
    return client.wait_task(str(task_id), timeout=timeout)


def _add_subcommands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    # Core / Bridge
    sub.add_parser("health", help="Probe GET /health")

    p = sub.add_parser("methods", help="List registered RPC methods")
    p.add_argument("--details", action="store_true")

    p = sub.add_parser("rpc", help="Invoke raw JSON-RPC method")
    p.add_argument("method")
    p.add_argument("params", nargs="?", default="{}")

    p = sub.add_parser("batch", help="Invoke JSON-RPC batch array")
    p.add_argument("calls", help='JSON array of {"method":..., "params":{...}}')

    p = sub.add_parser("tcp", help="Send command over TCP NDJSON port 28766")
    p.add_argument("cmd")
    p.add_argument("args_json", nargs="?", default="{}")

    p = sub.add_parser("events", help="Stream SSE /events as NDJSON")
    p.add_argument("--topics", default=None)
    p.add_argument("--since", type=int, default=0)
    p.add_argument("--limit", type=int, default=0, help="0 = stream until Ctrl-C")
    p.add_argument("--no-reconnect", action="store_true")

    sub.add_parser("session-info", help="Fetch session.info metadata")

    # State / Vitals / Inventory / Perf
    p = sub.add_parser("state", help="Fetch compact unified state snapshot")
    p.add_argument("--include-inventory", action="store_true")

    sub.add_parser("vitals", help="Fetch player vitals")

    p = sub.add_parser("inventory", aliases=["inv"], help="Fetch player inventory")
    p.add_argument("--tooltips", action="store_true")

    sub.add_parser("perf", help="Fetch FPS/TPS/heap stats")

    # Vision
    p = sub.add_parser("screenshot", aliases=["snap"], help="Capture frame (save or base64)")
    p.add_argument("--path", default=None)
    p.add_argument("--fmt", choices=["png", "jpg", "jpeg"], default="png")
    p.add_argument("--downscale", type=int, default=1)
    p.add_argument("--max-width", type=int, default=None)
    p.add_argument("--max-height", type=int, default=None)
    p.add_argument("--quality", type=float, default=None)
    p.add_argument("--overlay", action="store_true")

    p = sub.add_parser("panorama", help="Capture multi-angle panorama")
    p.add_argument("--angles", type=int, default=4)
    p.add_argument("--settle-frames", type=int, default=3)
    p.add_argument("--downscale", type=int, default=2)

    sub.add_parser("vision-info", help="Fetch render target & camera metadata")

    # Spatial / Entities / Hazards / Raycast
    p = sub.add_parser("scan", help="Scan 3D voxel grid around player")
    p.add_argument("--rx", type=int, default=8)
    p.add_argument("--ry", type=int, default=6)
    p.add_argument("--rz", type=int, default=8)
    p.add_argument("--full", action="store_true", help="Set compact=false")

    p = sub.add_parser("find-blocks", help="Search nearby blocks")
    p.add_argument("--query", default=None)
    p.add_argument("--category", default=None)
    p.add_argument("--rx", type=int, default=12)
    p.add_argument("--ry", type=int, default=8)
    p.add_argument("--rz", type=int, default=12)
    p.add_argument("--limit", type=int, default=50)

    p = sub.add_parser("heightmap", help="Compute 2D elevation & hazard map")
    p.add_argument("--radius", type=int, default=16)

    p = sub.add_parser("block-at", help="Inspect BlockState at coordinates")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)

    p = sub.add_parser("entities", help="Scan nearby entities")
    p.add_argument("--radius", type=float, default=48.0)
    p.add_argument("--filter", default=None)
    p.add_argument("--limit", type=int, default=100)

    p = sub.add_parser("threats", help="List hostile threats & incoming projectiles")
    p.add_argument("--radius", type=float, default=48.0)

    p = sub.add_parser("hazards", help="Scan nearby environmental hazards")
    p.add_argument("--radius", type=int, default=8)

    p = sub.add_parser("raycast", help="Cast ray from player eye")
    p.add_argument("--yaw", type=float, default=None)
    p.add_argument("--pitch", type=float, default=None)
    p.add_argument("--distance", type=float, default=64.0)

    p = sub.add_parser("block-entity", help="Dump BlockEntity NBT at coordinates")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)

    p = sub.add_parser("capabilities", help="Inspect Transfer API capabilities at coordinates")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)

    # Audio / Chat / Logs / Errors
    p = sub.add_parser("audio", help="Read recent spatialized audio events")
    p.add_argument("--since", type=int, default=0)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--category", default=None)
    p.add_argument("--min-volume", type=float, default=None)

    p = sub.add_parser("chat", help="Read recent chat messages")
    p.add_argument("--since", type=int, default=0)
    p.add_argument("--limit", type=int, default=50)

    p = sub.add_parser("chat-send", help="Send chat message or slash command")
    p.add_argument("message")

    p = sub.add_parser("logs", help="Read recent Log4j2 log entries")
    p.add_argument("--since", type=int, default=0)
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--level", default=None)
    p.add_argument("--search", default=None)
    p.add_argument("--logger", default=None)

    p = sub.add_parser("errors", help="Read recent CrashShield errors")
    p.add_argument("--since", type=int, default=0)
    p.add_argument("--limit", type=int, default=50)

    # UI
    p = sub.add_parser("ui", help="Inspect active Screen and ContainerMenu")
    p.add_argument("--tooltips", action="store_true")
    p.add_argument("--hidden", action="store_true")

    p = sub.add_parser("ui-click", help="Click active Screen element or coordinates")
    p.add_argument("--x", type=float, default=None)
    p.add_argument("--y", type=float, default=None)
    p.add_argument("--widget-index", type=int, default=None)
    p.add_argument("--text", default=None)
    p.add_argument("--class-contains", default=None)
    p.add_argument("--button", type=int, default=0)
    p.add_argument("--double", action="store_true")

    p = sub.add_parser("ui-type", help="Type text into focused or targeted EditBox")
    p.add_argument("text")
    p.add_argument("--widget-index", type=int, default=None)
    p.add_argument("--target-text", default=None)
    p.add_argument("--clear", action="store_true")
    p.add_argument("--submit", action="store_true")

    p = sub.add_parser("ui-key", help="Send keyboard event")
    p.add_argument("key")
    p.add_argument("--action", choices=["tap", "press", "release"], default="tap")
    p.add_argument("--shift", action="store_true")
    p.add_argument("--ctrl", action="store_true")
    p.add_argument("--alt", action="store_true")

    p = sub.add_parser("ui-slot", help="Interact with container slot")
    p.add_argument("slot_index", type=int)
    p.add_argument(
        "--action",
        choices=["pickup", "right_click", "quick_move", "swap", "clone", "throw", "pickup_all"],
        default="pickup",
    )
    p.add_argument("--button", type=int, default=0)
    p.add_argument("--wait-ticks", type=int, default=None)

    sub.add_parser("ui-close", help="Close active Screen")

    p = sub.add_parser("ui-jei-search", help="Set JEI overlay search text")
    p.add_argument("query")

    # Motor / Nav / Mine
    p = sub.add_parser("move", help="Drive virtual movement inputs")
    p.add_argument("--forward", action="store_true")
    p.add_argument("--back", action="store_true")
    p.add_argument("--left", action="store_true")
    p.add_argument("--right", action="store_true")
    p.add_argument("--jump", action="store_true")
    p.add_argument("--sneak", action="store_true")
    p.add_argument("--sprint", action="store_true")
    p.add_argument("--ticks", type=int, default=10)

    sub.add_parser("stop", help="Stop all virtual movement inputs")

    p = sub.add_parser("hotbar", help="Select hotbar slot 0-8")
    p.add_argument("slot", type=int)

    p = sub.add_parser("look", help="Aim at coordinates (x,y,z) or direction (yaw,pitch)")
    p.add_argument("--x", type=float, default=None)
    p.add_argument("--y", type=float, default=None)
    p.add_argument("--z", type=float, default=None)
    p.add_argument("--yaw", type=float, default=None)
    p.add_argument("--pitch", type=float, default=None)
    p.add_argument("--speed", type=float, default=None)
    p.add_argument("--instant", action="store_true")

    p = sub.add_parser("nav-plan", help="Plan 3D A* path without moving")
    p.add_argument("x", type=float)
    p.add_argument("y", type=float)
    p.add_argument("z", type=float)
    p.add_argument("--tolerance", type=float, default=1.0)
    p.add_argument("--allow-dig", action="store_true")
    p.add_argument("--allow-place", action="store_true")
    p.add_argument("--allow-fly", action="store_true")
    p.add_argument("--no-parkour", action="store_true")
    p.add_argument("--allow-hazards", action="store_true")
    p.add_argument("--max-nodes", type=int, default=4000)

    p = sub.add_parser("nav-goto", help="Navigate autonomously to target coordinates")
    p.add_argument("x", type=float)
    p.add_argument("y", type=float)
    p.add_argument("z", type=float)
    p.add_argument("--tolerance", type=float, default=1.0)
    p.add_argument("--allow-dig", action="store_true")
    p.add_argument("--allow-place", action="store_true")
    p.add_argument("--allow-fly", action="store_true")
    p.add_argument("--no-parkour", action="store_true")
    p.add_argument("--allow-hazards", action="store_true")
    p.add_argument("--max-ticks", type=int, default=600)
    p.add_argument("--wait", action="store_true")

    p = sub.add_parser("mine-block", help="Safely mine a single block")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)
    p.add_argument("--force", action="store_true")
    p.add_argument("--wait", action="store_true")

    p = sub.add_parser("mine-vein", help="Safely mine a connected ore/block vein")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)
    p.add_argument("--max-blocks", type=int, default=64)
    p.add_argument("--force", action="store_true")
    p.add_argument("--wait", action="store_true")

    p = sub.add_parser("mine-check-safety", help="Check pre-break hazard safety")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)

    # Survival
    sub.add_parser("survival-status", help="Inspect survival reflex engine status")

    p = sub.add_parser("survival-configure", help="Configure survival reflexes")
    p.add_argument("--json", default=None, help="Raw JSON config object")
    p.add_argument("--auto-eat", choices=["true", "false"], default=None)
    p.add_argument("--eat-threshold", type=int, default=None)
    p.add_argument("--auto-armor", choices=["true", "false"], default=None)
    p.add_argument("--auto-offhand", choices=["true", "false"], default=None)
    p.add_argument("--lava-rescue", choices=["true", "false"], default=None)
    p.add_argument("--mlg-fall", choices=["true", "false"], default=None)
    p.add_argument("--drowning-rescue", choices=["true", "false"], default=None)
    p.add_argument("--creeper-reflex", choices=["true", "false"], default=None)
    p.add_argument("--auto-torch", choices=["true", "false"], default=None)

    # Combat
    p = sub.add_parser("combat-engage", help="Engage target entity or nearest hostile")
    p.add_argument("--uuid", default=None)
    p.add_argument("--entity-id", type=int, default=None)
    p.add_argument("--weapon-mode", default=None)
    p.add_argument("--max-ticks", type=int, default=None)

    p = sub.add_parser("combat-shoot", help="Aim and shoot bow or modded firearm")
    p.add_argument("--x", type=float, default=None)
    p.add_argument("--y", type=float, default=None)
    p.add_argument("--z", type=float, default=None)
    p.add_argument("--uuid", default=None)
    p.add_argument("--entity-id", type=int, default=None)
    p.add_argument("--rounds", type=int, default=1)
    p.add_argument("--no-ads", action="store_true")

    p = sub.add_parser("combat-reload", help="Reload held modded firearm")
    p.add_argument("--no-wait", action="store_true")

    sub.add_parser("combat-weapon-info", help="Inspect held weapon")

    # Crafting / Blocks
    p = sub.add_parser("craft-plan", help="Compute crafting dependency plan")
    p.add_argument("item")
    p.add_argument("--count", type=int, default=1)

    p = sub.add_parser("craft-execute", help="Execute crafting recipe")
    p.add_argument("item")
    p.add_argument("--count", type=int, default=1)

    p = sub.add_parser("block-place", help="Place block at coordinates")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)
    p.add_argument("item")
    p.add_argument("--face", default=None)
    p.add_argument("--sneak", action="store_true")

    p = sub.add_parser("block-interact", help="Right-click block or machine")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)
    p.add_argument("--face", default=None)
    p.add_argument("--hand", default=None)
    p.add_argument("--assemble-clicks", type=int, default=None)
    p.add_argument("--wait-screen-ticks", type=int, default=None)

    # Schematics & Factory Verification
    sub.add_parser("schematic-list", help="List available schematics")

    p = sub.add_parser("schematic-inspect", help="Inspect schematic metadata")
    p.add_argument("--path", default=None)
    p.add_argument("--name", default=None)

    p = sub.add_parser("schematic-bom", help="Compute schematic bill of materials")
    p.add_argument("--path", default=None)
    p.add_argument("--name", default=None)

    p = sub.add_parser("schematic-build", help="Build schematic at origin")
    p.add_argument("origin_x", type=int)
    p.add_argument("origin_y", type=int)
    p.add_argument("origin_z", type=int)
    p.add_argument("--path", default=None)
    p.add_argument("--name", default=None)
    p.add_argument("--mode", choices=["test", "player"], default="test")
    p.add_argument("--post-cmd", action="append", default=None)

    p = sub.add_parser("factory-snapshot", help="Capture NBT + capabilities snapshot")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.add_argument("z", type=int)

    p = sub.add_parser("factory-verify", help="Verify factory checks BEFORE -> AFTER")
    p.add_argument("checks_json", help="JSON array of FactoryCheckSpec objects")
    p.add_argument("--origin-x", type=int, default=0)
    p.add_argument("--origin-y", type=int, default=0)
    p.add_argument("--origin-z", type=int, default=0)
    p.add_argument("--settle-ticks", type=int, default=120)

    sub.add_parser("factory-manifest", help="Load 49-factory manifest")

    # Knowledge
    p = sub.add_parser("knowledge-search", help="Search modpack registry & knowledge")
    p.add_argument("query")
    p.add_argument("--type", default=None)
    p.add_argument("--mod-id", default=None)
    p.add_argument("--limit", type=int, default=25)

    p = sub.add_parser("knowledge-recipes", help="Lookup recipes for item ID")
    p.add_argument("item")
    p.add_argument("--type", default=None)
    p.add_argument("--limit", type=int, default=25)

    p = sub.add_parser("knowledge-playbook", help="Lookup Minecraft/mod playbook")
    p.add_argument("topic", nargs="?", default=None)
    p.add_argument("--query", default=None)

    sub.add_parser("knowledge-mods", help="List loaded mods")
    sub.add_parser("knowledge-ages", help="Read OalgoCraft progression ages")

    p = sub.add_parser("knowledge-quests", help="Search FTB Quests")
    p.add_argument("--query", default=None)
    p.add_argument("--chapter", default=None)
    p.add_argument("--limit", type=int, default=25)

    # World
    sub.add_parser("world-status", help="Inspect world/session state")

    p = sub.add_parser("world-cmd", help="Execute Minecraft slash command")
    p.add_argument("command")
    p.add_argument("--wait-ticks", type=int, default=None)

    sub.add_parser("world-list-saves", help="List singleplayer save folders")

    p = sub.add_parser("world-open", help="Open singleplayer save")
    p.add_argument("save")

    p = sub.add_parser("world-create-flat", help="Create fresh superflat QA world")
    p.add_argument("name", nargs="?", default="OalgoMind_QA_Arena")
    p.add_argument("--seed", type=int, default=None)

    p = sub.add_parser("world-join-server", help="Connect to multiplayer server")
    p.add_argument("address")

    sub.add_parser("world-disconnect", help="Disconnect to TitleScreen")

    # Tasks
    p = sub.add_parser("task-list", help="List active and historical tasks")
    p.add_argument("--active-only", action="store_true")

    p = sub.add_parser("task-status", help="Check task status")
    p.add_argument("task_id")

    p = sub.add_parser("task-cancel", help="Cancel task")
    p.add_argument("task_id")

    sub.add_parser("task-cancel-all", help="Cancel all active tasks")

    p = sub.add_parser("task-wait", help="Wait for task completion")
    p.add_argument("task_id")
    p.add_argument("--timeout", type=float, default=60.0)

    # Embodied AI Companions & Voice
    p_comp = sub.add_parser("companion", aliases=["comp"], help="Manage embodied AI companions and voice")
    comp_sub = p_comp.add_subparsers(dest="companion_action", required=True)

    p = comp_sub.add_parser("spawn", help="Spawn an AI companion")
    p.add_argument("--preset", default=None)
    p.add_argument("--name", default=None)
    p.add_argument("--role", default=None)
    p.add_argument("--skin", default=None)
    p.add_argument("--ai-mode", choices=["external", "hybrid", "local"], default=None)
    p.add_argument("--x", type=float, default=None)
    p.add_argument("--y", type=float, default=None)
    p.add_argument("--z", type=float, default=None)

    p = comp_sub.add_parser("list", help="List active companions")
    p.add_argument("--all", action="store_true")

    p = comp_sub.add_parser("dismiss", help="Dismiss a companion or all companions")
    p.add_argument("name", nargs="?", default=None)
    p.add_argument("--all", action="store_true")

    p = comp_sub.add_parser("status", help="Inspect companion status")
    p.add_argument("name", nargs="?", default=None)

    p = comp_sub.add_parser("say", help="Make a companion send a chat message")
    p.add_argument("text")
    p.add_argument("--name", default=None)
    p.add_argument("--broadcast", action="store_true")

    p = comp_sub.add_parser("speak", help="Synthesize TTS WAV and play aloud in Simple Voice Chat")
    p.add_argument("text")
    p.add_argument("--name", default=None)
    p.add_argument("--lang", default="it")
    p.add_argument("--tts", choices=["auto", "windows", "openai", "edge", "piper", "custom"], default="auto")
    p.add_argument("--voice", default=None)
    p.add_argument("--interrupt", action="store_true")
    p.add_argument("--chat", action="store_true", help="Also emit chat line via companion.say")

    p = comp_sub.add_parser("order", help="Send a natural-language IT/EN order")
    p.add_argument("text")
    p.add_argument("--name", default=None)
    p.add_argument("--lang", default=None)

    p = comp_sub.add_parser("mode", help="Switch companion AI mode")
    p.add_argument("mode", choices=["external", "hybrid", "local"])
    p.add_argument("--name", default=None)

    p = comp_sub.add_parser("follow", help="Order companion to follow owner")
    p.add_argument("--name", default=None)

    p = comp_sub.add_parser("stay", help="Order companion to stay in place")
    p.add_argument("--name", default=None)

    p = comp_sub.add_parser("stop", help="Stop companion tasks and movement")
    p.add_argument("--name", default=None)
    p.add_argument("--all", action="store_true")

    p = comp_sub.add_parser("teleport", aliases=["tp"], help="Teleport companion to player or coords")
    p.add_argument("--name", default=None)
    p.add_argument("--x", type=float, default=None)
    p.add_argument("--y", type=float, default=None)
    p.add_argument("--z", type=float, default=None)

    p = comp_sub.add_parser("guard", help="Order companion to guard owner perimeter")
    p.add_argument("--name", default=None)
    p.add_argument("--radius", type=float, default=16.0)

    p = comp_sub.add_parser("voice", help="Voice status, recent utterances, mute, stop, config")
    p.add_argument(
        "voice_action",
        choices=["status", "recent", "stop", "listen-on", "listen-off", "mute", "unmute", "audio"],
    )
    p.add_argument("--utterance-id", default=None)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--name", default=None)
    p.add_argument("--all", action="store_true")

    # Live Mod Debugging & Server Diagnostics
    p_dbg = sub.add_parser("debug", help="Inspect blocks/entities/areas, smoke-test mods, and check server perf")
    dbg_sub = p_dbg.add_subparsers(dest="debug_action", required=True)

    p = dbg_sub.add_parser("inspect", help="Inspect block coordinates or entity")
    p.add_argument("x", nargs="?", type=int, default=None)
    p.add_argument("y", nargs="?", type=int, default=None)
    p.add_argument("z", nargs="?", type=int, default=None)
    p.add_argument("--entity-uuid", default=None)
    p.add_argument("--entity-id", type=int, default=None)
    p.add_argument("--dimension", default=None)

    p = dbg_sub.add_parser("area", help="Audit nearby area for mob spam, ticking BEs, chunks, and hazards")
    p.add_argument("--x", type=int, default=None)
    p.add_argument("--y", type=int, default=None)
    p.add_argument("--z", type=int, default=None)
    p.add_argument("--radius", type=int, default=24)
    p.add_argument("--dimension", default=None)

    dbg_sub.add_parser("perf", help="Read rolling server TPS, MSPT p95/max, heap, and load")

    p = dbg_sub.add_parser("logs", help="Read server-side WARN/ERROR log buffer")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--level", default=None)
    p.add_argument("--search", default=None)

    p = dbg_sub.add_parser("test-block", help="Smoke test placing/interacting with a block")
    p.add_argument("block_id")
    p.add_argument("--x", type=int, default=None)
    p.add_argument("--y", type=int, default=None)
    p.add_argument("--z", type=int, default=None)
    p.add_argument("--no-interact", action="store_true")
    p.add_argument("--no-cleanup", action="store_true")

    p = dbg_sub.add_parser("test-item", help="Smoke test inspecting/using an item")
    p.add_argument("item_id")
    p.add_argument("--action", default="inspect")

    p = dbg_sub.add_parser("test-recipe", help="Verify recipe presence and craftability")
    p.add_argument("recipe_or_item")

    p = dbg_sub.add_parser("test-entity", help="Smoke test spawning/ticking an entity")
    p.add_argument("entity_type")
    p.add_argument("--no-cleanup", action="store_true")

    p = dbg_sub.add_parser("audit-mod", help="Summarize blocks/items/entities/recipes for a mod")
    p.add_argument("mod_id")
    p.add_argument("--radius", type=int, default=32)


def _dispatch(client: OalgoMindClient, args: argparse.Namespace) -> Any:
    cmd = args.subcommand
    if cmd == "health":
        return client.health()
    if cmd == "methods":
        return client.rpc_methods(details=args.details)
    if cmd == "rpc":
        params = _parse_json_arg(args.params, {}, "params")
        if not isinstance(params, dict):
            raise ValueError("RPC params must be a JSON object")
        return client.rpc(args.method, params)
    if cmd == "batch":
        calls = _parse_json_arg(args.calls, [], "calls")
        if not isinstance(calls, list):
            raise ValueError("Batch calls must be a JSON array")
        return client.rpc_batch(calls)
    if cmd == "tcp":
        payload = _parse_json_arg(args.args_json, {}, "args")
        if not isinstance(payload, dict):
            raise ValueError("TCP args must be a JSON object")
        return client.tcp_cmd(args.cmd, payload)
    if cmd == "events":
        count = 0
        for ev in client.stream_events(
            topics=args.topics,
            since=args.since,
            reconnect=not args.no_reconnect,
        ):
            _emit_json(ev, compact=True)
            count += 1
            if args.limit > 0 and count >= args.limit:
                break
        return None
    if cmd == "session-info":
        return client.session_info()
    if cmd == "state":
        return client.state(include_inventory=args.include_inventory)
    if cmd == "vitals":
        return client.vitals()
    if cmd in ("inventory", "inv"):
        return client.inventory(include_tooltips=args.tooltips)
    if cmd == "perf":
        return client.perf_stats()
    if cmd in ("screenshot", "snap"):
        return client.screenshot(
            path=args.path,
            fmt=args.fmt,
            downscale=args.downscale,
            max_width=args.max_width,
            max_height=args.max_height,
            quality=args.quality,
            overlay=True if args.overlay else None,
        )
    if cmd == "panorama":
        return client.panorama(angles=args.angles, settle_frames=args.settle_frames, downscale=args.downscale)
    if cmd == "vision-info":
        return client.vision_info()
    if cmd == "scan":
        return client.spatial_scan(rx=args.rx, ry=args.ry, rz=args.rz, compact=not args.full)
    if cmd == "find-blocks":
        return client.find_blocks(
            query=args.query, category=args.category, rx=args.rx, ry=args.ry, rz=args.rz, limit=args.limit
        )
    if cmd == "heightmap":
        return client.heightmap(radius=args.radius)
    if cmd == "block-at":
        return client.block_at(args.x, args.y, args.z)
    if cmd == "entities":
        return client.entities(radius=args.radius, filter=args.filter, limit=args.limit)
    if cmd == "threats":
        return client.threats(radius=args.radius)
    if cmd == "hazards":
        return client.hazards(radius=args.radius)
    if cmd == "raycast":
        return client.raycast(yaw=args.yaw, pitch=args.pitch, distance=args.distance)
    if cmd == "block-entity":
        return client.block_entity(args.x, args.y, args.z)
    if cmd == "capabilities":
        return client.capabilities(args.x, args.y, args.z)
    if cmd == "audio":
        return client.audio_recent(
            since=args.since, limit=args.limit, category=args.category, min_volume=args.min_volume
        )
    if cmd == "chat":
        return client.chat_recent(since=args.since, limit=args.limit)
    if cmd == "chat-send":
        return client.chat_send(args.message)
    if cmd == "logs":
        return client.logs_recent(
            since=args.since, limit=args.limit, level=args.level, search=args.search, logger=args.logger
        )
    if cmd == "errors":
        return client.errors_recent(since=args.since, limit=args.limit)
    if cmd == "ui":
        return client.ui_inspect(include_tooltips=args.tooltips, include_hidden=args.hidden)
    if cmd == "ui-click":
        return client.ui_click(
            x=args.x,
            y=args.y,
            widget_index=args.widget_index,
            text=args.text,
            class_contains=args.class_contains,
            button=args.button,
            double_click=args.double,
        )
    if cmd == "ui-type":
        return client.ui_type(
            args.text,
            widget_index=args.widget_index,
            target_text=args.target_text,
            clear=args.clear,
            submit=args.submit,
        )
    if cmd == "ui-key":
        return client.ui_key(args.key, action=args.action, shift=args.shift, ctrl=args.ctrl, alt=args.alt)
    if cmd == "ui-slot":
        return client.ui_slot(args.slot_index, action=args.action, button=args.button, wait_ticks=args.wait_ticks)
    if cmd == "ui-close":
        return client.ui_close()
    if cmd == "ui-jei-search":
        return client.ui_jei_search(args.query)
    if cmd == "move":
        return client.move(
            forward=args.forward,
            back=args.back,
            left=args.left,
            right=args.right,
            jump=args.jump,
            sneak=args.sneak,
            sprint=args.sprint,
            ticks=args.ticks,
        )
    if cmd == "stop":
        return client.stop_input()
    if cmd == "hotbar":
        return client.hotbar(args.slot)
    if cmd == "look":
        return client.look_at(
            x=args.x,
            y=args.y,
            z=args.z,
            yaw=args.yaw,
            pitch=args.pitch,
            speed_deg_per_tick=args.speed,
            instant=True if args.instant else None,
        )
    if cmd == "nav-plan":
        return client.nav_plan(
            args.x,
            args.y,
            args.z,
            tolerance=args.tolerance,
            allow_dig=args.allow_dig,
            allow_place=args.allow_place,
            allow_fly=args.allow_fly,
            allow_parkour=not args.no_parkour,
            avoid_hazards=not args.allow_hazards,
            max_nodes=args.max_nodes,
        )
    if cmd == "nav-goto":
        res = client.nav_goto(
            args.x,
            args.y,
            args.z,
            tolerance=args.tolerance,
            allow_dig=args.allow_dig,
            allow_place=args.allow_place,
            allow_fly=args.allow_fly,
            allow_parkour=not args.no_parkour,
            avoid_hazards=not args.allow_hazards,
            max_ticks=args.max_ticks,
        )
        return _maybe_wait(client, res, args.wait, max(args.timeout, 60.0))
    if cmd == "mine-block":
        res = client.mine_block(args.x, args.y, args.z, force=args.force)
        return _maybe_wait(client, res, args.wait, max(args.timeout, 60.0))
    if cmd == "mine-vein":
        res = client.mine_vein(args.x, args.y, args.z, max_blocks=args.max_blocks, force=args.force)
        return _maybe_wait(client, res, args.wait, max(args.timeout, 120.0))
    if cmd == "mine-check-safety":
        return client.mine_check_safety(args.x, args.y, args.z)
    if cmd == "survival-status":
        return client.survival_status()
    if cmd == "survival-configure":
        cfg = _parse_json_arg(args.json, {}, "json") if args.json else {}
        if not isinstance(cfg, dict):
            raise ValueError("--json must be a JSON object")

        def _opt_bool(val: str | None) -> bool | None:
            return None if val is None else val == "true"

        return client.survival_configure(
            cfg,
            auto_eat=_opt_bool(args.auto_eat),
            eat_threshold=args.eat_threshold,
            auto_armor=_opt_bool(args.auto_armor),
            auto_offhand=_opt_bool(args.auto_offhand),
            lava_rescue=_opt_bool(args.lava_rescue),
            mlg_fall=_opt_bool(args.mlg_fall),
            drowning_rescue=_opt_bool(args.drowning_rescue),
            creeper_reflex=_opt_bool(args.creeper_reflex),
            auto_torch=_opt_bool(args.auto_torch),
        )
    if cmd == "combat-engage":
        return client.combat_engage(
            uuid=args.uuid, entity_id=args.entity_id, weapon_mode=args.weapon_mode, max_ticks=args.max_ticks
        )
    if cmd == "combat-shoot":
        return client.combat_shoot(
            x=args.x,
            y=args.y,
            z=args.z,
            uuid=args.uuid,
            entity_id=args.entity_id,
            rounds=args.rounds,
            ads=not args.no_ads,
        )
    if cmd == "combat-reload":
        return client.combat_reload(wait=not args.no_wait)
    if cmd == "combat-weapon-info":
        return client.combat_weapon_info()
    if cmd == "craft-plan":
        return client.craft_plan(args.item, count=args.count)
    if cmd == "craft-execute":
        return client.craft_execute(args.item, count=args.count)
    if cmd == "block-place":
        return client.block_place(args.x, args.y, args.z, args.item, face=args.face, sneak=args.sneak)
    if cmd == "block-interact":
        return client.block_interact(
            args.x,
            args.y,
            args.z,
            face=args.face,
            hand=args.hand,
            assemble_clicks=args.assemble_clicks,
            wait_screen_ticks=args.wait_screen_ticks,
        )
    if cmd == "schematic-list":
        return client.schematic_list()
    if cmd == "schematic-inspect":
        return client.schematic_inspect(path=args.path, name=args.name)
    if cmd == "schematic-bom":
        return client.schematic_bom(path=args.path, name=args.name)
    if cmd == "schematic-build":
        return client.schematic_build(
            args.origin_x,
            args.origin_y,
            args.origin_z,
            path=args.path,
            name=args.name,
            mode=args.mode,
            post_place_cmds=args.post_cmd,
        )
    if cmd == "factory-snapshot":
        return client.factory_snapshot(args.x, args.y, args.z)
    if cmd == "factory-verify":
        checks = _parse_json_arg(args.checks_json, [], "checks_json")
        if not isinstance(checks, list):
            raise ValueError("checks_json must be a JSON array")
        return client.factory_verify(
            checks,
            origin_x=args.origin_x,
            origin_y=args.origin_y,
            origin_z=args.origin_z,
            settle_ticks=args.settle_ticks,
        )
    if cmd == "factory-manifest":
        return client.factory_load_manifest()
    if cmd == "knowledge-search":
        return client.knowledge_search(args.query, type=args.type, mod_id=args.mod_id, limit=args.limit)
    if cmd == "knowledge-recipes":
        return client.knowledge_recipes(args.item, type=args.type, limit=args.limit)
    if cmd == "knowledge-playbook":
        return client.knowledge_playbook(topic=args.topic, query=args.query)
    if cmd == "knowledge-mods":
        return client.knowledge_mods()
    if cmd == "knowledge-ages":
        return client.knowledge_ages()
    if cmd == "knowledge-quests":
        return client.knowledge_quests(query=args.query, chapter=args.chapter, limit=args.limit)
    if cmd == "world-status":
        return client.world_status()
    if cmd == "world-cmd":
        return client.world_command(args.command, wait_ticks=args.wait_ticks)
    if cmd == "world-list-saves":
        return client.world_list_saves()
    if cmd == "world-open":
        return client.world_open(args.save)
    if cmd == "world-create-flat":
        return client.world_create_flat(args.name, seed=args.seed)
    if cmd == "world-join-server":
        return client.world_join_server(args.address)
    if cmd == "world-disconnect":
        return client.world_disconnect()
    if cmd == "task-list":
        return client.task_list(include_done=not args.active_only)
    if cmd == "task-status":
        return client.task_status(args.task_id)
    if cmd == "task-cancel":
        return client.task_cancel(args.task_id)
    if cmd == "task-cancel-all":
        return client.task_cancel_all()
    if cmd == "task-wait":
        return client.wait_task(args.task_id, timeout=args.timeout)
    if cmd in ("companion", "comp"):
        act = args.companion_action
        if act == "spawn":
            return client.companion_spawn(
                preset=args.preset,
                name=args.name,
                role=args.role,
                skin_id=args.skin,
                ai_mode=args.ai_mode,
                x=args.x,
                y=args.y,
                z=args.z,
            )
        if act == "list":
            return client.companion_list(all=args.all)
        if act == "dismiss":
            return client.companion_dismiss(name=args.name, all=args.all)
        if act == "status":
            return client.companion_status(name=args.name)
        if act == "say":
            return client.companion_say(args.text, name=args.name, broadcast=True if args.broadcast else None)
        if act == "speak":
            try:
                import oalgomind_voice_io as voice_io
            except ImportError:
                from tools import oalgomind_voice_io as voice_io

            tts_res = voice_io.synthesize_speech(
                args.text,
                backend=args.tts,
                lang=args.lang,
                voice=args.voice,
            )
            if not tts_res.get("ok"):
                return tts_res
            audio_res = client.companion_speak_audio(
                tts_res["wav_base64"],
                fmt="wav",
                label=args.text[:120],
                interrupt=args.interrupt,
                name=args.name,
            )
            out: dict[str, Any] = {
                "ok": bool(audio_res.get("ok", True)),
                "backend": tts_res.get("backend"),
                "voice": tts_res.get("voice"),
                "durationMs": tts_res.get("duration_ms"),
                "bytes": tts_res.get("bytes"),
                "audio": audio_res,
            }
            if args.chat:
                out["chat"] = client.companion_say(args.text, name=args.name)
            return out
        if act == "order":
            return client.companion_order(args.text, name=args.name, lang=args.lang)
        if act == "mode":
            return client.companion_mode(args.mode, name=args.name)
        if act == "follow":
            return client.companion_follow(name=args.name)
        if act == "stay":
            return client.companion_stay(name=args.name)
        if act == "stop":
            return client.companion_stop(name=args.name, all=args.all)
        if act in ("teleport", "tp"):
            to_player = args.x is None and args.y is None and args.z is None
            return client.companion_teleport(
                name=args.name,
                x=args.x,
                y=args.y,
                z=args.z,
                to_player=True if to_player else None,
            )
        if act == "guard":
            return client.companion_guard(radius=args.radius, name=args.name)
        if act == "voice":
            va = args.voice_action
            if va == "status":
                return client.companion_voice_status()
            if va == "recent":
                return client.companion_voice_recent(limit=args.limit)
            if va == "audio":
                if not args.utterance_id:
                    raise ValueError("--utterance-id is required for 'voice audio'")
                return client.companion_voice_audio(args.utterance_id)
            if va == "stop":
                return client.companion_voice_stop(name=args.name, all=args.all)
            if va == "listen-on":
                return client.companion_voice_config(hearing_enabled=True)
            if va == "listen-off":
                return client.companion_voice_config(hearing_enabled=False)
            if va == "mute":
                return client.companion_voice_config(muted=True)
            if va == "unmute":
                return client.companion_voice_config(muted=False)
        raise ValueError(f"Unsupported companion action: {act}")
    if cmd == "debug":
        act = args.debug_action
        if act == "inspect":
            if args.entity_uuid is not None or args.entity_id is not None:
                return client.debug_inspect_entity(entity_uuid=args.entity_uuid, entity_id=args.entity_id)
            if args.x is None or args.y is None or args.z is None:
                raise ValueError("Provide (x y z) coordinates or --entity-uuid / --entity-id")
            return client.debug_inspect_block(args.x, args.y, args.z, dimension=args.dimension)
        if act == "area":
            return client.debug_inspect_area(
                x=args.x, y=args.y, z=args.z, radius=args.radius, dimension=args.dimension
            )
        if act == "perf":
            return client.debug_server_perf()
        if act == "logs":
            return client.debug_server_logs(limit=args.limit, level=args.level, search=args.search)
        if act == "test-block":
            return client.debug_test_block(
                args.block_id,
                x=args.x,
                y=args.y,
                z=args.z,
                interact=not args.no_interact,
                cleanup=not args.no_cleanup,
            )
        if act == "test-item":
            return client.debug_test_item(args.item_id, action=args.action)
        if act == "test-recipe":
            return client.debug_test_recipe(args.recipe_or_item)
        if act == "test-entity":
            return client.debug_test_entity(args.entity_type, cleanup=not args.no_cleanup)
        if act == "audit-mod":
            return client.debug_audit_mod(args.mod_id, radius=args.radius)
        raise ValueError(f"Unsupported debug action: {act}")
    raise ValueError(f"Unsupported command: {cmd}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oalgomind_cli",
        description="OalgoMind JSON CLI wrapping OalgoMindClient (HTTP/JSON-RPC/TCP NDJSON/SSE).",
    )
    parser.add_argument("--game-dir", default=None, help="Override OalgoCraft game dir containing .oalgomind-session.json")
    parser.add_argument("--url", default=None, help="Explicit base URL (e.g. http://127.0.0.1:28765)")
    parser.add_argument("--token", default=None, help="Explicit Bearer token")
    parser.add_argument("--tcp-port", type=int, default=None, help="Override TCP NDJSON port (default 28766)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="Request timeout in seconds")
    parser.add_argument("--compact", action="store_true", help="Emit compact single-line JSON")
    sub = parser.add_subparsers(dest="subcommand", required=True)
    _add_subcommands(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    client: OalgoMindClient | None = None
    try:
        client = _build_client(args)
        result = _dispatch(client, args)
        if result is None:
            return 0
        _emit_json(result, compact=args.compact)
        if isinstance(result, dict) and result.get("ok") is False:
            return 1
        return 0
    except KeyboardInterrupt:
        return 130
    except OalgoMindAuthError as exc:
        _emit_json({"ok": False, "code": "AUTH_ERROR", "error": str(exc)}, compact=args.compact)
        return 4
    except OalgoMindTimeoutError as exc:
        _emit_json({"ok": False, "code": "TIMEOUT", "error": str(exc)}, compact=args.compact)
        return 5
    except OalgoMindRpcError as exc:
        _emit_json({"ok": False, "code": exc.code, "error": exc.message, "data": exc.data}, compact=args.compact)
        return 6
    except OalgoMindConnectionError as exc:
        _emit_json({"ok": False, "code": "CONNECTION_ERROR", "error": str(exc)}, compact=args.compact)
        return 3
    except ValueError as exc:
        _emit_json({"ok": False, "code": "INVALID_ARGS", "error": str(exc)}, compact=args.compact)
        return 2
    except OalgoMindError as exc:
        _emit_json({"ok": False, "code": "ERROR", "error": str(exc)}, compact=args.compact)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
