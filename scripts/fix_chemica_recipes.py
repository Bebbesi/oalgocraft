#!/usr/bin/env python3
"""Repair the Chemica recipes that break on Create 6 / NeoForge 21.1, as KubeJS data overrides.

  python scripts/fix_chemica_recipes.py      # rewrite kubejs/data/{create,chemica}/recipe/... from the jars in mods/

Chemica 0.7.1 replaces 11 of Create's own ore-crushing recipes (create:crushing/iron_ore, ...) to add its by-products,
but writes them in the Create 0.5 / 1.20 format ("item", "processingTime", forge: conditions). Create 6.0.10 cannot
parse that, so the override does not just lose Chemica's by-products: Create's own recipe disappears with it and the
ore can no longer be crushed. Each override written here is Create's own recipe, unchanged, plus Chemica's extra
results in Create 6 form, so nothing of Create's balance moves.

chemica:mixing/caustic_soda uses a "neoforge:fluid" ingredient type that NeoForge 21.1 does not have; the override is
the same recipe with "neoforge:single", the type Create 6's own recipes use for one fluid.

Only recipes Create 6 cannot parse are overridden (see broken()); 12 on Chemica 0.7.1, matching the 12 parse
errors a server logs without these files.

Where Spelunkery also overrides the same Create recipe (rough gems instead of plain gems), the base is Spelunkery's
recipe: Spelunkery 0.4.5 ships those files in the 1.20 "recipes/" folder, which 1.21 never reads, so without this its
overrides would be lost. Chemica names a by-product that does not exist (chemica:sulfur_dust); it is replaced by
TFMG's sulfur dust (SUBSTITUTES), which is the same Age as Create's crusher.

KubeJS loads kubejs/data above every mod's data, so these files win. Rerun after updating Chemica or Create: a
recipe that a new Chemica fixes itself is then left alone (only files that fail to parse are overridden).
"""
import glob, json, os, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "kubejs", "data")
SUBSTITUTES = {"chemica:sulfur_dust": "tfmg:sulfur_dust"}   # Chemica 0.7.1 references an item it never registers


def jar(prefix):
    hits = sorted(glob.glob(os.path.join(ROOT, "mods", prefix + "*.jar")))
    if not hits:
        raise SystemExit(f"no {prefix}*.jar in mods/")
    return zipfile.ZipFile(hits[-1])


def broken(recipe):
    """True when Create 6 cannot parse the recipe: a result written with "item" instead of "id", a "neoforge:fluid"
    ingredient, or 1.20 "conditions". A bare "processingTime" alone still loads (Create then uses its default time),
    so such files are left to Chemica."""
    return any(isinstance(r, dict) and "item" in r and "id" not in r for r in recipe.get("results", [])) or "conditions" in recipe \
        or any(isinstance(i, dict) and i.get("type") == "neoforge:fluid" for i in recipe.get("ingredients", []))


def result(r):
    out = {}
    if "chance" in r:
        out["chance"] = r["chance"]
    if r.get("count", 1) != 1:
        out["count"] = r["count"]
    item = r.get("id") or r["item"]
    out["id"] = SUBSTITUTES.get(item, item)
    return out


def write(ns, path, recipe):
    dst = os.path.join(OUT, ns, "recipe", *path.split("/"))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        json.dump(recipe, f, indent=2)
        f.write("\n")
    return f"{ns}:{path[:-5]}"


def main():
    done = []
    with jar("chemica-") as chemica, jar("create-1.21.1-") as create, jar("spelunkery-") as spelunkery:
        create_files, spelunkery_files = set(create.namelist()), set(spelunkery.namelist())
        for name in sorted(chemica.namelist()):
            if not (name.startswith("data/") and "/recipe/" in name and name.endswith(".json")):
                continue
            ns, path = name[5:].split("/recipe/", 1)
            recipe = json.loads(chemica.read(name))
            if not (recipe.get("type", "").startswith("create:") and broken(recipe)):
                continue
            if ns == "create" and name in create_files:
                legacy = name.replace("/recipe/", "/recipes/", 1)
                if legacy in spelunkery_files:
                    base = json.loads(spelunkery.read(legacy))
                    base.pop("fabric:load_conditions", None)
                    source = "Spelunkery's"
                else:
                    base, source = json.loads(create.read(name)), "Create's"
                known = {r.get("id") or r.get("item") for r in base["results"]}
                # only Chemica's own by-products: its deepslate copper copy also adds a stray minecraft:cobblestone
                extra = [result(r) for r in recipe["results"]
                         if (r.get("id") or r.get("item")) not in known and (r.get("id") or r.get("item")).startswith("chemica:")]
                base["results"] = base["results"] + extra
                done.append(write(ns, path, base) + f" ({source} recipe + {', '.join(e['id'] for e in extra) or 'nothing'})")
            else:
                fixed = dict(recipe)
                fixed["ingredients"] = [dict(i, type="neoforge:single") if isinstance(i, dict) and i.get("type") == "neoforge:fluid" else i
                                        for i in recipe.get("ingredients", [])]
                if "processingTime" in fixed:
                    fixed["processing_time"] = fixed.pop("processingTime")
                fixed["results"] = [result(r) if isinstance(r, dict) and "item" in r else r for r in recipe.get("results", [])]
                if "conditions" in fixed:
                    raise SystemExit(f"{ns}:{path}: legacy conditions on a recipe Create does not have; port by hand")
                done.append(write(ns, path, fixed) + " (format fixed)")
    for d in done:
        print("override", d)
    print(f"{len(done)} overrides in kubejs/data")


if __name__ == "__main__":
    main()
