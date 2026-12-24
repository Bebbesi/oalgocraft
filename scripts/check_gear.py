#!/usr/bin/env python3
"""Verify OalgoCraft gear registrations, local assets, translations, and progression."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "scripts" / "gear_spec.json"
STARTUP_PATH = ROOT / "kubejs/startup_scripts/oalgocraft_gear.js"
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
        with Image.open(texture_path) as image:
            if image.size != (16, 16):
                fail(f"{item_id} texture is {image.size}, expected 16x16")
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
        try:
            with Image.open(texture_path) as image:
                if image.size != (16, 16):
                    fail(f"{item_id} texture is {image.size}, expected 16x16")
        except OSError as exc:
            fail(f"invalid PNG for {item_id}: {exc}")

        lang_key = f"item.oalgocraft.{path}"
        if lang_key not in en:
            fail(f"missing en_us lang entry: {lang_key}")
        if lang_key not in it:
            fail(f"missing it_it lang entry: {lang_key}")
        age = entry.get("age")
        kind = entry.get("type")
        stats = entry.get("stats")
        if not isinstance(age, int) or not 1 <= age <= 16:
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
            fail(f"{kind} must have one item in every Age 1–16")
        for field in fields:
            values = [stats_by_type[kind][age][field] for age in range(1, 17)]
            if any(values[index] > values[index + 1] for index in range(15)):
                fail(f"{kind}.{field} is not monotonic: {values}")

    for slug in AGE_IDS:
        for layer in (1, 2):
            path = ROOT / "kubejs/assets/oalgocraft/textures/models/armor" / f"{slug}_layer_{layer}.png"
            if not path.is_file():
                fail(f"missing worn armor texture: {path.relative_to(ROOT)}")
            with Image.open(path) as image:
                if image.size != (64, 32):
                    fail(f"{path.relative_to(ROOT)} is {image.size}, expected 64x32")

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
                with Image.open(path) as image:
                    if image.size != (64, 32):
                        fail(f"{path.relative_to(ROOT)} is {image.size}, expected 64x32")

    for event_name in (
        "ItemEvents.toolTierRegistry",
        "StartupEvents.registry('armor_material'",
        "StartupEvents.registry('item'",
    ):
        if event_name not in startup:
            fail(f"missing startup registry event: {event_name}")

    gear_count = sum(len(ages) for ages in ages_by_type.values())
    if gear_count != 224 or material_count != 11 or len(spec) != 235:
        fail(f"unexpected gear totals: {gear_count} gear, {material_count} materials, {len(spec)} total")
    print(f"PASS: {gear_count} gear items, {material_count} materials, and {len(SPECIAL_ITEMS)} progression items; {len(spec) + len(SPECIAL_ITEMS)} total custom icons.")
    print("PASS: textures and dimensions, English/Italian names, startup registration paths, armor layers, and monotonic stats.")


if __name__ == "__main__":
    main()
