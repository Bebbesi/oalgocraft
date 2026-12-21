#!/usr/bin/env python3
"""Swarm Phase 3h worldgen StructureTemplate NBT & Jigsaw patcher (MC 26.4 / NeoForge 26.4.0.32-beta).
Pure Python stdlib only — data-only, zero bytecode mutations.

Fixes all verified StructureTemplate .nbt & Jigsaw defects across the 26.4 pack:
  A. Legacy Forge entity attributes in structure .nbt files (recursive across entities,
     spawners, mob jars, passengers):
       - forge:entity_gravity      -> minecraft:gravity (deduplicated if already present)
       - forge:swim_speed          -> neoforge:swim_speed (deduplicated if already present)
       - forge:step_height_addition / forge:step_height -> removed (uses MC 26.4 mob default)
  B. Modded BlockEntity empty minecraft:air ItemStacks & camoState (fail MC 26.4 ItemStack.CODEC):
       - pneumaticcraft:display_table: remove Item when id == minecraft:air
       - pneumaticcraft:*:             remove camoState when Name == minecraft:air
       - farmersdelight:cooking_pot:   remove Container when id == minecraft:air
       - ars_nouveau:{alteration_table,scribes_table,imbuement_chamber}:
                                       remove itemStack / armorStack when id == minecraft:air
       - ars_nouveau:{falseweave,mirrorweave,sky_block}:
                                       migrate mimic_state BlockState.CODEC keys Name->id, Properties->properties
       - irons_spellbooks:pedestal:    remove heldItem when id == minecraft:air
       - goety:{cursed_cage,shade_gravestone}:
                                       remove item when id == minecraft:air
       - minecraft:brushable_block:    remove item when id == minecraft:air
  C. Dungeons & Taverns (nova_structures):
       - waystones:* block entities with legacy Forge CompoundTag Items ({Size, Items: []}):
         remove empty Items compound (or unwrap non-empty inner list) so WaystoneBlockEntityBase
         ContainerHelper.loadAllItems decodes cleanly.
       - Jigsaw typo pool "nova_structures:hamlet/jockey" -> "nova_structures:piglin_camp/jockey"
         (verified present in the same jar).
  D. Incendium (and any structure .nbt with MC 26.4 strict-codec violations):
       - Clamp negative float drop chances (e.g. HandDropChances: [-327.0f, -327.0f]) to 0.0f
         (MC 26.4 DropChances.CODEC enforces ExtraCodecs.NON_NEGATIVE_FLOAT).
       - Mixed legacy Count (byte) + modern components ItemStack compounds -> count (int).
       - Legacy integer minecraft:custom_model_data in components -> {floats: [float]}
         (MC 1.21.4+ / 26.4 CustomModelData.CODEC).
  E. Towns & Towers (kaisyn:village/beach_lighthouse):
       - Add missing template pool
         data/kaisyn/worldgen/template_pool/village/beach_lighthouse/villager_lighthouse_master.json
         referencing kaisyn:village/beach_lighthouse/villagers/lighthouse_master, and terminate the
         self-referencing jigsaw inside lighthouse_master.nbt to minecraft:empty.
  F. Gzip trailing-garbage cleanup on valid structure .nbt files (e.g. twilightforest
     lich_tower/grave.nbt & grave_open.nbt).

Matches jars strictly by content (never by filename). Idempotent, deterministic ZIP rewrite
(create_system=3, 0o644<<16, DEFLATE level 6, mtime=0 gzip, preserves STORED JiJ jars & dir attrs,
RFC 822 folded MANIFEST.MF digest stripping, testzip() + exact entry check, 8x500ms atomic replace).

Usage:
    python -B port/tools/patch_swarm_p3h_worldgen_structures_nbt_26_4.py --apply <mods_dir_or_jar>...
    python -B port/tools/patch_swarm_p3h_worldgen_structures_nbt_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

DEFLATE_LEVEL = 6
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

# NBT tag type IDs
TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12

# Legacy Forge attribute fixes
ATTR_RENAME: dict[str, str] = {
    "forge:entity_gravity": "minecraft:gravity",
    "forge:swim_speed": "neoforge:swim_speed",
}
ATTR_DROP: frozenset[str] = frozenset({
    "forge:step_height_addition",
    "forge:step_height",
})

# Modded/vanilla BlockEntity single-slot fields that fail MC 26.4 ItemStack.CODEC on minecraft:air
AIR_ITEM_BE_FIELDS: dict[str, tuple[str, ...]] = {
    "pneumaticcraft:display_table": ("Item",),
    "farmersdelight:cooking_pot": ("Container",),
    "ars_nouveau:alteration_table": ("itemStack", "armorStack"),
    "ars_nouveau:scribes_table": ("itemStack",),
    "ars_nouveau:imbuement_chamber": ("itemStack",),
    "irons_spellbooks:pedestal": ("heldItem",),
    "goety:cursed_cage": ("item",),
    "goety:shade_gravestone": ("item",),
    "minecraft:brushable_block": ("item",),
}

# Pre-filter byte needles so untouched .nbt files are skipped without full tree parsing
QUICK_NEEDLES: tuple[bytes, ...] = (
    b"forge:entity_gravity",
    b"forge:swim_speed",
    b"forge:step_height",
    b"pneumaticcraft:",
    b"farmersdelight:cooking_pot",
    b"ars_nouveau:alteration_table",
    b"ars_nouveau:scribes_table",
    b"ars_nouveau:imbuement_chamber",
    b"irons_spellbooks:pedestal",
    b"goety:cursed_cage",
    b"goety:shade_gravestone",
    b"minecraft:brushable_block",
    b"waystones:",
    b"nova_structures:hamlet/jockey",
    b"kaisyn:village/beach_lighthouse/villagers/lighthouse_master",
    b"mimic_state",
    b"minecraft:custom_model_data",
)


def _has_possible_neg_drop_chance(raw: bytes) -> bool:
    """Fast binary pre-check for negative float values in drop-chance NBT fields."""
    # TAG_List(0x09) + name + TAG_Float(0x05) + int32 count + count*float32
    for key in (b"HandDropChances", b"ArmorDropChances"):
        needle = bytes([TAG_LIST]) + struct.pack(">H", len(key)) + key + bytes([TAG_FLOAT])
        idx = 0
        while True:
            pos = raw.find(needle, idx)
            if pos < 0:
                break
            p = pos + len(needle)
            if p + 4 <= len(raw):
                cnt = struct.unpack_from(">i", raw, p)[0]
                p += 4
                if 0 < cnt <= 16 and p + 4 * cnt <= len(raw):
                    for i in range(cnt):
                        if struct.unpack_from(">f", raw, p + 4 * i)[0] < 0.0:
                            return True
            idx = pos + 1
    # TAG_Float(0x05) + name + float32
    badc_needle = bytes([TAG_FLOAT]) + struct.pack(">H", len(b"body_armor_drop_chance")) + b"body_armor_drop_chance"
    idx = 0
    while True:
        pos = raw.find(badc_needle, idx)
        if pos < 0:
            break
        p = pos + len(badc_needle)
        if p + 4 <= len(raw) and struct.unpack_from(">f", raw, p)[0] < 0.0:
            return True
        idx = pos + 1
    # TAG_Compound(0x0A) + "drop_chances" -> scan compound entries for negative float
    dc_needle = bytes([TAG_COMPOUND]) + struct.pack(">H", len(b"drop_chances")) + b"drop_chances"
    idx = 0
    while True:
        pos = raw.find(dc_needle, idx)
        if pos < 0:
            break
        p = pos + len(dc_needle)
        while p < len(raw):
            t = raw[p]
            p += 1
            if t == TAG_END:
                break
            if t != TAG_FLOAT or p + 2 > len(raw):
                return True  # unusual layout: fall back to full NBT parser
            slen = struct.unpack_from(">H", raw, p)[0]
            p += 2 + slen
            if p + 4 > len(raw):
                return True
            if struct.unpack_from(">f", raw, p)[0] < 0.0:
                return True
            p += 4
        idx = pos + 1
    return False


def _needs_full_parse(raw: bytes, has_trailing: bool) -> bool:
    if has_trailing:
        return True
    if any(needle in raw for needle in QUICK_NEEDLES):
        return True
    if b"components" in raw and b"Count" in raw:
        return True
    if (
        b"DropChances" in raw
        or b"drop_chances" in raw
        or b"body_armor_drop_chance" in raw
    ) and _has_possible_neg_drop_chance(raw):
        return True
    return False

LIGHTHOUSE_MEETING_NBT = "data/kaisyn/structure/village/beach_lighthouse/town_centers/beach_meeting_point_1.nbt"
LIGHTHOUSE_MASTER_NBT = "data/kaisyn/structure/village/beach_lighthouse/villagers/lighthouse_master.nbt"
LIGHTHOUSE_POOL_JSON = "data/kaisyn/worldgen/template_pool/village/beach_lighthouse/villager_lighthouse_master.json"
LIGHTHOUSE_POOL_PAYLOAD = (
    json.dumps(
        {
            "name": "kaisyn:village/beach_lighthouse/villager_lighthouse_master",
            "fallback": "minecraft:empty",
            "elements": [
                {
                    "weight": 1,
                    "element": {
                        "location": "kaisyn:village/beach_lighthouse/villagers/lighthouse_master",
                        "processors": "minecraft:empty",
                        "projection": "rigid",
                        "element_type": "minecraft:legacy_single_pool_element",
                    },
                }
            ],
        },
        indent=2,
    )
    + "\n"
).encode("utf-8")

NOVA_PIGLIN_JOCKEY_POOL = "data/nova_structures/worldgen/template_pool/piglin_camp/jockey.json"


# ---------------------------------------------------------------------------
# Full-fidelity typed binary NBT parser & serializer (exact tag preservation)
# ---------------------------------------------------------------------------
class NbtVal:
    __slots__ = ("tag", "value", "elem_tag")

    def __init__(self, tag: int, value: Any, elem_tag: int = TAG_END) -> None:
        self.tag = tag
        self.value = value
        self.elem_tag = elem_tag


def read_nbt(data: bytes) -> tuple[str, NbtVal]:
    pos = 0
    length = len(data)

    def read_u16() -> int:
        nonlocal pos
        if pos + 2 > length:
            raise ValueError("truncated NBT string length")
        v = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        return v

    def read_str() -> str:
        nonlocal pos
        n = read_u16()
        if pos + n > length:
            raise ValueError("truncated NBT string")
        s = data[pos : pos + n].decode("utf-8", errors="surrogateescape")
        pos += n
        return s

    def read_payload(tag: int) -> NbtVal:
        nonlocal pos
        if tag == TAG_BYTE:
            v = struct.unpack_from(">b", data, pos)[0]
            pos += 1
            return NbtVal(TAG_BYTE, v)
        if tag == TAG_SHORT:
            v = struct.unpack_from(">h", data, pos)[0]
            pos += 2
            return NbtVal(TAG_SHORT, v)
        if tag == TAG_INT:
            v = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            return NbtVal(TAG_INT, v)
        if tag == TAG_LONG:
            v = struct.unpack_from(">q", data, pos)[0]
            pos += 8
            return NbtVal(TAG_LONG, v)
        if tag == TAG_FLOAT:
            v = struct.unpack_from(">f", data, pos)[0]
            pos += 4
            return NbtVal(TAG_FLOAT, v)
        if tag == TAG_DOUBLE:
            v = struct.unpack_from(">d", data, pos)[0]
            pos += 8
            return NbtVal(TAG_DOUBLE, v)
        if tag == TAG_BYTE_ARRAY:
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            if n < 0 or pos + n > length:
                raise ValueError("truncated NBT byte array")
            raw = data[pos : pos + n]
            pos += n
            return NbtVal(TAG_BYTE_ARRAY, raw)
        if tag == TAG_STRING:
            return NbtVal(TAG_STRING, read_str())
        if tag == TAG_LIST:
            elem_tag = data[pos]
            pos += 1
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            if n < 0:
                raise ValueError("negative NBT list length")
            items = [read_payload(elem_tag) for _ in range(n)]
            return NbtVal(TAG_LIST, items, elem_tag)
        if tag == TAG_COMPOUND:
            entries: list[tuple[str, NbtVal]] = []
            while True:
                if pos >= length:
                    raise ValueError("unterminated NBT compound")
                ctag = data[pos]
                pos += 1
                if ctag == TAG_END:
                    break
                key = read_str()
                entries.append((key, read_payload(ctag)))
            return NbtVal(TAG_COMPOUND, entries)
        if tag == TAG_INT_ARRAY:
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            end = pos + 4 * n
            if n < 0 or end > length:
                raise ValueError("truncated NBT int array")
            raw = data[pos:end]
            pos = end
            return NbtVal(TAG_INT_ARRAY, raw)
        if tag == TAG_LONG_ARRAY:
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            end = pos + 8 * n
            if n < 0 or end > length:
                raise ValueError("truncated NBT long array")
            raw = data[pos:end]
            pos = end
            return NbtVal(TAG_LONG_ARRAY, raw)
        raise ValueError(f"unknown NBT tag {tag}")

    if length < 3 or data[0] != TAG_COMPOUND:
        raise ValueError("NBT root is not TAG_Compound")
    pos = 1
    root_name = read_str()
    root_val = read_payload(TAG_COMPOUND)
    if pos != length:
        raise ValueError(f"trailing {length - pos} byte(s) after NBT root")
    return root_name, root_val


def write_nbt(root_name: str, root_val: NbtVal) -> bytes:
    out = bytearray()

    def write_str(s: str) -> None:
        b = s.encode("utf-8", errors="surrogateescape")
        out.extend(struct.pack(">H", len(b)))
        out.extend(b)

    def write_payload(val: NbtVal) -> None:
        t = val.tag
        if t == TAG_BYTE:
            out.extend(struct.pack(">b", val.value))
        elif t == TAG_SHORT:
            out.extend(struct.pack(">h", val.value))
        elif t == TAG_INT:
            out.extend(struct.pack(">i", val.value))
        elif t == TAG_LONG:
            out.extend(struct.pack(">q", val.value))
        elif t == TAG_FLOAT:
            out.extend(struct.pack(">f", val.value))
        elif t == TAG_DOUBLE:
            out.extend(struct.pack(">d", val.value))
        elif t == TAG_BYTE_ARRAY:
            out.extend(struct.pack(">i", len(val.value)))
            out.extend(val.value)
        elif t == TAG_STRING:
            write_str(val.value)
        elif t == TAG_LIST:
            items: list[NbtVal] = val.value
            elem_tag = val.elem_tag if items else (val.elem_tag if val.elem_tag != TAG_END else TAG_END)
            out.append(elem_tag)
            out.extend(struct.pack(">i", len(items)))
            for item in items:
                write_payload(item)
        elif t == TAG_COMPOUND:
            for k, v in val.value:
                out.append(v.tag)
                write_str(k)
                write_payload(v)
            out.append(TAG_END)
        elif t == TAG_INT_ARRAY:
            out.extend(struct.pack(">i", len(val.value) // 4))
            out.extend(val.value)
        elif t == TAG_LONG_ARRAY:
            out.extend(struct.pack(">i", len(val.value) // 8))
            out.extend(val.value)
        else:
            raise ValueError(f"cannot serialize NBT tag {t}")

    out.append(TAG_COMPOUND)
    write_str(root_name)
    write_payload(root_val)
    return bytes(out)


def compound_get(comp: NbtVal, key: str) -> NbtVal | None:
    if comp.tag != TAG_COMPOUND:
        return None
    for k, v in comp.value:
        if k == key:
            return v
    return None


def compound_str(comp: NbtVal, key: str) -> str | None:
    v = compound_get(comp, key)
    if v is not None and v.tag == TAG_STRING:
        return v.value
    return None


def compound_delete(comp: NbtVal, key: str) -> bool:
    before = len(comp.value)
    comp.value = [(k, v) for k, v in comp.value if k != key]
    return len(comp.value) != before


def compound_set(comp: NbtVal, key: str, new_val: NbtVal) -> None:
    for idx, (k, _) in enumerate(comp.value):
        if k == key:
            comp.value[idx] = (key, new_val)
            return
    comp.value.append((key, new_val))


# ---------------------------------------------------------------------------
# NBT repair passes
# ---------------------------------------------------------------------------
def patch_attributes_list(attr_list: NbtVal) -> int:
    """Fix legacy forge:* attributes inside an Attributes / attributes TAG_List."""
    if attr_list.tag != TAG_LIST or attr_list.elem_tag != TAG_COMPOUND:
        return 0
    items: list[NbtVal] = attr_list.value
    existing_names: set[str] = set()
    for elem in items:
        n = compound_str(elem, "Name") or compound_str(elem, "id")
        if n is not None:
            existing_names.add(n)

    changes = 0
    new_items: list[NbtVal] = []
    for elem in items:
        key_name = "Name" if compound_str(elem, "Name") is not None else ("id" if compound_str(elem, "id") is not None else None)
        if key_name is None:
            new_items.append(elem)
            continue
        attr_id = compound_str(elem, key_name)
        assert attr_id is not None
        if attr_id in ATTR_DROP:
            changes += 1
            continue
        if attr_id in ATTR_RENAME:
            target = ATTR_RENAME[attr_id]
            changes += 1
            if target in existing_names:
                # Target attribute already present on this entity — drop legacy duplicate
                continue
            compound_set(elem, key_name, NbtVal(TAG_STRING, target))
            existing_names.add(target)
        new_items.append(elem)

    if changes:
        attr_list.value = new_items
    return changes


def patch_nbt_compound(
    comp: NbtVal,
    *,
    is_block_entity: bool,
    has_nova_piglin_jockey: bool,
    fix_lighthouse_self_pool: bool,
    stats: dict[str, int],
) -> None:
    """Recursively apply all verified NBT repairs to a CompoundTag."""
    if comp.tag != TAG_COMPOUND:
        return

    # 1. Legacy forge:* attributes (recursive: entities, spawners, mob jars, passengers)
    for attr_key in ("Attributes", "attributes"):
        av = compound_get(comp, attr_key)
        if av is not None:
            n = patch_attributes_list(av)
            if n:
                stats["forge_attr"] = stats.get("forge_attr", 0) + n

    # 2. Negative drop chances (MC 26.4 forbids negative floats)
    for dc_key in ("HandDropChances", "ArmorDropChances"):
        dcv = compound_get(comp, dc_key)
        if dcv is not None and dcv.tag == TAG_LIST and dcv.elem_tag == TAG_FLOAT:
            for item in dcv.value:
                if item.tag == TAG_FLOAT and item.value < 0.0:
                    item.value = 0.0
                    stats["neg_drop_chance"] = stats.get("neg_drop_chance", 0) + 1
    dmap = compound_get(comp, "drop_chances")
    if dmap is not None and dmap.tag == TAG_COMPOUND:
        for _, dv in dmap.value:
            if dv.tag == TAG_FLOAT and dv.value < 0.0:
                dv.value = 0.0
                stats["neg_drop_chance"] = stats.get("neg_drop_chance", 0) + 1
    badc = compound_get(comp, "body_armor_drop_chance")
    if badc is not None and badc.tag == TAG_FLOAT and badc.value < 0.0:
        badc.value = 0.0
        stats["neg_drop_chance"] = stats.get("neg_drop_chance", 0) + 1

    # 3. Mixed legacy Count (byte/int) + modern components ItemStack -> count (int)
    if (
        compound_str(comp, "id") is not None
        and compound_get(comp, "components") is not None
        and compound_get(comp, "Count") is not None
        and compound_get(comp, "count") is None
    ):
        cnt_val = compound_get(comp, "Count")
        if cnt_val is not None and cnt_val.tag in (TAG_BYTE, TAG_SHORT, TAG_INT):
            new_entries: list[tuple[str, NbtVal]] = []
            for k, v in comp.value:
                if k == "Count":
                    new_entries.append(("count", NbtVal(TAG_INT, max(1, int(v.value)))))
                else:
                    new_entries.append((k, v))
            comp.value = new_entries
            stats["mixed_count_components"] = stats.get("mixed_count_components", 0) + 1

    # 3b. Legacy integer minecraft:custom_model_data in components -> {floats: [float]} (MC 1.21.4+/26.4)
    comps = compound_get(comp, "components")
    if comps is not None and comps.tag == TAG_COMPOUND:
        cmd = compound_get(comps, "minecraft:custom_model_data")
        if cmd is not None and cmd.tag == TAG_INT:
            compound_set(
                comps,
                "minecraft:custom_model_data",
                NbtVal(
                    TAG_COMPOUND,
                    [("floats", NbtVal(TAG_LIST, [NbtVal(TAG_FLOAT, float(cmd.value))], TAG_FLOAT))],
                ),
            )
            stats["custom_model_data"] = stats.get("custom_model_data", 0) + 1

    # 4. BlockEntity-specific repairs
    if is_block_entity:
        be_id = compound_str(comp, "id") or ""

        # 4a-bis. Ars Nouveau MirrorWeave/FalseWeave/SkyBlock mimic_state BlockState.CODEC (MC 26.4 uses id/properties)
        if be_id in ("ars_nouveau:falseweave", "ars_nouveau:mirrorweave", "ars_nouveau:sky_block"):
            ms = compound_get(comp, "mimic_state")
            if ms is not None and ms.tag == TAG_COMPOUND and compound_str(ms, "Name") is not None and compound_get(ms, "id") is None:
                ms_entries: list[tuple[str, NbtVal]] = []
                for mk, mv in ms.value:
                    if mk == "Name":
                        ms_entries.append(("id", mv))
                    elif mk == "Properties":
                        ms_entries.append(("properties", mv))
                    else:
                        ms_entries.append((mk, mv))
                ms.value = ms_entries
                stats["mimic_state"] = stats.get("mimic_state", 0) + 1

        # 4a. PneumaticCraft camoState: {Name: "minecraft:air"}
        if be_id.startswith("pneumaticcraft:"):
            camo = compound_get(comp, "camoState")
            if camo is not None and camo.tag == TAG_COMPOUND and compound_str(camo, "Name") == "minecraft:air":
                if compound_delete(comp, "camoState"):
                    stats["air_camo"] = stats.get("air_camo", 0) + 1

        # 4b. Confirmed single-slot minecraft:air ItemStack fields
        air_fields = AIR_ITEM_BE_FIELDS.get(be_id)
        if air_fields:
            for field_name in air_fields:
                fv = compound_get(comp, field_name)
                if fv is not None and fv.tag == TAG_COMPOUND and compound_str(fv, "id") == "minecraft:air":
                    if compound_delete(comp, field_name):
                        stats["air_item"] = stats.get("air_item", 0) + 1

        # 4c. Waystones legacy Forge ItemStackHandler compound Items: {Size, Items: [...]}
        if be_id.startswith("waystones:"):
            items_val = compound_get(comp, "Items")
            if items_val is not None and items_val.tag == TAG_COMPOUND:
                inner = compound_get(items_val, "Items")
                if inner is not None and inner.tag == TAG_LIST:
                    if not inner.value:
                        compound_delete(comp, "Items")
                    else:
                        compound_set(comp, "Items", inner)
                    stats["waystone_items"] = stats.get("waystone_items", 0) + 1

        # 4d. Jigsaw pool typo fixes
        if be_id == "minecraft:jigsaw":
            pool = compound_str(comp, "pool")
            if has_nova_piglin_jockey and pool == "nova_structures:hamlet/jockey":
                compound_set(comp, "pool", NbtVal(TAG_STRING, "nova_structures:piglin_camp/jockey"))
                stats["jigsaw_pool"] = stats.get("jigsaw_pool", 0) + 1
            elif fix_lighthouse_self_pool and pool == "kaisyn:village/beach_lighthouse/villagers/lighthouse_master":
                compound_set(comp, "pool", NbtVal(TAG_STRING, "minecraft:empty"))
                stats["jigsaw_pool"] = stats.get("jigsaw_pool", 0) + 1

    # Recurse into children
    for k, v in comp.value:
        if v.tag == TAG_COMPOUND:
            patch_nbt_compound(
                v,
                is_block_entity=False,
                has_nova_piglin_jockey=has_nova_piglin_jockey,
                fix_lighthouse_self_pool=fix_lighthouse_self_pool,
                stats=stats,
            )
        elif v.tag == TAG_LIST and v.elem_tag == TAG_COMPOUND:
            for item in v.value:
                patch_nbt_compound(
                    item,
                    is_block_entity=False,
                    has_nova_piglin_jockey=has_nova_piglin_jockey,
                    fix_lighthouse_self_pool=fix_lighthouse_self_pool,
                    stats=stats,
                )


def patch_structure_nbt(
    compressed: bytes,
    entry_name: str,
    *,
    has_nova_piglin_jockey: bool,
    fix_lighthouse_self_pool: bool,
) -> tuple[bytes | None, dict[str, int]]:
    """Return (new_compressed_bytes, stats) if changed, else (None, {})."""
    decomp = zlib.decompressobj(31)
    try:
        raw = decomp.decompress(compressed)
        if not decomp.eof:
            return None, {}
    except zlib.error:
        return None, {}

    has_trailing = bool(decomp.unused_data)
    if not _needs_full_parse(raw, has_trailing):
        return None, {}

    try:
        root_name, root_val = read_nbt(raw)
    except Exception:  # noqa: BLE001
        return None, {}

    stats: dict[str, int] = {}
    if has_trailing:
        stats["gzip_trailing"] = 1

    # Walk blocks[].nbt with is_block_entity=True, and everything else recursively
    blocks = compound_get(root_val, "blocks")
    if blocks is not None and blocks.tag == TAG_LIST and blocks.elem_tag == TAG_COMPOUND:
        for blk in blocks.value:
            bn = compound_get(blk, "nbt")
            if bn is not None and bn.tag == TAG_COMPOUND:
                patch_nbt_compound(
                    bn,
                    is_block_entity=True,
                    has_nova_piglin_jockey=has_nova_piglin_jockey,
                    fix_lighthouse_self_pool=fix_lighthouse_self_pool,
                    stats=stats,
                )

    entities = compound_get(root_val, "entities")
    if entities is not None and entities.tag == TAG_LIST and entities.elem_tag == TAG_COMPOUND:
        for ent in entities.value:
            en = compound_get(ent, "nbt")
            if en is not None and en.tag == TAG_COMPOUND:
                patch_nbt_compound(
                    en,
                    is_block_entity=False,
                    has_nova_piglin_jockey=has_nova_piglin_jockey,
                    fix_lighthouse_self_pool=fix_lighthouse_self_pool,
                    stats=stats,
                )

    if not stats:
        return None, {}

    new_raw = write_nbt(root_name, root_val)
    # Sanity round-trip verification
    read_nbt(new_raw)
    new_gz = gzip.compress(new_raw, compresslevel=DEFLATE_LEVEL, mtime=0)
    # Verify strict stdlib gzip.decompress succeeds (zero trailing bytes)
    if gzip.decompress(new_gz) != new_raw:
        raise RuntimeError(f"gzip round-trip mismatch on {entry_name}")
    return new_gz, stats


# ---------------------------------------------------------------------------
# Deterministic ZIP rewrite helpers (RFC 822 MANIFEST, STORED JiJ preservation)
# ---------------------------------------------------------------------------
def strip_manifest_digests(raw: bytes) -> bytes:
    """Remove per-entry digest sections from MANIFEST.MF (preserving RFC 822 main section)."""
    text = raw.decode("utf-8", errors="surrogateescape")
    # Unfold continuation lines while preserving original line endings in main section
    sections = re.split(r"(?:\r?\n){2,}", text.strip("\r\n"))
    if not sections:
        return raw
    kept: list[str] = [sections[0]]
    for sec in sections[1:]:
        # Unfold RFC 822 continuations to check whether this section is purely signature digests
        unfolded = re.sub(r"\r?\n ", "", sec)
        lines = [ln for ln in unfolded.splitlines() if ln.strip()]
        has_digest = any(
            re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            for ln in lines
        )
        if not has_digest:
            kept.append(sec)
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8", errors="surrogateescape")


def atomic_replace(src: Path, dst: Path) -> None:
    last_err: OSError | None = None
    for _ in range(8):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last_err = exc
            time.sleep(0.5)
    assert last_err is not None
    raise last_err


def plan_jar(jar: Path) -> tuple[dict[str, bytes], dict[str, bytes], dict[str, int]]:
    """Return (replacements, additions, aggregate_stats) for a single jar."""
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    agg: dict[str, int] = {}

    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        has_nova_piglin_jockey = NOVA_PIGLIN_JOCKEY_POOL in names
        has_lighthouse = LIGHTHOUSE_MEETING_NBT in names and LIGHTHOUSE_MASTER_NBT in names

        if has_lighthouse and LIGHTHOUSE_POOL_JSON not in names:
            additions[LIGHTHOUSE_POOL_JSON] = LIGHTHOUSE_POOL_PAYLOAD
            agg["added_pool"] = agg.get("added_pool", 0) + 1

        for name in sorted(names):
            if not name.endswith(".nbt") or "/structure/" not in name or not name.startswith("data/"):
                continue
            new_gz, stats = patch_structure_nbt(
                zf.read(name),
                name,
                has_nova_piglin_jockey=has_nova_piglin_jockey,
                fix_lighthouse_self_pool=(has_lighthouse and name == LIGHTHOUSE_MASTER_NBT),
            )
            if new_gz is not None:
                replacements[name] = new_gz
                for k, v in stats.items():
                    agg[k] = agg.get(k, 0) + v

    return replacements, additions, agg


def rewrite_jar(jar: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3h_nbt_", suffix=".jar", dir=str(jar.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                fname = info.filename
                if SIG_RE.match(fname) or fname in seen:
                    continue
                seen.add(fname)
                if fname in replacements:
                    data = replacements[fname]
                    zi = zipfile.ZipInfo(fname, date_time=info.date_time)
                    zi.external_attr = info.external_attr
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))
                    continue

                data = zin.read(fname)
                if had_sig and fname == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(fname, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    expected.append((fname, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

            for add_name in sorted(additions):
                if add_name in seen:
                    continue
                seen.add(add_name)
                data = additions[add_name]
                zi = zipfile.ZipInfo(add_name, date_time=FIXED_ZIP_TIME)
                zi.create_system = 3
                zi.external_attr = 0o644 << 16
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((add_name, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(out_path, jar)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def collect_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar"), key=lambda x: x.name.lower()):
                res = cand.resolve()
                if res not in seen:
                    seen.add(res)
                    jars.append(cand)
        else:
            raise RuntimeError(f"no such file or directory: {p}")
    return jars


def fmt_stats(stats: dict[str, int], files_touched: int) -> str:
    parts = [f"{files_touched} file(s)"]
    for k in sorted(stats):
        parts.append(f"{k}={stats[k]}")
    return ", ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    args = ap.parse_args()

    try:
        jars = collect_jars(args.targets)
        if not jars:
            print("ERROR: no jar files found", file=sys.stderr)
            return 2
        pending_jars = 0
        patched_jars = 0
        totals: dict[str, int] = {}
        for jar in jars:
            replacements, additions, stats = plan_jar(jar)
            if not replacements and not additions:
                continue
            for k, v in stats.items():
                totals[k] = totals.get(k, 0) + v
            summary = fmt_stats(stats, len(replacements) + len(additions))
            if not args.apply:
                print(f"UNPATCHED: {jar.name} ({summary})")
                pending_jars += 1
            else:
                rewrite_jar(jar, replacements, additions)
                print(f"PATCHED: {jar.name} ({summary})")
                patched_jars += 1

        if not args.apply:
            if pending_jars:
                print(f"SUMMARY: {pending_jars} jar(s) pending ({', '.join(f'{k}={totals[k]}' for k in sorted(totals))})")
                return 1
            print(f"ALREADY_PATCHED: 0 pending across {len(jars)} jar(s)")
            return 0
        print(f"SUMMARY: {patched_jars} jar(s) patched across {len(jars)} scanned ({', '.join(f'{k}={totals[k]}' for k in sorted(totals))})")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
