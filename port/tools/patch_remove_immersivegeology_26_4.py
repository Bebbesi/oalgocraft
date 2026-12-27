#!/usr/bin/env python3
"""Deterministic, idempotent patcher to remove Immersive Geology from ImmersiveEngineering-Suite-26.4.jar.

Immersive Geology's default config (`remove_copper = true`, `remove_iron = true`, `remove_gold = true`)
actively strips vanilla copper/iron/gold ores via both IGOreRemovalModifier and IGWorldSubscription
(ChunkEvent.Load), breaking early-game Copper/Iron progression while its replacement ores are Age-8 gated.

This patcher cleanly removes every Immersive Geology class, asset, data file, mixin, AT section,
neoforge.mods.toml entry/dependency, atlas source, recipe/advancement, and pure-IG tag, while
filtering `immersivegeology:*` values out of shared tags and preserving all other 13 IE-Suite mods
and JarJar ZIP_STORED nested jars.

Usage:
  python patch_remove_immersivegeology_26_4.py --check <path/to/ImmersiveEngineering-Suite-26.4.jar>
  python patch_remove_immersivegeology_26_4.py --apply <path/to/ImmersiveEngineering-Suite-26.4.jar>
  python patch_remove_immersivegeology_26_4.py --self-test <path/to/ImmersiveEngineering-Suite-26.4.jar>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

FIXED_DATE = (2025, 1, 1, 0, 0, 0)


def _is_direct_delete(name: str) -> bool:
    if name.startswith("com/igteam/"):
        return True
    if "immersivegeology" in name.lower():
        return True
    if name.startswith("data/tfc/"):
        return True
    return False


def _filter_mods_toml(text: str) -> str:
    """Remove immersivegeology mixin, [[mods]] entry, and [[dependencies.immersivegeology]] blocks."""
    # Normalize to \n for clean block parsing
    lines = text.replace("\r\n", "\n").splitlines()
    out_blocks: list[list[str]] = []
    cur_block: list[str] = []

    def flush():
        if not cur_block:
            return
        joined = "\n".join(cur_block)
        header = cur_block[0].strip()
        if header == "[[mixins]]" and 'config = "immersivegeology.mixins.json"' in joined:
            return
        if header == "[[mods]]" and re.search(r'^\s*modId\s*=\s*"immersivegeology"\s*$', joined, re.M):
            return
        if header == "[[dependencies.immersivegeology]]":
            return
        out_blocks.append(list(cur_block))

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[[") and stripped.endswith("]]"):
            flush()
            cur_block = [line]
        else:
            cur_block.append(line)
    flush()

    result = "\n".join("\n".join(b).rstrip() for b in out_blocks if any(x.strip() for x in b)) + "\n"
    # Validate TOML parses cleanly
    parsed = tomllib.loads(result)
    mod_ids = [m.get("modId") for m in parsed.get("mods", [])]
    if "immersivegeology" in mod_ids:
        raise ValueError("immersivegeology still present in parsed neoforge.mods.toml")
    if "immersiveengineering" not in mod_ids:
        raise ValueError("immersiveengineering missing from parsed neoforge.mods.toml")
    return result


def _filter_accesstransformer(text: str) -> str:
    """Remove the '# From immersivegeology-26.4.jar' section from META-INF/accesstransformer.cfg."""
    lines = text.replace("\r\n", "\n").splitlines()
    out: list[str] = []
    skip = False
    for line in lines:
        if line.startswith("# From "):
            skip = "immersivegeology" in line.lower()
        if skip:
            continue
        out.append(line)
    return "\n".join(out).rstrip() + "\n"


def _filter_atlas_blocks(text: str) -> str:
    """Remove sources referencing immersivegeology from assets/minecraft/atlases/blocks.json."""
    obj = json.loads(text)
    if isinstance(obj, dict) and isinstance(obj.get("sources"), list):
        obj["sources"] = [
            s for s in obj["sources"]
            if "immersivegeology" not in json.dumps(s, sort_keys=True)
        ]
    return json.dumps(obj, indent=2) + "\n"


def _entry_has_ig(val) -> bool:
    if isinstance(val, str):
        return "immersivegeology:" in val or "#immersivegeology:" in val
    if isinstance(val, dict):
        vid = val.get("id", "")
        return isinstance(vid, str) and ("immersivegeology:" in vid or "#immersivegeology:" in vid)
    return False


def _filter_tag_json(text: str) -> str | None:
    """Remove immersivegeology entries from a tag JSON. Returns None if values becomes empty."""
    obj = json.loads(text)
    if not isinstance(obj, dict) or not isinstance(obj.get("values"), list):
        return text
    new_vals = [v for v in obj["values"] if not _entry_has_ig(v)]
    if not new_vals:
        return None
    if len(new_vals) == len(obj["values"]):
        return text
    obj["values"] = new_vals
    return json.dumps(obj, indent=2) + "\n"


def analyze_jar(jar_path: Path) -> dict:
    """Inspect jar and return counts of pending IG entries/modifications."""
    direct_deletes = 0
    recipe_adv_deletes = 0
    pure_ig_tags = 0
    shared_ig_tags = 0
    needs_toml = False
    needs_at = False
    needs_atlas = False

    with zipfile.ZipFile(jar_path, "r") as z:
        for name in z.namelist():
            if _is_direct_delete(name):
                direct_deletes += 1
                continue
            if name == "META-INF/neoforge.mods.toml":
                raw = z.read(name).decode("utf-8", "ignore")
                if "immersivegeology" in raw:
                    needs_toml = True
            elif name == "META-INF/accesstransformer.cfg":
                raw = z.read(name).decode("utf-8", "ignore")
                if "immersivegeology" in raw.lower():
                    needs_at = True
            elif name == "assets/minecraft/atlases/blocks.json":
                raw = z.read(name).decode("utf-8", "ignore")
                if "immersivegeology" in raw:
                    needs_atlas = True
            elif (
                name.startswith("data/minecraft/recipe/")
                or name.startswith("data/minecraft/advancement/recipes/building_blocks/")
            ) and name.endswith(".json"):
                raw = z.read(name).decode("utf-8", "ignore")
                if "immersivegeology:" in raw:
                    recipe_adv_deletes += 1
            elif "/tags/" in name and name.endswith(".json"):
                raw = z.read(name).decode("utf-8", "ignore")
                if "immersivegeology:" in raw:
                    filtered = _filter_tag_json(raw)
                    if filtered is None:
                        pure_ig_tags += 1
                    elif filtered != raw:
                        shared_ig_tags += 1

    pending = (
        direct_deletes
        + recipe_adv_deletes
        + pure_ig_tags
        + shared_ig_tags
        + int(needs_toml)
        + int(needs_at)
        + int(needs_atlas)
    )
    return {
        "pending": pending,
        "direct_deletes": direct_deletes,
        "recipe_adv_deletes": recipe_adv_deletes,
        "pure_ig_tags": pure_ig_tags,
        "shared_ig_tags": shared_ig_tags,
        "needs_toml": needs_toml,
        "needs_at": needs_at,
        "needs_atlas": needs_atlas,
    }


def apply_jar(jar_path: Path) -> dict:
    """Strip all Immersive Geology entries from jar_path atomically and deterministically."""
    stats = {
        "deleted_direct": 0,
        "deleted_recipe_adv": 0,
        "deleted_pure_tags": 0,
        "filtered_shared_tags": 0,
        "filtered_toml": False,
        "filtered_at": False,
        "filtered_atlas": False,
        "kept_entries": 0,
    }

    entries: list[tuple[str, bytes, int]] = []
    with zipfile.ZipFile(jar_path, "r") as zin:
        for info in sorted(zin.infolist(), key=lambda x: x.filename):
            name = info.filename
            if info.is_dir():
                if _is_direct_delete(name):
                    continue
                # Omit directory entries that only belonged to IG
                if name.startswith("data/immersivegeology/") or name.startswith("assets/immersivegeology/"):
                    continue
                entries.append((name, b"", zipfile.ZIP_STORED))
                continue

            if _is_direct_delete(name):
                stats["deleted_direct"] += 1
                continue

            data = zin.read(name)
            compress = (
                zipfile.ZIP_STORED
                if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                else zipfile.ZIP_DEFLATED
            )

            if name == "META-INF/neoforge.mods.toml":
                raw = data.decode("utf-8")
                if "immersivegeology" in raw:
                    data = _filter_mods_toml(raw).encode("utf-8")
                    stats["filtered_toml"] = True
            elif name == "META-INF/accesstransformer.cfg":
                raw = data.decode("utf-8")
                if "immersivegeology" in raw.lower():
                    data = _filter_accesstransformer(raw).encode("utf-8")
                    stats["filtered_at"] = True
            elif name == "assets/minecraft/atlases/blocks.json":
                raw = data.decode("utf-8")
                if "immersivegeology" in raw:
                    data = _filter_atlas_blocks(raw).encode("utf-8")
                    stats["filtered_atlas"] = True
            elif (
                name.startswith("data/minecraft/recipe/")
                or name.startswith("data/minecraft/advancement/recipes/building_blocks/")
            ) and name.endswith(".json"):
                if b"immersivegeology:" in data:
                    stats["deleted_recipe_adv"] += 1
                    continue
            elif "/tags/" in name and name.endswith(".json"):
                if b"immersivegeology:" in data:
                    raw = data.decode("utf-8")
                    filtered = _filter_tag_json(raw)
                    if filtered is None:
                        stats["deleted_pure_tags"] += 1
                        continue
                    if filtered != raw:
                        data = filtered.encode("utf-8")
                        stats["filtered_shared_tags"] += 1

            entries.append((name, data, compress))
            stats["kept_entries"] += 1

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".ig_strip_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name, data, compress in entries:
                zi = zipfile.ZipInfo(name, date_time=FIXED_DATE)
                zi.compress_type = compress
                zi.external_attr = 0o644 << 16
                zout.writestr(zi, data, compress_type=compress)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return stats


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ig_strip_selftest_") as td:
        t1 = Path(td) / "run1.jar"
        t2 = Path(td) / "run2.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)

        s1 = apply_jar(t1)
        h1 = _sha256(t1)

        # Idempotency: second apply on already-stripped jar must yield identical bytes
        apply_jar(t1)
        h1_idem = _sha256(t1)

        # Determinism: fresh apply on second copy must yield identical bytes
        apply_jar(t2)
        h2 = _sha256(t2)

        chk = analyze_jar(t1)
        with zipfile.ZipFile(t1, "r") as z:
            tz = z.testzip()
            bad_jij = [
                i.filename
                for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/")
                and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            # Verify zero remaining immersivegeology / com/igteam references
            leftover = []
            for n in z.namelist():
                if "immersivegeology" in n.lower() or n.startswith("com/igteam/"):
                    leftover.append(n)
                elif n.endswith((".json", ".toml", ".cfg")):
                    b = z.read(n)
                    if b"immersivegeology" in b or b"com/igteam" in b:
                        leftover.append(n)
            parsed = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode("utf-8"))
            mods = [m["modId"] for m in parsed.get("mods", [])]

        ok = (
            h1 == h1_idem
            and h1 == h2
            and chk["pending"] == 0
            and tz is None
            and not bad_jij
            and not leftover
            and "immersiveengineering" in mods
            and "immersivegeology" not in mods
        )
        print(
            f"SELF_TEST IDEM={h1 == h1_idem} DET={h1 == h2} PENDING={chk['pending']} "
            f"testzip={tz} bad_jij={bad_jij} leftover={len(leftover)} "
            f"mods={len(mods)} sha256={h1}"
        )
        print(f"STATS {s1}")
        if leftover:
            print("LEFTOVER:", leftover[:10])
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if already stripped, 1 if pending")
    mode.add_argument("--apply", action="store_true", help="Strip immersivegeology in-place")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and integrity tests")
    parser.add_argument("jar", type=Path, help="Path to ImmersiveEngineering-Suite-26.4.jar")
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(args.jar)

    if args.check:
        res = analyze_jar(args.jar)
        if res["pending"] == 0:
            print(f"PATCHED (pending=0): {args.jar.name}")
            return 0
        print(f"PENDING ({res['pending']}): {res}")
        return 1

    stats = apply_jar(args.jar)
    chk = analyze_jar(args.jar)
    print(f"APPLIED: {stats} | post_check_pending={chk['pending']}")
    return 0 if chk["pending"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
