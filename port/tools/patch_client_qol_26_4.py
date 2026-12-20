#!/usr/bin/env python3
"""Batch 8 Client Rendering, Visuals, Audio, HUD, Tooltips & Remaining QoL patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta
covering all 49 Batch 8 jars:

Bytecode fixes (OW2 ASM):
  1. ftb-quests-neoforge-2604.0.10.jar:
     - FTBQuestsNeoforgeClient: subscribes RegisterEvent on the mod event bus to register
       ftbquests:loot_crate (LootCrateItem$LootCrateItemTintSource.MAP_CODEC) into
       ClientRegistries.ITEM_TINT_SOURCE_TYPE (fixes item model parse ERROR).
     - GuiGraphicsMixin + QuestPanel (and all callers): renames getGuiRenderState ->
       ftbquests$getGuiRenderState with explicit @Accessor("guiRenderState") to eliminate
       the Mixin method overwrite conflict with Iceberg-Suite's GuiGraphicsMixin.
  2. SubtleEffects-neoforge-26.4-1.15.3.jar:
     - Retargets the 4 dispenser mixins from removed MC <26.4 anonymous classes
       DispenseItemBehavior$3/4/9/13 to MC 26.4 named classes:
         * EmptyBucketDispenseItemBehaviorMixin  -> FillBucketDispenseBehavior
           (rewritten to @WrapOperation on DispenseBehavior.consumeWithRemainder using the
            remainder ItemStack directly, replacing removed @Local Item pickupItem)
         * FilledBucketDispenseItemBehaviorMixin -> EmptyBucketDispenseBehavior
           (updated @At target to DispenseBehavior.consumeWithRemainder -> DispenseResult)
         * GlassBottleDispenseItemBehaviorMixin  -> FillBottleDispenseBehavior
         * PotionDispenseItemBehaviorMixin       -> ConvertToMudDispenseBehavior
  3. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar:
     - ConfigTypeConverters$MapConverter.convertFromString(String): populates and returns
       the allocated HashMap via outputMap.putAll(config.valueMap()) instead of returning
       NightConfig's Collections$UnmodifiableMap, fixing the mapTest HashMap conversion ERROR.

Resource, JSON & packaging fixes:
  4. craftingtweaks-neoforge-26.4-26.4.0.1.jar:
     - Adds explicit "gridWidth" and "gridHeight" (5x5, 7x7, 9x9) to the 6 ExtendedCrafting
       grid JSONs (extendedcrafting_{advanced,elite,ultimate}{,_auto}.json), fixing all 6
       "extendedcrafting specified an invalid grid size 25/49/81 (3 x 3)" ERRORs.
  5. SubtleEffects-neoforge-26.4-1.15.3.jar:
     - Updates assets/minecraft/subtle_effects/fluid_definitions/{lava,water}.json
       "flowing" from removed minecraft:flowing_{lava,water} -> minecraft:{lava,water}.
  6. Dead refmap cleanup across 8 Batch 8 jars (10 mixin JSONs):
     - Strips stale "refmap" keys where the referenced *.refmap.json does not exist
       (verified 0 SRG/Intermediary tokens): carryon, Controlling (2), fancymenu,
       open-parties-and-claims (2), skinlayers3d, skinrestorer, sound-physics-remastered,
       ToastControl.
  7. Invalid ResourceLocation path fixes:
     - Ksyxis-1.4.6.jar: removes 5 legacy uppercase .lang files shadowed by existing .json files.
     - moreculling-neoforge-26.4-1.10.0-beta.1.jar: moves assets/moreculling/MoreCulling.png
       to jar root moreculling_banner.png and updates bannerFile in META-INF/neoforge.mods.toml.
  8. Signature hygiene: strips any META-INF/*.SF, *.RSA, *.DSA, *.EC signature files if present.

Usage:
  python port/tools/patch_client_qol_26_4.py --apply <mods_dir_or_jar>...
  python port/tools/patch_client_qol_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

BATCH8_JARS = (
    "almanac-neoforge-26.4-1.26.11.1.jar",
    "AmbientSounds_NEOFORGE_v6.3.12_mc26.4.jar",
    "Atlas-Lib-26.4-1.1.14.jar",
    "better-advanced-tooltips-2604.1.1-local.1797492811.jar",
    "carryon-neoforge-26.4-2.12.2.jar",
    "chat_heads-1.3.4-neoforge-26.4.jar",
    "Controlling-neoforge-26.4-26.4.3.jar",
    "craftingtweaks-neoforge-26.4-26.4.0.1.jar",
    "CrashAssistant-neoforge-26.4-1.11.15.jar",
    "defaultoptions-neoforge-26.4-26.4.0.1.jar",
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
    "durabilitytooltip-1.2.0-neoforge-mc26.4.jar",
    "dynamic-fps-3.11.12+minecraft-26.4.0-neoforge.jar",
    "entity_model_features-3.3.16-26.4-neoforge.jar",
    "entity_texture_features-7.2.9-26.4-neoforge.jar",
    "fancymenu_neoforge_3.11.3_MC_26.4.jar",
    "fast-ip-ping-v1.0.13-mc26.4.jar",
    "ftb-quests-neoforge-2604.0.10.jar",
    "ftb-xmod-compat-neoforge-26.4.0.jar",
    "gravestone-neoforge-1.0.42+26.4.jar",
    "inventoryessentials-neoforge-26.4-26.4.0.1.jar",
    "itemcollectors-1.1.12-neoforge-mc26.4.jar",
    "journeymap-neoforge-26.4-6.0.12.jar",
    "justenoughbreeding-neoforge-26.4-3.4.1.jar",
    "JustEnoughProfessions-neoforge-26.4-14.0.0.jar",
    "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar",
    "justzoom_neoforge_3.1.1_MC_26.4.jar",
    "Ksyxis-1.4.6.jar",
    "letmedespawn-neoforge-26.4-1.26.11.1.jar",
    "modelfix-neoforge-26.4-26.4-1.12.jar",
    "moreculling-neoforge-26.4-1.10.0-beta.1.jar",
    "MouseTweaks-neoforge-mc26.4-2.32.jar",
    "NoChatReports-NEOFORGE-MC26.4-v2.22.0.jar",
    "notenoughanimations-neoforge-1.12.8-mc26.4.jar",
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar",
    "Ping-Wheel-1.12.1-neoforge-26.4.jar",
    "primity-0.3.0-beta.2+26.4-neoforge.jar",
    "shulkerboxtooltip-neoforge-5.4.4+26.4.jar",
    "SimpleBackups-26.4.1-zstd.jar",
    "sit-neoforge-26.4-1.4.jar",
    "skinlayers3d-neoforge-1.12.0-mc26.4.jar",
    "skinrestorer-2.11.1+26.4-neoforge.jar",
    "sound-physics-remastered-neoforge-1.5.4+26.4.jar",
    "SubtleEffects-neoforge-26.4-1.15.3.jar",
    "ToastControl-26.4-10.0.0.jar",
    "voicechat-neoforge-2.6.28+26.4.jar",
    "waystones-neoforge-26.4-26.4.0.1.jar",
    "xptome-neoforge-26.4-2.5.2.jar",
)

BATCH8_SET = set(BATCH8_JARS)

DEAD_REFMAP_FILES = {
    "carryon-neoforge-26.4-2.12.2.jar": ("carryon.mixins.json",),
    "Controlling-neoforge-26.4-26.4.3.jar": ("controlling.mixins.json", "controlling.neoforge.mixins.json"),
    "fancymenu_neoforge_3.11.3_MC_26.4.jar": ("fancymenu.mixins.json",),
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar": (
        "openpartiesandclaims.mixins.json",
        "openpartiesandclaims.create.mixins.json",
    ),
    "skinlayers3d-neoforge-1.12.0-mc26.4.jar": ("skinlayers3d.mixins.json",),
    "skinrestorer-2.11.1+26.4-neoforge.jar": ("skinrestorer.mixins.json",),
    "sound-physics-remastered-neoforge-1.5.4+26.4.jar": ("sound_physics_remastered.mixins.json",),
    "ToastControl-26.4-10.0.0.jar": ("toastcontrol.mixins.json",),
}

EXTENDED_CRAFTING_GRIDS = {
    "craftingtweaks/grids/extendedcrafting_advanced.json": 5,
    "craftingtweaks/grids/extendedcrafting_advanced_auto.json": 5,
    "craftingtweaks/grids/extendedcrafting_elite.json": 7,
    "craftingtweaks/grids/extendedcrafting_elite_auto.json": 7,
    "craftingtweaks/grids/extendedcrafting_ultimate.json": 9,
    "craftingtweaks/grids/extendedcrafting_ultimate_auto.json": 9,
}

SUBTLE_FLUID_FIXES = {
    "assets/minecraft/subtle_effects/fluid_definitions/lava.json": ("minecraft:flowing_lava", "minecraft:lava"),
    "assets/minecraft/subtle_effects/fluid_definitions/water.json": ("minecraft:flowing_water", "minecraft:water"),
}

KSYXIS_LEGACY_LANGS = {
    "assets/ksyxis/lang/en_US.lang",
    "assets/ksyxis/lang/pl_PL.lang",
    "assets/ksyxis/lang/ru_RU.lang",
    "assets/ksyxis/lang/tr_TR.lang",
    "assets/ksyxis/lang/zh_CN.lang",
}

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Batch8ClientQoLPatcher {
    private static final String CLIENT_REGISTRIES = "net/minecraft/client/core/registries/ClientRegistries";
    private static final String REGISTER_EVENT = "net/neoforged/neoforge/registries/RegisterEvent";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";

    private static final String FTB_CLIENT = "dev/ftb/mods/ftbquests/client/neoforge/FTBQuestsNeoforgeClient";
    private static final String FTB_TINT = "dev/ftb/mods/ftbquests/item/LootCrateItem$LootCrateItemTintSource";
    private static final String FTB_GUI_MIXIN = "dev/ftb/mods/ftbquests/mixin/GuiGraphicsMixin";

    private static final String SE_EMPTY_BUCKET_MIXIN =
        "einstein/subtle_effects/mixin/common/block/dispenser/EmptyBucketDispenseItemBehaviorMixin.class";
    private static final String SE_FILLED_BUCKET_MIXIN =
        "einstein/subtle_effects/mixin/common/block/dispenser/FilledBucketDispenseItemBehaviorMixin.class";
    private static final String SE_GLASS_BOTTLE_MIXIN =
        "einstein/subtle_effects/mixin/common/block/dispenser/GlassBottleDispenseItemBehaviorMixin.class";
    private static final String SE_POTION_MIXIN =
        "einstein/subtle_effects/mixin/common/block/dispenser/PotionDispenseItemBehaviorMixin.class";

    private static final String DH_MAP_CONVERTER =
        "com/seibel/distanthorizons/core/config/file/ConfigTypeConverters$MapConverter.class";

    private static final String NEW_CONSUME_TARGET =
        "Lnet/minecraft/core/dispenser/DispenseBehavior;consumeWithRemainder(" +
        "Lnet/minecraft/core/dispenser/BlockSource;" +
        "Lnet/minecraft/world/item/ItemStack;" +
        "Lnet/minecraft/world/item/ItemStack;" +
        ")Lnet/minecraft/core/dispenser/DispenseBehavior$DispenseResult;";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Batch8ClientQoLPatcher <apply|check> <jar>...");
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

    private static void verifyClassBytes(String label, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(cw, true), 0);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if ("ftb-quests-neoforge-2604.0.10.jar".equals(fname)) {
                ZipEntry c = zf.getEntry(FTB_CLIENT + ".class");
                if (c == null) {
                    System.out.println("MISSING_CLASS: " + fname + " :: " + FTB_CLIENT);
                    issues++;
                } else {
                    byte[] b = zf.getInputStream(c).readAllBytes();
                    if (!containsUtf8(b, "ITEM_TINT_SOURCE_TYPE") || !containsUtf8(b, "loot_crate")) {
                        System.out.println("MISSING_PATCH: " + fname + " :: FTBQuestsNeoforgeClient loot_crate tint source");
                        issues++;
                    }
                }
                ZipEntry m = zf.getEntry(FTB_GUI_MIXIN + ".class");
                if (m == null) {
                    System.out.println("MISSING_CLASS: " + fname + " :: " + FTB_GUI_MIXIN);
                    issues++;
                } else {
                    byte[] b = zf.getInputStream(m).readAllBytes();
                    if (!containsUtf8(b, "ftbquests$getGuiRenderState")) {
                        System.out.println("MISSING_PATCH: " + fname + " :: GuiGraphicsMixin rename");
                        issues++;
                    }
                }
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry e = en.nextElement();
                    if (e.getName().endsWith(".class") && !e.getName().equals(FTB_GUI_MIXIN + ".class")) {
                        byte[] b = zf.getInputStream(e).readAllBytes();
                        if (containsUtf8(b, FTB_GUI_MIXIN)) {
                            ClassNode cn = new ClassNode();
                            new ClassReader(b).accept(cn, 0);
                            for (MethodNode mn : cn.methods) {
                                for (AbstractInsnNode insn : mn.instructions) {
                                    if (insn instanceof MethodInsnNode mi
                                            && FTB_GUI_MIXIN.equals(mi.owner)
                                            && "getGuiRenderState".equals(mi.name)) {
                                        System.out.println("UNPATCHED_CALLSITE: " + fname + " :: " + e.getName());
                                        issues++;
                                    }
                                }
                            }
                        }
                    }
                }
            } else if ("SubtleEffects-neoforge-26.4-1.15.3.jar".equals(fname)) {
                Map<String, String> expectedTargets = Map.of(
                    SE_EMPTY_BUCKET_MIXIN, "net.minecraft.core.dispenser.FillBucketDispenseBehavior",
                    SE_FILLED_BUCKET_MIXIN, "net.minecraft.core.dispenser.EmptyBucketDispenseBehavior",
                    SE_GLASS_BOTTLE_MIXIN, "net.minecraft.core.dispenser.FillBottleDispenseBehavior",
                    SE_POTION_MIXIN, "net.minecraft.core.dispenser.ConvertToMudDispenseBehavior"
                );
                for (Map.Entry<String, String> ent : expectedTargets.entrySet()) {
                    ZipEntry ze = zf.getEntry(ent.getKey());
                    if (ze == null) {
                        System.out.println("MISSING_CLASS: " + fname + " :: " + ent.getKey());
                        issues++;
                        continue;
                    }
                    byte[] b = zf.getInputStream(ze).readAllBytes();
                    if (!containsUtf8(b, ent.getValue()) || containsUtf8(b, "DispenseItemBehavior$")) {
                        System.out.println("MISSING_PATCH: " + fname + " :: " + ent.getKey());
                        issues++;
                    }
                    if (SE_EMPTY_BUCKET_MIXIN.equals(ent.getKey()) && !containsUtf8(b, "WrapOperation")) {
                        System.out.println("MISSING_PATCH: " + fname + " :: EmptyBucketDispenseItemBehaviorMixin @WrapOperation");
                        issues++;
                    }
                    if (SE_FILLED_BUCKET_MIXIN.equals(ent.getKey()) && !containsUtf8(b, "DispenseBehavior;consumeWithRemainder")) {
                        System.out.println("MISSING_PATCH: " + fname + " :: FilledBucketDispenseItemBehaviorMixin target");
                        issues++;
                    }
                }
            } else if ("DistantHorizons-3.4.1-26.4-fabric-neoforge.jar".equals(fname)) {
                ZipEntry ze = zf.getEntry(DH_MAP_CONVERTER);
                if (ze == null) {
                    System.out.println("MISSING_CLASS: " + fname + " :: " + DH_MAP_CONVERTER);
                    issues++;
                } else {
                    byte[] b = zf.getInputStream(ze).readAllBytes();
                    if (!containsUtf8(b, "putAll")) {
                        System.out.println("MISSING_PATCH: " + fname + " :: MapConverter.convertFromString HashMap putAll");
                        issues++;
                    }
                }
            }
        }
        return issues;
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!Set.of(
                "ftb-quests-neoforge-2604.0.10.jar",
                "SubtleEffects-neoforge-26.4-1.15.3.jar",
                "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
        ).contains(fname)) {
            return;
        }

        boolean changed = false;
        Path tmp = jarPath.resolveSibling(fname + ".b8asm.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] bytes = zf.getInputStream(e).readAllBytes();

                if ("ftb-quests-neoforge-2604.0.10.jar".equals(fname)) {
                    if ((FTB_CLIENT + ".class").equals(name)) {
                        byte[] patched = patchFtbClient(bytes);
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    } else if ((FTB_GUI_MIXIN + ".class").equals(name)) {
                        byte[] patched = patchFtbGuiMixin(bytes);
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    } else if (name.endsWith(".class") && containsUtf8(bytes, FTB_GUI_MIXIN)) {
                        byte[] patched = patchFtbGuiCallers(bytes);
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    }
                } else if ("SubtleEffects-neoforge-26.4-1.15.3.jar".equals(fname)) {
                    if (SE_EMPTY_BUCKET_MIXIN.equals(name)) {
                        byte[] patched = patchSeEmptyBucketMixin(bytes);
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    } else if (SE_FILLED_BUCKET_MIXIN.equals(name)) {
                        byte[] patched = patchSeFilledBucketMixin(bytes);
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    } else if (SE_GLASS_BOTTLE_MIXIN.equals(name)) {
                        byte[] patched = patchSeSimpleMixinTarget(bytes, "net.minecraft.core.dispenser.FillBottleDispenseBehavior");
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    } else if (SE_POTION_MIXIN.equals(name)) {
                        byte[] patched = patchSeSimpleMixinTarget(bytes, "net.minecraft.core.dispenser.ConvertToMudDispenseBehavior");
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
                    }
                } else if ("DistantHorizons-3.4.1-26.4-fabric-neoforge.jar".equals(fname)) {
                    if (DH_MAP_CONVERTER.equals(name)) {
                        byte[] patched = patchDhMapConverter(bytes);
                        if (patched != null) {
                            verifyClassBytes(name, patched);
                            bytes = patched;
                            changed = true;
                        }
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
            System.out.println("ASM patched " + fname);
        } else {
            Files.deleteIfExists(tmp);
        }
    }

    private static byte[] patchFtbClient(byte[] bytes) {
        if (containsUtf8(bytes, "ITEM_TINT_SOURCE_TYPE")) {
            return null;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        // 1. Add synthetic static listener registerItemTintSources(RegisterEvent)
        MethodNode listener = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgocraft$registerItemTintSources",
            "(L" + REGISTER_EVENT + ";)V",
            null,
            null
        );
        LabelNode popLabel = new LabelNode();
        LabelNode doneLabel = new LabelNode();
        listener.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        listener.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC, CLIENT_REGISTRIES, "ITEM_TINT_SOURCE_TYPE", "L" + RESOURCE_KEY + ";"
        ));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, REGISTER_EVENT, "getRegistry", "(L" + RESOURCE_KEY + ";)L" + REGISTRY + ";", false
        ));
        listener.instructions.add(new InsnNode(Opcodes.DUP));
        listener.instructions.add(new JumpInsnNode(Opcodes.IFNULL, popLabel));
        listener.instructions.add(new LdcInsnNode("ftbquests"));
        listener.instructions.add(new LdcInsnNode("loot_crate"));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath",
            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false
        ));
        listener.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC, FTB_TINT, "MAP_CODEC", "L" + MAP_CODEC + ";"
        ));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, REGISTRY, "register",
            "(L" + REGISTRY + ";L" + IDENTIFIER + ";Ljava/lang/Object;)Ljava/lang/Object;", true
        ));
        listener.instructions.add(new InsnNode(Opcodes.POP));
        listener.instructions.add(new JumpInsnNode(Opcodes.GOTO, doneLabel));
        listener.instructions.add(popLabel);
        listener.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{REGISTRY}));
        listener.instructions.add(new InsnNode(Opcodes.POP));
        listener.instructions.add(doneLabel);
        listener.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        listener.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(listener);

        // 2. Subscribe listener on modBus (slot 1) inside <init>(IEventBus)
        MethodNode init = findMethod(cn, "<init>", "(Lnet/neoforged/bus/api/IEventBus;)V");
        if (init == null) {
            throw new IllegalStateException("Missing FTBQuestsNeoforgeClient.<init>(IEventBus)");
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn : init.instructions) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                ret = insn;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in FTBQuestsNeoforgeClient.<init>");
        }
        InsnList reg = new InsnList();
        reg.add(new VarInsnNode(Opcodes.ALOAD, 1));
        reg.add(new LdcInsnNode(Type.getObjectType(REGISTER_EVENT)));
        Handle metafactory = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;" +
            "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            FTB_CLIENT,
            "oalgocraft$registerItemTintSources",
            "(L" + REGISTER_EVENT + ";)V",
            false
        );
        reg.add(new InvokeDynamicInsnNode(
            "accept",
            "()Ljava/util/function/Consumer;",
            metafactory,
            Type.getMethodType("(Ljava/lang/Object;)V"),
            impl,
            Type.getMethodType("(L" + REGISTER_EVENT + ";)V")
        ));
        reg.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "net/neoforged/bus/api/IEventBus",
            "addListener",
            "(Ljava/lang/Class;Ljava/util/function/Consumer;)V",
            true
        ));
        init.instructions.insertBefore(ret, reg);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchFtbGuiMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean mod = false;
        for (MethodNode mn : cn.methods) {
            if ("getGuiRenderState".equals(mn.name)) {
                mn.name = "ftbquests$getGuiRenderState";
                if (mn.visibleAnnotations != null) {
                    for (AnnotationNode an : mn.visibleAnnotations) {
                        if ("Lorg/spongepowered/asm/mixin/gen/Accessor;".equals(an.desc)) {
                            an.values = new ArrayList<>(List.of("value", "guiRenderState"));
                        }
                    }
                }
                mod = true;
            }
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchFtbGuiCallers(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean mod = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && FTB_GUI_MIXIN.equals(mi.owner)
                        && "getGuiRenderState".equals(mi.name)) {
                    mi.name = "ftbquests$getGuiRenderState";
                    mod = true;
                }
            }
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean updateMixinTargetAnnotation(ClassNode cn, String newTarget) {
        boolean mod = false;
        for (List<AnnotationNode> list : Arrays.asList(cn.invisibleAnnotations, cn.visibleAnnotations)) {
            if (list == null) continue;
            for (AnnotationNode an : list) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("targets".equals(an.values.get(i))) {
                            List<String> expected = List.of(newTarget);
                            if (!expected.equals(an.values.get(i + 1))) {
                                an.values.set(i + 1, new ArrayList<>(expected));
                                mod = true;
                            }
                        }
                    }
                }
            }
        }
        return mod;
    }

    private static boolean updateInjectAtTarget(MethodNode mn, String newAtTarget) {
        boolean mod = false;
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if (("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc)
                        || "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;".equals(an.desc))
                        && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("at".equals(an.values.get(i))) {
                            Object atObj = an.values.get(i + 1);
                            List<?> atList = (atObj instanceof List<?> l) ? l : List.of(atObj);
                            for (Object elem : atList) {
                                if (elem instanceof AnnotationNode atAn && atAn.values != null) {
                                    for (int j = 0; j < atAn.values.size(); j += 2) {
                                        if ("target".equals(atAn.values.get(j))
                                                && !newAtTarget.equals(atAn.values.get(j + 1))) {
                                            atAn.values.set(j + 1, newAtTarget);
                                            mod = true;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        return mod;
    }

    private static byte[] patchSeSimpleMixinTarget(byte[] bytes, String newTarget) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (!updateMixinTargetAnnotation(cn, newTarget)) {
            return null;
        }
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchSeFilledBucketMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean mod = updateMixinTargetAnnotation(cn, "net.minecraft.core.dispenser.EmptyBucketDispenseBehavior");
        MethodNode mn = findMethod(cn, "execute", null);
        if (mn != null && updateInjectAtTarget(mn, NEW_CONSUME_TARGET)) {
            mod = true;
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchSeEmptyBucketMixin(byte[] bytes) {
        if (containsUtf8(bytes, "net.minecraft.core.dispenser.FillBucketDispenseBehavior")
                && containsUtf8(bytes, "WrapOperation")) {
            return null;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        updateMixinTargetAnnotation(cn, "net.minecraft.core.dispenser.FillBucketDispenseBehavior");
        MethodNode mn = findMethod(cn, "execute", null);
        if (mn == null) {
            throw new IllegalStateException("Missing execute in EmptyBucketDispenseItemBehaviorMixin");
        }
        mn.name = "wrapConsumeWithRemainder";
        mn.desc = "(Lnet/minecraft/core/dispenser/BlockSource;" +
                  "Lnet/minecraft/world/item/ItemStack;" +
                  "Lnet/minecraft/world/item/ItemStack;" +
                  "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)" +
                  "Lnet/minecraft/core/dispenser/DispenseBehavior$DispenseResult;";
        mn.signature = null;
        mn.localVariables = null;
        mn.parameters = null;
        mn.tryCatchBlocks.clear();
        mn.invisibleParameterAnnotations = null;
        mn.visibleParameterAnnotations = null;

        AnnotationNode atNode = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        atNode.values = new ArrayList<>(List.of("value", "INVOKE", "target", NEW_CONSUME_TARGET));
        AnnotationNode wrapNode = new AnnotationNode("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;");
        wrapNode.values = new ArrayList<>(List.of(
            "method", new ArrayList<>(List.of("execute")),
            "at", new ArrayList<>(List.of(atNode))
        ));
        mn.visibleAnnotations = new ArrayList<>(List.of(wrapNode));

        mn.instructions.clear();
        LabelNode callOriginal = new LabelNode();
        // remainder is slot 3, source is slot 1, stack is slot 2, original Operation is slot 4
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false
        ));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, callOriginal));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/minecraft/core/dispenser/BlockSource", "pos", "()Lnet/minecraft/core/BlockPos;", false
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/minecraft/core/dispenser/BlockSource", "level", "()Lnet/minecraft/server/level/ServerLevel;", false
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new TypeInsnNode(
            Opcodes.NEW, "einstein/subtle_effects/networking/clientbound/ClientBoundDispenseBucketPayload"
        ));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            "einstein/subtle_effects/networking/clientbound/ClientBoundDispenseBucketPayload",
            "<init>",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/BlockPos;Z)V",
            false
        ));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "einstein/subtle_effects/networking/PayloadSender",
            "sendToClientsTracking",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V",
            false
        ));
        mn.instructions.add(callOriginal);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
            "call",
            "([Ljava/lang/Object;)Ljava/lang/Object;",
            true
        ));
        mn.instructions.add(new TypeInsnNode(
            Opcodes.CHECKCAST, "net/minecraft/core/dispenser/DispenseBehavior$DispenseResult"
        ));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchDhMapConverter(byte[] bytes) {
        if (containsUtf8(bytes, "putAll")) {
            return null;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        MethodNode mn = findMethod(cn, "convertFromString", "(Ljava/lang/String;)Ljava/util/Map;");
        if (mn == null) {
            throw new IllegalStateException("Missing MapConverter.convertFromString(String)");
        }
        boolean replaced = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && "valueMap".equals(mi.name)
                    && mi.getPrevious() instanceof VarInsnNode prevVar
                    && prevVar.getOpcode() == Opcodes.ALOAD
                    && prevVar.var == 3
                    && mi.getNext() != null
                    && mi.getNext().getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode ret = mi.getNext();
                mn.instructions.insertBefore(prevVar, new VarInsnNode(Opcodes.ALOAD, 2));
                InsnList after = new InsnList();
                after.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, "java/util/Map", "putAll", "(Ljava/util/Map;)V", true
                ));
                after.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.insert(mi, after);
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Failed to locate return config.valueMap() in MapConverter.convertFromString");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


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


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in BATCH8_JARS:
                cand = p / name
                if cand.is_file():
                    jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in BATCH8_SET:
            jars.append(p)
    return jars


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="b8qol_") as tmp:
        src = Path(tmp) / "Batch8ClientQoLPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = ["java", "-cp", run_cp, "Batch8ClientQoLPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept = []
    for i, sec in enumerate(sections):
        if i == 0:
            kept.append(sec.strip("\n"))
        else:
            lines = [
                ln for ln in sec.splitlines()
                if not re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            ]
            if any(ln.startswith("Name:") for ln in lines) and len(lines) > 1:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")


def patch_batch8_resources(jars: list[Path]) -> int:
    modified_count = 0
    for jp in jars:
        fname = jp.name
        tmp = jp.with_suffix(".jar.b8res.tmp")
        changed = False
        with zipfile.ZipFile(jp, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            names_set = set(zin.namelist())
            has_sigs = any(is_signature_entry(n) for n in names_set)
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    changed = True
                    continue
                data = zin.read(name)
                if has_sigs and name == "META-INF/MANIFEST.MF":
                    new_data = strip_manifest_digests(data)
                    if new_data != data:
                        data = new_data
                        changed = True

                # 1. craftingtweaks ExtendedCrafting gridWidth/gridHeight
                if fname == "craftingtweaks-neoforge-26.4-26.4.0.1.jar" and name in EXTENDED_CRAFTING_GRIDS:
                    dim = EXTENDED_CRAFTING_GRIDS[name]
                    obj = json.loads(data.decode("utf-8-sig"))
                    if obj.get("gridWidth") != dim or obj.get("gridHeight") != dim:
                        obj["gridWidth"] = dim
                        obj["gridHeight"] = dim
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True

                # 2. SubtleEffects fluid_definitions flowing_lava/flowing_water
                elif fname == "SubtleEffects-neoforge-26.4-1.15.3.jar" and name in SUBTLE_FLUID_FIXES:
                    old_val, new_val = SUBTLE_FLUID_FIXES[name]
                    obj = json.loads(data.decode("utf-8-sig"))
                    if obj.get("flowing") == old_val:
                        obj["flowing"] = new_val
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True

                # 3. Dead refmap cleanup
                elif fname in DEAD_REFMAP_FILES and name in DEAD_REFMAP_FILES[fname]:
                    obj = json.loads(data.decode("utf-8-sig"))
                    rf = obj.get("refmap")
                    if rf and rf not in names_set:
                        del obj["refmap"]
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True

                # 4. Ksyxis legacy .lang removal
                elif fname == "Ksyxis-1.4.6.jar" and name in KSYXIS_LEGACY_LANGS:
                    changed = True
                    continue

                # 5. MoreCulling invalid asset path move
                elif fname == "moreculling-neoforge-26.4-1.10.0-beta.1.jar":
                    if name == "assets/moreculling/MoreCulling.png":
                        zi = zipfile.ZipInfo("moreculling_banner.png", date_time=info.date_time)
                        zi.compress_type = info.compress_type
                        zi.external_attr = info.external_attr
                        zout.writestr(zi, data)
                        changed = True
                        continue
                    elif name == "META-INF/neoforge.mods.toml":
                        txt = data.decode("utf-8-sig")
                        new_txt = txt.replace('bannerFile="assets/moreculling/MoreCulling.png"', 'bannerFile="moreculling_banner.png"')
                        if new_txt != txt:
                            data = new_txt.encode("utf-8")
                            changed = True

                zi = zipfile.ZipInfo(name, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

        if changed:
            os.replace(tmp, jp)
            modified_count += 1
            print(f"Resource-patched {fname}")
        else:
            tmp.unlink(missing_ok=True)
    return modified_count


def check_batch8_resources(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}")
                issues += 1
            names = set(zf.namelist())
            for n in names:
                if is_signature_entry(n):
                    print(f"SIGNATURE_PRESENT: {fname} :: {n}")
                    issues += 1
            if fname == "craftingtweaks-neoforge-26.4-26.4.0.1.jar":
                for gpath, dim in EXTENDED_CRAFTING_GRIDS.items():
                    if gpath not in names:
                        print(f"MISSING_ENTRY: {fname} :: {gpath}")
                        issues += 1
                    else:
                        obj = json.loads(zf.read(gpath).decode("utf-8-sig"))
                        if obj.get("gridWidth") != dim or obj.get("gridHeight") != dim:
                            print(f"UNPATCHED_GRID: {fname} :: {gpath}")
                            issues += 1
            elif fname == "SubtleEffects-neoforge-26.4-1.15.3.jar":
                for fpath, (old_val, new_val) in SUBTLE_FLUID_FIXES.items():
                    if fpath not in names:
                        print(f"MISSING_ENTRY: {fname} :: {fpath}")
                        issues += 1
                    else:
                        obj = json.loads(zf.read(fpath).decode("utf-8-sig"))
                        if obj.get("flowing") != new_val:
                            print(f"UNPATCHED_FLUID: {fname} :: {fpath} (got {obj.get('flowing')})")
                            issues += 1
            elif fname in DEAD_REFMAP_FILES:
                for mcfg in DEAD_REFMAP_FILES[fname]:
                    obj = json.loads(zf.read(mcfg).decode("utf-8-sig"))
                    if obj.get("refmap") and obj.get("refmap") not in names:
                        print(f"DEAD_REFMAP: {fname} :: {mcfg} -> {obj.get('refmap')}")
                        issues += 1
            elif fname == "Ksyxis-1.4.6.jar":
                leftover = KSYXIS_LEGACY_LANGS & names
                if leftover:
                    print(f"LEGACY_LANG_PRESENT: {fname} :: {sorted(leftover)}")
                    issues += 1
            elif fname == "moreculling-neoforge-26.4-1.10.0-beta.1.jar":
                if "assets/moreculling/MoreCulling.png" in names:
                    print(f"INVALID_ASSET_PATH: {fname} :: assets/moreculling/MoreCulling.png")
                    issues += 1
                if "moreculling_banner.png" not in names:
                    print(f"MISSING_BANNER: {fname} :: moreculling_banner.png")
                    issues += 1
                toml = zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig")
                if 'bannerFile="moreculling_banner.png"' not in toml:
                    print(f"UNPATCHED_BANNER_TOML: {fname}")
                    issues += 1
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch 8 Client QoL, Visuals & Audio 26.4 patcher & verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Batch 8 jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify Batch 8 jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_target_jars(args.apply)
        if not jars:
            print("No Batch 8 .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        patch_batch8_resources(jars)
        print(f"Batch 8 --apply completed on {len(jars)} jar(s).")
        return 0

    jars = collect_target_jars(args.check)
    if not jars:
        print("No Batch 8 .jar files found.", file=sys.stderr)
        return 1
    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_res = check_batch8_resources(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_res
    print(f"Checked {len(jars)} Batch 8 jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
