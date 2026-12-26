#!/usr/bin/env python3
"""Summarise a Java Flight Recorder file: where the CPU samples went, per method and per mod package.

  python scripts/jfr_hotspots.py _build/profile/<label>.jfr [--thread "Server thread"] [--top 40]

Uses the JDK's own `jfr print --json` (no third-party tools). "self" counts samples whose top frame is the method;
"total" counts samples with the method anywhere on the stack (once per sample). Packages are grouped by their
first three segments (e.g. net.minecraft.world, com.simibubi.create) to show which mod spends the time.
"""
import argparse
import collections
import json
import os
import shutil
import subprocess
import sys


def jfr_tool():
    home = os.environ.get("JAVA_HOME")
    if home:
        for exe in ("jfr.exe", "jfr"):
            cand = os.path.join(home, "bin", exe)
            if os.path.exists(cand):
                return cand
    return shutil.which("jfr") or "jfr"


def frame_name(f):
    m = f.get("method", {})
    t = m.get("type", {}).get("name", "?")
    return f"{t}.{m.get('name', '?')}"


def package(name, depth=3):
    parts = name.split(".")
    return ".".join(parts[:depth]) if len(parts) > depth else name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--thread", default="", help="only samples from threads whose name contains this")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--depth", type=int, default=64)
    a = ap.parse_args()
    raw = subprocess.run([jfr_tool(), "print", "--json", "--stack-depth", str(a.depth), "--events", "jdk.ExecutionSample", a.file],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if raw.returncode:
        sys.exit(raw.stderr[:500])
    events = json.loads(raw.stdout)["recording"]["events"]
    self_c, total_c, pkg_total, threads = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    n = 0
    for e in events:
        v = e["values"]
        th = (v.get("sampledThread") or {}).get("javaName") or (v.get("sampledThread") or {}).get("osName") or "?"
        threads[th] += 1
        if a.thread and a.thread not in th:
            continue
        frames = (v.get("stackTrace") or {}).get("frames") or []
        if not frames:
            continue
        n += 1
        names = [frame_name(f) for f in frames]
        self_c[names[0]] += 1
        for nm in set(names):
            total_c[nm] += 1
        for pk in {package(nm) for nm in names}:
            pkg_total[pk] += 1
    print(f"{len(events)} samples, {n} after thread filter {a.thread!r}")
    print("\nThreads:")
    for t, c in threads.most_common(12):
        print(f"  {c:7d} {100 * c / max(1, len(events)):5.1f}%  {t}")
    print("\nTop self:")
    for m, c in self_c.most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")
    print("\nTop total (inclusive):")
    for m, c in total_c.most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")
    print("\nPackages (inclusive):")
    for m, c in pkg_total.most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")


if __name__ == "__main__":
    main()
