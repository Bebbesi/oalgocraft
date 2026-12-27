#!/usr/bin/env python3
"""Boot _server/ headless, run /oalgocraft dump, measure the live heap after full GCs, stop, and save the numbers.

  python scripts/au_measure.py LABEL      # results in _build/profile/au_LABEL.json, dump copied to _build/au_LABEL_dump

JAVA_HOME picks the JDK (default: java on PATH); OALGO_EXTRA_JVM adds JVM flags after user_jvm_args.txt, for
example OALGO_EXTRA_JVM="-XX:+UseCompactObjectHeaders" (Java 25).

Used to compare the pack with and without Almost Unified (documentation/UNIFICATION.md): boot time to "Done",
recipe count from the dump, live heap after two `jcmd GC.run`, and the class/instance histogram head.
"""
import glob, json, os, re, shutil, subprocess, sys, threading, time, queue
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "_server")
label = sys.argv[1]
LOCK = os.path.join(ROOT, "_build", "mcboot.lock")
os.makedirs(os.path.dirname(LOCK), exist_ok=True)
token = f"au_measure pid={os.getpid()} t={time.time()}"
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
            if time.time() - os.path.getmtime(LOCK) > 1500: os.remove(LOCK); continue
        except FileNotFoundError: continue
        print("[lock] waiting", flush=True); time.sleep(15)
def _release_lock():
    try:
        with open(LOCK, encoding="utf-8", errors="replace") as fh:
            if fh.read() == token:
                os.remove(LOCK)
    except FileNotFoundError:
        pass
import atexit; atexit.register(_release_lock)
JH = os.environ.get("JAVA_HOME", "")
JAVA = os.path.join(JH, "bin", "java.exe") if JH and os.path.exists(os.path.join(JH, "bin", "java.exe")) else "java"
JCMD = os.path.join(JH, "bin", "jcmd.exe") if JAVA != "java" else "jcmd"
EXTRA = os.environ.get("OALGO_EXTRA_JVM", "").split()
args_name = "win_args.txt" if os.name == "nt" else "unix_args.txt"
args_matches = glob.glob(os.path.join(S, "libraries", "net", "neoforged", "neoforge", "*", args_name))
if not args_matches:
    sys.exit(f"NeoForge {args_name} not found under {S}; install NeoForge in _server/ first")
args_file = args_matches[0]
t0 = time.time()
p = subprocess.Popen([JAVA, "@user_jvm_args.txt", *EXTRA, "@" + os.path.relpath(args_file, S), "nogui"], cwd=S,
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                     encoding="utf-8", errors="replace", bufsize=1)
q, lines = queue.Queue(), []
threading.Thread(target=lambda: [q.put(l) for l in p.stdout] + [q.put(None)], daemon=True).start()
def wait_for(rx, timeout):
    end = time.time() + timeout
    while time.time() < end:
        try: l = q.get(timeout=1)
        except queue.Empty: continue
        if l is None: return None
        lines.append(l)
        if re.search(rx, l): return l
    return None
def send(c): p.stdin.write(c + "\n"); p.stdin.flush()
def jcmd(*a): return subprocess.run([JCMD, str(p.pid), *a], capture_output=True, text=True).stdout
res = {"label": label, "java": JAVA, "extra_jvm": EXTRA}
done = wait_for(r"Done \(.*\)! For help", 1200)
res["boot_s"] = round(time.time() - t0, 1); res["ready"] = bool(done)
if done:
    dump = os.path.join(S, "oalgocraft_dump")
    before = os.path.getmtime(os.path.join(dump, "recipes.tsv")) if os.path.exists(os.path.join(dump, "recipes.tsv")) else 0
    send("oalgocraft dump")
    end = time.time() + 300
    while time.time() < end and (not os.path.exists(os.path.join(dump, "recipes.tsv")) or os.path.getmtime(os.path.join(dump, "recipes.tsv")) <= before):
        wait_for(r"$^", 2)
    wait_for(r"$^", 20)
    for _ in range(2): jcmd("GC.run"); time.sleep(5)
    info = jcmd("GC.heap_info"); res["heap_info"] = info
    m = re.search(r"used (\d+)([KM])", info)
    res["live_heap_mb"] = (round(int(m.group(1)) / 1024) if m.group(2) == "K" else int(m.group(1))) if m else None
    hist = jcmd("GC.class_histogram").splitlines()
    res["histogram_head"] = hist[:30]
    tot = next((l for l in hist if l.strip().startswith("Total")), ""); res["histogram_total"] = tot.strip()
    with open(os.path.join(dump, "recipes.tsv"), encoding="utf-8") as fh:
        res["recipes"] = sum(1 for _ in fh) - 1
    with open(os.path.join(dump, "items.txt"), encoding="utf-8") as fh:
        res["items"] = sum(1 for _ in fh)
    out = os.path.join(ROOT, "_build", f"au_{label}_dump"); shutil.rmtree(out, ignore_errors=True); shutil.copytree(dump, out)
    send("stop")
try: p.wait(120)
except Exception: p.kill()
while True:
    try: l = q.get(timeout=1)
    except queue.Empty: break
    if l is None: break
    lines.append(l)
os.makedirs(os.path.join(ROOT, "_build", "profile"), exist_ok=True)
os.makedirs(os.path.join(ROOT, "_build", "logs"), exist_ok=True)
with open(os.path.join(ROOT, "_build", "logs", f"au_{label}.log"), "w", encoding="utf-8") as fh:
    fh.write("".join(lines))
res["errors"] = sum(1 for l in lines if re.search(r"/(ERROR|FATAL)\]", l))
with open(os.path.join(ROOT, "_build", "profile", f"au_{label}.json"), "w", encoding="utf-8") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps({k: v for k, v in res.items() if k not in ("heap_info", "histogram_head")}, indent=1))
