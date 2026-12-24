#!/usr/bin/env python3
"""Deterministic, idempotent Wave-2 Polish patcher for OalgoCraft (MC 26.4 / NeoForge 26.4.0.32-beta).

Strictly scoped to the 16 W2-Polish jars (reads `create-enchantment-industry-2.5.4b.jar` read-only
as the canonical source of `conditional-mixin-neoforge-0.6.4.jar`).

Fixes applied:
  1. Titanium-Suite-26.4.jar
     - Crop 2 unused-frame animated sprites (`sludge_still` 16x624->16x320, `ether_gas_still` 16x784->16x320).
  2. enderio-1.0.0.0-port-26.4+51b5c4ad37.jar
     - Crop 1 unused-frame animated sprite (`alloy_smelter_front_active` 16x96->16x64).
     - Top-left transparent RGBA pad 4 masked non-16 block sprites (`item_conduit_{in,out,in_out_in,in_out_out}.png`,
       24x24->32x32) and scale their face UVs `[0, 0, 16, 16]` -> `[0, 0, 12, 12]` (24/32 = 0.75) in
       `assets/enderio/models/block/io/{input,output,in_out}.json`.
  3. irons_spellbooks-26.4-3.16.4.jar
     - Crop 2 unused-frame animated sprites (`energized_core_energy` 16x192->16x176,
       `upgrade_orb_ender` 16x128->16x64 with `.mcmeta` frame index remapping).
     - Change `models/block/firefly_jar.json` parent `minecraft:block/cube_all` -> `minecraft:block/block`
       (eliminates 2 `TextureSlots$Resolver` WARNs while keeping GUI/hand display transforms).
     - Update `models/block/hanging_brazier_off.json` `minecraft:block/chain` -> `minecraft:block/iron_chain`.
     - Add `"particle": "#book"` to `models/item/chronicle_open.json` (fixes 2nd `MaterialBaker` WARN).
     - Register empty `{"sounds": []}` entries for `entity.generic.swing_weird` and
       `entity.dead_king.music.drum_loop` in `assets/irons_spellbooks/sounds.json`.
  4. Powah-26.4.0-alpha.jar
     - Strip 8 unused frames from `charged_snowball.png` (16x320->16x192) & remap `.mcmeta` indices.
     - Rename `.mcmeta` typo `"frame_time"` -> `"frametime"`.
  5. Super Factory Manager (SFM)-MC26.4-4.34.0.jar
     - Change `printing_press.json` parent `minecraft:block/cube_bottom_top` -> `minecraft:block/block`
       (both `assets/sfm/` and `pack/classic/assets/sfm/`).
  6. deep_aether-26.4-1.1.5.1.jar
     - Replace missing `deep_aether:entity/eots/fight` entry in `music.boss.eots` with `{"sounds": []}`
       (keeps the registered sound event present so `SoundEngine` does not warn either).
     - Register empty `{"sounds": []}` entries for `entity.eots.ambient` and `entity.eots.death`.
  7. particle_core-0.3.3+26.4+neoforge.jar
     - Replace mismatched `META-INF/jarjar/conditional-mixin-neoforge-0.6.4.jar` (28507 B) with the
       canonical 28550 B copy read from `create-enchantment-industry-2.5.4b.jar` (preserving entry
       compression type; if STORED, preserving exact size and CRC32).
     - Align `META-INF/jarjar/metadata.json` group `com.github.Fallen-Breath.conditional-mixin` ->
       `me.fallenbreath` so NeoForge `JarSelector` deduplicates the `ContainedJarIdentifier`.
  8. Cucumber-Suite-26.4.jar
     - ASM: guard `com.blakebr0.ironjetpacks.registry.Jetpack.lambda$getCraftingMaterial$0` so a
       bound empty `HolderSet` leaves `craftingMaterial == null`.
     - ASM: add `@Inject(method = "finalizeRecipeLoading(Lnet/minecraft/world/flag/FeatureFlagSet;)V",
       at = @At("HEAD"))` `oalgo$pruneEmptyIronJetpacks` to `com.blakebr0.cucumber.mixin.RecipeManagerMixin`
       to prune `ironjetpacks:*` non-special recipes whose `placementInfo().isImpossibleToPlace()` is
       true once tags are bound (needed because `RecipeManager.<init>` runs before `PendingTags.apply()`,
       so `MappedRegistry.prepareTagReload` supplies an unbound `HolderSet$Named` for `c:ingots/invar`).
  9. MekaWeapons-26.4-4.4.jar
     - Move `data/mekaweapons/data_maps/item/supported_modules.json` ->
       `data/mekanism/data_maps/item/supported_modules.json` (and prune empty old directories).
 10. MoreMekanismProcessing-26.4-6.8.jar
     - Remove removed-in-Mekanism-26.4 `data/mekanism/data_maps/mekanism/chemical/chemical_solid_tag.json`
       (and prune empty old directories).
 11. Applied-Mekanistics-1.6.0+26.4.jar
     - Add 11 missing `assets/appmek/models/item/<id>.json` and `assets/appmek/items/<id>.json`
       backed by existing `assets/appmek/textures/item/<id>.png`.
 12. L_Enders_Cataclysm-26.4-3.33.jar
     - Register empty `{"sounds": []}` entries for unused `lacerton_ambient`, `lacerton_hurt`,
       `lacerton_death` in `assets/cataclysm/sounds.json`.
 13. pneumaticcraft-repressurized-8.2.25+mc26.4.jar
     - ASM: reuse a single `EntityDataProvider` instance in `WailaRegistration.register` (and a
       single `EntityComponentProvider` instance in `WailaRegistration.registerClient`) across both
       `LivingEntity` and `AbstractSemiblockEntity` registrations.
     - ASM: downgrade `Log.warning` -> `Log.debug` in `CompressorUpgradeCrafting.assemble(CraftingInput)`
       when `getMainItem(input) == -1` (keeps `return ItemStack.EMPTY` unchanged; silences 4
       login-time recipe-probe WARNs while preserving diagnostic output in `debug.log`).
 14. railways-0.3.0-beta.2+neoforge-mc26.4-local.jar
     - ASM: add `oalgo$registerIfAbsent` helper to `RailwaysClientImpl` and guard all 14 3-arg
       `RegisterEvent.register(ResourceKey, Identifier, Supplier)` calls in
       `onClientRegistryRegister` (11 `BLOCK_ENTITY_RENDERER` incl. `PALETTES_SLIDING_DOOR` +
       3 `ENTITY_RENDERER`; keeps `PARTICLE_PROVIDER` untouched) with `!registry.containsKey(id)`.
     - ASM: patch `CRFluids.<clinit>` texture literals `"fluid/paint_still"` ->
       `"fluid/paint_still/white"` and `"fluid/paint_flow"` -> `"fluid/paint_flow/white"`
       (verified private & unused outside `CRFluids`, so Registrate `FluidBuilder` uses valid sprites).
     - ASM: add/upgrade `@SubscribeEvent(priority = EventPriority.LOWEST)` `onRegisterFluidModels`
       on `ClientEventsForge$ModBusEvents` wrapped in `try/catch (IllegalStateException)` as a
       safe fallback if Registrate's `FluidBuilder` already registered `railways:paint`.
     - Top-left transparent RGBA pad 3 masked non-16 block sprites (`semaphore_lamp_{red,white,yellow}.png`,
       8x8->16x16) and scale their `#5` face UVs by 8/16 = 0.5 in
       `assets/railways/models/block/semaphore/{red,white,yellow}_lamp.json`.
 15. Xaero-Suite-26.4.jar
     - Remove missing `"refmap": "xaerolib.refmap.json"` from `xaerolib.mixins.json` inside nested
       `META-INF/jarjar/xaerolib-neoforge-26.4-1.8.12.jar` (preserving outer entry compression).
 16. Incendium_26.3_v5.5.4+26.3.jar
     - Convert inline `"gameplay/natural_mob_spawns": {...}` ->
       `"minecraft:gameplay/natural_mob_spawns": {"argument": {...}, "modifier": "overlay"}`
       across all 13 biome JSONs (8 custom + 5 vanilla Nether overrides) to match MC 26.4 &
       NeoForge `ModifiableBiomeInfo$BiomeInfo$Builder` (preserving all M1 worldgen edits).

Usage:
    python port/tools/patch_swarm_polish_26_4.py --check [mods_dir] [--asm-dir <dir>]
    python port/tools/patch_swarm_polish_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

DETERMINISTIC_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

# Strict ownership list — ONLY these 16 jars may ever be modified.
OWNED_JARS = {
    "Titanium-Suite-26.4.jar",
    "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar",
    "irons_spellbooks-26.4-3.16.4.jar",
    "Powah-26.4.0-alpha.jar",
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
    "deep_aether-26.4-1.1.5.1.jar",
    "particle_core-0.3.3+26.4+neoforge.jar",
    "Cucumber-Suite-26.4.jar",
    "MekaWeapons-26.4-4.4.jar",
    "MoreMekanismProcessing-26.4-6.8.jar",
    "Applied-Mekanistics-1.6.0+26.4.jar",
    "L_Enders_Cataclysm-26.4-3.33.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
    "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
    "Xaero-Suite-26.4.jar",
    "Incendium_26.3_v5.5.4+26.3.jar",
}

CEI_CANONICAL_JAR = "create-enchantment-industry-2.5.4b.jar"
CONDITIONAL_MIXIN_ENTRY = "META-INF/jarjar/conditional-mixin-neoforge-0.6.4.jar"
CONDITIONAL_MIXIN_EXPECTED_SIZE = 28550
CONDITIONAL_MIXIN_EXPECTED_SHA256_PREFIX = "0ae7b346d87879e8"

APPMEK_MISSING_ITEMS = (
    "chemical_cell_housing",
    "chemical_storage_cell_1k",
    "chemical_storage_cell_4k",
    "chemical_storage_cell_16k",
    "chemical_storage_cell_64k",
    "chemical_storage_cell_256k",
    "portable_chemical_cell_1k",
    "portable_chemical_cell_4k",
    "portable_chemical_cell_16k",
    "portable_chemical_cell_64k",
    "portable_chemical_cell_256k",
)

JAVA_ASM_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public class SwarmPolishAsmPatcher {
    private static final String JETPACK_LAMBDA = "lambda$getCraftingMaterial$0";
    private static final String JETPACK_LAMBDA_DESC = "(Lnet/minecraft/core/HolderSet$Named;)V";

    private static final String ENTITY_DATA_PROVIDER =
            "me/desht/pneumaticcraft/common/thirdparty/waila/EntityDataProvider";
    private static final String ENTITY_COMP_PROVIDER =
            "me/desht/pneumaticcraft/common/thirdparty/waila/EntityComponentProvider";

    private static final String RAILWAYS_METHOD = "onRegisterFluidModels";
    private static final String RAILWAYS_METHOD_DESC =
            "(Lnet/neoforged/neoforge/client/event/RegisterFluidModelsEvent;)V";

    public static void main(String[] args) throws Exception {
        if (args.length < 3 || args.length % 2 == 0) {
            System.err.println("Usage: SwarmPolishAsmPatcher <--check|--apply> <kind> <classFile> [...]");
            System.exit(2);
        }
        boolean checkOnly = "--check".equals(args[0]);
        int needed = 0;
        for (int i = 1; i < args.length; i += 2) {
            String kind = args[i];
            Path clsPath = Paths.get(args[i + 1]);
            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, 0);

            String detail;
            switch (kind) {
                case "jetpack":
                    detail = patchJetpack(cn);
                    break;
                case "cucumber_recipe_mgr":
                    detail = patchCucumberRecipeManagerMixin(cn);
                    break;
                case "pnc_waila":
                    detail = patchPncWaila(cn);
                    break;
                case "pnc_compressor":
                    detail = patchPncCompressorUpgrade(cn);
                    break;
                case "railways_fluid":
                    detail = patchRailwaysFluid(cn);
                    break;
                case "railways_client_reg":
                    detail = patchRailwaysClientRegistry(cn);
                    break;
                case "railways_crfluids":
                    detail = patchRailwaysCrFluids(cn);
                    break;
                default:
                    throw new IllegalArgumentException("Unknown kind: " + kind);
            }

            if (detail == null) {
                System.out.println("ASM_OK " + kind);
                continue;
            }
            needed++;
            if (checkOnly) {
                System.out.println("ASM_NEEDED " + kind + ": " + detail);
                continue;
            }

            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();

            // Structural bytecode validation (no external classpath required)
            ClassReader verifyReader = new ClassReader(out);
            verifyReader.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

            Files.write(clsPath, out);
            System.out.println("ASM_PATCHED " + kind + ": " + detail);
        }
        if (checkOnly && needed > 0) {
            System.exit(10);
        }
    }

    private static String patchJetpack(ClassNode cn) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (JETPACK_LAMBDA.equals(mn.name) && JETPACK_LAMBDA_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing " + JETPACK_LAMBDA + JETPACK_LAMBDA_DESC);
        }
        for (AbstractInsnNode insn : target.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "net/minecraft/core/HolderSet".equals(mi.owner)
                    && "isBound".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                return null; // already patched
            }
        }
        LabelNode proceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/HolderSet", "isBound", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/HolderSet", "size", "()I", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(proceed);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        target.instructions.insert(guard);
        return "added isBound() && size() == 0 early-return guard in " + JETPACK_LAMBDA;
    }

    private static String patchCucumberRecipeManagerMixin(ClassNode cn) {
        String owner = "com/blakebr0/cucumber/mixin/RecipeManagerMixin";
        String methodName = "oalgo$pruneEmptyIronJetpacks";
        String methodDesc = "(Lnet/minecraft/world/flag/FeatureFlagSet;"
                + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        for (MethodNode mn : cn.methods) {
            if (methodName.equals(mn.name) && methodDesc.equals(mn.desc)) {
                return null; // already patched
            }
        }
        // Verify @Shadow fields exist
        boolean hasRecipes = false;
        boolean hasLearnable = false;
        for (FieldNode fn : cn.fields) {
            if ("recipes".equals(fn.name)
                    && "Lnet/minecraft/world/item/crafting/RecipeMap;".equals(fn.desc)) {
                hasRecipes = true;
            } else if ("learnableRecipes".equals(fn.name)
                    && "Ljava/util/Collection;".equals(fn.desc)) {
                hasLearnable = true;
            }
        }
        if (!hasRecipes || !hasLearnable) {
            throw new IllegalStateException("Unexpected RecipeManagerMixin shadow fields");
        }

        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, methodName, methodDesc, null, null);
        AnnotationVisitor inj = mn.visitAnnotation("Lorg/spongepowered/asm/mixin/injection/Inject;", true);
        AnnotationVisitor methArr = inj.visitArray("method");
        methArr.visit(null, "finalizeRecipeLoading(Lnet/minecraft/world/flag/FeatureFlagSet;)V");
        methArr.visitEnd();
        AnnotationVisitor atArr = inj.visitArray("at");
        AnnotationVisitor at = atArr.visitAnnotation(null, "Lorg/spongepowered/asm/mixin/injection/At;");
        at.visit("value", "HEAD");
        at.visitEnd();
        atArr.visitEnd();
        inj.visitEnd();

        Label loop = new Label();
        Label keep = new Label();
        Label done = new Label();
        Label ret = new Label();

        mn.visitCode();
        // kept (slot 3) = new ArrayList<>(), keptLearnable (slot 4) = new ArrayList<>()
        mn.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
        mn.visitInsn(Opcodes.DUP);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mn.visitVarInsn(Opcodes.ASTORE, 3);

        mn.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
        mn.visitInsn(Opcodes.DUP);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mn.visitVarInsn(Opcodes.ASTORE, 4);

        // it (slot 5) = this.recipes.values().iterator()
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, owner, "recipes",
                "Lnet/minecraft/world/item/crafting/RecipeMap;");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap",
                "values", "()Ljava/util/Collection;", false);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Collection",
                "iterator", "()Ljava/util/Iterator;", true);
        mn.visitVarInsn(Opcodes.ASTORE, 5);

        mn.visitLabel(loop);
        mn.visitFrame(Opcodes.F_APPEND, 3,
                new Object[]{"java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"},
                0, null);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mn.visitJumpInsn(Opcodes.IFEQ, done);

        // holder (slot 6), recipe (slot 7)
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator",
                "next", "()Ljava/lang/Object;", true);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder");
        mn.visitVarInsn(Opcodes.ASTORE, 6);

        mn.visitVarInsn(Opcodes.ALOAD, 6);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder",
                "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 7);

        // if ("ironjetpacks".equals(holder.id().identifier().getNamespace())
        //     && !recipe.isSpecial() && recipe.placementInfo().isImpossibleToPlace()) continue;
        mn.visitLdcInsn("ironjetpacks");
        mn.visitVarInsn(Opcodes.ALOAD, 6);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder",
                "id", "()Lnet/minecraft/resources/ResourceKey;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey",
                "identifier", "()Lnet/minecraft/resources/Identifier;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
                "getNamespace", "()Ljava/lang/String;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String",
                "equals", "(Ljava/lang/Object;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, keep);

        mn.visitVarInsn(Opcodes.ALOAD, 7);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/Recipe",
                "isSpecial", "()Z", true);
        mn.visitJumpInsn(Opcodes.IFNE, keep);

        mn.visitVarInsn(Opcodes.ALOAD, 7);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/Recipe",
                "placementInfo", "()Lnet/minecraft/world/item/crafting/PlacementInfo;", true);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/PlacementInfo",
                "isImpossibleToPlace", "()Z", false);
        mn.visitJumpInsn(Opcodes.IFNE, loop);

        mn.visitLabel(keep);
        mn.visitFrame(Opcodes.F_APPEND, 2,
                new Object[]{"net/minecraft/world/item/crafting/RecipeHolder",
                        "net/minecraft/world/item/crafting/Recipe"},
                0, null);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 6);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList",
                "add", "(Ljava/lang/Object;)Z", false);
        mn.visitInsn(Opcodes.POP);

        mn.visitVarInsn(Opcodes.ALOAD, 7);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/Recipe",
                "isSpecial", "()Z", true);
        mn.visitJumpInsn(Opcodes.IFNE, loop);

        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitVarInsn(Opcodes.ALOAD, 6);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList",
                "add", "(Ljava/lang/Object;)Z", false);
        mn.visitInsn(Opcodes.POP);
        mn.visitJumpInsn(Opcodes.GOTO, loop);

        mn.visitLabel(done);
        mn.visitFrame(Opcodes.F_CHOP, 2, null, 0, null);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, owner, "recipes",
                "Lnet/minecraft/world/item/crafting/RecipeMap;");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap",
                "values", "()Ljava/util/Collection;", false);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true);
        mn.visitJumpInsn(Opcodes.IF_ICMPEQ, ret);

        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/world/item/crafting/RecipeMap",
                "createClient", "(Ljava/util/List;)Lnet/minecraft/world/item/crafting/RecipeMap;", false);
        mn.visitFieldInsn(Opcodes.PUTFIELD, owner, "recipes",
                "Lnet/minecraft/world/item/crafting/RecipeMap;");

        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Collections",
                "unmodifiableList", "(Ljava/util/List;)Ljava/util/List;", false);
        mn.visitFieldInsn(Opcodes.PUTFIELD, owner, "learnableRecipes",
                "Ljava/util/Collection;");

        mn.visitLabel(ret);
        mn.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(0, 0);
        mn.visitEnd();
        cn.methods.add(mn);
        return "added @Inject(finalizeRecipeLoading HEAD) oalgo$pruneEmptyIronJetpacks";
    }

    private static String patchPncWaila(ClassNode cn) {
        List<String> changes = new ArrayList<>();
        for (MethodNode mn : cn.methods) {
            if ("register".equals(mn.name)
                    && "(Lsnownee/jade/api/IWailaCommonRegistration;)V".equals(mn.desc)) {
                if (dedupNewPair(mn, ENTITY_DATA_PROVIDER)) {
                    changes.add("register/EntityDataProvider");
                }
            } else if ("registerClient".equals(mn.name)
                    && "(Lsnownee/jade/api/IWailaClientRegistration;)V".equals(mn.desc)) {
                if (dedupNewPair(mn, ENTITY_COMP_PROVIDER)) {
                    changes.add("registerClient/EntityComponentProvider");
                }
            }
        }
        return changes.isEmpty() ? null : "deduplicated " + String.join(", ", changes);
    }

    private static String patchPncCompressorUpgrade(ClassNode cn) {
        String logOwner = "me/desht/pneumaticcraft/lib/Log";
        String logDesc = "(Ljava/lang/String;[Ljava/lang/Object;)V";
        MethodNode assemble = null;
        for (MethodNode mn : cn.methods) {
            if ("assemble".equals(mn.name)
                    && "(Lnet/minecraft/world/item/crafting/CraftingInput;)Lnet/minecraft/world/item/ItemStack;".equals(mn.desc)) {
                assemble = mn;
                break;
            }
        }
        if (assemble == null) {
            throw new IllegalStateException("Missing CompressorUpgradeCrafting.assemble(CraftingInput)");
        }
        int warned = 0;
        int debugged = 0;
        for (AbstractInsnNode insn : assemble.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && logOwner.equals(mi.owner)
                    && logDesc.equals(mi.desc)) {
                if ("warning".equals(mi.name)) {
                    mi.name = "debug";
                    warned++;
                } else if ("debug".equals(mi.name)) {
                    debugged++;
                }
            }
        }
        if (warned == 0 && debugged == 1) {
            return null; // already patched
        }
        if (warned == 1 && debugged == 0) {
            return "downgraded Log.warning -> Log.debug in assemble(CraftingInput) (kept return ItemStack.EMPTY)";
        }
        throw new IllegalStateException("Unexpected Log calls in CompressorUpgradeCrafting.assemble: warned="
                + warned + ", debugged=" + debugged);
    }

    private static boolean dedupNewPair(MethodNode mn, String internalName) {
        List<TypeInsnNode> news = new ArrayList<>();
        int maxVar = 1;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && internalName.equals(ti.desc)) {
                news.add(ti);
            } else if (insn instanceof VarInsnNode vi) {
                int top = vi.var + ((vi.getOpcode() == Opcodes.LLOAD || vi.getOpcode() == Opcodes.DLOAD
                        || vi.getOpcode() == Opcodes.LSTORE || vi.getOpcode() == Opcodes.DSTORE) ? 1 : 0);
                if (top > maxVar) maxVar = top;
            }
        }
        if (news.size() == 1) {
            return false; // already deduplicated
        }
        if (news.size() != 2) {
            throw new IllegalStateException("Expected 1 or 2 NEW " + internalName + " in " + mn.name
                    + ", found " + news.size());
        }
        int slot = maxVar + 1;

        TypeInsnNode first = news.get(0);
        AbstractInsnNode firstDup = nextReal(first);
        AbstractInsnNode firstInit = nextReal(firstDup);
        if (!isDupInit(firstDup, firstInit, internalName)) {
            throw new IllegalStateException("Unexpected first NEW sequence for " + internalName);
        }

        TypeInsnNode second = news.get(1);
        AbstractInsnNode secondDup = nextReal(second);
        AbstractInsnNode secondInit = nextReal(secondDup);
        if (!isDupInit(secondDup, secondInit, internalName)) {
            throw new IllegalStateException("Unexpected second NEW sequence for " + internalName);
        }

        InsnList store = new InsnList();
        store.add(new InsnNode(Opcodes.DUP));
        store.add(new VarInsnNode(Opcodes.ASTORE, slot));
        mn.instructions.insert(firstInit, store);

        mn.instructions.insertBefore(second, new VarInsnNode(Opcodes.ALOAD, slot));
        mn.instructions.remove(second);
        mn.instructions.remove(secondDup);
        mn.instructions.remove(secondInit);
        return true;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = (n == null) ? null : n.getNext();
        while (cur != null && cur.getOpcode() == -1) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static boolean isDupInit(AbstractInsnNode dup, AbstractInsnNode init, String owner) {
        return dup != null && dup.getOpcode() == Opcodes.DUP
                && init instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && owner.equals(mi.owner)
                && "<init>".equals(mi.name)
                && "()V".equals(mi.desc);
    }

    private static boolean isSubscribeEventLowest(MethodNode mn) {
        if (mn.visibleAnnotations == null) return false;
        for (AnnotationNode an : mn.visibleAnnotations) {
            if ("Lnet/neoforged/bus/api/SubscribeEvent;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("priority".equals(an.values.get(i)) && an.values.get(i + 1) instanceof String[] ev) {
                        if (ev.length == 2
                                && "Lnet/neoforged/bus/api/EventPriority;".equals(ev[0])
                                && "LOWEST".equals(ev[1])) {
                            return true;
                        }
                    }
                }
            }
        }
        return false;
    }

    private static boolean catchesIllegalState(MethodNode mn) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if ("java/lang/IllegalStateException".equals(tcb.type)) {
                return true;
            }
        }
        return false;
    }

    private static String patchRailwaysFluid(ClassNode cn) {
        MethodNode existing = null;
        for (MethodNode mn : cn.methods) {
            if (RAILWAYS_METHOD.equals(mn.name) && RAILWAYS_METHOD_DESC.equals(mn.desc)) {
                existing = mn;
                break;
            }
        }
        if (existing != null && isSubscribeEventLowest(existing) && catchesIllegalState(existing)) {
            return null; // already upgraded
        }
        boolean upgraded = existing != null;
        if (existing != null) {
            cn.methods.remove(existing);
        }
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                RAILWAYS_METHOD,
                RAILWAYS_METHOD_DESC,
                null,
                null);
        AnnotationVisitor av = mn.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true);
        av.visitEnum("priority", "Lnet/neoforged/bus/api/EventPriority;", "LOWEST");
        av.visitEnd();

        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label handler = new Label();
        Label done = new Label();
        mn.visitTryCatchBlock(tryStart, tryEnd, handler, "java/lang/IllegalStateException");

        mn.visitCode();
        mn.visitLabel(tryStart);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC,
                "com/railwayteam/railways/registry/CRFluids",
                "paintSource",
                "()Lnet/minecraft/world/level/material/Fluid;",
                false);
        mn.visitTypeInsn(Opcodes.NEW, "net/minecraft/client/renderer/block/FluidModel$Unbaked");
        mn.visitInsn(Opcodes.DUP);

        mn.visitTypeInsn(Opcodes.NEW, "net/minecraft/client/resources/model/sprite/Material");
        mn.visitInsn(Opcodes.DUP);
        mn.visitLdcInsn("fluid/paint_still/white");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC,
                "com/railwayteam/railways/Railways",
                "asResource",
                "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;",
                false);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL,
                "net/minecraft/client/resources/model/sprite/Material",
                "<init>",
                "(Lnet/minecraft/resources/Identifier;)V",
                false);

        mn.visitTypeInsn(Opcodes.NEW, "net/minecraft/client/resources/model/sprite/Material");
        mn.visitInsn(Opcodes.DUP);
        mn.visitLdcInsn("fluid/paint_flow/white");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC,
                "com/railwayteam/railways/Railways",
                "asResource",
                "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;",
                false);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL,
                "net/minecraft/client/resources/model/sprite/Material",
                "<init>",
                "(Lnet/minecraft/resources/Identifier;)V",
                false);

        mn.visitInsn(Opcodes.ACONST_NULL);
        mn.visitInsn(Opcodes.ICONST_M1);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC,
                "net/neoforged/neoforge/client/fluid/FluidTintSources",
                "constant",
                "(I)Lnet/neoforged/neoforge/client/fluid/FluidTintSource;",
                false);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL,
                "net/minecraft/client/renderer/block/FluidModel$Unbaked",
                "<init>",
                "(Lnet/minecraft/client/resources/model/sprite/Material;"
                        + "Lnet/minecraft/client/resources/model/sprite/Material;"
                        + "Lnet/minecraft/client/resources/model/sprite/Material;"
                        + "Lnet/neoforged/neoforge/client/fluid/FluidTintSource;)V",
                false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent",
                "register",
                "(Lnet/minecraft/world/level/material/Fluid;"
                        + "Lnet/minecraft/client/renderer/block/FluidModel$Unbaked;)V",
                false);
        mn.visitLabel(tryEnd);
        mn.visitJumpInsn(Opcodes.GOTO, done);

        mn.visitLabel(handler);
        mn.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"});
        mn.visitInsn(Opcodes.POP);

        mn.visitLabel(done);
        mn.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(0, 0);
        mn.visitEnd();
        cn.methods.add(mn);
        return (upgraded ? "upgraded" : "added")
                + " @SubscribeEvent(LOWEST) onRegisterFluidModels with try/catch (IllegalStateException)";
    }

    private static String patchRailwaysClientRegistry(ClassNode cn) {
        String owner = "com/railwayteam/railways/neoforge/RailwaysClientImpl";
        String helperName = "oalgo$registerIfAbsent";
        String helperDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent;"
                + "Lnet/minecraft/resources/ResourceKey;"
                + "Lnet/minecraft/resources/Identifier;"
                + "Ljava/util/function/Supplier;)V";
        String targetDesc = "(Lnet/minecraft/resources/ResourceKey;"
                + "Lnet/minecraft/resources/Identifier;"
                + "Ljava/util/function/Supplier;)V";

        MethodNode target = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("onClientRegistryRegister".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/registries/RegisterEvent;)V".equals(mn.desc)) {
                target = mn;
            } else if (helperName.equals(mn.name) && helperDesc.equals(mn.desc)) {
                hasHelper = true;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing RailwaysClientImpl.onClientRegistryRegister");
        }

        int unguarded = 0;
        int guarded = 0;
        for (AbstractInsnNode insn : target.instructions) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "net/neoforged/neoforge/registries/RegisterEvent".equals(mi.owner)
                        && "register".equals(mi.name)
                        && targetDesc.equals(mi.desc)) {
                    unguarded++;
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = owner;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && owner.equals(mi.owner)
                        && helperName.equals(mi.name)
                        && helperDesc.equals(mi.desc)) {
                    guarded++;
                }
            }
        }
        if (unguarded == 0 && guarded == 14 && hasHelper) {
            return null; // already patched
        }
        if (unguarded + guarded != 14) {
            throw new IllegalStateException("Expected 14 3-arg RegisterEvent.register calls in "
                    + "RailwaysClientImpl.onClientRegistryRegister, found " + (unguarded + guarded));
        }
        if (!hasHelper) {
            MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    helperName,
                    helperDesc,
                    null,
                    null);
            Label doReg = new Label();
            h.visitCode();
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL,
                    "net/neoforged/neoforge/registries/RegisterEvent",
                    "getRegistry",
                    "()Lnet/minecraft/core/Registry;",
                    false);
            h.visitVarInsn(Opcodes.ASTORE, 4);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitJumpInsn(Opcodes.IFNULL, doReg);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitMethodInsn(Opcodes.INVOKEINTERFACE,
                    "net/minecraft/core/Registry",
                    "containsKey",
                    "(Lnet/minecraft/resources/Identifier;)Z",
                    true);
            h.visitJumpInsn(Opcodes.IFEQ, doReg);
            h.visitInsn(Opcodes.RETURN);
            h.visitLabel(doReg);
            h.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/core/Registry"}, 0, null);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitVarInsn(Opcodes.ALOAD, 3);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL,
                    "net/neoforged/neoforge/registries/RegisterEvent",
                    "register",
                    targetDesc,
                    false);
            h.visitInsn(Opcodes.RETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
            cn.methods.add(h);
        }
        return "guarded " + unguarded + "/14 RegisterEvent.register calls via oalgo$registerIfAbsent (!containsKey)";
    }

    private static String patchRailwaysCrFluids(ClassNode cn) {
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            throw new IllegalStateException("Missing CRFluids.<clinit>");
        }
        boolean stillOk = false;
        boolean flowOk = false;
        List<String> changed = new ArrayList<>();
        for (AbstractInsnNode insn : clinit.instructions) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if ("fluid/paint_still".equals(s)) {
                    ldc.cst = "fluid/paint_still/white";
                    changed.add("fluid/paint_still->/white");
                    stillOk = true;
                } else if ("fluid/paint_flow".equals(s)) {
                    ldc.cst = "fluid/paint_flow/white";
                    changed.add("fluid/paint_flow->/white");
                    flowOk = true;
                } else if ("fluid/paint_still/white".equals(s)) {
                    stillOk = true;
                } else if ("fluid/paint_flow/white".equals(s)) {
                    flowOk = true;
                }
            }
        }
        if (!stillOk || !flowOk) {
            throw new IllegalStateException("Unexpected CRFluids.<clinit> texture literals (stillOk="
                    + stillOk + ", flowOk=" + flowOk + ")");
        }
        return changed.isEmpty() ? null : String.join(", ", changed);
    }
}
"""


def rewrite_zip_in_memory(
    raw_zip: bytes,
    replacements: dict[str, bytes],
    additions: dict[str, bytes] | None = None,
    removals: set[str] | None = None,
) -> bytes:
    """Return rewritten zip bytes preserving original compression types."""
    additions = additions or {}
    removals = removals or set()
    buf = io.BytesIO()
    seen: set[str] = set()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        for zi in zin.infolist():
            name = zi.filename
            if name in removals or name in seen:
                continue
            seen.add(name)
            if name in replacements:
                data = replacements[name]
                new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                new_zi.compress_type = zi.compress_type
                new_zi.external_attr = zi.external_attr
                new_zi.create_system = zi.create_system
                write_zip_entry(zout, new_zi, data)
            else:
                write_zip_entry(zout, zi, zin.read(zi))
        for name in sorted(additions):
            if name in seen or name in removals:
                continue
            data = additions[name]
            new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
            new_zi.compress_type = zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
            write_zip_entry(zout, new_zi, data)
    return buf.getvalue()


def rewrite_jar_atomic(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes] | None = None,
    removals: set[str] | None = None,
) -> None:
    """Atomically rewrite an owned jar, preserving compression types (incl. STORED size/CRC)."""
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    additions = additions or {}
    removals = removals or set()
    if not replacements and not additions and not removals:
        return

    tmp_path = jar_path.with_name(jar_path.name + ".swarm_polish.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in removals or name in seen:
                    continue
                seen.add(name)
                if name in replacements:
                    data = replacements[name]
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, data)
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
            for name in sorted(additions):
                if name in seen or name in removals:
                    continue
                data = additions[name]
                new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                new_zi.compress_type = zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
                write_zip_entry(zout, new_zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def dump_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def validate_mcmeta_safe(obj: dict[str, Any], total_frames: int, label: str) -> None:
    """Enforce MC 26.4 Vulkan safety invariants: never empty frames[] or -1 width/height."""
    anim = obj.get("animation")
    if not isinstance(anim, dict):
        raise ValueError(f"{label}: missing animation object")
    for dim_key in ("width", "height"):
        if dim_key in anim and (not isinstance(anim[dim_key], int) or anim[dim_key] <= 0):
            raise ValueError(f"{label}: invalid {dim_key}={anim[dim_key]!r}")
    if "frames" in anim:
        frames = anim["frames"]
        if not isinstance(frames, list) or len(frames) == 0:
            raise ValueError(f"{label}: frames must be a non-empty list")
        used: set[int] = set()
        for entry in frames:
            idx = entry["index"] if isinstance(entry, dict) else entry
            if not isinstance(idx, int) or idx < 0 or idx >= total_frames:
                raise ValueError(f"{label}: frame index {idx!r} out of range 0..{total_frames - 1}")
            used.add(idx)
        if used != set(range(total_frames)):
            raise ValueError(f"{label}: frame coverage mismatch used={sorted(used)} total={total_frames}")


def plan_sprite_fix(
    zf: zipfile.ZipFile,
    png_entry: str,
    *,
    fix_frame_time: bool = False,
) -> tuple[dict[str, bytes], list[str]]:
    """Strip unused animation frames from a PNG strip and remap its .mcmeta safely."""
    mcmeta_entry = png_entry + ".mcmeta"
    png_bytes = zf.read(png_entry)
    mcmeta_bytes = zf.read(mcmeta_entry)
    mcmeta = json.loads(mcmeta_bytes.decode("utf-8"))
    anim = mcmeta.get("animation")
    if not isinstance(anim, dict):
        raise ValueError(f"{mcmeta_entry}: missing animation block")

    im = Image.open(io.BytesIO(png_bytes))
    w, h = im.size
    frame_w = anim.get("width", w)
    frame_h = anim.get("height", frame_w)
    if not isinstance(frame_w, int) or not isinstance(frame_h, int) or frame_w <= 0 or frame_h <= 0:
        raise ValueError(f"{mcmeta_entry}: invalid frame dimensions {frame_w}x{frame_h}")
    if w != frame_w or h % frame_h != 0:
        raise ValueError(f"{png_entry}: unsupported strip geometry {w}x{h} for frame {frame_w}x{frame_h}")

    total = h // frame_h
    frames = anim.get("frames")
    if not isinstance(frames, list) or len(frames) == 0:
        raise ValueError(f"{mcmeta_entry}: expected non-empty animation.frames list")

    used_set: set[int] = set()
    for item in frames:
        idx = item["index"] if isinstance(item, dict) else item
        if not isinstance(idx, int) or idx < 0 or idx >= total:
            raise ValueError(f"{mcmeta_entry}: frame index {idx!r} out of range 0..{total - 1}")
        used_set.add(idx)

    used = sorted(used_set)
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    mcmeta_changed = False
    new_total = total

    if used != list(range(total)):
        rgba = im.convert("RGBA")
        out_h = frame_h * len(used)
        out_im = Image.new("RGBA", (frame_w, out_h))
        for new_i, old_i in enumerate(used):
            tile = rgba.crop((0, old_i * frame_h, frame_w, (old_i + 1) * frame_h))
            out_im.paste(tile, (0, new_i * frame_h))
        out_buf = io.BytesIO()
        out_im.save(out_buf, format="PNG", optimize=True)
        replacements[png_entry] = out_buf.getvalue()
        new_total = len(used)
        remap = {old_i: new_i for new_i, old_i in enumerate(used)}
        if any(k != v for k, v in remap.items()):
            new_frames = []
            for item in frames:
                if isinstance(item, dict):
                    copied = dict(item)
                    copied["index"] = remap[copied["index"]]
                    new_frames.append(copied)
                else:
                    new_frames.append(remap[item])
            anim["frames"] = new_frames
            mcmeta_changed = True
            notes.append(f"{png_entry} {w}x{h}->{frame_w}x{out_h} (remapped {len(used)}/{total} frames)")
        else:
            notes.append(f"{png_entry} {w}x{h}->{frame_w}x{out_h} (cropped {total - len(used)} trailing frames)")

    if fix_frame_time and "frame_time" in anim:
        val = anim.pop("frame_time")
        if "frametime" not in anim:
            anim["frametime"] = val
        mcmeta_changed = True
        notes.append(f"{mcmeta_entry} renamed frame_time->frametime ({val})")

    validate_mcmeta_safe(mcmeta, new_total, mcmeta_entry)
    if mcmeta_changed:
        replacements[mcmeta_entry] = dump_json_bytes(mcmeta)
    return replacements, notes


def plan_sprite_pad(
    zf: zipfile.ZipFile,
    png_entry: str,
    orig_size: tuple[int, int],
    target_size: tuple[int, int],
) -> tuple[dict[str, bytes], list[str]]:
    """Top-left transparent RGBA pad a static non-multiple-of-16 block sprite."""
    if (png_entry + ".mcmeta") in zf.namelist():
        raise ValueError(f"{png_entry}: unexpected .mcmeta on static pad target")
    im = Image.open(io.BytesIO(zf.read(png_entry)))
    if im.size == target_size:
        return {}, []
    if im.size != orig_size:
        raise ValueError(f"{png_entry}: expected {orig_size} or {target_size}, got {im.size}")
    rgba = im.convert("RGBA")
    canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
    canvas.paste(rgba, (0, 0))
    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    return (
        {png_entry: buf.getvalue()},
        [f"{png_entry} {orig_size[0]}x{orig_size[1]}->{target_size[0]}x{target_size[1]} (top-left RGBA pad)"],
    )


def _uv_eq(a: list[Any], b: tuple[float, float, float, float]) -> bool:
    return (
        isinstance(a, list)
        and len(a) == 4
        and all(isinstance(x, (int, float)) and abs(float(x) - y) < 1e-9 for x, y in zip(a, b))
    )


def _fmt_num(x: float) -> int | float:
    return int(round(x)) if abs(x - round(x)) < 1e-9 else x


def plan_model_uv_remap(
    zf: zipfile.ZipFile,
    model_entry: str,
    expected_textures: dict[str, str],
    face_uv_pairs: list[tuple[tuple[float, float, float, float], tuple[float, float, float, float]]],
) -> tuple[dict[str, bytes], list[str]]:
    """Scale UVs strictly on faces referencing expected_textures via explicit old->new pairs."""
    obj = json.loads(zf.read(model_entry).decode("utf-8"))
    textures = obj.get("textures", {})
    for k, expected_tex in expected_textures.items():
        if textures.get(k) != expected_tex:
            raise ValueError(f"{model_entry}: expected textures[{k!r}]={expected_tex!r}, got {textures.get(k)!r}")
    target_refs = {f"#{k}" for k in expected_textures}
    changed_faces = 0
    matched_faces = 0
    for el in obj.get("elements", []):
        for face in el.get("faces", {}).values():
            if face.get("texture") not in target_refs:
                continue
            uv = face.get("uv")
            matched_faces += 1
            if any(_uv_eq(uv, new_uv) for _, new_uv in face_uv_pairs):
                continue
            replaced = False
            for old_uv, new_uv in face_uv_pairs:
                if _uv_eq(uv, old_uv):
                    face["uv"] = [_fmt_num(v) for v in new_uv]
                    changed_faces += 1
                    replaced = True
                    break
            if not replaced:
                raise ValueError(f"{model_entry}: unexpected UV {uv!r} for {face.get('texture')}")
    if matched_faces == 0:
        raise ValueError(f"{model_entry}: no faces matched {target_refs}")
    if changed_faces == 0:
        return {}, []
    return (
        {model_entry: dump_json_bytes(obj)},
        [f"{model_entry}: scaled {changed_faces} face UV(s)"],
    )


def ensure_empty_sound_events(
    zf: zipfile.ZipFile,
    sounds_entry: str,
    event_keys: tuple[str, ...],
) -> tuple[dict[str, bytes], list[str]]:
    data = json.loads(zf.read(sounds_entry).decode("utf-8"))
    added: list[str] = []
    for key in event_keys:
        if key not in data:
            data[key] = {"sounds": []}
            added.append(key)
    if not added:
        return {}, []
    return {sounds_entry: dump_json_bytes(data)}, [f"{sounds_entry}: added empty {added}"]


def find_asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No ASM jars found under {asm_dir}")
    needed_prefixes = ("asm-", "asm-tree-", "asm-util-")
    # Verify core asm jar is present
    names = {Path(j).name for j in jars}
    if not any(n.startswith("asm-9.") or n.startswith("asm-tree-") for n in names):
        raise FileNotFoundError(f"Expected OW2 ASM 9.x jars under {asm_dir}, got {sorted(names)}")
    for pref in needed_prefixes:
        if not any(n.startswith(pref) for n in names):
            raise FileNotFoundError(f"Missing {pref}*.jar under {asm_dir}")
    return os.pathsep.join(jars)


def compile_and_run_asm(
    *,
    apply: bool,
    class_tasks: list[tuple[str, Path]],
    asm_dir: Path,
    java_exe: Path,
    javac_exe: Path,
) -> tuple[list[str], list[str], dict[str, bytes]]:
    """Compile embedded ASM helper with JDK 21 and execute it with Java 25."""
    cp = find_asm_classpath(asm_dir)
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac not found: {javac_exe}")
    if not java_exe.is_file():
        raise FileNotFoundError(f"java not found: {java_exe}")

    with tempfile.TemporaryDirectory(prefix="swarm_polish_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmPolishAsmPatcher.java"
        src.write_text(JAVA_ASM_SRC, encoding="utf-8")
        comp = subprocess.run(
            [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        cmd = [str(java_exe), "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmPolishAsmPatcher"]
        cmd.append("--apply" if apply else "--check")
        for kind, cls_path in class_tasks:
            cmd.extend([kind, str(cls_path)])
        run = subprocess.run(cmd, capture_output=True, text=True)
        if run.returncode not in (0, 10):
            raise RuntimeError(f"ASM patcher failed (rc={run.returncode}):\n{run.stdout}\n{run.stderr}")

        needed: list[str] = []
        patched: list[str] = []
        updated_bytes: dict[str, bytes] = {}
        for line in run.stdout.splitlines():
            if line.startswith("ASM_NEEDED "):
                needed.append(line[len("ASM_NEEDED "):])
            elif line.startswith("ASM_PATCHED "):
                msg = line[len("ASM_PATCHED "):]
                patched.append(msg)
                kind = msg.split(":", 1)[0].strip()
                for k, p in class_tasks:
                    if k == kind:
                        updated_bytes[k] = p.read_bytes()
        return needed, patched, updated_bytes


def empty_parent_dirs(all_names: set[str], removals: set[str], prefixes: tuple[str, ...]) -> set[str]:
    remaining = all_names - removals
    extra: set[str] = set()
    for d in sorted(prefixes, key=len, reverse=True):
        if d in remaining and not any(n != d and n.startswith(d) for n in remaining):
            extra.add(d)
            remaining.remove(d)
    return extra


def process_all(
    mods_dir: Path,
    *,
    apply: bool,
    asm_dir: Path,
    java_exe: Path,
    javac_exe: Path,
) -> tuple[list[str], list[str]]:
    needed_all: list[str] = []
    patched_all: list[str] = []

    def commit(jar_name: str, repl: dict[str, bytes], add: dict[str, bytes], rem: set[str], notes: list[str]) -> None:
        if not notes:
            return
        if apply:
            rewrite_jar_atomic(mods_dir / jar_name, repl, add, rem)
            for n in notes:
                patched_all.append(f"{jar_name}: {n}")
        else:
            for n in notes:
                needed_all.append(f"{jar_name}: {n}")

    # 1. Titanium-Suite-26.4.jar
    jar = "Titanium-Suite-26.4.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        for sp in (
            "assets/industrialforegoing/textures/block/fluids/sludge_still.png",
            "assets/industrialforegoing/textures/block/fluids/ether_gas_still.png",
        ):
            r, n = plan_sprite_fix(zf, sp)
            repl.update(r)
            notes.extend(n)
    commit(jar, repl, {}, set(), notes)

    # 2. enderio-1.0.0.0-port-26.4+51b5c4ad37.jar
    jar = "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = plan_sprite_fix(
            zf, "assets/enderio/textures/block/alloy_smelter_front_active.png"
        )
        for sp in (
            "assets/enderio/textures/block/item_conduit_in.png",
            "assets/enderio/textures/block/item_conduit_out.png",
            "assets/enderio/textures/block/item_conduit_in_out_in.png",
            "assets/enderio/textures/block/item_conduit_in_out_out.png",
        ):
            r, n = plan_sprite_pad(zf, sp, (24, 24), (32, 32))
            repl.update(r)
            notes.extend(n)
        eio_uv = [((0, 0, 16, 16), (0, 0, 12, 12))]
        for m_entry, tex_map in (
            ("assets/enderio/models/block/io/input.json", {"1": "enderio:block/item_conduit_in"}),
            ("assets/enderio/models/block/io/output.json", {"1": "enderio:block/item_conduit_out"}),
            (
                "assets/enderio/models/block/io/in_out.json",
                {
                    "1": "enderio:block/item_conduit_in_out_out",
                    "2": "enderio:block/item_conduit_in_out_in",
                },
            ),
        ):
            r, n = plan_model_uv_remap(zf, m_entry, tex_map, eio_uv)
            repl.update(r)
            notes.extend(n)
    commit(jar, repl, {}, set(), notes)

    # 3. irons_spellbooks-26.4-3.16.4.jar
    jar = "irons_spellbooks-26.4-3.16.4.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        for sp in (
            "assets/irons_spellbooks/textures/item/energized_core_energy.png",
            "assets/irons_spellbooks/textures/item/upgrade_orb_ender.png",
        ):
            r, n = plan_sprite_fix(zf, sp)
            repl.update(r)
            notes.extend(n)

        fj_entry = "assets/irons_spellbooks/models/block/firefly_jar.json"
        fj = json.loads(zf.read(fj_entry).decode("utf-8"))
        if fj.get("parent") in ("minecraft:block/cube_all", "block/cube_all"):
            fj["parent"] = "minecraft:block/block"
            repl[fj_entry] = dump_json_bytes(fj)
            notes.append(f"{fj_entry}: parent cube_all -> minecraft:block/block")

        hb_entry = "assets/irons_spellbooks/models/block/hanging_brazier_off.json"
        hb = json.loads(zf.read(hb_entry).decode("utf-8"))
        hb_tex = hb.get("textures", {})
        if hb_tex.get("2") in ("minecraft:block/chain", "block/chain"):
            hb_tex["2"] = "minecraft:block/iron_chain"
            repl[hb_entry] = dump_json_bytes(hb)
            notes.append(f"{hb_entry}: textures.2 minecraft:block/chain -> minecraft:block/iron_chain")

        co_entry = "assets/irons_spellbooks/models/item/chronicle_open.json"
        co = json.loads(zf.read(co_entry).decode("utf-8"))
        co_tex = co.setdefault("textures", {})
        if "particle" not in co_tex:
            co_tex["particle"] = "#book"
            repl[co_entry] = dump_json_bytes(co)
            notes.append(f"{co_entry}: added textures.particle = #book")

        sr, sn = ensure_empty_sound_events(
            zf,
            "assets/irons_spellbooks/sounds.json",
            ("entity.generic.swing_weird", "entity.dead_king.music.drum_loop"),
        )
        repl.update(sr)
        notes.extend(sn)
    commit(jar, repl, {}, set(), notes)

    # 4. Powah-26.4.0-alpha.jar
    jar = "Powah-26.4.0-alpha.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = plan_sprite_fix(
            zf,
            "assets/powah/textures/item/charged_snowball.png",
            fix_frame_time=True,
        )
    commit(jar, repl, {}, set(), notes)

    # 5. Super Factory Manager (SFM)-MC26.4-4.34.0.jar
    jar = "Super Factory Manager (SFM)-MC26.4-4.34.0.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        names = set(zf.namelist())
        for pp_entry in (
            "assets/sfm/models/block/printing_press.json",
            "pack/classic/assets/sfm/models/block/printing_press.json",
        ):
            if pp_entry not in names:
                continue
            pp = json.loads(zf.read(pp_entry).decode("utf-8"))
            if pp.get("parent") in ("minecraft:block/cube_bottom_top", "block/cube_bottom_top"):
                pp["parent"] = "minecraft:block/block"
                repl[pp_entry] = dump_json_bytes(pp)
                notes.append(f"{pp_entry}: parent cube_bottom_top -> minecraft:block/block")
    commit(jar, repl, {}, set(), notes)

    # 6. deep_aether-26.4-1.1.5.1.jar
    jar = "deep_aether-26.4-1.1.5.1.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        sj_entry = "assets/deep_aether/sounds.json"
        sj = json.loads(zf.read(sj_entry).decode("utf-8"))
        changed = False
        eots_music = sj.get("music.boss.eots")
        if isinstance(eots_music, dict) and isinstance(eots_music.get("sounds"), list):
            old_sounds = eots_music["sounds"]
            filtered = [
                s for s in old_sounds
                if (s.get("name") if isinstance(s, dict) else s) != "deep_aether:entity/eots/fight"
            ]
            if len(filtered) != len(old_sounds):
                eots_music["sounds"] = filtered
                changed = True
                notes.append(f"{sj_entry}: cleared missing deep_aether:entity/eots/fight from music.boss.eots")
        elif "music.boss.eots" not in sj:
            sj["music.boss.eots"] = {"sounds": []}
            changed = True
            notes.append(f"{sj_entry}: added empty music.boss.eots")
        added_eots: list[str] = []
        for key in ("entity.eots.ambient", "entity.eots.death"):
            if key not in sj:
                sj[key] = {"sounds": []}
                added_eots.append(key)
                changed = True
        if added_eots:
            notes.append(f"{sj_entry}: added empty {added_eots}")
        if changed:
            repl[sj_entry] = dump_json_bytes(sj)
    commit(jar, repl, {}, set(), notes)

    # 7. particle_core-0.3.3+26.4+neoforge.jar (read CEI read-only!)
    jar = "particle_core-0.3.3+26.4+neoforge.jar"
    cei_path = mods_dir / CEI_CANONICAL_JAR
    if not cei_path.is_file():
        raise FileNotFoundError(f"Missing canonical conditional-mixin donor (read-only): {cei_path}")
    with zipfile.ZipFile(cei_path, "r") as z_cei:
        canonical_cm = z_cei.read(CONDITIONAL_MIXIN_ENTRY)
    if len(canonical_cm) != CONDITIONAL_MIXIN_EXPECTED_SIZE:
        raise ValueError(
            f"Unexpected canonical {CONDITIONAL_MIXIN_ENTRY} size in {CEI_CANONICAL_JAR}: {len(canonical_cm)}"
        )
    cm_sha = hashlib.sha256(canonical_cm).hexdigest()
    if not cm_sha.startswith(CONDITIONAL_MIXIN_EXPECTED_SHA256_PREFIX):
        raise ValueError(
            f"Unexpected canonical {CONDITIONAL_MIXIN_ENTRY} sha256 in {CEI_CANONICAL_JAR}: {cm_sha}"
        )
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        cur_cm = zf.read(CONDITIONAL_MIXIN_ENTRY)
        if cur_cm != canonical_cm:
            repl[CONDITIONAL_MIXIN_ENTRY] = canonical_cm
            notes.append(
                f"{CONDITIONAL_MIXIN_ENTRY}: {len(cur_cm)}B -> {len(canonical_cm)}B (sha256={cm_sha[:16]})"
            )
        meta_entry = "META-INF/jarjar/metadata.json"
        meta = json.loads(zf.read(meta_entry).decode("utf-8"))
        meta_changed = False
        for item in meta.get("jars", []):
            ident = item.get("identifier", {})
            if (
                ident.get("artifact") == "conditional-mixin-neoforge"
                and ident.get("group") != "me.fallenbreath"
            ):
                old_grp = ident.get("group")
                ident["group"] = "me.fallenbreath"
                meta_changed = True
                notes.append(f"{meta_entry}: group {old_grp} -> me.fallenbreath")
        if meta_changed:
            repl[meta_entry] = dump_json_bytes(meta)
    commit(jar, repl, {}, set(), notes)

    # 9. MekaWeapons-26.4-4.4.jar
    jar = "MekaWeapons-26.4-4.4.jar"
    old_mw = "data/mekaweapons/data_maps/item/supported_modules.json"
    new_mw = "data/mekanism/data_maps/item/supported_modules.json"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        names = set(zf.namelist())
        add, rem, notes = {}, set(), []
        if old_mw in names:
            raw = zf.read(old_mw)
            json.loads(raw.decode("utf-8"))  # validate JSON
            if new_mw not in names:
                add[new_mw] = raw
            rem.add(old_mw)
            rem |= empty_parent_dirs(
                names,
                rem,
                ("data/mekaweapons/data_maps/item/", "data/mekaweapons/data_maps/"),
            )
            notes.append(f"moved {old_mw} -> {new_mw}")
        elif new_mw not in names:
            raise FileNotFoundError(f"{jar}: neither {old_mw} nor {new_mw} exists")
    commit(jar, {}, add, rem, notes)

    # 10. MoreMekanismProcessing-26.4-6.8.jar
    jar = "MoreMekanismProcessing-26.4-6.8.jar"
    stale_mmp = "data/mekanism/data_maps/mekanism/chemical/chemical_solid_tag.json"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        names = set(zf.namelist())
        rem, notes = set(), []
        if stale_mmp in names:
            rem.add(stale_mmp)
            rem |= empty_parent_dirs(
                names,
                rem,
                (
                    "data/mekanism/data_maps/mekanism/chemical/",
                    "data/mekanism/data_maps/mekanism/",
                    "data/mekanism/data_maps/",
                ),
            )
            notes.append(f"removed stale {stale_mmp}")
    commit(jar, {}, {}, rem, notes)

    # 11a. Applied-Mekanistics-1.6.0+26.4.jar
    jar = "Applied-Mekanistics-1.6.0+26.4.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        names = set(zf.namelist())
        add, notes = {}, []
        for item_id in APPMEK_MISSING_ITEMS:
            tex = f"assets/appmek/textures/item/{item_id}.png"
            if tex not in names:
                raise FileNotFoundError(f"{jar}: missing texture {tex}")
            model_entry = f"assets/appmek/models/item/{item_id}.json"
            items_entry = f"assets/appmek/items/{item_id}.json"
            if model_entry not in names:
                add[model_entry] = dump_json_bytes(
                    {
                        "parent": "minecraft:item/generated",
                        "textures": {"layer0": f"appmek:item/{item_id}"},
                    }
                )
            if items_entry not in names:
                add[items_entry] = dump_json_bytes(
                    {
                        "model": {
                            "type": "minecraft:model",
                            "model": f"appmek:item/{item_id}",
                        }
                    }
                )
        if add:
            notes.append(f"added {len(add)} missing appmek models/item + items JSONs")
    commit(jar, {}, add, set(), notes)

    # 11b. L_Enders_Cataclysm-26.4-3.33.jar
    jar = "L_Enders_Cataclysm-26.4-3.33.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = ensure_empty_sound_events(
            zf,
            "assets/cataclysm/sounds.json",
            ("lacerton_ambient", "lacerton_hurt", "lacerton_death"),
        )
    commit(jar, repl, {}, set(), notes)

    # 11e. Xaero-Suite-26.4.jar (nested xaerolib-neoforge-26.4-1.8.12.jar)
    jar = "Xaero-Suite-26.4.jar"
    inner_name = "META-INF/jarjar/xaerolib-neoforge-26.4-1.8.12.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        inner_raw = zf.read(inner_name)
    with zipfile.ZipFile(io.BytesIO(inner_raw), "r") as izf:
        mx = json.loads(izf.read("xaerolib.mixins.json").decode("utf-8"))
    repl, notes = {}, []
    if "refmap" in mx:
        old_ref = mx.pop("refmap")
        new_inner = rewrite_zip_in_memory(
            inner_raw, {"xaerolib.mixins.json": dump_json_bytes(mx)}
        )
        repl[inner_name] = new_inner
        notes.append(f"{inner_name}!xaerolib.mixins.json: removed missing refmap {old_ref!r}")
    commit(jar, repl, {}, set(), notes)

    # 12. Incendium_26.3_v5.5.4+26.3.jar (13 Nether biomes)
    jar = "Incendium_26.3_v5.5.4+26.3.jar"
    biome_re = re.compile(r"^data/(?:incendium|minecraft)/worldgen/biome/[^/]+\.json$")
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        biome_entries = sorted(n for n in zf.namelist() if biome_re.match(n))
        for b_entry in biome_entries:
            obj = json.loads(zf.read(b_entry).decode("utf-8"))
            attrs = obj.get("attributes")
            if not isinstance(attrs, dict):
                continue
            raw_key = None
            if "gameplay/natural_mob_spawns" in attrs:
                raw_key = "gameplay/natural_mob_spawns"
            elif "minecraft:gameplay/natural_mob_spawns" in attrs:
                raw_key = "minecraft:gameplay/natural_mob_spawns"
            if raw_key is None:
                continue
            val = attrs[raw_key]
            already_wrapped = (
                raw_key == "minecraft:gameplay/natural_mob_spawns"
                and isinstance(val, dict)
                and val.get("modifier") == "overlay"
                and isinstance(val.get("argument"), dict)
            )
            if already_wrapped:
                continue
            if not isinstance(val, dict):
                raise ValueError(f"{jar}:{b_entry}: unexpected {raw_key} value type {type(val).__name__}")
            if "modifier" in val and "argument" in val:
                inner_arg = val["argument"]
            else:
                inner_arg = val
            new_attrs: dict[str, Any] = {}
            for k, v in attrs.items():
                if k == raw_key:
                    new_attrs["minecraft:gameplay/natural_mob_spawns"] = {
                        "argument": inner_arg,
                        "modifier": "overlay",
                    }
                else:
                    new_attrs[k] = v
            obj["attributes"] = new_attrs
            repl[b_entry] = dump_json_bytes(obj)
        if repl:
            notes.append(f"wrapped {len(repl)} biome natural_mob_spawns in modifier=overlay")
    commit(jar, repl, {}, set(), notes)

    # 11d-res. railways-0.3.0-beta.2+neoforge-mc26.4-local.jar (3 semaphore lamp sprites 8x8->16x16)
    jar = "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar"
    with zipfile.ZipFile(mods_dir / jar, "r") as zf:
        repl, notes = {}, []
        for color, uv_pairs in (
            (
                "red",
                [
                    ((1, 4, 1.5, 5), (0.5, 2, 0.75, 2.5)),
                    ((1, 4, 2, 5), (0.5, 2, 1, 2.5)),
                ],
            ),
            (
                "white",
                [
                    ((0, 4, 0.5, 5), (0, 2, 0.25, 2.5)),
                    ((0, 4, 1, 5), (0, 2, 0.5, 2.5)),
                ],
            ),
            (
                "yellow",
                [
                    ((2, 4, 2.5, 5), (1, 2, 1.25, 2.5)),
                    ((2, 4, 3, 5), (1, 2, 1.5, 2.5)),
                ],
            ),
        ):
            r, n = plan_sprite_pad(
                zf, f"assets/railways/textures/block/semaphore_lamp_{color}.png", (8, 8), (16, 16)
            )
            repl.update(r)
            notes.extend(n)
            r, n = plan_model_uv_remap(
                zf,
                f"assets/railways/models/block/semaphore/{color}_lamp.json",
                {"5": f"railways:block/semaphore_lamp_{color}"},
                uv_pairs,
            )
            repl.update(r)
            notes.extend(n)
    commit(jar, repl, {}, set(), notes)

    # 8, 11c, 11d. ASM bytecode patches (Cucumber-Suite, pneumaticcraft, railways)
    asm_specs = [
        ("jetpack", "Cucumber-Suite-26.4.jar", "com/blakebr0/ironjetpacks/registry/Jetpack.class"),
        (
            "cucumber_recipe_mgr",
            "Cucumber-Suite-26.4.jar",
            "com/blakebr0/cucumber/mixin/RecipeManagerMixin.class",
        ),
        (
            "pnc_waila",
            "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
            "me/desht/pneumaticcraft/common/thirdparty/waila/WailaRegistration.class",
        ),
        (
            "pnc_compressor",
            "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
            "me/desht/pneumaticcraft/common/recipes/special/CompressorUpgradeCrafting.class",
        ),
        (
            "railways_fluid",
            "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
            "com/railwayteam/railways/neoforge/events/ClientEventsForge$ModBusEvents.class",
        ),
        (
            "railways_client_reg",
            "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
            "com/railwayteam/railways/neoforge/RailwaysClientImpl.class",
        ),
        (
            "railways_crfluids",
            "railways-0.3.0-beta.2+neoforge-mc26.4-local.jar",
            "com/railwayteam/railways/registry/CRFluids.class",
        ),
    ]
    with tempfile.TemporaryDirectory(prefix="swarm_polish_cls_") as cls_td:
        cls_td_path = Path(cls_td)
        class_tasks: list[tuple[str, Path]] = []
        for kind, jar_name, entry in asm_specs:
            with zipfile.ZipFile(mods_dir / jar_name, "r") as zf:
                data = zf.read(entry)
            tmp_cls = cls_td_path / f"{kind}.class"
            tmp_cls.write_bytes(data)
            class_tasks.append((kind, tmp_cls))

        asm_needed, asm_patched, asm_bytes = compile_and_run_asm(
            apply=apply,
            class_tasks=class_tasks,
            asm_dir=asm_dir,
            java_exe=java_exe,
            javac_exe=javac_exe,
        )
        for msg in asm_needed:
            kind = msg.split(":", 1)[0].strip()
            jar_name = next(j for k, j, _ in asm_specs if k == kind)
            needed_all.append(f"{jar_name}: {msg}")
        if apply:
            pending_writes: dict[str, dict[str, bytes]] = {}
            for kind, jar_name, entry in asm_specs:
                if kind in asm_bytes:
                    pending_writes.setdefault(jar_name, {})[entry] = asm_bytes[kind]
                    msg = next(m for m in asm_patched if m.startswith(kind + ":"))
                    patched_all.append(f"{jar_name}: {msg}")
            for jar_name, repls in pending_writes.items():
                rewrite_jar_atomic(mods_dir / jar_name, repls)

    return needed_all, patched_all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Wave-2 Polish patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify all fixes are applied.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply all fixes idempotently.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR, help="OW2 ASM 9.x library root.")
    parser.add_argument("--java", type=Path, default=DEFAULT_JAVA, help="Path to java executable.")
    parser.add_argument("--javac", type=Path, default=DEFAULT_JAVAC, help="Path to javac executable.")
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    needed, patched = process_all(
        mods_dir,
        apply=is_apply,
        asm_dir=args.asm_dir,
        java_exe=args.java,
        javac_exe=args.javac,
    )

    if is_apply:
        if patched:
            for line in patched:
                print(f"[PATCHED] {line}")
            print(f"SUMMARY: applied {len(patched)} change(s) in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0
    else:
        if needed:
            for line in needed:
                print(f"[NEEDED] {line}")
            print(f"SUMMARY: {len(needed)} pending change(s) in {mods_dir}")
            return 1
        print(f"SUMMARY: OK (all 16 W2-Polish jars verified clean) in {mods_dir}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
