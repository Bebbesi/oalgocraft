#!/usr/bin/env python3
"""
p3r Iris Shaders MC 26.4 Pack-Hygiene Patcher (`iris-neoforge-1.12.5+mc26.4.1.jar`).

Fixes (idempotent, deterministic, content-matched, pure Python stdlib):
1. Repacks all nested Jar-in-Jar archives (`META-INF/jarjar/*.jar`:
   `antlr4-runtime-4.13.1.jar`, `glsl-transformer-3.0.0-pre3.jar`,
   `jcpp-1.4.14.jar`) with `ZIP_STORED` (upstream ships them DEFLATED, which
   fails NeoForge / pack JarJar storage gates).
2. Removes stale `"refmap": "iris.refmap.json"` entries from all `mixins.iris*.json`
   configs whenever `iris.refmap.json` is absent from the JAR, eliminating 6
   startup `Reference map 'iris.refmap.json' could not be read` warnings.
3. Strips any stale JAR signatures / manifest digests, writes a deterministic
   marker (`META-INF/oalgo-p3r-iris-hygiene-26.4.marker`), validates archive
   integrity with `zv.testzip()` before atomic `os.replace`.

Usage:
  python -B port/tools/patch_swarm_p3r_iris_26_4.py --check <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3r_iris_26_4.py --apply <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

MARKER_ENTRY = "META-INF/oalgo-p3r-iris-hygiene-26.4.marker"
MARKER_VALUE = b"p3r-iris-hygiene-v1\n"
IRIS_SENTINEL = "mixins.iris.json"
STALE_REFMAP = "iris.refmap.json"

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(SF|DSA|RSA|EC)$", re.IGNORECASE)


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest(-Manifest)?:", ln, re.IGNORECASE)
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        else:
            non_name = [ln for ln in lines if ln.strip() and not ln.startswith("Name:")]
            if non_name:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def inspect_iris_jar(jar_path: Path) -> tuple[bool, list[str], dict[str, bytes]]:
    issues: list[str] = []
    updates: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        has_refmap_file = STALE_REFMAP in names

        if MARKER_ENTRY not in names or zf.read(MARKER_ENTRY) != MARKER_VALUE:
            issues.append("marker")

        bad_jij = [
            info.filename
            for info in zf.infolist()
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            issues.append(f"deflated_jij={len(bad_jij)}")

        sigs = [n for n in names if SIG_RE.match(n)]
        if sigs:
            issues.append(f"sigs={len(sigs)}")

        if not has_refmap_file:
            for name in sorted(names):
                if name.startswith("mixins.iris") and name.endswith(".json"):
                    raw = zf.read(name).decode("utf-8")
                    data = json.loads(raw)
                    if data.get("refmap") == STALE_REFMAP:
                        issues.append(f"refmap:{name}")
                        del data["refmap"]
                        updates[name] = (json.dumps(data, indent=2) + "\n").encode("utf-8")

    updates[MARKER_ENTRY] = MARKER_VALUE
    return len(issues) == 0, issues, updates


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".oalgo_p3r_iris_tmp_", suffix=".jar", dir=str(jar_path.parent)
    )
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_iris_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    candidates: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            candidates.extend(sorted(p.glob("*.jar")))
        elif p.is_file() and p.suffix.lower() == ".jar":
            candidates.append(p)
    for cand in candidates:
        r = cand.resolve()
        if r in seen:
            continue
        try:
            with zipfile.ZipFile(cand, "r") as zf:
                if IRIS_SENTINEL in zf.namelist():
                    seen.add(r)
                    found.append(cand)
        except zipfile.BadZipFile:
            continue
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r Iris Shaders MC 26.4 JarJar ZIP_STORED & stale refmap hygiene patcher"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Iris JAR(s) are patched")
    mode.add_argument("--apply", action="store_true", help="Apply hygiene patch idempotently")
    parser.add_argument("paths", nargs="+", help="Mods directory or iris-neoforge-*.jar path(s)")
    args = parser.parse_args(argv)

    jars = collect_iris_jars(args.paths)
    if not jars:
        print(f"[p3r-iris] ERROR: no Iris JAR containing {IRIS_SENTINEL} found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        ok, issues, updates = inspect_iris_jar(jar)
        if args.check:
            status = "OK" if ok else "PENDING"
            detail = "clean" if ok else ",".join(issues)
            print(f"[p3r-iris] CHECK {status}: {jar.name} ({detail})")
            if not ok:
                pending += 1
        else:
            if ok:
                print(f"[p3r-iris] UP-TO-DATE: {jar.name}")
                continue
            rewrite_jar(jar, updates)
            post_ok, post_issues, _ = inspect_iris_jar(jar)
            if not post_ok:
                print(
                    f"[p3r-iris] ERROR: post-apply check failed for {jar.name}: {post_issues}",
                    file=sys.stderr,
                )
                return 2
            print(f"[p3r-iris] APPLIED: {jar.name} (fixed={','.join(issues)})")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
