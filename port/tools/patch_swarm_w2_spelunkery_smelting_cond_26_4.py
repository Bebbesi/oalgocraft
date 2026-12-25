#!/usr/bin/env python3
"""Idempotent patcher for Spelunkery copper_nugget_from_smelting NeoForge 26.4 condition key.

Root cause:
  Inside Supplementaries-Suite-26.4.jar, data/spelunkery/recipe/copper_nugget_from_smelting.json
  still uses the legacy top-level key "conditions" instead of "neoforge:conditions" (unlike its
  five sibling copper_nugget recipes in the same folder). NeoForge 26.4 ignores bare "conditions",
  so the recipe loads even when Create is installed unless overridden by KubeJS (PR #661).

  When KubeJS PR #661 properly suppresses spelunkery:copper_nugget_from_smelting, pre-#661 player
  saves carrying that key in their recipe book emit a one-time ServerRecipeBook.loadRecipes error:
    Tried to load unrecognized recipe: ResourceKey[minecraft:recipe / spelunkery:copper_nugget_from_smelting] removed now.

Fix:
  Renames top-level "conditions" -> "neoforge:conditions" inside
  data/spelunkery/recipe/copper_nugget_from_smelting.json in Supplementaries-Suite-26.4.jar
  (matching kubejs/data/spelunkery/recipe/copper_nugget_from_smelting.json and the five sibling
  spelunkery copper nugget recipes), making the JAR itself self-contained even without KubeJS.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR_NAME = "Supplementaries-Suite-26.4.jar"
TARGET_ENTRY = "data/spelunkery/recipe/copper_nugget_from_smelting.json"


def _transform_recipe(raw: bytes) -> tuple[str, bytes | None]:
    text = raw.decode("utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {TARGET_ENTRY}")
    has_legacy = "conditions" in data
    has_nf = "neoforge:conditions" in data
    if has_nf and not has_legacy:
        return "ALREADY", None
    if not has_legacy:
        raise ValueError(f"Unexpected schema in {TARGET_ENTRY}: missing both 'conditions' and 'neoforge:conditions'")
    if has_nf:
        # Remove redundant legacy key while keeping neoforge:conditions
        new_data = {k: v for k, v in data.items() if k != "conditions"}
    else:
        # Preserve original key order while renaming conditions -> neoforge:conditions
        new_data = {("neoforge:conditions" if k == "conditions" else k): v for k, v in data.items()}
    newline = "\r\n" if "\r\n" in text else "\n"
    trailing = newline if text.endswith(("\n", "\r")) else ""
    out = (json.dumps(new_data, indent=2) + trailing).replace("\n", newline)
    return "PATCHED", out.encode("utf-8")


def process_jar(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            print(f"ERROR: missing {TARGET_ENTRY} in {jar_path.name}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_ENTRY)

    status, updated = _transform_recipe(raw)
    if status == "ALREADY":
        print(f"ALREADY: {jar_path.name} ({TARGET_ENTRY})")
        return 0
    if not apply:
        print(f"PENDING: {jar_path.name} ({TARGET_ENTRY})")
        return 1

    assert updated is not None
    rewrite_jar_atomic(jar_path, {TARGET_ENTRY: updated})
    verify_zip_integrity(jar_path)
    print(f"PATCHED: {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


def self_test(source_jar: Path | None) -> int:
    sample = json.dumps({
        "conditions": [{"type": "neoforge:not", "value": {"modid": "create", "type": "neoforge:mod_loaded"}}],
        "type": "minecraft:smelting",
        "group": "copper_nugget",
        "ingredient": "spelunkery:raw_copper_nugget",
        "result": {"id": "spelunkery:copper_nugget"},
        "experience": 0.1,
        "cookingtime": 23,
    }, indent=2) + "\n"

    with tempfile.TemporaryDirectory(prefix="w2_spel_st_") as td:
        tmp = Path(td)
        jar_a = tmp / "a.jar"
        jar_b = tmp / "b.jar"
        if source_jar is not None:
            data = source_jar.read_bytes()
            jar_a.write_bytes(data)
            jar_b.write_bytes(data)
        else:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                zi = zipfile.ZipInfo(TARGET_ENTRY, date_time=(1980, 1, 1, 0, 0, 0))
                z.writestr(zi, sample.encode("utf-8"))
            jar_a.write_bytes(buf.getvalue())
            jar_b.write_bytes(buf.getvalue())

        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n")
        neg_ok = process_jar(neg_jar, apply=False) == 2

        rc_pre = process_jar(jar_a, apply=False)
        rc_app1 = process_jar(jar_a, apply=True)
        h1 = sha256_file(jar_a)
        rc_chk = process_jar(jar_a, apply=False)
        rc_app2 = process_jar(jar_a, apply=True)
        h2 = sha256_file(jar_a)
        process_jar(jar_b, apply=True)
        hb = sha256_file(jar_b)
        verify_zip_integrity(jar_a)

        with zipfile.ZipFile(jar_a, "r") as z:
            parsed = json.loads(z.read(TARGET_ENTRY).decode("utf-8"))
        schema_ok = ("neoforge:conditions" in parsed and "conditions" not in parsed)
        idem = (rc_app1 == 0 and rc_chk == 0 and rc_app2 == 0 and h1 == h2)
        det = (h1 == hb)
        ok = (rc_pre in (0, 1)) and idem and det and neg_ok and schema_ok
        print(f"SELF_TEST PRE={rc_pre} IDEM={idem} DET={det} NEG={neg_ok} SCHEMA_OK={schema_ok} ZIP_OK=True OK={ok} SHA256={h1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, help=f"Path to {TARGET_JAR_NAME}")
    ap.add_argument("target", nargs="?", type=Path, help="Optional jar path or mods directory")
    args = ap.parse_args()

    jar_path = args.jar or args.target
    if jar_path is not None and jar_path.is_dir():
        jar_path = jar_path / TARGET_JAR_NAME

    if args.self_test:
        return self_test(jar_path)
    if jar_path is None:
        ap.error("--jar or target path is required")
    return process_jar(jar_path, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
