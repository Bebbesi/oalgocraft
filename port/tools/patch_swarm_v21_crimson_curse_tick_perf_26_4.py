#!/usr/bin/env python3
"""Deterministic MC 26.4 datapack performance patcher for crimson_curse-26.4.jar.

Fixes two JFR-proven server allocation & CPU storms without altering gameplay behavior:
  1. Eliminates player-NBT serialization (data get entity @s / nbt={...} -> ServerPlayer.addAdditionalSaveData
     -> ServerRecipeBook.pack(), which caused 72.6% of active-player server allocations in JFR):
     - load.mcfunction: registers vanilla zero-NBT objectives CC_Player_Death (deathCount),
       CC_Player_Health (health), and CC_Damage_Taken (minecraft.custom:minecraft.damage_taken).
     - player_setup.mcfunction / player_dies.mcfunction: replaces `data get entity @s DeathTime`
       with `CC_Player_Death matches 1..` (and removes duplicate Purified_Katana init line).
     - claw_axe_change_hp.mcfunction: replaces `data get entity @s Health` with `CC_Player_Health`.
     - purified_armor_{passive,active}.mcfunction: replaces `data get entity @s HurtTime` with
       `CC_Damage_Taken matches 1..` reset every tick.
     - purified_mace_passive.mcfunction + 6 MC 26.4 entity_properties predicates
       (minecraft:flags.is_on_ground + minecraft:movement.fall_distance): replaces
       `data get entity @s FallDistance` and `nbt={OnGround:true}`.
  2. Eliminates tick.mcfunction CommandSyntaxException & redundant global @e[...] scan storms:
     - Short-circuits tick.mcfunction with `execute unless entity @a run return 0` when 0 players are online.
     - Replaces `tag @a[tag=Heavy_Hitting] remove Heavy_Hitting` (threw 20 CommandSyntaxExceptions/sec)
       with `execute as @a[tag=Heavy_Hitting] run tag @s remove Heavy_Hitting`.
     - Consolidates duplicate per-tick @e scans (3x #crimson_curse:inf_mobs -> 1, 2x ravager -> 1,
       2x creeper -> 1, 2x armor_stand -> 1) via helper dispatch functions.
     - Drops redundant `type=!#crimson_curse:nonliving` tag-negation on Snaring/Fragility_T/Wound_Stasis/
       Crimson_Invaders selectors (only living mobs ever hold those scores/team).

Preserves all prior patches on crimson_curse-26.4.jar (including #352 custom_fence_side_*.json).
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import tempfile
import zipfile

ZIP_FIXED_DATE = (2026, 1, 1, 0, 0, 0)
SIG_EXTS = (".SF", ".RSA", ".DSA", ".EC")

ENTRY_LOAD = "data/crimson_curse/function/load.mcfunction"
ENTRY_TICK = "data/crimson_curse/function/tick.mcfunction"
ENTRY_PLAYER_SETUP = "data/crimson_curse/function/player_setup.mcfunction"
ENTRY_PLAYER_DIES = "data/crimson_curse/function/player_dies.mcfunction"
ENTRY_CLAW_AXE_HP = "data/crimson_curse/function/claw_axe_change_hp.mcfunction"
ENTRY_ARMOR_PASSIVE = "data/crimson_curse/function/purified_armor_passive.mcfunction"
ENTRY_ARMOR_ACTIVE = "data/crimson_curse/function/purified_armor_active.mcfunction"
ENTRY_MACE_PASSIVE = "data/crimson_curse/function/purified_mace_passive.mcfunction"

REQUIRED_ENTRIES = (
    ENTRY_LOAD,
    ENTRY_TICK,
    ENTRY_PLAYER_SETUP,
    ENTRY_PLAYER_DIES,
    ENTRY_CLAW_AXE_HP,
    ENTRY_ARMOR_PASSIVE,
    ENTRY_ARMOR_ACTIVE,
    ENTRY_MACE_PASSIVE,
)

MARKER = "##OALGO_TICK_PERF_V1"

HELPER_FUNCTIONS: dict[str, str] = {
    "data/crimson_curse/function/oalgo_inf_mobs_tick.mcfunction": (
        f"{MARKER}\n"
        "execute as @s[tag=Crimsonified] run function crimson_curse:crimsonified_mob\n"
        "execute as @s[tag=Decayed] run function crimson_curse:decayed_mob\n"
        "execute as @s[tag=!Reg_Mob] unless biome ~ ~ ~ crimson_curse:crimson_decay run function crimson_curse:infected_mob\n"
    ),
    "data/crimson_curse/function/oalgo_ravager_tick.mcfunction": (
        f"{MARKER}\n"
        "execute as @s[tag=Mangler] run function crimson_curse:mangler_passive\n"
        "execute as @s[tag=Rusher] run function crimson_curse:rusher_passive\n"
    ),
    "data/crimson_curse/function/oalgo_creeper_tick.mcfunction": (
        f"{MARKER}\n"
        "execute as @s[tag=Napalmer] run function crimson_curse:napalmer_bomb\n"
        "execute as @s[tag=Pummeler] run function crimson_curse:pummeler_projectile\n"
    ),
    "data/crimson_curse/function/oalgo_armor_stand_tick.mcfunction": (
        f"{MARKER}\n"
        "execute as @s[tag=Bloodlink_Pod] run function crimson_curse:bloodlink_pod_passive\n"
        "execute as @s[tag=Crimson_Repeller] run function crimson_curse:crimson_repeller_summon\n"
    ),
}

PREDICATES: dict[str, dict] = {
    "data/crimson_curse/predicate/oalgo_on_ground_no_fall.json": {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": {
            "minecraft:flags": {"is_on_ground": True},
            "minecraft:movement": {"fall_distance": {"max": 0.9999}},
        },
    },
    "data/crimson_curse/predicate/oalgo_fall_0_9.json": {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": {
            "minecraft:movement": {"fall_distance": {"max": 9.9999}},
        },
    },
    "data/crimson_curse/predicate/oalgo_fall_10_29.json": {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": {
            "minecraft:movement": {"fall_distance": {"min": 10.0, "max": 29.9999}},
        },
    },
    "data/crimson_curse/predicate/oalgo_fall_30_59.json": {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": {
            "minecraft:movement": {"fall_distance": {"min": 30.0, "max": 59.9999}},
        },
    },
    "data/crimson_curse/predicate/oalgo_fall_60_99.json": {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": {
            "minecraft:movement": {"fall_distance": {"min": 60.0, "max": 99.9999}},
        },
    },
    "data/crimson_curse/predicate/oalgo_fall_100p.json": {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": {
            "minecraft:movement": {"fall_distance": {"min": 100.0}},
        },
    },
}

EXPECTED_LOAD_ADDITIONS = (
    "scoreboard objectives add CC_Player_Death deathCount",
    "scoreboard objectives add CC_Player_Health health",
    "scoreboard objectives add CC_Damage_Taken minecraft.custom:minecraft.damage_taken",
)

EXPECTED_PLAYER_SETUP_REPLACEMENT = (
    "execute if score @s CC_Player_Death matches 1.. run function crimson_curse:player_dies"
)

EXPECTED_PLAYER_DIES_ADDITION = "scoreboard players set @s CC_Player_Death 0"

EXPECTED_CLAW_AXE_HP = (
    "scoreboard players set Claw_Axe Pod 1\n"
    "scoreboard players operation Claw_Axe Mass = @s CC_Player_Health\n"
    "execute store result score Claw_Axe Points run attribute @s max_health get\n"
    "execute store result score Claw_Axe Pod run scoreboard players operation Claw_Axe Points -= Claw_Axe Mass\n"
    "execute store result storage crimson_curse:claw_axe x float 0.5 run scoreboard players get Claw_Axe Pod\n"
    "function crimson_curse:claw_axe_change_hp0 with storage crimson_curse:claw_axe\n"
)

EXPECTED_ARMOR_PASSIVE = (
    f"{MARKER}\n"
    "scoreboard players remove @s[scores={Purified_Armor=1..2147483647}] Purified_Armor 1\n"
    "execute if score @s Purified_Armor matches 0 run function crimson_curse:purified_armor_active\n"
    "scoreboard players set @s[scores={CC_Damage_Taken=1..}] CC_Damage_Taken 0\n"
)

EXPECTED_ARMOR_ACTIVE = (
    f"{MARKER}\n"
    "effect give @s absorption 1 0 true\n"
    "execute if score @s CC_Damage_Taken matches 1.. run scoreboard players set @s Purified_Armor 20\n"
)

EXPECTED_MACE_PASSIVE = (
    f"##V1.4.3_\n{MARKER}\n\n"
    "execute as @s[scores={Purified_Mace_C=1..2147483647},predicate=crimson_curse:oalgo_on_ground_no_fall] run scoreboard players set @s Purified_Mace_C 0\n"
    "execute unless score @s Purified_Mace matches 0 if predicate crimson_curse:oalgo_fall_0_9 run function crimson_curse:purified_mace_c0\n"
    "execute unless score @s Purified_Mace matches 1 if predicate crimson_curse:oalgo_fall_10_29 run function crimson_curse:purified_mace_c1\n"
    "execute unless score @s Purified_Mace matches 2 if predicate crimson_curse:oalgo_fall_30_59 run function crimson_curse:purified_mace_c2\n"
    "execute unless score @s Purified_Mace matches 3 if predicate crimson_curse:oalgo_fall_60_99 run function crimson_curse:purified_mace_c3\n"
    "execute unless score @s Purified_Mace matches 4 if predicate crimson_curse:oalgo_fall_100p run function crimson_curse:purified_mace_c4p\n"
)

EXPECTED_TICK = (
    f"##V1.4.3.1_\n{MARKER}\n\n"
    "##IDLE SHORT-CIRCUIT (0 players online -> 0 entity scans)\n"
    "execute unless entity @a run return 0\n\n"
    "##PLAYER STUFF\n"
    "execute as @a at @s run function crimson_curse:player_passive\n\n"
    "##Mobs\n"
    "execute as @e[type=vex] at @s run function crimson_curse:vexes\n"
    "execute as @e[type=wither_skeleton,tag=!Reg_Mob] at @s run function crimson_curse:wither_skeletons\n"
    "execute as @e[type=zombie,tag=!Reg_Mob] at @s run function crimson_curse:zombies\n"
    "execute as @e[type=ravager] at @s run function crimson_curse:oalgo_ravager_tick\n"
    "execute as @e[type=zombified_piglin,tag=!Reg_Mob] at @s run function crimson_curse:zombified_piglins\n"
    "execute as @e[type=creeper] at @s run function crimson_curse:oalgo_creeper_tick\n"
    "execute as @e[type=item_display] at @s run function crimson_curse:item_displays\n"
    "execute as @e[type=phantom] at @s run function crimson_curse:phantoms\n"
    "execute as @e[type=armor_stand] at @s run function crimson_curse:oalgo_armor_stand_tick\n"
    "execute as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders] at @s run function crimson_curse:oalgo_inf_mobs_tick\n"
    "execute if score Second Mass matches 10 if score Global Points matches 0..2147483647 as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders] at @s run function crimson_curse:reg_mob_to_infected0\n"
    "execute as @e[type=chicken,tag=Distributor_Trap] at @s if entity @e[type=!#crimson_curse:nonliving,team=!Crimson_Invaders,team=!Admins,distance=..7] run function crimson_curse:distributor_trap\n"
    "execute as @e[type=silverfish,tag=!Tagged_Silverfish] at @s run function crimson_curse:silverfish\n\n"
    "##Bloodlink Spore\n"
    "execute as @e[type=allay,tag=Bloodlink_Spore] at @s run function crimson_curse:bloodlink_spore\n\n"
    "##Crimsonified/Decayed Mobs\n"
    "execute as @e[type=zombie_villager,tag=Crimsonified_Villager] at @s run function crimson_curse:crimsonified_villager_passive\n"
    "execute as @e[type=husk,tag=Crimsonified_Husk] at @s run function crimson_curse:crimsonified_husk_passive\n"
    "execute as @e[type=skeleton,tag=Crimsonified_Skeleton] at @s run function crimson_curse:crimsonified_skeleton_passive\n"
    "execute as @e[type=drowned,tag=Crimsonified_Drowned] at @s run function crimson_curse:crimsonified_drowned_passive\n"
    "execute as @e[type=trident,tag=Crimsonified_Drowned] at @s run function crimson_curse:crimsonified_drowned_trident\n"
    "execute as @e[type=bogged,tag=Crimsonified_Bogged] at @s run function crimson_curse:crimsonified_bogged_passive\n\n"
    "##Pummeler\n"
    "execute as @e[type=ghast,tag=Pummeler] at @s run function crimson_curse:pummeler_passive\n\n"
    "##All Mobs (scores/team only assigned to living mobs; avoids full-world !#nonliving tag negation)\n"
    "execute as @e[tag=!Osiris_Brain,scores={Snaring=1..2147483647}] at @s run function crimson_curse:snaring_trapped\n"
    "execute as @e[scores={Fragility_T=1..2147483647}] at @s run function crimson_curse:fragility_passive\n"
    "execute as @e[scores={Wound_Stasis=1..2147483647}] at @s run function crimson_curse:wound_stasis_passive\n"
    "execute as @e[team=Crimson_Invaders] at @s run function crimson_curse:crimson_invaders\n\n"
    "##BASIC & Second Ticking\n"
    "execute if score Second Mass matches 20..2147483647 run function crimson_curse:basic\n"
    "scoreboard players add Second Mass 1\n\n"
    "##Beacon Purifier\n"
    "execute as @e[type=iron_golem,tag=Beacon_Purifier] at @s run function crimson_curse:beacon_purifier_passive\n\n"
    "##Arrows (ALWAYS KEEP AT THE BOTTOM)\n"
    "execute as @e[type=#arrows,tag=!Reg_Arrow] at @s run function crimson_curse:arrows\n\n"
    "execute as @a[tag=Heavy_Hitting] run tag @s remove Heavy_Hitting\n\n"
    "##Entity Counting\n"
    "scoreboard players set Drill_Count Pod 0\n"
    "scoreboard players set Infect_Marker_Count Pod 0\n\n"
    "##Markers\n"
    "execute as @e[type=marker] at @s run function crimson_curse:markers\n"
)


def _norm_lines(data: bytes) -> str:
    return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _encode_json(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=False) + "\n").encode("utf-8")


def _transform_load(raw: str) -> str:
    lines = [l for l in raw.split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    for addition in EXPECTED_LOAD_ADDITIONS:
        if addition not in lines:
            lines.append(addition)
    return "\n".join(lines) + "\n"


def _transform_player_setup(raw: str) -> str:
    old_death_a = "execute store result score @s Death_Sound run data get entity @s DeathTime"
    old_death_b = "execute if score @s Death_Sound matches 1..20 run function crimson_curse:player_dies"
    dup_katana = "execute unless score @s Purified_Katana matches -2147483648..2147483647 run scoreboard players add @s Purified_Katana 0"

    out: list[str] = []
    seen_katana = False
    replaced_death = False
    for line in raw.split("\n"):
        if line == old_death_a:
            continue
        if line == old_death_b:
            out.append(EXPECTED_PLAYER_SETUP_REPLACEMENT)
            replaced_death = True
            continue
        if line == EXPECTED_PLAYER_SETUP_REPLACEMENT:
            replaced_death = True
            out.append(line)
            continue
        if line == dup_katana:
            if seen_katana:
                continue
            seen_katana = True
        out.append(line)

    if not replaced_death:
        raise ValueError("player_setup.mcfunction did not match expected DeathTime pattern")
    return "\n".join(out).rstrip("\n") + "\n"


def _transform_player_dies(raw: str) -> str:
    lines = [l for l in raw.split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    if EXPECTED_PLAYER_DIES_ADDITION not in lines:
        lines.append(EXPECTED_PLAYER_DIES_ADDITION)
    return "\n".join(lines) + "\n"


def _validate_target_jar(zf: zipfile.ZipFile) -> list[str]:
    names = set(zf.namelist())
    return [entry for entry in REQUIRED_ENTRIES if entry not in names]


def _check_jar(jar_path: pathlib.Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            missing = _validate_target_jar(zf)
            if missing:
                print(f"ERROR: not a valid crimson_curse JAR; missing: {missing}", file=sys.stderr)
                return 2

            names = set(zf.namelist())
            reasons: list[str] = []

            load_txt = _norm_lines(zf.read(ENTRY_LOAD))
            for addition in EXPECTED_LOAD_ADDITIONS:
                if addition not in load_txt.splitlines():
                    reasons.append(f"{ENTRY_LOAD}: missing {addition}")

            setup_txt = _norm_lines(zf.read(ENTRY_PLAYER_SETUP))
            if "data get entity @s DeathTime" in setup_txt:
                reasons.append(f"{ENTRY_PLAYER_SETUP}: still calls data get entity @s DeathTime")
            if EXPECTED_PLAYER_SETUP_REPLACEMENT not in setup_txt.splitlines():
                reasons.append(f"{ENTRY_PLAYER_SETUP}: missing CC_Player_Death check")

            dies_txt = _norm_lines(zf.read(ENTRY_PLAYER_DIES))
            if EXPECTED_PLAYER_DIES_ADDITION not in dies_txt.splitlines():
                reasons.append(f"{ENTRY_PLAYER_DIES}: missing CC_Player_Death reset")

            if _norm_lines(zf.read(ENTRY_CLAW_AXE_HP)) != EXPECTED_CLAW_AXE_HP:
                reasons.append(f"{ENTRY_CLAW_AXE_HP}: not patched")
            if _norm_lines(zf.read(ENTRY_ARMOR_PASSIVE)) != EXPECTED_ARMOR_PASSIVE:
                reasons.append(f"{ENTRY_ARMOR_PASSIVE}: not patched")
            if _norm_lines(zf.read(ENTRY_ARMOR_ACTIVE)) != EXPECTED_ARMOR_ACTIVE:
                reasons.append(f"{ENTRY_ARMOR_ACTIVE}: not patched")
            if _norm_lines(zf.read(ENTRY_MACE_PASSIVE)) != EXPECTED_MACE_PASSIVE:
                reasons.append(f"{ENTRY_MACE_PASSIVE}: not patched")
            if _norm_lines(zf.read(ENTRY_TICK)) != EXPECTED_TICK:
                reasons.append(f"{ENTRY_TICK}: not patched")

            for name, content in HELPER_FUNCTIONS.items():
                if name not in names or _norm_lines(zf.read(name)) != content:
                    reasons.append(f"{name}: missing or mismatched")
            for name, obj in PREDICATES.items():
                if name not in names or zf.read(name) != _encode_json(obj):
                    reasons.append(f"{name}: missing or mismatched")

            if reasons:
                for r in reasons:
                    print(f"UNPATCHED: {r}")
                return 1
            print(f"OK: {jar_path.name} has all crimson_curse tick/NBT perf patches applied")
            return 0
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid ZIP/JAR {jar_path}: {exc}", file=sys.stderr)
        return 2


def _apply_jar(jar_path: pathlib.Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            missing = _validate_target_jar(zin)
            if missing:
                print(f"ERROR: not a valid crimson_curse JAR; missing: {missing}", file=sys.stderr)
                return 2

            entries: dict[str, tuple[bytes, int]] = {}
            for info in zin.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                upper = name.upper()
                if upper.startswith("META-INF/") and upper.endswith(SIG_EXTS):
                    continue
                data = zin.read(name)
                if (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar"):
                    ctype = zipfile.ZIP_STORED
                else:
                    ctype = zipfile.ZIP_DEFLATED
                entries[name] = (data, ctype)

            # Validate originals before transforming so wrong/corrupted files fail with rc=2.
            claw_raw = _norm_lines(entries[ENTRY_CLAW_AXE_HP][0])
            if "data get entity @s Health" not in claw_raw and claw_raw != EXPECTED_CLAW_AXE_HP:
                print(f"ERROR: unexpected {ENTRY_CLAW_AXE_HP} content", file=sys.stderr)
                return 2
            armor_a_raw = _norm_lines(entries[ENTRY_ARMOR_ACTIVE][0])
            if "data get entity @s HurtTime" not in armor_a_raw and armor_a_raw != EXPECTED_ARMOR_ACTIVE:
                print(f"ERROR: unexpected {ENTRY_ARMOR_ACTIVE} content", file=sys.stderr)
                return 2
            mace_raw = _norm_lines(entries[ENTRY_MACE_PASSIVE][0])
            if "data get entity @s FallDistance" not in mace_raw and mace_raw != EXPECTED_MACE_PASSIVE:
                print(f"ERROR: unexpected {ENTRY_MACE_PASSIVE} content", file=sys.stderr)
                return 2
            tick_raw = _norm_lines(entries[ENTRY_TICK][0])
            if "crimson_curse:player_passive" not in tick_raw:
                print(f"ERROR: unexpected {ENTRY_TICK} content", file=sys.stderr)
                return 2

            try:
                new_setup = _transform_player_setup(_norm_lines(entries[ENTRY_PLAYER_SETUP][0]))
            except ValueError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 2

            entries[ENTRY_LOAD] = (_transform_load(_norm_lines(entries[ENTRY_LOAD][0])).encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_PLAYER_SETUP] = (new_setup.encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_PLAYER_DIES] = (_transform_player_dies(_norm_lines(entries[ENTRY_PLAYER_DIES][0])).encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_CLAW_AXE_HP] = (EXPECTED_CLAW_AXE_HP.encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_ARMOR_PASSIVE] = (EXPECTED_ARMOR_PASSIVE.encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_ARMOR_ACTIVE] = (EXPECTED_ARMOR_ACTIVE.encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_MACE_PASSIVE] = (EXPECTED_MACE_PASSIVE.encode("utf-8"), zipfile.ZIP_DEFLATED)
            entries[ENTRY_TICK] = (EXPECTED_TICK.encode("utf-8"), zipfile.ZIP_DEFLATED)

            for name, content in HELPER_FUNCTIONS.items():
                entries[name] = (content.encode("utf-8"), zipfile.ZIP_DEFLATED)
            for name, obj in PREDICATES.items():
                entries[name] = (_encode_json(obj), zipfile.ZIP_DEFLATED)
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid ZIP/JAR {jar_path}: {exc}", file=sys.stderr)
        return 2

    fd, tmp_name = tempfile.mkstemp(prefix=".cc_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries):
                data, ctype = entries[name]
                zi = zipfile.ZipInfo(name, date_time=ZIP_FIXED_DATE)
                zi.compress_type = ctype
                zi.external_attr = 0o644 << 16
                zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return _check_jar(jar_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify patch is applied (rc=0 ok, rc=1 unpatched, rc=2 invalid)")
    mode.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    ap.add_argument("jar", type=pathlib.Path, help="Path to crimson_curse-26.4.jar")
    args = ap.parse_args(argv)
    return _check_jar(args.jar) if args.check else _apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
