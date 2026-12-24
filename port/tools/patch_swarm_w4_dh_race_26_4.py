#!/usr/bin/env python3
"""Swarm Wave 4 (MC 26.4 / NeoForge 26.4.0.32-beta) DistantHorizons N29 patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/DistantHorizons-3.4.1-26.4-fabric-neoforge.jar

Root cause (N29):
  DhClientServerLevel.<init> calls super(saveStructure, serverLevelWrapper,
  serverPlayerStateManager, false) (which launches FullDataUpdatePropagatorV2's
  background queue thread holding `this`) and serverLevelWrapper.setDhLevel(this)
  BEFORE assigning `this.clientside = new ClientLevelModule(this)` (pc 27).
  During this startup race window (~20 ms), the propagator thread can invoke
  DhClientServerLevel.isRendering() (line 104) while `this.clientside` is still
  null, throwing NullPointerException and logging an ERROR.

Fix (1 class, 10 single-read null-safe `this.clientside` call sites):
  com/seibel/distanthorizons/core/level/DhClientServerLevel.class
  - Replace each `this.clientside` dereference with a private static helper that
    checks the already-loaded reference once (zero double-read races, zero
    StackMapTable changes in caller methods, zero behavior change once non-null):
    * isRendering()Z & addDebugMenuStringsToList(List)V -> oalgo$isRendering (false)
    * clientTick()V                                     -> oalgo$clientTick (no-op)
    * startRenderer()V                                  -> oalgo$startRenderer (no-op)
    * stopRenderer()V                                   -> oalgo$stopRenderer (no-op)
    * clearRenderCache(Z)V                              -> oalgo$clearRenderCache (no-op)
    * getGenericRendererRegister()GenericRenderHandler  -> oalgo$getGenericRendererRegister (null)
    * getRenderBufferHandler()RenderBufferHandler       -> oalgo$getRenderBufferHandler (null)
    * onWorldGenTaskComplete(J)V                        -> oalgo$reloadPos (no-op)
    * close()V                                          -> oalgo$close (no-op; super/serverside still close)
  - Preserves every ZipEntry's original compress_type (including all 47 nested
    .jar entries as STORED with exact size, compressedSize, and CRC32).

Usage:
  python port/tools/patch_swarm_w4_dh_race_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_w4_dh_race_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import is_signature_entry

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
TARGET_JARS = (DH_JAR,)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmW4DhRacePatcher {
    private static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";

    private static final String OWNER = "com/seibel/distanthorizons/core/level/DhClientServerLevel";
    private static final String ENTRY = OWNER + ".class";
    private static final String CLM = "com/seibel/distanthorizons/core/level/ClientLevelModule";
    private static final String CRS = CLM + "$ClientRenderState";
    private static final String CLM_DESC = "L" + CLM + ";";
    private static final String GRH = "com/seibel/distanthorizons/core/render/renderer/GenericRenderHandler";
    private static final String RBH = "com/seibel/distanthorizons/core/render/RenderBufferHandler";
    private static final String ATOMIC_REF = "java/util/concurrent/atomic/AtomicReference";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmW4DhRacePatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (DH_JAR.equals(jarPath.getFileName().toString())) {
                problems += processJar(jarPath, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws IOException {
        String jarName = jarPath.getFileName().toString();
        byte[] replacement = null;
        boolean hasSignatures = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            ZipEntry ze = zf.getEntry(ENTRY);
            if (ze == null) {
                System.err.println("MISSING_CLASS: " + jarName + " :: " + ENTRY);
                return 1;
            }
            byte[] orig = readEntry(zf, ze);
            try {
                byte[] updated = patchDhClientServerLevel(orig);
                if (updated != null) {
                    if (apply) {
                        verifyClassStructure(updated, jarName + " :: " + ENTRY);
                        replacement = updated;
                    } else {
                        System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + ENTRY);
                        return 1;
                    }
                } else if (!apply) {
                    verifyClassStructure(orig, jarName + " :: " + ENTRY);
                }
            } catch (RuntimeException ex) {
                System.err.println("PATCH_ERROR: " + jarName + " :: " + ENTRY + " -> " + ex.getMessage());
                return 1;
            }
        }

        if (!apply || (replacement == null && !hasSignatures)) {
            return 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmw4dh.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = (replacement != null && ENTRY.equals(name)) ? replacement : readEntry(zf, in);
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + ENTRY + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return 0;
    }

    private static byte[] patchDhClientServerLevel(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;

        // 1. Direct invokevirtual ClientLevelModule.<m> -> invokestatic OWNER.oalgo$<m>
        changed |= swapVirtualCall(cn, "isRendering", "()Z",
            "isRendering", "()Z", "oalgo$isRendering", "(" + CLM_DESC + ")Z");
        changed |= swapVirtualCall(cn, "addDebugMenuStringsToList", "(Ljava/util/List;)V",
            "isRendering", "()Z", "oalgo$isRendering", "(" + CLM_DESC + ")Z");
        changed |= swapVirtualCall(cn, "clientTick", "()V",
            "clientTick", "()V", "oalgo$clientTick", "(" + CLM_DESC + ")V");
        changed |= swapVirtualCall(cn, "startRenderer", "()V",
            "startRenderer", "()V", "oalgo$startRenderer", "(" + CLM_DESC + ")V");
        changed |= swapVirtualCall(cn, "stopRenderer", "()V",
            "stopRenderer", "()V", "oalgo$stopRenderer", "(" + CLM_DESC + ")V");
        changed |= swapVirtualCall(cn, "clearRenderCache", "(Z)V",
            "clearRenderCache", "(Z)V", "oalgo$clearRenderCache", "(" + CLM_DESC + "Z)V");
        changed |= swapVirtualCall(cn, "onWorldGenTaskComplete", "(J)V",
            "reloadPos", "(J)V", "oalgo$reloadPos", "(" + CLM_DESC + "J)V");
        changed |= swapVirtualCall(cn, "close", "()V",
            "close", "()V", "oalgo$close", "(" + CLM_DESC + ")V");

        // 2. getGenericRendererRegister: single clientside field read -> helper
        changed |= delegateGetter(cn, "getGenericRendererRegister", "()L" + GRH + ";",
            "oalgo$getGenericRendererRegister", "(" + CLM_DESC + ")L" + GRH + ";",
            "genericRendererRegister");

        // 3. getRenderBufferHandler: single clientside field read -> helper
        changed |= delegateGetter(cn, "getRenderBufferHandler", "()L" + RBH + ";",
            "oalgo$getRenderBufferHandler", "(" + CLM_DESC + ")L" + RBH + ";",
            "ClientRenderStateRef");

        // 4. Add missing private static helpers
        if (findMethod(cn, "oalgo$isRendering", "(" + CLM_DESC + ")Z") == null) {
            cn.methods.add(buildIsRenderingHelper());
            changed = true;
        }
        changed |= ensureVoidNoArgHelper(cn, "oalgo$clientTick", "clientTick");
        changed |= ensureVoidNoArgHelper(cn, "oalgo$startRenderer", "startRenderer");
        changed |= ensureVoidNoArgHelper(cn, "oalgo$stopRenderer", "stopRenderer");
        changed |= ensureVoidNoArgHelper(cn, "oalgo$close", "close");
        if (findMethod(cn, "oalgo$clearRenderCache", "(" + CLM_DESC + "Z)V") == null) {
            cn.methods.add(buildClearRenderCacheHelper());
            changed = true;
        }
        if (findMethod(cn, "oalgo$reloadPos", "(" + CLM_DESC + "J)V") == null) {
            cn.methods.add(buildReloadPosHelper());
            changed = true;
        }
        if (findMethod(cn, "oalgo$getGenericRendererRegister", "(" + CLM_DESC + ")L" + GRH + ";") == null) {
            cn.methods.add(buildGenericRendererHelper());
            changed = true;
        }
        if (findMethod(cn, "oalgo$getRenderBufferHandler", "(" + CLM_DESC + ")L" + RBH + ";") == null) {
            cn.methods.add(buildRenderBufferHandlerHelper());
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean swapVirtualCall(
            ClassNode cn, String methodName, String methodDesc,
            String targetMethod, String targetDesc,
            String helperName, String helperDesc) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing " + OWNER + "." + methodName + methodDesc);
        }
        int already = 0;
        int swapped = 0;
        for (AbstractInsnNode n : realInsns(mn.instructions)) {
            if (isMethod(n, Opcodes.INVOKESTATIC, OWNER, helperName, helperDesc)) {
                already++;
            } else if (isMethod(n, Opcodes.INVOKEVIRTUAL, CLM, targetMethod, targetDesc)) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = OWNER;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                swapped++;
            }
        }
        if (swapped == 0) {
            if (already == 1) {
                return false;
            }
            throw new IllegalStateException("Expected 1 call to " + targetMethod + " in " + methodName + ", already=" + already);
        }
        if (swapped != 1) {
            throw new IllegalStateException("Expected 1 call to " + targetMethod + " in " + methodName + ", swapped=" + swapped);
        }
        return true;
    }

    private static boolean delegateGetter(
            ClassNode cn, String methodName, String methodDesc,
            String helperName, String helperDesc, String expectedField) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing " + OWNER + "." + methodName + methodDesc);
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean delegated = ops.size() == 4
            && ops.get(0) instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
            && ops.get(1) instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD
                && OWNER.equals(f.owner) && "clientside".equals(f.name) && CLM_DESC.equals(f.desc)
            && isMethod(ops.get(2), Opcodes.INVOKESTATIC, OWNER, helperName, helperDesc)
            && ops.get(3).getOpcode() == Opcodes.ARETURN;
        if (delegated) {
            return false;
        }
        boolean foundField = false;
        for (AbstractInsnNode n : ops) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD
                    && CLM.equals(f.owner) && expectedField.equals(f.name)) {
                foundField = true;
                break;
            }
        }
        if (!foundField) {
            throw new IllegalStateException("Unexpected body in " + methodName + " (missing " + expectedField + ")");
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "clientside", CLM_DESC));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, helperName, helperDesc, false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean ensureVoidNoArgHelper(ClassNode cn, String helperName, String targetMethod) {
        String desc = "(" + CLM_DESC + ")V";
        if (findMethod(cn, helperName, desc) != null) {
            return false;
        }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, desc, null, null);
        LabelNode end = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLM, targetMethod, "()V", false));
        h.instructions.add(end);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {CLM}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    private static MethodNode buildIsRenderingHelper() {
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isRendering", "(" + CLM_DESC + ")Z", null, null);
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLM, "isRendering", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {CLM}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        return h;
    }

    private static MethodNode buildClearRenderCacheHelper() {
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clearRenderCache", "(" + CLM_DESC + "Z)V", null, null);
        LabelNode end = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLM, "clearRenderCache", "(Z)V", false));
        h.instructions.add(end);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {CLM, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        return h;
    }

    private static MethodNode buildReloadPosHelper() {
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$reloadPos", "(" + CLM_DESC + "J)V", null, null);
        LabelNode end = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLM, "reloadPos", "(J)V", false));
        h.instructions.add(end);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {CLM, Opcodes.LONG}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        return h;
    }

    private static MethodNode buildGenericRendererHelper() {
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getGenericRendererRegister",
            "(" + CLM_DESC + ")L" + GRH + ";",
            null,
            null);
        LabelNode retNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CLM, "genericRendererRegister", "L" + GRH + ";"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(retNull);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {CLM}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        return h;
    }

    private static MethodNode buildRenderBufferHandlerHelper() {
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getRenderBufferHandler",
            "(" + CLM_DESC + ")L" + RBH + ";",
            null,
            null);
        LabelNode retNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CLM, "ClientRenderStateRef", "L" + ATOMIC_REF + ";"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_REF, "get", "()Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CRS));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CRS, "renderBufferHandler", "L" + RBH + ";"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(retNull);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {CLM}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        return h;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def default_client_root() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local_app_data / "OalgoCraft" / "_client"


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_jdk_executable(name: str, extra_fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    for cand in extra_fallbacks:
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        prog = Path(os.environ.get("ProgramFiles") or "C:/Program Files")
        for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu"):
            vdir = prog / vendor
            if vdir.is_dir():
                for cand in sorted(vdir.glob(f"jdk-*/bin/{exe}"), reverse=True):
                    if cand.is_file():
                        return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    client_root = default_client_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    javac_bin = find_jdk_executable(
        "javac",
        [client_root / "runtime" / "java-25" / "bin" / f"javac{exe_suffix}"],
    )
    java_bin = find_jdk_executable(
        "java",
        [client_root / "runtime" / "java-25" / "bin" / f"java{exe_suffix}"],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_w4_dh_") as tmp:
        src = Path(tmp) / "SwarmW4DhRacePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmW4DhRacePatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            nested_count = 0
            for info in zf.infolist():
                entry = info.filename
                if is_signature_entry(entry):
                    print(f"SIGNATURE_PRESENT: {fname} :: {entry}", file=sys.stderr)
                    issues += 1
                if entry.endswith(".jar"):
                    nested_count += 1
                    if info.compress_type != zipfile.ZIP_STORED:
                        print(f"NESTED_JAR_NOT_STORED: {fname} :: {entry}", file=sys.stderr)
                        issues += 1
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(entry)), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {entry} :: {nbad}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {entry} -> {exc}", file=sys.stderr)
                        issues += 1
            print(f"Archive OK: {fname} ({nested_count} nested STORED jar(s) verified)")
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Wave 4 (MC 26.4) DistantHorizons N29 startup-race patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Wave 4 DH --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
