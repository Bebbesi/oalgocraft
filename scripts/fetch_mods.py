#!/usr/bin/env python3
"""Resolve + download OalgoCraft mods.

  python scripts/fetch_mods.py resolve      # resolve modlist.json -> scripts/modlist.lock.json (no downloads)
  python scripts/fetch_mods.py add slug[=role] ...   # add mods + missing deps to the list and lock; locked mods keep their versions
  python scripts/fetch_mods.py pin version_id[=role] ...   # lock an exact Modrinth version (new mod, upgrade or downgrade)
  python scripts/fetch_mods.py download    # download every jar in the lock (sha verified) into _build/cache and mods/
Only hosts used: api.modrinth.com / cdn.modrinth.com (Modrinth) and maven.ftb.dev (FTB's official maven); manual jars (e.g. CurseForge-only) are kept in the lock with `"manual": true`.
"""
import datetime, hashlib, json, os, shutil, sys, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "oalgocraft-modpack-builder/0.1"}
LIST = os.path.join(ROOT, "scripts", "modlist.json")
LOCK = os.path.join(ROOT, "scripts", "modlist.lock.json")
CACHE = os.path.join(ROOT, "_build", "cache")

def http_json(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if attempt == 2: raise
        except Exception:
            if attempt == 2: raise

def versions_for(slug, cfg):
    q = urllib.parse.urlencode({"game_versions": json.dumps([cfg["mc"]]), "loaders": json.dumps([cfg["loader"]])})
    return http_json(f"https://api.modrinth.com/v2/project/{slug}/version?{q}")

def pick(vs):
    order = {"release": 0, "beta": 1, "alpha": 2}
    def published(v):
        ts = v.get("date_published") or ""
        return -datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() if ts else 0
    vs = sorted(vs, key=lambda v: (order.get(v["version_type"], 3), published(v)))
    return vs[0]

def resolve():
    with open(LIST, encoding="utf-8") as fh:
        cfg = json.load(fh)
    manual = {}
    if os.path.exists(LOCK):
        with open(LOCK, encoding="utf-8") as fh:
            manual = {m["slug"]: m for m in json.load(fh).get("mods", []) if m.get("manual")}
    out, errors, queue, seen = dict(manual), [], [(m["slug"], m.get("role", "").strip(), True) for m in cfg["mods"] if m["slug"] not in manual], set(manual)
    while queue:
        key, role, explicit = queue.pop(0)
        if key in seen: continue
        seen.add(key)
        proj = http_json(f"https://api.modrinth.com/v2/project/{key}")
        if not proj:
            errors.append((key, "project not found", role)); continue
        if proj["slug"] in out:
            seen.add(proj["id"]); continue
        vs = versions_for(proj["id"], cfg)
        if not vs:
            errors.append((proj["slug"], "no 1.21.1 neoforge version", role)); continue
        v = pick(vs)
        f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
        out[proj["slug"]] = {
            "slug": proj["slug"], "title": proj["title"], "role": role or "dependency",
            "explicit": explicit, "version": v["version_number"], "channel": v["version_type"],
            "client_side": proj["client_side"], "server_side": proj["server_side"],
            "license": (proj.get("license") or {}).get("id"),
            "filename": f["filename"], "url": f["url"], "sha512": f["hashes"]["sha512"], "size": f["size"],
        }
        for d in v["dependencies"]:
            if d["dependency_type"] == "required" and d.get("project_id") and d["project_id"] not in seen:
                queue.append((d["project_id"], "dependency of " + proj["slug"], False))
        # dependency ids are project ids; map seen by slug after fetching
        seen.add(proj["id"])
    for m in cfg.get("maven", []):
        fn = m["url"].rsplit("/", 1)[1]
        sha1 = urllib.request.urlopen(urllib.request.Request(m["url"] + ".sha1", headers=UA), timeout=60).read().decode().strip().split()[0]
        out[m["id"]] = {"slug": m["id"], "title": m["id"], "role": m["role"].strip(), "explicit": True, "version": fn, "channel": "release",
                        "client_side": "required", "server_side": "required", "license": "see FTB maven", "filename": fn,
                        "url": m["url"], "sha1": sha1, "size": 0}
    with open(LOCK, "w", encoding="utf-8") as fh:
        json.dump({"mc": cfg["mc"], "loader": cfg["loader"], "neoforge": cfg["neoforge"], "mods": sorted(out.values(), key=lambda x: x["slug"])}, fh, indent=1)
    print(f"resolved {len(out)} mods ({sum(1 for m in out.values() if m['explicit'])} explicit)")
    for e in errors: print("  UNRESOLVED:", *e)
    nonrel = [m["slug"] for m in out.values() if m["channel"] != "release"]
    if nonrel: print("  non-release builds:", ", ".join(nonrel))

def add(slugs_roles):
    """Append new mods (and their missing required dependencies) to modlist.json and the lock without re-resolving
    the mods already locked, so tested versions never move. Each argument is slug or slug=role."""
    with open(LIST, encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(LOCK, encoding="utf-8") as fh:
        lock = json.load(fh)
    locked = {m["slug"] for m in lock["mods"]}
    listed = {m["slug"] for m in cfg["mods"]}
    queue = [(s.split("=", 1)[0].strip(), s.split("=", 1)[1].strip() if "=" in s else "", True) for s in slugs_roles]
    added, seen = [], set()
    while queue:
        key, role, explicit = queue.pop(0)
        if key in seen:
            continue
        seen.add(key)
        proj = http_json(f"https://api.modrinth.com/v2/project/{key}")
        if not proj:
            raise SystemExit(f"project not found: {key}")
        seen.add(proj["id"])
        seen.add(proj["slug"])
        if proj["slug"] in locked:
            continue
        vs = versions_for(proj["id"], cfg)
        if not vs:
            raise SystemExit(f"no {cfg['mc']} {cfg['loader']} version: {proj['slug']}")
        v = pick(vs)
        f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
        entry = {"slug": proj["slug"], "title": proj["title"], "role": role if explicit else "dependency",
                 "explicit": explicit, "version": v["version_number"], "channel": v["version_type"],
                 "client_side": proj["client_side"], "server_side": proj["server_side"],
                 "license": (proj.get("license") or {}).get("id"), "filename": f["filename"], "url": f["url"],
                 "sha512": f["hashes"]["sha512"], "size": f["size"]}
        lock["mods"].append(entry); locked.add(proj["slug"]); added.append(entry)
        if explicit and proj["slug"] not in listed:
            cfg["mods"].append({"slug": proj["slug"], "role": role}); listed.add(proj["slug"])
        for d in v["dependencies"]:
            if d["dependency_type"] == "required" and d.get("project_id") and d["project_id"] not in seen:
                queue.append((d["project_id"], "", False))
    lock["mods"].sort(key=lambda x: x["slug"])
    with open(LOCK, "w", encoding="utf-8") as fh:
        json.dump(lock, fh, indent=1)
    with open(LIST, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1, ensure_ascii=False)
    for e in added:
        print(f"added {e['slug']} {e['version']} ({e['channel']}) {e['filename']} client={e['client_side']} server={e['server_side']}")
    if not added:
        print("nothing new")

def pin(args):
    """Lock exact Modrinth versions: each argument is version_id or version_id=role. A mod already in the lock is
    switched to that version (its old jar leaves mods/; it stays in _build/cache). New explicit mods join modlist.json.
    Dependencies are not added: name them too, or check with `python scripts/check_deps.py`."""
    with open(LIST, encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(LOCK, encoding="utf-8") as fh:
        lock = json.load(fh)
    listed = {m["slug"] for m in cfg["mods"]}
    for a in args:
        vid, role = (a.split("=", 1) + [""])[:2]
        vid, role = vid.strip(), role.strip()
        v = http_json(f"https://api.modrinth.com/v2/version/{vid}")
        if not v:
            raise SystemExit(f"version not found: {vid}")
        if cfg["mc"] not in v["game_versions"] or cfg["loader"] not in v["loaders"]:
            raise SystemExit(f"{vid} is not a {cfg['mc']} {cfg['loader']} build")
        proj = http_json(f"https://api.modrinth.com/v2/project/{v['project_id']}")
        f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
        old = next((m for m in lock["mods"] if m["slug"] == proj["slug"]), None)
        entry = {"slug": proj["slug"], "title": proj["title"], "role": role or (old or {}).get("role") or "dependency",
                 "explicit": True if role else (old or {}).get("explicit", False), "version": v["version_number"],
                 "channel": v["version_type"], "client_side": proj["client_side"], "server_side": proj["server_side"],
                 "license": (proj.get("license") or {}).get("id"), "filename": f["filename"], "url": f["url"],
                 "sha512": f["hashes"]["sha512"], "size": f["size"]}
        if old:
            lock["mods"].remove(old)
            if old["filename"] != entry["filename"] and os.path.exists(os.path.join(ROOT, "mods", old["filename"])):
                os.remove(os.path.join(ROOT, "mods", old["filename"]))
            print(f"pinned {proj['slug']} {old['version']} -> {entry['version']} ({entry['channel']})")
        else:
            print(f"added {proj['slug']} {entry['version']} ({entry['channel']}) client={entry['client_side']} server={entry['server_side']}")
        lock["mods"].append(entry)
        if role and proj["slug"] not in listed:
            cfg["mods"].append({"slug": proj["slug"], "role": role}); listed.add(proj["slug"])
    lock["mods"].sort(key=lambda x: x["slug"])
    with open(LOCK, "w", encoding="utf-8") as fh:
        json.dump(lock, fh, indent=1)
    with open(LIST, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1, ensure_ascii=False)

def download():
    with open(LOCK, encoding="utf-8") as fh:
        lock = json.load(fh)
    os.makedirs(CACHE, exist_ok=True); os.makedirs(os.path.join(ROOT, "mods"), exist_ok=True)
    for m in lock["mods"]:
        dst = os.path.join(CACHE, m["filename"])
        def ok(p):
            if not os.path.exists(p): return False
            h = hashlib.sha512() if "sha512" in m else hashlib.sha1()
            with open(p, "rb") as fh:
                for b in iter(lambda: fh.read(1 << 20), b""): h.update(b)
            return h.hexdigest() == m.get("sha512", m.get("sha1"))
        if not ok(dst) and m.get("manual"):
            # Manual jars (not on Modrinth, e.g. CurseForge-only) are placed in mods/ by hand; keep a cached copy.
            src = os.path.join(ROOT, "mods", m["filename"])
            if not ok(src):
                raise SystemExit(f"MANUAL JAR MISSING {m['filename']}: download it from {m['url']} into mods/")
            shutil.copy2(src, dst)
        if not ok(dst):
            print("downloading", m["filename"])
            req = urllib.request.Request(m["url"], headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r, open(dst, "wb") as w: shutil.copyfileobj(r, w)
            if not ok(dst): raise SystemExit("HASH MISMATCH " + m["filename"])
        tgt = os.path.join(ROOT, "mods", m["filename"])
        if os.path.exists(tgt) and not os.path.samefile(dst, tgt) and not ok(tgt):
            os.remove(tgt)
        if not os.path.exists(tgt): os.link(dst, tgt)   # hard link: no second copy on disk
    print("done")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "add":
        add(sys.argv[2:])
    elif cmd == "pin":
        pin(sys.argv[2:])
    elif cmd in ("resolve", "download"):
        {"resolve": resolve, "download": download}[cmd]()
    else:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
