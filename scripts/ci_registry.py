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
import concurrent.futures, hashlib, json, lzma, os, re, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, "ci", "registry")
DUMP = os.path.join(ROOT, "_build", "registry")
LOCK = os.path.join(ROOT, "scripts", "modlist.lock.json")
AGES = os.path.join(ROOT, "config", "oalgocraft", "ages.json")
SKIP = {"quest_index_cache.json"}  # a cache check_quest_content.py rebuilds
REQUIRED_DUMP_FILES = ("items.txt", "item_tags.tsv")


def _normalize_id(value):
    s = value.strip().lower()
    return s if ":" in s else f"minecraft:{s}"


def _normalize_glob(value):
    s = value.strip().lower()
    return s if ":" in s or s.startswith("*") else f"*:{s}"


def _glob_to_regex(glob):
    """Compile an AgeRules-style glob ('*' any run, '?' one char, everything else literal) to a regex."""
    parts = []
    lit = []
    for ch in glob:
        if ch == "*" or ch == "?":
            if lit:
                parts.append(re.escape("".join(lit)))
                lit.clear()
            parts.append(".*" if ch == "*" else ".")
        else:
            lit.append(ch)
    if lit:
        parts.append(re.escape("".join(lit)))
    return re.compile(r"\A" + "".join(parts) + r"\Z", re.DOTALL)


def _compile_pattern(idx, pat, age):
    norm_pat = _normalize_glob(pat)
    colon = norm_pat.find(":")
    if colon != -1 and "*" not in norm_pat[:colon] and "?" not in norm_pat[:colon]:
        ns = norm_pat[:colon]
        rest = norm_pat[colon + 1:]
        if len(rest) >= 2 and rest.startswith("*") and rest.endswith("*") and "*" not in rest[1:-1] and "?" not in rest[1:-1]:
            return ns, (idx, norm_pat, age, None, rest[1:-1])
        return ns, (idx, norm_pat, age, _glob_to_regex(norm_pat), None)
    return None, (idx, norm_pat, age, _glob_to_regex(norm_pat), None)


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


def compile_age_rules(config):
    """Precompile config/oalgocraft/ages.json rules matching AgeRules.java semantics."""
    exempt = config.get("exempt_items", [])
    exempt_ids = {_normalize_id(e) for e in exempt if "*" not in e and "?" not in e} | {"minecraft:air"}
    exempt_globs = [(_normalize_glob(e), _glob_to_regex(_normalize_glob(e))) for e in exempt if "*" in e or "?" in e]
    items_cfg = {_normalize_id(k): v for k, v in config.get("items", {}).items()}

    raw_patterns = config.get("patterns", [])
    if isinstance(raw_patterns, dict):
        raw_patterns = [{"pattern": k, "age": v} for k, v in raw_patterns.items()]
    ns_pats = {}
    wildcard_pats = []
    for idx, p in enumerate(raw_patterns):
        ns, entry = _compile_pattern(idx, p["pattern"], p["age"])
        if ns is not None:
            ns_pats.setdefault(ns, []).append(entry)
        else:
            wildcard_pats.append(entry)
    by_ns = {}
    for ns, entries in ns_pats.items():
        merged = entries + wildcard_pats
        merged.sort(key=lambda e: e[0])
        by_ns[ns] = [(e[1], e[2], e[3], e[4]) for e in merged]
    wildcard_only = [(e[1], e[2], e[3], e[4]) for e in wildcard_pats]

    tag_map = {}
    for idx, (t, a) in enumerate(config.get("tags", {}).items()):
        key = _normalize_id(t.lstrip("#"))
        if key not in tag_map:
            tag_map[key] = (idx, a)

    ns_cfg = {}
    for k, v in config.get("namespaces", {}).items():
        ns = k.strip().lower()
        if ns.endswith(":"):
            ns = ns[:-1]
        ns_cfg[ns] = v

    fallback = config.get("fallback_age", 16)
    return exempt_ids, exempt_globs, items_cfg, by_ns, wildcard_only, tag_map, ns_cfg, fallback


def resolve_ages(config, items, item_tags):
    """{item: (age, source)} as the core mod's AgeRules resolves it."""
    exempt_ids, exempt_globs, items_cfg, by_ns, wildcard_only, tag_map, ns_cfg, fallback = compile_age_rules(config)
    out = {}
    for item in items:
        norm = item if (":" in item and item.islower() and item == item.strip()) else _normalize_id(item)
        if norm in exempt_ids:
            out[item] = (0, f"exempt_items ({norm})")
            continue
        glob = next((g for g, rx in exempt_globs if rx.match(norm)), None)
        if glob is not None:
            out[item] = (0, f"exempt_items ({glob})")
            continue
        exact_age = items_cfg.get(norm)
        if exact_age is not None:
            out[item] = (exact_age, "items")
            continue
        ns, path = norm.split(":", 1)
        hit = None
        for pat, age, rx, substr in by_ns.get(ns, wildcard_only):
            if substr is not None:
                if substr in path:
                    hit = (age, f"pattern {pat}")
                    break
            elif rx.match(norm):
                hit = (age, f"pattern {pat}")
                break
        if hit is not None:
            out[item] = hit
            continue
        itags = item_tags.get(item)
        if itags is None and norm != item:
            itags = item_tags.get(norm)
        best = None
        if itags:
            for t in itags:
                info = tag_map.get(t)
                if info is not None and (best is None or info[0] < best[0]):
                    best = (info[0], info[1], t)
        if best is not None:
            out[item] = (best[1], f"tag #{best[2]}")
        elif ns in ns_cfg:
            out[item] = (ns_cfg[ns], f"namespace {ns}")
        else:
            out[item] = (fallback, "fallback_age")
    return out


def _read_item_tags_stream(path):
    tags = {}
    with open(path, encoding="utf-8") as fh:
        header_line = fh.readline()
        if not header_line:
            return tags
        head = header_line.rstrip("\r\n").split("\t")
        item_idx = head.index("item")
        tags_idx = head.index("tags")
        need = max(item_idx, tags_idx)
        for line in fh:
            line = line.rstrip("\r\n")
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) <= need:
                continue
            raw_tags = parts[tags_idx]
            if raw_tags:
                tags[parts[item_idx]] = set(filter(None, raw_tags.split(",")))
            else:
                tags[parts[item_idx]] = set()
    return tags


def write_item_ages(dump=DUMP, ages_path=AGES):
    with open(ages_path, encoding="utf-8") as fh:
        config = json.load(fh)
    with open(os.path.join(dump, "items.txt"), encoding="utf-8") as fh:
        items = [l.strip() for l in fh if ":" in l]
    tags = _read_item_tags_stream(os.path.join(dump, "item_tags.tsv"))
    ages = resolve_ages(config, items, tags)
    with open(os.path.join(dump, "item_ages.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("item\tage\tsource\n")
        f.writelines(f"{i}\t{a}\t{s}\n" for i, (a, s) in ages.items())


def _compress_file(src, dst):
    with open(src, "rb") as fh:
        data = fh.read()
    with open(dst, "wb") as out:
        out.write(lzma.compress(data, preset=9))


def pack(dump=DUMP, snap=SNAP, lock_path=LOCK):
    if not os.path.isdir(dump):
        raise FileNotFoundError(f"missing registry dump in {dump} (expected {', '.join(REQUIRED_DUMP_FILES)})")
    for required in REQUIRED_DUMP_FILES:
        if not os.path.isfile(os.path.join(dump, required)):
            raise FileNotFoundError(f"missing registry dump in {dump} (expected {required})")
    names = [n for n in sorted(os.listdir(dump)) if n not in SKIP and os.path.isfile(os.path.join(dump, n))]
    stamp_hex = stamp(lock_path) + "\n"
    snap_parent = os.path.dirname(os.path.abspath(snap)) or "."
    os.makedirs(snap_parent, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=snap_parent, prefix=".registry-pack-") as stage:
        jobs = [(os.path.join(dump, name), os.path.join(stage, name + ".xz")) for name in names]
        workers = min(4, os.cpu_count() or 1, max(1, len(jobs)))
        if workers > 1:
            with concurrent.futures.ThreadPoolExecutor(workers) as pool:
                list(pool.map(lambda pair: _compress_file(*pair), jobs))
        else:
            for src, dst in jobs:
                _compress_file(src, dst)
        with open(os.path.join(stage, "STAMP"), "w", encoding="utf-8", newline="\n") as out:
            out.write(stamp_hex)

        os.makedirs(snap, exist_ok=True)
        keep = {name + ".xz" for name in names} | {"STAMP"}
        for name in sorted(keep):
            os.replace(os.path.join(stage, name), os.path.join(snap, name))
        for old in os.listdir(snap):
            if old not in keep:
                os.remove(os.path.join(snap, old))
    return len(names)


def unpack(dump=DUMP, snap=SNAP, ages_path=AGES):
    os.makedirs(dump, exist_ok=True)
    for name in os.listdir(snap):
        if name.endswith(".xz") and name != "item_ages.tsv.xz":
            with open(os.path.join(snap, name), "rb") as fh:
                data = fh.read()
            with open(os.path.join(dump, name[:-3]), "wb") as out:
                out.write(lzma.decompress(data))
    write_item_ages(dump=dump, ages_path=ages_path)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "pack":
        try:
            count = pack()
        except FileNotFoundError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"packed {count} files into ci/registry")
    elif cmd == "unpack":
        unpack()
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
