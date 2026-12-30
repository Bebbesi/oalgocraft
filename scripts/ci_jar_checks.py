#!/usr/bin/env python3
"""Checks that read the mod jars, for CI after `python scripts/ci_compile_jars.py --all`. Usage: python scripts/ci_jar_checks.py

- check_deps.py: no mandatory dependency is missing.
- check_bridge_recipes.py: every bridge recipe names fluids and chemicals that exist in the jars.
- check_ore_tags.py: no ores_in_ground stone/deepslate conflicts across the mod jars and KubeJS data.
"""
import concurrent.futures, os, subprocess, sys, time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
CHECKS = (
    ("check_deps.py", "mods"),
    ("check_bridge_recipes.py",),
    ("check_ore_tags.py", "--mods", "mods"),
)


def run(*args):
    script = SCRIPT_DIR / args[0]
    t0 = time.perf_counter()
    p = subprocess.run(
        [sys.executable, str(script), *args[1:]],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    return args[0], p, time.perf_counter() - t0


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(CHECKS)) as pool:
        results = list(pool.map(lambda args: run(*args), CHECKS))
    failed = []
    for name, proc, elapsed in results:
        status = "FAIL" if proc.returncode else "PASS"
        print(f"=== {name} [{status} rc={proc.returncode}, {elapsed:.2f}s] ===", flush=True)
        if proc.stdout:
            sys.stdout.write(proc.stdout)
            if not proc.stdout.endswith("\n"):
                sys.stdout.write("\n")
            sys.stdout.flush()
        if proc.stderr:
            sys.stderr.write(proc.stderr)
            if not proc.stderr.endswith("\n"):
                sys.stderr.write("\n")
            sys.stderr.flush()
        if proc.returncode:
            failed.append(name)
    for f in failed:
        print(f"FAILED: {f}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
