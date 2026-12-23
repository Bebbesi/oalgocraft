#!/usr/bin/env python3
"""
Deterministic OW2 ASM 9.x patcher for JFR-targeted Cold Boot Wave 2 (MC 26.4):

1. --target cristellib (Worldgen-Suite-26.4.jar):
   Targets Phase 1 #2 JFR hotspot (+11.71s on modloading-worker-*):
   - Adds OalgoPathCollector (JarResourceVisitor) + SoftReference-backed per-(JarContents, rootPath)
     entry cache in NeoForgePlatformHelper.walk() so merged suite JARs (10-20 mods each) are
     scanned ONCE instead of 15-20x via JarFileContents.visitContent().
   - Replaces PathFinder.getSubPathsInMod()'s Path-based ".json" Predicate with null, allowing
     NeoForgePlatformHelper.walk() to test relPath.endsWith(".json") directly on String without
     calling Path.of(relPath) (eliminates 149 JFR samples in WindowsPathParser).

2. --target fancymenu (FancyMenu-Suite-26.4.jar):
   Targets Phase 2 #2 JFR hotspot (135 incl. samples / 11.7% of Phase 2):
   - Defers ClientResourceIndexBuilder.build() out of ClientResourceIndex.prepareForManager()
     so FancyMenu does not walk all 130+ resource pack ZIPs eagerly on boot for the layout-editor
     resource picker. Invalidates currentEntry on ReloadAction.FINISHED so getForManager() builds
     and caches the full index lazily on first picker open.

Usage:
    python patch_swarm_v23_boot_jfr_wave2_26_4.py --target cristellib|fancymenu --check <jar>
    python patch_swarm_v23_boot_jfr_wave2_26_4.py --target cristellib|fancymenu --apply <jar>
"""

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile

CRISTEL_HELPER = "de/cristelknight/cristellib/platform/NeoForgePlatformHelper.class"
CRISTEL_PATHFINDER = "de/cristelknight/cristellib/data/PathFinder.class"
CRISTEL_COLLECTOR = "de/cristelknight/cristellib/platform/OalgoPathCollector.class"
FANCYMENU_INDEX = "de/keksuccino/fancymenu/util/resource/ClientResourceIndex.class"

JAVA_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import java.nio.file.*;

public class PatchBootJfrWave2 {
    static final String CRISTEL_OWNER = "de/cristelknight/cristellib/platform/NeoForgePlatformHelper";
    static final String COLLECTOR_OWNER = "de/cristelknight/cristellib/platform/OalgoPathCollector";
    static final String FM_OWNER = "de/keksuccino/fancymenu/util/resource/ClientResourceIndex";

    static boolean hasMarker(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, "()Z", null, null);
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 1;
        m.maxLocals = 0;
        cn.methods.add(m);
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing " + name + desc + " in " + cn.name);
    }

    static void verifyClass(ClassNode cn) throws Exception {
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(cn.name, mn);
        }
    }

    static byte[] buildCollectorClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = COLLECTOR_OWNER;
        cn.superName = "java/lang/Object";
        cn.interfaces.add("net/neoforged/fml/jarcontents/JarResourceVisitor");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "out", "Ljava/util/List;", null, null));

        MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(Ljava/util/List;)V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, COLLECTOR_OWNER, "out", "Ljava/util/List;"));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        ctor.maxStack = 2;
        ctor.maxLocals = 2;
        cn.methods.add(ctor);

        MethodNode visit = new MethodNode(
                Opcodes.ACC_PUBLIC,
                "visit",
                "(Ljava/lang/String;Lnet/neoforged/fml/jarcontents/JarResource;)V",
                null,
                null);
        visit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        visit.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLLECTOR_OWNER, "out", "Ljava/util/List;"));
        visit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        visit.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        visit.instructions.add(new InsnNode(Opcodes.POP));
        visit.instructions.add(new InsnNode(Opcodes.RETURN));
        visit.maxStack = 2;
        visit.maxLocals = 3;
        cn.methods.add(visit);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, 0);
        verifyClass(vcn);
        return out;
    }

    static void patchCristelHelper(ClassNode cn) {
        // Add static volatile SoftReference field for cached jar entries
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "oalgo$walkCacheRef",
                "Ljava/lang/ref/SoftReference;",
                null,
                null));

        // Add helper: private static ConcurrentHashMap oalgo$cacheMap()
        MethodNode getCache = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cacheMap",
                "()Ljava/util/concurrent/ConcurrentHashMap;",
                null,
                null);
        InsnList gl = getCache.instructions;
        LabelNode lCreate = new LabelNode();
        gl.add(new FieldInsnNode(Opcodes.GETSTATIC, CRISTEL_OWNER, "oalgo$walkCacheRef", "Ljava/lang/ref/SoftReference;"));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/SoftReference", "get", "()Ljava/lang/Object;", false));
        gl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gl.add(new InsnNode(Opcodes.ARETURN));

        gl.add(lCreate);
        gl.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/ref/SoftReference"}, 0, new Object[]{}));
        gl.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        gl.add(new InsnNode(Opcodes.DUP));
        gl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        gl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/SoftReference"));
        gl.add(new InsnNode(Opcodes.DUP));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/SoftReference", "<init>", "(Ljava/lang/Object;)V", false));
        gl.add(new FieldInsnNode(Opcodes.PUTSTATIC, CRISTEL_OWNER, "oalgo$walkCacheRef", "Ljava/lang/ref/SoftReference;"));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gl.add(new InsnNode(Opcodes.ARETURN));
        getCache.maxStack = 3;
        getCache.maxLocals = 2;
        cn.methods.add(getCache);

        // Replace walk(JarContents, String, Predicate, Consumer)
        MethodNode walk = requireMethod(
                cn,
                "walk",
                "(Lnet/neoforged/fml/jarcontents/JarContents;Ljava/lang/String;Ljava/util/function/Predicate;Ljava/util/function/Consumer;)V");
        walk.instructions.clear();
        walk.tryCatchBlocks.clear();
        walk.localVariables = null;

        InsnList il = walk.instructions;
        LabelNode lHavePerJar = new LabelNode();
        LabelNode lHaveEntries = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lUsePred = new LabelNode();
        LabelNode lAccept = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lReturn = new LabelNode();

        // ConcurrentHashMap rootCache = oalgo$cacheMap(); (local 4)
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRISTEL_OWNER, "oalgo$cacheMap", "()Ljava/util/concurrent/ConcurrentHashMap;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // ConcurrentHashMap perJar = (ConcurrentHashMap) rootCache.get(contents); (local 5)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHavePerJar));

        // perJar = new ConcurrentHashMap(4); raced = rootCache.putIfAbsent(contents, perJar); if (raced != null) perJar = raced;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHavePerJar));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(lHavePerJar);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap"
        }, 0, new Object[]{}));

        // List entries = (List) perJar.get(rootPath); (local 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveEntries));

        // ArrayList collected = new ArrayList(); contents.visitContent(rootPath, new OalgoPathCollector(collected));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, COLLECTOR_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COLLECTOR_OWNER, "<init>", "(Ljava/util/List;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/fml/jarcontents/JarContents", "visitContent", "(Ljava/lang/String;Lnet/neoforged/fml/jarcontents/JarResourceVisitor;)V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHaveEntries);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/List"
        }, 0, new Object[]{}));

        // int i = 0 (local 7); int n = entries.size() (local 8);
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReturn));

        // String relPath = (String) entries.get(i); (local 9)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // if (fileFilter != null) goto lUsePred;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lUsePred));

        // Fast String ".json" check (zero Path.of / WindowsPathParser!)
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new LdcInsnNode(".json"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAccept));

        il.add(lUsePred);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "java/lang/String"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Path", "of", "(Ljava/lang/String;[Ljava/lang/String;)Ljava/nio/file/Path;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));

        il.add(lAccept);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "java/lang/String"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lReturn);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                "net/neoforged/fml/jarcontents/JarContents",
                "java/lang/String",
                "java/util/function/Predicate",
                "java/util/function/Consumer",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/concurrent/ConcurrentHashMap",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        walk.maxStack = 6;
        walk.maxLocals = 10;

        addMarker(cn, "oalgo$cristelWalkCache");
    }

    static void patchCristelPathFinder(ClassNode cn) {
        MethodNode m = requireMethod(
                cn,
                "getSubPathsInMod",
                "(Ljava/lang/String;Ljava/util/Set;)Lde/cristelknight/cristellib/data/PathFinder$PathFinderData;");
        // Replace the InvokeDynamic Predicate passed to findInModFiles with ACONST_NULL (fast String .json check in walk())
        int replaced = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof InvokeDynamicInsnNode indy
                    && "test".equals(indy.name)
                    && "()Ljava/util/function/Predicate;".equals(indy.desc)) {
                // Only replace the one immediately after LDC "data"
                AbstractInsnNode prev = insn.getPrevious();
                if (prev instanceof LdcInsnNode ldc && "data".equals(ldc.cst)) {
                    m.instructions.set(insn, new InsnNode(Opcodes.ACONST_NULL));
                    replaced++;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 Predicate InvokeDynamic after LDC \"data\" in PathFinder.getSubPathsInMod, got " + replaced);
        }
        addMarker(cn, "oalgo$cristelFastJsonFilter");
    }

    static void patchFancyMenu(ClassNode cn) {
        // 1. prepareForManager(ResourceManager) -> return new PreparedIndex(Set.of()) without walking all 130+ resource pack ZIPs
        MethodNode prep = requireMethod(
                cn,
                "prepareForManager",
                "(Lnet/minecraft/server/packs/resources/ResourceManager;)Lde/keksuccino/fancymenu/util/resource/ClientResourceIndex$PreparedIndex;");
        prep.instructions.clear();
        prep.tryCatchBlocks.clear();
        prep.localVariables = null;
        InsnList pl = prep.instructions;
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new LdcInsnNode("resourceManager"));
        pl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        pl.add(new InsnNode(Opcodes.POP));
        pl.add(new TypeInsnNode(Opcodes.NEW, FM_OWNER + "$PreparedIndex"));
        pl.add(new InsnNode(Opcodes.DUP));
        pl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        pl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FM_OWNER + "$PreparedIndex", "<init>", "(Ljava/util/Set;)V", false));
        pl.add(new InsnNode(Opcodes.ARETURN));
        prep.maxStack = 3;
        prep.maxLocals = 2;

        // 2. onReload(ReloadAction) -> clear pendingIndex on STARTING; clear currentEntry & pendingIndex on FINISHED so getForManager builds lazily on demand
        MethodNode rel = requireMethod(
                cn,
                "onReload",
                "(Lde/keksuccino/fancymenu/util/MinecraftResourceReloadObserver$ReloadAction;)V");
        rel.instructions.clear();
        rel.tryCatchBlocks.clear();
        rel.localVariables = null;
        InsnList rl = rel.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lFinished = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        rel.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new LdcInsnNode("action"));
        rl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        rl.add(new InsnNode(Opcodes.POP));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new FieldInsnNode(Opcodes.GETFIELD, FM_OWNER, "cacheLock", "Ljava/lang/Object;"));
        rl.add(new InsnNode(Opcodes.DUP));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        rl.add(new InsnNode(Opcodes.MONITORENTER));

        rl.add(lTryStart);
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new InsnNode(Opcodes.ACONST_NULL));
        rl.add(new FieldInsnNode(Opcodes.PUTFIELD, FM_OWNER, "pendingIndex", "L" + FM_OWNER + "$PreparedIndex;"));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/keksuccino/fancymenu/util/MinecraftResourceReloadObserver$ReloadAction", "STARTING", "Lde/keksuccino/fancymenu/util/MinecraftResourceReloadObserver$ReloadAction;"));
        rl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lFinished));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new InsnNode(Opcodes.ACONST_NULL));
        rl.add(new FieldInsnNode(Opcodes.PUTFIELD, FM_OWNER, "currentEntry", "L" + FM_OWNER + "$CacheEntry;"));

        rl.add(lFinished);
        rl.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{FM_OWNER, "de/keksuccino/fancymenu/util/MinecraftResourceReloadObserver$ReloadAction", "java/lang/Object"}, 0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new InsnNode(Opcodes.MONITOREXIT));
        rl.add(lTryEnd);
        rl.add(new InsnNode(Opcodes.RETURN));

        rl.add(lCatch);
        rl.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{FM_OWNER, "de/keksuccino/fancymenu/util/MinecraftResourceReloadObserver$ReloadAction", "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new InsnNode(Opcodes.MONITOREXIT));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rl.add(new InsnNode(Opcodes.ATHROW));
        rel.maxStack = 3;
        rel.maxLocals = 4;

        addMarker(cn, "oalgo$lazyClientResourceIndex");
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        String mode = args[1];

        if ("cristellib".equals(target)) {
            Path helperIn = Paths.get(args[2]);
            Path pfIn = Paths.get(args[3]);
            ClassNode hcn = new ClassNode();
            new ClassReader(Files.readAllBytes(helperIn)).accept(hcn, 0);
            ClassNode pcn = new ClassNode();
            new ClassReader(Files.readAllBytes(pfIn)).accept(pcn, 0);
            boolean patched = hasMarker(hcn, "oalgo$cristelWalkCache") && hasMarker(pcn, "oalgo$cristelFastJsonFilter");
            if ("--check".equals(mode)) {
                System.out.println("cristellib: " + (patched ? "PATCHED" : "UNPATCHED"));
                System.exit(patched ? 0 : 1);
            }
            Path helperOut = Paths.get(args[4]);
            Path pfOut = Paths.get(args[5]);
            Path colOut = Paths.get(args[6]);
            if (patched) {
                Files.write(helperOut, Files.readAllBytes(helperIn));
                Files.write(pfOut, Files.readAllBytes(pfIn));
                Files.write(colOut, buildCollectorClass());
                System.out.println("cristellib: ALREADY_PATCHED");
                return;
            }
            patchCristelHelper(hcn);
            patchCristelPathFinder(pcn);

            ClassWriter hcw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            hcn.accept(hcw);
            byte[] hb = hcw.toByteArray();
            ClassNode vh = new ClassNode();
            new ClassReader(hb).accept(vh, 0);
            verifyClass(vh);

            ClassWriter pcw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            pcn.accept(pcw);
            byte[] pb = pcw.toByteArray();
            ClassNode vp = new ClassNode();
            new ClassReader(pb).accept(vp, 0);
            verifyClass(vp);

            byte[] cb = buildCollectorClass();
            Files.write(helperOut, hb);
            Files.write(pfOut, pb);
            Files.write(colOut, cb);
            System.out.println("cristellib: PATCHED_OK (" + hb.length + "/" + pb.length + "/" + cb.length + " bytes)");
            return;
        }

        if ("fancymenu".equals(target)) {
            Path inPath = Paths.get(args[2]);
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inPath)).accept(cn, 0);
            boolean patched = hasMarker(cn, "oalgo$lazyClientResourceIndex");
            if ("--check".equals(mode)) {
                System.out.println("fancymenu: " + (patched ? "PATCHED" : "UNPATCHED"));
                System.exit(patched ? 0 : 1);
            }
            Path outPath = Paths.get(args[3]);
            if (patched) {
                Files.write(outPath, Files.readAllBytes(inPath));
                System.out.println("fancymenu: ALREADY_PATCHED");
                return;
            }
            patchFancyMenu(cn);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            ClassNode vcn = new ClassNode();
            new ClassReader(out).accept(vcn, 0);
            verifyClass(vcn);
            Files.write(outPath, out);
            System.out.println("fancymenu: PATCHED_OK (" + out.length + " bytes)");
            return;
        }

        throw new IllegalArgumentException("Unknown target: " + target);
    }
}
'''


def find_asm_classpath():
    roots = [
        r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\asm",
    ]
    jars = []
    for root in roots:
        if os.path.isdir(root):
            for dp, _, fns in os.walk(root):
                for fn in sorted(fns):
                    if fn.endswith(".jar"):
                        jars.append(os.path.join(dp, fn))
            if jars:
                break
    if not jars:
        raise RuntimeError("Could not locate OW2 ASM 9.x JARs")
    return os.pathsep.join(jars)


def rewrite_jar_deterministic(jar_path, replacements):
    tmp_jar = jar_path + ".tmp"
    with zipfile.ZipFile(jar_path, "r") as zin:
        existing = {info.filename: info for info in zin.infolist()}
        all_names = sorted(set(existing.keys()) | set(replacements.keys()))
        with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in all_names:
                data = replacements[name] if name in replacements else zin.read(name)
                zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
                if name in existing:
                    zi.external_attr = existing[name].external_attr
                zout.writestr(zi, data)
    os.replace(tmp_jar, jar_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True, choices=["cristellib", "fancymenu"])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("jar_path")
    args = ap.parse_args()

    if not os.path.isfile(args.jar_path):
        print(f"ERROR: JAR not found: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    required = [CRISTEL_HELPER, CRISTEL_PATHFINDER] if args.target == "cristellib" else [FANCYMENU_INDEX]
    try:
        with zipfile.ZipFile(args.jar_path, "r") as z:
            names = set(z.namelist())
            for req in required:
                if req not in names:
                    print(f"ERROR: Missing {req} in {args.jar_path}", file=sys.stderr)
                    sys.exit(2)
    except zipfile.BadZipFile:
        print(f"ERROR: Invalid ZIP/JAR: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "PatchBootJfrWave2.java")
        with open(src, "w", encoding="utf-8") as f:
            f.write(JAVA_SRC)
        subprocess.run(["javac", "-cp", asm_cp, "-d", tmp, src], check=True)
        cp = tmp + os.pathsep + asm_cp

        if args.target == "cristellib":
            h_in = os.path.join(tmp, "h_in.class")
            p_in = os.path.join(tmp, "p_in.class")
            with zipfile.ZipFile(args.jar_path, "r") as z:
                open(h_in, "wb").write(z.read(CRISTEL_HELPER))
                open(p_in, "wb").write(z.read(CRISTEL_PATHFINDER))
            if args.check:
                r = subprocess.run(["java", "-cp", cp, "PatchBootJfrWave2", "cristellib", "--check", h_in, p_in])
                sys.exit(r.returncode)
            h_out = os.path.join(tmp, "h_out.class")
            p_out = os.path.join(tmp, "p_out.class")
            c_out = os.path.join(tmp, "c_out.class")
            subprocess.run(["java", "-cp", cp, "PatchBootJfrWave2", "cristellib", "--apply", h_in, p_in, h_out, p_out, c_out], check=True)
            rewrite_jar_deterministic(args.jar_path, {
                CRISTEL_HELPER: open(h_out, "rb").read(),
                CRISTEL_PATHFINDER: open(p_out, "rb").read(),
                CRISTEL_COLLECTOR: open(c_out, "rb").read(),
            })
            print(f"OK: Patched cristellib in {args.jar_path}")
        else:
            in_f = os.path.join(tmp, "in.class")
            with zipfile.ZipFile(args.jar_path, "r") as z:
                open(in_f, "wb").write(z.read(FANCYMENU_INDEX))
            if args.check:
                r = subprocess.run(["java", "-cp", cp, "PatchBootJfrWave2", "fancymenu", "--check", in_f])
                sys.exit(r.returncode)
            out_f = os.path.join(tmp, "out.class")
            subprocess.run(["java", "-cp", cp, "PatchBootJfrWave2", "fancymenu", "--apply", in_f, out_f], check=True)
            rewrite_jar_deterministic(args.jar_path, {
                FANCYMENU_INDEX: open(out_f, "rb").read(),
            })
            print(f"OK: Patched fancymenu in {args.jar_path}")


if __name__ == "__main__":
    main()
