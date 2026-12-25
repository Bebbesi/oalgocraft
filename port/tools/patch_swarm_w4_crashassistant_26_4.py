#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave 4 patcher for CrashAssistant-neoforge-26.4-1.11.15.jar.

Fixes (preserves patch_client_qol_26_4, patch_swarm_v24_crashassistant_delete_race_26_4, and patch_swarm_v25_slice23_26_4):
  Outer JAR:
  - dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHandleWinImpl.getChildProcessesInfo:
      update Kernel32.Process32First/Process32Next param descriptor from
      Tlhelp32$PROCESSENTRY32$ByReference to Tlhelp32$PROCESSENTRY32
      (jna-platform-5.19.1-mojang.jar only defines the superclass parameter;
      ByReference extends PROCESSENTRY32, eliminating the Windows NoSuchMethodError).
  - dev/kostromdan/mods/crash_assistant/common_config/lang/LanguageProvider:
      close Files.list(Path) streams via try/finally (with addSuppressed) in
      migrateLangDirectory() (which immediately deletes the directory on Windows)
      and getLangFilesInConfigPaths().
  - dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper:
      close Files.list(Path) streams via try/finally (with addSuppressed) in
      killAndDeleteOldApps() (without touching lambda$killAndDeleteOldApps$*)
      and getModJarPathsContainingPart(String).

  Nested META-INF/jarjar/app.jar (rewritten deterministically & stored ZIP_STORED):
  - dev/kostromdan/mods/crash_assistant/app/utils/FileUtils (Java 8 v52 interface):
      close Files.list(Path) streams via try/finally (with addSuppressed) in
      getModifiedFiles(Path, String) and isCurseForgeEnv().
      Helpers use ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC and INVOKESTATIC itf=true
      (InterfaceMethodref) to satisfy JVMS 4.6 on Java 8 interfaces and avoid ICCE.

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes only
(no automatic frame recomputation), verified with CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)
DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\CrashAssistant-neoforge-26.4-1.11.15.jar")

OUTER_CLASSES = [
    "dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHandleWinImpl.class",
    "dev/kostromdan/mods/crash_assistant/common_config/lang/LanguageProvider.class",
    "dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper.class",
]

APP_CLASSES = [
    "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW4CrashAssistant {
    private static int pending = 0;
    private static int already = 0;

    private static final String OLD_P32_DESC =
        "(Lcom/sun/jna/platform/win32/WinNT$HANDLE;Lcom/sun/jna/platform/win32/Tlhelp32$PROCESSENTRY32$ByReference;)Z";
    private static final String NEW_P32_DESC =
        "(Lcom/sun/jna/platform/win32/WinNT$HANDLE;Lcom/sun/jna/platform/win32/Tlhelp32$PROCESSENTRY32;)Z";
    private static final String K32 = "com/sun/jna/platform/win32/Kernel32";

    private static final String HELPER_FOREACH = "oalgo$listAndForEach";
    private static final String HELPER_FOREACH_DESC = "(Ljava/nio/file/Path;Ljava/util/function/Consumer;)V";
    private static final String HELPER_FILTERED = "oalgo$listFiltered";
    private static final String HELPER_FILTERED_DESC = "(Ljava/nio/file/Path;Ljava/util/function/Predicate;)Ljava/util/List;";
    private static final String HELPER_MAPPED = "oalgo$listMapped";
    private static final String HELPER_MAPPED_DESC = "(Ljava/nio/file/Path;Ljava/util/function/Function;)Ljava/util/List;";

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static int helperAccess(boolean isIface) {
        return isIface
            ? (Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC)
            : (Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC);
    }

    private static boolean ensureHelperAccess(ClassNode cn, String name, String desc, boolean isIface, boolean apply) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) return false;
        int want = helperAccess(isIface);
        if (mn.access != want) {
            pending++;
            if (apply) mn.access = want;
            return true;
        }
        return false;
    }

    private static MethodNode buildListAndForEach(boolean isIface) {
        MethodNode mn = new MethodNode(
            helperAccess(isIface),
            HELPER_FOREACH, HELPER_FOREACH_DESC, null,
            new String[] { "java/io/IOException" }
        );
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseErrStart = new LabelNode();
        LabelNode lCloseErrEnd = new LabelNode();
        LabelNode lCloseErrCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lCloseNormal = new LabelNode();
        LabelNode lRet = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "list",
            "(Ljava/nio/file/Path;)Ljava/util/stream/Stream;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "forEach",
            "(Ljava/util/function/Consumer;)V", true));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lCloseNormal));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { "java/nio/file/Path", "java/util/function/Consumer", "java/util/stream/Stream" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRethrow));
        il.add(lCloseErrStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        il.add(lCloseErrEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRethrow));

        il.add(lCloseErrCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { "java/nio/file/Path", "java/util/function/Consumer", "java/util/stream/Stream", "java/lang/Throwable" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed",
            "(Ljava/lang/Throwable;)V", false));

        il.add(lRethrow);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { "java/nio/file/Path", "java/util/function/Consumer", "java/util/stream/Stream", "java/lang/Throwable" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lCloseNormal);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { "java/nio/file/Path", "java/util/function/Consumer", "java/util/stream/Stream" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { "java/nio/file/Path", "java/util/function/Consumer", "java/util/stream/Stream" },
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCloseErrStart, lCloseErrEnd, lCloseErrCatch, "java/lang/Throwable"));
        return mn;
    }

    private static MethodNode buildListCollectHelper(boolean isIface, String name, String desc, String argInternal, String opName, String opDesc) {
        MethodNode mn = new MethodNode(
            helperAccess(isIface),
            name, desc, null,
            new String[] { "java/io/IOException" }
        );
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseErrStart = new LabelNode();
        LabelNode lCloseErrEnd = new LabelNode();
        LabelNode lCloseErrCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lCloseNormal = new LabelNode();
        LabelNode lRet = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "list",
            "(Ljava/nio/file/Path;)Ljava/util/stream/Stream;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", opName, opDesc, true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/stream/Collectors", "toList",
            "()Ljava/util/stream/Collector;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "collect",
            "(Ljava/util/stream/Collector;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lCloseNormal));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[] { "java/nio/file/Path", argInternal, "java/util/stream/Stream" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRethrow));
        il.add(lCloseErrStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        il.add(lCloseErrEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRethrow));

        il.add(lCloseErrCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[] { "java/nio/file/Path", argInternal, "java/util/stream/Stream", Opcodes.TOP, "java/lang/Throwable" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed",
            "(Ljava/lang/Throwable;)V", false));

        il.add(lRethrow);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[] { "java/nio/file/Path", argInternal, "java/util/stream/Stream", Opcodes.TOP, "java/lang/Throwable" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lCloseNormal);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { "java/nio/file/Path", argInternal, "java/util/stream/Stream", "java/util/List" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[] { "java/nio/file/Path", argInternal, "java/util/stream/Stream", "java/util/List" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCloseErrStart, lCloseErrEnd, lCloseErrCatch, "java/lang/Throwable"));
        return mn;
    }

    private static boolean rewriteListForEach(ClassNode cn, String methodName, String methodDesc, boolean apply) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing " + cn.name + "." + methodName + methodDesc);
        }
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        boolean foundNew = false;
        boolean fixedItf = false;
        MethodInsnNode listCall = null;
        MethodInsnNode forEachCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(cn.name) && mi.name.equals(HELPER_FOREACH) && mi.desc.equals(HELPER_FOREACH_DESC)) {
                    foundNew = true;
                    if (mi.itf != isIface) {
                        pending++;
                        fixedItf = true;
                        if (apply) mi.itf = isIface;
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals("java/nio/file/Files")
                        && mi.name.equals("list") && mi.desc.equals("(Ljava/nio/file/Path;)Ljava/util/stream/Stream;")) {
                    listCall = mi;
                } else if (listCall != null && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("forEach")
                        && mi.desc.equals("(Ljava/util/function/Consumer;)V")) {
                    forEachCall = mi;
                    break;
                }
            }
        }
        if (foundNew && listCall == null) {
            if (fixedItf) return true;
            already++;
            return false;
        }
        if (listCall == null || forEachCall == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: Files.list().forEach() not found in " + cn.name + "." + methodName);
        }
        pending++;
        if (apply) {
            mn.instructions.remove(listCall);
            mn.instructions.set(forEachCall, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, HELPER_FOREACH, HELPER_FOREACH_DESC, isIface));
        }
        return true;
    }

    private static boolean rewriteListCollect(ClassNode cn, String methodName, String methodDesc,
            String helperName, String helperDesc, String opName, String opDesc, boolean apply) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing " + cn.name + "." + methodName + methodDesc);
        }
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        boolean foundNew = false;
        boolean fixedItf = false;
        MethodInsnNode listCall = null;
        MethodInsnNode opCall = null;
        MethodInsnNode toListCall = null;
        MethodInsnNode collectCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(cn.name) && mi.name.equals(helperName) && mi.desc.equals(helperDesc)) {
                    foundNew = true;
                    if (mi.itf != isIface) {
                        pending++;
                        fixedItf = true;
                        if (apply) mi.itf = isIface;
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals("java/nio/file/Files")
                        && mi.name.equals("list") && mi.desc.equals("(Ljava/nio/file/Path;)Ljava/util/stream/Stream;")) {
                    listCall = mi;
                } else if (listCall != null && opCall == null && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals("java/util/stream/Stream") && mi.name.equals(opName) && mi.desc.equals(opDesc)) {
                    opCall = mi;
                } else if (opCall != null && toListCall == null && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("java/util/stream/Collectors") && mi.name.equals("toList")
                        && mi.desc.equals("()Ljava/util/stream/Collector;")) {
                    toListCall = mi;
                } else if (toListCall != null && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("collect")
                        && mi.desc.equals("(Ljava/util/stream/Collector;)Ljava/lang/Object;")) {
                    collectCall = mi;
                    break;
                }
            }
        }
        if (foundNew && listCall == null) {
            if (fixedItf) return true;
            already++;
            return false;
        }
        if (listCall == null || opCall == null || toListCall == null || collectCall == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: Files.list()." + opName + "().collect(toList()) not found in " + cn.name + "." + methodName);
        }
        pending++;
        if (apply) {
            mn.instructions.remove(listCall);
            mn.instructions.remove(opCall);
            mn.instructions.remove(toListCall);
            mn.instructions.set(collectCall, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, isIface));
        }
        return true;
    }

    private static byte[] patchProcessHandleWinImpl(byte[] data, boolean apply) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "getChildProcessesInfo", null);
        if (mn == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing ProcessHandleWinImpl.getChildProcessesInfo");
        }
        int foundOld = 0, foundNew = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals(K32) && (mi.name.equals("Process32First") || mi.name.equals("Process32Next"))) {
                if (mi.desc.equals(OLD_P32_DESC)) {
                    foundOld++;
                    if (apply) mi.desc = NEW_P32_DESC;
                } else if (mi.desc.equals(NEW_P32_DESC)) {
                    foundNew++;
                }
            }
        }
        if (foundOld == 0 && foundNew == 2) {
            already += 2;
            return null;
        }
        if (foundOld != 2) {
            throw new RuntimeException("PRECONDITION_MISMATCH: Process32First/Next count old=" + foundOld + " new=" + foundNew);
        }
        pending += 2;
        return apply ? writeAndVerify(cn) : null;
    }

    private static byte[] patchLanguageProvider(byte[] data, boolean apply) {
        ClassNode cn = read(data);
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        boolean changed = false;
        changed |= rewriteListForEach(cn, "migrateLangDirectory", "()V", apply);
        changed |= rewriteListForEach(cn, "getLangFilesInConfigPaths", "()Ljava/util/HashSet;", apply);
        changed |= ensureHelperAccess(cn, HELPER_FOREACH, HELPER_FOREACH_DESC, isIface, apply);
        if (!changed || !apply) return null;
        if (!hasMethod(cn, HELPER_FOREACH, HELPER_FOREACH_DESC)) {
            cn.methods.add(buildListAndForEach(isIface));
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchJarInJarHelper(byte[] data, boolean apply) {
        ClassNode cn = read(data);
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        boolean changed = false;
        changed |= rewriteListForEach(cn, "killAndDeleteOldApps", "()V", apply);
        changed |= rewriteListCollect(cn, "getModJarPathsContainingPart", "(Ljava/lang/String;)Ljava/util/List;",
            HELPER_FILTERED, HELPER_FILTERED_DESC, "filter",
            "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", apply);
        changed |= ensureHelperAccess(cn, HELPER_FOREACH, HELPER_FOREACH_DESC, isIface, apply);
        changed |= ensureHelperAccess(cn, HELPER_FILTERED, HELPER_FILTERED_DESC, isIface, apply);
        if (!changed || !apply) return null;
        if (!hasMethod(cn, HELPER_FOREACH, HELPER_FOREACH_DESC)) {
            cn.methods.add(buildListAndForEach(isIface));
        }
        if (!hasMethod(cn, HELPER_FILTERED, HELPER_FILTERED_DESC)) {
            cn.methods.add(buildListCollectHelper(isIface,
                HELPER_FILTERED, HELPER_FILTERED_DESC,
                "java/util/function/Predicate", "filter",
                "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;"
            ));
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchFileUtils(byte[] data, boolean apply) {
        ClassNode cn = read(data);
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        boolean changed = false;
        changed |= rewriteListForEach(cn, "getModifiedFiles", "(Ljava/nio/file/Path;Ljava/lang/String;)Ljava/util/HashSet;", apply);
        changed |= rewriteListCollect(cn, "isCurseForgeEnv", "()Z",
            HELPER_MAPPED, HELPER_MAPPED_DESC, "map",
            "(Ljava/util/function/Function;)Ljava/util/stream/Stream;", apply);
        changed |= ensureHelperAccess(cn, HELPER_FOREACH, HELPER_FOREACH_DESC, isIface, apply);
        changed |= ensureHelperAccess(cn, HELPER_MAPPED, HELPER_MAPPED_DESC, isIface, apply);
        if (!changed || !apply) return null;
        if (!hasMethod(cn, HELPER_FOREACH, HELPER_FOREACH_DESC)) {
            cn.methods.add(buildListAndForEach(isIface));
        }
        if (!hasMethod(cn, HELPER_MAPPED, HELPER_MAPPED_DESC)) {
            cn.methods.add(buildListCollectHelper(isIface,
                HELPER_MAPPED, HELPER_MAPPED_DESC,
                "java/util/function/Function", "map",
                "(Ljava/util/function/Function;)Ljava/util/stream/Stream;"
            ));
        }
        return writeAndVerify(cn);
    }

    private static void handle(Path inRoot, Path outRoot, String rel, boolean apply, int mode) throws Exception {
        byte[] data = Files.readAllBytes(inRoot.resolve(rel));
        byte[] res;
        switch (mode) {
            case 0 -> res = patchProcessHandleWinImpl(data, apply);
            case 1 -> res = patchLanguageProvider(data, apply);
            case 2 -> res = patchJarInJarHelper(data, apply);
            case 3 -> res = patchFileUtils(data, apply);
            default -> throw new IllegalArgumentException("bad mode " + mode);
        }
        if (apply && res != null) {
            Path dst = outRoot.resolve(rel);
            Files.createDirectories(dst.getParent());
            Files.write(dst, res);
        }
    }

    public static void main(String[] args) throws Exception {
        String subtarget = args[0];
        boolean apply = args[1].equals("apply");
        Path work = Path.of(args[2]);
        Path inRoot = work.resolve("in");
        Path outRoot = work.resolve("out");
        if (subtarget.equals("outer")) {
            handle(inRoot, outRoot, "dev/kostromdan/mods/crash_assistant/common_config/utils/ProcessHandleWinImpl.class", apply, 0);
            handle(inRoot, outRoot, "dev/kostromdan/mods/crash_assistant/common_config/lang/LanguageProvider.class", apply, 1);
            handle(inRoot, outRoot, "dev/kostromdan/mods/crash_assistant/common_config/loading_utils/JarInJarHelper.class", apply, 2);
        } else if (subtarget.equals("app")) {
            handle(inRoot, outRoot, "dev/kostromdan/mods/crash_assistant/app/utils/FileUtils.class", apply, 3);
        } else {
            throw new IllegalArgumentException("Unknown subtarget: " + subtarget);
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def compile_patcher(work: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in find_asm_jars())
    src = work / "PatchW4CrashAssistant.java"
    classes = work / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, "-d", str(classes), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return java, os.pathsep.join([str(classes), cp])


def discover_jij_paths(zf: zipfile.ZipFile) -> set[str]:
    names = set(zf.namelist())
    jij: set[str] = {
        n for n in names
        if (n.startswith("META-INF/jarjar/") or n.startswith("META-INF/jars/")) and n.endswith(".jar")
    }
    if "META-INF/jarjar/metadata.json" in names:
        meta = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8"))
        for item in meta.get("jars", []):
            p = item.get("path", "")
            if p:
                jij.add(p)
    return jij


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for p in sorted(discover_jij_paths(zf)):
            if p not in names:
                bad.append(f"missing:{p}")
            elif zf.getinfo(p).compress_type != zipfile.ZIP_STORED:
                bad.append(f"not_stored:{p}")
    return bad


def rewrite_nested_jar_bytes(jar_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(jar_bytes), "r") as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        seen: set[str] = set()
        for info in sorted(zin.infolist(), key=lambda i: i.filename):
            if info.filename in seen:
                continue
            seen.add(info.filename)
            data = replacements.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename, date_time=DETERMINISTIC_DT)
            ni.external_attr = info.external_attr
            ni.internal_attr = info.internal_attr
            ni.create_system = info.create_system
            ni.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zout.writestr(ni, data)
    out = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as zchk:
        if zchk.testzip() is not None:
            raise RuntimeError("Corrupt nested app.jar after rewrite")
    return out


def run_subtarget(java: str, cp: str, work: Path, subtarget: str, classes: list[str],
                  jar_bytes_or_path: Path | bytes, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    sub_work = work / subtarget
    in_dir = sub_work / "in"
    out_dir = sub_work / "out"
    if sub_work.exists():
        shutil.rmtree(sub_work)
    in_dir.mkdir(parents=True)
    ctx = zipfile.ZipFile(io.BytesIO(jar_bytes_or_path), "r") if isinstance(jar_bytes_or_path, bytes) else zipfile.ZipFile(jar_bytes_or_path, "r")
    with ctx as zf:
        names = set(zf.namelist())
        for cls in classes:
            if cls not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {cls} for {subtarget}")
            dst = in_dir / cls
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(cls))
    mode = "check" if check_only else "apply"
    r = subprocess.run([java, "-cp", cp, "PatchW4CrashAssistant", subtarget, mode, str(sub_work)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"PatchW4CrashAssistant {subtarget} failed:\n{r.stderr}\n{r.stdout}")
    res_line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
    kv = dict(tok.split("=") for tok in res_line.split()[1:])
    pending, already = int(kv["pending"]), int(kv["already"])
    repl: dict[str, bytes] = {}
    if not check_only and pending > 0:
        for cls in classes:
            p = out_dir / cls
            if p.is_file():
                repl[cls] = p.read_bytes()
    return pending, already, repl


def process_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="w4_ca_") as td:
        work = Path(td)
        java, cp = compile_patcher(work)
        p1, a1, r1 = run_subtarget(java, cp, work, "outer", OUTER_CLASSES, jar_path, check_only)
        with zipfile.ZipFile(jar_path, "r") as zf:
            if "META-INF/jarjar/app.jar" not in zf.namelist():
                raise RuntimeError("PRECONDITION_MISMATCH: missing META-INF/jarjar/app.jar")
            app_raw = zf.read("META-INF/jarjar/app.jar")
        p2, a2, r2 = run_subtarget(java, cp, work, "app", APP_CLASSES, app_raw, check_only)
        pending, already = p1 + p2, a1 + a2
        if check_only:
            print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending} already={already})")
            return 0 if pending == 0 else 1
        repl = dict(r1)
        if r2:
            repl["META-INF/jarjar/app.jar"] = rewrite_nested_jar_bytes(app_raw, r2)
        if not repl:
            print(f"ALREADY_PATCHED {jar_path.name} (already={already})")
            return 0
        rewrite_jar_atomic(jar_path, repl)
        verify_zip_integrity(jar_path)
        bad_jij = check_bad_jij(jar_path)
        if bad_jij:
            raise RuntimeError(f"bad_jij after rewrite: {bad_jij}")
        print(f"APPLIED {jar_path.name} (pending={pending} already={already} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)})")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_ca_st_") as td:
        tdir = Path(td)
        a, b, neg_jar = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = process_jar(a, check_only=False)
        chk = process_jar(a, check_only=True)
        h1 = sha256_file(a)
        rc2 = process_jar(a, check_only=False)
        h2 = sha256_file(a)
        rcb = process_jar(b, check_only=False)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (rcb == 0 and h1 == hb)
        with zipfile.ZipFile(neg_jar, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = False
        try:
            process_jar(neg_jar, check_only=True)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
        bad_jij = check_bad_jij(a)
        ok = idem and det and neg and tz is None and dups == 0 and not bad_jij
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
