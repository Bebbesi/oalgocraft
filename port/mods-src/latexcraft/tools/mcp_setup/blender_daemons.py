#!/usr/bin/env python3
"""Manage and invoke isolated Blender-Power-MCP 12 (`BLENDER_MCP_DIR`) daemons
for Callie (`port 9879`) and Zae (`port 9880`) without cross-daemon collisions.

Usage:
    py -3.14 tools/mcp_setup/blender_daemons.py --status
    py -3.14 tools/mcp_setup/blender_daemons.py --ensure 9879
    py -3.14 tools/mcp_setup/blender_daemons.py --ensure 9880
    py -3.14 tools/mcp_setup/blender_daemons.py --ensure both
    py -3.14 tools/mcp_setup/blender_daemons.py --call 9879 get_scene_summary "{}"
    py -3.14 tools/mcp_setup/blender_daemons.py --call 9880 get_scene_summary "{}"
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

def _local_mcp_path(key: str, default: str) -> Path:
    val = os.environ.get(key, "").strip()
    if val:
        return Path(val)
    cfg = Path(__file__).resolve().parent / ".mcp_paths.local.json"
    if cfg.is_file():
        data = json.loads(cfg.read_text(encoding="utf-8"))
        if data.get(key):
            return Path(str(data[key]))
    return Path(default)


TOOL_MCP_AI = _local_mcp_path("BLENDER_MCP_DIR", str(Path.cwd() / "blender-power-mcp"))
BLENDER_52_BIN = Path(
    os.environ.get("BLENDER_BIN", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
)
MCP_CALL_PY = TOOL_MCP_AI / "tests" / "mcp_call.py"

PORTS = {
    "callie": 9879,
    "zae": 9880,
}


def _import_bridge():
    sys.path.insert(0, str(TOOL_MCP_AI))
    import blender_bridge  # type: ignore
    return blender_bridge


def probe_port(port: int) -> dict[str, Any]:
    bridge = _import_bridge()
    client = bridge.BlenderBridgeClient(host="127.0.0.1", port=port)
    info = client.probe(timeout=2.0)
    return {"port": port, **info}


def ensure_port(port: int) -> dict[str, Any]:
    os.environ["BLENDER_BIN"] = str(BLENDER_52_BIN)
    os.environ["BLENDER_MCP_PORT"] = str(port)
    bridge = _import_bridge()
    ok = bridge.ensure_daemon_running(start_timeout=60.0)
    return {"port": port, "started_or_alive": ok, "probe": probe_port(port)}


def call_tool(port: int, tool: str, raw_args: str) -> int:
    env = os.environ.copy()
    env["BLENDER_BIN"] = str(BLENDER_52_BIN)
    env["BLENDER_MCP_PORT"] = str(port)
    proc = subprocess.run([sys.executable, str(MCP_CALL_PY), tool, raw_args], env=env)
    return proc.returncode


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0)

    mode = sys.argv[1]
    if mode == "--status":
        out = {
            "blender_bin": str(BLENDER_52_BIN),
            "blender_exists": BLENDER_52_BIN.exists(),
            "daemons": {name: probe_port(port) for name, port in PORTS.items()},
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    if mode == "--ensure":
        target = (sys.argv[2] if len(sys.argv) > 2 else "both").lower()
        targets: list[int]
        if target == "both":
            targets = [9879, 9880]
        elif target in PORTS:
            targets = [PORTS[target]]
        else:
            targets = [int(target)]
        out = {str(p): ensure_port(p) for p in targets}
        print(json.dumps(out, indent=2, ensure_ascii=False))
        if not all(v["started_or_alive"] for v in out.values()):
            sys.exit(1)
        return

    if mode == "--call":
        if len(sys.argv) < 4:
            raise SystemExit("Usage: blender_daemons.py --call <9879|9880|callie|zae> <tool> ['<json>'|@args.json]")
        raw_port = sys.argv[2].lower()
        port = PORTS[raw_port] if raw_port in PORTS else int(raw_port)
        tool = sys.argv[3]
        raw_args = sys.argv[4] if len(sys.argv) > 4 else "{}"
        sys.exit(call_tool(port, tool, raw_args))

    raise SystemExit(f"Unknown mode: {mode}")


if __name__ == "__main__":
    main()
