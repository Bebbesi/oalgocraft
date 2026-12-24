#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + JSON worldgen patcher for arphex-26.4.jar (#3310/#3311/#3313).

Fixes all 5 verified root causes of arphex:the_crawling worldgen stall / FallingBlockEntity explosion:
1. Data: base_layer_plague & offset_base_layer_plague replace black_concrete_powder -> black_concrete
   (eliminates massive FallingBlockEntity avalanches in cave ceilings).
2. Data: dimension/the_crawling.json replaces minecraft:block result_state gravel -> tuff and
   sand -> sandstone (preserves noise: minecraft:gravel; eliminates cave overhang avalanches).
3. Data: caps extreme placed_feature counts in arphex:the_crawling biomes (e.g. 256 -> 32
   netherrack_replace_blobs, 200/100 -> 40/24 ores, 100/80/50/40/30 -> 10..20 StructureFeatures).
4. ASM: ArphexJigsawOnTickUpdateProcedure changes all 10 StructureTemplate.placeInWorld(..., 3)
   flags from ICONST_3 to BIPUSH 18 (UPDATE_CLIENTS | UPDATE_KNOWN_SHAPE), eliminating synchronous
   neighbor-update cascades during multi-chunk dungeon placement.
5. ASM: StructureFillBlockOnTickUpdateProcedure changes both setBlock(..., 3) -> ICONST_2 and
   adds a LevelAccessor.hasChunk(Mth.floor(x) >> 4, Mth.floor(z) >> 4) guard.
6. ASM: DungeonTriggerOnEntityTickUpdateProcedure guards execute() with entity.tickCount == 1 so
   ArphexMod.queueServerWork(2000, discard) + scheduleTick does not leak 2,000 TickTasks per entity.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes, preserves
META-INF/jarjar/*.jar as ZIP_STORED, and verifies every patched class via ASM BasicVerifier
and javap -p -c -v.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

PLACED_FEATURE_CAPS: dict[str, int] = {
    "data/arphex/worldgen/placed_feature/desert_layer.json": 32,
    "data/arphex/worldgen/placed_feature/offset_desert_layer.json": 32,
    "data/arphex/worldgen/placed_feature/ore_feature.json": 40,
    "data/arphex/worldgen/placed_feature/ore_everywhere.json": 24,
    "data/arphex/worldgen/placed_feature/scorch_feature.json": 24,
    "data/arphex/worldgen/placed_feature/medium_web.json": 20,
    "data/arphex/worldgen/placed_feature/medium_web_low.json": 20,
    "data/arphex/worldgen/placed_feature/hang_egg.json": 16,
    "data/arphex/worldgen/placed_feature/hang_web_small.json": 16,
    "data/arphex/worldgen/placed_feature/mysterious_cube.json": 16,
    "data/arphex/worldgen/placed_feature/cave_collapse.json": 16,
    "data/arphex/worldgen/placed_feature/cryptic_two.json": 12,
    "data/arphex/worldgen/placed_feature/hang_large_lush.json": 12,
    "data/arphex/worldgen/placed_feature/web_ball.json": 12,
    "data/arphex/worldgen/placed_feature/huge_web.json": 10,
    "data/arphex/worldgen/placed_feature/long_web.json": 10,
    "data/arphex/worldgen/placed_feature/cryptic_four.json": 10,
    "data/arphex/worldgen/placed_feature/cryptic_five.json": 10,
    "data/arphex/worldgen/placed_feature/hang_web.json": 10,
}

PLAGUE_FEATURES = (
    "data/arphex/worldgen/feature/base_layer_plague.json",
    "data/arphex/worldgen/feature/offset_base_layer_plague.json",
)

DIMENSION_JSON = "data/arphex/dimension/the_crawling.json"

ASM_TARGET_CLASSES = (
    "net/arphex/procedures/ArphexJigsawOnTickUpdateProcedure.class",
    "net/arphex/procedures/StructureFillBlockOnTickUpdateProcedure.class",
    "net/arphex/procedures/DungeonTriggerOnEntityTickUpdateProcedure.class",
)

JAVA_ASM_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;

public final class ArphexCrawlingWorldgenPatcher implements Opcodes {
    private static final String JIGSAW_CLASS = "net/arphex/procedures/ArphexJigsawOnTickUpdateProcedure.class";
    private static final String FILL_CLASS = "net/arphex/procedures/StructureFillBlockOnTickUpdateProcedure.class";
    private static final String TRIGGER_CLASS = "net/arphex/procedures/DungeonTriggerOnEntityTickUpdateProcedure.class";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: ArphexCrawlingWorldgenPatcher <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int changed = 0;
        changed += patchJigsaw(mode, inDir, outDir);
        changed += patchFill(mode, inDir, outDir);
        changed += patchTrigger(mode, inDir, outDir);
        System.out.println("ASM_TOTAL_CHANGED=" + changed);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                continue;
            }
            analyzer.analyze(verifyNode.name, mn);
        }
        return out;
    }

    private static int patchJigsaw(String mode, Path inDir, Path outDir) throws Exception {
        Path src = inDir.resolve(JIGSAW_CLASS);
        if (!Files.exists(src)) {
            throw new IllegalStateException("Missing " + JIGSAW_CLASS);
        }
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(src)).accept(cn, 0);
        int pending = 0;
        int alreadyPatched = 0;
        for (MethodNode mn : cn.methods) {
            if (!"execute".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode m
                        && m.getOpcode() == INVOKEVIRTUAL
                        && "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate".equals(m.owner)
                        && "placeInWorld".equals(m.name)) {
                    AbstractInsnNode prev = prevReal(m);
                    if (prev != null && prev.getOpcode() == ICONST_3) {
                        pending++;
                        if ("apply".equals(mode)) {
                            mn.instructions.set(prev, new IntInsnNode(BIPUSH, 18));
                        }
                    } else if (prev instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 18) {
                        alreadyPatched++;
                    }
                }
            }
        }
        System.out.println("ASM_JIGSAW pending=" + pending + " already=" + alreadyPatched);
        if (pending == 0 && alreadyPatched == 0) {
            throw new IllegalStateException("No placeInWorld sites matched in " + JIGSAW_CLASS);
        }
        if ("apply".equals(mode) && pending > 0) {
            Path dst = outDir.resolve(JIGSAW_CLASS);
            Files.createDirectories(dst.getParent());
            Files.write(dst, writeAndVerify(cn));
        }
        return pending;
    }

    private static int patchFill(String mode, Path inDir, Path outDir) throws Exception {
        Path src = inDir.resolve(FILL_CLASS);
        if (!Files.exists(src)) {
            throw new IllegalStateException("Missing " + FILL_CLASS);
        }
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(src)).accept(cn, 0);
        int pendingFlags = 0;
        int alreadyFlags = 0;
        boolean hasChunkGuard = false;
        boolean needChunkGuard = false;

        for (MethodNode mn : cn.methods) {
            if (!"execute".equals(mn.name) || !"(Lnet/minecraft/world/level/LevelAccessor;DDD)V".equals(mn.desc)) {
                continue;
            }
            JumpInsnNode clientJump = null;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode m && "hasChunk".equals(m.name)) {
                    hasChunkGuard = true;
                }
                if (insn instanceof MethodInsnNode m
                        && m.getOpcode() == INVOKEINTERFACE
                        && "net/minecraft/world/level/LevelAccessor".equals(m.owner)
                        && "isClientSide".equals(m.name)) {
                    AbstractInsnNode next = insn.getNext();
                    if (next instanceof JumpInsnNode j && j.getOpcode() == IFNE) {
                        clientJump = j;
                    }
                }
                if (insn instanceof MethodInsnNode m
                        && m.getOpcode() == INVOKEINTERFACE
                        && "net/minecraft/world/level/LevelAccessor".equals(m.owner)
                        && "setBlock".equals(m.name)) {
                    AbstractInsnNode prev = prevReal(m);
                    if (prev != null && prev.getOpcode() == ICONST_3) {
                        pendingFlags++;
                        if ("apply".equals(mode)) {
                            mn.instructions.set(prev, new InsnNode(ICONST_2));
                        }
                    } else if (prev != null && prev.getOpcode() == ICONST_2) {
                        alreadyFlags++;
                    }
                }
            }
            if (!hasChunkGuard) {
                if (clientJump == null) {
                    throw new IllegalStateException("Missing isClientSide IFNE jump in " + FILL_CLASS);
                }
                needChunkGuard = true;
                if ("apply".equals(mode)) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(ALOAD, 0));
                    guard.add(new VarInsnNode(DLOAD, 1));
                    guard.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
                    guard.add(new InsnNode(ICONST_4));
                    guard.add(new InsnNode(ISHR));
                    guard.add(new VarInsnNode(DLOAD, 5));
                    guard.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
                    guard.add(new InsnNode(ICONST_4));
                    guard.add(new InsnNode(ISHR));
                    guard.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "hasChunk", "(II)Z", true));
                    guard.add(new JumpInsnNode(IFEQ, clientJump.label));
                    mn.instructions.insert(clientJump, guard);
                }
            }
        }
        int pending = pendingFlags + (needChunkGuard ? 1 : 0);
        System.out.println("ASM_FILL pendingFlags=" + pendingFlags + " alreadyFlags=" + alreadyFlags + " hasChunkGuard=" + hasChunkGuard);
        if (pendingFlags == 0 && alreadyFlags == 0) {
            throw new IllegalStateException("No setBlock sites matched in " + FILL_CLASS);
        }
        if ("apply".equals(mode) && pending > 0) {
            Path dst = outDir.resolve(FILL_CLASS);
            Files.createDirectories(dst.getParent());
            Files.write(dst, writeAndVerify(cn));
        }
        return pending;
    }

    private static int patchTrigger(String mode, Path inDir, Path outDir) throws Exception {
        Path src = inDir.resolve(TRIGGER_CLASS);
        if (!Files.exists(src)) {
            throw new IllegalStateException("Missing " + TRIGGER_CLASS);
        }
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(src)).accept(cn, 0);
        boolean already = false;
        int pending = 0;

        for (MethodNode mn : cn.methods) {
            if (!"execute".equals(mn.name)
                    || !"(Lnet/minecraft/world/level/LevelAccessor;DDDLnet/minecraft/world/entity/Entity;)V".equals(mn.desc)) {
                continue;
            }
            JumpInsnNode nonNullJump = null;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode f
                        && f.getOpcode() == GETFIELD
                        && "net/minecraft/world/entity/Entity".equals(f.owner)
                        && "tickCount".equals(f.name)) {
                    already = true;
                }
                if (nonNullJump == null && insn instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) {
                    nonNullJump = j;
                }
            }
            if (!already) {
                if (nonNullJump == null) {
                    throw new IllegalStateException("Missing IFNONNULL guard in " + TRIGGER_CLASS);
                }
                pending = 1;
                if ("apply".equals(mode)) {
                    // Find insertion point right after the FrameNode following nonNullJump.label
                    AbstractInsnNode anchor = nonNullJump.label;
                    while (anchor.getNext() != null
                            && (anchor.getNext() instanceof FrameNode || anchor.getNext() instanceof LineNumberNode)) {
                        anchor = anchor.getNext();
                    }
                    LabelNode continueLabel = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(ALOAD, 7));
                    guard.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/Entity", "tickCount", "I"));
                    guard.add(new InsnNode(ICONST_1));
                    guard.add(new JumpInsnNode(IF_ICMPEQ, continueLabel));
                    guard.add(new InsnNode(RETURN));
                    guard.add(continueLabel);
                    guard.add(new FrameNode(F_SAME, 0, null, 0, null));
                    mn.instructions.insert(anchor, guard);
                }
            }
        }
        System.out.println("ASM_TRIGGER pending=" + pending + " already=" + already);
        if ("apply".equals(mode) && pending > 0) {
            Path dst = outDir.resolve(TRIGGER_CLASS);
            Files.createDirectories(dst.getParent());
            Files.write(dst, writeAndVerify(cn));
        }
        return pending;
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_classpath(asm_dir: Path) -> str:
    jars: list[str] = []
    for name in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        matches = sorted(asm_dir.glob(f"{name}/9.*/{name}-9.*.jar"))
        if not matches:
            raise FileNotFoundError(f"Could not find OW2 ASM 9.x jar for {name} under {asm_dir}")
        jars.append(str(matches[-1]))
    return os.pathsep.join(jars)


def transform_dimension_json(obj: object) -> int:
    changed = 0
    if isinstance(obj, dict):
        if obj.get("type") == "minecraft:block":
            rs = obj.get("result_state")
            if rs == "minecraft:gravel":
                obj["result_state"] = "minecraft:tuff"
                changed += 1
            elif rs == "minecraft:sand":
                obj["result_state"] = "minecraft:sandstone"
                changed += 1
        for v in obj.values():
            changed += transform_dimension_json(v)
    elif isinstance(obj, list):
        for v in obj:
            changed += transform_dimension_json(v)
    return changed


def transform_json_entries(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], dict[str, int]]:
    updates: dict[str, bytes] = {}
    stats = {"plague": 0, "dimension_blocks": 0, "placed_features": 0}
    names = set(zf.namelist())

    for p in PLAGUE_FEATURES:
        if p not in names:
            raise KeyError(f"Missing expected entry {p}")
        data = json.loads(zf.read(p).decode("utf-8"))
        st = data.get("state")
        if isinstance(st, dict) and st.get("id") == "minecraft:black_concrete_powder":
            st["id"] = "minecraft:black_concrete"
            updates[p] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
            stats["plague"] += 1

    if DIMENSION_JSON not in names:
        raise KeyError(f"Missing expected entry {DIMENSION_JSON}")
    dim = json.loads(zf.read(DIMENSION_JSON).decode("utf-8"))
    dim_changes = transform_dimension_json(dim)
    if dim_changes > 0:
        updates[DIMENSION_JSON] = (json.dumps(dim, indent=2) + "\n").encode("utf-8")
        stats["dimension_blocks"] = dim_changes

    for p, cap in PLACED_FEATURE_CAPS.items():
        if p not in names:
            raise KeyError(f"Missing expected entry {p}")
        pf = json.loads(zf.read(p).decode("utf-8"))
        changed = False
        for placement in pf.get("placement", []):
            if placement.get("type") in ("minecraft:count", "count"):
                cnt = placement.get("count")
                if isinstance(cnt, int) and cnt > cap:
                    placement["count"] = cap
                    changed = True
        if changed:
            updates[p] = (json.dumps(pf, indent=2) + "\n").encode("utf-8")
            stats["placed_features"] += 1

    return updates, stats


def run_asm_tool(mode: str, zf: zipfile.ZipFile, asm_cp: str, jdk_bin: Path) -> tuple[dict[str, bytes], int]:
    javac = str(jdk_bin / "javac.exe")
    java = str(jdk_bin / "java.exe")
    javap = str(jdk_bin / "javap.exe")
    with tempfile.TemporaryDirectory(prefix="arphex_wg_asm_") as td:
        tmp = Path(td)
        src_java = tmp / "ArphexCrawlingWorldgenPatcher.java"
        src_java.write_text(JAVA_ASM_PATCHER, encoding="utf-8")
        classes_dir = tmp / "classes"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        classes_dir.mkdir()
        in_dir.mkdir()
        out_dir.mkdir()

        for rel in ASM_TARGET_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

        subprocess.run([javac, "-cp", asm_cp, "-d", str(classes_dir), str(src_java)], check=True)
        run_cp = f"{classes_dir}{os.pathsep}{asm_cp}"
        proc = subprocess.run(
            [java, "-cp", run_cp, "ArphexCrawlingWorldgenPatcher", mode, str(in_dir), str(out_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
        print(proc.stdout.strip())
        asm_changed = 0
        for line in proc.stdout.splitlines():
            if line.startswith("ASM_TOTAL_CHANGED="):
                asm_changed = int(line.split("=", 1)[1])

        updates: dict[str, bytes] = {}
        if mode == "apply":
            for rel in ASM_TARGET_CLASSES:
                patched_path = out_dir / rel
                if patched_path.exists():
                    # Verify with javap -p -c -v
                    cls_name = rel[:-6].replace("/", ".")
                    jp = subprocess.run(
                        [javap, "-cp", str(out_dir), "-p", "-c", "-v", cls_name],
                        capture_output=True,
                        text=True,
                    )
                    if jp.returncode != 0 or "Error:" in jp.stdout or "Error:" in jp.stderr:
                        raise RuntimeError(f"javap verification failed for {cls_name}: {jp.stderr}\n{jp.stdout[:500]}")
                    updates[rel] = patched_path.read_bytes()
        return updates, asm_changed


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            name = info.filename
            data = updates.get(name, zin.read(name))
            out_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
            is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
            out_info.compress_type = zipfile.ZIP_STORED if (is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            out_info.external_attr = info.external_attr
            zout.writestr(out_info, data)
    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
    os.replace(tmp_jar, jar_path)


def process_jar(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with zipfile.ZipFile(jar_path, "r") as zf:
        json_updates, json_stats = transform_json_entries(zf)
        asm_updates, asm_changed = run_asm_tool(mode, zf, asm_cp, jdk_bin)

    total_pending = len(json_updates) + asm_changed
    print(f"JSON_STATS={json_stats} JSON_FILES={len(json_updates)} ASM_PENDING={asm_changed}")
    if mode == "apply" and (json_updates or asm_updates):
        merged = {**json_updates, **asm_updates}
        rewrite_jar(jar_path, merged)
        print(f"APPLIED {len(merged)} entries to {jar_path} (sha256={sha256_file(jar_path)})")
    elif mode == "apply":
        print(f"NO-OP (already patched): {jar_path} (sha256={sha256_file(jar_path)})")
    return total_pending


def run_self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> None:
    print("=== SELF-TEST (IDEM + DET + NEG + testzip) ===")
    with tempfile.TemporaryDirectory(prefix="arphex_wg_selftest_") as td:
        tmp = Path(td)
        copy1 = tmp / "arphex1.jar"
        copy2 = tmp / "arphex2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        # 1. Pre-check & apply copy1
        p1 = process_jar(copy1, "apply", asm_dir, jdk_bin)
        h1 = sha256_file(copy1)
        # 2. Idempotency: second check & apply must be 0 pending & byte-identical
        p_idem_chk = process_jar(copy1, "check", asm_dir, jdk_bin)
        p_idem_app = process_jar(copy1, "apply", asm_dir, jdk_bin)
        h1_idem = sha256_file(copy1)
        assert p_idem_chk == 0 and p_idem_app == 0, f"IDEM failed: chk={p_idem_chk}, app={p_idem_app}"
        assert h1 == h1_idem, f"IDEM hash mismatch: {h1} != {h1_idem}"

        # 3. Determinism: patching copy2 must yield identical SHA-256
        process_jar(copy2, "apply", asm_dir, jdk_bin)
        h2 = sha256_file(copy2)
        assert h1 == h2, f"DET hash mismatch: {h1} != {h2}"

        # 4. testzip=None
        with zipfile.ZipFile(copy1, "r") as zf:
            assert zf.testzip() is None, "testzip failed"
            # Verify noise: minecraft:gravel was preserved
            dim_txt = zf.read(DIMENSION_JSON).decode("utf-8")
            assert '"noise": "minecraft:gravel"' in dim_txt, "noise: minecraft:gravel lost!"
            assert '"result_state": "minecraft:gravel"' not in dim_txt, "result_state gravel still present!"
            assert '"result_state": "minecraft:sand"' not in dim_txt, "result_state sand still present!"

        # 5. Negative test: missing required entry fails cleanly
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zneg:
            zneg.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        try:
            process_jar(neg_jar, "check", asm_dir, jdk_bin)
            raise AssertionError("NEG test did not fail on empty jar!")
        except KeyError:
            print("NEG=PASS (empty jar rejected cleanly)")

        print(f"SELF-TEST PASS: pre_pending={p1} IDEM=PASS DET=PASS ({h1[:16]}) NEG=PASS testzip=None")


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch arphex-26.4.jar crawling dimension worldgen & procedures")
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        run_self_test(args.jar, args.asm_dir, args.jdk_bin)
        return 0
    mode = "check" if args.check else "apply"
    pending = process_jar(args.jar, mode, args.asm_dir, args.jdk_bin)
    if args.check:
        print(f"CHECK_RESULT={'NEEDS_PATCH' if pending > 0 else 'CLEAN'} (pending={pending})")
        return 1 if pending > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
