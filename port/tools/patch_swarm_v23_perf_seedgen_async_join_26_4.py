#!/usr/bin/env python3
"""
v23 World-Join Performance Optimization patcher for DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar (MC 26.4).

Eliminates the ~2.0 second synchronous Render-thread freeze during multiplayer world join
(`Seed Renderer read this game's worldgen data in 1991 ms` + `34 ms` fingerprint):

- Root cause: `SeedGenNeoForge$Client.onJoin(ClientPlayerNetworkEvent.LoggingIn)` calls
  `mobius.seedrenderer.net.SeedSharing.tellServerWhatWeHave()` synchronously on the Render
  thread. That method calls `ClientWorldgen.get()` (reading 447 biomes, 28 world types, and
  34 dimensions from disk via `RegistryDataLoader`), `terrainModsOf(...)`, `fingerprintOf(...)`,
  and `dataPackNames()` before sending `SeedShare$ClientMods` to the server.
- Fix:
  1. Widens `SeedSharing.terrainModsOf(RegistryAccess)` from private to package-private so a
     same-package helper can call it cleanly.
  2. Adds `mobius.seedrenderer.net.OalgoSeedSharingAsync` (`implements Runnable`) which runs
     `ClientWorldgen.get()`, `terrainModsOf(...)`, `fingerprintOf(...)`, `dataPackNames()`,
     and `definitionsAreVanilla()` on a daemon worker thread (`SeedRenderer-WorldgenInit`,
     guarded by an `AtomicBoolean` in-flight flag), then dispatches `sendClientMods(...)` and
     `SeedSharing.say(...)` back onto the Render thread via `Minecraft.getInstance().execute(...)`
     (verifying `mc.getConnection() != null && !mc.hasSingleplayerServer()`).
  3. Replaces `SeedSharing.tellServerWhatWeHave()` with the fast synchronous guards
     (`serverGeneration`, `!hasSingleplayerServer()`, `serverHasSeedGen()`) followed by
     `OalgoSeedSharingAsync.startAsync(hasSeedGen)`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchSeedGenAsyncJoin {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS = "mobius/seedrenderer/net/SeedSharing.class";
    private static final String HELPER_CLASS = "mobius/seedrenderer/net/OalgoSeedSharingAsync.class";
    private static final String SEED_SHARING = "mobius/seedrenderer/net/SeedSharing";
    private static final String HELPER = "mobius/seedrenderer/net/OalgoSeedSharingAsync";
    private static final String CLIENT_WG = "mobius/seedrenderer/dh/ClientWorldgen";
    private static final String CONFIG = "mobius/seedrenderer/config/SeedGenConfig";
    private static final String SERVICES = "mobius/seedrenderer/platform/Services";
    private static final String PLATFORM = "mobius/seedrenderer/platform/Platform";
    private static final String CLIENT_MODS = "mobius/seedrenderer/net/SeedShare$ClientMods";
    private static final String MANUAL_SEED = "mobius/seedrenderer/net/ManualSeed";
    private static final String SEED_RENDERER = "mobius/seedrenderer/SeedRenderer";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String REG_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    private static final String LOGGER = "org/slf4j/Logger";
    private static final String ATOMIC_BOOL = "java/util/concurrent/atomic/AtomicBoolean";
    private static final String LIST = "java/util/List";
    private static final String STRING = "java/lang/String";
    private static final String OBJ = "java/lang/Object";
    private static final String THREAD = "java/lang/Thread";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] buildHelperClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = OBJ;
        cn.interfaces = List.of("java/lang/Runnable");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "IN_FLIGHT", "L" + ATOMIC_BOOL + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "mode", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "hasSeedGen", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "mods", "L" + LIST + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "fp", "L" + STRING + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "packs", "L" + LIST + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "fellBack", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "msg", "L" + STRING + ";", null, null));

        // <clinit>
        {
            MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            InsnList il = clinit.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_BOOL));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_BOOL, "<init>", "(Z)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "IN_FLIGHT", "L" + ATOMIC_BOOL + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }

        // Constructor mode 0: (Z)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "(Z)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mode", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "hasSeedGen", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mods", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "fp", "L" + STRING + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "packs", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "fellBack", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "msg", "L" + STRING + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Constructor mode 1: (Ljava/util/List;Ljava/lang/String;Ljava/util/List;Z)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>",
                    "(L" + LIST + ";L" + STRING + ";L" + LIST + ";Z)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mode", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "hasSeedGen", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mods", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "fp", "L" + STRING + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "packs", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "fellBack", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "msg", "L" + STRING + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Constructor mode 2: (Ljava/lang/String;)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "(L" + STRING + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mode", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "hasSeedGen", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mods", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "fp", "L" + STRING + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "packs", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "fellBack", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "msg", "L" + STRING + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static void startAsync(boolean hasSeedGen)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "startAsync", "(Z)V", null, null);
            InsnList il = m.instructions;
            LabelNode lGo = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "IN_FLIGHT", "L" + ATOMIC_BOOL + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_BOOL, "compareAndSet", "(ZZ)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lGo));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lGo);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, THREAD));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>", "(Z)V", false));
            il.add(new LdcInsnNode("SeedRenderer-WorldgenInit"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD, "<init>", "(Ljava/lang/Runnable;Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "setDaemon", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "start", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public void run()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lMode1 = new LabelNode();
            LabelNode lMode2 = new LabelNode();
            LabelNode lTry0Start = new LabelNode();
            LabelNode lTry0End = new LabelNode();
            LabelNode lNoSeedGen = new LabelNode();
            LabelNode lVanilla = new LabelNode();
            LabelNode lCatch0 = new LabelNode();
            LabelNode lFinally0 = new LabelNode();
            LabelNode lDone0 = new LabelNode();

            LabelNode lTry1Start = new LabelNode();
            LabelNode lTry1End = new LabelNode();
            LabelNode lModsNonEmpty = new LabelNode();
            LabelNode lModsDone = new LabelNode();
            LabelNode lPacksNonEmpty = new LabelNode();
            LabelNode lPacksDone = new LabelNode();
            LabelNode lCatch1 = new LabelNode();
            LabelNode lDone1 = new LabelNode();

            // Dispatch on this.mode
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mode", "I"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lMode1));

            // ===== MODE 0: background worker thread =====
            il.add(lTry0Start);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "hasSeedGen", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNoSeedGen));

            // hasSeedGen == true:
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_WG, "get", "()L" + REG_FROZEN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEED_SHARING, "terrainModsOf", "(L" + REG_ACCESS + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEED_SHARING, "fingerprintOf", "(L" + REG_ACCESS + ";)L" + STRING + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_WG, "dataPackNames", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_WG, "fellBack", "()Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>",
                    "(L" + LIST + ";L" + STRING + ";L" + LIST + ";Z)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lTry0End));

            // hasSeedGen == false (offerToDrawItAnyway off-thread):
            il.add(lNoSeedGen);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MANUAL_SEED, "given", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTry0End));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEED_SHARING, "definitionsAreVanilla", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lVanilla));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Seed Renderer: this server does not have SeedGen, and this game's worldgen is not vanilla, so its terrain is left to Distant Horizons"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(L" + STRING + ";)V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lTry0End));

            il.add(lVanilla);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("This server does not have SeedGen, so Distant Horizons will download its terrain as usual. SeedGen can draw it here instead if you know the world's seed: /seedgen serverseed <seed>. Vanilla terrain only for now."));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>", "(L" + STRING + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));

            il.add(lTry0End);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDone0));

            // catch (RuntimeException | LinkageError)
            il.add(lCatch0);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Seed Renderer could not tell the server what it has: {}"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()L" + STRING + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "warn", "(L" + STRING + ";L" + OBJ + ";)V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDone0));

            // finally (Throwable)
            il.add(lFinally0);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "IN_FLIGHT", "L" + ATOMIC_BOOL + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lDone0);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "IN_FLIGHT", "L" + ATOMIC_BOOL + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // ===== MODE 1: Render thread sendClientMods =====
            il.add(lMode1);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mode", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMode2));

            il.add(lTry1Start);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "getConnection", "()Lnet/minecraft/client/multiplayer/ClientPacketListener;", false));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "hasSingleplayerServer", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone1));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SERVICES, "platform", "()L" + PLATFORM + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, CLIENT_MODS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mods", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "fp", "L" + STRING + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "packs", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CLIENT_MODS, "<init>",
                    "(L" + LIST + ";L" + STRING + ";L" + LIST + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLATFORM, "sendClientMods",
                    "(L" + CLIENT_MODS + ";)V", true));

            // Object[] logArgs = new Object[3]
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, OBJ));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // logArgs[0] = mods.isEmpty() ? "none, vanilla" : mods
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mods", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lModsNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new LdcInsnNode("none, vanilla"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new JumpInsnNode(Opcodes.GOTO, lModsDone));
            il.add(lModsNonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{HELPER, MC, "[Ljava/lang/Object;"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mods", "L" + LIST + ";"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(lModsDone);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{HELPER, MC, "[Ljava/lang/Object;"}, 0, new Object[0]));

            // logArgs[1] = packs.isEmpty() ? "none" : packs
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "packs", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lPacksNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new LdcInsnNode("none"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new JumpInsnNode(Opcodes.GOTO, lPacksDone));
            il.add(lPacksNonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{HELPER, MC, "[Ljava/lang/Object;"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "packs", "L" + LIST + ";"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(lPacksDone);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{HELPER, MC, "[Ljava/lang/Object;"}, 0, new Object[0]));

            // logArgs[2] = fp
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "fp", "L" + STRING + ";"));
            il.add(new InsnNode(Opcodes.AASTORE));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Seed Renderer told the server its terrain mods here: {}, data packs {} (worldgen {})"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(L" + STRING + ";[L" + OBJ + ";)V", true));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "fellBack", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lTry1End));
            il.add(new LdcInsnNode("SeedGen could not read the worldgen data of the mods installed here, so it is working from vanilla's. Distant terrain will be wrong on a modded server. The log says which mod's data would not read."));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEED_SHARING, "say", "(L" + STRING + ";)V", false));

            il.add(lTry1End);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDone1));

            il.add(lCatch1);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SEED_RENDERER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Seed Renderer could not tell the server what it has: {}"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()L" + STRING + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "warn", "(L" + STRING + ";L" + OBJ + ";)V", true));

            il.add(lDone1);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            // ===== MODE 2: Render thread say(msg) =====
            il.add(lMode2);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "getConnection", "()Lnet/minecraft/client/multiplayer/ClientPacketListener;", false));
            LabelNode lRet2 = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "hasSingleplayerServer", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "msg", "L" + STRING + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SEED_SHARING, "say", "(L" + STRING + ";)V", false));
            il.add(lRet2);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{HELPER, MC}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            m.tryCatchBlocks = new ArrayList<>();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry0Start, lTry0End, lCatch0, "java/lang/RuntimeException"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry0Start, lTry0End, lCatch0, "java/lang/LinkageError"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry0Start, lTry0End, lFinally0, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lCatch0, lFinally0, lFinally0, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry1Start, lTry1End, lCatch1, "java/lang/RuntimeException"));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTry1Start, lTry1End, lCatch1, "java/lang/LinkageError"));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    private static byte[] patchSeedSharing(byte[] raw, boolean hasHelperEntry, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode tell = findMethod(cn, "tellServerWhatWeHave", "()V");
        if (tell == null) {
            throw new IllegalStateException("Missing SeedSharing.tellServerWhatWeHave()V");
        }
        MethodNode terrainMods = findMethod(cn, "terrainModsOf", "(L" + REG_ACCESS + ";)L" + LIST + ";");
        if (terrainMods == null) {
            throw new IllegalStateException("Missing SeedSharing.terrainModsOf(RegistryAccess)List");
        }

        boolean alreadyPatched = hasHelperEntry
                && (terrainMods.access & Opcodes.ACC_PRIVATE) == 0
                && hasMethodCall(tell, HELPER, "startAsync");
        if (alreadyPatched) {
            return null;
        }

        boolean expected = hasMethodCall(tell, CLIENT_WG, "get")
                || hasMethodCall(tell, HELPER, "startAsync");
        if (!expected) {
            throw new IllegalStateException("Unexpected bytecode in SeedSharing.tellServerWhatWeHave()");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: SeedSharing.tellServerWhatWeHave");
        }

        // Widen terrainModsOf to package-private so OalgoSeedSharingAsync in the same package can call it
        terrainMods.access &= ~Opcodes.ACC_PRIVATE;

        // Replace tellServerWhatWeHave() with fast Render-thread guards + OalgoSeedSharingAsync.startAsync(hasSeedGen)
        InsnList insns = new InsnList();
        LabelNode lCheckSp = new LabelNode();
        LabelNode lStart = new LabelNode();

        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONFIG, "get", "()L" + CONFIG + ";", false));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CONFIG, "serverGeneration", "Z"));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lCheckSp));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lCheckSp);
        insns.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "hasSingleplayerServer", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lStart));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lStart);
        insns.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SERVICES, "platform", "()L" + PLATFORM + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLATFORM, "serverHasSeedGen", "()Z", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "startAsync", "(Z)V", false));
        insns.add(new InsnNode(Opcodes.RETURN));

        tell.instructions = insns;
        tell.tryCatchBlocks = new ArrayList<>();
        tell.localVariables = null;

        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
            if (!entries.containsKey(e.getKey())) {
                entries.put(e.getKey(), e.getValue());
                storedFlags.put(e.getKey(), Boolean.FALSE);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_seedgen_async_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchSeedGenAsyncJoin <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] raw;
        boolean hasHelperEntry;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(TARGET_CLASS);
            if (ze == null) {
                System.err.println("ERROR: Missing " + TARGET_CLASS + " in " + jarPath);
                System.exit(2);
                return;
            }
            hasHelperEntry = zf.getEntry(HELPER_CLASS) != null;
            try (InputStream is = zf.getInputStream(ze)) {
                raw = readAll(is);
            }
        }

        byte[] patched;
        try {
            patched = patchSeedSharing(raw, hasHelperEntry, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [seedgen-async-join]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patched == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        byte[] helperBytes = buildHelperClass();
        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(TARGET_CLASS, patched);
        replacements.put(HELPER_CLASS, helperBytes);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + TARGET_CLASS + " + " + HELPER_CLASS + ")");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 world-join patcher: move SeedSharing.tellServerWhatWeHave() off the Render thread."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or DistantHorizonsSeedGen JAR to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or DistantHorizonsSeedGen JAR to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_seedgen_async_") as td:
        src = Path(td) / "PatchSeedGenAsyncJoin.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchSeedGenAsyncJoin", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
