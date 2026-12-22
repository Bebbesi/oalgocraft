#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher fixing stale MC 26.4 Screen /
AbstractContainerScreen override signatures across 6 mod JARs.

MC 26.4 replaced multi-argument Screen rendering hooks (render(G,IIF),
renderBackground(G,IIF), renderBg(G,FII), renderLabels(G,II),
extractBackground(G,IIF), extractLabels(G,II)) with 1-argument overrides taking
only GuiGraphicsExtractor (reading mouseX(), mouseY(), partialTicks() directly
from GuiGraphicsExtractor):
  - Screen.extractBackground(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V
  - Screen.extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V
  - AbstractContainerScreen.extractLabels(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V

Targets covered (ClassWriter.COMPUTE_MAXS + explicit FrameNodes only; ZERO
COMPUTE_FRAMES so all untouched StackMapTables are preserved verbatim):
1. AdAstra-Suite-26.4.jar (7 classes):
   - Pass37ClientCompat.renderBackgroundNoop & Pass38ClientCompat.containerRenderNoop:
     converted to true no-ops so bridged extractBackground/extractRenderState
     methods never recurse infinitely via INVOKEVIRTUAL.
   - ClientCompat$BaseCursorScreen (covers RadioScreen):
     bridges extractBackground(G) -> super + renderBackground(G,mx,my,pt)
     and extractRenderState(G) -> super + render(G,mx,my,pt).
   - ClientCompat$AbstractContainerCursorScreen (covers MachineScreen + 8
     machine screens & VehicleScreen + RocketScreen/RoverScreen):
     adds base renderBg(G,FII) / renderLabels(G,II) hooks and bridges
     extractBackground(G), extractLabels(G), extractRenderState(G).
   - ContainerWidget (covers SidedConfigWidget & OptionsBarWidget):
     bridges Renderable.extractRenderState(G) -> render(G,mx,my,pt) and
     NarratableEntry.narrationPriority(NarrationTrigger) -> narrationPriority().
   - FlagUrlScreen:
     bridges extractBackground(G) -> super + renderBackground(G,mx,my,pt).
   - PlanetsScreen:
     guards null BufferBuilder from ClientCompat$Tesselator.begin() in
     renderBackground(G,IIF) with explicit FrameNode(F_CHOP, 1), and bridges
     extractBackground(G), extractLabels(G), extractRenderState(G).
2. naturalist-neoforge-26.4-2.0.7.jar (1 class):
   - ElephantInventoryScreen: bridges extractBackground(G) -> extractBackground(G,mx,my,pt).
3. The_Undergarden-26.4-0.9.9.jar (1 class):
   - UndergardenReceivingLevelScreen: bridges extractBackground(G) -> extractBackground(G,mx,my,pt).
4. Immersive-Vehicles-26.4-24.0.0.jar (1 class):
   - mcinterface261/BuilderGUI: bridges extractBackground(G) -> extractBackground(G,mx,my,pt).
5. VS2-Suite-26.4.jar (2 classes):
   - Eureka EngineScreen & ShipHelmScreen: bridge extractLabels(G) -> extractLabels(G,mx,my).
6. pointblank-neoforge-26.4-2.2.0.jar (1 class):
   - CraftingScreen: bridges extractLabels(G) -> extractLabels(G,mx,my).

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES: dict[str, tuple[str, ...]] = {
    "adastra": (
        "earth/terrarium/adastra/client/compat264/Pass37ClientCompat.class",
        "earth/terrarium/adastra/client/compat264/Pass38ClientCompat.class",
        "earth/terrarium/adastra/compat264/ClientCompat$BaseCursorScreen.class",
        "earth/terrarium/adastra/compat264/ClientCompat$AbstractContainerCursorScreen.class",
        "earth/terrarium/adastra/client/components/base/ContainerWidget.class",
        "earth/terrarium/adastra/client/screens/blocks/FlagUrlScreen.class",
        "earth/terrarium/adastra/client/screens/PlanetsScreen.class",
    ),
    "naturalist": (
        "com/crispytwig/naturalist/client/gui/screens/inventory/ElephantInventoryScreen.class",
    ),
    "undergarden": (
        "quek/undergarden/client/gui/screen/UndergardenReceivingLevelScreen.class",
    ),
    "iv": (
        "mcinterface261/BuilderGUI.class",
    ),
    "vs2": (
        "org/valkyrienskies/eureka/gui/engine/EngineScreen.class",
        "org/valkyrienskies/eureka/gui/shiphelm/ShipHelmScreen.class",
    ),
    "pointblank": (
        "com/vicmatskiv/pointblank/client/gui/CraftingScreen.class",
    ),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ScreensPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String G = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String GD = "L" + G + ";";
    static final String SCREEN = "net/minecraft/client/gui/screens/Screen";
    static final String ACS = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    static final String LEVEL_LOAD = "net/minecraft/client/gui/screens/LevelLoadingScreen";

    static final String D_G = "(" + GD + ")V";
    static final String D_GII = "(" + GD + "II)V";
    static final String D_GIIF = "(" + GD + "IIF)V";
    static final String D_GFII = "(" + GD + "FII)V";

    static final String PASS37 = "earth/terrarium/adastra/client/compat264/Pass37ClientCompat";
    static final String PASS38 = "earth/terrarium/adastra/client/compat264/Pass38ClientCompat";
    static final String BASE_CURSOR = "earth/terrarium/adastra/compat264/ClientCompat$BaseCursorScreen";
    static final String ACS_CURSOR = "earth/terrarium/adastra/compat264/ClientCompat$AbstractContainerCursorScreen";
    static final String CONTAINER_WIDGET = "earth/terrarium/adastra/client/components/base/ContainerWidget";
    static final String FLAG_URL = "earth/terrarium/adastra/client/screens/blocks/FlagUrlScreen";
    static final String PLANETS = "earth/terrarium/adastra/client/screens/PlanetsScreen";
    static final String TESS = "earth/terrarium/adastra/compat264/ClientCompat$Tesselator";
    static final String BUF_UP = "earth/terrarium/adastra/compat264/ClientCompat$BufferUploader";
    static final String NARR_PRIO = "Lnet/minecraft/client/gui/narration/NarratableEntry$NarrationPriority;";
    static final String NARR_TRIG = "Lnet/minecraft/client/gui/narration/NarrationTrigger;";
    static final String D_NARR_0 = "()" + NARR_PRIO;
    static final String D_NARR_1 = "(" + NARR_TRIG + ")" + NARR_PRIO;

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21ScreensPatcher <target> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "adastra" -> patchAdAstra(inDir, outDir, checkOnly);
            case "naturalist" -> patchSimpleBg4(
                    inDir, outDir, checkOnly,
                    "com/crispytwig/naturalist/client/gui/screens/inventory/ElephantInventoryScreen",
                    ACS, true);
            case "undergarden" -> patchSimpleBg4(
                    inDir, outDir, checkOnly,
                    "quek/undergarden/client/gui/screen/UndergardenReceivingLevelScreen",
                    LEVEL_LOAD, false);
            case "iv" -> patchSimpleBg4(
                    inDir, outDir, checkOnly,
                    "mcinterface261/BuilderGUI",
                    SCREEN, false);
            case "vs2" -> patchVs2(inDir, outDir, checkOnly);
            case "pointblank" -> patchSimpleLabels3(
                    inDir, outDir, checkOnly,
                    "com/vicmatskiv/pointblank/client/gui/CraftingScreen",
                    ACS, Opcodes.ACC_PROTECTED);
            default -> {
                System.err.println("PRECOND_FAIL: unknown target " + target);
                System.exit(RC_PRECOND_FAIL);
                yield 0;
            }
        };

        System.out.println("TARGET=" + target + " CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------
    private static ClassNode readClass(Path dir, String owner) throws Exception {
        String rel = owner + ".class";
        Path p = dir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!owner.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: expected owner " + owner + " got " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }
        return cn;
    }

    private static void writeClassPreserveFrames(Path inDir, Path outDir, String owner, ClassNode cn) throws Exception {
        String rel = owner + ".class";
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = new ClassWriter(orig, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() >= 0) {
                list.add(insn);
            }
        }
        return list;
    }

    private static boolean isVar(AbstractInsnNode insn, int opcode, int idx) {
        return insn instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == idx;
    }

    private static boolean isMethod(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && mi.owner.equals(owner)
                && mi.name.equals(name)
                && mi.desc.equals(desc);
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isMethod(insn, opcode, owner, name, desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isReturnOnly(MethodNode mn) {
        List<AbstractInsnNode> insns = realInsns(mn);
        return insns.size() == 1 && insns.get(0).getOpcode() == Opcodes.RETURN;
    }

    private static void setReturnOnly(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    // Bridge builders (all branch-free -> zero FrameNodes needed)
    private static MethodNode buildBridgeGIIF(
            int access, String name, String superOwner, String superMethod,
            String targetOwner, String targetMethod) {
        MethodNode mn = new MethodNode(access, name, D_G, null, null);
        InsnList il = mn.instructions;
        if (superOwner != null) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superOwner, superMethod, D_G, false));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "partialTicks", "()F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, targetOwner, targetMethod, D_GIIF, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static boolean matchesBridgeGIIF(
            MethodNode mn, int access, String superOwner, String superMethod,
            String targetOwner, String targetMethod) {
        if ((mn.access & 0x40F) != access) return false;
        List<AbstractInsnNode> insns = realInsns(mn);
        int i = 0;
        if (superOwner != null) {
            if (insns.size() != 13) return false;
            if (!isVar(insns.get(0), Opcodes.ALOAD, 0)
                    || !isVar(insns.get(1), Opcodes.ALOAD, 1)
                    || !isMethod(insns.get(2), Opcodes.INVOKESPECIAL, superOwner, superMethod, D_G)) {
                return false;
            }
            i = 3;
        } else {
            if (insns.size() != 10) return false;
        }
        return isVar(insns.get(i), Opcodes.ALOAD, 0)
                && isVar(insns.get(i + 1), Opcodes.ALOAD, 1)
                && isVar(insns.get(i + 2), Opcodes.ALOAD, 1)
                && isMethod(insns.get(i + 3), Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I")
                && isVar(insns.get(i + 4), Opcodes.ALOAD, 1)
                && isMethod(insns.get(i + 5), Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I")
                && isVar(insns.get(i + 6), Opcodes.ALOAD, 1)
                && isMethod(insns.get(i + 7), Opcodes.INVOKEVIRTUAL, G, "partialTicks", "()F")
                && isMethod(insns.get(i + 8), Opcodes.INVOKEVIRTUAL, targetOwner, targetMethod, D_GIIF)
                && insns.get(i + 9).getOpcode() == Opcodes.RETURN;
    }

    private static MethodNode buildBridgeGFII(
            int access, String name, String superOwner, String superMethod,
            String targetOwner, String targetMethod) {
        MethodNode mn = new MethodNode(access, name, D_G, null, null);
        InsnList il = mn.instructions;
        if (superOwner != null) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superOwner, superMethod, D_G, false));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "partialTicks", "()F", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, targetOwner, targetMethod, D_GFII, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static boolean matchesBridgeGFII(
            MethodNode mn, int access, String superOwner, String superMethod,
            String targetOwner, String targetMethod) {
        if ((mn.access & 0x40F) != access) return false;
        List<AbstractInsnNode> insns = realInsns(mn);
        int i = 0;
        if (superOwner != null) {
            if (insns.size() != 13) return false;
            if (!isVar(insns.get(0), Opcodes.ALOAD, 0)
                    || !isVar(insns.get(1), Opcodes.ALOAD, 1)
                    || !isMethod(insns.get(2), Opcodes.INVOKESPECIAL, superOwner, superMethod, D_G)) {
                return false;
            }
            i = 3;
        } else {
            if (insns.size() != 10) return false;
        }
        return isVar(insns.get(i), Opcodes.ALOAD, 0)
                && isVar(insns.get(i + 1), Opcodes.ALOAD, 1)
                && isVar(insns.get(i + 2), Opcodes.ALOAD, 1)
                && isMethod(insns.get(i + 3), Opcodes.INVOKEVIRTUAL, G, "partialTicks", "()F")
                && isVar(insns.get(i + 4), Opcodes.ALOAD, 1)
                && isMethod(insns.get(i + 5), Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I")
                && isVar(insns.get(i + 6), Opcodes.ALOAD, 1)
                && isMethod(insns.get(i + 7), Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I")
                && isMethod(insns.get(i + 8), Opcodes.INVOKEVIRTUAL, targetOwner, targetMethod, D_GFII)
                && insns.get(i + 9).getOpcode() == Opcodes.RETURN;
    }

    private static MethodNode buildBridgeGII(int access, String name, String targetOwner, String targetMethod) {
        MethodNode mn = new MethodNode(access, name, D_G, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, targetOwner, targetMethod, D_GII, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static boolean matchesBridgeGII(MethodNode mn, int access, String targetOwner, String targetMethod) {
        if ((mn.access & 0x40F) != access) return false;
        List<AbstractInsnNode> insns = realInsns(mn);
        if (insns.size() != 8) return false;
        return isVar(insns.get(0), Opcodes.ALOAD, 0)
                && isVar(insns.get(1), Opcodes.ALOAD, 1)
                && isVar(insns.get(2), Opcodes.ALOAD, 1)
                && isMethod(insns.get(3), Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I")
                && isVar(insns.get(4), Opcodes.ALOAD, 1)
                && isMethod(insns.get(5), Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I")
                && isMethod(insns.get(6), Opcodes.INVOKEVIRTUAL, targetOwner, targetMethod, D_GII)
                && insns.get(7).getOpcode() == Opcodes.RETURN;
    }

    // -------------------------------------------------------------------------
    // Simple 4-arg extractBackground -> 1-arg extractBackground(G)
    // -------------------------------------------------------------------------
    private static int patchSimpleBg4(
            Path inDir, Path outDir, boolean checkOnly,
            String owner, String expectedSuper, boolean requireSuperBgCall) throws Exception {
        ClassNode cn = readClass(inDir, owner);
        if (!expectedSuper.equals(cn.superName)) {
            System.err.println("PRECOND_FAIL: unexpected super for " + owner + ": " + cn.superName);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode legacy = findMethod(cn, "extractBackground", D_GIIF);
        if (legacy == null || (legacy.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != 0) {
            System.err.println("PRECOND_FAIL: missing legacy extractBackground(G,IIF) in " + owner);
            System.exit(RC_PRECOND_FAIL);
        }
        if (requireSuperBgCall && !hasCall(legacy, Opcodes.INVOKESPECIAL, expectedSuper, "extractBackground", D_G)) {
            System.err.println("PRECOND_FAIL: legacy extractBackground missing super call in " + owner);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode existing = findMethod(cn, "extractBackground", D_G);
        if (existing != null) {
            if (!matchesBridgeGIIF(existing, Opcodes.ACC_PUBLIC, null, null, owner, "extractBackground")) {
                System.err.println("PRECOND_FAIL: unexpected 1-arg extractBackground in " + owner);
                System.exit(RC_PRECOND_FAIL);
            }
            return 0;
        }
        if (!checkOnly) {
            cn.methods.add(buildBridgeGIIF(Opcodes.ACC_PUBLIC, "extractBackground", null, null, owner, "extractBackground"));
            writeClassPreserveFrames(inDir, outDir, owner, cn);
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // Simple 3-arg extractLabels -> 1-arg extractLabels(G)
    // -------------------------------------------------------------------------
    private static int patchSimpleLabels3(
            Path inDir, Path outDir, boolean checkOnly,
            String owner, String expectedSuper, int access) throws Exception {
        ClassNode cn = readClass(inDir, owner);
        if (!expectedSuper.equals(cn.superName)) {
            System.err.println("PRECOND_FAIL: unexpected super for " + owner + ": " + cn.superName);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode legacy = findMethod(cn, "extractLabels", D_GII);
        if (legacy == null || (legacy.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != 0) {
            System.err.println("PRECOND_FAIL: missing legacy extractLabels(G,II) in " + owner);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode existing = findMethod(cn, "extractLabels", D_G);
        if (existing != null) {
            if (!matchesBridgeGII(existing, access, owner, "extractLabels")) {
                System.err.println("PRECOND_FAIL: unexpected 1-arg extractLabels in " + owner);
                System.exit(RC_PRECOND_FAIL);
            }
            return 0;
        }
        if (!checkOnly) {
            cn.methods.add(buildBridgeGII(access, "extractLabels", owner, "extractLabels"));
            writeClassPreserveFrames(inDir, outDir, owner, cn);
        }
        return 1;
    }

    private static int patchVs2(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchSimpleLabels3(inDir, outDir, checkOnly,
                "org/valkyrienskies/eureka/gui/engine/EngineScreen", ACS, Opcodes.ACC_PROTECTED);
        pending += patchSimpleLabels3(inDir, outDir, checkOnly,
                "org/valkyrienskies/eureka/gui/shiphelm/ShipHelmScreen", ACS, Opcodes.ACC_PROTECTED);
        return pending;
    }

    // -------------------------------------------------------------------------
    // AdAstra-Suite-26.4.jar (7 classes)
    // -------------------------------------------------------------------------
    private static int patchAdAstra(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchNoopCompat(
                inDir, outDir, checkOnly, PASS37, "renderBackgroundNoop",
                "(L" + SCREEN + ";" + GD + "IIF)V", SCREEN, "extractBackground");
        pending += patchNoopCompat(
                inDir, outDir, checkOnly, PASS38, "containerRenderNoop",
                "(L" + ACS + ";" + GD + "IIF)V", ACS, "extractRenderState");
        pending += patchAdAstraBaseCursor(inDir, outDir, checkOnly);
        pending += patchAdAstraContainerCursor(inDir, outDir, checkOnly);
        pending += patchAdAstraContainerWidget(inDir, outDir, checkOnly);
        pending += patchAdAstraFlagUrl(inDir, outDir, checkOnly);
        pending += patchAdAstraPlanets(inDir, outDir, checkOnly);
        return pending;
    }

    private static boolean matchesNarrBridge(MethodNode mn) {
        if ((mn.access & 0x40F) != Opcodes.ACC_PUBLIC) return false;
        List<AbstractInsnNode> insns = realInsns(mn);
        return insns.size() == 3
                && isVar(insns.get(0), Opcodes.ALOAD, 0)
                && isMethod(insns.get(1), Opcodes.INVOKEVIRTUAL, CONTAINER_WIDGET, "narrationPriority", D_NARR_0)
                && insns.get(2).getOpcode() == Opcodes.ARETURN;
    }

    private static int patchAdAstraContainerWidget(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, CONTAINER_WIDGET);
        if (findMethod(cn, "render", D_GIIF) == null
                || findMethod(cn, "narrationPriority", D_NARR_0) == null) {
            System.err.println("PRECOND_FAIL: unexpected ContainerWidget layout");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean mod = false;

        MethodNode exRs = findMethod(cn, "extractRenderState", D_G);
        if (exRs == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGIIF(
                        Opcodes.ACC_PUBLIC, "extractRenderState", null, null,
                        CONTAINER_WIDGET, "render"));
            }
        } else if (!matchesBridgeGIIF(exRs, Opcodes.ACC_PUBLIC, null, null, CONTAINER_WIDGET, "render")) {
            System.err.println("PRECOND_FAIL: unexpected ContainerWidget.extractRenderState(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode narr1 = findMethod(cn, "narrationPriority", D_NARR_1);
        if (narr1 == null) {
            mod = true;
            if (!checkOnly) {
                MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "narrationPriority", D_NARR_1, null, null);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER_WIDGET, "narrationPriority", D_NARR_0, false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(mn);
            }
        } else if (!matchesNarrBridge(narr1)) {
            System.err.println("PRECOND_FAIL: unexpected ContainerWidget.narrationPriority(NarrationTrigger)");
            System.exit(RC_PRECOND_FAIL);
        }

        if (mod && !checkOnly) {
            writeClassPreserveFrames(inDir, outDir, CONTAINER_WIDGET, cn);
        }
        return mod ? 1 : 0;
    }

    private static int patchNoopCompat(
            Path inDir, Path outDir, boolean checkOnly,
            String owner, String mName, String mDesc,
            String origCallOwner, String origCallName) throws Exception {
        ClassNode cn = readClass(inDir, owner);
        MethodNode mn = findMethod(cn, mName, mDesc);
        if (mn == null || (mn.access & Opcodes.ACC_STATIC) == 0) {
            System.err.println("PRECOND_FAIL: missing " + owner + "." + mName + mDesc);
            System.exit(RC_PRECOND_FAIL);
        }
        if (isReturnOnly(mn)) {
            return 0;
        }
        if (!hasCall(mn, Opcodes.INVOKEVIRTUAL, origCallOwner, origCallName, D_G)) {
            System.err.println("PRECOND_FAIL: unexpected body in " + owner + "." + mName);
            System.exit(RC_PRECOND_FAIL);
        }
        if (!checkOnly) {
            setReturnOnly(mn);
            writeClassPreserveFrames(inDir, outDir, owner, cn);
        }
        return 1;
    }

    private static int patchAdAstraBaseCursor(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, BASE_CURSOR);
        if (!SCREEN.equals(cn.superName)
                || findMethod(cn, "render", D_GIIF) == null
                || findMethod(cn, "renderBackground", D_GIIF) == null) {
            System.err.println("PRECOND_FAIL: unexpected BaseCursorScreen layout");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean mod = false;
        MethodNode exBg = findMethod(cn, "extractBackground", D_G);
        if (exBg == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGIIF(
                        Opcodes.ACC_PUBLIC, "extractBackground", SCREEN, "extractBackground",
                        BASE_CURSOR, "renderBackground"));
            }
        } else if (!matchesBridgeGIIF(exBg, Opcodes.ACC_PUBLIC, SCREEN, "extractBackground",
                BASE_CURSOR, "renderBackground")) {
            System.err.println("PRECOND_FAIL: unexpected BaseCursorScreen.extractBackground(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode exRs = findMethod(cn, "extractRenderState", D_G);
        if (exRs == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGIIF(
                        Opcodes.ACC_PUBLIC, "extractRenderState", SCREEN, "extractRenderState",
                        BASE_CURSOR, "render"));
            }
        } else if (!matchesBridgeGIIF(exRs, Opcodes.ACC_PUBLIC, SCREEN, "extractRenderState",
                BASE_CURSOR, "render")) {
            System.err.println("PRECOND_FAIL: unexpected BaseCursorScreen.extractRenderState(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        if (mod && !checkOnly) {
            writeClassPreserveFrames(inDir, outDir, BASE_CURSOR, cn);
        }
        return mod ? 1 : 0;
    }

    private static boolean matchesDefaultRenderLabels(MethodNode mn) {
        if ((mn.access & 0x40F) != Opcodes.ACC_PROTECTED) return false;
        List<AbstractInsnNode> insns = realInsns(mn);
        return insns.size() == 4
                && isVar(insns.get(0), Opcodes.ALOAD, 0)
                && isVar(insns.get(1), Opcodes.ALOAD, 1)
                && isMethod(insns.get(2), Opcodes.INVOKESPECIAL, ACS, "extractLabels", D_G)
                && insns.get(3).getOpcode() == Opcodes.RETURN;
    }

    private static int patchAdAstraContainerCursor(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, ACS_CURSOR);
        if (!ACS.equals(cn.superName) || findMethod(cn, "render", D_GIIF) == null) {
            System.err.println("PRECOND_FAIL: unexpected AbstractContainerCursorScreen layout");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean mod = false;

        MethodNode rBg = findMethod(cn, "renderBg", D_GFII);
        if (rBg == null) {
            mod = true;
            if (!checkOnly) {
                MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "renderBg", D_GFII, null, null);
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mn);
            }
        } else if ((rBg.access & 0x40F) != Opcodes.ACC_PROTECTED || !isReturnOnly(rBg)) {
            System.err.println("PRECOND_FAIL: unexpected AbstractContainerCursorScreen.renderBg");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode rLbl = findMethod(cn, "renderLabels", D_GII);
        if (rLbl == null) {
            mod = true;
            if (!checkOnly) {
                MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "renderLabels", D_GII, null, null);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ACS, "extractLabels", D_G, false));
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mn);
            }
        } else if (!matchesDefaultRenderLabels(rLbl)) {
            System.err.println("PRECOND_FAIL: unexpected AbstractContainerCursorScreen.renderLabels");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode exBg = findMethod(cn, "extractBackground", D_G);
        if (exBg == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGFII(
                        Opcodes.ACC_PUBLIC, "extractBackground", ACS, "extractBackground",
                        ACS_CURSOR, "renderBg"));
            }
        } else if (!matchesBridgeGFII(exBg, Opcodes.ACC_PUBLIC, ACS, "extractBackground",
                ACS_CURSOR, "renderBg")) {
            System.err.println("PRECOND_FAIL: unexpected AbstractContainerCursorScreen.extractBackground(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode exLbl = findMethod(cn, "extractLabels", D_G);
        if (exLbl == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGII(Opcodes.ACC_PROTECTED, "extractLabels", ACS_CURSOR, "renderLabels"));
            }
        } else if (!matchesBridgeGII(exLbl, Opcodes.ACC_PROTECTED, ACS_CURSOR, "renderLabels")) {
            System.err.println("PRECOND_FAIL: unexpected AbstractContainerCursorScreen.extractLabels(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode exRs = findMethod(cn, "extractRenderState", D_G);
        if (exRs == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGIIF(
                        Opcodes.ACC_PUBLIC, "extractRenderState", ACS, "extractRenderState",
                        ACS_CURSOR, "render"));
            }
        } else if (!matchesBridgeGIIF(exRs, Opcodes.ACC_PUBLIC, ACS, "extractRenderState",
                ACS_CURSOR, "render")) {
            System.err.println("PRECOND_FAIL: unexpected AbstractContainerCursorScreen.extractRenderState(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        if (mod && !checkOnly) {
            writeClassPreserveFrames(inDir, outDir, ACS_CURSOR, cn);
        }
        return mod ? 1 : 0;
    }

    private static int patchAdAstraFlagUrl(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, FLAG_URL);
        if (!SCREEN.equals(cn.superName) || findMethod(cn, "renderBackground", D_GIIF) == null) {
            System.err.println("PRECOND_FAIL: unexpected FlagUrlScreen layout");
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode exBg = findMethod(cn, "extractBackground", D_G);
        if (exBg != null) {
            if (!matchesBridgeGIIF(exBg, Opcodes.ACC_PUBLIC, SCREEN, "extractBackground",
                    FLAG_URL, "renderBackground")) {
                System.err.println("PRECOND_FAIL: unexpected FlagUrlScreen.extractBackground(G)");
                System.exit(RC_PRECOND_FAIL);
            }
            return 0;
        }
        if (!checkOnly) {
            cn.methods.add(buildBridgeGIIF(
                    Opcodes.ACC_PUBLIC, "extractBackground", SCREEN, "extractBackground",
                    FLAG_URL, "renderBackground"));
            writeClassPreserveFrames(inDir, outDir, FLAG_URL, cn);
        }
        return 1;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static int patchAdAstraPlanets(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, PLANETS);
        MethodNode rBg = findMethod(cn, "renderBackground", D_GIIF);
        if (!ACS.equals(cn.superName)
                || findMethod(cn, "render", D_GIIF) == null
                || rBg == null
                || findMethod(cn, "renderLabels", D_GII) == null) {
            System.err.println("PRECOND_FAIL: unexpected PlanetsScreen layout");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean mod = false;

        // 1. Guard null BufferBuilder from ClientCompat$Tesselator.begin(...) in renderBackground(G,IIF)
        MethodInsnNode beginCall = null;
        MethodInsnNode drawCall = null;
        for (AbstractInsnNode insn = rBg.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && mi.owner.equals(TESS) && mi.name.equals("begin")) {
                    beginCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals(BUF_UP) && mi.name.equals("drawWithShader")) {
                    drawCall = mi;
                }
            }
        }
        if (beginCall == null || drawCall == null) {
            System.err.println("PRECOND_FAIL: PlanetsScreen.renderBackground missing Tesselator.begin/BufferUploader.drawWithShader");
            System.exit(RC_PRECOND_FAIL);
        }
        AbstractInsnNode afterBegin = nextReal(beginCall);
        if (!(afterBegin instanceof VarInsnNode) || afterBegin.getOpcode() != Opcodes.ASTORE) {
            System.err.println("PRECOND_FAIL: PlanetsScreen.renderBackground expected ASTORE after Tesselator.begin");
            System.exit(RC_PRECOND_FAIL);
        }
        VarInsnNode astoreBb = (VarInsnNode) afterBegin;
        int bbLocal = astoreBb.var;
        AbstractInsnNode afterStore = nextReal(astoreBb);
        AbstractInsnNode afterLoad = nextReal(afterStore);
        boolean alreadyGuarded = isVar(afterStore, Opcodes.ALOAD, bbLocal)
                && afterLoad instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL;
        if (!alreadyGuarded) {
            mod = true;
            if (!checkOnly) {
                LabelNode skipGrid = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, skipGrid));
                rBg.instructions.insert(astoreBb, guard);

                // Explicit compressed StackMapTable frame chopping loop var slot 7 (int i)
                // so both branch (7 locals) and fallthrough (8 locals) unify cleanly.
                InsnList target = new InsnList();
                target.add(skipGrid);
                target.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                rBg.instructions.insert(drawCall, target);
            }
        }

        // 2. Bridge extractBackground(G) -> super + renderBackground(G,mx,my,pt)
        MethodNode exBg = findMethod(cn, "extractBackground", D_G);
        if (exBg == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGIIF(
                        Opcodes.ACC_PUBLIC, "extractBackground", ACS, "extractBackground",
                        PLANETS, "renderBackground"));
            }
        } else if (!matchesBridgeGIIF(exBg, Opcodes.ACC_PUBLIC, ACS, "extractBackground",
                PLANETS, "renderBackground")) {
            System.err.println("PRECOND_FAIL: unexpected PlanetsScreen.extractBackground(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        // 3. Bridge extractLabels(G) -> renderLabels(G,mx,my)
        MethodNode exLbl = findMethod(cn, "extractLabels", D_G);
        if (exLbl == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGII(Opcodes.ACC_PROTECTED, "extractLabels", PLANETS, "renderLabels"));
            }
        } else if (!matchesBridgeGII(exLbl, Opcodes.ACC_PROTECTED, PLANETS, "renderLabels")) {
            System.err.println("PRECOND_FAIL: unexpected PlanetsScreen.extractLabels(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        // 4. Bridge extractRenderState(G) -> super + render(G,mx,my,pt)
        MethodNode exRs = findMethod(cn, "extractRenderState", D_G);
        if (exRs == null) {
            mod = true;
            if (!checkOnly) {
                cn.methods.add(buildBridgeGIIF(
                        Opcodes.ACC_PUBLIC, "extractRenderState", ACS, "extractRenderState",
                        PLANETS, "render"));
            }
        } else if (!matchesBridgeGIIF(exRs, Opcodes.ACC_PUBLIC, ACS, "extractRenderState",
                PLANETS, "render")) {
            System.err.println("PRECOND_FAIL: unexpected PlanetsScreen.extractRenderState(G)");
            System.exit(RC_PRECOND_FAIL);
        }

        if (mod && !checkOnly) {
            writeClassPreserveFrames(inDir, outDir, PLANETS, cn);
        }
        return mod ? 1 : 0;
    }
}
'''


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name} via JAVA_HOME or PATH")


def find_asm_classpath(explicit_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if explicit_dir:
        candidates.append(pathlib.Path(explicit_dir))
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    if os.name == "nt":
        candidates.append(pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
        candidates.append(pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if (
                n.startswith("asm-9")
                and "tree" not in n
                and "util" not in n
                and "commons" not in n
                and "analysis" not in n
                and "sources" not in n
                and "javadoc" not in n
            ):
                asm_jar = p
            elif n.startswith("asm-tree-9") and "sources" not in n and "javadoc" not in n:
                tree_jar = p
        if asm_jar and tree_jar:
            return os.pathsep.join([str(asm_jar), str(tree_jar)])
    raise FileNotFoundError("Could not locate OW2 ASM 9.x (asm-9*.jar and asm-tree-9*.jar); pass --asm-dir")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21ScreensPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def process_target(
    target: str,
    src_jar: pathlib.Path,
    out_jar: pathlib.Path,
    check_only: bool,
    work_root: pathlib.Path,
    classes_dir: pathlib.Path,
    asm_cp: str,
    java_exe: str,
) -> int:
    src_jar = src_jar.resolve()
    out_jar = out_jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2

    in_dir = work_root / f"in_{target}"
    out_dir = work_root / f"out_{target}"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    wanted = set(TARGET_CLASSES[target])
    with zipfile.ZipFile(src_jar, "r") as zf:
        present = set(zf.namelist())
        for rel in sorted(wanted):
            if rel in present:
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

    mode = "check" if check_only else "apply"
    cp = os.pathsep.join([str(classes_dir), asm_cp])
    proc = subprocess.run(
        [java_exe, "-cp", cp, "V21ScreensPatcher", target, mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    if proc.returncode != 0:
        return proc.returncode

    if check_only:
        return 0

    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()

    if replacements:
        rewrite_jar_deterministic(src_jar, out_jar, replacements)
        print(f"PATCHED [{target}] {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
    else:
        if out_jar != src_jar:
            out_jar.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_jar, out_jar)
        print(f"ALREADY_PATCHED [{target}] -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch stale MC 26.4 Screen/AbstractContainerScreen overrides across 6 mod JARs."
    )
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 patched, rc=1 needs patch, rc=2 precond fail)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    ap.add_argument("--adastra-jar", type=pathlib.Path, default=None)
    ap.add_argument("--adastra-out", type=pathlib.Path, default=None)
    ap.add_argument("--naturalist-jar", type=pathlib.Path, default=None)
    ap.add_argument("--naturalist-out", type=pathlib.Path, default=None)
    ap.add_argument("--undergarden-jar", type=pathlib.Path, default=None)
    ap.add_argument("--undergarden-out", type=pathlib.Path, default=None)
    ap.add_argument("--iv-jar", type=pathlib.Path, default=None)
    ap.add_argument("--iv-out", type=pathlib.Path, default=None)
    ap.add_argument("--vs2-jar", type=pathlib.Path, default=None)
    ap.add_argument("--vs2-out", type=pathlib.Path, default=None)
    ap.add_argument("--pointblank-jar", type=pathlib.Path, default=None)
    ap.add_argument("--pointblank-out", type=pathlib.Path, default=None)
    args = ap.parse_args(argv)

    jobs: list[tuple[str, pathlib.Path, pathlib.Path]] = []
    for key in ("adastra", "naturalist", "undergarden", "iv", "vs2", "pointblank"):
        src = getattr(args, f"{key}_jar")
        out = getattr(args, f"{key}_out")
        if src is not None:
            jobs.append((key, src, out if out is not None else src))

    if not jobs:
        sys.stderr.write("PRECOND_FAIL: specify at least one --<mod>-jar target\n")
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    worst_rc = 0
    with tempfile.TemporaryDirectory(prefix="v21_screens_26_4_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        for target, src, out in jobs:
            rc = process_target(target, src, out, args.check, work, classes_dir, asm_cp, java_exe)
            if rc == 2:
                return 2
            if rc != 0 and worst_rc == 0:
                worst_rc = rc
    return worst_rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
