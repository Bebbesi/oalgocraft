#!/usr/bin/env python3
"""Report OalgoCraft Minecraft 26.4 port status from repository metadata.

Runs offline by default and never overwrites documentation/PORT_26_4.md unless
--write <path> is passed explicitly. Pass --check-upstream to query Modrinth
for NeoForge 26.4 builds of legacy mods in scripts/modlist.lock.json.

  python scripts/port_status.py
  python scripts/port_status.py --json
  python scripts/port_status.py --check-upstream
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "port" / "tools"))
import jar_patches  # noqa: E402

UA = {"User-Agent": "oalgocraft-port-status", "Content-Type": "application/json"}


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _launcher_version() -> str:
    csproj = ROOT / "launcher" / "OalgoCraft.Launcher.csproj"
    if not csproj.is_file():
        return "unknown"
    match = re.search(r"<Version>([^<]+)</Version>", csproj.read_text(encoding="utf-8"))
    return match.group(1).strip() if match else "unknown"


def _mods_src_status() -> list[dict]:
    base = ROOT / "port" / "mods-src"
    if not base.is_dir():
        return []
    modules = []
    for child in sorted(p for p in base.iterdir() if p.is_dir()):
        wrapper = child / "gradle" / "wrapper" / "gradle-wrapper.properties"
        gradle_ver = None
        if wrapper.is_file():
            m = re.search(r"gradle-([0-9.]+)-", wrapper.read_text(encoding="utf-8"))
            gradle_ver = m.group(1) if m else None
        build_gradle = child / "build.gradle"
        external_jar_dep = False
        if build_gradle.is_file():
            txt = build_gradle.read_text(encoding="utf-8")
            external_jar_dep = bool(re.search(r"compileOnly\s+files\(", txt))
        test_dir = child / "src" / "test"
        test_files = sum(1 for p in test_dir.rglob("*.java")) if test_dir.is_dir() else 0
        modules.append({
            "name": child.name,
            "gradle_wrapper": gradle_ver,
            "has_gradlew": (child / "gradlew").is_file(),
            "test_files": test_files,
            "external_jar_dep": external_jar_dep,
            "standalone_ci": not external_jar_dep,
        })
    return modules


def _modrinth_req(url: str, body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.load(resp)


def _check_upstream(mc_version: str) -> dict:
    lock = _read_json(ROOT / "scripts" / "modlist.lock.json")["mods"]
    hashes = [m.get("upstream_sha512") or m["sha512"] for m in lock if m.get("sha512")]
    nf = _modrinth_req(
        "https://api.modrinth.com/v2/version_files/update",
        {"hashes": hashes, "algorithm": "sha512", "loaders": ["neoforge"], "game_versions": [mc_version]},
    )
    fab = _modrinth_req(
        "https://api.modrinth.com/v2/version_files/update",
        {"hashes": hashes, "algorithm": "sha512", "loaders": ["fabric"], "game_versions": [mc_version]},
    )
    ids = {
        m["slug"]: m["url"].split("/data/")[1].split("/")[0]
        for m in lock
        if "cdn.modrinth.com/data/" in (m.get("url") or "")
    }
    all_ids = sorted(set(ids.values()))
    projects = {}
    for i in range(0, len(all_ids), 100):
        q = urllib.parse.quote(json.dumps(all_ids[i : i + 100]))
        for proj in _modrinth_req(f"https://api.modrinth.com/v2/projects?ids={q}"):
            projects[proj["id"]] = proj
    counts: collections.Counter[str] = collections.Counter()
    for m in lock:
        h = m.get("upstream_sha512") or m.get("sha512")
        if h in nf:
            counts["neoforge_target"] += 1
        elif h in fab:
            counts["fabric_only_target"] += 1
        elif ids.get(m["slug"]) not in projects:
            counts["non_modrinth"] += 1
        else:
            counts["no_target_release"] += 1
    return {"legacy_lock_mods": len(lock), "target_mc": mc_version, "counts": dict(counts)}


def collect_status(check_upstream: bool = False) -> dict:
    platform = _read_json(ROOT / "scripts" / "platform.json")
    manifest = jar_patches.load()
    scripts = jar_patches.patch_scripts()
    patch_errors, unlisted = jar_patches.problems(manifest, scripts)
    listed_unique = sorted({p["script"] for p in manifest["patches"]})
    lock_26_4 = _read_json(ROOT / "port" / "modlist.26.4.lock.json")
    patches_dir = ROOT / "port" / "patches"
    patch_dirs = sum(1 for p in patches_dir.iterdir() if p.is_dir()) if patches_dir.is_dir() else 0

    status = {
        "date": str(datetime.date.today()),
        "launcher_version": _launcher_version(),
        "platform": {
            "minecraft": platform["minecraft"],
            "neoforge": platform["neoforge"],
            "java": platform["java"],
        },
        "modlist_26_4_lock": {
            "mc": lock_26_4.get("mc"),
            "neoforge": lock_26_4.get("neoforge"),
            "moddev_gradle": lock_26_4.get("moddev_gradle"),
            "fml_loader": lock_26_4.get("fml_loader"),
            "renderer": lock_26_4.get("renderer"),
            "mods_count": len(lock_26_4.get("mods", [])),
        },
        "jar_patches": {
            "patch_scripts_total": len(scripts),
            "listed_entries": len(manifest["patches"]),
            "listed_unique": len(listed_unique),
            "old_to_sort": len(manifest["old"]),
            "unlisted": unlisted,
            "errors": patch_errors,
            "patch_dirs": patch_dirs,
        },
        "mods_src": _mods_src_status(),
    }
    if check_upstream:
        status["upstream"] = _check_upstream(platform["minecraft"])
    return status


def format_markdown(status: dict) -> str:
    p = status["platform"]
    jp = status["jar_patches"]
    lk = status["modlist_26_4_lock"]
    lines = [
        f"# OalgoCraft MC {p['minecraft']} Port Status (`v{status['launcher_version']}`)",
        "",
        f"Generated on {status['date']} from repository metadata (`scripts/platform.json`, `port/jar-patches.json`, `port/modlist.26.4.lock.json`, `port/mods-src/`).",
        "",
        "## Platform",
        "",
        f"- Minecraft: `{p['minecraft']}`",
        f"- NeoForge: `{p['neoforge']}` (MDG `{lk['moddev_gradle']}`, FML `{lk['fml_loader']}`)",
        f"- Java: `{p['java']}`",
        f"- Renderer: `{lk['renderer']}`",
        f"- `port/modlist.26.4.lock.json` entries: `{lk['mods_count']}`",
        "",
        "## Jar Patch Registry",
        "",
        f"- `port/tools/patch_*.py`: `{jp['patch_scripts_total']}`",
        f"- Registered in `port/jar-patches.json`: `{jp['listed_unique']}` unique (`{jp['listed_entries']}` entries)",
        f"- Grandfathered in `old`: `{jp['old_to_sort']}`",
        f"- Unlisted: `{len(jp['unlisted'])}`",
        f"- Errors: `{len(jp['errors'])}`",
        f"- `port/patches/` directories: `{jp['patch_dirs']}`",
        "",
        "## `port/mods-src/` Modules",
        "",
        "| Module | Wrapper Gradle | Test Files | Standalone CI |",
        "|---|---|---:|---|",
    ]
    for m in status["mods_src"]:
        gw = m["gradle_wrapper"] or "none"
        ci = "yes" if m["standalone_ci"] else "no (external JAR)"
        lines.append(f"| `{m['name']}` | `{gw}` | {m['test_files']} | {ci} |")
    if jp["unlisted"]:
        lines += ["", "Unlisted patchers:", ""] + [f"- `{name}`" for name in jp["unlisted"]]
    if jp["errors"]:
        lines += ["", "Manifest errors:", ""] + [f"- {err}" for err in jp["errors"]]
    if "upstream" in status:
        up = status["upstream"]
        lines += [
            "",
            f"## Upstream Check (legacy `scripts/modlist.lock.json` -> MC {up['target_mc']})",
            "",
        ] + [f"- `{k}`: {v}" for k, v in sorted(up["counts"].items())]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown")
    parser.add_argument("--check-upstream", action="store_true", help="Query Modrinth API for legacy lock updates")
    parser.add_argument("--write", type=Path, help="Optional output file path (never writes automatically)")
    args = parser.parse_args()

    status = collect_status(check_upstream=args.check_upstream)
    output = (json.dumps(status, indent=2) + "\n") if args.json else format_markdown(status)
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(output, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(output)
    return 1 if status["jar_patches"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
