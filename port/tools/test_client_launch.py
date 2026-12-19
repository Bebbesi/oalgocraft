#!/usr/bin/env python3
"""Automated Minecraft 26.4 / NeoForge 26.4.0.32-beta client boot test harness.

Launches the prepared Windows client with Java 25 using the exact version JSONs and
classpath resolution as the OalgoCraft Launcher, monitors logs/latest.log and
crash-reports/ until Title Screen milestones (OpenAL + SoundEngine + texture atlases)
remain stable for the verification window, or fails fast with diagnostics on any crash.

Usage:
    python port/tools/test_client_launch.py [--client-root PATH] [--memory-gb 10] [--timeout 240]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def rule_matches(rule: dict) -> bool:
    os_rule = rule.get("os")
    if os_rule:
        name = os_rule.get("name")
        if name and name.lower() != "windows":
            return False
        arch = os_rule.get("arch")
        if arch and not re.match(f"^(?:{arch})$", "x86_64", re.I):
            return False
    features = rule.get("features")
    if features:
        for v in features.values():
            if v is True:
                return False
    return True


def rules_allow(item: dict) -> bool:
    rules = item.get("rules")
    if not rules:
        return True
    allowed = False
    for r in rules:
        if rule_matches(r):
            allowed = r.get("action", "allow").lower() == "allow"
    return allowed


def resolve_libraries(base_v: dict, forge_v: dict, libs_dir: Path, client_jar: Path) -> list[str]:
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


def expand_args(version: dict, group: str, placeholders: dict[str, str]) -> list[str]:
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


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


LAUNCHER_GC_FLAGS: tuple[str, ...] = (
    "-XX:+UseG1GC",
    "-XX:+ParallelRefProcEnabled",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:+DisableExplicitGC",
    "-XX:G1NewSizePercent=30",
    "-XX:G1MaxNewSizePercent=40",
    "-XX:G1HeapRegionSize=8M",
    "-XX:G1ReservePercent=20",
    "-XX:G1HeapWastePercent=5",
    "-XX:G1MixedGCCountTarget=4",
    "-XX:InitiatingHeapOccupancyPercent=15",
    "-XX:G1MixedGCLiveThresholdPercent=90",
    "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=32",
    "-XX:+PerfDisableSharedMem",
    "-XX:MaxTenuringThreshold=1",
    "-XX:MaxGCPauseMillis=50",
    "-XX:+UseStringDeduplication",
    "-XX:MinHeapFreeRatio=20",
    "-XX:MaxHeapFreeRatio=40",
    "-XX:G1PeriodicGCInterval=60000",
    "-XX:SoftRefLRUPolicyMSPerMB=10",
    "-XX:+UseCompactObjectHeaders",
)


def build_jvm_flags(
    memory_gb: int,
    *,
    minimal: bool = False,
    extra_args: list[str] | tuple[str, ...] = (),
) -> list[str]:
    """Build JVM flags matching launcher/Services/MinecraftLaunchService.cs by default."""
    if minimal:
        base = ["-Xms2G", f"-Xmx{memory_gb}G", "-XX:+UseG1GC", "-XX:+UseCompactObjectHeaders"]
    else:
        base = ["-Xms1G", f"-Xmx{memory_gb}G", *LAUNCHER_GC_FLAGS]
    base.extend(extra_args)
    return base


def default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app_data) / "OalgoCraft" / "_client"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a real Minecraft 26.4 NeoForge client boot test.")
    parser.add_argument("--client-root", default=str(default_client_root()), help="Path to OalgoCraft _client folder.")
    parser.add_argument("--mc-version", default="26.4", help="Minecraft version id (default: 26.4).")
    parser.add_argument("--neoforge-profile", default="neoforge-26.4.0.32-beta", help="NeoForge profile folder name.")
    parser.add_argument("--memory-gb", type=int, default=8, help="Max JVM heap in GB (default: 8).")
    parser.add_argument(
        "--jvm-arg",
        action="append",
        default=[],
        dest="jvm_args",
        metavar="ARG",
        help="Extra JVM argument (repeatable; use --jvm-arg=-Dfoo=bar when starting with '-').",
    )
    parser.add_argument(
        "--minimal-jvm-flags",
        action="store_true",
        help="Use minimal G1GC flags instead of the OalgoCraft Launcher's tuned GC profile.",
    )
    parser.add_argument("--timeout", type=int, default=240, help="Max seconds to wait for Title Screen (default: 240).")
    parser.add_argument("--stability-seconds", type=float, default=8.0, help="Seconds to stay alive after Title Screen.")
    args = parser.parse_args()

    client_root = Path(args.client_root)
    java_exe = client_root / "runtime" / "java-25" / "bin" / "java.exe"
    game_dir = client_root / "game"
    libs_dir = client_root / "libraries"
    natives_dir = client_root / "natives"
    assets_dir = client_root / "assets"
    base_json = client_root / "versions" / args.mc_version / f"{args.mc_version}.json"
    forge_json = client_root / "versions" / args.neoforge_profile / f"{args.neoforge_profile}.json"
    client_jar = client_root / "versions" / args.neoforge_profile / f"{args.neoforge_profile}.jar"
    latest_log = game_dir / "logs" / "latest.log"
    crash_dir = game_dir / "crash-reports"

    for req in (java_exe, base_json, forge_json, game_dir):
        if not req.exists():
            print(f"ERROR: Required path missing: {req}", file=sys.stderr)
            return 2

    base_v = json.loads(base_json.read_text(encoding="utf-8"))
    forge_v = json.loads(forge_json.read_text(encoding="utf-8"))
    asset_index = base_v["assetIndex"]["id"]
    version_name = forge_v["id"]

    cp_entries = resolve_libraries(base_v, forge_v, libs_dir, client_jar)
    placeholders = {
        "${auth_player_name}": "OalgoBootTest",
        "${version_name}": version_name,
        "${game_directory}": str(game_dir),
        "${assets_root}": str(assets_dir),
        "${assets_index_name}": asset_index,
        "${auth_uuid}": "00000000-0000-0000-0000-000000000001",
        "${auth_access_token}": "0",
        "${clientid}": "",
        "${auth_xuid}": "",
        "${user_type}": "legacy",
        "${version_type}": "OalgoCraft",
        "${natives_directory}": str(natives_dir),
        "${launcher_name}": "OalgoCraft",
        "${launcher_version}": "1.0",
        "${library_directory}": str(libs_dir),
        "${classpath_separator}": os.pathsep,
        "${resolution_width}": "1280",
        "${resolution_height}": "720",
        "${classpath}": os.pathsep.join(cp_entries),
    }

    cmd = [
        str(java_exe),
        *build_jvm_flags(args.memory_gb, minimal=args.minimal_jvm_flags, extra_args=args.jvm_args),
    ]
    cmd.extend(expand_args(base_v, "jvm", placeholders))
    log_cfg_id = base_v.get("logging", {}).get("client", {}).get("file", {}).get("id", "")
    log_cfg = assets_dir / "log_configs" / log_cfg_id
    if log_cfg_id and log_cfg.is_file():
        cmd.append(base_v["logging"]["client"]["argument"].replace("${path}", str(log_cfg)))
    cmd.extend(expand_args(forge_v, "jvm", placeholders))
    cmd.append(forge_v["mainClass"])
    cmd.extend(expand_args(base_v, "game", placeholders))
    cmd.extend(expand_args(forge_v, "game", placeholders))

    env = os.environ.copy()
    env["FML_EARLY_WINDOW_DARK"] = "1"
    env["PATH"] = os.pathsep.join([str(java_exe.parent), str(natives_dir), env.get("PATH", "")])

    start_ts = time.time()
    existing_crashes = set(crash_dir.glob("*.txt")) if crash_dir.exists() else set()
    if latest_log.exists():
        try:
            latest_log.unlink()
        except OSError:
            pass

    print(f"[test_client_launch] Starting {args.mc_version} ({args.neoforge_profile}), {len(cp_entries)} classpath entries...")
    proc = subprocess.Popen(cmd, cwd=str(game_dir), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    fatal_markers = (
        "Preparing crash report",
        "Failed to wait for future",
        "ModLoadingException",
        "Error loading mods",
        "Caught exception during event",
        "Unreported exception thrown!",
        "Exception in thread",
        "/FATAL]:",
    )

    atlas_ready = False
    sound_ready = False
    ready_since: float | None = None
    last_pos = 0
    crash_detected: str | None = None

    try:
        while time.time() - start_ts < args.timeout:
            time.sleep(1.5)
            if latest_log.exists():
                with open(latest_log, "r", encoding="utf-8", errors="replace") as lf:
                    lf.seek(last_pos)
                    chunk = lf.read()
                    last_pos = lf.tell()
                for line in chunk.splitlines():
                    if any(m in line for m in fatal_markers):
                        crash_detected = line
                        break
                    if "Created: " in line and "atlas" in line:
                        atlas_ready = True
                    if "Sound engine started" in line or "OpenAL initialized" in line:
                        sound_ready = True

            if crash_dir.exists():
                new_crashes = set(crash_dir.glob("*.txt")) - existing_crashes
                if new_crashes and not crash_detected:
                    crash_detected = f"New crash report: {sorted(new_crashes)[0].name}"

            if crash_detected:
                print(f"[test_client_launch] CRASH at +{time.time() - start_ts:.1f}s: {crash_detected}")
                time.sleep(3.0)
                break

            rc = proc.poll()
            if rc is not None:
                crash_detected = f"Process exited prematurely with code {rc}"
                print(f"[test_client_launch] {crash_detected}")
                break

            if atlas_ready and sound_ready:
                if ready_since is None:
                    ready_since = time.time()
                    print(f"[test_client_launch] Title Screen reached at +{ready_since - start_ts:.1f}s; checking stability...")
                elif time.time() - ready_since >= args.stability_seconds:
                    print(f"[test_client_launch] LAUNCH_SUCCESS after {time.time() - start_ts:.1f}s")
                    return 0
        else:
            print(f"[test_client_launch] Timeout after {args.timeout}s waiting for Title Screen")
    finally:
        kill_tree(proc.pid)

    if latest_log.exists():
        lines = latest_log.read_text(encoding="utf-8", errors="replace").splitlines()
        print("\n=== LAST 40 LINES OF latest.log ===")
        print("\n".join(lines[-40:]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
