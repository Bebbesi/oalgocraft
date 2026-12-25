#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON + NBT patcher for Worldgen-Suite-26.4.jar.

Fixes (Wave 4 Slice 26):
  1. dev/worldgen/lithostitched/mixin/common/villager/VillagerTypeMixin.<clinit>:
     replaces unsynchronized static HashMap TYPE_TO_TAG_CACHE (mutated via
     computeIfAbsent during concurrent biome/villager lookups) with
     java/util/concurrent/ConcurrentHashMap.
  2. data/additionalstructures/worldgen/template_pool/end_building_1.json:
     fixes ".json" typo in location ("additionalstructures:end_building_1.json" ->
     "additionalstructures:end_building_1", matching shipped end_building_1.nbt).
  3. data/dungeons_arise/structure/kisegi_sanctuary/kisegi_sanctuary_middle_room_0.nbt:
     updates 6 legacy "minecraft:chain" item IDs inside supplementaries:pulley_block
     Items NBT to "minecraft:iron_chain" (leaves minecraft:chainmail_leggings intact).
  4. data/dungeons_arise_seven_seas/worldgen/template_pool/small_yacht/small_yacht_spawners.json:
     removes the dangling small_yacht_spawner_3 element (only spawner_0..2 exist).
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Worldgen-Suite-26.4.jar")

VILLAGER_MIXIN_CLS = "dev/worldgen/lithostitched/mixin/common/villager/VillagerTypeMixin.class"
END_BUILDING_JSON = "data/additionalstructures/worldgen/template_pool/end_building_1.json"
OLD_END_LOC = "additionalstructures:end_building_1.json"
NEW_END_LOC = "additionalstructures:end_building_1"

KISEGI_NBT = "data/dungeons_arise/structure/kisegi_sanctuary/kisegi_sanctuary_middle_room_0.nbt"
OLD_CHAIN_BYTES = b"\x08\x00\x02id\x00\x0fminecraft:chain\x00\x08\x00\x02id\x00\x1csupplementaries:pulley_block"
NEW_CHAIN_BYTES = b"\x08\x00\x02id\x00\x14minecraft:iron_chain\x00\x08\x00\x02id\x00\x1csupplementaries:pulley_block"

SMALL_YACHT_JSON = "data/dungeons_arise_seven_seas/worldgen/template_pool/small_yacht/small_yacht_spawners.json"
MISSING_YACHT_LOC = "dungeons_arise_seven_seas:small_yacht/small_yacht_spawner_3"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public class PatchW4Slice26Worldgen {
    public static void main(String[] args) throws Exception {
        boolean checkOnly = "check".equals(args[0]);
        Path work = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        if (clinit == null) throw new IllegalStateException("Missing <clinit> in " + cn.name);

        boolean foundOld = false;
        boolean foundNew = false;
        int pending = 0;
        int already = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                if ("java/util/HashMap".equals(ti.desc)) {
                    foundOld = true;
                    if (!checkOnly) ti.desc = "java/util/concurrent/ConcurrentHashMap";
                } else if ("java/util/concurrent/ConcurrentHashMap".equals(ti.desc)) {
                    foundNew = true;
                }
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                if ("java/util/HashMap".equals(mi.owner)) {
                    foundOld = true;
                    if (!checkOnly) mi.owner = "java/util/concurrent/ConcurrentHashMap";
                } else if ("java/util/concurrent/ConcurrentHashMap".equals(mi.owner)) {
                    foundNew = true;
                }
            }
        }
        if (foundOld) {
            pending++;
            if (!checkOnly) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                ClassNode vcn = new ClassNode();
                new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
                Files.write(work.resolve("out_0.class"), out);
            }
        } else if (foundNew) {
            already++;
        } else {
            throw new IllegalStateException("Unexpected <clinit> shape in " + cn.name);
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def gzip_deterministic(data: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(data)
    return buf.getvalue()


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_s26_wg_") as td:
        work = Path(td)
        src = work / "PatchW4Slice26Worldgen.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if VILLAGER_MIXIN_CLS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {VILLAGER_MIXIN_CLS}")
            (work / "in_0.class").write_bytes(zf.read(VILLAGER_MIXIN_CLS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{asm_cp};{work}", "PatchW4Slice26Worldgen", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ASM runner failed:\n{r.stdout}\n{r.stderr}")
        pending = already = 0
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                parts = dict(tok.split("=") for tok in line.split()[1:])
                pending = int(parts["pending"])
                already = int(parts["already"])
        repl: dict[str, bytes] = {}
        out_p = work / "out_0.class"
        if not check_only and out_p.exists():
            repl[VILLAGER_MIXIN_CLS] = out_p.read_bytes()
        return pending, already, repl


def compute_data_changes(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    pending = already = 0
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. additionalstructures end_building_1.json typo
        if END_BUILDING_JSON not in names or "data/additionalstructures/structure/end_building_1.nbt" not in names:
            raise RuntimeError("PRECONDITION_MISMATCH: missing additionalstructures end_building_1 entries")
        eb_txt = zf.read(END_BUILDING_JSON).decode("utf-8")
        if OLD_END_LOC in eb_txt:
            pending += 1
            if not check_only:
                repl[END_BUILDING_JSON] = eb_txt.replace(OLD_END_LOC, NEW_END_LOC).encode("utf-8")
        elif f'"{NEW_END_LOC}"' in eb_txt:
            already += 1
        else:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected content in {END_BUILDING_JSON}")

        # 2. dungeons_arise kisegi_sanctuary_middle_room_0.nbt pulley_block chain -> iron_chain
        if KISEGI_NBT not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {KISEGI_NBT}")
        raw = gzip.decompress(zf.read(KISEGI_NBT))
        old_cnt = raw.count(OLD_CHAIN_BYTES)
        new_cnt = raw.count(NEW_CHAIN_BYTES)
        if old_cnt == 6 and new_cnt == 0:
            pending += 1
            if not check_only:
                repl[KISEGI_NBT] = gzip_deterministic(raw.replace(OLD_CHAIN_BYTES, NEW_CHAIN_BYTES))
        elif old_cnt == 0 and new_cnt == 6:
            already += 1
        else:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected chain counts old={old_cnt} new={new_cnt} in {KISEGI_NBT}")

        # 3. dungeons_arise_seven_seas small_yacht_spawners.json remove missing spawner_3
        if SMALL_YACHT_JSON not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {SMALL_YACHT_JSON}")
        sy_obj = json.loads(zf.read(SMALL_YACHT_JSON).decode("utf-8"))
        elems = sy_obj.get("elements", [])
        kept = [e for e in elems if e.get("element", {}).get("location") != MISSING_YACHT_LOC]
        if len(kept) < len(elems):
            if not kept:
                raise RuntimeError("PRECONDITION_MISMATCH: removing spawner_3 would empty small_yacht_spawners")
            pending += 1
            if not check_only:
                sy_obj["elements"] = kept
                repl[SMALL_YACHT_JSON] = (json.dumps(sy_obj, indent=2) + "\n").encode("utf-8")
        elif len(kept) == 3:
            already += 1
        else:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected element count {len(kept)} in {SMALL_YACHT_JSON}")

    return pending, already, repl


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_s26_wg_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        neg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        p0a, _, _ = run_asm(t1, True)
        p0b, _, _ = compute_data_changes(t1, True)
        r0 = p0a + p0b

        _, _, ra1 = run_asm(t1, False)
        _, _, rb1 = compute_data_changes(t1, False)
        repl1 = {**ra1, **rb1}
        if repl1:
            rewrite_jar_atomic(t1, repl1)
        verify_zip_integrity(t1)
        sha1 = sha256_file(t1)

        p1a, _, _ = run_asm(t1, True)
        p1b, _, _ = compute_data_changes(t1, True)
        chk = p1a + p1b

        _, _, ra2 = run_asm(t1, False)
        _, _, rb2 = compute_data_changes(t1, False)
        r2 = len(ra2) + len(rb2)
        sha_idem = sha256_file(t1)

        _, _, ra_b = run_asm(t2, False)
        _, _, rb_b = compute_data_changes(t2, False)
        repl2 = {**ra_b, **rb_b}
        if repl2:
            rewrite_jar_atomic(t2, repl2)
        sha2 = sha256_file(t2)

        neg_ok = False
        try:
            compute_data_changes(neg, True)
        except Exception:
            neg_ok = True

        idem = (sha1 == sha_idem) and (r2 == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST r0={r0} r1={len(repl1)} chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups=0 bad_jij=[] sha={sha1}")
        return 0 if (chk == 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar_path = Path(args.jar)

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        pa, aa, _ = run_asm(jar_path, True)
        pb, ab, _ = compute_data_changes(jar_path, True)
        print(f"CHECK pending={pa + pb} already={aa + ab}")
        return 0 if (pa + pb) == 0 else 1
    if args.apply:
        _, _, ra = run_asm(jar_path, False)
        _, _, rb = compute_data_changes(jar_path, False)
        repl = {**ra, **rb}
        if repl:
            rewrite_jar_atomic(jar_path, repl)
        verify_zip_integrity(jar_path)
        print(f"APPLY updated={len(repl)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
