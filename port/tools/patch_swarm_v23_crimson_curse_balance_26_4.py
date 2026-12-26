#!/usr/bin/env python3
"""Deterministic MC 26.4 datapack balance & server-lag patcher for Crimson Curse (#3357, V2 20x slowdown).

Targets `data/crimson_curse/function/*.mcfunction` inside `Worldgen-Suite-26.4.jar`
(or standalone `crimson_curse-26.4.jar`) with ZERO worldgen JSON edits (preserves
SeedGen fingerprint bit-for-bit) and 100% compatibility with prior
`patch_swarm_v21_crimson_curse_tick_perf_26_4.py` (`##OALGO_TICK_PERF_V1`) and
`patch_logfix_c_structure_nbt_26_4.py`.

Cleanly migrates both raw upstream AND V1 (`##OALGO_CC_BALANCE_V1`) -> V2
(`##OALGO_CC_BALANCE_V2_20X`), slowing Crimson Curse by an additional **20x**
relative to V1:
  1. Evolution Speed (20x slower than V1, ~90x slower than upstream):
     - `basic.mcfunction` & `mass_threshold.mcfunction`: raises master evolution
       Mass threshold `1000` / `4500` -> `90000..2147483647`.
     - `node_second.mcfunction`: slows passive Node Global Mass generation 20x
       (`Mass matches 3` / `12` -> `Mass matches 240..2147483647`, i.e. +1 Mass / 4 min).
     - `basic.mcfunction` + `start_spawn.mcfunction`: slows Bloodlink `Start_Spawn`
       timers 20x (`1200..6000`s -> `24000..120000`s).
  2. Infection Spread Speed (20x slower than V1) & Tick Lag Reduction:
     - `infect_marker.mcfunction`: counts `Infect_Marker_Count Pod` every tick so
       caps stay exact, then throttles movement + `fill`/`fillbiome` infection to
       0.25 Hz (1 step every 4s: `Second Mass matches 1` + `CC_Marker_Step Timer matches 0`)
       -> 20x slower per-marker spread than V1's 5 Hz.
     - `basic.mcfunction` + `bloodlink_infect_{mode,fast,slow}.mcfunction`: gates
       Bloodlink `infect` marker spawning on an 80-second cycle
       (`CC_Spread_Cycle Timer matches 0`, cycling `0..79`) -> 20x slower than V1's 4s.
     - `load.mcfunction`: preserves V1 caps `Infect_Marker Pod` (`10`) & `Drill Pod` (`5`).
     - `bloodlink_spore.mcfunction`: throttles `fill ~2 ~2 ~2 ~-2 ~-2 ~-2` to 0.25 Hz
       (1 step every 4s: `Second Mass matches 1` + `CC_Marker_Step Timer matches 0`).
  3. Massive Particle Storm Caps (preserved from V1):
     - `stage1_bloodlink_power.mcfunction`: `2000` -> `250`
     - `stage2_bloodlink_power.mcfunction`: `3000` -> `350`
     - `stage3_bloodlink_power.mcfunction`: `4000` -> `450`
     - `drill_pop.mcfunction` & `titan_drill_pop.mcfunction`: `800` -> `150`
     - `decayed_mob.mcfunction`: `450` -> `100`
     - `osiris_enraged1_activate.mcfunction` & `osiris_enraged2_activate.mcfunction`: `400` -> `120`
     - `bloodlink_pod_activate0.mcfunction`: `300` -> `80`
     - `crimsonified_mob.mcfunction`: `200` -> `60`
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Worldgen-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
MARKER_V1 = "##OALGO_CC_BALANCE_V1"
MARKER_V2 = "##OALGO_CC_BALANCE_V2_20X"
FN_PREFIX = "data/crimson_curse/function/"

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

# Each rule is (tuple_of_old_variants, new_text). Any matching old variant is
# upgraded to new_text; if new_text is already present, the rule is a no-op.
EXACT_REPLACEMENTS: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "load.mcfunction": [
        (
            ("execute unless score Drill Pod matches -2147483648..2147483647 run scoreboard players set Drill Pod 15",),
            "execute unless score Drill Pod matches -2147483648..2147483647 run scoreboard players set Drill Pod 5",
        ),
        (
            ("execute unless score Infect_Marker Pod matches -2147483648..2147483647 run scoreboard players set Infect_Marker Pod 30",),
            "execute unless score Infect_Marker Pod matches -2147483648..2147483647 run scoreboard players set Infect_Marker Pod 10",
        ),
    ],
    "basic.mcfunction": [
        (
            (
                "execute if score Global Mass matches 4500..2147483647 run function crimson_curse:mass_threshold",
                "execute if score Global Mass matches 1000..2147483647 run function crimson_curse:mass_threshold",
            ),
            "execute if score Global Mass matches 90000..2147483647 run function crimson_curse:mass_threshold",
        ),
        (
            ("execute if score Start_Spawn Mass matches 1200..2147483647 unless entity @e[type=wither_skeleton,tag=Bloodlink]",),
            "execute if score Start_Spawn Mass matches 24000..2147483647 unless entity @e[type=wither_skeleton,tag=Bloodlink]",
        ),
        (
            (BASIC_CYCLE_V1, BASIC_CYCLE_RAW),
            BASIC_CYCLE_V2,
        ),
    ],
    "start_spawn.mcfunction": [
        (
            ("execute if score Start_Spawn Mass matches 6000..2147483647 if score Start_Spawn Points matches 0 run tellraw @a \"Phase I\"",),
            "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 0 run tellraw @a \"Phase I\"",
        ),
        (
            ("execute if score Start_Spawn Mass matches 6000..2147483647 if score Start_Spawn Points matches 0 run scoreboard players add Global Points 1",),
            "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 0 run scoreboard players add Global Points 1",
        ),
        (
            ("execute if score Start_Spawn Mass matches 6000..2147483647 if score Start_Spawn Points matches 0 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",),
            "execute if score Start_Spawn Mass matches 120000..2147483647 if score Start_Spawn Points matches 0 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            ("execute if score Start_Spawn Mass matches 4800..2147483647 if score Start_Spawn Points matches 1 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",),
            "execute if score Start_Spawn Mass matches 96000..2147483647 if score Start_Spawn Points matches 1 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            ("execute if score Start_Spawn Mass matches 3600..2147483647 if score Start_Spawn Points matches 2 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",),
            "execute if score Start_Spawn Mass matches 72000..2147483647 if score Start_Spawn Points matches 2 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            ("execute if score Start_Spawn Mass matches 2400..2147483647 if score Start_Spawn Points matches 3 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",),
            "execute if score Start_Spawn Mass matches 48000..2147483647 if score Start_Spawn Points matches 3 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
        (
            ("execute if score Start_Spawn Mass matches 1200..2147483647 if score Start_Spawn Points matches 4 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",),
            "execute if score Start_Spawn Mass matches 24000..2147483647 if score Start_Spawn Points matches 4 run summon marker ^ ^ ^ {Tags:[\"Bloodlink\",Start_Spawn_Point,\"Spawn_Egg\"]}",
        ),
    ],
    "mass_threshold.mcfunction": [
        (
            (
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
            ),
            "execute if score Global Mass matches 90000..2147483647 if score Global Points matches -2147483647..-1 run function crimson_curse:phase_0",
        ),
        (
            (
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
            ),
            "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 0..9 run function crimson_curse:phase_i",
        ),
        (
            (
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
            ),
            "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 10..99 run function crimson_curse:phase_ii",
        ),
        (
            (
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
            ),
            "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 100..749 run function crimson_curse:phase_iii",
        ),
        (
            (
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
            ),
            "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 750..1499 run function crimson_curse:phase_iv",
        ),
        (
            (
                "execute if score Global Mass matches 4500..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
                "execute if score Global Mass matches 1000..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
            ),
            "execute if score Global Mass matches 90000..2147483647 if score Global Points matches 1500..2147483647 run function crimson_curse:phase_v",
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
            (INFECT_MARKER_V1, INFECT_MARKER_RAW),
            INFECT_MARKER_V2,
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
            (SPORE_FILL_V1, SPORE_FILL_RAW),
            SPORE_FILL_V2,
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
            if updates:
                return 1, updates, logs
            return 0, {}, [f"ALREADY_PATCHED all {len(EXACT_REPLACEMENTS)} crimson_curse functions"]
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
        print(f"NOOP_ALREADY_PATCHED {jar_path.name} ({len(EXACT_REPLACEMENTS)} functions)")
        return 0
    _rewrite_jar(jar_path, updates)
    print(f"PATCHED {len(updates)} crimson_curse functions -> {jar_path}")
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

        # 3. ZIP integrity + nested JiJ STORED check + ZERO worldgen JSON diff
        bad_jij = 0
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(c1, "r") as znew:
            tz = znew.testzip()
            if tz is not None:
                print(f"SELF_TEST FAIL: testzip={tz}", file=sys.stderr)
                return 2
            for info in znew.infolist():
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
                if "/worldgen/" in info.filename and info.filename.endswith(".json"):
                    if zorig.read(info.filename) != znew.read(info.filename):
                        print(f"SELF_TEST FAIL: worldgen JSON modified: {info.filename}", file=sys.stderr)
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

        print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None BAD_JIJ=0 WORLDGEN_DIFF=0 sha256={h1[:16]}")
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
