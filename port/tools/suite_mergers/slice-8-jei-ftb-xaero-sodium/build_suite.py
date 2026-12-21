#!/usr/bin/env python3
"""Slice 8 Addon-to-Parent Suite JAR Builder (MC 26.4 / NeoForge 26.4.0.32-beta).

Stdlib-only, reproducible Python builder for:
  (A) JEI-Suite-26.4.jar    : jei + justenoughbreeding + JustEnoughProfessions + JustEnoughResources
                              (excludes jegn: Just Enough Guns, unrelated GeckoLib gun mod)
  (B) FTB-Suite-26.4.jar    : FTB-Core-Suite + ftb-quests + ftb-xmod-compat
  (C) Xaero-Suite-26.4.jar  : Xaero-Suite + xaerotrainmap
  (D) Sodium-Suite-26.4.jar : sodium (LIBRARY wrapper + inner mod jar) + sodium-extra + reeses-sodium-options

Usage:
    python build_suite.py [--staging-dir DIR] [--out-dir DIR]
"""

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
import tomllib
import zipfile
from pathlib import Path

DEFAULT_STAGING_DIR = Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods")
DEFAULT_OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-8-jei-ftb-xaero-sodium")

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}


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


# --- TOML serializer (stdlib only, tailored for neoforge.mods.toml) ---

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
        elif v and all(isinstance(sv, dict) for sv in v.values()):
            # Emit [modproperties.<modId>] directly without empty [modproperties] header
            for sk, sv in v.items():
                dump_toml_table(lines, sv, f"{header}.{toml_format_key(sk)}")
        else:
            dump_toml_table(lines, v, header)


def serialize_toml(data: dict) -> str:
    lines: list[str] = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


def parse_manifest_main_section(raw: bytes) -> list[tuple[str, str]]:
    text = raw.decode("utf-8-sig", errors="replace")
    main_section = text.replace("\r\n", "\n").split("\n\n", 1)[0]
    unfolded: list[str] = []
    for line in main_section.splitlines():
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    pairs: list[tuple[str, str]] = []
    for line in unfolded:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip()
        if k:
            pairs.append((k, v))
    return pairs


def extract_jar_impl_version(raw_manifest: bytes | None) -> str | None:
    if not raw_manifest:
        return None
    for k, v in parse_manifest_main_section(raw_manifest):
        if k == "Implementation-Version" and v:
            return v
    return None


def deep_merge_dicts(dst: dict, src: dict) -> None:
    for k, v in src.items():
        if k in dst and isinstance(dst[k], dict) and isinstance(v, dict):
            deep_merge_dicts(dst[k], v)
        elif k not in dst:
            dst[k] = v


def merge_neoforge_toml(
    toml_docs: list[tuple[str, bytes, str | None]],
    has_merged_at: bool,
) -> tuple[bytes, list[str]]:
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
    seen_loaders: set[str] = set()

    for jar_name, raw, impl_ver in toml_docs:
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        loader = doc.get("modLoader", "javafml")
        seen_loaders.add(loader)
        if len(seen_loaders) > 1:
            raise ValueError(f"Incompatible modLoader values across merged jars: {sorted(seen_loaders)}")

        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    if entry.get("version") == "${file.jarVersion}":
                        if not impl_ver:
                            raise ValueError(f"Cannot resolve ${{file.jarVersion}} for {mod_id} in {jar_name}")
                        entry["version"] = impl_ver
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
                    extra_tables[k] = json.loads(json.dumps(v))
                elif isinstance(v, list) and isinstance(extra_tables[k], list):
                    for item in v:
                        if item not in extra_tables[k]:
                            extra_tables[k].append(item)
                elif isinstance(v, dict) and isinstance(extra_tables[k], dict):
                    deep_merge_dicts(extra_tables[k], v)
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


def merge_line_list(chunks: list[tuple[str, bytes]], keep_comments: bool = False) -> bytes:
    lines: list[str] = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        for line in raw.decode("utf-8-sig").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if not keep_comments and stripped.startswith("#"):
                continue
            if stripped not in seen:
                seen.add(stripped)
                lines.append(stripped)
    return ("\n".join(lines) + "\n").encode("utf-8")


def merge_accesstransformers(chunks: list[tuple[str, bytes]]) -> tuple[bytes, int]:
    lines: list[str] = []
    seen: set[str] = set()
    for jar_name, raw in chunks:
        jar_lines: list[str] = []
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


def merge_manifest(manifests: list[tuple[str, bytes]], bundle_name: str, preserve_library_headers: bool = False) -> bytes:
    header_order: list[str] = []
    headers: dict[str, str] = {}
    skip_keys = {"SHA-256-Digest", "SHA-1-Digest", "MD5-Digest", "Name", "MixinConfigs"}
    if not preserve_library_headers:
        skip_keys.add("Automatic-Module-Name")

    for _jar_name, raw in manifests:
        for key, val in parse_manifest_main_section(raw):
            if key in skip_keys:
                continue
            if key not in headers:
                headers[key] = val
                header_order.append(key)

    if "Manifest-Version" not in headers:
        headers["Manifest-Version"] = "1.0"
        header_order.insert(0, "Manifest-Version")
    headers["X-Merged-By"] = "slice-8-build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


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


def version_key(v: str) -> tuple:
    parts = re.split(r"[^0-9A-Za-z]+", v or "")
    out = []
    for p in parts:
        if p.isdigit():
            out.append((1, int(p), ""))
        else:
            out.append((0, 0, p))
    return tuple(out)


def merge_jarjar_metadata(chunks: list[tuple[str, bytes]], warnings: list[str]) -> tuple[bytes, set[str]]:
    by_coord: dict[str, dict] = {}
    order: list[str] = []
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver = entry.get("version", {}).get("artifactVersion", "")
            if coord in by_coord:
                old_ver = by_coord[coord].get("version", {}).get("artifactVersion", "")
                if version_key(ver) > version_key(old_ver):
                    by_coord[coord] = entry
                    warnings.append(f"jarjar {coord} upgraded {old_ver} -> {ver} from {jar_name}")
            else:
                by_coord[coord] = entry
                order.append(coord)
    jars = [by_coord[c] for c in order]
    kept_paths = {j.get("path", "") for j in jars if j.get("path")}
    return (json.dumps({"jars": jars}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), kept_paths


def pick_best_pack_mcmeta(chunks: list[tuple[str, bytes]]) -> bytes:
    best_score = (-1.0, -1)
    best_raw = chunks[0][1]
    for idx, (_jar_name, raw) in enumerate(chunks):
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
            pack = obj.get("pack", {})
            fmt = pack.get("pack_format", 0)
            max_fmt = pack.get("max_format", 0)
            if isinstance(max_fmt, list) and max_fmt:
                max_fmt = max_fmt[0]
            score = (float(max(fmt or 0, max_fmt or 0)), -idx)
            if score > best_score:
                best_score = score
                best_raw = raw
        except Exception:
            continue
    return best_raw


def write_zip_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    if name.endswith(".jar"):
        zi.compress_type = zipfile.ZIP_STORED
    else:
        zi.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(zi, data, compresslevel=6 if zi.compress_type == zipfile.ZIP_DEFLATED else None)


def merge_standard_sources(
    sources: list[tuple[str, Path | bytes]],
    bundle_name: str,
    skip_entry_predicate=None,
) -> tuple[bytes, dict]:
    """Merge standard NeoForge mod JARs (from Paths or in-memory bytes) into JAR bytes."""
    t0 = time.perf_counter()
    warnings: list[str] = []

    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()

    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes, str | None]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta: list[tuple[str, bytes]] = []
    enum_ext_chunks: list[tuple[str, bytes]] = []
    pack_mcmeta_chunks: list[tuple[str, bytes]] = []
    kubejs_filters: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}

    stripped_signatures = 0
    dedup_identical = 0
    skipped_meta = 0
    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []

    for jar_name, src in sources:
        zf_arg = io.BytesIO(src) if isinstance(src, bytes) else src
        with zipfile.ZipFile(zf_arg, "r") as zf:
            raw_mf = zf.read("META-INF/MANIFEST.MF") if "META-INF/MANIFEST.MF" in zf.namelist() else None
            impl_ver = extract_jar_impl_version(raw_mf)
            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if skip_entry_predicate and skip_entry_predicate(jar_name, name):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                data = zf.read(name)

                if name == "META-INF/neoforge.mods.toml":
                    toml_docs.append((jar_name, data, impl_ver))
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
                if name == "META-INF/enumextensions.json":
                    enum_ext_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_mcmeta_chunks.append((jar_name, data))
                    continue
                if name == "kubejs.classfilter.txt":
                    kubejs_filters.append((jar_name, data))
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
                    if is_skipped_metadata(name):
                        skipped_meta += 1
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
        sample = ", ".join(f"{p} ({a} vs {b})" for p, a, b in sorted(split_packages)[:5])
        raise ValueError(f"[{bundle_name}] Detected {len(split_packages)} split package(s): {sample}")
    if class_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in class_collisions[:5])
        raise ValueError(f"[{bundle_name}] Detected {len(class_collisions)} class collision(s): {sample}")
    if resource_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in resource_collisions[:5])
        raise ValueError(f"[{bundle_name}] Detected {len(resource_collisions)} unhandled resource collision(s): {sample}")
    if not toml_docs:
        raise ValueError(f"[{bundle_name}] No META-INF/neoforge.mods.toml found")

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

    toml_bytes, mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes))
    manifest_bytes = merge_manifest(manifests, bundle_name)

    jarjar_bytes = None
    if jarjar_meta:
        jarjar_bytes, kept_paths = merge_jarjar_metadata(jarjar_meta, warnings)
        # Drop any superseded jarjar jars no longer referenced in metadata
        for k in list(entries.keys()):
            if (k.startswith("META-INF/jarjar/") or k.startswith("META-INF/jars/")) and k.endswith(".jar"):
                if k not in kept_paths:
                    del entries[k]

    buf = io.BytesIO()
    written = 0
    class_count = 0
    with zipfile.ZipFile(buf, "w") as out_zf:
        write_zip_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        written += 1
        write_zip_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        written += 1
        if at_bytes is not None:
            write_zip_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
            written += 1
        for svc_path in sorted(services):
            write_zip_entry(out_zf, svc_path, merge_line_list(services[svc_path]))
            written += 1
        if jarjar_bytes is not None:
            write_zip_entry(out_zf, "META-INF/jarjar/metadata.json", jarjar_bytes)
            written += 1
        if enum_ext_chunks:
            write_zip_entry(out_zf, "META-INF/enumextensions.json", merge_enum_extensions(enum_ext_chunks))
            written += 1
        if pack_mcmeta_chunks:
            write_zip_entry(out_zf, "pack.mcmeta", pick_best_pack_mcmeta(pack_mcmeta_chunks))
            written += 1
        if kubejs_filters:
            write_zip_entry(out_zf, "kubejs.classfilter.txt", merge_line_list(kubejs_filters))
            written += 1

        for name in sorted(entries):
            _, data = entries[name]
            if name.endswith(".class"):
                class_count += 1
            write_zip_entry(out_zf, name, data)
            written += 1

    raw_bytes = buf.getvalue()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    stats = {
        "mod_ids": mod_ids,
        "entries_written": written,
        "class_count": class_count,
        "services_merged": len(services),
        "accesstransformer_rules": at_lines,
        "json_merged": len(json_collisions),
        "kubejs_classfilter_merged": len(kubejs_filters) > 1,
        "dedup_identical": dedup_identical,
        "skipped_metadata": skipped_meta,
        "stripped_signatures": stripped_signatures,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
    }
    return raw_bytes, stats


def build_sodium_suite(staging_dir: Path, out_path: Path) -> dict:
    """Build Sodium-Suite-26.4.jar preserving Sodium's FMLModType=LIBRARY + GraphicsBootstrapper wrapper.

    Architecture:
      - Outer JAR: Sodium's early-window LIBRARY wrapper (64 service classes + GraphicsBootstrapper
        + FMLModType: LIBRARY + Automatic-Module-Name: sodium_service + outer neoforge.mods.toml).
      - Nested Jar-in-Jar 1 (ZIP_STORED): META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar
        containing merged sodium (inner) + sodium-extra + reeses-sodium-options.
      - Nested Jar-in-Jar 2 (ZIP_STORED): META-INF/jarjar/greenlight-api-0.1.0+mc26.3.jar
        hoisted from sodium-extra so FML discovers it at top-level Jar-in-Jar.
    """
    sod_path = staging_dir / "sodium-neoforge-0.9.4+mc26.4.jar"
    extra_path = staging_dir / "sodium-extra-neoforge-0.9.9+mc26.4.jar"
    reeses_path = staging_dir / "reeses-sodium-options-neoforge-2.2.9+mc26.4.jar"

    inner_jar_name = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"
    hoisted_greenlight_src = "META-INF/jars/greenlight-api-0.1.0+mc26.3.jar"
    hoisted_greenlight_dst = "META-INF/jarjar/greenlight-api-0.1.0+mc26.3.jar"

    with zipfile.ZipFile(sod_path, "r") as szf:
        inner_sodium_bytes = szf.read(inner_jar_name)
        outer_jarjar_meta = json.loads(szf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
        outer_mf_raw = szf.read("META-INF/MANIFEST.MF")
        outer_entries = {
            info.filename: szf.read(info.filename)
            for info in szf.infolist()
            if not info.is_dir()
            and info.filename not in (inner_jar_name, "META-INF/jarjar/metadata.json", "META-INF/neoforge.mods.toml", "META-INF/MANIFEST.MF")
            and not is_signature_file(info.filename)
        }

    with zipfile.ZipFile(extra_path, "r") as ezf:
        greenlight_bytes = ezf.read(hoisted_greenlight_src)
        extra_jarjar_meta = json.loads(ezf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))

    # Merge inner sodium mod jar + sodium-extra (without its nested jarjar) + reeses-sodium-options
    def skip_extra_jarjar(jar_name: str, entry_name: str) -> bool:
        if jar_name == extra_path.name and entry_name in (hoisted_greenlight_src, "META-INF/jarjar/metadata.json"):
            return True
        return False

    merged_inner_bytes, inner_stats = merge_standard_sources(
        sources=[
            ("net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar", inner_sodium_bytes),
            (extra_path.name, extra_path),
            (reeses_path.name, reeses_path),
        ],
        bundle_name="Sodium-Suite-26.4-mod",
        skip_entry_predicate=skip_extra_jarjar,
    )

    with zipfile.ZipFile(io.BytesIO(merged_inner_bytes), "r") as mizf:
        merged_toml_bytes = mizf.read("META-INF/neoforge.mods.toml")

    # Build combined outer jarjar metadata referencing both ZIP_STORED nested jars
    combined_jars = list(outer_jarjar_meta.get("jars", []))
    for entry in extra_jarjar_meta.get("jars", []):
        e = dict(entry)
        if e.get("path") == hoisted_greenlight_src:
            e["path"] = hoisted_greenlight_dst
        combined_jars.append(e)
    combined_jarjar_bytes = (json.dumps({"jars": combined_jars}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # Preserve outer LIBRARY manifest headers (FMLModType: LIBRARY, Automatic-Module-Name: sodium_service, Main-Class)
    outer_mf_bytes = merge_manifest(
        [(sod_path.name, outer_mf_raw)],
        bundle_name="Sodium-Suite-26.4",
        preserve_library_headers=True,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_zip_entry(out_zf, "META-INF/MANIFEST.MF", outer_mf_bytes)
        write_zip_entry(out_zf, "META-INF/neoforge.mods.toml", merged_toml_bytes)
        write_zip_entry(out_zf, "META-INF/jarjar/metadata.json", combined_jarjar_bytes)
        write_zip_entry(out_zf, inner_jar_name, merged_inner_bytes)
        write_zip_entry(out_zf, hoisted_greenlight_dst, greenlight_bytes)
        for name in sorted(outer_entries):
            write_zip_entry(out_zf, name, outer_entries[name])
    os.replace(tmp_path, out_path)

    sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
    return {
        "suite_jar": out_path.name,
        "sha256": sha,
        "output_bytes": out_path.stat().st_size,
        "input_total_bytes": sum(p.stat().st_size for p in (sod_path, extra_path, reeses_path)),
        "merged_source_jars": [sod_path.name, extra_path.name, reeses_path.name],
        "excluded_jars_with_reasons": {},
        "stats": inner_stats,
    }


def write_standard_suite(
    suite_filename: str,
    input_paths: list[Path],
    out_dir: Path,
    excluded: dict[str, str],
) -> dict:
    out_path = out_dir / suite_filename
    bundle_name = out_path.stem
    jar_bytes, stats = merge_standard_sources(
        sources=[(p.name, p) for p in input_paths],
        bundle_name=bundle_name,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".jar.tmp")
    tmp_path.write_bytes(jar_bytes)
    os.replace(tmp_path, out_path)
    sha = hashlib.sha256(jar_bytes).hexdigest()
    return {
        "suite_jar": suite_filename,
        "sha256": sha,
        "output_bytes": len(jar_bytes),
        "input_total_bytes": sum(p.stat().st_size for p in input_paths),
        "merged_source_jars": [p.name for p in input_paths],
        "excluded_jars_with_reasons": excluded,
        "stats": stats,
    }


def verify_suite_jar(jar_path: Path, expected_mod_ids: list[str]) -> dict:
    errors: list[str] = []
    gl11_refs = 0
    jarjar_entries: list[tuple[str, int]] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            errors.append(f"corrupt zip entry: {bad}")
        names = zf.namelist()
        sigs = [n for n in names if is_signature_file(n)]
        if sigs:
            errors.append(f"signature files found: {sigs}")
        if "META-INF/neoforge.mods.toml" not in names:
            errors.append("missing META-INF/neoforge.mods.toml")
            found_mods = []
        else:
            doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
            found_mods = sorted(m.get("modId", "") for m in doc.get("mods", []))
            if found_mods != sorted(expected_mod_ids):
                errors.append(f"modId mismatch: got {found_mods}, expected {sorted(expected_mod_ids)}")
        for info in zf.infolist():
            fn = info.filename
            if fn.endswith(".jar"):
                jarjar_entries.append((fn, info.compress_type))
                if info.compress_type != zipfile.ZIP_STORED:
                    errors.append(f"nested jar not ZIP_STORED (compress_type={info.compress_type}): {fn}")
                nested_bytes = zf.read(fn)
                with zipfile.ZipFile(io.BytesIO(nested_bytes), "r") as nzf:
                    nbad = nzf.testzip()
                    if nbad is not None:
                        errors.append(f"corrupt nested zip {fn}: {nbad}")
                    nsigs = [n for n in nzf.namelist() if is_signature_file(n)]
                    if nsigs:
                        errors.append(f"nested signatures in {fn}: {nsigs}")
                    if "META-INF/neoforge.mods.toml" in nzf.namelist():
                        tomllib.loads(nzf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
                    for nn in nzf.namelist():
                        if nn.endswith(".class") and b"org/lwjgl/opengl/GL11" in nzf.read(nn):
                            gl11_refs += 1
            elif fn.endswith(".class"):
                if b"org/lwjgl/opengl/GL11" in zf.read(fn):
                    gl11_refs += 1
    return {
        "jar": jar_path.name,
        "testzip": None if not any("corrupt" in e for e in errors) else "FAILED",
        "sigs": 0 if not any("signature" in e for e in errors) else -1,
        "mod_ids": found_mods,
        "jarjar_entries": jarjar_entries,
        "gl11_refs": gl11_refs,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 8 merged suite JARs (JEI, FTB, Xaero, Sodium).")
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    stg = args.staging_dir
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    suites = []

    # (A) JEI-Suite-26.4.jar
    suites.append(write_standard_suite(
        suite_filename="JEI-Suite-26.4.jar",
        input_paths=[
            stg / "jei-26.4-neoforge-32.4.0.8.jar",
            stg / "justenoughbreeding-neoforge-26.4-3.4.1.jar",
            stg / "JustEnoughProfessions-neoforge-26.4-14.0.0.jar",
            stg / "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar",
        ],
        out_dir=out_dir,
        excluded={
            "jegn-1.8.5+neoforge26.4.jar": (
                "Not a JEI addon: Just Enough Guns (modId='jeg', 16.37 MB, 595 classes, 27 mixins) "
                "is a standalone firearms/vehicles mod with zero JEI dependency and a mandatory "
                "geckolib [5.5,) dependency (plus omitted modLoader/loaderVersion in neoforge.mods.toml). "
                "Excluded to preserve same-parent cohesion and avoid coupling JEI-Suite to geckolib."
            )
        },
    ))

    # (B) FTB-Suite-26.4.jar
    suites.append(write_standard_suite(
        suite_filename="FTB-Suite-26.4.jar",
        input_paths=[
            stg / "FTB-Core-Suite-26.4.jar",
            stg / "ftb-quests-neoforge-2604.0.10.jar",
            stg / "ftb-xmod-compat-neoforge-26.4.0.jar",
        ],
        out_dir=out_dir,
        excluded={},
    ))

    # (C) Xaero-Suite-26.4.jar
    suites.append(write_standard_suite(
        suite_filename="Xaero-Suite-26.4.jar",
        input_paths=[
            stg / "Xaero-Suite-26.4.jar",
            stg / "xaerotrainmap-1.0.0-26.4.jar",
        ],
        out_dir=out_dir,
        excluded={},
    ))

    # (D) Sodium-Suite-26.4.jar
    suites.append(build_sodium_suite(stg, out_dir / "Sodium-Suite-26.4.jar"))

    # Verify all outputs
    all_ok = True
    for s in suites:
        v = verify_suite_jar(out_dir / s["suite_jar"], s["stats"]["mod_ids"])
        s["verification"] = v
        if v["errors"]:
            all_ok = False
            print(f"FAIL {s['suite_jar']}: {v['errors']}", file=sys.stderr)
        else:
            print(
                f"OK   {s['suite_jar']} | {len(s['merged_source_jars'])}->1 | "
                f"mods={v['mod_ids']} | bytes={s['output_bytes']:,} | "
                f"sha256={s['sha256'][:16]} | jarjar={v['jarjar_entries']} | gl11={v['gl11_refs']}"
            )

    manifest = {
        "slice": "slice-8-jei-ftb-xaero-sodium",
        "staging_dir": str(stg),
        "jar_reduction": {
            "assigned_inputs": 13,
            "merged_inputs": sum(len(s["merged_source_jars"]) for s in suites),
            "output_suites": len(suites),
            "excluded_kept_separate": sum(len(s["excluded_jars_with_reasons"]) for s in suites),
            "net_before": 13,
            "net_after": len(suites) + sum(len(s["excluded_jars_with_reasons"]) for s in suites),
        },
        "suites": suites,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
