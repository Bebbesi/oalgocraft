#!/usr/bin/env python3
"""Swarm Phase 1 (#281) atlas-scoping & special item-model patcher for MC 26.4.

Deterministic, idempotent, stdlib-only, Python 3.12-compatible --apply / --check
script covering ONLY these 5 jars:

  1. Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
     - assets/minecraft/atlases/blocks.json:
       Replace the unscoped ``minecraft:directory`` entry for ``models`` /
       ``models/`` (which dragged 618 textures/models/ PNGs = 10.678 Mpx across
       all 324 mods into blocks.png-atlas, notably 9.007 Mpx from oritech) with
       NeoForge 26.4's ``neoforge:namespaced_directory`` scoped strictly to
       ``"namespace": "avaritia"`` (verified from ``NamespacedDirectoryLister``
       CODEC fields ``namespace``, ``source``, ``prefix`` registered in
       ``ClientNeoForgeMod``). All other 4 entries (``block/chest``,
       ``misc/cosmic``, ``misc/eternal``, ``mask``) and other atlas files remain
       untouched.

  2. ars_nouveau-26.4-5.14.0.jar:
     - Emit explicit MC 26.4 ``assets/ars_nouveau/items/<id>.json`` definitions
       for the 40 real registered items whose ``models/item/<id>.json`` still
       uses legacy ``builtin/entity``:
         * 38 confirmed registered ``GeoItem`` + ``GeoRenderProvider`` items
           (21 ``RendererBlockItem`` subclasses ``BlockRegistry$2..$4,$6..$23``,
           ``MobJarItem``, and 16 standalone ``GeoItem``s incl.
           ``FlaskCannon${Lingering,Splash}Launcher``):
           ``minecraft:special`` with ``base: ars_nouveau:item/<id>`` and
           ``model: {"type": "geckolib:geckolib"}``.
         * 1 ``enchanters_shield`` (``EnchantersShield``, ``GeoItem`` +
           ``GeoRenderProvider``): ``minecraft:condition`` on
           ``minecraft:using_item`` switching ``base`` between
           ``ars_nouveau:item/enchanters_shield`` (``on_false``) and
           ``ars_nouveau:item/shield_blocking`` (``on_true``), both backed by
           ``geckolib:geckolib`` (matching the legacy ``ars_nouveau:blocking``
           override).
         * 1 ``archwood_chest`` (non-``GeoItem`` vanilla ``ChestBlock`` whose
           ``ArchwoodChestRenderer`` reads ``ars_nouveau:model/chest/archwood/*``
           on ``Sheets.CHEST_SHEET``): ``minecraft:special`` with
           ``base: ars_nouveau:item/archwood_chest`` and
           ``model: {"type": "minecraft:chest", "texture": "ars_nouveau:archwood"}``,
           paired with a ``minecraft:single`` sprite alias in
           ``assets/minecraft/atlases/chests.json`` mapping
           ``ars_nouveau:model/chest/archwood/archwood`` ->
           ``ars_nouveau:entity/chest/archwood`` (required by
           ``Sheets.CHEST_MAPPER`` prefix ``entity/chest``), keeping the 3
           existing atlas entries intact for placed chests.
     - Intentionally skipped (4 of the 44 ``builtin/entity`` models):
       ``shield_blocking`` (sub-model wired via ``enchanters_shield``) and 3
       unregistered legacy models with 0 class references in the jar
       (``alteration_apparatus``, ``inscription_table``, ``summoning_crystal``).
     - Leaves ``worn_notebook`` and ``rune`` (already patched to 2D
       ``minecraft:item/generated`` by ``patch_swarm_run11_items_26_4.py``)
       completely untouched.

  3. malum-26.4-1.8.2.jar:
     - Emit explicit MC 26.4 ``assets/malum/items/<id>.json`` definitions for
       the 2 registered items whose ``models/item/<id>.json`` uses
       ``minecraft:builtin/entity`` and whose MC 26.4 ``SpecialModelRenderer``
       codecs are already registered in ``MalumClientRegistries``
       (``@EventBusSubscriber(modid="malum", value=Dist.CLIENT)``,
       ``@SubscribeEvent registerClientItemData``):
         * ``geas`` -> ``malum:geas`` (``GeasItemRenderer$Unbaked``),
           ``base: malum:item/geas``.
         * ``spirit_jar`` -> ``malum:spirit_jar``
           (``SpiritJarItemRenderer$Unbaked``), ``base: malum:block/spirit_jar``
           (inherits ``block/block`` display transforms and particle slot;
           ``SpecialModelWrapper`` reads only ``ModelRenderProperties``).

  4. pointblank-neoforge-26.4-2.2.0.jar (Phase 1b-2, #295):
     - Redirect ``textures.particle`` -> ``"pointblank:item/gunmetal_ingot"``
       (16x16 kept item sprite) on the 80 ``models/item/<stem>_base.json``
       special-model base files whose sole atlas reference to their 3D Geo UV
       sheet / reticle texture was ``particle`` (``part_only_80``; 0 non-``_base``
       models; never mined blocks or eaten food; 0 ``MaterialBaker`` WARNs).
     - Add ``assets/minecraft/atlases/items.json`` with an anchored
       ``minecraft:filter`` (``SourceFilter.MAP_CODEC`` -> ``pattern`` ->
       ``IdentifierPattern`` which uses ``Pattern.asPredicate()`` substring
       matching, hence mandatory ``^...$`` anchors on both ``namespace`` and
       ``path``) excluding all 158 non-``layer0`` ``pointblank:item/*`` sprites
       (78 completely unreferenced + 80 redirected ``particle``-only; 0 of the
       71 kept 2D ``layer0`` icons are excluded). ``DefaultedGeoModel`` and
       ``ReticleFeature$Builder`` bind ``textures/item/*.png`` directly (0
       ``AtlasIds``/``TextureAtlas``/``AtlasManager`` refs in bytecode).

  5. BiomesOPlenty-neoforge-26.4-26.3.0.0.31.jar (Phase 1b-2, #295):
     - Remove the redundant unscoped ``minecraft:directory`` entry for
       ``item`` / ``item/`` from ``assets/minecraft/atlases/items.json`` (keeps
       the ``minecraft:paletted_permutations`` trim entry intact for
       ``rose_quartz`` and ``glowworm_silk``). Vanilla ``[4]`` already adds
       ``item/``, and ``mod/biomesoplenty`` (``[142]``) loads AFTER
       ``mod/pointblank`` (``[71]``), so the duplicate entry would otherwise
       re-add the 158 filtered ``pointblank:item/*`` sprites.

Notes:
  - ``cataclysm_spellbooks-26.4-1.1.11.jar`` is intentionally NOT modified: all
    7 flagged ``builtin/entity`` models (``apparition_maw.item``,
    ``burst_sheath_fixed``, ``gauntlet_of_gattling``, ``gauntlet_of_power``,
    ``the_berserker``, ``the_combuster``, ``the_nightstalker``) have 0 class
    references in the jar (including ``ItemRegistries``).
  - ``pointblank`` PNGs are intentionally NOT modified (lossless atlas filter
    only; drops ``items.png-atlas`` from ``8192x4096x0`` 128 MiB to
    ``4096x4096x0`` 64 MiB at default ``textureFiltering=0`` / ``padding=1``).
  - Preserves ``ZipEntry`` ``compress_type`` (including ``ZIP_STORED`` + exact
    ``file_size`` and ``CRC32`` on all nested ``.jar`` entries), strips stale
    ``META-INF/*.{SF,RSA,DSA,EC}`` signatures only if rewriting a jar, and
    performs atomic replacement only when a jar actually changes.
  - ``--asm-dir`` is accepted as an optional no-op for CLI parity with sibling
    patchers.

Usage:
  python port/tools/patch_swarm_p1_atlas_models_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_p1_atlas_models_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

RE_AVARITIA_JAR = "Re-Avaritia-neoforge-26.4-1.4.4-release.jar"
ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
MALUM_JAR = "malum-26.4-1.8.2.jar"
POINTBLANK_JAR = "pointblank-neoforge-26.4-2.2.0.jar"
BOP_JAR = "BiomesOPlenty-neoforge-26.4-26.3.0.0.31.jar"

TARGET_JARS = (RE_AVARITIA_JAR, ARS_JAR, MALUM_JAR, POINTBLANK_JAR, BOP_JAR)
TARGET_SET = set(TARGET_JARS)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(SF|RSA|DSA|EC)$", re.IGNORECASE)

# 1. Re-Avaritia blocks atlas scoping
AVARITIA_BLOCKS_ATLAS = "assets/minecraft/atlases/blocks.json"
AVARITIA_OLD_MODELS_SOURCE: dict[str, str] = {
    "type": "minecraft:directory",
    "prefix": "models/",
    "source": "models",
}
AVARITIA_NEW_MODELS_SOURCE: dict[str, str] = {
    "type": "neoforge:namespaced_directory",
    "namespace": "avaritia",
    "prefix": "models/",
    "source": "models",
}
AVARITIA_EXPECTED_OTHER_SOURCES: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("minecraft:directory", "block/chest/", "block/chest"),
        ("minecraft:directory", "misc/cosmic/", "misc/cosmic"),
        ("minecraft:directory", "misc/eternal/", "misc/eternal"),
        ("minecraft:directory", "mask/", "mask"),
    }
)

# 2. ars_nouveau: 38 simple GeoItem + GeoRenderProvider registered items
ARS_GEO_SIMPLE_ITEMS: tuple[str, ...] = (
    "alteration_table",
    "apprentice_spell_book",
    "arcane_core",
    "archmage_spell_book",
    "basic_spell_turret",
    "creative_spell_book",
    "decor_blossom",
    "enchanters_eye",
    "enchanters_fishing_rod",
    "enchanters_gauntlet",
    "enchanters_mirror",
    "enchanters_sword",
    "enchanting_apparatus",
    "imbuement_chamber",
    "lingering_flask_cannon",
    "mob_jar",
    "novice_spell_book",
    "redstone_relay",
    "relay",
    "relay_collector",
    "relay_deposit",
    "relay_splitter",
    "relay_warp",
    "repository",
    "repository_controller",
    "rotating_spell_turret",
    "scribes_table",
    "scryers_oculus",
    "spell_bow",
    "spell_crossbow",
    "spell_turret",
    "splash_flask_cannon",
    "starbuncle_shades",
    "storage_lectern",
    "timer_spell_turret",
    "wand",
    "whirlisprig_flower",
    "wixie_hat",
)
ARS_SKIPPED_MODELS: tuple[str, ...] = (
    "alteration_apparatus",
    "inscription_table",
    "shield_blocking",
    "summoning_crystal",
)
ARS_UNTOUCHED_2D_ITEMS: tuple[str, ...] = (
    "worn_notebook",
    "rune",
)
ARS_CHESTS_ATLAS = "assets/minecraft/atlases/chests.json"
ARS_CHEST_BASE_RESOURCES: tuple[str, ...] = (
    "ars_nouveau:model/chest/archwood/archwood",
    "ars_nouveau:model/chest/archwood/left",
    "ars_nouveau:model/chest/archwood/right",
)
ARS_CHEST_ALIAS_ENTRY: dict[str, str] = {
    "type": "minecraft:single",
    "resource": "ars_nouveau:model/chest/archwood/archwood",
    "sprite": "ars_nouveau:entity/chest/archwood",
}
ARS_CHEST_TEXTURE = "assets/ars_nouveau/textures/model/chest/archwood/archwood.png"

# 3. malum: 2 registered items with already-registered SpecialModelRenderers
MALUM_SPECIAL_ITEMS: dict[str, tuple[str, str]] = {
    # item_id -> (base_model_id, special_renderer_id)
    "geas": ("malum:item/geas", "malum:geas"),
    "spirit_jar": ("malum:block/spirit_jar", "malum:spirit_jar"),
}

# 4. pointblank: 80 particle-only *_base.json models & 158 non-layer0 item sprites
ITEMS_ATLAS = "assets/minecraft/atlases/items.json"
POINTBLANK_PARTICLE_FALLBACK = "pointblank:item/gunmetal_ingot"
POINTBLANK_PARTICLE_FALLBACK_PNG = "assets/pointblank/textures/item/gunmetal_ingot.png"
POINTBLANK_PARTICLE_ONLY_80: tuple[str, ...] = (
    "acog",
    "aimpoint",
    "aimpoint_t2",
    "ak_romgrip",
    "ak_suppressor",
    "ammo12gauge",
    "ammo338lapua",
    "ammo357",
    "ammo45acp",
    "ammo46",
    "ammo50ae",
    "ammo50bmg",
    "ammo545",
    "ammo556",
    "ammo57",
    "ammo68",
    "ammo762",
    "ammo762x51",
    "ammo9mm",
    "ammocreative",
    "ammolasercharge",
    "ar_muzzlebrake",
    "ar_suppressor",
    "ar_suppressor_tan",
    "at4_rocket",
    "cantedrail",
    "delta",
    "drake_scope",
    "eaglescope",
    "fn40",
    "foregrip",
    "foregrip_tan",
    "glockstock",
    "gp25",
    "grenade20mm",
    "grenade40mm",
    "guninternals",
    "hamr",
    "hawk_scope",
    "heragrip",
    "hi_red",
    "hi_red_zoom",
    "holographic",
    "holographic558",
    "holographic_em",
    "hp_suppressor",
    "javelin_rocket",
    "m16a1_old",
    "m16a3kit",
    "m203launcher",
    "m870modshotgun",
    "m9_stock",
    "moa",
    "moa_hg",
    "motor",
    "operatorreflex",
    "p30l_compensator",
    "precision_scope",
    "processor",
    "railriser",
    "reticle",
    "rf_suppressor",
    "rspec",
    "scarl_iss",
    "sg_suppressor",
    "shortgrip",
    "smaw_rocket",
    "smg_muzzlebrake",
    "smg_suppressor",
    "spear",
    "spearblack",
    "specter",
    "srs",
    "star15mod3receiver",
    "stubbygrip",
    "stubbygriptan",
    "test20",
    "ulg99cannon",
    "wolf_scope",
    "xm7_suppressor",
)
POINTBLANK_EXCLUDE_158: tuple[str, ...] = (
    "57",
    "aa12",
    "acog",
    "aimpoint",
    "aimpoint_t2",
    "ak12",
    "ak47",
    "ak74",
    "ak_romgrip",
    "ak_suppressor",
    "ammo12gauge",
    "ammo338lapua",
    "ammo357",
    "ammo45acp",
    "ammo46",
    "ammo50ae",
    "ammo50bmg",
    "ammo545",
    "ammo556",
    "ammo57",
    "ammo68",
    "ammo762",
    "ammo762x51",
    "ammo9mm",
    "ammocreative",
    "ammolasercharge",
    "an94",
    "ar57",
    "ar_muzzlebrake",
    "ar_suppressor",
    "ar_suppressor_tan",
    "at4",
    "at4_rocket",
    "aug",
    "aughbar",
    "ballista",
    "bullet",
    "c14",
    "cantedrail",
    "citoricxs",
    "delta",
    "deserteagle",
    "drake_scope",
    "eaglescope",
    "fn40",
    "foregrip",
    "foregrip_tan",
    "g3",
    "g36c",
    "g36k",
    "g41",
    "glock17",
    "glock18",
    "glockstock",
    "gm6lynx",
    "gp25",
    "grenade",
    "grenade20mm",
    "grenade40mm",
    "guninternals",
    "hamr",
    "hawk_scope",
    "heragrip",
    "hi_red",
    "hi_red_zoom",
    "hk416",
    "holographic",
    "holographic558",
    "holographic_em",
    "hp_suppressor",
    "hs12",
    "javelin",
    "javelin_rocket",
    "l96a1",
    "lamg",
    "m1014",
    "m134minigun",
    "m16a1",
    "m16a1_old",
    "m16a3kit",
    "m1911a1",
    "m203launcher",
    "m249",
    "m32mgl",
    "m4a1",
    "m4a1-orig",
    "m4a1_new",
    "m4a1mod1",
    "m4sopmodii",
    "m590",
    "m870",
    "m870modshotgun",
    "m9",
    "m950",
    "m9_stock",
    "mk14ebr",
    "mk23",
    "mk23.icon",
    "mk48",
    "moa",
    "moa_hg",
    "motor",
    "mp5",
    "mp7",
    "mp7a2devgru",
    "operatorreflex",
    "p30l",
    "p30l_compensator",
    "p90",
    "precision_scope",
    "processor",
    "railriser",
    "reticle",
    "reticle4",
    "reticle_old",
    "reticle_old2",
    "reticledot",
    "reticledot_new",
    "rf_suppressor",
    "rhino",
    "ro635",
    "rspec",
    "scarl",
    "scarl_iss",
    "sg_suppressor",
    "shortgrip",
    "sight",
    "skin_l96a1_hyperbeast",
    "skin_m4a1_asiimov",
    "skin_sopmod_bartender",
    "sl8",
    "smaw",
    "smaw_rocket",
    "smg_muzzlebrake",
    "smg_suppressor",
    "spas12",
    "spear",
    "spearblack",
    "specter",
    "srs",
    "star15",
    "star15mod3receiver",
    "stubbygrip",
    "stubbygriptan",
    "test20",
    "tmp",
    "tti_viper",
    "uar10",
    "ulg99cannon",
    "ump45",
    "usp45",
    "vector",
    "wa2000",
    "wolf_scope",
    "xm29",
    "xm3",
    "xm7",
    "xm7_suppressor",
)

# 5. BiomesOPlenty redundant directory source in items.json
BOP_REDUNDANT_ITEM_SOURCE: dict[str, str] = {
    "type": "minecraft:directory",
    "prefix": "item/",
    "source": "item",
}


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _model_id_to_zip_path(model_id: str) -> str:
    ns, path = model_id.split(":", 1)
    return f"assets/{ns}/models/{path}.json"


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if not replacements:
        return
    fd, tmp_name = tempfile.mkstemp(
        prefix=jar_path.name + ".",
        suffix=".tmp",
        dir=str(jar_path.parent),
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in replacements:
                    payload = replacements[name]
                    written.add(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                    ctype = (
                        zipfile.ZIP_STORED
                        if (name.endswith(".jar") and zi.compress_type == zipfile.ZIP_STORED)
                        else zipfile.ZIP_DEFLATED
                    )
                    zinfo.compress_type = ctype
                    zinfo.external_attr = zi.external_attr
                    if ctype == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)
                else:
                    payload = zin.read(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=zi.date_time)
                    zinfo.compress_type = zi.compress_type
                    zinfo.external_attr = zi.external_attr
                    zinfo.comment = zi.comment
                    zinfo.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)

            for name in sorted(replacements):
                if name in written:
                    continue
                payload = replacements[name]
                zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zinfo, payload)

        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _check_stored_nested_jars(infos: list[zipfile.ZipInfo]) -> list[str]:
    issues: list[str] = []
    for zi in infos:
        if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
            if zi.compress_type != zipfile.ZIP_STORED:
                issues.append(f"{zi.filename}: expected STORED (0), got {zi.compress_type}")
    return issues


# ---------------------------------------------------------------------------
# 1. Re-Avaritia
# ---------------------------------------------------------------------------


def _transform_avaritia_blocks(data: dict[str, Any]) -> tuple[dict[str, Any], list[str], bool]:
    issues: list[str] = []
    sources = data.get("sources")
    if not isinstance(sources, list):
        return data, [f"{AVARITIA_BLOCKS_ATLAS}: missing 'sources' list"], False

    new_sources: list[Any] = []
    models_hits = 0
    changed = False
    other_tuples: list[tuple[str, str, str]] = []

    for entry in sources:
        if not isinstance(entry, dict):
            issues.append(f"{AVARITIA_BLOCKS_ATLAS}: non-dict source entry {entry!r}")
            new_sources.append(entry)
            continue
        if entry == AVARITIA_NEW_MODELS_SOURCE:
            models_hits += 1
            new_sources.append(entry)
        elif entry == AVARITIA_OLD_MODELS_SOURCE:
            models_hits += 1
            changed = True
            issues.append(
                f"{AVARITIA_BLOCKS_ATLAS}: unscoped minecraft:directory source='models' (expected neoforge:namespaced_directory namespace='avaritia')"
            )
            new_sources.append(dict(AVARITIA_NEW_MODELS_SOURCE))
        elif entry.get("source") == "models":
            issues.append(f"{AVARITIA_BLOCKS_ATLAS}: unexpected 'models' source entry {entry!r}")
            new_sources.append(entry)
        else:
            other_tuples.append(
                (
                    str(entry.get("type", "")),
                    str(entry.get("prefix", "")),
                    str(entry.get("source", "")),
                )
            )
            new_sources.append(entry)

    if models_hits != 1:
        issues.append(f"{AVARITIA_BLOCKS_ATLAS}: expected exactly 1 'models' entry, found {models_hits}")
    if frozenset(other_tuples) != AVARITIA_EXPECTED_OTHER_SOURCES:
        issues.append(
            f"{AVARITIA_BLOCKS_ATLAS}: unexpected sibling sources {sorted(other_tuples)}"
        )

    out = dict(data)
    out["sources"] = new_sources
    return out, issues, changed


def _check_re_avaritia(jar_path: Path) -> list[str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}
        if AVARITIA_BLOCKS_ATLAS not in names:
            return [f"missing {AVARITIA_BLOCKS_ATLAS}"]
        parsed = json.loads(zf.read(AVARITIA_BLOCKS_ATLAS).decode("utf-8-sig"))
        _, t_issues, _ = _transform_avaritia_blocks(parsed)
        issues.extend(t_issues)
        issues.extend(_check_stored_nested_jars(infos))
    return issues


def _apply_re_avaritia(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if AVARITIA_BLOCKS_ATLAS not in names:
            raise RuntimeError(f"{jar_path.name}: missing {AVARITIA_BLOCKS_ATLAS}")
        parsed = json.loads(zf.read(AVARITIA_BLOCKS_ATLAS).decode("utf-8-sig"))
        updated, issues, changed = _transform_avaritia_blocks(parsed)
        if not changed and issues:
            raise RuntimeError(f"{jar_path.name}: " + "; ".join(issues))
        if not changed:
            return []
        # Verify post-transform cleanly passes with zero issues
        _, post_issues, post_changed = _transform_avaritia_blocks(updated)
        if post_issues or post_changed:
            raise RuntimeError(f"{jar_path.name}: post-transform mismatch: {post_issues}")
        payload = dump_json(updated)
    rewrite_jar(jar_path, {AVARITIA_BLOCKS_ATLAS: payload})
    return [f"{AVARITIA_BLOCKS_ATLAS}: models -> neoforge:namespaced_directory (namespace=avaritia)"]


# ---------------------------------------------------------------------------
# 2. ars_nouveau
# ---------------------------------------------------------------------------


def _expected_ars_item_defs() -> dict[str, dict[str, Any]]:
    defs: dict[str, dict[str, Any]] = {}
    for stem in ARS_GEO_SIMPLE_ITEMS:
        defs[stem] = {
            "model": {
                "type": "minecraft:special",
                "base": f"ars_nouveau:item/{stem}",
                "model": {
                    "type": "geckolib:geckolib",
                },
            }
        }
    defs["enchanters_shield"] = {
        "model": {
            "type": "minecraft:condition",
            "property": "minecraft:using_item",
            "on_false": {
                "type": "minecraft:special",
                "base": "ars_nouveau:item/enchanters_shield",
                "model": {
                    "type": "geckolib:geckolib",
                },
            },
            "on_true": {
                "type": "minecraft:special",
                "base": "ars_nouveau:item/shield_blocking",
                "model": {
                    "type": "geckolib:geckolib",
                },
            },
        }
    }
    defs["archwood_chest"] = {
        "model": {
            "type": "minecraft:special",
            "base": "ars_nouveau:item/archwood_chest",
            "model": {
                "type": "minecraft:chest",
                "texture": "ars_nouveau:archwood",
            },
        }
    }
    return defs


def _iter_base_models(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        if obj.get("type") == "minecraft:special" and isinstance(obj.get("base"), str):
            found.append(obj["base"])
        for v in obj.values():
            found.extend(_iter_base_models(v))
    elif isinstance(obj, list):
        for v in obj:
            found.extend(_iter_base_models(v))
    return found


def _transform_ars_chests_atlas(data: dict[str, Any]) -> tuple[dict[str, Any], list[str], bool]:
    issues: list[str] = []
    sources = data.get("sources")
    if not isinstance(sources, list):
        return data, [f"{ARS_CHESTS_ATLAS}: missing 'sources' list"], False

    # Verify all 3 original chest entries remain present (without sprite override)
    for res in ARS_CHEST_BASE_RESOURCES:
        want_base = {"type": "minecraft:single", "resource": res}
        if want_base not in sources:
            issues.append(f"{ARS_CHESTS_ATLAS}: missing original entry {want_base!r}")

    alias_count = sum(1 for e in sources if e == ARS_CHEST_ALIAS_ENTRY)
    if alias_count > 1:
        issues.append(f"{ARS_CHESTS_ATLAS}: duplicate archwood chest alias ({alias_count}x)")
        return data, issues, False
    if alias_count == 1:
        return data, issues, False

    issues.append(
        f"{ARS_CHESTS_ATLAS}: missing sprite alias {ARS_CHEST_ALIAS_ENTRY['resource']} -> {ARS_CHEST_ALIAS_ENTRY['sprite']}"
    )
    out = dict(data)
    out["sources"] = [*sources, dict(ARS_CHEST_ALIAS_ENTRY)]
    return out, issues, True


def _check_ars(jar_path: Path) -> list[str]:
    issues: list[str] = []
    expected = _expected_ars_item_defs()
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}

        # Guard untouched 2D models and skipped legacy/sub-models
        for stem in ARS_UNTOUCHED_2D_ITEMS:
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                issues.append(f"{ip}: must NOT exist (owned by patch_swarm_run11_items_26_4.py)")
        for stem in ARS_SKIPPED_MODELS:
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                issues.append(f"{ip}: must NOT exist (skipped sub-model/unregistered)")

        # Guard archwood chest texture and chests.json alias
        if ARS_CHEST_TEXTURE not in names:
            issues.append(f"missing {ARS_CHEST_TEXTURE}")
        if ARS_CHESTS_ATLAS not in names:
            issues.append(f"missing {ARS_CHESTS_ATLAS}")
        else:
            parsed_atlas = json.loads(zf.read(ARS_CHESTS_ATLAS).decode("utf-8-sig"))
            _, a_issues, _ = _transform_ars_chests_atlas(parsed_atlas)
            issues.extend(a_issues)

        # Check all 40 emitted item definitions & base models
        for stem, want in sorted(expected.items()):
            for base_id in _iter_base_models(want):
                bp = _model_id_to_zip_path(base_id)
                if bp not in names:
                    issues.append(f"missing base model {bp} (for {stem})")
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip not in names:
                issues.append(f"missing {ip}")
                continue
            got = json.loads(zf.read(ip).decode("utf-8-sig"))
            if got != want:
                issues.append(f"{ip}: content mismatch")

        issues.extend(_check_stored_nested_jars(infos))
    return issues


def _apply_ars(jar_path: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    expected = _expected_ars_item_defs()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        for stem in ARS_UNTOUCHED_2D_ITEMS:
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                raise RuntimeError(f"{jar_path.name}: unexpected {ip} (must stay untouched)")
        for stem in ARS_SKIPPED_MODELS:
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                raise RuntimeError(f"{jar_path.name}: unexpected {ip} (skipped model)")

        if ARS_CHEST_TEXTURE not in names:
            raise RuntimeError(f"{jar_path.name}: missing {ARS_CHEST_TEXTURE}")
        if ARS_CHESTS_ATLAS not in names:
            raise RuntimeError(f"{jar_path.name}: missing {ARS_CHESTS_ATLAS}")
        parsed_atlas = json.loads(zf.read(ARS_CHESTS_ATLAS).decode("utf-8-sig"))
        updated_atlas, a_issues, a_changed = _transform_ars_chests_atlas(parsed_atlas)
        if not a_changed and a_issues:
            raise RuntimeError(f"{jar_path.name}: " + "; ".join(a_issues))
        if a_changed:
            _, post_issues, post_changed = _transform_ars_chests_atlas(updated_atlas)
            if post_issues or post_changed:
                raise RuntimeError(f"{jar_path.name}: chests.json post-transform mismatch: {post_issues}")
            replacements[ARS_CHESTS_ATLAS] = dump_json(updated_atlas)
            notes.append("chests.json += archwood entity/chest alias")

        added_items = 0
        updated_items = 0
        for stem, want in sorted(expected.items()):
            for base_id in _iter_base_models(want):
                bp = _model_id_to_zip_path(base_id)
                if bp not in names:
                    raise RuntimeError(f"{jar_path.name}: missing base model {bp} (for {stem})")
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                got = json.loads(zf.read(ip).decode("utf-8-sig"))
                if got == want:
                    continue
                replacements[ip] = dump_json(want)
                updated_items += 1
            else:
                replacements[ip] = dump_json(want)
                added_items += 1

        if added_items or updated_items:
            notes.append(f"items/*.json +{added_items} added, ~{updated_items} updated (38 geo + enchanters_shield + archwood_chest)")

    if replacements:
        rewrite_jar(jar_path, replacements)
    return notes


# ---------------------------------------------------------------------------
# 3. malum
# ---------------------------------------------------------------------------


def _expected_malum_item_def(base_id: str, renderer_id: str) -> dict[str, Any]:
    return {
        "model": {
            "type": "minecraft:special",
            "base": base_id,
            "model": {
                "type": renderer_id,
            },
        }
    }


def _check_malum(jar_path: Path) -> list[str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}
        for stem, (base_id, renderer_id) in sorted(MALUM_SPECIAL_ITEMS.items()):
            bp = _model_id_to_zip_path(base_id)
            if bp not in names:
                issues.append(f"missing base model {bp} (for {stem})")
            ip = f"assets/malum/items/{stem}.json"
            if ip not in names:
                issues.append(f"missing {ip}")
                continue
            got = json.loads(zf.read(ip).decode("utf-8-sig"))
            want = _expected_malum_item_def(base_id, renderer_id)
            if got != want:
                issues.append(f"{ip}: content mismatch")
        issues.extend(_check_stored_nested_jars(infos))
    return issues


def _apply_malum(jar_path: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for stem, (base_id, renderer_id) in sorted(MALUM_SPECIAL_ITEMS.items()):
            bp = _model_id_to_zip_path(base_id)
            if bp not in names:
                raise RuntimeError(f"{jar_path.name}: missing base model {bp} (for {stem})")
            ip = f"assets/malum/items/{stem}.json"
            want = _expected_malum_item_def(base_id, renderer_id)
            if ip in names:
                got = json.loads(zf.read(ip).decode("utf-8-sig"))
                if got == want:
                    continue
                replacements[ip] = dump_json(want)
                notes.append(f"updated items/{stem}.json -> {renderer_id} (base={base_id})")
            else:
                replacements[ip] = dump_json(want)
                notes.append(f"added items/{stem}.json -> {renderer_id} (base={base_id})")
    if replacements:
        rewrite_jar(jar_path, replacements)
    return notes


# ---------------------------------------------------------------------------
# 4. pointblank
# ---------------------------------------------------------------------------


def _expected_pointblank_items_atlas() -> dict[str, Any]:
    # Escape regex metacharacters (e.g. '.' in mk23.icon) for Java Pattern.
    escaped = "|".join(re.escape(stem) for stem in POINTBLANK_EXCLUDE_158)
    return {
        "sources": [
            {
                "type": "minecraft:filter",
                "pattern": {
                    "namespace": "^pointblank$",
                    "path": f"^item/({escaped})$",
                },
            }
        ]
    }


def _check_pointblank(jar_path: Path) -> list[str]:
    issues: list[str] = []
    want_atlas = _expected_pointblank_items_atlas()
    path_re = re.compile(want_atlas["sources"][0]["pattern"]["path"])
    excl_set = set(POINTBLANK_EXCLUDE_158)
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}
        if POINTBLANK_PARTICLE_FALLBACK_PNG not in names:
            issues.append(f"missing {POINTBLANK_PARTICLE_FALLBACK_PNG}")
        if "gunmetal_ingot" in excl_set:
            issues.append("internal error: particle fallback gunmetal_ingot in exclude list")

        # Verify regex matches strictly the 158 excluded stems (no partial-match bleed)
        for n in sorted(names):
            if n.startswith("assets/pointblank/textures/item/") and n.endswith(".png"):
                stem = n[len("assets/pointblank/textures/item/"):-4]
                rel = f"item/{stem}"
                matched = bool(path_re.search(rel))
                if matched != (stem in excl_set):
                    issues.append(f"filter regex mismatch on {rel}: matched={matched}, expected={stem in excl_set}")

        for stem in POINTBLANK_PARTICLE_ONLY_80:
            mp = f"assets/pointblank/models/item/{stem}_base.json"
            if mp not in names:
                issues.append(f"missing {mp}")
                continue
            d = json.loads(zf.read(mp).decode("utf-8-sig"))
            tex = d.get("textures")
            if not isinstance(tex, dict) or set(tex.keys()) != {"particle"}:
                issues.append(f"{mp}: unexpected textures keys {tex!r}")
                continue
            if tex["particle"] != POINTBLANK_PARTICLE_FALLBACK:
                issues.append(f"{mp}: particle={tex['particle']!r} != {POINTBLANK_PARTICLE_FALLBACK!r}")

        if ITEMS_ATLAS not in names:
            issues.append(f"missing {ITEMS_ATLAS}")
        else:
            got_atlas = json.loads(zf.read(ITEMS_ATLAS).decode("utf-8-sig"))
            if got_atlas != want_atlas:
                issues.append(f"{ITEMS_ATLAS}: content mismatch")

        issues.extend(_check_stored_nested_jars(infos))
    return issues


def _apply_pointblank(jar_path: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    want_atlas = _expected_pointblank_items_atlas()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if POINTBLANK_PARTICLE_FALLBACK_PNG not in names:
            raise RuntimeError(f"{jar_path.name}: missing {POINTBLANK_PARTICLE_FALLBACK_PNG}")

        redirected = 0
        for stem in POINTBLANK_PARTICLE_ONLY_80:
            mp = f"assets/pointblank/models/item/{stem}_base.json"
            if mp not in names:
                raise RuntimeError(f"{jar_path.name}: missing {mp}")
            d = json.loads(zf.read(mp).decode("utf-8-sig"))
            tex = d.get("textures")
            if not isinstance(tex, dict) or set(tex.keys()) != {"particle"}:
                raise RuntimeError(f"{jar_path.name}: {mp} unexpected textures {tex!r}")
            cur = tex["particle"]
            if cur == POINTBLANK_PARTICLE_FALLBACK:
                continue
            if cur != f"pointblank:item/{stem}":
                raise RuntimeError(f"{jar_path.name}: {mp} unexpected particle {cur!r}")
            tex["particle"] = POINTBLANK_PARTICLE_FALLBACK
            replacements[mp] = dump_json(d)
            redirected += 1

        if redirected:
            notes.append(f"redirected particle -> {POINTBLANK_PARTICLE_FALLBACK} on {redirected} *_base.json")

        atlas_changed = False
        if ITEMS_ATLAS not in names:
            replacements[ITEMS_ATLAS] = dump_json(want_atlas)
            atlas_changed = True
        else:
            got_atlas = json.loads(zf.read(ITEMS_ATLAS).decode("utf-8-sig"))
            if got_atlas != want_atlas:
                replacements[ITEMS_ATLAS] = dump_json(want_atlas)
                atlas_changed = True
        if atlas_changed:
            notes.append(f"{ITEMS_ATLAS}: anchored minecraft:filter excluding {len(POINTBLANK_EXCLUDE_158)} pointblank:item/* sprites")

    if replacements:
        rewrite_jar(jar_path, replacements)
    return notes


# ---------------------------------------------------------------------------
# 5. BiomesOPlenty
# ---------------------------------------------------------------------------


def _transform_bop_items_atlas(data: dict[str, Any]) -> tuple[dict[str, Any], list[str], bool]:
    issues: list[str] = []
    sources = data.get("sources")
    if not isinstance(sources, list):
        return data, [f"{ITEMS_ATLAS}: missing 'sources' list"], False

    kept: list[Any] = []
    removed = 0
    for entry in sources:
        if entry == BOP_REDUNDANT_ITEM_SOURCE:
            removed += 1
            issues.append(f"{ITEMS_ATLAS}: redundant unscoped minecraft:directory source='item' present")
            continue
        if isinstance(entry, dict) and entry.get("type") in ("minecraft:directory", "directory") and entry.get("source") == "item":
            issues.append(f"{ITEMS_ATLAS}: unexpected directory 'item' source {entry!r}")
        kept.append(entry)

    has_trims = any(
        isinstance(e, dict)
        and e.get("type") == "minecraft:paletted_permutations"
        and isinstance(e.get("permutations"), dict)
        and "rose_quartz" in e["permutations"]
        and "glowworm_silk" in e["permutations"]
        for e in kept
    )
    if not has_trims:
        issues.append(f"{ITEMS_ATLAS}: missing expected rose_quartz/glowworm_silk paletted_permutations entry")

    out = dict(data)
    out["sources"] = kept
    return out, issues, removed > 0


def _check_bop(jar_path: Path) -> list[str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}
        if ITEMS_ATLAS not in names:
            return [f"missing {ITEMS_ATLAS}"]
        parsed = json.loads(zf.read(ITEMS_ATLAS).decode("utf-8-sig"))
        _, t_issues, _ = _transform_bop_items_atlas(parsed)
        issues.extend(t_issues)
        issues.extend(_check_stored_nested_jars(infos))
    return issues


def _apply_bop(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if ITEMS_ATLAS not in names:
            raise RuntimeError(f"{jar_path.name}: missing {ITEMS_ATLAS}")
        parsed = json.loads(zf.read(ITEMS_ATLAS).decode("utf-8-sig"))
        updated, issues, changed = _transform_bop_items_atlas(parsed)
        if not changed and issues:
            raise RuntimeError(f"{jar_path.name}: " + "; ".join(issues))
        if not changed:
            return []
        _, post_issues, post_changed = _transform_bop_items_atlas(updated)
        if post_issues or post_changed:
            raise RuntimeError(f"{jar_path.name}: post-transform mismatch: {post_issues}")
        payload = dump_json(updated)
    rewrite_jar(jar_path, {ITEMS_ATLAS: payload})
    return [f"{ITEMS_ATLAS}: removed redundant minecraft:directory source='item' (kept trim permutations)"]


HANDLERS = {
    RE_AVARITIA_JAR: (_check_re_avaritia, _apply_re_avaritia),
    ARS_JAR: (_check_ars, _apply_ars),
    MALUM_JAR: (_check_malum, _apply_malum),
    POINTBLANK_JAR: (_check_pointblank, _apply_pointblank),
    BOP_JAR: (_check_bop, _apply_bop),
}


def discover_targets(raw_targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rc = cand.resolve()
                    if rc not in seen:
                        seen.add(rc)
                        found.append(cand)
        elif p.is_file() and p.name in TARGET_SET:
            rc = p.resolve()
            if rc not in seen:
                seen.add(rc)
                found.append(p)
        elif p.is_file():
            continue
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 1 (#281) atlas-scoping & special item-model patcher for MC 26.4."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument(
        "--asm-dir",
        default=None,
        help="Optional OW2 ASM directory (unused; accepted for CLI parity with sibling patchers).",
    )
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit jar path(s).")
    args = parser.parse_args(argv)

    jars = discover_targets(args.targets)
    if not jars:
        print("No target jars found.", file=sys.stderr)
        return 1

    if args.check:
        total_issues = 0
        for jp in jars:
            check_fn, _ = HANDLERS[jp.name]
            issues = check_fn(jp)
            if issues:
                print(f"[FAIL] {jp.name}: ({len(issues)} issue(s))")
                for msg in issues[:10]:
                    print(f"  - {msg}")
                if len(issues) > 10:
                    print(f"  - ... and {len(issues) - 10} more")
                total_issues += len(issues)
            else:
                print(f"[OK]   {jp.name}")
        print(f"Checked {len(jars)} jar(s): {total_issues} problem(s).")
        return 0 if total_issues == 0 else 1

    for jp in jars:
        _, apply_fn = HANDLERS[jp.name]
        notes = apply_fn(jp)
        if notes:
            print(f"[PATCH] {jp.name}: " + "; ".join(notes))
        else:
            print(f"[SKIP]  {jp.name}: already patched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
