#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FTB Library client config reload race
inside FTB-Suite-26.4.jar (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Fixes startup resource reload abort (`IllegalArgumentException: Unknown tracked config:
ftblibrary-client`), which aborts initial resource reload and resets `options.txt`
`resourcePacks` when `SidebarButtonManager.apply(...)` runs before `CLIENT_STARTED`
(especially with asynchronous resource reloaders):

  Root cause:
    - `FTBLibrary` registers `"ftblibrary-client"` via `ConfigManager.registerClientConfig(...)`,
      placing it into `ConfigManager.pendingClient` (`HashMap`), NOT `trackedConfigs`.
    - `ConfigManagerClient.onClientStarted(Minecraft)` only runs on `CLIENT_STARTED` (after
      initial `SimpleReloadInstance`), calling `findAndLoad(...)` -> `startTracking(...)`.
    - When `SidebarButtonManager.apply(...)` executes during initial resource reload,
      `FTBLibraryClientConfig.SIDEBAR_BUTTONS` has not been loaded from disk yet, sees an
      empty/stale map, populates defaults, and calls `FTBLibraryClientConfig.save()` ->
      `ConfigManager.save("ftblibrary-client")` -> `trackedConfigs.get(...) == null` ->
      throws `IllegalArgumentException: Unknown tracked config: ftblibrary-client`.

  Surgical fix:
    1. Emit package-private helper `dev/ftb/mods/ftblibrary/config/manager/OalgoLocalDirResolver`
       implementing `java/util/function/Function` (`major=65`, `public static final INSTANCE`,
       `apply(Object)` returns `ConfigUtil.LOCAL_DIR.resolve((String) s)` — zero BSM/lambdas).
    2. Patch `dev/ftb/mods/ftblibrary/config/manager/ConfigManager`:
       - Add `public void oalgo$ensureClientLoaded(String name)` with lock-free fast-path on
         `trackedConfigs.containsKey(name)` and `synchronized (this.pendingClient)` slow-path
         that removes `name` from `pendingClient` and calls
         `findAndLoad(name, tc, OalgoLocalDirResolver.INSTANCE)` while holding the monitor
         (preventing both double-load and concurrent-save races).
       - Add `public void oalgo$loadAllPendingClient()` draining `pendingClient` under
         `synchronized (this.pendingClient)` via `Iterator.remove()` and skipping keys already
         in `trackedConfigs`.
       - At HEAD of `ConfigManager.save(String name)`, call `this.oalgo$ensureClientLoaded(name)`.
    3. Patch `dev/ftb/mods/ftblibrary/sidebar/SidebarButtonManager.apply(...)` at HEAD
       (before `FTBLibraryClientConfig.SIDEBAR_BUTTONS.get()`):
       - Call `ConfigManager.getInstance().oalgo$ensureClientLoaded("ftblibrary-client")`
         so `ftblibrary-client.json5` loads from disk first (preserving saved sidebar buttons)
         and any subsequent `save()` succeeds cleanly.
    4. Patch `dev/ftb/mods/ftblibrary/config/manager/ConfigManagerClient.onClientStarted(Minecraft)`:
       - Replace unsynchronized `mgr.pendingClient.forEach(...)` with
         `mgr.oalgo$loadAllPendingClient()` (zero CME, zero double-load).

Hard ASM & JAR invariants enforced:
  - OW2 ASM 9.x (`ASM9`), `ClassReader.accept(cn, 0)` (NO `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY on existing classes (NEVER `COMPUTE_FRAMES`).
  - Explicit compressed StackMapTable `FrameNode`s verified with `CheckClassAdapter` +
    `BasicVerifier` + duplicate `(name, desc)` member check + classfile `major <= 69`.
  - Strips `META-INF/*.{SF,RSA,DSA,EC}` signatures, preserves `ZIP_STORED` on directories and
    `META-INF/jarjar/*.jar`, writes atomically, verifies ZIP integrity (`testzip() is None`).
  - Idempotent `--apply` (exit 0) and read-only `--check` (exit 0 = applied, 1 = pending, 2 = error).

Usage:
  python port/tools/patch_ftblibrary_client_config_race_26_4.py --check <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_ftblibrary_client_config_race_26_4.py --apply <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_ftblibrary_client_config_race_26_4.py --self-test [--jar <real-ftb-jar>] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_DT = (1980, 1, 1, 0, 0, 0)

CLS_CONFIG_MANAGER = "dev/ftb/mods/ftblibrary/config/manager/ConfigManager.class"
CLS_CONFIG_MANAGER_CLIENT = "dev/ftb/mods/ftblibrary/config/manager/ConfigManagerClient.class"
CLS_SIDEBAR_MANAGER = "dev/ftb/mods/ftblibrary/sidebar/SidebarButtonManager.class"
CLS_LOCAL_DIR_RESOLVER = "dev/ftb/mods/ftblibrary/config/manager/OalgoLocalDirResolver.class"

REQUIRED_CLASSES = (
    CLS_CONFIG_MANAGER,
    CLS_CONFIG_MANAGER_CLIENT,
    CLS_SIDEBAR_MANAGER,
)

JAVA_PATCHER_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchFtbClientConfigRace implements Opcodes {
    static final String MARKER = "oalgo$clientConfigReloadRaceV1";

    static final String PKG_MGR = "dev/ftb/mods/ftblibrary/config/manager/";
    static final String CONFIG_MANAGER = PKG_MGR + "ConfigManager";
    static final String TRACKED_CONFIG = CONFIG_MANAGER + "$TrackedConfig";
    static final String CONFIG_MANAGER_CLIENT = PKG_MGR + "ConfigManagerClient";
    static final String RESOLVER = PKG_MGR + "OalgoLocalDirResolver";
    static final String CONFIG_UTIL = "dev/ftb/mods/ftblibrary/config/ConfigUtil";
    static final String SIDEBAR_MANAGER = "dev/ftb/mods/ftblibrary/sidebar/SidebarButtonManager";

    static final String OBJECT = "java/lang/Object";
    static final String STRING = "java/lang/String";
    static final String THROWABLE = "java/lang/Throwable";
    static final String PATH_CLS = "java/nio/file/Path";
    static final String FUNCTION = "java/util/function/Function";
    static final String MAP = "java/util/Map";
    static final String MAP_ENTRY = "java/util/Map$Entry";
    static final String SET = "java/util/Set";
    static final String ITERATOR = "java/util/Iterator";

    static final String FIND_AND_LOAD_DESC =
        "(Ljava/lang/String;L" + TRACKED_CONFIG + ";Ljava/util/function/Function;)V";
    static final String APPLY_DESC =
        "(Ljava/util/Map;Lnet/minecraft/server/packs/resources/ResourceManager;"
        + "Lnet/minecraft/util/profiling/ProfilerFiller;)V";
    static final String ON_CLIENT_STARTED_DESC =
        "(Lnet/minecraft/client/Minecraft;)V";

    static final String ENSURE_METHOD = "oalgo$ensureClientLoaded";
    static final String ENSURE_DESC = "(Ljava/lang/String;)V";
    static final String LOAD_ALL_METHOD = "oalgo$loadAllPendingClient";
    static final String LOAD_ALL_DESC = "()V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchFtbClientConfigRace <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += processResolver(inDir, outDir, apply);
        pending += processClass(inDir, outDir, CONFIG_MANAGER + ".class", apply, PatchFtbClientConfigRace::patchConfigManager);
        pending += processClass(inDir, outDir, SIDEBAR_MANAGER + ".class", apply, PatchFtbClientConfigRace::patchSidebarButtonManager);
        pending += processClass(inDir, outDir, CONFIG_MANAGER_CLIENT + ".class", apply, PatchFtbClientConfigRace::patchConfigManagerClient);

        if (!apply) {
            System.out.println("PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    @FunctionalInterface
    interface ClassPatch {
        void apply(ClassNode cn);
    }

    static int processResolver(Path inDir, Path outDir, boolean apply) throws Exception {
        String rel = RESOLVER + ".class";
        Path inPath = inDir.resolve(rel);
        if (Files.isRegularFile(inPath)) {
            if (!apply) {
                verifyClassBytes(rel, Files.readAllBytes(inPath));
            }
            return 0;
        }
        if (!apply) {
            return 1;
        }
        byte[] bytes = buildLocalDirResolverClass();
        verifyClassBytes(rel, bytes);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, bytes);
        return 1;
    }

    static int processClass(Path inDir, Path outDir, String rel, boolean apply, ClassPatch patch) throws Exception {
        Path inPath = inDir.resolve(rel);
        if (!Files.isRegularFile(inPath)) {
            throw new IllegalStateException("MISSING_CLASS " + rel);
        }
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM9);
        // HARD INVARIANT: flags = 0 (NO EXPAND_FRAMES)
        cr.accept(cn, 0);
        if (hasField(cn, MARKER, "Z")) {
            if (!apply) {
                verifyClassBytes(rel, raw);
            }
            return 0;
        }
        if (!apply) {
            return 1;
        }
        patch.apply(cn);
        addMarker(cn);
        checkUniqueMembers(cn);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(rel, out);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, out);
        return 1;
    }

    static byte[] buildLocalDirResolverClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        // Package-private final helper class, Java 21 (major=65), zero BSM/lambdas
        cw.visit(V21, ACC_FINAL | ACC_SUPER, RESOLVER, null, OBJECT, new String[] { FUNCTION });

        cw.visitField(
            ACC_PUBLIC | ACC_STATIC | ACC_FINAL,
            "INSTANCE",
            "L" + RESOLVER + ";",
            null,
            null
        ).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, OBJECT, "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, CONFIG_UTIL, "LOCAL_DIR", "L" + PATH_CLS + ";");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, STRING);
        mv.visitMethodInsn(INVOKEINTERFACE, PATH_CLS, "resolve", "(Ljava/lang/String;)L" + PATH_CLS + ";", true);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, RESOLVER);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, RESOLVER, "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, RESOLVER, "INSTANCE", "L" + RESOLVER + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static void patchConfigManager(ClassNode cn) {
        if (!hasField(cn, "pendingClient", "L" + MAP + ";")) {
            throw new IllegalStateException("ConfigManager missing field pendingClient:Ljava/util/Map;");
        }
        if (!hasField(cn, "trackedConfigs", "L" + MAP + ";")) {
            throw new IllegalStateException("ConfigManager missing field trackedConfigs:Ljava/util/Map;");
        }
        if (findMethod(cn, "findAndLoad", FIND_AND_LOAD_DESC) == null) {
            throw new IllegalStateException("ConfigManager missing method findAndLoad" + FIND_AND_LOAD_DESC);
        }

        if (findMethod(cn, ENSURE_METHOD, ENSURE_DESC) == null) {
            cn.methods.add(buildEnsureClientLoadedMethod());
        }
        if (findMethod(cn, LOAD_ALL_METHOD, LOAD_ALL_DESC) == null) {
            cn.methods.add(buildLoadAllPendingClientMethod());
        }

        MethodNode save = findMethod(cn, "save", "(Ljava/lang/String;)V");
        if (save == null) {
            throw new IllegalStateException("ConfigManager missing method save(Ljava/lang/String;)V");
        }
        if (!callsMethod(save, CONFIG_MANAGER, ENSURE_METHOD, ENSURE_DESC)) {
            InsnList head = new InsnList();
            head.add(new VarInsnNode(ALOAD, 0));
            head.add(new VarInsnNode(ALOAD, 1));
            head.add(new MethodInsnNode(INVOKEVIRTUAL, CONFIG_MANAGER, ENSURE_METHOD, ENSURE_DESC, false));
            insertAtHead(save, head);
        }
    }

    static MethodNode buildEnsureClientLoadedMethod() {
        MethodNode mn = new MethodNode(ACC_PUBLIC, ENSURE_METHOD, ENSURE_DESC, null, null);
        InsnList insns = mn.instructions;

        LabelNode lEarlyRet = new LabelNode();
        LabelNode lEnterSync = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lExitSync = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCatchEnd = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchEnd, lCatch, null));

        // Fast-path: if (name == null || this.trackedConfigs.containsKey(name)) return;
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new JumpInsnNode(IFNULL, lEarlyRet));
        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new FieldInsnNode(GETFIELD, CONFIG_MANAGER, "trackedConfigs", "L" + MAP + ";"));
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(IFEQ, lEnterSync));

        insns.add(lEarlyRet);
        insns.add(new FrameNode(F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(RETURN));

        // Synchronized slow-path on this.pendingClient
        insns.add(lEnterSync);
        insns.add(new FrameNode(F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new FieldInsnNode(GETFIELD, CONFIG_MANAGER, "pendingClient", "L" + MAP + ";"));
        insns.add(new InsnNode(DUP));
        insns.add(new VarInsnNode(ASTORE, 2));
        insns.add(new InsnNode(MONITORENTER));

        insns.add(lTryStart);
        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new FieldInsnNode(GETFIELD, CONFIG_MANAGER, "trackedConfigs", "L" + MAP + ";"));
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(IFNE, lExitSync));

        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new FieldInsnNode(GETFIELD, CONFIG_MANAGER, "pendingClient", "L" + MAP + ";"));
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(CHECKCAST, TRACKED_CONFIG));
        insns.add(new VarInsnNode(ASTORE, 3));
        insns.add(new VarInsnNode(ALOAD, 3));
        insns.add(new JumpInsnNode(IFNULL, lExitSync));

        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new VarInsnNode(ALOAD, 3));
        insns.add(new FieldInsnNode(GETSTATIC, RESOLVER, "INSTANCE", "L" + RESOLVER + ";"));
        insns.add(new MethodInsnNode(INVOKEVIRTUAL, CONFIG_MANAGER, "findAndLoad", FIND_AND_LOAD_DESC, false));

        insns.add(lExitSync);
        // Previous frame was lEnterSync: [CONFIG_MANAGER, STRING] -> append [MAP]
        insns.add(new FrameNode(F_APPEND, 1, new Object[] { MAP }, 0, null));
        insns.add(new VarInsnNode(ALOAD, 2));
        insns.add(new InsnNode(MONITOREXIT));
        insns.add(lTryEnd);
        insns.add(new InsnNode(RETURN));

        insns.add(lCatch);
        // Previous frame was lExitSync: [CONFIG_MANAGER, STRING, MAP] -> same locals, 1 stack item [THROWABLE]
        insns.add(new FrameNode(F_SAME1, 0, null, 1, new Object[] { THROWABLE }));
        insns.add(new VarInsnNode(ASTORE, 3));
        insns.add(new VarInsnNode(ALOAD, 2));
        insns.add(new InsnNode(MONITOREXIT));
        insns.add(lCatchEnd);
        insns.add(new VarInsnNode(ALOAD, 3));
        insns.add(new InsnNode(ATHROW));

        return mn;
    }

    static MethodNode buildLoadAllPendingClientMethod() {
        MethodNode mn = new MethodNode(ACC_PUBLIC, LOAD_ALL_METHOD, LOAD_ALL_DESC, null, null);
        InsnList insns = mn.instructions;

        LabelNode lTryStart = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCatchEnd = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatchEnd, lCatch, null));

        // synchronized (this.pendingClient)
        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new FieldInsnNode(GETFIELD, CONFIG_MANAGER, "pendingClient", "L" + MAP + ";"));
        insns.add(new InsnNode(DUP));
        insns.add(new VarInsnNode(ASTORE, 1));
        insns.add(new InsnNode(MONITORENTER));

        insns.add(lTryStart);
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()L" + SET + ";", true));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
        insns.add(new VarInsnNode(ASTORE, 2));

        insns.add(lLoop);
        // Previous frame was entry [CONFIG_MANAGER] -> append [MAP, ITERATOR]
        insns.add(new FrameNode(F_APPEND, 2, new Object[] { MAP, ITERATOR }, 0, null));
        insns.add(new VarInsnNode(ALOAD, 2));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(IFEQ, lLoopEnd));

        insns.add(new VarInsnNode(ALOAD, 2));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
        insns.add(new VarInsnNode(ASTORE, 3));

        insns.add(new VarInsnNode(ALOAD, 3));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(CHECKCAST, STRING));
        insns.add(new VarInsnNode(ASTORE, 4));

        insns.add(new VarInsnNode(ALOAD, 3));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(CHECKCAST, TRACKED_CONFIG));
        insns.add(new VarInsnNode(ASTORE, 5));

        insns.add(new VarInsnNode(ALOAD, 2));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "remove", "()V", true));

        insns.add(new VarInsnNode(ALOAD, 4));
        insns.add(new JumpInsnNode(IFNULL, lLoop));
        insns.add(new VarInsnNode(ALOAD, 5));
        insns.add(new JumpInsnNode(IFNULL, lLoop));

        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new FieldInsnNode(GETFIELD, CONFIG_MANAGER, "trackedConfigs", "L" + MAP + ";"));
        insns.add(new VarInsnNode(ALOAD, 4));
        insns.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(IFNE, lLoop));

        insns.add(new VarInsnNode(ALOAD, 0));
        insns.add(new VarInsnNode(ALOAD, 4));
        insns.add(new VarInsnNode(ALOAD, 5));
        insns.add(new FieldInsnNode(GETSTATIC, RESOLVER, "INSTANCE", "L" + RESOLVER + ";"));
        insns.add(new MethodInsnNode(INVOKEVIRTUAL, CONFIG_MANAGER, "findAndLoad", FIND_AND_LOAD_DESC, false));
        insns.add(new JumpInsnNode(GOTO, lLoop));

        insns.add(lLoopEnd);
        insns.add(new FrameNode(F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new InsnNode(MONITOREXIT));
        insns.add(lTryEnd);
        insns.add(new InsnNode(RETURN));

        insns.add(lCatch);
        // Exception may occur before slot 2 (iterator) is initialized -> F_FULL with [CONFIG_MANAGER, MAP]
        insns.add(new FrameNode(
            F_FULL,
            2, new Object[] { CONFIG_MANAGER, MAP },
            1, new Object[] { THROWABLE }
        ));
        insns.add(new VarInsnNode(ASTORE, 2));
        insns.add(new VarInsnNode(ALOAD, 1));
        insns.add(new InsnNode(MONITOREXIT));
        insns.add(lCatchEnd);
        insns.add(new VarInsnNode(ALOAD, 2));
        insns.add(new InsnNode(ATHROW));

        return mn;
    }

    static void patchSidebarButtonManager(ClassNode cn) {
        MethodNode apply = findMethod(cn, "apply", APPLY_DESC);
        if (apply == null) {
            throw new IllegalStateException("SidebarButtonManager missing method apply" + APPLY_DESC);
        }
        if (!callsMethod(apply, CONFIG_MANAGER, ENSURE_METHOD, ENSURE_DESC)) {
            InsnList head = new InsnList();
            head.add(new MethodInsnNode(INVOKESTATIC, CONFIG_MANAGER, "getInstance", "()L" + CONFIG_MANAGER + ";", false));
            head.add(new LdcInsnNode("ftblibrary-client"));
            head.add(new MethodInsnNode(INVOKEVIRTUAL, CONFIG_MANAGER, ENSURE_METHOD, ENSURE_DESC, false));
            insertAtHead(apply, head);
        }
    }

    static void patchConfigManagerClient(ClassNode cn) {
        MethodNode onStarted = findMethod(cn, "onClientStarted", ON_CLIENT_STARTED_DESC);
        if (onStarted == null) {
            throw new IllegalStateException("ConfigManagerClient missing method onClientStarted" + ON_CLIENT_STARTED_DESC);
        }
        if (callsMethod(onStarted, CONFIG_MANAGER, LOAD_ALL_METHOD, LOAD_ALL_DESC)) {
            return;
        }
        boolean replaced = false;
        for (AbstractInsnNode n = onStarted.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == GETFIELD && n instanceof FieldInsnNode fi
                    && CONFIG_MANAGER.equals(fi.owner)
                    && "pendingClient".equals(fi.name)
                    && ("L" + MAP + ";").equals(fi.desc)) {
                AbstractInsnNode n1 = nextReal(fi.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                if (n1 instanceof VarInsnNode && n1.getOpcode() == ALOAD
                        && n2 instanceof InvokeDynamicInsnNode
                        && n3 instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEINTERFACE
                        && MAP.equals(mi.owner)
                        && "forEach".equals(mi.name)
                        && "(Ljava/util/function/BiConsumer;)V".equals(mi.desc)) {
                    onStarted.instructions.insertBefore(
                        fi,
                        new MethodInsnNode(INVOKEVIRTUAL, CONFIG_MANAGER, LOAD_ALL_METHOD, LOAD_ALL_DESC, false)
                    );
                    onStarted.instructions.remove(fi);
                    onStarted.instructions.remove(n1);
                    onStarted.instructions.remove(n2);
                    onStarted.instructions.remove(n3);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("ConfigManagerClient.onClientStarted pendingClient.forEach pattern not found");
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    static void insertAtHead(MethodNode mn, InsnList head) {
        AbstractInsnNode firstReal = nextReal(mn.instructions.getFirst());
        if (firstReal != null) {
            mn.instructions.insertBefore(firstReal, head);
        } else {
            mn.instructions.insert(head);
        }
    }

    static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER,
                "Z",
                null,
                1
            ));
        }
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("DUP_FIELD " + cn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("DUP_METHOD " + cn.name + "." + m.name + m.desc);
            }
        }
    }

    static void verifyClassBytes(String rel, byte[] bytes) throws Exception {
        if (bytes.length < 8) {
            throw new IllegalStateException("TRUNCATED_CLASS " + rel);
        }
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("CLASS_MAJOR_GT_69 " + rel + " major=" + major);
        }
        ClassNode vcn = new ClassNode(ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        checkUniqueMembers(vcn);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0
                    || m.instructions == null
                    || m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, m);
        }
    }
}
"""

SYNTHETIC_GEN_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public final class GenSyntheticFtbJar implements Opcodes {
    static final String PKG_MGR = "dev/ftb/mods/ftblibrary/config/manager/";
    static final String CONFIG_MANAGER = PKG_MGR + "ConfigManager";
    static final String TRACKED_CONFIG = CONFIG_MANAGER + "$TrackedConfig";
    static final String CONFIG_MANAGER_CLIENT = PKG_MGR + "ConfigManagerClient";
    static final String SIDEBAR_MANAGER = "dev/ftb/mods/ftblibrary/sidebar/SidebarButtonManager";

    public static void main(String[] args) throws Exception {
        Path outDir = Path.of(args[0]);
        write(outDir, CONFIG_MANAGER + ".class", buildConfigManager());
        write(outDir, CONFIG_MANAGER_CLIENT + ".class", buildConfigManagerClient());
        write(outDir, SIDEBAR_MANAGER + ".class", buildSidebarManager());
    }

    static void write(Path root, String rel, byte[] data) throws Exception {
        Path p = root.resolve(rel);
        Files.createDirectories(p.getParent());
        Files.write(p, data);
    }

    static byte[] buildConfigManager() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, CONFIG_MANAGER, null, "java/lang/Object", null);
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + CONFIG_MANAGER + ";", null, null).visitEnd();
        cw.visitField(ACC_FINAL, "pendingClient", "Ljava/util/Map;", null, null).visitEnd();
        cw.visitField(ACC_FINAL, "pendingServer", "Ljava/util/Map;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "trackedConfigs", "Ljava/util/Map;", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "getInstance", "()L" + CONFIG_MANAGER + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, CONFIG_MANAGER, "INSTANCE", "L" + CONFIG_MANAGER + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(0, "findAndLoad", "(Ljava/lang/String;L" + TRACKED_CONFIG + ";Ljava/util/function/Function;)V", null, null);
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "save", "(Ljava/lang/String;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CONFIG_MANAGER, "trackedConfigs", "Ljava/util/Map;");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        mv.visitInsn(POP);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildConfigManagerClient() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_SUPER, CONFIG_MANAGER_CLIENT, null, "java/lang/Object", null);

        Handle bsm = new Handle(
            H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            H_INVOKESTATIC,
            CONFIG_MANAGER_CLIENT,
            "lambda$onClientStarted$0",
            "(L" + CONFIG_MANAGER + ";Ljava/lang/String;L" + TRACKED_CONFIG + ";)V",
            false
        );

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "onClientStarted", "(Lnet/minecraft/client/Minecraft;)V", null, null);
        mv.visitCode();
        mv.visitMethodInsn(INVOKESTATIC, CONFIG_MANAGER, "getInstance", "()L" + CONFIG_MANAGER + ";", false);
        mv.visitVarInsn(ASTORE, 1);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETFIELD, CONFIG_MANAGER, "pendingClient", "Ljava/util/Map;");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitInvokeDynamicInsn(
            "accept",
            "(L" + CONFIG_MANAGER + ";)Ljava/util/function/BiConsumer;",
            bsm,
            Type.getType("(Ljava/lang/Object;Ljava/lang/Object;)V"),
            impl,
            Type.getType("(Ljava/lang/String;L" + TRACKED_CONFIG + ";)V")
        );
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "forEach", "(Ljava/util/function/BiConsumer;)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            "lambda$onClientStarted$0",
            "(L" + CONFIG_MANAGER + ";Ljava/lang/String;L" + TRACKED_CONFIG + ";)V",
            null,
            null
        );
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildSidebarManager() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_SUPER, SIDEBAR_MANAGER, null, "java/lang/Object", null);

        MethodVisitor mv = cw.visitMethod(
            ACC_PROTECTED,
            "apply",
            "(Ljava/util/Map;Lnet/minecraft/server/packs/resources/ResourceManager;"
            + "Lnet/minecraft/util/profiling/ProfilerFiller;)V",
            null,
            null
        );
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


def compile_java(work_dir: Path, asm_cp: str, name: str, source: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = work_dir / f"{name}.java"
    src.write_text(source, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-proc:none", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed for {name}:\n{res.stdout}\n{res.stderr}")
    return java, f"{work_dir}{os.pathsep}{asm_cp}"


def is_ftb_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            return all(req in names for req in REQUIRED_CLASSES)
    except zipfile.BadZipFile:
        return False


def collect_targets(raw_paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            if is_ftb_jar(c):
                seen.add(rc)
                found.append(c)
    return found


def strip_manifest_digests(raw: bytes) -> bytes:
    lines = raw.decode("utf-8", errors="replace").splitlines()
    out: list[str] = []
    skip_section = False
    for line in lines:
        if line == "":
            if not skip_section:
                out.append("")
            skip_section = False
            continue
        if line.startswith("Name: "):
            skip_section = True
            continue
        if skip_section:
            continue
        upper = line.upper()
        if any(
            upper.startswith(p)
            for p in ("SHA-256-DIGEST:", "SHA-384-DIGEST:", "SHA-512-DIGEST:", "SHA1-DIGEST:", "MD5-DIGEST:")
        ):
            continue
        out.append(line)
    text = "\r\n".join(out).rstrip("\r\n") + "\r\n\r\n"
    return text.encode("utf-8")


def process_jar(jar_path: Path, apply: bool, java: str, cp: str, work_dir: Path) -> int:
    in_dir = work_dir / f"in_{abs(hash(str(jar_path))) % 1000000}"
    out_dir = work_dir / f"out_{abs(hash(str(jar_path))) % 1000000}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    has_sigs = False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in names:
            if is_signature_entry(n):
                has_sigs = True
        for rel in (*REQUIRED_CLASSES, CLS_LOCAL_DIR_RESOLVER):
            if rel in names:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-XX:AOTMode=off", "-cp", cp, "PatchFtbClientConfigRace", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.returncode == 1 and not apply:
        print(f"UNPATCHED: {jar_path} ({res.stdout.strip()})")
        return 1
    if res.returncode != 0:
        raise RuntimeError(f"PatchFtbClientConfigRace({mode}) failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    if not apply:
        print(f"PATCHED: {jar_path}")
        return 0

    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()

    if not replacements and not has_sigs:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".ftb_cfg_race_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.pop(info.filename, None)
                if data is None:
                    data = zin.read(info.filename)
                if has_sigs and info.filename == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                fn_low = info.filename.lower()
                if (fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")) and fn_low.endswith(".jar"):
                    info_copy = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    info_copy.compress_type = zipfile.ZIP_STORED
                    info_copy.external_attr = info.external_attr
                    info_copy.create_system = info.create_system
                    info_copy.comment = info.comment
                    write_zip_entry(zout, info_copy, data)
                else:
                    write_zip_entry(zout, info, data)

            for rel in sorted(replacements):
                zi = zipfile.ZipInfo(rel, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, replacements[rel])

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        print(f"APPLIED: {jar_path} ({res.stdout.strip()})")
        return 0
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def inspect_jar_invariants(jar_path: Path) -> tuple[str | None, int, int, int, int]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        infos = zf.infolist()
        names = [i.filename for i in infos]
        dups = len(names) - len(set(names))
        sigs = sum(1 for n in names if is_signature_entry(n))
        bad_jij = sum(
            1
            for i in infos
            if (i.filename.lower().startswith("meta-inf/jarjar/") or i.filename.lower().startswith("meta-inf/jars/"))
            and i.filename.lower().endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        )
        max_major = 0
        for i in infos:
            if i.filename.endswith(".class") and not i.filename.startswith("META-INF/versions/"):
                hdr = zf.read(i.filename)[:8]
                if len(hdr) >= 8:
                    maj = struct.unpack(">H", hdr[6:8])[0]
                    if maj > max_major:
                        max_major = maj
    return bad, dups, sigs, bad_jij, max_major


def run_self_test(asm_dir: str | None, real_jar: Path | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="ftb_cfg_race_selftest_") as td:
        tmp = Path(td)
        java, cp = compile_java(tmp, asm_cp, "PatchFtbClientConfigRace", JAVA_PATCHER_SRC)

        if real_jar is not None:
            src_jar = real_jar
            label = real_jar.name
        else:
            label = "synthetic"
            _, gen_cp = compile_java(tmp, asm_cp, "GenSyntheticFtbJar", SYNTHETIC_GEN_SRC)
            gen_dir = tmp / "synth_classes"
            gen_dir.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(
                [java, "-XX:AOTMode=off", "-cp", gen_cp, "GenSyntheticFtbJar", str(gen_dir)],
                capture_output=True,
                text=True,
            )
            if r.returncode != 0:
                raise RuntimeError(f"GenSyntheticFtbJar failed:\n{r.stdout}\n{r.stderr}")
            src_jar = tmp / "FTB-Suite-26.4.jar"
            with zipfile.ZipFile(src_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo("META-INF/MANIFEST.MF", FIXED_DT), "Manifest-Version: 1.0\r\n\r\n")
                jij = zipfile.ZipInfo("META-INF/jarjar/nested.jar", FIXED_DT)
                jij.compress_type = zipfile.ZIP_STORED
                zf.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
                for p in sorted(gen_dir.rglob("*.class")):
                    rel = p.relative_to(gen_dir).as_posix()
                    zi = zipfile.ZipInfo(rel, FIXED_DT)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zf.writestr(zi, p.read_bytes())

        c1 = tmp / "copy1.jar"
        c2 = tmp / "copy2.jar"
        shutil.copy2(src_jar, c1)
        shutil.copy2(src_jar, c2)

        pre = process_jar(c1, False, java, cp, tmp)
        a1 = process_jar(c1, True, java, cp, tmp)
        a2 = process_jar(c2, True, java, cp, tmp)
        h1 = sha256_file(c1)
        h2 = sha256_file(c2)
        post = process_jar(c1, False, java, cp, tmp)
        a3 = process_jar(c1, True, java, cp, tmp)
        h3 = sha256_file(c1)

        neg = tmp / "empty.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_rc = 0 if collect_targets([str(neg)]) else 2

        bad, dups, sigs, bad_jij, max_major = inspect_jar_invariants(c1)
        det = h1 == h2
        idem = a1 == 0 and a2 == 0 and post == 0 and a3 == 0 and h1 == h3
        ok = (
            pre == 1
            and post == 0
            and idem
            and det
            and neg_rc == 2
            and bad is None
            and dups == 0
            and sigs == 0
            and bad_jij == 0
            and max_major <= 69
        )
        print(
            f"SELFTEST({label}): pre={pre} post={post} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} bad_zip={bad} dups={dups} sigs={sigs} "
            f"bad_jij={bad_jij} max_major={max_major} sha={h1[:16]}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("targets", nargs="*", help="FTB-Suite jar(s) or mods directory")
    ap.add_argument("--jar", type=Path, default=None, help="Optional real FTB-Suite jar for --self-test")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    try:
        if args.self_test:
            selftest_jar = args.jar or (Path(args.targets[0]) if args.targets else None)
            return run_self_test(args.asm_dir, selftest_jar)
        if not args.targets:
            ap.error("--check and --apply require at least one jar or directory target")
        targets = collect_targets(args.targets)
        if not targets:
            print(f"ERROR: No FTB-Suite JARs found in {args.targets}", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="ftb_cfg_race_") as td:
            tmp = Path(td)
            java, cp = compile_java(tmp, asm_cp, "PatchFtbClientConfigRace", JAVA_PATCHER_SRC)
            rc = 0
            for jar in targets:
                r = process_jar(jar, args.apply, java, cp, tmp)
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
