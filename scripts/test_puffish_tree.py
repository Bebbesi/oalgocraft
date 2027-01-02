#!/usr/bin/env python3
"""Comprehensive unit tests for OalgoCraft's Wave 10 10-Branch Constellation Skill Tree.

Validates:
  1. gen_classes.py --check --validate determinism and disk match
  2. Strict Puffish Skills 0.19.2 (MC 26.4) JSON schemas & Wave 11 constellation_meta.json sidecar
  3. Graph topology: 100% BFS reachability from origin_nexus, 0 orphans, 0 directed cycles,
     0 broken/duplicate/self-loop edges, tier-monotonic progression, non-ISS fallback reachability
  4. Zero root lockout: exclusive_root == False, 0 exclusive edges, faithful Puffish unlock
     state-machine simulation unlocking ALL 10 branches simultaneously + multi-branch 110-pt builds
  5. Constellation geometry: >= 46px normal spacing, >= 60px keystone/nexus spacing, > 12px frame
     clear sky, 0 edge-edge crossings, 0 unrelated node-to-edge clips
  6. Real MC 26.4 / puffish_attributes / neoforge / irons_spellbooks attribute IDs, live _work_mods
     JAR registry verification (when present), AttributeFix cap compliance, global & composite caps
  7. Balanced point & XP economy across Ages 1-16 (monotonic curve, early agency, anti-exploit)
  8. 100% EN <-> IT localization key parity, placeholder parity, UTF-8 no BOM, no empty/dup keys
  9. 100% icon & tier-frame existence, pure-stdlib RGBA PNG structural & CRC integrity, < 1 MiB

Run:
  py -3 -m unittest scripts/test_puffish_tree.py -v
"""
from __future__ import annotations

import collections
import json
import math
import os
import re
import struct
import subprocess
import sys
import unittest
import zipfile
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import classes_data as cd  # noqa: E402
import gen_classes  # noqa: E402

PUFFISH_DIR = ROOT / "config" / "puffish_skills"
CLASSES_DIR = PUFFISH_DIR / "categories" / "classes"
ATTRFIX_DIR = ROOT / "config" / "attributefix"
LANG_DIR = ROOT / "kubejs" / "assets" / "oalgocraft" / "lang"
SKILLS_TEX_DIR = ROOT / "kubejs" / "assets" / "oalgocraft" / "textures" / "gui" / "skills"

EPS = 1e-9

ALLOWED_CONFIG_KEYS = frozenset({"version", "show_warnings", "categories"})
ALLOWED_CATEGORY_KEYS = frozenset({
    "title",
    "description",
    "extra_description",
    "icon",
    "background",
    "colors",
    "unlocked_by_default",
    "starting_points",
    "exclusive_root",
    "spent_points_limit",
    "erase_on_death",
})
ALLOWED_CONNECTIONS_KEYS = frozenset({"normal", "exclusive"})
ALLOWED_CONNECTION_DIR_KEYS = frozenset({"bidirectional", "unidirectional"})
ALLOWED_EXPERIENCE_KEYS = frozenset({
    "experience_per_level",
    "level_limit",
    "sources",
    "reset_on_death",
})

HEX_COLOR_8_OR_6_RE = re.compile(r"^#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
PLACEHOLDER_RE = re.compile(r"%(?:(\d+)\$)?(?:\d+)?(?:\.\d+)?([sdfoxXeEgG%])")

# Vanilla MC 26.4 player base values for attributes present in config/attributefix/
VANILLA_PLAYER_BASES: dict[str, float] = {
    "minecraft:max_health": 20.0,
    "minecraft:armor": 0.0,
    "minecraft:armor_toughness": 0.0,
    "minecraft:attack_damage": 1.0,
    "minecraft:attack_knockback": 0.0,
    "minecraft:attack_speed": 4.0,
    "minecraft:knockback_resistance": 0.0,
    "minecraft:explosion_knockback_resistance": 0.0,
    "minecraft:movement_speed": 0.1,
    "minecraft:movement_efficiency": 0.0,
    "minecraft:water_movement_efficiency": 0.0,
    "minecraft:sneaking_speed": 0.3,
    "minecraft:step_height": 0.6,
    "minecraft:jump_strength": 0.42,
    "minecraft:safe_fall_distance": 3.0,
    "minecraft:fall_damage_multiplier": 1.0,
    "minecraft:burning_time": 1.0,
    "minecraft:oxygen_bonus": 0.0,
    "minecraft:luck": 0.0,
    "minecraft:max_absorption": 0.0,
    "minecraft:block_interaction_range": 4.5,
    "minecraft:entity_interaction_range": 3.0,
    "minecraft:block_break_speed": 1.0,
    "minecraft:mining_efficiency": 0.0,
    "minecraft:submerged_mining_speed": 0.2,
    "minecraft:sweeping_damage_ratio": 0.0,
    "puffish_attributes:stamina": 4.0,
    "neoforge:swim_speed": 1.0,
    "irons_spellbooks:max_mana": 100.0,
    "irons_spellbooks:mana_regen": 1.0,
    "irons_spellbooks:spell_power": 1.0,
    "irons_spellbooks:spell_resist": 1.0,
    "irons_spellbooks:cooldown_reduction": 1.0,
    "irons_spellbooks:cast_time_reduction": 1.0,
    "irons_spellbooks:casting_movespeed": 1.0,
    "irons_spellbooks:summon_damage": 1.0,
}

REQUIRED_SKILLS_UI_KEYS = (
    "oalgocraft.skills_ui.title",
    "oalgocraft.skills_ui.subtitle",
    "oalgocraft.skills_ui.multi_branch_banner",
    "oalgocraft.skills_ui.search_placeholder",
    "oalgocraft.skills_ui.points_available",
    "oalgocraft.skills_ui.points_spent",
    "oalgocraft.skills_ui.unlocked_count",
    "oalgocraft.skills_ui.filter_all",
    "oalgocraft.skills_ui.filter_combat",
    "oalgocraft.skills_ui.filter_industry",
    "oalgocraft.skills_ui.btn_center",
    "oalgocraft.skills_ui.btn_zoom_in",
    "oalgocraft.skills_ui.btn_zoom_out",
    "oalgocraft.skills_ui.btn_reset",
    "oalgocraft.skills_ui.reset_confirm_title",
    "oalgocraft.skills_ui.reset_confirm_body",
    "oalgocraft.skills_ui.state_locked",
    "oalgocraft.skills_ui.state_available",
    "oalgocraft.skills_ui.state_affordable",
    "oalgocraft.skills_ui.state_unlocked",
    "oalgocraft.skills_ui.tier_nexus",
    "oalgocraft.skills_ui.tier_minor",
    "oalgocraft.skills_ui.tier_notable",
    "oalgocraft.skills_ui.tier_bridge",
    "oalgocraft.skills_ui.tier_keystone",
    "oalgocraft.skills_ui.tooltip_cost",
    "oalgocraft.skills_ui.tooltip_requires_spent",
    "oalgocraft.skills_ui.tooltip_bridge_hint",
    "oalgocraft.skills_ui.tooltip_click_unlock",
)


def _load_json(path: Path) -> Any:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise AssertionError(f"UTF-8 BOM forbidden in {path.relative_to(ROOT).as_posix()}")
    return json.loads(raw.decode("utf-8"))


def _load_json_no_dups(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise AssertionError(f"UTF-8 BOM forbidden in {path.relative_to(ROOT).as_posix()}")
    dups: list[str] = []

    def _pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                dups.append(k)
            out[k] = v
        return out

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs_hook)
    if dups:
        raise AssertionError(f"Duplicate JSON keys in {path.name}: {dups[:10]}")
    return data


def _extract_placeholders(text: str) -> list[str]:
    found: list[str] = []
    for match in PLACEHOLDER_RE.finditer(text):
        token = match.group(0)
        if token == "%%":
            found.append("%%")
        else:
            found.append(token)
    return found


def _segments_intersect(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> bool:
    def orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_seg(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> bool:
        return (
            min(p[0], r[0]) - EPS <= q[0] <= max(p[0], r[0]) + EPS
            and min(p[1], r[1]) - EPS <= q[1] <= max(p[1], r[1]) + EPS
        )

    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    if (o1 > EPS and o2 < -EPS or o1 < -EPS and o2 > EPS) and (
        o3 > EPS and o4 < -EPS or o3 < -EPS and o4 > EPS
    ):
        return True
    if abs(o1) <= EPS and on_seg(a, c, b):
        return True
    if abs(o2) <= EPS and on_seg(a, d, b):
        return True
    if abs(o3) <= EPS and on_seg(c, a, d):
        return True
    if abs(o4) <= EPS and on_seg(c, b, d):
        return True
    return False


def _point_to_segment_dist(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom <= EPS:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _discover_work_mods_dir() -> Path | None:
    env_dir = os.environ.get("OALGOCRAFT_WORK_MODS")
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            return p
    # Standard swarm/worktree sibling layout: <scratch>/oalgocraft-wt/<wt> -> <scratch>/oalgocraft-mods/_work_mods
    for candidate in (
        ROOT.parent.parent / "oalgocraft-mods" / "_work_mods",
        ROOT.parent / "oalgocraft-mods" / "_work_mods",
    ):
        if candidate.is_dir():
            return candidate
    return None


def _parse_and_verify_rgba_png(path: Path) -> tuple[int, int, int]:
    """Pure-stdlib RGBA PNG structural, CRC, IDAT decompression, and non-empty alpha verifier.

    Returns (width, height, non_transparent_pixel_count).
    """
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"{path.name}: invalid PNG header signature")

    pos = 8
    width = height = 0
    bit_depth = color_type = interlace = -1
    saw_ihdr = False
    saw_iend = False
    idat_chunks: list[bytes] = []

    while pos < len(data):
        if pos + 12 > len(data):
            raise AssertionError(f"{path.name}: truncated PNG chunk header at offset {pos}")
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk_start = pos + 8
        chunk_end = chunk_start + length
        crc_end = chunk_end + 4
        if crc_end > len(data):
            raise AssertionError(f"{path.name}: truncated chunk {ctype!r} payload")
        payload = data[chunk_start:chunk_end]
        expected_crc = struct.unpack(">I", data[chunk_end:crc_end])[0]
        actual_crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise AssertionError(f"{path.name}: CRC mismatch in {ctype!r} chunk")

        if ctype == b"IHDR":
            if length != 13:
                raise AssertionError(f"{path.name}: IHDR length {length} != 13")
            width, height, bit_depth, color_type, compression, filt, interlace = struct.unpack(
                ">IIBBBBB", payload
            )
            if compression != 0 or filt != 0:
                raise AssertionError(f"{path.name}: unsupported PNG compression/filter method")
            saw_ihdr = True
        elif ctype == b"IDAT":
            idat_chunks.append(payload)
        elif ctype == b"IEND":
            saw_iend = True
            pos = crc_end
            break
        pos = crc_end

    if not saw_ihdr or not saw_iend:
        raise AssertionError(f"{path.name}: missing IHDR or IEND chunk")
    if color_type != 6 or bit_depth != 8:
        raise AssertionError(
            f"{path.name}: expected 8-bit RGBA (color_type=6, bit_depth=8), got ({color_type}, {bit_depth})"
        )
    if interlace != 0:
        raise AssertionError(f"{path.name}: interlaced PNG not expected")
    if not idat_chunks:
        raise AssertionError(f"{path.name}: missing IDAT chunk")

    raw_scanlines = zlib.decompress(b"".join(idat_chunks))
    stride = width * 4
    expected_len = height * (1 + stride)
    if len(raw_scanlines) != expected_len:
        raise AssertionError(
            f"{path.name}: decompressed IDAT length {len(raw_scanlines)} != {expected_len}"
        )

    # Reconstruct unfiltered RGBA scanlines to inspect real alpha channel values
    prev_row = bytearray(stride)
    visible_pixels = 0
    bpp = 4
    offset = 0
    for _y in range(height):
        ftype = raw_scanlines[offset]
        offset += 1
        row = bytearray(raw_scanlines[offset:offset + stride])
        offset += stride
        if ftype == 0:
            pass
        elif ftype == 1:  # Sub
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                row[i] = (row[i] + prev_row[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev_row[i]
                row[i] = (row[i] + ((left + up) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev_row[i]
                c = prev_row[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        else:
            raise AssertionError(f"{path.name}: unknown PNG scanline filter type {ftype}")
        for x in range(width):
            if row[x * 4 + 3] > 0:
                visible_pixels += 1
        prev_row = row

    return width, height, visible_pixels


class PuffishUnlockSimulator:
    """Faithful simulation of Puffish Skills 0.19.2 CategoryData.getSkillState & canAfford."""

    def __init__(
        self,
        category: dict[str, Any],
        skills: dict[str, dict[str, Any]],
        definitions: dict[str, dict[str, Any]],
        connections: dict[str, Any],
        points_total: int | None = None,
    ) -> None:
        self.category = category
        self.skills = skills
        self.definitions = definitions
        self.exclusive_root = bool(category.get("exclusive_root", False))
        self.spent_points_limit = int(category.get("spent_points_limit", 2_147_483_647))
        self.points_total = int(category.get("starting_points", 0)) if points_total is None else points_total
        self.spent_points = 0
        self.unlocked: set[str] = set()

        self.normal_in: dict[str, set[str]] = {sid: set() for sid in skills}
        self.exclusive_in: dict[str, set[str]] = {sid: set() for sid in skills}
        normal = connections.get("normal", {})
        for u, v in normal.get("bidirectional", []):
            self.normal_in[u].add(v)
            self.normal_in[v].add(u)
        for u, v in normal.get("unidirectional", []):
            self.normal_in[v].add(u)
        excl = connections.get("exclusive", {})
        for u, v in excl.get("bidirectional", []):
            self.exclusive_in[u].add(v)
            self.exclusive_in[v].add(u)
        for u, v in excl.get("unidirectional", []):
            self.exclusive_in[v].add(u)

    @property
    def points_left(self) -> int:
        return min(self.points_total, self.spent_points_limit) - self.spent_points

    def can_afford(self, skill_id: str) -> bool:
        defn = self.definitions[self.skills[skill_id]["definition"]]
        cost = int(defn.get("cost", 1))
        req_points = int(defn.get("required_points", 0))
        req_spent = int(defn.get("required_spent_points", 0))
        return self.points_left >= max(req_points, cost) and self.spent_points >= req_spent

    def state(self, skill_id: str) -> str:
        if skill_id in self.unlocked:
            return "UNLOCKED"
        sk = self.skills[skill_id]
        defn = self.definitions[sk["definition"]]
        req_excl = int(defn.get("required_exclusions", 1))
        if sum(1 for n in self.exclusive_in[skill_id] if n in self.unlocked) >= req_excl:
            return "EXCLUDED"
        req_skills = int(defn.get("required_skills", 1))
        if not sk.get("root", False) and sum(1 for n in self.normal_in[skill_id] if n in self.unlocked) >= req_skills:
            return "AFFORDABLE" if self.can_afford(skill_id) else "AVAILABLE"
        if sk.get("root", False):
            if self.exclusive_root and any(self.skills[u].get("root", False) for u in self.unlocked):
                return "LOCKED"
            return "AFFORDABLE" if self.can_afford(skill_id) else "AVAILABLE"
        return "LOCKED"

    def unlock(self, skill_id: str) -> None:
        st = self.state(skill_id)
        if st != "AFFORDABLE":
            raise AssertionError(
                f"Cannot unlock '{skill_id}': state={st}, points_left={self.points_left}, "
                f"spent={self.spent_points}"
            )
        defn = self.definitions[self.skills[skill_id]["definition"]]
        self.unlocked.add(skill_id)
        self.spent_points += int(defn.get("cost", 1))


class _LoadedTreeMixin:
    """Shared cached loaders for generated disk JSONs."""

    config: dict[str, Any]
    category: dict[str, Any]
    skills: dict[str, dict[str, Any]]
    definitions: dict[str, dict[str, Any]]
    connections: dict[str, Any]
    experience: dict[str, Any]
    meta: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.config = _load_json_no_dups(PUFFISH_DIR / "config.json")
        cls.category = _load_json_no_dups(CLASSES_DIR / "category.json")
        cls.skills = _load_json_no_dups(CLASSES_DIR / "skills.json")
        cls.definitions = _load_json_no_dups(CLASSES_DIR / "definitions.json")
        cls.connections = _load_json_no_dups(CLASSES_DIR / "connections.json")
        cls.experience = _load_json_no_dups(CLASSES_DIR / "experience.json")
        cls.meta = _load_json_no_dups(CLASSES_DIR / "constellation_meta.json")


class TestGeneratorDeterminismAndFiles(unittest.TestCase):
    """Verify gen_classes.py --check --validate determinism & clean UTF-8 LF files."""

    def test_gen_classes_cli_check_validate_assets_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "gen_classes.py"), "--check", "--validate", "--check-assets"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"gen_classes.py --check --validate --check-assets failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("VALIDATE PASS", proc.stdout)
        self.assertIn("CHECK PASS", proc.stdout)

    def test_in_memory_generation_is_byte_deterministic(self) -> None:
        first = gen_classes.build_tree_payloads()
        second = gen_classes.build_tree_payloads()
        self.assertEqual(set(first.keys()), set(second.keys()))
        self.assertEqual(len(first), 7)
        for path in first:
            s1 = gen_classes.serialize_json(first[path])
            s2 = gen_classes.serialize_json(second[path])
            self.assertEqual(s1, s2, f"Non-deterministic output for {path.name}")
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {path.name}")
            self.assertEqual(raw.decode("utf-8").replace("\r\n", "\n"), s1, f"Disk mismatch for {path.name}")


class TestPuffishSchemasAndMeta(_LoadedTreeMixin, unittest.TestCase):
    """Verify strict Puffish Skills 0.19.2 (noUnused) JSON schemas and Wave 11 constellation_meta.json."""

    def test_config_json_schema(self) -> None:
        self.assertLessEqual(set(self.config.keys()), ALLOWED_CONFIG_KEYS)
        self.assertEqual(self.config.get("version"), 3)
        self.assertEqual(self.config.get("categories"), ["classes"])
        self.assertIs(self.config.get("show_warnings"), True)

    def test_category_json_schema(self) -> None:
        self.assertLessEqual(set(self.category.keys()), ALLOWED_CATEGORY_KEYS)
        self.assertIs(self.category.get("unlocked_by_default"), True)
        self.assertIs(self.category.get("exclusive_root"), False)
        self.assertIs(self.category.get("erase_on_death"), False)
        self.assertEqual(self.category.get("starting_points"), cd.STARTING_POINTS)
        self.assertEqual(self.category.get("spent_points_limit"), cd.SPENT_POINTS_LIMIT)
        for comp_key in ("title", "description"):
            comp = self.category.get(comp_key)
            self.assertIsInstance(comp, dict, f"category.{comp_key} must be a JSON text component")
            self.assertIn("translate", comp)
            self.assertTrue(comp.get("fallback", "").strip())
        icon = self.category.get("icon", {})
        self.assertEqual(icon.get("type"), "texture")
        self.assertEqual(icon.get("data", {}).get("texture"), f"{cd.SKILL_TEX_PREFIX}nexus_origin.png")
        colors = self.category.get("colors", {})
        for state_name, pair in colors.get("connections", {}).items():
            for field in ("fill", "stroke"):
                self.assertRegex(pair[field], HEX_COLOR_8_OR_6_RE, f"Bad category color {state_name}.{field}")
        for field in ("fill", "stroke"):
            self.assertRegex(colors["points"][field], HEX_COLOR_8_OR_6_RE)

    def test_skills_and_definitions_strict_no_unused_schema(self) -> None:
        self.assertEqual(len(self.skills), cd.CANONICAL_TOTAL_NODES)
        self.assertEqual(len(self.definitions), cd.CANONICAL_TOTAL_NODES)
        self.assertEqual(set(self.skills.keys()), set(self.definitions.keys()))

        roots = []
        for sid, sk in self.skills.items():
            unknown = set(sk.keys()) - cd.ALLOWED_SKILL_KEYS
            self.assertFalse(unknown, f"skills[{sid}] has forbidden Puffish keys: {unknown}")
            self.assertIsInstance(sk["x"], int)
            self.assertIsInstance(sk["y"], int)
            self.assertNotIsInstance(sk["x"], bool)
            self.assertNotIsInstance(sk["y"], bool)
            self.assertEqual(sk["definition"], sid)
            if sk.get("root") is True:
                roots.append(sid)
        self.assertEqual(roots, ["origin_nexus"], f"Expected single universal root origin_nexus, got {roots}")

        for did, defn in self.definitions.items():
            unknown = set(defn.keys()) - cd.ALLOWED_DEFINITION_KEYS
            self.assertFalse(unknown, f"definitions[{did}] violates Puffish noUnused: {unknown}")
            self.assertNotIn("color", defn, f"definitions[{did}] must NOT contain invalid key 'color'")
            for field in ("title", "description"):
                comp = defn.get(field)
                self.assertIsInstance(comp, dict, f"definitions[{did}].{field} must be translatable component")
                self.assertIn("translate", comp)
                self.assertNotIn("text", comp, f"definitions[{did}].{field} must not hardcode untranslated 'text'")
                self.assertTrue(str(comp.get("fallback", "")).strip())
            icon = defn.get("icon", {})
            self.assertEqual(icon.get("type"), "texture")
            self.assertTrue(str(icon.get("data", {}).get("texture", "")).startswith(cd.SKILL_TEX_PREFIX))
            frame = defn.get("frame", {})
            self.assertEqual(frame.get("type"), "texture")
            fdata = frame.get("data", {})
            for req_state in ("available", "unlocked", "locked", "affordable", "excluded"):
                self.assertIn(req_state, fdata, f"definitions[{did}].frame.data missing '{req_state}'")
                self.assertTrue(str(fdata[req_state]).startswith(cd.SKILL_TEX_PREFIX))

    def test_connections_and_experience_top_level_schema(self) -> None:
        self.assertLessEqual(set(self.connections.keys()), ALLOWED_CONNECTIONS_KEYS)
        for group_key in ("normal", "exclusive"):
            group = self.connections.get(group_key, {})
            self.assertLessEqual(set(group.keys()), ALLOWED_CONNECTION_DIR_KEYS)
        self.assertLessEqual(set(self.experience.keys()), ALLOWED_EXPERIENCE_KEYS)

    def test_constellation_meta_sidecar_integrity(self) -> None:
        self.assertEqual(self.meta.get("schema_version"), 1)
        self.assertEqual(self.meta.get("category_id"), cd.FULL_CATEGORY_ID)
        canvas = self.meta["canvas"]
        self.assertEqual(canvas["center"], [0, 0])
        xs = [s["x"] for s in self.skills.values()]
        ys = [s["y"] for s in self.skills.values()]
        self.assertEqual(
            canvas["bounds"],
            {"min_x": min(xs), "max_x": max(xs), "min_y": min(ys), "max_y": max(ys)},
        )
        self.assertEqual(set(self.meta["tiers"].keys()), set(cd.TIER_SPECS.keys()))
        self.assertEqual(len(self.meta["branches"]), 10)
        self.assertEqual(len(self.meta["bridges"]), 10)
        self.assertEqual(set(self.meta["nodes"].keys()), set(self.skills.keys()))
        self.assertEqual(len(self.meta["edges"]), len(self.connections["normal"]["bidirectional"]))

        branch_ids = [b["id"] for b in self.meta["branches"]]
        self.assertEqual(tuple(branch_ids), cd.BRANCH_ORDER)
        for b in self.meta["branches"]:
            self.assertRegex(b["accent_hex"], cd.HEX_COLOR_RE)
            self.assertRegex(b["nebula_hex"], cd.HEX_COLOR_RE)
            self.assertIn(b["entry_node_id"], self.skills)
            self.assertEqual(len(b["keystone_node_ids"]), 2)
            for kid in b["keystone_node_ids"]:
                self.assertIn(kid, self.skills)
            self.assertEqual(len(b["label_anchor"]), 2)

        for br in self.meta["bridges"]:
            self.assertIn(br["id"], self.skills)
            self.assertEqual((br["x"], br["y"]), (self.skills[br["id"]]["x"], self.skills[br["id"]]["y"]))
            self.assertIn(br["anchor_a_node_id"], self.skills)
            self.assertIn(br["anchor_b_node_id"], self.skills)
            self.assertRegex(br["accent_hex"], cd.HEX_COLOR_RE)

        valid_styles = {"nexus_ray", "constellation", "bridge_ring"}
        style_counts = collections.Counter(e["style"] for e in self.meta["edges"])
        self.assertEqual(set(style_counts.keys()), valid_styles)
        self.assertEqual(style_counts["nexus_ray"], 10)
        self.assertEqual(style_counts["bridge_ring"], 20)
        self.assertEqual(style_counts["constellation"], 168)
        for edge in self.meta["edges"]:
            self.assertIn(edge["from"], self.skills)
            self.assertIn(edge["to"], self.skills)
            self.assertRegex(edge["color_from"], cd.HEX_COLOR_RE)
            self.assertRegex(edge["color_to"], cd.HEX_COLOR_RE)


class TestTopologyAndZeroLockout(_LoadedTreeMixin, unittest.TestCase):
    """Verify 100% BFS reachability, DAG acyclicity, zero exclusive lockouts & 10-branch simultaneous unlock."""

    def test_bfs_reachability_zero_orphans_and_dag_acyclicity(self) -> None:
        raw_edges = self.connections["normal"]["bidirectional"]
        self.assertEqual(len(raw_edges), cd.CANONICAL_TOTAL_EDGES)
        self.assertEqual(len(self.connections["normal"].get("unidirectional", [])), 0)

        adj_dir: dict[str, list[str]] = {sid: [] for sid in self.skills}
        indeg: dict[str, int] = {sid: 0 for sid in self.skills}
        seen_undir: set[frozenset[str]] = set()

        for u, v in raw_edges:
            self.assertIn(u, self.skills, f"Broken edge source: {u}")
            self.assertIn(v, self.skills, f"Broken edge target: {v}")
            self.assertNotEqual(u, v, f"Self-loop on {u}")
            ukey = frozenset((u, v))
            self.assertNotIn(ukey, seen_undir, f"Duplicate edge [{u}, {v}]")
            seen_undir.add(ukey)
            adj_dir[u].append(v)
            indeg[v] += 1

        # Independent Kahn topological sort (directed DAG check)
        q = collections.deque(n for n, d in indeg.items() if d == 0)
        topo = []
        while q:
            cur = q.popleft()
            topo.append(cur)
            for nxt in adj_dir[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    q.append(nxt)
        self.assertEqual(len(topo), len(self.skills), "Directed cycle detected in normal edges")

        # Independent directed BFS from origin_nexus
        visited = {"origin_nexus"}
        dq = collections.deque(["origin_nexus"])
        while dq:
            cur = dq.popleft()
            for nxt in adj_dir[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    dq.append(nxt)
        self.assertEqual(visited, set(self.skills.keys()), f"Orphan nodes: {set(self.skills) - visited}")

        # Tier-filtered reachability: all minors reachable through minors; all notables without keystones/bridges
        nodes_meta = self.meta["nodes"]

        def bfs_tiers(allowed: set[str]) -> set[str]:
            vis = {"origin_nexus"}
            queue = collections.deque(["origin_nexus"])
            while queue:
                c = queue.popleft()
                for nxt in adj_dir[c]:
                    if nxt not in vis and nodes_meta[nxt]["tier"] in allowed:
                        vis.add(nxt)
                        queue.append(nxt)
            return vis

        minors = {n for n, m in nodes_meta.items() if m["tier"] == "minor"}
        notables = {n for n, m in nodes_meta.items() if m["tier"] == "notable"}
        self.assertTrue(minors.issubset(bfs_tiers({"nexus", "minor"})))
        self.assertTrue(notables.issubset(bfs_tiers({"nexus", "minor", "notable"})))

    def test_non_iss_fallback_reachability(self) -> None:
        """If irons_spellbooks is absent, every remaining non-ISS node stays reachable from origin_nexus."""
        active = {
            sid
            for sid, defn in self.definitions.items()
            if cd.ISS_MOD_ID not in defn.get("required_mods", [])
        }
        adj: dict[str, set[str]] = {sid: set() for sid in active}
        for u, v in self.connections["normal"]["bidirectional"]:
            if u in active and v in active:
                adj[u].add(v)
                adj[v].add(u)
        visited = {"origin_nexus"}
        dq = collections.deque(["origin_nexus"])
        while dq:
            cur = dq.popleft()
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    dq.append(nxt)
        self.assertEqual(
            visited,
            active,
            f"Orphaned non-ISS nodes when irons_spellbooks absent: {sorted(active - visited)}",
        )

    def test_zero_root_lockout_and_zero_exclusive_edges(self) -> None:
        self.assertIs(self.category.get("exclusive_root"), False)
        excl = self.connections.get("exclusive", {})
        self.assertEqual(len(excl.get("bidirectional", [])), 0, "Zero exclusive bidirectional edges allowed")
        self.assertEqual(len(excl.get("unidirectional", [])), 0, "Zero exclusive unidirectional edges allowed")

    def test_simultaneous_unlock_all_10_branches_in_one_simulation(self) -> None:
        """Faithfully simulate Puffish unlock state machine: unlock origin_nexus + ALL 10 branches at once."""
        # Phase 1: Minute-0 spawn experience (starting_points = 2)
        sim = PuffishUnlockSimulator(self.category, self.skills, self.definitions, self.connections)
        self.assertEqual(sim.state("origin_nexus"), "AFFORDABLE")
        for sid in self.skills:
            if sid != "origin_nexus":
                self.assertEqual(sim.state(sid), "LOCKED")

        # Unlock free origin_nexus -> all 10 branch entries light up AFFORDABLE simultaneously!
        sim.unlock("origin_nexus")
        self.assertEqual(sim.spent_points, 0)
        self.assertEqual(sim.points_left, 2)
        entries = [b["entry_node_id"] for b in self.meta["branches"]]
        for entry in entries:
            self.assertEqual(sim.state(entry), "AFFORDABLE", f"Branch entry {entry} did not open after origin_nexus")

        # Spend 2 starting points into 2 different branches (combat + industry) immediately!
        sim.unlock(entries[0])  # engineer
        sim.unlock(entries[9])  # vanguard
        self.assertEqual(sim.spent_points, 2)
        self.assertEqual(sim.points_left, 0)
        # Remaining 8 branch entries MUST remain AVAILABLE (never LOCKED or EXCLUDED!)
        for entry in entries[1:9]:
            self.assertEqual(sim.state(entry), "AVAILABLE", f"Branch entry {entry} locked out after picking 2 branches!")

        # Phase 2: Grant 10 total points and unlock ALL 10 branch entries simultaneously!
        sim.points_total = 10
        for entry in entries[1:9]:
            self.assertEqual(sim.state(entry), "AFFORDABLE")
            sim.unlock(entry)
        self.assertEqual(len(sim.unlocked), 11)
        self.assertEqual(sim.spent_points, 10)
        branches_unlocked = {self.meta["nodes"][n]["branch"] for n in sim.unlocked if n != "origin_nexus"}
        self.assertEqual(len(branches_unlocked), 10, "Player must be able to unlock all 10 branches simultaneously")
        for sid in self.skills:
            self.assertNotEqual(sim.state(sid), "EXCLUDED")

    def test_110pt_multi_branch_hybrid_and_bridge_crossing_simulation(self) -> None:
        """Simulate full 110-pt builds unlocking multiple branches + crossing outer-ring bridges."""
        sim = PuffishUnlockSimulator(
            self.category,
            self.skills,
            self.definitions,
            self.connections,
            points_total=cd.SPENT_POINTS_LIMIT,
        )
        sim.unlock("origin_nexus")

        # Unlock ALL 10 branch entries (10 pts), then push deep into 3 full branches (vanguard, engineer, miner)
        # plus outer star-ring bridges crossing between adjacent branches!
        entries = [b["entry_node_id"] for b in self.meta["branches"]]
        for entry in entries:
            sim.unlock(entry)

        # Build a deterministic breadth-first unlock of vanguard, engineer, miner + their bridges
        target_branches = {"vanguard", "engineer", "miner"}
        target_bridges = {"bridge_vanguard_engineer", "bridge_engineer_miner", "bridge_sentinel_vanguard", "bridge_miner_explorer"}
        target_nodes = {
            nid
            for nid, m in self.meta["nodes"].items()
            if m["branch"] in target_branches or nid in target_bridges
        }
        progressed = True
        while progressed:
            progressed = False
            for nid in sorted(target_nodes):
                if nid not in sim.unlocked and sim.state(nid) == "AFFORDABLE":
                    sim.unlock(nid)
                    progressed = True

        # Every single node in Vanguard + Engineer + Miner + 4 bridges MUST be unlocked (100% no lockout!)
        self.assertTrue(
            target_nodes.issubset(sim.unlocked),
            f"Failed to unlock multi-branch hybrid build: missing {sorted(target_nodes - sim.unlocked)}",
        )
        # Verify bridge crossing works bidirectionally in BOTH directions:
        # 1) vanguard.S09 -> bridge_sentinel_vanguard -> sentinel.S10 (crossing CCW into sentinel!)
        # 2) miner.S10 -> bridge_miner_explorer -> explorer.S09 (crossing CW into explorer!)
        sentinel_s10 = next(
            nid for nid, m in self.meta["nodes"].items() if m["branch"] == "sentinel" and m["slot"] == "S10"
        )
        explorer_s09 = next(
            nid for nid, m in self.meta["nodes"].items() if m["branch"] == "explorer" and m["slot"] == "S09"
        )
        self.assertEqual(
            sim.state(sentinel_s10),
            "AFFORDABLE",
            "Bridge crossing CCW into adjacent branch sentinel.S10 must work bidirectionally!",
        )
        self.assertEqual(
            sim.state(explorer_s09),
            "AFFORDABLE",
            "Bridge crossing CW into adjacent branch explorer.S09 must work bidirectionally!",
        )
        sim.unlock(sentinel_s10)
        sim.unlock(explorer_s09)
        self.assertLessEqual(sim.spent_points, cd.SPENT_POINTS_LIMIT)
        # All 10 branches represented simultaneously in one valid 110-pt build!
        active_branches = {self.meta["nodes"][n]["branch"] for n in sim.unlocked if self.meta["nodes"][n]["branch"] in cd.BRANCH_ORDER}
        self.assertEqual(len(active_branches), 10)


class TestGeometryAndSpacing(_LoadedTreeMixin, unittest.TestCase):
    """Verify minimum node spacing, frame clear sky, zero crossings, and zero node-to-edge clips."""

    def test_minimum_spacing_and_frame_clear_sky(self) -> None:
        nids = list(self.skills.keys())
        nodes_meta = self.meta["nodes"]
        min_norm = float("inf")
        min_key = float("inf")
        min_sky = float("inf")

        for i in range(len(nids)):
            n1 = nids[i]
            x1, y1 = self.skills[n1]["x"], self.skills[n1]["y"]
            t1, s1 = nodes_meta[n1]["tier"], self.definitions[n1]["size"]
            for j in range(i + 1, len(nids)):
                n2 = nids[j]
                x2, y2 = self.skills[n2]["x"], self.skills[n2]["y"]
                t2, s2 = nodes_meta[n2]["tier"], self.definitions[n2]["size"]
                d = math.hypot(x1 - x2, y1 - y2)
                sky = d - 13.0 * s1 - 13.0 * s2
                min_norm = min(min_norm, d)
                min_sky = min(min_sky, sky)
                self.assertGreaterEqual(
                    d,
                    cd.MIN_NORMAL_SPACING_PX - EPS,
                    f"Node overlap / tight spacing: {n1} <-> {n2} = {d:.2f}px < {cd.MIN_NORMAL_SPACING_PX}px",
                )
                if "keystone" in (t1, t2) or "nexus" in (t1, t2):
                    min_key = min(min_key, d)
                    self.assertGreaterEqual(
                        d,
                        cd.MIN_KEYSTONE_SPACING_PX - EPS,
                        f"Keystone/Nexus tight spacing: {n1} <-> {n2} = {d:.2f}px < {cd.MIN_KEYSTONE_SPACING_PX}px",
                    )
                self.assertGreater(
                    sky,
                    cd.MIN_CLEAR_SKY_PX,
                    f"Rendered frames too close: {n1} <-> {n2} clear_sky={sky:.2f}px",
                )

        self.assertGreaterEqual(min_norm, 46.0)
        self.assertGreaterEqual(min_key, 60.0)
        self.assertGreater(min_sky, 12.0)

    def test_zero_edge_crossings_and_zero_node_edge_clips(self) -> None:
        edges = self.connections["normal"]["bidirectional"]
        nids = list(self.skills.keys())

        for i in range(len(edges)):
            u1, v1 = edges[i]
            p1 = (float(self.skills[u1]["x"]), float(self.skills[u1]["y"]))
            p2 = (float(self.skills[v1]["x"]), float(self.skills[v1]["y"]))
            for j in range(i + 1, len(edges)):
                u2, v2 = edges[j]
                if u1 in (u2, v2) or v1 in (u2, v2):
                    continue
                p3 = (float(self.skills[u2]["x"]), float(self.skills[u2]["y"]))
                p4 = (float(self.skills[v2]["x"]), float(self.skills[v2]["y"]))
                self.assertFalse(
                    _segments_intersect(p1, p2, p3, p4),
                    f"Edge crossing: ({u1}, {v1}) crosses ({u2}, {v2})",
                )

        for u, v in edges:
            ax, ay = float(self.skills[u]["x"]), float(self.skills[u]["y"])
            bx, by = float(self.skills[v]["x"]), float(self.skills[v]["y"])
            for nid in nids:
                if nid in (u, v):
                    continue
                px, py = float(self.skills[nid]["x"]), float(self.skills[nid]["y"])
                dist = _point_to_segment_dist(px, py, ax, ay, bx, by)
                min_req = 13.0 * self.definitions[nid]["size"] + 8.0
                self.assertGreater(
                    dist,
                    min_req,
                    f"Edge ({u}, {v}) clips unrelated node {nid}: {dist:.2f}px <= {min_req:.2f}px",
                )


class TestAttributesAndCaps(_LoadedTreeMixin, unittest.TestCase):
    """Verify real MC 26.4 / puffish_attributes / _work_mods attribute IDs, AttributeFix caps & anti-godmode caps."""

    def _collect_attribute_totals(self) -> tuple[dict[str, float], dict[str, set[str]], dict[str, list[str]]]:
        totals: dict[str, float] = collections.defaultdict(float)
        ops: dict[str, set[str]] = collections.defaultdict(set)
        sources: dict[str, list[str]] = collections.defaultdict(list)
        for did, defn in self.definitions.items():
            for rew in defn.get("rewards", []):
                if rew.get("type") == "puffish_skills:attribute":
                    rdata = rew["data"]
                    aid = rdata["attribute"]
                    totals[aid] += float(rdata["value"])
                    ops[aid].add(rdata["operation"])
                    sources[aid].append(did)
        return totals, ops, sources

    def test_all_reward_attributes_are_canonical_mc_26_4_player_attached(self) -> None:
        for did, defn in self.definitions.items():
            req_mods = set(defn.get("required_mods", []))
            for rew in defn.get("rewards", []):
                rtype = rew.get("type")
                self.assertIn(rtype, ("puffish_skills:attribute", "puffish_skills:tag"))
                if rtype != "puffish_skills:attribute":
                    continue
                rdata = rew["data"]
                aid = rdata["attribute"]
                op = rdata["operation"]
                val = float(rdata["value"])

                # Ban legacy 1.21.1 prefixed vanilla IDs
                self.assertNotIn("generic.", aid, f"{did}: legacy 1.21.1 prefix in {aid}")
                self.assertNotIn("player.", aid, f"{did}: legacy 1.21.1 prefix in {aid}")
                self.assertNotIn("zombie.", aid, f"{did}: legacy 1.21.1 prefix in {aid}")

                # Ban non-player vanilla attributes
                self.assertNotIn(aid, cd.FORBIDDEN_VANILLA_ATTRIBUTES, f"{did}: non-player attribute {aid}")
                # Must be in verified MC 26.4 player-attached registry
                self.assertIn(aid, cd.VALID_PLAYER_ATTRIBUTES, f"{did}: unverified/invalid attribute {aid}")
                self.assertIn(op, cd.VALID_ATTRIBUTE_OPERATIONS, f"{did}: invalid op {op}")

                # ISS mod-gating invariant
                if aid.startswith(f"{cd.ISS_MOD_ID}:"):
                    self.assertIn(cd.ISS_MOD_ID, req_mods, f"{did}: uses {aid} without required_mods=['irons_spellbooks']")

                # Operation & sign invariants (fixes old life_steal addition bug)
                if aid in cd.MULTIPLY_BASE_REQUIRED_ATTRIBUTES:
                    self.assertEqual(op, "multiply_base", f"{did}: {aid} MUST use multiply_base")
                if aid in cd.NEGATIVE_VALUE_REQUIRED_ATTRIBUTES:
                    self.assertLess(val, 0.0, f"{did}: {aid} MUST be negative")

    def test_live_work_mods_jar_attribute_registry_cross_check(self) -> None:
        """When _work_mods is available, dynamically verify puffish_attributes & irons_spellbooks IDs against the JARs."""
        work_mods = _discover_work_mods_dir()
        if work_mods is None:
            self.skipTest("_work_mods directory not present in this environment")

        jar_attrs: dict[str, set[str]] = {}
        jar_specs = (
            ("puffish_attributes", work_mods / "Puffish-Suite-26.4.jar", "assets/puffish_attributes/lang/en_us.json"),
            ("irons_spellbooks", work_mods / "IronsSpellbooks-Suite-26.4.jar", "assets/irons_spellbooks/lang/en_us.json"),
        )
        for ns, jar_path, lang_entry in jar_specs:
            self.assertTrue(jar_path.is_file(), f"Missing expected mod jar in _work_mods: {jar_path.name}")
            with zipfile.ZipFile(jar_path) as zf:
                lang = json.loads(zf.read(lang_entry).decode("utf-8"))
            prefix = f"attribute.{ns}."
            found = {
                f"{ns}:{k[len(prefix):]}"
                for k in lang
                if k.startswith(prefix) and not k.endswith(".desc")
            }
            self.assertGreater(len(found), 0, f"No attributes discovered in {jar_path.name}")
            jar_attrs[ns] = found

        totals, _, _ = self._collect_attribute_totals()
        for aid in sorted(totals):
            ns = aid.split(":", 1)[0]
            if ns in jar_attrs:
                self.assertIn(aid, jar_attrs[ns], f"Attribute '{aid}' not found in live _work_mods JAR for '{ns}'!")

    def test_attributefix_cap_compliance(self) -> None:
        """Cross-check every used attribute against config/attributefix/ min/max ceilings."""
        self.assertTrue(ATTRFIX_DIR.is_dir(), "Missing config/attributefix/ directory")
        totals, ops, _ = self._collect_attribute_totals()
        checked = 0

        for aid, total in sorted(totals.items()):
            ns, name = aid.split(":", 1)
            ns_dir = ATTRFIX_DIR / ns
            if not ns_dir.is_dir():
                continue
            candidates = [ns_dir / f"{name}.json"]
            if ns == "minecraft":
                candidates.extend([
                    ns_dir / f"generic.{name}.json",
                    ns_dir / f"player.{name}.json",
                ])
            af_path = next((p for p in candidates if p.is_file()), None)
            if af_path is None:
                continue

            af = _load_json(af_path)
            af_min = float(af["min"]["value"])
            af_max = float(af["max"]["value"])
            base = VANILLA_PLAYER_BASES.get(aid, 0.0)

            self.assertEqual(len(ops[aid]), 1, f"Mixed operations on {aid}: {ops[aid]}")
            op = next(iter(ops[aid]))
            if op == "addition":
                effective = base + total
            elif op == "multiply_base":
                effective = base * (1.0 + total)
            else:
                effective = base * (1.0 + total)

            self.assertGreaterEqual(
                effective,
                af_min - EPS,
                f"AttributeFix min violation on {aid}: effective={effective:.4f} < min={af_min}",
            )
            self.assertLessEqual(
                effective,
                af_max + EPS,
                f"AttributeFix max violation on {aid}: effective={effective:.4f} > max={af_max}",
            )
            checked += 1

        # Expect at least 25 used attributes cross-checked against config/attributefix/
        self.assertGreaterEqual(checked, 25, f"Expected >= 25 AttributeFix checks, only matched {checked}")

    def test_global_and_composite_anti_godmode_caps(self) -> None:
        totals, ops, _ = self._collect_attribute_totals()

        for aid, total in sorted(totals.items()):
            self.assertIn(aid, cd.GLOBAL_ATTRIBUTE_CAPS, f"Uncapped attribute used in tree: {aid}")
            exp_op, limit, is_neg_floor = cd.GLOBAL_ATTRIBUTE_CAPS[aid]
            self.assertEqual(ops[aid], {exp_op}, f"{aid}: expected op {exp_op}, got {ops[aid]}")
            if is_neg_floor:
                self.assertGreaterEqual(total, limit - EPS, f"Floor breach on {aid}: {total:.4f} < {limit}")
            else:
                self.assertLessEqual(total, limit + EPS, f"Cap breach on {aid}: {total:.4f} > {limit}")

        # 7 Composite Stacking Invariants
        base_res = totals["puffish_attributes:resistance"]
        for kind in ("melee_resistance", "ranged_resistance", "magic_resistance"):
            self.assertLessEqual(base_res + totals[f"puffish_attributes:{kind}"], 0.32 + EPS)

        max_weapon = max(
            totals["puffish_attributes:sword_damage"],
            totals["puffish_attributes:axe_damage"],
            totals["puffish_attributes:mace_damage"],
            totals["puffish_attributes:trident_damage"],
        )
        self.assertLessEqual(totals["puffish_attributes:melee_damage"] + max_weapon, 0.50 + EPS)
        self.assertLessEqual(
            totals["puffish_attributes:magic_damage"] + totals["irons_spellbooks:spell_power"],
            0.50 + EPS,
        )
        self.assertLessEqual(
            totals["minecraft:movement_speed"] + totals["puffish_attributes:sprinting_speed"],
            0.32 + EPS,
        )
        max_tool = max(
            totals["puffish_attributes:pickaxe_speed"],
            totals["puffish_attributes:axe_speed"],
            totals["puffish_attributes:shovel_speed"],
        )
        mining_comp = (
            totals["puffish_attributes:mining_speed"]
            + totals["puffish_attributes:breaking_speed"]
            + totals["minecraft:block_break_speed"]
            + max_tool
        )
        self.assertLessEqual(mining_comp, 0.75 + EPS)
        self.assertFalse(totals["minecraft:jump_strength"] > EPS and totals["puffish_attributes:jump"] > EPS)
        self.assertLessEqual(totals["minecraft:jump_strength"] + totals["puffish_attributes:jump"], 0.18 + EPS)
        self.assertGreaterEqual(totals["minecraft:fall_damage_multiplier"], -EPS)


class TestPointAndXpEconomy(_LoadedTreeMixin, unittest.TestCase):
    """Verify monotonic XP curve, Age 1-2 agency, quest point alignment, multi-branch mastery & anti-exploit."""

    def test_point_inflow_and_age_quest_alignment(self) -> None:
        starting = self.category["starting_points"]
        spent_limit = self.category["spent_points_limit"]
        level_limit = self.experience["level_limit"]
        self.assertEqual(starting, 2)
        self.assertEqual(level_limit, 76)
        self.assertEqual(spent_limit, 110)

        # Verify scripts/gen_quests.py still awards 2 pts * 16 ages to puffish_skills:classes
        gen_quests_text = (SCRIPTS_DIR / "gen_quests.py").read_text(encoding="utf-8")
        self.assertIn("puffish_skills points add @s puffish_skills:classes 2", gen_quests_text)
        self.assertEqual(starting + cd.AGE_QUEST_POINTS + level_limit, spent_limit)

    def test_xp_curve_monotonicity_and_age_milestones(self) -> None:
        expr = self.experience["experience_per_level"]["data"]["expression"]
        self.assertEqual(expr, cd.XP_EXPRESSION)
        self.assertIs(self.experience["reset_on_death"], False)

        # Independently evaluate expression using math.floor to match Java DefaultParser bit-for-bit
        costs = [min(45 + lv * 11 + math.floor((lv * lv) / 8), 1200) for lv in range(cd.XP_LEVEL_LIMIT)]
        for i in range(len(costs) - 1):
            self.assertLessEqual(costs[i], costs[i + 1], f"XP curve dropped at level {i}->{i+1}")
        self.assertEqual(costs[0], 45)
        self.assertEqual(costs[62], 1200)
        self.assertEqual(costs[-1], 1200)
        self.assertEqual(sum(costs), cd.EXPECTED_CUMULATIVE_XP)

        # Early Age 1-2 agency checks:
        # Age 1: 4 XP levels (247 XP) + 2 start + 2 quest = 8 pts -> unlocks Tier-2 Notables (gate 6)!
        self.assertEqual(sum(costs[:4]), 247)
        age1_pts = 2 + 2 + 4
        self.assertGreaterEqual(age1_pts, cd.TIER_SPECS["notable"].required_spent_points)

        # Age 2: 9 XP levels (825 XP) + 2 start + 4 quests = 15 pts -> unlocks Cross-Branch Bridges (gate 10)!
        self.assertEqual(sum(costs[:9]), 825)
        age2_pts = 2 + 4 + 9
        self.assertGreaterEqual(age2_pts, cd.TIER_SPECS["bridge"].required_spent_points)

        # Age 3: 14 XP levels (1,731 XP) + 2 start + 6 quests = 22 pts -> unlocks Keystones (gate 16)!
        self.assertEqual(sum(costs[:14]), 1731)
        age3_pts = 2 + 6 + 14
        self.assertGreaterEqual(age3_pts, cd.TIER_SPECS["keystone"].required_spent_points)

    def test_tree_cost_tiers_and_multi_branch_mastery_ratio(self) -> None:
        branch_costs: dict[str, int] = collections.defaultdict(int)
        total_cost = 0
        tier_counts: dict[str, int] = collections.Counter()

        for nid, defn in self.definitions.items():
            meta_n = self.meta["nodes"][nid]
            tier = meta_n["tier"]
            tspec = cd.TIER_SPECS[tier]
            self.assertEqual(defn["cost"], tspec.cost, f"{nid}: cost mismatch")
            self.assertEqual(defn["required_spent_points"], tspec.required_spent_points, f"{nid}: spent gate mismatch")
            self.assertAlmostEqual(defn["size"], tspec.size, places=4)
            if tier != "nexus":
                self.assertEqual(defn["required_skills"], tspec.required_skills)
            tier_counts[tier] += 1
            total_cost += defn["cost"]
            if meta_n["branch"] in cd.BRANCH_ORDER:
                branch_costs[meta_n["branch"]] += defn["cost"]

        self.assertEqual(tier_counts, {"nexus": 1, "minor": 80, "notable": 40, "bridge": 10, "keystone": 20})
        for bid in cd.BRANCH_ORDER:
            self.assertEqual(branch_costs[bid], cd.CANONICAL_BRANCH_COST)
        self.assertEqual(total_cost, cd.CANONICAL_TREE_COST)

        # 110 pts spans 45%..52% of full tree (47.8%) -> supports 4-5 full branches or deep hybrids
        coverage = cd.SPENT_POINTS_LIMIT / total_cost
        self.assertGreaterEqual(coverage, 0.45)
        self.assertLessEqual(coverage, 0.52)

    def test_xp_sources_valid_and_anti_exploit(self) -> None:
        sources = self.experience["sources"]
        self.assertEqual(len(sources), 13)
        saw_kill = False
        saw_ore = False
        for idx, src in enumerate(sources):
            stype = src["type"]
            sdata = src["data"]
            self.assertIn(stype, cd.VALID_PUFFISH_EXPERIENCE_SOURCES, f"Invalid Puffish source[{idx}]: {stype}")
            self.assertNotIn(stype, cd.FORBIDDEN_EXPERIENCE_SOURCES, f"Forbidden exploit source[{idx}]: {stype}")
            if stype == "puffish_skills:criterion":
                trig = sdata["criterion"]["trigger"]
                self.assertNotIn(trig, cd.FORBIDDEN_CRITERION_TRIGGERS)
            if stype == "puffish_skills:kill_entity":
                af = sdata.get("anti_farming_per_chunk", {})
                self.assertLessEqual(af.get("limit_per_chunk", 999), 25)
                self.assertGreaterEqual(af.get("reset_after_seconds", 0), 180)
                self.assertIn("max_health >= 12", sdata.get("experience", ""))
                saw_kill = True
            if stype == "puffish_skills:mine_block":
                blob = json.dumps(sdata)
                if "#c:ores" in blob:
                    self.assertIn("minecraft:silk_touch", blob)
                    self.assertIn("minecraft:ancient_debris", blob)
                    saw_ore = True
        self.assertTrue(saw_kill)
        self.assertTrue(saw_ore)


class TestLocalizationParity(_LoadedTreeMixin, unittest.TestCase):
    """Verify 100% EN <-> IT key parity, placeholder parity, UTF-8 no BOM, and complete tree coverage."""

    def test_en_it_exact_parity_utf8_no_bom_and_placeholders(self) -> None:
        en_path = LANG_DIR / "en_us.json"
        it_path = LANG_DIR / "it_it.json"
        for p in (en_path, it_path):
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM in {p.name}")
            self.assertNotIn(b"\r\n", raw, f"CRLF line endings in {p.name}")

        en = _load_json_no_dups(en_path)
        it = _load_json_no_dups(it_path)

        missing_in_it = sorted(set(en) - set(it))
        missing_in_en = sorted(set(it) - set(en))
        self.assertEqual(missing_in_it, [], f"Keys missing from it_it.json: {missing_in_it[:10]}")
        self.assertEqual(missing_in_en, [], f"Keys missing from en_us.json: {missing_in_en[:10]}")

        for key in sorted(en):
            ev, iv = en[key], it[key]
            self.assertIsInstance(ev, str, f"en_us[{key}] is not a string")
            self.assertIsInstance(iv, str, f"it_it[{key}] is not a string")
            self.assertTrue(ev.strip(), f"Empty string in en_us.json for key '{key}'")
            self.assertTrue(iv.strip(), f"Empty string in it_it.json for key '{key}'")
            self.assertEqual(
                _extract_placeholders(ev),
                _extract_placeholders(iv),
                f"Placeholder mismatch for '{key}': EN={ev!r} vs IT={iv!r}",
            )

    def test_every_emitted_tree_and_wave11_ui_key_exists_in_both_locales(self) -> None:
        en = _load_json_no_dups(LANG_DIR / "en_us.json")
        it = _load_json_no_dups(LANG_DIR / "it_it.json")

        required_keys: set[str] = {
            self.category["title"]["translate"],
            self.category["description"]["translate"],
        }
        for defn in self.definitions.values():
            required_keys.add(defn["title"]["translate"])
            required_keys.add(defn["description"]["translate"])
        for b in self.meta["branches"]:
            required_keys.add(b["title_key"])
            required_keys.add(b["short_key"])
            required_keys.add(b["tagline_key"])
        required_keys.update(REQUIRED_SKILLS_UI_KEYS)

        for key in sorted(required_keys):
            self.assertIn(key, en, f"Missing required key in en_us.json: {key}")
            self.assertIn(key, it, f"Missing required key in it_it.json: {key}")


class TestIconAssetsPngIntegrity(_LoadedTreeMixin, unittest.TestCase):
    """Verify 100% icon & frame existence on disk, valid 8-bit RGBA PNG structure, non-empty alpha & < 1 MiB."""

    def _collect_all_referenced_textures(self) -> set[str]:
        refs: set[str] = {self.category["icon"]["data"]["texture"]}
        for defn in self.definitions.values():
            refs.add(defn["icon"]["data"]["texture"])
            refs.update(defn["frame"]["data"].values())
        for b in self.meta["branches"]:
            refs.add(b["emblem_icon"])
        for br in self.meta["bridges"]:
            refs.add(br["icon"])
        for n in self.meta["nodes"].values():
            refs.add(n["icon"])
        for t in self.meta["tiers"].values():
            refs.add(t["frame_tint"])
        return refs

    def test_every_referenced_icon_exists_and_is_valid_rgba_png(self) -> None:
        refs = self._collect_all_referenced_textures()
        self.assertEqual(len(refs), 96, f"Expected 96 unique skill textures, got {len(refs)}")

        expected_files: set[str] = set()
        for tex_id in sorted(refs):
            self.assertTrue(tex_id.startswith(cd.SKILL_TEX_PREFIX), f"Unexpected texture namespace: {tex_id}")
            fname = tex_id[len(cd.SKILL_TEX_PREFIX):]
            expected_files.add(fname)
            fpath = SKILLS_TEX_DIR / fname
            self.assertTrue(fpath.is_file(), f"Missing icon PNG on disk: {fpath.relative_to(ROOT).as_posix()}")

            w, h, visible = _parse_and_verify_rgba_png(fpath)
            if fname.startswith("frame_"):
                self.assertEqual((w, h), (48, 48), f"{fname}: expected 48x48 frame PNG, got {w}x{h}")
            else:
                self.assertEqual((w, h), (32, 32), f"{fname}: expected 32x32 icon PNG, got {w}x{h}")
            self.assertGreater(visible, 20, f"{fname}: icon appears nearly empty ({visible} non-transparent px)")

        # Exact bijection: zero orphan unused PNGs in kubejs/assets/oalgocraft/textures/gui/skills/
        actual_files = {p.name for p in SKILLS_TEX_DIR.glob("*.png")}
        self.assertEqual(actual_files, expected_files, "Mismatch between disk PNGs and referenced tree textures")

        total_bytes = sum(p.stat().st_size for p in SKILLS_TEX_DIR.glob("*.png"))
        self.assertLess(total_bytes, 1024 * 1024, f"Skills texture dir exceeds 1 MiB ({total_bytes} bytes)")

    def test_gen_skill_icons_verify_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "gen_skill_icons.py"), "--verify", "--no-write"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"gen_skill_icons.py --verify --no-write failed:\n{proc.stdout}\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
