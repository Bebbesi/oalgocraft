#!/usr/bin/env python3
"""Validate complete Age config coverage against the current item, dimension, and structure registries."""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGES_FILE = ROOT / "config" / "oalgocraft" / "ages.json"
REGISTRY_DIR = ROOT / "_build" / "registry"
REGISTRY_FILE = REGISTRY_DIR / "items.txt"
ITEM_AGES_FILE = REGISTRY_DIR / "item_ages.tsv"
DIMENSIONS_FILE = REGISTRY_DIR / "dimensions.txt"
GEAR_FILE = ROOT / "scripts" / "gear_spec.json"
sys.path.insert(0, str(ROOT / "scripts"))
import ci_registry  # noqa: E402
import structure_ages  # noqa: E402

FALLBACK_LOG_RE = re.compile(r"\[oalgocraft\]\s+(\d+)\s+items?\s+in\s+(\d+)\s+namespaces?\s+fall back to fallback_age=(\d+)")


def check_item_ages_fallback(item_ages_file: Path) -> list[str]:
    """Fail if any item in item_ages.tsv fell back to fallback_age=16 instead of an explicit rule."""
    if not item_ages_file.is_file():
        return []
    counts: collections.Counter[str] = collections.Counter()
    lines = item_ages_file.read_text(encoding="utf-8").splitlines()
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) >= 3 and parts[2].strip() == "fallback_age":
            ns = parts[0].split(":", 1)[0]
            counts[ns] += 1
    if not counts:
        return []
    total = sum(counts.values())
    detail = ", ".join(f"{ns}={cnt}" for ns, cnt in counts.most_common(25))
    return [f"{total} item(s) in {len(counts)} namespace(s) resolved via fallback_age=16: {detail}"]


def check_dimensions_coverage(config: dict, dimensions_file: Path) -> list[str]:
    """Fail if any registered dimension in dimensions.txt lacks an explicit ages.json -> dimensions entry."""
    if not dimensions_file.is_file():
        return []
    reg_dims = {line.strip() for line in dimensions_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and ":" in line}
    mapped_dims = set(config.get("dimensions", {}))
    missing = sorted(reg_dims - mapped_dims)
    if not missing:
        return []
    return ["registered dimensions missing from ages.json -> dimensions: " + ", ".join(missing)]


def check_server_log_fallbacks(log_file: Path) -> list[str]:
    """Fail if a live NeoForge server log reports items falling back to fallback_age=16."""
    if not log_file.is_file():
        return [f"missing server log file: {log_file}"]
    errors: list[str] = []
    for line in log_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if FALLBACK_LOG_RE.search(line):
            errors.append("server log fallback_age regression: " + line.strip())
    return errors


def check_latexcraft_source_coverage(config: dict, root: Path = ROOT) -> tuple[list[str], dict[str, int]]:
    """Verify all source-declared LatexCraft items, structures, biomes, and dimensions stay cleanly Age-mapped."""
    mod_res = root / "port" / "mods-src" / "latexcraft" / "src" / "main" / "resources"
    if not mod_res.is_dir():
        return [], {}
    errors: list[str] = []

    if config.get("namespaces", {}).get("latexcraft") != 9:
        errors.append(
            f"latexcraft namespace must map to Age 9 (SpawnGateEvents entity gating), got {config.get('namespaces', {}).get('latexcraft')!r}"
        )

    dim_dir = mod_res / "data" / "latexcraft" / "dimension"
    dims = sorted(
        "latexcraft:" + p.relative_to(dim_dir).with_suffix("").as_posix()
        for p in dim_dir.rglob("*.json")
    ) if dim_dir.is_dir() else []
    mapped_dims = config.get("dimensions", {})
    for dim_id in dims:
        if mapped_dims.get(dim_id) != 9:
            errors.append(f"latexcraft dimension {dim_id}: expected Age 9 in ages.json -> dimensions, got {mapped_dims.get(dim_id)!r}")

    item_dir = mod_res / "assets" / "latexcraft" / "items"
    items: set[str] = {
        "latexcraft:" + p.relative_to(item_dir).with_suffix("").as_posix()
        for p in item_dir.rglob("*.json")
    } if item_dir.is_dir() else set()

    raw_tags: dict[str, set[str]] = {}
    for data_base in (mod_res / "data", root / "kubejs" / "data"):
        if not data_base.is_dir():
            continue
        for ns_dir in sorted(data_base.iterdir()):
            tdir = ns_dir / "tags" / "item"
            if not tdir.is_dir():
                continue
            for tf in sorted(tdir.rglob("*.json")):
                tid = f"{ns_dir.name}:" + tf.relative_to(tdir).with_suffix("").as_posix()
                data = json.loads(tf.read_text(encoding="utf-8"))
                vals = raw_tags.setdefault(tid, set())
                for entry in data.get("values", []):
                    val = entry.get("id") if isinstance(entry, dict) else entry
                    if isinstance(val, str):
                        vals.add(val)

    def _expand(tid: str, seen: set[str]) -> set[str]:
        if tid in seen:
            return set()
        seen.add(tid)
        out: set[str] = set()
        for v in raw_tags.get(tid, ()):
            if v.startswith("#"):
                out |= _expand(v[1:], seen)
            else:
                out.add(v)
        return out

    item_tags: dict[str, set[str]] = {}
    for tid in raw_tags:
        for member in _expand(tid, set()):
            if member.startswith("latexcraft:"):
                item_tags.setdefault(member, set()).add(tid)
                items.add(member)

    resolved = ci_registry.resolve_ages(config, sorted(items), item_tags)
    for item_id, (age, source) in sorted(resolved.items()):
        if source == "fallback_age":
            errors.append(f"{item_id}: fell back to fallback_age={age}")
        elif item_id == "latexcraft:latex_codex":
            if age != 1:
                errors.append(f"latexcraft:latex_codex: expected Age 1, got Age {age} ({source})")
        elif age != 9 and not (age == 16 and source.startswith("pattern ") and any(k in source for k in ("creative", "debug", "admin"))):
            errors.append(f"{item_id}: expected Age 9, got Age {age} ({source})")

    s_rules = structure_ages.StructureRules(config)
    if s_rules.namespaces.get("latexcraft") != 9:
        errors.append(
            f"latexcraft structure namespace must map to Age 9, got {s_rules.namespaces.get('latexcraft')!r}"
        )
    struct_dir = mod_res / "data" / "latexcraft" / "worldgen" / "structure"
    structs = sorted(
        "latexcraft:" + p.relative_to(struct_dir).with_suffix("").as_posix()
        for p in struct_dir.rglob("*.json")
    ) if struct_dir.is_dir() else []
    for sid in structs:
        s_age, s_src = s_rules.resolve(sid)
        if s_src == "fallback_age" or s_age != 9:
            errors.append(f"structure {sid}: expected Age 9, got Age {s_age} ({s_src})")

    biome_dir = mod_res / "data" / "latexcraft" / "worldgen" / "biome"
    biomes = list(biome_dir.rglob("*.json")) if biome_dir.is_dir() else []
    return errors, {
        "items": len(items),
        "structures": len(structs),
        "biomes": len(biomes),
        "dimensions": len(dims),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check-log", type=Path, default=None,
                    help="Optional live server latest.log to check for fallback_age=16 regressions")
    args = ap.parse_args(argv)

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
    errors += check_item_ages_fallback(ITEM_AGES_FILE)
    errors += check_dimensions_coverage(config, DIMENSIONS_FILE)
    if args.check_log is not None:
        errors += check_server_log_fallbacks(args.check_log)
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
    lc_errors, lc_stats = check_latexcraft_source_coverage(config)
    errors += lc_errors
    for w in s_warnings:
        print(f"warning: {w}")
    if errors:
        print(f"FAILED with {len(errors)} error(s):")
        for error in errors[:80]:
            print(f" - {error}")
        return 1
    lc_note = (
        f"; latexcraft source audit: {lc_stats['items']} items, {lc_stats['structures']} structures, "
        f"{lc_stats['biomes']} biomes, {lc_stats['dimensions']} dim(s) clean"
        if lc_stats else ""
    )
    print(f"PASS: {len(ages)} Ages, {len(ids)} registry items covered by {len(ns)} namespace rules, {len(item_map)} exact item rules, {len(config.get('patterns', []))} ordered patterns, {len(config.get('tags', {}))} tag rules; "
          f"{len(registry)} structures covered by {len(rules.namespaces)} structure namespace rules, "
          f"{len(rules.ids)} ids, {len(rules.patterns)} patterns, {len(structure_ages.BOSS_STRUCTURES)} boss anchors held{lc_note}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
