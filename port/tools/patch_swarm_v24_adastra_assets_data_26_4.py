#!/usr/bin/env python3
"""Deterministic, idempotent asset/data/NBT/lang patcher for AdAstra-Suite-26.4.jar (v5).

Fixes verified by adastra-deep Slices 1, 2, 3, 4, 6 on MC 26.4:
1. 27 bundled `data/create/recipe/{crushing,cutting,milling}/*.json`:
   rename legacy `"processingTime"` -> `"processing_time"`.
2. 49 hardcoded `data/ad_astra/recipe/*.json`:
   replace hardcoded metal inputs with `#ad_astra:*` / `#c:*` tags so Almost Unified
   and cross-mod ingots/rods/blocks/plates work cleanly.
3. 16 duplicate tag JSONs (`c:ores`, `ad_astra:{calorite,desh,ostrum,ice_shard}_ores`,
   `ad_astra:destroyed_in_space`, `minecraft:needs_iron_tool`,
   `minecraft:wooden_{doors,fences,trapdoors}`): deduplicate `"values"` preserving order.
4. `assets/ad_astra/models/block/{radio,radio_45}.json`: remove the 4 degenerate
   zero-thickness `"#missing"` faces in `elements[1]`.
5. `assets/ad_astra/shimmer.json`: fix `"ad_astra:glowing_calorite_pillar"` `"radius": 129 -> 12`.
6. Remove orphan `assets/ad_astra/textures/block/oxygen_distributor_front_on.png.mcmeta`.
7. `assets/ad_astra/lang/en_us.json`: merge 15 missing `config.ad_astra.*` keys from
   `port/tools/adastra_en_us_patch.json`.
8. `assets/ad_astra/lang/it_it.json`: add complete 846-key Italian translation from
   `kubejs/assets/ad_astra/lang/it_it.json`.
9. 11 structure NBTs referencing non-existent `LootTable: "minecraft:loot"`:
   remap `meteor1..6.nbt` -> `ad_astra:chests/dungeon/moon/dungeon_chest` and
   `crimson_room_{2,3,4}.nbt`, `warped_watch_tower.nbt`, `venus_tower.nbt` ->
   `ad_astra:chests/temple/mars/temple`, with distinct deterministic `LootTableSeed`s.
10. `data/ad_astra/structure/dungeon/moon/main.nbt`:
    remap 4 legacy spawner entity IDs `"beyond_earth:corrupted_lunarian"` ->
    `"ad_astra:corrupted_lunarian"`.
11. `data/ad_astra/dimension_type/{moon,mercury,*_orbit}.json`:
    remove `"skybox": "none"` (restores default `"overworld"` skybox so MC 26.4 runs
    `SkyRenderer` and `SkyAesthetics`'s 11 registered custom planet skyboxes render).
12. `assets/ad_astra/models/block/{earth,moon,mars,venus,mercury,glacio}_globe_cube.json`:
    add missing `"particle"` texture reference matching `"0"` (silences 6 MaterialBaker WARNs).
13. `assets/ad_astra/models/block/globe_stand.json` + 6 `*_globe_stand.json` + 6
    `blockstates/*_globe.json`: drop duplicate static planet cube (`elements[3]`) from the
    in-world blockstate model so only `MachineTopRenderer.Globe`'s spinning `*_globe_cube`
    renders (preserving `globe.json` / `*_globe.json` intact for item models).
14. `basic_materials.json` of the guide book in 5 languages: drop the recipe page of the removed hammer and say that
    iron plates come from the compressor.

Preserves `ZIP_STORED` on all nested `.jar` entries and deterministic ZIP timestamps.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
EN_PATCH_PATH = REPO_ROOT / "port" / "tools" / "adastra_en_us_patch.json"
IT_LANG_PATH = REPO_ROOT / "kubejs" / "assets" / "ad_astra" / "lang" / "it_it.json"
KUBEJS_EN_LANG_PATH = IT_LANG_PATH.with_name("en_us.json")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

ORPHAN_MCMETA = "assets/ad_astra/textures/block/oxygen_distributor_front_on.png.mcmeta"
IT_LANG_ENTRY = "assets/ad_astra/lang/it_it.json"
EN_LANG_ENTRY = "assets/ad_astra/lang/en_us.json"

# Language of the guide book: the sentence about the hammer, and what is true now.
BOOK_ENTRY = "assets/ad_astra/patchouli_books/astrodux/{}/entries/the_first_launch/basic_materials.json"
BOOK_SENTENCES = {
    BOOK_ENTRY.format("ko_kr"): ("제작대에서 철괴와 망치로 제작 가능합니다.", "압축기에 철괴를 넣어 만들 수 있습니다."),
    BOOK_ENTRY.format("pl_pl"): ("Są tworzone poprzez połączenie sztabek żelaza i młota na stole rzemieślniczym.",
                                 "Są tworzone poprzez sprasowanie sztabek żelaza w kompresorze."),
    BOOK_ENTRY.format("ru_ru"): ("Он создается путем крафта железных слитков и молотка на верстаке.",
                                 "Он создается путем сжатия железных слитков в компрессоре."),
    BOOK_ENTRY.format("uk_ua"): ("Їх створюють поєднуванням залізних злитків з молотком на верстаку.",
                                 "Їх створюють пресуванням залізних злитків на пресі."),
    BOOK_ENTRY.format("zh_cn"): ("你可以用工程锤捶打铁锭来制造铁板。", "你可以用压缩机压缩铁锭来制造铁板。"),
}

ITEM_TO_TAG = {
    "ad_astra:steel_rod": "#ad_astra:steel_rods",
    "ad_astra:iron_rod": "#ad_astra:iron_rods",
    "ad_astra:calorite_block": "#ad_astra:calorite_blocks",
    "ad_astra:steel_block": "#ad_astra:steel_blocks",
    "ad_astra:desh_block": "#ad_astra:desh_blocks",
    "ad_astra:ostrum_block": "#ad_astra:ostrum_blocks",
    "ad_astra:steel_ingot": "#ad_astra:steel_ingots",
    "ad_astra:desh_ingot": "#ad_astra:desh_ingots",
    "ad_astra:ostrum_ingot": "#ad_astra:ostrum_ingots",
    "ad_astra:calorite_ingot": "#ad_astra:calorite_ingots",
    "minecraft:iron_ingot": "#c:ingots/iron",
    "minecraft:iron_block": "#c:storage_blocks/iron",
}

LOOT_REMAP = {
    "data/ad_astra/structure/meteor1.nbt": "ad_astra:chests/dungeon/moon/dungeon_chest",
    "data/ad_astra/structure/meteor2.nbt": "ad_astra:chests/dungeon/moon/dungeon_chest",
    "data/ad_astra/structure/meteor3.nbt": "ad_astra:chests/dungeon/moon/dungeon_chest",
    "data/ad_astra/structure/meteor4.nbt": "ad_astra:chests/dungeon/moon/dungeon_chest",
    "data/ad_astra/structure/meteor5.nbt": "ad_astra:chests/dungeon/moon/dungeon_chest",
    "data/ad_astra/structure/meteor6.nbt": "ad_astra:chests/dungeon/moon/dungeon_chest",
    "data/ad_astra/structure/crimson_room_2.nbt": "ad_astra:chests/temple/mars/temple",
    "data/ad_astra/structure/crimson_room_3.nbt": "ad_astra:chests/temple/mars/temple",
    "data/ad_astra/structure/crimson_room_4.nbt": "ad_astra:chests/temple/mars/temple",
    "data/ad_astra/structure/warped_watch_tower.nbt": "ad_astra:chests/temple/mars/temple",
    "data/ad_astra/structure/venus_tower.nbt": "ad_astra:chests/temple/mars/temple",
}

SPAWNER_NBT = "data/ad_astra/structure/dungeon/moon/main.nbt"

GLOBE_PLANETS = ("earth", "moon", "mars", "venus", "mercury", "glacio")
GLOBE_STAND_MODEL = "assets/ad_astra/models/block/globe_stand.json"
GLOBE_BLOCKSTATES = {f"assets/ad_astra/blockstates/{p}_globe.json": p for p in GLOBE_PLANETS}

SKYBOX_RESTORE_DIMS = {
    "data/ad_astra/dimension_type/moon.json",
    "data/ad_astra/dimension_type/mercury.json",
    "data/ad_astra/dimension_type/earth_orbit.json",
    "data/ad_astra/dimension_type/moon_orbit.json",
    "data/ad_astra/dimension_type/mars_orbit.json",
    "data/ad_astra/dimension_type/venus_orbit.json",
    "data/ad_astra/dimension_type/mercury_orbit.json",
    "data/ad_astra/dimension_type/glacio_orbit.json",
}

DUPLICATE_TAG_FILES = {
    "data/ad_astra/tags/block/calorite_ores.json",
    "data/ad_astra/tags/block/desh_ores.json",
    "data/ad_astra/tags/block/destroyed_in_space.json",
    "data/ad_astra/tags/block/ice_shard_ores.json",
    "data/ad_astra/tags/block/ostrum_ores.json",
    "data/ad_astra/tags/item/calorite_ores.json",
    "data/ad_astra/tags/item/desh_ores.json",
    "data/ad_astra/tags/item/destroyed_in_space.json",
    "data/ad_astra/tags/item/ice_shard_ores.json",
    "data/ad_astra/tags/item/ostrum_ores.json",
    "data/c/tags/block/ores.json",
    "data/c/tags/item/ores.json",
    "data/minecraft/tags/block/needs_iron_tool.json",
    "data/minecraft/tags/item/wooden_doors.json",
    "data/minecraft/tags/item/wooden_fences.json",
    "data/minecraft/tags/item/wooden_trapdoors.json",
}


# Minimal deterministic NBT reader/writer supporting all standard tags (0..12)
def _read_nbt(buf: bytes):
    pos = 0

    def read_u8() -> int:
        nonlocal pos
        v = buf[pos]
        pos += 1
        return v

    def read_u16() -> int:
        nonlocal pos
        v = struct.unpack_from(">H", buf, pos)[0]
        pos += 2
        return v

    def read_i32() -> int:
        nonlocal pos
        v = struct.unpack_from(">i", buf, pos)[0]
        pos += 4
        return v

    def read_str() -> str:
        nonlocal pos
        ln = read_u16()
        s = buf[pos : pos + ln].decode("utf-8")
        pos += ln
        return s

    def read_payload(tid: int):
        nonlocal pos
        if tid == 1:
            v = buf[pos : pos + 1]
            pos += 1
            return v
        if tid == 2:
            v = buf[pos : pos + 2]
            pos += 2
            return v
        if tid == 3:
            v = buf[pos : pos + 4]
            pos += 4
            return v
        if tid == 4:
            v = buf[pos : pos + 8]
            pos += 8
            return v
        if tid == 5:
            v = buf[pos : pos + 4]
            pos += 4
            return v
        if tid == 6:
            v = buf[pos : pos + 8]
            pos += 8
            return v
        if tid == 7:
            ln = read_i32()
            v = buf[pos : pos + ln]
            pos += ln
            return v
        if tid == 8:
            return read_str()
        if tid == 9:
            elem_tid = read_u8()
            ln = read_i32()
            return (elem_tid, [read_payload(elem_tid) for _ in range(ln)])
        if tid == 10:
            items = []
            while True:
                ctid = read_u8()
                if ctid == 0:
                    break
                cname = read_str()
                items.append((ctid, cname, read_payload(ctid)))
            return items
        if tid == 11:
            ln = read_i32()
            v = buf[pos : pos + ln * 4]
            pos += ln * 4
            return v
        if tid == 12:
            ln = read_i32()
            v = buf[pos : pos + ln * 8]
            pos += ln * 8
            return v
        raise ValueError(f"Unsupported NBT tag id: {tid}")

    root_tid = read_u8()
    root_name = read_str()
    root_val = read_payload(root_tid)
    if pos != len(buf):
        raise ValueError(f"Trailing NBT bytes: {pos} != {len(buf)}")
    return root_tid, root_name, root_val


def _write_nbt(root_tid: int, root_name: str, root_val) -> bytes:
    out = bytearray()

    def write_str(s: str) -> None:
        b = s.encode("utf-8")
        out.extend(struct.pack(">H", len(b)))
        out.extend(b)

    def write_payload(tid: int, val) -> None:
        if tid in (1, 2, 3, 4, 5, 6):
            out.extend(val)
        elif tid == 7:
            out.extend(struct.pack(">i", len(val)))
            out.extend(val)
        elif tid == 8:
            write_str(val)
        elif tid == 9:
            elem_tid, elems = val
            out.append(elem_tid)
            out.extend(struct.pack(">i", len(elems)))
            for e in elems:
                write_payload(elem_tid, e)
        elif tid == 10:
            for ctid, cname, cval in val:
                out.append(ctid)
                write_str(cname)
                write_payload(ctid, cval)
            out.append(0)
        elif tid == 11:
            out.extend(struct.pack(">i", len(val) // 4))
            out.extend(val)
        elif tid == 12:
            out.extend(struct.pack(">i", len(val) // 8))
            out.extend(val)
        else:
            raise ValueError(f"Unsupported NBT tag id: {tid}")

    out.append(root_tid)
    write_str(root_name)
    write_payload(root_tid, root_val)
    return bytes(out)


def _det_seed(entry: str, idx: int) -> bytes:
    digest = hashlib.sha256(f"oalgocraft:adastra:{entry}:{idx}".encode("utf-8")).digest()
    val = struct.unpack_from(">q", digest, 0)[0]
    if val == 0:
        val = 1
    return struct.pack(">q", val)


def _dump_json(obj) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _dump_json_sorted(obj) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def _replace_recipe_inputs(obj):
    changed = False
    if isinstance(obj, str):
        if obj in ITEM_TO_TAG:
            return ITEM_TO_TAG[obj], True
        return obj, False
    if isinstance(obj, list):
        out = []
        for x in obj:
            nx, c = _replace_recipe_inputs(x)
            out.append(nx)
            changed = changed or c
        return out, changed
    if isinstance(obj, dict):
        if "item" in obj and isinstance(obj["item"], str) and obj["item"] in ITEM_TO_TAG and len(obj) == 1:
            return {"tag": ITEM_TO_TAG[obj["item"]][1:]}, True
        out = {}
        for k, v in obj.items():
            if k == "result":
                out[k] = v
            else:
                nv, c = _replace_recipe_inputs(v)
                out[k] = nv
                changed = changed or c
        return out, changed
    return obj, False


def _patch_nbt_loot(raw_gz: bytes, entry: str, target_lt: str) -> tuple[bytes, int]:
    raw = gzip.decompress(raw_gz)
    rt, rn, rv = _read_nbt(raw)
    changed = 0

    def walk(tid: int, val):
        nonlocal changed
        if tid == 10:
            has_bad = any(ct == 8 and cn == "LootTable" and cv == "minecraft:loot" for ct, cn, cv in val)
            if has_bad:
                seed_bytes = _det_seed(entry, changed)
                changed += 1
                new_items = []
                for ct, cn, cv in val:
                    if ct == 8 and cn == "LootTable" and cv == "minecraft:loot":
                        new_items.append((8, "LootTable", target_lt))
                    elif ct == 4 and cn == "LootTableSeed":
                        new_items.append((4, "LootTableSeed", seed_bytes))
                    else:
                        new_items.append((ct, cn, walk(ct, cv)))
                return new_items
            return [(ct, cn, walk(ct, cv)) for ct, cn, cv in val]
        if tid == 9:
            et, elems = val
            return (et, [walk(et, e) for e in elems])
        return val

    nv = walk(rt, rv)
    if changed == 0:
        return raw_gz, 0
    return gzip.compress(_write_nbt(rt, rn, nv), compresslevel=9, mtime=0), changed


def _patch_nbt_spawner(raw_gz: bytes) -> tuple[bytes, int]:
    raw = gzip.decompress(raw_gz)
    rt, rn, rv = _read_nbt(raw)
    changed = 0

    def walk(tid: int, val):
        nonlocal changed
        if tid == 10:
            new_items = []
            for ct, cn, cv in val:
                if ct == 8 and cn == "id" and cv == "beyond_earth:corrupted_lunarian":
                    changed += 1
                    new_items.append((8, "id", "ad_astra:corrupted_lunarian"))
                else:
                    new_items.append((ct, cn, walk(ct, cv)))
            return new_items
        if tid == 9:
            et, elems = val
            return (et, [walk(et, e) for e in elems])
        return val

    nv = walk(rt, rv)
    if changed == 0:
        return raw_gz, 0
    return gzip.compress(_write_nbt(rt, rn, nv), compresslevel=9, mtime=0), changed


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fix_book_entry(entry: dict, old: str, new: str) -> bool:
    """Remove the hammer from a page list of the guide book. Returns whether anything changed."""
    pages = [page for page in entry["pages"] if page.get("recipe") != "ad_astra:hammer"]
    changed = len(pages) != len(entry["pages"])
    for page in pages:
        if old in page.get("text", ""):
            page["text"] = page["text"].replace(old, new)
            changed = True
    entry["pages"] = pages
    return changed


def _check_languages(english: set[str], italian: set[str], kubejs_english: set[str]) -> None:
    """Both languages need the same texts. KubeJS adds English ones, which the jar does not need."""
    without_italian = sorted(english - italian)
    without_english = sorted(italian - english - kubejs_english)
    if without_italian or without_english:
        raise RuntimeError(f"EN/IT key mismatch: only English {without_italian[:5]}, only Italian {without_english[:5]}")


def _verify_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "r") as z:
        bad = z.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP corrupt entry: {bad}")
        for info in z.infolist():
            if info.filename.startswith("META-INF/jarjar/") or info.filename.startswith("META-INF/jars/"):
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JAR not ZIP_STORED: {info.filename}")


def process_jar(jar_path: Path, apply: bool) -> tuple[int, dict[str, int]]:
    en_patch = json.loads(EN_PATCH_PATH.read_text(encoding="utf-8"))
    it_lang_bytes = IT_LANG_PATH.read_bytes().replace(b"\r\n", b"\n")
    it_lang_obj = json.loads(it_lang_bytes.decode("utf-8"))
    counts = {
        "create_time": 0,
        "recipe_tags": 0,
        "dedup_tags": 0,
        "radio_faces": 0,
        "shimmer": 0,
        "orphan_mcmeta": 0,
        "en_us": 0,
        "it_it": 0,
        "loot_nbt": 0,
        "spawner_nbt": 0,
        "skybox_restore": 0,
        "globe_particle": 0,
        "globe_stand": 0,
        "book": 0,
    }

    with zipfile.ZipFile(jar_path, "r") as zin:
        names = zin.namelist()
        name_set = set(names)
        updates: dict[str, bytes] = {}
        removals: set[str] = set()

        for name in names:
            if name == ORPHAN_MCMETA:
                removals.add(name)
                counts["orphan_mcmeta"] += 1
                continue

            if name.startswith("data/create/recipe/") and name.endswith(".json"):
                raw = zin.read(name)
                d = json.loads(raw.decode("utf-8"))
                if "processingTime" in d:
                    nd = {}
                    for k, v in d.items():
                        nd["processing_time" if k == "processingTime" else k] = v
                    updates[name] = _dump_json(nd)
                    counts["create_time"] += 1
                continue

            if name.startswith("data/ad_astra/recipe/") and name.endswith(".json"):
                d = json.loads(zin.read(name).decode("utf-8"))
                nd, ch = _replace_recipe_inputs(d)
                if ch:
                    updates[name] = _dump_json(nd)
                    counts["recipe_tags"] += 1
                continue

            if name in DUPLICATE_TAG_FILES:
                d = json.loads(zin.read(name).decode("utf-8"))
                vals = d.get("values", [])
                seen = set()
                dedup = []
                for v in vals:
                    k = json.dumps(v, sort_keys=True)
                    if k not in seen:
                        seen.add(k)
                        dedup.append(v)
                if len(dedup) != len(vals):
                    d["values"] = dedup
                    updates[name] = _dump_json(d)
                    counts["dedup_tags"] += 1
                continue

            if name in ("assets/ad_astra/models/block/radio.json", "assets/ad_astra/models/block/radio_45.json"):
                d = json.loads(zin.read(name).decode("utf-8"))
                faces = d["elements"][1]["faces"]
                bad_keys = [fk for fk, fv in faces.items() if fv.get("texture") == "#missing"]
                if bad_keys:
                    for fk in bad_keys:
                        del faces[fk]
                    updates[name] = _dump_json(d)
                    counts["radio_faces"] += len(bad_keys)
                continue

            if name in (
                "assets/ad_astra/models/block/earth_globe_cube.json",
                "assets/ad_astra/models/block/moon_globe_cube.json",
                "assets/ad_astra/models/block/mars_globe_cube.json",
                "assets/ad_astra/models/block/venus_globe_cube.json",
                "assets/ad_astra/models/block/mercury_globe_cube.json",
                "assets/ad_astra/models/block/glacio_globe_cube.json",
            ):
                d = json.loads(zin.read(name).decode("utf-8"))
                textures = d.get("textures", {})
                if "0" in textures and "particle" not in textures:
                    textures["particle"] = textures["0"]
                    d["textures"] = textures
                    updates[name] = _dump_json(d)
                    counts["globe_particle"] += 1
                continue

            if name == "assets/ad_astra/shimmer.json":
                d = json.loads(zin.read(name).decode("utf-8"))
                ch = False
                for lb in d.get("LightBlock", []):
                    if lb.get("block") == "ad_astra:glowing_calorite_pillar" and lb.get("radius") == 129:
                        lb["radius"] = 12
                        ch = True
                if ch:
                    updates[name] = _dump_json(d)
                    counts["shimmer"] += 1
                continue

            if name == EN_LANG_ENTRY:
                d = json.loads(zin.read(name).decode("utf-8"))
                ch = False
                for k, v in en_patch.items():
                    if d.get(k) != v:
                        d[k] = v
                        ch = True
                if ch:
                    updates[name] = _dump_json_sorted(d)
                    counts["en_us"] += 1
                continue

            if name == IT_LANG_ENTRY:
                cur = zin.read(name)
                if cur != it_lang_bytes:
                    updates[name] = it_lang_bytes
                    counts["it_it"] += 1
                continue

            if name in BOOK_SENTENCES:
                d = json.loads(zin.read(name).decode("utf-8"))
                if _fix_book_entry(d, *BOOK_SENTENCES[name]):
                    updates[name] = _dump_json(d)
                    counts["book"] += 1
                continue

            if name in LOOT_REMAP:
                nb, ch = _patch_nbt_loot(zin.read(name), name, LOOT_REMAP[name])
                if ch:
                    updates[name] = nb
                    counts["loot_nbt"] += ch
                continue

            if name == SPAWNER_NBT:
                nb, ch = _patch_nbt_spawner(zin.read(name))
                if ch:
                    updates[name] = nb
                    counts["spawner_nbt"] += ch
                continue

            if name in SKYBOX_RESTORE_DIMS:
                d = json.loads(zin.read(name).decode("utf-8"))
                if d.get("skybox") == "none":
                    del d["skybox"]
                    updates[name] = _dump_json_sorted(d)
                    counts["skybox_restore"] += 1
                continue

            if name in GLOBE_BLOCKSTATES:
                planet = GLOBE_BLOCKSTATES[name]
                d = json.loads(zin.read(name).decode("utf-8"))
                target_model = f"ad_astra:block/{planet}_globe_stand"
                ch = False
                for variant in d.get("variants", {}).values():
                    if isinstance(variant, dict) and variant.get("model") != target_model:
                        variant["model"] = target_model
                        ch = True
                if ch:
                    updates[name] = _dump_json(d)
                    counts["globe_stand"] += 1
                continue

        if "assets/ad_astra/models/block/globe.json" in name_set:
            globe_base = json.loads(zin.read("assets/ad_astra/models/block/globe.json").decode("utf-8"))
            stand_obj = dict(globe_base)
            stand_obj["elements"] = globe_base.get("elements", [])[:3]
            stand_bytes = _dump_json(stand_obj)
            if GLOBE_STAND_MODEL not in name_set or zin.read(GLOBE_STAND_MODEL) != stand_bytes:
                updates[GLOBE_STAND_MODEL] = stand_bytes
                counts["globe_stand"] += 1
            for planet in GLOBE_PLANETS:
                stand_entry = f"assets/ad_astra/models/block/{planet}_globe_stand.json"
                tex = f"ad_astra:block/globe/{planet}_globe"
                model_bytes = _dump_json({
                    "parent": "ad_astra:block/globe_stand",
                    "textures": {"0": tex, "particle": tex},
                })
                if stand_entry not in name_set or zin.read(stand_entry) != model_bytes:
                    updates[stand_entry] = model_bytes
                    counts["globe_stand"] += 1

        if IT_LANG_ENTRY not in name_set:
            updates[IT_LANG_ENTRY] = it_lang_bytes
            counts["it_it"] += 1

        # Sanity: EN/IT parity, also when only the Italian file changed
        if EN_LANG_ENTRY in updates or IT_LANG_ENTRY in updates:
            en_final = json.loads((updates.get(EN_LANG_ENTRY) or zin.read(EN_LANG_ENTRY)).decode("utf-8"))
            kubejs_en = {}
            if KUBEJS_EN_LANG_PATH.is_file():
                kubejs_en = json.loads(KUBEJS_EN_LANG_PATH.read_text(encoding="utf-8"))
            _check_languages(set(en_final), set(it_lang_obj), set(kubejs_en))

        total_changes = sum(counts.values())
        if not apply or total_changes == 0:
            return total_changes, counts

        tmp_fd, tmp_name = tempfile.mkstemp(prefix="adastra_assets_", suffix=".jar", dir=str(jar_path.parent))
        os.close(tmp_fd)
        tmp_path = Path(tmp_name)
        try:
            with zipfile.ZipFile(tmp_path, "w") as zout:
                written = set()
                for info in zin.infolist():
                    if info.filename in removals:
                        continue
                    data = updates.get(info.filename, zin.read(info.filename))
                    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    zi.compress_type = info.compress_type
                    zi.external_attr = info.external_attr
                    zout.writestr(zi, data)
                    written.add(info.filename)
                for extra_name in sorted(set(updates) - written):
                    zi = zipfile.ZipInfo(extra_name, date_time=FIXED_ZIP_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[extra_name])
            _verify_zip(tmp_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink()
            raise
    os.replace(tmp_path, jar_path)

    return total_changes, counts


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="adastra_p1_test_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        c0, d0 = process_jar(a, apply=False)
        c1, d1 = process_jar(a, apply=True)
        chk, _ = process_jar(a, apply=False)
        sha_a1 = _sha256(a)
        c2, _ = process_jar(a, apply=True)
        sha_a2 = _sha256(a)

        process_jar(b, apply=True)
        sha_b = _sha256(b)

        # Negative test: corrupt a random asset file inside a copy to verify patcher handles clean fail
        neg_ok = False
        neg = tdir / "neg.jar"
        with zipfile.ZipFile(a, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                data = b"{not-json" if info.filename == "assets/ad_astra/shimmer.json" else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zout.writestr(zi, data)
        try:
            process_jar(neg, apply=False)
        except ValueError:
            neg_ok = True

        _verify_zip(a)
        idem = (chk == 0 and c2 == 0 and sha_a1 == sha_a2)
        det = (sha_a1 == sha_b)
        print(f"SELF_TEST r0={c0} r1={c1} chk={chk} r2={c2} IDEM={idem} DET={det} NEG={neg_ok} testzip=None bad_jij=0")
        print(f"COUNTS={d1}")
        print(f"SHA_TEST={sha_a1}")
        return 0 if (c1 > 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--jar", dest="jar_opt", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar = Path(args.jar_opt or args.jar)

    if args.self_test:
        return run_self_test(jar)
    if args.apply:
        total, counts = process_jar(jar, apply=True)
        status = "PATCHED" if total > 0 else "ALREADY_PATCHED"
        print(f"{status} total={total} counts={counts} sha256={_sha256(jar)}")
        return 0
    total, counts = process_jar(jar, apply=False)
    status = "PATCHED" if total == 0 else "UNPATCHED"
    print(f"{status} pending={total} counts={counts}")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
