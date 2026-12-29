#!/usr/bin/env python3
"""Checks that read the mod jars, for CI after `python scripts/ci_compile_jars.py --all`. Usage: python scripts/ci_jar_checks.py

- check_deps.py: no mandatory dependency is missing.
- check_bridge_recipes.py: every bridge recipe names fluids and chemicals that exist in the jars.
- check_ore_tags.py: no ores_in_ground stone/deepslate conflicts across the mod jars and KubeJS data.
"""
import os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(*args):
    p = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    print(p.stdout + p.stderr)
    return p


def main():
    failed = [
        args[0]
        for args in (
            ("scripts/check_deps.py", "mods"),
            ("scripts/check_bridge_recipes.py",),
            ("scripts/check_ore_tags.py", "--mods", "mods"),
        )
        if run(*args).returncode
    ]
    for f in failed:
        print(f"FAILED: {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
