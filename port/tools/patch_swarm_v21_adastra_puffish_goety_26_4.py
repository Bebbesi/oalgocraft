#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for PR #303 covering three mod JARs:

1. AdAstra-Suite-26.4.jar (18 classes, preserving PR #290 & PR #293):
   - 6 BlockEntityRenderers (Energizer, Flag, Globe, GravityNormalizer,
     OxygenDistributor, SlidingDoor): add MC 26.4 createRenderState() and
     submit(BlockEntityRenderState, PoseStack, SubmitNodeCollector, CameraRenderState)
     eliminating 12 AbstractMethodErrors when placing/viewing those blocks.
   - 2 ParticleProviders (LargeFlameParticle$Provider, OxygenBubbleParticle$Provider):
     add MC 26.4 9-arg createParticle(..., RandomSource) delegating to existing 8-arg.
   - GlacianRam: add MC 26.4 Shearable.shear(ServerLevel, SoundSource, ItemStack)
     delegating to shear(SoundSource).
   - LunarianWanderingTraderSpawner: add MC 26.4 CustomSpawner.tick(ServerLevel, boolean)
     delegating to tick(ServerLevel, boolean, true).
   - 8 GUI/Widget classes (9 dead MC 1.21 overrides bridged to MC 26.4):
     * ClientCompat$AbstractContainerCursorScreen.mouseReleased(MouseButtonEvent)
     * MachineScreen.mouseReleased(MouseButtonEvent)
     * GravityNormalizerScreen.mouseDragged(MouseButtonEvent, double, double)
     * ContainerWidget.mouseClicked(MouseButtonEvent, boolean)
     * RadioList$RadioEntry.mouseClicked(MouseButtonEvent, boolean)
     * GravitySlider.extractWidgetRenderState(GuiGraphicsExtractor)
     * PressableImageButton.extractContents(GuiGraphicsExtractor)
     * LabeledImageButton.extractContents(GuiGraphicsExtractor) + replace
       Pass37ClientCompat.buttonRenderNoop in renderWidget with super.extractContents.

2. Puffish-Suite-26.4.jar (1 class):
   - SkillsScreen.applyChangesWithLimits: guard both Math.clamp(long, int, int) calls
     via oalgo$safeClamp so min > max when zoomed out returns midpoint instead of
     throwing IllegalArgumentException.

3. goety-3.2.3.jar (1 patched class + 1 client-only helper class):
   - AllyTrampler.tickRidden: guard LocalPlayer jump check behind level().isClientSide()
     and isolate LocalPlayer/ClientInput bytecode in AllyTrampler$OalgoClientJump so
     dedicated server never loads client classes.

Uses ClassWriter.COMPUTE_MAXS with explicit StackMapTable FrameNodes only.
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
        "earth/terrarium/adastra/client/renderers/blocks/EnergizerBlockEntityRenderer.class",
        "earth/terrarium/adastra/client/renderers/blocks/FlagBlockEntityRenderer.class",
        "earth/terrarium/adastra/client/renderers/blocks/GlobeBlockEntityRenderer.class",
        "earth/terrarium/adastra/client/renderers/blocks/GravityNormalizerBlockEntityRenderer.class",
        "earth/terrarium/adastra/client/renderers/blocks/OxygenDistributorBlockEntityRenderer.class",
        "earth/terrarium/adastra/client/renderers/blocks/SlidingDoorBlockEntityRenderer.class",
        "earth/terrarium/adastra/client/particle/LargeFlameParticle$Provider.class",
        "earth/terrarium/adastra/client/particle/OxygenBubbleParticle$Provider.class",
        "earth/terrarium/adastra/common/entities/mob/GlacianRam.class",
        "earth/terrarium/adastra/common/entities/mob/lunarians/LunarianWanderingTraderSpawner.class",
        "earth/terrarium/adastra/compat264/ClientCompat$AbstractContainerCursorScreen.class",
        "earth/terrarium/adastra/client/screens/base/MachineScreen.class",
        "earth/terrarium/adastra/client/screens/machines/GravityNormalizerScreen.class",
        "earth/terrarium/adastra/client/components/base/ContainerWidget.class",
        "earth/terrarium/adastra/client/radio/screen/RadioList$RadioEntry.class",
        "earth/terrarium/adastra/client/components/GravitySlider.class",
        "earth/terrarium/adastra/client/components/PressableImageButton.class",
        "earth/terrarium/adastra/client/components/LabeledImageButton.class",
    ),
    "puffish": (
        "net/puffish/skillsmod/client/gui/SkillsScreen.class",
    ),
    "goety": (
        "com/Polarice3/Goety/common/entities/ally/illager/raider/AllyTrampler.class",
        "com/Polarice3/Goety/common/entities/ally/illager/raider/AllyTrampler$OalgoClientJump.class",
    ),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21Pr303Patcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String G = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String GD = "L" + G + ";";
    static final String D_G = "(" + GD + ")V";
    static final String D_GIIF = "(" + GD + "IIF)V";

    static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    static final String MBED = "L" + MBE + ";";
    static final String D_MREL_1 = "(" + MBED + ")Z";
    static final String D_MCLK_2 = "(" + MBED + "Z)Z";
    static final String D_MDRG_3 = "(" + MBED + "DD)Z";

    static final String BER_STATE = "net/minecraft/client/renderer/blockentity/state/BlockEntityRenderState";
    static final String D_BER_CREATE = "()L" + BER_STATE + ";";
    static final String D_BER_SUBMIT = "(L" + BER_STATE + ";Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";

    static final String D_PARTICLE_8 = "(Lnet/minecraft/core/particles/ParticleOptions;Lnet/minecraft/client/multiplayer/ClientLevel;DDDDDD)Lnet/minecraft/client/particle/Particle;";
    static final String D_PARTICLE_9 = "(Lnet/minecraft/core/particles/ParticleOptions;Lnet/minecraft/client/multiplayer/ClientLevel;DDDDDDLnet/minecraft/util/RandomSource;)Lnet/minecraft/client/particle/Particle;";

    static final String D_SHEAR_1 = "(Lnet/minecraft/sounds/SoundSource;)V";
    static final String D_SHEAR_3 = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/sounds/SoundSource;Lnet/minecraft/world/item/ItemStack;)V";

    static final String D_SPAWNER_3 = "(Lnet/minecraft/server/level/ServerLevel;ZZ)I";
    static final String D_SPAWNER_2 = "(Lnet/minecraft/server/level/ServerLevel;Z)V";

    static final String ACS = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    static final String ACS_CURSOR = "earth/terrarium/adastra/compat264/ClientCompat$AbstractContainerCursorScreen";
    static final String MACHINE_SCREEN = "earth/terrarium/adastra/client/screens/base/MachineScreen";
    static final String GRAV_SCREEN = "earth/terrarium/adastra/client/screens/machines/GravityNormalizerScreen";
    static final String CONTAINER_WIDGET = "earth/terrarium/adastra/client/components/base/ContainerWidget";
    static final String ABS_CONTAINER_EH = "net/minecraft/client/gui/components/events/AbstractContainerEventHandler";
    static final String RADIO_ENTRY = "earth/terrarium/adastra/client/radio/screen/RadioList$RadioEntry";
    static final String GRAV_SLIDER = "earth/terrarium/adastra/client/components/GravitySlider";
    static final String PRESS_BTN = "earth/terrarium/adastra/client/components/PressableImageButton";
    static final String LABEL_BTN = "earth/terrarium/adastra/client/components/LabeledImageButton";
    static final String IMAGE_BTN = "net/minecraft/client/gui/components/ImageButton";
    static final String PASS37 = "earth/terrarium/adastra/client/compat264/Pass37ClientCompat";

    static final String[] ADASTRA_BERS = {
        "earth/terrarium/adastra/client/renderers/blocks/EnergizerBlockEntityRenderer",
        "earth/terrarium/adastra/client/renderers/blocks/FlagBlockEntityRenderer",
        "earth/terrarium/adastra/client/renderers/blocks/GlobeBlockEntityRenderer",
        "earth/terrarium/adastra/client/renderers/blocks/GravityNormalizerBlockEntityRenderer",
        "earth/terrarium/adastra/client/renderers/blocks/OxygenDistributorBlockEntityRenderer",
        "earth/terrarium/adastra/client/renderers/blocks/SlidingDoorBlockEntityRenderer",
    };

    static final String[] ADASTRA_PARTICLES = {
        "earth/terrarium/adastra/client/particle/LargeFlameParticle$Provider",
        "earth/terrarium/adastra/client/particle/OxygenBubbleParticle$Provider",
    };

    static final String GLACIAN_RAM = "earth/terrarium/adastra/common/entities/mob/GlacianRam";
    static final String LUNARIAN_SPAWNER = "earth/terrarium/adastra/common/entities/mob/lunarians/LunarianWanderingTraderSpawner";

    static final String SKILLS_SCREEN = "net/puffish/skillsmod/client/gui/SkillsScreen";
    static final String ALLY_TRAMPLER = "com/Polarice3/Goety/common/entities/ally/illager/raider/AllyTrampler";
    static final String ALLY_JUMP_HELPER = "com/Polarice3/Goety/common/entities/ally/illager/raider/AllyTrampler$OalgoClientJump";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21Pr303Patcher <target> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "adastra" -> patchAdAstra(inDir, outDir, checkOnly);
            case "puffish" -> patchPuffish(inDir, outDir, checkOnly);
            case "goety" -> patchGoety(inDir, outDir, checkOnly);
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
        return cn;
    }

    private static void writeClass(Path outDir, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(cn.name + ".class");
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static void requireMethod(ClassNode cn, String name, String desc) {
        if (findMethod(cn, name, desc) == null) {
            System.err.println("PRECOND_FAIL: missing method " + cn.name + "." + name + desc);
            System.exit(RC_PRECOND_FAIL);
        }
    }

    private static void emitRenderWidgetBridge(ClassNode cn, String bridgeName, int access) {
        MethodNode m = new MethodNode(access, bridgeName, D_G, null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "partialTicks", "()F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "renderWidget", D_GIIF, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
    }

    // =========================================================================
    // 1. AdAstra-Suite-26.4.jar
    // =========================================================================
    private static int patchAdAstra(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;

        // 1a. 6 BlockEntityRenderers: createRenderState() + submit(...)
        for (String berOwner : ADASTRA_BERS) {
            ClassNode cn = readClass(inDir, berOwner);
            if (!cn.interfaces.contains("net/minecraft/client/renderer/blockentity/BlockEntityRenderer")) {
                System.err.println("PRECOND_FAIL: " + berOwner + " does not implement BlockEntityRenderer");
                System.exit(RC_PRECOND_FAIL);
            }
            boolean changed = false;
            if (findMethod(cn, "createRenderState", D_BER_CREATE) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "createRenderState", D_BER_CREATE, null, null);
                InsnList il = m.instructions;
                il.add(new TypeInsnNode(Opcodes.NEW, BER_STATE));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BER_STATE, "<init>", "()V", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(m);
                changed = true;
            }
            if (findMethod(cn, "submit", D_BER_SUBMIT) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "submit", D_BER_SUBMIT, null, null);
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
                changed = true;
            }
            if (changed) {
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1b. 2 ParticleProviders: 9-arg createParticle(..., RandomSource) -> 8-arg
        for (String ppOwner : ADASTRA_PARTICLES) {
            ClassNode cn = readClass(inDir, ppOwner);
            requireMethod(cn, "createParticle", D_PARTICLE_8);
            if (findMethod(cn, "createParticle", D_PARTICLE_9) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "createParticle", D_PARTICLE_9, null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.DLOAD, 3));
                il.add(new VarInsnNode(Opcodes.DLOAD, 5));
                il.add(new VarInsnNode(Opcodes.DLOAD, 7));
                il.add(new VarInsnNode(Opcodes.DLOAD, 9));
                il.add(new VarInsnNode(Opcodes.DLOAD, 11));
                il.add(new VarInsnNode(Opcodes.DLOAD, 13));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "createParticle", D_PARTICLE_8, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1c. GlacianRam: shear(ServerLevel, SoundSource, ItemStack) -> shear(SoundSource)
        {
            ClassNode cn = readClass(inDir, GLACIAN_RAM);
            requireMethod(cn, "shear", D_SHEAR_1);
            if (findMethod(cn, "shear", D_SHEAR_3) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "shear", D_SHEAR_3, null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "shear", D_SHEAR_1, false));
                il.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1d. LunarianWanderingTraderSpawner: tick(ServerLevel, boolean) -> tick(ServerLevel, boolean, true)
        {
            ClassNode cn = readClass(inDir, LUNARIAN_SPAWNER);
            requireMethod(cn, "tick", D_SPAWNER_3);
            if (findMethod(cn, "tick", D_SPAWNER_2) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "tick", D_SPAWNER_2, null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "tick", D_SPAWNER_3, false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1e. ClientCompat$AbstractContainerCursorScreen: mouseReleased(MouseButtonEvent)
        {
            ClassNode cn = readClass(inDir, ACS_CURSOR);
            requireMethod(cn, "mouseReleased", "(DDI)Z");
            if (findMethod(cn, "mouseReleased", D_MREL_1) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseReleased", D_MREL_1, null, null);
                InsnList il = m.instructions;
                LabelNode fallthrough = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "x", "()D", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "y", "()D", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "button", "()I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "mouseReleased", "(DDI)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, fallthrough));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(fallthrough);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ACS, "mouseReleased", D_MREL_1, false));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1f. MachineScreen: mouseReleased(MouseButtonEvent) -> setFocused(null); super.mouseReleased(e)
        {
            ClassNode cn = readClass(inDir, MACHINE_SCREEN);
            requireMethod(cn, "mouseReleased", "(DDI)Z");
            if (findMethod(cn, "mouseReleased", D_MREL_1) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseReleased", D_MREL_1, null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setFocused", "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ACS_CURSOR, "mouseReleased", D_MREL_1, false));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1g. GravityNormalizerScreen: mouseDragged(MouseButtonEvent, DD) -> slider.mouseDragged + super.mouseDragged
        {
            ClassNode cn = readClass(inDir, GRAV_SCREEN);
            requireMethod(cn, "mouseDragged", "(DDIDD)Z");
            if (findMethod(cn, "mouseDragged", D_MDRG_3) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseDragged", D_MDRG_3, null, null);
                InsnList il = m.instructions;
                LabelNode afterSlider = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slider", "Lnet/minecraft/client/gui/components/AbstractSliderButton;"));
                il.add(new JumpInsnNode(Opcodes.IFNULL, afterSlider));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slider", "Lnet/minecraft/client/gui/components/AbstractSliderButton;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/AbstractSliderButton", "isFocused", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, afterSlider));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slider", "Lnet/minecraft/client/gui/components/AbstractSliderButton;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.DLOAD, 2));
                il.add(new VarInsnNode(Opcodes.DLOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/AbstractSliderButton", "mouseDragged", D_MDRG_3, false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(afterSlider);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.DLOAD, 2));
                il.add(new VarInsnNode(Opcodes.DLOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MACHINE_SCREEN, "mouseDragged", D_MDRG_3, false));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1h. ContainerWidget: mouseClicked(MouseButtonEvent, Z) -> this.active && super.mouseClicked(e, dbl)
        {
            ClassNode cn = readClass(inDir, CONTAINER_WIDGET);
            requireMethod(cn, "mouseClicked", "(DDI)Z");
            if (findMethod(cn, "mouseClicked", D_MCLK_2) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseClicked", D_MCLK_2, null, null);
                InsnList il = m.instructions;
                LabelNode retFalse = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "active", "Z"));
                il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ABS_CONTAINER_EH, "mouseClicked", D_MCLK_2, false));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(retFalse);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1i. RadioList$RadioEntry: mouseClicked(MouseButtonEvent, Z) -> mouseClicked(x, y, button)
        {
            ClassNode cn = readClass(inDir, RADIO_ENTRY);
            requireMethod(cn, "mouseClicked", "(DDI)Z");
            if (findMethod(cn, "mouseClicked", D_MCLK_2) == null) {
                MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseClicked", D_MCLK_2, null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "x", "()D", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "y", "()D", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "button", "()I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "mouseClicked", "(DDI)Z", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(m);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1j. GravitySlider: extractWidgetRenderState(G) -> renderWidget(G, mx, my, pt)
        {
            ClassNode cn = readClass(inDir, GRAV_SLIDER);
            requireMethod(cn, "renderWidget", D_GIIF);
            if (findMethod(cn, "extractWidgetRenderState", D_G) == null) {
                emitRenderWidgetBridge(cn, "extractWidgetRenderState", Opcodes.ACC_PUBLIC);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1k. PressableImageButton: extractContents(G) -> renderWidget(G, mx, my, pt)
        {
            ClassNode cn = readClass(inDir, PRESS_BTN);
            requireMethod(cn, "renderWidget", D_GIIF);
            if (findMethod(cn, "extractContents", D_G) == null) {
                emitRenderWidgetBridge(cn, "extractContents", Opcodes.ACC_PUBLIC);
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        // 1l. LabeledImageButton: replace buttonRenderNoop in renderWidget with super.extractContents + bridge extractContents(G)
        {
            ClassNode cn = readClass(inDir, LABEL_BTN);
            MethodNode rw = findMethod(cn, "renderWidget", D_GIIF);
            if (rw == null) {
                System.err.println("PRECOND_FAIL: missing LabeledImageButton.renderWidget");
                System.exit(RC_PRECOND_FAIL);
            }
            boolean changed = false;
            boolean foundNoop = false;
            boolean foundSuper = false;
            for (AbstractInsnNode insn = rw.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKESTATIC && PASS37.equals(mi.owner)
                            && "buttonRenderNoop".equals(mi.name)
                            && ("(Ljava/lang/Object;" + GD + "IIF)V").equals(mi.desc)) {
                        foundNoop = true;
                        InsnList repl = new InsnList();
                        repl.add(new InsnNode(Opcodes.POP)); // pt
                        repl.add(new InsnNode(Opcodes.POP)); // my
                        repl.add(new InsnNode(Opcodes.POP)); // mx
                        repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IMAGE_BTN, "extractContents", D_G, false));
                        rw.instructions.insertBefore(mi, repl);
                        AbstractInsnNode next = mi.getNext();
                        rw.instructions.remove(mi);
                        insn = next != null ? next.getPrevious() : rw.instructions.getLast();
                        changed = true;
                    } else if (mi.getOpcode() == Opcodes.INVOKESPECIAL && IMAGE_BTN.equals(mi.owner)
                            && "extractContents".equals(mi.name) && D_G.equals(mi.desc)) {
                        foundSuper = true;
                    }
                }
            }
            if (!foundNoop && !foundSuper) {
                System.err.println("PRECOND_FAIL: LabeledImageButton.renderWidget lacks buttonRenderNoop or super.extractContents");
                System.exit(RC_PRECOND_FAIL);
            }
            if (findMethod(cn, "extractContents", D_G) == null) {
                emitRenderWidgetBridge(cn, "extractContents", Opcodes.ACC_PUBLIC);
                changed = true;
            }
            if (changed) {
                pending++;
                if (!checkOnly) writeClass(outDir, cn);
            }
        }

        return pending;
    }

    // =========================================================================
    // 2. Puffish-Suite-26.4.jar: SkillsScreen.applyChangesWithLimits safe clamp
    // =========================================================================
    private static int patchPuffish(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, SKILLS_SCREEN);
        MethodNode m = findMethod(cn, "applyChangesWithLimits", "(IIFLnet/puffish/skillsmod/client/data/ClientCategoryData;)V");
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing SkillsScreen.applyChangesWithLimits");
            System.exit(RC_PRECOND_FAIL);
        }

        int mathClampCalls = 0;
        int safeClampCalls = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && "(JII)I".equals(mi.desc)) {
                if ("java/lang/Math".equals(mi.owner) && "clamp".equals(mi.name)) {
                    mathClampCalls++;
                    mi.owner = SKILLS_SCREEN;
                    mi.name = "oalgo$safeClamp";
                } else if (SKILLS_SCREEN.equals(mi.owner) && "oalgo$safeClamp".equals(mi.name)) {
                    safeClampCalls++;
                }
            }
        }

        boolean hasHelper = findMethod(cn, "oalgo$safeClamp", "(JII)I") != null;
        if (mathClampCalls == 0 && safeClampCalls == 2 && hasHelper) {
            return 0;
        }
        if (mathClampCalls != 2) {
            System.err.println("PRECOND_FAIL: expected 2 Math.clamp(JII)I calls in applyChangesWithLimits, found math=" + mathClampCalls + " safe=" + safeClampCalls);
            System.exit(RC_PRECOND_FAIL);
        }

        if (!hasHelper) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeClamp", "(JII)I", null, null);
            InsnList il = h.instructions;
            LabelNode normalClamp = new LabelNode();
            // if (min > max) return (int)(((long)min + (long)max) / 2L);
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, normalClamp));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new LdcInsnNode(2L));
            il.add(new InsnNode(Opcodes.LDIV));
            il.add(new InsnNode(Opcodes.L2I));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(normalClamp);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        if (!checkOnly) {
            writeClass(outDir, cn);
        }
        return 1;
    }

    // =========================================================================
    // 3. goety-3.2.3.jar: AllyTrampler.tickRidden server LocalPlayer leak
    // =========================================================================
    private static int patchGoety(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, ALLY_TRAMPLER);
        MethodNode m = findMethod(cn, "tickRidden", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/phys/Vec3;)V");
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing AllyTrampler.tickRidden");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean alreadyCallsHelper = false;
        TypeInsnNode instOfNode = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && ALLY_JUMP_HELPER.equals(mi.owner) && "isJumping".equals(mi.name)) {
                alreadyCallsHelper = true;
            }
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                    && "net/minecraft/client/player/LocalPlayer".equals(ti.desc)) {
                instOfNode = ti;
            }
        }

        boolean helperExists = Files.isRegularFile(inDir.resolve(ALLY_JUMP_HELPER + ".class"));
        if (alreadyCallsHelper && instOfNode == null && helperExists) {
            return 0;
        }
        if (instOfNode == null) {
            System.err.println("PRECOND_FAIL: AllyTrampler.tickRidden lacks expected instanceof LocalPlayer");
            System.exit(RC_PRECOND_FAIL);
        }

        // Verify exact sequence: ALOAD 1; INSTANCEOF LocalPlayer; IFEQ L; ALOAD 1; CHECKCAST LocalPlayer;
        // ASTORE 4; ALOAD 4; GETFIELD input; GETFIELD keyPresses; INVOKEVIRTUAL jump()Z; IFEQ L
        AbstractInsnNode startNode = instOfNode.getPrevious();
        if (!(startNode instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 1)) {
            System.err.println("PRECOND_FAIL: unexpected insn before instanceof LocalPlayer");
            System.exit(RC_PRECOND_FAIL);
        }
        AbstractInsnNode n1 = instOfNode.getNext();
        if (!(n1 instanceof JumpInsnNode) || n1.getOpcode() != Opcodes.IFEQ) {
            System.err.println("PRECOND_FAIL: expected IFEQ after instanceof LocalPlayer");
            System.exit(RC_PRECOND_FAIL);
        }
        JumpInsnNode ifeq1 = (JumpInsnNode) n1;
        LabelNode skipTarget = ifeq1.label;

        // Walk forward up to the matching IFEQ skipTarget after Input.jump()Z
        JumpInsnNode ifeq2 = null;
        int steps = 0;
        for (AbstractInsnNode cur = ifeq1.getNext(); cur != null && steps < 16; cur = cur.getNext(), steps++) {
            if (cur instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ && j.label == skipTarget) {
                AbstractInsnNode prev = j.getPrevious();
                if (prev instanceof MethodInsnNode mi && "net/minecraft/world/entity/player/Input".equals(mi.owner)
                        && "jump".equals(mi.name) && "()Z".equals(mi.desc)) {
                    ifeq2 = j;
                    break;
                }
            }
        }
        if (ifeq2 == null) {
            System.err.println("PRECOND_FAIL: could not match Input.jump()Z + IFEQ skipTarget in AllyTrampler.tickRidden");
            System.exit(RC_PRECOND_FAIL);
        }

        if (!checkOnly) {
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLY_TRAMPLER, "level", "()Lnet/minecraft/world/level/Level;", false));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            repl.add(new JumpInsnNode(Opcodes.IFEQ, skipTarget));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ALLY_JUMP_HELPER, "isJumping", "(Lnet/minecraft/world/entity/player/Player;)Z", false));
            repl.add(new JumpInsnNode(Opcodes.IFEQ, skipTarget));

            m.instructions.insertBefore(startNode, repl);
            AbstractInsnNode cur = startNode;
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                boolean done = (cur == ifeq2);
                m.instructions.remove(cur);
                if (done) break;
                cur = next;
            }

            // Strip any LocalVariableNode referencing LocalPlayer so AllyTrampler.class has 0 client-class refs
            if (m.localVariables != null) {
                m.localVariables.removeIf(lv -> lv.desc != null && lv.desc.contains("net/minecraft/client/"));
            }

            writeClass(outDir, cn);

            // Emit standalone client-only helper class AllyTrampler$OalgoClientJump
            ClassNode helper = new ClassNode();
            helper.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                    ALLY_JUMP_HELPER, null, "java/lang/Object", null);
            MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            ctor.instructions.add(new InsnNode(Opcodes.RETURN));
            helper.methods.add(ctor);

            MethodNode jm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isJumping",
                    "(Lnet/minecraft/world/entity/player/Player;)Z", null, null);
            InsnList jil = jm.instructions;
            LabelNode notJumping = new LabelNode();
            jil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            jil.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/player/LocalPlayer"));
            jil.add(new JumpInsnNode(Opcodes.IFEQ, notJumping));
            jil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            jil.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/player/LocalPlayer"));
            jil.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/LocalPlayer", "input", "Lnet/minecraft/client/player/ClientInput;"));
            jil.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/ClientInput", "keyPresses", "Lnet/minecraft/world/entity/player/Input;"));
            jil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Input", "jump", "()Z", false));
            jil.add(new InsnNode(Opcodes.IRETURN));
            jil.add(notJumping);
            jil.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            jil.add(new InsnNode(Opcodes.ICONST_0));
            jil.add(new InsnNode(Opcodes.IRETURN));
            helper.methods.add(jm);
            writeClass(outDir, helper);
        }

        return 1;
    }
}
'''


def find_java_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / f"{name}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} on PATH or JAVA_HOME")


def find_asm_classpath(asm_dir: str | None) -> str:
    search_roots: list[pathlib.Path] = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    home = pathlib.Path.home()
    search_roots.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            pathlib.Path(r"C:\Users\ludov\Documents\OalgoCraft Server\libraries\org\ow2\asm"),
            pathlib.Path(r"C:\oalgocraft\_build"),
        ]
    )
    asm_jar = None
    tree_jar = None
    for root in search_roots:
        if not root.is_dir():
            continue
        if asm_jar is None:
            for p in sorted(root.rglob("asm-9.*.jar"), reverse=True):
                if "tree" not in p.name and "commons" not in p.name and "util" not in p.name and "analysis" not in p.name:
                    asm_jar = p
                    break
        if tree_jar is None:
            for p in sorted(root.rglob("asm-tree-9.*.jar"), reverse=True):
                tree_jar = p
                break
        if asm_jar is not None and tree_jar is not None:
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

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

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
    java_src = work_dir / "V21Pr303Patcher.java"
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
        [java_exe, "-cp", cp, "V21Pr303Patcher", target, mode, str(in_dir), str(out_dir)],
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
        description="Patch AdAstra AbstractMethodErrors + GUI overrides, Puffish SkillsScreen clamp, and Goety AllyTrampler server leak."
    )
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 patched, rc=1 needs patch, rc=2 precond fail)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    ap.add_argument("--adastra-jar", type=pathlib.Path, default=None)
    ap.add_argument("--adastra-out", type=pathlib.Path, default=None)
    ap.add_argument("--puffish-jar", type=pathlib.Path, default=None)
    ap.add_argument("--puffish-out", type=pathlib.Path, default=None)
    ap.add_argument("--goety-jar", type=pathlib.Path, default=None)
    ap.add_argument("--goety-out", type=pathlib.Path, default=None)
    args = ap.parse_args(argv)

    jobs: list[tuple[str, pathlib.Path, pathlib.Path]] = []
    for key in ("adastra", "puffish", "goety"):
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
    with tempfile.TemporaryDirectory(prefix="v21_pr303_26_4_") as td:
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
