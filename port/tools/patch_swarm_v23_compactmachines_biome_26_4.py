#!/usr/bin/env python3
"""
Idempotent datapack patcher for compactmachines-neoforge-7.0.89.jar (#3619):

Clears `spawns_by_category` in `data/compactmachines/worldgen/biome/machine.json`
so hostiles/creatures/ambient mobs do not spawn naturally inside dark or grass
Compact Machine rooms (`RoomEventHandler.checkSpawn` only cancels spawns
outside rooms).

Preserves all `META-INF/jarjar/*.jar` entries as `ZIP_STORED` and validates
JSON round-trip and zip CRC (`testzip() is None`).

Usage:
    python port/tools/patch_swarm_v23_compactmachines_biome_26_4.py --check <jar>
    python port/tools/patch_swarm_v23_compactmachines_biome_26_4.py --apply <jar>
    python port/tools/patch_swarm_v23_compactmachines_biome_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile

TARGET_ENTRY = "data/compactmachines/worldgen/biome/machine.json"
DEFAULT_JAR = r"C:\oalgocraft\_build\missing-mods-staged\compactmachines-neoforge-7.0.89.jar"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _transform_biome_bytes(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    spawns_attr = data.get("attributes", {}).get("minecraft:gameplay/natural_mob_spawns")
    if not isinstance(spawns_attr, dict):
        raise ValueError(f"{TARGET_ENTRY}: missing attributes['minecraft:gameplay/natural_mob_spawns']")
    arg = spawns_attr.get("argument")
    if not isinstance(arg, dict):
        raise ValueError(f"{TARGET_ENTRY}: natural_mob_spawns.argument is not an object")
    cur = arg.get("spawns_by_category")
    if cur == {}:
        return raw, False
    arg["spawns_by_category"] = {}
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return out, True


def check_jar(jar_path: str) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_ENTRY not in z.namelist():
            raise ValueError(f"Missing {TARGET_ENTRY} in {jar_path}")
        _, changed = _transform_biome_bytes(z.read(TARGET_ENTRY))
        return not changed


def _rewrite_zip(jar_path: str, replacements: dict[str, bytes]) -> None:
    fd, tmp_path = tempfile.mkstemp(prefix="cm_patch_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path)))
    os.close(fd)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename, zin.read(info.filename))
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = info.compress_type
                zout.writestr(new_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"CRC failure in patched jar at {bad}")
            # Verify rewritten JSON parses cleanly
            parsed = json.loads(zcheck.read(TARGET_ENTRY).decode("utf-8"))
            assert parsed["attributes"]["minecraft:gameplay/natural_mob_spawns"]["argument"]["spawns_by_category"] == {}
        os.replace(tmp_path, jar_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def apply_jar(jar_path: str) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        raw = z.read(TARGET_ENTRY)
    new_raw, changed = _transform_biome_bytes(raw)
    if not changed:
        return False
    _rewrite_zip(jar_path, {TARGET_ENTRY: new_raw})
    return True


def self_test(jar_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="cm_selftest_") as td:
        j1 = os.path.join(td, "a.jar")
        j2 = os.path.join(td, "b.jar")
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        # Apply twice to verify idempotency and determinism
        apply_jar(j1)
        h1 = sha256_file(j1)
        changed_second = apply_jar(j1)
        h1_second = sha256_file(j1)
        idem = (not changed_second) and (h1 == h1_second)

        apply_jar(j2)
        h2 = sha256_file(j2)
        det = (h1 == h2)

        # Negative check: corrupt target JSON raises ValueError
        neg = False
        try:
            _transform_biome_bytes(b"{}")
        except ValueError:
            neg = True

        with zipfile.ZipFile(j1, "r") as z:
            tz = z.testzip()
            bad_jij = sum(
                1 for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            )

        ok = idem and det and neg and tz is None and bad_jij == 0 and check_jar(j1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} ok={ok}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", dest="jar_opt", default=None)
    ap.add_argument("jar", nargs="?", default=None)
    args = ap.parse_args()
    jar_path = args.jar_opt or args.jar or DEFAULT_JAR

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        patched = check_jar(jar_path)
        print(f"CHECK {'PATCHED' if patched else 'UNPATCHED'}: {jar_path}")
        return 0 if patched else 1
    changed = apply_jar(jar_path)
    print(f"APPLY {'MODIFIED' if changed else 'ALREADY_PATCHED'}: {jar_path} SHA256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
