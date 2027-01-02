#!/usr/bin/env python3
"""OalgoCraft dedicated server loader: installs or updates a server from this repository, then starts it.

  python scripts/server_loader.py                       # install/update into _dedicated/ and start
  python scripts/server_loader.py --dir D:/mc/oalgo --xmx 10 --accept-eula
  python scripts/server_loader.py --update              # git pull this clone first, then install and start
  python scripts/server_loader.py --no-start            # install/update only
  python scripts/server_loader.py --start-only          # skip the install checks and just start

What it does, in order (every step is skipped when already up to date):
  1. checks the Java of scripts/platform.json, 25+ (and with --update runs `git pull --ff-only` on this clone);
  2. installs the NeoForge server version named in scripts/platform.json;
  3. puts the server-side mods of the lock into <dir>/mods (sha-verified; reuses _build/cache and mods/,
     downloads the rest from Modrinth / maven.ftb.dev) plus oalgocraft-core, built from modsrc/ when needed;
     jars it installed earlier that left the lock are removed, jars you added yourself are left alone;
     skipped while the lock's Minecraft version differs from platform.json (the mods are not ported yet);
  4. copies config/, defaultconfigs/ and kubejs/: new files and files the pack changed (the server's old copy is
     backed up first); files the pack didn't change keep your edits and what mods wrote into them;
  5. writes server.properties (only if missing) and user_jvm_args.txt (only if missing, or with --xms/--xmx);
  6. asks you to accept the Minecraft EULA once, then starts the server (with --restart it restarts after a crash).
The world, server.properties, ops/whitelist/bans and your own files are never touched.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from jvm_flags import (  # noqa: E402
    COMPACT_HEADERS,
    DEFAULT_SERVER_PROFILE,
    DEFAULT_SERVER_XMS,
    DEFAULT_SERVER_XMX,
    compute_zgc_xms_gb,
    decode_output,
    jdk_tool,
    server_args,
    version_args,
)
from package import (  # noqa: E402
    CLIENT_ONLY_PREFIXES,
    DEPRECATED_MOD_TOKENS,
    RUNTIME_STATE,
    SERVER_PROPERTIES,
    is_client_only_jar,
    is_deprecated_mod_jar,
)

LOCK = ROOT / "scripts" / "modlist.lock.json"
PLATFORM = ROOT / "scripts" / "platform.json"   # the Minecraft/NeoForge/Java to install
CACHE = ROOT / "_build" / "cache"
PACK_MODS = ROOT / "mods"
CORE_SRC = ROOT / "modsrc" / "oalgocraft-core"
CORE_JAR = CORE_SRC / "build" / "libs" / "oalgocraft-core-1.0.0.jar"
PACK_DIRS = ("config", "defaultconfigs", "kubejs")
STATE_FILE = ".oalgocraft-loader.json"
JVM_HEADER = "# Managed by the OalgoCraft server loader (scripts/server_loader.py). Change the heap with --xms/--xmx."
UA = {"User-Agent": "oalgocraft-server-loader/1.0"}
EULA_URL = "https://aka.ms/MinecraftEULA"
IS_WINDOWS = os.name == "nt"

# Dual-declared suites whose mixins/features are client-facing with zero reverse mod dependencies.
# Not hard-excluded to avoid breaking custom configs, but surfaced as hygiene advisories if present.
CLIENT_ADVISORY_PREFIXES = (
    "iceberg-suite",
    "skyaesthetics-suite",
)


def log(msg: str) -> None:
    print(f"[loader] {msg}", flush=True)


def fail(msg: str) -> NoReturn:
    print(f"[loader] ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(1)


# ---------------------------------------------------------------- java / git

def default_java() -> str:
    """Resolve default java binary from JAVA_HOME when set and executable, else 'java'."""
    return jdk_tool("java") or "java"


def java_info(java: str) -> tuple[int, str]:
    """Returns (major version, java.home) of the given java executable."""
    try:
        raw = subprocess.run(
            [java, "-XshowSettings:properties", "-version"],
            capture_output=True, timeout=60,
        ).stderr
        out = decode_output(raw)
    except FileNotFoundError:
        fail(f"Java not found ('{java}'). Install Java 25 (e.g. Microsoft OpenJDK 25) or pass --java <path>.")
    spec = re.search(r"java\.specification\.version = (\S+)", out)
    home = re.search(r"java\.home = (.+)", out)
    if not spec:
        fail(f"could not read the version of '{java}':\n{out[:500]}")
    major = int(spec.group(1).split(".")[-1] if spec.group(1).startswith("1.") else spec.group(1).split(".")[0])
    return major, home.group(1).strip() if home else ""


def git_pull() -> None:
    if not (ROOT / ".git").exists():
        log("--update: this folder is not a git clone, skipping git pull")
        return
    log("updating the pack: git pull --ff-only")
    if subprocess.run(["git", "-C", str(ROOT), "pull", "--ff-only"]).returncode != 0:
        fail("git pull failed (local changes or diverged branch?). Fix it by hand, or run without --update.")


# ---------------------------------------------------------------- hashing / state

def file_hash(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def entry_hash(entry: dict) -> tuple[str, str]:
    return ("sha512", entry["sha512"]) if "sha512" in entry else ("sha1", entry["sha1"])


def jar_ok(path: Path, entry: dict) -> bool:
    if not path.is_file():
        return False
    algo, digest = entry_hash(entry)
    return file_hash(path, algo) == digest


def load_state(target: Path) -> dict:
    p = target / STATE_FILE
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            log(f"{STATE_FILE} is unreadable, starting a fresh one")
    return {"mods": {}, "files": {}}


def _write_text_atomic(dst: Path, text: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        _clear_readonly(dst)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def _is_within(child: Path, parent: Path) -> bool:
    try:
        c = child.resolve()
        p = parent.resolve()
        return c != p and p in c.parents
    except OSError:
        return False


def validate_safe_filename(filename: str) -> str:
    """Rejects path traversal, separators, empty names, or non-.jar entries in lock/state files."""
    if not filename or "/" in filename or "\\" in filename or ".." in Path(filename).parts:
        raise ValueError(f"unsafe jar filename: {filename!r}")
    if Path(filename).name != filename or not filename.lower().endswith(".jar"):
        raise ValueError(f"invalid jar filename: {filename!r}")
    return filename


def _validate_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise RuntimeError(f"refusing unsupported download URL: {url!r}")
    return url


def is_client_advisory_jar(filename: str) -> bool:
    name = Path(filename).name.lower()
    return name.startswith(CLIENT_ADVISORY_PREFIXES)


def is_server_mod(entry: dict) -> bool:
    """Returns True if a lock entry should be installed on a dedicated server."""
    if entry.get("server_side") == "unsupported":
        return False
    if str(entry.get("side", "")).lower() == "client":
        return False
    if str(entry.get("environment", "")).lower() == "client":
        return False
    filename = entry.get("filename", "")
    if not filename or is_deprecated_mod_jar(filename) or is_client_only_jar(filename):
        return False
    return True


_DEPRECATED_MOD_SUFFIXES = (".jar", ".jar.disabled", ".jar.part", ".jar.bak")
_DEPRECATED_CONFIG_PREFIXES = (
    "kaira_vk",
    "kairavk",
    "kaira-vk",
    "kaira-fractal-vulkan",
    "kaira_fractal_vulkan",
    "fractal-vulkan",
    "fractal_vulkan",
    "kvault.kfnx4",
)
_DEPRECATED_CONFIG_DIRS = frozenset({
    "kairavk",
    "kaira_vk",
    "kaira-vk",
    "kaira-fractal-vulkan",
    "kaira_fractal_vulkan",
})


def purge_deprecated_files(target: Path, state: dict | None = None) -> tuple[int, int]:
    """Removes retired mod jars (even untracked/disabled) and their runtime config/cache files."""
    removed_mods = 0
    removed_files = 0
    installed = state.get("mods") if isinstance(state, dict) and isinstance(state.get("mods"), dict) else None

    mods_dir = target / "mods"
    if mods_dir.is_dir() and not mods_dir.is_symlink():
        for entry in sorted(mods_dir.iterdir()):
            if entry.is_symlink() or not entry.is_file():
                continue
            low = entry.name.lower()
            if not low.endswith(_DEPRECATED_MOD_SUFFIXES):
                continue
            if not is_deprecated_mod_jar(entry.name):
                continue
            if _safe_unlink(entry):
                removed_mods += 1
                if installed is not None:
                    installed.pop(entry.name, None)
                log(f"mods: purged retired mod artifact {entry.name}")

    config_dir = target / "config"
    if config_dir.is_dir() and not config_dir.is_symlink():
        for entry in sorted(config_dir.iterdir()):
            if entry.is_symlink():
                continue
            low = entry.name.lower()
            if entry.is_file() and low.startswith(_DEPRECATED_CONFIG_PREFIXES):
                if _safe_unlink(entry):
                    removed_files += 1
                    log(f"config: purged retired mod cache {entry.name}")
            elif entry.is_dir() and low in _DEPRECATED_CONFIG_DIRS:
                try:
                    shutil.rmtree(entry)
                    removed_files += 1
                    log(f"config: purged retired mod folder {entry.name}")
                except OSError:
                    pass

    crash_dir = target / "local" / "crash_assistant"
    if crash_dir.is_dir() and not crash_dir.is_symlink():
        for cache_dir in sorted(crash_dir.glob("mod_data_cache*")):
            if cache_dir.is_symlink() or not cache_dir.is_dir():
                continue
            for entry in sorted(cache_dir.iterdir()):
                if entry.is_symlink() or not entry.is_file():
                    continue
                if any(tok in entry.name.lower() for tok in DEPRECATED_MOD_TOKENS):
                    if _safe_unlink(entry):
                        removed_files += 1

    return removed_mods, removed_files


def save_state(target: Path, state: dict) -> None:
    _write_text_atomic(target / STATE_FILE, json.dumps(state, indent=1, sort_keys=True))


def link_or_copy(src: Path, dst: Path) -> None:
    """Hard link when possible (no second copy on disk; jars are never written to), atomic copy otherwise."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        _clear_readonly(dst)
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        _copy_atomic(src, dst)


# ---------------------------------------------------------------- downloads

def _clear_readonly(path: Path) -> None:
    try:
        if path.exists() and not path.is_symlink():
            mode = path.stat().st_mode
            if not (mode & stat.S_IWRITE):
                os.chmod(path, mode | stat.S_IWRITE)
    except OSError:
        pass


def _safe_unlink(path: Path) -> bool:
    try:
        if not path.exists() and not path.is_symlink():
            return True
        _clear_readonly(path)
        path.unlink()
        return True
    except OSError:
        return not path.exists()


def _copy_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        shutil.copy2(src, tmp)
        _clear_readonly(dst)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def _prune_empty_dirs(start_dir: Path, stop_root: Path) -> None:
    cur = start_dir
    stop = stop_root.resolve()
    while cur.resolve() != stop and stop in cur.resolve().parents:
        if cur.name in PACK_DIRS:
            break
        try:
            if any(cur.iterdir()):
                break
            cur.rmdir()
            cur = cur.parent
        except OSError:
            break


def fetch_jar(entry: dict) -> Path:
    """Returns a sha-verified copy of a locked jar in _build/cache, from mods/ or the network if needed."""
    filename = validate_safe_filename(entry["filename"])
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / filename
    if jar_ok(cached, entry):
        return cached
    local = PACK_MODS / filename
    if jar_ok(local, entry):
        link_or_copy(local, cached)
        return cached
    if entry.get("manual"):  # not on a CDN we can download from (e.g. a CurseForge-only jar): it must be placed by hand
        algo, digest = entry_hash(entry)
        raise RuntimeError(f"{filename} is a manual jar: download it from {entry['url']} and put it in "
                           f"{PACK_MODS} ({algo} {digest[:16]}...)")
    url = _validate_url(entry["url"])
    part = cached.with_name(f"{cached.name}.{os.getpid()}.{threading.get_ident()}.part")
    err = "unknown error"
    try:
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=300) as r, open(part, "wb") as w:
                    shutil.copyfileobj(r, w)
                if jar_ok(part, entry):
                    os.replace(part, cached)
                    return cached
                err = "hash mismatch"
            except Exception as e:  # network errors: retry
                err = str(e)
            time.sleep(2 * (attempt + 1))
    finally:
        part.unlink(missing_ok=True)
    raise RuntimeError(f"{filename}: download failed ({err}) from {url}")


def download(url: str, dst: Path) -> None:
    url = _validate_url(url)
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(f"{dst.name}.{os.getpid()}.{threading.get_ident()}.part")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r, open(part, "wb") as w:
            shutil.copyfileobj(r, w)
        _clear_readonly(dst)
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)


# ---------------------------------------------------------------- install steps

def neoforge_args_file(target: Path, version: str) -> Path:
    return target / "libraries" / "net" / "neoforged" / "neoforge" / version / ("win_args.txt" if IS_WINDOWS else "unix_args.txt")


def install_neoforge(target: Path, version: str, java: str) -> None:
    if neoforge_args_file(target, version).is_file():
        log(f"NeoForge {version}: already installed")
        return
    installer = CACHE / f"neoforge-{version}-installer.jar"
    if not installer.is_file():
        url = f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{version}/neoforge-{version}-installer.jar"
        log(f"NeoForge {version}: downloading the installer")
        download(url, installer)
    log(f"NeoForge {version}: installing the server (downloads Minecraft and its libraries, about a minute)")
    res = subprocess.run([java, "-jar", str(installer), "--installServer", str(target)], cwd=target,
                         capture_output=True)
    stdout = decode_output(res.stdout)
    stderr = decode_output(res.stderr)
    if res.returncode != 0 or not neoforge_args_file(target, version).is_file():
        print(stdout[-3000:], stderr[-3000:], sep="\n")
        fail("the NeoForge installer failed (output above)")
    for leftover in target.glob("*installer.jar.log"):
        leftover.unlink(missing_ok=True)


def core_is_stale() -> bool:
    if not CORE_JAR.is_file():
        return True
    built = CORE_JAR.stat().st_mtime
    sources = [p for p in (CORE_SRC / "src").rglob("*") if p.is_file()]
    sources += [CORE_SRC / n for n in ("build.gradle", "gradle.properties", "settings.gradle")]
    return any(p.stat().st_mtime > built for p in sources if p.exists())


def build_core(lock: dict, java_home: str, force: bool, java_required: int = 25) -> Path:
    if not force and not core_is_stale():
        log("oalgocraft-core: build is up to date")
        return CORE_JAR
    # The build compiles against a few pack jars it reads from mods/ (packJar(...) in build.gradle).
    prefixes = re.findall(r"packJar\('([^']+)'\)", (CORE_SRC / "build.gradle").read_text(encoding="utf-8"))
    PACK_MODS.mkdir(exist_ok=True)
    for prefix in prefixes:
        entry = next((m for m in lock["mods"] if m["filename"].startswith(prefix)), None)
        if entry is None:
            fail(f"oalgocraft-core needs a '{prefix}*' jar that is not in the lock")
        if not (PACK_MODS / entry["filename"]).is_file():
            link_or_copy(fetch_jar(entry), PACK_MODS / entry["filename"])
    log("oalgocraft-core: building with Gradle (first build downloads Gradle and NeoForge dev files, a few minutes)")
    gradlew = CORE_SRC / ("gradlew.bat" if IS_WINDOWS else "gradlew")
    env = dict(os.environ, JAVA_HOME=java_home) if java_home else dict(os.environ)
    # -Dorg.gradle.java.home beats a JDK pinned in ~/.gradle/gradle.properties (see modsrc/oalgocraft-core/gw.cmd).
    cmd = [str(gradlew)] + ([f"-Dorg.gradle.java.home={java_home}"] if java_home else []) + ["jar", "--console=plain"]
    if not IS_WINDOWS:
        cmd = ["sh"] + cmd
    if subprocess.run(cmd, cwd=CORE_SRC, env=env).returncode != 0 or not CORE_JAR.is_file():
        fail(f"building oalgocraft-core failed (Gradle output above). It needs a full JDK {java_required}, not a JRE.")
    return CORE_JAR


def sync_mods(target: Path, lock: dict, core_jar: Path, state: dict, workers: int) -> None:
    core_name = validate_safe_filename(core_jar.name)
    if is_client_only_jar(core_name):
        fail(f"refusing to install client-only core jar on dedicated server: {core_name}")
    mods_dir = target / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    wanted: dict[str, dict] = {}
    excluded_client = 0
    for m in lock["mods"]:
        fname = validate_safe_filename(m["filename"])
        if not is_server_mod(m):
            excluded_client += 1
            continue
        prev = wanted.get(fname)
        if prev is not None and entry_hash(prev) != entry_hash(m):
            fail(f"conflicting duplicate lock entry for {fname}")
        wanted[fname] = m
    if excluded_client:
        log(f"mods: excluded {excluded_client} client-only jar(s) from dedicated server")
    installed: dict = state.setdefault("mods", {})

    # Jars this loader installed that are no longer in the lock or are now excluded as client-only.
    for name in list(installed):
        if name not in wanted and name != core_name:
            try:
                safe_name = validate_safe_filename(name)
            except ValueError:
                log(f"mods: WARNING ignoring unsafe state entry {name!r}")
                del installed[name]
                continue
            jar_path = mods_dir / safe_name
            if not _is_within(jar_path, mods_dir):
                log(f"mods: WARNING refusing to remove path outside mods/: {name!r}")
                del installed[name]
                continue
            if _safe_unlink(jar_path):
                del installed[name]
                log(f"mods: removed {safe_name} (no longer in server pack)")
            else:
                log(f"mods: WARNING could not remove stale {safe_name} (in use?); will retry next sync")

    purge_deprecated_files(target, state)

    def current(name: str) -> bool:
        p = mods_dir / name
        rec = installed.get(name)
        if not p.is_file() or not rec:
            return False
        st = p.stat()
        return rec.get("size") == st.st_size and rec.get("mtime") == int(st.st_mtime)

    todo = [m for name, m in wanted.items() if not current(name) and not jar_ok(mods_dir / name, m)]
    todo_names = {m["filename"] for m in todo}
    for name in wanted:   # jars already right but not yet recorded (e.g. first run over a manual install)
        if name not in todo_names and not current(name):
            st = (mods_dir / name).stat()
            installed[name] = {"size": st.st_size, "mtime": int(st.st_mtime)}
    if todo:
        log(f"mods: {len(todo)} of {len(wanted)} jars to fetch")
        errors = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(fetch_jar, m): m for m in todo}
            for i, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                m = futures[fut]
                try:
                    link_or_copy(fut.result(), mods_dir / m["filename"])
                    st = (mods_dir / m["filename"]).stat()
                    installed[m["filename"]] = {"size": st.st_size, "mtime": int(st.st_mtime)}
                    if i % 25 == 0 or i == len(todo):
                        log(f"mods: {i}/{len(todo)}")
                except RuntimeError as e:
                    errors.append(str(e))
        if errors:
            fail("some mods could not be downloaded:\n  " + "\n  ".join(errors))
    core_dst = mods_dir / core_name
    if not core_dst.is_file() or file_hash(core_dst, "sha1") != file_hash(core_jar, "sha1"):
        _copy_atomic(core_jar, core_dst)
        log("mods: installed oalgocraft-core")
    st = core_dst.stat()
    installed[core_name] = {"size": st.st_size, "mtime": int(st.st_mtime)}
    extra = sorted(f.name for f in mods_dir.glob("*.jar") if f.name not in installed)
    if extra:
        log(f"mods: leaving {len(extra)} jar(s) you added yourself: {', '.join(extra[:8])}{' ...' if len(extra) > 8 else ''}")
    client_only = [n for n in extra if is_client_only_jar(n)]
    if client_only:
        log(f"mods: WARNING client-only jar(s) present on dedicated server and should be removed: {', '.join(client_only)}")
    advisory = [n for n in extra if is_client_advisory_jar(n)]
    if advisory:
        log(f"mods: NOTE client-facing suite(s) with no server dependents present (safe to omit on server): {', '.join(advisory)}")
    log(f"mods: {len(wanted) + 1} pack jars in place")


def sync_pack_files(target: Path, state: dict) -> None:
    """Copies the pack's config/defaultconfigs/kubejs. A file is (re)written only when it is missing on the server or
    the pack changed it since the last install; otherwise the server's copy stays as it is. That keeps your edits and
    the files mods rewrite themselves (FTB Quests saves its chapters, many mods reformat their configs), and still
    delivers every file the pack updates. A server copy that differed from a file being updated is saved first under
    .oalgocraft-loader-backup/<date>/. state["files"] records the pack's hash of each file at the last install."""
    files: dict = state.setdefault("files", {})
    backup_root = target / ".oalgocraft-loader-backup" / time.strftime("%Y%m%d-%H%M%S")
    copied = backed_up = removed = 0
    current_pack_rels: set[str] = set()
    for dirname in PACK_DIRS:
        src_dir = ROOT / dirname
        if not src_dir.is_dir():
            continue
        for src in src_dir.rglob("*"):
            if not src.is_file() or src.is_symlink() or "__pycache__" in src.parts or src.suffix == ".pyc":
                continue
            rel = src.relative_to(ROOT).as_posix()
            if rel.startswith(RUNTIME_STATE):
                continue
            current_pack_rels.add(rel)
            dst = target / rel
            pack_digest = file_hash(src, "sha1")
            if dst.is_file():
                if files.get(rel) == pack_digest:   # the pack hasn't changed this file since the last install
                    continue
                if file_hash(dst, "sha1") == pack_digest:
                    files[rel] = pack_digest
                    continue
                saved = backup_root / rel   # the pack changed it and the server's copy differs: keep a copy
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, saved)
                backed_up += 1
            _copy_atomic(src, dst)
            files[rel] = pack_digest
            copied += 1

    # Remove pack files this loader previously installed that are no longer in the pack (backing up modified copies).
    for old_rel in sorted(set(files) - current_pack_rels):
        if Path(old_rel).is_absolute() or ".." in Path(old_rel).parts:
            log(f"pack files: WARNING ignoring unsafe state entry {old_rel!r}")
            del files[old_rel]
            continue
        dst = target / old_rel
        if not _is_within(dst, target):
            log(f"pack files: WARNING refusing to remove path outside server dir: {old_rel!r}")
            del files[old_rel]
            continue
        if dst.is_file():
            if file_hash(dst, "sha1") != files.get(old_rel):
                saved = backup_root / old_rel
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, saved)
                backed_up += 1
            if _safe_unlink(dst):
                _prune_empty_dirs(dst.parent, target)
                del files[old_rel]
                removed += 1
            else:
                log(f"pack files: WARNING could not remove obsolete {old_rel}; will retry next sync")
        else:
            del files[old_rel]

    purge_deprecated_files(target, state)
    log(f"pack files: {copied} copied/updated, {removed} obsolete removed")
    if backed_up:
        log(f"pack files: the server's previous copy of {backed_up} changed/removed file(s) is in {backup_root}")


def is_managed(target: Path) -> bool:
    jvm = target / "user_jvm_args.txt"
    return jvm.is_file() and jvm.read_text(encoding="utf-8", errors="replace").startswith(JVM_HEADER)


def _active_jvm_tokens(text: str) -> list[str]:
    clean = text.lstrip("\ufeff")
    tokens: list[str] = []
    for line in clean.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        tokens.extend(s.split())
    return tokens


def warn_compact_headers(target: Path, major: int) -> None:
    jvm = target / "user_jvm_args.txt"
    text = jvm.read_text(encoding="utf-8", errors="replace") if jvm.is_file() else ""
    tokens = _active_jvm_tokens(text)
    tok_set = set(tokens)
    has_compact = COMPACT_HEADERS in tok_set
    has_g1 = "-XX:+UseG1GC" in tok_set
    has_zgc = "-XX:+UseZGC" in tok_set
    if major < 25 and has_compact:
        log(f"user_jvm_args.txt: WARNING it has {COMPACT_HEADERS}, which Java {major} refuses: remove it or use Java 25")
    if major >= 25 and has_g1 and has_compact:
        log("user_jvm_args.txt: WARNING G1GC + UseCompactObjectHeaders triggers a Temurin 25 nKlass crash; remove UseCompactObjectHeaders or switch to ZGC")
    if major >= 24 and "-XX:+ZGenerational" in tok_set:
        log("user_jvm_args.txt: WARNING -XX:+ZGenerational is obsolete/deprecated on Java 24+ (Generational ZGC is default)")
    xmx_m = next((re.fullmatch(r"-Xmx(\d+)([gGmM])", t) for t in tokens if re.fullmatch(r"-Xmx(\d+)([gGmM])", t)), None)
    xmx_gb = (int(xmx_m.group(1)) if xmx_m.group(2).upper() == "G" else int(xmx_m.group(1)) / 1024.0) if xmx_m else None
    if has_g1 and xmx_gb is not None and xmx_gb > 30:
        log(f"user_jvm_args.txt: WARNING -Xmx{xmx_m.group(1)}{xmx_m.group(2)} with G1 exceeds the ~30G CompressedOops cliff")
    if has_zgc and xmx_gb is not None and xmx_gb <= 12 and any(t.startswith("-XX:SoftMaxHeapSize=") for t in tokens):
        log("user_jvm_args.txt: WARNING -XX:SoftMaxHeapSize on <=12G ZGC can trigger Minor:High Usage allocation stall waves")
    for t in tokens:
        if t.startswith("-XX:CICompilerCount="):
            try:
                if int(t.split("=", 1)[1]) < 2:
                    log("user_jvm_args.txt: WARNING -XX:CICompilerCount < 2 hurts JVM warmup/throughput")
            except ValueError:
                pass
        elif has_g1 and t.startswith("-XX:G1PeriodicGCInterval="):
            try:
                if int(t.split("=", 1)[1]) > 0:
                    log("user_jvm_args.txt: WARNING -XX:G1PeriodicGCInterval on server G1 can trap live heap via Remark shrinking")
            except ValueError:
                pass
        elif has_g1 and t.startswith("-XX:MaxHeapFreeRatio="):
            try:
                if int(t.split("=", 1)[1]) <= 65:
                    log(f"user_jvm_args.txt: WARNING {t} on server G1 can trap live heap and cause Remark thrash")
            except ValueError:
                pass
        elif t.startswith("-XX:ReservedCodeCacheSize="):
            m_cc = re.fullmatch(r"-XX:ReservedCodeCacheSize=(\d+)([mMgG])", t)
            if m_cc:
                cc_mb = int(m_cc.group(1)) * (1024 if m_cc.group(2).upper() == "G" else 1)
                if cc_mb < 768:
                    log(f"user_jvm_args.txt: WARNING {t} is below 768m and can trigger CodeCache GC threshold pauses")
    if tokens and not any(t.startswith("-XX:NonNMethodCodeHeapSize=") for t in tokens):
        log("user_jvm_args.txt: NOTE missing -XX:NonNMethodCodeHeapSize=16m (default ~5.8M can fill up on 600-mod packs)")

    props = target / "server.properties"
    if props.is_file():
        ptxt = props.read_text(encoding="utf-8", errors="replace")
        if re.search(r"(?m)^region-file-compression\s*=\s*deflate\s*$", ptxt):
            log("server.properties: NOTE region-file-compression=deflate is legacy; consider lz4 for faster chunk IO")
        if re.search(r"(?m)^sync-chunk-writes\s*=\s*true\s*$", ptxt):
            log("server.properties: NOTE sync-chunk-writes=true can cause autosave tick stalls; consider false")


def write_server_files(
    target: Path,
    xms: int | None,
    xmx: int | None,
    major: int,
    profile: str = DEFAULT_SERVER_PROFILE,
    soft_max_gb: int | None = None,
) -> None:
    """server.properties if missing, and user_jvm_args.txt: rewritten when the heap is given, when there is none, or
    when the loader's own managed file is out of date with scripts/jvm_flags.py. A file the server owner wrote is
    never changed."""
    props = target / "server.properties"
    if not props.is_file():
        _write_text_atomic(props, SERVER_PROPERTIES)
        log("server.properties: written with the pack defaults (edit it freely, the loader won't overwrite it)")
    jvm = target / "user_jvm_args.txt"
    text = jvm.read_text(encoding="utf-8", errors="replace") if jvm.is_file() else ""
    managed = text.startswith(JVM_HEADER)
    has_heap = re.search(r"(?m)^\s*-Xmx", text.lstrip("\ufeff")) is not None
    if not managed:
        warn_compact_headers(target, major)
    old_xms = re.search(r"(?m)^-Xms(\d+)G", text)
    old_xmx = re.search(r"(?m)^-Xmx(\d+)G", text)
    new_xmx = xmx if xmx is not None else (int(old_xmx.group(1)) if managed and old_xmx else DEFAULT_SERVER_XMX)
    if xms is not None:
        new_xms = xms
    elif xmx is not None and profile == "zgc":
        new_xms = compute_zgc_xms_gb(new_xmx)
    elif managed and old_xms:
        new_xms = int(old_xms.group(1))
    else:
        new_xms = DEFAULT_SERVER_XMS
    new_xms = min(new_xms, new_xmx)
    expected = JVM_HEADER + "\n" + "\n".join(server_args(profile, new_xms, new_xmx, major, soft_max_gb=soft_max_gb)) + "\n"
    if xms is None and xmx is None and soft_max_gb is None and ((managed and text == expected) or (not managed and has_heap)):
        return
    if new_xmx < 8:
        log(f"user_jvm_args.txt: WARNING -Xmx{new_xmx}G is below the tested minimum of 8G (documentation/SERVER.md)")
    _write_text_atomic(jvm, expected)
    log(f"user_jvm_args.txt: -Xms{new_xms}G -Xmx{new_xmx}G, {profile.upper()} and readTimeout settings from scripts/jvm_flags.py"
        + (f", AOTMode=off (Java {major})" if version_args(major) else ""))


def ensure_eula(target: Path, accept: bool) -> None:
    eula = target / "eula.txt"
    if eula.is_file() and re.search(r"(?im)^eula\s*=\s*true", eula.read_text(errors="replace")):
        return
    if not accept:
        if not sys.stdin.isatty():
            fail(f"the Minecraft EULA ({EULA_URL}) is not accepted yet: run again with --accept-eula")
        answer = input(f"[loader] Do you accept the Minecraft EULA ({EULA_URL})? [y/N] ").strip().lower()
        if answer not in ("y", "yes", "s", "si", "sì"):
            fail("the server cannot start without accepting the EULA")
    _write_text_atomic(eula, f"# Accepted through the OalgoCraft server loader. See {EULA_URL}\neula=true\n")


# ---------------------------------------------------------------- run

def run_server(target: Path, version: str, java: str, restart: bool, extra: list[str]) -> int:
    args_file = neoforge_args_file(target, version)
    if not args_file.is_file():
        fail(f"NeoForge {version} is not installed in {target}: run without --start-only first")
    cmd = [java, "@user_jvm_args.txt", "@" + args_file.relative_to(target).as_posix(), "nogui", *extra]
    log(f"starting the server in {target} (first start takes 2-3 minutes; ready at 'Done (...)! For help')")
    log("type 'stop' in this console to stop it cleanly")
    while True:
        started = time.time()
        proc = subprocess.Popen(cmd, cwd=target)
        interrupted = False
        prev_term = None

        def _forward_sigterm(_signum, _frame) -> None:
            nonlocal interrupted
            interrupted = True
            log("SIGTERM: forwarding stop signal to server JVM so it saves cleanly")
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

        if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
            prev_term = signal.signal(signal.SIGTERM, _forward_sigterm)
        try:
            while True:
                try:
                    code = proc.wait()
                    break
                except KeyboardInterrupt:   # the server gets the Ctrl+C too: let it save the world and stop on its own
                    interrupted = True
                    log("Ctrl+C: waiting for the server to save and stop")
        finally:
            if prev_term is not None:
                signal.signal(signal.SIGTERM, prev_term)
        if interrupted or not restart or code == 0:
            return code
        if time.time() - started < 60:
            log(f"the server exited with code {code} within a minute of starting: not restarting (see logs/latest.log)")
            return code
        log(f"the server exited with code {code}: restarting in 10 s (Ctrl+C to cancel)")
        try:
            time.sleep(10)
        except KeyboardInterrupt:
            return code


def main() -> int:
    env_profile = (os.environ.get("OALGO_JVM_PROFILE") or "").strip().lower() or DEFAULT_SERVER_PROFILE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=ROOT / "_dedicated", help="server folder (default: _dedicated/ in this clone)")
    ap.add_argument("--java", default=default_java(), help="java executable to use (default: $JAVA_HOME/bin/java or PATH)")
    ap.add_argument("--xms", type=int, help=f"initial heap in GB (default {DEFAULT_SERVER_XMS})")
    ap.add_argument("--xmx", type=int, help=f"maximum heap in GB (default {DEFAULT_SERVER_XMX}, 8G minimum)")
    ap.add_argument("--soft-max", type=int, default=None, help="optional ZGC -XX:SoftMaxHeapSize in GB")
    ap.add_argument("--profile", default=env_profile, choices=("zgc", "g1", "g1fixed", "plain"),
                    help=f"JVM GC profile from scripts/jvm_flags.py or $OALGO_JVM_PROFILE (default {DEFAULT_SERVER_PROFILE})")
    ap.add_argument("--update", action="store_true", help="git pull --ff-only this clone before installing")
    ap.add_argument("--accept-eula", action="store_true", help=f"accept the Minecraft EULA ({EULA_URL}) without asking")
    ap.add_argument("--no-start", action="store_true", help="install/update only, don't start the server")
    ap.add_argument("--start-only", action="store_true", help="skip the install/update checks and start the server")
    ap.add_argument("--restart", action="store_true", help="restart the server automatically after a crash")
    ap.add_argument("--rebuild-core", action="store_true", help="rebuild oalgocraft-core even if the build looks current")
    ap.add_argument("--workers", type=int, default=6, help="parallel downloads (default 6)")
    ap.add_argument("server_args", nargs="*", help="extra arguments passed to the server after 'nogui'")
    a = ap.parse_args()

    if a.xms is not None and a.xms < 1:
        ap.error(f"--xms must be at least 1 GB: {a.xms}")
    if a.xmx is not None and a.xmx < 1:
        ap.error(f"--xmx must be at least 1 GB: {a.xmx}")
    target = (a.dir if a.dir.is_absolute() else Path.cwd() / a.dir).resolve()
    if target == ROOT or ROOT in target.parents and target.relative_to(ROOT).parts[0] in ("mods", *PACK_DIRS, "_server"):
        ap.error(f"--dir must not be the repository itself, its pack folders or the _server test instance: {target}")
    major, java_home = java_info(a.java)
    platform = json.loads(PLATFORM.read_text(encoding="utf-8"))
    if major < platform["java"]:
        fail(f"'{a.java}' is Java {major}; OalgoCraft (Minecraft {platform['minecraft']}) needs Java {platform['java']} or newer")
    log(f"Java {major} ({java_home})")
    if a.update:
        git_pull()
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    version = platform["neoforge"]
    mods_ported = lock["mc"] == platform["minecraft"]
    target.mkdir(parents=True, exist_ok=True)

    if not a.start_only:
        log(f"installing/updating OalgoCraft (Minecraft {platform['minecraft']}, NeoForge {version}) into {target}")
        state = load_state(target)
        try:
            install_neoforge(target, version, a.java)
            if mods_ported:
                core = build_core(lock, java_home, a.rebuild_core, int(platform["java"]))
                sync_mods(target, lock, core, state, max(1, a.workers))
            else:
                log(f"mods: SKIPPED. scripts/modlist.lock.json pins Minecraft {lock['mc']} mods, which do not load on "
                    f"Minecraft {platform['minecraft']}; the server starts without the pack's mods until they are "
                    "ported (documentation/PORT_26_4.md). mods/ is left as it is.")
            sync_pack_files(target, state)
        finally:
            state["neoforge"] = version
            state["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            save_state(target, state)
        write_server_files(target, a.xms, a.xmx, major, profile=a.profile, soft_max_gb=a.soft_max)
        log("install/update done")
    elif a.xms is not None or a.xmx is not None or a.soft_max is not None or is_managed(target):
        # start-only: a file the loader wrote follows the Java version; a file you wrote is left alone
        write_server_files(target, a.xms, a.xmx, major, profile=a.profile, soft_max_gb=a.soft_max)
    else:
        warn_compact_headers(target, major)
    if a.no_start:
        return 0
    ensure_eula(target, a.accept_eula)
    return run_server(target, version, a.java, a.restart, a.server_args)


if __name__ == "__main__":
    raise SystemExit(main())
