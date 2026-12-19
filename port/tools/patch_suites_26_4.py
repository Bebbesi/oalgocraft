#!/usr/bin/env python3
"""Batch 2 Merged Suites & Bundles patcher and verifier (MC 26.4 / NeoForge 26.4.0.32-beta).

Deterministic, idempotent bytecode (OW2 ASM) + resource/JSON/packaging patcher for the 19
merged suite/bundle jars in Batch 2:

Bytecode fixes:
  1. Titanium-Suite-26.4.jar:
     - FunctionalStorageClient.lambda$init$0(RegisterEvent): registers
       functionalstorage:drawer, functionalstorage:framed (SPECIAL_MODEL_RENDERER_TYPE) and
       functionalstorage:tool (ITEM_TINT_SOURCE_TYPE).
     - ClientProxy.registerClientRegistries(RegisterEvent): registers
       industrialforegoing:infinity_tier, industrialforegoing:imprisoned_mob
       (ITEM_TINT_SOURCE_TYPE) and industrialforegoing:hydroponic_processor (ITEM_MODEL_TYPE).
  2. AE2-Suite-26.4.jar:
     - ClientRegistryHandler.registerTESR(RegisterEvent): registers
       extendedae:assembler_matrix_glass, extendedae:ex_drive (BLOCK_STATE_MODEL_TYPE).
  3. McJty-Suite-26.4.jar:
     - XNetClient.registerScreens(RegisterEvent): registers xnet:cable
       (BLOCK_STATE_MODEL_DISPATCHER_TYPE).
     - RFToolsBuilderClient.registerMenuScreens(RegisterEvent): registers
       rftoolsbuilder:shield (BLOCK_STATE_MODEL_DISPATCHER_TYPE).
  4. Fuzs-Suite-26.4.jar:
     - MutantMonstersNeoForgeClient: subscribes RegisterEvent on mutantmonsters mod bus
       and registers mutantmonsters:endersoul_hand (SPECIAL_MODEL_RENDERER_TYPE).
  5. Immersive-Suite-26.4.jar:
     - immersive_aircraft.neoforge.cobalt.registration.RegistrationImpl: invokes
       immersive_aircraft.Renderer.bootstrap() and immersive_machinery.Renderer.bootstrap()
       during RegisterEvent(ENTITY_RENDERER) instead of late FMLClientSetupEvent, eliminating
       all 13 "No renderer registered" warnings and restoring entity rendering.
  7. Cucumber-Suite-26.4.jar:
     - BaseReusableItem.lambda$new$0(int, Item$Properties): when durability < 1 (unbreakable
       items such as mysticalagriculture:master_infusion_crystal), call stacksTo(1) instead
       of durability(0), preventing MAX_DAMAGE=0 / DAMAGE=0 ItemStackTemplate warnings.
     - Jetpack.fromJson(JsonObject): adds Jetpack.getCompat(JsonObject, String) fallback
       mapping all 12 renamed 1.21.1 camelCase keys (armorPoints, craftingMaterial,
       knockbackResistance, speedVertical, accelVertical, speedSideways, speedHoverAscend,
       speedHoverDescend, speedHover, sprintSpeedMulti, sprintSpeedMultiVertical,
       sprintFuelMulti) -> 26.4 snake_case keys, fixing all 14 Iron Jetpacks NPEs.
  8. Puffish-Suite-26.4.jar:
     - BuiltinJson.lambda$parseAttribute$0(Identifier): normalizes legacy 1.21.1
       minecraft:generic.*, minecraft:player.*, and minecraft:zombie.* attribute IDs
       to minecraft:<name> when the legacy ID is absent from BuiltInRegistries.ATTRIBUTE.
  9. QoL-Bundle-26.4.jar:
     - StickUtil.getAllUpgrades(): adds ACC_SYNCHRONIZED to eliminate the parallel
       RegistryDataLoader ArrayList lazy-init race (ArrayIndexOutOfBoundsException).

Resource, JSON & packaging fixes:
  - Mekanism-Suite-26.4.jar: removes 54 unsupported mekanismadditions *_slab/*_stairs
    athena-compat overrides (falling back to valid vanilla blockstates), migrates 108 full
    plastic block athena-compat overrides from mekanism:block_slab_stairs_ctm -> athena:ctm,
    and fixes thermal_evaporation_controller.json active variants from
    mekanism:single_face_ctm -> athena:ctm (with light_emission=15).
  - Titanium-Suite-26.4.jar: adds blockstates + models for all 10 industrialforegoing fluid
    blocks (160 variants), removes 5 legacy uppercase .lang files, renames uk_ua -> uk_ua.json,
    and adds particle texture ref to functionalstorage:block/lock.
  - McJty-Suite-26.4.jar: fixes rftoolsutility:models/block/tank.json (replaces legacy
    rftoolsutility:tankloader with minecraft:block/block; TankBakedModel is swapped in
    ModifyBakingResult) and adds particle texture refs to screen/creative_screen/
    environmental_controller.
  - QoL-Bundle-26.4.jar: fixes torchmaster:blockstates/invisible_light.json ({} -> air
    variant) and strips missing refmap keys from clumps.mixins.json &
    getittogetherdrops.mixins.json.
  - AE2-Suite-26.4.jar / Cucumber-Suite-26.4.jar / Xaero-Suite-26.4.jar: strips missing
    refmap keys from aeinfinitybooster.mixins.json, cucumber.mixins.json,
    xaeroworldmap.mixins.json.
  - Yungs-Suite-26.4.jar: strips illegal trailing commas in betterfortresses.mixins.json
    and betterwitchhuts.mixins.json.
  - FTB-Core-Suite-26.4.jar: migrates all 21 legacy assets/ftblibrary/textures/faces/*/*.invisible
    markers (eliminating all 16 "using legacy invisible texture" ERRORs across alexsmobs,
    artifacts, environmental, undergarden, and upgrade_aquatic), and moves unscoped
    assets/minecraft/atlases/blocks.json (icons/) -> assets/minecraft/atlases/gui.json
    scoped via neoforge:namespaced_directory (namespace=ftblibrary), eliminating ~119
    Duplicate sprite warnings (ftblibrary:icons/* and voicechat:icons/*).
  - Macaws-Suite-26.4.jar: strips UTF-8 BOM from 158 JSON files and adds particle ref to
    mcwwindows:block/gothic/iron_bars.
  - Mystical-Suite-26.4.jar / Sophisticated-Suite-26.4.jar: adds particle texture refs to
    mysticalagriculture:item/supremium_staff and sophisticatedbackpacks:item/sleeping_bag_preview;
    migrates all 6 data/mysticalagradditions/tinkering/materials/stats/*.json files from
    legacy Tinkers 1.18 stat schema (tconstruct:extra -> tconstruct:binding; camelCase
    head/handle keys & handle multiplier-to-percent offsets -> Tinkers 26.4 schema);
    adds Tinkers 26.4 ComposableModifier JSONs for mysticalagradditions:prosperous and
    mysticalagradditions:soul_siphoner (fixing all 6 unregistered modifier ERRORs).
  - All 19 Batch 2 jars: strips any JAR signatures and accepts ZIP_DEFLATED or ZIP_STORED .class
    entries (ZIP_DEFLATED L6 saves ~50 MiB and ~157 MB RSS per port/JAR_MERGE_BENCHMARK.md).

Usage:
  python port/tools/patch_suites_26_4.py --apply <mods_dir_or_jar>...
  python port/tools/patch_suites_26_4.py --check <mods_dir_or_jar>...
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BATCH2_JARS = [
    "AE2-Suite-26.4.jar",
    "Compass-Suite-26.4.jar",
    "Cucumber-Suite-26.4.jar",
    "Darkhax-Suite-26.4.jar",
    "FTB-Core-Suite-26.4.jar",
    "Fuzs-Suite-26.4.jar",
    "Iceberg-Suite-26.4.jar",
    "Immersive-Suite-26.4.jar",
    "Macaws-Suite-26.4.jar",
    "McJty-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "Moogs-Suite-26.4.jar",
    "Mystical-Suite-26.4.jar",
    "Puffish-Suite-26.4.jar",
    "QoL-Bundle-26.4.jar",
    "Sophisticated-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
    "Xaero-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
]

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Batch2SuitesPatcher {
    private static final String CLIENT_REGISTRIES = "net/minecraft/client/core/registries/ClientRegistries";
    private static final String NF_CLIENT_KEYS = "net/neoforged/neoforge/client/registries/NeoForgeClientRegistries$Keys";
    private static final String REGISTER_EVENT = "net/neoforged/neoforge/registries/RegisterEvent";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Batch2SuitesPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Paths.get(args[i]);
            if ("apply".equals(mode)) {
                applyJar(jar);
            } else if ("check".equals(mode)) {
                issues += checkJar(jar);
            } else {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }
        }
        if ("check".equals(mode) && issues > 0) {
            System.exit(1);
        }
    }

    private static boolean containsUtf8(byte[] bytes, String needle) {
        return new String(bytes, StandardCharsets.ISO_8859_1).contains(needle);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    private static void appendRegistryEntry(InsnList out, int eventVar, String keyOwner, String keyField,
                                            String ns, String path, String codecOwner, String codecField,
                                            String codecDesc) {
        LabelNode popLabel = new LabelNode();
        LabelNode doneLabel = new LabelNode();
        out.add(new VarInsnNode(Opcodes.ALOAD, eventVar));
        out.add(new FieldInsnNode(Opcodes.GETSTATIC, keyOwner, keyField, "L" + RESOURCE_KEY + ";"));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REGISTER_EVENT, "getRegistry",
            "(L" + RESOURCE_KEY + ";)L" + REGISTRY + ";", false));
        out.add(new InsnNode(Opcodes.DUP));
        out.add(new JumpInsnNode(Opcodes.IFNULL, popLabel));
        out.add(new LdcInsnNode(ns));
        out.add(new LdcInsnNode(path));
        out.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath",
            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
        out.add(new FieldInsnNode(Opcodes.GETSTATIC, codecOwner, codecField, codecDesc));
        out.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REGISTRY, "register",
            "(L" + REGISTRY + ";L" + IDENTIFIER + ";Ljava/lang/Object;)Ljava/lang/Object;", true));
        out.add(new InsnNode(Opcodes.POP));
        out.add(new JumpInsnNode(Opcodes.GOTO, doneLabel));
        out.add(popLabel);
        out.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{REGISTRY}));
        out.add(new InsnNode(Opcodes.POP));
        out.add(doneLabel);
        out.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
    }

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        int issues = 0;
        Set<String> present = new HashSet<>();
        Map<String, byte[]> targets = new HashMap<>();
        Set<String> watch = Set.of(
            "com/buuz135/functionalstorage/client/FunctionalStorageClient.class",
            "com/buuz135/industrial/proxy/client/ClientProxy.class",
            "com/glodblock/github/extendedae/client/ClientRegistryHandler.class",
            "mcjty/xnet/client/XNetClient.class",
            "mcjty/rftoolsbuilder/client/RFToolsBuilderClient.class",
            "fuzs/mutantmonsters/neoforge/client/MutantMonstersNeoForgeClient.class",
            "immersive_aircraft/neoforge/cobalt/registration/RegistrationImpl.class",
            "dev/ftb/mods/ftblibrary/client/icon/AtlasSpriteIconRenderer.class",
            "com/blakebr0/cucumber/item/BaseReusableItem.class",
            "com/blakebr0/ironjetpacks/registry/Jetpack.class",
            "net/puffish/skillsmod/api/json/BuiltinJson.class",
            "mrbysco/constructionstick/basics/StickUtil.class"
        );
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String n = e.getName();
                if (watch.contains(n)) {
                    targets.put(n, zf.getInputStream(e).readAllBytes());
                }
                if (n.endsWith(".class")) {
                    byte[] b = zf.getInputStream(e).readAllBytes();
                    if (containsUtf8(b, "Lnet/neoforged/fml/common/EventBusSubscriber;")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(b).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
                        if (cn.visibleAnnotations != null) {
                            for (AnnotationNode an : cn.visibleAnnotations) {
                                if ("Lnet/neoforged/fml/common/EventBusSubscriber;".equals(an.desc)) {
                                    boolean hasModid = false;
                                    if (an.values != null) {
                                        for (int i = 0; i < an.values.size(); i += 2) {
                                            if ("modid".equals(an.values.get(i))
                                                    && an.values.get(i + 1) != null
                                                    && !an.values.get(i + 1).toString().isEmpty()) {
                                                hasModid = true;
                                            }
                                        }
                                    }
                                    if (!hasModid) {
                                        System.out.println("UNSCOPED_EBS: " + fname + " :: " + cn.name);
                                        issues++;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if ("Titanium-Suite-26.4.jar".equals(fname)) {
            byte[] fs = targets.get("com/buuz135/functionalstorage/client/FunctionalStorageClient.class");
            if (fs == null || !containsUtf8(fs, "SPECIAL_MODEL_RENDERER_TYPE") || !containsUtf8(fs, "ITEM_TINT_SOURCE_TYPE")) {
                System.out.println("MISSING_PATCH: " + fname + " :: FunctionalStorageClient");
                issues++;
            }
            byte[] cp = targets.get("com/buuz135/industrial/proxy/client/ClientProxy.class");
            if (cp == null || !containsUtf8(cp, "infinity_tier") || !containsUtf8(cp, "hydroponic_processor")) {
                System.out.println("MISSING_PATCH: " + fname + " :: ClientProxy");
                issues++;
            }
        } else if ("AE2-Suite-26.4.jar".equals(fname)) {
            byte[] ae = targets.get("com/glodblock/github/extendedae/client/ClientRegistryHandler.class");
            if (ae == null || !containsUtf8(ae, "assembler_matrix_glass") || !containsUtf8(ae, "BLOCK_STATE_MODEL_TYPE")) {
                System.out.println("MISSING_PATCH: " + fname + " :: ClientRegistryHandler");
                issues++;
            }
        } else if ("McJty-Suite-26.4.jar".equals(fname)) {
            byte[] xn = targets.get("mcjty/xnet/client/XNetClient.class");
            if (xn == null || !containsUtf8(xn, "BLOCK_STATE_MODEL_DISPATCHER_TYPE") || !containsUtf8(xn, "cable")) {
                System.out.println("MISSING_PATCH: " + fname + " :: XNetClient");
                issues++;
            }
            byte[] rf = targets.get("mcjty/rftoolsbuilder/client/RFToolsBuilderClient.class");
            if (rf == null || !containsUtf8(rf, "BLOCK_STATE_MODEL_DISPATCHER_TYPE") || !containsUtf8(rf, "shield")) {
                System.out.println("MISSING_PATCH: " + fname + " :: RFToolsBuilderClient");
                issues++;
            }
        } else if ("Fuzs-Suite-26.4.jar".equals(fname)) {
            byte[] mm = targets.get("fuzs/mutantmonsters/neoforge/client/MutantMonstersNeoForgeClient.class");
            if (mm == null || !containsUtf8(mm, "SPECIAL_MODEL_RENDERER_TYPE") || !containsUtf8(mm, "endersoul_hand")) {
                System.out.println("MISSING_PATCH: " + fname + " :: MutantMonstersNeoForgeClient");
                issues++;
            }
        } else if ("Immersive-Suite-26.4.jar".equals(fname)) {
            byte[] im = targets.get("immersive_aircraft/neoforge/cobalt/registration/RegistrationImpl.class");
            if (im == null || !containsUtf8(im, "immersive_machinery/Renderer")) {
                System.out.println("MISSING_PATCH: " + fname + " :: RegistrationImpl");
                issues++;
            }
        } else if ("FTB-Core-Suite-26.4.jar".equals(fname)) {
            byte[] ftb = targets.get("dev/ftb/mods/ftblibrary/client/icon/AtlasSpriteIconRenderer.class");
            if (ftb == null || !containsUtf8(ftb, "icons/") || !containsUtf8(ftb, "GUI")) {
                System.out.println("MISSING_PATCH: " + fname + " :: AtlasSpriteIconRenderer");
                issues++;
            }
        } else if ("Cucumber-Suite-26.4.jar".equals(fname)) {
            byte[] cr = targets.get("com/blakebr0/cucumber/item/BaseReusableItem.class");
            if (cr == null || !containsUtf8(cr, "stacksTo")) {
                System.out.println("MISSING_PATCH: " + fname + " :: BaseReusableItem");
                issues++;
            }
            byte[] jp = targets.get("com/blakebr0/ironjetpacks/registry/Jetpack.class");
            if (jp == null || !containsUtf8(jp, "getCompat") || !containsUtf8(jp, "armorPoints")) {
                System.out.println("MISSING_PATCH: " + fname + " :: Jetpack");
                issues++;
            }
        } else if ("Puffish-Suite-26.4.jar".equals(fname)) {
            byte[] bj = targets.get("net/puffish/skillsmod/api/json/BuiltinJson.class");
            if (bj == null || !containsUtf8(bj, "generic.")) {
                System.out.println("MISSING_PATCH: " + fname + " :: BuiltinJson");
                issues++;
            }
        } else if ("QoL-Bundle-26.4.jar".equals(fname)) {
            byte[] su = targets.get("mrbysco/constructionstick/basics/StickUtil.class");
            if (su == null) {
                System.out.println("MISSING_PATCH: " + fname + " :: StickUtil missing");
                issues++;
            } else {
                ClassNode cn = new ClassNode();
                new ClassReader(su).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
                MethodNode mn = findMethod(cn, "getAllUpgrades", "()Ljava/util/List;");
                if (mn == null || (mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
                    System.out.println("MISSING_PATCH: " + fname + " :: StickUtil.getAllUpgrades not synchronized");
                    issues++;
                }
            }
        }
        return issues;
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!Set.of(
                "Titanium-Suite-26.4.jar",
                "AE2-Suite-26.4.jar",
                "McJty-Suite-26.4.jar",
                "Fuzs-Suite-26.4.jar",
                "Immersive-Suite-26.4.jar",
                "FTB-Core-Suite-26.4.jar",
                "Cucumber-Suite-26.4.jar",
                "Puffish-Suite-26.4.jar",
                "QoL-Bundle-26.4.jar"
        ).contains(fname)) {
            return;
        }

        boolean changed = false;
        Path tmp = jarPath.resolveSibling(fname + ".b2asm.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] bytes = zf.getInputStream(e).readAllBytes();

                if ("Titanium-Suite-26.4.jar".equals(fname)
                        && "com/buuz135/functionalstorage/client/FunctionalStorageClient.class".equals(name)) {
                    if (!containsUtf8(bytes, "SPECIAL_MODEL_RENDERER_TYPE")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "lambda$init$0", "(L" + REGISTER_EVENT + ";)V");
                        if (mn == null) throw new IllegalStateException("Missing FunctionalStorageClient.lambda$init$0");
                        InsnList add = new InsnList();
                        appendRegistryEntry(add, 0, CLIENT_REGISTRIES, "SPECIAL_MODEL_RENDERER_TYPE",
                            "functionalstorage", "drawer",
                            "com/buuz135/functionalstorage/client/item/DrawerSpecialRenderer$Unbaked", "MAP_CODEC",
                            "L" + MAP_CODEC + ";");
                        appendRegistryEntry(add, 0, CLIENT_REGISTRIES, "SPECIAL_MODEL_RENDERER_TYPE",
                            "functionalstorage", "framed",
                            "com/buuz135/functionalstorage/client/item/FramedSpecialRenderer$Unbaked", "MAP_CODEC",
                            "L" + MAP_CODEC + ";");
                        appendRegistryEntry(add, 0, CLIENT_REGISTRIES, "ITEM_TINT_SOURCE_TYPE",
                            "functionalstorage", "tool",
                            "com/buuz135/functionalstorage/client/ToolTintSource", "MAP_CODEC",
                            "L" + MAP_CODEC + ";");
                        mn.instructions.insert(add);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Titanium-Suite-26.4.jar".equals(fname)
                        && "com/buuz135/industrial/proxy/client/ClientProxy.class".equals(name)) {
                    if (!containsUtf8(bytes, "infinity_tier")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "registerClientRegistries", "(L" + REGISTER_EVENT + ";)V");
                        if (mn == null) throw new IllegalStateException("Missing ClientProxy.registerClientRegistries");
                        InsnList add = new InsnList();
                        appendRegistryEntry(add, 0, CLIENT_REGISTRIES, "ITEM_TINT_SOURCE_TYPE",
                            "industrialforegoing", "infinity_tier",
                            "com/buuz135/industrial/proxy/client/ClientProxy$InfinityTierTint", "CODEC",
                            "L" + MAP_CODEC + ";");
                        appendRegistryEntry(add, 0, CLIENT_REGISTRIES, "ITEM_TINT_SOURCE_TYPE",
                            "industrialforegoing", "imprisoned_mob",
                            "com/buuz135/industrial/proxy/client/ClientProxy$ImprisonedMobTint", "CODEC",
                            "L" + MAP_CODEC + ";");
                        appendRegistryEntry(add, 0, CLIENT_REGISTRIES, "ITEM_MODEL_TYPE",
                            "industrialforegoing", "hydroponic_processor",
                            "com/buuz135/industrial/proxy/client/render/item/HydroponicSimProcessorISTER$Unbaked", "CODEC",
                            "L" + MAP_CODEC + ";");
                        mn.instructions.insert(add);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("AE2-Suite-26.4.jar".equals(fname)
                        && "com/glodblock/github/extendedae/client/ClientRegistryHandler.class".equals(name)) {
                    if (!containsUtf8(bytes, "assembler_matrix_glass")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "registerTESR", "(L" + REGISTER_EVENT + ";)V");
                        if (mn == null) throw new IllegalStateException("Missing ClientRegistryHandler.registerTESR");
                        InsnList add = new InsnList();
                        // registerTESR is an instance method: local 0 = this, local 1 = RegisterEvent
                        appendRegistryEntry(add, 1, NF_CLIENT_KEYS, "BLOCK_STATE_MODEL_TYPE",
                            "extendedae", "assembler_matrix_glass",
                            "com/glodblock/github/extendedae/client/model/AssemblerGlassModel", "MAP_CODEC",
                            "L" + MAP_CODEC + ";");
                        appendRegistryEntry(add, 1, NF_CLIENT_KEYS, "BLOCK_STATE_MODEL_TYPE",
                            "extendedae", "ex_drive",
                            "com/glodblock/github/extendedae/client/model/ExDriveModel", "CODEC",
                            "L" + MAP_CODEC + ";");
                        mn.instructions.insert(add);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("McJty-Suite-26.4.jar".equals(fname)
                        && "mcjty/xnet/client/XNetClient.class".equals(name)) {
                    if (!containsUtf8(bytes, "BLOCK_STATE_MODEL_DISPATCHER_TYPE")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "registerScreens", "(L" + REGISTER_EVENT + ";)V");
                        if (mn == null) throw new IllegalStateException("Missing XNetClient.registerScreens");
                        InsnList add = new InsnList();
                        appendRegistryEntry(add, 0, NF_CLIENT_KEYS, "BLOCK_STATE_MODEL_DISPATCHER_TYPE",
                            "xnet", "cable",
                            "mcjty/xnet/modules/cables/client/CableModelLoader", "CODEC",
                            "L" + MAP_CODEC + ";");
                        mn.instructions.insert(add);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("McJty-Suite-26.4.jar".equals(fname)
                        && "mcjty/rftoolsbuilder/client/RFToolsBuilderClient.class".equals(name)) {
                    if (!containsUtf8(bytes, "BLOCK_STATE_MODEL_DISPATCHER_TYPE")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "registerMenuScreens", "(L" + REGISTER_EVENT + ";)V");
                        if (mn == null) throw new IllegalStateException("Missing RFToolsBuilderClient.registerMenuScreens");
                        InsnList add = new InsnList();
                        appendRegistryEntry(add, 0, NF_CLIENT_KEYS, "BLOCK_STATE_MODEL_DISPATCHER_TYPE",
                            "rftoolsbuilder", "shield",
                            "mcjty/rftoolsbuilder/modules/shield/client/ShieldModelLoader", "CODEC",
                            "L" + MAP_CODEC + ";");
                        mn.instructions.insert(add);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Fuzs-Suite-26.4.jar".equals(fname)
                        && "fuzs/mutantmonsters/neoforge/client/MutantMonstersNeoForgeClient.class".equals(name)) {
                    if (!containsUtf8(bytes, "SPECIAL_MODEL_RENDERER_TYPE")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        if (cn.interfaces == null) cn.interfaces = new ArrayList<>();
                        if (!cn.interfaces.contains("java/util/function/Consumer")) {
                            cn.interfaces.add("java/util/function/Consumer");
                        }
                        MethodNode init = findMethod(cn, "<init>", "()V");
                        if (init == null) throw new IllegalStateException("Missing MutantMonstersNeoForgeClient.<init>");
                        for (AbstractInsnNode insn : init.instructions.toArray()) {
                            if (insn.getOpcode() == Opcodes.RETURN) {
                                InsnList sub = new InsnList();
                                sub.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                                    "net/neoforged/fml/ModLoadingContext", "get",
                                    "()Lnet/neoforged/fml/ModLoadingContext;", false));
                                sub.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                    "net/neoforged/fml/ModLoadingContext", "getActiveContainer",
                                    "()Lnet/neoforged/fml/ModContainer;", false));
                                sub.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                    "net/neoforged/fml/ModContainer", "getEventBus",
                                    "()Lnet/neoforged/bus/api/IEventBus;", false));
                                sub.add(new LdcInsnNode(Type.getObjectType(REGISTER_EVENT)));
                                sub.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                sub.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                                    "net/neoforged/bus/api/IEventBus", "addListener",
                                    "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
                                init.instructions.insertBefore(insn, sub);
                                break;
                            }
                        }
                        MethodNode accept = new MethodNode(Opcodes.ACC_PUBLIC, "accept", "(Ljava/lang/Object;)V", null, null);
                        accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        accept.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, REGISTER_EVENT));
                        accept.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                        appendRegistryEntry(accept.instructions, 2, CLIENT_REGISTRIES, "SPECIAL_MODEL_RENDERER_TYPE",
                            "mutantmonsters", "endersoul_hand",
                            "fuzs/mutantmonsters/common/client/renderer/special/EndersoulHandSpecialRenderer$Unbaked",
                            "MAP_CODEC", "L" + MAP_CODEC + ";");
                        accept.instructions.add(new InsnNode(Opcodes.RETURN));
                        cn.methods.add(accept);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Immersive-Suite-26.4.jar".equals(fname)
                        && "immersive_aircraft/neoforge/cobalt/registration/RegistrationImpl.class".equals(name)) {
                    if (!containsUtf8(bytes, "immersive_machinery/Renderer")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "lambda$onRegisterClient$0",
                            "(Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;)V");
                        if (mn == null) throw new IllegalStateException("Missing RegistrationImpl.lambda$onRegisterClient$0");
                        InsnList add = new InsnList();
                        LabelNode skip = new LabelNode();
                        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        add.add(new FieldInsnNode(Opcodes.GETFIELD,
                            "immersive_aircraft/neoforge/cobalt/registration/RegistrationImpl",
                            "entityRenderers", "Ljava/util/List;"));
                        add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                        add.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "immersive_aircraft/Renderer", "bootstrap", "()V", false));
                        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "immersive_machinery/Renderer", "bootstrap", "()V", false));
                        add.add(skip);
                        add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.insert(add);
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Immersive-Suite-26.4.jar".equals(fname)
                        && ("immersive_aircraft/neoforge/ClientNeoForge.class".equals(name)
                            || "immersive_machinery/neoforge/ClientNeoForge.class".equals(name))) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(bytes).accept(cn, 0);
                    MethodNode mn = findMethod(cn, "lambda$setup$0", "()V");
                    if (mn != null) {
                        boolean localMod = false;
                        for (AbstractInsnNode insn : mn.instructions.toArray()) {
                            if (insn instanceof MethodInsnNode mi
                                    && ("immersive_aircraft/Renderer".equals(mi.owner)
                                        || "immersive_machinery/Renderer".equals(mi.owner))
                                    && "bootstrap".equals(mi.name) && "()V".equals(mi.desc)) {
                                mn.instructions.remove(mi);
                                localMod = true;
                            }
                        }
                        if (localMod) {
                            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                            cn.accept(cw);
                            bytes = cw.toByteArray();
                            changed = true;
                        }
                    }
                } else if ("FTB-Core-Suite-26.4.jar".equals(fname)
                        && "dev/ftb/mods/ftblibrary/client/icon/AtlasSpriteIconRenderer.class".equals(name)) {
                    if (!containsUtf8(bytes, "icons/")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "getSprite",
                            "(Ldev/ftb/mods/ftblibrary/icon/AtlasSpriteIcon;)Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;");
                        if (mn == null) throw new IllegalStateException("Missing AtlasSpriteIconRenderer.getSprite");
                        mn.instructions.clear();
                        mn.tryCatchBlocks.clear();
                        mn.localVariables = null;
                        LabelNode checkIcons = new LabelNode();
                        LabelNode useBlocks = new LabelNode();
                        LabelNode lookup = new LabelNode();
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "dev/ftb/mods/ftblibrary/icon/AtlasSpriteIcon", "getSpriteId",
                            "()L" + IDENTIFIER + ";", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        mn.instructions.add(new LdcInsnNode("item/"));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkIcons));
                        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                            "net/minecraft/data/AtlasIds", "ITEMS", "L" + IDENTIFIER + ";"));
                        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lookup));
                        mn.instructions.add(checkIcons);
                        mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        mn.instructions.add(new LdcInsnNode("icons/"));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, useBlocks));
                        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                            "net/minecraft/data/AtlasIds", "GUI", "L" + IDENTIFIER + ";"));
                        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lookup));
                        mn.instructions.add(useBlocks);
                        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                            "net/minecraft/data/AtlasIds", "BLOCKS", "L" + IDENTIFIER + ";"));
                        mn.instructions.add(lookup);
                        mn.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{IDENTIFIER}));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "net/minecraft/client/Minecraft", "getInstance",
                            "()Lnet/minecraft/client/Minecraft;", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "net/minecraft/client/Minecraft", "getAtlasManager",
                            "()Lnet/minecraft/client/resources/model/sprite/AtlasManager;", false));
                        mn.instructions.add(new InsnNode(Opcodes.SWAP));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "net/minecraft/client/resources/model/sprite/AtlasManager", "getAtlasOrThrow",
                            "(L" + IDENTIFIER + ";)Lnet/minecraft/client/renderer/texture/TextureAtlas;", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "dev/ftb/mods/ftblibrary/icon/AtlasSpriteIcon", "getSpriteId",
                            "()L" + IDENTIFIER + ";", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "net/minecraft/client/renderer/texture/TextureAtlas", "getSprite",
                            "(L" + IDENTIFIER + ";)Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", false));
                        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Cucumber-Suite-26.4.jar".equals(fname)
                        && "com/blakebr0/cucumber/item/BaseReusableItem.class".equals(name)) {
                    if (!containsUtf8(bytes, "stacksTo")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "lambda$new$0",
                            "(ILnet/minecraft/world/item/Item$Properties;)Lnet/minecraft/world/item/Item$Properties;");
                        if (mn == null) throw new IllegalStateException("Missing BaseReusableItem.lambda$new$0");
                        String props = "net/minecraft/world/item/Item$Properties";
                        mn.instructions.clear();
                        mn.tryCatchBlocks.clear();
                        mn.localVariables = null;
                        LabelNode unbreakable = new LabelNode();
                        LabelNode noRepair = new LabelNode();
                        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, unbreakable));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.add(new InsnNode(Opcodes.ISUB));
                        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "java/lang/Math", "max", "(II)I", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            props, "durability", "(I)L" + props + ";", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, noRepair));
                        mn.instructions.add(unbreakable);
                        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            props, "stacksTo", "(I)L" + props + ";", false));
                        mn.instructions.add(noRepair);
                        mn.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{props}));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            props, "setNoCombineRepair", "()L" + props + ";", false));
                        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Cucumber-Suite-26.4.jar".equals(fname)
                        && "com/blakebr0/ironjetpacks/registry/Jetpack.class".equals(name)) {
                    if (!containsUtf8(bytes, "getCompat")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode fromJson = findMethod(cn, "fromJson",
                            "(Lcom/google/gson/JsonObject;)Lcom/blakebr0/ironjetpacks/registry/Jetpack;");
                        if (fromJson == null) throw new IllegalStateException("Missing Jetpack.fromJson");
                        boolean rewrote = false;
                        for (AbstractInsnNode insn : fromJson.instructions.toArray()) {
                            if (insn instanceof MethodInsnNode mi
                                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                                    && "com/google/gson/JsonObject".equals(mi.owner)
                                    && "get".equals(mi.name)
                                    && "(Ljava/lang/String;)Lcom/google/gson/JsonElement;".equals(mi.desc)) {
                                fromJson.instructions.set(mi, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC,
                                    "com/blakebr0/ironjetpacks/registry/Jetpack",
                                    "getCompat",
                                    "(Lcom/google/gson/JsonObject;Ljava/lang/String;)Lcom/google/gson/JsonElement;",
                                    false));
                                rewrote = true;
                            }
                        }
                        if (!rewrote) throw new IllegalStateException("No JsonObject.get calls found in Jetpack.fromJson");

                        MethodNode helper = new MethodNode(
                            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                            "getCompat",
                            "(Lcom/google/gson/JsonObject;Ljava/lang/String;)Lcom/google/gson/JsonElement;",
                            null,
                            null
                        );
                        InsnList hl = helper.instructions;
                        LabelNode popPrimary = new LabelNode();
                        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "com/google/gson/JsonObject", "get",
                            "(Ljava/lang/String;)Lcom/google/gson/JsonElement;", false));
                        hl.add(new InsnNode(Opcodes.DUP));
                        hl.add(new JumpInsnNode(Opcodes.IFNULL, popPrimary));
                        hl.add(new InsnNode(Opcodes.ARETURN));
                        hl.add(popPrimary);
                        hl.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1,
                            new Object[]{"com/google/gson/JsonElement"}));
                        hl.add(new InsnNode(Opcodes.POP));

                        String[][] aliases = {
                            {"armor_points", "armorPoints"},
                            {"crafting_material", "craftingMaterial"},
                            {"knockback_resistance", "knockbackResistance"},
                            {"vertical_speed", "speedVertical"},
                            {"vertical_acceleration", "accelVertical"},
                            {"horizontal_speed", "speedSideways"},
                            {"hover_ascend_speed", "speedHoverAscend"},
                            {"hover_descend_speed", "speedHoverDescend"},
                            {"hover_speed", "speedHover"},
                            {"sprint_horizontal_speed_multiplier", "sprintSpeedMulti"},
                            {"sprint_vertical_speed_multiplier", "sprintSpeedMultiVertical"},
                            {"sprint_fuel_usage_multiplier", "sprintFuelMulti"},
                        };
                        for (String[] pair : aliases) {
                            LabelNode next = new LabelNode();
                            hl.add(new LdcInsnNode(pair[0]));
                            hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                            hl.add(new JumpInsnNode(Opcodes.IFEQ, next));
                            hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            hl.add(new LdcInsnNode(pair[1]));
                            hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                "com/google/gson/JsonObject", "get",
                                "(Ljava/lang/String;)Lcom/google/gson/JsonElement;", false));
                            hl.add(new InsnNode(Opcodes.ARETURN));
                            hl.add(next);
                            hl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        }
                        hl.add(new InsnNode(Opcodes.ACONST_NULL));
                        hl.add(new InsnNode(Opcodes.ARETURN));
                        cn.methods.add(helper);

                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("Puffish-Suite-26.4.jar".equals(fname)
                        && "net/puffish/skillsmod/api/json/BuiltinJson.class".equals(name)) {
                    if (!containsUtf8(bytes, "generic.")) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        MethodNode mn = findMethod(cn, "lambda$parseAttribute$0",
                            "(L" + IDENTIFIER + ";)Lnet/minecraft/world/entity/ai/attributes/Attribute;");
                        if (mn == null) throw new IllegalStateException("Missing BuiltinJson.lambda$parseAttribute$0");
                        String builtInRegs = "net/minecraft/core/registries/BuiltInRegistries";
                        String regDesc = "L" + REGISTRY + ";";
                        String attrClass = "net/minecraft/world/entity/ai/attributes/Attribute";
                        mn.instructions.clear();
                        mn.tryCatchBlocks.clear();
                        mn.localVariables = null;

                        LabelNode checkMc = new LabelNode();
                        LabelNode checkPlayer = new LabelNode();
                        LabelNode checkZombie = new LabelNode();
                        LabelNode lookup = new LabelNode();

                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
                        mn.instructions.add(new LdcInsnNode("puffish_skills"));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkMc));
                        mn.instructions.add(new LdcInsnNode("puffish_attributes"));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            IDENTIFIER, "fromNamespaceAndPath",
                            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lookup));

                        mn.instructions.add(checkMc);
                        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
                        mn.instructions.add(new LdcInsnNode("minecraft"));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lookup));
                        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                            builtInRegs, "ATTRIBUTE", regDesc));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            REGISTRY, "getOptional",
                            "(L" + IDENTIFIER + ";)Ljava/util/Optional;", true));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/util/Optional", "isEmpty", "()Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lookup));

                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new LdcInsnNode("generic."));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkPlayer));
                        mn.instructions.add(new LdcInsnNode("minecraft"));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            IDENTIFIER, "fromNamespaceAndPath",
                            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lookup));

                        mn.instructions.add(checkPlayer);
                        mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1,
                            new Object[]{"java/lang/String"}, 0, null));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new LdcInsnNode("player."));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkZombie));
                        mn.instructions.add(new LdcInsnNode("minecraft"));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 7));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            IDENTIFIER, "fromNamespaceAndPath",
                            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lookup));

                        mn.instructions.add(checkZombie);
                        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new LdcInsnNode("zombie."));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lookup));
                        mn.instructions.add(new LdcInsnNode("minecraft"));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 7));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                            IDENTIFIER, "fromNamespaceAndPath",
                            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
                        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));

                        mn.instructions.add(lookup);
                        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1,
                            new Object[]{IDENTIFIER}, 0, new Object[]{}));
                        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                            builtInRegs, "ATTRIBUTE", regDesc));
                        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            REGISTRY, "getOptional",
                            "(L" + IDENTIFIER + ";)Ljava/util/Optional;", true));
                        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "java/util/Optional", "orElseThrow", "()Ljava/lang/Object;", false));
                        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, attrClass));
                        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                } else if ("QoL-Bundle-26.4.jar".equals(fname)
                        && "mrbysco/constructionstick/basics/StickUtil.class".equals(name)) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(bytes).accept(cn, 0);
                    MethodNode mn = findMethod(cn, "getAllUpgrades", "()Ljava/util/List;");
                    if (mn == null) throw new IllegalStateException("Missing StickUtil.getAllUpgrades");
                    if ((mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
                        mn.access |= Opcodes.ACC_SYNCHRONIZED;
                        ClassWriter cw = new ClassWriter(0);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        changed = true;
                    }
                }

                ZipEntry outEntry = new ZipEntry(name);
                zos.putNextEntry(outEntry);
                zos.write(bytes);
                zos.closeEntry();
            }
        }
        if (changed) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM-patched " + fname);
        } else {
            Files.deleteIfExists(tmp);
        }
    }
}
"""

IF_FLUID_STILLS = {
    "latex": "industrialforegoing:block/fluids/latex_still",
    "meat": "industrialforegoing:block/fluids/meat_still",
    "sewage": "industrialforegoing:block/fluids/sewage_still",
    "essence": "industrialforegoing:block/fluids/essence_still",
    "sludge": "industrialforegoing:block/fluids/sludge_still",
    "pink_slime": "industrialforegoing:block/fluids/pink_slime_still",
    "biofuel": "industrialforegoing:block/fluids/biofuel_still",
    "ether_gas": "industrialforegoing:block/fluids/ether_gas_still",
    "raw_ore_meat": "industrialforegoing:block/fluids/raw_ore_meat_still",
    "fermented_ore_meat": "industrialforegoing:block/fluids/raw_ore_meat_still",
}

PARTICLE_PATCHES = {
    "Titanium-Suite-26.4.jar": {
        "assets/functionalstorage/models/block/lock.json": ("lock_icon", "functionalstorage:block/lock"),
    },
    "McJty-Suite-26.4.jar": {
        "assets/rftoolsutility/models/block/screen.json": ("particle", "#front"),
        "assets/rftoolsutility/models/block/creative_screen.json": ("particle", "#front"),
        "assets/rftoolsutility/models/block/environmental_controller.json": ("particle", "#side"),
    },
    "Macaws-Suite-26.4.jar": {
        "assets/mcwwindows/models/block/gothic/iron_bars.json": ("particle", "#3"),
    },
    "Mystical-Suite-26.4.jar": {
        "assets/mysticalagriculture/models/item/supremium_staff.json": ("particle", "#0"),
    },
    "Sophisticated-Suite-26.4.jar": {
        "assets/sophisticatedbackpacks/models/item/sleeping_bag_preview.json": ("particle", "#bag"),
    },
}

STRIP_REFMAP_MIXINS = {
    "AE2-Suite-26.4.jar": {"aeinfinitybooster.mixins.json"},
    "Cucumber-Suite-26.4.jar": {"cucumber.mixins.json"},
    "QoL-Bundle-26.4.jar": {"clumps.mixins.json", "getittogetherdrops.mixins.json"},
    "Xaero-Suite-26.4.jar": {"xaeroworldmap.mixins.json"},
}

IF_BAD_LANG = {
    "assets/industrialforegoing/lang/en_US.lang",
    "assets/industrialforegoing/lang/ko_KR.lang",
    "assets/industrialforegoing/lang/pt_BR.lang",
    "assets/industrialforegoing/lang/ru_RU.lang",
    "assets/industrialforegoing/lang/zh_CN.lang",
}


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir.", file=sys.stderr)
        return 2
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="b2suites_") as tmp:
        src = Path(tmp) / "Batch2SuitesPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = ["java", "-cp", run_cp, "Batch2SuitesPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def fix_mekanism_evap_controller(obj: dict) -> tuple[dict, bool]:
    changed = False
    variants = obj.get("variants", {})
    for k, v in list(variants.items()):
        if isinstance(v, dict) and v.get("athena:loader") == "athena:composite":
            models = v.get("models", [])
            if any(isinstance(m, dict) and m.get("athena:loader") == "mekanism:single_face_ctm" for m in models):
                base = next((m for m in models if isinstance(m, dict) and m.get("athena:loader") == "athena:ctm"), None)
                if base is not None:
                    new_v = dict(base)
                    new_v["light_emission"] = 15
                    variants[k] = new_v
                    changed = True
    return obj, changed


def check_jar_resources(jp: Path) -> list[str]:
    problems: list[str] = []
    jname = jp.name
    with zipfile.ZipFile(jp, "r") as z:
        names = set(z.namelist())
        for info in z.infolist():
            fn = info.filename
            if fn.startswith("META-INF/") and fn.endswith((".SF", ".RSA", ".DSA")):
                problems.append(f"SIG_PRESENT: {jname} :: {fn}")
            if fn.endswith(".class") and info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                problems.append(f"CLASS_BAD_COMPRESS: {jname} :: {fn}")
                break

        if jname == "Mekanism-Suite-26.4.jar":
            for n in names:
                if n.startswith("athena-compat/assets/mekanismadditions/athena/") and n.endswith(("_slab.json", "_stairs.json")):
                    problems.append(f"MEK_BAD_ATHENA_SLAB_STAIRS: {n}")
                    break
                if n.startswith("athena-compat/assets/mekanismadditions/athena/") and n.endswith(".json"):
                    obj = json.loads(z.read(n).decode("utf-8"))
                    if obj.get("athena:loader") == "mekanism:block_slab_stairs_ctm":
                        problems.append(f"MEK_UNREG_LOADER: {n}")
                        break
            evap = "athena-compat/assets/mekanism/athena/thermal_evaporation_controller.json"
            if evap in names and b"mekanism:single_face_ctm" in z.read(evap):
                problems.append(f"MEK_UNREG_LOADER: {evap}")

        elif jname == "Titanium-Suite-26.4.jar":
            for fl in IF_FLUID_STILLS:
                bs = f"assets/industrialforegoing/blockstates/{fl}.json"
                bm = f"assets/industrialforegoing/models/block/{fl}.json"
                if bs not in names:
                    problems.append(f"MISSING_IF_FLUID_BS: {bs}")
                if bm not in names:
                    problems.append(f"MISSING_IF_FLUID_MODEL: {bm}")
            for bad in IF_BAD_LANG:
                if bad in names:
                    problems.append(f"IF_LEGACY_LANG: {bad}")
            if "assets/industrialforegoing/lang/uk_ua" in names:
                problems.append("IF_UK_UA_NO_EXT: assets/industrialforegoing/lang/uk_ua")

        elif jname == "McJty-Suite-26.4.jar":
            tank = "assets/rftoolsutility/models/block/tank.json"
            if tank in names and b"rftoolsutility:tankloader" in z.read(tank):
                problems.append(f"MCJTY_TANKLOADER: {tank}")

        elif jname == "QoL-Bundle-26.4.jar":
            il = "assets/torchmaster/blockstates/invisible_light.json"
            if il in names:
                obj = json.loads(z.read(il).decode("utf-8"))
                if "variants" not in obj and "multipart" not in obj:
                    problems.append(f"TORCHMASTER_EMPTY_BS: {il}")

        elif jname == "Yungs-Suite-26.4.jar":
            for cfg in ("betterfortresses.mixins.json", "betterwitchhuts.mixins.json"):
                if cfg in names:
                    try:
                        json.loads(z.read(cfg).decode("utf-8"))
                    except Exception as ex:
                        problems.append(f"YUNGS_INVALID_JSON: {cfg}: {ex}")

        elif jname == "FTB-Core-Suite-26.4.jar":
            for n in names:
                if n.startswith("assets/ftblibrary/textures/faces/") and n.endswith(".invisible"):
                    problems.append(f"FTB_LEGACY_INVISIBLE: {n}")
            if "assets/minecraft/atlases/blocks.json" in names:
                problems.append("FTB_UNSCOPED_BLOCKS_ATLAS: assets/minecraft/atlases/blocks.json")
            gui_atlas = "assets/minecraft/atlases/gui.json"
            if gui_atlas not in names:
                problems.append(f"FTB_MISSING_GUI_ATLAS: {gui_atlas}")
            else:
                obj = json.loads(z.read(gui_atlas).decode("utf-8"))
                srcs = obj.get("sources", [])
                if not any(
                    isinstance(s, dict)
                    and s.get("type") == "neoforge:namespaced_directory"
                    and s.get("namespace") == "ftblibrary"
                    for s in srcs
                ):
                    problems.append(f"FTB_UNSCOPED_GUI_ATLAS: {gui_atlas}")

        elif jname == "Macaws-Suite-26.4.jar":
            for n in names:
                if n.endswith(".json") and z.read(n).startswith(b"\xef\xbb\xbf"):
                    problems.append(f"MACAWS_UTF8_BOM: {n}")
                    break

        elif jname == "Mystical-Suite-26.4.jar":
            for n in names:
                if n.startswith("data/mysticalagradditions/tinkering/materials/stats/") and n.endswith(".json"):
                    obj = json.loads(z.read(n).decode("utf-8"))
                    stats = obj.get("stats", {})
                    if "tconstruct:extra" in stats:
                        problems.append(f"MYSTICAL_TCONSTRUCT_EXTRA: {n}")
                    head = stats.get("tconstruct:head", {})
                    if any(k in head for k in ("miningSpeed", "harvestTier", "attack")):
                        problems.append(f"MYSTICAL_LEGACY_HEAD_STATS: {n}")
                    handle = stats.get("tconstruct:handle", {})
                    if any(k in handle for k in ("miningSpeed", "attackSpeed", "attackDamage")):
                        problems.append(f"MYSTICAL_LEGACY_HANDLE_STATS: {n}")
            for mod_name in ("prosperous", "soul_siphoner"):
                mp = f"data/mysticalagradditions/tinkering/modifiers/{mod_name}.json"
                if mp not in names:
                    problems.append(f"MYSTICAL_MISSING_MODIFIER: {mp}")
                else:
                    try:
                        json.loads(z.read(mp).decode("utf-8"))
                    except Exception as ex:
                        problems.append(f"MYSTICAL_INVALID_MODIFIER: {mp}: {ex}")

        for cfg in STRIP_REFMAP_MIXINS.get(jname, set()):
            if cfg in names and "refmap" in json.loads(z.read(cfg).decode("utf-8")):
                problems.append(f"MISSING_REFMAP_KEY: {jname} :: {cfg}")

        for mpath, (tkey, _) in PARTICLE_PATCHES.get(jname, {}).items():
            if mpath in names:
                obj = json.loads(z.read(mpath).decode("utf-8"))
                tex = obj.get("textures", {})
                if "particle" not in tex:
                    problems.append(f"MISSING_PARTICLE_TEX: {jname} :: {mpath}")

    return problems


def apply_jar_resources(jp: Path) -> bool:
    jname = jp.name
    changed = False
    tmp = jp.with_suffix(".jar.b2res.tmp")

    with zipfile.ZipFile(jp, "r") as zin:
        existing_names = set(zin.namelist())
        with zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                fn = info.filename
                if fn.startswith("META-INF/") and fn.endswith((".SF", ".RSA", ".DSA")):
                    changed = True
                    continue

                data = zin.read(fn)

                if jname == "Mekanism-Suite-26.4.jar":
                    if fn.startswith("athena-compat/assets/mekanismadditions/athena/") and fn.endswith(("_slab.json", "_stairs.json")):
                        changed = True
                        continue
                    if fn.startswith("athena-compat/assets/mekanismadditions/athena/") and fn.endswith(".json"):
                        obj = json.loads(data.decode("utf-8"))
                        if obj.get("athena:loader") == "mekanism:block_slab_stairs_ctm":
                            obj["athena:loader"] = "athena:ctm"
                            data = json.dumps(obj, separators=(",", ":")).encode("utf-8")
                            changed = True
                    elif fn == "athena-compat/assets/mekanism/athena/thermal_evaporation_controller.json":
                        obj = json.loads(data.decode("utf-8"))
                        obj, mod = fix_mekanism_evap_controller(obj)
                        if mod:
                            data = json.dumps(obj, separators=(",", ":")).encode("utf-8")
                            changed = True

                elif jname == "Titanium-Suite-26.4.jar":
                    if fn in IF_BAD_LANG:
                        changed = True
                        continue
                    if fn == "assets/industrialforegoing/lang/uk_ua":
                        fn = "assets/industrialforegoing/lang/uk_ua.json"
                        changed = True

                elif jname == "McJty-Suite-26.4.jar":
                    if fn == "assets/rftoolsutility/models/block/tank.json":
                        obj = json.loads(data.decode("utf-8"))
                        if obj.get("loader") == "rftoolsutility:tankloader":
                            data = (json.dumps({"parent": "minecraft:block/block"}, indent=2) + "\n").encode("utf-8")
                            changed = True

                elif jname == "QoL-Bundle-26.4.jar":
                    if fn == "assets/torchmaster/blockstates/invisible_light.json":
                        obj = json.loads(data.decode("utf-8"))
                        if "variants" not in obj and "multipart" not in obj:
                            data = (json.dumps({"variants": {"": {"model": "minecraft:block/air"}}}, indent=2) + "\n").encode("utf-8")
                            changed = True

                elif jname == "Yungs-Suite-26.4.jar":
                    if fn in ("betterfortresses.mixins.json", "betterwitchhuts.mixins.json"):
                        raw = data.decode("utf-8")
                        cleaned = re.sub(r",(\s*[\]}])", r"\1", raw)
                        if cleaned != raw:
                            obj = json.loads(cleaned)
                            data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                            changed = True

                elif jname == "Macaws-Suite-26.4.jar":
                    if fn.endswith(".json") and data.startswith(b"\xef\xbb\xbf"):
                        data = data[3:]
                        changed = True

                elif jname == "Mystical-Suite-26.4.jar":
                    if fn.startswith("data/mysticalagradditions/tinkering/materials/stats/") and fn.endswith(".json"):
                        obj = json.loads(data.decode("utf-8"))
                        stats = obj.get("stats")
                        if isinstance(stats, dict):
                            mod = False
                            if "tconstruct:extra" in stats:
                                val = stats.pop("tconstruct:extra")
                                stats.setdefault("tconstruct:binding", val)
                                mod = True
                            handle = stats.get("tconstruct:handle")
                            if isinstance(handle, dict) and any(
                                k in handle for k in ("miningSpeed", "attackSpeed", "attackDamage")
                            ):
                                new_handle = {}
                                if "durability" in handle:
                                    new_handle["durability"] = round(float(handle["durability"]) - 1.0, 4)
                                if "miningSpeed" in handle:
                                    new_handle["mining_speed"] = round(float(handle["miningSpeed"]) - 1.0, 4)
                                if "attackSpeed" in handle:
                                    new_handle["melee_speed"] = round(float(handle["attackSpeed"]) - 1.0, 4)
                                if "attackDamage" in handle:
                                    new_handle["melee_damage"] = round(float(handle["attackDamage"]) - 1.0, 4)
                                stats["tconstruct:handle"] = new_handle
                                mod = True
                            head = stats.get("tconstruct:head")
                            if isinstance(head, dict) and any(
                                k in head for k in ("miningSpeed", "harvestTier", "attack")
                            ):
                                new_head = {}
                                if "durability" in head:
                                    new_head["durability"] = head["durability"]
                                if "miningSpeed" in head or "mining_speed" in head:
                                    new_head["mining_speed"] = head.get("miningSpeed", head.get("mining_speed"))
                                if "harvestTier" in head or "mining_tier" in head:
                                    new_head["mining_tier"] = head.get("harvestTier", head.get("mining_tier"))
                                if "attack" in head or "melee_attack" in head:
                                    new_head["melee_attack"] = head.get("attack", head.get("melee_attack"))
                                stats["tconstruct:head"] = new_head
                                mod = True
                            if mod:
                                data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                                changed = True

                elif jname == "FTB-Core-Suite-26.4.jar":
                    if fn == "assets/minecraft/atlases/blocks.json":
                        changed = True
                        continue
                    if fn.startswith("assets/ftblibrary/textures/faces/") and fn.endswith(".invisible"):
                        base = fn[: -len(".invisible")]
                        if f"{base}.png" in existing_names or f"{base}.json" in existing_names:
                            changed = True
                            continue
                        fn = f"{base}.json"
                        data = (
                            json.dumps(
                                {
                                    "default_enabled": False,
                                    "texture": "ftblibrary:textures/faces/normal.png",
                                },
                                indent=2,
                            )
                            + "\n"
                        ).encode("utf-8")
                        changed = True

                if fn in STRIP_REFMAP_MIXINS.get(jname, set()):
                    obj = json.loads(data.decode("utf-8"))
                    if "refmap" in obj:
                        del obj["refmap"]
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True

                if fn in PARTICLE_PATCHES.get(jname, {}):
                    obj = json.loads(data.decode("utf-8"))
                    tex = obj.setdefault("textures", {})
                    if "particle" not in tex:
                        _, pval = PARTICLE_PATCHES[jname][fn]
                        tex["particle"] = pval
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True

                target_comp = info.compress_type

                zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                zi.compress_type = target_comp
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

            if jname == "Mystical-Suite-26.4.jar":
                mystical_modifiers = {
                    "data/mysticalagradditions/tinkering/modifiers/prosperous.json": {
                        "level_display": "tconstruct:default",
                        "modules": [
                            {
                                "type": "tconstruct:constant_enchantment",
                                "level": 1,
                                "name": "minecraft:fortune",
                                "tool": {
                                    "type": "mantle:tag",
                                    "tag": "tconstruct:modifiable/harvest",
                                },
                            },
                            {
                                "type": "tconstruct:weapon_looting",
                                "level": 1,
                                "tool": {
                                    "type": "mantle:tag",
                                    "tag": "tconstruct:modifiable/melee",
                                },
                            },
                        ],
                    },
                    "data/mysticalagradditions/tinkering/modifiers/soul_siphoner.json": {
                        "level_display": "tconstruct:default",
                        "modules": [
                            {
                                "type": "tconstruct:severing",
                            },
                            {
                                "type": "tconstruct:weapon_looting",
                                "level": 1,
                                "tool": {
                                    "type": "mantle:tag",
                                    "tag": "tconstruct:modifiable/melee",
                                },
                            },
                        ],
                    },
                }
                for mp, payload in mystical_modifiers.items():
                    if mp not in existing_names:
                        zi = zipfile.ZipInfo(mp, date_time=(2026, 1, 1, 0, 0, 0))
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
                        changed = True

            if jname == "FTB-Core-Suite-26.4.jar":
                gui_atlas = "assets/minecraft/atlases/gui.json"
                if gui_atlas not in existing_names:
                    zi = zipfile.ZipInfo(gui_atlas, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    payload = {
                        "sources": [
                            {
                                "type": "neoforge:namespaced_directory",
                                "namespace": "ftblibrary",
                                "source": "icons",
                                "prefix": "icons/",
                            }
                        ]
                    }
                    zout.writestr(zi, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
                    changed = True

            if jname == "Titanium-Suite-26.4.jar":
                for fl, still_tex in IF_FLUID_STILLS.items():
                    bs = f"assets/industrialforegoing/blockstates/{fl}.json"
                    bm = f"assets/industrialforegoing/models/block/{fl}.json"
                    if bs not in existing_names:
                        zi = zipfile.ZipInfo(bs, date_time=(2026, 1, 1, 0, 0, 0))
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, json.dumps({"variants": {"": {"model": f"industrialforegoing:block/{fl}"}}}).encode("utf-8"))
                        changed = True
                    if bm not in existing_names:
                        zi = zipfile.ZipInfo(bm, date_time=(2026, 1, 1, 0, 0, 0))
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, json.dumps({"textures": {"particle": still_tex}}).encode("utf-8"))
                        changed = True

    if changed:
        os.replace(tmp, jp)
        print(f"Resource/ZIP patched {jname}")
    else:
        tmp.unlink(missing_ok=True)
    return changed


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in BATCH2_JARS:
                cand = p / name
                if cand.is_file() and cand not in seen:
                    jars.append(cand)
                    seen.add(cand)
        elif p.is_file() and p.suffix.lower() == ".jar":
            if p not in seen:
                jars.append(p)
                seen.add(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch 2 Merged Suites & Bundles 26.4 patcher and verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or Batch 2 jar(s) to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify Batch 2 jar(s) or mods dir.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_target_jars(args.apply)
        if not jars:
            print("No Batch 2 .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        for jp in jars:
            apply_jar_resources(jp)
        return 0

    jars = collect_target_jars(args.check)
    if not jars:
        print("No Batch 2 .jar files found.", file=sys.stderr)
        return 1
    problems: list[str] = []
    rc = run_asm_tool("check", jars, args.asm_dir)
    if rc != 0:
        problems.append("ASM check reported issues (see above)")
    for jp in jars:
        problems.extend(check_jar_resources(jp))
    if problems:
        for pr in problems:
            print(pr)
        print(f"Checked {len(jars)} Batch 2 jar(s): {len(problems)} problem(s).")
        return 1
    print(f"Checked {len(jars)} Batch 2 jar(s): 0 problem(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
