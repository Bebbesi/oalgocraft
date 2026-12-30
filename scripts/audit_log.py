#!/usr/bin/env python3
"""Group the ERROR/WARN noise of a NeoForge log so real conflicts stand out.

  python scripts/audit_log.py [_server/logs/latest.log] [--loaded <mod ids file>] [--show <group>]

For every loot table / recipe that failed to load it reports *why* (unknown item of an absent mod, removed loot
function, unknown condition, ...) and whether the owning namespace is a loaded mod. "Absent-mod compat" means the data
only refers to mods that are not in the pack, so nothing in the game can use it.
"""
import argparse
import collections
import io
import json
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


MOD_ID_RE = re.compile(r"""(?m)^\s*modId\s*=\s*["']([^"']+)["']""")


def _scan_mod_ids_zip(zf, ids, depth=0):
    names = zf.namelist()
    name_set = set(names)
    if "META-INF/neoforge.mods.toml" in name_set:
        toml = zf.read("META-INF/neoforge.mods.toml").decode("utf-8", "replace")
        ids.update(MOD_ID_RE.findall(toml))
    if depth >= 2:
        return
    nested_paths = []
    if "META-INF/jarjar/metadata.json" in name_set:
        try:
            jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8", "replace"))
            if isinstance(jj, dict):
                nested_paths = [
                    e["path"] for e in jj.get("jars", [])
                    if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"] in name_set
                ]
        except (ValueError, UnicodeDecodeError):
            pass
    if not nested_paths:
        nested_paths = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
    for n in nested_paths:
        try:
            with zipfile.ZipFile(io.BytesIO(zf.read(n))) as nz:
                _scan_mod_ids_zip(nz, ids, depth + 1)
        except (zipfile.BadZipFile, OSError, KeyError):
            pass


def loaded_mod_ids(mods_dir=None):
    """Mod ids declared by the jars in mods/ (neoforge.mods.toml), plus minecraft/neoforge/c."""
    ids = {"minecraft", "neoforge", "c", "forge", "common"}
    folder = mods_dir if mods_dir is not None else os.path.join(ROOT, "mods")
    if not os.path.isdir(folder):
        return ids
    for f in os.listdir(folder):
        if not f.endswith(".jar"):
            continue
        try:
            with zipfile.ZipFile(os.path.join(folder, f)) as z:
                _scan_mod_ids_zip(z, ids)
        except (zipfile.BadZipFile, OSError):
            pass
    return ids


_URL_RE = re.compile(r"\b(?:https?|file|ftp)://\S+")
_TIMESTAMP_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\b")
NS_RE = re.compile(r"(?<![A-Za-z0-9_./-])([a-z][a-z0-9_.-]*):[a-z0-9_./-]+(?!://)")
_REASON_RE = re.compile(
    r"(Unknown registry key in ResourceKey\[[^\]]+\]: [a-z0-9_.-]+:[^ ;,'\"]+|Unknown element name:[^;]*|"
    r"No key [a-z_]+|Unknown (?:loot )?(?:function|condition|type)[^;]*|"
    r"Failed to get element [a-z0-9_.-]+:[^ ;,'\"]+|Input does not contain a key \[[a-z_]+\][^;]*|"
    r"Not a JSON object[^;]*|Missing key[^;]*|[A-Za-z]+Exception: [^;]{0,120})"
)
_LOOT_RE = re.compile(r"Couldn't parse element ResourceKey\[[^\]]*loot_table\]:([a-z0-9_.-]+:[^ ]+)")
_RECIPE_RE = re.compile(r"Parsing error loading recipe ([a-z0-9_.-]+:[^ :]+)")
_SRC_RE = re.compile(r"\[([^\]]+)/\]:")
_UNKNOWN_ITEM_RE = re.compile(
    r"Unknown registry key in ResourceKey\[minecraft:root / minecraft:item\]: ([a-z0-9_.-]+:[a-z0-9_/.-]+)"
)


def reason_of(line):
    m = _REASON_RE.search(line)
    return m.group(1).strip() if m else line[-160:]


def _reason_with_match(line):
    m = _REASON_RE.search(line)
    return (m.group(1).strip(), True) if m else (line[-160:], False)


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
        m = _LOOT_RE.search(l)
        if "loot" in l.lower() and m:
            kind, obj = "loot", m.group(1)
        elif (m := _RECIPE_RE.search(l)):
            kind, obj = "recipe", m.group(1)
        else:
            src = _SRC_RE.search(l)
            groups[("other", src.group(1) if src else "?")].append(l)
            continue
        ctx = l + " " + " ".join(lines[i + 1:i + 3])
        reason, matched_reason = _reason_with_match(ctx)
        if matched_reason:
            cleaned = _TIMESTAMP_RE.sub(" ", _URL_RE.sub(" ", reason))
            refs = set(NS_RE.findall(cleaned))
        else:
            refs = set()
        absent = sorted(r for r in refs if r not in mods)
        owner = obj.split(":")[0]
        unknown = _UNKNOWN_ITEM_RE.findall(ctx)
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("log", nargs="?", default=os.path.join(ROOT, "_server", "logs", "latest.log"))
    ap.add_argument("--loaded", help="optional text file of loaded mod IDs (one per line)")
    ap.add_argument("--show", help="print every line of this group")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any REVIEW group is non-empty")
    a = ap.parse_args(argv)
    if a.loaded:
        with open(a.loaded, encoding="utf-8", errors="replace") as fh:
            mods = {"minecraft", "neoforge", "c", "forge", "common"} | {
                tok.strip() for tok in fh.read().split() if tok.strip()
            }
    else:
        mods = loaded_mod_ids()
    reg = os.path.join(ROOT, "_build", "registry", "items.txt")   # written from /oalgocraft dump
    if os.path.exists(reg):
        with open(reg, encoding="utf-8", errors="replace") as fh:
            items = set(fh.read().split())
    else:
        items = set()
    with open(a.log, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    groups = analyze_lines(lines, mods, items)
    has_review = False
    for key in sorted(groups, key=lambda k: (k[0], k[1] != "REVIEW", k[1])):
        entries = groups[key]
        if key[1] == "REVIEW" and entries:
            has_review = True
        print(f"[{key[0]}] {key[1]}: {len(entries)}")
        show = bool(a.show) and (a.show == key[0] or a.show in key[1])
        shown = entries if show or key[1] == "REVIEW" else entries[:3]
        for it in shown:
            print("    " + it[:260])
        if len(entries) > len(shown):
            print(f"    ... ({len(entries) - len(shown)} more)")
    if a.strict and has_review:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
