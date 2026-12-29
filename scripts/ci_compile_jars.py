"""Download only the pack jars the mod builds compile against (modsrc/*/build.gradle packJar(...)) into mods/.

CI has no mods/ folder: this takes the exact files from scripts/modlist.lock.json (Modrinth CDN, FTB maven) and checks
their hash, so the build sees the same versions as the pack.

  python scripts/ci_compile_jars.py          the jars the Java modules compile against
  python scripts/ci_compile_jars.py --all    every locked jar, for the checks that read mod jars (check_deps.py,
                                             check_bridge_recipes.py, check_ore_tags.py). Patched jars come as their
                                             upstream file; jars marked "manual" (not downloadable) are skipped and
                                             listed.
"""
import concurrent.futures, glob, hashlib, json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fetch(entry, mods, *, use_upstream=True):
    """Download one lock entry into mods/ unless a file with the right hash is there already (the CI cache)."""
    if use_upstream:
        algo = "sha512" if entry.get("upstream_sha512") or entry.get("sha512") else "sha1"
        want = entry.get("upstream_sha512") or entry[algo]
        path = os.path.join(mods, entry.get("upstream_filename") or entry["filename"])
    else:
        algo = "sha512" if entry.get("sha512") else "sha1"  # FTB mods come from maven.ftb.dev with a SHA-1 only
        want = entry[algo]
        path = os.path.join(mods, entry["filename"])
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            if hashlib.new(algo, fh.read()).hexdigest() == want:
                return path
    req = urllib.request.Request(entry["url"], headers={"User-Agent": "oalgocraft-ci/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = resp.read()
    if hashlib.new(algo, data).hexdigest() != want:
        raise SystemExit(f"{algo} mismatch for {entry['filename']}")
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def download_all():
    with open(os.path.join(ROOT, "scripts", "modlist.lock.json"), encoding="utf-8") as fh:
        lock = json.load(fh)["mods"]
    mods = os.path.join(ROOT, "mods")
    os.makedirs(mods, exist_ok=True)
    wanted = [m for m in lock if not m.get("manual")]
    keep = {m.get("upstream_filename") or m["filename"] for m in wanted}
    for old in os.listdir(mods):  # jars of mods removed from the lock would still be scanned
        if old.endswith(".jar") and old not in keep:
            os.remove(os.path.join(mods, old))
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda m: fetch(m, mods), wanted))
    print(f"{len(wanted)} jars in mods/")
    for m in lock:
        if m.get("manual"):
            print(f"skipped (manual download, not checked): {m['filename']}")


def main():
    if "--all" in sys.argv:
        return download_all()
    prefixes = set()
    for gradle in glob.glob(os.path.join(ROOT, "modsrc", "*", "build.gradle")):
        with open(gradle, encoding="utf-8") as fh:
            prefixes |= set(re.findall(r"packJar\('([^']+)'\)", fh.read()))
    with open(os.path.join(ROOT, "scripts", "modlist.lock.json"), encoding="utf-8") as fh:
        lock = json.load(fh)["mods"]
    mods = os.path.join(ROOT, "mods")
    os.makedirs(mods, exist_ok=True)
    for prefix in sorted(prefixes):
        entry = next((m for m in lock if m["filename"].startswith(prefix)), None)
        if entry is None:
            sys.exit(f"no locked jar starts with {prefix!r}")
        fetch(entry, mods, use_upstream=False)
        print(f"{prefix:28} -> {entry['filename']}")


if __name__ == "__main__":
    main()
