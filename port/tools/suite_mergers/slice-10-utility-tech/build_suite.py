#!/usr/bin/env python3
"""Reproducible stdlib-only builder for Slice 10 (Utility & Tech) NeoForge 26.4 Mod Suites.

Builds 6 verified multi-mod suite JARs from latest OalgoCraft 26.4 inputs:
  (A) SuperMartijn642-Suite-26.4.jar (9 jars -> 1)
  (B) Balm-Suite-26.4.jar            (6 jars -> 1; excludes craftingtweaks)
  (C) FancyMenu-Suite-26.4.jar       (4 jars -> 1)
  (D) EnderIO-Suite-26.4.jar         (2 jars -> 1; strips redundant embedded endercore jarjar)
  (E) Curios-Suite-26.4.jar          (2 jars -> 1)
  (F) McJty-Suite-26.4.jar           (2 jars -> 1; expands 5-mod McJty-Suite + xnetgases)

Input resolution picks the newest jar across priority dirs (preserving all p2/p3 fixes),
and writes all output suites + manifest.json into --out-dir (default: script directory).
Never modifies staging or live server directories.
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

DEFAULT_SEARCH_DIRS = [
    r"C:\oalgocraft\_worktrees\fix-p3k-loot-params-batch2\_test_jars",
    r"C:\oalgocraft\_release_staging\v1.0.11\mods",
    r"C:\oalgocraft\_build\port-26-jars",
]

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}

SUITE_SPECS = [
    {
        "suite_jar": "SuperMartijn642-Suite-26.4.jar",
        "slice_key": "A",
        "jars": [
            "supermartijn642corelib-1.1.28.1-neoforge-mc26.4.jar",
            "supermartijn642configlib-1.1.8-neoforge-mc26.4.jar",
            "chunkloaders-1.2.9-neoforge-mc26.4.jar",
            "connectedglass-1.1.14-neoforge-mc26.4.jar",
            "fusion-1.3.17-neoforge-mc26.4.jar",
            "itemcollectors-1.1.12-neoforge-mc26.4.jar",
            "rechiseled-1.3.0-neoforge-mc26.4.jar",
            "simplemagnets-1.1.12.2-neoforge-mc26.4.jar",
            "trashcans-1.1.2-neoforge-mc26.4.jar",
        ],
        "excluded": [],
        "rename_banners": True,
        "skip_datagen_cache": True,
    },
    {
        "suite_jar": "Balm-Suite-26.4.jar",
        "slice_key": "B",
        "jars": [
            "balm-neoforge-26.4-26.4.0.3.jar",
            "cookingforblockheads-neoforge-26.4-26.4.0.1.jar",
            "defaultoptions-neoforge-26.4-26.4.0.1.jar",
            "farmingforblockheads-neoforge-26.4-26.4.0.1.jar",
            "inventoryessentials-neoforge-26.4-26.4.0.1.jar",
            "waystones-neoforge-26.4-26.4.0.1.jar",
        ],
        "excluded": [
            {
                "jar": "craftingtweaks-neoforge-26.4-26.4.0.1.jar",
                "mod_id": "craftingtweaks",
                "reason": (
                    "ModFileJsonCompatLoader.load() iterates Balm.platform().loadedPrimaryModIds() "
                    "(every IModInfo in ModList.getMods(), not deduplicated per IModFile) and invokes "
                    "visitModResources(modId, 'craftingtweaks/grids', ...), appending every grid JSON "
                    "to ArrayList CraftingTweaksProviderManager.craftingGridProviders and ArrayList "
                    "CraftingGridBuilderImpl.grids. Merging craftingtweaks into a multi-mod JAR causes "
                    "craftingtweaks/grids/*.json (ae2, ae2_wireless, toms_storage, etc.) to register N "
                    "times and spawn duplicate overlapping Crafting Tweaks buttons."
                ),
            }
        ],
    },
    {
        "suite_jar": "FancyMenu-Suite-26.4.jar",
        "slice_key": "C",
        "jars": [
            "fancymenu_neoforge_3.11.3_MC_26.4.jar",
            "konkrete_neoforge_1.11.2_MC_26.4.jar",
            "melody_neoforge_1.0.18_MC_26.4.jar",
            "justzoom_neoforge_3.1.1_MC_26.4.jar",
        ],
        "excluded": [],
    },
    {
        "suite_jar": "EnderIO-Suite-26.4.jar",
        "slice_key": "D",
        "jars": [
            "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar",
            "endercore-1.0.0.0-port-26.4+51b5c4ad37.jar",
        ],
        "excluded": [],
        "default_loader": ("javafml", "[1,)"),
    },
    {
        "suite_jar": "Curios-Suite-26.4.jar",
        "slice_key": "E",
        "jars": [
            "curios-neoforge-18.0.0-beta.2+26.4.jar",
            "curiousarmorstands-8.0.0.jar",
        ],
        "excluded": [],
        "loader_version_override": "[4,)",
    },
    {
        "suite_jar": "McJty-Suite-26.4.jar",
        "slice_key": "F",
        "jars": [
            "McJty-Suite-26.4.jar",
            "xnetgases-26.4-6.0.2-26.4.jar",
        ],
        "excluded": [],
        "resolve_jar_versions": True,
    },
]


# --- Utility helpers ---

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
    if name in SKIPPED_META_NAMES:
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (base == "LICENSE" or base.startswith("LICENSE.") or base.startswith("LICENSE-"))


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


# --- Pure-stdlib JVMS RuntimeVisibleAnnotations patcher for @EventBusSubscriber ---

_EBS_DESC = b"Lnet/neoforged/fml/common/EventBusSubscriber;"
_CP_FIXED_SIZES = {
    3: 4, 4: 4,        # Integer, Float
    5: 8, 6: 8,        # Long, Double (2 CP slots)
    7: 2, 8: 2,        # Class, String
    9: 4, 10: 4, 11: 4, 12: 4,  # Fieldref, Methodref, InterfaceMethodref, NameAndType
    15: 3,             # MethodHandle
    16: 2,             # MethodType
    17: 4, 18: 4,      # Dynamic, InvokeDynamic
    19: 2, 20: 2,      # Module, Package
}


def _skip_element_value(buf: bytes, pos: int) -> int:
    tag = chr(buf[pos])
    pos += 1
    if tag in "BCDFIJSZs" or tag == "c":
        return pos + 2
    if tag == "e":
        return pos + 4
    if tag == "@":
        return _skip_annotation(buf, pos)
    if tag == "[":
        count = struct.unpack_from(">H", buf, pos)[0]
        pos += 2
        for _ in range(count):
            pos = _skip_element_value(buf, pos)
        return pos
    raise ValueError(f"Unsupported JVMS element_value tag: {tag!r}")


def _skip_annotation(buf: bytes, pos: int) -> int:
    _type_idx, num_pairs = struct.unpack_from(">HH", buf, pos)
    pos += 4
    for _ in range(num_pairs):
        pos += 2  # element_name_index
        pos = _skip_element_value(buf, pos)
    return pos


def inject_eventbus_modid(class_bytes: bytes, source_mod_id: str) -> tuple[bytes, bool]:
    """Ensure every @net.neoforged.fml.common.EventBusSubscriber annotation on a class
    carries an explicit modid = source_mod_id so NeoForge FML 13 AutomaticEventSubscriber
    does not subscribe the class to every other mod in a multi-mod suite JAR.

    Pure stdlib JVMS parser: appends at most 2 CONSTANT_Utf8 entries to the constant pool
    and updates ONLY the class-level RuntimeVisibleAnnotations attribute. All fields,
    methods, Code, and StackMapTable bytes remain 100% untouched.
    """
    if _EBS_DESC not in class_bytes or not source_mod_id:
        return class_bytes, False

    magic = struct.unpack_from(">I", class_bytes, 0)[0]
    if magic != 0xCAFEBABE:
        return class_bytes, False

    cp_count = struct.unpack_from(">H", class_bytes, 8)[0]
    pos = 10
    utf8_by_idx = {}
    idx_by_utf8 = {}
    i = 1
    while i < cp_count:
        tag = class_bytes[pos]
        pos += 1
        if tag == 1:  # CONSTANT_Utf8
            length = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            raw_u8 = class_bytes[pos:pos + length]
            pos += length
            utf8_by_idx[i] = raw_u8
            idx_by_utf8.setdefault(raw_u8, i)
            i += 1
        else:
            size = _CP_FIXED_SIZES.get(tag)
            if size is None:
                raise ValueError(f"Unknown constant pool tag {tag} at index {i}")
            pos += size
            i += 2 if tag in (5, 6) else 1
    cp_end = pos

    # Skip access_flags, this_class, super_class
    pos += 6
    # Skip interfaces
    ifaces_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2 + ifaces_count * 2
    # Skip fields and methods
    for _section in range(2):
        count = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(count):
            pos += 6  # access_flags, name_index, descriptor_index
            acount = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            for _ in range(acount):
                alen = struct.unpack_from(">I", class_bytes, pos + 2)[0]
                pos += 6 + alen

    attrs_start = pos
    attrs_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2

    new_cp_entries = []
    next_cp_idx = cp_count

    def ensure_utf8(raw_b: bytes) -> int:
        nonlocal next_cp_idx
        existing = idx_by_utf8.get(raw_b)
        if existing is not None:
            return existing
        idx = next_cp_idx
        next_cp_idx += 1
        new_cp_entries.append(struct.pack(">BH", 1, len(raw_b)) + raw_b)
        idx_by_utf8[raw_b] = idx
        utf8_by_idx[idx] = raw_b
        return idx

    rebuilt_attrs = bytearray()
    rebuilt_attrs += struct.pack(">H", attrs_count)
    modified = False

    for _ in range(attrs_count):
        attr_name_idx, attr_len = struct.unpack_from(">HI", class_bytes, pos)
        body_start = pos + 6
        body_end = body_start + attr_len
        pos = body_end

        if utf8_by_idx.get(attr_name_idx) != b"RuntimeVisibleAnnotations":
            rebuilt_attrs += class_bytes[body_start - 6:body_end]
            continue

        num_anns = struct.unpack_from(">H", class_bytes, body_start)[0]
        apos = body_start + 2
        new_body = bytearray(struct.pack(">H", num_anns))
        attr_modified = False

        for _ in range(num_anns):
            ann_start = apos
            type_idx, num_pairs = struct.unpack_from(">HH", class_bytes, apos)
            apos += 4
            if utf8_by_idx.get(type_idx) != _EBS_DESC:
                for _ in range(num_pairs):
                    apos += 2
                    apos = _skip_element_value(class_bytes, apos)
                new_body += class_bytes[ann_start:apos]
                continue

            # Inspect element_value_pairs of @EventBusSubscriber
            kept_pairs = bytearray()
            kept_count = 0
            has_nonempty_modid = False
            for _ in range(num_pairs):
                pair_start = apos
                elem_name_idx = struct.unpack_from(">H", class_bytes, apos)[0]
                val_start = apos + 2
                apos = _skip_element_value(class_bytes, val_start)
                if utf8_by_idx.get(elem_name_idx) == b"modid":
                    val_tag = chr(class_bytes[val_start])
                    val_idx = struct.unpack_from(">H", class_bytes, val_start + 1)[0]
                    val_bytes = utf8_by_idx.get(val_idx, b"") if val_tag == "s" else b""
                    if val_bytes:
                        has_nonempty_modid = True
                        kept_pairs += class_bytes[pair_start:apos]
                        kept_count += 1
                    else:
                        # Replace empty modid="" below
                        pass
                else:
                    kept_pairs += class_bytes[pair_start:apos]
                    kept_count += 1

            if has_nonempty_modid:
                new_body += class_bytes[ann_start:apos]
            else:
                modid_key_idx = ensure_utf8(b"modid")
                modid_val_idx = ensure_utf8(source_mod_id.encode("utf-8"))
                kept_pairs += struct.pack(">HBH", modid_key_idx, ord("s"), modid_val_idx)
                kept_count += 1
                new_body += struct.pack(">HH", type_idx, kept_count) + kept_pairs
                attr_modified = True
                modified = True

        if attr_modified:
            rebuilt_attrs += struct.pack(">HI", attr_name_idx, len(new_body)) + new_body
        else:
            rebuilt_attrs += class_bytes[body_start - 6:body_end]

    if not modified:
        return class_bytes, False

    out = bytearray()
    out += class_bytes[:8]
    out += struct.pack(">H", next_cp_idx)
    out += class_bytes[10:cp_end]
    for entry in new_cp_entries:
        out += entry
    out += class_bytes[cp_end:attrs_start]
    out += rebuilt_attrs
    return bytes(out), True


def parse_version_tuple(ver: str):
    parts = re.findall(r"\d+|[a-zA-Z]+", ver or "")
    out = []
    for p in parts:
        if p.isdigit():
            out.append((1, int(p), ""))
        else:
            out.append((0, 0, p.lower()))
    return tuple(out)


def parse_manifest_headers(raw: bytes) -> dict:
    text = raw.decode("utf-8-sig", errors="replace")
    main_section = text.replace("\r\n", "\n").split("\n\n", 1)[0]
    unfolded = []
    for line in main_section.splitlines():
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    headers = {}
    for line in unfolded:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        if k:
            headers[k] = v.strip()
    return headers


def resolve_input_jar(filename: str, search_dirs: list[str]) -> str:
    """Resolve the latest jar across search dirs.

    If a jar exists in multiple dirs, prefer the first dir in priority order UNLESS
    a later dir has a strictly newer mtime (e.g., staging McJty-Suite Dec 19 vs
    port-26-jars Dec 17).
    """
    candidates = []
    for idx, d in enumerate(search_dirs):
        p = os.path.join(d, filename)
        if os.path.isfile(p):
            candidates.append((idx, os.path.getmtime(p), p))
    if not candidates:
        raise FileNotFoundError(f"Could not find input jar '{filename}' in {search_dirs}")
    # Pick highest mtime; tie-break by earliest priority dir
    candidates.sort(key=lambda item: (-item[1], item[0]))
    return candidates[0][2]


# --- TOML serializer (stdlib-only, verified round-trip via tomllib) ---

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
        items = ", ".join(toml_format_value(v) for v in value)
        return "[" + items + "]"
    if isinstance(value, dict):
        pairs = ", ".join(f"{toml_format_key(k)} = {toml_format_value(v)}" for k, v in value.items())
        return "{ " + pairs + " }"
    return toml_escape_string(str(value))


def is_array_of_tables(value) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(isinstance(v, dict) for v in value)


def dump_toml_table(lines: list[str], data: dict, prefix: str | None = None):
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
    lines = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


# --- Mergers ---

def merge_neoforge_toml(
    toml_docs: list[tuple[str, bytes, dict, dict]],
    has_merged_at: bool,
    default_loader: tuple[str, str] | None = None,
    loader_version_override: str | None = None,
    resolve_jar_versions: bool = False,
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
    seen_loaders = set()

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

    for jar_name, raw, mf_headers, banner_renames in toml_docs:
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        ml = doc.get("modLoader")
        if ml:
            seen_loaders.add(ml)
        jar_ver = mf_headers.get("Implementation-Version")

        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    if resolve_jar_versions and entry.get("version") == "${file.jarVersion}" and jar_ver:
                        entry["version"] = jar_ver
                    if mod_id in banner_renames and entry.get("bannerFile") == "banner.png":
                        entry["bannerFile"] = banner_renames[mod_id]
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

    if len(seen_loaders) > 1:
        raise ValueError(f"Incompatible modLoaders in suite: {sorted(seen_loaders)}")

    if default_loader is not None:
        all_scalars.setdefault("modLoader", default_loader[0])
        all_scalars.setdefault("loaderVersion", default_loader[1])
    if loader_version_override is not None:
        all_scalars["loaderVersion"] = loader_version_override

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
    # Validate round-trip TOML
    tomllib.loads(text)
    return text.encode("utf-8"), sorted(m for m in seen_mod_ids if m)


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
        parsed = parse_manifest_headers(raw)
        for key, val in parsed.items():
            if key in skip_keys:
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
    headers["X-Merged-By"] = "slice-10-utility-tech/build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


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


def merge_datamap_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values = {}
    replace = False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"data_map {path} has replace=true in {jar_name}")
        for k, v in obj.get("values", {}).items():
            if k not in merged_values:
                merged_values[k] = v
            elif merged_values[k] != v:
                warnings.append(f"data_map {path} conflict on key '{k}' (kept first)")
    result = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def pick_highest_pack_mcmeta(chunks: list[tuple[str, bytes]]) -> bytes:
    def score(raw: bytes):
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
            pack = obj.get("pack", {})
            if "max_format" in pack:
                mf = pack["max_format"]
                if isinstance(mf, list):
                    return (2, tuple(mf))
                return (2, (int(mf), 0))
            if "pack_format" in pack:
                return (1, (int(pack["pack_format"]), 0))
        except Exception:
            pass
        return (0, (0, 0))

    best = max(chunks, key=lambda pair: score(pair[1]))
    return best[1]


def nested_jar_mod_ids(jar_bytes: bytes) -> set[str]:
    import io
    try:
        with zipfile.ZipFile(io.BytesIO(jar_bytes), "r") as nzf:
            if "META-INF/neoforge.mods.toml" in nzf.namelist():
                doc = tomllib.loads(nzf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
                return {m.get("modId", "") for m in doc.get("mods", []) if m.get("modId")}
    except Exception:
        pass
    return set()


def merge_jarjar(
    jarjar_meta_chunks: list[tuple[str, bytes]],
    nested_jars: dict[str, tuple[str, bytes]],
    top_level_mod_ids: set[str],
    warnings: list[str],
) -> tuple[bytes | None, dict[str, bytes]]:
    """Deduplicate META-INF/jarjar entries by highest version and drop any nested jar
    whose modId is already merged top-level into this suite."""
    by_coord = {}  # coord -> (version_tuple, entry, jar_bytes)
    for jar_name, raw in jarjar_meta_chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            path = entry.get("path", "")
            if path not in nested_jars:
                warnings.append(f"jarjar path {path} missing from {jar_name}")
                continue
            jbytes = nested_jars[path][1]
            n_mids = nested_jar_mod_ids(jbytes)
            if n_mids & top_level_mod_ids:
                warnings.append(
                    f"stripped redundant nested jarjar {path} (modIds {sorted(n_mids & top_level_mod_ids)} merged top-level)"
                )
                continue
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver_str = entry.get("version", {}).get("artifactVersion", "")
            vtuple = parse_version_tuple(ver_str)
            if coord not in by_coord or vtuple > by_coord[coord][0]:
                by_coord[coord] = (vtuple, entry, jbytes)

    if not by_coord:
        return None, {}

    kept_entries = []
    kept_jars = {}
    for coord in sorted(by_coord):
        _, entry, jbytes = by_coord[coord]
        kept_entries.append(entry)
        kept_jars[entry["path"]] = jbytes

    meta_bytes = (json.dumps({"jars": kept_entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return meta_bytes, kept_jars


def build_suite(spec: dict, search_dirs: list[str], out_dir: str) -> dict:
    t0 = time.perf_counter()
    suite_jar = spec["suite_jar"]
    out_path = os.path.join(out_dir, suite_jar)
    jar_paths = [resolve_input_jar(fn, search_dirs) for fn in spec["jars"]]

    warnings = []
    entries = {}          # path -> (jar_name, bytes)
    nested_jars = {}      # path -> (jar_name, bytes)
    toml_docs = []        # [(jar_name, bytes, mf_headers, banner_renames)]
    manifests = []        # [(jar_name, bytes)]
    at_chunks = []        # [(jar_name, bytes)]
    services = {}         # path -> [(jar_name, bytes)]
    jarjar_meta = []      # [(jar_name, bytes)]
    pack_mcmetas = []     # [(jar_name, bytes)]
    json_collisions = {}  # path -> [(jar_name, bytes)]

    pkg_owner = {}
    split_packages = set()
    class_collisions = []
    resource_collisions = []
    stripped_signatures = 0
    dedup_identical = 0
    ebs_modids_injected = 0

    for jar_path in jar_paths:
        jar_name = os.path.basename(jar_path)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = [i.filename for i in zf.infolist() if not i.is_dir()]
            mf_headers = {}
            if "META-INF/MANIFEST.MF" in names:
                mf_raw = zf.read("META-INF/MANIFEST.MF")
                manifests.append((jar_name, mf_raw))
                mf_headers = parse_manifest_headers(mf_raw)

            banner_renames = {}
            single_source_mod_id = None
            toml_raw = None
            if "META-INF/neoforge.mods.toml" in names:
                toml_raw = zf.read("META-INF/neoforge.mods.toml")
                doc = tomllib.loads(toml_raw.decode("utf-8-sig"))
                mods_list = doc.get("mods", [])
                if len(mods_list) == 1:
                    single_source_mod_id = mods_list[0].get("modId")
                if spec.get("rename_banners") and "banner.png" in names:
                    if len(mods_list) == 1 and mods_list[0].get("bannerFile") == "banner.png":
                        mid = mods_list[0]["modId"]
                        banner_renames[mid] = f"banner_{mid}.png"
                toml_docs.append((jar_name, toml_raw, mf_headers, banner_renames))

            for name in names:
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if name in ("META-INF/MANIFEST.MF", "META-INF/neoforge.mods.toml"):
                    continue
                if spec.get("skip_datagen_cache") and name.startswith(".cache/"):
                    continue
                data = zf.read(name)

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
                    nested_jars[name] = (jar_name, data)
                    continue
                if name == "pack.mcmeta":
                    pack_mcmetas.append((jar_name, data))
                    continue

                if name == "banner.png" and banner_renames:
                    target_name = next(iter(banner_renames.values()))
                    entries[target_name] = (jar_name, data)
                    continue

                if name.endswith(".class"):
                    if single_source_mod_id and len(jar_paths) > 1:
                        data, patched = inject_eventbus_modid(data, single_source_mod_id)
                        if patched:
                            ebs_modids_injected += 1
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
                    if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name):
                        json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if name.endswith(".class"):
                        class_collisions.append((name, prev_jar, jar_name))
                        continue
                    resource_collisions.append((name, prev_jar, jar_name))
                    continue

                entries[name] = (jar_name, data)

    if split_packages:
        raise ValueError(f"{suite_jar}: split packages detected: {sorted(split_packages)[:5]}")
    if class_collisions:
        raise ValueError(f"{suite_jar}: class collisions detected: {class_collisions[:5]}")
    if resource_collisions:
        raise ValueError(f"{suite_jar}: unhandled resource collisions: {resource_collisions[:5]}")

    # Merge JSON collisions
    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            merged_bytes = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            merged_bytes = merge_atlas_json(chunks)
        else:
            merged_bytes = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", merged_bytes)

    at_bytes = None
    at_rules = 0
    if at_chunks:
        at_bytes, at_rules = merge_accesstransformers(at_chunks)

    toml_bytes, mod_ids = merge_neoforge_toml(
        toml_docs,
        has_merged_at=bool(at_bytes),
        default_loader=spec.get("default_loader"),
        loader_version_override=spec.get("loader_version_override"),
        resolve_jar_versions=bool(spec.get("resolve_jar_versions")),
    )
    bundle_name = os.path.splitext(suite_jar)[0]
    manifest_bytes = merge_manifest(manifests, bundle_name)

    jj_meta_bytes, jj_kept_jars = merge_jarjar(
        jarjar_meta, nested_jars, set(mod_ids), warnings
    )
    pack_bytes = pick_highest_pack_mcmeta(pack_mcmetas) if pack_mcmetas else None

    os.makedirs(out_dir, exist_ok=True)
    tmp_path = out_path + ".tmp"

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes):
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, data)
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data, compresslevel=6)

    class_count = 0
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_services(services[svc_path]))
        if jj_meta_bytes is not None:
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jj_meta_bytes)
            for jj_path in sorted(jj_kept_jars):
                write_entry(out_zf, jj_path, jj_kept_jars[jj_path])
        if pack_bytes is not None:
            write_entry(out_zf, "pack.mcmeta", pack_bytes)
        for name in sorted(entries):
            _, data = entries[name]
            if name.endswith(".class"):
                class_count += 1
            write_entry(out_zf, name, data)

    os.replace(tmp_path, out_path)

    # Built-in integrity checks
    with zipfile.ZipFile(out_path, "r") as check_zf:
        bad = check_zf.testzip()
        if bad is not None:
            raise RuntimeError(f"{suite_jar}: corrupt zip entry {bad}")
        sigs = [n for n in check_zf.namelist() if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"{suite_jar}: signature files leaked: {sigs}")
        parsed = tomllib.loads(check_zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = sorted(m.get("modId", "") for m in parsed.get("mods", []))
        for info in check_zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"{suite_jar}: nested jar {info.filename} not ZIP_STORED!")

    out_bytes = os.path.getsize(out_path)
    out_sha256 = hashlib.sha256(open(out_path, "rb").read()).hexdigest()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "slice_key": spec["slice_key"],
        "suite_jar": suite_jar,
        "sha256": out_sha256,
        "size_bytes": out_bytes,
        "mod_ids": out_mod_ids,
        "mod_count": len(out_mod_ids),
        "class_count": class_count,
        "merged_source_jars": [
            {
                "filename": os.path.basename(p),
                "source_path": p,
                "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest(),
            }
            for p in jar_paths
        ],
        "excluded_jars_with_reasons": spec.get("excluded", []),
        "json_merged": len(json_collisions),
        "services_merged": len(services),
        "accesstransformer_rules": at_rules,
        "nested_jarjars_kept": sorted(jj_kept_jars.keys()),
        "stripped_signatures": stripped_signatures,
        "dedup_identical": dedup_identical,
        "eventbus_modids_injected": ebs_modids_injected,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 10 NeoForge 26.4 mod suites.")
    parser.add_argument(
        "--out-dir",
        default=os.path.dirname(os.path.abspath(__file__)),
        help="Output directory for suite JARs and manifest.json",
    )
    parser.add_argument(
        "--search-dir",
        action="append",
        help="Override input JAR search directories (repeatable, priority order)",
    )
    args = parser.parse_args()
    search_dirs = args.search_dir if args.search_dir else DEFAULT_SEARCH_DIRS

    results = []
    for spec in SUITE_SPECS:
        res = build_suite(spec, search_dirs, args.out_dir)
        results.append(res)
        print(
            f"[{res['slice_key']}] {res['suite_jar']}: "
            f"{len(res['merged_source_jars'])} jars -> 1 ({res['mod_count']} mods, "
            f"{res['class_count']} classes, {res['size_bytes']:,} B, sha256={res['sha256'][:12]}...)"
        )
        for w in res["warnings"]:
            print(f"    WARN: {w}")

    total_input_jars = sum(len(s["jars"]) + len(s["excluded"]) for s in SUITE_SPECS)
    total_merged_inputs = sum(len(s["jars"]) for s in SUITE_SPECS)
    total_excluded = sum(len(s["excluded"]) for s in SUITE_SPECS)
    total_output_jars = len(results) + total_excluded

    manifest = {
        "slice": "slice-10-utility-tech",
        "port": 25590,
        "neoforge_target": "26.4.0.32-beta",
        "summary": {
            "total_input_jars": total_input_jars,
            "merged_source_jars": total_merged_inputs,
            "output_suite_jars": len(results),
            "excluded_standalone_jars": total_excluded,
            "total_output_jars": total_output_jars,
            "net_jar_reduction": total_input_jars - total_output_jars,
            "total_mod_ids_in_suites": sum(r["mod_count"] for r in results),
        },
        "suites": results,
    }
    manifest_path = os.path.join(args.out_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(
        f"\nSUMMARY: {total_input_jars} -> {total_output_jars} JARs "
        f"(-{total_input_jars - total_output_jars} JARs; {len(results)} suites + {total_excluded} excluded standalone)"
    )
    print(f"Manifest written: {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
