#!/usr/bin/env python3
"""Registry snapshot for CI: the content validators need `/oalgocraft dump` output, which only a running game makes.

  python scripts/ci_registry.py pack     _build/registry -> ci/registry/*.xz, stamped with the server-side mod set
  python scripts/ci_registry.py unpack   ci/registry -> _build/registry, then item_ages.tsv recomputed from ages.json
  python scripts/ci_registry.py check    fail if the mods changed since the snapshot (rerun /oalgocraft dump, then pack)

The stamp is a hash of the lock's server-side mods (slug@version): the dump comes from the server, so client-only mods
such as renderers do not change it. item_ages.tsv is the core mod's resolution of config/oalgocraft/ages.json; unpack
recomputes it with the same rules (exempt_items -> items -> patterns -> tags -> namespaces -> fallback_age), so a
change to ages.json is checked at once instead of against the Ages at dump time.
"""
import fnmatch, hashlib, json, lzma, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, "ci", "registry")
DUMP = os.path.join(ROOT, "_build", "registry")
LOCK = os.path.join(ROOT, "scripts", "modlist.lock.json")
AGES = os.path.join(ROOT, "config", "oalgocraft", "ages.json")
SKIP = {"quest_index_cache.json"}  # a cache check_quest_content.py rebuilds


def stamp(lock_path=LOCK):
    with open(lock_path, encoding="utf-8") as fh:
        mods = json.load(fh)["mods"]
    keys = sorted(f"{m['slug']}@{m['version']}" for m in mods if m.get("server_side") != "unsupported")
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()


def read_tsv(path):
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, l.split("\t"))) for l in lines[1:] if l]


def resolve_ages(config, items, item_tags):
    """{item: (age, source)} as the core mod's AgeRules resolves it."""
    exempt = config.get("exempt_items", [])
    exempt_ids = {e for e in exempt if "*" not in e and "?" not in e} | {"minecraft:air"}
    exempt_globs = [e for e in exempt if "*" in e or "?" in e]
    patterns = config.get("patterns", [])
    if isinstance(patterns, dict):
        patterns = [{"pattern": k, "age": v} for k, v in patterns.items()]
    tags = [(t.lstrip("#"), a) for t, a in config.get("tags", {}).items()]
    out = {}
    for item in items:
        if item in exempt_ids:
            out[item] = (0, f"exempt_items ({item})")
            continue
        glob = next((g for g in exempt_globs if fnmatch.fnmatchcase(item, g)), None)
        if glob:
            out[item] = (0, f"exempt_items ({glob})")
        elif item in config.get("items", {}):
            out[item] = (config["items"][item], "items")
        elif (p := next((p for p in patterns if fnmatch.fnmatchcase(item, p["pattern"])), None)):
            out[item] = (p["age"], f"pattern {p['pattern']}")
        elif (t := next(((t, a) for t, a in tags if t in item_tags.get(item, ())), None)):
            out[item] = (t[1], f"tag #{t[0]}")
        elif item.split(":", 1)[0] in config.get("namespaces", {}):
            ns = item.split(":", 1)[0]
            out[item] = (config["namespaces"][ns], f"namespace {ns}")
        else:
            out[item] = (config.get("fallback_age", 16), "fallback_age")
    return out


def write_item_ages(dump=DUMP, ages_path=AGES):
    with open(ages_path, encoding="utf-8") as fh:
        config = json.load(fh)
    with open(os.path.join(dump, "items.txt"), encoding="utf-8") as fh:
        items = [l.strip() for l in fh if ":" in l]
    tags = {r["item"]: set(filter(None, r["tags"].split(","))) for r in read_tsv(os.path.join(dump, "item_tags.tsv"))}
    ages = resolve_ages(config, items, tags)
    with open(os.path.join(dump, "item_ages.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("item\tage\tsource\n")
        f.writelines(f"{i}\t{a}\t{s}\n" for i, (a, s) in ages.items())


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "pack":
        os.makedirs(SNAP, exist_ok=True)
        for old in os.listdir(SNAP):
            os.remove(os.path.join(SNAP, old))
        for name in sorted(os.listdir(DUMP)):
            full = os.path.join(DUMP, name)
            if name not in SKIP and os.path.isfile(full):
                with open(full, "rb") as fh:
                    data = fh.read()
                with open(os.path.join(SNAP, name + ".xz"), "wb") as out:
                    out.write(lzma.compress(data, preset=9))
        with open(os.path.join(SNAP, "STAMP"), "w", encoding="utf-8", newline="\n") as out:
            out.write(stamp() + "\n")
        print(f"packed {len(os.listdir(SNAP)) - 1} files into ci/registry")
    elif cmd == "unpack":
        os.makedirs(DUMP, exist_ok=True)
        for name in os.listdir(SNAP):
            if name.endswith(".xz"):
                with open(os.path.join(SNAP, name), "rb") as fh:
                    data = fh.read()
                with open(os.path.join(DUMP, name[:-3]), "wb") as out:
                    out.write(lzma.decompress(data))
        write_item_ages()
        print("unpacked ci/registry into _build/registry; item_ages.tsv recomputed from ages.json")
    elif cmd == "check":
        with open(os.path.join(SNAP, "STAMP"), encoding="utf-8") as fh:
            want = fh.read().strip()
        if want != stamp():
            print("the server-side mods changed since the registry snapshot: run `/oalgocraft dump` on a server with "
                  "this lock, copy the dump to _build/registry, then `python scripts/ci_registry.py pack`")
            return 1
        print("registry snapshot matches the mod lock")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
