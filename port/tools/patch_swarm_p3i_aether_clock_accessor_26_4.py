#!/usr/bin/env python3
"""p3i fix for Aether P0 client crash entering `aether:the_aether` (`ClientClockInstanceAccessor`).

Root cause (board #469 / #470 — live RTX 5090 client crash on entering The Aether):
  `aether-26.4-1.5.10-neoforge.jar` compiles
  `com/aetherteam/aether/mixin/mixins/client/accessor/ClientClockInstanceAccessor.class`
  (`@Mixin(ClientClockManager$ClientClockInstance.class)` with
  `@Accessor("totalTicks") void aether$setTotalTicks(long)`), and
  `DimensionClientHooks.lambda$tickTime$0` casts `ClientClockInstance` to
  `ClientClockInstanceAccessor` on every client tick inside `aether:the_aether`.
  However, `client.accessor.ClientClockInstanceAccessor` was omitted from the
  `"client"` array in `aether.mixins.json`, causing SpongePowered Mixin to throw:
    `IllegalClassLoadError: Illegal classload request for accessor mixin
     com.aetherteam.aether.mixin.mixins.client.accessor.ClientClockInstanceAccessor`
  immediately upon entering The Aether.
  Verified against MC 26.4 `net.minecraft.client.ClientClockManager$ClientClockInstance`:
  `private long totalTicks` exists (non-final, descriptor `J`) and
  `AetherMixinPlugin.shouldApplyMixin` returns `true` for this accessor.

Fix (idempotent, deterministic, content-matched, pure stdlib):
  Registers `"client.accessor.ClientClockInstanceAccessor"` inside the `"client"`
  array of `aether.mixins.json` (only when the accessor `.class` is present in
  the jar) and verifies archive integrity and JSON validity before atomic replace.

Usage:
  python -B port/tools/patch_swarm_p3i_aether_clock_accessor_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3i_aether_clock_accessor_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

MIXIN_JSON = "aether.mixins.json"
ACCESSOR_CLASS = "com/aetherteam/aether/mixin/mixins/client/accessor/ClientClockInstanceAccessor.class"
ACCESSOR_ENTRY = "client.accessor.ClientClockInstanceAccessor"
ANCHOR_ENTRY = "client.accessor.ButtonAccessor"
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


def is_aether_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return MIXIN_JSON in names and ACCESSOR_CLASS in names
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            if is_aether_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def patch_mixin_json(raw: bytes) -> bytes | None:
    text = raw.decode("utf-8")
    data = json.loads(text)
    client = data.get("client")
    if not isinstance(client, list):
        raise ValueError(f"Expected 'client' list in {MIXIN_JSON}")
    if ACCESSOR_ENTRY in client:
        return None
    if ANCHOR_ENTRY in client:
        client.insert(client.index(ANCHOR_ENTRY) + 1, ACCESSOR_ENTRY)
    else:
        client.append(ACCESSOR_ENTRY)
    rendered = json.dumps(data, indent=2, ensure_ascii=False)
    if text.endswith("\n"):
        rendered += "\n"
    return rendered.encode("utf-8")


def process_jar(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        patched = patch_mixin_json(z.read(MIXIN_JSON))

    if patched is None:
        print(f"ALREADY_PATCHED: {jar_path} ({ACCESSOR_ENTRY} registered)")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (missing {ACCESSOR_ENTRY} in {MIXIN_JSON})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3i_aca_", suffix=".jar", dir=str(jar_path.parent))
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
                data = patched if info.filename == MIXIN_JSON else zin.read(info.filename)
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
            ver = json.loads(zv.read(MIXIN_JSON).decode("utf-8"))
            if ACCESSOR_ENTRY not in ver.get("client", []):
                raise RuntimeError(f"Post-write verification failed: {ACCESSOR_ENTRY} missing")

        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} (registered {ACCESSOR_ENTRY} in {MIXIN_JSON})")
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
    ap.add_argument("targets", nargs="+", help="mods directory or Aether jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Aether jars with {ACCESSOR_CLASS} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        rc = 0
        for jar_path in targets:
            r = process_jar(jar_path, args.apply)
            if r > rc:
                rc = r
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
