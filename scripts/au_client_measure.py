#!/usr/bin/env python3
"""Client memory A/B for Almost Unified: open a fresh copy of the RamBench singleplayer world, wait until JEI has
started, let it settle, force two full GCs and record the live heap, RSS, start and JEI times.

  python scripts/au_client_measure.py LABEL [--without-au] [--settle 60] [--xmx 8G] [--jvm-arg FLAG]
                                            [--teleports 2 --teleport-gap 90]

--without-au moves the Almost Unified jars out of mods/ for this run only (they are put back afterwards, also on
error), so both runs use the same pack otherwise. Runs in the interactive desktop session (OpenGL window).
Results: _build/profile/au_client_LABEL.json. Same procedure as RAM pass 3 (documentation/PERFORMANCE.md); without
--teleports every run loads the same chunks.

--teleports N is the load test: a datapack added to the world copy switches the player to spectator and moves them
3,000 blocks east N times, --teleport-gap seconds apart (new terrain each time), counted from world load. The GC log
(_build/logs/au_client_LABEL.gc.log) then gives the peak heap and any Full GC, and the run fails on an
OutOfMemoryError. JAVA_HOME picks the JDK; jvm_flags.py adds the flags that need Java 25.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from launch_client import real_java  # noqa: E402

GAME = os.path.join(ROOT, "_client", "game")
JCMD = os.path.join(os.path.dirname(real_java()), "jcmd.exe" if os.name == "nt" else "jcmd")
HOLD = os.path.join(ROOT, "_build", "au_off")


def jcmd(pid, *a):
    return subprocess.run([JCMD if os.path.exists(JCMD) else "jcmd", str(pid), *a], capture_output=True, text=True,
                          errors="replace").stdout


def rss_mb(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).WorkingSet64"],
                         capture_output=True, text=True).stdout.strip()
    return round(int(out) / 2**20) if out.isdigit() else None


def add_teleport_pack(save, n, gap):
    """Datapack: on load go spectator, then every `gap` seconds move 3,000 blocks east, n times."""
    root = os.path.join(save, "datapacks", "bench_tp")
    fn = os.path.join(root, "data", "bench", "function")
    os.makedirs(fn, exist_ok=True)
    os.makedirs(os.path.join(root, "data", "minecraft", "tags", "function"), exist_ok=True)
    json.dump({"pack": {"min_format": 129, "max_format": 129, "description": "au_client_measure teleports"}},
              open(os.path.join(root, "pack.mcmeta"), "w"))
    json.dump({"values": ["bench:load"]}, open(os.path.join(root, "data", "minecraft", "tags", "function", "load.json"), "w"))
    with open(os.path.join(fn, "load.mcfunction"), "w") as f:
        f.write(f"schedule function bench:tp1 {gap}s replace\n")
    for i in range(1, n + 1):
        with open(os.path.join(fn, f"tp{i}.mcfunction"), "w") as f:
            f.write("gamemode spectator @a\n")
            f.write(f"execute as @a at @s run tp @s ~3000 120 ~\n")
            f.write(f"tellraw @a \"[bench] teleport {i}\"\n")
            if i < n:
                f.write(f"schedule function bench:tp{i + 1} {gap}s replace\n")


def gc_summary(path, game_log=""):
    """Peak heap before a collection, the most left after one, the heap size, and the Full GCs the heap needed
    (G1 runs one only when it runs out of space) from -Xlog:gc. With the game log, the Full GCs are also split into
    "until JEI has started" and "from then until 60 s after the last teleport" (JVM uptime from the log's first line)."""
    pre, post, cap, fulls = [], [], [], []
    lines = []
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    for line in lines:
        m = re.search(r"\[([\d.]+)s\].*Pause (Young|Full|Remark|Cleanup).*?(\d+)M->(\d+)M\((\d+)M\)", line)
        if m:
            pre.append(int(m.group(3))); post.append(int(m.group(4))); cap.append(int(m.group(5)))
            if m.group(2) == "Full" and "Diagnostic Command" not in line:  # not the jcmd GC.run at the end
                fulls.append(float(m.group(1)))
    res = {"gc_peak_used_mb": max(pre, default=None), "gc_max_after_mb": max(post, default=None),
           "gc_max_heap_mb": max(cap, default=None), "gc_full_count": len(fulls), "gc_pauses": len(pre)}
    stamp = r"^\[\w+ (\d+:\d+:\d+\.\d+)\]"
    first = re.search(stamp, game_log)
    jei = re.search(stamp + r".*Starting JEI took", game_log, re.M)
    tps = re.findall(stamp + r".*\[bench\] teleport", game_log, re.M)
    if first and jei and tps:
        sec = lambda hms: (lambda h, m, x: h * 3600 + m * 60 + x)(*(float(v) for v in hms.split(":")))
        t0 = sec(first.group(1))
        jei_u, end_u = sec(jei.group(1)) - t0, sec(tps[-1]) - t0
        if jei_u < 0:
            jei_u += 86400
        if end_u < 0:
            end_u += 86400
        end_u += 60
        res["gc_full_until_jei"] = sum(f <= jei_u for f in fulls)
        res["gc_full_jei_to_last_teleport_60s"] = sum(jei_u < f <= end_u for f in fulls)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("label")
    ap.add_argument("--without-au", action="store_true")
    ap.add_argument("--settle", type=int, default=60)
    ap.add_argument("--timeout", type=int, default=1500)
    ap.add_argument("--xmx", default="8G")
    ap.add_argument("--jvm-arg", action="append", default=[], help="extra JVM flag (JAVA_HOME picks the JDK)")
    ap.add_argument("--teleports", type=int, default=0)
    ap.add_argument("--teleport-gap", type=int, default=90)
    a = ap.parse_args()
    moved, launcher, pid = [], None, None
    res = {"label": a.label, "almostunified": not a.without_au, "xmx": a.xmx, "java": real_java(),
           "jvm_args": a.jvm_arg}
    try:
        if a.without_au:
            os.makedirs(HOLD, exist_ok=True)
            for f in glob.glob(os.path.join(ROOT, "mods", "almostunified*.jar")):
                dst = os.path.join(HOLD, os.path.basename(f))
                shutil.move(f, dst); moved.append(dst)
        save = os.path.join(GAME, "saves", "AuBench")
        shutil.rmtree(save, ignore_errors=True)
        shutil.copytree(os.path.join(GAME, "saves", "RamBench"), save)
        gc_log = os.path.join(ROOT, "_build", "logs", f"au_client_{a.label}.gc.log")
        if a.teleports:
            add_teleport_pack(save, a.teleports, a.teleport_gap)
            if os.path.exists(gc_log):
                os.remove(gc_log)
            a.jvm_arg.append(f"-Xlog:gc:file={gc_log}:uptime")
            a.settle = max(a.settle, a.teleports * a.teleport_gap + 60)
        log = os.path.join(GAME, "logs", "latest.log")
        if os.path.exists(log):
            os.remove(log)
        pidf = os.path.join(ROOT, "_build", "client-AuBench.pid")
        t0 = time.time()
        launcher = subprocess.Popen([sys.executable, os.path.join(ROOT, "scripts", "launch_client.py"), "--user", "AuBench",
                                     "--world", "AuBench", "--xmx", a.xmx]
                                    + ["--jvm-arg=" + j for j in a.jvm_arg], cwd=ROOT,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while time.time() - t0 < a.timeout:
            if pid is None and os.path.exists(pidf):
                pid = int(open(pidf).read().strip() or 0) or None
            txt = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
            if moved and "almostunified" in txt.lower() and "Found mod file \"almostunified" in txt:
                raise SystemExit("Almost Unified still loaded in the run without it")
            m = re.search(r"Starting JEI took ([\d.]+) (milliseconds|seconds|minutes)", txt)
            if m:
                res["jei_s"] = round(float(m.group(1)) * {"milliseconds": 0.001, "seconds": 1, "minutes": 60}[m.group(2)], 2)
                g = re.search(r"Game took ([\d.]+) seconds to start", txt)
                res["game_took_s"] = float(g.group(1)) if g else None
                res["wall_to_jei_s"] = round(time.time() - t0, 1)
                break
            if launcher.poll() is not None:
                res["error"] = "client exited before JEI started"; return res
            time.sleep(3)
        else:
            res["error"] = "timeout"; return res
        time.sleep(a.settle)
        res["rss_mb"] = max(filter(None, (rss_mb(pid) for _ in range(3))), default=None)
        for _ in range(2):
            jcmd(pid, "GC.run"); time.sleep(5)
        info = jcmd(pid, "GC.heap_info")
        m = re.search(r"used (\d+)([KM])", info)
        res["live_heap_mb"] = (round(int(m.group(1)) / 1024) if m.group(2) == "K" else int(m.group(1))) if m else None
        hist = jcmd(pid, "GC.class_histogram").splitlines()
        res["histogram_total"] = next((l.strip() for l in hist if l.strip().startswith("Total")), "")
        res["histogram_head"] = hist[:25]
        res["rss_after_gc_mb"] = rss_mb(pid)
        txt = open(log, encoding="utf-8", errors="replace").read()
        if a.teleports:
            res.update(gc_summary(gc_log, txt))
            res["teleports_done"] = txt.count("[bench] teleport")
            res["out_of_memory"] = "OutOfMemoryError" in txt
        res["log_errors"] = len(re.findall(r"/(ERROR|FATAL)\]", txt))
        m = re.search(r"Loaded (\d+) recipes", txt)
        res["client_recipes"] = int(m.group(1)) if m else None
        shutil.copy(log, os.path.join(ROOT, "_build", "logs", f"au_client_{a.label}.log"))
        return res
    finally:
        if pid:
            subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True)
        if launcher is not None:
            try:
                launcher.wait(60)
            except subprocess.TimeoutExpired:
                launcher.kill()
        for f in moved:
            shutil.move(f, os.path.join(ROOT, "mods"))
        os.makedirs(os.path.join(ROOT, "_build", "profile"), exist_ok=True)
        with open(os.path.join(ROOT, "_build", "profile", f"au_client_{a.label}.json"), "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)
        print(json.dumps({k: v for k, v in res.items() if k != "histogram_head"}, indent=1), flush=True)


if __name__ == "__main__":
    main()
