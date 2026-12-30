#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for v1.0.72 Slice s70-vram-5:
Sodium Vulkan staging/arena buffer tuning, SuperMartijn642 Iris pipeline mapping,
and Iris VulkanSynchronization barrier null/caps guard.

Targets (3 JARs, independently selectable or via mods directory):
  1. Sodium-Suite-26.4.jar (nested META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar, ZIP_STORED):
     - RenderRegionManager.createStagingBuffer(): shrink persistent mapped Vulkan
       staging buffer from 32,000,000 B (30.52 MiB) to 16,777,216 B (16.00 MiB).
       Single uploads >80% (12.8 MiB) automatically fall back to CommandEncoder.writeToBuffer.
     - MappedStagingBuffer.flush(): hoist RenderSystem.getDevice().createCommandEncoder()
       out of the per-copy loop and reuse for createFence().
     - ArenaAggregator.<init>: cap idle freeBuffers reuse array from 8 to 2 slots
       (prevents up to 6 dead 64-256 MiB Vulkan GpuBuffers sitting idle in VRAM).
     - ArenaAggregator.<clinit>: lower MAX_DYNAMIC_BUFFER_SIZE growth-factor knee
       from 1536 MiB to 512 MiB (does not cap total geometry; switches >512 MiB arenas
       to 1.1x growth instead of 2x/7x).
     - ArenaAggregator$1.calculateArenaSize (Index, stride 4): tier 2/3 32/64 -> 16/32 MiB
       (tier 1 remains 16 MiB).
     - ArenaAggregator$2.calculateArenaSize (Geometry): tier 2/3 128/256 -> 64/128 MiB
       (tier 1 remains 32 MiB; leaves the 256 MiB lcmp threshold untouched).

  2. SuperMartijn642-Suite-26.4.jar:
     - com/supermartijn642/core/render/RenderUtils.<clinit>: reflectively registers
       all 4 RenderPipelines via IrisApi.getInstance().assignPipeline(...) right after
       RenderPipeline$Builder.build() (zero hard Iris dependency; safe on dedicated
       servers and Potato Mode without Iris):
         * supermartijn642corelib:lines          -> IrisProgram.LINES  (ShaderKey.LINES)
         * supermartijn642corelib:lines_no_depth -> IrisProgram.LINES  (ShaderKey.LINES)
         * supermartijn642corelib:quads          -> IrisProgram.BASIC  (ShaderKey.BASIC_COLOR)
         * supermartijn642corelib:quads_no_depth -> IrisProgram.BASIC  (ShaderKey.BASIC_COLOR)
       Eliminates "Skipping TRANSLUCENT draw: no Iris shader mapping for pipeline
       supermartijn642corelib:{quads,lines}" warnings under Bliss-Vulkan.

  3. iris-neoforge-1.12.5+mc26.4.1.jar:
     - net/irisshaders/iris/vulkan/VulkanSynchronization.sync: route
       KHRSynchronization2.vkCmdPipelineBarrier2KHR through oalgo$safeBarrier guarding
       null VkCommandBuffer, null VkDependencyInfo, address() == 0L, null
       VKCapabilitiesDevice, and vkCmdPipelineBarrier2KHR == 0L (defensive guard for
       nvoglv64.dll+0xe56cb7 write-at-0x10 crash seen in hs_err_pid22188.log).

Safety invariants:
  - ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY
    (NEVER COMPUTE_FRAMES or EXPAND_FRAMES).
  - Explicit Opcodes.F_FULL / F_SAME1 FrameNodes on all rewritten/added branches.
  - Inline CheckClassAdapter + BasicVerifier + duplicate (name, desc) + max_major <= 69.
  - Preserves ZIP_STORED on META-INF/jarjar/*.jar and directories; strips JAR signatures.
  - Atomic temp-file replace with Windows retry backoff + testzip verification.
  - Strict read-only --check (exit 0 iff fully patched, 1 if pending) and idempotent --apply.

Usage:
  py -3.14 port/tools/patch_s70_vulkan_buffers_26_4.py --check <mods_dir_or_jar>...
  py -3.14 port/tools/patch_s70_vulkan_buffers_26_4.py --apply <mods_dir_or_jar>...

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error / missing target / verification failure
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

SODIUM_JAR = "Sodium-Suite-26.4.jar"
SUPERMARTIJN_JAR = "SuperMartijn642-Suite-26.4.jar"
IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar"
ALL_JARS = (SODIUM_JAR, SUPERMARTIJN_JAR, IRIS_JAR)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS70VulkanBuffers {

    static final String SODIUM_JAR = "Sodium-Suite-26.4.jar";
    static final String SODIUM_JIJ = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar";
    static final String SUPERMARTIJN_JAR = "SuperMartijn642-Suite-26.4.jar";
    static final String IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar";

    static final String MARKER = "oalgo$s70VulkanBufPatched";

    static final String RRM = "net/caffeinemc/mods/sodium/client/render/chunk/region/RenderRegionManager";
    static final String MSB = "net/caffeinemc/mods/sodium/client/gpu/arena/staging/MappedStagingBuffer";
    static final String AA = "net/caffeinemc/mods/sodium/client/gpu/arena/ArenaAggregator";
    static final String AA1 = "net/caffeinemc/mods/sodium/client/gpu/arena/ArenaAggregator$1";
    static final String AA2 = "net/caffeinemc/mods/sodium/client/gpu/arena/ArenaAggregator$2";
    static final String MATH_UTIL = "net/caffeinemc/mods/sodium/client/util/MathUtil";
    static final String RENDER_SYSTEM = "com/mojang/blaze3d/systems/RenderSystem";
    static final String GPU_DEVICE = "com/mojang/renderpearl/api/device/GpuDevice";
    static final String CMD_ENCODER = "com/mojang/renderpearl/api/commands/CommandEncoder";
    static final String GPU_BUFFER = "com/mojang/renderpearl/api/buffers/GpuBuffer";

    static final String SM_RENDER_UTILS = "com/supermartijn642/core/render/RenderUtils";
    static final String RENDER_PIPELINE = "com/mojang/blaze3d/pipeline/RenderPipeline";
    static final String RP_BUILDER = "com/mojang/blaze3d/pipeline/RenderPipeline$Builder";
    static final String ASSIGN_HELPER = "oalgo$assignIrisPipeline";
    static final String ASSIGN_DESC = "(L" + RENDER_PIPELINE + ";Z)V";

    static final String IRIS_SYNC = "net/irisshaders/iris/vulkan/VulkanSynchronization";
    static final String VK_CMD_BUF = "org/lwjgl/vulkan/VkCommandBuffer";
    static final String VK_DEP_INFO = "org/lwjgl/vulkan/VkDependencyInfo";
    static final String VK_CAPS_DEV = "org/lwjgl/vulkan/VKCapabilitiesDevice";
    static final String KHR_SYNC2 = "org/lwjgl/vulkan/KHRSynchronization2";
    static final String SAFE_BARRIER = "oalgo$safeBarrier";
    static final String SAFE_BARRIER_DESC = "(L" + VK_CMD_BUF + ";L" + VK_DEP_INFO + ";)V";

    static final int OLD_STAGING_BYTES = 32_000_000;
    static final int NEW_STAGING_BYTES = 16_777_216; // 16 MiB
    static final int OLD_FREE_BUFFERS = 8;
    static final int NEW_FREE_BUFFERS = 2;
    static final long OLD_MAX_DYNAMIC_MIB = 1536L;
    static final long NEW_MAX_DYNAMIC_MIB = 512L;

    @FunctionalInterface
    interface ClassPatcher {
        boolean patch(ClassNode cn);
    }

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchS70VulkanBuffers <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean pending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                String jarName = jarPath.getFileName().toString();
                if (processJar(jarPath, jarName, apply)) {
                    pending = true;
                }
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        if (SODIUM_JAR.equals(jarName)) {
            Map<String, ClassPatcher> patchers = new LinkedHashMap<>();
            patchers.put(RRM + ".class", PatchS70VulkanBuffers::patchRenderRegionManager);
            patchers.put(MSB + ".class", PatchS70VulkanBuffers::patchMappedStagingBuffer);
            patchers.put(AA + ".class", PatchS70VulkanBuffers::patchArenaAggregator);
            patchers.put(AA1 + ".class", cn -> patchArenaSize(cn, 16L, 32L, 16L, 64L, 32L));
            patchers.put(AA2 + ".class", cn -> patchArenaSize(cn, 32L, 128L, 64L, 256L, 128L));
            return rewriteJar(jarPath, Map.of(), new NestedSpec(SODIUM_JIJ, patchers), apply);
        }
        if (SUPERMARTIJN_JAR.equals(jarName)) {
            Map<String, ClassPatcher> patchers = new LinkedHashMap<>();
            patchers.put(SM_RENDER_UTILS + ".class", PatchS70VulkanBuffers::patchSuperMartijnRenderUtils);
            return rewriteJar(jarPath, patchers, null, apply);
        }
        if (IRIS_JAR.equals(jarName)) {
            Map<String, ClassPatcher> patchers = new LinkedHashMap<>();
            patchers.put(IRIS_SYNC + ".class", PatchS70VulkanBuffers::patchVulkanSynchronization);
            return rewriteJar(jarPath, patchers, null, apply);
        }
        throw new IllegalArgumentException("Unsupported JAR: " + jarName);
    }

    static final class NestedSpec {
        final String entryName;
        final Map<String, ClassPatcher> patchers;
        NestedSpec(String entryName, Map<String, ClassPatcher> patchers) {
            this.entryName = entryName;
            this.patchers = patchers;
        }
    }

    static boolean rewriteJar(
            Path jarPath,
            Map<String, ClassPatcher> patchers,
            NestedSpec nested,
            boolean apply
    ) throws Exception {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> seenTargets = new HashSet<>();
        boolean anyChanged = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (patchers.containsKey(name)) {
                    seenTargets.add(name);
                    byte[] raw = readAll(zf.getInputStream(ze));
                    byte[] out = applyClassPatch(name, raw, patchers.get(name));
                    if (out != null) {
                        anyChanged = true;
                        replacements.put(name, out);
                    }
                } else if (nested != null && nested.entryName.equals(name)) {
                    seenTargets.add(name);
                    byte[] rawNested = readAll(zf.getInputStream(ze));
                    byte[] outNested = rewriteNestedBytes(rawNested, nested);
                    if (outNested != null) {
                        anyChanged = true;
                        replacements.put(name, outNested);
                    }
                }
            }
        }

        for (String expected : patchers.keySet()) {
            if (!seenTargets.contains(expected)) {
                throw new IllegalStateException("Missing expected class " + expected + " in " + jarPath);
            }
        }
        if (nested != null && !seenTargets.contains(nested.entryName)) {
            throw new IllegalStateException("Missing expected nested JAR " + nested.entryName + " in " + jarPath);
        }

        System.out.println((apply ? "APPLY " : "CHECK ") + jarPath.getFileName() + ": "
                + (anyChanged ? (apply ? "PATCHED" : "PENDING") : "UP_TO_DATE")
                + " (entries=" + replacements.size() + ")");
        if (!apply || !anyChanged) {
            return anyChanged;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s70vram5.tmp");
        Files.deleteIfExists(tmp);
        try (ZipFile zin = new ZipFile(jarPath.toFile());
             ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            zout.setLevel(6);
            Enumeration<? extends ZipEntry> entries = zin.entries();
            Set<String> written = new HashSet<>();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (isSignature(name)) {
                    continue;
                }
                if (!written.add(name)) {
                    throw new IllegalStateException("Duplicate ZIP entry in source: " + name);
                }
                byte[] data = replacements.containsKey(name)
                        ? replacements.get(name)
                        : (ze.isDirectory() ? new byte[0] : readAll(zin.getInputStream(ze)));
                if ("META-INF/MANIFEST.MF".equalsIgnoreCase(name)) {
                    data = stripManifestDigests(data);
                }
                writeZipEntry(zout, ze, data);
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
        atomicMove(tmp, jarPath);
        return true;
    }

    static byte[] rewriteNestedBytes(byte[] rawNested, NestedSpec nested) throws Exception {
        Path tmpIn = Files.createTempFile("s70vram5_in_", ".jar");
        Path tmpOut = Files.createTempFile("s70vram5_out_", ".jar");
        try {
            Files.write(tmpIn, rawNested);
            Map<String, byte[]> replacements = new LinkedHashMap<>();
            Set<String> seen = new HashSet<>();
            boolean anyChanged = false;
            try (ZipFile zf = new ZipFile(tmpIn.toFile())) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    if (nested.patchers.containsKey(name)) {
                        seen.add(name);
                        byte[] raw = readAll(zf.getInputStream(ze));
                        byte[] out = applyClassPatch(nested.entryName + "!/" + name, raw, nested.patchers.get(name));
                        if (out != null) {
                            anyChanged = true;
                            replacements.put(name, out);
                        }
                    }
                }
            }
            for (String expected : nested.patchers.keySet()) {
                if (!seen.contains(expected)) {
                    throw new IllegalStateException("Missing expected nested class " + expected + " in " + nested.entryName);
                }
            }
            if (!anyChanged) {
                return null;
            }
            try (ZipFile zin = new ZipFile(tmpIn.toFile());
                 ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpOut)))) {
                zout.setLevel(6);
                Enumeration<? extends ZipEntry> entries = zin.entries();
                Set<String> written = new HashSet<>();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    if (isSignature(name)) {
                        continue;
                    }
                    if (!written.add(name)) {
                        throw new IllegalStateException("Duplicate nested ZIP entry: " + name);
                    }
                    byte[] data = replacements.containsKey(name)
                            ? replacements.get(name)
                            : (ze.isDirectory() ? new byte[0] : readAll(zin.getInputStream(ze)));
                    if ("META-INF/MANIFEST.MF".equalsIgnoreCase(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeZipEntry(zout, ze, data);
                }
            }
            return Files.readAllBytes(tmpOut);
        } finally {
            Files.deleteIfExists(tmpIn);
            Files.deleteIfExists(tmpOut);
        }
    }

    static byte[] applyClassPatch(String label, byte[] raw, ClassPatcher patcher) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        boolean changed = patcher.patch(cn);
        if (!changed) {
            return null;
        }
        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES, never EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(label, out);
        return out;
    }

    static void verifyClassBytes(String label, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major > 69 (" + major + ") in " + label);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(new CheckClassAdapter(cn, true), 0);
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String k = fn.name + ":" + fn.desc;
            if (!fieldKeys.add(k)) {
                throw new IllegalStateException("Duplicate field " + k + " in " + label);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String k = mn.name + mn.desc;
            if (!methodKeys.add(k)) {
                throw new IllegalStateException("Duplicate method " + k + " in " + label);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + " :: " + k + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean isSignature(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, java.nio.charset.StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n");
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (sec.isBlank()) continue;
            List<String> lines = new ArrayList<>();
            boolean hasNonName = false;
            for (String ln : sec.split("\n")) {
                String lo = ln.toLowerCase(Locale.ROOT);
                if (lo.startsWith("sha-256-digest") || lo.startsWith("sha256-digest")
                        || lo.startsWith("sha-384-digest") || lo.startsWith("sha-512-digest")
                        || lo.startsWith("sha1-digest") || lo.startsWith("sha-1-digest")
                        || lo.startsWith("md5-digest")) {
                    continue;
                }
                lines.add(ln);
                if (!ln.isBlank() && !ln.startsWith("Name:")) {
                    hasNonName = true;
                }
            }
            if (i == 0 || hasNonName) {
                kept.add(String.join("\n", lines));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n\r\n").getBytes(java.nio.charset.StandardCharsets.UTF_8);
    }

    static void writeZipEntry(ZipOutputStream zout, ZipEntry src, byte[] data) throws IOException {
        String name = src.getName();
        String lower = name.toLowerCase(Locale.ROOT);
        boolean mustStore = src.isDirectory()
                || (lower.startsWith("meta-inf/jarjar/") && lower.endsWith(".jar"))
                || src.getMethod() == ZipEntry.STORED;
        ZipEntry out = new ZipEntry(name);
        if (src.getTime() != -1L) {
            out.setTime(src.getTime());
        }
        if (mustStore) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zout.putNextEntry(out);
        if (!src.isDirectory() && data.length > 0) {
            zout.write(data);
        }
        zout.closeEntry();
    }

    static byte[] readAll(InputStream in) throws IOException {
        try (InputStream s = in) {
            return s.readAllBytes();
        }
    }

    static void atomicMove(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int i = 0; i < 8; i++) {
            try {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                return;
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(250L);
            }
        }
        throw last;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    MARKER, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n != null ? n.getNext() : null; c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n != null ? n.getPrevious() : null; c != null; c = c.getPrevious()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    static boolean isCall(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc);
    }

    // =========================================================================
    // 1a. Sodium: RenderRegionManager.createStagingBuffer() 32 MB -> 16 MiB
    // =========================================================================
    static boolean patchRenderRegionManager(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode mn = requireMethod(cn, "createStagingBuffer",
                "()Lnet/caffeinemc/mods/sodium/client/gpu/arena/staging/StagingBuffer;");
        int hits = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && Integer.valueOf(OLD_STAGING_BYTES).equals(ldc.cst)) {
                ldc.cst = Integer.valueOf(NEW_STAGING_BYTES);
                hits++;
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 staging size LDC(" + OLD_STAGING_BYTES + ") in RRM, got " + hits);
        }
        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 1b. Sodium: MappedStagingBuffer.flush() hoist CommandEncoder out of loop
    // =========================================================================
    static boolean patchMappedStagingBuffer(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode mn = requireMethod(cn, "flush", "()V");

        // Locate initial `if (pendingCopies.isEmpty()) return;` -> lStart (before `iconst_0; istore_1`)
        JumpInsnNode emptyJump = null;
        MethodInsnNode hasNextCall = null;
        JumpInsnNode loopExitJump = null;
        JumpInsnNode loopBackJump = null;
        List<AbstractInsnNode[]> encPairs = new ArrayList<>();
        Set<LabelNode> jumpTargets = new LinkedHashSet<>();

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof JumpInsnNode j) {
                jumpTargets.add(j.label);
                if (emptyJump == null && j.getOpcode() == Opcodes.IFEQ) {
                    AbstractInsnNode p = prevReal(j);
                    if (isCall(p, Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/PriorityQueue", "isEmpty", "()Z")) {
                        emptyJump = j;
                    }
                }
                if (loopBackJump == null && j.getOpcode() == Opcodes.GOTO) {
                    loopBackJump = j;
                }
            }
            if (hasNextCall == null && isCall(insn, Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z")) {
                hasNextCall = (MethodInsnNode) insn;
                AbstractInsnNode nx = nextReal(insn);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    loopExitJump = j;
                }
            }
            if (isCall(insn, Opcodes.INVOKESTATIC, RENDER_SYSTEM, "getDevice",
                    "()Lcom/mojang/renderpearl/api/device/GpuDevice;")) {
                AbstractInsnNode nx = nextReal(insn);
                if (isCall(nx, Opcodes.INVOKEINTERFACE, GPU_DEVICE, "createCommandEncoder",
                        "()L" + CMD_ENCODER + ";")) {
                    encPairs.add(new AbstractInsnNode[]{insn, nx});
                }
            }
        }

        if (emptyJump == null || hasNextCall == null || loopExitJump == null || loopBackJump == null) {
            throw new IllegalStateException("Unexpected control flow in MappedStagingBuffer.flush()");
        }
        if (encPairs.size() != 2) {
            throw new IllegalStateException("Expected 2 getDevice().createCommandEncoder() pairs in flush(), got " + encPairs.size());
        }
        LabelNode lStart = emptyJump.label;
        LabelNode lLoopHead = loopBackJump.label;
        LabelNode lLoopExit = loopExitJump.label;
        if (jumpTargets.size() != 3 || !jumpTargets.contains(lStart)
                || !jumpTargets.contains(lLoopHead) || !jumpTargets.contains(lLoopExit)) {
            throw new IllegalStateException("Unexpected jump target set in MappedStagingBuffer.flush(): " + jumpTargets.size());
        }

        // Verify `iconst_0; istore_1` right after lStart
        AbstractInsnNode ic0 = nextReal(lStart);
        AbstractInsnNode ist1 = nextReal(ic0);
        if (ic0 == null || ic0.getOpcode() != Opcodes.ICONST_0
                || !(ist1 instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ISTORE || v.var != 1) {
            throw new IllegalStateException("Expected iconst_0; istore_1 after isEmpty check in MappedStagingBuffer.flush()");
        }

        // Remove all existing FrameNodes in flush()
        List<AbstractInsnNode> oldFrames = new ArrayList<>();
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FrameNode) oldFrames.add(insn);
        }
        for (AbstractInsnNode f : oldFrames) {
            mn.instructions.remove(f);
        }

        // Insert hoisted CommandEncoder in local slot 4 right after `iconst_0; istore_1`
        InsnList hoist = new InsnList();
        hoist.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RENDER_SYSTEM, "getDevice",
                "()Lcom/mojang/renderpearl/api/device/GpuDevice;", false));
        hoist.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GPU_DEVICE, "createCommandEncoder",
                "()L" + CMD_ENCODER + ";", true));
        hoist.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.insert(ist1, hoist);

        // Replace both getDevice().createCommandEncoder() pairs with `aload 4`
        for (AbstractInsnNode[] pair : encPairs) {
            mn.instructions.insertBefore(pair[0], new VarInsnNode(Opcodes.ALOAD, 4));
            mn.instructions.remove(pair[0]);
            mn.instructions.remove(pair[1]);
        }

        // Emit exact F_FULL frames at all 3 jump targets
        mn.instructions.insert(lStart, new FrameNode(
                Opcodes.F_FULL, 1, new Object[]{MSB}, 0, new Object[]{}));
        Object[] loopLocals = new Object[]{MSB, Opcodes.INTEGER, "java/util/Iterator", Opcodes.TOP, CMD_ENCODER};
        mn.instructions.insert(lLoopHead, new FrameNode(
                Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        mn.instructions.insert(lLoopExit, new FrameNode(
                Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 1c. Sodium: ArenaAggregator freeBuffers 8 -> 2 & MAX_DYNAMIC knee 1536 -> 512 MiB
    // =========================================================================
    static boolean patchArenaAggregator(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode init = requireMethod(cn, "<init>",
                "(Lnet/caffeinemc/mods/sodium/client/gpu/arena/staging/StagingBuffer;)V");
        int fbHits = 0;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == OLD_FREE_BUFFERS) {
                AbstractInsnNode nx = nextReal(insn);
                if (nx instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY && GPU_BUFFER.equals(ti.desc)) {
                    init.instructions.set(insn, new InsnNode(Opcodes.ICONST_0 + NEW_FREE_BUFFERS));
                    fbHits++;
                }
            }
        }
        if (fbHits != 1) {
            throw new IllegalStateException("Expected 1 freeBuffers[8] in ArenaAggregator.<init>, got " + fbHits);
        }

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int maxHits = 0;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && Long.valueOf(OLD_MAX_DYNAMIC_MIB).equals(ldc.cst)) {
                AbstractInsnNode n1 = nextReal(insn);
                AbstractInsnNode n2 = nextReal(n1);
                if (isCall(n1, Opcodes.INVOKESTATIC, MATH_UTIL, "fromMib", "(J)J")
                        && n2 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                        && "MAX_DYNAMIC_BUFFER_SIZE".equals(fi.name)) {
                    ldc.cst = Long.valueOf(NEW_MAX_DYNAMIC_MIB);
                    maxHits++;
                }
            }
        }
        if (maxHits != 1) {
            throw new IllegalStateException("Expected 1 MAX_DYNAMIC_BUFFER_SIZE=1536L in ArenaAggregator.<clinit>, got " + maxHits);
        }

        addMarker(cn);
        return true;
    }

    // =========================================================================
    // 1d. Sodium: ArenaAggregator$1/$2 calculateArenaSize tier 2/3 tightening
    // =========================================================================
    static boolean patchArenaSize(
            ClassNode cn,
            long expectedTier1,
            long oldTier2, long newTier2,
            long oldTier3, long newTier3
    ) {
        if (hasField(cn, MARKER)) return false;
        MethodNode mn = requireMethod(cn, "calculateArenaSize", "(IJ)J");
        LookupSwitchInsnNode sw = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LookupSwitchInsnNode ls) {
                sw = ls;
                break;
            }
        }
        if (sw == null || sw.keys.size() != 2 || sw.keys.get(0) != 1 || sw.keys.get(1) != 2) {
            throw new IllegalStateException("Unexpected lookupswitch in " + cn.name + ".calculateArenaSize");
        }
        assertLdcBeforeFromMib(cn.name + " tier1", sw.labels.get(0), expectedTier1, -1L);
        assertLdcBeforeFromMib(cn.name + " tier2", sw.labels.get(1), oldTier2, newTier2);
        assertLdcBeforeFromMib(cn.name + " tier3", sw.dflt, oldTier3, newTier3);
        addMarker(cn);
        return true;
    }

    static void assertLdcBeforeFromMib(String label, LabelNode target, long expected, long replacement) {
        AbstractInsnNode n = nextReal(target);
        AbstractInsnNode nx = nextReal(n);
        if (!(n instanceof LdcInsnNode ldc) || !Long.valueOf(expected).equals(ldc.cst)
                || !isCall(nx, Opcodes.INVOKESTATIC, MATH_UTIL, "fromMib", "(J)J")) {
            throw new IllegalStateException("Unexpected constant at " + label + " (expected " + expected + "L before fromMib)");
        }
        if (replacement >= 0L) {
            ldc.cst = Long.valueOf(replacement);
        }
    }

    // =========================================================================
    // 2. SuperMartijn642: RenderUtils.<clinit> reflective IrisApi.assignPipeline
    // =========================================================================
    static boolean patchSuperMartijnRenderUtils(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        if (!hasMethod(cn, ASSIGN_HELPER, ASSIGN_DESC)) {
            cn.methods.add(buildAssignIrisPipelineMethod());
        }

        String currentPipelineId = null;
        List<MethodInsnNode> buildCalls = new ArrayList<>();
        List<Boolean> isLinesFlags = new ArrayList<>();

        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.startsWith("supermartijn642corelib:")) {
                currentPipelineId = s;
            }
            if (isCall(insn, Opcodes.INVOKEVIRTUAL, RP_BUILDER, "build", "()L" + RENDER_PIPELINE + ";")) {
                if (currentPipelineId == null) {
                    throw new IllegalStateException("Unmatched RenderPipeline.build() in RenderUtils.<clinit>");
                }
                boolean isLines;
                if ("supermartijn642corelib:lines".equals(currentPipelineId)
                        || "supermartijn642corelib:lines_no_depth".equals(currentPipelineId)) {
                    isLines = true;
                } else if ("supermartijn642corelib:quads".equals(currentPipelineId)
                        || "supermartijn642corelib:quads_no_depth".equals(currentPipelineId)) {
                    isLines = false;
                } else {
                    throw new IllegalStateException("Unexpected pipeline ID in RenderUtils.<clinit>: " + currentPipelineId);
                }
                buildCalls.add((MethodInsnNode) insn);
                isLinesFlags.add(Boolean.valueOf(isLines));
                currentPipelineId = null;
            }
        }
        if (buildCalls.size() != 4) {
            throw new IllegalStateException("Expected 4 RenderPipeline.build() calls in RenderUtils.<clinit>, got " + buildCalls.size());
        }
        for (int i = 0; i < buildCalls.size(); i++) {
            InsnList hook = new InsnList();
            hook.add(new InsnNode(Opcodes.DUP));
            hook.add(new InsnNode(isLinesFlags.get(i) ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SM_RENDER_UTILS, ASSIGN_HELPER, ASSIGN_DESC, false));
            clinit.instructions.insert(buildCalls.get(i), hook);
        }

        addMarker(cn);
        return true;
    }

    static MethodNode buildAssignIrisPipelineMethod() {
        // private static void oalgo$assignIrisPipeline(RenderPipeline pipeline, boolean isLines)
        // Pure reflective call into IrisApi.getInstance().assignPipeline(pipeline, IrisProgram.LINES/BASIC)
        // inside try/catch(Throwable) so dedicated servers and Potato Mode (no Iris) have zero hard dep.
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                ASSIGN_HELPER, ASSIGN_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode lTryStart = new LabelNode();
        LabelNode lProgQuads = new LabelNode();
        LabelNode lProgReady = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        // if (pipeline == null) return;
        LabelNode lNonNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RENDER_PIPELINE, Opcodes.INTEGER}, 0, new Object[]{}));

        il.add(lTryStart);
        // Class<?> apiCls = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
        il.add(new LdcInsnNode("net.irisshaders.iris.api.v0.IrisApi"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName",
                "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Class<?> progCls = Class.forName("net.irisshaders.iris.api.v0.IrisProgram");
        il.add(new LdcInsnNode("net.irisshaders.iris.api.v0.IrisProgram"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName",
                "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Object api = apiCls.getMethod("getInstance").invoke(null);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("getInstance"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (api == null) return;
        LabelNode lApiOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lApiOk));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lApiOk);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{RENDER_PIPELINE, Opcodes.INTEGER, "java/lang/Class", "java/lang/Class", "java/lang/Object"},
                0, new Object[]{}));

        // String progName = isLines ? "LINES" : "BASIC";
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lProgQuads));
        il.add(new LdcInsnNode("LINES"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lProgReady));

        il.add(lProgQuads);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{RENDER_PIPELINE, Opcodes.INTEGER, "java/lang/Class", "java/lang/Class", "java/lang/Object"},
                0, new Object[]{}));
        il.add(new LdcInsnNode("BASIC"));

        il.add(lProgReady);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{RENDER_PIPELINE, Opcodes.INTEGER, "java/lang/Class", "java/lang/Class", "java/lang/Object"},
                1, new Object[]{"java/lang/String"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // Object prog = Enum.valueOf(progCls, progName);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Enum", "valueOf",
                "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Method m = apiCls.getMethod("assignPipeline", RenderPipeline.class, progCls);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("assignPipeline"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType(RENDER_PIPELINE)));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));

        // m.invoke(api, pipeline, prog);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lDone));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{RENDER_PIPELINE, Opcodes.INTEGER},
                1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{RENDER_PIPELINE, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // =========================================================================
    // 3. Iris: VulkanSynchronization.sync null/address/caps barrier guard
    // =========================================================================
    static boolean patchVulkanSynchronization(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode sync = requireMethod(cn, "sync", "(JJJ)V");
        if (!hasMethod(cn, SAFE_BARRIER, SAFE_BARRIER_DESC)) {
            cn.methods.add(buildSafeBarrierMethod());
        }
        int hits = 0;
        for (AbstractInsnNode insn = sync.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isCall(insn, Opcodes.INVOKESTATIC, KHR_SYNC2, "vkCmdPipelineBarrier2KHR", SAFE_BARRIER_DESC)) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                mi.owner = IRIS_SYNC;
                mi.name = SAFE_BARRIER;
                hits++;
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 vkCmdPipelineBarrier2KHR call in VulkanSynchronization.sync, got " + hits);
        }
        addMarker(cn);
        return true;
    }

    static MethodNode buildSafeBarrierMethod() {
        // private static void oalgo$safeBarrier(VkCommandBuffer cmd, VkDependencyInfo info)
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SAFE_BARRIER, SAFE_BARRIER_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode lNotNull = new LabelNode();
        LabelNode lAddrOk = new LabelNode();
        LabelNode lCapsOk = new LabelNode();
        Object[] f2 = new Object[]{VK_CMD_BUF, VK_DEP_INFO};
        Object[] f3 = new Object[]{VK_CMD_BUF, VK_DEP_INFO, VK_CAPS_DEV};

        // if (cmd == null || info == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCapsOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.RETURN));

        // if (cmd.address() == 0L) return;
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_FULL, f2.length, f2, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VK_CMD_BUF, "address", "()J", false));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAddrOk));
        il.add(new InsnNode(Opcodes.RETURN));

        // VKCapabilitiesDevice caps = cmd.getCapabilities();
        // if (caps == null || caps.vkCmdPipelineBarrier2KHR == 0L) return;
        il.add(lAddrOk);
        il.add(new FrameNode(Opcodes.F_FULL, f2.length, f2, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VK_CMD_BUF, "getCapabilities",
                "()L" + VK_CAPS_DEV + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCapsOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, VK_CAPS_DEV, "vkCmdPipelineBarrier2KHR", "J"));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        LabelNode lInvoke = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lInvoke));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lInvoke);
        il.add(new FrameNode(Opcodes.F_FULL, f3.length, f3, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, KHR_SYNC2, "vkCmdPipelineBarrier2KHR", SAFE_BARRIER_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCapsOk);
        il.add(new FrameNode(Opcodes.F_FULL, f2.length, f2, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }
}
"""


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in ALL_JARS:
                cand = p / name
                if cand.is_file():
                    r = cand.resolve()
                    if r not in seen:
                        seen.add(r)
                        found.append(cand)
        elif p.is_file():
            if p.name not in ALL_JARS:
                raise SystemExit(f"ERROR: unsupported JAR {p.name} (expected one of {ALL_JARS})")
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                found.append(p)
        else:
            raise SystemExit(f"ERROR: target not found: {p}")
    if not found:
        raise SystemExit(f"ERROR: none of {ALL_JARS} found in {raw_targets}")
    return found


def run_java_patcher(mode: str, targets: list[Path]) -> int:
    asm_cp = find_asm_classpath()
    javac, java_exe = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="s70_vram5_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70VulkanBuffers.java"
        out_dir = tdir / "classes"
        out_dir.mkdir(parents=True, exist_ok=True)
        src.write_text(JAVA_SRC.lstrip(), encoding="utf-8", newline="\n")

        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", asm_cp, "-d", str(out_dir), str(src)],
            capture_output=True,
        )
        if comp.returncode != 0:
            sys.stderr.write("javac failed:\n" + (comp.stdout + comp.stderr).decode("utf-8", errors="replace"))
            return 2

        proc = subprocess.run(
            [java_exe, "-cp", f"{out_dir}{os.pathsep}{asm_cp}", "PatchS70VulkanBuffers", mode, *(str(p) for p in targets)],
            capture_output=True,
        )
        out = (proc.stdout + proc.stderr).decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if mode == "apply" and proc.returncode == 0:
            for jar in targets:
                verify_zip_integrity(jar)
        return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff fully patched, 1 if pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("--mods", metavar="DIR", help="Optional mods directory")
    parser.add_argument("targets", nargs="*", help="JAR path(s) or mods directory")
    args = parser.parse_args(argv)

    raw_targets = list(args.targets)
    if args.mods:
        raw_targets.append(args.mods)
    if not raw_targets:
        parser.error("Provide at least one JAR path or mods directory (or --mods DIR)")

    targets = resolve_targets(raw_targets)
    return run_java_patcher("apply" if args.apply else "check", targets)


if __name__ == "__main__":
    raise SystemExit(main())
