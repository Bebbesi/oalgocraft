#!/usr/bin/env python3
"""Benchmark the running test server over RCON: pre-generate a fixed square of chunks with Chunky and sample
NeoForge's TPS/MSPT, the heap (jcmd GC.heap_info) and the Java process memory while it runs.

  python scripts/profile_server.py --label baseline [--radius 320] [--dim minecraft:overworld] [--center 0 0]

Writes _build/profile/<label>.json and a Java Flight Recorder file _build/profile/<label>.jfr (read it with
scripts/jfr_hotspots.py). Nothing is uploaded.
Use the same radius, centre and a fresh world (mc_server_test.py --fresh) to compare runs.
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_server_perf import parse_gc_files, parse_jcmd_heap_mb, parse_locale_float, process_rss_mb  # noqa: E402
from jvm_flags import decode_output, jdk_tool  # noqa: E402
from rcon import Rcon  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "_server", "logs", "latest.log")
GC_LOG = os.path.join(ROOT, "_server", "gc.log")


def java_rss_mb(pid=None):
    """Working set of the dedicated server's java process (discovers PID once when omitted)."""
    target = pid if pid is not None else server_pid()
    return process_rss_mb(target)


def server_pid():
    if os.name != "nt":
        return None
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" "
        "| Where-Object { $_.CommandLine -like '*_args.txt*' } "
        "| Select-Object -First 1 -ExpandProperty ProcessId"
    )
    try:
        raw = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=20).stdout
        out = decode_output(raw).split()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(out[0]) if out and out[0].isdigit() else None


def _jdk_tool(name):
    return jdk_tool(name) or name


def jcmd_path():
    return _jdk_tool("jcmd")


def heap_mb(pid):
    """Used/committed heap from the JDK's jcmd (G1, Shenandoah, and ZGC formats)."""
    if not pid:
        return None, None
    try:
        raw = subprocess.run([jcmd_path(), str(pid), "GC.heap_info"], capture_output=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None, None
    return parse_jcmd_heap_mb(decode_output(raw))


def parse_jfr_number(raw, is_count=False):
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            return float(raw.replace(".", "").replace(",", "."))
        return float(raw.replace(",", ""))
    if "," in raw:
        if is_count or re.fullmatch(r"\d{1,3}(,\d{3})+", raw):
            return float(raw.replace(",", ""))
        return float(raw.replace(",", "."))
    if is_count and re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):
        return float(raw.replace(".", ""))
    return float(raw)


def gc_pauses(jfr):
    """Pause statistics from the recording (jfr view gc-pauses, JDK 25+)."""
    tool = _jdk_tool("jfr")
    try:
        res = subprocess.run([tool, "view", "gc-pauses", jfr], capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    out = decode_output(res.stdout)
    d = {}
    for key, label in (("total", "Total Pause Time"), ("count", "Number of Pauses"), ("median", "Median Pause Time"),
                       ("p99", "P99 Pause Time"), ("max", "Maximum Pause Time")):
        m = re.search(label + r":\s*([\d.,]+)\s*(ms|s|us)?", out)
        if m:
            v = parse_jfr_number(m.group(1), is_count=(key == "count"))
            unit = m.group(2) or ""
            d[key] = round(v * 1000, 2) if unit == "s" else (round(v / 1000, 3) if unit == "us" else v)
    return d


def health(r, pid=None):
    """Overall MSPT/TPS from NeoForge's synchronous /neoforge tps, plus heap and process memory."""
    out = r.cmd("neoforge tps")
    d = {}
    line = next((l for l in out.splitlines() if "Overall" in l), out)
    ms = re.search(r"([\d.,]+)\s*ms", line)
    tps = re.search(r"TPS:?\s*([\d.,]+)", line) or re.search(r"([\d.,]+)\s*TPS", line)
    if ms:
        d["mspt"] = parse_locale_float(ms.group(1))
    if tps:
        d["tps"] = parse_locale_float(tps.group(1))
    if not ms and out.strip():
        d["tps_raw"] = out.strip()[:200]
    d["heap_used_mb"], d["heap_committed_mb"] = heap_mb(pid)
    d["rss_mb"] = java_rss_mb(pid)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--radius", type=int, default=320, help="blocks; square side is 2*radius")
    ap.add_argument("--dim", default="minecraft:overworld")
    ap.add_argument("--center", type=int, nargs=2, default=(0, 0))
    ap.add_argument("--sample", type=float, default=10.0, help="seconds between samples")
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--jfr", default="default", help="JFR settings: default (~1%% overhead), profile (detailed), none")
    a = ap.parse_args()
    profile_dir = os.path.join(ROOT, "_build", "profile")
    os.makedirs(profile_dir, exist_ok=True)
    jfr = os.path.join(profile_dir, a.label + ".jfr")
    report = {"label": a.label, "radius": a.radius, "dim": a.dim, "center": a.center, "samples": []}
    pid = server_pid()
    jfr_started = False
    done = None
    t0 = time.time()
    with Rcon() as r:
        report["before"] = health(r, pid)
        if pid and a.jfr != "none":
            try:
                jres = subprocess.run(
                    [jcmd_path(), str(pid), "JFR.start", "name=oalgo", "settings=" + a.jfr, "filename=" + jfr],
                    capture_output=True, timeout=60,
                )
                jfr_started = jres.returncode == 0
            except (OSError, subprocess.SubprocessError):
                jfr_started = False
        try:
            for c in ("chunky world " + a.dim, "chunky shape square", "chunky center %d %d" % tuple(a.center),
                      "chunky radius %d" % a.radius, "chunky silent"):
                r.cmd(c)
            log_start = os.path.getsize(LOG) if os.path.exists(LOG) else 0
            t0 = time.time()
            print(r.cmd("chunky start").strip()[:200], flush=True)
            while time.time() - t0 < a.timeout:
                time.sleep(a.sample)
                s = health(r, pid)
                s["t"] = round(time.time() - t0, 1)
                prog = r.cmd("chunky progress").strip()
                m = re.search(r"Processed: (\d+) chunks \(([\d.,]+)%\)", prog)
                if m:
                    s["chunks"], s["pct"] = int(m.group(1)), parse_locale_float(m.group(2))
                report["samples"].append(s)
                print(json.dumps(s), flush=True)
                if os.path.exists(LOG):
                    if os.path.getsize(LOG) < log_start:
                        log_start = 0
                    with open(LOG, encoding="utf-8", errors="replace") as f:
                        f.seek(log_start)
                        tail = f.read()
                    m = re.search(r"Task finished for \S+\. Processed: (\d+) chunks .*?Total time: ([\d:]+)", tail)
                    if m:
                        h, mi, se = (["0"] * 3 + m.group(2).split(":"))[-3:]
                        done = {"chunks": int(m.group(1)), "seconds": int(h) * 3600 + int(mi) * 60 + int(se)}
                        break
        finally:
            if jfr_started and pid:
                try:
                    subprocess.run([jcmd_path(), str(pid), "JFR.stop", "name=oalgo"],
                                   capture_output=True, timeout=120)
                except (OSError, subprocess.SubprocessError):
                    pass
        report["wall_seconds"] = round(time.time() - t0, 1)
        report["finished"] = done
        if done and done["seconds"]:
            report["chunks_per_second"] = round(done["chunks"] / done["seconds"], 2)
        if jfr_started and os.path.isfile(jfr):
            report["jfr"] = jfr
            report["gc"] = gc_pauses(jfr)
        if os.path.isfile(GC_LOG):
            report["gc_log"] = parse_gc_files(Path(GC_LOG), include_rotated=True)
        report["after"] = health(r, pid)
    ms = [x["mspt"] for x in report["samples"] if x.get("mspt") is not None]
    if ms:
        report["median_mspt"] = round(statistics.median(ms), 3)
        report["max_mspt"] = max(ms)
    heaps = [x["heap_used_mb"] for x in report["samples"] if x.get("heap_used_mb")]
    if heaps:
        report["peak_heap_mb"] = max(heaps)
    rss = [x["rss_mb"] for x in report["samples"] if x.get("rss_mb")]
    if rss:
        report["peak_rss_mb"] = max(rss)
    out = os.path.join(profile_dir, a.label + ".json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("SUMMARY", json.dumps({k: report.get(k) for k in ("label", "finished", "chunks_per_second", "wall_seconds",
                                                            "median_mspt", "max_mspt", "gc", "gc_log",
                                                            "peak_heap_mb", "peak_rss_mb")}))
    print("report:", out)


if __name__ == "__main__":
    main()
