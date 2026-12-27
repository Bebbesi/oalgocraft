#!/usr/bin/env python3
"""Dump top Modrinth NeoForge mods per category (for the MC version in scripts/platform.json) to _build/catalog.tsv."""
import json, os, sys, urllib.parse, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "scripts", "platform.json"), encoding="utf-8") as fh:
    MC = json.load(fh)["minecraft"]
UA = {"User-Agent": "oalgocraft-modpack-builder/0.1"}
cats = sys.argv[1:] or ["technology","magic","adventure","storage","food","worldgen","equipment","mobs","decoration","utility","transportation","game-mechanics","management","optimization","economy"]
seen, rows = set(), []
for c in cats:
    for off in range(0, 200, 100):
        f = json.dumps([[f"versions:{MC}"],["categories:neoforge"],["project_type:mod"],[f"categories:{c}"]])
        u = "https://api.modrinth.com/v2/search?" + urllib.parse.urlencode({"facets": f, "index": "downloads", "limit": 100, "offset": off})
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as resp:
            hits = json.load(resp)["hits"]
        for h in hits:
            if h["slug"] in seen: continue
            seen.add(h["slug"])
            rows.append((h["slug"], h["downloads"], c, h["client_side"], h["server_side"], h["title"].replace("\t"," "), (h["description"] or "").replace("\t"," ").replace("\n"," ")[:110]))
os.makedirs(os.path.join(ROOT, "_build"), exist_ok=True)
with open(os.path.join(ROOT, "_build", "catalog.tsv"), "w", encoding="utf-8") as w:
    for r in rows: w.write("\t".join(map(str, r)) + "\n")
print(len(rows), "unique projects")
