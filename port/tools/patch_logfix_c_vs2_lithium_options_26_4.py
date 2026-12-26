#!/usr/bin/env python3
"""Logfix Batch C: VS2-Suite-26.4.jar Lithium 0.27.0 option overrides (DRK-05b / KAY-06b).

Root cause:
  META-INF/neoforge.mods.toml declared nested TOML tables under ["lithium:options"]:
    ["lithium:options"]
    ["lithium:options".mixin]
    ["lithium:options".mixin.ai]
    poi = false
  Lithium 0.27.0 NeoForgeMixinOverrides reads `lithium:options` as a flat Map<String, Boolean>,
  emitting 2 invalid-override stderr warnings per boot (valkyrienskies, vs_eureka) and ignoring
  the intended `mixin.ai.poi = false` override.

Fix:
  Replace the nested ["lithium:options"] tables with a flat quoted key:
    ["lithium:options"]
    "mixin.ai.poi" = false

Deterministic, idempotent, preserves ZIP metadata (date_time, compress_type, external_attr),
strips JAR signatures/digests if any entry changes, verifies TOML via tomllib and testzip() is None.

Usage:
  python -B patch_logfix_c_vs2_lithium_options_26_4.py --check <jar_or_mods_dir>...
  python -B patch_logfix_c_vs2_lithium_options_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_logfix_c_vs2_lithium_options_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, is_signature_entry, sha256_file, verify_zip_integrity

TARGET_JAR = "VS2-Suite-26.4.jar"
TOML_ENTRY = "META-INF/neoforge.mods.toml"

OLD_BLOCK_RE = re.compile(
    r'\["lithium:options"\]\s*'
    r'\["lithium:options"\.mixin\]\s*'
    r'\["lithium:options"\.mixin\.ai\]\s*'
    r'poi\s*=\s*false[ \t]*(?:\r?\n|$)'
)

NEW_BLOCK = '["lithium:options"]\n"mixin.ai.poi" = false\n'


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="surrogateescape")
    sections = re.split(r"(?:\r?\n){2,}", text.strip("\r\n"))
    if not sections:
        return raw
    kept: list[str] = [sections[0]]
    for sec in sections[1:]:
        unfolded = re.sub(r"\r?\n ", "", sec)
        lines = [ln for ln in unfolded.splitlines() if ln.strip()]
        has_digest = any(
            re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            for ln in lines
        )
        if not has_digest:
            kept.append(sec)
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8", errors="surrogateescape")


def patch_toml_bytes(raw: bytes) -> tuple[bytes, str]:
    text = raw.decode("utf-8")
    parsed = tomllib.loads(text)
    opts = parsed.get("lithium:options")
    if isinstance(opts, dict) and opts == {"mixin.ai.poi": False}:
        return raw, "ALREADY_PATCHED"

    newline = "\r\n" if "\r\n" in text else "\n"
    replacement = NEW_BLOCK.replace("\n", newline)
    updated, count = OLD_BLOCK_RE.subn(replacement, text, count=1)
    if count != 1:
        raise RuntimeError(f"Expected 1 nested lithium:options block in {TOML_ENTRY}, matched {count}")

    parsed_after = tomllib.loads(updated)
    opts_after = parsed_after.get("lithium:options")
    if opts_after != {"mixin.ai.poi": False}:
        raise RuntimeError(f"Unexpected parsed lithium:options after patch: {opts_after!r}")
    return updated.encode("utf-8"), "PATCHED"


def resolve_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            rp = p.resolve()
            if rp not in seen and has_target(p):
                seen.add(rp)
                jars.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    jars.append(cand)
        else:
            raise FileNotFoundError(f"Not found: {p}")
    return jars


def has_target(jar: Path) -> bool:
    try:
        with zipfile.ZipFile(jar, "r") as zf:
            return TOML_ENTRY in zf.namelist()
    except zipfile.BadZipFile:
        return False


def rewrite_jar(jar: Path, new_toml: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".logfix_vs2_lith_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename == TOML_ENTRY:
                    data = new_toml
                elif info.filename.upper() == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def process_jar(jar: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar, "r") as zf:
        raw = zf.read(TOML_ENTRY)
    updated, status = patch_toml_bytes(raw)
    if status == "ALREADY_PATCHED":
        print(f"OK {jar.name}: ALREADY_PATCHED")
        return 0
    if not apply:
        print(f"PENDING {jar.name}: UNPATCHED")
        return 1
    pre = sha256_file(jar)
    rewrite_jar(jar, updated)
    post = sha256_file(jar)
    verify_zip_integrity(jar)
    print(f"PATCHED {jar.name}: pre={pre} post={post}")
    return 0


def self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_vs2_lith_") as td:
        c1 = Path(td) / "run1.jar"
        c2 = Path(td) / "run2.jar"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert process_jar(c1, True) == 0
        h1 = sha256_file(c1)
        assert process_jar(c1, True) == 0
        h1_idem = sha256_file(c1)
        assert process_jar(c1, False) == 0
        assert process_jar(c2, True) == 0
        h2 = sha256_file(c2)
        idem = (h1 == h1_idem)
        det = (h1 == h2)
        with zipfile.ZipFile(c1, "r") as zf:
            bad = zf.testzip()
            parsed = tomllib.loads(zf.read(TOML_ENTRY).decode("utf-8"))
        print(f"SELF_TEST IDEM={idem} DET={det} testzip={bad} opts={parsed.get('lithium:options')}")
        return 0 if idem and det and bad is None and parsed.get("lithium:options") == {"mixin.ai.poi": False} else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.paths)
    if not jars:
        print(f"No {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jars[0])
    rc = 0
    for jar in jars:
        r = process_jar(jar, args.apply)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
