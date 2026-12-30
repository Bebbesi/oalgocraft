#!/usr/bin/env python3
"""Run the generators and fail if their output differs from the committed files. Usage: python scripts/ci_generated.py

Text is compared without line-ending differences, images by their pixels (Pillow versions encode the same image to
different PNG bytes). Needs the registry snapshot (python scripts/ci_registry.py unpack) and Pillow.
"""
import io, os, subprocess, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERATORS = ["gen_ages", "gen_unify", "gen_docs", "gen_ui_theme", "gen_classes", "gen_gear_textures"]


def git(*args, binary=False):
    return subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=ROOT, capture_output=True, check=True,
                          **({} if binary else {"encoding": "utf-8"})).stdout


def parse_porcelain_z(raw: str) -> list[tuple[str, str]]:
    """Parse `git status --porcelain=v1 -z --untracked-files=all` into (status, path) pairs without quoting bugs."""
    tokens = raw.split("\0")
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry:
            continue
        status = entry[:2]
        path = entry[3:]
        if "R" in status or "C" in status:
            # In -z v1 mode, rename/copy emits "XY new_path\0old_path\0".
            if i < len(tokens):
                i += 1
        out.append((status, path))
    return out


def _batch_git_show_head(paths: list[str], cwd: str = ROOT) -> dict[str, bytes]:
    """Read HEAD:<path> blobs for multiple paths in one `git cat-file --batch` invocation."""
    if not paths:
        return {}
    proc = subprocess.Popen(
        ["git", "cat-file", "--batch"],
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    assert proc.stdin is not None and proc.stdout is not None
    payload = "".join(f"HEAD:{p}\n" for p in paths).encode("utf-8")
    out: dict[str, bytes] = {}

    def _feed():
        try:
            proc.stdin.write(payload)
            proc.stdin.close()
        except OSError:
            pass

    feeder = threading.Thread(target=_feed, daemon=True)
    feeder.start()
    aborted = False
    try:
        for path in paths:
            header = proc.stdout.readline()
            if not header:
                break
            line = header.decode("utf-8", "replace").strip()
            if line.endswith(" missing"):
                continue
            parts = line.rsplit(" ", 2)
            if len(parts) != 3 or not parts[2].isdigit():
                raise RuntimeError(f"unexpected git cat-file --batch header: {line!r}")
            size = int(parts[2])
            buf = bytearray()
            remaining = size
            while remaining > 0:
                chunk = proc.stdout.read(min(65536, remaining))
                if not chunk:
                    raise RuntimeError(f"truncated git cat-file --batch stream for {path}")
                buf.extend(chunk)
                remaining -= len(chunk)
            proc.stdout.read(1)  # trailing LF
            out[path] = bytes(buf)
    except BaseException:
        aborted = True
        raise
    finally:
        if aborted:
            proc.kill()
        if not proc.stdout.closed:
            proc.stdout.close()
        if not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
        feeder.join(timeout=10)
        rc = proc.wait(timeout=30)
    if not aborted and rc != 0:
        raise RuntimeError(f"git cat-file --batch exited with {rc}")
    return out


def pixels(data):
    from PIL import Image
    with Image.open(io.BytesIO(data)) as img:
        rgba = img.convert("RGBA")
        return rgba.size, rgba.tobytes()


def _content_equal(path: str, old: bytes, new: bytes) -> bool:
    if path.lower().endswith(".png"):
        return pixels(old) == pixels(new)
    return old.replace(b"\r\n", b"\n") == new.replace(b"\r\n", b"\n")


def _find_stale_entries(entries: list[tuple[str, str]], root: str = ROOT, head_blobs: dict[str, bytes] | None = None):
    indexed_stale: list[tuple[int, str]] = []
    need_head: list[str] = []
    for idx, (status, path) in enumerate(entries):
        if status == "??":
            indexed_stale.append((idx, f"{path} (new file, not committed)"))
            continue
        full = os.path.join(root, path)
        if not os.path.exists(full):
            indexed_stale.append((idx, f"{path} (deleted)"))
            continue
        if "A" in status:
            indexed_stale.append((idx, f"{path} (new file, not in HEAD)"))
            continue
        if head_blobs is None:
            need_head.append(path)
    if head_blobs is None:
        head_blobs = _batch_git_show_head(need_head, cwd=root) if need_head else {}

    for idx, (status, path) in enumerate(entries):
        if status == "??" or "A" in status:
            continue
        full = os.path.join(root, path)
        if not os.path.exists(full):
            continue
        old = head_blobs.get(path)
        if old is None:
            indexed_stale.append((idx, f"{path} (new file, not in HEAD)"))
            continue
        with open(full, "rb") as fh:
            new = fh.read()
        if not _content_equal(path, old, new):
            indexed_stale.append((idx, path))
    indexed_stale.sort(key=lambda pair: pair[0])
    return [msg for _idx, msg in indexed_stale]


def find_stale(changed_lines, root=ROOT):
    entries = []
    for line in changed_lines:
        if not line:
            continue
        status = line[:2]
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        entries.append((status, path))
    return _find_stale_entries(entries, root=root)


def main():
    before_raw = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
    before = {path: status for status, path in parse_porcelain_z(before_raw)}
    before_bytes = {}
    for path in before:
        full = os.path.join(ROOT, path)
        if os.path.isfile(full):
            with open(full, "rb") as fh:
                before_bytes[path] = fh.read()

    for g in GENERATORS:
        subprocess.run([sys.executable, f"scripts/{g}.py"], cwd=ROOT, check=True)

    after_raw = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
    after_entries = parse_porcelain_z(after_raw)
    changed_entries = []
    for status, path in after_entries:
        if path in before:
            full = os.path.join(ROOT, path)
            if os.path.isfile(full):
                with open(full, "rb") as fh:
                    cur = fh.read()
            else:
                cur = None
            if before[path] == status and before_bytes.get(path) == cur:
                continue
        changed_entries.append((status, path))

    stale = _find_stale_entries(changed_entries, root=ROOT)
    for path in stale:
        print(f"stale: {path}")
    if stale:
        print("committed output is older than its generator: run " + ", ".join(GENERATORS) + " and commit the result")
        return 1
    print(f"{len(GENERATORS)} generators: committed output is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
