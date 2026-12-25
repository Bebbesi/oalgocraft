#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ExtremeReactors-Suite-26.4.jar.

Wave 4 deep audit fixes (zerocore + bigreactors):
  1. CodeHelper.optionalGetOr(Optional, Optional):
     Fix eager b.get() evaluation in a.orElse(b.get()) so present first Optional
     does not throw NoSuchElementException when fallback Optional is empty.
  2. ModContainer.onContainerDataSync(CompoundTag, HolderLookup$Provider):
     Use Identifier.tryParse instead of Identifier.parse so malformed sync packet IDs
     do not throw IdentifierException.
  3. FilterManager.loadComponentFromNBT(HolderLookup$Provider, CompoundTag):
     Use Identifier.tryParse + null-guarded factory lookup so malformed filter NBT IDs
     return Optional.empty() instead of crashing with IdentifierException.
  4. ModeratorsRegistry.lambda$removeFluid$0(String):
     Use Identifier.tryParse + null check so malformed fluid IDs do not throw.
  5. ModCodecs$2.decode(RegistryFriendlyByteBuf):
     Reject negative VarInt counts with DecoderException (instead of negative
     ObjectArrayList capacity) and fall back to HolderSet.empty() on missing tag
     instead of throwing NoSuchElementException.
  6. ReactorComputerPeripheral.lambda$populateMethods$24:
     Guard map values with instanceof Number (else IllegalArgumentException) instead
     of blind (Double) cast throwing ClassCastException/NullPointerException.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW frames,
CheckClassAdapter (non-reflective), BasicVerifier, and deterministic ZIP rewriting.

Usage:
  python -B port/tools/patch_swarm_w4_er_26_4.py --check [jar]
  python -B port/tools/patch_swarm_w4_er_26_4.py --apply [jar]
  python -B port/tools/patch_swarm_w4_er_26_4.py --self-test [jar]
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

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path("C:/oalgocraft/_build/merged-suites-v2/ExtremeReactors-Suite-26.4.jar")

TARGET_CLASSES = [
    "it/zerono/mods/zerocore/lib/CodeHelper.class",
    "it/zerono/mods/zerocore/lib/item/inventory/container/ModContainer.class",
    "it/zerono/mods/zerocore/lib/item/inventory/filter/FilterManager.class",
    "it/zerono/mods/extremereactors/api/reactor/ModeratorsRegistry.class",
    "it/zerono/mods/zerocore/lib/data/ModCodecs$2.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/computer/ReactorComputerPeripheral.class",
]

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchW4ER {
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String OPTIONAL = "java/util/Optional";
    static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    static final String DECODER_EXC = "io/netty/handler/codec/DecoderException";
    static final String IAE = "java/lang/IllegalArgumentException";
    static final String NUMBER = "java/lang/Number";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean patchCodeHelper(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "optionalGetOr", "(Ljava/util/Optional;Ljava/util/Optional;)Ljava/lang/Object;");
        if (m == null) throw new IllegalStateException("Missing CodeHelper.optionalGetOr");
        boolean hasIsPresent = false;
        boolean hasOrElse = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(OPTIONAL)) {
                if (mi.name.equals("isPresent")) hasIsPresent = true;
                if (mi.name.equals("orElse")) hasOrElse = true;
            }
        }
        if (hasIsPresent && !hasOrElse) return false;
        if (!hasOrElse) throw new IllegalStateException("Unexpected bytecode in CodeHelper.optionalGetOr");
        if (checkOnly) return true;

        LabelNode useSecond = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, useSecond));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(useSecond);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{OPTIONAL, OPTIONAL}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.clear();
        m.instructions.add(ins);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.maxStack = 1;
        m.maxLocals = 2;
        return true;
    }

    static boolean patchModContainerSync(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "onContainerDataSync", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)V");
        if (m == null) throw new IllegalStateException("Missing ModContainer.onContainerDataSync");
        boolean foundOld = false;
        boolean foundNew = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER) && mi.desc.equals("(Ljava/lang/String;)L" + IDENTIFIER + ";")) {
                if (mi.name.equals("parse")) {
                    foundOld = true;
                    if (!checkOnly) {
                        mi.name = "tryParse";
                    }
                } else if (mi.name.equals("tryParse")) {
                    foundNew = true;
                }
            }
        }
        if (foundOld) return true;
        if (foundNew) return false;
        throw new IllegalStateException("Unexpected bytecode in ModContainer.onContainerDataSync");
    }

    static boolean patchFilterManager(ClassNode cn, boolean checkOnly) {
        String helperName = "oalgo$safeGetFactory";
        String helperDesc = "(L" + cn.name + ";L" + IDENTIFIER + ";)Ljava/util/Optional;";
        MethodNode m = findMethod(cn, "loadComponentFromNBT", "(Lnet/minecraft/core/HolderLookup$Provider;Lnet/minecraft/nbt/CompoundTag;)Ljava/util/Optional;");
        if (m == null) throw new IllegalStateException("Missing FilterManager.loadComponentFromNBT");
        if (hasMethod(cn, helperName, helperDesc)) return false;

        MethodInsnNode parseCall = null;
        MethodInsnNode getFactoryCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(IDENTIFIER) && mi.name.equals("parse") && mi.desc.equals("(Ljava/lang/String;)L" + IDENTIFIER + ";")) {
                    parseCall = mi;
                } else if (mi.owner.equals(cn.name) && mi.name.equals("getFactory") && mi.desc.equals("(L" + IDENTIFIER + ";)Ljava/util/Optional;")) {
                    getFactoryCall = mi;
                }
            }
        }
        if (parseCall == null || getFactoryCall == null) {
            throw new IllegalStateException("Unexpected bytecode in FilterManager.loadComponentFromNBT");
        }
        if (checkOnly) return true;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode nonNull = new LabelNode();
        InsnList h = helper.instructions;
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPTIONAL, "empty", "()Ljava/util/Optional;", false));
        h.add(new InsnNode(Opcodes.ARETURN));
        h.add(nonNull);
        h.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, IDENTIFIER}, 0, new Object[]{}));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFactory", "(L" + IDENTIFIER + ";)Ljava/util/Optional;", false));
        h.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        parseCall.name = "tryParse";
        m.instructions.set(getFactoryCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        return true;
    }

    static boolean patchModeratorsRegistry(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "lambda$removeFluid$0", "(Ljava/lang/String;)V");
        if (m == null) throw new IllegalStateException("Missing ModeratorsRegistry.lambda$removeFluid$0");
        boolean hasParse = false;
        boolean hasTryParse = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER)) {
                if (mi.name.equals("parse")) hasParse = true;
                if (mi.name.equals("tryParse")) hasTryParse = true;
            }
        }
        if (!hasParse && hasTryParse) return false;
        if (!hasParse) throw new IllegalStateException("Unexpected bytecode in ModeratorsRegistry.lambda$removeFluid$0");
        if (checkOnly) return true;

        LabelNode done = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, done));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "s_moderatorFluidsData", "Ljava/util/Map;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(done);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", IDENTIFIER}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(ins);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.maxStack = 2;
        m.maxLocals = 2;
        return true;
    }

    static boolean patchModCodecs2(ClassNode cn, boolean checkOnly) {
        String countHelper = "oalgo$readNonNegativeCount";
        String countDesc = "(Lio/netty/buffer/ByteBuf;)I";
        String emptyHelper = "oalgo$orElseEmpty";
        String emptyDesc = "(Ljava/util/Optional;)Ljava/lang/Object;";
        MethodNode m = findMethod(cn, "decode", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)L" + HOLDER_SET + ";");
        if (m == null) throw new IllegalStateException("Missing ModCodecs$2.decode");
        if (hasMethod(cn, countHelper, countDesc) && hasMethod(cn, emptyHelper, emptyDesc)) return false;

        MethodInsnNode varIntRead = null;
        MethodInsnNode orElseThrow = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals("net/minecraft/network/VarInt") && mi.name.equals("read") && mi.desc.equals(countDesc)) {
                    varIntRead = mi;
                } else if (mi.owner.equals(OPTIONAL) && mi.name.equals("orElseThrow") && mi.desc.equals("()Ljava/lang/Object;")) {
                    orElseThrow = mi;
                }
            }
        }
        if (varIntRead == null || orElseThrow == null) {
            throw new IllegalStateException("Unexpected bytecode in ModCodecs$2.decode");
        }
        if (checkOnly) return true;

        MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, countHelper, countDesc, null, null);
        LabelNode ok = new LabelNode();
        InsnList i1 = h1.instructions;
        i1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/VarInt", "read", countDesc, false));
        i1.add(new VarInsnNode(Opcodes.ISTORE, 1));
        i1.add(new VarInsnNode(Opcodes.ILOAD, 1));
        i1.add(new JumpInsnNode(Opcodes.IFGE, ok));
        i1.add(new TypeInsnNode(Opcodes.NEW, DECODER_EXC));
        i1.add(new InsnNode(Opcodes.DUP));
        i1.add(new LdcInsnNode("Negative HolderSet count: "));
        i1.add(new VarInsnNode(Opcodes.ILOAD, 1));
        i1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(I)Ljava/lang/String;", false));
        i1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        i1.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DECODER_EXC, "<init>", "(Ljava/lang/String;)V", false));
        i1.add(new InsnNode(Opcodes.ATHROW));
        i1.add(ok);
        i1.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"io/netty/buffer/ByteBuf", Opcodes.INTEGER}, 0, new Object[]{}));
        i1.add(new VarInsnNode(Opcodes.ILOAD, 1));
        i1.add(new InsnNode(Opcodes.IRETURN));
        h1.maxStack = 4;
        h1.maxLocals = 2;
        cn.methods.add(h1);

        MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, emptyHelper, emptyDesc, null, null);
        InsnList i2 = h2.instructions;
        i2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        // HolderSet is an interface -> itf MUST be true!
        i2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER_SET, "empty", "()L" + HOLDER_SET + ";", true));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        i2.add(new InsnNode(Opcodes.ARETURN));
        h2.maxStack = 2;
        h2.maxLocals = 1;
        cn.methods.add(h2);

        m.instructions.set(varIntRead, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, countHelper, countDesc, false));
        m.instructions.set(orElseThrow, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, emptyHelper, emptyDesc, false));
        return true;
    }

    static boolean patchReactorComputerPeripheral(ClassNode cn, boolean checkOnly) {
        String helperName = "oalgo$toControlRodDouble";
        String helperDesc = "(Ljava/lang/Object;)D";
        MethodNode m = findMethod(cn, "lambda$populateMethods$24", "(Lit/zerono/mods/extremereactors/gamecontent/multiblock/reactor/MultiblockReactor;[Ljava/lang/Object;)V");
        if (m == null) throw new IllegalStateException("Missing ReactorComputerPeripheral.lambda$populateMethods$24");
        if (hasMethod(cn, helperName, helperDesc)) return false;

        List<AbstractInsnNode[]> sites = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/lang/Double")) {
                AbstractInsnNode nxt = ti.getNext();
                if (nxt instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL && mi.owner.equals("java/lang/Double") && mi.name.equals("doubleValue") && mi.desc.equals("()D")) {
                    sites.add(new AbstractInsnNode[]{ti, mi});
                }
            }
        }
        if (sites.size() != 2) {
            throw new IllegalStateException("Expected 2 Double cast sites in ReactorComputerPeripheral.lambda$populateMethods$24, found " + sites.size());
        }
        if (checkOnly) return true;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode bad = new LabelNode();
        InsnList h = helper.instructions;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new TypeInsnNode(Opcodes.INSTANCEOF, NUMBER));
        h.add(new JumpInsnNode(Opcodes.IFEQ, bad));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new TypeInsnNode(Opcodes.CHECKCAST, NUMBER));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NUMBER, "doubleValue", "()D", false));
        h.add(new InsnNode(Opcodes.DRETURN));
        h.add(bad);
        h.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        h.add(new TypeInsnNode(Opcodes.NEW, IAE));
        h.add(new InsnNode(Opcodes.DUP));
        h.add(new LdcInsnNode("Invalid control rod level value in setControlRodsLevels()"));
        h.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IAE, "<init>", "(Ljava/lang/String;)V", false));
        h.add(new InsnNode(Opcodes.ATHROW));
        helper.maxStack = 3;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        for (AbstractInsnNode[] pair : sites) {
            m.instructions.remove(pair[0]);
            m.instructions.set(pair[1], new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        }
        return true;
    }

    static byte[] verifyAndWrite(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + cn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        ClassVisitor check = new CheckClassAdapter(cw, false);
        cn.accept(check);
        return cw.toByteArray();
    }

    static boolean process(String entry, byte[] data, boolean checkOnly, Path outFile) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = switch (entry) {
            case "it/zerono/mods/zerocore/lib/CodeHelper.class" -> patchCodeHelper(cn, checkOnly);
            case "it/zerono/mods/zerocore/lib/item/inventory/container/ModContainer.class" -> patchModContainerSync(cn, checkOnly);
            case "it/zerono/mods/zerocore/lib/item/inventory/filter/FilterManager.class" -> patchFilterManager(cn, checkOnly);
            case "it/zerono/mods/extremereactors/api/reactor/ModeratorsRegistry.class" -> patchModeratorsRegistry(cn, checkOnly);
            case "it/zerono/mods/zerocore/lib/data/ModCodecs$2.class" -> patchModCodecs2(cn, checkOnly);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/computer/ReactorComputerPeripheral.class" -> patchReactorComputerPeripheral(cn, checkOnly);
            default -> throw new IllegalArgumentException("Unknown entry: " + entry);
        };
        if (changed && !checkOnly) {
            Files.write(outFile, verifyAndWrite(cn));
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path work = Path.of(args[1]);
        boolean checkOnly = mode.equals("check");
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String entry = args[i];
            Path inFile = work.resolve("in_" + i + ".class");
            Path outFile = work.resolve("out_" + i + ".class");
            boolean ch = process(entry, Files.readAllBytes(inFile), checkOnly, outFile);
            if (ch) {
                pending++;
                System.out.println((checkOnly ? "PENDING " : "PATCHED ") + entry);
            } else {
                System.out.println("OK " + entry);
            }
        }
        System.exit(checkOnly && pending > 0 ? 1 : 0);
    }
}
"""


def _check_jij_and_dups(jar_path: Path) -> tuple[int, list[str], str | None]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
        return dups, bad_jij, zf.testzip()


def _run_java(mode: str, jar_path: Path) -> tuple[int, dict[str, bytes], str]:
    asm_jars = find_asm_jars()
    javac_bin, java_bin = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="w4er_") as tmp:
        td = Path(tmp)
        src = td / "PatchW4ER.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([str(javac_bin), "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for idx, entry in enumerate(TARGET_CLASSES, start=2):
                (td / f"in_{idx}.class").write_bytes(zf.read(entry))
        r = subprocess.run(
            [str(java_bin), "-cp", f"{td}{os.pathsep}{cp}", "PatchW4ER", mode, str(td), *TARGET_CLASSES],
            capture_output=True,
            text=True,
        )
        if mode == "apply" and r.returncode != 0:
            raise RuntimeError(f"PatchW4ER failed (rc={r.returncode}):\n{r.stdout}\n{r.stderr}")
        repls: dict[str, bytes] = {}
        if mode == "apply":
            for idx, entry in enumerate(TARGET_CLASSES, start=2):
                out_f = td / f"out_{idx}.class"
                if out_f.exists():
                    repls[entry] = out_f.read_bytes()
        return r.returncode, repls, r.stdout + r.stderr


def _apply_jar(jar_path: Path) -> tuple[bool, dict[str, bytes]]:
    rc, repls, out = _run_java("apply", jar_path)
    print(out, end="")
    if repls:
        rewrite_jar_atomic(jar_path, repls)
        verify_zip_integrity(jar_path)
        return True, repls
    return False, {}


def _check_jar(jar_path: Path) -> int:
    rc, _, out = _run_java("check", jar_path)
    print(out, end="")
    return rc


def _self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4er_st_") as tmp:
        td = Path(tmp)
        j1 = td / "copy1.jar"
        j2 = td / "copy2.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        neg_ok = (_check_jar(j1) == 1)
        _apply_jar(j1)
        h1 = sha256_file(j1)
        chk1 = (_check_jar(j1) == 0)

        changed2, _ = _apply_jar(j1)
        h1b = sha256_file(j1)
        idem_ok = (not changed2) and (h1 == h1b) and chk1

        _apply_jar(j2)
        h2 = sha256_file(j2)
        det_ok = (h1 == h2)

        dups, bad_jij, tzip = _check_jij_and_dups(j1)
        print(f"SELF-TEST: IDEM={idem_ok} DET={det_ok} NEG={neg_ok} testzip={tzip} dups={dups} bad_jij={bad_jij} sha256={h1}")
        if not (idem_ok and det_ok and neg_ok and tzip is None and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    jar_path = args.jar.resolve()
    if args.check:
        sys.exit(_check_jar(jar_path))
    if args.self_test:
        _self_test(jar_path)
        return
    before_sha = sha256_file(jar_path)
    changed, repls = _apply_jar(jar_path)
    after_sha = sha256_file(jar_path)
    dups, bad_jij, tzip = _check_jij_and_dups(jar_path)
    print(f"DONE changed={changed} modified_classes={len(repls)} before={before_sha} after={after_sha} size={jar_path.stat().st_size} testzip={tzip} dups={dups} bad_jij={bad_jij}")


if __name__ == "__main__":
    main()
