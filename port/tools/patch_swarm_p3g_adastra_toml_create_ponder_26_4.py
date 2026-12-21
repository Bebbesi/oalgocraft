#!/usr/bin/env python3
"""p3g fix for Ad Astra duplicate `accessTransformers` TOML key & Create nested Ponder client mixins.

Root causes (identified by static sweep #55):
  1. `adastra-26.4-1.16.26-neoforge.jar :: META-INF/neoforge.mods.toml` defines
     both `accessTransformers = [  ]` (line 4) and `[[accessTransformers]]`
     (`file = "META-INF/accesstransformer.cfg"`, line 47), which is invalid TOML
     (`Cannot overwrite a value` in strict TOML parsers).
  2. `create-26.4-6.0.11.jar` embeds `META-INF/jarjar/ponder-neoforge-*.jar`,
     whose `ponder-common-client.mixins.json` lists `AbstractContainerScreenAccessor`
     and `GuiGraphicsExtractorAccessor` under `"mixins"` instead of `"client"`.

Fixes (idempotent, deterministic, content-matched, pure stdlib):
  1. Removes the redundant empty `accessTransformers = [  ]` line from Ad Astra's
     `META-INF/neoforge.mods.toml` and validates the output with `tomllib.loads`.
  2. Moves `AbstractContainerScreenAccessor` and `GuiGraphicsExtractorAccessor`
     from `"mixins"` to `"client"` inside Create's nested `ponder-neoforge-*.jar`
     while preserving `ZIP_STORED` on the nested JarJar archive.
  Strictly commutative with `patch_swarm_p3f_adastra_recipes_biomes_26_4.py`,
  `patch_swarm_p3g_adastra_jei_and_fluid_cap_26_4.py`, and
  `patch_swarm_p3f_fluid_tint_null_26_4.py`.

Usage:
  python -B port/tools/patch_swarm_p3g_adastra_toml_create_ponder_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3g_adastra_toml_create_ponder_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import time
import tomllib
import zipfile
import zlib
from pathlib import Path

MODS_TOML = "META-INF/neoforge.mods.toml"
PONDER_MIXIN = "ponder-common-client.mixins.json"
PONDER_CLIENT_MIXINS = (
    "AbstractContainerScreenAccessor",
    "GuiGraphicsExtractorAccessor",
)
PONDER_JIJ_RE = re.compile(r"^META-INF/jarjar/ponder-neoforge-[^/]+\.jar$")
EMPTY_AT_RE = re.compile(r"^[ \t]*accessTransformers[ \t]*=[ \t]*\[[ \t]*\][ \t]*\r?\n", re.MULTILINE)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def patch_adastra_toml(raw: bytes) -> bytes | None:
    text = raw.decode("utf-8")
    if "[[accessTransformers]]" not in text or not EMPTY_AT_RE.search(text):
        return None
    fixed = EMPTY_AT_RE.sub("", text, count=1)
    # Validate strict TOML parsing
    parsed = tomllib.loads(fixed)
    if not parsed.get("accessTransformers"):
        raise ValueError("Refusing to write neoforge.mods.toml without [[accessTransformers]]")
    return fixed.encode("utf-8")


def patch_nested_ponder_jar(raw_jar: bytes) -> bytes | None:
    with zipfile.ZipFile(io.BytesIO(raw_jar), "r") as zin:
        if PONDER_MIXIN not in zin.namelist():
            return None
        data = json.loads(zin.read(PONDER_MIXIN).decode("utf-8"))
        common = data.get("mixins")
        if not isinstance(common, list):
            return None
        to_move = [m for m in PONDER_CLIENT_MIXINS if m in common]
        if not to_move:
            return None
        client = data.get("client")
        if client is None:
            client = []
            data["client"] = client
        elif not isinstance(client, list):
            raise ValueError("Expected 'client' array in ponder-common-client.mixins.json")
        data["mixins"] = [m for m in common if m not in to_move]
        for m in to_move:
            if m not in client:
                client.append(m)
        new_json = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

        buf = io.BytesIO()
        seen: set[str] = set()
        with zipfile.ZipFile(buf, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                payload = new_json if info.filename == PONDER_MIXIN else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, payload)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
        out_bytes = buf.getvalue()
        with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("Nested ponder jar failed testzip()")
        return out_bytes


def classify_jar(jar_path: Path) -> str | None:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return None
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            if "earth/terrarium/adastra/compat264/CodecRecipeCompat.class" in names and MODS_TOML in names:
                return "adastra"
            if any(PONDER_JIJ_RE.match(n) for n in names):
                return "create_ponder_jij"
            return None
    except zipfile.BadZipFile:
        return None


def collect_targets(paths: list[str]) -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            kind = classify_jar(c)
            if kind is not None:
                seen.add(rc)
                out.append((c, kind))
    return out


def process_jar(jar_path: Path, kind: str, apply: bool) -> int:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as z:
        if kind == "adastra":
            fixed = patch_adastra_toml(z.read(MODS_TOML))
            if fixed is not None:
                replacements[MODS_TOML] = fixed
                notes.append("fix_dup_accessTransformers_toml")
        elif kind == "create_ponder_jij":
            for n in sorted(z.namelist()):
                if PONDER_JIJ_RE.match(n):
                    fixed = patch_nested_ponder_jar(z.read(n))
                    if fixed is not None:
                        replacements[n] = fixed
                        notes.append(f"nested_ponder_client_mixins:{Path(n).name}")

    if not replacements:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_atcp_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} ({', '.join(notes)})")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Ad Astra / Create jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Ad Astra or Create+Ponder JiJ jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        rc = 0
        for jar_path, kind in targets:
            r = process_jar(jar_path, kind, args.apply)
            if r > rc:
                rc = r
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
