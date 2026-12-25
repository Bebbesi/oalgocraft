#!/usr/bin/env python3
"""Deterministic, idempotent ZIP + NBT + ASM patcher for Worldgen-Suite-26.4.jar.

Fixes (Wave 3 Slice 26):
  1. Restores broken crimson_curse overrides of vanilla MC 26.4 spawn egg models
     (assets/minecraft/models/item/{allay_spawn_egg,ghast_spawn_egg}.json),
     which referenced removed pre-1.21.5 textures minecraft:item/spawn_egg{,_overlay}.
  2. Ensures assets/minecraft/atlases/items.json defines all 7 minecraft:single
     aliases (minecraft:block/* -> minecraft:item/cc_block/*) originally added
     by patch_swarm_v18_atlas_dedup_and_cross_atlas_26_4.py, and rewrites the
     5 crimson_curse models (including vanilla fallback
     assets/minecraft/models/item/mace.json, plus models referenced by
     minecraft:allay_spawn_egg and minecraft:ghast_spawn_egg) from
     minecraft:block/* -> minecraft:item/cc_block/* so every texture in those
     item models stays on the items.png atlas (fixes IllegalStateException:
     Multiple atlases used in model, expected items.png, got blocks.png).
  3. Copies assets/minecraft/textures/item/cc/particles/bloodlink_power.png to
     assets/crimson_curse/textures/particle/bloodlink_power.png so
     assets/minecraft/particles/bloodlink_power.json resolves cleanly.
  4. Fixes 4 bloxysstructures spawn egg models using removed MC 26.4 parent
     minecraft:item/template_spawn_egg (igris, igris_shockwave,
     purple_lightning_shockwave, runic_circle_visual).
  5. Copies 3 ONLY_PLURAL vanilla block tags from data/minecraft/tags/blocks/
     ({fences,logs,prevent_mob_spawning_inside}.json) to singular
     data/minecraft/tags/block/ so MC 26.4 loads them.
  6. Copies 2 misplaced structure explorer map tags from
     data/minecraft/tags/biome/worldgen/structure/{on_jungle_explorer_maps,on_treasure_maps}.json
     to data/minecraft/tags/worldgen/structure/.
  7. Updates legacy item id "minecraft:chain" -> "minecraft:iron_chain" inside
     supplementaries:pulley_block NBT in 2 dungeons_arise structure templates
     (bandit_village_house_7.nbt, keep_kayra_main_0.nbt).
  8. Fixes integrated_api/utils/AsyncLocator: marks locating threads daemon and
     guards against null locatingExecutorService in locate() after shutdown.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_jars, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Worldgen-Suite-26.4.jar")
FIXED_DATE = (2026, 1, 1, 0, 0, 0)

SPAWN_EGG_RESTORE = {
    "assets/minecraft/models/item/allay_spawn_egg.json": json.dumps(
        {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/allay_spawn_egg"}},
        indent=2,
    ) + "\n",
    "assets/minecraft/models/item/ghast_spawn_egg.json": json.dumps(
        {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/ghast_spawn_egg"}},
        indent=2,
    ) + "\n",
}

CC_BLOCK_MODELS = [
    "assets/minecraft/models/item/mace.json",
    "assets/minecraft/models/crimson_curse/mace.json",
    "assets/minecraft/models/crimson_curse/crimson_repeller/inventory.json",
    "assets/minecraft/models/crimson_curse/crimson_repeller/main.json",
    "assets/minecraft/models/crimson_curse/flare_cannon.json",
]

ITEMS_ATLAS_PATH = "assets/minecraft/atlases/items.json"
CC_BLOCK_ALIASES: dict[str, str] = {
    "minecraft:block/blast_furnace_front": "minecraft:item/cc_block/blast_furnace_front",
    "minecraft:block/blast_furnace_front_on": "minecraft:item/cc_block/blast_furnace_front_on",
    "minecraft:block/blast_furnace_side": "minecraft:item/cc_block/blast_furnace_side",
    "minecraft:block/blast_furnace_top": "minecraft:item/cc_block/blast_furnace_top",
    "minecraft:block/cauldron_top": "minecraft:item/cc_block/cauldron_top",
    "minecraft:block/deepslate_tiles": "minecraft:item/cc_block/deepslate_tiles",
    "minecraft:block/heavy_core": "minecraft:item/cc_block/heavy_core",
}

PARTICLE_SRC = "assets/minecraft/textures/item/cc/particles/bloodlink_power.png"
PARTICLE_DST = "assets/crimson_curse/textures/particle/bloodlink_power.png"

BLOXYS_EGG_MAP = {
    "assets/bloxysstructures/models/item/igris_spawn_egg.json": "bloxysstructures:item/igris_dormant_spawn_egg_generated",
    "assets/bloxysstructures/models/item/igris_shockwave_spawn_egg.json": "bloxysstructures:item/igris_shadow_spawn_egg_generated",
    "assets/bloxysstructures/models/item/purple_lightning_shockwave_spawn_egg.json": "bloxysstructures:item/igris_shadow_spawn_egg_generated",
    "assets/bloxysstructures/models/item/runic_circle_visual_spawn_egg.json": "bloxysstructures:item/igris_shadow_spawn_egg_generated",
}

COPY_PAIRS = [
    ("data/minecraft/tags/blocks/fences.json", "data/minecraft/tags/block/fences.json"),
    ("data/minecraft/tags/blocks/logs.json", "data/minecraft/tags/block/logs.json"),
    ("data/minecraft/tags/blocks/prevent_mob_spawning_inside.json", "data/minecraft/tags/block/prevent_mob_spawning_inside.json"),
    ("data/minecraft/tags/biome/worldgen/structure/on_jungle_explorer_maps.json", "data/minecraft/tags/worldgen/structure/on_jungle_explorer_maps.json"),
    ("data/minecraft/tags/biome/worldgen/structure/on_treasure_maps.json", "data/minecraft/tags/worldgen/structure/on_treasure_maps.json"),
]

DA_CHAIN_NBTS = [
    "data/dungeons_arise/structure/bandit_village/bandit_village_house_7.nbt",
    "data/dungeons_arise/structure/keep_kayra/keep_kayra_main_0.nbt",
]

OLD_CHAIN_BYTES = b"\x08\x00\x02id\x00\x0fminecraft:chain\x01\x00\x05Count\x01\x00\x08\x00\x02id\x00\x1csupplementaries:pulley_block"
NEW_CHAIN_BYTES = b"\x08\x00\x02id\x00\x14minecraft:iron_chain\x01\x00\x05Count\x01\x00\x08\x00\x02id\x00\x1csupplementaries:pulley_block"

ASYNC_LOCATOR_CLS = "com/craisinlord/integrated_api/utils/AsyncLocator.class"
ASYNC_LOCATOR_TF_CLS = "com/craisinlord/integrated_api/utils/AsyncLocator$1.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice26Worldgen {
    static final String AL = "com/craisinlord/integrated_api/utils/AsyncLocator";
    static final String AL_TF = "com/craisinlord/integrated_api/utils/AsyncLocator$1";

    static byte[] verifyAndWrite(Path work, String outName, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
        }
        Files.write(work.resolve(outName), out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int pending = 0;
        int already = 0;

        // 1. AsyncLocator$1.newThread -> setDaemon(true)
        ClassNode tf = new ClassNode();
        new ClassReader(Files.readAllBytes(work.resolve("in_tf.class"))).accept(tf, ClassReader.EXPAND_FRAMES);
        MethodNode newThread = null;
        for (MethodNode m : tf.methods) {
            if (m.name.equals("newThread") && m.desc.equals("(Ljava/lang/Runnable;)Ljava/lang/Thread;")) {
                newThread = m;
                break;
            }
        }
        if (newThread == null) throw new IllegalStateException("Missing AsyncLocator$1.newThread");
        boolean hasDaemon = false;
        for (AbstractInsnNode n = newThread.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setDaemon".equals(mi.name) && "java/lang/Thread".equals(mi.owner)) {
                hasDaemon = true;
                break;
            }
        }
        if (hasDaemon) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n = newThread.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ARETURN) {
                        ret = n;
                        break;
                    }
                }
                if (ret == null) throw new IllegalStateException("Missing ARETURN in newThread");
                InsnList ins = new InsnList();
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
                newThread.instructions.insertBefore(ret, ins);
                verifyAndWrite(work, "out_tf.class", tf);
            }
        }

        // 2. AsyncLocator.locate(*) -> null-guard locatingExecutorService (call setupExecutorService)
        ClassNode al = new ClassNode();
        new ClassReader(Files.readAllBytes(work.resolve("in_al.class"))).accept(al, ClassReader.EXPAND_FRAMES);
        boolean alChanged = false;
        for (MethodNode m : al.methods) {
            if (!m.name.equals("locate")) continue;
            boolean hasNullGuard = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && AL.equals(mi.owner) && "setupExecutorService".equals(mi.name)) {
                    hasNullGuard = true;
                    break;
                }
            }
            if (hasNullGuard) {
                already++;
            } else {
                pending++;
                if (!checkOnly) {
                    alChanged = true;
                    LabelNode ok = new LabelNode();
                    InsnList ins = new InsnList();
                    ins.add(new FieldInsnNode(Opcodes.GETSTATIC, AL, "locatingExecutorService", "Ljava/util/concurrent/ExecutorService;"));
                    ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AL, "setupExecutorService", "()V", false));
                    ins.add(ok);
                    // Parse method descriptor args for explicit frame
                    Type[] argTypes = Type.getArgumentTypes(m.desc);
                    Object[] locals = new Object[argTypes.length];
                    for (int i = 0; i < argTypes.length; i++) {
                        Type t = argTypes[i];
                        if (t.getSort() == Type.INT || t.getSort() == Type.BOOLEAN) locals[i] = Opcodes.INTEGER;
                        else locals[i] = t.getInternalName();
                    }
                    ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                    m.instructions.insert(ins);
                }
            }
        }
        if (!checkOnly && alChanged) {
            verifyAndWrite(work, "out_al.class", al);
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
    with tempfile.TemporaryDirectory(prefix="s26_wg_") as td:
        work = Path(td)
        src = work / "PatchSlice26Worldgen.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if ASYNC_LOCATOR_CLS not in names or ASYNC_LOCATOR_TF_CLS not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing AsyncLocator in {jar_path}")
            (work / "in_al.class").write_bytes(zf.read(ASYNC_LOCATOR_CLS))
            (work / "in_tf.class").write_bytes(zf.read(ASYNC_LOCATOR_TF_CLS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchSlice26Worldgen", mode, str(work)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSlice26Worldgen failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        kv = dict(tok.split("=") for tok in line.split()[1:])
        repl: dict[str, bytes] = {}
        if not check_only:
            if (work / "out_tf.class").exists():
                repl[ASYNC_LOCATOR_TF_CLS] = (work / "out_tf.class").read_bytes()
            if (work / "out_al.class").exists():
                repl[ASYNC_LOCATOR_CLS] = (work / "out_al.class").read_bytes()
        return int(kv["pending"]), int(kv["already"]), repl


def compute_zip_changes(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes], dict[str, bytes]]:
    pending = 0
    already = 0
    repl: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. Restore vanilla spawn egg models
        for path, wanted in SPAWN_EGG_RESTORE.items():
            if path not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {path}")
            cur = zf.read(path).decode("utf-8")
            if cur == wanted:
                already += 1
            else:
                pending += 1
                if not check_only:
                    repl[path] = wanted.encode("utf-8")

        # 2. Ensure crimson_curse items.json aliases exist and keep all 5 models on items.png atlas
        if ITEMS_ATLAS_PATH not in names:
            atlas_obj: dict = {"sources": []}
            atlas_exists = False
        else:
            atlas_obj = json.loads(zf.read(ITEMS_ATLAS_PATH).decode("utf-8"))
            atlas_exists = True
        sources = atlas_obj.setdefault("sources", [])
        present_aliases = {
            (s.get("resource"), s.get("sprite"))
            for s in sources
            if isinstance(s, dict) and s.get("type") == "minecraft:single"
        }
        missing_aliases = [
            {"type": "minecraft:single", "resource": res, "sprite": spr}
            for res, spr in sorted(CC_BLOCK_ALIASES.items())
            if (res, spr) not in present_aliases
        ]
        if missing_aliases:
            pending += 1
            if not check_only:
                sources.extend(missing_aliases)
                payload = (json.dumps(atlas_obj, indent=2) + "\n").encode("utf-8")
                if atlas_exists:
                    repl[ITEMS_ATLAS_PATH] = payload
                else:
                    adds[ITEMS_ATLAS_PATH] = payload
        else:
            already += 1

        for path in CC_BLOCK_MODELS:
            if path not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {path}")
            cur = zf.read(path).decode("utf-8")
            updated = cur
            for res, spr in CC_BLOCK_ALIASES.items():
                updated = updated.replace(f'"{res}"', f'"{spr}"')
            if updated != cur:
                json.loads(updated)
                pending += 1
                if not check_only:
                    repl[path] = updated.encode("utf-8")
            else:
                already += 1

        # 3. Particle bloodlink_power.png
        if PARTICLE_SRC not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {PARTICLE_SRC}")
        src_png = zf.read(PARTICLE_SRC)
        if PARTICLE_DST in names and zf.read(PARTICLE_DST) == src_png:
            already += 1
        else:
            pending += 1
            if not check_only:
                if PARTICLE_DST in names:
                    repl[PARTICLE_DST] = src_png
                else:
                    adds[PARTICLE_DST] = src_png

        # 4. Bloxys spawn egg models
        for path, tex in BLOXYS_EGG_MAP.items():
            if path not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {path}")
            wanted = json.dumps({"parent": "minecraft:item/generated", "textures": {"layer0": tex}}, indent=2) + "\n"
            cur = zf.read(path).decode("utf-8")
            if cur == wanted:
                already += 1
            else:
                pending += 1
                if not check_only:
                    repl[path] = wanted.encode("utf-8")

        # 5 & 6. Copy ONLY_PLURAL tags & misplaced map tags
        for src, dst in COPY_PAIRS:
            if src not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {src}")
            src_bytes = zf.read(src)
            if dst in names and zf.read(dst) == src_bytes:
                already += 1
            else:
                pending += 1
                if not check_only:
                    if dst in names:
                        repl[dst] = src_bytes
                    else:
                        adds[dst] = src_bytes

        # 7. Dungeons & Arise pulley_block legacy minecraft:chain -> minecraft:iron_chain
        for nbt_path in DA_CHAIN_NBTS:
            if nbt_path not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {nbt_path}")
            raw_gz = zf.read(nbt_path)
            raw = gzip.decompress(raw_gz)
            if OLD_CHAIN_BYTES in raw:
                pending += 1
                if not check_only:
                    updated = raw.replace(OLD_CHAIN_BYTES, NEW_CHAIN_BYTES)
                    repl[nbt_path] = gzip_deterministic(updated)
            elif NEW_CHAIN_BYTES in raw:
                already += 1
            else:
                raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected NBT content in {nbt_path}")

    return pending, already, repl, adds


def rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for fname in sorted(additions.keys()):
                    if fname in seen:
                        raise ValueError(f"Addition already exists: {fname}")
                    seen.add(fname)
                    out_info = zipfile.ZipInfo(fname, date_time=FIXED_DATE)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, additions[fname])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError("DUPLICATE_ENTRIES in output jar")
            if zchk.testzip() is not None:
                raise RuntimeError("CORRUPT_ZIP in output jar")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jars/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise RuntimeError(f"BAD_JIJ compression: {info.filename}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s26_wg_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        neg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        p0a, _, _ = run_asm(t1, True)
        p0b, _, _, _ = compute_zip_changes(t1, True)
        r0 = p0a + p0b

        _, _, ra1 = run_asm(t1, False)
        _, _, rb1, ad1 = compute_zip_changes(t1, False)
        repl1 = {**ra1, **rb1}
        if repl1 or ad1:
            rewrite_jar_with_additions(t1, repl1, ad1)
        verify_zip_integrity(t1)
        sha1 = sha256_file(t1)

        p1a, _, _ = run_asm(t1, True)
        p1b, _, _, _ = compute_zip_changes(t1, True)
        chk = p1a + p1b

        _, _, ra2 = run_asm(t1, False)
        _, _, rb2, ad2 = compute_zip_changes(t1, False)
        r2 = len(ra2) + len(rb2) + len(ad2)
        sha_idem = sha256_file(t1)

        _, _, ra_b = run_asm(t2, False)
        _, _, rb_b, ad_b = compute_zip_changes(t2, False)
        repl2 = {**ra_b, **rb_b}
        if repl2 or ad_b:
            rewrite_jar_with_additions(t2, repl2, ad_b)
        sha2 = sha256_file(t2)

        neg_ok = False
        try:
            compute_zip_changes(neg, True)
        except Exception:
            neg_ok = True

        idem = (sha1 == sha_idem) and (r2 == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST r0={r0} r1={len(repl1)+len(ad1)} chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups=0 bad_jij=[] sha={sha1}")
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
        pb, ab, _, _ = compute_zip_changes(jar_path, True)
        print(f"CHECK pending={pa + pb} already={aa + ab}")
        return 0 if (pa + pb) == 0 else 1
    if args.apply:
        _, _, ra = run_asm(jar_path, False)
        _, _, rb, ad = compute_zip_changes(jar_path, False)
        repl = {**ra, **rb}
        if repl or ad:
            rewrite_jar_with_additions(jar_path, repl, ad)
        verify_zip_integrity(jar_path)
        print(f"APPLY updated={len(repl)} added={len(ad)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
