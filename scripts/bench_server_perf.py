#!/usr/bin/env python3
"""Automated dedicated-server benchmark and GC/TPS profiling harness (MC 26.4 / JDK 25 ready).

Measures on a NeoForge 26.4 dedicated server without mutating server.properties, config/, mods/, or user_jvm_args.txt:
  - Boot time (wall-clock from launch to "Done (...)!" + world-load time reported by DedicatedServer)
  - All-dimension TPS / MSPT (e.g. 42 dimensions via a single /neoforge tps command, dot & comma locales)
  - /reload latency (wall-clock until reload completion + server-thread echo barrier + KubeJS sub-phase breakdown)
  - save-all and save-all flush latency (+ Sable sub-level save count and "Can't keep up!" catch-up warnings)
  - gc.log pause statistics (collector detection, G1GC STW pauses & JDK 25 Generational ZGC stalls/pauses:
    count, total_ms, min, mean, p50, p95, p99, max, breakdown by pause type, heap committed/used peak & end)
  - Process memory (RSS working set + optional jcmd GC.heap_info) and log ERROR / FATAL / WARN counts

Subcommands:
  run (default)  Launch dedicated server headless, run benchmarks over stdin, write JSON report.
  parse-gc       Analyze an existing gc.log (and optional rotated gc.log.* files) offline.
  compare        Print a before/after delta table comparing two benchmark JSON reports.
  self-test      Run built-in stdlib unit tests for all parsers and delta calculations.

Examples:
  python scripts/bench_server_perf.py run --server-dir /path/to/server --label baseline --out before.json
  python scripts/bench_server_perf.py run --server-dir /path/to/server --label after --out after.json
  python scripts/bench_server_perf.py compare before.json after.json --format markdown
  python scripts/bench_server_perf.py parse-gc gc.log --include-rotated
  python scripts/bench_server_perf.py self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Default QA server directory (override via OALGO_BENCH_SERVER_DIR or --server-dir; falls back to repo-local _server/).
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SERVER_DIR = (
    Path(os.environ["OALGO_BENCH_SERVER_DIR"])
    if os.environ.get("OALGO_BENCH_SERVER_DIR")
    else ROOT / "_server"
)
DEFAULT_GC_LOG_OPTS = "time,uptime,level,tags:filecount=5,filesize=10M"

# Regexes tuned against live NeoForge 26.4 / Temurin 25 logs (English dot and European comma locales).
RE_DONE = re.compile(r"Done \(([\d.,]+)s\)! For help")
RE_TPS_LINE = re.compile(
    r"^(.+?):\s*([\d.,]+)\s*TPS\s*\(([\d.,]+)\s*ms/tick\)\s*$"
)
RE_RELOAD_START = re.compile(r"System chat:\s*Reloading!")
RE_RELOAD_COMPLETE = re.compile(
    r"Server resource reload complete!|Reloaded with no KubeJS errors!|! KubeJS errors found \[(\d+)\]!"
)
RE_KUBEJS_SCRIPTS = re.compile(r"Loaded (\d+)/(\d+) KubeJS server scripts in ([\d.,]+)\s*s")
RE_KUBEJS_EVENTS = re.compile(r"Posted recipe events in ([\d.,]+)\s*s")
RE_KUBEJS_RECIPES_LOADED = re.compile(r"\[KubeJS Server/\]: Loaded (\d+)\s+recipes\b")
RE_KUBEJS_RECIPES_TOTAL = re.compile(
    r"Added (\d+) recipes, removed (\d+) recipes, modified (\d+) recipes, with (\d+) failed recipes taking ([\d.,]+)\s*s"
)
RE_KUBEJS_ERRORS = re.compile(r"! KubeJS errors found \[(\d+)\]!")
RE_IE_ARC_MS = re.compile(r"Finished recipe profiler for Arc Recycling, took ([\d.,]+)\s*milliseconds")
RE_SAVE_START = re.compile(r"Saving the game")
RE_SAVE_DONE = re.compile(r"Saved the game")
RE_SAVE_FAILED = re.compile(r"Saving failed|Could not save|Failed to save", re.I)
RE_SABLE_SAVE = re.compile(r"Saving sub-levels for level '[^']+'/([a-z0-9_.:-]+)")
RE_CHUNK_SAVE = re.compile(r"Saving chunks for level '[^']+'/([a-z0-9_.:-]+)")
RE_SABLE_DIM = re.compile(r"Creating physics pipeline for ResourceKey\[minecraft:dimension / ([^\]]+)\]")
RE_CANT_KEEP_UP = re.compile(r"Can't keep up!.*Running (\d+)ms or (\d+) ticks behind")
RE_LOG_LEVEL = re.compile(r"\[[^\]]+/(ERROR|FATAL|WARN)\]")
RE_BARRIER_PREFIX = "__OALGO_BENCH_"

# HotSpot GC log regexes (JDK 25 G1GC and Generational ZGC with -Xlog:gc:...:time,uptime,level,tags).
RE_GC_COLLECTOR = re.compile(r"Using\s+(G1|The Z Garbage Collector|Parallel|Serial|Shenandoah)")
RE_GC_PAUSE_G1 = re.compile(
    r"GC\(\d+\)\s+(Pause\s+(?:Young|Remark|Cleanup|Full|Initial Mark)[^(]*?)"
    r"(?:\s*\(([^)]*)\))?(?:\s*\(([^)]*)\))?(?:\s*\(([^)]*)\))?"
    r"\s+(?:(\d+)M->(\d+)M\((\d+)M\)\s+)?([\d.,]+)(ms|s|us)\s*$"
)
RE_GC_ZGC_STALL = re.compile(r"(Allocation Stall|Relocation Stall)\s*\(([^)]+)\)\s+([\d.,]+)(ms|s|us)\s*$")
RE_GC_ZGC_PAUSE = re.compile(r"GC\(\d+\)\s+(Pause\s+[A-Za-z ]+?)\s+([\d.,]+)(ms|s|us)\s*$")
RE_GC_ZGC_CYCLE = re.compile(
    r"GC\(\d+\)\s+(Minor Collection|Major Collection)\s*\(([^)]*)\)\s+"
    r"(\d+)M\(\d+%\)->(\d+)M\(\d+%\)\s+([\d.,]+)(ms|s|us)\s*$"
)


def parse_locale_float(raw: str) -> float:
    """Parse a float formatted with either '.' or ',' decimal separator (and optional thousands sep)."""
    s = raw.strip()
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            return float(s.replace(".", "").replace(",", "."))
        return float(s.replace(",", ""))
    if "," in s:
        return float(s.replace(",", "."))
    return float(s)


def _to_ms(value: float, unit: str) -> float:
    if unit == "s":
        return value * 1000.0
    if unit == "us":
        return value / 1000.0
    return value


def percentile(values: list[float], pct: float) -> float | None:
    """Linearly interpolated percentile (0..100), matching NumPy default."""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 3)
    k = (len(s) - 1) * (pct / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return round(s[lo], 3)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)


def summarize_durations(values: list[float]) -> dict[str, Any]:
    """Return count/total/min/mean/p50/p95/p99/max summary in milliseconds."""
    if not values:
        return {
            "count": 0,
            "total_ms": 0.0,
            "min_ms": None,
            "mean_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "max_ms": None,
        }
    total = sum(values)
    return {
        "count": len(values),
        "total_ms": round(total, 3),
        "min_ms": round(min(values), 3),
        "mean_ms": round(total / len(values), 3),
        "p50_ms": percentile(values, 50.0),
        "p95_ms": percentile(values, 95.0),
        "p99_ms": percentile(values, 99.0),
        "max_ms": round(max(values), 3),
    }


def _gc_log_sort_key(path: Path) -> tuple[int, str]:
    """Order rotated HotSpot logs oldest -> newest (e.g. gc.log.1, gc.log.0, gc.log)."""
    name = path.name
    m = re.search(r"\.(\d+)$", name)
    if m:
        return (0, f"{-int(m.group(1)):010d}")
    return (1, name)


def collect_gc_log_files(path: Path, include_rotated: bool = False) -> list[Path]:
    """Return ordered list of GC log files to parse."""
    if not include_rotated:
        return [path] if path.is_file() else []
    candidates: list[Path] = []
    if path.is_file():
        candidates.append(path)
    for match in glob.glob(str(path) + ".*"):
        p = Path(match)
        if p.is_file() and re.search(r"\.\d+$", p.name):
            candidates.append(p)
    return sorted(set(candidates), key=_gc_log_sort_key)


def parse_gc_text(text: str) -> dict[str, Any]:
    """Parse JDK 25 G1GC and Generational ZGC log content into pause/stall/heap metrics."""
    collector: str | None = None
    stw_pauses: list[float] = []
    by_type: dict[str, list[float]] = defaultdict(list)
    concurrent_cycles: list[float] = []
    stalls: list[float] = []
    heap_before_mb: list[int] = []
    heap_after_mb: list[int] = []
    heap_cap_mb: list[int] = []
    evac_fail_pinned = 0
    evac_fail_other = 0
    periodic_gc = 0
    metadata_gc = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if collector is None:
            mc = RE_GC_COLLECTOR.search(line)
            if mc:
                collector = mc.group(1)

        if "Evacuation Failure: Pinned" in line:
            evac_fail_pinned += 1
        elif "Evacuation Failure" in line:
            evac_fail_other += 1
        if "G1 Periodic Collection" in line:
            periodic_gc += 1
        if "Metadata GC Threshold" in line:
            metadata_gc += 1

        # ZGC allocation/relocation mutator stalls (application-thread blocking time).
        ms = RE_GC_ZGC_STALL.search(line)
        if ms:
            dur = _to_ms(parse_locale_float(ms.group(3)), ms.group(4))
            kind = ms.group(1)
            stalls.append(dur)
            stw_pauses.append(dur)
            by_type[kind].append(dur)
            continue

        # G1GC stop-the-world pauses.
        mg = RE_GC_PAUSE_G1.search(line)
        if mg:
            kind = re.sub(r"\s+", " ", mg.group(1)).strip()
            dur = _to_ms(parse_locale_float(mg.group(8)), mg.group(9))
            stw_pauses.append(dur)
            by_type[kind].append(dur)
            if mg.group(5) and mg.group(6) and mg.group(7):
                heap_before_mb.append(int(mg.group(5)))
                heap_after_mb.append(int(mg.group(6)))
                heap_cap_mb.append(int(mg.group(7)))
            continue

        # ZGC STW pauses (when gc+phases or detailed GC logging is enabled).
        mzp = RE_GC_ZGC_PAUSE.search(line)
        if mzp:
            kind = re.sub(r"\s+", " ", mzp.group(1)).strip()
            dur = _to_ms(parse_locale_float(mzp.group(2)), mzp.group(3))
            stw_pauses.append(dur)
            by_type[kind].append(dur)
            continue

        # ZGC concurrent collection cycles (reported separately so they aren't confused with STW pauses).
        mzc = RE_GC_ZGC_CYCLE.search(line)
        if mzc:
            dur = _to_ms(parse_locale_float(mzc.group(5)), mzc.group(6))
            concurrent_cycles.append(dur)
            heap_before_mb.append(int(mzc.group(3)))
            heap_after_mb.append(int(mzc.group(4)))
            continue

    top_pauses = sorted(stw_pauses, reverse=True)[:5]
    return {
        "collector": collector or "unknown",
        "pauses": summarize_durations(stw_pauses),
        "by_type": {k: summarize_durations(v) for k, v in sorted(by_type.items())},
        "top_pauses_ms": [round(x, 3) for x in top_pauses],
        "zgc_stalls": summarize_durations(stalls),
        "concurrent_cycles": summarize_durations(concurrent_cycles),
        "evacuation_failures_pinned": evac_fail_pinned,
        "evacuation_failures_other": evac_fail_other,
        "periodic_gc_triggers": periodic_gc,
        "metadata_gc_triggers": metadata_gc,
        "heap_peak_before_mb": max(heap_before_mb) if heap_before_mb else None,
        "heap_peak_after_mb": max(heap_after_mb) if heap_after_mb else None,
        "heap_peak_committed_mb": max(heap_cap_mb) if heap_cap_mb else None,
        "heap_end_committed_mb": heap_cap_mb[-1] if heap_cap_mb else None,
    }


def parse_gc_files(path: Path, include_rotated: bool = False) -> dict[str, Any]:
    """Read and parse one or more GC log files."""
    files = collect_gc_log_files(path, include_rotated=include_rotated)
    if not files:
        return {"files": [], "error": f"GC log not found: {path}"}
    chunks = [f.read_text(encoding="utf-8", errors="replace") for f in files]
    result = parse_gc_text("\n".join(chunks))
    result["files"] = [str(f) for f in files]
    return result


def parse_tps_lines(lines: list[str]) -> dict[str, Any]:
    """Parse the output of a single `/neoforge tps` command (all dimensions + Overall)."""
    dims: dict[str, dict[str, float]] = {}
    overall: dict[str, float] | None = None
    for raw in lines:
        if "System chat:" in raw:
            cleaned = raw.split("System chat:", 1)[1].strip()
        elif "]:" in raw:
            cleaned = raw.split("]:", 1)[1].strip()
        else:
            cleaned = raw.strip()
        m = RE_TPS_LINE.match(cleaned)
        if not m:
            continue
        name = m.group(1).strip()
        tps = parse_locale_float(m.group(2))
        mspt = parse_locale_float(m.group(3))
        if name.lower() == "overall":
            overall = {"tps": round(tps, 3), "mspt": round(mspt, 3)}
        else:
            dims[name] = {"tps": round(tps, 3), "mspt": round(mspt, 3)}
    dim_mspts = [v["mspt"] for v in dims.values()]
    dim_tps = [v["tps"] for v in dims.values()]
    worst_dim = max(dims.items(), key=lambda kv: kv[1]["mspt"]) if dims else None
    overworld = dims.get("Overworld") or dims.get("minecraft:overworld")
    return {
        "dimension_count": len(dims),
        "overall": overall,
        "overworld": overworld,
        "dim_tps_min": round(min(dim_tps), 3) if dim_tps else None,
        "dim_tps_p50": percentile(dim_tps, 50.0),
        "dim_mspt_p50": percentile(dim_mspts, 50.0),
        "dim_mspt_p95": percentile(dim_mspts, 95.0),
        "dim_mspt_max": round(max(dim_mspts), 3) if dim_mspts else None,
        "worst_dimension": {"name": worst_dim[0], **worst_dim[1]} if worst_dim else None,
        "dimensions": dims,
    }


def summarize_tps_snapshots(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate multiple `/neoforge tps` snapshots into one summary block."""
    valid = [s for s in snapshots if s.get("overall") or s.get("dimension_count", 0) > 0]
    if not valid:
        return {"snapshots": 0, "error": "no valid /neoforge tps output captured"}
    overall_tps = [s["overall"]["tps"] for s in valid if s.get("overall")]
    overall_mspt = [s["overall"]["mspt"] for s in valid if s.get("overall")]
    ow_tps = [s["overworld"]["tps"] for s in valid if s.get("overworld")]
    ow_mspt = [s["overworld"]["mspt"] for s in valid if s.get("overworld")]
    dim_counts = [s["dimension_count"] for s in valid]
    last = valid[-1]
    return {
        "snapshots": len(valid),
        "dimension_count": max(dim_counts),
        "overall_tps_median": percentile(overall_tps, 50.0),
        "overall_mspt_median": percentile(overall_mspt, 50.0),
        "overall_mspt_max": round(max(overall_mspt), 3) if overall_mspt else None,
        "overworld_tps_median": percentile(ow_tps, 50.0),
        "overworld_mspt_median": percentile(ow_mspt, 50.0),
        "overworld_mspt_max": round(max(ow_mspt), 3) if ow_mspt else None,
        "last_dim_mspt_p50": last.get("dim_mspt_p50"),
        "last_dim_mspt_p95": last.get("dim_mspt_p95"),
        "last_dim_mspt_max": last.get("dim_mspt_max"),
        "last_worst_dimension": last.get("worst_dimension"),
        "last_snapshot": last,
    }


def parse_reload_metrics(lines: list[str]) -> dict[str, Any]:
    """Extract KubeJS and mod recipe-reload sub-phase timings from `/reload` log output."""
    out: dict[str, Any] = {}
    for line in lines:
        m = RE_KUBEJS_SCRIPTS.search(line)
        if m:
            out["kubejs_scripts_loaded"] = int(m.group(1))
            out["kubejs_scripts_total"] = int(m.group(2))
            out["kubejs_scripts_s"] = parse_locale_float(m.group(3))
        m = RE_KUBEJS_EVENTS.search(line)
        if m:
            out["kubejs_recipe_events_s"] = parse_locale_float(m.group(1))
        m = RE_KUBEJS_RECIPES_LOADED.search(line)
        if m:
            out["kubejs_recipe_count"] = int(m.group(1))
        m = RE_KUBEJS_RECIPES_TOTAL.search(line)
        if m:
            out["kubejs_recipes_added"] = int(m.group(1))
            out["kubejs_recipes_removed"] = int(m.group(2))
            out["kubejs_recipes_modified"] = int(m.group(3))
            out["kubejs_recipes_failed"] = int(m.group(4))
            out["kubejs_recipes_total_s"] = parse_locale_float(m.group(5))
        m = RE_KUBEJS_ERRORS.search(line)
        if m:
            out["kubejs_errors"] = int(m.group(1))
        elif "Reloaded with no KubeJS errors!" in line:
            out["kubejs_errors"] = 0
        m = RE_IE_ARC_MS.search(line)
        if m:
            out["ie_arc_recycling_ms"] = parse_locale_float(m.group(1))
    stalls = [int(m.group(1)) for line in lines if (m := RE_CANT_KEEP_UP.search(line))]
    if stalls:
        out["cant_keep_up_ms"] = max(stalls)
    return out


def analyze_log_lines(lines: list[str]) -> dict[str, Any]:
    """Summarize log severity counts, catch-up warnings, and discovered dimensions."""
    levels: Counter[str] = Counter()
    catchups: list[int] = []
    sable_dims: set[str] = set()
    chunk_save_dims: set[str] = set()
    for line in lines:
        ml = RE_LOG_LEVEL.search(line)
        if ml:
            levels[ml.group(1)] += 1
        mc = RE_CANT_KEEP_UP.search(line)
        if mc:
            catchups.append(int(mc.group(1)))
        ms = RE_SABLE_DIM.search(line)
        if ms:
            sable_dims.add(ms.group(1))
        mv = RE_CHUNK_SAVE.search(line)
        if mv:
            chunk_save_dims.add(mv.group(1))
    return {
        "fatal": levels.get("FATAL", 0),
        "error": levels.get("ERROR", 0),
        "warn": levels.get("WARN", 0),
        "cant_keep_up_count": len(catchups),
        "cant_keep_up_max_ms": max(catchups) if catchups else 0,
        "sable_dims_count": len(sable_dims),
        "saved_dims_count": len(chunk_save_dims),
    }


def _jdk_tool(name: str, java_exe: str | None = None) -> str | None:
    if java_exe:
        p = Path(java_exe)
        for cand in (p.with_name(f"{name}.exe"), p.with_name(name)):
            if cand.is_file():
                return str(cand)
    home = os.environ.get("JAVA_HOME")
    if home:
        for exe in (f"{name}.exe", name):
            cand = Path(home) / "bin" / exe
            if cand.is_file():
                return str(cand)
    return shutil.which(name)


def resolve_java(explicit: str | None) -> str:
    if explicit:
        return explicit
    return _jdk_tool("java") or "java"


def resolve_args_file(server_dir: Path, explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise FileNotFoundError(f"NeoForge args file not found: {p}")
        return p
    args_name = "win_args.txt" if os.name == "nt" else "unix_args.txt"
    matches = sorted(server_dir.glob(f"libraries/net/neoforged/neoforge/*/{args_name}"))
    if not matches:
        raise FileNotFoundError(f"No NeoForge {args_name} found under {server_dir}")
    return matches[-1]


def process_rss_mb(pid: int | None) -> int | None:
    """Best-effort RSS working set in MiB for the server JVM process."""
    if not pid:
        return None
    if os.name == "nt":
        ps = f"(Get-Process -Id {pid} -ErrorAction SilentlyContinue).WorkingSet64"
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=15,
            ).stdout.strip()
            return round(int(out) / (1024 * 1024)) if out.isdigit() else None
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
    status = Path(f"/proc/{pid}/status")
    if status.is_file():
        m = re.search(r"VmRSS:\s+(\d+)\s+kB", status.read_text(encoding="utf-8", errors="replace"))
        return round(int(m.group(1)) / 1024) if m else None
    return None


def jcmd_heap_mb(pid: int | None, java_exe: str) -> dict[str, int | None]:
    """Query used/committed heap MiB via jcmd GC.heap_info (supports G1 and ZGC)."""
    empty: dict[str, int | None] = {"heap_used_mb": None, "heap_committed_mb": None}
    jcmd = _jdk_tool("jcmd", java_exe)
    if not pid or not jcmd:
        return empty
    try:
        out = subprocess.run([jcmd, str(pid), "GC.heap_info"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return empty
    m = re.search(r"total (\d+)K, used (\d+)K", out)
    if m:
        return {"heap_committed_mb": int(m.group(1)) // 1024, "heap_used_mb": int(m.group(2)) // 1024}
    m = re.search(r"used (\d+)M, capacity (\d+)M", out)
    if m:
        return {"heap_used_mb": int(m.group(1)), "heap_committed_mb": int(m.group(2))}
    return empty


def kill_process_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


class ServerConsole:
    """Thread-safe line reader + stdin writer for a running dedicated server process."""

    def __init__(self, proc: subprocess.Popen[str]) -> None:
        self.proc = proc
        self.q: queue.Queue[str | None] = queue.Queue()
        self.lines: list[str] = []
        self._barrier_seq = 0
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.q.put(line.rstrip("\r\n"))
        self.q.put(None)

    def drain(self, seconds: float) -> list[str]:
        """Collect all lines emitted during `seconds`."""
        end = time.monotonic() + seconds
        got: list[str] = []
        while time.monotonic() < end:
            rem = max(0.05, end - time.monotonic())
            try:
                line = self.q.get(timeout=min(0.25, rem))
            except queue.Empty:
                continue
            if line is None:
                break
            self.lines.append(line)
            got.append(line)
        return got

    def send(self, command: str) -> None:
        if self.proc.poll() is not None or self.proc.stdin is None:
            raise RuntimeError(f"Server process exited before command: {command!r}")
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def wait_for(self, pattern: re.Pattern[str], timeout: float) -> tuple[re.Match[str] | None, list[str]]:
        """Read stdout lines until `pattern` matches, EOF, or `timeout` seconds elapse."""
        end = time.monotonic() + timeout
        captured: list[str] = []
        while time.monotonic() < end:
            try:
                line = self.q.get(timeout=0.25)
            except queue.Empty:
                if self.proc.poll() is not None and self.q.empty():
                    break
                continue
            if line is None:
                break
            self.lines.append(line)
            captured.append(line)
            m = pattern.search(line)
            if m:
                return m, captured
        return None, captured

    def barrier(self, timeout: float = 30.0) -> tuple[bool, list[str]]:
        """Send a unique `say` sentinel so we confirm the server thread drained prior commands."""
        self._barrier_seq += 1
        token = f"{RE_BARRIER_PREFIX}{self._barrier_seq}_{int(time.monotonic() * 1000)}__"
        self.send(f"say {token}")
        m, lines = self.wait_for(re.compile(re.escape(token)), timeout)
        return m is not None, lines

    def finish_reader(self, timeout: float = 10.0) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                line = self.q.get(timeout=0.2)
            except queue.Empty:
                if not self._reader.is_alive():
                    break
                continue
            if line is None:
                break
            self.lines.append(line)


def sample_tps(console: ServerConsole, count: int, interval: float, timeout: float = 30.0) -> dict[str, Any]:
    """Run `/neoforge tps` `count` times and summarize all-dimension + Overall stats."""
    snapshots: list[dict[str, Any]] = []
    for i in range(count):
        console.send("neoforge tps")
        m, lines = console.wait_for(re.compile(r"Overall:\s*[\d.,]+\s*TPS"), timeout=timeout)
        if m is not None:
            snapshots.append(parse_tps_lines(lines))
        if i + 1 < count and interval > 0:
            console.drain(interval)
    return summarize_tps_snapshots(snapshots)


def measure_save(console: ServerConsole, flush: bool, timeout: float) -> dict[str, Any]:
    """Measure latency of `save-all` or `save-all flush`."""
    cmd = "save-all flush" if flush else "save-all"
    t0 = time.monotonic()
    console.send(cmd)
    m, lines = console.wait_for(re.compile(r"Saved the game|Saving failed|Could not save|Failed to save", re.I), timeout)
    elapsed = round(time.monotonic() - t0, 3)
    sable_levels = len({sm.group(1) for l in lines if (sm := RE_SABLE_SAVE.search(l))})
    chunk_levels = len({cm.group(1) for l in lines if (cm := RE_CHUNK_SAVE.search(l))})
    stalls = [int(km.group(1)) for l in lines if (km := RE_CANT_KEEP_UP.search(l))]
    ok = m is not None and bool(RE_SAVE_DONE.search(m.group(0)))
    return {
        "command": cmd,
        "ok": ok,
        "wall_s": elapsed,
        "chunk_levels_logged": chunk_levels,
        "sable_levels_logged": sable_levels,
        "cant_keep_up_ms": max(stalls) if stalls else 0,
    }


def _sample_mem(pid: int, java_exe: str) -> dict[str, int | None]:
    mem = jcmd_heap_mb(pid, java_exe)
    mem["rss_mb"] = process_rss_mb(pid)
    return mem


def run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    server_dir = Path(args.server_dir).resolve()
    if not server_dir.is_dir():
        raise FileNotFoundError(f"Server directory does not exist: {server_dir}")
    java_exe = resolve_java(args.java)
    args_file = resolve_args_file(server_dir, args.args_file)
    jvm_args_file = Path(args.jvm_args_file).resolve() if args.jvm_args_file else server_dir / "user_jvm_args.txt"
    if not jvm_args_file.is_file():
        raise FileNotFoundError(f"JVM args file not found: {jvm_args_file}")

    label = args.label or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    # Relative filename inside server_dir avoids HotSpot -Xlog colon parsing issues with Windows drive letters.
    if args.use_existing_gc_log:
        gc_log_path = Path(args.gc_log).resolve() if args.gc_log else server_dir / "gc.log"
        gc_flag: str | None = None
    else:
        gc_name = Path(args.gc_log).name if args.gc_log else f"bench_gc_{label}.log"
        gc_log_path = (server_dir / gc_name).resolve()
        if gc_log_path.exists():
            gc_log_path.unlink()
        for old in glob.glob(str(gc_log_path) + ".*"):
            try:
                Path(old).unlink()
            except OSError:
                pass
        gc_flag = f"-Xlog:gc:file={gc_name}:{DEFAULT_GC_LOG_OPTS}"

    rel_args_file = os.path.relpath(args_file, server_dir)
    cmd = [java_exe, f"@{jvm_args_file}"]
    if args.extra_jvm:
        cmd.extend(shlex.split(args.extra_jvm))
    if gc_flag:
        cmd.append(gc_flag)
    cmd.extend([f"@{rel_args_file}", "nogui"])

    report: dict[str, Any] = {
        "schema_version": 1,
        "label": label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "server_dir": str(server_dir),
        "java": java_exe,
        "jvm_args_file": str(jvm_args_file),
        "extra_jvm": args.extra_jvm or "",
        "gc_log": str(gc_log_path),
        "memory": {},
    }

    t_launch = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        cwd=str(server_dir),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    console = ServerConsole(proc)
    try:
        m_done, boot_lines = console.wait_for(RE_DONE, timeout=args.boot_timeout)
        boot_wall_s = round(time.monotonic() - t_launch, 3)
        report["boot"] = {
            "ready": m_done is not None,
            "wall_s": boot_wall_s,
            "world_load_s": parse_locale_float(m_done.group(1)) if m_done else None,
            "exit_code": proc.poll(),
        }
        if m_done is None:
            report["error"] = f"Server failed to reach Done within {args.boot_timeout}s"
            report["boot_tail"] = boot_lines[-30:]
            return report

        if args.settle > 0:
            console.drain(args.settle)
        report["memory"]["after_boot"] = _sample_mem(proc.pid, java_exe)

        # Pre-reload all-dimension TPS/MSPT.
        report["tps_pre_reload"] = sample_tps(console, args.tps_samples, args.tps_interval)

        # /reload benchmark (with echo barrier so async reload + post-reload server-thread tasks complete).
        if not args.skip_reload:
            t_rel = time.monotonic()
            console.send("reload")
            m_rel, rel_lines = console.wait_for(RE_RELOAD_COMPLETE, timeout=args.reload_timeout)
            rel_wall_s = round(time.monotonic() - t_rel, 3)
            barrier_ok = False
            barrier_lines: list[str] = []
            if m_rel is not None:
                barrier_ok, barrier_lines = console.barrier(timeout=60.0)
                rel_wall_s = round(time.monotonic() - t_rel, 3)
            rel_all = rel_lines + barrier_lines
            report["reload"] = {
                "ok": m_rel is not None,
                "barrier_ok": barrier_ok,
                "wall_s": rel_wall_s,
                **parse_reload_metrics(rel_all),
            }
            if args.post_reload_settle > 0:
                console.drain(args.post_reload_settle)
            report["memory"]["after_reload"] = _sample_mem(proc.pid, java_exe)
            report["tps_post_reload"] = sample_tps(console, args.tps_samples, args.tps_interval)

        # save-all / save-all flush benchmark.
        if args.save_mode != "none":
            saves: dict[str, Any] = {}
            if args.save_mode in ("normal", "both"):
                saves["normal"] = measure_save(console, flush=False, timeout=args.save_timeout)
                console.drain(2.0)
            if args.save_mode in ("flush", "both"):
                saves["flush"] = measure_save(console, flush=True, timeout=args.save_timeout)
            report["save_all"] = saves
            report["memory"]["after_save"] = _sample_mem(proc.pid, java_exe)

        # Clean shutdown so GC log and world files flush completely.
        console.send("stop")
        try:
            proc.wait(timeout=args.stop_timeout)
        except subprocess.TimeoutExpired:
            kill_process_tree(proc.pid)
            proc.wait(timeout=30)
        console.finish_reader()
    finally:
        if proc.poll() is None:
            kill_process_tree(proc.pid)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
        report["exit_code"] = proc.returncode
        report["total_wall_s"] = round(time.monotonic() - t_launch, 3)

    report["log_summary"] = analyze_log_lines(console.lines)
    report["gc"] = parse_gc_files(gc_log_path, include_rotated=True)

    rss_vals = [m["rss_mb"] for m in report["memory"].values() if m.get("rss_mb") is not None]
    heap_vals = [m["heap_used_mb"] for m in report["memory"].values() if m.get("heap_used_mb") is not None]
    report["memory"]["peak_rss_mb"] = max(rss_vals) if rss_vals else None
    report["memory"]["peak_heap_used_mb"] = max(heap_vals) if heap_vals else None
    return report


def _fmt_num(val: Any, unit: str = "", digits: int = 2) -> str:
    if val is None:
        return "-"
    if isinstance(val, int) and not isinstance(val, bool):
        return f"{val}{unit}"
    if isinstance(val, float):
        return f"{val:.{digits}f}{unit}"
    return f"{val}{unit}"


def _extract_summary_metrics(rep: dict[str, Any]) -> dict[str, Any]:
    boot = rep.get("boot") or {}
    rel = rep.get("reload") or {}
    saves = rep.get("save_all") or {}
    tps_pre = rep.get("tps_pre_reload") or {}
    tps_post = rep.get("tps_post_reload") or {}
    gc = rep.get("gc") or {}
    pauses = gc.get("pauses") or {}
    stalls = gc.get("zgc_stalls") or {}
    log_s = rep.get("log_summary") or {}
    mem = rep.get("memory") or {}
    return {
        "boot_wall_s": boot.get("wall_s"),
        "boot_world_load_s": boot.get("world_load_s"),
        "reload_wall_s": rel.get("wall_s"),
        "kubejs_recipes_total_s": rel.get("kubejs_recipes_total_s"),
        "kubejs_errors": rel.get("kubejs_errors"),
        "save_all_s": (saves.get("normal") or {}).get("wall_s"),
        "save_all_flush_s": (saves.get("flush") or {}).get("wall_s"),
        "dimensions_loaded": tps_pre.get("dimension_count") or log_s.get("saved_dims_count"),
        "pre_overall_tps": tps_pre.get("overall_tps_median"),
        "pre_overall_mspt": tps_pre.get("overall_mspt_median"),
        "pre_overworld_mspt": tps_pre.get("overworld_mspt_median"),
        "pre_dim_mspt_p95": tps_pre.get("last_dim_mspt_p95"),
        "post_overall_tps": tps_post.get("overall_tps_median"),
        "post_overall_mspt": tps_post.get("overall_mspt_median"),
        "gc_collector": gc.get("collector"),
        "gc_pause_count": pauses.get("count"),
        "gc_pause_total_ms": pauses.get("total_ms"),
        "gc_pause_p50_ms": pauses.get("p50_ms"),
        "gc_pause_p95_ms": pauses.get("p95_ms"),
        "gc_pause_p99_ms": pauses.get("p99_ms"),
        "gc_pause_max_ms": pauses.get("max_ms"),
        "gc_evac_fail_pinned": gc.get("evacuation_failures_pinned"),
        "zgc_stall_count": stalls.get("count"),
        "zgc_stall_max_ms": stalls.get("max_ms"),
        "peak_rss_mb": mem.get("peak_rss_mb"),
        "peak_heap_used_mb": mem.get("peak_heap_used_mb"),
        "cant_keep_up_count": log_s.get("cant_keep_up_count"),
        "cant_keep_up_max_ms": log_s.get("cant_keep_up_max_ms"),
        "log_fatal": log_s.get("fatal"),
        "log_error": log_s.get("error"),
        "log_warn": log_s.get("warn"),
    }


def format_report(rep: dict[str, Any], fmt: str = "text") -> str:
    if fmt == "json":
        return json.dumps(rep, indent=2)
    m = _extract_summary_metrics(rep)
    rows = [
        ("Boot wall", _fmt_num(m["boot_wall_s"], "s")),
        ("Boot world load (Done)", _fmt_num(m["boot_world_load_s"], "s")),
        ("Reload wall", _fmt_num(m["reload_wall_s"], "s")),
        ("KubeJS recipe reload", _fmt_num(m["kubejs_recipes_total_s"], "s")),
        ("save-all", _fmt_num(m["save_all_s"], "s", 3)),
        ("save-all flush", _fmt_num(m["save_all_flush_s"], "s", 3)),
        ("Dimensions loaded", _fmt_num(m["dimensions_loaded"])),
        ("TPS/MSPT overall (pre)", f"{_fmt_num(m['pre_overall_tps'], '', 3)} / {_fmt_num(m['pre_overall_mspt'], 'ms', 3)}"),
        ("MSPT overworld (pre)", _fmt_num(m["pre_overworld_mspt"], "ms", 3)),
        ("Dim MSPT p95 (pre)", _fmt_num(m["pre_dim_mspt_p95"], "ms", 3)),
        ("TPS/MSPT overall (post)", f"{_fmt_num(m['post_overall_tps'], '', 3)} / {_fmt_num(m['post_overall_mspt'], 'ms', 3)}"),
        ("GC collector", _fmt_num(m["gc_collector"])),
        ("GC pauses (count / total)", f"{_fmt_num(m['gc_pause_count'])} / {_fmt_num(m['gc_pause_total_ms'], 'ms', 1)}"),
        ("GC pause p50 / p95 / p99 / max",
         f"{_fmt_num(m['gc_pause_p50_ms'], 'ms', 2)} / {_fmt_num(m['gc_pause_p95_ms'], 'ms', 2)} / "
         f"{_fmt_num(m['gc_pause_p99_ms'], 'ms', 2)} / {_fmt_num(m['gc_pause_max_ms'], 'ms', 2)}"),
        ("GC pinned evac failures", _fmt_num(m["gc_evac_fail_pinned"])),
        ("Peak RSS / Heap used", f"{_fmt_num(m['peak_rss_mb'], ' MB')} / {_fmt_num(m['peak_heap_used_mb'], ' MB')}"),
        ("Can't keep up (count / max)", f"{_fmt_num(m['cant_keep_up_count'])} / {_fmt_num(m['cant_keep_up_max_ms'], 'ms')}"),
        ("Log FATAL / ERROR / WARN", f"{_fmt_num(m['log_fatal'])} / {_fmt_num(m['log_error'])} / {_fmt_num(m['log_warn'])}"),
    ]
    if fmt == "markdown":
        out = [f"### Server Benchmark: `{rep.get('label', '?')}`", "", "| Metric | Value |", "|---|---|"]
        out.extend(f"| {k} | {v} |" for k, v in rows)
        return "\n".join(out)
    out = [f"=== Server Benchmark: {rep.get('label', '?')} ==="]
    out.extend(f"  {k:32} {v}" for k, v in rows)
    return "\n".join(out)


COMPARE_SPECS: list[tuple[str, str, str, int, bool]] = [
    ("boot_wall_s", "Boot wall", "s", 2, True),
    ("boot_world_load_s", "Boot world load", "s", 2, True),
    ("reload_wall_s", "/reload wall", "s", 2, True),
    ("kubejs_recipes_total_s", "KubeJS recipes", "s", 2, True),
    ("save_all_s", "save-all", "s", 3, True),
    ("save_all_flush_s", "save-all flush", "s", 3, True),
    ("dimensions_loaded", "Dimensions", "", 0, False),
    ("pre_overall_tps", "Pre overall TPS", "", 3, False),
    ("pre_overall_mspt", "Pre overall MSPT", "ms", 3, True),
    ("pre_overworld_mspt", "Pre overworld MSPT", "ms", 3, True),
    ("pre_dim_mspt_p95", "Pre dim MSPT p95", "ms", 3, True),
    ("post_overall_tps", "Post overall TPS", "", 3, False),
    ("post_overall_mspt", "Post overall MSPT", "ms", 3, True),
    ("gc_pause_count", "GC pause count", "", 0, True),
    ("gc_pause_total_ms", "GC total pause", "ms", 1, True),
    ("gc_pause_p50_ms", "GC pause p50", "ms", 2, True),
    ("gc_pause_p95_ms", "GC pause p95", "ms", 2, True),
    ("gc_pause_p99_ms", "GC pause p99", "ms", 2, True),
    ("gc_pause_max_ms", "GC pause max", "ms", 2, True),
    ("gc_evac_fail_pinned", "Pinned evac fails", "", 0, True),
    ("zgc_stall_count", "ZGC stalls", "", 0, True),
    ("peak_rss_mb", "Peak RSS", " MB", 0, True),
    ("peak_heap_used_mb", "Peak heap used", " MB", 0, True),
    ("cant_keep_up_count", "Can't keep up count", "", 0, True),
    ("cant_keep_up_max_ms", "Can't keep up max", "ms", 0, True),
    ("log_error", "Log ERROR", "", 0, True),
    ("log_warn", "Log WARN", "", 0, True),
]


def compare_reports(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    bm = _extract_summary_metrics(before)
    am = _extract_summary_metrics(after)
    deltas: list[dict[str, Any]] = []
    for key, label, unit, digits, lower_is_better in COMPARE_SPECS:
        bv = bm.get(key)
        av = am.get(key)
        delta: float | None = None
        pct: float | None = None
        if isinstance(bv, (int, float)) and isinstance(av, (int, float)):
            delta = round(av - bv, max(digits, 3))
            if bv != 0:
                pct = round((av - bv) / abs(bv) * 100.0, 1)
        deltas.append({
            "key": key,
            "label": label,
            "unit": unit,
            "digits": digits,
            "lower_is_better": lower_is_better,
            "before": bv,
            "after": av,
            "delta": delta,
            "pct": pct,
        })
    return {
        "before_label": before.get("label", "before"),
        "after_label": after.get("label", "after"),
        "before_collector": bm.get("gc_collector"),
        "after_collector": am.get("gc_collector"),
        "metrics": deltas,
    }


def format_comparison(cmp_data: dict[str, Any], fmt: str = "text") -> str:
    if fmt == "json":
        return json.dumps(cmp_data, indent=2)
    bl = cmp_data["before_label"]
    al = cmp_data["after_label"]

    def fmt_delta(row: dict[str, Any]) -> str:
        d = row["delta"]
        if d is None:
            return "-"
        digits = row["digits"]
        sign = "+" if d > 0 else ""
        pct = f" ({row['pct']:+.1f}%)" if row["pct"] is not None else ""
        return f"{sign}{d:.{digits}f}{row['unit']}{pct}"

    if fmt == "markdown":
        out = [
            f"### Server Benchmark Comparison: `{bl}` -> `{al}`",
            f"GC collector: `{cmp_data.get('before_collector')}` -> `{cmp_data.get('after_collector')}`",
            "",
            f"| Metric | {bl} | {al} | Delta |",
            "|---|---:|---:|---:|",
        ]
        for row in cmp_data["metrics"]:
            out.append(
                f"| {row['label']} | {_fmt_num(row['before'], row['unit'], row['digits'])} | "
                f"{_fmt_num(row['after'], row['unit'], row['digits'])} | {fmt_delta(row)} |"
            )
        return "\n".join(out)

    out = [
        f"=== Comparison: {bl} -> {al} (GC: {cmp_data.get('before_collector')} -> {cmp_data.get('after_collector')}) ===",
        f"  {'Metric':24} {'Before':>12} {'After':>12} {'Delta':>22}",
    ]
    for row in cmp_data["metrics"]:
        out.append(
            f"  {row['label']:24} "
            f"{_fmt_num(row['before'], row['unit'], row['digits']):>12} "
            f"{_fmt_num(row['after'], row['unit'], row['digits']):>12} "
            f"{fmt_delta(row):>22}"
        )
    return "\n".join(out)


def _format_gc_report(gc: dict[str, Any], fmt: str = "text") -> str:
    if fmt == "json":
        return json.dumps(gc, indent=2)
    p = gc.get("pauses") or {}
    out = [
        f"=== GC Log Summary ({gc.get('collector', 'unknown')}) ===",
        f"  Files:        {', '.join(gc.get('files') or [])}",
        f"  STW pauses:   count={p.get('count')} total={p.get('total_ms')}ms "
        f"p50={p.get('p50_ms')}ms p95={p.get('p95_ms')}ms p99={p.get('p99_ms')}ms max={p.get('max_ms')}ms",
        f"  Top 5 ms:     {gc.get('top_pauses_ms')}",
        f"  Pinned fails: {gc.get('evacuation_failures_pinned')}  Periodic: {gc.get('periodic_gc_triggers')}  "
        f"Metadata GC: {gc.get('metadata_gc_triggers')}",
        f"  Heap MB:      peak_before={gc.get('heap_peak_before_mb')} peak_after={gc.get('heap_peak_after_mb')} "
        f"peak_committed={gc.get('heap_peak_committed_mb')} end_committed={gc.get('heap_end_committed_mb')}",
    ]
    if (gc.get("zgc_stalls") or {}).get("count"):
        zs = gc["zgc_stalls"]
        cc = gc.get("concurrent_cycles") or {}
        out.append(
            f"  ZGC stalls:   count={zs.get('count')} p50={zs.get('p50_ms')}ms "
            f"p95={zs.get('p95_ms')}ms max={zs.get('max_ms')}ms (concurrent cycles={cc.get('count')})"
        )
    if gc.get("by_type"):
        out.append("  By type:")
        for kind, stats in gc["by_type"].items():
            out.append(
                f"    {kind:28} count={stats['count']:4d} p50={_fmt_num(stats['p50_ms'], 'ms', 2):>10} "
                f"p95={_fmt_num(stats['p95_ms'], 'ms', 2):>10} max={_fmt_num(stats['max_ms'], 'ms', 2):>10}"
            )
    return "\n".join(out)


class _SelfTest(unittest.TestCase):
    def test_parse_locale_float(self) -> None:
        self.assertEqual(parse_locale_float("20,000"), 20.0)
        self.assertEqual(parse_locale_float("0.096"), 0.096)
        self.assertEqual(parse_locale_float("1.234,56"), 1234.56)
        self.assertEqual(parse_locale_float("1,234.56"), 1234.56)

    def test_parse_g1_gc_log(self) -> None:
        sample = "\n".join([
            "[2026-12-28T01:23:02.268+0100][0.007s][info][gc] Using G1",
            "[2026-12-28T01:23:04.550+0100][2.289s][info][gc] GC(0) Pause Young (Normal) (G1 Evacuation Pause) (Evacuation Failure: Pinned) 848M->144M(4096M) 9.382ms",
            "[2026-12-28T01:25:02.348+0100][120.090s][info][gc] GC(40) Pause Young (Concurrent Start) (G1 Periodic Collection) 4521M->3060M(5296M) 48.060ms",
            "[2026-12-28T02:47:49.527+0100][5087.373s][info][gc] GC(631) Pause Remark 3239M->3239M(5312M) 372.839ms",
            "[2026-12-28T02:47:49.800+0100][5087.646s][info][gc] GC(631) Pause Cleanup 3240M->3240M(5312M) 0.045ms",
        ])
        res = parse_gc_text(sample)
        self.assertEqual(res["collector"], "G1")
        self.assertEqual(res["pauses"]["count"], 4)
        self.assertEqual(res["pauses"]["max_ms"], 372.839)
        self.assertEqual(res["evacuation_failures_pinned"], 1)
        self.assertEqual(res["periodic_gc_triggers"], 1)
        self.assertEqual(res["heap_peak_committed_mb"], 5312)
        self.assertEqual(res["by_type"]["Pause Remark"]["max_ms"], 372.839)

    def test_parse_zgc_log(self) -> None:
        sample = "\n".join([
            "[2026-12-28T03:01:56.000+0100][0.010s][info][gc] Using The Z Garbage Collector",
            "[2026-12-28T03:01:56.826+0100][0.458s][info][gc] Relocation Stall (main) 3.427ms",
            "[2026-12-28T03:01:56.826+0100][0.458s][info][gc] GC(37) Major Collection (Allocation Stall) 128M(100%)->126M(98%) 0.017s",
            "[2026-12-28T03:01:56.826+0100][0.458s][info][gc] Allocation Stall (main) 18.346ms",
            "[2026-12-28T03:01:56.850+0100][0.483s][info][gc] GC(38) Pause Mark Start 0.052ms",
        ])
        res = parse_gc_text(sample)
        self.assertEqual(res["collector"], "The Z Garbage Collector")
        self.assertEqual(res["zgc_stalls"]["count"], 2)
        self.assertEqual(res["zgc_stalls"]["max_ms"], 18.346)
        self.assertEqual(res["concurrent_cycles"]["count"], 1)
        self.assertEqual(res["concurrent_cycles"]["max_ms"], 17.0)
        self.assertEqual(res["pauses"]["count"], 3)
        self.assertEqual(res["by_type"]["Pause Mark Start"]["max_ms"], 0.052)

    def test_collect_gc_log_rotated_order(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "gc.log").write_text("cur", encoding="utf-8")
            (p / "gc.log.0").write_text("old0", encoding="utf-8")
            (p / "gc.log.1").write_text("old1", encoding="utf-8")
            got = [f.name for f in collect_gc_log_files(p / "gc.log", include_rotated=True)]
            self.assertEqual(got, ["gc.log.1", "gc.log.0", "gc.log"])

    def test_parse_tps_lines_italian_and_english(self) -> None:
        lines = [
            "[28dic2026 01:38:31.454] [Server thread/INFO] [net.minecraft.server.MinecraftServer/]: System chat: Overworld: 20,000 TPS (3,428 ms/tick)",
            "[28dic2026 01:38:31.455] [Server thread/INFO] [net.minecraft.server.MinecraftServer/]: System chat: creatingspace:mars_orbit: 20,000 TPS (0,096 ms/tick)",
            "[28dic2026 01:38:31.455] [Server thread/INFO] [net.minecraft.server.MinecraftServer/]: System chat: The Aether: 19.500 TPS (0.148 ms/tick)",
            "[28dic2026 01:38:31.456] [Server thread/INFO] [net.minecraft.server.MinecraftServer/]: System chat: Overall: 19,800 TPS (4,112 ms/tick)",
        ]
        res = parse_tps_lines(lines)
        self.assertEqual(res["dimension_count"], 3)
        self.assertEqual(res["overall"], {"tps": 19.8, "mspt": 4.112})
        self.assertEqual(res["overworld"], {"tps": 20.0, "mspt": 3.428})
        self.assertEqual(res["worst_dimension"]["name"], "Overworld")

    def test_parse_reload_metrics(self) -> None:
        lines = [
            "[Server thread/INFO] [KubeJS Server/]: Loaded 7/7 KubeJS server scripts in 0.028 s with 0 errors and 0 warnings",
            "[Server thread/INFO] [KubeJS Server/]: Posted recipe events in 10,484 s",
            "[Server thread/INFO] [KubeJS Server/]: Loaded 71118 recipes",
            "[Server thread/INFO] [KubeJS Server/]: Added 275 recipes, removed 18 recipes, modified 601 recipes, with 0 failed recipes taking 11,106 s in total",
            "[Server thread/INFO] [immersiveengineering/]: Finished recipe profiler for Arc Recycling, took 243 milliseconds",
            "[Server thread/INFO] [net.minecraft.server.MinecraftServer/]: System chat: ! KubeJS errors found [4]!",
            "[Server thread/WARN] [net.minecraft.server.MinecraftServer/]: Can't keep up! Is the server overloaded? Running 23124ms or 462 ticks behind",
        ]
        res = parse_reload_metrics(lines)
        self.assertEqual(res["kubejs_scripts_s"], 0.028)
        self.assertEqual(res["kubejs_recipe_events_s"], 10.484)
        self.assertEqual(res["kubejs_recipe_count"], 71118)
        self.assertEqual(res["kubejs_recipes_total_s"], 11.106)
        self.assertEqual(res["kubejs_errors"], 4)
        self.assertEqual(res["ie_arc_recycling_ms"], 243.0)
        self.assertEqual(res["cant_keep_up_ms"], 23124)

    def test_compare_reports(self) -> None:
        before = {
            "label": "before",
            "boot": {"wall_s": 50.0, "world_load_s": 16.0},
            "reload": {"wall_s": 25.0, "kubejs_recipes_total_s": 11.1},
            "save_all": {"normal": {"wall_s": 2.1}, "flush": {"wall_s": 2.8}},
            "tps_pre_reload": {"dimension_count": 42, "overall_tps_median": 20.0, "overall_mspt_median": 5.3},
            "gc": {"collector": "G1", "pauses": {"count": 100, "total_ms": 1000.0, "p50_ms": 8.0, "p95_ms": 30.0, "p99_ms": 90.0, "max_ms": 372.8}},
            "memory": {"peak_rss_mb": 6500, "peak_heap_used_mb": 3400},
            "log_summary": {"cant_keep_up_count": 7, "cant_keep_up_max_ms": 2208, "error": 1, "warn": 14},
        }
        after = {
            "label": "after",
            "boot": {"wall_s": 42.0, "world_load_s": 12.0},
            "reload": {"wall_s": 18.0, "kubejs_recipes_total_s": 8.5},
            "save_all": {"normal": {"wall_s": 0.4}, "flush": {"wall_s": 0.7}},
            "tps_pre_reload": {"dimension_count": 42, "overall_tps_median": 20.0, "overall_mspt_median": 3.1},
            "gc": {"collector": "The Z Garbage Collector", "pauses": {"count": 2, "total_ms": 1.2, "p50_ms": 0.5, "p95_ms": 0.7, "p99_ms": 0.7, "max_ms": 0.7}},
            "memory": {"peak_rss_mb": 7200, "peak_heap_used_mb": 3800},
            "log_summary": {"cant_keep_up_count": 0, "cant_keep_up_max_ms": 0, "error": 0, "warn": 6},
        }
        cmp_d = compare_reports(before, after)
        by_key = {r["key"]: r for r in cmp_d["metrics"]}
        self.assertEqual(by_key["save_all_s"]["delta"], -1.7)
        self.assertEqual(by_key["gc_pause_max_ms"]["pct"], -99.8)
        md = format_comparison(cmp_d, "markdown")
        self.assertIn("| GC pause max |", md)
        self.assertIn("`before` -> `after`", md)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd")

    default_srv = str(DEFAULT_SERVER_DIR if DEFAULT_SERVER_DIR.is_dir() else ROOT / "_server")
    p_run = sub.add_parser("run", help="Boot dedicated server and measure boot, reload, save-all, TPS/MSPT, and GC")
    p_run.add_argument("--server-dir", default=default_srv, help=f"Server directory (default: {default_srv})")
    p_run.add_argument("--label", default="", help="Run label (default: UTC timestamp)")
    p_run.add_argument("--out", default="", help="Output JSON report path")
    p_run.add_argument("--java", default="", help="Path to java executable")
    p_run.add_argument("--args-file", default="", help="Explicit NeoForge win_args.txt / unix_args.txt path")
    p_run.add_argument("--jvm-args-file", default="", help="Alternative JVM args file (leaves user_jvm_args.txt untouched)")
    p_run.add_argument("--extra-jvm", default="", help="Extra JVM flags appended after @user_jvm_args.txt")
    p_run.add_argument("--gc-log", default="", help="Custom GC log filename (placed inside server-dir)")
    p_run.add_argument("--use-existing-gc-log", action="store_true", help="Do not pass -Xlog:gc; parse server gc.log")
    p_run.add_argument("--settle", type=float, default=10.0, help="Idle seconds after boot before sampling TPS")
    p_run.add_argument("--post-reload-settle", type=float, default=5.0, help="Idle seconds after /reload")
    p_run.add_argument("--tps-samples", type=int, default=3, help="Number of /neoforge tps samples per phase")
    p_run.add_argument("--tps-interval", type=float, default=2.0, help="Seconds between /neoforge tps samples")
    p_run.add_argument("--save-mode", choices=("none", "normal", "flush", "both"), default="both")
    p_run.add_argument("--skip-reload", action="store_true")
    p_run.add_argument("--boot-timeout", type=float, default=600.0)
    p_run.add_argument("--reload-timeout", type=float, default=300.0)
    p_run.add_argument("--save-timeout", type=float, default=120.0)
    p_run.add_argument("--stop-timeout", type=float, default=120.0)
    p_run.add_argument("--format", choices=("text", "markdown", "json"), default="text")

    p_gc = sub.add_parser("parse-gc", help="Analyze an existing HotSpot gc.log (G1GC or ZGC)")
    p_gc.add_argument("path", help="Path to gc.log")
    p_gc.add_argument("--include-rotated", action="store_true", help="Include rotated gc.log.0, gc.log.1, ...")
    p_gc.add_argument("--format", choices=("text", "json"), default="text")

    p_cmp = sub.add_parser("compare", help="Compare two benchmark JSON reports")
    p_cmp.add_argument("before", help="Baseline JSON report")
    p_cmp.add_argument("after", help="Candidate JSON report")
    p_cmp.add_argument("--format", choices=("text", "markdown", "json"), default="text")

    sub.add_parser("self-test", help="Run built-in unit tests")
    return ap


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw or raw[0].startswith("-"):
        raw = ["run"] + raw
    args = build_parser().parse_args(raw)

    if args.cmd == "self-test":
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(_SelfTest)
        res = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if res.wasSuccessful() else 1

    if args.cmd == "parse-gc":
        gc = parse_gc_files(Path(args.path), include_rotated=args.include_rotated)
        print(_format_gc_report(gc, args.format))
        return 1 if gc.get("error") else 0

    if args.cmd == "compare":
        before = json.loads(Path(args.before).read_text(encoding="utf-8"))
        after = json.loads(Path(args.after).read_text(encoding="utf-8"))
        print(format_comparison(compare_reports(before, after), args.format))
        return 0

    report = run_benchmark(args)
    out_path = Path(args.out) if args.out else Path(report["server_dir"]) / f"bench_{report['label']}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(format_report(report, args.format))
    print(f"\nReport written to: {out_path}")
    if report.get("error") or not (report.get("boot") or {}).get("ready"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
