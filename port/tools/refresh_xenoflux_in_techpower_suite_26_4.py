#!/usr/bin/env python3
"""Deterministic surgical refresher for XenoFlux inside TechPower-Suite-26.4.jar.

Preserves 100% of the 7 sibling mods (nuclearcraftneohaul, pneumaticcraft,
avaritia, sfm, powah, compactmachines, fluxnetworks) byte-for-byte — including
all s70/opt/armor-shielding/dh-teleport/fusion-ownership/ogg patches, all 9
ZIP_STORED JiJ libraries, META-INF/services/*, META-INF/enumextensions*.json,
META-INF/feature_flags.json, META-INF/accesstransformer.cfg, all 5 mixin
configs, kubejs.plugins.txt, and assets/minecraft/atlases/blocks.json — while
replacing XenoFlux's classes/assets/data and union-merging shared tag and
NeoForge data_map JSON files from a verified, patched xenoflux-1.0.0.jar.

Usage:
  py -3.14 port/tools/refresh_xenoflux_in_techpower_suite_26_4.py \
      --base-suite <TechPower-Suite-26.4.base.jar> \
      --new-xenoflux <patched-xenoflux-1.0.0.jar> \
      --output <TechPower-Suite-26.4.jar>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

import fuse_v5_suites_26_4 as fv5  # noqa: E402
from jar_tools import atomic_replace, is_signature_entry, verify_zip_integrity  # noqa: E402

XENOFLUX_OWNED_PREFIXES = (
    "com/triptech/xenoflux/",
    "assets/xenoflux/",
    "data/xenoflux/",
)
XENOFLUX_META_ENTRIES = frozenset({
    "META-INF/oalgo-s70-xenoflux-models.ok",
})
MAX_SUITE_BYTES = 150 * 1024 * 1024
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _is_jij_entry(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def _is_xenoflux_owned(name: str) -> bool:
    return name.startswith(XENOFLUX_OWNED_PREFIXES) or name in XENOFLUX_META_ENTRIES


def _canonical_tag_item(val: object) -> str:
    return json.dumps(val, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def _merge_shared_json(name: str, base_bytes: bytes, new_bytes: bytes) -> bytes:
    base_obj = json.loads(base_bytes.decode("utf-8"))
    new_obj = json.loads(new_bytes.decode("utf-8"))
    if not isinstance(base_obj, dict) or not isinstance(new_obj, dict):
        raise ValueError(f"Non-object shared JSON collision: {name}")

    b_vals = base_obj.get("values")
    n_vals = new_obj.get("values")

    if isinstance(b_vals, list) and isinstance(n_vals, list):
        merged = dict(base_obj)
        merged["replace"] = False
        out_list = list(b_vals)
        seen = {_canonical_tag_item(v) for v in out_list}
        for item in n_vals:
            key = _canonical_tag_item(item)
            if key not in seen:
                out_list.append(item)
                seen.add(key)
        merged["values"] = out_list
        return (json.dumps(merged, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    if isinstance(b_vals, dict) and isinstance(n_vals, dict):
        merged = dict(base_obj)
        out_map = dict(b_vals)
        for k, v in n_vals.items():
            out_map[k] = v
        merged["values"] = out_map
        return (json.dumps(merged, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    raise ValueError(f"Unsupported shared JSON schema for {name}: base_keys={sorted(base_obj)} new_keys={sorted(new_obj)}")


def _verify_new_xenoflux_patches(new_xf: Path) -> None:
    checks = (
        "patch_s70_xenoflux_quadcapture_vbw_26_4.py",
        "patch_s70_textures_standalone_26_4.py",
        "patch_s70_xenoflux_opt_26_4.py",
        "patch_xenoflux_ie_arc_furnace_additives_26_4.py",
    )
    for script in checks:
        cmd = [sys.executable, str(TOOLS_DIR / script), "--check", str(new_xf)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(
                f"Pre-check failed: {script} returned {res.returncode}\n"
                f"stdout: {res.stdout.strip()}\nstderr: {res.stderr.strip()}"
            )


def _verify_output(base_suite: Path, out_suite: Path, merged_json_names: set[str], added_json_names: set[str]) -> dict[str, int]:
    verify_zip_integrity(out_suite)
    size = out_suite.stat().st_size
    if size > MAX_SUITE_BYTES:
        raise RuntimeError(f"Refreshed suite exceeds 150 MiB limit: {size:,} B")

    with zipfile.ZipFile(base_suite, "r") as zbase, zipfile.ZipFile(out_suite, "r") as zout:
        out_names = zout.namelist()
        if len(out_names) != len(set(out_names)):
            raise RuntimeError("Duplicate ZIP entries detected in refreshed suite")

        out_map = {info.filename: info for info in zout.infolist()}
        preserved_checked = 0
        jij_count = 0
        for info in zbase.infolist():
            fn = info.filename
            if info.is_dir() or is_signature_entry(fn):
                continue
            if _is_xenoflux_owned(fn) or fn in merged_json_names:
                continue
            if fn not in out_map:
                raise RuntimeError(f"Missing preserved sibling entry in output: {fn}")
            if zbase.read(fn) != zout.read(fn):
                raise RuntimeError(f"Sibling entry drifted from base suite: {fn}")
            if _is_jij_entry(fn):
                if out_map[fn].compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"JiJ entry is not ZIP_STORED: {fn}")
                jij_count += 1
            preserved_checked += 1

        for fn in sorted(merged_json_names | added_json_names):
            json.loads(zout.read(fn).decode("utf-8"))

        toml_data = tomllib.loads(zout.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        mods = {m["modId"]: m.get("version") for m in toml_data.get("mods", [])}
        if mods.get("xenoflux") != "1.0.0":
            raise RuntimeError(f"Unexpected xenoflux mod entry in neoforge.mods.toml: {mods}")

        xf_classes = sum(1 for n in out_names if n.startswith("com/triptech/xenoflux/") and n.endswith(".class"))

    return {
        "size": size,
        "entries": len(out_names),
        "preserved_sibling_files": preserved_checked,
        "jij_stored": jij_count,
        "merged_jsons": len(merged_json_names),
        "added_jsons": len(added_json_names),
        "xenoflux_classes": xf_classes,
    }


def refresh_suite(base_suite: Path, new_xf: Path, output: Path, *, skip_precheck: bool = False) -> dict[str, int]:
    if not skip_precheck:
        _verify_new_xenoflux_patches(new_xf)

    entries: dict[str, tuple[bytes, int]] = {}
    merged_jsons: set[str] = set()
    added_jsons: set[str] = set()
    scoped_ebs_count = 0

    with zipfile.ZipFile(base_suite, "r") as zbase:
        base_toml = tomllib.loads(zbase.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        base_mods = {m["modId"]: m.get("version") for m in base_toml.get("mods", [])}
        if base_mods.get("xenoflux") != "1.0.0":
            raise RuntimeError(f"Base suite does not contain xenoflux 1.0.0: {base_mods}")

        for info in zbase.infolist():
            fn = info.filename
            if info.is_dir() or is_signature_entry(fn):
                continue
            if _is_xenoflux_owned(fn):
                continue
            ctype = zipfile.ZIP_STORED if (_is_jij_entry(fn) or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            entries[fn] = (zbase.read(fn), ctype)

    with zipfile.ZipFile(new_xf, "r") as znew:
        for info in znew.infolist():
            fn = info.filename
            if info.is_dir() or is_signature_entry(fn):
                continue
            if fn.startswith("META-INF/") and fn not in XENOFLUX_META_ENTRIES:
                continue

            raw = znew.read(fn)
            if _is_xenoflux_owned(fn):
                if fn.endswith(".class"):
                    raw, changed = fv5.scope_event_bus_subscriber(raw, "xenoflux")
                    if changed:
                        scoped_ebs_count += 1
                ctype = zipfile.ZIP_STORED if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                entries[fn] = (raw, ctype)
            else:
                if not fn.endswith(".json"):
                    raise RuntimeError(f"Unexpected non-JSON shared entry in new xenoflux JAR: {fn}")
                if fn in entries:
                    merged_bytes = _merge_shared_json(fn, entries[fn][0], raw)
                    entries[fn] = (merged_bytes, zipfile.ZIP_DEFLATED)
                    merged_jsons.add(fn)
                else:
                    json.loads(raw.decode("utf-8"))
                    entries[fn] = (raw, zipfile.ZIP_DEFLATED)
                    added_jsons.add(fn)

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".oalgo.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for fn in sorted(entries):
                data, ctype = entries[fn]
                zi = zipfile.ZipInfo(fn, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_STORED if _is_jij_entry(fn) else ctype
                zout.writestr(zi, data)
        stats = _verify_output(base_suite, tmp, merged_jsons, added_jsons)
        atomic_replace(tmp, output)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)

    stats["scoped_ebs"] = scoped_ebs_count
    stats["md5"] = hashlib.md5(output.read_bytes()).hexdigest()
    stats["sha256"] = hashlib.sha256(output.read_bytes()).hexdigest()
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Surgically refresh XenoFlux inside TechPower-Suite-26.4.jar")
    ap.add_argument("--base-suite", type=Path, required=True, help="Existing verified TechPower-Suite-26.4.jar")
    ap.add_argument("--new-xenoflux", type=Path, required=True, help="Patched xenoflux-1.0.0.jar")
    ap.add_argument("--output", type=Path, required=True, help="Output path for refreshed TechPower-Suite-26.4.jar")
    ap.add_argument("--skip-precheck", action="store_true", help="Skip running the 3 xenoflux --check scripts")
    args = ap.parse_args(argv)

    stats = refresh_suite(args.base_suite, args.new_xenoflux, args.output, skip_precheck=args.skip_precheck)
    print("REFRESH_OK:", json.dumps(stats, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
