#!/usr/bin/env python3
"""Wave-2 OPT-13 Mixin JAVA_25 compatibilityLevel & metadata hygiene patcher.

Bumps all 68 remaining declared non-JAVA_25 Mixin JSON configurations (65 outer
+ 3 nested Jar-in-Jar) across 15 MC 26.4 / Java 25 mod JARs to
`"compatibilityLevel": "JAVA_25"`, eliminating every remaining
`Class version 69/65 required is higher than supported` Mixin debug.log entry
pack-wide while keeping all bytecode `.class` entries 100% bit-exact untouched.

Usage:
  python port/tools/patch_w2_opt13_mixin_java25_26_4.py --check <mods_dir_or_jar>
  python port/tools/patch_w2_opt13_mixin_java25_26_4.py --apply <mods_dir_or_jar>

Invariants:
  - Pure stdlib Python (zero `.class` modifications; 100% bytecode preservation)
  - Strict `--check` (read-only, exit 0 iff all targeted configs are valid
    UTF-8 no-BOM JSON with `compatibilityLevel == "JAVA_25"`, zero stale JAR
    signatures, and `ZIP_STORED` on all `META-INF/jarjar/*.jar`)
  - Strictly idempotent `--apply` (skips already-compliant JARs; deterministic
    atomic rewrite via temp file)
  - Preserves `ZIP_STORED` on all `META-INF/jarjar/*.jar` entries (including
    updated nested JiJs) and strips any stale `.SF/.RSA/.DSA/.EC` signatures
  - Intentionally leaves upstream 0-mixin bootstrap configs untouched
    (`mixinextras.init.mixins.json`, `mixinsquared.forge.init.mixins.json`)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Dict, Tuple

TARGET_LEVEL = "JAVA_25"
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")

# Exact post-Wave-1 map of the 15 JARs containing all 68 remaining declared
# non-JAVA_25 Mixin configurations (65 top-level + 3 nested JiJ).
TARGETS: Dict[str, Dict[str, object]] = {
    "Almanac-Suite-26.4.jar": {
        "outer": (),
        "nested": {
            "META-INF/jarjar/DungeonConfig-26.4-neoforge-1.26.12.1.jar": (
                "dungeonconfig.mixins.json",
            ),
        },
    },
    "Balm-Suite-26.4.jar": {
        "outer": (
            "balm.api.mixins.json",
            "balm.mixins.json",
            "balm.neoforge.mixins.json",
            "cookingforblockheads.mixins.json",
            "cookingforblockheads.neoforge.mixins.json",
            "craftingtweaks.mixins.json",
            "craftingtweaks.neoforge.mixins.json",
            "defaultoptions.mixins.json",
            "defaultoptions.neoforge.mixins.json",
            "farmingforblockheads.mixins.json",
            "farmingforblockheads.neoforge.mixins.json",
            "inventoryessentials.mixins.json",
            "inventoryessentials.neoforge.mixins.json",
            "waystones.mixins.json",
            "waystones.neoforge.mixins.json",
        ),
        "nested": {
            "META-INF/jarjar/kuma-api-neoforge-26.4.0.3.jar": (
                "kuma_api.mixins.json",
                "kuma_api.neoforge.mixins.json",
            ),
        },
    },
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar": {
        "outer": (
            "DistantHorizons.neoforge.mixins.json",
        ),
        "nested": {},
    },
    "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar": {
        "outer": (
            "seedrenderer.dh.mixins.json",
        ),
        "nested": {},
    },
    "Fzzy-Effects-Suite-26.4.jar": {
        "outer": (
            "subtle_effects.mixins.json",
            "subtle_effects.neoforge.mixins.json",
        ),
        "nested": {},
    },
    "GeckoLib-Suite-26.4.jar": {
        "outer": (
            "geckolib.mixins.json",
            "smartbrainlib.mixins.json",
        ),
        "nested": {},
    },
    "GlitchCore-Suite-26.4.jar": {
        "outer": (
            "biomesoplenty.mixins.json",
            "biomesoplenty.neoforge.mixins.json",
            "glitchcore.mixins.json",
            "glitchcore.neoforge.mixins.json",
            "sereneseasons.mixins.json",
            "sereneseasons.neoforge.mixins.json",
            "terrablender.mixins.json",
            "terrablender.neoforge.mixins.json",
        ),
        "nested": {},
    },
    "Iceberg-Suite-26.4.jar": {
        "outer": (
            "highlighter.mixins.json",
            "highlighter.neoforge.mixins.json",
            "iceberg.mixins.json",
            "iceberg.neoforge.mixins.json",
            "itemborders.mixins.json",
            "itemborders.neoforge.mixins.json",
            "legendarytooltips.mixins.json",
            "legendarytooltips.neoforge.mixins.json",
            "prism.mixins.json",
        ),
        "nested": {},
    },
    "KotlinAddons-Suite-26.4.jar": {
        "outer": (
            "hapi.forge.mixins.json",
            "primity.mixins.json",
        ),
        "nested": {},
    },
    "PerfUtils-Suite-26.4.jar": {
        "outer": (
            "alternate-current.mixins.json",
            "chunky.mixins.json",
            "ksyxis.mixins.json",
            "lmft-common.mixins.json",
        ),
        "nested": {},
    },
    "SharedLibs-Suite-26.4.jar": {
        "outer": (
            "forgeendertech.mixins.json",
            "forgeendertech.neoforge.mixins.json",
            "yacl.mixins.json",
        ),
        "nested": {},
    },
    "SuperMartijn642-Suite-26.4.jar": {
        "outer": (
            "chunkloaders.mixins.json",
            "connectedglass.mixins.json",
            "durabilitytooltip.mixins.json",
            "fusion.mixins.json",
            "itemcollectors.mixins.json",
            "rechiseled.mixins.json",
            "simplemagnets.mixins.json",
            "supermartijn642corelib.mixins.json",
            "trashcans.mixins.json",
        ),
        "nested": {},
    },
    "better_lib-neoforge-26.4-2.1.3.jar": {
        "outer": (
            "better_lib.mixins.json",
            "better_lib.neoforge.mixins.json",
        ),
        "nested": {},
    },
    "ferritecore-9.0.0-neoforge.jar": {
        "outer": (
            "ferritecore.accessors.mixin.json",
            "ferritecore.blockstatecache.mixin.json",
            "ferritecore.datacomponents.mixin.json",
            "ferritecore.fastmap.mixin.json",
            "ferritecore.oalgo.mixin.json",
            "ferritecore.threaddetec.mixin.json",
        ),
        "nested": {},
    },
    "servercore-neoforge-1.6.0+26.4.jar": {
        "outer": (
            "servercore.common.mixins.json",
        ),
        "nested": {},
    },
}


def _no_dup_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON key: {k!r}")
        out[k] = v
    return out


def _is_sig_entry(name: str) -> bool:
    low = name.lower()
    return low.startswith("meta-inf/") and low.endswith(SIG_SUFFIXES)


def _is_jij_entry(name: str) -> bool:
    low = name.lower()
    return low.startswith("meta-inf/jarjar/") and low.endswith(".jar")


def _clone_zipinfo(src: zipfile.ZipInfo, compress_type: int) -> zipfile.ZipInfo:
    dst = zipfile.ZipInfo(src.filename, date_time=src.date_time)
    dst.compress_type = compress_type
    dst.external_attr = src.external_attr
    dst.create_system = src.create_system
    return dst


def _check_json_bytes(raw: bytes, label: str) -> Tuple[bool, str]:
    if raw.startswith(b"\xef\xbb\xbf"):
        return False, f"{label}: has UTF-8 BOM"
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dup_pairs)
    except Exception as exc:
        return False, f"{label}: invalid JSON ({exc})"
    if not isinstance(obj, dict):
        return False, f"{label}: JSON root is not an object"
    compat = obj.get("compatibilityLevel")
    if compat != TARGET_LEVEL:
        return False, f"{label}: compatibilityLevel={compat!r} != {TARGET_LEVEL!r}"
    return True, "ok"


def _bump_json_bytes(raw: bytes, label: str) -> bytes:
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dup_pairs)
    if not isinstance(obj, dict):
        raise ValueError(f"{label}: JSON root is not an object")

    if "compatibilityLevel" in obj:
        updated = {
            k: (TARGET_LEVEL if k == "compatibilityLevel" else v)
            for k, v in obj.items()
        }
    else:
        updated = {}
        inserted = False
        for k, v in obj.items():
            updated[k] = v
            if k == "package" and not inserted:
                updated["compatibilityLevel"] = TARGET_LEVEL
                inserted = True
        if not inserted:
            updated = {"compatibilityLevel": TARGET_LEVEL, **updated}

    # Verify strict semantic invariance of every key other than compatibilityLevel.
    for k, v in obj.items():
        if k != "compatibilityLevel":
            if updated.get(k) != v:
                raise AssertionError(f"{label}: key {k!r} drifted during JSON rewrite")
    if updated.get("compatibilityLevel") != TARGET_LEVEL:
        raise AssertionError(f"{label}: failed to set compatibilityLevel")

    out = (json.dumps(updated, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    ok, reason = _check_json_bytes(out, label)
    if not ok:
        raise AssertionError(reason)
    return out


def _check_nested_jar_bytes(raw_jar: bytes, cfgs: Tuple[str, ...], label: str) -> Tuple[bool, list[str]]:
    issues: list[str] = []
    with zipfile.ZipFile(io.BytesIO(raw_jar), "r") as nzf:
        names = nzf.namelist()
        if len(names) != len(set(names)):
            issues.append(f"{label}: duplicate ZIP entries")
        sigs = [n for n in names if _is_sig_entry(n)]
        if sigs:
            issues.append(f"{label}: stale signatures {sigs}")
        name_set = set(names)
        for cfg in cfgs:
            if cfg not in name_set:
                issues.append(f"{label} :: {cfg}: missing")
                continue
            ok, reason = _check_json_bytes(nzf.read(cfg), f"{label} :: {cfg}")
            if not ok:
                issues.append(reason)
    return (len(issues) == 0), issues


def _patch_nested_jar_bytes(raw_jar: bytes, cfgs: Tuple[str, ...], label: str) -> bytes:
    cfg_set = set(cfgs)
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_jar), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        seen = set()
        for info in zin.infolist():
            fn = info.filename
            if _is_sig_entry(fn):
                continue
            if fn in seen:
                raise ValueError(f"{label}: duplicate ZIP entry {fn!r}")
            seen.add(fn)
            data = zin.read(fn)
            if fn in cfg_set:
                data = _bump_json_bytes(data, f"{label} :: {fn}")
            compress = zipfile.ZIP_STORED if _is_jij_entry(fn) else info.compress_type
            zout.writestr(_clone_zipinfo(info, compress), data)
    out_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise AssertionError(f"{label}: corrupt nested entry {bad!r}")
    ok, issues = _check_nested_jar_bytes(out_bytes, cfgs, label)
    if not ok:
        raise AssertionError(f"{label}: post-patch verify failed: {issues}")
    return out_bytes


def check_jar(jar_path: Path) -> Tuple[bool, list[str]]:
    spec = TARGETS.get(jar_path.name)
    if spec is None:
        return False, [f"{jar_path.name}: not in TARGETS"]
    if not jar_path.is_file():
        return False, [f"{jar_path.name}: file not found"]

    outer_cfgs: Tuple[str, ...] = spec["outer"]  # type: ignore[assignment]
    nested_map: Dict[str, Tuple[str, ...]] = spec["nested"]  # type: ignore[assignment]
    issues: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            issues.append(f"{jar_path.name}: duplicate ZIP entries")
        sigs = [n for n in names if _is_sig_entry(n)]
        if sigs:
            issues.append(f"{jar_path.name}: stale signatures {sigs}")
        name_set = set(names)

        for info in zf.infolist():
            if _is_jij_entry(info.filename) and info.compress_type != zipfile.ZIP_STORED:
                issues.append(f"{jar_path.name}: JiJ {info.filename} is not ZIP_STORED")

        for cfg in outer_cfgs:
            if cfg not in name_set:
                issues.append(f"{jar_path.name} :: {cfg}: missing")
                continue
            ok, reason = _check_json_bytes(zf.read(cfg), f"{jar_path.name} :: {cfg}")
            if not ok:
                issues.append(reason)

        for jij_path, jij_cfgs in nested_map.items():
            if jij_path not in name_set:
                issues.append(f"{jar_path.name} :: {jij_path}: missing nested JiJ")
                continue
            ok, sub_issues = _check_nested_jar_bytes(
                zf.read(jij_path), jij_cfgs, f"{jar_path.name} :: {jij_path}"
            )
            if not ok:
                issues.extend(sub_issues)

    return (len(issues) == 0), issues


def apply_jar(jar_path: Path) -> bool:
    ok, _ = check_jar(jar_path)
    if ok:
        return False  # Strictly idempotent no-op

    spec = TARGETS[jar_path.name]
    outer_set = set(spec["outer"])  # type: ignore[arg-type]
    nested_map: Dict[str, Tuple[str, ...]] = spec["nested"]  # type: ignore[assignment]

    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_opt13_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            seen = set()
            for info in zin.infolist():
                fn = info.filename
                if _is_sig_entry(fn):
                    continue
                if fn in seen:
                    raise ValueError(f"{jar_path.name}: duplicate ZIP entry {fn!r}")
                seen.add(fn)
                data = zin.read(fn)
                if fn in outer_set:
                    data = _bump_json_bytes(data, f"{jar_path.name} :: {fn}")
                elif fn in nested_map:
                    data = _patch_nested_jar_bytes(
                        data, nested_map[fn], f"{jar_path.name} :: {fn}"
                    )
                compress = zipfile.ZIP_STORED if _is_jij_entry(fn) else info.compress_type
                zout.writestr(_clone_zipinfo(info, compress), data)

        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise AssertionError(f"{jar_path.name}: corrupt output ZIP entry {bad!r}")

        # Verify all targeted configs on tmp_jar before atomic swap.
        tmp_spec_ok, tmp_issues = _check_jar_with_name(tmp_jar, jar_path.name)
        if not tmp_spec_ok:
            raise AssertionError(f"{jar_path.name}: post-apply verification failed: {tmp_issues}")

        os.replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    return True


def _check_jar_with_name(path: Path, logical_name: str) -> Tuple[bool, list[str]]:
    spec = TARGETS[logical_name]
    outer_cfgs: Tuple[str, ...] = spec["outer"]  # type: ignore[assignment]
    nested_map: Dict[str, Tuple[str, ...]] = spec["nested"]  # type: ignore[assignment]
    issues: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            issues.append(f"{logical_name}: duplicate ZIP entries")
        name_set = set(names)
        for info in zf.infolist():
            if _is_sig_entry(info.filename):
                issues.append(f"{logical_name}: stale signature {info.filename}")
            if _is_jij_entry(info.filename) and info.compress_type != zipfile.ZIP_STORED:
                issues.append(f"{logical_name}: JiJ {info.filename} is not ZIP_STORED")
        for cfg in outer_cfgs:
            if cfg not in name_set:
                issues.append(f"{logical_name} :: {cfg}: missing")
                continue
            ok, reason = _check_json_bytes(zf.read(cfg), f"{logical_name} :: {cfg}")
            if not ok:
                issues.append(reason)
        for jij_path, jij_cfgs in nested_map.items():
            if jij_path not in name_set:
                issues.append(f"{logical_name} :: {jij_path}: missing nested JiJ")
                continue
            ok, sub_issues = _check_nested_jar_bytes(
                zf.read(jij_path), jij_cfgs, f"{logical_name} :: {jij_path}"
            )
            if not ok:
                issues.extend(sub_issues)
    return (len(issues) == 0), issues


def resolve_targets(target: Path) -> list[Path]:
    if target.is_file():
        if target.name not in TARGETS:
            raise ValueError(f"Unsupported JAR for OPT-13 patcher: {target.name}")
        return [target]
    if target.is_dir():
        return [target / jar_name for jar_name in sorted(TARGETS)]
    raise FileNotFoundError(f"Target path not found: {target}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bump all 68 remaining declared non-JAVA_25 Mixin configs across 15 JARs to JAVA_25."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Check mods dir or single JAR (read-only; exit 0 iff applied)")
    mode.add_argument("--apply", metavar="PATH", help="Apply JAVA_25 Mixin compat bumps in place (idempotent)")
    args = parser.parse_args()

    target = Path(args.check or args.apply)
    try:
        jar_paths = resolve_targets(target)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        failed = 0
        for jp in jar_paths:
            ok, issues = check_jar(jp)
            if ok:
                print(f"CHECK OK      {jp.name}")
            else:
                failed += 1
                print(f"CHECK MISSING {jp.name}: {len(issues)} issue(s)")
                for msg in issues[:10]:
                    print(f"  - {msg}")
        print(f"SUMMARY: {len(jar_paths) - failed}/{len(jar_paths)} JARs compliant")
        return 0 if failed == 0 else 1

    patched_count = 0
    for jp in jar_paths:
        if not jp.is_file():
            print(f"ERROR: missing JAR: {jp}", file=sys.stderr)
            return 2
        changed = apply_jar(jp)
        if changed:
            patched_count += 1
            print(f"PATCHED         {jp.name}")
        else:
            print(f"ALREADY_APPLIED {jp.name}")
    print(f"SUMMARY: {patched_count} patched, {len(jar_paths) - patched_count} already applied ({len(jar_paths)} total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
