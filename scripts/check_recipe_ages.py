#!/usr/bin/env python3
"""Audit Age rules against the real recipe graph (needs `/oalgocraft dump` output in _build/registry).

  python scripts/check_recipe_ages.py [--top 40] [--ns sophisticatedbackpacks]

For every item that has recipes, the earliest Age in which it can actually be crafted is the lowest, over its
recipes, of the highest Age among the item and the recipe's ingredients (the dump records, for tag ingredients,
the earliest-Age item the tag accepts). An item whose craft Age is later than its own Age is "early-locked":
players unlock it before they can make it. That is not an error by itself (some items also drop as loot), but a
large gap usually means the Age rule or the recipe needs a look. Results are grouped by namespace.
"""
import argparse
import collections
import lzma
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "_build" / "registry"
CI_REG = ROOT / "ci" / "registry"


def rows(name):
    p = REG / name
    if p.is_file():
        lines = p.read_text(encoding="utf-8").splitlines()
    else:
        lines = lzma.decompress((CI_REG / (name + ".xz")).read_bytes()).decode("utf-8").splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, l.split("\t"))) for l in lines[1:] if l]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--ns", default="")
    ap.add_argument("--min-gap", type=int, default=2)
    a = ap.parse_args()
    age = {r["item"]: int(r["age"]) for r in rows("item_ages.tsv")}
    recipes = collections.defaultdict(list)
    for r in rows("recipes.tsv"):
        recipes[r["result"]].append([i for i in r.get("ingredients", "").split(",") if i])
    gaps = []
    for item, rs in recipes.items():
        if item not in age or age[item] < 1:
            continue
        craft = min(max([age[item]] + [age.get(i, 16) for i in ing]) for ing in rs)
        if craft - age[item] >= a.min_gap and (not a.ns or item.startswith(a.ns + ":")):
            worst = min(rs, key=lambda ing: max([0] + [age.get(i, 16) for i in ing]))
            blocker = max(worst, key=lambda i: age.get(i, 16)) if worst else "?"
            gaps.append((craft - age[item], item, age[item], craft, blocker, age.get(blocker, 16)))
    by_ns = collections.Counter(g[1].split(":")[0] for g in gaps)
    print(f"{len(recipes)} craftable items, {len(gaps)} unlocked >= {a.min_gap} Ages before they can be crafted")
    print("by namespace:", ", ".join(f"{n} {c}" for n, c in by_ns.most_common(25)))
    for g in sorted(gaps, reverse=True)[:a.top]:
        print(f"  {g[1]}: Age {g[2]} but craftable at Age {g[3]} (needs {g[4]}, Age {g[5]})")


if __name__ == "__main__":
    main()
