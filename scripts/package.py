#!/usr/bin/env python3
"""Assemble an installable OalgoCraft instance archive without changing mods/."""
from __future__ import annotations

import argparse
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
    "region-file-compression=lz4\nsync-chunk-writes=false\nspawn-protection=0\n"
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
RUNTIME_DIRS = ("config", "defaultconfigs", "kubejs", "quests", "scripts", "documentation")
CUSTOM_JARS = (
    ROOT / "modsrc" / "oalgocraft-core" / "build" / "libs" / "oalgocraft-core-1.0.0.jar",
    ROOT / "modsrc" / "oalgocraft-client" / "build" / "libs" / "oalgocraft-client-1.0.0.jar",
)


def add_file(archive: zipfile.ZipFile, source: Path, name: str) -> None:
    compression = zipfile.ZIP_STORED if source.suffix.lower() == ".jar" else zipfile.ZIP_DEFLATED
    archive.write(source, name, compress_type=compression)


# Runtime state that test instances write into the shared config/ folder: never part of a release.
RUNTIME_STATE = ("config/jei/world/", "config/ars_nouveau/search_index/", "config/voicechat/username-cache.json",
                 "config/voicechat/player-volumes.properties", "config/voicechat/category-volumes.properties",
                 "config/spark/tmp/", "config/spark/tmp-client/", "config/sodium-fingerprint.json",
                 "config/armoroftheages_patrons_cache.json", "config/voicespells/stats.dat")

# Known client-only JAR filename prefixes (matched case-insensitively).
# Kept in sync with the 12 R2 client-only JARs excluded from dedicated servers plus CrashAssistant
# (marked server_side="unsupported" in both scripts/modlist.lock.json and port/modlist.26.4.lock.json)
# and individual unmerged Modrinth JAR prefixes.
CLIENT_ONLY_PREFIXES = (
    "oalgocraft-client",
    "oalgoneuraltex",
    "_oalgomind",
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
)


def is_client_only_jar(filename: str) -> bool:
    return Path(filename).name.lower().startswith(CLIENT_ONLY_PREFIXES)


def is_server_jar(filename: str, locked: dict[str, dict] | None = None) -> bool:
    if is_client_only_jar(filename):
        return False
    m = (locked or {}).get(Path(filename).name)
    return m is None or m.get("server_side") != "unsupported"


def add_tree(archive: zipfile.ZipFile, source_dir: Path, archive_dir: str) -> int:
    count = 0
    if not source_dir.is_dir():
        return count
    archive.writestr(archive_dir.rstrip("/") + "/", "")
    for source in sorted(source_dir.rglob("*")):
        if not source.is_file() or source.is_symlink():
            continue
        relative = source.relative_to(source_dir).as_posix()
        if f"{archive_dir.rstrip('/')}/{relative}".startswith(RUNTIME_STATE):
            continue
        if "__pycache__" in source.parts or source.suffix == ".pyc":   # bytecode left by running the scripts
            continue
        add_file(archive, source, f"{archive_dir.rstrip('/')}/{relative}")
        count += 1
    return count


def build_modpack_zip(outdir: Path, root: Path = ROOT) -> tuple[Path, int, str]:
    """Build a fresh, zero-jar modpack.zip + SHA256.txt from the current repository tree (no stale overlay files)."""
    outdir.mkdir(parents=True, exist_ok=True)
    output = outdir / "modpack.zip"
    tmp = outdir / "modpack.zip.tmp"
    count = 0
    try:
        with zipfile.ZipFile(tmp, "w", allowZip64=True) as archive:
            for dirname in RUNTIME_DIRS:
                count += add_tree(archive, root / dirname, dirname)
            count += add_tree(archive, root / "resourcepacks", "resourcepacks")
            if (root / "shaders").is_dir():
                archive.writestr("shaderpacks/", "")
                archive.writestr("shaderpacks/OalgoCraft-Bliss-Vulkan/", "")
                count += add_tree(archive, root / "shaders", "shaderpacks/OalgoCraft-Bliss-Vulkan/shaders")
            readme = root / "README.md"
            if readme.is_file():
                add_file(archive, readme, "README.md")
                count += 1
        tmp.replace(output)
    finally:
        tmp.unlink(missing_ok=True)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    (outdir / "SHA256.txt").write_text(f"{digest}  modpack.zip\n", encoding="utf-8", newline="\n")
    return output, count, digest


def main() -> int:
    """Builds the client instance archive and the dedicated-server archive (or --modpack for GitHub Releases)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, default=ROOT / "_build" / "release")
    parser.add_argument("--modpack", action="store_true",
                        help="Build a clean modpack.zip (no mod JARs) and SHA256.txt for GitHub Releases")
    args = parser.parse_args()
    outdir = (args.outdir if args.outdir.is_absolute() else ROOT / args.outdir).resolve()
    mods_dir = (ROOT / "mods").resolve()
    if outdir == mods_dir or mods_dir in outdir.parents:
        parser.error("archive output must not be inside mods/")
    if args.modpack:
        output, count, digest = build_modpack_zip(outdir, ROOT)
        print(f"Created {output} ({output.stat().st_size:,} bytes): {count} files, sha256={digest}")
        return 0
    # The custom jars must be current: copy the fresh build output into mods/ first.
    for jar in CUSTOM_JARS:
        if not jar.is_file():
            parser.error(f"build the custom mods first; missing {jar.relative_to(ROOT)}")
        installed = mods_dir / jar.name
        if not installed.is_file() or installed.read_bytes() != jar.read_bytes():
            installed.write_bytes(jar.read_bytes())
    lock = json.loads((ROOT / "scripts" / "modlist.lock.json").read_text(encoding="utf-8"))
    locked = {m["filename"]: m for m in lock["mods"]}
    mod_jars = sorted(mods_dir.glob("*.jar"))
    missing = [name for name in locked if not (mods_dir / name).is_file()]
    if missing:
        parser.error("mods/ is missing locked jars (run fetch_mods.py download): " + ", ".join(missing[:10]))

    def server_side(jar: Path) -> bool:
        return is_server_jar(jar.name, locked)

    outdir.mkdir(parents=True, exist_ok=True)
    for kind, jars in (("client", mod_jars), ("server", [j for j in mod_jars if server_side(j)])):
        output = outdir / f"OalgoCraft-{MC_VERSION}-{kind}.zip"
        count = 0
        with zipfile.ZipFile(output, "w", allowZip64=True) as archive:
            for source in jars:
                add_file(archive, source, f"mods/{source.name}")
                count += 1
            for dirname in RUNTIME_DIRS:
                count += add_tree(archive, ROOT / dirname, dirname)
            count += add_tree(archive, ROOT / "resourcepacks", "resourcepacks")
            if kind == "client" and (ROOT / "shaders").is_dir():
                archive.writestr("shaderpacks/", "")
                archive.writestr("shaderpacks/OalgoCraft-Bliss-Vulkan/", "")
                count += add_tree(archive, ROOT / "shaders", "shaderpacks/OalgoCraft-Bliss-Vulkan/shaders")
            add_file(archive, ROOT / "README.md", "README.md")
            count += 1
            if kind == "server":
                # Defaults for a fresh dedicated server; an existing server.properties is never overwritten by unzipping into a new folder.
                archive.writestr("server.properties", SERVER_PROPERTIES)
                archive.writestr("user_jvm_args.txt", SERVER_JVM_ARGS)
                count += 2
        print(f"Created {output} ({output.stat().st_size:,} bytes): {len(jars)} mod jars, {count} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
