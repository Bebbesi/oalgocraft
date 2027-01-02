#!/usr/bin/env python3
"""CLI wrapper for SubstancePainterMCP (localhost:60041) with sandboxed roots
preconfigured to the isolated LatexCraft 3D Studio directory.

Works under either `py -3.14` (auto-re-execs into SubstancePainterMCP's .venv)
or directly under SubstancePainterMCP's `.venv\\Scripts\\python.exe`.

Usage:
    py -3.14 tools/mcp_setup/sp_call.py painter_status "{}"
    py -3.14 tools/mcp_setup/sp_call.py get_capabilities "{}"
    py -3.14 tools/mcp_setup/sp_call.py plan_project_creation @args.json
    py -3.14 tools/mcp_setup/sp_call.py --list-tools
    py -3.14 tools/mcp_setup/sp_call.py --ensure-painter
    py -3.14 tools/mcp_setup/sp_call.py --roots
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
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


STUDIO_ROOT = str(_local_mcp_path("LC_3D_STUDIO", str(Path.cwd() / "latexcraft_3d_studio")))
SUB_MCP_DIR = _local_mcp_path("SP_MCP_DIR", str(Path.cwd() / "SubstancePainterMCP"))
SUB_MCP_VENV_PYTHON = SUB_MCP_DIR / ".venv" / "Scripts" / "python.exe"
PAINTER_EXE = Path(
    os.environ.get(
        "SP_PAINTER_EXE",
        r"C:\Program Files\Adobe\Adobe Substance 3D Painter\Adobe Substance 3D Painter.exe",
    )
)

APPROVED_ROOT_VARS = (
    "SP_MCP_EXPORT_ROOTS",
    "SP_MCP_PROJECT_ROOTS",
    "SP_MCP_MESH_ROOTS",
    "SP_MCP_BAKE_MESH_ROOTS",
    "SP_MCP_RESOURCE_ROOTS",
)


def _configure_default_env(env: dict[str, str]) -> dict[str, str]:
    env.setdefault("SP_MCP_HOST", "localhost")
    env.setdefault("SP_MCP_PORT", "60041")
    env.setdefault("SP_MCP_TIMEOUT", "180")
    for var in APPROVED_ROOT_VARS:
        env.setdefault(var, STUDIO_ROOT)
    return env


def _port_listening(host: str, port: int, timeout: float = 1.0) -> bool:
    for family in (socket.AF_INET6, socket.AF_INET):
        try:
            addr = "::1" if (family == socket.AF_INET6 and host == "localhost") else (
                "127.0.0.1" if host == "localhost" else host
            )
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                if s.connect_ex((addr, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def _ensure_painter_running(host: str, port: int, wait_seconds: int = 45) -> dict[str, Any]:
    if not _port_listening(host, port):
        if not PAINTER_EXE.exists():
            raise FileNotFoundError(f"Adobe Substance 3D Painter not found: {PAINTER_EXE}")
        # Launch via interactive Scheduled Task so Painter runs in the user's desktop
        # session and is detached from any shell Job Object.
        ps_script = (
            "$user = \"$env:USERDOMAIN\\$env:USERNAME\"; "
            f"$act = New-ScheduledTaskAction -Execute '{PAINTER_EXE}' -Argument '--enable-remote-scripting'; "
            "$pri = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited; "
            "$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-ExecutionTimeLimit (New-TimeSpan -Hours 0); "
            "Register-ScheduledTask -TaskName 'LatexCraft_Ensure_SubstancePainter' "
            "-Action $act -Principal $pri -Settings $set -Force | Out-Null; "
            "Start-ScheduledTask -TaskName 'LatexCraft_Ensure_SubstancePainter'; "
            "Start-Sleep -Milliseconds 500; "
            "Unregister-ScheduledTask -TaskName 'LatexCraft_Ensure_SubstancePainter' "
            "-Confirm:$false -ErrorAction SilentlyContinue"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            check=True,
        )
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if _port_listening(host, port):
                break
            time.sleep(1.5)
        else:
            raise TimeoutError(
                f"Substance Painter did not open {host}:{port} within {wait_seconds}s"
            )

    from substance_painter_mcp.client import PainterRemote
    from substance_painter_mcp.operations import PainterOperations

    return PainterOperations(PainterRemote()).status()


def _load_json_arg(raw: str) -> dict[str, Any]:
    if raw.startswith("@"):
        text = Path(raw[1:]).read_text(encoding="utf-8-sig")
    else:
        text = raw
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError(f"Tool arguments must be a JSON object, got {type(parsed).__name__}")
    return parsed


def _reexec_in_venv_if_needed() -> None:
    if os.environ.get("_SP_CALL_IN_VENV") == "1":
        return
    try:
        import substance_painter_mcp  # noqa: F401
        return
    except ImportError:
        pass
    if not SUB_MCP_VENV_PYTHON.exists():
        print(
            json.dumps(
                {
                    "error": "SubstancePainterMCP venv Python not found",
                    "expected": str(SUB_MCP_VENV_PYTHON),
                }
            ),
            file=sys.stderr,
        )
        sys.exit(2)
    env = _configure_default_env(os.environ.copy())
    env["_SP_CALL_IN_VENV"] = "1"
    proc = subprocess.run([str(SUB_MCP_VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
    sys.exit(proc.returncode)


async def _run_tool(name: str, args: dict[str, Any]) -> Any:
    from substance_painter_mcp.server import mcp

    result = await mcp.call_tool(name, args)
    # mcp.server.fastmcp.FastMCP.call_tool returns (content_list, structured_dict) or content_list
    if isinstance(result, tuple) and len(result) == 2:
        content_list, structured = result
        if structured is not None:
            return structured
        result = content_list
    if isinstance(result, list):
        texts = [getattr(part, "text", str(part)) for part in result]
        if len(texts) == 1:
            try:
                return json.loads(texts[0])
            except json.JSONDecodeError:
                return texts[0]
        return texts
    return result


async def _list_tools() -> list[dict[str, str]]:
    from substance_painter_mcp.server import mcp

    tools = await mcp.list_tools()
    return [{"name": t.name, "description": (t.description or "").splitlines()[0]} for t in tools]


def main() -> None:
    _configure_default_env(os.environ)
    _reexec_in_venv_if_needed()

    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0)

    cmd = sys.argv[1]
    if cmd == "--roots":
        info = {
            "host": os.environ["SP_MCP_HOST"],
            "port": int(os.environ["SP_MCP_PORT"]),
            "timeout": float(os.environ["SP_MCP_TIMEOUT"]),
            "roots": {k: os.environ.get(k, "") for k in APPROVED_ROOT_VARS},
        }
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return

    if cmd == "--list-tools":
        tools = asyncio.run(_list_tools())
        print(json.dumps({"count": len(tools), "tools": tools}, indent=2, ensure_ascii=False))
        return

    if cmd == "--ensure-painter":
        status = _ensure_painter_running(
            os.environ["SP_MCP_HOST"], int(os.environ["SP_MCP_PORT"])
        )
        print(json.dumps(status, indent=2, ensure_ascii=False))
        return

    raw_args = sys.argv[2] if len(sys.argv) > 2 else "{}"
    args = _load_json_arg(raw_args)
    t0 = time.monotonic()
    out = asyncio.run(_run_tool(cmd, args))
    if isinstance(out, str):
        print(out)
    else:
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    print(f"[sp_call:{cmd} {time.monotonic() - t0:.2f}s]", file=sys.stderr)


if __name__ == "__main__":
    main()
