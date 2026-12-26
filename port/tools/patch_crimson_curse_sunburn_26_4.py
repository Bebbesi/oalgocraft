#!/usr/bin/env python3
"""Deterministic, idempotent datapack patcher for Crimson Curse sunlight burn damage.

Targets `data/crimson_curse/function/crimson_invaders.mcfunction` inside
`Worldgen-Suite-26.4.jar` (or standalone `crimson_curse-26.4.jar`) with ZERO
worldgen JSON edits (preserves SeedGen fingerprint bit-for-bit).

Root cause:
  `crimson_invaders.mcfunction` ran every tick for all `@e[team=Crimson_Invaders]`:
    `effect give @s[type=!creeper] fire_resistance infinite 0 true`
  This granted hidden infinite Fire Resistance to every undead Crimson Curse mob
  (`Crimsonified Human`, `Crimsonified Villager`, `Crimsonified Skeleton`,
  `Crimsonified Drowned`, `Crimsonified Bogged`, `Decayed` variants, `Raptor`,
  `Knight`, etc.), causing them to ignite in sunlight and burn visually while
  taking 0 damage.

Fix (`##OALGO_CC_SUNBURN_FIX_V1`):
  - Restricts automatic `fire_resistance` to fire-spawning mobs only:
    `Pyrobomber`, `Napalmer`, and `Napalmer_Demon`.
  - Clears any previously saved infinite `fire_resistance` once per entity
    (`tag=!Sunburn_FireRes_Cleared`) from all other Crimson Invaders so both
    already-spawned and newly-spawned undead Crimson mobs take normal sunlight
    and fire burn damage.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Worldgen-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_ENTRY = "data/crimson_curse/function/crimson_invaders.mcfunction"
MARKER = "##OALGO_CC_SUNBURN_FIX_V1"

OLD_LINE = "effect give @s[type=!creeper] fire_resistance infinite 0 true"
NEW_BLOCK = "\n".join(
    [
        MARKER,
        "effect give @s[tag=Pyrobomber] fire_resistance infinite 0 true",
        "effect give @s[tag=Napalmer] fire_resistance infinite 0 true",
        "effect give @s[tag=Napalmer_Demon] fire_resistance infinite 0 true",
        "effect clear @s[tag=!Pyrobomber,tag=!Napalmer,tag=!Napalmer_Demon,tag=!Sunburn_FireRes_Cleared] fire_resistance",
        "tag @s[tag=!Pyrobomber,tag=!Napalmer,tag=!Napalmer_Demon,tag=!Sunburn_FireRes_Cleared] add Sunburn_FireRes_Cleared",
    ]
)


def is_patched_text(text: str) -> bool:
    norm = text.replace("\r\n", "\n")
    return MARKER in norm and OLD_LINE not in norm


def patch_text(text: str) -> tuple[str, bool]:
    if is_patched_text(text):
        return text, False
    crlf = "\r\n" in text
    norm = text.replace("\r\n", "\n")
    if OLD_LINE not in norm:
        raise ValueError(f"Expected line not found in {TARGET_ENTRY}: {OLD_LINE}")
    patched = norm.replace(OLD_LINE, NEW_BLOCK, 1)
    if crlf:
        patched = patched.replace("\n", "\r\n")
    return patched, True


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            print(f"MISSING_ENTRY: {TARGET_ENTRY} in {jar_path}", file=sys.stderr)
            return 2
        text = zf.read(TARGET_ENTRY).decode("utf-8")
    patched = is_patched_text(text)
    print(f"{jar_path.name}: {'PATCHED' if patched else 'UNPATCHED'}")
    return 0 if patched else 1


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="cc_sunburn_") as td:
        out_jar = Path(td) / jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_ENTRY not in zin.namelist():
                print(f"MISSING_ENTRY: {TARGET_ENTRY} in {jar_path}", file=sys.stderr)
                return 2
            text = zin.read(TARGET_ENTRY).decode("utf-8")
            patched_text, changed = patch_text(text)
            if not changed:
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0
            patched_bytes = patched_text.encode("utf-8")

            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = (
                        zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
                    )
                    new_info.external_attr = info.external_attr
                    data = patched_bytes if name == TARGET_ENTRY else zin.read(name)
                    zout.writestr(new_info, data)
        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)

    print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
    return 0


def self_test() -> int:
    sample_raw = (
        "effect give @s[type=!creeper] fire_resistance infinite 0 true\r\n"
        "function crimson_curse:crimson_invaders_spore\r\n"
        "execute as @s[scores={Bloodlink_Power=1..2147483647}] run function crimson_curse:bloodlink_powered"
    )
    other_entry = "data/crimson_curse/worldgen/biome/test.json"
    other_data = b'{"has_precipitation":true}'

    with tempfile.TemporaryDirectory(prefix="cc_sunburn_selftest_") as td:
        tmp = Path(td)
        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo(TARGET_ENTRY, date_time=FIXED_ZIP_TIME), sample_raw.encode("utf-8"))
                zf.writestr(zipfile.ZipInfo(other_entry, date_time=FIXED_ZIP_TIME), other_data)

        assert check_jar(jar1) == 1, "unpatched jar must fail check (rc=1)"
        assert apply_jar(jar1) == 0, "apply1 failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must pass check (rc=0)"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        h1_idem = sha256_file(jar1)
        assert h1 == h1_idem, "not idempotent"
        assert apply_jar(jar2) == 0, "apply2 failed"
        h2 = sha256_file(jar2)
        assert h1 == h2, "not deterministic"
        with zipfile.ZipFile(jar1, "r") as zf:
            assert zf.read(other_entry) == other_data, "unrelated entry modified"
            out_txt = zf.read(TARGET_ENTRY).decode("utf-8")
            assert MARKER in out_txt and OLD_LINE not in out_txt
            assert "function crimson_curse:crimson_invaders_spore" in out_txt
        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check:
        return check_jar(args.jar)
    return apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
