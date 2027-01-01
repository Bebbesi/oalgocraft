#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for CarryOn + FBXCraft
client rendering (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Targets ONLY CarryOn client-only render classes inside QoL-Bundle-26.4.jar
(100% disjoint from patch_carryon_player_pickup_26_4.py common/server/network classes):

  1. Emits client-only helper `tschipp/carryon/client/render/OalgoCarryRenderCompat.class`
     (javac --release 25, major <= 69, zero hard deps on fbxskins, Iris, BetterCamera,
     or oalgocraft-client):
     - `handleRenderHand(RenderHandEvent)`:
       * Fixes CarryOn drawing the 1st-person carried block/entity TWICE per pass
         (CarryOn ignored `event.getHand()`, so MC 26.4's RENDER_BOTH_HANDS empty-hand
         pass drew on BOTH MAIN_HAND and OFF_HAND) and FOUR times with Iris shaders ON
         (Iris HandRenderer calls submitHandsWithItems in both renderSolid and
         renderTranslucent).
       * Always cancels RenderHandEvent for BOTH hands in 1st-person perspective
         (respecting CarryOnScript.ScriptRender arm overrides), preventing any vanilla
         or FBX first-person hand from drawing on top of the carried object or on top
         of 3D first-person body arms.
       * Suppresses the 1st-person carried object draw whenever a first-person 3D body
         renderer is actively rendering the local player's CarryingItemRenderLayer
         (`firstperson`, `firstpersonmod`, OR optional `nrz.bettercam.client.FirstPersonBodyState.isActive()`
         which activates when wearing an FBXCraft skin), eliminating duplicate 1P + 3P
         carried models.
       * When Iris shaders are active, draws ONLY in the matching hand pass (solid pass
         for solid blocks and entities; translucent pass for translucent blocks).
     - `shouldSkipFirstPersonDraw(boolean)`:
       * Suppresses ONLY `firstPerson == true` when a first-person body renderer is
         active, fixing upstream CarryOn's bug where `firstperson`/`firstpersonmod`
         skipped `firstPerson == false` (3rd-person CarryingItemRenderLayer) too.
     - `capturePoseDepth(PoseStack)` / `unwindPoseStack(PoseStack, int)`:
       * Restores PoseStack depth after `CarriedObjectRender.draw` even if `drawBlock`,
         `drawEntity`, `setupBlockTransformations`, `setupEntityTransformations`, or a
         carried entity's `EntityRenderer.submit` throws or leaks a `pushPose()`,
         eliminating silent PoseStack leaks onto `AvatarRenderState`.

  2. Patches `tschipp/carryon/events/ClientEvents.class`:
     - Delegates `renderHand(RenderHandEvent)` to `OalgoCarryRenderCompat.handleRenderHand`.
     - Adds synthetic marker `oalgo$carryOnFbxRenderV1`.

  3. Patches `tschipp/carryon/client/render/CarriedObjectRender.class`:
     - Replaces `draw(Player, PoseStack, int, float, SubmitNodeCollector, boolean)Z`
       with PoseStack-guarded, first-person-aware dispatch preserving `drawBlock` and
       `drawEntity` verbatim and adding try/catch/finally PoseStack unwind.
     - Adds synthetic marker `oalgo$carryOnFbxRenderV1`.

Hard ASM & JAR invariants enforced:
  - OW2 ASM 9.x (ASM9), ClassReader.accept(cn, 0).
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES/EXPAND_FRAMES).
  - Explicit StackMapTable FrameNodes verified with CheckClassAdapter(cw, true),
    Analyzer<>(new BasicVerifier()), unique (name, desc) members, and major <= 69.
  - Strips META-INF/*.{SF,RSA,DSA,EC}, preserves ZIP_STORED on directories and
    META-INF/jarjar/*.jar / META-INF/jars/*.jar, atomic replace, testzip() check.

Usage:
  python port/tools/patch_carryon_fbx_render_26_4.py --check <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_carryon_fbx_render_26_4.py --apply <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_carryon_fbx_render_26_4.py --self-test [--asm-dir <dir>]
Exit code: 0 ok/applied, 1 pending (--check), 2 error.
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
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_DT = (2026, 4, 1, 0, 0, 0)

CLS_CLIENT_EVENTS = "tschipp/carryon/events/ClientEvents.class"
CLS_CARRIED_RENDER = "tschipp/carryon/client/render/CarriedObjectRender.class"
CLS_COMPAT = "tschipp/carryon/client/render/OalgoCarryRenderCompat.class"

REQUIRED_CLASSES = (CLS_CLIENT_EVENTS, CLS_CARRIED_RENDER)

# Minimal compile-only stubs for javac --release 25 compilation of OalgoCarryRenderCompat.java.
COMPAT_STUBS: dict[str, str] = {
    "com/mojang/blaze3d/vertex/PoseStack.java": """
package com.mojang.blaze3d.vertex;
public class PoseStack {
    private int lastIndex;
    public void pushPose() { lastIndex++; }
    public void popPose() { if (lastIndex > 0) lastIndex--; }
    public boolean isEmpty() { return lastIndex == 0; }
}
""",
    "net/minecraft/world/InteractionHand.java": """
package net.minecraft.world;
public enum InteractionHand { MAIN_HAND, OFF_HAND }
""",
    "net/minecraft/world/entity/HumanoidArm.java": """
package net.minecraft.world.entity;
public enum HumanoidArm {
    LEFT, RIGHT;
    public HumanoidArm getOpposite() { return this == LEFT ? RIGHT : LEFT; }
}
""",
    "net/minecraft/world/entity/player/Player.java": """
package net.minecraft.world.entity.player;
import net.minecraft.world.entity.HumanoidArm;
public class Player {
    public HumanoidArm getMainArm() { return HumanoidArm.RIGHT; }
}
""",
    "net/minecraft/client/player/LocalPlayer.java": """
package net.minecraft.client.player;
import net.minecraft.world.entity.player.Player;
public class LocalPlayer extends Player {}
""",
    "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import net.minecraft.client.player.LocalPlayer;
public class Minecraft {
    public LocalPlayer player;
    public static Minecraft getInstance() { return null; }
}
""",
    "net/minecraft/client/renderer/SubmitNodeCollector.java": """
package net.minecraft.client.renderer;
public interface SubmitNodeCollector {}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public final class ItemStack {
    public boolean isEmpty() { return true; }
}
""",
    "net/minecraft/world/item/ItemStackTemplate.java": """
package net.minecraft.world.item;
public final class ItemStackTemplate {
    public ItemStack create() { return null; }
}
""",
    "net/neoforged/neoforge/client/event/RenderHandEvent.java": """
package net.neoforged.neoforge.client.event;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.InteractionHand;
public class RenderHandEvent {
    public InteractionHand getHand() { return InteractionHand.MAIN_HAND; }
    public PoseStack getPoseStack() { return null; }
    public SubmitNodeCollector getSubmitNodeCollector() { return null; }
    public int getPackedLight() { return 0; }
    public float getPartialTick() { return 0.0f; }
    public void setCanceled(boolean canceled) {}
}
""",
    "tschipp/carryon/platform/services/IPlatformHelper.java": """
package tschipp.carryon.platform.services;
public interface IPlatformHelper {
    boolean isModLoaded(String modId);
}
""",
    "tschipp/carryon/platform/Services.java": """
package tschipp.carryon.platform;
import tschipp.carryon.platform.services.IPlatformHelper;
public final class Services {
    public static final IPlatformHelper PLATFORM = null;
}
""",
    "tschipp/carryon/common/scripting/CarryOnScript.java": """
package tschipp.carryon.common.scripting;
public final class CarryOnScript {
    public ScriptRender scriptRender() { return null; }
    public static final class ScriptRender {
        public boolean renderLeftArm() { return true; }
        public boolean renderRightArm() { return true; }
    }
}
""",
    "tschipp/carryon/common/carry/CarryOnData.java": """
package tschipp.carryon.common.carry;
import java.util.Optional;
import tschipp.carryon.common.scripting.CarryOnScript;
public class CarryOnData {
    public enum CarryType { BLOCK, ENTITY, PLAYER, INVALID }
    public boolean isCarrying() { return false; }
    public boolean isCarrying(CarryType type) { return false; }
    public Optional<CarryOnScript> getActiveScript() { return Optional.empty(); }
}
""",
    "tschipp/carryon/common/carry/CarryOnDataManager.java": """
package tschipp.carryon.common.carry;
import net.minecraft.world.entity.player.Player;
public final class CarryOnDataManager {
    public static CarryOnData getCarryData(Player player) { return null; }
}
""",
    "tschipp/carryon/client/render/CarryRenderHelper.java": """
package tschipp.carryon.client.render;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStackTemplate;
public final class CarryRenderHelper {
    public static int getPerspective() { return 0; }
    public static ItemStackTemplate getRenderItemStack(Player player) { return null; }
}
""",
    "tschipp/carryon/client/render/CarriedObjectRender.java": """
package tschipp.carryon.client.render;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.entity.player.Player;
public final class CarriedObjectRender {
    public static boolean draw(Player player, PoseStack poseStack, int light, float partialTick,
                               SubmitNodeCollector collector, boolean firstPerson) {
        return false;
    }
}
""",
}

COMPAT_JAVA_SRC = r"""
package tschipp.carryon.client.render;

import com.mojang.blaze3d.vertex.PoseStack;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.HumanoidArm;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.neoforged.neoforge.client.event.RenderHandEvent;
import tschipp.carryon.common.carry.CarryOnData;
import tschipp.carryon.common.carry.CarryOnDataManager;
import tschipp.carryon.common.scripting.CarryOnScript;
import tschipp.carryon.platform.Services;

public final class OalgoCarryRenderCompat {
    public static final boolean oalgo$carryOnFbxRenderV1 = true;

    private static volatile boolean betterCamChecked;
    private static MethodHandle betterCamIsActive;

    private static volatile boolean irisChecked;
    private static MethodHandle irisGetInstance;
    private static MethodHandle irisIsActive;
    private static MethodHandle irisIsRenderingSolid;
    private static MethodHandle irisIsHandTranslucent;

    private static volatile boolean poseDepthChecked;
    private static MethodHandle poseDepthAccessorHandle;
    private static Field poseDepthField;

    private OalgoCarryRenderCompat() {}

    public static void handleRenderHand(RenderHandEvent event) {
        if (event == null) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        Player player = mc.player;
        if (player == null) {
            return;
        }
        CarryOnData carry = CarryOnDataManager.getCarryData(player);
        if (carry == null || !carry.isCarrying()) {
            return;
        }

        InteractionHand hand = event.getHand();
        boolean firstPersonPerspective = (CarryRenderHelper.getPerspective() == 0);
        if (firstPersonPerspective && shouldCancelHand(player, carry, hand)) {
            event.setCanceled(true);
        }

        if (firstPersonPerspective
                && hand == InteractionHand.MAIN_HAND
                && !isFirstPersonBodyRendererActive()
                && shouldDrawInIrisHandPass(player, carry)) {
            CarriedObjectRender.draw(
                    player,
                    event.getPoseStack(),
                    event.getPackedLight(),
                    event.getPartialTick(),
                    event.getSubmitNodeCollector(),
                    true);
        }
    }

    public static boolean shouldSkipFirstPersonDraw(boolean firstPerson) {
        return firstPerson && isFirstPersonBodyRendererActive();
    }

    public static boolean shouldCancelAfterDraw(Player player, CarryOnData carry) {
        if (player == null || carry == null) {
            return false;
        }
        if (!shouldCancelHand(player, carry, InteractionHand.MAIN_HAND)) {
            return false;
        }
        return carry.isCarrying();
    }

    static boolean shouldCancelHand(Player player, CarryOnData carry, InteractionHand hand) {
        Optional<CarryOnScript> opt = carry.getActiveScript();
        if (opt != null && opt.isPresent()) {
            CarryOnScript script = opt.get();
            if (script != null) {
                CarryOnScript.ScriptRender render = script.scriptRender();
                if (render != null) {
                    HumanoidArm mainArm = player.getMainArm();
                    HumanoidArm arm = (hand == InteractionHand.OFF_HAND && mainArm != null)
                            ? mainArm.getOpposite()
                            : mainArm;
                    if (arm == HumanoidArm.LEFT && !render.renderLeftArm()) {
                        return false;
                    }
                    if (arm == HumanoidArm.RIGHT && !render.renderRightArm()) {
                        return false;
                    }
                }
            }
        }
        return true;
    }

    public static boolean isFirstPersonBodyRendererActive() {
        if (Services.PLATFORM != null) {
            if (Services.PLATFORM.isModLoaded("firstperson")
                    || Services.PLATFORM.isModLoaded("firstpersonmod")) {
                return true;
            }
        }
        return isBetterCameraBodyActive();
    }

    private static boolean isBetterCameraBodyActive() {
        if (!betterCamChecked) {
            MethodHandle found = null;
            try {
                Class<?> cls = Class.forName(
                        "nrz.bettercam.client.FirstPersonBodyState",
                        false,
                        OalgoCarryRenderCompat.class.getClassLoader());
                found = MethodHandles.publicLookup().findStatic(
                        cls, "isActive", MethodType.methodType(boolean.class));
            } catch (Throwable ignored) {
                found = null;
            }
            betterCamIsActive = found;
            betterCamChecked = true;
        }
        MethodHandle mh = betterCamIsActive;
        if (mh == null) {
            return false;
        }
        try {
            return (boolean) mh.invokeExact();
        } catch (Throwable ignored) {
            betterCamIsActive = null;
            return false;
        }
    }

    private static void ensureIrisResolved() {
        if (irisChecked) {
            return;
        }
        MethodHandle getInst = null;
        MethodHandle active = null;
        MethodHandle solid = null;
        MethodHandle translucent = null;
        try {
            ClassLoader cl = OalgoCarryRenderCompat.class.getClassLoader();
            Class<?> hrCls = Class.forName("net.irisshaders.iris.pathways.HandRenderer", false, cl);
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            getInst = lookup.findStatic(hrCls, "getInstance", MethodType.methodType(hrCls));
            active = lookup.findVirtual(hrCls, "isActive", MethodType.methodType(boolean.class));
            solid = lookup.findVirtual(hrCls, "isRenderingSolid", MethodType.methodType(boolean.class));
            try {
                translucent = lookup.findVirtual(
                        hrCls, "isHandTranslucent", MethodType.methodType(boolean.class, ItemStack.class));
            } catch (Throwable ignored) {
                translucent = null;
            }
        } catch (Throwable ignored) {
            getInst = null;
            active = null;
            solid = null;
            translucent = null;
        }
        irisGetInstance = getInst;
        irisIsActive = active;
        irisIsRenderingSolid = solid;
        irisIsHandTranslucent = translucent;
        irisChecked = true;
    }

    static boolean shouldDrawInIrisHandPass(Player player, CarryOnData carry) {
        ensureIrisResolved();
        if (irisGetInstance == null || irisIsActive == null || irisIsRenderingSolid == null) {
            return true;
        }
        try {
            Object hr = irisGetInstance.invoke();
            if (hr == null || !(boolean) irisIsActive.invoke(hr)) {
                return true;
            }
            boolean solidPass = (boolean) irisIsRenderingSolid.invoke(hr);
            boolean carriedTranslucent = isCarriedBlockTranslucent(player, carry, hr);
            return solidPass != carriedTranslucent;
        } catch (Throwable ignored) {
            return true;
        }
    }

    private static boolean isCarriedBlockTranslucent(Player player, CarryOnData carry, Object hr) {
        if (!carry.isCarrying(CarryOnData.CarryType.BLOCK) || irisIsHandTranslucent == null) {
            return false;
        }
        try {
            ItemStackTemplate tpl = CarryRenderHelper.getRenderItemStack(player);
            if (tpl == null) {
                return false;
            }
            ItemStack stack = tpl.create();
            if (stack == null || stack.isEmpty()) {
                return false;
            }
            return (boolean) irisIsHandTranslucent.invoke(hr, stack);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void resolvePoseDepthAccess(Class<?> poseClass) {
        MethodHandle mh = null;
        Field f = null;
        try {
            mh = MethodHandles.publicLookup().findVirtual(
                    poseClass, "oalgo$getLastIndex", MethodType.methodType(int.class));
        } catch (Throwable ignored) {
            mh = null;
        }
        if (mh == null) {
            try {
                f = poseClass.getDeclaredField("lastIndex");
                f.setAccessible(true);
            } catch (Throwable ignored) {
                f = null;
            }
        }
        poseDepthAccessorHandle = mh;
        poseDepthField = f;
        poseDepthChecked = true;
    }

    public static int capturePoseDepth(PoseStack poseStack) {
        if (poseStack == null) {
            return -1;
        }
        if (!poseDepthChecked) {
            resolvePoseDepthAccess(poseStack.getClass());
        }
        try {
            MethodHandle mh = poseDepthAccessorHandle;
            if (mh != null) {
                return (int) mh.invoke(poseStack);
            }
            Field f = poseDepthField;
            if (f != null) {
                return f.getInt(poseStack);
            }
        } catch (Throwable ignored) {
            poseDepthAccessorHandle = null;
            poseDepthField = null;
        }
        return -1;
    }

    public static void unwindPoseStack(PoseStack poseStack, int savedDepth) {
        if (poseStack == null || savedDepth < 0) {
            return;
        }
        int cur = capturePoseDepth(poseStack);
        if (cur <= savedDepth) {
            return;
        }
        int limit = cur - savedDepth;
        int popped = 0;
        while (popped < limit && !poseStack.isEmpty() && capturePoseDepth(poseStack) > savedDepth) {
            poseStack.popPose();
            popped++;
        }
    }
}
"""

JAVA_PATCHER_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCarryOnFbxRender implements Opcodes {
    static final String MARKER = "oalgo$carryOnFbxRenderV1";

    static final String CLIENT_EVENTS = "tschipp/carryon/events/ClientEvents";
    static final String CARRIED_RENDER = "tschipp/carryon/client/render/CarriedObjectRender";
    static final String CARRY_HELPER = "tschipp/carryon/client/render/CarryRenderHelper";
    static final String COMPAT = "tschipp/carryon/client/render/OalgoCarryRenderCompat";
    static final String DATA_MGR = "tschipp/carryon/common/carry/CarryOnDataManager";
    static final String DATA = "tschipp/carryon/common/carry/CarryOnData";
    static final String CARRY_TYPE = "tschipp/carryon/common/carry/CarryOnData$CarryType";

    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    static final String SNC = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String RHE = "net/neoforged/neoforge/client/event/RenderHandEvent";
    static final String EXCEPTION = "java/lang/Exception";
    static final String THROWABLE = "java/lang/Throwable";

    static final String RENDER_HAND_DESC = "(L" + RHE + ";)V";
    static final String DRAW_DESC = "(L" + PLAYER + ";L" + POSE + ";IFL" + SNC + ";Z)Z";
    static final String DRAW_ENTITY_DESC = "(L" + PLAYER + ";L" + POSE + ";IFL" + SNC + ";Z)V";
    static final String DRAW_BLOCK_DESC = "(L" + PLAYER + ";L" + POSE + ";IL" + SNC + ";ZF)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: PatchCarryOnFbxRender <check|apply> <inDir> <outDir> <compatClassPath>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Path compatClassPath = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += processCompatHelper(inDir, outDir, compatClassPath, apply);
        pending += processClass(inDir, outDir, CLIENT_EVENTS + ".class", apply, PatchCarryOnFbxRender::patchClientEvents);
        pending += processClass(inDir, outDir, CARRIED_RENDER + ".class", apply, PatchCarryOnFbxRender::patchCarriedObjectRender);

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

    static int processCompatHelper(Path inDir, Path outDir, Path compatClassPath, boolean apply) throws Exception {
        String rel = COMPAT + ".class";
        Path inPath = inDir.resolve(rel);
        if (Files.isRegularFile(inPath)) {
            byte[] existing = Files.readAllBytes(inPath);
            ClassNode cn = new ClassNode(ASM9);
            new ClassReader(existing).accept(cn, 0);
            if (hasField(cn, MARKER, "Z")) {
                verifyClassBytes(rel, existing);
                return 0;
            }
        }
        if (!apply) {
            return 1;
        }
        byte[] bytes = Files.readAllBytes(compatClassPath);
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
        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES).
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(rel, out);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, out);
        return 1;
    }

    static void patchClientEvents(ClassNode cn) {
        MethodNode m = findMethod(cn, "renderHand", RENDER_HAND_DESC);
        if (m == null) {
            throw new IllegalStateException("ClientEvents missing renderHand" + RENDER_HAND_DESC);
        }
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) {
            m.localVariables.clear();
        }
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "handleRenderHand", RENDER_HAND_DESC, false));
        m.instructions.add(new InsnNode(RETURN));
        m.maxStack = 1;
        m.maxLocals = 1;
    }

    static void patchCarriedObjectRender(ClassNode cn) {
        MethodNode m = findMethod(cn, "draw", DRAW_DESC);
        if (m == null) {
            throw new IllegalStateException("CarriedObjectRender missing draw" + DRAW_DESC);
        }
        if (findMethod(cn, "drawEntity", DRAW_ENTITY_DESC) == null) {
            throw new IllegalStateException("CarriedObjectRender missing drawEntity" + DRAW_ENTITY_DESC);
        }
        if (findMethod(cn, "drawBlock", DRAW_BLOCK_DESC) == null) {
            throw new IllegalStateException("CarriedObjectRender missing drawBlock" + DRAW_BLOCK_DESC);
        }

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) {
            m.localVariables.clear();
        }

        Object[] entryLocals = new Object[] { PLAYER, POSE, INTEGER, FLOAT, SNC, INTEGER };
        Object[] carryLocals = new Object[] { PLAYER, POSE, INTEGER, FLOAT, SNC, INTEGER, DATA, INTEGER };

        LabelNode lReturnFalse = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lCheckBlock = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchEx = new LabelNode();
        LabelNode lCatchAny = new LabelNode();
        LabelNode lAfter = new LabelNode();

        InsnList ins = m.instructions;

        // if (player == null || OalgoCarryRenderCompat.shouldSkipFirstPersonDraw(firstPerson)) return false;
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new JumpInsnNode(IFNULL, lReturnFalse));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "shouldSkipFirstPersonDraw", "(Z)Z", false));
        ins.add(new JumpInsnNode(IFNE, lReturnFalse));

        // CarryOnData carry = CarryOnDataManager.getCarryData(player);
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKESTATIC, DATA_MGR, "getCarryData", "(L" + PLAYER + ";)L" + DATA + ";", false));
        ins.add(new VarInsnNode(ASTORE, 6));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new JumpInsnNode(IFNULL, lReturnFalse));

        // int savedDepth = OalgoCarryRenderCompat.capturePoseDepth(poseStack);
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "capturePoseDepth", "(L" + POSE + ";)I", false));
        ins.add(new VarInsnNode(ISTORE, 7));

        // try {
        ins.add(lTryStart);
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new FieldInsnNode(GETSTATIC, CARRY_TYPE, "ENTITY", "L" + CARRY_TYPE + ";"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false));
        ins.add(new JumpInsnNode(IFEQ, lCheckBlock));

        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new VarInsnNode(FLOAD, 3));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new MethodInsnNode(INVOKESTATIC, CARRIED_RENDER, "drawEntity", DRAW_ENTITY_DESC, false));
        ins.add(new JumpInsnNode(GOTO, lTryEnd));

        ins.add(lCheckBlock);
        ins.add(new FrameNode(F_FULL, carryLocals.length, carryLocals, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKESTATIC, CARRY_HELPER, "clearRenderEntity", "(L" + PLAYER + ";)V", false));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new FieldInsnNode(GETSTATIC, CARRY_TYPE, "BLOCK", "L" + CARRY_TYPE + ";"));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false));
        ins.add(new JumpInsnNode(IFEQ, lTryEnd));

        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 5));
        ins.add(new VarInsnNode(FLOAD, 3));
        ins.add(new MethodInsnNode(INVOKESTATIC, CARRIED_RENDER, "drawBlock", DRAW_BLOCK_DESC, false));

        // Normal exit of try -> unwind PoseStack -> lAfter
        ins.add(lTryEnd);
        ins.add(new FrameNode(F_FULL, carryLocals.length, carryLocals, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "unwindPoseStack", "(L" + POSE + ";I)V", false));
        ins.add(new JumpInsnNode(GOTO, lAfter));

        // catch (Exception ignored) -> unwind PoseStack -> lAfter
        ins.add(lCatchEx);
        ins.add(new FrameNode(F_FULL, carryLocals.length, carryLocals, 1, new Object[] { EXCEPTION }));
        ins.add(new InsnNode(POP));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "unwindPoseStack", "(L" + POSE + ";I)V", false));
        ins.add(new JumpInsnNode(GOTO, lAfter));

        // finally for Error/Throwable -> unwind PoseStack and rethrow
        ins.add(lCatchAny);
        ins.add(new FrameNode(F_FULL, carryLocals.length, carryLocals, 1, new Object[] { THROWABLE }));
        ins.add(new VarInsnNode(ASTORE, 8));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ILOAD, 7));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "unwindPoseStack", "(L" + POSE + ";I)V", false));
        ins.add(new VarInsnNode(ALOAD, 8));
        ins.add(new InsnNode(ATHROW));

        // return OalgoCarryRenderCompat.shouldCancelAfterDraw(player, carry);
        ins.add(lAfter);
        ins.add(new FrameNode(F_FULL, carryLocals.length, carryLocals, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "shouldCancelAfterDraw",
                "(L" + PLAYER + ";L" + DATA + ";)Z", false));
        ins.add(new InsnNode(IRETURN));

        // return false;
        ins.add(lReturnFalse);
        ins.add(new FrameNode(F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new InsnNode(IRETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchEx, EXCEPTION));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchAny, null));
        m.maxStack = 6;
        m.maxLocals = 9;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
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

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fields.add(k)) {
                throw new IllegalStateException("DUPLICATE_FIELD " + cn.name + "." + k);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!methods.add(k)) {
                throw new IllegalStateException("DUPLICATE_METHOD " + cn.name + "." + k);
            }
        }
    }

    static void verifyClassBytes(String label, byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("BAD_MAJOR " + label + " major=" + major);
        }
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        checkUniqueMembers(cn);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassWriter cw = new ClassWriter(0);
        cn.accept(new CheckClassAdapter(cw, true));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            analyzer.analyze(cn.name, m);
        }
    }
}
"""

RUNTIME_SELFTEST_SRC = r"""
import com.mojang.blaze3d.vertex.PoseStack;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.HumanoidArm;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.neoforged.neoforge.client.event.RenderHandEvent;
import tschipp.carryon.client.render.CarriedObjectRender;
import tschipp.carryon.client.render.CarryRenderHelper;
import tschipp.carryon.client.render.OalgoCarryRenderCompat;
import tschipp.carryon.common.carry.CarryOnData;
import tschipp.carryon.common.carry.CarryOnDataManager;
import tschipp.carryon.events.ClientEvents;

public final class RuntimeSelfTest {
    public static void main(String[] args) throws Exception {
        Minecraft mc = new Minecraft();
        mc.player = new LocalPlayer();
        Minecraft.INSTANCE = mc;

        // 1. Not carrying -> RenderHandEvent passes through untouched
        CarryOnDataManager.DATA = new CarryOnData();
        CarryOnDataManager.DATA.carrying = false;
        CarriedObjectRender.blockDraws = 0;
        CarriedObjectRender.entityDraws = 0;
        RenderHandEvent e0 = new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack());
        ClientEvents.renderHand(e0);
        check(!e0.canceled, "non-carrying must not cancel");
        check(CarriedObjectRender.blockDraws == 0, "non-carrying must not draw");

        // 2. Carrying BLOCK in 1P (no BetterCamera, no Iris): MAIN_HAND + OFF_HAND -> draws ONCE, cancels BOTH
        CarryOnData data = new CarryOnData();
        data.carrying = true;
        data.type = CarryOnData.CarryType.BLOCK;
        CarryOnDataManager.DATA = data;
        CarryRenderHelper.PERSPECTIVE = 0;
        nrz.bettercam.client.FirstPersonBodyState.ACTIVE = false;
        net.irisshaders.iris.pathways.HandRenderer.INST.active = false;
        CarriedObjectRender.blockDraws = 0;

        RenderHandEvent eMain = new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack());
        RenderHandEvent eOff = new RenderHandEvent(InteractionHand.OFF_HAND, new PoseStack());
        ClientEvents.renderHand(eMain);
        ClientEvents.renderHand(eOff);
        check(eMain.canceled && eOff.canceled, "both hands must be canceled while carrying");
        check(CarriedObjectRender.blockDraws == 1, "block must draw exactly once across MAIN+OFF, got " + CarriedObjectRender.blockDraws);

        // 3. Iris shaders ON (solid + translucent passes) for SOLID block -> draws ONCE total, cancels all 4 events
        net.irisshaders.iris.pathways.HandRenderer.INST.active = true;
        net.irisshaders.iris.pathways.HandRenderer.INST.translucent = false;
        CarriedObjectRender.blockDraws = 0;
        for (boolean solid : new boolean[] { true, false }) {
            net.irisshaders.iris.pathways.HandRenderer.INST.solid = solid;
            RenderHandEvent em = new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack());
            RenderHandEvent eo = new RenderHandEvent(InteractionHand.OFF_HAND, new PoseStack());
            ClientEvents.renderHand(em);
            ClientEvents.renderHand(eo);
            check(em.canceled && eo.canceled, "iris pass solid=" + solid + " must cancel both hands");
        }
        check(CarriedObjectRender.blockDraws == 1, "solid block under Iris must draw once across both passes, got " + CarriedObjectRender.blockDraws);

        // 4. Iris shaders ON for TRANSLUCENT block -> draws ONCE in translucent pass only
        net.irisshaders.iris.pathways.HandRenderer.INST.translucent = true;
        CarriedObjectRender.blockDraws = 0;
        net.irisshaders.iris.pathways.HandRenderer.INST.solid = true;
        ClientEvents.renderHand(new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack()));
        check(CarriedObjectRender.blockDraws == 0, "translucent block must skip Iris solid pass");
        net.irisshaders.iris.pathways.HandRenderer.INST.solid = false;
        ClientEvents.renderHand(new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack()));
        check(CarriedObjectRender.blockDraws == 1, "translucent block must draw once in Iris translucent pass");
        net.irisshaders.iris.pathways.HandRenderer.INST.active = false;

        // 5. BetterCamera FirstPersonBodyState.isActive() == true (wearing FBX skin):
        //    1P RenderHandEvent draws 0x (cancels both hands), 3P draw(..., firstPerson=false) draws 1x!
        nrz.bettercam.client.FirstPersonBodyState.ACTIVE = true;
        CarriedObjectRender.blockDraws = 0;
        RenderHandEvent eBcMain = new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack());
        RenderHandEvent eBcOff = new RenderHandEvent(InteractionHand.OFF_HAND, new PoseStack());
        ClientEvents.renderHand(eBcMain);
        ClientEvents.renderHand(eBcOff);
        check(eBcMain.canceled && eBcOff.canceled, "BetterCamera active must still cancel both 1P hands");
        check(CarriedObjectRender.blockDraws == 0, "BetterCamera active must suppress 1P carried model draw");
        boolean thirdPersonDrawn = CarriedObjectRender.draw(mc.player, new PoseStack(), 0, 0f, null, false);
        check(thirdPersonDrawn && CarriedObjectRender.blockDraws == 1, "3P CarryingItemRenderLayer must still draw once when BetterCamera active");
        nrz.bettercam.client.FirstPersonBodyState.ACTIVE = false;

        // 6. PoseStack leak protection on exception inside drawBlock / drawEntity (depth 2 -> leaked to 4 -> unwound to 2)
        PoseStack ps = new PoseStack();
        ps.pushPose();
        ps.pushPose();
        check(OalgoCarryRenderCompat.capturePoseDepth(ps) == 2, "initial depth must be 2");
        CarriedObjectRender.leakAndThrow = true;
        boolean res = CarriedObjectRender.draw(mc.player, ps, 0, 0f, null, false);
        check(res, "draw should still return isCarrying() on caught Exception");
        check(OalgoCarryRenderCompat.capturePoseDepth(ps) == 2,
                "leaked poses must be unwound back to 2, got " + OalgoCarryRenderCompat.capturePoseDepth(ps));
        CarriedObjectRender.leakAndThrow = false;

        // 7. PoseStack leak protection when drawEntity leaks a pose WITHOUT throwing
        data.type = CarryOnData.CarryType.ENTITY;
        CarriedObjectRender.leakWithoutThrow = true;
        CarriedObjectRender.draw(mc.player, ps, 0, 0f, null, false);
        check(OalgoCarryRenderCompat.capturePoseDepth(ps) == 2,
                "silent pose leak in drawEntity must be unwound back to 2, got " + OalgoCarryRenderCompat.capturePoseDepth(ps));
        CarriedObjectRender.leakWithoutThrow = false;

        // 8. Carrying PLAYER: cancels both 1P hands and draws 0 duplicate block/entity models
        data.type = CarryOnData.CarryType.PLAYER;
        CarriedObjectRender.blockDraws = 0;
        CarriedObjectRender.entityDraws = 0;
        RenderHandEvent ePlayerMain = new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack());
        RenderHandEvent ePlayerOff = new RenderHandEvent(InteractionHand.OFF_HAND, new PoseStack());
        ClientEvents.renderHand(ePlayerMain);
        ClientEvents.renderHand(ePlayerOff);
        check(ePlayerMain.canceled && ePlayerOff.canceled, "carrying player must cancel both 1P hands");
        check(CarriedObjectRender.blockDraws == 0 && CarriedObjectRender.entityDraws == 0,
                "carrying player must not draw duplicate block/entity models");

        // 9. Third-person perspective (!= 0): RenderHandEvent does not cancel or draw 1P model
        data.type = CarryOnData.CarryType.BLOCK;
        CarryRenderHelper.PERSPECTIVE = 1;
        CarriedObjectRender.blockDraws = 0;
        RenderHandEvent e3p = new RenderHandEvent(InteractionHand.MAIN_HAND, new PoseStack());
        ClientEvents.renderHand(e3p);
        check(!e3p.canceled && CarriedObjectRender.blockDraws == 0,
                "non-1P perspective must not cancel or draw 1P carried model");
        CarryRenderHelper.PERSPECTIVE = 0;

        System.out.println("CARRYON_FBX_RUNTIME_XVERIFY_PASS");
    }

    private static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError("FAIL: " + msg);
    }
}
"""


def compile_compat_class(work_dir: Path, javac: str) -> Path:
    stubs_dir = work_dir / "stubs"
    out_dir = work_dir / "compat_classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    sources: list[str] = []
    for rel, code in COMPAT_STUBS.items():
        p = stubs_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip(), encoding="utf-8")
        sources.append(str(p))
    compat_src = stubs_dir / "tschipp/carryon/client/render/OalgoCarryRenderCompat.java"
    compat_src.parent.mkdir(parents=True, exist_ok=True)
    compat_src.write_text(COMPAT_JAVA_SRC.lstrip(), encoding="utf-8")
    sources.append(str(compat_src))

    cmd = [javac, "--release", "25", "-g:none", "-d", str(out_dir)] + sources
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac OalgoCarryRenderCompat failed:\n{res.stdout}\n{res.stderr}")
    cls_path = out_dir / CLS_COMPAT
    if not cls_path.is_file():
        raise RuntimeError(f"Missing compiled {cls_path}")
    return cls_path


def compile_java_patcher(work_dir: Path, javac: str, asm_cp: str) -> Path:
    src = work_dir / "PatchCarryOnFbxRender.java"
    out_dir = work_dir / "patcher_classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_PATCHER_SRC.lstrip(), encoding="utf-8")
    cmd = [javac, "--release", "25", "-cp", asm_cp, "-d", str(out_dir), str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac PatchCarryOnFbxRender failed:\n{res.stdout}\n{res.stderr}")
    return out_dir


def resolve_target_jars(paths: list[str]) -> list[Path]:
    result: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            result.append(p)
        elif p.is_dir():
            cand = p / "QoL-Bundle-26.4.jar"
            if cand.is_file():
                result.append(cand)
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return result


def _make_zip_info(filename: str, data: bytes, orig: zipfile.ZipInfo | None = None) -> zipfile.ZipInfo:
    dt = orig.date_time if orig is not None else FIXED_DT
    zi = zipfile.ZipInfo(filename, date_time=dt)
    low = filename.lower()
    is_jij = (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar")
    if filename.endswith("/") or is_jij or (orig is not None and orig.compress_type == zipfile.ZIP_STORED):
        zi.compress_type = zipfile.ZIP_STORED
    else:
        zi.compress_type = zipfile.ZIP_DEFLATED
    if orig is not None:
        zi.external_attr = orig.external_attr
        zi.create_system = orig.create_system
        zi.comment = orig.comment
    return zi


def process_jar(
    jar_path: Path,
    apply_mode: bool,
    java: str,
    asm_cp: str,
    patcher_dir: Path,
    compat_cls: Path,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in REQUIRED_CLASSES if c not in names]
        if missing:
            raise RuntimeError(f"{jar_path.name} missing required CarryOn classes: {missing}")

        with tempfile.TemporaryDirectory(prefix="oalgo_carryon_fbx_") as td:
            tdir = Path(td)
            in_dir = tdir / "in"
            out_dir = tdir / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            for rel in (*REQUIRED_CLASSES, CLS_COMPAT):
                if rel in names:
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))

            cp = f"{patcher_dir}{os.pathsep}{asm_cp}"
            mode = "apply" if apply_mode else "check"
            res = subprocess.run(
                [java, "-cp", cp, "PatchCarryOnFbxRender", mode, str(in_dir), str(out_dir), str(compat_cls)],
                capture_output=True,
                text=True,
            )
            if not apply_mode:
                if res.returncode == 0:
                    print(f"CHECK {jar_path.name}: OK ({res.stdout.strip()})")
                    return 0
                if res.returncode == 1:
                    print(f"CHECK {jar_path.name}: PENDING ({res.stdout.strip()})")
                    return 1
                raise RuntimeError(f"Check failed on {jar_path.name}: {res.stdout}\n{res.stderr}")

            if res.returncode != 0:
                raise RuntimeError(f"Apply failed on {jar_path.name}: {res.stdout}\n{res.stderr}")

            replacements: dict[str, bytes] = {}
            for p in sorted(out_dir.rglob("*.class")):
                rel = p.relative_to(out_dir).as_posix()
                replacements[rel] = p.read_bytes()

            if not replacements:
                print(f"APPLY {jar_path.name}: ALREADY_PATCHED sha256={sha256_file(jar_path)}")
                return 0

    tmp_jar = jar_path.with_suffix(".jar.oalgo_tmp")
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in written:
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                write_zip_entry(zout, _make_zip_info(info.filename, data, info), data)
                written.add(info.filename)
            for rel, data in sorted(replacements.items()):
                if rel not in written:
                    write_zip_entry(zout, _make_zip_info(rel, data), data)
                    written.add(rel)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()

    print(f"APPLY {jar_path.name}: PATCHED ({len(replacements)} classes) sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(java: str, javac: str, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_carryon_fbx_selftest_") as td:
        tdir = Path(td)
        compat_cls = compile_compat_class(tdir, javac)
        patcher_dir = compile_java_patcher(tdir, javac, asm_cp)

        # Build synthetic CarryOn classes with real methods + fake JiJ + stale .SF
        syn_src = tdir / "syn_src"
        syn_cls = tdir / "syn_cls"
        syn_cls.mkdir()
        harness_files: dict[str, str] = {
            "com/mojang/blaze3d/vertex/PoseStack.java": """
package com.mojang.blaze3d.vertex;
public class PoseStack {
    private int lastIndex;
    public void pushPose() { lastIndex++; }
    public void popPose() { if (lastIndex > 0) lastIndex--; }
    public boolean isEmpty() { return lastIndex == 0; }
}
""",
            "net/minecraft/world/InteractionHand.java": """
package net.minecraft.world;
public enum InteractionHand { MAIN_HAND, OFF_HAND }
""",
            "net/minecraft/world/entity/HumanoidArm.java": """
package net.minecraft.world.entity;
public enum HumanoidArm {
    LEFT, RIGHT;
    public HumanoidArm getOpposite() { return this == LEFT ? RIGHT : LEFT; }
}
""",
            "net/minecraft/world/entity/player/Player.java": """
package net.minecraft.world.entity.player;
import net.minecraft.world.entity.HumanoidArm;
public class Player {
    public HumanoidArm getMainArm() { return HumanoidArm.RIGHT; }
}
""",
            "net/minecraft/client/player/LocalPlayer.java": """
package net.minecraft.client.player;
import net.minecraft.world.entity.player.Player;
public class LocalPlayer extends Player {}
""",
            "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import net.minecraft.client.player.LocalPlayer;
public class Minecraft {
    public static Minecraft INSTANCE;
    public LocalPlayer player;
    public static Minecraft getInstance() { return INSTANCE; }
}
""",
            "net/minecraft/client/renderer/SubmitNodeCollector.java": """
package net.minecraft.client.renderer;
public interface SubmitNodeCollector {}
""",
            "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public final class ItemStack {
    private final boolean empty;
    public ItemStack(boolean empty) { this.empty = empty; }
    public boolean isEmpty() { return empty; }
}
""",
            "net/minecraft/world/item/ItemStackTemplate.java": """
package net.minecraft.world.item;
public final class ItemStackTemplate {
    public ItemStack create() { return new ItemStack(false); }
}
""",
            "net/neoforged/neoforge/client/event/RenderHandEvent.java": """
package net.neoforged.neoforge.client.event;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.InteractionHand;
public class RenderHandEvent {
    private final InteractionHand hand;
    private final PoseStack poseStack;
    public boolean canceled;
    public RenderHandEvent(InteractionHand hand, PoseStack poseStack) {
        this.hand = hand;
        this.poseStack = poseStack;
    }
    public InteractionHand getHand() { return hand; }
    public PoseStack getPoseStack() { return poseStack; }
    public SubmitNodeCollector getSubmitNodeCollector() { return null; }
    public int getPackedLight() { return 0; }
    public float getPartialTick() { return 0.0f; }
    public void setCanceled(boolean canceled) { this.canceled = canceled; }
}
""",
            "nrz/bettercam/client/FirstPersonBodyState.java": """
package nrz.bettercam.client;
public final class FirstPersonBodyState {
    public static boolean ACTIVE;
    public static boolean isActive() { return ACTIVE; }
}
""",
            "net/irisshaders/iris/pathways/HandRenderer.java": """
package net.irisshaders.iris.pathways;
import net.minecraft.world.item.ItemStack;
public final class HandRenderer {
    public static final HandRenderer INST = new HandRenderer();
    public boolean active;
    public boolean solid = true;
    public boolean translucent;
    public static HandRenderer getInstance() { return INST; }
    public boolean isActive() { return active; }
    public boolean isRenderingSolid() { return solid; }
    public boolean isHandTranslucent(ItemStack s) { return translucent; }
}
""",
            "tschipp/carryon/platform/services/IPlatformHelper.java": """
package tschipp.carryon.platform.services;
public interface IPlatformHelper { boolean isModLoaded(String modId); }
""",
            "tschipp/carryon/platform/Services.java": """
package tschipp.carryon.platform;
import tschipp.carryon.platform.services.IPlatformHelper;
public final class Services {
    public static final IPlatformHelper PLATFORM = modId -> false;
}
""",
            "tschipp/carryon/common/scripting/CarryOnScript.java": """
package tschipp.carryon.common.scripting;
public final class CarryOnScript {
    public ScriptRender scriptRender() { return new ScriptRender(); }
    public static final class ScriptRender {
        public boolean renderLeftArm() { return true; }
        public boolean renderRightArm() { return true; }
    }
}
""",
            "tschipp/carryon/common/carry/CarryOnData.java": """
package tschipp.carryon.common.carry;
import java.util.Optional;
import tschipp.carryon.common.scripting.CarryOnScript;
public class CarryOnData {
    public enum CarryType { BLOCK, ENTITY, PLAYER, INVALID }
    public boolean carrying;
    public CarryType type = CarryType.INVALID;
    public boolean isCarrying() { return carrying; }
    public boolean isCarrying(CarryType t) { return carrying && this.type == t; }
    public Optional<CarryOnScript> getActiveScript() { return Optional.empty(); }
}
""",
            "tschipp/carryon/common/carry/CarryOnDataManager.java": """
package tschipp.carryon.common.carry;
import net.minecraft.world.entity.player.Player;
public final class CarryOnDataManager {
    public static CarryOnData DATA = new CarryOnData();
    public static CarryOnData getCarryData(Player player) { return DATA; }
}
""",
            "tschipp/carryon/client/render/CarryRenderHelper.java": """
package tschipp.carryon.client.render;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStackTemplate;
public final class CarryRenderHelper {
    public static int PERSPECTIVE;
    public static int getPerspective() { return PERSPECTIVE; }
    public static void clearRenderEntity(Player p) {}
    public static ItemStackTemplate getRenderItemStack(Player p) { return new ItemStackTemplate(); }
}
""",
            "tschipp/carryon/client/render/CarriedObjectRender.java": """
package tschipp.carryon.client.render;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.entity.player.Player;
public class CarriedObjectRender {
    public static int blockDraws;
    public static int entityDraws;
    public static boolean leakAndThrow;
    public static boolean leakWithoutThrow;
    public static boolean draw(Player player, PoseStack poseStack, int light, float partialTick,
                               SubmitNodeCollector collector, boolean firstPerson) {
        return false;
    }
    private static void drawBlock(Player player, PoseStack poseStack, int light,
                                  SubmitNodeCollector collector, boolean firstPerson, float partialTick) {
        blockDraws++;
        if (leakAndThrow) {
            poseStack.pushPose();
            poseStack.pushPose();
            throw new IllegalStateException("simulated drawBlock failure");
        }
    }
    private static void drawEntity(Player player, PoseStack poseStack, int light, float partialTick,
                                   SubmitNodeCollector collector, boolean firstPerson) {
        entityDraws++;
        if (leakWithoutThrow) {
            poseStack.pushPose();
        }
    }
}
""",
            "tschipp/carryon/events/ClientEvents.java": """
package tschipp.carryon.events;
import net.neoforged.neoforge.client.event.RenderHandEvent;
public class ClientEvents {
    public static void renderHand(RenderHandEvent event) {}
}
""",
        }

        srcs: list[str] = []
        for rel, code in harness_files.items():
            p = syn_src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(code.lstrip(), encoding="utf-8")
            srcs.append(str(p))

        res = subprocess.run([javac, "--release", "25", "-d", str(syn_cls)] + srcs, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"self-test harness javac failed:\n{res.stdout}\n{res.stderr}")

        syn_jar = tdir / "QoL-Bundle-26.4.jar"
        nested_jij = tdir / "nested.jar"
        with zipfile.ZipFile(nested_jij, "w") as zj:
            zj.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        with zipfile.ZipFile(syn_jar, "w") as zf:
            sf_bytes = b"fake-sig"
            write_zip_entry(zf, _make_zip_info("META-INF/TEST.SF", sf_bytes), sf_bytes)
            jij_bytes = nested_jij.read_bytes()
            write_zip_entry(zf, _make_zip_info("META-INF/jarjar/nested.jar", jij_bytes), jij_bytes)
            for p in sorted(syn_cls.rglob("*.class")):
                rel = p.relative_to(syn_cls).as_posix()
                cls_bytes = p.read_bytes()
                write_zip_entry(zf, _make_zip_info(rel, cls_bytes), cls_bytes)

        syn_jar_2 = tdir / "QoL-Bundle-26.4-copy2.jar"
        shutil.copy2(syn_jar, syn_jar_2)

        neg_rc = process_jar(syn_jar, False, java, asm_cp, patcher_dir, compat_cls)
        if neg_rc != 1:
            raise RuntimeError(f"Expected pre-check RC=1, got {neg_rc}")

        process_jar(syn_jar, True, java, asm_cp, patcher_dir, compat_cls)
        sha1 = sha256_file(syn_jar)
        pos_rc = process_jar(syn_jar, False, java, asm_cp, patcher_dir, compat_cls)
        if pos_rc != 0:
            raise RuntimeError(f"Expected post-check RC=0, got {pos_rc}")

        # Idempotency check
        process_jar(syn_jar, True, java, asm_cp, patcher_dir, compat_cls)
        sha1_idem = sha256_file(syn_jar)

        # Determinism check
        process_jar(syn_jar_2, True, java, asm_cp, patcher_dir, compat_cls)
        sha2 = sha256_file(syn_jar_2)

        # Verify signatures stripped and JiJ ZIP_STORED preserved
        sigs: list[str] = []
        bad_jij: list[str] = []
        with zipfile.ZipFile(syn_jar, "r") as zf:
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    sigs.append(info.filename)
                if info.filename.lower().startswith("meta-inf/jarjar/") and info.filename.lower().endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        bad_jij.append(info.filename)

        # Compile & execute RuntimeSelfTest under Java 25 -Xverify:all against patched syn_jar
        rt_src = tdir / "RuntimeSelfTest.java"
        rt_cls = tdir / "rt_cls"
        rt_cls.mkdir()
        rt_src.write_text(RUNTIME_SELFTEST_SRC.lstrip(), encoding="utf-8")
        res_c = subprocess.run(
            [javac, "--release", "25", "-cp", str(syn_jar), "-d", str(rt_cls), str(rt_src)],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"RuntimeSelfTest javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        res_r = subprocess.run(
            [java, "-Xverify:all", "-cp", f"{rt_cls}{os.pathsep}{syn_jar}", "RuntimeSelfTest"],
            capture_output=True,
            text=True,
        )
        if res_r.returncode != 0 or "CARRYON_FBX_RUNTIME_XVERIFY_PASS" not in res_r.stdout:
            raise RuntimeError(f"RuntimeSelfTest failed rc={res_r.returncode}:\n{res_r.stdout}\n{res_r.stderr}")

        ok = (
            neg_rc == 1
            and pos_rc == 0
            and sha1 == sha1_idem
            and sha1 == sha2
            and not sigs
            and not bad_jij
        )
        print(
            f"SELF_TEST {'PASS' if ok else 'FAIL'}: NEG={neg_rc == 1} IDEM={sha1 == sha1_idem} "
            f"DET={sha1 == sha2} SIGS={len(sigs)} BAD_JIJ={len(bad_jij)} "
            f"XVERIFY=PASS sha256={sha1}"
        )
        return 0 if ok else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch CarryOn client render for FBXCraft & PoseStack safety (MC 26.4).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 if patched, 1 if pending")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently in place")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic + Java 25 -Xverify:all runtime self-test")
    parser.add_argument("targets", nargs="*", help="QoL-Bundle-26.4.jar path(s) or mods dir(s)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing ASM 9 jars")
    args = parser.parse_args()

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    if args.self_test:
        return run_self_test(java, javac, asm_cp)

    if not args.targets:
        parser.error("Provide at least one JAR or mods directory")

    jars = resolve_target_jars(args.targets)
    if not jars:
        print("ERROR: No QoL-Bundle-26.4.jar found in targets", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="oalgo_carryon_fbx_build_") as td:
        tdir = Path(td)
        compat_cls = compile_compat_class(tdir, javac)
        patcher_dir = compile_java_patcher(tdir, javac, asm_cp)

        rc = 0
        for jar in jars:
            jar_rc = process_jar(jar, args.apply, java, asm_cp, patcher_dir, compat_cls)
            if jar_rc != 0:
                rc = max(rc, jar_rc)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
