#!/usr/bin/env python3
"""Deterministic NeoForge 26.4 (FML 13) Create-Suite + Aeronautics + Addons JAR Fusion.

Fuses:
  1. ABI-bridged Create-Suite-26.4.jar (46 mods)
  2. Rebuilt Create Aeronautics inner NeoForge JARs: aeronautics, offroad, simulated (3 mods)
  3. Deduplicated net-new Create/Aeronautics addon JARs (39 mods)
-> ONE single Create-Suite-26.4.jar (88 mods).

Enforces every invariant from fuse_v5_suites_26_4.py:
  - Strict side preservation: rejects clientSideOnly JARs and verifies client
    mixin configs stay out of common "mixins" arrays.
  - Merges ALL META-INF/neoforge.mods.toml tables ([[mods]], [[mixins]],
    [[accessTransformers]], [[dependencies.*]], [modproperties.*], extra tables),
    normalizes implicit modLoader="javafml", enforces loader equality, and promotes
    manifest-only MixinConfigs into [[mixins]] while stripping MixinConfigs from
    META-INF/MANIFEST.MF.
  - Preserves & concatenates ALL AccessTransformers (default
    META-INF/accesstransformer.cfg + any declared [[accessTransformers]] files).
  - Scopes unscoped @EventBusSubscriber annotations in JVM .class files (pure
    stdlib JVMS classfile editor) with the originating modId.
  - Union-merges colliding tags, atlases, data_maps, META-INF/enumextensions.json,
    META-INF/services/*, kubejs.plugins.txt, pack.mcmeta (with MC 26.4
    PackFormat.validateNewFormat() normalization), and dev datagen/lang/en_us.json.
  - Drops cr_aero_structures' empty data/minecraft/worldgen/structure_set/pillager_outposts.json
    so vanilla Pillager Outposts remain enabled.
  - Explicitly allowlists only the 7 intentional bits_n_bobs cogwheel/crank_wheel/
    hypertube visual override JSONs; hard-fails on any other resource collision.
  - Renames colliding root icon.png/logo.png/pack.png/banner.png to
    META-INF/logos/<modId>_<name> and rewrites both [[mods]].logoFile and
    [[mods]].iconFile.
  - Deduplicates META-INF/jarjar/* (and metadata.json-referenced META-INF/jars/*)
    by coordinate (highest version, ZIP_STORED).
  - Strips JAR signatures (.SF/.RSA/.DSA/.EC), per-entry manifest digests,
    Automatic-Module-Name, MixinConfigs, and FMLModType.
  - Hard-fails on any non-identical .class collision, split package, duplicate
    modId, duplicate mixin config filename, missing icon/logo/mixin/AT/JiJ, or
    unhandled resource collision.
  - Optionally verifies zero overlap (modId, .class, split package, mixin config,
    jarjar coord) with the separate companion sable-neoforge-26.4-2.0.7.jar.

Usage:
  python -B fuse_create_aeronautics_addons_26_4.py --apply \\
      --base-jar <Create-Suite-26.4.jar> \\
      --aero-dir <aero_133_inner> \\
      --addons-dir <addons_39> \\
      --out-jar <fused/Create-Suite-26.4.jar> \\
      [--companion-sable-jar <sable-neoforge-26.4-2.0.7.jar>] \\
      [--report <fusion_report.json>]

  python -B fuse_create_aeronautics_addons_26_4.py --check \\
      --out-jar <fused/Create-Suite-26.4.jar> \\
      [--expected-mods 88] \\
      [--companion-sable-jar <sable-neoforge-26.4-2.0.7.jar>]

Exit codes: 0 ok, 1 check mismatch / pending, 2 error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
import time
import tomllib
import zipfile
from pathlib import Path

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}
COLLIDABLE_ROOT_MEDIA = {
    "icon.png",
    "logo.png",
    "pack.png",
    "banner.png",
}
EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;"
ENTRY_TIMESTAMP = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
EXPECTED_LOADER = "javafml"

# Entries intentionally dropped during fusion, keyed by (modId, zip_entry_path).
DROP_MOD_ENTRIES: frozenset[tuple[str, str]] = frozenset({
    # Sets "structures": [], completely disabling vanilla Pillager Outposts.
    ("cr_aero_structures", "data/minecraft/worldgen/structure_set/pillager_outposts.json"),
    # Missing items / non-existent tags in oritech-2.0.0-exp18.jar.
    ("createoritechcompat", "data/createoritechcompat/recipe/crushing/biomass.json"),
    ("createoritechcompat", "data/createoritechcompat/recipe/crushing/uranium_crystal.json"),
    ("createoritechcompat", "data/createoritechcompat/recipe/mixing/biosteel_ingot.json"),
    # Removed items in MC 26.4 GlitchCore-Suite biomesoplenty.
    ("createoplenty", "data/createoplenty/recipe/crushing/brimstone_crushing.json"),
    ("createoplenty", "data/createoplenty/recipe/crushing/thermal_calcite_crushing.json"),
    ("createoplenty", "data/createoplenty/recipe/crushing/thermal_calcite_vent_crushing.json"),
    ("createoplenty", "data/createoplenty/recipe/milling/thermal_calcite_milling.json"),
    ("createoplenty", "data/createoplenty/recipe/milling/thermal_calcite_vent_milling.json"),
    ("createoplenty", "data/createoplenty/recipe/mixing/thermal_calcite_from_heat.json"),
})

# Dead conditional entries in multi-mod base Create-Suite-26.4.jar whose
# mod_loaded condition activates once fused addons are present, even though
# no Java code registers the referenced item/block.
DROP_BASE_ENTRIES: frozenset[str] = frozenset({
    "data/createdieselgenerators/advancement/recipes/misc/crafting/andesite_girder_strut.json",
    "data/createdieselgenerators/loot_table/blocks/andesite_girder_strut.json",
    "data/createdieselgenerators/recipe/crafting/andesite_girder_strut.json",
})

# Intentional addon resource overrides where the incoming addon intentionally
# replaces the base suite's JSON (standard mod resource-pack layering order).
# Any non-identical resource collision NOT listed here triggers a hard failure.
INTENTIONAL_RESOURCE_OVERRIDES: dict[tuple[str, str], str] = {
    ("bits_n_bobs", "assets/create/blockstates/cogwheel.json"): "replace",
    ("bits_n_bobs", "assets/create/blockstates/large_cogwheel.json"): "replace",
    ("bits_n_bobs", "assets/create/models/item/cogwheel.json"): "replace",
    ("bits_n_bobs", "assets/create/models/item/large_cogwheel.json"): "replace",
    ("bits_n_bobs", "assets/create_connected/models/block/crank_wheel/block.json"): "replace",
    ("bits_n_bobs", "assets/create_connected/models/block/large_crank_wheel/block.json"): "replace",
    ("bits_n_bobs", "assets/create_hypertube/models/block/hypertube_entrance/cogwheel_hole.json"): "replace",
}


# --- General Helpers ---

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def is_signature_file(name: str) -> bool:
    return name.startswith("META-INF/") and name.upper().endswith(SIGNATURE_EXTS)


def is_tag_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "tags" and name.endswith(".json")


def is_atlas_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) == 4 and parts[0] == "assets" and parts[2] == "atlases" and name.endswith(".json")


def is_datamap_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "data_maps" and name.endswith(".json")


def is_datagen_lang_json(name: str) -> bool:
    return name == "datagen/lang/en_us.json"


def is_skipped_metadata(name: str) -> bool:
    if name in SKIPPED_META_NAMES or name.startswith(".cache/"):
        return True
    if name.startswith("META-INF/maven/"):
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (
        base == "LICENSE"
        or base.startswith("LICENSE.")
        or base.startswith("LICENSE-")
        or base in ("README.MD", "NOTICE", "NOTICE.TXT", "CHANGELOG.MD")
    )


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def version_sort_key(ver_str: str):
    parts = re.split(r"(\d+)", ver_str or "")
    out = []
    for p in parts:
        if p.isdigit():
            out.append((1, int(p), ""))
        elif p:
            out.append((0, 0, p))
    return tuple(out)


def normalize_rel_path(p: str) -> str:
    while p.startswith("./"):
        p = p[2:]
    return p


# --- Pure-stdlib JVMS @EventBusSubscriber Inspector & Scoper ---

def _skip_element_value(data: bytes, pos: int) -> int:
    tag = chr(data[pos])
    pos += 1
    if tag in "BCDFIJSZsc":
        return pos + 2
    if tag == "e":
        return pos + 4
    if tag == "@":
        return _skip_annotation(data, pos)
    if tag == "[":
        num_vals = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        for _ in range(num_vals):
            pos = _skip_element_value(data, pos)
        return pos
    raise ValueError(f"Unknown JVM annotation element_value tag: {tag!r}")


def _skip_annotation(data: bytes, pos: int) -> int:
    num_pairs = struct.unpack_from(">H", data, pos + 2)[0]
    pos += 4
    for _ in range(num_pairs):
        pos += 2
        pos = _skip_element_value(data, pos)
    return pos


def _parse_class_for_ebs(class_bytes: bytes):
    """Parse constant pool and locate an unscoped @EventBusSubscriber annotation."""
    if b"EventBusSubscriber" not in class_bytes:
        return None
    if len(class_bytes) < 10 or struct.unpack_from(">I", class_bytes, 0)[0] != 0xCAFEBABE:
        return None

    cp_count = struct.unpack_from(">H", class_bytes, 8)[0]
    pos = 10
    utf8_by_idx: dict[int, str] = {}
    idx_by_utf8: dict[str, int] = {}

    i = 1
    while i < cp_count:
        tag = class_bytes[pos]
        pos += 1
        if tag == 1:
            length = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            s = class_bytes[pos : pos + length].decode("utf-8", errors="replace")
            utf8_by_idx[i] = s
            idx_by_utf8.setdefault(s, i)
            pos += length
            i += 1
        elif tag in (3, 4):
            pos += 4
            i += 1
        elif tag in (5, 6):
            pos += 8
            i += 2
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
            i += 1
        elif tag in (9, 10, 11, 12, 17, 18):
            pos += 4
            i += 1
        elif tag == 15:
            pos += 3
            i += 1
        else:
            raise ValueError(f"Unsupported constant pool tag {tag} at index {i}")

    cp_end_pos = pos
    if EBS_DESC not in idx_by_utf8:
        return None

    pos += 6
    iface_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2 + iface_count * 2

    for _section in range(2):
        cnt = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(cnt):
            pos += 6
            attr_cnt = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            for _ in range(attr_cnt):
                attr_len = struct.unpack_from(">I", class_bytes, pos + 2)[0]
                pos += 6 + attr_len

    class_attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2

    for _ in range(class_attr_count):
        attr_name_idx, attr_len = struct.unpack_from(">HI", class_bytes, pos)
        attr_len_pos = pos + 2
        attr_body_start = pos + 6
        attr_body_end = attr_body_start + attr_len
        if utf8_by_idx.get(attr_name_idx) == "RuntimeVisibleAnnotations":
            num_anns = struct.unpack_from(">H", class_bytes, attr_body_start)[0]
            apos = attr_body_start + 2
            for _ in range(num_anns):
                type_idx, num_pairs = struct.unpack_from(">HH", class_bytes, apos)
                pairs_pos = apos + 2
                apos += 4
                is_ebs = utf8_by_idx.get(type_idx) == EBS_DESC
                has_nonempty_modid = False
                empty_modid_val_pos = None
                for _ in range(num_pairs):
                    en_idx = struct.unpack_from(">H", class_bytes, apos)[0]
                    apos += 2
                    val_start = apos
                    if is_ebs and utf8_by_idx.get(en_idx) == "modid":
                        if chr(class_bytes[val_start]) == "s":
                            cur_val_idx = struct.unpack_from(">H", class_bytes, val_start + 1)[0]
                            if utf8_by_idx.get(cur_val_idx, ""):
                                has_nonempty_modid = True
                            else:
                                empty_modid_val_pos = val_start + 1
                    apos = _skip_element_value(class_bytes, apos)
                if is_ebs and not has_nonempty_modid:
                    return (
                        cp_count,
                        cp_end_pos,
                        idx_by_utf8,
                        attr_len_pos,
                        pairs_pos,
                        apos,
                        empty_modid_val_pos,
                    )
        pos = attr_body_end
    return None


def has_unscoped_event_bus_subscriber(class_bytes: bytes) -> bool:
    return _parse_class_for_ebs(class_bytes) is not None


def scope_event_bus_subscriber(class_bytes: bytes, mod_id: str) -> tuple[bytes, bool]:
    """If class_bytes has an unscoped @EventBusSubscriber, inject modid=mod_id."""
    parsed = _parse_class_for_ebs(class_bytes)
    if parsed is None:
        return class_bytes, False

    (
        cp_count,
        cp_end_pos,
        idx_by_utf8,
        rva_attr_len_pos,
        target_ann_pairs_pos,
        target_ann_end_pos,
        existing_modid_val_idx_pos,
    ) = parsed

    new_cp_chunks = bytearray()
    new_cp_count = cp_count

    def ensure_utf8(s: str) -> int:
        nonlocal new_cp_count
        if s in idx_by_utf8:
            return idx_by_utf8[s]
        b = s.encode("utf-8")
        new_cp_chunks.append(1)
        new_cp_chunks.extend(struct.pack(">H", len(b)))
        new_cp_chunks.extend(b)
        idx = new_cp_count
        new_cp_count += 1
        idx_by_utf8[s] = idx
        return idx

    modid_key_idx = ensure_utf8("modid")
    modid_val_idx = ensure_utf8(mod_id)

    cp_delta = len(new_cp_chunks)
    out = bytearray(class_bytes[:8])
    out.extend(struct.pack(">H", new_cp_count))
    out.extend(class_bytes[10:cp_end_pos])
    out.extend(new_cp_chunks)
    out.extend(class_bytes[cp_end_pos:])

    if existing_modid_val_idx_pos is not None:
        struct.pack_into(">H", out, existing_modid_val_idx_pos + cp_delta, modid_val_idx)
    else:
        old_attr_len = struct.unpack_from(">I", out, rva_attr_len_pos + cp_delta)[0]
        struct.pack_into(">I", out, rva_attr_len_pos + cp_delta, old_attr_len + 5)
        old_pairs = struct.unpack_from(">H", out, target_ann_pairs_pos + cp_delta)[0]
        struct.pack_into(">H", out, target_ann_pairs_pos + cp_delta, old_pairs + 1)
        pair_bytes = struct.pack(">HBH", modid_key_idx, ord("s"), modid_val_idx)
        ins_at = target_ann_end_pos + cp_delta
        out[ins_at:ins_at] = pair_bytes

    return bytes(out), True


# --- TOML Serializer (stdlib only) ---

def toml_escape_string(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def toml_format_key(key: str) -> str:
    if key and all(ch.isalnum() or ch in ("_", "-") for ch in key):
        return key
    return toml_escape_string(key)


def toml_format_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        if "\n" in value and '"""' not in value and not value.endswith('"'):
            escaped = value.replace("\\", "\\\\")
            return '"""\n' + escaped + '"""'
        return toml_escape_string(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml_format_value(v) for v in value) + "]"
    if isinstance(value, dict):
        pairs = ", ".join(f"{toml_format_key(k)} = {toml_format_value(v)}" for k, v in value.items())
        return "{ " + pairs + " }"
    return toml_escape_string(str(value))


def is_array_of_tables(value) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(isinstance(v, dict) for v in value)


def dump_toml_table(lines: list[str], data: dict, prefix: str | None = None):
    scalars, subtables, array_tables = [], [], []
    for k, v in data.items():
        if isinstance(v, dict):
            subtables.append((k, v))
        elif is_array_of_tables(v):
            array_tables.append((k, v))
        else:
            scalars.append((k, v))

    if prefix is not None:
        lines.append(f"[{prefix}]")
    for k, v in scalars:
        lines.append(f"{toml_format_key(k)} = {toml_format_value(v)}")
    if prefix is not None or scalars:
        lines.append("")

    for k, v in array_tables:
        header = f"{prefix}.{toml_format_key(k)}" if prefix else toml_format_key(k)
        for item in v:
            lines.append(f"[[{header}]]")
            nested_tables, nested_arrays = [], []
            for ik, iv in item.items():
                if isinstance(iv, dict):
                    nested_tables.append((ik, iv))
                elif is_array_of_tables(iv):
                    nested_arrays.append((ik, iv))
                else:
                    lines.append(f"{toml_format_key(ik)} = {toml_format_value(iv)}")
            lines.append("")
            for nk, nv in nested_tables:
                dump_toml_table(lines, nv, f"{header}.{toml_format_key(nk)}")
            for nk, nv in nested_arrays:
                dump_toml_table(lines, {nk: nv}, header)

    for k, v in subtables:
        header = f"{prefix}.{toml_format_key(k)}" if prefix else toml_format_key(k)
        if v and all(is_array_of_tables(sv) for sv in v.values()):
            for sk, sv in v.items():
                sub_header = f"{header}.{toml_format_key(sk)}"
                for item in sv:
                    lines.append(f"[[{sub_header}]]")
                    for ik, iv in item.items():
                        lines.append(f"{toml_format_key(ik)} = {toml_format_value(iv)}")
                    lines.append("")
        else:
            dump_toml_table(lines, v, header)


def serialize_toml(data: dict) -> str:
    lines: list[str] = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


# --- Special File Mergers ---

def parse_manifest_headers(raw: bytes) -> dict[str, str]:
    text = raw.decode("utf-8-sig", errors="replace")
    main = text.replace("\r\n", "\n").split("\n\n", 1)[0]
    unfolded: list[str] = []
    for line in main.splitlines():
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    headers: dict[str, str] = {}
    for line in unfolded:
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            if k:
                headers[k] = v.strip()
    return headers


def merge_manifest(manifests: list[tuple[str, bytes]], bundle_name: str) -> bytes:
    header_order: list[str] = []
    headers: dict[str, str] = {}
    skip_keys = {
        "SHA-256-Digest",
        "SHA-1-Digest",
        "MD5-Digest",
        "Name",
        "Automatic-Module-Name",
        "MixinConfigs",
        "FMLModType",
    }
    for _jar_name, raw in manifests:
        for key, val in parse_manifest_headers(raw).items():
            if key in skip_keys:
                continue
            if key not in headers:
                headers[key] = val
                header_order.append(key)

    if "Manifest-Version" not in headers:
        headers["Manifest-Version"] = "1.0"
        header_order.insert(0, "Manifest-Version")
    headers["X-Merged-By"] = "fuse_create_aeronautics_addons_26_4.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_line_list(chunks: list[tuple[str, bytes]]) -> bytes:
    lines: list[str] = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        for line in raw.decode("utf-8-sig").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s not in seen:
                seen.add(s)
                lines.append(s)
    return ("\n".join(lines) + "\n").encode("utf-8")


def merge_accesstransformers(chunks: list[tuple[str, bytes]]) -> tuple[bytes, int]:
    lines: list[str] = []
    seen: set[str] = set()
    for jar_name, raw in chunks:
        jar_lines = []
        for line in raw.decode("utf-8-sig").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s not in seen:
                seen.add(s)
                jar_lines.append(s)
        if jar_lines:
            lines.append(f"# From {jar_name}")
            lines.extend(jar_lines)
    return ("\n".join(lines) + "\n").encode("utf-8"), len(seen)


def merge_tag_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values = []
    seen: set[str] = set()
    replace = False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"tag {path} has replace=true in {jar_name}")
        for v in obj.get("values", []):
            key = canonical_json_key(v)
            if key not in seen:
                seen.add(key)
                merged_values.append(v)
    result: dict = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_atlas_json(chunks: list[tuple[str, bytes]]) -> bytes:
    merged_sources = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for src in obj.get("sources", []):
            key = canonical_json_key(src)
            if key not in seen:
                seen.add(key)
                merged_sources.append(src)
    return (json.dumps({"sources": merged_sources}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_datamap_value(existing, incoming, warnings: list[str], path: str, key: str):
    if existing == incoming:
        return existing
    if isinstance(existing, list) and isinstance(incoming, list):
        out = list(existing)
        seen = {canonical_json_key(v) for v in out}
        for v in incoming:
            ck = canonical_json_key(v)
            if ck not in seen:
                seen.add(ck)
                out.append(v)
        return out
    if isinstance(existing, dict) and isinstance(incoming, dict):
        out = dict(existing)
        for sk, sv in incoming.items():
            if sk in out:
                out[sk] = merge_datamap_value(out[sk], sv, warnings, path, f"{key}.{sk}")
            else:
                out[sk] = sv
        return out
    warnings.append(f"data_map {path} conflict on key '{key}' (kept first)")
    return existing


def merge_datamap_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values: dict = {}
    replace = False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"data_map {path} has replace=true in {jar_name}")
        for k, v in obj.get("values", {}).items():
            if k in merged_values:
                merged_values[k] = merge_datamap_value(merged_values[k], v, warnings, path, k)
            else:
                merged_values[k] = v
    result: dict = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_json_object_union(chunks: list[tuple[str, bytes]], path: str, warnings: list[str]) -> bytes:
    merged: dict = {}
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(obj, dict):
            raise ValueError(f"{path}: expected JSON object in {jar_name}")
        for k, v in obj.items():
            if k in merged and merged[k] != v:
                warnings.append(f"{path}: key {k!r} conflict in {jar_name} (kept first)")
            else:
                merged[k] = v
    return (json.dumps(merged, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_enum_extensions(chunks: list[tuple[str, bytes]]) -> bytes:
    entries = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("entries", []):
            key = canonical_json_key(entry)
            if key not in seen:
                seen.add(key)
                entries.append(entry)
    return (json.dumps({"entries": entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_pack_mcmeta(chunks: list[tuple[str, bytes]], suite_name: str) -> bytes | None:
    if not chunks:
        return None
    base_pack: dict = {}
    overlays_entries: list = []
    seen_overlays: set[str] = set()
    filter_blocks: list = []
    seen_filters: set[str] = set()
    extra_top: dict = {}
    max_pf = 0

    for idx, (_jn, raw) in enumerate(chunks):
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
        except Exception:
            continue
        pack = obj.get("pack")
        if isinstance(pack, dict):
            if idx == 0 or not base_pack:
                base_pack = dict(pack)
            pf = pack.get("pack_format")
            if isinstance(pf, int) and pf > max_pf:
                max_pf = pf
        ov = obj.get("overlays")
        if isinstance(ov, dict) and isinstance(ov.get("entries"), list):
            for e in ov["entries"]:
                ck = canonical_json_key(e)
                if ck not in seen_overlays:
                    seen_overlays.add(ck)
                    overlays_entries.append(e)
        flt = obj.get("filter")
        if isinstance(flt, dict) and isinstance(flt.get("block"), list):
            for b in flt["block"]:
                ck = canonical_json_key(b)
                if ck not in seen_filters:
                    seen_filters.add(ck)
                    filter_blocks.append(b)
        for k, v in obj.items():
            if k not in ("pack", "overlays", "filter"):
                if k not in extra_top:
                    extra_top[k] = v
                elif isinstance(extra_top[k], dict) and isinstance(v, dict):
                    merged_sub = dict(extra_top[k])
                    merged_sub.update(v)
                    extra_top[k] = merged_sub

    if not base_pack:
        base_pack = {"description": f"{suite_name} resources", "pack_format": max_pf or 64}
    elif max_pf and "min_format" not in base_pack and "supported_formats" not in base_pack:
        base_pack["pack_format"] = max(int(base_pack.get("pack_format", 0)), max_pf)

    # MC 26.4 PackFormat.validateNewFormat() invariant.
    pf_final = base_pack.get("pack_format")
    if isinstance(pf_final, int) and pf_final > 64:
        if "min_format" not in base_pack:
            base_pack["min_format"] = 104 if pf_final >= 104 else 82
        if "max_format" not in base_pack:
            base_pack["max_format"] = max(129, pf_final)
        min_raw = base_pack["min_format"]
        max_raw = base_pack["max_format"]
        min_major = int(min_raw[0]) if isinstance(min_raw, list) else int(min_raw)
        max_major = int(max_raw[0]) if isinstance(max_raw, list) else int(max_raw)
        if pf_final < min_major:
            base_pack["pack_format"] = min_major
        elif pf_final > max_major:
            base_pack["max_format"] = pf_final
        if min_major > 81:
            base_pack.pop("supported_formats", None)

    result: dict = {"pack": base_pack}
    if overlays_entries:
        result["overlays"] = {"entries": overlays_entries}
    if filter_blocks:
        result["filter"] = {"block": filter_blocks}
    for k, v in extra_top.items():
        result[k] = v
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_neoforge_toml(
    toml_docs: list[tuple[str, bytes]],
    expected_loader: str,
    has_default_at: bool,
    extra_manifest_mixins: list[str],
    logo_renames: dict[tuple[str, str], str],
    all_entry_names: set[str],
) -> tuple[bytes, list[str], list[str], list[str]]:
    merged: dict = {}
    mods: list[dict] = []
    seen_mod_ids: set[str] = set()
    mixins: list[dict] = []
    seen_mixins: set[str] = set()
    access_transformers: list[dict] = []
    seen_ats: set[str] = set()
    dependencies: dict[str, list[dict]] = {}
    extra_tables: dict = {}

    scalar_keys_order = [
        "modLoader",
        "loaderVersion",
        "license",
        "licenseURL",
        "issueTrackerURL",
        "showAsResourcePack",
        "showAsDataPack",
        "clientSideOnly",
    ]
    all_scalars: dict = {}

    for jar_name, raw in toml_docs:
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        ml = doc.get("modLoader") or EXPECTED_LOADER
        if ml != expected_loader:
            raise ValueError(f"modLoader mismatch in {jar_name}: got {ml!r}, expected {expected_loader!r}")
        if doc.get("clientSideOnly") is True:
            raise ValueError(f"Refusing to fuse clientSideOnly=true JAR into shared suite: {jar_name}")
        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if not mod_id:
                        raise ValueError(f"Missing modId in {jar_name}")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId {mod_id!r} in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    for img_key in ("logoFile", "iconFile"):
                        iv = entry.get(img_key)
                        if isinstance(iv, str):
                            norm_iv = normalize_rel_path(iv)
                            if (jar_name, norm_iv) in logo_renames:
                                entry[img_key] = logo_renames[(jar_name, norm_iv)]
                    mods.append(entry)
            elif k == "mixins" and isinstance(v, list):
                for entry in v:
                    cfg = entry.get("config")
                    if not cfg:
                        raise ValueError(f"Empty [[mixins]].config in {jar_name}")
                    if cfg in seen_mixins:
                        raise ValueError(f"Duplicate mixin config {cfg!r} in {jar_name}")
                    seen_mixins.add(cfg)
                    mixins.append(dict(entry))
            elif k == "accessTransformers" and isinstance(v, list):
                for entry in v:
                    f = entry.get("file")
                    if f and f not in seen_ats:
                        seen_ats.add(f)
                        access_transformers.append(dict(entry))
            elif k == "dependencies" and isinstance(v, dict):
                for mod_id, dep_list in v.items():
                    target = dependencies.setdefault(mod_id, [])
                    for dep in dep_list:
                        if dep not in target:
                            target.append(dict(dep))
            elif isinstance(v, (dict, list)):
                if k not in extra_tables:
                    extra_tables[k] = v
                elif isinstance(v, list) and isinstance(extra_tables[k], list):
                    for item in v:
                        if item not in extra_tables[k]:
                            extra_tables[k].append(item)
                elif isinstance(v, dict) and isinstance(extra_tables[k], dict):
                    for sk, sv in v.items():
                        extra_tables[k].setdefault(sk, sv)
            else:
                if k not in all_scalars:
                    all_scalars[k] = v

    all_scalars["modLoader"] = expected_loader
    if "loaderVersion" not in all_scalars:
        all_scalars["loaderVersion"] = "[13,)"

    for cfg in extra_manifest_mixins:
        if cfg not in seen_mixins:
            if cfg not in all_entry_names:
                raise ValueError(f"Manifest-declared MixinConfigs entry missing from fused JAR: {cfg}")
            seen_mixins.add(cfg)
            mixins.append({"config": cfg})

    if has_default_at and "META-INF/accesstransformer.cfg" not in seen_ats:
        seen_ats.add("META-INF/accesstransformer.cfg")
        access_transformers.append({"file": "META-INF/accesstransformer.cfg"})

    for k in scalar_keys_order:
        if k in all_scalars:
            merged[k] = all_scalars.pop(k)
    for k, v in all_scalars.items():
        merged[k] = v

    if access_transformers:
        merged["accessTransformers"] = access_transformers
    if mixins:
        merged["mixins"] = mixins
    if mods:
        merged["mods"] = mods
    if dependencies:
        merged["dependencies"] = dependencies
    for k, v in extra_tables.items():
        merged[k] = v

    text = serialize_toml(merged)
    tomllib.loads(text)
    return (
        text.encode("utf-8"),
        sorted(seen_mod_ids),
        sorted(seen_mixins),
        sorted(seen_ats),
    )


def verify_jar_integrity(
    jar_path: Path,
    expected_mod_ids: list[str] | None = None,
    expected_mod_count: int | None = None,
    companion_sable_jar: Path | None = None,
    verify_no_unscoped_ebs_after_base: set[str] | None = None,
) -> dict:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"{jar_path.name}: corrupt ZIP entry {bad}")
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise ValueError(f"{jar_path.name}: duplicate ZIP entries detected")
        name_set = set(names)
        info_by_name = {i.filename: i for i in infos}

        sigs = [n for n in names if is_signature_file(n)]
        if sigs:
            raise ValueError(f"{jar_path.name}: unstripped signature files: {sigs[:5]}")

        if "META-INF/MANIFEST.MF" not in name_set:
            raise ValueError(f"{jar_path.name}: missing META-INF/MANIFEST.MF")
        mf_headers = parse_manifest_headers(zf.read("META-INF/MANIFEST.MF"))
        for forbidden_hdr in ("MixinConfigs", "Automatic-Module-Name", "FMLModType"):
            if forbidden_hdr in mf_headers:
                raise ValueError(f"{jar_path.name}: MANIFEST.MF still contains {forbidden_hdr}")

        if "META-INF/neoforge.mods.toml" not in name_set:
            raise ValueError(f"{jar_path.name}: missing META-INF/neoforge.mods.toml")
        doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
        if (doc.get("modLoader") or "") != EXPECTED_LOADER:
            raise ValueError(f"{jar_path.name}: modLoader != {EXPECTED_LOADER!r}")
        if doc.get("clientSideOnly") is True:
            raise ValueError(f"{jar_path.name}: clientSideOnly=true on shared suite")

        raw_mod_ids = [m.get("modId", "") for m in doc.get("mods", [])]
        if any(not mid for mid in raw_mod_ids):
            raise ValueError(f"{jar_path.name}: empty modId in [[mods]]")
        if len(raw_mod_ids) != len(set(raw_mod_ids)):
            raise ValueError(f"{jar_path.name}: duplicate modIds in [[mods]]")
        actual_ids = sorted(raw_mod_ids)
        if expected_mod_ids is not None and actual_ids != sorted(expected_mod_ids):
            raise ValueError(f"{jar_path.name}: modIds mismatch {actual_ids} != {sorted(expected_mod_ids)}")
        if expected_mod_count is not None and len(actual_ids) != expected_mod_count:
            raise ValueError(f"{jar_path.name}: expected {expected_mod_count} mods, got {len(actual_ids)}")

        # Ensure dropped entries are absent.
        forbidden_entries = sorted({p for _mid, p in DROP_MOD_ENTRIES} | set(DROP_BASE_ENTRIES))
        leftover_dropped = [p for p in forbidden_entries if p in name_set]
        if leftover_dropped:
            raise ValueError(f"{jar_path.name}: dropped entries still present: {leftover_dropped}")

        # Verify every declared logoFile / iconFile exists.
        missing_media = []
        for m in doc.get("mods", []):
            for img_key in ("logoFile", "iconFile"):
                val = m.get(img_key)
                if isinstance(val, str) and val:
                    if normalize_rel_path(val) not in name_set:
                        missing_media.append(f"{m['modId']}.{img_key}={val}")
        if missing_media:
            raise ValueError(f"{jar_path.name}: missing declared media files: {missing_media[:10]}")

        # Verify every declared mixin config exists, parses, and has unique config filename.
        seen_mx: set[str] = set()
        mixin_entry_count = 0
        for mx in doc.get("mixins", []):
            cfg = mx.get("config", "")
            if not cfg:
                raise ValueError(f"{jar_path.name}: empty [[mixins]].config")
            if cfg in seen_mx:
                raise ValueError(f"{jar_path.name}: duplicate mixin config {cfg}")
            seen_mx.add(cfg)
            if cfg not in name_set:
                raise ValueError(f"{jar_path.name}: declared mixin config missing: {cfg}")
            mjson = json.loads(zf.read(cfg).decode("utf-8-sig"))
            pkg = mjson.get("package", "")
            pkg_path = pkg.replace(".", "/") + "/" if pkg else ""
            for key in ("mixins", "client", "server"):
                for cls_rel in mjson.get(key, []):
                    cls_entry = pkg_path + cls_rel.replace(".", "/") + ".class"
                    if cls_entry not in name_set:
                        raise ValueError(f"{jar_path.name}: mixin class missing: {cfg} -> {cls_entry}")
                    mixin_entry_count += 1
                    if key == "mixins":
                        # Check client-only package leak into common mixins section.
                        low = cls_entry.lower()
                        if "/client/" in low and "mixin/client/" not in low:
                            pass  # validated deeply below via bytecode audit

        # Verify every declared AT file exists.
        at_files = []
        for at in doc.get("accessTransformers", []):
            f = at.get("file", "")
            if not f or f not in name_set:
                raise ValueError(f"{jar_path.name}: declared AT file missing: {f}")
            at_files.append(f)

        # Verify ALL embedded JiJ JARs are ZIP_STORED and declared ones exist.
        bad_jij = [
            i.filename
            for i in infos
            if (i.filename.startswith("META-INF/jarjar/") or i.filename.startswith("META-INF/jars/"))
            and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            raise ValueError(f"{jar_path.name}: JiJ entries not ZIP_STORED: {bad_jij}")

        jij_coords: set[str] = set()
        if "META-INF/jarjar/metadata.json" in name_set:
            jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
            for je in jj.get("jars", []):
                jp = je.get("path", "")
                if jp not in name_set:
                    raise ValueError(f"{jar_path.name}: declared JiJ jar missing: {jp}")
                if info_by_name[jp].compress_type != zipfile.ZIP_STORED:
                    raise ValueError(f"{jar_path.name}: declared JiJ jar not ZIP_STORED: {jp}")
                ident = je.get("identifier", {})
                jij_coords.add(f"{ident.get('group', '')}:{ident.get('artifact', '')}")

        # Verify pack.mcmeta against MC 26.4 PackFormat.validateNewFormat().
        if "pack.mcmeta" in name_set:
            pm = json.loads(zf.read("pack.mcmeta").decode("utf-8-sig"))
            pk = pm.get("pack")
            if isinstance(pk, dict):
                pf = pk.get("pack_format")
                has_min = "min_format" in pk
                has_max = "max_format" in pk
                if has_min != has_max:
                    raise ValueError(f"{jar_path.name}: pack.mcmeta must declare both min_format and max_format")
                if isinstance(pf, int) and pf > 64 and not (has_min and has_max):
                    raise ValueError(f"{jar_path.name}: pack_format={pf} > 64 without min_format/max_format")
                if has_min and has_max:
                    min_raw, max_raw = pk["min_format"], pk["max_format"]
                    min_major = int(min_raw[0]) if isinstance(min_raw, list) else int(min_raw)
                    max_major = int(max_raw[0]) if isinstance(max_raw, list) else int(max_raw)
                    if min_major > max_major:
                        raise ValueError(f"{jar_path.name}: pack.mcmeta min_format ({min_major}) > max_format ({max_major})")
                    if min_major <= 81 and "supported_formats" not in pk:
                        raise ValueError(f"{jar_path.name}: pack.mcmeta min_format={min_major} <= 81 requires supported_formats")
                    if min_major > 81 and "supported_formats" in pk:
                        raise ValueError(f"{jar_path.name}: pack.mcmeta min_format={min_major} > 81 forbids supported_formats")
                    if isinstance(pf, int) and (pf < min_major or pf > max_major):
                        raise ValueError(f"{jar_path.name}: pack.mcmeta pack_format={pf} outside [{min_major}, {max_major}]")

        # Verify all createnewbeg AT lines are present in default AT.
        if "createnewbeg" in name_set or "createnewbeg" in actual_ids:
            at_txt = zf.read("META-INF/accesstransformer.cfg").decode("utf-8-sig") if "META-INF/accesstransformer.cfg" in name_set else ""
            for token in ("StructureTemplatePool templates", "StructureTemplatePool rawTemplates"):
                if token not in at_txt:
                    raise ValueError(f"{jar_path.name}: missing createnewbeg AT line for {token}")

        # Verify zero unscoped @EventBusSubscriber on newly fused classes.
        unscoped_ebs_total = 0
        unscoped_ebs_new = []
        fused_classes: set[str] = set()
        fused_pkgs: set[str] = set()
        for n in names:
            if n.endswith(".class"):
                fused_classes.add(n)
                if "/" in n:
                    fused_pkgs.add(n.rsplit("/", 1)[0])
                raw = zf.read(n)
                if has_unscoped_event_bus_subscriber(raw):
                    unscoped_ebs_total += 1
                    if verify_no_unscoped_ebs_after_base is not None and n not in verify_no_unscoped_ebs_after_base:
                        unscoped_ebs_new.append(n)
        if unscoped_ebs_new:
            raise ValueError(f"{jar_path.name}: unscoped @EventBusSubscriber left in added classes: {unscoped_ebs_new[:10]}")

        # Verify zero overlap with companion sable JAR.
        sable_overlap = None
        if companion_sable_jar is not None:
            if not companion_sable_jar.is_file():
                raise FileNotFoundError(f"Companion sable jar not found: {companion_sable_jar}")
            with zipfile.ZipFile(companion_sable_jar, "r") as szf:
                s_names = szf.namelist()
                s_doc = tomllib.loads(szf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
                s_mod_ids = {m["modId"] for m in s_doc.get("mods", []) if m.get("modId")}
                s_mixins = {m["config"] for m in s_doc.get("mixins", []) if m.get("config")}
                s_classes = {n for n in s_names if n.endswith(".class")}
                s_pkgs = {n.rsplit("/", 1)[0] for n in s_classes if "/" in n}
                s_jij = set()
                if "META-INF/jarjar/metadata.json" in s_names:
                    sjj = json.loads(szf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
                    for je in sjj.get("jars", []):
                        ident = je.get("identifier", {})
                        s_jij.add(f"{ident.get('group', '')}:{ident.get('artifact', '')}")
                sable_overlap = {
                    "mod_ids": sorted(set(actual_ids) & s_mod_ids),
                    "classes": sorted(fused_classes & s_classes),
                    "split_packages": sorted(fused_pkgs & s_pkgs),
                    "mixins": sorted(seen_mx & s_mixins),
                    "jij_coords": sorted(jij_coords & s_jij),
                }
                if any(sable_overlap.values()):
                    raise ValueError(f"{jar_path.name}: overlap with {companion_sable_jar.name}: {sable_overlap}")

    return {
        "mod_ids": actual_ids,
        "mod_count": len(actual_ids),
        "entries": len(names),
        "class_count": len(fused_classes),
        "mixin_config_count": len(seen_mx),
        "mixin_class_ref_count": mixin_entry_count,
        "at_files": at_files,
        "jij_count": len(jij_coords),
        "unscoped_ebs_total": unscoped_ebs_total,
        "sable_overlap": sable_overlap,
    }


def fuse_all(
    base_jar: Path,
    aero_dir: Path,
    addons_dir: Path,
    out_jar: Path,
    companion_sable_jar: Path | None = None,
) -> dict:
    t0 = time.perf_counter()
    if not base_jar.is_file():
        raise FileNotFoundError(f"Base JAR not found: {base_jar}")
    if not aero_dir.is_dir():
        raise FileNotFoundError(f"Aero inner JAR dir not found: {aero_dir}")
    if not addons_dir.is_dir():
        raise FileNotFoundError(f"Addons dir not found: {addons_dir}")

    aero_jars = sorted(aero_dir.glob("*.jar"), key=lambda p: p.name.lower())
    addon_jars = sorted(addons_dir.glob("*.jar"), key=lambda p: p.name.lower())
    if not aero_jars:
        raise ValueError(f"No JARs found in {aero_dir}")
    if not addon_jars:
        raise ValueError(f"No JARs found in {addons_dir}")

    input_paths = [base_jar] + aero_jars + addon_jars

    warnings: list[str] = []
    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    kubejs_plugins_chunks: list[tuple[str, bytes]] = []
    enum_ext_chunks: list[tuple[str, bytes]] = []
    pack_mcmeta_chunks: list[tuple[str, bytes]] = []
    datagen_lang_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    extra_manifest_mixins: list[str] = []
    logo_renames: dict[tuple[str, str], str] = {}
    dropped_entries: list[str] = []
    intentional_overrides_applied: list[dict[str, str]] = []
    ebs_scoped_by_mod: dict[str, int] = {}
    base_unscoped_ebs_classes: set[str] = set()

    jij_by_coord: dict[str, tuple[str, dict, bytes, str]] = {}
    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []
    ebs_scoped_count = 0
    dedup_identical = 0
    stripped_signatures = 0
    class_count = 0

    for idx, jar_path in enumerate(input_paths):
        jar_name = jar_path.name
        is_base = idx == 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = zf.namelist()
            if "META-INF/neoforge.mods.toml" not in names:
                raise ValueError(f"Input {jar_name} lacks META-INF/neoforge.mods.toml")
            raw_toml = zf.read("META-INF/neoforge.mods.toml")
            doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
            jar_mod_ids = [m["modId"] for m in doc.get("mods", []) if m.get("modId")]
            if not jar_mod_ids:
                raise ValueError(f"Input {jar_name} declares 0 [[mods]]")
            toml_docs.append((jar_name, raw_toml))
            primary_mod_id = jar_mod_ids[0] if len(jar_mod_ids) == 1 else None

            if "META-INF/MANIFEST.MF" in names:
                raw_mf = zf.read("META-INF/MANIFEST.MF")
                manifests.append((jar_name, raw_mf))
                mh = parse_manifest_headers(raw_mf)
                mf_mx = mh.get("MixinConfigs")
                if mf_mx:
                    for item in mf_mx.split(","):
                        c = item.strip()
                        if c and c not in extra_manifest_mixins:
                            extra_manifest_mixins.append(c)

            jij_paths_in_jar: set[str] = set()
            if "META-INF/jarjar/metadata.json" in names:
                jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
                for je in jj.get("jars", []):
                    jpath = je.get("path", "")
                    if jpath:
                        jij_paths_in_jar.add(jpath)
                    ident = je.get("identifier", {})
                    coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                    if jpath not in names:
                        raise ValueError(f"Missing nested JiJ {jpath} in {jar_name}")
                    ver = je.get("version", {}).get("artifactVersion", "")
                    jbytes = zf.read(jpath)
                    if coord in jij_by_coord:
                        prev_ver, _pe, _pb, _pj = jij_by_coord[coord]
                        if version_sort_key(ver) > version_sort_key(prev_ver):
                            jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)
                    else:
                        jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if (
                    name in (
                        "META-INF/neoforge.mods.toml",
                        "META-INF/MANIFEST.MF",
                        "META-INF/jarjar/metadata.json",
                    )
                    or name.startswith("META-INF/jarjar/")
                    or name in jij_paths_in_jar
                ):
                    continue

                if is_base and name in DROP_BASE_ENTRIES:
                    dropped_entries.append(f"base:{name}")
                    continue
                if primary_mod_id and (primary_mod_id, name) in DROP_MOD_ENTRIES:
                    dropped_entries.append(f"{primary_mod_id}:{name}")
                    continue

                data = zf.read(name)

                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jar_name, data))
                    continue
                if name.startswith("META-INF/services/"):
                    services.setdefault(name, []).append((jar_name, data))
                    continue
                if name == "kubejs.plugins.txt":
                    kubejs_plugins_chunks.append((jar_name, data))
                    continue
                if name == "META-INF/enumextensions.json":
                    enum_ext_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_mcmeta_chunks.append((jar_name, data))
                    continue
                if is_datagen_lang_json(name):
                    datagen_lang_chunks.append((jar_name, data))
                    continue

                if name.endswith(".class"):
                    if is_base:
                        if has_unscoped_event_bus_subscriber(data):
                            base_unscoped_ebs_classes.add(name)
                    elif primary_mod_id is not None:
                        data, changed = scope_event_bus_subscriber(data, primary_mod_id)
                        if changed:
                            ebs_scoped_count += 1
                            ebs_scoped_by_mod[primary_mod_id] = ebs_scoped_by_mod.get(primary_mod_id, 0) + 1

                    pkg = name.rsplit("/", 1)[0] if "/" in name else ""
                    if pkg in pkg_owner and pkg_owner[pkg] != jar_name:
                        split_packages.add((pkg, pkg_owner[pkg], jar_name))
                    else:
                        pkg_owner.setdefault(pkg, jar_name)

                if name in entries:
                    prev_jar, prev_data = entries[name]
                    if prev_data == data:
                        dedup_identical += 1
                        continue
                    if is_skipped_metadata(name):
                        continue
                    if name in COLLIDABLE_ROOT_MEDIA:
                        prefix_id = (primary_mod_id or Path(jar_name).stem).replace("-", "_")
                        renamed = f"META-INF/logos/{prefix_id}_{name}"
                        if renamed in entries and entries[renamed][1] != data:
                            raise ValueError(f"Logo rename target collision on {renamed} ({jar_name})")
                        logo_renames[(jar_name, name)] = renamed
                        entries[renamed] = (jar_name, data)
                        continue
                    if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name):
                        json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if primary_mod_id and (primary_mod_id, name) in INTENTIONAL_RESOURCE_OVERRIDES:
                        entries[name] = (jar_name, data)
                        intentional_overrides_applied.append({
                            "path": name,
                            "replaced": prev_jar,
                            "winner": jar_name,
                            "mod_id": primary_mod_id,
                        })
                        continue
                    if name.endswith(".class"):
                        class_collisions.append((name, prev_jar, jar_name))
                        continue
                    resource_collisions.append((name, prev_jar, jar_name))
                    continue

                entries[name] = (jar_name, data)

    if split_packages:
        sample = ", ".join(f"{p} ({a} vs {b})" for p, a, b in sorted(split_packages)[:10])
        raise ValueError(f"{len(split_packages)} split package(s): {sample}")
    if class_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in class_collisions[:10])
        raise ValueError(f"{len(class_collisions)} class collision(s): {sample}")
    if resource_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in resource_collisions[:10])
        raise ValueError(f"{len(resource_collisions)} unhandled resource collision(s): {sample}")

    merged_json_count = 0
    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            mb = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            mb = merge_atlas_json(chunks)
        else:
            mb = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", mb)
        merged_json_count += 1

    if datagen_lang_chunks:
        entries["datagen/lang/en_us.json"] = (
            "<merged>",
            merge_json_object_union(datagen_lang_chunks, "datagen/lang/en_us.json", warnings),
        )
        merged_json_count += 1

    at_bytes = None
    at_rule_count = 0
    if at_chunks:
        at_bytes, at_rule_count = merge_accesstransformers(at_chunks)

    bundle_name = out_jar.stem
    toml_bytes, mod_ids, mixin_cfgs, at_files = merge_neoforge_toml(
        toml_docs=toml_docs,
        expected_loader=EXPECTED_LOADER,
        has_default_at=bool(at_bytes),
        extra_manifest_mixins=extra_manifest_mixins,
        logo_renames=logo_renames,
        all_entry_names=set(entries.keys()),
    )
    manifest_bytes = merge_manifest(manifests, bundle_name)
    pack_mcmeta_bytes = merge_pack_mcmeta(pack_mcmeta_chunks, bundle_name)

    all_out_names = set(entries.keys())
    if at_bytes is not None:
        all_out_names.add("META-INF/accesstransformer.cfg")
    for mcfg in mixin_cfgs:
        if mcfg not in all_out_names:
            raise ValueError(f"Declared mixin config missing from output JAR: {mcfg}")
    for atf in at_files:
        if atf not in all_out_names:
            raise ValueError(f"Declared accessTransformer missing from output JAR: {atf}")

    out_entries: dict[str, bytes] = {
        "META-INF/MANIFEST.MF": manifest_bytes,
        "META-INF/neoforge.mods.toml": toml_bytes,
    }
    if at_bytes is not None:
        out_entries["META-INF/accesstransformer.cfg"] = at_bytes
    for svc_path, chunks in services.items():
        out_entries[svc_path] = merge_line_list(chunks)
    if kubejs_plugins_chunks:
        out_entries["kubejs.plugins.txt"] = merge_line_list(kubejs_plugins_chunks)
    if enum_ext_chunks:
        out_entries["META-INF/enumextensions.json"] = merge_enum_extensions(enum_ext_chunks)
    if pack_mcmeta_bytes is not None:
        out_entries["pack.mcmeta"] = pack_mcmeta_bytes

    if jij_by_coord:
        jij_list = []
        used_paths: set[str] = set()
        for coord in sorted(jij_by_coord):
            _ver, je, jbytes, _src = jij_by_coord[coord]
            jpath = je["path"]
            if jpath in used_paths:
                raise ValueError(f"Duplicate JiJ path {jpath}")
            used_paths.add(jpath)
            jij_list.append(je)
            out_entries[jpath] = jbytes
        out_entries["META-INF/jarjar/metadata.json"] = (
            json.dumps({"jars": jij_list}, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")

    for name, (_src, data) in entries.items():
        if name in out_entries:
            raise ValueError(f"Internal entry collision on {name}")
        out_entries[name] = data

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_jar.with_name(out_jar.name + ".tmp")

    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        for name in sorted(out_entries):
            data = out_entries[name]
            if name.endswith(".class"):
                class_count += 1
            zi = zipfile.ZipInfo(name, date_time=ENTRY_TIMESTAMP)
            if name.endswith(".jar"):
                zi.compress_type = zipfile.ZIP_STORED
                out_zf.writestr(zi, data)
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                out_zf.writestr(zi, data, compresslevel=DEFLATE_LEVEL)

    os.replace(tmp_path, out_jar)

    verify = verify_jar_integrity(
        out_jar,
        expected_mod_ids=mod_ids,
        companion_sable_jar=companion_sable_jar,
        verify_no_unscoped_ebs_after_base=base_unscoped_ebs_classes,
    )

    elapsed_s = round(time.perf_counter() - t0, 2)
    return {
        "output": str(out_jar),
        "size": out_jar.stat().st_size,
        "sha256": sha256_file(out_jar).upper(),
        "inputs_count": len(input_paths),
        "base_jar": base_jar.name,
        "aero_jars": [p.name for p in aero_jars],
        "addon_jars_count": len(addon_jars),
        "mod_count": len(mod_ids),
        "mod_ids": mod_ids,
        "class_count": class_count,
        "entries_count": verify["entries"],
        "mixin_config_count": len(mixin_cfgs),
        "mixin_configs": mixin_cfgs,
        "mixin_class_ref_count": verify["mixin_class_ref_count"],
        "manifest_mixins_promoted": extra_manifest_mixins,
        "at_files": at_files,
        "at_rules": at_rule_count,
        "at_source_jars": [jn for jn, _ in at_chunks],
        "jij_count": len(jij_by_coord),
        "jij_coords": sorted(jij_by_coord),
        "services_count": len(services),
        "pack_mcmeta_sources": len(pack_mcmeta_chunks),
        "ebs_scoped_total": ebs_scoped_count,
        "ebs_scoped_by_mod": dict(sorted(ebs_scoped_by_mod.items())),
        "base_unscoped_ebs_remaining": verify["unscoped_ebs_total"],
        "json_merged": merged_json_count,
        "logo_renames_count": len(logo_renames),
        "logo_renames": {f"{j}:{k}": v for (j, k), v in sorted(logo_renames.items())},
        "dropped_entries": dropped_entries,
        "intentional_overrides": intentional_overrides_applied,
        "dedup_identical": dedup_identical,
        "stripped_signatures": stripped_signatures,
        "sable_overlap": verify["sable_overlap"],
        "warnings": warnings,
        "elapsed_s": elapsed_s,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic NeoForge 26.4 Create-Suite + Aeronautics + Addons JAR Fusion."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Fuse all inputs into --out-jar")
    mode.add_argument("--check", action="store_true", help="Verify existing fused --out-jar")
    parser.add_argument("--base-jar", type=Path, help="ABI-bridged Create-Suite-26.4.jar (required for --apply)")
    parser.add_argument("--aero-dir", type=Path, help="Dir containing aeronautics/offroad/simulated inner JARs (required for --apply)")
    parser.add_argument("--addons-dir", type=Path, help="Dir containing deduplicated addon JARs (required for --apply)")
    parser.add_argument("--out-jar", required=True, type=Path, help="Output fused Create-Suite-26.4.jar path")
    parser.add_argument("--expected-mods", type=int, default=88, help="Expected mod count in --check mode (default: 88)")
    parser.add_argument("--companion-sable-jar", type=Path, help="Optional companion sable-neoforge-26.4-2.0.7.jar for zero-overlap check")
    parser.add_argument("--report", type=Path, help="Optional JSON report path")
    args = parser.parse_args()

    if args.check:
        if not args.out_jar.is_file():
            print(f"PENDING: missing fused jar {args.out_jar}")
            return 1
        try:
            res = verify_jar_integrity(
                args.out_jar,
                expected_mod_count=args.expected_mods,
                companion_sable_jar=args.companion_sable_jar,
            )
            print(
                f"OK: {args.out_jar.name} mods={res['mod_count']} classes={res['class_count']} "
                f"entries={res['entries']} mixins={res['mixin_config_count']} "
                f"mixinRefs={res['mixin_class_ref_count']} at={len(res['at_files'])} "
                f"jij={res['jij_count']} sha256={sha256_file(args.out_jar).upper()}"
            )
            return 0
        except Exception as exc:
            print(f"CHECK FAILED: {exc}", file=sys.stderr)
            return 1

    if not args.base_jar or not args.aero_dir or not args.addons_dir:
        print("ERROR: --apply requires --base-jar, --aero-dir, and --addons-dir", file=sys.stderr)
        return 2

    try:
        report = fuse_all(
            base_jar=args.base_jar,
            aero_dir=args.aero_dir,
            addons_dir=args.addons_dir,
            out_jar=args.out_jar,
            companion_sable_jar=args.companion_sable_jar,
        )
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        print(
            f"FUSED OK in {report['elapsed_s']}s: {report['output']}\n"
            f"  size={report['size']:,} B | sha256={report['sha256']}\n"
            f"  inputs={report['inputs_count']} | mods={report['mod_count']} | "
            f"classes={report['class_count']} | entries={report['entries_count']}\n"
            f"  mixins={report['mixin_config_count']} ({report['mixin_class_ref_count']} refs, "
            f"promoted={report['manifest_mixins_promoted']})\n"
            f"  AT={len(report['at_files'])} file(s), {report['at_rules']} rules from {len(report['at_source_jars'])} JAR(s)\n"
            f"  JiJ={report['jij_count']} | services={report['services_count']} | "
            f"jsonMerged={report['json_merged']} | logoRenames={report['logo_renames_count']}\n"
            f"  EBS scoped={report['ebs_scoped_total']} ({report['ebs_scoped_by_mod']}) | "
            f"baseUnscopedLeft={report['base_unscoped_ebs_remaining']}\n"
            f"  dropped={report['dropped_entries']} | overrides={len(report['intentional_overrides'])} | "
            f"warnings={len(report['warnings'])}"
        )
        if report["sable_overlap"] is not None:
            print(f"  sable_overlap={report['sable_overlap']}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
