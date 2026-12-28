#!/usr/bin/env python3
"""Wave 6 (w6_lowcode) MC 26.4 Low-Code Resource/Datapack/TOML Auditor & Optimizer.

Targets:
  - C1-LowCode-Compat-Suite-26.4.jar
  - R5-LowCode-Compat-Suite-26.4.jar

Audits every entry in each low-code suite JAR:
  - ZIP integrity (verify_zip_integrity) and zero stray .class / JAR signature entries.
  - META-INF/neoforge.mods.toml: valid UTF-8 (no BOM), valid TOML, no deprecated
    modLoader="lowcodefml" or loaderVersion lines, valid [[mods]] entries.
  - All .json and .mcmeta files: valid UTF-8 (no BOM), valid JSON syntax, zero duplicate
    keys, MC 26.4 singular datapack directory checks (recipe/loot_table/tags/item/block).

CLI contract:
  --check <jar1> [jar2 ...]  Exit 0 if valid & up-to-date, 1 if fixable issues pending, 2 on error.
  --apply <jar1> [jar2 ...]  Apply fixes atomically & verify (idempotent); exit 0 on success, 2 on error.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import is_signature_entry, rewrite_jar_atomic, verify_zip_integrity

UTF8_BOM = b"\xef\xbb\xbf"
LEGACY_DATAPACK_DIRS = (
    "/recipes/",
    "/loot_tables/",
    "/advancements/",
    "/tags/items/",
    "/tags/blocks/",
    "/tags/fluids/",
    "/tags/entity_types/",
)


def _parse_json_check_dups(text: str) -> tuple[Any, list[str]]:
    dup_keys: list[str] = []

    def hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                dup_keys.append(k)
            out[k] = v
        return out

    obj = json.loads(text, object_pairs_hook=hook)
    return obj, dup_keys


def audit_jar(jar_path: Path) -> tuple[dict[str, int], dict[str, bytes], list[str], list[str]]:
    """Audit all entries of a low-code suite JAR.

    Returns (stats, replacements, fixable_notes, fatal_errors).
    """
    verify_zip_integrity(jar_path)
    stats = {
        "entries_scanned": 0,
        "json_validated": 0,
        "toml_validated": 0,
        "boms_fixed": 0,
        "dup_json_keys_fixed": 0,
        "lowcode_toml_fixed": 0,
        "legacy_datapack_paths": 0,
    }
    replacements: dict[str, bytes] = {}
    fixable: list[str] = []
    errors: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if name.endswith("/"):
                continue
            stats["entries_scanned"] += 1

            if name.endswith(".class"):
                errors.append(f"Stray .class entry in low-code suite: {name}")
                continue
            if is_signature_entry(name):
                errors.append(f"Stray signature entry: {name}")
                continue

            if name.startswith("data/"):
                for legacy in LEGACY_DATAPACK_DIRS:
                    if legacy in name:
                        stats["legacy_datapack_paths"] += 1
                        errors.append(f"Legacy pre-1.21 datapack path: {name}")

            raw = zf.read(name)

            if name == "META-INF/neoforge.mods.toml" or name.endswith(".toml"):
                has_bom = raw.startswith(UTF8_BOM)
                clean_raw = raw[len(UTF8_BOM):] if has_bom else raw
                try:
                    text = clean_raw.decode("utf-8")
                    doc = tomllib.loads(text)
                except Exception as exc:
                    errors.append(f"Invalid TOML {name}: {exc}")
                    continue
                stats["toml_validated"] += 1

                if name == "META-INF/neoforge.mods.toml":
                    mods = doc.get("mods", [])
                    if not mods:
                        errors.append(f"{name}: missing [[mods]] entries")
                    for m in mods:
                        if not m.get("modId"):
                            errors.append(f"{name}: mod entry missing modId")
                        if m.get("version") == "${file.jarVersion}":
                            errors.append(f"{name}: unresolved ${{file.jarVersion}} for {m.get('modId')}")

                needs_lowcode_strip = (
                    name == "META-INF/neoforge.mods.toml"
                    and (doc.get("modLoader") == "lowcodefml" or "loaderVersion" in doc)
                )
                if has_bom or needs_lowcode_strip:
                    new_text = text
                    if needs_lowcode_strip:
                        lines = [
                            ln for ln in new_text.splitlines()
                            if not ln.lstrip().startswith(
                                ("modLoader ", "modLoader=", "loaderVersion ", "loaderVersion=")
                            )
                        ]
                        new_text = "\n".join(lines).lstrip("\n") + "\n"
                        tomllib.loads(new_text)
                        stats["lowcode_toml_fixed"] += 1
                        fixable.append(f"{name}: strip deprecated lowcodefml/loaderVersion")
                    if has_bom:
                        stats["boms_fixed"] += 1
                        fixable.append(f"{name}: strip UTF-8 BOM")
                    replacements[name] = new_text.encode("utf-8")

            elif name.endswith(".json") or name.endswith(".mcmeta"):
                has_bom = raw.startswith(UTF8_BOM)
                clean_raw = raw[len(UTF8_BOM):] if has_bom else raw
                try:
                    text = clean_raw.decode("utf-8")
                    obj, dups = _parse_json_check_dups(text)
                except Exception as exc:
                    errors.append(f"Invalid JSON {name}: {exc}")
                    continue
                stats["json_validated"] += 1

                if has_bom or dups:
                    if has_bom:
                        stats["boms_fixed"] += 1
                        fixable.append(f"{name}: strip UTF-8 BOM")
                    if dups:
                        stats["dup_json_keys_fixed"] += len(dups)
                        fixable.append(f"{name}: deduplicate {len(dups)} JSON key(s)")
                    normalized = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
                    json.loads(normalized)
                    replacements[name] = normalized.encode("utf-8")

    return stats, replacements, fixable, errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 6 MC 26.4 low-code suite auditor & optimizer.")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if valid & up-to-date, 1 if fixable pending, 2 on error.")
    grp.add_argument("--apply", action="store_true", help="Apply fixes atomically & verify (idempotent).")
    ap.add_argument("jars", nargs="+", help="Target low-code suite JAR file(s).")
    args = ap.parse_args()

    any_pending = False
    for raw in args.jars:
        jp = Path(raw)
        if not jp.is_file():
            print(f"ERROR: JAR not found: {jp}", file=sys.stderr)
            return 2
        try:
            stats, replacements, fixable, errors = audit_jar(jp)
            if errors:
                for err in errors:
                    print(f"ERROR {jp.name}: {err}", file=sys.stderr)
                return 2
            if args.check:
                if replacements:
                    any_pending = True
                    print(
                        f"PENDING {jp.name}: entries={stats['entries_scanned']} "
                        f"json={stats['json_validated']} toml={stats['toml_validated']} "
                        f"fixable={len(replacements)} ({'; '.join(fixable[:5])})"
                    )
                else:
                    print(
                        f"UP_TO_DATE {jp.name}: entries={stats['entries_scanned']} "
                        f"json={stats['json_validated']} toml={stats['toml_validated']} issues=0"
                    )
            else:
                if replacements:
                    rewrite_jar_atomic(jp, replacements)
                    verify_zip_integrity(jp)
                    print(
                        f"APPLIED {jp.name}: entries={stats['entries_scanned']} "
                        f"json={stats['json_validated']} toml={stats['toml_validated']} "
                        f"patched={len(replacements)} "
                        f"(boms={stats['boms_fixed']}, dup_keys={stats['dup_json_keys_fixed']}, "
                        f"lowcode_toml={stats['lowcode_toml_fixed']})"
                    )
                else:
                    print(
                        f"UNCHANGED {jp.name}: entries={stats['entries_scanned']} "
                        f"json={stats['json_validated']} toml={stats['toml_validated']} patched=0"
                    )
        except Exception as exc:
            print(f"ERROR on {jp}: {exc}", file=sys.stderr)
            return 2

    if args.check:
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
