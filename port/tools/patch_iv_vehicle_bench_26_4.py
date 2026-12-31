#!/usr/bin/env python3
"""MC 26.4 / NeoForge 26.4.0.32-beta Immersive Vehicles Vehicle Bench fix patcher.

Targets Immersive Vehicles fused inside `Immersive-Suite-26.4.jar`.

Fixes two independent MC 26.4 RenderPearl / Gnetum regressions:

1. Invisible Vehicle Bench (and all opaque IV decors/vehicles):
   - With `general.forceRenderLastSolid = false`, `LevelRendererMixin.inject_renderLevelBlended`
     skipped `InterfaceRender.doRenderCall(false, partialTick)`, so opaque IV geometry only
     ran inside `InterfaceRender$1.submit(...)` during `LevelRenderer.submitFeatures` (before
     `FrameGraphBuilder.execute()`). The main pass then cleared both color and depth of
     `mainRenderTarget()`, wiping out every opaque IV draw.
   - Fix:
     * `mcinterface261/mixin/client/LevelRendererMixin.class` (`inject_renderLevelBlended`):
       replace `Boolean.booleanValue()Z` on `forceRenderLastSolid.value` with `POP; ICONST_1`
       so opaque `doRenderCall(false, partialTick)` always runs at `LevelRenderer.render` `TAIL`
       (after main pass clear, before `FogMode.NONE`, keeping the existing `FrameNode` intact).
     * `mcinterface261/InterfaceRender$1.class` (`submit(ForwarderRenderState, PoseStack,
       SubmitNodeCollector, CameraRenderState)V`): replace body with `RETURN` to eliminate
       wasted pre-clear immediate draws and deferred buffer ring churn.

2. Flickering Vehicle Bench UI (Gnetum multi-pass HUD skipping):
   - `BuilderGUI` did not override `extractRenderState(GuiGraphicsExtractor)V`, so all
     `AGUIBase.activeGUIs` rendered only from `InterfaceEventsEntityRendering` HUD events
     (`onIVRenderOverlayPost` / `onIVRenderGuiPost`). Gnetum gates both behind sleep/alternate
     passes, leaving `InterfaceRender.pendingGUIRender == false` on skipped frames.
   - Fix:
     * `mcinterface261/InterfaceEventsEntityRendering.class`:
       - Widen `renderMTSGui(GuiGraphicsExtractor, float)` from `private static` to
         `public static` (leaving `bci 0` `activeGUIs.isEmpty()` guard intact for
         `patch_swarm_v23_iv_idle_hud_26_4.py`).
       - Guard `HEAD` of `onIVRenderOverlayPost` and `onIVRenderGuiPost` to return early
         when `Minecraft.getInstance().gui.screen() instanceof BuilderGUI` (explicit
         `F_SAME` `FrameNode`).
     * `mcinterface261/BuilderGUI.class`:
       - Add `public void extractRenderState(GuiGraphicsExtractor)` calling
         `super.extractRenderState(g)` then
         `InterfaceEventsEntityRendering.renderMTSGui(g, g.deltaTracker().getGameTimeDeltaPartialTick(false))`
         so the screen renders every frame outside Gnetum's HUD wrapper.
     * `mcinterface261/InterfaceRender.class` (`renderGUI`):
       - Clear `stacksToRender` immediately after `oalgo$clearPendingGuiBatches()` so queued
         item icons can never duplicate if `renderGUI` executes twice in one frame (leaving
         `bci 0` and `oalgo$clearPendingGuiBatches()` intact for `v23` and `p3p`).
     * `mcinterface261/InterfaceClient.class` (`setActiveGUI`):
       - Replace `Minecraft.setScreenAndShow(new BuilderGUI(gui))` with
         `Minecraft.getInstance().gui.setScreen(new BuilderGUI(gui))` so MC 26.4 does not
         synchronously invoke `renderFrame(false)` -> `BuilderGUI.extractRenderState` inside
         `AGUIBase.<init>()` before subclass fields (e.g. `GUIPartBench.craftingItemIcons`)
         finish initializing.

Hard invariants:
  - `cr.accept(cn, 0)` and `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` only (never
    `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Explicit `FrameNode`s on every added branch.
  - Verifies every modified class with `CheckClassAdapter(..., true)`,
    `Analyzer<>(new BasicVerifier())`, class major <= 69 (Java 25), and unique
    `(name, desc)` fields and methods.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and manifest digest sections when present;
    preserves `ZIP_STORED` on directories, `META-INF/jarjar/*.jar`, and nested `*.jar`.
  - Atomic temp-file write and strict `--check` / idempotent `--apply` / `--self-test`.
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

from jar_tools import find_asm_paths, find_java_tools, is_signature_entry, sha256_file

TARGET_JAR_NAME = "Immersive-Suite-26.4.jar"
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")

TARGET_CLASSES = (
    "mcinterface261/mixin/client/LevelRendererMixin.class",
    "mcinterface261/InterfaceRender$1.class",
    "mcinterface261/InterfaceEventsEntityRendering.class",
    "mcinterface261/BuilderGUI.class",
    "mcinterface261/InterfaceRender.class",
    "mcinterface261/InterfaceClient.class",
)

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
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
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
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchIvVehicleBench {
    private static final int MAX_MAJOR = 69;

    private static final String CLS_LRM = "mcinterface261/mixin/client/LevelRendererMixin.class";
    private static final String CLS_FWD = "mcinterface261/InterfaceRender$1.class";
    private static final String CLS_EVT = "mcinterface261/InterfaceEventsEntityRendering.class";
    private static final String CLS_GUI = "mcinterface261/BuilderGUI.class";
    private static final String CLS_IR  = "mcinterface261/InterfaceRender.class";
    private static final String CLS_IC  = "mcinterface261/InterfaceClient.class";

    private static final String LRM_OWNER = "mcinterface261/mixin/client/LevelRendererMixin";
    private static final String FWD_OWNER = "mcinterface261/InterfaceRender$1";
    private static final String EVT_OWNER = "mcinterface261/InterfaceEventsEntityRendering";
    private static final String GUI_OWNER = "mcinterface261/BuilderGUI";
    private static final String IR_OWNER  = "mcinterface261/InterfaceRender";
    private static final String IC_OWNER  = "mcinterface261/InterfaceClient";
    private static final String AGUIBASE_DESC = "Lminecrafttransportsimulator/guis/components/AGUIBase;";

    private static final String MC_OWNER = "net/minecraft/client/Minecraft";
    private static final String GUI_MC_OWNER = "net/minecraft/client/gui/Gui";
    private static final String SCREEN_OWNER = "net/minecraft/client/gui/screens/Screen";
    private static final String GGE_OWNER = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String GGE_DESC = "L" + GGE_OWNER + ";";
    private static final String DT_OWNER = "net/minecraft/client/DeltaTracker";

    private static final String LRM_DESC =
        "(Lcom/mojang/blaze3d/resource/GraphicsResourceAllocator;Z"
            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;"
            + "Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;Z"
            + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    private static final String FWD_SUBMIT_DESC =
        "(Lmcinterface261/InterfaceRender$ForwarderRenderState;"
            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";

    private static final String OVERLAY_POST_DESC =
        "(Lnet/neoforged/neoforge/client/event/RenderHudLayerEvent$Post;)V";
    private static final String GUI_POST_DESC =
        "(Lnet/neoforged/neoforge/client/event/RenderHudEvent$Post;)V";
    private static final String RENDER_MTS_DESC = "(" + GGE_DESC + "F)V";
    private static final String RENDER_GUI_DESC = "(" + GGE_DESC + "IIIIFZ)V";
    private static final String EXTRACT_RS_DESC = "(" + GGE_DESC + ")V";

    private static final String CFG_SETTINGS = "minecrafttransportsimulator/systems/ConfigSystem";
    private static final String CFG_SETTINGS_DESC = "Lminecrafttransportsimulator/jsondefs/JSONConfigSettings;";
    private static final String CFG_GENERAL_OWNER = "minecrafttransportsimulator/jsondefs/JSONConfigSettings";
    private static final String CFG_GENERAL_DESC =
        "Lminecrafttransportsimulator/jsondefs/JSONConfigSettings$ConfigGeneral;";
    private static final String CFG_GEN_CLASS =
        "minecrafttransportsimulator/jsondefs/JSONConfigSettings$ConfigGeneral";
    private static final String CFG_ENTRY_OWNER = "minecrafttransportsimulator/jsondefs/JSONConfigEntry";
    private static final String CFG_ENTRY_DESC = "Lminecrafttransportsimulator/jsondefs/JSONConfigEntry;";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchIvVehicleBench <check|apply|verify-classes> <jar>");
            System.exit(2);
        }
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        if ("verify-classes".equals(mode)) {
            verifyTargetClasses(jarPath);
            System.out.println("VERIFY_CLASSES_OK " + jarPath.getFileName());
            return;
        }
        boolean apply;
        if ("apply".equals(mode)) {
            apply = true;
        } else if ("check".equals(mode)) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
            return;
        }

        int rc = processJar(jarPath, apply);
        System.exit(rc);
    }

    private static void verifyTargetClasses(Path jarPath) throws IOException {
        String[] entries = { CLS_LRM, CLS_FWD, CLS_EVT, CLS_GUI, CLS_IR, CLS_IC };
        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            for (String e : entries) {
                ZipEntry ze = zf.getEntry(e);
                if (ze == null) {
                    throw new IllegalStateException("Missing entry: " + e);
                }
                verifyClassBytes(readEntry(zf, ze), e);
            }
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int pending = 0;
        StringBuilder status = new StringBuilder();

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }

            pending += runOne(zf, CLS_LRM, apply, replacements, status, PatchIvVehicleBench::patchLevelRendererMixin);
            pending += runOne(zf, CLS_FWD, apply, replacements, status, PatchIvVehicleBench::patchForwarderSubmit);
            pending += runOne(zf, CLS_EVT, apply, replacements, status, PatchIvVehicleBench::patchEvents);
            pending += runOne(zf, CLS_GUI, apply, replacements, status, PatchIvVehicleBench::patchBuilderGui);
            pending += runOne(zf, CLS_IR,  apply, replacements, status, PatchIvVehicleBench::patchInterfaceRender);
            pending += runOne(zf, CLS_IC,  apply, replacements, status, PatchIvVehicleBench::patchInterfaceClient);
        }

        if (!apply) {
            if (pending == 0) {
                System.out.println("CHECK " + jarPath + ": APPLIED (" + status + ")");
                return 0;
            }
            System.out.println("CHECK " + jarPath + ": PENDING=" + pending + " (" + status + ")");
            return 1;
        }

        if (replacements.isEmpty() && !hasSignatures) {
            System.out.println("APPLY " + jarPath + ": ALREADY_APPLIED (" + status + ")");
            return 0;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".ivbench.tmp");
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
                    String low = name.toLowerCase(Locale.ROOT);
                    boolean forceStored = in.isDirectory()
                        || in.getMethod() == ZipEntry.STORED
                        || low.endsWith(".jar");
                    writeEntry(zos, in, data, forceStored);
                }
            }
            moveReplace(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }

        System.out.println("APPLY " + jarPath + ": PATCHED=" + replacements.size()
            + " sigsStripped=" + hasSignatures + " (" + status + ")");
        return 0;
    }

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] patch(byte[] raw, boolean apply, StringBuilder tag);
    }

    private static int runOne(
        ZipFile zf,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        StringBuilder status,
        ClassPatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            throw new IllegalStateException("MISSING_CLASS: " + entryName);
        }
        byte[] orig = readEntry(zf, ze);
        StringBuilder tag = new StringBuilder();
        byte[] updated = patcher.patch(orig, apply, tag);
        if (status.length() > 0) {
            status.append(" ");
        }
        status.append(tag);
        if (updated != null) {
            verifyClassBytes(updated, entryName);
            if (apply) {
                replacements.put(entryName, updated);
            }
            return 1;
        }
        if (!apply) {
            verifyClassBytes(orig, entryName);
        }
        return 0;
    }

    // --- 1. LevelRendererMixin.inject_renderLevelBlended ---
    // Replace Boolean.booleanValue()Z on forceRenderLastSolid.value with POP; ICONST_1
    private static byte[] patchLevelRendererMixin(byte[] raw, boolean apply, StringBuilder tag) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        MethodNode mn = findMethod(cn, "inject_renderLevelBlended", LRM_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing LevelRendererMixin.inject_renderLevelBlended");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        int patchedCount = 0;
        int unpatchedCount = 0;
        for (int i = 0; i + 7 < ops.size(); i++) {
            if (isField(ops.get(i), Opcodes.GETSTATIC, CFG_SETTINGS, "settings", CFG_SETTINGS_DESC)
                    && isField(ops.get(i + 1), Opcodes.GETFIELD, CFG_GENERAL_OWNER, "general", CFG_GENERAL_DESC)
                    && isField(ops.get(i + 2), Opcodes.GETFIELD, CFG_GEN_CLASS, "forceRenderLastSolid", CFG_ENTRY_DESC)
                    && isField(ops.get(i + 3), Opcodes.GETFIELD, CFG_ENTRY_OWNER, "value", "Ljava/lang/Object;")
                    && isType(ops.get(i + 4), Opcodes.CHECKCAST, "java/lang/Boolean")) {
                AbstractInsnNode n5 = ops.get(i + 5);
                AbstractInsnNode n6 = ops.get(i + 6);
                AbstractInsnNode n7 = ops.get(i + 7);
                if (isMethod(n5, Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z")
                        && n6.getOpcode() == Opcodes.IFEQ) {
                    unpatchedCount++;
                    if (apply) {
                        mn.instructions.insertBefore(n5, new InsnNode(Opcodes.POP));
                        mn.instructions.insertBefore(n5, new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.remove(n5);
                    }
                } else if (n5.getOpcode() == Opcodes.POP
                        && n6.getOpcode() == Opcodes.ICONST_1
                        && n7.getOpcode() == Opcodes.IFEQ) {
                    patchedCount++;
                }
            }
        }
        if (unpatchedCount == 0 && patchedCount == 1) {
            tag.append("lrm=OK");
            return null;
        }
        if (unpatchedCount == 1 && patchedCount == 0) {
            tag.append(apply ? "lrm=PATCHED" : "lrm=PENDING");
            if (!apply) {
                return raw;
            }
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            return cw.toByteArray();
        }
        throw new IllegalStateException(
            "Unexpected LevelRendererMixin forceRenderLastSolid pattern: unpatched="
                + unpatchedCount + " patched=" + patchedCount);
    }

    // --- 2. InterfaceRender$1.submit(ForwarderRenderState, ...) ---
    // Replace body with single RETURN so opaque IV geometry is not drawn before main pass clear
    private static byte[] patchForwarderSubmit(byte[] raw, boolean apply, StringBuilder tag) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        MethodNode mn = findMethod(cn, "submit", FWD_SUBMIT_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing InterfaceRender$1.submit");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        if (ops.size() == 1 && ops.get(0).getOpcode() == Opcodes.RETURN) {
            tag.append("fwd=OK");
            return null;
        }
        boolean hasDoRenderCall = false;
        for (AbstractInsnNode n : ops) {
            if (isMethod(n, Opcodes.INVOKESTATIC, IR_OWNER, "doRenderCall", "(ZF)V")) {
                hasDoRenderCall = true;
                break;
            }
        }
        if (!hasDoRenderCall) {
            throw new IllegalStateException(
                "Unexpected InterfaceRender$1.submit body (no doRenderCall, ops=" + ops.size() + ")");
        }
        tag.append(apply ? "fwd=PATCHED" : "fwd=PENDING");
        if (!apply) {
            return raw;
        }
        InsnList body = new InsnList();
        body.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = body;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.maxStack = 0;
        mn.maxLocals = 5;
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 3. InterfaceEventsEntityRendering ---
    // Widen renderMTSGui to public static; guard HEAD of onIVRenderOverlayPost & onIVRenderGuiPost
    private static byte[] patchEvents(byte[] raw, boolean apply, StringBuilder tag) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        boolean changed = false;

        MethodNode renderMts = findMethod(cn, "renderMTSGui", RENDER_MTS_DESC);
        if (renderMts == null) {
            throw new IllegalStateException("Missing InterfaceEventsEntityRendering.renderMTSGui");
        }
        if ((renderMts.access & Opcodes.ACC_PUBLIC) == 0 || (renderMts.access & Opcodes.ACC_STATIC) == 0) {
            if ((renderMts.access & Opcodes.ACC_STATIC) == 0) {
                throw new IllegalStateException("renderMTSGui is not static");
            }
            changed = true;
            if (apply) {
                renderMts.access = (renderMts.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED))
                    | Opcodes.ACC_PUBLIC;
            }
        }

        MethodNode overlayPost = findMethod(cn, "onIVRenderOverlayPost", OVERLAY_POST_DESC);
        if (overlayPost == null) {
            throw new IllegalStateException("Missing InterfaceEventsEntityRendering.onIVRenderOverlayPost");
        }
        if (!hasBuilderGuiGuardAtHead(overlayPost)) {
            if (!looksLikeOriginalOverlayPost(overlayPost)) {
                throw new IllegalStateException("Unexpected onIVRenderOverlayPost bytecode");
            }
            changed = true;
            if (apply) {
                insertBuilderGuiGuard(overlayPost);
            }
        }

        MethodNode guiPost = findMethod(cn, "onIVRenderGuiPost", GUI_POST_DESC);
        if (guiPost == null) {
            throw new IllegalStateException("Missing InterfaceEventsEntityRendering.onIVRenderGuiPost");
        }
        if (!hasBuilderGuiGuardAtHead(guiPost)) {
            if (!looksLikeOriginalGuiPost(guiPost)) {
                throw new IllegalStateException("Unexpected onIVRenderGuiPost bytecode");
            }
            changed = true;
            if (apply) {
                insertBuilderGuiGuard(guiPost);
            }
        }

        if (!changed) {
            tag.append("evt=OK");
            return null;
        }
        tag.append(apply ? "evt=PATCHED" : "evt=PENDING");
        if (!apply) {
            return raw;
        }
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasBuilderGuiGuardAtHead(MethodNode mn) {
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() >= 6
            && isMethod(ops.get(0), Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";")
            && isField(ops.get(1), Opcodes.GETFIELD, MC_OWNER, "gui", "L" + GUI_MC_OWNER + ";")
            && isMethod(ops.get(2), Opcodes.INVOKEVIRTUAL, GUI_MC_OWNER, "screen", "()L" + SCREEN_OWNER + ";")
            && isType(ops.get(3), Opcodes.INSTANCEOF, GUI_OWNER)
            && ops.get(4).getOpcode() == Opcodes.IFEQ
            && ops.get(5).getOpcode() == Opcodes.RETURN;
    }

    private static boolean looksLikeOriginalOverlayPost(MethodNode mn) {
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() >= 4
            && isVar(ops.get(0), Opcodes.ALOAD, 0)
            && isMethod(ops.get(1), Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/event/RenderHudLayerEvent$Post",
                "getName", "()Lnet/minecraft/resources/Identifier;")
            && isField(ops.get(2), Opcodes.GETSTATIC,
                "net/neoforged/neoforge/client/gui/VanillaHudLayers",
                "CHAT", "Lnet/minecraft/resources/Identifier;");
    }

    private static boolean looksLikeOriginalGuiPost(MethodNode mn) {
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() >= 2
            && isField(ops.get(0), Opcodes.GETSTATIC, EVT_OWNER, "renderedGuiThisFrame", "Z")
            && ops.get(1).getOpcode() == Opcodes.IFEQ;
    }

    private static void insertBuilderGuiGuard(MethodNode mn) {
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "gui", "L" + GUI_MC_OWNER + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_MC_OWNER, "screen", "()L" + SCREEN_OWNER + ";", false));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, GUI_OWNER));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insert(guard);
    }

    // --- 4. BuilderGUI.extractRenderState(GuiGraphicsExtractor) ---
    // Call super.extractRenderState(g) then InterfaceEventsEntityRendering.renderMTSGui(g, partialTick)
    private static byte[] patchBuilderGui(byte[] raw, boolean apply, StringBuilder tag) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        MethodNode existing = findMethod(cn, "extractRenderState", EXTRACT_RS_DESC);
        if (existing != null) {
            if (isPatchedBuilderGuiExtract(existing)) {
                tag.append("gui=OK");
                return null;
            }
            throw new IllegalStateException("Unexpected existing BuilderGUI.extractRenderState(G)");
        }
        tag.append(apply ? "gui=PATCHED" : "gui=PENDING");
        if (!apply) {
            return raw;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "extractRenderState", EXTRACT_RS_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL, SCREEN_OWNER, "extractRenderState", EXTRACT_RS_DESC, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, GGE_OWNER, "deltaTracker", "()L" + DT_OWNER + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, DT_OWNER, "getGameTimeDeltaPartialTick", "(Z)F", true));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, EVT_OWNER, "renderMTSGui", RENDER_MTS_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 3;
        mn.maxLocals = 2;
        cn.methods.add(mn);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isPatchedBuilderGuiExtract(MethodNode mn) {
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() == 10
            && isVar(ops.get(0), Opcodes.ALOAD, 0)
            && isVar(ops.get(1), Opcodes.ALOAD, 1)
            && isMethod(ops.get(2), Opcodes.INVOKESPECIAL, SCREEN_OWNER, "extractRenderState", EXTRACT_RS_DESC)
            && isVar(ops.get(3), Opcodes.ALOAD, 1)
            && isVar(ops.get(4), Opcodes.ALOAD, 1)
            && isMethod(ops.get(5), Opcodes.INVOKEVIRTUAL, GGE_OWNER, "deltaTracker", "()L" + DT_OWNER + ";")
            && ops.get(6).getOpcode() == Opcodes.ICONST_0
            && isMethod(ops.get(7), Opcodes.INVOKEINTERFACE, DT_OWNER, "getGameTimeDeltaPartialTick", "(Z)F")
            && isMethod(ops.get(8), Opcodes.INVOKESTATIC, EVT_OWNER, "renderMTSGui", RENDER_MTS_DESC)
            && ops.get(9).getOpcode() == Opcodes.RETURN;
    }

    // --- 5. InterfaceRender.renderGUI ---
    // Clear stacksToRender immediately after oalgo$clearPendingGuiBatches()
    private static byte[] patchInterfaceRender(byte[] raw, boolean apply, StringBuilder tag) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        MethodNode mn = findMethod(cn, "renderGUI", RENDER_GUI_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing InterfaceRender.renderGUI");
        }
        AbstractInsnNode clearAnchor = null;
        int clearCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKESTATIC, IR_OWNER, "oalgo$clearPendingGuiBatches", "()V")) {
                clearAnchor = n;
                clearCount++;
            }
        }
        if (clearCount != 1 || clearAnchor == null) {
            throw new IllegalStateException(
                "Expected exactly 1 oalgo$clearPendingGuiBatches() call in renderGUI, found " + clearCount);
        }
        AbstractInsnNode next1 = nextReal(clearAnchor.getNext());
        AbstractInsnNode next2 = next1 != null ? nextReal(next1.getNext()) : null;
        if (next1 != null && next2 != null
                && isField(next1, Opcodes.GETSTATIC, IR_OWNER, "stacksToRender", "Ljava/util/List;")
                && isMethod(next2, Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V")) {
            tag.append("ir=OK");
            return null;
        }
        tag.append(apply ? "ir=PATCHED" : "ir=PENDING");
        if (!apply) {
            return raw;
        }
        InsnList ins = new InsnList();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, IR_OWNER, "stacksToRender", "Ljava/util/List;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        mn.instructions.insert(clearAnchor, ins);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 6. InterfaceClient.setActiveGUI(AGUIBase) ---
    // Replace Minecraft.setScreenAndShow(new BuilderGUI(gui)) with
    // Minecraft.getInstance().gui.setScreen(new BuilderGUI(gui)) to prevent synchronous
    // frame rendering inside AGUIBase.<init>() before subclass constructors complete.
    private static byte[] patchInterfaceClient(byte[] raw, boolean apply, StringBuilder tag) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        MethodNode mn = findMethod(cn, "setActiveGUI", "(" + AGUIBASE_DESC + ")V");
        if (mn == null) {
            throw new IllegalStateException("Missing InterfaceClient.setActiveGUI");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        String screenDesc = "(L" + SCREEN_OWNER + ";)V";
        String bgInitDesc = "(" + AGUIBASE_DESC + ")V";

        // Already patched?
        if (ops.size() == 8
                && isMethod(ops.get(0), Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";")
                && isField(ops.get(1), Opcodes.GETFIELD, MC_OWNER, "gui", "L" + GUI_MC_OWNER + ";")
                && isType(ops.get(2), Opcodes.NEW, GUI_OWNER)
                && ops.get(3).getOpcode() == Opcodes.DUP
                && isVar(ops.get(4), Opcodes.ALOAD, 1)
                && isMethod(ops.get(5), Opcodes.INVOKESPECIAL, GUI_OWNER, "<init>", bgInitDesc)
                && isMethod(ops.get(6), Opcodes.INVOKEVIRTUAL, GUI_MC_OWNER, "setScreen", screenDesc)
                && ops.get(7).getOpcode() == Opcodes.RETURN) {
            tag.append("ic=OK");
            return null;
        }

        // Original unpatched pattern?
        if (ops.size() == 7
                && isMethod(ops.get(0), Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";")
                && isType(ops.get(1), Opcodes.NEW, GUI_OWNER)
                && ops.get(2).getOpcode() == Opcodes.DUP
                && isVar(ops.get(3), Opcodes.ALOAD, 1)
                && isMethod(ops.get(4), Opcodes.INVOKESPECIAL, GUI_OWNER, "<init>", bgInitDesc)
                && isMethod(ops.get(5), Opcodes.INVOKEVIRTUAL, MC_OWNER, "setScreenAndShow", screenDesc)
                && ops.get(6).getOpcode() == Opcodes.RETURN) {
            tag.append(apply ? "ic=PATCHED" : "ic=PENDING");
            if (!apply) {
                return raw;
            }
            mn.instructions.insert(
                ops.get(0),
                new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "gui", "L" + GUI_MC_OWNER + ";"));
            mn.instructions.set(
                ops.get(5),
                new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_MC_OWNER, "setScreen", screenDesc, false));
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            return cw.toByteArray();
        }

        throw new IllegalStateException("Unexpected InterfaceClient.setActiveGUI bytecode (ops=" + ops.size() + ")");
    }

    // --- Verification & Helpers ---

    private static void verifyClassBytes(byte[] bytes, String label) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > MAX_MAJOR) {
            throw new IllegalStateException(label + ": class major " + major + " > " + MAX_MAJOR);
        }
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(cw, true), 0);

        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException(label + ": duplicate field " + fn.name + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException(label + ": duplicate method " + mn.name + mn.desc);
            }
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    label + "." + mn.name + mn.desc + ": BasicVerifier failed: " + ex.getMessage(), ex);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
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

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isType(AbstractInsnNode n, int opcode, String desc) {
        return n instanceof TypeInsnNode t && t.getOpcode() == opcode && desc.equals(t.desc);
    }

    private static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == opcode
            && owner.equals(f.owner)
            && name.equals(f.name)
            && desc.equals(f.desc);
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static boolean isSignatureEntry(String name) {
        String low = name.toLowerCase(Locale.ROOT);
        return low.startsWith("meta-inf/")
            && (low.endsWith(".sf") || low.endsWith(".rsa") || low.endsWith(".dsa") || low.endsWith(".ec"));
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


def resolve_target_jar(raw: str) -> Path:
    p = Path(raw)
    if p.is_dir():
        cand = p / TARGET_JAR_NAME
        if not cand.is_file():
            raise FileNotFoundError(f"Target JAR {TARGET_JAR_NAME} not found in directory: {p}")
        return cand
    if not p.is_file():
        raise FileNotFoundError(f"Target JAR not found: {p}")
    return p


def compile_and_run_java(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_paths(asm_dir)
    javac_bin, java_bin = find_java_tools()
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="iv_bench_") as td:
        src = Path(td) / "PatchIvVehicleBench.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            if comp.stdout:
                print(comp.stdout, file=sys.stderr)
            if comp.stderr:
                print(comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = cp + os.pathsep + td
        res = subprocess.run([java_bin, "-cp", run_cp, "PatchIvVehicleBench", mode, str(jar_path)])
        return res.returncode


def check_archive(jar_path: Path) -> list[str]:
    problems: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            problems.append(f"CORRUPT_ZIP_ENTRY:{bad}")
            return problems
        names = zf.namelist()
        if len(names) != len(set(names)):
            problems.append(f"DUP_ZIP_ENTRIES:{len(names) - len(set(names))}")
        for info in zf.infolist():
            fn_low = info.filename.lower()
            if is_signature_entry(info.filename):
                problems.append(f"SIG_PRESENT:{info.filename}")
            if fn_low.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                problems.append(f"NESTED_JAR_COMPRESSED:{info.filename}")
    return problems


def run_self_test(source_jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="iv_bench_selftest_") as td:
        tdir = Path(td)
        copy_a = tdir / "copy_a.jar"
        copy_b = tdir / "copy_b.jar"
        signed_c = tdir / "signed_c.jar"
        shutil.copy2(source_jar, copy_a)
        shutil.copy2(source_jar, copy_b)

        # Build a separate dummy-signed copy to verify signature stripping independently
        with zipfile.ZipFile(source_jar, "r") as zin, zipfile.ZipFile(signed_c, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.compress_type = info.compress_type
                out_info.external_attr = info.external_attr
                zout.writestr(out_info, data)
            zout.writestr("META-INF/TESTDUMMY.SF", b"Signature-Version: 1.0\r\n")

        with zipfile.ZipFile(copy_a, "r") as zf:
            orig_names = zf.namelist()
            orig_bytes = {
                n: zf.read(n) for n in orig_names if n not in TARGET_CLASSES
            }

        # 1. --check before must fail (exit 1)
        rc_pre = compile_and_run_java("check", copy_a, asm_dir)
        if rc_pre != 1:
            print(f"SELF_TEST_FAIL: expected check-before rc=1, got {rc_pre}", file=sys.stderr)
            return 1

        # 2. --apply on copy_a
        rc_a1 = compile_and_run_java("apply", copy_a, asm_dir)
        if rc_a1 != 0:
            print(f"SELF_TEST_FAIL: apply copy_a rc={rc_a1}", file=sys.stderr)
            return 1
        sha_a1 = sha256_file(copy_a)

        # 3. --check after must pass (exit 0) and archive invariants hold
        rc_post = compile_and_run_java("check", copy_a, asm_dir)
        arch_probs = check_archive(copy_a)
        if rc_post != 0 or arch_probs:
            print(f"SELF_TEST_FAIL: post check rc={rc_post} probs={arch_probs}", file=sys.stderr)
            return 1

        # 4. Idempotent re-apply on copy_a
        rc_a2 = compile_and_run_java("apply", copy_a, asm_dir)
        sha_a2 = sha256_file(copy_a)
        if rc_a2 != 0 or sha_a2 != sha_a1:
            print(f"SELF_TEST_FAIL: idempotency rc={rc_a2} sha_match={sha_a2 == sha_a1}", file=sys.stderr)
            return 1

        # 5. Determinism on fresh copy_b
        rc_b = compile_and_run_java("apply", copy_b, asm_dir)
        sha_b = sha256_file(copy_b)
        if rc_b != 0 or sha_b != sha_a1:
            print(f"SELF_TEST_FAIL: determinism rc={rc_b} sha_match={sha_b == sha_a1}", file=sys.stderr)
            return 1

        # 6. Verify only the 5 target classes changed and no non-target entries altered
        with zipfile.ZipFile(copy_a, "r") as zf:
            new_names = zf.namelist()
            same_names = (new_names == orig_names)
            other_changed = [n for n, old in orig_bytes.items() if zf.read(n) != old]
            target_changed = [n for n in TARGET_CLASSES if zf.read(n) != _read_entry(source_jar, n)]
        if not same_names or other_changed or len(target_changed) != len(TARGET_CLASSES):
            print(
                f"SELF_TEST_FAIL: same_names={same_names} other_changed={other_changed} "
                f"target_changed={target_changed}",
                file=sys.stderr,
            )
            return 1

        # 7. Partial-state recovery: restore 1 target class to original in copy_b
        partial_b = tdir / "partial_b.jar"
        orig_lrm = _read_entry(source_jar, TARGET_CLASSES[0])
        with zipfile.ZipFile(copy_b, "r") as zin, zipfile.ZipFile(partial_b, "w") as zout:
            for info in zin.infolist():
                data = orig_lrm if info.filename == TARGET_CLASSES[0] else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.compress_type = info.compress_type
                out_info.external_attr = info.external_attr
                zout.writestr(out_info, data)
        shutil.move(str(partial_b), str(copy_b))
        rc_pchk = compile_and_run_java("check", copy_b, asm_dir)
        rc_papp = compile_and_run_java("apply", copy_b, asm_dir)
        rc_pchk2 = compile_and_run_java("check", copy_b, asm_dir)
        sha_p = sha256_file(copy_b)
        partial_ok = (rc_pchk == 1 and rc_papp == 0 and rc_pchk2 == 0 and sha_p == sha_a1)
        if not partial_ok:
            print(
                f"SELF_TEST_FAIL: partial chk={rc_pchk} app={rc_papp} chk2={rc_pchk2} "
                f"sha_match={sha_p == sha_a1}",
                file=sys.stderr,
            )
            return 1

        # 8. Signature stripping on dedicated dummy-signed copy
        rc_sig_app = compile_and_run_java("apply", signed_c, asm_dir)
        rc_sig_chk = compile_and_run_java("check", signed_c, asm_dir)
        sig_probs = check_archive(signed_c)
        if rc_sig_app != 0 or rc_sig_chk != 0 or sig_probs:
            print(
                f"SELF_TEST_FAIL: sig_strip app={rc_sig_app} chk={rc_sig_chk} probs={sig_probs}",
                file=sys.stderr,
            )
            return 1

        print(
            f"SELF_TEST_PASS jar={source_jar.name} changed={len(target_changed)} "
            f"IDEM=True DET=True PARTIAL=True SIG_STRIP=True NAMES=True OTHER_DIFF=[] "
            f"sha256={sha_a1}"
        )
    return 0


def _read_entry(jar_path: Path, entry: str) -> bytes:
    with zipfile.ZipFile(jar_path, "r") as zf:
        return zf.read(entry)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="MC 26.4 Immersive Vehicles Vehicle Bench visibility + UI flicker ASM patcher."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help=f"Verify patch in {TARGET_JAR_NAME} or mods/ dir.")
    mode.add_argument("--apply", metavar="PATH", help=f"Apply patch in place to {TARGET_JAR_NAME} or mods/ dir.")
    mode.add_argument("--self-test", metavar="PATH", help=f"Run full self-test on a temp copy of {TARGET_JAR_NAME}.")
    parser.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    try:
        target_arg = args.check or args.apply or args.self_test
        jar_path = resolve_target_jar(target_arg)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.self_test:
        return run_self_test(jar_path, args.asm_dir)

    if args.check:
        rc = compile_and_run_java("check", jar_path, args.asm_dir)
        probs = check_archive(jar_path)
        if probs:
            print(f"ARCHIVE_PROBLEMS {jar_path.name}: {probs}", file=sys.stderr)
            return 1
        return rc

    return compile_and_run_java("apply", jar_path, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
