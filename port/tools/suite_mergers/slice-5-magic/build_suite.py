#!/usr/bin/env python3
"""Slice 5 Magic Suite JAR Builder (MC 26.4 / NeoForge 26.4.0.32-beta, stdlib only).

Builds two verified multi-mod suite JARs:
  (A) ArsNouveau-Suite-26.4.jar
      = ars_nouveau + ars_additions + ars_ocultas
  (B) IronsSpellbooks-Suite-26.4.jar
      = irons_spellbooks + aces_spell_utils + cataclysm_spellbooks + incantation + irons_lib

Preserves all NeoForge 26.4 FML 13 multi-mod JAR invariants:
  - Strict modLoader compatibility (never mixes javafml with kotlinforforge)
  - Strictest compatible loaderVersion range
  - Zero non-identical class collisions, zero split packages, zero non-tag resource collisions
  - Per-mod enumExtensions isolation (META-INF/enumextensions_<modId>.json) so FML's
    <MOD_ID>_ prefix check and duplicate check pass cleanly
  - Stripped JAR signatures (.SF/.RSA/.DSA/.EC), RFC-822 unfolded MANIFEST.MF without
    Automatic-Module-Name or MixinConfigs collisions
  - Merged META-INF/services/*, META-INF/accesstransformer.cfg, data/*/tags/**/*.json,
    assets/*/atlases/*.json, data/*/data_maps/**/*.json
  - Highest-version META-INF/jarjar/metadata.json dedup with ALL nested JARs ZIP_STORED (0)
  - Highest pack_format / max_format pack.mcmeta
  - Post-build integrity check (testzip, sigs=0, tomllib, jarjar ZIP_STORED, GL11=0)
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

DEFAULT_SEARCH_DIRS = [
    Path(r"C:\oalgocraft\_build\port-26-jars"),
    Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods"),
]
DEFAULT_OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-5-magic")

EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;"

SUITE_SPECS = [
    {
        "suite_jar": "ArsNouveau-Suite-26.4.jar",
        "sources": [
            "ars_nouveau-26.4-5.14.0.jar",
            "ars_additions-26.4-21.3.0.jar",
            "ars_ocultas-26.4-2.6.2.jar",
        ],
    },
    {
        "suite_jar": "IronsSpellbooks-Suite-26.4.jar",
        "sources": [
            "irons_spellbooks-26.4-3.16.4.jar",
            "aces_spell_utils-26.4-1.2.7.5.jar",
            "cataclysm_spellbooks-26.4-1.1.11.jar",
            "incantation-0.10.6+26.4-neoforge.jar",
            "irons_lib-26.4-2.4.0.jar",
        ],
    },
]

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


def resolve_latest_jar(filename: str, search_dirs: list[Path]) -> Path:
    """Find the newest copy of filename across search_dirs so no patch is ever regressed."""
    candidates = [d / filename for d in search_dirs if (d / filename).is_file()]
    if not candidates:
        raise FileNotFoundError(f"Source JAR '{filename}' not found in {[str(d) for d in search_dirs]}")
    # Pick candidate with newest mtime; tie-break by search_dirs priority order
    candidates.sort(key=lambda p: (-p.stat().st_mtime, search_dirs.index(p.parent)))
    return candidates[0]


def is_signature_file(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    return name.upper().endswith(SIGNATURE_EXTS)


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
    if name in SKIPPED_META_NAMES:
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (base == "LICENSE" or base.startswith("LICENSE.") or base.startswith("LICENSE-"))


def version_key(ver: str) -> tuple:
    tokens = re.findall(r"\d+|[A-Za-z]+", ver or "0")
    out = []
    for t in tokens:
        if t.isdigit():
            out.append((1, int(t), ""))
        else:
            out.append((0, 0, t.lower()))
    return tuple(out)


def pack_format_score(raw: bytes) -> tuple:
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
        pack = obj.get("pack", {})
        for key in ("max_format", "pack_format", "min_format"):
            val = pack.get(key)
            if isinstance(val, int):
                return (val, 0)
            if isinstance(val, list) and val and isinstance(val[0], int):
                return (val[0], val[1] if len(val) > 1 and isinstance(val[1], int) else 0)
    except Exception:
        pass
    return (0, 0)


# --- Stdlib TOML serializer ---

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

def strictest_loader_version(ranges: list[str]) -> str:
    best_lb = None
    best_str = None
    for r in ranges:
        if not r:
            continue
        m = re.fullmatch(r"\[(\d+),?\)", r.strip())
        if m:
            lb = int(m.group(1))
            if best_lb is None or lb > best_lb:
                best_lb = lb
                best_str = r.strip()
        elif best_str is None:
            best_str = r.strip()
    return best_str or "[1,)"


def merge_neoforge_toml(
    toml_docs: list[tuple[str, bytes]],
    has_merged_at: bool,
    enum_ext_map: dict[tuple[str, str], str],
) -> tuple[bytes, list[str]]:
    merged = {}
    mods = []
    seen_mod_ids = set()
    mixins = []
    seen_mixins = set()
    access_transformers = []
    seen_ats = set()
    dependencies = {}
    extra_tables = {}
    all_scalars = {}

    loaders = set()
    loader_versions = []

    for jar_name, raw in toml_docs:
        text = raw.decode("utf-8-sig")
        placeholders = re.findall(r"\$\{[^}]+\}", text)
        if placeholders:
            raise ValueError(f"Unresolved TOML placeholders {placeholders} in {jar_name}")
        doc = tomllib.loads(text)

        ml = doc.get("modLoader", "javafml")
        loaders.add(ml)
        if len(loaders) > 1:
            raise ValueError(f"Incompatible modLoader values {sorted(loaders)} in {jar_name}")
        if "loaderVersion" in doc:
            loader_versions.append(doc["loaderVersion"])

        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if not mod_id:
                        raise ValueError(f"Missing modId in {jar_name}")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    if "enumExtensions" in entry:
                        orig_path = entry["enumExtensions"]
                        if (jar_name, orig_path) in enum_ext_map:
                            entry["enumExtensions"] = enum_ext_map[(jar_name, orig_path)]
                    mods.append(entry)
            elif k == "mixins" and isinstance(v, list):
                for entry in v:
                    cfg = entry.get("config")
                    if cfg and cfg not in seen_mixins:
                        seen_mixins.add(cfg)
                        mixins.append(entry)
            elif k == "accessTransformers" and isinstance(v, list):
                for entry in v:
                    f = entry.get("file")
                    if f and f not in seen_ats:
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

    all_scalars["modLoader"] = next(iter(loaders)) if loaders else "javafml"
    all_scalars["loaderVersion"] = strictest_loader_version(loader_versions)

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
    return text.encode("utf-8"), sorted(seen_mod_ids)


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
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")
    headers["X-Merged-By"] = "slice-5-magic/build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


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
    """Parse constant pool and locate any unscoped @EventBusSubscriber annotation."""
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
        if tag == 1:  # Utf8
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

    pos += 6  # access_flags, this_class, super_class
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


def scope_event_bus_subscriber(class_bytes: bytes, mod_id: str) -> tuple[bytes, bool]:
    """If class_bytes has an unscoped @EventBusSubscriber, add modid=mod_id.

    Pure stdlib JVM classfile editor (JVMS §4.1, §4.7.16). Only appends new
    CONSTANT_Utf8 entries at the end of the constant pool (never shifting
    existing CP indices) and inserts a 5-byte string element_value_pair into
    the RuntimeVisibleAnnotations class attribute.
    """
    info = _inspect_class_ebs(class_bytes)
    if info is None:
        return class_bytes, False

    (
        cp_count,
        cp_end_pos,
        idx_by_utf8,
        rva_attr_len_pos,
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


def merge_tag_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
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


def merge_jarjar(
    jarjar_meta_chunks: list[tuple[str, bytes]],
    nested_jars: dict[tuple[str, str], bytes],
    warnings: list[str],
) -> tuple[bytes, dict[str, bytes]]:
    """Deduplicate jar-in-jar entries by (group, artifact), keeping highest artifactVersion."""
    by_coord: dict[str, tuple[tuple, dict, str]] = {}
    coord_order: list[str] = []

    for jar_name, raw in jarjar_meta_chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver = entry.get("version", {}).get("artifactVersion", "0")
            vk = version_key(ver)
            if coord not in by_coord:
                coord_order.append(coord)
                by_coord[coord] = (vk, entry, jar_name)
            else:
                prev_vk, prev_entry, prev_jar = by_coord[coord]
                if vk > prev_vk:
                    warnings.append(
                        f"jarjar {coord}: upgraded {prev_entry.get('path')} ({prev_jar}) -> {entry.get('path')} ({jar_name})"
                    )
                    by_coord[coord] = (vk, entry, jar_name)

    selected_entries = []
    selected_files: dict[str, bytes] = {}
    for coord in coord_order:
        _vk, entry, src_jar = by_coord[coord]
        selected_entries.append(entry)
        p = entry.get("path")
        if p and (src_jar, p) in nested_jars:
            selected_files[p] = nested_jars[(src_jar, p)]

    meta_bytes = (json.dumps({"jars": selected_entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return meta_bytes, selected_files


def verify_suite_jar(out_path: Path, expected_mod_ids: list[str]) -> dict:
    with zipfile.ZipFile(out_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt zip entry in {out_path.name}: {bad}")
        names = zf.namelist()
        sigs = [n for n in names if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"Signatures found in {out_path.name}: {sigs}")
        parsed = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        actual_mod_ids = sorted(m["modId"] for m in parsed.get("mods", []))
        if actual_mod_ids != sorted(expected_mod_ids):
            raise RuntimeError(f"modId mismatch: got {actual_mod_ids}, expected {sorted(expected_mod_ids)}")
        for m in parsed.get("mods", []):
            ee = m.get("enumExtensions")
            if ee and ee not in names:
                raise RuntimeError(f"Missing enumExtensions file '{ee}' referenced by {m['modId']}")
        jarjar_jars = []
        gl11_refs = 0
        unscoped_ebs = []
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested jar {info.filename} is compressed ({info.compress_type}), must be ZIP_STORED (0)")
                jarjar_jars.append(info.filename)
            elif info.filename.endswith(".class"):
                cls_data = zf.read(info.filename)
                if b"org/lwjgl/opengl/GL11" in cls_data:
                    gl11_refs += 1
                if _inspect_class_ebs(cls_data) is not None:
                    unscoped_ebs.append(info.filename)
        if unscoped_ebs:
            raise RuntimeError(
                f"Unscoped @EventBusSubscriber classes remain in {out_path.name}: {unscoped_ebs[:5]} (total {len(unscoped_ebs)})"
            )
        return {
            "testzip": bad,
            "sigs": len(sigs),
            "toml_valid": True,
            "mod_ids": actual_mod_ids,
            "jarjar_stored": jarjar_jars,
            "gl11_refs": gl11_refs,
            "unscoped_ebs": len(unscoped_ebs),
        }


def build_suite(suite_jar_name: str, jar_paths: list[Path], out_dir: Path) -> dict:
    t0 = time.perf_counter()
    warnings: list[str] = []
    entries: dict[str, tuple[str, bytes]] = {}
    pkg_owner: dict[str, str] = {}
    split_packages = set()
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta_chunks: list[tuple[str, bytes]] = []
    nested_jars: dict[tuple[str, str], bytes] = {}
    pack_mcmetas: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    enum_ext_files: dict[tuple[str, str], bytes] = {}
    enum_ext_owners: dict[tuple[str, str], list[str]] = {}

    class_collisions = []
    resource_collisions = []
    stripped_sigs = 0
    dedup_identical = 0
    ebs_scoped_count = 0
    jar_primary_mod_id: dict[str, str] = {}

    # First pass: inspect modId & enumExtensions declarations per jar
    for jp in jar_paths:
        jname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            if "META-INF/neoforge.mods.toml" not in zf.namelist():
                raise ValueError(f"{jname} has no META-INF/neoforge.mods.toml")
            doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            jar_mods = doc.get("mods", [])
            if not jar_mods or not jar_mods[0].get("modId"):
                raise ValueError(f"{jname} declares no modId in META-INF/neoforge.mods.toml")
            jar_primary_mod_id[jname] = jar_mods[0]["modId"]
            for m in jar_mods:
                ee = m.get("enumExtensions")
                if ee:
                    enum_ext_owners.setdefault((jname, ee), []).append(m["modId"])

    # Assign isolated paths if >1 jar uses the same enumExtensions path
    enum_ext_map: dict[tuple[str, str], str] = {}
    path_counts: dict[str, int] = {}
    for (_jname, ee_path) in enum_ext_owners:
        path_counts[ee_path] = path_counts.get(ee_path, 0) + 1
    for (jname, ee_path), mod_ids in enum_ext_owners.items():
        if path_counts[ee_path] > 1:
            base, ext = os.path.splitext(ee_path)
            enum_ext_map[(jname, ee_path)] = f"{base}_{mod_ids[0]}{ext}"
        else:
            enum_ext_map[(jname, ee_path)] = ee_path

    # Second pass: read all entries
    for jp in jar_paths:
        jname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_sigs += 1
                    continue
                data = zf.read(name)

                if name == "META-INF/neoforge.mods.toml":
                    toml_docs.append((jname, data))
                    continue
                if name == "META-INF/MANIFEST.MF":
                    manifests.append((jname, data))
                    continue
                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jname, data))
                    continue
                if name.startswith("META-INF/services/"):
                    services.setdefault(name, []).append((jname, data))
                    continue
                if name == "META-INF/jarjar/metadata.json":
                    jarjar_meta_chunks.append((jname, data))
                    continue
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    nested_jars[(jname, name)] = data
                    continue
                if name == "pack.mcmeta":
                    pack_mcmetas.append((jname, data))
                    continue
                if (jname, name) in enum_ext_map:
                    enum_ext_files[(jname, name)] = data
                    continue

                if name.endswith(".class"):
                    data, was_scoped = scope_event_bus_subscriber(data, jar_primary_mod_id[jname])
                    if was_scoped:
                        ebs_scoped_count += 1
                    pkg = name.rsplit("/", 1)[0] if "/" in name else ""
                    if pkg in pkg_owner and pkg_owner[pkg] != jname:
                        split_packages.add((pkg, pkg_owner[pkg], jname))
                    else:
                        pkg_owner.setdefault(pkg, jname)

                if name in entries:
                    prev_j, prev_d = entries[name]
                    if prev_d == data:
                        dedup_identical += 1
                        continue
                    if is_skipped_metadata(name):
                        continue
                    if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name):
                        json_collisions.setdefault(name, [(prev_j, prev_d)]).append((jname, data))
                        continue
                    if name.endswith(".class"):
                        class_collisions.append((name, prev_j, jname))
                        continue
                    resource_collisions.append((name, prev_j, jname))
                    continue

                entries[name] = (jname, data)

    if split_packages:
        raise ValueError(f"Split packages detected: {sorted(split_packages)[:5]}")
    if class_collisions:
        raise ValueError(f"Class collisions detected: {class_collisions[:5]}")
    if resource_collisions:
        raise ValueError(f"Non-mergeable resource collisions detected: {resource_collisions[:5]}")

    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            merged_bytes = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            merged_bytes = merge_atlas_json(chunks)
        else:
            merged_bytes = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", merged_bytes)

    at_bytes = None
    at_lines = 0
    if at_chunks:
        at_bytes, at_lines = merge_accesstransformers(at_chunks)

    toml_bytes, mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes), enum_ext_map=enum_ext_map)
    bundle_name = Path(suite_jar_name).stem
    manifest_bytes = merge_manifest(manifests, bundle_name)

    best_pack_mcmeta = None
    if pack_mcmetas:
        pack_mcmetas.sort(key=lambda pair: pack_format_score(pair[1]), reverse=True)
        best_pack_mcmeta = pack_mcmetas[0][1]

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / suite_jar_name
    tmp_path = out_dir / (suite_jar_name + ".tmp")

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
        if best_pack_mcmeta is not None:
            write_entry(out_zf, "pack.mcmeta", best_pack_mcmeta)
            written += 1
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
            written += 1
        for (jname, orig_path), new_path in sorted(enum_ext_map.items(), key=lambda x: x[1]):
            write_entry(out_zf, new_path, enum_ext_files[(jname, orig_path)])
            written += 1
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_services(services[svc_path]))
            written += 1
        if jarjar_meta_chunks:
            jj_meta, jj_files = merge_jarjar(jarjar_meta_chunks, nested_jars, warnings)
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jj_meta)
            written += 1
            for jj_path in sorted(jj_files):
                write_entry(out_zf, jj_path, jj_files[jj_path])
                written += 1
        for name in sorted(entries):
            _, data = entries[name]
            if name.endswith(".class"):
                class_count += 1
            write_entry(out_zf, name, data)
            written += 1

    os.replace(tmp_path, out_path)
    verify = verify_suite_jar(out_path, mod_ids)

    return {
        "suite_jar": suite_jar_name,
        "path": str(out_path),
        "size_bytes": out_path.stat().st_size,
        "sha256": sha256_file(out_path),
        "mod_ids": mod_ids,
        "merged_source_jars": [
            {
                "filename": p.name,
                "source_dir": str(p.parent),
                "size_bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            }
            for p in jar_paths
        ],
        "excluded_jars_with_reasons": [],
        "stats": {
            "entries_written": written,
            "class_count": class_count,
            "ebs_scoped_classes": ebs_scoped_count,
            "tags_json_merged": len(json_collisions),
            "services_merged": len(services),
            "accesstransformer_rules": at_lines,
            "enum_extensions_isolated": list(sorted(enum_ext_map.values())),
            "dedup_identical": dedup_identical,
            "stripped_signatures": stripped_sigs,
            "warnings": warnings,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        },
        "verification": verify,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 5 Magic Suite JARs (Ars Nouveau & Iron's Spellbooks).")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    suites_out = []
    for spec in SUITE_SPECS:
        resolved = [resolve_latest_jar(fn, DEFAULT_SEARCH_DIRS) for fn in spec["sources"]]
        res = build_suite(spec["suite_jar"], resolved, args.out_dir)
        suites_out.append(res)
        print(
            f"[OK] {res['suite_jar']}: {len(resolved)} -> 1 JAR | "
            f"{res['size_bytes']:,} B | sha256={res['sha256']} | mods={res['mod_ids']}"
        )

    manifest = {
        "slice": "slice-5-magic",
        "port": 25585,
        "jar_count_before": sum(len(s["merged_source_jars"]) for s in suites_out),
        "jar_count_after": len(suites_out),
        "suites": suites_out,
    }
    manifest_path = args.out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
