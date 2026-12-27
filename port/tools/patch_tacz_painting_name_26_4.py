#!/usr/bin/env python3
"""Fix double-encoded minecraft:custom_name in TaCZ blood_strike_1 painting recipe (MC 26.4).

Root cause:
  In tacz-neoforge-26.4-1.2.0-hotfix2.jar, data/tacz/recipe/misc/blood_strike_1.json
  encodes result.item.components["minecraft:custom_name"] as a JSON string:
    "{\\"translate\\":\\"item.tacz.painting.blood_strike_1\\"}"
  In MC 1.21.5+ / 26.4, DataComponents.CUSTOM_NAME uses ComponentSerialization.CODEC
  whose Codec.STRING branch maps straight to Component.literal(String), so crafting the
  painting displays the raw JSON text instead of translating the existing lang key
  "item.tacz.painting.blood_strike_1" ("§eTaCZ x BloodStrike Collaboration - ETHAN").

Fix:
  Replace that JSON string with the text-component object:
    {"translate": "item.tacz.painting.blood_strike_1"}

Usage:
  python port/tools/patch_tacz_painting_name_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_tacz_painting_name_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_tacz_painting_name_26_4.py --self-test
"""
from __future__ import annotations

import argparse
import json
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

TARGET_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
ENTRY = "data/tacz/recipe/misc/blood_strike_1.json"
KEY = "minecraft:custom_name"
EXPECTED_STR = '{"translate":"item.tacz.painting.blood_strike_1"}'
EXPECTED_OBJ = {"translate": "item.tacz.painting.blood_strike_1"}


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        return path / TARGET_JAR
    return path


def inspect_entry(raw: bytes) -> tuple[str, bytes | None]:
    """Return ('patched'|'unpatched'|'unexpected', patched_bytes_or_none)."""
    text = raw.decode("utf-8")
    obj = json.loads(text)
    components = obj.get("result", {}).get("item", {}).get("components")
    if not isinstance(components, dict) or KEY not in components:
        return "unexpected", None
    val = components[KEY]
    if val == EXPECTED_OBJ:
        return "patched", None
    if isinstance(val, str) and val == EXPECTED_STR:
        components[KEY] = EXPECTED_OBJ
        newline = "\r\n" if "\r\n" in text else "\n"
        trailing_nl = newline if text.endswith("\n") else ""
        patched = json.dumps(obj, indent=2, ensure_ascii=False).replace("\n", newline) + trailing_nl
        return "unpatched", patched.encode("utf-8")
    return "unexpected", None


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    data = new_bytes if name == entry_name else zin.read(name)
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if ENTRY not in zf.namelist():
            print(f"MISSING_ENTRY: {ENTRY} in {jar_path.name}", file=sys.stderr)
            return 2
        state, _ = inspect_entry(zf.read(ENTRY))
    if state == "patched":
        print(f"{jar_path.name}: PATCHED ({ENTRY})")
        return 0
    if state == "unpatched":
        print(f"{jar_path.name}: UNPATCHED ({ENTRY} double-encoded {KEY})")
        return 1
    print(f"UNEXPECTED: {ENTRY} {KEY} in {jar_path.name}", file=sys.stderr)
    return 2


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if ENTRY not in zf.namelist():
            print(f"MISSING_ENTRY: {ENTRY} in {jar_path.name}", file=sys.stderr)
            return 2
        state, patched_bytes = inspect_entry(zf.read(ENTRY))
    if state == "patched":
        print(f"{jar_path.name}: ALREADY_PATCHED ({ENTRY})")
        return 0
    if state != "unpatched" or patched_bytes is None:
        print(f"UNEXPECTED: {ENTRY} {KEY} in {jar_path.name}", file=sys.stderr)
        return 2
    rewrite_jar(jar_path, ENTRY, patched_bytes)
    print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
    return 0


def self_test() -> int:
    sample = {
        "materials": [{"item": "#c:rods/wooden", "count": 8}],
        "result": {
            "type": "custom",
            "group": "tacz:misc",
            "item": {
                "id": "minecraft:painting",
                "count": 1,
                "components": {
                    "minecraft:entity_data": '{id:"minecraft:painting",variant:"tacz:blood_strike_1"}',
                    KEY: EXPECTED_STR,
                },
            },
        },
        "type": "tacz:gun_smith_table_crafting",
    }
    raw = (json.dumps(sample, indent=2) + "\n").encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="tacz_paint_selftest_") as td:
        jar1 = Path(td) / TARGET_JAR
        with zipfile.ZipFile(jar1, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(zipfile.ZipInfo(ENTRY, date_time=(2026, 1, 1, 0, 0, 0)), raw)
        assert check_jar(jar1) == 1, "unpatched jar must return rc=1"
        assert apply_jar(jar1) == 0, "apply failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must return rc=0"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        assert sha256_file(jar1) == h1, "apply must be idempotent"
        with zipfile.ZipFile(jar1, "r") as zf:
            parsed = json.loads(zf.read(ENTRY).decode("utf-8"))
        assert parsed["result"]["item"]["components"][KEY] == EXPECTED_OBJ
        assert parsed["result"]["item"]["components"]["minecraft:entity_data"] == sample["result"]["item"]["components"]["minecraft:entity_data"]
        print(f"SELF_TEST_PASS IDEM=True NEG=True sha256={h1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", type=Path, metavar="PATH")
    g.add_argument("--apply", type=Path, metavar="PATH")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check is not None:
        return check_jar(resolve_jar(args.check))
    return apply_jar(resolve_jar(args.apply))


if __name__ == "__main__":
    raise SystemExit(main())
