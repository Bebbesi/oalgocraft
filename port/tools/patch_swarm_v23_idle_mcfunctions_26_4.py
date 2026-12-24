#!/usr/bin/env python3
"""Deterministic datapack idle-guard patcher for nullscape & nova_structures tick.mcfunction (#3459 Wave 2B).

Adds `execute unless entity @a run return 0` at line 1 of:
  1. `data/nullscape/function/tick.mcfunction` in `Worldgen-Suite-26.4.jar`
     (ZERO worldgen JSON edits; preserves prior crimson_curse v21 & v23 patches).
  2. `data/nova_structures/function/tick.mcfunction` in `DungeonsAndTaverns-Suite-26.4.jar`

Eliminates the 8.8/s idle `CommandSyntaxException` storm when 0 players are online.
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

DEFAULT_WORLDGEN_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Worldgen-Suite-26.4.jar")
DEFAULT_DNT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\DungeonsAndTaverns-Suite-26.4.jar")

ENTRY_NULLSCAPE = "data/nullscape/function/tick.mcfunction"
ENTRY_NOVA = "data/nova_structures/function/tick.mcfunction"

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
GUARD_HEADER = "##OALGO_IDLE_GUARD_V1\nexecute unless entity @a run return 0\n"


def _norm(raw: bytes) -> str:
    return raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _check_one(jar_path: Path, entry: str) -> tuple[int, bytes | None]:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2, None
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            if entry not in z.namelist():
                print(f"ERROR: missing {entry} in {jar_path}", file=sys.stderr)
                return 2, None
            txt = _norm(z.read(entry))
            if txt.startswith(GUARD_HEADER):
                print(f"ALREADY_PATCHED {jar_path.name}:{entry}")
                return 0, None
            print(f"NEEDS_PATCH {jar_path.name}:{entry}")
            return 1, (GUARD_HEADER + txt).encode("utf-8")
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid jar {jar_path}: {exc}", file=sys.stderr)
        return 2, None


def _rewrite_jar(jar_path: Path, entry: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    ni.external_attr = 0o644 << 16
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _apply_one(jar_path: Path, entry: str) -> int:
    rc, new_bytes = _check_one(jar_path, entry)
    if rc == 2:
        return 2
    if rc == 0:
        return 0
    assert new_bytes is not None
    _rewrite_jar(jar_path, entry, new_bytes)
    print(f"PATCHED {jar_path.name}:{entry}")
    rc2, _ = _check_one(jar_path, entry)
    return rc2


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _self_test_one(jar_path: Path, entry: str, td_path: Path, tag: str) -> bool:
    c1, c2 = td_path / f"{tag}_1.jar", td_path / f"{tag}_2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)
    if _apply_one(c1, entry) != 0:
        return False
    h1 = _sha256(c1)
    if _check_one(c1, entry)[0] != 0:
        return False
    if _apply_one(c1, entry) != 0 or _sha256(c1) != h1:
        print(f"SELF_TEST FAIL ({tag}): IDEM", file=sys.stderr)
        return False
    if _apply_one(c2, entry) != 0 or _sha256(c2) != h1:
        print(f"SELF_TEST FAIL ({tag}): DET", file=sys.stderr)
        return False
    bad_jij = 0
    with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(c1, "r") as znew:
        if znew.testzip() is not None:
            print(f"SELF_TEST FAIL ({tag}): testzip", file=sys.stderr)
            return False
        for info in znew.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
            if "/worldgen/" in info.filename and info.filename.endswith(".json"):
                if zorig.read(info.filename) != znew.read(info.filename):
                    print(f"SELF_TEST FAIL ({tag}): worldgen JSON diff", file=sys.stderr)
                    return False
    if bad_jij != 0:
        print(f"SELF_TEST FAIL ({tag}): BAD_JIJ={bad_jij}", file=sys.stderr)
        return False
    print(f"SELF_TEST ({tag}) PASS: IDEM=True DET=True testzip=None BAD_JIJ=0 WORLDGEN_DIFF=0 sha256={h1[:16]}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--worldgen-jar", type=Path, default=DEFAULT_WORLDGEN_JAR)
    ap.add_argument("--dnt-jar", type=Path, default=DEFAULT_DNT_JAR)
    args = ap.parse_args()

    if args.self_test:
        with tempfile.TemporaryDirectory(prefix="idle_mcf_") as td:
            td_path = Path(td)
            ok1 = _self_test_one(args.worldgen_jar, ENTRY_NULLSCAPE, td_path, "worldgen")
            ok2 = _self_test_one(args.dnt_jar, ENTRY_NOVA, td_path, "dnt")
            neg = td_path / "neg.jar"
            with zipfile.ZipFile(neg, "w") as z:
                z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            ok_neg = _check_one(neg, ENTRY_NULLSCAPE)[0] == 2
            if not (ok1 and ok2 and ok_neg):
                return 2
            print("SELF_TEST ALL PASS: IDEM=True DET=True NEG=True testzip=None BAD_JIJ=0 WORLDGEN_DIFF=0")
            return 0

    if args.check:
        rc1, _ = _check_one(args.worldgen_jar, ENTRY_NULLSCAPE)
        rc2, _ = _check_one(args.dnt_jar, ENTRY_NOVA)
        if rc1 == 2 or rc2 == 2:
            return 2
        return 1 if (rc1 == 1 or rc2 == 1) else 0

    rc1 = _apply_one(args.worldgen_jar, ENTRY_NULLSCAPE)
    rc2 = _apply_one(args.dnt_jar, ENTRY_NOVA)
    return 0 if (rc1 == 0 and rc2 == 0) else 2


if __name__ == "__main__":
    raise SystemExit(main())
