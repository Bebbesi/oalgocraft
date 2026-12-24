#!/usr/bin/env python3
"""Slice B (comforts/spectrelib JiJ + mysterious_mountain_lib) patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta:
1. comforts-neoforge-16.0.0+26.4.jar
   -> META-INF/jarjar/spectrelib-neoforge-0.22.0+26.2.jar (C2):
   - Removes the dead FriendlyByteBuf allocation and removed MC 26.4 call
     FriendlyByteBuf.writeMap(Map, StreamEncoder, StreamEncoder) in
     SpectreConfigNetwork.getConfigSync() (the buffer was never read; payloads
     are built directly via SpectreConfigPayload.STREAM_CODEC).
   - Stores the inner JiJ jar with ZipEntry.STORED + exact size + CRC32.
2. mysterious_mountain_lib-1.3.16-1.21.1.jar (C3):
   - Retargets TradeWithVillagerInvoker.throwHalfStackInvoker from
     (Villager, Set, LivingEntity)V to MC 26.4's
     (Villager, Predicate, LivingEntity)V signature.
   - Adds cn/mcmod_mmf/mmlib/utils/OalgoItemSetPredicate.class (Predicate<ItemStack>
     checking set.contains(stack.getItem()) with null guards) and updates
     TradeWithVillagerMixin.onTick to wrap the Set via OalgoItemSetPredicate.of.

Usage:
    python port/tools/patch_swarm_core_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_core_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
import zlib

from jar_tools import find_java_tools as find_jdk_pair

COMFORTS_JAR = "comforts-neoforge-16.0.0+26.4.jar"
SPECTRELIB_JIJ = "META-INF/jarjar/spectrelib-neoforge-0.22.0+26.2.jar"
MMLIB_JAR = "mysterious_mountain_lib-1.3.16-1.21.1.jar"
PREDICATE_ENTRY = "cn/mcmod_mmf/mmlib/utils/OalgoItemSetPredicate.class"
SIG_EXTS = (".SF", ".RSA", ".DSA", ".EC")

JAVA_ASM_SOURCE = r"""
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Enumeration;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;

public final class SwarmCoreAsmPatcher {
    private static final String COMFORTS_JAR = "comforts-neoforge-16.0.0+26.4.jar";
    private static final String SPECTRELIB_JIJ = "META-INF/jarjar/spectrelib-neoforge-0.22.0+26.2.jar";
    private static final String SPECTRE_NET = "com/illusivesoulworks/spectrelib/config/SpectreConfigNetwork.class";

    private static final String MMLIB_JAR = "mysterious_mountain_lib-1.3.16-1.21.1.jar";
    private static final String INVOKER_CLS = "cn/mcmod_mmf/mmlib/mixin/TradeWithVillagerInvoker.class";
    private static final String INVOKER_OWNER = "cn/mcmod_mmf/mmlib/mixin/TradeWithVillagerInvoker";
    private static final String MIXIN_CLS = "cn/mcmod_mmf/mmlib/mixin/TradeWithVillagerMixin.class";
    private static final String PRED_OWNER = "cn/mcmod_mmf/mmlib/utils/OalgoItemSetPredicate";
    private static final String PRED_CLS = PRED_OWNER + ".class";

    private static final String OLD_THROW_DESC =
            "(Lnet/minecraft/world/entity/npc/villager/Villager;Ljava/util/Set;Lnet/minecraft/world/entity/LivingEntity;)V";
    private static final String NEW_THROW_DESC =
            "(Lnet/minecraft/world/entity/npc/villager/Villager;Ljava/util/function/Predicate;Lnet/minecraft/world/entity/LivingEntity;)V";
    private static final String NEW_THROW_SIG =
            "(Lnet/minecraft/world/entity/npc/villager/Villager;Ljava/util/function/Predicate<Lnet/minecraft/world/item/ItemStack;>;Lnet/minecraft/world/entity/LivingEntity;)V";
    private static final String WRITE_MAP_DESC =
            "(Ljava/util/Map;Lnet/minecraft/network/codec/StreamEncoder;Lnet/minecraft/network/codec/StreamEncoder;)V";

    private static final long FIXED_TIME = 1767225600000L; // 2026-01-01T00:00:00Z

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || (!"apply".equals(args[0]) && !"check".equals(args[0]))) {
            System.err.println("Usage: SwarmCoreAsmPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        Path modsDir = Path.of(args[1]);
        Path comforts = modsDir.resolve(COMFORTS_JAR);
        Path mmlib = modsDir.resolve(MMLIB_JAR);

        int failures = 0;
        if (!Files.isRegularFile(comforts)) {
            System.err.println("MISSING: " + comforts);
            failures++;
        } else {
            failures += apply ? applyComforts(comforts) : checkComforts(comforts);
        }

        if (!Files.isRegularFile(mmlib)) {
            System.err.println("MISSING: " + mmlib);
            failures++;
        } else {
            failures += apply ? applyMmlib(mmlib) : checkMmlib(mmlib);
        }

        System.exit(failures == 0 ? 0 : 1);
    }

    private static long crc32(byte[] data) {
        CRC32 crc = new CRC32();
        crc.update(data);
        return crc.getValue();
    }

    private static void writeStored(ZipOutputStream zos, String name, long time, byte[] data) throws IOException {
        ZipEntry ne = new ZipEntry(name);
        ne.setTime(time);
        ne.setMethod(ZipEntry.STORED);
        ne.setSize(data.length);
        ne.setCompressedSize(data.length);
        ne.setCrc(crc32(data));
        zos.putNextEntry(ne);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static void writePreservingMethod(ZipOutputStream zos, ZipEntry orig, byte[] data) throws IOException {
        if (orig.isDirectory()) {
            writeStored(zos, orig.getName(), orig.getTime(), new byte[0]);
        } else if (orig.getMethod() == ZipEntry.STORED) {
            writeStored(zos, orig.getName(), orig.getTime(), data);
        } else {
            ZipEntry ne = new ZipEntry(orig.getName());
            ne.setTime(orig.getTime());
            ne.setMethod(ZipEntry.DEFLATED);
            zos.putNextEntry(ne);
            zos.write(data);
            zos.closeEntry();
        }
    }

    private static void atomicReplace(Path tmp, Path dst) throws IOException {
        try {
            Files.move(tmp, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    private static byte[] readAll(ZipFile zf, ZipEntry e) throws IOException {
        try (InputStream is = zf.getInputStream(e)) {
            return is.readAllBytes();
        }
    }

    // ---- C2: comforts / spectrelib ----

    private static boolean hasDeadWriteMap(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("getConfigSync".equals(m.name) && "()Ljava/util/List;".equals(m.desc)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/network/FriendlyByteBuf".equals(mi.owner)
                            && "writeMap".equals(mi.name)
                            && WRITE_MAP_DESC.equals(mi.desc)) {
                        return true;
                    }
                    if (insn instanceof TypeInsnNode ti
                            && ti.getOpcode() == Opcodes.NEW
                            && "net/minecraft/network/FriendlyByteBuf".equals(ti.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean hasPayloadCtor(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("lambda$getConfigSync$1".equals(m.name)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof TypeInsnNode ti
                            && ti.getOpcode() == Opcodes.NEW
                            && "com/illusivesoulworks/spectrelib/config/SpectreConfigPayload".equals(ti.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchSpectreConfigNetwork(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (!hasDeadWriteMap(cn)) {
            return raw;
        }
        boolean modified = false;
        for (MethodNode m : cn.methods) {
            if (!"getConfigSync".equals(m.name) || !"()Ljava/util/List;".equals(m.desc)) {
                continue;
            }
            InsnList insns = m.instructions;
            AbstractInsnNode start = null;
            AbstractInsnNode end = null;
            for (AbstractInsnNode cur = insns.getFirst(); cur != null; cur = cur.getNext()) {
                if (start == null
                        && cur instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.NEW
                        && "net/minecraft/network/FriendlyByteBuf".equals(ti.desc)) {
                    start = cur;
                } else if (start != null
                        && cur instanceof MethodInsnNode mi
                        && "net/minecraft/network/FriendlyByteBuf".equals(mi.owner)
                        && "writeMap".equals(mi.name)
                        && WRITE_MAP_DESC.equals(mi.desc)) {
                    end = cur;
                    break;
                }
            }
            if (start == null || end == null) {
                throw new IllegalStateException("Unexpected SpectreConfigNetwork.getConfigSync bytecode layout");
            }
            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode cur = start; ; cur = cur.getNext()) {
                // Keep LabelNode and FrameNode intact so branch targets and StackMapTable frames stay valid.
                if (cur.getOpcode() >= 0) {
                    toRemove.add(cur);
                }
                if (cur == end) {
                    break;
                }
            }
            for (AbstractInsnNode r : toRemove) {
                insns.remove(r);
            }
            if (m.localVariables != null) {
                m.localVariables.removeIf(lv ->
                        lv.index == 1 && "Lnet/minecraft/network/FriendlyByteBuf;".equals(lv.desc));
            }
            modified = true;
        }
        if (!modified) {
            return raw;
        }
        // Do not pass ClassReader so unreferenced bootstrap methods / CP entries are dropped cleanly.
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchSpectreInnerJar(byte[] rawJar) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(rawJar.length);
        boolean changed = false;
        boolean sawNet = false;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(rawJar));
             ZipOutputStream zos = new ZipOutputStream(baos)) {
            ZipEntry e;
            while ((e = zis.getNextEntry()) != null) {
                String name = e.getName();
                byte[] data = e.isDirectory() ? new byte[0] : zis.readAllBytes();
                if (!e.isDirectory() && SPECTRE_NET.equals(name)) {
                    sawNet = true;
                    byte[] patched = patchSpectreConfigNetwork(data);
                    if (!Arrays.equals(data, patched)) {
                        data = patched;
                        changed = true;
                    }
                }
                writePreservingMethod(zos, e, data);
                zis.closeEntry();
            }
        }
        if (!sawNet) {
            throw new IllegalStateException("Missing " + SPECTRE_NET + " inside " + SPECTRELIB_JIJ);
        }
        return changed ? baos.toByteArray() : rawJar;
    }

    private static int applyComforts(Path jarPath) throws IOException {
        boolean needsWrite = false;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry jij = zf.getEntry(SPECTRELIB_JIJ);
            if (jij == null) {
                System.err.println("MISSING JIJ: " + COMFORTS_JAR + " -> " + SPECTRELIB_JIJ);
                return 1;
            }
            byte[] rawInner = readAll(zf, jij);
            byte[] patchedInner = patchSpectreInnerJar(rawInner);
            if (patchedInner != rawInner || jij.getMethod() != ZipEntry.STORED) {
                needsWrite = true;
            }
            if (!needsWrite) {
                System.out.println("OK (unchanged): " + COMFORTS_JAR);
                return 0;
            }
            Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".swarmcore.tmp");
            try {
                try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                    Set<String> seen = new LinkedHashSet<>();
                    Enumeration<? extends ZipEntry> en = zf.entries();
                    while (en.hasMoreElements()) {
                        ZipEntry e = en.nextElement();
                        if (!seen.add(e.getName())) {
                            continue;
                        }
                        if (SPECTRELIB_JIJ.equals(e.getName())) {
                            writeStored(zos, e.getName(), e.getTime(), patchedInner);
                        } else {
                            byte[] data = e.isDirectory() ? new byte[0] : readAll(zf, e);
                            writePreservingMethod(zos, e, data);
                        }
                    }
                }
                zf.close();
                atomicReplace(tmp, jarPath);
            } finally {
                Files.deleteIfExists(tmp);
            }
        }
        System.out.println("PATCHED: " + COMFORTS_JAR + " (inner " + SPECTRELIB_JIJ + " stored)");
        return 0;
    }

    private static int checkComforts(Path jarPath) throws IOException {
        int fails = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry jij = zf.getEntry(SPECTRELIB_JIJ);
            if (jij == null) {
                System.err.println("FAIL: missing " + SPECTRELIB_JIJ + " in " + COMFORTS_JAR);
                return 1;
            }
            if (jij.getMethod() != ZipEntry.STORED) {
                System.err.println("FAIL: " + SPECTRELIB_JIJ + " in " + COMFORTS_JAR + " is not STORED (method=" + jij.getMethod() + ")");
                fails++;
            }
            byte[] rawInner = readAll(zf, jij);
            if (jij.getSize() != rawInner.length || jij.getCompressedSize() != rawInner.length || jij.getCrc() != crc32(rawInner)) {
                System.err.println("FAIL: " + SPECTRELIB_JIJ + " size/CRC mismatch in " + COMFORTS_JAR);
                fails++;
            }
            boolean sawNet = false;
            try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(rawInner))) {
                ZipEntry e;
                while ((e = zis.getNextEntry()) != null) {
                    if (SPECTRE_NET.equals(e.getName())) {
                        sawNet = true;
                        ClassNode cn = new ClassNode();
                        new ClassReader(zis.readAllBytes()).accept(cn, 0);
                        if (hasDeadWriteMap(cn)) {
                            System.err.println("FAIL: " + SPECTRE_NET + " still contains dead FriendlyByteBuf/writeMap");
                            fails++;
                        }
                        if (!hasPayloadCtor(cn)) {
                            System.err.println("FAIL: " + SPECTRE_NET + " missing SpectreConfigPayload constructor");
                            fails++;
                        }
                    }
                    zis.closeEntry();
                }
            }
            if (!sawNet) {
                System.err.println("FAIL: missing " + SPECTRE_NET + " in " + SPECTRELIB_JIJ);
                fails++;
            }
        }
        return fails;
    }

    // ---- C3: mysterious_mountain_lib ----

    private static byte[] buildPredicateClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(
                Opcodes.V21,
                Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                PRED_OWNER,
                "Ljava/lang/Object;Ljava/util/function/Predicate<Lnet/minecraft/world/item/ItemStack;>;",
                "java/lang/Object",
                new String[] { "java/util/function/Predicate" });
        cw.visitField(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "items",
                "Ljava/util/Set;",
                "Ljava/util/Set<*>;",
                null).visitEnd();

        // public OalgoItemSetPredicate(Set<?> items)
        MethodVisitor init = cw.visitMethod(
                Opcodes.ACC_PUBLIC,
                "<init>",
                "(Ljava/util/Set;)V",
                "(Ljava/util/Set<*>;)V",
                null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, PRED_OWNER, "items", "Ljava/util/Set;");
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // public static Predicate<ItemStack> of(Set<?> items)
        MethodVisitor of = cw.visitMethod(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "of",
                "(Ljava/util/Set;)Ljava/util/function/Predicate;",
                "(Ljava/util/Set<*>;)Ljava/util/function/Predicate<Lnet/minecraft/world/item/ItemStack;>;",
                null);
        of.visitCode();
        of.visitTypeInsn(Opcodes.NEW, PRED_OWNER);
        of.visitInsn(Opcodes.DUP);
        of.visitVarInsn(Opcodes.ALOAD, 0);
        of.visitMethodInsn(Opcodes.INVOKESPECIAL, PRED_OWNER, "<init>", "(Ljava/util/Set;)V", false);
        of.visitInsn(Opcodes.ARETURN);
        of.visitMaxs(0, 0);
        of.visitEnd();

        // public boolean test(Object o)
        MethodVisitor test = cw.visitMethod(
                Opcodes.ACC_PUBLIC,
                "test",
                "(Ljava/lang/Object;)Z",
                null,
                null);
        test.visitCode();
        Label lFalsePop = new Label();
        Label lFalse = new Label();
        test.visitVarInsn(Opcodes.ALOAD, 1);
        test.visitTypeInsn(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack");
        test.visitJumpInsn(Opcodes.IFEQ, lFalse);
        test.visitVarInsn(Opcodes.ALOAD, 0);
        test.visitFieldInsn(Opcodes.GETFIELD, PRED_OWNER, "items", "Ljava/util/Set;");
        test.visitInsn(Opcodes.DUP);
        test.visitJumpInsn(Opcodes.IFNULL, lFalsePop);
        test.visitVarInsn(Opcodes.ALOAD, 1);
        test.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack");
        test.visitMethodInsn(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack",
                "getItem",
                "()Lnet/minecraft/world/item/Item;",
                false);
        test.visitMethodInsn(
                Opcodes.INVOKEINTERFACE,
                "java/util/Set",
                "contains",
                "(Ljava/lang/Object;)Z",
                true);
        test.visitInsn(Opcodes.IRETURN);
        test.visitLabel(lFalsePop);
        test.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[] { "java/util/Set" });
        test.visitInsn(Opcodes.POP);
        test.visitLabel(lFalse);
        test.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        test.visitInsn(Opcodes.ICONST_0);
        test.visitInsn(Opcodes.IRETURN);
        test.visitMaxs(0, 0);
        test.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] patchTradeWithVillagerInvoker(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        boolean foundMethod = false;
        for (MethodNode m : cn.methods) {
            if ("throwHalfStackInvoker".equals(m.name)) {
                foundMethod = true;
                if (OLD_THROW_DESC.equals(m.desc)) {
                    m.desc = NEW_THROW_DESC;
                    m.signature = NEW_THROW_SIG;
                    if (m.localVariables != null) {
                        for (LocalVariableNode lv : m.localVariables) {
                            if (lv.index == 1 && "Ljava/util/Set;".equals(lv.desc)) {
                                lv.desc = "Ljava/util/function/Predicate;";
                                lv.signature = "Ljava/util/function/Predicate<Lnet/minecraft/world/item/ItemStack;>;";
                            }
                        }
                    }
                    modified = true;
                } else if (!NEW_THROW_DESC.equals(m.desc)) {
                    throw new IllegalStateException("Unexpected throwHalfStackInvoker desc: " + m.desc);
                }
            }
        }
        if (!foundMethod) {
            throw new IllegalStateException("Missing throwHalfStackInvoker in " + INVOKER_CLS);
        }
        if (!modified) {
            return raw;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchTradeWithVillagerMixin(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        for (MethodNode m : cn.methods) {
            InsnList insns = m.instructions;
            for (AbstractInsnNode cur = insns.getFirst(); cur != null; cur = cur.getNext()) {
                if (cur instanceof MethodInsnNode mi
                        && INVOKER_OWNER.equals(mi.owner)
                        && "throwHalfStackInvoker".equals(mi.name)
                        && OLD_THROW_DESC.equals(mi.desc)) {
                    InsnList wrap = new InsnList();
                    wrap.add(new InsnNode(Opcodes.SWAP));
                    wrap.add(new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            PRED_OWNER,
                            "of",
                            "(Ljava/util/Set;)Ljava/util/function/Predicate;",
                            false));
                    wrap.add(new InsnNode(Opcodes.SWAP));
                    insns.insertBefore(mi, wrap);
                    mi.desc = NEW_THROW_DESC;
                    modified = true;
                }
            }
        }
        if (!modified) {
            return raw;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static int applyMmlib(Path jarPath) throws IOException {
        byte[] predBytes = buildPredicateClass();
        boolean changed = false;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry invEntry = zf.getEntry(INVOKER_CLS);
            ZipEntry mixEntry = zf.getEntry(MIXIN_CLS);
            if (invEntry == null || mixEntry == null) {
                System.err.println("MISSING mmlib mixin classes in " + MMLIB_JAR);
                return 1;
            }
            byte[] invRaw = readAll(zf, invEntry);
            byte[] invNew = patchTradeWithVillagerInvoker(invRaw);
            byte[] mixRaw = readAll(zf, mixEntry);
            byte[] mixNew = patchTradeWithVillagerMixin(mixRaw);
            ZipEntry existingPred = zf.getEntry(PRED_CLS);
            boolean needPred = existingPred == null || !Arrays.equals(readAll(zf, existingPred), predBytes);
            if (invNew != invRaw || mixNew != mixRaw || needPred) {
                changed = true;
            }
            if (!changed) {
                System.out.println("OK (unchanged): " + MMLIB_JAR);
                return 0;
            }
            Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".swarmcore.tmp");
            try {
                try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                    Set<String> seen = new LinkedHashSet<>();
                    Enumeration<? extends ZipEntry> en = zf.entries();
                    while (en.hasMoreElements()) {
                        ZipEntry e = en.nextElement();
                        String name = e.getName();
                        if (!seen.add(name)) {
                            continue;
                        }
                        if (INVOKER_CLS.equals(name)) {
                            writePreservingMethod(zos, e, invNew);
                        } else if (MIXIN_CLS.equals(name)) {
                            writePreservingMethod(zos, e, mixNew);
                        } else if (PRED_CLS.equals(name)) {
                            writePreservingMethod(zos, e, predBytes);
                        } else {
                            byte[] data = e.isDirectory() ? new byte[0] : readAll(zf, e);
                            writePreservingMethod(zos, e, data);
                        }
                    }
                    if (!seen.contains(PRED_CLS)) {
                        ZipEntry pe = new ZipEntry(PRED_CLS);
                        pe.setTime(FIXED_TIME);
                        pe.setMethod(ZipEntry.DEFLATED);
                        zos.putNextEntry(pe);
                        zos.write(predBytes);
                        zos.closeEntry();
                    }
                }
                zf.close();
                atomicReplace(tmp, jarPath);
            } finally {
                Files.deleteIfExists(tmp);
            }
        }
        System.out.println("PATCHED: " + MMLIB_JAR);
        return 0;
    }

    private static int checkMmlib(Path jarPath) throws IOException {
        int fails = 0;
        byte[] expectedPred = buildPredicateClass();
        boolean sawInvokerNew = false;
        boolean sawMixinNew = false;
        boolean sawMixinWrap = false;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry pred = zf.getEntry(PRED_CLS);
            if (pred == null || !Arrays.equals(readAll(zf, pred), expectedPred)) {
                System.err.println("FAIL: missing or mismatched " + PRED_CLS + " in " + MMLIB_JAR);
                fails++;
            }
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (!name.endsWith(".class") || e.isDirectory()) {
                    continue;
                }
                ClassNode cn = new ClassNode();
                new ClassReader(readAll(zf, e)).accept(cn, 0);
                if (INVOKER_CLS.equals(name)) {
                    for (MethodNode m : cn.methods) {
                        if ("throwHalfStackInvoker".equals(m.name)) {
                            if (NEW_THROW_DESC.equals(m.desc)) {
                                sawInvokerNew = true;
                            } else {
                                System.err.println("FAIL: " + INVOKER_CLS + " throwHalfStackInvoker has desc " + m.desc);
                                fails++;
                            }
                        }
                    }
                }
                for (MethodNode m : cn.methods) {
                    for (AbstractInsnNode cur = m.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                        if (cur instanceof MethodInsnNode mi) {
                            if (INVOKER_OWNER.equals(mi.owner) && "throwHalfStackInvoker".equals(mi.name)) {
                                if (OLD_THROW_DESC.equals(mi.desc)) {
                                    System.err.println("FAIL: stale Set-based call to throwHalfStackInvoker in " + name + "#" + m.name);
                                    fails++;
                                } else if (MIXIN_CLS.equals(name) && NEW_THROW_DESC.equals(mi.desc)) {
                                    sawMixinNew = true;
                                }
                            } else if (MIXIN_CLS.equals(name)
                                    && PRED_OWNER.equals(mi.owner)
                                    && "of".equals(mi.name)
                                    && "(Ljava/util/Set;)Ljava/util/function/Predicate;".equals(mi.desc)) {
                                sawMixinWrap = true;
                            }
                        }
                    }
                }
            }
        }
        if (!sawInvokerNew) {
            System.err.println("FAIL: " + INVOKER_CLS + " missing Predicate throwHalfStackInvoker");
            fails++;
        }
        if (!sawMixinNew || !sawMixinWrap) {
            System.err.println("FAIL: " + MIXIN_CLS + " missing adapted Predicate call/wrapper");
            fails++;
        }
        return fails;
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if asm_dir:
        candidates.append(Path(asm_dir))
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.extend([
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm",
        Path.home() / "AppData/Local/OalgoCraft/_client/libraries/org/ow2/asm",
    ])
    for cand in candidates:
        if cand.is_dir():
            jars = sorted(str(p) for p in cand.rglob("*.jar"))
            if jars:
                return jars
    return []


def run_asm_tool(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2
    javac_bin, java_bin = find_jdk_pair()
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_core_asm_") as tmp:
        src = Path(tmp) / "SwarmCoreAsmPatcher.java"
        src.write_text(JAVA_ASM_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "--release", "21", "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        return subprocess.run([java_bin, "-cp", run_cp, "SwarmCoreAsmPatcher", mode, str(mods_dir)]).returncode


def check_zip_hygiene(mods_dir: Path) -> int:
    problems = 0
    for fname in (COMFORTS_JAR, MMLIB_JAR):
        jp = mods_dir / fname
        if not jp.is_file():
            print(f"MISSING_JAR: {jp}", file=sys.stderr)
            problems += 1
            continue
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname}::{bad}", file=sys.stderr)
                problems += 1
            names = zf.namelist()
            names_set = set(names)
            if len(names) != len(names_set):
                print(f"DUPLICATE_ZIP_ENTRIES: {fname}", file=sys.stderr)
                problems += 1
            sigs = [n for n in names if n.upper().startswith("META-INF/") and n.upper().endswith(SIG_EXTS)]
            if sigs:
                print(f"SIGNED_JAR: {fname} -> {sigs}", file=sys.stderr)
                problems += 1
            for n in names:
                if n.endswith(".mixins.json") or (n.startswith("mixins.") and n.endswith(".json")):
                    obj = json.loads(zf.read(n).decode("utf-8"))
                    refmap = obj.get("refmap")
                    if isinstance(refmap, str) and refmap not in names_set:
                        print(f"MISSING_REFMAP: {fname}::{n} -> {refmap!r}", file=sys.stderr)
                        problems += 1
            if fname == COMFORTS_JAR:
                if SPECTRELIB_JIJ not in names_set:
                    print(f"MISSING_JIJ: {fname}::{SPECTRELIB_JIJ}", file=sys.stderr)
                    problems += 1
                else:
                    info = zf.getinfo(SPECTRELIB_JIJ)
                    raw = zf.read(SPECTRELIB_JIJ)
                    calc_crc = zlib.crc32(raw) & 0xFFFFFFFF
                    if info.compress_type != zipfile.ZIP_STORED:
                        print(f"JIJ_NOT_STORED: {fname}::{SPECTRELIB_JIJ} (type={info.compress_type})", file=sys.stderr)
                        problems += 1
                    if info.file_size != len(raw) or info.compress_size != len(raw) or info.CRC != calc_crc:
                        print(f"JIJ_CRC_OR_SIZE_MISMATCH: {fname}::{SPECTRELIB_JIJ}", file=sys.stderr)
                        problems += 1
                    with zipfile.ZipFile(io.BytesIO(raw), "r") as izf:
                        ibad = izf.testzip()
                        if ibad is not None:
                            print(f"CORRUPT_INNER_ZIP: {fname}::{SPECTRELIB_JIJ}::{ibad}", file=sys.stderr)
                            problems += 1
                        isigs = [
                            n for n in izf.namelist()
                            if n.upper().startswith("META-INF/") and n.upper().endswith(SIG_EXTS)
                        ]
                        if isigs:
                            print(f"SIGNED_INNER_JAR: {fname}::{SPECTRELIB_JIJ} -> {isigs}", file=sys.stderr)
                            problems += 1
            elif fname == MMLIB_JAR:
                if PREDICATE_ENTRY not in names_set:
                    print(f"MISSING_PREDICATE: {fname}::{PREDICATE_ENTRY}", file=sys.stderr)
                    problems += 1
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Patch and verify Slice B jars (comforts/spectrelib JiJ + mysterious_mountain_lib) for MC 26.4."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply Slice B patches in place inside mods/ directory.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify Slice B patches inside mods/ directory.")
    parser.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    mods_dir = Path(args.apply if args.apply is not None else args.check)
    if not mods_dir.is_dir():
        print(f"Directory not found: {mods_dir}", file=sys.stderr)
        return 1

    if args.apply is not None:
        return run_asm_tool("apply", mods_dir, args.asm_dir)

    problems = check_zip_hygiene(mods_dir)
    rc = run_asm_tool("check", mods_dir, args.asm_dir)
    if rc != 0:
        problems += 1
    print(f"Checked 2 Slice B jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
