#!/usr/bin/env python3
"""Deterministic, idempotent JSON recipe patcher for xenoflux-1.0.0.jar.

Fixes Minecraft 26.4 RegistryDataLoader startup failure when Immersive Engineering
is installed alongside TRIPTECH: XenoFlux Wave B1-B25 Final:

  Errors in element xenoflux:compat/immersiveengineering/arc_furnace_violite_ore:
  Caused by: java.lang.IllegalStateException: No key additives in MapLike[...]

Root cause:
  `immersiveengineering:arc_furnace` requires the `"additives"` array key in its
  MC 26.4 recipe codec. `data/xenoflux/recipe/compat/immersiveengineering/arc_furnace_violite_ore.json`
  omits `"additives"` (all other 63 IE arc_furnace compat recipes include it).

Fix:
  Scans `data/xenoflux/recipe/compat/immersiveengineering/*.json` for any
  `"type": "immersiveengineering:arc_furnace"` recipe missing `"additives"` and
  inserts `"additives": []`. Preserves ZIP_STORED on directories and nested JiJ
  JARs (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`), strips `.SF/.RSA/.DSA/.EC`
  signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  py -3.14 port/tools/patch_xenoflux_ie_arc_furnace_additives_26_4.py --check <jar_or_dir>
  py -3.14 port/tools/patch_xenoflux_ie_arc_furnace_additives_26_4.py --apply <jar_or_dir>
  py -3.14 port/tools/patch_xenoflux_ie_arc_furnace_additives_26_4.py --self-test
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import atomic_replace, is_signature_entry, verify_zip_integrity  # noqa: E402

TARGET_JAR = "xenoflux-1.0.0.jar"
RECIPE_PREFIX = "data/xenoflux/recipe/compat/immersiveengineering/"
ARC_FURNACE_TYPE = "immersiveengineering:arc_furnace"


def _is_jij_entry(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def resolve_jar(target: Path | None) -> Path:
    if target is None:
        return Path(TARGET_JAR)
    if target.is_file():
        return target
    if target.is_dir():
        return target / TARGET_JAR
    return target


def find_pending(jar_path: Path) -> dict[str, bytes]:
    fixes: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        for info in zin.infolist():
            fn = info.filename
            if info.is_dir() or not (fn.startswith(RECIPE_PREFIX) and fn.endswith(".json")):
                continue
            obj = json.loads(zin.read(fn).decode("utf-8"))
            if isinstance(obj, dict) and obj.get("type") == ARC_FURNACE_TYPE and "additives" not in obj:
                obj["additives"] = []
                fixes[fn] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return fixes


def check_jar(jar_path: Path) -> int:
    pending = find_pending(jar_path)
    if pending:
        print(f"PENDING: {jar_path} ({len(pending)} IE arc_furnace recipe(s) missing 'additives': {', '.join(sorted(pending))})")
        return 1
    print(f"PATCHED: {jar_path}")
    return 0


def apply_jar(jar_path: Path) -> int:
    fixes = find_pending(jar_path)
    if not fixes:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = fixes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = info.extra
                oi.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jij_entry(info.filename))
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(oi, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)

    print(f"APPLIED: {jar_path} ({len(fixes)} recipe(s) fixed: {', '.join(sorted(fixes))})")
    return 0


def self_test() -> int:
    sample_bad = {
        "neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "immersiveengineering"}],
        "type": ARC_FURNACE_TYPE,
        "energy": 51200,
        "time": 120,
        "input": "xenoflux:violite_ore",
        "results": [{"id": "xenoflux:violite_crystal_cluster", "count": 3}],
        "slag": "immersiveengineering:slag",
    }
    sample_ok = dict(sample_bad, additives=["minecraft:quartz"])

    def make_jar(path: Path) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            zi1 = zipfile.ZipInfo(RECIPE_PREFIX + "arc_furnace_violite_ore.json", date_time=(2026, 1, 1, 0, 0, 0))
            z.writestr(zi1, json.dumps(sample_bad, indent=2).encode("utf-8"))
            zi2 = zipfile.ZipInfo(RECIPE_PREFIX + "arc_furnace_ok.json", date_time=(2026, 1, 1, 0, 0, 0))
            z.writestr(zi2, json.dumps(sample_ok, indent=2).encode("utf-8"))
            jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=(2026, 1, 1, 0, 0, 0))
            jij.compress_type = zipfile.ZIP_STORED
            z.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)

    with tempfile.TemporaryDirectory(prefix="xf_ie_test_") as td:
        j1 = Path(td) / "a.jar"
        j2 = Path(td) / "b.jar"
        make_jar(j1)
        make_jar(j2)
        assert check_jar(j1) == 1
        assert apply_jar(j1) == 0
        assert check_jar(j1) == 0
        h1 = hashlib.sha256(j1.read_bytes()).hexdigest()
        assert apply_jar(j1) == 0
        h1_idem = hashlib.sha256(j1.read_bytes()).hexdigest()
        assert h1 == h1_idem, "Not idempotent"
        assert apply_jar(j2) == 0
        h2 = hashlib.sha256(j2.read_bytes()).hexdigest()
        assert h1 == h2, "Not deterministic"
        with zipfile.ZipFile(j1, "r") as z:
            fixed = json.loads(z.read(RECIPE_PREFIX + "arc_furnace_violite_ore.json").decode("utf-8"))
            assert fixed["additives"] == []
            assert z.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED
    print("SELF_TEST_PASS IDEM=True DET=True")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fix missing 'additives' in XenoFlux IE arc_furnace compat recipes")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    g.add_argument("--apply", action="store_true", help="Apply recipe fix atomically")
    g.add_argument("--self-test", action="store_true", help="Run synthetic idempotency & determinism self-test")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Target JAR or mods directory")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        sys.stderr.write(f"Jar not found: {jar_path}\n")
        return 2
    try:
        return check_jar(jar_path) if args.check else apply_jar(jar_path)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
