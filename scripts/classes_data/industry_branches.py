"""Industry, Craft & Discovery skill branches for OalgoCraft's 10-Branch Constellation Tree.

Owned by w10-branch-ind. Defines the 5 East-hemisphere branches:
  1. engineer  (-72 deg NNE, Copper #E08E45)    — Machina (Clockwork Flywheel & Twin Pistons)
  2. miner     (-36 deg ENE, Slate/Gold #D4C36A) — Fossor  (Great Pickaxe & Crystal Veins)
  3. explorer  (  0 deg E,   Rose/Coral #F07C9C) — Vela    (Winged Compass Rose)
  4. artisan   (+36 deg ESE, Teal #48C9B0)       — Faber   (Master Anvil & Faceted Prism)
  5. scholar   (+72 deg SSE, Sky Cyan #6ECBF5)   — Codex   (Open Grimoire & Astrolabe)

All 70 nodes conform to:
  - w10_puffish_audit.md   (canonical MC 26.4 unprefixed attributes, valid ops, ISS mod-gating)
  - w10_economy_spec.md    (§5.2 disjoint w10-branch-ind attribute cap column, 22 pts/branch)
  - w10_tree_arch.md       (§3-§4 slot S01..S14 geometry bindings, §7 canonical icon library)
  - scripts/classes_data/__init__.py (SkillNodeSpec / skill_node contract)
"""
from __future__ import annotations

from classes_data import (
    ISS_MOD_ID,
    SkillNodeSpec,
    attr_reward,
    skill_node,
    tag_reward,
)

INDUSTRY_BRANCHES: dict[str, list[SkillNodeSpec]] = {
    # =========================================================================
    # 1. ENGINEER (-72 deg NNE, Copper #E08E45) — Machina
    #    Block reach, kinetic break/mining speed, factory stamina & reinforced gear.
    #    S09 -> bridge_vanguard_engineer (Battlesmith's Temper)
    #    S10 -> bridge_engineer_miner    (Kinetic Bore)
    # =========================================================================
    "engineer": [
        skill_node(
            node_id="engineer_t1_drive_axle",
            slot="S01",
            title_fallback="Drive Axle",
            desc_fallback="Extend your kinetic reach across workshops and machines. +0.25 Block Reach, +2% Block Break Speed.",
            icon="branch_engineer.png",
            rewards=[
                attr_reward("minecraft:block_interaction_range", 0.25, "addition"),
                attr_reward("minecraft:block_break_speed", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_cog_torque",
            slot="S02",
            title_fallback="Cog Torque",
            desc_fallback="Geared leverage accelerates dismantling blocks and casings. +2% Breaking Speed.",
            icon="glyph_brass_cog.png",
            rewards=[
                attr_reward("puffish_attributes:breaking_speed", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_greased_bearings",
            slot="S03",
            title_fallback="Greased Bearings",
            desc_fallback="Low-friction motion conserves effort during long factory builds. +0.20 Stamina.",
            icon="glyph_steam_turbine.png",
            rewards=[
                attr_reward("puffish_attributes:stamina", 0.20, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_flywheel_cadence",
            slot="S04",
            title_fallback="Flywheel Cadence",
            desc_fallback="Steady momentum carries you swiftly across catwalks and scaffolding. +2% Sprinting Speed, +0.05 Sneaking Speed.",
            icon="glyph_brass_cog.png",
            rewards=[
                attr_reward("puffish_attributes:sprinting_speed", 0.02, "multiply_base"),
                attr_reward("minecraft:sneaking_speed", 0.05, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_earthmover_scoop",
            slot="S05",
            title_fallback="Earthmover Scoop",
            desc_fallback="Clear foundations and site trenches with mechanical rhythm. +4% Shovel Speed.",
            icon="glyph_kinetic_piston.png",
            rewards=[
                attr_reward("puffish_attributes:shovel_speed", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_gearbox_leverage",
            slot="S06",
            title_fallback="Gearbox Leverage",
            desc_fallback="Articulated joints place shafts, pipes, and conduits further out. +0.25 Block Reach.",
            icon="glyph_wrench_reach.png",
            rewards=[
                attr_reward("minecraft:block_interaction_range", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_hydraulic_piston",
            slot="S07",
            title_fallback="Hydraulic Piston",
            desc_fallback="Pressurized rams bite cleanly through heavy stone and alloy frames. +3% Block Break Speed.",
            icon="glyph_kinetic_piston.png",
            rewards=[
                attr_reward("minecraft:block_break_speed", 0.03, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="engineer_t1_sealed_conduit",
            slot="S08",
            title_fallback="Sealed Conduit",
            desc_fallback="Watertight brass housings keep work brisk beneath reservoirs. +0.15 Submerged Mining Speed.",
            icon="glyph_steam_turbine.png",
            rewards=[
                attr_reward("minecraft:submerged_mining_speed", 0.15, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t2_blast_casing",
            slot="S09",
            title_fallback="Blast Casing",
            desc_fallback="Riveted boiler plating absorbs shockwaves and factory hazards. +1 Armor, +10% Explosion Knockback Resistance.",
            icon="glyph_anvil_stance.png",
            rewards=[
                attr_reward("minecraft:armor", 1.0, "addition"),
                attr_reward("minecraft:explosion_knockback_resistance", 0.10, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t2_rotary_borehead",
            slot="S10",
            title_fallback="Rotary Borehead",
            desc_fallback="Spinning carbide teeth chew smoothly through rock and assembly lines. +4% Mining Speed, +4% Breaking Speed.",
            icon="glyph_bedrock_drill.png",
            rewards=[
                attr_reward("puffish_attributes:mining_speed", 0.04, "multiply_base"),
                attr_reward("puffish_attributes:breaking_speed", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="engineer_t2_precision_gantry",
            slot="S11",
            title_fallback="Precision Gantry",
            desc_fallback="Calibrated rigs extend reach, ease repairs, and steady footing on rough floors. +0.25 Block Reach, -4% Anvil Repair Cost, +0.10 Movement Efficiency.",
            icon="glyph_wrench_reach.png",
            rewards=[
                attr_reward("minecraft:block_interaction_range", 0.25, "addition"),
                attr_reward("puffish_attributes:repair_cost", -0.04, "multiply_base"),
                attr_reward("minecraft:movement_efficiency", 0.10, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t2_steam_governor",
            slot="S12",
            title_fallback="Steam Governor",
            desc_fallback="Balanced steam pressure drives brisk workshop pace and crisp tool work. +2% Movement Speed, +0.5 Mining Efficiency, +0.15 Stamina.",
            icon="glyph_steam_turbine.png",
            rewards=[
                attr_reward("minecraft:movement_speed", 0.02, "multiply_base"),
                attr_reward("minecraft:mining_efficiency", 0.5, "addition"),
                attr_reward("puffish_attributes:stamina", 0.15, "addition"),
            ],
        ),
        skill_node(
            node_id="engineer_t3_kinetic_master",
            slot="S13",
            title_fallback="Kinetic Master",
            desc_fallback="Command the entire factory floor with effortless reach and tireless torque. +0.5 Block Reach, +5% Block Break Speed, +0.25 Stamina.",
            icon="glyph_wrench_reach.png",
            rewards=[
                attr_reward("minecraft:block_interaction_range", 0.5, "addition"),
                attr_reward("minecraft:block_break_speed", 0.05, "multiply_base"),
                attr_reward("puffish_attributes:stamina", 0.25, "addition"),
                tag_reward("oalgocraft_keystone_kinetic_master"),
            ],
        ),
        skill_node(
            node_id="engineer_t3_grand_automaton",
            slot="S14",
            title_fallback="Grand Automaton",
            desc_fallback="Clockwork overdrive turns excavation and assembly into seamless motion. +4% Mining Speed, +4% Breaking Speed, +0.10 Step Height.",
            icon="glyph_overclock_core.png",
            rewards=[
                attr_reward("puffish_attributes:mining_speed", 0.04, "multiply_base"),
                attr_reward("puffish_attributes:breaking_speed", 0.04, "multiply_base"),
                attr_reward("minecraft:step_height", 0.10, "addition"),
                tag_reward("oalgocraft_keystone_grand_automaton"),
            ],
        ),
    ],
    # =========================================================================
    # 2. MINER (-36 deg ENE, Slate/Gold #D4C36A) — Fossor
    #    Ore fortune, pickaxe/deepslate speed, fall/lava/underwater cavern safety.
    #    S09 -> bridge_engineer_miner (Kinetic Bore)
    #    S10 -> bridge_miner_explorer (Deep Spelunker)
    # =========================================================================
    "miner": [
        skill_node(
            node_id="miner_t1_iron_haft",
            slot="S01",
            title_fallback="Iron Haft",
            desc_fallback="Balanced pickaxe shafts deliver sharper blows into stone and ore. +4% Pickaxe Speed.",
            icon="branch_miner.png",
            rewards=[
                attr_reward("puffish_attributes:pickaxe_speed", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="miner_t1_steady_swing",
            slot="S02",
            title_fallback="Steady Swing",
            desc_fallback="Practiced cadence cuts through long branch-mining tunnels faster. +3% Mining Speed.",
            icon="glyph_ore_pickaxe.png",
            rewards=[
                attr_reward("puffish_attributes:mining_speed", 0.03, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="miner_t1_tunnel_grip",
            slot="S03",
            title_fallback="Tunnel Grip",
            desc_fallback="Choke up on the handle for extra bite against tough strata. +0.5 Mining Efficiency.",
            icon="glyph_bedrock_drill.png",
            rewards=[
                attr_reward("minecraft:mining_efficiency", 0.5, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t1_excavator_hub",
            slot="S04",
            title_fallback="Excavator Hub",
            desc_fallback="Clear gravel, clay, and cave-ins without tiring underground. +4% Shovel Speed, +0.25 Stamina.",
            icon="glyph_ore_pickaxe.png",
            rewards=[
                attr_reward("puffish_attributes:shovel_speed", 0.04, "multiply_base"),
                attr_reward("puffish_attributes:stamina", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t1_deepslate_edge",
            slot="S05",
            title_fallback="Deepslate Edge",
            desc_fallback="Hardened pick points split stubborn deepslate and basalt veins. +4% Pickaxe Speed.",
            icon="glyph_bedrock_drill.png",
            rewards=[
                attr_reward("puffish_attributes:pickaxe_speed", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="miner_t1_cavern_footing",
            slot="S06",
            title_fallback="Cavern Footing",
            desc_fallback="Cleated boots cushion drops and hold firm across mud and soul soil. +5% Fall Reduction, +0.10 Movement Efficiency.",
            icon="glyph_lantern_helm.png",
            rewards=[
                attr_reward("puffish_attributes:fall_reduction", 0.05, "multiply_base"),
                attr_reward("minecraft:movement_efficiency", 0.10, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t1_crystal_vein",
            slot="S07",
            title_fallback="Crystal Vein",
            desc_fallback="Follow shimmering mineral seams while shrugging off deep magma sparks. +3% Mining Speed, -5% Burning Time.",
            icon="glyph_crystal_vein.png",
            rewards=[
                attr_reward("puffish_attributes:mining_speed", 0.03, "multiply_base"),
                attr_reward("minecraft:burning_time", -0.05, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="miner_t1_aquifer_lungs",
            slot="S08",
            title_fallback="Aquifer Lungs",
            desc_fallback="Hold your breath and quarry cleanly through flooded underground pockets. +1.0 Oxygen Bonus, +0.20 Submerged Mining Speed.",
            icon="glyph_lantern_helm.png",
            rewards=[
                attr_reward("minecraft:oxygen_bonus", 1.0, "addition"),
                attr_reward("minecraft:submerged_mining_speed", 0.20, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t2_pneumatic_pick",
            slot="S09",
            title_fallback="Pneumatic Pick",
            desc_fallback="Percussive strike geometry pairs seamlessly with kinetic excavation gear. +6% Pickaxe Speed, +0.5 Mining Efficiency.",
            icon="glyph_bedrock_drill.png",
            rewards=[
                attr_reward("puffish_attributes:pickaxe_speed", 0.06, "multiply_base"),
                attr_reward("minecraft:mining_efficiency", 0.5, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t2_abyssal_harness",
            slot="S10",
            title_fallback="Abyssal Harness",
            desc_fallback="Rappelling straps and dive gear protect you in vertical chasms. +10% Fall Reduction, +1.0 Safe Fall Distance, +1.0 Oxygen Bonus.",
            icon="glyph_lantern_helm.png",
            rewards=[
                attr_reward("puffish_attributes:fall_reduction", 0.10, "multiply_base"),
                attr_reward("minecraft:safe_fall_distance", 1.0, "addition"),
                attr_reward("minecraft:oxygen_bonus", 1.0, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t2_geode_prospect",
            slot="S11",
            title_fallback="Geode Prospector",
            desc_fallback="Extract pristine gems quietly without waking nearby cavern dwellers. +1 Fortune, +5% Stealth.",
            icon="glyph_fortune_gem.png",
            rewards=[
                attr_reward("puffish_attributes:fortune", 1.0, "addition"),
                attr_reward("puffish_attributes:stealth", 0.05, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="miner_t2_sunken_delver",
            slot="S12",
            title_fallback="Sunken Delver",
            desc_fallback="Mine sunken ruins and underwater aquifers at full stride. +0.25 Submerged Mining Speed, +5% Swim Speed, +0.10 Water Movement Efficiency.",
            icon="glyph_crystal_vein.png",
            rewards=[
                attr_reward("minecraft:submerged_mining_speed", 0.25, "addition"),
                attr_reward("neoforge:swim_speed", 0.05, "multiply_base"),
                attr_reward("minecraft:water_movement_efficiency", 0.10, "addition"),
            ],
        ),
        skill_node(
            node_id="miner_t3_motherlode",
            slot="S13",
            title_fallback="Motherlode",
            desc_fallback="Cleave rich ore hearts with unmatched precision and bountiful yield. +1 Fortune, +4% Mining Speed, +0.25 Block Reach.",
            icon="glyph_fortune_gem.png",
            rewards=[
                attr_reward("puffish_attributes:fortune", 1.0, "addition"),
                attr_reward("puffish_attributes:mining_speed", 0.04, "multiply_base"),
                attr_reward("minecraft:block_interaction_range", 0.25, "addition"),
                tag_reward("oalgocraft_keystone_motherlode"),
            ],
        ),
        skill_node(
            node_id="miner_t3_worldbreaker",
            slot="S14",
            title_fallback="Worldbreaker",
            desc_fallback="Carve colossal caverns through the hardest deep-world strata in seconds. +6% Pickaxe Speed, +0.75 Mining Efficiency, +4% Block Break Speed.",
            icon="glyph_bedrock_drill.png",
            rewards=[
                attr_reward("puffish_attributes:pickaxe_speed", 0.06, "multiply_base"),
                attr_reward("minecraft:mining_efficiency", 0.75, "addition"),
                attr_reward("minecraft:block_break_speed", 0.04, "multiply_base"),
                tag_reward("oalgocraft_keystone_worldbreaker"),
            ],
        ),
    ],
    # =========================================================================
    # 3. EXPLORER (0 deg E, Rose/Coral #F07C9C) — Vela
    #    Movement/sprint/mount/swim speed, step height, jump, fall mitigation & stealth.
    #    S09 -> bridge_miner_explorer   (Deep Spelunker)
    #    S10 -> bridge_explorer_artisan (Wayfarer's Guild)
    # =========================================================================
    "explorer": [
        skill_node(
            node_id="explorer_t1_compass_bearing",
            slot="S01",
            title_fallback="Compass Bearing",
            desc_fallback="Set a brisk expedition pace across uncharted biomes. +2% Sprinting Speed, +0.25 Stamina.",
            icon="branch_explorer.png",
            rewards=[
                attr_reward("puffish_attributes:sprinting_speed", 0.02, "multiply_base"),
                attr_reward("puffish_attributes:stamina", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_trailblazer",
            slot="S02",
            title_fallback="Trailblazer",
            desc_fallback="Cross soul sand, marsh mud, and tangled wilds without losing momentum. +0.10 Movement Efficiency.",
            icon="glyph_winged_boot.png",
            rewards=[
                attr_reward("minecraft:movement_efficiency", 0.10, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_soft_tread",
            slot="S03",
            title_fallback="Soft Tread",
            desc_fallback="Slip past dungeon sentries with a light, quiet stride. +5% Stealth, +0.05 Sneaking Speed.",
            icon="glyph_shadow_cloak.png",
            rewards=[
                attr_reward("puffish_attributes:stealth", 0.05, "multiply_base"),
                attr_reward("minecraft:sneaking_speed", 0.05, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_true_north",
            slot="S04",
            title_fallback="True North",
            desc_fallback="Long-legged travel conditioning quickens every step you take. +2% Movement Speed.",
            icon="glyph_compass_rose.png",
            rewards=[
                attr_reward("minecraft:movement_speed", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_cliff_spring",
            slot="S05",
            title_fallback="Cliff Spring",
            desc_fallback="Vault rocky ridges and absorb steeper drops cleanly. +4% Jump, +0.5 Safe Fall Distance.",
            icon="glyph_feather_fall.png",
            rewards=[
                attr_reward("puffish_attributes:jump", 0.04, "multiply_base"),
                attr_reward("minecraft:safe_fall_distance", 0.5, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_stirrup_mastery",
            slot="S06",
            title_fallback="Stirrup Mastery",
            desc_fallback="Guide steeds and winged mounts into a smoother, faster gallop. +10% Mount Speed.",
            icon="glyph_saddle_spur.png",
            rewards=[
                attr_reward("puffish_attributes:mount_speed", 0.10, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_current_glider",
            slot="S07",
            title_fallback="Current Glider",
            desc_fallback="Slice through rivers and ocean trenches with minimal drag. +10% Swim Speed, +0.15 Water Movement Efficiency.",
            icon="glyph_trident_tide.png",
            rewards=[
                attr_reward("neoforge:swim_speed", 0.10, "multiply_base"),
                attr_reward("minecraft:water_movement_efficiency", 0.15, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t1_horizon_stride",
            slot="S08",
            title_fallback="Horizon Stride",
            desc_fallback="Fresh air and steady marching keep both pace and recovery high. +2% Sprinting Speed, +2% Natural Regeneration.",
            icon="glyph_winged_boot.png",
            rewards=[
                attr_reward("puffish_attributes:sprinting_speed", 0.02, "multiply_base"),
                attr_reward("puffish_attributes:natural_regeneration", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="explorer_t2_tidecaller",
            slot="S09",
            title_fallback="Tidecaller",
            desc_fallback="Conquer ocean monuments and deep flooded rifts with sea-born grace. +15% Swim Speed, +0.15 Water Movement Efficiency, +1.5 Oxygen Bonus.",
            icon="glyph_trident_tide.png",
            rewards=[
                attr_reward("neoforge:swim_speed", 0.15, "multiply_base"),
                attr_reward("minecraft:water_movement_efficiency", 0.15, "addition"),
                attr_reward("minecraft:oxygen_bonus", 1.5, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t2_caravan_outrider",
            slot="S10",
            title_fallback="Caravan Outrider",
            desc_fallback="Outrun night patrols on horseback and spot hidden cache glints. +15% Mount Speed, +0.25 Luck.",
            icon="glyph_saddle_spur.png",
            rewards=[
                attr_reward("puffish_attributes:mount_speed", 0.15, "multiply_base"),
                attr_reward("minecraft:luck", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t2_skyward_draft",
            slot="S11",
            title_fallback="Skyward Draft",
            desc_fallback="Ride high-altitude updrafts across Aether islands and mountain peaks. +10% Fall Reduction, +1.0 Safe Fall Distance, +4% Jump.",
            icon="glyph_feather_fall.png",
            rewards=[
                attr_reward("puffish_attributes:fall_reduction", 0.10, "multiply_base"),
                attr_reward("minecraft:safe_fall_distance", 1.0, "addition"),
                attr_reward("puffish_attributes:jump", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="explorer_t2_pathfinder_vigil",
            slot="S12",
            title_fallback="Pathfinder's Vigil",
            desc_fallback="Navigate hostile dimensions unseen over any treacherous terrain. +5% Stealth, +0.05 Sneaking Speed, +0.10 Movement Efficiency.",
            icon="glyph_compass_rose.png",
            rewards=[
                attr_reward("puffish_attributes:stealth", 0.05, "multiply_base"),
                attr_reward("minecraft:sneaking_speed", 0.05, "addition"),
                attr_reward("minecraft:movement_efficiency", 0.10, "addition"),
            ],
        ),
        skill_node(
            node_id="explorer_t3_windrunner",
            slot="S13",
            title_fallback="Windrunner",
            desc_fallback="Step effortlessly up full blocks and soar over cliffs without fear. +0.40 Step Height, +6% Jump, +10% Fall Reduction.",
            icon="glyph_feather_fall.png",
            rewards=[
                attr_reward("minecraft:step_height", 0.40, "addition"),
                attr_reward("puffish_attributes:jump", 0.06, "multiply_base"),
                attr_reward("puffish_attributes:fall_reduction", 0.10, "multiply_base"),
                tag_reward("oalgocraft_keystone_windrunner"),
            ],
        ),
        skill_node(
            node_id="explorer_t3_horizon_seeker",
            slot="S14",
            title_fallback="Horizon Seeker",
            desc_fallback="Cross continents and distant worlds at unmatched speed with fortune at your heels. +4% Movement Speed, +4% Sprinting Speed, +0.25 Luck.",
            icon="glyph_compass_rose.png",
            rewards=[
                attr_reward("minecraft:movement_speed", 0.04, "multiply_base"),
                attr_reward("puffish_attributes:sprinting_speed", 0.04, "multiply_base"),
                attr_reward("minecraft:luck", 0.25, "addition"),
                tag_reward("oalgocraft_keystone_horizon_seeker"),
            ],
        ),
    ],
    # =========================================================================
    # 4. ARTISAN (+36 deg ESE, Teal #48C9B0) — Faber
    #    Anvil repair discounts, axe/shovel craft speed, luck, XP & workshop utility.
    #    S09 -> bridge_explorer_artisan (Wayfarer's Guild)
    #    S10 -> bridge_artisan_scholar  (Runesmith's Atelier)
    # =========================================================================
    "artisan": [
        skill_node(
            node_id="artisan_t1_forge_hearth",
            slot="S01",
            title_fallback="Forge Hearth",
            desc_fallback="Work the bellows with practiced poise for cheaper repairs and steady stamina. -3% Anvil Repair Cost, +0.20 Stamina.",
            icon="branch_artisan.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.03, "multiply_base"),
                attr_reward("puffish_attributes:stamina", 0.20, "addition"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_woodsman_edge",
            slot="S02",
            title_fallback="Woodsman's Edge",
            desc_fallback="Razor-honed axes fell timber and trim beams swiftly. +5% Axe Speed.",
            icon="glyph_forge_anvil.png",
            rewards=[
                attr_reward("puffish_attributes:axe_speed", 0.05, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_guild_eye",
            slot="S03",
            title_fallback="Guild's Eye",
            desc_fallback="A trained appraiser's eye attracts finer treasures and rare finds. +0.25 Luck.",
            icon="glyph_emerald_coin.png",
            rewards=[
                attr_reward("minecraft:luck", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_tempered_grip",
            slot="S04",
            title_fallback="Tempered Grip",
            desc_fallback="Careful tool maintenance trims anvil costs and sharpens every strike. -3% Anvil Repair Cost, +0.25 Mining Efficiency.",
            icon="glyph_hammer_repair.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.03, "multiply_base"),
                attr_reward("minecraft:mining_efficiency", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_quarry_spade",
            slot="S05",
            title_fallback="Quarry Spade",
            desc_fallback="Gather lumber, sand, and clay efficiently for ambitious builds. +5% Axe Speed, +4% Shovel Speed.",
            icon="glyph_forge_anvil.png",
            rewards=[
                attr_reward("puffish_attributes:axe_speed", 0.05, "multiply_base"),
                attr_reward("puffish_attributes:shovel_speed", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_craftsman_study",
            slot="S06",
            title_fallback="Craftsman's Study",
            desc_fallback="Extract extra insight from every forged tool, ingot, and trade. +3% Experience Gain.",
            icon="glyph_emerald_coin.png",
            rewards=[
                attr_reward("puffish_attributes:experience", 0.03, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_workshop_reach",
            slot="S07",
            title_fallback="Workshop Reach",
            desc_fallback="Heat-toughened hands place rafters and stonework from farther back. +0.25 Block Reach, -5% Burning Time.",
            icon="glyph_wrench_reach.png",
            rewards=[
                attr_reward("minecraft:block_interaction_range", 0.25, "addition"),
                attr_reward("minecraft:burning_time", -0.05, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="artisan_t1_lucky_facet",
            slot="S08",
            title_fallback="Lucky Facet",
            desc_fallback="Cut charms and talismans that tip loot tables in your favor. +0.25 Luck.",
            icon="glyph_four_leaf_luck.png",
            rewards=[
                attr_reward("minecraft:luck", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="artisan_t2_guild_appraiser",
            slot="S09",
            title_fallback="Guild Appraiser",
            desc_fallback="Traveling merchants reward keen eyes, brisk fieldwork, and endurance. +0.50 Luck, +4% Shovel Speed, +0.20 Stamina.",
            icon="glyph_emerald_coin.png",
            rewards=[
                attr_reward("minecraft:luck", 0.50, "addition"),
                attr_reward("puffish_attributes:shovel_speed", 0.04, "multiply_base"),
                attr_reward("puffish_attributes:stamina", 0.20, "addition"),
            ],
        ),
        skill_node(
            node_id="artisan_t2_runic_anvil",
            slot="S10",
            title_fallback="Runic Anvil",
            desc_fallback="Etched forging runes slash anvil XP drains and enrich every craft. -6% Anvil Repair Cost, +4% Experience Gain.",
            icon="glyph_hammer_repair.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.06, "multiply_base"),
                attr_reward("puffish_attributes:experience", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="artisan_t2_timberwright",
            slot="S11",
            title_fallback="Master Timberwright",
            desc_fallback="Clear forests and shape sprawling estates in record time. +10% Axe Speed, +4% Shovel Speed.",
            icon="glyph_forge_anvil.png",
            rewards=[
                attr_reward("puffish_attributes:axe_speed", 0.10, "multiply_base"),
                attr_reward("puffish_attributes:shovel_speed", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="artisan_t2_faceted_prism",
            slot="S12",
            title_fallback="Faceted Prism",
            desc_fallback="Flawless jewelcraft refines enchanted gear for less while beckoning rare drops. -6% Anvil Repair Cost, +0.25 Luck.",
            icon="glyph_four_leaf_luck.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.06, "multiply_base"),
                attr_reward("minecraft:luck", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="artisan_t3_forgemaster",
            slot="S13",
            title_fallback="Forgemaster",
            desc_fallback="Apex smithing discipline keeps late-Age relics sharp, affordable, and far-reaching. -8% Anvil Repair Cost, +0.50 Mining Efficiency, +0.25 Block Reach.",
            icon="glyph_forge_anvil.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.08, "multiply_base"),
                attr_reward("minecraft:mining_efficiency", 0.50, "addition"),
                attr_reward("minecraft:block_interaction_range", 0.25, "addition"),
                tag_reward("oalgocraft_keystone_forgemaster"),
            ],
        ),
        skill_node(
            node_id="artisan_t3_guildmaster",
            slot="S14",
            title_fallback="Guildmaster",
            desc_fallback="Preside over a thriving trade empire with overflowing luck, wisdom, and fine fare. +0.50 Luck, +5% Experience Gain, +5% Consuming Speed.",
            icon="glyph_masterwork_crown.png",
            rewards=[
                attr_reward("minecraft:luck", 0.50, "addition"),
                attr_reward("puffish_attributes:experience", 0.05, "multiply_base"),
                attr_reward("puffish_attributes:consuming_speed", 0.05, "multiply_base"),
                tag_reward("oalgocraft_keystone_guildmaster"),
            ],
        ),
    ],
    # =========================================================================
    # 5. SCHOLAR (+72 deg SSE, Sky Cyan #6ECBF5) — Codex
    #    XP gain, enchanting/anvil economy, hunger efficiency & arcane study.
    #    S09 -> bridge_artisan_scholar  (Runesmith's Atelier)
    #    S10 -> bridge_scholar_arcanist (Astral Savant) [ISS]
    #    Note: Only S10, S12, S14 use irons_spellbooks:* so removing ISS orphans 0 nodes.
    # =========================================================================
    "scholar": [
        skill_node(
            node_id="scholar_t1_spine_clasp",
            slot="S01",
            title_fallback="Spine Clasp",
            desc_fallback="Open the living codex to draw greater wisdom from every experience orb. +3% Experience Gain.",
            icon="branch_scholar.png",
            rewards=[
                attr_reward("puffish_attributes:experience", 0.03, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_keen_study",
            slot="S02",
            title_fallback="Keen Study",
            desc_fallback="Methodical notes turn routine battles and chores into swift levels. +2% Experience Gain.",
            icon="glyph_open_tome.png",
            rewards=[
                attr_reward("puffish_attributes:experience", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_calm_breathing",
            slot="S03",
            title_fallback="Calm Breathing",
            desc_fallback="Measured composure slows hunger drain across long research sessions. +0.25 Stamina.",
            icon="glyph_astrolabe_ring.png",
            rewards=[
                attr_reward("puffish_attributes:stamina", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_ink_economy",
            slot="S04",
            title_fallback="Ink Economy",
            desc_fallback="Clean transcription reduces wasted levels when combining enchanted books. -2% Anvil Repair Cost.",
            icon="glyph_enchant_quill.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_scholar_rations",
            slot="S05",
            title_fallback="Scholar's Rations",
            desc_fallback="Prepared tonics and field meals are consumed without breaking focus. +5% Consuming Speed.",
            icon="glyph_open_tome.png",
            rewards=[
                attr_reward("puffish_attributes:consuming_speed", 0.05, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_warded_folio",
            slot="S06",
            title_fallback="Warded Folio",
            desc_fallback="Study counter-sigils that blunt hostile hexes and arcane splashes. +2% Magic Resistance.",
            icon="glyph_celestial_eye.png",
            rewards=[
                attr_reward("puffish_attributes:magic_resistance", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_lapis_focus",
            slot="S07",
            title_fallback="Lapis Focus",
            desc_fallback="Resonant lapis shards amplify vanilla XP drawn from ores and mobs. +3% Experience Gain.",
            icon="glyph_xp_orb.png",
            rewards=[
                attr_reward("puffish_attributes:experience", 0.03, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t1_mindful_rest",
            slot="S08",
            title_fallback="Mindful Rest",
            desc_fallback="Balanced body and mind sustain vitality while conserving provisions. +3% Natural Regeneration, +0.25 Stamina.",
            icon="glyph_astrolabe_ring.png",
            rewards=[
                attr_reward("puffish_attributes:natural_regeneration", 0.03, "multiply_base"),
                attr_reward("puffish_attributes:stamina", 0.25, "addition"),
            ],
        ),
        skill_node(
            node_id="scholar_t2_illuminated_script",
            slot="S09",
            title_fallback="Illuminated Script",
            desc_fallback="Gilded enchantments cut anvil overhead while accelerating level mastery. -3% Anvil Repair Cost, +4% Experience Gain.",
            icon="glyph_enchant_quill.png",
            rewards=[
                attr_reward("puffish_attributes:repair_cost", -0.03, "multiply_base"),
                attr_reward("puffish_attributes:experience", 0.04, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t2_astral_marginalia",
            slot="S10",
            title_fallback="Astral Marginalia",
            desc_fallback="Bridge scholarly theory into living spellcraft and arcane shielding. +20 Max Mana, +3% Mana Regen, +4% Spell Resist.",
            icon="glyph_mana_crystal.png",
            rewards=[
                attr_reward("irons_spellbooks:max_mana", 20.0, "addition"),
                attr_reward("irons_spellbooks:mana_regen", 0.03, "multiply_base"),
                attr_reward("irons_spellbooks:spell_resist", 0.04, "multiply_base"),
            ],
            required_mods=[ISS_MOD_ID],
        ),
        skill_node(
            node_id="scholar_t2_zenith_lexicon",
            slot="S11",
            title_fallback="Zenith Lexicon",
            desc_fallback="Synthesize deep lore to surge ahead in levels and shrug off magic. +5% Experience Gain, +2% Magic Resistance.",
            icon="glyph_xp_orb.png",
            rewards=[
                attr_reward("puffish_attributes:experience", 0.05, "multiply_base"),
                attr_reward("puffish_attributes:magic_resistance", 0.02, "multiply_base"),
            ],
        ),
        skill_node(
            node_id="scholar_t2_celestial_tempo",
            slot="S12",
            title_fallback="Celestial Tempo",
            desc_fallback="Align your incantations to planetary rhythms for brisker casting. +2% Mana Regen, +1% Cooldown Reduction, +1% Cast Time Reduction.",
            icon="glyph_spell_haste.png",
            rewards=[
                attr_reward("irons_spellbooks:mana_regen", 0.02, "multiply_base"),
                attr_reward("irons_spellbooks:cooldown_reduction", 0.01, "multiply_base"),
                attr_reward("irons_spellbooks:cast_time_reduction", 0.01, "multiply_base"),
            ],
            required_mods=[ISS_MOD_ID],
        ),
        skill_node(
            node_id="scholar_t3_grand_enchanter",
            slot="S13",
            title_fallback="Grand Enchanter",
            desc_fallback="Command the enchanting table and anvil with boundless insight and good fortune. +6% Experience Gain, -3% Anvil Repair Cost, +0.25 Luck.",
            icon="glyph_enchant_quill.png",
            rewards=[
                attr_reward("puffish_attributes:experience", 0.06, "multiply_base"),
                attr_reward("puffish_attributes:repair_cost", -0.03, "multiply_base"),
                attr_reward("minecraft:luck", 0.25, "addition"),
                tag_reward("oalgocraft_keystone_grand_enchanter"),
            ],
        ),
        skill_node(
            node_id="scholar_t3_omniscient_sage",
            slot="S14",
            title_fallback="Omniscient Sage",
            desc_fallback="Channel pure astral clarity into deep mana reserves and swift spell recovery. +20 Max Mana, +3% Cooldown Reduction, +3% Cast Time Reduction.",
            icon="glyph_celestial_eye.png",
            rewards=[
                attr_reward("irons_spellbooks:max_mana", 20.0, "addition"),
                attr_reward("irons_spellbooks:cooldown_reduction", 0.03, "multiply_base"),
                attr_reward("irons_spellbooks:cast_time_reduction", 0.03, "multiply_base"),
                tag_reward("oalgocraft_keystone_omniscient_sage"),
            ],
            required_mods=[ISS_MOD_ID],
        ),
    ],
}

__all__ = ["INDUSTRY_BRANCHES"]
