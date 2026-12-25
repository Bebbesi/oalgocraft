#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 25 JARs.

Applies three minimal runtime fixes:
  1. `Aquaculture-26.4-2.10.2.jar`:
     - `com/teammetallurgy/aquaculture/loot/BiomeTagPredicate`:
       Replaces unsynchronized, never-cleared `CACHE.get`/`CACHE.put` in `matches(...)`
       with synchronized `oalgo$getOrCompute(ServerLevel, CheckType)` that tracks a
       `WeakReference<RegistryAccess>` owner and clears `CACHE` whenever the active
       world/registry changes (prevents stale cross-world biome sets and retained
       `RegistryAccess` / `Holder<Biome>` leaks in singleplayer).
     - `com/teammetallurgy/aquaculture/loot/BiomeTagPredicate$CheckType`:
       Switches `BY_NAME.put` to `putIfAbsent` in `<init>` and verifies
       `(include, exclude, and)` equality in `getOrCreate(...)` so `Objects.hash`
       collisions cannot return the wrong `CheckType`.
  2. `FarmersDelight-Suite-26.4.jar`:
     - `cn/mcmod_mmf/mmlib/client/model/bedrock/BedrockPart.<init>`:
       Replaces `org/apache/commons/compress/utils/Lists.newArrayList()` (absent from
       the MC 26.4 runtime classpath -> `NoClassDefFoundError`) with `new ArrayList<>()`.
  3. `Nourished-Suite-26.4.jar`:
     - `dev/marie/framework/config/LockRegistry.load`:
       Adds `oalgo$resolveLocksPath(Path)` preferring `gameplay/locks.json` when it
       already exists as a regular file, stopping `marieslib` from recreating legacy
       root `config/nourished/locks.json` on every boot alongside
       `config/nourished/gameplay/locks.json` (which triggered the `[ConfigLayout]`
       duplicate warning).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

JAR_TARGETS = {
    "aquaculture": (
        "Aquaculture-26.4-2.10.2.jar",
        (
            "com/teammetallurgy/aquaculture/loot/BiomeTagPredicate.class",
            "com/teammetallurgy/aquaculture/loot/BiomeTagPredicate$CheckType.class",
        ),
    ),
    "farmersdelight": (
        "FarmersDelight-Suite-26.4.jar",
        ("cn/mcmod_mmf/mmlib/client/model/bedrock/BedrockPart.class",),
    ),
    "nourished": (
        "Nourished-Suite-26.4.jar",
        ("dev/marie/framework/config/LockRegistry.class",),
    ),
}

DEFAULT_JARS = {
    "aquaculture": Path(r"C:\oalgocraft\_build\missing-mods-staged\Aquaculture-26.4-2.10.2.jar"),
    "farmersdelight": Path(r"C:\oalgocraft\_build\merged-suites-v5\FarmersDelight-Suite-26.4.jar"),
    "nourished": Path(r"C:\oalgocraft\_build\merged-suites-v5\Nourished-Suite-26.4.jar"),
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice25 {
    static final String BTP = "com/teammetallurgy/aquaculture/loot/BiomeTagPredicate";
    static final String CHECK_TYPE = "com/teammetallurgy/aquaculture/loot/BiomeTagPredicate$CheckType";
    static final String BEDROCK_PART = "cn/mcmod_mmf/mmlib/client/model/bedrock/BedrockPart";
    static final String LOCK_REGISTRY = "dev/marie/framework/config/LockRegistry";

    static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
        }
        return null;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), ClassReader.EXPAND_FRAMES);
        ClassNode verifyNode = new ClassNode();
        cr.accept(verifyNode, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(verifyNode.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + verifyNode.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static int patchBiomeTagPredicate(Path inPath, Path outPath, boolean checkOnly) throws IOException {
        ClassNode cn = readClass(inPath);
        boolean hasOwnerField = findField(cn, "oalgo$cacheOwner") != null;
        boolean hasHelper = findMethod(cn, "oalgo$getOrCompute",
            "(Lnet/minecraft/server/level/ServerLevel;L" + CHECK_TYPE + ";)Ljava/util/Set;") != null;
        if (hasOwnerField && hasHelper) return 0;

        MethodNode matches = findMethod(cn, "matches", "(Lnet/minecraft/server/level/ServerLevel;DDD)Z");
        if (matches == null) throw new IllegalStateException("Missing BiomeTagPredicate.matches");

        // Locate: GETSTATIC CACHE; ALOAD 13; INVOKEVIRTUAL HashMap.get; CHECKCAST Set; ASTORE 14;
        //         ALOAD 14; IFNONNULL L; ALOAD 1; ALOAD 13; INVOKESTATIC getValidBiomes; ASTORE 14;
        //         GETSTATIC CACHE; ALOAD 13; ALOAD 14; INVOKEVIRTUAL HashMap.put; POP; L:
        // Match skipping LabelNode / LineNumberNode / FrameNode
        AbstractInsnNode[] allInsns = matches.instructions.toArray();
        java.util.List<AbstractInsnNode> real = new java.util.ArrayList<>();
        for (AbstractInsnNode n : allInsns) {
            if (!(n instanceof LabelNode) && !(n instanceof LineNumberNode) && !(n instanceof FrameNode)) {
                real.add(n);
            }
        }
        AbstractInsnNode firstInsn = null, lastInsn = null;
        LabelNode afterLabel = null;
        int ctSlot = -1, setSlot = -1;
        for (int i = 0; i + 15 < real.size(); i++) {
            if (real.get(i) instanceof FieldInsnNode f1
                && f1.getOpcode() == Opcodes.GETSTATIC
                && f1.owner.equals(BTP) && f1.name.equals("CACHE")
                && real.get(i + 1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD
                && real.get(i + 2) instanceof MethodInsnNode m1 && m1.owner.equals("java/util/HashMap") && m1.name.equals("get")
                && real.get(i + 3) instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.CHECKCAST && t1.desc.equals("java/util/Set")
                && real.get(i + 4) instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ASTORE
                && real.get(i + 5) instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == v2.var
                && real.get(i + 6) instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNONNULL
                && real.get(i + 15).getOpcode() == Opcodes.POP) {
                firstInsn = real.get(i);
                lastInsn = real.get(i + 15);
                afterLabel = j1.label;
                ctSlot = v1.var;
                setSlot = v2.var;
                break;
            }
        }
        if (firstInsn == null || lastInsn == null || afterLabel == null) {
            throw new IllegalStateException("Could not find CACHE get/put sequence in BiomeTagPredicate.matches");
        }

        if (checkOnly) return 1;

        if (!hasOwnerField) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cacheOwner",
                "Ljava/lang/ref/WeakReference;",
                "Ljava/lang/ref/WeakReference<Lnet/minecraft/core/RegistryAccess;>;",
                null));
        }

        if (!hasHelper) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "oalgo$getOrCompute",
                "(Lnet/minecraft/server/level/ServerLevel;L" + CHECK_TYPE + ";)Ljava/util/Set;",
                "(Lnet/minecraft/server/level/ServerLevel;L" + CHECK_TYPE + ";)Ljava/util/Set<Lnet/minecraft/core/Holder<Lnet/minecraft/world/level/biome/Biome;>;>;",
                null);
            Label lReset = new Label();
            Label lCheckMap = new Label();
            Label lReturn = new Label();
            // local 0: ServerLevel level
            // local 1: CheckType checkType
            // local 2: RegistryAccess access
            // local 3: WeakReference ref
            // local 4: Set result
            h.visitCode();
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false);
            h.visitVarInsn(Opcodes.ASTORE, 2);

            h.visitFieldInsn(Opcodes.GETSTATIC, BTP, "oalgo$cacheOwner", "Ljava/lang/ref/WeakReference;");
            h.visitVarInsn(Opcodes.ASTORE, 3);
            h.visitVarInsn(Opcodes.ALOAD, 3);
            h.visitJumpInsn(Opcodes.IFNULL, lReset);
            h.visitVarInsn(Opcodes.ALOAD, 3);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitJumpInsn(Opcodes.IF_ACMPEQ, lCheckMap);

            h.visitLabel(lReset);
            h.visitFrame(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/server/level/ServerLevel", CHECK_TYPE,
                "net/minecraft/core/RegistryAccess", "java/lang/ref/WeakReference"
            }, 0, new Object[]{});
            h.visitFieldInsn(Opcodes.GETSTATIC, BTP, "CACHE", "Ljava/util/HashMap;");
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false);
            h.visitTypeInsn(Opcodes.NEW, "java/lang/ref/WeakReference");
            h.visitInsn(Opcodes.DUP);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false);
            h.visitFieldInsn(Opcodes.PUTSTATIC, BTP, "oalgo$cacheOwner", "Ljava/lang/ref/WeakReference;");

            h.visitLabel(lCheckMap);
            h.visitFrame(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/server/level/ServerLevel", CHECK_TYPE,
                "net/minecraft/core/RegistryAccess", "java/lang/ref/WeakReference"
            }, 0, new Object[]{});
            h.visitFieldInsn(Opcodes.GETSTATIC, BTP, "CACHE", "Ljava/util/HashMap;");
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            h.visitTypeInsn(Opcodes.CHECKCAST, "java/util/Set");
            h.visitVarInsn(Opcodes.ASTORE, 4);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitJumpInsn(Opcodes.IFNONNULL, lReturn);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKESTATIC, BTP, "getValidBiomes", "(Lnet/minecraft/server/level/ServerLevel;L" + CHECK_TYPE + ";)Ljava/util/Set;", false);
            h.visitVarInsn(Opcodes.ASTORE, 4);
            h.visitFieldInsn(Opcodes.GETSTATIC, BTP, "CACHE", "Ljava/util/HashMap;");
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
            h.visitInsn(Opcodes.POP);

            h.visitLabel(lReturn);
            h.visitFrame(Opcodes.F_NEW, 5, new Object[]{
                "net/minecraft/server/level/ServerLevel", CHECK_TYPE,
                "net/minecraft/core/RegistryAccess", "java/lang/ref/WeakReference", "java/util/Set"
            }, 0, new Object[]{});
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitInsn(Opcodes.ARETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }

        // Replace insns from firstInsn through lastInsn with call to oalgo$getOrCompute
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ALOAD, ctSlot));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BTP, "oalgo$getOrCompute",
            "(Lnet/minecraft/server/level/ServerLevel;L" + CHECK_TYPE + ";)Ljava/util/Set;", false));
        repl.add(new VarInsnNode(Opcodes.ASTORE, setSlot));
        matches.instructions.insertBefore(firstInsn, repl);
        AbstractInsnNode cur = firstInsn;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            boolean done = (cur == lastInsn);
            if (!(cur instanceof FrameNode)) {
                matches.instructions.remove(cur);
            }
            if (done) break;
            cur = next;
        }
        // Remove the now-redundant FrameNode immediately following afterLabel
        AbstractInsnNode nxt = afterLabel.getNext();
        if (nxt instanceof FrameNode) {
            matches.instructions.remove(nxt);
        }

        Files.write(outPath, writeAndVerify(cn));
        return 1;
    }

    static int patchCheckType(Path inPath, Path outPath, boolean checkOnly) throws IOException {
        ClassNode cn = readClass(inPath);
        MethodNode init = findMethod(cn, "<init>", "(Ljava/util/List;Ljava/util/List;Z)V");
        MethodNode goc = findMethod(cn, "getOrCreate", "(Ljava/util/List;Ljava/util/List;Z)L" + CHECK_TYPE + ";");
        if (init == null || goc == null) throw new IllegalStateException("Missing CheckType methods");

        boolean initPatched = false;
        MethodInsnNode initPut = null;
        for (AbstractInsnNode ins : init.instructions.toArray()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map")) {
                if (mi.name.equals("putIfAbsent")) initPatched = true;
                else if (mi.name.equals("put")) initPut = mi;
            }
        }
        boolean gocPatched = false;
        for (AbstractInsnNode ins : goc.instructions.toArray()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("equals")) {
                gocPatched = true;
            }
        }
        if (initPatched && gocPatched) return 0;
        if (checkOnly) return 1;

        if (!initPatched) {
            if (initPut == null) throw new IllegalStateException("Missing BY_NAME.put in CheckType.<init>");
            initPut.name = "putIfAbsent";
        }
        if (!gocPatched) {
            // Rebuild getOrCreate cleanly with equality check on hash hit
            InsnList nl = new InsnList();
            LabelNode lCreate = new LabelNode();
            LabelNode lRet = new LabelNode();
            nl.add(new FieldInsnNode(Opcodes.GETSTATIC, CHECK_TYPE, "BY_NAME", "Ljava/util/Map;"));
            nl.add(new InsnNode(Opcodes.ICONST_3));
            nl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            nl.add(new InsnNode(Opcodes.DUP));
            nl.add(new InsnNode(Opcodes.ICONST_0));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            nl.add(new InsnNode(Opcodes.AASTORE));
            nl.add(new InsnNode(Opcodes.DUP));
            nl.add(new InsnNode(Opcodes.ICONST_1));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            nl.add(new InsnNode(Opcodes.AASTORE));
            nl.add(new InsnNode(Opcodes.DUP));
            nl.add(new InsnNode(Opcodes.ICONST_2));
            nl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            nl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            nl.add(new InsnNode(Opcodes.AASTORE));
            nl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "hash", "([Ljava/lang/Object;)I", false));
            nl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            nl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            nl.add(new TypeInsnNode(Opcodes.CHECKCAST, CHECK_TYPE));
            nl.add(new VarInsnNode(Opcodes.ASTORE, 3));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            nl.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            nl.add(new FieldInsnNode(Opcodes.GETFIELD, CHECK_TYPE, "and", "Z"));
            nl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            nl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCreate));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            nl.add(new FieldInsnNode(Opcodes.GETFIELD, CHECK_TYPE, "include", "Ljava/util/List;"));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            nl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            nl.add(new JumpInsnNode(Opcodes.IFEQ, lCreate));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            nl.add(new FieldInsnNode(Opcodes.GETFIELD, CHECK_TYPE, "exclude", "Ljava/util/List;"));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            nl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            nl.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            nl.add(lCreate);
            nl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/List", Opcodes.INTEGER, CHECK_TYPE}, 0, new Object[]{}));
            nl.add(new TypeInsnNode(Opcodes.NEW, CHECK_TYPE));
            nl.add(new InsnNode(Opcodes.DUP));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            nl.add(new VarInsnNode(Opcodes.ILOAD, 2));
            nl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHECK_TYPE, "<init>", "(Ljava/util/List;Ljava/util/List;Z)V", false));
            nl.add(new VarInsnNode(Opcodes.ASTORE, 3));
            nl.add(lRet);
            nl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/List", Opcodes.INTEGER, CHECK_TYPE}, 0, new Object[]{}));
            nl.add(new VarInsnNode(Opcodes.ALOAD, 3));
            nl.add(new InsnNode(Opcodes.ARETURN));
            goc.instructions.clear();
            goc.tryCatchBlocks.clear();
            goc.localVariables = null;
            goc.instructions.add(nl);
        }

        Files.write(outPath, writeAndVerify(cn));
        return 1;
    }

    static int patchBedrockPart(Path inPath, Path outPath, boolean checkOnly) throws IOException {
        ClassNode cn = readClass(inPath);
        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init == null) throw new IllegalStateException("Missing BedrockPart.<init>()V");
        MethodInsnNode target = null;
        for (AbstractInsnNode ins : init.instructions.toArray()) {
            if (ins instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals("org/apache/commons/compress/utils/Lists")
                && mi.name.equals("newArrayList")
                && mi.desc.equals("()Ljava/util/ArrayList;")) {
                target = mi;
                break;
            }
        }
        if (target == null) return 0;
        if (checkOnly) return 1;
        InsnList repl = new InsnList();
        repl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        repl.add(new InsnNode(Opcodes.DUP));
        repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        init.instructions.insertBefore(target, repl);
        init.instructions.remove(target);
        Files.write(outPath, writeAndVerify(cn));
        return 1;
    }

    static int patchLockRegistry(Path inPath, Path outPath, boolean checkOnly) throws IOException {
        ClassNode cn = readClass(inPath);
        boolean hasHelper = findMethod(cn, "oalgo$resolveLocksPath", "(Ljava/nio/file/Path;)Ljava/nio/file/Path;") != null;
        MethodNode load = findMethod(cn, "load", "()V");
        if (load == null) throw new IllegalStateException("Missing LockRegistry.load()V");
        if (hasHelper) return 0;

        java.util.List<AbstractInsnNode> real = new java.util.ArrayList<>();
        for (AbstractInsnNode n : load.instructions.toArray()) {
            if (!(n instanceof LabelNode) && !(n instanceof LineNumberNode) && !(n instanceof FrameNode)) {
                real.add(n);
            }
        }
        int idx = -1;
        for (int i = 0; i + 2 < real.size(); i++) {
            if (real.get(i) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                && real.get(i + 1) instanceof LdcInsnNode ldc && "locks.json".equals(ldc.cst)
                && real.get(i + 2) instanceof MethodInsnNode mi
                && mi.owner.equals("java/nio/file/Path") && mi.name.equals("resolve")
                && mi.desc.equals("(Ljava/lang/String;)Ljava/nio/file/Path;")) {
                idx = i;
                break;
            }
        }
        if (idx < 0) throw new IllegalStateException("Could not find Path.resolve(\"locks.json\") in LockRegistry.load()");
        if (checkOnly) return 1;

        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$resolveLocksPath",
            "(Ljava/nio/file/Path;)Ljava/nio/file/Path;",
            null,
            null);
        Label lFallback = new Label();
        h.visitCode();
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitLdcInsn("gameplay");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true);
        h.visitLdcInsn("locks.json");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true);
        h.visitVarInsn(Opcodes.ASTORE, 1);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitTypeInsn(Opcodes.ANEWARRAY, "java/nio/file/LinkOption");
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "java/nio/file/Files", "isRegularFile", "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false);
        h.visitJumpInsn(Opcodes.IFEQ, lFallback);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitInsn(Opcodes.ARETURN);
        h.visitLabel(lFallback);
        h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"java/nio/file/Path", "java/nio/file/Path"}, 0, new Object[]{});
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitLdcInsn("locks.json");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true);
        h.visitInsn(Opcodes.ARETURN);
        h.visitMaxs(0, 0);
        h.visitEnd();
        cn.methods.add(h);

        load.instructions.insertBefore(real.get(idx + 1),
            new MethodInsnNode(Opcodes.INVOKESTATIC, LOCK_REGISTRY, "oalgo$resolveLocksPath", "(Ljava/nio/file/Path;)Ljava/nio/file/Path;", false));
        load.instructions.remove(real.get(idx + 1));
        load.instructions.remove(real.get(idx + 2));

        Files.write(outPath, writeAndVerify(cn));
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        boolean checkOnly = "check".equals(mode);
        int changed = switch (kind) {
            case "btp" -> patchBiomeTagPredicate(inPath, outPath, checkOnly);
            case "checktype" -> patchCheckType(inPath, outPath, checkOnly);
            case "bedrockpart" -> patchBedrockPart(inPath, outPath, checkOnly);
            case "lockregistry" -> patchLockRegistry(inPath, outPath, checkOnly);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
        System.out.println("RESULT=" + changed);
    }
}
"""

KIND_MAP = {
    "com/teammetallurgy/aquaculture/loot/BiomeTagPredicate.class": "btp",
    "com/teammetallurgy/aquaculture/loot/BiomeTagPredicate$CheckType.class": "checktype",
    "cn/mcmod_mmf/mmlib/client/model/bedrock/BedrockPart.class": "bedrockpart",
    "dev/marie/framework/config/LockRegistry.class": "lockregistry",
}


def compile_patcher(tmp: Path) -> tuple[str, str]:
    asm_jars = find_asm_jars()
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp / "PatchSlice25.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    proc = subprocess.run([javac, "--release", "21", "-cp", cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{tmp}{os.pathsep}{cp}"


def process_jar(key: str, jar_path: Path, java: str, cp: str, tmp: Path, check_only: bool) -> int:
    jar_name, entries = JAR_TARGETS[key]
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing JAR: {jar_path}")
    verify_zip_integrity(jar_path)
    replacements: dict[str, bytes] = {}
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in entries:
            if entry not in zf.namelist():
                raise RuntimeError(f"{jar_name}: missing expected entry {entry}")
            in_file = tmp / f"{key}_{Path(entry).name}.in"
            out_file = tmp / f"{key}_{Path(entry).name}.out"
            in_file.write_bytes(zf.read(entry))
            if out_file.exists():
                out_file.unlink()
            mode = "check" if check_only else "apply"
            proc = subprocess.run(
                [java, "-cp", cp, "PatchSlice25", mode, KIND_MAP[entry], str(in_file), str(out_file)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"PatchSlice25 failed on {jar_name}!{entry}:\n{proc.stdout}\n{proc.stderr}")
            res_line = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT=")]
            changed = int(res_line[-1].split("=", 1)[1]) if res_line else 0
            pending += changed
            if not check_only and changed > 0:
                replacements[entry] = out_file.read_bytes()
    if check_only:
        state = "PATCHED" if pending == 0 else f"UNPATCHED (pending={pending})"
        print(f"CHECK {jar_name}: {state}")
        return pending
    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"APPLY {jar_name}: patched={len(replacements)} sha256={sha256_file(jar_path)}")
    else:
        print(f"APPLY {jar_name}: already patched sha256={sha256_file(jar_path)}")
    return pending


def resolve_targets(raw_paths: list[str]) -> list[tuple[str, Path]]:
    if not raw_paths:
        return [(k, DEFAULT_JARS[k]) for k in ("aquaculture", "farmersdelight", "nourished")]
    out: list[tuple[str, Path]] = []
    for rp in raw_paths:
        p = Path(rp)
        if p.is_dir():
            for k, (jname, _) in JAR_TARGETS.items():
                cand = p / jname
                if cand.is_file():
                    out.append((k, cand))
        else:
            matched = None
            for k, (jname, _) in JAR_TARGETS.items():
                if p.name == jname:
                    matched = k
                    break
            if matched is None:
                raise ValueError(f"Unrecognized JAR path: {p}")
            out.append((matched, p))
    if not out:
        raise FileNotFoundError(f"No Slice 25 target JARs found in {raw_paths}")
    return out


def run_self_test(targets: list[tuple[str, Path]], java: str, cp: str, tmp: Path) -> int:
    work = tmp / "selftest"
    work.mkdir(exist_ok=True)
    all_ok = True
    for key, src in targets:
        jname = JAR_TARGETS[key][0]
        c1 = work / f"a_{jname}"
        c2 = work / f"b_{jname}"
        shutil.copy2(src, c1)
        shutil.copy2(src, c2)

        r0 = process_jar(key, c1, java, cp, tmp, check_only=True)
        neg_ok = r0 > 0
        process_jar(key, c1, java, cp, tmp, check_only=False)
        sha1 = sha256_file(c1)
        chk = process_jar(key, c1, java, cp, tmp, check_only=True)
        r2 = process_jar(key, c1, java, cp, tmp, check_only=False)
        sha1_idem = sha256_file(c1)
        idem = (chk == 0 and r2 == 0 and sha1 == sha1_idem)

        process_jar(key, c2, java, cp, tmp, check_only=False)
        sha2 = sha256_file(c2)
        det = (sha1 == sha2)
        verify_zip_integrity(c1)
        print(f"SELFTEST {jname}: IDEM={idem} DET={det} NEG={neg_ok} sha256={sha1}")
        if not (idem and det and neg_ok):
            all_ok = False
    return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="*")
    args = ap.parse_args()

    targets = resolve_targets(args.paths)
    with tempfile.TemporaryDirectory(prefix="slice25_") as td:
        tmp = Path(td)
        java, cp = compile_patcher(tmp)
        if args.self_test:
            return run_self_test(targets, java, cp, tmp)
        pending_total = 0
        for key, p in targets:
            pending_total += process_jar(key, p, java, cp, tmp, check_only=args.check)
        if args.check:
            return 0 if pending_total == 0 else 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
