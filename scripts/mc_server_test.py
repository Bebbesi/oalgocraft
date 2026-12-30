#!/usr/bin/env python3
"""Boot _server/ headless, optionally run console commands once it is ready, then stop and summarise the log.
  python scripts/mc_server_test.py [--cmd "say hi"]... [--wait 4] [--timeout 900] [--fresh]
"""
import argparse
import glob
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from bench_server_perf import kill_process_tree  # noqa: E402
from boot_lock import boot_lock  # noqa: E402
from jvm_flags import jdk_tool  # noqa: E402

S = os.path.join(ROOT, "_server")
_DONE_RE = re.compile(r"Done \(.*\)! For help")
_ERR_RE = re.compile(r"/(ERROR|FATAL)\]|Exception|Failed to load|Missing or unsupported mandatory dependencies|Mod File .* needs")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cmd", action="append", default=[])
    ap.add_argument("--wait", type=float, default=4.0, help="seconds between commands")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--fresh", action="store_true", help="delete world first")
    ap.add_argument("--grep", default="", help="print log lines matching this regex")
    ap.add_argument("--owner", default="lead", help="who holds the boot lock (for logs)")
    a = ap.parse_args(argv)

    with boot_lock(a.owner):
        if a.fresh:
            shutil.rmtree(os.path.join(S, "world"), ignore_errors=True)
        args_name = "win_args.txt" if os.name == "nt" else "unix_args.txt"
        args_matches = sorted(glob.glob(os.path.join(S, "libraries", "net", "neoforged", "neoforge", "*", args_name)))
        if not args_matches:
            sys.exit(f"NeoForge {args_name} not found under {S}; install NeoForge in _server/ first")
        args_file = args_matches[-1]
        java = jdk_tool("java") or "java"
        cmd = [java, "@user_jvm_args.txt", "@" + os.path.relpath(args_file, S), "nogui"]
        os.makedirs(os.path.join(ROOT, "_build", "logs"), exist_ok=True)
        logp = os.path.join(ROOT, "_build", "logs", time.strftime("server-%H%M%S.log"))
        p = subprocess.Popen(
            cmd, cwd=S, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            start_new_session=(os.name != "nt"),
        )
        q = queue.Queue()

        def _pump():
            try:
                for line in p.stdout:
                    q.put(line)
            finally:
                q.put(None)

        reader = threading.Thread(target=_pump, daemon=True)
        reader.start()
        lines, ready, stop_sent, t0, sent = [], False, False, time.time(), 0
        last_cmd = 0.0
        with open(logp, "w", encoding="utf-8") as log_fh:
            def record(line):
                lines.append(line)
                log_fh.write(line)
                log_fh.flush()

            def send(c):
                try:
                    p.stdin.write(c + "\n")
                    p.stdin.flush()
                    record(f"[test>] {c}\n")
                except OSError:
                    record(f"[test! failed to send] {c}\n")

            try:
                while time.time() - t0 < a.timeout:
                    try:
                        l = q.get(timeout=1)
                    except queue.Empty:
                        if not reader.is_alive() and q.empty():
                            break
                        l = "__idle__"
                    if l is None:
                        break
                    if l != "__idle__":
                        record(l)
                        if not ready and _DONE_RE.search(l):
                            ready, last_cmd = True, time.time() - a.wait
                    if ready and not stop_sent and time.time() - last_cmd >= a.wait:
                        if sent < len(a.cmd):
                            send(a.cmd[sent])
                            sent += 1
                            last_cmd = time.time()
                        else:
                            send("stop")
                            stop_sent = True
            finally:
                if p.stdin:
                    try:
                        p.stdin.close()
                    except OSError:
                        pass
                if p.poll() is None:
                    try:
                        p.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        kill_process_tree(p.pid)
                        try:
                            p.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            pass
                if p.stdout:
                    try:
                        p.stdout.close()
                    except OSError:
                        pass

        print(f"log: {logp}\nready={ready} exit={p.poll()} lines={len(lines)} elapsed={time.time()-t0:.0f}s")
        errs = [l.rstrip() for l in lines if _ERR_RE.search(l)]
        print(f"error-ish lines: {len(errs)}")
        for l in errs[:40]:
            print("  ", l[:300])
        if a.grep:
            grep_re = re.compile(a.grep)
            for l in lines:
                if grep_re.search(l):
                    print("  >", l.rstrip()[:300])
        if not ready:
            print("---- tail ----")
            print("".join(lines[-40:]))
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
