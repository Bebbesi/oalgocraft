#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for GlitchCore-Suite-26.4.jar (Wave 4 Slice 18).

Fixes 3 proven bugs across TerraBlender, Serene Seasons, and Biomes O' Plenty:
  1. `terrablender/mixin/MixinParameterList.{getTree, getRegion}`:
     If any non-default `Region` has `pairs.isEmpty()` during `initializeForTerraBlender`,
     `uniqueTrees[regionIndex]` remains `null`, throwing NPE during worldgen
     (`findValuePositional`) or F3 debug (`addDebugInfo`).
     Fix: guard bounds and null, falling back to `this.uniqueTrees[0]`.
  2. `sereneseasons/season/SeasonHandler.getServerSeasonState(Level)`:
     `getSeasonSavedData(world)` returns `null` for client-side or non-`ServerLevel` inputs,
     causing an immediate NPE on `savedData.seasonCycleTicks`.
     Fix: fall back to `this.getClientSeasonState(world)` when `savedData == null`.
  3. 24 BOP `biomesoplenty/worldgen/feature/misc/*Feature.checkSpace` classes (28 sites):
     Hardcoded `pos.getY() >= 255` instead of `pos.getY() >= world.getMaxY()`, blocking
     generation above Y=255 (Wave 3 fixed all 15 tree features, `EndscraperFeature`, and
     `DoubleWaterPlantBlock` but missed these 24 misc features).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` with explicit `F_NEW` frames,
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\GlitchCore-Suite-26.4.jar")

BOP_FEATURES = (
    "AnomalyFeature",
    "BigPumpkinFeature",
    "BoneSpineFeature",
    "FallenBirchLogFeature",
    "FallenDeadLogFeature",
    "FallenFirLogFeature",
    "FallenJacarandaLogFeature",
    "FallenLogFeature",
    "GiantGlowshroomFeature",
    "HugeCloverFeature",
    "HugeFlowerFeature",
    "HugeGlowshroomFeature",
    "HugeLilyPadFeature",
    "HugeToadstoolFeature",
    "LargeFumaroleFeature",
    "MediumGlowshroomFeature",
    "MonolithFeature",
    "RootedStumpFeature",
    "SmallBrownMushroomFeature",
    "SmallGlowshroomFeature",
    "SmallRedMushroomFeature",
    "SmallToadstoolFeature",
    "TermiteMoundFeature",
    "WispjellyFeature",
)

TARGET_CLASSES = (
    "terrablender/mixin/MixinParameterList.class",
    "sereneseasons/season/SeasonHandler.class",
    *(f"biomesoplenty/worldgen/feature/misc/{name}.class" for name in BOP_FEATURES),
)

JAVA_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchGlitchCoreW4 {
    static final String MPL = "terrablender/mixin/MixinParameterList";
    static final String ENTRY = "terrablender/worldgen/RegionUtils$SearchTreeEntry";
    static final String ENTRY_ARR = "[L" + ENTRY + ";";
    static final String SH = "sereneseasons/season/SeasonHandler";
    static final String SD = "sereneseasons/season/SeasonSavedData";
    static final String ST = "sereneseasons/season/SeasonTime";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
        }
        return out;
    }

    static void rewriteLookup(MethodNode m, String getterName, String getterDesc) {
        m.instructions.clear();
        m.localVariables = null;
        m.tryCatchBlocks.clear();
        InsnList il = m.instructions;
        LabelNode lFallback = new LabelNode();
        LabelNode lCall = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MPL, "uniqueTrees", ENTRY_ARR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, lFallback));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCall));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MPL, Opcodes.INTEGER, ENTRY_ARR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MPL, Opcodes.INTEGER, ENTRY_ARR}, 1, new Object[]{ENTRY}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTRY, getterName, getterDesc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static boolean hasNullGuard(MethodNode m) {
        for (AbstractInsnNode n : m.instructions) {
            if (n.getOpcode() == Opcodes.IFNONNULL) return true;
        }
        return false;
    }

    static byte[] patchMixinParameterList(byte[] in, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode gt = findMethod(cn, "getTree", "(I)Lnet/minecraft/world/level/biome/Climate$RTree;");
        MethodNode gr = findMethod(cn, "getRegion", "(I)Lterrablender/api/Region;");
        if (hasNullGuard(gt) && hasNullGuard(gr)) {
            System.out.println("ALREADY_PATCHED " + cn.name);
            return null;
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name);
            return new byte[0];
        }
        rewriteLookup(gt, "tree", "()Lnet/minecraft/world/level/biome/Climate$RTree;");
        rewriteLookup(gr, "region", "()Lterrablender/api/Region;");
        System.out.println("PATCHED " + cn.name + " (getTree+getRegion)");
        return writeAndVerify(cn);
    }

    static byte[] patchSeasonHandler(byte[] in, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode m = findMethod(cn, "getServerSeasonState",
            "(Lnet/minecraft/world/level/Level;)Lsereneseasons/api/season/ISeasonState;");
        for (AbstractInsnNode n : m.instructions) {
            if (n.getOpcode() == Opcodes.IFNULL) {
                System.out.println("ALREADY_PATCHED " + cn.name + ".getServerSeasonState");
                return null;
            }
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name + ".getServerSeasonState");
            return new byte[0];
        }
        m.instructions.clear();
        m.localVariables = null;
        m.tryCatchBlocks.clear();
        InsnList il = m.instructions;
        LabelNode lClient = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SH, "getSeasonSavedData",
            "(Lnet/minecraft/world/level/Level;)L" + SD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lClient));
        il.add(new TypeInsnNode(Opcodes.NEW, ST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SD, "seasonCycleTicks", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ST, "<init>", "(I)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lClient);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{SH, "net/minecraft/world/level/Level", SD}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SH, "getClientSeasonState",
            "(Lnet/minecraft/world/level/Level;)Lsereneseasons/api/season/ISeasonState;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        System.out.println("PATCHED " + cn.name + ".getServerSeasonState");
        return writeAndVerify(cn);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (!(c instanceof LabelNode) && !(c instanceof LineNumberNode) && !(c instanceof FrameNode)) return c;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getPrevious(); c != null; c = c.getPrevious()) {
            if (!(c instanceof LabelNode) && !(c instanceof LineNumberNode) && !(c instanceof FrameNode)) return c;
        }
        return null;
    }

    static byte[] patchBopFeature(byte[] in, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode cs = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("checkSpace") && m.desc.startsWith("(Lnet/minecraft/world/level/WorldGenLevel;")) {
                cs = m;
                break;
            }
        }
        if (cs == null) throw new IllegalStateException("Missing checkSpace(WorldGenLevel,...) in " + cn.name);

        int pendingSites = 0;
        int patchedSites = 0;
        for (AbstractInsnNode n : cs.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/WorldGenLevel")
                    && mi.name.equals("getMaxY") && mi.desc.equals("()I")) {
                patchedSites++;
            } else if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 255) {
                AbstractInsnNode prev = prevReal(ii);
                AbstractInsnNode next = nextReal(ii);
                if (prev instanceof MethodInsnNode pm && pm.owner.equals("net/minecraft/core/BlockPos")
                        && pm.name.equals("getY") && pm.desc.equals("()I")
                        && next != null && next.getOpcode() == Opcodes.IF_ICMPGE) {
                    pendingSites++;
                    if (!checkOnly) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            "net/minecraft/world/level/WorldGenLevel", "getMaxY", "()I", true));
                        cs.instructions.insertBefore(ii, rep);
                        cs.instructions.remove(ii);
                    }
                }
            }
        }
        if (pendingSites == 0) {
            if (patchedSites == 0) throw new IllegalStateException("No 255 or getMaxY site in " + cn.name);
            System.out.println("ALREADY_PATCHED " + cn.name + " sites=" + patchedSites);
            return null;
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name + " sites=" + pendingSites);
            return new byte[0];
        }
        System.out.println("PATCHED " + cn.name + " sites=" + pendingSites);
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        Path work = Path.of(args[0]);
        boolean checkOnly = Boolean.parseBoolean(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path p = work.resolve(rel);
            byte[] in = Files.readAllBytes(p);
            byte[] out;
            if (rel.equals(MPL + ".class")) out = patchMixinParameterList(in, checkOnly);
            else if (rel.equals(SH + ".class")) out = patchSeasonHandler(in, checkOnly);
            else out = patchBopFeature(in, checkOnly);
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    cp_sep = ";" if sys.platform == "win32" else ":"
    cp = cp_sep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_s18_gl_") as tmp:
        tdir = Path(tmp)
        src = tdir / "PatchGlitchCoreW4.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        subprocess.run([javac, "-cp", cp, str(src)], check=True)
        work = tdir / "work"
        with zipfile.ZipFile(jar_path, "r") as zin:
            for rel in TARGET_CLASSES:
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))
        res = subprocess.run(
            [java, "-cp", cp + cp_sep + str(tdir), "PatchGlitchCoreW4", str(work), str(check_only).lower(), *TARGET_CLASSES],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            print(res.stdout, end="")
        if res.stderr:
            print(res.stderr, end="", file=sys.stderr)
        if check_only:
            return res.returncode, {}
        if res.returncode != 0:
            raise RuntimeError(f"PatchGlitchCoreW4 failed rc={res.returncode}")
        return 0, {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def apply_jar(jar_path: Path) -> None:
    rc, _ = run_asm(jar_path, True)
    if rc == 0:
        print(f"UP_TO_DATE {jar_path}")
        return
    _, replacements = run_asm(jar_path, False)
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    rc2, _ = run_asm(jar_path, True)
    if rc2 != 0:
        raise RuntimeError(f"Post-apply check failed rc={rc2}")
    print(f"APPLIED_OK {jar_path} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_s18_gl_st_") as tmp:
        c1 = Path(tmp) / "a.jar"
        c2 = Path(tmp) / "b.jar"
        shutil.copy2(jar_path, c1)
        rc_pre, _ = run_asm(c1, True)
        apply_jar(c1)
        s1 = sha256_file(c1)
        rc_post, _ = run_asm(c1, True)
        apply_jar(c1)
        s1b = sha256_file(c1)
        idem = (rc_post == 0 and s1 == s1b)

        shutil.copy2(jar_path, c2)
        apply_jar(c2)
        s2 = sha256_file(c2)
        det = (s1 == s2)

        neg_jar = Path(tmp) / "neg.jar"
        shutil.copy2(c1, neg_jar)
        rewrite_jar_atomic(neg_jar, {TARGET_CLASSES[0]: b"\x00\x01\x02\x03"})
        rc_neg, _ = run_asm(neg_jar, True)
        neg = rc_neg != 0
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={idem} DET={det} NEG={neg} sha={s1[:16]}")
        if not (idem and det and neg):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.check:
        rc, _ = run_asm(args.jar, True)
        sys.exit(rc)
    if args.apply:
        apply_jar(args.jar)
    if args.self_test:
        self_test(args.jar)


if __name__ == "__main__":
    main()
