#!/usr/bin/env python3
"""Run any heavy full-pack command (e.g. a full-pack client smoke test) while holding the global boot lock
used by mc_server_test.py, so only one full-pack Minecraft runs at a time.
   python scripts/boot_lock.py --owner branding -- gradlew.bat runClient
"""
import os, subprocess, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = os.path.join(ROOT, "_build", "mcboot.lock")
args = sys.argv[1:]; owner = "anon"
if args[:1] == ["--owner"]: owner, args = args[1], args[2:]
if args[:1] == ["--"]: args = args[1:]
if not args:
    sys.exit("usage: python scripts/boot_lock.py [--owner NAME] [--] <command> [args...]")
os.makedirs(os.path.dirname(LOCK), exist_ok=True)
token = f"{owner} pid={os.getpid()} t={time.time()}"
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
            if age > 1500: os.remove(LOCK); continue
            with open(LOCK, encoding="utf-8", errors="replace") as fh:
                holder = fh.read()
            print(f"[lock] waiting, held by: {holder} ({age:.0f}s)", flush=True)
        except FileNotFoundError: continue
        time.sleep(15)
try:
    sys.exit(subprocess.call(args, shell=os.name == "nt"))
finally:
    try:
        with open(LOCK, encoding="utf-8", errors="replace") as fh:
            if fh.read() == token:
                os.remove(LOCK)
    except FileNotFoundError:
        pass
