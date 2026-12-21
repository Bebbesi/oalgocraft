#!/usr/bin/env python3
"""Swarm Phase 3f block-item names patcher (MC 26.4 / NeoForge 26.4.0.32-beta). Data-only, stdlib only.

Symptom (client): block items show their raw translation key, e.g. `item.cataclysm.aptrgangr_head`,
`item.goety.grassy_end_basalt`, `item.herbalbrews.coffee`, `item.alexscaves.cave_painting_vallumraptor_chest`,
`item.irons_spellbooks.portal_frame`, `item.fluxnetworks.herculean_flux_storage`, `block.createdeco.green_copper_lamp`.

Cause A (all `item.*` keys): since MC 1.21.2 `Item.<init>` takes its description id from `Item.Properties`
(`item.<ns>.<item id>` unless the properties call `useBlockDescriptionPrefix()`); up to 1.21.1 a `BlockItem`
asked its block (`block.<ns>.<block id>`). These ports build block items from a bare
`new Item.Properties().setId(...)` (no prefix), so the item asks for `item.<ns>.<id>` while the mods' lang files
only name the block. Fixing it in bytecode (`useBlockDescriptionPrefix()`) is NOT safe generically: many FRESH
sites are ex-`ItemNameBlockItem`s that rely on `item.*` (Macaw's: 3335 such sites, all named by `item.*` keys), and
some items name a block with another id (herbalbrews `coffee` -> block `coffee_block`, alexscaves `cave_painting_*`
-> `CavePaintingBlock.getName()` = `block.alexscaves.cave_painting`).
Fix A: for every block item of the target jars whose `item.<ns>.<item id>` key is missing from en_us, add it to
every lang file of that namespace that names the block, with the block's text from the same file (1.21.1 name).
Keys that already exist are never touched, so nothing that is named today can change.

Cause B (Create Deco): `createdeco-2.1.4.jar` ships no `assets/createdeco/lang/en_us.json` at all (Registrate
datagen output was not packed; only en_gb (4 keys), es_mx, ja_jp, ru_ru), so every Create Deco block, item and
creative tab shows its raw key in English.
Fix B: add en_us.json built the way the mod's Registrate `.lang(...)` calls name things (toEnglishName of the id,
`<color>_<metal>_lamp` -> "... Cage Lamp", `<metal>_hull` -> "... Train Hull", `*_coinstack` -> "... Coin Stack",
decal names, "Andesite Alloy Sheet", the two creative tabs). Both `block.*` and `item.*` keys are written for block
ids (coin stacks and dean bricks are named by `item.*` in the shipped translations).

Keeps entry order, compression method and timestamps (a new entry takes the time of its sibling lang file); strips
META-INF signature files; verifies CRC/size of every entry and testzip() before an 8x500ms atomic replace.

Usage:
    python -B patch_swarm_p3f_block_item_names_26_4.py --apply <mods_dir_or_jar>...
    python -B patch_swarm_p3f_block_item_names_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check) or a target jar is missing, 2 error.
"""

from __future__ import annotations

import argparse
import codecs
import fnmatch
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
LANG_RE = re.compile(r"^assets/([^/]+)/lang/([^/]+)\.json$")

# jar -> {namespace: {item id (glob ok): block id}} for block items whose block has another id.
# Every other block id is paired with the item of the same id (an unused extra key is harmless).
# Jars: a statically proven FRESH BlockItem site whose item has only a block.* key (sweep, 2026-12-20).
TARGETS: dict[str, dict[str, dict[str, str]]] = {
    "L_Enders_Cataclysm-26.4-3.33.jar": {},
    "goety-3.2.3.jar": {},
    "irons_spellbooks-26.4-3.16.4.jar": {},
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar": {},
    "alexscaves-2.0.4.jar": {"alexscaves": {"cave_painting_*": "cave_painting"}},
    "FarmersDelight-26.4-1.3.0.jar": {},
    "corn_delight-1.1.8-1.21.1.jar": {},
    "deep_aether-26.4-1.1.5.1.jar": {},
    "delightful-neoforge-26.4-3.8.1.jar": {},
    "expandeddelight-0.1.4.jar": {},
    "ftb-quests-neoforge-2604.0.10.jar": {},
    "letsdo-beachparty-neoforge-26.4-2.1.7.jar": {},
    "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar": {},
    "letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar": {},
    "letsdo-meadow-neoforge-26.4-1.4.12.jar": {},
    "letsdo-vinery-neoforge-26.4-1.5.6.jar": {},
    "neapolitan-26.4-6.1.0.jar": {},
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar": {},
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar": {},
    "upgrade_aquatic-26.4-7.0.4.jar": {},
    "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar": {"herbalbrews": {
        "coffee": "coffee_block", "milk_coffee": "milk_coffee_block", "black_tea": "black_tea_block",
        "green_tea": "green_tea_block", "hibiscus_tea": "hibiscus_tea_block", "lavender_tea": "lavender_tea_block",
        "oolong_tea": "oolong_tea_block", "rooibos_tea": "rooibos_tea_block", "yerba_mate_tea": "yerba_mate_tea_block",
        "coffee_beans": "coffee_plant", "tea_blossom": "tea_plant", "rooibos_leaf": "rooibos_plant",
        "yerba_mate_leaf": "yerba_mate_plant",
    }},
}
CREATEDECO_JAR = "createdeco-2.1.4.jar"


# ---------------------------------------------------------------- lang helpers
def parse_lang(raw: bytes) -> dict | None:
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def add_keys(raw: bytes, adds: dict[str, str]) -> bytes:
    """Append keys before the closing brace; the original text is kept byte for byte."""
    bom = raw.startswith(codecs.BOM_UTF8)
    text = raw.decode("utf-8-sig")
    body = text.rstrip()
    if not body.endswith("}"):
        raise ValueError("lang file does not end with '}'")
    body = body[:-1].rstrip()
    nl = "\r\n" if "\r\n" in text else "\n"
    m = re.search(r"\n([ \t]*)\"", text)
    indent = m.group(1) if m else "  "
    lines = [f"{indent}{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(adds.items())]
    out = body + ("" if body.endswith("{") else ",") + nl + ("," + nl).join(lines) + nl + "}" + nl
    data = (codecs.BOM_UTF8 if bom else b"") + out.encode("utf-8")
    check = parse_lang(data)
    assert check is not None and all(check.get(k) == v for k, v in adds.items()), "lang rewrite self-check failed"
    return data


def ids_under(names: list[str], ns: str, folder: str) -> set[str]:
    pre = f"assets/{ns}/{folder}/"
    return {n[len(pre):-5] for n in names if n.startswith(pre) and n.endswith(".json") and "/" not in n[len(pre):]}


# ---------------------------------------------------------------- fix A: missing item.* keys of block items
def plan_block_item_keys(zf: zipfile.ZipFile, aliases: dict[str, dict[str, str]]) -> dict[str, bytes]:
    names = zf.namelist()
    langs: dict[str, list[str]] = {}
    for n in names:
        m = LANG_RE.match(n)
        if m:
            langs.setdefault(m.group(1), []).append(n)
    changes: dict[str, bytes] = {}
    for ns, files in sorted(langs.items()):
        en_name = f"assets/{ns}/lang/en_us.json"
        if en_name not in files:
            continue
        en = parse_lang(zf.read(en_name))
        if en is None:
            print(f"WARN: {zf.filename}: {en_name} is not valid JSON, namespace skipped")
            continue
        items = ids_under(names, ns, "items")
        pairs = {b: b for b in ids_under(names, ns, "blockstates")}
        for pattern, block in aliases.get(ns, {}).items():
            for item in (fnmatch.filter(items, pattern) if any(c in pattern for c in "*?[") else [pattern]):
                pairs[item] = block
        todo = {i: f"block.{ns}.{b}" for i, b in pairs.items() if f"item.{ns}.{i}" not in en and f"block.{ns}.{b}" in en}
        if not todo:
            continue
        for fname in sorted(files):
            raw = zf.read(fname)
            lang = en if fname == en_name else parse_lang(raw)
            if lang is None:
                print(f"WARN: {zf.filename}: {fname} is not valid JSON, left unchanged")
                continue
            adds = {f"item.{ns}.{i}": lang[bk] for i, bk in todo.items() if f"item.{ns}.{i}" not in lang and isinstance(lang.get(bk), str)}
            if adds:
                changes[fname] = add_keys(raw, adds)
                print(f"  {fname}: +{len(adds)} item keys (e.g. {next(iter(sorted(adds)))})")
    return changes


# ---------------------------------------------------------------- fix B: Create Deco en_us.json
DECALS = {"top_left": "Up Left Arrow", "up": "Up Arrow", "top_right": "Up Right Arrow", "left": "Left Arrow",
          "right": "Right Arrow", "down_left": "Down Left Arrow", "down": "Down Arrow", "down_right": "Down Right Arrow"}


def english(path: str) -> str:  # Registrate RegistrateLangProvider.toEnglishName
    return " ".join(w[:1].upper() + w[1:] for w in path.split("_"))


def createdeco_name(path: str) -> str:
    if path == "andesite_sheet":
        return "Andesite Alloy Sheet"
    for pattern, fmt in ((r"decal_(.+)", "{} Decal"), (r"(.+)_lamp", "{} Cage Lamp"),
                         (r"(.+)_hull", "{} Train Hull"), (r"(.+)_coinstack", "{} Coin Stack")):
        m = re.fullmatch(pattern, path)
        if m:
            return fmt.format(DECALS.get(m.group(1)) or english(m.group(1)))
    return english(path)


def plan_createdeco(zf: zipfile.ZipFile) -> dict[str, bytes]:
    names = zf.namelist()
    target = "assets/createdeco/lang/en_us.json"
    if target in names:
        return {}
    blocks = ids_under(names, "createdeco", "blockstates")
    items = ids_under(names, "createdeco", "items")
    if not blocks or not items:
        raise RuntimeError(f"{zf.filename}: no Create Deco blockstates/items found (jar changed?)")
    lang = {"itemGroup.createdeco.props_tab": "Create Deco Props", "itemGroup.createdeco.bricks_tab": "Create Deco Bricks"}
    for b in sorted(blocks):
        lang[f"block.createdeco.{b}"] = createdeco_name(b)
    for i in sorted(items):
        lang[f"item.createdeco.{i}"] = createdeco_name(i)
    print(f"  {target}: new file, {len(lang)} keys (e.g. block.createdeco.green_copper_lamp = "
          f"{lang.get('block.createdeco.green_copper_lamp')!r})")
    return {target: (json.dumps(lang, indent=2, ensure_ascii=False) + "\n").encode("utf-8")}


# ---------------------------------------------------------------- jar rewrite
def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def _split_manifest_headers(section: str) -> list[list[str]]:
    """Group RFC 822 / JAR manifest lines with their single-space continuation lines."""
    entries: list[list[str]] = []
    for line in section.split("\n"):
        if not line:
            continue
        if line.startswith(" ") and entries:
            entries[-1].append(line)
        else:
            entries.append([line])
    return entries


def _is_digest_header(entry: list[str]) -> bool:
    name = entry[0].split(":", 1)[0].lower()
    return "-digest" in name


def strip_manifest_digests(raw: bytes) -> bytes:
    """Strip JAR signature digest headers (including 72-byte RFC folded continuations)."""
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    raw_sections = [s for s in re.split(r"\n{2,}", text.strip("\n")) if s.strip()]
    if not raw_sections:
        return b"\r\n"
    main_entries = [e for e in _split_manifest_headers(raw_sections[0]) if not _is_digest_header(e)]
    out_sections = ["\r\n".join(line for e in main_entries for line in e)]
    for sec in raw_sections[1:]:
        kept = [e for e in _split_manifest_headers(sec) if not _is_digest_header(e)]
        # Drop per-file digest sections that now only contain Name: (or nothing)
        if not kept or all(e[0].split(":", 1)[0].lower() == "name" for e in kept):
            continue
        out_sections.append("\r\n".join(line for e in kept for line in e))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def rewrite_jar(jar: Path, changes: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_names_", suffix=".jar", dir=str(jar.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            pending = dict(changes)
            seen: set[str] = set()

            def put(name: str, data: bytes, like: zipfile.ZipInfo, *, is_new: bool = False) -> None:
                zi = zipfile.ZipInfo(name, date_time=like.date_time)
                if is_new:
                    # Regular file permissions; never inherit directory bits or ZIP_STORED from anchor entry
                    zi.create_system = 3
                    zi.external_attr = 0o644 << 16
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                else:
                    zi.external_attr = like.external_attr
                    if like.is_dir() or like.compress_type == zipfile.ZIP_STORED:
                        zi.compress_type = zipfile.ZIP_STORED
                        zout.writestr(zi, data)
                    else:
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))

            folder = lambda n: n.rsplit("/", 1)[0] if "/" in n else ""  # noqa: E731
            existing_names = {i.filename for i in infos}
            # a new file goes right after the last non-dir sibling in its folder (falling back to folder dir / end)
            after: dict[str, int] = {}
            for n in pending:
                if n in existing_names:
                    continue
                target_folder = folder(n)
                file_siblings = [k for k, i in enumerate(infos) if not i.is_dir() and folder(i.filename) == target_folder]
                if file_siblings:
                    after[n] = max(file_siblings)
                else:
                    any_siblings = [k for k, i in enumerate(infos) if folder(i.filename.rstrip("/")) == target_folder or i.filename.rstrip("/") == target_folder]
                    after[n] = max(any_siblings) if any_siblings else len(infos) - 1
            for k, info in enumerate(infos):
                if not SIG_RE.match(info.filename) and info.filename not in seen:
                    seen.add(info.filename)
                    data = pending.pop(info.filename, None)
                    if data is None:
                        data = zin.read(info.filename)
                        if had_sig and info.filename == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
                    put(info.filename, data, info, is_new=False)
                for name in sorted(n for n, a in after.items() if a == k):
                    put(name, pending.pop(name), info, is_new=True)
            if pending:
                raise RuntimeError(f"could not place new entries {sorted(pending)}")
        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(out_path, jar)
    finally:
        if out_path.exists():
            out_path.unlink()


# ---------------------------------------------------------------- driver
def process(jar: Path, apply: bool) -> int:
    print(f"{jar.name}:")
    with zipfile.ZipFile(jar, "r") as zf:
        if jar.name == CREATEDECO_JAR:
            changes = plan_createdeco(zf)
        else:
            changes = plan_block_item_keys(zf, TARGETS[jar.name])
    if not changes:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({len(changes)} lang file(s) pending)")
        return 1
    rewrite_jar(jar, changes)
    print(f"PATCHED: {jar} ({len(changes)} lang file(s))")
    return 0


def collect(paths: list[str]) -> tuple[list[Path], list[str]]:
    wanted = set(TARGETS) | {CREATEDECO_JAR}
    jars: list[Path] = []
    missing: list[str] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.name not in wanted:
                raise RuntimeError(f"not a p3f target jar: {p}")
            jars.append(p)
        elif p.is_dir():
            for name in sorted(wanted):
                (jars.append(p / name) if (p / name).is_file() else missing.append(str(p / name)))
        else:
            raise RuntimeError(f"no such file or directory: {p}")
    return jars, missing


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or target jar path(s)")
    args = ap.parse_args()
    try:
        jars, missing = collect(args.targets)
        for m in missing:
            print(f"MISSING_JAR: {m}", file=sys.stderr)
        rc = 1 if missing else 0
        for jar in jars:
            rc = max(rc, process(jar, args.apply))
        return rc
    except Exception as exc:  # noqa: BLE001 - report and fail the pipeline step
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
