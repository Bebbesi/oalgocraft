#!/usr/bin/env python3
"""
v23 Wave 2 follow-up patcher for Create-Suite-26.4.jar (MC 26.4):
Sets `"maxShiftBy": 2` inside `injectors` in `create_connected.mixins.json`.

Fixes the Mixin warning reported by client logs (#3850):
  `create_connected` `SequencedGearshiftScreenMixin::updateParamsOfRow`
  `@Inject Shift.BY=2 > maxShiftBy=0`

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries,
ZIP_STORED JiJ preserved untouched, idempotent --check/--apply/--self-test.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Create-Suite-26.4.jar")
TARGET_ENTRY = "create_connected.mixins.json"
FIXED_DT = (1980, 1, 1, 0, 0, 0)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_sig(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    u = name.upper()
    return u.endswith((".SF", ".RSA", ".DSA", ".EC"))


def check_zip_and_jij(jar_path: Path) -> tuple[str | None, int]:
    bad_jij = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
    return bad, bad_jij


def patch_json(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("package") != "com.hlysine.create_connected.mixin":
        raise RuntimeError(f"Unexpected {TARGET_ENTRY} structure")
    injectors = data.get("injectors")
    if not isinstance(injectors, dict):
        raise RuntimeError(f"Missing injectors object in {TARGET_ENTRY}")
    cur = injectors.get("maxShiftBy", 0)
    if cur >= 2:
        return raw, False
    injectors["maxShiftBy"] = 2
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return out, True


def check_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            print(f"MISSING {TARGET_ENTRY}", file=sys.stderr)
            return 2
        _, needs = patch_json(zf.read(TARGET_ENTRY))
    if needs:
        print(f"UNPATCHED {TARGET_ENTRY} (maxShiftBy < 2)")
        return 1
    print(f"PATCHED {TARGET_ENTRY} (maxShiftBy >= 2)")
    return 0


def apply_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            raise RuntimeError(f"Missing {TARGET_ENTRY}")
        new_bytes, changed = patch_json(zf.read(TARGET_ENTRY))
        if not changed:
            print(f"ALREADY_PATCHED {TARGET_ENTRY}")
            return 0
    tmp = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        infos = sorted((zi for zi in zin.infolist() if not is_sig(zi.filename)), key=lambda z: z.filename)
        for zi in infos:
            data = new_bytes if zi.filename == TARGET_ENTRY else zin.read(zi.filename)
            out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_DT)
            stored = zi.compress_type == zipfile.ZIP_STORED or (
                zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar")
            )
            out_zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            out_zi.external_attr = zi.external_attr
            zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
    tmp.replace(jar_path)
    print(f"PATCHED {TARGET_ENTRY} (maxShiftBy=2)")
    return 0


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="cc_shift_st_") as td:
        c1 = Path(td) / "c1.jar"
        c2 = Path(td) / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        r0 = check_jar(c1)
        apply_jar(c1)
        chk = check_jar(c1)
        h1 = sha256_file(c1)
        apply_jar(c1)
        h2 = sha256_file(c1)
        apply_jar(c2)
        h3 = sha256_file(c2)
        bad, bad_jij = check_zip_and_jij(c1)

        # Negative test: corrupt JSON
        neg_jar = Path(td) / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for zi in zin.infolist():
                if zi.filename == TARGET_ENTRY:
                    zout.writestr(zi, b"{invalid")
                else:
                    zout.writestr(zi, zin.read(zi.filename))
        neg = False
        try:
            apply_jar(neg_jar)
        except Exception:
            neg = True

        idem = (h1 == h2)
        det = (h1 == h3)
        ok = (r0 in (0, 1) and chk == 0 and idem and det and neg and bad is None and bad_jij == 0)
        print(f"SELF_TEST r0={r0} chk={chk} IDEM={idem} DET={det} NEG={neg} testzip={bad} bad_jij={bad_jij} sha={h1[:16]}")
        if not ok:
            raise RuntimeError("SELF_TEST FAILED")


def main() -> int:
    ap = argparse.ArgumentParser(description="Fix create_connected maxShiftBy=2 in Create-Suite-26.4.jar")
    ap.add_argument("positional_jar", nargs="?")
    ap.add_argument("--jar", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    jar_path = Path(args.jar or args.positional_jar or DEFAULT_JAR)
    if not jar_path.is_file():
        print(f"JAR not found: {jar_path}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(jar_path)
        return 0
    if args.apply:
        return apply_jar(jar_path)
    return check_jar(jar_path)


if __name__ == "__main__":
    raise SystemExit(main())
