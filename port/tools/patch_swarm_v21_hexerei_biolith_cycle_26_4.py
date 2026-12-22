#!/usr/bin/env python3
"""Deterministic, idempotent JSON patcher for hexerei-26.4.jar
Biolith Feature Order Cycle Fix (willow_swamp.json).

Root cause:
  `data/hexerei/worldgen/biome/willow_swamp.json` lists `minecraft:vines`
  before `minecraft:seagrass_swamp` in `features[9]` (VEGETAL_DECORATION),
  inverting the vanilla swamp order (`seagrass_swamp` -> `vines`). This creates
  the sole biome feature-order cycle in the pack, forcing Biolith out of its
  fast topological sort into its slow O(V*E) resilient feature indexer fallback
  on every world creation and datapack reload (-4s to -15s).

Fix:
  Reorder `features[9]` in `data/hexerei/worldgen/biome/willow_swamp.json` so
  `minecraft:seagrass_swamp` precedes `minecraft:vines` while preserving all
  other features and `.class` entries intact.

Strict precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import sys
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_ENTRY = "data/hexerei/worldgen/biome/willow_swamp.json"
FEATURE_STAGE = 9
FEAT_SEAGRASS = "minecraft:seagrass_swamp"
FEAT_VINES = "minecraft:vines"


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes]
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for zi in entries:
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if zi.filename.endswith(".jar") or zi.is_dir()
                    else zipfile.ZIP_DEFLATED
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
    os.replace(tmp_jar, jar_path)


def run_patcher(jar_path: pathlib.Path, check_only: bool) -> int:
    if not jar_path.exists():
        print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            print(f"PRECOND_FAIL: {TARGET_ENTRY} missing in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_ENTRY)

    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        print(f"PRECOND_FAIL: invalid JSON in {TARGET_ENTRY}: {exc}", file=sys.stderr)
        return 2

    if not isinstance(doc, dict):
        print("PRECOND_FAIL: root is not a JSON object", file=sys.stderr)
        return 2
    features = doc.get("features")
    if not isinstance(features, list) or len(features) <= FEATURE_STAGE:
        print("PRECOND_FAIL: missing features[9] stage", file=sys.stderr)
        return 2
    stage = features[FEATURE_STAGE]
    if not isinstance(stage, list):
        print("PRECOND_FAIL: features[9] is not a list", file=sys.stderr)
        return 2
    if FEAT_VINES not in stage or FEAT_SEAGRASS not in stage:
        print("PRECOND_FAIL: features[9] missing vines or seagrass_swamp", file=sys.stderr)
        return 2

    idx_vines = stage.index(FEAT_VINES)
    idx_seagrass = stage.index(FEAT_SEAGRASS)

    if idx_seagrass < idx_vines:
        print(
            f"ALREADY_PATCHED: {FEAT_SEAGRASS} (idx {idx_seagrass}) precedes "
            f"{FEAT_VINES} (idx {idx_vines})"
        )
        return 0

    if check_only:
        print(
            f"NEEDS_PATCH: {FEAT_VINES} (idx {idx_vines}) precedes "
            f"{FEAT_SEAGRASS} (idx {idx_seagrass}) in {TARGET_ENTRY}"
        )
        return 1

    stage.pop(idx_seagrass)
    stage.insert(idx_vines, FEAT_SEAGRASS)
    new_bytes = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    rewrite_jar_deterministic(jar_path, {TARGET_ENTRY: new_bytes})
    print(
        f"PATCHED: moved {FEAT_SEAGRASS} before {FEAT_VINES} in {TARGET_ENTRY}\n"
        f"SHA256: {sha256_file(jar_path)}  ({jar_path.stat().st_size} bytes)"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Path to hexerei-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check status without modifying JAR")
    args = ap.parse_args()
    return run_patcher(args.jar, args.check)


if __name__ == "__main__":
    sys.exit(main())
