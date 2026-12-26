#!/usr/bin/env python3
"""Run the generators and fail if their output differs from the committed files. Usage: python scripts/ci_generated.py

Text is compared without line-ending differences, images by their pixels (Pillow versions encode the same image to
different PNG bytes). Needs the registry snapshot (python scripts/ci_registry.py unpack) and Pillow.
"""
import io, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERATORS = ["gen_ages", "gen_unify", "gen_docs", "gen_ui_theme", "gen_classes", "gen_gear_textures"]


def git(*args, binary=False):
    return subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=ROOT, capture_output=True, check=True,
                          **({} if binary else {"encoding": "utf-8"})).stdout


def pixels(data):
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    return img.size, img.tobytes()


def find_stale(changed_lines, root=ROOT):
    stale = []
    for line in changed_lines:
        if not line:
            continue
        status = line[:2]
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if status == "??":
            stale.append(f"{path} (new file, not committed)")
            continue
        full = os.path.join(root, path)
        if not os.path.exists(full):
            stale.append(f"{path} (deleted)")
            continue
        old = git("show", f"HEAD:{path}", binary=True)
        with open(full, "rb") as fh:
            new = fh.read()
        if path.endswith(".png"):
            same = pixels(old) == pixels(new)
        else:
            same = old.replace(b"\r\n", b"\n") == new.replace(b"\r\n", b"\n")
        if not same:
            stale.append(path)
    return stale


def main():
    for g in GENERATORS:
        subprocess.run([sys.executable, f"scripts/{g}.py"], cwd=ROOT, check=True)
    changed = git("status", "--porcelain", "--untracked-files=all").splitlines()
    stale = find_stale(changed)
    for path in stale:
        print(f"stale: {path}")
    if stale:
        print("committed output is older than its generator: run " + ", ".join(GENERATORS) + " and commit the result")
        return 1
    print(f"{len(GENERATORS)} generators: committed output is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
