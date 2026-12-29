#!/usr/bin/env python3
"""Prepare _server/ (a throwaway dedicated test server) from the pack: hard-links server-side jars, junctions config dirs."""
import json, os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "_server")
lock = json.load(open(os.path.join(ROOT, "scripts", "modlist.lock.json"), encoding="utf-8"))
os.makedirs(os.path.join(S, "mods"), exist_ok=True)
want = {m["filename"] for m in lock["mods"] if m["server_side"] != "unsupported"}
extra = [f for f in os.listdir(os.path.join(ROOT, "mods")) if f.endswith(".jar") and f not in {m["filename"] for m in lock["mods"]} and not f.startswith("oalgocraft-client")]  # client-only branding mod never goes on the server
# OALGO_TRIAL_MODS=<folder>: jars under evaluation (e.g. _build/trial_mods) join this test server only; they are
# removed again by the next setup without the variable, and never enter mods/ or the release archives.
trial_dir = os.environ.get("OALGO_TRIAL_MODS", "")
trial = {f: os.path.join(trial_dir, f) for f in (os.listdir(trial_dir) if trial_dir else []) if f.endswith(".jar")}
for f in os.listdir(os.path.join(S, "mods")):
    if f not in want and f not in extra and f not in trial: os.remove(os.path.join(S, "mods", f))
for f in list(want) + extra:
    d = os.path.join(S, "mods", f)
    if f in extra and os.path.exists(d): os.remove(d)   # locally built jars get rebuilt in place: always relink
    if not os.path.exists(d): os.link(os.path.join(ROOT, "mods", f), d)
for f, src in trial.items():
    d = os.path.join(S, "mods", f)
    if os.path.exists(d): os.remove(d)
    os.link(src, d)
if trial:
    print("trial mods on the test server:", ", ".join(sorted(trial)))
for name in ("config", "defaultconfigs", "kubejs"):
    src, dst = os.path.join(ROOT, name), os.path.join(S, name)
    os.makedirs(src, exist_ok=True)
    if not os.path.exists(dst):
        subprocess.run(["cmd", "/c", "mklink", "/J", dst, src], check=True, stdout=subprocess.DEVNULL)
with open(os.path.join(S, "eula.txt"), "w", encoding="utf-8") as fh:
    fh.write("eula=true\n")
props = os.path.join(S, "server.properties")
if not os.path.exists(props):
    with open(props, "w", encoding="utf-8") as fh:
        fh.write("online-mode=false\nmotd=OalgoCraft test server\nview-distance=6\nsimulation-distance=6\nspawn-protection=0\nenable-rcon=true\nrcon.port=25575\nrcon.password=oalgotest\nlevel-seed=oalgocraft\n")
with open(props, encoding="utf-8") as fh:
    text = fh.read()
if not re.search(r"(?m)^allow-flight=true\r?$", text):   # flight items (jetpacks, spells) and void teleports otherwise get players kicked
    text = re.sub(r"(?m)^allow-flight=.*\n?", "", text)
    text = text.rstrip("\n") + "\nallow-flight=true\n"
    with open(props, "w", encoding="utf-8") as fh:
        fh.write(text)
if not re.search(r"(?m)^max-tick-time=180000\r?$", text):   # Biolith's first-chunk feature indexing can block a tick for 30-50 s (see package.py)
    text = re.sub(r"(?m)^max-tick-time=.*\n?", "", text)
    text = text.rstrip("\n") + "\nmax-tick-time=180000\n"
    with open(props, "w", encoding="utf-8") as fh:
        fh.write(text)
if not re.search(r"(?m)^pause-when-empty-seconds=0\r?$", text):   # pausing empty servers skips VS2 POST_TICK_* stages and crashes on next tick
    text = re.sub(r"(?m)^pause-when-empty-seconds=.*\n?", "", text)
    text = text.rstrip("\n") + "\npause-when-empty-seconds=0\n"
    with open(props, "w", encoding="utf-8") as fh:
        fh.write(text)
# Storage settings the benchmarks compare (OALGO_PROPS="region-file-compression=lz4;sync-chunk-writes=false").
# Unset keys go back to the pack defaults so one benchmark never leaks into the next.
managed = {"region-file-compression": "deflate", "sync-chunk-writes": "true", "difficulty": "normal"}
managed.update(dict(kv.split("=", 1) for kv in os.environ.get("OALGO_PROPS", "").split(";") if "=" in kv))
with open(props, encoding="utf-8") as fh:
    text = fh.read()
for k, v in managed.items():
    text = re.sub(rf"(?m)^{re.escape(k)}=.*\n?", "", text)
    text = text.rstrip("\n") + f"\n{k}={v}\n"
with open(props, "w", encoding="utf-8") as fh:
    fh.write(text)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jvm_flags import java_major, user_jvm_args_text
# OALGO_JVM_PROFILE / OALGO_XMS / OALGO_XMX let the benchmarks compare JVM setups (see scripts/jvm_flags.py).
# The test scripts start the server with `java` from PATH; OALGO_JAVA_MAJOR overrides the detected version.
profile = os.environ.get("OALGO_JVM_PROFILE", "zgc")
open(os.path.join(S, "user_jvm_args.txt"), "w").write(
    user_jvm_args_text(profile, int(os.environ.get("OALGO_XMS", "6")), int(os.environ.get("OALGO_XMX", "8")),
                       int(os.environ.get("OALGO_JAVA_MAJOR") or java_major("java"))))
print("server prepared:", len(want) + len(extra), "jars, JVM profile", profile)
