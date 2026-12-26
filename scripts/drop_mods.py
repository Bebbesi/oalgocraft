#!/usr/bin/env python3
"""Remove mods from modlist.json and the lock (with reason) and prune their jars.  usage: drop_mods.py "reason" slug [slug...]

Only the named entries leave the lock: every other mod keeps its tested version. (This used to run
`fetch_mods.py resolve`, which re-picks the newest version of every mod in the pack.) Dependencies that only the
dropped mods needed stay locked; drop them by name too if they should go.
"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if len(sys.argv) < 3:
    raise SystemExit("usage: drop_mods.py \"reason\" slug [slug...]")
reason, slugs = sys.argv[1], set(sys.argv[2:])
p = os.path.join(ROOT, "scripts", "modlist.json")
with open(p, encoding="utf-8") as fh:
    c = json.load(fh)
removed_from_list = {m["slug"] for m in c["mods"] if m["slug"] in slugs}
c["mods"] = [m for m in c["mods"] if m["slug"] not in slugs]
lp = os.path.join(ROOT, "scripts", "modlist.lock.json")
with open(lp, encoding="utf-8") as fh:
    lock = json.load(fh)
gone = [m for m in lock["mods"] if m["slug"] in slugs]
lock["mods"] = [m for m in lock["mods"] if m["slug"] not in slugs]
already_excluded = {e["slug"] for e in c.get("excluded", [])}
removed_any = removed_from_list | {m["slug"] for m in gone}
c.setdefault("excluded", []).extend({"slug": s, "reason": reason} for s in sorted(removed_any - already_excluded))
with open(p, "w", encoding="utf-8") as fh:
    json.dump(c, fh, indent=1, ensure_ascii=False)
with open(lp, "w", encoding="utf-8") as fh:
    json.dump(lock, fh, indent=1)
for m in gone:
    print("unlocked", m["slug"], m["version"])
for s in sorted(slugs - {m["slug"] for m in gone}):
    print("not in the lock:", s)
keep = {m["filename"] for m in lock["mods"]}
for d in ("mods", os.path.join("_server", "mods")):
    full = os.path.join(ROOT, d)
    if not os.path.isdir(full):
        continue
    for f in os.listdir(full):
        if f.endswith(".jar") and f in {m["filename"] for m in gone} and f not in keep:
            os.remove(os.path.join(full, f)); print("removed", d, f)
