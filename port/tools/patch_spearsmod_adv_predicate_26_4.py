#!/usr/bin/env python3
"""Fix legacy ItemPredicate 'tag' key in spearsmod stone_spear recipe advancement (MC 26.4).

Root cause:
  In MC 26.4 (`net.minecraft.advancements.predicates.ItemPredicate`), the legacy
  `"tag"` field no longer exists; only `"items"` (`Optional<HolderSet<Item>>`)
  is decoded. `QoL-Bundle-26.4.jar::data/spearsmod/advancement/recipes/combat/stone_spear.json`
  still specifies `{"tag": "minecraft:stone_tool_materials"}`, so the predicate
  silently ignores the tag filter.

Fix:
  Replace `{"tag": "minecraft:stone_tool_materials"}` with
  `{"items": "#minecraft:stone_tool_materials"}`.

Usage:
  python -B patch_spearsmod_adv_predicate_26_4.py --check <jar_or_mods_dir>...
  python -B patch_spearsmod_adv_predicate_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_spearsmod_adv_predicate_26_4.py --self-test <jar>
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

TARGET_JAR = "QoL-Bundle-26.4.jar"
ENTRY = "data/spearsmod/advancement/recipes/combat/stone_spear.json"
LEGACY_TAG = "minecraft:stone_tool_materials"
TAG_REF = f"#{LEGACY_TAG}"


def _transform(raw: bytes) -> tuple[bytes, bool]:
    obj = json.loads(raw.decode("utf-8"))
    items = (
        obj.get("criteria", {})
        .get("has_cobblestone", {})
        .get("conditions", {})
        .get("items")
    )
    if not isinstance(items, list):
        raise RuntimeError(f"Unexpected structure in {ENTRY}")
    changed = False
    has_new = False
    for entry in items:
        if not isinstance(entry, dict):
            continue
        if entry.get("tag") == LEGACY_TAG and "items" not in entry:
            entry.pop("tag")
            entry["items"] = TAG_REF
            changed = True
            has_new = True
        elif entry.get("items") == TAG_REF and "tag" not in entry:
            has_new = True
    if not changed and not has_new:
        raise RuntimeError(f"Expected tag or items predicate not found in {ENTRY}")
    if not changed:
        return raw, False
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
    with zipfile.ZipFile(jar, "r") as zf:
        if ENTRY not in zf.namelist():
            raise RuntimeError(f"Missing {ENTRY} in {jar.name}")
        raw = zf.read(ENTRY)
    updated, changed = _transform(raw)
    if not changed:
        print(f"OK {jar.name}: ALREADY_PATCHED")
        return 0
    if not apply:
        print(f"PENDING {jar.name}: {ENTRY} uses legacy 'tag' predicate")
        return 1
    pre = sha256_file(jar)
    rewrite_jar_atomic(jar, {ENTRY: updated})
    verify_zip_integrity(jar)
    post = sha256_file(jar)
    print(f"PATCHED {jar.name}: {ENTRY} pre={pre} post={post}")
    return 0


def self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_spearsmod_adv_") as td:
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
    ap = argparse.ArgumentParser(description="Fix legacy ItemPredicate 'tag' in spearsmod stone_spear advancement.")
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
