#!/usr/bin/env python3
"""Finish the item conversion inside the structure templates of a mod jar for MC 26.4.

Bug: the data fixer of the game converts the items it knows about. It does not look inside the block entities of most
mods, so these kept the item format of Minecraft 1.20.4 and older, and the game reads them only in part:

- items lose their amount and their enchantments. About 730 enchanted books in Supplementaries book piles are blank;
- inventories saved as {Items, Size} load empty, because NeoForge now reads {stacks}. Create item vaults and toolboxes
  and Farmer's Delight cutting boards are placed without their contents;
- the same goes for the fluids in Create tanks and basins.

Fix: rewrite only those entries. Entities, spawners and vanilla blocks are left alone: the game converts them already.
An item tag that holds anything besides damage and enchantments stays as it is, so nothing is guessed.

Run it on templates that are at the data version of 26.4 (see upgrade_structure_templates_26_4.py). Older templates are
skipped.

Usage:
  patch_swarm_v23_structure_items_26_4.py --jar mods/Worldgen-Suite-26.4.jar
  patch_swarm_v23_structure_items_26_4.py --jar mods/Worldgen-Suite-26.4.jar --check

Exit codes:
  0: patched (or nothing to patch)
  1: old entries found (under --check) or runtime error
"""

from __future__ import annotations

import argparse
import gzip
import os
import re
import struct
import sys
import zipfile
from pathlib import Path

TARGET_VERSION = 5136  # MC 26.4
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TEMPLATE = re.compile(r"^data/[^/]+/structures?/.+\.nbt$")
# Block entities that read {stacks} in 26.4 but were saved with {Items, Size}, or with {FluidName, Amount} for fluids.
ITEM_HANDLERS = {
    ("create:item_vault", "Inventory"), ("create:toolbox", "Inventory"), ("create:basin", "InputItems"),
    ("create:basin", "OutputItems"), ("farmersdelight:cutting_board", "Inventory"),
}
FLUID_HANDLERS = {("create:fluid_tank", "TankContent"), ("create:basin", "TankContent")}
ENTITY_KEYS = {"SpawnData", "SpawnPotentials", "Passengers"}
ENCHANTMENT_TAGS = {"Enchantments": "minecraft:enchantments", "StoredEnchantments": "minecraft:stored_enchantments"}
RENAMED_ENCHANTMENTS = {"minecraft:sweeping": "minecraft:sweeping_edge"}

END, BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, BYTES, STRING, LIST, COMPOUND, INTS, LONGS = range(13)
NUMBERS = {BYTE: ">b", SHORT: ">h", INT: ">i", LONG: ">q", FLOAT: ">f", DOUBLE: ">d"}
ARRAYS = {BYTES: 1, INTS: 4, LONGS: 8}


class Nbt:
    """A tag as [type, value]. Strings and arrays keep their raw bytes, so what is not touched is written back equal."""

    def __init__(self, data: bytes):
        self.data, self.at = data, 0

    def take(self, size: int) -> bytes:
        if self.at + size > len(self.data):
            raise ValueError("unexpected end of the file")
        self.at += size
        return self.data[self.at - size:self.at]

    def number(self, fmt: str):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def root(self) -> list:
        if self.number(">b") != COMPOUND:
            raise ValueError("not a compound")
        self.take(self.number(">H"))
        return [COMPOUND, self.payload(COMPOUND)]

    def payload(self, kind: int):
        if kind in NUMBERS:
            return self.number(NUMBERS[kind])
        if kind == STRING:
            return self.take(self.number(">H"))
        if kind in ARRAYS:
            return self.take(self.number(">i") * ARRAYS[kind])
        if kind == LIST:
            inner, size = self.number(">b"), self.number(">i")
            return [inner, [self.payload(inner) for _ in range(size)]]
        if kind == COMPOUND:
            result = {}
            while (inner := self.number(">b")) != END:
                name = self.take(self.number(">H"))
                result[name] = [inner, self.payload(inner)]
            return result
        raise ValueError(f"unknown tag type {kind}")


def write_payload(kind: int, value, out: list) -> None:
    if kind in NUMBERS:
        out.append(struct.pack(NUMBERS[kind], value))
    elif kind == STRING:
        out += (struct.pack(">H", len(value)), value)
    elif kind in ARRAYS:
        out += (struct.pack(">i", len(value) // ARRAYS[kind]), value)
    elif kind == LIST:
        inner, items = value
        out.append(struct.pack(">bi", inner, len(items)))
        for item in items:
            write_payload(inner, item, out)
    else:
        for name, (inner, item) in value.items():
            out += (struct.pack(">bH", inner, len(name)), name)
            write_payload(inner, item, out)
        out.append(b"\0")


def write_root(root: list) -> bytes:
    out = [struct.pack(">bH", COMPOUND, 0)]
    write_payload(COMPOUND, root[1], out)
    return b"".join(out)


def text(compound: dict, name: str) -> str:
    kind, value = compound.get(name.encode(), (None, b""))
    return value.decode("utf-8", "replace") if kind == STRING else ""


def number(compound: dict, name: str):
    kind, value = compound.get(name.encode(), (None, None))
    return value if kind in NUMBERS else None


def with_namespace(name: str) -> str:
    return name if ":" in name else "minecraft:" + name


def components_of(tag: dict) -> dict | None:
    """The components for an item tag, or None if it holds something this script does not know."""
    result = {}
    for name, (kind, value) in tag.items():
        key = name.decode()
        if key == "Damage" and kind in NUMBERS:
            if value:
                result[b"minecraft:damage"] = [INT, int(value)]
        elif key in ENCHANTMENT_TAGS and kind == LIST and value[0] in (COMPOUND, END):
            levels = {}
            for entry in value[1]:
                enchantment, level = with_namespace(text(entry, "id")), number(entry, "lvl")
                if not text(entry, "id") or not level or level < 1:
                    return None
                levels[RENAMED_ENCHANTMENTS.get(enchantment, enchantment).encode()] = [INT, min(int(level), 255)]
            if levels:
                result[ENCHANTMENT_TAGS[key].encode()] = [COMPOUND, levels]
        else:
            return None
    return result


def is_old_item(tag: dict) -> bool:
    return bool(text(tag, "id")) and number(tag, "Count") is not None and b"count" not in tag


def convert_item(item: dict) -> bool:
    """Change an old item in place. False if there is nothing to gain: air, or one plain item, which loads already."""
    amount = int(number(item, "Count"))
    if amount < 1 or with_namespace(text(item, "id")) == "minecraft:air":
        return False
    kind, tag = item.get(b"tag", (None, None))
    components = components_of(tag) if kind == COMPOUND else None
    if amount == 1 and not components:
        return False
    del item[b"Count"]
    item[b"count"] = [INT, amount]
    if components is not None:
        del item[b"tag"]
        if components:
            item[b"components"] = [COMPOUND, components]
    return True


def convert_item_handler(handler: dict) -> bool:
    kind, items = handler.get(b"Items", (None, None))
    size = number(handler, "Size")
    if kind != LIST or items[0] != COMPOUND or not size or not 0 < size <= 1024:
        return False
    stacks: list = [{} for _ in range(int(size))]
    for item in items[1]:
        slot, amount = number(item, "Slot"), number(item, "Count")
        if slot is None or not 0 <= slot < size or not amount or amount < 1 or not is_old_item(item):
            continue
        if with_namespace(text(item, "id")) == "minecraft:air":
            continue
        stack = {b"id": item[b"id"], b"count": [INT, int(amount)]}
        kind, tag = item.get(b"tag", (None, None))
        components = components_of(tag) if kind == COMPOUND else None
        if components:
            stack[b"components"] = [COMPOUND, components]
        stacks[int(slot)] = stack
    if not any(stacks):
        return False
    del handler[b"Items"], handler[b"Size"]
    handler[b"stacks"] = [LIST, [COMPOUND, stacks]]
    return True


def convert_fluid_handler(handler: dict) -> bool:
    fluid, amount = text(handler, "FluidName"), number(handler, "Amount")
    if not fluid or fluid == "minecraft:empty" or not amount or amount < 1:
        return False
    del handler[b"FluidName"], handler[b"Amount"]
    stack = {b"id": [STRING, fluid.encode()], b"amount": [INT, int(amount)]}
    handler[b"stacks"] = [LIST, [COMPOUND, [stack]]]
    return True


def convert_tag(kind: int, value, block: str) -> int:
    """Convert everything below a tag of a block entity and count the changes."""
    if kind == LIST:
        return sum(convert_tag(value[0], item, block) for item in value[1]) if value[0] in (LIST, COMPOUND) else 0
    if kind != COMPOUND:
        return 0
    changes = 0
    for name, (inner, item) in value.items():
        key = name.decode("utf-8", "replace")
        if key in ENTITY_KEYS:
            continue
        if inner == COMPOUND and (block, key) in ITEM_HANDLERS:
            changes += convert_item_handler(item)
        elif inner == COMPOUND and (block, key) in FLUID_HANDLERS:
            changes += convert_fluid_handler(item)
        changes += convert_tag(inner, item, block)
    return changes + (convert_item(value) if is_old_item(value) else 0)


def convert_template(nbt: bytes) -> tuple[bytes, int]:
    """The converted template and the number of changes."""
    if b"Count" not in nbt and b"FluidName" not in nbt:
        return nbt, 0
    root = Nbt(nbt).root()
    kind, blocks = root[1].get(b"blocks", (None, None))
    if kind != LIST or blocks[0] != COMPOUND or (number(root[1], "DataVersion") or 0) < TARGET_VERSION:
        return nbt, 0
    changes = 0
    for block in blocks[1]:
        kind, data = block.get(b"nbt", (None, None))
        if kind == COMPOUND and not text(data, "id").startswith("minecraft:"):
            changes += convert_tag(kind, data, text(data, "id"))
    return (write_root(root), changes) if changes else (nbt, 0)


def convert_jar(jar_path: Path) -> tuple[dict[str, bytes], int]:
    converted, changes = {}, 0
    with zipfile.ZipFile(jar_path) as jar:
        for name in jar.namelist():
            if not TEMPLATE.match(name):
                continue
            data = jar.read(name)
            if data[:2] != b"\x1f\x8b":
                continue  # the game only reads compressed templates
            try:
                nbt, count = convert_template(gzip.decompress(data))
            except (OSError, EOFError, ValueError) as error:
                print(f"[WARN] {jar_path.name}: cannot read {name}: {error}", file=sys.stderr)
                continue
            if count:
                converted[name] = gzip.compress(nbt, mtime=0)
                changes += count
    return converted, changes


def rewrite_jar(jar_path: Path, converted: dict[str, bytes]) -> None:
    temporary = jar_path.with_name(jar_path.name + ".tmp")
    try:
        with zipfile.ZipFile(jar_path) as source, zipfile.ZipFile(temporary, "w") as target:
            target.comment = source.comment
            for info in source.infolist():
                changed = info.filename in converted
                out = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME if changed else info.date_time)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                target.writestr(out, converted[info.filename] if changed else source.read(info))
        os.replace(temporary, jar_path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Finish the item conversion in structure templates for MC 26.4.")
    parser.add_argument("--jar", required=True, action="append", type=Path)
    parser.add_argument("--check", action="store_true", help="only report, exit 1 if there is something to patch")
    args = parser.parse_args(argv)
    status = 0
    for jar_path in args.jar:
        if not jar_path.is_file():
            print(f"[ERROR] jar not found: {jar_path}", file=sys.stderr)
            return 1
        converted, changes = convert_jar(jar_path)
        if not converted:
            print(f"[OK] {jar_path.name}: nothing to patch")
        elif args.check:
            print(f"[UNPATCHED] {jar_path.name}: {changes} old entries in {len(converted)} templates")
            status = 1
        else:
            rewrite_jar(jar_path, converted)
            print(f"[PATCHED] {jar_path.name}: {changes} entries converted in {len(converted)} templates")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
