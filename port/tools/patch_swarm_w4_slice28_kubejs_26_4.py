#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for KubeJS-Suite-26.4.jar (MC 26.4).

Wave 4 Slice 28 fixes (preserves all prior KubeJS/Rhino/LootJS/BAT patches):
1. `com/almostreliable/lootjs/loot/condition/IsLightLevel#test(LootContext)`:
   Replaces `new BlockPos((int) origin.x, (int) origin.y, (int) origin.z)` (truncates
   toward zero, checking the wrong block at negative coordinates) with
   `BlockPos.containing((Position) origin)` (`Mth.floor`).
2. `com/almostreliable/lootjs/loot/condition/MatchBiome#test(LootContext)`:
   Replaces `new BlockPos((int) origin.x, (int) origin.y, (int) origin.z)` with
   `BlockPos.containing((Position) origin)`.
3. `com/almostreliable/lootjs/loot/condition/MatchStructure#test(LootContext)`:
   Replaces `new BlockPos((int) origin.x, (int) origin.y, (int) origin.z)` with
   `BlockPos.containing((Position) origin)`.
4. `dev/latvian/mods/kubejs/core/LevelKJS#kjs$spawnLightning(DDDZLnet/minecraft/server/level/ServerPlayer;)V`:
   Adds a null guard (`if (bolt == null) return;`) after `EntityTypes.LIGHTNING_BOLT.create(...)`
   before calling `bolt.snapTo(...)`, matching `LightningStrikeAction#apply` and `LevelKJS#spawnEntity`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_w4_slice28_kubejs_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_w4_slice28_kubejs_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_w4_slice28_kubejs_26_4.py --self-test <jar_or_dir>
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "KubeJS-Suite-26.4.jar"

TARGET_CLASSES = [
    "com/almostreliable/lootjs/loot/condition/IsLightLevel.class",
    "com/almostreliable/lootjs/loot/condition/MatchBiome.class",
    "com/almostreliable/lootjs/loot/condition/MatchStructure.class",
    "dev/latvian/mods/kubejs/core/LevelKJS.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class KubeJSSlice28W4Patcher {
    static final String IS_LIGHT_LEVEL = "com/almostreliable/lootjs/loot/condition/IsLightLevel";
    static final String MATCH_BIOME = "com/almostreliable/lootjs/loot/condition/MatchBiome";
    static final String MATCH_STRUCTURE = "com/almostreliable/lootjs/loot/condition/MatchStructure";
    static final String LEVEL_KJS = "dev/latvian/mods/kubejs/core/LevelKJS";

    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String POSITION = "net/minecraft/core/Position";
    static final String LOOT_CTX_DESC = "(Lnet/minecraft/world/level/storage/loot/LootContext;)Z";
    static final String LIGHTNING_DESC = "(DDDZLnet/minecraft/server/level/ServerPlayer;)V";
    static final String ENTITY_TYPE = "net/minecraft/world/entity/EntityType";
    static final String LIGHTNING_BOLT = "net/minecraft/world/entity/LightningBolt";

    static boolean isVecFieldD2I(AbstractInsnNode[] arr, int idx, int varIdx, String fieldName) {
        if (idx + 2 >= arr.length) return false;
        if (!(arr[idx] instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ALOAD || vi.var != varIdx) return false;
        if (!(arr[idx + 1] instanceof FieldInsnNode fi) || fi.getOpcode() != Opcodes.GETFIELD
                || !fi.owner.equals(VEC3) || !fi.name.equals(fieldName) || !fi.desc.equals("D")) return false;
        return arr[idx + 2].getOpcode() == Opcodes.D2I;
    }

    static boolean hasContaining(MethodNode mn) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(BLOCK_POS) && mi.name.equals("containing")
                    && mi.desc.equals("(L" + POSITION + ";)L" + BLOCK_POS + ";")) {
                return true;
            }
        }
        return false;
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() >= 0) out.add(insn);
        }
        return out;
    }

    static int patchBlockPosContaining(ClassNode cn, String expectedOwner) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("test") && mn.desc.equals(LOOT_CTX_DESC)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing test(LootContext)Z in " + expectedOwner);
        }
        if (hasContaining(target)) {
            return 0; // already patched
        }
        List<AbstractInsnNode> list = realInsns(target);
        AbstractInsnNode[] arr = list.toArray(new AbstractInsnNode[0]);
        for (int i = 0; i + 11 < arr.length; i++) {
            if (!(arr[i] instanceof TypeInsnNode ti) || ti.getOpcode() != Opcodes.NEW || !ti.desc.equals(BLOCK_POS)) continue;
            if (arr[i + 1].getOpcode() != Opcodes.DUP) continue;
            if (!(arr[i + 2] instanceof VarInsnNode viX) || viX.getOpcode() != Opcodes.ALOAD) continue;
            int v = viX.var;
            if (!isVecFieldD2I(arr, i + 2, v, "x")) continue;
            if (!isVecFieldD2I(arr, i + 5, v, "y")) continue;
            if (!isVecFieldD2I(arr, i + 8, v, "z")) continue;
            if (!(arr[i + 11] instanceof MethodInsnNode mi) || mi.getOpcode() != Opcodes.INVOKESPECIAL
                    || !mi.owner.equals(BLOCK_POS) || !mi.name.equals("<init>") || !mi.desc.equals("(III)V")) continue;

            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, v));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "containing",
                    "(L" + POSITION + ";)L" + BLOCK_POS + ";", false));
            target.instructions.insertBefore(arr[i], repl);
            for (int k = 0; k < 12; k++) {
                target.instructions.remove(arr[i + k]);
            }
            return 1;
        }
        throw new IllegalStateException("Expected new BlockPos((int)vec.x,(int)vec.y,(int)vec.z) not found in " + expectedOwner + ".test");
    }

    static boolean isLightningGuarded(MethodNode mn) {
        List<AbstractInsnNode> list = realInsns(mn);
        for (int i = 0; i + 2 < list.size(); i++) {
            if (list.get(i) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 9
                    && list.get(i + 1) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL
                    && list.get(i + 2).getOpcode() == Opcodes.RETURN) {
                return true;
            }
        }
        return false;
    }

    static int patchSpawnLightning(ClassNode cn) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("kjs$spawnLightning") && mn.desc.equals(LIGHTNING_DESC)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing kjs$spawnLightning" + LIGHTNING_DESC + " in " + LEVEL_KJS);
        }
        if (isLightningGuarded(target)) {
            return 0; // already patched
        }
        List<AbstractInsnNode> list = realInsns(target);
        for (int i = 0; i + 2 < list.size(); i++) {
            if (!(list.get(i) instanceof MethodInsnNode mi) || mi.getOpcode() != Opcodes.INVOKEVIRTUAL
                    || !mi.owner.equals(ENTITY_TYPE) || !mi.name.equals("create")) continue;
            if (!(list.get(i + 1) instanceof TypeInsnNode ti) || ti.getOpcode() != Opcodes.CHECKCAST
                    || !ti.desc.equals(LIGHTNING_BOLT)) continue;
            if (!(list.get(i + 2) instanceof VarInsnNode st) || st.getOpcode() != Opcodes.ASTORE || st.var != 9) continue;

            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(new FrameNode(
                    Opcodes.F_NEW,
                    7,
                    new Object[]{
                            LEVEL_KJS,
                            Opcodes.DOUBLE,
                            Opcodes.DOUBLE,
                            Opcodes.DOUBLE,
                            Opcodes.INTEGER,
                            "net/minecraft/server/level/ServerPlayer",
                            LIGHTNING_BOLT
                    },
                    0,
                    new Object[0]
            ));
            target.instructions.insert(st, guard);
            return 1;
        }
        throw new IllegalStateException("Expected EntityType.create -> CHECKCAST LightningBolt -> ASTORE 9 not found in LevelKJS.kjs$spawnLightning");
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        CheckClassAdapter cca = new CheckClassAdapter(cw, false);
        cn.accept(cca);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(vcn.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        String[] clsNames = {IS_LIGHT_LEVEL, MATCH_BIOME, MATCH_STRUCTURE, LEVEL_KJS};
        int pending = 0;
        int already = 0;
        for (String name : clsNames) {
            Path inFile = inDir.resolve(name + ".class");
            byte[] raw = Files.readAllBytes(inFile);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            int changed;
            if (name.equals(LEVEL_KJS)) {
                changed = patchSpawnLightning(cn);
            } else {
                changed = patchBlockPosContaining(cn, name);
            }

            if (changed == 0) {
                already++;
                if (mode.equals("apply")) {
                    Files.write(outDir.resolve(name.replace('/', '_') + ".unchanged"), new byte[0]);
                }
            } else {
                pending++;
                if (mode.equals("apply")) {
                    byte[] out = writeAndVerify(cn);
                    Path dst = outDir.resolve(name + ".class");
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already);
        if (mode.equals("check") && pending > 0) {
            System.exit(1);
        }
    }
}
"""


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        cand = p / TARGET_JAR
        if not cand.is_file():
            raise FileNotFoundError(f"Missing {cand}")
        return cand
    if not p.is_file():
        raise FileNotFoundError(f"Missing {p}")
    return p


def compile_helper(work: Path) -> tuple[str, str]:
    work.mkdir(parents=True, exist_ok=True)
    javac, java = find_java_tools()
    asm_paths = find_asm_paths()
    cp = os.pathsep.join(asm_paths)
    src = work / "KubeJSSlice28W4Patcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    proc = subprocess.run([javac, "-cp", cp, "-d", str(work), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, os.pathsep.join([str(work), cp])


def run_helper(jar_path: Path, mode: str, work: Path) -> tuple[int, str, dict[str, bytes]]:
    java, cp = compile_helper(work)
    in_dir = work / f"in_{mode}"
    out_dir = work / f"out_{mode}"
    if in_dir.exists():
        shutil.rmtree(in_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    proc = subprocess.run([java, "-cp", cp, "KubeJSSlice28W4Patcher", mode, str(in_dir), str(out_dir)],
                          capture_output=True, text=True)
    msg = (proc.stdout + "\n" + proc.stderr).strip()
    repl: dict[str, bytes] = {}
    if mode == "apply" and proc.returncode == 0:
        for rel in TARGET_CLASSES:
            cand = out_dir / rel
            if cand.is_file():
                repl[rel] = cand.read_bytes()
    return proc.returncode, msg, repl


def cmd_check(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="kjs_s28_chk_") as td:
        rc, msg, _ = run_helper(jar_path, "check", Path(td))
        print(f"CHECK {jar_path.name}: rc={rc} {msg}")
        return rc


def cmd_apply(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="kjs_s28_app_") as td:
        rc, msg, repl = run_helper(jar_path, "apply", Path(td))
        print(f"APPLY {jar_path.name}: rc={rc} updated={len(repl)} {msg}")
        if rc != 0:
            return rc
        if repl:
            rewrite_jar_atomic(jar_path, repl)
            verify_zip_integrity(jar_path)
        print(f"FINAL {jar_path.name}: size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
        return 0


def cmd_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="kjs_s28_st_") as td:
        base = Path(td)
        c1 = base / "c1.jar"
        c2 = base / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        rc1, m1, repl1 = run_helper(c1, "apply", base / "w1")
        if rc1 != 0:
            print("FAIL r1:", m1)
            return 1
        if repl1:
            rewrite_jar_atomic(c1, repl1)
        verify_zip_integrity(c1)
        sha1 = sha256_file(c1)

        rc_chk, m_chk, _ = run_helper(c1, "check", base / "wchk")
        if rc_chk != 0:
            print("FAIL post-check:", m_chk)
            return 1

        rc2, m2, repl2 = run_helper(c1, "apply", base / "w2")
        idem = (rc2 == 0 and len(repl2) == 0 and sha256_file(c1) == sha1)

        rc3, m3, repl3 = run_helper(c2, "apply", base / "w3")
        if rc3 != 0:
            print("FAIL det:", m3)
            return 1
        if repl3:
            rewrite_jar_atomic(c2, repl3)
        det = (sha256_file(c2) == sha1)

        # NEG test: corrupt one target class bytes (truncated) -> must fail loudly
        neg_jar = base / "neg.jar"
        shutil.copy2(jar_path, neg_jar)
        rewrite_jar_atomic(neg_jar, {TARGET_CLASSES[0]: b"\xca\xfe\xba\xbe\x00\x00\x00\x45bad"})
        rc_neg, _, _ = run_helper(neg_jar, "apply", base / "wneg")
        neg = (rc_neg != 0)

        print(f"SELF_TEST r1_updated={len(repl1)} post_chk={rc_chk} IDEM={idem} DET={det} NEG={neg} sha={sha1}")
        return 0 if (idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", metavar="JAR_OR_DIR")
    grp.add_argument("--apply", metavar="JAR_OR_DIR")
    grp.add_argument("--self-test", dest="self_test", metavar="JAR_OR_DIR")
    args = ap.parse_args()

    target = args.check or args.apply or args.self_test
    jar_path = resolve_target(target)
    if args.check:
        return cmd_check(jar_path)
    if args.apply:
        return cmd_apply(jar_path)
    return cmd_self_test(jar_path)


if __name__ == "__main__":
    sys.exit(main())
