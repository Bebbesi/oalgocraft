#!/usr/bin/env python3
"""Structure Ages: the "structures" section of config/oalgocraft/ages.json, resolved the way the core mod does.

Used by validate_ages.py (coverage and boss anchors) and gen_codex.py (the Age of each Landmarks quest).
Resolution, as in oalgocraft-core StructureRules: ids -> patterns (first match in file order) -> tags -> namespaces
-> fallback_age. Tags can't be resolved offline; this pack defines no structure tag rules.

The registry snapshot comes from `/oalgocraft dump` (oalgocraft_dump/structure_ages.tsv, copied to _build/registry/):
every registered structure, the Age the running core mod gave it, and the dimensions able to place it.

  python scripts/structure_ages.py            # Age table of the registry snapshot (or of the mod jars without one)
  python scripts/structure_ages.py <id>...    # resolve single ids
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGES_FILE = ROOT / "config" / "oalgocraft" / "ages.json"
REGISTRY = ROOT / "_build" / "registry"

# Mandatory boss quests that need a structure: every structure matching the glob must be open by the boss's Age.
# (glob, highest allowed Age, why)
BOSS_STRUCTURES = [
    ("minecraft:mansion", 2, "Evoker (Stone Age boss) guards woodland mansions"),
    ("repurposed_structures:mansion_*", 2, "Evoker: mansion variants"),
    ("dungeons_arise:illager_fort", 2, "Evoker: the boss quest points to illager forts"),
    ("minecraft:monument", 3, "Elder Guardian (Copper Age boss)"),
    ("betteroceanmonuments:*", 3, "Elder Guardian: YUNG's monument"),
    ("repurposed_structures:monument_*", 3, "Elder Guardian: monument variants"),
    ("block_factorys_bosses:yeti_hideout", 4, "Yeti (Bronze Age boss)"),
    ("mowziesmobs:umvuthana_grove", 4, "Umvuthi (Bronze Age boss)"),
    ("mowziesmobs:frostmaw_spawn", 5, "Frostmaw (Iron Age boss)"),
    ("aether:bronze_dungeon", 5, "Slider (Iron Age quest)"),
    ("minecraft:fortress", 6, "Wither (Medieval Age boss): wither skeleton skulls"),
    ("betterfortresses:*", 6, "Wither: YUNG's fortress"),
    ("mowziesmobs:wrought_chamber", 8, "Ferrous Wroughtnaut (Industrial Age boss)"),
    ("legendary_monsters:mossy_temple", 9, "Overgrown Colossus (Electrical Age boss)"),
    ("minecraft:stronghold*", 10, "Ender Dragon (Atomic Age boss): End portal"),
    ("betterstrongholds:*", 10, "Ender Dragon: YUNG's stronghold"),
    ("repurposed_structures:stronghold_*", 10, "Ender Dragon: stronghold variants"),
    ("minecraft:ancient_city", 11, "Warden (Futuristic Age boss)"),
    ("repurposed_structures:ancient_city_*", 11, "Warden: ancient city variants"),
    ("eternal_starlight:portal_ruins_*", 12, "Gatekeeper (Cosmic Age): Starlight portal ruins"),
    ("bosses_of_mass_destruction:lich_tower", 13, "Lich (Divine Age boss)"),
    ("cataclysm:burning_arena", 15, "Ignis (Age of Oblivion boss)"),
]

# The rule the user asked for: no pirate ships before the Medieval Age (and never in the Stone Age).
MIN_AGES = [
    ("dungeons_arise_seven_seas:*", 3, "Seven Seas pirate ships must not be open in the Primitive or Stone Age"),
    ("*:*pirate*", 3, "pirate structures must not be open in the Primitive or Stone Age"),
]


def glob_regex(glob: str) -> re.Pattern:
    out, lit = [], ""
    for c in glob:
        if c in "*?":
            if lit:
                out.append(re.escape(lit))
                lit = ""
            out.append(".*" if c == "*" else ".")
        else:
            lit += c
    if lit:
        out.append(re.escape(lit))
    return re.compile("".join(out) + r"\Z")


def normalize_id(s: str) -> str:
    s = s.strip().lower()
    return s if ":" in s else "minecraft:" + s


def normalize_glob(g: str) -> str:
    s = g.strip().lower()
    return "*:" + s if ":" not in s and not s.startswith("*") else s


def _age_map(el) -> list[tuple[str, int]]:
    out = []
    if isinstance(el, dict):
        out = [(k, v) for k, v in el.items() if not k.startswith("_")]
    elif isinstance(el, list):
        for e in el:
            if isinstance(e, list) and len(e) >= 2:
                out.append((e[0], e[1]))
            elif isinstance(e, dict):
                key = next((e[k] for k in ("pattern", "glob", "tag", "id", "match", "namespace") if k in e), None)
                if key is not None:
                    out.append((key, e.get("age")))
    return out


class StructureRules:
    def __init__(self, config: dict | None = None):
        config = config if config is not None else json.loads(AGES_FILE.read_text(encoding="utf-8"))
        s = config.get("structures") or {}
        self.section = s
        self.enabled = bool(s) and s.get("enabled", True)
        self.fallback = int(s.get("fallback_age", 1))
        self.ids = {normalize_id(k): v for k, v in _age_map(s.get("ids"))}
        self.patterns = [(normalize_glob(k), glob_regex(normalize_glob(k)), v) for k, v in _age_map(s.get("patterns"))]
        self.namespaces = {k.strip().lower().rstrip(":"): v for k, v in _age_map(s.get("namespaces"))}
        self.tags = _age_map(s.get("tags"))
        self.dim_age = {normalize_id(d): int(a) for d, a in config.get("dimensions", {}).items()}
        self.item_fallback = int(config.get("fallback_age", 16))

    def resolve(self, sid: str) -> tuple[int, str]:
        sid = normalize_id(sid)
        if sid in self.ids:
            return self.ids[sid], "ids"
        for glob, rx, age in self.patterns:
            if rx.match(sid):
                return age, "pattern " + glob
        ns = sid.split(":", 1)[0]
        if ns in self.namespaces:
            return self.namespaces[ns], "namespace " + ns
        return self.fallback, "fallback_age"

    def age(self, sid: str) -> int:
        return self.resolve(sid)[0]

    def dimension_floor(self, dims) -> int:
        """Lowest Age at which a player can stand in one of these dimensions (1 when unknown)."""
        dims = [d for d in dims if d]
        if not dims:
            return 1
        return min(self.dim_age.get(d, self.item_fallback) for d in dims)

    def effective_age(self, sid: str, dims=()) -> int:
        """When a player can really reach it: its own Age, and no earlier than its dimensions open."""
        return max(self.age(sid), self.dimension_floor(dims))


def load_registry() -> dict[str, list[str]] | None:
    """{structure id: [dimensions]} from the last /oalgocraft dump, or None if there is none."""
    tsv = REGISTRY / "structure_ages.tsv"
    if tsv.is_file():
        rows = tsv.read_text(encoding="utf-8").splitlines()[1:]
        out = {}
        for r in rows:
            parts = r.split("\t")
            if parts and parts[0]:
                out[parts[0]] = [d for d in (parts[3].split(",") if len(parts) > 3 else []) if d]
        return out
    txt = REGISTRY / "structures.txt"
    if txt.is_file():
        return {l.strip(): [] for l in txt.read_text(encoding="utf-8").splitlines() if l.strip()}
    return None


def jar_structures() -> set[str]:
    """Structure ids declared as data in the mod jars (a fallback when no registry dump exists; misses built-ins)."""
    out = set()
    for jar in (ROOT / "mods").glob("*.jar"):
        try:
            with zipfile.ZipFile(jar) as z:
                for n in z.namelist():
                    m = re.match(r"data/([^/]+)/worldgen/structure/(.+)\.json$", n)
                    if m:
                        out.add(f"{m.group(1)}:{m.group(2)}")
        except (zipfile.BadZipFile, OSError):
            continue
    return out


def check(rules: StructureRules, registry: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """Errors and warnings for the structures section against a registry snapshot."""
    errors, warnings = [], []
    s = rules.section
    if not s:
        return ["ages.json has no \"structures\" section"], warnings
    if not rules.enabled:
        warnings.append("structure gating is switched off (structures.enabled = false)")
    for key, age in list(rules.ids.items()) + [(g, a) for g, _, a in rules.patterns] + list(rules.namespaces.items()):
        if not isinstance(age, int) or not 1 <= age <= 16:
            errors.append(f"structures: {key}: invalid age {age!r}")
    if rules.tags:
        warnings.append("structures.tags can't be resolved offline; their Ages are not checked here")
    missing = sorted({sid.split(":", 1)[0] for sid in registry} - set(rules.namespaces))
    if missing:
        errors.append("structure namespaces without an explicit structures.namespaces rule: " + ", ".join(missing))
    for glob, highest, why in BOSS_STRUCTURES:
        rx = glob_regex(normalize_glob(glob))
        matched = [sid for sid in registry if rx.match(sid)]
        if not matched and "*" not in glob:
            warnings.append(f"boss structure {glob} is not in the registry ({why})")
        # every variant's own Age must allow it (a Nether variant is still behind the Nether, which is fine) ...
        for sid in matched:
            if rules.age(sid) > highest:
                errors.append(f"{sid}: structure Age {rules.age(sid)}, but {why} needs it by Age {highest}")
        # ... and at least one of them must really be reachable by then, dimension included
        placed = [sid for sid in matched if registry[sid]]
        if placed and min(rules.effective_age(sid, registry[sid]) for sid in placed) > highest:
            errors.append(f"{glob}: no variant can be reached by Age {highest} ({why})")
    for glob, lowest, why in MIN_AGES:
        rx = glob_regex(normalize_glob(glob))
        for sid in registry:
            if rx.match(sid) and rules.effective_age(sid, registry[sid]) < lowest:
                errors.append(f"{sid}: open at Age {rules.effective_age(sid, registry[sid])}; {why}")
    unused = [k for k in rules.ids if k not in registry]
    if unused:
        warnings.append(f"{len(unused)} structures.ids entries are not in the registry: " + ", ".join(sorted(unused)[:12]))
    return errors, warnings


def codex_landmark_errors(rules: StructureRules, registry: dict[str, list[str]]) -> list[str]:
    """Codex Landmarks quests ("locate X") placed in an Age before the player may locate X."""
    errors = []
    for f in sorted((ROOT / "quests" / "codex").glob("codex_*.json")):
        for ch in json.loads(f.read_text(encoding="utf-8")).get("chapters", []):
            for q in ch.get("quests", []):
                if q.get("kind") != "landmarks":
                    continue
                sid = q["structure"]
                eff = rules.effective_age(sid, registry.get(sid, []))
                if q["age"] < eff:
                    errors.append(f"Codex quest {q['key']} (Age {q['age']}) asks to locate {sid}, open from Age {eff}"
                                  " - run python scripts/gen_codex.py --reage-landmarks, then gen_quests.py")
    return errors


def main(argv: list[str]) -> int:
    rules = StructureRules()
    registry = load_registry()
    if argv:
        for sid in argv:
            dims = (registry or {}).get(normalize_id(sid), [])
            age, src = rules.resolve(sid)
            print(f"{normalize_id(sid)}: Age {age} ({src}); dimensions {','.join(dims) or '?'}; "
                  f"reachable from Age {rules.effective_age(sid, dims)}")
        return 0
    if registry is None:
        registry = {sid: [] for sid in jar_structures()}
        print("(no registry dump: structures from the mod jars only)")
    by_age: dict[int, list[str]] = {}
    for sid, dims in registry.items():
        by_age.setdefault(rules.effective_age(sid, dims), []).append(sid)
    for age in sorted(by_age):
        ns = sorted({s.split(":")[0] for s in by_age[age]})
        print(f"Age {age:2d}: {len(by_age[age]):4d} structures ({', '.join(ns)})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
