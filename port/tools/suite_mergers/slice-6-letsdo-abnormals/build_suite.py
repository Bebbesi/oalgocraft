#!/usr/bin/env python3
"""Reproducible NeoForge 26.4 Suite JAR Builder for Slice 6 (LetsDo + Abnormals).

Python stdlib only, UTF-8, deterministic output (sorted entries, fixed ZipInfo mtime).

Builds:
  (A) LetsDo-Suite-26.4.jar
      letsdo-foundation + letsdo-beachparty, letsdo-bloomingnature,
      letsdo-farm_and_charm, letsdo-herbalbrews, letsdo-meadow,
      letsdo-vinery, letsdo-wildernature (8 -> 1)
  (B) Abnormals-Suite-26.4.jar
      blueprint + atmospheric, autumnity, buzzier_bees,
      environmental, neapolitan, upgrade_aquatic (7 -> 1)

Usage:
    python build_suite.py [--out-dir <dir>]
"""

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
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}
DEFAULT_SOURCE_DIRS = [
    r"C:\oalgocraft\_worktrees\fix-p3k-loot-params-batch2\_test_jars",
    r"C:\oalgocraft\_release_staging\v1.0.11\mods",
    r"C:\oalgocraft\_build\port-26-jars",
]

SUITES = [
    {
        "suite_jar": "LetsDo-Suite-26.4.jar",
        "description": "Let's Do Suite (Foundation + Addons)",
        "jars": [
            "letsdo-foundation-neoforge-26.4-1.1.0.jar",
            "letsdo-beachparty-neoforge-26.4-2.1.7.jar",
            "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar",
            "letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar",
            "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar",
            "letsdo-meadow-neoforge-26.4-1.4.12.jar",
            "letsdo-vinery-neoforge-26.4-1.5.6.jar",
            "letsdo-wildernature-neoforge-26.4-1.1.8.jar",
        ],
    },
    {
        "suite_jar": "Abnormals-Suite-26.4.jar",
        "description": "Team Abnormals Suite (Blueprint + Addons)",
        "jars": [
            "blueprint-26.4-8.2.6.jar",
            "atmospheric-26.4-7.1.1.jar",
            "autumnity-26.4-6.1.1.jar",
            "buzzier_bees-26.4-7.0.1.jar",
            "environmental-26.4-5.1.0.jar",
            "neapolitan-26.4-6.1.0.jar",
            "upgrade_aquatic-26.4-7.0.4.jar",
        ],
    },
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def resolve_latest_jar(filename: str, source_dirs: list[str]) -> Path:
    """Resolve input jar: priority-1 _test_jars wins if present; otherwise newest mtime."""
    test_dir = Path(source_dirs[0]) / filename
    if test_dir.is_file():
        return test_dir
    candidates = [Path(d) / filename for d in source_dirs[1:] if (Path(d) / filename).is_file()]
    if not candidates:
        raise FileNotFoundError(f"Source jar not found in any source dir: {filename}")
    # Pick the newest by mtime (preserving all latest swarm/p3k patches)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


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
        else:
            dump_toml_table(lines, v, header)


def serialize_toml(data: dict) -> str:
    lines: list[str] = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def parse_version_tuple(ver_str: str) -> tuple:
    parts = re.split(r"[^0-9A-Za-z]+", ver_str or "")
    out = []
    for p in parts:
        if p.isdigit():
            out.append((1, int(p), ""))
        elif p:
            out.append((0, 0, p))
    return tuple(out)


def merge_neoforge_toml(toml_docs, has_merged_at: bool, logo_remaps: dict[tuple[str, str], str]):
    merged = {}
    mods = []
    seen_mod_ids = set()
    mixins = []
    seen_mixins = set()
    access_transformers = []
    seen_ats = set()
    dependencies = {}
    extra_tables = {}
    expected_loader = None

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
        ml = doc.get("modLoader")
        if expected_loader is None:
            expected_loader = ml
        elif ml != expected_loader:
            raise ValueError(f"Incompatible modLoader '{ml}' in {jar_name} (expected '{expected_loader}')")

        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId '{mod_id}' in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    lf = entry.get("logoFile")
                    if lf and (jar_name, lf) in logo_remaps:
                        entry["logoFile"] = logo_remaps[(jar_name, lf)]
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


def merge_accesstransformers(chunks) -> tuple[bytes | None, int]:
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
    if not seen:
        return None, 0
    return ("\n".join(lines) + "\n").encode("utf-8"), len(seen)


def merge_manifest(manifests, bundle_name: str) -> bytes:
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
    headers["X-Merged-By"] = "build_suite.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_pack_mcmeta(chunks, description: str) -> bytes | None:
    if not chunks:
        return None
    best_obj = None
    best_fmt = -1
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        pack = obj.get("pack", {})
        fmt = pack.get("pack_format", 0)
        if isinstance(fmt, list):
            fmt = fmt[0] if fmt else 0
        if fmt > best_fmt:
            best_fmt = fmt
            best_obj = obj
    if best_obj is None:
        return None
    out = json.loads(json.dumps(best_obj))
    out.setdefault("pack", {})["description"] = description
    return (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_tag_json(chunks, warnings: list[str], path: str) -> bytes:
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


def merge_datamap_json(chunks, warnings: list[str], path: str) -> bytes:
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


def merge_jarjar_metadata(chunks) -> tuple[bytes, set[str]]:
    by_coord = {}
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("jars", []):
            ident = entry.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            ver = entry.get("version", {}).get("artifactVersion", "")
            vt = parse_version_tuple(ver)
            if coord not in by_coord or vt > by_coord[coord][0]:
                by_coord[coord] = (vt, entry)
    kept_entries = [by_coord[c][1] for c in sorted(by_coord)]
    kept_paths = {e.get("path", "") for e in kept_entries}
    return (json.dumps({"jars": kept_entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), kept_paths


def build_suite(suite_cfg: dict, out_dir: Path, source_dirs: list[str]) -> dict:
    t0 = time.perf_counter()
    suite_name = suite_cfg["suite_jar"]
    out_path = out_dir / suite_name
    jar_paths = [resolve_latest_jar(fn, source_dirs) for fn in suite_cfg["jars"]]

    warnings: list[str] = []
    pkg_owner: dict[str, str] = {}
    split_packages = set()
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs = []
    manifests = []
    at_chunks = []
    pack_mcmetas = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    jarjar_meta = []
    enum_ext_chunks = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    logo_remaps: dict[tuple[str, str], str] = {}

    stripped_signatures = 0
    dedup_identical = 0
    class_collisions = []
    resource_collisions = []

    # Pre-read each jar's primary modId and logoFile so colliding root logos can be remapped cleanly
    jar_mod_logos: dict[str, tuple[str, str | None]] = {}
    for idx, jp in enumerate(jar_paths):
        jname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            if "META-INF/neoforge.mods.toml" in zf.namelist():
                doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
                mods = doc.get("mods", [])
                if mods:
                    jar_mod_logos[jname] = (mods[0].get("modId", f"mod{idx}"), mods[0].get("logoFile"))

    for idx, jp in enumerate(jar_paths):
        jar_name = jp.name
        mod_id, logo_file = jar_mod_logos.get(jar_name, (f"mod{idx}", None))
        with zipfile.ZipFile(jp, "r") as zf:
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
                    pack_mcmetas.append((jar_name, data))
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

                if name.endswith(".class"):
                    pkg = name.rsplit("/", 1)[0] if "/" in name else ""
                    if pkg in pkg_owner and pkg_owner[pkg] != jar_name:
                        split_packages.add((pkg, pkg_owner[pkg], jar_name))
                    else:
                        pkg_owner.setdefault(pkg, jar_name)

                # Remap colliding per-mod logoFile cleanly for addons (parent idx==0 keeps original)
                if idx > 0 and logo_file and name == logo_file and name in entries:
                    ext = os.path.splitext(name)[1] or ".png"
                    remapped = f"suite_logo_{mod_id}{ext}"
                    logo_remaps[(jar_name, name)] = remapped
                    entries[remapped] = (jar_name, data)
                    continue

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
        raise ValueError(f"{suite_name}: split packages detected: {sorted(split_packages)[:5]}")
    if class_collisions:
        raise ValueError(f"{suite_name}: conflicting classes detected: {class_collisions[:5]}")
    if resource_collisions:
        raise ValueError(f"{suite_name}: unhandled resource collisions: {resource_collisions[:5]}")

    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            merged_bytes = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            merged_bytes = merge_atlas_json(chunks)
        else:
            merged_bytes = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", merged_bytes)

    at_bytes, at_lines = merge_accesstransformers(at_chunks)
    toml_bytes, mod_ids = merge_neoforge_toml(toml_docs, has_merged_at=bool(at_bytes), logo_remaps=logo_remaps)
    bundle_title = os.path.splitext(suite_name)[0]
    manifest_bytes = merge_manifest(manifests, bundle_title)
    pack_bytes = merge_pack_mcmeta(pack_mcmetas, suite_cfg["description"])

    jarjar_bytes = None
    if jarjar_meta:
        jarjar_bytes, kept_jj_paths = merge_jarjar_metadata(jarjar_meta)
        for k in list(entries.keys()):
            if k.startswith("META-INF/jarjar/") and k.endswith(".jar") and k not in kept_jj_paths:
                del entries[k]

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = out_dir / (suite_name + ".tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
        zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, data)
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data, compresslevel=6)

    class_count = 0
    written = 0
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        write_entry(out_zf, "META-INF/MANIFEST.MF", manifest_bytes)
        written += 1
        write_entry(out_zf, "META-INF/neoforge.mods.toml", toml_bytes)
        written += 1
        if pack_bytes is not None:
            write_entry(out_zf, "pack.mcmeta", pack_bytes)
            written += 1
        if at_bytes is not None:
            write_entry(out_zf, "META-INF/accesstransformer.cfg", at_bytes)
            written += 1
        for svc_path in sorted(services):
            write_entry(out_zf, svc_path, merge_services(services[svc_path]))
            written += 1
        if jarjar_bytes is not None:
            write_entry(out_zf, "META-INF/jarjar/metadata.json", jarjar_bytes)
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

    # Mandatory static verification on output jar
    with zipfile.ZipFile(out_path, "r") as check_zf:
        bad_zip = check_zf.testzip()
        if bad_zip is not None:
            raise ValueError(f"{suite_name}: testzip failed on {bad_zip}")
        sigs = [n for n in check_zf.namelist() if is_signature_file(n)]
        if sigs:
            raise ValueError(f"{suite_name}: signature files present: {sigs}")
        parsed_toml = tomllib.loads(check_zf.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        out_mod_ids = sorted(m.get("modId", "") for m in parsed_toml.get("mods", []))
        bad_jj = [
            i.filename for i in check_zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jj:
            raise ValueError(f"{suite_name}: compressed nested jarjar entries: {bad_jj}")
        gl11_hits = [
            n for n in check_zf.namelist()
            if n.endswith(".class") and b"org/lwjgl/opengl/GL11" in check_zf.read(n)
        ]

    out_sha = sha256_file(out_path)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "suite_jar": suite_name,
        "sha256": out_sha,
        "size_bytes": out_path.stat().st_size,
        "mod_ids": out_mod_ids,
        "mod_count": len(out_mod_ids),
        "class_count": class_count,
        "entries_written": written,
        "json_merged": len(json_collisions),
        "accesstransformer_rules": at_lines,
        "logos_remapped": len(logo_remaps),
        "dedup_identical": dedup_identical,
        "stripped_signatures": stripped_signatures,
        "gl11_refs": len(gl11_hits),
        "warnings": warnings,
        "merged_source_jars": [
            {
                "filename": jp.name,
                "source_path": str(jp),
                "sha256": sha256_file(jp),
                "size_bytes": jp.stat().st_size,
            }
            for jp in jar_paths
        ],
        "excluded_jars_with_reasons": [],
        "elapsed_ms": elapsed_ms,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Slice 6 LetsDo & Abnormals Suite JARs.")
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent),
        help="Output directory for suite jars and manifest.json",
    )
    args = parser.parse_args()
    out_dir = Path(args.out_dir)

    results = []
    for suite_cfg in SUITES:
        res = build_suite(suite_cfg, out_dir, DEFAULT_SOURCE_DIRS)
        results.append(res)
        print(
            f"[OK] {res['suite_jar']} | {len(res['merged_source_jars'])} -> 1 | "
            f"mods={res['mod_count']} classes={res['class_count']} "
            f"json_merged={res['json_merged']} AT={res['accesstransformer_rules']} "
            f"GL11={res['gl11_refs']} sha256={res['sha256'][:16]}... ({res['elapsed_ms']} ms)"
        )

    manifest = {
        "slice": "slice-6-letsdo-abnormals",
        "jar_count_before": sum(len(r["merged_source_jars"]) for r in results),
        "jar_count_after": len(results),
        "suites": results,
    }
    manifest_path = out_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"[OK] Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
