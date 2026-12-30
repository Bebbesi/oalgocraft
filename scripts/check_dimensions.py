#!/usr/bin/env python3
"""Validate all OalgoCraft custom dimension datapack JSONs under kubejs/data/oalgocraft/.

Checks:
  1. Every JSON file parses cleanly.
  2. All 6 required Ages (age07, age09, age13, age14, age15, age16) have dimension,
     dimension_type, noise_settings, and 1-3 biomes.
  3. Every referenced oalgocraft:* ID exists in its target datapack directory.
  4. Every referenced minecraft:* / #minecraft:* ID exists in vanilla 1.21.1
     reports/registries.json (or generated data/minecraft/ datapack registries).
  5. Every blockstate Properties object matches reports/blocks.json (when present).
  6. No non-vanilla / non-oalgocraft namespaces appear in JSON references.

Usage:
  python scripts/check_dimensions.py [--reports <path_to_generated_dir>]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "kubejs" / "data" / "oalgocraft"
REQUIRED_AGES = ("age07", "age09", "age13", "age14", "age15", "age16")
VALID_DIMENSION_EFFECTS = {
    "minecraft:overworld",
    "minecraft:the_nether",
    "minecraft:the_end",
}
NS_ID_RE = re.compile(r"^#?([a-z0-9_.-]+):([a-z0-9_./-]+)$")

# scripts/vanilla_reports.py writes the vanilla 1.21.1 data reports here; --reports or MC_DATA_REPORTS override it.
DEFAULT_REPORT_CANDIDATES = [
    ROOT / "_build" / "vanilla_generated",
]
# The dimension datapack. recipe/ holds the bridge recipes, which name other mods' items by design
# (checked by check_bridge_recipes.py).
DIMENSION_FOLDERS = ("dimension", "dimension_type", "worldgen")


def find_generated_dir(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if env_val := os.environ.get("MC_DATA_REPORTS"):
        candidates.append(Path(env_val))
    candidates.extend(DEFAULT_REPORT_CANDIDATES)

    for cand in candidates:
        if (cand / "reports" / "registries.json").is_file():
            return cand
        if (cand / "registries.json").is_file():
            return cand.parent if cand.name == "reports" else cand

    raise FileNotFoundError(
        "Could not locate vanilla 1.21.1 reports/registries.json. "
        "Run python scripts/vanilla_reports.py, pass --reports <generated_dir> or set MC_DATA_REPORTS."
    )


def load_vanilla_index(gen_dir: Path) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, dict[str, set[str]]]]:
    reports_dir = gen_dir / "reports" if (gen_dir / "reports").is_dir() else gen_dir
    registries_raw = json.loads((reports_dir / "registries.json").read_text(encoding="utf-8"))
    static_regs: dict[str, set[str]] = {
        reg_name: set(reg_body.get("entries", {}).keys())
        for reg_name, reg_body in registries_raw.items()
    }

    blocks_props: dict[str, dict[str, set[str]]] = {}
    blocks_file = reports_dir / "blocks.json"
    if blocks_file.is_file():
        blocks_raw = json.loads(blocks_file.read_text(encoding="utf-8"))
        for b_id, b_body in blocks_raw.items():
            props = b_body.get("properties", {})
            blocks_props[b_id] = {k: set(v) for k, v in props.items()}

    datapack_regs: dict[str, set[str]] = {}
    mc_data = gen_dir / "data" / "minecraft"
    if mc_data.is_dir():
        for category in (
            "dimension_type",
            "worldgen/biome",
            "worldgen/configured_carver",
            "worldgen/configured_feature",
            "worldgen/density_function",
            "worldgen/noise",
            "worldgen/noise_settings",
            "worldgen/placed_feature",
            "worldgen/structure",
            "worldgen/structure_set",
            "tags/block",
            "tags/worldgen/biome",
        ):
            cat_dir = mc_data / category
            if cat_dir.is_dir():
                ids = {
                    "minecraft:" + p.relative_to(cat_dir).with_suffix("").as_posix()
                    for p in cat_dir.rglob("*.json")
                }
                datapack_regs[category] = ids

    return static_regs, datapack_regs, blocks_props


def load_oalgocraft_index() -> tuple[dict[str, set[str]], list[tuple[Path, Any]], list[str]]:
    errors: list[str] = []
    if not DATA_DIR.is_dir():
        return {}, [], [f"Missing datapack directory: {DATA_DIR}"]

    parsed: list[tuple[Path, Any]] = []
    local_regs: dict[str, set[str]] = {}

    for json_path in sorted(DATA_DIR.rglob("*.json")):
        rel = json_path.relative_to(DATA_DIR)
        if rel.parts[0] not in DIMENSION_FOLDERS:
            continue
        try:
            content = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"JSON parse error in {rel}: {exc}")
            continue

        parsed.append((json_path, content))
        parts = rel.parts
        if len(parts) >= 2:
            if parts[0] == "worldgen" and len(parts) >= 3:
                category = f"worldgen/{parts[1]}"
                item_id = "oalgocraft:" + Path(*parts[2:]).with_suffix("").as_posix()
            else:
                category = parts[0]
                item_id = "oalgocraft:" + Path(*parts[1:]).with_suffix("").as_posix()
            local_regs.setdefault(category, set()).add(item_id)

    return local_regs, parsed, errors


def check_ref(
    val: str,
    rel_file: Path,
    expected_categories: tuple[str, ...],
    local_regs: dict[str, set[str]],
    static_regs: dict[str, set[str]],
    datapack_regs: dict[str, set[str]],
    errors: list[str],
    context: str,
) -> None:
    is_tag = val.startswith("#")
    clean = val[1:] if is_tag else val
    m = NS_ID_RE.match(val)
    if not m:
        errors.append(f"{rel_file} ({context}): invalid namespaced ID '{val}'")
        return
    ns = m.group(1)

    if ns == "oalgocraft":
        if is_tag:
            errors.append(f"{rel_file} ({context}): unexpected oalgocraft tag '{val}'")
            return
        for cat in expected_categories:
            if clean in local_regs.get(cat, set()):
                return
        errors.append(
            f"{rel_file} ({context}): unresolved oalgocraft ID '{val}' "
            f"(expected in {', '.join(expected_categories)})"
        )
        return

    if ns == "minecraft":
        if is_tag:
            tag_cats = ("tags/block", "tags/worldgen/biome")
            for cat in expected_categories:
                if cat in datapack_regs and clean in datapack_regs[cat]:
                    return
            for cat in tag_cats:
                if clean in datapack_regs.get(cat, set()):
                    return
            errors.append(f"{rel_file} ({context}): unknown minecraft tag '{val}'")
            return

        if "dimension_effects" in expected_categories and val in VALID_DIMENSION_EFFECTS:
            return
        if "random_name" in expected_categories:
            return
        for cat in expected_categories:
            if clean in static_regs.get(cat, set()) or clean in datapack_regs.get(cat, set()):
                return
        errors.append(
            f"{rel_file} ({context}): unknown minecraft ID '{val}' "
            f"(checked {', '.join(expected_categories)})"
        )
        return

    errors.append(f"{rel_file} ({context}): disallowed non-vanilla namespace '{val}'")


def validate_block_state(
    obj: dict[str, Any],
    rel_file: Path,
    blocks_props: dict[str, dict[str, set[str]]],
    local_regs: dict[str, set[str]],
    static_regs: dict[str, set[str]],
    datapack_regs: dict[str, set[str]],
    errors: list[str],
    context: str,
) -> None:
    name = obj.get("Name")
    if not isinstance(name, str):
        errors.append(f"{rel_file} ({context}): blockstate missing string 'Name'")
        return
    check_ref(
        name, rel_file, ("minecraft:block",), local_regs, static_regs, datapack_regs, errors, f"{context}.Name"
    )
    props = obj.get("Properties")
    if props is not None:
        if not isinstance(props, dict):
            errors.append(f"{rel_file} ({context}): Properties must be object")
            return
        valid_props = blocks_props.get(name)
        if valid_props is not None:
            for pk, pv in props.items():
                if pk not in valid_props:
                    errors.append(f"{rel_file} ({context}): block '{name}' has no property '{pk}'")
                elif str(pv) not in valid_props[pk]:
                    errors.append(
                        f"{rel_file} ({context}): block '{name}' property '{pk}' invalid value '{pv}'"
                    )


def infer_categories(key_stack: list[str], rel_file: Path) -> tuple[str, ...] | None:
    top = rel_file.parts[0]
    sub = rel_file.parts[1] if len(rel_file.parts) > 1 else ""
    last = key_stack[-1] if key_stack else ""
    parent = key_stack[-2] if len(key_stack) >= 2 else ""

    if top == "dimension":
        if last == "type" and parent == "generator":
            return ("minecraft:worldgen/chunk_generator",)
        if last == "type" and parent == "biome_source":
            return ("minecraft:worldgen/biome_source",)
        if last == "type" and len(key_stack) == 1:
            return ("dimension_type",)
        if last == "settings":
            return ("worldgen/noise_settings",)
        if last == "biome":
            return ("worldgen/biome",)
        if last == "preset":
            return ("worldgen/multi_noise_biome_source_parameter_list",)

    if top == "dimension_type":
        if last == "effects":
            return ("dimension_effects",)
        if last == "infiniburn":
            return ("tags/block",)
        if last == "type":
            return ("minecraft:int_provider_type",)

    if top == "worldgen" and sub == "biome":
        if last == "air":
            return ("worldgen/configured_carver",)
        if last == "features":
            return ("worldgen/placed_feature",)
        if last in ("sound", "ambient_sound"):
            return ("minecraft:sound_event",)
        if last == "type" and "particle" in key_stack:
            return ("minecraft:particle_type",)
        if last == "type" and "spawners" in key_stack:
            return ("minecraft:entity_type",)
        if parent == "spawn_costs":
            return ("minecraft:entity_type",)

    if top == "worldgen" and sub == "noise_settings":
        if last == "random_name":
            return ("random_name",)
        if last == "biome_is":
            return ("worldgen/biome",)
        if last == "noise":
            return ("worldgen/noise",)
        if last in ("argument", "argument1", "argument2", "input", "shift_x", "shift_z", "final_density", "initial_density_without_jaggedness", "continents", "depth", "erosion", "ridges"):
            return ("worldgen/density_function",)
        if last == "type":
            return (
                "minecraft:worldgen/density_function_type",
                "minecraft:worldgen/material_condition",
                "minecraft:worldgen/material_rule",
            )

    if top == "worldgen" and sub == "placed_feature":
        if last == "feature":
            return ("worldgen/configured_feature",)
        if last == "blocks":
            return ("minecraft:block",)
        if last == "type":
            return (
                "minecraft:worldgen/placement_modifier_type",
                "minecraft:int_provider_type",
                "minecraft:height_provider_type",
                "minecraft:block_predicate_type",
            )

    if top == "worldgen" and sub == "configured_feature":
        if last == "tag":
            return ("tags/block",)
        if last in ("block", "blocks"):
            return ("minecraft:block",)
        if last == "predicate_type":
            return ("minecraft:rule_test",)
        if last == "type":
            if len(key_stack) == 1:
                return ("minecraft:worldgen/feature",)
            return (
                "minecraft:worldgen/feature",
                "minecraft:worldgen/block_state_provider_type",
                "minecraft:int_provider_type",
                "minecraft:block_predicate_type",
                "minecraft:worldgen/placement_modifier_type",
            )

    return None


def walk_and_validate(
    node: Any,
    rel_file: Path,
    key_stack: list[str],
    local_regs: dict[str, set[str]],
    static_regs: dict[str, set[str]],
    datapack_regs: dict[str, set[str]],
    blocks_props: dict[str, dict[str, set[str]]],
    errors: list[str],
    stats: dict[str, int],
) -> None:
    if isinstance(node, dict):
        # BlockState objects (flag unexpected sibling keys such as "Proprties" typos)
        if "Name" in node and isinstance(node.get("Name"), str):
            extra_keys = sorted(set(node.keys()) - {"Name", "Properties"})
            if extra_keys:
                errors.append(
                    f"{rel_file} ({'.'.join(key_stack)}): blockstate has unexpected key(s) {', '.join(extra_keys)}"
                )
            validate_block_state(
                node, rel_file, blocks_props, local_regs, static_regs, datapack_regs, errors, ".".join(key_stack)
            )
            stats["mc_refs"] += 1
            return

        for k, v in node.items():
            # Check dict keys that might be entity IDs (e.g. spawn_costs)
            if ":" in k:
                cats = infer_categories(key_stack + [k], rel_file) or tuple(static_regs.keys())
                check_ref(k, rel_file, cats, local_regs, static_regs, datapack_regs, errors, ".".join(key_stack + [k]))
            walk_and_validate(v, rel_file, key_stack + [k], local_regs, static_regs, datapack_regs, blocks_props, errors, stats)
    elif isinstance(node, list):
        for item in node:
            walk_and_validate(item, rel_file, key_stack, local_regs, static_regs, datapack_regs, blocks_props, errors, stats)
    elif isinstance(node, str) and ":" in node:
        cats = infer_categories(key_stack, rel_file)
        if cats is None:
            cats = tuple(list(static_regs.keys()) + list(datapack_regs.keys()))
        check_ref(node, rel_file, cats, local_regs, static_regs, datapack_regs, errors, ".".join(key_stack))
        if node.startswith("oalgocraft:"):
            stats["local_refs"] += 1
        elif node.startswith(("minecraft:", "#minecraft:")):
            stats["mc_refs"] += 1


def check_age_completeness(
    local_regs: dict[str, set[str]],
    parsed: list[tuple[Path, Any]],
    errors: list[str],
) -> None:
    by_rel = {p.relative_to(DATA_DIR).as_posix(): data for p, data in parsed}

    for age in REQUIRED_AGES:
        dim_key = f"dimension/{age}.json"
        dt_key = f"dimension_type/{age}.json"
        ns_key = f"worldgen/noise_settings/{age}.json"

        for k in (dim_key, dt_key, ns_key):
            if k not in by_rel:
                errors.append(f"Missing required file for {age}: {k}")

        biomes = sorted(
            b for b in local_regs.get("worldgen/biome", set())
            if b.startswith(f"oalgocraft:{age}_")
        )
        if not (1 <= len(biomes) <= 3):
            errors.append(f"{age}: expected 1-3 biomes under worldgen/biome/{age}_*.json, found {len(biomes)}")

        if dt_key in by_rel:
            dt = by_rel[dt_key]
            height = dt.get("height")
            min_y = dt.get("min_y")
            logical_height = dt.get("logical_height")
            if type(height) is not int or height <= 0 or height % 16 != 0:
                errors.append(f"{dt_key}: height must be a positive multiple of 16")
            if type(min_y) is not int or min_y % 16 != 0:
                errors.append(f"{dt_key}: min_y must be a multiple of 16")
            if type(logical_height) is not int or logical_height < 0 or (type(height) is int and logical_height > height):
                errors.append(f"{dt_key}: logical_height must be an integer in [0, height]")

        if dim_key in by_rel:
            bs = by_rel[dim_key].get("generator", {}).get("biome_source", {})
            referenced_biomes: set[str] = set()
            if bs.get("type") == "minecraft:fixed" and isinstance(bs.get("biome"), str):
                referenced_biomes.add(bs["biome"])
            elif bs.get("type") == "minecraft:multi_noise":
                for entry in bs.get("biomes", []):
                    if isinstance(entry, dict) and isinstance(entry.get("biome"), str):
                        referenced_biomes.add(entry["biome"])
            for b in biomes:
                if b not in referenced_biomes:
                    errors.append(f"{dim_key}: biome '{b}' exists on disk but is not referenced in biome_source")


CORE_DATA_DIR = ROOT / "port" / "mods-src" / "oalgocraft-core" / "src" / "main" / "resources" / "data" / "oalgocraft"


def load_vanilla_feature_orders(gen_dir: Path) -> dict[int, dict[tuple[str, str], str]]:
    """Build per-step pairwise feature order constraints from vanilla biome JSONs."""
    orders: dict[int, dict[tuple[str, str], str]] = {}
    vb_dir = gen_dir / "data" / "minecraft" / "worldgen" / "biome"
    if not vb_dir.is_dir():
        return orders
    for biome_path in sorted(vb_dir.glob("*.json")):
        data = json.loads(biome_path.read_text(encoding="utf-8"))
        for step, feats in enumerate(data.get("features", [])):
            if not isinstance(feats, list):
                continue
            step_orders = orders.setdefault(step, {})
            for idx, first in enumerate(feats):
                for second in feats[idx + 1:]:
                    if isinstance(first, str) and isinstance(second, str) and first != second:
                        step_orders.setdefault((first, second), biome_path.name)
    return orders


def check_feature_orders(
    label: str,
    parsed: list[tuple[Path, Any]],
    base_dir: Path,
    vanilla_orders: dict[int, dict[tuple[str, str], str]],
    errors: list[str],
) -> None:
    """Reject biome feature lists whose order conflicts with vanilla FeatureSorter constraints."""
    direct_nodes_by_step: dict[int, set[str]] = {}
    target_edges: dict[int, dict[str, set[str]]] = {}
    target_nodes: dict[int, set[str]] = {}
    for json_path, content in parsed:
        rel = json_path.relative_to(base_dir).as_posix()
        if not rel.startswith("worldgen/biome/") or not isinstance(content, dict):
            continue
        for step, feats in enumerate(content.get("features", [])):
            if not isinstance(feats, list):
                continue
            step_orders = vanilla_orders.get(step, {})
            t_edges = target_edges.setdefault(step, {})
            t_nodes = target_nodes.setdefault(step, set())
            for idx, first in enumerate(feats):
                if isinstance(first, str):
                    t_nodes.add(first)
                if idx + 1 < len(feats) and isinstance(first, str) and isinstance(feats[idx + 1], str) and first != feats[idx + 1]:
                    t_edges.setdefault(first, set()).add(feats[idx + 1])
                for second in feats[idx + 1:]:
                    if (second, first) in step_orders:
                        ref = step_orders[(second, first)]
                        direct_nodes_by_step.setdefault(step, set()).update((first, second))
                        errors.append(
                            f"{label}{rel}: step {step} feature cycle: "
                            f"{first} before {second} (vanilla {ref} orders {second} before {first})"
                        )

    # Also detect multi-hop transitive cycles across vanilla + target biome feature orders,
    # even when a different direct cycle was already found in the same step.
    for step, t_nodes in sorted(target_nodes.items()):
        if not t_nodes:
            continue
        adj: dict[str, set[str]] = {}
        for first, second in vanilla_orders.get(step, {}):
            adj.setdefault(first, set()).add(second)
        for first, seconds in target_edges.get(step, {}).items():
            adj.setdefault(first, set()).update(seconds)
        nodes = set(adj.keys())
        for seconds in adj.values():
            nodes.update(seconds)
        indeg = {node: 0 for node in nodes}
        for seconds in adj.values():
            for second in seconds:
                indeg[second] += 1
        queue = [node for node in nodes if indeg[node] == 0]
        while queue:
            node = queue.pop()
            for second in adj.get(node, ()):
                indeg[second] -= 1
                if indeg[second] == 0:
                    queue.append(second)
        direct_nodes = direct_nodes_by_step.get(step, set())
        stuck = sorted(node for node, deg in indeg.items() if deg > 0 and node in t_nodes and node not in direct_nodes)
        if stuck:
            errors.append(
                f"{label}worldgen/biome: step {step} transitive feature cycle involving {', '.join(stuck[:8])}"
            )


LEGACY_DIM_TYPE_KEYS = (
    "bed_works",
    "effects",
    "fixed_time",
    "has_raids",
    "natural",
    "piglin_safe",
    "respawn_anchor_works",
    "ultrawarm",
)
LEGACY_NOISE_SETTINGS_KEYS = ("aquifers_enabled", "ore_veins_enabled", "surface_rule")
LEGACY_BIOME_KEYS = ("spawners", "spawn_costs")


def check_core_mc26_dimensions(
    errors: list[str],
    vanilla_orders: dict[int, dict[tuple[str, str], str]] | None = None,
) -> None:
    """Validate authoritative MC 26.4 oalgocraft-core dimension datapack JSONs."""
    if not CORE_DATA_DIR.is_dir():
        return
    core_regs: dict[str, set[str]] = {}
    core_parsed: list[tuple[Path, Any]] = []
    core_by_rel: dict[str, Any] = {}
    for json_path in sorted(CORE_DATA_DIR.rglob("*.json")):
        rel = json_path.relative_to(CORE_DATA_DIR)
        if rel.parts[0] not in DIMENSION_FOLDERS:
            continue
        try:
            content = json.loads(json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"core:{rel.as_posix()}: invalid JSON ({exc})")
            continue
        core_parsed.append((json_path, content))
        core_by_rel[rel.as_posix()] = content
        if rel.parts[0] == "worldgen" and len(rel.parts) >= 3:
            category = f"worldgen/{rel.parts[1]}"
            obj_id = "oalgocraft:" + Path(*rel.parts[2:]).with_suffix("").as_posix()
        else:
            category = rel.parts[0]
            obj_id = "oalgocraft:" + Path(*rel.parts[1:]).with_suffix("").as_posix()
        core_regs.setdefault(category, set()).add(obj_id)

    for age in REQUIRED_AGES:
        for cat in ("dimension", "dimension_type", "worldgen/noise_settings"):
            if f"oalgocraft:{age}" not in core_regs.get(cat, set()):
                errors.append(f"core: missing {cat}/oalgocraft:{age}")
        if not any(b.startswith(f"oalgocraft:{age}_") for b in core_regs.get("worldgen/biome", set())):
            errors.append(f"core: missing worldgen/biome for {age}")

        dim = core_by_rel.get(f"dimension/{age}.json")
        if isinstance(dim, dict):
            dt_id = dim.get("type")
            if isinstance(dt_id, str) and dt_id.startswith("oalgocraft:") and dt_id not in core_regs.get("dimension_type", set()):
                errors.append(f"core:dimension/{age}.json: unresolved dimension_type '{dt_id}'")
            gen = dim.get("generator", {}) if isinstance(dim.get("generator"), dict) else {}
            ns_id = gen.get("settings")
            if isinstance(ns_id, str) and ns_id.startswith("oalgocraft:") and ns_id not in core_regs.get("worldgen/noise_settings", set()):
                errors.append(f"core:dimension/{age}.json: unresolved noise_settings '{ns_id}'")
            bs = gen.get("biome_source", {}) if isinstance(gen.get("biome_source"), dict) else {}
            referenced_biomes: set[str] = set()
            if bs.get("type") == "minecraft:fixed" and isinstance(bs.get("biome"), str):
                referenced_biomes.add(bs["biome"])
            elif bs.get("type") == "minecraft:multi_noise":
                for entry in bs.get("biomes", []):
                    if isinstance(entry, dict) and isinstance(entry.get("biome"), str):
                        referenced_biomes.add(entry["biome"])
            for b in sorted(referenced_biomes):
                if b.startswith("oalgocraft:") and b not in core_regs.get("worldgen/biome", set()):
                    errors.append(f"core:dimension/{age}.json: unresolved biome '{b}'")
            for b in sorted(core_regs.get("worldgen/biome", set())):
                if b.startswith(f"oalgocraft:{age}_") and b not in referenced_biomes:
                    errors.append(f"core:dimension/{age}.json: biome '{b}' exists on disk but is not referenced in biome_source")

        dt = core_by_rel.get(f"dimension_type/{age}.json")
        ns = core_by_rel.get(f"worldgen/noise_settings/{age}.json")
        if isinstance(dt, dict) and isinstance(ns, dict):
            noise = ns.get("noise", {}) if isinstance(ns.get("noise"), dict) else {}
            if noise.get("min_y") != dt.get("min_y") or noise.get("height") != dt.get("height"):
                errors.append(
                    f"core:worldgen/noise_settings/{age}.json: noise bounds "
                    f"(min_y={noise.get('min_y')}, height={noise.get('height')}) do not match "
                    f"dimension_type/{age}.json (min_y={dt.get('min_y')}, height={dt.get('height')})"
                )

    for json_path, content in core_parsed:
        rel = json_path.relative_to(CORE_DATA_DIR).as_posix()
        if not isinstance(content, dict):
            continue
        if rel.startswith("dimension_type/"):
            if content.get("has_fixed_time") is True and content.get("default_clock") == "minecraft:overworld":
                errors.append(f"core:{rel}: has_fixed_time=true must not bind live minecraft:overworld default_clock")
            height = content.get("height")
            min_y = content.get("min_y")
            logical_height = content.get("logical_height")
            if type(height) is not int or height <= 0 or height % 16 != 0:
                errors.append(f"core:{rel}: height must be a positive multiple of 16")
            if type(min_y) is not int or min_y % 16 != 0:
                errors.append(f"core:{rel}: min_y must be a multiple of 16")
            if type(logical_height) is not int or logical_height < 0 or (type(height) is int and logical_height > height):
                errors.append(f"core:{rel}: logical_height must be an integer in [0, height]")
            for legacy_key in LEGACY_DIM_TYPE_KEYS:
                if legacy_key in content:
                    errors.append(f"core:{rel}: legacy 1.21.1 dimension_type key '{legacy_key}'")
        elif rel.startswith("worldgen/noise_settings/"):
            for legacy_key in LEGACY_NOISE_SETTINGS_KEYS:
                if legacy_key in content:
                    errors.append(f"core:{rel}: legacy 1.21.1 noise_settings key '{legacy_key}'")
            if "material_rule" not in content:
                errors.append(f"core:{rel}: missing MC 26.4 'material_rule'")
        elif rel.startswith("worldgen/biome/"):
            for legacy_key in LEGACY_BIOME_KEYS:
                if legacy_key in content:
                    errors.append(f"core:{rel}: legacy 1.21.1 biome key '{legacy_key}'")
            feats = content.get("features", [])
            if isinstance(feats, list):
                for step, step_feats in enumerate(feats):
                    if not isinstance(step_feats, list):
                        continue
                    for feat in step_feats:
                        if isinstance(feat, str) and feat.startswith("oalgocraft:") and feat not in core_regs.get("worldgen/placed_feature", set()):
                            errors.append(f"core:{rel}: step {step} unresolved placed_feature '{feat}'")
                if len(feats) > 9 and isinstance(feats[9], list):
                    step9 = feats[9]
                    if "minecraft:trees_cherry" in step9 and "minecraft:glow_lichen" in step9:
                        if step9.index("minecraft:trees_cherry") < step9.index("minecraft:glow_lichen"):
                            errors.append(f"core:{rel}: step 9 feature cycle (trees_cherry before glow_lichen)")
        elif rel.startswith("worldgen/placed_feature/"):
            feat = content.get("feature")
            if isinstance(feat, str) and feat.startswith("oalgocraft:") and feat not in core_regs.get("worldgen/feature", set()):
                errors.append(f"core:{rel}: missing worldgen/feature {feat}")

    if vanilla_orders:
        check_feature_orders("core:", core_parsed, CORE_DATA_DIR, vanilla_orders, errors)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate OalgoCraft custom dimension datapack JSONs.")
    parser.add_argument("--reports", help="Path to vanilla 1.21.1 generated data directory")
    args = parser.parse_args()

    try:
        gen_dir = find_generated_dir(args.reports)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    static_regs, datapack_regs, blocks_props = load_vanilla_index(gen_dir)
    vanilla_orders = load_vanilla_feature_orders(gen_dir)
    local_regs, parsed, errors = load_oalgocraft_index()

    stats = {"local_refs": 0, "mc_refs": 0}
    for json_path, content in parsed:
        rel_file = json_path.relative_to(DATA_DIR)
        walk_and_validate(
            content, rel_file, [], local_regs, static_regs, datapack_regs, blocks_props, errors, stats
        )

    check_age_completeness(local_regs, parsed, errors)
    check_feature_orders("", parsed, DATA_DIR, vanilla_orders, errors)
    check_core_mc26_dimensions(errors, vanilla_orders)

    print(f"Vanilla reports: {gen_dir}")
    print(f"Parsed JSON files: {len(parsed)}")
    print(
        f"Custom IDs: {len(local_regs.get('dimension', set()))} dimensions, "
        f"{len(local_regs.get('dimension_type', set()))} dimension_types, "
        f"{len(local_regs.get('worldgen/noise_settings', set()))} noise_settings, "
        f"{len(local_regs.get('worldgen/biome', set()))} biomes, "
        f"{len(local_regs.get('worldgen/configured_feature', set()))} configured_features, "
        f"{len(local_regs.get('worldgen/placed_feature', set()))} placed_features"
    )
    print(f"Checked references: {stats['local_refs']} oalgocraft:*, {stats['mc_refs']} minecraft:*")

    if errors:
        print(f"\nFAILED with {len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("PASS: all files parsed and all oalgocraft:* and minecraft:* references are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
