#!/usr/bin/env python3
"""p3p MC 26.4 patcher: fix Immersive Vehicles GUI ByteBufferBuilder native memory leak.

Root cause (board #708):
  In `Immersive-Vehicles-26.4-24.0.0.jar`, `mcinterface261/InterfaceRender.renderGUI(...)`
  calls `startPendingGUIBatch()` twice per active GUI per frame (pass 0 and pass 1).
  Each call allocates:
    1. A fresh `LinkedHashMap` (`activeGuiFixedBuffers`) where `renderVertices()` inserts
       a `new ByteBufferBuilder(262144)` (256 KiB native off-heap `MemoryUtil.malloc`) per
       `RenderType`, every single frame.
    2. A fresh `new ByteBufferBuilder(256)` (`sharedBuffer`) wrapped inside
       `InterfaceRender$BufferSource` and appended to `pendingGuiBatches` as a `GuiBatch`.

  Neither `drawPendingGUI()` (after `batch.buffer.endBatch()`) nor `renderGUI()` (when
  clearing any un-flushed batches from a skipped frame) ever calls `ByteBufferBuilder.close()`
  on `fixedBuffers.values()` or `sharedBuffer`. Because MC 26.4 `ByteBufferBuilder` has no
  finalizer/Cleaner and `MeshData.close()` only calls `discard()` (releasing the slice, not
  the native allocation), every open IV GUI/HUD leaks tens of MB/sec of native RAM until
  `OutOfMemoryError: Failed to allocate 262144 bytes`.

  Sibling pools audit:
    - `fastRenderFixedBuffers` + `fastRenderFallbackBuffer`: static singletons, bounded by
      cached `renderTypes` and reused across frames (no per-frame leak; must NOT be closed).
    - `guiTooltipFixedBuffers` + `guiTooltipFallbackBuffer`: static singletons, bounded by
      cached `renderTypes` and reused across frames (no per-frame leak; must NOT be closed).

Fix (`Immersive-Vehicles-26.4-24.0.0.jar`, 2 classes; non-overlapping with Run 6, Run 13,
and p3j profiler patchers):
  1. `mcinterface261/InterfaceRender$BufferSource.class`:
     - Add `public void oalgo$closeAll()` which flushes any un-ended `startedBuilders` via
       `this.endBatch()`, calls `ByteBufferBuilder.close()` on every non-null buffer in
       `this.fixedBuffers.values()`, clears `this.fixedBuffers`, and calls
       `ByteBufferBuilder.close()` on `this.sharedBuffer` if non-null (MC 26.4
       `ByteBufferBuilder.close()` is natively idempotent via `pointer != 0L`).
  2. `mcinterface261/InterfaceRender.class`:
     - Add `private static void oalgo$clearPendingGuiBatches()` that iterates
       `pendingGuiBatches`, invokes `batch.buffer().oalgo$closeAll()` on every non-null
       batch/buffer, and then calls `pendingGuiBatches.clear()`.
     - Replace both `pendingGuiBatches.clear()` sites (`renderGUI` and `drawPendingGUI`)
       with `invokestatic InterfaceRender.oalgo$clearPendingGuiBatches()V`.

Usage:
  python -B port/tools/patch_swarm_p3p_iv_gui_leak_26_4.py --check <mods_dir|jar>... [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p3p_iv_gui_leak_26_4.py --apply <mods_dir|jar>... [--asm-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
TARGET_JARS = (IV_JAR,)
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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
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
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3pIvGuiLeakPatcher {
    private static final String IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar";

    private static final String IR_OWNER = "mcinterface261/InterfaceRender";
    private static final String IR_ENTRY = IR_OWNER + ".class";
    private static final String BS_OWNER = "mcinterface261/InterfaceRender$BufferSource";
    private static final String BS_ENTRY = BS_OWNER + ".class";
    private static final String GB_OWNER = "mcinterface261/InterfaceRender$GuiBatch";

    private static final String BBB_OWNER = "com/mojang/blaze3d/vertex/ByteBufferBuilder";
    private static final String BBB_DESC = "L" + BBB_OWNER + ";";
    private static final String BS_DESC = "L" + BS_OWNER + ";";

    private static final String CLOSE_ALL_METHOD = "oalgo$closeAll";
    private static final String CLEAR_BATCHES_METHOD = "oalgo$clearPendingGuiBatches";

    private static final String RENDER_GUI_NAME = "renderGUI";
    private static final String RENDER_GUI_DESC =
        "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIIIFZ)V";
    private static final String DRAW_PENDING_GUI_NAME = "drawPendingGUI";
    private static final String DRAW_PENDING_GUI_DESC = "()V";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmP3pIvGuiLeakPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int pendingOrError = 0;
        boolean hardError = false;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (IV_JAR.equals(jarName)) {
                int rc = processJar(jarPath, jarName, apply);
                if (rc < 0) {
                    hardError = true;
                } else if (rc != 0) {
                    pendingOrError += rc;
                }
            }
        }
        if (hardError) {
            System.exit(2);
        }
        if (pendingOrError > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int pending = 0;
        boolean hardError = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            int r1 = handleEntry(
                zf, jarName, BS_ENTRY, apply, replacements, SwarmP3pIvGuiLeakPatcher::patchBufferSource);
            int r2 = handleEntry(
                zf, jarName, IR_ENTRY, apply, replacements, SwarmP3pIvGuiLeakPatcher::patchInterfaceRender);
            if (r1 == 2 || r2 == 2) {
                hardError = true;
            } else {
                pending += r1 + r2;
            }
        }

        if (hardError) {
            return -1;
        }
        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return pending > 0 ? 1 : 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmp3pivleak.tmp");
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
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    boolean store = in.isDirectory() || in.getMethod() == ZipEntry.STORED || name.endsWith(".jar");
                    writeEntry(zos, in, data, store);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return pending;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return 2;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClass(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                    return 0;
                }
                System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                return 1;
            }
            if (!apply) {
                verifyClass(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 2;
        }
    }

    // --- 1. InterfaceRender$BufferSource.oalgo$closeAll() ---

    private static byte[] patchBufferSource(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        if (findMethod(cn, CLOSE_ALL_METHOD, "()V") != null) {
            return null;
        }

        // Verify expected fields and endBatch() exist
        boolean hasShared = false;
        boolean hasFixed = false;
        for (var f : cn.fields) {
            if ("sharedBuffer".equals(f.name) && BBB_DESC.equals(f.desc)) {
                hasShared = true;
            } else if ("fixedBuffers".equals(f.name) && "Ljava/util/SequencedMap;".equals(f.desc)) {
                hasFixed = true;
            }
        }
        if (!hasShared || !hasFixed || findMethod(cn, "endBatch", "()V") == null) {
            throw new IllegalStateException(
                "Unexpected InterfaceRender$BufferSource layout: shared=" + hasShared + " fixed=" + hasFixed);
        }

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, CLOSE_ALL_METHOD, "()V", null, null);
        InsnList insns = mn.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lEndLoop = new LabelNode();
        LabelNode lAfterMap = new LabelNode();
        LabelNode lRet = new LabelNode();

        // this.endBatch();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS_OWNER, "endBatch", "()V", false));

        // SequencedMap map = this.fixedBuffers; if (map != null) { ... }
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, BS_OWNER, "fixedBuffers", "Ljava/util/SequencedMap;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lAfterMap));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/SequencedMap", "values", "()Ljava/util/Collection;", true));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        insns.add(lLoop);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] { BS_OWNER, "java/util/SequencedMap", "java/util/Iterator" },
            0,
            new Object[] {}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lEndLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, BBB_OWNER));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBB_OWNER, "close", "()V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lEndLoop);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] { BS_OWNER, "java/util/SequencedMap", "java/util/Iterator" },
            0,
            new Object[] {}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/SequencedMap", "clear", "()V", true));

        // ByteBufferBuilder shared = this.sharedBuffer; if (shared != null) shared.close();
        insns.add(lAfterMap);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] { BS_OWNER, "java/util/SequencedMap" },
            0,
            new Object[] {}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, BS_OWNER, "sharedBuffer", BBB_DESC));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBB_OWNER, "close", "()V", false));

        insns.add(lRet);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] { BS_OWNER, "java/util/SequencedMap", BBB_OWNER },
            0,
            new Object[] {}));
        insns.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(mn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 2. InterfaceRender.oalgo$clearPendingGuiBatches() + call-site rewrites ---

    private static byte[] patchInterfaceRender(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean changed = false;

        if (findMethod(cn, CLEAR_BATCHES_METHOD, "()V") == null) {
            cn.methods.add(buildClearPendingGuiBatches());
            changed = true;
        }

        MethodNode renderGui = findMethod(cn, RENDER_GUI_NAME, RENDER_GUI_DESC);
        if (renderGui == null) {
            throw new IllegalStateException("Missing InterfaceRender.renderGUI");
        }
        if (rewriteClearSite(renderGui, "renderGUI")) {
            changed = true;
        }

        MethodNode drawPendingGui = findMethod(cn, DRAW_PENDING_GUI_NAME, DRAW_PENDING_GUI_DESC);
        if (drawPendingGui == null) {
            throw new IllegalStateException("Missing InterfaceRender.drawPendingGUI");
        }
        if (rewriteClearSite(drawPendingGui, "drawPendingGUI")) {
            changed = true;
        }

        if (!changed) {
            return null;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildClearPendingGuiBatches() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, CLEAR_BATCHES_METHOD, "()V", null, null);
        InsnList insns = mn.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, IR_OWNER, "pendingGuiBatches", "Ljava/util/List;"));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 0));

        insns.add(lLoop);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            1,
            new Object[] { "java/util/Iterator" },
            0,
            new Object[] {}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, GB_OWNER));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GB_OWNER, "buffer", "()" + BS_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS_OWNER, CLOSE_ALL_METHOD, "()V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lDone);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            1,
            new Object[] { "java/util/Iterator" },
            0,
            new Object[] {}));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, IR_OWNER, "pendingGuiBatches", "Ljava/util/List;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static boolean rewriteClearSite(MethodNode mn, String label) {
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        int patchedCount = 0;
        for (AbstractInsnNode op : ops) {
            if (isMethod(op, Opcodes.INVOKESTATIC, IR_OWNER, CLEAR_BATCHES_METHOD, "()V")) {
                patchedCount++;
            }
        }

        List<AbstractInsnNode[]> unpatchedPairs = new ArrayList<>();
        for (int i = 0; i + 1 < ops.size(); i++) {
            AbstractInsnNode a = ops.get(i);
            AbstractInsnNode b = ops.get(i + 1);
            if (a instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && IR_OWNER.equals(fi.owner)
                    && "pendingGuiBatches".equals(fi.name)
                    && "Ljava/util/List;".equals(fi.desc)
                    && isMethod(b, Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V")) {
                unpatchedPairs.add(new AbstractInsnNode[] { a, b });
            }
        }

        if (unpatchedPairs.isEmpty() && patchedCount == 1) {
            return false;
        }
        if (unpatchedPairs.size() != 1 || patchedCount != 0) {
            throw new IllegalStateException(
                "Expected exactly 1 pendingGuiBatches.clear() in " + label
                    + ", found unpatched=" + unpatchedPairs.size() + " patched=" + patchedCount);
        }

        AbstractInsnNode first = unpatchedPairs.get(0)[0];
        AbstractInsnNode second = unpatchedPairs.get(0)[1];
        mn.instructions.set(
            first,
            new MethodInsnNode(Opcodes.INVOKESTATIC, IR_OWNER, CLEAR_BATCHES_METHOD, "()V", false));
        mn.instructions.remove(second);
        return true;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static List<AbstractInsnNode> realInsns(InsnList insns) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = insns.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode mi)) {
            return false;
        }
        return mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc);
    }

    private static void verifyClass(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cr.accept(cca, 0);

        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + " #" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String up = name.toUpperCase(Locale.ROOT);
        return up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] manifestBytes) {
        String text = new String(manifestBytes, StandardCharsets.UTF_8);
        String[] rawLines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n", -1);
        List<String> unfolded = new ArrayList<>();
        for (String line : rawLines) {
            if (line.startsWith(" ") && !unfolded.isEmpty()) {
                int last = unfolded.size() - 1;
                unfolded.set(last, unfolded.get(last) + line.substring(1));
            } else {
                unfolded.add(line);
            }
        }
        StringBuilder out = new StringBuilder();
        List<String> section = new ArrayList<>();
        for (String line : unfolded) {
            if (line.isEmpty()) {
                flushManifestSection(section, out);
                section.clear();
            } else {
                section.add(line);
            }
        }
        flushManifestSection(section, out);
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static void flushManifestSection(List<String> section, StringBuilder out) {
        if (section.isEmpty()) {
            return;
        }
        List<String> kept = new ArrayList<>();
        for (String line : section) {
            if (!DIGEST_LINE.matcher(line).matches()) {
                kept.add(line);
            }
        }
        if (kept.size() == 1 && kept.get(0).toLowerCase(Locale.ROOT).startsWith("name:")) {
            return;
        }
        for (String line : kept) {
            out.append(line).append("\r\n");
        }
        out.append("\r\n");
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry original, byte[] data, boolean stored)
            throws IOException {
        ZipEntry out = new ZipEntry(original.getName());
        if (original.getTime() >= 0) {
            out.setTime(original.getTime());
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

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze)) {
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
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
    with tempfile.TemporaryDirectory(prefix="swarm_p3p_iv_leak_") as tmp:
        src = Path(tmp) / "SwarmP3pIvGuiLeakPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return 2
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmP3pIvGuiLeakPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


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
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    print(f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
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
        description="p3p (MC 26.4) Immersive Vehicles GUI ByteBufferBuilder leak patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 2

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        rc_zip = check_archives(jars)
        if rc_zip != 0:
            return 2
        print(f"p3p IV GUI leak --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    if rc_asm == 2 or rc_zip > 0:
        return 2
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
