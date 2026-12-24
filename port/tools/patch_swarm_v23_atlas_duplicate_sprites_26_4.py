#!/usr/bin/env python3
"""Deterministic patcher removing leftover duplicate pre-1.21.4 slot sprites (#3066 Track F).

Eliminates all 4 `AtlasManager: Duplicate sprite ... from atlas minecraft:textures/atlas/items.png,
already defined in atlas minecraft:textures/atlas/gui.png` WARNs seen on every client boot:
- `Darkhax-Suite-26.4.jar`:
  - `assets/botanypots/textures/item/empty_slot_seed.png`
  - `assets/botanypots/textures/item/empty_slot_soil.png`
  (already present under `assets/botanypots/textures/gui/sprites/item/` for `BotanyPotMenu`)
- `FarmersDelight-Suite-26.4.jar`:
  - `assets/farmersdelight/textures/item/empty_container_slot_bowl.png`
  - `assets/expandeddelight/textures/item/empty_container_slot_bottle.png`
  (already present under `assets/*/textures/gui/sprites/item/` for `CookingPotMenu`/`JuicerMenu`)

Safety invariant: only removes an `assets/<ns>/textures/item/<name>.png` entry when the exact
MC 26.4 `assets/<ns>/textures/gui/sprites/item/<name>.png` counterpart is present in the JAR.
Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar` entries.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

TARGETS: dict[str, tuple[Path, list[tuple[str, str]]]] = {
    "darkhax": (
        Path(r"C:\oalgocraft\_build\merged-suites-v3\Darkhax-Suite-26.4.jar"),
        [
            (
                "assets/botanypots/textures/item/empty_slot_seed.png",
                "assets/botanypots/textures/gui/sprites/item/empty_slot_seed.png",
            ),
            (
                "assets/botanypots/textures/item/empty_slot_soil.png",
                "assets/botanypots/textures/gui/sprites/item/empty_slot_soil.png",
            ),
        ],
    ),
    "farmersdelight": (
        Path(r"C:\oalgocraft\_build\merged-suites-v5\FarmersDelight-Suite-26.4.jar"),
        [
            (
                "assets/farmersdelight/textures/item/empty_container_slot_bowl.png",
                "assets/farmersdelight/textures/gui/sprites/item/empty_container_slot_bowl.png",
            ),
            (
                "assets/expandeddelight/textures/item/empty_container_slot_bottle.png",
                "assets/expandeddelight/textures/gui/sprites/item/empty_container_slot_bottle.png",
            ),
        ],
    ),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_jar(jar_path: Path, pairs: list[tuple[str, str]]) -> tuple[int, str, set[str]]:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: bad zip {jar_path}: {exc}", set()

    for _, gui_entry in pairs:
        if gui_entry not in names:
            return 2, f"ERROR: missing MC 26.4 gui sprite counterpart {gui_entry} in {jar_path}", set()

    to_remove = {item_entry for item_entry, _ in pairs if item_entry in names}
    if not to_remove:
        return 0, f"ALREADY_PATCHED {jar_path.name} (0/{len(pairs)} duplicate item sprites remaining)", set()
    return 1, f"UNPATCHED {jar_path.name} ({len(to_remove)}/{len(pairs)} duplicate item sprites present)", to_remove


def apply_jar(jar_path: Path, pairs: list[tuple[str, str]]) -> tuple[int, str]:
    rc, msg, to_remove = inspect_jar(jar_path, pairs)
    if rc == 2:
        return 2, msg
    if rc == 0:
        return 0, msg

    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename in to_remove:
                    continue
                data = zorig.read(info.filename)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ni.compress_type = zipfile.ZIP_STORED
                    zout.writestr(ni, data)
                else:
                    zout.writestr(info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    return 0, f"PATCHED {jar_path.name} (removed {len(to_remove)} duplicate item sprites)"


def run_self_test(target_key: str, jar_path: Path, pairs: list[tuple[str, str]]) -> int:
    with tempfile.TemporaryDirectory(prefix=f"dup_sprite_{target_key}_") as td:
        td_path = Path(td)
        w1 = td_path / "t1.jar"
        w2 = td_path / "t2.jar"
        bad = td_path / "neg.jar"
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)
        with zipfile.ZipFile(bad, "w") as zb:
            zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_neg, _, _ = inspect_jar(bad, pairs)
        assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

        rc_before, _, _ = inspect_jar(w1, pairs)
        assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"

        rc_a1, _ = apply_jar(w1, pairs)
        assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
        h1 = sha256_file(w1)

        rc_after, msg_after, _ = inspect_jar(w1, pairs)
        assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"

        rc_a2, _ = apply_jar(w1, pairs)
        assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM second apply changed bytes"

        rc_det, _ = apply_jar(w2, pairs)
        assert rc_det == 0 and sha256_file(w2) == h1, "DET mismatch across independent applies"

        with zipfile.ZipFile(w1, "r") as zf:
            assert zf.testzip() is None, "testzip failed"
            bad_jij = [
                i.filename
                for i in zf.infolist()
                if i.filename.startswith("META-INF/jarjar/")
                and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            assert not bad_jij, f"JIJ not ZIP_STORED: {bad_jij}"

        print(
            f"SELF_TEST[{target_key}] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} "
            f"APPLY2={rc_a2} IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 sha256={h1}"
        )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=["all", "darkhax", "farmersdelight"], default="all")
    ap.add_argument("--jar", type=Path, default=None, help="Override JAR path (single target only)")
    args = ap.parse_args()

    keys = list(TARGETS.keys()) if args.target == "all" else [args.target]
    if args.jar is not None and len(keys) != 1:
        print("ERROR: --jar requires --target darkhax or --target farmersdelight", file=sys.stderr)
        return 2

    worst_rc = 0
    for key in keys:
        default_jar, pairs = TARGETS[key]
        jar_path = args.jar if args.jar is not None else default_jar
        if not jar_path.is_file():
            print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
            return 2
        if args.self_test:
            rc = run_self_test(key, jar_path, pairs)
        elif args.check:
            rc, msg, _ = inspect_jar(jar_path, pairs)
            print(msg)
        else:
            rc, msg = apply_jar(jar_path, pairs)
            print(msg)
        if rc == 2:
            return 2
        if rc > worst_rc:
            worst_rc = rc
    return worst_rc


if __name__ == "__main__":
    sys.exit(main())
