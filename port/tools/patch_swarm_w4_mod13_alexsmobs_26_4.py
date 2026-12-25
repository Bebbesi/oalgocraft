#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlexsMobs-Suite-26.4.jar (Wave 4 Slice 13).

Fixes proven runtime bugs missed in Wave 3:
  1. `com/github/alexthe666/alexsmobs/misc/AMPlatform.mobGriefing(Level, Entity)`:
     guards the `(ServerLevel) level` cast with `instanceof ServerLevel` so client-side
     callers (`BlockReptileEgg.tryTrample` -> `canTrample` and `BlockTerrapinEgg.tryTrample`
     -> `canTrample`, both invoked before `!level.isClientSide()`) never throw
     `ClassCastException: ClientLevel cannot be cast to ServerLevel`.
  2. `com/github/alexthe666/alexsmobs/block/BlockSkunkSpray.useItemOn(...)`:
     gates world/inventory mutations (`setBlockAndUpdate`, `addItem`/`drop`, `shrink(1)`)
     behind `!level.isClientSide()` while still returning `InteractionResult.SUCCESS`.
  3. `com/github/alexthe666/alexsmobs/entity/EntityCachalotPart.hurtServer(...)`:
     null-checks `this.getParent()` before calling `attackEntityPartFrom(...)`
     (previously checked at BCI 10 but dereferenced unchecked at BCI 103).
  4. `com/github/alexthe666/alexsmobs/entity/EntityGiantSquidPart.hurtServer(...)`:
     null-checks `this.getParent()` before calling `attackEntityPartFrom(...)`
     (previously checked at BCI 10 but dereferenced unchecked at BCI 79).
  5. `com/github/alexthe666/alexsmobs/entity/EntityLaviathanPart.hurtServer(...)`:
     null-checks `this.getParent()` before calling `attackEntityPartFrom(...)`
     (previously dereferenced unchecked at BCI 8).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
frames; zero `COMPUTE_FRAMES`).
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

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsMobs-Suite-26.4.jar")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES: tuple[str, ...] = (
    "com/github/alexthe666/alexsmobs/misc/AMPlatform.class",
    "com/github/alexthe666/alexsmobs/block/BlockSkunkSpray.class",
    "com/github/alexthe666/alexsmobs/entity/EntityCachalotPart.class",
    "com/github/alexthe666/alexsmobs/entity/EntityGiantSquidPart.class",
    "com/github/alexthe666/alexsmobs/entity/EntityLaviathanPart.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Mod13AM {
    static final String AM_PLATFORM = "com/github/alexthe666/alexsmobs/misc/AMPlatform";
    static final String BLOCK_SKUNK = "com/github/alexthe666/alexsmobs/block/BlockSkunkSpray";
    static final String CACHALOT_PART = "com/github/alexthe666/alexsmobs/entity/EntityCachalotPart";
    static final String CACHALOT_WHALE = "com/github/alexthe666/alexsmobs/entity/EntityCachalotWhale";
    static final String SQUID_PART = "com/github/alexthe666/alexsmobs/entity/EntityGiantSquidPart";
    static final String SQUID = "com/github/alexthe666/alexsmobs/entity/EntityGiantSquid";
    static final String LAVIATHAN_PART = "com/github/alexthe666/alexsmobs/entity/EntityLaviathanPart";
    static final String LAVIATHAN = "com/github/alexthe666/alexsmobs/entity/EntityLaviathan";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String EVENT_HOOKS = "net/neoforged/neoforge/event/EventHooks";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean patchAMPlatform(ClassNode cn, boolean[] changed) {
        MethodNode m = findMethod(cn, "mobGriefing", "(L" + LEVEL + ";L" + ENTITY + ";)Z");
        if (m == null) throw new IllegalStateException("Missing AMPlatform.mobGriefing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.equals(SERVER_LEVEL)) {
                return true;
            }
        }
        boolean foundCast = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(SERVER_LEVEL)) {
                foundCast = true;
                break;
            }
        }
        if (!foundCast) throw new IllegalStateException("Unexpected AMPlatform.mobGriefing bytecode");
        InsnList il = new InsnList();
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, EVENT_HOOKS, "canEntityGrief",
            "(L" + SERVER_LEVEL + ";L" + ENTITY + ";)Z", false
        ));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LEVEL, ENTITY}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.clear();
        if (m.tryCatchBlocks != null) m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        m.instructions.add(il);
        changed[0] = true;
        return true;
    }

    static boolean patchBlockSkunkSpray(ClassNode cn, boolean[] changed) {
        String desc = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;L"
            + LEVEL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;"
            + "Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/BlockHitResult;)"
            + "Lnet/minecraft/world/InteractionResult;";
        MethodNode m = findMethod(cn, "useItemOn", desc);
        if (m == null) throw new IllegalStateException("Missing BlockSkunkSpray.useItemOn");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("isClientSide") && mi.desc.equals("()Z")) {
                return true;
            }
        }
        AbstractInsnNode setBlockCall = null;
        AbstractInsnNode successGet = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("setBlockAndUpdate")) {
                setBlockCall = n;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/world/InteractionResult") && fi.name.equals("SUCCESS")) {
                successGet = n;
            }
        }
        if (setBlockCall == null || successGet == null) {
            throw new IllegalStateException("Unexpected BlockSkunkSpray.useItemOn bytecode");
        }
        AbstractInsnNode blockStart = null;
        for (AbstractInsnNode n = setBlockCall; n != null; n = n.getPrevious()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                blockStart = n;
                break;
            }
        }
        if (blockStart == null) throw new IllegalStateException("Cannot find blockStart in BlockSkunkSpray.useItemOn");
        LabelNode lSuccess = new LabelNode();
        Object[] locals9 = new Object[]{
            BLOCK_SKUNK,
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/level/block/state/BlockState",
            LEVEL,
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/InteractionHand",
            "net/minecraft/world/phys/BlockHitResult",
            "net/minecraft/core/Direction"
        };
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lSuccess));
        m.instructions.insertBefore(blockStart, guard);

        // Remove any immediately preceding FrameNode before successGet to avoid duplicate frame
        AbstractInsnNode prev = successGet.getPrevious();
        while (prev instanceof LineNumberNode) prev = prev.getPrevious();
        if (prev instanceof FrameNode) m.instructions.remove(prev);
        InsnList lbl = new InsnList();
        lbl.add(lSuccess);
        lbl.add(new FrameNode(Opcodes.F_NEW, 9, locals9, 0, new Object[0]));
        m.instructions.insertBefore(successGet, lbl);
        changed[0] = true;
        return true;
    }

    static boolean patchPartHurtServer(ClassNode cn, String partClass, String parentClass, boolean[] changed) {
        String desc = "(L" + SERVER_LEVEL + ";Lnet/minecraft/world/damagesource/DamageSource;F)Z";
        MethodNode m = findMethod(cn, "hurtServer", desc);
        if (m == null) throw new IllegalStateException("Missing " + partClass + ".hurtServer");
        MethodInsnNode attackCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(parentClass) && mi.name.equals("attackEntityPartFrom")) {
                attackCall = mi;
                break;
            }
        }
        if (attackCall == null) throw new IllegalStateException("Missing attackEntityPartFrom in " + partClass);
        TypeInsnNode castNode = null;
        for (AbstractInsnNode n = attackCall; n != null; n = n.getPrevious()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(parentClass)) {
                castNode = ti;
                break;
            }
        }
        if (castNode == null) throw new IllegalStateException("Missing CHECKCAST " + parentClass + " in " + partClass);
        AbstractInsnNode next = castNode.getNext();
        while (next instanceof LineNumberNode) next = next.getNext();
        if (next != null && next.getOpcode() == Opcodes.DUP) {
            AbstractInsnNode n2 = next.getNext();
            if (n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                return true;
            }
        }
        LabelNode lOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lOk);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{partClass, SERVER_LEVEL, "net/minecraft/world/damagesource/DamageSource", Opcodes.FLOAT},
            1,
            new Object[]{parentClass}
        ));
        m.instructions.insert(castNode, guard);
        changed[0] = true;
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        String[] targets = {
            AM_PLATFORM + ".class",
            BLOCK_SKUNK + ".class",
            CACHALOT_PART + ".class",
            SQUID_PART + ".class",
            LAVIATHAN_PART + ".class"
        };
        int pending = 0;
        int patched = 0;
        for (String rel : targets) {
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean[] changed = {false};
            switch (cn.name) {
                case AM_PLATFORM -> patchAMPlatform(cn, changed);
                case BLOCK_SKUNK -> patchBlockSkunkSpray(cn, changed);
                case CACHALOT_PART -> patchPartHurtServer(cn, CACHALOT_PART, CACHALOT_WHALE, changed);
                case SQUID_PART -> patchPartHurtServer(cn, SQUID_PART, SQUID, changed);
                case LAVIATHAN_PART -> patchPartHurtServer(cn, LAVIATHAN_PART, LAVIATHAN, changed);
                default -> throw new IllegalStateException("Unexpected class " + cn.name);
            }
            if (changed[0]) {
                pending++;
                if (mode.equals("apply")) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] outBytes = cw.toByteArray();
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, outBytes);
                    patched++;
                }
            }
            System.out.println((changed[0] ? "PENDING " : "PATCHED ") + rel);
        }
        System.out.println("SUMMARY mode=" + mode + " total=" + targets.length + " pending=" + pending + " patched=" + patched);
        if (mode.equals("check") && pending > 0) System.exit(2);
    }
}
"""


def run_helper(mode: str, jar_path: Path, out_jar: Path | None = None) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="w4m13_am_") as td:
        tdir = Path(td)
        in_dir = tdir / "in"
        out_dir = tdir / "out"
        src = tdir / "PatchW4Mod13AM.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", cp, str(src)], check=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise SystemExit(f"Missing target class in {jar_path}: {rel}")
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        proc = subprocess.run(
            [java, "-cp", f"{tdir}{os.pathsep}{cp}", "PatchW4Mod13AM", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        stdout = (proc.stdout or "") + (proc.stderr or "")
        repl: dict[str, bytes] = {}
        if mode == "apply" and proc.returncode == 0:
            for rel in TARGET_CLASSES:
                p = out_dir / rel
                if p.exists():
                    repl[rel] = p.read_bytes()
        if out_jar is not None and proc.returncode == 0 and repl:
            rewrite_jar(jar_path, out_jar, repl)
        return proc.returncode, stdout.strip(), repl


def rewrite_jar(src_jar: Path, dst_jar: Path, repl: dict[str, bytes]) -> None:
    tmp_path = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(
        tmp_path, "w", allowZip64=True
    ) as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.filename in seen or is_signature_entry(info.filename):
                continue
            seen.add(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            data = repl.get(info.filename, zin.read(info.filename))
            zout.writestr(zi, data)
    os.replace(tmp_path, dst_jar)


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4m13_am_st_") as td:
        tdir = Path(td)
        a1 = tdir / "a1.jar"
        a2 = tdir / "a2.jar"
        b1 = tdir / "b1.jar"
        shutil.copy2(jar_path, a1)
        rc1, out1, repl1 = run_helper("apply", a1, a1)
        if rc1 != 0:
            print("FAIL apply1:", out1)
            return 1
        h1 = sha256_file(a1)
        rc_chk, out_chk, _ = run_helper("check", a1)
        if rc_chk != 0:
            print("FAIL post-check:", out_chk)
            return 1
        shutil.copy2(a1, a2)
        rc2, out2, repl2 = run_helper("apply", a2, a2)
        h2 = sha256_file(a2)
        idem = rc2 == 0 and len(repl2) == 0 and h1 == h2

        shutil.copy2(jar_path, b1)
        rc3, out3, _ = run_helper("apply", b1, b1)
        det = rc3 == 0 and sha256_file(b1) == h1

        # Negative test: corrupt AMPlatform.mobGriefing descriptor in a temp copy -> helper must fail
        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == TARGET_CLASSES[0]:
                    data = data.replace(b"mobGriefing", b"mobXriefing")
                zi = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
                zi.compress_type = info.compress_type
                zout.writestr(zi, data)
        rc_neg, _, _ = run_helper("check", neg_jar)
        neg = rc_neg != 0
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} sha={h1[:16]} changed_r1={len(repl1)}")
        return 0 if (idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar_path: Path = args.jar.resolve()
    if not jar_path.is_file():
        print(f"Missing JAR: {jar_path}", file=sys.stderr)
        return 1
    if args.self_test:
        return self_test(jar_path)
    if args.check:
        rc, out, _ = run_helper("check", jar_path)
        print(out)
        return rc
    rc, out, repl = run_helper("apply", jar_path, jar_path)
    print(out)
    if rc == 0:
        print(f"APPLIED changed={len(repl)} sha256={sha256_file(jar_path)}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
