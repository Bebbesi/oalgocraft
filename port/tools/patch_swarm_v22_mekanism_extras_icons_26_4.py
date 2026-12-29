#!/usr/bin/env python3
"""Idempotent asset/model patcher for Mekanism-Suite-26.4.jar icon & transmitter fixes.

Fixes eight MC 26.4 / NeoForge 26.4 asset regressions across Mekanism-Suite:
  1. Mekanism Extras upgrades (3 textures):
     Mekanism 10.8.0's ComponentItemModel resolves upgrade textures at
     `assets/<ns>/textures/item/upgrade/<id>.png`, while Mekanism Extras only
     shipped legacy 1.21 flat paths `assets/mekanism_extras/textures/item/upgrade_<id>.png`.
     Copies `upgrade_{creative,ionic_membrane,stack}.png` into `textures/item/upgrade/`.
  2. Mekanism Extras transmitter item models (20 JSONs):
     All 20 `{absolute,supreme,cosmic,infinite}_{universal_cable,pressurized_tube,
     thermodynamic_conductor,mechanical_pipe,logistical_transporter}` item models
     omitted base Mekanism's 24-group `"visibility"` map (`*NONE: true`,
     `*NORMAL/*PULL/*PUSH: false`), causing NeoForge ObjGeometry.bake to render
     all 24 overlapping OBJ sub-parts at once.
  3. Mekanism Extras transmitter blockstates (20 JSONs):
     All 20 transmitter blockstates omitted `"type": "mekanism:special/transmitter"`
     (and `"glass": "mekanism:block/transmitter/large/logistical_transporter/transporter_glass"`
     on the 4 logistical transporters), breaking in-world dynamic connections.
  4. Obsolete MC 1.21 `"parent": "builtin/entity"` references (9 JSONs):
     Removes `"parent": "builtin/entity"` from the 8 Mekanism Extras
     `*_energy_cube` / `*_fluid_tank` item models (matching base Mekanism 26.4)
     and `mekanism_turrets:block/gecko_block`, eliminating MC 26.4 ModelDiscovery
     missing-model warnings.
  5. Mekanism Lasers MC 26.4 item definitions (21 JSONs):
     Adds missing `assets/mekanism_lasers/items/<id>.json` for all 21 registered
     items/blocks whose `models/item/<id>.json` already exist.
  6. Mekanistic Routers MC 26.4 item definitions (4 JSONs):
     Adds missing `assets/mekanisticrouters/items/<id>.json` for all 4 registered
     items using `modularrouters:module_tint` on layer1 to match Modular Routers 26.4.
  7. Mekanism Extras transmitter GUI decorator sprites (12 textures):
     Mekanism 10.8's TransmitterTypeDecorator calls GuiGraphicsExtractor.blitSprite
     with `mekanism:transmitter_icon/<path>`, resolving to
     `assets/mekanism/textures/gui/sprites/transmitter_icon/<path>.png` on the GUI
     atlas. Mekanism Extras shipped those 12 badges at legacy
     `assets/mekanism/gui/icons/<path>.png`, causing AtlasIds.GUI to silently return
     an opaque 16x16 magenta/black missingno sprite over every cable, pressurized
     tube, and thermodynamic conductor slot in JEI, inventory, and hotbar.
     Copies all 12 badges into `assets/mekanism/textures/gui/sprites/transmitter_icon/`.
  8. Mekanism More Machine GUI textures missing `textures/` prefix (6 textures):
     ConnectListButton, GuiWirelessChargingStation, and GuiWirelessTransmissionStation
     resolve `mekanism:textures/gui/{button,gauge,switch}/*.png`, while the bundled
     files sat at `assets/mekanism/gui/{button,gauge,switch}/*.png`.
     Copies all 6 PNGs into `assets/mekanism/textures/gui/`.

Preserves all existing classes and prior Mekanism-Suite patches untouched.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

FIXED_DT = (1980, 1, 1, 0, 0, 0)
SIG_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")

UPGRADE_NAMES = ("creative", "ionic_membrane", "stack")

TRANSMITTER_TIERS = ("absolute", "supreme", "cosmic", "infinite")
TRANSMITTER_SPECS: Tuple[Tuple[str, str, bool], ...] = (
    ("small", "universal_cable", False),
    ("small", "pressurized_tube", False),
    ("small", "thermodynamic_conductor", False),
    ("large", "mechanical_pipe", False),
    ("large", "logistical_transporter", True),
)

TRANSMITTER_VISIBILITY: Dict[str, bool] = {
    "downNONE": True,
    "downNORMAL": False,
    "downPULL": False,
    "downPUSH": False,
    "eastNONE": True,
    "eastNORMAL": False,
    "eastPULL": False,
    "eastPUSH": False,
    "northNONE": True,
    "northNORMAL": False,
    "northPULL": False,
    "northPUSH": False,
    "southNONE": True,
    "southNORMAL": False,
    "southPULL": False,
    "southPUSH": False,
    "upNONE": True,
    "upNORMAL": False,
    "upPULL": False,
    "upPUSH": False,
    "westNONE": True,
    "westNORMAL": False,
    "westPULL": False,
    "westPUSH": False,
}

TRANSPORTER_GLASS_MODEL = (
    "mekanism:block/transmitter/large/logistical_transporter/transporter_glass"
)

BUILTIN_ENTITY_MODELS: Tuple[str, ...] = (
    "assets/mekanism_extras/models/item/absolute_energy_cube.json",
    "assets/mekanism_extras/models/item/supreme_energy_cube.json",
    "assets/mekanism_extras/models/item/cosmic_energy_cube.json",
    "assets/mekanism_extras/models/item/infinite_energy_cube.json",
    "assets/mekanism_extras/models/item/absolute_fluid_tank.json",
    "assets/mekanism_extras/models/item/supreme_fluid_tank.json",
    "assets/mekanism_extras/models/item/cosmic_fluid_tank.json",
    "assets/mekanism_extras/models/item/infinite_fluid_tank.json",
    "assets/mekanism_turrets/models/block/gecko_block.json",
)

MEKANISM_LASERS_ITEMS: Tuple[str, ...] = (
    "advanced_laser",
    "advanced_toggleable_laser",
    "basic_laser",
    "basic_toggleable_laser",
    "creative_laser",
    "creative_toggleable_laser",
    "elite_laser",
    "elite_toggleable_laser",
    "energized_fence",
    "energy_storage_casing",
    "energy_storage_cell",
    "energy_storage_port",
    "energy_transformer",
    "interface_block",
    "laser_splitter",
    "laser_stopper",
    "odecm",
    "ore_generator",
    "remote_control",
    "ultimate_laser",
    "ultimate_toggleable_laser",
)

MEKANISTIC_ROUTERS_ITEMS: Tuple[str, ...] = (
    "chemical_module_mk1",
    "chemical_module_mk2",
    "chemical_refill_module",
    "chemical_upgrade",
)

TRANSMITTER_ICON_KINDS: Tuple[str, ...] = (
    "universal_cable",
    "pressurized_tube",
    "thermodynamic_conductor",
)

MEKMM_GUI_TEXTURES: Tuple[str, ...] = (
    "button/config.png",
    "button/lists_holder.png",
    "gauge/tiny.png",
    "switch/curios.png",
    "switch/equips.png",
    "switch/inventory.png",
)

REQUIRED_ANCHORS: Tuple[str, ...] = (
    "assets/mekanism_extras/textures/item/upgrade_creative.png",
    "assets/mekanism_extras/textures/item/upgrade_ionic_membrane.png",
    "assets/mekanism_extras/textures/item/upgrade_stack.png",
    "assets/mekanism_extras/models/item/absolute_universal_cable.json",
    "assets/mekanism_extras/blockstates/absolute_universal_cable.json",
    "assets/mekanism_lasers/models/item/basic_laser.json",
    "assets/mekanisticrouters/models/item/chemical_module_mk1.json",
    "assets/mekanism/gui/icons/cosmic_universal_cable.png",
    "assets/mekanism/gui/button/lists_holder.png",
)


def _encode_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _is_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return any(upper.endswith(suf) for suf in SIG_SUFFIXES)


def _is_nested_jar(name: str) -> bool:
    return (
        name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")
    ) and name.endswith(".jar")


def _compute_updates(zf: zipfile.ZipFile) -> Tuple[Dict[str, bytes], List[str]]:
    names = set(zf.namelist())
    missing_anchors = [a for a in REQUIRED_ANCHORS if a not in names]
    if missing_anchors:
        raise ValueError(
            f"Not a valid Mekanism-Suite-26.4.jar (missing anchors: {missing_anchors[:3]})"
        )

    updates: Dict[str, bytes] = {}
    pending_reasons: List[str] = []

    # 1. Copy 3 Mekanism Extras upgrade PNGs into textures/item/upgrade/*.png
    for upg in UPGRADE_NAMES:
        src = f"assets/mekanism_extras/textures/item/upgrade_{upg}.png"
        dst = f"assets/mekanism_extras/textures/item/upgrade/{upg}.png"
        src_bytes = zf.read(src)
        if dst not in names or zf.read(dst) != src_bytes:
            updates[dst] = src_bytes
            pending_reasons.append(f"upgrade_tex:{dst}")

    # 2 & 3. Fix 20 Mekanism Extras transmitter item models + blockstates
    for size, kind, has_glass in TRANSMITTER_SPECS:
        for tier in TRANSMITTER_TIERS:
            item_id = f"{tier}_{kind}"
            block_model = f"mekanism_extras:block/transmitter/{size}/{kind}/{tier}"

            # 2a. Item model visibility
            mi_path = f"assets/mekanism_extras/models/item/{item_id}.json"
            if mi_path not in names:
                raise ValueError(f"Missing expected transmitter item model: {mi_path}")
            mi_data = json.loads(zf.read(mi_path).decode("utf-8"))
            if (
                mi_data.get("parent") != block_model
                or mi_data.get("visibility") != TRANSMITTER_VISIBILITY
            ):
                new_mi = {
                    "parent": block_model,
                    "visibility": TRANSMITTER_VISIBILITY,
                }
                updates[mi_path] = _encode_json(new_mi)
                pending_reasons.append(f"transmitter_item:{mi_path}")

            # 2b. Blockstate special/transmitter type (+ glass for logistical_transporter)
            bs_path = f"assets/mekanism_extras/blockstates/{item_id}.json"
            if bs_path not in names:
                raise ValueError(f"Missing expected transmitter blockstate: {bs_path}")
            bs_data = json.loads(zf.read(bs_path).decode("utf-8"))
            variant: Dict[str, object] = {
                "model": block_model,
                "type": "mekanism:special/transmitter",
            }
            if has_glass:
                variant["glass"] = TRANSPORTER_GLASS_MODEL
            expected_bs = {"variants": {"": variant}}
            if bs_data != expected_bs:
                updates[bs_path] = _encode_json(expected_bs)
                pending_reasons.append(f"transmitter_bs:{bs_path}")

    # 4. Strip obsolete "parent": "builtin/entity" from 9 models
    for model_path in BUILTIN_ENTITY_MODELS:
        if model_path not in names:
            raise ValueError(f"Missing expected model: {model_path}")
        data = json.loads(zf.read(model_path).decode("utf-8"))
        if data.get("parent") in ("builtin/entity", "minecraft:builtin/entity"):
            new_data = {k: v for k, v in data.items() if k != "parent"}
            updates[model_path] = _encode_json(new_data)
            pending_reasons.append(f"builtin_entity:{model_path}")

    # 5. Add 21 missing mekanism_lasers MC 26.4 items/*.json definitions
    for item_id in MEKANISM_LASERS_ITEMS:
        model_check = f"assets/mekanism_lasers/models/item/{item_id}.json"
        if model_check not in names:
            raise ValueError(f"Missing expected mekanism_lasers item model: {model_check}")
        it_path = f"assets/mekanism_lasers/items/{item_id}.json"
        expected_it = {
            "model": {
                "model": f"mekanism_lasers:item/{item_id}",
                "type": "minecraft:model",
            }
        }
        cur_ok = False
        if it_path in names:
            try:
                cur_ok = json.loads(zf.read(it_path).decode("utf-8")) == expected_it
            except (UnicodeDecodeError, json.JSONDecodeError):
                cur_ok = False
        if not cur_ok:
            updates[it_path] = _encode_json(expected_it)
            pending_reasons.append(f"lasers_item:{it_path}")

    # 6. Add 4 missing mekanisticrouters MC 26.4 items/*.json definitions with module_tint
    for item_id in MEKANISTIC_ROUTERS_ITEMS:
        model_check = f"assets/mekanisticrouters/models/item/{item_id}.json"
        if model_check not in names:
            raise ValueError(
                f"Missing expected mekanisticrouters item model: {model_check}"
            )
        it_path = f"assets/mekanisticrouters/items/{item_id}.json"
        expected_it = {
            "model": {
                "model": f"mekanisticrouters:item/{item_id}",
                "tints": [
                    {"type": "minecraft:constant", "value": -1},
                    {"type": "modularrouters:module_tint"},
                    {"type": "minecraft:constant", "value": -1},
                ],
                "type": "minecraft:model",
            }
        }
        cur_ok = False
        if it_path in names:
            try:
                cur_ok = json.loads(zf.read(it_path).decode("utf-8")) == expected_it
            except (UnicodeDecodeError, json.JSONDecodeError):
                cur_ok = False
        if not cur_ok:
            updates[it_path] = _encode_json(expected_it)
            pending_reasons.append(f"routers_item:{it_path}")

    # 7. Copy 12 Mekanism Extras TransmitterTypeDecorator sprites into GUI sprite atlas
    for tier in TRANSMITTER_TIERS:
        for kind in TRANSMITTER_ICON_KINDS:
            icon_name = f"{tier}_{kind}.png"
            src = f"assets/mekanism/gui/icons/{icon_name}"
            dst = f"assets/mekanism/textures/gui/sprites/transmitter_icon/{icon_name}"
            if src not in names:
                raise ValueError(f"Missing expected transmitter decorator icon: {src}")
            src_bytes = zf.read(src)
            if dst not in names or zf.read(dst) != src_bytes:
                updates[dst] = src_bytes
                pending_reasons.append(f"transmitter_icon:{dst}")

    # 8. Copy 6 Mekanism More Machine GUI textures missing the textures/ prefix
    for subpath in MEKMM_GUI_TEXTURES:
        src = f"assets/mekanism/gui/{subpath}"
        dst = f"assets/mekanism/textures/gui/{subpath}"
        if src not in names:
            raise ValueError(f"Missing expected mekmm GUI texture: {src}")
        src_bytes = zf.read(src)
        if dst not in names or zf.read(dst) != src_bytes:
            updates[dst] = src_bytes
            pending_reasons.append(f"mekmm_gui:{dst}")

    return updates, pending_reasons


def _rewrite_jar_deterministic(jar_path: Path, updates: Dict[str, bytes]) -> None:
    entries: Dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if _is_sig_entry(name):
                continue
            entries[name] = zin.read(name)

    entries.update(updates)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for name in sorted(entries.keys()):
                zi = zipfile.ZipInfo(name, date_time=FIXED_DT)
                zi.compress_type = (
                    zipfile.ZIP_STORED if _is_nested_jar(name) else zipfile.ZIP_DEFLATED
                )
                zi.external_attr = 0o644 << 16
                zout.writestr(zi, entries[name])
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent Mekanism-Suite-26.4.jar icon & transmitter model patcher."
    )
    parser.add_argument("jar", type=Path, help="Path to Mekanism-Suite-26.4.jar")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check patch status without modifying the JAR (exit 0=patched, 1=unpatched, 2=error).",
    )
    args = parser.parse_args(argv)

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"[ERR] File not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            updates, reasons = _compute_updates(zf)
    except (zipfile.BadZipFile, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2

    if args.check:
        if not updates:
            print(f"[OK] Patched: {jar_path} (95/95 asset targets verified)")
            return 0
        print(f"[UNPATCHED] {jar_path}: {len(updates)} target(s) need patching")
        for r in reasons[:10]:
            print(f"  - {r}")
        if len(reasons) > 10:
            print(f"  ... (+{len(reasons) - 10} more)")
        return 1

    if not updates:
        print(f"[OK] Already patched (no-op): {jar_path}")
        return 0

    _rewrite_jar_deterministic(jar_path, updates)
    print(f"[PATCHED] {jar_path}: updated {len(updates)} asset entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
