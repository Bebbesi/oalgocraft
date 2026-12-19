#!/usr/bin/env python3
"""Swarm Phase 2m (Goal Wave G2C) P3 asset/atlas/PNG/RS/GeckoLib patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent --apply / --check / --emit-sources patcher using Python stdlib
plus OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + CheckClassAdapter(..., true)) strictly
for the 2 Refined Storage item-model classes. Archives are written with ZIP_DEFLATED
level 6 preserving existing ZIP_STORED entries (including nested Jar-in-Jar archives),
verified with testzip() and full entry (file_size, CRC32, compress_type) checks plus
nested-jar testzip() before retry atomic replacement.

Fixes applied (10 jars):
  1. AtlasManager duplicate sprite minecraft:entity/chest/normal (1 -> 0):
     - oalgocraft-core-1.0.0-mc26.4.jar (mirrored via --emit-sources):
       assets/minecraft/atlases/blocks.json: alias minecraft:entity/chest/normal
       as "sprite": "oalgocraft:entity/chest_normal".
     - artifacts-neoforge-15.1.3.jar:
       assets/artifacts/models/item/mimic_spawn_egg.json: point textures.chest
       and textures.particle to "oalgocraft:entity/chest_normal".
  2. ModelDiscovery (4 -> 1; minecraft:builtin/entity intentionally untouched):
     - alexscaves-2.0.4.jar:
       delete orphan assets/alexscaves/items/spawn_egg_.json (0 model, 0 lang).
     - irons_spellbooks-26.4-3.16.4.jar:
       add alias assets/irons_spellbooks/models/item/template_open_spell_book_model.json
       -> parent irons_spellbooks:item/template_spell_book_model_open with default
       book & particle textures (irons_spellbooks:item/spell_book_models/iron_spell_book)
       so standalone baking triggers 0 MaterialBaker WARNs.
     - cataclysm_spellbooks-26.4-1.1.11.jar:
       add fallback assets/cataclysm_spellbooks/models/item/affinity_ring_sand.json
       -> {"parent": "irons_spellbooks:item/affinity_ring_evocation"}.
  3. pneumaticcraft-repressurized-8.2.25+mc26.4.jar:
     - lossless repack of assets/pneumaticcraft/textures/patchouli/electrostatic_compressor.png
       (262,400/262,400 raw DEFLATE bytes intact; only Adler-32 trailer and IDAT CRC32
       were corrupt upstream).
  4. Delete 5 orphan .png.mcmeta files (0 matching PNGs, 0 exact refs):
     - AE2-Suite-26.4.jar: assets/ae2/textures/block/crg_emissive.png.mcmeta
     - alexscaves-2.0.4.jar: assets/alexscaves/textures/block/peering_coprolith_inside.png.mcmeta
     - enderio-1.0.0.0-port-26.4+51b5c4ad37.jar: assets/enderio/textures/block/smelter_front_active.png.mcmeta
     - letsdo-herbalbrews-neoforge-26.4-1.1.4.jar: assets/herbalbrews/textures/block/cauldron_fire.png.mcmeta
     - refinedstorage-neoforge-3.2.1-26.4.jar: assets/refinedstorage/textures/block/controller/cutouts/on.png.mcmeta
  5. refinedstorage-neoforge-3.2.1-26.4.jar (MaterialBaker #base bug):
     - DiskDriveItemModel$Unbaked.bake & DiskInterfaceItemModel$Unbaked.bake:
       replace aload 4 -> dup right between ModelBaker.getModel(INACTIVE_LED_MODEL)
       and ResolvedModel.getTopTextureSlots() so INACTIVE_LED_MODEL reads its own
       #base texture slots instead of BASE_MODEL's.
  6. irons_spellbooks-26.4-3.16.4.jar (GeckoLib out-of-order keyframes, 5 -> 0):
     - sort numeric keyframe keys ascending in fire_boss_acrobatic_dagger_throw
       across all 3 casting_animations.json copies (identically formatted).

Usage:
  python -B port/tools/patch_swarm_p2m_assets_p3_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2m_assets_p3_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2m_assets_p3_26_4.py --emit-sources <core_resources_dir>
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CORE_JAR = "oalgocraft-core-1.0.0-mc26.4.jar"
ART_JAR = "artifacts-neoforge-15.1.3.jar"
PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
AC_JAR = "alexscaves-2.0.4.jar"
ISS_JAR = "irons_spellbooks-26.4-3.16.4.jar"
CS_JAR = "cataclysm_spellbooks-26.4-1.1.11.jar"
AE2_JAR = "AE2-Suite-26.4.jar"
EIO_JAR = "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar"
HB_JAR = "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar"
RS_JAR = "refinedstorage-neoforge-3.2.1-26.4.jar"

TARGET_JARS = (
    CORE_JAR,
    ART_JAR,
    PNC_JAR,
    AC_JAR,
    ISS_JAR,
    CS_JAR,
    AE2_JAR,
    EIO_JAR,
    HB_JAR,
    RS_JAR,
)

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
PNG_SIG = b"\x89PNG\r\n\x1a\n"

CHEST_OLD = "minecraft:entity/chest/normal"
CHEST_ALIAS = "oalgocraft:entity/chest_normal"


def _json_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


CORE_BLOCKS_ATLAS = "assets/minecraft/atlases/blocks.json"
CORE_BLOCKS_ATLAS_BYTES = _json_bytes(
    {
        "sources": [
            {
                "type": "minecraft:single",
                "resource": CHEST_OLD,
                "sprite": CHEST_ALIAS,
            }
        ]
    }
)

ART_MIMIC_MODEL = "assets/artifacts/models/item/mimic_spawn_egg.json"
PNC_PNG = "assets/pneumaticcraft/textures/patchouli/electrostatic_compressor.png"

DELETIONS: dict[str, tuple[str, ...]] = {
    AC_JAR: (
        "assets/alexscaves/items/spawn_egg_.json",
        "assets/alexscaves/textures/block/peering_coprolith_inside.png.mcmeta",
    ),
    AE2_JAR: ("assets/ae2/textures/block/crg_emissive.png.mcmeta",),
    EIO_JAR: ("assets/enderio/textures/block/smelter_front_active.png.mcmeta",),
    HB_JAR: ("assets/herbalbrews/textures/block/cauldron_fire.png.mcmeta",),
    RS_JAR: ("assets/refinedstorage/textures/block/controller/cutouts/on.png.mcmeta",),
}

# (entry_path, json_bytes, required_existing_entries)
ADDITIONS: dict[str, tuple[tuple[str, bytes, tuple[str, ...]], ...]] = {
    ISS_JAR: (
        (
            "assets/irons_spellbooks/models/item/template_open_spell_book_model.json",
            _json_bytes(
                {
                    "parent": "irons_spellbooks:item/template_spell_book_model_open",
                    "textures": {
                        "book": "irons_spellbooks:item/spell_book_models/iron_spell_book",
                        "particle": "irons_spellbooks:item/spell_book_models/iron_spell_book",
                    },
                }
            ),
            (
                "assets/irons_spellbooks/models/item/template_spell_book_model_open.json",
                "assets/irons_spellbooks/textures/item/spell_book_models/iron_spell_book.png",
            ),
        ),
    ),
    CS_JAR: (
        (
            "assets/cataclysm_spellbooks/models/item/affinity_ring_sand.json",
            _json_bytes({"parent": "irons_spellbooks:item/affinity_ring_evocation"}),
            (),
        ),
    ),
}

ISS_CASTING_ANIMATIONS = (
    "assets/irons_spellbooks/animations/casting_animations.json",
    "assets/irons_spellbooks/geckolib/animations/animations/casting_animations.json.json",
    "assets/irons_spellbooks/player_animations/casting_animations.json",
)
ISS_TARGET_ANIM = "fire_boss_acrobatic_dagger_throw"

RS_CLASSES = (
    "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveItemModel$Unbaked.class",
    "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceItemModel$Unbaked.class",
)

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Patches Refined Storage DiskDriveItemModel$Unbaked.bake and
 * DiskInterfaceItemModel$Unbaked.bake so INACTIVE_LED_MODEL passes its own
 * ResolvedModel to getTopTextureSlots() (dup) instead of BASE_MODEL (aload 4).
 * Prints space-separated status integers: 1 = patched, 0 = already patched.
 */
public final class SwarmP2mAssetsP3 {
    private static final String MODEL_BAKER = "net/minecraft/client/resources/model/ModelBaker";
    private static final String RESOLVED_MODEL = "net/minecraft/client/resources/model/ResolvedModel";
    private static final String GET_MODEL_DESC =
            "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/resources/model/ResolvedModel;";
    private static final String GET_SLOTS_DESC =
            "()Lnet/minecraft/client/resources/model/sprite/TextureSlots;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static int patchBake(ClassNode cn) {
        int patched = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            if (!"bake".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                if (!(cur instanceof FieldInsnNode fi)
                        || fi.getOpcode() != Opcodes.GETSTATIC
                        || !"INACTIVE_LED_MODEL".equals(fi.name)
                        || !"Lnet/minecraft/resources/Identifier;".equals(fi.desc)) {
                    continue;
                }
                AbstractInsnNode i1 = nextReal(fi.getNext());
                if (!(i1 instanceof MethodInsnNode m1)
                        || m1.getOpcode() != Opcodes.INVOKEINTERFACE
                        || !MODEL_BAKER.equals(m1.owner)
                        || !"getModel".equals(m1.name)
                        || !GET_MODEL_DESC.equals(m1.desc)) {
                    continue;
                }
                AbstractInsnNode i2 = nextReal(i1.getNext());
                if (i2 == null) {
                    continue;
                }
                AbstractInsnNode i3 = nextReal(i2.getNext());
                if (!(i3 instanceof MethodInsnNode m3)
                        || m3.getOpcode() != Opcodes.INVOKEINTERFACE
                        || !RESOLVED_MODEL.equals(m3.owner)
                        || !"getTopTextureSlots".equals(m3.name)
                        || !GET_SLOTS_DESC.equals(m3.desc)) {
                    continue;
                }
                if (i2.getOpcode() == Opcodes.DUP) {
                    already++;
                } else if (i2 instanceof VarInsnNode vi
                        && vi.getOpcode() == Opcodes.ALOAD
                        && vi.var == 4) {
                    mn.instructions.set(i2, new InsnNode(Opcodes.DUP));
                    patched++;
                } else {
                    throw new IllegalStateException(
                            "Unexpected opcode " + i2.getOpcode() + " in " + cn.name + ".bake");
                }
            }
        }
        if (patched + already != 1) {
            throw new IllegalStateException(
                    "Expected 1 INACTIVE_LED_MODEL site in " + cn.name
                            + ", found patched=" + patched + " already=" + already);
        }
        return patched;
    }

    public static void main(String[] args) throws Exception {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < args.length; i++) {
            Path p = Path.of(args[i]);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int changed = patchBake(cn);
            if (changed > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(p, cw.toByteArray());
            }
            if (i > 0) {
                out.append(' ');
            }
            out.append(changed);
        }
        System.out.println(out);
    }
}
"""


class PatchError(Exception):
    pass


def _png_chunk(ctype: bytes, cdata: bytes) -> bytes:
    crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
    return struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", crc)


def repack_pnc_png(raw: bytes) -> tuple[bool, bytes]:
    """Return (changed, bytes) for pneumaticcraft electrostatic_compressor.png."""
    if not raw.startswith(PNG_SIG):
        raise PatchError("PNG signature mismatch in electrostatic_compressor.png")
    pos = len(PNG_SIG)
    ihdr: bytes | None = None
    idats: list[bytes] = []
    idat_crc_ok = True
    while pos + 8 <= len(raw):
        clen, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        end = pos + 12 + clen
        if end > len(raw):
            raise PatchError("Truncated PNG chunk in electrostatic_compressor.png")
        cdata = raw[pos + 8 : pos + 8 + clen]
        stored_crc = struct.unpack(">I", raw[pos + 8 + clen : end])[0]
        calc_crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if ctype == b"IHDR":
            if stored_crc != calc_crc:
                raise PatchError("Corrupt IHDR CRC in electrostatic_compressor.png")
            ihdr = cdata
        elif ctype == b"IDAT":
            if stored_crc != calc_crc:
                idat_crc_ok = False
            idats.append(cdata)
        elif ctype == b"IEND":
            break
        pos = end
    if ihdr is None or not idats:
        raise PatchError("Missing IHDR or IDAT in electrostatic_compressor.png")
    w, h, bd, ct, cm, fm, im = struct.unpack(">IIBBBBB", ihdr)
    if (w, h, bd, ct, cm, fm, im) != (256, 256, 8, 6, 0, 0, 0):
        raise PatchError(f"Unexpected IHDR {(w, h, bd, ct, cm, fm, im)} in electrostatic_compressor.png")
    expected_len = h * (1 + w * 4)
    idat_blob = b"".join(idats)
    if idat_crc_ok:
        try:
            dec = zlib.decompress(idat_blob)
            if len(dec) == expected_len and all(dec[y * (1 + w * 4)] <= 4 for y in range(h)):
                return False, raw
        except zlib.error:
            pass
    if len(idat_blob) < 6 or idat_blob[:2] != b"\x78\x9c":
        raise PatchError("Unexpected zlib header in electrostatic_compressor.png")
    decomp = zlib.decompress(idat_blob[2:], -15)
    if len(decomp) != expected_len:
        raise PatchError(
            f"Recovered {len(decomp)} bytes, expected {expected_len} in electrostatic_compressor.png"
        )
    stride = 1 + w * 4
    if not all(decomp[y * stride] <= 4 for y in range(h)):
        raise PatchError("Invalid PNG scanline filter byte in electrostatic_compressor.png")
    rebuilt = (
        PNG_SIG
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(decomp, 9))
        + _png_chunk(b"IEND", b"")
    )
    return True, rebuilt


def _sort_keyframes_in_anim(anim: dict[str, object]) -> int:
    bones = anim.get("bones")
    if not isinstance(bones, dict):
        return 0
    sorted_tracks = 0
    for bone_val in bones.values():
        if not isinstance(bone_val, dict):
            continue
        for prop_name, prop_val in list(bone_val.items()):
            if not isinstance(prop_val, dict) or len(prop_val) < 2:
                continue
            keys = list(prop_val.keys())
            try:
                parsed = [(float(k), k) for k in keys]
            except ValueError:
                continue
            if [t for t, _ in parsed] != sorted(t for t, _ in parsed):
                ordered = {k: prop_val[k] for _, k in sorted(parsed, key=lambda item: item[0])}
                bone_val[prop_name] = ordered
                sorted_tracks += 1
    return sorted_tracks


def sort_casting_animations(raw: bytes) -> tuple[bool, bytes, int]:
    data = json.loads(raw.decode("utf-8"))
    anims = data.get("animations")
    if not isinstance(anims, dict) or ISS_TARGET_ANIM not in anims:
        raise PatchError(f"Missing animation {ISS_TARGET_ANIM!r} in casting_animations.json")
    anim = anims[ISS_TARGET_ANIM]
    if not isinstance(anim, dict):
        raise PatchError(f"Animation {ISS_TARGET_ANIM!r} is not a JSON object")
    count = _sort_keyframes_in_anim(anim)
    if count == 0:
        return False, raw, 0
    return True, _json_bytes(data), count


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(
                p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
            )
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_rs_asm(class_blobs: list[bytes], asm_dir: str | None) -> list[tuple[int, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="swarm_p2m_assets_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2mAssetsP3.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, blob in enumerate(class_blobs):
            p = tmp / f"{idx}.class"
            p.write_bytes(blob)
            cli.append(p.name)
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2mAssetsP3.java", *cli],
            capture_output=True,
            cwd=tmp,
        )
        if res.returncode != 0:
            raise PatchError(
                "ASM helper failed:\n"
                + res.stdout.decode("utf-8", "replace")
                + res.stderr.decode("utf-8", "replace")
            )
        tokens = res.stdout.decode("utf-8", "replace").split()
        if len(tokens) != len(class_blobs):
            raise PatchError(f"ASM helper returned {len(tokens)} statuses for {len(class_blobs)} classes")
        return [(int(tok), (tmp / f"{idx}.class").read_bytes()) for idx, tok in enumerate(tokens)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path} after {retries} attempts: {last_exc}")


def plan_jar(
    jar_path: Path, asm_dir: str | None
) -> tuple[dict[str, bytes], set[str], list[str]]:
    name = jar_path.name
    replacements: dict[str, bytes] = {}
    deletions: set[str] = set()
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate ZIP entries already present in {name}")
        for entry in names:
            if SIG_RE.match(entry):
                raise PatchError(f"Refusing to modify signed JAR {name} ({entry})")
        name_set = set(names)

        if name == CORE_JAR:
            if CORE_BLOCKS_ATLAS not in name_set:
                raise PatchError(f"Missing {CORE_BLOCKS_ATLAS} in {name} (run p2k first)")
            cur = zf.read(CORE_BLOCKS_ATLAS)
            parsed = json.loads(cur.decode("utf-8"))
            target_parsed = json.loads(CORE_BLOCKS_ATLAS_BYTES.decode("utf-8"))
            if parsed != target_parsed:
                replacements[CORE_BLOCKS_ATLAS] = CORE_BLOCKS_ATLAS_BYTES
                notes.append("alias blocks.json minecraft:entity/chest/normal -> oalgocraft:entity/chest_normal")

        if name == ART_JAR:
            if ART_MIMIC_MODEL not in name_set:
                raise PatchError(f"Missing {ART_MIMIC_MODEL} in {name}")
            cur = zf.read(ART_MIMIC_MODEL)
            model = json.loads(cur.decode("utf-8"))
            tex = model.get("textures")
            if not isinstance(tex, dict):
                raise PatchError(f"Missing textures object in {name}!{ART_MIMIC_MODEL}")
            changed_keys: list[str] = []
            for key in ("chest", "particle"):
                val = tex.get(key)
                if val == CHEST_OLD:
                    tex[key] = CHEST_ALIAS
                    changed_keys.append(key)
                elif val != CHEST_ALIAS:
                    raise PatchError(f"Unexpected textures.{key}={val!r} in {name}!{ART_MIMIC_MODEL}")
            if changed_keys:
                replacements[ART_MIMIC_MODEL] = _json_bytes(model)
                notes.append(f"mimic_spawn_egg.json textures.{','.join(changed_keys)} -> {CHEST_ALIAS}")

        if name == PNC_JAR:
            if PNC_PNG not in name_set:
                raise PatchError(f"Missing {PNC_PNG} in {name}")
            changed, rebuilt = repack_pnc_png(zf.read(PNC_PNG))
            if changed:
                replacements[PNC_PNG] = rebuilt
                notes.append(f"repack electrostatic_compressor.png ({len(rebuilt)} B)")

        for entry in DELETIONS.get(name, ()):
            if entry in name_set:
                deletions.add(entry)
                notes.append(f"delete {entry}")

        for entry, payload, required in ADDITIONS.get(name, ()):
            for req in required:
                if req not in name_set:
                    raise PatchError(f"Required target {req} missing in {name}")
            if entry not in name_set:
                replacements[entry] = payload
                notes.append(f"add {entry}")
            else:
                if json.loads(zf.read(entry).decode("utf-8")) != json.loads(payload.decode("utf-8")):
                    replacements[entry] = payload
                    notes.append(f"update {entry}")

        if name == ISS_JAR:
            for entry in ISS_CASTING_ANIMATIONS:
                if entry not in name_set:
                    raise PatchError(f"Missing {entry} in {name}")
                changed, updated, n_tracks = sort_casting_animations(zf.read(entry))
                if changed:
                    replacements[entry] = updated
                    notes.append(f"sort {n_tracks} keyframe tracks in {entry}")

        if name == RS_JAR:
            blobs = []
            for cls in RS_CLASSES:
                if cls not in name_set:
                    raise PatchError(f"Missing {cls} in {name}")
                blobs.append(zf.read(cls))
            results = run_rs_asm(blobs, asm_dir)
            for cls, (changed, out_bytes) in zip(RS_CLASSES, results):
                if changed:
                    replacements[cls] = out_bytes
                    notes.append(f"ASM aload 4 -> dup in {cls.rsplit('/', 1)[-1]}")

    return replacements, deletions, notes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes], deletions: set[str]) -> None:
    expected_meta: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    with tempfile.NamedTemporaryFile(
        dir=jar_path.parent, prefix=f".{jar_path.name}.", suffix=".tmp", delete=False
    ) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                ename = info.filename
                if ename in deletions:
                    continue
                if ename in seen:
                    raise PatchError(f"Duplicate entry {ename} in {jar_path.name}")
                seen.add(ename)
                data = replacements.get(ename, zin.read(ename))
                zi = zipfile.ZipInfo(ename, date_time=ENTRY_TIME if ename in replacements else info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if ename not in replacements:
                    zi.extra = info.extra
                if zi.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                if ename.endswith(".jar") and not info.is_dir():
                    nested_jars.append(ename)
            for ename, data in replacements.items():
                if ename in seen or ename in deletions:
                    continue
                seen.add(ename)
                zi = zipfile.ZipInfo(ename, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt entry {bad} after writing {jar_path.name}")
            infos = zchk.infolist()
            if len(infos) != len(expected_meta):
                raise PatchError(
                    f"Entry count mismatch in {jar_path.name}: {len(infos)} vs {len(expected_meta)}"
                )
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch on {jar_path.name}!{info.filename}")
            for nj in nested_jars:
                with zipfile.ZipFile(io.BytesIO(zchk.read(nj)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        raise PatchError(f"Corrupt nested jar entry {nj}!{nbad} in {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise PatchError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def emit_sources(core_resources_dir: str) -> int:
    root = Path(core_resources_dir)
    dst = root / CORE_BLOCKS_ATLAS
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_file() and dst.read_bytes() == CORE_BLOCKS_ATLAS_BYTES:
        print(f"OK   {dst}")
        return 0
    dst.write_bytes(CORE_BLOCKS_ATLAS_BYTES)
    print(f"WROTE {dst} ({len(CORE_BLOCKS_ATLAS_BYTES)} B)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2m P3 asset/RS/GeckoLib patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to patch.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to check.")
    group.add_argument("--emit-sources", metavar="CORE_RESOURCES_DIR", help="Mirror blocks.json into oalgocraft-core.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        if args.emit_sources:
            return emit_sources(args.emit_sources)
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise PatchError("No matching target jars found")
        pending = 0
        for jar in targets:
            replacements, deletions, notes = plan_jar(jar, args.asm_dir)
            if not replacements and not deletions:
                print(f"OK   {jar.name}")
                continue
            if apply_mode:
                rewrite_jar(jar, replacements, deletions)
                print(f"FIX  {jar.name}: {'; '.join(notes)}")
            else:
                pending += 1
                print(f"NEED {jar.name}: {'; '.join(notes)}")
        return 1 if (not apply_mode and pending > 0) else 0
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
