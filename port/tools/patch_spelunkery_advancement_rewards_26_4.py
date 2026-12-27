#!/usr/bin/env python3
"""Remove missing spelunkery:handheld_compactor recipe reward in Supplementaries-Suite-26.4.jar.

Root cause:
  `data/spelunkery/advancement/recipes/raw_magnetite.json` lists
  `"spelunkery:handheld_compactor"` in `rewards.recipes`, although no
  `data/spelunkery/recipe/handheld_compactor.json` exists in the suite or in
  live `oalgocraft_dump/recipes.tsv`.

Fix:
  Remove `"spelunkery:handheld_compactor"` from `rewards.recipes` (verifying
  that `data/spelunkery/recipe/handheld_compactor.json` is absent from the JAR).

Usage:
  python -B patch_spelunkery_advancement_rewards_26_4.py --check <jar_or_mods_dir>...
  python -B patch_spelunkery_advancement_rewards_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_spelunkery_advancement_rewards_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "Supplementaries-Suite-26.4.jar"
ENTRY = "data/spelunkery/advancement/recipes/raw_magnetite.json"
DEAD_RECIPE = "spelunkery:handheld_compactor"
DEAD_RECIPE_FILE = "data/spelunkery/recipe/handheld_compactor.json"


def _compute_update(jar: Path) -> tuple[bytes | None, bool]:
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        if ENTRY not in names:
            raise RuntimeError(f"Missing {ENTRY} in {jar.name}")
        if DEAD_RECIPE_FILE in names:
            raise RuntimeError(f"Unexpected: {DEAD_RECIPE_FILE} exists in {jar.name}")
        raw = zf.read(ENTRY)
    obj = json.loads(raw.decode("utf-8"))
    rewards = obj.get("rewards", {})
    rec_list = rewards.get("recipes")
    if not isinstance(rec_list, list):
        raise RuntimeError(f"Unexpected rewards.recipes in {ENTRY}")
    if DEAD_RECIPE not in rec_list:
        return None, False
    rewards["recipes"] = [r for r in rec_list if r != DEAD_RECIPE]
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8"), True


def resolve_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            found.append(p)
    return found


def process_jar(jar: Path, apply: bool) -> int:
    updated, changed = _compute_update(jar)
    if not changed:
        print(f"OK {jar.name}: ALREADY_PATCHED")
        return 0
    if not apply:
        print(f"PENDING {jar.name}: {ENTRY} still rewards missing {DEAD_RECIPE}")
        return 1
    assert updated is not None
    pre = sha256_file(jar)
    rewrite_jar_atomic(jar, {ENTRY: updated})
    verify_zip_integrity(jar)
    post = sha256_file(jar)
    print(f"PATCHED {jar.name}: {ENTRY} pre={pre} post={post}")
    return 0


def self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_spelunkery_adv_") as td:
        c1 = Path(td) / "run1.jar"
        c2 = Path(td) / "run2.jar"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert process_jar(c1, False) == 1, "Expected --check to fail on unpatched copy"
        assert process_jar(c1, True) == 0
        h1 = sha256_file(c1)
        assert process_jar(c1, False) == 0, "Expected --check to pass after apply"
        assert process_jar(c1, True) == 0
        assert sha256_file(c1) == h1, "Not idempotent!"
        assert process_jar(c2, True) == 0
        assert sha256_file(c2) == h1, "Not deterministic!"
        print(f"SELF_TEST PASS: IDEM=True DET=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Remove missing handheld_compactor reward in Supplementaries-Suite-26.4.jar.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.paths)
    if not jars:
        print(f"No {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jars[0])
    rc = 0
    for jar in jars:
        if process_jar(jar, args.apply) != 0:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
