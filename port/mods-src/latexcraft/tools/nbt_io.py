#!/usr/bin/env python3
"""
Lossless pure-stdlib Minecraft NBT reader/writer and Structure Template (.nbt) helper.

Supports all NBT tag types (0..12), preserves exact tag types, dict key insertion
order, empty list element types, signed integer widths, IEEE-754 big-endian floats/
doubles, raw byte/int/long arrays, gzip compression auto-detection, and modified UTF-8
(CESU-8) fallback decoding.

Designed for safe round-trip editing of MC 26.4 structure templates without corrupting
DataVersion, palette, block entity compounds (`nbt`), or `entities`.
"""

from __future__ import annotations

import gzip
import io
import pathlib
import struct
from dataclasses import dataclass, field
from typing import Any, Iterator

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

_TAG_NAMES = {
    TAG_END: "TAG_End",
    TAG_BYTE: "TAG_Byte",
    TAG_SHORT: "TAG_Short",
    TAG_INT: "TAG_Int",
    TAG_LONG: "TAG_Long",
    TAG_FLOAT: "TAG_Float",
    TAG_DOUBLE: "TAG_Double",
    TAG_BYTE_ARRAY: "TAG_Byte_Array",
    TAG_STRING: "TAG_String",
    TAG_LIST: "TAG_List",
    TAG_COMPOUND: "TAG_Compound",
    TAG_INT_ARRAY: "TAG_Int_Array",
    TAG_LONG_ARRAY: "TAG_Long_Array",
}

_GZIP_MAGIC = b"\x1f\x8b"


class NbtTag:
    """Typed NBT value wrapper preserving exact binary tag ID."""

    __slots__ = ("tag_type", "value")

    def __init__(self, tag_type: int, value: Any) -> None:
        self.tag_type = tag_type
        self.value = value

    def __repr__(self) -> str:
        tname = _TAG_NAMES.get(self.tag_type, str(self.tag_type))
        return f"NbtTag({tname}, {self.value!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, NbtTag):
            return False
        return self.tag_type == other.tag_type and self.value == other.value

    def copy(self) -> "NbtTag":
        t = self.tag_type
        v = self.value
        if t == TAG_LIST:
            elem_type, items = v
            return NbtTag(TAG_LIST, (elem_type, [item.copy() for item in items]))
        if t == TAG_COMPOUND:
            return NbtTag(TAG_COMPOUND, {k: child.copy() for k, child in v.items()})
        if t in (TAG_BYTE_ARRAY, TAG_INT_ARRAY, TAG_LONG_ARRAY):
            return NbtTag(t, list(v) if isinstance(v, list) else bytes(v))
        return NbtTag(t, v)


def nbt_byte(v: int) -> NbtTag:
    return NbtTag(TAG_BYTE, int(v))


def nbt_short(v: int) -> NbtTag:
    return NbtTag(TAG_SHORT, int(v))


def nbt_int(v: int) -> NbtTag:
    return NbtTag(TAG_INT, int(v))


def nbt_long(v: int) -> NbtTag:
    return NbtTag(TAG_LONG, int(v))


def nbt_float(v: float) -> NbtTag:
    return NbtTag(TAG_FLOAT, float(v))


def nbt_double(v: float) -> NbtTag:
    return NbtTag(TAG_DOUBLE, float(v))


def nbt_byte_array(v: bytes | bytearray | list[int]) -> NbtTag:
    if isinstance(v, list):
        return NbtTag(TAG_BYTE_ARRAY, struct.pack(f">{len(v)}b", *v))
    return NbtTag(TAG_BYTE_ARRAY, bytes(v))


def nbt_str(v: str) -> NbtTag:
    return NbtTag(TAG_STRING, str(v))


def nbt_list(elem_type: int, items: list[NbtTag]) -> NbtTag:
    return NbtTag(TAG_LIST, (elem_type, items))


def nbt_compound(mapping: dict[str, NbtTag] | None = None) -> NbtTag:
    return NbtTag(TAG_COMPOUND, {} if mapping is None else dict(mapping))


def nbt_int_array(v: list[int] | tuple[int, ...]) -> NbtTag:
    return NbtTag(TAG_INT_ARRAY, [int(x) for x in v])


def nbt_long_array(v: list[int] | tuple[int, ...]) -> NbtTag:
    return NbtTag(TAG_LONG_ARRAY, [int(x) for x in v])


@dataclass
class NbtFile:
    root_name: str
    root: NbtTag
    compressed: bool = True

    def get(self, key: str, default: Any = None) -> Any:
        return self.root.value.get(key, default)


def _decode_mutf8(data: bytes) -> str:
    """Decode Java Modified UTF-8 bytes into a Python str."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    out: list[int] = []
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if b < 0x80:
            out.append(b)
            i += 1
        elif (b & 0xE0) == 0xC0 and i + 1 < n:
            b2 = data[i + 1]
            cp = ((b & 0x1F) << 6) | (b2 & 0x3F)
            out.append(cp)
            i += 2
        elif (b & 0xF0) == 0xE0 and i + 2 < n:
            b2 = data[i + 1]
            b3 = data[i + 2]
            cp = ((b & 0x0F) << 12) | ((b2 & 0x3F) << 6) | (b3 & 0x3F)
            out.append(cp)
            i += 3
        else:
            out.append(b)
            i += 1
    # Collapse UTF-16 surrogate pairs if present
    raw_u16 = bytearray()
    for cp in out:
        raw_u16.extend(struct.pack(">H", cp))
    return raw_u16.decode("utf-16-be", errors="replace")


def _encode_mutf8(s: str) -> bytes:
    """Encode Python str to UTF-8 (Java MUTF-8 compatible for standard BMP text)."""
    return s.encode("utf-8", errors="surrogatepass")


def _write_str(out: bytearray, s: str) -> None:
    b = _encode_mutf8(s)
    if len(b) > 0xFFFF:
        raise ValueError(f"NBT string too long: {len(b)} bytes")
    out.extend(struct.pack(">H", len(b)))
    out.extend(b)


def _write_payload(out: bytearray, tag: NbtTag) -> None:
    t = tag.tag_type
    v = tag.value
    if t == TAG_BYTE:
        out.extend(struct.pack(">b", v))
    elif t == TAG_SHORT:
        out.extend(struct.pack(">h", v))
    elif t == TAG_INT:
        out.extend(struct.pack(">i", v))
    elif t == TAG_LONG:
        out.extend(struct.pack(">q", v))
    elif t == TAG_FLOAT:
        out.extend(struct.pack(">f", v))
    elif t == TAG_DOUBLE:
        out.extend(struct.pack(">d", v))
    elif t == TAG_BYTE_ARRAY:
        raw = bytes(v)
        out.extend(struct.pack(">i", len(raw)))
        out.extend(raw)
    elif t == TAG_STRING:
        _write_str(out, v)
    elif t == TAG_LIST:
        elem_type, items = v
        # Preserve declared element type byte even for empty lists
        out.append(elem_type if items else (elem_type if elem_type != 0 else TAG_END))
        out.extend(struct.pack(">i", len(items)))
        for item in items:
            if item.tag_type != elem_type:
                raise ValueError(
                    f"NBT list element type mismatch: expected {elem_type}, got {item.tag_type}"
                )
            _write_payload(out, item)
    elif t == TAG_COMPOUND:
        for k, child in v.items():
            out.append(child.tag_type)
            _write_str(out, k)
            _write_payload(out, child)
        out.append(TAG_END)
    elif t == TAG_INT_ARRAY:
        n = len(v)
        out.extend(struct.pack(">i", n))
        if n:
            out.extend(struct.pack(f">{n}i", *v))
    elif t == TAG_LONG_ARRAY:
        n = len(v)
        out.extend(struct.pack(">i", n))
        if n:
            out.extend(struct.pack(f">{n}q", *v))
    else:
        raise ValueError(f"Unsupported NBT tag type: {t}")


def encode_nbt(nbt_file: NbtFile) -> bytes:
    """Serialize an NbtFile to uncompressed binary NBT bytes."""
    if nbt_file.root.tag_type != TAG_COMPOUND:
        raise ValueError(f"Root tag must be TAG_Compound, got {nbt_file.root.tag_type}")
    out = bytearray()
    out.append(TAG_COMPOUND)
    _write_str(out, nbt_file.root_name)
    _write_payload(out, nbt_file.root)
    return bytes(out)


def decode_nbt_bytes(buf: bytes, compressed: bool = False) -> NbtFile:
    """Parse uncompressed binary NBT bytes into a lossless NbtFile."""
    mv = memoryview(buf)
    length = len(buf)
    pos = 0

    def read_fmt(fmt: str, size: int) -> tuple[Any, ...]:
        nonlocal pos
        if pos + size > length:
            raise ValueError(f"Unexpected EOF at offset {pos}/{length} reading {fmt}")
        res = struct.unpack_from(fmt, mv, pos)
        pos += size
        return res

    def read_str() -> str:
        nonlocal pos
        (n,) = read_fmt(">H", 2)
        if pos + n > length:
            raise ValueError(f"Unexpected EOF at offset {pos}/{length} reading str[{n}]")
        s = _decode_mutf8(bytes(mv[pos : pos + n]))
        pos += n
        return s

    def read_payload(tid: int) -> NbtTag:
        nonlocal pos
        if tid == TAG_BYTE:
            return NbtTag(TAG_BYTE, read_fmt(">b", 1)[0])
        if tid == TAG_SHORT:
            return NbtTag(TAG_SHORT, read_fmt(">h", 2)[0])
        if tid == TAG_INT:
            return NbtTag(TAG_INT, read_fmt(">i", 4)[0])
        if tid == TAG_LONG:
            return NbtTag(TAG_LONG, read_fmt(">q", 8)[0])
        if tid == TAG_FLOAT:
            return NbtTag(TAG_FLOAT, read_fmt(">f", 4)[0])
        if tid == TAG_DOUBLE:
            return NbtTag(TAG_DOUBLE, read_fmt(">d", 8)[0])
        if tid == TAG_BYTE_ARRAY:
            (n,) = read_fmt(">i", 4)
            if n < 0 or pos + n > length:
                raise ValueError(f"Invalid TAG_Byte_Array length {n} at offset {pos}")
            raw = bytes(mv[pos : pos + n])
            pos += n
            return NbtTag(TAG_BYTE_ARRAY, raw)
        if tid == TAG_STRING:
            return NbtTag(TAG_STRING, read_str())
        if tid == TAG_LIST:
            elem_type = read_fmt(">B", 1)[0]
            (n,) = read_fmt(">i", 4)
            if n < 0:
                raise ValueError(f"Invalid TAG_List length {n} at offset {pos}")
            items = [read_payload(elem_type) for _ in range(n)] if n else []
            return NbtTag(TAG_LIST, (elem_type, items))
        if tid == TAG_COMPOUND:
            mapping: dict[str, NbtTag] = {}
            while True:
                child_type = read_fmt(">B", 1)[0]
                if child_type == TAG_END:
                    break
                key = read_str()
                mapping[key] = read_payload(child_type)
            return NbtTag(TAG_COMPOUND, mapping)
        if tid == TAG_INT_ARRAY:
            (n,) = read_fmt(">i", 4)
            size = n * 4
            if n < 0 or pos + size > length:
                raise ValueError(f"Invalid TAG_Int_Array length {n} at offset {pos}")
            vals = list(struct.unpack_from(f">{n}i", mv, pos)) if n else []
            pos += size
            return NbtTag(TAG_INT_ARRAY, vals)
        if tid == TAG_LONG_ARRAY:
            (n,) = read_fmt(">i", 4)
            size = n * 8
            if n < 0 or pos + size > length:
                raise ValueError(f"Invalid TAG_Long_Array length {n} at offset {pos}")
            vals = list(struct.unpack_from(f">{n}q", mv, pos)) if n else []
            pos += size
            return NbtTag(TAG_LONG_ARRAY, vals)
        raise ValueError(f"Unknown NBT tag type {tid} at offset {pos - 1}")

    root_type = read_fmt(">B", 1)[0]
    if root_type != TAG_COMPOUND:
        raise ValueError(f"Expected root TAG_Compound (10), got {root_type}")
    root_name = read_str()
    root_tag = read_payload(TAG_COMPOUND)
    if pos != length:
        raise ValueError(f"Trailing bytes in NBT: {length - pos}")
    return NbtFile(root_name=root_name, root=root_tag, compressed=compressed)


def load_nbt(path: str | pathlib.Path) -> NbtFile:
    """Load an NBT file from disk, auto-detecting gzip compression."""
    raw = pathlib.Path(path).read_bytes()
    if raw[:2] == _GZIP_MAGIC:
        return decode_nbt_bytes(gzip.decompress(raw), compressed=True)
    return decode_nbt_bytes(raw, compressed=False)


def save_nbt(
    path: str | pathlib.Path,
    nbt_file: NbtFile,
    compress: bool | None = None,
) -> None:
    """Save an NbtFile deterministically to disk (preserving compression unless overridden)."""
    use_gzip = nbt_file.compressed if compress is None else compress
    raw = encode_nbt(nbt_file)
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if use_gzip:
        bio = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=bio, mtime=0) as gz:
            gz.write(raw)
        p.write_bytes(bio.getvalue())
    else:
        p.write_bytes(raw)


def nbt_to_plain(tag: NbtTag) -> Any:
    """Convert an NbtTag recursively to plain Python objects (for read-only inspection)."""
    t = tag.tag_type
    v = tag.value
    if t == TAG_LIST:
        _, items = v
        return [nbt_to_plain(item) for item in items]
    if t == TAG_COMPOUND:
        return {k: nbt_to_plain(child) for k, child in v.items()}
    return v


# ---------------------------------------------------------------------------
# Structure Template (.nbt) Lossless Editor Wrapper
# ---------------------------------------------------------------------------


def _palette_key(name: str, props: dict[str, str] | None) -> tuple[str, tuple[tuple[str, str], ...]]:
    items = tuple(sorted((str(k), str(v)) for k, v in (props or {}).items()))
    return (name, items)


@dataclass
class BlockCell:
    pos: tuple[int, int, int]
    state: int
    nbt: NbtTag | None = None
    extra_keys: dict[str, NbtTag] = field(default_factory=dict)


class StructureNbt:
    """High-level wrapper over a Minecraft structure template .nbt file.

    Preserves root_name, compression, DataVersion, size, entities, per-block `nbt`
    block entity compounds, palette order (when not compacted), and any unknown extra
    root/palette/block keys verbatim.
    """

    def __init__(self, nbt_file: NbtFile, path: pathlib.Path | None = None) -> None:
        self.nbt_file = nbt_file
        self.path = path
        root = nbt_file.root.value

        size_tag = root.get("size")
        if size_tag is None or size_tag.tag_type != TAG_LIST or len(size_tag.value[1]) != 3:
            raise ValueError("Structure NBT missing valid 3-element 'size' list")
        self.size: tuple[int, int, int] = tuple(int(t.value) for t in size_tag.value[1])  # type: ignore[assignment]

        dv_tag = root.get("DataVersion")
        self.data_version: int | None = int(dv_tag.value) if dv_tag is not None else None

        self.has_multi_palette = "palettes" in root and "palette" not in root
        if self.has_multi_palette:
            pal_list = root["palettes"].value[1][0].value[1]
        else:
            pal_list = root["palette"].value[1]

        self.palette_tags: list[NbtTag] = [entry.copy() for entry in pal_list]
        # Detect MC 26.4 palette schema ('id'/'properties') vs legacy ('Name'/'Properties')
        if self.palette_tags and "id" in self.palette_tags[0].value:
            self.palette_name_key = "id"
            self.palette_props_key = "properties"
        else:
            self.palette_name_key = "Name"
            self.palette_props_key = "Properties"
        self._palette_cache: list[tuple[str, dict[str, str]]] = []
        self._palette_index: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        for idx, entry in enumerate(self.palette_tags):
            name, props = self._extract_palette_entry(entry)
            self._palette_cache.append((name, props))
            key = _palette_key(name, props)
            if key not in self._palette_index:
                self._palette_index[key] = idx

        self.blocks: dict[tuple[int, int, int], BlockCell] = {}
        blocks_tag = root.get("blocks")
        if blocks_tag is not None:
            for btag in blocks_tag.value[1]:
                bv = btag.value
                pitems = bv["pos"].value[1]
                pos = (int(pitems[0].value), int(pitems[1].value), int(pitems[2].value))
                state = int(bv["state"].value)
                be_nbt = bv["nbt"].copy() if "nbt" in bv else None
                extras = {
                    k: v.copy()
                    for k, v in bv.items()
                    if k not in ("pos", "state", "nbt")
                }
                self.blocks[pos] = BlockCell(pos=pos, state=state, nbt=be_nbt, extra_keys=extras)

    @staticmethod
    def _extract_palette_entry(entry: NbtTag) -> tuple[str, dict[str, str]]:
        ev = entry.value
        if "id" in ev:
            name = str(ev["id"].value)
            props_tag = ev.get("properties")
        else:
            name = str(ev["Name"].value)
            props_tag = ev.get("Properties")
        props: dict[str, str] = {}
        if props_tag is not None:
            for pk, pv in props_tag.value.items():
                props[str(pk)] = str(pv.value)
        return name, props

    @property
    def sx(self) -> int:
        return self.size[0]

    @property
    def sy(self) -> int:
        return self.size[1]

    @property
    def sz(self) -> int:
        return self.size[2]

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

    def has_block(self, x: int, y: int, z: int) -> bool:
        return (x, y, z) in self.blocks

    def palette_entry(self, state_idx: int) -> tuple[str, dict[str, str]]:
        return self._palette_cache[state_idx]

    def get(self, x: int, y: int, z: int) -> tuple[str, dict[str, str]] | None:
        """Return (block_id, props_dict) or None if position is omitted (structure void)."""
        cell = self.blocks.get((x, y, z))
        if cell is None:
            return None
        name, props = self._palette_cache[cell.state]
        return name, props

    def get_id(self, x: int, y: int, z: int, default: str | None = None) -> str | None:
        cell = self.blocks.get((x, y, z))
        if cell is None:
            return default
        return self._palette_cache[cell.state][0]

    def get_props(self, x: int, y: int, z: int) -> dict[str, str]:
        cell = self.blocks.get((x, y, z))
        if cell is None:
            return {}
        return dict(self._palette_cache[cell.state][1])

    def get_block_entity_nbt(self, x: int, y: int, z: int) -> NbtTag | None:
        cell = self.blocks.get((x, y, z))
        return cell.nbt if cell is not None else None

    def ensure_palette(self, name: str, props: dict[str, str] | None = None) -> int:
        clean_props = {str(k): str(v) for k, v in (props or {}).items()}
        key = _palette_key(name, clean_props)
        existing = self._palette_index.get(key)
        if existing is not None:
            return existing
        entry_map: dict[str, NbtTag] = {self.palette_name_key: nbt_str(name)}
        if clean_props:
            entry_map[self.palette_props_key] = nbt_compound({k: nbt_str(v) for k, v in sorted(clean_props.items())})
        idx = len(self.palette_tags)
        self.palette_tags.append(nbt_compound(entry_map))
        self._palette_cache.append((name, clean_props))
        self._palette_index[key] = idx
        return idx

    def set(
        self,
        x: int,
        y: int,
        z: int,
        name: str,
        props: dict[str, str] | None = None,
        block_entity_nbt: NbtTag | None = None,
        keep_existing_nbt: bool = False,
    ) -> None:
        if not self.in_bounds(x, y, z):
            raise IndexError(f"Position ({x},{y},{z}) outside structure bounds {self.size}")
        state = self.ensure_palette(name, props)
        prev = self.blocks.get((x, y, z))
        if block_entity_nbt is not None:
            be = block_entity_nbt.copy()
        elif keep_existing_nbt and prev is not None and prev.nbt is not None:
            be = prev.nbt.copy()
        else:
            be = None
        extras = prev.extra_keys if prev is not None else {}
        self.blocks[(x, y, z)] = BlockCell(pos=(x, y, z), state=state, nbt=be, extra_keys=extras)

    def remove(self, x: int, y: int, z: int) -> None:
        self.blocks.pop((x, y, z), None)

    def iter_blocks(self) -> Iterator[tuple[tuple[int, int, int], str, dict[str, str], NbtTag | None]]:
        for pos, cell in self.blocks.items():
            name, props = self._palette_cache[cell.state]
            yield pos, name, props, cell.nbt

    def to_nbt_file(self, compact_palette: bool = False) -> NbtFile:
        root_map = {k: v.copy() for k, v in self.nbt_file.root.value.items()}

        if compact_palette and not self.has_multi_palette:
            used_old = sorted({cell.state for cell in self.blocks.values()})
            remap = {old_i: new_i for new_i, old_i in enumerate(used_old)}
            pal_tags = [self.palette_tags[old_i].copy() for old_i in used_old]
            get_state = lambda old_i: remap[old_i]
        else:
            pal_tags = [t.copy() for t in self.palette_tags]
            get_state = lambda old_i: old_i

        if self.has_multi_palette:
            # Update only first palette if multi-palette; leave others untouched
            all_pals = root_map["palettes"].value[1]
            all_pals[0] = nbt_list(TAG_COMPOUND, pal_tags)
        else:
            root_map["palette"] = nbt_list(TAG_COMPOUND, pal_tags)

        # Emit blocks in deterministic (y, z, x) order? Preserve existing order for untouched cells
        block_tags: list[NbtTag] = []
        for pos, cell in self.blocks.items():
            bm: dict[str, NbtTag] = {}
            if cell.nbt is not None:
                bm["nbt"] = cell.nbt.copy()
            bm["pos"] = nbt_list(TAG_INT, [nbt_int(pos[0]), nbt_int(pos[1]), nbt_int(pos[2])])
            bm["state"] = nbt_int(get_state(cell.state))
            for ek, ev in cell.extra_keys.items():
                bm[ek] = ev.copy()
            block_tags.append(nbt_compound(bm))

        root_map["blocks"] = nbt_list(TAG_COMPOUND, block_tags)
        return NbtFile(
            root_name=self.nbt_file.root_name,
            root=nbt_compound(root_map),
            compressed=self.nbt_file.compressed,
        )

    def save(
        self,
        path: str | pathlib.Path | None = None,
        compact_palette: bool = False,
        compress: bool | None = None,
    ) -> None:
        target = pathlib.Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("No output path specified for StructureNbt.save()")
        save_nbt(target, self.to_nbt_file(compact_palette=compact_palette), compress=compress)


def load_structure(path: str | pathlib.Path) -> StructureNbt:
    p = pathlib.Path(path)
    return StructureNbt(load_nbt(p), path=p)


def save_structure(
    struct_nbt: StructureNbt,
    path: str | pathlib.Path | None = None,
    compact_palette: bool = False,
    compress: bool | None = None,
) -> None:
    struct_nbt.save(path=path, compact_palette=compact_palette, compress=compress)
