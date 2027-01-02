#!/usr/bin/env python3
"""Assemble an installable OalgoCraft instance archive without changing mods/."""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PLATFORM = json.loads((ROOT / "scripts" / "platform.json").read_text(encoding="utf-8"))
MC_VERSION = PLATFORM["minecraft"]
JAVA_VERSION = int(PLATFORM["java"])

SERVER_PROPERTIES = (
    "# OalgoCraft defaults. allow-flight must stay true: jetpacks, spells and dimension teleports\n"
    "# otherwise get players kicked with 'Flying is not enabled on this server'.\n"
    f"allow-flight=true\nmotd=OalgoCraft {MC_VERSION}\nview-distance=12\nsimulation-distance=8\n"
    "region-file-compression=lz4\nsync-chunk-writes=false\n"
    "network-compression-threshold=512\nentity-broadcast-range-percentage=75\nspawn-protection=0\n"
    "# The first chunk generation after a start or /reload blocks the server thread for 30-50 s while Biolith resolves\n"
    "# the biome feature-order cycles between the worldgen mods; the vanilla 60 s watchdog crashed the test server once.\n"
    "max-tick-time=180000\n"
    "# Keep the server ticking when empty: pausing skips Valkyrien Skies' POST_TICK_* stages and crashes on the next tick.\n"
    "pause-when-empty-seconds=0\n"
    "# Easy raids stop at wave 3 and never bring an Evoker, the Age 2 boss (Evokers come from wave 5, Normal or Hard).\n"
    "difficulty=normal\n"
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from jvm_flags import (  # noqa: E402
    DEFAULT_SERVER_PROFILE,
    DEFAULT_SERVER_XMS,
    DEFAULT_SERVER_XMX,
    server_args,
)

SERVER_JVM_ARGS = (
    "# OalgoCraft: 600-mod NeoForge 26.4 dedicated server. -Xmx 8G is the minimum (12G recommended with multiple players).\n"
    "# JDK 25 Generational ZGC (-XX:+UseZGC, -Xms8G -Xmx12G, -XX:ZAllocationSpikeTolerance=5, -XX:+AlwaysPreTouch,\n"
    "# CompactObjectHeaders, StringDeduplication, 768m CodeCache & MetaspaceSize, Netty arena caps + noNative, AOTMode=off)\n"
    "# eliminates 370+ ms G1 Remark pauses and JNI pinned-region evacuation failures. See documentation/PERFORMANCE.md.\n"
    "# -Dneoforge.readTimeout=300: joining clients can spend minutes building JEI; it avoids spurious kicks.\n"
    + "\n".join(server_args(DEFAULT_SERVER_PROFILE, DEFAULT_SERVER_XMS, DEFAULT_SERVER_XMX, major=JAVA_VERSION)) + "\n"
)
RUNTIME_DIRS = ("config", "defaultconfigs", "kubejs", "scripts", "documentation")
CUSTOM_JARS = (
    ROOT / "modsrc" / "oalgocraft-core" / "build" / "libs" / "oalgocraft-core-1.0.0.jar",
    ROOT / "modsrc" / "oalgocraft-client" / "build" / "libs" / "oalgocraft-client-1.0.0.jar",
)
STORED_EXTS = frozenset({".jar", ".zip", ".png", ".ogg", ".gz", ".xz"})
SKIP_FILES = frozenset({".DS_Store", "Thumbs.db"})
SKIP_SUFFIXES = frozenset({".pyc", ".pyo", ".tmp", ".bak"})


def add_file(archive: zipfile.ZipFile, source: Path, name: str) -> None:
    compression = zipfile.ZIP_STORED if source.suffix.lower() in STORED_EXTS else zipfile.ZIP_DEFLATED
    archive.write(source, name, compress_type=compression)


# Runtime state that test instances write into the shared config/ folder: never part of a release.
RUNTIME_STATE = ("config/jei/world/", "config/ars_nouveau/search_index/", "config/voicechat/username-cache.json",
                 "config/voicechat/player-volumes.properties", "config/voicechat/category-volumes.properties",
                 "config/spark/tmp/", "config/spark/tmp-client/", "config/sodium-fingerprint.json",
                 "config/armoroftheages_patrons_cache.json", "config/voicespells/stats.dat",
                 "config/kaira_vk_pipeline_cache.kfnx4", "config/kaira_vk", "config/kairavk",
                 "config/kaira-vk", "config/kaira-fractal-vulkan")

# Retired mods that must never be packaged into client/server releases or installed by the server loader.
DEPRECATED_MOD_TOKENS = (
    "kaira-fractal-vulkan",
    "kaira_fractal_vulkan",
    "kairavk",
    "kaira-vk",
    "kaira_vk",
    "fractal-vulkan",
    "fractal_vulkan",
)


def is_deprecated_mod_jar(filename: str) -> bool:
    name = Path(filename).name.lower()
    return any(tok in name for tok in DEPRECATED_MOD_TOKENS)

# Known client-only JAR filename prefixes (matched case-insensitively).
# Kept in sync with the 18 R2 client-only JARs excluded from dedicated servers plus CrashAssistant
# (marked server_side="unsupported" in both scripts/modlist.lock.json and port/modlist.26.4.lock.json),
# local-only client mods, and individual unmerged Modrinth JAR prefixes.
CLIENT_ONLY_PREFIXES = (
    "oalgocraft-client",
    "oalgoneuraltex",
    "iris-neoforge",
    "sodium-suite",
    "sodium-neoforge",
    "sodium-extra",
    "reeses-sodium-options",
    "reeses_sodium_options",
    "moreculling",
    "tr7zw-suite",
    "entityculling",
    "notenoughanimations",
    "skinlayers3d",
    "etf-emf-suite",
    "entity_texture_features",
    "entity_model_features",
    "fancymenu-suite",
    "fancymenu",
    "ambientsounds-suite",
    "ambientsounds_",
    "clientqol-suite",
    "beb-",
    "createjeicompat",
    "inventoryprofilesnext",
    "libipn",
    "crashassistant",
    "gnetum",
    "ixeris",
    "rsls",
    "rrls",
    "sodium_leaf_culling",
    "sodium_options_api",
    "kaira-fractal-vulkan",
    "better-camera",
)


def is_client_only_jar(filename: str) -> bool:
    return Path(filename).name.lower().startswith(CLIENT_ONLY_PREFIXES)


def is_server_jar(filename: str, locked: dict[str, dict] | None = None) -> bool:
    if is_deprecated_mod_jar(filename) or is_client_only_jar(filename):
        return False
    m = (locked or {}).get(Path(filename).name)
    return m is None or m.get("server_side") != "unsupported"


def add_tree(archive: zipfile.ZipFile, source_dir: Path, archive_dir: str) -> int:
    count = 0
    if not source_dir.is_dir():
        return count
    base = archive_dir.rstrip("/")
    archive.writestr(base + "/", "")
    for source in sorted(source_dir.rglob("*")):
        if source.is_symlink() or not source.is_file():
            continue
        relative = source.relative_to(source_dir).as_posix()
        if f"{base}/{relative}".startswith(RUNTIME_STATE):
            continue
        if "__pycache__" in source.parts or source.name in SKIP_FILES or source.suffix.lower() in SKIP_SUFFIXES:
            continue
        add_file(archive, source, f"{base}/{relative}")
        count += 1
    return count


def _stream_sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _files_equal(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and a.stat().st_size == b.stat().st_size and filecmp.cmp(a, b, shallow=False)


def _write_pack_contents(
    archive: zipfile.ZipFile,
    root: Path,
    *,
    include_shaders: bool,
    include_quests: bool = False,
) -> int:
    count = 0
    dirs = (*RUNTIME_DIRS, "quests") if include_quests else RUNTIME_DIRS
    for dirname in dirs:
        count += add_tree(archive, root / dirname, dirname)
    count += add_tree(archive, root / "resourcepacks", "resourcepacks")
    if include_shaders and (root / "shaders").is_dir():
        archive.writestr("shaderpacks/", "")
        archive.writestr("shaderpacks/OalgoCraft-Bliss-Vulkan/", "")
        count += add_tree(archive, root / "shaders", "shaderpacks/OalgoCraft-Bliss-Vulkan/shaders")
    readme = root / "README.md"
    if readme.is_file():
        add_file(archive, readme, "README.md")
        count += 1
    return count


def build_modpack_zip(outdir: Path, root: Path = ROOT, *, include_quests: bool = False) -> tuple[Path, int, str]:
    """Build a fresh, zero-jar modpack.zip + SHA256.txt from the current repository tree (no stale overlay files)."""
    outdir.mkdir(parents=True, exist_ok=True)
    output = outdir / "modpack.zip"
    tmp = outdir / "modpack.zip.tmp"
    sha_path = outdir / "SHA256.txt"
    sha_tmp = outdir / "SHA256.txt.tmp"
    count = 0
    try:
        with zipfile.ZipFile(tmp, "w", allowZip64=True) as archive:
            count = _write_pack_contents(archive, root, include_shaders=True, include_quests=include_quests)
        tmp.replace(output)
    finally:
        tmp.unlink(missing_ok=True)
    digest = _stream_sha256(output)
    try:
        sha_tmp.write_text(f"{digest}  modpack.zip\n", encoding="utf-8", newline="\n")
        sha_tmp.replace(sha_path)
    finally:
        sha_tmp.unlink(missing_ok=True)
    return output, count, digest


def main() -> int:
    """Builds the client instance archive and the dedicated-server archive (or --modpack for GitHub Releases)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, default=ROOT / "_build" / "release")
    parser.add_argument("--modpack", action="store_true",
                        help="Build a clean modpack.zip (no mod JARs) and SHA256.txt for GitHub Releases")
    parser.add_argument("--include-quests-source", action="store_true",
                        help="Include quests/ source JSONs (excluded by default; FTB Quests reads config/ftbquests/quests/)")
    parser.add_argument("--sync-mods", action="store_true",
                        help="Also copy freshly built custom jars into mods/ (off by default to keep mods/ untouched)")
    args = parser.parse_args()
    outdir = (args.outdir if args.outdir.is_absolute() else ROOT / args.outdir).resolve()
    mods_dir = (ROOT / "mods").resolve()
    if outdir == mods_dir or mods_dir in outdir.parents:
        parser.error("archive output must not be inside mods/")
    if args.modpack:
        output, count, digest = build_modpack_zip(outdir, ROOT, include_quests=args.include_quests_source)
        print(f"Created {output} ({output.stat().st_size:,} bytes): {count} files, sha256={digest}")
        return 0
    # Never mutate mods/ unless --sync-mods is explicitly requested; override matching jar paths in-memory instead.
    custom_overrides: dict[str, Path] = {}
    for jar in CUSTOM_JARS:
        if not jar.is_file():
            parser.error(f"build the custom mods first; missing {jar.relative_to(ROOT)}")
        custom_overrides[jar.name] = jar
        if args.sync_mods:
            installed = mods_dir / jar.name
            if not _files_equal(installed, jar):
                tmp_jar = installed.with_suffix(".jar.tmp")
                try:
                    tmp_jar.write_bytes(jar.read_bytes())
                    tmp_jar.replace(installed)
                finally:
                    tmp_jar.unlink(missing_ok=True)
    lock = json.loads((ROOT / "scripts" / "modlist.lock.json").read_text(encoding="utf-8"))
    locked = {m["filename"]: m for m in lock["mods"]}
    jar_map = {p.name: p for p in mods_dir.glob("*.jar") if not is_deprecated_mod_jar(p.name)}
    jar_map.update(custom_overrides)
    mod_jars = [jar_map[name] for name in sorted(jar_map)]
    missing = [name for name in locked if name not in jar_map]
    if missing:
        parser.error("mods/ is missing locked jars (run fetch_mods.py download): " + ", ".join(missing[:10]))

    def server_side(jar: Path) -> bool:
        return is_server_jar(jar.name, locked)

    outdir.mkdir(parents=True, exist_ok=True)
    for kind, jars in (("client", mod_jars), ("server", [j for j in mod_jars if server_side(j)])):
        output = outdir / f"OalgoCraft-{MC_VERSION}-{kind}.zip"
        tmp = output.with_suffix(".zip.tmp")
        count = 0
        try:
            with zipfile.ZipFile(tmp, "w", allowZip64=True) as archive:
                for source in jars:
                    add_file(archive, source, f"mods/{source.name}")
                    count += 1
                count += _write_pack_contents(
                    archive,
                    ROOT,
                    include_shaders=(kind == "client"),
                    include_quests=args.include_quests_source,
                )
                if kind == "server":
                    # Defaults for a fresh dedicated server; an existing server.properties is never overwritten by unzipping into a new folder.
                    archive.writestr("server.properties", SERVER_PROPERTIES)
                    archive.writestr("user_jvm_args.txt", SERVER_JVM_ARGS)
                    count += 2
            tmp.replace(output)
        finally:
            tmp.unlink(missing_ok=True)
        print(f"Created {output} ({output.stat().st_size:,} bytes): {len(jars)} mod jars, {count} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
