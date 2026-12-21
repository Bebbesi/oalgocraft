#!/usr/bin/env python3
"""p3f fix for client-only mixins declared in common `mixins` arrays (MC 26.4).

Root cause (observed in `2026-12-20-1.log.gz` L860-L876 on dedicated server):
  5 mod jars declare 6 client-only mixins (targeting `net.minecraft.client.*`)
  inside the side-agnostic `"mixins"` array instead of `"client"`, causing
  11 `ClassNotFoundException` / `@Mixin target ... was not found` warnings on
  every dedicated server boot:
    - `fastipping.mixins.json`: `AddressResolverMixin` (`ServerAddressResolver`)
    - `journeymap.mixins.json`: `client.SalmonRendererAccessor` (`SalmonRenderer`)
    - `kubejs.mixins.json`: `DebugScreenOverlayMixin` (`DebugScreenOverlay`)
    - `openpartiesandclaims.mixins.json`: `MixinAbstractWidget` (`AbstractWidget`)
    - `ponder-common-client.mixins.json`: `AbstractContainerScreenAccessor`
      (`AbstractContainerScreen`), `GuiGraphicsExtractorAccessor` (`GuiGraphicsExtractor`)

Fix (idempotent, deterministic, content-matched, pure JSON rewrite):
  Moves those exact verified client-only entries from `"mixins"` to `"client"`
  in their respective mixin JSON files so Mixin only loads them on `CLIENT`,
  leaving client behavior 100% identical and dedicated server boot clean.

Usage:
  python -B port/tools/patch_swarm_p3f_server_client_mixins_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3f_server_client_mixins_26_4.py --check <mods_dir_or_jar>...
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

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

# Map of mixin-config entry path -> tuple of verified client-only mixin names to move from "mixins" to "client".
RULES: dict[str, tuple[str, ...]] = {
    "fastipping.mixins.json": ("AddressResolverMixin",),
    "journeymap.mixins.json": ("client.SalmonRendererAccessor",),
    "kubejs.mixins.json": ("DebugScreenOverlayMixin",),
    "openpartiesandclaims.mixins.json": ("MixinAbstractWidget",),
    "ponder-common-client.mixins.json": (
        "AbstractContainerScreenAccessor",
        "GuiGraphicsExtractorAccessor",
    ),
}


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def collect_targets(paths: list[str]) -> list[tuple[Path, list[str]]]:
    out: list[tuple[Path, list[str]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            if not c.is_file() or c.suffix.lower() != ".jar":
                continue
            rc = c.resolve()
            if rc in seen:
                continue
            try:
                with zipfile.ZipFile(c, "r") as z:
                    names = set(z.namelist())
            except zipfile.BadZipFile:
                continue
            matched = [cfg for cfg in RULES if cfg in names]
            if matched:
                seen.add(rc)
                out.append((c, matched))
    return out


def transform_mixin_json(raw: bytes, move_names: tuple[str, ...]) -> tuple[bytes | None, list[str]]:
    data = json.loads(raw.decode("utf-8"))
    common = data.get("mixins")
    if not isinstance(common, list):
        return None, []
    to_move = [m for m in move_names if m in common]
    if not to_move:
        return None, []
    client = data.get("client")
    if client is None:
        client = []
        data["client"] = client
    elif not isinstance(client, list):
        raise ValueError("Expected 'client' array in mixin config JSON")

    data["mixins"] = [m for m in common if m not in to_move]
    for m in to_move:
        if m not in client:
            client.append(m)
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), to_move


def process_jar(jar_path: Path, configs: list[str], apply: bool) -> int:
    replacements: dict[str, bytes] = {}
    moved_summary: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as z:
        for cfg in configs:
            updated, moved = transform_mixin_json(z.read(cfg), RULES[cfg])
            if updated is not None:
                replacements[cfg] = updated
                moved_summary.append(f"{cfg}: {', '.join(moved)}")

    if not replacements:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({'; '.join(moved_summary)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_clmixin_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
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
        print(f"PATCHED: {jar_path} ({'; '.join(moved_summary)})")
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
    ap.add_argument("targets", nargs="+", help="mods directory or target jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No target jars matching {list(RULES.keys())} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        rc = 0
        for jar_path, cfgs in targets:
            r = process_jar(jar_path, cfgs, args.apply)
            if r > rc:
                rc = r
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
