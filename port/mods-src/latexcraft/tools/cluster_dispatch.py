#!/usr/bin/env python3
"""Distributed multi-host build, sync, and asset-QA dispatcher for LatexCraft (MC 26.4 / JDK 25).

Orchestrates local execution plus optional parallel Windows OpenSSH dispatch to
remote build/QA nodes configured via `LC_CLUSTER_CONFIG` or a gitignored
`tools/.cluster_hosts.local.json` file (strictly guarded to protect any live MC server).

Hard guardrails:
  - NEVER touches any host listed in `forbidden_hosts` / `LC_FORBIDDEN_HOSTS` (hard blocklist).
  - NEVER stops or disturbs `OalgoCraft.Server` on any guarded host.
  - Enforces dynamic safe JVM/Gradle RAM caps per host (guarded server hosts are hard-capped
    and ONLY allowed for Gradle when live free RAM > `min_free_gb`).
  - Always executes remote Windows commands via PowerShell `-EncodedCommand`
    (UTF-16LE base64, strictly < 6000 chars) and decodes raw subprocess bytes
    with `cp850` (`errors='replace'`), never `text=True`.

Usage examples:
  py -3.14 tools/cluster_dispatch.py probe
  py -3.14 tools/cluster_dispatch.py smoke
  py -3.14 tools/cluster_dispatch.py sync --hosts all
  py -3.14 tools/cluster_dispatch.py gradle compileJava test jar --hosts all
  py -3.14 tools/cluster_dispatch.py check --mode assets --hosts all
  py -3.14 tools/cluster_dispatch.py pipeline --hosts all --dry-run
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import datetime
import hashlib
import io
import json
import math
import os
import socket
import subprocess
import sys
import tarfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


MOD_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = MOD_ROOT.parents[2]
LOCAL_CLUSTER_CONFIG = Path(__file__).resolve().parent / ".cluster_hosts.local.json"
REMOTE_MOD_REL = r"port\mods-src\latexcraft"
MANIFEST_FILENAME = ".lc_sync_manifest.json"
MANIFEST_VERSION = 2
MAX_ENCODED_CMD_LEN = 5800
REQUIRED_GRADLE_VERSION = "9.9.4"

# Repo-root-relative subtrees mirrored to the remote work directory so remote Gradle
# JUnit tests (shader, CristelLib parity, KubeJS ore audit) match local repo layout 1:1.
SYNC_REPO_SUBTREES = (
    "port/mods-src/latexcraft",
    "shaders",
    "config/cristellib",
    "kubejs/data/latexcraft",
)

SYNC_EXCLUDE_DIRS = frozenset({
    "build",
    ".gradle",
    "run",
    ".git",
    "__pycache__",
    ".idea",
    ".vscode",
    "node_modules",
})
SYNC_EXCLUDE_EXTS = frozenset({".pyc", ".pyo", ".tmp", ".lock", ".hprof"})


@dataclass(frozen=True)
class HostSpec:
    name: str
    ssh_alias: str | None  # None means local execution
    cpu_threads: int
    ram_total_hint_gb: float
    ram_cap_gb: int
    ram_reserve_gb: float
    min_free_gb: float
    max_workers: int
    role: str
    work_dir: str | None
    live_server_guard: bool = False
    check_weight: int = 1


def _load_cluster_topology() -> tuple[dict[str, HostSpec], tuple[str, ...], frozenset[str], str, tuple[str, ...], tuple[str, ...]]:
    cfg_path_env = os.environ.get("LC_CLUSTER_CONFIG", "").strip()
    cfg_path = Path(cfg_path_env) if cfg_path_env else LOCAL_CLUSTER_CONFIG
    raw_cfg: dict[str, Any] = {}
    if cfg_path.is_file():
        raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    default_remote_work = os.environ.get(
        "LC_REMOTE_WORK",
        str(raw_cfg.get("default_remote_work") or r"C:\oalgocraft_work"),
    )
    extra_jdk_paths = tuple(str(p) for p in raw_cfg.get("extra_jdk_paths", []))
    extra_gradle_paths = tuple(str(p) for p in raw_cfg.get("extra_gradle_paths", []))

    forbidden = {str(h).strip().lower() for h in raw_cfg.get("forbidden_hosts", []) if str(h).strip()}
    env_forbidden = os.environ.get("LC_FORBIDDEN_HOSTS", "")
    for item in env_forbidden.split(","):
        if item.strip():
            forbidden.add(item.strip().lower())

    hosts: dict[str, HostSpec] = {}
    order: list[str] = []
    for entry in raw_cfg.get("hosts", []):
        name = str(entry["name"]).strip().lower()
        spec = HostSpec(
            name=name,
            ssh_alias=entry.get("ssh_alias"),
            cpu_threads=int(entry.get("cpu_threads", 8)),
            ram_total_hint_gb=float(entry.get("ram_total_hint_gb", 16.0)),
            ram_cap_gb=int(entry.get("ram_cap_gb", 8)),
            ram_reserve_gb=float(entry.get("ram_reserve_gb", 4.0)),
            min_free_gb=float(entry.get("min_free_gb", 4.0)),
            max_workers=int(entry.get("max_workers", 4)),
            role=str(entry.get("role", "parallel-qa-test")),
            work_dir=entry.get("work_dir"),
            live_server_guard=bool(entry.get("live_server_guard", False)),
            check_weight=int(entry.get("check_weight", 1)),
        )
        hosts[name] = spec
        order.append(name)

    if not hosts:
        # Generic single-host local fallback when no local cluster config is present.
        hosts["local"] = HostSpec(
            name="local",
            ssh_alias=None,
            cpu_threads=os.cpu_count() or 8,
            ram_total_hint_gb=32.0,
            ram_cap_gb=16,
            ram_reserve_gb=6.0,
            min_free_gb=4.0,
            max_workers=max(2, (os.cpu_count() or 8) // 2),
            role="primary-heavy-build",
            work_dir=None,
            live_server_guard=False,
            check_weight=4,
        )
        order.append("local")

    return hosts, tuple(order), frozenset(forbidden), default_remote_work, extra_jdk_paths, extra_gradle_paths


(
    HOSTS,
    DEFAULT_HOST_ORDER,
    FORBIDDEN_HOSTS,
    DEFAULT_REMOTE_WORK,
    EXTRA_JDK_PATHS,
    EXTRA_GRADLE_PATHS,
) = _load_cluster_topology()


@dataclass
class HostProbe:
    host: str
    reachable: bool
    computer_name: str = ""
    cpu_name: str = ""
    logical_cores: int = 0
    ram_total_gb: float = 0.0
    ram_free_gb: float = 0.0
    c_free_gb: float = 0.0
    jdk25_home: str = ""
    jdk25_version: str = ""
    javac25_version: str = ""
    gradle_home: str = ""
    gradle_cache_warm: bool = False
    python314_version: str = ""
    pillow_ok: bool = False
    numpy_ok: bool = False
    git_version: str = ""
    live_server_detected: bool = False
    safe_xmx_gb: int = 0
    safe_workers: int = 0
    gradle_allowed: bool = False
    guard_reason: str = ""
    work_dir_exists: bool = False
    elapsed_s: float = 0.0
    error: str = ""


@dataclass
class CommandResult:
    host: str
    action: str
    returncode: int
    stdout: str
    stderr: str
    elapsed_s: float
    log_path: str = ""
    skipped: bool = False
    skip_reason: str = ""
    metadata: dict[str, Any] | None = None


def parse_hosts(raw: str | None, *, remote_only: bool = False) -> list[HostSpec]:
    if not raw or raw.strip().lower() == "all":
        names = [h for h in DEFAULT_HOST_ORDER if not (remote_only and HOSTS[h].ssh_alias is None)]
    else:
        names = [item.strip().lower() for item in raw.split(",") if item.strip()]
    specs: list[HostSpec] = []
    seen: set[str] = set()
    for name in names:
        if name in FORBIDDEN_HOSTS:
            raise ValueError(f"Host '{name}' is explicitly forbidden by cluster safety policy.")
        if name not in HOSTS:
            valid = ", ".join(DEFAULT_HOST_ORDER)
            raise ValueError(f"Unknown host '{name}'. Allowed hosts: {valid}")
        if remote_only and HOSTS[name].ssh_alias is None:
            continue
        if name not in seen:
            seen.add(name)
            specs.append(HOSTS[name])
    return specs


def encode_powershell(script: str) -> str:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    if len(encoded) > MAX_ENCODED_CMD_LEN:
        raise ValueError(
            f"Encoded PowerShell command length ({len(encoded)}) exceeds safe limit ({MAX_ENCODED_CMD_LEN})."
        )
    return encoded


def run_raw_subprocess(
    cmd: list[str],
    *,
    timeout: int = 120,
    input_bytes: bytes | None = None,
    cwd: Path | None = None,
) -> tuple[int, str, str, float]:
    """Run subprocess capturing raw bytes and decoding strictly with cp850 (never text=True)."""
    t0 = time.monotonic()
    try:
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "timeout": timeout,
            "cwd": str(cwd) if cwd is not None else None,
        }
        if input_bytes is None:
            kwargs["stdin"] = subprocess.DEVNULL
        else:
            kwargs["input"] = input_bytes
        proc = subprocess.run(cmd, **kwargs)
        elapsed = round(time.monotonic() - t0, 3)
        stdout = proc.stdout.decode("cp850", errors="replace")
        stderr = proc.stderr.decode("cp850", errors="replace")
        return proc.returncode, stdout, stderr, elapsed
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.monotonic() - t0, 3)
        out_b = exc.stdout if isinstance(exc.stdout, (bytes, bytearray)) else b""
        err_b = exc.stderr if isinstance(exc.stderr, (bytes, bytearray)) else b""
        stdout = bytes(out_b).decode("cp850", errors="replace")
        stderr = bytes(err_b).decode("cp850", errors="replace") + f"\n[TIMEOUT after {timeout}s]"
        return 124, stdout, stderr.strip(), elapsed


def is_local_host(spec: HostSpec) -> bool:
    if spec.ssh_alias is None:
        return True
    return socket.gethostname().strip().lower() == spec.name.lower()


def run_ps(
    spec: HostSpec,
    ps_script: str,
    *,
    timeout: int = 120,
    connect_timeout: int = 15,
    input_bytes: bytes | None = None,
) -> tuple[int, str, str, float]:
    enc = encode_powershell(ps_script)
    if is_local_host(spec):
        cmd = ["powershell", "-NoProfile", "-OutputFormat", "Text", "-EncodedCommand", enc]
    else:
        assert spec.ssh_alias is not None
        cmd = [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", f"ConnectTimeout={connect_timeout}",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=4",
            spec.ssh_alias,
            f"powershell -NoProfile -OutputFormat Text -EncodedCommand {enc}",
        ]
    return run_raw_subprocess(cmd, timeout=timeout, input_bytes=input_bytes)


def run_remote_python(
    spec: HostSpec,
    py_code: str,
    *,
    timeout: int = 180,
    connect_timeout: int = 15,
    input_bytes: bytes | None = None,
) -> tuple[int, str, str, float]:
    """Run inline Python via UTF-8 base64 wrapper (immune to cmd.exe quoting/pipe issues)."""
    b64 = base64.b64encode(py_code.encode("utf-8")).decode("ascii")
    one_liner = f"import base64; exec(base64.b64decode('{b64}'))"
    if is_local_host(spec):
        cmd = ["py", "-3.14", "-c", one_liner]
        return run_raw_subprocess(cmd, timeout=timeout, input_bytes=input_bytes)
    if len(one_liner) < MAX_ENCODED_CMD_LEN:
        assert spec.ssh_alias is not None
        cmd = [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", f"ConnectTimeout={connect_timeout}",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=4",
            spec.ssh_alias,
            f'py -3.14 -c "{one_liner}"',
        ]
        return run_raw_subprocess(cmd, timeout=timeout, input_bytes=input_bytes)
    # Fallback for large scripts: pipe Python code through stdin if no binary payload is attached.
    if input_bytes is not None:
        raise ValueError("Cannot attach both oversized Python script and binary stdin payload.")
    assert spec.ssh_alias is not None
    cmd = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", f"ConnectTimeout={connect_timeout}",
        spec.ssh_alias,
        "py -3.14 -",
    ]
    return run_raw_subprocess(cmd, timeout=timeout, input_bytes=py_code.encode("utf-8"))


def compute_safe_ram_allocation(
    spec: HostSpec,
    free_gb: float,
    live_server_detected: bool,
    xmx_override: int | None = None,
) -> tuple[int, int, bool, str]:
    """Compute safe (xmx_gb, max_workers, gradle_allowed, reason) for a host."""
    if spec.live_server_guard:
        if free_gb <= spec.min_free_gb:
            return (
                0,
                0,
                False,
                f"GUARD BLOCKED: free RAM {free_gb:.2f}GB <= {spec.min_free_gb:.1f}GB live-server floor",
            )
        computed = min(spec.ram_cap_gb, max(2, int(math.floor(free_gb - spec.ram_reserve_gb))))
        if xmx_override is not None:
            computed = min(spec.ram_cap_gb, max(1, min(xmx_override, computed)))
        workers = 2 if live_server_detected else spec.max_workers
        srv_note = "live MC server active" if live_server_detected else "server idle, guard enforced"
        return (
            computed,
            workers,
            True,
            f"GUARD OK ({srv_note}; free {free_gb:.2f}GB > {spec.min_free_gb:.1f}GB; capped -Xmx{computed}G)",
        )

    if free_gb < spec.min_free_gb:
        return (
            0,
            0,
            False,
            f"LOW RAM: free {free_gb:.2f}GB < {spec.min_free_gb:.1f}GB minimum",
        )
    computed = min(spec.ram_cap_gb, max(2, int(math.floor(free_gb - spec.ram_reserve_gb))))
    if xmx_override is not None:
        computed = min(spec.ram_cap_gb, max(1, min(xmx_override, computed)))
    return (
        computed,
        spec.max_workers,
        True,
        f"OK (free {free_gb:.2f}GB; cap {spec.ram_cap_gb}GB -> -Xmx{computed}G)",
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"No JSON object found in output: {text[:300]!r}")
    return json.loads(text[start : end + 1])


def _build_probe_ps(work_dir: str) -> str:
    ps_quote = lambda s: "'" + s.replace("'", "''") + "'"
    jdk_extras = "".join("," + ps_quote(p) for p in EXTRA_JDK_PATHS)
    gradle_extras = ",".join(ps_quote(p) for p in EXTRA_GRADLE_PATHS)
    gradle_suffix = f"+@({gradle_extras})" if gradle_extras else ""
    work_q = ps_quote(work_dir)
    return (
        "$ProgressPreference='SilentlyContinue'\n"
        "$os=gcim Win32_OperatingSystem;$cpu=gcim Win32_Processor|select -f 1;$cd=gcim Win32_LogicalDisk -Filter \"DeviceID='C:'\"\n"
        "function _ev($k){@((gi \"env:$k\" -EA 0).Value,[Environment]::GetEnvironmentVariable($k,'User'),[Environment]::GetEnvironmentVariable($k,'Machine'))}\n"
        f"$c=(_ev OALGO_JDK25)+@($env:JAVA_HOME{jdk_extras})\n"
        "$a='C:\\Program Files\\Eclipse Adoptium';if(Test-Path $a){$c+=@(gci $a -Dir -Filter 'jdk-25*' -EA 0|sort Name -Desc|%{$_.FullName})}\n"
        "$jdk='';foreach($x in $c){if($x){$t=$x.TrimEnd('\\');if((Test-Path \"$t\\bin\\javac.exe\")-and((cmd /c \"`\"$t\\bin\\java.exe`\" -version 2>&1\")-join' ')-match'\"25\\.'){$jdk=$t;break}}}\n"
        "$jv=if($jdk){(cmd /c \"`\"$jdk\\bin\\java.exe`\" -version 2>&1\"|select -f 2)-join' | '}else{''}\n"
        "$jcv=if($jdk){(cmd /c \"`\"$jdk\\bin\\javac.exe`\" -version 2>&1\")-join' '}else{''}\n"
        "$gu=if($env:GRADLE_USER_HOME){$env:GRADLE_USER_HOME}else{\"$env:USERPROFILE\\.gradle\"}\n"
        f"$gc=(_ev GRADLE_HOME){gradle_suffix}\n"
        f"$dd=\"$gu\\wrapper\\dists\\gradle-{REQUIRED_GRADLE_VERSION}-bin\";if(Test-Path $dd){{$gb=gci $dd -Filter gradle.bat -Rec -Depth 4 -EA 0|select -f 1;if($gb){{$gc+=(Split-Path (Split-Path $gb.FullName))}}}}\n"
        "$gh='';foreach($g in $gc){if($g -and(Test-Path \"$($g.TrimEnd('\\'))\\bin\\gradle.bat\")){$gh=$g.TrimEnd('\\');break}}\n"
        "$pyv=(cmd /c \"py -3.14 --version 2>&1\")-join' '\n"
        "$pil=(cmd /c \"py -3.14 -c `\"import importlib.util as u;print(int(bool(u.find_spec('PIL'))),int(bool(u.find_spec('numpy'))))`\" 2>&1\")-join' '\n"
        "$gitv=(cmd /c \"git --version 2>&1\")-join' '\n"
        "$srv=(@(Get-NetTCPConnection -LocalPort 25565 -State Listen -EA 0).Count -gt 0)-or(@(gps -Name OalgoCraft.Server -EA 0).Count -gt 0)\n"
        f"[ordered]@{{host=$env:COMPUTERNAME;cpu=($cpu.Name -replace '\\s+',' ').Trim();cores=[int]$cpu.NumberOfLogicalProcessors;ram_tot=[math]::Round($os.TotalVisibleMemorySize/1MB,2);ram_free=[math]::Round($os.FreePhysicalMemory/1MB,2);c_free=if($cd){{[math]::Round($cd.FreeSpace/1GB,2)}}else{{0}};jdk25=$jdk;jv=$jv;jcv=$jcv;gh=$gh;gc_warm=(Test-Path \"$gu\\caches\\modules-2\");py314=$pyv.Trim();pil_np=$pil.Trim();gitv=$gitv.Trim();srv=$srv;work=(Test-Path {work_q})}}|ConvertTo-Json -Compress\n"
    )


def probe_host(spec: HostSpec, xmx_override: int | None = None) -> HostProbe:
    rc, out, err, elapsed = run_ps(spec, _build_probe_ps(spec.work_dir or DEFAULT_REMOTE_WORK), timeout=45)
    if rc != 0:
        return HostProbe(
            host=spec.name,
            reachable=False,
            elapsed_s=elapsed,
            error=(err or out or f"rc={rc}").strip()[:400],
        )
    try:
        data = _extract_json_object(out)
    except Exception as exc:
        return HostProbe(
            host=spec.name,
            reachable=False,
            elapsed_s=elapsed,
            error=f"Probe JSON parse error: {exc}",
        )
    ram_free = float(data.get("ram_free", 0.0))
    srv = bool(data.get("srv", False))
    xmx_gb, workers, allowed, reason = compute_safe_ram_allocation(
        spec, ram_free, srv, xmx_override=xmx_override
    )
    pil_parts = str(data.get("pil_np", "")).split()
    pil_ok = len(pil_parts) >= 1 and pil_parts[0] == "1"
    np_ok = len(pil_parts) >= 2 and pil_parts[1] == "1"
    jdk_home = str(data.get("jdk25", ""))
    gradle_home = str(data.get("gh", ""))
    if allowed and not jdk_home:
        allowed = False
        reason = "BLOCKED: JDK 25 not found"
    elif allowed and not gradle_home:
        allowed = False
        reason = f"BLOCKED: Gradle {REQUIRED_GRADLE_VERSION} not found"

    return HostProbe(
        host=spec.name,
        reachable=True,
        computer_name=str(data.get("host", "")),
        cpu_name=str(data.get("cpu", "")),
        logical_cores=int(data.get("cores", 0)),
        ram_total_gb=float(data.get("ram_tot", 0.0)),
        ram_free_gb=ram_free,
        c_free_gb=float(data.get("c_free", 0.0)),
        jdk25_home=jdk_home,
        jdk25_version=str(data.get("jv", "")),
        javac25_version=str(data.get("jcv", "")),
        gradle_home=gradle_home,
        gradle_cache_warm=bool(data.get("gc_warm", False)),
        python314_version=str(data.get("py314", "")),
        pillow_ok=pil_ok,
        numpy_ok=np_ok,
        git_version=str(data.get("gitv", "")),
        live_server_detected=srv,
        safe_xmx_gb=xmx_gb,
        safe_workers=workers,
        gradle_allowed=allowed,
        guard_reason=reason,
        work_dir_exists=bool(data.get("work", False)),
        elapsed_s=elapsed,
    )


def probe_cluster(specs: list[HostSpec], xmx_override: int | None = None) -> dict[str, HostProbe]:
    results: dict[str, HostProbe] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
        futs = {pool.submit(probe_host, spec, xmx_override): spec.name for spec in specs}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            results[name] = fut.result()
    return {s.name: results[s.name] for s in specs}


# ---------------------------------------------------------------------------
# Delta sync (local worktree + companion repo subtrees -> remote work directory)
# ---------------------------------------------------------------------------

def build_local_manifest(repo_root: Path = REPO_ROOT) -> dict[str, list[Any]]:
    """Return {repo_posix_rel_path: [sha256_hex, size_bytes]} for syncable subtrees."""
    manifest: dict[str, list[Any]] = {}
    for subtree in SYNC_REPO_SUBTREES:
        sub_path = repo_root / subtree
        if not sub_path.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(sub_path):
            dirnames[:] = sorted(d for d in dirnames if d not in SYNC_EXCLUDE_DIRS)
            base = Path(dirpath)
            for fname in sorted(filenames):
                fpath = base / fname
                if fpath.suffix.lower() in SYNC_EXCLUDE_EXTS:
                    continue
                rel = fpath.relative_to(repo_root).as_posix()
                data = fpath.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                manifest[rel] = [digest, len(data)]
    return manifest


def _normalize_remote_manifest(raw: dict[str, Any]) -> dict[str, list[Any]]:
    """Support v2 repo-relative manifests and seamlessly upgrade v1 mod-relative manifests."""
    if not raw:
        return {}
    if raw.get("version") == MANIFEST_VERSION and isinstance(raw.get("files"), dict):
        return raw["files"]
    # Legacy v1 manifest had keys relative to port/mods-src/latexcraft/
    upgraded: dict[str, list[Any]] = {}
    for k, v in raw.items():
        if isinstance(v, list):
            key = k if k.startswith("port/mods-src/latexcraft/") else f"port/mods-src/latexcraft/{k}"
            upgraded[key] = v
    return upgraded


def _fetch_remote_manifest(spec: HostSpec) -> tuple[dict[str, list[Any]], str]:
    work_dir = spec.work_dir or DEFAULT_REMOTE_WORK
    py_read = (
        "import json, os\n"
        f"p = os.path.join(r'{work_dir}', '{MANIFEST_FILENAME}')\n"
        "if os.path.isfile(p):\n"
        "    with open(p, 'r', encoding='utf-8') as f: print(f.read())\n"
        "else:\n"
        "    print('{}')\n"
    )
    rc, out, err, _ = run_remote_python(spec, py_read, timeout=30)
    if rc != 0:
        return {}, (err or out or f"rc={rc}").strip()
    try:
        return _normalize_remote_manifest(_extract_json_object(out)), ""
    except Exception as exc:
        return {}, f"Remote manifest parse failed: {exc}"


def sync_host(
    spec: HostSpec,
    local_manifest: dict[str, list[Any]],
    *,
    repo_root: Path = REPO_ROOT,
    dry_run: bool = False,
    force_full: bool = False,
) -> CommandResult:
    t0 = time.monotonic()
    if is_local_host(spec):
        return CommandResult(
            host=spec.name,
            action="sync",
            returncode=0,
            stdout=f"Local worktree already at {repo_root} ({len(local_manifest)} files).",
            stderr="",
            elapsed_s=round(time.monotonic() - t0, 3),
            metadata={"changed": 0, "deleted": 0, "bytes": 0, "local": True},
        )

    remote_manifest: dict[str, list[Any]] = {}
    if not force_full:
        remote_manifest, err = _fetch_remote_manifest(spec)
        if err:
            return CommandResult(
                host=spec.name,
                action="sync",
                returncode=1,
                stdout="",
                stderr=err,
                elapsed_s=round(time.monotonic() - t0, 3),
            )

    changed = [
        rel for rel, meta in local_manifest.items()
        if remote_manifest.get(rel) != meta
    ]
    deleted = [rel for rel in remote_manifest if rel not in local_manifest]
    changed_bytes = sum(int(local_manifest[rel][1]) for rel in changed)

    if dry_run:
        msg = (
            f"[dry-run] {spec.name}: delta={len(changed)} files "
            f"({changed_bytes / (1024 * 1024):.2f} MB), delete={len(deleted)}, "
            f"unchanged={len(local_manifest) - len(changed)}"
        )
        return CommandResult(
            host=spec.name,
            action="sync",
            returncode=0,
            stdout=msg,
            stderr="",
            elapsed_s=round(time.monotonic() - t0, 3),
            metadata={
                "changed": len(changed),
                "deleted": len(deleted),
                "bytes": changed_bytes,
                "dry_run": True,
            },
        )

    if not changed and not deleted:
        return CommandResult(
            host=spec.name,
            action="sync",
            returncode=0,
            stdout=f"{spec.name}: already up-to-date ({len(local_manifest)} files, 0 delta).",
            stderr="",
            elapsed_s=round(time.monotonic() - t0, 3),
            metadata={"changed": 0, "deleted": 0, "bytes": 0},
        )

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=3) as tar:
        for rel in changed:
            tar.add(repo_root / rel, arcname=rel, recursive=False)
        meta_bytes = json.dumps(
            {
                "deleted": deleted,
                "manifest": {"version": MANIFEST_VERSION, "files": local_manifest},
            },
            separators=(",", ":"),
        ).encode("utf-8")
        info = tarfile.TarInfo(name="__lc_sync_meta__.json")
        info.size = len(meta_bytes)
        tar.addfile(info, io.BytesIO(meta_bytes))
    payload = buf.getvalue()

    work_dir = spec.work_dir or DEFAULT_REMOTE_WORK
    py_recv = (
        "import io, json, os, sys, tarfile\n"
        f"work = r'{work_dir}'\n"
        "os.makedirs(work, exist_ok=True)\n"
        "raw = sys.stdin.buffer.read()\n"
        "meta = None\n"
        "extracted = 0\n"
        "with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:\n"
        "    for m in tf.getmembers():\n"
        "        if m.name == '__lc_sync_meta__.json':\n"
        "            f = tf.extractfile(m)\n"
        "            meta = json.loads(f.read().decode('utf-8'))\n"
        "            continue\n"
        "        norm = os.path.normpath(m.name).lstrip('\\\\/')\n"
        "        if norm.startswith('..') or os.path.isabs(norm): continue\n"
        "        out_path = os.path.join(work, norm)\n"
        "        os.makedirs(os.path.dirname(out_path), exist_ok=True)\n"
        "        src = tf.extractfile(m)\n"
        "        if src is not None:\n"
        "            with open(out_path, 'wb') as out_f:\n"
        "                out_f.write(src.read())\n"
        "            extracted += 1\n"
        "deleted_count = 0\n"
        "if meta:\n"
        "    for rel in meta.get('deleted', []):\n"
        "        norm = os.path.normpath(rel).lstrip('\\\\/')\n"
        "        if norm.startswith('..') or os.path.isabs(norm): continue\n"
        "        p = os.path.join(work, norm)\n"
        "        if os.path.isfile(p):\n"
        "            os.remove(p)\n"
        "            deleted_count += 1\n"
        f"    mp = os.path.join(work, '{MANIFEST_FILENAME}')\n"
        "    tmp = mp + '.tmp'\n"
        "    with open(tmp, 'w', encoding='utf-8') as mf:\n"
        "        json.dump(meta['manifest'], mf, separators=(',', ':'))\n"
        "    os.replace(tmp, mp)\n"
        "print(json.dumps({'extracted': extracted, 'deleted': deleted_count, 'dst': work}))\n"
    )
    rc, out, err, _ = run_remote_python(spec, py_recv, timeout=300, input_bytes=payload)
    elapsed = round(time.monotonic() - t0, 3)
    summary = (
        f"{spec.name}: synced {len(changed)} files "
        f"({len(payload) / (1024 * 1024):.2f} MB gz / {changed_bytes / (1024 * 1024):.2f} MB raw), "
        f"deleted {len(deleted)} in {elapsed}s"
    )
    return CommandResult(
        host=spec.name,
        action="sync",
        returncode=rc,
        stdout=summary + (f"\n{out.strip()}" if out.strip() else ""),
        stderr=err.strip(),
        elapsed_s=elapsed,
        metadata={
            "changed": len(changed),
            "deleted": len(deleted),
            "raw_bytes": changed_bytes,
            "gz_bytes": len(payload),
        },
    )


def sync_cluster(
    specs: list[HostSpec],
    *,
    repo_root: Path = REPO_ROOT,
    dry_run: bool = False,
    force_full: bool = False,
) -> dict[str, CommandResult]:
    manifest = build_local_manifest(repo_root)
    results: dict[str, CommandResult] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
        futs = {
            pool.submit(sync_host, s, manifest, repo_root=repo_root, dry_run=dry_run, force_full=force_full): s.name
            for s in specs
        }
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            results[name] = fut.result()
    return {s.name: results[s.name] for s in specs}


# ---------------------------------------------------------------------------
# Distributed Gradle execution
# ---------------------------------------------------------------------------

def _write_log(log_dir: Path, host: str, action: str, stdout: str, stderr: str) -> str:
    log_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_action = "".join(c if c.isalnum() or c in "-_" else "_" for c in action)[:40]
    path = log_dir / f"{ts}_{host}_{safe_action}.log"
    body = f"=== STDOUT ===\n{stdout}\n\n=== STDERR ===\n{stderr}\n"
    path.write_text(body, encoding="utf-8", errors="replace")
    return str(path)


def run_gradle_on_host(
    spec: HostSpec,
    probe: HostProbe,
    tasks: list[str],
    *,
    dry_run: bool = False,
    timeout: int = 1200,
    log_dir: Path,
) -> CommandResult:
    if not probe.reachable:
        return CommandResult(
            host=spec.name,
            action="gradle:" + "+".join(tasks),
            returncode=2,
            stdout="",
            stderr=f"Unreachable: {probe.error}",
            elapsed_s=0.0,
        )
    if not probe.gradle_allowed:
        return CommandResult(
            host=spec.name,
            action="gradle:" + "+".join(tasks),
            returncode=0 if spec.live_server_guard else 3,
            stdout="",
            stderr=probe.guard_reason,
            elapsed_s=0.0,
            skipped=True,
            skip_reason=probe.guard_reason,
        )

    mod_dir = str(MOD_ROOT) if is_local_host(spec) else os.path.join(spec.work_dir or DEFAULT_REMOTE_WORK, REMOTE_MOD_REL)
    jvm_arg = f"-Xmx{probe.safe_xmx_gb}G -XX:AOTMode=off"
    task_str = " ".join(tasks)
    gradle_cmd_preview = (
        f'gw.cmd {task_str} --no-daemon --max-workers={probe.safe_workers} '
        f'"-Dorg.gradle.jvmargs={jvm_arg}"'
    )

    if dry_run:
        ps_dry = (
            "$ProgressPreference='SilentlyContinue'\n"
            f"$env:OALGO_JDK25='{probe.jdk25_home}'\n"
            f"$env:JAVA_HOME='{probe.jdk25_home}'\n"
            f"$env:GRADLE_HOME='{probe.gradle_home}'\n"
            f"$jOk=Test-Path '{probe.jdk25_home}\\bin\\javac.exe'\n"
            f"$gOk=Test-Path '{probe.gradle_home}\\bin\\gradle.bat'\n"
            f"$dOk=Test-Path '{mod_dir}'\n"
            f"[ordered]@{{host=$env:COMPUTERNAME;javac=$jOk;gradle=$gOk;mod_dir=$dOk;xmx='{probe.safe_xmx_gb}G';workers={probe.safe_workers}}}|ConvertTo-Json -Compress\n"
        )
        rc, out, err, elapsed = run_ps(spec, ps_dry, timeout=30)
        msg = f"[dry-run] {spec.name}: {gradle_cmd_preview}\n{out.strip()}"
        lp = _write_log(log_dir, spec.name, "gradle_dryrun", msg, err)
        return CommandResult(
            host=spec.name,
            action="gradle:" + "+".join(tasks),
            returncode=rc,
            stdout=msg,
            stderr=err.strip(),
            elapsed_s=elapsed,
            log_path=lp,
            metadata={"xmx_gb": probe.safe_xmx_gb, "workers": probe.safe_workers, "dry_run": True},
        )

    ps_run = (
        "$ProgressPreference='SilentlyContinue'\n"
        f"$env:OALGO_JDK25='{probe.jdk25_home}'\n"
        f"$env:JAVA_HOME='{probe.jdk25_home}'\n"
        f"$env:GRADLE_HOME='{probe.gradle_home}'\n"
        f"$env:PATH='{probe.jdk25_home}\\bin;{probe.gradle_home}\\bin;' + $env:PATH\n"
        f"Set-Location -LiteralPath '{mod_dir}'\n"
        f"cmd /c 'gw.cmd {task_str} --no-daemon --max-workers={probe.safe_workers} \"-Dorg.gradle.jvmargs={jvm_arg}\"'\n"
        "exit $LASTEXITCODE\n"
    )
    rc, out, err, elapsed = run_ps(spec, ps_run, timeout=timeout)
    lp = _write_log(log_dir, spec.name, "gradle_" + "_".join(tasks), out, err)
    return CommandResult(
        host=spec.name,
        action="gradle:" + "+".join(tasks),
        returncode=rc,
        stdout=out,
        stderr=err,
        elapsed_s=elapsed,
        log_path=lp,
        metadata={
            "xmx_gb": probe.safe_xmx_gb,
            "workers": probe.safe_workers,
            "mod_dir": mod_dir,
            "cache_warm": probe.gradle_cache_warm,
        },
    )


# ---------------------------------------------------------------------------
# Parallel sharded asset & texture checks across all 4 PCs
# ---------------------------------------------------------------------------

def _collect_asset_files(mod_root: Path, mode: str) -> list[str]:
    res_root = mod_root / "src" / "main" / "resources"
    if not res_root.is_dir():
        return []
    wanted: list[str] = []
    if mode == "textures":
        tex_root = res_root / "assets" / "latexcraft" / "textures"
        if tex_root.is_dir():
            for p in sorted(tex_root.rglob("*.png")):
                wanted.append(p.relative_to(mod_root).as_posix())
    elif mode == "json":
        for p in sorted(res_root.rglob("*.json")):
            wanted.append(p.relative_to(mod_root).as_posix())
        frag_root = mod_root / "tools" / "v3_fragments"
        if frag_root.is_dir():
            for p in sorted(frag_root.rglob("*.json")):
                wanted.append(p.relative_to(mod_root).as_posix())
    else:  # assets
        exts = {".png", ".json", ".mcmeta", ".ogg", ".nbt", ".fbx"}
        for p in sorted(res_root.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                wanted.append(p.relative_to(mod_root).as_posix())
    return wanted


def _shard_items(items: list[str], specs: list[HostSpec]) -> dict[str, list[str]]:
    """Weighted round-robin sharding across available hosts."""
    shards: dict[str, list[str]] = {s.name: [] for s in specs}
    if not specs or not items:
        return shards
    ring: list[str] = []
    for s in specs:
        ring.extend([s.name] * max(1, s.check_weight))
    for idx, item in enumerate(items):
        shards[ring[idx % len(ring)]].append(item)
    return shards


_REMOTE_ASSET_CHECK_SCRIPT = r"""
import gzip, json, os, struct, sys, zlib

cfg = json.loads(sys.stdin.buffer.read().decode('utf-8'))
mod_root = cfg['mod_root']
mode = cfg['mode']
files = cfg['files']
errors = []
checked = 0
counts = {}

has_pil = False
if mode == 'textures':
    try:
        from PIL import Image
        has_pil = True
    except Exception:
        has_pil = False

def check_png(path):
    with open(path, 'rb') as fh:
        data = fh.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        return 'bad PNG signature'
    pos, idat, chunks = 8, bytearray(), set()
    w = h = 0
    total = len(data)
    while pos < total:
        if pos + 8 > total:
            return 'truncated chunk header'
        length, kind = struct.unpack_from('>I4s', data, pos)
        end = pos + 8 + length
        if end + 4 > total:
            return 'truncated chunk body'
        body = data[pos + 8:end]
        crc = struct.unpack_from('>I', data, end)[0]
        if zlib.crc32(body, zlib.crc32(kind)) != crc:
            return 'bad PNG CRC'
        chunks.add(kind)
        if kind == b'IHDR' and len(body) >= 8:
            w, h = struct.unpack_from('>II', body, 0)
        elif kind == b'IDAT':
            idat.extend(body)
        pos = end + 4
        if kind == b'IEND':
            break
    if not ({b'IHDR', b'IDAT', b'IEND'} <= chunks):
        return 'missing required PNG chunks'
    zlib.decompress(idat)
    if w <= 0 or h <= 0:
        return f'invalid dimensions {w}x{h}'
    if mode == 'textures' and has_pil:
        with Image.open(path) as im:
            im.load()
            if im.width != w or im.height != h:
                return 'PIL size mismatch'
    return None

for rel in files:
    full = os.path.join(mod_root, os.path.normpath(rel))
    ext = os.path.splitext(rel)[1].lower()
    counts[ext] = counts.get(ext, 0) + 1
    if not os.path.isfile(full):
        errors.append(f'{rel}: missing file')
        continue
    checked += 1
    try:
        if ext == '.png':
            err = check_png(full)
            if err:
                errors.append(f'{rel}: {err}')
        elif ext in ('.json', '.mcmeta'):
            with open(full, 'r', encoding='utf-8-sig') as fh:
                json.load(fh)
        elif ext == '.ogg':
            with open(full, 'rb') as fh:
                if fh.read(4) != b'OggS':
                    errors.append(f'{rel}: bad OggS header')
        elif ext == '.nbt':
            with open(full, 'rb') as fh:
                raw = fh.read()
            raw = gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw
            if len(raw) < 4 or raw[0] != 0x0A or raw[-1] != 0x00:
                errors.append(f'{rel}: invalid NBT compound')
        elif ext == '.fbx':
            with open(full, 'rb') as fh:
                head = fh.read(27)
            if len(head) < 27 or head[:23] != b'Kaydara FBX Binary  \x00\x1a\x00':
                errors.append(f'{rel}: invalid Kaydara FBX header')
    except Exception as exc:
        errors.append(f'{rel}: {exc}')

print(json.dumps({
    'host': os.environ.get('COMPUTERNAME', ''),
    'checked': checked,
    'counts': counts,
    'error_count': len(errors),
    'errors': errors[:50],
}))
"""


def run_parallel_check(
    specs: list[HostSpec],
    *,
    mode: str = "assets",
    dry_run: bool = False,
    no_sync: bool = False,
    log_dir: Path,
) -> list[CommandResult]:
    files = _collect_asset_files(MOD_ROOT, mode)
    shards = _shard_items(files, specs)

    if dry_run:
        results: list[CommandResult] = []
        for s in specs:
            shard_files = shards.get(s.name, [])
            results.append(
                CommandResult(
                    host=s.name,
                    action=f"check:{mode}",
                    returncode=0,
                    stdout=f"[dry-run] {s.name}: assigned {len(shard_files)}/{len(files)} files (weight={s.check_weight})",
                    stderr="",
                    elapsed_s=0.0,
                    metadata={"assigned": len(shard_files), "total": len(files), "dry_run": True},
                )
            )
        return results

    if not no_sync:
        remote_specs = [s for s in specs if not is_local_host(s)]
        if remote_specs:
            sync_res = sync_cluster(remote_specs)
            failed_sync = [r for r in sync_res.values() if r.returncode != 0]
            if failed_sync:
                return failed_sync

    def _run_shard(spec: HostSpec) -> CommandResult:
        shard_files = shards.get(spec.name, [])
        mod_dir = str(MOD_ROOT) if is_local_host(spec) else os.path.join(spec.work_dir or DEFAULT_REMOTE_WORK, REMOTE_MOD_REL)
        payload = json.dumps({"mod_root": mod_dir, "mode": mode, "files": shard_files}).encode("utf-8")
        rc, out, err, elapsed = run_remote_python(
            spec, _REMOTE_ASSET_CHECK_SCRIPT, timeout=300, input_bytes=payload
        )
        meta: dict[str, Any] = {"assigned": len(shard_files)}
        if rc == 0:
            try:
                parsed = _extract_json_object(out)
                meta.update(parsed)
                if int(parsed.get("error_count", 0)) > 0:
                    rc = 1
            except Exception as exc:
                err = (err + f"\nJSON parse error: {exc}").strip()
                rc = 1
        lp = _write_log(log_dir, spec.name, f"check_{mode}", out, err)
        return CommandResult(
            host=spec.name,
            action=f"check:{mode}",
            returncode=rc,
            stdout=out.strip(),
            stderr=err.strip(),
            elapsed_s=elapsed,
            log_path=lp,
            metadata=meta,
        )

    out_map: dict[str, CommandResult] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
        futs = {pool.submit(_run_shard, s): s.name for s in specs}
        for fut in concurrent.futures.as_completed(futs):
            out_map[futs[fut]] = fut.result()
    return [out_map[s.name] for s in specs]


# ---------------------------------------------------------------------------
# Distributed pipeline & smoke test
# ---------------------------------------------------------------------------

def run_pipeline(
    specs: list[HostSpec],
    *,
    dry_run: bool = False,
    no_sync: bool = False,
    xmx_override: int | None = None,
    log_dir: Path,
) -> list[CommandResult]:
    """Role-driven fan-out pipeline: primary=compileJava+jar, secondary=test, remaining=sharded asset QA."""
    probes = probe_cluster(specs, xmx_override=xmx_override)
    if not dry_run and not no_sync:
        remote_specs = [s for s in specs if not is_local_host(s) and probes[s.name].reachable]
        if remote_specs:
            sync_res = sync_cluster(remote_specs)
            bad = [r for r in sync_res.values() if r.returncode != 0]
            if bad:
                return bad

    primary = next((s for s in specs if s.role == "primary-heavy-build"), None)
    secondary = next((s for s in specs if s.role == "secondary-build-test"), None)
    assigned = {s.name for s in (primary, secondary) if s is not None}
    qa_hosts = [s for s in specs if s.name not in assigned and probes[s.name].reachable]
    results: list[CommandResult] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
        futs: list[concurrent.futures.Future[Any]] = []
        if primary is not None:
            futs.append(
                pool.submit(
                    run_gradle_on_host,
                    primary,
                    probes[primary.name],
                    ["compileJava", "jar"],
                    dry_run=dry_run,
                    log_dir=log_dir,
                )
            )
        if secondary is not None:
            futs.append(
                pool.submit(
                    run_gradle_on_host,
                    secondary,
                    probes[secondary.name],
                    ["test"],
                    dry_run=dry_run,
                    log_dir=log_dir,
                )
            )
        if qa_hosts:
            futs.append(
                pool.submit(
                    run_parallel_check,
                    qa_hosts,
                    mode="assets",
                    dry_run=dry_run,
                    no_sync=True,
                    log_dir=log_dir,
                )
            )
        for fut in concurrent.futures.as_completed(futs):
            val = fut.result()
            if isinstance(val, list):
                results.extend(val)
            else:
                results.append(val)
    order = {name: i for i, name in enumerate(DEFAULT_HOST_ORDER)}
    results.sort(key=lambda r: order.get(r.host, 99))
    return results


def run_smoke(specs: list[HostSpec], log_dir: Path, as_json: bool = False) -> int:
    """Fast dry-run smoke test proving all 4 hosts respond cleanly across all subsystems."""
    t0 = time.monotonic()
    probes = probe_cluster(specs)
    remote_specs = [s for s in specs if not is_local_host(s)]
    sync_dry = sync_cluster(remote_specs, dry_run=True) if remote_specs else {}

    gradle_dry: dict[str, CommandResult] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
        futs = {
            pool.submit(
                run_gradle_on_host,
                s,
                probes[s.name],
                ["compileJava", "test", "jar"],
                dry_run=True,
                log_dir=log_dir,
            ): s.name
            for s in specs
        }
        for fut in concurrent.futures.as_completed(futs):
            gradle_dry[futs[fut]] = fut.result()

    # Parallel 4-PC Python + Pillow + cp850 echo roundtrip
    py_ping = (
        "import json, os, platform, sys\n"
        "import PIL, numpy\n"
        "print(json.dumps({'host': os.environ.get('COMPUTERNAME',''), 'py': platform.python_version(), "
        "'pil': PIL.__version__, 'np': numpy.__version__}))\n"
    )
    ping_res: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
        futs = {pool.submit(run_remote_python, s, py_ping, timeout=30): s.name for s in specs}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            rc, out, err, el = fut.result()
            ping_res[name] = {
                "rc": rc,
                "elapsed_s": el,
                "out": out.strip(),
                "err": err.strip(),
            }

    check_dry = run_parallel_check(specs, mode="assets", dry_run=True, log_dir=log_dir)
    elapsed_total = round(time.monotonic() - t0, 3)

    all_ok = True
    for s in specs:
        p = probes[s.name]
        gd = gradle_dry[s.name]
        pr = ping_res[s.name]
        sd = sync_dry.get(s.name)
        host_ok = (
            p.reachable
            and bool(p.jdk25_home)
            and bool(p.gradle_home)
            and p.pillow_ok
            and p.numpy_ok
            and pr["rc"] == 0
            and (gd.returncode == 0 or gd.skipped)
            and (sd is None or sd.returncode == 0)
        )
        if not host_ok:
            all_ok = False

    summary = {
        "ok": all_ok,
        "elapsed_s": elapsed_total,
        "probes": {k: asdict(v) for k, v in probes.items()},
        "sync_dry_run": {k: asdict(v) for k, v in sync_dry.items()},
        "gradle_dry_run": {k: asdict(v) for k, v in gradle_dry.items()},
        "python_roundtrip": ping_res,
        "check_dry_run": [asdict(r) for r in check_dry],
    }

    if as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"=== LatexCraft 4-PC Cluster Smoke Test ({elapsed_total}s) ===")
        print(
            f"{'HOST':<10} {'CORES':>5} {'RAM(Free/Tot)':>15} {'JDK25':<10} "
            f"{'GRADLE':<7} {'PY3.14+PIL':<10} {'SAFE_XMX':<9} {'GUARD/STATUS'}"
        )
        print("-" * 102)
        for s in specs:
            p = probes[s.name]
            jdk_lbl = "25.0.5.1" if "25." in p.javac25_version else ("OK" if p.jdk25_home else "MISSING")
            gr_lbl = REQUIRED_GRADLE_VERSION if p.gradle_home else "MISSING"
            py_lbl = "OK" if (p.pillow_ok and p.numpy_ok and "3.14" in p.python314_version) else "WARN"
            xmx_lbl = f"-Xmx{p.safe_xmx_gb}G" if p.gradle_allowed else "SKIP"
            ram_str = f"{p.ram_free_gb:.1f}/{p.ram_total_gb:.1f}GB"
            print(
                f"{s.name:<10} {p.logical_cores:>5} {ram_str:>15} {jdk_lbl:<10} "
                f"{gr_lbl:<7} {py_lbl:<10} {xmx_lbl:<9} {p.guard_reason if p.reachable else p.error}"
            )
        print("\n--- Dry-Run Sync Delta ---")
        for name, res in sync_dry.items():
            print(f"  {res.stdout}")
        print("\n--- Dry-Run Gradle Dispatch ---")
        for s in specs:
            gd = gradle_dry[s.name]
            first_line = (gd.stdout.splitlines()[0] if gd.stdout else gd.skip_reason)
            print(f"  {s.name}: rc={gd.returncode} | {first_line}")
        print("\n--- Parallel 4-PC Asset Check Shard Plan ---")
        for cr in check_dry:
            print(f"  {cr.stdout}")
        print("\n--- Parallel 4-PC Python+Pillow Roundtrip ---")
        for s in specs:
            pr = ping_res[s.name]
            print(f"  {s.name}: rc={pr['rc']} ({pr['elapsed_s']}s) {pr['out']}")
        print(f"\nSMOKE RESULT: {'PASS (4/4 hosts ready)' if all_ok else 'FAIL'}")

    return 0 if all_ok else 1


def _print_probe_table(probes: dict[str, HostProbe]) -> None:
    print(
        f"{'HOST':<10} {'OK':<4} {'CORES':>5} {'FREE/TOT RAM':>14} {'C:FREE':>8} "
        f"{'JDK25':<10} {'CACHE':<6} {'SAFE_XMX':<8} {'STATUS'}"
    )
    print("-" * 105)
    for name, p in probes.items():
        ok = "YES" if p.reachable else "NO"
        ram = f"{p.ram_free_gb:.1f}/{p.ram_total_gb:.1f}G"
        cfree = f"{p.c_free_gb:.1f}G"
        jdk = p.javac25_version.replace("javac ", "") if p.javac25_version else "MISSING"
        cache = "WARM" if p.gradle_cache_warm else "COLD"
        xmx = f"-Xmx{p.safe_xmx_gb}G" if p.gradle_allowed else "SKIP"
        status = p.guard_reason if p.reachable else p.error
        print(f"{name:<10} {ok:<4} {p.logical_cores:>5} {ram:>14} {cfree:>8} {jdk:<10} {cache:<6} {xmx:<8} {status}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Distributed multi-host cluster dispatcher for LatexCraft (configured via LC_CLUSTER_CONFIG or tools/.cluster_hosts.local.json)."
    )
    ap.add_argument(
        "--log-dir",
        default=str(MOD_ROOT / "build" / "cluster_logs"),
        help="Directory for per-host execution logs.",
    )
    sub = ap.add_subparsers(dest="subcmd", required=True)

    p_probe = sub.add_parser("probe", help="Probe CPU, RAM, JDK 25, Gradle 9.9.4, Python, Git on all hosts.")
    p_probe.add_argument("--hosts", default="all")
    p_probe.add_argument("--xmx", type=int, default=None)
    p_probe.add_argument("--json", action="store_true")

    p_smoke = sub.add_parser("smoke", help="Fast dry-run smoke test proving all configured hosts respond cleanly.")
    p_smoke.add_argument("--hosts", default="all")
    p_smoke.add_argument("--json", action="store_true")

    p_sync = sub.add_parser("sync", help="Delta-sync worktree to remote hosts.")
    p_sync.add_argument("--hosts", default="all")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--full", action="store_true")
    p_sync.add_argument("--json", action="store_true")

    p_gradle = sub.add_parser("gradle", help="Run ./gw.cmd tasks across selected hosts in parallel.")
    p_gradle.add_argument("tasks", nargs="+", help="Gradle tasks (e.g. compileJava test jar).")
    p_gradle.add_argument("--tests", action="append", default=[], help="Optional --tests filter(s) forwarded to Gradle.")
    p_gradle.add_argument("--hosts", default="all")
    p_gradle.add_argument("--no-sync", action="store_true")
    p_gradle.add_argument("--dry-run", action="store_true")
    p_gradle.add_argument("--xmx", type=int, default=None)
    p_gradle.add_argument("--timeout", type=int, default=1200)
    p_gradle.add_argument("--json", action="store_true")

    p_check = sub.add_parser("check", help="Run parallel sharded asset/texture/JSON checks across hosts.")
    p_check.add_argument("--mode", choices=("assets", "textures", "json"), default="assets")
    p_check.add_argument("--hosts", default="all")
    p_check.add_argument("--no-sync", action="store_true")
    p_check.add_argument("--dry-run", action="store_true")
    p_check.add_argument("--json", action="store_true")

    p_pipe = sub.add_parser("pipeline", help="Role fan-out: primary=compileJava+jar, secondary=test, remaining=asset QA.")
    p_pipe.add_argument("--hosts", default="all")
    p_pipe.add_argument("--no-sync", action="store_true")
    p_pipe.add_argument("--dry-run", action="store_true")
    p_pipe.add_argument("--xmx", type=int, default=None)
    p_pipe.add_argument("--json", action="store_true")

    p_exec = sub.add_parser("exec", help="Execute a PowerShell command safely via -EncodedCommand across hosts.")
    p_exec.add_argument("--cmd", dest="ps_cmd", required=True, help="PowerShell command string.")
    p_exec.add_argument("--hosts", default="all")
    p_exec.add_argument("--timeout", type=int, default=120)
    p_exec.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    log_dir = Path(args.log_dir)

    if args.subcmd == "probe":
        specs = parse_hosts(args.hosts)
        probes = probe_cluster(specs, xmx_override=args.xmx)
        if args.json:
            print(json.dumps({k: asdict(v) for k, v in probes.items()}, indent=2))
        else:
            _print_probe_table(probes)
        return 0 if all(p.reachable for p in probes.values()) else 1

    if args.subcmd == "smoke":
        specs = parse_hosts(args.hosts)
        return run_smoke(specs, log_dir=log_dir, as_json=args.json)

    if args.subcmd == "sync":
        specs = parse_hosts(args.hosts, remote_only=True)
        res_map = sync_cluster(specs, dry_run=args.dry_run, force_full=args.full)
        if args.json:
            print(json.dumps({k: asdict(v) for k, v in res_map.items()}, indent=2))
        else:
            for name, r in res_map.items():
                print(f"[{name}] rc={r.returncode} ({r.elapsed_s}s) {r.stdout}")
                if r.stderr:
                    print(f"  stderr: {r.stderr[:400]}")
        return 0 if all(r.returncode == 0 for r in res_map.values()) else 1

    if args.subcmd == "gradle":
        specs = parse_hosts(args.hosts)
        probes = probe_cluster(specs, xmx_override=args.xmx)
        if not args.dry_run and not args.no_sync:
            remote_ready = [s for s in specs if not is_local_host(s) and probes[s.name].gradle_allowed]
            if remote_ready:
                sres = sync_cluster(remote_ready)
                bad = [r for r in sres.values() if r.returncode != 0]
                if bad:
                    for b in bad:
                        print(f"[sync FAIL {b.host}] {b.stderr}", file=sys.stderr)
                    return 1
        gradle_tasks = list(args.tasks)
        for filt in args.tests:
            gradle_tasks.extend(["--tests", filt])
        results: list[CommandResult] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
            futs = [
                pool.submit(
                    run_gradle_on_host,
                    s,
                    probes[s.name],
                    gradle_tasks,
                    dry_run=args.dry_run,
                    timeout=args.timeout,
                    log_dir=log_dir,
                )
                for s in specs
            ]
            for fut in concurrent.futures.as_completed(futs):
                results.append(fut.result())
        order = {name: i for i, name in enumerate(DEFAULT_HOST_ORDER)}
        results.sort(key=lambda r: order.get(r.host, 99))
        if args.json:
            print(json.dumps([asdict(r) for r in results], indent=2))
        else:
            for r in results:
                status = f"SKIP ({r.skip_reason})" if r.skipped else f"rc={r.returncode}"
                print(f"[{r.host}] {r.action} -> {status} ({r.elapsed_s}s) log={r.log_path}")
                if r.returncode != 0 and r.stderr:
                    print(f"  stderr tail: {r.stderr[-400:]}")
        return 0 if all(r.returncode == 0 or r.skipped for r in results) else 1

    if args.subcmd == "check":
        specs = parse_hosts(args.hosts)
        results = run_parallel_check(
            specs, mode=args.mode, dry_run=args.dry_run, no_sync=args.no_sync, log_dir=log_dir
        )
        if args.json:
            print(json.dumps([asdict(r) for r in results], indent=2))
        else:
            total_checked = 0
            total_errors = 0
            for r in results:
                meta = r.metadata or {}
                chk = int(meta.get("checked", meta.get("assigned", 0)))
                errs = int(meta.get("error_count", 0))
                total_checked += chk
                total_errors += errs
                print(
                    f"[{r.host}] {r.action} rc={r.returncode} ({r.elapsed_s}s) "
                    f"checked={chk} errors={errs} log={r.log_path}"
                )
                for e in meta.get("errors", [])[:10]:
                    print(f"  ERR: {e}")
            print(f"TOTAL: checked={total_checked}, errors={total_errors}")
        return 0 if all(r.returncode == 0 for r in results) else 1

    if args.subcmd == "pipeline":
        specs = parse_hosts(args.hosts)
        results = run_pipeline(
            specs, dry_run=args.dry_run, no_sync=args.no_sync, xmx_override=args.xmx, log_dir=log_dir
        )
        if args.json:
            print(json.dumps([asdict(r) for r in results], indent=2))
        else:
            for r in results:
                status = f"SKIP ({r.skip_reason})" if r.skipped else f"rc={r.returncode}"
                print(f"[{r.host}] {r.action:<22} {status:<14} ({r.elapsed_s}s) log={r.log_path}")
        return 0 if all(r.returncode == 0 or r.skipped for r in results) else 1

    if args.subcmd == "exec":
        specs = parse_hosts(args.hosts)
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(specs))) as pool:
            futs = {pool.submit(run_ps, s, args.ps_cmd, timeout=args.timeout): s for s in specs}
            for fut in concurrent.futures.as_completed(futs):
                s = futs[fut]
                rc, out, err, el = fut.result()
                lp = _write_log(log_dir, s.name, "exec", out, err)
                results.append(CommandResult(s.name, "exec", rc, out.strip(), err.strip(), el, lp))
        order = {name: i for i, name in enumerate(DEFAULT_HOST_ORDER)}
        results.sort(key=lambda r: order.get(r.host, 99))
        if args.json:
            print(json.dumps([asdict(r) for r in results], indent=2))
        else:
            for r in results:
                print(f"=== {r.host} (rc={r.returncode}, {r.elapsed_s}s) ===")
                if r.stdout:
                    print(r.stdout)
                if r.stderr:
                    print("STDERR:", r.stderr[:400])
        return 0 if all(r.returncode == 0 for r in results) else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
