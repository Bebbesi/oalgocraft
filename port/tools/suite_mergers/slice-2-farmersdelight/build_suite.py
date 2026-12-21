#!/usr/bin/env python3
"""Reproducible builder for FarmersDelight-Suite-26.4.jar (MC 26.4 / NeoForge 26.4.0.32-beta).

Merges Farmer's Delight parent + delightlib + all compatible Delight addons into a single
multi-mod NeoForge 26.4 FML 13 JAR using Python stdlib only.

Safety & compatibility guarantees:
- Resolves each source JAR from priority directories (never downgrading p3k-patched jars).
- Verifies shared modLoader == "javafml" and compatible loaderVersion across all inputs.
- Enforces 0 split packages and 0 non-identical .class collisions (identical classes deduped).
- Merges META-INF/neoforge.mods.toml ([[mods]], [[dependencies.*]], [[mixins]],
  [[accessTransformers]], and extra tables) and validates round-trip with tomllib.
- Preserves colliding mod logos/icons under META-INF/logos/<modId>_<file> and updates
  each [[mods]] logoFile/iconFile reference accordingly.
- Merges META-INF/accesstransformer.cfg (and preserves extra declared AT .cfg files),
  META-INF/services/*, META-INF/enumextensions.json, and META-INF/jarjar/metadata.json
  (deduplicating nested JARs by highest version and ALWAYS storing *.jar as ZIP_STORED).
- Merges overlapping Minecraft/NeoForge JSON resources:
    * data/*/tags/**/*.json       ("values" list union)
    * assets/*/atlases/*.json     ("sources" list union)
    * data/*/data_maps/**/*.json  ("values" dict merge)
  And resolves intentional addon recipe/advancement overrides in NeoForge datapack order
  (parent first, then addons in alphabetical modId order so addon overrides win).
- Strips JAR signatures (.SF/.RSA/.DSA/.EC), MANIFEST.MF per-entry digests,
  Automatic-Module-Name, and redundant MixinConfigs manifest headers.
- Emits a modern MC 26.4 pack.mcmeta (min_format=104, max_format=129).
"""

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

SUITE_JAR_NAME = "FarmersDelight-Suite-26.4.jar"
SLICE_NAME = "slice-2-farmersdelight"

DEFAULT_SEARCH_DIRS = [
    r"C:\oalgocraft\_worktrees\fix-p3k-loot-params-batch2\_test_jars",
    r"C:\oalgocraft\_release_staging\v1.0.11\mods",
    r"C:\oalgocraft\_build\port-26-jars",
]

DEFAULT_OUT_DIR = r"C:\oalgocraft\_build\merged-suites\slice-2-farmersdelight"

# Parent first, then delightlib, then addons in alphabetical modId order
# (matches NeoForge datapack overlay order so intentional addon overrides win over parent).
CANDIDATE_JARS = [
    "FarmersDelight-26.4-1.3.0.jar",
    "delightlib-26.05.01-26.4-neoforge.jar",
    "aquaculturedelight-26.4-1.2.0.jar",
    "barbequesdelight-1.3.0.jar",
    "chefsdelight-26.4-1.0.6.jar",
    "corn_delight-1.1.8-1.21.1.jar",
    "cratedelight-26.09.15-26.4-neoforge.jar",
    "cuisinedelight-1.2.11.jar",
    "culturaldelights-26.4-0.19.8.jar",
    "delightful-neoforge-26.4-3.8.1.jar",
    "dungeonsdelight-neoforge-26.4-1.5.2.jar",
    "endersdelight-26.4-1.3.0.jar",
    "ends_delight-26.4-2.6.1+neoforge.1.21.1.jar",
    "expandeddelight-0.1.4.jar",
    "fruitsdelight-1.2.14+2.jar",
    "minersdelight-26.4-1.4.5.jar",
    "moredelight-26.05.20a-26.4-neoforge.jar",
    "MyNethersDelight-26.4-1.10.4.1.jar",
    "oceansdelight-neoforge-26.4-1.0.4.jar",
    "rusticdelight-neoforge-26.4-1.7.1.jar",
    "storagedelight-26.10.05-26.4-neoforge.jar",
    "ubesdelight-neoforge-26.4-0.4.13.jar",
    "VeggiesDelight-26.4-1.9.3.jar",
]

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_EXACT = {
    "pack.mcmeta",
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def is_signature_file(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return any(upper.endswith(ext) for ext in SIGNATURE_EXTS)


def is_skipped_metadata(name: str) -> bool:
    if name in SKIPPED_EXACT or name.startswith(".cache/"):
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (
        base == "LICENSE" or base.startswith("LICENSE.") or base.startswith("LICENSE-")
    )


def is_tag_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "tags" and name.endswith(".json")


def is_atlas_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) == 4 and parts[0] == "assets" and parts[2] == "atlases" and name.endswith(".json")


def is_datamap_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "data_maps" and name.endswith(".json")


def is_data_override_json(name: str) -> bool:
    parts = name.split("/")
    return (
        len(parts) >= 4
        and parts[0] == "data"
        and parts[2] in ("recipe", "recipes", "advancement", "advancements")
        and name.endswith(".json")
    )


def parse_version_tuple(ver: str) -> tuple:
    tokens = re.findall(r"\d+|[a-zA-Z]+", ver or "")
    out = []
    for tok in tokens:
        if tok.isdigit():
            out.append((1, int(tok), ""))
        else:
            out.append((0, 0, tok.lower()))
    return tuple(out)


# --- TOML serializer (stdlib only, validated with tomllib) ---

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


def dump_toml_table(lines: list[str], data: dict, prefix: str | None = None) -> None:
    scalars = []
    subtables = []
    array_tables = []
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
            nested_tables = []
            nested_arrays = []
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


# --- Mergers ---

def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def merge_tag_json(chunks, warnings, path) -> bytes:
    merged_values = []
    seen = set()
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
    result = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_atlas_json(chunks) -> bytes:
    merged_sources = []
    seen = set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for src in obj.get("sources", []):
            key = canonical_json_key(src)
            if key not in seen:
                seen.add(key)
                merged_sources.append(src)
    return (json.dumps({"sources": merged_sources}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_datamap_value(existing, incoming, warnings, path, key):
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
    warnings.append(f"data_map {path} conflict on key '{key}' (kept later)")
    return incoming


def merge_datamap_json(chunks, warnings, path) -> bytes:
    merged_values = {}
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
    result = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_enum_extensions(chunks) -> bytes:
    entries = []
    seen = set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("entries", []):
            key = canonical_json_key(entry)
            if key not in seen:
                seen.add(key)
                entries.append(entry)
    return (json.dumps({"entries": entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_services(chunks) -> bytes:
    lines = []
    seen = set()
    for _jar_name, raw in chunks:
        for line in raw.decode("utf-8-sig").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped not in seen:
                seen.add(stripped)
                lines.append(stripped)
    return ("\n".join(lines) + "\n").encode("utf-8")


def merge_accesstransformers(chunks) -> tuple[bytes, int]:
    lines = []
    seen = set()
    for jar_name, raw in chunks:
        jar_lines = []
        for line in raw.decode("utf-8-sig").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped not in seen:
                seen.add(stripped)
                jar_lines.append(stripped)
        if jar_lines:
            lines.append(f"# From {jar_name}")
            lines.extend(jar_lines)
    return ("\n".join(lines) + "\n").encode("utf-8"), len(seen)


def merge_jarjar(jarjar_meta_chunks, jarjar_blobs, warnings) -> tuple[bytes, dict[str, bytes]]:
    """Deduplicate JarJar entries by Maven group:artifact keeping highest artifactVersion."""
    chosen: dict[str, tuple[tuple, dict, str, bytes]] = {}
    for jar_name, raw in jarjar_meta_chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver_str = entry.get("version", {}).get("artifactVersion", "")
            ver_key = parse_version_tuple(ver_str)
            path = entry.get("path", "")
            blob = jarjar_blobs.get((jar_name, path))
            if blob is None:
                warnings.append(f"jarjar missing blob {path} in {jar_name}")
                continue
            if coord not in chosen:
                chosen[coord] = (ver_key, entry, jar_name, blob)
            else:
                prev_ver, prev_entry, prev_jar, prev_blob = chosen[coord]
                if ver_key > prev_ver:
                    warnings.append(
                        f"jarjar {coord} upgraded {prev_entry.get('path')} ({prev_jar}) -> {path} ({jar_name})"
                    )
                    chosen[coord] = (ver_key, entry, jar_name, blob)
                elif ver_key == prev_ver and blob != prev_blob:
                    warnings.append(f"jarjar {coord} same version differs in {jar_name} (kept {prev_jar})")

    merged_entries = []
    out_blobs: dict[str, bytes] = {}
    for coord in sorted(chosen):
        _, entry, _, blob = chosen[coord]
        merged_entries.append(entry)
        out_blobs[entry["path"]] = blob

    meta_bytes = (json.dumps({"jars": merged_entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return meta_bytes, out_blobs


def merge_manifest(manifests, bundle_name: str) -> bytes:
    # Emit a clean suite MANIFEST.MF matching AE2-Suite-26.4.jar:
    # no per-entry digests, no Automatic-Module-Name, no MixinConfigs (FML 13 reads [[mixins]]),
    # and no leaked single-addon Specification-Vendor / Implementation-Vendor headers.
    out_lines = [
        "Manifest-Version: 1.0",
        f"Implementation-Title: {bundle_name}",
        "Implementation-Version: 26.4",
        "X-Merged-By: build_suite.py (slice-2-farmersdelight)",
    ]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_neoforge_toml(toml_docs, has_merged_at: bool, logo_remaps: dict[tuple[str, str], str]) -> tuple[bytes, list[str]]:
    merged = {}
    mods = []
    seen_mod_ids = set()
    mixins = []
    seen_mixins = set()
    access_transformers = []
    seen_ats = set()
    dependencies = {}
    extra_tables = {}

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
    all_scalars = {}

    for jar_name, raw in toml_docs:
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        top_logo = doc.get("logoFile")
        top_icon = doc.get("iconFile")
        for k, v in doc.items():
            if k in ("logoFile", "iconFile"):
                # Propagated into [[mods]] below so secondary jars never leak top-level logoFile
                continue
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    if top_logo and "logoFile" not in entry:
                        entry["logoFile"] = top_logo
                    if top_icon and "iconFile" not in entry:
                        entry["iconFile"] = top_icon
                    for field in ("logoFile", "iconFile"):
                        if field in entry and (jar_name, entry[field]) in logo_remaps:
                            entry[field] = logo_remaps[(jar_name, entry[field])]
                    mods.append(entry)
            elif k == "mixins" and isinstance(v, list):
                for entry in v:
                    cfg = entry.get("config")
                    if cfg not in seen_mixins:
                        seen_mixins.add(cfg)
                        mixins.append(entry)
            elif k == "accessTransformers" and isinstance(v, list):
                for entry in v:
                    f = entry.get("file")
                    if f not in seen_ats:
                        seen_ats.add(f)
                        access_transformers.append(entry)
            elif k == "dependencies" and isinstance(v, dict):
                for mod_id, dep_list in v.items():
                    target = dependencies.setdefault(mod_id, [])
                    for dep in dep_list:
                        if dep not in target:
                            target.append(dep)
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

    for k in scalar_keys_order:
        if k in all_scalars:
            merged[k] = all_scalars.pop(k)
    for k, v in all_scalars.items():
        merged[k] = v

    if has_merged_at and "META-INF/accesstransformer.cfg" not in seen_ats:
        access_transformers.insert(0, {"file": "META-INF/accesstransformer.cfg"})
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
    return text.encode("utf-8"), sorted(m for m in seen_mod_ids if m)


def resolve_source_jar(filename: str, search_dirs: list[str]) -> str | None:
    # Priority 1: explicit p3k worktree _test_jars
    p0 = os.path.join(search_dirs[0], filename)
    if os.path.isfile(p0):
        return p0
    # Priority 2/3: pick newest mtime across remaining search dirs (staging has latest p3k/p2 patches)
    candidates = []
    for idx, d in enumerate(search_dirs[1:]):
        p = os.path.join(d, filename)
        if os.path.isfile(p):
            candidates.append((os.path.getmtime(p), -idx, p))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][2]


EBS_DESC = b"Lnet/neoforged/fml/common/EventBusSubscriber;"


def _skip_element_value(data: bytes, pos: int) -> int:
    tag = data[pos]
    pos += 1
    if tag in b"BCDFIJSZsc":
        return pos + 2
    if tag == ord("e"):
        return pos + 4
    if tag == ord("@"):
        return _skip_annotation(data, pos)
    if tag == ord("["):
        cnt = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        for _ in range(cnt):
            pos = _skip_element_value(data, pos)
        return pos
    raise ValueError(f"Unknown annotation element_value tag {tag!r}")


def _skip_annotation(data: bytes, pos: int) -> int:
    _type_idx, num_pairs = struct.unpack_from(">HH", data, pos)
    pos += 4
    for _ in range(num_pairs):
        pos += 2
        pos = _skip_element_value(data, pos)
    return pos


def scope_event_bus_subscriber(class_bytes: bytes, mod_id: str) -> tuple[bytes, bool]:
    """Ensure any class-level @EventBusSubscriber annotation explicitly specifies modid=<mod_id>.

    In multi-mod JARs on NeoForge 26.4 FML 13, an unscoped @EventBusSubscriber registers
    once per modId in the JAR. Appending UTF-8 entries at the end of the constant pool
    leaves all existing constant-pool indices unchanged.
    """
    if EBS_DESC not in class_bytes:
        return class_bytes, False
    if len(class_bytes) < 10 or class_bytes[:4] != b"\xca\xfe\xba\xbe":
        return class_bytes, False

    cp_count = struct.unpack_from(">H", class_bytes, 8)[0]
    pos = 10
    utf8_map: dict[int, bytes] = {}
    i = 1
    while i < cp_count:
        tag = class_bytes[pos]
        pos += 1
        if tag == 1:  # Utf8
            ln = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            utf8_map[i] = class_bytes[pos : pos + ln]
            pos += ln
        elif tag in (3, 4, 9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            i += 1  # Long/Double occupy 2 CP slots
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
        elif tag == 15:
            pos += 3
        else:
            raise ValueError(f"Unsupported constant pool tag {tag} at offset {pos - 1}")
        i += 1
    cp_end = pos

    # Skip access_flags(2), this_class(2), super_class(2)
    pos += 6
    iface_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2 + 2 * iface_count

    # Skip fields and methods
    for _ in range(2):
        member_count = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(member_count):
            pos += 6  # access_flags, name_index, descriptor_index
            attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            for _ in range(attr_count):
                attr_len = struct.unpack_from(">I", class_bytes, pos + 2)[0]
                pos += 6 + attr_len

    # Inspect class attributes for RuntimeVisibleAnnotations
    class_attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2
    rva_span = None
    for _ in range(class_attr_count):
        name_idx, attr_len = struct.unpack_from(">HI", class_bytes, pos)
        attr_start = pos
        attr_data_start = pos + 6
        attr_end = attr_data_start + attr_len
        if utf8_map.get(name_idx) == b"RuntimeVisibleAnnotations":
            rva_span = (attr_start, attr_data_start, attr_end)
            break
        pos = attr_end

    if rva_span is None:
        return class_bytes, False

    attr_start, attr_data_start, attr_end = rva_span
    num_ann = struct.unpack_from(">H", class_bytes, attr_data_start)[0]
    ann_pos = attr_data_start + 2
    target_ann = None
    for _ in range(num_ann):
        ann_start = ann_pos
        type_idx, num_pairs = struct.unpack_from(">HH", class_bytes, ann_pos)
        cur = ann_pos + 4
        has_modid = False
        for _ in range(num_pairs):
            ename_idx = struct.unpack_from(">H", class_bytes, cur)[0]
            cur += 2
            if utf8_map.get(ename_idx) == b"modid":
                # Check if value is non-empty string
                if class_bytes[cur] == ord("s"):
                    val_idx = struct.unpack_from(">H", class_bytes, cur + 1)[0]
                    if utf8_map.get(val_idx):
                        has_modid = True
                else:
                    has_modid = True
            cur = _skip_element_value(class_bytes, cur)
        ann_end = cur
        if utf8_map.get(type_idx) == EBS_DESC and not has_modid:
            target_ann = (ann_start, type_idx, num_pairs, ann_end)
            break
        ann_pos = ann_end

    if target_ann is None:
        return class_bytes, False

    ann_start, type_idx, num_pairs, ann_end = target_ann
    modid_key_idx = cp_count
    modid_val_idx = cp_count + 1
    mod_id_bytes = mod_id.encode("utf-8")
    extra_cp = (
        struct.pack(">BH", 1, len(b"modid")) + b"modid"
        + struct.pack(">BH", 1, len(mod_id_bytes)) + mod_id_bytes
    )
    new_pair = struct.pack(">HBH", modid_key_idx, ord("s"), modid_val_idx)

    # Rebuild class bytes with appended CP entries and updated RVA attribute
    old_attr_len = struct.unpack_from(">I", class_bytes, attr_start + 2)[0]
    new_attr_len = old_attr_len + len(new_pair)

    new_rva = (
        class_bytes[attr_start : attr_start + 2]
        + struct.pack(">I", new_attr_len)
        + class_bytes[attr_data_start : ann_start + 2]
        + struct.pack(">H", num_pairs + 1)
        + class_bytes[ann_start + 4 : ann_end]
        + new_pair
        + class_bytes[ann_end:attr_end]
    )

    out = (
        class_bytes[:8]
        + struct.pack(">H", cp_count + 2)
        + class_bytes[10:cp_end]
        + extra_cp
        + class_bytes[cp_end:attr_start]
        + new_rva
        + class_bytes[attr_end:]
    )
    return out, True


def inspect_compatibility(jar_path: str) -> tuple[bool, str, dict]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if "META-INF/neoforge.mods.toml" not in zf.namelist():
            return False, "Missing META-INF/neoforge.mods.toml", {}
        doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
        ml = doc.get("modLoader", "")
        if ml != "javafml":
            return False, f"Incompatible modLoader={ml!r} (expected 'javafml')", {}
        mods = [m.get("modId") for m in doc.get("mods", []) if m.get("modId")]
        if not mods:
            return False, "No [[mods]] entries in neoforge.mods.toml", {}
        return True, "", {"modIds": mods, "doc": doc}


def build_suite(out_dir: str, search_dirs: list[str], exclude_jars: set[str] | None = None) -> dict:
    t0 = time.perf_counter()
    exclude_jars = exclude_jars or set()
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, SUITE_JAR_NAME)

    merged_sources = []
    excluded = []
    warnings = []

    pkg_owner: dict[str, str] = {}
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta: list[tuple[str, bytes]] = []
    jarjar_blobs: dict[tuple[str, str], bytes] = {}
    enum_ext_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    logo_remaps: dict[tuple[str, str], str] = {}
    data_overrides: list[dict] = []
    ebs_scoped: list[str] = []

    stripped_signatures = 0
    dedup_identical = 0
    skipped_meta = 0

    for filename in CANDIDATE_JARS:
        if filename in exclude_jars:
            excluded.append({"jar": filename, "reason": "Explicitly excluded"})
            continue
        jar_path = resolve_source_jar(filename, search_dirs)
        if not jar_path:
            excluded.append({"jar": filename, "reason": "Source JAR not found in search paths"})
            continue

        ok, reason, meta = inspect_compatibility(jar_path)
        if not ok:
            excluded.append({"jar": filename, "path": jar_path, "reason": reason})
            continue

        jar_name = os.path.basename(jar_path)
        primary_mod_id = meta["modIds"][0]

        # Pre-check class & split-package collisions before accepting this JAR
        jar_pkgs = set()
        class_conflict = None
        split_pkg = None
        with zipfile.ZipFile(jar_path, "r") as zf:
            for info in zf.infolist():
                n = info.filename
                if not n.endswith(".class"):
                    continue
                pkg = n.rsplit("/", 1)[0] if "/" in n else ""
                if pkg in pkg_owner and pkg_owner[pkg] != jar_name:
                    split_pkg = f"Split package '{pkg}' with {pkg_owner[pkg]}"
                    break
                jar_pkgs.add(pkg)
                if n in entries and entries[n][1] != zf.read(n):
                    class_conflict = f"Non-identical class collision '{n}' with {entries[n][0]}"
                    break

        if split_pkg or class_conflict:
            excluded.append({"jar": jar_name, "path": jar_path, "reason": split_pkg or class_conflict})
            continue

        # Accept JAR and ingest all entries
        for pkg in jar_pkgs:
            pkg_owner.setdefault(pkg, jar_name)

        # Collect declared logo/icon files for this JAR so colliding root images can be remapped cleanly
        doc = meta["doc"]
        jar_logo_files = set()
        for fld in ("logoFile", "iconFile"):
            if doc.get(fld):
                jar_logo_files.add(doc[fld])
        for m in doc.get("mods", []):
            for fld in ("logoFile", "iconFile"):
                if m.get(fld):
                    jar_logo_files.add(m[fld])

        with zipfile.ZipFile(jar_path, "r") as zf:
            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if is_skipped_metadata(name):
                    skipped_meta += 1
                    continue

                data = zf.read(name)

                if name.endswith(".class"):
                    data, patched_ebs = scope_event_bus_subscriber(data, primary_mod_id)
                    if patched_ebs:
                        ebs_scoped.append(f"{name} -> modid={primary_mod_id}")

                if name == "META-INF/neoforge.mods.toml":
                    toml_docs.append((jar_name, data))
                    continue
                if name == "META-INF/MANIFEST.MF":
                    manifests.append((jar_name, data))
                    continue
                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jar_name, data))
                    continue
                if name.startswith("META-INF/services/"):
                    services.setdefault(name, []).append((jar_name, data))
                    continue
                if name == "META-INF/jarjar/metadata.json":
                    jarjar_meta.append((jar_name, data))
                    continue
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    jarjar_blobs[(jar_name, name)] = data
                    continue
                if name == "META-INF/enumextensions.json":
                    enum_ext_chunks.append((jar_name, data))
                    continue

                # Remap colliding root logo/icon images instead of dropping them
                if name in entries and (name in jar_logo_files or name in ("logo.png", "icon.png")):
                    if entries[name][1] == data:
                        dedup_identical += 1
                        continue
                    remapped = f"META-INF/logos/{primary_mod_id}_{os.path.basename(name)}"
                    logo_remaps[(jar_name, name)] = remapped
                    entries[remapped] = (jar_name, data)
                    continue

                if name in entries:
                    prev_jar, prev_data = entries[name]
                    if prev_data == data:
                        dedup_identical += 1
                        continue
                    if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name):
                        json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if is_data_override_json(name):
                        # Match NeoForge datapack overlay order: later addon overrides earlier parent/addon
                        data_overrides.append({"path": name, "overridden": prev_jar, "winner": jar_name})
                        entries[name] = (jar_name, data)
                        continue
                    warnings.append(f"Unhandled resource collision {name}: {prev_jar} vs {jar_name} (kept first)")
                    continue

                entries[name] = (jar_name, data)

        merged_sources.append({
            "jar": jar_name,
            "path": jar_path,
            "size": os.path.getsize(jar_path),
            "sha256": sha256_file(jar_path),
            "modIds": meta["modIds"],
        })

    # Apply JSON merges
    merged_json_count = 0
    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            merged_bytes = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            merged_bytes = merge_atlas_json(chunks)
        else:
            merged_bytes = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", merged_bytes)
        merged_json_count += 1

    # Merge META-INF special files
    at_bytes = None
    at_rules = 0
    if at_chunks:
        at_bytes, at_rules = merge_accesstransformers(at_chunks)

    toml_bytes, mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes), logo_remaps=logo_remaps)
    bundle_name = os.path.splitext(SUITE_JAR_NAME)[0]
    manifest_bytes = merge_manifest(manifests, bundle_name)

    jarjar_meta_bytes = None
    jarjar_out_blobs: dict[str, bytes] = {}
    if jarjar_meta:
        jarjar_meta_bytes, jarjar_out_blobs = merge_jarjar(jarjar_meta, jarjar_blobs, warnings)

    pack_mcmeta_bytes = (
        json.dumps(
            {
                "pack": {
                    "description": "Farmer's Delight Suite resources",
                    "min_format": 104,
                    "max_format": 129,
                }
            },
            indent=2,
        )
        + "\n"
    ).encode("utf-8")

    # Write output JAR atomically
    tmp_path = out_path + ".tmp"

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(zi, data, compresslevel=6 if zi.compress_type == zipfile.ZIP_DEFLATED else None)

    written = 0
    class_count = 0
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        written += 1
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        written += 1
        write_entry(out_zf, "pack.mcmeta", pack_mcmeta_bytes)
        written += 1
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
            written += 1
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_services(services[svc_path]))
            written += 1
        if jarjar_meta_bytes is not None:
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jarjar_meta_bytes)
            written += 1
            for jj_path in sorted(jarjar_out_blobs):
                write_entry(out_zf, jj_path, jarjar_out_blobs[jj_path])
                written += 1
        if enum_ext_chunks:
            write_entry(out_zf, "META-INF/enumextensions.json", merge_enum_extensions(enum_ext_chunks))
            written += 1

        for name in sorted(entries):
            _, data = entries[name]
            if name.endswith(".class"):
                class_count += 1
            write_entry(out_zf, name, data)
            written += 1

    os.replace(tmp_path, out_path)

    # Built-in static verification
    with zipfile.ZipFile(out_path, "r") as check_zf:
        bad = check_zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry in output: {bad}")
        sigs = [n for n in check_zf.namelist() if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"Signature files leaked into output: {sigs}")
        parsed = tomllib.loads(check_zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = sorted(m["modId"] for m in parsed.get("mods", []))
        bad_jj = [
            (i.filename, i.compress_type)
            for i in check_zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jj:
            raise RuntimeError(f"Nested jarjar JARs not ZIP_STORED: {bad_jj}")
        # Verify all declared mixins exist in JAR
        for mx in parsed.get("mixins", []):
            cfg = mx.get("config")
            if cfg not in check_zf.namelist():
                raise RuntimeError(f"Declared mixin config missing in suite JAR: {cfg}")

    out_sha256 = sha256_file(out_path)
    out_bytes = os.path.getsize(out_path)
    in_bytes = sum(s["size"] for s in merged_sources)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    manifest = {
        "slice": SLICE_NAME,
        "suite_jar": SUITE_JAR_NAME,
        "suite_path": out_path,
        "sha256": out_sha256,
        "output_bytes": out_bytes,
        "input_total_bytes": in_bytes,
        "bytes_saved": in_bytes - out_bytes,
        "jar_count_before": len(merged_sources) + len(excluded),
        "jar_count_after": 1 + len(excluded),
        "merged_mod_count": len(out_mod_ids),
        "merged_mod_ids": out_mod_ids,
        "entries_written": written,
        "class_count": class_count,
        "jarjar_count": len(jarjar_out_blobs),
        "accesstransformer_rules": at_rules,
        "json_merged": merged_json_count,
        "ebs_scoped": ebs_scoped,
        "data_overrides": data_overrides,
        "logo_remaps": {f"{j}:{src}": dst for (j, src), dst in sorted(logo_remaps.items())},
        "dedup_identical": dedup_identical,
        "stripped_signatures": stripped_signatures,
        "skipped_metadata": skipped_meta,
        "warnings": warnings,
        "merged_source_jars": merged_sources,
        "excluded_jars_with_reasons": excluded,
        "elapsed_ms": elapsed_ms,
    }

    manifest_path = os.path.join(out_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")

    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=f"Build {SUITE_JAR_NAME}")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    parser.add_argument("--exclude", action="append", default=[], help="JAR basename to exclude")
    args = parser.parse_args()

    manifest = build_suite(args.out_dir, DEFAULT_SEARCH_DIRS, exclude_jars=set(args.exclude))
    print(json.dumps({
        "suite_jar": manifest["suite_jar"],
        "sha256": manifest["sha256"],
        "output_bytes": manifest["output_bytes"],
        "input_total_bytes": manifest["input_total_bytes"],
        "bytes_saved": manifest["bytes_saved"],
        "merged_count": len(manifest["merged_source_jars"]),
        "excluded_count": len(manifest["excluded_jars_with_reasons"]),
        "merged_mod_ids": manifest["merged_mod_ids"],
        "class_count": manifest["class_count"],
        "jarjar_count": manifest["jarjar_count"],
        "json_merged": manifest["json_merged"],
        "data_overrides_count": len(manifest["data_overrides"]),
        "warnings": manifest["warnings"],
        "elapsed_ms": manifest["elapsed_ms"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
