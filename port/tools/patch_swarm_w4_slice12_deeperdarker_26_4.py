#!/usr/bin/env python3
"""Deterministic Wave 4 Slice 12 patcher for deeperdarker-neoforge-26.4-1.4.1.jar.

Fixes 4 proven runtime / resource bugs missed in Wave 3 (#762):
1. assets/deeperdarker/lang/: remove 31 stale extensionless lang files that already
   have lowercase .json twins (including ko_KR, la_LA, ro_RO, sl_SI, uk_UA WARNs)
   and rename uppercase es_AR.json -> es_ar.json.
2. SculkJawBlock.stepOn & SculkJawBlock.entityInside: guard server mutations
   (setBlock, hurt, stealXP, scheduleTick) with !level.isClientSide() so the client
   does not desync BITING or steal XP from the client player's totalExperience.
3. InfestedSculkBlock.stepOn: guard Player mutation block (setBlock SCULK, knockback,
   SHRIEK_WORM spawn) with !level.isClientSide() while keeping client POOF particles.
4. LilyFlowerItem.useOn: return InteractionResult.SUCCESS on client before
   setBlock(HAS_FLOWER=true) / stack.consume(1, player) / playSound.

OW2 ASM 9.x: EXPAND_FRAMES + COMPUTE_MAXS with explicit F_NEW frames (no COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\deeperdarker-neoforge-26.4-1.4.1.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/kyanite/deeperdarker/content/blocks/SculkJawBlock.class",
    "com/kyanite/deeperdarker/content/blocks/InfestedSculkBlock.class",
    "com/kyanite/deeperdarker/content/items/LilyFlowerItem.class",
)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchDeeperDarkerW4S12 {
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String INSIDE_APPLIER = "net/minecraft/world/entity/InsideBlockEffectApplier";
    static final String USE_ON_CTX = "net/minecraft/world/item/context/UseOnContext";
    static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";
    static final String INTERACTION_SUCCESS = "net/minecraft/world/InteractionResult$Success";

    static boolean startsWithClientGuard(MethodNode mn, int levelVar, int returnOpcode) {
        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null && real.size() < 5; n = n.getNext()) {
            if (n instanceof LineNumberNode || n instanceof FrameNode || n instanceof LabelNode) continue;
            real.add(n);
        }
        if (real.size() < 4) return false;
        if (real.get(0) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == levelVar
            && real.get(1) instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("isClientSide") && mi.desc.equals("()Z")
            && real.get(2) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ
            && real.get(3).getOpcode() == returnOpcode) {
            return true;
        }
        return false;
    }

    static boolean patchSculkJaw(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("stepOn")
                && mn.desc.equals("(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/entity/Entity;)V")) {
                if (startsWithClientGuard(mn, 1, Opcodes.RETURN)) continue;
                LabelNode cont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(cont);
                pre.add(new FrameNode(Opcodes.F_NEW, 5,
                    new Object[]{cn.name, LEVEL, BLOCK_POS, BLOCK_STATE, ENTITY}, 0, new Object[0]));
                mn.instructions.insert(pre);
                changed = true;
            } else if (mn.name.equals("entityInside")
                && mn.desc.equals("(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/InsideBlockEffectApplier;Z)V")) {
                if (startsWithClientGuard(mn, 2, Opcodes.RETURN)) continue;
                LabelNode cont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(cont);
                pre.add(new FrameNode(Opcodes.F_NEW, 7,
                    new Object[]{cn.name, BLOCK_STATE, LEVEL, BLOCK_POS, ENTITY, INSIDE_APPLIER, Opcodes.INTEGER}, 0, new Object[0]));
                mn.instructions.insert(pre);
                changed = true;
            }
        }
        return changed;
    }

    static boolean patchInfestedSculk(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("stepOn")
                || !mn.desc.equals("(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/entity/Entity;)V")) {
                continue;
            }
            // Idempotency: already starts with ALOAD 1; isClientSide; IFNE
            List<AbstractInsnNode> real = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null && real.size() < 3; n = n.getNext()) {
                if (n instanceof LineNumberNode || n instanceof FrameNode || n instanceof LabelNode) continue;
                real.add(n);
            }
            if (real.size() >= 3
                && real.get(0) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                && real.get(1) instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("isClientSide") && mi.desc.equals("()Z")
                && real.get(2) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                continue;
            }
            // Find the initial `aload 4; instanceof Player; ifeq <particlesLabel>`
            LabelNode particlesLabel = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4
                    && n.getNext() instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.equals(PLAYER)
                    && ti.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    particlesLabel = ji.label;
                    break;
                }
            }
            if (particlesLabel == null) {
                throw new IllegalStateException("InfestedSculkBlock.stepOn pattern not found");
            }
            LabelNode serverLabel = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFNE, particlesLabel));
            pre.add(serverLabel);
            pre.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{cn.name, LEVEL, BLOCK_POS, BLOCK_STATE, ENTITY}, 0, new Object[0]));
            mn.instructions.insert(pre);
            changed = true;
        }
        return changed;
    }

    static boolean patchLilyFlower(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("useOn")
                || !mn.desc.equals("(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;")) {
                continue;
            }
            // Already guarded?
            boolean hasClientCheck = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("isClientSide")) {
                    hasClientCheck = true;
                    break;
                }
            }
            if (hasClientCheck) continue;
            // Find `aload 2; aload 3; aload 4; getstatic IceLilyBlock.HAS_FLOWER` (just before setBlock)
            AbstractInsnNode anchor = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("com/kyanite/deeperdarker/content/blocks/vegetation/IceLilyBlock")
                    && fi.name.equals("HAS_FLOWER")) {
                    // Check if a subsequent ICONST_1 + Boolean.valueOf follows (the setBlock branch)
                    AbstractInsnNode nx = n.getNext();
                    if (nx != null && nx.getOpcode() == Opcodes.ICONST_1) {
                        // Walk back 3 real insns to `aload 2`
                        AbstractInsnNode cur = n.getPrevious();
                        while (cur != null && (cur instanceof LineNumberNode || cur instanceof FrameNode || cur instanceof LabelNode)) cur = cur.getPrevious();
                        if (cur instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ALOAD && v4.var == 4) {
                            cur = cur.getPrevious();
                            while (cur != null && (cur instanceof LineNumberNode || cur instanceof FrameNode || cur instanceof LabelNode)) cur = cur.getPrevious();
                            if (cur instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3) {
                                cur = cur.getPrevious();
                                while (cur != null && (cur instanceof LineNumberNode || cur instanceof FrameNode || cur instanceof LabelNode)) cur = cur.getPrevious();
                                if (cur instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 2) {
                                    anchor = v2;
                                    break;
                                }
                            }
                        }
                    }
                }
            }
            if (anchor == null) {
                throw new IllegalStateException("LilyFlowerItem.useOn setBlock anchor not found");
            }
            LabelNode server = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, server));
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, INTERACTION_RESULT, "SUCCESS", "L" + INTERACTION_SUCCESS + ";"));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(server);
            guard.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{cn.name, USE_ON_CTX, LEVEL, BLOCK_POS, BLOCK_STATE}, 0, new Object[0]));
            mn.instructions.insertBefore(anchor, guard);
            changed = true;
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        String clsName = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = switch (clsName) {
            case "com/kyanite/deeperdarker/content/blocks/SculkJawBlock.class" -> patchSculkJaw(cn);
            case "com/kyanite/deeperdarker/content/blocks/InfestedSculkBlock.class" -> patchInfestedSculk(cn);
            case "com/kyanite/deeperdarker/content/items/LilyFlowerItem.class" -> patchLilyFlower(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + clsName);
        };
        if (!changed) {
            System.out.println("UNCHANGED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED");
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if len(jars) < 4:
        raise RuntimeError(f"Missing OW2 ASM jars in {asm_dir}: {jars}")
    return os.pathsep.join(jars)


def resolve_tool(jdk_bin: Path, name: str) -> str:
    exe = jdk_bin / (f"{name}.exe" if os.name == "nt" else name)
    return str(exe) if exe.exists() else name


def compile_helper(tmp: Path, jdk_bin: Path, cp: str) -> Path:
    src = tmp / "PatchDeeperDarkerW4S12.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    out_dir = tmp / "helper_cls"
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run([resolve_tool(jdk_bin, "javac"), "-cp", cp, "-d", str(out_dir), str(src)], check=True)
    return out_dir


def validate_zip(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        bad = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                data = z.read(n)
                with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                    tf.write(data)
                    tname = tf.name
                try:
                    with zipfile.ZipFile(tname, "r") as jz:
                        if jz.testzip() is not None:
                            bad_jij.append(n)
                finally:
                    os.unlink(tname)
        return bad is None, dups, bad_jij


def write_deterministic_jar(src_jar: Path, dst_jar: Path, replacements: dict[str, bytes], deletions: set[str]) -> None:
    with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(dst_jar, "w") as zout:
        seen = set()
        entries = []
        for info in zin.infolist():
            name = info.filename
            if name in deletions or name in seen:
                continue
            seen.add(name)
            data = replacements.get(name, zin.read(name))
            entries.append((name, data, info.compress_type))
        for name, data in replacements.items():
            if name not in seen:
                seen.add(name)
                entries.append((name, data, zipfile.ZIP_DEFLATED))
        entries.sort(key=lambda e: e[0])
        for name, data, ctype in entries:
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
            zi.compress_type = zipfile.ZIP_STORED if (name.endswith("/") or ctype == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o755 << 16 if name.endswith("/") else 0o644 << 16
            zout.writestr(zi, data)


def process_jar(jar_path: Path, apply: bool, asm_dir: Path, jdk_bin: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        if "META-INF/neoforge.mods.toml" not in names or TARGET_CLASSES[0] not in names:
            print(f"SKIP: not deeperdarker jar: {jar_path}", file=sys.stderr)
            return 2

        deletions: set[str] = set()
        replacements: dict[str, bytes] = {}

        # 1. Remove stale extensionless lang files that already have lowercase .json twins
        for n in sorted(names):
            if n.startswith("assets/deeperdarker/lang/") and not n.endswith(("/", ".json")):
                if (n.lower() + ".json") in names:
                    deletions.add(n)

        # Rename uppercase es_AR.json -> es_ar.json
        if "assets/deeperdarker/lang/es_AR.json" in names:
            deletions.add("assets/deeperdarker/lang/es_AR.json")
            if "assets/deeperdarker/lang/es_ar.json" not in names:
                replacements["assets/deeperdarker/lang/es_ar.json"] = zin.read("assets/deeperdarker/lang/es_AR.json")

        # 2. Bytecode patches via OW2 ASM 9.x
        cp_base = asm_classpath(asm_dir)
        with tempfile.TemporaryDirectory(prefix="dd_w4s12_") as td:
            tmp = Path(td)
            helper_dir = compile_helper(tmp, jdk_bin, cp_base)
            cp = f"{helper_dir}{os.pathsep}{cp_base}"
            java_exe = resolve_tool(jdk_bin, "java")
            for cls in TARGET_CLASSES:
                if cls not in names:
                    raise RuntimeError(f"Missing target class: {cls}")
                in_p = tmp / "in.class"
                out_p = tmp / "out.class"
                in_p.write_bytes(zin.read(cls))
                if out_p.exists():
                    out_p.unlink()
                res = subprocess.run(
                    [java_exe, "-cp", cp, "PatchDeeperDarkerW4S12", cls, str(in_p), str(out_p)],
                    capture_output=True, text=True, check=True,
                )
                status = res.stdout.strip()
                if status == "PATCHED":
                    replacements[cls] = out_p.read_bytes()

    if not replacements and not deletions:
        print(f"PATCHED (assets=0 dels=0 asm=0): {jar_path}")
        return 0

    asm_cnt = sum(1 for k in replacements if k.endswith(".class"))
    asset_cnt = len(replacements) - asm_cnt
    if not apply:
        print(f"UNPATCHED (assets={asset_cnt} dels={len(deletions)} asm={asm_cnt}): {jar_path}")
        return 1

    with tempfile.TemporaryDirectory(prefix="dd_w4s12_write_") as td:
        tmp_jar = Path(td) / jar_path.name
        write_deterministic_jar(jar_path, tmp_jar, replacements, deletions)
        ok, dups, bad_jij = validate_zip(tmp_jar)
        if not ok or dups != 0 or bad_jij:
            raise RuntimeError(f"Validation failed: ok={ok} dups={dups} bad_jij={bad_jij}")
        shutil.copy2(tmp_jar, jar_path)
    print(f"APPLIED (assets={asset_cnt} dels={len(deletions)} asm={asm_cnt}): {jar_path}")
    return 0


def self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="dd_w4s12_st_") as td:
        tmp = Path(td)
        c1 = tmp / "dd1.jar"
        c2 = tmp / "dd2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        rc1 = process_jar(c1, True, asm_dir, jdk_bin)
        sha1 = sha256_file(c1)
        rc_chk = process_jar(c1, False, asm_dir, jdk_bin)
        rc_idem = process_jar(c1, True, asm_dir, jdk_bin)
        sha1b = sha256_file(c1)
        rc2 = process_jar(c2, True, asm_dir, jdk_bin)
        sha2 = sha256_file(c2)

        neg = tmp / "neg.jar"
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = process_jar(neg, False, asm_dir, jdk_bin)

        ok, dups, bad_jij = validate_zip(c1)
        idem = (rc1 == 0 and rc_chk == 0 and rc_idem == 0 and sha1 == sha1b)
        det = (rc2 == 0 and sha1 == sha2)
        neg_ok = (rc_neg == 2)
        print(f"SELFTEST IDEM={idem} DET={det} NEG={neg_ok} testzip={'None' if ok else 'BAD'} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg_ok and ok and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.jar, args.asm_dir, args.jdk_bin)
    return process_jar(args.jar, args.apply, args.asm_dir, args.jdk_bin)


if __name__ == "__main__":
    raise SystemExit(main())
