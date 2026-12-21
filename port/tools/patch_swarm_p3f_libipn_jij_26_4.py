#!/usr/bin/env python3
"""Strip redundant Kotlin/kotlinx Jar-in-Jar entries from libIPN on MC 26.4.

On MC 26.4, kotlinforforge-6.6.0-all.jar already ships newer Kotlin 2.4.21,
kotlinx-coroutines 1.11.0, and kotlinx-serialization 1.13.0 (core + json).
libIPN-neoforge-26.4-6.10.0.jar bundles older Kotlin 2.4.20 and
kotlinx-serialization 1.11.0 under different JarJar coordinates
(group="org.jetbrains.kotlinx" vs KFF's group=""), causing NeoForge JarSelector
to emit duplicate-ID warnings and non-deterministically mix
kotlinx-serialization-core 1.13.0 with kotlinx-serialization-json 1.11.0.

Usage:
    python port/tools/patch_swarm_p3f_libipn_jij_26_4.py --check <mods_dir_or_jar>
    python port/tools/patch_swarm_p3f_libipn_jij_26_4.py --apply <mods_dir_or_jar>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

SIG_EXTS = (".sf", ".rsa", ".dsa", ".ec")
FIXED_DATE_TIME = (1980, 1, 1, 0, 0, 0)
REDUNDANT_KOTLIN_PREFIXES = (
    "META-INF/jarjar/kotlin-stdlib",
    "META-INF/jarjar/kotlin-reflect",
    "META-INF/jarjar/kotlinx-coroutines-",
    "META-INF/jarjar/kotlinx-serialization-",
)


def is_redundant_kotlin_jij(path: str) -> bool:
    norm = path.replace("\\", "/")
    return norm.endswith(".jar") and any(
        norm.startswith(prefix) for prefix in REDUNDANT_KOTLIN_PREFIXES
    )


def strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    """Remove per-entry digest sections and signature headers, handling RFC 72-byte folds."""
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    # Unfold continuation lines before filtering main section only.
    main_section = text.split("\n\n", 1)[0]
    unfolded: list[str] = []
    for line in main_section.split("\n"):
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        elif line:
            unfolded.append(line)
    kept = [
        ln for ln in unfolded
        if not re.match(r"^[A-Za-z0-9_-]+-Digest(-Manifest(-Main-Attributes)?)?:", ln)
    ]
    return ("\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def inspect_jar(jar_path: Path) -> tuple[bool, list[str]]:
    """Return (is_libipn_target, list_of_redundant_entries_present)."""
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            toml_name = None
            for cand in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if cand in names:
                    toml_name = cand
                    break
            if toml_name is None:
                return False, []
            toml_text = zf.read(toml_name).decode("utf-8", errors="replace")
            if not re.search(r'(?m)^\s*modId\s*=\s*"libipn"\s*$', toml_text):
                return False, []
            redundant = sorted(n for n in names if is_redundant_kotlin_jij(n))
            if "META-INF/jarjar/metadata.json" in names:
                try:
                    meta = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8"))
                    meta_hits = [
                        j.get("path", "")
                        for j in meta.get("jars", [])
                        if is_redundant_kotlin_jij(j.get("path", ""))
                    ]
                    for h in meta_hits:
                        if h not in redundant:
                            redundant.append(h)
                    redundant.sort()
                except Exception:
                    pass
            return True, redundant
    except zipfile.BadZipFile:
        return False, []


def patch_jar(jar_path: Path) -> bool:
    """Deterministically strip redundant Kotlin JiJ entries from libIPN jar."""
    is_target, redundant = inspect_jar(jar_path)
    if not is_target or not redundant:
        return False

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".libipn_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            had_sigs = any(
                n.upper().startswith("META-INF/") and n.lower().endswith(SIG_EXTS)
                for n in zin.namelist()
            )
            entries: list[tuple[str, bytes, bool]] = []
            for info in sorted(zin.infolist(), key=lambda i: i.filename):
                name = info.filename
                if is_redundant_kotlin_jij(name):
                    continue
                if name.upper().startswith("META-INF/") and name.lower().endswith(SIG_EXTS):
                    continue
                if name == "META-INF/jarjar/metadata.json":
                    meta = json.loads(zin.read(name).decode("utf-8"))
                    kept_jars = [
                        j for j in meta.get("jars", [])
                        if not is_redundant_kotlin_jij(j.get("path", ""))
                    ]
                    if not kept_jars:
                        continue
                    meta["jars"] = kept_jars
                    data = (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                    entries.append((name, data, False))
                    continue
                if info.is_dir():
                    if name == "META-INF/jarjar/":
                        continue
                    entries.append((name, b"", True))
                    continue
                data = zin.read(name)
                if had_sigs and name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                entries.append((name, data, False))

        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name, data, is_dir in entries:
                zi = zipfile.ZipInfo(name, date_time=FIXED_DATE_TIME)
                if is_dir:
                    zi.compress_type = zipfile.ZIP_STORED
                    zi.external_attr = (0o40755 << 16) | 0x10
                    zout.writestr(zi, b"")
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o100644 << 16
                    zout.writestr(zi, data)

        os.replace(tmp_path, jar_path)
        return True
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def collect_jars(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(target.glob("*.jar"))
    return []


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Strip redundant Kotlin JiJ jars from libIPN 26.4.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if clean, 1 if unpatched libIPN found.")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently.")
    parser.add_argument("target", type=Path, help="Path to mods directory or single jar.")
    args = parser.parse_args(argv)

    jars = collect_jars(args.target)
    if not jars:
        print(f"No .jar files found at {args.target}", file=sys.stderr)
        return 2

    found_targets = 0
    unpatched = 0
    for jp in jars:
        is_target, redundant = inspect_jar(jp)
        if not is_target:
            continue
        found_targets += 1
        if args.check:
            if redundant:
                unpatched += 1
                print(f"UNPATCHED {jp.name}: {len(redundant)} redundant Kotlin JiJ jar(s): {redundant}")
            else:
                print(f"OK {jp.name}: 0 redundant Kotlin JiJ jars (sha256={sha256_file(jp)})")
        else:
            if redundant:
                patch_jar(jp)
                _, after = inspect_jar(jp)
                if after:
                    print(f"FAIL {jp.name}: still has {after}", file=sys.stderr)
                    return 1
                print(f"PATCHED {jp.name}: stripped {len(redundant)} Kotlin JiJ jar(s) (sha256={sha256_file(jp)})")
            else:
                print(f"UNCHANGED {jp.name}: already clean (sha256={sha256_file(jp)})")

    if found_targets == 0:
        print(f"SKIP: no libipn jar found in {args.target}")
        return 0
    if args.check and unpatched > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
