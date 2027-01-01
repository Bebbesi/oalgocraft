#!/usr/bin/env python3
"""Production launcher for a local Minecraft 26.4 NeoForge client with OalgoMind.

Resolves exact version JSONs, libraries, logging config, and launch arguments
identically to the OalgoCraft Launcher / port/tools/test_client_launch.py, while
enforcing the safe JDK 25 G1GC profile (never UseCompactObjectHeaders or
UseStringDeduplication), passing OalgoMind system properties, launching the
persistent companion console behind Minecraft, and waiting until both
.oalgomind-session.json and /health report ok=true.

Usage:
    python tools/launch_oalgomind.py [--dry-run] [--quickPlaySingleplayer WORLD]
    python tools/launch_oalgomind.py --stop
    python tools/launch_oalgomind.py --status
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Mandatory safe JDK 25 JVM flags (G1GC tuned for OalgoCraft 26.4 client).
# NEVER add -XX:+UseCompactObjectHeaders (Temurin 25.0.5 G1GC nKlass segfault)
# and NEVER add -XX:+UseStringDeduplication.
SAFE_JDK25_GC_FLAGS: tuple[str, ...] = (
    "-XX:+UseG1GC",
    "-XX:G1HeapRegionSize=16M",
    "-XX:InitiatingHeapOccupancyPercent=35",
    "-XX:+ParallelRefProcEnabled",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:+DisableExplicitGC",
    "-XX:G1NewSizePercent=30",
    "-XX:G1MaxNewSizePercent=40",
    "-XX:G1ReservePercent=20",
    "-XX:G1HeapWastePercent=5",
    "-XX:G1MixedGCCountTarget=4",
    "-XX:G1MixedGCLiveThresholdPercent=90",
    "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=32",
    "-XX:+PerfDisableSharedMem",
    "-XX:MaxTenuringThreshold=1",
    "-XX:MaxGCPauseMillis=50",
    "-XX:SoftRefLRUPolicyMSPerMB=10",
)

FORBIDDEN_JVM_FLAG_SUBSTRINGS: tuple[str, ...] = (
    "UseCompactObjectHeaders",
    "UseStringDeduplication",
)

FATAL_LOG_MARKERS: tuple[str, ...] = (
    "Preparing crash report",
    "Failed to wait for future",
    "ModLoadingException",
    "Error loading mods",
    "Caught exception during event",
    "Unreported exception thrown!",
    "Exception in thread",
    "/FATAL]:",
    "A fatal error has been detected by the Java Runtime Environment",
    "EXCEPTION_ACCESS_VIOLATION",
)

DEFAULT_MC_VERSION = "26.4"
DEFAULT_NEOFORGE_PROFILE = "neoforge-26.4.0.32-beta"
DEFAULT_HTTP_PORT = 28765
DEFAULT_TCP_PORT = 28766
DEFAULT_XMS_GB = 4
DEFAULT_XMX_GB = 12
DEFAULT_PLAYER_NAME = "OalgoMindTest"

SW_SHOWNOACTIVATE = 4
STARTF_USESHOWWINDOW = 0x00000001
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000
WIN_CMDLINE_LIMIT = 32767

SESSION_FILENAME = ".oalgomind-session.json"
LAUNCHER_STATE_FILENAME = ".oalgomind-launcher.json"


def default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app_data) / "OalgoCraft" / "_client"


def default_console_script() -> Path:
    return Path(__file__).resolve().parent / "oalgomind_console.py"


def offline_uuid_for_player(name: str) -> str:
    return str(uuid.uuid3(uuid.NAMESPACE_DNS, f"OfflinePlayer:{name}"))


def detect_rule_arch() -> str:
    machine = (platform.machine() or "").lower()
    if machine in ("amd64", "x86_64", "x64"):
        return "x86_64"
    if machine in ("arm64", "aarch64"):
        return "aarch64"
    if machine in ("i386", "i686", "x86"):
        return "x86"
    return machine or "x86_64"


def rule_matches(rule: dict[str, Any]) -> bool:
    os_rule = rule.get("os")
    if os_rule:
        name = os_rule.get("name")
        target_os = "windows" if os.name == "nt" else sys.platform.lower()
        if name and name.lower() != target_os:
            return False
        arch = os_rule.get("arch")
        if arch and not re.match(f"^(?:{arch})$", detect_rule_arch(), re.I):
            return False
        ver = os_rule.get("version")
        if ver and not re.search(ver, platform.version(), re.I):
            return False
    features = rule.get("features")
    if features:
        for v in features.values():
            if v is True:
                return False
    return True


def rules_allow(item: dict[str, Any]) -> bool:
    rules = item.get("rules")
    if not rules:
        return True
    allowed = False
    for r in rules:
        if rule_matches(r):
            allowed = r.get("action", "allow").lower() == "allow"
    return allowed


def resolve_libraries(
    base_v: dict[str, Any],
    forge_v: dict[str, Any],
    libs_dir: Path,
    client_jar: Path,
) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()
    for v in (base_v, forge_v):
        for lib in v.get("libraries", []):
            if not rules_allow(lib):
                continue
            artifact = lib.get("downloads", {}).get("artifact", {})
            rel = artifact.get("path")
            if not rel:
                continue
            full = str((libs_dir / rel.replace("/", os.sep)).resolve())
            if os.path.exists(full) and full.lower() not in seen:
                seen.add(full.lower())
                paths.append(full)
    if client_jar.exists():
        c = str(client_jar.resolve())
        if c.lower() not in seen:
            paths.append(c)
    return paths


def expand_args(
    version: dict[str, Any],
    group: str,
    placeholders: dict[str, str],
) -> list[str]:
    out: list[str] = []
    for item in version.get("arguments", {}).get(group, []):
        if isinstance(item, str):
            val = item
            for k, v in placeholders.items():
                val = val.replace(k, v)
            out.append(val)
        elif isinstance(item, dict) and rules_allow(item):
            vals = item.get("value", [])
            if isinstance(vals, str):
                vals = [vals]
            for s in vals:
                val = s
                for k, v in placeholders.items():
                    val = val.replace(k, v)
                out.append(val)
    return out


def assets_directory_candidates(client_root: Path) -> list[Path]:
    candidates = [client_root / "assets"]
    app_data = os.environ.get("APPDATA")
    if app_data:
        candidates.append(Path(app_data) / ".minecraft" / "assets")
    candidates.append(Path.home() / ".gradle" / "caches" / "neoformruntime" / "assets")
    return candidates


def find_assets_directory(client_root: Path, asset_index: str) -> Path:
    for cand in assets_directory_candidates(client_root):
        if (cand / "indexes" / f"{asset_index}.json").is_file() and (cand / "objects").is_dir():
            return cand
    return client_root / "assets"


def find_log_config(base_v: dict[str, Any], client_root: Path, assets_dir: Path) -> tuple[str, Path] | None:
    log_client = base_v.get("logging", {}).get("client", {})
    log_cfg_id = log_client.get("file", {}).get("id", "")
    arg_tmpl = log_client.get("argument", "")
    if not log_cfg_id or not arg_tmpl:
        return None
    for cand in [assets_dir, *assets_directory_candidates(client_root)]:
        p = cand / "log_configs" / log_cfg_id
        if p.is_file():
            return arg_tmpl, p
    return None


def ensure_client_jar_ready(vanilla_jar: Path, client_jar: Path) -> None:
    """Mirror OalgoCraft Launcher hardlink/copy of vanilla jar under NeoForge profile name."""
    if client_jar.exists() and vanilla_jar.exists():
        if client_jar.stat().st_size == vanilla_jar.stat().st_size:
            return
    if not vanilla_jar.exists():
        if client_jar.exists():
            return
        raise FileNotFoundError(f"Vanilla client jar missing: {vanilla_jar}")
    client_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp = client_jar.with_suffix(f".link.{os.getpid()}.tmp")
    try:
        if tmp.exists():
            tmp.unlink()
        try:
            os.link(vanilla_jar, tmp)
            os.replace(tmp, client_jar)
            return
        except OSError:
            if tmp.exists():
                tmp.unlink()
        shutil.copy2(vanilla_jar, client_jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def validate_no_forbidden_flags(flags: list[str]) -> list[str]:
    found: list[str] = []
    for flag in flags:
        low = flag.lower()
        for bad in FORBIDDEN_JVM_FLAG_SUBSTRINGS:
            if bad.lower() in low:
                found.append(flag)
                break
    return found


def build_jvm_flags(
    *,
    xms_gb: int,
    xmx_gb: int,
    http_port: int,
    tcp_port: int,
    enabled: bool = True,
    auto_start: bool = True,
    crash_shield: bool = True,
    extra_args: list[str] | tuple[str, ...] = (),
) -> list[str]:
    if xms_gb < 1 or xmx_gb < xms_gb:
        raise ValueError(f"Invalid heap sizes: Xms={xms_gb}G, Xmx={xmx_gb}G (require 1 <= Xms <= Xmx)")
    flags: list[str] = [
        f"-Xms{xms_gb}G",
        f"-Xmx{xmx_gb}G",
        *SAFE_JDK25_GC_FLAGS,
        f"-Doalgomind.enabled={'true' if enabled else 'false'}",
        f"-Doalgomind.autoStart={'true' if auto_start else 'false'}",
        f"-Doalgomind.httpPort={http_port}",
        f"-Doalgomind.tcpPort={tcp_port}",
        f"-Doalgomind.crashShield={'true' if crash_shield else 'false'}",
    ]
    flags.extend(extra_args)
    forbidden = validate_no_forbidden_flags(flags)
    if forbidden:
        raise ValueError(
            "Refusing to launch with forbidden Temurin 25 JVM flag(s): " + ", ".join(forbidden)
        )
    return flags


def build_launch_spec(args: argparse.Namespace) -> dict[str, Any]:
    client_root = Path(args.client_root).resolve()
    game_dir = Path(args.game_dir).resolve() if args.game_dir else (client_root / "game")
    java_name = "java.exe" if os.name == "nt" else "java"
    java_exe = client_root / "runtime" / "java-25" / "bin" / java_name
    libs_dir = client_root / "libraries"
    natives_dir = client_root / "natives"
    base_json = client_root / "versions" / args.mc_version / f"{args.mc_version}.json"
    forge_json = client_root / "versions" / args.neoforge_profile / f"{args.neoforge_profile}.json"
    vanilla_jar = client_root / "versions" / args.mc_version / f"{args.mc_version}.jar"
    client_jar = client_root / "versions" / args.neoforge_profile / f"{args.neoforge_profile}.jar"

    for req in (java_exe, base_json, forge_json, game_dir, libs_dir):
        if not req.exists():
            raise FileNotFoundError(f"Required path missing: {req}")

    base_v = json.loads(base_json.read_text(encoding="utf-8"))
    forge_v = json.loads(forge_json.read_text(encoding="utf-8"))
    asset_index = base_v["assetIndex"]["id"]
    version_name = forge_v["id"]
    assets_dir = find_assets_directory(client_root, asset_index)
    if not assets_dir.exists():
        raise FileNotFoundError(f"Assets directory missing: {assets_dir}")

    player_name = args.player_name
    auth_uuid = args.auth_uuid or offline_uuid_for_player(player_name)

    cp_entries = resolve_libraries(base_v, forge_v, libs_dir, client_jar)
    placeholders = {
        "${auth_player_name}": player_name,
        "${version_name}": version_name,
        "${game_directory}": str(game_dir),
        "${assets_root}": str(assets_dir),
        "${assets_index_name}": asset_index,
        "${auth_uuid}": auth_uuid,
        "${auth_access_token}": args.auth_access_token,
        "${clientid}": "",
        "${auth_xuid}": "",
        "${user_type}": args.user_type,
        "${version_type}": "OalgoCraft",
        "${natives_directory}": str(natives_dir),
        "${launcher_name}": "OalgoCraft",
        "${launcher_version}": "1.0",
        "${library_directory}": str(libs_dir),
        "${classpath_separator}": os.pathsep,
        "${resolution_width}": str(args.width or 1280),
        "${resolution_height}": str(args.height or 720),
        "${classpath}": os.pathsep.join(cp_entries),
    }

    jvm_flags = build_jvm_flags(
        xms_gb=args.xms_gb,
        xmx_gb=args.memory_gb,
        http_port=args.http_port,
        tcp_port=args.tcp_port,
        enabled=not args.disable_oalgomind,
        crash_shield=not args.no_crash_shield,
        extra_args=args.jvm_args,
    )

    base_jvm_args = expand_args(base_v, "jvm", placeholders)
    log_cfg_pair = find_log_config(base_v, client_root, assets_dir)
    log_jvm_args: list[str] = []
    if log_cfg_pair is not None:
        arg_tmpl, cfg_path = log_cfg_pair
        log_jvm_args.append(arg_tmpl.replace("${path}", str(cfg_path)))
    forge_jvm_args = expand_args(forge_v, "jvm", placeholders)

    # Double-check merged JVM args (in case version JSON ever reintroduced a forbidden flag).
    merged_jvm_check = validate_no_forbidden_flags(
        [*jvm_flags, *base_jvm_args, *log_jvm_args, *forge_jvm_args]
    )
    if merged_jvm_check:
        raise ValueError(
            "Forbidden Temurin 25 JVM flag(s) detected in resolved command: "
            + ", ".join(merged_jvm_check)
        )

    main_class = forge_v["mainClass"]
    game_args = [
        *expand_args(base_v, "game", placeholders),
        *expand_args(forge_v, "game", placeholders),
    ]

    if args.width and args.height:
        game_args.extend(["--width", str(args.width), "--height", str(args.height)])

    if args.quick_play_singleplayer and args.quick_play_multiplayer:
        raise ValueError("Cannot specify both --quickPlaySingleplayer and --quickPlayMultiplayer")
    if args.quick_play_singleplayer:
        game_args.extend(["--quickPlaySingleplayer", args.quick_play_singleplayer])
    elif args.quick_play_multiplayer:
        game_args.extend(["--quickPlayMultiplayer", args.quick_play_multiplayer])

    if args.extra_game_args:
        game_args.extend(args.extra_game_args)

    cmd = [
        str(java_exe),
        *jvm_flags,
        *base_jvm_args,
        *log_jvm_args,
        *forge_jvm_args,
        main_class,
        *game_args,
    ]

    if args.no_console_window:
        console_mode = "none"
    elif args.headless_console:
        console_mode = "headless"
    else:
        console_mode = "window"

    console_script = Path(args.console_script).resolve()
    console_cmd: list[str] | None = None
    if console_mode != "none":
        console_cmd = [
            sys.executable,
            "-u",
            str(console_script),
            "--game-dir",
            str(game_dir),
        ]

    env_overrides = {
        "FML_EARLY_WINDOW_DARK": "1",
        "PATH_PREPEND": f"{java_exe.parent}{os.pathsep}{natives_dir}",
    }

    return {
        "client_root": client_root,
        "game_dir": game_dir,
        "java_exe": java_exe,
        "natives_dir": natives_dir,
        "assets_dir": assets_dir,
        "vanilla_jar": vanilla_jar,
        "client_jar": client_jar,
        "version_name": version_name,
        "main_class": main_class,
        "classpath_count": len(cp_entries),
        "jvm_flags": jvm_flags,
        "base_jvm_args": base_jvm_args,
        "log_jvm_args": log_jvm_args,
        "forge_jvm_args": forge_jvm_args,
        "game_args": game_args,
        "cmd": cmd,
        "full_cmd_len": len(subprocess.list2cmdline(cmd)),
        "console_mode": console_mode,
        "console_script": console_script,
        "console_cmd": console_cmd,
        "env_overrides": env_overrides,
        "player_name": player_name,
        "http_port": args.http_port,
        "tcp_port": args.tcp_port,
        "session_file": game_dir / SESSION_FILENAME,
        "launcher_state_file": (
            Path(args.pid_file).resolve() if args.pid_file else game_dir / LAUNCHER_STATE_FILENAME
        ),
        "mc_log": game_dir / "logs" / "oalgomind-launcher.log",
        "console_log": game_dir / "logs" / "oalgomind-console.log",
        "latest_log": game_dir / "logs" / "latest.log",
        "crash_dir": game_dir / "crash-reports",
        "quick_play_singleplayer": args.quick_play_singleplayer,
        "quick_play_multiplayer": args.quick_play_multiplayer,
    }


def _win_query_process_ctypes(pid: int) -> dict[str, Any] | None:
    """Query process metadata via Win32 APIs (works with PROCESS_QUERY_LIMITED_INFORMATION).

    Uses QueryFullProcessImageNameW, GetProcessTimes, and NtQueryInformationProcess
    (ProcessCommandLineInformation = 60, which works without reading target PEB).
    Returns None if the PID does not exist or has already exited.
    """
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    PROCESS_COMMAND_LINE_INFORMATION = 60
    STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
    STATUS_BUFFER_TOO_SMALL = 0xC0000023
    STATUS_BUFFER_OVERFLOW = 0x80000005

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", ctypes.c_uint16),
            ("MaximumLength", ctypes.c_uint16),
            ("Buffer", ctypes.c_void_p),
        ]

    kernel32 = ctypes.windll.kernel32
    ntdll = ctypes.windll.ntdll
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    kernel32.GetProcessTimes.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
    ]
    ntdll.NtQueryInformationProcess.restype = ctypes.c_uint32
    ntdll.NtQueryInformationProcess.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
    ]

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
    if not handle:
        return None
    try:
        exit_code = ctypes.c_uint32(0)
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) and exit_code.value != STILL_ACTIVE:
            return None

        exe = ""
        buf_size = ctypes.c_uint32(32768)
        exe_buf = ctypes.create_unicode_buffer(buf_size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, exe_buf, ctypes.byref(buf_size)):
            exe = exe_buf.value
        name = Path(exe).name if exe else ""

        created_ms: int | None = None
        c_time = FILETIME()
        e_time = FILETIME()
        k_time = FILETIME()
        u_time = FILETIME()
        if kernel32.GetProcessTimes(
            handle,
            ctypes.byref(c_time),
            ctypes.byref(e_time),
            ctypes.byref(k_time),
            ctypes.byref(u_time),
        ):
            ft_int = (int(c_time.dwHighDateTime) << 32) | int(c_time.dwLowDateTime)
            # Windows FILETIME epoch (1601-01-01) to Unix epoch (1970-01-01) in 100ns ticks.
            created_ms = (ft_int - 116444736000000000) // 10000

        cmdline = ""
        ret_len = ctypes.c_uint32(0)
        st = ntdll.NtQueryInformationProcess(
            handle, PROCESS_COMMAND_LINE_INFORMATION, None, 0, ctypes.byref(ret_len)
        )
        if st in (STATUS_INFO_LENGTH_MISMATCH, STATUS_BUFFER_TOO_SMALL, STATUS_BUFFER_OVERFLOW) and ret_len.value > 0:
            cap = ret_len.value + 64
            raw_buf = ctypes.create_string_buffer(cap)
            st2 = ntdll.NtQueryInformationProcess(
                handle, PROCESS_COMMAND_LINE_INFORMATION, raw_buf, cap, ctypes.byref(ret_len)
            )
            if st2 == 0:
                ustr = UNICODE_STRING.from_buffer_copy(raw_buf)
                if ustr.Buffer and ustr.Length > 0:
                    cmdline = ctypes.wstring_at(ustr.Buffer, ustr.Length // 2)

        return {
            "pid": pid,
            "name": name,
            "exe": exe,
            "cmdline": cmdline,
            "createdMs": created_ms,
        }
    finally:
        kernel32.CloseHandle(handle)


def _query_process_info(pid: int) -> dict[str, Any] | None:
    """Return {'pid', 'name', 'exe', 'cmdline', 'createdMs'} if PID is alive, else None."""
    if pid <= 0:
        return None
    if os.name == "nt":
        info = _win_query_process_ctypes(pid)
        if info is None:
            return None
        # Only fall back to PowerShell CIM if ctypes couldn't read cmdline or exe.
        if info.get("cmdline") and info.get("exe"):
            return info
        ps_cmd = (
            f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId={pid}' -ErrorAction SilentlyContinue; "
            "if ($p) { "
            "$cms = $null; "
            "if ($p.CreationDate) { $cms = [long](([DateTimeOffset]$p.CreationDate).ToUnixTimeMilliseconds()) }; "
            "@{pid=[int]$p.ProcessId; name=[string]$p.Name; exe=[string]$p.ExecutablePath; "
            "cmdline=[string]$p.CommandLine; createdMs=$cms} | ConvertTo-Json -Compress }"
        )
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                timeout=10,
            )
            text = res.stdout.decode("utf-8", errors="replace").strip()
            if text:
                data = json.loads(text)
                if isinstance(data, dict) and data.get("pid"):
                    for k in ("name", "exe", "cmdline", "createdMs"):
                        if not info.get(k) and data.get(k):
                            info[k] = data[k]
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass
        return info
    else:
        try:
            os.kill(pid, 0)
        except OSError:
            return None
        cmdline = ""
        cmdline_path = Path(f"/proc/{pid}/cmdline")
        if cmdline_path.exists():
            cmdline = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
        exe = ""
        exe_link = Path(f"/proc/{pid}/exe")
        try:
            if exe_link.exists():
                exe = str(exe_link.resolve())
        except OSError:
            pass
        return {
            "pid": pid,
            "name": Path(exe).name if exe else "",
            "exe": exe,
            "cmdline": cmdline,
            "createdMs": None,
        }


def _norm_win_path(p: str | Path | None) -> str:
    if not p:
        return ""
    try:
        return os.path.normcase(os.path.normpath(str(Path(p).resolve())))
    except OSError:
        return os.path.normcase(os.path.normpath(str(p)))


def is_expected_mc_process(
    info: dict[str, Any] | None,
    game_dir: Path | None = None,
    *,
    expected_exe: str | Path | None = None,
    expected_created_ms: int | None = None,
    fallback_started_ms: int | None = None,
) -> bool:
    if not info:
        return False
    name = (info.get("name") or "").lower()
    cmdline = (info.get("cmdline") or "").lower()
    actual_created = info.get("createdMs")
    if os.name == "nt" and name and name not in ("java.exe", "javaw.exe"):
        return False
    # Reject PID reuse immediately when exact creation timestamp disagrees.
    if isinstance(expected_created_ms, (int, float)) and isinstance(actual_created, (int, float)):
        if abs(actual_created - expected_created_ms) > 3000:
            return False
    if cmdline:
        markers = ("neoforge", "oalgomind", "fml.startup.client")
        if any(m in cmdline for m in markers):
            return True
        if game_dir and str(game_dir).lower() in cmdline:
            return True
        return False
    # Fallback ONLY when OS cmdline is empty/unreadable: require exact java.exe path
    # AND matching process creation timestamp (never kills unrelated java.exe).
    actual_exe = _norm_win_path(info.get("exe"))
    exp_exe = _norm_win_path(expected_exe)
    if actual_exe and exp_exe and actual_exe == exp_exe and isinstance(actual_created, (int, float)):
        if isinstance(expected_created_ms, (int, float)):
            return abs(actual_created - expected_created_ms) <= 3000
        if isinstance(fallback_started_ms, (int, float)):
            return -5000 <= (actual_created - fallback_started_ms) <= 15000
    return False


def is_expected_console_process(
    info: dict[str, Any] | None,
    *,
    expected_exe: str | Path | None = None,
    expected_created_ms: int | None = None,
    fallback_started_ms: int | None = None,
) -> bool:
    if not info:
        return False
    name = (info.get("name") or "").lower()
    cmdline = (info.get("cmdline") or "").lower()
    actual_created = info.get("createdMs")
    if os.name == "nt" and name and name not in ("python.exe", "pythonw.exe", "py.exe", "cmd.exe"):
        return False
    if isinstance(expected_created_ms, (int, float)) and isinstance(actual_created, (int, float)):
        if abs(actual_created - expected_created_ms) > 3000:
            return False
    if cmdline:
        return "oalgomind_console.py" in cmdline
    actual_exe = _norm_win_path(info.get("exe"))
    exp_exe = _norm_win_path(expected_exe)
    if actual_exe and exp_exe and actual_exe == exp_exe and isinstance(actual_created, (int, float)):
        if isinstance(expected_created_ms, (int, float)):
            return abs(actual_created - expected_created_ms) <= 3000
        if isinstance(fallback_started_ms, (int, float)):
            return -5000 <= (actual_created - fallback_started_ms) <= 15000
    return False


def terminate_pid_tree(pid: int, *, force: bool) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        cmd = ["taskkill", "/T", "/PID", str(pid)]
        if force:
            cmd.insert(1, "/F")
        res = subprocess.run(cmd, capture_output=True)
        return res.returncode == 0
    try:
        sig = 9 if force else 15
        os.kill(pid, sig)
        return True
    except OSError:
        return False


def stop_verified_process(
    pid: int,
    label: str,
    verify_fn: Any,
    grace_seconds: float,
    *,
    expected_exe: str | Path | None = None,
    expected_created_ms: int | None = None,
) -> dict[str, Any]:
    info = _query_process_info(pid)
    if info is None:
        return {"label": label, "pid": pid, "status": "not_running"}
    if not verify_fn(info):
        return {
            "label": label,
            "pid": pid,
            "status": "skipped_mismatch",
            "name": info.get("name", ""),
            "exe": info.get("exe", ""),
            "cmdlineLen": len(info.get("cmdline") or ""),
            "createdMs": info.get("createdMs"),
            "expectedExe": str(expected_exe) if expected_exe else None,
            "expectedCreatedMs": expected_created_ms,
        }
    terminate_pid_tree(pid, force=False)
    deadline = time.time() + max(0.0, grace_seconds)
    while time.time() < deadline:
        if _query_process_info(pid) is None:
            return {"label": label, "pid": pid, "status": "stopped_graceful"}
        time.sleep(0.3)
    terminate_pid_tree(pid, force=True)
    time.sleep(0.5)
    still_alive = _query_process_info(pid) is not None
    return {
        "label": label,
        "pid": pid,
        "status": "force_killed" if not still_alive else "still_running",
    }


def _http_get_json(url: str, timeout: float = 3.0, token: str | None = None) -> dict[str, Any] | None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with opener.open(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None


def _read_session_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _is_in_world_state(state_payload: dict[str, Any] | None) -> bool:
    if not state_payload:
        return False
    target = state_payload
    if isinstance(state_payload.get("result"), dict):
        target = state_payload["result"]
    if target.get("inWorld") is True:
        return True
    player = target.get("player")
    if isinstance(player, dict) and (player.get("name") or player.get("pos") or player.get("x") is not None):
        return True
    if target.get("world") and isinstance(target.get("world"), dict) and target["world"].get("loaded") is True:
        return True
    return False


def _print_tail(path: Path, lines: int = 40, label: str | None = None) -> None:
    if not path.is_file():
        return
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    if not content:
        return
    header = label or path.name
    print(f"\n=== LAST {min(lines, len(content))} LINES OF {header} ===", flush=True)
    print("\n".join(content[-lines:]), flush=True)


def _spawn_console(spec: dict[str, Any]) -> tuple[subprocess.Popen[Any] | None, Any]:
    console_mode = spec["console_mode"]
    console_cmd = spec["console_cmd"]
    if console_mode == "none" or not console_cmd:
        return None, None
    console_script: Path = spec["console_script"]
    if not console_script.is_file():
        print(
            f"[launch_oalgomind] WARNING: console script not found ({console_script}); skipping console spawn.",
            flush=True,
        )
        return None, None

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    repo_root = str(Path(__file__).resolve().parent.parent)

    if console_mode == "headless":
        console_log: Path = spec["console_log"]
        console_log.parent.mkdir(parents=True, exist_ok=True)
        fh = open(console_log, "w", encoding="utf-8", buffering=1)
        kwargs: dict[str, Any] = {
            "cwd": repo_root,
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": fh,
            "stderr": subprocess.STDOUT,
        }
        if os.name == "nt":
            kwargs["creationflags"] = CREATE_NO_WINDOW
        proc = subprocess.Popen(console_cmd, **kwargs)
        return proc, fh

    # Visible separate Windows console opened behind Minecraft without stealing focus.
    kwargs = {"cwd": repo_root, "env": env}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= STARTF_USESHOWWINDOW
        si.wShowWindow = SW_SHOWNOACTIVATE
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = CREATE_NEW_CONSOLE
        kwargs["close_fds"] = True
    proc = subprocess.Popen(console_cmd, **kwargs)
    return proc, None


def cmd_stop(args: argparse.Namespace) -> int:
    client_root = Path(args.client_root).resolve()
    game_dir = Path(args.game_dir).resolve() if args.game_dir else (client_root / "game")
    state_file = Path(args.pid_file).resolve() if args.pid_file else game_dir / LAUNCHER_STATE_FILENAME
    session_file = game_dir / SESSION_FILENAME

    state = _read_session_json(state_file)
    session = _read_session_json(session_file)

    mc_pid = None
    console_pid = None
    mc_exe = None
    mc_created_ms = None
    console_exe = None
    console_created_ms = None
    fallback_started_ms = None
    if state:
        mc_pid = state.get("mcPid")
        console_pid = state.get("consolePid")
        mc_exe = state.get("mcExe") or str(client_root / "runtime" / "java-25" / "bin" / "java.exe")
        mc_created_ms = state.get("mcCreatedMs")
        console_exe = state.get("consoleExe")
        console_created_ms = state.get("consoleCreatedMs")
        fallback_started_ms = state.get("startedAtMs")
    if not mc_pid and session:
        mc_pid = session.get("pid")
        # Do NOT use session startedAtMs as process creation time (written late at ClientStartedEvent).

    results: list[dict[str, Any]] = []
    if isinstance(console_pid, int) and console_pid > 0:
        results.append(
            stop_verified_process(
                console_pid,
                "console",
                lambda info: is_expected_console_process(
                    info,
                    expected_exe=console_exe,
                    expected_created_ms=console_created_ms,
                    fallback_started_ms=fallback_started_ms,
                ),
                grace_seconds=2.0,
                expected_exe=console_exe,
                expected_created_ms=console_created_ms,
            )
        )
    if isinstance(mc_pid, int) and mc_pid > 0:
        results.append(
            stop_verified_process(
                mc_pid,
                "minecraft",
                lambda info: is_expected_mc_process(
                    info,
                    game_dir,
                    expected_exe=mc_exe,
                    expected_created_ms=mc_created_ms,
                    fallback_started_ms=fallback_started_ms,
                ),
                grace_seconds=args.stop_grace,
                expected_exe=mc_exe,
                expected_created_ms=mc_created_ms,
            )
        )

    if not results:
        print("[launch_oalgomind] No tracked OalgoMind Minecraft or console PID found.")
        return 0

    # Clean launcher state file if MC is no longer running (or was skipped mismatch -> keep!).
    mc_res = next((r for r in results if r["label"] == "minecraft"), None)
    if state_file.exists() and (mc_res is None or mc_res["status"] in ("not_running", "stopped_graceful", "force_killed")):
        try:
            state_file.unlink()
        except OSError:
            pass
    if session_file.exists() and session and isinstance(session.get("pid"), int):
        if _query_process_info(session["pid"]) is None:
            try:
                session_file.unlink()
            except OSError:
                pass

    if args.json:
        print(json.dumps({"ok": True, "results": results}, indent=2))
    else:
        for r in results:
            print(f"[launch_oalgomind] {r['label']} PID {r['pid']}: {r['status']}")

    still_running = any(r["status"] == "still_running" for r in results)
    return 1 if still_running else 0


def cmd_status(args: argparse.Namespace) -> int:
    client_root = Path(args.client_root).resolve()
    game_dir = Path(args.game_dir).resolve() if args.game_dir else (client_root / "game")
    state_file = Path(args.pid_file).resolve() if args.pid_file else game_dir / LAUNCHER_STATE_FILENAME
    session_file = game_dir / SESSION_FILENAME

    state = _read_session_json(state_file)
    session = _read_session_json(session_file)

    mc_pid = (state or {}).get("mcPid") or (session or {}).get("pid")
    console_pid = (state or {}).get("consolePid")
    mc_exe = (state or {}).get("mcExe") or (
        str(client_root / "runtime" / "java-25" / "bin" / "java.exe") if state else None
    )
    mc_created_ms = (state or {}).get("mcCreatedMs")
    console_exe = (state or {}).get("consoleExe")
    console_created_ms = (state or {}).get("consoleCreatedMs")
    fallback_started_ms = (state or {}).get("startedAtMs")

    mc_info = _query_process_info(mc_pid) if isinstance(mc_pid, int) else None
    console_info = _query_process_info(console_pid) if isinstance(console_pid, int) else None
    mc_alive = is_expected_mc_process(
        mc_info,
        game_dir,
        expected_exe=mc_exe,
        expected_created_ms=mc_created_ms,
        fallback_started_ms=fallback_started_ms,
    )
    console_alive = is_expected_console_process(
        console_info,
        expected_exe=console_exe,
        expected_created_ms=console_created_ms,
        fallback_started_ms=fallback_started_ms,
    )

    http_port = (session or {}).get("httpPort") or (state or {}).get("httpPort") or args.http_port
    health = _http_get_json(f"http://127.0.0.1:{http_port}/health", timeout=2.0)

    payload = {
        "ok": True,
        "mcRunning": mc_alive,
        "mcPid": mc_pid if isinstance(mc_pid, int) else None,
        "consoleRunning": console_alive,
        "consolePid": console_pid if isinstance(console_pid, int) else None,
        "sessionFileExists": session_file.is_file(),
        "httpPort": http_port,
        "health": health,
        "launcherState": str(state_file) if state_file.is_file() else None,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"[launch_oalgomind] MC={'UP' if mc_alive else 'DOWN'} (pid={payload['mcPid']}), "
            f"Console={'UP' if console_alive else 'DOWN'} (pid={payload['consolePid']}), "
            f"Health={'OK' if (health and health.get('ok')) else 'DOWN'} (port={http_port})"
        )
    return 0 if (mc_alive and health and health.get("ok")) else 1


def cmd_dry_run(spec: dict[str, Any], as_json: bool) -> int:
    forbidden = validate_no_forbidden_flags(
        [*spec["jvm_flags"], *spec["base_jvm_args"], *spec["log_jvm_args"], *spec["forge_jvm_args"]]
    )
    cmdline_ok = spec["full_cmd_len"] < WIN_CMDLINE_LIMIT or os.name != "nt"
    summary = {
        "ok": (len(forbidden) == 0 and cmdline_ok),
        "mode": "dry-run",
        "java_exe": str(spec["java_exe"]),
        "cwd": str(spec["game_dir"]),
        "version_name": spec["version_name"],
        "main_class": spec["main_class"],
        "player_name": spec["player_name"],
        "classpath_count": spec["classpath_count"],
        "client_jar_exists": spec["client_jar"].exists(),
        "jvm_flags": spec["jvm_flags"],
        "log_jvm_args": spec["log_jvm_args"],
        "game_args": spec["game_args"],
        "console_mode": spec["console_mode"],
        "console_script_exists": spec["console_script"].is_file(),
        "console_cmd": spec["console_cmd"],
        "env_overrides": spec["env_overrides"],
        "full_cmd_len": spec["full_cmd_len"],
        "win_cmdline_limit_ok": cmdline_ok,
        "forbidden_flags_found": forbidden,
        "forbidden_flags_check": "PASS" if not forbidden else "FAIL",
        "http_port": spec["http_port"],
        "tcp_port": spec["tcp_port"],
        "session_file": str(spec["session_file"]),
        "launcher_state_file": str(spec["launcher_state_file"]),
        "full_cmd": spec["cmd"],
    }
    if as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"[launch_oalgomind] DRY-RUN ({spec['version_name']})")
        print(f"  java_exe        : {summary['java_exe']}")
        print(f"  cwd             : {summary['cwd']}")
        print(f"  player_name     : {summary['player_name']}")
        print(f"  classpath_count : {summary['classpath_count']} (client_jar={summary['client_jar_exists']})")
        print(f"  main_class      : {summary['main_class']}")
        print(f"  jvm_flags       : {' '.join(summary['jvm_flags'])}")
        print(f"  log_jvm_args    : {' '.join(summary['log_jvm_args']) or '(none)'}")
        print(f"  game_args       : {' '.join(summary['game_args'])}")
        print(f"  console_mode    : {summary['console_mode']} (script_exists={summary['console_script_exists']})")
        print(f"  console_cmd     : {' '.join(summary['console_cmd']) if summary['console_cmd'] else '(disabled)'}")
        print(f"  full_cmd_len    : {summary['full_cmd_len']} chars (limit_ok={summary['win_cmdline_limit_ok']})")
        print(f"  forbidden_check : {summary['forbidden_flags_check']}")
        if forbidden:
            print(f"  FORBIDDEN FOUND : {forbidden}")
    return 0 if summary["ok"] else 2


def cmd_launch(spec: dict[str, Any], args: argparse.Namespace) -> int:
    game_dir: Path = spec["game_dir"]
    state_file: Path = spec["launcher_state_file"]
    session_file: Path = spec["session_file"]
    latest_log: Path = spec["latest_log"]
    mc_log: Path = spec["mc_log"]
    crash_dir: Path = spec["crash_dir"]

    # Guard against launching a duplicate instance over a live tracked MC client.
    existing_state = _read_session_json(state_file)
    if existing_state and isinstance(existing_state.get("mcPid"), int):
        info = _query_process_info(existing_state["mcPid"])
        if is_expected_mc_process(
            info,
            game_dir,
            expected_exe=existing_state.get("mcExe") or str(spec["java_exe"]),
            expected_created_ms=existing_state.get("mcCreatedMs"),
            fallback_started_ms=existing_state.get("startedAtMs"),
        ):
            print(
                f"[launch_oalgomind] ERROR: OalgoMind MC instance already running "
                f"(PID {existing_state['mcPid']}). Run --stop first.",
                file=sys.stderr,
            )
            return 2

    if spec["full_cmd_len"] >= WIN_CMDLINE_LIMIT and os.name == "nt":
        print(
            f"[launch_oalgomind] ERROR: Command line length {spec['full_cmd_len']} exceeds "
            f"Windows limit ({WIN_CMDLINE_LIMIT}).",
            file=sys.stderr,
        )
        return 2

    # Ensure NeoForge-named copy/hardlink of vanilla jar exists (safe if already matching).
    ensure_client_jar_ready(spec["vanilla_jar"], spec["client_jar"])

    # Clean stale session file ONLY if its recorded PID is definitely dead.
    old_session = _read_session_json(session_file)
    if old_session:
        old_pid = old_session.get("pid")
        if not isinstance(old_pid, int) or _query_process_info(old_pid) is None:
            try:
                session_file.unlink()
            except OSError:
                pass

    existing_crashes = set(crash_dir.glob("*.txt")) if crash_dir.exists() else set()
    existing_hs_errs = set(game_dir.glob("hs_err_pid*.log"))
    if latest_log.exists():
        try:
            latest_log.unlink()
        except OSError:
            pass

    mc_log.parent.mkdir(parents=True, exist_ok=True)
    mc_log_fh = open(mc_log, "w", encoding="utf-8", errors="replace", buffering=1)

    env = os.environ.copy()
    env["FML_EARLY_WINDOW_DARK"] = "1"
    env["PATH"] = os.pathsep.join([str(spec["java_exe"].parent), str(spec["natives_dir"]), env.get("PATH", "")])

    start_ts = time.time()
    print(
        f"[launch_oalgomind] Starting MC {args.mc_version} ({args.neoforge_profile}), "
        f"{spec['classpath_count']} classpath entries, -Xms{args.xms_gb}G -Xmx{args.memory_gb}G, "
        f"console={spec['console_mode']}...",
        flush=True,
    )

    mc_proc = subprocess.Popen(
        spec["cmd"],
        cwd=str(game_dir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=mc_log_fh,
        stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    console_proc: subprocess.Popen[Any] | None = None
    console_log_fh: Any = None
    try:
        console_proc, console_log_fh = _spawn_console(spec)
    except OSError as exc:
        print(f"[launch_oalgomind] WARNING: failed spawning console window: {exc}", flush=True)

    mc_info_now = _query_process_info(mc_proc.pid) or {}
    console_info_now = _query_process_info(console_proc.pid) if console_proc else None

    launcher_record: dict[str, Any] = {
        "launcherPid": os.getpid(),
        "mcPid": mc_proc.pid,
        "mcExe": mc_info_now.get("exe") or str(spec["java_exe"]),
        "mcCreatedMs": mc_info_now.get("createdMs"),
        "consolePid": console_proc.pid if console_proc else None,
        "consoleExe": (console_info_now or {}).get("exe") if console_proc else None,
        "consoleCreatedMs": (console_info_now or {}).get("createdMs") if console_proc else None,
        "consoleMode": spec["console_mode"],
        "consoleLog": str(spec["console_log"]) if spec["console_mode"] == "headless" else None,
        "mcLog": str(mc_log),
        "clientRoot": str(spec["client_root"]),
        "gameDir": str(game_dir),
        "playerName": spec["player_name"],
        "httpPort": spec["http_port"],
        "tcpPort": spec["tcp_port"],
        "sessionFile": str(session_file),
        "quickPlaySingleplayer": spec["quick_play_singleplayer"],
        "quickPlayMultiplayer": spec["quick_play_multiplayer"],
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "startedAtMs": int(start_ts * 1000),
        "ready": False,
        "titleScreenReached": False,
        "inWorld": False,
        "health": None,
    }
    _write_json_atomic(state_file, launcher_record)

    print(
        f"[launch_oalgomind] Spawned MC PID={mc_proc.pid}"
        + (f", Console PID={console_proc.pid}" if console_proc else "")
        + f"; state -> {state_file}",
        flush=True,
    )

    if args.no_wait:
        mc_log_fh.close()
        if console_log_fh:
            console_log_fh.close()
        return 0

    atlas_ready = False
    sound_ready = False
    ready_since: float | None = None
    last_pos = 0
    crash_detected: str | None = None
    session_data: dict[str, Any] | None = None
    health_data: dict[str, Any] | None = None
    in_world = False
    succeeded = False

    try:
        while time.time() - start_ts < args.timeout:
            time.sleep(1.0)

            if latest_log.exists():
                try:
                    if latest_log.stat().st_size < last_pos:
                        last_pos = 0
                    with open(latest_log, "r", encoding="utf-8", errors="replace") as lf:
                        lf.seek(last_pos)
                        chunk = lf.read()
                        last_pos = lf.tell()
                    for line in chunk.splitlines():
                        if any(m in line for m in FATAL_LOG_MARKERS):
                            crash_detected = line
                            break
                        if "Created: " in line and "atlas" in line:
                            atlas_ready = True
                        if "Sound engine started" in line or "OpenAL initialized" in line:
                            sound_ready = True
                except OSError:
                    pass

            if crash_dir.exists():
                new_crashes = set(crash_dir.glob("*.txt")) - existing_crashes
                if new_crashes and not crash_detected:
                    crash_detected = f"New crash report: {sorted(new_crashes)[0].name}"

            new_hs_errs = set(game_dir.glob("hs_err_pid*.log")) - existing_hs_errs
            if new_hs_errs and not crash_detected:
                crash_detected = f"JVM crash dump: {sorted(new_hs_errs)[0].name}"

            if crash_detected:
                print(
                    f"[launch_oalgomind] CRASH at +{time.time() - start_ts:.1f}s: {crash_detected}",
                    flush=True,
                )
                time.sleep(2.0)
                break

            rc = mc_proc.poll()
            if rc is not None:
                crash_detected = f"Minecraft exited prematurely with code {rc}"
                print(f"[launch_oalgomind] {crash_detected}", flush=True)
                break

            # Verify session file belongs to this exact MC PID (no stale reuse).
            if session_data is None:
                cand = _read_session_json(session_file)
                if cand and cand.get("token"):
                    cand_pid = cand.get("pid")
                    if not isinstance(cand_pid, int) or cand_pid == mc_proc.pid:
                        session_data = cand
                        print(
                            f"[launch_oalgomind] Session detected at +{time.time() - start_ts:.1f}s "
                            f"(httpPort={cand.get('httpPort')}, tcpPort={cand.get('tcpPort')})",
                            flush=True,
                        )

            if session_data is not None:
                http_port = int(session_data.get("httpPort") or args.http_port)
                health = _http_get_json(f"http://127.0.0.1:{http_port}/health", timeout=2.0)
                if health and health.get("ok") is True:
                    if health_data is None:
                        print(
                            f"[launch_oalgomind] /health OK at +{time.time() - start_ts:.1f}s "
                            f"(mod={health.get('mod')} v{health.get('version')})",
                            flush=True,
                        )
                    health_data = health
                    if args.wait_in_world and not in_world:
                        st = _http_get_json(
                            f"http://127.0.0.1:{http_port}/state",
                            timeout=2.0,
                            token=str(session_data.get("token", "")),
                        )
                        if _is_in_world_state(st):
                            in_world = True
                            print(
                                f"[launch_oalgomind] In-world state confirmed at +{time.time() - start_ts:.1f}s",
                                flush=True,
                            )

            title_ok = (not args.wait_title_screen) or (atlas_ready and sound_ready)
            world_ok = (not args.wait_in_world) or in_world
            bridge_ok = (args.disable_oalgomind) or (
                session_data is not None and health_data is not None and health_data.get("ok") is True
            )

            if bridge_ok and title_ok and world_ok:
                if ready_since is None:
                    ready_since = time.time()
                    if args.stability_seconds > 0:
                        print(
                            f"[launch_oalgomind] All checks ready at +{ready_since - start_ts:.1f}s; "
                            f"holding {args.stability_seconds:.1f}s stability window...",
                            flush=True,
                        )
                if time.time() - ready_since >= args.stability_seconds:
                    succeeded = True
                    http_port = int((session_data or {}).get("httpPort") or args.http_port)
                    launcher_record.update(
                        {
                            "ready": True,
                            "readyAtMs": int(time.time() * 1000),
                            "httpPort": http_port,
                            "tcpPort": int((session_data or {}).get("tcpPort") or args.tcp_port),
                            "titleScreenReached": atlas_ready and sound_ready,
                            "inWorld": in_world,
                            "health": health_data,
                            "webConsoleUrl": f"http://127.0.0.1:{http_port}/console",
                        }
                    )
                    _write_json_atomic(state_file, launcher_record)
                    print(
                        f"[launch_oalgomind] READY after {time.time() - start_ts:.1f}s "
                        f"| MC PID={mc_proc.pid} "
                        + (f"| Console PID={console_proc.pid} " if console_proc else "")
                        + f"| Web Console: http://127.0.0.1:{http_port}/console",
                        flush=True,
                    )
                    return 0
        else:
            print(
                f"[launch_oalgomind] Timeout after {args.timeout}s waiting for readiness "
                f"(session={'yes' if session_data else 'no'}, "
                f"health={'ok' if (health_data and health_data.get('ok')) else 'no'}, "
                f"title={'yes' if (atlas_ready and sound_ready) else 'no'}, "
                f"in_world={'yes' if in_world else 'no'}).",
                flush=True,
            )
    except KeyboardInterrupt:
        print("[launch_oalgomind] Interrupted; stopping spawned processes...", flush=True)
        succeeded = False
    finally:
        mc_log_fh.close()
        if console_log_fh:
            console_log_fh.close()
        if not succeeded and not args.keep_on_fail:
            if console_proc and console_proc.poll() is None:
                stop_verified_process(
                    console_proc.pid,
                    "console",
                    lambda info: is_expected_console_process(
                        info,
                        expected_exe=launcher_record.get("consoleExe"),
                        expected_created_ms=launcher_record.get("consoleCreatedMs"),
                    ),
                    2.0,
                    expected_exe=launcher_record.get("consoleExe"),
                    expected_created_ms=launcher_record.get("consoleCreatedMs"),
                )
            if mc_proc.poll() is None:
                stop_verified_process(
                    mc_proc.pid,
                    "minecraft",
                    lambda info: is_expected_mc_process(
                        info,
                        game_dir,
                        expected_exe=launcher_record.get("mcExe"),
                        expected_created_ms=launcher_record.get("mcCreatedMs"),
                    ),
                    3.0,
                    expected_exe=launcher_record.get("mcExe"),
                    expected_created_ms=launcher_record.get("mcCreatedMs"),
                )
            if state_file.exists():
                try:
                    state_file.unlink()
                except OSError:
                    pass

    _print_tail(latest_log, lines=40, label="latest.log")
    _print_tail(mc_log, lines=40, label="oalgomind-launcher.log")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Launch a local Minecraft 26.4 NeoForge client with OalgoMind and companion console."
    )
    parser.add_argument(
        "--client-root",
        default=str(default_client_root()),
        help="Path to OalgoCraft _client folder (default: %%LOCALAPPDATA%%\\OalgoCraft\\_client).",
    )
    parser.add_argument("--game-dir", default=None, help="Override game directory (default: <client-root>/game).")
    parser.add_argument("--mc-version", default=DEFAULT_MC_VERSION, help=f"MC version id (default: {DEFAULT_MC_VERSION}).")
    parser.add_argument(
        "--neoforge-profile",
        default=DEFAULT_NEOFORGE_PROFILE,
        help=f"NeoForge profile name (default: {DEFAULT_NEOFORGE_PROFILE}).",
    )
    parser.add_argument(
        "--player-name",
        default=os.environ.get("OALGOMIND_PLAYER_NAME", DEFAULT_PLAYER_NAME),
        help=f"Player name (default: {DEFAULT_PLAYER_NAME}).",
    )
    parser.add_argument("--auth-uuid", default=None, help="Optional player UUID (defaults to offline UUID).")
    parser.add_argument("--auth-access-token", default="0", help="Auth access token (default: 0 for offline).")
    parser.add_argument("--user-type", default="legacy", help="MC user_type (default: legacy).")
    parser.add_argument("--xms-gb", type=int, default=DEFAULT_XMS_GB, help=f"Initial JVM heap in GB (default: {DEFAULT_XMS_GB}).")
    parser.add_argument("--memory-gb", type=int, default=DEFAULT_XMX_GB, help=f"Max JVM heap in GB (default: {DEFAULT_XMX_GB}).")
    parser.add_argument("--http-port", type=int, default=DEFAULT_HTTP_PORT, help=f"OalgoMind HTTP port (default: {DEFAULT_HTTP_PORT}).")
    parser.add_argument("--tcp-port", type=int, default=DEFAULT_TCP_PORT, help=f"OalgoMind TCP NDJSON port (default: {DEFAULT_TCP_PORT}).")
    parser.add_argument("--disable-oalgomind", action="store_true", help="Pass -Doalgomind.enabled=false.")
    parser.add_argument("--no-crash-shield", action="store_true", help="Pass -Doalgomind.crashShield=false.")
    parser.add_argument(
        "--jvm-arg",
        action="append",
        default=[],
        dest="jvm_args",
        metavar="ARG",
        help="Extra JVM argument (repeatable; use --jvm-arg=-Dfoo=bar). Forbidden JDK 25 flags are rejected.",
    )
    parser.add_argument(
        "--game-arg",
        action="append",
        default=[],
        dest="extra_game_args",
        metavar="ARG",
        help="Extra Minecraft game argument (repeatable).",
    )
    parser.add_argument("--width", type=int, default=None, help="Optional window width (passed with --height).")
    parser.add_argument("--height", type=int, default=None, help="Optional window height (passed with --width).")
    parser.add_argument(
        "--quickPlaySingleplayer",
        dest="quick_play_singleplayer",
        default=None,
        help="World save folder name to join automatically.",
    )
    parser.add_argument(
        "--quickPlayMultiplayer",
        dest="quick_play_multiplayer",
        default=None,
        help="Server address (host[:port]) to join automatically.",
    )
    parser.add_argument(
        "--console-script",
        default=str(default_console_script()),
        help="Path to oalgomind_console.py.",
    )
    console_group = parser.add_mutually_exclusive_group()
    console_group.add_argument(
        "--no-console-window",
        action="store_true",
        help="Do not spawn oalgomind_console.py.",
    )
    console_group.add_argument(
        "--headless-console",
        action="store_true",
        help="Run oalgomind_console.py headlessly logging to <game-dir>/logs/oalgomind-console.log.",
    )
    parser.add_argument("--pid-file", default=None, help=f"Override launcher state/PID file (default: <game-dir>/{LAUNCHER_STATE_FILENAME}).")
    parser.add_argument("--timeout", type=int, default=300, help="Seconds to wait for session + /health (default: 300).")
    parser.add_argument("--stability-seconds", type=float, default=3.0, help="Seconds to stay alive after ready (default: 3.0).")
    parser.add_argument("--wait-title-screen", action="store_true", help="Also require Title Screen atlas + OpenAL log milestones.")
    parser.add_argument("--wait-in-world", action="store_true", help="Also poll authenticated /state until in-world.")
    parser.add_argument("--no-wait", action="store_true", help="Return immediately after spawning MC and console.")
    parser.add_argument("--keep-on-fail", action="store_true", help="Leave MC/console running on wait timeout/failure for inspection.")
    parser.add_argument("--stop", action="store_true", help="Stop tracked MC and console processes by PID safely.")
    parser.add_argument("--stop-grace", type=float, default=6.0, help="Graceful stop wait seconds before force kill (default: 6.0).")
    parser.add_argument("--status", action="store_true", help="Show tracked MC/console status and /health.")
    parser.add_argument("--dry-run", action="store_true", help="Print and validate command line without launching.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output for --dry-run, --status, or --stop.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.stop:
        return cmd_stop(args)
    if args.status:
        return cmd_status(args)

    try:
        spec = build_launch_spec(args)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[launch_oalgomind] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        return cmd_dry_run(spec, args.json)

    return cmd_launch(spec, args)


if __name__ == "__main__":
    sys.exit(main())
