#!/usr/bin/env python3
"""Boot _server/ headless, optionally run console commands once it is ready, then stop and summarise the log.
  python scripts/mc_server_test.py [--cmd "say hi"]... [--wait 5] [--timeout 600] [--keep-world]
"""
import argparse, glob, os, re, subprocess, sys, threading, time, queue, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "_server")
ap = argparse.ArgumentParser()
ap.add_argument("--cmd", action="append", default=[])
ap.add_argument("--wait", type=float, default=4.0, help="seconds between commands")
ap.add_argument("--timeout", type=int, default=900)
ap.add_argument("--fresh", action="store_true", help="delete world first")
ap.add_argument("--grep", default="", help="print log lines matching this regex")
ap.add_argument("--owner", default="lead", help="who holds the boot lock (for logs)")
a = ap.parse_args()
# ---- global boot lock: only ONE full-pack server may run at a time (RAM + shared _server dir) ----
LOCK = os.path.join(ROOT, "_build", "mcboot.lock")
os.makedirs(os.path.dirname(LOCK), exist_ok=True)
token = f"{a.owner} pid={os.getpid()} t={time.time()}"
while True:
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            os.write(fd, token.encode("utf-8"))
        finally:
            os.close(fd)
        break
    except FileExistsError:
        try:
            age = time.time() - os.path.getmtime(LOCK)
            if age > 1500: os.remove(LOCK); continue   # stale (>25 min)
            with open(LOCK, encoding="utf-8", errors="replace") as fh:
                holder = fh.read()
            print(f"[lock] waiting, held by: {holder} ({age:.0f}s)", flush=True)
        except FileNotFoundError: continue
        time.sleep(15)
def _release_lock():
    try:
        with open(LOCK, encoding="utf-8", errors="replace") as fh:
            if fh.read() == token:
                os.remove(LOCK)
    except FileNotFoundError:
        pass
import atexit; atexit.register(_release_lock)
if a.fresh: shutil.rmtree(os.path.join(S, "world"), ignore_errors=True)
args_name = "win_args.txt" if os.name == "nt" else "unix_args.txt"
args_matches = glob.glob(os.path.join(S, "libraries", "net", "neoforged", "neoforge", "*", args_name))
if not args_matches:
    sys.exit(f"NeoForge {args_name} not found under {S}; install NeoForge in _server/ first")
args_file = args_matches[0]
cmd = ["java", "@user_jvm_args.txt", "@" + os.path.relpath(args_file, S), "nogui"]
os.makedirs(os.path.join(ROOT, "_build", "logs"), exist_ok=True)
logp = os.path.join(ROOT, "_build", "logs", time.strftime("server-%H%M%S.log"))
p = subprocess.Popen(cmd, cwd=S, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
q = queue.Queue()
def _pump():
    for l in p.stdout: q.put(l)
    q.put(None)
threading.Thread(target=_pump, daemon=True).start()
lines, ready, t0, sent = [], False, time.time(), 0
def send(c):
    try:
        p.stdin.write(c + "\n"); p.stdin.flush(); lines.append(f"[test>] {c}\n")
    except OSError:
        lines.append(f"[test! failed to send] {c}\n")
last_cmd = 0
try:
    while time.time() - t0 < a.timeout:
        try: l = q.get(timeout=1)
        except queue.Empty: l = "__idle__"
        if l is None: break
        if l != "__idle__":
            lines.append(l)
            if not ready and re.search(r"Done \(.*\)! For help", l): ready, last_cmd = True, time.time() - a.wait
        if ready and sent < len(a.cmd) and time.time() - last_cmd >= a.wait:
            send(a.cmd[sent]); sent += 1; last_cmd = time.time()
        if ready and sent >= len(a.cmd) and time.time() - last_cmd >= a.wait:
            send("stop"); sent += 1; last_cmd = time.time() + 1e9
finally:
    if p.stdin:
        try: p.stdin.close()
        except OSError: pass
    if p.poll() is None:
        try: p.wait(30)
        except Exception: p.kill()
    with open(logp, "w", encoding="utf-8") as fh:
        fh.write("".join(lines))
txt = "".join(lines)
print(f"log: {logp}\nready={ready} exit={p.poll()} lines={len(lines)} elapsed={time.time()-t0:.0f}s")
errs = [l.rstrip() for l in lines if re.search(r"/(ERROR|FATAL)\]|Exception|Failed to load|Missing or unsupported mandatory dependencies|Mod File .* needs", l)]
print(f"error-ish lines: {len(errs)}")
for l in errs[:40]: print("  ", l[:300])
if a.grep:
    for l in lines:
        if re.search(a.grep, l): print("  >", l.rstrip()[:300])
if not ready: print("---- tail ----"); print("".join(lines[-40:]))
