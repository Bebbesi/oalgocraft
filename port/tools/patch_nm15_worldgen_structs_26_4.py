#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 worldgen/structure/loot patcher for NM-15 Create-Suite.

Targets ONLY the 7 newly fused Create structure addons + CreatingSpace namespaces inside
`Create-Suite-26.4.jar`:
  - `cr_aero_structures`
  - `create_easy_structures`
  - `create_pillagers_arise`
  - `create_rustic_structures`
  - `create_structures_arise`
  - `create_structures_overhaul`
  - `creatingspace`

Fixes 5 verified MC 26.4 / NeoForge 26.4.0.32-beta serialization and schema bugs:
  1. Loot table `minecraft:enchant_randomly` schema fix (`data/<ns>/loot_table/**/*.json`):
     Renames legacy `"enchantments"` -> MC 26.4 `"options"` (`EnchantRandomlyFunction.MAP_CODEC`)
     when `"options"` is absent (fixes `create_easy_structures:chests/epic_chest`, where
     `patch_swarm_loot_26_4.py` skipped the rename because `"type"` was already migrated).
  2. Structure NBT Create `BlockPos` `{X, Y, Z}` TAG_Compound -> `TAG_Int_Array [X, Y, Z]`
     (`data/<ns>/structure/**/*.nbt`):
     Inside `create:*` block entities, converts legacy `{X, Y, Z}` compounds on fields read
     through `NBTHelper.readBlockPos` / `BlockPos.CODEC` (`LastKnownPos`, `Controller`,
     `Source`, `TargetOffset`, `TargetTrack`, `Breaking`, `Pos`, `Target`) to MC 26.4
     `TAG_Int_Array [X, Y, Z]`, eliminating `CompoundTag.read` decode errors (1,969x).
  3. Structure NBT legacy `ItemEnchantments` `{levels: {...}}` wrapper -> flat map
     (`data/<ns>/structure/**/*.nbt`):
     Unwraps `minecraft:stored_enchantments` and `minecraft:enchantments` `{levels: <map>}`
     compounds to flat `<map>` matching MC 26.4 `ItemEnchantments.CODEC` (26x across 5
     DV=3955 templates, including `create:smart_chute` which vanilla DFU does not migrate).
  4. Structure NBT legacy & removed entity attribute IDs (`data/<ns>/structure/**/*.nbt`):
     Inside `attributes` / `Attributes` lists:
       - Rewrites `minecraft:generic.<attr>` and bare `generic.<attr>` -> `minecraft:<attr>`
       - Rewrites `minecraft:zombie.spawn_reinforcements` -> `minecraft:spawn_reinforcements`
       - Rewrites `minecraft:horse.jump_strength` -> `minecraft:jump_strength`
       - Strips removed Forge 1.20.1 attributes (`forge:step_height_addition`,
         `forge:entity_gravity`) that log `Ignoring unknown attribute` on every mob spawn.
  5. Structure NBT unnamespaced item IDs in spawner/container equipment
     (`data/<ns>/structure/**/*.nbt`):
     Prefixes bare vanilla item IDs (e.g. `netherite_sword`, `totem_of_undying` in
     `create_structures_arise:darkest_castle111` mob spawners) with `minecraft:`.

Uses a strict binary NBT parser/serializer with round-trip verification, deterministic
gzip (`mtime=0`), preserves `ZIP_STORED` and entry metadata, strips signatures/manifest
digests if rewriting a signed JAR, and writes atomically with `testzip()` verification.

Usage:
  python -B port/tools/patch_nm15_worldgen_structs_26_4.py --check <jar_or_mods_dir>...
  python -B port/tools/patch_nm15_worldgen_structs_26_4.py --apply <jar_or_mods_dir>...

Exit codes:
  0: clean (--check) or patched (--apply)
  1: pending fixes found (--check)
  2: error
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import re
import struct
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = ("Create-Suite-26.4.jar",)

TARGET_NAMESPACES: frozenset[str] = frozenset(
    {
        "cr_aero_structures",
        "create_easy_structures",
        "create_pillagers_arise",
        "create_rustic_structures",
        "create_structures_arise",
        "create_structures_overhaul",
        "creatingspace",
    }
)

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

CREATE_BLOCKPOS_KEYS: frozenset[str] = frozenset(
    {
        "LastKnownPos",
        "Controller",
        "Source",
        "TargetOffset",
        "TargetTrack",
        "Breaking",
        "Pos",
        "Target",
    }
)

REMOVED_FORGE_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "forge:step_height_addition",
        "forge:entity_gravity",
    }
)

EXACT_ATTRIBUTE_RENAMES: dict[str, str] = {
    "minecraft:zombie.spawn_reinforcements": "minecraft:spawn_reinforcements",
    "zombie.spawn_reinforcements": "minecraft:spawn_reinforcements",
    "minecraft:horse.jump_strength": "minecraft:jump_strength",
    "horse.jump_strength": "minecraft:jump_strength",
}

ITEM_LIST_KEYS: frozenset[str] = frozenset(
    {
        "ArmorItems",
        "HandItems",
        "Items",
        "Inventory",
    }
)

BARE_ID_RE = re.compile(r"^[a-z0-9_./-]+$")


class NbtReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def _read(self, n: int) -> bytes:
        end = self.pos + n
        if end > len(self.data):
            raise EOFError(f"Unexpected EOF at {self.pos}/{len(self.data)} (need {n})")
        chunk = self.data[self.pos : end]
        self.pos = end
        return chunk

    def read_str(self) -> str:
        length = struct.unpack(">H", self._read(2))[0]
        return self._read(length).decode("utf-8", errors="surrogatepass")

    def read_payload(self, tag_type: int) -> Any:
        if tag_type == TAG_BYTE:
            return struct.unpack(">b", self._read(1))[0]
        if tag_type == TAG_SHORT:
            return struct.unpack(">h", self._read(2))[0]
        if tag_type == TAG_INT:
            return struct.unpack(">i", self._read(4))[0]
        if tag_type == TAG_LONG:
            return struct.unpack(">q", self._read(8))[0]
        if tag_type == TAG_FLOAT:
            return self._read(4)  # preserve exact IEEE-754 bits
        if tag_type == TAG_DOUBLE:
            return self._read(8)  # preserve exact IEEE-754 bits
        if tag_type == TAG_BYTE_ARRAY:
            n = struct.unpack(">i", self._read(4))[0]
            return self._read(n)
        if tag_type == TAG_STRING:
            return self.read_str()
        if tag_type == TAG_LIST:
            elem_type = struct.unpack(">B", self._read(1))[0]
            n = struct.unpack(">i", self._read(4))[0]
            return (elem_type, [self.read_payload(elem_type) for _ in range(n)])
        if tag_type == TAG_COMPOUND:
            entries: list[tuple[str, int, Any]] = []
            while True:
                t = struct.unpack(">B", self._read(1))[0]
                if t == TAG_END:
                    break
                name = self.read_str()
                val = self.read_payload(t)
                entries.append((name, t, val))
            return entries
        if tag_type == TAG_INT_ARRAY:
            n = struct.unpack(">i", self._read(4))[0]
            return list(struct.unpack(f">{n}i", self._read(4 * n)))
        if tag_type == TAG_LONG_ARRAY:
            n = struct.unpack(">i", self._read(4))[0]
            return list(struct.unpack(f">{n}q", self._read(8 * n)))
        raise ValueError(f"Unknown NBT tag type {tag_type}")

    def read_root(self) -> tuple[str, list[tuple[str, int, Any]]]:
        root_type = struct.unpack(">B", self._read(1))[0]
        if root_type != TAG_COMPOUND:
            raise ValueError(f"Expected root TAG_Compound, got {root_type}")
        root_name = self.read_str()
        payload = self.read_payload(TAG_COMPOUND)
        if self.pos != len(self.data):
            raise ValueError(f"Trailing {len(self.data) - self.pos} bytes after root NBT")
        return root_name, payload


def write_nbt_root(root_name: str, payload: list[tuple[str, int, Any]]) -> bytes:
    buf = bytearray()

    def w_str(s: str) -> None:
        b = s.encode("utf-8", errors="surrogatepass")
        buf.extend(struct.pack(">H", len(b)))
        buf.extend(b)

    def w_payload(t: int, v: Any) -> None:
        if t == TAG_BYTE:
            buf.extend(struct.pack(">b", v))
        elif t == TAG_SHORT:
            buf.extend(struct.pack(">h", v))
        elif t == TAG_INT:
            buf.extend(struct.pack(">i", v))
        elif t == TAG_LONG:
            buf.extend(struct.pack(">q", v))
        elif t in (TAG_FLOAT, TAG_DOUBLE):
            buf.extend(v)
        elif t == TAG_BYTE_ARRAY:
            buf.extend(struct.pack(">i", len(v)))
            buf.extend(v)
        elif t == TAG_STRING:
            w_str(v)
        elif t == TAG_LIST:
            elem_type, items = v
            buf.extend(struct.pack(">Bi", elem_type, len(items)))
            for it in items:
                w_payload(elem_type, it)
        elif t == TAG_COMPOUND:
            for k, ct, cv in v:
                buf.append(ct)
                w_str(k)
                w_payload(ct, cv)
            buf.append(TAG_END)
        elif t == TAG_INT_ARRAY:
            buf.extend(struct.pack(">i", len(v)))
            if v:
                buf.extend(struct.pack(f">{len(v)}i", *v))
        elif t == TAG_LONG_ARRAY:
            buf.extend(struct.pack(">i", len(v)))
            if v:
                buf.extend(struct.pack(f">{len(v)}q", *v))
        else:
            raise ValueError(f"Unknown NBT tag type {t}")

    buf.append(TAG_COMPOUND)
    w_str(root_name)
    w_payload(TAG_COMPOUND, payload)
    return bytes(buf)


def gzip_deterministic(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=6, mtime=0) as gz:
        gz.write(raw)
    return buf.getvalue()


def is_xyz_compound(entries: list[tuple[str, int, Any]]) -> list[int] | None:
    if len(entries) != 3:
        return None
    m = {k: (t, v) for k, t, v in entries}
    if set(m.keys()) != {"X", "Y", "Z"}:
        return None
    tx, vx = m["X"]
    ty, vy = m["Y"]
    tz, vz = m["Z"]
    if tx == TAG_INT and ty == TAG_INT and tz == TAG_INT:
        return [vx, vy, vz]
    return None


def rename_attribute_id(val: str) -> str | None:
    if val in EXACT_ATTRIBUTE_RENAMES:
        return EXACT_ATTRIBUTE_RENAMES[val]
    if val.startswith("minecraft:generic."):
        return "minecraft:" + val[len("minecraft:generic.") :]
    if val.startswith("generic."):
        return "minecraft:" + val[len("generic.") :]
    return None


def patch_nbt_compound(
    comp: list[tuple[str, int, Any]],
    stats: Counter[str],
    *,
    in_create_be: bool = False,
    in_attr_entry: bool = False,
    in_item_entry: bool = False,
) -> None:
    # Detect whether this compound itself is a Create block entity root
    local_create_be = in_create_be
    if not local_create_be:
        for k, t, v in comp:
            if k == "id" and t == TAG_STRING and v.startswith("create:"):
                local_create_be = True
                break

    for i, (k, t, v) in enumerate(comp):
        # 1. Create legacy {X, Y, Z} BlockPos compound -> TAG_Int_Array [X, Y, Z]
        if local_create_be and k in CREATE_BLOCKPOS_KEYS and t == TAG_COMPOUND:
            xyz = is_xyz_compound(v)
            if xyz is not None:
                comp[i] = (k, TAG_INT_ARRAY, xyz)
                stats["create_blockpos_to_ia"] += 1
                continue

        # 2. Legacy ItemEnchantments {levels: {...}} wrapper -> flat map
        if k in ("minecraft:stored_enchantments", "minecraft:enchantments") and t == TAG_COMPOUND:
            m = {ck: (ct, cv) for ck, ct, cv in v}
            if "levels" in m and m["levels"][0] == TAG_COMPOUND:
                if set(m.keys()) <= {"levels", "show_in_tooltip"}:
                    comp[i] = (k, TAG_COMPOUND, m["levels"][1])
                    stats["ench_levels_unwrapped"] += 1
                    continue

        # 3. Legacy entity attribute IDs inside attribute entries
        if in_attr_entry and k in ("id", "Name") and t == TAG_STRING:
            renamed = rename_attribute_id(v)
            if renamed is not None and renamed != v:
                comp[i] = (k, TAG_STRING, renamed)
                stats["attr_id_renamed"] += 1
                continue

        # 4. Bare unnamespaced item IDs in ArmorItems / HandItems / Items / Inventory
        if in_item_entry and k == "id" and t == TAG_STRING and v and ":" not in v and BARE_ID_RE.match(v):
            comp[i] = (k, TAG_STRING, f"minecraft:{v}")
            stats["item_id_namespaced"] += 1
            continue

        # Recurse
        if t == TAG_COMPOUND:
            patch_nbt_compound(
                v,
                stats,
                in_create_be=local_create_be,
                in_attr_entry=False,
                in_item_entry=False,
            )
        elif t == TAG_LIST:
            elem_type, items = v
            if elem_type == TAG_COMPOUND:
                if k in ("attributes", "Attributes"):
                    kept = []
                    for item in items:
                        attr_name = None
                        for ak, at, av in item:
                            if ak in ("id", "Name") and at == TAG_STRING:
                                attr_name = av
                                break
                        if attr_name in REMOVED_FORGE_ATTRIBUTES:
                            stats["removed_forge_attr_stripped"] += 1
                            continue
                        patch_nbt_compound(
                            item,
                            stats,
                            in_create_be=local_create_be,
                            in_attr_entry=True,
                            in_item_entry=False,
                        )
                        kept.append(item)
                    if len(kept) != len(items):
                        comp[i] = (k, TAG_LIST, (elem_type, kept))
                else:
                    child_item = k in ITEM_LIST_KEYS
                    for item in items:
                        patch_nbt_compound(
                            item,
                            stats,
                            in_create_be=local_create_be,
                            in_attr_entry=False,
                            in_item_entry=child_item,
                        )


def patch_loot_json_obj(node: Any, stats: Counter[str]) -> None:
    if isinstance(node, list):
        for elem in node:
            patch_loot_json_obj(elem, stats)
        return
    if not isinstance(node, dict):
        return
    t = node.get("type")
    if t in ("minecraft:enchant_randomly", "enchant_randomly"):
        if "enchantments" in node and "options" not in node:
            # Preserve deterministic key ordering while renaming enchantments -> options
            rebuilt = {}
            for k, v in node.items():
                if k == "enchantments":
                    rebuilt["options"] = v
                else:
                    rebuilt[k] = v
            node.clear()
            node.update(rebuilt)
            stats["loot_enchant_randomly_options"] += 1
    for v in node.values():
        patch_loot_json_obj(v, stats)


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="surrogateescape")
    sections = re.split(r"(?:\r?\n){2,}", text.strip("\r\n"))
    if not sections:
        return raw
    kept: list[str] = [sections[0]]
    for sec in sections[1:]:
        unfolded = re.sub(r"\r?\n ", "", sec)
        lines = [ln for ln in unfolded.splitlines() if ln.strip()]
        has_digest = any(
            re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            for ln in lines
        )
        if not has_digest:
            kept.append(sec)
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8", errors="surrogateescape")


def resolve_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                jars.append(p)
        elif p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        jars.append(cand)
        else:
            raise FileNotFoundError(f"Not found: {p}")
    return jars


def process_jar(jar: Path, apply: bool) -> int:
    totals: Counter[str] = Counter()
    files_touched = 0
    replacements: dict[str, bytes] = {}

    with zipfile.ZipFile(jar, "r") as zin:
        infos = zin.infolist()
        for info in infos:
            fn = info.filename
            if info.is_dir() or not fn.startswith("data/"):
                continue
            parts = fn.split("/")
            if len(parts) < 4 or parts[1] not in TARGET_NAMESPACES:
                continue

            # 1. Loot tables
            if parts[2] == "loot_table" and fn.endswith(".json"):
                raw_bytes = zin.read(fn)
                if b"enchant_randomly" not in raw_bytes or b"enchantments" not in raw_bytes:
                    continue
                obj = json.loads(raw_bytes.decode("utf-8"))
                local_stats: Counter[str] = Counter()
                patch_loot_json_obj(obj, local_stats)
                if local_stats:
                    totals.update(local_stats)
                    files_touched += 1
                    if apply:
                        replacements[fn] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

            # 2. Structure NBT templates
            elif parts[2] == "structure" and fn.endswith(".nbt"):
                raw_entry = zin.read(fn)
                was_gz = len(raw_entry) >= 2 and raw_entry[0] == 0x1F and raw_entry[1] == 0x8B
                raw_nbt = gzip.decompress(raw_entry) if was_gz else raw_entry
                root_name, payload = NbtReader(raw_nbt).read_root()
                local_stats = Counter()
                patch_nbt_compound(payload, local_stats)
                if local_stats:
                    totals.update(local_stats)
                    files_touched += 1
                    if apply:
                        new_nbt = write_nbt_root(root_name, payload)
                        # Strict round-trip verification
                        NbtReader(new_nbt).read_root()
                        replacements[fn] = gzip_deterministic(new_nbt) if was_gz else new_nbt

    if not totals:
        print(f"OK {jar.name}: ALREADY_PATCHED (0 pending issues across 7 NM-15 namespaces)")
        return 0

    summary = ", ".join(f"{k}={v}" for k, v in sorted(totals.items()))
    if not apply:
        print(f"PENDING {jar.name}: {files_touched} file(s), {sum(totals.values())} fix(es) [{summary}]")
        return 1

    pre = sha256_file(jar)
    fd, tmp_name = tempfile.mkstemp(prefix=".nm15_wg_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            has_sigs = any(is_signature_entry(i.filename) for i in zin.infolist())
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                elif has_sigs and info.filename == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                write_zip_entry(zout, info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise

    post = sha256_file(jar)
    print(
        f"PATCHED {jar.name}: {files_touched} file(s), {sum(totals.values())} fix(es) "
        f"[{summary}] sha256={pre[:12]}->{post[:12]}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if any fixes are pending (exit 1 if pending)")
    mode.add_argument("--apply", action="store_true", help="Apply fixes in-place atomically")
    ap.add_argument("paths", nargs="+", help="Create-Suite-26.4.jar path(s) or mods directory")
    args = ap.parse_args(argv)

    try:
        jars = resolve_jars(args.paths)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not jars:
        print("ERROR: no target JARs found", file=sys.stderr)
        return 2

    rc = 0
    for jar in jars:
        try:
            res = process_jar(jar, apply=args.apply)
        except Exception as exc:
            print(f"ERROR {jar.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
        if res != 0:
            rc = res
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
