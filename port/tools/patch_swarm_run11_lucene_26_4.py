#!/usr/bin/env python3
"""Swarm Run 11 (#130, N21) Lucene SPI patcher for ars_nouveau on MC 26.4.

Deterministic, idempotent, stdlib-only, Python 3.12-compatible --apply / --check
script covering ONLY ArsNouveau-Suite-26.4.jar.

Root cause:
  When ars_nouveau shaded Apache Lucene 10.1 under org.apache.lucene.ars_nouveau.*,
  ShadowJar overwrote two lucene-core META-INF/services/ files with secondary Lucene
  artifact SPI files instead of merging them:
    - META-INF/services/org.apache.lucene.ars_nouveau.codecs.PostingsFormat
      (lucene-sandbox kept only IDVersionPostingsFormat, dropping
      Lucene101PostingsFormat -> Search.initSearchIndex:82 threw
      IllegalArgumentException: SPI PostingsFormat 'Lucene101' does not exist).
    - META-INF/services/org.apache.lucene.ars_nouveau.analysis.TokenizerFactory
      (lucene-analysis-common kept its 13 entries, dropping lucene-core's
      StandardTokenizerFactory).

  Verified across all 8 relocated Lucene SPI services via full ASM subclass scan:
    - Codec (1/1), DocValuesFormat (1/1), KnnVectorsFormat (3/3; Lucene99FlatVectorsFormat
      requires a FlatVectorsScorer ctor arg and is not an SPI provider),
      SortFieldProvider (3/3), CharFilterFactory (5/5), TokenFilterFactory (112/112)
      are already complete with 0 missing classes, 0 non-public subclasses, and 0
      duplicates.
    - PostingsFormat (1 -> 2) and TokenizerFactory (13 -> 14) were each missing
      exactly 1 lucene-core provider.

Fix:
  - Restore org.apache.lucene.ars_nouveau.codecs.lucene101.Lucene101PostingsFormat
    in META-INF/services/org.apache.lucene.ars_nouveau.codecs.PostingsFormat.
  - Restore org.apache.lucene.ars_nouveau.analysis.standard.StandardTokenizerFactory
    in META-INF/services/org.apache.lucene.ars_nouveau.analysis.TokenizerFactory.
  - Preserve existing Apache-2.0 header comments and all existing providers, keeping
    provider lines sorted, deduplicated, and LF-terminated.
  - Preserve ZipEntry STORED + size + CRC32 on nested .jar entries, strip stale
    META-INF/*.{SF,RSA,DSA,EC} signatures only when rewriting a modified jar, and
    perform atomic replacement only when the jar actually changes.

Usage:
  python port/tools/patch_swarm_run11_lucene_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run11_lucene_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from collections import Counter
from pathlib import Path

ARS_JAR = "ArsNouveau-Suite-26.4.jar"
TARGET_JARS = (ARS_JAR,)
TARGET_SET = set(TARGET_JARS)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(SF|RSA|DSA|EC)$", re.IGNORECASE)

REQUIRED_SPI_PROVIDERS: dict[str, tuple[str, ...]] = {
    "META-INF/services/org.apache.lucene.ars_nouveau.codecs.PostingsFormat": (
        "org.apache.lucene.ars_nouveau.codecs.lucene101.Lucene101PostingsFormat",
        "org.apache.lucene.ars_nouveau.sandbox.codecs.idversion.IDVersionPostingsFormat",
    ),
    "META-INF/services/org.apache.lucene.ars_nouveau.analysis.TokenizerFactory": (
        "org.apache.lucene.ars_nouveau.analysis.standard.StandardTokenizerFactory",
    ),
}

ALL_LUCENE_SPI_FILES: tuple[str, ...] = (
    "META-INF/services/org.apache.lucene.ars_nouveau.analysis.CharFilterFactory",
    "META-INF/services/org.apache.lucene.ars_nouveau.analysis.TokenFilterFactory",
    "META-INF/services/org.apache.lucene.ars_nouveau.analysis.TokenizerFactory",
    "META-INF/services/org.apache.lucene.ars_nouveau.codecs.Codec",
    "META-INF/services/org.apache.lucene.ars_nouveau.codecs.DocValuesFormat",
    "META-INF/services/org.apache.lucene.ars_nouveau.codecs.KnnVectorsFormat",
    "META-INF/services/org.apache.lucene.ars_nouveau.codecs.PostingsFormat",
    "META-INF/services/org.apache.lucene.ars_nouveau.index.SortFieldProvider",
)


def _parse_service_file(raw: bytes) -> tuple[list[str], list[str]]:
    """Split a service file into leading comment/header lines and provider FQCNs."""
    text = raw.decode("utf-8-sig")
    header: list[str] = []
    providers: list[str] = []
    in_header = True
    for line in text.splitlines():
        stripped = line.strip()
        if in_header and (not stripped or stripped.startswith("#")):
            header.append(line.rstrip("\r"))
            continue
        in_header = False
        if not stripped or stripped.startswith("#"):
            continue
        providers.append(stripped)
    return header, providers


def _format_service_file(header: list[str], providers: list[str]) -> bytes:
    out_lines: list[str] = list(header)
    while out_lines and out_lines[-1] == "":
        out_lines.pop()
    if out_lines:
        out_lines.append("")
    out_lines.extend(sorted(set(providers)))
    return ("\n".join(out_lines) + "\n").encode("utf-8")


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if not replacements:
        return
    fd, tmp_name = tempfile.mkstemp(
        prefix=jar_path.name + ".",
        suffix=".tmp",
        dir=str(jar_path.parent),
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in replacements:
                    payload = replacements[name]
                    written.add(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                    ctype = (
                        zipfile.ZIP_STORED
                        if (name.endswith(".jar") and zi.compress_type == zipfile.ZIP_STORED)
                        else zipfile.ZIP_DEFLATED
                    )
                    zinfo.compress_type = ctype
                    zinfo.external_attr = zi.external_attr
                    if ctype == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)
                else:
                    payload = zin.read(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=zi.date_time)
                    zinfo.compress_type = zi.compress_type
                    zinfo.external_attr = zi.external_attr
                    zinfo.comment = zi.comment
                    zinfo.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)

            for name in sorted(replacements):
                if name in written:
                    continue
                payload = replacements[name]
                zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zinfo, payload)

        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def check_jar(jar_path: Path) -> list[str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}

        for svc in ALL_LUCENE_SPI_FILES:
            if svc not in names:
                issues.append(f"missing {svc}")
                continue
            _, providers = _parse_service_file(zf.read(svc))
            dups = sorted(k for k, v in Counter(providers).items() if v > 1)
            if dups:
                issues.append(f"{svc}: duplicate providers {dups}")
            missing_cls = [p for p in providers if p.replace(".", "/") + ".class" not in names]
            if missing_cls:
                issues.append(f"{svc}: non-existent provider class(es) {missing_cls}")
            pset = set(providers)
            for req in REQUIRED_SPI_PROVIDERS.get(svc, ()):
                if req not in pset:
                    issues.append(f"{svc}: missing required provider {req}")

        for zi in infos:
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    issues.append(f"{zi.filename}: expected STORED (0), got {zi.compress_type}")
    return issues


def apply_jar(jar_path: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for svc, required in REQUIRED_SPI_PROVIDERS.items():
            for req in required:
                cls_path = req.replace(".", "/") + ".class"
                if cls_path not in names:
                    raise RuntimeError(f"{jar_path.name}: required class {cls_path} missing for {svc}")
            if svc in names:
                raw = zf.read(svc)
                header, providers = _parse_service_file(raw)
            else:
                header, providers = [], []
            pset = set(providers)
            added = [req for req in required if req not in pset]
            has_dups = len(providers) != len(pset)
            if not added and not has_dups:
                continue
            new_providers = sorted(pset | set(required))
            replacements[svc] = _format_service_file(header, new_providers)
            short_svc = svc.rsplit(".", 1)[-1]
            short_added = ", ".join(a.rsplit(".", 1)[-1] for a in added) if added else "dedup"
            notes.append(f"{short_svc}: +{len(added)} ({short_added}) -> {len(new_providers)} entries")
    if replacements:
        rewrite_jar(jar_path, replacements)
    return notes


def discover_targets(raw_targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rc = cand.resolve()
                    if rc not in seen:
                        seen.add(rc)
                        found.append(cand)
        elif p.is_file() and p.name in TARGET_SET:
            rc = p.resolve()
            if rc not in seen:
                seen.add(rc)
                found.append(p)
        elif p.is_file():
            continue
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 11 (#130, N21) ars_nouveau Lucene SPI patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument(
        "--asm-dir",
        default=None,
        help="Optional OW2 ASM directory (unused; accepted for CLI parity with sibling patchers).",
    )
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit jar path(s).")
    args = parser.parse_args(argv)

    jars = discover_targets(args.targets)
    if not jars:
        print("No target jars found.", file=sys.stderr)
        return 1

    if args.check:
        total_issues = 0
        for jp in jars:
            issues = check_jar(jp)
            if issues:
                print(f"[FAIL] {jp.name}:")
                for msg in issues:
                    print(f"  - {msg}")
                total_issues += len(issues)
            else:
                print(f"[OK]   {jp.name}")
        print(f"Checked {len(jars)} jar(s): {total_issues} problem(s).")
        return 0 if total_issues == 0 else 1

    for jp in jars:
        notes = apply_jar(jp)
        if notes:
            print(f"[PATCH] {jp.name}: " + "; ".join(notes))
        else:
            print(f"[SKIP]  {jp.name}: already patched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
