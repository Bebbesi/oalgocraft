#!/usr/bin/env python3
"""Deterministic, idempotent Batch 5 (Tech, Storage, Logistics & Firearms) 26.4 patcher.

Usage:
    python patch_tech_26_4.py --check
    python patch_tech_26_4.py --apply
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from jar_tools import find_asm_jars as _find_asm_jars

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
MODS_DIR = CLIENT_DIR / "game" / "mods"
MC_JAR = CLIENT_DIR / "versions" / "26.4" / "26.4.jar"
NF_JAR = CLIENT_DIR / "libraries" / "net" / "neoforged" / "neoforge" / "26.4.0.32-beta" / "neoforge-26.4.0.32-beta-universal.jar"
ASM_DIR = CLIENT_DIR / "libraries" / "org" / "ow2" / "asm"
JAVAC_EXE = Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe")
JAVA_EXE = CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe"

# Strict list of 58 Batch 5 jars (SPEC.md §5)
BATCH_5_JARS = [
    "Applied-Mekanistics-1.6.0+26.4.jar",
    "arseng-2.1.1-beta.jar",
    "bellsandwhistles-0.4.7-1.21.1.jar",
    "BrandonsCore-26.4-3.2.1.9999.jar",
    "bronze-neoforge-2.3.0+26.4.jar",
    "buildinggadgets2-26.4.0.1.jar",
    "BuildingWands_3.3.5_release_neoforge_26.4.jar",
    "cc-tweaked-26.4-forge-1.122.0.jar",
    "chunkloaders-1.2.9-neoforge-mc26.4.jar",
    "Chunky-NeoForge-1.5.120.jar",
    "CodeChickenLib-26.4-4.6.1.1.jar",
    "compactmachines-neoforge-7.0.89.jar",
    "CompactMekanismMachinesPlus-26.4-0.4.2.jar",
    "copycats-3.0.11+mc.26.4-neoforge.jar",
    "Create Encased-26.4-1.10.1-fix1.jar",
    "create-26.4-6.0.11.jar",
    "create-dragons-plus-1.11.9.jar",
    "create-enchantment-industry-2.5.4b.jar",
    "create-new-age-1.2.1+neoforge-mc26.4.jar",
    "create_bb-1.0.8.jar",
    "create_connected-1.3.4-mc1.21.1.jar",
    "create_power_loader-2.0.5-mc1.21.1.jar",
    "createaddition-1.7.3.jar",
    "createdeco-2.1.4.jar",
    "createdieselgenerators-1.21.1-1.3.16.jar",
    "createoreexcavation-26.4-1.6.8.jar",
    "Draconic-Evolution-26.4-3.1.4.9999.jar",
    "easy_mob_farm-neoforge-26.4-11.2.0.jar",
    "effortlessbuilding-neoforge-26.4-4.3.jar",
    "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar",
    "ExtremeReactors2-26.4-2.4.28.jar",
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
    "garnished-2.1.9.2+26.4.jar",
    "Immersive-Vehicles-26.4-24.0.0.jar",
    "jegn-1.8.5+neoforge26.4.jar",
    "just-hammers-neoforge-26.4.0.1.jar",
    "mekanism_lasers-1.1.10.3-c-prerelease.jar",
    "mekanism_turrets-26.4-2.2.4.jar",
    "mekanisticrouters-1.2.0.jar",
    "MekaWeapons-26.4-4.4.jar",
    "modular-routers-26.4.0.1.jar",
    "MoreMekanismProcessing-26.4-6.8.jar",
    "ntgl-26.4-3.1.8.jar",
    "oritech-2.0.0-exp18.jar",
    "pipez-neoforge-1.2.33+26.4.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
    "pointblank-neoforge-26.4-2.2.0.jar",
    "Powah-26.4.0-alpha.jar",
    "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
    "refinedstorage-neoforge-3.2.1-26.4.jar",
    "ritchiesprojectilelib-neoforge-26.4-2.1.2+mc26.4-neoforge.jar",
    "sliceanddice-4.3.4+26.4.jar",
    "StorageDrawers-neoforge-26.4.0.2.jar",
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
    "toms_storage-26.4-2.13.0.jar",
    "trashcans-1.1.2-neoforge-mc26.4.jar",
]


JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Batch5TechPatcher {
    private static boolean checkOnly = false;
    private static int neededCount = 0;
    private static int patchedCount = 0;

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Batch5TechPatcher <--check|--apply> <modsDir>");
            System.exit(2);
        }
        checkOnly = "--check".equals(args[0]);
        Path modsDir = Paths.get(args[1]);

        patchJar(modsDir.resolve("refinedstorage-neoforge-3.2.1-26.4.jar"),
                "com/refinedmods/refinedstorage/neoforge/ClientModInitializer.class",
                Batch5TechPatcher::patchRefinedStorage);

        patchJar(modsDir.resolve("oritech-2.0.0-exp18.jar"),
                "rearth/oritech/OritechClient.class",
                Batch5TechPatcher::patchOritech);

        patchJar(modsDir.resolve("Immersive-Vehicles-26.4-24.0.0.jar"),
                "mcinterface261/InterfaceLoader.class",
                Batch5TechPatcher::patchImmersiveVehicles);

        patchJar(modsDir.resolve("railways-0.3.0-beta.2+neoforge-mc26.4-local.jar"),
                "com/railwayteam/railways/util/ConditionalMixinManager.class",
                Batch5TechPatcher::patchRailwaysConditionalMixin);

        patchJar(modsDir.resolve("createdieselgenerators-1.21.1-1.3.16.jar"),
                "com/jesz/createdieselgenerators/events/ClientModEvents.class",
                Batch5TechPatcher::patchCdgClientModEvents);

        System.out.println("ASM_SUMMARY needed=" + neededCount + " patched=" + patchedCount);
        if (checkOnly && neededCount > 0) {
            System.exit(1);
        }
    }

    interface ClassPatcher {
        boolean transform(ClassNode cn);
    }

    private static void patchJar(Path jarPath, String classEntry, ClassPatcher patcher) throws Exception {
        if (!Files.exists(jarPath)) {
            throw new FileNotFoundException("Missing jar: " + jarPath);
        }
        byte[] origBytes = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(classEntry);
            if (e == null) {
                throw new IllegalStateException("Missing entry " + classEntry + " in " + jarPath);
            }
            try (InputStream is = zf.getInputStream(e)) {
                origBytes = is.readAllBytes();
            }
        }
        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        boolean changed = patcher.transform(cn);
        if (!changed) {
            System.out.println("[ASM OK] " + jarPath.getFileName() + " :: " + classEntry);
            return;
        }
        neededCount++;
        if (checkOnly) {
            System.out.println("[ASM NEEDS PATCH] " + jarPath.getFileName() + " :: " + classEntry);
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] newBytes = cw.toByteArray();
        // Verify bytecode with CheckClassAdapter
        ClassReader vr = new ClassReader(newBytes);
        vr.accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);

        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp_asm");
        try (ZipFile inZip = new ZipFile(jarPath.toFile());
             ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
            Enumeration<? extends ZipEntry> entries = inZip.entries();
            byte[] buf = new byte[65536];
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                ZipEntry outEntry = new ZipEntry(ze.getName());
                if (ze.getTime() > 0) outEntry.setTime(ze.getTime());
                if (ze.getName().equals(classEntry)) {
                    outEntry.setMethod(ZipEntry.DEFLATED);
                    outZip.putNextEntry(outEntry);
                    outZip.write(newBytes);
                    outZip.closeEntry();
                } else {
                    if (ze.getMethod() == ZipEntry.STORED) {
                        byte[] raw;
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(ze.getCrc());
                        outZip.putNextEntry(outEntry);
                        outZip.write(raw);
                        outZip.closeEntry();
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                        outZip.putNextEntry(outEntry);
                        try (InputStream is = inZip.getInputStream(ze)) {
                            int n;
                            while ((n = is.read(buf)) > 0) {
                                outZip.write(buf, 0, n);
                            }
                        }
                        outZip.closeEntry();
                    }
                }
            }
        }
        Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        patchedCount++;
        System.out.println("[ASM PATCHED] " + jarPath.getFileName() + " :: " + classEntry);
    }

    private static Handle metafactoryHandle() {
        return new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false
        );
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    // 1. Refined Storage: register 6 CustomUnbakedBlockStateModel codecs under NeoForgeClientRegistries$Keys.BLOCK_STATE_MODEL_TYPE
    private static boolean patchRefinedStorage(ClassNode cn) {
        if (hasMethod(cn, "kaira$registerBlockStateModels")) return false;
        MethodNode regMethod = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("onRegisterClientRegistries")
                    && mn.desc.equals("(Lnet/neoforged/neoforge/registries/RegisterEvent;)V")) {
                regMethod = mn;
                break;
            }
        }
        if (regMethod == null) throw new IllegalStateException("RS onRegisterClientRegistries not found");

        String helperDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;)V";
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "kaira$registerBlockStateModels", helperDesc, null, null);
        InsnList hl = helper.instructions;
        String[][] models = {
                {"cable", "com/refinedmods/refinedstorage/neoforge/networking/CableUnbakedBlockStateModel"},
                {"active_inactive_cable_part", "com/refinedmods/refinedstorage/neoforge/networking/ActiveInactiveCablePartUnbakedBlockStateModel"},
                {"cable_part", "com/refinedmods/refinedstorage/neoforge/networking/CablePartUnbakedBlockStateModel"},
                {"disk_interface", "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceUnbakedBlockStateModel"},
                {"portable_grid", "com/refinedmods/refinedstorage/neoforge/storage/portablegrid/PortableGridUnbakedBlockStateModel"},
                {"disk_drive", "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveUnbakedBlockStateModel"},
        };
        for (String[] m : models) {
            hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hl.add(new LdcInsnNode("refinedstorage"));
            hl.add(new LdcInsnNode(m[0]));
            hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/minecraft/resources/Identifier", "fromNamespaceAndPath",
                    "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
            hl.add(new FieldInsnNode(Opcodes.GETSTATIC, m[1], "MODEL_CODEC", "Lcom/mojang/serialization/MapCodec;"));
            hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "net/neoforged/neoforge/registries/RegisterEvent$RegisterHelper", "register",
                    "(Lnet/minecraft/resources/Identifier;Ljava/lang/Object;)V", true));
        }
        hl.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 4;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        InsnList inject = new InsnList();
        inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inject.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/neoforged/neoforge/client/registries/NeoForgeClientRegistries$Keys",
                "BLOCK_STATE_MODEL_TYPE", "Lnet/minecraft/resources/ResourceKey;"));
        inject.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;",
                metafactoryHandle(),
                Type.getMethodType("(Ljava/lang/Object;)V"),
                new Handle(Opcodes.H_INVOKESTATIC, cn.name, "kaira$registerBlockStateModels", helperDesc, false),
                Type.getMethodType(helperDesc)));
        inject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent", "register",
                "(Lnet/minecraft/resources/ResourceKey;Ljava/util/function/Consumer;)V", false));

        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode insn : regMethod.instructions) {
            if (insn.getOpcode() == Opcodes.RETURN) lastRet = insn;
        }
        if (lastRet == null) throw new IllegalStateException("No RETURN in RS onRegisterClientRegistries");
        regMethod.instructions.insertBefore(lastRet, inject);
        return true;
    }

    // 2. Oritech: register oritech:portable_tank under ClientRegistries.SPECIAL_MODEL_RENDERER_TYPE via modBus.addListener
    private static boolean patchOritech(ClassNode cn) {
        if (hasMethod(cn, "kaira$onRegisterClientRegistries")) return false;
        MethodNode initMethod = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("<init>")
                    && mn.desc.equals("(Lnet/neoforged/bus/api/IEventBus;Lnet/neoforged/fml/ModContainer;)V")) {
                initMethod = mn;
                break;
            }
        }
        if (initMethod == null) throw new IllegalStateException("OritechClient.<init> not found");

        String helperDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;)V";
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "kaira$registerSpecialRenderers", helperDesc, null, null);
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new LdcInsnNode("oritech"));
        hl.add(new LdcInsnNode("portable_tank"));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/minecraft/resources/Identifier", "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "rearth/oritech/client/renderers/PortableTankItemRenderer$Unbaked",
                "MAP_CODEC", "Lcom/mojang/serialization/MapCodec;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/neoforged/neoforge/registries/RegisterEvent$RegisterHelper", "register",
                "(Lnet/minecraft/resources/Identifier;Ljava/lang/Object;)V", true));
        hl.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 4;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        String regListenerDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent;)V";
        MethodNode listener = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "kaira$onRegisterClientRegistries", regListenerDesc, null, null);
        InsnList ll = listener.instructions;
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/minecraft/client/core/registries/ClientRegistries",
                "SPECIAL_MODEL_RENDERER_TYPE", "Lnet/minecraft/resources/ResourceKey;"));
        ll.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;",
                metafactoryHandle(),
                Type.getMethodType("(Ljava/lang/Object;)V"),
                new Handle(Opcodes.H_INVOKESTATIC, cn.name, "kaira$registerSpecialRenderers", helperDesc, false),
                Type.getMethodType(helperDesc)));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent", "register",
                "(Lnet/minecraft/resources/ResourceKey;Ljava/util/function/Consumer;)V", false));
        ll.add(new InsnNode(Opcodes.RETURN));
        listener.maxStack = 4;
        listener.maxLocals = 1;
        cn.methods.add(listener);

        InsnList inject = new InsnList();
        inject.add(new VarInsnNode(Opcodes.ALOAD, 1));
        inject.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;",
                metafactoryHandle(),
                Type.getMethodType("(Ljava/lang/Object;)V"),
                new Handle(Opcodes.H_INVOKESTATIC, cn.name, "kaira$onRegisterClientRegistries", regListenerDesc, false),
                Type.getMethodType(regListenerDesc)));
        inject.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/neoforged/bus/api/IEventBus", "addListener",
                "(Ljava/util/function/Consumer;)V", true));

        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode insn : initMethod.instructions) {
            if (insn.getOpcode() == Opcodes.RETURN) lastRet = insn;
        }
        if (lastRet == null) throw new IllegalStateException("No RETURN in OritechClient.<init>");
        initMethod.instructions.insertBefore(lastRet, inject);
        return true;
    }

    // 3. Immersive Vehicles: replace InterfaceManager.coreInterface.logError("Welcome to MTS VERSION: 25.0.0") with LOGGER.info(...)
    private static boolean patchImmersiveVehicles(ClassNode cn) {
        MethodNode initMethod = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("init")) {
                initMethod = mn;
                break;
            }
        }
        if (initMethod == null) throw new IllegalStateException("IV InterfaceLoader.init not found");

        boolean changed = false;
        for (AbstractInsnNode insn : initMethod.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc && "Welcome to MTS VERSION: 25.0.0".equals(ldc.cst)) {
                AbstractInsnNode prev = ldc.getPrevious();
                AbstractInsnNode next = ldc.getNext();
                if (prev instanceof FieldInsnNode fn && next instanceof MethodInsnNode mn) {
                    if (fn.owner.equals("minecrafttransportsimulator/mcinterface/InterfaceManager") && fn.name.equals("coreInterface")
                            && mn.owner.equals("minecrafttransportsimulator/mcinterface/IInterfaceCore") && mn.name.equals("logError")) {
                        initMethod.instructions.set(fn, new FieldInsnNode(
                                Opcodes.GETSTATIC, "mcinterface261/InterfaceLoader", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
                        initMethod.instructions.set(mn, new MethodInsnNode(
                                Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "info", "(Ljava/lang/String;)V", true));
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    // 4. Railways: guard compat.voicechat.ServerWorldUtilsMixin when ServerWorldUtils class is absent in runtime voicechat
    private static boolean patchRailwaysConditionalMixin(ClassNode cn) {
        MethodNode shouldApply = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("shouldApply") && mn.desc.equals("(Ljava/lang/String;)Z")) {
                shouldApply = mn;
                break;
            }
        }
        if (shouldApply == null) throw new IllegalStateException("Railways ConditionalMixinManager.shouldApply not found");
        for (AbstractInsnNode insn : shouldApply.instructions) {
            if (insn instanceof LdcInsnNode ldc && "de/maxhenkel/voicechat/voice/server/ServerWorldUtils.class".equals(ldc.cst)) {
                // Repair previously patched bytecode if FrameNode(F_SAME) at continueLabel is missing
                AbstractInsnNode cur = ldc.getNext();
                while (cur != null && !(cur instanceof JumpInsnNode)) {
                    cur = cur.getNext();
                }
                if (cur instanceof JumpInsnNode jmp && jmp.label != null) {
                    LabelNode target = jmp.label;
                    AbstractInsnNode after = target.getNext();
                    boolean hasFrame = false;
                    while (after != null && (after instanceof LabelNode || after instanceof LineNumberNode || after instanceof FrameNode)) {
                        if (after instanceof FrameNode) {
                            hasFrame = true;
                            break;
                        }
                        after = after.getNext();
                    }
                    if (!hasFrame) {
                        shouldApply.instructions.insert(target, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        return true;
                    }
                }
                return false;
            }
        }
        LabelNode continueLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new LdcInsnNode("com.railwayteam.railways.mixin.compat.voicechat.ServerWorldUtilsMixin"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, continueLabel));
        guard.add(new LdcInsnNode(Type.getObjectType("com/railwayteam/railways/util/ConditionalMixinManager")));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        guard.add(new LdcInsnNode("de/maxhenkel/voicechat/voice/server/ServerWorldUtils.class"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ClassLoader", "getResource", "(Ljava/lang/String;)Ljava/net/URL;", false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, continueLabel));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(continueLabel);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        shouldApply.instructions.insert(guard);
        return true;
    }

    // 5. Create Diesel Generators: register chemical_sprayer_projectile renderer under ClientRegistries.ENTITY_RENDERER
    // Guarded with EventPriority.LOWEST + !registry.containsKey(id) so Registrate's CDGEntityTypes.renderer(...) wins without duplicate crash.
    private static boolean patchCdgClientModEvents(ClassNode cn) {
        String helperDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;)V";
        String listenerDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent;)V";

        boolean hasHelper = false;
        boolean hasGuardedListener = false;
        for (MethodNode mn : cn.methods) {
            if ("kaira$registerEntityRenderers".equals(mn.name) && helperDesc.equals(mn.desc)) {
                hasHelper = true;
            } else if ("kaira$onRegisterClientRegistries".equals(mn.name) && listenerDesc.equals(mn.desc)) {
                boolean hasLowest = false;
                if (mn.visibleAnnotations != null) {
                    for (AnnotationNode an : mn.visibleAnnotations) {
                        if ("Lnet/neoforged/bus/api/SubscribeEvent;".equals(an.desc) && an.values != null) {
                            for (int i = 0; i + 1 < an.values.size(); i += 2) {
                                if ("priority".equals(an.values.get(i)) && an.values.get(i + 1) instanceof String[] ev
                                        && ev.length == 2
                                        && "Lnet/neoforged/bus/api/EventPriority;".equals(ev[0])
                                        && "LOWEST".equals(ev[1])) {
                                    hasLowest = true;
                                }
                            }
                        }
                    }
                }
                boolean hasContainsKey = false;
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/core/Registry".equals(mi.owner)
                            && "containsKey".equals(mi.name)
                            && "(Lnet/minecraft/resources/Identifier;)Z".equals(mi.desc)) {
                        hasContainsKey = true;
                        break;
                    }
                }
                if (hasLowest && hasContainsKey) {
                    hasGuardedListener = true;
                }
            }
        }
        if (hasHelper && hasGuardedListener) return false;

        cn.methods.removeIf(mn -> "kaira$registerEntityRenderers".equals(mn.name)
                || "kaira$onRegisterClientRegistries".equals(mn.name));

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "kaira$registerEntityRenderers", helperDesc, null, null);
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new LdcInsnNode("createdieselgenerators"));
        hl.add(new LdcInsnNode("chemical_sprayer_projectile"));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/minecraft/resources/Identifier", "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        hl.add(new InvokeDynamicInsnNode("create",
                "()Lnet/minecraft/client/renderer/entity/EntityRendererProvider;",
                metafactoryHandle(),
                Type.getMethodType("(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)Lnet/minecraft/client/renderer/entity/EntityRenderer;"),
                new Handle(Opcodes.H_NEWINVOKESPECIAL,
                        "com/jesz/createdieselgenerators/content/tools/ChemicalSprayerProjectileRenderer",
                        "<init>",
                        "(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)V",
                        false),
                Type.getMethodType("(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)Lnet/minecraft/client/renderer/entity/EntityRenderer;")));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/neoforged/neoforge/registries/RegisterEvent$RegisterHelper", "register",
                "(Lnet/minecraft/resources/Identifier;Ljava/lang/Object;)V", true));
        hl.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 4;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        MethodNode listener = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "kaira$onRegisterClientRegistries", listenerDesc, null, null);
        listener.visibleAnnotations = new ArrayList<>();
        AnnotationNode subAnn = new AnnotationNode("Lnet/neoforged/bus/api/SubscribeEvent;");
        subAnn.visitEnum("priority", "Lnet/neoforged/bus/api/EventPriority;", "LOWEST");
        listener.visibleAnnotations.add(subAnn);
        LabelNode retLabel = new LabelNode();
        InsnList ll = listener.instructions;
        ll.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/minecraft/client/core/registries/ClientRegistries",
                "ENTITY_RENDERER", "Lnet/minecraft/resources/ResourceKey;"));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent", "getRegistryKey",
                "()Lnet/minecraft/resources/ResourceKey;", false));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        ll.add(new JumpInsnNode(Opcodes.IFEQ, retLabel));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent", "getRegistry",
                "()Lnet/minecraft/core/Registry;", false));
        ll.add(new LdcInsnNode("createdieselgenerators"));
        ll.add(new LdcInsnNode("chemical_sprayer_projectile"));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/minecraft/resources/Identifier", "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/Registry", "containsKey",
                "(Lnet/minecraft/resources/Identifier;)Z", true));
        ll.add(new JumpInsnNode(Opcodes.IFNE, retLabel));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/minecraft/client/core/registries/ClientRegistries",
                "ENTITY_RENDERER", "Lnet/minecraft/resources/ResourceKey;"));
        ll.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;",
                metafactoryHandle(),
                Type.getMethodType("(Ljava/lang/Object;)V"),
                new Handle(Opcodes.H_INVOKESTATIC, cn.name, "kaira$registerEntityRenderers", helperDesc, false),
                Type.getMethodType(helperDesc)));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent", "register",
                "(Lnet/minecraft/resources/ResourceKey;Ljava/util/function/Consumer;)V", false));
        ll.add(retLabel);
        ll.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ll.add(new InsnNode(Opcodes.RETURN));
        listener.maxStack = 4;
        listener.maxLocals = 1;
        cn.methods.add(listener);
        return true;
    }
}
'''


def run_asm_patcher(check_only: bool) -> int:
    asm_jars = _find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="kaira_b5_asm_") as td:
        td_path = Path(td)
        java_file = td_path / "Batch5TechPatcher.java"
        java_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        c_res = subprocess.run(
            [str(JAVAC_EXE), "--release", "21", "-cp", cp, "-d", str(td_path), str(java_file)],
            capture_output=True, text=True,
        )
        if c_res.returncode != 0:
            print("JAVAC FAILED:\n" + c_res.stdout + c_res.stderr, file=sys.stderr)
            return 2
        run_cp = str(td_path) + ";" + cp
        mode = "--check" if check_only else "--apply"
        r_res = subprocess.run(
            [str(JAVA_EXE), "-cp", run_cp, "Batch5TechPatcher", mode, str(MODS_DIR)],
            capture_output=True, text=True,
        )
        print(r_res.stdout.rstrip())
        if r_res.stderr:
            print(r_res.stderr.rstrip(), file=sys.stderr)
        return r_res.returncode


# ---------------------------------------------------------------------------
# Generic deterministic JAR updater
# ---------------------------------------------------------------------------
def update_jar(
    jar_name: str,
    check_only: bool,
    replacements: Dict[str, Optional[bytes]],
    problems: List[str],
    label: str = "",
) -> bool:
    """Apply deterministic additions/overwrites/deletions (None = delete) to jar_name."""
    if not replacements:
        return False
    jar_path = MODS_DIR / jar_name
    if not jar_path.exists():
        problems.append(f"MISSING JAR: {jar_name}")
        return False

    changed_keys: List[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        existing_names = set(zf.namelist())
        for k, v in replacements.items():
            if v is None:
                if k in existing_names:
                    changed_keys.append(k)
            else:
                if k not in existing_names or zf.read(k) != v:
                    changed_keys.append(k)

    if not changed_keys:
        return False

    tag = f"[{label}] " if label else ""
    if check_only:
        problems.append(f"{tag}{jar_name}: {len(changed_keys)} entry updates needed (e.g. {changed_keys[:4]})")
        return True

    tmp_path = jar_path.with_suffix(".jar.tmp_py")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
        handled: Set[str] = set()
        for info in zin.infolist():
            name = info.filename
            if name in replacements:
                handled.add(name)
                val = replacements[name]
                if val is None:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=(2026, 4, 1, 0, 0, 0))
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, val)
            else:
                data = zin.read(name)
                new_info = zipfile.ZipInfo(name, date_time=info.date_time)
                new_info.compress_type = zipfile.ZIP_DEFLATED if (name.endswith(".class") or info.compress_type != zipfile.ZIP_STORED) else zipfile.ZIP_STORED
                zout.writestr(new_info, data)
        for name, val in sorted(replacements.items()):
            if name not in handled and val is not None:
                new_info = zipfile.ZipInfo(name, date_time=(2026, 4, 1, 0, 0, 0))
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, val)

    os.replace(tmp_path, jar_path)
    print(f"[PY PATCHED] {tag}{jar_name}: {len(changed_keys)} entries updated")
    return True


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# 1. CreateDeco complete blockstates, block models & item assets
# ---------------------------------------------------------------------------
DECO_BRICK_COLORS = ["blue", "dean", "dusk", "pearl", "red", "scarlet", "umber", "verdant"]
DECO_BRICK_PREFIXES = ["", "corner_", "cracked_", "long_", "mossy_", "short_", "tiled_"]
DECO_DYE_COLORS = [
    "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray",
    "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black",
]
DECO_METALS_6 = ["andesite", "brass", "copper", "industrial_iron", "iron", "zinc"]
DECO_METALS_5 = ["andesite", "brass", "copper", "industrial_iron", "zinc"]
DECO_LAMP_COLORS = {
    "yellow": ("light_default", "light_default_off"),
    "red": ("light_redstone", "light_redstone_off"),
    "green": ("light_green", "light_green_off"),
    "blue": ("light_soul", "light_soul_off"),
}
DECO_DECALS = [
    "warning", "creeper", "skull", "flow", "ice", "radioactive",
    "top_left", "up", "top_right", "left", "cross", "right",
    "down_left", "down", "down_right", "fluid", "fire", "electrical",
    "fire_diamond", "no_entry",
]
DECO_COINSTACK_METALS = ["brass", "copper", "gold", "industrial_iron", "iron", "netherite", "zinc"]


def _stair_blockstate(model_base: str) -> dict:
    # Exact Minecraft 26.4 stair variant layout (40 states)
    rots = {
        ("east", "bottom", "straight"): (0, 0, False),
        ("west", "bottom", "straight"): (0, 180, True),
        ("south", "bottom", "straight"): (0, 90, True),
        ("north", "bottom", "straight"): (0, 270, True),
        ("east", "bottom", "outer_right"): (0, 0, False),
        ("west", "bottom", "outer_right"): (0, 180, True),
        ("south", "bottom", "outer_right"): (0, 90, True),
        ("north", "bottom", "outer_right"): (0, 270, True),
        ("east", "bottom", "outer_left"): (0, 270, True),
        ("west", "bottom", "outer_left"): (0, 90, True),
        ("south", "bottom", "outer_left"): (0, 0, False),
        ("north", "bottom", "outer_left"): (0, 180, True),
        ("east", "bottom", "inner_right"): (0, 0, False),
        ("west", "bottom", "inner_right"): (0, 180, True),
        ("south", "bottom", "inner_right"): (0, 90, True),
        ("north", "bottom", "inner_right"): (0, 270, True),
        ("east", "bottom", "inner_left"): (0, 270, True),
        ("west", "bottom", "inner_left"): (0, 90, True),
        ("south", "bottom", "inner_left"): (0, 0, False),
        ("north", "bottom", "inner_left"): (0, 180, True),
        ("east", "top", "straight"): (180, 0, True),
        ("west", "top", "straight"): (180, 180, True),
        ("south", "top", "straight"): (180, 90, True),
        ("north", "top", "straight"): (180, 270, True),
        ("east", "top", "outer_right"): (180, 90, True),
        ("west", "top", "outer_right"): (180, 270, True),
        ("south", "top", "outer_right"): (180, 180, True),
        ("north", "top", "outer_right"): (180, 0, True),
        ("east", "top", "outer_left"): (180, 0, True),
        ("west", "top", "outer_left"): (180, 180, True),
        ("south", "top", "outer_left"): (180, 90, True),
        ("north", "top", "outer_left"): (180, 270, True),
        ("east", "top", "inner_right"): (180, 90, True),
        ("west", "top", "inner_right"): (180, 270, True),
        ("south", "top", "inner_right"): (180, 180, True),
        ("north", "top", "inner_right"): (180, 0, True),
        ("east", "top", "inner_left"): (180, 0, True),
        ("west", "top", "inner_left"): (180, 180, True),
        ("south", "top", "inner_left"): (180, 90, True),
        ("north", "top", "inner_left"): (180, 270, True),
    }
    variants = {}
    for (facing, half, shape), (x, y, uv) in sorted(rots.items()):
        suffix = "" if shape == "straight" else ("_inner" if shape.startswith("inner") else "_outer")
        entry: Dict[str, object] = {"model": f"{model_base}{suffix}"}
        if x:
            entry["x"] = x
        if y:
            entry["y"] = y
        if uv:
            entry["uvlock"] = True
        variants[f"facing={facing},half={half},shape={shape}"] = entry
    return {"variants": variants}


def _door_blockstate(base: str) -> dict:
    # Exact Minecraft 26.4 door variant layout (32 states)
    facing_y = {"east": 0, "south": 90, "west": 180, "north": 270}
    variants = {}
    for f, fy in sorted(facing_y.items()):
        for half in ("lower", "upper"):
            for hinge in ("left", "right"):
                for op in ("false", "true"):
                    m = f"{base}_{'bottom' if half == 'lower' else 'top'}_{hinge}"
                    y = fy
                    if op == "true":
                        m += "_open"
                        y = (fy + (90 if hinge == "left" else 270)) % 360
                    entry: Dict[str, object] = {"model": m}
                    if y:
                        entry["y"] = y
                    variants[f"facing={f},half={half},hinge={hinge},open={op}"] = entry
    return {"variants": variants}


def _trapdoor_blockstate(base: str) -> dict:
    # Uses multipart so facing,half,open match cleanly regardless of waterlogged/powered
    facing_y = {"north": 0, "east": 90, "south": 180, "west": 270}
    parts = []
    for f, fy in facing_y.items():
        for half in ("bottom", "top"):
            parts.append({"when": {"facing": f, "half": half, "open": "false"}, "apply": {"model": f"{base}_{half}"}})
            apply_open: Dict[str, object] = {"model": f"{base}_open"}
            if fy:
                apply_open["y"] = fy
            parts.append({"when": {"facing": f, "half": half, "open": "true"}, "apply": apply_open})
    return {"multipart": parts}


def build_createdeco_replacements(existing_names: Set[str], zread: Callable[[str], bytes]) -> Dict[str, Optional[bytes]]:
    rep: Dict[str, Optional[bytes]] = {}
    # 1. Remove invalid uppercase PNG
    if "assets/createdeco/textures/block/palettes/decals/BLANK_decal_dont_use.png" in existing_names:
        rep["assets/createdeco/textures/block/palettes/decals/BLANK_decal_dont_use.png"] = None

    # 2. Fix broken particle refs in existing catwalk/facade templates and 12 catwalk_stairs_rail_* models
    for m in DECO_METALS_6:
        for side in ("left", "right"):
            p = f"assets/createdeco/models/block/{m}_catwalk_stairs_rail_{side}.json"
            if p in existing_names:
                obj = json.loads(zread(p).decode("utf-8"))
                tex = obj.setdefault("textures", {})
                fixed_p = f"createdeco:block/palettes/catwalks/{m}_catwalk_rail"
                if tex.get("particle") != fixed_p:
                    tex["particle"] = fixed_p
                    rep[p] = dump_json(obj)
    for p, pt in [
        ("assets/createdeco/models/block/catwalk_top.json", "createdeco:block/palettes/catwalks/andesite_catwalk"),
        ("assets/createdeco/models/block/catwalk_rail.json", "createdeco:block/palettes/catwalks/andesite_catwalk_rail"),
        ("assets/createdeco/models/block/facade.json", "createdeco:block/palettes/catwalks/andesite_catwalk"),
    ]:
        if p in existing_names:
            obj = json.loads(zread(p).decode("utf-8"))
            if obj.get("textures", {}).get("particle") != pt:
                obj.setdefault("textures", {})["particle"] = pt
                rep[p] = dump_json(obj)
    # Fix decal.json typo block/palettes/decal/ -> block/palettes/decals/
    if "assets/createdeco/models/block/decal.json" in existing_names:
        obj = json.loads(zread("assets/createdeco/models/block/decal.json").decode("utf-8"))
        t = obj.get("textures", {})
        if any("/decal/" in str(v) for v in t.values()):
            for k in list(t.keys()):
                if isinstance(t[k], str):
                    t[k] = t[k].replace("/palettes/decal/", "/palettes/decals/")
            rep["assets/createdeco/models/block/decal.json"] = dump_json(obj)

    def add_item(item_id: str, model_id: str, item_model_obj: Optional[dict] = None) -> None:
        ip = f"assets/createdeco/items/{item_id}.json"
        if ip not in existing_names:
            rep[ip] = dump_json({"model": {"type": "minecraft:model", "model": model_id}})
        if item_model_obj is not None:
            mp = f"assets/createdeco/models/item/{item_id}.json"
            if mp not in existing_names:
                rep[mp] = dump_json(item_model_obj)

    # 3. Bricks + stairs + slabs + walls (56 sets = 224 blocks)
    for color in DECO_BRICK_COLORS:
        for pref in DECO_BRICK_PREFIXES:
            base = f"{pref}{color}"
            bname = f"{base}_bricks"
            tex = f"createdeco:block/palettes/bricks/{color}/{bname}"
            # full block
            rep[f"assets/createdeco/models/block/{bname}.json"] = dump_json({
                "parent": "minecraft:block/cube_all",
                "textures": {"all": tex},
            })
            rep[f"assets/createdeco/blockstates/{bname}.json"] = dump_json({
                "variants": {"": {"model": f"createdeco:block/{bname}"}}
            })
            add_item(bname, f"createdeco:block/{bname}")

            # stairs
            sname = f"{base}_brick_stairs"
            for suf, par in [("", "minecraft:block/stairs"), ("_inner", "minecraft:block/inner_stairs"), ("_outer", "minecraft:block/outer_stairs")]:
                rep[f"assets/createdeco/models/block/{sname}{suf}.json"] = dump_json({
                    "parent": par,
                    "textures": {"bottom": tex, "side": tex, "top": tex},
                })
            rep[f"assets/createdeco/blockstates/{sname}.json"] = dump_json(_stair_blockstate(f"createdeco:block/{sname}"))
            add_item(sname, f"createdeco:block/{sname}")

            # slab
            slname = f"{base}_brick_slab"
            rep[f"assets/createdeco/models/block/{slname}.json"] = dump_json({
                "parent": "minecraft:block/slab",
                "textures": {"bottom": tex, "side": tex, "top": tex},
            })
            rep[f"assets/createdeco/models/block/{slname}_top.json"] = dump_json({
                "parent": "minecraft:block/slab_top",
                "textures": {"bottom": tex, "side": tex, "top": tex},
            })
            rep[f"assets/createdeco/blockstates/{slname}.json"] = dump_json({
                "variants": {
                    "type=bottom": {"model": f"createdeco:block/{slname}"},
                    "type=double": {"model": f"createdeco:block/{bname}"},
                    "type=top": {"model": f"createdeco:block/{slname}_top"},
                }
            })
            add_item(slname, f"createdeco:block/{slname}")

            # wall
            wname = f"{base}_brick_wall"
            for suf, par in [
                ("_post", "minecraft:block/template_wall_post"),
                ("_side", "minecraft:block/template_wall_side"),
                ("_side_tall", "minecraft:block/template_wall_side_tall"),
                ("_inventory", "minecraft:block/wall_inventory"),
            ]:
                rep[f"assets/createdeco/models/block/{wname}{suf}.json"] = dump_json({
                    "parent": par,
                    "textures": {"wall": tex},
                })
            rep[f"assets/createdeco/blockstates/{wname}.json"] = dump_json({
                "multipart": [
                    {"when": {"up": "true"}, "apply": {"model": f"createdeco:block/{wname}_post"}},
                    {"when": {"north": "low"}, "apply": {"model": f"createdeco:block/{wname}_side", "uvlock": True}},
                    {"when": {"east": "low"}, "apply": {"model": f"createdeco:block/{wname}_side", "uvlock": True, "y": 90}},
                    {"when": {"south": "low"}, "apply": {"model": f"createdeco:block/{wname}_side", "uvlock": True, "y": 180}},
                    {"when": {"west": "low"}, "apply": {"model": f"createdeco:block/{wname}_side", "uvlock": True, "y": 270}},
                    {"when": {"north": "tall"}, "apply": {"model": f"createdeco:block/{wname}_side_tall", "uvlock": True}},
                    {"when": {"east": "tall"}, "apply": {"model": f"createdeco:block/{wname}_side_tall", "uvlock": True, "y": 90}},
                    {"when": {"south": "tall"}, "apply": {"model": f"createdeco:block/{wname}_side_tall", "uvlock": True, "y": 180}},
                    {"when": {"west": "tall"}, "apply": {"model": f"createdeco:block/{wname}_side_tall", "uvlock": True, "y": 270}},
                ]
            })
            add_item(wname, f"createdeco:block/{wname}_inventory")

    # 4. Bars (11 missing: 5 non-iron + 6 overlay)
    for m in DECO_METALS_6:
        bar_tex = "minecraft:block/iron_bars" if m == "iron" else f"createdeco:block/palettes/metal_bars/{m}_bars"
        post_tex = bar_tex
        variants_info = [("", False)] if m == "iron" else [("", False), ("_overlay", True)]
        if m == "iron":
            variants_info = [("_overlay", True)]
        else:
            variants_info = [("", False), ("_overlay", True)]
        for suf, has_ov in variants_info:
            bname = f"{m}_bars{suf}"
            rep[f"assets/createdeco/models/block/{bname}_post.json"] = dump_json({
                "parent": "minecraft:block/iron_bars_post",
                "textures": {"bars": post_tex, "particle": post_tex},
            })
            rep[f"assets/createdeco/models/block/{bname}_post_ends.json"] = dump_json({
                "parent": "minecraft:block/iron_bars_post_ends",
                "textures": {"edge": post_tex, "particle": post_tex},
            })
            rep[f"assets/createdeco/models/block/{bname}_side.json"] = dump_json({
                "parent": "minecraft:block/iron_bars_side",
                "textures": {"bars": bar_tex, "edge": post_tex, "particle": post_tex},
            })
            rep[f"assets/createdeco/models/block/{bname}_side_alt.json"] = dump_json({
                "parent": "minecraft:block/iron_bars_side_alt",
                "textures": {"bars": bar_tex, "edge": post_tex, "particle": post_tex},
            })
            mp = [
                {"apply": {"model": f"createdeco:block/{bname}_post_ends"}},
                {"when": {"north": "false", "south": "false", "east": "false", "west": "false"}, "apply": {"model": f"createdeco:block/{bname}_post"}},
                {"when": {"north": "true"}, "apply": {"model": f"createdeco:block/{bname}_side"}},
                {"when": {"east": "true"}, "apply": {"model": f"createdeco:block/{bname}_side", "y": 90}},
                {"when": {"south": "true"}, "apply": {"model": f"createdeco:block/{bname}_side_alt"}},
                {"when": {"west": "true"}, "apply": {"model": f"createdeco:block/{bname}_side_alt", "y": 90}},
            ]
            if has_ov:
                ov_tex = f"createdeco:block/palettes/metal_bars/{m}_bars_overlay"
                rep[f"assets/createdeco/models/block/{m}_bars_ov.json"] = dump_json({
                    "parent": "minecraft:block/iron_bars_side",
                    "textures": {"bars": ov_tex, "edge": post_tex, "particle": post_tex},
                })
                rep[f"assets/createdeco/models/block/{m}_bars_ov_alt.json"] = dump_json({
                    "parent": "minecraft:block/iron_bars_side_alt",
                    "textures": {"bars": ov_tex, "edge": post_tex, "particle": post_tex},
                })
                mp.extend([
                    {"when": {"north": "true"}, "apply": {"model": f"createdeco:block/{m}_bars_ov"}},
                    {"when": {"east": "true"}, "apply": {"model": f"createdeco:block/{m}_bars_ov", "y": 90}},
                    {"when": {"south": "true"}, "apply": {"model": f"createdeco:block/{m}_bars_ov_alt"}},
                    {"when": {"west": "true"}, "apply": {"model": f"createdeco:block/{m}_bars_ov_alt", "y": 90}},
                ])
                add_item(bname, f"createdeco:item/{bname}", {
                    "parent": "minecraft:item/generated",
                    "textures": {"layer0": bar_tex, "layer1": ov_tex},
                })
            else:
                add_item(bname, f"createdeco:item/{bname}", {
                    "parent": "minecraft:item/generated",
                    "textures": {"layer0": bar_tex},
                })
            rep[f"assets/createdeco/blockstates/{bname}.json"] = dump_json({"multipart": mp})

    # 5. Cage lamps (24)
    facings_6 = {
        "north": (90, 0), "east": (90, 90), "south": (90, 180), "west": (90, 270),
        "up": (0, 0), "down": (180, 0),
    }
    for lcol, (tex_on, tex_off) in DECO_LAMP_COLORS.items():
        for m in DECO_METALS_6:
            lname = f"{lcol}_{m}_lamp"
            cage_tex = f"createdeco:block/palettes/cage_lamp/{m}_lamp"
            on_t = f"createdeco:block/palettes/cage_lamp/{tex_on}"
            off_t = f"createdeco:block/palettes/cage_lamp/{tex_off}"
            rep[f"assets/createdeco/models/block/{lname}.json"] = dump_json({
                "parent": "createdeco:block/cage_lamp",
                "textures": {"cage": cage_tex, "lamp": on_t, "particle": on_t},
            })
            rep[f"assets/createdeco/models/block/{lname}_off.json"] = dump_json({
                "parent": "createdeco:block/cage_lamp",
                "textures": {"cage": cage_tex, "lamp": off_t, "particle": off_t},
            })
            mp = []
            for f, (x, y) in facings_6.items():
                for lit, suf in (("true", ""), ("false", "_off")):
                    ap: Dict[str, object] = {"model": f"createdeco:block/{lname}{suf}"}
                    if x:
                        ap["x"] = x
                    if y:
                        ap["y"] = y
                    mp.append({"when": {"facing": f, "lit": lit}, "apply": ap})
            rep[f"assets/createdeco/blockstates/{lname}.json"] = dump_json({"multipart": mp})
            add_item(lname, f"createdeco:block/{lname}")

    # 6. Catwalks, catwalk railings, catwalk_stairs items, facades, hulls, supports, support wedges, mesh fences, sheet metal
    for m in DECO_METALS_6:
        cw_tex = f"createdeco:block/palettes/catwalks/{m}_catwalk"
        sup_tex = f"createdeco:block/palettes/support/{m}_support"
        cw_name = f"{m}_catwalk"
        rep[f"assets/createdeco/models/block/{cw_name}.json"] = dump_json({
            "parent": "createdeco:block/catwalk_top",
            "textures": {"2": cw_tex, "particle": cw_tex},
        })
        rep[f"assets/createdeco/models/block/{cw_name}_support.json"] = dump_json({
            "parent": "createdeco:block/catwalk_support",
            "textures": {"0": sup_tex, "particle": sup_tex},
        })
        rep[f"assets/createdeco/blockstates/{cw_name}.json"] = dump_json({
            "multipart": [
                {"apply": {"model": f"createdeco:block/{cw_name}"}},
                {"when": {"bottom": "true"}, "apply": {"model": f"createdeco:block/{cw_name}_support"}},
            ]
        })
        add_item(cw_name, f"createdeco:item/{cw_name}", {
            "parent": "minecraft:block/template_trapdoor_bottom",
            "textures": {"texture": cw_tex},
        })

        # catwalk_stairs item
        add_item(f"{m}_catwalk_stairs", f"createdeco:block/{m}_catwalk_stairs")

        # catwalk_railing (note: properties are north/south/east/west + waterlogged!)
        rname = f"{m}_catwalk_railing"
        rep[f"assets/createdeco/models/block/{rname}.json"] = dump_json({
            "parent": "createdeco:block/catwalk_rail",
            "textures": {"3": f"{cw_tex}_rail", "particle": f"{cw_tex}_rail"},
        })
        rep[f"assets/createdeco/blockstates/{rname}.json"] = dump_json({
            "multipart": [
                {"when": {"north": "true"}, "apply": {"model": f"createdeco:block/{rname}", "y": 90}},
                {"when": {"south": "true"}, "apply": {"model": f"createdeco:block/{rname}", "y": 270}},
                {"when": {"east": "true"}, "apply": {"model": f"createdeco:block/{rname}", "y": 180}},
                {"when": {"west": "true"}, "apply": {"model": f"createdeco:block/{rname}"}},
            ]
        })
        add_item(rname, f"createdeco:block/{rname}")

        # facade
        fname = f"{m}_facade"
        rep[f"assets/createdeco/models/block/{fname}.json"] = dump_json({
            "parent": "createdeco:block/facade",
            "textures": {"2": cw_tex, "particle": cw_tex},
        })
        rep[f"assets/createdeco/blockstates/{fname}.json"] = dump_json({
            "multipart": [
                {"when": {"north": "true"}, "apply": {"model": f"createdeco:block/{fname}"}},
                {"when": {"south": "true"}, "apply": {"model": f"createdeco:block/{fname}", "y": 180}},
                {"when": {"east": "true"}, "apply": {"model": f"createdeco:block/{fname}", "y": 90}},
                {"when": {"west": "true"}, "apply": {"model": f"createdeco:block/{fname}", "y": 270}},
                {"when": {"up": "true"}, "apply": {"model": f"createdeco:block/{fname}", "x": 270}},
                {"when": {"down": "true"}, "apply": {"model": f"createdeco:block/{fname}", "x": 90}},
            ]
        })
        add_item(fname, f"createdeco:block/{fname}")

        # hull
        hname = f"{m}_hull"
        rep[f"assets/createdeco/models/block/{hname}.json"] = dump_json({
            "parent": "createdeco:block/train_hull",
            "textures": {
                "0": f"createdeco:block/palettes/hull/{hname}_front",
                "1": f"createdeco:block/palettes/hull/{hname}_side",
                "particle": f"createdeco:block/palettes/hull/{hname}_side",
            },
        })
        hull_variants = {}
        for f in ("north", "east", "south", "west", "up", "down"):
            if f == "down":
                hull_variants[f"facing={f}"] = {"model": f"createdeco:block/{hname}", "x": 90}
            elif f == "up":
                hull_variants[f"facing={f}"] = {"model": f"createdeco:block/{hname}", "x": 270}
            elif f == "south":
                hull_variants[f"facing={f}"] = {"model": f"createdeco:block/{hname}"}
            elif f == "north":
                hull_variants[f"facing={f}"] = {"model": f"createdeco:block/{hname}", "y": 180}
            elif f == "east":
                hull_variants[f"facing={f}"] = {"model": f"createdeco:block/{hname}", "y": 270}
            else:
                hull_variants[f"facing={f}"] = {"model": f"createdeco:block/{hname}", "y": 90}
        rep[f"assets/createdeco/blockstates/{hname}.json"] = dump_json({"variants": hull_variants})
        add_item(hname, f"createdeco:block/{hname}")

        # support
        spname = f"{m}_support"
        rep[f"assets/createdeco/models/block/{spname}.json"] = dump_json({
            "parent": "createdeco:block/support",
            "textures": {"0": sup_tex, "particle": sup_tex},
        })
        sp_mp = []
        for f, (x, y) in facings_6.items():
            ap = {"model": f"createdeco:block/{spname}"}
            if x:
                ap["x"] = x
            if y:
                ap["y"] = y
            sp_mp.append({"when": {"facing": f}, "apply": ap})
        rep[f"assets/createdeco/blockstates/{spname}.json"] = dump_json({"multipart": sp_mp})
        add_item(spname, f"createdeco:block/{spname}")

        # support_wedge
        swname = f"{m}_support_wedge"
        swtex = f"createdeco:block/palettes/support_wedges/{swname}"
        rep[f"assets/createdeco/models/block/{swname}.json"] = dump_json({
            "parent": "createdeco:block/support_wedge",
            "textures": {"0": swtex, "particle": swtex},
        })
        rep[f"assets/createdeco/models/block/{swname}_horizontal.json"] = dump_json({
            "parent": "createdeco:block/support_wedge_horizontal",
            "textures": {"0": swtex, "particle": swtex},
        })
        sw_mp = []
        horz_y = {"north": 0, "east": 90, "south": 180, "west": 270}
        for f, fy in horz_y.items():
            for ori in range(4):
                horiz = ori in (1, 3)
                model_ref = f"createdeco:block/{swname}{'_horizontal' if horiz else ''}"
                x = 90 if ori == 2 else 0
                y = fy
                if ori == 3:
                    y = (fy + 90) % 360
                ap = {"model": model_ref}
                if x:
                    ap["x"] = x
                if y:
                    ap["y"] = y
                sw_mp.append({"when": {"facing": f, "orientation": str(ori + 1)}, "apply": ap})
        rep[f"assets/createdeco/blockstates/{swname}.json"] = dump_json({"multipart": sw_mp})
        add_item(swname, f"createdeco:block/{swname}")

        # mesh_fence
        mfname = f"{m}_mesh_fence"
        post_sm = f"createdeco:block/palettes/sheet_metal/{m}_sheet_metal"
        mesh_tex = f"createdeco:block/palettes/chain_link_fence/{m}_chain_link"
        rep[f"assets/createdeco/models/block/{mfname}_post.json"] = dump_json({
            "parent": "minecraft:block/fence_post",
            "textures": {"texture": post_sm},
        })
        rep[f"assets/createdeco/models/block/{mfname}_side.json"] = dump_json({
            "parent": "createdeco:block/chainlink_fence_side",
            "textures": {"0": mesh_tex, "particle": mesh_tex},
        })
        rep[f"assets/createdeco/blockstates/{mfname}.json"] = dump_json({
            "multipart": [
                {"apply": {"model": f"createdeco:block/{mfname}_post"}},
                {"when": {"east": "true"}, "apply": {"model": f"createdeco:block/{mfname}_side"}},
                {"when": {"south": "true"}, "apply": {"model": f"createdeco:block/{mfname}_side", "y": 90}},
                {"when": {"west": "true"}, "apply": {"model": f"createdeco:block/{mfname}_side", "y": 180}},
                {"when": {"north": "true"}, "apply": {"model": f"createdeco:block/{mfname}_side", "y": 270}},
            ]
        })
        add_item(mfname, f"createdeco:block/{mfname}_post")

        # sheet_metal
        smname = f"{m}_sheet_metal"
        sm_side = f"createdeco:block/palettes/sheet_metal/{smname}"
        sm_top = f"createdeco:block/palettes/sheet_metal/{smname}_top"
        rep[f"assets/createdeco/models/block/{smname}.json"] = dump_json({
            "parent": "minecraft:block/cube_column",
            "textures": {"end": sm_top, "side": sm_side},
        })
        rep[f"assets/createdeco/models/block/{smname}_horizontal.json"] = dump_json({
            "parent": "minecraft:block/cube_column_horizontal",
            "textures": {"end": sm_top, "side": sm_side},
        })
        rep[f"assets/createdeco/blockstates/{smname}.json"] = dump_json({
            "variants": {
                "axis=y": {"model": f"createdeco:block/{smname}"},
                "axis=z": {"model": f"createdeco:block/{smname}_horizontal", "x": 90},
                "axis=x": {"model": f"createdeco:block/{smname}_horizontal", "x": 90, "y": 90},
            }
        })
        add_item(smname, f"createdeco:block/{smname}")

        # window & window_pane
        w_name = f"{m}_window"
        w_tex = f"createdeco:block/palettes/windows/{m}_window"
        w_end = f"createdeco:block/palettes/windows/{m}_window_end"
        rep[f"assets/createdeco/models/block/{w_name}.json"] = dump_json({
            "parent": "minecraft:block/cube_column",
            "textures": {"end": w_end, "side": w_tex},
        })
        rep[f"assets/createdeco/blockstates/{w_name}.json"] = dump_json({
            "variants": {"": {"model": f"createdeco:block/{w_name}"}}
        })
        add_item(w_name, f"createdeco:block/{w_name}")

        wp_name = f"{m}_window_pane"
        for psuf in ("post", "side", "side_alt", "noside", "noside_alt"):
            rep[f"assets/createdeco/models/block/{wp_name}_{psuf}.json"] = dump_json({
                "parent": f"createdeco:block/connected_glass_pane/{psuf}",
                "textures": {"pane": w_tex, "edge": w_end},
            })
        rep[f"assets/createdeco/blockstates/{wp_name}.json"] = dump_json({
            "multipart": [
                {"apply": {"model": f"createdeco:block/{wp_name}_post"}},
                {"when": {"north": "true"}, "apply": {"model": f"createdeco:block/{wp_name}_side"}},
                {"when": {"east": "true"}, "apply": {"model": f"createdeco:block/{wp_name}_side", "y": 90}},
                {"when": {"south": "true"}, "apply": {"model": f"createdeco:block/{wp_name}_side_alt"}},
                {"when": {"west": "true"}, "apply": {"model": f"createdeco:block/{wp_name}_side_alt", "y": 90}},
                {"when": {"north": "false"}, "apply": {"model": f"createdeco:block/{wp_name}_noside"}},
                {"when": {"east": "false"}, "apply": {"model": f"createdeco:block/{wp_name}_noside_alt"}},
                {"when": {"south": "false"}, "apply": {"model": f"createdeco:block/{wp_name}_noside_alt", "y": 90}},
                {"when": {"west": "false"}, "apply": {"model": f"createdeco:block/{wp_name}_noside", "y": 270}},
            ]
        })
        add_item(wp_name, f"createdeco:item/{wp_name}", {
            "parent": "createdeco:item/pane",
            "textures": {"pane": w_tex, "edge": w_end},
        })

    # 7. Doors (5 + 5 locked) & Trapdoors (5)
    for m in DECO_METALS_5:
        for locked in (False, True):
            dname = ("locked_" if locked else "") + f"{m}_door"
            bot = f"createdeco:block/palettes/doors/{dname}_bottom"
            top = f"createdeco:block/palettes/doors/{dname}_top"
            for suf, par in [
                ("_bottom_left", "minecraft:block/door_bottom_left"),
                ("_bottom_left_open", "minecraft:block/door_bottom_left_open"),
                ("_bottom_right", "minecraft:block/door_bottom_right"),
                ("_bottom_right_open", "minecraft:block/door_bottom_right_open"),
                ("_top_left", "minecraft:block/door_top_left"),
                ("_top_left_open", "minecraft:block/door_top_left_open"),
                ("_top_right", "minecraft:block/door_top_right"),
                ("_top_right_open", "minecraft:block/door_top_right_open"),
            ]:
                rep[f"assets/createdeco/models/block/{dname}{suf}.json"] = dump_json({
                    "parent": par,
                    "render_type": "minecraft:cutout",
                    "textures": {"bottom": bot, "top": top},
                })
            rep[f"assets/createdeco/blockstates/{dname}.json"] = dump_json(_door_blockstate(f"createdeco:block/{dname}"))
            add_item(dname, f"createdeco:item/{dname}", {
                "parent": "minecraft:item/generated",
                "textures": {"layer0": f"createdeco:item/{dname}"},
            })

        tname = f"{m}_trapdoor"
        ttex = f"createdeco:block/palettes/doors/{tname}"
        for suf, par in [
            ("_bottom", "minecraft:block/template_orientable_trapdoor_bottom"),
            ("_top", "minecraft:block/template_orientable_trapdoor_top"),
            ("_open", "minecraft:block/template_orientable_trapdoor_open"),
        ]:
            rep[f"assets/createdeco/models/block/{tname}{suf}.json"] = dump_json({
                "parent": par,
                "render_type": "minecraft:cutout",
                "textures": {"texture": ttex},
            })
        rep[f"assets/createdeco/blockstates/{tname}.json"] = dump_json(_trapdoor_blockstate(f"createdeco:block/{tname}"))
        add_item(tname, f"createdeco:block/{tname}_bottom")

    # 8. Ladders (check which ladder_* textures exist!)
    for m in DECO_METALS_6:
        if f"assets/createdeco/textures/block/palettes/ladders/ladder_{m}.png" in existing_names:
            lname = f"{m}_ladder"
            rep[f"assets/createdeco/models/block/{lname}.json"] = dump_json({
                "parent": "createdeco:block/ladder",
                "textures": {
                    "0": f"createdeco:block/palettes/ladders/ladder_{m}_hoop",
                    "1": f"createdeco:block/palettes/ladders/ladder_{m}",
                    "particle": f"createdeco:block/palettes/ladders/ladder_{m}",
                },
            })
            rep[f"assets/createdeco/blockstates/{lname}.json"] = dump_json({
                "multipart": [
                    {"when": {"facing": "north"}, "apply": {"model": f"createdeco:block/{lname}"}},
                    {"when": {"facing": "east"}, "apply": {"model": f"createdeco:block/{lname}", "y": 90}},
                    {"when": {"facing": "south"}, "apply": {"model": f"createdeco:block/{lname}", "y": 180}},
                    {"when": {"facing": "west"}, "apply": {"model": f"createdeco:block/{lname}", "y": 270}},
                ]
            })
            add_item(lname, f"createdeco:block/{lname}")

    # 9. Coin stacks (6)
    for m in DECO_COINSTACK_METALS:
        cname = f"{m}_coinstack"
        mp = []
        for layer in range(1, 9):
            rep[f"assets/createdeco/models/block/{cname}_{layer}.json"] = dump_json({
                "parent": f"createdeco:block/layers_bottom_top_{layer}",
                "textures": {
                    "side": f"createdeco:block/{cname}_side",
                    "bottom": f"createdeco:block/{cname}_bottom",
                    "top": f"createdeco:block/{cname}_top",
                    "particle": f"createdeco:block/{cname}_side",
                },
            })
            mp.append({"when": {"layers": str(layer)}, "apply": {"model": f"createdeco:block/{cname}_{layer}"}})
        rep[f"assets/createdeco/blockstates/{cname}.json"] = dump_json({"multipart": mp})
        add_item(cname, f"createdeco:item/{cname}", {
            "parent": "minecraft:item/generated",
            "textures": {"layer0": f"createdeco:item/{cname}"},
        })

    # 10. Placards (16) & Shipping containers (16)
    for dc in DECO_DYE_COLORS:
        pname = f"{dc}_placard"
        ptex = "create:block/placard" if dc == "white" else f"createdeco:block/palettes/placard/{pname}"
        rep[f"assets/createdeco/models/block/{pname}.json"] = dump_json({
            "parent": "createdeco:block/dyed_placard",
            "textures": {"0": ptex, "particle": ptex},
        })
        p_mp = []
        for face in ("floor", "wall", "ceiling"):
            for f, fy in (("north", 0), ("east", 90), ("south", 180), ("west", 270)):
                ap: Dict[str, object] = {"model": f"createdeco:block/{pname}"}
                if face == "wall":
                    ap["x"] = 90
                    if fy:
                        ap["y"] = fy
                elif face == "ceiling":
                    ap["x"] = 180
                    if fy:
                        ap["y"] = fy
                else:
                    if fy:
                        ap["y"] = fy
                p_mp.append({"when": {"face": face, "facing": f}, "apply": ap})
        rep[f"assets/createdeco/blockstates/{pname}.json"] = dump_json({"multipart": p_mp})
        add_item(pname, f"createdeco:block/{pname}")

        scname = f"{dc}_shipping_container"
        rep[f"assets/createdeco/models/block/{scname}.json"] = dump_json({
            "parent": "createdeco:block/shipping_container",
            "textures": {
                "0": f"createdeco:block/palettes/shipping_containers/{dc}/vault_bottom_small",
                "1": f"createdeco:block/palettes/shipping_containers/{dc}/vault_front_small",
                "2": f"createdeco:block/palettes/shipping_containers/{dc}/vault_side_small",
                "3": f"createdeco:block/palettes/shipping_containers/{dc}/vault_top_small",
                "particle": f"createdeco:block/palettes/shipping_containers/{dc}/vault_top_small",
            },
        })
        rep[f"assets/createdeco/blockstates/{scname}.json"] = dump_json({
            "multipart": [
                {"when": {"axis": "x"}, "apply": {"model": f"createdeco:block/{scname}"}},
                {"when": {"axis": "z"}, "apply": {"model": f"createdeco:block/{scname}", "y": 90}},
            ]
        })
        add_item(scname, f"createdeco:block/{scname}")

    # 11. Decals (20)
    for dt in DECO_DECALS:
        dname = f"decal_{dt}"
        dtex = f"createdeco:block/palettes/decals/{dname}"
        rep[f"assets/createdeco/models/block/{dname}.json"] = dump_json({
            "parent": "createdeco:block/decal",
            "textures": {
                "0": "createdeco:block/palettes/decals/decal_back",
                "1": dtex,
                "particle": dtex,
            },
        })
        d_mp = []
        for f, fy in (("north", 0), ("east", 90), ("south", 180), ("west", 270)):
            for face in ("floor", "wall", "ceiling"):
                ap: Dict[str, object] = {"model": f"createdeco:block/{dname}"}
                if fy:
                    ap["y"] = fy
                d_mp.append({"when": {"face": face, "facing": f}, "apply": ap})
        rep[f"assets/createdeco/blockstates/{dname}.json"] = dump_json({"multipart": d_mp})
        add_item(dname, f"createdeco:block/{dname}")

    # 12. Remaining standalone createdeco item textures (coins, sheets, ingots, nuggets, bricks)
    for n in sorted(existing_names):
        if n.startswith("assets/createdeco/textures/item/") and n.endswith(".png"):
            iname = Path(n).stem
            add_item(iname, f"createdeco:item/{iname}", {
                "parent": "minecraft:item/generated",
                "textures": {"layer0": f"createdeco:item/{iname}"},
            })

    return rep


# ---------------------------------------------------------------------------
# 2. Rejected block models referencing items.png -> blocks.json single + sprite alias
# ---------------------------------------------------------------------------
REJECTED_BLOCK_MODELS: Dict[str, Dict[str, List[str]]] = {
    "create-26.4-6.0.11.jar": {
        "namespace": "create",
        "models": [
            "block/goggles",
            "item/cardboard_package_10x12", "item/cardboard_package_10x8",
            "item/cardboard_package_12x10", "item/cardboard_package_12x12",
            "item/cardboard_sword/item_in_hand",
            "item/extendo_grip/thin_long", "item/extendo_grip/thin_short",
            "item/extendo_grip/wide_long", "item/extendo_grip/wide_short",
            "item/linked_controller/button", "item/linked_controller/powered",
            "item/package/rigging_10x12", "item/package/rigging_10x8",
            "item/package/rigging_12x10", "item/package/rigging_12x12",
            "item/potato_cannon/cog",
            "item/rare_creeper_package", "item/rare_darcy_package",
            "item/rare_evan_package", "item/rare_jinx_package",
            "item/rare_kryppers_package", "item/rare_simi_package",
            "item/rare_starlotte_package", "item/rare_thunder_package",
            "item/rare_up_package", "item/rare_vector_package",
            "item/wrench/gear",
        ],
    },
    "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar": {
        "namespace": "railways",
        "models": [
            "item/dev_caps/bosbesballon", "item/dev_caps/crown",
            "item/dev_caps/demon", "item/dev_caps/headphones",
            "item/dev_caps/ithundxr", "item/dev_caps/littlechasiu",
            "item/dev_caps/neoncitydrifter", "item/dev_caps/pride",
            "item/dev_caps/rabbitminers", "item/dev_caps/rileyhighline",
            "item/dev_caps/stonks_hat", "item/dev_caps/stonks_hat_blue",
            "item/dev_caps/stonks_hat_red", "item/dev_caps/tropheusjay",
            "item/dev_caps/turtle",
        ],
    },
    "createdieselgenerators-1.21.1-1.3.16.jar": {
        "namespace": "createdieselgenerators",
        "models": [
            "block/chemical_turret/body", "block/chemical_turret/lighter",
            "entity/turret_operator_hat", "item/chemical_sprayer/cog",
            "item/wire_cutters_cut",
        ],
    },
    "create-dragons-plus-1.11.9.jar": {
        "namespace": "create_dragons_plus",
        "models": [
            "item/rare_blaze_package", "item/rare_marble_gate_package",
        ],
    },
    "garnished-2.1.9.2+26.4.jar": {
        "namespace": "garnished",
        "models": [
            "item/nuts_package", "item/rigging_nuts_package",
        ],
    },
    "Create Encased-26.4-1.10.1-fix1.jar": {
        "namespace": "createcasing",
        "models": [
            "item/recaser/roll",
        ],
    },
}


def patch_rejected_item_sprites_in_block_models(
    jar_name: str,
    existing_names: Set[str],
    zread: Callable[[str], bytes],
) -> Dict[str, Optional[bytes]]:
    cfg = REJECTED_BLOCK_MODELS.get(jar_name)
    if not cfg:
        return {}
    ns = cfg["namespace"]  # type: ignore[assignment]
    models: List[str] = cfg["models"]  # type: ignore[assignment]
    rep: Dict[str, Optional[bytes]] = {}
    needed_sprites: Set[str] = set()

    def rewrite_tex(val: object) -> object:
        if isinstance(val, str) and val.startswith(f"{ns}:item/"):
            rest = val[len(f"{ns}:item/"):]
            needed_sprites.add(rest)
            return f"{ns}:block/_item/{rest}"
        return val

    # Walk referenced models + parent chain (e.g. rigging -> package_rigging or package_12x12)
    queue = list(models)
    seen: Set[str] = set()
    while queue:
        m = queue.pop(0)
        if m in seen:
            continue
        seen.add(m)
        p = f"assets/{ns}/models/{m}.json"
        if p not in existing_names:
            continue
        raw_text = zread(p).decode("utf-8", "replace").lstrip("\ufeff")
        obj = json.loads(raw_text)
        changed = False
        textures = obj.get("textures")
        if isinstance(textures, dict):
            for k, v in list(textures.items()):
                nv = rewrite_tex(v)
                if nv != v:
                    textures[k] = nv
                    changed = True
        par = obj.get("parent")
        if isinstance(par, str) and par.startswith(f"{ns}:"):
            queue.append(par[len(f"{ns}:"):])
        if changed:
            rep[p] = dump_json(obj)

    if needed_sprites:
        atlas_path = "assets/minecraft/atlases/blocks.json"
        if atlas_path in existing_names:
            atlas = json.loads(zread(atlas_path).decode("utf-8", "replace").lstrip("\ufeff"))
        else:
            atlas = {"sources": []}
        sources: List[dict] = atlas.setdefault("sources", [])
        existing_pairs = {(s.get("resource"), s.get("sprite")) for s in sources if isinstance(s, dict)}
        added = False
        for rest in sorted(needed_sprites):
            res_id = f"{ns}:item/{rest}"
            spr_id = f"{ns}:block/_item/{rest}"
            if (res_id, spr_id) not in existing_pairs:
                sources.append({
                    "type": "minecraft:single",
                    "resource": res_id,
                    "sprite": spr_id,
                })
                added = True
        if added:
            rep[atlas_path] = dump_json(atlas)
    return rep


# ---------------------------------------------------------------------------
# 3. Generic JSON/BOM/Refmap/Particle/CubeParent/FluidTag/MTL cleanups
# ---------------------------------------------------------------------------
SKIP_PARTICLE_JARS = {"createdeco-2.1.4.jar"}  # handled explicitly above

# Models confirmed to have parent=cube_*/cube/cube_all + elements (fix parent -> minecraft:block/block)
CUBE_ELEMENTS_TO_BLOCK = {
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
    "createaddition-1.7.3.jar",
    "bellsandwhistles-0.4.7-1.21.1.jar",
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
    "createdieselgenerators-1.21.1-1.3.16.jar",
}

# Jars where models have "textures": {...} + "elements" (or "loader":"neoforge:obj") and miss "particle"
PARTICLE_FIX_JARS = {
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
    "cc-tweaked-26.4-forge-1.122.0.jar",
    "copycats-3.0.11+mc.26.4-neoforge.jar",
    "create-26.4-6.0.11.jar",
    "create_bb-1.0.8.jar",
    "create-enchantment-industry-2.5.4b.jar",
    "createaddition-1.7.3.jar",
    "Create Encased-26.4-1.10.1-fix1.jar",
    "createdieselgenerators-1.21.1-1.3.16.jar",
    "Draconic-Evolution-26.4-3.1.4.9999.jar",
    "jegn-1.8.5+neoforge26.4.jar",
    "mekanism_turrets-26.4-2.2.4.jar",
    "MekaWeapons-26.4-4.4.jar",
    "Immersive-Vehicles-26.4-24.0.0.jar",
    "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
    "sliceanddice-4.3.4+26.4.jar",
    "StorageDrawers-neoforge-26.4.0.2.jar",
    "toms_storage-26.4-2.13.0.jar",
}

# Flowing fluids not registered separately in 26.4 CreateRegistrate (mark optional in tags/fluid/*.json)
OPTIONAL_FLOWING_TAGS = {
    "oritech:flowing_steam",
    "sliceanddice:flowing_fertilizer",
    "create_enchantment_industry:flowing_experience",
    "createaddition:flowing_bioethanol",
    "createaddition:flowing_seed_oil",
    "createdieselgenerators:flowing_biodiesel",
    "createdieselgenerators:flowing_diesel",
    "createdieselgenerators:flowing_ethanol",
    "createdieselgenerators:flowing_gasoline",
    "createdieselgenerators:flowing_plant_oil",
    "createdieselgenerators:flowing_crude_oil",
    "create_dragons_plus:flowing_dragon_breath",
    "create_dragons_plus:flowing_black_dye",
    "create_dragons_plus:flowing_blue_dye",
    "create_dragons_plus:flowing_brown_dye",
    "create_dragons_plus:flowing_cyan_dye",
    "create_dragons_plus:flowing_gray_dye",
    "create_dragons_plus:flowing_green_dye",
    "create_dragons_plus:flowing_light_blue_dye",
    "create_dragons_plus:flowing_light_gray_dye",
    "create_dragons_plus:flowing_lime_dye",
    "create_dragons_plus:flowing_magenta_dye",
    "create_dragons_plus:flowing_orange_dye",
    "create_dragons_plus:flowing_pink_dye",
    "create_dragons_plus:flowing_purple_dye",
    "create_dragons_plus:flowing_red_dye",
    "create_dragons_plus:flowing_white_dye",
    "create_dragons_plus:flowing_yellow_dye",
}


def _strip_json_comments_and_trailing_commas(txt: str) -> str:
    txt = txt.lstrip("\ufeff")
    # Remove single-line // comments outside strings
    out_lines = []
    for line in txt.splitlines():
        in_str = False
        esc = False
        cut = len(line)
        for i, ch in enumerate(line):
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
            elif ch == '"':
                in_str = not in_str
            elif not in_str and ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
                cut = i
                break
        out_lines.append(line[:cut])
    cleaned = "\n".join(out_lines)
    # Remove trailing commas before } or ]
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    return cleaned


def _pick_particle_texture(textures: dict) -> Optional[str]:
    pref_keys = [
        "0", "1", "2", "3", "6", "all", "side", "front", "frame", "base",
        "texture", "layer0", "hat", "hose", "head", "wheel", "wheels", "0_0",
    ]
    for k in pref_keys:
        v = textures.get(k)
        if isinstance(v, str) and v and not v.startswith("#"):
            return v
    for v in textures.values():
        if isinstance(v, str) and v and not v.startswith("#"):
            return v
    return None


def _convert_legacy_lang(raw: bytes) -> bytes:
    out: Dict[str, str] = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("//") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip()
    return dump_json(out)


def build_generic_fixes(jar_name: str, existing_names: Set[str], zread: Callable[[str], bytes]) -> Dict[str, Optional[bytes]]:
    rep: Dict[str, Optional[bytes]] = {}

    def get_bytes(p: str) -> bytes:
        v = rep.get(p)
        return v if v is not None else zread(p)

    # A. Strip dead "refmap" in mixin JSONs & fix enderio.mixins.json comments
    for p in sorted(existing_names):
        if p.endswith(".json") and "mixin" in p.lower() and "/" not in p:
            raw = get_bytes(p)
            raw_str = raw.decode("utf-8", "replace")
            had_bom = raw.startswith(b"\xef\xbb\xbf")
            syntax_fixed = False
            try:
                obj = json.loads(raw_str)
            except Exception:
                txt = _strip_json_comments_and_trailing_commas(raw_str)
                try:
                    obj = json.loads(txt)
                    syntax_fixed = True
                except Exception:
                    continue
            if isinstance(obj, dict):
                removed_refmap = False
                refmap = obj.get("refmap")
                if isinstance(refmap, str) and refmap not in existing_names:
                    del obj["refmap"]
                    removed_refmap = True
                if had_bom or syntax_fixed or removed_refmap:
                    rep[p] = dump_json(obj)

    # B. Strip UTF-8 BOM from all .json and .mcmeta across jar (safe & idempotent)
    for p in sorted(existing_names):
        if p.endswith((".json", ".mcmeta")) and p not in rep:
            raw = zread(p)
            if raw.startswith(b"\xef\xbb\xbf"):
                rep[p] = raw[3:]

    # C. Mark unregistered Registrate flowing_* fluids as optional in data/*/tags/fluid/*.json
    for p in sorted(existing_names):
        if "/tags/fluid/" in p and p.endswith(".json"):
            raw = get_bytes(p)
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception:
                continue
            vals = obj.get("values")
            if isinstance(vals, list):
                new_vals = []
                changed = False
                for v in vals:
                    if isinstance(v, str) and v in OPTIONAL_FLOWING_TAGS:
                        new_vals.append({"id": v, "required": False})
                        changed = True
                    else:
                        new_vals.append(v)
                if changed:
                    obj["values"] = new_vals
                    rep[p] = dump_json(obj)

    # D. Fix cube_* parent + elements conflict
    if jar_name in CUBE_ELEMENTS_TO_BLOCK:
        for p in sorted(existing_names):
            if "/models/block/" in p and p.endswith(".json"):
                raw = get_bytes(p)
                try:
                    obj = json.loads(raw.decode("utf-8"))
                except Exception:
                    continue
                if isinstance(obj, dict) and "elements" in obj:
                    par = obj.get("parent", "")
                    if par in (
                        "minecraft:block/cube_all", "block/cube_all",
                        "minecraft:block/cube", "block/cube",
                        "minecraft:block/cube_column", "block/cube_column",
                    ):
                        obj["parent"] = "minecraft:block/block"
                        rep[p] = dump_json(obj)

    # E. Rejected block/entity/item models using items.png sprites (must run BEFORE particle check)
    rep.update(patch_rejected_item_sprites_in_block_models(jar_name, existing_names, get_bytes))

    # F. Fix missing "particle" in models
    if jar_name in PARTICLE_FIX_JARS:
        for p in sorted(existing_names):
            if ("/models/block/" in p or "/models/entity/" in p or "/models/item/" in p) and p.endswith(".json"):
                # Don't add particle to plain item/generated models that have no elements unless already flagged
                raw = get_bytes(p)
                try:
                    obj = json.loads(raw.decode("utf-8"))
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                tex = obj.get("textures")
                if not isinstance(tex, dict) or "particle" in tex:
                    continue
                has_geo = ("elements" in obj) or (obj.get("loader") == "neoforge:obj") or (p.endswith("/textures.json"))
                is_flagged_item = (
                    "/models/item/" in p
                    and any(s in p for s in ("infinity_shield_", "detonator", "_laser_turret", "meka_gun", "mts."))
                )
                if has_geo or is_flagged_item:
                    pick = _pick_particle_texture(tex)
                    if pick:
                        tex["particle"] = pick
                        rep[p] = dump_json(obj)

    # G. Mod-specific deterministic fixes
    if jar_name == "createdeco-2.1.4.jar":
        rep.update(build_createdeco_replacements(existing_names, zread))

    elif jar_name == "arseng-2.1.1-beta.jar":
        for p in (
            "assets/arseng/models/part/source_p2p_tunnel.json",
            "assets/arseng/models/part/spell_p2p_tunnel.json",
        ):
            if p in existing_names:
                obj = json.loads(get_bytes(p).decode("utf-8"))
                if obj.get("parent") == "ae2:part/p2p/p2p_tunnel_base":
                    obj["parent"] = "ae2:part/p2p_tunnel_base"
                    rep[p] = dump_json(obj)

    elif jar_name == "Applied-Mekanistics-1.6.0+26.4.jar":
        rep["assets/appmek/ae2/parts/chemical_p2p_tunnel.json"] = dump_json({
            "model": {
                "type": "ae2:composite",
                "models": [
                    {"type": "ae2:model", "model": "appmek:part/p2p_tunnel_chemical"},
                    {"type": "ae2:p2p_tunnel_frequency"},
                    {
                        "type": "ae2:status_indicator",
                        "active": "ae2:part/p2p_tunnel_status_has_channel",
                        "powered": "ae2:part/p2p_tunnel_status_on",
                        "unpowered": "ae2:part/p2p_tunnel_status_off",
                    },
                ],
            }
        })
        if "assets/appmek/models/part/p2p_tunnel_chemical.json" not in existing_names:
            rep["assets/appmek/models/part/p2p_tunnel_chemical.json"] = dump_json({
                "parent": "ae2:part/p2p_tunnel_base",
                "textures": {"type": "appmek:part/p2p_tunnel_chemical"},
            })
        if "assets/appmek/items/chemical_p2p_tunnel.json" not in existing_names:
            rep["assets/appmek/items/chemical_p2p_tunnel.json"] = dump_json({
                "model": {"type": "minecraft:model", "model": "appmek:item/chemical_p2p_tunnel"}
            })
        if "assets/appmek/models/item/chemical_p2p_tunnel.json" not in existing_names:
            rep["assets/appmek/models/item/chemical_p2p_tunnel.json"] = dump_json({
                "parent": "ae2:item/p2p_tunnel_base",
                "textures": {"type": "appmek:part/p2p_tunnel_chemical"},
            })

    elif jar_name == "oritech-2.0.0-exp18.jar":
        p_ext = "assets/oritech/blockstates/power_bank_addon_extender.json"
        if p_ext in existing_names:
            obj = json.loads(get_bytes(p_ext).decode("utf-8"))
            ext_changed = False
            variants = obj.get("variants", {})
            if variants and any("addon_used=" not in k for k in variants):
                new_v = {}
                for k, v in variants.items():
                    if "addon_used=" in k:
                        new_v[k] = v
                    else:
                        new_v[f"addon_used=false,{k}"] = v
                        new_v[f"addon_used=true,{k}"] = v
                obj["variants"] = new_v
                ext_changed = True
            if obj.get("athena:loader") == "oritech:colored_ctm":
                obj["athena:loader"] = "athena:ctm"
                ext_changed = True
            if ext_changed:
                rep[p_ext] = dump_json(obj)
        if "assets/oritech/lang/zh_TW.json" in existing_names:
            if "assets/oritech/lang/zh_tw.json" not in existing_names:
                rep["assets/oritech/lang/zh_tw.json"] = zread("assets/oritech/lang/zh_TW.json")
            rep["assets/oritech/lang/zh_TW.json"] = None

    elif jar_name == "Powah-26.4.0-alpha.jar":
        p_ec = "assets/powah/textures/item/ender_core.png.mcmeta"
        if p_ec in existing_names:
            obj = json.loads(get_bytes(p_ec).decode("utf-8"))
            frames = obj.get("animation", {}).get("frames")
            if isinstance(frames, list) and any(isinstance(x, int) and x >= 1 for x in frames):
                obj["animation"]["frames"] = [0]
                rep[p_ec] = dump_json(obj)

    elif jar_name == "garnished-2.1.9.2+26.4.jar":
        p_vd = "assets/garnished/textures/item/volatile_dust.png.mcmeta"
        if p_vd in existing_names:
            obj = json.loads(get_bytes(p_vd).decode("utf-8"))
            frames = obj.get("animation", {}).get("frames")
            if isinstance(frames, list) and any(isinstance(x, int) and x >= 6 for x in frames):
                obj["animation"]["frames"] = [min(x, 5) if isinstance(x, int) else x for x in frames]
                rep[p_vd] = dump_json(obj)

    elif jar_name == "mekanism_lasers-1.1.10.3-c-prerelease.jar":
        p_es = "assets/mekanism_lasers/models/block/energy_storage_cell.json"
        if p_es in existing_names:
            txt = get_bytes(p_es).decode("utf-8")
            if '"#missing"' in txt:
                rep[p_es] = txt.replace('"#missing"', '"#1"').encode("utf-8")

    elif jar_name == "createaddition-1.7.3.jar":
        p_sl = "assets/createaddition/models/block/connector/small_light.json"
        if p_sl in existing_names:
            obj = json.loads(get_bytes(p_sl).decode("utf-8"))
            if "textures" not in obj:
                obj["textures"] = {
                    "0": "createaddition:block/connector/connector",
                    "particle": "createaddition:block/connector/connector",
                }
                s = dump_json(obj).decode("utf-8").replace('"#missing"', '"#0"')
                rep[p_sl] = s.encode("utf-8")
        p_ep = "assets/createaddition/models/block/electric_pump/block_pump_partial.json"
        if p_ep in existing_names:
            obj = json.loads(get_bytes(p_ep).decode("utf-8"))
            changed = False
            for el in obj.get("elements", []):
                for face in el.get("faces", {}).values():
                    if face.get("texture") in ("0", "#missing"):
                        face["texture"] = "#0"
                        changed = True
            if changed:
                rep[p_ep] = dump_json(obj)

    elif jar_name == "ExtremeReactors2-26.4-2.4.28.jar":
        p_ez = "assets/bigreactors/blockstates/energizerstatus.json"
        if p_ez not in existing_names:
            rep[p_ez] = dump_json({
                "variants": {"": {"model": "bigreactors:block/energizer/casing_00_single"}}
            })

    elif jar_name == "sliceanddice-4.3.4+26.4.jar":
        p_fi = "assets/sliceanddice/items/fertilizer_bucket.json"
        if p_fi not in existing_names:
            rep[p_fi] = dump_json({
                "model": {
                    "type": "neoforge:fluid_container",
                    "fluid": "sliceanddice:fertilizer",
                    "textures": {
                        "base": "minecraft:item/bucket",
                        "fluid": "neoforge:item/mask/bucket_fluid",
                    },
                }
            })
        p_fm = "assets/sliceanddice/models/item/fertilizer_bucket.json"
        if p_fm in existing_names:
            obj = json.loads(get_bytes(p_fm).decode("utf-8"))
            if "loader" in obj:
                rep[p_fm] = dump_json({
                    "parent": "minecraft:item/generated",
                    "textures": {"layer0": "minecraft:item/bucket"},
                })

    elif jar_name == "create-enchantment-industry-2.5.4b.jar":
        p_atl = "assets/minecraft/atlases/blocks.json"
        if p_atl in existing_names:
            obj = json.loads(get_bytes(p_atl).decode("utf-8"))
            srcs = obj.get("sources", [])
            bad = {
                "create_enchantment_industry:fluid/crystal_essence_flow",
                "create_enchantment_industry:fluid/crystal_essence_still",
                "create_enchantment_industry:fluid/apotheotic_essence_flow",
                "create_enchantment_industry:fluid/apotheotic_essence_still",
            }
            new_srcs = [s for s in srcs if not (isinstance(s, dict) and s.get("resource") in bad)]
            if len(new_srcs) != len(srcs):
                obj["sources"] = new_srcs
                rep[p_atl] = dump_json(obj)
        p_xp_unit = "data/create_enchantment_industry/data_maps/fluid/unit/experience.json"
        if p_xp_unit in existing_names:
            obj = json.loads(get_bytes(p_xp_unit).decode("utf-8"))
            vals = obj.get("values", {})
            if "enderio:xpjuice" in vals:
                if "enderio:xp_juice" not in vals:
                    vals["enderio:xp_juice"] = vals["enderio:xpjuice"]
                del vals["enderio:xpjuice"]
                rep[p_xp_unit] = dump_json(obj)
        p_xp_fuel = "data/create_enchantment_industry/data_maps/item/experience_fuel.json"
        if p_xp_fuel in existing_names:
            obj = json.loads(get_bytes(p_xp_fuel).decode("utf-8"))
            vals = obj.get("values", {})
            # In MC 26.4 ItemStack.CODEC fails during early DataMapLoader before Item components bind;
            # ExperienceFuel.get() natively handles experience_bucket via GenericItemEmptying.emptyItem() -> (1000 XP, bucket).
            if "create_enchantment_industry:experience_bucket" in vals:
                del vals["create_enchantment_industry:experience_bucket"]
                rep[p_xp_fuel] = dump_json(obj)

    elif jar_name == "compactmachines-neoforge-7.0.89.jar":
        p_mva = "assets/compactmachines/models/block/machine_void_air.json"
        if p_mva in existing_names:
            obj = json.loads(get_bytes(p_mva).decode("utf-8"))
            if obj.get("textures", {}).get("particle") == "compactmachines:none":
                obj["textures"]["particle"] = "minecraft:missingno"
                rep[p_mva] = dump_json(obj)

    elif jar_name == "CompactMekanismMachinesPlus-26.4-0.4.2.jar":
        for p_cf in (
            "assets/compactmekanismmachinesplus/models/block/compact_fusion_reactor/active.json",
            "assets/compactmekanismmachinesplus/models/block/compact_fusion_reactor/inactive.json",
        ):
            if p_cf in existing_names:
                txt = get_bytes(p_cf).decode("utf-8")
                ntxt = (
                    txt.replace("mekanismgenerators:block/reactor_frame", "mekanismgenerators:block/fusion_reactor_frame")
                    .replace("mekanismgenerators:block/reactor_controller_on", "mekanismgenerators:block/fusion_reactor_controller_on")
                    .replace("mekanismgenerators:block/reactor_controller", "mekanismgenerators:block/fusion_reactor_controller")
                )
                if ntxt != txt:
                    rep[p_cf] = ntxt.encode("utf-8")

    elif jar_name == "create_connected-1.3.4-mc1.21.1.jar":
        if "assets/create_connected/lang/README.md" in existing_names:
            rep["assets/create_connected/lang/README.md"] = None
        fallback_map = {
            "assets/create_connected/models/block/fan_transmutation_catalyst/block.json": ("content", "minecraft:block/water_flow"),
            "assets/create_connected/models/block/fan_soul_stripping_catalyst/block.json": ("content", "minecraft:block/soul_sand"),
            "assets/create_connected/models/block/fan_enriched_catalyst/block.json": ("content", "minecraft:block/amethyst_block"),
            "assets/create_connected/models/block/fan_glooming_catalyst/block.json": ("content", "minecraft:block/sculk"),
        }
        for p_cat, (slot, tex_val) in fallback_map.items():
            if p_cat in existing_names:
                obj = json.loads(get_bytes(p_cat).decode("utf-8"))
                t = obj.get("textures", {})
                cur = t.get(slot, "")
                if cur.startswith(("create_shimmer:", "createnetherindustry:", "create_the_factory_must_grow:", "create_dd:", "create_garnished:")):
                    t[slot] = tex_val
                    rep[p_cat] = dump_json(obj)

    elif jar_name == "Create Encased-26.4-1.10.1-fix1.jar":
        p_sa = "assets/createcasing/models/block/shaft/andesite.json"
        if p_sa not in existing_names:
            rep[p_sa] = dump_json({"parent": "create:block/shaft"})

    elif jar_name == "create-26.4-6.0.11.jar":
        if "assets/create/lang/README.md" in existing_names:
            rep["assets/create/lang/README.md"] = None
        p_cm = "assets/create/models/block/creative_motor/block.json"
        if p_cm in existing_names:
            raw = get_bytes(p_cm).decode("utf-8")
            obj = json.loads(raw)
            changed = False
            for el in obj.get("elements", []):
                for face in el.get("faces", {}).values():
                    uv = face.get("uv")
                    if isinstance(uv, list) and len(uv) == 4 and any(v > 16 for v in uv):
                        face["uv"] = [min(max(v, 0), 16) for v in uv]
                        changed = True
            if changed:
                rep[p_cm] = dump_json(obj)

    elif jar_name == "copycats-3.0.11+mc.26.4-neoforge.jar":
        if "assets/copycats/lang/README.md" in existing_names:
            rep["assets/copycats/lang/README.md"] = None

    elif jar_name == "create_bb-1.0.8.jar":
        p_mtl = "assets/create_bb/models/block/bogie/textures.mtl"
        if p_mtl in existing_names:
            norm = get_bytes(p_mtl).decode("utf-8").replace("\r\n", "\n")
            ntxt = re.sub(r"(?m)(^newmtl none\n)(map_Kd [^\n]+\n)\2+", r"\1\2", norm)
            if re.search(r"(?m)^newmtl none$(?!\nmap_Kd\b)", ntxt):
                ntxt = re.sub(r"(?m)^(newmtl none)$(?!\nmap_Kd\b)", r"\1\nmap_Kd #frame", ntxt)
            if ntxt != norm:
                rep[p_mtl] = ntxt.encode("utf-8")

    elif jar_name == "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar":
        if "assets/byg/textures/block/track/TODO.txt" in existing_names:
            rep["assets/byg/textures/block/track/TODO.txt"] = None
        # Fix newmtl none missing map_Kd in .mtl files (and deduplicate any earlier double-insert)
        for p_mtl in sorted(existing_names):
            if p_mtl.endswith(".mtl"):
                norm = get_bytes(p_mtl).decode("utf-8", "replace").replace("\r\n", "\n")
                ntxt = re.sub(r"(?m)(^newmtl none\n)(map_Kd [^\n]+\n)\2+", r"\1\2", norm)
                if re.search(r"(?m)^newmtl none$(?!\nmap_Kd\b)", ntxt):
                    m = re.search(r"(?m)^map_Kd\s+(\S+)", ntxt)
                    fallback = m.group(1) if m else "#0"
                    ntxt = re.sub(r"(?m)^(newmtl none)$(?!\nmap_Kd\b)", rf"\1\nmap_Kd {fallback}", ntxt)
                if ntxt != norm:
                    rep[p_mtl] = ntxt.encode("utf-8")
        # Fix railways:buffer missing waterlogged=false/true combinations
        p_buf = "assets/railways/blockstates/buffer.json"
        if p_buf in existing_names:
            obj = json.loads(get_bytes(p_buf).decode("utf-8"))
            variants = obj.get("variants", {})
            if variants and any("waterlogged=" not in k for k in variants):
                new_v = {}
                for k, v in variants.items():
                    if "waterlogged=" in k:
                        new_v[k] = v
                    else:
                        new_v[f"{k},waterlogged=false"] = v
                        new_v[f"{k},waterlogged=true"] = v
                obj["variants"] = new_v
                rep[p_buf] = dump_json(obj)

    elif jar_name == "createdieselgenerators-1.21.1-1.3.16.jar":
        if "assets/createdieselgenerators/lang/de_DE.json" in existing_names:
            if "assets/createdieselgenerators/lang/de_de.json" not in existing_names:
                rep["assets/createdieselgenerators/lang/de_de.json"] = zread("assets/createdieselgenerators/lang/de_DE.json")
            rep["assets/createdieselgenerators/lang/de_DE.json"] = None

    elif jar_name == "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar":
        for p_sm in (
            "assets/enderio/textures/block/alloy_smelter_front_active.png.mcmeta",
            "assets/enderio/textures/block/smelter_front_active.png.mcmeta",
        ):
            if p_sm in existing_names:
                raw_str = get_bytes(p_sm).decode("utf-8")
                try:
                    json.loads(raw_str)
                except Exception:
                    cleaned = _strip_json_comments_and_trailing_commas(raw_str)
                    try:
                        obj = json.loads(cleaned)
                        rep[p_sm] = dump_json(obj)
                    except Exception:
                        pass

    elif jar_name == "easy_mob_farm-neoforge-26.4-11.2.0.jar":
        for p_glm in (
            "data/easy_mob_farm/loot_modifiers/global_loot_modifiers.json",
            "data/easy_mob_farm/forge/loot_modifiers/global_loot_modifiers.json",
        ):
            if p_glm in existing_names and len(get_bytes(p_glm).strip()) == 0:
                rep[p_glm] = dump_json({"replace": False, "entries": []})

    elif jar_name == "bronze-neoforge-2.3.0+26.4.jar":
        p_tr = "assets/bronze/lang/tr_tr.json"
        if p_tr in existing_names:
            txt = get_bytes(p_tr).decode("utf-8", "replace")
            try:
                json.loads(txt)
            except json.JSONDecodeError:
                fixed = re.sub(r'(")\s*\r?\n(\s*")', r'\1,\n\2', txt)
                fixed = _strip_json_comments_and_trailing_commas(fixed)
                obj = json.loads(fixed)
                rep[p_tr] = dump_json(obj)

    elif jar_name == "ntgl-26.4-3.1.8.jar":
        p_wb = "assets/ntgl/blockstates/workbench.json"
        if p_wb in existing_names:
            obj = json.loads(get_bytes(p_wb).decode("utf-8"))
            if "facing=north" in obj.get("variants", {}):
                rep[p_wb] = dump_json({"variants": {"": {"model": "ntgl:block/workbench"}}})
        p_ru = "assets/ntgl/lang/ru_ru.json"
        if p_ru in existing_names:
            txt = get_bytes(p_ru).decode("utf-8", "replace")
            try:
                json.loads(txt)
            except json.JSONDecodeError:
                fixed = _strip_json_comments_and_trailing_commas(txt)
                fixed = re.sub(r'(")\s*\r?\n(\s*")', r'\1,\n\2', fixed)
                rep[p_ru] = dump_json(json.loads(fixed))
        p_mn = "assets/ntgl/models/item/mini_nuke.json"
        if p_mn in existing_names:
            txt = get_bytes(p_mn).decode("utf-8")
            if "ntgl:guns/fatman/mini_nuke" in txt:
                rep[p_mn] = txt.replace("ntgl:guns/fatman/mini_nuke", "ntgl:weapons/fatman/mini_nuke").encode("utf-8")
        for armor_part in ("t45_helmet", "t45_left_arm", "t45_left_leg", "t45_right_arm", "t45_right_leg", "t45_body"):
            p_ap = f"assets/ntgl/models/item/{armor_part}.json"
            if p_ap in existing_names:
                txt = get_bytes(p_ap).decode("utf-8")
                if "nukacraft:" in txt:
                    ntxt = txt.replace("nukacraft:item/power_armor/t45/t45_body", "ntgl:item/power_armor/t45/t45_helmet")
                    ntxt = ntxt.replace("nukacraft:", "ntgl:")
                    rep[p_ap] = ntxt.encode("utf-8")
        for missing_item, fallback_tex in [
            ("assets/ntgl/models/item/shotshell.json", "ntgl:item/round10mm"),
            ("assets/ntgl/models/item/silencer.json", "ntgl:item/gun_muzzle"),
        ]:
            if missing_item in existing_names:
                obj = json.loads(get_bytes(missing_item).decode("utf-8"))
                cur = obj.get("textures", {}).get("layer0", "")
                if cur.startswith("ntgl:item/"):
                    tex_png = f"assets/ntgl/textures/{cur.split(':', 1)[1]}.png"
                    if tex_png not in existing_names:
                        # pick any existing ntgl item texture fallback if target missing
                        fb_png = f"assets/ntgl/textures/{fallback_tex.split(':', 1)[1]}.png"
                        if fb_png not in existing_names:
                            cands = [x for x in sorted(existing_names) if x.startswith("assets/ntgl/textures/item/") and x.endswith(".png")]
                            if cands:
                                fallback_tex = "ntgl:" + cands[0][len("assets/ntgl/textures/"):-4]
                        obj["textures"]["layer0"] = fallback_tex
                        rep[missing_item] = dump_json(obj)
        p_snd = "assets/ntgl/sounds.json"
        if p_snd in existing_names:
            sj = json.loads(get_bytes(p_snd).decode("utf-8"))
            changed = False
            for ev, data in list(sj.items()):
                sounds = data.get("sounds", [])
                new_sounds = []
                for s in sounds:
                    sname = s.get("name") if isinstance(s, dict) else s
                    if isinstance(sname, str) and sname.startswith("ntgl:"):
                        zp = f"assets/ntgl/sounds/{sname.split(':', 1)[1]}.ogg"
                        if zp not in existing_names:
                            changed = True
                            if sname == "ntgl:item/assault_rifle/cock":
                                repl_name = "ntgl:item/rifle/cock"
                            elif sname == "ntgl:item/bazooka/fire":
                                repl_name = "ntgl:item/assault_rifle/fire"
                            else:
                                continue
                            if isinstance(s, dict):
                                s = dict(s, name=repl_name)
                            else:
                                s = repl_name
                    new_sounds.append(s)
                data["sounds"] = new_sounds
            if changed:
                rep[p_snd] = dump_json(sj)

    elif jar_name == "Immersive-Vehicles-26.4-24.0.0.jar":
        for p_bad in sorted(existing_names):
            if p_bad.endswith(".json") and (
                p_bad.endswith("default_car.json")
                or p_bad.endswith("default_plane.json")
                or p_bad.endswith("cold_sweat/filename.json")
                or "/cold_sweat/" in p_bad
            ):
                txt = get_bytes(p_bad).decode("utf-8", "replace")
                try:
                    json.loads(txt)
                except json.JSONDecodeError:
                    # Quote unquoted keys / strip trailing commas & comments
                    fixed = _strip_json_comments_and_trailing_commas(txt)
                    fixed = re.sub(r'(?m)^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', fixed)
                    try:
                        obj = json.loads(fixed)
                        rep[p_bad] = dump_json(obj)
                    except json.JSONDecodeError:
                        pass

    elif jar_name == "jegn-1.8.5+neoforge26.4.jar":
        for bad in (
            "assets/jeg/textures/entity/phantom_gunner/phantom_gunnerTEMPLATE.psd",
            "assets/jeg/textures/gui/attachmentsBak.png",
        ):
            if bad in existing_names:
                rep[bad] = None

    elif jar_name == "tacz-neoforge-26.4-1.2.0-hotfix2.jar":
        for bad in ("assets/tacz/custom/tacz_default_gun/README.txt",):
            if bad in existing_names:
                rep[bad] = None
        for p_tr in (
            "assets/tacz/lang/tr-TR.json",
            "assets/tacz/custom/tacz_default_gun/assets/tacz/lang/tr-TR.json",
        ):
            if p_tr in existing_names:
                lc = p_tr.replace("tr-TR.json", "tr_tr.json")
                if lc not in existing_names:
                    rep[lc] = zread(p_tr)
                rep[p_tr] = None
        p_wl = "data/tacz/tags/entity_type/interact_key/whitelist.json"
        if p_wl in existing_names:
            obj = json.loads(get_bytes(p_wl).decode("utf-8"))
            vals = obj.get("values", [])
            if "minecraft:boat" in vals or "minecraft:chest_boat" in vals:
                new_vals = []
                added_tag = False
                for v in vals:
                    if v in ("minecraft:boat", "minecraft:chest_boat"):
                        if not added_tag:
                            new_vals.append("#minecraft:boat")
                            added_tag = True
                    else:
                        new_vals.append(v)
                obj["values"] = new_vals
                rep[p_wl] = dump_json(obj)

    elif jar_name in ("BrandonsCore-26.4-3.2.1.9999.jar", "Draconic-Evolution-26.4-3.1.4.9999.jar"):
        for p in sorted(existing_names):
            if "/lang/" in p and p.endswith(".lang"):
                lc_json = p.rsplit("/", 1)[0] + "/" + Path(p).stem.lower() + ".json"
                if lc_json not in existing_names:
                    rep[lc_json] = _convert_legacy_lang(zread(p))
                rep[p] = None
            elif p.endswith("en_us-old.json"):
                rep[p] = None

    return rep


def verify_all_58_archives(problems: List[str]) -> None:
    for jar_name in BATCH_5_JARS:
        jp = MODS_DIR / jar_name
        if not jp.exists():
            problems.append(f"MISSING MOD JAR: {jar_name}")
            continue
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                problems.append(f"CORRUPT ZIP ENTRY in {jar_name}: {bad}")
            names = zf.namelist()
            if len(names) != len(set(names)):
                problems.append(f"DUPLICATE ZIP ENTRIES in {jar_name}")
            sigs = [n for n in names if n.startswith("META-INF/") and n.upper().endswith((".SF", ".RSA", ".DSA", ".EC"))]
            if sigs:
                problems.append(f"JAR SIGNATURE PRESENT in {jar_name}: {sigs}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch Batch 5 Tech/Storage/Logistics/Firearms mods for MC 26.4.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", action="store_true", help="Apply all Batch 5 fixes.")
    group.add_argument("--check", action="store_true", help="Check whether all Batch 5 fixes are applied (0 problems = exit 0).")
    args = parser.parse_args()

    check_only = args.check
    problems: List[str] = []

    # Step 1: Java OW2 ASM bytecode fixes
    asm_rc = run_asm_patcher(check_only=check_only)
    if asm_rc != 0:
        if check_only:
            problems.append("ASM bytecode patches incomplete or needed")
        else:
            return asm_rc

    # Step 2: Python deterministic JSON/Asset/Mixin/Lang/Toml fixes across all 58 Batch 5 jars
    total_touched = 0
    for jar_name in BATCH_5_JARS:
        jp = MODS_DIR / jar_name
        if not jp.exists():
            problems.append(f"MISSING JAR: {jar_name}")
            continue
        with zipfile.ZipFile(jp, "r") as zf:
            existing = set(zf.namelist())
            rep = build_generic_fixes(jar_name, existing, zf.read)
        if rep:
            if update_jar(jar_name, check_only, rep, problems, label="B5"):
                total_touched += 1

    # Step 3: Archive integrity & signature verification
    verify_all_58_archives(problems)

    if check_only:
        if problems:
            print(f"[CHECK FAILED] {len(problems)} problem(s):")
            for p in problems:
                print("  -", p)
            return 1
        print(f"[CHECK OK] All {len(BATCH_5_JARS)} Batch 5 jars verified clean.")
        return 0

    print(f"[APPLY DONE] Updated {total_touched} jar(s) cleanly across {len(BATCH_5_JARS)} Batch 5 jars.")
    if problems:
        for p in problems:
            print("  WARN:", p)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
