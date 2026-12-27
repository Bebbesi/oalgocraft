#!/usr/bin/env python3
"""Deterministic, idempotent datapack patcher for Worldgen-Suite-26.4.jar (log27).

Targets `data/crimson_curse/function/*.mcfunction` inside `Worldgen-Suite-26.4.jar`
with ZERO worldgen JSON edits (preserves SeedGen fingerprint bit-for-bit) and
preserves existing #1127 `patch_crimson_curse_sunburn_26_4.py` edits untouched.

Fixes:
  1. SRV-3 (P1): Normalizes unnamespaced item component keys (`custom_model_data`,
     `trim`, `enchantments`, `attribute_modifiers`, quoted or unquoted) inside
     `components:{...}` blocks across all `data/crimson_curse/function/*.mcfunction`
     to canonical `"minecraft:<key>"` form. Prevents `CompoundTag.merge` in
     `data merge entity` (e.g. `raid_bomber_bomb.mcfunction` on `ItemDisplay['Sky Bomber']`)
     from producing both `"minecraft:custom_model_data"` and `"custom_model_data"`,
     which failed `DataComponentPatch.CODEC` with:
     `Duplicate entry for key: PatchKey[type=minecraft:custom_model_data]`.

  2. KAY-6 (P1): Repairs 12 broken/truncated vanilla sound event IDs in `/playsound`
     commands across all `data/crimson_curse/function/*.mcfunction` (e.g.
     `crimsonified_mob.mcfunction`, `decayed_mob.mcfunction`,
     `crimsonified_human_{ambient,hurt,death}_sound*.mcfunction`, etc.), where
     `zombie.`, `player.`, and `horse.` segments were stripped from vanilla sound
     event names (`entity.infect` -> `minecraft:entity.zombie.infect`,
     `entity.ambient` -> `minecraft:entity.zombie.ambient`,
     `entity.hurt` -> `minecraft:entity.zombie.hurt`,
     `entity.death` -> `minecraft:entity.zombie.death`, etc.).

Note on SRV-4:
  `repurposed_structures:cities/overworld/start_pool` (`fat_tower_top=1`) is a
  rare jigsaw bounding-box / branch-layout edge case (1x) in RS piece-limited
  placement (`city_overworld.json` `size: 5` vs `rs_pieces_spawn_counts` requiring
  2x `fat_tower_top`). Left untouched to avoid altering worldgen / SeedGen.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\log27-staged\Worldgen-Suite-26.4.jar")
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)
CC_FUNC_PREFIX = "data/crimson_curse/function/"

UNNAMESPACED_COMPONENT_KEYS: dict[str, str] = {
    "custom_model_data": '"minecraft:custom_model_data"',
    '"custom_model_data"': '"minecraft:custom_model_data"',
    "trim": '"minecraft:trim"',
    '"trim"': '"minecraft:trim"',
    "enchantments": '"minecraft:enchantments"',
    '"enchantments"': '"minecraft:enchantments"',
    "attribute_modifiers": '"minecraft:attribute_modifiers"',
    '"attribute_modifiers"': '"minecraft:attribute_modifiers"',
}

PLAYSOUND_FIXES: dict[str, str] = {
    "entity.ambient": "minecraft:entity.zombie.ambient",
    "entity.death": "minecraft:entity.zombie.death",
    "entity.hurt": "minecraft:entity.zombie.hurt",
    "entity.infect": "minecraft:entity.zombie.infect",
    "entity.attack_iron_door": "minecraft:entity.zombie.attack_iron_door",
    "entity.attack_wooden_door": "minecraft:entity.zombie.attack_wooden_door",
    "entity.break_wooden_door": "minecraft:entity.zombie.break_wooden_door",
    "entity.attack.knockback": "minecraft:entity.player.attack.knockback",
    "entity.attack.strong": "minecraft:entity.player.attack.strong",
    "entity.attack.sweep": "minecraft:entity.player.attack.sweep",
    "entity.skeleton_ambient": "minecraft:entity.skeleton_horse.ambient",
    "entity.skeleton_death": "minecraft:entity.skeleton_horse.death",
}

COMPONENTS_OPEN_RE = re.compile(r"\bcomponents\s*:\s*\{")
PLAYSOUND_RE = re.compile(r"(\bplaysound\s+)(\S+)")


def _normalize_components_body(body: str) -> tuple[str, int]:
    """Normalize top-level unnamespaced component keys inside a `components:{...}` body."""
    out: list[str] = []
    changes = 0
    i = 0
    n = len(body)
    depth = 0
    in_str = False
    str_ch = ""
    expect_key = True

    while i < n:
        ch = body[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(body[i + 1])
                i += 2
                continue
            if ch == str_ch:
                in_str = False
            i += 1
            continue

        if depth == 0 and expect_key:
            # Skip leading whitespace
            ws_start = i
            while i < n and body[i] in " \t":
                i += 1
            if i > ws_start:
                out.append(body[ws_start:i])
            if i >= n:
                break
            # Read key up to ':' at depth 0
            key_start = i
            if body[i] in ('"', "'"):
                q = body[i]
                i += 1
                while i < n and body[i] != q:
                    if body[i] == "\\" and i + 1 < n:
                        i += 2
                    else:
                        i += 1
                if i < n:
                    i += 1
            else:
                while i < n and body[i] not in ": \t,{}[]":
                    i += 1
            raw_key = body[key_start:i]
            # Check if followed by optional whitespace and ':'
            j = i
            while j < n and body[j] in " \t":
                j += 1
            if j < n and body[j] == ":":
                replacement = UNNAMESPACED_COMPONENT_KEYS.get(raw_key)
                if replacement is not None and replacement != raw_key:
                    out.append(replacement)
                    changes += 1
                else:
                    out.append(raw_key)
                out.append(body[i : j + 1])
                i = j + 1
                expect_key = False
                continue
            else:
                out.append(raw_key)
                expect_key = False
                continue

        if ch in ('"', "'"):
            in_str = True
            str_ch = ch
            out.append(ch)
            i += 1
            continue

        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            expect_key = True

        out.append(ch)
        i += 1

    return "".join(out), changes


def _patch_line_components(line: str) -> tuple[str, int]:
    """Normalize unnamespaced component keys inside every `components:{...}` on a line."""
    if "components" not in line:
        return line, 0
    total_changes = 0
    out: list[str] = []
    pos = 0
    n = len(line)
    while pos < n:
        m = COMPONENTS_OPEN_RE.search(line, pos)
        if not m:
            out.append(line[pos:])
            break
        out.append(line[pos : m.end()])
        start = m.end()
        # Find matching '}' respecting quotes and nested braces
        depth = 1
        i = start
        in_str = False
        str_ch = ""
        while i < n and depth > 0:
            ch = line[i]
            if in_str:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == str_ch:
                    in_str = False
            else:
                if ch in ('"', "'"):
                    in_str = True
                    str_ch = ch
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
            i += 1
        if depth != 0:
            # Unbalanced braces; leave untouched safely
            out.append(line[start:])
            break
        body = line[start:i]
        new_body, chg = _normalize_components_body(body)
        total_changes += chg
        out.append(new_body)
        out.append("}")
        pos = i + 1
    return "".join(out), total_changes


def _patch_line_playsound(line: str) -> tuple[str, int]:
    """Repair broken/truncated vanilla sound event IDs in playsound commands."""
    if "playsound" not in line:
        return line, 0
    changes = 0

    def _repl(m: re.Match[str]) -> str:
        nonlocal changes
        prefix, sid = m.group(1), m.group(2)
        bare = sid[len("minecraft:") :] if sid.startswith("minecraft:") else sid
        fixed = PLAYSOUND_FIXES.get(bare)
        if fixed is not None and fixed != sid:
            changes += 1
            return prefix + fixed
        return m.group(0)

    new_line = PLAYSOUND_RE.sub(_repl, line)
    return new_line, changes


def patch_mcfunction_text(text: str) -> tuple[str, int, int]:
    """Patch one `.mcfunction` file. Returns (new_text, comp_fixes, sound_fixes)."""
    crlf = "\r\n" in text
    norm = text.replace("\r\n", "\n")
    lines = norm.split("\n")
    comp_total = 0
    sound_total = 0
    new_lines: list[str] = []
    for line in lines:
        line, c = _patch_line_components(line)
        line, s = _patch_line_playsound(line)
        comp_total += c
        sound_total += s
        new_lines.append(line)
    if comp_total == 0 and sound_total == 0:
        return text, 0, 0
    patched = "\n".join(new_lines)
    if crlf:
        patched = patched.replace("\n", "\r\n")
    return patched, comp_total, sound_total


def _is_target_entry(name: str) -> bool:
    return name.startswith(CC_FUNC_PREFIX) and name.endswith(".mcfunction")


def _compress_type_for(info: zipfile.ZipInfo) -> int:
    name = info.filename
    if name.endswith("/") or (name.startswith("META-INF/jarjar/") and name.endswith(".jar")):
        return zipfile.ZIP_STORED
    if info.compress_type == zipfile.ZIP_STORED:
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    target_count = 0
    unpatched_files = 0
    comp_needed = 0
    sound_needed = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in zf.namelist():
            if not _is_target_entry(name):
                continue
            target_count += 1
            text = zf.read(name).decode("utf-8")
            _, c, s = patch_mcfunction_text(text)
            if c or s:
                unpatched_files += 1
                comp_needed += c
                sound_needed += s
    if target_count == 0:
        print(f"MISSING_ENTRIES: no {CC_FUNC_PREFIX}*.mcfunction in {jar_path}", file=sys.stderr)
        return 2
    if unpatched_files == 0:
        print(f"{jar_path.name}: PATCHED (checked {target_count} mcfunctions)")
        return 0
    print(
        f"{jar_path.name}: UNPATCHED "
        f"(files={unpatched_files}, comp_fixes={comp_needed}, sound_fixes={sound_needed})"
    )
    return 1


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="log27_worldgen_") as td:
        out_jar = Path(td) / jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zin:
            replacements: dict[str, bytes] = {}
            target_count = 0
            comp_total = 0
            sound_total = 0
            for info in zin.infolist():
                name = info.filename
                if not _is_target_entry(name):
                    continue
                target_count += 1
                text = zin.read(name).decode("utf-8")
                patched_text, c, s = patch_mcfunction_text(text)
                if c or s:
                    replacements[name] = patched_text.encode("utf-8")
                    comp_total += c
                    sound_total += s
            if target_count == 0:
                print(f"MISSING_ENTRIES: no {CC_FUNC_PREFIX}*.mcfunction in {jar_path}", file=sys.stderr)
                return 2
            if not replacements:
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0

            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = _compress_type_for(info)
                    new_info.external_attr = info.external_attr
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)

    print(
        f"{jar_path.name}: PATCHED_OK files={len(replacements)} "
        f"comp_fixes={comp_total} sound_fixes={sound_total} sha256={sha256_file(jar_path)}"
    )
    return 0


def self_test() -> int:
    sample_raid = (
        'data merge entity @s[tag=Raid_Bomber0] '
        '{item:{id:"book",count:1,components:{custom_model_data:{floats:[5450226f]}}},'
        'Tags:["Raid_Bomber1"]}\r\n'
    )
    sample_rapier = (
        '$item modify entity @s weapon.mainhand '
        '{type:"minecraft:set_components",components:{"custom_model_data":{floats:[545009f]}$(x)}}\n'
    )
    sample_mob = (
        "playsound entity.infect hostile @a ~ ~ ~ 3 1\r\n"
        "execute as @s[scores={Ambient_Sound=20}] run playsound entity.ambient hostile @a ~ ~ ~ 1.5 0.7\r\n"
        "playsound entity.hurt hostile @a ~ ~ ~ 1 0.7\r\n"
        "playsound entity.death hostile @a ~ ~ ~ 1.5 0.7\r\n"
        "playsound entity.attack_iron_door hostile @a ~ ~ ~ 2 1\r\n"
        "playsound entity.attack.sweep player @a ~ ~ ~ 2 2\r\n"
        "playsound entity.skeleton_ambient ambient @a ~ ~ ~ 1000 0\r\n"
        "playsound entity.skeleton_death master @a ~ ~ ~ 1000 0 1\r\n"
        'data merge entity @s {ArmorItems:[{id:"iron_boots",components:{trim:{material:"redstone",pattern:"spire"}}}]}\r\n'
    )
    nested_jar = "META-INF/jarjar/dummy-1.0.jar"
    nested_data = b"PK\x05\x06" + b"\x00" * 18
    worldgen_entry = "data/repurposed_structures/worldgen/structure/city_overworld.json"
    worldgen_data = b'{"size":5}'

    with tempfile.TemporaryDirectory(prefix="log27_worldgen_selftest_") as td:
        tmp = Path(td)
        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(
                    zipfile.ZipInfo(CC_FUNC_PREFIX + "raid_bomber_bomb.mcfunction", date_time=FIXED_ZIP_TIME),
                    sample_raid.encode("utf-8"),
                )
                zf.writestr(
                    zipfile.ZipInfo(CC_FUNC_PREFIX + "purified_rapier_attack.mcfunction", date_time=FIXED_ZIP_TIME),
                    sample_rapier.encode("utf-8"),
                )
                zf.writestr(
                    zipfile.ZipInfo(CC_FUNC_PREFIX + "crimsonified_mob.mcfunction", date_time=FIXED_ZIP_TIME),
                    sample_mob.encode("utf-8"),
                )
                zi_nested = zipfile.ZipInfo(nested_jar, date_time=FIXED_ZIP_TIME)
                zi_nested.compress_type = zipfile.ZIP_STORED
                zf.writestr(zi_nested, nested_data)
                zf.writestr(
                    zipfile.ZipInfo(worldgen_entry, date_time=FIXED_ZIP_TIME),
                    worldgen_data,
                )

        assert check_jar(jar1) == 1, "unpatched jar must fail check (rc=1)"
        assert apply_jar(jar1) == 0, "apply1 failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must pass check (rc=0)"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        assert sha256_file(jar1) == h1, "not idempotent"
        assert apply_jar(jar2) == 0, "apply2 failed"
        assert sha256_file(jar2) == h1, "not deterministic"

        with zipfile.ZipFile(jar1, "r") as zf:
            assert zf.read(worldgen_entry) == worldgen_data, "worldgen JSON modified"
            ni = zf.getinfo(nested_jar)
            assert ni.compress_type == zipfile.ZIP_STORED, "jarjar entry must be ZIP_STORED"
            assert ni.date_time == FIXED_ZIP_TIME, "fixed timestamp not applied"
            raid_out = zf.read(CC_FUNC_PREFIX + "raid_bomber_bomb.mcfunction").decode("utf-8")
            assert 'components:{"minecraft:custom_model_data":{floats:[5450226f]}}' in raid_out
            rapier_out = zf.read(CC_FUNC_PREFIX + "purified_rapier_attack.mcfunction").decode("utf-8")
            assert 'components:{"minecraft:custom_model_data":{floats:[545009f]}$(x)}' in rapier_out
            mob_out = zf.read(CC_FUNC_PREFIX + "crimsonified_mob.mcfunction").decode("utf-8")
            for expected in (
                "playsound minecraft:entity.zombie.infect hostile",
                "playsound minecraft:entity.zombie.ambient hostile",
                "playsound minecraft:entity.zombie.hurt hostile",
                "playsound minecraft:entity.zombie.death hostile",
                "playsound minecraft:entity.zombie.attack_iron_door hostile",
                "playsound minecraft:entity.player.attack.sweep player",
                "playsound minecraft:entity.skeleton_horse.ambient ambient",
                "playsound minecraft:entity.skeleton_horse.death master",
                'components:{"minecraft:trim":{material:"redstone",pattern:"spire"}}',
            ):
                assert expected in mob_out, f"missing expected output: {expected}"

        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=None, help="Target JAR path")
    ap.add_argument("positional_jar", nargs="?", type=Path, default=None, help="Optional positional JAR path")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    jar_path = args.jar or args.positional_jar or DEFAULT_JAR
    if args.check:
        return check_jar(jar_path)
    return apply_jar(jar_path)


if __name__ == "__main__":
    raise SystemExit(main())
