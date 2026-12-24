#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher eliminating Phase 1 Cold-Boot Full-JAR Walker hotspots (#2924 / #2927):
  1. Worldgen-Suite-26.4.jar :: de/cristelknight/cristellib/platform/NeoForgePlatformHelper
     (`walk` / `findInModFiles`: 46 Phase 1 JFR samples):
     Partitions `"data"` entries of merged suite JARs once by namespace (`OalgoNsCollector` +
     `SoftReference<ConcurrentHashMap<JarContents, Map<String, List<String>>>>`), so each mod
     in a merged suite only iterates its own namespace bucket instead of scanning 15,000+ sibling
     entries & allocating `Path.of(...)` 300,000+ times. Preserves existing `oalgo$cristelWalkCache`
     and `ZIP_STORED` on `META-INF/jarjar/*.jar`.
  2. Moogs-Suite-26.4.jar :: com/finndog/moogs_structures/config/neoforge/PlatformConfigImpl
     (`getStructureSetJsons`: 38 Phase 1 JFR samples):
     Replaces O(N) `ModList.get().getMods()` linear scan with O(1) `getModContainerById(modId)` and
     walks each unique `JarContents` at most ONCE (`OalgoStructureSetCollector` + `SoftReference`
     cache), indexing `data/<ns>/worldgen/structure_set/*.json` by namespace so all 539 mod queries
     against 130 merged JARs complete in O(1) with zero redundant ZIP scans. Preserves `ZIP_STORED`
     on `META-INF/jarjar/*.jar`.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

WORLDGEN_DEFAULT = r"C:\oalgocraft\_build\merged-suites-v5\Worldgen-Suite-26.4.jar"
MOOGS_DEFAULT = r"C:\oalgocraft\_build\merged-suites-v4\Moogs-Suite-26.4.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchPhase1JarWalkers {
    // Target 1: CristelLib in Worldgen-Suite-26.4.jar
    private static final String CRISTEL_OWNER = "de/cristelknight/cristellib/platform/NeoForgePlatformHelper";
    private static final String CRISTEL_ENTRY = CRISTEL_OWNER + ".class";
    private static final String CRISTEL_COLLECTOR = "de/cristelknight/cristellib/platform/OalgoNsCollector";
    private static final String CRISTEL_COLLECTOR_ENTRY = CRISTEL_COLLECTOR + ".class";
    private static final String CRISTEL_MARKER = "oalgo$cristelNsPartitionV2";

    // Target 2: MoogsStructures in Moogs-Suite-26.4.jar
    private static final String MOOGS_OWNER = "com/finndog/moogs_structures/config/neoforge/PlatformConfigImpl";
    private static final String MOOGS_ENTRY = MOOGS_OWNER + ".class";
    private static final String MOOGS_COLLECTOR = "com/finndog/moogs_structures/config/neoforge/OalgoStructureSetCollector";
    private static final String MOOGS_COLLECTOR_ENTRY = MOOGS_COLLECTOR + ".class";
    private static final String MOOGS_MARKER = "oalgo$moogsStructSetCacheV1";

    private static final String JAR_CONTENTS = "net/neoforged/fml/jarcontents/JarContents";
    private static final String JAR_RESOURCE = "net/neoforged/fml/jarcontents/JarResource";
    private static final String JAR_VISITOR = "net/neoforged/fml/jarcontents/JarResourceVisitor";
    private static final String IMODFILE = "net/neoforged/neoforgespi/locating/IModFile";
    private static final String IMODINFO = "net/neoforged/neoforgespi/language/IModInfo";
    private static final String IMODFILEINFO = "net/neoforged/neoforgespi/language/IModFileInfo";
    private static final String MODLIST = "net/neoforged/fml/ModList";
    private static final String MODCONTAINER = "net/neoforged/fml/ModContainer";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchPhase1JarWalkers <worldgen|moogs> <check|apply> <jarPath>");
            System.exit(2);
        }
        String target = args[0];
        String mode = args[1];
        Path jarPath = Path.of(args[2]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        if ("worldgen".equals(target)) {
            handleWorldgen(mode, jarPath);
        } else if ("moogs".equals(target)) {
            handleMoogs(mode, jarPath);
        } else {
            System.err.println("Unknown target: " + target);
            System.exit(2);
        }
    }

    private static void handleWorldgen(String mode, Path jarPath) throws Exception {
        byte[] origBytes = readEntry(jarPath, CRISTEL_ENTRY);
        boolean patched = hasMethod(origBytes, CRISTEL_MARKER) && hasEntry(jarPath, CRISTEL_COLLECTOR_ENTRY);
        if ("check".equals(mode)) {
            System.out.println("CRISTEL_NS_PARTITION_CHECK=" + (patched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(patched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (patched) {
            System.out.println("CRISTEL_NS_PARTITION_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }
        Map<String, byte[]> updates = new LinkedHashMap<>();
        updates.put(CRISTEL_ENTRY, patchCristelHelper(origBytes));
        updates.put(CRISTEL_COLLECTOR_ENTRY, buildCristelNsCollector());
        rewriteJarPreservingCompression(jarPath, updates);
        System.out.println("CRISTEL_NS_PARTITION_APPLY=PATCHED");
    }

    private static void handleMoogs(String mode, Path jarPath) throws Exception {
        byte[] origBytes = readEntry(jarPath, MOOGS_ENTRY);
        boolean patched = hasMethod(origBytes, MOOGS_MARKER) && hasEntry(jarPath, MOOGS_COLLECTOR_ENTRY);
        if ("check".equals(mode)) {
            System.out.println("MOOGS_STRUCTSET_CACHE_CHECK=" + (patched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(patched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (patched) {
            System.out.println("MOOGS_STRUCTSET_CACHE_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }
        Map<String, byte[]> updates = new LinkedHashMap<>();
        updates.put(MOOGS_ENTRY, patchMoogsPlatformConfig(origBytes));
        updates.put(MOOGS_COLLECTOR_ENTRY, buildMoogsStructSetCollector());
        rewriteJarPreservingCompression(jarPath, updates);
        System.out.println("MOOGS_STRUCTSET_CACHE_APPLY=PATCHED");
    }

    private static byte[] readEntry(Path jarPath, String entryName) throws Exception {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) {
                System.err.println("Target entry missing: " + entryName);
                System.exit(2);
            }
            try (InputStream in = zf.getInputStream(ze)) {
                return in.readAllBytes();
            }
        }
    }

    private static boolean hasEntry(Path jarPath, String entryName) throws Exception {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            return zf.getEntry(entryName) != null;
        }
    }

    private static boolean hasMethod(byte[] classBytes, String methodName) {
        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        for (MethodNode mn : cn.methods) {
            if (methodName.equals(mn.name)) return true;
        }
        return false;
    }

    private static void rewriteJarPreservingCompression(Path jarPath, Map<String, byte[]> updates) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        Set<String> written = new HashSet<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] replacement = updates.get(name);
                if (replacement != null) {
                    ZipEntry ne = new ZipEntry(name);
                    ne.setTime(0L);
                    zos.putNextEntry(ne);
                    zos.write(replacement);
                    zos.closeEntry();
                    written.add(name);
                } else {
                    byte[] raw;
                    try (InputStream in = zf.getInputStream(e)) {
                        raw = in.readAllBytes();
                    }
                    ZipEntry ne = new ZipEntry(name);
                    ne.setTime(e.getTime());
                    if (e.getMethod() == ZipEntry.STORED) {
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(raw.length);
                        ne.setCompressedSize(raw.length);
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        ne.setCrc(crc.getValue());
                    }
                    zos.putNextEntry(ne);
                    zos.write(raw);
                    zos.closeEntry();
                }
            }
            for (Map.Entry<String, byte[]> kv : updates.entrySet()) {
                if (written.add(kv.getKey())) {
                    ZipEntry ne = new ZipEntry(kv.getKey());
                    ne.setTime(0L);
                    zos.putNextEntry(ne);
                    zos.write(kv.getValue());
                    zos.closeEntry();
                }
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
    }

    // =========================================================================
    // TARGET 1: CristelLib OalgoNsCollector + NeoForgePlatformHelper
    // =========================================================================
    private static byte[] buildCristelNsCollector() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = CRISTEL_COLLECTOR;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(JAR_VISITOR);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "byNs", "Ljava/util/Map;", null, null));

        // <init>(Map)
        MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(Ljava/util/Map;)V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CRISTEL_COLLECTOR, "byNs", "Ljava/util/Map;"));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);

        // visit(String path, JarResource res)
        MethodNode visit = new MethodNode(Opcodes.ACC_PUBLIC, "visit", "(Ljava/lang/String;L" + JAR_RESOURCE + ";)V", null, null);
        InsnList il = visit.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lNoSlash = new LabelNode();
        LabelNode lAfterData = new LabelNode();
        LabelNode lHasList = new LabelNode();

        // if (path == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // String norm = path.replace('\\', '/');
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 92));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 47));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "replace", "(CC)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (norm.startsWith("/")) norm = norm.substring(1);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNoSlash));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lNoSlash);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{CRISTEL_COLLECTOR, "java/lang/String", JAR_RESOURCE, "java/lang/String"}, 0, new Object[]{}));
        // String ns = "";
        il.add(new LdcInsnNode(""));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (norm.startsWith("data/")) { int idx = norm.indexOf('/', 5); if (idx > 5) ns = norm.substring(5, idx); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("data/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterData));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 47));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lAfterData));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lAfterData);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{CRISTEL_COLLECTOR, "java/lang/String", JAR_RESOURCE, "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        // List list = (List) this.byNs.get(ns);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CRISTEL_COLLECTOR, "byNs", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CRISTEL_COLLECTOR, "byNs", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHasList);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{CRISTEL_COLLECTOR, "java/lang/String", JAR_RESOURCE, "java/lang/String", "java/lang/String", "java/util/List"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(visit);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchCristelHelper(byte[] origBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(origBytes).accept(cn, 0);

        // Remove any prior V1 fields/methods so --apply heals V1 -> V2 cleanly
        cn.fields.removeIf(f -> "oalgo$nsWalkCacheRef".equals(f.name));
        cn.methods.removeIf(m ->
            "oalgo$nsCacheMap".equals(m.name)
            || "oalgo$getDataByNs".equals(m.name)
            || "oalgo$emitList".equals(m.name)
            || "oalgo$tryFastMergedDataWalk".equals(m.name)
            || "oalgo$cristelNsPartitionV1".equals(m.name)
            || CRISTEL_MARKER.equals(m.name)
        );

        // Add field oalgo$nsWalkCacheRef
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$nsWalkCacheRef",
            "Ljava/lang/ref/SoftReference;",
            null, null
        ));

        // Rewrite findInModFiles(String, String, Predicate, Consumer) cleanly with exact StackMapTable frames
        MethodNode findMethod = null;
        for (MethodNode mn : cn.methods) {
            if ("findInModFiles".equals(mn.name) && "(Ljava/lang/String;Ljava/lang/String;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V".equals(mn.desc)) {
                findMethod = mn;
                break;
            }
        }
        if (findMethod == null) {
            throw new IllegalStateException("findInModFiles not found in " + CRISTEL_OWNER);
        }

        findMethod.instructions.clear();
        findMethod.tryCatchBlocks.clear();
        findMethod.localVariables = null;

        InsnList il = findMethod.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lFallback = new LabelNode();

        // IModFile modFile = getModFile(modId); if (modFile == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "getModFile", "(Ljava/lang/String;)L" + IMODFILE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{IMODFILE}, 0, null));
        // if (oalgo$tryFastMergedDataWalk(modFile, modId, startingFolder, filter, consumer)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$tryFastMergedDataWalk",
            "(L" + IMODFILE + ";Ljava/lang/String;Ljava/lang/String;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)Z",
            false
        ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // consumer = scopeConsumerForMergedJar(modFile, modId, startingFolder, consumer);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, CRISTEL_OWNER, "scopeConsumerForMergedJar",
            "(L" + IMODFILE + ";Ljava/lang/String;Ljava/lang/String;Ljava/util/function/Consumer;)Ljava/util/function/Consumer;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // walk(modFile.getContents(), startingFolder, filter, consumer);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODFILE, "getContents", "()L" + JAR_CONTENTS + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, CRISTEL_OWNER, "walk",
            "(L" + JAR_CONTENTS + ";Ljava/lang/String;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V",
            false
        ));
        il.add(new InsnNode(Opcodes.RETURN));

        // Add helper methods
        cn.methods.add(buildSoftRefCacheMethod(CRISTEL_OWNER, "oalgo$nsCacheMap", "oalgo$nsWalkCacheRef"));
        cn.methods.add(buildCristelGetDataByNs());
        cn.methods.add(buildCristelEmitList());
        cn.methods.add(buildCristelTryFastMergedDataWalk());
        cn.methods.add(buildMarkerMethod(CRISTEL_MARKER));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildCristelGetDataByNs() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getDataByNs",
            "(L" + JAR_CONTENTS + ";)Ljava/util/Map;",
            null, null
        );
        InsnList il = mn.instructions;
        LabelNode lBuild = new LabelNode();
        LabelNode lRetNew = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$nsCacheMap", "()Ljava/util/concurrent/ConcurrentHashMap;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lBuild);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{JAR_CONTENTS, "java/util/concurrent/ConcurrentHashMap", "java/util/Map"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("data"));
        il.add(new TypeInsnNode(Opcodes.NEW, CRISTEL_COLLECTOR));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CRISTEL_COLLECTOR, "<init>", "(Ljava/util/Map;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JAR_CONTENTS, "visitContent", "(Ljava/lang/String;L" + JAR_VISITOR + ";)V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNew));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetNew);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{JAR_CONTENTS, "java/util/concurrent/ConcurrentHashMap", "java/util/Map", "java/util/Map"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildCristelEmitList() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$emitList",
            "(Ljava/util/List;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V",
            null, null
        );
        InsnList il = mn.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lPred = new LabelNode();
        LabelNode lAccept = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/function/Predicate", "java/util/function/Consumer", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lPred));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode(".json"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAccept));

        il.add(lPred);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/util/List", "java/util/function/Predicate", "java/util/function/Consumer", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Path", "of", "(Ljava/lang/String;[Ljava/lang/String;)Ljava/nio/file/Path;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));

        il.add(lAccept);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/util/List", "java/util/function/Predicate", "java/util/function/Consumer", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/util/List", "java/util/function/Predicate", "java/util/function/Consumer", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/function/Predicate", "java/util/function/Consumer", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildCristelTryFastMergedDataWalk() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$tryFastMergedDataWalk",
            "(L" + IMODFILE + ";Ljava/lang/String;Ljava/lang/String;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)Z",
            null, null
        );
        InsnList il = mn.instructions;
        LabelNode lIsData = new LabelNode();
        LabelNode lNotMerged = new LabelNode();
        LabelNode lMerged = new LabelNode();
        LabelNode lInfoLoop = new LabelNode();
        LabelNode lHasPrimary = new LabelNode();
        LabelNode lInfoDone = new LabelNode();
        LabelNode lEntryLoop = new LabelNode();
        LabelNode lDoneTrue = new LabelNode();

        // if (!"data".equals(startingFolder)) return false;
        il.add(new LdcInsnNode("data"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lIsData));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lIsData);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // List infos = modFile.getModInfos();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODFILE, "getModInfos", "()Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNotMerged));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lMerged));

        il.add(lNotMerged);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lMerged);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List"}, 0, new Object[]{}));
        // Set siblings = new HashSet(); String primary = null; int i = 0, n = infos.size();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(lInfoLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List", "java/util/Set", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInfoDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IMODINFO));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODINFO, "getModId", "()Ljava/lang/String;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasPrimary));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lHasPrimary);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List", "java/util/Set", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lInfoLoop));

        il.add(lInfoDone);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List", "java/util/Set", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // Map byNs = oalgo$getDataByNs(modFile.getContents());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODFILE, "getContents", "()L" + JAR_CONTENTS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$getDataByNs", "(L" + JAR_CONTENTS + ";)Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // Emit byNs.get(modId) and byNs.get("")
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$emitList", "(Ljava/util/List;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new LdcInsnNode(""));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$emitList", "(Ljava/util/List;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V", false));

        // If modId.equals(primary), also emit non-sibling namespaces (excluding "")
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDoneTrue));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(lEntryLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List", "java/util/Set", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDoneTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEntryLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEntryLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$emitList", "(Ljava/util/List;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEntryLoop));

        il.add(lDoneTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{IMODFILE, "java/lang/String", "java/lang/String", "java/util/function/Predicate", "java/util/function/Consumer", "java/util/List", "java/util/Set", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // =========================================================================
    // TARGET 2: MoogsStructures OalgoStructureSetCollector + PlatformConfigImpl
    // =========================================================================
    private static byte[] buildMoogsStructSetCollector() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = MOOGS_COLLECTOR;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(JAR_VISITOR);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "byNs", "Ljava/util/Map;", null, null));

        // <init>(Map)
        MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(Ljava/util/Map;)V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, MOOGS_COLLECTOR, "byNs", "Ljava/util/Map;"));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);

        // visit(String relPath, JarResource res)
        MethodNode visit = new MethodNode(Opcodes.ACC_PUBLIC, "visit", "(Ljava/lang/String;L" + JAR_RESOURCE + ";)V", null, null);
        InsnList il = visit.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lHasMap = new LabelNode();

        visit.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));

        // if (relPath == null || !relPath.endsWith(".json") || !relPath.startsWith("data/")) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(".json"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("data/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // int idx = relPath.indexOf("/worldgen/structure_set/");
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("/worldgen/structure_set/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRet));

        // String ns = relPath.substring(5, idx);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // String name = relPath.substring(idx + 24, relPath.length() - 5);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // String key = new StringBuilder().append(ns).append(':').append(name).toString();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 58)); // ':'
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lTryStart);
        // String content = new String(res.readAllBytes(), StandardCharsets.UTF_8);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JAR_RESOURCE, "readAllBytes", "()[B", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/charset/StandardCharsets", "UTF_8", "Ljava/nio/charset/Charset;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([BLjava/nio/charset/Charset;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // Map m = (Map) this.byNs.get(ns); if (m == null) { m = new LinkedHashMap(); this.byNs.put(ns, m); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MOOGS_COLLECTOR, "byNs", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasMap));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MOOGS_COLLECTOR, "byNs", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHasMap);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{MOOGS_COLLECTOR, "java/lang/String", JAR_RESOURCE, Opcodes.INTEGER, "java/lang/String", "java/lang/String", "java/lang/String", "java/lang/String", "java/util/Map"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{MOOGS_COLLECTOR, "java/lang/String", JAR_RESOURCE, Opcodes.INTEGER, "java/lang/String", "java/lang/String", "java/lang/String"}, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/finndog/moogs_structures/MoogsStructuresCommon", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        il.add(new LdcInsnNode("Moogs Structures: could not read structure_set '{}' ({})"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{MOOGS_COLLECTOR, "java/lang/String", JAR_RESOURCE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(visit);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchMoogsPlatformConfig(byte[] origBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(origBytes).accept(cn, 0);

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$structSetCacheRef",
            "Ljava/lang/ref/SoftReference;",
            null, null
        ));

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("getStructureSetJsons".equals(mn.name) && "(Ljava/lang/String;)Ljava/util/Map;".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("getStructureSetJsons not found in " + MOOGS_OWNER);
        }

        // Replace getStructureSetJsons(String modId) body with O(1) ModList lookup + per-JarContents cache
        target.instructions.clear();
        target.tryCatchBlocks.clear();
        target.localVariables = null;

        InsnList il = target.instructions;
        LabelNode lFoundMod = new LabelNode();
        LabelNode lFoundMap = new LabelNode();

        // ModContainer mc = (ModContainer) ModList.get().getModContainerById(modId).orElse(null);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MODLIST, "get", "()L" + MODLIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODLIST, "getModContainerById", "(Ljava/lang/String;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, MODCONTAINER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFoundMod));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFoundMod);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{MOOGS_OWNER, "java/lang/String", MODCONTAINER}, 0, new Object[]{}));
        // JarContents jc = mc.getModInfo().getOwningFile().getFile().getContents();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODCONTAINER, "getModInfo", "()L" + IMODINFO + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODINFO, "getOwningFile", "()L" + IMODFILEINFO + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODFILEINFO, "getFile", "()L" + IMODFILE + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMODFILE, "getContents", "()L" + JAR_CONTENTS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOOGS_OWNER, "oalgo$getStructSetsByNs", "(L" + JAR_CONTENTS + ";)Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFoundMap));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFoundMap);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{MOOGS_OWNER, "java/lang/String", MODCONTAINER, "java/util/Map"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "(Ljava/util/Map;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(buildSoftRefCacheMethod(MOOGS_OWNER, "oalgo$structSetCache", "oalgo$structSetCacheRef"));
        cn.methods.add(buildMoogsGetStructSetsByNs());
        cn.methods.add(buildMarkerMethod(MOOGS_MARKER));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildMoogsGetStructSetsByNs() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getStructSetsByNs",
            "(L" + JAR_CONTENTS + ";)Ljava/util/Map;",
            null, null
        );
        InsnList il = mn.instructions;
        LabelNode lBuild = new LabelNode();
        LabelNode lRetNew = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOOGS_OWNER, "oalgo$structSetCache", "()Ljava/util/concurrent/ConcurrentHashMap;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lBuild);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{JAR_CONTENTS, "java/util/concurrent/ConcurrentHashMap", "java/util/Map"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("data"));
        il.add(new TypeInsnNode(Opcodes.NEW, MOOGS_COLLECTOR));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MOOGS_COLLECTOR, "<init>", "(Ljava/util/Map;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JAR_CONTENTS, "visitContent", "(Ljava/lang/String;L" + JAR_VISITOR + ";)V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNew));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetNew);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{JAR_CONTENTS, "java/util/concurrent/ConcurrentHashMap", "java/util/Map", "java/util/Map"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // Shared helpers
    private static MethodNode buildSoftRefCacheMethod(String owner, String methodName, String fieldName) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            methodName,
            "()Ljava/util/concurrent/ConcurrentHashMap;",
            null, null
        );
        InsnList il = mn.instructions;
        LabelNode lCreate = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, "Ljava/lang/ref/SoftReference;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/SoftReference", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCreate);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/ref/SoftReference"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/SoftReference"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/SoftReference", "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, fieldName, "Ljava/lang/ref/SoftReference;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildMarkerMethod(String name) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, "()Z", null, null);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }
}
"""

VERIFY_CLASSES_SRC = r"""
import java.io.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class VerifyTargetClasses {
    public static void main(String[] args) throws Exception {
        String jarPath = args[0];
        Set<String> targets = new HashSet<>(Arrays.asList(args).subList(1, args.length));
        int ok = 0, fail = 0;
        try (ZipFile zf = new ZipFile(jarPath)) {
            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) {
                    System.err.println("MISSING: " + entry);
                    fail++;
                    continue;
                }
                byte[] bytes;
                try (InputStream in = zf.getInputStream(ze)) {
                    bytes = in.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(bytes).accept(cn, 0);
                for (MethodNode mn : cn.methods) {
                    if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
                    try {
                        Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                        a.analyze(cn.name, mn);
                        ok++;
                    } catch (Throwable t) {
                        System.err.println("VERIFY FAIL " + cn.name + "." + mn.name + mn.desc + ": " + t);
                        fail++;
                    }
                }
            }
        }
        System.out.println("VERIFY_METHODS ok=" + ok + " fail=" + fail);
        System.exit(fail == 0 ? 0 : 1);
    }
}
"""


def find_jdk() -> tuple[str, str]:
    for cand in [Path(r"C:\oalgocraft\_build\jdk25"), Path(os.environ.get("JAVA_HOME", ""))]:
        if (cand / "bin" / "javac.exe").is_file():
            return str(cand / "bin" / "javac.exe"), str(cand / "bin" / "java.exe")
    return "javac", "java"


def find_asm_cp() -> str:
    roots = [
        Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        Path(r"C:\oalgocraft\_build"),
    ]
    jars: dict[str, Path] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for name in ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-util-9."):
            if name in jars:
                continue
            for p in root.rglob(f"{name}*.jar"):
                if "sources" not in p.name and "javadoc" not in p.name:
                    jars[name] = p
                    break
    if "asm-9." not in jars or "asm-tree-9." not in jars:
        raise RuntimeError(f"OW2 ASM 9.x JARs not found (found: {list(jars.keys())})")
    return os.pathsep.join(str(p) for p in jars.values())


def compile_tools(tmp_dir: Path, asm_cp: str) -> str:
    javac, _ = find_jdk()
    p1 = tmp_dir / "PatchPhase1JarWalkers.java"
    p2 = tmp_dir / "VerifyTargetClasses.java"
    p1.write_text(JAVA_TOOL_SRC, encoding="utf-8")
    p2.write_text(VERIFY_CLASSES_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(p1), str(p2)], check=True)
    return f"{tmp_dir}{os.pathsep}{asm_cp}"


def run_tool(cp: str, target: str, mode: str, jar_path: str) -> subprocess.CompletedProcess[str]:
    _, java = find_jdk()
    return subprocess.run(
        [java, "-cp", cp, "PatchPhase1JarWalkers", target, mode, jar_path],
        capture_output=True,
        text=True,
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip_and_jij(path: Path) -> None:
    with zipfile.ZipFile(path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed on {path}: {bad}")
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"JiJ deflated in {path}: {info.filename}")


def self_test(cp: str, worldgen_jar: str, moogs_jar: str) -> int:
    _, java = find_jdk()
    with tempfile.TemporaryDirectory(prefix="oalgo_p1walkers_test_") as td:
        tdir = Path(td)
        for target, src_jar, verify_entries in [
            (
                "worldgen",
                worldgen_jar,
                [
                    "de/cristelknight/cristellib/platform/NeoForgePlatformHelper.class",
                    "de/cristelknight/cristellib/platform/OalgoNsCollector.class",
                ],
            ),
            (
                "moogs",
                moogs_jar,
                [
                    "com/finndog/moogs_structures/config/neoforge/PlatformConfigImpl.class",
                    "com/finndog/moogs_structures/config/neoforge/OalgoStructureSetCollector.class",
                ],
            ),
        ]:
            copy_a = tdir / f"{target}_a.jar"
            copy_b = tdir / f"{target}_b.jar"
            shutil.copy2(src_jar, copy_a)
            shutil.copy2(src_jar, copy_b)

            r_before = run_tool(cp, target, "check", str(copy_a))
            r_apply1 = run_tool(cp, target, "apply", str(copy_a))
            sha1 = sha256_file(copy_a)
            r_after = run_tool(cp, target, "check", str(copy_a))
            r_apply2 = run_tool(cp, target, "apply", str(copy_a))
            sha2 = sha256_file(copy_a)

            r_apply_b = run_tool(cp, target, "apply", str(copy_b))
            shab = sha256_file(copy_b)

            # Negative test on empty zip
            neg_jar = tdir / f"{target}_neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as zf:
                zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            r_neg = run_tool(cp, target, "check", str(neg_jar))

            check_zip_and_jij(copy_a)
            v = subprocess.run(
                [java, "-cp", cp, "VerifyTargetClasses", str(copy_a), *verify_entries],
                capture_output=True,
                text=True,
            )
            idem = sha1 == sha2
            det = sha1 == shab
            print(
                f"[{target}] BEFORE={r_before.returncode} APPLY1={r_apply1.returncode} "
                f"AFTER={r_after.returncode} APPLY2={r_apply2.returncode} "
                f"IDEM={idem} DET={det} NEG=rc{r_neg.returncode} "
                f"testzip=None JIJ_STORED=PASS {v.stdout.strip()}"
            )
            if (
                r_before.returncode != 1
                or r_apply1.returncode != 0
                or r_after.returncode != 0
                or r_apply2.returncode != 0
                or r_apply_b.returncode != 0
                or not idem
                or not det
                or r_neg.returncode != 2
                or v.returncode != 0
            ):
                print(r_apply1.stderr, v.stderr, file=sys.stderr)
                return 1
    print("SELF_TEST PASS!")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Phase 1 CristelLib + MoogsStructures JAR walkers")
    ap.add_argument("--target", choices=("all", "worldgen", "moogs"), default="all")
    ap.add_argument("--worldgen-jar", default=WORLDGEN_DEFAULT)
    ap.add_argument("--moogs-jar", default=MOOGS_DEFAULT)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="oalgo_p1walkers_bin_") as td:
        cp = compile_tools(Path(td), asm_cp)
        if args.self_test:
            return self_test(cp, args.worldgen_jar, args.moogs_jar)

        mode = "check" if args.check else "apply"
        targets = []
        if args.target in ("all", "worldgen"):
            targets.append(("worldgen", args.worldgen_jar))
        if args.target in ("all", "moogs"):
            targets.append(("moogs", args.moogs_jar))

        rc = 0
        for tname, jpath in targets:
            res = run_tool(cp, tname, mode, jpath)
            if res.stdout.strip():
                print(res.stdout.strip())
            if res.stderr.strip():
                print(res.stderr.strip(), file=sys.stderr)
            if res.returncode != 0:
                rc = res.returncode
            elif mode == "apply":
                check_zip_and_jij(Path(jpath))
                print(f"{tname.upper()}_SHA256={sha256_file(Path(jpath))}")
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
