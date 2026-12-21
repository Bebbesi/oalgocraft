#!/usr/bin/env python3
"""Reproducible NeoForge 26.4 FML 13 Suite Merger for Slice 4 (AE2 + Refined Storage).

Builds:
  1. AE2-Suite-26.4.jar:
       AE2-Suite-26.4.jar (9 mods + ae2wtlib_api jarjar)
     + AdvancedAE-26.4.0.jar (advanced_ae + ae2addonlib jarjar)
     + Applied-Mekanistics-1.6.0+26.4.jar (appmek)
     + arseng-2.1.1-beta.jar (arseng)
     => 4 jars -> 1 suite jar (12 outer mods + 2 jarjar mods)

  2. RefinedStorage-Suite-26.4.jar:
       refinedstorage-neoforge-3.2.1-26.4.jar (refinedstorage)
     + refinedstorage-curios-integration-2.0.1-26.4.jar (refinedstorage_curios_integration)
     + refinedstorage-mekanism-integration-1.2.0-26.4.jar (refinedstorage_mekanism_integration)
     => 3 jars -> 1 suite jar (3 outer mods)

Python stdlib only. Never modifies source staging or live server directories.
"""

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

BATCH2_DIR = Path(r"C:\oalgocraft\_worktrees\fix-p3k-loot-params-batch2\_test_jars")
PORT26_DIR = Path(r"C:\oalgocraft\_build\port-26-jars")
STAGING_DIR = Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods")
OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-4-ae2-rs")

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
GL_PATTERNS = (
    b"org/lwjgl/opengl/",
    b"org/lwjgl/opengles/",
    b"org/lwjgl/glfw/",
    b"GlStateManager",
    b"blaze3d/opengl",
)
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}


def resolve_latest_jar(filename: str) -> Path:
    """Resolve the newest jar across batch2 -> port-26-jars -> staging by mtime/priority."""
    candidates = []
    for priority, base in enumerate((BATCH2_DIR, PORT26_DIR, STAGING_DIR)):
        p = base / filename
        if p.is_file():
            candidates.append((p.stat().st_mtime, -priority, p))
    if not candidates:
        raise FileNotFoundError(f"Source jar not found in any search directory: {filename}")
    # Pick highest mtime; tie-break by priority order (batch2 > port26 > staging)
    candidates.sort(reverse=True)
    return candidates[0][2]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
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


def is_license_file(name: str) -> bool:
    base = os.path.basename(name).upper()
    return "/" not in name and (base == "LICENSE" or base.startswith("LICENSE.") or base.startswith("LICENSE-"))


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

def parse_version_tuple(v: str) -> tuple:
    parts = re.split(r"[^0-9A-Za-z]+", v or "")
    out = []
    for p in parts:
        if not p:
            continue
        if p.isdigit():
            out.append((1, int(p), ""))
        else:
            out.append((0, 0, p))
    return tuple(out)


def parse_lower_loader_bound(spec: str) -> int:
    m = re.search(r"(\d+)", spec or "")
    return int(m.group(1)) if m else 1


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def merge_neoforge_toml(
    toml_docs: list[tuple[str, bytes]],
    has_merged_at: bool,
    logo_remaps: dict[str, str],
) -> tuple[bytes, list[str]]:
    merged = {}
    mods = []
    seen_mod_ids = set()
    mixins = []
    seen_mixins = set()
    access_transformers = []
    seen_ats = set()
    dependencies: dict[str, list[dict]] = {}
    extra_tables = {}
    all_scalars = {}

    mod_loaders = set()
    loader_versions = []

    for jar_name, raw in toml_docs:
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        ml = doc.get("modLoader")
        if ml:
            mod_loaders.add(ml)
        if doc.get("loaderVersion"):
            loader_versions.append(doc["loaderVersion"])

        jar_mod_ids = []
        for entry in doc.get("mods", []):
            entry = dict(entry)
            mod_id = entry.get("modId")
            if not mod_id:
                raise ValueError(f"Missing modId in {jar_name}")
            if mod_id in seen_mod_ids:
                raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
            seen_mod_ids.add(mod_id)
            jar_mod_ids.append(mod_id)
            if jar_name in logo_remaps:
                entry["logoFile"] = logo_remaps[jar_name]
            mods.append(entry)

        for k, v in doc.items():
            if k == "mods":
                continue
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
            elif k == "dependencies":
                if isinstance(v, dict):
                    for mid, dep_list in v.items():
                        target = dependencies.setdefault(mid, [])
                        for dep in dep_list:
                            if dep not in target:
                                target.append(dep)
                elif isinstance(v, list):
                    # Unscoped [[dependencies]] applies to all mods in this source jar;
                    # scope it per-modId so it merges cleanly with [[dependencies.<modId>]].
                    for mid in jar_mod_ids:
                        target = dependencies.setdefault(mid, [])
                        for dep in v:
                            if dep not in target:
                                target.append(dep)
                else:
                    raise ValueError(f"Unsupported dependencies type in {jar_name}: {type(v)}")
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

    if len(mod_loaders) != 1:
        raise ValueError(f"Incompatible modLoaders across merged jars: {sorted(mod_loaders)}")

    # Choose strictest compatible lower bound for loaderVersion (e.g. [13,) over [1,))
    if loader_versions:
        max_lower = max(parse_lower_loader_bound(lv) for lv in loader_versions)
        all_scalars["loaderVersion"] = f"[{max_lower},)"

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
    headers["X-Merged-By"] = "slice-4-ae2-rs/build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_pack_mcmeta(chunks: list[tuple[str, bytes]]) -> bytes:
    best_score = -1
    best_raw = chunks[0][1]
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        pack = obj.get("pack", {})
        fmt = pack.get("pack_format")
        if isinstance(fmt, int):
            score = fmt
        elif isinstance(pack.get("max_format"), int):
            score = pack["max_format"]
        else:
            score = 0
        if score > best_score:
            best_score = score
            best_raw = raw
    return best_raw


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
            if k in merged_values and merged_values[k] != v:
                warnings.append(f"data_map {path} conflict on key '{k}' (kept first)")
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
    by_coord: dict[str, tuple[tuple, dict]] = {}
    coord_order: list[str] = []
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver = parse_version_tuple(entry.get("version", {}).get("artifactVersion", ""))
            if coord not in by_coord:
                coord_order.append(coord)
                by_coord[coord] = (ver, entry)
            elif ver > by_coord[coord][0]:
                by_coord[coord] = (ver, entry)
    jars = [by_coord[c][1] for c in coord_order]
    kept_paths = {e["path"] for e in jars if "path" in e}
    return (json.dumps({"jars": jars}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), kept_paths


def build_suite(suite_name: str, source_paths: list[Path], out_path: Path) -> dict:
    t0 = time.perf_counter()
    warnings: list[str] = []
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    pack_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta: list[tuple[str, bytes]] = []
    enum_ext_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    logo_remaps: dict[str, str] = {}

    pkg_owner: dict[str, str] = {}
    split_packages = set()
    class_collisions = []
    resource_collisions = []
    stripped_signatures = 0
    dedup_identical = 0

    for idx, jar_path in enumerate(source_paths):
        jar_name = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            # First peek modIds in this jar so logo remapping is clean
            primary_mod_id = f"mod{idx}"
            if "META-INF/neoforge.mods.toml" in zf.namelist():
                parsed = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
                if parsed.get("mods"):
                    primary_mod_id = parsed["mods"][0].get("modId", primary_mod_id)

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                data = zf.read(name)

                if name == "META-INF/neoforge.mods.toml":
                    toml_docs.append((jar_name, data))
                    continue
                if name == "META-INF/MANIFEST.MF":
                    manifests.append((jar_name, data))
                    continue
                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_chunks.append((jar_name, data))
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
                if name in SKIPPED_META_NAMES or is_license_file(name):
                    if name in entries:
                        continue
                    entries[name] = (jar_name, data)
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
                    if name == "logo.png":
                        remapped = f"logo_{primary_mod_id}.png"
                        entries[remapped] = (jar_name, data)
                        logo_remaps[jar_name] = remapped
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
        raise ValueError(f"Split packages detected in {suite_name}: {sorted(split_packages)[:5]}")
    if class_collisions:
        raise ValueError(f"Class collisions detected in {suite_name}: {class_collisions[:5]}")
    if resource_collisions:
        raise ValueError(f"Unhandled resource collisions in {suite_name}: {resource_collisions[:10]}")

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

    jarjar_meta_bytes = None
    kept_jarjar_paths: set[str] | None = None
    if jarjar_meta:
        jarjar_meta_bytes, kept_jarjar_paths = merge_jarjar_metadata(jarjar_meta)
        # Drop any superseded nested jars not referenced by merged metadata
        for k in list(entries.keys()):
            if k.startswith("META-INF/jarjar/") and k.endswith(".jar") and k not in kept_jarjar_paths:
                del entries[k]

    toml_bytes, mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes), logo_remaps=logo_remaps)
    bundle_title = out_path.stem
    manifest_bytes = merge_manifest(manifests, bundle_title)
    pack_bytes = merge_pack_mcmeta(pack_chunks) if pack_chunks else None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".jar.tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, data)
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data, compresslevel=6)

    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        if pack_bytes is not None:
            write_entry(out_zf, "pack.mcmeta", pack_bytes)
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_services(services[svc_path]))
        if jarjar_meta_bytes is not None:
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jarjar_meta_bytes)
        if enum_ext_chunks:
            write_entry(out_zf, "META-INF/enumextensions.json", merge_enum_extensions(enum_ext_chunks))
        for name in sorted(entries):
            write_entry(out_zf, name, entries[name][1])

    os.replace(tmp_path, out_path)

    # Static verification of output JAR
    jarjar_mod_ids = []
    gl_hits = 0
    with zipfile.ZipFile(out_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt zip entry in {out_path.name}: {bad}")
        sigs = [n for n in zf.namelist() if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"Signature files leaked into {out_path.name}: {sigs}")
        parsed_toml = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = [m["modId"] for m in parsed_toml.get("mods", [])]
        for info in zf.infolist():
            n = info.filename
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested jarjar {n} is not ZIP_STORED (compress_type={info.compress_type})")
                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as nzf:
                    if nzf.testzip() is not None:
                        raise RuntimeError(f"Corrupt nested jarjar {n}")
                    if "META-INF/neoforge.mods.toml" in nzf.namelist():
                        nt = tomllib.loads(nzf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
                        for m in nt.get("mods", []):
                            jarjar_mod_ids.append(m["modId"])
            elif n.endswith(".class"):
                b = zf.read(n)
                for pat in GL_PATTERNS:
                    if pat in b:
                        gl_hits += 1

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "suite_jar": out_path.name,
        "output_path": str(out_path),
        "sha256": sha256_file(out_path),
        "size_bytes": out_path.stat().st_size,
        "mod_ids": out_mod_ids,
        "jarjar_mod_ids": jarjar_mod_ids,
        "merged_source_jars": [
            {
                "filename": p.name,
                "source_path": str(p),
                "sha256": sha256_file(p),
                "size_bytes": p.stat().st_size,
            }
            for p in source_paths
        ],
        "excluded_jars_with_reasons": [],
        "static_checks": {
            "testzip": None,
            "sigs": 0,
            "toml_valid": True,
            "jarjar_all_stored": True,
            "gl_refs": gl_hits,
            "accesstransformer_rules": at_lines,
            "json_tags_merged": len(json_collisions),
            "logo_remaps": logo_remaps,
            "warnings": warnings,
            "elapsed_ms": elapsed_ms,
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    specs = [
        (
            "AE2-Suite-26.4.jar",
            [
                "AE2-Suite-26.4.jar",
                "AdvancedAE-26.4.0.jar",
                "Applied-Mekanistics-1.6.0+26.4.jar",
                "arseng-2.1.1-beta.jar",
            ],
        ),
        (
            "RefinedStorage-Suite-26.4.jar",
            [
                "refinedstorage-neoforge-3.2.1-26.4.jar",
                "refinedstorage-curios-integration-2.0.1-26.4.jar",
                "refinedstorage-mekanism-integration-1.2.0-26.4.jar",
            ],
        ),
    ]

    results = []
    total_before = 0
    for out_name, filenames in specs:
        src_paths = [resolve_latest_jar(fn) for fn in filenames]
        total_before += len(src_paths)
        print(f"Building {out_name} from:")
        for p in src_paths:
            print(f"  - {p}")
        res = build_suite(out_name, src_paths, OUT_DIR / out_name)
        results.append(res)
        print(
            f"  -> OK: {res['size_bytes']} bytes, sha256={res['sha256'][:16]}..., "
            f"mods={len(res['mod_ids'])} (+{len(res['jarjar_mod_ids'])} jarjar), "
            f"gl_refs={res['static_checks']['gl_refs']}"
        )

    manifest = {
        "slice": "slice-4-ae2-rs",
        "port": 25584,
        "jar_count_before": total_before,
        "jar_count_after": len(results),
        "suites": results,
    }
    manifest_path = OUT_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nWrote manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
