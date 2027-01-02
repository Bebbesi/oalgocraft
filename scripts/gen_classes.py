#!/usr/bin/env python3
"""Generate and validate OalgoCraft's 10-Branch Constellation Skill Tree for Pufferfish's Skills (MC 26.4).

Usage:
  py -3 scripts/gen_classes.py                     # generate config/puffish_skills/** deterministically
  py -3 scripts/gen_classes.py --check             # verify disk matches generator output byte-for-byte
  py -3 scripts/gen_classes.py --validate          # run full DAG, spacing, schema, economy & cap validation
  py -3 scripts/gen_classes.py --check --validate  # CI verification mode (no disk writes)
  py -3 scripts/gen_classes.py --validate --check-assets  # also verify PNG icons & EN/IT lang keys on disk

Architecture:
  - Shared schema, geometry, origin_nexus, 10 bridges, economy & caps: scripts/classes_data/__init__.py
  - 5 West Combat/Magic/Defense branches: scripts/classes_data/combat_branches.py
  - 5 East Industry/Craft/Discovery branches: scripts/classes_data/industry_branches.py
  - Emits strictly valid Puffish Skills 0.19.2 v3 JSONs (noUnused compliant, exclusive_root=false,
    zero exclusive connections) plus Wave 11's sidecar config/puffish_skills/categories/classes/constellation_meta.json.
  - NEVER writes or modifies kubejs/assets/oalgocraft/lang/*.json (owned by localization).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import classes_data as cd  # noqa: E402

PUFFISH_OUT = ROOT / "config" / "puffish_skills"
CATEGORY_OUT = PUFFISH_OUT / "categories" / cd.CATEGORY_ID
LANG_DIR = ROOT / "kubejs" / "assets" / "oalgocraft" / "lang"
SKILLS_TEX_DIR = ROOT / "kubejs" / "assets" / "oalgocraft" / "textures" / "gui" / "skills"

EPS = 1e-9


# ---------------------------------------------------------------------------
# Branch Loading & Normalization
# ---------------------------------------------------------------------------

def _coerce_node(raw: Any) -> cd.SkillNodeSpec:
    if isinstance(raw, cd.SkillNodeSpec):
        return raw
    if isinstance(raw, dict):
        return cd.SkillNodeSpec(
            id=raw["id"],
            slot=raw["slot"],
            title_fallback=raw["title_fallback"],
            desc_fallback=raw["desc_fallback"],
            icon=raw["icon"],
            rewards=tuple(raw.get("rewards", ())),
            required_mods=tuple(raw.get("required_mods", ())),
            title_key=raw.get("title_key"),
            desc_key=raw.get("desc_key"),
        )
    raise TypeError(f"Expected SkillNodeSpec or dict, got {type(raw).__name__}")


def load_all_branches() -> dict[str, list[cd.SkillNodeSpec]]:
    """Import COMBAT_BRANCHES and INDUSTRY_BRANCHES and normalize to SkillNodeSpec lists."""
    from classes_data.combat_branches import COMBAT_BRANCHES
    from classes_data.industry_branches import INDUSTRY_BRANCHES

    combined: dict[str, list[cd.SkillNodeSpec]] = {}
    for source_name, expected_ids, mapping in (
        ("combat_branches.COMBAT_BRANCHES", cd.COMBAT_BRANCH_IDS, COMBAT_BRANCHES),
        ("industry_branches.INDUSTRY_BRANCHES", cd.INDUSTRY_BRANCH_IDS, INDUSTRY_BRANCHES),
    ):
        if not isinstance(mapping, dict):
            raise TypeError(f"{source_name} must be a dict[str, list[SkillNodeSpec]]")
        missing = [bid for bid in expected_ids if bid not in mapping]
        extra = [bid for bid in mapping if bid not in expected_ids]
        if missing or extra:
            raise ValueError(f"{source_name} branch key mismatch: missing={missing}, extra={extra}")
        for bid in expected_ids:
            combined[bid] = [_coerce_node(n) for n in mapping[bid]]
    return combined


# ---------------------------------------------------------------------------
# Deterministic JSON Assembly
# ---------------------------------------------------------------------------

def _infer_required_mods(rewards: tuple[dict[str, Any], ...], declared: tuple[str, ...]) -> list[str]:
    mods = set(declared)
    for reward in rewards:
        if reward.get("type") == "puffish_skills:attribute":
            attr_id = reward.get("data", {}).get("attribute", "")
            if isinstance(attr_id, str) and attr_id.startswith(f"{cd.ISS_MOD_ID}:"):
                mods.add(cd.ISS_MOD_ID)
    return sorted(mods)


def _make_definition(
    *,
    tier_id: str,
    title_key: str,
    title_fallback: str,
    desc_key: str,
    desc_fallback: str,
    icon: str,
    rewards: tuple[dict[str, Any], ...],
    required_mods: tuple[str, ...] = (),
    is_root: bool = False,
) -> dict[str, Any]:
    tier = cd.TIER_SPECS[tier_id]
    defn: dict[str, Any] = {
        "title": cd.text_component(title_key, title_fallback),
        "description": cd.text_component(desc_key, desc_fallback),
        "icon": {"type": "texture", "data": {"texture": icon}},
        "frame": tier.frame_config(),
        "size": tier.size,
        "rewards": [dict(r) for r in rewards],
        "cost": tier.cost,
        "required_spent_points": tier.required_spent_points,
    }
    if not is_root:
        defn["required_skills"] = tier.required_skills
    mods = _infer_required_mods(rewards, required_mods)
    if mods:
        defn["required_mods"] = mods
    return defn


def build_tree_payloads(
    branches_data: dict[str, list[cd.SkillNodeSpec]] | None = None,
) -> dict[Path, dict[str, Any]]:
    """Build all 7 deterministic JSON payloads mapped to their output file paths."""
    if branches_data is None:
        branches_data = load_all_branches()

    definitions: dict[str, dict[str, Any]] = {}
    skills: dict[str, dict[str, Any]] = {}
    normal_edges: list[list[str]] = []
    meta_nodes: dict[str, dict[str, Any]] = {}
    meta_edges: list[dict[str, Any]] = []
    meta_branches: list[dict[str, Any]] = []
    meta_bridges: list[dict[str, Any]] = []

    # 1. Origin Nexus (single universal root at (0, 0), FREE)
    nexus = cd.ORIGIN_NEXUS
    definitions[nexus.id] = _make_definition(
        tier_id="nexus",
        title_key=nexus.resolved_title_key,
        title_fallback=nexus.title_fallback,
        desc_key=nexus.resolved_desc_key,
        desc_fallback=nexus.desc_fallback,
        icon=nexus.icon,
        rewards=nexus.rewards,
        required_mods=nexus.required_mods,
        is_root=True,
    )
    skills[nexus.id] = {
        "definition": nexus.id,
        "x": 0,
        "y": 0,
        "root": True,
    }
    meta_nodes[nexus.id] = {
        "branch": "nexus",
        "slot": "NEXUS",
        "tier": "nexus",
        "x": 0,
        "y": 0,
        "size": cd.TIER_SPECS["nexus"].size,
        "accent_hex": cd.CANVAS_PALETTE["nexus_gold"],
        "icon": nexus.icon,
        "depth": 0,
    }

    # Resolve branch slot -> SkillNodeSpec mapping in canonical ring order
    slot_to_node_id: dict[str, dict[str, str]] = {}
    branch_nodes_ordered: dict[str, list[tuple[cd.SlotSpec, cd.SkillNodeSpec]]] = {}

    for bid in cd.BRANCH_ORDER:
        geom = cd.BRANCH_GEOMETRY[bid]
        authored = branches_data.get(bid)
        if authored is None:
            raise ValueError(f"Missing branch data for '{bid}'")
        by_slot: dict[str, cd.SkillNodeSpec] = {}
        for spec in authored:
            if spec.slot in by_slot:
                raise ValueError(f"Duplicate slot {spec.slot} in branch '{bid}' ({by_slot[spec.slot].id} vs {spec.id})")
            if spec.slot not in geom.slots:
                raise ValueError(f"Unknown slot '{spec.slot}' in branch '{bid}' (node '{spec.id}')")
            by_slot[spec.slot] = spec
        missing_slots = [s for s in cd.SLOT_NAMES if s not in by_slot]
        if missing_slots:
            raise ValueError(f"Branch '{bid}' missing slots: {missing_slots}")

        slot_to_node_id[bid] = {s: by_slot[s].id for s in cd.SLOT_NAMES}
        branch_nodes_ordered[bid] = [(geom.slots[s], by_slot[s]) for s in cd.SLOT_NAMES]

        # Emit definitions, skills, and constellation_meta node records
        for slot_spec, node_spec in branch_nodes_ordered[bid]:
            if node_spec.id in definitions:
                raise ValueError(f"Duplicate node ID '{node_spec.id}'")
            definitions[node_spec.id] = _make_definition(
                tier_id=slot_spec.tier,
                title_key=node_spec.resolved_title_key,
                title_fallback=node_spec.title_fallback,
                desc_key=node_spec.resolved_desc_key,
                desc_fallback=node_spec.desc_fallback,
                icon=node_spec.icon,
                rewards=node_spec.rewards,
                required_mods=node_spec.required_mods,
                is_root=False,
            )
            skills[node_spec.id] = {
                "definition": node_spec.id,
                "x": slot_spec.x,
                "y": slot_spec.y,
                "root": False,
            }
            meta_nodes[node_spec.id] = {
                "branch": bid,
                "slot": slot_spec.slot,
                "tier": slot_spec.tier,
                "x": slot_spec.x,
                "y": slot_spec.y,
                "size": cd.TIER_SPECS[slot_spec.tier].size,
                "accent_hex": geom.accent_hex,
                "icon": node_spec.icon,
                "depth": slot_spec.depth,
            }

        meta_branches.append({
            "id": geom.id,
            "group": geom.group,
            "constellation_name": geom.constellation_name,
            "angle_deg": geom.angle_deg,
            "wedge_half_deg": geom.wedge_half_deg,
            "accent_hex": geom.accent_hex,
            "nebula_hex": geom.nebula_hex,
            "emblem_icon": geom.emblem_icon,
            "title_key": geom.title_key,
            "short_key": geom.short_key,
            "tagline_key": geom.tagline_key,
            "entry_node_id": slot_to_node_id[bid]["S01"],
            "keystone_node_ids": [slot_to_node_id[bid]["S13"], slot_to_node_id[bid]["S14"]],
            "label_anchor": [geom.label_anchor[0], geom.label_anchor[1]],
        })

    # 2. Emit 10 Origin Nexus rays (canonical outward DAG order)
    for bid in cd.BRANCH_ORDER:
        geom = cd.BRANCH_GEOMETRY[bid]
        entry_id = slot_to_node_id[bid]["S01"]
        normal_edges.append([nexus.id, entry_id])
        meta_edges.append({
            "from": nexus.id,
            "to": entry_id,
            "style": "nexus_ray",
            "branch": bid,
            "color_from": cd.CANVAS_PALETTE["nexus_gold"],
            "color_to": geom.accent_hex,
        })

    # 3. Emit 168 intra-branch constellation edges (canonical outward DAG order)
    for bid in cd.BRANCH_ORDER:
        geom = cd.BRANCH_GEOMETRY[bid]
        smap = slot_to_node_id[bid]
        for u_slot, v_slot in geom.edges:
            u_id = smap[u_slot]
            v_id = smap[v_slot]
            normal_edges.append([u_id, v_id])
            meta_edges.append({
                "from": u_id,
                "to": v_id,
                "style": "constellation",
                "branch": bid,
                "color_from": geom.accent_hex,
                "color_to": geom.accent_hex,
            })

    # 4. Emit 10 Outer Star-Ring cross-branch bridges + 20 bridge arcs
    for br in cd.BRIDGES:
        if br.id in definitions:
            raise ValueError(f"Duplicate bridge ID '{br.id}'")
        geom_a = cd.BRANCH_GEOMETRY[br.branch_a]
        geom_b = cd.BRANCH_GEOMETRY[br.branch_b]
        anchor_a_id = slot_to_node_id[br.branch_a]["S10"]
        anchor_b_id = slot_to_node_id[br.branch_b]["S09"]
        bridge_depth = max(geom_a.slots["S10"].depth, geom_b.slots["S09"].depth) + 1

        definitions[br.id] = _make_definition(
            tier_id="bridge",
            title_key=br.title_key,
            title_fallback=br.title_fallback,
            desc_key=br.desc_key,
            desc_fallback=br.desc_fallback,
            icon=br.icon,
            rewards=br.rewards,
            required_mods=br.required_mods,
            is_root=False,
        )
        skills[br.id] = {
            "definition": br.id,
            "x": br.x,
            "y": br.y,
            "root": False,
        }
        meta_nodes[br.id] = {
            "branch": "bridge",
            "slot": br.slot,
            "tier": "bridge",
            "x": br.x,
            "y": br.y,
            "size": cd.TIER_SPECS["bridge"].size,
            "accent_hex": br.accent_hex,
            "icon": br.icon,
            "depth": bridge_depth,
        }
        meta_bridges.append({
            "id": br.id,
            "slot": br.slot,
            "branch_a": br.branch_a,
            "branch_b": br.branch_b,
            "angle_deg": br.angle_deg,
            "x": br.x,
            "y": br.y,
            "anchor_a_node_id": anchor_a_id,
            "anchor_b_node_id": anchor_b_id,
            "color_a": geom_a.accent_hex,
            "color_b": geom_b.accent_hex,
            "accent_hex": br.accent_hex,
            "icon": br.icon,
        })

        for anchor_id, anchor_branch, anchor_hex in (
            (anchor_a_id, br.branch_a, geom_a.accent_hex),
            (anchor_b_id, br.branch_b, geom_b.accent_hex),
        ):
            normal_edges.append([anchor_id, br.id])
            meta_edges.append({
                "from": anchor_id,
                "to": br.id,
                "style": "bridge_ring",
                "branch": anchor_branch,
                "color_from": anchor_hex,
                "color_to": br.accent_hex,
            })

    # 5. Assemble top-level Puffish v3 configs + Wave 11 constellation_meta.json
    xs = [s["x"] for s in skills.values()]
    ys = [s["y"] for s in skills.values()]

    config_json: dict[str, Any] = {
        "version": 3,
        "show_warnings": True,
        "categories": [cd.CATEGORY_ID],
    }

    category_json: dict[str, Any] = {
        "title": cd.text_component(f"{cd.CATEGORY_NS}.category", "Constellation"),
        "description": cd.text_component(
            f"{cd.CATEGORY_NS}.category.desc",
            "Awaken the Origin Nexus and combine any branches simultaneously. Earn points from every gameplay loop and every completed Age.",
        ),
        "icon": {"type": "texture", "data": {"texture": nexus.icon}},
        "background": "textures/gui/advancements/backgrounds/adventure.png",
        "colors": cd.CATEGORY_COLORS,
        "unlocked_by_default": True,
        "exclusive_root": False,
        "starting_points": cd.STARTING_POINTS,
        "spent_points_limit": cd.SPENT_POINTS_LIMIT,
        "erase_on_death": False,
    }

    connections_json: dict[str, Any] = {
        "normal": {
            "bidirectional": normal_edges,
            "unidirectional": [],
        },
        "exclusive": {
            "bidirectional": [],
            "unidirectional": [],
        },
    }

    constellation_meta_json: dict[str, Any] = {
        "schema_version": 1,
        "category_id": cd.FULL_CATEGORY_ID,
        "canvas": {
            "center": [0, 0],
            "bounds": {
                "min_x": min(xs),
                "max_x": max(xs),
                "min_y": min(ys),
                "max_y": max(ys),
            },
            "astrolabe_rings": [108, 250, cd.BRIDGE_RING_RADIUS, 480],
            "bridge_ring_radius": cd.BRIDGE_RING_RADIUS,
            "meridian_x": 0,
            "default_zoom": 0.65,
            "min_zoom": 0.35,
            "max_zoom": 2.0,
            "bg_palette": dict(cd.CANVAS_PALETTE),
        },
        "tiers": {
            tid: {
                "size": spec.size,
                "frame_px": spec.frame_px,
                "icon_px": spec.icon_px,
                "cost": spec.cost,
                "required_spent_points": spec.required_spent_points,
                "frame_tint": spec.frame_tint,
                "glow_radius": spec.glow_radius,
                "pulse_speed": spec.pulse_speed,
            }
            for tid, spec in cd.TIER_SPECS.items()
        },
        "branches": meta_branches,
        "bridges": meta_bridges,
        "nodes": meta_nodes,
        "edges": meta_edges,
    }

    return {
        PUFFISH_OUT / "config.json": config_json,
        CATEGORY_OUT / "category.json": category_json,
        CATEGORY_OUT / "definitions.json": definitions,
        CATEGORY_OUT / "skills.json": skills,
        CATEGORY_OUT / "connections.json": connections_json,
        CATEGORY_OUT / "experience.json": cd.EXPERIENCE_CONFIG,
        CATEGORY_OUT / "constellation_meta.json": constellation_meta_json,
    }


def serialize_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=1, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------------
# Geometry Helpers (Segment Crossings & Point-to-Segment Distance)
# ---------------------------------------------------------------------------

def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return (
        min(ax, bx) - EPS <= px <= max(ax, bx) + EPS
        and min(ay, by) - EPS <= py <= max(ay, by) + EPS
    )


def _segments_intersect(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    p4: tuple[float, float],
) -> bool:
    o1 = _orient(p1[0], p1[1], p2[0], p2[1], p3[0], p3[1])
    o2 = _orient(p1[0], p1[1], p2[0], p2[1], p4[0], p4[1])
    o3 = _orient(p3[0], p3[1], p4[0], p4[1], p1[0], p1[1])
    o4 = _orient(p3[0], p3[1], p4[0], p4[1], p2[0], p2[1])
    if (o1 > EPS and o2 < -EPS or o1 < -EPS and o2 > EPS) and (
        o3 > EPS and o4 < -EPS or o3 < -EPS and o4 > EPS
    ):
        return True
    if abs(o1) <= EPS and _on_segment(p1[0], p1[1], p2[0], p2[1], p3[0], p3[1]):
        return True
    if abs(o2) <= EPS and _on_segment(p1[0], p1[1], p2[0], p2[1], p4[0], p4[1]):
        return True
    if abs(o3) <= EPS and _on_segment(p3[0], p3[1], p4[0], p4[1], p1[0], p1[1]):
        return True
    if abs(o4) <= EPS and _on_segment(p3[0], p3[1], p4[0], p4[1], p2[0], p2[1]):
        return True
    return False


def _point_to_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= EPS:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# ---------------------------------------------------------------------------
# Exhaustive Validator (--validate & optional --check-assets)
# ---------------------------------------------------------------------------

def _validate_component(comp: Any, ctx: str, errors: list[str]) -> None:
    if not isinstance(comp, dict):
        errors.append(f"{ctx}: text component must be a dict, got {type(comp).__name__}")
        return
    if "text" in comp:
        errors.append(f"{ctx}: raw untranslated 'text' component is forbidden; use translate+fallback")
    tr = comp.get("translate")
    fb = comp.get("fallback")
    if not isinstance(tr, str) or not tr.strip():
        errors.append(f"{ctx}: missing non-empty 'translate' key")
    if not isinstance(fb, str) or not fb.strip():
        errors.append(f"{ctx}: missing non-empty 'fallback' text")


def validate_payloads(
    payloads: dict[Path, dict[str, Any]],
    *,
    check_assets: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """Run exhaustive schema, zero-lockout, DAG, geometry, economy, and cap checks."""
    errors: list[str] = []

    config = payloads[PUFFISH_OUT / "config.json"]
    category = payloads[CATEGORY_OUT / "category.json"]
    definitions = payloads[CATEGORY_OUT / "definitions.json"]
    skills = payloads[CATEGORY_OUT / "skills.json"]
    connections = payloads[CATEGORY_OUT / "connections.json"]
    experience = payloads[CATEGORY_OUT / "experience.json"]
    meta = payloads[CATEGORY_OUT / "constellation_meta.json"]

    # 1. Config & Category Economy / Zero-Lockout Checks
    if config.get("version") != 3:
        errors.append(f"config.json: version must be 3, got {config.get('version')}")
    if config.get("categories") != [cd.CATEGORY_ID]:
        errors.append(f"config.json: categories must be ['{cd.CATEGORY_ID}'], got {config.get('categories')}")

    if category.get("exclusive_root") is not False:
        errors.append("category.json: exclusive_root MUST be false (zero root lockout)")
    if category.get("unlocked_by_default") is not True:
        errors.append("category.json: unlocked_by_default MUST be true")
    if category.get("erase_on_death") is not False:
        errors.append("category.json: erase_on_death MUST be false")
    if category.get("starting_points") != cd.STARTING_POINTS:
        errors.append(f"category.json: starting_points must be {cd.STARTING_POINTS}")
    if category.get("spent_points_limit") != cd.SPENT_POINTS_LIMIT:
        errors.append(f"category.json: spent_points_limit must be {cd.SPENT_POINTS_LIMIT}")
    _validate_component(category.get("title"), "category.title", errors)
    _validate_component(category.get("description"), "category.description", errors)

    # 2. Strict Puffish noUnused Schema & Node/Definition Integrity
    meta_nodes = meta.get("nodes", {})
    if set(definitions.keys()) != set(skills.keys()):
        errors.append("definitions.json and skills.json key sets differ")
    if set(meta_nodes.keys()) != set(skills.keys()):
        errors.append("constellation_meta.json nodes and skills.json key sets differ")
    if len(skills) != cd.CANONICAL_TOTAL_NODES:
        errors.append(f"Expected {cd.CANONICAL_TOTAL_NODES} nodes, got {len(skills)}")

    roots = [sid for sid, s in skills.items() if s.get("root") is True]
    if roots != ["origin_nexus"]:
        errors.append(f"Expected single root ['origin_nexus'], got {roots}")

    for sid, sdata in skills.items():
        unknown = set(sdata.keys()) - cd.ALLOWED_SKILL_KEYS
        if unknown:
            errors.append(f"skills.json[{sid}]: illegal keys {sorted(unknown)} (fails Puffish noUnused)")
        if sdata.get("definition") != sid:
            errors.append(f"skills.json[{sid}]: definition mismatch {sdata.get('definition')}")
        if not isinstance(sdata.get("x"), int) or not isinstance(sdata.get("y"), int):
            errors.append(f"skills.json[{sid}]: coordinates must be integers")

    # 3. Exclusive Connections MUST Be Empty (Zero Lockout)
    excl = connections.get("exclusive", {})
    if excl.get("bidirectional") or excl.get("unidirectional"):
        errors.append("connections.json: exclusive connections MUST be empty (zero lockout)")
    norm = connections.get("normal", {})
    if norm.get("unidirectional"):
        errors.append("connections.json: normal.unidirectional must be empty; use bidirectional")
    raw_edges = norm.get("bidirectional", [])
    if len(raw_edges) != cd.CANONICAL_TOTAL_EDGES:
        errors.append(f"Expected {cd.CANONICAL_TOTAL_EDGES} normal bidirectional edges, got {len(raw_edges)}")

    # 4. Definitions Strict Schema, Naming, Tiers, Attributes, Mod Gating & Global Caps
    attr_totals: dict[str, float] = collections.defaultdict(float)
    attr_ops: dict[str, set[str]] = collections.defaultdict(set)
    branch_costs: dict[str, int] = collections.defaultdict(int)
    total_tree_cost = 0
    referenced_icons: set[str] = set()
    referenced_lang_keys: set[str] = set()

    for key_src in (category.get("title"), category.get("description")):
        if isinstance(key_src, dict) and isinstance(key_src.get("translate"), str):
            referenced_lang_keys.add(key_src["translate"])
    cat_icon = category.get("icon", {}).get("data", {}).get("texture")
    if isinstance(cat_icon, str):
        referenced_icons.add(cat_icon)

    for did, ddata in definitions.items():
        unknown = set(ddata.keys()) - cd.ALLOWED_DEFINITION_KEYS
        if unknown:
            errors.append(f"definitions.json[{did}]: illegal keys {sorted(unknown)} (fails Puffish noUnused)")
        _validate_component(ddata.get("title"), f"definitions[{did}].title", errors)
        _validate_component(ddata.get("description"), f"definitions[{did}].description", errors)
        if "extra_description" in ddata:
            _validate_component(ddata.get("extra_description"), f"definitions[{did}].extra_description", errors)
        for comp_field in ("title", "description", "extra_description"):
            comp = ddata.get(comp_field)
            if isinstance(comp, dict) and isinstance(comp.get("translate"), str):
                referenced_lang_keys.add(comp["translate"])

        # Icon & Frame checks
        icon_cfg = ddata.get("icon", {})
        if icon_cfg.get("type") != "texture":
            errors.append(f"definitions[{did}]: icon.type must be 'texture'")
        else:
            tex = icon_cfg.get("data", {}).get("texture", "")
            if not isinstance(tex, str) or not tex.startswith(cd.SKILL_TEX_PREFIX) or not tex.endswith(".png"):
                errors.append(f"definitions[{did}]: invalid icon texture '{tex}'")
            else:
                referenced_icons.add(tex)

        frame_cfg = ddata.get("frame", {})
        if frame_cfg.get("type") != "texture":
            errors.append(f"definitions[{did}]: frame.type must be 'texture'")
        else:
            fdata = frame_cfg.get("data", {})
            for req_state in ("available", "unlocked"):
                if req_state not in fdata:
                    errors.append(f"definitions[{did}]: texture frame missing required key '{req_state}'")
            for st_val in fdata.values():
                if isinstance(st_val, str) and st_val.startswith(cd.SKILL_TEX_PREFIX):
                    referenced_icons.add(st_val)

        # Tier & Naming checks
        mnode = meta_nodes.get(did, {})
        tier_id = mnode.get("tier")
        branch_id = mnode.get("branch")
        if tier_id not in cd.TIER_SPECS:
            errors.append(f"constellation_meta.nodes[{did}]: unknown tier '{tier_id}'")
            continue
        tspec = cd.TIER_SPECS[tier_id]

        if tier_id == "nexus":
            if did != "origin_nexus":
                errors.append(f"Nexus node must be named 'origin_nexus', got '{did}'")
        elif tier_id == "bridge":
            if not cd.BRIDGE_NODE_ID_RE.match(did):
                errors.append(f"Bridge node ID '{did}' violates bridge_<A>_<B> convention")
        else:
            if not cd.BRANCH_NODE_ID_RE.match(did):
                errors.append(f"Branch node ID '{did}' violates <branch>_(t1|t2|t3)_<slug> convention")
            expected_prefix = f"{branch_id}_{cd.TIER_TO_CODE[tier_id]}_"
            if not did.startswith(expected_prefix):
                errors.append(f"Node '{did}' expected prefix '{expected_prefix}' for branch={branch_id}, tier={tier_id}")

        if ddata.get("cost") != tspec.cost:
            errors.append(f"definitions[{did}]: cost={ddata.get('cost')} != expected {tspec.cost} for tier {tier_id}")
        if ddata.get("required_spent_points", 0) != tspec.required_spent_points:
            errors.append(
                f"definitions[{did}]: required_spent_points={ddata.get('required_spent_points')} != {tspec.required_spent_points}"
            )
        if tier_id != "nexus" and ddata.get("required_skills", 1) != tspec.required_skills:
            errors.append(f"definitions[{did}]: required_skills must be {tspec.required_skills}")
        if abs(float(ddata.get("size", 1.0)) - tspec.size) > EPS:
            errors.append(f"definitions[{did}]: size={ddata.get('size')} != {tspec.size}")

        total_tree_cost += int(ddata.get("cost", 0))
        if branch_id in cd.BRANCH_GEOMETRY:
            branch_costs[branch_id] += int(ddata.get("cost", 0))

        # Rewards & Attributes checks
        rewards = ddata.get("rewards", [])
        if not rewards:
            errors.append(f"definitions[{did}]: node has no rewards")
        req_mods = set(ddata.get("required_mods", []))
        for idx, reward in enumerate(rewards):
            rtype = reward.get("type")
            rdata = reward.get("data", {})
            if rtype == "puffish_skills:attribute":
                attr_id = rdata.get("attribute", "")
                op = rdata.get("operation", "")
                val = rdata.get("value")
                if not isinstance(attr_id, str):
                    errors.append(f"definitions[{did}].rewards[{idx}]: attribute must be str")
                    continue
                if "generic." in attr_id or "player." in attr_id:
                    errors.append(f"definitions[{did}]: legacy 1.21.1 prefixed attribute '{attr_id}' is forbidden")
                if attr_id in cd.FORBIDDEN_VANILLA_ATTRIBUTES:
                    errors.append(f"definitions[{did}]: non-player attribute '{attr_id}' is forbidden")
                if attr_id not in cd.VALID_PLAYER_ATTRIBUTES:
                    errors.append(f"definitions[{did}]: unverified/unknown player attribute '{attr_id}'")
                if op not in cd.VALID_ATTRIBUTE_OPERATIONS:
                    errors.append(f"definitions[{did}]: invalid operation '{op}' on '{attr_id}'")
                if not isinstance(val, (int, float)) or isinstance(val, bool) or math.isnan(val) or math.isinf(val):
                    errors.append(f"definitions[{did}]: invalid numeric value '{val}' on '{attr_id}'")
                    continue
                if attr_id in cd.MULTIPLY_BASE_REQUIRED_ATTRIBUTES and op != "multiply_base":
                    errors.append(f"definitions[{did}]: '{attr_id}' MUST use operation 'multiply_base', got '{op}'")
                if attr_id in cd.NEGATIVE_VALUE_REQUIRED_ATTRIBUTES and val >= 0:
                    errors.append(f"definitions[{did}]: '{attr_id}' MUST have negative value, got {val}")
                if attr_id not in cd.NEGATIVE_VALUE_REQUIRED_ATTRIBUTES and val <= 0:
                    errors.append(f"definitions[{did}]: '{attr_id}' should have positive value, got {val}")
                if attr_id.startswith(f"{cd.ISS_MOD_ID}:") and cd.ISS_MOD_ID not in req_mods:
                    errors.append(f"definitions[{did}]: uses '{attr_id}' without required_mods=['{cd.ISS_MOD_ID}']")
                if attr_id in cd.GLOBAL_ATTRIBUTE_CAPS:
                    expected_op = cd.GLOBAL_ATTRIBUTE_CAPS[attr_id][0]
                    if op != expected_op:
                        errors.append(f"definitions[{did}]: '{attr_id}' expects op '{expected_op}', got '{op}'")
                attr_totals[attr_id] += float(val)
                attr_ops[attr_id].add(op)
            elif rtype == "puffish_skills:tag":
                tag_name = rdata.get("tag", "")
                if not isinstance(tag_name, str) or not tag_name.strip():
                    errors.append(f"definitions[{did}].rewards[{idx}]: empty tag")
            else:
                errors.append(f"definitions[{did}].rewards[{idx}]: unexpected reward type '{rtype}'")

    # Branch & Total Cost Budget Checks
    for bid in cd.BRANCH_ORDER:
        bcost = branch_costs[bid]
        if not (cd.BRANCH_COST_MIN <= bcost <= cd.BRANCH_COST_MAX):
            errors.append(f"Branch '{bid}' cost {bcost} outside allowed [{cd.BRANCH_COST_MIN}, {cd.BRANCH_COST_MAX}]")
    if not (cd.TREE_COST_MIN <= total_tree_cost <= cd.TREE_COST_MAX):
        errors.append(f"Total tree cost {total_tree_cost} outside allowed [{cd.TREE_COST_MIN}, {cd.TREE_COST_MAX}]")

    # 5. Global Attribute Caps & 7 Composite Stacking Invariants (w10_economy_spec.md §5.2-5.3)
    for attr_id, total_val in sorted(attr_totals.items()):
        cap_info = cd.GLOBAL_ATTRIBUTE_CAPS.get(attr_id)
        if cap_info is None:
            continue
        _exp_op, limit, is_neg_floor = cap_info
        if is_neg_floor:
            if total_val < limit - EPS:
                errors.append(f"Global cap violation: {attr_id} sum={total_val:.4f} < floor {limit:.4f}")
        else:
            if total_val > limit + EPS:
                errors.append(f"Global cap violation: {attr_id} sum={total_val:.4f} > cap {limit:.4f}")

    # Composite Invariant 1: Anti-Godmode Resistance Cap (<= 0.32)
    base_res = attr_totals["puffish_attributes:resistance"]
    for kind in ("melee_resistance", "ranged_resistance", "magic_resistance"):
        combo = base_res + attr_totals[f"puffish_attributes:{kind}"]
        if combo > 0.32 + EPS:
            errors.append(f"Composite cap violation: resistance + {kind} = {combo:.4f} > 0.32")

    # Composite Invariant 2: Melee Multiplier Cap (<= 0.50)
    max_weapon = max(
        attr_totals["puffish_attributes:sword_damage"],
        attr_totals["puffish_attributes:axe_damage"],
        attr_totals["puffish_attributes:mace_damage"],
        attr_totals["puffish_attributes:trident_damage"],
    )
    melee_combo = attr_totals["puffish_attributes:melee_damage"] + max_weapon
    if melee_combo > 0.50 + EPS:
        errors.append(f"Composite cap violation: melee_damage + max(weapon) = {melee_combo:.4f} > 0.50")

    # Composite Invariant 3: Magic Multiplier Cap (<= 0.50)
    magic_combo = attr_totals["puffish_attributes:magic_damage"] + attr_totals["irons_spellbooks:spell_power"]
    if magic_combo > 0.50 + EPS:
        errors.append(f"Composite cap violation: magic_damage + spell_power = {magic_combo:.4f} > 0.50")

    # Composite Invariant 4: Speed Composite Cap (<= 0.32)
    speed_combo = attr_totals["minecraft:movement_speed"] + attr_totals["puffish_attributes:sprinting_speed"]
    if speed_combo > 0.32 + EPS:
        errors.append(f"Composite cap violation: movement_speed + sprinting_speed = {speed_combo:.4f} > 0.32")

    # Composite Invariant 5: Mining Speed Composite Cap (<= 0.75)
    max_tool = max(
        attr_totals["puffish_attributes:pickaxe_speed"],
        attr_totals["puffish_attributes:axe_speed"],
        attr_totals["puffish_attributes:shovel_speed"],
    )
    mining_combo = (
        attr_totals["puffish_attributes:mining_speed"]
        + attr_totals["puffish_attributes:breaking_speed"]
        + attr_totals["minecraft:block_break_speed"]
        + max_tool
    )
    if mining_combo > 0.75 + EPS:
        errors.append(f"Composite cap violation: composite mining speed = {mining_combo:.4f} > 0.75")

    # Composite Invariant 6: Jump Cap (no stacking jump_strength on top of jump; combined <= 0.18)
    if attr_totals["minecraft:jump_strength"] > EPS and attr_totals["puffish_attributes:jump"] > EPS:
        errors.append("Composite cap violation: do not stack minecraft:jump_strength with puffish_attributes:jump")
    if attr_totals["minecraft:jump_strength"] + attr_totals["puffish_attributes:jump"] > 0.18 + EPS:
        errors.append("Composite cap violation: combined jump boost > 0.18")

    # Composite Invariant 7: Fall Cap (never stack negative fall_damage_multiplier with fall_reduction)
    if attr_totals["minecraft:fall_damage_multiplier"] < -EPS:
        errors.append("Composite cap violation: negative minecraft:fall_damage_multiplier is forbidden")

    # 6. DAG Acyclicity, Reachability, Tier Reachability & Multi-Branch Simulation
    adj_dir: dict[str, list[str]] = {n: [] for n in skills}
    adj_undir: dict[str, set[str]] = {n: set() for n in skills}
    indegree: dict[str, int] = {n: 0 for n in skills}
    seen_undir: set[frozenset[str]] = set()
    edge_pairs: list[tuple[str, str]] = []

    for edge in raw_edges:
        if not isinstance(edge, list) or len(edge) != 2:
            errors.append(f"Malformed edge: {edge!r}")
            continue
        u, v = edge
        if u not in skills or v not in skills:
            errors.append(f"Broken edge endpoint: [{u}, {v}]")
            continue
        if u == v:
            errors.append(f"Self-loop detected on '{u}'")
            continue
        ukey = frozenset((u, v))
        if ukey in seen_undir:
            errors.append(f"Duplicate edge detected: [{u}, {v}]")
            continue
        seen_undir.add(ukey)
        edge_pairs.append((u, v))
        adj_dir[u].append(v)
        adj_undir[u].add(v)
        adj_undir[v].add(u)
        indegree[v] += 1

        du = meta_nodes[u]["depth"]
        dv = meta_nodes[v]["depth"]
        if not (du < dv):
            errors.append(f"Non-outward edge depth: {u}(depth={du}) -> {v}(depth={dv})")
        ru = cd.TIER_SPECS[meta_nodes[u]["tier"]].rank
        rv = cd.TIER_SPECS[meta_nodes[v]["tier"]].rank
        if ru > rv:
            errors.append(f"Tier inversion edge: {u}({meta_nodes[u]['tier']}) -> {v}({meta_nodes[v]['tier']})")

    # Kahn topological sort (directed DAG check)
    q = collections.deque([n for n, deg in indegree.items() if deg == 0])
    topo_count = 0
    while q:
        cur = q.popleft()
        topo_count += 1
        for nxt in adj_dir[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                q.append(nxt)
    if topo_count != len(skills):
        errors.append(f"Directed cycle detected in normal edges: topo sorted {topo_count}/{len(skills)}")

    # Directed BFS from origin_nexus
    def _bfs(allowed_tiers: set[str] | None = None) -> set[str]:
        visited = {"origin_nexus"}
        dq = collections.deque(["origin_nexus"])
        while dq:
            cur = dq.popleft()
            for nxt in adj_dir[cur]:
                if nxt in visited:
                    continue
                if allowed_tiers is not None and meta_nodes[nxt]["tier"] not in allowed_tiers:
                    continue
                visited.add(nxt)
                dq.append(nxt)
        return visited

    reachable = _bfs()
    if len(reachable) != len(skills):
        orphans = sorted(set(skills) - reachable)
        errors.append(f"Unreachable orphan nodes from origin_nexus: {orphans[:10]} (total {len(orphans)})")

    minors_reach = _bfs({"nexus", "minor"})
    expected_minors = {n for n, m in meta_nodes.items() if m["tier"] == "minor"}
    if not expected_minors.issubset(minors_reach):
        errors.append(f"Some minor nodes gated behind non-minor nodes: {sorted(expected_minors - minors_reach)}")

    notables_reach = _bfs({"nexus", "minor", "notable"})
    expected_notables = {n for n, m in meta_nodes.items() if m["tier"] == "notable"}
    if not expected_notables.issubset(notables_reach):
        errors.append(f"Some notable nodes gated behind keystones/bridges: {sorted(expected_notables - notables_reach)}")

    # Simultaneous 10-Branch Unlock Simulation (verifies zero lockout under Puffish state rules)
    sim_unlocked = {"origin_nexus"}
    sim_spent = definitions["origin_nexus"]["cost"]
    for bmeta in meta.get("branches", []):
        entry = bmeta["entry_node_id"]
        if entry not in adj_undir["origin_nexus"]:
            errors.append(f"Simulation: origin_nexus does not connect to branch entry '{entry}'")
        else:
            sim_unlocked.add(entry)
            sim_spent += definitions[entry]["cost"]
    if len(sim_unlocked) != 11 or sim_spent != 10:
        errors.append(f"Simulation: failed to unlock all 10 branch entries simultaneously (unlocked={len(sim_unlocked)}, spent={sim_spent})")

    # 7. Geometry Verification (Spacing, Clear Sky, Crossings, Unrelated Node-to-Edge Distance)
    node_list = list(skills.keys())
    min_normal_dist = float("inf")
    min_keystone_dist = float("inf")
    min_nexus_dist = float("inf")
    min_clear_sky = float("inf")

    for i in range(len(node_list)):
        n1 = node_list[i]
        x1, y1 = skills[n1]["x"], skills[n1]["y"]
        t1 = meta_nodes[n1]["tier"]
        s1 = definitions[n1]["size"]
        for j in range(i + 1, len(node_list)):
            n2 = node_list[j]
            x2, y2 = skills[n2]["x"], skills[n2]["y"]
            t2 = meta_nodes[n2]["tier"]
            s2 = definitions[n2]["size"]
            d = math.hypot(x1 - x2, y1 - y2)
            clear_sky = d - 13.0 * s1 - 13.0 * s2
            if d < min_normal_dist:
                min_normal_dist = d
            if clear_sky < min_clear_sky:
                min_clear_sky = clear_sky
            if "keystone" in (t1, t2) and d < min_keystone_dist:
                min_keystone_dist = d
            if "nexus" in (t1, t2) and d < min_nexus_dist:
                min_nexus_dist = d
            if d < cd.MIN_NORMAL_SPACING_PX - EPS:
                errors.append(f"Spacing violation: {n1} <-> {n2} dist={d:.2f}px < {cd.MIN_NORMAL_SPACING_PX}px")
            if ("keystone" in (t1, t2) or "nexus" in (t1, t2)) and d < cd.MIN_KEYSTONE_SPACING_PX - EPS:
                errors.append(f"Keystone/Nexus spacing violation: {n1} <-> {n2} dist={d:.2f}px < {cd.MIN_KEYSTONE_SPACING_PX}px")
            if clear_sky <= cd.MIN_CLEAR_SKY_PX + EPS:
                errors.append(f"Clear sky violation: {n1} <-> {n2} clear_sky={clear_sky:.2f}px <= {cd.MIN_CLEAR_SKY_PX}px")

    # Edge-edge crossings (0 allowed)
    crossing_count = 0
    for i in range(len(edge_pairs)):
        u1, v1 = edge_pairs[i]
        p1 = (float(skills[u1]["x"]), float(skills[u1]["y"]))
        p2 = (float(skills[v1]["x"]), float(skills[v1]["y"]))
        for j in range(i + 1, len(edge_pairs)):
            u2, v2 = edge_pairs[j]
            if u1 in (u2, v2) or v1 in (u2, v2):
                continue
            p3 = (float(skills[u2]["x"]), float(skills[u2]["y"]))
            p4 = (float(skills[v2]["x"]), float(skills[v2]["y"]))
            if _segments_intersect(p1, p2, p3, p4):
                crossing_count += 1
                errors.append(f"Edge crossing detected: ({u1}, {v1}) crosses ({u2}, {v2})")

    # Unrelated node-to-edge clearance
    min_node_edge_dist = float("inf")
    for u, v in edge_pairs:
        ax, ay = float(skills[u]["x"]), float(skills[u]["y"])
        bx, by = float(skills[v]["x"]), float(skills[v]["y"])
        for nid in node_list:
            if nid in (u, v):
                continue
            px, py = float(skills[nid]["x"]), float(skills[nid]["y"])
            dist = _point_to_segment_distance(px, py, ax, ay, bx, by)
            if dist < min_node_edge_dist:
                min_node_edge_dist = dist
            min_req = 13.0 * definitions[nid]["size"] + 8.0
            if dist <= min_req + EPS:
                errors.append(
                    f"Node-to-edge clip: {nid} is {dist:.2f}px from edge ({u}, {v}) (requires > {min_req:.2f}px)"
                )

    # 8. Experience Economy & Anti-Exploit Checks
    if experience.get("level_limit") != cd.XP_LEVEL_LIMIT:
        errors.append(f"experience.json: level_limit must be {cd.XP_LEVEL_LIMIT}")
    if experience.get("reset_on_death") is not False:
        errors.append("experience.json: reset_on_death must be false")
    if cd.STARTING_POINTS + cd.AGE_QUEST_POINTS + experience.get("level_limit", 0) != cd.SPENT_POINTS_LIMIT:
        errors.append("Point inflow sum mismatch: starting + 32 quests + level_limit != spent_points_limit")
    expr = experience.get("experience_per_level", {}).get("data", {}).get("expression")
    if expr != cd.XP_EXPRESSION:
        errors.append(f"experience.json: expression mismatch '{expr}'")
    xp_values = [cd.xp_for_level(lv) for lv in range(cd.XP_LEVEL_LIMIT)]
    if any(xp_values[i] > xp_values[i + 1] for i in range(len(xp_values) - 1)):
        errors.append("XP curve is not monotonically non-decreasing")
    if xp_values[0] != 45 or xp_values[-1] != 1200 or sum(xp_values) != cd.EXPECTED_CUMULATIVE_XP:
        errors.append(f"XP curve anchor mismatch: first={xp_values[0]}, last={xp_values[-1]}, sum={sum(xp_values)}")

    sources = experience.get("sources", [])
    saw_kill_guard = False
    saw_ore_guard = False
    for idx, src in enumerate(sources):
        stype = src.get("type", "")
        sdata = src.get("data", {})
        if stype not in cd.VALID_PUFFISH_EXPERIENCE_SOURCES:
            errors.append(f"experience.sources[{idx}]: invalid Puffish source type '{stype}'")
        if stype in cd.FORBIDDEN_EXPERIENCE_SOURCES:
            errors.append(f"experience.sources[{idx}]: forbidden exploit source '{stype}'")
        if stype == "puffish_skills:criterion":
            trig = sdata.get("criterion", {}).get("trigger", "")
            if trig in cd.FORBIDDEN_CRITERION_TRIGGERS:
                errors.append(f"experience.sources[{idx}]: forbidden criterion trigger '{trig}'")
        if stype == "puffish_skills:kill_entity":
            af = sdata.get("anti_farming_per_chunk", {})
            if af.get("limit_per_chunk", 999) <= 25 and af.get("reset_after_seconds", 0) >= 180:
                saw_kill_guard = True
            else:
                errors.append("experience.json: kill_entity anti_farming_per_chunk missing or too permissive")
        if stype == "puffish_skills:mine_block":
            raw_src = json.dumps(sdata)
            if "#c:ores" in raw_src:
                if "minecraft:silk_touch" in raw_src and "minecraft:ancient_debris" in raw_src:
                    saw_ore_guard = True
                else:
                    errors.append("experience.json: ore mine_block must guard silk_touch and exclude ancient_debris")
    if not saw_kill_guard:
        errors.append("experience.json: missing verified kill_entity anti_farming_per_chunk source")
    if not saw_ore_guard:
        errors.append("experience.json: missing verified ore mine_block anti-exploit source")

    # 9. Constellation Meta Sidecar Integrity
    if meta.get("schema_version") != 1:
        errors.append(f"constellation_meta.json: schema_version must be 1, got {meta.get('schema_version')}")
    if len(meta.get("branches", [])) != 10:
        errors.append(f"constellation_meta.json: expected 10 branches, got {len(meta.get('branches', []))}")
    if len(meta.get("bridges", [])) != 10:
        errors.append(f"constellation_meta.json: expected 10 bridges, got {len(meta.get('bridges', []))}")
    if len(meta.get("edges", [])) != len(raw_edges):
        errors.append("constellation_meta.json: edges length mismatch vs connections.json")
    for bmeta in meta.get("branches", []):
        for hex_key in ("accent_hex", "nebula_hex"):
            if not cd.HEX_COLOR_RE.match(str(bmeta.get(hex_key, ""))):
                errors.append(f"constellation_meta.branches[{bmeta.get('id')}].{hex_key}: invalid hex")
        referenced_icons.add(bmeta["emblem_icon"])
        for kfield in ("title_key", "short_key", "tagline_key"):
            referenced_lang_keys.add(bmeta[kfield])
    for tmeta in meta.get("tiers", {}).values():
        referenced_icons.add(tmeta["frame_tint"])

    # 10. Optional Disk Asset & Lang Verification (--check-assets)
    if check_assets:
        for tex in sorted(referenced_icons):
            if tex.startswith(cd.SKILL_TEX_PREFIX):
                fname = tex[len(cd.SKILL_TEX_PREFIX):]
                fpath = SKILLS_TEX_DIR / fname
                if not fpath.is_file():
                    errors.append(f"Missing skill texture PNG: {fpath.relative_to(ROOT).as_posix()}")
        for locale in ("en_us", "it_it"):
            lpath = LANG_DIR / f"{locale}.json"
            if not lpath.is_file():
                errors.append(f"Missing lang file: {lpath.relative_to(ROOT).as_posix()}")
                continue
            try:
                lang_data = json.loads(lpath.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                errors.append(f"Invalid lang JSON {lpath.name}: {exc}")
                continue
            for key in sorted(referenced_lang_keys):
                val = lang_data.get(key)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"Missing/empty lang key '{key}' in {locale}.json")

    stats = {
        "nodes": len(skills),
        "definitions": len(definitions),
        "edges_normal": len(raw_edges),
        "edges_exclusive": len(excl.get("bidirectional", [])) + len(excl.get("unidirectional", [])),
        "branches": len(meta.get("branches", [])),
        "bridges": len(meta.get("bridges", [])),
        "total_tree_cost": total_tree_cost,
        "branch_costs": dict(branch_costs),
        "xp_sources": len(sources),
        "cumulative_xp": sum(xp_values),
        "min_normal_px": round(min_normal_dist, 2),
        "min_keystone_px": round(min_keystone_dist, 2),
        "min_nexus_px": round(min_nexus_dist, 2),
        "min_clear_sky_px": round(min_clear_sky, 2),
        "min_node_edge_px": round(min_node_edge_dist, 2),
        "edge_crossings": crossing_count,
        "topo_sorted": topo_count,
        "bfs_reachable": len(reachable),
        "unique_icons": len(referenced_icons),
        "unique_lang_keys": len(referenced_lang_keys),
        "unique_attributes": len(attr_totals),
    }
    return errors, stats


# ---------------------------------------------------------------------------
# Disk Write & Determinism Check (--check)
# ---------------------------------------------------------------------------

def write_payloads(payloads: dict[Path, dict[str, Any]]) -> None:
    CATEGORY_OUT.mkdir(parents=True, exist_ok=True)
    for path, data in payloads.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(serialize_json(data), encoding="utf-8", newline="\n")


def check_payloads_on_disk(payloads: dict[Path, dict[str, Any]]) -> list[str]:
    diffs: list[str] = []
    for path, data in payloads.items():
        rel = path.relative_to(ROOT).as_posix()
        expected = serialize_json(data)
        if not path.is_file():
            diffs.append(f"MISSING: {rel}")
            continue
        actual_bytes = path.read_bytes()
        if actual_bytes.startswith(b"\xef\xbb\xbf"):
            diffs.append(f"UTF-8 BOM present: {rel}")
            continue
        actual = actual_bytes.decode("utf-8").replace("\r\n", "\n")
        if actual != expected:
            diffs.append(f"STALE/DIFF: {rel}")
    return diffs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated files on disk match generator output deterministically without writing.",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate schema strictness, zero lockout, DAG/BFS reachability, spacing, crossings, economy & attribute caps.",
    )
    parser.add_argument(
        "--check-assets",
        action="store_true",
        help="With --validate, also verify all referenced PNG icons and EN/IT lang keys exist on disk.",
    )
    parser.add_argument(
        "--print-keys",
        action="store_true",
        help="Print JSON inventory of all emitted translation keys and texture icons.",
    )
    args = parser.parse_args(argv)

    payloads = build_tree_payloads()

    if args.print_keys:
        defs = payloads[CATEGORY_OUT / "definitions.json"]
        meta = payloads[CATEGORY_OUT / "constellation_meta.json"]
        cat = payloads[CATEGORY_OUT / "category.json"]
        lang_keys: dict[str, str] = {
            cat["title"]["translate"]: cat["title"]["fallback"],
            cat["description"]["translate"]: cat["description"]["fallback"],
        }
        icons: set[str] = {cat["icon"]["data"]["texture"]}
        for d in defs.values():
            lang_keys[d["title"]["translate"]] = d["title"]["fallback"]
            lang_keys[d["description"]["translate"]] = d["description"]["fallback"]
            icons.add(d["icon"]["data"]["texture"])
            icons.update(d["frame"]["data"].values())
        for b in meta["branches"]:
            icons.add(b["emblem_icon"])
        for t in meta["tiers"].values():
            icons.add(t["frame_tint"])
        print(json.dumps({"lang_keys": lang_keys, "icons": sorted(icons)}, indent=2, ensure_ascii=False))
        return 0

    exit_code = 0
    if not args.check and not args.validate:
        write_payloads(payloads)
    elif not args.check and args.validate:
        # Running `--validate` alone validates in-memory payloads without mutating disk unless user runs default mode.
        pass

    if args.validate:
        val_errors, stats = validate_payloads(payloads, check_assets=args.check_assets)
        if val_errors:
            for err in val_errors:
                print(f"VALIDATION ERROR: {err}", file=sys.stderr)
            print(f"VALIDATE FAIL: {len(val_errors)} error(s)", file=sys.stderr)
            exit_code = 1
        else:
            print(
                f"VALIDATE PASS: {stats['nodes']} nodes ({stats['branches']} branches + {stats['bridges']} bridges + 1 nexus), "
                f"{stats['definitions']} defs, {stats['edges_normal']} normal / {stats['edges_exclusive']} exclusive edges, "
                f"cost={stats['total_tree_cost']} pts, min_norm={stats['min_normal_px']}px, min_key={stats['min_keystone_px']}px, "
                f"crossings={stats['edge_crossings']}, topo={stats['topo_sorted']}/{stats['nodes']}, "
                f"bfs={stats['bfs_reachable']}/{stats['nodes']}, attrs={stats['unique_attributes']}, xp_sum={stats['cumulative_xp']}"
            )

    if args.check:
        diffs = check_payloads_on_disk(payloads)
        if diffs:
            for diff in diffs:
                print(f"CHECK ERROR: {diff}", file=sys.stderr)
            print(f"CHECK FAIL: {len(diffs)} file(s) out of sync (run: py -3 scripts/gen_classes.py)", file=sys.stderr)
            exit_code = 1
        else:
            print(f"CHECK PASS: {len(payloads)} generated files under config/puffish_skills/ match deterministically")

    if not args.check and not args.validate:
        _, stats = validate_payloads(payloads, check_assets=False)
        print(
            f"Generated {len(payloads)} files: {stats['nodes']} skills, {stats['definitions']} definitions, "
            f"{stats['edges_normal']} normal + {stats['edges_exclusive']} exclusive connections "
            f"({stats['total_tree_cost']} total pts, {stats['xp_sources']} XP sources)"
        )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
