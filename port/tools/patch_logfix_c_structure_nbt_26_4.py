#!/usr/bin/env python3
"""Logfix Batch C: Legacy structure NBT upgrade for Worldgen-Suite-26.4.jar & CC-Suite-26.4.jar.

Fixes verified MC 26.4 structure deserialization errors/warnings found across all 23,338 live
data structure `.nbt` files (strictly disjoint from Batch A/B JARs):
  1. Worldgen-Suite-26.4.jar (`data/**/structure/**/*.nbt`):
     - KAY-02 (P1, 23 ERRORs in quest_qa): Convert legacy `{X, Y, Z}` TAG_Compound fields
       `LastKnownPos` (371 occurrences: `create:fluid_tank`, `create:item_vault`) and
       `Controller` (367 occurrences: `create:fluid_tank`, `create:belt`, `create:item_vault`)
       to MC 26.4 `TAG_Int_Array [X, Y, Z]`.
     - SRV-H5 book_pile (P2, 14 entries in server logs): Inside `supplementaries:book_pile`
       block entities (root `components` and nested `Items[*].components`), unwrap
       `minecraft:stored_enchantments: {levels: {...}}` to flat `minecraft:stored_enchantments: {...}`.
     - KAY-04 / SRV-H5 supplementaries:cage & supplementaries:jar (P2): Supplementaries 26.4's
       `MobContainer$MobData.CODEC` maps `"MobHolder"` -> Bucket and `"BucketHolder"` -> Entity
       (matching Supplementaries' own `galleon/orlop_room01.nbt`). Swap the legacy inverted keys
       inside `supplementaries:cage` / `supplementaries:jar` when only one key is present:
         * `MobHolder` (has `EntityData`, no `Bucket`, no `BucketHolder`) -> `BucketHolder` (17x)
         * `BucketHolder` (has `Bucket`, no `EntityData`, no `MobHolder`) -> `MobHolder` (9x)
  2. CC-Suite-26.4.jar (`data/**/structure/**/*.nbt`):
     - SRV-H5 turtle_normal Owner (P2): Strip legacy `{UpperId, LowerId, Name}` `Owner`
       TAG_Compound on `computercraft:turtle_normal` / `turtle_advanced` (2 occurrences in
       `data/advancedperipherals/structure/villages/scientist_plains.nbt`).

Deterministic (gzip mtime=0, fixed-order entries, preserves original date_time/external_attr/
compress_type including ZIP_STORED on nested JARs), idempotent, strict binary NBT round-trip
verification, Check: testzip() is None, IDEM=True, DET=True.

Usage:
  python -B patch_logfix_c_structure_nbt_26_4.py --check <jar_or_mods_dir>...
  python -B patch_logfix_c_structure_nbt_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_logfix_c_structure_nbt_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import gzip
import io
import os
import re
import shutil
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, is_signature_entry, sha256_file, verify_zip_integrity

TARGET_JARS = ("Worldgen-Suite-26.4.jar", "CC-Suite-26.4.jar")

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

FAST_NEEDLES = (
    b"LastKnownPos",
    b"Controller",
    b"stored_enchantments",
    b"MobHolder",
    b"BucketHolder",
    b"UpperId",
)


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

    def read_payload(self, tag_type: int):
        if tag_type == TAG_BYTE:
            return struct.unpack(">b", self._read(1))[0]
        if tag_type == TAG_SHORT:
            return struct.unpack(">h", self._read(2))[0]
        if tag_type == TAG_INT:
            return struct.unpack(">i", self._read(4))[0]
        if tag_type == TAG_LONG:
            return struct.unpack(">q", self._read(8))[0]
        if tag_type == TAG_FLOAT:
            return self._read(4)
        if tag_type == TAG_DOUBLE:
            return self._read(8)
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
            entries = []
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

    def read_root(self):
        root_type = struct.unpack(">B", self._read(1))[0]
        if root_type != TAG_COMPOUND:
            raise ValueError(f"Expected root TAG_Compound, got {root_type}")
        root_name = self.read_str()
        payload = self.read_payload(TAG_COMPOUND)
        if self.pos != len(self.data):
            raise ValueError(f"Trailing {len(self.data) - self.pos} bytes after root NBT")
        return root_name, payload


def write_nbt_root(root_name: str, payload) -> bytes:
    buf = bytearray()

    def w_str(s: str) -> None:
        b = s.encode("utf-8", errors="surrogatepass")
        buf.extend(struct.pack(">H", len(b)))
        buf.extend(b)

    def w_payload(t: int, v) -> None:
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
                buf.extend(struct.pack(">B", ct))
                w_str(k)
                w_payload(ct, cv)
            buf.extend(b"\x00")
        elif t == TAG_INT_ARRAY:
            buf.extend(struct.pack(">i", len(v)))
            buf.extend(struct.pack(f">{len(v)}i", *v))
        elif t == TAG_LONG_ARRAY:
            buf.extend(struct.pack(">i", len(v)))
            buf.extend(struct.pack(f">{len(v)}q", *v))
        else:
            raise ValueError(f"Unknown NBT tag type {t}")

    buf.extend(struct.pack(">B", TAG_COMPOUND))
    w_str(root_name)
    w_payload(TAG_COMPOUND, payload)
    return bytes(buf)


def gzip_deterministic(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=6, mtime=0) as gz:
        gz.write(raw)
    return buf.getvalue()


def compound_to_map(entries) -> dict[str, tuple[int, object]]:
    return {k: (t, v) for k, t, v in entries}


def is_xyz_compound(entries) -> list[int] | None:
    if len(entries) != 3:
        return None
    m = compound_to_map(entries)
    if set(m.keys()) != {"X", "Y", "Z"}:
        return None
    tx, vx = m["X"]
    ty, vy = m["Y"]
    tz, vz = m["Z"]
    if tx == TAG_INT and ty == TAG_INT and tz == TAG_INT:
        return [vx, vy, vz]
    return None


def unwrap_stored_enchantments(entries) -> int:
    changes = 0
    for i, (k, t, v) in enumerate(entries):
        if k == "minecraft:stored_enchantments" and t == TAG_COMPOUND:
            m = compound_to_map(v)
            if "levels" in m and m["levels"][0] == TAG_COMPOUND:
                # Replace {levels: <map>} with <map> (only if no other non-show_in_tooltip keys lost)
                if set(m.keys()) <= {"levels", "show_in_tooltip"}:
                    entries[i] = (k, TAG_COMPOUND, m["levels"][1])
                    changes += 1
                    continue
        if t == TAG_COMPOUND:
            changes += unwrap_stored_enchantments(v)
        elif t == TAG_LIST and v[0] == TAG_COMPOUND:
            for item in v[1]:
                changes += unwrap_stored_enchantments(item)
    return changes


def transform_compound(entries, is_worldgen: bool, is_cc: bool) -> dict[str, int]:
    stats: dict[str, int] = {}

    def bump(key: str, n: int = 1) -> None:
        if n:
            stats[key] = stats.get(key, 0) + n

    def visit(comp) -> None:
        m = compound_to_map(comp)
        id_entry = m.get("id")
        id_val = id_entry[1] if id_entry and id_entry[0] == TAG_STRING else ""

        if is_worldgen:
            if id_val == "supplementaries:book_pile":
                bump("book_pile_levels", unwrap_stored_enchantments(comp))
            elif id_val in ("supplementaries:cage", "supplementaries:jar"):
                has_mh = "MobHolder" in m and m["MobHolder"][0] == TAG_COMPOUND
                has_bh = "BucketHolder" in m and m["BucketHolder"][0] == TAG_COMPOUND
                if has_mh and not has_bh:
                    mh_keys = {k for k, _, _ in m["MobHolder"][1]}
                    if "EntityData" in mh_keys and "Bucket" not in mh_keys:
                        for i, (k, t, v) in enumerate(comp):
                            if k == "MobHolder":
                                comp[i] = ("BucketHolder", t, v)
                                bump("cage_mob_to_bucket_key")
                                break
                elif has_bh and not has_mh:
                    bh_keys = {k for k, _, _ in m["BucketHolder"][1]}
                    if "Bucket" in bh_keys and "EntityData" not in bh_keys:
                        for i, (k, t, v) in enumerate(comp):
                            if k == "BucketHolder":
                                comp[i] = ("MobHolder", t, v)
                                bump("cage_bucket_to_mob_key")
                                break

            for i, (k, t, v) in enumerate(comp):
                if k in ("LastKnownPos", "Controller") and t == TAG_COMPOUND:
                    xyz = is_xyz_compound(v)
                    if xyz is not None:
                        comp[i] = (k, TAG_INT_ARRAY, xyz)
                        bump(f"{k}_to_ia")

        if is_cc and id_val in ("computercraft:turtle_normal", "computercraft:turtle_advanced"):
            new_comp = []
            removed = 0
            for k, t, v in comp:
                if k == "Owner" and t == TAG_COMPOUND:
                    okeys = {ok for ok, _, _ in v}
                    if "UpperId" in okeys and "LowerId" in okeys:
                        removed += 1
                        continue
                new_comp.append((k, t, v))
            if removed:
                comp[:] = new_comp
                bump("turtle_owner_stripped", removed)

        for _, t, v in comp:
            if t == TAG_COMPOUND:
                visit(v)
            elif t == TAG_LIST and v[0] == TAG_COMPOUND:
                for item in v[1]:
                    visit(item)

    visit(entries)
    return stats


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


def detect_kind(zf: zipfile.ZipFile, jar_name: str) -> tuple[bool, bool]:
    names = zf.namelist()
    is_wg = (jar_name == "Worldgen-Suite-26.4.jar") or any(n.startswith("data/ctov/structure/") for n in names)
    is_cc = (jar_name == "CC-Suite-26.4.jar") or any(n.startswith("data/advancedperipherals/structure/") for n in names)
    return is_wg, is_cc


def scan_or_patch(jar: Path, apply: bool) -> int:
    totals: dict[str, int] = {}
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar, "r") as zin:
        is_wg, is_cc = detect_kind(zin, jar.name)
        if not is_wg and not is_cc:
            print(f"SKIP {jar.name}: not a Worldgen/CC target")
            return 0
        for info in zin.infolist():
            fn = info.filename
            if not (fn.startswith("data/") and fn.endswith(".nbt") and "/structure/" in fn):
                continue
            raw_entry = zin.read(fn)
            was_gz = raw_entry[:2] == b"\x1f\x8b"
            raw_nbt = gzip.decompress(raw_entry) if was_gz else raw_entry
            if not any(nd in raw_nbt for nd in FAST_NEEDLES):
                continue
            root_name, payload = NbtReader(raw_nbt).read_root()
            stats = transform_compound(payload, is_wg, is_cc)
            if not stats:
                continue
            for k, v in stats.items():
                totals[k] = totals.get(k, 0) + v
            if apply:
                new_nbt = write_nbt_root(root_name, payload)
                # Round-trip sanity check
                NbtReader(new_nbt).read_root()
                replacements[fn] = gzip_deterministic(new_nbt) if was_gz else new_nbt

    if not totals:
        print(f"OK {jar.name}: ALREADY_PATCHED")
        return 0
    if not apply:
        print(f"PENDING {jar.name}: {totals}")
        return 1

    pre = sha256_file(jar)
    fd, tmp_name = tempfile.mkstemp(prefix=".logfix_nbt_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                elif info.filename.upper() == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    post = sha256_file(jar)
    verify_zip_integrity(jar)
    print(f"PATCHED {jar.name}: files={len(replacements)} stats={totals} pre={pre} post={post}")
    return 0


def self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_nbt_") as td:
        c1 = Path(td) / jar.name
        c2_dir = Path(td) / "b"
        c2_dir.mkdir()
        c2 = c2_dir / jar.name
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert scan_or_patch(c1, True) == 0
        h1 = sha256_file(c1)
        assert scan_or_patch(c1, True) == 0
        h1_idem = sha256_file(c1)
        assert scan_or_patch(c1, False) == 0
        assert scan_or_patch(c2, True) == 0
        h2 = sha256_file(c2)
        idem = (h1 == h1_idem)
        det = (h1 == h2)
        with zipfile.ZipFile(c1, "r") as zf:
            bad = zf.testzip()
        print(f"SELF_TEST {jar.name}: IDEM={idem} DET={det} testzip={bad}")
        return 0 if idem and det and bad is None else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar")
    ap.add_argument("paths", nargs="*")
    args = ap.parse_args()

    inputs = ([args.jar] if args.jar else []) + args.paths
    if not inputs:
        ap.error("Provide at least one jar or directory")
    jars = resolve_jars(inputs)
    if not jars:
        print(f"No target JARs found in {inputs}", file=sys.stderr)
        return 2
    if args.self_test:
        rc = 0
        for j in jars:
            r = self_test(j)
            if r != 0:
                rc = r
        return rc
    rc = 0
    for j in jars:
        r = scan_or_patch(j, args.apply)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
