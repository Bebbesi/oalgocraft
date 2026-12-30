#!/usr/bin/env python3
"""Reproducible, idempotent patcher for Occultism Dictionary of Spirits markdown links.

Target: MC 26.4 / NeoForge 26.4.0.32-beta (`Occultism-Suite-26.4.jar`).

Fixes all broken `entry://` links/anchors and unsupported `block://` item-link
schemes inside `assets/occultism/lang/*.json` for `occultism:dictionary_of_spirits`
without removing entries, changing `.class` files, or touching PNG assets:

  - Repairs all 12 runtime `BookErrorManager.error()` / `IllegalArgumentException`
    failures in `it_it.json` (plus identical stale keys in `es_es.json`, `fr_fr.json`,
    `ko_kr.json`, `ja_jp.json`, and `zh_cn.json`):
      * `entry://[occultism:dictionary_of_spirits/]crafting_rituals/craft_infused_pickaxe`
        -> `entry://occultism:dictionary_of_spirits/crafting_rituals/craft_infused_tools`
      * `entry://occultism:dictionary_of_spirits/getting_started/divination_rod@divination_instructions`
        -> `entry://occultism:dictionary_of_spirits/getting_started/divination_rod@divination_rod`
      * `entry://summoning_rituals/weather_magic@{clear,rain,thunder}`
        -> `entry://occultism:dictionary_of_spirits/summoning_rituals/weather_magic@ritual_{clear,rain,thunder}`
      * `entry://[occultism:dictionary_of_spirits/]possession_rituals/possess_unbound_parrot`
        -> `entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_parrot`
      * `entry://[occultism:dictionary_of_spirits/]{possession_rituals/possess_unbound_otherworld_bird,familiar_rituals/familiar_otherworld_bird}`
        -> `entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_drikwing`
      * `entry://possession_rituals/horde_husk`
        -> `entry://occultism:dictionary_of_spirits/possession_rituals/horde_desert`
      * `entry://crafting_rituals/horse_armor`
        -> `entry://occultism:dictionary_of_spirits/crafting_rituals/animal_armor`
      * `entry://[occultism:dictionary_of_spirits/]possession_rituals/possess_zombie_piglin`
        -> `entry://occultism:dictionary_of_spirits/possession_rituals/possess_zombified_piglin`
  - Repairs 6 double-prefixed `entry://occultism:dictionary_of_spirits/occultism:dictionary_of_spirits/...`
    links and 1 prefixed external link (`theurgy:the_hermetica/...`) in `ja_jp.json`.
  - Upgrades unsupported `block://occultism:{spirit_lantern,spirit_campfire,spirit_torch}`
    links (which fall through Modonomicon's `CoreComponentNodeRenderer` as broken empty
    `http_link` tooltips) to valid `item://occultism:{...}` links across all affected
    locales (`en_us`, `ja_jp`, `pt_br`, `pt_pt`, `ru_ru`, `uk_ua`, `zh_cn`).

Post-condition: every internal `entry://`, `category://`, `book://`, and
`item://occultism:*` markdown link across all `assets/occultism/lang/*.json` files
resolves against the book JSON definitions and item assets inside the JAR, and zero
unsupported `block://` links remain.

Archive invariants:
  - Strips any `.SF/.RSA/.DSA/.EC` signature entries.
  - Preserves `ZIP_STORED` for `META-INF/jarjar/*.jar` and directory entries.
  - Preserves compression type, metadata, and exact JSON formatting/line endings.
  - Verifies `testzip()`, nested JiJ `testzip()`, duplicate entry absence, and per-entry
    `(file_size, CRC32, compress_type)` before atomic replacement.

Usage:
  py -3.14 port/tools/patch_s70_occultism_book_links_26_4.py --check <jar_or_mods_dir>
  py -3.14 port/tools/patch_s70_occultism_book_links_26_4.py --apply <jar_or_mods_dir>

Exit codes:
  0  up to date (--check) or applied / already applied (--apply)
  1  pending changes (--check)
  2  error
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "Occultism-Suite-26.4.jar"
BOOK_ID = "occultism:dictionary_of_spirits"
BOOK_PREFIX = "data/occultism/modonomicon/books/dictionary_of_spirits/"
LANG_PREFIX = "assets/occultism/lang/"
ITEMS_PREFIX = "assets/occultism/items/"

SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

LINK_DEST_RE = re.compile(r"(\]\()([^)\s]+)(\))")
HEX_COLOR_RE = re.compile(r"^[0-9a-fA-F]{6}$")

# Exact markdown link destination replacements (old_dest -> new_dest).
# Only applied to exact `](old_dest)` targets inside `assets/occultism/lang/*.json`.
LINK_REPLACEMENTS: dict[str, str] = {
    # Craft Infused Pickaxe -> Craft Infused Tools (renamed upstream)
    "entry://crafting_rituals/craft_infused_pickaxe": (
        "entry://occultism:dictionary_of_spirits/crafting_rituals/craft_infused_tools"
    ),
    "entry://occultism:dictionary_of_spirits/crafting_rituals/craft_infused_pickaxe": (
        "entry://occultism:dictionary_of_spirits/crafting_rituals/craft_infused_tools"
    ),
    # Divination rod page anchor renamed: divination_instructions -> divination_rod
    "entry://occultism:dictionary_of_spirits/getting_started/divination_rod@divination_instructions": (
        "entry://occultism:dictionary_of_spirits/getting_started/divination_rod@divination_rod"
    ),
    # Weather magic page anchors prefixed with ritual_
    "entry://summoning_rituals/weather_magic@clear": (
        "entry://occultism:dictionary_of_spirits/summoning_rituals/weather_magic@ritual_clear"
    ),
    "entry://summoning_rituals/weather_magic@rain": (
        "entry://occultism:dictionary_of_spirits/summoning_rituals/weather_magic@ritual_rain"
    ),
    "entry://summoning_rituals/weather_magic@thunder": (
        "entry://occultism:dictionary_of_spirits/summoning_rituals/weather_magic@ritual_thunder"
    ),
    # Unbound Parrot removed -> Parrot Familiar (existing valid entry)
    "entry://possession_rituals/possess_unbound_parrot": (
        "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_parrot"
    ),
    "entry://occultism:dictionary_of_spirits/possession_rituals/possess_unbound_parrot": (
        "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_parrot"
    ),
    # Otherworld Bird renamed -> Drikwing Familiar (existing ritual on possess_djinni)
    "entry://possession_rituals/possess_unbound_otherworld_bird": (
        "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_drikwing"
    ),
    "entry://occultism:dictionary_of_spirits/possession_rituals/possess_unbound_otherworld_bird": (
        "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_drikwing"
    ),
    "entry://familiar_rituals/familiar_otherworld_bird": (
        "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_drikwing"
    ),
    "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_otherworld_bird": (
        "entry://occultism:dictionary_of_spirits/familiar_rituals/familiar_drikwing"
    ),
    # Horde Husk merged -> Wild Horde Desert
    "entry://possession_rituals/horde_husk": (
        "entry://occultism:dictionary_of_spirits/possession_rituals/horde_desert"
    ),
    # Horse Armors generalized -> Forge Animal Armors
    "entry://crafting_rituals/horse_armor": (
        "entry://occultism:dictionary_of_spirits/crafting_rituals/animal_armor"
    ),
    # Zombie Piglin renamed -> Zombified Piglin
    "entry://possession_rituals/possess_zombie_piglin": (
        "entry://occultism:dictionary_of_spirits/possession_rituals/possess_zombified_piglin"
    ),
    "entry://occultism:dictionary_of_spirits/possession_rituals/possess_zombie_piglin": (
        "entry://occultism:dictionary_of_spirits/possession_rituals/possess_zombified_piglin"
    ),
    # Double-prefixed ja_jp.json links
    "entry://occultism:dictionary_of_spirits/occultism:dictionary_of_spirits/getting_started/infused_pickaxe": (
        "entry://occultism:dictionary_of_spirits/getting_started/infused_pickaxe"
    ),
    "entry://occultism:dictionary_of_spirits/occultism:dictionary_of_spirits/getting_started/demons_dream": (
        "entry://occultism:dictionary_of_spirits/getting_started/demons_dream"
    ),
    "entry://occultism:dictionary_of_spirits/occultism:dictionary_of_spirits/getting_started/chalks": (
        "entry://occultism:dictionary_of_spirits/getting_started/chalks"
    ),
    "entry://occultism:dictionary_of_spirits/occultism:dictionary_of_spirits/crafting_rituals/craft_otherworld_goggles": (
        "entry://occultism:dictionary_of_spirits/crafting_rituals/craft_otherworld_goggles"
    ),
    # Prefixed external compat link in ja_jp.json (theurgy entry is gated by mod_loaded)
    "entry://occultism:dictionary_of_spirits/theurgy:the_hermetica/getting_started/about_divination_rods": (
        "entry://theurgy:the_hermetica/getting_started/about_divination_rods"
    ),
    # Unsupported block:// scheme (no LinkRenderer exists in Modonomicon) -> item://
    "block://occultism:spirit_lantern": "item://occultism:spirit_lantern",
    "block://occultism:spirit_campfire": "item://occultism:spirit_campfire",
    "block://occultism:spirit_torch": "item://occultism:spirit_torch",
}


class PatchError(Exception):
    pass


def _is_sig_entry(filename: str) -> bool:
    low = filename.lower()
    return low.startswith("meta-inf/") and low.endswith(SIG_SUFFIXES)


def _load_book_index(zf: zipfile.ZipFile) -> tuple[set[str], set[str], dict[str, set[str]], set[str]]:
    categories: set[str] = set()
    entries: set[str] = set()
    page_ids: dict[str, set[str]] = {}
    items: set[str] = set()

    for name in zf.namelist():
        if name.startswith(ITEMS_PREFIX) and name.endswith(".json"):
            items.add(name[len(ITEMS_PREFIX) : -5])
            continue
        if not name.startswith(BOOK_PREFIX) or not name.endswith(".json"):
            continue
        rel = name[len(BOOK_PREFIX) : -5]
        if rel.startswith("categories/"):
            data = json.loads(zf.read(name).decode("utf-8"))
            categories.add(rel[len("categories/") :])
            cat_id = data.get("id")
            if isinstance(cat_id, str):
                categories.add(cat_id.split(":", 1)[-1])
        elif rel.startswith("entries/"):
            sub = rel[len("entries/") :]
            data = json.loads(zf.read(name).decode("utf-8"))
            if "/pages/" in sub:
                entry_path, _page_name = sub.split("/pages/", 1)
                bucket = page_ids.setdefault(entry_path, set())
                for field in ("id", "anchor"):
                    val = data.get(field)
                    if isinstance(val, str) and val:
                        bucket.add(val)
            else:
                entries.add(sub)
                for page in data.get("pages", []):
                    if isinstance(page, dict):
                        for field in ("id", "anchor"):
                            val = page.get(field)
                            if isinstance(val, str) and val:
                                page_ids.setdefault(sub, set()).add(val)

    return categories, entries, page_ids, items


def _validate_lang_links(
    lang_name: str,
    lang_data: dict[str, object],
    categories: set[str],
    entries: set[str],
    page_ids: dict[str, set[str]],
    items: set[str],
) -> list[str]:
    problems: list[str] = []
    for key, val in sorted(lang_data.items()):
        if not isinstance(val, str):
            continue
        for match in LINK_DEST_RE.finditer(val):
            dest = match.group(2)
            if HEX_COLOR_RE.match(dest):
                continue
            if dest.startswith(("http://", "https://", "command://", "patchouli://")):
                continue
            if dest.startswith("item://"):
                item_part = dest[7:].split("[", 1)[0]
                if item_part.startswith("occultism:"):
                    item_id = item_part[len("occultism:") :]
                    if item_id not in items:
                        problems.append(f"{lang_name}:{key}: missing item {dest}")
                continue
            if dest.startswith("category://"):
                rest = dest[11:]
                if rest.startswith(BOOK_ID + "/"):
                    rest = rest[len(BOOK_ID) + 1 :]
                elif ":" in rest.split("/", 1)[0]:
                    continue
                if rest not in categories:
                    problems.append(f"{lang_name}:{key}: missing category {dest}")
                continue
            if dest.startswith("book://"):
                if dest[7:] != BOOK_ID:
                    problems.append(f"{lang_name}:{key}: unknown book {dest}")
                continue
            if dest.startswith("entry://"):
                rest = dest[8:]
                if rest.startswith(BOOK_ID + "/"):
                    rest = rest[len(BOOK_ID) + 1 :]
                elif ":" in rest.split("/", 1)[0]:
                    continue
                entry_path, _, anchor = rest.partition("@")
                if entry_path not in entries:
                    problems.append(f"{lang_name}:{key}: missing entry {dest}")
                elif anchor and anchor not in page_ids.get(entry_path, set()):
                    problems.append(f"{lang_name}:{key}: missing anchor {dest}")
                continue
            problems.append(f"{lang_name}:{key}: unsupported link scheme {dest}")
    return problems


def _replace_links_in_text(raw_text: str) -> tuple[str, int]:
    """Surgically replace exact `](old_dest)` targets preserving JSON formatting."""
    count = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal count
        dest = match.group(2)
        new_dest = LINK_REPLACEMENTS.get(dest)
        if new_dest is None:
            return match.group(0)
        count += 1
        return f"{match.group(1)}{new_dest}{match.group(3)}"

    updated = LINK_DEST_RE.sub(repl, raw_text)
    return updated, count


def plan_jar(jar_path: Path) -> tuple[dict[str, bytes], list[str], bool]:
    """Inspect jar and return (replacements, notes, has_sigs)."""
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    remaining_problems: list[str] = []
    has_sigs = False

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate ZIP entries already present in {jar_path.name}")
        has_sigs = any(_is_sig_entry(n) for n in names)

        categories, entries, page_ids, items = _load_book_index(zf)
        if not entries or not categories:
            raise PatchError(f"Missing {BOOK_ID} book data in {jar_path.name}")

        lang_files = sorted(n for n in names if n.startswith(LANG_PREFIX) and n.endswith(".json"))
        if not lang_files:
            raise PatchError(f"No lang JSON files found under {LANG_PREFIX} in {jar_path.name}")

        for lang_path in lang_files:
            raw_bytes = zf.read(lang_path)
            raw_text = raw_bytes.decode("utf-8")
            updated_text, count = _replace_links_in_text(raw_text)

            # Confirm raw-text replacement stays valid JSON and only changed intended destinations.
            orig_data = json.loads(raw_text)
            if count > 0:
                new_data = json.loads(updated_text)
                if list(orig_data.keys()) != list(new_data.keys()):
                    raise PatchError(f"JSON key order/set changed unexpectedly in {lang_path}")
                # Double-check parsed values agree with replacing LINK_REPLACEMENTS on values.
                for k, ov in orig_data.items():
                    nv = new_data[k]
                    if isinstance(ov, str):
                        expected, _ = _replace_links_in_text(ov)
                        if nv != expected:
                            raise PatchError(f"Unexpected diff outside markdown link in {lang_path}:{k}")
                    elif nv != ov:
                        raise PatchError(f"Unexpected non-string change in {lang_path}:{k}")
                replacements[lang_path] = updated_text.encode("utf-8")
                notes.append(f"{lang_path.rsplit('/', 1)[-1]} ({count} links)")
                check_data = new_data
            else:
                check_data = orig_data

            remaining_problems.extend(
                _validate_lang_links(
                    lang_path.rsplit("/", 1)[-1],
                    check_data,
                    categories,
                    entries,
                    page_ids,
                    items,
                )
            )

    if remaining_problems:
        preview = "\n  ".join(remaining_problems[:20])
        raise PatchError(
            f"{len(remaining_problems)} unresolved book links remain after planning:\n  {preview}"
        )

    return replacements, notes, has_sigs


def _atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path} after {retries} attempts: {last_exc}")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    expected_meta: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []

    with tempfile.NamedTemporaryFile(
        dir=jar_path.parent, prefix=f".{jar_path.name}.", suffix=".tmp", delete=False
    ) as tf:
        tmp_path = Path(tf.name)

    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                ename = info.filename
                if _is_sig_entry(ename):
                    continue
                if ename in seen:
                    raise PatchError(f"Duplicate entry {ename} in {jar_path.name}")
                seen.add(ename)

                data = replacements.get(ename, zin.read(ename))
                zi = zipfile.ZipInfo(
                    ename, date_time=ENTRY_TIME if ename in replacements else info.date_time
                )
                fn_low = ename.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if ename not in replacements:
                    zi.extra = info.extra

                if zi.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(
                        zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                    )
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)

                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                if ename.endswith(".jar") and not info.is_dir():
                    nested_jars.append(ename)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt entry {bad} after writing {jar_path.name}")
            infos = zchk.infolist()
            if len(infos) != len(expected_meta):
                raise PatchError(
                    f"Entry count mismatch in {jar_path.name}: {len(infos)} vs {len(expected_meta)}"
                )
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch on {jar_path.name}!{info.filename}")
            for nj in nested_jars:
                with zipfile.ZipFile(io.BytesIO(zchk.read(nj)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        raise PatchError(f"Corrupt nested jar entry {nj}!{nbad} in {jar_path.name}")

        _atomic_replace(tmp_path, jar_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _resolve_jar(target: str) -> Path:
    path = Path(target)
    if path.is_dir():
        cand = path / TARGET_JAR
        if cand.is_file():
            return cand
        raise PatchError(f"Target JAR {TARGET_JAR} not found in directory {path}")
    if path.is_file():
        return path
    raise PatchError(f"Path not found: {path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Patch broken markdown links in Occultism Dictionary of Spirits lang JSONs."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="JAR path or mods dir (read-only).")
    mode.add_argument("--apply", metavar="PATH", help="JAR path or mods dir (idempotent).")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        jar = _resolve_jar(args.apply if apply_mode else args.check)
        replacements, notes, has_sigs = plan_jar(jar)
        if not replacements and not has_sigs:
            print(f"OK   {jar.name}")
            return 0
        detail = "; ".join(notes) + ("; strip signatures" if has_sigs else "")
        if apply_mode:
            rewrite_jar(jar, replacements)
            print(f"FIX  {jar.name}: {detail}")
            return 0
        print(f"NEED {jar.name}: {detail}")
        return 1
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
