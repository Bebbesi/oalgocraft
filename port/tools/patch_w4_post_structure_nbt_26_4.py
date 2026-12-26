#!/usr/bin/env python3
"""Deterministic binary NBT structure patcher for MC 26.4 / NeoForge 26.4.0.32-beta.

Fixes three real worldgen serialization errors/warnings discovered during 80k-chunk
dedicated server pre-generation:
  1. goety-3.2.3.jar (`data/goety/structure/**/*.nbt`):
     Convert legacy `TAG_String` `Owner` UUIDs (e.g. `d1ba834d-cbcc-445a-bf9a-69e800809e02`
     in `graveyard/basement_2.nbt`) to 4-int signed `TAG_Int_Array` (`UUIDUtil.CODEC`).
  2. Worldgen-Suite-26.4.jar:
     - `data/ctov/structure/**/*.nbt`: strip legacy ComputerCraft `Owner` `TAG_Compound`
       containing `UpperId`/`LowerId` from `computercraft:turtle_normal` block entities.
     - `data/**/*.nbt` (incl. `dungeons_arise`): remove empty (`len == 0`) `TAG_List`
       pose tags (`HeadPose`, `BodyPose`, `LeftArmPose`, `RightArmPose`, `LeftLegPose`,
       `RightLegPose`) on entities (`Input is not a list of 3 elements`).
  3. All 19 canonical JARs containing legacy `minecraft:generic.*` attribute IDs inside
     structure `.nbt` `attributes`/`Attributes` lists: rewrite `minecraft:generic.<attr>`
     -> `minecraft:<attr>` for MC 1.21.2+/26.4 attribute registry compatibility.

Uses a strict binary NBT parser/serializer with round-trip verification, deterministic
gzip (`mtime=0`), and preserves `ZIP_STORED` on directories and nested `*.jar`.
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
import uuid
import zipfile
from pathlib import Path

MODLIST_PATH = Path(r"C:\oalgocraft\_build\merged-suites-v4\client-v4-modlist.txt")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
EMPTY_POSE_TAGS = frozenset({
    "HeadPose", "BodyPose", "LeftArmPose", "RightArmPose", "LeftLegPose", "RightLegPose",
})

TARGET_JAR_NAMES = (
    "Abnormals-Suite-26.4.jar",
    "AdAstra-Suite-26.4.jar",
    "Aether-Suite-26.4.jar",
    "ArsNouveau-Suite-26.4.jar",
    "Cataclysm-Suite-26.4.jar",
    "Create-Suite-26.4.jar",
    "IceAndFire-Suite-26.4.jar",
    "LetsDo-Suite-26.4.jar",
    "Supplementaries-Suite-26.4.jar",
    "Worldgen-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
    "arphex-26.4.jar",
    "deeperdarker-neoforge-26.4-1.4.1.jar",
    "eidolon_repraised-26.4.jar",
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar",
    "goety-3.2.3.jar",
    "hexerei-26.4.jar",
    "macabre-26.4.jar",
    "the_bumblezone-26.4.jar",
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


class NbtReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def _read(self, n: int) -> bytes:
        end = self.pos + n
        if end > len(self.data):
            raise EOFError(f"Unexpected EOF at {self.pos}/{len(self.data)} (need {n})")
        chunk = self.data[self.pos:end]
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
            return self._read(4)  # preserve exact IEEE-754 float bits (incl. NaN/-0.0)
        if tag_type == TAG_DOUBLE:
            return self._read(8)  # preserve exact IEEE-754 double bits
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
        elif t == TAG_FLOAT:
            buf.extend(v)
        elif t == TAG_DOUBLE:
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
            for name, et, ev in v:
                buf.append(et)
                w_str(name)
                w_payload(et, ev)
            buf.append(TAG_END)
        elif t == TAG_INT_ARRAY:
            buf.extend(struct.pack(f">i{len(v)}i", len(v), *v))
        elif t == TAG_LONG_ARRAY:
            buf.extend(struct.pack(f">i{len(v)}q", len(v), *v))
        else:
            raise ValueError(f"Unknown NBT tag type {t}")

    buf.append(TAG_COMPOUND)
    w_str(root_name)
    w_payload(TAG_COMPOUND, payload)
    return bytes(buf)


def uuid_str_to_int_array(u_str: str) -> list[int]:
    u = uuid.UUID(u_str)
    return list(struct.unpack(">4i", u.bytes))


def patch_compound(entries: list, jar_name: str, entry_path: str, in_attr_list: bool = False) -> int:
    changes = 0
    is_turtle_be = any(
        n == "id" and t == TAG_STRING and v == "computercraft:turtle_normal"
        for n, t, v in entries
    )
    new_entries = []
    for name, t, val in entries:
        # 1. Goety string UUID Owner -> 4-int TAG_Int_Array
        if (
            jar_name == "goety-3.2.3.jar"
            and name == "Owner"
            and t == TAG_STRING
            and UUID_RE.match(val)
        ):
            new_entries.append((name, TAG_INT_ARRAY, uuid_str_to_int_array(val)))
            changes += 1
            continue

        # 2a. CTOV computercraft:turtle_normal legacy Owner compound {UpperId, LowerId, Name}
        if (
            jar_name == "Worldgen-Suite-26.4.jar"
            and is_turtle_be
            and name == "Owner"
            and t == TAG_COMPOUND
            and any(cn in ("UpperId", "LowerId") for cn, _, _ in val)
        ):
            changes += 1
            continue

        # 2b. Empty pose TAG_List (HeadPose: [] etc.)
        if (
            jar_name == "Worldgen-Suite-26.4.jar"
            and name in EMPTY_POSE_TAGS
            and t == TAG_LIST
            and len(val[1]) == 0
        ):
            changes += 1
            continue

        # 3. Legacy minecraft:generic.* inside attributes/Attributes list entries
        if (
            in_attr_list
            and name in ("id", "Name")
            and t == TAG_STRING
            and val.startswith("minecraft:generic.")
        ):
            val = "minecraft:" + val[len("minecraft:generic."):]
            changes += 1
            new_entries.append((name, t, val))
            continue

        # Recurse into child compounds and lists
        if t == TAG_COMPOUND:
            changes += patch_compound(val, jar_name, entry_path, in_attr_list=False)
        elif t == TAG_LIST:
            elem_type, items = val
            if elem_type == TAG_COMPOUND:
                child_attr = name in ("attributes", "Attributes")
                for item in items:
                    changes += patch_compound(item, jar_name, entry_path, in_attr_list=child_attr)

        new_entries.append((name, t, val))

    if len(new_entries) != len(entries) or changes > 0:
        entries[:] = new_entries
    return changes


def patch_nbt_bytes(raw: bytes, jar_name: str, entry_path: str) -> tuple[bytes, int]:
    is_gz = len(raw) >= 2 and raw[0] == 0x1F and raw[1] == 0x8B
    dec = gzip.decompress(raw) if is_gz else raw
    # Fast skip if none of the target tokens appear
    if (
        b"minecraft:generic." not in dec
        and not (jar_name == "goety-3.2.3.jar" and b"Owner" in dec)
        and not (jar_name == "Worldgen-Suite-26.4.jar" and (b"ChoiceTheorem" in dec or b"UpperId" in dec or b"Pose" in dec))
    ):
        return raw, 0

    root_name, payload = NbtReader(dec).read_root()
    changes = patch_compound(payload, jar_name, entry_path)
    if changes == 0:
        return raw, 0

    reencoded = write_nbt_root(root_name, payload)
    # Round-trip verification
    NbtReader(reencoded).read_root()

    if is_gz:
        out_buf = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=out_buf, mtime=0) as gz:
            gz.write(reencoded)
        return out_buf.getvalue(), changes
    return reencoded, changes


def resolve_target_jars(explicit: list[str] | None) -> list[Path]:
    if explicit:
        return [Path(p) for p in explicit]
    by_name: dict[str, Path] = {}
    for line in MODLIST_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            p = Path(line)
            by_name[p.name] = p
    result = []
    for name in TARGET_JAR_NAMES:
        p = by_name.get(name)
        if p and p.exists():
            result.append(p)
        else:
            raise FileNotFoundError(f"Canonical JAR not found in modlist: {name}")
    return result


def process_jar(jar_path: Path, check_only: bool) -> tuple[int, int]:
    files_changed = 0
    tags_changed = 0
    jar_name = jar_path.name

    with zipfile.ZipFile(jar_path, "r") as zin:
        infos = zin.infolist()
        replacements: dict[str, bytes] = {}
        for info in infos:
            if not info.filename.endswith(".nbt") or info.is_dir():
                continue
            raw = zin.read(info.filename)
            patched, n_changes = patch_nbt_bytes(raw, jar_name, info.filename)
            if n_changes > 0:
                files_changed += 1
                tags_changed += n_changes
                replacements[info.filename] = patched

        if check_only or not replacements:
            return files_changed, tags_changed

        fd, tmp_path = tempfile.mkstemp(prefix=".patch_nbt_", suffix=".jar", dir=str(jar_path.parent))
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for info in infos:
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    new_info = zipfile.ZipInfo(info.filename)
                    new_info.date_time = FIXED_ZIP_TIME if info.filename in replacements else info.date_time
                    new_info.external_attr = info.external_attr
                    if info.is_dir() or info.filename.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    zout.writestr(new_info, data)
            with zipfile.ZipFile(tmp_path, "r") as zverify:
                bad = zverify.testzip()
                if bad is not None:
                    raise RuntimeError(f"Corrupt zip entry {bad} in {jar_path}")
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    os.replace(tmp_path, jar_path)
    return files_changed, tags_changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify all target JARs are already patched")
    ap.add_argument("jars", nargs="*", help="Optional explicit JAR paths")
    args = ap.parse_args()

    jars = resolve_target_jars(args.jars or None)
    total_files = 0
    total_tags = 0
    for jp in jars:
        fc, tc = process_jar(jp, check_only=args.check)
        if fc > 0:
            action = "NEEDS_PATCH" if args.check else "PATCHED"
            print(f"[{action}] {jp.name}: {fc} nbt file(s), {tc} tag fix(es)")
        total_files += fc
        total_tags += tc

    if args.check:
        if total_files > 0:
            print(f"CHECK FAILED: {total_files} nbt file(s), {total_tags} tag fix(es) remaining")
            return 1
        print(f"CHECK PASS: {len(jars)} JAR(s) clean (0 unpatched structure NBT issues)")
        return 0

    print(f"DONE: {len(jars)} JAR(s) scanned, {total_files} nbt file(s) patched ({total_tags} tag fixes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
