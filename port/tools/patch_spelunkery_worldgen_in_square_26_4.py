#!/usr/bin/env python3
"""Deterministic, idempotent JSON patcher for Supplementaries-Suite-26.4.jar.

Fixes `Detected setBlock in a far chunk` warnings from `spelunkery:diamond_ore_lava`
and 4 sibling Spelunkery placed features:
  - `data/spelunkery/worldgen/placed_feature/diamond_ore_lava.json`
  - `data/spelunkery/worldgen/placed_feature/large_coal_vein.json`
  - `data/spelunkery/worldgen/placed_feature/large_lapis_vein.json`
  - `data/spelunkery/worldgen/placed_feature/ore_aquifer.json`
  - `data/spelunkery/worldgen/placed_feature/sulfur_patch.json`

Root cause:
  Each placed feature combines BOTH `minecraft:in_square` (+0..15 X/Z) AND
  `minecraft:count_on_every_layer` (which itself adds `random.nextInt(16)` to X/Z),
  pushing placement origins up to +30 blocks (`cx+1`) so `ScatteredOreFeature` /
  vein offsets spill into `cx+2` (outside the 1-chunk WorldGenRegion write radius).

Fix:
  Removes `{"type": "minecraft:in_square"}` from the `placement` array of those 5
  placed_feature JSON files.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Supplementaries-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_ENTRIES = (
    "data/spelunkery/worldgen/placed_feature/diamond_ore_lava.json",
    "data/spelunkery/worldgen/placed_feature/large_coal_vein.json",
    "data/spelunkery/worldgen/placed_feature/large_lapis_vein.json",
    "data/spelunkery/worldgen/placed_feature/ore_aquifer.json",
    "data/spelunkery/worldgen/placed_feature/sulfur_patch.json",
)


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nio = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nio.compress_type = (
                    zipfile.ZIP_STORED if zi.filename.endswith(".jar") else zi.compress_type
                )
                nio.external_attr = zi.external_attr
                zout.writestr(nio, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _inspect_and_patch_json(raw: bytes, entry: str) -> bytes | None:
    obj = json.loads(raw.decode("utf-8"))
    placement = obj.get("placement")
    if not isinstance(placement, list):
        raise RuntimeError(f"Unexpected JSON structure (no placement list) in {entry}")
    has_count_layer = any(
        isinstance(p, dict) and p.get("type") == "minecraft:count_on_every_layer"
        for p in placement
    )
    if not has_count_layer:
        raise RuntimeError(f"Expected minecraft:count_on_every_layer in {entry}")
    filtered = [
        p for p in placement
        if not (isinstance(p, dict) and p.get("type") == "minecraft:in_square")
    ]
    if len(filtered) == len(placement):
        return None
    obj["placement"] = filtered
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def check_jar(jar_path: Path) -> tuple[bool, str]:
    ok = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in TARGET_ENTRIES:
            if entry not in names:
                raise RuntimeError(f"Missing target entry in {jar_path.name}: {entry}")
            patched = _inspect_and_patch_json(zf.read(entry), entry)
            if patched is None:
                ok += 1
    if ok == len(TARGET_ENTRIES):
        return True, f"CHECK_OK {ok}/{len(TARGET_ENTRIES)}"
    return False, f"CHECK_PENDING {ok}/{len(TARGET_ENTRIES)}"


def apply_jar(jar_path: Path) -> tuple[str, str]:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in TARGET_ENTRIES:
            if entry not in names:
                raise RuntimeError(f"Missing target entry in {jar_path.name}: {entry}")
            patched = _inspect_and_patch_json(zf.read(entry), entry)
            if patched is not None:
                replacements[entry] = patched
    if not replacements:
        return "ALREADY_PATCHED", "PATCHED=0"
    _rewrite_jar(jar_path, replacements)
    return "PATCHED", f"entries={len(replacements)} PATCHED={len(replacements)}"


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="spelunkery_insq_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
