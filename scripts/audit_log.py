#!/usr/bin/env python3
"""Group the ERROR/WARN noise of a NeoForge log so real conflicts stand out.

  python scripts/audit_log.py [_server/logs/latest.log] [--loaded <mod ids file>] [--show <group>]

For every loot table / recipe that failed to load it reports *why* (unknown item of an absent mod, removed loot
function, unknown condition, ...) and whether the owning namespace is a loaded mod. "Absent-mod compat" means the data
only refers to mods that are not in the pack, so nothing in the game can use it.
"""
import argparse
import collections
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def loaded_mod_ids():
    """Mod ids declared by the jars in mods/ (neoforge.mods.toml), plus minecraft/neoforge/c."""
    ids = {"minecraft", "neoforge", "c", "forge", "common"}
    for f in os.listdir(os.path.join(ROOT, "mods")):
        if not f.endswith(".jar"):
            continue
        try:
            with zipfile.ZipFile(os.path.join(ROOT, "mods", f)) as z:
                stack = [z]
                while stack:
                    zz = stack.pop()
                    for n in zz.namelist():
                        if n == "META-INF/neoforge.mods.toml":
                            ids.update(re.findall(r'(?m)^\s*modId\s*=\s*"([^"]+)"', zz.read(n).decode("utf-8", "replace")))
                        elif n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                            import io
                            try:
                                stack.append(zipfile.ZipFile(io.BytesIO(zz.read(n))))
                            except zipfile.BadZipFile:
                                pass
        except zipfile.BadZipFile:
            pass
    return ids


NS_RE = re.compile(r"\b([a-z0-9_.-]+):[a-z0-9_./-]+")


def reason_of(line):
    m = re.search(r"(Unknown registry key in ResourceKey\[[^\]]+\]: [a-z0-9_.-]+:[^ ;,'\"]+|Unknown element name:[^;]*|"
                  r"No key [a-z_]+|Unknown (?:loot )?(?:function|condition|type)[^;]*|"
                  r"Failed to get element [a-z0-9_.-]+:[^ ;,'\"]+|Input does not contain a key \[[a-z_]+\][^;]*|"
                  r"Not a JSON object[^;]*|Missing key[^;]*|[A-Za-z]+Exception: [^;]{0,120})", line)
    return m.group(1).strip() if m else line[-160:]


def analyze_lines(lines, mods, items):
    """Group errors and high-severity regression warnings from NeoForge / Almost Unified logs."""
    groups = collections.defaultdict(list)
    for i, l in enumerate(lines):
        if "fall back to fallback_age=" in l and "[oalgocraft]" in l:
            groups[("age_fallback", "REVIEW")].append(l.strip())
            continue
        if "is bound to multiple stone variant tags" in l:
            groups[("ore_tags", "REVIEW")].append(l.strip())
            continue
        if "Unbound values in registry" in l or "FatalStartupException" in l:
            groups[("registry", "REVIEW")].append(l.strip())
            continue
        if "/ERROR]" not in l and "/FATAL]" not in l:
            continue
        m = re.search(r"Couldn't parse element ResourceKey\[[^\]]*loot_table\]:([a-z0-9_.-]+:[^ ]+)", l)
        if "loot" in l.lower() and m:
            kind, obj = "loot", m.group(1)
        elif (m := re.search(r"Parsing error loading recipe ([a-z0-9_.-]+:[^ :]+)", l)):
            kind, obj = "recipe", m.group(1)
        else:
            src = re.search(r"\[([^\]]+)/\]:", l)
            groups[("other", src.group(1) if src else "?")].append(l)
            continue
        ctx = l + " " + " ".join(lines[i + 1:i + 3])
        reason = reason_of(ctx)
        refs = {n for n in NS_RE.findall(reason)}
        absent = sorted(r for r in refs if r not in mods)
        owner = obj.split(":")[0]
        unknown = re.findall(r"Unknown registry key in ResourceKey\[minecraft:root / minecraft:item\]: ([a-z0-9_.-]+:[a-z0-9_/.-]+)", ctx)
        block_item = obj.replace(":blocks/", ":", 1) if ":blocks/" in obj else None
        if owner not in mods:
            verdict = "owner mod absent"
        elif absent:
            verdict = "absent-mod compat (" + ",".join(absent) + ")"
        elif items and block_item and block_item not in items:
            verdict = "table of an unregistered block (unused)"
        elif items and unknown and all(u not in items for u in unknown) and kind == "recipe" and \
                any(u.split(":")[0] == owner for u in unknown):
            verdict = "recipe of the mod's own unregistered/disabled item"
        else:
            verdict = "REVIEW"
        groups[(kind, verdict)].append(f"{obj}  <-  {reason}")
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log", nargs="?", default=os.path.join(ROOT, "_server", "logs", "latest.log"))
    ap.add_argument("--show", help="print every line of this group")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any REVIEW group is non-empty")
    a = ap.parse_args()
    mods = loaded_mod_ids() if os.path.isdir(os.path.join(ROOT, "mods")) else {"minecraft", "neoforge", "c", "forge", "common"}
    reg = os.path.join(ROOT, "_build", "registry", "items.txt")   # written from /oalgocraft dump
    items = set(open(reg, encoding="utf-8").read().split()) if os.path.exists(reg) else set()
    lines = open(a.log, encoding="utf-8", errors="replace").read().splitlines()
    groups = analyze_lines(lines, mods, items)
    has_review = False
    for key in sorted(groups, key=lambda k: (k[0], k[1] != "REVIEW", k[1])):
        entries = groups[key]
        if key[1] == "REVIEW" and entries:
            has_review = True
        print(f"[{key[0]}] {key[1]}: {len(entries)}")
        show = a.show and (a.show == key[1] or a.show == key[0] or a.show in key[1])
        for it in (entries if show or key[1] == "REVIEW" else entries[:3]):
            print("    " + it[:260])
    if a.strict and has_review:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
