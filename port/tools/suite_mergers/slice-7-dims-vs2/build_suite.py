#!/usr/bin/env python3
"""Reproducible NeoForge 26.4 Suite JAR builder for Slice 7 (Dims & VS2).

Builds:
  - Aether-Suite-26.4.jar         (aether + deep_aether + AetherVillages + explore_ruins_aether)
  - TwilightForest-Suite-26.4.jar (twilightforest + TwilightTreehouses)
  - VS2-Suite-26.4.jar            (valkyrienskies + eureka)

Python 3.11+ stdlib only, UTF-8, deterministic ZIP output.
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

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
PORT26_DIR = Path(r"C:\oalgocraft\_build\port-26-jars")
STAGING_DIR = Path(r"C:\oalgocraft\_release_staging\v1.0.11\mods")
DEFAULT_OUT_DIR = Path(r"C:\oalgocraft\_build\merged-suites\slice-7-dims-vs2")

SUITE_SPECS = [
    {
        "suite_jar": "Aether-Suite-26.4.jar",
        "expected_loader": "javafml",
        "sources": [
            PORT26_DIR / "aether-26.4-1.5.10-neoforge.jar",
            STAGING_DIR / "deep_aether-26.4-1.1.5.1.jar",
            STAGING_DIR / "AetherVillages-26.4-1.0.8-neoforge.jar",
            STAGING_DIR / "explore_ruins_aether-1.0.0-neoforge-26.4.jar",
        ],
    },
    {
        "suite_jar": "TwilightForest-Suite-26.4.jar",
        "expected_loader": "javafml",
        "sources": [
            STAGING_DIR / "twilightforest-26.4.0-4.12-universal.jar",
            STAGING_DIR / "TwilightTreehouses-1.0.2-26.4-neoforge.jar",
        ],
    },
    {
        "suite_jar": "VS2-Suite-26.4.jar",
        "expected_loader": "kotlinforforge",
        "sources": [
            PORT26_DIR / "valkyrienskies-26.4-ported.jar",
            PORT26_DIR / "eureka-26.4-ported.jar",
        ],
    },
]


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


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def version_sort_key(ver: str) -> tuple:
    tokens = re.findall(r"\d+|[A-Za-z]+", ver or "")
    out = []
    for t in tokens:
        if t.isdigit():
            out.append((1, int(t), ""))
        else:
            out.append((0, 0, t.lower()))
    return tuple(out)


def pack_format_score(raw: bytes) -> tuple[int, int]:
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
        pack = obj.get("pack", {})
        mx = pack.get("max_format")
        if isinstance(mx, list) and mx:
            mx_val = int(mx[0])
        elif isinstance(mx, int):
            mx_val = mx
        else:
            mx_val = int(pack.get("pack_format", 0) or 0)
        mn = pack.get("min_format")
        if isinstance(mn, list) and mn:
            mn_val = int(mn[0])
        elif isinstance(mn, int):
            mn_val = mn
        else:
            mn_val = mx_val
        return (mx_val, mn_val)
    except Exception:
        return (0, 0)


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
        else:
            dump_toml_table(lines, v, header)


def serialize_toml(data: dict) -> str:
    lines: list[str] = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


# --- Metadata & Resource Mergers ---

def merge_neoforge_toml(
    toml_docs: list[tuple[str, dict]],
    expected_loader: str,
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
    all_scalars: dict = {}

    loaders_seen: set[str] = set()
    loader_versions_seen: set[str] = set()

    for jar_name, doc in toml_docs:
        ml = doc.get("modLoader")
        lv = doc.get("loaderVersion")
        if ml != expected_loader:
            raise ValueError(f"{jar_name} modLoader={ml!r} != expected {expected_loader!r}")
        loaders_seen.add(ml)
        if lv:
            loader_versions_seen.add(lv)

        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    mod_id = entry.get("modId")
                    if not mod_id:
                        raise ValueError(f"Missing modId in {jar_name}")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    mods.append(dict(entry))
            elif k == "mixins" and isinstance(v, list):
                for entry in v:
                    cfg = entry.get("config")
                    if cfg not in seen_mixins:
                        seen_mixins.add(cfg)
                        mixins.append(dict(entry))
            elif k == "accessTransformers" and isinstance(v, list):
                for entry in v:
                    f = entry.get("file")
                    if f not in seen_ats:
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

    if len(loaders_seen) != 1:
        raise ValueError(f"Incompatible modLoaders: {sorted(loaders_seen)}")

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
    tomllib.loads(text)  # Strict round-trip check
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
    }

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
    headers["X-Merged-By"] = "slice-7-dims-vs2/build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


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


def merge_jarjar_metadata(chunks: list[tuple[str, bytes]], warnings: list[str]) -> tuple[bytes, set[str]]:
    by_coord: dict[str, tuple[tuple, dict, str]] = {}
    order: list[str] = []
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            art_ver = entry.get("version", {}).get("artifactVersion", "")
            vkey = version_sort_key(art_ver)
            if coord not in by_coord:
                by_coord[coord] = (vkey, entry, jar_name)
                order.append(coord)
            else:
                prev_vkey, prev_entry, prev_jar = by_coord[coord]
                if vkey > prev_vkey:
                    warnings.append(
                        f"jarjar {coord}: upgraded {prev_entry.get('path')} ({prev_jar}) -> {entry.get('path')} ({jar_name})"
                    )
                    by_coord[coord] = (vkey, entry, jar_name)
    jars = [by_coord[c][1] for c in order]
    referenced_paths = {j["path"] for j in jars if "path" in j}
    return (json.dumps({"jars": jars}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), referenced_paths


def count_gl11_refs(jar_path: Path) -> int:
    count = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for n in zf.namelist():
            if n.endswith(".class"):
                if b"org/lwjgl/opengl/GL11" in zf.read(n):
                    count += 1
    return count


def build_one_suite(spec: dict, out_dir: Path) -> dict:
    t0 = time.perf_counter()
    suite_jar = spec["suite_jar"]
    expected_loader = spec["expected_loader"]
    jar_paths: list[Path] = spec["sources"]
    out_path = out_dir / suite_jar

    for p in jar_paths:
        if not p.is_file():
            raise FileNotFoundError(f"Missing input jar: {p}")

    warnings: list[str] = []
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, dict]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta: list[tuple[str, bytes]] = []
    pack_mcmetas: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}

    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()
    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []
    stripped_signatures = 0
    dedup_identical = 0

    for jar_path in jar_paths:
        jar_name = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            if "META-INF/neoforge.mods.toml" not in zf.namelist():
                raise ValueError(f"{jar_name} lacks META-INF/neoforge.mods.toml")
            doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            primary_mod_id = (doc.get("mods") or [{}])[0].get("modId", jar_path.stem)

            # Determine per-jar renames for enumExtensions & logoFile collisions
            rename_map: dict[str, str] = {}
            for m in doc.get("mods", []):
                mid = m.get("modId", primary_mod_id)
                ee = m.get("enumExtensions")
                if ee and ee in entries:
                    new_ee = f"META-INF/{mid}_enumextensions.json"
                    rename_map[ee] = new_ee
                    m["enumExtensions"] = new_ee
                lf = m.get("logoFile")
                if lf and lf in entries:
                    base, ext = os.path.splitext(lf)
                    new_lf = f"{mid}_{base}{ext}"
                    rename_map[lf] = new_lf
                    m["logoFile"] = new_lf

            toml_docs.append((jar_name, doc))

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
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
                if name == "pack.mcmeta":
                    pack_mcmetas.append((jar_name, data))
                    continue

                target_name = rename_map.get(name, name)

                if target_name.endswith(".class"):
                    pkg = target_name.rsplit("/", 1)[0] if "/" in target_name else ""
                    if pkg in pkg_owner and pkg_owner[pkg] != jar_name:
                        split_packages.add((pkg, pkg_owner[pkg], jar_name))
                    else:
                        pkg_owner.setdefault(pkg, jar_name)

                if target_name in entries:
                    prev_jar, prev_data = entries[target_name]
                    if prev_data == data:
                        dedup_identical += 1
                        continue
                    if is_tag_json(target_name) or is_atlas_json(target_name) or is_datamap_json(target_name):
                        json_collisions.setdefault(target_name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if target_name.endswith(".class"):
                        class_collisions.append((target_name, prev_jar, jar_name))
                        continue
                    resource_collisions.append((target_name, prev_jar, jar_name))
                    continue

                entries[target_name] = (jar_name, data)

    if split_packages:
        raise ValueError(f"{suite_jar}: split packages detected: {sorted(split_packages)[:5]}")
    if class_collisions:
        raise ValueError(f"{suite_jar}: non-identical class collisions: {class_collisions[:5]}")
    if resource_collisions:
        raise ValueError(f"{suite_jar}: unhandled resource collisions: {resource_collisions[:10]}")

    # Merge colliding JSON resources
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

    # Select best pack.mcmeta (highest pack format)
    if pack_mcmetas:
        best_pack = max(pack_mcmetas, key=lambda item: pack_format_score(item[1]))
        entries["pack.mcmeta"] = best_pack

    at_bytes = None
    at_lines = 0
    if at_chunks:
        at_bytes, at_lines = merge_accesstransformers(at_chunks)

    toml_bytes, mod_ids = merge_neoforge_toml(
        toml_docs,
        expected_loader=expected_loader,
        has_merged_at=bool(at_bytes),
    )

    jarjar_bytes = None
    if jarjar_meta:
        jarjar_bytes, _ = merge_jarjar_metadata(jarjar_meta, warnings)

    bundle_name = out_path.stem
    manifest_bytes = merge_manifest(manifests, bundle_name)

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(zi, data, compresslevel=6 if zi.compress_type == zipfile.ZIP_DEFLATED else None)

    class_count = 0
    nested_jar_count = 0
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_services(services[svc_path]))
        if jarjar_bytes is not None:
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jarjar_bytes)

        for name in sorted(entries):
            _, data = entries[name]
            if name.endswith(".class"):
                class_count += 1
            if name.endswith(".jar"):
                nested_jar_count += 1
            write_entry(out_zf, name, data)

    os.replace(tmp_path, out_path)

    # Strict post-write verification
    with zipfile.ZipFile(out_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"{suite_jar}: corrupt zip entry {bad}")
        sigs = [n for n in zf.namelist() if is_signature_file(n)]
        if sigs:
            raise RuntimeError(f"{suite_jar}: signature files remain: {sigs}")
        parsed = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = sorted(m["modId"] for m in parsed.get("mods", []))
        if out_mod_ids != mod_ids:
            raise RuntimeError(f"{suite_jar}: modId mismatch {out_mod_ids} vs {mod_ids}")
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"{suite_jar}: nested jar not ZIP_STORED: {info.filename}")

    in_gl11 = sum(count_gl11_refs(p) for p in jar_paths)
    out_gl11 = count_gl11_refs(out_path)
    if out_gl11 > in_gl11:
        raise RuntimeError(f"{suite_jar}: GL11 refs increased {in_gl11} -> {out_gl11}")

    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "suite_jar": suite_jar,
        "path": str(out_path),
        "size_bytes": out_path.stat().st_size,
        "sha256": sha256,
        "mod_loader": expected_loader,
        "mod_ids": out_mod_ids,
        "merged_source_jars": [str(p) for p in jar_paths],
        "excluded_jars_with_reasons": {},
        "stats": {
            "class_count": class_count,
            "nested_jars_stored": nested_jar_count,
            "json_merged": merged_json_count,
            "services_merged": len(services),
            "accesstransformer_rules": at_lines,
            "dedup_identical": dedup_identical,
            "stripped_signatures": stripped_signatures,
            "gl11_refs_in": in_gl11,
            "gl11_refs_out": out_gl11,
            "elapsed_ms": elapsed_ms,
        },
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 7 NeoForge 26.4 merged suite JARs.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory")
    args = parser.parse_args()

    results = []
    for spec in SUITE_SPECS:
        res = build_one_suite(spec, args.out_dir)
        results.append(res)
        print(
            f"[OK] {res['suite_jar']} ({res['size_bytes']:,} B, sha256={res['sha256'][:16]}...) "
            f"mods={res['mod_ids']} classes={res['stats']['class_count']} "
            f"nested_jars={res['stats']['nested_jars_stored']} json_merged={res['stats']['json_merged']} "
            f"gl11={res['stats']['gl11_refs_out']} ({res['stats']['elapsed_ms']} ms)"
        )

    manifest = {
        "slice": "slice-7-dims-vs2",
        "jar_count_before": sum(len(r["merged_source_jars"]) for r in results),
        "jar_count_after": len(results),
        "suites": [
            {
                "suite_jar": r["suite_jar"],
                "sha256": r["sha256"],
                "size_bytes": r["size_bytes"],
                "mod_loader": r["mod_loader"],
                "mod_ids": r["mod_ids"],
                "merged_source_jars": r["merged_source_jars"],
                "excluded_jars_with_reasons": r["excluded_jars_with_reasons"],
            }
            for r in results
        ],
    }

    manifest_path = args.out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[OK] Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
