#!/usr/bin/env python3
"""CLI for the opt-in OalgoCraft client local control socket (.oalgocraft-ctl.json).

Start the client with `-Doalgocraft.ctl=1` (or `-Doalgocraft.ctl.port=<port>`), then run:
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> ping
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> status --json
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> memory --json
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> screen
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> screenshot out.png
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> cmd "tp @s 0 100 0"
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> audit-items --path audit.json
  python scripts/oalgocraft_ctl.py --game-dir <game_dir> wait-ready --timeout 180
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Any

DISCOVERY_FILENAME = ".oalgocraft-ctl.json"


def load_discovery(game_dir: Path) -> dict[str, Any]:
    path = game_dir / DISCOVERY_FILENAME
    if not path.is_file():
        raise FileNotFoundError(
            f"Control discovery file not found: {path} "
            "(start client with -Doalgocraft.ctl=1)"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def send_request(
    host: str,
    port: int,
    token: str,
    cmd: str,
    args: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    payload = {"token": token, "cmd": cmd, "args": args or {}}
    raw = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(raw)
        buf = bytearray()
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            nl = chunk.find(b"\n")
            if nl != -1:
                buf.extend(chunk[:nl])
                break
            buf.extend(chunk)
    if not buf:
        raise RuntimeError("Empty response from control socket")
    return json.loads(buf.decode("utf-8"))


def resolve_connection(ns: argparse.Namespace) -> tuple[str, int, str]:
    host = ns.host
    port = ns.port
    token = ns.token
    if port is None or token is None:
        disc = load_discovery(Path(ns.game_dir))
        if port is None:
            port = int(disc["port"])
        if token is None:
            token = str(disc["token"])
    return host, port, token


def print_result(resp: dict[str, Any], as_json: bool) -> int:
    if as_json:
        print(json.dumps(resp, indent=2))
        return 0 if resp.get("ok") else 1
    if not resp.get("ok"):
        print(f"ERROR: {resp.get('error', 'unknown error')}", file=sys.stderr)
        return 1
    data = resp.get("data", {})
    print(json.dumps(data, indent=2))
    return 0


def parse_kv(items: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"Expected key=value, got: {item!r}")
        k, v = item.split("=", 1)
        if v.lower() == "true":
            out[k] = True
        elif v.lower() == "false":
            out[k] = False
        else:
            try:
                out[k] = int(v)
            except ValueError:
                out[k] = v
    return out


def cmd_wait_ready(ns: argparse.Namespace) -> int:
    deadline = time.monotonic() + ns.timeout
    last_err = "waiting for discovery file"
    while time.monotonic() < deadline:
        try:
            host, port, token = resolve_connection(ns)
            resp = send_request(host, port, token, "status", timeout=5.0)
            if resp.get("ok"):
                data = resp.get("data", {})
                if ns.in_world:
                    if data.get("inWorld"):
                        return print_result(resp, ns.json)
                    last_err = f"connected, waiting for inWorld (screen={data.get('screenClass')})"
                else:
                    if data.get("screenClass") or data.get("inWorld"):
                        return print_result(resp, ns.json)
                    last_err = "socket up, waiting for initial screen"
            else:
                last_err = str(resp.get("error"))
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.5)

    err_resp = {"ok": False, "error": f"Timed out after {ns.timeout}s: {last_err}"}
    return print_result(err_resp, ns.json)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument(
        "--game-dir",
        default=os.environ.get("OALGOCRAFT_GAME_DIR", "."),
        help="Minecraft game directory containing .oalgocraft-ctl.json (default: $OALGOCRAFT_GAME_DIR or '.')",
    )
    p.add_argument("--host", default="127.0.0.1", help="Loopback host (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=None, help="Override port from discovery file")
    p.add_argument("--token", default=None, help="Override bearer token from discovery file")
    p.add_argument("--timeout", type=float, default=15.0, help="Socket timeout in seconds")
    p.add_argument("--json", action="store_true", help="Print full raw JSON envelope")

    sub = p.add_subparsers(dest="subcmd", required=True)
    sub.add_parser("ping", help="Check control socket responsiveness")
    sub.add_parser("status", help="Show active screen, world, player position, FPS, TPS")
    sub.add_parser("memory", help="Show JVM heap, direct buffers, loaded chunks/entities/block entities")
    sub.add_parser("screen", help="List active screen class, title, container menu, and visible widgets")

    p_shot = sub.add_parser("screenshot", help="Capture a client screenshot to a PNG path")
    p_shot.add_argument("path", help="Destination PNG file path")

    p_cmd = sub.add_parser("cmd", help="Run a Minecraft chat/slash command as the local player")
    p_cmd.add_argument("command", nargs="+", help="Command string (leading '/' optional)")

    p_act = sub.add_parser("action", help="Execute a raw client action (open_inventory, close_screen, click_widget, key_press, run_command, screenshot)")
    p_act.add_argument("type", help="Action type")
    p_act.add_argument("--arg", action="append", default=[], help="Action argument key=value (repeatable)")

    p_wait = sub.add_parser("wait-ready", help="Poll until client control socket and screen/world are ready")
    p_wait.add_argument("--in-world", action="store_true", help="Wait until player is loaded in a world")

    p_audit = sub.add_parser("audit-items", help="Live-audit 100%% of registered items and Creative Tab stacks")
    p_audit.add_argument("--path", default=None, help="Output JSON report path (default: <gameDir>/logs/oalgocraft_item_audit.json)")
    p_audit.add_argument("--no-creative-tabs", action="store_true", help="Skip Creative Mode Tab stack variants")
    p_audit.add_argument("--top-limit", type=int, default=50, help="Max entries per failure bucket in socket summary")
    p_audit.add_argument("--namespace", default=None, help="Optional mod namespace filter")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)

    if ns.subcmd == "wait-ready":
        return cmd_wait_ready(ns)

    try:
        host, port, token = resolve_connection(ns)
        if ns.subcmd in ("ping", "status", "memory", "screen"):
            resp = send_request(host, port, token, ns.subcmd, timeout=ns.timeout)
        elif ns.subcmd == "screenshot":
            out_path = str(Path(ns.path).resolve())
            resp = send_request(
                host, port, token, "action",
                {"type": "screenshot", "path": out_path},
                timeout=ns.timeout,
            )
        elif ns.subcmd == "cmd":
            cmd_str = " ".join(ns.command).strip()
            resp = send_request(
                host, port, token, "action",
                {"type": "run_command", "command": cmd_str},
                timeout=ns.timeout,
            )
        elif ns.subcmd == "action":
            act_args = parse_kv(ns.arg)
            act_args["type"] = ns.type
            resp = send_request(host, port, token, "action", act_args, timeout=ns.timeout)
        elif ns.subcmd == "audit-items":
            audit_args: dict[str, Any] = {
                "includeCreativeTabs": not ns.no_creative_tabs,
                "topLimit": ns.top_limit,
            }
            if ns.path:
                audit_args["path"] = str(Path(ns.path).resolve())
            if ns.namespace:
                audit_args["namespace"] = ns.namespace
            resp = send_request(
                host, port, token, "audit_items", audit_args,
                timeout=max(ns.timeout, 120.0),
            )
        else:
            parser.error(f"Unhandled subcommand: {ns.subcmd}")
            return 2
    except Exception as exc:
        return print_result({"ok": False, "error": str(exc)}, ns.json)

    return print_result(resp, ns.json)


if __name__ == "__main__":
    sys.exit(main())
