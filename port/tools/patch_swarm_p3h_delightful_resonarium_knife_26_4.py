#!/usr/bin/env python3
"""Idempotent patcher for delightful-neoforge-26.4-3.8.1.jar.

Fixes two MC 26.4 RegistryDataLoader crashes in Delightful:
1. `data/delightful/recipe/knives/smithing/resonarium_knife.json` (activated
   when `deeperdarker` is present) declares `"template": []`, which MC 26.4
   `minecraft:smithing_transform` rejects with `List must have contents`.
   Removing the empty `"template"` key lets the optional template field load.
2. `data/undergarden/recipe/gloomgourd_pie.json` overrides `The_Undergarden`'s
   unconditional `undergarden:gloomgourd_pie` recipe with a conditional recipe
   requiring `undergardendelight:gloomgourd_slice`. When `mod/delightful` loads
   after `mod/undergarden` without `undergardendelight`, the shadowed key is
   left unbound and aborts `MappedRegistry.freeze()`. Renaming it to
   `data/undergarden/recipe/gloomgourd_pie_undergardendelight.json` prevents
   shadowing while preserving the conditional recipe if `undergardendelight`
   is ever installed.

Usage:
  python patch_swarm_p3h_delightful_resonarium_knife_26_4.py --check <jar>
  python patch_swarm_p3h_delightful_resonarium_knife_26_4.py --apply <jar>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

KNIFE_ENTRY = "data/delightful/recipe/knives/smithing/resonarium_knife.json"
PIE_OLD_ENTRY = "data/undergarden/recipe/gloomgourd_pie.json"
PIE_NEW_ENTRY = "data/undergarden/recipe/gloomgourd_pie_undergardendelight.json"
MARKER_ENTRY = "META-INF/neoforge.mods.toml"


def _is_delightful_jar(zf: zipfile.ZipFile) -> bool:
    names = set(zf.namelist())
    if MARKER_ENTRY not in names or KNIFE_ENTRY not in names:
        return False
    toml = zf.read(MARKER_ENTRY).decode("utf-8", errors="ignore")
    return 'modId="delightful"' in toml or 'modId = "delightful"' in toml


def _fix_knife(raw: bytes) -> tuple[bool, bytes]:
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("type") != "minecraft:smithing_transform":
        return False, raw
    if "template" not in data or data["template"] != []:
        return False, raw
    del data["template"]
    fixed = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return True, fixed


def check_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if not _is_delightful_jar(zf):
            print(f"[ERROR] {jar_path} is not a matching delightful jar", file=sys.stderr)
            return 2
        names = set(zf.namelist())
        knife_needed, _ = _fix_knife(zf.read(KNIFE_ENTRY))
        pie_needed = PIE_OLD_ENTRY in names
        if knife_needed or pie_needed:
            reasons = []
            if knife_needed:
                reasons.append(f"{KNIFE_ENTRY} has empty template=[]")
            if pie_needed:
                reasons.append(f"{PIE_OLD_ENTRY} shadows undergarden:gloomgourd_pie")
            print(f"[NEEDS_PATCH] {jar_path}: {'; '.join(reasons)}")
            return 1
        print(f"[OK] {jar_path}: already patched")
        return 0


def apply_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if not _is_delightful_jar(zf):
            print(f"[ERROR] {jar_path} is not a matching delightful jar", file=sys.stderr)
            return 2
        names = set(zf.namelist())
        knife_needed, knife_bytes = _fix_knife(zf.read(KNIFE_ENTRY))
        pie_needed = PIE_OLD_ENTRY in names
        if not knife_needed and not pie_needed:
            print(f"[OK] {jar_path}: already patched (no-op)")
            return 0
        entries = []
        for info in zf.infolist():
            if info.filename == KNIFE_ENTRY and knife_needed:
                entries.append((info, info.filename, knife_bytes))
            elif info.filename == PIE_OLD_ENTRY and pie_needed:
                if PIE_NEW_ENTRY not in names:
                    entries.append((info, PIE_NEW_ENTRY, zf.read(info.filename)))
            else:
                entries.append((info, info.filename, zf.read(info.filename)))

    fd, tmp_name = tempfile.mkstemp(prefix=".delightful_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as out_zf:
            for info, out_name, payload in entries:
                new_info = zipfile.ZipInfo(filename=out_name, date_time=info.date_time)
                new_info.compress_type = info.compress_type
                new_info.external_attr = info.external_attr
                out_zf.writestr(new_info, payload)
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    print(f"[PATCHED] {jar_path}: knife_fixed={knife_needed} pie_renamed={pie_needed}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Fix MC 26.4 recipe bugs in delightful-neoforge-26.4-*.jar")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if needs patch")
    group.add_argument("--apply", action="store_true", help="Patch jar in place (idempotent)")
    parser.add_argument("jar", type=Path, help="Path to delightful-neoforge-26.4-*.jar")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"[ERROR] Jar not found: {args.jar}", file=sys.stderr)
        return 2
    return check_jar(args.jar) if args.check else apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
