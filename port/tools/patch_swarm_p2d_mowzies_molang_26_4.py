#!/usr/bin/env python3
"""Swarm Phase 2d (#343) Mowzie's Mobs NaN Molang animation patcher for MC 26.4.

Fixes 7 Blockbench-exported literal `NaN` Molang tokens across 2 animation files
in `mowziesmobs-26.4-1.8.2.jar` that triggered `Geckolib.CompoundException` in
`MathParser` during startup (surfaced once PR #31 N34 copied `animations/` into
`geckolib/animations/`):

  1. assets/mowziesmobs/animations/elokosa.animation.json (`attack_single`, 3 sites)
     - Strip trailing ` -NaN` on the 3 `0.6` keyframes (L55480, L55511, L55542),
       matching neighboring `0.2`/`0.8` keyframes (`Math.cos((query.anim_time - t) * 180) * -4`).
  2. assets/mowziesmobs/animations/umvuthi.animation.json (`supernova`, 4 sites)
     - Replace `NaN` with `0` on the 4 `0.625`/`1.4583` keyframes (L7914, L7918,
       L8230, L8234), preserving the mirrored limb pair (`0-(...)` / `-(0-(...))`)
       centered around 0 to match neighboring `0.5417` keyframes.

Preserves exact CRLF formatting and indentation (surgical string replacements,
no JSON re-serialization), and updates both `animations/<f>` and its N34 mirror
`geckolib/animations/animations/<f>.json` identically (when present) so
`patch_swarm_run15_mobs_26_4.py --check` stays RC=0.

Usage:
  python port/tools/patch_swarm_p2d_mowzies_molang_26_4.py --check [mods_dir]
  python port/tools/patch_swarm_p2d_mowzies_molang_26_4.py --apply [mods_dir]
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

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))

MOWZIES_JAR = "mowziesmobs-26.4-1.8.2.jar"
OWNED_JARS = frozenset({MOWZIES_JAR})
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
NAN_INF_RE = re.compile(r"(?<![A-Za-z0-9_])(?:nan|infinity|-inf|\+inf)(?![A-Za-z0-9_])", re.IGNORECASE)

# (relative_under_assets_mowziesmobs, tuple of (old, new, expected_count))
ANIMATION_FIXES: tuple[tuple[str, tuple[tuple[str, str, int], ...]], ...] = (
    (
        "animations/elokosa.animation.json",
        (
            (
                '"27.5+Math.cos((query.anim_time - 0.5) * 180) * -4 -NaN"',
                '"27.5+Math.cos((query.anim_time - 0.5) * 180) * -4"',
                1,
            ),
            (
                '"40+Math.cos((query.anim_time - 0.75) * 180) * -4 -NaN"',
                '"40+Math.cos((query.anim_time - 0.75) * 180) * -4"',
                1,
            ),
            (
                '"20+Math.cos((query.anim_time - 1) * 180) * -4 -NaN"',
                '"20+Math.cos((query.anim_time - 1) * 180) * -4"',
                1,
            ),
        ),
    ),
    (
        "animations/umvuthi.animation.json",
        (
            (
                '"NaN-(math.sin(query.anim_time * 2800) * 3)"',
                '"0-(math.sin(query.anim_time * 2800) * 3)"',
                2,
            ),
            (
                '"-(NaN-(math.sin(query.anim_time * 2800) * 3))"',
                '"-(0-(math.sin(query.anim_time * 2800) * 3))"',
                2,
            ),
        ),
    ),
)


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


def _patch_text(entry: str, raw: bytes, rules: tuple[tuple[str, str, int], ...]) -> tuple[bytes, int]:
    text = raw.decode("utf-8")
    changed = 0
    for old, new, expected in rules:
        old_cnt = text.count(old)
        new_cnt = text.count(new)
        if old_cnt == 0 and new_cnt == expected:
            continue
        if old_cnt == expected and new_cnt == 0:
            text = text.replace(old, new)
            changed += old_cnt
            continue
        raise RuntimeError(
            f"{entry}: unexpected count for {old!r} (old={old_cnt}, new={new_cnt}, expected={expected})"
        )
    if NAN_INF_RE.search(text):
        raise RuntimeError(f"{entry}: residual NaN/Inf token remains after replacement")
    if changed:
        json.loads(text)
    return text.encode("utf-8"), changed


def _rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    seen.add(name)
                    payload = updates[name]
                    modified = True
                else:
                    payload = zin.read(name)
                    modified = False
                zinfo = zipfile.ZipInfo(
                    filename=name,
                    date_time=FIXED_ZIP_TIME if modified else zi.date_time,
                )
                ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                zinfo.compress_type = ctype
                zinfo.external_attr = zi.external_attr
                if not modified:
                    zinfo.comment = zi.comment
                    zinfo.extra = zi.extra
                if ctype == zipfile.ZIP_STORED:
                    zinfo.file_size = len(payload)
                    zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)
                else:
                    zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        missing = set(updates) - seen
        if missing:
            raise RuntimeError(f"{jar_path.name}: missing updated entries: {sorted(missing)}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool) -> int:
    jar_path = mods_dir / MOWZIES_JAR
    if not jar_path.is_file():
        print(f"[MISS] {MOWZIES_JAR} not found in {mods_dir}", file=sys.stderr)
        return 1

    updates: dict[str, bytes] = {}
    problems = 0
    total_sites = 0
    checked_entries = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel, rules in ANIMATION_FIXES:
            primary = f"assets/mowziesmobs/{rel}"
            mirror = f"assets/mowziesmobs/geckolib/animations/{rel}.json"
            if primary not in names:
                print(f"[FAIL ] {MOWZIES_JAR} :: missing {primary}")
                problems += 1
                continue
            orig_primary = zf.read(primary)
            new_primary, cnt_p = _patch_text(primary, orig_primary, rules)
            checked_entries += 1
            if cnt_p:
                updates[primary] = new_primary
                total_sites += cnt_p
                if not apply:
                    problems += cnt_p
                print(f"[{'PATCH' if apply else 'FAIL '}] {MOWZIES_JAR} :: {primary} ({cnt_p} site(s))")
            else:
                print(f"[{'SKIP ' if apply else 'OK   '}] {MOWZIES_JAR} :: {primary}")

            if mirror in names:
                orig_mirror = zf.read(mirror)
                new_mirror, cnt_m = _patch_text(mirror, orig_mirror, rules)
                checked_entries += 1
                if new_mirror != new_primary:
                    # Keep N34 mirror byte-identical to primary so run15_mobs --check stays RC=0.
                    new_mirror = new_primary
                    cnt_m = max(cnt_m, 1)
                if new_mirror != orig_mirror:
                    updates[mirror] = new_mirror
                    total_sites += cnt_m
                    if not apply:
                        problems += cnt_m
                    print(f"[{'PATCH' if apply else 'FAIL '}] {MOWZIES_JAR} :: {mirror} ({cnt_m} site(s))")
                else:
                    print(f"[{'SKIP ' if apply else 'OK   '}] {MOWZIES_JAR} :: {mirror}")

    if apply:
        if problems:
            return 1
        if updates:
            _rewrite_jar(jar_path, updates)
            print(
                f"SUMMARY: applied {total_sites} site(s) across "
                f"{len(updates)}/{checked_entries} entry(ies) in {MOWZIES_JAR}"
            )
        else:
            print(f"SUMMARY: applied 0 site(s) across 0/{checked_entries} entry(ies) in {MOWZIES_JAR}")
        return 0

    print(f"Checked 1 jar ({checked_entries} entry(ies)): {problems} problem(s).")
    return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2d (#343) Mowzie's Mobs NaN Molang patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying the jar.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return run_patcher(mods_dir=mods_dir, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
