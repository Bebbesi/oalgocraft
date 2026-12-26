#!/usr/bin/env python3
"""Build the EN/IT display-name tables for every item, entity, biome and structure of the pack.

  python scripts/lang_names.py      # writes _build/registry/names_en_us.json and names_it_it.json

Sources, in priority order (later ones override earlier): the vanilla client jar (English), the vanilla
it_it.json from the installed asset index, every mod jar in mods/, KubeJS assets. Only lang files are read
from the jars; nothing is executed. Keys are the raw translation keys (item.ns.path, block.ns.path,
entity.ns.path, biome.ns.path, ...), so callers look names up the same way the game does.
"""
import glob
import json
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "_build", "registry")


def read_json(data):
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}


def from_jar(path, code):
    out = {}
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.startswith("assets/") and n.endswith(f"/lang/{code}.json"):
                    d = read_json(z.read(n))
                    if isinstance(d, dict):
                        out.update({k: v for k, v in d.items() if isinstance(v, str)})
    except (zipfile.BadZipFile, OSError):
        pass
    return out


def minecraft_version():
    with open(os.path.join(ROOT, "scripts", "platform.json"), encoding="utf-8") as fh:
        return json.load(fh)["minecraft"]


def vanilla_it():
    idx = sorted(glob.glob(os.path.join(ROOT, "_client", "assets", "indexes", "*.json")))
    for p in reversed(idx):
        with open(p, encoding="utf-8") as fh:
            objs = json.load(fh).get("objects", {})
        h = (objs.get("minecraft/lang/it_it.json") or {}).get("hash")
        if h:
            f = os.path.join(ROOT, "_client", "assets", "objects", h[:2], h)
            if os.path.exists(f):
                with open(f, "rb") as fh:
                    return read_json(fh.read())
    return {}


def build(code):
    names = {}
    mc = minecraft_version()
    vjar = os.path.join(ROOT, "_client", "versions", mc, f"{mc}.jar")
    names.update(from_jar(vjar, "en_us"))      # English base, so untranslated keys still get a readable name
    if code == "it_it":
        names.update(vanilla_it())
    for jar in sorted(glob.glob(os.path.join(ROOT, "mods", "*.jar"))):
        if code == "it_it":
            names.update({k: v for k, v in from_jar(jar, "en_us").items() if k not in names})
        names.update(from_jar(jar, code))
    for p in glob.glob(os.path.join(ROOT, "kubejs", "assets", "*", "lang", code + ".json")):
        with open(p, "rb") as fh:
            names.update(read_json(fh.read()))
    return names


def main():
    os.makedirs(OUT, exist_ok=True)
    for code in ("en_us", "it_it"):
        names = build(code)
        with open(os.path.join(OUT, f"names_{code}.json"), "w", encoding="utf-8") as fh:
            json.dump(names, fh, ensure_ascii=False)
        print(code, len(names), "keys")


if __name__ == "__main__":
    main()
