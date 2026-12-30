#!/usr/bin/env python3
"""Offline dependency check: read every mod jar's neoforge.mods.toml and report mandatory dependencies that nothing in
mods/ provides. Exits 1 when one is missing.
   python scripts/check_deps.py [mods_dir] [--server]   (--server: only jars present in _server/mods)"""
import argparse, io, json, os, sys, tomllib, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILT_IN = {"neoforge", "minecraft", "forge", "java"}
MAX_NEST_DEPTH = 8
MAX_NESTED_JAR_BYTES = 256 * 1024 * 1024


def dependencies(toml, mod_ids):
    """(owner, dependency) pairs. NeoForge metadata has them as [[dependencies]], [dependencies.modid] or
    [[dependencies.modid]]; the first shape does not name the owner, which is then the mod of the file."""
    raw = toml.get("dependencies") or []
    by_owner = raw.items() if isinstance(raw, dict) else [(mod_ids[0] if mod_ids else "?", raw)]
    for owner, entries in by_owner:
        if isinstance(entries, dict):
            entries = [entries] if "modId" in entries else entries.values()
        for dep in entries if not isinstance(entries, str) else ():
            if isinstance(dep, dict) and "modId" in dep:
                yield owner, dep


def is_required(dep, side):
    kind = str(dep.get("type", "required" if dep.get("mandatory", True) else "optional")).lower()
    return kind == "required" and str(dep.get("side", "BOTH")).upper() in ("BOTH", side)


def jars_inside(jar, name_set=None):
    """Paths of the jars that NeoForge loads from inside this one. They can be in any folder, e.g. META-INF/jars."""
    meta = "META-INF/jarjar/metadata.json"
    if (meta not in name_set) if name_set is not None else (meta not in jar.namelist()):
        return []
    try:
        data = json.loads(jar.read(meta))
    except (ValueError, KeyError, OSError) as e:
        print(f"cannot read {meta}: {e}", file=sys.stderr)
        return []
    if not isinstance(data, dict) or not isinstance(data.get("jars"), list):
        print(f"invalid {meta}: expected object with 'jars' list", file=sys.stderr)
        return []
    paths = []
    for entry in data["jars"]:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"]:
            paths.append(entry["path"])
        else:
            print(f"invalid entry in {meta}: {entry!r}", file=sys.stderr)
    return paths


def scan(jar, side, provided, needs, _depth=0):
    """Add the mods of a jar, and of the jars inside it, to provided and what they require to needs."""
    if _depth > MAX_NEST_DEPTH:
        print(f"nested jar depth limit ({MAX_NEST_DEPTH}) exceeded", file=sys.stderr)
        return
    name_set = set(jar.namelist())
    local_provided, local_needs = set(), []
    for name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
        if name in name_set:
            toml = tomllib.loads(jar.read(name).decode("utf-8", "replace"))
            mods = toml.get("mods", [])
            mod_ids = [m["modId"] for m in ([mods] if isinstance(mods, dict) else mods)
                       if isinstance(m, dict) and m.get("modId")]
            local_provided.update(mod_ids)
            local_needs.extend(
                (owner, dep["modId"], dep.get("versionRange", ""))
                for owner, dep in dependencies(toml, mod_ids) if is_required(dep, side)
            )
            break
    for path in jars_inside(jar, name_set):
        if path not in name_set:
            print(f"cannot read nested jar {path}", file=sys.stderr)
            continue
        try:
            info = jar.getinfo(path)
            if info.file_size > MAX_NESTED_JAR_BYTES:
                print(f"skipping oversized nested jar {path} ({info.file_size} bytes)", file=sys.stderr)
                continue
            with zipfile.ZipFile(io.BytesIO(jar.read(path))) as nested:
                scan(nested, side, local_provided, local_needs, _depth + 1)
        except (zipfile.BadZipFile, OSError, KeyError, tomllib.TOMLDecodeError) as e:
            print(f"cannot read nested jar {path}: {e}", file=sys.stderr)
    provided.update(local_provided)
    needs.extend(local_needs)


def find_missing(mods_dir, side="CLIENT"):
    """(provided mod ids, {missing dependency: [who needs it]})."""
    if not os.path.isdir(mods_dir):
        raise FileNotFoundError(f"mods directory not found: {mods_dir}")
    provided, needs, bad_jars = set(BUILT_IN), [], []
    for f in sorted(os.listdir(mods_dir)):
        if not f.endswith(".jar"):
            continue
        jar_path = os.path.join(mods_dir, f)
        if not os.path.isfile(jar_path):
            continue
        try:
            with zipfile.ZipFile(jar_path) as jar:
                scan(jar, side, provided, needs)
        except Exception as e:
            print(f"cannot read {f}: {e}", file=sys.stderr)
            bad_jars.append(f)
    missing = {}
    for owner, dep, versions in needs:
        if dep not in provided:
            missing.setdefault(dep, set()).add(f"{owner} {versions}".strip())
    if bad_jars:
        missing["<unreadable-jar>"] = sorted(bad_jars)
    return provided, {dep: sorted(by) for dep, by in sorted(missing.items())}


def main(args):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mods_dir", nargs="?", help="Directory of mod jars (default: mods or _server/mods with --server)")
    parser.add_argument("--server", action="store_true", help="Check server-side mandatory dependencies")
    try:
        parsed = parser.parse_args(args)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    default = os.path.join("_server", "mods") if parsed.server else "mods"
    mods_dir = os.path.join(ROOT, parsed.mods_dir or default)
    try:
        provided, missing = find_missing(mods_dir, "SERVER" if parsed.server else "CLIENT")
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"{len(provided)} mod ids provided; missing mandatory deps: {len(missing)}")
    for dep, by in missing.items():
        print(f"  {dep:28s} needed by {', '.join(by)}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
