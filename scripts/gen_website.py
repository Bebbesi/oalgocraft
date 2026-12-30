#!/usr/bin/env python3
"""Build the data file and images of the static OalgoCraft website (Website/).

Everything the site shows about quests, recipes, gear, Ages, dimensions and mods is read here from the pack sources,
so the pages never repeat numbers by hand:

  quests/content/age_*.json            quest chapters (English text, tasks, rewards, dependencies)
  config/oalgocraft/ages.json          Age names, colours, item/namespace/dimension Ages
  kubejs/server_scripts/*.js           recipes, captured by running the script in Node with a stub `event`
  kubejs/startup_scripts/*.js          gear registration, captured the same way and checked against gear_spec.json
  scripts/gear_spec.json               tool, weapon and armour stats
  scripts/modlist.lock.json            the mod list
  config/defaultoptions/keybindings.txt  the pack's curated keys
  port/modlist.26.4.lock.json          Minecraft and NeoForge versions
  the installed client (OALGO_CLIENT)  shipped mod jars, vanilla client jar and asset index: the mod list and the
                                       English names (text only, no textures)

Rules in ages.json for mods that are not in the installed client are left off the pages.

Only OalgoCraft's own art is copied (title screen layers, logo, KubeJS item icons).

Run:  python scripts/gen_website.py      (needs Node.js and an installed client)
"""
from __future__ import annotations

import argparse
import fnmatch
import io
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "Website"
OUT_DATA = WEB / "assets" / "js" / "data.js"
IMG = WEB / "assets" / "img"
PORT_LOCK = ROOT / "port" / "modlist.26.4.lock.json"
LAUNCHER_CSPROJ = ROOT / "launcher" / "OalgoCraft.Launcher.csproj"
PORT_LOCK_DATA = json.loads(PORT_LOCK.read_text(encoding="utf-8"))
MC_VERSION = PORT_LOCK_DATA["mc"]
# The installed client the OalgoCraft Launcher keeps (versions/, assets/, game/mods); OALGO_CLIENT points elsewhere.
_client_env = os.environ.get("OALGO_CLIENT")
_local_app_data = os.environ.get("LOCALAPPDATA")
CLIENT = (Path(_client_env) if _client_env
          else Path(_local_app_data) / "OalgoCraft" / "_client" if _local_app_data
          else None)
MODS = CLIENT / "game" / "mods" if CLIENT else None
CLIENT_JAR = CLIENT / "versions" / MC_VERSION / f"{MC_VERSION}.jar" if CLIENT else None
TITLE_TEX = ROOT / "port" / "mods-src" / "oalgocraft-client" / "src" / "main" / "resources" / "assets" / "oalgocraft_client" / "textures" / "gui" / "title"
ITEM_TEX = ROOT / "kubejs" / "assets" / "oalgocraft" / "textures" / "item"

GEAR_TYPES = ["pickaxe", "axe", "shovel", "hoe", "sword", "spear", "dagger", "greatsword",
              "halberd", "battle_axe", "helmet", "chestplate", "leggings", "boots"]
ARMOR_TYPES = {"helmet", "chestplate", "leggings", "boots"}
TOOL_TYPES = {"pickaxe", "axe", "shovel", "hoe"}

# Common tags used by the recipes: not translatable from a lang file.
TAG_NAMES = {
    "#c:ingots/copper": "Any copper ingot",
    "#c:ingots/bronze": "Any bronze ingot",
    "#c:ingots/steel": "Any steel ingot",
    "#c:ingots/lead": "Any lead ingot",
    "#c:ingots/uranium": "Any uranium ingot",
}

# Items whose name is not under item.<ns>.<path>: the Nourished guide is a Modonomicon book named by its book key.
NAME_KEYS = {"nourished:nourished_book": "book.nourished.nourished_guide.name"}

# Explicit English display names for items whose mod constructs names dynamically or outside en_us.json.
NAME_FALLBACKS = {
    "mts:mts.jerrycan": "Jerrycan",
    "mts:mts.vehiclebench": "Drafting Bench",
    "tacz:ammo_box": "Ammo Box",
}

# Display names of the dimensions in ages.json. The six OalgoCraft ones come from documentation/DIMENSIONS.md.
DIMENSION_NAMES = {
    "minecraft:overworld": "Overworld",
    "minecraft:the_nether": "Nether",
    "minecraft:the_end": "End",
    "the_bumblezone:the_bumblezone": "The Bumblezone",
    "aether:the_aether": "The Aether",
    "bloxysstructures:adventure_realm": "Adventure Realm",
    "undergarden:undergarden": "The Undergarden",
    "irons_spellbooks:pocket_dimension": "Pocket Dimension",
    "deeperdarker:otherside": "Otherside",
    "eternal_starlight:starlight": "Starlight",
    "ad_astra:earth_orbit": "Earth Orbit",
    "ad_astra:moon": "Moon",
    "ad_astra:moon_orbit": "Moon Orbit",
    "ad_astra:mars": "Mars",
    "ad_astra:mars_orbit": "Mars Orbit",
    "ad_astra:venus": "Venus",
    "ad_astra:venus_orbit": "Venus Orbit",
    "ad_astra:mercury": "Mercury",
    "ad_astra:mercury_orbit": "Mercury Orbit",
    "ad_astra:glacio": "Glacio",
    "ad_astra:glacio_orbit": "Glacio Orbit",
    "twilightforest:twilight_forest": "Twilight Forest",
    "arphex:the_crawling": "The Crawling",
    "arphex:the_webrooms": "The Webrooms",
    "macabre:the_pit": "The Pit",
    "macabre:limbo": "Limbo",
    "crimson_curse:drill": "The Drill",
    "compactmachines:compact_world": "Compact Machines",
    "ae2:spatial_storage": "AE2 Spatial Storage",
    "wcwt:practice": "Wireless Practice Room",
    "creatingspace:earth_orbit": "Earth Orbit (Creating Space)",
    "creatingspace:the_moon": "The Moon (Creating Space)",
    "creatingspace:moon_orbit": "Moon Orbit (Creating Space)",
    "creatingspace:mars": "Mars (Creating Space)",
    "creatingspace:mars_orbit": "Mars Orbit (Creating Space)",
    "creatingspace:venus": "Venus (Creating Space)",
    "quantum_quarry:overworld_dimension_mock": "Quantum Quarry (Overworld)",
    "quantum_quarry:nether_dimension_mock": "Quantum Quarry (Nether)",
    "quantum_quarry:end_dimension_mock": "Quantum Quarry (End)",
    "nuclearcraftneohaul:nuclear_wasteland": "Nuclear Wasteland",
    "latexcraft:latex_dimension": "The Latex Dimension",
    "oalgocraft:age07": "The Alchemist's Reach",
    "oalgocraft:age09": "The Voltaic Wastes",
    "oalgocraft:age13": "The Celestial Realm",
    "oalgocraft:age14": "The Fractured Realm",
    "oalgocraft:age15": "Oblivion",
    "oalgocraft:age16": "The Singularity",
}

# Mods shipped outside the legacy 1.21.1/port lock files whose side is known explicitly.
SIDE_OVERRIDES = {
    "aeronautics_bundled": "both",
    "beb": "client",
    "celestech": "both",
    "crash_assistant": "client",
    "gpucraft": "server",
    "fastbench": "both",
    "latexcraft": "both",
    "nuclearcraftneohaul": "both",
    "sable": "both",
    "scalablelux": "both",
    "iris": "client",
    "fancymenu": "client",
    "justzoom": "client",
    "konkrete": "client",
    "melody": "client",
    "sodium": "client",
    "sodium_extra": "client",
    "reeses_sodium_options": "client",
}

# Modrinth datapack JARs whose [[mods]] modId differs from the dimension/data namespace they provide.
NAMESPACE_ALIASES = {
    "mr_crimson_curse": ("crimson_curse",),
}

# Keybinds whose translation key is not in any lang file (Create Jetpack's toggles come from its bundled flight library;
# documentation/INSTALL.md lists them as the second jetpack mod's engine and hover keys).
KEY_FALLBACK = {
    "key.jetpack.toggle_active.description": ("Create Jetpack", "Jetpack: engine on/off"),
    "key.jetpack.toggle_hover.description": ("Create Jetpack", "Jetpack: hover on/off"),
}

KEY_NAMES = {"grave.accent": "`", "comma": ",", "period": ".", "semicolon": ";", "right.bracket": "]",
             "keypad.multiply": "* (numpad)", "left.bracket": "[", "backslash": "\\", "slash": "/",
             "apostrophe": "'", "minus": "-", "equal": "="}
MODIFIER_NAMES = {"ALT": "Alt", "CONTROL": "Ctrl", "SHIFT": "Shift"}


def mods_toml(text: str) -> list[dict]:
    """The [[mods]] entries of a neoforge.mods.toml (not its [[dependencies.*]] blocks)."""
    try:
        return [m for m in tomllib.loads(text).get("mods", []) if isinstance(m, dict) and m.get("modId")]
    except tomllib.TOMLDecodeError:
        out, current = [], None
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("[["):
                current = {} if s.replace(" ", "") == "[[mods]]" else None
                if current is not None:
                    out.append(current)
                continue
            m = re.match(r'(modId|displayName|version)\s*=\s*"([^"]*)"', s)
            if current is not None and m:
                current[m.group(1)] = m.group(2)
        return [m for m in out if m.get("modId")]


def fail(msg: str) -> None:
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


# --------------------------------------------------------------------------------------------- KubeJS capture

RECIPE_STUB = r"""
const vm = require('vm'), fs = require('fs');
const out = {shaped: [], shapeless: []};
const event = {
  shaped: (output, pattern, key) => { out.shaped.push({output, pattern, key}); return {id: () => ({})}; },
  shapeless: (output, ingredients) => { out.shapeless.push({output, ingredients}); return {id: () => ({})}; },
};
const loaded = new Set((process.env.OC_SHIPPED || '').split(','));
const ctx = {ServerEvents: {recipes: cb => cb(event), tags: () => {}}, console,
  Platform: {isLoaded: id => loaded.has(id)}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx, {filename: process.argv[2]});
process.stdout.write(JSON.stringify(out));
"""

STARTUP_STUB = r"""
const vm = require('vm'), fs = require('fs');
const out = {tiers: {}, armor: {}, items: []};
function recorder(record) {
  const proxy = new Proxy({}, {get: (t, prop) => (...args) => {
    record.push([String(prop), args.map(a => typeof a === 'function' ? a() : a)]);
    return proxy;
  }});
  return proxy;
}
const javaClass = name => new Proxy({}, {get: (t, prop) => {
  if (prop === 'of') return (...pairs) => { const m = {}; for (let i = 0; i < pairs.length; i += 2) m[pairs[i]] = pairs[i + 1]; return m; };
  if (prop === 'valueOf') return v => v;
  return String(prop);
}});
const ctx = {
  console,
  // 26.4 has ArmorType; without it the script takes its legacy branch, which registers the same stats as plain calls
  Java: {loadClass: name => {
    if (name === 'net.minecraft.world.item.equipment.ArmorType') throw new Error('not in the stub');
    return javaClass(name);
  }},
  Ingredient: {of: v => v},
  ItemEvents: {toolTierRegistry: cb => cb({add: (id, fn) => { const t = {}; fn(t); out.tiers[id] = t; }})},
  StartupEvents: {registry: (type, cb) => cb({create: (id, kind) => {
    const calls = [];
    if (type === 'armor_material') out.armor[id] = calls; else out.items.push({id, kind: kind || null, calls});
    return recorder(calls);
  }})},
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx, {filename: process.argv[2]});
process.stdout.write(JSON.stringify(out));
"""


def run_node(stub: str, script: Path):
    node = shutil.which("node")
    check(node is not None, "Node.js is required to capture the KubeJS scripts")
    with tempfile.TemporaryDirectory() as tmp:
        stub_path = Path(tmp) / "stub.js"
        stub_path.write_text(stub, encoding="utf-8")
        res = subprocess.run([node, str(stub_path), str(script)], capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 0, f"node failed on {script.name}: {res.stderr}")
    return json.loads(res.stdout)


# --------------------------------------------------------------------------------------------- names

class Names:
    """English translations from the vanilla client, every mod jar and the KubeJS lang files."""

    def __init__(self):
        self.en: dict[str, str] = {}
        self.source: dict[str, str] = {}  # lang key -> jar that translates it
        self.mod_ids: dict[str, dict] = {}  # jar file name -> {"ids": [...], "name": ..., "version": ...}
        self._load_vanilla()
        self._load_mods()
        for base in (ROOT / "kubejs" / "assets").glob("*/lang/en_us.json"):
            self.en.update(load_json(base))

    def _load_vanilla(self):
        check(CLIENT_JAR is not None and CLIENT_JAR.exists(),
              f"missing {CLIENT_JAR or 'OALGO_CLIENT/LOCALAPPDATA'} (vanilla English names)")
        with zipfile.ZipFile(CLIENT_JAR) as z:
            self.en.update(json.loads(z.read("assets/minecraft/lang/en_us.json").decode("utf-8")))

    def _load_mods(self):
        check(MODS is not None and MODS.is_dir(),
              f"missing {MODS or 'OALGO_CLIENT/LOCALAPPDATA'} (mod names)")
        for jar in sorted(MODS.glob("*.jar")):
            try:
                z = zipfile.ZipFile(jar)
            except zipfile.BadZipFile:
                continue
            with z:
                for n in z.namelist():
                    m = re.fullmatch(r"assets/[^/]+/lang/en_us\.json", n)
                    if not m:
                        continue
                    try:
                        data = json.loads(z.read(n).decode("utf-8-sig"))
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if isinstance(data, dict):
                        for k, v in data.items():
                            if isinstance(v, str):
                                self.en.setdefault(k, v)
                                self.source.setdefault(k, jar.name)
                toml = "META-INF/neoforge.mods.toml"
                if toml in z.namelist():
                    mods = mods_toml(z.read(toml).decode("utf-8", "replace"))
                    self.mod_ids[jar.name] = {"ids": [m["modId"] for m in mods], "mods": mods,
                                              "name": mods[0].get("displayName") if mods else None,
                                              "version": mods[0].get("version") if mods else None,
                                              "nested": []}
                    # libraries shipped inside the jar (jar-in-jar) register their own namespaces
                    for inner in z.namelist():
                        if not (inner.startswith("META-INF/jarjar/") and inner.endswith(".jar")):
                            continue
                        try:
                            with zipfile.ZipFile(io.BytesIO(z.read(inner))) as nz:
                                if toml in nz.namelist():
                                    nested = mods_toml(nz.read(toml).decode("utf-8", "replace"))
                                    self.mod_ids[jar.name]["nested"] += [m["modId"] for m in nested]
                        except zipfile.BadZipFile:
                            continue

    def _resolve_item_name(self, ident: str) -> str | None:
        if ident in TAG_NAMES:
            return TAG_NAMES[ident]
        if ident in NAME_FALLBACKS:
            return NAME_FALLBACKS[ident]
        ns, path = ident.split(":", 1)
        for key in (
            f"item.{ns}.{path}",
            f"block.{ns}.{path}",
            f"{ns}.item.{path}",
            f"{ns}.block.{path}",
            NAME_KEYS.get(ident, ""),
        ):
            if key and key in self.en:
                return self.en[key]
        if ns == "storagedrawers":
            for suffix in ("full_drawers_1", "full_drawers_2", "full_drawers_4",
                           "half_drawers_1", "half_drawers_2", "half_drawers_4", "trim"):
                if path.endswith("_" + suffix):
                    mat = path[: -(len(suffix) + 1)]
                    mkey, tkey = f"block.storagedrawers.mat.{mat}", f"block.storagedrawers.type.{suffix}"
                    if mkey in self.en and tkey in self.en:
                        return self.en[tkey].replace("%s", self.en[mkey])
        return None

    def item(self, ident: str) -> dict:
        name = self._resolve_item_name(ident)
        if name is not None:
            return {"name": name}
        fail(f"no name for item {ident}")

    def has_item(self, ident: str) -> bool:
        return self._resolve_item_name(ident) is not None

    def entity(self, ident: str) -> dict:
        ns, path = ident.split(":", 1)
        key = f"entity.{ns}.{path}"
        check(key in self.en, f"no name for entity {ident}")
        return {"name": self.en[key]}

    def key_label(self, key: str) -> str:
        return self.en.get(key) or key


# --------------------------------------------------------------------------------------------- Ages of items

def load_item_tags() -> dict[str, set[str]]:
    """Load item -> tag set from _build/registry/item_tags.tsv or ci/registry/item_tags.tsv.xz."""
    raw_tsv = ROOT / "_build" / "registry" / "item_tags.tsv"
    xz_tsv = ROOT / "ci" / "registry" / "item_tags.tsv.xz"
    out: dict[str, set[str]] = {}
    if raw_tsv.is_file():
        fh = raw_tsv.open("r", encoding="utf-8")
    elif xz_tsv.is_file():
        fh = lzma.open(xz_tsv, "rt", encoding="utf-8")
    else:
        return out
    with fh:
        for idx, line in enumerate(fh):
            line = line.rstrip("\r\n")
            if not line or (idx == 0 and line.startswith("item\t")):
                continue
            ident, sep, tags_csv = line.partition("\t")
            if sep and tags_csv:
                out[ident] = set(tags_csv.split(","))
    return out


class ItemAgeResolver:
    """Matches AgeRules.java precedence: exempt_items -> items -> patterns -> tags -> namespaces -> fallback_age."""

    def __init__(self, ages_cfg: dict, item_tags: dict[str, set[str]] | None = None):
        self.exempt_ids: set[str] = set()
        self.exempt_globs: list[re.Pattern[str]] = []
        for entry in ages_cfg.get("exempt_items", ()):
            if any(ch in entry for ch in "*?[]"):
                self.exempt_globs.append(re.compile(fnmatch.translate(entry)))
            else:
                self.exempt_ids.add(entry)
        self.items: dict[str, int] = ages_cfg["items"]
        self.patterns: list[tuple[re.Pattern[str], int]] = [
            (re.compile(fnmatch.translate(rule["pattern"])), rule["age"])
            for rule in ages_cfg["patterns"]
        ]
        self.tags: list[tuple[str, int]] = list(ages_cfg.get("tags", {}).items())
        self.item_tags: dict[str, set[str]] = item_tags if item_tags is not None else {}
        self.namespaces: dict[str, int] = ages_cfg["namespaces"]
        self.fallback_age: int = ages_cfg["fallback_age"]

    def resolve(self, ident: str) -> int:
        if ident in self.exempt_ids or any(rx.match(ident) for rx in self.exempt_globs):
            return 0
        age = self.items.get(ident)
        if age is not None:
            return age
        for rx, pat_age in self.patterns:
            if rx.match(ident):
                return pat_age
        if self.tags:
            tags = self.item_tags.get(ident)
            if tags:
                for tag, tag_age in self.tags:
                    if tag in tags:
                        return tag_age
        ns = ident.split(":", 1)[0]
        return self.namespaces.get(ns, self.fallback_age)


def item_age(ages_cfg: dict, ident: str, item_tags: dict[str, set[str]] | None = None) -> int:
    """Resolve an item's Age using ages.json (including tag rules when item_tags is provided)."""
    return ItemAgeResolver(ages_cfg, item_tags).resolve(ident)


# --------------------------------------------------------------------------------------------- recipe overlap

STICKISH = {"item:minecraft:stick", "tag:c:rods/wooden"}
COPPERISH = {"item:minecraft:copper_ingot", "tag:c:ingots/copper"}


def ing_set(raw) -> frozenset:
    if isinstance(raw, list):
        return frozenset().union(*(ing_set(r) for r in raw)) if raw else frozenset()
    if isinstance(raw, dict):
        if "item" in raw:
            return frozenset(["item:" + raw["item"]])
        if "tag" in raw:
            return frozenset(["tag:" + raw["tag"]])
        return frozenset([json.dumps(raw, sort_keys=True)])
    if isinstance(raw, str):
        return frozenset(["tag:" + raw[1:]] if raw.startswith("#") else ["item:" + raw])
    return frozenset([str(raw)])


def ing_class(values: frozenset) -> frozenset:
    def one(v):
        if v in STICKISH:
            return "STICK"
        if v in COPPERISH:
            return "COPPER"
        return v
    return frozenset(one(v) for v in values)


def _trim_pattern(pattern: list[str]) -> tuple[tuple[str, ...], int, int, int]:
    """Return (trimmed_rows, height, width, non_empty_count) for a shaped crafting pattern."""
    if not pattern:
        return (), 0, 0, 0
    width = max(len(r) for r in pattern)
    rows = [r.ljust(width) for r in pattern]
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return (), 0, 0, 0
    cols = [i for i in range(width) if any(r[i] != " " for r in rows)]
    lo, hi = cols[0], cols[-1] + 1
    trimmed = tuple(r[lo:hi] for r in rows)
    filled = sum(1 for r in trimmed for ch in r if ch != " ")
    return trimmed, len(trimmed), hi - lo, filled


def _shaped_match(rows_a: tuple[str, ...], k1: dict, rows_b: tuple[str, ...], k2: dict) -> bool:
    for ra, rb in zip(rows_a, rows_b):
        for ca, cb in zip(ra, rb):
            if (ca == " ") != (cb == " "):
                return False
            if ca != " " and not (k1[ca] & k2[cb]):
                return False
    return True


def _key_classes(raw_key: dict) -> dict:
    return {c: ing_class(ing_set(v)) for c, v in raw_key.items()}


def trim(pattern: list[str]) -> list[str]:
    return list(_trim_pattern(pattern)[0])


def same_shaped(p1, k1, p2, k2) -> bool:
    t1, h1, w1, c1 = _trim_pattern(p1)
    t2, h2, w2, c2 = _trim_pattern(p2)
    if (h1, w1, c1) != (h2, w2, c2):
        return False
    kc1 = {c: ing_class(v) for c, v in k1.items()}
    kc2 = {c: ing_class(v) for c, v in k2.items()}
    if _shaped_match(t1, kc1, t2, kc2):
        return True
    mir = tuple(r[::-1] for r in t1)
    return mir != t1 and _shaped_match(mir, kc1, t2, kc2)


def conditions_hold(conds, loaded: set[str]):
    """True/False when NeoForge load conditions can be decided offline, None when they depend on runtime state."""
    result = True
    for c in conds if isinstance(conds, list) else [conds]:
        if not isinstance(c, dict):
            return None
        t = c.get("type")
        if t == "neoforge:mod_loaded":
            v = c.get("modid") in loaded
        elif t == "neoforge:not":
            inner = conditions_hold([c.get("value")], loaded)
            v = None if inner is None else not inner
        elif t in ("neoforge:and", "neoforge:or"):
            parts = [conditions_hold([x], loaded) for x in c.get("values", [])]
            if t == "neoforge:and":
                v = False if False in parts else (None if None in parts else True)
            else:
                v = True if True in parts else (None if None in parts else False)
        elif t == "neoforge:true":
            v = True
        elif t == "neoforge:false":
            v = False
        else:
            v = None
        if v is False:
            return False
        if v is None:
            result = None
    return result


def scan_overlaps(shaped: list[dict], ages_cfg: dict | ItemAgeResolver, names: Names) -> list[dict]:
    """Pairs of shaped recipes that a crafting grid cannot tell apart: inside the pack and against every mod jar."""
    resolver = ages_cfg if isinstance(ages_cfg, ItemAgeResolver) else ItemAgeResolver(ages_cfg)
    loaded = {"minecraft", "neoforge", "kubejs", "oalgocraft"}
    for info in names.mod_ids.values():
        loaded.update(info["ids"])

    ours = []
    ours_by_shape: dict[tuple[int, int, int], list[tuple[int, str, tuple[str, ...], tuple[str, ...], dict]]] = {}
    our_tokens: set = set()
    for idx, r in enumerate(shaped):
        rows, h, w, filled = _trim_pattern(r["pattern"])
        mir = tuple(row[::-1] for row in rows)
        kcls = _key_classes(r["key"])
        for cls_set in kcls.values():
            our_tokens.update(cls_set)
        entry = (idx, r["output"], rows, mir, kcls)
        ours.append(entry)
        ours_by_shape.setdefault((h, w, filled), []).append(entry)

    found = []
    for i, out_a, rows_a, mir_a, kcls_a in ours:
        h, w = len(rows_a), len(rows_a[0]) if rows_a else 0
        filled = sum(1 for row in rows_a for ch in row if ch != " ")
        for j, out_b, rows_b, _, kcls_b in ours_by_shape[(h, w, filled)]:
            if j <= i:
                continue
            if _shaped_match(rows_a, kcls_a, rows_b, kcls_b) or (
                mir_a != rows_a and _shaped_match(mir_a, kcls_a, rows_b, kcls_b)
            ):
                found.append({"a": out_a, "b": out_b, "source": "OalgoCraft (KubeJS)", "conditional": False})

    # OalgoCraft's own jars carry the same gear recipes as KubeJS, so they are not "another mod"
    check(MODS is not None and CLIENT_JAR is not None, "OALGO_CLIENT or LOCALAPPDATA is required to scan overlaps")
    jars = [j for j in sorted(MODS.glob("*.jar")) if not j.name.startswith("oalgocraft-")] + [CLIENT_JAR]
    others_by_shape: dict[tuple[int, int, int], list[tuple[str, tuple[str, ...], dict, str, bool]]] = {}
    for jar in jars:
        try:
            z = zipfile.ZipFile(jar)
        except zipfile.BadZipFile:
            continue
        with z:
            for n in z.namelist():
                if not re.fullmatch(r"data/[^/]+/recipes?/.+\.json", n):
                    continue
                try:
                    d = json.loads(z.read(n).decode("utf-8-sig"))
                except (ValueError, UnicodeDecodeError):
                    continue
                if not isinstance(d, dict) or d.get("type") != "minecraft:crafting_shaped":
                    continue
                active = conditions_hold(d.get("neoforge:conditions", []), loaded)
                if active is False:
                    continue
                pat, key = d.get("pattern"), d.get("key")
                if not pat or not isinstance(key, dict):
                    continue
                res = d.get("result") or {}
                rid = res.get("id") or res.get("item") if isinstance(res, dict) else None
                if not rid:
                    continue
                try:
                    okey_cls = _key_classes(key)
                except TypeError:
                    continue
                # only recipes built from ingredients overlapping our tokens can collide with ours
                if not all(v & our_tokens for v in okey_cls.values()):
                    continue
                orows, oh, ow, ofilled = _trim_pattern(pat)
                if not orows:
                    continue
                others_by_shape.setdefault((oh, ow, ofilled), []).append(
                    (rid, orows, okey_cls, jar.name, active is None)
                )

    for _, out, rows, mir, kcls in ours:
        if out.startswith("oalgocraft:") and all(
                any(t.startswith("item:oalgocraft:") for t in v) for v in kcls.values()):
            continue
        h, w = len(rows), len(rows[0]) if rows else 0
        filled = sum(1 for row in rows for ch in row if ch != " ")
        for rid, orows, okey_cls, jar, uncertain in others_by_shape.get((h, w, filled), ()):
            if _shaped_match(rows, kcls, orows, okey_cls) or (
                mir != rows and _shaped_match(mir, kcls, orows, okey_cls)
            ):
                found.append({"a": out, "b": rid, "source": jar, "conditional": uncertain})

    for f in found:
        f["a_age"] = resolver.resolve(f["a"])
        f["b_age"] = resolver.resolve(f["b"])
        f["b_name"] = names.item(f["b"]) if f["b"].split(":")[0] != "oalgocraft" else None
    return found


def write_favicon(logo: Path, out: Path, ico_out: Path | None = None) -> None:
    """The first letter of the OalgoCraft logo on a square canvas, scaled with nearest neighbour."""
    from PIL import Image
    with Image.open(logo) as raw_img:
        img = raw_img.convert("RGBA")
    with img:
        alpha = img.getchannel("A").point(lambda v: 255 if v > 200 else 0)  # the letters' soft drop shadow joins them
        try:
            w, h = img.size
            cols = [x for x in range(w) if alpha.crop((x, 0, x + 1, h)).getbbox()]
            end = cols[0]
            while end + 1 < w and end + 1 in cols:
                end += 1
            glyph_box = img.crop((cols[0], 0, end + 1, h))
            with glyph_box:
                bbox = glyph_box.getbbox()
                with glyph_box.crop(bbox) as glyph:
                    side = max(glyph.size)
                    with Image.new("RGBA", (side, side), (0, 0, 0, 0)) as canvas:
                        canvas.paste(glyph, ((side - glyph.width) // 2, (side - glyph.height) // 2))
                        with canvas.resize((64, 64), Image.NEAREST) as icon:
                            icon.save(out)
                            # browsers still ask for /favicon.ico at the site root
                            target_ico = ico_out if ico_out is not None else out.parents[2] / "favicon.ico"
                            icon.save(target_ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
        finally:
            alpha.close()


# --------------------------------------------------------------------------------------------- main

def read_release_version() -> str:
    root = ET.parse(LAUNCHER_CSPROJ).getroot()
    ver = root.findtext(".//Version")
    check(bool(ver), f"missing <Version> in {LAUNCHER_CSPROJ}")
    return ver if ver.startswith("v") else f"v{ver}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Build Website/assets/js/data.js and Website/assets/img/.")
    ap.add_argument("--client-jars", type=int, default=None, help="Published client JAR count for meta.client_jars")
    ap.add_argument("--server-jars", type=int, default=None, help="Published server JAR count for meta.server_jars")
    ap.add_argument("--mod-ids", type=int, default=None, help="Total shipped mod ID count for meta.mod_ids")
    ap.add_argument("--extra-mods", type=Path, default=None,
                    help="Optional JSON list of mod entries whose client-only JARs are absent from OALGO_CLIENT")
    args = ap.parse_args()

    ages_cfg = load_json(ROOT / "config" / "oalgocraft" / "ages.json")
    age_resolver = ItemAgeResolver(ages_cfg, load_item_tags())
    gear_spec = load_json(ROOT / "scripts" / "gear_spec.json")
    lock = load_json(ROOT / "scripts" / "modlist.lock.json")
    chapters = [load_json(ROOT / "quests" / "content" / f"age_{n:02d}.json") for n in range(1, 17)]
    names = Names()

    # ---- namespaces the shipped jars provide
    shipped = {"minecraft", "oalgocraft"}
    for info in names.mod_ids.values():
        shipped.update(info["ids"] + info["nested"])
    for modid, extra_ns in NAMESPACE_ALIASES.items():
        if modid in shipped:
            shipped.update(extra_ns)
    os.environ["OC_SHIPPED"] = ",".join(sorted(shipped))

    # ---- recipes and gear registration, as the game builds them
    recipes = run_node(RECIPE_STUB, ROOT / "kubejs" / "server_scripts" / "oalgocraft_gear_recipes.js")
    startup = run_node(STARTUP_STUB, ROOT / "kubejs" / "startup_scripts" / "oalgocraft_gear.js")
    shaped = recipes["shaped"]
    by_output = {}
    for r in shaped:
        check(r["output"] not in by_output, f"two KubeJS recipes for {r['output']}")
        by_output[r["output"]] = r
    check(len(recipes["shapeless"]) == 1 and recipes["shapeless"][0]["output"] == "oalgocraft:age_guide",
          "expected exactly one shapeless recipe (the Age guide)")

    tier_ids = []
    for it in startup["items"]:
        m = re.fullmatch(r"oalgocraft:(.+)_pickaxe", it["id"])
        if m:
            tier_ids.append(m.group(1))
    check(len(tier_ids) == 16, f"expected 16 gear tiers, found {len(tier_ids)}")

    # ---- gear stats: gear_spec.json, cross-checked against what the startup script registers
    items_by_id = {it["id"]: it for it in startup["items"]}
    gear = []
    for age, tier in enumerate(tier_ids, start=1):
        tier_reg = startup["tiers"][f"oc_{tier}"]
        armor_reg = {c[0]: c[1] for c in startup["armor"][f"oalgocraft:{tier}"]}
        pieces = {}
        for kind in GEAR_TYPES:
            ident = f"oalgocraft:{tier}_{kind}"
            spec = gear_spec[ident]
            check(spec["age"] == age and spec["type"] == kind, f"gear_spec mismatch for {ident}")
            reg = {c[0]: c[1] for c in items_by_id[ident]["calls"]}
            st = spec["stats"]
            if kind in ARMOR_TYPES:
                check(reg["maxDamage"][0] == st["durability"], f"armour durability differs for {ident}")
                defense = armor_reg["defense"][0]
                check(defense[kind.upper()] == st["armor"], f"armour value differs for {ident}")
                check(abs(armor_reg["toughness"][0] - st["toughness"]) < 1e-9, f"toughness differs for {ident}")
                check(abs(armor_reg["knockbackResistance"][0] - st["knockback_resistance"]) < 1e-9,
                      f"knockback resistance differs for {ident}")
            else:
                check(tier_reg["uses"] == st["durability"], f"durability differs for {ident}")
                dmg = 1 + reg["attackDamageBaseline"][0] + tier_reg["attackDamageBonus"]
                check(abs(dmg - st["attack_damage"]) < 1e-6, f"attack damage differs for {ident}: {dmg}")
                spd = reg["speedBaseline"][0] + 4.0
                check(abs(spd - st["attack_speed"]) < 1e-6, f"attack speed differs for {ident}: {spd}")
                if kind in TOOL_TYPES:
                    check(abs(tier_reg["speed"] - st["mining_speed"]) < 1e-9, f"mining speed differs for {ident}")
            check(tier_reg["enchantmentValue"] == st["enchantability"], f"enchantability differs for {ident}")
            pieces[kind] = st
        en_pick = names.en[f"item.oalgocraft.{tier}_pickaxe"]
        check(en_pick.endswith(" Pickaxe"), f"unexpected gear name {en_pick}")
        pick = by_output[f"oalgocraft:{tier}_pickaxe"]
        gear.append({
            "age": age, "tier": tier, "name": en_pick[: -len(" Pickaxe")],
            "material": pick["key"]["M"], "handle": pick["key"]["H"],
            "harvest_level": gear_spec[f"oalgocraft:{tier}_pickaxe"]["stats"]["harvest_level"],
            "mining_speed": tier_reg["speed"], "damage_bonus": tier_reg["attackDamageBonus"],
            "drop_tag": tier_reg["incorrectBlocksForDropsTag"],
            "pieces": pieces,
        })
    check(sum(len(g["pieces"]) for g in gear) == 224, "expected 224 gear items")
    # one shape per gear type, identical in every tier
    gear_shapes = {}
    for kind in GEAR_TYPES:
        shapes = {json.dumps(by_output[f"oalgocraft:{t}_{kind}"]["pattern"]) for t in tier_ids}
        check(len(shapes) == 1, f"{kind} shape differs between tiers")
        gear_shapes[kind] = json.loads(shapes.pop())

    # ---- recipe groups
    materials = [r for r in shaped if not re.search(r"oalgocraft:(relic_|attunement_)", r["output"])
                 and not any(r["output"] == f"oalgocraft:{t}_{k}" for t in tier_ids for k in GEAR_TYPES)]
    relics = [r for r in shaped if r["output"].startswith("oalgocraft:relic_")]
    sigils = [r for r in shaped if r["output"].startswith("oalgocraft:attunement_")]
    check(len(materials) == 11 and len(relics) == 16 and len(sigils) == 6,
          f"recipe groups: {len(materials)} materials, {len(relics)} relics, {len(sigils)} sigils")
    check(len(shaped) == 11 + 16 + 6 + 224, "unexpected number of shaped recipes")

    dimensions = {d: a for d, a in ages_cfg["dimensions"].items() if d.split(":")[0] in shipped}

    def is_shipped(value: str) -> bool:
        ns = value.lstrip("#").split(":", 1)[0]
        return "*" in ns or ns in shipped or ns == "c"

    # ---- quests
    age_names = {a["id"]: a for a in ages_cfg["ages"]}
    all_keys = {}
    quest_total = 0
    item_ids, entity_ids = set(), set()
    ages_out = []
    for ch in chapters:
        n = ch["age"]
        qs = []
        for q in ch["quests"]:
            check(q["key"] not in all_keys, f"duplicate quest key {q['key']}")
            all_keys[q["key"]] = n
            tasks = []
            for t in q["tasks"]:
                task = {"type": t["type"]}
                if t["type"] == "item":
                    task["item"] = t["item"]
                    task["count"] = t.get("count", 1)
                    item_ids.add(t["item"])
                elif t["type"] == "kill":
                    task["entity"] = t["entity"]
                    task["count"] = t.get("count", 1)
                    entity_ids.add(t["entity"])
                elif t["type"] == "dimension":
                    task["dimension"] = t["dimension"]
                elif t["type"] == "observation":
                    task["observe"] = t.get("observe", "block")
                    task["target"] = t["target"]
                    if t.get("title"):
                        task["title"] = t["title"]
                    if names.has_item(t["target"]):
                        item_ids.add(t["target"])
                elif t["type"] != "checkmark":
                    fail(f"unknown task type {t['type']}")
                tasks.append(task)
            rewards = []
            for r in q["rewards"]:
                if r["type"] == "item":
                    rewards.append({"type": "item", "item": r["item"], "count": r.get("count", 1)})
                    item_ids.add(r["item"])
                elif r["type"] in ("xp", "xp_levels"):
                    rewards.append({"type": r["type"], "amount": r["amount"]})
                elif r["type"] == "command" and r["command"].startswith("/puffish_skills points add "):
                    m = re.fullmatch(r"/puffish_skills points add @s puffish_skills:classes (\d+)", r["command"])
                    check(m is not None, f"unknown command reward {r['command']}")
                    rewards.append({"type": "class_points", "count": int(m.group(1))})
                elif r["type"] == "command":
                    cmd = r["command"]
                    m = re.fullmatch(r"/oalgocraft age unlock @s (\d+)", cmd)
                    if m:
                        rewards.append({"type": "age", "age": int(m.group(1))})
                    elif cmd == "/oalgocraft boss unlock @s":
                        rewards.append({"type": "boss_unlock"})
                    else:
                        fail(f"unknown command reward {cmd}")
                else:
                    fail(f"unknown reward type {r['type']}")
            item_ids.add(q["icon"])
            qs.append({"key": q["key"], "title": q["title"], "category": q["category"],
                       "mandatory": bool(q["mandatory"]), "deps": q["depends_on"], "icon": q["icon"],
                       "desc": q["description"], "tasks": tasks, "rewards": rewards})
        quest_total += len(qs)
        mandatory = sum(1 for q in qs if q["mandatory"])
        final = [q for q in qs if any(r["type"] in ("age", "boss_unlock") for r in q["rewards"])]
        check(len(final) == 1, f"Age {n}: expected one final quest")
        kills = [{"entity": t["entity"], "quest": q["key"], "mandatory": q["mandatory"], "title": q["title"]}
                 for q in qs for t in q["tasks"] if t["type"] == "kill"]
        dims = sorted(d for d, a in dimensions.items() if a == n)
        namespaces = sorted(ns for ns, a in ages_cfg["namespaces"].items() if a == n and ns in shipped)
        item_ids.add(ch["icon"])
        # single-item exceptions to the namespace rule that land in this Age (oalgocraft's own items are listed elsewhere)
        rules = [{"kind": "item", "value": i} for i, a in ages_cfg["items"].items()
                 if a == n and not i.startswith("oalgocraft:")]
        for p in ages_cfg["patterns"]:
            if p["age"] == n:
                rules.append({"kind": "pattern" if "*" in p["pattern"] else "item", "value": p["pattern"]})
        rules += [{"kind": "tag", "value": "#" + t} for t, a in ages_cfg["tags"].items() if a == n]
        rules = [r for r in rules if is_shipped(r["value"])]
        seen_rules = set()
        rules = [r for r in rules if not (r["value"] in seen_rules or seen_rules.add(r["value"]))]
        for r in rules:
            if r["kind"] == "item":
                if names.has_item(r["value"]):
                    item_ids.add(r["value"])
                else:
                    r["kind"] = "pattern"  # no translation to show: print the id
        ages_out.append({
            "n": n, "key": ch["key"], "name": ch["chapter_title"],
            "subtitle": ch["chapter_subtitle"], "color": age_names[n]["color"], "icon": ch["icon"],
            "tier": tier_ids[n - 1], "quests": qs, "count": len(qs), "mandatory": mandatory,
            "optional": len(qs) - mandatory, "final": final[0]["key"], "bosses": kills,
            "dimensions": dims, "namespaces": namespaces, "rules": rules, "relic": f"oalgocraft:relic_{ch['key']}",
            "signature": next(t["item"] for q in qs if q["key"].endswith("_signature_material")
                              for t in q["tasks"] if t["type"] == "item"),
        })
    for a in ages_out:
        for q in a["quests"]:
            for d in q["deps"]:
                check(d in all_keys, f"{q['key']} depends on unknown quest {d}")

    # ---- every item and entity name the pages need
    for r in shaped + recipes["shapeless"]:
        item_ids.add(r["output"])
        for v in (r["key"].values() if "key" in r else r["ingredients"]):
            item_ids.add(v)
    for g in gear:
        item_ids.add(g["material"])
        item_ids.add(g["handle"])
    for key in names.en:
        m = re.fullmatch(r"item\.oalgocraft\.(.+)", key)
        if m:
            item_ids.add("oalgocraft:" + m.group(1))
    IMG.mkdir(parents=True, exist_ok=True)
    items_img_dir = IMG / "items"
    items_img_dir.mkdir(exist_ok=True)
    written_icons: set[str] = set()
    items = {}
    for ident in sorted(item_ids):
        entry = names.item(ident)
        if ident.startswith("oalgocraft:"):
            tex = ITEM_TEX / (ident.split(":", 1)[1] + ".png")
            check(tex.exists(), f"missing icon {tex}")
            shutil.copyfile(tex, items_img_dir / tex.name)
            written_icons.add(tex.name)
            entry["icon"] = "assets/img/items/" + tex.name
        if not ident.startswith("#"):
            entry["age"] = age_resolver.resolve(ident)
        items[ident] = entry
    for old_icon in items_img_dir.glob("*.png"):
        if old_icon.name not in written_icons:
            old_icon.unlink()
    entities = {e: names.entity(e) for e in sorted(entity_ids)}

    # ---- dimensions
    check(set(ages_cfg["dimensions"]) <= set(DIMENSION_NAMES), "DIMENSION_NAMES must cover ages.json dimensions")

    # ---- mods: one row per [[mods]] entry of the shipped jars, with link and side from the lock files
    ns_age = ages_cfg["namespaces"]

    def slug(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    known = {}
    for entry in lock["mods"] + PORT_LOCK_DATA["mods"]:  # the 26.4 lock wins
        for k in (entry.get("slug"), entry.get("title")):
            if k:
                known[slug(k)] = entry
    mods, ns_title, title_by_file = [], {}, {}
    for filename, info in sorted(names.mod_ids.items()):
        for t in info.get("mods", []):
            modid = t["modId"]
            title = t.get("displayName") or modid
            title_by_file.setdefault(filename, title)
            ns_title.setdefault(modid, title)
            if modid.startswith("oalgocraft"):
                continue
            m = known.get(slug(modid)) or known.get(slug(title)) or {}
            version = str(t.get("version") or "")
            if "${" in version:
                version = ""
            side = SIDE_OVERRIDES.get(modid)
            if side is None and m:
                side = ("client" if m.get("server_side") == "unsupported"
                        else "server" if m.get("client_side") == "unsupported" else "both")
            url = None
            mm = re.match(r"https://cdn\.modrinth\.com/data/([A-Za-z0-9]+)/", m.get("url", ""))
            if mm:
                url = "https://modrinth.com/project/" + mm.group(1)
            mods.append({"title": title, "version": version, "side": side, "library": bool(m) and not m.get("explicit"),
                         "url": url, "ids": [modid], "age": ns_age.get(modid)})
    if args.extra_mods:
        present_ids = {i for m in mods for i in m["ids"]}
        for extra in load_json(args.extra_mods):
            if any(i in present_ids for i in extra["ids"]):
                continue
            mods.append(extra)
            for i in extra["ids"]:
                ns_title.setdefault(i, extra["title"])
    mods.sort(key=lambda x: x["title"].lower())
    ns_title["minecraft"] = "Minecraft"
    ns_title.setdefault("oalgocraft", "OalgoCraft")
    # a namespace with no [[mods]] entry of its own comes from a library bundled inside another mod's jar
    for filename, info in names.mod_ids.items():
        for i in info.get("nested", []):
            ns_title.setdefault(i, title_by_file.get(filename, i))
    for modid, extra_ns in NAMESPACE_ALIASES.items():
        if modid in ns_title:
            for ns in extra_ns:
                ns_title.setdefault(ns, ns_title[modid])

    dims_out = [{"id": d, "age": a, "name": DIMENSION_NAMES[d], "mod": ns_title.get(d.split(":")[0], d.split(":")[0])}
                for d, a in sorted(dimensions.items(), key=lambda kv: (kv[1], kv[0]))]

    # ---- keybinds from Default Options (only keys the pack sets)
    keys = []
    for line in (ROOT / "config" / "defaultoptions" / "keybindings.txt").read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"key_(.+?):key\.keyboard\.([a-z0-9.]+)(?::([A-Z]+))?", line.strip())
        if not m or m.group(2) == "unknown":
            continue
        ident = m.group(1)
        k = KEY_NAMES.get(m.group(2), m.group(2).upper())
        combo = (MODIFIER_NAMES[m.group(3)] + " + " if m.group(3) else "") + k
        if ident in KEY_FALLBACK:
            mod, label = KEY_FALLBACK[ident]
        else:
            if ident not in names.en:
                continue  # a key of a mod the client does not have
            label = names.en[ident]
            mod = title_by_file.get(names.source.get(ident, ""), None)
            if mod is None:
                continue
        keys.append({"id": ident, "label": label, "mod": mod, "key": combo})

    overlaps = scan_overlaps(shaped, age_resolver, names)

    client_jars = args.client_jars if args.client_jars is not None else (
        int(os.environ["OC_CLIENT_JARS"]) if os.environ.get("OC_CLIENT_JARS") else len(names.mod_ids))
    server_jars = args.server_jars if args.server_jars is not None else (
        int(os.environ["OC_SERVER_JARS"]) if os.environ.get("OC_SERVER_JARS") else None)
    mod_ids = args.mod_ids if args.mod_ids is not None else (
        int(os.environ["OC_MOD_IDS"]) if os.environ.get("OC_MOD_IDS") else len(shipped - {"minecraft", "oalgocraft"}))

    meta = {
        "mc": MC_VERSION, "neoforge": PORT_LOCK_DATA["neoforge"], "mods": len(mods), "quests": quest_total,
        "gear": sum(len(g["pieces"]) for g in gear), "item_rules": len(ages_cfg["items"]),
        "patterns": len(ages_cfg["patterns"]), "namespaces": sum(ns in shipped for ns in ages_cfg["namespaces"]),
        "dimensions": len(dimensions), "fallback_age": ages_cfg["fallback_age"],
        "release": read_release_version(), "client_jars": client_jars, "mod_ids": mod_ids,
    }
    if server_jars is not None:
        meta["server_jars"] = server_jars

    data = {
        "meta": meta,
        "ages": ages_out,
        "items": items,
        "entities": entities,
        "dimensions": dims_out,
        "namespaces": ns_title,
        "recipes": {"materials": materials, "relics": relics, "sigils": sigils,
                    "guide": recipes["shapeless"][0], "gear_shapes": gear_shapes},
        "gear": gear,
        "gear_types": GEAR_TYPES,
        "overlaps": overlaps,
        "mods": mods,
        "keys": keys,
    }
    OUT_DATA.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    OUT_DATA.write_text("/* Generated by scripts/gen_website.py from the pack sources. Do not edit by hand. */\n"
                        "window.OALGO=" + payload + ";\n", encoding="utf-8", newline="\n")

    # ---- title screen art and logo
    (IMG / "title").mkdir(exist_ok=True)
    for name in ("sky.png", "far.png", "near.png", "logo.png"):
        shutil.copyfile(TITLE_TEX / name, IMG / "title" / name)
    shutil.copyfile(ROOT / "documentation" / "assets" / "logo_1x.png", IMG / "title" / "logo_1x.png")
    write_favicon(TITLE_TEX / "logo.png", IMG / "favicon.png", ico_out=WEB / "favicon.ico")

    print(f"quests {quest_total}, gear {data['meta']['gear']}, items {len(items)}, entities {len(entities)}, "
          f"mods {len(mods)}, keys {len(keys)}, overlaps {len(overlaps)}")
    print(f"wrote {OUT_DATA.relative_to(ROOT)} ({OUT_DATA.stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main()
