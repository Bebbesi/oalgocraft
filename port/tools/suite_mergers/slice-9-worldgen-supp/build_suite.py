#!/usr/bin/env python3
"""Reproducible stdlib-only NeoForge 26.4 multi-mod suite builder for Slice 9.

Builds four verified suites from latest source JARs (preserving all p1/p2/p3/p3k fixes):
  (A) DungeonsAndTaverns-Suite-26.4.jar  (3 -> 1)
  (B) Formations-Suite-26.4.jar          (3 -> 1)
  (C) Hopo-Suite-26.4.jar                (2 -> 1)
  (D) Supplementaries-Suite-26.4.jar     (3 -> 1)

Total reduction: 11 -> 4 JARs (-7 JARs).

Usage:
    python build_suite.py
    python build_suite.py --out-dir C:\\oalgocraft\\_build\\merged-suites\\slice-9-worldgen-supp
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import tomllib
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_WORKTREE_JARS = Path(r"C:\oalgocraft\_worktrees\fix-p3k-loot-params-batch2\_test_jars")
DEFAULT_PORT26_JARS = Path(r"C:\oalgocraft\_build\port-26-jars")
DEFAULT_STAGING_JARS = Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods")
DEFAULT_OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-9-worldgen-supp")

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
DROP_LEGACY_META = {
    "META-INF/mods.toml",
    "fabric.mod.json",
    "quilt.mod.json",
}
SKIPPED_COLLISION_META = {
    "credits.txt",
    "changelog.txt",
}
MANIFEST_SKIP_PREFIXES = ("Fabric-",)
MANIFEST_SKIP_KEYS = {
    "SHA-256-Digest",
    "SHA-1-Digest",
    "MD5-Digest",
    "Name",
    "Automatic-Module-Name",
    "MixinConfigs",
}

SUITE_SPECS = [
    {
        "suite_jar": "DungeonsAndTaverns-Suite-26.4.jar",
        "sources": [
            "dungeons-and-taverns-6.2.0.jar",
            "dungeons-and-taverns-ancient-city-overhaul-4.1.jar",
            "dungeons-and-taverns-woodland-mansion-overhaul-2.2.1.jar",
        ],
        # Primary jar (dungeons-and-taverns-6.2.0.jar) owns the active 4-pool
        # ancient_city_raid_chest_base.json referenced by ancient_city_raid_chest.json;
        # ancient-city-overhaul ships an unreferenced older 3-pool splinter copy.
        "allowed_primary_wins": {
            "data/minecraft/loot_table/chests/illager_mansion/ancient_city_raid_chest_base.json",
        },
        "keep_pack_mcmeta": True,
    },
    {
        "suite_jar": "Formations-Suite-26.4.jar",
        "sources": [
            "formations-1.0.4-neoforge-mc26.4.jar",
            "formationsnether-1.0.5b-mc1.21+.jar",
            "formationsoverworld-1.0.5c-mc1.21+.jar",
        ],
        "allowed_primary_wins": set(),
        "keep_pack_mcmeta": True,
    },
    {
        "suite_jar": "Hopo-Suite-26.4.jar",
        "sources": [
            "HopoBetterRuinedPortals-[26.3]-1.5.2.jar",
            "HopoBetterUnderwaterRuins-[26.3]-1.2.9.jar",
        ],
        "allowed_primary_wins": set(),
        "keep_pack_mcmeta": True,
    },
    {
        "suite_jar": "Supplementaries-Suite-26.4.jar",
        "sources": [
            "supplementaries-26.1.2-4.0.3-neoforge.jar",
            "suppsquared-neoforge-26.4-1.2.18.jar",
            "amendments-26.1.2-3.1.1-neoforge.jar",
        ],
        "allowed_primary_wins": set(),
        "keep_pack_mcmeta": False,
    },
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_latest_jar(
    filename: str,
    worktree_dir: Path,
    port26_dir: Path,
    staging_dir: Path,
) -> Path:
    """Resolve the latest jar preserving all p1/p2/p3/p3k fixes.

    Priority:
      1. worktree _test_jars (if present, e.g. unmerged p3k batch2)
      2. newest mtime between port-26-jars and staging (so freshly rebuilt
         p3k jars in port-26-jars win over staging, while newer patched jars in
         staging win over stale Dec 16-17 port-26-jars copies).
    """
    wt_cand = worktree_dir / filename
    if wt_cand.is_file():
        return wt_cand

    cands = []
    for d in (port26_dir, staging_dir):
        p = d / filename
        if p.is_file():
            cands.append(p)
    if not cands:
        raise FileNotFoundError(f"Source jar not found in any search dir: {filename}")
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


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


def is_lang_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) == 4 and parts[0] == "assets" and parts[2] == "lang" and name.endswith(".json")


def is_license_root(name: str) -> bool:
    if "/" in name:
        return False
    up = name.upper()
    return up == "LICENSE" or up.startswith("LICENSE.") or up.startswith("LICENSE-")


def canonical_json_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def json_semantically_equal(a: bytes, b: bytes) -> bool:
    try:
        return json.loads(a.decode("utf-8-sig")) == json.loads(b.decode("utf-8-sig"))
    except Exception:
        return False


# --- TOML serializer (stdlib-only, matching port/tools/merge_mod_jars.py) ---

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


def toml_format_value(value: Any) -> str:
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


def is_array_of_tables(value: Any) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(isinstance(v, dict) for v in value)


def dump_toml_table(lines: list[str], data: dict[str, Any], prefix: str | None = None) -> None:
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


def serialize_toml(data: dict[str, Any]) -> str:
    lines: list[str] = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


# --- Mergers ---

def parse_version_tuple(v: str) -> tuple[Any, ...]:
    parts = re.split(r"[^0-9A-Za-z]+", v or "")
    out = []
    for p in parts:
        if not p:
            continue
        out.append((0, int(p)) if p.isdigit() else (1, p))
    return tuple(out)


def merge_neoforge_toml(
    toml_docs: list[tuple[str, dict[str, Any]]],
    has_merged_at: bool,
) -> tuple[bytes, list[str]]:
    merged: dict[str, Any] = {}
    mods: list[dict[str, Any]] = []
    seen_mod_ids: set[str] = set()
    mixins: list[dict[str, Any]] = []
    seen_mixins: set[str] = set()
    access_transformers: list[dict[str, Any]] = []
    seen_ats: set[str] = set()
    dependencies: dict[str, list[dict[str, Any]]] = {}
    extra_tables: dict[str, Any] = {}

    # Strict modLoader compatibility check
    explicit_loaders = {
        doc.get("modLoader")
        for _, doc in toml_docs
        if doc.get("modLoader") is not None
    }
    if len(explicit_loaders) > 1:
        raise ValueError(f"Incompatible modLoader values across jars: {sorted(explicit_loaders)}")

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
    all_scalars: dict[str, Any] = {}

    for jar_name, doc in toml_docs:
        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    mod_id = entry.get("modId")
                    if not mod_id:
                        raise ValueError(f"Missing modId in {jar_name}")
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
    return text.encode("utf-8"), sorted(seen_mod_ids)


def merge_services(chunks: list[tuple[str, bytes]]) -> bytes:
    lines: list[str] = []
    seen: set[str] = set()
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
    lines: list[str] = []
    seen: set[str] = set()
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
    header_order: list[str] = []
    headers: dict[str, str] = {}

    for _jar_name, raw in manifests:
        text = raw.decode("utf-8-sig", errors="replace")
        main_section = text.replace("\r\n", "\n").split("\n\n", 1)[0]
        unfolded: list[str] = []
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
            if not key or key in MANIFEST_SKIP_KEYS:
                continue
            if any(key.startswith(pref) for pref in MANIFEST_SKIP_PREFIXES):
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
    headers["X-Merged-By"] = "slice-9-worldgen-supp/build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_pack_mcmeta(chunks: list[tuple[str, bytes]], bundle_name: str) -> bytes:
    objs = [json.loads(raw.decode("utf-8-sig")) for _, raw in chunks]
    first_pack = dict(objs[0].get("pack", {}))
    min_formats = []
    max_formats = []
    pack_formats = []
    for obj in objs:
        pk = obj.get("pack", {})
        if isinstance(pk.get("min_format"), list):
            min_formats.append(tuple(pk["min_format"]))
        if isinstance(pk.get("max_format"), list):
            max_formats.append(tuple(pk["max_format"]))
        if isinstance(pk.get("pack_format"), int):
            pack_formats.append(pk["pack_format"])

    merged_pack = dict(first_pack)
    if min_formats and max_formats:
        merged_pack["min_format"] = list(min(min_formats))
        merged_pack["max_format"] = list(max(max_formats))
    elif pack_formats:
        merged_pack["pack_format"] = max(pack_formats)
    if isinstance(merged_pack.get("description"), str):
        merged_pack["description"] = f"{bundle_name} merged resources"
    return (json.dumps({"pack": merged_pack}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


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
    result: dict[str, Any] = {}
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


def merge_lang_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged: dict[str, Any] = {}
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for k, v in obj.items():
            if k in merged and merged[k] != v:
                warnings.append(f"lang {path} key '{k}' differs in {jar_name} (kept first)")
            else:
                merged[k] = v
    return (json.dumps(merged, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_datamap_value(existing: Any, incoming: Any, warnings: list[str], path: str, key: str) -> Any:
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
    merged_values: dict[str, Any] = {}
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
    result: dict[str, Any] = {}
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
    by_coord: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
    order: list[str] = []
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver_t = parse_version_tuple(entry.get("version", {}).get("artifactVersion", ""))
            if coord not in by_coord:
                order.append(coord)
                by_coord[coord] = (ver_t, entry)
            elif ver_t > by_coord[coord][0]:
                by_coord[coord] = (ver_t, entry)
    kept_entries = [by_coord[c][1] for c in order]
    kept_paths = {e.get("path", "") for e in kept_entries if e.get("path")}
    return (json.dumps({"jars": kept_entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), kept_paths


def count_gl11_refs(jar_path: Path) -> int:
    total = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".class"):
                if b"org/lwjgl/opengl/GL11" in zf.read(info.filename):
                    total += 1
    return total


def build_suite(
    suite_jar_name: str,
    jar_paths: list[Path],
    out_dir: Path,
    allowed_primary_wins: set[str],
    keep_pack_mcmeta: bool,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    warnings: list[str] = []
    out_path = out_dir / suite_jar_name
    bundle_name = out_path.stem

    input_gl11 = sum(count_gl11_refs(p) for p in jar_paths)
    input_total_bytes = sum(p.stat().st_size for p in jar_paths)

    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, dict[str, Any]]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta: list[tuple[str, bytes]] = []
    jarjar_nested: dict[str, bytes] = {}
    enum_ext_chunks: list[tuple[str, bytes]] = []
    pack_mcmeta_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}

    stripped_signatures = 0
    dedup_identical = 0
    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []
    renamed_media: list[dict[str, str]] = []

    for jar_path in jar_paths:
        jar_name = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            raw_toml = zf.read("META-INF/neoforge.mods.toml")
            toml_doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
            primary_mod_id = (toml_doc.get("mods") or [{}])[0].get("modId", jar_path.stem)

            # Track root media files referenced by this jar's [[mods]]
            media_fields = ("logoFile", "iconFile", "bannerFile")
            referenced_root_media = set()
            for mod_entry in toml_doc.get("mods", []):
                for mf in media_fields:
                    val = mod_entry.get(mf)
                    if isinstance(val, str) and "/" not in val and val:
                        referenced_root_media.add(val)

            media_renames_for_jar: dict[str, str] = {}

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if name in DROP_LEGACY_META or name.startswith(".cache/"):
                    continue

                data = zf.read(name)

                if name == "META-INF/neoforge.mods.toml":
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
                    jarjar_nested[name] = data
                    continue
                if name == "META-INF/enumextensions.json":
                    enum_ext_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_mcmeta_chunks.append((jar_name, data))
                    continue

                if name.endswith(".class"):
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
                    if name.endswith(".json") and json_semantically_equal(prev_data, data):
                        dedup_identical += 1
                        continue
                    if name in referenced_root_media:
                        new_name = f"{primary_mod_id}_{name}"
                        entries[new_name] = (jar_name, data)
                        media_renames_for_jar[name] = new_name
                        renamed_media.append({"jar": jar_name, "from": name, "to": new_name})
                        continue
                    if name in SKIPPED_COLLISION_META or is_license_root(name) or name in ("pack.png", "icon.png", "banner.png"):
                        continue
                    if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name) or is_lang_json(name):
                        json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if name in allowed_primary_wins:
                        warnings.append(f"allowed primary-wins collision on {name} ({prev_jar} kept over {jar_name})")
                        continue
                    if name.endswith(".class"):
                        class_collisions.append((name, prev_jar, jar_name))
                        continue
                    resource_collisions.append((name, prev_jar, jar_name))
                    continue

                entries[name] = (jar_name, data)

            if media_renames_for_jar:
                for mod_entry in toml_doc.get("mods", []):
                    for mf in media_fields:
                        val = mod_entry.get(mf)
                        if val in media_renames_for_jar:
                            mod_entry[mf] = media_renames_for_jar[val]

            toml_docs.append((jar_name, toml_doc))

    if split_packages:
        sample = ", ".join(f"{p} ({a} vs {b})" for p, a, b in sorted(split_packages)[:5])
        raise ValueError(f"{suite_jar_name}: {len(split_packages)} split package(s): {sample}")
    if class_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in class_collisions[:5])
        raise ValueError(f"{suite_jar_name}: {len(class_collisions)} conflicting class(es): {sample}")
    if resource_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in resource_collisions[:5])
        raise ValueError(f"{suite_jar_name}: {len(resource_collisions)} unhandled resource collision(s): {sample}")

    # Apply JSON merges
    merged_json_count = 0
    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            merged_bytes = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            merged_bytes = merge_atlas_json(chunks)
        elif is_lang_json(path):
            merged_bytes = merge_lang_json(chunks, warnings, path)
        else:
            merged_bytes = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", merged_bytes)
        merged_json_count += 1

    at_bytes = None
    at_lines = 0
    if at_chunks:
        at_bytes, at_lines = merge_accesstransformers(at_chunks)

    toml_bytes, mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes))
    manifest_bytes = merge_manifest(manifests, bundle_name)

    jarjar_meta_bytes = None
    kept_jarjar_paths: set[str] = set()
    if jarjar_meta:
        jarjar_meta_bytes, kept_jarjar_paths = merge_jarjar_metadata(jarjar_meta)

    pack_mcmeta_bytes = None
    if keep_pack_mcmeta and pack_mcmeta_chunks:
        pack_mcmeta_bytes = merge_pack_mcmeta(pack_mcmeta_chunks, bundle_name)

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar"):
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
            for nested_path in sorted(kept_jarjar_paths):
                if nested_path not in jarjar_nested:
                    raise ValueError(f"{suite_jar_name}: jarjar metadata references missing {nested_path}")
                write_entry(out_zf, nested_path, jarjar_nested[nested_path])
                written += 1
        if enum_ext_chunks:
            write_entry(out_zf, "META-INF/enumextensions.json", merge_enum_extensions(enum_ext_chunks))
            written += 1
        if pack_mcmeta_bytes is not None:
            write_entry(out_zf, "pack.mcmeta", pack_mcmeta_bytes)
            written += 1

        for name in sorted(entries):
            _, data = entries[name]
            if name.endswith(".class"):
                class_count += 1
            write_entry(out_zf, name, data)
            written += 1

    os.replace(tmp_path, out_path)

    # Mandatory self-verification gates on output archive
    with zipfile.ZipFile(out_path, "r") as check_zf:
        bad = check_zf.testzip()
        if bad is not None:
            raise RuntimeError(f"{suite_jar_name}: corrupt zip entry {bad}")
        sigs = [n for n in check_zf.namelist() if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"{suite_jar_name}: leftover signature files {sigs}")
        parsed = tomllib.loads(check_zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = sorted(m["modId"] for m in parsed.get("mods", []))
        nested_check = [
            (i.filename, i.compress_type)
            for i in check_zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
        ]
        bad_nested = [x for x in nested_check if x[1] != zipfile.ZIP_STORED]
        if bad_nested:
            raise RuntimeError(f"{suite_jar_name}: nested jarjar entries not ZIP_STORED: {bad_nested}")

    out_gl11 = count_gl11_refs(out_path)
    if out_gl11 > input_gl11:
        raise RuntimeError(f"{suite_jar_name}: GL11 refs increased ({input_gl11} -> {out_gl11})")

    out_sha = sha256_file(out_path)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "suite_jar": suite_jar_name,
        "sha256": out_sha,
        "output_bytes": out_path.stat().st_size,
        "input_total_bytes": input_total_bytes,
        "mod_ids": out_mod_ids,
        "merged_source_jars": [
            {
                "filename": p.name,
                "source_path": str(p),
                "sha256": sha256_file(p),
                "bytes": p.stat().st_size,
            }
            for p in jar_paths
        ],
        "excluded_jars_with_reasons": [],
        "stats": {
            "entries_written": written,
            "class_count": class_count,
            "json_merged": merged_json_count,
            "accesstransformer_rules": at_lines,
            "services_merged": len(services),
            "nested_jarjar": [p for p, _ in nested_check],
            "dedup_identical": dedup_identical,
            "stripped_signatures": stripped_signatures,
            "renamed_media": renamed_media,
            "gl11_refs_in": input_gl11,
            "gl11_refs_out": out_gl11,
            "testzip": "None",
            "sigs": 0,
            "elapsed_ms": elapsed_ms,
        },
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 9 merged NeoForge 26.4 suites.")
    parser.add_argument("--worktree-jars", type=Path, default=DEFAULT_WORKTREE_JARS)
    parser.add_argument("--port26-jars", type=Path, default=DEFAULT_PORT26_JARS)
    parser.add_argument("--staging-jars", type=Path, default=DEFAULT_STAGING_JARS)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    results = []
    for spec in SUITE_SPECS:
        resolved = [
            resolve_latest_jar(fn, args.worktree_jars, args.port26_jars, args.staging_jars)
            for fn in spec["sources"]
        ]
        res = build_suite(
            suite_jar_name=spec["suite_jar"],
            jar_paths=resolved,
            out_dir=args.out_dir,
            allowed_primary_wins=spec["allowed_primary_wins"],
            keep_pack_mcmeta=spec["keep_pack_mcmeta"],
        )
        results.append(res)

    manifest = {
        "slice": "slice-9-worldgen-supp",
        "port": 25589,
        "jar_count_before": sum(len(r["merged_source_jars"]) for r in results),
        "jar_count_after": len(results),
        "jar_count_saved": sum(len(r["merged_source_jars"]) for r in results) - len(results),
        "suites": results,
    }
    manifest_path = args.out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
