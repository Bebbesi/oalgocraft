#!/usr/bin/env python3
"""p3f: magenta / untinted creative-inventory items on MC 26.4 (data-only, 7 jars).

Background (MC 26.4): an item renders from ``assets/<ns>/items/<id>.json``. Missing ones are
synthesized at runtime by oalgocraft-core ``FallbackItemDefinitionPack`` as
``{"model":{"type":"minecraft:model","model":"<ns>:item/<id>"}}`` (else ``<ns>:block/<id>``):
no ``tints`` and nothing at all when neither model exists. ``ItemColor`` handlers are gone in 26.x;
colours must be ``tints`` in the item definition (``tints[i]`` colours faces with ``tintindex`` i).

Fixes (every added file is only written when absent, so upstream assets always win):
  1. mekanism_lasers: ``laser_configurator`` has no model at all ("Missing item model for location").
     -> items + models/item using Mekanism's ``mekanism:item/configurator_config`` sprite.
  2. FluxNetworks: ``{basic,herculean,gargantuan}_flux_storage`` item models parent
     ``builtin/entity`` (gone in 26.x, BEWLR ``FluxStorageItemRenderer`` is an empty stub)
     -> items pointing at the textured block models. Storages, ``flux_controller`` and
     ``flux_configurator`` also get FluxColorHandler's no-network colour 0xB2B2B2 on tintindex 1.
  3. MoreMekanismProcessing: ClientHandler (CommonItemColor registration) was emptied by the port,
     so all 245 grey-base items render grey -> items with ``minecraft:constant`` tint on layer 0
     = ``MaterialType`` default colour (CommonItemColor: index 0 -> 0xFF000000|colour, others -1).
  4. deep_aether: ``mimic_eye``/``sentry_alarm``/``magnetic_staff``/``magnetic_cog`` (Aether
     Genesis flawless drops) ship no assets -> the mod's own ``deep_aether:item/placeholder``.
  5. ntgl: 12 example items ship no assets -> its attachment slot icons (copied from
     ``textures/gui/icons`` to ``textures/item/attachment`` so they land on the items atlas),
     ``item/chassis`` (unused frame sprite), ``item/grenade``, ``item/round50``, vanilla bundle.
  6. pointblank: ``ammodefault`` (internal default ammo pool, no assets) -> vanilla barrier icon
     (its own 2D ammo PNGs are GeckoLib UV sheets filtered off the items atlas by p1).
  7. railways: ``models/block/empty.json`` (Flywheel PartialModel) lacks ``particle``
     ("Missing texture references in model railways:block/empty") -> ``minecraft:block/rail``.

Usage:
  python -B patch_swarm_p3f_item_textures_26_4.py --check <mods_dir_or_jar>...
  python -B patch_swarm_p3f_item_textures_26_4.py --apply <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)


def dump(obj) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def argb(rgb: int) -> int:
    """0xFFrrggbb as the signed int Mekanism's datagen writes for minecraft:constant."""
    v = 0xFF000000 | rgb
    return v - (1 << 32)


def item_def(model: str, tints: list[int] | None = None) -> bytes:
    m = {"type": "minecraft:model", "model": model}
    if tints is not None:
        m["tints"] = [{"type": "minecraft:constant", "value": t} for t in tints]
    return dump({"model": m})


def generated(layer0: str, parent: str = "minecraft:item/generated") -> bytes:
    return dump({"parent": parent, "textures": {"layer0": layer0}})


class Need(Exception):
    pass


def need(z: zipfile.ZipFile, path: str) -> bytes:
    try:
        return z.read(path)
    except KeyError:
        raise Need(f"expected entry missing: {path}") from None


# --- 1. mekanism_lasers --------------------------------------------------------------------
def plan_lasers(z):
    ns = "assets/mekanism_lasers"
    return {
        f"{ns}/items/laser_configurator.json": item_def("mekanism_lasers:item/laser_configurator"),
        f"{ns}/models/item/laser_configurator.json": generated("mekanism:item/configurator_config", "minecraft:item/handheld"),
    }


# --- 2. FluxNetworks -----------------------------------------------------------------------
FLUX_DEFAULT_RGB = 0xB2B2B2  # FluxColorHandler.getColorForItem fallback (ldc 11711154)


def plan_flux(z):
    ns = "assets/fluxnetworks"
    tint = [-1, argb(FLUX_DEFAULT_RGB)]
    out = {}
    for s in ("basic", "herculean", "gargantuan"):
        need(z, f"{ns}/models/block/{s}_flux_storage.json")
        out[f"{ns}/items/{s}_flux_storage.json"] = item_def(f"fluxnetworks:block/{s}_flux_storage", tint)
    for i in ("flux_controller", "flux_configurator"):
        need(z, f"{ns}/models/item/{i}.json")
        out[f"{ns}/items/{i}.json"] = item_def(f"fluxnetworks:item/{i}", tint)
    return out


# --- 3. MoreMekanismProcessing ------------------------------------------------------------
MMP_COLORS = {  # MaterialType.<clinit> MaterialTypeBuilder(baseName).color(int)
    "aluminum": 0xA0C4D8, "amethyst": 0xCC33CC, "antimony": 0xC5C5D6, "apatite": 0x3595B2,
    "azure_silver": 0xCE9CF3, "bismuth": 0xE8D8E8, "boron": 0x7C7C7C, "bort": 0x7495AF,
    "cinnabar": 0x990F0F, "cobalt": 0x1E66BF, "crimson_iron": 0xF44770, "desh": 0xFF9F51,
    "dilithium": 0xD8C4C4, "draconium": 0xA351CC, "electrotine": 0x0CB4F8, "green_sapphire": 0x33CC33,
    "iridium": 0xD8D8C4, "lithium": 0x808080, "magnesium": 0xE7B9E5, "nickel": 0xE5E09E,
    "niter": 0xB8AFAF, "peridot": 0x66FF66, "platinum": 0xA0F0FF, "ruby": 0xCC3333,
    "sapphire": 0x3333CC, "ostrum": 0x9F616F, "calorite": 0xC44249, "silver": 0xD8E4ED,
    "sulfur": 0xD8CC51, "titanium": 0x405060, "tungsten": 0x333333, "thorium": 0x2E2E2E,
    "zinc": 0xCCCC8E, "palladium": 0xB4C9C9, "coal": 0x2D2D2D, "lapis": 0x2C69C8,
    "diamond": 0x49EAD6, "redstone": 0xFF0000, "emerald": 0x17DA61, "quartz": 0xEBE3DB,
}
MMP_PREFIXES = ("dirty_dust_", "clump_", "crystal_", "dust_", "shard_", "gem_")
MMP_SUFFIXES = ("_ingot", "_nugget")


def mmp_material(item: str) -> str | None:
    for p in MMP_PREFIXES:
        if item.startswith(p):
            return item[len(p):]
    for s in MMP_SUFFIXES:
        if item.endswith(s):
            return item[: -len(s)]
    return None


def plan_mmp(z):
    cls = need(z, "gisellevonbingen/mmp/common/material/MaterialType.class")
    for name, rgb in MMP_COLORS.items():  # colours/basenames must still be what we derived them from
        if b"\x03" + struct.pack(">i", rgb) not in cls or name.encode() not in cls:
            raise Need(f"MaterialType.class no longer has {name}=0x{rgb:06X}; re-derive MMP_COLORS")
    pre = "assets/moremekanismprocessing/models/item/"
    out = {}
    for n in sorted(z.namelist()):
        if not (n.startswith(pre) and n.endswith(".json")) or "/" in n[len(pre):]:
            continue
        item = n[len(pre):-5]
        mat = mmp_material(item)
        if mat not in MMP_COLORS:
            raise Need(f"cannot map MMP item {item} to a material")
        out[f"assets/moremekanismprocessing/items/{item}.json"] = item_def(
            f"moremekanismprocessing:item/{item}", [argb(MMP_COLORS[mat])])
    if len(out) != 245:
        raise Need(f"expected 245 MMP item models, found {len(out)}")
    return out


# --- 4. deep_aether ------------------------------------------------------------------------
def plan_deep_aether(z):
    ns = "assets/deep_aether"
    need(z, f"{ns}/textures/item/placeholder.png")
    out = {}
    for i in ("mimic_eye", "sentry_alarm", "magnetic_staff", "magnetic_cog"):
        out[f"{ns}/items/{i}.json"] = item_def(f"deep_aether:item/{i}")
        out[f"{ns}/models/item/{i}.json"] = generated("deep_aether:item/placeholder")
    return out


# --- 5. ntgl -------------------------------------------------------------------------------
NTGL_ICONS = ("stock", "grip", "magazine", "scope")
NTGL_ITEMS = {
    "weighted_stock": "ntgl:item/attachment/stock", "tactical_stock": "ntgl:item/attachment/stock",
    "light_stock": "ntgl:item/attachment/stock", "light_grip": "ntgl:item/attachment/grip",
    "extended_magazine": "ntgl:item/attachment/magazine", "drum_magazine": "ntgl:item/attachment/magazine",
    "holographic_sight": "ntgl:item/attachment/scope", "collimator_sight": "ntgl:item/attachment/scope",
    "frame_item": "ntgl:item/chassis", "grenade_old": "ntgl:item/grenade",
    "steel_ball": "ntgl:item/round50", "ammo_box": "minecraft:item/bundle",
}


def plan_ntgl(z):
    ns = "assets/ntgl"
    out = {f"{ns}/textures/item/attachment/{i}.png": need(z, f"{ns}/textures/gui/icons/{i}.png") for i in NTGL_ICONS}
    for item, sprite in NTGL_ITEMS.items():
        if sprite.startswith("ntgl:") and "/attachment/" not in sprite:
            need(z, f"{ns}/textures/{sprite[5:]}.png")
        out[f"{ns}/items/{item}.json"] = item_def(f"ntgl:item/{item}")
        out[f"{ns}/models/item/{item}.json"] = generated(sprite)
    return out


# --- 6. pointblank -------------------------------------------------------------------------
def plan_pointblank(z):
    need(z, "data/pointblank/items/ammodefault.json")
    return {"assets/pointblank/items/ammodefault.json": item_def("minecraft:item/barrier")}


# --- 7. railways ---------------------------------------------------------------------------
def plan_railways(z):
    path = "assets/railways/models/block/empty.json"
    m = json.loads(need(z, path).decode("utf-8-sig"))
    tex = m.get("textures") or {}
    if "particle" in tex:
        return {}
    m["textures"] = {**tex, "particle": "minecraft:block/rail"}
    return {path: dump(m)}


PLANS = {
    "mekanism_lasers-1.1.10.3-c-prerelease.jar": (plan_lasers, False),
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar": (plan_flux, False),
    "MoreMekanismProcessing-26.4-6.8.jar": (plan_mmp, False),
    "deep_aether-26.4-1.1.5.1.jar": (plan_deep_aether, False),
    "ntgl-26.4-3.1.8.jar": (plan_ntgl, False),
    "pointblank-neoforge-26.4-2.2.0.jar": (plan_pointblank, False),
    "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar": (plan_railways, True),  # True: may replace an entry
}


def pending_changes(jar: Path) -> dict[str, bytes]:
    plan_fn, may_replace = PLANS[jar.name]
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        plan = plan_fn(z)
        out = {}
        for path, data in plan.items():
            if path in names and not may_replace:
                continue  # never overwrite an asset the jar already ships (ours or upstream)
            if path in names and z.read(path) == data:
                continue
            out[path] = data
    for path, data in out.items():  # self-check: every JSON we write parses
        if path.endswith(".json"):
            json.loads(data)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3f_tex_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            for path in sorted(set(changes) - seen):
                zi = zipfile.ZipInfo(path, date_time=ENTRY_TIME)
                zi.external_attr = 0o644 << 16
                put(zout, zi, changes[path], zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in PLANS:
            out.append(p)
        elif p.is_dir():
            out.extend(p / n for n in PLANS if (p / n).is_file())
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: none of {sorted(PLANS)} found in {args.targets}", file=sys.stderr)
        return 2
    rc = 0
    for jar in jars:
        try:
            changes = pending_changes(jar)
            if not changes:
                print(f"ALREADY_PATCHED: {jar}")
            elif args.check:
                print(f"UNPATCHED: {jar} ({len(changes)} entries pending)")
                rc = max(rc, 1)
            else:
                write_jar(jar, changes)
                if pending_changes(jar):
                    raise RuntimeError("still pending after apply")
                print(f"PATCHED: {jar} ({len(changes)} entries)")
        except Exception as exc:
            print(f"ERROR: {jar}: {exc}", file=sys.stderr)
            rc = 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
