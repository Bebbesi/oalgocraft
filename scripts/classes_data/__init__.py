"""Shared schema, geometry, economy, and validation contract for OalgoCraft's 10-Branch Constellation Skill Tree.

Owned by w10-gen-refactor. Imported by:
  - scripts/classes_data/combat_branches.py   (w10-branch-combat: 5 West Combat/Magic/Defense branches)
  - scripts/classes_data/industry_branches.py (w10-branch-ind:    5 East Industry/Craft/Discovery branches)
  - scripts/gen_classes.py                    (generator + --check + --validate)
  - scripts/test_puffish_tree.py              (unit test suite)

Author contract for combat_branches.py and industry_branches.py:
  - Export COMBAT_BRANCHES: dict[str, list[SkillNodeSpec]] (keys: vanguard, sentinel, alchemist, ranger, arcanist)
  - Export INDUSTRY_BRANCHES: dict[str, list[SkillNodeSpec]] (keys: engineer, miner, explorer, artisan, scholar)
  - Each branch maps to exactly 14 SkillNodeSpec entries covering slots "S01".."S14":
      * S01..S08 -> tier "minor"    (id: <branch>_t1_<slug>, cost 1, spent gate 0,  size 1.00; S01 uses branch_<id>.png)
      * S09..S12 -> tier "notable"  (id: <branch>_t2_<slug>, cost 2, spent gate 6,  size 1.18; S09=CCW bridge, S10=CW bridge)
      * S13..S14 -> tier "keystone" (id: <branch>_t3_<slug>, cost 3, spent gate 16, size 1.35)
  - Use attr_reward(...) and tag_reward(...) helpers for rewards, and skill_icon(...) for icons.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Namespaces, Regexes, and Puffish Skills 0.19.2 Strict Schema Constants
# ---------------------------------------------------------------------------

CATEGORY_ID = "classes"
FULL_CATEGORY_ID = "puffish_skills:classes"
CATEGORY_NS = "oalgocraft.class"
SKILL_NS = "oalgocraft.skill"
SKILL_TEX_PREFIX = "oalgocraft:textures/gui/skills/"
ISS_MOD_ID = "irons_spellbooks"

# Puffish 0.19.2 enforces strict noUnused key validation on every JSON object.
ALLOWED_DEFINITION_KEYS: frozenset[str] = frozenset({
    "title",
    "description",
    "extra_description",
    "icon",
    "frame",
    "size",
    "rewards",
    "cost",
    "required_skills",
    "required_points",
    "required_spent_points",
    "required_exclusions",
    "required_mods",
    "metadata",
})
ALLOWED_SKILL_KEYS: frozenset[str] = frozenset({"x", "y", "definition", "root"})

VALID_ATTRIBUTE_OPERATIONS: frozenset[str] = frozenset({
    "addition",
    "add",
    "add_value",
    "multiply_base",
    "add_multiplied_base",
    "multiply_total",
    "add_multiplied_total",
})

VALID_PUFFISH_EXPERIENCE_SOURCES: frozenset[str] = frozenset({
    "puffish_skills:kill_entity",
    "puffish_skills:shared_kill_entity",
    "puffish_skills:deal_damage",
    "puffish_skills:take_damage",
    "puffish_skills:heal",
    "puffish_skills:mine_block",
    "puffish_skills:break_block",
    "puffish_skills:craft_item",
    "puffish_skills:smelt_item",
    "puffish_skills:enchant_item",
    "puffish_skills:eat_food",
    "puffish_skills:fish_item",
    "puffish_skills:increase_stat",
    "puffish_skills:criterion",
})

FORBIDDEN_EXPERIENCE_SOURCES: frozenset[str] = frozenset({
    "puffish_skills:take_damage",
    "puffish_skills:heal",
    "puffish_skills:break_block",
    "puffish_skills:brew_potion",
})

FORBIDDEN_CRITERION_TRIGGERS: frozenset[str] = frozenset({
    "minecraft:brewed_potion",
    "minecraft:player_generates_container_loot",
})

BRANCH_ORDER: tuple[str, ...] = (
    "engineer",
    "miner",
    "explorer",
    "artisan",
    "scholar",
    "arcanist",
    "ranger",
    "alchemist",
    "sentinel",
    "vanguard",
)
INDUSTRY_BRANCH_IDS: tuple[str, ...] = ("engineer", "miner", "explorer", "artisan", "scholar")
COMBAT_BRANCH_IDS: tuple[str, ...] = ("arcanist", "ranger", "alchemist", "sentinel", "vanguard")

BRANCH_NODE_ID_RE = re.compile(
    r"^(vanguard|sentinel|alchemist|ranger|arcanist|engineer|miner|explorer|artisan|scholar)"
    r"_(t1|t2|t3)_[a-z][a-z0-9_]{1,22}$"
)
BRIDGE_NODE_ID_RE = re.compile(r"^bridge_[a-z]+_[a-z]+$")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

# ---------------------------------------------------------------------------
# Economy & Point Progression Constants (w10_economy_spec.md)
# ---------------------------------------------------------------------------

STARTING_POINTS = 2
AGE_QUEST_POINTS = 32  # 16 Ages * 2 points fixed in scripts/gen_quests.py
XP_LEVEL_LIMIT = 76
SPENT_POINTS_LIMIT = STARTING_POINTS + AGE_QUEST_POINTS + XP_LEVEL_LIMIT  # 110
EXPECTED_CUMULATIVE_XP = 50071
XP_EXPRESSION = "min(45 + level * 11 + floor(level * level / 8), 1200)"

CANONICAL_TOTAL_NODES = 151
CANONICAL_TOTAL_EDGES = 198
CANONICAL_BRANCH_COST = 22
BRANCH_COST_MIN = 19
BRANCH_COST_MAX = 24
CANONICAL_TREE_COST = 230
TREE_COST_MIN = 210
TREE_COST_MAX = 245

MIN_NORMAL_SPACING_PX = 46.0
MIN_KEYSTONE_SPACING_PX = 60.0
MIN_CLEAR_SKY_PX = 12.0

# ---------------------------------------------------------------------------
# Tier Definitions & Slot Mapping
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TierSpec:
    id: str
    tier_code: str | None
    cost: int
    required_spent_points: int
    required_skills: int
    size: float
    frame_px: int
    icon_px: int
    glow_radius: int
    pulse_speed: float
    rank: int

    @property
    def frame_tint(self) -> str:
        return f"{SKILL_TEX_PREFIX}frame_{self.id}.png"

    def frame_config(self) -> dict[str, Any]:
        return {
            "type": "texture",
            "data": {
                "locked": f"{SKILL_TEX_PREFIX}frame_{self.id}_locked.png",
                "available": f"{SKILL_TEX_PREFIX}frame_{self.id}_available.png",
                "affordable": f"{SKILL_TEX_PREFIX}frame_{self.id}_affordable.png",
                "unlocked": f"{SKILL_TEX_PREFIX}frame_{self.id}_unlocked.png",
                "excluded": f"{SKILL_TEX_PREFIX}frame_{self.id}_locked.png",
            },
        }


TIER_SPECS: dict[str, TierSpec] = {
    "nexus": TierSpec("nexus", None, 0, 0, 0, 1.45, 38, 23, 10, 1.2, 0),
    "minor": TierSpec("minor", "t1", 1, 0, 1, 1.00, 26, 16, 5, 0.6, 1),
    "notable": TierSpec("notable", "t2", 2, 6, 1, 1.18, 31, 19, 7, 0.85, 2),
    "bridge": TierSpec("bridge", None, 1, 10, 1, 1.15, 30, 18, 8, 1.0, 3),
    "keystone": TierSpec("keystone", "t3", 3, 16, 1, 1.35, 35, 22, 11, 1.4, 3),
}

SLOT_NAMES: tuple[str, ...] = tuple(f"S{i:02d}" for i in range(1, 15))
SLOT_TIERS: dict[str, str] = {
    **{f"S{i:02d}": "minor" for i in range(1, 9)},
    **{f"S{i:02d}": "notable" for i in range(9, 13)},
    "S13": "keystone",
    "S14": "keystone",
}
TIER_TO_CODE: dict[str, str] = {"minor": "t1", "notable": "t2", "keystone": "t3"}

# ---------------------------------------------------------------------------
# Public Authoring Dataclasses & Helpers (for combat_branches.py & industry_branches.py)
# ---------------------------------------------------------------------------

def attr_reward(
    attribute: str,
    value: float | int,
    operation: str = "multiply_base",
) -> dict[str, Any]:
    """Build a canonical puffish_skills:attribute reward dict."""
    return {
        "type": "puffish_skills:attribute",
        "data": {
            "attribute": attribute,
            "value": value,
            "operation": operation,
        },
    }


def tag_reward(tag: str) -> dict[str, Any]:
    """Build a canonical puffish_skills:tag reward dict."""
    return {
        "type": "puffish_skills:tag",
        "data": {"tag": tag},
    }


def skill_icon(name: str) -> str:
    """Resolve a short texture name (e.g. 'glyph_greatsword' or 'branch_vanguard.png') to a full resource ID."""
    if name.startswith("oalgocraft:"):
        return name
    filename = name if name.endswith(".png") else f"{name}.png"
    return f"{SKILL_TEX_PREFIX}{filename}"


def text_component(key: str, fallback: str) -> dict[str, str]:
    """Build a Minecraft translatable text component with an English fallback."""
    return {"translate": key, "fallback": fallback}


@dataclass(frozen=True)
class SkillNodeSpec:
    """Author-supplied specification for one branch skill slot (S01..S14)."""
    id: str
    slot: str
    title_fallback: str
    desc_fallback: str
    icon: str
    rewards: tuple[dict[str, Any], ...]
    required_mods: tuple[str, ...] = ()
    title_key: str | None = None
    desc_key: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.rewards, tuple):
            object.__setattr__(self, "rewards", tuple(self.rewards))
        if not isinstance(self.required_mods, tuple):
            object.__setattr__(self, "required_mods", tuple(self.required_mods))
        if not self.icon.startswith("oalgocraft:"):
            object.__setattr__(self, "icon", skill_icon(self.icon))

    @property
    def resolved_title_key(self) -> str:
        return self.title_key or f"{SKILL_NS}.{self.id}.title"

    @property
    def resolved_desc_key(self) -> str:
        return self.desc_key or f"{SKILL_NS}.{self.id}.desc"


def skill_node(
    node_id: str,
    slot: str,
    title_fallback: str,
    desc_fallback: str,
    icon: str,
    rewards: Sequence[dict[str, Any]],
    required_mods: Sequence[str] = (),
) -> SkillNodeSpec:
    """Ergonomic factory helper returning a normalized SkillNodeSpec."""
    return SkillNodeSpec(
        id=node_id,
        slot=slot,
        title_fallback=title_fallback,
        desc_fallback=desc_fallback,
        icon=skill_icon(icon),
        rewards=tuple(rewards),
        required_mods=tuple(required_mods),
    )


@dataclass(frozen=True)
class SlotSpec:
    slot: str
    tier: str
    depth: int
    r: int
    t: int
    x: int
    y: int
    role: str


@dataclass(frozen=True)
class BranchGeometry:
    id: str
    group: str
    constellation_name: str
    angle_deg: int
    wedge_half_deg: float
    accent_hex: str
    nebula_hex: str
    label_anchor: tuple[int, int]
    slots: dict[str, SlotSpec]
    edges: tuple[tuple[str, str], ...]

    @property
    def emblem_icon(self) -> str:
        return f"{SKILL_TEX_PREFIX}branch_{self.id}.png"

    @property
    def title_key(self) -> str:
        return f"{SKILL_NS}.branch.{self.id}.title"

    @property
    def short_key(self) -> str:
        return f"{SKILL_NS}.branch.{self.id}.short"

    @property
    def tagline_key(self) -> str:
        return f"{SKILL_NS}.branch.{self.id}.tagline"


@dataclass(frozen=True)
class BridgeSpec:
    slot: str
    id: str
    branch_a: str
    branch_b: str
    angle_deg: int
    x: int
    y: int
    title_fallback: str
    desc_fallback: str
    rewards: tuple[dict[str, Any], ...]
    required_mods: tuple[str, ...] = ()
    accent_hex: str = "#E8F0FF"

    @property
    def icon(self) -> str:
        return f"{SKILL_TEX_PREFIX}{self.id}.png"

    @property
    def title_key(self) -> str:
        return f"{SKILL_NS}.{self.id}.title"

    @property
    def desc_key(self) -> str:
        return f"{SKILL_NS}.{self.id}.desc"


# ---------------------------------------------------------------------------
# Polar Projection & Exact Verified 10-Branch Constellation Geometry (w10_tree_arch.md)
# ---------------------------------------------------------------------------

def polar_to_xy(angle_deg: float, r: float, t: float) -> tuple[int, int]:
    """Convert branch-local polar coordinates (r, t) to exact MC GUI integer (x, y)."""
    rad = math.radians(angle_deg)
    ux, uy = math.cos(rad), math.sin(rad)
    px, py = -uy, ux
    return int(round(ux * r + px * t)), int(round(uy * r + py * t))


def _build_branch(
    branch_id: str,
    group: str,
    constellation_name: str,
    angle_deg: int,
    accent_hex: str,
    nebula_hex: str,
    label_anchor: tuple[int, int],
    raw_slots: Sequence[tuple[str, int, int, int, str]],
    edges: Sequence[tuple[str, str]],
) -> BranchGeometry:
    slots: dict[str, SlotSpec] = {}
    for slot_id, depth, r, t, role in raw_slots:
        x, y = polar_to_xy(angle_deg, r, t)
        slots[slot_id] = SlotSpec(
            slot=slot_id,
            tier=SLOT_TIERS[slot_id],
            depth=depth,
            r=r,
            t=t,
            x=x,
            y=y,
            role=role,
        )
    return BranchGeometry(
        id=branch_id,
        group=group,
        constellation_name=constellation_name,
        angle_deg=angle_deg,
        wedge_half_deg=18.0,
        accent_hex=accent_hex,
        nebula_hex=nebula_hex,
        label_anchor=label_anchor,
        slots=slots,
        edges=tuple(edges),
    )


BRANCH_GEOMETRY: dict[str, BranchGeometry] = {
    b.id: b
    for b in (
        # ---------------- East Hemisphere: Industry / Craft / Discovery ----------------
        _build_branch(
            "engineer", "industry", "Machina", -72, "#E08E45", "#5E3514", (165, -508),
            (
                ("S01", 1, 108, 0, "Branch Entry — Drive Axle"),
                ("S02", 2, 172, -26, "Cog Tooth L"),
                ("S03", 2, 172, 26, "Cog Tooth R"),
                ("S04", 3, 236, -48, "Flywheel Rim L"),
                ("S05", 3, 236, 48, "Flywheel Rim R"),
                ("S06", 3, 284, 0, "Gearbox Center"),
                ("S07", 4, 350, -26, "Piston Shaft L"),
                ("S08", 4, 350, 26, "Piston Shaft R"),
                ("S09", 5, 324, -74, "CCW Bridge Anchor — Intake Valve"),
                ("S10", 5, 324, 74, "CW Bridge Anchor — Exhaust Valve"),
                ("S11", 5, 408, -52, "Upper Notable — Cylinder Head L"),
                ("S12", 5, 408, 52, "Upper Notable — Cylinder Head R"),
                ("S13", 6, 480, -52, "Apex Keystone A"),
                ("S14", 6, 480, 52, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S01", "S03"), ("S02", "S04"), ("S02", "S06"),
                ("S03", "S05"), ("S03", "S06"), ("S04", "S09"), ("S05", "S10"),
                ("S06", "S07"), ("S06", "S08"), ("S07", "S09"), ("S08", "S10"),
                ("S07", "S11"), ("S08", "S12"), ("S11", "S13"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "miner", "industry", "Fossor", -36, "#D4C36A", "#544B1F", (432, -314),
            (
                ("S01", 1, 108, 0, "Branch Entry — Haft Base"),
                ("S02", 2, 164, 0, "Haft Mid"),
                ("S03", 3, 220, 0, "Haft Collar"),
                ("S04", 4, 278, 0, "Pickeye Hub"),
                ("S05", 5, 300, -47, "Pick Blade L"),
                ("S06", 5, 300, 47, "Pick Blade R"),
                ("S07", 5, 356, -26, "Crystal Seam L"),
                ("S08", 5, 356, 26, "Crystal Seam R"),
                ("S09", 6, 344, -76, "CCW Bridge Anchor — Pick Tip L"),
                ("S10", 6, 344, 76, "CW Bridge Anchor — Pick Tip R"),
                ("S11", 7, 410, -54, "Upper Notable — Geode Cluster L"),
                ("S12", 7, 410, 54, "Upper Notable — Geode Cluster R"),
                ("S13", 8, 480, -38, "Apex Keystone A"),
                ("S14", 8, 480, 38, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S02", "S03"), ("S03", "S04"), ("S04", "S05"),
                ("S04", "S06"), ("S04", "S07"), ("S04", "S08"), ("S05", "S09"),
                ("S06", "S10"), ("S07", "S11"), ("S08", "S12"), ("S09", "S11"),
                ("S10", "S12"), ("S11", "S13"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "explorer", "industry", "Vela", 0, "#F07C9C", "#5E2438", (534, 0),
            (
                ("S01", 1, 108, 0, "Branch Entry — Compass Pivot"),
                ("S02", 2, 172, -26, "Inner Wing L"),
                ("S03", 2, 172, 26, "Inner Wing R"),
                ("S04", 3, 228, 0, "True Bearing Core"),
                ("S05", 3, 254, -54, "Swept Wing L"),
                ("S06", 3, 254, 54, "Swept Wing R"),
                ("S07", 4, 296, 0, "Cardinal Needle"),
                ("S08", 5, 360, 0, "Horizon Pointer"),
                ("S09", 4, 334, -74, "CCW Bridge Anchor — Wingtip L"),
                ("S10", 4, 334, 74, "CW Bridge Anchor — Wingtip R"),
                ("S11", 6, 394, -46, "Upper Notable — Windstream L"),
                ("S12", 6, 394, 46, "Upper Notable — Windstream R"),
                ("S13", 7, 476, -46, "Apex Keystone A"),
                ("S14", 7, 476, 46, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S01", "S03"), ("S02", "S04"), ("S03", "S04"),
                ("S02", "S05"), ("S03", "S06"), ("S04", "S07"), ("S05", "S09"),
                ("S06", "S10"), ("S07", "S08"), ("S09", "S11"), ("S08", "S11"),
                ("S10", "S12"), ("S08", "S12"), ("S11", "S13"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "artisan", "industry", "Faber", 36, "#48C9B0", "#164F45", (432, 314),
            (
                ("S01", 1, 108, 0, "Branch Entry — Forge Hearth"),
                ("S02", 2, 172, -26, "Anvil Foot L"),
                ("S03", 2, 172, 26, "Anvil Foot R"),
                ("S04", 3, 228, 0, "Anvil Waist"),
                ("S05", 4, 284, -42, "Anvil Face L"),
                ("S06", 4, 284, 42, "Anvil Face R"),
                ("S07", 5, 348, -26, "Gem Lower Facet L"),
                ("S08", 5, 348, 26, "Gem Lower Facet R"),
                ("S09", 5, 334, -76, "CCW Bridge Anchor — Anvil Horn"),
                ("S10", 5, 334, 76, "CW Bridge Anchor — Anvil Heel"),
                ("S11", 6, 404, -52, "Upper Notable — Prism Crown L"),
                ("S12", 6, 404, 52, "Upper Notable — Prism Crown R"),
                ("S13", 7, 476, -38, "Apex Keystone A"),
                ("S14", 7, 476, 38, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S01", "S03"), ("S02", "S04"), ("S03", "S04"),
                ("S04", "S05"), ("S04", "S06"), ("S05", "S09"), ("S06", "S10"),
                ("S05", "S07"), ("S06", "S08"), ("S07", "S11"), ("S08", "S12"),
                ("S09", "S11"), ("S10", "S12"), ("S11", "S13"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "scholar", "industry", "Codex", 72, "#6ECBF5", "#1B4A63", (165, 508),
            (
                ("S01", 1, 108, 0, "Branch Entry — Spine Clasp"),
                ("S02", 2, 172, -26, "Inner Page L"),
                ("S03", 2, 172, 26, "Inner Page R"),
                ("S04", 3, 240, -52, "Outer Folio L"),
                ("S05", 3, 236, 0, "Ribbon Bookmark"),
                ("S06", 3, 240, 52, "Outer Folio R"),
                ("S07", 4, 304, -32, "Armillary Arc L"),
                ("S08", 4, 304, 32, "Armillary Arc R"),
                ("S09", 4, 344, -72, "CCW Bridge Anchor — Marginalia L"),
                ("S10", 4, 344, 72, "CW Bridge Anchor — Marginalia R"),
                ("S11", 5, 382, -28, "Upper Notable — Zenith Orbit L"),
                ("S12", 5, 382, 28, "Upper Notable — Zenith Orbit R"),
                ("S13", 6, 468, -56, "Apex Keystone A"),
                ("S14", 6, 468, 56, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S01", "S03"), ("S02", "S04"), ("S02", "S05"),
                ("S03", "S05"), ("S03", "S06"), ("S04", "S09"), ("S05", "S07"),
                ("S05", "S08"), ("S06", "S10"), ("S07", "S11"), ("S08", "S12"),
                ("S09", "S13"), ("S11", "S13"), ("S10", "S14"), ("S12", "S14"),
            ),
        ),
        # ---------------- West Hemisphere: Combat / Magic / Defense ----------------
        _build_branch(
            "arcanist", "combat", "Arcanum", 108, "#A77BF3", "#3A2263", (-165, 508),
            (
                ("S01", 1, 108, 0, "Branch Entry — Ley Seed"),
                ("S02", 2, 172, -26, "Lower Helix L"),
                ("S03", 2, 172, 26, "Lower Helix R"),
                ("S04", 3, 232, 0, "Inner Conjunction"),
                ("S05", 4, 292, -36, "Mid Rune L"),
                ("S06", 4, 292, 36, "Mid Rune R"),
                ("S07", 5, 350, 0, "Outer Conjunction"),
                ("S08", 6, 410, 0, "Astral Axis"),
                ("S09", 5, 342, -72, "CCW Bridge Anchor — Sigil Point L"),
                ("S10", 5, 342, 72, "CW Bridge Anchor — Sigil Point R"),
                ("S11", 6, 408, -56, "Upper Notable — Zenith Star L"),
                ("S12", 6, 408, 56, "Upper Notable — Zenith Star R"),
                ("S13", 7, 482, -38, "Apex Keystone A"),
                ("S14", 7, 482, 38, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S01", "S03"), ("S02", "S04"), ("S03", "S04"),
                ("S04", "S05"), ("S04", "S06"), ("S05", "S09"), ("S06", "S10"),
                ("S05", "S07"), ("S06", "S07"), ("S07", "S08"), ("S09", "S11"),
                ("S07", "S11"), ("S10", "S12"), ("S07", "S12"), ("S08", "S13"),
                ("S11", "S13"), ("S08", "S14"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "ranger", "combat", "Sagitta", 144, "#F2B138", "#5E400E", (-432, 314),
            (
                ("S01", 1, 108, 0, "Branch Entry — Arrow Nock"),
                ("S02", 2, 170, 0, "Bowstring Draw"),
                ("S03", 3, 236, -50, "Bow Limb L"),
                ("S04", 3, 242, 0, "Arrow Shaft Mid"),
                ("S05", 3, 236, 50, "Bow Limb R"),
                ("S06", 4, 308, 0, "Arrow Shaft Fore"),
                ("S07", 5, 372, -28, "Broadhead Barb L"),
                ("S08", 5, 372, 28, "Broadhead Barb R"),
                ("S09", 4, 332, -72, "CCW Bridge Anchor — Recurve Tip L"),
                ("S10", 4, 332, 72, "CW Bridge Anchor — Recurve Tip R"),
                ("S11", 6, 408, -62, "Upper Notable — Gale Fletch L"),
                ("S12", 6, 408, 62, "Upper Notable — Gale Fletch R"),
                ("S13", 7, 480, -40, "Apex Keystone A"),
                ("S14", 7, 480, 40, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S02", "S03"), ("S02", "S04"), ("S02", "S05"),
                ("S03", "S09"), ("S04", "S06"), ("S05", "S10"), ("S06", "S07"),
                ("S06", "S08"), ("S09", "S11"), ("S10", "S12"), ("S07", "S11"),
                ("S08", "S12"), ("S07", "S13"), ("S11", "S13"), ("S08", "S14"),
                ("S12", "S14"),
            ),
        ),
        _build_branch(
            "alchemist", "combat", "Phiala", 180, "#4CD495", "#145238", (-534, 0),
            (
                ("S01", 1, 108, 0, "Branch Entry — Cork Stopper"),
                ("S02", 2, 166, 0, "Flask Neck"),
                ("S03", 3, 226, -34, "Flask Shoulder L"),
                ("S04", 3, 226, 34, "Flask Shoulder R"),
                ("S05", 4, 284, -58, "Bulb Curve L"),
                ("S06", 4, 280, 0, "Elixir Heart"),
                ("S07", 4, 284, 58, "Bulb Curve R"),
                ("S08", 5, 348, 0, "Distillate Core"),
                ("S09", 5, 346, -72, "CCW Bridge Anchor — Alembic Spout L"),
                ("S10", 5, 346, 72, "CW Bridge Anchor — Alembic Spout R"),
                ("S11", 6, 406, -42, "Upper Notable — Condenser Coil L"),
                ("S12", 6, 406, 42, "Upper Notable — Condenser Coil R"),
                ("S13", 7, 480, -60, "Apex Keystone A"),
                ("S14", 7, 480, 60, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S02", "S03"), ("S02", "S04"), ("S03", "S05"),
                ("S03", "S06"), ("S04", "S06"), ("S04", "S07"), ("S05", "S09"),
                ("S06", "S08"), ("S07", "S10"), ("S09", "S11"), ("S08", "S11"),
                ("S10", "S12"), ("S08", "S12"), ("S11", "S13"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "sentinel", "combat", "Scutum", -144, "#5DA9E9", "#1A3D5E", (-432, -314),
            (
                ("S01", 1, 108, 0, "Branch Entry — Shield Point"),
                ("S02", 2, 172, -26, "Lower Rim L"),
                ("S03", 2, 172, 26, "Lower Rim R"),
                ("S04", 3, 236, -50, "Outer Bulwark L"),
                ("S05", 3, 230, 0, "Central Boss"),
                ("S06", 3, 236, 50, "Outer Bulwark R"),
                ("S07", 4, 296, -26, "Inner Strut L"),
                ("S08", 4, 296, 26, "Inner Strut R"),
                ("S09", 4, 338, -72, "CCW Bridge Anchor — Shield Shoulder L"),
                ("S10", 4, 338, 72, "CW Bridge Anchor — Shield Shoulder R"),
                ("S11", 5, 364, -28, "Upper Notable — Upper Battlement L"),
                ("S12", 5, 364, 28, "Upper Notable — Upper Battlement R"),
                ("S13", 6, 456, -58, "Apex Keystone A"),
                ("S14", 6, 456, 58, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S01", "S03"), ("S02", "S04"), ("S02", "S05"),
                ("S03", "S05"), ("S03", "S06"), ("S04", "S07"), ("S04", "S09"),
                ("S05", "S07"), ("S05", "S08"), ("S06", "S08"), ("S06", "S10"),
                ("S07", "S11"), ("S08", "S12"), ("S09", "S13"), ("S11", "S13"),
                ("S10", "S14"), ("S12", "S14"),
            ),
        ),
        _build_branch(
            "vanguard", "combat", "Gladius", -108, "#E85D5D", "#5C1C1C", (-165, -508),
            (
                ("S01", 1, 108, 0, "Branch Entry — Pommel"),
                ("S02", 2, 164, 0, "Hilt Grip"),
                ("S03", 3, 224, -34, "Inner Crossguard L"),
                ("S04", 3, 224, 34, "Inner Crossguard R"),
                ("S05", 4, 280, 0, "Ricasso Spine"),
                ("S06", 5, 344, -26, "Lower Blade L"),
                ("S07", 5, 344, 26, "Lower Blade R"),
                ("S08", 6, 398, 0, "Blade Fuller"),
                ("S09", 6, 326, -74, "CCW Bridge Anchor — Crossguard Wing L"),
                ("S10", 6, 326, 74, "CW Bridge Anchor — Crossguard Wing R"),
                ("S11", 6, 404, -52, "Upper Notable — Serrated Edge L"),
                ("S12", 6, 404, 52, "Upper Notable — Serrated Edge R"),
                ("S13", 7, 480, -38, "Apex Keystone A"),
                ("S14", 7, 480, 38, "Apex Keystone B"),
            ),
            (
                ("S01", "S02"), ("S02", "S03"), ("S02", "S04"), ("S03", "S05"),
                ("S04", "S05"), ("S03", "S09"), ("S04", "S10"), ("S05", "S06"),
                ("S05", "S07"), ("S06", "S09"), ("S07", "S10"), ("S06", "S08"),
                ("S07", "S08"), ("S06", "S11"), ("S07", "S12"), ("S08", "S13"),
                ("S08", "S14"), ("S11", "S13"), ("S12", "S14"),
            ),
        ),
    )
}

# ---------------------------------------------------------------------------
# Origin Nexus & 10 Outer Star-Ring Cross-Branch Bridges (w10_tree_arch.md §4.0 & §5)
# ---------------------------------------------------------------------------

ORIGIN_NEXUS = SkillNodeSpec(
    id="origin_nexus",
    slot="NEXUS",
    title_fallback="Origin Nexus",
    desc_fallback="Awaken the celestial astrolabe to unlock all 10 branches simultaneously. +2 Max Health, +0.5 Stamina.",
    icon=skill_icon("nexus_origin.png"),
    rewards=(
        attr_reward("minecraft:max_health", 2.0, "addition"),
        attr_reward("puffish_attributes:stamina", 0.5, "addition"),
        tag_reward("oalgocraft_origin_awakened"),
    ),
)

BRIDGE_RING_RADIUS = 392

BRIDGES: tuple[BridgeSpec, ...] = (
    BridgeSpec(
        slot="B01",
        id="bridge_vanguard_engineer",
        branch_a="vanguard",
        branch_b="engineer",
        angle_deg=-90,
        x=0,
        y=-392,
        title_fallback="Battlesmith's Temper",
        desc_fallback="Fuse martial fury with kinetic leverage. +5% Melee Damage, +0.5 Block Reach, +4% Block Break Speed.",
        rewards=(
            attr_reward("puffish_attributes:melee_damage", 0.05, "multiply_base"),
            attr_reward("minecraft:block_interaction_range", 0.5, "addition"),
            attr_reward("minecraft:block_break_speed", 0.04, "multiply_base"),
        ),
    ),
    BridgeSpec(
        slot="B02",
        id="bridge_engineer_miner",
        branch_a="engineer",
        branch_b="miner",
        angle_deg=-54,
        x=230,
        y=-317,
        title_fallback="Kinetic Bore",
        desc_fallback="Channel clockwork torque into deep-earth excavation. +4% Mining Speed, +4% Breaking Speed, +0.5 Stamina.",
        rewards=(
            attr_reward("puffish_attributes:mining_speed", 0.04, "multiply_base"),
            attr_reward("puffish_attributes:breaking_speed", 0.04, "multiply_base"),
            attr_reward("puffish_attributes:stamina", 0.5, "addition"),
        ),
    ),
    BridgeSpec(
        slot="B03",
        id="bridge_miner_explorer",
        branch_a="miner",
        branch_b="explorer",
        angle_deg=-18,
        x=373,
        y=-121,
        title_fallback="Deep Spelunker",
        desc_fallback="Master flooded caverns and abyssal shafts with ease. +5% Fall Reduction, +5% Swim Speed.",
        rewards=(
            attr_reward("puffish_attributes:fall_reduction", 0.05, "multiply_base"),
            attr_reward("neoforge:swim_speed", 0.05, "multiply_base"),
        ),
    ),
    BridgeSpec(
        slot="B04",
        id="bridge_explorer_artisan",
        branch_a="explorer",
        branch_b="artisan",
        angle_deg=18,
        x=373,
        y=121,
        title_fallback="Wayfarer's Guild",
        desc_fallback="Swift routes and sharp eyes uncover rarer treasures. +2% Movement Speed, +2% Sprinting Speed, +0.5 Luck.",
        rewards=(
            attr_reward("minecraft:movement_speed", 0.02, "multiply_base"),
            attr_reward("puffish_attributes:sprinting_speed", 0.02, "multiply_base"),
            attr_reward("minecraft:luck", 0.5, "addition"),
        ),
    ),
    BridgeSpec(
        slot="B05",
        id="bridge_artisan_scholar",
        branch_a="artisan",
        branch_b="scholar",
        angle_deg=54,
        x=230,
        y=317,
        title_fallback="Runesmith's Atelier",
        desc_fallback="Inscribe masterwork gear with scholarly precision. -7% Anvil Repair Cost, +5% Experience Gain.",
        rewards=(
            attr_reward("puffish_attributes:repair_cost", -0.07, "multiply_base"),
            attr_reward("puffish_attributes:experience", 0.05, "multiply_base"),
        ),
    ),
    BridgeSpec(
        slot="B06",
        id="bridge_scholar_arcanist",
        branch_a="scholar",
        branch_b="arcanist",
        angle_deg=90,
        x=0,
        y=392,
        title_fallback="Astral Savant",
        desc_fallback="Bridge celestial study with living arcane flow. +20 Max Mana, +5% Spell Power, +2% Mana Regen.",
        rewards=(
            attr_reward("irons_spellbooks:max_mana", 20.0, "addition"),
            attr_reward("irons_spellbooks:spell_power", 0.05, "multiply_base"),
            attr_reward("irons_spellbooks:mana_regen", 0.02, "multiply_base"),
        ),
        required_mods=(ISS_MOD_ID,),
    ),
    BridgeSpec(
        slot="B07",
        id="bridge_arcanist_ranger",
        branch_a="arcanist",
        branch_b="ranger",
        angle_deg=126,
        x=-230,
        y=317,
        title_fallback="Spellbow Conduit",
        desc_fallback="Imbue arrows and bolts with starlit arcane velocity. +5% Magic Damage, +5% Ranged Damage, +5% Bow Projectile Speed.",
        rewards=(
            attr_reward("puffish_attributes:magic_damage", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:ranged_damage", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:bow_projectile_speed", 0.05, "multiply_base"),
        ),
    ),
    BridgeSpec(
        slot="B08",
        id="bridge_ranger_alchemist",
        branch_a="ranger",
        branch_b="alchemist",
        angle_deg=162,
        x=-373,
        y=121,
        title_fallback="Wildwood Stalker",
        desc_fallback="Move unseen and empower both tonics and companions. +5% Stealth, +3% Consuming Speed, +5% Tamed Damage.",
        rewards=(
            attr_reward("puffish_attributes:stealth", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:consuming_speed", 0.03, "multiply_base"),
            attr_reward("puffish_attributes:tamed_damage", 0.05, "multiply_base"),
        ),
    ),
    BridgeSpec(
        slot="B09",
        id="bridge_alchemist_sentinel",
        branch_a="alchemist",
        branch_b="sentinel",
        angle_deg=-162,
        x=-373,
        y=-121,
        title_fallback="Living Aegis",
        desc_fallback="Fortify resilient armor with relentless restorative vigor. +5% Healing, +3% Natural Regen, +2 Max Absorption, +2% Resistance.",
        rewards=(
            attr_reward("puffish_attributes:healing", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:natural_regeneration", 0.03, "multiply_base"),
            attr_reward("minecraft:max_absorption", 2.0, "addition"),
            attr_reward("puffish_attributes:resistance", 0.02, "multiply_base"),
        ),
    ),
    BridgeSpec(
        slot="B10",
        id="bridge_sentinel_vanguard",
        branch_a="sentinel",
        branch_b="vanguard",
        angle_deg=-126,
        x=-230,
        y=-317,
        title_fallback="Iron Juggernaut",
        desc_fallback="Break enemy lines through sheer steel and drained vitality. +2 Max Health, +1 Armor, +2% Life Steal, +5% Armor Shred.",
        rewards=(
            attr_reward("minecraft:max_health", 2.0, "addition"),
            attr_reward("minecraft:armor", 1.0, "addition"),
            attr_reward("puffish_attributes:life_steal", 0.02, "multiply_base"),
            attr_reward("puffish_attributes:armor_shred", 0.05, "multiply_base"),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Verified MC 26.4 Player-Attached Attribute Registries & Safety Caps
# ---------------------------------------------------------------------------

VANILLA_PLAYER_ATTRIBUTES: frozenset[str] = frozenset({
    "minecraft:max_health",
    "minecraft:armor",
    "minecraft:armor_toughness",
    "minecraft:attack_damage",
    "minecraft:attack_knockback",
    "minecraft:attack_speed",
    "minecraft:knockback_resistance",
    "minecraft:explosion_knockback_resistance",
    "minecraft:movement_speed",
    "minecraft:movement_efficiency",
    "minecraft:water_movement_efficiency",
    "minecraft:sneaking_speed",
    "minecraft:step_height",
    "minecraft:jump_strength",
    "minecraft:safe_fall_distance",
    "minecraft:fall_damage_multiplier",
    "minecraft:burning_time",
    "minecraft:oxygen_bonus",
    "minecraft:luck",
    "minecraft:max_absorption",
    "minecraft:block_interaction_range",
    "minecraft:entity_interaction_range",
    "minecraft:block_break_speed",
    "minecraft:mining_efficiency",
    "minecraft:submerged_mining_speed",
    "minecraft:sweeping_damage_ratio",
    "minecraft:scale",
    "minecraft:gravity",
    "minecraft:bounciness",
    "minecraft:air_drag_modifier",
    "minecraft:friction_modifier",
    "minecraft:camera_distance",
    "minecraft:name_tag_distance",
    "minecraft:below_name_distance",
    "minecraft:waypoint_transmit_range",
    "minecraft:waypoint_receive_range",
})

FORBIDDEN_VANILLA_ATTRIBUTES: frozenset[str] = frozenset({
    "minecraft:flying_speed",
    "minecraft:follow_range",
    "minecraft:spawn_reinforcements",
    "minecraft:tempt_range",
})

PUFFISH_PLAYER_ATTRIBUTES: frozenset[str] = frozenset({
    "puffish_attributes:stamina",
    "puffish_attributes:melee_damage",
    "puffish_attributes:sword_damage",
    "puffish_attributes:axe_damage",
    "puffish_attributes:trident_damage",
    "puffish_attributes:mace_damage",
    "puffish_attributes:ranged_damage",
    "puffish_attributes:magic_damage",
    "puffish_attributes:tamed_damage",
    "puffish_attributes:knockback",
    "puffish_attributes:bow_projectile_speed",
    "puffish_attributes:crossbow_projectile_speed",
    "puffish_attributes:armor_shred",
    "puffish_attributes:toughness_shred",
    "puffish_attributes:protection_shred",
    "puffish_attributes:resistance_shred",
    "puffish_attributes:melee_resistance_shred",
    "puffish_attributes:ranged_resistance_shred",
    "puffish_attributes:magic_resistance_shred",
    "puffish_attributes:resistance",
    "puffish_attributes:melee_resistance",
    "puffish_attributes:ranged_resistance",
    "puffish_attributes:magic_resistance",
    "puffish_attributes:tamed_resistance",
    "puffish_attributes:life_steal",
    "puffish_attributes:damage_reflection",
    "puffish_attributes:healing",
    "puffish_attributes:natural_regeneration",
    "puffish_attributes:fall_reduction",
    "puffish_attributes:stealth",
    "puffish_attributes:jump",
    "puffish_attributes:sprinting_speed",
    "puffish_attributes:mount_speed",
    "puffish_attributes:consuming_speed",
    "puffish_attributes:mining_speed",
    "puffish_attributes:breaking_speed",
    "puffish_attributes:pickaxe_speed",
    "puffish_attributes:axe_speed",
    "puffish_attributes:shovel_speed",
    "puffish_attributes:fortune",
    "puffish_attributes:repair_cost",
    "puffish_attributes:experience",
})

NEOFORGE_PLAYER_ATTRIBUTES: frozenset[str] = frozenset({
    "neoforge:swim_speed",
})

ISS_SCHOOLS: tuple[str, ...] = (
    "fire",
    "ice",
    "lightning",
    "holy",
    "ender",
    "blood",
    "evocation",
    "nature",
    "eldritch",
)

ISS_PLAYER_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "irons_spellbooks:max_mana",
        "irons_spellbooks:mana_regen",
        "irons_spellbooks:spell_power",
        "irons_spellbooks:spell_resist",
        "irons_spellbooks:cooldown_reduction",
        "irons_spellbooks:cast_time_reduction",
        "irons_spellbooks:casting_movespeed",
        "irons_spellbooks:summon_damage",
    }
    | {f"irons_spellbooks:{s}_spell_power" for s in ISS_SCHOOLS}
    | {f"irons_spellbooks:{s}_magic_resist" for s in ISS_SCHOOLS}
)

VALID_PLAYER_ATTRIBUTES: frozenset[str] = (
    VANILLA_PLAYER_ATTRIBUTES
    | PUFFISH_PLAYER_ATTRIBUTES
    | NEOFORGE_PLAYER_ATTRIBUTES
    | ISS_PLAYER_ATTRIBUTES
)

# Operations strictly enforced by audit & economy spec
MULTIPLY_BASE_REQUIRED_ATTRIBUTES: frozenset[str] = frozenset({
    "puffish_attributes:life_steal",
    "puffish_attributes:damage_reflection",
    "puffish_attributes:experience",
    "puffish_attributes:repair_cost",
})
NEGATIVE_VALUE_REQUIRED_ATTRIBUTES: frozenset[str] = frozenset({
    "puffish_attributes:repair_cost",
    "minecraft:burning_time",
})

# Hard Global Tree Caps (attribute -> (expected_op, limit_value, is_negative_floor))
# Mirrors w10_economy_spec.md §5.2 exactly.
GLOBAL_ATTRIBUTE_CAPS: dict[str, tuple[str, float, bool]] = {
    # A. Survival, Defense & Sustainment
    "minecraft:max_health": ("addition", 20.0, False),
    "minecraft:armor": ("addition", 10.0, False),
    "minecraft:armor_toughness": ("addition", 6.0, False),
    "minecraft:knockback_resistance": ("addition", 0.40, False),
    "minecraft:explosion_knockback_resistance": ("addition", 0.40, False),
    "puffish_attributes:resistance": ("multiply_base", 0.12, False),
    "puffish_attributes:melee_resistance": ("multiply_base", 0.20, False),
    "puffish_attributes:ranged_resistance": ("multiply_base", 0.20, False),
    "puffish_attributes:magic_resistance": ("multiply_base", 0.20, False),
    "puffish_attributes:tamed_resistance": ("multiply_base", 0.35, False),
    "puffish_attributes:healing": ("multiply_base", 0.40, False),
    "puffish_attributes:natural_regeneration": ("multiply_base", 0.50, False),
    "puffish_attributes:life_steal": ("multiply_base", 0.10, False),
    "puffish_attributes:damage_reflection": ("multiply_base", 0.20, False),
    "minecraft:max_absorption": ("addition", 8.0, False),
    "minecraft:burning_time": ("multiply_base", -0.45, True),
    # B. Offense (Melee, Ranged, Magic & Armor Shred)
    "puffish_attributes:melee_damage": ("multiply_base", 0.35, False),
    "puffish_attributes:sword_damage": ("multiply_base", 0.15, False),
    "puffish_attributes:axe_damage": ("multiply_base", 0.15, False),
    "puffish_attributes:mace_damage": ("multiply_base", 0.15, False),
    "puffish_attributes:trident_damage": ("multiply_base", 0.15, False),
    "minecraft:attack_damage": ("addition", 3.5, False),
    "minecraft:attack_speed": ("multiply_base", 0.25, False),
    "minecraft:sweeping_damage_ratio": ("addition", 0.35, False),
    "minecraft:entity_interaction_range": ("addition", 0.75, False),
    "minecraft:attack_knockback": ("addition", 0.80, False),
    "puffish_attributes:knockback": ("multiply_base", 0.25, False),
    "puffish_attributes:ranged_damage": ("multiply_base", 0.40, False),
    "puffish_attributes:bow_projectile_speed": ("multiply_base", 0.35, False),
    "puffish_attributes:crossbow_projectile_speed": ("multiply_base", 0.35, False),
    "puffish_attributes:tamed_damage": ("multiply_base", 0.45, False),
    "puffish_attributes:magic_damage": ("multiply_base", 0.25, False),
    "irons_spellbooks:spell_power": ("multiply_base", 0.25, False),
    "irons_spellbooks:spell_resist": ("multiply_base", 0.20, False),
    "irons_spellbooks:max_mana": ("addition", 250.0, False),
    "irons_spellbooks:mana_regen": ("multiply_base", 0.35, False),
    "irons_spellbooks:cooldown_reduction": ("multiply_base", 0.18, False),
    "irons_spellbooks:cast_time_reduction": ("multiply_base", 0.20, False),
    "irons_spellbooks:casting_movespeed": ("multiply_base", 0.25, False),
    "irons_spellbooks:summon_damage": ("multiply_base", 0.30, False),
    "puffish_attributes:armor_shred": ("multiply_base", 0.35, False),
    "puffish_attributes:toughness_shred": ("multiply_base", 0.35, False),
    "puffish_attributes:protection_shred": ("multiply_base", 0.30, False),
    "puffish_attributes:magic_resistance_shred": ("multiply_base", 0.25, False),
    "puffish_attributes:resistance_shred": ("multiply_base", 0.30, False),
    "puffish_attributes:melee_resistance_shred": ("multiply_base", 0.30, False),
    "puffish_attributes:ranged_resistance_shred": ("multiply_base", 0.30, False),
    # C. Mobility, Stealth, Industry, Crafting & Economy
    "minecraft:movement_speed": ("multiply_base", 0.14, False),
    "puffish_attributes:sprinting_speed": ("multiply_base", 0.18, False),
    "neoforge:swim_speed": ("multiply_base", 0.35, False),
    "minecraft:water_movement_efficiency": ("addition", 0.40, False),
    "minecraft:movement_efficiency": ("addition", 0.40, False),
    "minecraft:sneaking_speed": ("addition", 0.25, False),
    "puffish_attributes:mount_speed": ("multiply_base", 0.30, False),
    "minecraft:step_height": ("addition", 0.50, False),
    "puffish_attributes:jump": ("multiply_base", 0.18, False),
    "minecraft:safe_fall_distance": ("addition", 3.5, False),
    "puffish_attributes:fall_reduction": ("multiply_base", 0.55, False),
    "puffish_attributes:stealth": ("multiply_base", 0.45, False),
    "minecraft:oxygen_bonus": ("addition", 3.5, False),
    "puffish_attributes:mining_speed": ("multiply_base", 0.22, False),
    "puffish_attributes:breaking_speed": ("multiply_base", 0.14, False),
    "minecraft:block_break_speed": ("multiply_base", 0.18, False),
    "puffish_attributes:pickaxe_speed": ("multiply_base", 0.20, False),
    "puffish_attributes:axe_speed": ("multiply_base", 0.20, False),
    "puffish_attributes:shovel_speed": ("multiply_base", 0.20, False),
    "minecraft:mining_efficiency": ("addition", 3.0, False),
    "minecraft:submerged_mining_speed": ("addition", 0.60, False),
    "minecraft:block_interaction_range": ("addition", 2.5, False),
    "puffish_attributes:fortune": ("addition", 2.0, False),
    "puffish_attributes:repair_cost": ("multiply_base", -0.45, True),
    "puffish_attributes:experience": ("multiply_base", 0.40, False),
    "minecraft:luck": ("addition", 3.0, False),
    "puffish_attributes:stamina": ("addition", 4.0, False),
    "puffish_attributes:consuming_speed": ("multiply_base", 0.35, False),
    **{f"irons_spellbooks:{s}_spell_power": ("multiply_base", 0.20, False) for s in ISS_SCHOOLS},
    **{f"irons_spellbooks:{s}_magic_resist": ("multiply_base", 0.20, False) for s in ISS_SCHOOLS},
}

# ---------------------------------------------------------------------------
# Visual Palette & Category / Experience JSON Payloads
# ---------------------------------------------------------------------------

CATEGORY_COLORS: dict[str, Any] = {
    "connections": {
        "locked": {"fill": "#263047", "stroke": "#141A29"},
        "available": {"fill": "#6C82B0", "stroke": "#2C3B5E"},
        "affordable": {"fill": "#F5D06B", "stroke": "#7A5B14"},
        "unlocked": {"fill": "#9FE0FF", "stroke": "#2A6B8F"},
        "excluded": {"fill": "#4A2028", "stroke": "#240D12"},
    },
    "points": {
        "fill": "#FFE8A3",
        "stroke": "#5C430E",
    },
}

CANVAS_PALETTE: dict[str, str] = {
    "sky_center": "#12192E",
    "sky_edge": "#080B14",
    "ring_stroke": "#334466",
    "meridian_stroke": "#445577",
    "nexus_gold": "#FFE8A3",
    "bridge_starlight": "#E8F0FF",
}

EXPERIENCE_CONFIG: dict[str, Any] = {
    "experience_per_level": {
        "type": "expression",
        "data": {
            "expression": XP_EXPRESSION,
        },
    },
    "level_limit": XP_LEVEL_LIMIT,
    "reset_on_death": False,
    "sources": [
        {
            "type": "puffish_skills:kill_entity",
            "data": {
                "variables": {
                    "max_health": {
                        "operations": [
                            {"type": "get_killed_living_entity"},
                            {"type": "get_max_health"},
                        ],
                    },
                    "dropped_xp": {
                        "operations": [
                            {"type": "get_dropped_experience"},
                        ],
                    },
                },
                "experience": "(max_health >= 12) * min(floor(max_health / 4 + min(dropped_xp, 40) / 5), 140)",
                "tamed": "include",
                "anti_farming_per_chunk": {
                    "limit_per_chunk": 18,
                    "reset_after_seconds": 300,
                },
            },
        },
        {
            "type": "puffish_skills:mine_block",
            "data": {
                "variables": {
                    "is_ore": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "#c:ores"}},
                        ],
                    },
                    "is_debris": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:ancient_debris"}},
                        ],
                    },
                    "is_spawner": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:spawner"}},
                        ],
                    },
                    "is_amethyst": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:amethyst_cluster"}},
                        ],
                    },
                    "hardness": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "get_block"},
                            {"type": "get_hardness"},
                        ],
                    },
                    "is_silk": {
                        "operations": [
                            {"type": "get_tool_item_stack"},
                            {
                                "type": "puffish_skills:test",
                                "data": {
                                    "predicates": {
                                        "minecraft:enchantments": [
                                            {"enchantments": "minecraft:silk_touch"},
                                        ],
                                    },
                                },
                            },
                        ],
                    },
                },
                "experience": "(1 - is_silk) * (is_ore * (1 - is_debris) * (3 + (hardness >= 4.5)) + is_spawner * 20 + is_amethyst * 2)",
            },
        },
        {
            "type": "puffish_skills:mine_block",
            "data": {
                "variables": {
                    "wheat": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:wheat", "state": {"age": "7"}}},
                        ],
                    },
                    "carrots": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:carrots", "state": {"age": "7"}}},
                        ],
                    },
                    "potatoes": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:potatoes", "state": {"age": "7"}}},
                        ],
                    },
                    "beetroots": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:beetroots", "state": {"age": "3"}}},
                        ],
                    },
                    "nether_wart": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:nether_wart", "state": {"age": "3"}}},
                        ],
                    },
                    "cocoa": {
                        "operations": [
                            {"type": "get_mined_block_state"},
                            {"type": "puffish_skills:test", "data": {"block": "minecraft:cocoa", "state": {"age": "2"}}},
                        ],
                    },
                },
                "experience": "wheat + carrots + potatoes + beetroots + nether_wart + cocoa",
            },
        },
        {
            "type": "puffish_skills:smelt_item",
            "data": {
                "variables": {
                    "count": {
                        "operations": [
                            {"type": "get_smelted_item_stack"},
                            {"type": "get_count"},
                        ],
                    },
                    "is_ingot": {
                        "operations": [
                            {"type": "get_smelted_item_stack"},
                            {"type": "puffish_skills:test", "data": {"item": "#c:ingots"}},
                        ],
                    },
                    "is_scrap": {
                        "operations": [
                            {"type": "get_smelted_item_stack"},
                            {"type": "puffish_skills:test", "data": {"item": "minecraft:netherite_scrap"}},
                        ],
                    },
                    "nutrition": {
                        "operations": [
                            {"type": "get_smelted_item_stack"},
                            {"type": "get_item"},
                            {"type": "get_nutrition"},
                        ],
                    },
                },
                "experience": "count * (is_ingot + is_scrap * 8 + (nutrition >= 5))",
            },
        },
        {
            "type": "puffish_skills:craft_item",
            "data": {
                "variables": {
                    "is_armor": {
                        "operations": [
                            {"type": "get_crafted_item_stack"},
                            {"type": "puffish_skills:test", "data": {"item": "#c:armors"}},
                        ],
                    },
                    "is_pickaxe": {
                        "operations": [
                            {"type": "get_crafted_item_stack"},
                            {"type": "puffish_skills:test", "data": {"item": "#minecraft:pickaxes"}},
                        ],
                    },
                    "is_axe": {
                        "operations": [
                            {"type": "get_crafted_item_stack"},
                            {"type": "puffish_skills:test", "data": {"item": "#minecraft:axes"}},
                        ],
                    },
                    "is_sword": {
                        "operations": [
                            {"type": "get_crafted_item_stack"},
                            {"type": "puffish_skills:test", "data": {"item": "#minecraft:swords"}},
                        ],
                    },
                },
                "experience": "is_armor * 4 + min(is_pickaxe + is_axe + is_sword, 1) * 2",
            },
        },
        {
            "type": "puffish_skills:enchant_item",
            "data": {
                "variables": {
                    "levels": {
                        "operations": [
                            {"type": "get_levels"},
                        ],
                    },
                },
                "experience": "levels * 6",
            },
        },
        {
            "type": "puffish_skills:fish_item",
            "data": {
                "variables": {},
                "experience": "5",
            },
        },
        {
            "type": "puffish_skills:eat_food",
            "data": {
                "variables": {
                    "nutrition": {
                        "operations": [
                            {"type": "get_eaten_item_stack"},
                            {"type": "get_item"},
                            {"type": "get_nutrition"},
                        ],
                    },
                },
                "experience": "(nutrition >= 6) * min(floor(nutrition / 2), 6)",
            },
        },
        {
            "type": "puffish_skills:criterion",
            "data": {
                "criterion": {"trigger": "minecraft:bred_animals"},
                "variables": {},
                "experience": "4",
            },
        },
        {
            "type": "puffish_skills:criterion",
            "data": {
                "criterion": {"trigger": "minecraft:tame_animal"},
                "variables": {},
                "experience": "10",
            },
        },
        {
            "type": "puffish_skills:criterion",
            "data": {
                "criterion": {"trigger": "minecraft:villager_trade"},
                "variables": {},
                "experience": "3",
            },
        },
        {
            "type": "puffish_skills:criterion",
            "data": {
                "criterion": {"trigger": "minecraft:cured_zombie_villager"},
                "variables": {},
                "experience": "25",
            },
        },
        {
            "type": "puffish_skills:criterion",
            "data": {
                "criterion": {"trigger": "minecraft:hero_of_the_village"},
                "variables": {},
                "experience": "40",
            },
        },
    ],
}


def xp_for_level(level: int) -> int:
    """Bit-exact Python mirror of Puffish experience_per_level expression."""
    return min(45 + level * 11 + (level * level) // 8, 1200)


__all__ = [
    "ALLOWED_DEFINITION_KEYS",
    "ALLOWED_SKILL_KEYS",
    "AGE_QUEST_POINTS",
    "BRANCH_COST_MAX",
    "BRANCH_COST_MIN",
    "BRANCH_GEOMETRY",
    "BRANCH_NODE_ID_RE",
    "BRANCH_ORDER",
    "BRIDGE_NODE_ID_RE",
    "BRIDGE_RING_RADIUS",
    "BRIDGES",
    "CANONICAL_BRANCH_COST",
    "CANONICAL_TOTAL_EDGES",
    "CANONICAL_TOTAL_NODES",
    "CANONICAL_TREE_COST",
    "CANVAS_PALETTE",
    "CATEGORY_COLORS",
    "CATEGORY_ID",
    "CATEGORY_NS",
    "COMBAT_BRANCH_IDS",
    "EXPECTED_CUMULATIVE_XP",
    "EXPERIENCE_CONFIG",
    "FORBIDDEN_CRITERION_TRIGGERS",
    "FORBIDDEN_EXPERIENCE_SOURCES",
    "FORBIDDEN_VANILLA_ATTRIBUTES",
    "FULL_CATEGORY_ID",
    "GLOBAL_ATTRIBUTE_CAPS",
    "HEX_COLOR_RE",
    "INDUSTRY_BRANCH_IDS",
    "ISS_MOD_ID",
    "ISS_PLAYER_ATTRIBUTES",
    "ISS_SCHOOLS",
    "MIN_CLEAR_SKY_PX",
    "MIN_KEYSTONE_SPACING_PX",
    "MIN_NORMAL_SPACING_PX",
    "MULTIPLY_BASE_REQUIRED_ATTRIBUTES",
    "NEGATIVE_VALUE_REQUIRED_ATTRIBUTES",
    "NEOFORGE_PLAYER_ATTRIBUTES",
    "ORIGIN_NEXUS",
    "PUFFISH_PLAYER_ATTRIBUTES",
    "SKILL_NS",
    "SKILL_TEX_PREFIX",
    "SLOT_NAMES",
    "SLOT_TIERS",
    "SPENT_POINTS_LIMIT",
    "STARTING_POINTS",
    "TIER_SPECS",
    "TIER_TO_CODE",
    "TREE_COST_MAX",
    "TREE_COST_MIN",
    "VALID_ATTRIBUTE_OPERATIONS",
    "VALID_PLAYER_ATTRIBUTES",
    "VALID_PUFFISH_EXPERIENCE_SOURCES",
    "VANILLA_PLAYER_ATTRIBUTES",
    "XP_EXPRESSION",
    "XP_LEVEL_LIMIT",
    "BranchGeometry",
    "BridgeSpec",
    "SkillNodeSpec",
    "SlotSpec",
    "TierSpec",
    "attr_reward",
    "polar_to_xy",
    "skill_icon",
    "skill_node",
    "tag_reward",
    "text_component",
    "xp_for_level",
]
