#!/usr/bin/env python3
"""Client start-up and memory A/B: launch the production client to the title screen, measure, close it.

Must run in the interactive desktop session (OpenGL), e.g. on the remote test PC:
  python scripts/itask.py wait benchc -- python -u scripts/bench_client.py --variants base g1 g1dyn

For each variant it starts scripts/launch_client.py, waits for ModernFix's "Game took N seconds to start" line in
the client log, lets the title screen settle, then records start time, process RSS (working set) and the
committed/used heap, and stops the client it started (by PID). Results: _build/profile/client_<variant>.json.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from jvm_flags import client_args, java_major  # noqa: E402
from launch_client import real_java  # noqa: E402

JAVA = real_java()
JCMD = os.path.join(os.path.dirname(JAVA), "jcmd.exe" if os.name == "nt" else "jcmd")   # same JDK as the client, PATH may lack it
_CLIENT_GC = client_args(java_major(JAVA))

VARIANTS = {
    "base": {"jvm": [], "mf": []},
    "g1": {"jvm": _CLIENT_GC, "mf": []},
    "g1dyn": {"jvm": _CLIENT_GC, "mf": ["mixin.perf.dynamic_resources=true"]},
    "dyn": {"jvm": [], "mf": ["mixin.perf.dynamic_resources=true"]},
}


def rss_mb(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).WorkingSet64"],
                         capture_output=True, text=True).stdout.strip()
    return round(int(out) / 2**20) if out.isdigit() else None


def heap_mb(pid):
    out = subprocess.run([JCMD if os.path.exists(JCMD) else "jcmd", str(pid), "GC.heap_info"],
                         capture_output=True, text=True, errors="replace").stdout
    m = re.search(r"total (?:reserved )?(\d+)K, (?:committed (\d+)K, )?used (\d+)K", out)
    if m:
        return {"committed": round(int(m.group(2) or m.group(1)) / 1024), "used": round(int(m.group(3)) / 1024)}
    m2 = re.search(r"garbage-first heap\s+total (\d+)K, used (\d+)K", out)
    if m2:
        return {"committed": round(int(m2.group(1)) / 1024), "used": round(int(m2.group(2)) / 1024)}
    m3 = re.search(r"used (\d+)M, capacity (\d+)M", out)
    return {"committed": int(m3.group(2)), "used": int(m3.group(1))} if m3 else {}


def run(name, v, a):
    game = os.path.join(ROOT, "_client", "bench")
    log = os.path.join(game, "logs", "latest.log")
    if os.path.exists(log):
        os.remove(log)
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "launch_client.py"), "--user", "Bench", "--game-dir", game,
           "--xmx", a.xmx, "--xms", a.xms, "--plain-jvm"]
    for j in v["jvm"]:
        cmd += ["--jvm-arg=" + j]
    for m in v["mf"]:
        cmd += ["--modernfix", m]
    t0 = time.time()
    launcher = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pidf = os.path.join(ROOT, "_build", "client-Bench.pid")
    res = {"variant": name, "jvm": v["jvm"], "modernfix": v["mf"], "xmx": a.xmx, "xms": a.xms}
    pid = None
    try:
        took = None
        while time.time() - t0 < a.timeout:
            if pid is None and os.path.exists(pidf):
                pid = int(open(pidf).read().strip() or 0) or None
            if os.path.exists(log):
                txt = open(log, encoding="utf-8", errors="replace").read()
                m = re.search(r"Game took ([\d.]+) seconds to start", txt)
                if m:
                    took = float(m.group(1))
                    break
            if launcher.poll() is not None:
                break
            time.sleep(2)
        res["game_took_s"] = took
        res["wall_to_title_s"] = round(time.time() - t0, 1)
        if took is None:
            res["error"] = "no 'Game took' line (crash or timeout)"
            return res
        time.sleep(a.settle)
        samples = []
        for _ in range(5):
            samples.append(rss_mb(pid))
            time.sleep(2)
        res["rss_mb"] = max((s for s in samples if s), default=None)
        res["heap"] = heap_mb(pid)
        txt = open(log, encoding="utf-8", errors="replace").read()
        res["log_errors"] = len(re.findall(r"/(ERROR|FATAL)\]", txt))
        return res
    finally:
        if pid:
            subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True)
        try:
            launcher.wait(30)
        except subprocess.TimeoutExpired:
            launcher.kill()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="+", default=["base", "g1"], choices=sorted(VARIANTS))
    ap.add_argument("--xmx", default="8G")
    ap.add_argument("--xms", default="2G")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--settle", type=int, default=45)
    ap.add_argument("--repeat", type=int, default=1)
    a = ap.parse_args()
    os.makedirs(os.path.join(ROOT, "_build", "profile"), exist_ok=True)
    rows = []
    for r in range(a.repeat):
        for name in a.variants:
            res = run(name, VARIANTS[name], a)
            res["round"] = r
            print("RESULT", json.dumps(res), flush=True)
            with open(os.path.join(ROOT, "_build", "profile", f"client_{name}_{r}.json"), "w", encoding="utf-8") as fh:
                json.dump(res, fh, indent=1)
            rows.append(res)
    print(f"{'variant':10} {'took_s':>7} {'rss_mb':>7} {'heap_used':>9} {'heap_comm':>9} {'errors':>6}")
    for x in rows:
        h = x.get("heap", {})
        print(f"{x['variant']:10} {x.get('game_took_s') or 0:7.1f} {x.get('rss_mb') or 0:7} {h.get('used', 0):9} "
              f"{h.get('committed', 0):9} {x.get('log_errors', -1):6}")


if __name__ == "__main__":
    main()
