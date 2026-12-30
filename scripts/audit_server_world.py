#!/usr/bin/env python3
"""Read-only forensic audit for an OalgoCraft / NeoForge 26.4 server world.

Inspects:
  1. Dimension, player, and data directory footprints.
  2. Bloated ``.dat`` NBT files (players, scoreboard, dimension data, level.dat),
     breaking down exact uncompressed byte size per top-level and nested key.
  3. Region ``.mca`` chunks for remaining BlockState prefixes (default:
     ``immersivegeology:``) in section palettes, plus chunk-size hotspots.
  4. Entity ``.mca`` chunks for entity density hotspots and top entity IDs.
  5. ``DistantHorizons.sqlite`` size, schema stats, WAL/SHM footprint, and
     ZSTD-compressed ``FullData.Mapping`` entries matching target BlockStates.

Strictly READ-ONLY: files are opened with ``'rb'`` and SQLite databases are
opened with ``mode=ro&immutable=1`` so live worlds, ``-wal``, and ``-shm``
files are never modified.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import gzip
import heapq
import json
import os
import re
import sqlite3
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any

try:
    import lz4.block as _lz4_block
except ImportError:
    _lz4_block = None

try:
    from compression import zstd as _stdlib_zstd
except ImportError:
    _stdlib_zstd = None

try:
    import zstandard as _zstandard
except ImportError:
    _zstandard = None

DEFAULT_WORLD = (
    Path(os.environ["OALGO_WORLD_DIR"])
    if os.environ.get("OALGO_WORLD_DIR")
    else Path.home() / "Documents" / "OalgoCraft Server" / "world"
)
REGION_RE = re.compile(r"^r\.(-?\d+)\.(-?\d+)\.mca$")

# NBT tag IDs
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

_FIXED_SIZES = {
    TAG_BYTE: 1,
    TAG_SHORT: 2,
    TAG_INT: 4,
    TAG_LONG: 8,
    TAG_FLOAT: 4,
    TAG_DOUBLE: 8,
}


def decompress_lz4_block_stream(raw: bytes) -> bytes:
    """Decompress Minecraft's LZ4BlockInputStream payload (region ctype=4)."""
    if _lz4_block is None:
        raise RuntimeError(
            "lz4 package is required to decompress ctype=4 region chunks "
            "(pip install lz4)"
        )
    mv = memoryview(raw)
    out = bytearray()
    pos = 0
    total = len(mv)
    while pos < total:
        if pos + 21 > total or mv[pos : pos + 8].tobytes() != b"LZ4Block":
            raise ValueError(f"Invalid LZ4Block header at offset {pos}")
        token = mv[pos + 8]
        method = token & 0xF0
        comp_len, decomp_len, _cksum = struct.unpack_from("<III", mv, pos + 9)
        pos += 21
        if pos + comp_len > total:
            raise ValueError(f"Truncated LZ4Block at offset {pos}")
        blk = mv[pos : pos + comp_len]
        pos += comp_len
        if method == 0x10:  # uncompressed
            if comp_len != decomp_len:
                raise ValueError(f"LZ4Block uncompressed length mismatch: {comp_len} != {decomp_len}")
            out.extend(blk)
        elif method == 0x20:  # LZ4 block
            out.extend(_lz4_block.decompress(blk, uncompressed_size=decomp_len))
        else:
            raise ValueError(f"Unknown LZ4Block compression method: {method:#x}")
    return bytes(out)


def decompress_chunk(ctype: int, raw: bytes) -> bytes:
    """Decompress a single Anvil chunk payload by header compression type."""
    base = ctype & 0x7F
    if base == 1:
        return gzip.decompress(raw)
    if base == 2:
        return zlib.decompress(raw)
    if base == 3:
        return raw
    if base == 4:
        return decompress_lz4_block_stream(raw)
    raise ValueError(f"Unsupported chunk compression type: {ctype}")


def decompress_nbt_file(path: Path) -> bytes:
    """Read and decompress a gzip/zlib/uncompressed NBT .dat file (read-only)."""
    raw = path.read_bytes()
    if len(raw) >= 2 and raw[0] == 0x1F and raw[1] == 0x8B:
        return gzip.decompress(raw)
    if len(raw) >= 2 and raw[0] == 0x78 and raw[1] in (0x01, 0x5E, 0x9C, 0xDA):
        try:
            return zlib.decompress(raw)
        except zlib.error:
            pass
    return raw


def decompress_zstd(data: bytes) -> bytes:
    """Decompress a ZSTD blob using Python 3.14 stdlib or zstandard."""
    if _stdlib_zstd is not None:
        return _stdlib_zstd.decompress(data)
    if _zstandard is not None:
        return _zstandard.ZstdDecompressor().decompress(data)
    raise RuntimeError("No ZSTD decoder available (Python 3.14+ or zstandard required)")


# ---------------------------------------------------------------------------
# Fast pure-Python NBT skipping & size breakdown helpers
# ---------------------------------------------------------------------------


_NBT_DEPTH_LIMIT = 512


def _check_nbt_span(buf: memoryview, start: int, end: int) -> int:
    if end < start or end > len(buf):
        raise ValueError(f"Corrupt NBT span [{start}, {end}] for buffer length {len(buf)}")
    return end


def _skip_nbt_payload(buf: memoryview, pos: int, tag_id: int, depth: int = 0) -> int:
    if depth > _NBT_DEPTH_LIMIT:
        raise ValueError(f"NBT nesting exceeded {_NBT_DEPTH_LIMIT} at offset {pos}")
    if tag_id in _FIXED_SIZES:
        return _check_nbt_span(buf, pos, pos + _FIXED_SIZES[tag_id])
    if tag_id == TAG_STRING:
        _check_nbt_span(buf, pos, pos + 2)
        n = struct.unpack_from(">H", buf, pos)[0]
        return _check_nbt_span(buf, pos + 2, pos + 2 + n)
    if tag_id == TAG_BYTE_ARRAY:
        _check_nbt_span(buf, pos, pos + 4)
        n = struct.unpack_from(">i", buf, pos)[0]
        if n < 0:
            raise ValueError(f"Negative NBT byte array length {n} at offset {pos}")
        return _check_nbt_span(buf, pos + 4, pos + 4 + n)
    if tag_id == TAG_INT_ARRAY:
        _check_nbt_span(buf, pos, pos + 4)
        n = struct.unpack_from(">i", buf, pos)[0]
        if n < 0:
            raise ValueError(f"Negative NBT int array length {n} at offset {pos}")
        return _check_nbt_span(buf, pos + 4, pos + 4 + n * 4)
    if tag_id == TAG_LONG_ARRAY:
        _check_nbt_span(buf, pos, pos + 4)
        n = struct.unpack_from(">i", buf, pos)[0]
        if n < 0:
            raise ValueError(f"Negative NBT long array length {n} at offset {pos}")
        return _check_nbt_span(buf, pos + 4, pos + 4 + n * 8)
    if tag_id == TAG_LIST:
        _check_nbt_span(buf, pos, pos + 5)
        elem_id = buf[pos]
        count = struct.unpack_from(">i", buf, pos + 1)[0]
        pos += 5
        if count <= 0:
            return pos
        if elem_id in _FIXED_SIZES:
            return _check_nbt_span(buf, pos, pos + count * _FIXED_SIZES[elem_id])
        for _ in range(count):
            pos = _skip_nbt_payload(buf, pos, elem_id, depth + 1)
        return pos
    if tag_id == TAG_COMPOUND:
        while True:
            _check_nbt_span(buf, pos, pos + 1)
            tid = buf[pos]
            pos += 1
            if tid == TAG_END:
                return pos
            _check_nbt_span(buf, pos, pos + 2)
            name_len = struct.unpack_from(">H", buf, pos)[0]
            pos = _check_nbt_span(buf, pos + 2, pos + 2 + name_len)
            pos = _skip_nbt_payload(buf, pos, tid, depth + 1)
    raise ValueError(f"Unknown NBT tag id {tag_id} at offset {pos}")


def _read_nbt_string(buf: memoryview, pos: int) -> tuple[str, int]:
    _check_nbt_span(buf, pos, pos + 2)
    n = struct.unpack_from(">H", buf, pos)[0]
    pos += 2
    end = _check_nbt_span(buf, pos, pos + n)
    s = bytes(buf[pos:end]).decode("utf-8", errors="replace")
    return s, end


def measure_nbt_compound_keys(
    data: bytes, max_depth: int = 3, min_bytes: int = 4096
) -> tuple[str, list[dict[str, Any]]]:
    """Return root name and largest nested key paths with uncompressed byte sizes."""
    buf = memoryview(data)
    if not buf or buf[0] != TAG_COMPOUND:
        return "", []
    root_name, pos = _read_nbt_string(buf, 1)
    top_entries: list[dict[str, Any]] = []

    def walk_compound(p: int, prefix: str, depth: int) -> tuple[int, list[dict[str, Any]]]:
        items: list[dict[str, Any]] = []
        while p < len(buf):
            tid = buf[p]
            p += 1
            if tid == TAG_END:
                return p, items
            key, p = _read_nbt_string(buf, p)
            full_key = f"{prefix}.{key}" if prefix else key
            start = p
            children: list[dict[str, Any]] = []
            if tid == TAG_COMPOUND and depth < max_depth:
                p, children = walk_compound(p, full_key, depth + 1)
            else:
                p = _skip_nbt_payload(buf, p, tid)
            size = p - start
            if depth == 1 or size >= min_bytes:
                entry: dict[str, Any] = {
                    "key": full_key,
                    "tag": tid,
                    "bytes": size,
                }
                if children:
                    entry["children"] = sorted(
                        children, key=lambda x: x["bytes"], reverse=True
                    )[:8]
                items.append(entry)
        return p, items

    _end, top_entries = walk_compound(pos, "", 1)
    top_entries.sort(key=lambda x: x["bytes"], reverse=True)
    return root_name, top_entries


def extract_palette_names_matching(data: bytes, prefixes: tuple[bytes, ...]) -> list[str]:
    """Parse an Anvil chunk NBT and return BlockState palette Name values matching prefixes."""
    buf = memoryview(data)
    if not buf or buf[0] != TAG_COMPOUND:
        return []
    _root_name, pos = _read_nbt_string(buf, 1)
    hits: list[str] = []

    while pos < len(buf):
        tid = buf[pos]
        pos += 1
        if tid == TAG_END:
            break
        key, pos = _read_nbt_string(buf, pos)
        if key == "sections" and tid == TAG_LIST:
            elem_id = buf[pos]
            count = struct.unpack_from(">i", buf, pos + 1)[0]
            pos += 5
            if elem_id != TAG_COMPOUND or count <= 0:
                for _ in range(max(0, count)):
                    pos = _skip_nbt_payload(buf, pos, elem_id)
                continue
            for _ in range(count):
                while pos < len(buf):
                    stid = buf[pos]
                    pos += 1
                    if stid == TAG_END:
                        break
                    skey, pos = _read_nbt_string(buf, pos)
                    if skey == "block_states" and stid == TAG_COMPOUND:
                        while pos < len(buf):
                            btid = buf[pos]
                            pos += 1
                            if btid == TAG_END:
                                break
                            bkey, pos = _read_nbt_string(buf, pos)
                            if bkey == "palette" and btid == TAG_LIST:
                                pelem = buf[pos]
                                pcount = struct.unpack_from(">i", buf, pos + 1)[0]
                                pos += 5
                                for _ in range(max(0, pcount)):
                                    if pelem != TAG_COMPOUND:
                                        pos = _skip_nbt_payload(buf, pos, pelem)
                                        continue
                                    while pos < len(buf):
                                        ptid = buf[pos]
                                        pos += 1
                                        if ptid == TAG_END:
                                            break
                                        pkey, pos = _read_nbt_string(buf, pos)
                                        if pkey == "Name" and ptid == TAG_STRING:
                                            n = struct.unpack_from(">H", buf, pos)[0]
                                            raw_name = bytes(buf[pos + 2 : pos + 2 + n])
                                            pos += 2 + n
                                            if any(raw_name.startswith(pf) for pf in prefixes):
                                                hits.append(
                                                    raw_name.decode("utf-8", errors="replace")
                                                )
                                        else:
                                            pos = _skip_nbt_payload(buf, pos, ptid)
                            else:
                                pos = _skip_nbt_payload(buf, pos, btid)
                    else:
                        pos = _skip_nbt_payload(buf, pos, stid)
            return hits
        else:
            pos = _skip_nbt_payload(buf, pos, tid)
    return hits


def extract_entities(data: bytes) -> list[str]:
    """Parse an Anvil entities chunk NBT and return the list of entity IDs."""
    buf = memoryview(data)
    if not buf or buf[0] != TAG_COMPOUND:
        return []
    _root_name, pos = _read_nbt_string(buf, 1)
    ids: list[str] = []

    while pos < len(buf):
        tid = buf[pos]
        pos += 1
        if tid == TAG_END:
            break
        key, pos = _read_nbt_string(buf, pos)
        if key == "Entities" and tid == TAG_LIST:
            elem_id = buf[pos]
            count = struct.unpack_from(">i", buf, pos + 1)[0]
            pos += 5
            if elem_id != TAG_COMPOUND or count <= 0:
                return ids
            for _ in range(count):
                eid = "<unknown>"
                while pos < len(buf):
                    etid = buf[pos]
                    pos += 1
                    if etid == TAG_END:
                        break
                    ekey, pos = _read_nbt_string(buf, pos)
                    if ekey == "id" and etid == TAG_STRING:
                        eid, pos = _read_nbt_string(buf, pos)
                    else:
                        pos = _skip_nbt_payload(buf, pos, etid)
                ids.append(eid)
            return ids
        else:
            pos = _skip_nbt_payload(buf, pos, tid)
    return ids


def iter_mca_chunks(path: Path):
    """Yield (local_x, local_z, ctype, raw_payload) for every populated chunk in an .mca."""
    m = REGION_RE.match(path.name)
    if not m:
        return
    with path.open("rb") as f:
        hdr = f.read(4096)
        if len(hdr) < 4096:
            return
        file_size = os.fstat(f.fileno()).st_size
        for idx in range(1024):
            b0 = hdr[idx * 4]
            b1 = hdr[idx * 4 + 1]
            b2 = hdr[idx * 4 + 2]
            sectors = hdr[idx * 4 + 3]
            offset = (b0 << 16) | (b1 << 8) | b2
            if offset == 0 or sectors == 0:
                continue
            byte_off = offset * 4096
            if byte_off + 5 > file_size:
                continue
            f.seek(byte_off)
            meta = f.read(5)
            if len(meta) < 5:
                continue
            length, ctype = struct.unpack(">IB", meta)
            if length <= 1 or byte_off + 4 + length > file_size:
                continue
            raw = f.read(length - 1)
            if len(raw) != length - 1:
                continue
            lx = idx & 31
            lz = idx >> 5
            yield lx, lz, ctype, raw


# ---------------------------------------------------------------------------
# Audit sections
# ---------------------------------------------------------------------------


def _record_sample_error(samples: list[str], exc: Exception, limit: int = 3) -> None:
    if len(samples) >= limit:
        return
    msg = f"{type(exc).__name__}: {exc}"
    if msg not in samples:
        samples.append(msg)


def _discover_mca_files(world: Path, subdir: str) -> list[tuple[str, str]]:
    """Discover region or entities .mca files across MC 26.4 dimensions/ and legacy vanilla root folders."""
    found: list[tuple[str, str]] = []
    seen: set[Path] = set()
    patterns = (
        ("minecraft/overworld", f"{subdir}/r.*.*.mca"),
        ("minecraft/the_nether", f"DIM-1/{subdir}/r.*.*.mca"),
        ("minecraft/the_end", f"DIM1/{subdir}/r.*.*.mca"),
    )
    for dim, pat in patterns:
        for mca in sorted(world.glob(pat)):
            resolved = mca.resolve()
            if resolved not in seen:
                seen.add(resolved)
                found.append((dim, str(mca)))
    dims_root = world / "dimensions"
    if dims_root.is_dir():
        for mca in sorted(dims_root.glob(f"*/*/{subdir}/r.*.*.mca")):
            resolved = mca.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            rel = mca.relative_to(dims_root)
            dim = f"{rel.parts[0]}/{rel.parts[1]}"
            found.append((dim, str(mca)))
    return found


def audit_layout(world: Path, top_n: int) -> dict[str, Any]:
    """Summarize directory, dimension, and largest-file sizes using os.scandir and bounded heap."""
    top_dirs: dict[str, dict[str, int]] = {}
    dim_sizes: dict[str, dict[str, int]] = {}
    largest_heap: list[tuple[int, str]] = []
    world_str = str(world)

    def _walk(cur_dir: str, rel_parts: tuple[str, ...]) -> None:
        try:
            with os.scandir(cur_dir) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            _walk(entry.path, rel_parts + (entry.name,))
                        elif entry.is_file(follow_symlinks=False):
                            sz = entry.stat(follow_symlinks=False).st_size
                            top_name = rel_parts[0] if rel_parts else "."
                            rel_path = "/".join(rel_parts + (entry.name,))
                            td = top_dirs.setdefault(top_name, {"files": 0, "bytes": 0})
                            td["files"] += 1
                            td["bytes"] += sz
                            if len(rel_parts) >= 3 and rel_parts[0] == "dimensions":
                                dk = f"{rel_parts[1]}/{rel_parts[2]}"
                                ds = dim_sizes.setdefault(dk, {"files": 0, "bytes": 0})
                                ds["files"] += 1
                                ds["bytes"] += sz
                            if top_n > 0:
                                item = (sz, rel_path)
                                if len(largest_heap) < top_n:
                                    heapq.heappush(largest_heap, item)
                                elif item > largest_heap[0]:
                                    heapq.heapreplace(largest_heap, item)
                    except OSError:
                        continue
        except OSError:
            return

    _walk(world_str, ())
    largest = sorted(largest_heap, reverse=True)
    return {
        "top_dirs": [
            {"dir": k, "files": v["files"], "mb": round(v["bytes"] / 1048576, 2)}
            for k, v in sorted(top_dirs.items(), key=lambda kv: kv[1]["bytes"], reverse=True)
        ],
        "dimensions": [
            {"dim": k, "files": v["files"], "mb": round(v["bytes"] / 1048576, 2)}
            for k, v in sorted(dim_sizes.items(), key=lambda kv: kv[1]["bytes"], reverse=True)
            if v["bytes"] >= 102400 or k in ("minecraft/overworld", "minecraft/the_nether", "minecraft/the_end")
        ],
        "dimension_count": len(dim_sizes),
        "largest_files": [
            {"path": p, "mb": round(s / 1048576, 2)} for s, p in largest
        ],
    }


def audit_dat_files(
    world: Path, min_kb: float, prefixes: tuple[bytes, ...], top_n: int
) -> dict[str, Any]:
    """Audit bloated .dat files and break down largest NBT keys."""
    min_bytes = int(min_kb * 1024)
    targets: list[tuple[int, Path]] = []
    for p in world.rglob("*.dat"):
        if p.is_file():
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            if sz >= min_bytes:
                targets.append((sz, p))

    targets.sort(key=lambda item: item[0], reverse=True)
    prefix_pairs = tuple((pf, pf.decode("utf-8", errors="replace")) for pf in prefixes)
    results: list[dict[str, Any]] = []
    prefix_hits: list[dict[str, Any]] = []

    for comp_sz, fp in targets[: max(top_n, 40)]:
        rel = str(fp.relative_to(world)).replace("\\", "/")
        entry: dict[str, Any] = {
            "path": rel,
            "compressed_kb": round(comp_sz / 1024, 2),
        }
        try:
            uncomp = decompress_nbt_file(fp)
            entry["uncompressed_kb"] = round(len(uncomp) / 1024, 2)
            hits = [label for pf, label in prefix_pairs if pf in uncomp]
            if hits:
                prefix_hits.append({"path": rel, "prefixes": hits})
            root_name, top_keys = measure_nbt_compound_keys(uncomp, max_depth=3, min_bytes=16384)
            entry["root"] = root_name
            entry["top_keys"] = [
                {
                    "key": k["key"],
                    "kb": round(k["bytes"] / 1024, 2),
                    "children": [
                        {"key": c["key"], "kb": round(c["bytes"] / 1024, 2)}
                        for c in k.get("children", [])[:5]
                    ],
                }
                for k in top_keys[:8]
            ]
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
        results.append(entry)

    return {
        "threshold_kb": min_kb,
        "count_above_threshold": len(targets),
        "files": results[:top_n],
        "prefix_hits": prefix_hits,
    }


def _scan_one_region(args: tuple[str, str, tuple[bytes, ...], int]) -> dict[str, Any]:
    dim, path_str, prefixes, top_n = args
    path = Path(path_str)
    m = REGION_RE.match(path.name)
    rx, rz = int(m.group(1)), int(m.group(2))
    chunks_scanned = 0
    errors = 0
    sample_errors: list[str] = []
    matching_total = 0
    min_x = max_x = min_z = max_z = None
    region_hits = 0
    matched_heap: list[tuple[int, int, int, int, dict[str, Any]]] = []
    block_counts: collections.Counter[str] = collections.Counter()
    non_palette_chunks = 0
    largest_chunks: list[tuple[int, int, int, int, str, str]] = []
    comp_types: collections.Counter[int] = collections.Counter()

    for lx, lz, ctype, raw in iter_mca_chunks(path):
        chunks_scanned += 1
        comp_types[ctype] += 1
        try:
            data = decompress_chunk(ctype, raw)
        except Exception as exc:
            errors += 1
            _record_sample_error(sample_errors, exc)
            continue
        cx, cz = rx * 32 + lx, rz * 32 + lz
        if len(data) >= 131072:
            largest_chunks.append((len(data), len(raw), cx, cz, dim, path.name))
        if any(pf in data for pf in prefixes):
            try:
                names = extract_palette_names_matching(data, prefixes)
            except Exception as exc:
                errors += 1
                _record_sample_error(sample_errors, exc)
                names = []
            if names:
                uniq = sorted(set(names))
                for n in uniq:
                    block_counts[n] += 1
                matching_total += 1
                region_hits += 1
                min_x = cx if min_x is None else min(min_x, cx)
                max_x = cx if max_x is None else max(max_x, cx)
                min_z = cz if min_z is None else min(min_z, cz)
                max_z = cz if max_z is None else max(max_z, cz)
                if top_n > 0:
                    rec = {
                        "dim": dim,
                        "region": path.name,
                        "x": cx,
                        "z": cz,
                        "block_state_entries": len(names),
                        "unique_states": len(uniq),
                        "sample": uniq[:5],
                    }
                    entry_key = (len(uniq), len(names), -cx, -cz, rec)
                    if len(matched_heap) < top_n:
                        heapq.heappush(matched_heap, entry_key)
                    elif entry_key[:4] > matched_heap[0][:4]:
                        heapq.heapreplace(matched_heap, entry_key)
            else:
                non_palette_chunks += 1

    largest_chunks.sort(reverse=True)
    return {
        "dim": dim,
        "region": path.name,
        "region_hits": region_hits,
        "chunks_scanned": chunks_scanned,
        "errors": errors,
        "sample_errors": sample_errors,
        "matching_total": matching_total,
        "bbox": (min_x, max_x, min_z, max_z) if min_x is not None else None,
        "matched_chunks": [item[4] for item in matched_heap],
        "block_counts": block_counts,
        "non_palette_chunks": non_palette_chunks,
        "largest_chunks": largest_chunks[:10],
        "comp_types": comp_types,
    }


def audit_regions(
    world: Path, prefixes: tuple[bytes, ...], top_n: int, workers: int
) -> dict[str, Any]:
    """Scan all region/*.mca files for matching BlockState palettes and oversized chunks."""
    tasks = [(dim, path_str, prefixes, top_n) for dim, path_str in _discover_mca_files(world, "region")]

    chunks_scanned = 0
    errors = 0
    sample_errors: list[str] = []
    matching_total = 0
    min_x = max_x = min_z = max_z = None
    non_palette_chunks = 0
    matched_chunks: list[dict[str, Any]] = []
    by_region: collections.Counter[tuple[str, str]] = collections.Counter()
    block_counts: collections.Counter[str] = collections.Counter()
    largest_chunks: list[tuple[int, int, int, int, str, str]] = []
    comp_types: collections.Counter[int] = collections.Counter()

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for res in ex.map(_scan_one_region, tasks):
            chunks_scanned += res["chunks_scanned"]
            errors += res["errors"]
            for se in res["sample_errors"]:
                if se not in sample_errors and len(sample_errors) < 3:
                    sample_errors.append(se)
            matching_total += res["matching_total"]
            if res["region_hits"]:
                by_region[(res["dim"], res["region"])] += res["region_hits"]
            if res["bbox"] is not None:
                rx0, rx1, rz0, rz1 = res["bbox"]
                min_x = rx0 if min_x is None else min(min_x, rx0)
                max_x = rx1 if max_x is None else max(max_x, rx1)
                min_z = rz0 if min_z is None else min(min_z, rz0)
                max_z = rz1 if max_z is None else max(max_z, rz1)
            non_palette_chunks += res["non_palette_chunks"]
            matched_chunks.extend(res["matched_chunks"])
            block_counts.update(res["block_counts"])
            largest_chunks.extend(res["largest_chunks"])
            comp_types.update(res["comp_types"])

    matched_chunks.sort(key=lambda c: (-c["unique_states"], -c["block_state_entries"], c["x"], c["z"]))
    largest_chunks.sort(reverse=True)
    bbox = (
        {"min_x": min_x, "max_x": max_x, "min_z": min_z, "max_z": max_z}
        if min_x is not None
        else None
    )

    return {
        "regions_scanned": len(tasks),
        "chunks_scanned": chunks_scanned,
        "decode_errors": errors,
        "sample_errors": sample_errors,
        "compression_types": dict(comp_types),
        "matching_chunks_total": matching_total,
        "non_palette_string_hits": non_palette_chunks,
        "unique_blockstates_total": len(block_counts),
        "matching_chunk_bbox": bbox,
        "top_regions": [
            {"dim": d, "region": r, "matching_chunks": cnt}
            for (d, r), cnt in by_region.most_common(top_n)
        ],
        "top_blockstates": [
            {"state": s, "chunks": c} for s, c in block_counts.most_common(top_n)
        ],
        "top_matching_chunks": matched_chunks[:top_n],
        "largest_chunks": [
            {
                "dim": dim,
                "region": reg,
                "x": cx,
                "z": cz,
                "uncompressed_kb": round(usz / 1024, 1),
                "compressed_kb": round(csz / 1024, 1),
            }
            for usz, csz, cx, cz, dim, reg in largest_chunks[:top_n]
        ],
    }


def _scan_one_entity_region(args: tuple[str, str]) -> dict[str, Any]:
    dim, path_str = args
    path = Path(path_str)
    m = REGION_RE.match(path.name)
    rx, rz = int(m.group(1)), int(m.group(2))
    chunks = 0
    total_entities = 0
    errors = 0
    sample_errors: list[str] = []
    entity_counts: collections.Counter[str] = collections.Counter()
    hotspots: list[tuple[int, int, int, str, str, list[tuple[str, int]]]] = []

    for lx, lz, ctype, raw in iter_mca_chunks(path):
        chunks += 1
        try:
            data = decompress_chunk(ctype, raw)
            ids = extract_entities(data)
        except Exception as exc:
            errors += 1
            _record_sample_error(sample_errors, exc)
            continue
        if not ids:
            continue
        cnt = len(ids)
        total_entities += cnt
        local_counts = collections.Counter(ids)
        entity_counts.update(local_counts)
        if cnt >= 25:
            hotspots.append(
                (cnt, rx * 32 + lx, rz * 32 + lz, dim, path.name, local_counts.most_common(5))
            )

    hotspots.sort(reverse=True)
    return {
        "chunks": chunks,
        "total_entities": total_entities,
        "errors": errors,
        "sample_errors": sample_errors,
        "entity_counts": entity_counts,
        "hotspots": hotspots[:15],
    }


def audit_entities(world: Path, top_n: int, workers: int) -> dict[str, Any]:
    """Scan all entities/*.mca files for entity density hotspots."""
    tasks = _discover_mca_files(world, "entities")

    chunks = 0
    total_entities = 0
    errors = 0
    sample_errors: list[str] = []
    entity_counts: collections.Counter[str] = collections.Counter()
    hotspots: list[tuple[int, int, int, str, str, list[tuple[str, int]]]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for res in ex.map(_scan_one_entity_region, tasks):
            chunks += res["chunks"]
            total_entities += res["total_entities"]
            errors += res["errors"]
            for se in res["sample_errors"]:
                if se not in sample_errors and len(sample_errors) < 3:
                    sample_errors.append(se)
            entity_counts.update(res["entity_counts"])
            hotspots.extend(res["hotspots"])

    hotspots.sort(reverse=True)
    return {
        "entity_regions_scanned": len(tasks),
        "entity_chunks_scanned": chunks,
        "decode_errors": errors,
        "sample_errors": sample_errors,
        "total_entities": total_entities,
        "unique_entity_types": len(entity_counts),
        "top_entity_types": [
            {"id": k, "count": v} for k, v in entity_counts.most_common(top_n)
        ],
        "top_chunks": [
            {
                "dim": dim,
                "region": reg,
                "x": cx,
                "z": cz,
                "block_x": cx * 16,
                "block_z": cz * 16,
                "count": cnt,
                "top_ids": {k: v for k, v in top_ids},
            }
            for cnt, cx, cz, dim, reg, top_ids in hotspots[:top_n]
        ],
    }


def _extract_dh_mapping_strings(blob: bytes, prefixes: tuple[bytes, ...]) -> list[str]:
    hits: list[str] = []
    for pf in prefixes:
        start = 0
        while True:
            idx = blob.find(pf, start)
            if idx < 0:
                break
            end = idx + len(pf)
            while end < len(blob):
                b = blob[end]
                if 32 <= b < 127 and b not in (0x5B, 0x5D, 0x20, 0x00):
                    end += 1
                else:
                    break
            token = blob[idx:end].decode("ascii", errors="ignore")
            # Strip trailing DH separator tokens if attached (e.g. _STATE_)
            token = token.split("_STATE_")[0].split(";")[0]
            if token:
                hits.append(token)
            start = end
    return hits


def audit_distant_horizons(
    world: Path, prefixes: tuple[bytes, ...], top_n: int
) -> list[dict[str, Any]]:
    """Audit DistantHorizons.sqlite databases across all dimensions (read-only)."""
    out: list[dict[str, Any]] = []
    dbs = sorted(world.rglob("DistantHorizons.sqlite"))
    for db in dbs:
        rel = str(db.relative_to(world)).replace("\\", "/")
        wal = Path(str(db) + "-wal")
        shm = Path(str(db) + "-shm")
        rec: dict[str, Any] = {
            "path": rel,
            "db_mb": round(db.stat().st_size / 1048576, 2),
            "wal_mb": round(wal.stat().st_size / 1048576, 2) if wal.exists() else 0.0,
            "shm_kb": round(shm.stat().st_size / 1024, 1) if shm.exists() else 0.0,
            "note": "opened with mode=ro&immutable=1 (ignores uncheckpointed -wal)",
        }
        uri = f"{db.resolve().as_uri()}?mode=ro&immutable=1"
        try:
            con = sqlite3.connect(uri, uri=True)
        except sqlite3.Error as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"
            out.append(rec)
            continue
        try:
            page_size = con.execute("PRAGMA page_size").fetchone()[0]
            page_count = con.execute("PRAGMA page_count").fetchone()[0]
            freelist = con.execute("PRAGMA freelist_count").fetchone()[0]
            rec["page_size"] = page_size
            rec["page_count"] = page_count
            rec["freelist_count"] = freelist
            rec["freelist_mb"] = round(freelist * page_size / 1048576, 2)

            tables = [
                r[0]
                for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            ]
            row_counts: dict[str, int] = {}
            for t in tables:
                if t == "sqlite_sequence":
                    continue
                row_counts[t] = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            rec["row_counts"] = row_counts

            if "FullData" in tables and row_counts.get("FullData", 0) > 0:
                sizes = con.execute(
                    """
                    SELECT
                      ROUND(SUM(COALESCE(length(Data),0))/1048576.0, 2),
                      ROUND(SUM(COALESCE(length(Mapping),0))/1048576.0, 2),
                      ROUND(SUM(COALESCE(length(NorthAdjData),0)+COALESCE(length(SouthAdjData),0)
                               +COALESCE(length(EastAdjData),0)+COALESCE(length(WestAdjData),0))/1048576.0, 2)
                    FROM FullData
                    """
                ).fetchone()
                rec["fulldata_mb"] = {
                    "data": sizes[0],
                    "mapping": sizes[1],
                    "adj_data": sizes[2],
                }
                rec["detail_levels"] = {
                    str(dl): cnt
                    for dl, cnt in con.execute(
                        "SELECT DetailLevel, COUNT(*) FROM FullData GROUP BY DetailLevel ORDER BY DetailLevel"
                    ).fetchall()
                }
                rec["compression_modes"] = {
                    str(cm): cnt
                    for cm, cnt in con.execute(
                        "SELECT CompressionMode, COUNT(*) FROM FullData GROUP BY CompressionMode"
                    ).fetchall()
                }

                # Scan ZSTD Mapping blobs for target prefixes with bounded top-N heap
                can_zstd = _stdlib_zstd is not None or _zstandard is not None
                rec["zstd_available"] = can_zstd
                if can_zstd:
                    hit_heap: list[tuple[int, int, int, int, dict[str, Any]]] = []
                    state_counts: collections.Counter[str] = collections.Counter()
                    detail_hits: collections.Counter[int] = collections.Counter()
                    decode_errs = 0
                    sample_errs: list[str] = []
                    cur = con.execute(
                        "SELECT DetailLevel, PosX, PosZ, Mapping FROM FullData WHERE Mapping IS NOT NULL"
                    )
                    for dl, px, pz, mapping in cur:
                        try:
                            dec = decompress_zstd(mapping)
                        except Exception as exc:
                            decode_errs += 1
                            _record_sample_error(sample_errs, exc)
                            continue
                        if any(pf in dec for pf in prefixes):
                            hits = _extract_dh_mapping_strings(dec, prefixes)
                            uniq = sorted(set(hits))
                            detail_hits[dl] += 1
                            for u in uniq:
                                state_counts[u] += 1
                            if top_n > 0:
                                sec = {
                                    "detail": dl,
                                    "pos_x": px,
                                    "pos_z": pz,
                                    "unique_states": len(uniq),
                                    "sample": uniq[:5],
                                }
                                entry_key = (len(uniq), -dl, -px, -pz, sec)
                                if len(hit_heap) < top_n:
                                    heapq.heappush(hit_heap, entry_key)
                                elif entry_key[:4] > hit_heap[0][:4]:
                                    heapq.heapreplace(hit_heap, entry_key)
                    hit_sections = sorted(
                        (item[4] for item in hit_heap),
                        key=lambda s: (-s["unique_states"], s["detail"], s["pos_x"], s["pos_z"]),
                    )
                    rec["mapping_decode_errors"] = decode_errs
                    rec["sample_errors"] = sample_errs
                    rec["matching_sections_total"] = sum(detail_hits.values())
                    rec["matching_sections_by_detail"] = {
                        str(k): v for k, v in sorted(detail_hits.items())
                    }
                    rec["unique_matching_states"] = len(state_counts)
                    rec["top_matching_states"] = [
                        {"state": s, "sections": c} for s, c in state_counts.most_common(top_n)
                    ]
                    rec["top_matching_sections"] = hit_sections
        except sqlite3.Error as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            con.close()
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# CLI & human-readable output
# ---------------------------------------------------------------------------


def print_report(report: dict[str, Any]) -> None:
    print("=== OalgoCraft Server World Read-Only Forensic Audit ===")
    print(f"World: {report['world']}")
    print(f"Target prefixes: {', '.join(report['prefixes'])}")
    print(f"Elapsed: {report['elapsed_s']:.2f}s")

    lay = report["layout"]
    print(f"\n[1] LAYOUT ({lay['dimension_count']} dimensions)")
    for d in lay["top_dirs"]:
        if d["mb"] >= 0.01:
            print(f"  dir {d['dir']:<20} {d['files']:>5} files  {d['mb']:>8.2f} MB")
    print("  Largest files:")
    for f in lay["largest_files"][:10]:
        print(f"    {f['mb']:>8.2f} MB  {f['path']}")

    dat = report["dat_files"]
    print(f"\n[2] BLOATED .DAT FILES (>= {dat['threshold_kb']} KB: {dat['count_above_threshold']} files)")
    for f in dat["files"]:
        extra = ""
        if "uncompressed_kb" in f:
            extra = f" (uncomp {f['uncompressed_kb']:.1f} KB)"
        print(f"  {f['compressed_kb']:>8.2f} KB{extra}  {f['path']}")
        if "error" in f:
            print(f"      ERROR: {f['error']}")
            continue
        for k in f.get("top_keys", [])[:4]:
            print(f"      - {k['key']}: {k['kb']:.1f} KB")
            for c in k.get("children", [])[:3]:
                print(f"          * {c['key']}: {c['kb']:.1f} KB")
    if dat["prefix_hits"]:
        print(f"  .dat files containing target prefix: {len(dat['prefix_hits'])}")
        for h in dat["prefix_hits"][:10]:
            print(f"    {h['path']}: {h['prefixes']}")

    if "regions" in report:
        reg = report["regions"]
        print(
            f"\n[3] REGION .MCA SCAN ({reg['regions_scanned']} regions, "
            f"{reg['chunks_scanned']} chunks, ctypes={reg['compression_types']}, "
            f"errors={reg['decode_errors']})"
        )
        print(
            f"  Chunks with matching BlockState palette: {reg['matching_chunks_total']} "
            f"(unique states: {reg['unique_blockstates_total']}, "
            f"non-palette string hits: {reg['non_palette_string_hits']})"
        )
        if reg["matching_chunk_bbox"]:
            bb = reg["matching_chunk_bbox"]
            print(
                f"  Matching chunk bbox: X=[{bb['min_x']}, {bb['max_x']}], "
                f"Z=[{bb['min_z']}, {bb['max_z']}]"
            )
        if reg["top_regions"]:
            print("  Top regions with matches:")
            for r in reg["top_regions"][:10]:
                print(f"    {r['dim']} {r['region']}: {r['matching_chunks']} chunks")
        if reg["top_blockstates"]:
            print("  Top matching BlockStates (by chunk count):")
            for bs in reg["top_blockstates"][:10]:
                print(f"    {bs['chunks']:>6}  {bs['state']}")
        if reg["top_matching_chunks"]:
            print("  Sample highest-diversity matching chunks:")
            for c in reg["top_matching_chunks"][:10]:
                print(
                    f"    {c['dim']} chunk({c['x']},{c['z']}) [{c['region']}] "
                    f"unique={c['unique_states']} sample={c['sample'][:2]}"
                )
        if reg["largest_chunks"]:
            print("  Largest uncompressed chunks:")
            for c in reg["largest_chunks"][:10]:
                print(
                    f"    {c['uncompressed_kb']:>7.1f} KB (comp {c['compressed_kb']:>5.1f} KB)  "
                    f"{c['dim']} chunk({c['x']},{c['z']}) [{c['region']}]"
                )

    ent = report["entities"]
    print(
        f"\n[4] ENTITY .MCA DENSITY ({ent['entity_regions_scanned']} regions, "
        f"{ent['entity_chunks_scanned']} chunks, total_entities={ent['total_entities']}, "
        f"types={ent['unique_entity_types']}, errors={ent['decode_errors']})"
    )
    print("  Top entity types:")
    for t in ent["top_entity_types"][:15]:
        print(f"    {t['count']:>6}  {t['id']}")
    print("  Top entity-dense chunks:")
    for c in ent["top_chunks"][:15]:
        print(
            f"    {c['count']:>5}  {c['dim']} chunk({c['x']},{c['z']}) "
            f"[block {c['block_x']},{c['block_z']}] {c['top_ids']}"
        )

    if "distant_horizons" in report:
        print(f"\n[5] DISTANT HORIZONS SQLITE ({len(report['distant_horizons'])} DB(s))")
        for dh in report["distant_horizons"]:
            print(
                f"  {dh['path']}: DB={dh['db_mb']} MB, WAL={dh['wal_mb']} MB, "
                f"SHM={dh['shm_kb']} KB, freelist={dh['freelist_mb']} MB"
            )
            print(f"    rows={dh.get('row_counts')}")
            if "fulldata_mb" in dh:
                print(
                    f"    FullData MB={dh['fulldata_mb']}, "
                    f"detail_levels={dh['detail_levels']}, comp={dh['compression_modes']}"
                )
            if "matching_sections_total" in dh:
                print(
                    f"    Matching sections: {dh['matching_sections_total']} "
                    f"by_detail={dh['matching_sections_by_detail']} "
                    f"unique_states={dh['unique_matching_states']} "
                    f"decode_errs={dh['mapping_decode_errors']}"
                )
                for s in dh["top_matching_states"][:10]:
                    print(f"      {s['sections']:>6}  {s['state']}")
                for sec in dh["top_matching_sections"][:10]:
                    print(
                        f"      d={sec['detail']} pos=({sec['pos_x']},{sec['pos_z']}) "
                        f"unique={sec['unique_states']} sample={sec['sample'][:2]}"
                    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--world", type=Path, default=DEFAULT_WORLD)
    parser.add_argument(
        "--block-prefix",
        default="immersivegeology:",
        help="Comma-separated BlockState ID prefix(es) to search (default: immersivegeology:)",
    )
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--min-dat-kb", type=float, default=10.0)
    parser.add_argument("--workers", type=int, default=max(2, min(8, os.cpu_count() or 4)))
    parser.add_argument("--skip-regions", action="store_true")
    parser.add_argument("--skip-dh", action="store_true")
    parser.add_argument("--json", type=Path, default=None, help="Write JSON report to path")
    args = parser.parse_args(argv)

    world: Path = args.world
    if not world.is_dir():
        print(f"ERROR: world directory does not exist: {world}", file=sys.stderr)
        return 2

    prefixes_str = [p.strip() for p in args.block_prefix.split(",") if p.strip()]
    if not prefixes_str:
        parser.error("--block-prefix must contain at least one non-empty prefix")
    args.workers = max(1, args.workers)
    prefixes = tuple(p.encode("utf-8") for p in prefixes_str)

    t0 = time.monotonic()
    report: dict[str, Any] = {
        "world": str(world),
        "prefixes": prefixes_str,
        "layout": audit_layout(world, args.top),
        "dat_files": audit_dat_files(world, args.min_dat_kb, prefixes, args.top),
        "entities": audit_entities(world, args.top, args.workers),
    }
    if not args.skip_regions:
        report["regions"] = audit_regions(world, prefixes, args.top, args.workers)
    if not args.skip_dh:
        report["distant_horizons"] = audit_distant_horizons(world, prefixes, args.top)
    report["elapsed_s"] = round(time.monotonic() - t0, 2)

    print_report(report)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nJSON report written to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
