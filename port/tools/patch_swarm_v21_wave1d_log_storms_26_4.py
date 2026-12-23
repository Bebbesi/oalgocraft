#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 Wave 1D Log-Storm Root-Cause Patcher (JSON + lossless NBT).

Eliminates major client & server WARN/ERROR storms across 7 unlocked staged JARs
(`merged-suites-v4` & `missing-mods-staged`, zero modlist edits), preserving all prior patches:

1. `142x` `ModifiableBiomeInfo` (`Cannot modify spawn settings of biome ... OverrideModifier[]`):
   - `merged-suites-v4/Worldgen-Suite-26.4.jar` (133 biome JSONs: 95 terralith + 38 minecraft)
   - `missing-mods-staged/the_bumblezone-26.4.jar` (9 biome JSONs)
   - Wraps bare `"minecraft:gameplay/natural_mob_spawns": { ... }` attribute values into MC 26.4's
     required `{"argument": { ... }, "modifier": "overlay"}` format (matching vanilla `plains.json`),
     silencing all 142/142 WARNs and restoring modded mob spawns in all 142 biomes.

2. `27x` `StructureTemplate` serialization errors & legacy Forge entity attributes in `.nbt` structures:
   - Upgrades legacy BlockState NBT (`"Name"` -> `"id"`, `"Properties"` -> `"properties"`) inside
     `Mimic`, `Candle`, and `SkullState` block-entity compounds (`supplementaries:timber_frame`,
     `amendments:skull_candle`) and renames legacy `"forge:step_height_addition"` ->
     `"minecraft:step_height"` and `"forge:entity_gravity"` -> `"minecraft:gravity"` across 6 JARs:
     - `merged-suites-v4/Worldgen-Suite-26.4.jar`
     - `merged-suites-v4/Aether-Suite-26.4.jar`
     - `missing-mods-staged/arphex-26.4.jar`
     - `missing-mods-staged/eidolon_repraised-26.4.jar`
     - `missing-mods-staged/hexerei-26.4.jar`
     - `missing-mods-staged/macabre-26.4.jar`

Strict precondition guards exit with code 2 on unexpected JSON/NBT or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), gzip mtime=0, sorted entries, and ZIP_STORED
preserved on all nested `META-INF/jarjar/*.jar` entries.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import pathlib
import shutil
import struct
import sys
import tempfile
import zipfile
from typing import Any

ZIP_DT = (1980, 1, 1, 0, 0, 0)

LEGACY_ATTR_MAP = {
    "forge:step_height_addition": "minecraft:step_height",
    "forge:step_height": "minecraft:step_height",
    "forge:entity_gravity": "minecraft:gravity",
    "neoforge:entity_gravity": "minecraft:gravity",
    "forge:swim_speed": "neoforge:swim_speed",
}

# target_key -> (rel_jar_path, flags)
# flags: "biomes", "nbt"
JAR_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "worldgen": ("merged-suites-v4/Worldgen-Suite-26.4.jar", ("biomes", "nbt")),
    "bumblezone": ("missing-mods-staged/the_bumblezone-26.4.jar", ("biomes",)),
    "aether": ("merged-suites-v4/Aether-Suite-26.4.jar", ("nbt",)),
    "arphex": ("missing-mods-staged/arphex-26.4.jar", ("nbt",)),
    "eidolon": ("missing-mods-staged/eidolon_repraised-26.4.jar", ("nbt",)),
    "hexerei": ("missing-mods-staged/hexerei-26.4.jar", ("nbt",)),
    "macabre": ("missing-mods-staged/macabre-26.4.jar", ("nbt",)),
}


# --- Exact, Lossless Binary NBT Reader / Writer (all 12 tag types) ---

class NbtTag:
    __slots__ = ("tid", "val")

    def __init__(self, tid: int, val: Any) -> None:
        self.tid = tid
        self.val = val


def read_nbt(buf: bytes) -> tuple[str, NbtTag]:
    pos = 0
    mv = memoryview(buf)

    def r_u8() -> int:
        nonlocal pos
        v = buf[pos]
        pos += 1
        return v

    def r_u16() -> int:
        nonlocal pos
        v = struct.unpack_from(">H", mv, pos)[0]
        pos += 2
        return v

    def r_i32() -> int:
        nonlocal pos
        v = struct.unpack_from(">i", mv, pos)[0]
        pos += 4
        return v

    def r_str() -> bytes:
        nonlocal pos
        n = r_u16()
        b = buf[pos : pos + n]
        pos += n
        return b

    def r_payload(tid: int) -> NbtTag:
        nonlocal pos
        if tid == 1:
            v = buf[pos : pos + 1]
            pos += 1
            return NbtTag(1, v)
        if tid == 2:
            v = buf[pos : pos + 2]
            pos += 2
            return NbtTag(2, v)
        if tid == 3:
            v = buf[pos : pos + 4]
            pos += 4
            return NbtTag(3, v)
        if tid == 4:
            v = buf[pos : pos + 8]
            pos += 8
            return NbtTag(4, v)
        if tid == 5:
            v = buf[pos : pos + 4]
            pos += 4
            return NbtTag(5, v)
        if tid == 6:
            v = buf[pos : pos + 8]
            pos += 8
            return NbtTag(6, v)
        if tid == 7:
            n = r_i32()
            v = buf[pos : pos + n]
            pos += n
            return NbtTag(7, v)
        if tid == 8:
            return NbtTag(8, r_str())
        if tid == 9:
            et = r_u8()
            n = r_i32()
            items = [r_payload(et) for _ in range(n)]
            return NbtTag(9, (et, items))
        if tid == 10:
            entries: list[tuple[bytes, NbtTag]] = []
            while True:
                t = r_u8()
                if t == 0:
                    break
                k = r_str()
                entries.append((k, r_payload(t)))
            return NbtTag(10, entries)
        if tid == 11:
            n = r_i32()
            v = buf[pos : pos + 4 * n]
            pos += 4 * n
            return NbtTag(11, v)
        if tid == 12:
            n = r_i32()
            v = buf[pos : pos + 8 * n]
            pos += 8 * n
            return NbtTag(12, v)
        raise ValueError(f"Unsupported NBT tag type: {tid}")

    root_tid = r_u8()
    if root_tid != 10:
        raise ValueError(f"Expected root TAG_Compound (10), got {root_tid}")
    root_name = r_str()
    root_val = r_payload(10)
    if pos != len(buf):
        raise ValueError(f"Trailing bytes in NBT: {len(buf) - pos}")
    return root_name.decode("utf-8"), root_val


def write_nbt(root_name: str, root_tag: NbtTag) -> bytes:
    out = bytearray()

    def w_str(b: bytes) -> None:
        out.extend(struct.pack(">H", len(b)))
        out.extend(b)

    def w_payload(tag: NbtTag) -> None:
        tid = tag.tid
        val = tag.val
        if tid in (1, 2, 3, 4, 5, 6):
            out.extend(val)
        elif tid == 7:
            out.extend(struct.pack(">i", len(val)))
            out.extend(val)
        elif tid == 8:
            w_str(val)
        elif tid == 9:
            et, items = val
            out.append(et)
            out.extend(struct.pack(">i", len(items)))
            for it in items:
                w_payload(it)
        elif tid == 10:
            for k, v in val:
                out.append(v.tid)
                w_str(k)
                w_payload(v)
            out.append(0)
        elif tid == 11:
            out.extend(struct.pack(">i", len(val) // 4))
            out.extend(val)
        elif tid == 12:
            out.extend(struct.pack(">i", len(val) // 8))
            out.extend(val)
        else:
            raise ValueError(f"Unsupported NBT tag type: {tid}")

    out.append(10)
    w_str(root_name.encode("utf-8"))
    w_payload(root_tag)
    return bytes(out)


def upgrade_blockstate_compound(tag: NbtTag) -> bool:
    if tag.tid != 10:
        return False
    entries: list[tuple[bytes, NbtTag]] = tag.val
    keys = {k for k, _ in entries}
    if b"Name" not in keys or b"id" in keys:
        return False
    changed = False
    new_entries: list[tuple[bytes, NbtTag]] = []
    for k, v in entries:
        if k == b"Name" and v.tid == 8:
            new_entries.append((b"id", v))
            changed = True
        elif k == b"Properties" and v.tid == 10 and b"properties" not in keys:
            new_entries.append((b"properties", v))
            changed = True
        else:
            new_entries.append((k, v))
    if changed:
        tag.val = new_entries
    return changed


def upgrade_structure_nbt(root: NbtTag) -> bool:
    changed = False

    def walk(tag: NbtTag) -> None:
        nonlocal changed
        if tag.tid == 10:
            entries: list[tuple[bytes, NbtTag]] = tag.val
            for k, v in entries:
                if k in (b"Mimic", b"Candle", b"SkullState") and v.tid == 10:
                    if upgrade_blockstate_compound(v):
                        changed = True
                elif k in (b"Attributes", b"attributes") and v.tid == 9 and v.val[0] == 10:
                    for attr_tag in v.val[1]:
                        if attr_tag.tid != 10:
                            continue
                        a_entries = attr_tag.val
                        for a_idx, (ak, av) in enumerate(a_entries):
                            if ak in (b"Name", b"id") and av.tid == 8:
                                s = av.val.decode("utf-8", errors="replace")
                                repl = LEGACY_ATTR_MAP.get(s)
                                if repl is not None:
                                    a_entries[a_idx] = (ak, NbtTag(8, repl.encode("utf-8")))
                                    changed = True
                walk(v)
        elif tag.tid == 9:
            for it in tag.val[1]:
                walk(it)

    walk(root)
    return changed


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_target_key(jar_path: pathlib.Path) -> str | None:
    fname = jar_path.name
    for key, (rel_path, _) in JAR_SPECS.items():
        if pathlib.Path(rel_path).name == fname:
            return key
    return None


def process_biomes(zin: zipfile.ZipFile, key: str, check_only: bool) -> tuple[int, dict[str, bytes]]:
    biome_files = [n for n in zin.namelist() if "/worldgen/biome/" in n and n.endswith(".json")]
    if not biome_files:
        sys.stderr.write(f"PRECOND_FAIL: [{key}] no /worldgen/biome/*.json entries found\n")
        return 2, {}
    replacements: dict[str, bytes] = {}
    needs_patch = False
    has_any_nms = False
    for rel in biome_files:
        raw = zin.read(rel).decode("utf-8")
        if "natural_mob_spawns" not in raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            sys.stderr.write(f"PRECOND_FAIL: [{key}] invalid biome JSON {rel}: {exc}\n")
            return 2, {}
        attrs = data.get("attributes")
        if not isinstance(attrs, dict):
            continue
        for attr_key in ("minecraft:gameplay/natural_mob_spawns", "gameplay/natural_mob_spawns"):
            if attr_key not in attrs:
                continue
            has_any_nms = True
            val = attrs[attr_key]
            if not isinstance(val, dict):
                sys.stderr.write(f"PRECOND_FAIL: [{key}] unexpected {attr_key} type in {rel}\n")
                return 2, {}
            if "modifier" in val and "argument" in val:
                continue
            if "spawns_by_category" not in val:
                sys.stderr.write(f"PRECOND_FAIL: [{key}] unexpected bare {attr_key} keys in {rel}\n")
                return 2, {}
            needs_patch = True
            if not check_only:
                attrs[attr_key] = {"argument": val, "modifier": "overlay"}
                replacements[rel] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if not has_any_nms:
        sys.stderr.write(f"PRECOND_FAIL: [{key}] no natural_mob_spawns biome entries found\n")
        return 2, {}
    if check_only:
        return (1 if needs_patch else 0), {}
    return 0, replacements


def process_nbts(zin: zipfile.ZipFile, key: str, check_only: bool) -> tuple[int, dict[str, bytes]]:
    nbt_files = [n for n in zin.namelist() if n.endswith(".nbt") and "/structure/" in n]
    if not nbt_files:
        sys.stderr.write(f"PRECOND_FAIL: [{key}] no /structure/*.nbt entries found\n")
        return 2, {}
    replacements: dict[str, bytes] = {}
    needs_patch = False
    for rel in nbt_files:
        raw = zin.read(rel)
        is_gz = raw[:2] == b"\x1f\x8b"
        payload = gzip.decompress(raw) if is_gz else raw
        if (
            b"forge:step_height" not in payload
            and b"forge:entity_gravity" not in payload
            and b"forge:swim_speed" not in payload
            and not (b"Name" in payload and (b"Mimic" in payload or b"Candle" in payload or b"SkullState" in payload))
        ):
            continue
        try:
            root_name, root_tag = read_nbt(payload)
        except Exception as exc:
            sys.stderr.write(f"PRECOND_FAIL: [{key}] failed parsing NBT {rel}: {exc}\n")
            return 2, {}
        if upgrade_structure_nbt(root_tag):
            needs_patch = True
            if not check_only:
                rebuilt = write_nbt(root_name, root_tag)
                replacements[rel] = gzip.compress(rebuilt, mtime=0) if is_gz else rebuilt
    if check_only:
        return (1 if needs_patch else 0), {}
    return 0, replacements


def process_single_jar(
    key: str,
    jar_path: pathlib.Path,
    out_path: pathlib.Path | None,
    check_only: bool,
) -> int:
    if not jar_path.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {jar_path}\n")
        return 2

    _, flags = JAR_SPECS[key]
    replacements: dict[str, bytes] = {}
    any_needs = False

    with zipfile.ZipFile(jar_path, "r") as zin:
        if "biomes" in flags:
            rc, brepl = process_biomes(zin, key, check_only)
            if rc == 2:
                return 2
            if rc == 1:
                any_needs = True
            replacements.update(brepl)

        if "nbt" in flags:
            rc, nrepl = process_nbts(zin, key, check_only)
            if rc == 2:
                return 2
            if rc == 1:
                any_needs = True
            replacements.update(nrepl)

    if check_only:
        return 1 if any_needs else 0

    target_out = out_path if out_path is not None else jar_path
    if not replacements and target_out.resolve() == jar_path.resolve():
        print(f"[noop] [{key}] already patched: {target_out} sha256={sha256_file(target_out)}")
        return 0

    target_out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"w1d_{key}_") as tmp:
        stage_zip = pathlib.Path(tmp) / "repacked.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(stage_zip, "w") as zout:
            infos = sorted(zin.infolist(), key=lambda i: i.filename)
            seen: set[str] = set()
            for info in infos:
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.filename.startswith("META-INF/") and info.filename.endswith((".SF", ".DSA", ".RSA", ".EC")):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(filename=info.filename, date_time=ZIP_DT)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

        shutil.move(str(stage_zip), str(target_out))
    print(
        f"[patched] [{key}] {target_out} ({target_out.stat().st_size:,} B) "
        f"entries={len(replacements)} sha256={sha256_file(target_out)}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave 1D log-storm root-cause fixes across 7 unlocked MC 26.4 JARs."
    )
    parser.add_argument(
        "target_path",
        type=pathlib.Path,
        help="Build root directory (containing merged-suites-v4/ & missing-mods-staged/) or single JAR path.",
    )
    parser.add_argument(
        "--target",
        choices=sorted(JAR_SPECS.keys()),
        default=None,
        help="Explicit JAR spec key.",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=pathlib.Path,
        default=None,
        help="Output JAR path (single-JAR mode only).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 0 if all targeted JARs are patched, 1 if any needs patching, 2 on precondition fail.",
    )
    args = parser.parse_args()

    if args.target_path.is_file():
        key = args.target or detect_target_key(args.target_path)
        if key is None:
            sys.stderr.write(
                f"PRECOND_FAIL: could not determine target spec for {args.target_path}; pass --target.\n"
            )
            return 2
        return process_single_jar(key, args.target_path, args.output, args.check)

    if args.target_path.is_dir():
        if args.output is not None:
            sys.stderr.write("PRECOND_FAIL: --output is only valid for single-JAR mode.\n")
            return 2
        keys = [args.target] if args.target else list(JAR_SPECS.keys())
        any_needs = False
        for key in keys:
            rel_path, _ = JAR_SPECS[key]
            jar_path = args.target_path / rel_path
            rc = process_single_jar(key, jar_path, None, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                any_needs = True
        return 1 if (args.check and any_needs) else 0

    sys.stderr.write(f"PRECOND_FAIL: path not found: {args.target_path}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
