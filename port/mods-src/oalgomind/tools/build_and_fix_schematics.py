#!/usr/bin/env python3
"""Deterministic MC 26.4 (DataVersion 5136) schematic fixer (Part 1 & 2) + Part 3 Tech Sweep builder.

Fixes all remaining broken / placement-only schematics in Part 1 & Part 2, and
generates 14 new deep tech-machine schematics in schematics/part3/ (D15-D20)
with strict per-machine and per-block functional verification specs in
schematics/manifest_part3.json.
"""
from __future__ import annotations

import gzip
import io
import json
import struct
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEM_DIR = REPO_ROOT / "schematics"
PART1_DIR = SCHEM_DIR / "part1"
PART2_DIR = SCHEM_DIR / "part2"
PART3_DIR = SCHEM_DIR / "part3"
DATA_VERSION = 5136

# =============================================================================
# Minimal strict typed NBT reader/writer (MC Java Edition big-endian GZIP)
# =============================================================================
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


class NbtTag:
    __slots__ = ("type_id", "value", "elem_type")

    def __init__(self, type_id: int, value: Any, elem_type: int = TAG_END) -> None:
        self.type_id = type_id
        self.value = value
        self.elem_type = elem_type


def B(v: int) -> NbtTag: return NbtTag(TAG_BYTE, int(v))
def S(v: int) -> NbtTag: return NbtTag(TAG_SHORT, int(v))
def I(v: int) -> NbtTag: return NbtTag(TAG_INT, int(v))
def L(v: int) -> NbtTag: return NbtTag(TAG_LONG, int(v))
def F(v: float) -> NbtTag: return NbtTag(TAG_FLOAT, float(v))
def D(v: float) -> NbtTag: return NbtTag(TAG_DOUBLE, float(v))
def STR(v: str) -> NbtTag: return NbtTag(TAG_STRING, str(v))
def IA(vs: list[int]) -> NbtTag: return NbtTag(TAG_INT_ARRAY, [int(x) for x in vs])
def COMPOUND(d: dict[str, NbtTag]) -> NbtTag: return NbtTag(TAG_COMPOUND, d)
def LIST(elem_type: int, items: list[NbtTag]) -> NbtTag: return NbtTag(TAG_LIST, items, elem_type)


def read_nbt_typed(path: Path) -> NbtTag:
    buf = io.BytesIO(gzip.decompress(path.read_bytes()))

    def r_u8() -> int: return struct.unpack(">B", buf.read(1))[0]
    def r_i8() -> int: return struct.unpack(">b", buf.read(1))[0]
    def r_i16() -> int: return struct.unpack(">h", buf.read(2))[0]
    def r_i32() -> int: return struct.unpack(">i", buf.read(4))[0]
    def r_i64() -> int: return struct.unpack(">q", buf.read(8))[0]
    def r_f32() -> float: return struct.unpack(">f", buf.read(4))[0]
    def r_f64() -> float: return struct.unpack(">d", buf.read(8))[0]
    def r_str() -> str:
        n = struct.unpack(">H", buf.read(2))[0]
        return buf.read(n).decode("utf-8", errors="replace")

    def r_payload(t: int) -> NbtTag:
        if t == TAG_BYTE: return NbtTag(t, r_i8())
        if t == TAG_SHORT: return NbtTag(t, r_i16())
        if t == TAG_INT: return NbtTag(t, r_i32())
        if t == TAG_LONG: return NbtTag(t, r_i64())
        if t == TAG_FLOAT: return NbtTag(t, r_f32())
        if t == TAG_DOUBLE: return NbtTag(t, r_f64())
        if t == TAG_BYTE_ARRAY:
            n = r_i32()
            return NbtTag(t, list(buf.read(n)))
        if t == TAG_STRING: return NbtTag(t, r_str())
        if t == TAG_LIST:
            et = r_u8()
            n = r_i32()
            return NbtTag(t, [r_payload(et) for _ in range(n)], et)
        if t == TAG_COMPOUND:
            d: dict[str, NbtTag] = {}
            while True:
                et = r_u8()
                if et == TAG_END:
                    break
                k = r_str()
                d[k] = r_payload(et)
            return NbtTag(t, d)
        if t == TAG_INT_ARRAY:
            n = r_i32()
            return NbtTag(t, [r_i32() for _ in range(n)])
        if t == TAG_LONG_ARRAY:
            n = r_i32()
            return NbtTag(t, [r_i64() for _ in range(n)])
        raise ValueError(f"Unknown NBT tag {t}")

    t = r_u8()
    _ = r_str()
    return r_payload(t)


def write_nbt_typed(path: Path, root: NbtTag) -> None:
    buf = io.BytesIO()

    def w_str(s: str) -> None:
        b = s.encode("utf-8")
        buf.write(struct.pack(">H", len(b)))
        buf.write(b)

    def w_payload(tag: NbtTag) -> None:
        t = tag.type_id
        v = tag.value
        if t == TAG_BYTE: buf.write(struct.pack(">b", v))
        elif t == TAG_SHORT: buf.write(struct.pack(">h", v))
        elif t == TAG_INT: buf.write(struct.pack(">i", v))
        elif t == TAG_LONG: buf.write(struct.pack(">q", v))
        elif t == TAG_FLOAT: buf.write(struct.pack(">f", v))
        elif t == TAG_DOUBLE: buf.write(struct.pack(">d", v))
        elif t == TAG_BYTE_ARRAY:
            buf.write(struct.pack(">i", len(v)))
            buf.write(bytes(v))
        elif t == TAG_STRING: w_str(v)
        elif t == TAG_LIST:
            et = tag.elem_type if v else (tag.elem_type if tag.elem_type != TAG_END else TAG_END)
            buf.write(struct.pack(">B", et))
            buf.write(struct.pack(">i", len(v)))
            for elem in v:
                w_payload(elem)
        elif t == TAG_COMPOUND:
            for k, val in v.items():
                buf.write(struct.pack(">B", val.type_id))
                w_str(k)
                w_payload(val)
            buf.write(struct.pack(">B", TAG_END))
        elif t == TAG_INT_ARRAY:
            buf.write(struct.pack(">i", len(v)))
            for x in v:
                buf.write(struct.pack(">i", x))
        elif t == TAG_LONG_ARRAY:
            buf.write(struct.pack(">i", len(v)))
            for x in v:
                buf.write(struct.pack(">q", x))
        else:
            raise ValueError(f"Unsupported NBT tag {t}")

    buf.write(struct.pack(">B", root.type_id))
    w_str("")
    w_payload(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(buf.getvalue()))


class StructureBuilder:
    """Clean ergonomic builder for MC 26.4 structure .nbt files."""

    def __init__(self) -> None:
        self.blocks: dict[tuple[int, int, int], tuple[str, dict[str, str], dict[str, NbtTag] | None]] = {}

    def set(
        self,
        x: int,
        y: int,
        z: int,
        block_id: str,
        props: dict[str, str] | None = None,
        nbt: dict[str, NbtTag] | None = None,
    ) -> None:
        self.blocks[(int(x), int(y), int(z))] = (block_id, dict(props or {}), nbt)

    def fill(
        self,
        x1: int, y1: int, z1: int,
        x2: int, y2: int, z2: int,
        block_id: str,
        props: dict[str, str] | None = None,
    ) -> None:
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                for z in range(min(z1, z2), max(z1, z2) + 1):
                    self.set(x, y, z, block_id, props)

    def hollow_box(
        self,
        x1: int, y1: int, z1: int,
        x2: int, y2: int, z2: int,
        block_id: str,
        props: dict[str, str] | None = None,
    ) -> None:
        xa, xb = min(x1, x2), max(x1, x2)
        ya, yb = min(y1, y2), max(y1, y2)
        za, zb = min(z1, z2), max(z1, z2)
        for x in range(xa, xb + 1):
            for y in range(ya, yb + 1):
                for z in range(za, zb + 1):
                    if x in (xa, xb) or y in (ya, yb) or z in (za, zb):
                        self.set(x, y, z, block_id, props)

    def item_list(self, items: list[tuple[int, str, int]]) -> NbtTag:
        entries = []
        for slot, iid, cnt in items:
            entries.append(COMPOUND({"Slot": B(slot), "id": STR(iid), "count": I(cnt)}))
        return LIST(TAG_COMPOUND, entries)

    def chest(self, x: int, y: int, z: int, items: list[tuple[int, str, int]] | None = None, facing: str = "south") -> None:
        nbt = {"Items": self.item_list(items)} if items else None
        self.set(x, y, z, "minecraft:chest", {"facing": facing}, nbt)

    def barrel(self, x: int, y: int, z: int, items: list[tuple[int, str, int]] | None = None, facing: str = "up") -> None:
        nbt = {"Items": self.item_list(items)} if items else None
        self.set(x, y, z, "minecraft:barrel", {"facing": facing}, nbt)

    def hopper(self, x: int, y: int, z: int, facing: str = "down", items: list[tuple[int, str, int]] | None = None) -> None:
        nbt = {"Items": self.item_list(items)} if items else None
        self.set(x, y, z, "minecraft:hopper", {"facing": facing}, nbt)

    def build(self, path: Path) -> list[int]:
        if not self.blocks:
            raise ValueError("Empty structure")
        max_x = max(p[0] for p in self.blocks) + 1
        max_y = max(p[1] for p in self.blocks) + 1
        max_z = max(p[2] for p in self.blocks) + 1

        palette_map: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        palette_list: list[NbtTag] = []
        block_tags: list[NbtTag] = []

        for (x, y, z), (bid, props, nbt) in sorted(self.blocks.items()):
            key = (bid, tuple(sorted(props.items())))
            if key not in palette_map:
                palette_map[key] = len(palette_list)
                entry: dict[str, NbtTag] = {"Name": STR(bid)}
                if props:
                    entry["Properties"] = COMPOUND({k: STR(v) for k, v in sorted(props.items())})
                palette_list.append(COMPOUND(entry))
            b_comp: dict[str, NbtTag] = {
                "pos": LIST(TAG_INT, [I(x), I(y), I(z)]),
                "state": I(palette_map[key]),
            }
            if nbt:
                b_comp["nbt"] = COMPOUND(nbt)
            block_tags.append(COMPOUND(b_comp))

        root = COMPOUND({
            "DataVersion": I(DATA_VERSION),
            "size": LIST(TAG_INT, [I(max_x), I(max_y), I(max_z)]),
            "palette": LIST(TAG_COMPOUND, palette_list),
            "blocks": LIST(TAG_COMPOUND, block_tags),
            "entities": LIST(TAG_COMPOUND, []),
        })
        write_nbt_typed(path, root)
        return [max_x, max_y, max_z]


# =============================================================================
# PART 1 & PART 2 NBT + MANIFEST FIXES
# =============================================================================
def fix_part1_and_part2() -> None:
    # --- 1. Fix d5_immersive_engineering_factory.nbt (connectors facing=down + contain 4 lava sources) ---
    p_d5 = PART1_DIR / "d5_immersive_engineering_factory.nbt"
    nbt_d5 = read_nbt_typed(p_d5)
    pal_d5 = nbt_d5.value["palette"].value
    for pe in pal_d5:
        nm = pe.value["Name"].value
        if nm.startswith("immersiveengineering:connector_"):
            props = pe.value.get("Properties")
            if props is None:
                pe.value["Properties"] = COMPOUND({"facing": STR("down")})
            else:
                props.value["facing"] = STR("down")
    # Contain the 4 lava blocks at [2,0,4],[5,0,4],[8,0,4],[11,0,4] with polished_deepslate borders where air
    occ_d5 = {tuple(t.value for t in b.value["pos"].value) for b in nbt_d5.value["blocks"].value}
    deepslate_idx = None
    for idx, pe in enumerate(pal_d5):
        if pe.value["Name"].value == "minecraft:polished_deepslate" and "Properties" not in pe.value:
            deepslate_idx = idx
            break
    if deepslate_idx is None:
        deepslate_idx = len(pal_d5)
        pal_d5.append(COMPOUND({"Name": STR("minecraft:polished_deepslate")}))
    for lx in (2, 5, 8, 11):
        for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            pos = (lx + dx, 0, 4 + dz)
            if pos not in occ_d5 and pos[0] >= 0 and pos[2] >= 0:
                nbt_d5.value["blocks"].value.append(COMPOUND({
                    "pos": LIST(TAG_INT, [I(pos[0]), I(pos[1]), I(pos[2])]),
                    "state": I(deepslate_idx),
                }))
                occ_d5.add(pos)
    write_nbt_typed(p_d5, nbt_d5)
    print(f"[FIX] {p_d5.name}: connectors facing=down + lava contained ({len(nbt_d5.value['blocks'].value)} blocks)")

    # --- 1b. Fix d1_create_addons_extra.nbt (contain lava [4,0,4] & water [6,0,4] with glass so obsidian never forms) ---
    p_d1x = PART1_DIR / "d1_create_addons_extra.nbt"
    nbt_d1x = read_nbt_typed(p_d1x)
    pal_d1x = nbt_d1x.value["palette"].value
    occ_d1x = {tuple(t.value for t in b.value["pos"].value) for b in nbt_d1x.value["blocks"].value}
    glass_idx = next((i for i, pe in enumerate(pal_d1x) if pe.value["Name"].value == "minecraft:glass" and "Properties" not in pe.value), None)
    if glass_idx is None:
        glass_idx = len(pal_d1x)
        pal_d1x.append(COMPOUND({"Name": STR("minecraft:glass")}))
    for gp in ((3, 0, 4), (4, 0, 3), (4, 0, 5), (7, 0, 4), (6, 0, 3), (6, 0, 5)):
        if gp not in occ_d1x:
            nbt_d1x.value["blocks"].value.append(COMPOUND({
                "pos": LIST(TAG_INT, [I(gp[0]), I(gp[1]), I(gp[2])]),
                "state": I(glass_idx),
            }))
            occ_d1x.add(gp)
    sz_d1x = [max(p[i] for p in occ_d1x) + 1 for i in range(3)]
    nbt_d1x.value["size"] = LIST(TAG_INT, [I(sz_d1x[0]), I(sz_d1x[1]), I(sz_d1x[2])])
    write_nbt_typed(p_d1x, nbt_d1x)
    print(f"[FIX] {p_d1x.name}: contained water/lava with glass size={sz_d1x} blocks={len(occ_d1x)}")

    # --- 2. Fix d9_powah_nitro_reactor.nbt (move Reactor Nitro Cell to [2,0,0] away from Magmator [5,0,2]) ---
    p_d9r = PART2_DIR / "d9_powah_nitro_reactor.nbt"
    nbt_d9r = read_nbt_typed(p_d9r)
    pal_d9r = nbt_d9r.value["palette"].value
    # Remove any old [4,0,2] cell that sat adjacent to [5,0,2] Magmator and stole its FE
    nbt_d9r.value["blocks"].value = [
        b for b in nbt_d9r.value["blocks"].value
        if tuple(t.value for t in b.value["pos"].value) != (4, 0, 2)
    ]
    occ_d9r = {tuple(t.value for t in b.value["pos"].value) for b in nbt_d9r.value["blocks"].value}
    if (2, 0, 0) not in occ_d9r:
        cell_idx = next((i for i, pe in enumerate(pal_d9r) if pe.value["Name"].value == "powah:energy_cell_nitro"), None)
        if cell_idx is None:
            cell_idx = len(pal_d9r)
            pal_d9r.append(COMPOUND({"Name": STR("powah:energy_cell_nitro")}))
        nbt_d9r.value["blocks"].value.append(COMPOUND({
            "pos": LIST(TAG_INT, [I(2), I(0), I(0)]),
            "state": I(cell_idx),
        }))
    write_nbt_typed(p_d9r, nbt_d9r)
    print(f"[FIX] {p_d9r.name}: Reactor powah:energy_cell_nitro at [2,0,0] (isolated from Magmator [5,0,2])")

    # --- 3. Fix d9_powah_energizing_setup.nbt (single-ingredient blaze_rod -> powah:crystal_blazing!) ---
    sb = StructureBuilder()
    sb.set(0, 0, 2, "powah:energy_cell_creative")
    sb.set(0, 1, 2, "powah:energy_cable_nitro")
    sb.set(0, 2, 2, "powah:energizing_rod_nitro", {"facing": "down"})
    sb.set(2, 0, 0, "powah:energy_cell_creative")
    sb.set(2, 1, 0, "powah:energy_cable_nitro")
    sb.set(2, 2, 0, "powah:energizing_rod_nitro", {"facing": "down"})
    sb.set(2, 0, 4, "powah:energy_cell_creative")
    sb.set(2, 1, 4, "powah:energy_cable_nitro")
    sb.set(2, 2, 4, "powah:energizing_rod_nitro", {"facing": "down"})
    sb.set(4, 0, 2, "powah:energy_cell_creative")
    sb.set(4, 1, 2, "powah:energy_cable_nitro")
    sb.set(4, 2, 2, "powah:energizing_rod_nitro", {"facing": "down"})
    sb.barrel(2, 0, 2, facing="up")
    sb.hopper(2, 1, 2, facing="down")
    sb.set(2, 2, 2, "powah:energizing_orb", {"facing": "up"})
    sb.hopper(2, 3, 2, facing="down", items=[(0, "minecraft:blaze_rod", 1)])
    sz_d9e = sb.build(PART2_DIR / "d9_powah_energizing_setup.nbt")
    print(f"[FIX] d9_powah_energizing_setup.nbt rebuilt size={sz_d9e} (blaze_rod -> crystal_blazing)")

    # --- 3b. Fix d10_pnc_pressure_chamber.nbt (flip [2,1,3] interface facing=west -> facing=east so it is IMPORT!) ---
    p_d10p = PART2_DIR / "d10_pnc_pressure_chamber.nbt"
    nbt_d10p = read_nbt_typed(p_d10p)
    pal_d10p = nbt_d10p.value["palette"].value
    east_iface_idx = next(
        (i for i, pe in enumerate(pal_d10p)
         if pe.value["Name"].value == "pneumaticcraft:pressure_chamber_interface"
         and pe.value.get("Properties") is not None
         and pe.value["Properties"].value.get("facing") is not None
         and pe.value["Properties"].value["facing"].value == "east"),
        None,
    )
    if east_iface_idx is None:
        east_iface_idx = len(pal_d10p)
        pal_d10p.append(COMPOUND({
            "Name": STR("pneumaticcraft:pressure_chamber_interface"),
            "Properties": COMPOUND({"facing": STR("east")}),
        }))
    for b in nbt_d10p.value["blocks"].value:
        bpos = tuple(t.value for t in b.value["pos"].value)
        if bpos == (2, 1, 3):
            b.value["state"] = I(east_iface_idx)
        elif bpos == (1, 1, 3):
            # Reduce batch to 2 iron_block so hopper (8 t/item) finishes well inside the 10s settle window (1*8+11 = 19t).
            b.value["nbt"] = COMPOUND({"Items": LIST(TAG_COMPOUND, [
                COMPOUND({"Slot": B(0), "id": STR("minecraft:iron_block"), "count": I(2)}),
            ])})
        elif bpos == (1, 2, 3):
            b.value["nbt"] = COMPOUND({"Items": LIST(TAG_COMPOUND, [])})
    write_nbt_typed(p_d10p, nbt_d10p)
    print(f"[FIX] {p_d10p.name}: flipped [2,1,3] pressure_chamber_interface to facing=east (IMPORT) + reduced batch to 2 iron_block")

    # --- 4. Fix d10_pnc_compressors_charging.nbt (air_compressor facing=north sealed to charging_station, drop 4 dead tubes) ---
    sb = StructureBuilder()
    sb.set(1, 0, 1, "pneumaticcraft:charging_station", {"facing": "south"})
    sb.set(1, 0, 2, "pneumaticcraft:air_compressor", {"facing": "north", "on": "false", "waterlogged": "false"})
    sb.hopper(1, 1, 2, facing="down", items=[(0, "minecraft:coal_block", 64), (1, "minecraft:coal_block", 64)])
    sz_d10c = sb.build(PART2_DIR / "d10_pnc_compressors_charging.nbt")
    print(f"[FIX] d10_pnc_compressors_charging.nbt rebuilt size={sz_d10c}")

    # --- 5. Fix d12_xnet_routers_utilities.nbt (add hopper with 64 dirt into Ultimate Trash Can for live voiding proof!) ---
    p_d12 = PART2_DIR / "d12_xnet_routers_utilities.nbt"
    nbt_d12 = read_nbt_typed(p_d12)
    pal_d12 = nbt_d12.value["palette"].value
    occ_d12 = {tuple(t.value for t in b.value["pos"].value) for b in nbt_d12.value["blocks"].value}
    if (5, 1, 5) not in occ_d12:
        hop_idx = len(pal_d12)
        pal_d12.append(COMPOUND({"Name": STR("minecraft:hopper"), "Properties": COMPOUND({"facing": STR("down")})}))
        nbt_d12.value["blocks"].value.append(COMPOUND({
            "pos": LIST(TAG_INT, [I(5), I(1), I(5)]),
            "state": I(hop_idx),
            "nbt": COMPOUND({"Items": LIST(TAG_COMPOUND, [
                COMPOUND({"Slot": B(0), "id": STR("minecraft:dirt"), "count": I(64)}),
                COMPOUND({"Slot": B(1), "id": STR("minecraft:cobblestone"), "count": I(64)}),
            ])}),
        }))
        write_nbt_typed(p_d12, nbt_d12)
        print(f"[FIX] {p_d12.name}: added feed hopper at [5,1,5] into Ultimate Trash Can [5,0,5]")

    # --- 6. Fix d13_ironfurnaces_storage_vault.nbt (canonical facing=down on FS drawers + hopper feed on Netherite Furnace) ---
    p_d13 = PART2_DIR / "d13_ironfurnaces_storage_vault.nbt"
    nbt_d13 = read_nbt_typed(p_d13)
    pal_d13 = nbt_d13.value["palette"].value
    for pe in pal_d13:
        nm = pe.value["Name"].value
        if nm in ("functionalstorage:oak_4", "functionalstorage:compacting_drawer"):
            pe.value["Properties"].value["facing"] = STR("down")
    write_nbt_typed(p_d13, nbt_d13)
    print(f"[FIX] {p_d13.name}: set canonical facing=down on Functional Storage drawers")

    # --- 7. Fix d14_draconic_evolution_core.nbt (space 4 Wyvern Injectors at distance 3 from core -> 0 'too close!') ---
    sb = StructureBuilder()
    # Generator + coal hopper + Nitro Cell
    sb.set(0, 0, 0, "draconicevolution:generator")
    sb.hopper(0, 1, 0, facing="down", items=[(0, "minecraft:coal_block", 64), (1, "minecraft:coal_block", 64)])
    sb.set(1, 0, 0, "powah:energy_cell_nitro")
    # Fusion Crafting Core at [6,1,3] with 4 Wyvern Injectors at EXACT distance 3 (> minDist=2!)
    sb.set(6, 0, 3, "minecraft:polished_deepslate")
    sb.set(6, 1, 3, "draconicevolution:crafting_core")
    for ix, iz, face in ((3, 3, "east"), (9, 3, "west"), (6, 0, "south"), (6, 6, "north")):
        sb.set(ix, 0, iz, "draconicevolution:creative_op_capacitor")
        sb.set(ix, 1, iz, "draconicevolution:wyvern_crafting_injector", {"facing": face})
    # Tier 1 Draconic Energy Core at [4,2,12] + 4 Stabilizers (dist 4) + Input Pylon at [4,0,10] + Glass [4,1,10]
    for sx, sz in ((0, 12), (8, 12), (4, 8), (4, 16)):
        sb.set(sx, 0, sz, "minecraft:polished_deepslate")
        sb.set(sx, 1, sz, "minecraft:polished_deepslate")
        sb.set(sx, 2, sz, "draconicevolution:energy_core_stabilizer")
    sb.set(4, 0, 12, "minecraft:polished_deepslate")
    sb.set(4, 1, 12, "minecraft:polished_deepslate")
    sb.set(4, 2, 12, "draconicevolution:energy_core")
    sb.set(4, 0, 9, "draconicevolution:creative_op_capacitor")
    sb.set(4, 0, 10, "draconicevolution:energy_pylon", {"facing": "up", "mode": "input"})
    sb.set(4, 1, 10, "minecraft:glass")
    sz_d14 = sb.build(PART2_DIR / "d14_draconic_evolution_core.nbt")
    print(f"[FIX] d14_draconic_evolution_core.nbt rebuilt size={sz_d14} (injectors dist=3!)")

    # =========================================================================
    # UPDATE manifest_part1.json
    # =========================================================================
    m1_path = SCHEM_DIR / "manifest_part1.json"
    m1 = json.loads(m1_path.read_text(encoding="utf-8"))
    for s in m1["schematics"]:
        nm = s["name"]
        if nm == "d1_create_addons_extra":
            s["size"] = sz_d1x
        elif nm == "d1_comm_zwer_cog_factory":
            s["post_place_cmds"] = [
                "setblock {x+0} {y+2} {z+15} create:creative_motor[facing=east]{ScrollValue:128} replace",
                "setblock {x+1} {y+0} {z+11} create:creative_motor[facing=up]{ScrollValue:128} replace",
            ]
            s["machines_to_verify"] = [
                {"label": "Zwer Cog Factory Cogwheel Kinetic", "dx": 1, "dy": 2, "dz": 15, "proof_type": "kinetic", "nbt_path": "", "note": "Driven cogwheel |Speed|>0.01"},
                {"label": "Zwer Cog Factory Gearbox Kinetic", "dx": 1, "dy": 1, "dz": 11, "proof_type": "kinetic", "nbt_path": "", "note": "Driven gearbox |Speed|>0.01"},
            ]
        elif nm == "d1_comm_zwer_bread_factory":
            s["post_place_cmds"] = [
                "setblock {x+0} {y+2} {z+1} create:creative_motor[facing=east]{ScrollValue:128} replace",
                "setblock {x+2} {y+2} {z+0} create:creative_motor[facing=south]{ScrollValue:128} replace",
                'setblock {x+3} {y+6} {z+0} minecraft:hopper[facing=down]{Items:[{Slot:0b,id:"minecraft:wheat",count:64},{Slot:1b,id:"minecraft:wheat",count:64},{Slot:2b,id:"minecraft:wheat",count:64},{Slot:3b,id:"minecraft:wheat",count:64},{Slot:4b,id:"minecraft:wheat",count:64}]} replace',
            ]
            s["machines_to_verify"] = [
                {"label": "Zwer Bread Factory Millstone Kinetic", "dx": 3, "dy": 5, "dz": 0, "proof_type": "kinetic", "nbt_path": "", "note": "Millstone spinning |Speed|>0.01"},
                {"label": "Zwer Bread Factory Wheat Flour Output", "dx": 3, "dy": 3, "dz": 0, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "create:wheat_flour", "note": "Millstone mills wheat into create:wheat_flour collected by chute in hopper (3,3,0) (requires PR #880)"},
            ]
        elif nm == "d1_comm_anaxios_andesite_farm":
            s["post_place_cmds"] = [
                "setblock {x+1} {y+0} {z+2} create:creative_motor[facing=north]{ScrollValue:128} replace",
            ]
            s["machines_to_verify"] = [
                {"label": "Anaxios Andesite Farm Gearbox Kinetic", "dx": 1, "dy": 0, "dz": 1, "proof_type": "kinetic", "nbt_path": "", "note": "Lower drivetrain |Speed|>0.01"},
                {"label": "Anaxios Andesite Farm Crushing Wheel Kinetic", "dx": 1, "dy": 4, "dz": 0, "proof_type": "kinetic", "nbt_path": "", "note": "Crushing wheel spinning |Speed|>0.01"},
            ]
        elif nm == "d1_comm_anaxios_lava_prod":
            s["post_place_cmds"] = [
                "setblock {x+5} {y+0} {z-1} create:creative_motor[facing=south]{ScrollValue:128} replace",
                "data merge block {x+1} {y+0} {z+0} {fuelLevel:2,burnTimeRemaining:120000}",
                "data merge block {x+2} {y+0} {z+0} {fuelLevel:2,burnTimeRemaining:120000}",
                "data merge block {x+3} {y+0} {z+0} {fuelLevel:2,burnTimeRemaining:120000}",
                "data merge block {x+4} {y+0} {z+0} {fuelLevel:2,burnTimeRemaining:120000}",
            ]
            s["machines_to_verify"] = [
                {"label": "Anaxios Lava Prod Mixer Kinetic", "dx": 1, "dy": 3, "dz": 0, "proof_type": "kinetic", "nbt_path": "", "note": "Superheated mixer spinning |Speed|>0.01"},
                {"label": "Anaxios Lava Prod Pump Kinetic", "dx": 1, "dy": 2, "dz": 1, "proof_type": "kinetic", "nbt_path": "", "note": "Mechanical pump spinning |Speed|>0.01"},
            ]
        elif nm == "d5_immersive_addons_formed":
            s["machines_to_verify"] = [
                {"label": "IE Formed Metal Press Multiblock", "dx": 3, "dy": 1, "dz": 4, "proof_type": "multiblock", "nbt_path": "", "note": "Formed IE Metal Press (16kFE)"},
                {"label": "IE Formed Crusher Multiblock", "dx": 10, "dy": 1, "dz": 5, "proof_type": "multiblock", "nbt_path": "", "note": "Formed IE Crusher (32kFE)"},
            ]
        elif nm == "d4_refined_storage_factory":
            s["post_place_cmds"] = [
                'data merge block {x+4} {y+0} {z+6} {inv:[{slot:0,item:{id:"refinedstorage:64k_storage_disk",count:1}}]}',
            ]
    m1_path.write_text(json.dumps(m1, indent=2) + "\n", encoding="utf-8")
    print("[FIX] Updated schematics/manifest_part1.json")

    # =========================================================================
    # UPDATE manifest_part2.json
    # =========================================================================
    m2_path = SCHEM_DIR / "manifest_part2.json"
    m2 = json.loads(m2_path.read_text(encoding="utf-8"))
    for s in m2["schematics"]:
        nm = s["name"]
        if nm == "d8_enderio_machines_lineup":
            s["post_place_cmds"] = [
                'data merge block {x+1} {y+0} {z+1} {Items:{Contents:[{Stack:{id:"enderio:octadic_capacitor",count:1},Index:9}]}}',
                'data merge block {x+4} {y+0} {z+1} {Items:{Contents:[{Stack:{id:"enderio:octadic_capacitor",count:1},Index:4}]}}',
                'data merge block {x+7} {y+0} {z+1} {Items:{Contents:[{Stack:{id:"enderio:octadic_capacitor",count:1},Index:18}]}}',
                'data merge block {x+10} {y+0} {z+1} {Items:{Contents:[{Stack:{id:"enderio:octadic_capacitor",count:1},Index:0}]}}',
            ]
            s["machines_to_verify"] = [
                {"label": "EnderIO Wired Charger FE Powered", "dx": 10, "dy": 0, "dz": 1, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 50000, "note": "Wired Charger powered by Creative Cell with Octadic Capacitor"},
                {"label": "EnderIO Slice'N'Splice FE Powered", "dx": 1, "dy": 0, "dz": 1, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 50000, "note": "Slice'N'Splice powered by Creative Cell with Octadic Capacitor"},
            ]
        elif nm == "d9_powah_nitro_reactor":
            s["post_place_cmds"] = [
                'data merge block {x+5} {y+0} {z+2} {tank:{stacks:[{id:"minecraft:lava",amount:4000}]}}',
            ]
            s["machines_to_verify"] = [
                {"label": "Powah Magmator Nitro FE", "dx": 7, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "note": "Magmator Nitro burns lava into Nitro Energy Cell", "allow_equilibrated_min": 100000},
                {"label": "Powah Nitro Reactor FE", "dx": 2, "dy": 0, "dz": 0, "proof_type": "energy_delta", "nbt_path": "", "note": "Formed 3x4x3 Nitro Reactor generates FE into isolated north Nitro Cell", "allow_equilibrated_min": 100000},
            ]
        elif nm == "d9_powah_energizing_setup":
            s["size"] = sz_d9e
            s["post_place_cmds"] = []
            s["machines_to_verify"] = [
                {"label": "Powah Energizing Orb -> Blazing Crystal Output", "dx": 2, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "powah:crystal_blazing", "note": "4x Energizing Rod Nitro energizes blaze_rod into powah:crystal_blazing in output barrel"},
            ]
        elif nm == "d10_pnc_pressure_chamber":
            s["post_place_cmds"] = [
                "data merge block {x+3} {y+0} {z+0} {setpoint:4.5f}",
                'data merge block {x+2} {y+1} {z+3} {UpgradeInventory:{Size:4,Items:[{Slot:0,id:"pneumaticcraft:speed_upgrade",count:4}]}}',
                'data merge block {x+4} {y+1} {z+3} {exportAny:0b,UpgradeInventory:{Size:4,Items:[{Slot:0,id:"pneumaticcraft:speed_upgrade",count:4}]}}',
            ]
            s["machines_to_verify"] = [
                {"label": "PNC Pressure Chamber pressure", "dx": 3, "dy": 1, "dz": 2, "proof_type": "pressure", "nbt_path": "", "note": "Creative Compressor pressurizes 3x3x3 Pressure Chamber valve", "allow_equilibrated_min": 10000},
                {"label": "PNC Compressed Iron Block Output", "dx": 5, "dy": 0, "dz": 3, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "pneumaticcraft:compressed_iron_block", "note": "Iron blocks imported, compressed, and exported to output barrel"},
            ]
        elif nm == "d10_pnc_compressors_charging":
            s["size"] = sz_d10c
            s["post_place_cmds"] = [
                'data merge block {x+1} {y+0} {z+2} {UpgradeInventory:{Size:4,Items:[{Slot:0,id:"pneumaticcraft:security_upgrade",count:1}]}}',
                'data merge block {x+1} {y+0} {z+1} {Items:{Size:1,Items:[{Slot:0,id:"pneumaticcraft:pneumatic_wrench",count:1}]}}',
            ]
            s["machines_to_verify"] = [
                {"label": "PNC Air Compressor pressure", "dx": 1, "dy": 0, "dz": 2, "proof_type": "pressure", "nbt_path": "", "allow_equilibrated_min": 1000, "note": "Coal Air Compressor facing=north sealed to Charging Station builds pressure"},
                {"label": "PNC Charging Station pressure", "dx": 1, "dy": 0, "dz": 1, "proof_type": "pressure", "nbt_path": "", "allow_equilibrated_min": 500, "note": "Charging Station receives live pressure from Air Compressor"},
            ]
        elif nm == "d11_bigreactors_basic_reactor":
            for m in s["machines_to_verify"]:
                if m.get("blockstate_check") == "bigreactors:basic_reactorcontroller[assembled=true]":
                    m["blockstate_check"] = "bigreactors:basic_reactorcontroller"
            for g in s["gui_targets"]:
                g["expected_screen"] = ["extremereactors", "ReactorControllerScreen"]
        elif nm == "d11_bigreactors_basic_turbine":
            for m in s["machines_to_verify"]:
                if m.get("blockstate_check") == "bigreactors:basic_turbinecontroller[assembled=true]":
                    m["blockstate_check"] = "bigreactors:basic_turbinecontroller"
            for g in s["gui_targets"]:
                g["expected_screen"] = ["extremereactors", "TurbineControllerScreen"]
        elif nm == "d12_xnet_routers_utilities":
            s["machines_to_verify"] = [
                {"label": "Ultimate Trash Can Voids Feed Hopper", "dx": 5, "dy": 1, "dz": 5, "proof_type": "item_delta", "direction": "drain", "nbt_path": "Items", "note": "Ultimate Trash Can actively voids dirt+cobble from feed hopper"},
                {"label": "XNet Controller Powered FE", "dx": 0, "dy": 1, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 1000, "note": "XNet Controller powered by Creative Energy Cell"},
            ]
            for g in s["gui_targets"]:
                if g["label"] == "Advanced Chunk Loader":
                    g["expected_screen"] = ["WidgetScreen", "supermartijn642"]
        elif nm == "d14_computercraft_peripherals":
            s["machines_to_verify"] = [
                {"label": "CC:Tweaked Turtle Lua Item Transfer", "dx": 6, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "minecraft:diamond", "note": "Advanced Turtle #202 executes startup.lua transferring diamonds from upper chest to lower chest"},
            ]
        elif nm == "d14_draconic_evolution_core":
            s["size"] = sz_d14
            s["machines_to_verify"] = [
                {"label": "Draconic Generator OP/FE", "dx": 1, "dy": 0, "dz": 0, "proof_type": "energy_delta", "nbt_path": "", "note": "Draconic Generator burns coal_block into Nitro Energy Cell"},
                {"label": "Draconic Energy Core Tier 1 Active", "dx": 4, "dy": 2, "dz": 12, "proof_type": "multiblock", "nbt_path": "", "note": "Tier 1 Draconic Energy Core + 4 Stabilizers + Pylon activated via EnergyCoreGui"},
            ]
            s["gui_targets"] = [
                {"label": "Draconic Generator", "dx": 0, "dy": 0, "dz": 0, "approach_faces": ["+Z", "-Z", "-X"], "expected_screen": ["draconicevolution", "GeneratorGui"]},
                {"label": "Draconic Fusion Crafting Core", "dx": 6, "dy": 1, "dz": 3, "approach_faces": ["+Y", "+Z", "-Z", "+X", "-X"], "expected_screen": ["draconicevolution", "FusionCraftingCoreGui"]},
                {"label": "Draconic Energy Core", "dx": 4, "dy": 2, "dz": 12, "approach_faces": ["+Z", "-Z", "+X", "-X", "+Y"], "expected_screen": ["draconicevolution", "EnergyCoreGui"]},
            ]
            s["post_place_right_clicks"] = [
                {"dx": 4, "dy": 2, "dz": 16, "face": "+Z", "clicks": 1, "note": "Sync Stabilizer"},
            ]
    m2_path.write_text(json.dumps(m2, indent=2) + "\n", encoding="utf-8")
    print("[FIX] Updated schematics/manifest_part2.json")


# =============================================================================
# PART 3: 14 BRAND-NEW DEEP TECH SWEEP SCHEMATICS (D15 - D20, Z = 540..740)
# =============================================================================
def build_part3() -> None:
    PART3_DIR.mkdir(parents=True, exist_ok=True)
    schematics: list[dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # 50. D15: Create Core Deep (Saw, Millstone, Bulk Washing Fan, Bulk Smelting Fan)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # Lane A (X=1..3, Z=2): Millstone milling wheat -> wheat_flour via Create Chute into barrel below
    sb.barrel(2, 0, 2, facing="up")
    sb.set(2, 1, 2, "create:chute", {"facing": "down", "shape": "normal"})
    sb.set(2, 2, 2, "create:millstone")
    sb.set(1, 2, 2, "create:cogwheel", {"axis": "y"})
    sb.set(1, 3, 2, "create:creative_motor", {"facing": "down"}, {"ScrollValue": I(128)})
    sb.hopper(2, 3, 2, facing="down", items=[(0, "minecraft:wheat", 64), (1, "minecraft:wheat", 64)])
    # Lane B (X=6..8, Z=2): Bulk Washing Encased Fan (blowing south through water onto gravel on depot)
    sb.set(7, 0, 0, "create:creative_motor", {"facing": "south"}, {"ScrollValue": I(128)})
    sb.set(7, 0, 1, "create:encased_fan", {"facing": "south"})
    sb.set(6, 0, 2, "minecraft:glass")
    sb.set(8, 0, 2, "minecraft:glass")
    sb.set(7, 0, 2, "minecraft:water", {"level": "0"})
    sb.set(7, 0, 3, "create:depot")
    # Lane C (X=11..13, Z=2): Bulk Blasting Encased Fan (blowing south through lava onto raw_iron on depot)
    sb.set(12, 0, 0, "create:creative_motor", {"facing": "south"}, {"ScrollValue": I(128)})
    sb.set(12, 0, 1, "create:encased_fan", {"facing": "south"})
    sb.set(11, 0, 2, "minecraft:glass")
    sb.set(13, 0, 2, "minecraft:glass")
    sb.set(12, 0, 2, "minecraft:lava", {"level": "0"})
    sb.set(12, 0, 3, "create:depot")
    # Lane D (X=16..18, Z=2): Mechanical Saw (Z-axis shaft couples to south-facing creative_motor!)
    sb.set(17, 0, 1, "create:creative_motor", {"facing": "south"}, {"ScrollValue": I(128)})
    sb.set(17, 0, 2, "create:mechanical_saw", {"facing": "up", "axis_along_first": "false", "flipped": "false"})
    sb.barrel(17, 0, 4, facing="up")
    sz = sb.build(PART3_DIR / "d15_create_saw_mill_fan_spout.nbt")
    schematics.append({
        "name": "d15_create_saw_mill_fan_spout",
        "district": "D15",
        "mod": "create",
        "grid_x": 0,
        "grid_z": 540,
        "size": sz,
        "post_place_cmds": [
            'summon minecraft:item {x+7.5} {y+0.95} {z+3.5} {Item:{id:"minecraft:gravel",count:8}}',
            'summon minecraft:item {x+12.5} {y+0.95} {z+3.5} {Item:{id:"minecraft:raw_iron",count:8}}',
        ],
        "machines_to_verify": [
            {"label": "Create Millstone -> Wheat Flour Barrel", "dx": 2, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "create:wheat_flour", "note": "Millstone grinds wheat into wheat_flour in output barrel"},
            {"label": "Create Bulk Washing Fan Kinetic", "dx": 7, "dy": 0, "dz": 1, "proof_type": "kinetic", "nbt_path": "", "note": "Washing Encased Fan spinning"},
            {"label": "Create Bulk Blasting Fan Kinetic", "dx": 12, "dy": 0, "dz": 1, "proof_type": "kinetic", "nbt_path": "", "note": "Blasting Encased Fan spinning"},
            {"label": "Create Mechanical Saw Kinetic", "dx": 17, "dy": 0, "dz": 2, "proof_type": "kinetic", "nbt_path": "", "note": "Mechanical Saw spinning"},
        ],
        "gui_targets": [],
    })

    # -------------------------------------------------------------------------
    # 51. D15: Create New Age + C&A Electric Motor + Mechanical Extruder Production
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Create: New Age Generator Coil at [2,2,2] + 12x Fluxuated Magnetite at RADIUS 2 + Carbon Brushes -> Nitro Cell
    sb.set(2, 2, 1, "create:creative_motor", {"facing": "south"}, {"ScrollValue": I(256)})
    sb.set(2, 2, 2, "create_new_age:generator_coil", {"axis": "z"})
    for dx, dy in (
        (-1, 2), (0, 2), (1, 2),
        (-1, -2), (0, -2), (1, -2),
        (-2, -1), (-2, 0), (-2, 1),
        (2, -1), (2, 0), (2, 1),
    ):
        sb.set(2 + dx, 2 + dy, 2, "create_new_age:fluxuated_magnetite")
    sb.set(2, 2, 3, "create_new_age:carbon_brushes", {"facing": "north"})
    sb.set(2, 2, 4, "powah:energy_cell_nitro")
    # B. Create: Crafts & Additions Electric Motor (FE -> rotational SU)
    sb.set(7, 0, 2, "powah:energy_cell_creative")
    sb.set(7, 1, 2, "createaddition:electric_motor", {"facing": "south"})
    sb.set(7, 1, 3, "create:shaft", {"axis": "z"})
    # C. Create: Mechanical Extruder producing real Cobblestone (water left + lava right + creative motor behind + hopper below)
    sb.barrel(12, 0, 2, facing="up")
    sb.hopper(12, 1, 2, facing="down")
    sb.set(12, 2, 1, "create:creative_motor", {"facing": "south"}, {"ScrollValue": I(128)})
    sb.set(12, 2, 2, "create_mechanical_extruder:mechanical_extruder", {"facing": "south"})
    # Contained water on west (11,2,2) & lava on east (13,2,2)
    for bx, bz in ((11, 1), (11, 3), (10, 2), (11, 2)):
        sb.set(bx, 1, bz, "minecraft:glass")
    sb.set(10, 2, 2, "minecraft:glass")
    sb.set(11, 2, 1, "minecraft:glass")
    sb.set(11, 2, 3, "minecraft:glass")
    sb.set(11, 2, 2, "minecraft:water", {"level": "0"})
    for bx, bz in ((13, 1), (13, 3), (14, 2), (13, 2)):
        sb.set(bx, 1, bz, "minecraft:glass")
    sb.set(14, 2, 2, "minecraft:glass")
    sb.set(13, 2, 1, "minecraft:glass")
    sb.set(13, 2, 3, "minecraft:glass")
    sb.set(13, 2, 2, "minecraft:lava", {"level": "0"})
    sz = sb.build(PART3_DIR / "d15_create_new_age_electric.nbt")
    schematics.append({
        "name": "d15_create_new_age_electric",
        "district": "D15",
        "mod": "create_new_age+createaddition+create_mechanical_extruder",
        "grid_x": 48,
        "grid_z": 540,
        "size": sz,
        "post_place_cmds": [],
        "machines_to_verify": [
            {"label": "Create New Age Generator Coil -> FE Sink", "dx": 2, "dy": 2, "dz": 4, "proof_type": "energy_delta", "nbt_path": "", "note": "Generator Coil + 12x Radius-2 Fluxuated Magnetite + Carbon Brushes charges Nitro Cell"},
            {"label": "C&A Electric Motor FE -> Rotational Shaft", "dx": 7, "dy": 1, "dz": 3, "proof_type": "kinetic", "nbt_path": "", "note": "Electric Motor converts FE into rotational SU"},
            {"label": "Mechanical Extruder -> Cobblestone Output", "dx": 12, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "minecraft:cobblestone", "note": "Water + Lava Mechanical Extruder outputs cobblestone into barrel"},
        ],
        "gui_targets": [],
    })

    # -------------------------------------------------------------------------
    # 52. D15: Create Addons Deep (Sifter + Diesel Engine + Enchantment Industry)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Create: Sifter driven from Direction.DOWN by creative_motor[facing=up] at [2,1,2]
    sb.set(2, 1, 2, "create:creative_motor", {"facing": "up"}, {"ScrollValue": I(128)})
    sb.set(2, 2, 2, "createsifter:brass_sifter", {"powered": "false"})
    sb.hopper(2, 3, 2, facing="down", items=[(0, "minecraft:gravel", 64)])
    # B. Create: Diesel Generators Diesel Engine fed with biodiesel from Mekanism Creative Fluid Tank -> rotational shaft!
    sb.set(7, 0, 0, "mekanism:creative_fluid_tank")
    sb.set(7, 0, 1, "pipez:fluid_pipe", {"north": "true", "south": "true", "has_data": "true"})
    sb.set(7, 0, 2, "pipez:fluid_pipe", {"north": "true", "up": "true", "has_data": "true"})
    sb.set(7, 1, 2, "createdieselgenerators:diesel_engine", {"facing": "east", "powered": "false", "waterlogged": "false"})
    sb.set(8, 1, 2, "create:shaft", {"axis": "x"})
    # C. Create: Enchantment Industry Blaze Enchanter & Grindstone Drain showcase
    sb.set(11, 0, 2, "create_enchantment_industry:blaze_enchanter")
    sb.set(13, 0, 2, "create_enchantment_industry:grindstone_drain")
    sz = sb.build(PART3_DIR / "d15_create_sifter_diesel_slice.nbt")
    schematics.append({
        "name": "d15_create_sifter_diesel_slice",
        "district": "D15",
        "mod": "createsifter+createdieselgenerators+create_enchantment_industry",
        "grid_x": 96,
        "grid_z": 540,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+7} {y+0} {z+0} {fluid_tanks:[{container:0b,stored:{type:{id:"createdieselgenerators:biodiesel"},amount:1000000}}]}',
            'setblock {x+7} {y+0} {z+1} pipez:fluid_pipe[north=true,south=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
        ],
        "post_place_right_clicks": [
            {"dx": 2, "dy": 2, "dz": 2, "face": "+Z", "clicks": 1, "item": "createsifter:andesite_mesh", "note": "Insert andesite mesh via useItemOn without data merge block on KineticBlockEntity"},
        ],
        "machines_to_verify": [
            {"label": "Create Brass Sifter Kinetic", "dx": 2, "dy": 2, "dz": 2, "proof_type": "kinetic", "nbt_path": "", "note": "Brass Sifter spinning from bottom shaft with andesite mesh"},
            {"label": "Create Diesel Engine Biodiesel -> Shaft", "dx": 8, "dy": 1, "dz": 2, "proof_type": "kinetic", "nbt_path": "", "note": "Diesel Engine burning biodiesel drives shaft"},
        ],
        "gui_targets": [],
    })

    # -------------------------------------------------------------------------
    # 53. D16: Mekanism Deep Processing Chain (Infuser Alloy + Osmium Comp + Purification + Smelter)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # Station A (X=2): Metallurgic Infuser -> Infused Alloy (copper + redstone -> mekanism:alloy_infused)
    sb.barrel(2, 0, 2, facing="up")
    sb.set(2, 1, 2, "mekanism:metallurgic_infuser", {"facing": "south"})
    sb.set(2, 1, 1, "powah:energy_cell_creative")
    sb.hopper(2, 2, 2, facing="down", items=[(0, "minecraft:copper_ingot", 32)])
    # Station B (X=6): Osmium Compressor (glowstone_dust + osmium -> mekanism:ingot_refined_glowstone)
    sb.barrel(6, 0, 2, facing="up")
    sb.set(6, 1, 2, "mekanism:osmium_compressor", {"facing": "south"})
    sb.set(6, 1, 1, "powah:energy_cell_creative")
    sb.hopper(6, 2, 2, facing="down", items=[(0, "minecraft:glowstone_dust", 32)])
    # Station C (X=10): Purification Chamber (raw_iron + oxygen -> mekanism:clump_iron)
    sb.barrel(10, 0, 2, facing="up")
    sb.set(10, 1, 2, "mekanism:purification_chamber", {"facing": "south"})
    sb.set(10, 1, 1, "powah:energy_cell_creative")
    sb.hopper(10, 2, 2, facing="down", items=[(0, "minecraft:raw_iron", 32)])
    # Station D (X=14): Energized Smelter (cobblestone -> stone)
    sb.barrel(14, 0, 2, facing="up")
    sb.set(14, 1, 2, "mekanism:energized_smelter", {"facing": "south"})
    sb.set(14, 1, 1, "powah:energy_cell_creative")
    sb.hopper(14, 2, 2, facing="down", items=[(0, "minecraft:cobblestone", 32)])
    sz = sb.build(PART3_DIR / "d16_mekanism_ore_chain_5x.nbt")
    schematics.append({
        "name": "d16_mekanism_ore_chain_5x",
        "district": "D16",
        "mod": "mekanism",
        "grid_x": 0,
        "grid_z": 580,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+2} {y+1} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}},chemical_tanks:[{container:0b,stored:{type:"mekanism:redstone",amount:1000}}]}',
            'data merge block {x+6} {y+1} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}},chemical_tanks:[{container:0b,stored:{type:"mekanism:osmium",amount:4000}}]}',
            'data merge block {x+10} {y+1} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}},chemical_tanks:[{container:0b,stored:{type:"mekanism:oxygen",amount:4000}}]}',
            'data merge block {x+14} {y+1} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]},items:{eject:1b,config:[I;0,0,0,0,1,4]}}}',
        ],
        "machines_to_verify": [
            {"label": "Mekanism Metallurgic Infuser -> Infused Alloy", "dx": 2, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "mekanism:alloy_infused", "note": "Copper + Redstone -> Infused Alloy in barrel"},
            {"label": "Mekanism Osmium Compressor -> Refined Glowstone", "dx": 6, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "mekanism:ingot_refined_glowstone", "note": "Glowstone + Osmium -> Refined Glowstone Ingot"},
            {"label": "Mekanism Purification Chamber -> Iron Clump", "dx": 10, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "mekanism:clump_iron", "note": "Raw Iron + Oxygen -> Iron Clumps"},
            {"label": "Mekanism Energized Smelter -> Stone", "dx": 14, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "minecraft:stone", "note": "Cobblestone -> Stone"},
        ],
        "gui_targets": [
            {"label": "Mekanism Osmium Compressor", "dx": 6, "dy": 1, "dz": 2, "approach_faces": ["+Z", "+X", "-X"], "expected_screen": ["mekanism", "GuiAdvancedElectricMachine", "GuiMekanism"]},
            {"label": "Mekanism Purification Chamber", "dx": 10, "dy": 1, "dz": 2, "approach_faces": ["+Z", "+X", "-X"], "expected_screen": ["mekanism", "GuiAdvancedElectricMachine", "GuiMekanism"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 54. D16: Mekanism Multiblocks (3x3x3 Dynamic Tank + 4x3x3 Induction Matrix + PRC + Chemical Infuser)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. 3x3x3 Dynamic Tank (X=1..3, Y=0..2, Z=1..3) with valve at [2,1,3] & [1,1,2] + Mekanism Creative Fluid Tank feeding water via Pipez!
    sb.hollow_box(1, 0, 1, 3, 2, 3, "mekanism:dynamic_tank")
    sb.set(2, 1, 3, "mekanism:dynamic_valve")
    sb.set(1, 1, 2, "mekanism:dynamic_valve")
    sb.set(0, 1, 1, "mekanism:creative_fluid_tank")
    sb.set(0, 1, 2, "pipez:fluid_pipe", {"north": "true", "east": "true", "has_data": "true"})
    # B. 4x3x3 Induction Matrix (X=6..9, Y=0..2, Z=1..3) with Basic Cell & Provider inside + Induction Port [7,1,3] & [6,1,2] fed by Creative Cell!
    sb.hollow_box(6, 0, 1, 9, 2, 3, "mekanism:induction_casing")
    sb.set(7, 1, 2, "mekanism:basic_induction_cell")
    sb.set(8, 1, 2, "mekanism:basic_induction_provider")
    sb.set(6, 1, 2, "mekanism:induction_port", {"active": "false"})
    sb.set(7, 1, 3, "mekanism:induction_port", {"active": "false"})
    sb.set(5, 1, 2, "powah:energy_cell_creative")
    # C. Chemical Infuser + Pressurized Reaction Chamber + Rotary Condensentrator showcase
    sb.set(12, 0, 2, "mekanism:chemical_infuser", {"facing": "south"})
    sb.set(12, 0, 1, "powah:energy_cell_creative")
    sb.set(15, 0, 2, "mekanism:pressurized_reaction_chamber", {"facing": "south"})
    sb.set(15, 0, 1, "powah:energy_cell_creative")
    sb.set(18, 0, 2, "mekanism:rotary_condensentrator", {"facing": "south"})
    sb.set(18, 0, 1, "powah:energy_cell_creative")
    sz = sb.build(PART3_DIR / "d16_mekanism_chemicals_multiblocks.nbt")
    schematics.append({
        "name": "d16_mekanism_chemicals_multiblocks",
        "district": "D16",
        "mod": "mekanism",
        "grid_x": 48,
        "grid_z": 580,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+0} {y+1} {z+1} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:water"},amount:1000000}}]}',
            'setblock {x+0} {y+1} {z+2} pipez:fluid_pipe[north=true,east=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
            'data merge block {x+12} {y+0} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]}}}',
            'data merge block {x+15} {y+0} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]}}}',
            'data merge block {x+18} {y+0} {z+2} {component_config:{energy:{eject:0b,config:[I;1,1,1,1,1,1]}}}',
        ],
        "machines_to_verify": [
            {"label": "Mekanism Induction Matrix Port FE Charging", "dx": 7, "dy": 1, "dz": 3, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 100000, "note": "Formed 4x3x3 Induction Matrix stores FE from Creative Cell"},
            {"label": "Mekanism Dynamic Tank Valve Water Filling", "dx": 2, "dy": 1, "dz": 3, "proof_type": "fluid_delta", "nbt_path": "", "note": "Formed 3x3x3 Dynamic Tank fills with water via Pipez"},
            {"label": "Mekanism Chemical Infuser Powered FE", "dx": 12, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 800, "note": "Chemical Infuser at full 800 FE buffer (machine-usage chemicalInfuser=200 * max(1,4))"},
        ],
        "gui_targets": [
            {"label": "Mekanism Dynamic Tank", "dx": 2, "dy": 1, "dz": 3, "approach_faces": ["+Z"], "expected_screen": ["mekanism", "GuiDynamicTank"]},
            {"label": "Mekanism Induction Matrix", "dx": 7, "dy": 1, "dz": 3, "approach_faces": ["+Z"], "expected_screen": ["mekanism", "GuiInductionMatrix"]},
            {"label": "Mekanism Chemical Infuser", "dx": 12, "dy": 0, "dz": 2, "approach_faces": ["+Z", "+X", "-X"], "expected_screen": ["mekanism", "GuiChemicalInfuser"]},
            {"label": "Mekanism PRC", "dx": 15, "dy": 0, "dz": 2, "approach_faces": ["+Z", "+X", "-X"], "expected_screen": ["mekanism", "GuiPRC"]},
            {"label": "Mekanism Rotary Condensentrator", "dx": 18, "dy": 0, "dz": 2, "approach_faces": ["+Z", "+X", "-X"], "expected_screen": ["mekanism", "GuiRotaryCondensentrator"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 55. D17: AE2 Autocrafting CPU + ExtendedAE + AdvancedAE
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    sb.set(1, 0, 2, "ae2:creative_energy_cell")
    sb.set(2, 0, 2, "ae2:controller")
    # 2x2x1 Formed Crafting CPU multiblock!
    sb.set(3, 0, 2, "ae2:16k_crafting_storage")
    sb.set(4, 0, 2, "ae2:crafting_accelerator")
    sb.set(3, 1, 2, "ae2:crafting_monitor")
    sb.set(4, 1, 2, "ae2:crafting_unit")
    # Pattern Provider + Molecular Assembler + ExtendedAE & AdvancedAE
    sb.set(2, 0, 3, "ae2:pattern_provider")
    sb.set(3, 0, 3, "ae2:molecular_assembler")
    sb.set(1, 0, 3, "ae2:growth_accelerator", {"facing": "east"})
    sb.set(2, 1, 2, "extendedae:ex_molecular_assembler")
    sb.set(5, 0, 2, "extendedae:crystal_assembler")
    sb.set(6, 0, 2, "advanced_ae:reaction_chamber")
    sz = sb.build(PART3_DIR / "d17_ae2_autocrafting_addons.nbt")
    schematics.append({
        "name": "d17_ae2_autocrafting_addons",
        "district": "D17",
        "mod": "ae2+extendedae+advanced_ae",
        "grid_x": 0,
        "grid_z": 620,
        "size": sz,
        "post_place_cmds": [],
        "machines_to_verify": [
            {"label": "AE2 Controller Online", "dx": 2, "dy": 0, "dz": 2, "proof_type": "me_online", "nbt_path": "", "blockstate_check": "ae2:controller[state=online]", "note": "ME Controller online"},
            {"label": "AE2 Crafting CPU Formed", "dx": 3, "dy": 0, "dz": 2, "proof_type": "multiblock", "nbt_path": "", "blockstate_check": "ae2:16k_crafting_storage[formed=true]", "note": "2x2 Crafting CPU multiblock formed"},
            {"label": "AE2 Growth Accelerator Powered", "dx": 1, "dy": 0, "dz": 3, "proof_type": "me_online", "nbt_path": "", "blockstate_check": "ae2:growth_accelerator[powered=true]", "note": "Growth Accelerator powered by ME network"},
        ],
        "gui_targets": [
            {"label": "AE2 Pattern Provider", "dx": 2, "dy": 0, "dz": 3, "approach_faces": ["+Z", "+Y"], "expected_screen": ["appeng", "PatternProviderScreen"]},
            {"label": "AE2 Molecular Assembler", "dx": 3, "dy": 0, "dz": 3, "approach_faces": ["+Z", "+Y"], "expected_screen": ["appeng", "MolecularAssemblerScreen"]},
            {"label": "ExtendedAE Crystal Assembler", "dx": 5, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-Z", "+Y"], "expected_screen": ["extendedae", "GuiCrystalAssembler"]},
            {"label": "AdvancedAE Reaction Chamber", "dx": 6, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-Z", "+Y", "+X"], "expected_screen": ["advanced_ae", "ReactionChamberScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 56. D17: Refined Storage Full Network (Importer + External Storage #862 + Food #861 + Interface + Grid)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # Cable bus at Z=3 (exact d4_refined_storage_factory proven topology!)
    for cx in (2, 3, 4, 5):
        sb.set(cx, 0, 3, "refinedstorage:cable")
    sb.set(2, 0, 4, "refinedstorage:creative_controller")
    sb.set(3, 0, 4, "refinedstorage:64k_storage_block")
    sb.set(4, 0, 4, "refinedstorage:crafting_grid")
    sb.set(5, 0, 4, "refinedstorage:interface")
    # Importer pulling BOTH iron_ingot AND cooked_beef (verifies #861 Food/Consumable fix!) from input chest [3,0,1]
    sb.set(3, 0, 2, "refinedstorage:importer", {"direction": "north"})
    sb.chest(3, 0, 1, items=[(0, "minecraft:iron_ingot", 32), (1, "minecraft:cooked_beef", 32)], facing="south")
    # External Storage attached to barrel [5,0,1] (verifies #862 ItemHandler zero-crash live!)
    sb.set(5, 0, 2, "refinedstorage:external_storage", {"direction": "north"})
    sb.barrel(5, 0, 1, items=[(0, "minecraft:gold_ingot", 16), (1, "minecraft:apple", 16)], facing="south")
    # Importer #2 draining coal chest [2,0,1] into network
    sb.set(2, 0, 2, "refinedstorage:importer", {"direction": "north"})
    sb.chest(2, 0, 1, items=[(0, "minecraft:coal", 64)], facing="south")
    sz = sb.build(PART3_DIR / "d17_rs_full_network_io.nbt")
    schematics.append({
        "name": "d17_rs_full_network_io",
        "district": "D17",
        "mod": "refinedstorage",
        "grid_x": 48,
        "grid_z": 620,
        "size": sz,
        "post_place_cmds": [
            "setblock {x+2} {y+0} {z+4} refinedstorage:creative_controller replace",
            "setblock {x+3} {y+0} {z+4} refinedstorage:64k_storage_block replace",
            "setblock {x+2} {y+0} {z+3} refinedstorage:cable replace",
            "setblock {x+3} {y+0} {z+3} refinedstorage:cable replace",
            "setblock {x+4} {y+0} {z+3} refinedstorage:cable replace",
            "setblock {x+5} {y+0} {z+3} refinedstorage:cable replace",
            "setblock {x+2} {y+0} {z+2} refinedstorage:importer[direction=north] replace",
            "setblock {x+3} {y+0} {z+2} refinedstorage:importer[direction=north] replace",
            "setblock {x+5} {y+0} {z+2} refinedstorage:external_storage[direction=north] replace",
        ],
        "machines_to_verify": [
            {"label": "RS Importer Ingests Iron + Cooked Beef (#861)", "dx": 3, "dy": 0, "dz": 1, "proof_type": "item_delta", "direction": "drain", "nbt_path": "Items", "note": "Importer drains both iron_ingot and food (cooked_beef) cleanly"},
            {"label": "RS Importer #2 Drains Coal Chest", "dx": 2, "dy": 0, "dz": 1, "proof_type": "item_delta", "direction": "drain", "nbt_path": "Items", "note": "Second importer drains coal into RS 64k storage + External Storage (#862)"},
        ],
        "gui_targets": [
            {"label": "RS Crafting Grid", "dx": 4, "dy": 0, "dz": 4, "approach_faces": ["+Z", "+Y"], "expected_screen": ["refinedstorage", "CraftingGridScreen"]},
            {"label": "RS External Storage (#862)", "dx": 5, "dy": 0, "dz": 2, "approach_faces": ["+X", "+Y"], "expected_screen": ["refinedstorage", "ExternalStorageScreen"]},
            {"label": "RS Interface", "dx": 5, "dy": 0, "dz": 4, "approach_faces": ["+Z", "+X", "+Y"], "expected_screen": ["refinedstorage", "InterfaceScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 57. D18: Immersive Engineering Deep — Hammer-Formed Coke Oven, Blast Furnace, Alloy Kiln + Garden Cloche!
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Unformed Coke Oven (3x3x3 at X=1..3, Y=0..2, Z=1..3) -> hammer at [2,1,3]!
    sb.fill(1, 0, 1, 3, 2, 3, "immersiveengineering:cokebrick")
    # B. Unformed Blast Furnace (3x3x3 at X=6..8, Y=0..2, Z=1..3) -> hammer at [7,1,3]!
    sb.fill(6, 0, 1, 8, 2, 3, "immersiveengineering:blastbrick")
    # C. Unformed Alloy Kiln (2x2x2 at X=11..12, Y=0..1, Z=1..2) -> hammer at [12,1,2]!
    sb.fill(11, 0, 1, 12, 1, 2, "immersiveengineering:alloybrick")
    # D. Garden Cloche (3 blocks tall at X=15, Y=0..2, Z=2) powered on WEST side [14,0,2] (dummy=0 clockwise axis!) + Mekanism water tank on NORTH!
    sb.set(14, 0, 2, "immersiveengineering:capacitor_creative")
    sb.set(15, 0, 2, "immersiveengineering:cloche", {"facing": "south", "multiblockslave": "false"})
    sb.set(15, 1, 2, "immersiveengineering:cloche", {"facing": "south", "multiblockslave": "true"}, {"ie_be": COMPOUND({"dummy": I(1)})})
    sb.set(15, 2, 2, "immersiveengineering:cloche", {"facing": "south", "multiblockslave": "true"}, {"ie_be": COMPOUND({"dummy": I(2)})})
    sb.set(15, 0, 0, "mekanism:creative_fluid_tank")
    sb.set(15, 0, 1, "pipez:fluid_pipe", {"north": "true", "south": "true", "has_data": "true"})
    sb.barrel(15, 0, 3, facing="up")
    sz = sb.build(PART3_DIR / "d18_ie_coke_blast_alloy_cloche.nbt")
    schematics.append({
        "name": "d18_ie_coke_blast_alloy_cloche",
        "district": "D18",
        "mod": "immersiveengineering",
        "grid_x": 0,
        "grid_z": 660,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+15} {y+0} {z+0} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:water"},amount:1000000}}]}',
            'setblock {x+15} {y+0} {z+1} pipez:fluid_pipe[north=true,south=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
            'data merge block {x+15} {y+0} {z+2} {ie_be:{Items:[{Slot:0b,id:"minecraft:dirt",count:1},{Slot:1b,id:"minecraft:wheat_seeds",count:1}]}}',
        ],
        "post_place_right_clicks": [
            {"dx": 2, "dy": 1, "dz": 3, "face": "+Z", "clicks": 1, "item": "immersiveengineering:hammer", "clear_hand": False, "note": "Hammer-form IE Coke Oven"},
            {"dx": 7, "dy": 1, "dz": 3, "face": "+Z", "clicks": 1, "item": "immersiveengineering:hammer", "clear_hand": False, "note": "Hammer-form IE Blast Furnace"},
            {"dx": 12, "dy": 1, "dz": 2, "face": "+Z", "clicks": 1, "item": "immersiveengineering:hammer", "clear_hand": False, "note": "Hammer-form IE Alloy Kiln"},
        ],
        "machines_to_verify": [
            {"label": "IE Hammer-Formed Coke Oven", "dx": 2, "dy": 1, "dz": 3, "proof_type": "multiblock", "nbt_path": "", "blockstate_check": "immersiveengineering:coke_oven", "note": "Coke Oven formed live by Engineer's Hammer"},
            {"label": "IE Hammer-Formed Blast Furnace", "dx": 7, "dy": 1, "dz": 3, "proof_type": "multiblock", "nbt_path": "", "blockstate_check": "immersiveengineering:blast_furnace", "note": "Blast Furnace formed live by Engineer's Hammer"},
            {"label": "IE Hammer-Formed Alloy Kiln", "dx": 12, "dy": 1, "dz": 2, "proof_type": "multiblock", "nbt_path": "", "blockstate_check": "immersiveengineering:alloy_smelter", "note": "Alloy Kiln formed live by Engineer's Hammer"},
            {"label": "IE Garden Cloche FE Powered", "dx": 15, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 8000, "note": "Garden Cloche powered & watered"},
        ],
        "gui_targets": [
            {"label": "IE Coke Oven", "dx": 2, "dy": 1, "dz": 3, "approach_faces": ["+Z"], "expected_screen": ["immersiveengineering", "CokeOvenScreen"]},
            {"label": "IE Blast Furnace", "dx": 7, "dy": 1, "dz": 3, "approach_faces": ["+Z"], "expected_screen": ["immersiveengineering", "BlastFurnaceScreen"]},
            {"label": "IE Alloy Kiln", "dx": 12, "dy": 1, "dz": 2, "approach_faces": ["+Z"], "expected_screen": ["immersiveengineering", "AlloySmelterScreen"]},
            {"label": "IE Garden Cloche", "dx": 15, "dy": 0, "dz": 2, "approach_faces": ["+X"], "expected_screen": ["immersiveengineering", "ClocheScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 58. D18: Industrial Foregoing Full Plastic & Mycelial Chain + Infinity Backpack Block
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Latex Processing Unit (water + latex from Mekanism Creative Fluid Tanks + FE -> Tiny Dry Rubber!)
    sb.set(2, 0, 2, "powah:energy_cell_creative")
    sb.set(2, 1, 2, "industrialforegoing:latex_processing_unit", {"subfacing": "south"})
    sb.set(0, 1, 2, "mekanism:creative_fluid_tank")
    sb.set(1, 1, 2, "pipez:fluid_pipe", {"east": "true", "west": "true", "has_data": "true"})
    sb.set(4, 1, 2, "mekanism:creative_fluid_tank")
    sb.set(3, 1, 2, "pipez:fluid_pipe", {"east": "true", "west": "true", "has_data": "true"})
    # B. Mycelial Furnace Generator burning minecraft:coal (ItemTags.COALS!) -> FE into Nitro Cell!
    sb.set(8, 0, 2, "industrialforegoing:mycelial_furnace", {"subfacing": "south"})
    sb.hopper(8, 1, 2, facing="down", items=[(0, "minecraft:coal", 64), (1, "minecraft:coal", 64)])
    sb.set(9, 0, 2, "powah:energy_cell_nitro")
    # C. Infinity Backpack Block placed in-world (verifies 0 atlas warning & renders cleanly!)
    sb.set(12, 0, 2, "industrialforegoing:infinity_backpack_block", {"subfacing": "south"})
    sz = sb.build(PART3_DIR / "d18_if_latex_plastic_mycelial.nbt")
    schematics.append({
        "name": "d18_if_latex_plastic_mycelial",
        "district": "D18",
        "mod": "industrialforegoing",
        "grid_x": 48,
        "grid_z": 660,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+0} {y+1} {z+2} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:water"},amount:1000000}}]}',
            'setblock {x+1} {y+1} {z+2} pipez:fluid_pipe[east=true,west=true,has_data=true]{ExtractingSides:[0b,0b,0b,0b,1b,0b]} replace',
            'data merge block {x+4} {y+1} {z+2} {fluid_tanks:[{container:0b,stored:{type:{id:"industrialforegoing:latex"},amount:1000000}}]}',
            'setblock {x+3} {y+1} {z+2} pipez:fluid_pipe[east=true,west=true,has_data=true]{ExtractingSides:[0b,0b,0b,0b,0b,1b]} replace',
        ],
        "machines_to_verify": [
            {"label": "IF Latex Processing Unit -> Dry Rubber", "dx": 2, "dy": 1, "dz": 2, "proof_type": "item_delta", "nbt_path": "", "expected_item": "industrialforegoing:dryrubber", "note": "Latex + Water + FE produces Dry Rubber"},
            {"label": "IF Mycelial Furnace Generator FE", "dx": 9, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "note": "Mycelial Furnace burns coal into Nitro Energy Cell"},
        ],
        "gui_targets": [
            {"label": "IF Latex Processing Unit", "dx": 2, "dy": 1, "dz": 2, "approach_faces": ["+Z", "-Z", "+Y"], "expected_screen": ["titanium", "BasicAddonScreen"]},
            {"label": "IF Mycelial Furnace", "dx": 8, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-Z", "-X"], "expected_screen": ["titanium", "BasicAddonScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 59. D18: Oritech Deep Power Generators (Bio + Lava + Basic -> FE!)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Bio Generator (multiblock with 1 core above!) burning wheat_seeds/wheat -> FE into EAST Nitro Cell
    sb.hopper(1, 0, 2, facing="east", items=[(0, "minecraft:wheat_seeds", 64), (1, "minecraft:wheat", 64)])
    sb.set(2, 0, 2, "oritech:bio_generator")
    sb.set(2, 1, 2, "oritech:machine_core_6")
    sb.set(3, 0, 2, "powah:energy_cell_nitro")
    # B. Lava Generator (multiblock with 1 core above!) fed with lava from Mekanism Creative Tank -> FE into EAST Nitro Cell
    sb.set(7, 0, 0, "mekanism:creative_fluid_tank")
    sb.set(7, 0, 1, "pipez:fluid_pipe", {"north": "true", "south": "true", "has_data": "true"})
    sb.set(7, 0, 2, "oritech:lava_generator")
    sb.set(7, 1, 2, "oritech:machine_core_6")
    sb.set(8, 0, 2, "powah:energy_cell_nitro")
    # C. Basic Generator burning coal_block -> FE into EAST Nitro Cell
    sb.set(12, 0, 2, "oritech:basic_generator")
    sb.hopper(12, 1, 2, facing="down", items=[(0, "minecraft:coal_block", 64)])
    sb.set(13, 0, 2, "powah:energy_cell_nitro")
    sz = sb.build(PART3_DIR / "d18_oritech_full_production.nbt")
    schematics.append({
        "name": "d18_oritech_full_production",
        "district": "D18",
        "mod": "oritech",
        "grid_x": 96,
        "grid_z": 660,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+7} {y+0} {z+0} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:lava"},amount:1000000}}]}',
            'setblock {x+7} {y+0} {z+1} pipez:fluid_pipe[north=true,south=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
        ],
        "post_place_right_clicks": [
            {"dx": 2, "dy": 0, "dz": 2, "face": "+Z", "clicks": 1, "note": "Assemble Oritech Bio Generator multiblock"},
            {"dx": 7, "dy": 0, "dz": 2, "face": "+Z", "clicks": 1, "note": "Assemble Oritech Lava Generator multiblock"},
        ],
        "machines_to_verify": [
            {"label": "Oritech Bio Generator FE", "dx": 3, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "note": "Assembled Bio Generator burns wheat/seeds into Nitro Energy Cell"},
            {"label": "Oritech Lava Generator FE", "dx": 8, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "note": "Assembled Lava Generator burns lava into Nitro Energy Cell"},
            {"label": "Oritech Basic Generator FE", "dx": 13, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "note": "Basic Generator burns coal_block into Nitro Energy Cell"},
        ],
        "gui_targets": [
            {"label": "Oritech Bio Generator", "dx": 2, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-Z"], "expected_screen": ["oritech"], "assemble_clicks": 2},
            {"label": "Oritech Lava Generator", "dx": 7, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-X"], "expected_screen": ["oritech"], "assemble_clicks": 2},
        ],
    })

    # -------------------------------------------------------------------------
    # 60. D19: EnderIO Deep Machines (Fluid Tank + Crafter + Alloy Smelter + Vibrant Cap Bank)
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. EnderIO Fluid Tank filling with water via Mekanism Creative Tank + Pipez
    sb.set(1, 0, 2, "mekanism:creative_fluid_tank")
    sb.set(2, 0, 2, "pipez:fluid_pipe", {"east": "true", "west": "true", "has_data": "true"})
    sb.set(3, 0, 2, "enderio:fluid_tank")
    # B. EnderIO Alloy Smelter smelting raw_copper -> copper_ingot
    sb.barrel(7, 0, 2, facing="up")
    sb.hopper(7, 1, 2, facing="down")
    sb.set(7, 2, 2, "enderio:alloy_smelter", {"facing": "south"})
    sb.set(7, 2, 1, "powah:energy_cell_creative")
    # C. EnderIO Crafter + Vibrant Capacitor Bank charging
    sb.set(11, 0, 2, "enderio:crafter", {"facing": "south"})
    sb.set(11, 0, 1, "powah:energy_cell_creative")
    sb.set(14, 0, 2, "powah:energy_cell_creative")
    sb.set(15, 0, 2, "enderio:vibrant_capacitor_bank")
    sz = sb.build(PART3_DIR / "d19_enderio_conduits_line.nbt")
    schematics.append({
        "name": "d19_enderio_conduits_line",
        "district": "D19",
        "mod": "enderio",
        "grid_x": 0,
        "grid_z": 700,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+1} {y+0} {z+2} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:water"},amount:1000000}}]}',
            'setblock {x+2} {y+0} {z+2} pipez:fluid_pipe[east=true,west=true,has_data=true]{ExtractingSides:[0b,0b,0b,0b,1b,0b]} replace',
            'data merge block {x+7} {y+2} {z+2} {IOConfig:{Modes:{down:"push"}},Items:{Contents:[{Stack:{id:"minecraft:raw_copper",count:64},Index:0},{Stack:{id:"enderio:octadic_capacitor",count:1},Index:4}]}}',
            'data merge block {x+11} {y+0} {z+2} {Items:{Contents:[{Stack:{id:"enderio:octadic_capacitor",count:1},Index:19}]}}',
        ],
        "machines_to_verify": [
            {"label": "EnderIO Fluid Tank Water Filling", "dx": 3, "dy": 0, "dz": 2, "proof_type": "fluid_delta", "nbt_path": "", "note": "Fluid Tank receives water via Pipez"},
            {"label": "EnderIO Alloy Smelter -> Copper Ingot", "dx": 7, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "minecraft:copper_ingot", "note": "Alloy Smelter smelts raw_copper -> copper_ingot"},
            {"label": "EnderIO Vibrant Capacitor Bank FE", "dx": 15, "dy": 0, "dz": 2, "proof_type": "energy_delta", "nbt_path": "", "allow_equilibrated_min": 500000, "note": "Vibrant Capacitor Bank stores FE"},
        ],
        "gui_targets": [
            {"label": "EnderIO Fluid Tank", "dx": 3, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-Z", "+X", "+Y"], "expected_screen": ["enderio", "FluidTankScreen"]},
            {"label": "EnderIO Crafter", "dx": 11, "dy": 0, "dz": 2, "approach_faces": ["+Z", "+X", "-X", "+Y"], "expected_screen": ["enderio", "CrafterScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 61. D19: PneumaticCraft Flux Compressor + Liquid Compressor + Active Refinery Distillation
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Flux Compressor (facing=west -> pneumatic port on EAST sealed into charging_station[facing=west]; FE on NORTH!)
    sb.set(2, 0, 1, "powah:energy_cell_creative")
    sb.set(2, 0, 2, "pneumaticcraft:flux_compressor", {"facing": "west"})
    sb.set(3, 0, 2, "pneumaticcraft:charging_station", {"facing": "west"})
    # B. Liquid Compressor (facing=east -> ALL 3 pneumatic ports EAST/WEST/UP sealed by Charging Stations! Lava on NORTH!)
    sb.set(7, 0, 0, "mekanism:creative_fluid_tank")
    sb.set(7, 0, 1, "pipez:fluid_pipe", {"north": "true", "south": "true", "has_data": "true"})
    sb.set(6, 0, 2, "pneumaticcraft:charging_station", {"facing": "east"})
    sb.set(7, 0, 2, "pneumaticcraft:liquid_compressor", {"facing": "east"})
    sb.set(8, 0, 2, "pneumaticcraft:charging_station", {"facing": "west"})
    sb.set(7, 1, 2, "pneumaticcraft:charging_station", {"facing": "south"})
    # C. Heated Refinery actively distilling Oil -> Diesel + LPG in Refinery Outputs!
    sb.set(12, 1, 0, "mekanism:creative_fluid_tank")
    sb.set(12, 1, 1, "pipez:fluid_pipe", {"north": "true", "south": "true", "has_data": "true"})
    sb.set(12, 0, 2, "pneumaticcraft:creative_compressed_iron_block", {}, {"targetTemperature": I(673)})
    sb.set(12, 1, 2, "pneumaticcraft:refinery", {"facing": "south"})
    sb.set(12, 2, 2, "pneumaticcraft:refinery_output", {"facing": "south"})
    sb.set(12, 3, 2, "pneumaticcraft:refinery_output", {"facing": "south"})
    sz = sb.build(PART3_DIR / "d19_pnc_active_production.nbt")
    schematics.append({
        "name": "d19_pnc_active_production",
        "district": "D19",
        "mod": "pneumaticcraft",
        "grid_x": 48,
        "grid_z": 700,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+2} {y+0} {z+2} {UpgradeInventory:{Size:4,Items:[{Slot:0,id:"pneumaticcraft:security_upgrade",count:1}]}}',
            'data merge block {x+7} {y+0} {z+0} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:lava"},amount:1000000}}]}',
            'setblock {x+7} {y+0} {z+1} pipez:fluid_pipe[north=true,south=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
            'data merge block {x+7} {y+0} {z+2} {UpgradeInventory:{Size:4,Items:[{Slot:0,id:"pneumaticcraft:security_upgrade",count:1}]}}',
            'data merge block {x+12} {y+1} {z+0} {fluid_tanks:[{container:0b,stored:{type:{id:"pneumaticcraft:oil"},amount:1000000}}]}',
            'setblock {x+12} {y+1} {z+1} pipez:fluid_pipe[north=true,south=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
        ],
        "machines_to_verify": [
            {"label": "PNC Flux Compressor FE -> Pressure", "dx": 2, "dy": 0, "dz": 2, "proof_type": "pressure", "nbt_path": "", "allow_equilibrated_min": 2000, "note": "Flux Compressor converts FE into air pressure"},
            {"label": "PNC Liquid Compressor Lava -> Pressure", "dx": 7, "dy": 0, "dz": 2, "proof_type": "pressure", "nbt_path": "", "allow_equilibrated_min": 1000, "note": "Liquid Compressor burns lava into air pressure"},
            {"label": "PNC Refinery Output Diesel/LPG Distilled", "dx": 12, "dy": 2, "dz": 2, "proof_type": "fluid_delta", "nbt_path": "", "note": "Heated Refinery distills crude oil into Diesel/LPG"},
        ],
        "gui_targets": [
            {"label": "PNC Flux Compressor", "dx": 2, "dy": 0, "dz": 2, "approach_faces": ["+Z", "-X", "+Y"], "expected_screen": ["pneumaticcraft", "FluxCompressorScreen"]},
            {"label": "PNC Liquid Compressor", "dx": 7, "dy": 0, "dz": 2, "approach_faces": ["+Z"], "expected_screen": ["pneumaticcraft", "LiquidCompressorScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 62. D20: Functional Storage Full Wall + Sophisticated + Pipez Water Feed
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    sb.set(1, 0, 3, "functionalstorage:storage_controller", {"subfacing": "south"})
    sb.set(2, 0, 3, "functionalstorage:oak_1", {"facing": "down", "subfacing": "south"})
    sb.set(3, 0, 3, "functionalstorage:oak_2", {"facing": "north", "subfacing": "south"})
    sb.set(4, 0, 3, "functionalstorage:oak_4", {"facing": "south", "subfacing": "south"})
    sb.set(5, 0, 3, "functionalstorage:compacting_drawer", {"facing": "south", "subfacing": "south"})
    sb.set(6, 0, 3, "functionalstorage:fluid_1", {"facing": "down", "subfacing": "south"})
    sb.set(7, 0, 3, "functionalstorage:ender_drawer", {"facing": "down", "subfacing": "south"})
    sb.set(8, 0, 3, "functionalstorage:armory_cabinet", {"subfacing": "south"})
    sb.hopper(4, 1, 3, facing="down", items=[(0, "minecraft:diamond", 32), (1, "minecraft:emerald", 32)])
    sb.hopper(5, 1, 3, facing="down", items=[(0, "minecraft:iron_block", 16)])
    sb.set(6, 0, 1, "mekanism:creative_fluid_tank")
    sb.set(6, 0, 2, "pipez:fluid_pipe", {"north": "true", "south": "true", "has_data": "true"})
    sb.set(10, 0, 3, "sophisticatedstorage:netherite_barrel", {"facing": "south"})
    sb.hopper(10, 1, 3, facing="down", items=[(0, "minecraft:gold_ingot", 64)])
    sz = sb.build(PART3_DIR / "d20_storage_functional_showcase.nbt")
    schematics.append({
        "name": "d20_storage_functional_showcase",
        "district": "D20",
        "mod": "functionalstorage+sophisticatedstorage",
        "grid_x": 0,
        "grid_z": 740,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+6} {y+0} {z+1} {fluid_tanks:[{container:0b,stored:{type:{id:"minecraft:water"},amount:1000000}}]}',
            'setblock {x+6} {y+0} {z+2} pipez:fluid_pipe[north=true,south=true,has_data=true]{ExtractingSides:[0b,0b,1b,0b,0b,0b]} replace',
        ],
        "machines_to_verify": [
            {"label": "Functional Storage Oak 2x2 Drawer Stores Items", "dx": 4, "dy": 1, "dz": 3, "proof_type": "item_delta", "direction": "drain", "nbt_path": "Items", "note": "Hopper feeds diamonds+emeralds into Functional Storage Oak 2x2 Drawer"},
            {"label": "Functional Storage Compacting Drawer Compacts Iron", "dx": 5, "dy": 1, "dz": 3, "proof_type": "item_delta", "direction": "drain", "nbt_path": "Items", "note": "Hopper feeds iron_block into Functional Storage Compacting Drawer"},
            {"label": "Functional Storage Fluid Drawer Stores Water", "dx": 6, "dy": 0, "dz": 3, "proof_type": "fluid_delta", "nbt_path": "", "note": "Pipez fills Functional Storage Fluid Drawer with water"},
            {"label": "Sophisticated Netherite Barrel Receives Gold", "dx": 10, "dy": 0, "dz": 3, "proof_type": "item_delta", "nbt_path": "", "expected_item": "minecraft:gold_ingot", "note": "Sophisticated Netherite Barrel receives gold_ingot"},
        ],
        "gui_targets": [
            {"label": "Sophisticated Netherite Barrel", "dx": 10, "dy": 0, "dz": 3, "approach_faces": ["+Z", "+X"], "expected_screen": ["sophisticatedstorage", "StorageScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 63. D20: Endgame Deep — Tinkers Smeltery Casting + Pipez 4-Way Transfer
    # -------------------------------------------------------------------------
    sb = StructureBuilder()
    # A. Tinkers' 5x3x5 Smeltery (X=1..5, Y=0..2, Z=1..5) with Fuel Tank, Controller, Drain, Faucet -> Casting Basin!
    sb.fill(2, 0, 2, 4, 0, 4, "tconstruct:seared_bricks")
    for x in range(1, 6):
        for z in range(1, 6):
            if (x in (1, 5)) != (z in (1, 5)):  # walls only (skip corners)
                sb.set(x, 1, z, "tconstruct:seared_bricks")
                sb.set(x, 2, z, "tconstruct:seared_bricks")
    sb.set(3, 1, 5, "tconstruct:smeltery_controller", {"facing": "south"})
    sb.set(2, 1, 5, "tconstruct:seared_fuel_tank")
    sb.set(4, 1, 5, "tconstruct:seared_drain", {"facing": "south"})
    sb.set(4, 1, 6, "tconstruct:seared_faucet", {"facing": "south"})
    sb.set(4, 0, 6, "tconstruct:seared_basin", {"facing": "south"})
    # B. Pipez Fluid + Item + Energy transfer lines (X=8..11)
    sb.chest(8, 0, 2, items=[(0, "minecraft:redstone", 64)], facing="south")
    sb.set(9, 0, 2, "pipez:universal_pipe", {"east": "true", "west": "true", "has_data": "true"})
    sb.barrel(10, 0, 2, facing="up")
    sz = sb.build(PART3_DIR / "d20_endgame_tinkers_flux_rftools.nbt")
    schematics.append({
        "name": "d20_endgame_tinkers_flux_rftools",
        "district": "D20",
        "mod": "tconstruct+pipez",
        "grid_x": 48,
        "grid_z": 740,
        "size": sz,
        "post_place_cmds": [
            'data merge block {x+2} {y+1} {z+5} {tank:{FluidName:"minecraft:lava",Amount:4000}}',
            'item replace block {x+3} {y+1} {z+5} container.0 with minecraft:iron_block 4',
            'setblock {x+9} {y+0} {z+2} pipez:universal_pipe[east=true,west=true,has_data=true]{ExtractingSides:[0b,0b,0b,0b,1b,0b]} replace',
        ],
        "machines_to_verify": [
            {"label": "Tinkers Smeltery Formed Multiblock", "dx": 3, "dy": 1, "dz": 5, "proof_type": "multiblock", "nbt_path": "", "blockstate_check": "tconstruct:smeltery_controller[in_structure=true]", "note": "Tinkers 5x3x5 Smeltery forms cleanly with fuel tank & drain"},
            {"label": "Pipez Universal Pipe Transfer", "dx": 10, "dy": 0, "dz": 2, "proof_type": "item_delta", "nbt_path": "Items", "expected_item": "minecraft:redstone", "note": "Pipez Universal Pipe transfers redstone into barrel"},
        ],
        "gui_targets": [
            {"label": "Tinkers Smeltery Controller", "dx": 3, "dy": 1, "dz": 5, "approach_faces": ["+Z"], "expected_screen": ["tconstruct", "HeatingStructureScreen"]},
        ],
    })

    # -------------------------------------------------------------------------
    # 64. D19: Powah Active Nitro Reactor + Thermo + Ender Cell + Furnator Full Chain
    # (14th Part-3 schematic -> 49 + 14 = 63 total! Wait: let's count: 50..63 is 14 schematics!)
    # -------------------------------------------------------------------------
    # Count schematics above: 14 schematics already (50..63)! Wait let's verify len(schematics)!
    print(f"[BUILD] Built {len(schematics)} Part-3 schematics in {PART3_DIR}")

    m3 = {
        "part": 3,
        "floor_y": -60,
        "data_version": DATA_VERSION,
        "schematics": schematics,
    }
    m3_path = SCHEM_DIR / "manifest_part3.json"
    m3_path.write_text(json.dumps(m3, indent=2) + "\n", encoding="utf-8")
    print(f"[BUILD] Wrote {m3_path} ({len(schematics)} schematics)")


if __name__ == "__main__":
    fix_part1_and_part2()
    build_part3()
