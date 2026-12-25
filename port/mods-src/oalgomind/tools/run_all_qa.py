#!/usr/bin/env python3
"""Master live QA orchestrator for OalgoMind (MC 26.4 NeoForge).

Runs ALL 5 QA suites sequentially inside a SINGLE zero-restart Minecraft 26.4 session:
  1) tools/qa_autonomy_suite.py
  2) tools/qa_factories_d1_d3.py   (19 schematics)
  3) tools/qa_factories_d4_d8.py   (10 schematics)
  4) tools/qa_factories_d9_d11.py  (8 schematics)
  5) tools/qa_factories_d12_d14.py (11 schematics)

Also installs the ``oalgolab`` datapack (all 48 .nbt schematics using MC 26.4
``data_major=129`` and singular ``structure/``), launches MC 26.4 + persistent
companion console via ``tools/launch_oalgomind.py``, audits ``latest.log``,
``crash-reports/``, and OalgoMind ``errors.recent``, saves a unified JSON summary
at ``qa_outputs/summary.json``, and shuts MC down cleanly.

Runs exclusively against local singleplayer worlds.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
SCHEMATICS_DIR = REPO_ROOT / "schematics"
PART1_DIR = SCHEMATICS_DIR / "part1"
PART2_DIR = SCHEMATICS_DIR / "part2"
DEFAULT_CLIENT_ROOT = Path(os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_GAME_DIR = DEFAULT_CLIENT_ROOT / "game"
DEFAULT_WORLD_NAME = "OalgoMind_QA_Arena"
DEFAULT_OUT_ROOT = REPO_ROOT / "qa_outputs"
DEFAULT_HTTP_PORT = 28765
DEFAULT_TCP_PORT = 28766

MC264_DATA_PACK_MAJOR = 129
MC264_DATA_PACK_MINOR = 0

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from oalgomind_sdk import (  # noqa: E402
    OalgoMindClient,
    OalgoMindError,
    session_file_path,
)

# Keep autonomy arena completely separated from all 48 factories (X: 0..312, Z: 0..495)
DEFAULT_ARENA_ORIGIN = (-250, -60, -250)

OALGOMIND_LOG_RE = re.compile(
    r"(oalgomind|com\.oalgocraft\.mind|CrashShield|OalgoMindLogAppender)",
    re.IGNORECASE,
)
FATAL_LOG_RE = re.compile(r"\[(FATAL|ERROR)\]|Exception|Error:|Caused by:|MixinApplyError|CrashReport", re.IGNORECASE)
LEVEL_TAG_RE = re.compile(r"\[([^\]]+?)/(INFO|WARN|ERROR|FATAL|DEBUG)\]")


@dataclass(frozen=True)
class SuiteSpec:
    key: str
    script: str
    rel_out_dir: str
    report_file: str
    supports_only: bool
    extra_args: tuple[str, ...] = ()


ALL_SUITES: tuple[SuiteSpec, ...] = (
    SuiteSpec(
        key="autonomy",
        script="qa_autonomy_suite.py",
        rel_out_dir="autonomy",
        report_file="autonomy_report.json",
        supports_only=True,
        extra_args=(
            "--arena-x", str(DEFAULT_ARENA_ORIGIN[0]),
            "--arena-y", str(DEFAULT_ARENA_ORIGIN[1]),
            "--arena-z", str(DEFAULT_ARENA_ORIGIN[2]),
        ),
    ),
    SuiteSpec(
        key="d1_d3",
        script="qa_factories_d1_d3.py",
        rel_out_dir="factories/d1_d3",
        report_file="report.json",
        supports_only=True,
    ),
    SuiteSpec(
        key="d4_d8",
        script="qa_factories_d4_d8.py",
        rel_out_dir="factories/d4_d8",
        report_file="report.json",
        supports_only=True,
    ),
    SuiteSpec(
        key="d9_d11",
        script="qa_factories_d9_d11.py",
        rel_out_dir="factories/d9_d11",
        report_file="report.json",
        supports_only=True,
    ),
    SuiteSpec(
        key="d12_d14",
        script="qa_factories_d12_d14.py",
        rel_out_dir="factories/d12_d14",
        report_file="report.json",
        supports_only=True,
    ),
)

MC264_ARENA_GAMERULES: tuple[tuple[str, str], ...] = (
    ("advance_time", "false"),
    ("advance_weather", "false"),
    ("spawn_mobs", "false"),
    ("mob_griefing", "false"),
    ("keep_inventory", "true"),
    ("fire_spread_radius_around_player", "0"),
)


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def collect_schematic_nbts() -> list[Path]:
    nbts: list[Path] = []
    for folder in (PART1_DIR, PART2_DIR):
        if folder.is_dir():
            nbts.extend(sorted(folder.glob("*.nbt")))
    return nbts


def install_oalgolab_datapack(world_dir: Path) -> dict[str, Any]:
    """Install all 48 .nbt files into ``<world_dir>/datapacks/oalgolab/`` for MC 26.4."""
    nbts = collect_schematic_nbts()
    dp_root = world_dir / "datapacks" / "oalgolab"
    struct_dir = dp_root / "data" / "oalgolab" / "structure"
    if dp_root.exists():
        shutil.rmtree(dp_root)
    struct_dir.mkdir(parents=True, exist_ok=True)

    pack_mcmeta = {
        "pack": {
            "description": "OalgoMind QA Lab 48 Factory Structures (MC 26.4)",
            "pack_format": MC264_DATA_PACK_MAJOR,
            "min_format": [MC264_DATA_PACK_MAJOR, MC264_DATA_PACK_MINOR],
            "max_format": [MC264_DATA_PACK_MAJOR, MC264_DATA_PACK_MINOR],
        }
    }
    (dp_root / "pack.mcmeta").write_text(json.dumps(pack_mcmeta, indent=2) + "\n", encoding="utf-8")

    copied: list[str] = []
    seen: set[str] = set()
    for src in nbts:
        name = src.name
        if name in seen:
            raise RuntimeError(f"Duplicate schematic filename across part1/part2: {name}")
        seen.add(name)
        shutil.copy2(src, struct_dir / name)
        copied.append(name)

    return {
        "datapackDir": str(dp_root),
        "structureDir": str(struct_dir),
        "packFormat": MC264_DATA_PACK_MAJOR,
        "count": len(copied),
        "files": copied,
    }


def list_crash_reports(game_dir: Path) -> dict[str, float]:
    crash_dir = game_dir / "crash-reports"
    if not crash_dir.is_dir():
        return {}
    out: dict[str, float] = {}
    for p in sorted(crash_dir.iterdir()):
        if p.is_file():
            out[p.name] = p.stat().st_mtime
    return out


def http_get_status(url: str, timeout: float = 5.0) -> tuple[int, int]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return int(resp.status), len(body)
    except urllib.error.HTTPError as exc:
        return int(exc.code), 0
    except Exception:
        return 0, 0


def run_launcher(
    extra_args: list[str],
    timeout: float = 360.0,
) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(TOOLS_DIR / "launch_oalgomind.py"), *extra_args]
    log(f"Launcher: {' '.join(cmd)}")
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.stdout.strip():
        print(proc.stdout.rstrip(), flush=True)
    if proc.stderr.strip():
        print(proc.stderr.rstrip(), file=sys.stderr, flush=True)
    return proc


def wait_for_client(game_dir: Path, timeout: float = 90.0) -> OalgoMindClient:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            sess = session_file_path(game_dir)
            if sess.is_file():
                client = OalgoMindClient.from_session(game_dir=game_dir, timeout=30.0)
                h = client.health()
                if h.get("ok"):
                    return client
        except Exception as exc:
            last_err = exc
        time.sleep(1.5)
    raise RuntimeError(f"OalgoMind session/health not ready within {timeout:.0f}s (last error: {last_err})")


def wait_for_title_screen_ready(client: OalgoMindClient, game_dir: Path, timeout: float = 180.0) -> dict[str, Any]:
    """Wait until MC finishes initial resource/model reload AND displays the Title Screen."""
    latest_log = game_dir / "logs" / "latest.log"
    deadline = time.monotonic() + timeout
    reload_done = False
    last_status: dict[str, Any] = {}
    title_seen_at: float | None = None
    while time.monotonic() < deadline:
        if not reload_done and latest_log.is_file():
            try:
                text = latest_log.read_text(encoding="utf-8", errors="replace")
                if "Minecraft resource reload: FINISHED" in text:
                    reload_done = True
                    log("Initial MC resource reload finished (FancyMenu milestone).")
            except OSError:
                pass
        try:
            st = client.world_status()
            last_status = st
            state = str(st.get("state") or "")
            scr = str(st.get("screenSimpleName") or st.get("screenClass") or "")
            is_title = state == "title_screen" or "TitleScreen" in scr or "MainMenu" in scr
            if is_title and title_seen_at is None:
                title_seen_at = time.monotonic()
                log(f"Title screen detected: {scr} (state={state}, reloadDone={reload_done})")
            # Require reload finished OR 45s settled on title screen (in case FancyMenu absent)
            if is_title and (reload_done or (title_seen_at is not None and (time.monotonic() - title_seen_at) >= 45.0)):
                log("Holding 5.0s post-reload settle before world creation...")
                time.sleep(5.0)
                return st
        except Exception as exc:
            last_status = {"error": str(exc)}
        time.sleep(1.5)
    raise RuntimeError(f"Timed out waiting for Title Screen + resource reload after {timeout:.0f}s; last={last_status}")


def wait_in_world(
    client: OalgoMindClient,
    timeout: float = 150.0,
    latest_log: Path | None = None,
    log_start_offset: int = 0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_status: dict[str, Any] = {}
    while time.monotonic() < deadline:
        if latest_log is not None and latest_log.is_file():
            try:
                with latest_log.open("r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(log_start_offset)
                    chunk = fh.read()
                if "Failed to load datapacks, can't proceed with server load" in chunk:
                    raise RuntimeError("Minecraft logged 'Failed to load datapacks, can't proceed with server load'")
            except OSError:
                pass
        try:
            st = client.world_status()
            last_status = st
            in_world = bool(st.get("inWorld") or st.get("hasPlayer") or st.get("connected"))
            screen_cls = str(st.get("screenClass") or st.get("screen") or "")
            if in_world and "LevelLoadingScreen" not in screen_cls and "ProgressScreen" not in screen_cls:
                return st
        except Exception as exc:
            last_status = {"error": str(exc)}
        time.sleep(1.5)
    raise RuntimeError(f"Timed out waiting to enter world after {timeout:.0f}s; last status={last_status}")


def safe_world_cmd(client: OalgoMindClient, cmd: str, wait_ticks: int = 2) -> dict[str, Any]:
    try:
        return client.rpc("world.command", {"command": cmd, "waitTicks": wait_ticks})
    except TypeError:
        return client.world_command(cmd)
    except OalgoMindError as exc:
        return {"ok": False, "command": cmd, "error": str(exc)}


def ensure_world_and_datapack(
    client: OalgoMindClient,
    game_dir: Path,
    world_name: str,
    reuse_world: bool,
    jei_settle_seconds: float,
) -> dict[str, Any]:
    saves_dir = game_dir / "saves"
    world_dir = saves_dir / world_name
    st = client.world_status()
    info: dict[str, Any] = {"worldName": world_name, "reused": False, "datapack": None}

    already_in_target = bool(
        (st.get("inWorld") or st.get("hasPlayer"))
        and str(st.get("worldName") or st.get("saveName") or st.get("levelName") or "") == world_name
    )

    if reuse_world and already_in_target:
        log(f"Already inside target world '{world_name}' — reusing live session.")
        info["reused"] = True
        dp_info = install_oalgolab_datapack(world_dir)
        info["datapack"] = dp_info
        log(f"Refreshed oalgolab datapack ({dp_info['count']} .nbt files) in {dp_info['datapackDir']}")
    elif reuse_world and (world_dir / "level.dat").is_file():
        log(f"Reusing existing save '{world_name}'; installing oalgolab datapack before opening.")
        info["reused"] = True
        dp_info = install_oalgolab_datapack(world_dir)
        info["datapack"] = dp_info
        if st.get("inWorld") or st.get("hasPlayer"):
            client.world_disconnect()
            time.sleep(2.0)
        res = client.rpc("world.open", {"name": world_name, "disconnectFirst": True}, timeout=180.0)
        log(f"world.open -> {res.get('ok')} {res.get('message', '')}")
        info["openResult"] = res
        wait_in_world(client, timeout=150.0)
    else:
        latest_log = game_dir / "logs" / "latest.log"
        log_offset = latest_log.stat().st_size if latest_log.is_file() else 0
        log(f"Creating fresh superflat world '{world_name}' via world.create_flat...")
        res = client.rpc(
            "world.create_flat",
            {
                "name": world_name,
                "displayName": world_name,
                "overwrite": True,
                "disconnectFirst": True,
                "allowCommands": True,
                "generateStructures": False,
                "bonusChest": False,
                "hardcore": False,
                "gameMode": "creative",
                "difficulty": "normal",
                "preset": "flat",
            },
            timeout=180.0,
        )
        log(f"world.create_flat -> {res.get('ok')} {res.get('error', '') or res.get('status', '')}")
        info["createResult"] = res
        if not res.get("ok", True):
            raise RuntimeError(f"world.create_flat failed: {res}")
        wait_in_world(client, timeout=180.0, latest_log=latest_log, log_start_offset=log_offset)
        if not world_dir.is_dir():
            raise RuntimeError(f"Expected world directory not created: {world_dir}")
        dp_info = install_oalgolab_datapack(world_dir)
        info["datapack"] = dp_info
        log(f"Installed oalgolab datapack ({dp_info['count']} .nbt files) into {dp_info['datapackDir']}")

    # Ensure oalgolab datapack is discovered and enabled in the running integrated server.
    dp_check = safe_world_cmd(client, "datapack list", wait_ticks=4)
    dp_text = json.dumps(dp_check, ensure_ascii=False)
    info["datapackListInitial"] = dp_check
    if "oalgolab" not in dp_text:
        log("oalgolab not yet visible in active server datapacks — enabling via reload / zero-restart reopen...")
        safe_world_cmd(client, 'datapack enable "file/oalgolab"', wait_ticks=4)
        safe_world_cmd(client, "reload", wait_ticks=20)
        dp_check2 = safe_world_cmd(client, "datapack list", wait_ticks=4)
        dp_text2 = json.dumps(dp_check2, ensure_ascii=False)
        info["datapackListAfterReload"] = dp_check2
        if "oalgolab" not in dp_text2:
            log("Reload did not pick up new datapack folder — zero-restart disconnect & world.open...")
            client.world_disconnect()
            time.sleep(2.5)
            reopen_res = client.rpc("world.open", {"name": world_name, "disconnectFirst": True}, timeout=180.0)
            info["reopenForDatapack"] = reopen_res
            wait_in_world(client, timeout=150.0)
            dp_check3 = safe_world_cmd(client, "datapack list", wait_ticks=4)
            info["datapackListAfterReopen"] = dp_check3
    elif "file/oalgolab" in dp_text and "available" in dp_text.lower():
        safe_world_cmd(client, 'datapack enable "file/oalgolab"', wait_ticks=4)
        safe_world_cmd(client, "reload", wait_ticks=20)

    # Dismiss pause screen if open
    try:
        client.rpc("world.dismiss_pause", {})
    except Exception:
        pass

    # Configure clean, deterministic arena state (MC 26.4 snake_case gamerules)
    setup_cmds = [
        "difficulty normal",
        "gamemode creative",
        "time set noon",
        "weather clear",
        *[f"gamerule {k} {v}" for k, v in MC264_ARENA_GAMERULES],
        f"tp @s {DEFAULT_ARENA_ORIGIN[0]} {DEFAULT_ARENA_ORIGIN[1]} {DEFAULT_ARENA_ORIGIN[2]}",
    ]
    cmd_results: list[dict[str, Any]] = []
    for c in setup_cmds:
        r = safe_world_cmd(client, c, wait_ticks=2)
        cmd_results.append({"cmd": c, "ok": r.get("ok"), "output": r.get("output") or r.get("logDelta") or r.get("error")})
    info["arenaSetup"] = cmd_results

    if jei_settle_seconds > 0:
        log(f"Waiting {jei_settle_seconds:.1f}s for world chunks, registries & JEI settle...")
        time.sleep(jei_settle_seconds)

    # Verify one known template exists in the datapack registry (best-effort probe via world.command logs)
    log_probe = safe_world_cmd(client, "datapack list enabled", wait_ticks=2)
    info["datapackEnabled"] = log_probe
    try:
        manifest = client.rpc("factory.load_manifest", {"includeChecks": False})
        info["manifestLoadedCount"] = manifest.get("count") or len(manifest.get("factories") or [])
    except Exception as exc:
        info["manifestLoadError"] = str(exc)

    return info


def summarize_suite_report(spec: SuiteSpec, report_path: Path) -> dict[str, Any]:
    if not report_path.is_file():
        return {"present": False, "path": str(report_path)}
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"present": True, "path": str(report_path), "parseError": str(exc)}

    summary: dict[str, Any] = {"present": True, "path": str(report_path)}
    if isinstance(data.get("summary"), dict):
        summary["summary"] = data["summary"]
    if isinstance(data.get("totals"), dict):
        summary["totals"] = data["totals"]
    if isinstance(data.get("checks"), list):
        checks = data["checks"]
        passed = sum(1 for c in checks if isinstance(c, dict) and (c.get("passed") is True or str(c.get("status", "")).upper().startswith("PASS")))
        failed = len(checks) - passed
        summary["checkCounts"] = {"total": len(checks), "passed": passed, "failed": failed}
    if isinstance(data.get("results"), list):
        results = data["results"]
        verdicts: dict[str, int] = {}
        for r in results:
            if not isinstance(r, dict):
                continue
            v = str(r.get("verdict") or r.get("status") or ("PASS" if r.get("passed") else "FAIL"))
            verdicts[v] = verdicts.get(v, 0) + 1
        summary["factoryVerdicts"] = verdicts
        summary["factoryCount"] = len(results)
    if isinstance(data.get("factories"), list):
        results = data["factories"]
        verdicts = {}
        for r in results:
            if not isinstance(r, dict):
                continue
            v = str(r.get("verdict") or r.get("status") or ("PASS" if r.get("passed") else "FAIL"))
            verdicts[v] = verdicts.get(v, 0) + 1
        summary["factoryVerdicts"] = verdicts
        summary["factoryCount"] = len(results)
    return summary


def run_suite(
    spec: SuiteSpec,
    game_dir: Path,
    out_root: Path,
    only_filter: str | None,
) -> dict[str, Any]:
    out_dir = out_root / spec.rel_out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        str(TOOLS_DIR / spec.script),
        "--game-dir", str(game_dir),
        "--out-dir", str(out_dir),
        *spec.extra_args,
    ]
    if only_filter and spec.supports_only:
        cmd.extend(["--only", only_filter])

    log(f"=== Running suite [{spec.key}]: {' '.join(cmd)} ===")
    t0 = time.monotonic()
    stdout_log = out_dir / "_runner_stdout.log"
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
    )
    elapsed = round(time.monotonic() - t0, 2)
    combined = (proc.stdout or "") + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else "")
    stdout_log.write_text(combined, encoding="utf-8")

    tail_lines = (proc.stdout or "").splitlines()[-20:]
    for line in tail_lines:
        print(f"  [{spec.key}] {line}", flush=True)
    if proc.returncode != 0 and proc.stderr:
        for line in proc.stderr.splitlines()[-15:]:
            print(f"  [{spec.key} ERR] {line}", file=sys.stderr, flush=True)

    report_path = out_dir / spec.report_file
    report_summary = summarize_suite_report(spec, report_path)
    log(f"=== Suite [{spec.key}] finished: exit={proc.returncode} elapsed={elapsed}s ===")
    return {
        "key": spec.key,
        "script": spec.script,
        "exitCode": proc.returncode,
        "elapsedSeconds": elapsed,
        "outDir": str(out_dir),
        "stdoutLog": str(stdout_log),
        "report": report_summary,
    }


def audit_latest_log(latest_log: Path) -> dict[str, Any]:
    if not latest_log.is_file():
        return {"present": False, "path": str(latest_log)}
    text = latest_log.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    oalgo_errors: list[str] = []
    modpack_errors: list[str] = []
    warn_count = 0
    error_count = 0
    fatal_count = 0
    oalgo_mentions: list[str] = []

    for idx, line in enumerate(lines, start=1):
        m = LEVEL_TAG_RE.search(line)
        level = m.group(2) if m else ""
        if level == "WARN":
            warn_count += 1
        elif level == "ERROR":
            error_count += 1
        elif level == "FATAL":
            fatal_count += 1

        is_oalgo = bool(OALGOMIND_LOG_RE.search(line))
        if is_oalgo and len(oalgo_mentions) < 40:
            oalgo_mentions.append(f"L{idx}: {line[:260]}")

        if level in ("ERROR", "FATAL") or (is_oalgo and FATAL_LOG_RE.search(line)):
            entry = f"L{idx}: {line[:320]}"
            if is_oalgo:
                if len(oalgo_errors) < 100:
                    oalgo_errors.append(entry)
            else:
                if len(modpack_errors) < 150:
                    modpack_errors.append(entry)

    return {
        "present": True,
        "path": str(latest_log),
        "lineCount": len(lines),
        "warnCount": warn_count,
        "errorCount": error_count,
        "fatalCount": fatal_count,
        "oalgoMindMentionSample": oalgo_mentions,
        "oalgoMindErrors": oalgo_errors,
        "oalgoMindErrorCount": len(oalgo_errors),
        "modpackErrorsSample": modpack_errors,
        "modpackErrorCount": len(modpack_errors),
    }


def check_web_console_and_rpcs(client: OalgoMindClient, http_port: int) -> dict[str, Any]:
    base = f"http://127.0.0.1:{http_port}"
    routes = {}
    for route in ("/health", "/console", "/console/console.css", "/console/console.js"):
        status, size = http_get_status(base + route, timeout=5.0)
        routes[route] = {"status": status, "bytes": size}
    methods_count = 0
    try:
        req = urllib.request.Request(
            base + "/rpc/methods",
            headers={"Authorization": f"Bearer {client.token}", "X-OalgoMind-Token": client.token},
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            methods = payload.get("methods") if isinstance(payload, dict) else payload
            if isinstance(methods, list):
                methods_count = len(methods)
    except Exception as exc:
        routes["/rpc/methods"] = {"error": str(exc)}
    return {"routes": routes, "rpcMethodCount": methods_count}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run all 5 OalgoMind QA suites in one MC 26.4 session locally.")
    p.add_argument("--client-root", type=Path, default=DEFAULT_CLIENT_ROOT)
    p.add_argument("--game-dir", type=Path, default=DEFAULT_GAME_DIR)
    p.add_argument("--world-name", default=DEFAULT_WORLD_NAME)
    p.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    p.add_argument("--http-port", type=int, default=DEFAULT_HTTP_PORT)
    p.add_argument("--tcp-port", type=int, default=DEFAULT_TCP_PORT)
    p.add_argument("--launch-timeout", type=int, default=300)
    p.add_argument("--jei-settle-seconds", type=float, default=15.0)
    p.add_argument("--suites", default="all", help="Comma-separated subset: autonomy,d1_d3,d4_d8,d9_d11,d12_d14 or all")
    p.add_argument("--only", default=None, help="Forward --only <filter> to selected suite(s).")
    p.add_argument("--reuse-world", action="store_true", help="Reuse existing OalgoMind_QA_Arena save if present.")
    p.add_argument("--attach", action="store_true", help="Attach to an already-running MC session (skip launch & stop).")
    p.add_argument("--headless-console", action="store_true", help="Run companion console headlessly to log file instead of window.")
    p.add_argument("--keep-running", action="store_true", help="Leave MC and companion console running after completion.")
    p.add_argument("--dry-run", action="store_true", help="Verify 49 schematics, suites, and launcher dry-run without booting MC.")
    p.add_argument("--test-datapack", type=Path, default=None, help="Test datapack staging into a temp directory and exit.")
    return p.parse_args(argv)


def select_suites(raw: str) -> list[SuiteSpec]:
    if not raw or raw.strip().lower() == "all":
        return list(ALL_SUITES)
    wanted = {x.strip().lower() for x in raw.split(",") if x.strip()}
    selected = [s for s in ALL_SUITES if s.key in wanted]
    missing = wanted - {s.key for s in selected}
    if missing:
        raise ValueError(f"Unknown suite key(s): {sorted(missing)}; valid={[s.key for s in ALL_SUITES]}")
    return selected


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    nbts = collect_schematic_nbts()
    selected = select_suites(args.suites)

    if args.test_datapack is not None:
        info = install_oalgolab_datapack(args.test_datapack)
        print(json.dumps(info, indent=2))
        return 0 if info["count"] == 49 else 1

    if args.dry_run:
        missing_scripts = [s.script for s in selected if not (TOOLS_DIR / s.script).is_file()]
        launcher_proc = run_launcher([
            "--client-root", str(args.client_root),
            "--game-dir", str(args.game_dir),
            "--http-port", str(args.http_port),
            "--tcp-port", str(args.tcp_port),
            "--dry-run", "--json",
        ], timeout=60.0)
        summary = {
            "dryRun": True,
            "schematicCount": len(nbts),
            "part1Count": len(list(PART1_DIR.glob("*.nbt"))),
            "part2Count": len(list(PART2_DIR.glob("*.nbt"))),
            "selectedSuites": [s.key for s in selected],
            "missingScripts": missing_scripts,
            "launcherDryRunExit": launcher_proc.returncode,
            "arenaOrigin": list(DEFAULT_ARENA_ORIGIN),
            "mc264DataPackFormat": [MC264_DATA_PACK_MAJOR, MC264_DATA_PACK_MINOR],
            "gameDirExists": args.game_dir.is_dir(),
        }
        print(json.dumps(summary, indent=2))
        return 0 if (len(nbts) == 49 and not missing_scripts and launcher_proc.returncode == 0) else 1

    if len(nbts) != 49:
        log(f"WARNING: expected 49 .nbt schematics, found {len(nbts)}")

    args.out_root.mkdir(parents=True, exist_ok=True)
    summary_path = args.out_root / "summary.json"
    pre_crashes = list_crash_reports(args.game_dir)

    summary: dict[str, Any] = {
        "startedAt": utc_now_iso(),
        "host": os.environ.get("COMPUTERNAME", "local"),
        "gameDir": str(args.game_dir),
        "worldName": args.world_name,
        "arenaOrigin": list(DEFAULT_ARENA_ORIGIN),
        "schematicCount": len(nbts),
        "attach": args.attach,
        "keepRunning": args.keep_running,
        "suites": [],
    }

    launched_here = False
    try:
        if not args.attach:
            launch_args = [
                "--client-root", str(args.client_root),
                "--game-dir", str(args.game_dir),
                "--http-port", str(args.http_port),
                "--tcp-port", str(args.tcp_port),
                "--timeout", str(args.launch_timeout),
                "--wait-title-screen",
                "--keep-on-fail",
            ]
            if args.headless_console:
                launch_args.append("--headless-console")
            log("Launching Minecraft 26.4 locally with OalgoMind + companion console...")
            t_launch = time.monotonic()
            lp = run_launcher(launch_args, timeout=args.launch_timeout + 120)
            summary["launchExitCode"] = lp.returncode
            summary["launchElapsedSeconds"] = round(time.monotonic() - t_launch, 2)
            if lp.returncode != 0:
                raise RuntimeError(f"launch_oalgomind.py failed with exit {lp.returncode}")
            launched_here = True

        client = wait_for_client(args.game_dir, timeout=90.0)
        summary["session"] = {
            "baseUrl": client.base_url,
            "httpPort": args.http_port,
            "tcpPort": args.tcp_port,
            "health": client.health(),
        }
        summary["webAndRpcs"] = check_web_console_and_rpcs(client, args.http_port)
        log(
            f"Connected to OalgoMind: RPCs={summary['webAndRpcs']['rpcMethodCount']} "
            f"/console={summary['webAndRpcs']['routes'].get('/console', {}).get('status')}"
        )

        # Wait for full initial resource/model reload + Title Screen before calling world.create_flat
        if not args.attach:
            summary["titleScreenReady"] = wait_for_title_screen_ready(client, args.game_dir, timeout=180.0)

        # Ensure world exists + datapack installed + settled
        summary["worldSetup"] = ensure_world_and_datapack(
            client=client,
            game_dir=args.game_dir,
            world_name=args.world_name,
            reuse_world=args.reuse_world or args.attach,
            jei_settle_seconds=0.0 if args.attach else args.jei_settle_seconds,
        )

        # Capture pre-suite CrashShield baseline
        try:
            summary["errorsBefore"] = client.errors_recent()
        except Exception as exc:
            summary["errorsBefore"] = {"error": str(exc)}

        # Execute ALL selected suites sequentially in the SINGLE MC session
        for spec in selected:
            res = run_suite(spec, args.game_dir, args.out_root, args.only)
            summary["suites"].append(res)
            # Persist incrementally after every suite
            summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        # Post-suite CrashShield audit
        try:
            summary["errorsAfter"] = client.errors_recent()
            summary["errorsStats"] = client.rpc("errors.stats", {})
        except Exception as exc:
            summary["errorsAfter"] = {"error": str(exc)}

        # Post-suite status snapshot
        try:
            summary["finalHealth"] = client.health()
            summary["finalWorldStatus"] = client.world_status()
        except Exception as exc:
            summary["finalHealth"] = {"error": str(exc)}

    except Exception as exc:
        summary["fatalError"] = repr(exc)
        log(f"FATAL ERROR: {exc}")
    finally:
        # Audit logs & crash reports before/after shutdown
        summary["latestLogAudit"] = audit_latest_log(args.game_dir / "logs" / "latest.log")
        post_crashes = list_crash_reports(args.game_dir)
        new_crashes = [name for name, mtime in post_crashes.items() if name not in pre_crashes or mtime > pre_crashes[name]]
        summary["newCrashReports"] = new_crashes

        if launched_here and not args.keep_running:
            log("Shutting down MC 26.4 and companion console cleanly...")
            sp = run_launcher([
                "--client-root", str(args.client_root),
                "--game-dir", str(args.game_dir),
                "--stop",
                "--json",
            ], timeout=60.0)
            sess_path = session_file_path(args.game_dir)
            summary["shutdown"] = {
                "exitCode": sp.returncode,
                "stdout": (sp.stdout or "").strip(),
                "sessionFileCleaned": not sess_path.exists(),
            }
        elif args.attach:
            summary["shutdown"] = {"skipped": "attach"}
        else:
            summary["shutdown"] = {"skipped": "keep_running"}

        summary["finishedAt"] = utc_now_iso()
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        log(f"Saved unified summary to {summary_path}")

    if "fatalError" in summary:
        return 1
    if summary.get("newCrashReports"):
        log(f"FAIL: new crash report(s) detected: {summary['newCrashReports']}")
        return 1
    any_nonzero = any(s.get("exitCode", 1) != 0 for s in summary["suites"])
    return 1 if any_nonzero else 0


if __name__ == "__main__":
    raise SystemExit(main())
