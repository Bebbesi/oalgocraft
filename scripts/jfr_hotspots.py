#!/usr/bin/env python3
"""Summarise a Java Flight Recorder file: where CPU/alloc/lock/GC/IO samples went, per method and per mod package.

  python scripts/jfr_hotspots.py _build/profile/<label>.jfr [--thread "Server thread"] [--event cpu] [--top 40]

Uses the JDK's own `jfr print --json` (no third-party tools). For very large recordings prefer
`jfr view hot-methods <file>` (JDK 21+, zero JSON overhead) or narrow with --begin/--end.
"self" counts samples whose top frame is the method; "total" counts samples with the method anywhere on the stack
(once per sample). Packages are grouped by their first --pkg-depth segments (default 3).
"""
import argparse
import collections
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jvm_flags import decode_output, jdk_tool  # noqa: E402

EVENT_PRESETS = {
    "cpu": "jdk.ExecutionSample",
    "alloc": "jdk.ObjectAllocationSample",
    "locks": "jdk.JavaMonitorWait,jdk.ThreadPark",
    "gc": "jdk.GCPhasePause",
    "io": "jdk.SocketRead,jdk.FileRead",
}
_PARK_FRAMES = (
    "jdk.internal.misc.Unsafe.park",
    "java.util.concurrent.locks.LockSupport.park",
    "java.lang.Object.wait",
)


def jfr_tool(java_exe=None, explicit=None):
    if explicit:
        return explicit
    return jdk_tool("jfr", java_exe) or "jfr"


def frame_name(f):
    if not isinstance(f, dict):
        return "?"
    m = f.get("method") or {}
    t = (m.get("type") or {}).get("name") or "?"
    return f"{t}.{m.get('name') or '?'}"


def package(name, depth=3):
    parts = name.split(".")
    return ".".join(parts[:depth]) if len(parts) > depth else name


def summarize_events(events, thread_filter="", pkg_depth=3, exclude_park=False):
    self_c = collections.Counter()
    total_c = collections.Counter()
    pkg_self = collections.Counter()
    pkg_total = collections.Counter()
    threads = collections.Counter()
    n = 0
    for e in events:
        if not isinstance(e, dict):
            continue
        v = e.get("values") or {}
        th_info = v.get("sampledThread") or v.get("eventThread") or {}
        th = th_info.get("javaName") or th_info.get("osName") or "?"
        threads[th] += 1
        if thread_filter and thread_filter not in th:
            continue
        frames = (v.get("stackTrace") or {}).get("frames") or []
        if not frames:
            continue
        names = [frame_name(f) for f in frames]
        if exclude_park and any(names[0].startswith(pf) for pf in _PARK_FRAMES):
            continue
        n += 1
        self_c[names[0]] += 1
        pkg_self[package(names[0], pkg_depth)] += 1
        for nm in set(names):
            total_c[nm] += 1
        for pk in {package(nm, pkg_depth) for nm in names}:
            pkg_total[pk] += 1
    return {
        "total_events": len(events),
        "filtered_events": n,
        "threads": threads,
        "self": self_c,
        "total": total_c,
        "pkg_self": pkg_self,
        "pkg_total": pkg_total,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--thread", default="", help="only samples from threads whose name contains this")
    ap.add_argument("--event", default="cpu", help="preset (cpu,alloc,locks,gc,io) or raw JFR event name(s)")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--depth", type=int, default=64)
    ap.add_argument("--pkg-depth", type=int, default=3)
    ap.add_argument("--exclude-park", action="store_true", help="skip samples parked in Unsafe/LockSupport/Object.wait")
    ap.add_argument("--begin", default="", help="optional jfr print --begin timestamp/duration")
    ap.add_argument("--end", default="", help="optional jfr print --end timestamp/duration")
    ap.add_argument("--jfr", default="", help="explicit path to jfr executable")
    ap.add_argument("--java", default="", help="java executable used to locate sibling jfr tool")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--format", choices=("text", "json"), default="text")
    a = ap.parse_args(argv)
    events_arg = EVENT_PRESETS.get(a.event, a.event)
    cmd = [jfr_tool(a.java or None, a.jfr or None), "print", "--json",
           "--stack-depth", str(a.depth), "--events", events_arg]
    if a.begin:
        cmd += ["--begin", a.begin]
    if a.end:
        cmd += ["--end", a.end]
    cmd.append(a.file)
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        sys.exit(f"jfr print timed out after {a.timeout}s (try --begin/--end or `jfr view hot-methods`)")
    stdout = decode_output(raw.stdout)
    stderr = decode_output(raw.stderr)
    if raw.returncode:
        sys.exit(stderr[:500] or f"jfr print exited with code {raw.returncode}")
    if not stdout.strip():
        events = []
    else:
        try:
            payload = json.loads(stdout)
        except ValueError as exc:
            sys.exit(f"invalid JSON from jfr print: {exc}")
        events = ((payload.get("recording") or {}).get("events") or []) if isinstance(payload, dict) else []
    s = summarize_events(events, a.thread, max(1, a.pkg_depth), a.exclude_park)
    n = s["filtered_events"]
    if a.format == "json":
        out = {
            "total_events": s["total_events"],
            "filtered_events": n,
            "thread_filter": a.thread,
            "events": events_arg,
            "threads": [{"name": t, "count": c} for t, c in s["threads"].most_common(12)],
            "top_self": [{"name": m, "count": c} for m, c in s["self"].most_common(a.top)],
            "top_total": [{"name": m, "count": c} for m, c in s["total"].most_common(a.top)],
            "pkg_self": [{"name": m, "count": c} for m, c in s["pkg_self"].most_common(a.top)],
            "pkg_total": [{"name": m, "count": c} for m, c in s["pkg_total"].most_common(a.top)],
        }
        print(json.dumps(out, indent=2))
        return 0
    print(f"{s['total_events']} samples, {n} after thread filter {a.thread!r} (events={events_arg})")
    print("\nThreads:")
    for t, c in s["threads"].most_common(12):
        print(f"  {c:7d} {100 * c / max(1, s['total_events']):5.1f}%  {t}")
    print("\nTop self:")
    for m, c in s["self"].most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")
    print("\nTop total (inclusive):")
    for m, c in s["total"].most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")
    print("\nPackages (self):")
    for m, c in s["pkg_self"].most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")
    print("\nPackages (inclusive):")
    for m, c in s["pkg_total"].most_common(a.top):
        print(f"  {c:7d} {100 * c / max(1, n):5.1f}%  {m}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
