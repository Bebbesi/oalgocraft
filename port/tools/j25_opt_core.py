#!/usr/bin/env python3
"""Shared OW2 ASM 9.11 Java 25 bytecode optimization engine for OalgoCraft 26.4.

Safety invariants:
- Strictly uses ClassWriter(cr, ClassWriter.COMPUTE_MAXS) on existing methods:
  never recomputes StackMapTables of existing methods (eliminates off-classpath
  getCommonSuperClass VerifyError regressions).
- Zero <clinit> side effects: Enum.values() caching and constant Pattern.compile()
  hoisting use 8-instruction lazy private static synthetic helpers with an exact
  explicit F_SAME1 StackMapTable frame (eliminates <clinit> ordering NPEs, circular
  static init deadlocks, and eager client-class loading on dedicated servers).
- Automatically migrates legacy eager-$j25$ev$* / $oalgo_ev$* <clinit> fields
  in-place to the lazy helper pattern.
- Verifies every modified class with CheckClassAdapter before accepting output
  and enforces classfile major version <= 69 (Java 25).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
)

JAVA_ENGINE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class J25OptEngine {
    static final class Stats {
        int classesScanned;
        int classesPatched;
        int legacyMigrated;
        int enumValuesCached;
        int patternsHoisted;
        int mathRandomReplaced;
        int stringBuffersReplaced;
        int verifierRejected;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: J25OptEngine <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }

        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            Stats st = new Stats();
            boolean changed = processJarFile(jarPath, apply, st);
            if (changed) anyPending = true;
            System.out.printf(
                "JAR=%s mode=%s changed=%s scanned=%d patched=%d migrated=%d enum=%d pat=%d rand=%d sb=%d rejected=%d%n",
                jarPath.getFileName(), mode, changed,
                st.classesScanned, st.classesPatched, st.legacyMigrated,
                st.enumValuesCached, st.patternsHoisted, st.mathRandomReplaced,
                st.stringBuffersReplaced, st.verifierRejected
            );
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJarFile(Path jarPath, boolean apply, Stats st) throws Exception {
        byte[] copyBuf = new byte[65536];
        Set<String> jarClasses = new HashSet<>();
        List<ZipEntry> entries = new ArrayList<>();
        Set<String> seenNames = new HashSet<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!seenNames.add(name)) {
                    throw new IllegalStateException("Duplicate entry in source jar " + jarPath.getFileName() + ": " + name);
                }
                entries.add(ze);
                if (name.endsWith(".class") && !name.equals("module-info.class")) {
                    jarClasses.add(name.substring(0, name.length() - 6));
                }
            }

            boolean anyChanged = false;
            Map<String, byte[]> replacements = apply ? new HashMap<>() : Collections.emptyMap();

            for (ZipEntry ze : entries) {
                String name = ze.getName();
                if (name.endsWith(".class") && !name.equals("module-info.class") && !name.startsWith("META-INF/versions/")) {
                    st.classesScanned++;
                    byte[] data;
                    try (InputStream is = zf.getInputStream(ze)) {
                        data = is.readAllBytes();
                    }
                    byte[] patched = transformClass(data, jarClasses, st);
                    if (patched != null) {
                        anyChanged = true;
                        st.classesPatched++;
                        if (apply) {
                            replacements.put(name, patched);
                        }
                    }
                } else if (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar")) {
                    byte[] data;
                    try (InputStream is = zf.getInputStream(ze)) {
                        data = is.readAllBytes();
                    }
                    byte[] nested = processJarBytes(data, apply, st);
                    if (nested != null) {
                        anyChanged = true;
                        if (apply) {
                            replacements.put(name, nested);
                        }
                    }
                }
            }

            if (!anyChanged) {
                return false;
            }
            if (!apply) {
                return true;
            }

            Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".j25tmp");
            try {
                try (ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), 65536))) {
                    zos.setLevel(6);
                    for (ZipEntry orig : entries) {
                        String name = orig.getName();
                        if (isSignatureEntry(name)) continue;
                        byte[] replaced = replacements.get(name);
                        boolean forceStored = orig.isDirectory()
                                || orig.getMethod() == ZipEntry.STORED
                                || name.startsWith("META-INF/jarjar/");
                        ZipEntry out = new ZipEntry(name);
                        if (orig.getLastModifiedTime() != null) out.setLastModifiedTime(orig.getLastModifiedTime());
                        if (forceStored) {
                            out.setMethod(ZipEntry.STORED);
                            if (orig.isDirectory()) {
                                out.setSize(0);
                                out.setCompressedSize(0);
                                out.setCrc(0);
                                zos.putNextEntry(out);
                            } else if (replaced != null) {
                                out.setSize(replaced.length);
                                out.setCompressedSize(replaced.length);
                                CRC32 crc = new CRC32();
                                crc.update(replaced);
                                out.setCrc(crc.getValue());
                                zos.putNextEntry(out);
                                zos.write(replaced);
                            } else if (orig.getMethod() == ZipEntry.STORED && orig.getSize() >= 0 && orig.getCrc() >= 0) {
                                out.setSize(orig.getSize());
                                out.setCompressedSize(orig.getSize());
                                out.setCrc(orig.getCrc());
                                zos.putNextEntry(out);
                                try (InputStream is = zf.getInputStream(orig)) {
                                    int n;
                                    while ((n = is.read(copyBuf)) != -1) {
                                        zos.write(copyBuf, 0, n);
                                    }
                                }
                            } else {
                                byte[] raw;
                                try (InputStream is = zf.getInputStream(orig)) {
                                    raw = is.readAllBytes();
                                }
                                out.setSize(raw.length);
                                out.setCompressedSize(raw.length);
                                CRC32 crc = new CRC32();
                                crc.update(raw);
                                out.setCrc(crc.getValue());
                                zos.putNextEntry(out);
                                zos.write(raw);
                            }
                        } else {
                            out.setMethod(ZipEntry.DEFLATED);
                            zos.putNextEntry(out);
                            if (replaced != null) {
                                zos.write(replaced);
                            } else {
                                try (InputStream is = zf.getInputStream(orig)) {
                                    int n;
                                    while ((n = is.read(copyBuf)) != -1) {
                                        zos.write(copyBuf, 0, n);
                                    }
                                }
                            }
                        }
                        zos.closeEntry();
                    }
                }
            } catch (Throwable t) {
                Files.deleteIfExists(tmp);
                throw t;
            }

            // Validate output ZIP structure, duplicate entries, and CRCs once before replacing original.
            try (ZipFile chk = new ZipFile(tmp.toFile())) {
                Set<String> outSeen = new HashSet<>();
                Enumeration<? extends ZipEntry> cen = chk.entries();
                while (cen.hasMoreElements()) {
                    ZipEntry ze = cen.nextElement();
                    if (!outSeen.add(ze.getName())) {
                        Files.deleteIfExists(tmp);
                        throw new IllegalStateException("Duplicate entry in output jar " + jarPath.getFileName() + ": " + ze.getName());
                    }
                    try (InputStream is = chk.getInputStream(ze)) {
                        while (is.read(copyBuf) != -1) {
                            // Drain to trigger CRC verification.
                        }
                    }
                }
            } catch (Throwable t) {
                Files.deleteIfExists(tmp);
                throw t;
            }

            IOException last = null;
            for (int attempt = 0; attempt < 8; attempt++) {
                try {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                    last = null;
                    break;
                } catch (IOException ex) {
                    last = ex;
                    Thread.sleep(400);
                }
            }
            if (last != null) {
                Files.deleteIfExists(tmp);
                throw last;
            }
        }
        return true;
    }

    private static byte[] processJarBytes(byte[] jarBytes, boolean apply, Stats st) throws Exception {
        Set<String> jarClasses = new HashSet<>();
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = apply ? new LinkedHashMap<>() : Collections.emptyMap();
        List<String> classNames = new ArrayList<>();
        List<byte[]> classBytesList = new ArrayList<>();
        List<String> nestedNames = new ArrayList<>();
        List<byte[]> nestedBytesList = new ArrayList<>();
        Set<String> seenNames = new HashSet<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (!seenNames.add(name)) {
                    throw new IllegalStateException("Duplicate entry in nested jar: " + name);
                }
                boolean isClass = name.endsWith(".class") && !name.equals("module-info.class");
                boolean isNested = name.startsWith("META-INF/jarjar/") && name.endsWith(".jar");
                if (isClass) {
                    jarClasses.add(name.substring(0, name.length() - 6));
                }
                if (apply) {
                    byte[] data = zis.readAllBytes();
                    entries.add(ze);
                    entryData.put(name, data);
                    if (isClass && !name.startsWith("META-INF/versions/")) {
                        classNames.add(name);
                        classBytesList.add(data);
                    } else if (isNested) {
                        nestedNames.add(name);
                        nestedBytesList.add(data);
                    }
                } else if ((isClass && !name.startsWith("META-INF/versions/")) || isNested) {
                    byte[] data = zis.readAllBytes();
                    if (isClass) {
                        classNames.add(name);
                        classBytesList.add(data);
                    } else {
                        nestedNames.add(name);
                        nestedBytesList.add(data);
                    }
                }
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = apply ? new HashMap<>() : Collections.emptyMap();

        for (int i = 0; i < classNames.size(); i++) {
            String name = classNames.get(i);
            byte[] data = classBytesList.get(i);
            st.classesScanned++;
            byte[] patched = transformClass(data, jarClasses, st);
            if (patched != null) {
                anyChanged = true;
                st.classesPatched++;
                if (apply) {
                    replacements.put(name, patched);
                }
            }
        }
        for (int i = 0; i < nestedNames.size(); i++) {
            String name = nestedNames.get(i);
            byte[] nested = processJarBytes(nestedBytesList.get(i), apply, st);
            if (nested != null) {
                anyChanged = true;
                if (apply) {
                    replacements.put(name, nested);
                }
            }
        }

        if (!anyChanged) return null;
        if (!apply) return new byte[0];

        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignatureEntry(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry out = new ZipEntry(name);
                if (orig.getLastModifiedTime() != null) out.setLastModifiedTime(orig.getLastModifiedTime());
                int method = (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED || name.startsWith("META-INF/jarjar/"))
                        ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!orig.isDirectory()) {
                    zos.write(data);
                }
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean isMixinClass(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        return false;
    }

    private static boolean isLegacyFieldName(String name) {
        return name.startsWith("$j25$ev$") || name.startsWith("$oalgo_ev$")
                || name.startsWith("$j25$pat$") || name.startsWith("$oalgo_pat$")
                || name.startsWith("$j25$p$");
    }

    private static boolean isSafeEnumOwner(String enumOwner, String currentOwner, Set<String> jarClasses) {
        if (enumOwner.equals(currentOwner)) return true;
        if (enumOwner.contains("/client/") || enumOwner.startsWith("net/minecraft/client/")) return false;
        if (enumOwner.endsWith("$Entries") || enumOwner.contains("kotlin/enums/")) return false;
        if (jarClasses.contains(enumOwner)) return true;
        return enumOwner.startsWith("java/")
                || enumOwner.startsWith("net/minecraft/")
                || enumOwner.startsWith("net/neoforged/");
    }

    private static byte[] transformClass(byte[] classBytes, Set<String> jarClasses, Stats st) {
        ClassReader cr;
        try {
            cr = new ClassReader(classBytes);
        } catch (Throwable t) {
            return null;
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        try {
            cr.accept(cn, 0);
        } catch (Throwable t) {
            return null;
        }

        if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION | Opcodes.ACC_MODULE)) != 0) {
            return null;
        }
        if ((cn.version & 0xFFFF) > 69) {
            return null;
        }
        if (isMixinClass(cn)) {
            return null;
        }
        // Skip classes whose Enum.values() calls are targeted by Mixin @Redirect/@WrapOperation
        if (cn.name.endsWith("/GunRefitScreen")) {
            return null;
        }

        boolean modified = false;
        Set<String> existingFieldNames = new HashSet<>();
        Set<String> existingMethodNames = new HashSet<>();
        Map<String, String> existingLazyEnumHelpers = new HashMap<>(); // enumOwner -> helperName
        Map<String, String> existingLazyPatHelpers = new HashMap<>();  // regex -> helperName

        for (FieldNode fn : cn.fields) {
            existingFieldNames.add(fn.name);
        }
        for (MethodNode mn : cn.methods) {
            existingMethodNames.add(mn.name);
            if (mn.name.startsWith("$j25$get$") && mn.desc.startsWith("()[L") && mn.desc.endsWith(";")) {
                String eo = mn.desc.substring(4, mn.desc.length() - 1);
                existingLazyEnumHelpers.put(eo, mn.name);
            } else if (mn.name.startsWith("$j25$pat$") && "()Ljava/util/regex/Pattern;".equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                        existingLazyPatHelpers.put(s, mn.name);
                        break;
                    }
                }
            }
        }

        // Step 1: Migrate any legacy eager <clinit> $j25$ev$* / $oalgo_ev$* / $j25$pat$* fields
        Map<String, String> legacyEnumFields = new LinkedHashMap<>(); // oldField -> enumOwner
        Map<String, String> legacyPatFields = new LinkedHashMap<>();  // oldField -> regex
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }

        if (clinit != null) {
            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == Opcodes.PUTSTATIC && insn instanceof FieldInsnNode put) {
                    if (put.owner.equals(cn.name) && isLegacyFieldName(put.name)) {
                        AbstractInsnNode prev = prevReal(put);
                        if (prev instanceof MethodInsnNode call && call.getOpcode() == Opcodes.INVOKESTATIC) {
                            if ("values".equals(call.name) && call.desc.equals("()[L" + call.owner + ";")) {
                                legacyEnumFields.put(put.name, call.owner);
                                toRemove.add(call);
                                toRemove.add(put);
                            } else if ("java/util/regex/Pattern".equals(call.owner)
                                    && "compile".equals(call.name)
                                    && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(call.desc)) {
                                AbstractInsnNode prev2 = prevReal(call);
                                if (prev2 instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                    legacyPatFields.put(put.name, regex);
                                    toRemove.add(ldc);
                                    toRemove.add(call);
                                    toRemove.add(put);
                                }
                            }
                        }
                    }
                }
            }
            if (!toRemove.isEmpty()) {
                for (AbstractInsnNode rem : toRemove) {
                    clinit.instructions.remove(rem);
                }
                Set<String> migratedFields = new HashSet<>();
                migratedFields.addAll(legacyEnumFields.keySet());
                migratedFields.addAll(legacyPatFields.keySet());
                cn.fields.removeIf(fn -> migratedFields.contains(fn.name));
                existingFieldNames.removeAll(migratedFields);
                modified = true;
                st.legacyMigrated += migratedFields.size();
            }
        }

        // Maps for newly created lazy helpers in this pass
        Map<String, String> newEnumHelpers = new LinkedHashMap<>(); // enumOwner -> helperName
        Map<String, String> newPatHelpers = new LinkedHashMap<>();  // regex -> helperName

        int locEnum = 0;
        int locPat = 0;
        int locRand = 0;
        int locSb = 0;

        // Helper lambda-style allocators
        java.util.function.Function<String, String> getOrCreateEnumHelper = (enumOwner) -> {
            String h = existingLazyEnumHelpers.get(enumOwner);
            if (h != null) return h;
            h = newEnumHelpers.get(enumOwner);
            if (h != null) return h;
            int idx = 0;
            while (existingMethodNames.contains("$j25$get$" + idx) || existingFieldNames.contains("$j25$laz$ev$" + idx)) {
                idx++;
            }
            String helperName = "$j25$get$" + idx;
            existingMethodNames.add(helperName);
            existingFieldNames.add("$j25$laz$ev$" + idx);
            newEnumHelpers.put(enumOwner, helperName);
            return helperName;
        };

        java.util.function.Function<String, String> getOrCreatePatHelper = (regex) -> {
            String h = existingLazyPatHelpers.get(regex);
            if (h != null) return h;
            h = newPatHelpers.get(regex);
            if (h != null) return h;
            int idx = 0;
            while (existingMethodNames.contains("$j25$pat$" + idx) || existingFieldNames.contains("$j25$laz$pat$" + idx)) {
                idx++;
            }
            String helperName = "$j25$pat$" + idx;
            existingMethodNames.add(helperName);
            existingFieldNames.add("$j25$laz$pat$" + idx);
            newPatHelpers.put(regex, helperName);
            return helperName;
        };

        // Step 2: Rewrite migrated GETSTATIC sites + optimize new call sites in non-<clinit> methods
        for (MethodNode mn : new ArrayList<>(cn.methods)) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            if (mn.name.startsWith("$j25$")) continue;

            // Rewrite legacy GETSTATIC references in ALL methods (including <clinit> if any)
            if (!legacyEnumFields.isEmpty() || !legacyPatFields.isEmpty()) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode get && get.owner.equals(cn.name)) {
                        if (legacyEnumFields.containsKey(get.name)) {
                            String eo = legacyEnumFields.get(get.name);
                            String helper = getOrCreateEnumHelper.apply(eo);
                            mn.instructions.set(get, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, cn.name, helper, "()[L" + eo + ";", false));
                            modified = true;
                        } else if (legacyPatFields.containsKey(get.name)) {
                            String regex = legacyPatFields.get(get.name);
                            String helper = getOrCreatePatHelper.apply(regex);
                            mn.instructions.set(get, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                            modified = true;
                        }
                    }
                    insn = next;
                }
            }

            if ("<clinit>".equals(mn.name)) continue;

            // Pass A: Escape-analyzed Enum.values() -> lazy helper
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode call) {
                    if ("values".equals(call.name) && call.desc.equals("()[L" + call.owner + ";")) {
                        if (isSafeEnumOwner(call.owner, cn.name, jarClasses) && isReadOnlyEnumArrayUse(mn, call)) {
                            String helper = getOrCreateEnumHelper.apply(call.owner);
                            mn.instructions.set(call, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, cn.name, helper, call.desc, false));
                            modified = true;
                            locEnum++;
                        }
                    } else if ("java/util/regex/Pattern".equals(call.owner)
                            && "compile".equals(call.name)
                            && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(call.desc)) {
                        AbstractInsnNode prev = call.getPrevious();
                        if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                            String helper = getOrCreatePatHelper.apply(regex);
                            mn.instructions.remove(ldc);
                            mn.instructions.set(call, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                            modified = true;
                            locPat++;
                        }
                    } else if ("java/lang/Math".equals(call.owner)
                            && "random".equals(call.name)
                            && "()D".equals(call.desc)) {
                        InsnList repl = new InsnList();
                        repl.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom",
                                "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                        repl.add(new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom",
                                "nextDouble", "()D", false));
                        mn.instructions.insertBefore(call, repl);
                        mn.instructions.remove(call);
                        modified = true;
                        locRand++;
                    }
                }
                insn = next;
            }

            // Pass D: Local non-escaping StringBuffer -> StringBuilder
            int sbConv = tryConvertLocalStringBuffer(mn);
            if (sbConv > 0) {
                modified = true;
                locSb += sbConv;
            }
        }

        if (!modified) return null;

        boolean emitFrames = (cn.version & 0xFFFF) >= Opcodes.V1_6;

        // Emit new lazy enum fields & helper methods
        for (Map.Entry<String, String> e : newEnumHelpers.entrySet()) {
            String eo = e.getKey();
            String helperName = e.getValue();
            String idxStr = helperName.substring("$j25$get$".length());
            String fieldName = "$j25$laz$ev$" + idxStr;
            String arrDesc = "[L" + eo + ";";

            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    fieldName, arrDesc, null, null));

            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    helperName, "()" + arrDesc, null, null);
            LabelNode lRet = new LabelNode();
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, arrDesc));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, eo, "values", "()" + arrDesc, false));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, arrDesc));
            helper.instructions.add(lRet);
            if (emitFrames) {
                helper.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{arrDesc}));
            }
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            helper.maxStack = 2;
            helper.maxLocals = 0;
            cn.methods.add(helper);
        }

        // Emit new lazy Pattern fields & helper methods
        for (Map.Entry<String, String> e : newPatHelpers.entrySet()) {
            String regex = e.getKey();
            String helperName = e.getValue();
            String idxStr = helperName.substring("$j25$pat$".length());
            String fieldName = "$j25$laz$pat$" + idxStr;
            String patDesc = "Ljava/util/regex/Pattern;";

            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    fieldName, patDesc, null, null));

            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    helperName, "()" + patDesc, null, null);
            LabelNode lRet = new LabelNode();
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, patDesc));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(new LdcInsnNode(regex));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile",
                    "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, patDesc));
            helper.instructions.add(lRet);
            if (emitFrames) {
                helper.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/util/regex/Pattern"}));
            }
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            helper.maxStack = 2;
            helper.maxLocals = 0;
            cn.methods.add(helper);
        }

        // Write strictly with COMPUTE_MAXS (NEVER COMPUTE_FRAMES!)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        // Self-verify with CheckClassAdapter + BasicVerifier (no off-classpath Class.forName)
        try {
            ClassNode checkNode = new ClassNode(Opcodes.ASM9);
            new ClassReader(outBytes).accept(new CheckClassAdapter(checkNode, false), 0);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : checkNode.methods) {
                if (mn.instructions != null && mn.instructions.size() > 0) {
                    analyzer.analyze(checkNode.name, mn);
                }
            }
        } catch (Throwable t) {
            st.verifierRejected++;
            return null;
        }

        st.enumValuesCached += locEnum;
        st.patternsHoisted += locPat;
        st.mathRandomReplaced += locRand;
        st.stringBuffersReplaced += locSb;
        return outBytes;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    /**
     * Conservative escape analysis: returns true ONLY if the array returned by
     * Enum.values() is consumed strictly read-only (ARRAYLENGTH, AALOAD, or stored
     * into a local variable that is ONLY ever read for ARRAYLENGTH / AALOAD).
     */
    private static boolean isReadOnlyEnumArrayUse(MethodNode mn, MethodInsnNode call) {
        AbstractInsnNode n1 = nextReal(call);
        if (n1 == null) return false;
        int op1 = n1.getOpcode();
        if (op1 == Opcodes.ARRAYLENGTH) return true;
        // Pattern: Enum.values()[idx] -> ILOAD/ICONST/BIPUSH/SIPUSH/LDC/GETFIELD/GETSTATIC/INVOKE... + AALOAD
        if (op1 == Opcodes.ILOAD || (op1 >= Opcodes.ICONST_0 && op1 <= Opcodes.ICONST_5)
                || op1 == Opcodes.BIPUSH || op1 == Opcodes.SIPUSH) {
            AbstractInsnNode n2 = nextReal(n1);
            if (n2 != null && n2.getOpcode() == Opcodes.AALOAD) return true;
        }
        // Pattern: for-each loop: ASTORE var; ALOAD var; ARRAYLENGTH; ... ALOAD var; ILOAD idx; AALOAD
        if (op1 == Opcodes.ASTORE && n1 instanceof VarInsnNode store) {
            int varIdx = store.var;
            int stores = 0;
            int reads = 0;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof VarInsnNode v && v.var == varIdx) {
                    if (v.getOpcode() == Opcodes.ASTORE) {
                        stores++;
                        if (stores > 1) return false;
                    } else if (v.getOpcode() == Opcodes.ALOAD) {
                        reads++;
                        AbstractInsnNode u1 = nextReal(v);
                        if (u1 == null) return false;
                        int uop = u1.getOpcode();
                        if (uop == Opcodes.ARRAYLENGTH) continue;
                        if (uop == Opcodes.ILOAD || (uop >= Opcodes.ICONST_0 && uop <= Opcodes.ICONST_5)
                                || uop == Opcodes.BIPUSH || uop == Opcodes.SIPUSH) {
                            AbstractInsnNode u2 = nextReal(u1);
                            if (u2 != null && u2.getOpcode() == Opcodes.AALOAD) continue;
                        }
                        return false;
                    } else {
                        return false;
                    }
                }
            }
            return stores == 1 && reads >= 1;
        }
        return false;
    }

    /**
     * Conservative local non-escaping StringBuffer -> StringBuilder conversion.
     */
    private static int tryConvertLocalStringBuffer(MethodNode mn) {
        if (mn.desc.contains("StringBuffer")) return 0;
        boolean hasNewSb = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.NEW && insn instanceof TypeInsnNode t
                    && "java/lang/StringBuffer".equals(t.desc)) {
                hasNewSb = true;
            }
            // Bail out if StringBuffer escapes to any external method, field, return, or array
            if (insn instanceof FieldInsnNode f && f.desc.contains("StringBuffer")) return 0;
            if (insn instanceof MethodInsnNode m) {
                if (!"java/lang/StringBuffer".equals(m.owner) && m.desc.contains("StringBuffer")) return 0;
            }
            if (insn instanceof InvokeDynamicInsnNode indy && indy.desc.contains("StringBuffer")) return 0;
            if (insn instanceof TypeInsnNode t && t.getOpcode() != Opcodes.NEW && t.desc.contains("StringBuffer")) return 0;
        }
        if (!hasNewSb) return 0;

        int converted = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.NEW && insn instanceof TypeInsnNode t
                    && "java/lang/StringBuffer".equals(t.desc)) {
                t.desc = "java/lang/StringBuilder";
                converted++;
            } else if (insn instanceof MethodInsnNode m && "java/lang/StringBuffer".equals(m.owner)) {
                m.owner = "java/lang/StringBuilder";
                m.desc = m.desc.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
            } else if (insn instanceof FrameNode fn) {
                replaceFrameType(fn.local, "java/lang/StringBuffer", "java/lang/StringBuilder");
                replaceFrameType(fn.stack, "java/lang/StringBuffer", "java/lang/StringBuilder");
            }
        }
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if ("Ljava/lang/StringBuffer;".equals(lv.desc)) {
                    lv.desc = "Ljava/lang/StringBuilder;";
                }
            }
        }
        return converted;
    }

    private static void replaceFrameType(List<Object> items, String oldType, String newType) {
        if (items == null) return;
        for (int i = 0; i < items.size(); i++) {
            if (oldType.equals(items.get(i))) {
                items.set(i, newType);
            }
        }
    }
}
"""


def _cache_root() -> Path:
    env = os.environ.get("OALGO_PATCH_CACHE_DIR")
    return Path(env) if env else (Path(tempfile.gettempdir()) / "oalgo_asm_cache")


def _engine_cache_key(javac: str, asm_cp: str) -> str:
    h = hashlib.sha256()
    h.update(b"J25OptEngine:release21:")
    h.update(JAVA_ENGINE.encode("utf-8"))
    h.update(javac.encode("utf-8", errors="replace"))
    try:
        st = Path(javac).stat()
        h.update(f":{st.st_size}:{st.st_mtime_ns}".encode("ascii"))
    except OSError:
        pass
    for part in asm_cp.split(os.pathsep):
        h.update(f"|{part}".encode("utf-8", errors="replace"))
        try:
            st = Path(part).stat()
            h.update(f":{st.st_size}:{st.st_mtime_ns}".encode("ascii"))
        except OSError:
            pass
    return h.hexdigest()[:24]


def _ensure_compiled_engine(javac: str, asm_cp: str) -> Path | None:
    cache_root = _cache_root()
    cache_root.mkdir(parents=True, exist_ok=True)
    target_dir = cache_root / f"j25_{_engine_cache_key(javac, asm_cp)}"
    class_file = target_dir / "J25OptEngine.class"
    if class_file.is_file():
        return target_dir

    tmp_dir = Path(tempfile.mkdtemp(prefix="j25_build_", dir=str(cache_root)))
    try:
        src = tmp_dir / "J25OptEngine.java"
        src.write_text(JAVA_ENGINE, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=str(tmp_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return None
        try:
            os.replace(tmp_dir, target_dir)
        except OSError:
            if not class_file.is_file():
                raise
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return target_dir
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


def run_engine(mode: str, jars: list[Path], asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    class_dir = _ensure_compiled_engine(javac, asm_cp)
    if class_dir is None:
        return 2
    cmd = [java, "-cp", f"{class_dir}{os.pathsep}{asm_cp}", "J25OptEngine", mode, *[str(j) for j in jars]]
    run = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    sys.stdout.write(run.stdout)
    return run.returncode


def cli_main(description: str = "Java 25 lazy-helper bytecode optimizer", argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=description)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if optimizations pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply optimizations idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jars", nargs="+", type=Path, help="Target mod/suite JAR file(s)")
    args = parser.parse_args(argv)
    mode = "apply" if args.apply else "check"
    return run_engine(mode, args.jars, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(cli_main())
