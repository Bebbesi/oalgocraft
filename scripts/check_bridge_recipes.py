#!/usr/bin/env python3
"""Validate the cross-mod bridge recipes in kubejs/data/oalgocraft/recipe/bridge/.

  python scripts/check_bridge_recipes.py [--dir kubejs/data/oalgocraft/recipe/bridge]

Checks, per recipe JSON:
  * the file parses and has the fields its recipe type needs (mekanism:rotary, create:mixing, plus the
    common Mekanism item machines and vanilla cooking, in case bridges of those kinds are added later);
  * every neoforge:mod_loaded modid is the modId of a jar in mods/;
  * every item id is in _build/registry/items.txt (the /oalgocraft dump);
  * every fluid id is registered. There is no fluid registry dump, so fluids are looked up in the jars:
    an id counts as registered when a jar lists it in a data/*/tags/fluid/ tag, or has a
    "fluid.<ns>.<path>" / "fluid_type.<ns>.<path>" lang key. The matching "<id>_bucket" item in
    items.txt is shown as extra evidence;
  * every chemical id has a "chemical.<ns>.<path>" lang key in a jar (Mekanism and addons name every
    registered chemical that way; there is no chemical registry dump either);
  * Age order: the recipe output must not be from a later Age than the machine that runs it or the
    latest-Age input (fluids and chemicals use their bucket item's Age, else their namespace Age).

Exit code 1 if anything fails.
"""
from __future__ import annotations

import argparse
import io
import json
import lzma
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "_build" / "registry"
CI_REG = ROOT / "ci" / "registry"
MODS = ROOT / "mods"
AGES = ROOT / "config" / "oalgocraft" / "ages.json"

# Block that runs each recipe type, for the Age check.
MACHINE = {
    "mekanism:rotary": "mekanism:rotary_condensentrator",
    "mekanism:enriching": "mekanism:enrichment_chamber",
    "mekanism:crushing": "mekanism:crusher",
    "mekanism:combining": "mekanism:combiner",
    "create:mixing": "create:mechanical_mixer",
    "create:crushing": "create:crushing_wheel",
    "minecraft:smelting": "minecraft:furnace",
    "minecraft:blasting": "minecraft:blast_furnace",
}


def read_reg_text(name: str) -> str:
    p = REG / name
    if p.is_file():
        return p.read_text(encoding="utf-8")
    pxz = CI_REG / (name + ".xz")
    if pxz.is_file():
        return lzma.decompress(pxz.read_bytes()).decode("utf-8")
    return p.read_text(encoding="utf-8")


def load_rows(name: str) -> list[dict]:
    lines = read_reg_text(name).splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, l.split("\t"))) for l in lines[1:] if l]


def _scan_zip(z: zipfile.ZipFile, label: str, namespaces: set[str], lang_re, tag_re,
              modids, fluids, chemicals, fluid_tags, depth: int = 0) -> None:
    names = z.namelist()
    name_set = set(names)
    if "META-INF/neoforge.mods.toml" in name_set:
        toml = z.read("META-INF/neoforge.mods.toml").decode("utf-8", "replace")
        modids.update(re.findall(r'^\s*modId\s*=\s*"([^"]+)"', toml, re.M))
    nested_paths = []
    if depth < 2:
        if "META-INF/jarjar/metadata.json" in name_set:
            try:
                jj = json.loads(z.read("META-INF/jarjar/metadata.json").decode("utf-8", "replace"))
                if isinstance(jj, dict):
                    nested_paths = [e["path"] for e in jj.get("jars", [])
                                    if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"] in name_set]
            except (ValueError, UnicodeDecodeError):
                pass
        else:
            nested_paths = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
    for n in nested_paths:
        try:
            with zipfile.ZipFile(io.BytesIO(z.read(n))) as nz:
                _scan_zip(nz, f"{label}!{n}", namespaces, lang_re, tag_re,
                          modids, fluids, chemicals, fluid_tags, depth + 1)
        except (zipfile.BadZipFile, OSError, KeyError):
            pass
    for n in names:
        m = tag_re.match(n)
        if m:
            try:
                raw = json.loads(z.read(n))
                values = raw.get("values", []) if isinstance(raw, dict) else []
            except (ValueError, UnicodeDecodeError):
                continue
            tag = f"{m.group(1)}:{m.group(2)}"
            for v in values:
                v = v if isinstance(v, str) else (v.get("id", "") if isinstance(v, dict) else "")
                if not v or v.startswith("#"):
                    continue
                fluid_tags.setdefault(tag, set()).add(v)
                fluids.setdefault(v, f"fluid tag #{tag} in {label}")
            continue
        m = lang_re.match(n)
        if m and m.group(1) in namespaces:
            try:
                lang = json.loads(z.read(n).decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(lang, dict):
                continue
            for key in lang:
                parts = key.split(".")
                if len(parts) == 3 and parts[0] in ("fluid", "fluid_type"):
                    fluids.setdefault(f"{parts[1]}:{parts[2]}", f"lang {key} in {label}")
                elif len(parts) == 3 and parts[0] == "chemical":
                    chemicals.setdefault(f"{parts[1]}:{parts[2]}", f"lang {key} in {label}")


def scan_jars(namespaces: set[str], mods_dir: Path = MODS):
    """Return (mod ids, fluid ids, chemical ids, fluid tags) found in mods_dir/*.jar (incl. jar-in-jar)."""
    modids, fluids, chemicals, fluid_tags = set(), {}, {}, {}
    lang_re = re.compile(r"assets/([a-z0-9_.-]+)/lang/en_us\.json$")
    tag_re = re.compile(r"data/([a-z0-9_.-]+)/tags/fluids?/(.+)\.json$")
    for jar in sorted(mods_dir.glob("*.jar")):
        try:
            z = zipfile.ZipFile(jar)
        except (zipfile.BadZipFile, OSError):
            continue
        with z:
            _scan_zip(z, jar.name, namespaces, lang_re, tag_re, modids, fluids, chemicals, fluid_tags)
    return modids, fluids, chemicals, fluid_tags


def refs(recipe: dict, errors: list[str]):
    """Yield (kind, id, role) for one recipe; kind is item/fluid/chemical/item_tag/fluid_tag."""
    t = recipe.get("type")

    def need(*keys):
        for k in keys:
            if k not in recipe:
                errors.append(f"{t}: missing field '{k}'")

    if t == "mekanism:rotary":
        f2c = "fluid_input" in recipe or "chemical_output" in recipe
        c2f = "chemical_input" in recipe or "fluid_output" in recipe
        if not (f2c or c2f):
            errors.append("mekanism:rotary: no conversion in either direction")
        if f2c:
            need("fluid_input", "chemical_output")
            fi = recipe.get("fluid_input", {})
            if "tag" in fi:
                yield ("fluid_tag", fi["tag"], "in")
            else:
                fval = fi.get("ingredient") or fi.get("fluid") or ""
                yield ("fluid_tag", fval[1:], "in") if fval.startswith("#") else ("fluid", fval, "in")
            yield "chemical", recipe.get("chemical_output", {}).get("id"), "out"
        if c2f:
            need("chemical_input", "fluid_output")
            ci = recipe.get("chemical_input", {})
            cval = ci.get("ingredient") or ci.get("chemical") or ci.get("tag") or ""
            yield "chemical", cval.lstrip("#"), "in"
            yield "fluid", recipe.get("fluid_output", {}).get("id"), "out"
    elif t in ("create:mixing", "create:crushing", "create:compacting", "create:splashing", "create:milling"):
        need("ingredients", "results")
        for ing in recipe.get("ingredients", []):
            if isinstance(ing, str):
                yield ("item_tag", ing[1:], "in") if ing.startswith("#") else ("item", ing, "in")
            elif ing.get("type") in ("fluid_stack", "neoforge:single"):
                yield "fluid", ing.get("fluid"), "in"
            elif ing.get("type") == "neoforge:tag":
                yield "fluid_tag", ing.get("tag"), "in"
            elif "item" in ing:
                yield "item", ing["item"], "in"
            elif "tag" in ing:
                yield "item_tag", ing["tag"], "in"
            else:
                errors.append(f"{t}: unrecognised ingredient {ing}")
        for res in recipe.get("results", []):
            # Create 6: fluid results carry "amount", item results "count" (or nothing).
            yield ("fluid" if "amount" in res else "item"), res.get("id"), "out"
    elif t in ("mekanism:enriching", "mekanism:crushing"):
        need("input", "output")
        i = recipe.get("input", {})
        yield ("item_tag", i["tag"], "in") if "tag" in i else ("item", i.get("item"), "in")
        yield "item", recipe.get("output", {}).get("id"), "out"
    elif t in ("minecraft:smelting", "minecraft:blasting"):
        need("ingredient", "result")
        i = recipe.get("ingredient", {})
        yield ("item_tag", i["tag"], "in") if "tag" in i else ("item", i.get("item"), "in")
        yield "item", recipe.get("result", {}).get("id"), "out"
    else:
        errors.append(f"recipe type {t!r} is not known to this checker; add it")


def show(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def check_kubejs_lowercase() -> int:
    failures = 0
    # KubeJS refuses to start (fatal "Invalid file name") on any upper-case character under kubejs/data or assets
    for top in ("data", "assets"):
        for d, _dirs, names in os.walk(os.path.join(ROOT, "kubejs", top)):
            for n in names:
                rel = os.path.relpath(os.path.join(d, n), ROOT).replace(os.sep, "/")
                if rel != rel.lower():
                    print(f"FAIL {rel}: upper-case file name, KubeJS will not start")
                    failures += 1
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "kubejs" / "data" / "oalgocraft" / "recipe" / "bridge"))
    ap.add_argument("--mods", default=str(MODS))
    a = ap.parse_args()
    mods_dir = Path(a.mods)
    if not mods_dir.is_dir():
        print(f"mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    bridge_dir = Path(a.dir)
    files = sorted(bridge_dir.rglob("*.json")) if bridge_dir.is_dir() else []
    if not files:
        print(f"no recipe JSON under {a.dir}; skipping bridge recipe checks")
        failures = check_kubejs_lowercase()
        print(f"\n0 files, {failures} failing")
        return 1 if failures else 0

    items = {l.strip() for l in read_reg_text("items.txt").splitlines() if ":" in l}
    item_age = {r["item"]: int(r["age"]) for r in load_rows("item_ages.tsv")}
    item_tags = {}
    for r in load_rows("item_tags.tsv"):
        for tag in filter(None, r.get("tags", "").split(",")):
            item_tags.setdefault(tag, set()).add(r["item"])
    cfg = json.loads(AGES.read_text(encoding="utf-8"))
    ns_age, fallback = cfg.get("namespaces", {}), cfg.get("fallback_age", 16)

    parsed, failures = {}, 0
    for f in files:
        try:
            parsed[f] = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            print(f"FAIL {show(f)}: JSON parse error: {e}")
            failures += 1
    namespaces = set()
    for r in parsed.values():
        for v in re.findall(r'"([a-z0-9_.-]+):[a-z0-9_/.-]+"', json.dumps(r)):
            namespaces.add(v)
    modids, fluids, chemicals, fluid_tags = scan_jars(namespaces, mods_dir)
    print(f"scanned {len(list(mods_dir.glob('*.jar')))} jars: {len(modids)} mod ids, {len(fluids)} fluid ids, "
          f"{len(chemicals)} chemical ids (fluids/chemicals: jar tags + lang keys; no registry dump exists)")

    def age_of(kind, rid):
        if kind in ("item",):
            return item_age.get(rid, fallback)
        if kind == "fluid" and f"{rid}_bucket" in item_age:
            return item_age[f"{rid}_bucket"]
        if kind in ("item_tag", "fluid_tag"):
            members = item_tags.get(rid) if kind == "item_tag" else {f"{m}_bucket" for m in fluid_tags.get(rid, ())}
            ages = [item_age[m] for m in (members or ()) if m in item_age]
            return min(ages) if ages else fallback
        return ns_age.get(rid.split(":")[0], fallback)

    for f, r in parsed.items():
        errors, notes = [], []
        for c in r.get("neoforge:conditions", []):
            if c.get("type") == "neoforge:mod_loaded" and c.get("modid") not in modids:
                errors.append(f"mod_loaded modid {c.get('modid')!r} is not a modId of any jar in mods/")
        if not any(c.get("type") == "neoforge:mod_loaded" for c in r.get("neoforge:conditions", [])):
            errors.append("no neoforge:mod_loaded condition")
        in_ages, out_ages = [], []
        for kind, rid, role in list(refs(r, errors)):
            if not rid:
                errors.append(f"empty {kind} id ({role})")
                continue
            if kind == "item" and rid not in items:
                errors.append(f"item {rid} not in items.txt")
            elif kind == "fluid":
                if rid not in fluids:
                    errors.append(f"fluid {rid} not found in any jar fluid tag or lang key")
                else:
                    bucket = f"{rid}_bucket"
                    notes.append(f"fluid {rid}: {fluids[rid]}" + (f"; bucket {bucket} in items.txt" if bucket in items else ""))
            elif kind == "chemical" and rid not in chemicals:
                errors.append(f"chemical {rid} has no chemical.* lang key in any jar")
            elif kind == "item_tag" and rid not in item_tags:
                errors.append(f"item tag #{rid} has no members in item_tags.tsv")
            elif kind == "fluid_tag" and rid not in fluid_tags:
                errors.append(f"fluid tag #{rid} not defined by any jar")
            (in_ages if role == "in" else out_ages).append((age_of(kind, rid), f"{kind} {rid}"))
        machine = MACHINE.get(r.get("type"))
        m_age = item_age.get(machine, fallback) if machine else fallback
        gate = max([m_age] + [x[0] for x in in_ages])
        worst = max(out_ages) if out_ages else (0, "-")
        if worst[0] > gate:
            errors.append(f"Age skip: output {worst[1]} is Age {worst[0]} but machine {machine} is Age {m_age} "
                          f"and inputs top out at Age {max([0] + [x[0] for x in in_ages])}")
        rel = show(f)
        status = "FAIL" if errors else "ok  "
        print(f"{status} {rel}\n       {', '.join(x[1] for x in in_ages)} -> {', '.join(x[1] for x in out_ages)}"
              f" | machine {machine} (Age {m_age}); gate Age {gate}, output Age {worst[0]}")
        for n in notes:
            print(f"       {n}")
        for e in errors:
            print(f"       ERROR {e}")
        failures += bool(errors)
    failures += check_kubejs_lowercase()
    print(f"\n{len(files)} files, {failures} failing")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
