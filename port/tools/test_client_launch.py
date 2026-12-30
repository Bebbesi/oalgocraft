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
    # Aligned with launcher/Services/MinecraftLaunchService.cs (G1Flags + CommonGcFlags)
    # and scripts/jvm_flags.py client_args(25).
    "-XX:+UseG1GC",
    "-XX:+ParallelRefProcEnabled",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:G1NewSizePercent=15",
    "-XX:G1MaxNewSizePercent=40",
    "-XX:G1HeapRegionSize=16M",
    "-XX:G1ReservePercent=12",
    "-XX:G1HeapWastePercent=5",
    "-XX:G1MixedGCCountTarget=4",
    "-XX:InitiatingHeapOccupancyPercent=65",
    "-XX:+G1UseAdaptiveIHOP",
    "-XX:G1MixedGCLiveThresholdPercent=90",
    "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=16",
    "-XX:MaxTenuringThreshold=4",
    "-XX:MaxGCPauseMillis=50",
    "-XX:+UseStringDeduplication",
    "-XX:MinHeapFreeRatio=30",
    "-XX:MaxHeapFreeRatio=80",
    "-XX:G1PeriodicGCInterval=60000",
    "-XX:+DisableExplicitGC",
    "-XX:+PerfDisableSharedMem",
    "-XX:ReservedCodeCacheSize=768m",
    "-XX:NonNMethodCodeHeapSize=16m",
    "-XX:MetaspaceSize=768m",
    "-XX:MaxDirectMemorySize=4G",
    "-Dio.netty.transport.noNative=true",
    "-Dio.netty.allocator.maxOrder=9",
    "-Dio.netty.allocator.numHeapArenas=2",
    "-Dio.netty.allocator.numDirectArenas=2",
    "-Dio.netty.recycler.maxCapacityPerThread=1024",
    "-Dio.netty.allocator.useCacheForAllThreads=false",
    "-XX:SoftRefLRUPolicyMSPerMB=10",
    "-XX:AOTMode=off",
)

FATAL_MARKERS: tuple[str, ...] = (
    "Preparing crash report",
    "Failed to wait for future",
    "ModLoadingException",
    "Error loading mods",
    "Caught exception during event",
    "Unreported exception thrown!",
    "Exception in thread",
    "/FATAL]:",
    "Caught error loading resourcepacks",
    "incompatible with Sodium",
    "OutOfMemoryError",
)


class LogTailer:
    """Line-buffered log tailer that never splits lines across flush boundaries."""

    def __init__(self, path: Path, *, start_at_end: bool = False) -> None:
        self.path = path
        self._remainder = b""
        self.pos = 0
        if start_at_end and path.is_file():
            try:
                self.pos = path.stat().st_size
            except OSError:
                self.pos = 0

    def read_lines(self) -> list[str]:
        if not self.path.is_file():
            return []
        try:
            size = self.path.stat().st_size
            if size < self.pos:
                self.pos = 0
                self._remainder = b""
            if size == self.pos:
                return []
            with open(self.path, "rb") as lf:
                lf.seek(self.pos)
                raw = lf.read()
                self.pos = lf.tell()
        except OSError:
            return []
        if not raw:
            return []
        data = self._remainder + raw
        last_nl = data.rfind(b"\n")
        if last_nl == -1:
            self._remainder = data
            return []
        complete = data[: last_nl + 1]
        self._remainder = data[last_nl + 1 :]
        return complete.decode("utf-8", errors="replace").splitlines()

    def flush(self) -> list[str]:
        if not self._remainder:
            return []
        line = self._remainder.decode("utf-8", errors="replace")
        self._remainder = b""
        return [line]


def java_executable(client_root: Path) -> Path:
    name = "java.exe" if os.name == "nt" else "java"
    return client_root / "runtime" / "java-25" / "bin" / name


def build_jvm_flags(
    memory_gb: int,
    *,
    minimal: bool = False,
    extra_args: list[str] | tuple[str, ...] = (),
) -> list[str]:
    """Build JVM flags matching launcher/Services/MinecraftLaunchService.cs by default."""
    xms_gb = min(2, max(1, memory_gb))
    if minimal:
        base = [f"-Xms{xms_gb}G", f"-Xmx{memory_gb}G", "-XX:+UseG1GC", "-XX:AOTMode=off"]
    else:
        base = [f"-Xms{xms_gb}G", f"-Xmx{memory_gb}G", *LAUNCHER_GC_FLAGS]
    base.extend(extra_args)
    return base


def default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app_data) / "OalgoCraft" / "_client"


def build_launch_command(
    client_root: Path,
    mc_version: str,
    neoforge_profile: str,
    memory_gb: int,
    width: int = 1280,
    height: int = 720,
    *,
    player_name: str = "OalgoBootTest",
    player_uuid: str = "00000000-0000-0000-0000-000000000001",
    jvm_args: list[str] | tuple[str, ...] = (),
    minimal_jvm_flags: bool = False,
) -> tuple[list[str], dict[str, str], Path, int]:
    java_exe = java_executable(client_root)
    game_dir = client_root / "game"
    libs_dir = client_root / "libraries"
    natives_dir = client_root / "natives"
    assets_dir = client_root / "assets"
    base_json = client_root / "versions" / mc_version / f"{mc_version}.json"
    forge_json = client_root / "versions" / neoforge_profile / f"{neoforge_profile}.json"
    client_jar = client_root / "versions" / neoforge_profile / f"{neoforge_profile}.jar"

    for req in (java_exe, base_json, forge_json, game_dir):
        if not req.exists():
            raise FileNotFoundError(f"Required path missing: {req}")

    base_v = json.loads(base_json.read_text(encoding="utf-8"))
    forge_v = json.loads(forge_json.read_text(encoding="utf-8"))
    asset_index = base_v["assetIndex"]["id"]
    version_name = forge_v["id"]

    cp_entries = resolve_libraries(base_v, forge_v, libs_dir, client_jar)
    placeholders = {
        "${auth_player_name}": player_name,
        "${version_name}": version_name,
        "${game_directory}": str(game_dir),
        "${assets_root}": str(assets_dir),
        "${assets_index_name}": asset_index,
        "${auth_uuid}": player_uuid,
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
        "${resolution_width}": str(width),
        "${resolution_height}": str(height),
        "${classpath}": os.pathsep.join(cp_entries),
    }

    cmd = [
        str(java_exe),
        *build_jvm_flags(memory_gb, minimal=minimal_jvm_flags, extra_args=jvm_args),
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
    return cmd, env, game_dir, len(cp_entries)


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
    try:
        cmd, env, game_dir, cp_count = build_launch_command(
            client_root,
            args.mc_version,
            args.neoforge_profile,
            args.memory_gb,
            jvm_args=args.jvm_args,
            minimal_jvm_flags=args.minimal_jvm_flags,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    latest_log = game_dir / "logs" / "latest.log"
    stdout_log = game_dir / "logs" / "test_client_launch_stdout.log"
    stdout_log.parent.mkdir(parents=True, exist_ok=True)
    crash_dir = game_dir / "crash-reports"

    start_ts = time.time()
    existing_crashes = set(crash_dir.glob("*.txt")) if crash_dir.exists() else set()
    if latest_log.exists():
        try:
            latest_log.unlink()
        except OSError:
            pass

    print(f"[test_client_launch] Starting {args.mc_version} ({args.neoforge_profile}), {cp_count} classpath entries...")
    latest_tailer = LogTailer(latest_log)
    stdout_tailer = LogTailer(stdout_log)

    atlas_ready = False
    sound_ready = False
    ready_since: float | None = None
    crash_detected: str | None = None
    proc: subprocess.Popen | None = None
    out_f = None

    try:
        out_f = open(stdout_log, "w", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(cmd, cwd=str(game_dir), env=env, stdout=out_f, stderr=subprocess.STDOUT)
        while time.time() - start_ts < args.timeout:
            time.sleep(1.5)
            for line in latest_tailer.read_lines():
                if any(m in line for m in FATAL_MARKERS):
                    crash_detected = line
                    break
                if "Created: " in line and "atlas" in line:
                    atlas_ready = True
                if "Sound engine started" in line or "OpenAL initialized" in line:
                    sound_ready = True
            if not crash_detected:
                for sline in stdout_tailer.read_lines():
                    if "OutOfMemoryError" in sline:
                        crash_detected = f"[stdout] {sline}"
                        break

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
        if proc is not None:
            kill_tree(proc.pid)
        if out_f is not None:
            out_f.close()

    if stdout_log.exists():
        slines = stdout_log.read_text(encoding="utf-8", errors="replace").splitlines()
        if slines:
            print("\n=== LAST 40 LINES OF test_client_launch_stdout.log ===")
            print("\n".join(slines[-40:]))
    if latest_log.exists():
        lines = latest_log.read_text(encoding="utf-8", errors="replace").splitlines()
        print("\n=== LAST 40 LINES OF latest.log ===")
        print("\n".join(lines[-40:]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
