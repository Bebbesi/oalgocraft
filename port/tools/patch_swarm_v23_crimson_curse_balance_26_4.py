#!/usr/bin/env python3
"""Deterministic MC 26.4 datapack balance, Bloodlink_Launch & Survival Guide patcher for Crimson Curse (#3357, V3 Bronze-Age).

Targets `data/crimson_curse/function/*.mcfunction` and Crimson Survival Guide JSON
entries inside `Worldgen-Suite-26.4.jar` (or standalone `crimson_curse-26.4.jar`)
with ZERO worldgen JSON edits (preserves SeedGen fingerprint bit-for-bit) and 100%
compatibility with prior `patch_swarm_v21_crimson_curse_tick_perf_26_4.py`
(`##OALGO_TICK_PERF_V1`), `patch_crimson_curse_sunburn_26_4.py`, and
`patch_logfix_c_structure_nbt_26_4.py`.

Cleanly migrates raw upstream, V1 (`##OALGO_CC_BALANCE_V1`), AND V2
(`##OALGO_CC_BALANCE_V2_20X`) -> V3 (`##OALGO_CC_BALANCE_V3_BRONZE`):
  1. Orphaned Bloodlink_Launch Spammer Fix:
     - `oalgo_armor_stand_tick.mcfunction`: dispatches
       `execute as @s[tag=Bloodlink_Launch] run function crimson_curse:bloodlink_launch_passive`
       so invisible Bloodlink launch armor stands self-destruct instead of
       persisting and spamming under player bases after the Bloodlink is killed.
  2. Crimson Survival Guide MC 26.4 Book Fix (all 55 pages):
     - `data/crimson_curse/recipe/crimson_survival_guide.json`
     - `data/crimson_curse/loot_table/entities/crimson_survival_guide.json`
     - `assets/minecraft/polytone/creative_tab_modifiers/cc_add.json`
     Converts legacy JSON-encoded string pages (`'[[{"text":...}]]'`) into native
     MC 26.4 JSON Text Component objects (`{"text": "", "extra": [...]}`),
     eliminating raw JSON text and black-tinted bitmap font illustrations.
  3. V3 Bronze-Age Slowdown:
     - `basic.mcfunction` & `mass_threshold.mcfunction`: raises master evolution
       Mass threshold `90000` -> `500000..2147483647`.
     - `node_second.mcfunction`: keeps passive Node Global Mass generation at
       `Mass matches 240..2147483647` (+1 Mass / 4 min).
     - `basic.mcfunction`: slows `CC_Spread_Cycle` `80` -> `240` (4 min),
       `CC_Marker_Step` `4` -> `10` (10s), raises `Start_Spawn` min `24000` ->
       `120000`, and pushes Bloodlink spawn distance `25..150` -> `80..180`.
     - `start_spawn.mcfunction`: slows Bloodlink `Start_Spawn` thresholds
       `120000/96000/72000/48000/24000` -> `360000/300000/240000/180000/120000`.
     - `crimsonified_mob.mcfunction`: Global Mass gain `+15` -> `+2`.
     - `decayed_mob.mcfunction`: Global Mass gain `+45` -> `+5`.
     - `consume_wildlife.mcfunction`: Global Mass gain `+35` -> `+4`.
     - `reg_mob_to_infected1.mcfunction`: infection roll `1..5` -> `1..25`,
       crimson biome/neighbor roll `4..5` -> `23..25`, trigger `matches 5` ->
       `matches 25`.
     - `load.mcfunction`: tightens caps `Infect_Marker Pod` (`10` -> `4`) and
       `Drill Pod` (`5` -> `2`).
  4. Massive Particle Storm Caps (preserved from V1/V2):
     - `stage1/2/3_bloodlink_power`, `drill_pop`, `titan_drill_pop`,
       `decayed_mob`, `osiris_enraged1/2_activate`, `bloodlink_pod_activate0`,
       `crimsonified_mob`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Worldgen-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
MARKER_V1 = "##OALGO_CC_BALANCE_V1"
MARKER_V2 = "##OALGO_CC_BALANCE_V2_20X"
MARKER_V3 = "##OALGO_CC_BALANCE_V3_BRONZE"
FN_PREFIX = "data/crimson_curse/function/"

BOOK_JSON_ENTRIES = (
    "data/crimson_curse/recipe/crimson_survival_guide.json",
    "data/crimson_curse/loot_table/entities/crimson_survival_guide.json",
    "assets/minecraft/polytone/creative_tab_modifiers/cc_add.json",
)

OPTIONAL_ARMOR_STAND_TICK_FN = "oalgo_armor_stand_tick.mcfunction"
ARMOR_STAND_TICK_OLD = (
    "execute as @s[tag=Bloodlink_Pod] run function crimson_curse:bloodlink_pod_passive\n"
    "execute as @s[tag=Crimson_Repeller] run function crimson_curse:crimson_repeller_summon"
)
ARMOR_STAND_TICK_NEW = (
    "execute as @s[tag=Bloodlink_Pod] run function crimson_curse:bloodlink_pod_passive\n"
    "execute as @s[tag=Crimson_Repeller] run function crimson_curse:crimson_repeller_summon\n"
    "execute as @s[tag=Bloodlink_Launch] run function crimson_curse:bloodlink_launch_passive"
)

THROTTLE_5HZ_GUARD_V1 = (
    "execute unless score Second Mass matches 1 "
    "unless score Second Mass matches 5 "
    "unless score Second Mass matches 9 "
    "unless score Second Mass matches 13 "
    "unless score Second Mass matches 17 run return 0"
)

THROTTLE_025HZ_GUARD_V2 = (
    "execute unless score Second Mass matches 1 run return 0\n"
    "execute unless score CC_Marker_Step Timer matches 0 run return 0"
)

BASIC_CYCLE_RAW = "##Second Ticking\nscoreboard players set Second Mass 0"
BASIC_CYCLE_V1 = (
    f"{MARKER_V1}\n"
    "scoreboard players add CC_Spread_Cycle Timer 1\n"
    "execute if score CC_Spread_Cycle Timer matches 4..2147483647 run scoreboard players set CC_Spread_Cycle Timer 0\n"
    "##Second Ticking\n"
    "scoreboard players set Second Mass 0"
)
BASIC_CYCLE_V2 = (
    f"{MARKER_V2}\n"
    "scoreboard players add CC_Spread_Cycle Timer 1\n"
    "execute if score CC_Spread_Cycle Timer matches 80..2147483647 run scoreboard players set CC_Spread_Cycle Timer 0\n"
    "scoreboard players add CC_Marker_Step Timer 1\n"
    "execute if score CC_Marker_Step Timer matches 4..2147483647 run scoreboard players set CC_Marker_Step Timer 0\n"
    "##Second Ticking\n"
    "scoreboard players set Second Mass 0"
)
BASIC_CYCLE_V3 = (
    f"{MARKER_V3}\n"
    "scoreboard players add CC_Spread_Cycle Timer 1\n"
    "execute if score CC_Spread_Cycle Timer matches 240..2147483647 run scoreboard players set CC_Spread_Cycle Timer 0\n"
    "scoreboard players add CC_Marker_Step Timer 1\n"
    "execute if score CC_Marker_Step Timer matches 10..2147483647 run scoreboard players set CC_Marker_Step Timer 0\n"
    "##Second Ticking\n"
    "scoreboard players set Second Mass 0"
)

INFECT_MARKER_RAW = (
    "scoreboard players add Infect_Marker_Count Pod 1\n"
    "execute store result score @s Pod run random value 1..60"
)
INFECT_MARKER_V1 = (
    f"scoreboard players add Infect_Marker_Count Pod 1\n"
    f"{MARKER_V1}\n"
    f"{THROTTLE_5HZ_GUARD_V1}\n"
    f"execute store result score @s Pod run random value 1..60"
)
INFECT_MARKER_V2 = (
    f"scoreboard players add Infect_Marker_Count Pod 1\n"
    f"{MARKER_V2}\n"
    f"{THROTTLE_025HZ_GUARD_V2}\n"
    f"execute store result score @s Pod run random value 1..60"
)
INFECT_MARKER_V3 = (
    f"scoreboard players add Infect_Marker_Count Pod 1\n"
    f"{MARKER_V3}\n"
    f"{THROTTLE_025HZ_GUARD_V2}\n"
    f"execute store result score @s Pod run random value 1..60"
)

SPORE_FILL_RAW = "fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air"
SPORE_FILL_V1 = (
    f"{MARKER_V1}\n"
    "execute if score Second Mass matches 1 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air\n"
    "execute if score Second Mass matches 5 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air\n"
    "execute if score Second Mass matches 9 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air\n"
    "execute if score Second Mass matches 13 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air\n"
    "execute if score Second Mass matches 17 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air"
)
SPORE_FILL_V2 = (
    f"{MARKER_V2}\n"
    "execute if score Second Mass matches 1 if score CC_Marker_Step Timer matches 0 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air"
)
SPORE_FILL_V3 = (
    f"{MARKER_V3}\n"
    "execute if score Second Mass matches 1 if score CC_Marker_Step Timer matches 0 run fill ~2 ~2 ~2 ~-2 ~-2 ~-2 air replace #crimson_curse:infect_to_air"
)

# Each rule is (tuple_of_old_variants, new_text). Any matching old variant is
# upgraded to new_text; if new_text is already present, the rule is a no-op.
EXACT_REPLACEMENTS: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "load.mcfunction": [
        (
            (
                "execute unless score Drill Pod matches -2147483648..2147483647 run scoreboard players set Drill Pod 5",
                "execute unless score Drill Pod matches -2147483648..2147483647 run scoreboard players set Drill Pod 15",
            ),
            "execute unless score Drill Pod matches -2147483648..2147483647 run scoreboard players set Drill Pod 2",
        ),
        (
            (
                "execute unless score Infect_Marker Pod matches -2147483648..2147483647 run scoreboard players set Infect_Marker Pod 10",
                "execute unless score Infect_Marker Pod matches -2147483648..2147483647 run scoreboard players set Infect_Marker Pod 30",
            ),
            "execute unless score Infect_Marker Pod matches -2147483648..2147483647 run scoreboard players set Infect_Marker Pod 4",
        ),
    ],
    "basic.mcfunction": [
        (
            (
                "execute if score Global Mass matches 90000..2147483647 run function crimson_curse:mass_threshold",
                "execute if score Global Mass matches 4500..2147483647 run function crimson_curse:mass_threshold",
                "execute if score Global Mass matches 1000..2147483647 run function crimson_curse:mass_threshold",
            ),
            "execute if score Global Mass matches 500000..2147483647 run function crimson_curse:mass_threshold",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 24000..2147483647 unless entity @e[type=wither_skeleton,tag=Bloodlink]",
                "execute if score Start_Spawn Mass matches 1200..2147483647 unless entity @e[type=wither_skeleton,tag=Bloodlink]",
            ),
            "execute if score Start_Spawn Mass matches 120000..2147483647 unless entity @e[type=wither_skeleton,tag=Bloodlink]",
        ),
        (
            ("at @e[limit=1,sort=random,distance=25..150]",),
            "at @e[limit=1,sort=random,distance=80..180]",
        ),
        (
            (BASIC_CYCLE_V2, BASIC_CYCLE_V1, BASIC_CYCLE_RAW),
            BASIC_CYCLE_V3,
        ),
    ],
    "start_spawn.mcfunction": [
        (
            (
                "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 0 run tellraw @a \"Phase I\"",
                "execute if score Start_Spawn Mass matches 6000..2147483647 if score Start_Spawn Points matches 0 run tellraw @a \"Phase I\"",
            ),
            "execute if score Start_Spawn Mass matches 360000..2147483647 if score Start_Spawn Points matches 0 run tellraw @a \"Phase I\"",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 0 run scoreboard players add Global Points 1",
                "execute if score Start_Spawn Mass matches 6000..2147483647 if score Start_Spawn Points matches 0 run scoreboard players add Global Points 1",
            ),
            "execute if score Start_Spawn Mass matches 360000..2147483647 if score Start_Spawn Points matches 0 run scoreboard players add Global Points 1",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 0 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
                "execute if score Start_Spawn Mass matches 6000..2147483647 if score Start_Spawn Points matches 0 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
            ),
            "execute if score Start_Spawn Mass matches 360000..2147483647 if score Start_Spawn Points matches 0 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 96000..2147483647 if score Start_Spawn Points matches 1 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
                "execute if score Start_Spawn Mass matches 4800..2147483647 if score Start_Spawn Points matches 1 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
            ),
            "execute if score Start_Spawn Mass matches 300000..2147483647 if score Start_Spawn Points matches 1 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 72000..2147483647 if score Start_Spawn Points matches 2 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
                "execute if score Start_Spawn Mass matches 3600..2147483647 if score Start_Spawn Points matches 2 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
            ),
            "execute if score Start_Spawn Mass matches 240000..2147483647 if score Start_Spawn Points matches 2 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 48000..2147483647 if score Start_Spawn Points matches 3 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
                "execute if score Start_Spawn Mass matches 2400..2147483647 if score Start_Spawn Points matches 3 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
            ),
            "execute if score Start_Spawn Mass matches 180000..2147483647 if score Start_Spawn Points matches 3 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            (
                "execute if score Start_Spawn Mass matches 24000..2147483647 if score Start_Spawn Points matches 4 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
                "execute if score Start_Spawn Mass matches 1200..2147483647 if score Start_Spawn Points matches 4 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
            ),
            "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 4 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
    ],
    "mass_threshold.mcfunction": [
        (
            (
                "execute if score Global Mass matches 90000..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
            ),
            "execute if score Global Mass matches 500000..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
        ),
        (
            (
                "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
            ),
            "execute if score Global Mass matches 500000..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
        ),
        (
            (
                "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
            ),
            "execute if score Global Mass matches 500000..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
        ),
        (
            (
                "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
            ),
            "execute if score Global Mass matches 500000..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
        ),
        (
            (
                "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
            ),
            "execute if score Global Mass matches 500000..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
        ),
        (
            (
                "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
            ),
            "execute if score Global Mass matches 500000..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
        ),
    ],
    "node_second.mcfunction": [
        (
            (
                "execute at @s if score @s Mass matches 12 run function crimson_curse:node_add_mass",
                "execute at @s if score @s Mass matches 3 run function crimson_curse:node_add_mass",
            ),
            "execute at @s if score @s Mass matches 240..2147483647 run function crimson_curse:node_add_mass",
        ),
    ],
    "infect_marker.mcfunction": [
        (
            (INFECT_MARKER_V2, INFECT_MARKER_V1, INFECT_MARKER_RAW),
            INFECT_MARKER_V3,
        ),
    ],
    "bloodlink_infect_mode.mcfunction": [
        (
            ("if score Infect_Marker_Count Pod < Infect_Marker Pod run function crimson_curse:bloodlink_infect",),
            "if score CC_Spread_Cycle Timer matches 0 if score Infect_Marker_Count Pod < Infect_Marker Pod run function crimson_curse:bloodlink_infect",
        ),
    ],
    "bloodlink_infect_fast.mcfunction": [
        (
            ("if score Infect_Marker_Count Pod < Infect_Marker Pod run function crimson_curse:bloodlink_infect",),
            "if score CC_Spread_Cycle Timer matches 0 if score Infect_Marker_Count Pod < Infect_Marker Pod run function crimson_curse:bloodlink_infect",
        ),
    ],
    "bloodlink_infect_slow.mcfunction": [
        (
            ("if score Infect_Marker_Count Pod < Infect_Marker Pod run function crimson_curse:bloodlink_infect",),
            "if score CC_Spread_Cycle Timer matches 0 if score Infect_Marker_Count Pod < Infect_Marker Pod run function crimson_curse:bloodlink_infect",
        ),
    ],
    "bloodlink_spore.mcfunction": [
        (
            (SPORE_FILL_V2, SPORE_FILL_V1, SPORE_FILL_RAW),
            SPORE_FILL_V3,
        ),
    ],
    "consume_wildlife.mcfunction": [
        (
            ("scoreboard players add Global Mass 35",),
            "scoreboard players add Global Mass 4",
        ),
    ],
    "reg_mob_to_infected1.mcfunction": [
        (
            ("execute store result score @s Pod run random value 1..5",),
            "execute store result score @s Pod run random value 1..25",
        ),
        (
            ("execute if biome ~ ~ ~ crimson_curse:crimson_infection store result score @s Pod run random value 4..5",),
            "execute if biome ~ ~ ~ crimson_curse:crimson_infection store result score @s Pod run random value 23..25",
        ),
        (
            ("execute if entity @e[distance=0.00001..5,team=Crimson_Invaders] store result score @s Pod run random value 4..5",),
            "execute if entity @e[distance=0.00001..5,team=Crimson_Invaders] store result score @s Pod run random value 23..25",
        ),
        (
            ("execute if score @s Pod matches 5 run tag @s add Crimsonified",),
            "execute if score @s Pod matches 25 run tag @s add Crimsonified",
        ),
    ],
    "stage1_bloodlink_power.mcfunction": [
        (
            ("particle minecraft:dust{color:[1,0,0],scale:3} ~ ~2.5 ~ 15 15 15 0 2000 normal @a",),
            "particle minecraft:dust{color:[1,0,0],scale:3} ~ ~2.5 ~ 15 15 15 0 250 normal @a",
        ),
    ],
    "stage2_bloodlink_power.mcfunction": [
        (
            ("particle minecraft:dust{color:[1,0,0],scale:3} ~ ~2.5 ~ 22 22 22 0 3000 normal @a",),
            "particle minecraft:dust{color:[1,0,0],scale:3} ~ ~2.5 ~ 22 22 22 0 350 normal @a",
        ),
    ],
    "stage3_bloodlink_power.mcfunction": [
        (
            ("particle minecraft:dust{color:[1,0,0],scale:3} ~ ~2.5 ~ 30 30 30 0 4000 normal @a",),
            "particle minecraft:dust{color:[1,0,0],scale:3} ~ ~2.5 ~ 30 30 30 0 450 normal @a",
        ),
    ],
    "drill_pop.mcfunction": [
        (
            ("particle crimson_spore ~ ~ ~ 0 0 0 0 800 normal @a",),
            "particle crimson_spore ~ ~ ~ 0 0 0 0 150 normal @a",
        ),
    ],
    "titan_drill_pop.mcfunction": [
        (
            ("particle crimson_spore ~ ~1 ~ 0 0 0 0 800 normal @a",),
            "particle crimson_spore ~ ~1 ~ 0 0 0 0 150 normal @a",
        ),
    ],
    "decayed_mob.mcfunction": [
        (
            ("scoreboard players add Global Mass 45",),
            "scoreboard players add Global Mass 5",
        ),
        (
            ("particle ash ~ ~1 ~ 1.1 1.1 1.1 0 450 normal @a",),
            "particle ash ~ ~1 ~ 1.1 1.1 1.1 0 100 normal @a",
        ),
    ],
    "osiris_enraged1_activate.mcfunction": [
        (
            ("particle crimson_spore ~ ~7 ~ 0 0 0 0 400 normal @a",),
            "particle crimson_spore ~ ~7 ~ 0 0 0 0 120 normal @a",
        ),
    ],
    "osiris_enraged2_activate.mcfunction": [
        (
            ("particle flame ~ ~7 ~ 0 0 0 0.3 400 normal @a",),
            "particle flame ~ ~7 ~ 0 0 0 0.3 120 normal @a",
        ),
    ],
    "bloodlink_pod_activate0.mcfunction": [
        (
            ("particle crimson_spore ~ ~2 ~ 0 0 0 0 300 normal @a",),
            "particle crimson_spore ~ ~2 ~ 0 0 0 0 80 normal @a",
        ),
    ],
    "crimsonified_mob.mcfunction": [
        (
            ("scoreboard players add Global Mass 15",),
            "scoreboard players add Global Mass 2",
        ),
        (
            ("particle crimson_spore ~ ~1 ~ 0 0 0 0 200 normal @a",),
            "particle crimson_spore ~ ~1 ~ 0 0 0 0 60 normal @a",
        ),
    ],
}


def _norm(raw: bytes) -> str:
    return raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _transform_text(
    name: str,
    text: str,
    rules: list[tuple[tuple[str, ...], str]],
) -> tuple[str, str]:
    """Return (status, new_text) where status in {'PATCHED', 'ALREADY_PATCHED', 'ERROR'}."""
    cur = text
    any_applied = False
    for olds, new in rules:
        if new in cur:
            continue
        matched = next((old for old in olds if old in cur), None)
        if matched is None:
            return "ERROR", f"pattern not found in {name}: {olds[0][:80]!r}"
        cur = cur.replace(matched, new, 1)
        any_applied = True
    return ("PATCHED" if any_applied else "ALREADY_PATCHED"), cur


def _convert_book_page(page: Any) -> tuple[bool, Any]:
    """Convert a legacy JSON-encoded written_book_content page string into a native MC 26.4 Component object."""
    if isinstance(page, dict):
        if "raw" in page and isinstance(page["raw"], str):
            changed, converted = _convert_book_page(page["raw"])
            if changed:
                out = dict(page)
                out["raw"] = converted
                return True, out
        return False, page
    if not isinstance(page, str):
        return False, page
    parsed = json.loads(page, strict=False)
    while isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], list):
        parsed = parsed[0]
    if isinstance(parsed, list):
        return True, {"text": "", "extra": parsed}
    if isinstance(parsed, dict):
        return True, parsed
    raise ValueError(f"Unexpected parsed book page type: {type(parsed).__name__}")


def _transform_book_json(entry: str, raw: bytes) -> tuple[str, bytes | str]:
    """Convert all stringified written_book_content.pages in a JSON entry to native MC 26.4 Components."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return "ERROR", f"failed to parse JSON {entry}: {exc}"

    found_books = 0
    changed_pages = 0

    def walk(obj: Any) -> None:
        nonlocal found_books, changed_pages
        if isinstance(obj, dict):
            for key in ("minecraft:written_book_content", "written_book_content"):
                wbc = obj.get(key)
                if isinstance(wbc, dict) and isinstance(wbc.get("pages"), list):
                    found_books += 1
                    new_pages = []
                    for pg in wbc["pages"]:
                        changed, converted = _convert_book_page(pg)
                        if changed:
                            changed_pages += 1
                        new_pages.append(converted)
                    wbc["pages"] = new_pages
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    try:
        walk(data)
    except Exception as exc:
        return "ERROR", f"failed to convert book pages in {entry}: {exc}"

    if found_books == 0:
        return "ERROR", f"no written_book_content found in {entry}"
    if changed_pages == 0:
        return "ALREADY_PATCHED", raw
    encoded = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return "PATCHED", encoded


def _inspect_jar(jar_path: Path) -> tuple[int, dict[str, bytes], list[str]]:
    if not jar_path.is_file():
        return 2, {}, [f"ERROR: missing jar {jar_path}"]
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            missing = [FN_PREFIX + k for k in EXACT_REPLACEMENTS if (FN_PREFIX + k) not in names]
            if missing:
                return 2, {}, [f"ERROR: missing {len(missing)} crimson_curse functions, e.g. {missing[0]}"]
            updates: dict[str, bytes] = {}
            logs: list[str] = []
            for rel, rules in EXACT_REPLACEMENTS.items():
                entry = FN_PREFIX + rel
                orig = _norm(z.read(entry))
                status, res = _transform_text(rel, orig, rules)
                if status == "ERROR":
                    return 2, {}, [f"ERROR: {res}"]
                if status == "PATCHED":
                    updates[entry] = res.encode("utf-8")
                    logs.append(f"NEEDS_PATCH {rel}")

            # Optional tick-perf armor_stand dispatcher (present in Worldgen-Suite after v21)
            armor_tick_entry = FN_PREFIX + OPTIONAL_ARMOR_STAND_TICK_FN
            if armor_tick_entry in names:
                orig = _norm(z.read(armor_tick_entry))
                status, res = _transform_text(
                    OPTIONAL_ARMOR_STAND_TICK_FN,
                    orig,
                    [((ARMOR_STAND_TICK_OLD,), ARMOR_STAND_TICK_NEW)],
                )
                if status == "ERROR":
                    return 2, {}, [f"ERROR: {res}"]
                if status == "PATCHED":
                    updates[armor_tick_entry] = res.encode("utf-8")
                    logs.append(f"NEEDS_PATCH {OPTIONAL_ARMOR_STAND_TICK_FN}")

            # Crimson Survival Guide book JSONs (all 3 entries if present; recipe & loot_table required)
            for book_entry in BOOK_JSON_ENTRIES:
                if book_entry not in names:
                    if book_entry.startswith("data/crimson_curse/"):
                        return 2, {}, [f"ERROR: missing required book JSON {book_entry}"]
                    continue
                status, res_bytes = _transform_book_json(book_entry, z.read(book_entry))
                if status == "ERROR":
                    return 2, {}, [f"ERROR: {res_bytes}"]
                if status == "PATCHED":
                    assert isinstance(res_bytes, bytes)
                    updates[book_entry] = res_bytes
                    logs.append(f"NEEDS_PATCH {book_entry}")

            if updates:
                return 1, updates, logs
            return 0, {}, [
                f"ALREADY_PATCHED all {len(EXACT_REPLACEMENTS)} crimson_curse functions + armor_stand tick + Survival Guide JSONs"
            ]
    except zipfile.BadZipFile as exc:
        return 2, {}, [f"ERROR: invalid jar {jar_path}: {exc}"]


def _rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    ni.external_attr = 0o644 << 16
                    zout.writestr(ni, updates[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_check(jar_path: Path) -> int:
    rc, _, logs = _inspect_jar(jar_path)
    for line in logs:
        print(line, file=sys.stderr if rc == 2 else sys.stdout)
    return rc


def run_apply(jar_path: Path) -> int:
    rc, updates, logs = _inspect_jar(jar_path)
    if rc == 2:
        for line in logs:
            print(line, file=sys.stderr)
        return 2
    if rc == 0:
        print(f"NOOP_ALREADY_PATCHED {jar_path.name} ({len(EXACT_REPLACEMENTS)} functions + book JSONs)")
        return 0
    _rewrite_jar(jar_path, updates)
    print(f"PATCHED {len(updates)} crimson_curse entries -> {jar_path}")
    return run_check(jar_path)


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="cc_bal_") as td:
        td_path = Path(td)
        c1 = td_path / "copy1.jar"
        c2 = td_path / "copy2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        # 1. Apply + check + second apply (IDEM)
        if run_apply(c1) != 0:
            print("SELF_TEST FAIL: first apply failed", file=sys.stderr)
            return 2
        h1 = _sha256(c1)
        if run_check(c1) != 0:
            print("SELF_TEST FAIL: post-apply check failed", file=sys.stderr)
            return 2
        if run_apply(c1) != 0 or _sha256(c1) != h1:
            print("SELF_TEST FAIL: IDEM mismatch", file=sys.stderr)
            return 2

        # 2. Independent apply on copy2 (DET)
        if run_apply(c2) != 0 or _sha256(c2) != h1:
            print("SELF_TEST FAIL: DET mismatch", file=sys.stderr)
            return 2

        # 3. ZIP integrity + nested JiJ STORED check + ZERO worldgen JSON diff + Book & Bloodlink_Launch assertions
        bad_jij = 0
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(c1, "r") as znew:
            tz = znew.testzip()
            if tz is not None:
                print(f"SELF_TEST FAIL: testzip={tz}", file=sys.stderr)
                return 2
            names = set(znew.namelist())
            for info in znew.infolist():
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
                if "/worldgen/" in info.filename and info.filename.endswith(".json"):
                    if zorig.read(info.filename) != znew.read(info.filename):
                        print(f"SELF_TEST FAIL: worldgen JSON modified: {info.filename}", file=sys.stderr)
                        return 2
            armor_tick = FN_PREFIX + OPTIONAL_ARMOR_STAND_TICK_FN
            if armor_tick in names:
                tick_txt = znew.read(armor_tick).decode("utf-8")
                if "tag=Bloodlink_Launch" not in tick_txt:
                    print("SELF_TEST FAIL: Bloodlink_Launch missing from oalgo_armor_stand_tick.mcfunction", file=sys.stderr)
                    return 2
            for book_entry in BOOK_JSON_ENTRIES:
                if book_entry not in names:
                    continue
                bdata = znew.read(book_entry)
                if bdata.startswith(b"\xef\xbb\xbf"):
                    print(f"SELF_TEST FAIL: UTF-8 BOM in {book_entry}", file=sys.stderr)
                    return 2
                parsed = json.loads(bdata.decode("utf-8"))
                # Verify zero stringified pages remain
                str_pages = 0
                dict_pages = 0

                def _check_books(obj: Any) -> None:
                    nonlocal str_pages, dict_pages
                    if isinstance(obj, dict):
                        for k in ("minecraft:written_book_content", "written_book_content"):
                            wbc = obj.get(k)
                            if isinstance(wbc, dict) and isinstance(wbc.get("pages"), list):
                                for pg in wbc["pages"]:
                                    if isinstance(pg, str):
                                        str_pages += 1
                                    elif isinstance(pg, dict) and isinstance(pg.get("extra"), list):
                                        dict_pages += 1
                        for v in obj.values():
                            _check_books(v)
                    elif isinstance(obj, list):
                        for v in obj:
                            _check_books(v)

                _check_books(parsed)
                if str_pages != 0 or dict_pages != 55:
                    print(
                        f"SELF_TEST FAIL: {book_entry} expected 55 dict pages & 0 str pages, got dict={dict_pages} str={str_pages}",
                        file=sys.stderr,
                    )
                    return 2
        if bad_jij != 0:
            print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
            return 2

        # 4. NEG test: empty jar must fail closed (rc=2)
        neg = td_path / "neg.jar"
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        if run_check(neg) != 2:
            print("SELF_TEST FAIL: NEG expected rc=2", file=sys.stderr)
            return 2

        print(
            f"SELF_TEST PASS: IDEM=True DET=True NEG=True BOOK_PAGES=55x3 testzip=None BAD_JIJ=0 WORLDGEN_DIFF=0 sha256={h1[:16]}"
        )
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.jar)
    return run_check(args.jar) if args.check else run_apply(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
