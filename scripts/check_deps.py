#!/usr/bin/env python3
"""Offline dependency check: read every mod jar's neoforge.mods.toml and report mandatory dependencies that nothing in
mods/ provides. Exits 1 when one is missing.
   python scripts/check_deps.py [mods_dir] [--server]   (--server: only jars present in _server/mods)"""
import io, json, os, sys, tomllib, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILT_IN = {"neoforge", "minecraft", "forge", "java"}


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


def jars_inside(jar):
    """Paths of the jars that NeoForge loads from inside this one. They can be in any folder, e.g. META-INF/jars."""
    if "META-INF/jarjar/metadata.json" not in jar.namelist():
        return []
    return [entry["path"] for entry in json.loads(jar.read("META-INF/jarjar/metadata.json")).get("jars", [])]


def scan(jar, side, provided, needs):
    """Add the mods of a jar, and of the jars inside it, to provided and what they require to needs."""
    names = jar.namelist()
    for name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
        if name in names:
            toml = tomllib.loads(jar.read(name).decode("utf-8", "replace"))
            mods = toml.get("mods", [])
            mod_ids = [m["modId"] for m in ([mods] if isinstance(mods, dict) else mods)
                       if isinstance(m, dict) and m.get("modId")]
            provided.update(mod_ids)
            needs += [(owner, dep["modId"], dep.get("versionRange", ""))
                      for owner, dep in dependencies(toml, mod_ids) if is_required(dep, side)]
            break
    name_set = set(names)
    for path in jars_inside(jar):
        if path not in name_set:
            print(f"cannot read nested jar {path}", file=sys.stderr)
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(jar.read(path))) as nested:
                scan(nested, side, provided, needs)
        except (zipfile.BadZipFile, OSError, KeyError) as e:
            print(f"cannot read nested jar {path}: {e}", file=sys.stderr)


def find_missing(mods_dir, side="CLIENT"):
    """(provided mod ids, {missing dependency: [who needs it]})."""
    if not os.path.isdir(mods_dir):
        raise FileNotFoundError(f"mods directory not found: {mods_dir}")
    provided, needs, bad_jars = set(BUILT_IN), [], []
    for f in sorted(os.listdir(mods_dir)):
        if f.endswith(".jar"):
            try:
                with zipfile.ZipFile(os.path.join(mods_dir, f)) as jar:
                    scan(jar, side, provided, needs)
            except Exception as e:
                print("cannot read", f, e)
                bad_jars.append(f)
    missing = {}
    for owner, dep, versions in needs:
        if dep not in provided:
            missing.setdefault(dep, set()).add(f"{owner} {versions}".strip())
    if bad_jars:
        missing["<unreadable-jar>"] = sorted(bad_jars)
    return provided, {dep: sorted(by) for dep, by in sorted(missing.items())}


def main(args):
    server = "--server" in args
    default = os.path.join("_server", "mods") if server else "mods"
    mods_dir = os.path.join(ROOT, next((a for a in args if not a.startswith("--")), default))
    try:
        provided, missing = find_missing(mods_dir, "SERVER" if server else "CLIENT")
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"{len(provided)} mod ids provided; missing mandatory deps: {len(missing)}")
    for dep, by in missing.items():
        print(f"  {dep:28s} needed by {', '.join(by)}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
