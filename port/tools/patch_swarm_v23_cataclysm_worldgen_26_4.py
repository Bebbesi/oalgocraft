#!/usr/bin/env python3
"""Deterministic, idempotent worldgen & tag JSON patcher for Cataclysm-Suite-26.4.jar (MC 26.4).

Fixes (#3629 / #3654):
  1. Clamps 3x INT32-overflowing placement salts (> 2147483647) with `& 0x7FFFFFFF`
     (all resulting salts verified unique across Cataclysm structure_sets):
       - data/cataclysm/worldgen/structure_set/burning_arena.json:  9123456789 -> 533522197
       - data/cataclysm/worldgen/structure_set/cursed_pyramid.json: 9167234589 -> 577299997
       - data/cataclysm/worldgen/structure_set/frosted_prison.json: 5872139439 -> 1577172143
  2. Relaxes Nether boss super_exclusion_zone.chunk_count from 10 -> 4 against
     Incendium's `minecraft:nether_complexes` (cuts 99.6% grid blockage to ~31.7%,
     matching the `betterfortresses` fix in #193):
       - data/cataclysm/worldgen/structure_set/burning_arena.json
       - data/cataclysm/worldgen/structure_set/soul_black_smith.json
  3. Fixes `data/cataclysm/worldgen/structure_set/ruined_citadel.json`:
       - moves root `exclusion_zone` into `placement.exclusion_zone`
       - changes `other_set` from `"minecraft:end_city"` to `"minecraft:end_cities"`
  4. Renames double-extension tag `data/iceandfire/tags/entity_type/blinded.json.json`
     -> `data/iceandfire/tags/entity_type/blinded.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, is_signature_entry, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Cataclysm-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

SALT_FIXES: dict[str, tuple[int, int]] = {
    "data/cataclysm/worldgen/structure_set/burning_arena.json": (9123456789, 9123456789 & 0x7FFFFFFF),
    "data/cataclysm/worldgen/structure_set/cursed_pyramid.json": (9167234589, 9167234589 & 0x7FFFFFFF),
    "data/cataclysm/worldgen/structure_set/frosted_prison.json": (5872139439, 5872139439 & 0x7FFFFFFF),
}
NETHER_EXCLUSION_FIXES: tuple[str, ...] = (
    "data/cataclysm/worldgen/structure_set/burning_arena.json",
    "data/cataclysm/worldgen/structure_set/soul_black_smith.json",
)
RUINED_CITADEL = "data/cataclysm/worldgen/structure_set/ruined_citadel.json"
BLINDED_BAD = "data/iceandfire/tags/entity_type/blinded.json.json"
BLINDED_GOOD = "data/iceandfire/tags/entity_type/blinded.json"


def dump_json(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def analyze(jar_path: Path) -> tuple[str, dict[str, bytes], set[str]]:
    """Return (status, replacements, deletions). status in PATCHED/UNPATCHED/PARTIAL/ERROR."""
    replacements: dict[str, bytes] = {}
    deletions: set[str] = set()
    patched_flags: list[bool] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # Check all structure_set JSONs exist
        for p in sorted(set(SALT_FIXES) | set(NETHER_EXCLUSION_FIXES) | {RUINED_CITADEL}):
            if p not in names:
                raise RuntimeError(f"PRECONDITION_FAIL: missing entry {p}")

        # 1 & 2: salts + Nether super_exclusion_zone
        for p in sorted(set(SALT_FIXES) | set(NETHER_EXCLUSION_FIXES)):
            obj = json.loads(zf.read(p).decode("utf-8"))
            placement = obj.get("placement")
            if not isinstance(placement, dict):
                raise RuntimeError(f"PRECONDITION_FAIL: missing placement in {p}")
            changed = False

            if p in SALT_FIXES:
                old_salt, new_salt = SALT_FIXES[p]
                cur = placement.get("salt")
                if cur == new_salt:
                    patched_flags.append(True)
                elif cur == old_salt:
                    placement["salt"] = new_salt
                    patched_flags.append(False)
                    changed = True
                else:
                    raise RuntimeError(f"PRECONDITION_FAIL: unexpected salt {cur!r} in {p}")

            if p in NETHER_EXCLUSION_FIXES:
                sez = placement.get("super_exclusion_zone")
                if not isinstance(sez, dict) or sez.get("other_set") not in (
                    "#cataclysm:burning_arena_avoid",
                    "#cataclysm:soul_black_smith_avoid",
                ):
                    raise RuntimeError(f"PRECONDITION_FAIL: unexpected super_exclusion_zone in {p}: {sez!r}")
                cc = sez.get("chunk_count")
                if cc == 4:
                    patched_flags.append(True)
                elif cc == 10:
                    sez["chunk_count"] = 4
                    patched_flags.append(False)
                    changed = True
                else:
                    raise RuntimeError(f"PRECONDITION_FAIL: unexpected chunk_count {cc!r} in {p}")

            if changed:
                replacements[p] = dump_json(obj)

        # 3: ruined_citadel exclusion_zone + end_cities
        rc = json.loads(zf.read(RUINED_CITADEL).decode("utf-8"))
        placement = rc.get("placement")
        if not isinstance(placement, dict):
            raise RuntimeError(f"PRECONDITION_FAIL: missing placement in {RUINED_CITADEL}")
        root_ez = rc.get("exclusion_zone")
        pl_ez = placement.get("exclusion_zone")
        if root_ez is None and isinstance(pl_ez, dict) and pl_ez.get("other_set") == "minecraft:end_cities":
            patched_flags.append(True)
        elif isinstance(root_ez, dict) and root_ez.get("other_set") == "minecraft:end_city" and pl_ez is None:
            moved = dict(root_ez)
            moved["other_set"] = "minecraft:end_cities"
            placement["exclusion_zone"] = moved
            del rc["exclusion_zone"]
            replacements[RUINED_CITADEL] = dump_json(rc)
            patched_flags.append(False)
        else:
            raise RuntimeError(
                f"PRECONDITION_FAIL: unexpected ruined_citadel exclusion_zone root={root_ez!r} placement={pl_ez!r}"
            )

        # 4: blinded.json.json -> blinded.json
        has_bad = BLINDED_BAD in names
        has_good = BLINDED_GOOD in names
        if has_good and not has_bad:
            patched_flags.append(True)
        elif has_bad and not has_good:
            raw = zf.read(BLINDED_BAD)
            json.loads(raw.decode("utf-8"))  # validate JSON
            replacements[BLINDED_GOOD] = raw
            deletions.add(BLINDED_BAD)
            patched_flags.append(False)
        else:
            raise RuntimeError(
                f"PRECONDITION_FAIL: unexpected blinded tag state bad={has_bad} good={has_good}"
            )

    if all(patched_flags):
        return "ALREADY_PATCHED", {}, set()
    if any(patched_flags):
        return "PARTIAL", replacements, deletions
    return "UNPATCHED", replacements, deletions


def rewrite_deterministic(jar_path: Path, replacements: dict[str, bytes], deletions: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        entries: dict[str, tuple[bytes, int]] = {}
        with zipfile.ZipFile(jar_path, "r") as zin:
            for zi in zin.infolist():
                name = zi.filename
                if is_signature_entry(name) or name in deletions:
                    continue
                if name in replacements:
                    entries[name] = (replacements[name], zipfile.ZIP_DEFLATED)
                else:
                    entries[name] = (zin.read(name), zi.compress_type)
        for name, data in replacements.items():
            if name not in entries:
                entries[name] = (data, zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries):
                data, ctype = entries[name]
                out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                out_zi.compress_type = ctype
                zout.writestr(out_zi, data, compress_type=ctype)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_bad_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def cmd_check(jar_path: Path) -> int:
    status, _, _ = analyze(jar_path)
    print(f"CHECK {jar_path.name}: {status}")
    return 0 if status == "ALREADY_PATCHED" else 1


def cmd_apply(jar_path: Path) -> int:
    status, replacements, deletions = analyze(jar_path)
    if status == "ALREADY_PATCHED":
        print(f"APPLY {jar_path.name}: ALREADY_PATCHED")
        return 0
    rewrite_deterministic(jar_path, replacements, deletions)
    after, _, _ = analyze(jar_path)
    if after != "ALREADY_PATCHED":
        raise RuntimeError(f"POSTCHECK_FAIL: {after}")
    verify_zip_integrity(jar_path)
    bad_jij = check_bad_jij(jar_path)
    if bad_jij != 0:
        raise RuntimeError(f"BAD_JIJ: {bad_jij}")
    print(f"APPLY {jar_path.name}: PATCHED (replaced={len(replacements)}, deleted={len(deletions)}, sha256={sha256_file(jar_path)}, bad_jij={bad_jij})")
    return 0


def cmd_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="cat_wg_selftest_") as td:
        t1 = Path(td) / "copy1.jar"
        t2 = Path(td) / "copy2.jar"
        tneg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)

        r0, _, _ = analyze(t1)
        assert r0 in ("UNPATCHED", "ALREADY_PATCHED"), r0
        cmd_apply(t1)
        h1 = sha256_file(t1)
        chk, _, _ = analyze(t1)
        assert chk == "ALREADY_PATCHED", chk
        cmd_apply(t1)
        h1_idem = sha256_file(t1)
        idem = (h1 == h1_idem)

        cmd_apply(t2)
        h2 = sha256_file(t2)
        det = (h1 == h2)

        # Negative test: corrupt ruined_citadel exclusion_zone and confirm exit code 2 / RuntimeError
        shutil.copy2(jar_path, tneg)
        with zipfile.ZipFile(tneg, "r") as zf:
            bad_obj = json.loads(zf.read(RUINED_CITADEL).decode("utf-8"))
        bad_obj["exclusion_zone"] = {"chunk_count": 10, "other_set": "minecraft:unexpected_other"}
        bad_obj["placement"].pop("exclusion_zone", None)
        rewrite_deterministic(tneg, {RUINED_CITADEL: dump_json(bad_obj)}, set())
        neg_ok = False
        try:
            analyze(tneg)
        except RuntimeError as e:
            neg_ok = "PRECONDITION_FAIL" in str(e)

        verify_zip_integrity(t1)
        bad_jij = check_bad_jij(t1)
        print(f"SELF_TEST r0={r0} check={chk} IDEM={idem} DET={det} NEG={neg_ok} testzip=None bad_jij={bad_jij}")
        assert idem and det and neg_ok and bad_jij == 0
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    try:
        if args.check:
            return cmd_check(args.jar)
        if args.apply:
            return cmd_apply(args.jar)
        return cmd_self_test(args.jar)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
