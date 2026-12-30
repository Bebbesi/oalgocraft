#!/usr/bin/env python3
"""Client start-up and memory A/B: launch the production client to the title screen, measure, close it.

Must run in the interactive desktop session (OpenGL), e.g. on the remote test PC:
  python scripts/itask.py wait benchc -- python -u scripts/bench_client.py --variants base g1 g1dyn

For each variant it starts scripts/launch_client.py, waits for ModernFix's "Game took N seconds to start" line in
the client log, lets the title screen settle, then records start time, process RSS (working set) and the
committed/used heap, and stops the client it started (by PID). Results: _build/profile/client_<variant>_<round>.json.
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
from bench_server_perf import kill_process_tree, parse_jcmd_heap_mb, process_rss_mb  # noqa: E402
from jvm_flags import client_args, decode_output, java_major, jdk_tool  # noqa: E402
from launch_client import real_java  # noqa: E402

VARIANT_NAMES = ("base", "g1", "g1dyn", "dyn")
_GAME_TOOK_RE = re.compile(r"Game took ([\d.]+) seconds to start")
_ERROR_RE = re.compile(r"/(ERROR|FATAL)\]")


def get_variants():
    """Build client benchmark variants lazily so importing this module spawns no subprocesses."""
    java = real_java()
    client_gc = client_args(java_major(java))
    return {
        "base": {"jvm": [], "mf": []},
        "g1": {"jvm": client_gc, "mf": []},
        "g1dyn": {"jvm": client_gc, "mf": ["mixin.perf.dynamic_resources=true"]},
        "dyn": {"jvm": [], "mf": ["mixin.perf.dynamic_resources=true"]},
    }, java


def rss_mb(pid):
    return process_rss_mb(pid)


def heap_mb(pid, jcmd_exe=None):
    if not pid:
        return {}
    exe = jcmd_exe or jdk_tool("jcmd") or "jcmd"
    try:
        raw = subprocess.run([exe, str(pid), "GC.heap_info"],
                             capture_output=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    used, committed = parse_jcmd_heap_mb(decode_output(raw))
    if used is None or committed is None:
        return {}
    return {"committed": committed, "used": used}


def _read_pid(pidf):
    try:
        with open(pidf, encoding="utf-8") as fh:
            text = fh.read().strip()
        return int(text) if text.isdigit() and int(text) > 0 else None
    except (OSError, ValueError):
        return None


def run(name, v, a, jcmd_exe=None):
    game = os.path.join(ROOT, "_client", "bench")
    log = os.path.join(game, "logs", "latest.log")
    try:
        if os.path.exists(log):
            os.remove(log)
    except OSError:
        pass
    pidf = os.path.join(ROOT, "_build", "client-Bench.pid")
    # Clear any stale PID file BEFORE launch so finally never kills a recycled unrelated OS PID.
    try:
        if os.path.exists(pidf):
            os.remove(pidf)
    except OSError:
        pass
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "launch_client.py"), "--user", "Bench", "--game-dir", game,
           "--xmx", a.xmx, "--xms", a.xms, "--plain-jvm"]
    for j in v["jvm"]:
        cmd += ["--jvm-arg=" + j]
    for m in v["mf"]:
        cmd += ["--modernfix", m]
    t0 = time.time()
    launcher = subprocess.Popen(
        cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=(os.name != "nt"),
    )
    res = {"variant": name, "jvm": v["jvm"], "modernfix": v["mf"], "xmx": a.xmx, "xms": a.xms}
    pid = None
    log_offset = 0
    tail_buf = ""
    try:
        took = None
        while time.time() - t0 < a.timeout:
            if pid is None:
                pid = _read_pid(pidf)
            if os.path.exists(log):
                try:
                    size = os.path.getsize(log)
                    if size < log_offset:
                        log_offset = 0
                        tail_buf = ""
                    with open(log, encoding="utf-8", errors="replace") as fh:
                        fh.seek(log_offset)
                        chunk = fh.read()
                        log_offset = fh.tell()
                    if chunk:
                        window = tail_buf + chunk
                        m = _GAME_TOOK_RE.search(window)
                        if m:
                            took = float(m.group(1))
                            break
                        tail_buf = window[-128:]
                except OSError:
                    pass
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
        res["heap"] = heap_mb(pid, jcmd_exe=jcmd_exe)
        try:
            with open(log, encoding="utf-8", errors="replace") as fh:
                res["log_errors"] = sum(1 for line in fh if _ERROR_RE.search(line))
        except OSError:
            res["log_errors"] = -1
        return res
    finally:
        if pid:
            kill_process_tree(pid)
        try:
            launcher.wait(timeout=30)
        except subprocess.TimeoutExpired:
            kill_process_tree(launcher.pid)
            try:
                launcher.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="+", default=["base", "g1"], choices=sorted(VARIANT_NAMES))
    ap.add_argument("--xmx", default="8G")
    ap.add_argument("--xms", default="2G")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--settle", type=int, default=45)
    ap.add_argument("--repeat", type=int, default=1)
    a = ap.parse_args(argv)
    if a.repeat < 1:
        ap.error("--repeat must be >= 1")
    if a.timeout <= 0:
        ap.error("--timeout must be > 0")
    if a.settle < 0:
        ap.error("--settle must be >= 0")
    variants, java = get_variants()
    jcmd_exe = jdk_tool("jcmd", java)
    os.makedirs(os.path.join(ROOT, "_build", "profile"), exist_ok=True)
    rows = []
    for r in range(a.repeat):
        for name in a.variants:
            try:
                res = run(name, variants[name], a, jcmd_exe=jcmd_exe)
            except Exception as exc:
                res = {"variant": name, "error": f"{type(exc).__name__}: {exc}"}
            res["round"] = r
            print("RESULT", json.dumps(res), flush=True)
            with open(os.path.join(ROOT, "_build", "profile", f"client_{name}_{r}.json"), "w", encoding="utf-8") as fh:
                json.dump(res, fh, indent=1)
            rows.append(res)
    print(f"{'variant':10} {'took_s':>7} {'rss_mb':>7} {'heap_used':>9} {'heap_comm':>9} {'errors':>6}")
    for x in rows:
        h = x.get("heap", {})
        took_s = f"{x['game_took_s']:7.1f}" if x.get("game_took_s") is not None else f"{'-':>7}"
        print(f"{x['variant']:10} {took_s} {x.get('rss_mb') or '-':>7} {h.get('used', '-'):>9} "
              f"{h.get('committed', '-'):>9} {x.get('log_errors', -1):6}")


if __name__ == "__main__":
    main()
