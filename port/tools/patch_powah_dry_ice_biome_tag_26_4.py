#!/usr/bin/env python3
"""Deterministic, idempotent JSON tag patcher for Powah-26.4.0-alpha.jar.

Fixes a dead legacy Forge biome tag in `data/powah/tags/worldgen/biome/has_dry_ice.json`:
  - `data/powah/neoforge/biome_modifier/dry_ice.json` adds `powah:dry_ice` ore gen
    to `#powah:has_dry_ice`.
  - `has_dry_ice.json` references `#forge:is_cold/overworld` (with `required: false`),
    which does not exist across any of the 124 MC 26.4 server mods.
  - Five mods (Abnormals-Suite, GlitchCore-Suite, KotlinAddons-Suite, Worldgen-Suite,
    goety) populate `#c:is_cold/overworld` instead.

This patch replaces `#forge:is_cold/overworld` with `#c:is_cold/overworld` while
preserving all other entries (e.g. `#c:icy`) and JSON formatting. No class bytecode
is modified.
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

TARGET_ENTRY = "data/powah/tags/worldgen/biome/has_dry_ice.json"
OLD_TAG = "#forge:is_cold/overworld"
NEW_TAG = "#c:is_cold/overworld"


def _entry_id(item: object) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, dict) and isinstance(item.get("id"), str):
        return item["id"]
    return None


def _count_tags(data: object) -> tuple[int, int]:
    if not isinstance(data, dict) or not isinstance(data.get("values"), list):
        raise RuntimeError(f"Unexpected tag JSON schema in {TARGET_ENTRY}")
    old_n = sum(1 for item in data["values"] if _entry_id(item) == OLD_TAG)
    new_n = sum(1 for item in data["values"] if _entry_id(item) == NEW_TAG)
    return old_n, new_n


def inspect_jar(jar_path: Path) -> str:
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            raise RuntimeError(f"{jar_path.name}: missing {TARGET_ENTRY}")
        raw = zf.read(TARGET_ENTRY).decode("utf-8-sig")
    data = json.loads(raw)
    old_n, new_n = _count_tags(data)
    if old_n == 0 and new_n == 1:
        return "patched"
    if old_n == 1 and new_n == 0:
        return "unpatched"
    raise RuntimeError(
        f"{jar_path.name}: unexpected tag counts in {TARGET_ENTRY} "
        f"({OLD_TAG}={old_n}, {NEW_TAG}={new_n})"
    )


def apply_jar(jar_path: Path) -> str:
    state = inspect_jar(jar_path)
    if state == "patched":
        return "ALREADY_PATCHED"
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw_bytes = zf.read(TARGET_ENTRY)
    bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    text = raw_bytes.decode("utf-8-sig")
    before = json.loads(text)
    old_n, new_n = _count_tags(before)
    if old_n != 1 or new_n != 0:
        raise RuntimeError(f"{jar_path.name}: unexpected precondition ({OLD_TAG}={old_n}, {NEW_TAG}={new_n})")
    updated_text, count = text.replace(f'"{OLD_TAG}"', f'"{NEW_TAG}"'), text.count(f'"{OLD_TAG}"')
    if count != 1:
        raise RuntimeError(f"{jar_path.name}: expected 1 quoted occurrence of {OLD_TAG}, got {count}")
    after = json.loads(updated_text)
    after_old, after_new = _count_tags(after)
    if after_old != 0 or after_new != 1:
        raise RuntimeError(f"{jar_path.name}: postcondition failed ({OLD_TAG}={after_old}, {NEW_TAG}={after_new})")
    expected_values = [
        NEW_TAG if v == OLD_TAG else ({**v, "id": NEW_TAG} if isinstance(v, dict) and v.get("id") == OLD_TAG else v)
        for v in before["values"]
    ]
    if after != {**before, "values": expected_values}:
        raise RuntimeError(f"{jar_path.name}: unexpected structural diff in {TARGET_ENTRY}")
    new_bytes = (b"\xef\xbb\xbf" if bom else b"") + updated_text.encode("utf-8")
    rewrite_jar_atomic(jar_path, {TARGET_ENTRY: new_bytes})
    return "PATCHED"


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="powah_dry_ice_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        pre_state = inspect_jar(a)
        r1 = apply_jar(a)
        h1 = sha256_file(a)
        r2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        post_state = inspect_jar(a)
        verify_zip_integrity(a)

        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            inspect_jar(neg)
        except RuntimeError:
            neg_ok = True

        # Verify no .class entries changed vs input
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(a, "r") as zout:
            in_cls = {n: zin.read(n) for n in zin.namelist() if n.endswith(".class")}
            out_cls = {n: zout.read(n) for n in zout.namelist() if n.endswith(".class")}
            classes_same = in_cls == out_cls
            dups = len(zout.namelist()) - len(set(zout.namelist()))

        ok = (
            post_state == "patched"
            and r2 == "ALREADY_PATCHED"
            and h1 == h2
            and h1 == hb
            and neg_ok
            and classes_same
            and dups == 0
        )
        print(
            f"SELF_TEST pre={pre_state} r1={r1} r2={r2} post={post_state} "
            f"IDEM={h1 == h2} DET={h1 == hb} NEG={neg_ok} CLASSES_SAME={classes_same} "
            f"dups={dups} sha256={h1[:12]}"
        )
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff all jars are already patched")
    mode.add_argument("--apply", action="store_true", help="Patch jars in place idempotently")
    mode.add_argument("--self-test", action="store_true", help="Run isolated self-test on a temp copy")
    parser.add_argument("jars", nargs="+", type=Path, help="Path(s) to Powah-26.4.0-alpha.jar")
    args = parser.parse_args(argv)

    if args.self_test:
        for jar in args.jars:
            rc = self_test(jar)
            if rc != 0:
                return rc
        return 0

    if args.check:
        ok = True
        for jar in args.jars:
            try:
                state = inspect_jar(jar)
            except (FileNotFoundError, RuntimeError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
                print(f"[ERROR] {jar}: {exc}", file=sys.stderr)
                return 2
            print(f"[{'OK' if state == 'patched' else 'NEEDS_PATCH'}] {jar}")
            if state != "patched":
                ok = False
        return 0 if ok else 1

    for jar in args.jars:
        status = apply_jar(jar)
        if inspect_jar(jar) != "patched":
            raise RuntimeError(f"{jar}: post-apply verification failed")
        print(f"[{status}] {jar} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
