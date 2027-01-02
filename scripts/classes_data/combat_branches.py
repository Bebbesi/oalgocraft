"""Five West-Arc Combat, Magic & Defense branches for OalgoCraft's Constellation Skill Tree.

Owned exclusively by w10-branch-combat (Wave 10).
Branches authored (5 branches x 14 slots = 70 nodes, 22 pts/branch = 110 pts total):
  - vanguard  (-108 deg NNW, #E85D5D, Gladius): melee mastery, weapon arts, armor shred, life steal
  - sentinel  (-144 deg WNW, #5DA9E9, Scutum):  max health, armor/toughness, resistance, thorns reflection
  - alchemist (+180 deg W,   #4CD495, Phiala):  healing, regen, fast tonics, absorption, flame/magic ward
  - ranger    (+144 deg WSW, #F2B138, Sagitta): bows/crossbows/tridents, agility, stealth, beast companions
  - arcanist  (+108 deg SSW, #A77BF3, Arcanum): mana, spell power, cast/cooldown haste, magic shred & summons

All attribute IDs are canonical unprefixed MC 26.4 / Puffish Attributes 0.8.3 / Iron's Spells 26.4 IDs,
strictly bounded within the disjoint w10-branch-combat column caps of w10_economy_spec.md section 5.2.
"""
from __future__ import annotations

from . import (
    ISS_MOD_ID,
    SkillNodeSpec,
    attr_reward,
    skill_node,
    tag_reward,
)

# ---------------------------------------------------------------------------
# 1. VANGUARD — Gladius (Flared Greatsword & Twin Cleaver, -108 deg NNW)
#    S09 -> bridge_sentinel_vanguard (B10) | S10 -> bridge_vanguard_engineer (B01)
# ---------------------------------------------------------------------------

VANGUARD_NODES: list[SkillNodeSpec] = [
    skill_node(
        node_id="vanguard_t1_pommel",
        slot="S01",
        title_fallback="Pommel Strike",
        desc_fallback="Drive relentless weight behind every opening blow. +4% Melee Damage, +0.5 Attack Damage.",
        icon="branch_vanguard.png",
        rewards=[
            attr_reward("puffish_attributes:melee_damage", 0.04, "multiply_base"),
            attr_reward("minecraft:attack_damage", 0.5, "addition"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_keen_grip",
        slot="S02",
        title_fallback="Keen Grip",
        desc_fallback="Balanced hilt work accelerates follow-up swings. +4% Attack Speed.",
        icon="glyph_greatsword.png",
        rewards=[
            attr_reward("minecraft:attack_speed", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_sword_form",
        slot="S03",
        title_fallback="Blademaster Form",
        desc_fallback="Fluid swordsmanship widens every sweeping arc. +6% Sword Damage, +10% Sweeping Damage Ratio.",
        icon="glyph_greatsword.png",
        rewards=[
            attr_reward("puffish_attributes:sword_damage", 0.06, "multiply_base"),
            attr_reward("minecraft:sweeping_damage_ratio", 0.10, "addition"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_heavy_cleave",
        slot="S04",
        title_fallback="Heavy Cleave",
        desc_fallback="Overhand chops split wood, bone, and iron alike. +6% Axe Damage, +0.5 Attack Damage.",
        icon="glyph_battleaxe.png",
        rewards=[
            attr_reward("puffish_attributes:axe_damage", 0.06, "multiply_base"),
            attr_reward("minecraft:attack_damage", 0.5, "addition"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_long_reach",
        slot="S05",
        title_fallback="Extended Reach",
        desc_fallback="Command the front line from a half-step farther out. +0.25 Entity Reach, +4% Melee Damage.",
        icon="glyph_greatsword.png",
        rewards=[
            attr_reward("minecraft:entity_interaction_range", 0.25, "addition"),
            attr_reward("puffish_attributes:melee_damage", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_savage_tempo",
        slot="S06",
        title_fallback="Savage Tempo",
        desc_fallback="Chain rapid slashes through surrounding packs. +5% Attack Speed, +10% Sweeping Damage Ratio.",
        icon="glyph_blood_fury.png",
        rewards=[
            attr_reward("minecraft:attack_speed", 0.05, "multiply_base"),
            attr_reward("minecraft:sweeping_damage_ratio", 0.10, "addition"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_crushing_blow",
        slot="S07",
        title_fallback="Crushing Blow",
        desc_fallback="Concussive mace impacts buckle enemy plate. +8% Mace Damage, +8% Armor Shred.",
        icon="glyph_mace_smash.png",
        rewards=[
            attr_reward("puffish_attributes:mace_damage", 0.08, "multiply_base"),
            attr_reward("puffish_attributes:armor_shred", 0.08, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t1_war_momentum",
        slot="S08",
        title_fallback="War Momentum",
        desc_fallback="Put shoulder and steel behind staggering blows. +4% Melee Damage, +0.4 Attack Knockback.",
        icon="glyph_battleaxe.png",
        rewards=[
            attr_reward("puffish_attributes:melee_damage", 0.04, "multiply_base"),
            attr_reward("minecraft:attack_knockback", 0.4, "addition"),
        ],
    ),
    skill_node(
        node_id="vanguard_t2_iron_vanguard",
        slot="S09",
        title_fallback="Iron Vanguard",
        desc_fallback="Stand fast in the thick of battle and drink vigor from every cut. +2 Max Health, +3% Life Steal, +4% Melee Damage.",
        icon="glyph_blood_fury.png",
        rewards=[
            attr_reward("minecraft:max_health", 2.0, "addition"),
            attr_reward("puffish_attributes:life_steal", 0.03, "multiply_base"),
            attr_reward("puffish_attributes:melee_damage", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t2_sunder_guard",
        slot="S10",
        title_fallback="Sunder Guard",
        desc_fallback="Shear apart forged plating and boss toughness on contact. +10% Armor Shred, +15% Toughness Shred.",
        icon="glyph_armor_crack.png",
        rewards=[
            attr_reward("puffish_attributes:armor_shred", 0.10, "multiply_base"),
            attr_reward("puffish_attributes:toughness_shred", 0.15, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t2_whirlwind_edge",
        slot="S11",
        title_fallback="Whirlwind Edge",
        desc_fallback="Unleash blinding twin-arc blade flurries across the melee line. +9% Sword Damage, +15% Sweeping Damage Ratio, +5% Attack Speed.",
        icon="glyph_greatsword.png",
        rewards=[
            attr_reward("puffish_attributes:sword_damage", 0.09, "multiply_base"),
            attr_reward("minecraft:sweeping_damage_ratio", 0.15, "addition"),
            attr_reward("minecraft:attack_speed", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t2_breach_hammer",
        slot="S12",
        title_fallback="Breach Hammer",
        desc_fallback="Heavy war-axes and maces tear cleanly through enchanted defenses. +9% Axe Damage, +7% Mace Damage, +15% Protection Shred.",
        icon="glyph_mace_smash.png",
        rewards=[
            attr_reward("puffish_attributes:axe_damage", 0.09, "multiply_base"),
            attr_reward("puffish_attributes:mace_damage", 0.07, "multiply_base"),
            attr_reward("puffish_attributes:protection_shred", 0.15, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="vanguard_t3_berserker",
        slot="S13",
        title_fallback="Bloodied Berserker",
        desc_fallback="Embrace crimson battle-fury to sustain through relentless offense. +8% Melee Damage, +8% Attack Speed, +5% Life Steal.",
        icon="glyph_blood_fury.png",
        rewards=[
            attr_reward("puffish_attributes:melee_damage", 0.08, "multiply_base"),
            attr_reward("minecraft:attack_speed", 0.08, "multiply_base"),
            attr_reward("puffish_attributes:life_steal", 0.05, "multiply_base"),
            tag_reward("oalgocraft_keystone_berserker"),
        ],
    ),
    skill_node(
        node_id="vanguard_t3_executioner",
        slot="S14",
        title_fallback="Armor Executioner",
        desc_fallback="Deliver decisive, armor-shattering strikes from superior reach. +1.5 Attack Damage, +12% Armor Shred, +20% Toughness Shred, +0.35 Entity Reach.",
        icon="glyph_armor_crack.png",
        rewards=[
            attr_reward("minecraft:attack_damage", 1.5, "addition"),
            attr_reward("puffish_attributes:armor_shred", 0.12, "multiply_base"),
            attr_reward("puffish_attributes:toughness_shred", 0.20, "multiply_base"),
            attr_reward("minecraft:entity_interaction_range", 0.35, "addition"),
            tag_reward("oalgocraft_keystone_executioner"),
        ],
    ),
]

# ---------------------------------------------------------------------------
# 2. SENTINEL — Scutum (Fortified Aegis Crest, -144 deg WNW)
#    S09 -> bridge_alchemist_sentinel (B09) | S10 -> bridge_sentinel_vanguard (B10)
# ---------------------------------------------------------------------------

SENTINEL_NODES: list[SkillNodeSpec] = [
    skill_node(
        node_id="sentinel_t1_shield_point",
        slot="S01",
        title_fallback="Shield Point",
        desc_fallback="Anchor your stance with hardened guard and battle stamina. +1 Armor, +2 Max Health.",
        icon="branch_sentinel.png",
        rewards=[
            attr_reward("minecraft:armor", 1.0, "addition"),
            attr_reward("minecraft:max_health", 2.0, "addition"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_reinforced_rim",
        slot="S02",
        title_fallback="Reinforced Rim",
        desc_fallback="Angled shield flanges turn aside arrows and bolts. +1 Armor, +4% Ranged Resistance.",
        icon="glyph_iron_plate.png",
        rewards=[
            attr_reward("minecraft:armor", 1.0, "addition"),
            attr_reward("puffish_attributes:ranged_resistance", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_plated_boss",
        slot="S03",
        title_fallback="Plated Boss",
        desc_fallback="Dense center steel dampens heavy melee impacts. +1 Armor Toughness, +4% Melee Resistance.",
        icon="glyph_tower_shield.png",
        rewards=[
            attr_reward("minecraft:armor_toughness", 1.0, "addition"),
            attr_reward("puffish_attributes:melee_resistance", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_fortress_heart",
        slot="S04",
        title_fallback="Fortress Heart",
        desc_fallback="Endure punishing sieges with deeper vitality and composure. +2 Max Health, +2% Resistance.",
        icon="glyph_heart_bastion.png",
        rewards=[
            attr_reward("minecraft:max_health", 2.0, "addition"),
            attr_reward("puffish_attributes:resistance", 0.02, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_rooted_stance",
        slot="S05",
        title_fallback="Rooted Stance",
        desc_fallback="Brace against shocks, charges, and blast waves alike. +10% Knockback Resistance, +15% Explosion Knockback Resistance.",
        icon="glyph_anvil_stance.png",
        rewards=[
            attr_reward("minecraft:knockback_resistance", 0.10, "addition"),
            attr_reward("minecraft:explosion_knockback_resistance", 0.15, "addition"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_spiked_buckler",
        slot="S06",
        title_fallback="Spiked Buckler",
        desc_fallback="Punish reckless attackers with jagged rims and forceful shoves. +4% Damage Reflection, +0.4 Attack Knockback.",
        icon="glyph_thorns_aegis.png",
        rewards=[
            attr_reward("puffish_attributes:damage_reflection", 0.04, "multiply_base"),
            attr_reward("minecraft:attack_knockback", 0.4, "addition"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_tempered_steel",
        slot="S07",
        title_fallback="Tempered Steel",
        desc_fallback="Layered mail reinforces both everyday armor and heavy plate. +1 Armor, +1 Armor Toughness.",
        icon="glyph_iron_plate.png",
        rewards=[
            attr_reward("minecraft:armor", 1.0, "addition"),
            attr_reward("minecraft:armor_toughness", 1.0, "addition"),
        ],
    ),
    skill_node(
        node_id="sentinel_t1_deflect_parry",
        slot="S08",
        title_fallback="Deflecting Parry",
        desc_fallback="Read incoming strikes and volleys to blunt their force. +6% Melee Resistance, +6% Ranged Resistance.",
        icon="glyph_tower_shield.png",
        rewards=[
            attr_reward("puffish_attributes:melee_resistance", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:ranged_resistance", 0.06, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="sentinel_t2_warded_bulwark",
        slot="S09",
        title_fallback="Warded Bulwark",
        desc_fallback="Prepare your frame to hold restorative golden shields under fire. +2 Max Health, +2 Max Absorption, +3% Resistance.",
        icon="glyph_heart_bastion.png",
        rewards=[
            attr_reward("minecraft:max_health", 2.0, "addition"),
            attr_reward("minecraft:max_absorption", 2.0, "addition"),
            attr_reward("puffish_attributes:resistance", 0.03, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="sentinel_t2_shield_bash",
        slot="S10",
        title_fallback="Shield Bash",
        desc_fallback="Turn defensive weight into a staggering counterattack. +4% Melee Damage, +0.5 Attack Damage, +15% Knockback.",
        icon="glyph_anvil_stance.png",
        rewards=[
            attr_reward("puffish_attributes:melee_damage", 0.04, "multiply_base"),
            attr_reward("minecraft:attack_damage", 0.5, "addition"),
            attr_reward("puffish_attributes:knockback", 0.15, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="sentinel_t2_adamant_wall",
        slot="S11",
        title_fallback="Adamant Wall",
        desc_fallback="Refuse to yield an inch against titanic boss slams. +2 Armor, +1 Armor Toughness, +10% Knockback Resistance.",
        icon="glyph_iron_plate.png",
        rewards=[
            attr_reward("minecraft:armor", 2.0, "addition"),
            attr_reward("minecraft:armor_toughness", 1.0, "addition"),
            attr_reward("minecraft:knockback_resistance", 0.10, "addition"),
        ],
    ),
    skill_node(
        node_id="sentinel_t2_bastion_thorns",
        slot="S12",
        title_fallback="Bastion Thorns",
        desc_fallback="Return incoming blows in kind while shrugging off concussive blasts. +6% Damage Reflection, +4% Melee Resistance, +15% Explosion Knockback Resistance.",
        icon="glyph_thorns_aegis.png",
        rewards=[
            attr_reward("puffish_attributes:damage_reflection", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:melee_resistance", 0.04, "multiply_base"),
            attr_reward("minecraft:explosion_knockback_resistance", 0.15, "addition"),
        ],
    ),
    skill_node(
        node_id="sentinel_t3_citadel",
        slot="S13",
        title_fallback="Unyielding Citadel",
        desc_fallback="Become a living fortress built to weather Cataclysm and Oblivion. +4 Max Health, +3 Armor, +2 Armor Toughness, +15% Knockback Resistance.",
        icon="glyph_tower_shield.png",
        rewards=[
            attr_reward("minecraft:max_health", 4.0, "addition"),
            attr_reward("minecraft:armor", 3.0, "addition"),
            attr_reward("minecraft:armor_toughness", 2.0, "addition"),
            attr_reward("minecraft:knockback_resistance", 0.15, "addition"),
            tag_reward("oalgocraft_keystone_citadel"),
        ],
    ),
    skill_node(
        node_id="sentinel_t3_retribution",
        slot="S14",
        title_fallback="Thorns of Retribution",
        desc_fallback="Shatter enemy assaults against a reactive, spiked aegis. +8% Damage Reflection, +4% Melee Resistance, +5% Ranged Resistance, +10% Knockback.",
        icon="glyph_thorns_aegis.png",
        rewards=[
            attr_reward("puffish_attributes:damage_reflection", 0.08, "multiply_base"),
            attr_reward("puffish_attributes:melee_resistance", 0.04, "multiply_base"),
            attr_reward("puffish_attributes:ranged_resistance", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:knockback", 0.10, "multiply_base"),
            tag_reward("oalgocraft_keystone_retribution"),
        ],
    ),
]

# ---------------------------------------------------------------------------
# 3. ALCHEMIST — Phiala (Alembic Retort & Condensers, +180 deg W)
#    S09 -> bridge_ranger_alchemist (B08) | S10 -> bridge_alchemist_sentinel (B09)
# ---------------------------------------------------------------------------

ALCHEMIST_NODES: list[SkillNodeSpec] = [
    skill_node(
        node_id="alchemist_t1_cork_seal",
        slot="S01",
        title_fallback="Alembic Awakening",
        desc_fallback="Uncork tonics faster and draw richer restorative potency from every cure. +6% Consuming Speed, +5% Healing.",
        icon="branch_alchemist.png",
        rewards=[
            attr_reward("puffish_attributes:consuming_speed", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:healing", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_herbal_tonic",
        slot="S02",
        title_fallback="Herbal Tonic",
        desc_fallback="Steeped infusions speed natural wound recovery between skirmishes. +8% Natural Regeneration.",
        icon="glyph_vital_leaf.png",
        rewards=[
            attr_reward("puffish_attributes:natural_regeneration", 0.08, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_quick_draught",
        slot="S03",
        title_fallback="Quick Draught",
        desc_fallback="Refined rations and elixirs go down effortlessly on the move. +6% Consuming Speed, +0.5 Stamina.",
        icon="glyph_elixir_vial.png",
        rewards=[
            attr_reward("puffish_attributes:consuming_speed", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:stamina", 0.5, "addition"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_flame_salve",
        slot="S04",
        title_fallback="Flameproof Salve",
        desc_fallback="Cooling unguents quench lingering burns and soothe seared tissue. -12% Burning Time, +5% Healing.",
        icon="glyph_antidote_drop.png",
        rewards=[
            attr_reward("minecraft:burning_time", -0.12, "multiply_base"),
            attr_reward("puffish_attributes:healing", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_field_poultice",
        slot="S05",
        title_fallback="Field Poultice",
        desc_fallback="Botanical compresses bolster constitution on long expeditions. +8% Natural Regeneration, +1 Max Health.",
        icon="glyph_vital_leaf.png",
        rewards=[
            attr_reward("puffish_attributes:natural_regeneration", 0.08, "multiply_base"),
            attr_reward("minecraft:max_health", 1.0, "addition"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_elixir_heart",
        slot="S06",
        title_fallback="Elixir Heart",
        desc_fallback="Alchemical conditioning strengthens your pulse and every healing effect. +6% Healing, +1 Max Health.",
        icon="glyph_golden_chalice.png",
        rewards=[
            attr_reward("puffish_attributes:healing", 0.06, "multiply_base"),
            attr_reward("minecraft:max_health", 1.0, "addition"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_mercury_ward",
        slot="S07",
        title_fallback="Quicksilver Ward",
        desc_fallback="Reactive tinctures disperse hexes and shorten elemental scorching. +4% Magic Resistance, -10% Burning Time.",
        icon="glyph_antidote_drop.png",
        rewards=[
            attr_reward("puffish_attributes:magic_resistance", 0.04, "multiply_base"),
            attr_reward("minecraft:burning_time", -0.10, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t1_pure_distill",
        slot="S08",
        title_fallback="Pure Distillate",
        desc_fallback="Clarified brews absorb swiftly for uninterrupted vitality. +6% Natural Regeneration, +4% Consuming Speed.",
        icon="glyph_transmute_star.png",
        rewards=[
            attr_reward("puffish_attributes:natural_regeneration", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:consuming_speed", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t2_wild_infusion",
        slot="S09",
        title_fallback="Wild Infusion",
        desc_fallback="Share fortifying draughts with loyal beasts while maintaining peak stamina. +6% Consuming Speed, +10% Tamed Resistance, +0.5 Stamina.",
        icon="glyph_elixir_vial.png",
        rewards=[
            attr_reward("puffish_attributes:consuming_speed", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:tamed_resistance", 0.10, "multiply_base"),
            attr_reward("puffish_attributes:stamina", 0.5, "addition"),
        ],
    ),
    skill_node(
        node_id="alchemist_t2_gilded_serum",
        slot="S10",
        title_fallback="Gilded Serum",
        desc_fallback="Distill golden apple essence into higher absorption capacity and grit. +2 Max Absorption, +2% Resistance, +5% Healing.",
        icon="glyph_golden_chalice.png",
        rewards=[
            attr_reward("minecraft:max_absorption", 2.0, "addition"),
            attr_reward("puffish_attributes:resistance", 0.02, "multiply_base"),
            attr_reward("puffish_attributes:healing", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t2_vital_condenser",
        slot="S11",
        title_fallback="Vital Condenser",
        desc_fallback="Concentrate life-restoring vapors for rapid mid-fight recovery. +10% Natural Regeneration, +6% Healing.",
        icon="glyph_vital_leaf.png",
        rewards=[
            attr_reward("puffish_attributes:natural_regeneration", 0.10, "multiply_base"),
            attr_reward("puffish_attributes:healing", 0.06, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t2_aether_alembic",
        slot="S12",
        title_fallback="Aether Alembic",
        desc_fallback="Channel volatile reagents to resist flames and sharpen mystical harm. +4% Magic Resistance, -13% Burning Time, +5% Magic Damage.",
        icon="glyph_transmute_star.png",
        rewards=[
            attr_reward("puffish_attributes:magic_resistance", 0.04, "multiply_base"),
            attr_reward("minecraft:burning_time", -0.13, "multiply_base"),
            attr_reward("puffish_attributes:magic_damage", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="alchemist_t3_panacea",
        slot="S13",
        title_fallback="Elixir of Panacea",
        desc_fallback="Master the restorative magnum opus for enduring health and renewal. +8% Healing, +10% Natural Regeneration, +2 Max Health.",
        icon="glyph_golden_chalice.png",
        rewards=[
            attr_reward("puffish_attributes:healing", 0.08, "multiply_base"),
            attr_reward("puffish_attributes:natural_regeneration", 0.10, "multiply_base"),
            attr_reward("minecraft:max_health", 2.0, "addition"),
            tag_reward("oalgocraft_keystone_panacea"),
        ],
    ),
    skill_node(
        node_id="alchemist_t3_transmutation",
        slot="S14",
        title_fallback="Grand Transmutation",
        desc_fallback="Alchemize radiant wards and volatile arcane catalysts in unison. +2 Max Absorption, +3% Resistance, +5% Magic Damage.",
        icon="glyph_transmute_star.png",
        rewards=[
            attr_reward("minecraft:max_absorption", 2.0, "addition"),
            attr_reward("puffish_attributes:resistance", 0.03, "multiply_base"),
            attr_reward("puffish_attributes:magic_damage", 0.05, "multiply_base"),
            tag_reward("oalgocraft_keystone_transmutation"),
        ],
    ),
]

# ---------------------------------------------------------------------------
# 4. RANGER — Sagitta (Drawn Recurve Bow & Arrow, +144 deg WSW)
#    S09 -> bridge_arcanist_ranger (B07) | S10 -> bridge_ranger_alchemist (B08)
# ---------------------------------------------------------------------------

RANGER_NODES: list[SkillNodeSpec] = [
    skill_node(
        node_id="ranger_t1_arrow_nock",
        slot="S01",
        title_fallback="Arrow Nock",
        desc_fallback="Steady your draw for harder-hitting, flatter-flying shots. +5% Ranged Damage, +5% Bow Projectile Speed.",
        icon="branch_ranger.png",
        rewards=[
            attr_reward("puffish_attributes:ranged_damage", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:bow_projectile_speed", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_taut_string",
        slot="S02",
        title_fallback="Taut Bowstring",
        desc_fallback="High-tension cords propel arrows and crossbow bolts downrange. +5% Bow Projectile Speed, +10% Crossbow Projectile Speed.",
        icon="glyph_recurve_bow.png",
        rewards=[
            attr_reward("puffish_attributes:bow_projectile_speed", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:crossbow_projectile_speed", 0.10, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_keen_sight",
        slot="S03",
        title_fallback="Hawk's Sight",
        desc_fallback="Spot vitals from cover before your quarry hears a rustle. +5% Ranged Damage, +5% Stealth.",
        icon="glyph_hawk_eye.png",
        rewards=[
            attr_reward("puffish_attributes:ranged_damage", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:stealth", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_wind_stride",
        slot="S04",
        title_fallback="Wind Stride",
        desc_fallback="Light footwork keeps you ahead of pursuing blades. +2% Movement Speed, +3% Sprinting Speed.",
        icon="glyph_shadow_cloak.png",
        rewards=[
            attr_reward("minecraft:movement_speed", 0.02, "multiply_base"),
            attr_reward("puffish_attributes:sprinting_speed", 0.03, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_pack_bond",
        slot="S05",
        title_fallback="Pack Bond",
        desc_fallback="Train tamed companions to strike fiercely and endure longer hunts. +10% Tamed Damage, +8% Tamed Resistance.",
        icon="glyph_wolf_fang.png",
        rewards=[
            attr_reward("puffish_attributes:tamed_damage", 0.10, "multiply_base"),
            attr_reward("puffish_attributes:tamed_resistance", 0.08, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_sure_footing",
        slot="S06",
        title_fallback="Sure Footing",
        desc_fallback="Vault rocky ledges and cushion sudden drops across rugged terrain. +1.0 Safe Fall Distance, +8% Fall Reduction, +4% Jump.",
        icon="glyph_shadow_cloak.png",
        rewards=[
            attr_reward("minecraft:safe_fall_distance", 1.0, "addition"),
            attr_reward("puffish_attributes:fall_reduction", 0.08, "multiply_base"),
            attr_reward("puffish_attributes:jump", 0.04, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_heavy_quarrel",
        slot="S07",
        title_fallback="Heavy Quarrel",
        desc_fallback="Weighted broadheads punch cleanly through mid-range targets. +5% Ranged Damage, +10% Crossbow Projectile Speed.",
        icon="glyph_crossbow_bolt.png",
        rewards=[
            attr_reward("puffish_attributes:ranged_damage", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:crossbow_projectile_speed", 0.10, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t1_silent_prowl",
        slot="S08",
        title_fallback="Silent Prowl",
        desc_fallback="Glide crouched through shadows without alerting nearby foes. +8% Stealth, +10% Sneaking Speed.",
        icon="glyph_shadow_cloak.png",
        rewards=[
            attr_reward("puffish_attributes:stealth", 0.08, "multiply_base"),
            attr_reward("minecraft:sneaking_speed", 0.10, "addition"),
        ],
    ),
    skill_node(
        node_id="ranger_t2_sky_skewer",
        slot="S09",
        title_fallback="Sky Skewer",
        desc_fallback="Master high-velocity spears, arrows, and evasive skirmishing. +15% Trident Damage, +10% Bow Projectile Speed, +3% Ranged Resistance.",
        icon="glyph_hawk_eye.png",
        rewards=[
            attr_reward("puffish_attributes:trident_damage", 0.15, "multiply_base"),
            attr_reward("puffish_attributes:bow_projectile_speed", 0.10, "multiply_base"),
            attr_reward("puffish_attributes:ranged_resistance", 0.03, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t2_stalker_pack",
        slot="S10",
        title_fallback="Stalker's Pack",
        desc_fallback="Coordinate swift mounted pursuits alongside ferocious beasts. +12% Tamed Damage, +5% Mount Speed, +7% Fall Reduction.",
        icon="glyph_wolf_fang.png",
        rewards=[
            attr_reward("puffish_attributes:tamed_damage", 0.12, "multiply_base"),
            attr_reward("puffish_attributes:mount_speed", 0.05, "multiply_base"),
            attr_reward("puffish_attributes:fall_reduction", 0.07, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t2_piercing_volley",
        slot="S11",
        title_fallback="Piercing Volley",
        desc_fallback="Armor-piercing bolts and arrows punch past enchanted wards. +8% Ranged Damage, +15% Crossbow Projectile Speed, +5% Protection Shred.",
        icon="glyph_crossbow_bolt.png",
        rewards=[
            attr_reward("puffish_attributes:ranged_damage", 0.08, "multiply_base"),
            attr_reward("puffish_attributes:crossbow_projectile_speed", 0.15, "multiply_base"),
            attr_reward("puffish_attributes:protection_shred", 0.05, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t2_phantom_veil",
        slot="S12",
        title_fallback="Phantom Veil",
        desc_fallback="Vanish from hostile sightlines and reposition at blistering pace. +7% Stealth, +2% Movement Speed, +3% Sprinting Speed.",
        icon="glyph_shadow_cloak.png",
        rewards=[
            attr_reward("puffish_attributes:stealth", 0.07, "multiply_base"),
            attr_reward("minecraft:movement_speed", 0.02, "multiply_base"),
            attr_reward("puffish_attributes:sprinting_speed", 0.03, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="ranger_t3_deadeye",
        slot="S13",
        title_fallback="Deadeye Sovereign",
        desc_fallback="Loose unerring, high-velocity volleys that shred fortified targets. +12% Ranged Damage, +10% Bow Projectile Speed, +10% Protection Shred.",
        icon="glyph_recurve_bow.png",
        rewards=[
            attr_reward("puffish_attributes:ranged_damage", 0.12, "multiply_base"),
            attr_reward("puffish_attributes:bow_projectile_speed", 0.10, "multiply_base"),
            attr_reward("puffish_attributes:protection_shred", 0.10, "multiply_base"),
            tag_reward("oalgocraft_keystone_deadeye"),
        ],
    ),
    skill_node(
        node_id="ranger_t3_beastlord",
        slot="S14",
        title_fallback="Wild Beastlord",
        desc_fallback="Lead an apex pack from the shadows with unmatched ferocity. +18% Tamed Damage, +12% Tamed Resistance, +5% Stealth.",
        icon="glyph_wolf_fang.png",
        rewards=[
            attr_reward("puffish_attributes:tamed_damage", 0.18, "multiply_base"),
            attr_reward("puffish_attributes:tamed_resistance", 0.12, "multiply_base"),
            attr_reward("puffish_attributes:stealth", 0.05, "multiply_base"),
            tag_reward("oalgocraft_keystone_beastlord"),
        ],
    ),
]

# ---------------------------------------------------------------------------
# 5. ARCANIST — Arcanum (Astral Caduceus & Hexagram, +108 deg SSW)
#    S09 -> bridge_scholar_arcanist (B06) | S10 -> bridge_arcanist_ranger (B07)
#    Backbone S01 -> S03 -> S04 -> S06 -> S10 uses universal Puffish magic attrs
#    so bridge_arcanist_ranger stays connected even if irons_spellbooks is absent;
#    all irons_spellbooks:* nodes explicitly declare required_mods=[ISS_MOD_ID].
# ---------------------------------------------------------------------------

ARCANIST_NODES: list[SkillNodeSpec] = [
    skill_node(
        node_id="arcanist_t1_ley_seed",
        slot="S01",
        title_fallback="Ley Seed",
        desc_fallback="Attune your spirit to ambient ley currents and arcane wards. +4% Magic Damage, +2% Magic Resistance.",
        icon="branch_arcanist.png",
        rewards=[
            attr_reward("puffish_attributes:magic_damage", 0.04, "multiply_base"),
            attr_reward("puffish_attributes:magic_resistance", 0.02, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="arcanist_t1_mana_vessel",
        slot="S02",
        title_fallback="Mana Vessel",
        desc_fallback="Expand your inner reservoir to sustain repeated incantations. +30 Max Mana, +6% Mana Regen.",
        icon="glyph_mana_crystal.png",
        rewards=[
            attr_reward("irons_spellbooks:max_mana", 30.0, "addition"),
            attr_reward("irons_spellbooks:mana_regen", 0.06, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t1_arcane_spark",
        slot="S03",
        title_fallback="Arcane Spark",
        desc_fallback="Unravel opposing wards while tempering your own astral shell. +6% Magic Resistance Shred, +3% Magic Resistance.",
        icon="glyph_arcane_orb.png",
        rewards=[
            attr_reward("puffish_attributes:magic_resistance_shred", 0.06, "multiply_base"),
            attr_reward("puffish_attributes:magic_resistance", 0.03, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="arcanist_t1_ley_nexus",
        slot="S04",
        title_fallback="Ley Conjunction",
        desc_fallback="Harmonize offensive channeling with protective runes. +2% Magic Damage, +3% Magic Resistance.",
        icon="glyph_arcane_orb.png",
        rewards=[
            attr_reward("puffish_attributes:magic_damage", 0.02, "multiply_base"),
            attr_reward("puffish_attributes:magic_resistance", 0.03, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="arcanist_t1_font_flow",
        slot="S05",
        title_fallback="Font of Flow",
        desc_fallback="Deepen your mana wellspring for prolonged arcane duels. +40 Max Mana, +6% Mana Regen.",
        icon="glyph_mana_crystal.png",
        rewards=[
            attr_reward("irons_spellbooks:max_mana", 40.0, "addition"),
            attr_reward("irons_spellbooks:mana_regen", 0.06, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t1_aether_pierce",
        slot="S06",
        title_fallback="Aether Pierce",
        desc_fallback="Condense spellcraft into needles that bore past magic immunity. +9% Magic Resistance Shred.",
        icon="glyph_void_sigil.png",
        rewards=[
            attr_reward("puffish_attributes:magic_resistance_shred", 0.09, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="arcanist_t1_swift_chant",
        slot="S07",
        title_fallback="Swift Incantation",
        desc_fallback="Trim verbal syllables to weave spells with crisp cadence. +5% Cast Time Reduction, +4% Cooldown Reduction.",
        icon="glyph_spell_haste.png",
        rewards=[
            attr_reward("irons_spellbooks:cast_time_reduction", 0.05, "multiply_base"),
            attr_reward("irons_spellbooks:cooldown_reduction", 0.04, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t1_astral_step",
        slot="S08",
        title_fallback="Astral Stride",
        desc_fallback="Glide effortlessly while channeling empowered spells. +15% Casting Move Speed, +4% Spell Power.",
        icon="glyph_spell_haste.png",
        rewards=[
            attr_reward("irons_spellbooks:casting_movespeed", 0.15, "multiply_base"),
            attr_reward("irons_spellbooks:spell_power", 0.04, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t2_star_wellspring",
        slot="S09",
        title_fallback="Starlit Wellspring",
        desc_fallback="Draw inexhaustible starlight into a vast, warded mana reserve. +60 Max Mana, +10% Mana Regen, +8% Spell Resist.",
        icon="glyph_mana_crystal.png",
        rewards=[
            attr_reward("irons_spellbooks:max_mana", 60.0, "addition"),
            attr_reward("irons_spellbooks:mana_regen", 0.10, "multiply_base"),
            attr_reward("irons_spellbooks:spell_resist", 0.08, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t2_runic_breach",
        slot="S10",
        title_fallback="Runic Breach",
        desc_fallback="Shatter mystical barriers to open enemies to spells and enchanted volleys. +4% Magic Damage, +10% Magic Resistance Shred.",
        icon="glyph_void_sigil.png",
        rewards=[
            attr_reward("puffish_attributes:magic_damage", 0.04, "multiply_base"),
            attr_reward("puffish_attributes:magic_resistance_shred", 0.10, "multiply_base"),
        ],
    ),
    skill_node(
        node_id="arcanist_t2_prismatic_focus",
        slot="S11",
        title_fallback="Prismatic Focus",
        desc_fallback="Refract spell power cleanly while deflecting rival sorcery. +6% Spell Power, +6% Cast Time Reduction, +8% Spell Resist.",
        icon="glyph_elemental_triad.png",
        rewards=[
            attr_reward("irons_spellbooks:spell_power", 0.06, "multiply_base"),
            attr_reward("irons_spellbooks:cast_time_reduction", 0.06, "multiply_base"),
            attr_reward("irons_spellbooks:spell_resist", 0.08, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t2_occult_covenant",
        slot="S12",
        title_fallback="Occult Covenant",
        desc_fallback="Bind formidable arcane summons and keep mobile mid-ritual. +20% Summon Damage, +5% Cooldown Reduction, +10% Casting Move Speed.",
        icon="glyph_void_sigil.png",
        rewards=[
            attr_reward("irons_spellbooks:summon_damage", 0.20, "multiply_base"),
            attr_reward("irons_spellbooks:cooldown_reduction", 0.05, "multiply_base"),
            attr_reward("irons_spellbooks:casting_movespeed", 0.10, "multiply_base"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t3_archmage",
        slot="S13",
        title_fallback="Elemental Archmage",
        desc_fallback="Command the primal triad of flame, frost, and storm from an overflowing mana sea. +60 Max Mana, +10% Spell Power, +12% Fire, Ice & Lightning Spell Power.",
        icon="glyph_elemental_triad.png",
        rewards=[
            attr_reward("irons_spellbooks:max_mana", 60.0, "addition"),
            attr_reward("irons_spellbooks:spell_power", 0.10, "multiply_base"),
            attr_reward("irons_spellbooks:fire_spell_power", 0.12, "multiply_base"),
            attr_reward("irons_spellbooks:ice_spell_power", 0.12, "multiply_base"),
            attr_reward("irons_spellbooks:lightning_spell_power", 0.12, "multiply_base"),
            tag_reward("oalgocraft_keystone_archmage"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
    skill_node(
        node_id="arcanist_t3_spellweaver",
        slot="S14",
        title_fallback="Void Spellweaver",
        desc_fallback="Weave forbidden rituals and summoned legions in rapid succession. +5% Cooldown Reduction, +5% Cast Time Reduction, +6% Mana Regen, +10% Summon Damage, +12% Blood, Ender & Eldritch Spell Power.",
        icon="glyph_void_sigil.png",
        rewards=[
            attr_reward("irons_spellbooks:cooldown_reduction", 0.05, "multiply_base"),
            attr_reward("irons_spellbooks:cast_time_reduction", 0.05, "multiply_base"),
            attr_reward("irons_spellbooks:mana_regen", 0.06, "multiply_base"),
            attr_reward("irons_spellbooks:summon_damage", 0.10, "multiply_base"),
            attr_reward("irons_spellbooks:blood_spell_power", 0.12, "multiply_base"),
            attr_reward("irons_spellbooks:ender_spell_power", 0.12, "multiply_base"),
            attr_reward("irons_spellbooks:eldritch_spell_power", 0.12, "multiply_base"),
            tag_reward("oalgocraft_keystone_spellweaver"),
        ],
        required_mods=[ISS_MOD_ID],
    ),
]

COMBAT_BRANCHES: dict[str, list[SkillNodeSpec]] = {
    "vanguard": VANGUARD_NODES,
    "sentinel": SENTINEL_NODES,
    "alchemist": ALCHEMIST_NODES,
    "ranger": RANGER_NODES,
    "arcanist": ARCANIST_NODES,
}

__all__ = [
    "ALCHEMIST_NODES",
    "ARCANIST_NODES",
    "COMBAT_BRANCHES",
    "RANGER_NODES",
    "SENTINEL_NODES",
    "VANGUARD_NODES",
]
