#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Balm NeoForgeBalmPlatform#visitModResources (#3136 /boost Wave B3).

Eliminates ~487.9 MB boot-time allocation storm from O(M * N) repeated `JarContents.visitContent`
walks across merged-suite JARs.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Emits `net/blay09/mods/balm/neoforge/platform/internal/OalgoBalmResourceIndex.class` which walks
  each `JarContents` at most once (storing ONLY `String relPath` — never flyweight `JarResource` —
  bucketed by top-2-segment prefix `data/<ns>` / `assets/<ns>` in a `WeakHashMap<JarContents, Map>`).
- On replay, resolves a fresh `JarResource` via `jarContents.get(relPath)` and passes
  `new NeoForgeModResource(relPath, res.retain())` to `ModResourceVisitor.visit(...)`.
- Redirects `NeoForgeBalmPlatform.visitModResources(String, String, ModResourceVisitor)` to
  `OalgoBalmResourceIndex.visit(jarContents, path, visitor)`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Balm-Suite-26.4.jar")
TARGET_CLASS = "net/blay09/mods/balm/neoforge/platform/internal/NeoForgeBalmPlatform.class"
HELPER_CLASS = "net/blay09/mods/balm/neoforge/platform/internal/OalgoBalmResourceIndex.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchBalmVisitResources {
    private static final String OWNER = "net/blay09/mods/balm/neoforge/platform/internal/NeoForgeBalmPlatform";
    private static final String HELPER = "net/blay09/mods/balm/neoforge/platform/internal/OalgoBalmResourceIndex";
    private static final String JAR_CONTENTS = "net/neoforged/fml/jarcontents/JarContents";
    private static final String JAR_RES = "net/neoforged/fml/jarcontents/JarResource";
    private static final String JAR_VISITOR = "net/neoforged/fml/jarcontents/JarResourceVisitor";
    private static final String MOD_VISITOR = "net/blay09/mods/balm/platform/resources/ModResourceVisitor";
    private static final String MOD_RES = "net/blay09/mods/balm/platform/resources/ModResource";
    private static final String NF_MOD_RES = "net/blay09/mods/balm/neoforge/platform/resources/internal/NeoForgeModResource";
    private static final String MOD_LIST = "net/neoforged/fml/ModList";
    private static final String IMOD_FILE_INFO = "net/neoforged/neoforgespi/language/IModFileInfo";
    private static final String IMOD_FILE = "net/neoforged/neoforgespi/locating/IModFile";
    private static final String TARGET_NAME = "visitModResources";
    private static final String TARGET_DESC = "(Ljava/lang/String;Ljava/lang/String;L" + MOD_VISITOR + ";)V";
    private static final String VISIT_DESC = "(L" + JAR_CONTENTS + ";Ljava/lang/String;L" + MOD_VISITOR + ";)V";

    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(JAR_VISITOR);

        // static final WeakHashMap<JarContents, Map<String, List<String>>> CACHE = new WeakHashMap<>();
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "CACHE", "Ljava/util/WeakHashMap;", null, null));
        // instance field for collector visitor: final HashMap<String, ArrayList<String>> buckets;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "buckets", "Ljava/util/HashMap;", null, null));

        // <clinit>
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        clinit.instructions.add(new InsnNode(Opcodes.DUP));
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "CACHE", "Ljava/util/WeakHashMap;"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        // private <init>(HashMap buckets)
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "(Ljava/util/HashMap;)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "buckets", "Ljava/util/HashMap;"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // private static String bucketKey(String relPath)
        // Returns top-2-segment prefix "a/b" if 2+ slashes, else "".
        MethodNode bucketKey = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "bucketKey", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode bkEmpty = new LabelNode();
        InsnList bki = bucketKey.instructions;
        bki.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bki.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
        bki.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        bki.add(new VarInsnNode(Opcodes.ISTORE, 1));
        bki.add(new VarInsnNode(Opcodes.ILOAD, 1));
        bki.add(new JumpInsnNode(Opcodes.IFLT, bkEmpty));
        bki.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bki.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
        bki.add(new VarInsnNode(Opcodes.ILOAD, 1));
        bki.add(new InsnNode(Opcodes.ICONST_1));
        bki.add(new InsnNode(Opcodes.IADD));
        bki.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false));
        bki.add(new VarInsnNode(Opcodes.ISTORE, 2));
        bki.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bki.add(new JumpInsnNode(Opcodes.IFLT, bkEmpty));
        bki.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bki.add(new InsnNode(Opcodes.ICONST_0));
        bki.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bki.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        bki.add(new InsnNode(Opcodes.ARETURN));
        bki.add(bkEmpty);
        bki.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        bki.add(new LdcInsnNode(""));
        bki.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(bucketKey);

        // public void visit(String relPath, JarResource res)  [JarResourceVisitor implementation]
        MethodNode jv = new MethodNode(Opcodes.ACC_PUBLIC, "visit", "(Ljava/lang/String;L" + JAR_RES + ";)V", null, null);
        LabelNode hasList = new LabelNode();
        InsnList jvi = jv.instructions;
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        jvi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "bucketKey", "(Ljava/lang/String;)Ljava/lang/String;", false));
        jvi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        jvi.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "buckets", "Ljava/util/HashMap;"));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        jvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        jvi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        jvi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        jvi.add(new JumpInsnNode(Opcodes.IFNONNULL, hasList));
        jvi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        jvi.add(new InsnNode(Opcodes.DUP));
        jvi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        jvi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        jvi.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "buckets", "Ljava/util/HashMap;"));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        jvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        jvi.add(new InsnNode(Opcodes.POP));
        jvi.add(hasList);
        jvi.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/lang/String", "java/util/ArrayList"}, 0, null));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        jvi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        jvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        jvi.add(new InsnNode(Opcodes.POP));
        jvi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(jv);

        // private static synchronized HashMap getIndex(JarContents jc)
        MethodNode getIdx = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "getIndex", "(L" + JAR_CONTENTS + ";)Ljava/util/HashMap;", null, null);
        LabelNode idxMiss = new LabelNode();
        InsnList gii = getIdx.instructions;
        gii.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CACHE", "Ljava/util/WeakHashMap;"));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gii.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
        gii.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gii.add(new JumpInsnNode(Opcodes.IFNULL, idxMiss));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gii.add(new InsnNode(Opcodes.ARETURN));
        gii.add(idxMiss);
        gii.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/HashMap"}, 0, null));
        gii.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        gii.add(new InsnNode(Opcodes.DUP));
        gii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        gii.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gii.add(new LdcInsnNode(""));
        gii.add(new TypeInsnNode(Opcodes.NEW, HELPER));
        gii.add(new InsnNode(Opcodes.DUP));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>", "(Ljava/util/HashMap;)V", false));
        gii.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JAR_CONTENTS, "visitContent", "(Ljava/lang/String;L" + JAR_VISITOR + ";)V", true));
        gii.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CACHE", "Ljava/util/WeakHashMap;"));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        gii.add(new InsnNode(Opcodes.POP));
        gii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gii.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getIdx);

        // private static void dispatchList(JarContents jc, ArrayList list, String norm, String prefix, ModResourceVisitor v)
        MethodNode dl = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "dispatchList",
                "(L" + JAR_CONTENTS + ";Ljava/util/ArrayList;Ljava/lang/String;Ljava/lang/String;L" + MOD_VISITOR + ";)V", null, null);
        LabelNode dlRet = new LabelNode();
        LabelNode dlLoop = new LabelNode();
        LabelNode dlMatch = new LabelNode();
        LabelNode dlNext = new LabelNode();
        Object[] dlBase = new Object[]{JAR_CONTENTS, "java/util/ArrayList", "java/lang/String", "java/lang/String", MOD_VISITOR};
        Object[] dlLoopLoc = new Object[]{JAR_CONTENTS, "java/util/ArrayList", "java/lang/String", "java/lang/String", MOD_VISITOR, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] dlMatchLoc = new Object[]{JAR_CONTENTS, "java/util/ArrayList", "java/lang/String", "java/lang/String", MOD_VISITOR, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"};
        InsnList dli = dl.instructions;
        dli.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dli.add(new JumpInsnNode(Opcodes.IFNULL, dlRet));
        dli.add(new InsnNode(Opcodes.ICONST_0));
        dli.add(new VarInsnNode(Opcodes.ISTORE, 5));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        dli.add(new VarInsnNode(Opcodes.ISTORE, 6));
        dli.add(dlLoop);
        dli.add(new FrameNode(Opcodes.F_FULL, dlLoopLoc.length, dlLoopLoc, 0, new Object[]{}));
        dli.add(new VarInsnNode(Opcodes.ILOAD, 5));
        dli.add(new VarInsnNode(Opcodes.ILOAD, 6));
        dli.add(new JumpInsnNode(Opcodes.IF_ICMPGE, dlRet));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dli.add(new VarInsnNode(Opcodes.ILOAD, 5));
        dli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        dli.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        dli.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // if (norm.isEmpty() || rel.startsWith(prefix) || rel.equals(norm))
        dli.add(new VarInsnNode(Opcodes.ALOAD, 2));
        dli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        dli.add(new JumpInsnNode(Opcodes.IFNE, dlMatch));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 7));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 3));
        dli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        dli.add(new JumpInsnNode(Opcodes.IFNE, dlMatch));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 7));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 2));
        dli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        dli.add(new JumpInsnNode(Opcodes.IFEQ, dlNext));
        dli.add(dlMatch);
        dli.add(new FrameNode(Opcodes.F_FULL, dlMatchLoc.length, dlMatchLoc, 0, new Object[]{}));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 7));
        dli.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JAR_CONTENTS, "get", "(Ljava/lang/String;)L" + JAR_RES + ";", true));
        dli.add(new VarInsnNode(Opcodes.ASTORE, 8));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 8));
        dli.add(new JumpInsnNode(Opcodes.IFNULL, dlNext));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 4));
        dli.add(new TypeInsnNode(Opcodes.NEW, NF_MOD_RES));
        dli.add(new InsnNode(Opcodes.DUP));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 7));
        dli.add(new VarInsnNode(Opcodes.ALOAD, 8));
        dli.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JAR_RES, "retain", "()L" + JAR_RES + ";", true));
        dli.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, NF_MOD_RES, "<init>", "(Ljava/lang/String;L" + JAR_RES + ";)V", false));
        dli.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MOD_VISITOR, "visit", "(L" + MOD_RES + ";)V", true));
        dli.add(dlNext);
        dli.add(new FrameNode(Opcodes.F_FULL, dlLoopLoc.length, dlLoopLoc, 0, new Object[]{}));
        dli.add(new IincInsnNode(5, 1));
        dli.add(new JumpInsnNode(Opcodes.GOTO, dlLoop));
        dli.add(dlRet);
        dli.add(new FrameNode(Opcodes.F_FULL, dlBase.length, dlBase, 0, new Object[]{}));
        dli.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(dl);

        // public static void visit(JarContents jc, String path, ModResourceVisitor visitor)
        MethodNode mv = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "visit", VISIT_DESC, null, null);
        LabelNode trimLead = new LabelNode();
        LabelNode trimTrail = new LabelNode();
        LabelNode afterTrim = new LabelNode();
        LabelNode scanAll = new LabelNode();
        LabelNode mapLoop = new LabelNode();
        LabelNode mvRet = new LabelNode();
        Object[] trimLoc = new Object[]{JAR_CONTENTS, "java/lang/String", MOD_VISITOR, "java/lang/String"};
        Object[] scanLoc = new Object[]{JAR_CONTENTS, "java/lang/String", MOD_VISITOR, "java/lang/String", "java/lang/String", "java/util/HashMap", "java/lang/String"};
        Object[] mapLoopLoc = new Object[]{JAR_CONTENTS, "java/lang/String", MOD_VISITOR, "java/lang/String", "java/lang/String", "java/util/HashMap", "java/lang/String", "java/util/Iterator"};
        InsnList mvi = mv.instructions;
        // String norm = path == null ? "" : path;
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mvi.add(new JumpInsnNode(Opcodes.IFNONNULL, trimLead));
        mvi.add(new LdcInsnNode(""));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mvi.add(new JumpInsnNode(Opcodes.GOTO, afterTrim));

        mvi.add(trimLead);
        mvi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // while (norm.startsWith("/")) norm = norm.substring(1);
        LabelNode leadLoop = new LabelNode();
        mvi.add(leadLoop);
        mvi.add(new FrameNode(Opcodes.F_FULL, trimLoc.length, trimLoc, 0, new Object[]{}));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new LdcInsnNode("/"));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        mvi.add(new JumpInsnNode(Opcodes.IFEQ, trimTrail));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new InsnNode(Opcodes.ICONST_1));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mvi.add(new JumpInsnNode(Opcodes.GOTO, leadLoop));

        mvi.add(trimTrail);
        mvi.add(new FrameNode(Opcodes.F_FULL, trimLoc.length, trimLoc, 0, new Object[]{}));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new LdcInsnNode("/"));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        mvi.add(new JumpInsnNode(Opcodes.IFEQ, afterTrim));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new InsnNode(Opcodes.ICONST_0));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        mvi.add(new InsnNode(Opcodes.ICONST_1));
        mvi.add(new InsnNode(Opcodes.ISUB));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mvi.add(new JumpInsnNode(Opcodes.GOTO, trimTrail));

        mvi.add(afterTrim);
        mvi.add(new FrameNode(Opcodes.F_FULL, trimLoc.length, trimLoc, 0, new Object[]{}));
        // slot 4: String prefix = norm.concat("/");
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new LdcInsnNode("/"));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // slot 5: HashMap idx = getIndex(jc);
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mvi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getIndex", "(L" + JAR_CONTENTS + ";)Ljava/util/HashMap;", false));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // slot 6: String bk = bucketKey(prefix); (if norm has >= 2 segments, e.g. "data/waystones" or "data/waystones/foo", bk = "data/waystones"!)
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mvi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "bucketKey", "(Ljava/lang/String;)Ljava/lang/String;", false));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        mvi.add(new JumpInsnNode(Opcodes.IFNE, scanAll));

        // O(1) direct bucket dispatch!
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mvi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mvi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "dispatchList",
                "(L" + JAR_CONTENTS + ";Ljava/util/ArrayList;Ljava/lang/String;Ljava/lang/String;L" + MOD_VISITOR + ";)V", false));
        mvi.add(new InsnNode(Opcodes.RETURN));

        mvi.add(scanAll);
        mvi.add(new FrameNode(Opcodes.F_FULL, scanLoc.length, scanLoc, 0, new Object[]{}));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "entrySet", "()Ljava/util/Set;", false));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 7));

        mvi.add(mapLoop);
        mvi.add(new FrameNode(Opcodes.F_FULL, mapLoopLoc.length, mapLoopLoc, 0, new Object[]{}));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mvi.add(new JumpInsnNode(Opcodes.IFEQ, mvRet));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mvi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        mvi.add(new VarInsnNode(Opcodes.ASTORE, 8));
        // Skip unrelated buckets when norm is non-empty and bucket key doesn't start with prefix
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        LabelNode doDisp = new LabelNode();
        mvi.add(new JumpInsnNode(Opcodes.IFNE, doDisp));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        mvi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        mvi.add(new JumpInsnNode(Opcodes.IFEQ, mapLoop));
        mvi.add(doDisp);
        Object[] dispLoc = new Object[mapLoopLoc.length + 1];
        System.arraycopy(mapLoopLoc, 0, dispLoc, 0, mapLoopLoc.length);
        dispLoc[mapLoopLoc.length] = "java/util/Map$Entry";
        mvi.add(new FrameNode(Opcodes.F_FULL, dispLoc.length, dispLoc, 0, new Object[]{}));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mvi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        mvi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mvi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mvi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "dispatchList",
                "(L" + JAR_CONTENTS + ";Ljava/util/ArrayList;Ljava/lang/String;Ljava/lang/String;L" + MOD_VISITOR + ";)V", false));
        mvi.add(new JumpInsnNode(Opcodes.GOTO, mapLoop));

        mvi.add(mvRet);
        mvi.add(new FrameNode(Opcodes.F_FULL, mapLoopLoc.length, mapLoopLoc, 0, new Object[]{}));
        mvi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mv);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path inHelper = Paths.get(args[2]);
        Path outTarget = args.length > 3 ? Paths.get(args[3]) : null;
        Path outHelper = args.length > 4 ? Paths.get(args[4]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        byte[] expectedHelper = buildHelperClass();
        boolean helperOk = Files.isRegularFile(inHelper) && Arrays.equals(Files.readAllBytes(inHelper), expectedHelper);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        boolean callsHelper = false;
        for (AbstractInsnNode i = target.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && HELPER.equals(mi.owner) && "visit".equals(mi.name) && VISIT_DESC.equals(mi.desc)) {
                callsHelper = true;
                break;
            }
        }
        boolean alreadyPatched = helperOk && callsHelper;

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED NeoForgeBalmPlatform.visitModResources");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH NeoForgeBalmPlatform.visitModResources");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outTarget, raw);
                System.out.println("NOOP_ALREADY_PATCHED NeoForgeBalmPlatform.visitModResources");
                System.exit(0);
            }
            target.instructions.clear();
            target.tryCatchBlocks.clear();
            if (target.localVariables != null) target.localVariables.clear();
            LabelNode retLbl = new LabelNode();
            InsnList insns = target.instructions;
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOD_LIST, "get", "()L" + MOD_LIST + ";", false));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_LIST, "getModFileById", "(Ljava/lang/String;)L" + IMOD_FILE_INFO + ";", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
            insns.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMOD_FILE_INFO, "getFile", "()L" + IMOD_FILE + ";", true));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMOD_FILE, "getContents", "()L" + JAR_CONTENTS + ";", true));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "visit", VISIT_DESC, false));
            insns.add(retLbl);
            insns.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{IMOD_FILE_INFO}, 0, null));
            insns.add(new InsnNode(Opcodes.RETURN));

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outTarget, cw.toByteArray());
            Files.write(outHelper, expectedHelper);
            System.out.println("PATCHED NeoForgeBalmPlatform.visitModResources");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                    written.add(info.filename)
                else:
                    zout.writestr(info, zin.read(info.filename))
            for name in sorted(replacements):
                if name not in written:
                    ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        names = set(z.namelist())
        if TARGET_CLASS not in names:
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)
        helper_bytes = z.read(HELPER_CLASS) if HELPER_CLASS in names else None

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="balm_idx_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchBalmVisitResources.java"
        in_file = td_path / "in.class"
        in_helper = td_path / "in_helper.class"
        out_target = td_path / "out_target.class"
        out_helper = td_path / "out_helper.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)
        if helper_bytes is not None:
            in_helper.write_bytes(helper_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchBalmVisitResources", mode, str(in_file), str(in_helper)]
        if args.apply:
            cmd.extend([str(out_target), str(out_helper)])
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply and out_helper.is_file():
            rewrite_jar(args.jar, {TARGET_CLASS: out_target.read_bytes(), HELPER_CLASS: out_helper.read_bytes()})
            print(f"WROTE {TARGET_CLASS} + {HELPER_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
