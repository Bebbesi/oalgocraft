#!/usr/bin/env python3
"""
v23 World-Join Performance Optimization patcher for JEI-Suite-26.4.jar (MC 26.4).

Eliminates the ~16.03 second synchronous Render-thread stall during World Join / 'Loading terrain...'
(`Starting JEI took 16.03 seconds`) AND the subsequent login-time runtime-ingredient thrash
(`oalgocraft` removing 57,508 stacks + Supplementaries/IE/EasyMobFarm add/remove cycles):

- Root cause: `mezz.jei.neoforge.startup.StartEventObserver.startIfReady()` synchronously invokes
  `JeiStarter.start()` inside `ClientPlayerNetworkEvent.LoggingIn` / `RecipesReceivedEvent` while
  the player is still on `Loading terrain...`, before server configs and age rules finish syncing.
- Fix (`mezz.jei.neoforge.startup.StartEventObserver`):
  1. Adds `private boolean oalgo$deferredStart` (cleared in `clearObservedStartEvents()`).
  2. In `startIfReady()`: if the player is not currently in an `AbstractContainerScreen`, sets
     `oalgo$deferredStart = true` and logs an INFO message instead of blocking world join for 16s.
  3. In `lambda$register$2(ScreenEvent$Init$Pre)` (JEI's existing `AbstractContainerScreen` hook):
     when `oalgo$deferredStart` is true, clears it, logs INFO `"Starting JEI on first container
     screen open..."`, and calls `transitionState(JEI_STARTED)` cleanly (no ERROR log).
  4. In `restart()` (triggered on `/reload` or `F3+T` resource reload): if no container screen is
     currently open, transitions to `LISTENING` and sets `oalgo$deferredStart = true` so background
     reloads do not freeze gameplay either.

Preserves all prior JEI-Suite-26.4.jar patchers (`#367` v21 speed/memory, JER, JEED, etc.).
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

TARGET_JAR = "JEI-Suite-26.4.jar"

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

public final class PatchJeiDeferredStart {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS = "mezz/jei/neoforge/startup/StartEventObserver.class";
    private static final String OWNER = "mezz/jei/neoforge/startup/StartEventObserver";
    private static final String STATE = "mezz/jei/neoforge/startup/StartEventObserver$State";
    private static final String STATE_DESC = "L" + STATE + ";";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String GUI = "net/minecraft/client/gui/Gui";
    private static final String SCREEN = "net/minecraft/client/gui/screens/Screen";
    private static final String CONTAINER_SCREEN = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    private static final String SCREEN_INIT_PRE = "net/neoforged/neoforge/client/event/ScreenEvent$Init$Pre";
    private static final String LOGGER = "org/apache/logging/log4j/Logger";
    private static final String DEFERRED_FIELD = "oalgo$deferredStart";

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

    private static MethodNode findScreenInitLambda(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.desc.equals("(L" + SCREEN_INIT_PRE + ";)V")) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasFieldRef(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.owner.equals(owner) && fin.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchStartEventObserver(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode startIfReady = findMethod(cn, "startIfReady", "()V");
        MethodNode restart = findMethod(cn, "restart", "()V");
        MethodNode clearEvents = findMethod(cn, "clearObservedStartEvents", "()V");
        MethodNode onScreenInit = findScreenInitLambda(cn);
        if (startIfReady == null || restart == null || clearEvents == null || onScreenInit == null) {
            throw new IllegalStateException("Missing expected StartEventObserver methods");
        }

        boolean alreadyPatched = hasField(cn, DEFERRED_FIELD)
                && hasFieldRef(startIfReady, OWNER, DEFERRED_FIELD)
                && hasFieldRef(restart, OWNER, DEFERRED_FIELD)
                && hasFieldRef(clearEvents, OWNER, DEFERRED_FIELD)
                && hasFieldRef(onScreenInit, OWNER, DEFERRED_FIELD);
        if (alreadyPatched) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: StartEventObserver deferred startup");
        }

        if (!hasField(cn, DEFERRED_FIELD)) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, DEFERRED_FIELD, "Z", null, null));
        }

        // 1. clearObservedStartEvents(): also clear oalgo$deferredStart = false
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "observedLogin", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "observedRecipeSync", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new InsnNode(Opcodes.RETURN));
            clearEvents.instructions = il;
            clearEvents.tryCatchBlocks = new ArrayList<>();
            clearEvents.localVariables = null;
        }

        // 2. startIfReady(): defer unless AbstractContainerScreen is already open
        {
            InsnList il = new InsnList();
            LabelNode lRet = new LabelNode();
            LabelNode lCheckRecipes = new LabelNode();
            LabelNode lReady = new LabelNode();
            LabelNode lDefer = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "state", STATE_DESC));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "LISTENING", STATE_DESC));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "observedLogin", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(lCheckRecipes);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "shouldWaitForRecipes", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lReady));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "observedRecipeSync", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(lReady);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDefer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDefer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "screen", "()L" + SCREEN + ";", false));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_SCREEN));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDefer));

            // Already in a container screen -> start immediately
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // Defer until first container screen open
            il.add(lDefer);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, MC}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("JEI startup deferred until first container screen open"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(Ljava/lang/String;)V", true));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            startIfReady.instructions = il;
            startIfReady.tryCatchBlocks = new ArrayList<>();
            startIfReady.localVariables = null;
        }

        // 3. restart(): stop JEI, and defer restart unless currently in an AbstractContainerScreen
        {
            InsnList il = new InsnList();
            LabelNode lProceed = new LabelNode();
            LabelNode lDefer = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "state", STATE_DESC));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lProceed));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lProceed);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OWNER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "LISTENING", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "transitionState", "(" + STATE_DESC + ")V", false));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDefer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDefer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "screen", "()L" + SCREEN + ";", false));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_SCREEN));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDefer));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lDefer);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, MC}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("JEI restart deferred until next container screen open"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(Ljava/lang/String;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            restart.instructions = il;
            restart.tryCatchBlocks = new ArrayList<>();
            restart.localVariables = null;
        }

        // 4. onScreenInit (lambda$register$2): handle oalgo$deferredStart cleanly with INFO log
        {
            InsnList il = new InsnList();
            LabelNode lRet = new LabelNode();
            LabelNode lFallbackError = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "state", STATE_DESC));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCREEN_INIT_PRE, "getScreen", "()L" + SCREEN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCREEN, "getMinecraft", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_SCREEN));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFallbackError));

            // Clean deferred start
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, DEFERRED_FIELD, "Z"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Starting JEI on first container screen open..."));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(Ljava/lang/String;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // Original fallback if start events truly failed
            il.add(lFallbackError);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{OWNER, SCREEN_INIT_PRE, SCREEN, MC}, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("A Screen is opening but JEI hasn't started yet.\nNormally, JEI is started after these events have fired: {}.\nSomething has caused one or more of these events to fail, so JEI is starting very late.\nMissing events: {}"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getRequiredStartEventsString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getMissingStartEventsString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "LISTENING", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "transitionState", "(" + STATE_DESC + ")V", false));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, SCREEN_INIT_PRE}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            onScreenInit.instructions = il;
            onScreenInit.tryCatchBlocks = new ArrayList<>();
            onScreenInit.localVariables = null;
        }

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
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_jei_deferred_", ".jar");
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
            System.err.println("Usage: PatchJeiDeferredStart <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(TARGET_CLASS);
            if (ze == null) {
                System.err.println("ERROR: Missing " + TARGET_CLASS + " in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze)) {
                raw = readAll(is);
            }
        }

        byte[] patched;
        try {
            patched = patchStartEventObserver(raw, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [jei-deferred-start]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patched == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(TARGET_CLASS, patched);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + TARGET_CLASS + ")");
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
        description="v23 world-join patcher: defer JEI startup out of login until first container screen open."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or JEI-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or JEI-Suite-26.4.jar to verify.")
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

    with tempfile.TemporaryDirectory(prefix="v23_jei_deferred_") as td:
        src = Path(td) / "PatchJeiDeferredStart.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchJeiDeferredStart", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
