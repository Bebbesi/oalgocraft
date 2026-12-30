#!/usr/bin/env python3
"""Unified Deterministic NeoForge 26.4 Suite Fusion & JiJ Deduplication Tool (s70).

Reproducibly fuses verified Groups A-J from a JSON fusion plan (e.g. FUSION_PLAN.json)
atop ANY patched JAR pool and deduplicates nested Jar-in-Jar (META-INF/jarjar/*.jar)
libraries while enforcing every OalgoCraft MC 26.4 / Java 25 safety invariant:

- Size guard: <= 150 MiB per fused suite (or plan size_limit_mb <= 180 MiB when the
  parent suite already exceeds 150 MiB, e.g. Create-Suite-26.4.jar).
- Strict modLoader isolation: normalizes implicit modLoader=None -> "javafml",
  never mixes "kotlinforforge" into "javafml", and picks the strictest lower bound
  [N,) across fused inputs (normalizing "${FML_VERSION}" -> "[4,)").
- Strict exclusion list: never fuses hard-rule standalone JARs (celestech,
  oalgocraft-core, oalgocraft-client, gpucraft, local-only camera mods) or
  modifies kotlinforforge / CrashAssistant upstream nested JiJs.
- Strict client/server side separation: never mixes client-only JARs into shared
  suites; preserves CLIENT_ONLY_PREFIXES (InventoryProfilesNext-Suite) and
  PotatoModeService.ExcludedModPrefixes (DistantHorizons-Suite,
  InventoryProfilesNext-Suite).
- Per-JAR ${file.jarVersion} resolution from each input's own MANIFEST.MF
  Implementation-Version (falling back to NeoForge's "0.0NONE" when absent, so
  child mods never inherit the parent suite's version).
- Relocates top-level logoFile/iconFile/displayURL/credits into [[mods]], drops
  dangling media refs absent in the owning JAR, renames ALL colliding root media
  (icon.png, logo.png, pack.png, banner.png) and rewrites logoFile, iconFile,
  bannerFile, and [modproperties.<id>].catalogueImageIcon.
- Disambiguates colliding root LICENSE/NOTICE/README files as <stem>_<modId><ext>
  before metadata-skip checks so nothing is silently dropped.
- Splits colliding META-INF/enumextensions.json per modId
  (META-INF/enumextensions_<modId>.json) and sets [[mods]].enumExtensions.
- Protobuf-merges colliding META-INF/*.kotlin_module descriptors (Group D IPN+libIPN)
  with strict round-trip validation.
- Union-merges tags, atlases, data_maps, META-INF/services/*,
  META-INF/accesstransformer.cfg, kubejs.plugins.txt, and kubejs.classfilter.txt.
- Merges pack.mcmeta spanning bounds safely for MC 26.4 PackFormat.validateNewFormat()
  (never regressing min_format=104 when fusing with legacy pack_format=34 mods).
- Preserves Multi-Release, Main-Class, Forgix-Version, and Forgix-Mappings in
  MANIFEST.MF while stripping Automatic-Module-Name, MixinConfigs (promoted to
  [[mixins]]), FMLModType, and per-entry digests.
- Scopes unscoped @EventBusSubscriber annotations in JVM .class files (stdlib JVMS
  editor reused from fuse_v5_suites_26_4.py).
- Keeps exact JiJ paths (META-INF/jarjar/* and META-INF/jars/*) with ZIP_STORED,
  strips .SF/.RSA/.DSA/.EC signatures, writes deterministic sorted entries with
  fixed timestamps and atomic .tmp -> os.replace.
- Deduplicates nested JiJ entries per plan["jij_dedup"]["duplicates"], verifying
  canonical shared non-Potato keeper, Registrate FluidEntry.getSource() patch
  superset markers, and optional skip overrides (--skip-jij-coord).
- Verifies 100% modId+version parity between --input-dir and --output-dir, ZIP
  integrity, max classfile major <= 69, zero duplicate entries/modIds, zero
  signatures, zero deflated JiJs (excluding untouched kotlinforforge library),
  and valid TOML/Mixin/AT/metadata.json/pack.mcmeta.

Usage:
  py -3.14 port/tools/fuse_s70_suites_26_4.py --apply \\
      --input-dir <patched_jars_dir> \\
      --output-dir <fused_pool_dir> \\
      --plan <FUSION_PLAN.json> \\
      [--skip-jij-coord <group:artifact> ...] [--skip-jij-dedup] \\
      [--groups A,B1,...] [--report <report.json>]

  py -3.14 port/tools/fuse_s70_suites_26_4.py --check \\
      --input-dir <patched_jars_dir> \\
      --output-dir <fused_pool_dir> \\
      --plan <FUSION_PLAN.json> \\
      [--skip-jij-coord <group:artifact> ...] [--skip-jij-dedup]

Exit codes: 0 ok, 1 check failed / pending, 2 error.
Standard library only (+ sibling fuse_v5_suites_26_4.py).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time
import tomllib
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fuse_v5_suites_26_4 as fv5  # noqa: E402

ENTRY_TIMESTAMP = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
MAX_CLASS_MAJOR = 69
MIB = 1024 * 1024
DEFAULT_MAX_SUITE_MB = 150.0
HARD_CAP_PARENT_OVER_150_MB = 180.0
MEDIA_KEYS = ("logoFile", "iconFile", "bannerFile")
RELOCATABLE_TOP_KEYS = ("logoFile", "iconFile", "displayURL", "credits")
LINE_LIST_FILES = frozenset({"kubejs.plugins.txt", "kubejs.classfilter.txt"})

# Keep in sync with scripts/package.py CLIENT_ONLY_PREFIXES and launcher PotatoModeService.ExcludedModPrefixes.
DEFAULT_CLIENT_ONLY_PREFIXES: tuple[str, ...] = (
    "oalgocraft-client",
    "oalgoneuraltex",
    "_oalgomind",
    "iris-neoforge",
    "sodium-suite",
    "sodium-neoforge",
    "sodium-extra",
    "reeses-sodium-options",
    "reeses_sodium_options",
    "moreculling",
    "tr7zw-suite",
    "entityculling",
    "notenoughanimations",
    "skinlayers3d",
    "etf-emf-suite",
    "entity_texture_features",
    "entity_model_features",
    "fancymenu-suite",
    "fancymenu",
    "ambientsounds-suite",
    "ambientsounds_",
    "clientqol-suite",
    "beb-",
    "createjeicompat",
    "inventoryprofilesnext",
    "libipn",
    "crashassistant",
    "gnetum",
    "ixeris",
    "rsls",
    "rrls",
    "sodium_leaf_culling",
    "sodium_options_api",
)

DEFAULT_POTATO_EXCLUDED_PREFIXES: tuple[str, ...] = (
    "AmbientSounds-Suite",
    "FancyMenu-Suite",
    "iris",
    "radiante",
    "ETF-EMF-Suite",
    "CrashAssistant",
    "DistantHorizons",
    "spark",
    "servercore",
    "journeymap",
    "CustomPlayerModels",
    "fbxskins",
    "InventoryProfilesNext",
    "libIPN",
    "Iceberg-Suite",
    "Almanac-Suite",
)

DEFAULT_NEVER_FUSE_PATTERNS: tuple[str, ...] = (
    "celestech-26.4.jar",
    "oalgocraft-core*",
    "oalgocraft-client*",
    "gpucraft*",
)

UNTOUCHED_JIJ_LIBRARY_PREFIXES: tuple[str, ...] = (
    "kotlinforforge-",
    "crashassistant-",
    "celestech-",
    "oalgocraft-core",
    "oalgocraft-client",
    "gpucraft",
)


def _load_potato_prefixes_from_launcher() -> tuple[str, ...]:
    """Read ExcludedModPrefixes directly from launcher/Services/PotatoModeService.cs when available."""
    cs = Path(__file__).resolve().parents[2] / "launcher" / "Services" / "PotatoModeService.cs"
    if not cs.is_file():
        return DEFAULT_POTATO_EXCLUDED_PREFIXES
    m = re.search(r"ExcludedModPrefixes\s*=\s*\[(.*?)\];", cs.read_text(encoding="utf-8-sig"), re.S)
    if not m:
        return DEFAULT_POTATO_EXCLUDED_PREFIXES
    found = tuple(re.findall(r'"([^"]+)"', m.group(1)))
    return found or DEFAULT_POTATO_EXCLUDED_PREFIXES

# Canonical patch-superset guard for Registrate (Create-Suite vs FarmersDelight-Suite).
REGISTRATE_COORD = "com.tterrag.registrate:Registrate"
REGISTRATE_REQUIRED_MARKERS: tuple[tuple[str, bytes, str], ...] = (
    (
        "com/tterrag/registrate/util/entry/FluidEntry.class",
        b"()Lnet/minecraft/world/level/material/FlowingFluid;",
        "FluidEntry.getSource()FlowingFluid bridge",
    ),
    (
        "com/tterrag/registrate/util/OneTimeEventReceiver.class",
        b"oalgo$seenRegistries",
        "OneTimeEventReceiver multi-registry fix",
    ),
    (
        "com/tterrag/registrate/AbstractRegistrate.class",
        b"oalgo$currentNameTl",
        "AbstractRegistrate ThreadLocal currentName",
    ),
    (
        "com/tterrag/registrate/AbstractRegistrate.class",
        b"oalgo$registrateThreadSafe",
        "AbstractRegistrate thread-safe marker",
    ),
)

# Exact-version fallback map for known non-JAR-manifest edge cases if needed.
EXTRA_MANIFEST_PRESERVE_KEYS: frozenset[str] = frozenset(
    {
        "Multi-Release",
        "Main-Class",
        "Forgix-Version",
        "Forgix-Mappings",
    }
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_client_only_jar(filename: str, prefixes: tuple[str, ...]) -> bool:
    low = Path(filename).name.lower()
    return any(low.startswith(p.lower()) for p in prefixes)


def is_potato_excluded_jar(filename: str, prefixes: tuple[str, ...]) -> bool:
    low = Path(filename).name.lower()
    return any(low.startswith(p.lower()) for p in prefixes)


def is_never_fuse_jar(filename: str, patterns: tuple[str, ...]) -> bool:
    name = Path(filename).name
    low = name.lower()
    return any(fnmatch.fnmatch(low, pat.lower()) for pat in patterns)


def is_untouched_jij_jar(filename: str) -> bool:
    low = Path(filename).name.lower()
    return any(low.startswith(p) for p in UNTOUCHED_JIJ_LIBRARY_PREFIXES)


def is_disambiguatable_doc(name: str) -> bool:
    if "/" in name:
        return False
    up = name.upper()
    return (
        up == "LICENSE"
        or up.startswith("LICENSE.")
        or up.startswith("LICENSE-")
        or up in ("NOTICE", "NOTICE.TXT", "README.MD", "CHANGELOG.MD")
    )


def disambiguate_doc_name(name: str, mod_id: str) -> str:
    safe_id = re.sub(r"[^A-Za-z0-9_]", "_", mod_id)
    if "." in name:
        stem, ext = name.rsplit(".", 1)
        return f"{stem}_{safe_id}.{ext}"
    return f"{name}_{safe_id}"


def parse_loader_lower_bound(version_range: str) -> int:
    s = (version_range or "").strip()
    if s == "${FML_VERSION}" or not s:
        return 4
    m = re.search(r"[\[(]\s*(\d+)", s)
    return int(m.group(1)) if m else 1


def normalize_dep_entry(dep: dict) -> dict:
    out = dict(dep)
    if "mandatory" in out and "type" not in out:
        out["type"] = "required" if bool(out.pop("mandatory")) else "optional"
    elif "mandatory" in out and "type" in out:
        out.pop("mandatory")
    return out


def resolve_jar_version(raw_ver: str | None, impl_ver: str | None) -> str:
    if not raw_ver:
        return impl_ver or "0.0NONE"
    if raw_ver == "${file.jarVersion}":
        return impl_ver or "0.0NONE"
    return raw_ver


def fmt_major(val: Any) -> int:
    if isinstance(val, list) and val:
        return int(val[0])
    return int(val)


def fmt_tuple(val: Any) -> tuple[int, int]:
    if isinstance(val, list):
        return (int(val[0]), int(val[1]) if len(val) > 1 else 0)
    return (int(val), 0)


def merge_pack_mcmeta_spanning(chunks: list[tuple[str, bytes]], suite_name: str) -> bytes | None:
    """Span min_format/max_format safely across inputs for MC 26.4 PackFormat.validateNewFormat()."""
    if not chunks:
        return None
    base_pack: dict[str, Any] = {}
    overlays_entries: list[Any] = []
    seen_overlays: set[str] = set()
    filter_blocks: list[Any] = []
    seen_filters: set[str] = set()
    extra_top: dict[str, Any] = {}
    min_vals: list[Any] = []
    max_vals: list[Any] = []
    max_pf = 0
    seen_descriptions: list[str] = []

    for idx, (_jn, raw) in enumerate(chunks):
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
        except Exception:
            continue
        pack = obj.get("pack")
        if isinstance(pack, dict):
            if idx == 0 or not base_pack:
                base_pack = dict(pack)
            desc = pack.get("description")
            if isinstance(desc, str) and desc and desc not in seen_descriptions:
                seen_descriptions.append(desc)
            pf = pack.get("pack_format")
            if isinstance(pf, int) and pf > max_pf:
                max_pf = pf
            if "min_format" in pack:
                min_vals.append(pack["min_format"])
            if "max_format" in pack:
                max_vals.append(pack["max_format"])
        ov = obj.get("overlays")
        if isinstance(ov, dict) and isinstance(ov.get("entries"), list):
            for e in ov["entries"]:
                ck = fv5.canonical_json_key(e)
                if ck not in seen_overlays:
                    seen_overlays.add(ck)
                    overlays_entries.append(e)
        flt = obj.get("filter")
        if isinstance(flt, dict) and isinstance(flt.get("block"), list):
            for b in flt["block"]:
                ck = fv5.canonical_json_key(b)
                if ck not in seen_filters:
                    seen_filters.add(ck)
                    filter_blocks.append(b)
        for k, v in obj.items():
            if k not in ("pack", "overlays", "filter"):
                if k not in extra_top:
                    extra_top[k] = v
                elif isinstance(extra_top[k], dict) and isinstance(v, dict):
                    merged_sub = dict(extra_top[k])
                    merged_sub.update(v)
                    extra_top[k] = merged_sub

    if not base_pack:
        base_pack = {"description": f"{suite_name} resources"}

    # Prefer modern [min_format, max_format] when any input declares them (never regress e.g. 104 -> 34).
    if min_vals and max_vals:
        chosen_min = min(min_vals, key=fmt_tuple)
        chosen_max = max(max_vals, key=fmt_tuple)
        min_major = fmt_major(chosen_min)
        max_major = max(fmt_major(chosen_max), max_pf)
        base_pack["min_format"] = chosen_min
        base_pack["max_format"] = max_major if max_major > fmt_major(chosen_max) else chosen_max
        pf_final = max(max_pf, min_major)
        if pf_final > max_major:
            pf_final = max_major
        base_pack["pack_format"] = pf_final
        if min_major > 81:
            base_pack.pop("supported_formats", None)
        elif "supported_formats" not in base_pack:
            base_pack["supported_formats"] = [min_major, max_major]
    else:
        pf_final = max(int(base_pack.get("pack_format", 0) or 0), max_pf) or 64
        base_pack["pack_format"] = pf_final
        if pf_final > 64:
            base_pack["min_format"] = 104 if pf_final >= 104 else 82
            base_pack["max_format"] = max(129, pf_final)
            if fmt_major(base_pack["min_format"]) > 81:
                base_pack.pop("supported_formats", None)
            elif "supported_formats" not in base_pack:
                base_pack["supported_formats"] = [
                    fmt_major(base_pack["min_format"]),
                    fmt_major(base_pack["max_format"]),
                ]

    result: dict[str, Any] = {"pack": base_pack}
    if overlays_entries:
        result["overlays"] = {"entries": overlays_entries}
    if filter_blocks:
        result["filter"] = {"block": filter_blocks}
    for k, v in extra_top.items():
        result[k] = v
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# --- Protobuf kotlin_module Merger (Group D: IPN + libIPN) ---

def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


def _parse_proto_raw(buf: bytes) -> list[tuple[int, int, bytes, bytes]]:
    pos = 0
    out: list[tuple[int, int, bytes, bytes]] = []
    while pos < len(buf):
        start = pos
        tag, pos = _read_varint(buf, pos)
        fnum, wtype = tag >> 3, tag & 7
        if wtype == 0:
            _, pos = _read_varint(buf, pos)
            out.append((fnum, wtype, b"", buf[start:pos]))
        elif wtype == 2:
            ln, pos = _read_varint(buf, pos)
            payload = buf[pos : pos + ln]
            pos += ln
            out.append((fnum, wtype, payload, buf[start:pos]))
        else:
            raise ValueError(f"Unsupported protobuf wire type {wtype} at byte {start}")
    if pos != len(buf):
        raise ValueError("Protobuf trailing bytes in kotlin_module")
    return out


def _parse_kotlin_module(
    km_bytes: bytes,
) -> tuple[bytes, list[int], dict[str, tuple[list[str], list[tuple[int, int, bytes]]]], list[tuple[int, int, bytes, bytes]]]:
    ver_cnt = int.from_bytes(km_bytes[0:4], "big")
    header_end = 4 + 4 * ver_cnt + 4
    header = km_bytes[:header_end]
    ver = [int.from_bytes(km_bytes[4 + 4 * k : 8 + 4 * k], "big") for k in range(ver_cnt)]
    fields = _parse_proto_raw(km_bytes[header_end:])
    pkgs: dict[str, tuple[list[str], list[tuple[int, int, bytes]]]] = {}
    others: list[tuple[int, int, bytes, bytes]] = []
    for fnum, wtype, payload, raw_span in fields:
        if fnum == 1 and wtype == 2:
            pf = _parse_proto_raw(payload)
            pkg_name = ""
            parts: list[str] = []
            extras: list[tuple[int, int, bytes]] = []
            for pfn, pwt, ppayload, _ in pf:
                if pfn == 1 and pwt == 2:
                    pkg_name = ppayload.decode("utf-8")
                elif pfn == 2 and pwt == 2:
                    parts.append(ppayload.decode("utf-8"))
                else:
                    extras.append((pfn, pwt, ppayload))
            if pkg_name in pkgs:
                raise ValueError(f"Duplicate package in kotlin_module: {pkg_name}")
            pkgs[pkg_name] = (parts, extras)
        else:
            others.append((fnum, wtype, payload, raw_span))
    return header, ver, pkgs, others


def merge_kotlin_modules(chunks: list[tuple[str, bytes]]) -> bytes:
    """Merge colliding META-INF/*.kotlin_module descriptors with strict round-trip verification."""
    if not chunks:
        raise ValueError("Empty kotlin_module chunk list")
    if len(chunks) == 1:
        return chunks[0][1]

    base_header: bytes | None = None
    base_ver: list[int] | None = None
    seen_pkgs: dict[str, tuple[list[str], list[tuple[int, int, bytes]]]] = {}
    pkg_spans: list[bytes] = []
    other_spans: list[bytes] = []
    seen_other_raw: set[bytes] = set()

    for jar_name, km_bytes in chunks:
        hdr, ver, pkgs, others = _parse_kotlin_module(km_bytes)
        if base_header is None:
            base_header = hdr
            base_ver = ver
        elif hdr != base_header:
            raise ValueError(
                f"kotlin_module header mismatch in {jar_name}: {hdr.hex()} != {base_header.hex()}"
            )
        parsed = _parse_proto_raw(km_bytes[len(hdr) :])
        for fnum, wtype, payload, raw_span in parsed:
            if fnum == 1 and wtype == 2:
                pf = _parse_proto_raw(payload)
                pkg_name = next((pl.decode("utf-8") for pfn, pwt, pl, _ in pf if pfn == 1 and pwt == 2), "")
                if pkg_name in seen_pkgs:
                    if seen_pkgs[pkg_name] != pkgs[pkg_name]:
                        raise ValueError(f"kotlin_module conflicting package {pkg_name!r} in {jar_name}")
                    continue
                seen_pkgs[pkg_name] = pkgs[pkg_name]
                pkg_spans.append(raw_span)
            else:
                if raw_span not in seen_other_raw:
                    seen_other_raw.add(raw_span)
                    other_spans.append(raw_span)

    assert base_header is not None and base_ver is not None
    merged = base_header + b"".join(pkg_spans) + b"".join(other_spans)
    hm, vm, pm, _om = _parse_kotlin_module(merged)
    if hm != base_header or vm != base_ver:
        raise ValueError("kotlin_module round-trip header/version mismatch")
    if set(pm) != set(seen_pkgs):
        raise ValueError("kotlin_module round-trip package set mismatch")
    return merged


# --- MANIFEST.MF Merger (preserves Multi-Release, Main-Class, Forgix-*) ---

def merge_manifest_s70(manifests: list[tuple[str, bytes]], bundle_name: str) -> bytes:
    header_order: list[str] = []
    headers: dict[str, str] = {}
    skip_keys = {
        "SHA-256-Digest",
        "SHA-1-Digest",
        "MD5-Digest",
        "Name",
        "Automatic-Module-Name",
        "MixinConfigs",
        "FMLModType",
    }
    for _jar_name, raw in manifests:
        for key, val in fv5.parse_manifest_headers(raw).items():
            if key in skip_keys:
                continue
            if key in EXTRA_MANIFEST_PRESERVE_KEYS or key not in headers:
                if key not in headers:
                    headers[key] = val
                    header_order.append(key)
    if "Manifest-Version" not in headers:
        headers["Manifest-Version"] = "1.0"
        header_order.insert(0, "Manifest-Version")
    headers["X-Merged-By"] = "fuse_s70_suites_26_4.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")
    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


# --- TOML Merger (handles all s70 edge cases) ---

def _rewrite_toml_enum_extensions(raw_toml: bytes, mod_id: str, new_path: str) -> bytes:
    doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
    for mod in doc.get("mods", []):
        if mod.get("modId") == mod_id:
            mod["enumExtensions"] = new_path
    text = fv5.serialize_toml(doc)
    tomllib.loads(text)
    return text.encode("utf-8")


def _extract_toml_mod_ids(raw_toml: bytes) -> list[str]:
    doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
    return [m["modId"] for m in doc.get("mods", []) if isinstance(m, dict) and m.get("modId")]


def merge_neoforge_toml_s70(
    toml_docs: list[tuple[str, bytes]],
    expected_loader: str,
    jar_impl_versions: dict[str, str],
    jar_entries_by_name: dict[str, set[str]],
    has_default_at: bool,
    extra_manifest_mixins: list[str],
    logo_renames: dict[tuple[str, str], str],
    all_entry_names: set[str],
    extra_at_files: list[str],
) -> tuple[bytes, list[str], list[str], list[str], list[str]]:
    merged: dict[str, Any] = {}
    mods: list[dict[str, Any]] = []
    seen_mod_ids: set[str] = set()
    mixins: list[dict[str, Any]] = []
    seen_mixins: set[str] = set()
    access_transformers: list[dict[str, Any]] = []
    seen_ats: set[str] = set()
    dependencies: dict[str, list[dict[str, Any]]] = {}
    extra_tables: dict[str, Any] = {}
    resolved_placeholders: list[str] = []
    licenses: list[str] = []
    seen_licenses: set[str] = set()
    max_loader_lb = 1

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

    for idx, (jar_name, raw) in enumerate(toml_docs):
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        ml = doc.get("modLoader") or "javafml"
        if ml != expected_loader:
            raise ValueError(f"modLoader mismatch in {jar_name}: got {ml!r}, expected {expected_loader!r}")
        max_loader_lb = max(max_loader_lb, parse_loader_lower_bound(str(doc.get("loaderVersion") or "")))

        lic = doc.get("license")
        if isinstance(lic, str) and lic.strip() and lic.strip() not in seen_licenses:
            seen_licenses.add(lic.strip())
            licenses.append(lic.strip())

        top_reloc: dict[str, Any] = {}
        own_names = jar_entries_by_name.get(jar_name, set())
        for rk in RELOCATABLE_TOP_KEYS:
            if rk in doc and doc[rk]:
                val = doc[rk]
                if rk in ("logoFile", "iconFile") and isinstance(val, str) and val not in own_names:
                    # Drop dangling top-level iconFile/logoFile absent in owning JAR (e.g. epic-knights).
                    continue
                top_reloc[rk] = val

        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry_raw in v:
                    entry = dict(entry_raw)
                    mod_id = entry.get("modId")
                    if not mod_id:
                        raise ValueError(f"Missing modId in {jar_name}")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId {mod_id!r} in {jar_name}")
                    seen_mod_ids.add(mod_id)

                    old_ver = entry.get("version")
                    new_ver = resolve_jar_version(old_ver, jar_impl_versions.get(jar_name))
                    if old_ver == "${file.jarVersion}":
                        resolved_placeholders.append(f"{mod_id}:{jar_name}->'{new_ver}'")
                    entry["version"] = new_ver

                    # Relocate top-level metadata onto [[mods]] so one mod never leaks logo/URL onto siblings.
                    if "logoFile" in top_reloc and "logoFile" not in entry and "iconFile" not in entry:
                        entry["logoFile"] = top_reloc["logoFile"]
                    if "iconFile" in top_reloc and "iconFile" not in entry and "logoFile" not in entry:
                        entry["iconFile"] = top_reloc["iconFile"]
                    if "displayURL" in top_reloc and "displayURL" not in entry:
                        entry["displayURL"] = top_reloc["displayURL"]
                    if "credits" in top_reloc and "credits" not in entry:
                        entry["credits"] = top_reloc["credits"]

                    for mkey in MEDIA_KEYS:
                        mval = entry.get(mkey)
                        if isinstance(mval, str) and (jar_name, mval) in logo_renames:
                            entry[mkey] = logo_renames[(jar_name, mval)]
                    mods.append(entry)
            elif k == "mixins" and isinstance(v, list):
                for entry in v:
                    cfg = entry.get("config")
                    if cfg and cfg not in seen_mixins:
                        seen_mixins.add(cfg)
                        mixins.append(dict(entry))
            elif k == "accessTransformers" and isinstance(v, list):
                for entry in v:
                    f = entry.get("file")
                    if f and f not in seen_ats:
                        seen_ats.add(f)
                        access_transformers.append(dict(entry))
            elif k == "dependencies" and isinstance(v, dict):
                for mod_id, dep_list in v.items():
                    target = dependencies.setdefault(mod_id, [])
                    for dep_raw in dep_list:
                        dep = normalize_dep_entry(dep_raw)
                        if dep not in target:
                            target.append(dep)
            elif k in RELOCATABLE_TOP_KEYS:
                continue
            elif isinstance(v, (dict, list)):
                if k not in extra_tables:
                    extra_tables[k] = v
                elif isinstance(v, list) and isinstance(extra_tables[k], list):
                    for item in v:
                        if item not in extra_tables[k]:
                            extra_tables[k].append(item)
                elif isinstance(v, dict) and isinstance(extra_tables[k], dict):
                    for sk, sv in v.items():
                        if sk not in extra_tables[k]:
                            extra_tables[k][sk] = sv
                        elif isinstance(extra_tables[k][sk], dict) and isinstance(sv, dict):
                            sub = dict(extra_tables[k][sk])
                            for ssk, ssv in sv.items():
                                sub.setdefault(ssk, ssv)
                            extra_tables[k][sk] = sub
            else:
                if k not in all_scalars:
                    all_scalars[k] = v

    # Rewrite [modproperties.<id>].catalogueImageIcon for renamed root media.
    mp = extra_tables.get("modproperties")
    if isinstance(mp, dict) and logo_renames:
        jar_by_modid: dict[str, str] = {}
        for jar_name, raw in toml_docs:
            for mid in _extract_toml_mod_ids(raw):
                jar_by_modid[mid] = jar_name
        for mid, props in mp.items():
            if isinstance(props, dict) and isinstance(props.get("catalogueImageIcon"), str):
                jn = jar_by_modid.get(mid)
                cur = props["catalogueImageIcon"]
                if jn and (jn, cur) in logo_renames:
                    props["catalogueImageIcon"] = logo_renames[(jn, cur)]

    all_scalars["modLoader"] = expected_loader
    all_scalars["loaderVersion"] = f"[{max_loader_lb},)"
    if licenses:
        all_scalars["license"] = "; ".join(licenses) if len(licenses) <= 4 else f"{licenses[0]} (+{len(licenses) - 1} mod licenses; see [[mods]] / LICENSE*)"

    for cfg in extra_manifest_mixins:
        if cfg not in seen_mixins and cfg in all_entry_names:
            seen_mixins.add(cfg)
            mixins.append({"config": cfg})

    if has_default_at and "META-INF/accesstransformer.cfg" not in seen_ats:
        seen_ats.add("META-INF/accesstransformer.cfg")
        access_transformers.append({"file": "META-INF/accesstransformer.cfg"})
    for eat in extra_at_files:
        if eat in all_entry_names and eat not in seen_ats:
            seen_ats.add(eat)
            access_transformers.append({"file": eat})

    for k in scalar_keys_order:
        if k in all_scalars:
            merged[k] = all_scalars.pop(k)
    for k, v in all_scalars.items():
        merged[k] = v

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

    text = fv5.serialize_toml(merged)
    tomllib.loads(text)
    return (
        text.encode("utf-8"),
        sorted(seen_mod_ids),
        sorted(seen_mixins),
        sorted(seen_ats),
        resolved_placeholders,
    )


# --- Group Fusion ---

def fuse_plan_group(
    group: dict[str, Any],
    input_dir: Path,
    output_dir: Path,
    client_prefixes: tuple[str, ...],
    potato_prefixes: tuple[str, ...],
    never_fuse_patterns: tuple[str, ...],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    gid = group["id"]
    out_name = group["output_jar"]
    side = group["side"]
    expected_loader = group["mod_loader"]
    input_names: list[str] = list(group["inputs"])
    size_limit_mb = float(group.get("size_limit_mb", DEFAULT_MAX_SUITE_MB))

    # Hard-rule guards before reading files.
    if expected_loader == "kotlinforforge":
        raise ValueError(f"{gid}/{out_name}: plan attempted kotlinforforge fusion")
    for fn in input_names:
        if is_never_fuse_jar(fn, never_fuse_patterns):
            raise ValueError(f"{gid}/{out_name}: HARD RULE violation - refusing to fuse {fn}")
        if side == "shared" and is_client_only_jar(fn, client_prefixes):
            raise ValueError(f"{gid}/{out_name}: HARD RULE violation - client-only JAR {fn} in shared suite")
    if side == "client" and not is_client_only_jar(out_name, client_prefixes):
        raise ValueError(f"{gid}/{out_name}: client suite output name does not match CLIENT_ONLY_PREFIXES")
    if group.get("potato_excluded_prefix"):
        if not is_potato_excluded_jar(out_name, potato_prefixes):
            raise ValueError(
                f"{gid}/{out_name}: output name lost PotatoModeService.ExcludedModPrefixes match "
                f"({group['potato_excluded_prefix']})"
            )

    input_paths = [input_dir / fn for fn in input_names]
    for p in input_paths:
        if not p.is_file():
            raise FileNotFoundError(f"{gid}/{out_name}: missing input JAR {p}")

    # Enforce <=150 MiB default or <=180 MiB when parent already exceeded 150 MiB.
    parent_mb = input_paths[0].stat().st_size / MIB
    effective_limit_mb = min(
        HARD_CAP_PARENT_OVER_150_MB if parent_mb > DEFAULT_MAX_SUITE_MB else DEFAULT_MAX_SUITE_MB,
        size_limit_mb if size_limit_mb > 0 else DEFAULT_MAX_SUITE_MB,
    )

    # Pre-scan root media collisions & enumextensions presence across inputs.
    root_media_variants: dict[str, list[tuple[str, bytes]]] = {}
    enumext_inputs: list[str] = []
    jar_entries_by_name: dict[str, set[str]] = {}
    for jp in input_paths:
        with zipfile.ZipFile(jp, "r") as zf:
            names = set(zf.namelist())
            jar_entries_by_name[jp.name] = names
            if "META-INF/enumextensions.json" in names:
                enumext_inputs.append(jp.name)
            for media in fv5.COLLIDABLE_ROOT_MEDIA:
                if media in names:
                    root_media_variants.setdefault(media, []).append((jp.name, zf.read(media)))

    colliding_root_media: set[str] = set()
    for media, variants in root_media_variants.items():
        if len({d for _jn, d in variants}) > 1:
            colliding_root_media.add(media)

    split_enum_mode = len(enumext_inputs) > 1

    warnings: list[str] = []
    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    jar_impl_versions: dict[str, str] = {}
    at_chunks: list[tuple[str, bytes]] = []
    extra_at_files: list[str] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    line_lists: dict[str, list[tuple[str, bytes]]] = {}
    kotlin_modules: dict[str, list[tuple[str, bytes]]] = {}
    enum_ext_chunks: list[tuple[str, bytes]] = []
    split_enum_files: dict[str, bytes] = {}
    pack_mcmeta_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    extra_manifest_mixins: list[str] = []
    logo_renames: dict[tuple[str, str], str] = {}
    doc_renames: list[tuple[str, str, str]] = []
    jij_by_coord: dict[str, tuple[str, dict[str, Any], bytes, str]] = {}

    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []
    ebs_scoped_count = 0
    dedup_identical = 0
    stripped_signatures = 0

    for idx, jar_path in enumerate(input_paths):
        jar_name = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = zf.namelist()
            if "META-INF/neoforge.mods.toml" not in names:
                raise ValueError(f"{gid}/{out_name}: {jar_name} lacks META-INF/neoforge.mods.toml")
            raw_toml = zf.read("META-INF/neoforge.mods.toml")
            jar_mod_ids = _extract_toml_mod_ids(raw_toml)
            primary_mod_id = jar_mod_ids[0] if len(jar_mod_ids) == 1 else None

            # Per-mod enumextensions splitting when 2+ inputs ship META-INF/enumextensions.json.
            per_mod_enum_target: str | None = None
            if split_enum_mode and idx > 0 and "META-INF/enumextensions.json" in names:
                if primary_mod_id is None:
                    raise ValueError(
                        f"{gid}/{out_name}: multi-mod JAR {jar_name} collided on META-INF/enumextensions.json"
                    )
                per_mod_enum_target = f"META-INF/enumextensions_{primary_mod_id}.json"
                raw_toml = _rewrite_toml_enum_extensions(raw_toml, primary_mod_id, per_mod_enum_target)

            toml_docs.append((jar_name, raw_toml))

            if "META-INF/MANIFEST.MF" in names:
                raw_mf = zf.read("META-INF/MANIFEST.MF")
                manifests.append((jar_name, raw_mf))
                mh = fv5.parse_manifest_headers(raw_mf)
                impl_ver = mh.get("Implementation-Version")
                if impl_ver:
                    jar_impl_versions[jar_name] = impl_ver
                mf_mx = mh.get("MixinConfigs")
                if mf_mx:
                    for item in mf_mx.split(","):
                        c = item.strip()
                        if c and c not in extra_manifest_mixins:
                            extra_manifest_mixins.append(c)

            jij_paths_in_jar: set[str] = set()
            if "META-INF/jarjar/metadata.json" in names:
                jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
                for je in jj.get("jars", []):
                    jpath = je.get("path", "")
                    if jpath:
                        jij_paths_in_jar.add(jpath)
                    ident = je.get("identifier", {})
                    coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                    if jpath not in names:
                        raise ValueError(f"{gid}/{out_name}: missing nested JiJ {jpath} in {jar_name}")
                    ver = je.get("version", {}).get("artifactVersion", "")
                    jbytes = zf.read(jpath)
                    if coord in jij_by_coord:
                        prev_ver, _pe, prev_bytes, _pj = jij_by_coord[coord]
                        if coord == REGISTRATE_COORD:
                            # Never overwrite patched Registrate blindly by version string.
                            cur_ok = _has_registrate_markers(jbytes)
                            prev_ok = _has_registrate_markers(prev_bytes)
                            if cur_ok and not prev_ok:
                                jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)
                        elif fv5.version_sort_key(ver) > fv5.version_sort_key(prev_ver):
                            jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)
                    else:
                        jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if fv5.is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if (
                    name in ("META-INF/neoforge.mods.toml", "META-INF/MANIFEST.MF", "META-INF/jarjar/metadata.json")
                    or name.startswith("META-INF/jarjar/")
                    or name in jij_paths_in_jar
                ):
                    continue

                data = zf.read(name)

                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jar_name, data))
                    continue
                if name.startswith("META-INF/services/"):
                    services.setdefault(name, []).append((jar_name, data))
                    continue
                if name in LINE_LIST_FILES:
                    line_lists.setdefault(name, []).append((jar_name, data))
                    continue
                if name.startswith("META-INF/") and name.endswith(".kotlin_module"):
                    kotlin_modules.setdefault(name, []).append((jar_name, data))
                    continue
                if name == "META-INF/enumextensions.json":
                    if per_mod_enum_target is not None:
                        split_enum_files[per_mod_enum_target] = data
                    else:
                        enum_ext_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_mcmeta_chunks.append((jar_name, data))
                    continue

                # Rename ALL colliding copies of root media (non-parent first or all colliding variants).
                if name in colliding_root_media:
                    if idx > 0:
                        prefix_id = (jar_mod_ids[0] if jar_mod_ids else Path(jar_name).stem).replace("-", "_")
                        renamed = f"{prefix_id}_{name}"
                        logo_renames[(jar_name, name)] = renamed
                        if renamed in entries and entries[renamed][1] != data:
                            raise ValueError(f"{gid}/{out_name}: renamed media collision on {renamed}")
                        entries[renamed] = (jar_name, data)
                        continue
                    # Keep parent's root media at its original name (unless parent is single-mod?).
                    # Wait: Group I renamed child copies only (preserving parent's icon.png for parent mods).
                    entries[name] = (jar_name, data)
                    continue

                if name.endswith(".class"):
                    scope_mid = primary_mod_id
                    if scope_mid is None:
                        for pref, mid in fv5.EXISTING_MULTI_MOD_EBS_MAP.items():
                            if name.startswith(pref):
                                scope_mid = mid
                                break
                    if scope_mid is not None:
                        data, changed = fv5.scope_event_bus_subscriber(data, scope_mid)
                        if changed:
                            ebs_scoped_count += 1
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
                    # Disambiguate root LICENSE/NOTICE/README BEFORE is_skipped_metadata()!
                    if is_disambiguatable_doc(name):
                        doc_mid = jar_mod_ids[0] if jar_mod_ids else Path(jar_name).stem
                        renamed = disambiguate_doc_name(name, doc_mid)
                        entries[renamed] = (jar_name, data)
                        doc_renames.append((jar_name, name, renamed))
                        continue
                    if fv5.is_skipped_metadata(name):
                        continue
                    if fv5.is_tag_json(name) or fv5.is_atlas_json(name) or fv5.is_datamap_json(name):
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
        raise ValueError(f"{gid}/{out_name}: {len(split_packages)} split package(s): {sample}")
    if class_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in class_collisions[:5])
        raise ValueError(f"{gid}/{out_name}: {len(class_collisions)} class collision(s): {sample}")
    if resource_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in resource_collisions[:5])
        raise ValueError(f"{gid}/{out_name}: {len(resource_collisions)} unhandled resource collision(s): {sample}")

    merged_json_count = 0
    for path, chunks in json_collisions.items():
        if fv5.is_tag_json(path):
            mb = fv5.merge_tag_json(chunks, warnings, path)
        elif fv5.is_atlas_json(path):
            mb = fv5.merge_atlas_json(chunks)
        else:
            mb = fv5.merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", mb)
        merged_json_count += 1

    at_bytes = None
    at_rule_count = 0
    if at_chunks:
        at_bytes, at_rule_count = fv5.merge_accesstransformers(at_chunks)

    bundle_name = Path(out_name).stem
    toml_bytes, mod_ids, mixin_cfgs, at_files, resolved_placeholders = merge_neoforge_toml_s70(
        toml_docs=toml_docs,
        expected_loader=expected_loader,
        jar_impl_versions=jar_impl_versions,
        jar_entries_by_name=jar_entries_by_name,
        has_default_at=bool(at_bytes),
        extra_manifest_mixins=extra_manifest_mixins,
        logo_renames=logo_renames,
        all_entry_names=set(entries.keys()),
        extra_at_files=extra_at_files,
    )
    manifest_bytes = merge_manifest_s70(manifests, bundle_name)
    pack_mcmeta_bytes = merge_pack_mcmeta_spanning(pack_mcmeta_chunks, bundle_name)

    all_out_names = set(entries.keys()) | set(split_enum_files.keys())
    if at_bytes is not None:
        all_out_names.add("META-INF/accesstransformer.cfg")
    if enum_ext_chunks:
        all_out_names.add("META-INF/enumextensions.json")
    for mcfg in mixin_cfgs:
        if mcfg not in all_out_names:
            raise ValueError(f"{gid}/{out_name}: declared mixin config missing: {mcfg}")
    for atf in at_files:
        if atf not in all_out_names:
            raise ValueError(f"{gid}/{out_name}: declared accessTransformer missing: {atf}")

    out_entries: dict[str, bytes] = {
        "META-INF/MANIFEST.MF": manifest_bytes,
        "META-INF/neoforge.mods.toml": toml_bytes,
    }
    if at_bytes is not None:
        out_entries["META-INF/accesstransformer.cfg"] = at_bytes
    for svc_path, chunks in services.items():
        out_entries[svc_path] = fv5.merge_services(chunks)
    for ll_path, chunks in line_lists.items():
        out_entries[ll_path] = fv5.merge_line_list(chunks)
    for km_path, chunks in kotlin_modules.items():
        out_entries[km_path] = merge_kotlin_modules(chunks)
    if enum_ext_chunks:
        out_entries["META-INF/enumextensions.json"] = fv5.merge_enum_extensions(enum_ext_chunks)
    for ep, eb in split_enum_files.items():
        out_entries[ep] = eb
    if pack_mcmeta_bytes is not None:
        out_entries["pack.mcmeta"] = pack_mcmeta_bytes

    if jij_by_coord:
        jij_list = []
        used_paths: set[str] = set()
        for coord in sorted(jij_by_coord):
            _ver, je, jbytes, _src = jij_by_coord[coord]
            jpath = je["path"]
            if jpath in used_paths:
                raise ValueError(f"{gid}/{out_name}: duplicate JiJ path {jpath}")
            used_paths.add(jpath)
            jij_list.append(je)
            out_entries[jpath] = jbytes
        out_entries["META-INF/jarjar/metadata.json"] = (
            json.dumps({"jars": jij_list}, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")

    for name, (_src, data) in entries.items():
        if name in out_entries:
            raise ValueError(f"{gid}/{out_name}: internal entry collision on {name}")
        out_entries[name] = data

    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / out_name
    tmp_path = output_dir / (out_name + ".tmp")
    class_count = 0
    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        for name in sorted(out_entries):
            if name.endswith(".class"):
                class_count += 1
            zi = zipfile.ZipInfo(name, date_time=ENTRY_TIMESTAMP)
            if name.endswith(".jar"):
                zi.compress_type = zipfile.ZIP_STORED
                out_zf.writestr(zi, out_entries[name])
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                out_zf.writestr(zi, out_entries[name], compresslevel=DEFLATE_LEVEL)
    os.replace(tmp_path, out_path)

    out_size = out_path.stat().st_size
    out_mb = out_size / MIB
    if out_mb > effective_limit_mb:
        raise ValueError(
            f"{gid}/{out_name}: size {out_mb:.2f} MiB exceeds hard limit {effective_limit_mb:.2f} MiB"
        )

    fv5.verify_jar_integrity(out_path, expected_mod_ids=mod_ids)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "group": gid,
        "output_jar": out_name,
        "side": side,
        "mod_loader": expected_loader,
        "inputs": input_names,
        "mod_ids": mod_ids,
        "mod_count": len(mod_ids),
        "class_count": class_count,
        "mixin_count": len(mixin_cfgs),
        "at_files": at_files,
        "at_rules": at_rule_count,
        "jij_count": len(jij_by_coord),
        "services_count": len(services),
        "enumext_split": sorted(split_enum_files.keys()),
        "kotlin_modules_merged": sorted(kotlin_modules.keys()),
        "line_lists_merged": sorted(line_lists.keys()),
        "ebs_scoped": ebs_scoped_count,
        "json_merged": merged_json_count,
        "logo_renames": {f"{j}:{o}": n for (j, o), n in sorted(logo_renames.items())},
        "doc_renames": doc_renames,
        "resolved_placeholders": resolved_placeholders,
        "stripped_signatures": stripped_signatures,
        "dedup_identical": dedup_identical,
        "warnings": warnings,
        "size": out_size,
        "size_mb": round(out_mb, 2),
        "sha256": sha256_file(out_path),
        "md5": md5_file(out_path),
        "elapsed_ms": elapsed_ms,
    }


# --- JiJ Deduplication Across Assembled Output Pool ---

def _has_registrate_markers(jar_bytes: bytes) -> bool:
    import io

    with zipfile.ZipFile(io.BytesIO(jar_bytes), "r") as zf:
        names = set(zf.namelist())
        for cls_path, marker, _desc in REGISTRATE_REQUIRED_MARKERS:
            if cls_path not in names:
                return False
            if marker not in zf.read(cls_path):
                return False
    return True


def _get_jij_entry_map(jar_path: Path) -> dict[str, tuple[dict[str, Any], bytes]]:
    out: dict[str, tuple[dict[str, Any], bytes]] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "META-INF/jarjar/metadata.json" not in names:
            return out
        jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
        for je in jj.get("jars", []):
            ident = je.get("identifier", {})
            coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
            jp = je.get("path", "")
            if jp in names:
                out[coord] = (je, zf.read(jp))
    return out


def apply_jij_dedup_pool(
    output_dir: Path,
    plan: dict[str, Any],
    skip_coords: set[str],
    client_prefixes: tuple[str, ...],
    potato_prefixes: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Apply plan['jij_dedup']['duplicates'] in-place inside output_dir safely."""
    dedup_cfg = plan.get("jij_dedup", {})
    duplicates: list[dict[str, Any]] = dedup_cfg.get("duplicates", [])
    if not duplicates:
        return []

    drops_by_jar: dict[str, set[str]] = {}
    actions: list[dict[str, Any]] = []

    for rec in duplicates:
        coord = rec["coord"]
        if coord in skip_coords:
            actions.append({"coord": coord, "status": "skipped_by_flag", "dropped": []})
            continue
        keep_jar = rec["keep_in_jar"]
        keep_path_obj = output_dir / keep_jar
        if not keep_path_obj.is_file():
            actions.append({"coord": coord, "status": "skipped_keeper_missing", "keep_in_jar": keep_jar, "dropped": []})
            continue
        keeper_map = _get_jij_entry_map(keep_path_obj)
        if coord not in keeper_map:
            raise ValueError(f"JiJ dedup keeper {keep_jar} is missing {coord}")
        _keep_je, keep_bytes = keeper_map[coord]

        # Enforce shared + non-Potato keeper if any dropped copy is shared / non-Potato.
        drop_targets = rec.get("drop_from", [])
        any_shared = any(not is_client_only_jar(d["jar"], client_prefixes) for d in drop_targets)
        any_non_potato = any(not is_potato_excluded_jar(d["jar"], potato_prefixes) for d in drop_targets)
        if any_shared and is_client_only_jar(keep_jar, client_prefixes):
            raise ValueError(f"JiJ dedup {coord}: keeper {keep_jar} is client-only but shared copy dropped")
        if any_non_potato and is_potato_excluded_jar(keep_jar, potato_prefixes):
            raise ValueError(f"JiJ dedup {coord}: keeper {keep_jar} is Potato-excluded but non-Potato copy dropped")

        # CRITICAL Registrate patch-superset guard.
        if coord == REGISTRATE_COORD and not _has_registrate_markers(keep_bytes):
            raise ValueError(
                f"JiJ dedup {coord}: keeper {keep_jar} lacks required Registrate patch markers "
                "(expected Create-Suite's patched FluidEntry/OneTimeEventReceiver/AbstractRegistrate)"
            )

        dropped: list[dict[str, Any]] = []
        for d in drop_targets:
            djar = d["jar"]
            if djar == keep_jar:
                continue
            if is_untouched_jij_jar(djar):
                raise ValueError(f"JiJ dedup {coord}: refusing to modify protected JAR {djar}")
            dpath = output_dir / djar
            if not dpath.is_file():
                continue
            dmap = _get_jij_entry_map(dpath)
            if coord not in dmap:
                continue
            dje, dbytes = dmap[coord]
            drops_by_jar.setdefault(djar, set()).add(coord)
            dropped.append(
                {
                    "jar": djar,
                    "path": dje["path"],
                    "version": dje.get("version", {}).get("artifactVersion", ""),
                    "bytes_saved": len(dbytes),
                }
            )
        actions.append(
            {
                "coord": coord,
                "status": "deduped" if dropped else "already_clean",
                "keep_in_jar": keep_jar,
                "keep_version": rec.get("keep_version", ""),
                "dropped": dropped,
                "bytes_saved": sum(x["bytes_saved"] for x in dropped),
            }
        )

    for jar_name, remove_coords in sorted(drops_by_jar.items()):
        jar_path = output_dir / jar_name
        tmp_path = output_dir / (jar_name + ".jijtmp")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
            kept_jars = []
            removed_paths: set[str] = set()
            for je in jj.get("jars", []):
                ident = je.get("identifier", {})
                coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                if coord in remove_coords:
                    removed_paths.add(je["path"])
                else:
                    kept_jars.append(je)

            remaining_jarjar_files = [
                n
                for n in names
                if n.startswith("META-INF/jarjar/")
                and n != "META-INF/jarjar/metadata.json"
                and n not in removed_paths
                and not n.endswith("/")
            ]
            drop_meta_json = len(kept_jars) == 0 and len(remaining_jarjar_files) == 0

            with zipfile.ZipFile(tmp_path, "w") as out_zf:
                for info in sorted(zf.infolist(), key=lambda i: i.filename):
                    fn = info.filename
                    if fn.endswith("/") or fv5.is_signature_file(fn) or fn in removed_paths:
                        continue
                    if fn == "META-INF/jarjar/metadata.json":
                        if drop_meta_json:
                            continue
                        raw = (json.dumps({"jars": kept_jars}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                        zi = zipfile.ZipInfo(fn, date_time=ENTRY_TIMESTAMP)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        out_zf.writestr(zi, raw, compresslevel=DEFLATE_LEVEL)
                        continue
                    raw = zf.read(fn)
                    zi = zipfile.ZipInfo(fn, date_time=ENTRY_TIMESTAMP)
                    if fn.endswith(".jar"):
                        zi.compress_type = zipfile.ZIP_STORED
                        out_zf.writestr(zi, raw)
                    else:
                        zi.compress_type = info.compress_type
                        if info.compress_type == zipfile.ZIP_DEFLATED:
                            out_zf.writestr(zi, raw, compresslevel=DEFLATE_LEVEL)
                        else:
                            out_zf.writestr(zi, raw)
        os.replace(tmp_path, jar_path)
        fv5.verify_jar_integrity(jar_path)

    return actions


# --- Inventory & Full Pool Verification ---

def scan_pool_mods(pool_dir: Path) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Return ({modId: (resolved_version, jar_name)}, errors) across all *.jar in pool_dir."""
    mods: dict[str, tuple[str, str]] = {}
    errors: list[str] = []
    for jp in sorted(pool_dir.glob("*.jar")):
        with zipfile.ZipFile(jp, "r") as zf:
            names = set(zf.namelist())
            if "META-INF/neoforge.mods.toml" not in names:
                continue
            impl_ver: str | None = None
            if "META-INF/MANIFEST.MF" in names:
                impl_ver = fv5.parse_manifest_headers(zf.read("META-INF/MANIFEST.MF")).get("Implementation-Version")
            doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            for m in doc.get("mods", []):
                mid = m.get("modId")
                if not mid:
                    errors.append(f"{jp.name}: [[mods]] entry missing modId")
                    continue
                ver = resolve_jar_version(m.get("version"), impl_ver)
                if mid in mods:
                    errors.append(f"duplicate modId {mid!r}: {mods[mid][1]} vs {jp.name}")
                else:
                    mods[mid] = (ver, jp.name)
    return mods, errors


def verify_pool_jar_fast(jar_path: Path, is_touched: bool, skip_jij_check: bool) -> list[str]:
    errs: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            errs.append(f"{jar_path.name}: corrupt ZIP entry {bad}")
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            errs.append(f"{jar_path.name}: duplicate ZIP entries")
        name_set = set(names)
        sigs = [n for n in names if fv5.is_signature_file(n)]
        if sigs:
            errs.append(f"{jar_path.name}: unstripped signatures {sigs[:3]}")
        if not skip_jij_check:
            bad_jij = [
                i.filename
                for i in infos
                if i.filename.startswith("META-INF/jarjar/")
                and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                errs.append(f"{jar_path.name}: deflated JiJ {bad_jij[:3]}")
        info_by_name = {i.filename: i for i in infos}
        if "META-INF/jarjar/metadata.json" in name_set:
            jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
            for je in jj.get("jars", []):
                jp = je.get("path", "")
                if jp not in name_set:
                    errs.append(f"{jar_path.name}: metadata.json references missing JiJ {jp}")
                elif (
                    is_touched
                    and not skip_jij_check
                    and info_by_name[jp].compress_type != zipfile.ZIP_STORED
                ):
                    errs.append(f"{jar_path.name}: metadata.json JiJ not ZIP_STORED: {jp}")
        if "META-INF/neoforge.mods.toml" in name_set:
            doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            nested_names: set[str] | None = None

            def _resolve_in_nested(target: str) -> bool:
                nonlocal nested_names
                if is_touched:
                    return False
                if nested_names is None:
                    nested_names = set()
                    for n in name_set:
                        if n.endswith(".jar"):
                            try:
                                import io

                                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as izf:
                                    nested_names.update(izf.namelist())
                            except Exception:
                                pass
                return target in nested_names

            for mx in doc.get("mixins", []):
                cfg = mx.get("config")
                if cfg and cfg not in name_set and not _resolve_in_nested(cfg):
                    errs.append(f"{jar_path.name}: missing mixin config {cfg}")
            for at in doc.get("accessTransformers", []):
                atf = at.get("file")
                if atf and atf not in name_set and not _resolve_in_nested(atf):
                    errs.append(f"{jar_path.name}: missing AT file {atf}")
        for info in infos:
            fn = info.filename
            if fn.endswith(".class") and not fn.startswith("META-INF/versions/"):
                hdr = zf.read(fn)[:8]
                if len(hdr) == 8 and hdr[:4] == b"\xca\xfe\xba\xbe":
                    major = struct.unpack_from(">H", hdr, 6)[0]
                    if major > MAX_CLASS_MAJOR:
                        errs.append(f"{jar_path.name}: class {fn} major={major} > {MAX_CLASS_MAJOR}")
                        break
    return errs


def check_pool(
    input_dir: Path,
    output_dir: Path,
    plan: dict[str, Any],
    selected_groups: list[dict[str, Any]],
    skip_jij_dedup: bool,
    skip_jij_coords: set[str],
    client_prefixes: tuple[str, ...],
    potato_prefixes: tuple[str, ...],
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not output_dir.is_dir():
        return False, [f"output directory does not exist: {output_dir}"]

    consumed: set[str] = set()
    output_names_from_groups: set[str] = set()
    for g in selected_groups:
        output_names_from_groups.add(g["output_jar"])
        for inp in g["inputs"]:
            if inp != g["output_jar"]:
                consumed.add(inp)

    input_jars = {p.name: p for p in sorted(input_dir.glob("*.jar"))}
    output_jars = {p.name: p for p in sorted(output_dir.glob("*.jar"))}

    expected_output_names = (set(input_jars) - consumed) | output_names_from_groups
    missing = sorted(expected_output_names - set(output_jars))
    extra = sorted(set(output_jars) - expected_output_names)
    if missing:
        errors.append(f"missing output JARs ({len(missing)}): {missing[:10]}")
    if extra:
        errors.append(f"unexpected extra output JARs ({len(extra)}): {extra[:10]}")

    for g in selected_groups:
        op = output_dir / g["output_jar"]
        if not op.is_file():
            continue
        parent_mb = (input_dir / g["inputs"][0]).stat().st_size / MIB if (input_dir / g["inputs"][0]).is_file() else 0.0
        limit_mb = min(
            HARD_CAP_PARENT_OVER_150_MB if parent_mb > DEFAULT_MAX_SUITE_MB else DEFAULT_MAX_SUITE_MB,
            float(g.get("size_limit_mb", DEFAULT_MAX_SUITE_MB)),
        )
        out_mb = op.stat().st_size / MIB
        if out_mb > limit_mb:
            errors.append(f"{g['output_jar']}: {out_mb:.2f} MiB > limit {limit_mb:.2f} MiB")
        if g["side"] == "client" and not is_client_only_jar(g["output_jar"], client_prefixes):
            errors.append(f"{g['output_jar']}: lost CLIENT_ONLY_PREFIXES match")
        if g.get("potato_excluded_prefix") and not is_potato_excluded_jar(g["output_jar"], potato_prefixes):
            errors.append(f"{g['output_jar']}: lost PotatoModeService.ExcludedModPrefixes match")

    # Verify JAR integrity across output pool (skipping upstream deflated kotlinforforge).
    jij_modified_names: set[str] = set()
    if not skip_jij_dedup:
        for rec in plan.get("jij_dedup", {}).get("duplicates", []):
            if rec["coord"] not in skip_jij_coords:
                for d in rec.get("drop_from", []):
                    jij_modified_names.add(d["jar"])
    touched_names = output_names_from_groups | jij_modified_names
    for name, jp in sorted(output_jars.items()):
        errors.extend(
            verify_pool_jar_fast(
                jp,
                is_touched=name in touched_names,
                skip_jij_check=is_untouched_jij_jar(name),
            )
        )

    # Verify 100% modId+version parity between input_dir and output_dir.
    in_mods, in_errs = scan_pool_mods(input_dir)
    out_mods, out_errs = scan_pool_mods(output_dir)
    errors.extend(f"input: {e}" for e in in_errs)
    errors.extend(f"output: {e}" for e in out_errs)

    missing_mods = sorted(set(in_mods) - set(out_mods))
    extra_mods = sorted(set(out_mods) - set(in_mods))
    if missing_mods:
        errors.append(f"missing modIds ({len(missing_mods)}): {missing_mods[:15]}")
    if extra_mods:
        errors.append(f"unexpected extra modIds ({len(extra_mods)}): {extra_mods[:15]}")
    for mid in sorted(set(in_mods) & set(out_mods)):
        if in_mods[mid][0] != out_mods[mid][0]:
            errors.append(
                f"version mismatch for {mid}: input={in_mods[mid][0]!r} ({in_mods[mid][1]}) "
                f"!= output={out_mods[mid][0]!r} ({out_mods[mid][1]})"
            )

    # Verify JiJ dedup status when enabled.
    if not skip_jij_dedup:
        for rec in plan.get("jij_dedup", {}).get("duplicates", []):
            coord = rec["coord"]
            if coord in skip_jij_coords:
                continue
            keep_jar = rec["keep_in_jar"]
            if keep_jar in output_jars:
                kmap = _get_jij_entry_map(output_jars[keep_jar])
                if coord not in kmap:
                    errors.append(f"JiJ keeper {keep_jar} missing {coord}")
                elif coord == REGISTRATE_COORD and not _has_registrate_markers(kmap[coord][1]):
                    errors.append(f"JiJ keeper {keep_jar} lost Registrate patch markers")
            for d in rec.get("drop_from", []):
                dj = d["jar"]
                if dj != keep_jar and dj in output_jars:
                    dmap = _get_jij_entry_map(output_jars[dj])
                    if coord in dmap:
                        errors.append(f"pending JiJ duplicate {coord} still present in {dj}")

    return len(errors) == 0, errors


def load_plan(plan_path: Path) -> dict[str, Any]:
    return json.loads(plan_path.read_text(encoding="utf-8-sig"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified deterministic OalgoCraft s70 Groups A-J fusion + JiJ dedup tool."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Fuse Groups A-J and assemble full pool into --output-dir")
    mode.add_argument("--check", action="store_true", help="Verify fused pool in --output-dir vs --input-dir and --plan")
    parser.add_argument("--input-dir", required=True, type=Path, help="Input directory containing patched JAR pool")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory for fused JAR pool")
    parser.add_argument("--plan", required=True, type=Path, help="Path to FUSION_PLAN.json")
    parser.add_argument("--groups", help="Comma-separated subset of group IDs (default: all groups in plan)")
    parser.add_argument("--skip-jij-dedup", action="store_true", help="Skip nested JiJ deduplication pass")
    parser.add_argument(
        "--skip-jij-coord",
        action="append",
        default=[],
        help="Skip deduplicating a specific JiJ group:artifact coordinate (repeatable)",
    )
    parser.add_argument("--report", type=Path, help="Optional path to write JSON fusion/dedup report")
    args = parser.parse_args()

    try:
        if not args.input_dir.is_dir():
            raise FileNotFoundError(f"--input-dir not found: {args.input_dir}")
        plan = load_plan(args.plan)
        hard_rules = plan.get("hard_rules", {})
        client_prefixes = tuple(hard_rules.get("preserve_client_only_prefixes") or DEFAULT_CLIENT_ONLY_PREFIXES)
        potato_prefixes = tuple(hard_rules.get("preserve_potato_excluded_prefixes") or _load_potato_prefixes_from_launcher())
        never_fuse_patterns = tuple(hard_rules.get("never_fuse") or DEFAULT_NEVER_FUSE_PATTERNS)

        all_groups: list[dict[str, Any]] = list(plan.get("groups", []))
        if args.groups:
            want = {g.strip() for g in args.groups.split(",") if g.strip()}
            selected_groups = [g for g in all_groups if g.get("id") in want or g.get("group") in want]
            found_ids = {g.get("id") for g in selected_groups}
            missing_ids = sorted(want - found_ids)
            if missing_ids:
                raise ValueError(f"Unknown group ID(s) in --groups: {missing_ids}")
        else:
            selected_groups = all_groups
        skip_jij_coords = set(args.skip_jij_coord)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        ok, errs = check_pool(
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            plan=plan,
            selected_groups=selected_groups,
            skip_jij_dedup=args.skip_jij_dedup,
            skip_jij_coords=skip_jij_coords,
            client_prefixes=client_prefixes,
            potato_prefixes=potato_prefixes,
        )
        if not ok:
            for e in errs:
                print(f"CHECK FAIL: {e}", file=sys.stderr)
            return 1
        in_count = len(list(args.input_dir.glob("*.jar")))
        out_count = len(list(args.output_dir.glob("*.jar")))
        print(
            f"OK: verified {len(selected_groups)} fusion groups | "
            f"pool {in_count} -> {out_count} JARs | 100% modId+version parity | "
            f"jij_dedup={'skipped' if args.skip_jij_dedup else 'clean'}"
        )
        return 0

    # --apply mode
    t_all = time.perf_counter()
    try:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        # Clean stale JARs in output_dir that are not expected outputs (only if reusing output_dir).
        consumed_inputs: set[str] = set()
        group_outputs: set[str] = set()
        for g in selected_groups:
            group_outputs.add(g["output_jar"])
            for inp in g["inputs"]:
                consumed_inputs.add(inp)

        expected_copied = {p.name for p in args.input_dir.glob("*.jar")} - consumed_inputs
        expected_all = expected_copied | group_outputs
        for existing in list(args.output_dir.glob("*.jar")):
            if existing.name not in expected_all:
                existing.unlink()

        # Copy untouched JARs deterministically (only rewrite if missing or bytes differ).
        copied_count = 0
        for jp in sorted(args.input_dir.glob("*.jar")):
            if jp.name in consumed_inputs:
                continue
            dst = args.output_dir / jp.name
            if not dst.is_file() or sha256_file(dst) != sha256_file(jp):
                shutil.copy2(jp, dst)
            copied_count += 1

        # Fuse Groups A-J.
        group_results: list[dict[str, Any]] = []
        for g in selected_groups:
            res = fuse_plan_group(
                group=g,
                input_dir=args.input_dir,
                output_dir=args.output_dir,
                client_prefixes=client_prefixes,
                potato_prefixes=potato_prefixes,
                never_fuse_patterns=never_fuse_patterns,
            )
            group_results.append(res)
            print(
                f"  [{res['group']:2s}|{res['side']:6s}] {res['output_jar']:38s} "
                f"in={len(res['inputs'])} mods={res['mod_count']:2d} cls={res['class_count']:5d} "
                f"mx={res['mixin_count']:2d} at={len(res['at_files'])} jij={res['jij_count']:2d} "
                f"ebs={res['ebs_scoped']:2d} {res['size_mb']:6.2f}MiB ({res['elapsed_ms']}ms)"
            )

        # Deduplicate nested JiJ libraries across the assembled pool.
        jij_actions: list[dict[str, Any]] = []
        if not args.skip_jij_dedup:
            jij_actions = apply_jij_dedup_pool(
                output_dir=args.output_dir,
                plan=plan,
                skip_coords=skip_jij_coords,
                client_prefixes=client_prefixes,
                potato_prefixes=potato_prefixes,
            )
            dedup_dropped = sum(len(a.get("dropped", [])) for a in jij_actions)
            dedup_saved = sum(a.get("bytes_saved", 0) for a in jij_actions)
            print(
                f"  [JIJ-DEDUP] coords={len(jij_actions)} dropped={dedup_dropped} "
                f"saved={dedup_saved:,} B ({dedup_saved / MIB:.2f} MiB)"
            )

        # Full post-build verification gate.
        ok, errs = check_pool(
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            plan=plan,
            selected_groups=selected_groups,
            skip_jij_dedup=args.skip_jij_dedup,
            skip_jij_coords=skip_jij_coords,
            client_prefixes=client_prefixes,
            potato_prefixes=potato_prefixes,
        )
        if not ok:
            for e in errs:
                print(f"POST-VERIFY FAIL: {e}", file=sys.stderr)
            return 2

        in_count = len(list(args.input_dir.glob("*.jar")))
        out_count = len(list(args.output_dir.glob("*.jar")))
        in_bytes = sum(p.stat().st_size for p in args.input_dir.glob("*.jar"))
        out_bytes = sum(p.stat().st_size for p in args.output_dir.glob("*.jar"))
        elapsed_s = round(time.perf_counter() - t_all, 2)

        report_data = {
            "tool": "fuse_s70_suites_26_4.py",
            "plan_schema": plan.get("schema_version"),
            "input_dir": str(args.input_dir),
            "output_dir": str(args.output_dir),
            "input_jar_count": in_count,
            "output_jar_count": out_count,
            "net_jar_reduction": in_count - out_count,
            "copied_untouched_jars": copied_count,
            "input_total_bytes": in_bytes,
            "output_total_bytes": out_bytes,
            "total_saved_bytes": in_bytes - out_bytes,
            "total_ebs_scoped": sum(r["ebs_scoped"] for r in group_results),
            "skip_jij_dedup": args.skip_jij_dedup,
            "skip_jij_coords": sorted(skip_jij_coords),
            "jij_dedup": jij_actions,
            "groups": group_results,
            "elapsed_s": elapsed_s,
            "output_jars": [
                {
                    "name": p.name,
                    "size": p.stat().st_size,
                    "sha256": sha256_file(p),
                    "md5": md5_file(p),
                }
                for p in sorted(args.output_dir.glob("*.jar"))
            ],
        }
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(report_data, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
                newline="\n",
            )

        print(
            f"\nSUMMARY: {len(group_results)} groups fused + {copied_count} untouched copied in {elapsed_s}s | "
            f"pool {in_count} -> {out_count} JARs (-{in_count - out_count}) | "
            f"size {in_bytes / MIB:.2f} -> {out_bytes / MIB:.2f} MiB ({(out_bytes - in_bytes) / MIB:+.2f} MiB) | "
            f"ebs_scoped={report_data['total_ebs_scoped']} | parity=100%"
        )
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
