#!/usr/bin/env python3
"""Deterministic, idempotent Part 2 asset/lang/animation patcher (4 mod JARs, MC 26.4).

Fixes verified asset, lang-description, and animation-mcmeta warnings surfaced during
the v1.0.72 remote client audit and pack-wide EnchantmentDescriptions / mcmeta scans
(excluding items assigned to other workers):

  1. TaCZ-Suite-26.4.jar
     - Adds missing `enchantment.lrtactical.backstab.desc` to
       `assets/lrtactical/lang/en_us.json` (eliminates
       `Enchantment enchantment.lrtactical.backstab. does not have a description!`
       WARN from EnchantmentDescriptions in `Darkhax-Suite`; description matches
       `me/xjqsh/lrtactical/handler/CriticalHitEventHandler`).

  2. Draconic-Suite-26.4.jar
     - Adds missing `enchantment.draconicevolution.reaper.desc` to
       `assets/draconicevolution/lang/en_us.json` (eliminates latent
       EnchantmentDescriptions WARN; description matches `DEContent.REAPER` /
       `LootEventHandler` mob soul drop chance).

  3. Worldgen-Suite-26.4.jar
     - Adds `assets/incendium/lang/en_us.json` defining
       `incendium.enchantment.poison_protection` and
       `enchantment.incendium.poison_protection.desc` (eliminates latent
       EnchantmentDescriptions WARN for `data/incendium/enchantment/poison_protection.json`).

  4. jegn-1.8.5+neoforge26.4.jar
     - Fixes `assets/jeg/textures/effect/whirpool.png.mcmeta`: appends unused opaque
       frame `7` (11x88 strip, 8 frames 0..7, all alpha=255) to `animation.frames`,
       matching `patch_v54_zero_client_errors_26_4.py` convention.

Zero `.class` edits, zero PNG edits, zero overlaps with texture/bytecode patchers.
Preserves `ZIP_STORED` on nested JARs (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`)
and directories, strips `.SF/.RSA/.DSA/.EC` signature entries, preserves original
line endings / entry order / metadata, and performs atomic temp-file replacement.

Usage:
  py -3.14 port/tools/patch_s70_assets_fixes_26_4.py --check <jar_or_mods_dir>
  py -3.14 port/tools/patch_s70_assets_fixes_26_4.py --apply <jar_or_mods_dir>

Exit codes:
  0  up-to-date or patched
  1  pending changes (--check)
  2  error / missing target / invalid JAR
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "TaCZ-Suite-26.4.jar",
    "Draconic-Suite-26.4.jar",
    "Worldgen-Suite-26.4.jar",
    "jegn-1.8.5+neoforge26.4.jar",
)

NEW_ENTRY_DATE = (2026, 1, 1, 0, 0, 0)

LANG_INSERTIONS: dict[str, dict[str, tuple[str, list[tuple[str, str]]]]] = {
    "TaCZ-Suite-26.4.jar": {
        "assets/lrtactical/lang/en_us.json": (
            "enchantment.lrtactical.backstab",
            [
                (
                    "enchantment.lrtactical.backstab.desc",
                    "Increases critical hit damage when attacking targets from behind.",
                ),
            ],
        ),
    },
    "Draconic-Suite-26.4.jar": {
        "assets/draconicevolution/lang/en_us.json": (
            "enchantment.draconicevolution.reaper",
            [
                (
                    "enchantment.draconicevolution.reaper.desc",
                    "Increases the chance for slain mobs to drop a Mob Soul.",
                ),
            ],
        ),
    },
}

NEW_LANG_FILES: dict[str, dict[str, dict[str, str]]] = {
    "Worldgen-Suite-26.4.jar": {
        "assets/incendium/lang/en_us.json": {
            "incendium.enchantment.poison_protection": "Poison Protection",
            "enchantment.incendium.poison_protection.desc": (
                "Grants a chance to negate poison damage; wearing a full set grants complete immunity."
            ),
        },
    },
}

WHIRPOOL_PNG = "assets/jeg/textures/effect/whirpool.png"
WHIRPOOL_MCMETA = "assets/jeg/textures/effect/whirpool.png.mcmeta"


def _detect_eol(raw: bytes) -> str:
    return "\r\n" if b"\r\n" in raw else "\n"


def _png_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    low = name.lower()
    if low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise RuntimeError(f"Duplicate ZIP entry in source {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.internal_attr = zi.internal_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(zi.filename, zi.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
                for add_name in sorted(additions):
                    if add_name in seen:
                        raise RuntimeError(f"Addition collides with existing entry: {add_name}")
                    seen.add(add_name)
                    out_zi = zipfile.ZipInfo(add_name, date_time=NEW_ENTRY_DATE)
                    out_zi.external_attr = 0o644 << 16
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_zi, additions[add_name])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate ZIP entries in rewritten {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _insert_lang_keys(raw: bytes, anchor_key: str, pairs: list[tuple[str, str]]) -> bytes | None:
    eol = _detect_eol(raw)
    ends_nl = raw.endswith(b"\n")
    text = raw.decode("utf-8-sig")
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise RuntimeError("Language JSON root is not an object")

    missing = [(k, v) for k, v in pairs if k not in obj]
    if not missing:
        return None

    # Insert cleanly immediately after anchor key preserving key order, indent, and EOL.
    anchor_token = json.dumps(anchor_key, ensure_ascii=False)
    lines = text.splitlines()
    insert_at = None
    indent = "  "
    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith(anchor_token) and ":" in stripped:
            indent = line[: len(line) - len(stripped)]
            insert_at = idx + 1
            break

    if insert_at is None:
        new_obj: dict[str, Any] = dict(obj)
        for k, v in missing:
            new_obj[k] = v
        out = json.dumps(new_obj, indent=2, ensure_ascii=False).replace("\n", eol)
    else:
        has_comma = lines[insert_at - 1].rstrip().endswith(",")
        if not has_comma:
            lines[insert_at - 1] = lines[insert_at - 1].rstrip() + ","
        new_lines = [
            f"{indent}{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)},"
            for k, v in missing
        ]
        if not has_comma:
            new_lines[-1] = new_lines[-1][:-1]
        lines[insert_at:insert_at] = new_lines
        out = eol.join(lines)

    if ends_nl:
        out += eol

    # Validate final JSON structure and presence of all inserted keys.
    parsed = json.loads(out)
    for k, v in missing:
        if parsed.get(k) != v:
            raise RuntimeError(f"Post-insert validation failed for key {k}")
    return out.encode("utf-8")


def _patch_lang_jar(jar_path: Path, apply: bool) -> bool:
    name = jar_path.name
    repls: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        for entry, (anchor_key, pairs) in LANG_INSERTIONS.get(name, {}).items():
            if entry not in names:
                raise RuntimeError(f"{name}: missing {entry}")
            updated = _insert_lang_keys(zf.read(entry), anchor_key, pairs)
            if updated is not None:
                repls[entry] = updated

        for entry, entries_map in NEW_LANG_FILES.get(name, {}).items():
            if entry in names:
                raw = zf.read(entry)
                obj = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(obj, dict):
                    raise RuntimeError(f"{name}: {entry} root is not an object")
                missing = [(k, v) for k, v in entries_map.items() if k not in obj]
                if missing:
                    obj.update(missing)
                    repls[entry] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            else:
                adds[entry] = (json.dumps(entries_map, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    if not repls and not adds:
        print(f"[s70-assets] {name}: OK")
        return False
    if apply:
        _rewrite_jar(jar_path, repls, adds)
    print(
        f"[s70-assets] {name}: {'PATCHED' if apply else 'PENDING'} "
        f"(updated={len(repls)}, added={len(adds)})"
    )
    return True


def _patch_jegn_mcmeta(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if WHIRPOOL_PNG not in names or WHIRPOOL_MCMETA not in names:
            raise RuntimeError(f"{jar_path.name}: missing {WHIRPOOL_PNG} or {WHIRPOOL_MCMETA}")
        dims = _png_dims(zf.read(WHIRPOOL_PNG))
        if dims is None or dims[0] <= 0 or (dims[1] % dims[0]) != 0:
            raise RuntimeError(f"{jar_path.name}: unexpected sprite dimensions for {WHIRPOOL_PNG}: {dims}")
        n_frames = dims[1] // dims[0]
        raw = zf.read(WHIRPOOL_MCMETA)
        eol = _detect_eol(raw)
        ends_nl = raw.endswith(b"\n")
        mc = json.loads(raw.decode("utf-8-sig"))
        anim = mc.get("animation")
        if not isinstance(anim, dict) or not isinstance(anim.get("frames"), list):
            raise RuntimeError(f"{jar_path.name}: unexpected mcmeta structure in {WHIRPOOL_MCMETA}")
        used: set[int] = set()
        for item in anim["frames"]:
            if isinstance(item, int):
                used.add(item)
            elif isinstance(item, dict) and isinstance(item.get("index"), int):
                used.add(item["index"])
        missing_frames = [idx for idx in range(n_frames) if idx not in used]
        if missing_frames:
            anim["frames"].extend(missing_frames)
            out = json.dumps(mc, indent=2, ensure_ascii=False).replace("\n", eol)
            if ends_nl:
                out += eol
            repls[WHIRPOOL_MCMETA] = out.encode("utf-8")

    if not repls:
        print(f"[s70-assets] {jar_path.name}: OK")
        return False
    if apply:
        _rewrite_jar(jar_path, repls, {})
    print(
        f"[s70-assets] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"(mcmeta={len(repls)}, added_frames={missing_frames})"
    )
    return True


def dispatch_jar(jar_path: Path, apply: bool) -> bool:
    name = jar_path.name
    if name in LANG_INSERTIONS or name in NEW_LANG_FILES:
        return _patch_lang_jar(jar_path, apply=apply)
    if name == "jegn-1.8.5+neoforge26.4.jar":
        return _patch_jegn_mcmeta(jar_path, apply=apply)
    raise RuntimeError(f"Unsupported JAR: {name}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending (read-only)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("target", type=Path, help="Single target JAR or mods directory")
    args = parser.parse_args()

    target = args.target.resolve()
    if target.is_file():
        jars = [target]
    elif target.is_dir():
        jars = [target / name for name in TARGET_JARS if (target / name).is_file()]
        if not jars:
            print(f"[s70-assets] ERROR: none of {TARGET_JARS} found in {target}", file=sys.stderr)
            return 2
    else:
        print(f"[s70-assets] ERROR: target not found: {target}", file=sys.stderr)
        return 2

    any_pending = False
    try:
        for jp in jars:
            if dispatch_jar(jp, apply=args.apply):
                any_pending = True
    except Exception as exc:
        print(f"[s70-assets] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
