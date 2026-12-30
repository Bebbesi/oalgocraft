#!/usr/bin/env python3
"""Remove missing refmap warning in papi.mixins.json and allow Shift.BY=2 in springlotus.neoforge.mixins.json.

Targets:
  - papi-neoforge-26.4-1.4.2.jar: removes `"refmap": "papi.refmap.json"` from `papi.mixins.json`
    (MC 26.4 is unobfuscated and ships no refmap, avoiding startup WARN).
  - springlotus-neoforge-26.4-1.2.2.jar: sets `"injectors": {"maxShiftBy": 2}` in
    `springlotus.neoforge.mixins.json` (eliminates Shift.BY=2 WARN on ServerPlayerGameModeMixin).

Usage:
  python port/tools/patch_perf_jars_log_warns_26_4.py --check <mods_dir>
  python port/tools/patch_perf_jars_log_warns_26_4.py --apply <mods_dir>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

SIG_EXTS = (".SF", ".RSA", ".DSA", ".EC")


def is_sig_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(SIG_EXTS)


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def patch_papi_json(raw: bytes) -> tuple[bytes | None, str]:
    data = json.loads(raw.decode("utf-8"))
    if "refmap" not in data:
        return None, "ALREADY_PATCHED"
    del data["refmap"]
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return out, "PATCHED"


def patch_springlotus_json(raw: bytes) -> tuple[bytes | None, str]:
    data = json.loads(raw.decode("utf-8"))
    inj = data.setdefault("injectors", {})
    if inj.get("maxShiftBy", 0) >= 2:
        return None, "ALREADY_PATCHED"
    inj["maxShiftBy"] = 2
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return out, "PATCHED"


TARGETS = [
    ("papi-neoforge-26.4-1.4.2.jar", "papi.mixins.json", patch_papi_json),
    ("springlotus-neoforge-26.4-1.2.2.jar", "springlotus.neoforge.mixins.json", patch_springlotus_json),
]


def process_jar(jar_path: Path, entry_name: str, transform, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"MISSING {jar_path.name}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zin:
        if entry_name not in zin.namelist():
            print(f"ERROR {jar_path.name}: missing {entry_name}")
            return 1
        patched_bytes, status = transform(zin.read(entry_name))
        if status == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {jar_path.name} ({entry_name})")
            return 0
        if not apply:
            print(f"NEEDS_PATCH {jar_path.name} ({entry_name})")
            return 1

        fd, tmp_name = tempfile.mkstemp(prefix=jar_path.stem + "_", suffix=".jar", dir=str(jar_path.parent))
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for item in zin.infolist():
                    if is_sig_entry(item.filename):
                        continue
                    data = patched_bytes if item.filename == entry_name else zin.read(item.filename)
                    comp = zipfile.ZIP_STORED if is_jij_jar(item.filename) else item.compress_type
                    zi = zipfile.ZipInfo(item.filename, date_time=item.date_time)
                    zi.compress_type = comp
                    zi.external_attr = item.external_attr
                    zout.writestr(zi, data, compress_type=comp)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
    os.replace(tmp_path, jar_path)
    print(f"PATCHED {jar_path.name} ({entry_name})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("mods_dir", type=Path)
    ns = ap.parse_args()

    rc = 0
    for jar_name, entry_name, fn in TARGETS:
        rc |= process_jar(ns.mods_dir / jar_name, entry_name, fn, apply=ns.apply)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
