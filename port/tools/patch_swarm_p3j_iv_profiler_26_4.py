#!/usr/bin/env python3
"""p3j MC 26.4 patcher: fix Immersive Vehicles EntityManager.doTick ActiveProfiler underflow.

Root cause (board #405 / #406 / #407):
  In `Immersive-Vehicles-26.4-24.0.0.jar`,
  `minecrafttransportsimulator/baseclasses/EntityManager.doTick(AEntityA_Base)` calls:
    1. `entity.world.beginProfiling("Entity_" + entity.uniqueUUID, true)` -> `push()` (+1)
    2. For every `AEntityD_Definable` (including every player's `EntityPlayerGun`):
       - `entity.world.beginProfiling("MainUpdate", false)` -> BUG! `false` invokes
         `popPush()` instead of `push()`, keeping stack depth at +1.
       - `entity.world.beginProfiling("PostUpdate", false)` -> `popPush()` (+1)
       - `entity.world.endProfiling()` -> `pop()` (depth 0)
    3. `entity.world.endProfiling()` -> `pop()` (depth -1!)

  Because `EntityManager.tickAll` ticks every player's `EntityPlayerGun` at 20 Hz on the
  client, every client tick pops one caller profiler frame from `ActiveProfiler`, stripping
  `root.` / `root.tick.` prefixes and spamming:
    `Tried to pop one too many times! Mismatched push() and pop()?`
  at ~20 Hz whenever `F3+1` (Profiler Pie Chart) is open.

Fix (`Immersive-Vehicles-26.4-24.0.0.jar`, 2 classes; non-overlapping with Run 6,
Run 13, and Swarm Client patchers):
  1. `minecrafttransportsimulator/baseclasses/EntityManager.class`:
     - In `doTick(AEntityA_Base)`: flip `beginProfiling("MainUpdate", false)` (`ICONST_0`)
       to `beginProfiling("MainUpdate", true)` (`ICONST_1`), balancing all branches to net 0.
  2. `mcinterface261/WrapperWorld.class` (defense-in-depth):
     - Add `private int oalgo$profileDepth` instance counter.
     - `beginProfiling(String, boolean)`: increment `oalgo$profileDepth` on `subProfile=true`
       before `Profiler.get().push(name)`; on `subProfile=false`, only call `popPush(name)`
       when `oalgo$profileDepth > 0` (never pops or leaks caller frames when depth == 0).
     - `endProfiling()`: only decrement `oalgo$profileDepth` and call `Profiler.get().pop()`
       when `oalgo$profileDepth > 0`.

Usage:
  python -B port/tools/patch_swarm_p3j_iv_profiler_26_4.py --check <mods_dir|jar>... [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p3j_iv_profiler_26_4.py --apply <mods_dir|jar>... [--asm-dir <dir>]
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
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3jIvProfilerPatcher {
    private static final String IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar";

    private static final String EM_OWNER = "minecrafttransportsimulator/baseclasses/EntityManager";
    private static final String EM_ENTRY = EM_OWNER + ".class";
    private static final String DO_TICK_NAME = "doTick";
    private static final String DO_TICK_DESC =
        "(Lminecrafttransportsimulator/entities/components/AEntityA_Base;)V";

    private static final String WW_OWNER = "mcinterface261/WrapperWorld";
    private static final String WW_ENTRY = WW_OWNER + ".class";
    private static final String AWRAPPER_WORLD = "minecrafttransportsimulator/mcinterface/AWrapperWorld";
    private static final String DEPTH_FIELD = "oalgo$profileDepth";

    private static final String PROFILER = "net/minecraft/util/profiling/Profiler";
    private static final String PROFILER_FILLER = "net/minecraft/util/profiling/ProfilerFiller";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmP3jIvProfilerPatcher <apply|check> <jar>...");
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
                zf, jarName, EM_ENTRY, apply, replacements, SwarmP3jIvProfilerPatcher::patchEntityManager);
            int r2 = handleEntry(
                zf, jarName, WW_ENTRY, apply, replacements, SwarmP3jIvProfilerPatcher::patchWrapperWorld);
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

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmp3jiv.tmp");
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
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED || name.endsWith(".jar"));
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
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                    return 0;
                }
                System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                return 1;
            }
            if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 2;
        }
    }

    // --- 1. EntityManager.doTick ---

    private static byte[] patchEntityManager(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode doTick = findMethod(cn, DO_TICK_NAME, DO_TICK_DESC);
        if (doTick == null) {
            throw new IllegalStateException("Missing EntityManager.doTick(AEntityA_Base)");
        }

        List<AbstractInsnNode> ops = realInsns(doTick.instructions);
        int matchedUnpatched = 0;
        int matchedPatched = 0;
        for (int i = 0; i + 2 < ops.size(); i++) {
            AbstractInsnNode n0 = ops.get(i);
            AbstractInsnNode n1 = ops.get(i + 1);
            AbstractInsnNode n2 = ops.get(i + 2);
            if (n0 instanceof LdcInsnNode ldc
                    && "MainUpdate".equals(ldc.cst)
                    && isMethod(
                        n2,
                        Opcodes.INVOKEVIRTUAL,
                        AWRAPPER_WORLD,
                        "beginProfiling",
                        "(Ljava/lang/String;Z)V")) {
                if (n1.getOpcode() == Opcodes.ICONST_0) {
                    doTick.instructions.set(n1, new InsnNode(Opcodes.ICONST_1));
                    matchedUnpatched++;
                } else if (n1.getOpcode() == Opcodes.ICONST_1) {
                    matchedPatched++;
                } else {
                    throw new IllegalStateException(
                        "Unexpected subProfile opcode " + n1.getOpcode() + " before MainUpdate beginProfiling");
                }
            }
        }

        if (matchedUnpatched == 0 && matchedPatched == 1) {
            return null;
        }
        if (matchedUnpatched != 1 || matchedPatched != 0) {
            throw new IllegalStateException(
                "Expected exactly 1 MainUpdate beginProfiling call in EntityManager.doTick, found unpatched="
                    + matchedUnpatched
                    + " patched="
                    + matchedPatched);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 2. WrapperWorld defense-in-depth depth guard ---

    private static byte[] patchWrapperWorld(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;

        if (!hasField(cn, DEPTH_FIELD, "I")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, DEPTH_FIELD, "I", null, null));
            changed = true;
        }

        MethodNode beginProf = findMethod(cn, "beginProfiling", "(Ljava/lang/String;Z)V");
        if (beginProf == null) {
            throw new IllegalStateException("Missing WrapperWorld.beginProfiling(String, boolean)");
        }
        if (!referencesDepthField(beginProf)) {
            verifyOriginalBeginProfiling(beginProf);
            rewriteBeginProfiling(beginProf);
            changed = true;
        }

        MethodNode endProf = findMethod(cn, "endProfiling", "()V");
        if (endProf == null) {
            throw new IllegalStateException("Missing WrapperWorld.endProfiling()");
        }
        if (!referencesDepthField(endProf)) {
            verifyOriginalEndProfiling(endProf);
            rewriteEndProfiling(endProf);
            changed = true;
        }

        if (!changed) {
            return null;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean referencesDepthField(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && WW_OWNER.equals(fi.owner)
                    && DEPTH_FIELD.equals(fi.name)
                    && "I".equals(fi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyOriginalBeginProfiling(MethodNode mn) {
        boolean hasPush = false;
        boolean hasPopPush = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "push", "(Ljava/lang/String;)V")) {
                hasPush = true;
            } else if (isMethod(n, Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "popPush", "(Ljava/lang/String;)V")) {
                hasPopPush = true;
            }
        }
        if (!hasPush || !hasPopPush) {
            throw new IllegalStateException("Unexpected WrapperWorld.beginProfiling bytecode");
        }
    }

    private static void verifyOriginalEndProfiling(MethodNode mn) {
        boolean hasPop = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "pop", "()V")) {
                hasPop = true;
            }
        }
        if (!hasPop) {
            throw new IllegalStateException("Unexpected WrapperWorld.endProfiling bytecode");
        }
    }

    private static void rewriteBeginProfiling(MethodNode mn) {
        InsnList ins = new InsnList();
        LabelNode lElse = new LabelNode();
        LabelNode lRet = new LabelNode();

        // if (subProfile) { this.oalgo$profileDepth++; Profiler.get().push(name); return; }
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lElse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, WW_OWNER, DEPTH_FIELD, "I"));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, WW_OWNER, DEPTH_FIELD, "I"));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, PROFILER, "get", "()L" + PROFILER_FILLER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "push", "(Ljava/lang/String;)V", true));
        ins.add(new InsnNode(Opcodes.RETURN));

        // else if (this.oalgo$profileDepth > 0) { Profiler.get().popPush(name); }
        ins.add(lElse);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, WW_OWNER, DEPTH_FIELD, "I"));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, PROFILER, "get", "()L" + PROFILER_FILLER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "popPush", "(Ljava/lang/String;)V", true));

        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = ins;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.maxStack = 4;
        mn.maxLocals = 3;
    }

    private static void rewriteEndProfiling(MethodNode mn) {
        InsnList ins = new InsnList();
        LabelNode lRet = new LabelNode();

        // if (this.oalgo$profileDepth > 0) { this.oalgo$profileDepth--; Profiler.get().pop(); }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, WW_OWNER, DEPTH_FIELD, "I"));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, WW_OWNER, DEPTH_FIELD, "I"));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, WW_OWNER, DEPTH_FIELD, "I"));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, PROFILER, "get", "()L" + PROFILER_FILLER + ";", false));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "pop", "()V", true));

        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = ins;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.maxStack = 4;
        mn.maxLocals = 1;
    }

    // --- Helpers ---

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
    with tempfile.TemporaryDirectory(prefix="swarm_p3j_iv_") as tmp:
        src = Path(tmp) / "SwarmP3jIvProfilerPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return 2
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmP3jIvProfilerPatcher", mode] + [str(j) for j in jars]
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
        description="p3j (MC 26.4) Immersive Vehicles ActiveProfiler balance patcher."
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
        print(f"p3j IV profiler --apply completed on {len(jars)} jar(s).")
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
