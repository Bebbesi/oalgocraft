#!/usr/bin/env python3
"""Keep, check and apply the list of patches for the mod jars: port/jar-patches.json.

  python port/tools/jar_patches.py list [text]          the patches in order, or only those of jars with this text
  python port/tools/jar_patches.py check                the list itself (CI runs this, no jars needed)
  python port/tools/jar_patches.py verify <mods folder> which patches the jars in a folder have; changes nothing
  python port/tools/jar_patches.py apply <mods folder>  apply the missing ones in order. Use a copy of the folder.

verify and apply take --jar <text> to look only at jars whose name contains the text.
documentation/JAR_PATCHES.md explains how to add a patch.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
MANIFEST = TOOLS.parent / "jar-patches.json"
KEYS = {"script", "jars", "check", "apply"}


def load(path: Path = MANIFEST) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def problems(manifest: dict, scripts: set[str]) -> tuple[list[str], list[str]]:
    """Return the errors in the list and the existing scripts that are missing from it."""
    errors = []
    seen = set()
    calls = set()
    for number, patch in enumerate(manifest["patches"], 1):
        name = patch.get("script", f"patch {number}")
        if set(patch) != KEYS:
            errors.append(f"{name}: needs exactly the keys {', '.join(sorted(KEYS))}")
            continue
        if name not in scripts:
            errors.append(f"{name}: no such script in port/tools")
        if not patch["jars"]:
            errors.append(f"{name}: names no jar")
        call = (name, *patch["check"])
        if call in calls:
            errors.append(f"{name}: is in the list twice with the same call")
        calls.add(call)
        seen.add(name)
    old = set(manifest["old"])
    errors += [f"{name}: is in 'patches', so remove it from 'old'" for name in sorted(old & seen)]
    errors += [f"{name}: is in 'old', but there is no such script" for name in sorted(old - scripts)]
    return errors, sorted(scripts - seen - old)


def patch_scripts() -> set[str]:
    return {path.name for path in TOOLS.glob("patch_*.py")}


def chosen(manifest: dict, text: str | None) -> list[dict]:
    """Return the patches in order, only those of jars whose name contains the text if there is one."""
    return [patch for patch in manifest["patches"]
            if not text or any(text.lower() in jar.lower() for jar in patch["jars"])]


def run(patch: dict, action: str, mods: Path) -> tuple[int, str]:
    arguments = [argument.replace("{mods}", str(mods)) for argument in patch[action]]
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, str(TOOLS / patch["script"]), *arguments], env=environment,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                          errors="replace")
    return done.returncode, done.stdout


def last_lines(output: str) -> str:
    return "\n".join("         " + line for line in output.strip().splitlines()[-6:])


def verify(patches: list[dict], mods: Path, apply: bool) -> int:
    """Check each patch in order, apply it if asked and needed, and return how many are not in the jars."""
    missing = 0
    for patch in patches:
        name = patch["script"]
        absent = [jar for jar in patch["jars"] if not (mods / jar).is_file()]
        if absent:
            missing += 1
            print(f"NO JAR   {name}: {', '.join(absent)}")
            continue
        code, output = run(patch, "check", mods)
        if code == 0:
            print(f"ok       {name}")
            continue
        if apply:
            applied, output = run(patch, "apply", mods)
            code, after = run(patch, "check", mods)
            if applied == 0 and code == 0:
                print(f"applied  {name}")
                continue
            output = f"apply ended with {applied}:\n{last_lines(output)}\ncheck ended with {code}:\n{last_lines(after)}"
        else:
            output = last_lines(output)
        missing += 1
        print(f"NOT OK   {name}")
        print(output)
        if apply:
            print("Stopped, because later patches can depend on this one.")
            break
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list").add_argument("jar", nargs="?")
    commands.add_parser("check")
    for name in ("verify", "apply"):
        command = commands.add_parser(name)
        command.add_argument("mods", type=Path)
        command.add_argument("--jar")
    args = parser.parse_args()
    manifest = load()

    if args.command == "check":
        errors, unlisted = problems(manifest, patch_scripts())
        for error in errors:
            print(f"ERROR: {error}")
        for name in unlisted:
            print(f"WARNING: {name} is not in port/jar-patches.json. See documentation/JAR_PATCHES.md.")
        listed = {patch["script"] for patch in manifest["patches"]}
        print(f"{len(listed)} scripts listed, {len(manifest['old'])} old scripts to sort, "
              f"{len(unlisted)} new scripts missing, {len(errors)} error(s)")
        return 1 if errors else 0

    patches = chosen(manifest, args.jar)
    if args.command == "list":
        for patch in patches:
            print(f"{patch['script']}: {', '.join(patch['jars'])}")
        return 0
    if not args.mods.is_dir():
        parser.error(f"no such folder: {args.mods}")
    missing = verify(patches, args.mods.resolve(), args.command == "apply")
    print(f"{len(patches)} patches, {missing} not ok")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
