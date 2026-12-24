#!/usr/bin/env python3
"""
Idempotent NBT & template-pool patcher for Worldgen-Suite-26.4.jar fixing live
Track A (#3084 / #3085) structure-generation warnings:

1. bloxysstructures (`princeofdarknessarena.nbt`):
   Converts `minecraft:campfire` block-entity `CookingTimes` and
   `CookingTotalTimes` tags from `TAG_List` (type 9) to `TAG_Int_Array` (type 11)
   matching MC 26.4 `CampfireBlockEntity` codec.
2. ctov (`computer_lab.nbt`, 21 templates):
   Replaces nonexistent `advancedperipherals:ar_goggles` item ID in entity
   equipment NBT with `minecraft:leather_helmet` so `StructureTemplate` decodes
   cleanly without Serialization errors.
3. crazy_chambers (16 `.nbt` templates):
   - Fixes Jigsaw `pool` string `"minecraft:south"` -> `"minecraft:empty"`.
   - Fixes Jigsaw `pool` string `"crazy_chambers:melee_spawner"` ->
     `"crazy_chambers:spawner/melee_spawner"`.
4. crazy_chambers missing template pool:
   - Adds `data/crazy_chambers/worldgen/template_pool/spawner/breeze_spawner.json`
     referencing existing `crazy_chambers:spawner/breeze`.

Preserves all `META-INF/jarjar/*.jar` entries as `ZIP_STORED` and validates
every rewritten NBT (re-parse round-trip) and zip CRC (`testzip() is None`).

Usage:
    python port/tools/patch_swarm_v23_worldgen_nbt_and_pools_26_4.py --check <jar>
    python port/tools/patch_swarm_v23_worldgen_nbt_and_pools_26_4.py --apply <jar>
    python port/tools/patch_swarm_v23_worldgen_nbt_and_pools_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import zipfile
from typing import Any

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

BREEZE_POOL_ENTRY = "data/crazy_chambers/worldgen/template_pool/spawner/breeze_spawner.json"
BREEZE_POOL_JSON = (
    json.dumps(
        {
            "name": "crazy_chambers:spawner/breeze_spawner",
            "fallback": "minecraft:empty",
            "elements": [
                {
                    "weight": 1,
                    "element": {
                        "location": "crazy_chambers:spawner/breeze",
                        "processors": "minecraft:empty",
                        "projection": "rigid",
                        "element_type": "minecraft:single_pool_element",
                    },
                }
            ],
        },
        indent=2,
    )
    + "\n"
).encode("utf-8")

WG_SENTINEL_ENTRY = "data/crazy_chambers/structure/large/steps.nbt"
CC_SENTINEL_ENTRY = "data/advancedperipherals/structure/villages/scientist_savanna.nbt"


# ---- Minimal exact big-endian NBT parser/writer ----

def _read_str(buf: io.BytesIO) -> str:
    (length,) = struct.unpack(">H", buf.read(2))
    return buf.read(length).decode("utf-8", "surrogatepass")


def _write_str(buf: io.BytesIO, s: str) -> None:
    b = s.encode("utf-8", "surrogatepass")
    buf.write(struct.pack(">H", len(b)))
    buf.write(b)


def _read_payload(buf: io.BytesIO, tag_type: int) -> Any:
    if tag_type == TAG_BYTE:
        return struct.unpack(">b", buf.read(1))[0]
    if tag_type == TAG_SHORT:
        return struct.unpack(">h", buf.read(2))[0]
    if tag_type == TAG_INT:
        return struct.unpack(">i", buf.read(4))[0]
    if tag_type == TAG_LONG:
        return struct.unpack(">q", buf.read(8))[0]
    if tag_type == TAG_FLOAT:
        return buf.read(4)  # preserve exact raw IEEE-754 bytes
    if tag_type == TAG_DOUBLE:
        return buf.read(8)
    if tag_type == TAG_BYTE_ARRAY:
        (n,) = struct.unpack(">i", buf.read(4))
        return buf.read(n)
    if tag_type == TAG_STRING:
        return _read_str(buf)
    if tag_type == TAG_LIST:
        (elem_type, n) = struct.unpack(">bi", buf.read(5))
        return (elem_type, [_read_payload(buf, elem_type) for _ in range(max(0, n))])
    if tag_type == TAG_COMPOUND:
        items: list[tuple[int, str, Any]] = []
        while True:
            b = buf.read(1)
            if not b:
                raise EOFError("Unexpected EOF inside TAG_Compound")
            t = b[0]
            if t == TAG_END:
                break
            name = _read_str(buf)
            val = _read_payload(buf, t)
            items.append((t, name, val))
        return items
    if tag_type == TAG_INT_ARRAY:
        (n,) = struct.unpack(">i", buf.read(4))
        return list(struct.unpack(f">{n}i", buf.read(4 * n))) if n > 0 else []
    if tag_type == TAG_LONG_ARRAY:
        (n,) = struct.unpack(">i", buf.read(4))
        return buf.read(8 * n)
    raise ValueError(f"Unknown NBT tag type {tag_type}")


def _write_payload(buf: io.BytesIO, tag_type: int, val: Any) -> None:
    if tag_type == TAG_BYTE:
        buf.write(struct.pack(">b", val))
    elif tag_type == TAG_SHORT:
        buf.write(struct.pack(">h", val))
    elif tag_type == TAG_INT:
        buf.write(struct.pack(">i", val))
    elif tag_type == TAG_LONG:
        buf.write(struct.pack(">q", val))
    elif tag_type in (TAG_FLOAT, TAG_DOUBLE):
        buf.write(val)
    elif tag_type == TAG_BYTE_ARRAY:
        buf.write(struct.pack(">i", len(val)))
        buf.write(val)
    elif tag_type == TAG_STRING:
        _write_str(buf, val)
    elif tag_type == TAG_LIST:
        elem_type, elems = val
        buf.write(struct.pack(">bi", elem_type, len(elems)))
        for e in elems:
            _write_payload(buf, elem_type, e)
    elif tag_type == TAG_COMPOUND:
        for t, name, v in val:
            buf.write(bytes([t]))
            _write_str(buf, name)
            _write_payload(buf, t, v)
        buf.write(b"\x00")
    elif tag_type == TAG_INT_ARRAY:
        buf.write(struct.pack(">i", len(val)))
        if val:
            buf.write(struct.pack(f">{len(val)}i", *val))
    elif tag_type == TAG_LONG_ARRAY:
        buf.write(struct.pack(">i", len(val) // 8))
        buf.write(val)
    else:
        raise ValueError(f"Unknown NBT tag type {tag_type}")


def parse_nbt_gz(data: bytes) -> tuple[str, list[tuple[int, str, Any]]]:
    raw = gzip.decompress(data)
    buf = io.BytesIO(raw)
    root_type = buf.read(1)[0]
    if root_type != TAG_COMPOUND:
        raise ValueError(f"Expected TAG_Compound root, got {root_type}")
    root_name = _read_str(buf)
    root_val = _read_payload(buf, TAG_COMPOUND)
    return root_name, root_val


def dump_nbt_gz(root_name: str, root_val: list[tuple[int, str, Any]]) -> bytes:
    buf = io.BytesIO()
    buf.write(bytes([TAG_COMPOUND]))
    _write_str(buf, root_name)
    _write_payload(buf, TAG_COMPOUND, root_val)
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as gz:
        gz.write(buf.getvalue())
    return out.getvalue()


def _transform_compound(items: list[tuple[int, str, Any]], is_crazy: bool) -> int:
    changes = 0
    for idx, (t, name, val) in enumerate(items):
        # 1. Fix Campfire CookingTimes / CookingTotalTimes stored as TAG_List -> TAG_Int_Array
        if t == TAG_LIST and name in ("CookingTimes", "CookingTotalTimes"):
            elem_type, elems = val
            int_vals = [int(e) for e in elems] if elem_type in (TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG) else []
            items[idx] = (TAG_INT_ARRAY, name, int_vals)
            changes += 1
        # 2. Fix nonexistent advancedperipherals:ar_goggles item ID
        elif t == TAG_STRING and name == "id" and val == "advancedperipherals:ar_goggles":
            items[idx] = (TAG_STRING, name, "minecraft:leather_helmet")
            changes += 1
        # 3. Fix crazy_chambers Jigsaw pool references
        elif is_crazy and t == TAG_STRING and name == "pool":
            if val == "minecraft:south":
                items[idx] = (TAG_STRING, name, "minecraft:empty")
                changes += 1
            elif val == "crazy_chambers:melee_spawner":
                items[idx] = (TAG_STRING, name, "crazy_chambers:spawner/melee_spawner")
                changes += 1
        elif t == TAG_COMPOUND:
            changes += _transform_compound(val, is_crazy)
        elif t == TAG_LIST:
            elem_type, elems = val
            if elem_type == TAG_COMPOUND:
                for sub in elems:
                    changes += _transform_compound(sub, is_crazy)
    return changes


def _needs_nbt_scan(entry_name: str, raw: bytes) -> bool:
    if entry_name.startswith("data/crazy_chambers/structure/"):
        return b"minecraft:south" in raw or b"crazy_chambers:melee_spawner" in raw
    return (
        b"\x09\x00\x0cCookingTimes" in raw
        or b"\x09\x00\x11CookingTotalTimes" in raw
        or b"advancedperipherals:ar_goggles" in raw
    )


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def check_jar(jar_path: str) -> tuple[bool, str, int]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        is_wg = WG_SENTINEL_ENTRY in names
        is_cc = CC_SENTINEL_ENTRY in names
        if not is_wg and not is_cc:
            return False, f"not Worldgen-Suite or CC-Suite (missing sentinel entries)", 2

        nbt_pending = 0
        for n in names:
            if not n.endswith(".nbt"):
                continue
            try:
                raw = gzip.decompress(zf.read(n))
            except Exception:
                continue
            if _needs_nbt_scan(n, raw):
                root_name, root_val = parse_nbt_gz(zf.read(n))
                if _transform_compound(root_val, n.startswith("data/crazy_chambers/structure/")) > 0:
                    nbt_pending += 1

        has_breeze_pool = (
            not is_wg
            or (BREEZE_POOL_ENTRY in names and zf.read(BREEZE_POOL_ENTRY) == BREEZE_POOL_JSON)
        )
        jij_bad = [
            i.filename
            for i in zf.infolist()
            if is_jij_jar(i.filename) and i.compress_type != zipfile.ZIP_STORED
        ]

        if nbt_pending == 0 and has_breeze_pool and not jij_bad:
            return True, "all NBT & template-pool fixes applied (JIJ STORED)", 0
        reasons = []
        if nbt_pending:
            reasons.append(f"{nbt_pending} NBT templates need fixing")
        if not has_breeze_pool:
            reasons.append("missing crazy_chambers:spawner/breeze_spawner pool")
        if jij_bad:
            reasons.append(f"{len(jij_bad)} JIJ entries not ZIP_STORED")
        return False, "; ".join(reasons), 1


def apply_jar(jar_path: str) -> int:
    ok, detail, rc = check_jar(jar_path)
    if rc == 2:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 2
    if ok:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        is_wg = WG_SENTINEL_ENTRY in set(zf.namelist())
        overrides: dict[str, bytes] = {}
        nbt_fixed = 0
        for info in zf.infolist():
            n = info.filename
            if not n.endswith(".nbt"):
                continue
            gz_bytes = zf.read(n)
            try:
                raw = gzip.decompress(gz_bytes)
            except Exception:
                continue
            if not _needs_nbt_scan(n, raw):
                continue
            root_name, root_val = parse_nbt_gz(gz_bytes)
            is_crazy = n.startswith("data/crazy_chambers/structure/")
            if _transform_compound(root_val, is_crazy) > 0:
                new_gz = dump_nbt_gz(root_name, root_val)
                # Round-trip verify clean NBT parse
                parse_nbt_gz(new_gz)
                overrides[n] = new_gz
                nbt_fixed += 1

        if is_wg:
            overrides[BREEZE_POOL_ENTRY] = BREEZE_POOL_JSON

        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix=".wg_nbt_pools_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
        )
        os.close(tmp_fd)
        try:
            seen_breeze = False
            with zipfile.ZipFile(tmp_path, "w") as out_zf:
                for info in zf.infolist():
                    if info.filename == BREEZE_POOL_ENTRY:
                        seen_breeze = True
                    data = overrides.get(info.filename)
                    if data is None:
                        data = zf.read(info.filename)
                    new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                    new_info.external_attr = info.external_attr
                    if is_jij_jar(info.filename) or info.filename.endswith("/"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    out_zf.writestr(new_info, data)
                if is_wg and not seen_breeze:
                    bp_info = zipfile.ZipInfo(filename=BREEZE_POOL_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                    bp_info.compress_type = zipfile.ZIP_DEFLATED
                    out_zf.writestr(bp_info, BREEZE_POOL_JSON)
            with zipfile.ZipFile(tmp_path, "r") as verify_zf:
                bad = verify_zf.testzip()
                if bad is not None:
                    raise RuntimeError(f"testzip failed on {bad}")
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    try:
        os.replace(tmp_path, jar_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    ok_after, detail_after, _ = check_jar(jar_path)
    if not ok_after:
        print(f"ERROR: post-apply check failed: {detail_after}", file=sys.stderr)
        return 1
    print(f"APPLIED: {jar_path} (nbt_fixed={nbt_fixed}, {detail_after})")
    return 0


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="wg_nbt_selftest_") as td:
        w1 = os.path.join(td, "wg1.jar")
        w2 = os.path.join(td, "wg2.jar")
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)

        _, _, rc_before = check_jar(w1)
        rc_a1 = apply_jar(w1)
        ok_after, _, rc_after = check_jar(w1)
        h1 = sha256_file(w1)

        rc_a2 = apply_jar(w1)
        h1_idem = sha256_file(w1)

        rc_b1 = apply_jar(w2)
        h2 = sha256_file(w2)

        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()

        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and rc_after == 0 and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
            f"IDEM={idem} DET={det} NEG=rc{rc_neg} TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix Worldgen-Suite NBT & crazy_chambers template-pool warnings.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", help="Path to Worldgen-Suite-26.4.jar")
    args = parser.parse_args()

    if args.check:
        ok, detail, rc = check_jar(args.jar)
        print(f"{'PATCHED' if ok else 'UNPATCHED'}: {args.jar} ({detail})")
        return rc
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
