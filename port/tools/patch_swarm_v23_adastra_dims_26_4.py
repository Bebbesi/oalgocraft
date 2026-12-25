#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x + datapack patcher for AdAstra-Suite-26.4.jar (#3619 / #3654):

1. `data/ad_astra/worldgen/template_pool/dungeon/moon/room.json`:
   Fixes missing NBT typo `ad_astra:dungeon/moon/library` -> `ad_astra:dungeon/moon/libary`
   (matching the shipped `data/ad_astra/structure/dungeon/moon/libary.nbt`).
2. `data/ad_astra/worldgen/template_pool/run_venus_bullet/side_venus_bullet_start.json`
   + `data/ad_astra/worldgen/structure_set/venus_bullet.json`:
   Disables the missing-NBT `ad_astra:venus_bullet` structure cleanly (`elements: []`
   and `placement.frequency: 0.0`) so Venus chunkgen never spawns empty structures or
   logs missing template warnings.
3. `earth/terrarium/adastra/mixins/common/LivingEntityMixin.adastra$travel(...)`:
   Fixes client default gravity fallback when `ClientData.getLocalData()` is null
   (`ldc 9.807f` -> `fconst_1`, because `PlanetData.gravity()` is normalized Earth-G,
   not m/s^2; previously applied 9.8x gravity on join/dimension switch).

Note: `data/ad_astra/worldgen/noise_settings/glacio.json` references
`material_rule: "ad_astra:glacio"`, which already emits `minecraft:deepslate` (`axis: y`)
below Y=0 (`vertical_gradient` 0..8), so Glacio deepslate ores already have targets.

Usage:
    python port/tools/patch_swarm_v23_adastra_dims_26_4.py --check [jar]
    python port/tools/patch_swarm_v23_adastra_dims_26_4.py --apply [jar]
    python port/tools/patch_swarm_v23_adastra_dims_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tool, is_signature_entry, sha256_file, write_zip_entry

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
MIXIN_CLASS = "earth/terrarium/adastra/mixins/common/LivingEntityMixin.class"
MOON_ROOM_POOL = "data/ad_astra/worldgen/template_pool/dungeon/moon/room.json"
VENUS_BULLET_POOL = "data/ad_astra/worldgen/template_pool/run_venus_bullet/side_venus_bullet_start.json"
VENUS_BULLET_SET = "data/ad_astra/worldgen/structure_set/venus_bullet.json"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAdAstraGravity {
    static final String OPTIONULL = "net/minecraft/Optionull";
    static final String FLOAT_CLS = "java/lang/Float";

    static boolean isApprox(float a, float b) {
        return Math.abs(a - b) < 1e-4f;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] inBytes = Files.readAllBytes(Path.of(args[1]));
        Path outPath = Path.of(args[2]);

        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("adastra$travel".equals(m.name)) {
                target = m;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("adastra$travel not found");

        int patchedCount = 0;
        int unpatchedCount = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && FLOAT_CLS.equals(mi.owner)
                && "valueOf".equals(mi.name)
                && "(F)Ljava/lang/Float;".equals(mi.desc)) {
                AbstractInsnNode next = mi.getNext();
                while (next != null && next.getOpcode() == -1) next = next.getNext();
                if (!(next instanceof MethodInsnNode opt
                    && opt.getOpcode() == Opcodes.INVOKESTATIC
                    && OPTIONULL.equals(opt.owner)
                    && "mapOrDefault".equals(opt.name))) {
                    continue;
                }
                AbstractInsnNode prev = mi.getPrevious();
                while (prev != null && prev.getOpcode() == -1) prev = prev.getPrevious();
                if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof Float f && isApprox(f, 9.807f)) {
                    unpatchedCount++;
                    if ("apply".equals(mode)) {
                        target.instructions.set(prev, new InsnNode(Opcodes.FCONST_1));
                    }
                } else if (prev != null && prev.getOpcode() == Opcodes.FCONST_1) {
                    patchedCount++;
                }
            }
        }

        if (unpatchedCount == 0 && patchedCount == 1) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (unpatchedCount != 1 || patchedCount != 0) {
            throw new IllegalStateException("Unexpected gravity fallback state unpatched=" + unpatchedCount + " patched=" + patchedCount);
        }
        if (!"apply".equals(mode)) {
            System.out.println("UNPATCHED");
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        ClassReader vr = new ClassReader(outBytes);
        vr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vn = new ClassNode();
        vr.accept(vn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vn.methods) {
            analyzer.analyze(vn.name, m);
        }

        Files.write(outPath, outBytes);
        System.out.println("PATCHED");
    }
}
"""


def _run_java_helper(mode: str, class_bytes: bytes) -> tuple[str, bytes | None]:
    asm_jars = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="ada_grav_asm_") as td:
        src = Path(td) / "PatchAdAstraGravity.java"
        cls_in = Path(td) / "in.class"
        cls_out = Path(td) / "out.class"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        cls_in.write_bytes(class_bytes)
        subprocess.run([str(javac), "-cp", cp, str(src)], check=True)
        proc = subprocess.run(
            [str(java), "-cp", cp + os.pathsep + td, "PatchAdAstraGravity", mode, str(cls_in), str(cls_out)],
            check=True,
            capture_output=True,
            text=True,
        )
        status = proc.stdout.strip().splitlines()[-1]
        return status, (cls_out.read_bytes() if cls_out.exists() else None)


def _transform_moon_room(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    elems = data.get("elements")
    if not isinstance(elems, list):
        raise ValueError(f"{MOON_ROOM_POOL}: missing elements list")
    changed = False
    found_libary = False
    for entry in elems:
        el = entry.get("element", {})
        loc = el.get("location")
        if loc == "ad_astra:dungeon/moon/library":
            el["location"] = "ad_astra:dungeon/moon/libary"
            changed = True
            found_libary = True
        elif loc == "ad_astra:dungeon/moon/libary":
            found_libary = True
    if not found_libary:
        raise ValueError(f"{MOON_ROOM_POOL}: neither library nor libary entry found")
    return ((json.dumps(data, indent=2) + "\n").encode("utf-8"), True) if changed else (raw, False)


def _transform_venus_pool(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    elems = data.get("elements")
    if not isinstance(elems, list):
        raise ValueError(f"{VENUS_BULLET_POOL}: missing elements list")
    if elems == []:
        return raw, False
    if not any(e.get("element", {}).get("location") == "ad_astra:venus_bullet" for e in elems):
        raise ValueError(f"{VENUS_BULLET_POOL}: unexpected elements {elems}")
    data["elements"] = []
    return (json.dumps(data, indent=2) + "\n").encode("utf-8"), True


def _transform_venus_set(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    placement = data.get("placement")
    if not isinstance(placement, dict):
        raise ValueError(f"{VENUS_BULLET_SET}: missing placement object")
    if placement.get("frequency") == 0.0:
        return raw, False
    placement["frequency"] = 0.0
    return (json.dumps(data, indent=2) + "\n").encode("utf-8"), True


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        cls_status, _ = _run_java_helper("check", z.read(MIXIN_CLASS))
        _, c1 = _transform_moon_room(z.read(MOON_ROOM_POOL))
        _, c2 = _transform_venus_pool(z.read(VENUS_BULLET_POOL))
        _, c3 = _transform_venus_set(z.read(VENUS_BULLET_SET))
        return cls_status == "ALREADY_PATCHED" and not (c1 or c2 or c3)


def apply_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        cls_status, new_cls = _run_java_helper("apply", z.read(MIXIN_CLASS))
        new_moon, c1 = _transform_moon_room(z.read(MOON_ROOM_POOL))
        new_vp, c2 = _transform_venus_pool(z.read(VENUS_BULLET_POOL))
        new_vs, c3 = _transform_venus_set(z.read(VENUS_BULLET_SET))
    replacements: dict[str, bytes] = {}
    if cls_status == "PATCHED":
        assert new_cls is not None
        replacements[MIXIN_CLASS] = new_cls
    if c1:
        replacements[MOON_ROOM_POOL] = new_moon
    if c2:
        replacements[VENUS_BULLET_POOL] = new_vp
    if c3:
        replacements[VENUS_BULLET_SET] = new_vs
    if not replacements:
        return False

    fd, tmp_name = tempfile.mkstemp(prefix="ada_dims_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                write_zip_entry(zout, info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"CRC error at {bad}")
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return True


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ada_dims_selftest_") as td:
        j1 = Path(td) / "a.jar"
        j2 = Path(td) / "b.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        apply_jar(j1)
        h1 = sha256_file(j1)
        changed_second = apply_jar(j1)
        h1_second = sha256_file(j1)
        idem = (not changed_second) and (h1 == h1_second)

        apply_jar(j2)
        h2 = sha256_file(j2)
        det = h1 == h2

        neg = False
        try:
            _transform_moon_room(b'{"elements":[]}')
        except ValueError:
            neg = True

        with zipfile.ZipFile(j1, "r") as z:
            tz = z.testzip()
            bad_jij = sum(
                1 for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            )

        ok = idem and det and neg and tz is None and bad_jij == 0 and check_jar(j1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} ok={ok}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", dest="jar_opt", type=Path, default=None)
    ap.add_argument("jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()
    jar_path = args.jar_opt or args.jar or DEFAULT_JAR

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        patched = check_jar(jar_path)
        print(f"CHECK {'PATCHED' if patched else 'UNPATCHED'}: {jar_path}")
        return 0 if patched else 1
    changed = apply_jar(jar_path)
    print(f"APPLY {'MODIFIED' if changed else 'ALREADY_PATCHED'}: {jar_path} SHA256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
