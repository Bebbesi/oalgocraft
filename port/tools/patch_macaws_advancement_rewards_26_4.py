#!/usr/bin/env python3
"""Fix 29 broken advancement rewards.recipes entries in Macaws-Suite-26.4.jar (MC 26.4).

Root cause:
  Seven advancement JSONs in `Macaws-Suite-26.4.jar` reference 29 recipe IDs
  that do not exist in the suite (or live `recipes.tsv`):
    - `mcwdoors/advancement/recipes/cherry.json`: `mcwdoors:cherry_waffle_door` (unregistered; remove)
    - `mcwdoors/advancement/recipes/pale_oak.json`: `mcwdoors:pale_oak_whispering_door` (unregistered; remove)
    - `mcwdoors/advancement/recipes/crimson.json`: `mcwdoors:crimson_bark_glass_door` -> `mcwdoors:crimson_stem_glass_door`
    - `mcwdoors/advancement/recipes/warped.json`: `mcwdoors:warped_bark_glass_door` -> `mcwdoors:warped_stem_glass_door`
    - `mcwlights/advancement/recipes/lamps_ceilings.json`: 16x `mcwlights:<color>_ceiling_lamp` -> `mcwlights:<color>_ceiling_light`
    - `mcwroofs/advancement/recipes/gutters.json`: `mcwroofs:rain_gutter` -> `mcwroofs:gutter`
    - `mcwstairs/advancement/recipes/deepslate.json`: 8x `mcwstairs:cobbled_deepslate_brick_<part>` -> `mcwstairs:cobbled_deepslate_<part>`

Every replacement recipe ID is verified to exist inside the JAR before rewriting.

Usage:
  python -B patch_macaws_advancement_rewards_26_4.py --check <jar_or_mods_dir>...
  python -B patch_macaws_advancement_rewards_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_macaws_advancement_rewards_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "Macaws-Suite-26.4.jar"

COLORS = (
    "white", "light_gray", "gray", "black", "brown", "red", "orange", "yellow",
    "lime", "green", "cyan", "light_blue", "blue", "purple", "magenta", "pink",
)
STAIR_PARTS = (
    "bulk_stairs", "compact_stairs", "loft_stairs", "skyline_stairs",
    "terrace_stairs", "railing", "balcony", "platform",
)

# entry -> (renames dict, removals tuple)
FIXES: dict[str, tuple[dict[str, str], tuple[str, ...]]] = {
    "data/mcwdoors/advancement/recipes/cherry.json": (
        {},
        ("mcwdoors:cherry_waffle_door",),
    ),
    "data/mcwdoors/advancement/recipes/pale_oak.json": (
        {},
        ("mcwdoors:pale_oak_whispering_door",),
    ),
    "data/mcwdoors/advancement/recipes/crimson.json": (
        {"mcwdoors:crimson_bark_glass_door": "mcwdoors:crimson_stem_glass_door"},
        (),
    ),
    "data/mcwdoors/advancement/recipes/warped.json": (
        {"mcwdoors:warped_bark_glass_door": "mcwdoors:warped_stem_glass_door"},
        (),
    ),
    "data/mcwlights/advancement/recipes/lamps_ceilings.json": (
        {f"mcwlights:{c}_ceiling_lamp": f"mcwlights:{c}_ceiling_light" for c in COLORS},
        (),
    ),
    "data/mcwroofs/advancement/recipes/gutters.json": (
        {"mcwroofs:rain_gutter": "mcwroofs:gutter"},
        (),
    ),
    "data/mcwstairs/advancement/recipes/deepslate.json": (
        {f"mcwstairs:cobbled_deepslate_brick_{p}": f"mcwstairs:cobbled_deepslate_{p}" for p in STAIR_PARTS},
        (),
    ),
}


def _recipe_ids(zf: zipfile.ZipFile) -> set[str]:
    out: set[str] = set()
    for name in zf.namelist():
        m = re.match(r"^data/([^/]+)/recipe/(.+)\.json$", name)
        if m:
            out.add(f"{m.group(1)}:{m.group(2)}")
    return out


def _compute_updates(jar: Path) -> tuple[dict[str, bytes], list[str]]:
    updates: dict[str, bytes] = {}
    pending: list[str] = []
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        recipes = _recipe_ids(zf)
        for entry, (renames, removals) in FIXES.items():
            if entry not in names:
                raise RuntimeError(f"Missing {entry} in {jar.name}")
            for old_id, new_id in renames.items():
                if old_id in recipes:
                    raise RuntimeError(f"Unexpected: source recipe {old_id} now exists in {jar.name}")
                if new_id not in recipes:
                    raise RuntimeError(f"Replacement recipe {new_id} missing from {jar.name}")
            for rem_id in removals:
                if rem_id in recipes:
                    raise RuntimeError(f"Unexpected: removed recipe {rem_id} now exists in {jar.name}")
            raw = zf.read(entry)
            obj = json.loads(raw.decode("utf-8"))
            rewards = obj.get("rewards", {})
            rec_list = rewards.get("recipes")
            if not isinstance(rec_list, list):
                raise RuntimeError(f"Unexpected rewards.recipes in {entry}")
            new_list: list[str] = []
            changed = False
            for rid in rec_list:
                if rid in removals:
                    changed = True
                    continue
                if rid in renames:
                    new_list.append(renames[rid])
                    changed = True
                else:
                    new_list.append(rid)
            if changed:
                rewards["recipes"] = new_list
                updates[entry] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                pending.append(entry)
    return updates, pending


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
    updates, pending = _compute_updates(jar)
    if not pending:
        print(f"OK {jar.name}: ALREADY_PATCHED")
        return 0
    if not apply:
        print(f"PENDING {jar.name}: {len(pending)} advancement file(s): {', '.join(pending)}")
        return 1
    pre = sha256_file(jar)
    rewrite_jar_atomic(jar, updates)
    verify_zip_integrity(jar)
    post = sha256_file(jar)
    print(f"PATCHED {jar.name}: {len(pending)} file(s) pre={pre} post={post}")
    return 0


def self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_macaws_adv_") as td:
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
    ap = argparse.ArgumentParser(description="Fix 29 broken advancement rewards.recipes in Macaws-Suite-26.4.jar.")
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
