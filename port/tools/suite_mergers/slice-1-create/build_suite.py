#!/usr/bin/env python3
"""Reproducible stdlib Python builder for Create-Suite-26.4.jar (Slice 1).

Merges Create parent (create-26.4-6.0.11.jar) and all compatible JavaFML Create
addons into a single NeoForge 26.4 (FML 13) multi-mod JAR:

- Resolves latest source JARs across worktree test jars, port-26-jars, and
  v1.0.11 staging (picking newest mtime so no p3k/worldgen fixes are lost).
- Enforces strict compatibility gates (modLoader match, zero conflicting
  .class files, zero split packages).
- Automatically scopes unscoped @EventBusSubscriber annotations in JVM .class
  files with the originating source JAR's modId (pure Python stdlib) so
  listeners are not registered 19x in a multi-mod JAR.
- Merges META-INF/neoforge.mods.toml ([[mods]], [[mixins]], declared
  [[accessTransformers]], [[dependencies.*]], [modproperties.*]),
  META-INF/services/*, kubejs.plugins.txt, tags, atlases, and data_maps.
- Deduplicates META-INF/jarjar/* by highest version and stores all nested JARs
  uncompressed (ZIP_STORED).
- Preserves intentional addon recipe overrides over parent (createaddition's
  ochrum/tuff crushing recipes adding electrum_nugget).
- Strips JAR signatures (.SF/.RSA/.DSA/.EC), manifest digest sections,
  Automatic-Module-Name, and MixinConfigs manifest headers.
"""

import hashlib
import io
import json
import os
import re
import struct
import sys
import tomllib
import zipfile
from pathlib import Path

WORKTREE_JARS_DIR = Path(r"C:\oalgocraft\_worktrees\fix-p3k-loot-params-batch2\_test_jars")
PORT_JARS_DIR = Path(r"C:\oalgocraft\_build\port-26-jars")
STAGING_MODS_DIR = Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods")

OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-1-create")
SUITE_JAR_NAME = "Create-Suite-26.4.jar"

CANDIDATE_JARS = [
    # Parent MUST be first
    "create-26.4-6.0.11.jar",
    # Addons
    "bellsandwhistles-0.4.7-1.21.1.jar",
    "copycats-3.0.11+mc.26.4-neoforge.jar",
    "Create Encased-26.4-1.10.1-fix1.jar",
    "create_bb-1.0.8.jar",
    "create_connected-1.3.4-mc1.21.1.jar",
    "create_power_loader-2.0.5-mc1.21.1.jar",
    "create-access-denied-0.0.4+c6.0.10.mc26.4.jar",
    "createaddition-1.7.3.jar",
    "createdeco-2.1.4.jar",
    "createdieselgenerators-1.21.1-1.3.16.jar",
    "create-dragons-plus-1.11.9.jar",
    "create-enchantment-industry-2.5.4b.jar",
    "create-new-age-1.2.1+neoforge-mc26.4.jar",
    "createoreexcavation-26.4-1.6.8.jar",
    "createthreadedtrains-neoforge-26.4-1.0.0-26.4.jar",
    "direct_chute-1.1.2-26.4.jar",
    "garnished-2.1.9.2+26.4.jar",
    "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
    "sliceanddice-4.3.4+26.4.jar",
]

# Intentional addon overrides over parent data files (loaded AFTER parent in NeoForge)
ADDON_OVERRIDE_ALLOWLIST = {
    ("create-26.4-6.0.11.jar", "createaddition-1.7.3.jar", "data/create/recipe/crushing/ochrum.json"),
    ("create-26.4-6.0.11.jar", "createaddition-1.7.3.jar", "data/create/recipe/crushing/ochrum_recycling.json"),
    ("create-26.4-6.0.11.jar", "createaddition-1.7.3.jar", "data/create/recipe/crushing/tuff.json"),
    ("create-26.4-6.0.11.jar", "createaddition-1.7.3.jar", "data/create/recipe/crushing/tuff_recycling.json"),
}

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_META_NAMES = {
    "pack.mcmeta",
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}
EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;"
ENTRY_TIMESTAMP = (2026, 1, 1, 0, 0, 0)


# --- Helpers ---

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def resolve_latest_jar(filename: str) -> Path:
    """Resolve the newest copy of filename across worktree, port-26-jars, and staging."""
    wt = WORKTREE_JARS_DIR / filename
    if wt.is_file():
        return wt
    candidates = []
    for d in (PORT_JARS_DIR, STAGING_MODS_DIR):
        p = d / filename
        if p.is_file():
            candidates.append(p)
    if not candidates:
        raise FileNotFoundError(f"Source jar not found in any search dir: {filename}")
    # Pick the newest by mtime (preserves patched staging jars AND newer port-26-jars like garnished)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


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


def is_skipped_metadata(name: str) -> bool:
    if name in SKIPPED_META_NAMES:
        return True
    if name.startswith(".cache/"):
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (base == "LICENSE" or base.startswith("LICENSE.") or base.startswith("LICENSE-"))


def version_sort_key(ver_str: str):
    parts = re.split(r"(\d+)", ver_str or "")
    out = []
    for p in parts:
        if p.isdigit():
            out.append((1, int(p), ""))
        elif p:
            out.append((0, 0, p))
    return tuple(out)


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
    # u2 type_index, u2 num_element_value_pairs
    num_pairs = struct.unpack_from(">H", data, pos + 2)[0]
    pos += 4
    for _ in range(num_pairs):
        pos += 2  # element_name_index
        pos = _skip_element_value(data, pos)
    return pos


def scope_event_bus_subscriber(class_bytes: bytes, mod_id: str) -> tuple[bytes, bool]:
    """If class_bytes has an unscoped @EventBusSubscriber, add modid=mod_id.

    Pure stdlib JVM classfile editor (JVMS §4.1, §4.7.16). Only appends new
    CONSTANT_Utf8 entries at the end of the constant pool (never shifting
    existing CP indices) and inserts a 5-byte string element_value_pair into
    the RuntimeVisibleAnnotations class attribute.
    """
    if b"EventBusSubscriber" not in class_bytes:
        return class_bytes, False

    if len(class_bytes) < 10 or struct.unpack_from(">I", class_bytes, 0)[0] != 0xCAFEBABE:
        return class_bytes, False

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
        elif tag in (3, 4):  # Integer, Float
            pos += 4
            i += 1
        elif tag in (5, 6):  # Long, Double (2 CP slots)
            pos += 8
            i += 2
        elif tag in (7, 8, 16, 19, 20):  # Class, String, MethodType, Module, Package
            pos += 2
            i += 1
        elif tag in (9, 10, 11, 12, 17, 18):  # Fieldref, Methodref, InterfaceMethodref, NameAndType, Dynamic, InvokeDynamic
            pos += 4
            i += 1
        elif tag == 15:  # MethodHandle
            pos += 3
            i += 1
        else:
            raise ValueError(f"Unsupported constant pool tag {tag} at index {i}")

    cp_end_pos = pos

    if EBS_DESC not in idx_by_utf8:
        return class_bytes, False

    # access_flags(2), this_class(2), super_class(2), interfaces_count(2)
    pos += 6
    iface_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2 + iface_count * 2

    # fields
    fields_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2
    for _ in range(fields_count):
        pos += 6
        attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(attr_count):
            attr_len = struct.unpack_from(">I", class_bytes, pos + 2)[0]
            pos += 6 + attr_len

    # methods
    methods_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2
    for _ in range(methods_count):
        pos += 6
        attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(attr_count):
            attr_len = struct.unpack_from(">I", class_bytes, pos + 2)[0]
            pos += 6 + attr_len

    # class attributes
    class_attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2

    rva_attr_len_pos = None
    target_ann_pos = None
    target_ann_pairs_pos = None
    target_ann_end_pos = None
    existing_modid_val_idx_pos = None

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
                    rva_attr_len_pos = attr_len_pos
                    target_ann_pos = ann_start
                    target_ann_pairs_pos = pairs_pos
                    target_ann_end_pos = apos
                    existing_modid_val_idx_pos = empty_modid_val_pos
                    break
        pos = attr_body_end

    if target_ann_pos is None:
        return class_bytes, False

    # Prepare new CP entries if needed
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
        # Increment RuntimeVisibleAnnotations attribute_length by 5
        old_attr_len = struct.unpack_from(">I", out, rva_attr_len_pos + cp_delta)[0]
        struct.pack_into(">I", out, rva_attr_len_pos + cp_delta, old_attr_len + 5)
        # Increment num_element_value_pairs by 1
        old_pairs = struct.unpack_from(">H", out, target_ann_pairs_pos + cp_delta)[0]
        struct.pack_into(">H", out, target_ann_pairs_pos + cp_delta, old_pairs + 1)
        # Insert element_value_pair: u2 key_idx, u1 's', u2 val_idx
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


# --- Mergers ---

def merge_line_file(chunks: list[tuple[str, bytes]]) -> bytes:
    lines, seen = [], set()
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
    lines, seen = [], set()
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
            key, val = key.strip(), val.strip()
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
    headers["X-Merged-By"] = "build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_tag_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values, seen, replace = [], set(), False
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
    merged_sources, seen = [], set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for src in obj.get("sources", []):
            key = canonical_json_key(src)
            if key not in seen:
                seen.add(key)
                merged_sources.append(src)
    return (json.dumps({"sources": merged_sources}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_datamap_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values, replace = {}, False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"data_map {path} has replace=true in {jar_name}")
        for k, v in obj.get("values", {}).items():
            if k in merged_values and merged_values[k] != v:
                warnings.append(f"data_map {path} conflict on key '{k}' in {jar_name} (kept first)")
            else:
                merged_values[k] = v
    result = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_enum_extensions(chunks: list[tuple[str, bytes]]) -> bytes:
    entries, seen = [], set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("entries", []):
            key = canonical_json_key(entry)
            if key not in seen:
                seen.add(key)
                entries.append(entry)
    return (json.dumps({"entries": entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def build_create_suite() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / SUITE_JAR_NAME

    resolved: list[tuple[str, Path]] = []
    for fname in CANDIDATE_JARS:
        resolved.append((fname, resolve_latest_jar(fname)))

    # --- Phase 1: Compatibility gate per candidate jar ---
    parent_loader = None
    accepted: list[tuple[str, Path, dict]] = []
    excluded: list[dict] = []

    seen_classes: dict[str, tuple[str, bytes]] = {}
    seen_pkgs: dict[str, str] = {}
    seen_mod_ids: dict[str, str] = {}

    for fname, path in resolved:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if "META-INF/neoforge.mods.toml" not in names:
                excluded.append({"jar": fname, "source": str(path), "reason": "Missing META-INF/neoforge.mods.toml"})
                continue
            try:
                doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            except Exception as exc:
                excluded.append({"jar": fname, "source": str(path), "reason": f"Invalid neoforge.mods.toml: {exc}"})
                continue

            ml = doc.get("modLoader", "")
            if parent_loader is None:
                parent_loader = ml
            elif ml != parent_loader:
                excluded.append({
                    "jar": fname,
                    "source": str(path),
                    "reason": (
                        f"Incompatible modLoader '{ml}' (loaderVersion={doc.get('loaderVersion')!r}) "
                        f"vs parent '{parent_loader}'; NEVER mix kotlinforforge with javafml"
                    ),
                })
                continue

            mids = [m.get("modId") for m in doc.get("mods", []) if m.get("modId")]
            dup_mid = [m for m in mids if m in seen_mod_ids]
            if dup_mid:
                excluded.append({
                    "jar": fname,
                    "source": str(path),
                    "reason": f"Duplicate modId {dup_mid} already provided by {seen_mod_ids[dup_mid[0]]}",
                })
                continue

            # Check class collisions & split packages before accepting
            cls_conflict = None
            pkg_conflict = None
            jar_classes: dict[str, bytes] = {}
            jar_pkgs: set[str] = set()
            for en in names:
                if en.endswith("/") or not en.endswith(".class"):
                    continue
                data = zf.read(en)
                pkg = en.rsplit("/", 1)[0] if "/" in en else ""
                jar_pkgs.add(pkg)
                if pkg in seen_pkgs and seen_pkgs[pkg] != fname:
                    pkg_conflict = (pkg, seen_pkgs[pkg])
                    break
                if en in seen_classes and seen_classes[en][1] != data:
                    cls_conflict = (en, seen_classes[en][0])
                    break
                jar_classes[en] = data

            if cls_conflict:
                excluded.append({
                    "jar": fname,
                    "source": str(path),
                    "reason": f"Non-identical .class collision on {cls_conflict[0]} vs {cls_conflict[1]}",
                })
                continue
            if pkg_conflict:
                excluded.append({
                    "jar": fname,
                    "source": str(path),
                    "reason": f"Split package {pkg_conflict[0]} vs {pkg_conflict[1]}",
                })
                continue

            for m in mids:
                seen_mod_ids[m] = fname
            for en, data in jar_classes.items():
                seen_classes.setdefault(en, (fname, data))
            for pkg in jar_pkgs:
                seen_pkgs.setdefault(pkg, fname)

            accepted.append((fname, path, doc))

    # --- Phase 2: Merge all accepted JARs ---
    warnings: list[str] = []
    entries: dict[str, tuple[str, bytes]] = {}
    manifests: list[tuple[str, bytes]] = []
    declared_at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    kubejs_plugins: list[tuple[str, bytes]] = []
    enum_ext_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}

    # Jar-in-Jar deduplicated by group:artifact -> highest version
    jarjar_winners: dict[str, tuple[tuple, dict, bytes, str]] = {}

    # Highest pack_format tracking
    best_pack_format = 0
    best_pack_mcmeta = None

    # TOML merge accumulators
    merged_mods: list[dict] = []
    merged_mixins: list[dict] = []
    seen_mixins: set[str] = set()
    merged_deps: dict[str, list[dict]] = {}
    merged_extra_tables: dict[str, dict] = {}
    used_logo_paths: set[str] = set()

    stripped_signatures = 0
    ebs_scoped_count = 0
    addon_overrides_applied: list[str] = []

    for fname, path, doc in accepted:
        mods_in_jar = doc.get("mods", [])
        primary_mod_id = mods_in_jar[0]["modId"] if len(mods_in_jar) == 1 else None
        declared_at_files = {a.get("file") for a in doc.get("accessTransformers", []) if a.get("file")}

        # Map any colliding logoFile to a unique per-mod filename
        logo_renames: dict[str, str] = {}
        top_logo = doc.get("logoFile")
        for m in mods_in_jar:
            m_copy = dict(m)
            lf = m_copy.get("logoFile") or top_logo
            if lf:
                if lf in used_logo_paths:
                    base = os.path.basename(lf)
                    new_lf = f"{m_copy['modId']}_{base}"
                    logo_renames[lf] = new_lf
                    m_copy["logoFile"] = new_lf
                    used_logo_paths.add(new_lf)
                else:
                    m_copy["logoFile"] = lf
                    used_logo_paths.add(lf)
            merged_mods.append(m_copy)

        for mx in doc.get("mixins", []):
            cfg = mx.get("config")
            if cfg and cfg not in seen_mixins:
                seen_mixins.add(cfg)
                merged_mixins.append(dict(mx))

        for dep_owner, dep_list in doc.get("dependencies", {}).items():
            target = merged_deps.setdefault(dep_owner, [])
            for dep in dep_list:
                if dep not in target:
                    target.append(dict(dep))

        for k, v in doc.items():
            if k in (
                "modLoader", "loaderVersion", "license", "licenseURL", "issueTrackerURL",
                "showAsResourcePack", "showAsDataPack", "clientSideOnly", "logoFile",
                "mods", "mixins", "accessTransformers", "dependencies",
            ):
                continue
            if isinstance(v, dict):
                dst = merged_extra_tables.setdefault(k, {})
                for sk, sv in v.items():
                    dst[sk] = sv

        with zipfile.ZipFile(path, "r") as zf:
            # Handle Jar-in-Jar metadata + inner jars first so we skip superseded inner jars
            jarjar_paths_in_jar: set[str] = set()
            if "META-INF/jarjar/metadata.json" in zf.namelist():
                jobj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
                for jentry in jobj.get("jars", []):
                    jpath = jentry.get("path", "")
                    if not jpath:
                        continue
                    jarjar_paths_in_jar.add(jpath)
                    ident = jentry.get("identifier", {})
                    coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                    ver_str = jentry.get("version", {}).get("artifactVersion", "")
                    vkey = version_sort_key(ver_str)
                    inner_bytes = zf.read(jpath)
                    if coord not in jarjar_winners or vkey > jarjar_winners[coord][0]:
                        jarjar_winners[coord] = (vkey, jentry, inner_bytes, fname)

            for info in zf.infolist():
                en = info.filename
                if en.endswith("/"):
                    continue
                if is_signature_file(en):
                    stripped_signatures += 1
                    continue
                if en == "META-INF/jarjar/metadata.json" or en in jarjar_paths_in_jar:
                    continue

                data = zf.read(en)

                if en == "META-INF/neoforge.mods.toml":
                    continue
                if en == "META-INF/MANIFEST.MF":
                    manifests.append((fname, data))
                    continue
                if en == "META-INF/accesstransformer.cfg":
                    # Only merge ATs from jars that ACTUALLY declare them in neoforge.mods.toml!
                    if en in declared_at_files:
                        declared_at_chunks.append((fname, data))
                    continue
                if en.startswith("META-INF/services/"):
                    services.setdefault(en, []).append((fname, data))
                    continue
                if en == "kubejs.plugins.txt":
                    kubejs_plugins.append((fname, data))
                    continue
                if en == "META-INF/enumextensions.json":
                    enum_ext_chunks.append((fname, data))
                    continue
                if en == "pack.mcmeta":
                    try:
                        pm = json.loads(data.decode("utf-8-sig"))
                        pf = pm.get("pack", {}).get("pack_format", 0)
                        if isinstance(pf, int) and pf > best_pack_format:
                            best_pack_format = pf
                            best_pack_mcmeta = pm
                    except Exception:
                        pass
                    continue

                # Apply logo rename if this file is a colliding per-mod logoFile
                out_name = logo_renames.get(en, en)

                # Scope unscoped @EventBusSubscriber annotations in single-mod JARs
                if out_name.endswith(".class") and primary_mod_id is not None:
                    data, was_patched = scope_event_bus_subscriber(data, primary_mod_id)
                    if was_patched:
                        ebs_scoped_count += 1

                if out_name in entries:
                    prev_jar, prev_data = entries[out_name]
                    if prev_data == data:
                        continue
                    if is_skipped_metadata(out_name):
                        continue
                    if out_name in ("icon.png", "logo.png"):
                        # Unreferenced icon.png from another addon (e.g. create_bb)
                        continue
                    if (prev_jar, fname, out_name) in ADDON_OVERRIDE_ALLOWLIST:
                        entries[out_name] = (fname, data)
                        addon_overrides_applied.append(f"{out_name} ({prev_jar} -> {fname})")
                        continue
                    if is_tag_json(out_name) or is_atlas_json(out_name) or is_datamap_json(out_name):
                        json_collisions.setdefault(out_name, [(prev_jar, prev_data)]).append((fname, data))
                        continue
                    raise ValueError(f"Unhandled non-identical resource collision: {out_name} ({prev_jar} vs {fname})")

                entries[out_name] = (fname, data)

    # Apply JSON merges
    merged_json_count = 0
    for jpath, chunks in json_collisions.items():
        if is_tag_json(jpath):
            mbytes = merge_tag_json(chunks, warnings, jpath)
        elif is_atlas_json(jpath):
            mbytes = merge_atlas_json(chunks)
        else:
            mbytes = merge_datamap_json(chunks, warnings, jpath)
        entries[jpath] = ("<merged>", mbytes)
        merged_json_count += 1

    # Assemble merged AT
    at_bytes = None
    at_rule_count = 0
    if declared_at_chunks:
        at_bytes, at_rule_count = merge_accesstransformers(declared_at_chunks)

    # Assemble merged neoforge.mods.toml
    merged_toml: dict = {
        "modLoader": "javafml",
        "loaderVersion": "[13,)",
        "license": "MIT / LGPL-3.0 (see individual mods)",
        "issueTrackerURL": "https://github.com/Creators-of-Create/Create/issues",
    }
    if at_bytes is not None:
        merged_toml["accessTransformers"] = [{"file": "META-INF/accesstransformer.cfg"}]
    if merged_mixins:
        merged_toml["mixins"] = merged_mixins
    merged_toml["mods"] = merged_mods
    if merged_deps:
        merged_toml["dependencies"] = merged_deps
    for k, v in merged_extra_tables.items():
        merged_toml[k] = v

    toml_text = serialize_toml(merged_toml)
    tomllib.loads(toml_text)  # round-trip validate
    toml_bytes = toml_text.encode("utf-8")

    # Verify every declared mixin config exists in entries
    for mx in merged_mixins:
        cfg = mx["config"]
        if cfg not in entries:
            raise ValueError(f"Declared mixin config missing from merged entries: {cfg}")

    # Assemble pack.mcmeta (keep highest pack_format)
    pack_obj = {
        "pack": {
            "description": "Create Suite Resources",
            "pack_format": best_pack_format or 15,
        }
    }
    pack_bytes = (json.dumps(pack_obj, indent=2) + "\n").encode("utf-8")

    # Assemble MANIFEST.MF
    bundle_title = out_path.stem
    manifest_bytes = merge_manifest(manifests, bundle_title)

    # Assemble Jar-in-Jar metadata.json + nested JARs
    jarjar_entries_list = []
    jarjar_files: dict[str, bytes] = {}
    for coord in sorted(jarjar_winners):
        _vkey, jentry, inner_bytes, _src = jarjar_winners[coord]
        jarjar_entries_list.append(jentry)
        jarjar_files[jentry["path"]] = inner_bytes
    jarjar_meta_bytes = (json.dumps({"jars": jarjar_entries_list}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # --- Phase 3: Write Suite JAR ---
    tmp_path = out_path.with_suffix(".jar.tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes):
        zi = zipfile.ZipInfo(name, date_time=ENTRY_TIMESTAMP)
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)

    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        write_entry(out_zf, "pack.mcmeta", pack_bytes)
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_line_file(services[svc_path]))
        if kubejs_plugins:
            write_entry(out_zf, "kubejs.plugins.txt", merge_line_file(kubejs_plugins))
        if enum_ext_chunks:
            write_entry(out_zf, "META-INF/enumextensions.json", merge_enum_extensions(enum_ext_chunks))
        if jarjar_entries_list:
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jarjar_meta_bytes)
            for jpath in sorted(jarjar_files):
                write_entry(out_zf, jpath, jarjar_files[jpath])

        for name in sorted(entries):
            write_entry(out_zf, name, entries[name][1])

    os.replace(tmp_path, out_path)

    # --- Phase 4: Self-verify output JAR ---
    with zipfile.ZipFile(out_path, "r") as vzf:
        bad = vzf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed on {bad}")
        vnames = vzf.namelist()
        if len(vnames) != len(set(vnames)):
            raise RuntimeError("Duplicate ZIP entries detected")
        sigs = [n for n in vnames if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"Signature files leaked: {sigs}")
        parsed = tomllib.loads(vzf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = sorted(m["modId"] for m in parsed.get("mods", []))
        nested_jars = [n for n in vnames if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
        for nj in nested_jars:
            ni = vzf.getinfo(nj)
            if ni.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Nested jar not ZIP_STORED: {nj} (compress_type={ni.compress_type})")
            with zipfile.ZipFile(io.BytesIO(vzf.read(nj)), "r") as nzf:
                nbad = nzf.testzip()
                if nbad is not None:
                    raise RuntimeError(f"Corrupt nested jar {nj}: {nbad}")

    suite_sha = sha256_file(out_path)
    manifest_data = {
        "suite_jar": str(out_path),
        "suite_filename": SUITE_JAR_NAME,
        "sha256": suite_sha,
        "size_bytes": out_path.stat().st_size,
        "merged_count": len(accepted),
        "mod_ids": out_mod_ids,
        "merged_source_jars": [
            {
                "jar": fname,
                "source_path": str(path),
                "sha256": sha256_file(path),
                "mod_ids": [m["modId"] for m in doc.get("mods", [])],
            }
            for fname, path, doc in accepted
        ],
        "excluded_jars_with_reasons": excluded,
        "stats": {
            "ebs_scoped_classes": ebs_scoped_count,
            "declared_at_rules": at_rule_count,
            "json_merged": merged_json_count,
            "kubejs_plugins_merged": len(kubejs_plugins),
            "jarjar_count": len(nested_jars),
            "jarjar_deduped": sorted(jarjar_files.keys()),
            "pack_format": best_pack_format,
            "addon_overrides_applied": addon_overrides_applied,
            "stripped_signatures": stripped_signatures,
            "warnings": warnings,
        },
    }

    manifest_path = OUT_DIR / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest_data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    return manifest_data


if __name__ == "__main__":
    result = build_create_suite()
    print(json.dumps({
        "suite_jar": result["suite_jar"],
        "sha256": result["sha256"],
        "size_bytes": result["size_bytes"],
        "merged_count": result["merged_count"],
        "mod_ids": result["mod_ids"],
        "excluded": result["excluded_jars_with_reasons"],
        "stats": result["stats"],
    }, indent=2, ensure_ascii=False))
