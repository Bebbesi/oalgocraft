#!/usr/bin/env python3
"""A/B benchmark of the dedicated server: for each JVM profile boot _server/ on a fresh world (same seed), pre-generate
the same square with Chunky through profile_server.py, record boot time, chunks/s, MSPT, GC pauses and memory,
then stop the server. Results: _build/profile/bench_<label>.json and a table on stdout.

  python scripts/bench_server.py --profiles plain:2:4 g1:2:6 g1fixed:6:6 zgc:6:6 [--radius 320] [--tag x]

Each profile is name:xms_gb:xmx_gb (see scripts/jvm_flags.py). Only one full-pack server runs at a time
(mc_server_test.py's boot lock), and only the server this script started is stopped.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from bench_server_perf import kill_process_tree  # noqa: E402
from jvm_flags import decode_output  # noqa: E402
from rcon import Rcon  # noqa: E402


def wait_rcon(proc, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            return None
        try:
            with Rcon() as r:
                if "players online" in r.cmd("list"):
                    return True, round(time.time() - t0, 1)
        except OSError:
            pass
        time.sleep(3)
    return None


def profile(label, a):
    try:
        p = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "profile_server.py"), "--label", label, "--radius", str(a.radius),
             "--center", str(a.center[0]), str(a.center[1]), "--timeout", str(a.gen_timeout), "--jfr", a.jfr],
            capture_output=True, timeout=a.gen_timeout + 600,
        )
    except subprocess.TimeoutExpired:
        return {"error": f"profile_server.py timed out after {a.gen_timeout + 600}s"}
    stdout = decode_output(p.stdout)
    stderr = decode_output(p.stderr)
    m = re.search(r"^SUMMARY (.*)$", stdout, re.M)
    return json.loads(m.group(1)) if m else {"error": (stdout + stderr)[-500:]}


def region_mb():
    d = os.path.join(ROOT, "_server", "world", "region")
    if not os.path.isdir(d):
        return None
    total = 0
    with os.scandir(d) as it:
        for entry in it:
            try:
                if entry.is_file():
                    total += entry.stat().st_size
            except OSError:
                continue
    return round(total / 2**20, 1)


# Four 16x16-chunk blocks inside the generated square (chunks -20..19), clear of the spawn chunks around 0,0.
LOAD_BLOCKS = [(-20, -20), (4, -20), (-20, 4), (4, 4)]
BENCH_PACK = "oalgobench"


def write_bench_pack():
    """A throwaway datapack in the benchmark world: count_<i> counts the loaded chunks of block i in one tick.
    Polling 256 chunks one RCON command at a time would take longer than loading them (each command waits for
    the server thread)."""
    d = os.path.join(ROOT, "_server", "world", "datapacks", BENCH_PACK)
    fn = os.path.join(d, "data", BENCH_PACK, "function")
    os.makedirs(fn, exist_ok=True)
    with open(os.path.join(d, "pack.mcmeta"), "w", encoding="utf-8") as fh:
        json.dump({"pack": {"min_format": 129, "max_format": 129, "description": "OalgoCraft chunk-loading benchmark"}}, fh)
    with open(os.path.join(fn, "setup.mcfunction"), "w", encoding="utf-8") as fh:
        fh.write("scoreboard objectives add oalgo_bench dummy\n")
    for i, (bx, bz) in enumerate(LOAD_BLOCKS):
        lines = ["scoreboard players set #n oalgo_bench 0"]
        # "execute if loaded" passes only for entity-ticking chunks whose entities are loaded; during the load test
        # (no player online) it never passed, so it counted nothing. A block test needs only a FULL chunk: on an unloaded chunk it throws "That position is not
        # loaded", and the function just skips that line. structure_void never generates at y=64, so a loaded
        # chunk always counts.
        lines += [f"execute unless block {cx * 16 + 8} 64 {cz * 16 + 8} minecraft:structure_void run scoreboard players add #n oalgo_bench 1"
                  for cx in range(bx, bx + 16) for cz in range(bz, bz + 16)]
        with open(os.path.join(fn, f"count_{i}.mcfunction"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def load_test(r, timeout=300):
    """Time loading chunks that are on disk and not in memory: force-load a 16x16 block, then count its loaded
    chunks (bench datapack) every 100 ms until all 256 are loaded. Chunky can't do this: it skips existing chunks."""
    setup = r.cmd(f"function {BENCH_PACK}:setup")
    if re.search(r"Unknown|Can't find|Incorrect", setup):  # vanilla answers "Running function ..." on success
        return {"error": "benchmark datapack not loaded: " + setup.strip()[:120]}
    times = []
    try:
        for i, (bx, bz) in enumerate(LOAD_BLOCKS):
            x0, z0, x1, z1 = bx * 16, bz * 16, (bx + 15) * 16, (bz + 15) * 16
            t0 = time.time()
            r.cmd(f"forceload add {x0} {z0} {x1} {z1}")
            n = 0
            while time.time() - t0 < timeout:
                r.cmd(f"function {BENCH_PACK}:count_{i}")
                m = re.search(r"has (\d+)", r.cmd("scoreboard players get #n oalgo_bench"))
                n = int(m.group(1)) if m else 0
                if n >= 256:
                    break
                time.sleep(0.1)
            times.append(round(time.time() - t0, 2) if n >= 256 else None)
            r.cmd(f"forceload remove {x0} {z0} {x1} {z1}")
    finally:
        try:
            r.cmd("forceload remove all")
        except OSError:
            pass
    ok = [t for t in times if t is not None]
    return {"block_seconds": times, "chunks": 256 * len(ok),
            "chunks_per_second": round(256 * len(ok) / sum(ok), 1) if ok else None}


def run_one(name, xms, xmx, a):
    label = f"{a.tag}{name}_{xms}_{xmx}"
    env = dict(os.environ, OALGO_JVM_PROFILE=name, OALGO_XMS=str(xms), OALGO_XMX=str(xmx), OALGO_PROPS=a.props)
    subprocess.run([PY, os.path.join(ROOT, "scripts", "setup_test_server.py")], env=env, check=True, timeout=300)
    t0 = time.time()
    res = {"label": label, "profile": name, "xms": xms, "xmx": xmx, "props": a.props}

    def start(fresh, suffix):
        with open(os.path.join(ROOT, "_build", "profile", f"bench_{label}{suffix}.server.out"), "w", encoding="utf-8") as out:
            cmd = [PY, "-u", os.path.join(ROOT, "scripts", "mc_server_test.py"), "--owner", "bench",
                   "--timeout", str(a.boot_timeout + a.gen_timeout + 600), "--wait", str(a.gen_timeout + 300), "--cmd", "list"]
            proc = subprocess.Popen(
                cmd + (["--fresh"] if fresh else []), stdout=out, stderr=subprocess.STDOUT,
                env=env, start_new_session=(os.name != "nt"),
            )
        return proc

    def stop(proc):
        try:
            with Rcon() as r:
                r.cmd("stop")
        except (OSError, RuntimeError, SystemExit):
            pass
        try:
            proc.wait(timeout=300)
        except subprocess.TimeoutExpired:
            # mc_server_test.py and the server JVM it started (its child): only this run's own process tree
            kill_process_tree(proc.pid)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass

    proc = start(True, "")
    try:
        got = wait_rcon(proc, a.boot_timeout)
        if not got:
            res["error"] = "server did not come up"
            kill_process_tree(proc.pid)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
            return res
        res["boot_to_rcon_s"] = got[1]
        time.sleep(a.settle)
        res.update(profile(label, a))
        # chunk writing: flush everything still dirty (sync-chunk-writes decides whether each write is fsynced)
        t = time.time()
        with Rcon() as r:
            r.cmd("save-all flush")
        res["save_flush_s"] = round(time.time() - t, 2)
    finally:
        stop(proc)
    res["region_mb"] = region_mb()
    if a.load_pass:
        # restart on the same world: the chunks are on disk and none is in the server's memory
        write_bench_pack()
        proc = start(False, "_load")
        try:
            got = wait_rcon(proc, a.boot_timeout)
            if got:
                time.sleep(a.settle)
                with Rcon() as r:
                    res["load"] = load_test(r)
            else:
                kill_process_tree(proc.pid)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
                res["load"] = {"error": "server did not come up for the load pass"}
        except (OSError, RuntimeError) as e:
            res["load"] = {"error": repr(e)}
        finally:
            stop(proc)
    res["total_s"] = round(time.time() - t0, 1)
    with open(os.path.join(ROOT, "_build", "profile", f"bench_{label}.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", nargs="+", required=True)
    ap.add_argument("--radius", type=int, default=320)
    ap.add_argument("--center", type=int, nargs=2, default=(0, 0))
    ap.add_argument("--boot-timeout", type=int, default=900)
    ap.add_argument("--gen-timeout", type=int, default=1800)
    ap.add_argument("--settle", type=int, default=20, help="seconds to idle after boot before generating")
    ap.add_argument("--jfr", default="default")
    ap.add_argument("--tag", default="")
    ap.add_argument("--props", default="", help='server.properties overrides, e.g. "region-file-compression=lz4"')
    ap.add_argument("--load-pass", action="store_true",
                    help="restart and time loading 1,024 generated chunks with forceload (see load_test)")
    a = ap.parse_args()
    os.makedirs(os.path.join(ROOT, "_build", "profile"), exist_ok=True)
    rows = []
    for spec in a.profiles:
        parts = spec.split(":")
        if len(parts) == 1:
            name, xms, xmx = parts[0], "2", "6"
        elif len(parts) == 3:
            name, xms, xmx = parts
        else:
            ap.error(f"invalid profile spec {spec!r}: expected name or name:xms_gb:xmx_gb")
        try:
            xms_gb, xmx_gb = int(xms), int(xmx)
        except ValueError:
            ap.error(f"invalid heap sizes in profile spec {spec!r}: expected integers")
        if xms_gb <= 0 or xmx_gb <= 0:
            ap.error(f"invalid heap sizes in profile spec {spec!r}: must be >= 1 GB")
        res = run_one(name, xms_gb, xmx_gb, a)
        rows.append(res)
        print("RESULT " + json.dumps(res), flush=True)
    print(f"\n{'profile':22} {'boot s':>7} {'chunks/s':>9} {'mspt med':>9} {'mspt max':>9} {'gc max ms':>9} "
          f"{'gc p99':>7} {'heap MB':>8} {'RSS MB':>7}")
    for r in rows:
        gc = r.get("gc") or {}
        load_note = ""
        if r.get("load"):
            load_note = (f", load ERROR {r['load']['error'][:60]}" if r["load"].get("error")
                         else f", load {r['load'].get('chunks_per_second')} c/s")
        print(f"{r['label']:22} {r.get('boot_to_rcon_s', '-')!s:>7} {r.get('chunks_per_second', '-')!s:>9} "
              f"{r.get('median_mspt', '-')!s:>9} {r.get('max_mspt', '-')!s:>9} {gc.get('max', '-')!s:>9} "
              f"{gc.get('p99', '-')!s:>7} {r.get('peak_heap_mb', '-')!s:>8} {r.get('peak_rss_mb', '-')!s:>7}"
              + f"  flush {r.get('save_flush_s')} s, region {r.get('region_mb')} MB"
              + load_note
              + (f"  ERROR {r['error'][:80]}" if r.get("error") else ""))


if __name__ == "__main__":
    main()
