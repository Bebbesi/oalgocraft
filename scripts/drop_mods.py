#!/usr/bin/env python3
"""Remove mods from modlist.json and the lock (with reason) and prune their jars.  usage: drop_mods.py "reason" slug [slug...]

Only the named entries leave the lock: every other mod keeps its tested version. (This used to run
`fetch_mods.py resolve`, which re-picks the newest version of every mod in the pack.) Dependencies that only the
dropped mods needed stay locked; drop them by name too if they should go.
"""
import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def atomic_write_json(path: str, data: dict, *, ensure_ascii: bool = False) -> None:
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            dir=os.path.dirname(os.path.abspath(path)),
            delete=False,
            encoding="utf-8",
            newline="\n",
        ) as fh:
            tmp_path = fh.name
            json.dump(data, fh, indent=1, ensure_ascii=ensure_ascii)
            fh.write("\n")
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def drop_mods(root: str, reason: str, slugs: set[str]) -> int:
    list_path = os.path.join(root, "scripts", "modlist.json")
    lock_path = os.path.join(root, "scripts", "modlist.lock.json")
    with open(list_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(lock_path, encoding="utf-8") as fh:
        lock = json.load(fh)

    removed_from_list = {m["slug"] for m in cfg["mods"] if m["slug"] in slugs}
    cfg["mods"] = [m for m in cfg["mods"] if m["slug"] not in slugs]

    maven_entries = cfg.get("maven", [])
    removed_from_maven = {m["id"] for m in maven_entries if m.get("id") in slugs}
    if removed_from_maven:
        cfg["maven"] = [m for m in maven_entries if m.get("id") not in slugs]

    gone = [m for m in lock["mods"] if m["slug"] in slugs]
    lock["mods"] = [m for m in lock["mods"] if m["slug"] not in slugs]

    already_excluded = {e["slug"] for e in cfg.get("excluded", [])}
    removed_any = removed_from_list | removed_from_maven | {m["slug"] for m in gone}
    if removed_any - already_excluded:
        cfg.setdefault("excluded", []).extend(
            {"slug": s, "reason": reason} for s in sorted(removed_any - already_excluded)
        )

    atomic_write_json(list_path, cfg, ensure_ascii=False)
    atomic_write_json(lock_path, lock, ensure_ascii=False)

    gone_slugs = {m["slug"] for m in gone}
    for m in gone:
        print("unlocked", m["slug"], m["version"])
    for s in sorted(removed_from_maven):
        print("removed maven entry:", s)
    for s in sorted(slugs - gone_slugs):
        if s in removed_from_list or s in removed_from_maven:
            print("not in the lock (removed from modlist.json):", s)
        else:
            print("not in the lock:", s)

    keep = {m["filename"] for m in lock["mods"]}
    gone_files = {m["filename"] for m in gone} - keep
    if gone_files:
        for d in ("mods", os.path.join("_server", "mods")):
            full = os.path.join(root, d)
            if not os.path.isdir(full):
                continue
            for f in os.listdir(full):
                if f.endswith(".jar") and f in gone_files:
                    jar_path = os.path.join(full, f)
                    if os.path.isfile(jar_path):
                        os.remove(jar_path)
                        print("removed", d, f)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reason", help="Reason for excluding the mod(s)")
    parser.add_argument("slugs", nargs="+", help="Mod slug(s) or maven id(s) to remove")
    args = parser.parse_args(argv)
    reason = args.reason.strip()
    if not reason:
        parser.error("reason must not be empty")
    return drop_mods(ROOT, reason, set(args.slugs))


if __name__ == "__main__":
    raise SystemExit(main())
