#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for eidolon_repraised-26.4.jar (Wave 4 Slice 10).

Fixes 1 proven runtime NPE/ClassCastException missed in Wave 3:
  1. ItemRequirement.whenMet(Ritual, Level, BlockPos, RequirementInfo)V:
     previously called `((IRitualItemProvider) level.getBlockEntity(info.getPos())).take()`
     with no null or instanceof check, crashing the server tick if a pedestal/brazier
     block entity is broken or replaced mid-ritual. Replaces the direct cast/take with
     `oalgo$tryTake(Level, BlockPos)Z` and returns early when missing or mismatched.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
and explicit F_NEW frames.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path("C:/oalgocraft/_build/missing-mods-staged/eidolon_repraised-26.4.jar")
TARGET_CLASS = "alexthw/eidolon_repraised/api/ritual/ItemRequirement.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Slice10Eidolon implements Opcodes {
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String PROVIDER = "alexthw/eidolon_repraised/api/ritual/IRitualItemProvider";
    static final String RITUAL = "alexthw/eidolon_repraised/api/ritual/Ritual";
    static final String REQ_INFO = "alexthw/eidolon_repraised/api/ritual/RequirementInfo";
    static final String M_TRY_TAKE = "oalgo$tryTake";

    static class Unpatched extends RuntimeException {
        Unpatched(String msg) { super(msg); }
    }

    static byte[] patchItemRequirement(byte[] in, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        String helperDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z";
        boolean helperExists = false;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(M_TRY_TAKE) && m.desc.equals(helperDesc)) helperExists = true;
        }
        MethodNode wm = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("whenMet") && m.desc.equals("(L" + RITUAL + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + REQ_INFO + ";)V")) {
                wm = m;
                break;
            }
        }
        if (wm == null) throw new IllegalStateException("Precondition failed: ItemRequirement.whenMet not found");

        AbstractInsnNode getBe = null;
        AbstractInsnNode cast = null;
        AbstractInsnNode take = null;
        for (AbstractInsnNode n = wm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && mi.owner.equals(LEVEL) && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";")) {
                AbstractInsnNode c = n.getNext();
                while (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode) c = c.getNext();
                if (c instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && ti.desc.equals(PROVIDER)) {
                    AbstractInsnNode t = c.getNext();
                    while (t instanceof LineNumberNode || t instanceof LabelNode || t instanceof FrameNode) t = t.getNext();
                    if (t instanceof MethodInsnNode mt && mt.getOpcode() == INVOKEINTERFACE
                            && mt.owner.equals(PROVIDER) && mt.name.equals("take") && mt.desc.equals("()V")) {
                        getBe = n;
                        cast = c;
                        take = t;
                        break;
                    }
                }
            }
        }

        if (getBe == null && helperExists) return null;
        if (getBe == null) {
            throw new IllegalStateException("Precondition failed: getBlockEntity->cast->take pattern not found");
        }
        if (checkOnly) {
            throw new Unpatched(cn.name + ".whenMet calls unguarded ((IRitualItemProvider)getBlockEntity()).take()");
        }

        // Replace getBlockEntity + checkcast + take with:
        //   if (!oalgo$tryTake(level, info.getPos())) return;
        LabelNode lCont = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, M_TRY_TAKE, helperDesc, false));
        ins.add(new JumpInsnNode(IFNE, lCont));
        ins.add(new InsnNode(RETURN));
        ins.add(lCont);
        ins.add(new FrameNode(F_NEW, 5, new Object[]{cn.name, RITUAL, LEVEL, BLOCK_POS, REQ_INFO}, 0, new Object[]{}));
        wm.instructions.insertBefore(getBe, ins);
        wm.instructions.remove(getBe);
        wm.instructions.remove(cast);
        wm.instructions.remove(take);

        if (!helperExists) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_TRY_TAKE, helperDesc, null, null);
            InsnList hi = h.instructions;
            LabelNode lFalse = new LabelNode();
            hi.add(new VarInsnNode(ALOAD, 0));
            hi.add(new JumpInsnNode(IFNULL, lFalse));
            hi.add(new VarInsnNode(ALOAD, 1));
            hi.add(new JumpInsnNode(IFNULL, lFalse));
            hi.add(new VarInsnNode(ALOAD, 0));
            hi.add(new VarInsnNode(ALOAD, 1));
            hi.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            hi.add(new VarInsnNode(ASTORE, 2));
            hi.add(new VarInsnNode(ALOAD, 2));
            hi.add(new TypeInsnNode(INSTANCEOF, PROVIDER));
            hi.add(new JumpInsnNode(IFEQ, lFalse));
            hi.add(new VarInsnNode(ALOAD, 2));
            hi.add(new TypeInsnNode(CHECKCAST, PROVIDER));
            hi.add(new MethodInsnNode(INVOKEINTERFACE, PROVIDER, "take", "()V", true));
            hi.add(new InsnNode(ICONST_1));
            hi.add(new InsnNode(IRETURN));
            hi.add(lFalse);
            hi.add(new FrameNode(F_NEW, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[]{}));
            hi.add(new InsnNode(ICONST_0));
            hi.add(new InsnNode(IRETURN));
            cn.methods.add(h);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path p = Path.of(args[1]).resolve("alexthw/eidolon_repraised/api/ritual/ItemRequirement.class");
        byte[] in = Files.readAllBytes(p);
        try {
            byte[] out = patchItemRequirement(in, checkOnly);
            if (!checkOnly && out != null) Files.write(p, out);
        } catch (Unpatched u) {
            System.out.println("UNPATCHED: " + u.getMessage());
            System.exit(1);
        }
    }
}
"""


def _compile_asm(tmp: Path) -> str:
    asm_jars = find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars)
    src = tmp / "PatchW4Slice10Eidolon.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    subprocess.run([javac, "-cp", cp, str(src)], check=True)
    return cp + ";" + str(tmp)


def process_jar(jar_path: Path, check_only: bool) -> int:
    with tempfile.TemporaryDirectory(prefix="patch_w4_s10_eid_") as td:
        tmp = Path(td)
        work = tmp / "work"
        out = work / TARGET_CLASS
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                print(f"MISSING_CLASS: {TARGET_CLASS}", file=sys.stderr)
                return 2
            out.write_bytes(z.read(TARGET_CLASS))
        cp = _compile_asm(tmp)
        java = find_java_tool("java")
        res = subprocess.run([java, "-Xverify:all", "-cp", cp, "PatchW4Slice10Eidolon", "check" if check_only else "apply", str(work)])
        if check_only:
            return res.returncode
        if res.returncode != 0:
            return res.returncode
        with zipfile.ZipFile(jar_path, "r") as z:
            old_b = z.read(TARGET_CLASS)
        new_b = out.read_bytes()
        if new_b != old_b:
            rewrite_jar_atomic(jar_path, {TARGET_CLASS: new_b})
        return 0


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_w4_s10_eid_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg_rc = process_jar(a, True)
        rc1 = process_jar(a, False)
        sha1 = sha256_file(a)
        chk1 = process_jar(a, True)
        rc2 = process_jar(a, False)
        sha2 = sha256_file(a)
        rcb = process_jar(b, False)
        shab = sha256_file(b)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
        idem = sha1 == sha2
        det = sha1 == shab
        neg = neg_rc == 1
        print(f"IDEM={idem} DET={det} NEG={neg} rc1={rc1} chk1={chk1} rc2={rc2} rcb={rcb} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg and rc1 == 0 and chk1 == 0 and rc2 == 0 and rcb == 0 and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
