#!/usr/bin/env python3
"""Verify OalgoCraft gear registrations, local assets, translations, and progression."""
from __future__ import annotations

import json
import re
import struct
import zlib
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "scripts" / "gear_spec.json"
STARTUP_PATH = ROOT / "kubejs/startup_scripts/oalgocraft_gear.js"
RECIPES_PATH = ROOT / "kubejs/server_scripts/oalgocraft_gear_recipes.js"
JEI_CLEANUP_PATH = ROOT / "kubejs/client_scripts/jei_cleanup.js"
UNIFY_LOOT_PATH = ROOT / "kubejs/server_scripts/unify_loot.js"
UNIFY_RECIPES_PATH = ROOT / "kubejs/server_scripts/unify_recipes.js"
DATA_DIR = ROOT / "kubejs/data"
EN_PATH = ROOT / "kubejs/assets/oalgocraft/lang/en_us.json"
IT_PATH = ROOT / "kubejs/assets/oalgocraft/lang/it_it.json"
AGE_IDS = [
    "primitive", "stone", "copper", "bronze", "wrought_iron", "medieval_steel",
    "arcane_steel", "industrial_steel", "voltaic", "irradiated", "titanium",
    "quantum", "celestial_gold", "dimensional", "abyssal", "singularity",
]
QUEST_AGE_KEYS = [
    "primitive", "stone", "copper", "bronze", "iron", "medieval", "renaissance", "industrial",
    "electrical", "atomic", "futuristic", "cosmic", "divine", "dimensional", "oblivion", "singularity",
]
SPECIAL_ITEMS = {
    **{f"oalgocraft:relic_{key}": age for age, key in enumerate(QUEST_AGE_KEYS, 1)},
    **{f"oalgocraft:attunement_age{age:02d}": age for age in (7, 9, 13, 14, 15, 16)},
    "oalgocraft:age_guide": 1,
    "oalgocraft:singularity_catalyst": 16,
}
GEAR_TYPES = [
    "pickaxe", "axe", "shovel", "hoe", "sword", "spear", "dagger", "greatsword",
    "halberd", "battle_axe", "helmet", "chestplate", "leggings", "boots",
]
CHECK_FIELDS = {
    "pickaxe": ("durability", "harvest_level", "mining_speed", "attack_damage", "attack_speed", "enchantability"),
    "axe": ("durability", "harvest_level", "mining_speed", "attack_damage", "attack_speed", "enchantability"),
    "shovel": ("durability", "harvest_level", "mining_speed", "attack_damage", "attack_speed", "enchantability"),
    "hoe": ("durability", "harvest_level", "mining_speed", "attack_damage", "attack_speed", "enchantability"),
    "sword": ("durability", "attack_damage", "attack_speed", "enchantability"),
    "spear": ("durability", "attack_damage", "attack_speed", "enchantability"),
    "dagger": ("durability", "attack_damage", "attack_speed", "enchantability"),
    "greatsword": ("durability", "attack_damage", "attack_speed", "enchantability"),
    "halberd": ("durability", "attack_damage", "attack_speed", "enchantability"),
    "battle_axe": ("durability", "attack_damage", "attack_speed", "enchantability"),
    "helmet": ("durability", "armor", "toughness", "enchantability", "knockback_resistance"),
    "chestplate": ("durability", "armor", "toughness", "enchantability", "knockback_resistance"),
    "leggings": ("durability", "armor", "toughness", "enchantability", "knockback_resistance"),
    "boots": ("durability", "armor", "toughness", "enchantability", "knockback_resistance"),
}


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


def _png_size(path: Path) -> tuple[int, int]:
    """Read PNG (width, height) using stdlib only while validating signature, IHDR, chunk CRCs, and IEND."""
    data = path.read_bytes()
    if len(data) < 8 or data[:8] != PNG_SIGNATURE:
        raise ValueError("invalid PNG signature")
    pos = 8
    size: tuple[int, int] | None = None
    saw_iend = False
    first = True
    while pos < len(data):
        if pos + 12 > len(data):
            raise ValueError("truncated PNG chunk header")
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = data[pos + 4:pos + 8]
        c_end = pos + 8 + length
        if c_end + 4 > len(data):
            raise ValueError(f"truncated PNG chunk {ctype!r}")
        payload = data[pos + 8:c_end]
        expected_crc = struct.unpack_from(">I", data, c_end)[0]
        actual_crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise ValueError(f"CRC mismatch in PNG chunk {ctype!r}")
        if first:
            if ctype != b"IHDR" or length != 13:
                raise ValueError("first PNG chunk must be 13-byte IHDR")
            w, h = struct.unpack_from(">II", payload, 0)
            if w <= 0 or h <= 0:
                raise ValueError(f"non-positive PNG dimensions: {w}x{h}")
            size = (w, h)
            first = False
        pos = c_end + 4
        if ctype == b"IEND":
            if length != 0:
                raise ValueError("IEND chunk must be empty")
            saw_iend = True
            break
    if size is None or not saw_iend:
        raise ValueError("PNG missing IHDR or IEND chunk")
    if pos != len(data):
        raise ValueError("trailing bytes after PNG IEND chunk")
    return size


def _check_png_size(path: Path, expected: tuple[int, int], label: str) -> None:
    try:
        actual = _png_size(path)
    except (OSError, ValueError) as exc:
        fail(f"invalid PNG for {label}: {exc}")
    if actual != expected:
        fail(f"{label} is {actual}, expected {expected[0]}x{expected[1]}")


def _extract_js_numbers(source: str, name: str) -> list[float]:
    match = re.search(rf"const {name} = \[(.*?)\];", source, re.S)
    if not match:
        fail(f"missing array {name} in oalgocraft_gear.js")
    return [float(x) if "." in x else int(x) for x in re.findall(r"-?\d+(?:\.\d+)?", match.group(1))]


def check_startup_stats_match_spec(startup: str, spec: dict) -> None:
    tool_dur = _extract_js_numbers(startup, "TOOL_DURABILITY")
    armor_dur = _extract_js_numbers(startup, "ARMOR_DURABILITY")
    mining = _extract_js_numbers(startup, "MINING_SPEED")
    dmg_bonus = _extract_js_numbers(startup, "DAMAGE_BONUS")
    ench = _extract_js_numbers(startup, "ENCHANTABILITY")
    harvest = _extract_js_numbers(startup, "HARVEST_LEVEL")
    tough = _extract_js_numbers(startup, "TOUGHNESS")
    kb = _extract_js_numbers(startup, "KNOCKBACK")
    armor_block = re.search(r"const ARMOR = \[(.*?)\];", startup, re.S)
    if not armor_block:
        fail("missing array ARMOR in oalgocraft_gear.js")
    armor = [
        {"helmet": int(a), "chestplate": int(b), "leggings": int(c), "boots": int(d)}
        for a, b, c, d in re.findall(
            r"\{helmet:(\d+),chestplate:(\d+),leggings:(\d+),boots:(\d+)\}", armor_block.group(1)
        )
    ]
    if len(armor) != 16:
        fail(f"expected 16 ARMOR entries in oalgocraft_gear.js, found {len(armor)}")

    def parse_obj(name: str) -> dict[str, float]:
        block = re.search(rf"const {name} = \{{(.*?)\}};", startup, re.S)
        if not block:
            fail(f"missing map {name} in oalgocraft_gear.js")
        return {k: float(v) for k, v in re.findall(r"([a-z_]+):(\d+(?:\.\d+)?)", block.group(1))}

    base_dmg = parse_obj("BASE_DAMAGE")
    tool_speed = parse_obj("TOOL_ATTACK_SPEED")
    weapon_speed = parse_obj("WEAPON_ATTACK_SPEED")
    for item_id, entry in spec.items():
        kind = entry["type"]
        if kind == "material":
            continue
        i = entry["age"] - 1
        stats = entry["stats"]
        if kind in ("helmet", "chestplate", "leggings", "boots"):
            expected = {
                "durability": armor_dur[i], "armor": armor[i][kind],
                "toughness": tough[i], "enchantability": ench[i],
                "knockback_resistance": kb[i],
            }
        elif kind in tool_speed:
            expected = {
                "durability": tool_dur[i], "harvest_level": harvest[i],
                "mining_speed": mining[i], "attack_damage": round(base_dmg[kind] + 1 + dmg_bonus[i], 4),
                "attack_speed": tool_speed[kind], "enchantability": ench[i],
            }
        else:
            expected = {
                "durability": tool_dur[i], "attack_damage": round(base_dmg[kind] + 1 + dmg_bonus[i], 4),
                "attack_speed": round(weapon_speed[kind] + 0.025 * i, 4), "enchantability": ench[i],
            }
        for field, exp_val in expected.items():
            if abs(float(stats[field]) - float(exp_val)) > 1e-6:
                fail(f"{item_id}.{field} mismatch: gear_spec.json={stats[field]} vs oalgocraft_gear.js={exp_val}")


def _norm_shaped_pattern(pattern: list[str], ingredients: dict[str, str]) -> tuple[tuple[str, ...], ...]:
    rows = [tuple(ingredients.get(ch, "") for ch in row) for row in pattern]
    while rows and all(c == "" for c in rows[0]):
        rows.pop(0)
    while rows and all(c == "" for c in rows[-1]):
        rows.pop()
    if not rows:
        return ()
    width = max(len(r) for r in rows)
    rows = [r + ("",) * (width - len(r)) for r in rows]
    c0 = min(i for r in rows for i, c in enumerate(r) if c != "")
    c1 = max(i for r in rows for i, c in enumerate(r) if c != "")
    trimmed = tuple(r[c0:c1 + 1] for r in rows)
    mirrored = tuple(tuple(reversed(r)) for r in trimmed)
    return min(trimmed, mirrored)


def check_gear_recipes_no_collisions() -> None:
    text = RECIPES_PATH.read_text(encoding="utf-8")
    handles_m = re.search(r"const HANDLES = \[(.*?)\];", text, re.S)
    mats_m = re.search(r"const RECIPE_MATERIAL = \[(.*?)\];", text, re.S)
    shapes_m = re.search(r"const SHAPES = \{(.*?)\};", text, re.S)
    if not (handles_m and mats_m and shapes_m):
        fail("oalgocraft_gear_recipes.js is missing HANDLES, RECIPE_MATERIAL, or SHAPES")
    handles = re.findall(r"'([^']+)'", handles_m.group(1))
    mats = re.findall(r"'([^']+)'", mats_m.group(1))
    shapes = {}
    for line in shapes_m.group(1).splitlines():
        m = re.match(r"\s*([a-z_]+)\s*:\s*\[(.*?)\]", line)
        if m:
            shapes[m.group(1)] = re.findall(r"'([^']*)'", m.group(2))

    def extract_list(var: str) -> list[dict]:
        m = re.search(rf"const {var} = \[(.*?)\];", text, re.S)
        if not m:
            fail(f"missing {var} in oalgocraft_gear_recipes.js")
        ternary_re = re.compile(r"\(Platform\.isLoaded\('[^']+'\)\s*\?\s*'([^']+)'\s*:\s*'([^']+)'\)")
        out = []
        for line in m.group(1).splitlines():
            line = line.strip().rstrip(",")
            if not line.startswith("{"):
                continue
            variants = (
                [ternary_re.sub(rf"'\g<{idx}>'", line) for idx in (1, 2)]
                if ternary_re.search(line)
                else [line]
            )
            for variant in variants:
                raw_json = re.sub(r"([,{])\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:", r'\1"\2":', variant).replace("'", '"')
                out.append(json.loads(raw_json))
        return out

    seen: dict[tuple[tuple[str, ...], ...], str] = {}

    def record(out_id: str, pattern: list[str], ingredients: dict[str, str]) -> None:
        key = _norm_shaped_pattern(pattern, ingredients)
        if key in seen and seen[key] != out_id:
            fail(f"shaped recipe collision in oalgocraft_gear_recipes.js: {out_id} == {seen[key]}")
        seen[key] = out_id

    for r in extract_list("MATERIAL_RECIPES"):
        record(f"oalgocraft:{r['id']}", r["pattern"], r["ingredients"])
    for r in extract_list("RELIC_RECIPES"):
        record(f"oalgocraft:relic_{r['age']}", r["pattern"], r["ingredients"])
    for r in extract_list("ATTUNEMENT_RECIPES"):
        record(f"oalgocraft:attunement_age{r['age']:02d}", r["pattern"], r["ingredients"])
    for i, age_id in enumerate(AGE_IDS):
        for kind in GEAR_TYPES:
            ing = {"M": mats[i]}
            if "H" in "".join(shapes[kind]):
                ing["H"] = handles[i]
            record(f"oalgocraft:{age_id}_{kind}", shapes[kind], ing)


def check_disabled_gear_hidden_in_jei() -> None:
    jc_text = JEI_CLEANUP_PATH.read_text(encoding="utf-8")
    m = re.search(r"var hiddenDuplicateGear = \[(.*?)\];", jc_text, re.S)
    if not m:
        fail("jei_cleanup.js is missing hiddenDuplicateGear")
    hidden = set(re.findall(r"'([a-z0-9_]+:[a-z0-9_]+)'", m.group(1)))
    missing = []
    recipe_paths: list[Path] = []
    for ns_dir in sorted(DATA_DIR.iterdir()):
        recipe_dir = ns_dir / "recipe"
        if recipe_dir.is_dir():
            recipe_paths.extend(sorted(recipe_dir.rglob("*.json")))
    for path in recipe_paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        res = data.get("result")
        if not (isinstance(res, dict) and res.get("id") == "minecraft:barrier"):
            continue
        rel = path.relative_to(DATA_DIR).as_posix()
        ns = rel.split("/")[0]
        stem = path.stem
        matched = any(
            it.startswith(ns + ":") and (
                it.split(":", 1)[1] == stem
                or it.split(":", 1)[1] == stem.removesuffix("_smithing")
                or (
                    ns == "mekanismtools"
                    and (
                        ("bronze" in rel and it.split(":", 1)[1] == f"bronze_{stem}")
                        or ("steel" in rel and it.split(":", 1)[1] == f"steel_{stem}")
                    )
                )
            )
            for it in hidden
        )
        if not matched:
            missing.append(rel)
    if missing:
        fail(f"barrier-disabled duplicate gear recipes missing from jei_cleanup.js: {missing}")


def check_unify_script_parity() -> None:
    ul_text = UNIFY_LOOT_PATH.read_text(encoding="utf-8")
    ur_text = UNIFY_RECIPES_PATH.read_text(encoding="utf-8")
    ul_block = re.search(r"const STATIC_REPLACEMENTS = \{(.*?)\};", ul_text, re.S)
    ur_block = re.search(r"const FALLBACK_UNIFIED_TAGS = \{(.*?)\};", ur_text, re.S)
    if not (ul_block and ur_block):
        fail("missing STATIC_REPLACEMENTS or FALLBACK_UNIFIED_TAGS in unify scripts")
    ul_map = dict(re.findall(r"'([a-z0-9_.-]+:[a-z0-9_./-]+)'\s*:\s*'([a-z0-9_.-]+:[a-z0-9_./-]+)'", ul_block.group(1)))
    ur_map: dict[str, str] = {}
    for m in re.finditer(
        r"'([a-z0-9_.-]+:[a-z0-9_./-]+)'\s*:\s*\{\s*canonical:\s*'([^']+)',\s*items:\s*\[([^\]]+)\]",
        ur_block.group(1),
    ):
        canon = m.group(2)
        for item_id in re.findall(r"'([^']+)'", m.group(3)):
            if item_id != canon:
                ur_map[item_id] = canon
    if ul_map != ur_map:
        only_ul = sorted(set(ul_map) - set(ur_map))
        only_ur = sorted(set(ur_map) - set(ul_map))
        diff = sorted((k, ul_map[k], ur_map[k]) for k in set(ul_map) & set(ur_map) if ul_map[k] != ur_map[k])
        fail(f"unify_loot.js / unify_recipes.js drift: only_loot={only_ul}, only_recipes={only_ur}, diff={diff}")


def main() -> None:
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    startup = STARTUP_PATH.read_text(encoding="utf-8")
    en = json.loads(EN_PATH.read_text(encoding="utf-8"))
    it = json.loads(IT_PATH.read_text(encoding="utf-8"))

    if "const id = 'oalgocraft:' + age.id + '_' + kind;" not in startup:
        fail("startup script is missing the dynamic Age item id registration")
    if "event.create(id, builderType)" not in startup:
        fail("startup script is missing the tool/weapon/armor item registration")
    if "event.create('oalgocraft:' + material.id)" not in startup:
        fail("startup script is missing base material item registration")
    for slug in AGE_IDS:
        if f"'{slug}'" not in startup:
            fail(f"Age id is absent from startup script: {slug}")
    for kind in GEAR_TYPES:
        if f"'{kind}'" not in startup:
            fail(f"gear type is absent from startup script: {kind}")

    for item_id in SPECIAL_ITEMS:
        path = item_id.split(":", 1)[1]
        texture_path = ROOT / "kubejs/assets/oalgocraft/textures/item" / f"{path}.png"
        if not texture_path.is_file():
            fail(f"missing special progression texture: {texture_path.relative_to(ROOT)}")
        _check_png_size(texture_path, (16, 16), f"{item_id} texture")
        for language, data in (("en_us", en), ("it_it", it)):
            if f"item.oalgocraft.{path}" not in data:
                fail(f"missing {language} lang entry for {item_id}")
    for path in (
        "event.create('oalgocraft:relic_' + QUEST_AGE_KEYS[index])",
        "event.create('oalgocraft:attunement_age' + String(ageNumber).padStart(2, '0'))",
        "event.create('oalgocraft:age_guide')", "event.create('oalgocraft:singularity_catalyst')",
    ):
        if path not in startup:
            fail(f"missing special progression item registration: {path}")

    ages_by_type = {kind: set() for kind in GEAR_TYPES}
    stats_by_type = {kind: {} for kind in GEAR_TYPES}
    material_count = 0
    for item_id, entry in spec.items():
        if not item_id.startswith("oalgocraft:"):
            fail(f"{item_id} is outside the oalgocraft namespace")
        path = item_id.split(":", 1)[1]
        texture_path = ROOT / "kubejs/assets/oalgocraft/textures/item" / f"{path}.png"
        if not texture_path.is_file():
            fail(f"missing item texture: {texture_path.relative_to(ROOT)}")
        _check_png_size(texture_path, (16, 16), f"{item_id} texture")

        lang_key = f"item.oalgocraft.{path}"
        if lang_key not in en:
            fail(f"missing en_us lang entry: {lang_key}")
        if lang_key not in it:
            fail(f"missing it_it lang entry: {lang_key}")
        age = entry.get("age")
        kind = entry.get("type")
        stats = entry.get("stats")
        if type(age) is not int or not 1 <= age <= 16:
            fail(f"invalid Age for {item_id}: {age}")
        if not isinstance(stats, dict):
            fail(f"stats must be an object for {item_id}")

        if kind == "material":
            material_path = path
            if f"id:'{material_path}'" not in startup:
                fail(f"base material is absent from startup registration: {item_id}")
            material_count += 1
            continue
        if kind not in CHECK_FIELDS:
            fail(f"unknown gear type for {item_id}: {kind}")
        age_slug = AGE_IDS[age - 1]
        if path != f"{age_slug}_{kind}":
            fail(f"item id does not match its Age/type: {item_id}")
        ages_by_type[kind].add(age)
        if age in stats_by_type[kind]:
            fail(f"duplicate {kind} item for Age {age}")
        stats_by_type[kind][age] = stats
        for field in CHECK_FIELDS[kind]:
            if field not in stats or not isinstance(stats[field], (int, float)):
                fail(f"missing numeric {field} in {item_id}")

    expected_ages = set(range(1, 17))
    for kind, fields in CHECK_FIELDS.items():
        if ages_by_type[kind] != expected_ages:
            fail(f"{kind} must have one item in every Age 1-16")
        for field in fields:
            values = [stats_by_type[kind][age][field] for age in range(1, 17)]
            if any(values[index] > values[index + 1] for index in range(15)):
                fail(f"{kind}.{field} is not monotonic: {values}")

    for slug in AGE_IDS:
        for layer in (1, 2):
            path = ROOT / "kubejs/assets/oalgocraft/textures/models/armor" / f"{slug}_layer_{layer}.png"
            if not path.is_file():
                fail(f"missing worn armor texture: {path.relative_to(ROOT)}")
            _check_png_size(path, (64, 32), str(path.relative_to(ROOT)))

    # Minecraft 26.4 draws worn armor from equipment/<asset id>.json only: without it the set is invisible when worn.
    if "McEquipmentAssets.ROOT_ID, Identifier26.fromNamespaceAndPath('oalgocraft', age.id)" not in startup:
        fail("startup script does not name the armor equipment asset oalgocraft:<age>")
    for slug in AGE_IDS:
        asset_path = ROOT / "kubejs/assets/oalgocraft/equipment" / f"{slug}.json"
        if not asset_path.is_file():
            fail(f"missing equipment asset, the armor would be invisible: {asset_path.relative_to(ROOT)}")
        layers = json.loads(asset_path.read_text(encoding="utf-8")).get("layers", {})
        for layer_type in ("humanoid", "humanoid_leggings"):
            if not layers.get(layer_type):
                fail(f"{asset_path.relative_to(ROOT)} has no {layer_type} layer")
        for layer_type, entries in layers.items():
            for entry in entries:
                namespace, name = entry["texture"].split(":", 1)
                path = ROOT / "kubejs/assets" / namespace / "textures/entity/equipment" / layer_type / f"{name}.png"
                if not path.is_file():
                    fail(f"{asset_path.relative_to(ROOT)} uses a missing texture: {path.relative_to(ROOT)}")
                _check_png_size(path, (64, 32), str(path.relative_to(ROOT)))

    for event_name in (
        "ItemEvents.toolTierRegistry",
        "StartupEvents.registry('armor_material'",
        "StartupEvents.registry('item'",
    ):
        if event_name not in startup:
            fail(f"missing startup registry event: {event_name}")

    check_startup_stats_match_spec(startup, spec)
    check_gear_recipes_no_collisions()
    check_disabled_gear_hidden_in_jei()
    check_unify_script_parity()

    gear_count = sum(len(ages) for ages in ages_by_type.values())
    if gear_count != 224 or material_count != 11 or len(spec) != 235:
        fail(f"unexpected gear totals: {gear_count} gear, {material_count} materials, {len(spec)} total")
    print(f"PASS: {gear_count} gear items, {material_count} materials, and {len(SPECIAL_ITEMS)} progression items; {len(spec) + len(SPECIAL_ITEMS)} total custom icons.")
    print("PASS: textures and dimensions, English/Italian names, startup registration paths, armor layers, and monotonic stats.")
    print("PASS: gear_spec parity, zero gear recipe collisions, JEI duplicate coverage, and unify script parity.")


if __name__ == "__main__":
    main()
