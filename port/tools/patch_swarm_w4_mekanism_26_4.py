#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Mekanism-Suite-26.4.jar.

Wave 4 deep audit fixes (core Mekanism + bundled addons):
  1. ChemicalStackHelper.copyWithAmount(ChemicalStack, long):
     Replace Math.toIntExact(long) with Guava Ints.saturatedCast(long) so JEI
     stack copies above Integer.MAX_VALUE clamp instead of throwing ArithmeticException.
  2. VectorUtils.loadFromNBT(String, CompoundTag):
     Replace MC 26.4 Optional.get() chain with getCompoundOrEmpty + getDoubleOr(..., 0.0)
     so missing/partial NBT tags do not throw NoSuchElementException.
  3. CameraShake$1.decode(ByteBuf) & ChromaticAberration$1.decode(ByteBuf):
     Bounds-check Anchor$AnchorType ordinal byte before array indexing, throwing
     io.netty.handler.codec.DecoderException instead of ArrayIndexOutOfBoundsException.
  4. ODECM_BlockEntity.lambda$loadAdditional$0(String):
     Use Identifier.tryParse instead of Identifier.parse so malformed saved block IDs
     clear item to null instead of throwing IdentifierException during chunk load.
  5. ItemAdapter.decode(Json5Element):
     Use Identifier.tryParse instead of Identifier.parse so malformed JSON5 item IDs
     fall back to Items.AIR instead of throwing IdentifierException.
  6. TileEntityFactory.distributeItems(Collection) & TileEntityExtraFactory.distributeItems(Map):
     Skip size <= 1 (IF_ICMPGT) instead of only size == 1 (IF_ICMPNE) before dividing
     totalCount by processes.size().

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW frames,
CheckClassAdapter (non-reflective), BasicVerifier, and deterministic ZIP rewriting.

Usage:
  python -B port/tools/patch_swarm_w4_mekanism_26_4.py --check [jar]
  python -B port/tools/patch_swarm_w4_mekanism_26_4.py --apply [jar]
  python -B port/tools/patch_swarm_w4_mekanism_26_4.py --self-test [jar]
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

DEFAULT_JAR = Path("C:/oalgocraft/_build/merged-suites-v4/Mekanism-Suite-26.4.jar")

TARGET_CLASSES = [
    "mekanism/client/recipe_viewer/jei/ChemicalStackHelper.class",
    "it/hurts/shatterbyte/shatterlib/util/VectorUtils.class",
    "it/hurts/shatterbyte/shatterlib/module/camera_shake/CameraShake$1.class",
    "it/hurts/shatterbyte/shatterlib/module/chromatic_aberration/ChromaticAberration$1.class",
    "com/folumo/mekanism_lasers/common/block_entity/ODECM_BlockEntity.class",
    "it/hurts/shatterbyte/shatterlib/module/config/type/adapter/ItemAdapter.class",
    "mekanism/common/tile/factory/TileEntityFactory.class",
    "com/jerry/mekextras/common/tile/factory/TileEntityExtraFactory.class",
]

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchW4Mekanism {
    static final String ANCHOR_TYPE = "it/hurts/shatterbyte/shatterlib/util/anchor/Anchor$AnchorType";
    static final String ANCHOR_ARRAY = "[L" + ANCHOR_TYPE + ";";
    static final String DECODER_EXC = "io/netty/handler/codec/DecoderException";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String REGISTRIES = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DEF_REGISTRY = "net/minecraft/core/DefaultedRegistry";
    static final String JSON5_ELEM = "de/marhali/json5/Json5Element";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean patchChemicalStackHelper(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "copyWithAmount", "(Lmekanism/api/chemical/ChemicalStack;J)Lmekanism/api/chemical/ChemicalStack;");
        if (m == null) throw new IllegalStateException("Missing ChemicalStackHelper.copyWithAmount");
        boolean foundOld = false;
        boolean foundNew = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                if (mi.owner.equals("java/lang/Math") && mi.name.equals("toIntExact") && mi.desc.equals("(J)I")) {
                    foundOld = true;
                    if (!checkOnly) {
                        mi.owner = "com/google/common/primitives/Ints";
                        mi.name = "saturatedCast";
                        mi.itf = false;
                    }
                } else if (mi.owner.equals("com/google/common/primitives/Ints") && mi.name.equals("saturatedCast") && mi.desc.equals("(J)I")) {
                    foundNew = true;
                }
            }
        }
        if (foundOld) return true;
        if (foundNew) return false;
        throw new IllegalStateException("Unexpected bytecode in ChemicalStackHelper.copyWithAmount");
    }

    static boolean patchVectorUtils(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "loadFromNBT", "(Ljava/lang/String;L" + COMPOUND_TAG + ";)L" + VEC3 + ";");
        if (m == null) throw new IllegalStateException("Missing VectorUtils.loadFromNBT");
        boolean already = false;
        boolean old = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(COMPOUND_TAG) && mi.name.equals("getDoubleOr")) already = true;
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("get")) old = true;
        }
        if (already && !old) return false;
        if (!old) throw new IllegalStateException("Unexpected bytecode in VectorUtils.loadFromNBT");
        if (checkOnly) return true;

        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + COMPOUND_TAG + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new TypeInsnNode(Opcodes.NEW, VEC3));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new LdcInsnNode("x"));
        ins.add(new InsnNode(Opcodes.DCONST_0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getDoubleOr", "(Ljava/lang/String;D)D", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new LdcInsnNode("y"));
        ins.add(new InsnNode(Opcodes.DCONST_0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getDoubleOr", "(Ljava/lang/String;D)D", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new LdcInsnNode("z"));
        ins.add(new InsnNode(Opcodes.DCONST_0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getDoubleOr", "(Ljava/lang/String;D)D", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.clear();
        m.instructions.add(ins);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.maxStack = 9;
        m.maxLocals = 3;
        return true;
    }

    static boolean patchAnchorDecode(ClassNode cn, String classLabel, boolean checkOnly) {
        String helperName = "oalgo$anchorType";
        String helperDesc = "(" + ANCHOR_ARRAY + "I)L" + ANCHOR_TYPE + ";";
        MethodNode m = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("decode") && mn.desc.startsWith("(Lio/netty/buffer/ByteBuf;)")) {
                m = mn;
                break;
            }
        }
        if (m == null) throw new IllegalStateException("Missing decode(ByteBuf) in " + classLabel);
        if (hasMethod(cn, helperName, helperDesc)) return false;

        AbstractInsnNode targetAaload = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ANCHOR_TYPE) && mi.name.equals("values") && mi.desc.equals("()" + ANCHOR_ARRAY)) {
                AbstractInsnNode cur = n.getNext();
                for (int k = 0; k < 8 && cur != null; k++, cur = cur.getNext()) {
                    if (cur.getOpcode() == Opcodes.AALOAD) {
                        targetAaload = cur;
                        break;
                    }
                }
                break;
            }
        }
        if (targetAaload == null) throw new IllegalStateException("Missing AnchorType.values()[idx] in " + classLabel);
        if (checkOnly) return true;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode ok = new LabelNode();
        LabelNode bad = new LabelNode();
        InsnList h = helper.instructions;
        h.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFLT, bad));
        h.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ok));
        h.add(bad);
        h.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ANCHOR_ARRAY, Opcodes.INTEGER}, 0, new Object[]{}));
        h.add(new TypeInsnNode(Opcodes.NEW, DECODER_EXC));
        h.add(new InsnNode(Opcodes.DUP));
        h.add(new LdcInsnNode("Invalid AnchorType ordinal: "));
        h.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(I)Ljava/lang/String;", false));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        h.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DECODER_EXC, "<init>", "(Ljava/lang/String;)V", false));
        h.add(new InsnNode(Opcodes.ATHROW));
        h.add(ok);
        h.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ANCHOR_ARRAY, Opcodes.INTEGER}, 0, new Object[]{}));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.add(new InsnNode(Opcodes.AALOAD));
        h.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 4;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        m.instructions.set(targetAaload, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        return true;
    }

    static boolean patchOdecmLoad(ClassNode cn, boolean checkOnly) {
        String helperName = "oalgo$resolveBlock";
        String helperDesc = "(Ljava/lang/String;)L" + BLOCK + ";";
        MethodNode m = findMethod(cn, "lambda$loadAdditional$0", "(Ljava/lang/String;)V");
        if (m == null) throw new IllegalStateException("Missing ODECM_BlockEntity.lambda$loadAdditional$0");
        if (hasMethod(cn, helperName, helperDesc)) return false;

        boolean hasParse = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER) && mi.name.equals("parse")) {
                hasParse = true;
                break;
            }
        }
        if (!hasParse) throw new IllegalStateException("Unexpected bytecode in ODECM_BlockEntity.lambda$loadAdditional$0");
        if (checkOnly) return true;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode nonNull = new LabelNode();
        LabelNode notAir = new LabelNode();
        InsnList h = helper.instructions;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
        h.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(new InsnNode(Opcodes.ARETURN));
        h.add(nonNull);
        h.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", IDENTIFIER}, 0, new Object[]{}));
        h.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "BLOCK", "L" + DEF_REGISTRY + ";"));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REGISTRY, "getValue", "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true));
        h.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
        h.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
        h.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notAir));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(new InsnNode(Opcodes.ARETURN));
        h.add(notAir);
        h.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/lang/String", IDENTIFIER, BLOCK}, 0, new Object[]{}));
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 3;
        cn.methods.add(helper);

        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "item", "L" + BLOCK + ";"));
        ins.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(ins);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.maxStack = 2;
        m.maxLocals = 2;
        return true;
    }

    static boolean patchItemAdapter(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "decode", "(L" + JSON5_ELEM + ";)L" + ITEM + ";");
        if (m == null) throw new IllegalStateException("Missing ItemAdapter.decode");
        boolean hasParse = false;
        boolean hasTryParse = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER)) {
                if (mi.name.equals("parse")) hasParse = true;
                if (mi.name.equals("tryParse")) hasTryParse = true;
            }
        }
        if (!hasParse && hasTryParse) return false;
        if (!hasParse) throw new IllegalStateException("Unexpected bytecode in ItemAdapter.decode");
        if (checkOnly) return true;

        LabelNode validId = new LabelNode();
        LabelNode hasItem = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JSON5_ELEM, "getAsString", "()Ljava/lang/String;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, validId));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(validId);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, JSON5_ELEM, IDENTIFIER}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", "L" + DEF_REGISTRY + ";"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REGISTRY, "containsKey", "(L" + IDENTIFIER + ";)Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFNE, hasItem));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(hasItem);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, JSON5_ELEM, IDENTIFIER}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", "L" + DEF_REGISTRY + ";"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REGISTRY, "getValue", "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        ins.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.clear();
        m.instructions.add(ins);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.maxStack = 2;
        m.maxLocals = 3;
        return true;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n != null ? n.getNext() : null;
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static boolean patchFactoryDistribute(ClassNode cn, String desc, String label, boolean checkOnly) {
        MethodNode m = findMethod(cn, "distributeItems", desc);
        if (m == null) throw new IllegalStateException("Missing distributeItems in " + label);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size") && mi.desc.equals("()I")) {
                AbstractInsnNode p1 = nextReal(n);
                AbstractInsnNode p2 = nextReal(p1);
                AbstractInsnNode p3 = nextReal(p2);
                if (p1 != null && p1.getOpcode() == Opcodes.ISTORE
                        && p2 != null && p2.getOpcode() == Opcodes.ILOAD
                        && p3 != null && p3.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode br = nextReal(p3);
                    if (br instanceof JumpInsnNode j) {
                        if (j.getOpcode() == Opcodes.IF_ICMPGT) return false;
                        if (j.getOpcode() == Opcodes.IF_ICMPNE) {
                            if (!checkOnly) {
                                m.instructions.set(j, new JumpInsnNode(Opcodes.IF_ICMPGT, j.label));
                            }
                            return true;
                        }
                    }
                }
            }
        }
        throw new IllegalStateException("Unexpected bytecode in distributeItems of " + label);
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
            case "mekanism/client/recipe_viewer/jei/ChemicalStackHelper.class" -> patchChemicalStackHelper(cn, checkOnly);
            case "it/hurts/shatterbyte/shatterlib/util/VectorUtils.class" -> patchVectorUtils(cn, checkOnly);
            case "it/hurts/shatterbyte/shatterlib/module/camera_shake/CameraShake$1.class" -> patchAnchorDecode(cn, entry, checkOnly);
            case "it/hurts/shatterbyte/shatterlib/module/chromatic_aberration/ChromaticAberration$1.class" -> patchAnchorDecode(cn, entry, checkOnly);
            case "com/folumo/mekanism_lasers/common/block_entity/ODECM_BlockEntity.class" -> patchOdecmLoad(cn, checkOnly);
            case "it/hurts/shatterbyte/shatterlib/module/config/type/adapter/ItemAdapter.class" -> patchItemAdapter(cn, checkOnly);
            case "mekanism/common/tile/factory/TileEntityFactory.class" -> patchFactoryDistribute(cn, "(Ljava/util/Collection;)V", entry, checkOnly);
            case "com/jerry/mekextras/common/tile/factory/TileEntityExtraFactory.class" -> patchFactoryDistribute(cn, "(Ljava/util/Map;)V", entry, checkOnly);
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
    with tempfile.TemporaryDirectory(prefix="w4mek_") as tmp:
        td = Path(tmp)
        src = td / "PatchW4Mekanism.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([str(javac_bin), "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for idx, entry in enumerate(TARGET_CLASSES, start=2):
                (td / f"in_{idx}.class").write_bytes(zf.read(entry))
        r = subprocess.run(
            [str(java_bin), "-cp", f"{td}{os.pathsep}{cp}", "PatchW4Mekanism", mode, str(td), *TARGET_CLASSES],
            capture_output=True,
            text=True,
        )
        if mode == "apply" and r.returncode != 0:
            raise RuntimeError(f"PatchW4Mekanism failed (rc={r.returncode}):\n{r.stdout}\n{r.stderr}")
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
    with tempfile.TemporaryDirectory(prefix="w4mek_st_") as tmp:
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
