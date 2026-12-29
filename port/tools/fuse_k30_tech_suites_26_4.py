#!/usr/bin/env python3
"""Deterministic NeoForge 26.4 (FML 13) K30 Tech & Compat Suite Fusion Tool.

Reproducibly fuses all 56 K30 mods (12 ported + 44 audited = 54 shared/server +
2 client-only `beb` and `createjeicompat`) into 20 suite/standalone JARs atop the
v1.0.51 parent pool while enforcing strict NeoForge 26.4 / Java 25 invariants:

- Strict side separation:
  - `beb` and `createjeicompat` fuse ONLY into client-only `ClientQoL-Suite-26.4.jar`.
  - `SecurityCraft-26.4.jar`, `JustDireThings-Suite-26.4.jar`, `Oritech-Suite-26.4.jar`,
    `ProductiveBees-Suite-26.4.jar`, and `TaCZ-Suite-26.4.jar` are shared client+server.
- Strict loader separation:
  - The 3 `kotlinforforge` mods (`appliedcreate`, `ae2_mega_things`, `tacztweaks`)
    fuse ONLY into `KotlinAddons-Suite-26.4.jar` (`modLoader = "kotlinforforge"`).
  - All other 19 suites use `modLoader = "javafml"`.
- Strict exclusion guard:
  - Hard-fails if any excluded modId (`gundb`, `taczmeshloader`, `just_enough_tacz`,
    `k_turrets`, `satako`, `adlods`, `tacz_fallout`, `berezka_api`, `myotus`,
    `rarcompat`, `placers`, `bblcore`, `roomopolis`, `ae2jeiintegration`,
    `mtsofficialpack`, `oamp`, `repair`, `saltyfishairline`, `new_cars`, `elitex`,
    `gravestonecurioscompat`, `cpm`) appears in any input or output JAR.
- Multi-mod fusion safety:
  - Splits colliding `META-INF/enumextensions.json` per owning modId so NeoForge FML
    prefix validation succeeds (`Mekanism-Suite`: `mekanism` -> `META-INF/enumextensions.json`
    [27 entries], `mekmm` -> `META-INF/enumextensions_mekmm.json` [6 entries]).
  - Strips the 112 dead `data/mekanism_extras/` `mekmm`-compat factory recipes (56)
    and block loot tables (56) referencing unregistered 26.4 factory blocks.
  - Prefers `appliedsoul`'s MC 26.4 `data/megacells/recipe/cells/mega_soul_cell_housing.json`
    (`"ingredient"`) over `AE2-Suite`'s dormant legacy `"fluid"` copy.
  - Automatically stamps explicit `modid="..."` onto unscoped `@EventBusSubscriber`
    classes (`TaCZ-Suite`, `SecurityCraft`, etc.).
  - Preserves `ZIP_STORED` for all `META-INF/jarjar/*.jar`, strips `.SF/.RSA/.DSA/.EC`
    signatures, merges tags/atlases/data_maps/services/ATs/pack.mcmeta, and renames
    colliding root media (`icon.png`/`logo.png`) while rewriting `[[mods]].logoFile`.

Usage:
  python -B port/tools/fuse_k30_tech_suites_26_4.py --apply \\
      --parent-dir <v1.0.51_ALL_dir> \\
      --ports-dir <k30_ports_dir> \\
      --audited-dir <k30_audited_dir> \\
      --out-dir <k30_suites_out_dir> \\
      [--assemble-all <k30_ALL_out_dir>] [--report <manifest.json>]

  python -B port/tools/fuse_k30_tech_suites_26_4.py --check \\
      --out-dir <k30_suites_dir>

Exit codes: 0 ok, 1 check mismatch / pending, 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import tomllib
import zipfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fuse_v5_suites_26_4 as fv5  # noqa: E402

ENTRY_TIMESTAMP = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

# Strict K30 exclusion list (must NEVER appear in any fused suite or assembled pool).
EXCLUDED_K30_MODS: frozenset[str] = frozenset(
    {
        "gundb",
        "taczmeshloader",
        "just_enough_tacz",
        "k_turrets",
        "satako",
        "adlods",
        "tacz_fallout",
        "berezka_api",
        "myotus",
        "rarcompat",
        "placers",
        "bblcore",
        "roomopolis",
        "ae2jeiintegration",
        "mtsofficialpack",
        "oamp",
        "repair",
        "saltyfishairline",
        "new_cars",
        "elitex",
        "gravestonecurioscompat",
        "cpm",
    }
)

# Standalone parent JARs replaced by renamed fused K30 suites in the combined pool.
REPLACED_PARENT_JARS: frozenset[str] = frozenset(
    {
        "oritech-2.0.0-exp18.jar",
        "productivebees-26.4-13.13.0.jar",
        "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
    }
)

# The 14 mekmm factory types across 4 mekanism_extras tiers (4 x 14 x 2 = 112 dead JSONs).
MEKANISM_EXTRAS_TIERS: tuple[str, ...] = ("absolute", "cosmic", "infinite", "supreme")
MEKANISM_EXTRAS_DEAD_MEKMM_FACTORIES: tuple[str, ...] = (
    "centrifuging",
    "chemical_infusing",
    "crystallizing",
    "dissolving",
    "lathing",
    "liquifying",
    "oxidizing",
    "planting",
    "pressurised_reacting",
    "recycling",
    "replicating",
    "rolling_mill",
    "stamping",
    "washing",
)


def is_dead_mekanism_extras_mekmm_entry(name: str) -> bool:
    if name.startswith("data/mekanism_extras/recipe/compat/mekmm/factory/") and name.endswith(".json"):
        return True
    if name.startswith("data/mekanism_extras/loot_table/blocks/") and name.endswith("_factory.json"):
        stem = Path(name).stem  # <tier>_<type>_factory
        for tier in MEKANISM_EXTRAS_TIERS:
            prefix = f"{tier}_"
            if stem.startswith(prefix) and stem.endswith("_factory"):
                ftype = stem[len(prefix) : -len("_factory")]
                if ftype in MEKANISM_EXTRAS_DEAD_MEKMM_FACTORIES:
                    return True
    return False


@dataclass(frozen=True)
class K30SuiteSpec:
    output: str
    side: str  # "shared" or "client"
    parent: str | None  # filename in --parent-dir, or None for brand-new suite/standalone
    additions: tuple[tuple[str, str], ...]  # (("ports"|"audited", filename), ...)
    expected_k30_mods: tuple[str, ...]
    mod_loader: str = "javafml"
    prefer_later: tuple[str, ...] = ()
    keep_first_collisions: tuple[str, ...] = ()
    split_enum_extensions: bool = False
    strip_dead_mekanism_extras: bool = False


# Complete reproducible specification for all 20 K30 suites / 56 K30 mods.
K30_SUITE_SPECS: tuple[K30SuiteSpec, ...] = (
    K30SuiteSpec(
        output="AE2-Suite-26.4.jar",
        side="shared",
        parent="AE2-Suite-26.4.jar",
        additions=(
            ("audited", "createpackage-1.0.0-mc26.4.jar"),
            ("audited", "ae2_draconic_fusion_autocrafter-26.4-0.1.7.jar"),
            ("audited", "applied_extended_crafting-26.4-1.2.0.jar"),
            ("audited", "appliedsoul-26.4-build.1.jar"),
            ("audited", "soulplied_energistics-26.4-1.0.3.jar"),
            ("audited", "applied_ammo_box-1.2.5-mc26.4.jar"),
            ("audited", "appliedsticks-26.4-3.0.0.jar"),
            ("audited", "polyeng-0.4.1-mc26.4.jar"),
            ("audited", "rechiseledae-26.4-1.0.1.jar"),
            ("audited", "ae2things-1.4.2-mc26.4.jar"),
            ("audited", "ae2extras-26.4-1.0.0.jar"),
            ("audited", "ae2ct-26.4-1.1.1.jar"),
            ("audited", "ae2growthtiers-26.4-2.3.0.jar"),
            ("audited", "ae2qolrecipes-1.3.0-mc26.4.jar"),
            ("audited", "aipatternforge-26.4-1.3.3.jar"),
            ("audited", "applied-generators-26.4-0.3.4.jar"),
            ("audited", "recursiveae2patternprovider-26.4-1.1.3.jar"),
            ("ports", "advancedae_addon-26.4.jar"),
        ),
        expected_k30_mods=(
            "createpackage",
            "ae2_draconic_fusion_autocrafter",
            "applied_extended_crafting",
            "appliedsoul",
            "soulplied_energistics",
            "applied_ammo_box",
            "appliedsticks",
            "polyeng",
            "rechiseledae",
            "ae2things",
            "ae2extras",
            "ae2ct",
            "ae2growthtiers",
            "ae2qolrecipes",
            "aipatternforge",
            "appgen",
            "recursiveae2patternprovider",
            "advancedae_addon",
        ),
        prefer_later=("data/megacells/recipe/cells/mega_soul_cell_housing.json",),
        keep_first_collisions=(
            "assets/ae2/screens/schema.json",
            "assets/ae2/screens/set_output_sides.json",
            "assets/ae2/textures/xei/xei_icons.png",
        ),
    ),
    K30SuiteSpec(
        output="CC-Suite-26.4.jar",
        side="shared",
        parent="CC-Suite-26.4.jar",
        additions=(
            ("ports", "dysoncubeproject-26.4.jar"),
            ("ports", "ccdysoncube-26.4.jar"),
        ),
        expected_k30_mods=("dysoncubeproject", "ccdysoncube"),
    ),
    K30SuiteSpec(
        output="ClientQoL-Suite-26.4.jar",
        side="client",
        parent="ClientQoL-Suite-26.4.jar",
        additions=(
            ("audited", "BEB-neoforge-26.4-7.0.0.jar"),
            ("audited", "createjeicompat-1.0.3-mc26.4.jar"),
        ),
        expected_k30_mods=("beb", "createjeicompat"),
    ),
    K30SuiteSpec(
        output="Create-Suite-26.4.jar",
        side="shared",
        parent="Create-Suite-26.4.jar",
        additions=(("audited", "create_mekanism_compat-0.1.21.jar"),),
        expected_k30_mods=("create_mekanism_compat",),
    ),
    K30SuiteSpec(
        output="Darkhax-Suite-26.4.jar",
        side="shared",
        parent="Darkhax-Suite-26.4.jar",
        additions=(("audited", "botanypotsmystical-neoforge-26.4-26.4.0.0.jar"),),
        expected_k30_mods=("botanypotsmystical",),
    ),
    K30SuiteSpec(
        output="ExtremeReactors-Suite-26.4.jar",
        side="shared",
        parent="ExtremeReactors-Suite-26.4.jar",
        additions=(("audited", "er2create-1.0.4-mc26.4.jar"),),
        expected_k30_mods=("er2create",),
    ),
    K30SuiteSpec(
        output="FTB-Suite-26.4.jar",
        side="shared",
        parent="FTB-Suite-26.4.jar",
        additions=(("ports", "ftbjeiextras-26.4.jar"),),
        expected_k30_mods=("ftbjeiextras",),
    ),
    K30SuiteSpec(
        output="ImmersiveEngineering-Suite-26.4.jar",
        side="shared",
        parent="ImmersiveEngineering-Suite-26.4.jar",
        additions=(
            ("audited", "immersive_mechanical-26.4-0.0.0-pre6.jar"),
            ("audited", "mysticalengineering-1.0.1-mc26.4.jar"),
            ("ports", "immersivecooking-26.4.jar"),
        ),
        expected_k30_mods=("immersive_mechanical", "mysticalengineering", "immersivecooking"),
        keep_first_collisions=("assets/immersiveengineering/manual/autoload.json",),
    ),
    K30SuiteSpec(
        output="JustDireThings-Suite-26.4.jar",
        side="shared",
        parent=None,
        additions=(
            ("ports", "justdirethings-26.4.jar"),
            ("ports", "jdte-26.4.jar"),
            ("ports", "jdttimeaccelerators-26.4.jar"),
        ),
        expected_k30_mods=("justdirethings", "jdte", "jdttimeaccelerators"),
    ),
    K30SuiteSpec(
        output="KotlinAddons-Suite-26.4.jar",
        side="shared",
        parent="KotlinAddons-Suite-26.4.jar",
        additions=(
            ("audited", "appliedcreate-1.1.8-mc26.4.jar"),
            ("audited", "ae2_mega_things-26.4-2.0.4.jar"),
            ("audited", "tacz-tweaks-3.0.0-alpha.13+26.4-neoforge.jar"),
        ),
        expected_k30_mods=("appliedcreate", "ae2_mega_things", "tacztweaks"),
        mod_loader="kotlinforforge",
    ),
    K30SuiteSpec(
        output="Mekanism-Suite-26.4.jar",
        side="shared",
        parent="Mekanism-Suite-26.4.jar",
        additions=(
            ("audited", "mekmm-1.4.3-mc26.4.jar"),
            ("audited", "mekapumps-26.4.0-1.0.2.jar"),
            ("audited", "atmosphericwatergenerator-1.0.12-mc26.4.jar"),
            ("ports", "mekanism_water_provider-26.4.jar"),
            ("ports", "remotedesk-26.4.jar"),
        ),
        expected_k30_mods=(
            "mekmm",
            "mekapumps",
            "atmosphericwatergenerator",
            "mekanism_water_provider",
            "remotedesk",
        ),
        split_enum_extensions=True,
        strip_dead_mekanism_extras=True,
    ),
    K30SuiteSpec(
        output="Oritech-Suite-26.4.jar",
        side="shared",
        parent="oritech-2.0.0-exp18.jar",
        additions=(("audited", "oritechthings-26.4-0.1.9.jar"),),
        expected_k30_mods=("oritechthings",),
    ),
    K30SuiteSpec(
        output="Placebo-Suite-26.4.jar",
        side="shared",
        parent="Placebo-Suite-26.4.jar",
        additions=(
            ("audited", "hostileneuralnetworks-26.4-7.1.0.jar"),
            ("ports", "apothic_spawners-26.4.jar"),
        ),
        expected_k30_mods=("hostilenetworks", "apothic_spawners"),
    ),
    K30SuiteSpec(
        output="ProductiveBees-Suite-26.4.jar",
        side="shared",
        parent="productivebees-26.4-13.13.0.jar",
        additions=(("audited", "modularbees-26.4-3.4-neoforge.jar"),),
        expected_k30_mods=("modularbees",),
    ),
    K30SuiteSpec(
        output="QoL-Bundle-26.4.jar",
        side="shared",
        parent="QoL-Bundle-26.4.jar",
        additions=(("audited", "elevatorid-neoforge-26.4-1.16.8.jar"),),
        expected_k30_mods=("elevatorid",),
    ),
    K30SuiteSpec(
        output="SecurityCraft-26.4.jar",
        side="shared",
        parent=None,
        additions=(("audited", "securitycraft-26.4-1.10.2.1-beta1.jar"),),
        expected_k30_mods=("securitycraft",),
    ),
    K30SuiteSpec(
        output="Storage-Addons-Suite-26.4.jar",
        side="shared",
        parent="Storage-Addons-Suite-26.4.jar",
        additions=(
            ("audited", "simplequarries-1.0.4-mc26.4.jar"),
            ("audited", "quantum_quarry-1.1.0-mc26.4.jar"),
            ("audited", "lava_generator-1.0.1-mc26.4.jar"),
        ),
        expected_k30_mods=("simplequarries", "quantum_quarry", "lava_generator"),
    ),
    K30SuiteSpec(
        output="SuperMartijn642-Suite-26.4.jar",
        side="shared",
        parent="SuperMartijn642-Suite-26.4.jar",
        additions=(("ports", "entangled-26.4.jar"),),
        expected_k30_mods=("entangled",),
    ),
    K30SuiteSpec(
        output="TaCZ-Suite-26.4.jar",
        side="shared",
        parent="tacz-neoforge-26.4-1.2.0-hotfix2.jar",
        additions=(
            ("audited", "taczaddon-1.2.0-neoforge-26.4.jar"),
            ("audited", "curios_for_ammo_box-26.4-1.2.3.jar"),
            ("audited", "tacz_tactical_breaching-neoforge-26.4-1.0.7.jar"),
            ("audited", "lrtactical-neoforge-26.4-0.4.4.jar"),
        ),
        expected_k30_mods=(
            "taczaddon",
            "curios_for_ammo_box",
            "tacz_tactical_breaching",
            "lrtactical",
        ),
    ),
    K30SuiteSpec(
        output="Titanium-Suite-26.4.jar",
        side="shared",
        parent="Titanium-Suite-26.4.jar",
        additions=(
            ("audited", "industrial-foregoing-souls-26.4-1.10.7.jar"),
            ("audited", "mifa-2.1.0-mc26.4.jar"),
        ),
        expected_k30_mods=("industrialforegoingsouls", "mifa"),
    ),
)


def _rewrite_toml_enum_extensions(raw_toml: bytes, mod_id: str, new_path: str) -> bytes:
    """Update enumExtensions on [[mods]] modId=<mod_id> inside a neoforge.mods.toml."""
    doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
    for mod in doc.get("mods", []):
        if mod.get("modId") == mod_id:
            mod["enumExtensions"] = new_path
    text = fv5.serialize_toml(doc)
    tomllib.loads(text)
    return text.encode("utf-8")


def _resolve_inputs(
    spec: K30SuiteSpec,
    parent_dir: Path,
    ports_dir: Path,
    audited_dir: Path,
) -> list[Path]:
    paths: list[Path] = []
    if spec.parent is not None:
        p = parent_dir / spec.parent
        if not p.is_file():
            raise FileNotFoundError(f"{spec.output}: parent JAR not found: {p}")
        paths.append(p)
    roots = {"ports": ports_dir, "audited": audited_dir}
    for bucket, fname in spec.additions:
        p = roots[bucket] / fname
        if not p.is_file():
            raise FileNotFoundError(f"{spec.output}: {bucket} JAR not found: {p}")
        paths.append(p)
    return paths


def fuse_k30_suite(
    spec: K30SuiteSpec,
    parent_dir: Path,
    ports_dir: Path,
    audited_dir: Path,
    out_dir: Path,
) -> dict:
    t0 = time.perf_counter()
    input_paths = _resolve_inputs(spec, parent_dir, ports_dir, audited_dir)
    prefer_later = set(spec.prefer_later)
    keep_first = set(spec.keep_first_collisions)

    warnings: list[str] = []
    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    kubejs_plugins_chunks: list[tuple[str, bytes]] = []
    enum_ext_chunks: list[tuple[str, bytes]] = []
    split_enum_files: dict[str, bytes] = {}
    pack_mcmeta_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    extra_manifest_mixins: list[str] = []
    logo_renames: dict[tuple[str, str], str] = {}
    jij_by_coord: dict[str, tuple[str, dict, bytes, str]] = {}

    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []
    ebs_scoped_count = 0
    dedup_identical = 0
    stripped_signatures = 0
    stripped_dead_extras = 0
    class_count = 0

    for idx, jar_path in enumerate(input_paths):
        jar_name = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = zf.namelist()
            if "META-INF/neoforge.mods.toml" not in names:
                raise ValueError(f"{spec.output}: input {jar_name} lacks META-INF/neoforge.mods.toml")
            raw_toml = zf.read("META-INF/neoforge.mods.toml")
            doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
            jar_mod_ids = [m["modId"] for m in doc.get("mods", []) if m.get("modId")]
            banned = sorted(set(jar_mod_ids) & EXCLUDED_K30_MODS)
            if banned:
                raise ValueError(f"{spec.output}: input {jar_name} contains excluded modId(s): {banned}")
            primary_mod_id = jar_mod_ids[0] if len(jar_mod_ids) == 1 else None

            # Per-mod enumExtensions splitting (e.g. Mekanism-Suite: mekmm -> enumextensions_mekmm.json)
            per_mod_enum_target: str | None = None
            if (
                spec.split_enum_extensions
                and idx > 0
                and primary_mod_id is not None
                and "META-INF/enumextensions.json" in names
            ):
                per_mod_enum_target = f"META-INF/enumextensions_{primary_mod_id}.json"
                raw_toml = _rewrite_toml_enum_extensions(raw_toml, primary_mod_id, per_mod_enum_target)

            toml_docs.append((jar_name, raw_toml))

            if "META-INF/MANIFEST.MF" in names:
                raw_mf = zf.read("META-INF/MANIFEST.MF")
                manifests.append((jar_name, raw_mf))
                mh = fv5.parse_manifest_headers(raw_mf)
                mf_mx = mh.get("MixinConfigs")
                if mf_mx:
                    for item in mf_mx.split(","):
                        c = item.strip()
                        if c and c not in extra_manifest_mixins:
                            extra_manifest_mixins.append(c)

            jij_paths_in_jar: set[str] = set()
            if "META-INF/jarjar/metadata.json" in names:
                jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
                for je in jj.get("jars", []):
                    jpath = je.get("path", "")
                    if jpath:
                        jij_paths_in_jar.add(jpath)
                    ident = je.get("identifier", {})
                    coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                    if jpath not in names:
                        raise ValueError(f"{spec.output}: missing nested JiJ {jpath} in {jar_name}")
                    ver = je.get("version", {}).get("artifactVersion", "")
                    jbytes = zf.read(jpath)
                    if coord in jij_by_coord:
                        prev_ver, _pe, _pb, _pj = jij_by_coord[coord]
                        if fv5.version_sort_key(ver) > fv5.version_sort_key(prev_ver):
                            jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)
                    else:
                        jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if fv5.is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if (
                    name
                    in (
                        "META-INF/neoforge.mods.toml",
                        "META-INF/MANIFEST.MF",
                        "META-INF/jarjar/metadata.json",
                    )
                    or name.startswith("META-INF/jarjar/")
                    or name in jij_paths_in_jar
                ):
                    continue
                if spec.strip_dead_mekanism_extras and is_dead_mekanism_extras_mekmm_entry(name):
                    stripped_dead_extras += 1
                    continue

                data = zf.read(name)

                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jar_name, data))
                    continue
                if name.startswith("META-INF/services/"):
                    services.setdefault(name, []).append((jar_name, data))
                    continue
                if name == "kubejs.plugins.txt":
                    kubejs_plugins_chunks.append((jar_name, data))
                    continue
                if name == "META-INF/enumextensions.json":
                    if per_mod_enum_target is not None:
                        split_enum_files[per_mod_enum_target] = data
                    else:
                        enum_ext_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_mcmeta_chunks.append((jar_name, data))
                    continue

                if name.endswith(".class"):
                    if primary_mod_id is not None:
                        data, changed = fv5.scope_event_bus_subscriber(data, primary_mod_id)
                        if changed:
                            ebs_scoped_count += 1
                    pkg = name.rsplit("/", 1)[0] if "/" in name else ""
                    if pkg in pkg_owner and pkg_owner[pkg] != jar_name:
                        split_packages.add((pkg, pkg_owner[pkg], jar_name))
                    else:
                        pkg_owner.setdefault(pkg, jar_name)

                if name in entries:
                    prev_jar, prev_data = entries[name]
                    if prev_data == data:
                        dedup_identical += 1
                        continue
                    if fv5.is_skipped_metadata(name):
                        continue
                    if name in prefer_later:
                        entries[name] = (jar_name, data)
                        continue
                    if name in keep_first:
                        continue
                    if name in fv5.COLLIDABLE_ROOT_MEDIA:
                        prefix_id = (jar_mod_ids[0] if jar_mod_ids else Path(jar_name).stem).replace("-", "_")
                        renamed = f"{prefix_id}_{name}"
                        logo_renames[(jar_name, name)] = renamed
                        entries[renamed] = (jar_name, data)
                        continue
                    if fv5.is_tag_json(name) or fv5.is_atlas_json(name) or fv5.is_datamap_json(name):
                        json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if name.endswith(".class"):
                        class_collisions.append((name, prev_jar, jar_name))
                        continue
                    resource_collisions.append((name, prev_jar, jar_name))
                    continue

                entries[name] = (jar_name, data)

    if split_packages:
        sample = ", ".join(f"{p} ({a} vs {b})" for p, a, b in sorted(split_packages)[:5])
        raise ValueError(f"{spec.output}: {len(split_packages)} split package(s): {sample}")
    if class_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in class_collisions[:5])
        raise ValueError(f"{spec.output}: {len(class_collisions)} class collision(s): {sample}")
    if resource_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in resource_collisions[:5])
        raise ValueError(f"{spec.output}: {len(resource_collisions)} unhandled resource collision(s): {sample}")

    merged_json_count = 0
    for path, chunks in json_collisions.items():
        if fv5.is_tag_json(path):
            mb = fv5.merge_tag_json(chunks, warnings, path)
        elif fv5.is_atlas_json(path):
            mb = fv5.merge_atlas_json(chunks)
        else:
            mb = fv5.merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", mb)
        merged_json_count += 1

    at_bytes = None
    at_rule_count = 0
    if at_chunks:
        at_bytes, at_rule_count = fv5.merge_accesstransformers(at_chunks)

    bundle_name = Path(spec.output).stem
    toml_bytes, mod_ids, mixin_cfgs, at_files = fv5.merge_neoforge_toml(
        toml_docs=toml_docs,
        expected_loader=spec.mod_loader,
        has_default_at=bool(at_bytes),
        extra_manifest_mixins=extra_manifest_mixins,
        logo_renames=logo_renames,
        all_entry_names=set(entries.keys()),
    )

    missing_expected = sorted(set(spec.expected_k30_mods) - set(mod_ids))
    if missing_expected:
        raise ValueError(f"{spec.output}: missing expected K30 modId(s): {missing_expected}")
    leaked_excluded = sorted(set(mod_ids) & EXCLUDED_K30_MODS)
    if leaked_excluded:
        raise ValueError(f"{spec.output}: excluded modId(s) leaked into output: {leaked_excluded}")

    manifest_bytes = fv5.merge_manifest(manifests, bundle_name)
    pack_mcmeta_bytes = fv5.merge_pack_mcmeta(pack_mcmeta_chunks, bundle_name)

    all_out_names = set(entries.keys()) | set(split_enum_files.keys())
    if at_bytes is not None:
        all_out_names.add("META-INF/accesstransformer.cfg")
    if enum_ext_chunks:
        all_out_names.add("META-INF/enumextensions.json")
    for mcfg in mixin_cfgs:
        if mcfg not in all_out_names:
            raise ValueError(f"{spec.output}: declared mixin config missing from jar: {mcfg}")
    for atf in at_files:
        if atf not in all_out_names:
            raise ValueError(f"{spec.output}: declared accessTransformer missing from jar: {atf}")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / spec.output
    tmp_path = out_dir / (spec.output + ".tmp")

    out_entries: dict[str, bytes] = {
        "META-INF/MANIFEST.MF": manifest_bytes,
        "META-INF/neoforge.mods.toml": toml_bytes,
    }
    if at_bytes is not None:
        out_entries["META-INF/accesstransformer.cfg"] = at_bytes
    for svc_path, chunks in services.items():
        out_entries[svc_path] = fv5.merge_services(chunks)
    if kubejs_plugins_chunks:
        out_entries["kubejs.plugins.txt"] = fv5.merge_line_list(kubejs_plugins_chunks)
    if enum_ext_chunks:
        out_entries["META-INF/enumextensions.json"] = fv5.merge_enum_extensions(enum_ext_chunks)
    for ep, eb in split_enum_files.items():
        out_entries[ep] = eb
    if pack_mcmeta_bytes is not None:
        out_entries["pack.mcmeta"] = pack_mcmeta_bytes

    if jij_by_coord:
        jij_list = []
        used_paths: set[str] = set()
        for coord in sorted(jij_by_coord):
            _ver, je, jbytes, _src = jij_by_coord[coord]
            jpath = je["path"]
            if jpath in used_paths:
                raise ValueError(f"{spec.output}: duplicate JiJ path {jpath}")
            used_paths.add(jpath)
            jij_list.append(je)
            out_entries[jpath] = jbytes
        out_entries["META-INF/jarjar/metadata.json"] = (
            json.dumps({"jars": jij_list}, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")

    for name, (_src, data) in entries.items():
        if name in out_entries:
            raise ValueError(f"{spec.output}: internal entry collision on {name}")
        out_entries[name] = data

    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        for name in sorted(out_entries):
            if name.endswith(".class"):
                class_count += 1
            zi = zipfile.ZipInfo(name, date_time=ENTRY_TIMESTAMP)
            if name.endswith(".jar"):
                zi.compress_type = zipfile.ZIP_STORED
                out_zf.writestr(zi, out_entries[name])
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                out_zf.writestr(zi, out_entries[name], compresslevel=DEFLATE_LEVEL)

    os.replace(tmp_path, out_path)
    fv5.verify_jar_integrity(out_path, expected_mod_ids=mod_ids)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "output": spec.output,
        "side": spec.side,
        "mod_loader": spec.mod_loader,
        "parent": spec.parent,
        "additions": [f"{b}/{f}" for b, f in spec.additions],
        "expected_k30_mods": list(spec.expected_k30_mods),
        "mod_count": len(mod_ids),
        "class_count": class_count,
        "mixin_count": len(mixin_cfgs),
        "at_files": at_files,
        "at_rules": at_rule_count,
        "jij_count": len(jij_by_coord),
        "ebs_scoped": ebs_scoped_count,
        "json_merged": merged_json_count,
        "logo_renames": len(logo_renames),
        "stripped_dead_extras": stripped_dead_extras,
        "stripped_signatures": stripped_signatures,
        "dedup_identical": dedup_identical,
        "warnings": warnings,
        "size": out_path.stat().st_size,
        "sha256": fv5.sha256_file(out_path),
        "elapsed_ms": elapsed_ms,
    }


def check_k30_suites(out_dir: Path) -> int:
    errors: list[str] = []
    seen_k30: set[str] = set()
    client_only_mods = {"beb", "createjeicompat"}

    for spec in K30_SUITE_SPECS:
        jp = out_dir / spec.output
        if not jp.is_file():
            errors.append(f"MISSING suite: {spec.output}")
            continue
        try:
            info = fv5.verify_jar_integrity(jp)
        except Exception as exc:
            errors.append(f"INVALID {spec.output}: {exc}")
            continue

        mod_ids = set(info["mod_ids"])
        with zipfile.ZipFile(jp, "r") as zf:
            doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            actual_loader = doc.get("modLoader", "javafml")
            if actual_loader != spec.mod_loader:
                errors.append(f"{spec.output}: modLoader={actual_loader!r}, expected {spec.mod_loader!r}")
            names = set(zf.namelist())
            if spec.split_enum_extensions:
                if "META-INF/enumextensions_mekmm.json" not in names:
                    errors.append(f"{spec.output}: missing split META-INF/enumextensions_mekmm.json")
            if spec.strip_dead_mekanism_extras:
                leftover = [n for n in names if is_dead_mekanism_extras_mekmm_entry(n)]
                if leftover:
                    errors.append(f"{spec.output}: {len(leftover)} dead mekanism_extras mekmm JSONs remain")

        missing = sorted(set(spec.expected_k30_mods) - mod_ids)
        if missing:
            errors.append(f"{spec.output}: missing K30 modId(s): {missing}")
        banned = sorted(mod_ids & EXCLUDED_K30_MODS)
        if banned:
            errors.append(f"{spec.output}: excluded modId(s) present: {banned}")
        if spec.side == "shared":
            leaked_client = sorted(mod_ids & client_only_mods)
            if leaked_client:
                errors.append(f"{spec.output}: client-only modId(s) leaked into shared suite: {leaked_client}")

        seen_k30.update(set(spec.expected_k30_mods) & mod_ids)

    expected_total = sum(len(s.expected_k30_mods) for s in K30_SUITE_SPECS)
    if errors:
        for e in errors:
            print(f"CHECK FAIL: {e}", file=sys.stderr)
        return 1
    print(
        f"OK: verified {len(K30_SUITE_SPECS)}/20 K30 suites | "
        f"K30 mods={len(seen_k30)}/{expected_total} | excluded=0 | client_only_leaks=0"
    )
    return 0


def assemble_all_pool(parent_dir: Path, suites_dir: Path, all_out_dir: Path) -> int:
    all_out_dir.mkdir(parents=True, exist_ok=True)
    suite_names = {s.output for s in K30_SUITE_SPECS}
    copied = 0
    for jar in sorted(parent_dir.glob("*.jar")):
        if jar.name in REPLACED_PARENT_JARS or jar.name in suite_names:
            continue
        shutil.copy2(jar, all_out_dir / jar.name)
        copied += 1
    for spec in K30_SUITE_SPECS:
        src = suites_dir / spec.output
        if not src.is_file():
            raise FileNotFoundError(f"Missing fused suite for assembly: {src}")
        shutil.copy2(src, all_out_dir / spec.output)
        copied += 1
    return copied


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic OalgoCraft 26.4 K30 Tech & Compat Suite Fusion Tool.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Fuse all 20 K30 suites into --out-dir")
    mode.add_argument("--check", action="store_true", help="Verify all 20 K30 suites in --out-dir")
    parser.add_argument("--parent-dir", type=Path, help="v1.0.51 base pool directory (required for --apply)")
    parser.add_argument("--ports-dir", type=Path, help="K30 ported JARs directory (required for --apply)")
    parser.add_argument("--audited-dir", type=Path, help="K30 audited JARs directory (required for --apply)")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output directory for the 20 K30 suites")
    parser.add_argument("--assemble-all", type=Path, help="Optional directory to assemble the full client/R2 pool")
    parser.add_argument("--report", type=Path, help="Optional JSON summary report path")
    args = parser.parse_args()

    if args.check:
        return check_k30_suites(args.out_dir)

    if not (args.parent_dir and args.ports_dir and args.audited_dir):
        parser.error("--apply requires --parent-dir, --ports-dir, and --audited-dir")

    t_all = time.perf_counter()
    results = []
    try:
        for spec in K30_SUITE_SPECS:
            res = fuse_k30_suite(spec, args.parent_dir, args.ports_dir, args.audited_dir, args.out_dir)
            results.append(res)
            print(
                f"  [{res['side']:6s}|{res['mod_loader']:14s}] {res['output']:36s} "
                f"k30=+{len(res['expected_k30_mods']):2d} mods={res['mod_count']:2d} "
                f"cls={res['class_count']:5d} ebs={res['ebs_scoped']:2d} "
                f"{res['size'] // 1024:6d}KB ({res['elapsed_ms']}ms)"
            )
        assembled = 0
        if args.assemble_all:
            assembled = assemble_all_pool(args.parent_dir, args.out_dir, args.assemble_all)
        total_k30 = sum(len(s.expected_k30_mods) for s in K30_SUITE_SPECS)
        summary = {
            "suites_built": len(results),
            "k30_mods_fused": total_k30,
            "total_ebs_scoped": sum(r["ebs_scoped"] for r in results),
            "total_dead_mekanism_extras_stripped": sum(r["stripped_dead_extras"] for r in results),
            "assembled_pool_jars": assembled,
            "total_elapsed_s": round(time.perf_counter() - t_all, 2),
            "suites": results,
        }
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(
            f"\nSUMMARY: {len(results)}/20 K30 suites built ({total_k30} K30 mods) in {summary['total_elapsed_s']}s | "
            f"ebs_scoped={summary['total_ebs_scoped']} | dead_extras_stripped={summary['total_dead_mekanism_extras_stripped']}"
            + (f" | assembled_pool={assembled}" if assembled else "")
        )
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
