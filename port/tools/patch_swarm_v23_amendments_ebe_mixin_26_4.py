#!/usr/bin/env python3
"""Deterministic patcher removing unguarded optional CompatEBEMixin from amendments.mixins.json (#3066 Track F).

Eliminates `WARN [mixin/]: Error loading class: foundationgames/enhancedblockentities/EnhancedBlockEntityRegistry`
logged on every client boot (`EnhancedBlockEntities` is a Fabric mod not present in the pack).
Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar` entries.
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
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
TARGET_ENTRY = "amendments.mixins.json"
REMOVE_MIXIN = "CompatEBEMixin"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_jar(jar_path: Path) -> tuple[int, str, bytes | None]:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                return 2, f"ERROR: missing {TARGET_ENTRY} in {jar_path}", None
            raw = zf.read(TARGET_ENTRY)
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: bad zip {jar_path}: {exc}", None

    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return 2, f"ERROR: invalid JSON in {TARGET_ENTRY}: {exc}", None

    client = data.get("client")
    if not isinstance(client, list):
        return 2, f"ERROR: unexpected 'client' field in {TARGET_ENTRY}", None

    if REMOVE_MIXIN not in client:
        return 0, f"ALREADY_PATCHED {jar_path.name} ({REMOVE_MIXIN} absent from {TARGET_ENTRY})", None

    data["client"] = [m for m in client if m != REMOVE_MIXIN]
    new_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return 1, f"UNPATCHED {jar_path.name} ({REMOVE_MIXIN} present in {TARGET_ENTRY})", new_bytes


def apply_jar(jar_path: Path) -> tuple[int, str]:
    rc, msg, new_bytes = inspect_jar(jar_path)
    if rc == 2:
        return 2, msg
    if rc == 0:
        return 0, msg

    assert new_bytes is not None
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename == TARGET_ENTRY:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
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

    return 0, f"PATCHED {jar_path.name} (removed {REMOVE_MIXIN} from {TARGET_ENTRY})"


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="amendments_ebe_") as td:
        td_path = Path(td)
        w1 = td_path / "t1.jar"
        w2 = td_path / "t2.jar"
        bad = td_path / "neg.jar"
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)
        with zipfile.ZipFile(bad, "w") as zb:
            zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_neg, _, _ = inspect_jar(bad)
        assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

        rc_before, _, _ = inspect_jar(w1)
        assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"

        rc_a1, _ = apply_jar(w1)
        assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
        h1 = sha256_file(w1)

        rc_after, msg_after, _ = inspect_jar(w1)
        assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"

        rc_a2, _ = apply_jar(w1)
        assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM second apply changed bytes"

        rc_det, _ = apply_jar(w2)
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
            f"SELF_TEST PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} "
            f"APPLY2={rc_a2} IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 sha256={h1}"
        )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        return run_self_test(args.jar)
    if args.check:
        rc, msg, _ = inspect_jar(args.jar)
        print(msg)
        return rc
    rc, msg = apply_jar(args.jar)
    print(msg)
    return rc


if __name__ == "__main__":
    sys.exit(main())
