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
from concurrent.futures import ThreadPoolExecutor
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


def _resolve_asm_cp() -> str | None:
    if os.environ.get("OALGO_ASM_CP") or os.environ.get("ASM_CP"):
        return None
    try:
        from jar_tools import find_asm_classpath
        return find_asm_classpath()
    except Exception:
        return None


def _parse_jobs(value: str) -> int:
    if value.lower() == "auto":
        return max(1, min(os.cpu_count() or 4, 8))
    jobs = int(value)
    if jobs < 1:
        raise argparse.ArgumentTypeError("--jobs must be >= 1 or 'auto'")
    return jobs


def run(
    patch: dict,
    action: str,
    mods: Path,
    *,
    timeout: float = 300.0,
    extra_env: dict[str, str] | None = None,
) -> tuple[int, str]:
    arguments = [argument.replace("{mods}", str(mods)) for argument in patch[action]]
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    if extra_env:
        environment.update(extra_env)
    try:
        done = subprocess.run(
            [sys.executable, str(TOOLS / patch["script"]), *arguments],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT after {timeout}s"
    return done.returncode, done.stdout


def last_lines(output: str) -> str:
    return "\n".join("         " + line for line in output.strip().splitlines()[-6:])


def _run_one(
    patch: dict,
    mods: Path,
    apply: bool,
    *,
    timeout: float,
    extra_env: dict[str, str] | None,
) -> tuple[int, list[str]]:
    name = patch["script"]
    absent = [jar for jar in patch["jars"] if not (mods / jar).is_file()]
    if absent:
        return 1, [f"NO JAR   {name}: {', '.join(absent)}"]
    code, output = run(patch, "check", mods, timeout=timeout, extra_env=extra_env)
    if code == 0:
        return 0, [f"ok       {name}"]
    if apply:
        applied, output = run(patch, "apply", mods, timeout=timeout, extra_env=extra_env)
        code, after = run(patch, "check", mods, timeout=timeout, extra_env=extra_env)
        if applied == 0 and code == 0:
            return 0, [f"applied  {name}"]
        output = f"apply ended with {applied}:\n{last_lines(output)}\ncheck ended with {code}:\n{last_lines(after)}"
    else:
        output = last_lines(output)
    lines = [f"NOT OK   {name}", output]
    if apply:
        lines.append("Stopped, because later patches can depend on this one.")
    return 1, lines


def _jar_components(patches: list[dict]) -> list[list[int]]:
    """Group patch indices into connected components by shared target jar, preserving order within each group."""
    parent = list(range(len(patches)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    first_by_jar: dict[str, int] = {}
    for idx, patch in enumerate(patches):
        for jar in patch["jars"]:
            owner = first_by_jar.get(jar)
            if owner is None:
                first_by_jar[jar] = idx
            else:
                ra, rb = find(idx), find(owner)
                if ra != rb:
                    parent[ra] = rb

    groups: dict[int, list[int]] = {}
    for idx in range(len(patches)):
        groups.setdefault(find(idx), []).append(idx)
    return list(groups.values())


def verify(
    patches: list[dict],
    mods: Path,
    apply: bool,
    *,
    jobs: int = 1,
    timeout: float = 300.0,
) -> int:
    """Check each patch in order, apply it if asked and needed, and return how many are not in the jars."""
    asm_cp = _resolve_asm_cp()
    extra_env = {"OALGO_ASM_CP": asm_cp} if asm_cp else None

    if jobs <= 1 or len(patches) <= 1:
        missing = 0
        for patch in patches:
            bad, lines = _run_one(patch, mods, apply, timeout=timeout, extra_env=extra_env)
            for line in lines:
                print(line)
            missing += bad
            if apply and bad:
                break
        return missing

    workers = min(jobs, len(patches))
    missing = 0
    if not apply:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(
                    lambda p: _run_one(p, mods, False, timeout=timeout, extra_env=extra_env),
                    patches,
                )
            )
        for bad, lines in results:
            missing += bad
            for line in lines:
                print(line)
        return missing

    components = _jar_components(patches)

    def run_component(indices: list[int]) -> list[tuple[int, int, list[str]]]:
        out: list[tuple[int, int, list[str]]] = []
        for idx in indices:
            bad, lines = _run_one(patches[idx], mods, True, timeout=timeout, extra_env=extra_env)
            out.append((idx, bad, lines))
            if bad:
                break
        return out

    all_out: list[tuple[int, int, list[str]]] = []
    with ThreadPoolExecutor(max_workers=min(workers, len(components))) as pool:
        for comp_out in pool.map(run_component, components):
            all_out.extend(comp_out)
    for _idx, bad, lines in sorted(all_out, key=lambda item: item[0]):
        missing += bad
        for line in lines:
            print(line)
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
        command.add_argument("--jobs", type=_parse_jobs, default=1, help="parallel workers (N or 'auto', default: 1)")
        command.add_argument("--timeout", type=float, default=300.0, help="per-patch timeout in seconds (default: 300)")
    args = parser.parse_args()
    manifest = load()

    if args.command == "check":
        errors, unlisted = problems(manifest, patch_scripts())
        for error in errors:
            print(f"ERROR: {error}")
        for name in unlisted:
            print(f"WARNING: {name} is not in port/jar-patches.json. See documentation/JAR_PATCHES.md.")
        for patch in manifest["patches"]:
            script = patch.get("script", "?")
            check_args = patch.get("check") or []
            apply_args = patch.get("apply") or []
            if not apply_args or "{mods}" not in " ".join(check_args) or "{mods}" not in " ".join(apply_args):
                print(f"WARNING: {script} omits '{{mods}}' or has empty 'apply' in port/jar-patches.json.")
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
    missing = verify(patches, args.mods.resolve(), args.command == "apply", jobs=args.jobs, timeout=args.timeout)
    print(f"{len(patches)} patches, {missing} not ok")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
