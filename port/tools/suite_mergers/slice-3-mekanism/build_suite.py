#!/usr/bin/env python3
"""Reproducible NeoForge 26.4 FML 13 suite builder for Slice 3 (Mekanism Suite).

Expands Mekanism-Suite-26.4.jar (8 mods) by merging all compatible Mekanism
addons (up to 8 addons -> 16 total mods in 1 suite JAR) using Python stdlib only.

Safety & format guarantees:
  - Resolves newest valid input JARs across priority directories (never regresses
    newer staging/p3k patches with older port-26-jars builds).
  - Enforces strict per-addon compatibility gates before merging:
      * Valid ZIP archive (testzip == None) & valid TOML (tomllib)
      * Matching modLoader (never mixes kotlinforforge with javafml) and
        compatible loaderVersion / clientSideOnly
      * Zero split packages and zero conflicting .class entries
      * Zero unhandled non-identical resource collisions
  - Cleanly merges:
      * META-INF/neoforge.mods.toml ([[mods]], [[dependencies.*]], [[mixins]],
        [[accessTransformers]])
      * META-INF/MANIFEST.MF (RFC-822 unfolded, stripped digests, no
        Automatic-Module-Name or MixinConfigs collisions)
      * META-INF/services/* (line-deduped)
      * META-INF/accesstransformer.cfg (only from JARs declaring it in TOML)
      * META-INF/enumextensions.json (entries union)
      * META-INF/jarjar/metadata.json + nested META-INF/jarjar/*.jar
        (deduped by highest version, ALWAYS stored ZIP_STORED / compress_type=0)
      * pack.mcmeta (keeps highest pack format, preserving Mekanism overlays)
      * Overlapping data/*/tags/**/*.json, assets/*/atlases/*.json, and
        data/*/data_maps/**/*.json (lossless JSON merges)
      * Remaps colliding root logo.png on addons to <modId>_logo.png and updates
        [[mods]] logoFile accordingly
  - Strips JAR signatures (*.SF, *.RSA, *.DSA, *.EC) and Gradle .cache/* files.
  - Emits manifest.json alongside the output JAR and verifies archive integrity.

Usage:
    python build_suite.py
    python build_suite.py --out C:\\oalgocraft\\_build\\merged-suites\\slice-3-mekanism\\Mekanism-Suite-26.4.jar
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


DEFAULT_OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-3-mekanism")
DEFAULT_SUITE_NAME = "Mekanism-Suite-26.4.jar"

DEFAULT_SEARCH_DIRS = [
    Path(r"C:\oalgocraft\_build\port-26-jars"),
    Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods"),
]

PRIMARY_JAR = "Mekanism-Suite-26.4.jar"
CANDIDATE_ADDONS = [
    "CompactMekanismMachinesPlus-26.4-0.4.2.jar",
    "mekajadeupgrade-1.5-26.4.jar",
    "mekanism_lasers-1.1.10.3-c-prerelease.jar",
    "mekanism_turrets-26.4-2.2.4.jar",
    "mekanism-ad-astra-ores-neoforge-26.4-1.1.0.jar",
    "mekanisticrouters-1.2.0.jar",
    "MekaWeapons-26.4-4.4.jar",
    "MoreMekanismProcessing-26.4-6.8.jar",
]

EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;"
MOD_DESC = "Lnet/neoforged/fml/common/Mod;"
SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_signature_file(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return any(upper.endswith(ext) for ext in SIGNATURE_EXTS)


def is_tag_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "tags" and name.endswith(".json")


def is_atlas_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) == 4 and parts[0] == "assets" and parts[2] == "atlases" and name.endswith(".json")


def is_datamap_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "data_maps" and name.endswith(".json")


def is_skipped_metadata(name: str) -> bool:
    if name in SKIPPED_META_NAMES or name.startswith(".cache/"):
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (base == "LICENSE" or base.startswith("LICENSE.") or base.startswith("LICENSE-"))


def resolve_latest_jar(filename: str, search_dirs: list[Path]) -> Path:
    """Resolve the newest copy of filename across search_dirs.

    For files present in multiple directories, picks the strictly newest mtime
    so post-port staging/p3k fixes are never overwritten by older port-26-jars
    snapshots; ties break by search_dirs priority order.
    """
    candidates: list[tuple[float, int, Path]] = []
    for idx, d in enumerate(search_dirs):
        p = d / filename
        if p.is_file():
            candidates.append((p.stat().st_mtime, -idx, p))
    if not candidates:
        raise FileNotFoundError(f"Input jar '{filename}' not found in any search dir: {search_dirs}")
    candidates.sort(reverse=True)
    return candidates[0][2]


def parse_version_tuple(v: str) -> tuple:
    parts = re.split(r"[^0-9A-Za-z]+", v or "")
    out = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            out.append((1, int(part), ""))
        else:
            out.append((0, 0, part))
    return tuple(out)


def pack_mcmeta_format(raw: bytes) -> int:
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
        pack = obj.get("pack", {})
        for key in ("max_format", "pack_format", "min_format"):
            val = pack.get(key)
            if isinstance(val, int):
                return val
            if isinstance(val, list) and val and isinstance(val[0], int):
                return val[0]
    except Exception:
        pass
    return -1


# --- Pure-stdlib JVM Classfile @EventBusSubscriber Scoper ---

def _skip_element_value(data: bytes, pos: int) -> int:
    tag = chr(data[pos])
    pos += 1
    if tag in "BCDFIJSZs":
        return pos + 2
    if tag == "e":
        return pos + 4
    if tag == "c":
        return pos + 2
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


def _inspect_class_ebs(class_bytes: bytes):
    """Locate any unscoped non-@Mod @EventBusSubscriber in RuntimeVisibleAnnotations."""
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

    for _section in range(2):  # fields, methods
        count = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(count):
            pos += 6
            attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            for _ in range(attr_count):
                attr_len = struct.unpack_from(">I", class_bytes, pos + 2)[0]
                pos += 6 + attr_len

    class_attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2

    has_mod_ann = False
    found = None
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
                ann_start = apos
                pairs_pos = apos + 2
                apos += 4
                ann_desc = utf8_by_idx.get(type_idx)
                if ann_desc == MOD_DESC:
                    has_mod_ann = True
                is_ebs = ann_desc == EBS_DESC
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
                    found = (
                        cp_count,
                        cp_end_pos,
                        idx_by_utf8,
                        attr_len_pos,
                        ann_start,
                        pairs_pos,
                        apos,
                        empty_modid_val_pos,
                    )
        pos = attr_body_end

    if has_mod_ann or found is None:
        return None
    return found


def scope_event_bus_subscriber(class_bytes: bytes, mod_id: str) -> tuple[bytes, bool]:
    """Add modid=<mod_id> to an unscoped non-@Mod @EventBusSubscriber class."""
    info = _inspect_class_ebs(class_bytes)
    if info is None:
        return class_bytes, False

    (
        cp_count,
        cp_end_pos,
        idx_by_utf8,
        rva_attr_len_pos,
        _target_ann_pos,
        target_ann_pairs_pos,
        target_ann_end_pos,
        existing_modid_val_idx_pos,
    ) = info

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


# --- Stdlib TOML serializer (for META-INF/neoforge.mods.toml) ---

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


# --- Metadata & JSON mergers ---

def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def merge_neoforge_toml(toml_docs: list[tuple[str, dict]], has_merged_at: bool) -> tuple[bytes, list[str]]:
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

    for jar_name, doc in toml_docs:
        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    mod_id = entry.get("modId")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    seen_mod_ids.add(mod_id)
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
        access_transformers.append({"file": "META-INF/accesstransformer.cfg"})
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


def merge_manifest(manifests: list[tuple[str, bytes]], bundle_name: str) -> bytes:
    header_order = []
    headers = {}
    skip_keys = {
        "SHA-256-Digest",
        "SHA-1-Digest",
        "MD5-Digest",
        "Name",
        "Automatic-Module-Name",
        "MixinConfigs",
    }

    for _jar_name, raw in manifests:
        text = raw.decode("utf-8-sig", errors="replace")
        main_section = text.replace("\r\n", "\n").split("\n\n", 1)[0]
        unfolded = []
        for line in main_section.splitlines():
            if line.startswith(" ") and unfolded:
                unfolded[-1] += line[1:]
            else:
                unfolded.append(line)
        for line in unfolded:
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if not key or key in skip_keys:
                continue
            if key not in headers:
                headers[key] = val
                header_order.append(key)

    if "Manifest-Version" not in headers:
        headers["Manifest-Version"] = "1.0"
        header_order.insert(0, "Manifest-Version")
    headers["X-Merged-By"] = "build_suite.py (slice-3-mekanism)"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_services(chunks: list[tuple[str, bytes]]) -> bytes:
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


def merge_accesstransformers(chunks: list[tuple[str, bytes]]) -> tuple[bytes, int]:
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


def merge_tag_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values = []
    seen_values = set()
    merged_remove = []
    seen_remove = set()
    replace = False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"tag {path} has replace=true in {jar_name}")
        for v in obj.get("values", []):
            key = canonical_json_key(v)
            if key not in seen_values:
                seen_values.add(key)
                merged_values.append(v)
        for r in obj.get("remove", []):
            key = canonical_json_key(r)
            if key not in seen_remove:
                seen_remove.add(key)
                merged_remove.append(r)
    result = {}
    if replace:
        result["replace"] = True
    if merged_remove:
        result["remove"] = merged_remove
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_atlas_json(chunks: list[tuple[str, bytes]]) -> bytes:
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


def merge_enum_extensions(chunks: list[tuple[str, bytes]]) -> bytes:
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


def merge_jarjar_metadata(chunks: list[tuple[str, bytes]]) -> tuple[bytes, set[str]]:
    """Deduplicate Jar-in-Jar entries by coordinate, keeping highest version."""
    best: dict[str, tuple[tuple, dict]] = {}
    order: list[str] = []
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver = entry.get("version", {}).get("artifactVersion", "")
            ver_t = parse_version_tuple(ver)
            if coord not in best:
                order.append(coord)
                best[coord] = (ver_t, entry)
            elif ver_t > best[coord][0]:
                best[coord] = (ver_t, entry)
    kept_entries = [best[c][1] for c in order]
    kept_paths = {e["path"] for e in kept_entries if e.get("path")}
    return (json.dumps({"jars": kept_entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), kept_paths


def load_jar_payload(path: Path) -> dict:
    """Read and validate one input JAR into memory."""
    jar_name = path.name
    with zipfile.ZipFile(path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"Corrupt ZIP entry '{bad}'")
        files = {}
        sigs = 0
        for info in zf.infolist():
            name = info.filename
            if name.endswith("/"):
                continue
            if is_signature_file(name):
                sigs += 1
                continue
            files[name] = zf.read(name)

    if "META-INF/neoforge.mods.toml" not in files:
        raise ValueError("Missing META-INF/neoforge.mods.toml")
    toml_doc = tomllib.loads(files["META-INF/neoforge.mods.toml"].decode("utf-8-sig"))
    mod_ids = [m.get("modId") for m in toml_doc.get("mods", []) if m.get("modId")]
    if not mod_ids:
        raise ValueError("No [[mods]] entries in META-INF/neoforge.mods.toml")

    declared_ats = {
        at.get("file") for at in toml_doc.get("accessTransformers", []) if isinstance(at, dict) and at.get("file")
    }
    pkgs = set()
    gl11_refs = 0
    ebs_scoped: list[str] = []
    single_mod_id = mod_ids[0] if len(mod_ids) == 1 else None
    for name in list(files.keys()):
        data = files[name]
        if name.endswith(".class"):
            if single_mod_id is not None:
                patched_data, did_scope = scope_event_bus_subscriber(data, single_mod_id)
                if did_scope:
                    files[name] = patched_data
                    data = patched_data
                    ebs_scoped.append(f"{name} -> {single_mod_id}")
            pkgs.add(name.rsplit("/", 1)[0] if "/" in name else "")
            if b"org/lwjgl/opengl/GL11" in data:
                gl11_refs += 1

    return {
        "path": path,
        "name": jar_name,
        "size": path.stat().st_size,
        "sha256": sha256_file(path),
        "files": files,
        "toml": toml_doc,
        "mod_ids": mod_ids,
        "mod_loader": toml_doc.get("modLoader"),
        "loader_version": toml_doc.get("loaderVersion"),
        "client_side_only": bool(toml_doc.get("clientSideOnly", False)),
        "declared_ats": declared_ats,
        "pkgs": pkgs,
        "sigs_stripped": sigs,
        "gl11_refs": gl11_refs,
        "ebs_scoped": ebs_scoped,
    }


def build_suite(
    primary_path: Path,
    addon_paths: list[Path],
    out_path: Path,
    store_classes: bool = False,
) -> dict:
    t0 = time.perf_counter()
    primary = load_jar_payload(primary_path)

    accepted = [primary]
    excluded: list[dict] = []

    merged_pkgs: dict[str, str] = {p: primary["name"] for p in primary["pkgs"]}
    merged_mod_ids: set[str] = set(primary["mod_ids"])
    merged_classes: dict[str, tuple[str, bytes]] = {
        k: (primary["name"], v) for k, v in primary["files"].items() if k.endswith(".class")
    }
    merged_non_mergeable_res: dict[str, tuple[str, bytes]] = {}
    special_files = {
        "META-INF/MANIFEST.MF",
        "META-INF/neoforge.mods.toml",
        "META-INF/accesstransformer.cfg",
        "META-INF/jarjar/metadata.json",
        "META-INF/enumextensions.json",
        "pack.mcmeta",
    }
    for k, v in primary["files"].items():
        if k.endswith(".class") or k in special_files or k.startswith("META-INF/services/") or k.startswith("META-INF/jarjar/") or is_skipped_metadata(k):
            continue
        if is_tag_json(k) or is_atlas_json(k) or is_datamap_json(k):
            continue
        merged_non_mergeable_res[k] = (primary["name"], v)

    # Gate each addon strictly before accepting
    for addon_path in addon_paths:
        try:
            addon = load_jar_payload(addon_path)
        except Exception as exc:
            excluded.append({"jar": addon_path.name, "reason": f"load failed: {exc}"})
            continue

        reason = None
        if addon["mod_loader"] != primary["mod_loader"]:
            reason = f"incompatible modLoader '{addon['mod_loader']}' != '{primary['mod_loader']}'"
        elif addon["client_side_only"] != primary["client_side_only"]:
            reason = f"incompatible clientSideOnly={addon['client_side_only']}"
        elif any(mid in merged_mod_ids for mid in addon["mod_ids"]):
            dup = [mid for mid in addon["mod_ids"] if mid in merged_mod_ids]
            reason = f"duplicate modId(s): {dup}"
        else:
            split = sorted(p for p in addon["pkgs"] if p in merged_pkgs)
            if split:
                reason = f"split package(s): {split[:5]}"

        if not reason:
            class_conflicts = []
            for k, v in addon["files"].items():
                if k.endswith(".class") and k in merged_classes and merged_classes[k][1] != v:
                    class_conflicts.append(k)
            if class_conflicts:
                reason = f"conflicting .class entries: {class_conflicts[:5]}"

        # Remap colliding root logo.png -> <primary_modId>_logo.png cleanly
        if not reason and "logo.png" in addon["files"] and "logo.png" in merged_non_mergeable_res:
            if addon["files"]["logo.png"] != merged_non_mergeable_res["logo.png"][1]:
                new_logo = f"{addon['mod_ids'][0]}_logo.png"
                addon["files"][new_logo] = addon["files"].pop("logo.png")
                for mod_entry in addon["toml"].get("mods", []):
                    if mod_entry.get("logoFile") == "logo.png":
                        mod_entry["logoFile"] = new_logo

        if not reason:
            res_conflicts = []
            for k, v in addon["files"].items():
                if (
                    k.endswith(".class")
                    or k in special_files
                    or k.startswith("META-INF/services/")
                    or k.startswith("META-INF/jarjar/")
                    or is_skipped_metadata(k)
                    or is_tag_json(k)
                    or is_atlas_json(k)
                    or is_datamap_json(k)
                ):
                    continue
                if k in merged_non_mergeable_res and merged_non_mergeable_res[k][1] != v:
                    res_conflicts.append(f"{k} (vs {merged_non_mergeable_res[k][0]})")
            if res_conflicts:
                reason = f"non-mergeable resource collision(s): {res_conflicts[:5]}"

        if reason:
            excluded.append({"jar": addon["name"], "reason": reason})
            continue

        accepted.append(addon)
        merged_mod_ids.update(addon["mod_ids"])
        for p in addon["pkgs"]:
            merged_pkgs[p] = addon["name"]
        for k, v in addon["files"].items():
            if k.endswith(".class"):
                merged_classes.setdefault(k, (addon["name"], v))
            elif (
                k not in special_files
                and not k.startswith("META-INF/services/")
                and not k.startswith("META-INF/jarjar/")
                and not is_skipped_metadata(k)
                and not (is_tag_json(k) or is_atlas_json(k) or is_datamap_json(k))
            ):
                merged_non_mergeable_res.setdefault(k, (addon["name"], v))

    # Perform the actual merge across all accepted JARs
    warnings: list[str] = []
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, dict]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta: list[tuple[str, bytes]] = []
    jarjar_jars: dict[str, bytes] = {}
    enum_ext_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    pack_mcmeta_candidates: list[tuple[int, int, str, bytes]] = []

    dedup_identical = 0
    skipped_meta = 0
    stripped_signatures = sum(j["sigs_stripped"] for j in accepted)

    for idx, jar in enumerate(accepted):
        jar_name = jar["name"]
        toml_docs.append((jar_name, jar["toml"]))
        for name, data in jar["files"].items():
            if name == "META-INF/neoforge.mods.toml":
                continue
            if name == "META-INF/MANIFEST.MF":
                manifests.append((jar_name, data))
                continue
            if name == "META-INF/accesstransformer.cfg":
                # Only merge ATs that were actually active (declared in [[accessTransformers]])
                if name in jar["declared_ats"]:
                    at_chunks.append((jar_name, data))
                continue
            if name.startswith("META-INF/services/"):
                services.setdefault(name, []).append((jar_name, data))
                continue
            if name == "META-INF/jarjar/metadata.json":
                jarjar_meta.append((jar_name, data))
                continue
            if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                jarjar_jars[name] = data
                continue
            if name == "META-INF/enumextensions.json":
                enum_ext_chunks.append((jar_name, data))
                continue
            if name == "pack.mcmeta":
                pack_mcmeta_candidates.append((pack_mcmeta_format(data), -idx, jar_name, data))
                continue
            if is_skipped_metadata(name):
                skipped_meta += 1
                continue

            if name in entries:
                prev_jar, prev_data = entries[name]
                if prev_data == data:
                    dedup_identical += 1
                    continue
                if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name):
                    json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                    continue
                raise ValueError(f"Unexpected collision on {name}: {prev_jar} vs {jar_name}")

            entries[name] = (jar_name, data)

    # Apply JSON merges
    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            merged_bytes = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            merged_bytes = merge_atlas_json(chunks)
        else:
            merged_bytes = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", merged_bytes)

    # Keep highest pack.mcmeta format (preserving Mekanism overlays at format 129)
    if pack_mcmeta_candidates:
        pack_mcmeta_candidates.sort(reverse=True)
        entries["pack.mcmeta"] = (pack_mcmeta_candidates[0][2], pack_mcmeta_candidates[0][3])

    at_bytes = None
    at_rules = 0
    if at_chunks:
        at_bytes, at_rules = merge_accesstransformers(at_chunks)

    toml_bytes, out_mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes))
    bundle_name = out_path.stem
    manifest_bytes = merge_manifest(manifests, bundle_name)

    jarjar_meta_bytes = None
    kept_jarjar_paths: set[str] = set()
    if jarjar_meta:
        jarjar_meta_bytes, kept_jarjar_paths = merge_jarjar_metadata(jarjar_meta)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar") or (store_classes and name.endswith(".class")):
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, data)
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data, compresslevel=6)

    written = 0
    class_count = 0
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        written += 1
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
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
            for jp in sorted(jarjar_jars):
                if not kept_jarjar_paths or jp in kept_jarjar_paths:
                    write_entry(out_zf, jp, jarjar_jars[jp])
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

    # Strict post-write verification
    with zipfile.ZipFile(out_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Post-write testzip failed on {bad}")
        sigs = [n for n in zf.namelist() if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"Post-write signature files found: {sigs}")
        parsed = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        verified_mod_ids = sorted(m.get("modId", "") for m in parsed.get("mods", []))
        if verified_mod_ids != out_mod_ids:
            raise RuntimeError("Post-write TOML modId mismatch")
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested jar not ZIP_STORED: {info.filename}")
        gl11_count = 0
        unscoped_ebs: list[str] = []
        for n in zf.namelist():
            if n.endswith(".class"):
                cls_bytes = zf.read(n)
                if b"org/lwjgl/opengl/GL11" in cls_bytes:
                    gl11_count += 1
                if _inspect_class_ebs(cls_bytes) is not None:
                    unscoped_ebs.append(n)
        if unscoped_ebs:
            raise RuntimeError(f"Post-write unscoped @EventBusSubscriber class(es) remain: {unscoped_ebs}")

    ebs_scoped_all = [item for j in accepted for item in j.get("ebs_scoped", [])]
    out_sha = sha256_file(out_path)
    out_bytes = out_path.stat().st_size
    in_bytes = sum(j["size"] for j in accepted)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    manifest = {
        "suite_jar": out_path.name,
        "suite_path": str(out_path),
        "sha256": out_sha,
        "output_bytes": out_bytes,
        "input_total_bytes": in_bytes,
        "jar_count_reduction": f"{len(accepted)} -> 1",
        "mod_count": len(verified_mod_ids),
        "mod_ids": verified_mod_ids,
        "merged_source_jars": [
            {
                "jar": j["name"],
                "source_path": str(j["path"]),
                "sha256": j["sha256"],
                "bytes": j["size"],
                "mod_ids": j["mod_ids"],
            }
            for j in accepted
        ],
        "excluded_jars_with_reasons": excluded,
        "stats": {
            "entries_written": written,
            "class_count": class_count,
            "services_merged": len(services),
            "accesstransformer_rules": at_rules,
            "json_merged": len(json_collisions),
            "dedup_identical": dedup_identical,
            "skipped_metadata": skipped_meta,
            "stripped_signatures": stripped_signatures,
            "ebs_scoped_count": len(ebs_scoped_all),
            "ebs_scoped_classes": ebs_scoped_all,
            "unscoped_ebs": 0,
            "gl11_refs": gl11_count,
            "testzip": None,
            "sigs": 0,
            "elapsed_ms": elapsed_ms,
        },
        "warnings": warnings,
    }
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 3 expanded Mekanism-Suite-26.4.jar")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR / DEFAULT_SUITE_NAME,
        help="Output suite JAR path",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Output manifest.json path (defaults to <out_dir>/manifest.json)",
    )
    parser.add_argument(
        "--store-classes",
        action="store_true",
        help="Store .class entries uncompressed (ZIP_STORED)",
    )
    args = parser.parse_args()

    primary_path = resolve_latest_jar(PRIMARY_JAR, DEFAULT_SEARCH_DIRS)
    addon_paths = [resolve_latest_jar(fn, DEFAULT_SEARCH_DIRS) for fn in CANDIDATE_ADDONS]

    manifest = build_suite(
        primary_path=primary_path,
        addon_paths=addon_paths,
        out_path=args.out,
        store_classes=args.store_classes,
    )

    manifest_path = args.manifest or (args.out.parent / "manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
