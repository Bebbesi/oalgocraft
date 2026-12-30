#!/usr/bin/env python3
"""Deterministic, idempotent server/client helper split patcher (MC 26.4 / Java 25).

Fixes two dedicated-server NoClassDefFoundError hazards where shared Oalgo* optimization
helpers mixed server-called static methods with client-only helper methods:

  1. EnderIO-Suite-26.4.jar:
     - Moves client-only `collectPartQuads` and `extractSpriteData` (which reference
       `BlockStateModelPart`, `BakedQuad`, and `BakedColors`) out of
       `com/enderio/enderio/foundation/util/OalgoEnderIoAuditHelper` into
       `com/enderio/enderio/foundation/util/OalgoEnderIoAuditClientHelper`.
     - Retargets `INVOKESTATIC` call sites in
       `com/enderio/enderio/client/content/paint/model/port/PaintedBlockStateModel`.
     - Rebuilds `OalgoEnderIoAuditHelper` with a minimal constant pool (0 client refs).

  2. GeckoLib-Suite-26.4.jar:
     - Moves client-only `optionalRotateZYX`, `providePositionsToListeners`,
       `transformToBone`, `prepBoneChain`, fields `TL_QUAT` and `TL_LISTENER`, their
       `<clinit>` `ThreadLocal.withInitial(...)` initializers, and nested class
       `ListenerScratch` out of `com/geckolib/util/OalgoGeckoScratch` into
       `com/geckolib/util/OalgoGeckoClientScratch` (and `$ListenerScratch`).
     - Retargets `INVOKESTATIC` call sites in `com/geckolib/util/RenderUtil`
       (leaving common `translateMatrix` and `EMPTY_*`/`oalgo$S18_PATCHED` on
       `OalgoGeckoScratch`).
     - Drops `OalgoGeckoScratch$ListenerScratch.class` and rebuilds `OalgoGeckoScratch`
       with a minimal constant pool (0 client / PoseStack / RenderPassInfo / RenderUtil refs).

Strict invariants:
  - ClassReader.accept(cn, 0) ONLY (no EXPAND_FRAMES)
  - ClassWriter.COMPUTE_MAXS ONLY (no COMPUTE_FRAMES)
  - CheckClassAdapter + BasicVerifier + duplicate (name, desc) check
  - Strips .SF/.RSA/.DSA/.EC, preserves ZIP_STORED on META-INF/jarjar/*.jar & META-INF/jars/*.jar
  - Deterministic, idempotent, atomic replace

Usage:
  py -3.14 -B port/tools/patch_s70_server_split_helpers_26_4.py --check <mods_dir_or_jars...> [--asm-dir <path>]
  py -3.14 -B port/tools/patch_s70_server_split_helpers_26_4.py --apply <mods_dir_or_jars...> [--asm-dir <path>]
Exit codes: 0 patched/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_SUITE_JARS = (
    "EnderIO-Suite-26.4.jar",
    "GeckoLib-Suite-26.4.jar",
)

EIO_OLD = "com/enderio/enderio/foundation/util/OalgoEnderIoAuditHelper"
EIO_NEW = "com/enderio/enderio/foundation/util/OalgoEnderIoAuditClientHelper"
EIO_CALLER = "com/enderio/enderio/client/content/paint/model/port/PaintedBlockStateModel"
EIO_MOVED_METHODS = ("collectPartQuads", "extractSpriteData")
EIO_FORBIDDEN_PREFIXES = (
    "net/minecraft/client/",
    "com/mojang/blaze3d/",
    "org/lwjgl/glfw/",
    "net/neoforged/neoforge/client/",
)

GL_OLD = "com/geckolib/util/OalgoGeckoScratch"
GL_OLD_INNER = "com/geckolib/util/OalgoGeckoScratch$ListenerScratch"
GL_NEW = "com/geckolib/util/OalgoGeckoClientScratch"
GL_NEW_INNER = "com/geckolib/util/OalgoGeckoClientScratch$ListenerScratch"
GL_CALLER = "com/geckolib/util/RenderUtil"
GL_MOVED_CALLS = ("optionalRotateZYX", "providePositionsToListeners", "transformToBone")
GL_MOVED_METHODS = (*GL_MOVED_CALLS, "prepBoneChain")
GL_MOVED_FIELDS = ("TL_QUAT", "TL_LISTENER")
GL_FORBIDDEN_SUBSTRINGS = (
    "net/minecraft/client/",
    "com/mojang/blaze3d/",
    "org/lwjgl/glfw/",
    "net/neoforged/neoforge/client/",
    "com/geckolib/renderer/base/RenderPassInfo",
    "com/geckolib/util/RenderUtil",
    "ListenerScratch",
    "TL_QUAT",
    "TL_LISTENER",
)

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.commons.ClassRemapper;
import org.objectweb.asm.commons.Remapper;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InnerClassNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS70ServerSplitHelpers264 {
    private static final String EIO_OLD = "com/enderio/enderio/foundation/util/OalgoEnderIoAuditHelper";
    private static final String EIO_NEW = "com/enderio/enderio/foundation/util/OalgoEnderIoAuditClientHelper";
    private static final Set<String> EIO_MOVED_METHODS = Set.of("collectPartQuads", "extractSpriteData");
    private static final String[] EIO_FORBIDDEN = {
        "net/minecraft/client/",
        "com/mojang/blaze3d/",
        "org/lwjgl/glfw/",
        "net/neoforged/neoforge/client/"
    };

    private static final String GL_OLD = "com/geckolib/util/OalgoGeckoScratch";
    private static final String GL_OLD_INNER = "com/geckolib/util/OalgoGeckoScratch$ListenerScratch";
    private static final String GL_NEW = "com/geckolib/util/OalgoGeckoClientScratch";
    private static final String GL_NEW_INNER = "com/geckolib/util/OalgoGeckoClientScratch$ListenerScratch";
    private static final Set<String> GL_MOVED_CALLS = Set.of(
        "optionalRotateZYX",
        "providePositionsToListeners",
        "transformToBone"
    );
    private static final Set<String> GL_MOVED_METHODS = Set.of(
        "optionalRotateZYX",
        "providePositionsToListeners",
        "transformToBone",
        "prepBoneChain"
    );
    private static final Set<String> GL_MOVED_FIELDS = Set.of("TL_QUAT", "TL_LISTENER");
    private static final String[] GL_FORBIDDEN = {
        "net/minecraft/client/",
        "com/mojang/blaze3d/",
        "org/lwjgl/glfw/",
        "net/neoforged/neoforge/client/",
        "com/geckolib/renderer/base/RenderPassInfo",
        "com/geckolib/util/RenderUtil",
        "ListenerScratch",
        "TL_QUAT",
        "TL_LISTENER"
    };

    private static void ensureUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    private static void verifyBytecode(byte[] out, String label) throws Exception {
        ClassReader verifyReader = new ClassReader(out);
        verifyReader.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vcn = new ClassNode(Opcodes.ASM9);
        verifyReader.accept(vcn, 0);
        ensureUniqueMembers(vcn);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Exception ex) {
                throw new IllegalStateException("BasicVerifier failed in " + label + "." + m.name + m.desc, ex);
            }
        }
    }

    private static List<String> readCpUtf8s(byte[] classBytes) {
        int cpCount = ((classBytes[8] & 0xFF) << 8) | (classBytes[9] & 0xFF);
        int pos = 10;
        List<String> out = new ArrayList<>();
        for (int i = 1; i < cpCount; i++) {
            int tag = classBytes[pos++] & 0xFF;
            switch (tag) {
                case 1 -> {
                    int len = ((classBytes[pos] & 0xFF) << 8) | (classBytes[pos + 1] & 0xFF);
                    pos += 2;
                    out.add(new String(classBytes, pos, len, java.nio.charset.StandardCharsets.UTF_8));
                    pos += len;
                }
                case 3, 4, 9, 10, 11, 12, 17, 18 -> pos += 4;
                case 5, 6 -> {
                    pos += 8;
                    i++;
                }
                case 7, 8, 16, 19, 20 -> pos += 2;
                case 15 -> pos += 3;
                default -> throw new IllegalStateException("Unknown CP tag " + tag + " at index " + i);
            }
        }
        return out;
    }

    private static void assertNoForbiddenCp(byte[] classBytes, String label, String[] forbidden) {
        for (String s : readCpUtf8s(classBytes)) {
            for (String f : forbidden) {
                if (s.contains(f)) {
                    throw new IllegalStateException("Forbidden CP ref '" + f + "' remained in " + label + ": " + s);
                }
            }
        }
    }

    private static void addPrivateInit(ClassNode cn) {
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new org.objectweb.asm.tree.VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);
    }

    private static void addReferencedTypesFromDesc(String descOrSig, Set<String> out) {
        if (descOrSig == null) {
            return;
        }
        int idx = 0;
        while (idx < descOrSig.length()) {
            int l = descOrSig.indexOf('L', idx);
            if (l < 0) {
                break;
            }
            int semi = descOrSig.indexOf(';', l + 1);
            int lt = descOrSig.indexOf('<', l + 1);
            int end = semi;
            if (lt >= 0 && (end < 0 || lt < end)) {
                end = lt;
            }
            if (end < 0) {
                break;
            }
            out.add(descOrSig.substring(l + 1, end));
            idx = end + 1;
        }
    }

    private static Set<String> collectReferencedTypes(List<FieldNode> fields, List<MethodNode> methods) {
        Set<String> types = new HashSet<>();
        for (FieldNode f : fields) {
            addReferencedTypesFromDesc(f.desc, types);
            addReferencedTypesFromDesc(f.signature, types);
        }
        for (MethodNode m : methods) {
            addReferencedTypesFromDesc(m.desc, types);
            addReferencedTypesFromDesc(m.signature, types);
            for (AbstractInsnNode insn : m.instructions) {
                if (insn instanceof TypeInsnNode ti) {
                    types.add(ti.desc);
                } else if (insn instanceof FieldInsnNode fi) {
                    types.add(fi.owner);
                    addReferencedTypesFromDesc(fi.desc, types);
                } else if (insn instanceof MethodInsnNode mi) {
                    types.add(mi.owner);
                    addReferencedTypesFromDesc(mi.desc, types);
                } else if (insn instanceof InvokeDynamicInsnNode idi) {
                    addReferencedTypesFromDesc(idi.desc, types);
                    types.add("java/lang/invoke/MethodHandles$Lookup");
                }
            }
        }
        return types;
    }

    private static boolean startsWithAny(String s, String[] prefixes) {
        for (String p : prefixes) {
            if (s.startsWith(p)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode prevRealInsn(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getPrevious();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static int retargetCalls(ClassNode cn, String oldOwner, String newOwner, Set<String> methodNames) {
        int count = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode insn : m.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && oldOwner.equals(mi.owner)
                        && methodNames.contains(mi.name)) {
                    mi.owner = newOwner;
                    count++;
                }
            }
        }
        return count;
    }

    private static void patchEnderIo(Path oldIn, Path callerIn, Path oldOut, Path newOut, Path callerOut) throws Exception {
        ClassReader oldCr = new ClassReader(Files.readAllBytes(oldIn));
        ClassNode oldCn = new ClassNode(Opcodes.ASM9);
        oldCr.accept(oldCn, 0);

        List<MethodNode> moved = new ArrayList<>();
        Iterator<MethodNode> mit = oldCn.methods.iterator();
        while (mit.hasNext()) {
            MethodNode m = mit.next();
            if (EIO_MOVED_METHODS.contains(m.name)) {
                moved.add(m);
                mit.remove();
            }
        }
        if (moved.size() != EIO_MOVED_METHODS.size()) {
            throw new IllegalStateException("Expected " + EIO_MOVED_METHODS.size() + " moved EIO methods, found " + moved.size());
        }

        ClassNode newCn = new ClassNode(Opcodes.ASM9);
        newCn.visit(
            oldCn.version,
            Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
            EIO_NEW,
            null,
            "java/lang/Object",
            null
        );
        newCn.visitSource("OalgoEnderIoAuditClientHelper.java", null);
        addPrivateInit(newCn);
        newCn.methods.addAll(moved);

        Set<String> refTypes = collectReferencedTypes(List.of(), moved);
        if (oldCn.innerClasses != null) {
            Iterator<InnerClassNode> icit = oldCn.innerClasses.iterator();
            while (icit.hasNext()) {
                InnerClassNode ic = icit.next();
                if (refTypes.contains(ic.name)) {
                    newCn.innerClasses.add(new InnerClassNode(ic.name, ic.outerName, ic.innerName, ic.access));
                }
                if (startsWithAny(ic.name, EIO_FORBIDDEN)) {
                    icit.remove();
                }
            }
        }

        ClassWriter oldCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        oldCn.accept(oldCw);
        byte[] oldBytes = oldCw.toByteArray();
        verifyBytecode(oldBytes, EIO_OLD);
        assertNoForbiddenCp(oldBytes, EIO_OLD, EIO_FORBIDDEN);

        ClassWriter newCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        newCn.accept(newCw);
        byte[] newBytes = newCw.toByteArray();
        verifyBytecode(newBytes, EIO_NEW);

        ClassReader callerCr = new ClassReader(Files.readAllBytes(callerIn));
        ClassNode callerCn = new ClassNode(Opcodes.ASM9);
        callerCr.accept(callerCn, 0);
        int retargeted = retargetCalls(callerCn, EIO_OLD, EIO_NEW, EIO_MOVED_METHODS);
        if (retargeted <= 0) {
            throw new IllegalStateException("Expected >0 retargeted calls in " + callerCn.name + ", found " + retargeted);
        }
        ClassWriter callerCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        callerCn.accept(callerCw);
        byte[] callerBytes = callerCw.toByteArray();
        verifyBytecode(callerBytes, callerCn.name);

        Files.write(oldOut, oldBytes);
        Files.write(newOut, newBytes);
        Files.write(callerOut, callerBytes);
        System.out.println("JAVA_OK enderIO moved=" + moved.size() + " retargeted=" + retargeted);
    }

    private static void patchGeckoLib(
            Path oldIn,
            Path oldInnerIn,
            Path callerIn,
            Path oldOut,
            Path newOut,
            Path newInnerOut,
            Path callerOut
    ) throws Exception {
        ClassReader oldCr = new ClassReader(Files.readAllBytes(oldIn));
        ClassNode oldCn = new ClassNode(Opcodes.ASM9);
        oldCr.accept(oldCn, 0);

        List<FieldNode> movedFields = new ArrayList<>();
        Iterator<FieldNode> fit = oldCn.fields.iterator();
        while (fit.hasNext()) {
            FieldNode f = fit.next();
            if (GL_MOVED_FIELDS.contains(f.name)) {
                movedFields.add(f);
                fit.remove();
            }
        }
        if (movedFields.size() != GL_MOVED_FIELDS.size()) {
            throw new IllegalStateException("Expected " + GL_MOVED_FIELDS.size() + " moved GL fields, found " + movedFields.size());
        }

        List<MethodNode> movedMethods = new ArrayList<>();
        MethodNode oldClinit = null;
        Iterator<MethodNode> mit = oldCn.methods.iterator();
        while (mit.hasNext()) {
            MethodNode m = mit.next();
            if (GL_MOVED_METHODS.contains(m.name)) {
                movedMethods.add(m);
                mit.remove();
            } else if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                oldClinit = m;
            }
        }
        if (movedMethods.size() != GL_MOVED_METHODS.size()) {
            throw new IllegalStateException("Expected " + GL_MOVED_METHODS.size() + " moved GL methods, found " + movedMethods.size());
        }
        if (oldClinit == null) {
            throw new IllegalStateException("Missing <clinit> in " + GL_OLD);
        }

        MethodNode movedClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        int extracted = 0;
        for (AbstractInsnNode insn : oldClinit.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && GL_OLD.equals(fi.owner)
                    && GL_MOVED_FIELDS.contains(fi.name)) {
                AbstractInsnNode withInitial = prevRealInsn(fi);
                if (!(withInitial instanceof MethodInsnNode mi)
                        || mi.getOpcode() != Opcodes.INVOKESTATIC
                        || !"java/lang/ThreadLocal".equals(mi.owner)
                        || !"withInitial".equals(mi.name)) {
                    throw new IllegalStateException("Unexpected init pattern before PUTSTATIC " + fi.name);
                }
                AbstractInsnNode indy = prevRealInsn(mi);
                if (!(indy instanceof InvokeDynamicInsnNode)) {
                    throw new IllegalStateException("Unexpected indy before ThreadLocal.withInitial for " + fi.name);
                }
                movedClinit.instructions.add(indy.clone(null));
                movedClinit.instructions.add(mi.clone(null));
                movedClinit.instructions.add(fi.clone(null));
                oldClinit.instructions.remove(indy);
                oldClinit.instructions.remove(mi);
                oldClinit.instructions.remove(fi);
                extracted++;
            }
        }
        if (extracted != GL_MOVED_FIELDS.size()) {
            throw new IllegalStateException("Expected " + GL_MOVED_FIELDS.size() + " extracted <clinit> blocks, found " + extracted);
        }
        movedClinit.instructions.add(new InsnNode(Opcodes.RETURN));

        for (AbstractInsnNode insn : oldClinit.instructions) {
            if (insn instanceof InvokeDynamicInsnNode) {
                throw new IllegalStateException("Unexpected INVOKEDYNAMIC left in " + GL_OLD + ".<clinit>");
            }
            if (insn instanceof FieldInsnNode fi && GL_MOVED_FIELDS.contains(fi.name)) {
                throw new IllegalStateException("Unexpected ref to " + fi.name + " left in " + GL_OLD + ".<clinit>");
            }
        }

        Remapper remapper = new Remapper(Opcodes.ASM9) {
            @Override
            public String map(String internalName) {
                if (GL_OLD.equals(internalName)) {
                    return GL_NEW;
                }
                if (GL_OLD_INNER.equals(internalName)) {
                    return GL_NEW_INNER;
                }
                return internalName;
            }
        };

        ClassNode newCn = new ClassNode(Opcodes.ASM9);
        newCn.visit(
            oldCn.version,
            Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
            GL_NEW,
            null,
            "java/lang/Object",
            null
        );
        newCn.visitSource("OalgoGeckoClientScratch.java", null);
        addPrivateInit(newCn);

        ClassVisitor remapping = new ClassRemapper(newCn, remapper);
        for (FieldNode f : movedFields) {
            f.accept(remapping);
        }
        for (MethodNode m : movedMethods) {
            m.accept(remapping);
        }
        movedClinit.accept(remapping);
        newCn.visitNestMember(GL_NEW_INNER);

        List<MethodNode> movedWithClinit = new ArrayList<>(movedMethods);
        movedWithClinit.add(movedClinit);
        Set<String> refTypes = collectReferencedTypes(movedFields, movedWithClinit);
        if (oldCn.innerClasses != null) {
            Iterator<InnerClassNode> icit = oldCn.innerClasses.iterator();
            while (icit.hasNext()) {
                InnerClassNode ic = icit.next();
                if (GL_OLD_INNER.equals(ic.name)) {
                    newCn.visitInnerClass(GL_NEW_INNER, GL_NEW, ic.innerName, ic.access);
                    icit.remove();
                    continue;
                }
                if (refTypes.contains(ic.name)) {
                    newCn.visitInnerClass(ic.name, ic.outerName, ic.innerName, ic.access);
                }
                if (ic.name.startsWith("com/mojang/blaze3d/")
                        || ic.name.startsWith("com/geckolib/renderer/base/RenderPassInfo")
                        || "java/lang/invoke/MethodHandles$Lookup".equals(ic.name)) {
                    icit.remove();
                }
            }
        }
        if (oldCn.nestMembers != null) {
            oldCn.nestMembers.remove(GL_OLD_INNER);
            if (oldCn.nestMembers.isEmpty()) {
                oldCn.nestMembers = null;
            }
        }

        ClassReader innerCr = new ClassReader(Files.readAllBytes(oldInnerIn));
        ClassWriter innerCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        innerCr.accept(new ClassRemapper(innerCw, remapper), 0);
        byte[] newInnerBytes = innerCw.toByteArray();
        verifyBytecode(newInnerBytes, GL_NEW_INNER);

        ClassWriter oldCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        oldCn.accept(oldCw);
        byte[] oldBytes = oldCw.toByteArray();
        verifyBytecode(oldBytes, GL_OLD);
        assertNoForbiddenCp(oldBytes, GL_OLD, GL_FORBIDDEN);

        ClassWriter newCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        newCn.accept(newCw);
        byte[] newBytes = newCw.toByteArray();
        verifyBytecode(newBytes, GL_NEW);

        ClassReader callerCr = new ClassReader(Files.readAllBytes(callerIn));
        ClassNode callerCn = new ClassNode(Opcodes.ASM9);
        callerCr.accept(callerCn, 0);
        int retargeted = retargetCalls(callerCn, GL_OLD, GL_NEW, GL_MOVED_CALLS);
        if (retargeted != GL_MOVED_CALLS.size()) {
            throw new IllegalStateException("Expected " + GL_MOVED_CALLS.size() + " retargeted calls in " + callerCn.name + ", found " + retargeted);
        }
        ClassWriter callerCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        callerCn.accept(callerCw);
        byte[] callerBytes = callerCw.toByteArray();
        verifyBytecode(callerBytes, callerCn.name);

        Files.write(oldOut, oldBytes);
        Files.write(newOut, newBytes);
        Files.write(newInnerOut, newInnerBytes);
        Files.write(callerOut, callerBytes);
        System.out.println("JAVA_OK geckoLib movedMethods=" + movedMethods.size() + " movedFields=" + movedFields.size() + " retargeted=" + retargeted);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("enderio".equals(mode)) {
            patchEnderIo(Path.of(args[1]), Path.of(args[2]), Path.of(args[3]), Path.of(args[4]), Path.of(args[5]));
        } else if ("geckolib".equals(mode)) {
            patchGeckoLib(
                Path.of(args[1]),
                Path.of(args[2]),
                Path.of(args[3]),
                Path.of(args[4]),
                Path.of(args[5]),
                Path.of(args[6]),
                Path.of(args[7])
            );
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode + " " + Arrays.toString(args));
        }
    }
}
"""


def _read_cp_info(raw: bytes) -> tuple[list[str], set[tuple[str, str]]]:
    """Return (utf8_strings, set of (owner, name) for Methodref entries)."""
    cp_count = struct.unpack_from(">H", raw, 8)[0]
    pos = 10
    utf8s: dict[int, str] = {}
    classes: dict[int, int] = {}
    nats: dict[int, tuple[int, int]] = {}
    methodrefs: list[tuple[int, int]] = []
    i = 1
    while i < cp_count:
        tag = raw[pos]
        pos += 1
        if tag == 1:
            ln = struct.unpack_from(">H", raw, pos)[0]
            pos += 2
            utf8s[i] = raw[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif tag in (3, 4, 9, 11, 17, 18):
            pos += 4
        elif tag == 10:
            c_idx, nt_idx = struct.unpack_from(">HH", raw, pos)
            methodrefs.append((c_idx, nt_idx))
            pos += 4
        elif tag == 12:
            n_idx, d_idx = struct.unpack_from(">HH", raw, pos)
            nats[i] = (n_idx, d_idx)
            pos += 4
        elif tag in (5, 6):
            pos += 8
            i += 1
        elif tag == 7:
            classes[i] = struct.unpack_from(">H", raw, pos)[0]
            pos += 2
        elif tag in (8, 16, 19, 20):
            pos += 2
        elif tag == 15:
            pos += 3
        else:
            raise ValueError(f"Unsupported CP tag {tag} at {i}")
        i += 1
    mrefs: set[tuple[str, str]] = set()
    for c_idx, nt_idx in methodrefs:
        owner = utf8s.get(classes.get(c_idx, -1), "")
        name = utf8s.get(nats.get(nt_idx, (-1, -1))[0], "")
        mrefs.add((owner, name))
    return list(utf8s.values()), mrefs


def _is_jarjar_entry(name: str) -> bool:
    low = name.lower()
    return low.endswith(".jar") and (
        low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")
    )


def _rewrite_jar(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
    deletions: set[str],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(
                tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename) or info.filename in deletions:
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jarjar_entry(info.filename):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = info.compress_type
                    write_zip_entry(zout, out_info, data)
                for name in sorted(additions):
                    if name in seen:
                        raise ValueError(f"Addition already exists in {jar_path.name}: {name}")
                    out_info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    out_info.external_attr = 0o644 << 16
                    write_zip_entry(zout, out_info, additions[name])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _compile_java_helper(tdir: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = tdir / "PatchS70ServerSplitHelpers264.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
    return java, f"{tdir}{os.pathsep}{asm_cp}"


def _detect_kind(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if f"{EIO_OLD}.class" in names and f"{EIO_CALLER}.class" in names:
        return "enderio"
    if f"{GL_OLD}.class" in names and f"{GL_CALLER}.class" in names:
        return "geckolib"
    raise ValueError(f"No recognized mixed helper target in {jar_path}")


def check_jar(jar_path: Path) -> tuple[bool, str]:
    kind = _detect_kind(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if kind == "enderio":
            old_raw = zf.read(f"{EIO_OLD}.class")
            caller_raw = zf.read(f"{EIO_CALLER}.class")
            old_utf8, _ = _read_cp_info(old_raw)
            _, caller_mrefs = _read_cp_info(caller_raw)
            has_new = f"{EIO_NEW}.class" in names
            old_bad = [s for s in old_utf8 if any(p in s for p in EIO_FORBIDDEN_PREFIXES) or s in EIO_MOVED_METHODS]
            caller_old = [m for m in EIO_MOVED_METHODS if (EIO_OLD, m) in caller_mrefs]
            caller_new = [m for m in EIO_MOVED_METHODS if (EIO_NEW, m) in caller_mrefs]
            ok = has_new and not old_bad and not caller_old and len(caller_new) == len(EIO_MOVED_METHODS)
            return ok, f"new={has_new} old_bad={len(old_bad)} caller_old={len(caller_old)} caller_new={len(caller_new)}"

        old_raw = zf.read(f"{GL_OLD}.class")
        caller_raw = zf.read(f"{GL_CALLER}.class")
        old_utf8, _ = _read_cp_info(old_raw)
        _, caller_mrefs = _read_cp_info(caller_raw)
        has_new = f"{GL_NEW}.class" in names
        has_new_inner = f"{GL_NEW_INNER}.class" in names
        has_old_inner = f"{GL_OLD_INNER}.class" in names
        old_bad = [
            s
            for s in old_utf8
            if any(p in s for p in GL_FORBIDDEN_SUBSTRINGS) or s in GL_MOVED_METHODS
        ]
        caller_old = [m for m in GL_MOVED_CALLS if (GL_OLD, m) in caller_mrefs]
        caller_new = [m for m in GL_MOVED_CALLS if (GL_NEW, m) in caller_mrefs]
        keeps_common = (GL_OLD, "translateMatrix") in caller_mrefs
        ok = (
            has_new
            and has_new_inner
            and not has_old_inner
            and not old_bad
            and not caller_old
            and len(caller_new) == len(GL_MOVED_CALLS)
            and keeps_common
        )
        return ok, (
            f"new={has_new} new_inner={has_new_inner} old_inner={has_old_inner} "
            f"old_bad={len(old_bad)} caller_old={len(caller_old)} caller_new={len(caller_new)} common={keeps_common}"
        )


def apply_jar(jar_path: Path, asm_dir: str | None) -> tuple[bool, str]:
    ok, detail = check_jar(jar_path)
    if ok:
        return False, detail
    kind = _detect_kind(jar_path)
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_s70_split_") as td:
        tdir = Path(td)
        java, cp = _compile_java_helper(tdir, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zf:
            if kind == "enderio":
                old_in = tdir / "eio_old.in.class"
                caller_in = tdir / "eio_caller.in.class"
                old_out = tdir / "eio_old.out.class"
                new_out = tdir / "eio_new.out.class"
                caller_out = tdir / "eio_caller.out.class"
                old_in.write_bytes(zf.read(f"{EIO_OLD}.class"))
                caller_in.write_bytes(zf.read(f"{EIO_CALLER}.class"))
                subprocess.run(
                    [java, "-cp", cp, "PatchS70ServerSplitHelpers264", "enderio",
                     str(old_in), str(caller_in), str(old_out), str(new_out), str(caller_out)],
                    check=True,
                )
                replacements = {
                    f"{EIO_OLD}.class": old_out.read_bytes(),
                    f"{EIO_CALLER}.class": caller_out.read_bytes(),
                }
                additions = {f"{EIO_NEW}.class": new_out.read_bytes()}
                deletions: set[str] = set()
            else:
                old_in = tdir / "gl_old.in.class"
                old_inner_in = tdir / "gl_inner.in.class"
                caller_in = tdir / "gl_caller.in.class"
                old_out = tdir / "gl_old.out.class"
                new_out = tdir / "gl_new.out.class"
                new_inner_out = tdir / "gl_new_inner.out.class"
                caller_out = tdir / "gl_caller.out.class"
                old_in.write_bytes(zf.read(f"{GL_OLD}.class"))
                old_inner_in.write_bytes(zf.read(f"{GL_OLD_INNER}.class"))
                caller_in.write_bytes(zf.read(f"{GL_CALLER}.class"))
                subprocess.run(
                    [java, "-cp", cp, "PatchS70ServerSplitHelpers264", "geckolib",
                     str(old_in), str(old_inner_in), str(caller_in),
                     str(old_out), str(new_out), str(new_inner_out), str(caller_out)],
                    check=True,
                )
                replacements = {
                    f"{GL_OLD}.class": old_out.read_bytes(),
                    f"{GL_CALLER}.class": caller_out.read_bytes(),
                }
                additions = {
                    f"{GL_NEW}.class": new_out.read_bytes(),
                    f"{GL_NEW_INNER}.class": new_inner_out.read_bytes(),
                }
                deletions = {f"{GL_OLD_INNER}.class"}
    _rewrite_jar(jar_path, replacements, additions, deletions)
    ok_after, detail_after = check_jar(jar_path)
    if not ok_after:
        raise RuntimeError(f"Post-apply check failed for {jar_path.name}: {detail_after}")
    return True, detail_after


def _expand_targets(raw_paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in raw_paths:
        p = Path(raw)
        if p.is_dir():
            for name in DEFAULT_SUITE_JARS:
                cand = p / name
                if not cand.is_file():
                    raise FileNotFoundError(f"Missing target JAR in directory {p}: {name}")
                jars.append(cand)
        elif p.is_file():
            jars.append(p)
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Split client-only methods out of OalgoEnderIoAuditHelper and OalgoGeckoScratch."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or JAR(s) to check")
    mode.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or JAR(s) to patch")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9 jars folder")
    args = parser.parse_args()

    try:
        targets = _expand_targets(args.check if args.check else args.apply)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        all_ok = True
        for jar in targets:
            try:
                ok, detail = check_jar(jar)
            except Exception as exc:
                print(f"ERROR {jar}: {exc}", file=sys.stderr)
                return 2
            print(f"CHECK {jar.name}: {'APPLIED' if ok else 'MISSING'} ({detail})")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    for jar in targets:
        try:
            changed, detail = apply_jar(jar, args.asm_dir)
            digest = sha256_file(jar)
        except Exception as exc:
            print(f"ERROR {jar}: {exc}", file=sys.stderr)
            return 2
        print(f"APPLY {jar.name}: {'PATCHED' if changed else 'ALREADY_APPLIED'} sha256={digest} ({detail})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
