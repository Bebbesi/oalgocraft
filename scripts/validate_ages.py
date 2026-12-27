#!/usr/bin/env python3
"""Validate complete Age config coverage against the current item and structure registries."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGES_FILE = ROOT / "config" / "oalgocraft" / "ages.json"
REGISTRY_FILE = ROOT / "_build" / "registry" / "items.txt"
GEAR_FILE = ROOT / "scripts" / "gear_spec.json"
sys.path.insert(0, str(ROOT / "scripts"))
import structure_ages  # noqa: E402


def main() -> int:
    if not REGISTRY_FILE.is_file():
        print(f"FAILED: missing {REGISTRY_FILE} (run python scripts/ci_registry.py unpack or /oalgocraft dump)")
        return 1
    config = json.loads(AGES_FILE.read_text(encoding="utf-8"))
    ids = {line.strip() for line in REGISTRY_FILE.read_text(encoding="utf-8").splitlines()
           if line.strip() and ":" in line}
    gear = json.loads(GEAR_FILE.read_text(encoding="utf-8"))
    errors = []
    ages = config.get("ages", [])
    if [a.get("id") for a in ages] != list(range(1, 17)):
        errors.append("ages must contain ids 1 through 16 in order")
    if config.get("fallback_age") != 16:
        errors.append("fallback_age must be 16 (unknown items fail closed)")
    ns = config.get("namespaces", {})
    missing_ns = sorted({item.split(":", 1)[0] for item in ids} - set(ns))
    if missing_ns:
        errors.append("registry namespaces without explicit mapping: " + ", ".join(missing_ns))
    item_map = config.get("items", {})
    for item, data in gear.items():
        if item_map.get(item) != data["age"]:
            errors.append(f"{item}: expected exact item age {data['age']}, got {item_map.get(item)!r}")
    for group in (item_map, ns, config.get("tags", {}), config.get("dimensions", {})):
        for key, age in group.items():
            if type(age) is not int or not 1 <= age <= 16:
                errors.append(f"{key}: invalid age {age!r}")
    exempt = config.get("exempt_items", [])
    if not isinstance(exempt, list) or not all(isinstance(e, str) and e.strip() for e in exempt):
        errors.append("exempt_items must be a list of non-empty strings")
    for rule in config.get("patterns", []):
        if (not isinstance(rule, dict) or not isinstance(rule.get("pattern"), str)
                or type(rule.get("age")) is not int or not 1 <= rule["age"] <= 16):
            errors.append(f"invalid pattern rule: {rule!r}")
    # Structures: every structure namespace mapped, boss structures open by their boss's Age, pirates not early.
    rules = structure_ages.StructureRules(config)
    registry = structure_ages.load_registry()
    if registry is None:
        registry = {sid: [] for sid in structure_ages.jar_structures()}
        print("note: no _build/registry/structure_ages.tsv (run /oalgocraft dump); structures checked against the mod jars only")
    s_errors, s_warnings = structure_ages.check(rules, registry)
    s_errors += structure_ages.codex_landmark_errors(rules, registry)
    errors += s_errors
    for w in s_warnings:
        print(f"warning: {w}")
    if errors:
        print(f"FAILED with {len(errors)} error(s):")
        for error in errors[:80]:
            print(f" - {error}")
        return 1
    print(f"PASS: {len(ages)} Ages, {len(ids)} registry items covered by {len(ns)} namespace rules, {len(item_map)} exact item rules, {len(config.get('patterns', []))} ordered patterns, {len(config.get('tags', {}))} tag rules; "
          f"{len(registry)} structures covered by {len(rules.namespaces)} structure namespace rules, "
          f"{len(rules.ids)} ids, {len(rules.patterns)} patterns, {len(structure_ages.BOSS_STRUCTURES)} boss anchors held.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
