#!/usr/bin/env python3
"""Swarm Slice D Assets, ItemStackTemplate, Tags, Atlases, Mipmaps & Mixins patcher.

Deterministic, idempotent, Python 3.12-compatible --apply / --check script for
MC 26.4 / NeoForge 26.4.0.32-beta covering the 15 Slice D jars:

Bytecode fixes (OW2 ASM 9.x, COMPUTE_MAXS, CheckClassAdapter-verified):
  1. mekanisticrouters-1.2.0.jar:
     - MekRouters (lambda for chemical_module_mk2): stacksTo(1) -> stacksTo(64),
       matching modular-routers' mk2 modules so chemical_module_mk2_x4 (count 4)
       passes MC 26.4 ItemStackTemplate validation (5 WARNs).
  2. AE2-Suite-26.4.jar:
     - aeinfinitybooster DimensionCard.<init> & InfinityCard.<init>:
       durability(0) -> stacksTo(1), fixing damage 0 >= max 0 (10 WARNs).
     - appeng.mixins.client.PonderWorldMixin: retarget @Mixin from
       com.simibubi.create.foundation.ponder.PonderWorld to
       net.createmod.ponder.api.client.level.PonderLevel (1 CNFE WARN).
  3. ars_nouveau-26.4-5.14.0.jar:
     - PotionFlask.getDamage(ItemStack): clamp returned damage to
       [0, Math.max(0, getMaxDamage(stack) - 1)] so empty flasks (charges == 0)
       do not return damage 8 >= max 8 (16 WARNs).
  4. delightful-neoforge-26.4-3.8.1.jar:
     - ClientProxy.start(IEventBus): register tinted water-based FluidModel$Unbaked
       for all 9 DelightfulFluids on RegisterFluidModelsEvent (9 ClientHooks WARNs).
  5. occultism-26.4-neoforge-1.272.1.jar:
     - SpiritFireRecipe, SingleInputRecipe, MinerRecipe recipeBookCategory():
       return RecipeBookCategories.CRAFTING_MISC instead of null (38 Modonomicon WARNs).
  6. journeymap-neoforge-26.4-6.0.12.jar:
     - FileHandler.getMessageModel: fallback locale "en_US" -> "en_us" (paired with
       renamed splash-en_us.json below).

Resource, JSON, PNG & JiJ packaging fixes:
  2b. AE2-Suite-26.4.jar:
      - assets/ae2/ae2guide/items-blocks-machines/wireless_terminals.md: drop
        duplicate item_ids entry ae2:wireless_crafting_terminal (owned by ae2wtlib's
        dedicated page; 1 GuideME UniqueIndex WARN).
  3b. ars_nouveau-26.4-5.14.0.jar:
      - data/ars_nouveau/tags/entity_type/jar_whitelist.json: replace removed
        minecraft:boat -> #minecraft:boat, minecraft:chest_boat -> all 11 MC 26.4
        chest boat/raft entity IDs, minecraft:potion -> splash_potion + lingering_potion
        (1 LMFT WARN).
      - assets/ars_nouveau/models/block/redstone_relay.json: add "all" texture.
      - assets/ars_nouveau/models/block/alteration_table.json: add "3" texture.
        (2 MaterialBaker + 1 TextureSlots$Resolver WARNs).
  4b. delightful-neoforge-26.4-3.8.1.jar:
      - Top-left canvas-pad cantaloupe_plant.png (12x10 -> 16x16 RGBA) and
        cooked_pike.png (40x40 -> 64x64 RGBA), scaling face UVs referencing those
        textures in cantaloupe_plant_stage{0..3}.json and cooked_pike.json so pixel
        art remains 1:1 unstretched and blocks.png keeps mipmap level 4 (3 WARNs).
  5. aether-26.4-1.5.10-neoforge.jar:
     - data/aether/tags/fluid/allowed_bucket_pickup.json: drop removed
       minecraft:flowing_water (1 LMFT WARN).
     - assets/aether/sounds.json: add empty entity.sentry.ambient entry so
       SoundEngine finds the registered silent event (1 SoundEngine WARN).
     - Add "particle": "#face" to 14 dungeon stone item models and
       "particle": "aether:block/dungeon/light_angelic_stone" to
       assets/aether/models/block/boss_doorway_light_angelic_stone.json
       (15 MaterialBaker WARNs).
  6. atmospheric-26.4-7.1.1.jar, environmental-26.4-5.1.0.jar,
     upgrade_aquatic-26.4-7.0.4.jar:
     - Strip duplicate item-atlas trim permutations (and environmental's 3
       slabfish_*_slot item sprites) from assets/minecraft/atlases/blocks.json
       (all remain defined in items.json; 15 AtlasManager WARNs).
  7. occultism-26.4-neoforge-1.272.1.jar:
     - Update dictionary_of_spirits silver smelting page to
       occultism:smelting/silver_ingot_from_ore + _from_raw, infused_pickaxe
       head_recipe page to occultism:crafting/silver_pickaxe, and remove orphan
       datura/pages/crafting.json referencing removed occultism:crafting/datura_seeds
       (3 Modonomicon missing-recipe WARNs).
  8. productivebees-26.4-13.13.0.jar:
     - Rename fluid.name -> fluid.fluid across all 15
       data/productivebees/recipe/tconstruct/*.json files (15 Mantle WARNs).
  9. almanac-neoforge-26.4-1.26.11.1.jar & journeymap-neoforge-26.4-6.0.12.jar:
     - almanac (JiJ DungeonConfig-26.4-neoforge-1.26.12.1.jar): move
       assets/dungeonconfig/fonts/SanctumPixel-LICENSE.txt ->
       META-INF/SanctumPixel-LICENSE.txt (1 FilePackResources WARN).
     - journeymap: rename assets/journeymap/lang/message/splash-en_US.json ->
       assets/journeymap/lang/message/splash-en_us.json (1 FilePackResources WARN).
  10. goety-3.2.3.jar:
      - vivideru.mixins.json: remove stale client mixin
        GeoEntityRendererExtraServantMixin (targets removed GeckoLib 4
        software.bernie.geckolib.renderer.GeoEntityRenderer#getTextureLocation(Entity);
        GeckoLib 5.6 uses GeoRenderState; 1 mixin CNFE WARN).
  11. Quark-26.4-4.1-490.jar & aces_spell_utils-26.4-1.2.7.5.jar:
      - Quark: reparent 17 models/item/*_frame_empty.json -> quark:block/dyed_item_frame
        and 17 models/item/*_frame_map.json -> quark:block/dyed_item_frame_map; add
        assets/quark/models/tiny_potato.json -> {"parent": "quark:tiny_potato/default"}
        (35 ModelDiscovery WARNs).
      - aces_spell_utils: add 4 placeholder models/item/example_armor_*.json using
        vanilla minecraft:item/iron_* for the hidden dev-only ExampleItemRegistry armor
        items that ship without item icon PNGs (4 ModelDiscovery WARNs).
  - Preserves ZipEntry STORED + CRC32 on nested .jar entries and strips stale
    META-INF/*.{SF,RSA,DSA,EC} signatures if present when modifying a jar.

Usage:
  python port/tools/patch_swarm_assets_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_assets_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import is_signature_entry

TARGET_JARS = (
    "mekanisticrouters-1.2.0.jar",
    "AE2-Suite-26.4.jar",
    "ars_nouveau-26.4-5.14.0.jar",
    "delightful-neoforge-26.4-3.8.1.jar",
    "aether-26.4-1.5.10-neoforge.jar",
    "atmospheric-26.4-7.1.1.jar",
    "environmental-26.4-5.1.0.jar",
    "upgrade_aquatic-26.4-7.0.4.jar",
    "occultism-26.4-neoforge-1.272.1.jar",
    "productivebees-26.4-13.13.0.jar",
    "almanac-neoforge-26.4-1.26.11.1.jar",
    "journeymap-neoforge-26.4-6.0.12.jar",
    "goety-3.2.3.jar",
    "Quark-26.4-4.1-490.jar",
    "aces_spell_utils-26.4-1.2.7.5.jar",
)
TARGET_SET = set(TARGET_JARS)

ASM_JARS = (
    "mekanisticrouters-1.2.0.jar",
    "AE2-Suite-26.4.jar",
    "ars_nouveau-26.4-5.14.0.jar",
    "delightful-neoforge-26.4-3.8.1.jar",
    "occultism-26.4-neoforge-1.272.1.jar",
    "journeymap-neoforge-26.4-6.0.12.jar",
)
ASM_SET = set(ASM_JARS)

ARS_CHEST_BOATS = [
    "minecraft:oak_chest_boat",
    "minecraft:spruce_chest_boat",
    "minecraft:birch_chest_boat",
    "minecraft:jungle_chest_boat",
    "minecraft:acacia_chest_boat",
    "minecraft:cherry_chest_boat",
    "minecraft:dark_oak_chest_boat",
    "minecraft:pale_oak_chest_boat",
    "minecraft:mangrove_chest_boat",
    "minecraft:bamboo_chest_raft",
    "minecraft:poplar_chest_boat",
]

AETHER_ITEM_PARTICLE_MODELS = (
    "assets/aether/models/item/trapped_light_angelic_stone.json",
    "assets/aether/models/item/locked_carved_stone.json",
    "assets/aether/models/item/locked_light_hellfire_stone.json",
    "assets/aether/models/item/treasure_doorway_light_angelic_stone.json",
    "assets/aether/models/item/trapped_angelic_stone.json",
    "assets/aether/models/item/locked_angelic_stone.json",
    "assets/aether/models/item/trapped_hellfire_stone.json",
    "assets/aether/models/item/locked_hellfire_stone.json",
    "assets/aether/models/item/trapped_light_hellfire_stone.json",
    "assets/aether/models/item/locked_sentry_stone.json",
    "assets/aether/models/item/trapped_sentry_stone.json",
    "assets/aether/models/item/boss_doorway_light_angelic_stone.json",
    "assets/aether/models/item/trapped_carved_stone.json",
    "assets/aether/models/item/locked_light_angelic_stone.json",
)
AETHER_BLOCK_DOORWAY = "assets/aether/models/block/boss_doorway_light_angelic_stone.json"

DELIGHTFUL_SPRITE_SPECS = (
    {
        "png": "assets/delightful/textures/block/cantaloupe_plant.png",
        "tex_id": "delightful:block/cantaloupe_plant",
        "old_size": (12, 10),
        "new_size": (16, 16),
        "models": (
            "assets/delightful/models/block/cantaloupe_plant_stage0.json",
            "assets/delightful/models/block/cantaloupe_plant_stage1.json",
            "assets/delightful/models/block/cantaloupe_plant_stage2.json",
            "assets/delightful/models/block/cantaloupe_plant_stage3.json",
        ),
    },
    {
        "png": "assets/delightful/textures/block/coaster/upgrade_aquatic/cooked_pike.png",
        "tex_id": "delightful:block/coaster/upgrade_aquatic/cooked_pike",
        "old_size": (40, 40),
        "new_size": (64, 64),
        "models": (
            "assets/delightful/models/block/coaster/upgrade_aquatic/cooked_pike.json",
        ),
    },
)

ABNORMALS_ATLAS_JARS = {
    "atmospheric-26.4-7.1.1.jar",
    "environmental-26.4-5.1.0.jar",
    "upgrade_aquatic-26.4-7.0.4.jar",
}
ABNORMALS_TRIM_TEXTURES = {
    "minecraft:trims/items/helmet_trim",
    "minecraft:trims/items/chestplate_trim",
    "minecraft:trims/items/leggings_trim",
    "minecraft:trims/items/boots_trim",
}
ENV_SLABFISH_SLOTS = {
    "environmental:item/slabfish_sweater_slot",
    "environmental:item/slabfish_backpack_slot",
    "environmental:item/slabfish_backpack_type_slot",
}

OCCULTISM_SILVER_PAGE = (
    "data/occultism/modonomicon/books/dictionary_of_spirits/entries/"
    "getting_started/silver/pages/smelting.json"
)
OCCULTISM_PICKHEAD_PAGE = (
    "data/occultism/modonomicon/books/dictionary_of_spirits/entries/"
    "getting_started/infused_pickaxe/pages/head_recipe.json"
)
OCCULTISM_DATURA_PAGE = (
    "data/occultism/modonomicon/books/dictionary_of_spirits/entries/"
    "getting_started/datura/pages/crafting.json"
)

ALMANAC_JIJ = "META-INF/jarjar/DungeonConfig-26.4-neoforge-1.26.12.1.jar"
ALMANAC_OLD_LICENSE = "assets/dungeonconfig/fonts/SanctumPixel-LICENSE.txt"
ALMANAC_NEW_LICENSE = "META-INF/SanctumPixel-LICENSE.txt"

JM_OLD_SPLASH = "assets/journeymap/lang/message/splash-en_US.json"
JM_NEW_SPLASH = "assets/journeymap/lang/message/splash-en_us.json"

QUARK_FRAME_COLORS = (
    "black",
    "blue",
    "brown",
    "colored",
    "cyan",
    "gray",
    "green",
    "light_blue",
    "light_gray",
    "lime",
    "magenta",
    "orange",
    "pink",
    "purple",
    "red",
    "white",
    "yellow",
)

ACES_EXAMPLE_ARMOR_SLOTS = ("helmet", "chestplate", "leggings", "boots")

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class SwarmAssetsAsmPatcher {
    private static final String MEK_ROUTERS = "com/matyrobbrt/mekanisticrouters/MekRouters.class";
    private static final String AE_DIM_CARD = "uk/co/hexeption/aeinfinitybooster/item/DimensionCard.class";
    private static final String AE_INF_CARD = "uk/co/hexeption/aeinfinitybooster/item/InfinityCard.class";
    private static final String AE_PONDER_MIXIN = "appeng/mixins/client/PonderWorldMixin.class";
    private static final String ARS_FLASK = "com/hollingsworth/arsnouveau/common/items/PotionFlask.class";
    private static final String DELIGHTFUL_CLIENT = "net/brnbrd/delightful/proxy/ClientProxy.class";
    private static final String DELIGHTFUL_FLUIDS = "net/brnbrd/delightful/common/fluid/DelightfulFluids";
    private static final String JM_FILE_HANDLER = "journeymap/client/io/FileHandler.class";
    private static final List<String> OCC_RECIPES = List.of(
        "com/klikli_dev/occultism/crafting/recipe/SpiritFireRecipe.class",
        "com/klikli_dev/occultism/crafting/recipe/SingleInputRecipe.class",
        "com/klikli_dev/occultism/crafting/recipe/MinerRecipe.class"
    );

    private static final String OLD_PONDER_TARGET = "com.simibubi.create.foundation.ponder.PonderWorld";
    private static final String NEW_PONDER_TARGET = "net.createmod.ponder.api.client.level.PonderLevel";
    private static final String ITEM_PROPS = "net/minecraft/world/item/Item$Properties";
    private static final String RECIPE_BOOK_CAT = "net/minecraft/world/item/crafting/RecipeBookCategory";
    private static final String RECIPE_BOOK_CATS = "net/minecraft/world/item/crafting/RecipeBookCategories";
    private static final String REG_FLUID_EVENT = "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent";
    private static final String FLUID_MODEL_UNBAKED = "net/minecraft/client/renderer/block/FluidModel$Unbaked";
    private static final String MATERIAL = "net/minecraft/client/resources/model/sprite/Material";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String FLUID_TINT_SOURCE = "net/neoforged/neoforge/client/fluid/FluidTintSource";
    private static final String FLUID_TINT_SOURCES = "net/neoforged/neoforge/client/fluid/FluidTintSources";
    private static final String DEFERRED_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";

    private static final String[] DELIGHTFUL_FLUID_FIELDS = {
        "MATCHA_LATTE",
        "ENDER_NECTAR",
        "AZALEA_TEA",
        "LAVENDER_TEA",
        "PRICKLY_PEAR_JUICE",
        "LONG_PRICKLY_PEAR_JUICE",
        "AGED_ROE",
        "CAVIAR",
        "EGGNOG"
    };
    private static final int[] DELIGHTFUL_FLUID_COLORS = {
        0xFF7FA96B,
        0xFF2E9A84,
        0xFFD47FA6,
        0xFFB58EDC,
        0xFFD94A6A,
        0xFFC0395B,
        0xFFE87A3E,
        0xFF2B2B30,
        0xFFF5E6B8
    };

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmAssetsAsmPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if ("apply".equals(mode)) {
                applyJar(jarPath);
            } else if ("check".equals(mode)) {
                issues += checkJar(jarPath);
            } else {
                System.err.println("Unknown mode: " + mode);
                System.exit(2);
            }
        }
        if ("check".equals(mode) && issues > 0) {
            System.exit(1);
        }
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static void verifyClassBytes(String label, byte[] bytes) {
        try {
            ClassReader cr = new ClassReader(bytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (Throwable t) {
            throw new IllegalStateException("ASM verification failed for " + label, t);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static String findMekMk2PropsLambda(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            throw new IllegalStateException("Missing MekRouters.<clinit>");
        }
        AbstractInsnNode[] arr = clinit.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof LdcInsnNode ldc && "chemical_module_mk2".equals(ldc.cst)) {
                int indySeen = 0;
                for (int j = i + 1; j < Math.min(arr.length, i + 10); j++) {
                    if (arr[j] instanceof InvokeDynamicInsnNode indy) {
                        indySeen++;
                        if (indySeen == 2 && indy.bsmArgs != null && indy.bsmArgs.length >= 2
                                && indy.bsmArgs[1] instanceof Handle h) {
                            return h.getName();
                        }
                    }
                }
            }
        }
        throw new IllegalStateException("Could not locate chemical_module_mk2 properties lambda in MekRouters");
    }

    private static byte[] patchMekRouters(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        String lambdaName = findMekMk2PropsLambda(cn);
        MethodNode mn = findMethod(cn, lambdaName, "(L" + ITEM_PROPS + ";)L" + ITEM_PROPS + ";");
        if (mn == null) {
            throw new IllegalStateException("Missing MekRouters." + lambdaName);
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && ITEM_PROPS.equals(mi.owner)
                    && "stacksTo".equals(mi.name)
                    && ("(I)L" + ITEM_PROPS + ";").equals(mi.desc)) {
                AbstractInsnNode prev = mi.getPrevious();
                if (prev instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 64) {
                    return null; // already patched
                }
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    mn.instructions.set(prev, new IntInsnNode(Opcodes.BIPUSH, 64));
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    return cw.toByteArray();
                }
                throw new IllegalStateException("Unexpected stacksTo arg in MekRouters." + lambdaName + ": " + prev);
            }
        }
        throw new IllegalStateException("No stacksTo call found in MekRouters." + lambdaName);
    }

    private static boolean isMekRoutersPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        String lambdaName = findMekMk2PropsLambda(cn);
        MethodNode mn = findMethod(cn, lambdaName, "(L" + ITEM_PROPS + ";)L" + ITEM_PROPS + ";");
        if (mn == null) return false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && ITEM_PROPS.equals(mi.owner)
                    && "stacksTo".equals(mi.name)) {
                AbstractInsnNode prev = mi.getPrevious();
                return prev instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 64;
            }
        }
        return false;
    }

    private static byte[] patchAeBoosterCard(byte[] bytes, String label) {
        ClassNode cn = readClass(bytes);
        MethodNode init = findMethod(cn, "<init>", "(L" + ITEM_PROPS + ";)V");
        if (init == null) {
            throw new IllegalStateException("Missing <init>(Item$Properties) in " + label);
        }
        for (AbstractInsnNode insn : init.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && ITEM_PROPS.equals(mi.owner)
                    && ("(I)L" + ITEM_PROPS + ";").equals(mi.desc)) {
                AbstractInsnNode prev = mi.getPrevious();
                if ("stacksTo".equals(mi.name) && prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    return null; // already patched
                }
                if ("durability".equals(mi.name) && prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    init.instructions.set(prev, new InsnNode(Opcodes.ICONST_1));
                    mi.name = "stacksTo";
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    return cw.toByteArray();
                }
            }
        }
        throw new IllegalStateException("Failed to locate durability(0) in " + label);
    }

    private static boolean isAeBoosterCardPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode init = findMethod(cn, "<init>", "(L" + ITEM_PROPS + ";)V");
        if (init == null) return false;
        boolean hasStacksTo1 = false;
        boolean hasDurability0 = false;
        for (AbstractInsnNode insn : init.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && ITEM_PROPS.equals(mi.owner)) {
                AbstractInsnNode prev = mi.getPrevious();
                if ("stacksTo".equals(mi.name) && prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    hasStacksTo1 = true;
                }
                if ("durability".equals(mi.name) && prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    hasDurability0 = true;
                }
            }
        }
        return hasStacksTo1 && !hasDurability0;
    }

    private static byte[] patchPonderMixin(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        boolean found = false;
        boolean mod = false;
        for (List<AnnotationNode> list : Arrays.asList(cn.invisibleAnnotations, cn.visibleAnnotations)) {
            if (list == null) continue;
            for (AnnotationNode an : list) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("targets".equals(an.values.get(i))) {
                            found = true;
                            List<String> expected = List.of(NEW_PONDER_TARGET);
                            if (expected.equals(an.values.get(i + 1))) {
                                return null;
                            }
                            if (List.of(OLD_PONDER_TARGET).equals(an.values.get(i + 1))) {
                                an.values.set(i + 1, new ArrayList<>(expected));
                                mod = true;
                            } else {
                                throw new IllegalStateException("Unexpected PonderWorldMixin targets: " + an.values.get(i + 1));
                            }
                        }
                    }
                }
            }
        }
        if (!found || !mod) {
            throw new IllegalStateException("Missing @Mixin targets in PonderWorldMixin");
        }
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isPonderMixinPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        for (List<AnnotationNode> list : Arrays.asList(cn.invisibleAnnotations, cn.visibleAnnotations)) {
            if (list == null) continue;
            for (AnnotationNode an : list) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("targets".equals(an.values.get(i))) {
                            return List.of(NEW_PONDER_TARGET).equals(an.values.get(i + 1));
                        }
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchPotionFlask(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "getDamage", "(Lnet/minecraft/world/item/ItemStack;)I");
        if (mn == null) {
            throw new IllegalStateException("Missing PotionFlask.getDamage(ItemStack)");
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/Math".equals(mi.owner)
                    && "min".equals(mi.name)
                    && "(II)I".equals(mi.desc)) {
                return null; // already patched
            }
        }
        int patchedReturns = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.IRETURN) {
                // stack: [raw] -> Math.max(0, Math.min(raw, Math.max(0, this.getMaxDamage(stack) - 1)))
                InsnList clamp = new InsnList();
                clamp.add(new VarInsnNode(Opcodes.ALOAD, 0));
                clamp.add(new VarInsnNode(Opcodes.ALOAD, 1));
                clamp.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "com/hollingsworth/arsnouveau/common/items/PotionFlask",
                    "getMaxDamage",
                    "(Lnet/minecraft/world/item/ItemStack;)I",
                    false
                ));
                clamp.add(new InsnNode(Opcodes.ICONST_1));
                clamp.add(new InsnNode(Opcodes.ISUB));
                clamp.add(new InsnNode(Opcodes.ICONST_0));
                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                clamp.add(new InsnNode(Opcodes.ICONST_0));
                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                mn.instructions.insertBefore(insn, clamp);
                patchedReturns++;
            }
        }
        if (patchedReturns == 0) {
            throw new IllegalStateException("No IRETURN in PotionFlask.getDamage");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isPotionFlaskPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "getDamage", "(Lnet/minecraft/world/item/ItemStack;)I");
        if (mn == null) return false;
        boolean hasMin = false;
        boolean hasMax = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "(II)I".equals(mi.desc)) {
                if ("min".equals(mi.name)) hasMin = true;
                if ("max".equals(mi.name)) hasMax = true;
            }
        }
        return hasMin && hasMax;
    }

    private static byte[] patchDelightfulClient(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        if (findMethod(cn, "oalgocraft$registerFluidModels", "(L" + REG_FLUID_EVENT + ";)V") != null) {
            return null;
        }
        MethodNode listener = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgocraft$registerFluidModels",
            "(L" + REG_FLUID_EVENT + ";)V",
            null,
            null
        );
        // local 0: event, local 1: still Material, local 2: flowing Material
        listener.instructions.add(new TypeInsnNode(Opcodes.NEW, MATERIAL));
        listener.instructions.add(new InsnNode(Opcodes.DUP));
        listener.instructions.add(new LdcInsnNode("block/water_still"));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, IDENTIFIER, "withDefaultNamespace",
            "(Ljava/lang/String;)L" + IDENTIFIER + ";", false
        ));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL, MATERIAL, "<init>", "(L" + IDENTIFIER + ";)V", false
        ));
        listener.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

        listener.instructions.add(new TypeInsnNode(Opcodes.NEW, MATERIAL));
        listener.instructions.add(new InsnNode(Opcodes.DUP));
        listener.instructions.add(new LdcInsnNode("block/water_flow"));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, IDENTIFIER, "withDefaultNamespace",
            "(Ljava/lang/String;)L" + IDENTIFIER + ";", false
        ));
        listener.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL, MATERIAL, "<init>", "(L" + IDENTIFIER + ";)V", false
        ));
        listener.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        for (int i = 0; i < DELIGHTFUL_FLUID_FIELDS.length; i++) {
            listener.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            listener.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, DELIGHTFUL_FLUIDS, DELIGHTFUL_FLUID_FIELDS[i], "L" + DEFERRED_HOLDER + ";"
            ));
            listener.instructions.add(new TypeInsnNode(Opcodes.NEW, FLUID_MODEL_UNBAKED));
            listener.instructions.add(new InsnNode(Opcodes.DUP));
            listener.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            listener.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            listener.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            listener.instructions.add(new LdcInsnNode(Integer.valueOf(DELIGHTFUL_FLUID_COLORS[i])));
            listener.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, FLUID_TINT_SOURCES, "constant",
                "(I)L" + FLUID_TINT_SOURCE + ";", false
            ));
            listener.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, FLUID_MODEL_UNBAKED, "<init>",
                "(L" + MATERIAL + ";L" + MATERIAL + ";L" + MATERIAL + ";L" + FLUID_TINT_SOURCE + ";)V",
                false
            ));
            listener.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, REG_FLUID_EVENT, "register",
                "(Ljava/util/function/Supplier;L" + FLUID_MODEL_UNBAKED + ";)V",
                false
            ));
        }
        listener.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(listener);

        MethodNode start = findMethod(cn, "start", "(Lnet/neoforged/bus/api/IEventBus;)V");
        if (start == null) {
            throw new IllegalStateException("Missing ClientProxy.start(IEventBus)");
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn : start.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) ret = insn;
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in ClientProxy.start");
        }
        InsnList reg = new InsnList();
        reg.add(new VarInsnNode(Opcodes.ALOAD, 1));
        reg.add(new LdcInsnNode(Type.getObjectType(REG_FLUID_EVENT)));
        Handle metafactory = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            "net/brnbrd/delightful/proxy/ClientProxy",
            "oalgocraft$registerFluidModels",
            "(L" + REG_FLUID_EVENT + ";)V",
            false
        );
        reg.add(new InvokeDynamicInsnNode(
            "accept",
            "()Ljava/util/function/Consumer;",
            metafactory,
            Type.getMethodType("(Ljava/lang/Object;)V"),
            impl,
            Type.getMethodType("(L" + REG_FLUID_EVENT + ";)V")
        ));
        reg.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "net/neoforged/bus/api/IEventBus",
            "addListener",
            "(Ljava/lang/Class;Ljava/util/function/Consumer;)V",
            true
        ));
        start.instructions.insertBefore(ret, reg);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isDelightfulClientPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode listener = findMethod(cn, "oalgocraft$registerFluidModels", "(L" + REG_FLUID_EVENT + ";)V");
        MethodNode start = findMethod(cn, "start", "(Lnet/neoforged/bus/api/IEventBus;)V");
        if (listener == null || start == null) return false;
        int regCount = 0;
        for (AbstractInsnNode insn : listener.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && REG_FLUID_EVENT.equals(mi.owner) && "register".equals(mi.name)) {
                regCount++;
            }
        }
        boolean subscribed = false;
        for (AbstractInsnNode insn : start.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "addListener".equals(mi.name)) {
                subscribed = true;
            }
        }
        return regCount == DELIGHTFUL_FLUID_FIELDS.length && subscribed;
    }

    private static byte[] patchOccultismRecipeCategory(byte[] bytes, String label) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "recipeBookCategory", "()L" + RECIPE_BOOK_CAT + ";");
        if (mn == null) {
            throw new IllegalStateException("Missing recipeBookCategory() in " + label);
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && RECIPE_BOOK_CATS.equals(fi.owner)
                    && "CRAFTING_MISC".equals(fi.name)) {
                return null;
            }
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode prev = insn.getPrevious();
                if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                    mn.instructions.set(prev, new FieldInsnNode(
                        Opcodes.GETSTATIC, RECIPE_BOOK_CATS, "CRAFTING_MISC", "L" + RECIPE_BOOK_CAT + ";"
                    ));
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    return cw.toByteArray();
                }
            }
        }
        throw new IllegalStateException("Unexpected recipeBookCategory() body in " + label);
    }

    private static boolean isOccultismRecipeCategoryPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "recipeBookCategory", "()L" + RECIPE_BOOK_CAT + ";");
        if (mn == null) return false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && RECIPE_BOOK_CATS.equals(fi.owner)
                    && "CRAFTING_MISC".equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchJourneyMapFileHandler(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "getMessageModel", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Object;");
        if (mn == null) {
            throw new IllegalStateException("Missing FileHandler.getMessageModel");
        }
        int replaced = 0;
        int already = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc) {
                if ("en_US".equals(ldc.cst)) {
                    ldc.cst = "en_us";
                    replaced++;
                } else if ("en_us".equals(ldc.cst)) {
                    already++;
                }
            }
        }
        if (replaced == 0) {
            if (already >= 2) return null;
            throw new IllegalStateException("Missing en_US constants in FileHandler.getMessageModel");
        }
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isJourneyMapFileHandlerPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "getMessageModel", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Object;");
        if (mn == null) return false;
        int lower = 0;
        int upper = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc) {
                if ("en_us".equals(ldc.cst)) lower++;
                if ("en_US".equals(ldc.cst)) upper++;
            }
        }
        return lower >= 2 && upper == 0;
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry src, byte[] bytes) throws IOException {
        ZipEntry out = new ZipEntry(src.getName());
        if (src.getTimeLocal() != null) {
            out.setTimeLocal(src.getTimeLocal());
        } else {
            out.setTime(src.getTime());
        }
        if (src.getMethod() == ZipEntry.STORED) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(bytes.length);
            out.setCompressedSize(bytes.length);
            CRC32 crc = new CRC32();
            crc.update(bytes);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        zos.write(bytes);
        zos.closeEntry();
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        boolean changed = false;
        Path tmp = jarPath.resolveSibling(fname + ".swarmd_asm.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (isSignatureEntry(name)) {
                    changed = true;
                    continue;
                }
                byte[] bytes = zf.getInputStream(e).readAllBytes();
                byte[] patched = null;

                if ("mekanisticrouters-1.2.0.jar".equals(fname) && MEK_ROUTERS.equals(name)) {
                    patched = patchMekRouters(bytes);
                } else if ("AE2-Suite-26.4.jar".equals(fname)) {
                    if (AE_DIM_CARD.equals(name)) patched = patchAeBoosterCard(bytes, name);
                    else if (AE_INF_CARD.equals(name)) patched = patchAeBoosterCard(bytes, name);
                    else if (AE_PONDER_MIXIN.equals(name)) patched = patchPonderMixin(bytes);
                } else if ("ars_nouveau-26.4-5.14.0.jar".equals(fname) && ARS_FLASK.equals(name)) {
                    patched = patchPotionFlask(bytes);
                } else if ("delightful-neoforge-26.4-3.8.1.jar".equals(fname) && DELIGHTFUL_CLIENT.equals(name)) {
                    patched = patchDelightfulClient(bytes);
                } else if ("occultism-26.4-neoforge-1.272.1.jar".equals(fname) && OCC_RECIPES.contains(name)) {
                    patched = patchOccultismRecipeCategory(bytes, name);
                } else if ("journeymap-neoforge-26.4-6.0.12.jar".equals(fname) && JM_FILE_HANDLER.equals(name)) {
                    patched = patchJourneyMapFileHandler(bytes);
                }

                if (patched != null) {
                    verifyClassBytes(fname + " :: " + name, patched);
                    bytes = patched;
                    changed = true;
                }
                writeEntry(zos, e, bytes);
            }
        }
        if (changed) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM-patched " + fname);
        } else {
            Files.deleteIfExists(tmp);
        }
    }

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if ("mekanisticrouters-1.2.0.jar".equals(fname)) {
                issues += checkEntry(zf, fname, MEK_ROUTERS, SwarmAssetsAsmPatcher::isMekRoutersPatched);
            } else if ("AE2-Suite-26.4.jar".equals(fname)) {
                issues += checkEntry(zf, fname, AE_DIM_CARD, SwarmAssetsAsmPatcher::isAeBoosterCardPatched);
                issues += checkEntry(zf, fname, AE_INF_CARD, SwarmAssetsAsmPatcher::isAeBoosterCardPatched);
                issues += checkEntry(zf, fname, AE_PONDER_MIXIN, SwarmAssetsAsmPatcher::isPonderMixinPatched);
            } else if ("ars_nouveau-26.4-5.14.0.jar".equals(fname)) {
                issues += checkEntry(zf, fname, ARS_FLASK, SwarmAssetsAsmPatcher::isPotionFlaskPatched);
            } else if ("delightful-neoforge-26.4-3.8.1.jar".equals(fname)) {
                issues += checkEntry(zf, fname, DELIGHTFUL_CLIENT, SwarmAssetsAsmPatcher::isDelightfulClientPatched);
            } else if ("occultism-26.4-neoforge-1.272.1.jar".equals(fname)) {
                for (String r : OCC_RECIPES) {
                    issues += checkEntry(zf, fname, r, SwarmAssetsAsmPatcher::isOccultismRecipeCategoryPatched);
                }
            } else if ("journeymap-neoforge-26.4-6.0.12.jar".equals(fname)) {
                issues += checkEntry(zf, fname, JM_FILE_HANDLER, SwarmAssetsAsmPatcher::isJourneyMapFileHandlerPatched);
            }
        }
        return issues;
    }

    @FunctionalInterface
    private interface BytePredicate {
        boolean test(byte[] bytes) throws Exception;
    }

    private static int checkEntry(ZipFile zf, String fname, String entry, BytePredicate pred) throws Exception {
        ZipEntry ze = zf.getEntry(entry);
        if (ze == null) {
            System.out.println("MISSING_CLASS: " + fname + " :: " + entry);
            return 1;
        }
        byte[] b = zf.getInputStream(ze).readAllBytes();
        if (!pred.test(b)) {
            System.out.println("UNPATCHED_CLASS: " + fname + " :: " + entry);
            return 1;
        }
        return 0;
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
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


def find_javac_and_java() -> tuple[str, str]:
    javac = shutil.which("javac")
    if not javac:
        for cand in (
            r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
        ):
            if os.path.isfile(cand):
                javac = cand
                break
    java = shutil.which("java")
    if not java:
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        for cand in (
            os.path.join(local_app_data, r"OalgoCraft\_client\runtime\java-25\bin\java.exe"),
            r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
        ):
            if cand and os.path.isfile(cand):
                java = cand
                break
    if not javac or not java:
        raise FileNotFoundError(f"javac/java not found (javac={javac}, java={java})")
    return javac, java


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_targets = [j for j in jars if j.name in ASM_SET]
    if not asm_targets:
        return 0
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2
    javac, java = find_javac_and_java()
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarmd_asm_") as tmp:
        src = Path(tmp) / "SwarmAssetsAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java, "-cp", run_cp, "SwarmAssetsAsmPatcher", mode] + [str(j) for j in asm_targets]
        return subprocess.run(cmd).returncode


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = (p / name).resolve()
                if cand.is_file() and cand not in seen:
                    seen.add(cand)
                    jars.append(cand)
        elif p.is_file() and p.name in TARGET_SET:
            cand = p.resolve()
            if cand not in seen:
                seen.add(cand)
                jars.append(cand)
    return jars


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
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


def png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("Not a valid PNG image")
    w, h = struct.unpack(">II", data[16:24])
    return int(w), int(h)


def pad_png_top_left(data: bytes, target_w: int, target_h: int) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as im:
        rgba = im.convert("RGBA")
        canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        canvas.paste(rgba, (0, 0))
        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        return buf.getvalue()


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def copy_zipinfo(src: zipfile.ZipInfo, new_name: str | None = None) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(new_name or src.filename, date_time=src.date_time)
    zi.compress_type = src.compress_type
    zi.external_attr = src.external_attr
    return zi


def is_duplicate_abnormals_source(src: dict[str, Any], fname: str) -> bool:
    stype = src.get("type")
    if stype == "blueprint:paletted_permutations":
        textures = set(src.get("textures", []))
        if textures and textures == ABNORMALS_TRIM_TEXTURES:
            return True
    if fname == "environmental-26.4-5.1.0.jar" and stype == "minecraft:single":
        if src.get("resource") in ENV_SLABFISH_SLOTS:
            return True
    return False


def patch_almanac_nested_jar(raw: bytes) -> tuple[bytes, bool]:
    changed = False
    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(
        out_buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        names = set(zin.namelist())
        has_sigs = any(is_signature_entry(n) for n in names)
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
            if name == ALMANAC_OLD_LICENSE:
                if ALMANAC_NEW_LICENSE not in names:
                    zout.writestr(copy_zipinfo(info, ALMANAC_NEW_LICENSE), data)
                changed = True
                continue
            zout.writestr(copy_zipinfo(info), data)
    return (out_buf.getvalue() if changed else raw), changed


def patch_resources(jars: list[Path]) -> int:
    modified_count = 0
    for jp in jars:
        fname = jp.name
        if fname == "mekanisticrouters-1.2.0.jar":
            continue
        tmp = jp.with_suffix(".jar.swarmd_res.tmp")
        changed = False
        with zipfile.ZipFile(jp, "r") as zin:
            names_set = set(zin.namelist())
            has_sigs = any(is_signature_entry(n) for n in names_set)

            # Pre-detect which delightful sprites need padding in this pass
            delightful_active_models: dict[str, dict[str, Any]] = {}
            if fname == "delightful-neoforge-26.4-3.8.1.jar":
                for spec in DELIGHTFUL_SPRITE_SPECS:
                    if spec["png"] in names_set:
                        cur_size = png_dimensions(zin.read(spec["png"]))
                        if cur_size == spec["old_size"]:
                            for m in spec["models"]:
                                delightful_active_models[m] = spec

            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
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

                    if fname == "AE2-Suite-26.4.jar":
                        if name == "assets/ae2/ae2guide/items-blocks-machines/wireless_terminals.md":
                            txt = data.decode("utf-8")
                            new_txt = txt.replace("\n- ae2:wireless_crafting_terminal\n", "\n")
                            if new_txt == txt:
                                new_txt = txt.replace("\r\n- ae2:wireless_crafting_terminal\r\n", "\r\n")
                            if new_txt != txt:
                                data = new_txt.encode("utf-8")
                                changed = True

                    elif fname == "ars_nouveau-26.4-5.14.0.jar":
                        if name == "data/ars_nouveau/tags/entity_type/jar_whitelist.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            vals = obj.get("values", [])
                            new_vals: list[Any] = []
                            did = False
                            for v in vals:
                                if v == "minecraft:boat":
                                    new_vals.append("#minecraft:boat")
                                    did = True
                                elif v == "minecraft:chest_boat":
                                    new_vals.extend(ARS_CHEST_BOATS)
                                    did = True
                                elif v == "minecraft:potion":
                                    new_vals.extend(["minecraft:splash_potion", "minecraft:lingering_potion"])
                                    did = True
                                else:
                                    new_vals.append(v)
                            if did:
                                obj["values"] = new_vals
                                data = dump_json(obj)
                                changed = True
                        elif name == "assets/ars_nouveau/models/block/redstone_relay.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            tex = obj.setdefault("textures", {})
                            if "all" not in tex:
                                tex["all"] = "ars_nouveau:block/redstone_relay"
                                data = dump_json(obj)
                                changed = True
                        elif name == "assets/ars_nouveau/models/block/alteration_table.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            tex = obj.setdefault("textures", {})
                            if "3" not in tex:
                                tex["3"] = "ars_nouveau:block/alteration_table"
                                data = dump_json(obj)
                                changed = True

                    elif fname == "delightful-neoforge-26.4-3.8.1.jar":
                        for spec in DELIGHTFUL_SPRITE_SPECS:
                            if name == spec["png"]:
                                cur_size = png_dimensions(data)
                                if cur_size == spec["old_size"]:
                                    nw, nh = spec["new_size"]
                                    data = pad_png_top_left(data, nw, nh)
                                    changed = True
                                break
                        if name in delightful_active_models:
                            spec = delightful_active_models[name]
                            ow, oh = spec["old_size"]
                            nw, nh = spec["new_size"]
                            sx = ow / nw
                            sy = oh / nh
                            obj = json.loads(data.decode("utf-8-sig"))
                            tex_map = obj.get("textures", {})
                            target_keys = {"#" + k for k, v in tex_map.items() if v == spec["tex_id"]}
                            for el in obj.get("elements", []):
                                for fv in el.get("faces", {}).values():
                                    if fv.get("texture") in target_keys and "uv" in fv:
                                        u1, v1, u2, v2 = fv["uv"]
                                        fv["uv"] = [
                                            round(u1 * sx, 6),
                                            round(v1 * sy, 6),
                                            round(u2 * sx, 6),
                                            round(v2 * sy, 6),
                                        ]
                            obj["texture_size"] = [nw, nh]
                            data = dump_json(obj)
                            changed = True

                    elif fname == "aether-26.4-1.5.10-neoforge.jar":
                        if name == "data/aether/tags/fluid/allowed_bucket_pickup.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            vals = obj.get("values", [])
                            if "minecraft:flowing_water" in vals:
                                obj["values"] = [v for v in vals if v != "minecraft:flowing_water"]
                                data = dump_json(obj)
                                changed = True
                        elif name == "assets/aether/sounds.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            if "entity.sentry.ambient" not in obj:
                                obj["entity.sentry.ambient"] = {"sounds": []}
                                data = dump_json(obj)
                                changed = True
                        elif name in AETHER_ITEM_PARTICLE_MODELS:
                            obj = json.loads(data.decode("utf-8-sig"))
                            tex = obj.setdefault("textures", {})
                            if "particle" not in tex and "face" in tex:
                                tex["particle"] = "#face"
                                data = dump_json(obj)
                                changed = True
                        elif name == AETHER_BLOCK_DOORWAY:
                            obj = json.loads(data.decode("utf-8-sig"))
                            tex = obj.setdefault("textures", {})
                            if "particle" not in tex:
                                tex["particle"] = "aether:block/dungeon/light_angelic_stone"
                                data = dump_json(obj)
                                changed = True

                    elif fname in ABNORMALS_ATLAS_JARS:
                        if name == "assets/minecraft/atlases/blocks.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            sources = obj.get("sources", [])
                            kept = [s for s in sources if not is_duplicate_abnormals_source(s, fname)]
                            if len(kept) != len(sources):
                                obj["sources"] = kept
                                data = dump_json(obj)
                                changed = True

                    elif fname == "occultism-26.4-neoforge-1.272.1.jar":
                        if name == OCCULTISM_SILVER_PAGE:
                            obj = json.loads(data.decode("utf-8-sig"))
                            if obj.get("recipe_id_1") == "occultism:smelting/silver_ingot":
                                obj["recipe_id_1"] = "occultism:smelting/silver_ingot_from_ore"
                                obj["recipe_id_2"] = "occultism:smelting/silver_ingot_from_raw"
                                data = dump_json(obj)
                                changed = True
                        elif name == OCCULTISM_PICKHEAD_PAGE:
                            obj = json.loads(data.decode("utf-8-sig"))
                            if obj.get("recipe_id_1") == "occultism:crafting/spirit_attuned_pickaxe_head":
                                obj["recipe_id_1"] = "occultism:crafting/silver_pickaxe"
                                data = dump_json(obj)
                                changed = True
                        elif name == OCCULTISM_DATURA_PAGE:
                            changed = True
                            continue

                    elif fname == "productivebees-26.4-13.13.0.jar":
                        if name.startswith("data/productivebees/recipe/tconstruct/") and name.endswith(".json"):
                            obj = json.loads(data.decode("utf-8-sig"))
                            fluid = obj.get("fluid")
                            if isinstance(fluid, dict) and "name" in fluid and "fluid" not in fluid:
                                new_fluid = {}
                                for k, v in fluid.items():
                                    new_fluid["fluid" if k == "name" else k] = v
                                obj["fluid"] = new_fluid
                                data = dump_json(obj)
                                changed = True

                    elif fname == "almanac-neoforge-26.4-1.26.11.1.jar":
                        if name == ALMANAC_JIJ:
                            new_raw, sub_changed = patch_almanac_nested_jar(data)
                            if sub_changed:
                                data = new_raw
                                changed = True

                    elif fname == "journeymap-neoforge-26.4-6.0.12.jar":
                        if name == JM_OLD_SPLASH:
                            if JM_NEW_SPLASH not in names_set:
                                zout.writestr(copy_zipinfo(info, JM_NEW_SPLASH), data)
                            changed = True
                            continue

                    elif fname == "goety-3.2.3.jar":
                        if name == "vivideru.mixins.json":
                            obj = json.loads(data.decode("utf-8-sig"))
                            client = obj.get("client", [])
                            if "GeoEntityRendererExtraServantMixin" in client:
                                obj["client"] = [c for c in client if c != "GeoEntityRendererExtraServantMixin"]
                                data = dump_json(obj)
                                changed = True

                    elif fname == "Quark-26.4-4.1-490.jar":
                        if name.startswith("assets/quark/models/item/") and name.endswith(".json"):
                            stem = name[len("assets/quark/models/item/") : -len(".json")]
                            for color in QUARK_FRAME_COLORS:
                                if stem == f"{color}_frame_empty":
                                    obj = json.loads(data.decode("utf-8-sig"))
                                    if obj.get("parent") != "quark:block/dyed_item_frame":
                                        obj["parent"] = "quark:block/dyed_item_frame"
                                        data = dump_json(obj)
                                        changed = True
                                    break
                                if stem == f"{color}_frame_map":
                                    obj = json.loads(data.decode("utf-8-sig"))
                                    if obj.get("parent") != "quark:block/dyed_item_frame_map":
                                        obj["parent"] = "quark:block/dyed_item_frame_map"
                                        data = dump_json(obj)
                                        changed = True
                                    break

                    zout.writestr(copy_zipinfo(info), data)

                # Added new entries
                if fname == "Quark-26.4-4.1-490.jar":
                    tp = "assets/quark/models/tiny_potato.json"
                    if tp not in names_set:
                        zi = zipfile.ZipInfo(tp)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, dump_json({"parent": "quark:tiny_potato/default"}))
                        changed = True

                elif fname == "aces_spell_utils-26.4-1.2.7.5.jar":
                    for slot in ACES_EXAMPLE_ARMOR_SLOTS:
                        mp = f"assets/aces_spell_utils/models/item/example_armor_{slot}.json"
                        if mp not in names_set:
                            zi = zipfile.ZipInfo(mp)
                            zi.compress_type = zipfile.ZIP_DEFLATED
                            zout.writestr(
                                zi,
                                dump_json(
                                    {
                                        "parent": "minecraft:item/generated",
                                        "textures": {"layer0": f"minecraft:item/iron_{slot}"},
                                    }
                                ),
                            )
                            changed = True

        if changed:
            os.replace(tmp, jp)
            modified_count += 1
            print(f"Resource-patched {fname}")
        else:
            tmp.unlink(missing_ok=True)
    return modified_count


def check_resources(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}")
                issues += 1
                continue
            names = set(zf.namelist())
            for n in names:
                if is_signature_entry(n):
                    print(f"SIGNATURE_PRESENT: {fname} :: {n}")
                    issues += 1

            if fname == "AE2-Suite-26.4.jar":
                md = zf.read("assets/ae2/ae2guide/items-blocks-machines/wireless_terminals.md").decode("utf-8")
                if "- ae2:wireless_crafting_terminal" in md:
                    print(f"UNPATCHED_GUIDEME_INDEX: {fname} :: wireless_terminals.md")
                    issues += 1

            elif fname == "ars_nouveau-26.4-5.14.0.jar":
                vals = json.loads(zf.read("data/ars_nouveau/tags/entity_type/jar_whitelist.json")).get("values", [])
                for bad_id in ("minecraft:boat", "minecraft:chest_boat", "minecraft:potion"):
                    if bad_id in vals:
                        print(f"UNPATCHED_TAG: {fname} :: jar_whitelist contains {bad_id}")
                        issues += 1
                if "#minecraft:boat" not in vals or "minecraft:splash_potion" not in vals:
                    print(f"MISSING_TAG_REPLACEMENT: {fname} :: jar_whitelist")
                    issues += 1
                rr = json.loads(zf.read("assets/ars_nouveau/models/block/redstone_relay.json"))
                if rr.get("textures", {}).get("all") != "ars_nouveau:block/redstone_relay":
                    print(f"UNPATCHED_MODEL: {fname} :: redstone_relay.json")
                    issues += 1
                at = json.loads(zf.read("assets/ars_nouveau/models/block/alteration_table.json"))
                if at.get("textures", {}).get("3") != "ars_nouveau:block/alteration_table":
                    print(f"UNPATCHED_MODEL: {fname} :: alteration_table.json")
                    issues += 1

            elif fname == "delightful-neoforge-26.4-3.8.1.jar":
                for spec in DELIGHTFUL_SPRITE_SPECS:
                    sz = png_dimensions(zf.read(spec["png"]))
                    if sz != spec["new_size"]:
                        print(f"UNPATCHED_PNG: {fname} :: {spec['png']} size={sz} expected={spec['new_size']}")
                        issues += 1
                    for m in spec["models"]:
                        obj = json.loads(zf.read(m))
                        if obj.get("texture_size") != list(spec["new_size"]):
                            print(f"UNPATCHED_MODEL_TEXSIZE: {fname} :: {m}")
                            issues += 1

            elif fname == "aether-26.4-1.5.10-neoforge.jar":
                vals = json.loads(zf.read("data/aether/tags/fluid/allowed_bucket_pickup.json")).get("values", [])
                if "minecraft:flowing_water" in vals or "minecraft:water" not in vals:
                    print(f"UNPATCHED_TAG: {fname} :: allowed_bucket_pickup.json")
                    issues += 1
                sounds = json.loads(zf.read("assets/aether/sounds.json"))
                if "entity.sentry.ambient" not in sounds:
                    print(f"UNPATCHED_SOUNDS: {fname} :: missing entity.sentry.ambient")
                    issues += 1
                for m in AETHER_ITEM_PARTICLE_MODELS:
                    obj = json.loads(zf.read(m))
                    if "particle" not in obj.get("textures", {}):
                        print(f"UNPATCHED_PARTICLE: {fname} :: {m}")
                        issues += 1
                bd = json.loads(zf.read(AETHER_BLOCK_DOORWAY))
                if "particle" not in bd.get("textures", {}):
                    print(f"UNPATCHED_PARTICLE: {fname} :: {AETHER_BLOCK_DOORWAY}")
                    issues += 1

            elif fname in ABNORMALS_ATLAS_JARS:
                obj = json.loads(zf.read("assets/minecraft/atlases/blocks.json"))
                for s in obj.get("sources", []):
                    if is_duplicate_abnormals_source(s, fname):
                        print(f"DUPLICATE_ATLAS_SOURCE: {fname} :: {s}")
                        issues += 1

            elif fname == "occultism-26.4-neoforge-1.272.1.jar":
                sp = json.loads(zf.read(OCCULTISM_SILVER_PAGE))
                if sp.get("recipe_id_1") != "occultism:smelting/silver_ingot_from_ore":
                    print(f"UNPATCHED_BOOK: {fname} :: silver smelting page")
                    issues += 1
                pp = json.loads(zf.read(OCCULTISM_PICKHEAD_PAGE))
                if pp.get("recipe_id_1") != "occultism:crafting/silver_pickaxe":
                    print(f"UNPATCHED_BOOK: {fname} :: infused_pickaxe head_recipe page")
                    issues += 1
                if OCCULTISM_DATURA_PAGE in names:
                    print(f"ORPHAN_BOOK_PAGE: {fname} :: {OCCULTISM_DATURA_PAGE}")
                    issues += 1

            elif fname == "productivebees-26.4-13.13.0.jar":
                for n in sorted(names):
                    if n.startswith("data/productivebees/recipe/tconstruct/") and n.endswith(".json"):
                        obj = json.loads(zf.read(n))
                        fluid = obj.get("fluid")
                        if isinstance(fluid, dict) and "name" in fluid:
                            print(f"DEPRECATED_FLUID_NAME: {fname} :: {n}")
                            issues += 1

            elif fname == "almanac-neoforge-26.4-1.26.11.1.jar":
                with zipfile.ZipFile(io.BytesIO(zf.read(ALMANAC_JIJ)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        print(f"CORRUPT_JIJ_ENTRY: {fname} :: {nbad}")
                        issues += 1
                    nnames = set(nz.namelist())
                    if ALMANAC_OLD_LICENSE in nnames:
                        print(f"INVALID_JIJ_PATH: {fname} :: {ALMANAC_OLD_LICENSE}")
                        issues += 1
                    if ALMANAC_NEW_LICENSE not in nnames:
                        print(f"MISSING_JIJ_LICENSE: {fname} :: {ALMANAC_NEW_LICENSE}")
                        issues += 1

            elif fname == "journeymap-neoforge-26.4-6.0.12.jar":
                if JM_OLD_SPLASH in names:
                    print(f"INVALID_PATH: {fname} :: {JM_OLD_SPLASH}")
                    issues += 1
                if JM_NEW_SPLASH not in names:
                    print(f"MISSING_PATH: {fname} :: {JM_NEW_SPLASH}")
                    issues += 1

            elif fname == "goety-3.2.3.jar":
                mc = json.loads(zf.read("vivideru.mixins.json"))
                if "GeoEntityRendererExtraServantMixin" in mc.get("client", []):
                    print(f"STALE_MIXIN: {fname} :: GeoEntityRendererExtraServantMixin")
                    issues += 1

            elif fname == "Quark-26.4-4.1-490.jar":
                for color in QUARK_FRAME_COLORS:
                    e = json.loads(zf.read(f"assets/quark/models/item/{color}_frame_empty.json"))
                    if e.get("parent") != "quark:block/dyed_item_frame":
                        print(f"UNPATCHED_FRAME: {fname} :: {color}_frame_empty.json")
                        issues += 1
                    m = json.loads(zf.read(f"assets/quark/models/item/{color}_frame_map.json"))
                    if m.get("parent") != "quark:block/dyed_item_frame_map":
                        print(f"UNPATCHED_FRAME: {fname} :: {color}_frame_map.json")
                        issues += 1
                if "assets/quark/models/tiny_potato.json" not in names:
                    print(f"MISSING_MODEL: {fname} :: assets/quark/models/tiny_potato.json")
                    issues += 1

            elif fname == "aces_spell_utils-26.4-1.2.7.5.jar":
                for slot in ACES_EXAMPLE_ARMOR_SLOTS:
                    mp = f"assets/aces_spell_utils/models/item/example_armor_{slot}.json"
                    if mp not in names:
                        print(f"MISSING_MODEL: {fname} :: {mp}")
                        issues += 1
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Slice D 26.4 assets/bytecode patcher & verifier."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    paths = args.apply if args.apply else args.check
    jars = collect_target_jars(paths)
    if not jars:
        print("No Slice D target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        patch_resources(jars)
        print(f"Slice D --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_res = check_resources(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_res
    print(f"Checked {len(jars)} Slice D jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
