#!/usr/bin/env python3
"""CLI wrapper for Blockbench MCP (HTTP bridge on 127.0.0.1:8787 + full 86-tool
Node MCP server at `blockbench-mcp/dist/index.js`).

Pure Python standard library — works with `py -3.14` with zero extra packages.

Usage:
    py -3.14 tools/mcp_setup/bb_call.py ping
    py -3.14 tools/mcp_setup/bb_call.py --ensure-blockbench
    py -3.14 tools/mcp_setup/bb_call.py --list-tools
    py -3.14 tools/mcp_setup/bb_call.py get_status "{}"
    py -3.14 tools/mcp_setup/bb_call.py list_formats "{}"
    py -3.14 tools/mcp_setup/bb_call.py new_project @args.json
    py -3.14 tools/mcp_setup/bb_call.py --raw get_status "{}"
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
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


BB_MCP_DIR = _local_mcp_path("BLOCKBENCH_MCP_DIR", str(Path.cwd() / "blockbench-mcp"))
BB_MCP_DIST = BB_MCP_DIR / "dist" / "index.js"
BB_PLUGIN_SRC = BB_MCP_DIR / "plugin" / "blockbench_mcp.js"
BB_PLUGIN_DST = Path(os.environ.get("APPDATA", "")) / "Blockbench" / "plugins" / "blockbench_mcp.js"
BB_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Blockbench" / "Blockbench.exe"

HOST = os.environ.get("BLOCKBENCH_MCP_HOST", "127.0.0.1")
PORT = int(os.environ.get("BLOCKBENCH_MCP_PORT", "8787"))
BASE_URL = f"http://{HOST}:{PORT}"


def _load_json_arg(raw: str) -> dict[str, Any]:
    if raw.startswith("@"):
        text = Path(raw[1:]).read_text(encoding="utf-8-sig")
    else:
        text = raw
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError(f"Tool arguments must be a JSON object, got {type(parsed).__name__}")
    return parsed


def http_ping(timeout: float = 4.0) -> dict[str, Any]:
    req = urllib.request.Request(f"{BASE_URL}/ping", method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_raw_command(action: str, params: dict[str, Any], timeout: float = 120.0) -> Any:
    payload = json.dumps(
        {"id": f"bbcall-{int(time.time() * 1000)}", "action": action, "params": params}
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}/command",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or f"Blockbench command '{action}' failed")
    return data.get("result")


def ensure_blockbench(wait_seconds: int = 35) -> dict[str, Any]:
    if BB_PLUGIN_SRC.exists():
        BB_PLUGIN_DST.parent.mkdir(parents=True, exist_ok=True)
        if not BB_PLUGIN_DST.exists() or BB_PLUGIN_SRC.read_bytes() != BB_PLUGIN_DST.read_bytes():
            shutil.copy2(BB_PLUGIN_SRC, BB_PLUGIN_DST)
    try:
        return http_ping(timeout=2.0)
    except Exception:
        pass

    if not BB_EXE.exists():
        raise FileNotFoundError(f"Blockbench desktop binary not found: {BB_EXE}")

    # Launch via interactive Scheduled Task so Blockbench survives shell Job Object exit.
    ps_script = (
        "$user = \"$env:USERDOMAIN\\$env:USERNAME\"; "
        f"$act = New-ScheduledTaskAction -Execute '{BB_EXE}'; "
        "$pri = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited; "
        "$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit (New-TimeSpan -Hours 0); "
        "Register-ScheduledTask -TaskName 'LatexCraft_Ensure_Blockbench' "
        "-Action $act -Principal $pri -Settings $set -Force | Out-Null; "
        "Start-ScheduledTask -TaskName 'LatexCraft_Ensure_Blockbench'; "
        "Start-Sleep -Milliseconds 500; "
        "Unregister-ScheduledTask -TaskName 'LatexCraft_Ensure_Blockbench' "
        "-Confirm:$false -ErrorAction SilentlyContinue"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        check=True,
    )
    deadline = time.monotonic() + wait_seconds
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return http_ping(timeout=2.0)
        except Exception as exc:
            last_err = exc
            time.sleep(1.5)
    raise TimeoutError(
        f"Blockbench bridge did not respond at {BASE_URL}/ping within {wait_seconds}s: {last_err}"
    )


def _mcp_stdio_rpc(method: str, params: dict[str, Any], timeout: float = 180.0) -> dict[str, Any]:
    if not BB_MCP_DIST.exists():
        raise FileNotFoundError(
            f"Blockbench MCP server build missing: {BB_MCP_DIST} (run `npm run build` in {BB_MCP_DIR})"
        )
    env = os.environ.copy()
    env["BLOCKBENCH_MCP_HOST"] = HOST
    env["BLOCKBENCH_MCP_PORT"] = str(PORT)

    proc = subprocess.Popen(
        ["node", str(BB_MCP_DIST)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

    def send(obj: dict[str, Any]) -> None:
        proc.stdin.write((json.dumps(obj) + "\n").encode("utf-8"))
        proc.stdin.flush()

    def recv_id(target_id: int) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if not line:
                err_txt = proc.stderr.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"Blockbench MCP server exited unexpectedly: {err_txt}")
            text = line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            msg = json.loads(text)
            if msg.get("id") == target_id:
                return msg
        raise TimeoutError(f"Timed out waiting for MCP response to {method}")

    try:
        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "latexcraft-bb-call", "version": "1.0.0"},
                },
            }
        )
        init_resp = recv_id(1)
        if "error" in init_resp:
            raise RuntimeError(f"MCP initialize failed: {init_resp['error']}")
        send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        send({"jsonrpc": "2.0", "id": 2, "method": method, "params": params})
        resp = recv_id(2)
        if "error" in resp:
            raise RuntimeError(f"MCP {method} failed: {resp['error']}")
        return resp["result"]
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0)

    cmd = sys.argv[1]
    t0 = time.monotonic()

    if cmd == "ping":
        print(json.dumps(http_ping(), indent=2, ensure_ascii=False))
        return

    if cmd == "--ensure-blockbench":
        print(json.dumps(ensure_blockbench(), indent=2, ensure_ascii=False))
        return

    if cmd == "--list-tools":
        res = _mcp_stdio_rpc("tools/list", {})
        tools = [
            {"name": t["name"], "description": (t.get("description") or "").splitlines()[0]}
            for t in res.get("tools", [])
        ]
        print(json.dumps({"count": len(tools), "tools": tools}, indent=2, ensure_ascii=False))
        return

    if cmd == "--raw":
        if len(sys.argv) < 3:
            raise SystemExit("Usage: bb_call.py --raw <action> ['<json>' | @args.json]")
        action = sys.argv[2]
        raw_args = sys.argv[3] if len(sys.argv) > 3 else "{}"
        out = http_raw_command(action, _load_json_arg(raw_args))
        print(json.dumps(out, indent=2, ensure_ascii=False))
        print(f"[bb_call:raw:{action} {time.monotonic() - t0:.2f}s]", file=sys.stderr)
        return

    raw_args = sys.argv[2] if len(sys.argv) > 2 else "{}"
    args = _load_json_arg(raw_args)
    res = _mcp_stdio_rpc("tools/call", {"name": cmd, "arguments": args})
    is_err = bool(res.get("isError"))
    for idx, part in enumerate(res.get("content", [])):
        ptype = part.get("type")
        if ptype == "image":
            mime = part.get("mimeType", "image/png")
            ext = "jpg" if "jpeg" in mime or "jpg" in mime else "png"
            out_path = Path(tempfile.gettempdir()) / f"bb_preview_{int(time.time())}_{idx}.{ext}"
            out_path.write_bytes(base64.b64decode(part["data"]))
            print(f"[image {mime} -> {out_path}]")
        else:
            print(part.get("text", ""))
    print(f"[bb_call:{cmd} {time.monotonic() - t0:.2f}s]", file=sys.stderr)
    if is_err:
        sys.exit(1)


if __name__ == "__main__":
    main()
