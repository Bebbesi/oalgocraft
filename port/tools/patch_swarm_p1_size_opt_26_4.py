#!/usr/bin/env python3
"""Swarm Phase 1 (#282) lossless R2 modpack size & RSS optimization patcher.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent, Python 3.12-compatible --apply / --check script.
Zero mods dropped, zero lossy visual/audio changes, zero signed jars touched.

Optimizations applied (outside the 7 Phase 1 sibling-owned excluded jars):
  1. 19 Batch 2 jars (18 *-Suite + QoL-Bundle-26.4.jar):
     Re-deflate non-JiJ ZIP_STORED .class entries at ZIP_DEFLATED level 6
     (~50.0 MiB saved and ~157 MB lower client RSS per port/JAR_MERGE_BENCHMARK.md).
     Leaves .ogg and nested META-INF/{jarjar,jars}/*.jar compression unchanged.
  2. 7 structure jars (dungeons-and-taverns* x6 + trek-B0.6.2.2.jar):
     Re-deflate ZIP_STORED non-media entries (.nbt, .json, .png, .mcfunction,
     .schem, .toml, .txt, .mcmeta) at ZIP_DEFLATED level 6 (~31.2 MiB saved,
     0 bytes changed inside any entry).
  3. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar:
     Strip the 47 dead Fabric META-INF/jars/*.jar entries (~5.07 MiB saved) after
     verifying META-INF/jarjar/metadata.json is absent. Active NeoForge JiJ jars
     that declare META-INF/jarjar/metadata.json (PlayerAnimationLib, servercore,
     sodium-extra) are never touched.
  4. Exotic/legacy-only native libraries (~15.41 MiB saved):
     Strip ONLY linux-other-arch (ppc64*, s390x, riscv*, loongarch*, mips*,
     32-bit arm/armv6/armv7, x86/i386/i686), bsd (freebsd/openbsd), aix,
     win-x86, and win-armv7 across outer jars and unsigned nested JiJs that are
     declared in META-INF/jarjar/metadata.json without embedded file hashes
     (DistantHorizons, SimpleBackups!zstd-jni-1.5.7-29.jar, spark). Preserves
     all modern platforms (win-x64, win-arm64, linux-x64, linux-arm64, mac-x64,
     mac-arm64, mac-universal, win-unknown) and preserves outer JiJ compress_type.
     CrashAssistant!META-INF/jarjar/app.jar (17 KiB flatlaf-windows-x86.dll) is
     intentionally skipped because it has no metadata.json (custom JarInJarHelper).
  5. Dead editor source files (73 files, ~1.63 MiB saved):
     Strip .bbmodel, .xcf, .blend, .psd. Preserves all 15 runtime .bbmodel files
     (0.376 MiB) in Immersive-Suite-26.4.jar (loaded at runtime by
     immersive_aircraft.resources.BBModelLoader). Never touches .txt, .md,
     .java, or LICENSE/NOTICE files.
  6. Unreferenced duplicate icon (~1.00 MiB saved):
     Strip nourished-0.2.7-beta.5.jar::assets/nourished/textures/images/nourished_icon.png
     (0 references in JSON/TOML/class; root nourished_icon.png referenced by
     META-INF/neoforge.mods.toml is kept).
  7. Lossless PNG optimize=True (48 PNGs >= 128 KiB, ~3.14 MiB saved):
     Requires Pillow; verifies 100% pixel-identical RGBA SHA-256 and dimensions
     plus PIL Image.verify(), and only keeps re-encoded bytes when ZIP-compressed
     size shrinks by >= 16 KiB. Skips animated PNGs and signed jars.

Safety guarantees:
  - Skips any jar containing META-INF/*.{SF,RSA,DSA,EC} signatures.
  - Verifies testzip() is None and exact uncompressed (file_size, CRC32) for
    every retained, unmodified entry before atomic replacement.
  - Atomic os.replace with 10x1s retry on transient Windows file locks.
  - Always processes AE2-Suite-26.4.jar last to avoid read contention.

Usage:
  python port/tools/patch_swarm_p1_size_opt_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_p1_size_opt_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

MIB = 1048576.0
DEFLATE_LEVEL = 6
MIN_PNG_ZIP_SAVING = 16384
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
HASH_KEY_RE = re.compile(r"sha|md5|hash|digest|crc", re.IGNORECASE)
HEX_HASH_RE = re.compile(r"^[0-9a-fA-F]{32,128}$")

# Sibling-owned jars in Phase 1 — never modify or open for write.
EXCLUDED_JARS: frozenset[str] = frozenset({
    "Applied-Mekanistics-1.6.0+26.4.jar",
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
    "TinkersConstruct-26.4-3.12.1-port.11.jar",
    "ars_nouveau-26.4-5.14.0.jar",
    "cataclysm_spellbooks-26.4-1.1.11.jar",
    "malum-26.4-1.8.2.jar",
    "pointblank-neoforge-26.4-2.2.0.jar",
})

BATCH2_SUITE_JARS: frozenset[str] = frozenset({
    "AE2-Suite-26.4.jar",
    "Compass-Suite-26.4.jar",
    "Cucumber-Suite-26.4.jar",
    "Darkhax-Suite-26.4.jar",
    "FTB-Core-Suite-26.4.jar",
    "Fuzs-Suite-26.4.jar",
    "Iceberg-Suite-26.4.jar",
    "Immersive-Suite-26.4.jar",
    "Macaws-Suite-26.4.jar",
    "McJty-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "Moogs-Suite-26.4.jar",
    "Mystical-Suite-26.4.jar",
    "Puffish-Suite-26.4.jar",
    "QoL-Bundle-26.4.jar",
    "Sophisticated-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
    "Xaero-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
})

STRUCTURE_JARS: frozenset[str] = frozenset({
    "dungeons-and-taverns-6.2.0.jar",
    "dungeons-and-taverns-ancient-city-overhaul-4.1.jar",
    "dungeons-and-taverns-ocean-monument-overhaul-2.3.jar",
    "dungeons-and-taverns-pillager-outpost-overhaul-3.4.2.jar",
    "dungeons-and-taverns-stronghold-overhaul-3.1.jar",
    "dungeons-and-taverns-woodland-mansion-overhaul-2.2.1.jar",
    "trek-B0.6.2.2.jar",
})

STRUCTURE_DEFLATE_EXTS: frozenset[str] = frozenset({
    ".nbt",
    ".json",
    ".png",
    ".mcfunction",
    ".schem",
    ".toml",
    ".txt",
    ".mcmeta",
})

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
NOURISHED_JAR = "nourished-0.2.7-beta.5.jar"
NOURISHED_DUP_ICON = "assets/nourished/textures/images/nourished_icon.png"

NATIVE_EXTS: tuple[str, ...] = (".dll", ".so", ".dylib", ".jnilib")
EXOTIC_BUCKETS: frozenset[str] = frozenset({
    "linux-other-arch",
    "bsd",
    "win-x86",
    "aix",
    "win-armv7",
})

EDITOR_EXTS: frozenset[str] = frozenset({".bbmodel", ".xcf", ".blend", ".psd"})
KEEP_RUNTIME_BBMODEL_JARS: frozenset[str] = frozenset({
    "Immersive-Suite-26.4.jar",
})

# (jar_name, entry_path, rgba_sha256, max_uncomp_bytes)
# max_uncomp_bytes includes a +1024 B allowance for minor zlib/Pillow version variance.
PNG_OPT_TARGETS: tuple[tuple[str, str, str, int], ...] = (
    ("AE2-Suite-26.4.jar", "assets/ae2netanalyser/ae2guide/pic/tick_rate.png", "0c3d739099f742f39a9b089ef48f481cd70d3a78db85e8be9812e93101e3a83e", 467565),
    ("AE2-Suite-26.4.jar", "assets/extendedae/ae2guide/_pt_br/pic/epa_gui3.png", "3d004a6e7fe884c543590aa7f2ef3468336209d4ef79bde3329c53925c118132", 490078),
    ("AE2-Suite-26.4.jar", "assets/extendedae/ae2guide/_pt_br/pic/pm4.png", "70572fc10afd0ba6f22fc27b12ef484d76e1ef90f5b4b2204ffa906f60a3040f", 370245),
    ("AE2-Suite-26.4.jar", "logo.png", "938d1384c941019ff9646feb98e94c66633f60d7fde1c23fafeaa32e5520f177", 216183),
    ("Create Encased-26.4-1.10.1-fix1.jar", "logo.png", "44b39c6262ec2eb94a921ea0b488001f515a81df42a9f58abd957621fff13bc8", 399409),
    ("Draconic-Evolution-26.4-3.1.4.9999.jar", "banner.png", "f7a18681662a60ae46d68a5fd2b003a6b76796da781a6652afe6415d51e64067", 76391),
    ("Ecologics-NeoFab-26.4-2.8.1.jar", "icon.png", "5e20f028495ca23655f09fb52472b6473c727275346864c156e33b4478b0297c", 423426),
    ("Immersive-Suite-26.4.jar", "icon.png", "80da523e6d7d517ea7ca379793af4174490f1bcd94dd057cfb3cf343798be081", 189536),
    ("Platform-neoforge-26.4-1.4.0.2640.1.jar", "icon.png", "627a6f62c92ac2805c63e3943cd946395ef45808ad52187a65a7eae028b27595", 112235),
    ("Powah-26.4.0-alpha.jar", "assets/lollipop/textures/misc/magic/sym.png", "83e891f5292b6fdd819c67beeaf849a5d19a64692c405cfe9afd5fccf835207a", 223748),
    ("QoL-Bundle-26.4.jar", "assets/rightclickharvest/icon.png", "53f14f20892c2f4fc1b44ab8bcad9578fcc050edf67bd33ab9fec3ab70357dc7", 218458),
    ("advancednetherite-neoforge-2.4.5-26.4.jar", "advancednetherite_banner.png", "4241efd15d951220ad950c7fabc431666160d7428501a00555475e504cd2f7e3", 119466),
    ("aether-26.4-1.5.10-neoforge.jar", "aether.png", "150e10a5cb294bf8d2a4b9a64f22b5587a4f33f0db55a2bbed0e289fbc50dc46", 460917),
    ("aether-26.4-1.5.10-neoforge.jar", "assets/aether/textures/gui/title/panorama/panorama_0.png", "495ec2eccacbbfc4a775da1a6e294339f297441b2f4104b3343b8aaef2660126", 197382),
    ("aether-26.4-1.5.10-neoforge.jar", "assets/aether/textures/gui/title/panorama/panorama_1.png", "0de17db4fd50dc619a0e1c4e945c01208b6f65fd4a4b3823cada9e655cbb759a", 187744),
    ("aether-26.4-1.5.10-neoforge.jar", "assets/aether/textures/gui/title/panorama/panorama_2.png", "4bb48bd86375278bf1b11e0ef9db8f5a32efcbda5934228b9fc96b633efa2cac", 215541),
    ("aether-26.4-1.5.10-neoforge.jar", "assets/aether/textures/gui/title/panorama/panorama_3.png", "8b6413bae4f1ff29e729258a952cc6bbcfcc320beb9a523df81151337a67e2cb", 141505),
    ("alexsmobs-2.2.3-neoforge+26.4.jar", "META-INF/alexsmobs_icon.png", "e049ed4bfbd35f15a29d3e54259e14143834de2818f281ec92ad998bdfa99252", 262388),
    ("atmospheric-26.4-7.1.1.jar", "logo.png", "8d79c78ea41de4d6c1c93a1f15c2a464a5c250c11bf691a0eeaada726de25c52", 296635),
    ("blueprint-26.4-8.2.6.jar", "logo.png", "bb3c52901ef968adfc7d2e868dc7a48ab14e9219a398cedf99839fd17f37aed3", 201330),
    ("buzzier_bees-26.4-7.0.1.jar", "logo.png", "43f0b241e34310e341c5f2e907b699e48eea83dcb664420f4d5bcfdb74698a5c", 202101),
    ("citadel-26.4-2.7.1.jar", "citadel.png", "86aa304bcc04e8203de6406fdf31f8819238e25c0a3b44050baaadeadea252fd", 116132),
    ("copycats-3.0.11+mc.26.4-neoforge.jar", "copycats_icon.png", "e91544fcb1d39b20b619a656de398e4f79d329d6a3e4e74025bbf0da688f35fc", 132776),
    ("copycats-3.0.11+mc.26.4-neoforge.jar", "copycats_icon_bordered.png", "c07b17ea829198ae005baa8edf7379effd1d610beb7534b5e9f8c90431d3ae59", 109264),
    ("create-new-age-1.2.1+neoforge-mc26.4.jar", "icon.png", "ecf1982011e722d2dd893aff3270fb6beb7db676f966668c799c5bd31734a505", 178674),
    ("create_connected-1.3.4-mc1.21.1.jar", "create_connected_icon.png", "1a8202be297c49364d11f80c58a7fd792995debf27160058c1d4a9e4f65b276c", 267173),
    ("createdieselgenerators-1.21.1-1.3.16.jar", "logo.png", "9adfea7ac22fa000b79e7203a83d46a5330125167d11bf01c3874ba2a93b7db2", 678296),
    ("cristellib-neoforge-26.4-3.1.13.jar", "pack.png", "a2fe35e39157dfd1ae05dd04c1a571476643fc512ea396578152aeb9774cec3f", 257040),
    ("deep_aether-26.4-1.1.5.1.jar", "deep_aether.png", "d671f19d02b33d8797a196af73eb65adb6b179e6b1742c6541506dcc4a462f63", 1151282),
    ("environmental-26.4-5.1.0.jar", "logo.png", "916b1080f152f11a379146d4a4027fa7ffe85d324d836f14ee0df025aa882cc1", 238430),
    ("geckolib-neoforge-26.4-5.6-alpha-1.jar", "geckolib_banner.png", "5167e7b9671d5708b067fe0a6cc5f2be3509086261d07c169cb2a8c4cafdf244", 355640),
    ("goety-3.2.3.jar", "assets/goety/textures/block/void_flame.png", "53d8695327e3f8d15f10c56a881c582c852b7e33c3aaec5cd6690bc242af403d", 115342),
    ("letsdo-beachparty-neoforge-26.4-2.1.7.jar", "pack.png", "28b9d2fafeb4a5b84aaae0f0ae17a57ce9ef0823b61b75b1f17e03aba0125c02", 152261),
    ("letsdo-bloomingnature-neoforge-26.4-1.1.15.jar", "pack.png", "2adbaa80bfd033ae481a1099cb558a33be9e6e1c91e2938aa467f2482cf3f625", 164869),
    ("letsdo-herbalbrews-neoforge-26.4-1.1.4.jar", "pack.png", "6a785bda4ef2b63e4695587107087dd600affc1c4b42bc944f55ccb6bed8b36c", 116339),
    ("modonomicon-26.4-neoforge-2.28.1.jar", "assets/modonomicon/textures/gui/dark_slate_seamless.png", "138c3b28306c1eacf3c8e278dc02c32e0fb3a471a23673392075555481f6ced9", 202966),
    ("naturalist-neoforge-26.4-2.0.7.jar", "naturalist.png", "ca1a5242420ad8f3fdd44bfbf8c11932fc075fbd76d9dd7fbb4b066ac3c8a774", 644490),
    ("neapolitan-26.4-6.1.0.jar", "logo.png", "ae4cfe3b6e0aef9439b1d2d4d25cd39434f18215978f3cc3eb618a1efa0a5ef7", 170960),
    ("nourished-0.2.7-beta.5.jar", "assets/nourished/textures/images/diet_screen.png", "9d98bf85a276b1fe74182cb2eb14059abbf77795df75899f03457f357eb8f787", 183472),
    ("nourished-0.2.7-beta.5.jar", "nourished_icon.png", "f7ea90d9eed6e609e27039dca45ae69e7a47549c45a20dc3e131987e50059150", 994265),
    ("oritech-2.0.0-exp18.jar", "assets/oracle_index/books/oritech/assets/oritech/area/extenders.png", "ffc76b45dc51e93748a26bbd0b233155dfdcc4ddb2a50a7a357418da7312b121", 123952),
    ("railways-0.3.0-beta.2+neoforge-mc26.4-local.jar", "icon.png", "209068dd270636fbab06ef9c61019b64ef88d5494bf012c95e0b725547434340", 654299),
    ("sparsestructures-neoforge-26.4-3.1.5.jar", "sparsestructures.png", "92426881a092bf2c9617a250d38c936021303bc51b7bec8c1d3c6e161199a41c", 59092),
    ("suppsquared-neoforge-26.4-1.2.18.jar", "icon.png", "ffd69fd1c1b9f40d1f28992b48b221358c4f5d8803d8bfd3779c30953dded12b", 161830),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "assets/tacz/custom/tacz_default_gun/assets/tacz/textures/gun/uv/glock_17_n.png", "f3a2228a364fe657e36032b0e075620c2f99fc465d3aeab00444c08081ec1937", 329473),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "icon.png", "e728f8ce0f760b4144c9e84b8b8e57593a1be0e1f14d71a528634c180c2b05da", 107897),
    ("txnilib-2.1.0+26.4-neoforge.jar", "assets/txnilib/icon.png", "50d7d9614541d008c573e482f8b05f7c26ffa4028896c8895647ce82aeafa3db", 593528),
    ("upgrade_aquatic-26.4-7.0.4.jar", "logo.png", "d1f73ff324afe71af7f8ecf3f787fc2221477ad0fa78f58a4479597b5cbf5b4b", 545497),
)

PNG_BY_JAR: dict[str, dict[str, tuple[str, int]]] = defaultdict(dict)
for _jn, _ep, _sha, _max_b in PNG_OPT_TARGETS:
    PNG_BY_JAR[_jn][_ep] = (_sha, _max_b)


def is_signature_entry(name: str) -> bool:
    return bool(SIG_RE.match(name))


def has_signatures(zf: zipfile.ZipFile) -> bool:
    return any(is_signature_entry(n) for n in zf.namelist())


def ext_of(name: str) -> str:
    base = name.rsplit("/", 1)[-1].lower()
    if "." not in base:
        return ""
    return "." + base.rsplit(".", 1)[-1]


def is_native_entry(name: str) -> bool:
    nl = name.lower()
    return nl.endswith(NATIVE_EXTS) or ".so." in nl.rsplit("/", 1)[-1]


def classify_native(path: str) -> str:
    p = path.lower().replace("\\", "/")
    is_win = any(k in p for k in ("win32", "win64", "/windows/", "windows-", "win-", "win_")) or p.endswith(".dll")
    is_mac = any(k in p for k in ("darwin", "macos", "osx")) or p.endswith((".dylib", ".jnilib"))
    is_bsd = "freebsd" in p or "openbsd" in p
    is_aix = "aix" in p or "os400" in p
    is_sun = "sunos" in p or "solaris" in p
    is_and = "android" in p
    is_lin = "linux" in p or p.endswith(".so")
    if is_aix:
        return "aix"
    if is_bsd:
        return "bsd"
    if is_sun:
        return "solaris"
    if is_and:
        return "android"
    if is_win:
        if any(k in p for k in ("aarch64", "arm64")):
            return "win-arm64"
        if any(k in p for k in ("armv7", "armv6", "arm32", "/arm/")):
            return "win-armv7"
        if any(k in p for k in ("x86_64", "x86-64", "amd64", "win64", "x64")):
            return "win-x64"
        if any(k in p for k in ("x86", "i386", "i686", "win32")):
            return "win-x86"
        return "win-unknown"
    if is_mac:
        if any(k in p for k in ("aarch64", "arm64")):
            return "mac-arm64"
        if any(k in p for k in ("x86_64", "x86-64", "amd64", "x64")):
            return "mac-x64"
        return "mac-universal"
    if is_lin:
        if any(k in p for k in ("aarch64", "arm64")):
            return "linux-arm64"
        if any(k in p for k in ("x86_64", "x86-64", "amd64", "x64")):
            return "linux-x64"
        if any(k in p for k in ("ppc64", "s390", "riscv", "loong", "mips", "arm", "i386", "i686", "x86")):
            return "linux-other-arch"
        return "linux-unknown"
    return "other"


def is_exotic_native(path: str) -> bool:
    if not is_native_entry(path):
        return False
    return classify_native(path) in EXOTIC_BUCKETS


def is_dead_editor_entry(jar_name: str, entry: str) -> bool:
    ext = ext_of(entry)
    if ext not in EDITOR_EXTS:
        return False
    if jar_name in KEEP_RUNTIME_BBMODEL_JARS and ext == ".bbmodel":
        return False
    return True


def _obj_contains_hash(obj: Any) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and HASH_KEY_RE.search(k):
                return True
            if _obj_contains_hash(v):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _obj_contains_hash(item):
                return True
    elif isinstance(obj, str) and HEX_HASH_RE.match(obj.strip()):
        return True
    return False


def jarjar_allows_repack(zf: zipfile.ZipFile, nested_path: str) -> bool:
    """Return True only when META-INF/jarjar/metadata.json declares nested_path with no embedded hash."""
    if "META-INF/jarjar/metadata.json" not in zf.namelist():
        return False
    try:
        meta = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8"))
    except Exception:
        return False
    if not isinstance(meta, dict) or _obj_contains_hash(meta):
        return False
    jars = meta.get("jars", [])
    if not isinstance(jars, list):
        return False
    return any(isinstance(entry, dict) and entry.get("path") == nested_path for entry in jars)


def raw_deflate_size(data: bytes, level: int = DEFLATE_LEVEL) -> int:
    comp = zlib.compressobj(level, zlib.DEFLATED, -15)
    return len(comp.compress(data) + comp.flush())


def rgba_sha256_and_size(png_bytes: bytes) -> tuple[str, tuple[int, int], bool]:
    assert Image is not None
    with Image.open(io.BytesIO(png_bytes)) as img:
        animated = bool(getattr(img, "is_animated", False))
        rgba = img.convert("RGBA")
        return hashlib.sha256(rgba.tobytes()).hexdigest(), rgba.size, animated


def optimize_png_lossless(orig_bytes: bytes, expected_sha: str, max_uncomp_bytes: int, orig_zip_size: int) -> bytes | None:
    if Image is None:
        return None
    orig_sha, orig_size, animated = rgba_sha256_and_size(orig_bytes)
    if animated or orig_sha != expected_sha:
        return None
    if len(orig_bytes) <= max_uncomp_bytes:
        return None
    with Image.open(io.BytesIO(orig_bytes)) as img:
        img.load()
        kw: dict[str, Any] = {"format": "PNG", "optimize": True, "compress_level": 9}
        if "transparency" in img.info and img.mode in ("P", "L", "RGB"):
            kw["transparency"] = img.info["transparency"]
        buf = io.BytesIO()
        img.save(buf, **kw)
    new_bytes = buf.getvalue()
    with Image.open(io.BytesIO(new_bytes)) as check_img:
        check_img.verify()
    new_sha, new_size, _ = rgba_sha256_and_size(new_bytes)
    if new_size != orig_size or new_sha != expected_sha:
        return None
    if len(new_bytes) > max_uncomp_bytes:
        return None
    if orig_zip_size - raw_deflate_size(new_bytes) < MIN_PNG_ZIP_SAVING:
        return None
    return new_bytes


def repack_nested_jij_strip_exotic(raw_jij: bytes) -> tuple[bytes, int, int, dict[str, tuple[int, int, int]]] | None:
    """Strip exotic native libs from an unsigned nested JAR. Returns (new_bytes, removed_cnt, removed_comp, kept_meta)."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw_jij), "r") as izf:
            if has_signatures(izf):
                return None
            exotic = [zi for zi in izf.infolist() if not zi.is_dir() and is_exotic_native(zi.filename)]
            if not exotic:
                return None
            removed_comp = sum(zi.compress_size for zi in exotic)
            exotic_names = {zi.filename for zi in exotic}
            kept_meta: dict[str, tuple[int, int, int]] = {}
            out_buf = io.BytesIO()
            with zipfile.ZipFile(out_buf, "w", compresslevel=DEFLATE_LEVEL) as ozf:
                for zi in izf.infolist():
                    if zi.filename in exotic_names:
                        continue
                    data = izf.read(zi)
                    nzi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    nzi.compress_type = zi.compress_type
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    nzi.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        ozf.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        ozf.writestr(nzi, data, compress_type=zi.compress_type, compresslevel=DEFLATE_LEVEL)
                    kept_meta[zi.filename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
            new_bytes = out_buf.getvalue()
            if len(new_bytes) >= len(raw_jij):
                return None
            with zipfile.ZipFile(io.BytesIO(new_bytes), "r") as vzf:
                if vzf.testzip() is not None:
                    return None
                for kname, (ksz, kcrc, kct) in kept_meta.items():
                    vi = vzf.getinfo(kname)
                    if (vi.file_size, vi.CRC, vi.compress_type) != (ksz, kcrc, kct):
                        return None
            return new_bytes, len(exotic), removed_comp, kept_meta
    except zipfile.BadZipFile:
        return None


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise RuntimeError(f"Failed to replace {dst_path.name} after {retries} attempts: {last_exc}") from last_exc


def is_candidate_jar(jar_path: Path) -> bool:
    jn = jar_path.name
    if jn in EXCLUDED_JARS or not jn.endswith(".jar"):
        return False
    return True


def collect_jars(paths: list[str]) -> list[Path]:
    seen: set[Path] = set()
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                rp = cand.resolve()
                if rp not in seen and is_candidate_jar(cand):
                    seen.add(rp)
                    jars.append(cand)
        elif p.is_file() and is_candidate_jar(p):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                jars.append(p)
    # Process AE2-Suite last to avoid read contention with concurrent workers.
    jars.sort(key=lambda p: (1 if p.name == "AE2-Suite-26.4.jar" else 0, p.name.lower()))
    return jars


def plan_jar(jar_path: Path) -> dict[str, Any]:
    """Inspect a jar and return exact planned changes (read-only)."""
    jn = jar_path.name
    plan: dict[str, Any] = {
        "signed": False,
        "deflate_classes": set(),
        "deflate_struct": set(),
        "remove_dh_fabric": set(),
        "remove_exotic_outer": set(),
        "repack_jij": {},  # entry -> (new_bytes, removed_cnt, removed_comp, kept_meta)
        "skipped_jij": [],
        "remove_editor": set(),
        "remove_dup": set(),
        "png_targets": dict(PNG_BY_JAR.get(jn, {})),
    }
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if has_signatures(zf):
            plan["signed"] = True
            return plan
        has_dh_no_jj = jn == DH_JAR and "META-INF/jarjar/metadata.json" not in names
        for zi in zf.infolist():
            if zi.is_dir():
                continue
            fn = zi.filename
            fnl = fn.lower()
            is_jij = fnl.endswith(".jar") and (fn.startswith("META-INF/jarjar/") or fn.startswith("META-INF/jars/"))
            if has_dh_no_jj and fn.startswith("META-INF/jars/") and fnl.endswith(".jar"):
                plan["remove_dh_fabric"].add(fn)
                continue
            if is_jij:
                raw_jij = zf.read(fn)
                try:
                    with zipfile.ZipFile(io.BytesIO(raw_jij), "r") as izf:
                        has_ex = any(not izi.is_dir() and is_exotic_native(izi.filename) for izi in izf.infolist())
                except zipfile.BadZipFile:
                    has_ex = False
                if has_ex:
                    if jarjar_allows_repack(zf, fn):
                        repacked = repack_nested_jij_strip_exotic(raw_jij)
                        if repacked is not None:
                            plan["repack_jij"][fn] = repacked
                        else:
                            plan["skipped_jij"].append((fn, "signed_or_no_gain"))
                    else:
                        plan["skipped_jij"].append((fn, "no_metadata_or_has_hash"))
                continue
            if is_exotic_native(fn):
                plan["remove_exotic_outer"].add(fn)
                continue
            if is_dead_editor_entry(jn, fn):
                plan["remove_editor"].add(fn)
                continue
            if jn == NOURISHED_JAR and fn == NOURISHED_DUP_ICON and "nourished_icon.png" in names:
                plan["remove_dup"].add(fn)
                continue
            if jn in BATCH2_SUITE_JARS and fnl.endswith(".class") and zi.compress_type == zipfile.ZIP_STORED:
                plan["deflate_classes"].add(fn)
                continue
            if jn in STRUCTURE_JARS and zi.compress_type == zipfile.ZIP_STORED and ext_of(fn) in STRUCTURE_DEFLATE_EXTS:
                plan["deflate_struct"].add(fn)
                continue
    return plan


def check_jar(jar_path: Path) -> list[str]:
    jn = jar_path.name
    problems: list[str] = []
    plan = plan_jar(jar_path)
    if plan["signed"]:
        # Signed jars are intentionally untouched.
        return problems
    if plan["deflate_classes"]:
        problems.append(f"STORED_CLASS: {jn} ({len(plan['deflate_classes'])} entries)")
    if plan["deflate_struct"]:
        problems.append(f"STORED_STRUCT: {jn} ({len(plan['deflate_struct'])} entries)")
    if plan["remove_dh_fabric"]:
        problems.append(f"DEAD_FABRIC_JIJ: {jn} ({len(plan['remove_dh_fabric'])} jars)")
    if plan["remove_exotic_outer"]:
        problems.append(f"EXOTIC_NATIVE: {jn} ({len(plan['remove_exotic_outer'])} entries)")
    for fn, (_, cnt, _, _) in sorted(plan["repack_jij"].items()):
        problems.append(f"EXOTIC_NATIVE_JIJ: {jn}!{fn} ({cnt} entries)")
    if plan["remove_editor"]:
        problems.append(f"DEAD_EDITOR_FILE: {jn} ({len(plan['remove_editor'])} entries)")
    if plan["remove_dup"]:
        problems.append(f"DUP_ICON: {jn} ({len(plan['remove_dup'])} entries)")
    png_targets = plan["png_targets"]
    if png_targets:
        with zipfile.ZipFile(jar_path, "r") as zf:
            for ep, (exp_sha, max_b) in sorted(png_targets.items()):
                if ep not in zf.namelist():
                    problems.append(f"PNG_MISSING: {jn}::{ep}")
                    continue
                zi = zf.getinfo(ep)
                if zi.file_size > max_b:
                    problems.append(f"PNG_UNOPTIMIZED: {jn}::{ep} ({zi.file_size} > {max_b})")
                    continue
                if Image is not None:
                    try:
                        data = zf.read(ep)
                        got_sha, _, _ = rgba_sha256_and_size(data)
                        if got_sha != exp_sha:
                            problems.append(f"PNG_RGBA_MISMATCH: {jn}::{ep}")
                    except Exception as exc:
                        problems.append(f"PNG_INVALID: {jn}::{ep}: {exc}")
    return problems


def apply_jar(jar_path: Path, cat_savings: dict[str, int]) -> tuple[bool, int, int, list[str]]:
    jn = jar_path.name
    orig_jar_size = jar_path.stat().st_size
    notes: list[str] = []
    plan = plan_jar(jar_path)
    if plan["signed"]:
        # Only note if it would have been a target.
        if jn in BATCH2_SUITE_JARS or jn in STRUCTURE_JARS or jn in PNG_BY_JAR or jn in (DH_JAR, NOURISHED_JAR):
            notes.append(f"SKIP_SIGNED: {jn}")
        return False, orig_jar_size, orig_jar_size, notes

    for fn, reason in plan["skipped_jij"]:
        notes.append(f"SKIP_JIJ: {jn}!{fn} ({reason})")

    png_replacements: dict[str, bytes] = {}
    png_est_save = 0
    if plan["png_targets"]:
        if Image is None:
            notes.append(f"SKIP_PNG_NO_PILLOW: {jn}")
        else:
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for ep, (exp_sha, max_b) in sorted(plan["png_targets"].items()):
                    if ep not in names:
                        continue
                    zi = zf.getinfo(ep)
                    if zi.file_size <= max_b:
                        continue
                    orig = zf.read(ep)
                    opt = optimize_png_lossless(orig, exp_sha, max_b, zi.compress_size)
                    if opt is not None:
                        png_replacements[ep] = opt
                        png_est_save += zi.compress_size - raw_deflate_size(opt)
                    else:
                        notes.append(f"SKIP_PNG_NO_QUALIFY: {jn}::{ep}")

    has_changes = bool(
        plan["deflate_classes"]
        or plan["deflate_struct"]
        or plan["remove_dh_fabric"]
        or plan["remove_exotic_outer"]
        or plan["repack_jij"]
        or plan["remove_editor"]
        or plan["remove_dup"]
        or png_replacements
    )
    if not has_changes:
        return False, orig_jar_size, orig_jar_size, notes

    remove_all = (
        plan["remove_dh_fabric"]
        | plan["remove_exotic_outer"]
        | plan["remove_editor"]
        | plan["remove_dup"]
    )
    deflate_all = plan["deflate_classes"] | plan["deflate_struct"]

    fd, tmp_name = tempfile.mkstemp(prefix=jn + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    est_cat: dict[str, int] = defaultdict(int)
    expected_entries: dict[str, tuple[int, int, int]] = {}  # name -> (uncomp_size, crc32, compress_type)
    expected_jij_ct: dict[str, int] = {}

    try:
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w", compresslevel=DEFLATE_LEVEL) as zout,
        ):
            for zi in zin.infolist():
                fn = zi.filename
                if fn in remove_all:
                    if fn in plan["remove_dh_fabric"]:
                        est_cat["dh_fabric_jij"] += zi.compress_size
                    elif fn in plan["remove_exotic_outer"]:
                        est_cat["exotic_natives"] += zi.compress_size
                    elif fn in plan["remove_editor"]:
                        est_cat["dead_editor"] += zi.compress_size
                    elif fn in plan["remove_dup"]:
                        est_cat["dup_icon"] += zi.compress_size
                    continue

                if fn in plan["repack_jij"]:
                    new_jij, _cnt, _rc, _km = plan["repack_jij"][fn]
                    orig_outer_ct = zi.compress_type
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = orig_outer_ct
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    if orig_outer_ct == zipfile.ZIP_STORED:
                        nzi.file_size = len(new_jij)
                        nzi.CRC = zlib.crc32(new_jij) & 0xFFFFFFFF
                        zout.writestr(nzi, new_jij, compress_type=zipfile.ZIP_STORED)
                        est_cat["exotic_natives"] += zi.compress_size - len(new_jij)
                    else:
                        zout.writestr(nzi, new_jij, compress_type=orig_outer_ct, compresslevel=DEFLATE_LEVEL)
                        est_cat["exotic_natives"] += zi.compress_size - zout.getinfo(fn).compress_size
                    expected_jij_ct[fn] = orig_outer_ct
                    expected_entries[fn] = (len(new_jij), zlib.crc32(new_jij) & 0xFFFFFFFF, orig_outer_ct)
                    continue

                if fn in png_replacements:
                    new_png = png_replacements[fn]
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = zipfile.ZIP_DEFLATED
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    zout.writestr(nzi, new_png, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected_entries[fn] = (len(new_png), zlib.crc32(new_png) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED)
                    continue

                data = zin.read(zi)
                orig_crc = zlib.crc32(data) & 0xFFFFFFFF
                if fn in deflate_all:
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = zipfile.ZIP_DEFLATED
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    zout.writestr(nzi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    out_info = zout.getinfo(fn)
                    delta = zi.compress_size - out_info.compress_size
                    if fn in plan["deflate_classes"]:
                        est_cat["batch2_classes"] += delta
                    else:
                        est_cat["structure_stored"] += delta
                    expected_entries[fn] = (len(data), orig_crc, zipfile.ZIP_DEFLATED)
                else:
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = zi.compress_type
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    nzi.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = orig_crc
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(nzi, data, compress_type=zi.compress_type, compresslevel=DEFLATE_LEVEL)
                    expected_entries[fn] = (len(data), orig_crc, zi.compress_type)

        if png_est_save:
            est_cat["png_lossless"] += png_est_save

        # Strict post-write verification before replacing live jar.
        with zipfile.ZipFile(tmp_path, "r") as vzf:
            bad = vzf.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt output ZIP entry {jn}::{bad}")
            out_names = {vi.filename for vi in vzf.infolist()}
            if out_names != set(expected_entries.keys()):
                raise RuntimeError(f"Entry set mismatch in {jn}")
            for ename, (esz, ecrc, ect) in expected_entries.items():
                vi = vzf.getinfo(ename)
                if (vi.file_size, vi.CRC, vi.compress_type) != (esz, ecrc, ect):
                    raise RuntimeError(
                        f"Metadata mismatch {jn}::{ename}: got {(vi.file_size, vi.CRC, vi.compress_type)} "
                        f"expected {(esz, ecrc, ect)}"
                    )
            for jfn in expected_jij_ct:
                with zipfile.ZipFile(io.BytesIO(vzf.read(jfn)), "r") as ivzf:
                    if ivzf.testzip() is not None:
                        raise RuntimeError(f"Corrupt nested JiJ {jn}!{jfn}")

        new_jar_size = tmp_path.stat().st_size
        if new_jar_size >= orig_jar_size:
            notes.append(f"SKIP_NO_SHRINK: {jn} ({orig_jar_size} -> {new_jar_size})")
            return False, orig_jar_size, orig_jar_size, notes

        atomic_replace(tmp_path, jar_path)
        for k, v in est_cat.items():
            cat_savings[k] += v
        return True, orig_jar_size, new_jar_size, notes
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 1 lossless R2 size & RSS optimization patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods directory or jar(s) to optimize.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods directory or jar(s) to verify.")
    parser.add_argument("--asm-dir", help="Unused; accepted for CLI parity with sibling patchers.")
    args = parser.parse_args()

    paths = args.apply if args.apply else args.check
    jars = collect_jars(paths)
    if not jars:
        print("No candidate jars found.", file=sys.stderr)
        return 1

    if args.check:
        all_problems: list[str] = []
        for jp in jars:
            all_problems.extend(check_jar(jp))
        for p in all_problems:
            print(p)
        print(f"Checked {len(jars)} jar(s) (excluded {len(EXCLUDED_JARS)}): {len(all_problems)} problem(s).")
        return 1 if all_problems else 0

    cat_savings: dict[str, int] = defaultdict(int)
    modified = 0
    total_before = 0
    total_after = 0
    all_notes: list[str] = []
    for jp in jars:
        changed, before, after, notes = apply_jar(jp, cat_savings)
        all_notes.extend(notes)
        if changed:
            modified += 1
            total_before += before
            total_after += after
            print(f"  MOD {jp.name}: {before / MIB:.3f} -> {after / MIB:.3f} MiB (-{(before - after) / 1024:.1f} KiB)")

    for note in all_notes:
        print(f"  NOTE {note}")
    saved = total_before - total_after
    print(f"Modified {modified}/{len(jars)} jar(s) (excluded {len(EXCLUDED_JARS)}): "
          f"{total_before:,} -> {total_after:,} B (saved {saved:,} B = {saved / MIB:.3f} MiB).")
    print("Per-category entry savings (compressed bytes):")
    for k in sorted(cat_savings):
        print(f"  {k:20s}: {cat_savings[k]:12,d} B ({cat_savings[k] / MIB:.3f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
