#!/usr/bin/env python3
"""Deterministic ZIP patcher: remove duplicate uppercase assets/libipn/libIPN-logo.png.

In `libIPN-neoforge-26.4-6.10.0.jar`, both `assets/libipn/libIPN-logo.png` and
`assets/libipn/libipn-logo.png` exist with byte-identical contents (3074 bytes,
SHA-256 prefix `79e777d76d165c17`). `META-INF/neoforge.mods.toml` already points
to lowercase `assets/libipn/libipn-logo.png`, and zero entries reference the
uppercase path. Removing the duplicate eliminates the invalid-resource-path WARN.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\libIPN-neoforge-26.4-6.10.0.jar")
UPPER_ENTRY = "assets/libipn/libIPN-logo.png"
LOWER_ENTRY = "assets/libipn/libipn-logo.png"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_zip(path: Path) -> tuple[object, int, list[str]]:
    with zipfile.ZipFile(path, "r") as z:
        bad = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij: list[str] = []
        for n in names:
            if n.startswith(("META-INF/jarjar/", "META-INF/jars/")) and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as inner:
                        if inner.testzip() is not None:
                            bad_jij.append(n)
                except Exception as ex:
                    bad_jij.append(f"{n}:{ex}")
        return bad, dups, bad_jij


def _check_jar(jar: Path) -> int:
    with zipfile.ZipFile(jar, "r") as z:
        names = set(z.namelist())
        if LOWER_ENTRY not in names:
            raise RuntimeError(f"Expected lowercase asset missing: {LOWER_ENTRY}")
        if UPPER_ENTRY not in names:
            print(f"[OK] {jar.name} clean (uppercase duplicate absent)")
            return 0
        if z.read(UPPER_ENTRY) != z.read(LOWER_ENTRY):
            raise RuntimeError(f"Refusing to remove non-identical entry: {UPPER_ENTRY}")
        print(f"[NEEDS-PATCH] {jar.name} has byte-identical duplicate {UPPER_ENTRY}")
        return 1


def _apply_jar(jar: Path) -> int:
    with zipfile.ZipFile(jar, "r") as z:
        names = set(z.namelist())
        if LOWER_ENTRY not in names:
            raise RuntimeError(f"Expected lowercase asset missing: {LOWER_ENTRY}")
        if UPPER_ENTRY not in names:
            print(f"[OK] {jar.name} already clean")
            return 0
        if z.read(UPPER_ENTRY) != z.read(LOWER_ENTRY):
            raise RuntimeError(f"Refusing to remove non-identical entry: {UPPER_ENTRY}")
    tmp = jar.with_suffix(jar.suffix + ".s32tmp")
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                name = info.filename
                if name == UPPER_ENTRY:
                    continue
                if name.upper().startswith("META-INF/") and name.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = zin.read(name)
                new_info = zipfile.ZipInfo(name, date_time=info.date_time)
                new_info.external_attr = info.external_attr
                if name.endswith("/") or name.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = info.compress_type
                zout.writestr(new_info, data)
        bad, dups, bad_jij = _verify_zip(tmp)
        if bad is not None or dups != 0 or bad_jij:
            raise RuntimeError(f"Archive check failed: testzip={bad} dups={dups} bad_jij={bad_jij}")
        os.replace(tmp, jar)
        print(f"[PATCHED] removed {UPPER_ENTRY} from {jar.name}")
        return 0
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def _self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="libipn_selftest_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar, a)
        shutil.copy2(jar, b)
        _apply_jar(a)
        sha1 = _sha256_file(a)
        _apply_jar(a)
        sha2 = _sha256_file(a)
        idem = sha1 == sha2 and _check_jar(a) == 0
        _apply_jar(b)
        det = sha1 == _sha256_file(b)

        neg = tdir / "neg.jar"
        with zipfile.ZipFile(a, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            lower_bytes = zin.read(LOWER_ENTRY)
            for info in zin.infolist():
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.external_attr = info.external_attr
                new_info.compress_type = info.compress_type
                zout.writestr(new_info, zin.read(info.filename))
            zi = zipfile.ZipInfo(UPPER_ENTRY, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zi, lower_bytes)
        neg_ok = _check_jar(neg) == 1
        bad, dups, bad_jij = _verify_zip(a)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and bad is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        return _self_test(args.jar)
    return _check_jar(args.jar) if args.check else _apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
