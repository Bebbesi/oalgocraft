#!/usr/bin/env python3
"""Assemble an installable OalgoCraft instance archive without changing mods/."""
from __future__ import annotations

import argparse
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
    f"allow-flight=true\nmotd=OalgoCraft {MC_VERSION}\nview-distance=10\nsimulation-distance=8\nspawn-protection=0\n"
    "# The first chunk generation after a start or /reload blocks the server thread for 30-50 s while Biolith resolves\n"
    "# the biome feature-order cycles between the worldgen mods; the vanilla 60 s watchdog crashed the test server once.\n"
    "max-tick-time=180000\n"
    "# Keep the server ticking when empty: pausing skips Valkyrien Skies' POST_TICK_* stages and crashes on the next tick.\n"
    "pause-when-empty-seconds=0\n"
    "# Easy raids stop at wave 3 and never bring an Evoker, the Age 2 boss (Evokers come from wave 5, Normal or Hard).\n"
    "difficulty=normal\n"
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from jvm_flags import server_args  # noqa: E402

SERVER_JVM_ARGS = (
    "# OalgoCraft: 349 mods. -Xmx 8G is the minimum (10-12G recommended with multiple players). Starting at -Xms6G with\n"
    "# IHOP=65 + Adaptive IHOP, MinHeapFreeRatio=30, MaxHeapFreeRatio=80, 768m CodeCache & MetaspaceSize,\n"
    "# StringDeduplication, Netty arena caps + noNative, 60s periodic GC, and AOTMode=off\n"
    "# avoids Remark/IHOP concurrent-mark thrashing and Windows Netty native-probe errors. See documentation/PERFORMANCE.md.\n"
    "# -Dneoforge.readTimeout=300: joining clients can spend minutes building JEI; it avoids spurious kicks.\n"
    + "\n".join(server_args("g1", 6, 8, major=JAVA_VERSION)) + "\n"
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


def main() -> int:
    """Builds the client instance archive and the dedicated-server archive (server-side jars only)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, default=ROOT / "_build" / "release")
    args = parser.parse_args()
    outdir = (args.outdir if args.outdir.is_absolute() else ROOT / args.outdir).resolve()
    mods_dir = (ROOT / "mods").resolve()
    if outdir == mods_dir or mods_dir in outdir.parents:
        parser.error("archive output must not be inside mods/")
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
        if jar.name.startswith(("oalgocraft-client", "iris-neoforge")):
            return False
        m = locked.get(jar.name)
        return m is None or m.get("server_side") != "unsupported"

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
