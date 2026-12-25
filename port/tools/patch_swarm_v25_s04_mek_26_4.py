#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Mekanism-Suite-26.4.jar.

Wave 3 Slice 04 deep line-by-line audit fixes (core Mekanism + bundled addons):
  A. SDL3 mouse button fixes (MC 26.4 SDL3: 1=Left, 2=Middle, 3=Right; NOT 0/1/2):
     1. MultiblockWidget.updateInput (hardcoded GLFW 0 -> SDL3 1 on mouseClicked/Released/Dragged)
     2. FissionLayoutScreen.{mouseClicked,mouseDragged} (0->1 Left, 1->3 Right, keep 2 Middle)

  B. Core Mekanism gameplay / data-loss / security / crash / HUD / worldgen fixes:
     3. PlaceMekanismRecipe.tryTransfer (sign inversion: target - stored -> stored - target)
     4. RecipeIngredientResolver.solveFor (iterate info.ingredientsValidFor() instead of remainingIndices)
     5. ItemMekaTool.mineBlock (silkEnergy = silk ? config : 0)
     6. TileEntityDigitalMiner (setReplace: pass subTransaction x2; tryMineBlock: try/finally fallbackItemCollector)
     7. TileEntityLaserTractorBeam.handleBreakBlock (try/finally fallbackItemCollector)
     8. ItemBlockCardboardBox.onItemUseFirst (try/finally monitoringCardboardBox)
     9. TileEntityFactory.getAllRecipesUsed (put -> addTo; preserves XP across multiple slots)
    10. DynamicBufferedNetwork.updateCapacity (Long.MAX_VALUE - this.capacity -> Long.MAX_VALUE - sum)
    11. FusionReactorMultiblockData.<init> (init maxWater/maxSteam for default injectionRate=2)
    12. FissionReactorMultiblockData.setRateLimit (reject non-finite NaN/Inf)
    13. GuiFissionReactorStats$1.getLevel (guard maxBurnRate == 0 -> 0.0 instead of NaN)
    14. GuiRadialSelector (parents.push -> parents.addLast x3; clamp selectionDrawnPos to [0, activeModes-1])
    15. StatUtils.wrapDegrees (if angle >= 360.0F -> 0.0F; prevents float rounding == 360.0F)
    16. GuiModuleScreen.scissorScreen (guiWidth() - relativeX -> relativeX + width)
    17. RadiationOverlay.render (RGBA->ARGB: (effect << 24) | 0x701E1E)
    18. MekanismHUD.render (drawBackdrop height: maxTextHeight -> start - 2)
    19. RenderFluidTank.extractRenderState (compute fluidScale before fluidTint)
    20. GenHandler.generate (remove -1 off-by-one on Decoration.UNDERGROUND_ORES.ordinal())
    21. PacketHitBlockEffect.handle (null-check Minecraft.getInstance().level)

  C. Bundled addon CRITICAL/HIGH fixes:
    22. TileEntityExtraFactory (parseUpgradeData deserialize->read; getTicksRequired >= 1; getScaledProgress guard <= 0)
    23. TileEntityExtraChemicalTank (parseUpgradeData deserialize->read x2)
    24. TileEntityExtraEnergyCube (parseUpgradeData deserialize->read)
    25. TileEntityExtraFluidTank (parseUpgradeData deserialize->read)
    26. ExtraLogisticalTransporter.onConfigure (null-check getTransmitterNetwork + markForSave)
    27. TileEntityNaquadahReactorLogicAdapter.getRedstoneLevel (null-check Direction side)
    28. NaquadahReactorMultiblockData (<init> init maxWater/maxSteam; transferHeat insert only when > 0)
    29. BoilerCategory$BoilerCoolingSimulation.tick (null-check getHeatedCoolant)
    30. BoilerCategory$BoilerWidget.simulateSodiumCooling (null-check getHeatedCoolant)
    31. FissionReactorCategory$FissionReactorCategoryWidget.createStableTempWidget (null-check coolant)
    32. ToggleWidget.animateToggle (stop() -> kill(); fixes permanent tween leak in TweenSystem)
    33. MekaWeaponsUtils.getEnergyNeeded (multiply by attackDamage.ordinal() only if > 0)
    34. ItemMekaBow.releaseUsing (getDefaultCreativeAmmo only if ARROWENERGY_UNIT enabled; else player.getProjectile)
    35. ODECM_BlockEntity (onRightClick guard !isClientSide before (ServerLevel); startImplosion clamp radius <= 32)
    36. ChemicalRefillModule$Compiled.execute (return rate[0] < origRate instead of hardcoded false)
    37. BuildCommand.destroy (cap BFS traversal at 4096 blocks; fixes w3-log-5 #4248 unbounded flood-fill)
    38. PacketQIOFillCraftingWindow.decode (bounds-check slotCount/targetSlot/subSourceCount/sourceSlot/count)
    39. RenderUtils.renderTilingTexture (swap vStart/uEnd for MC 26.4 9-arg blit(u0, u1, v0, v1))
    40. ShakeData.update (short-circuit durationMillis <= 0L to prevent div-by-zero NaN; expose oalgo$isFinished)
    41. ShakeSystem.updateAll (remove finished ShakeData entries to prevent memory leak)
    42. Tween.step (cap infinite-loop 0-tick tweens to 1 wrap per step() call)
    43. InterfaceBlockEntity.onUpdateServer (persist mutated ItemStack copy back to slot via Transaction.openRoot)

Preserves all prior Mekanism patchers (v23 deep audit, robit AI, p3k, p3t, v21, v22).
Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES),
CheckClassAdapter (non-reflective), BasicVerifier, and deterministic ZIP rewriting.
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

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path("C:/oalgocraft/_build/merged-suites-v4/Mekanism-Suite-26.4.jar")

TARGET_CLASSES = [
    "giselle/jei_mekanism_multiblocks/client/jei/MultiblockWidget.class",
    "giselle/jei_mekanism_multiblocks/client/gui/FissionLayoutScreen.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerCoolingSimulation.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/FissionReactorCategory$FissionReactorCategoryWidget.class",
    "mekanism/common/lib/recipetransfer/PlaceMekanismRecipe.class",
    "mekanism/common/lib/recipetransfer/RecipeIngredientResolver.class",
    "mekanism/common/item/gear/ItemMekaTool.class",
    "mekanism/common/tile/machine/TileEntityDigitalMiner.class",
    "mekanism/common/tile/laser/TileEntityLaserTractorBeam.class",
    "mekanism/common/item/block/ItemBlockCardboardBox.class",
    "mekanism/common/tile/factory/TileEntityFactory.class",
    "mekanism/common/lib/transmitter/DynamicBufferedNetwork.class",
    "mekanism/generators/common/content/fusion/FusionReactorMultiblockData.class",
    "mekanism/generators/common/content/fission/FissionReactorMultiblockData.class",
    "mekanism/generators/client/gui/GuiFissionReactorStats$1.class",
    "mekanism/client/gui/GuiRadialSelector.class",
    "mekanism/common/util/StatUtils.class",
    "mekanism/client/gui/element/custom/module/GuiModuleScreen.class",
    "mekanism/client/render/hud/RadiationOverlay.class",
    "mekanism/client/render/hud/MekanismHUD.class",
    "mekanism/client/render/tileentity/RenderFluidTank.class",
    "mekanism/common/world/GenHandler.class",
    "mekanism/common/network/to_client/PacketHitBlockEffect.class",
    "com/jerry/mekextras/common/tile/factory/TileEntityExtraFactory.class",
    "com/jerry/mekextras/common/tile/TileEntityExtraChemicalTank.class",
    "com/jerry/mekextras/common/tile/TileEntityExtraEnergyCube.class",
    "com/jerry/mekextras/common/tile/TileEntityExtraFluidTank.class",
    "com/jerry/mekextras/common/content/network/transmitter/ExtraLogisticalTransporter.class",
    "com/jerry/genextras/common/tile/naquadah/TileEntityNaquadahReactorLogicAdapter.class",
    "com/jerry/genextras/common/content/naquadah/NaquadahReactorMultiblockData.class",
    "it/hurts/shatterbyte/shatterlib/client/config/widget/ToggleWidget.class",
    "meranha/mekaweapons/MekaWeaponsUtils.class",
    "meranha/mekaweapons/items/ItemMekaBow.class",
    "com/folumo/mekanism_lasers/common/block_entity/ODECM_BlockEntity.class",
    "com/matyrobbrt/mekanisticrouters/item/ChemicalRefillModule$Compiled.class",
    "mekanism/common/command/builders/BuildCommand.class",
    "mekanism/common/network/to_server/qio/PacketQIOFillCraftingWindow.class",
    "it/hurts/shatterbyte/shatterlib/util/RenderUtils.class",
    "it/hurts/shatterbyte/shatterlib/client/shake/ShakeData.class",
    "it/hurts/shatterbyte/shatterlib/client/shake/ShakeSystem.class",
    "it/hurts/shatterbyte/shatterlib/client/animation/Tween.class",
    "com/folumo/mekanism_lasers/common/block_entity/InterfaceBlockEntity.class",
]

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchS04Mek implements Opcodes {
    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchS04Mek <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int total = 0;
        int already = 0;
        int modified = 0;
        List<String> unpatched = new ArrayList<>();

        try (var stream = Files.walk(inDir)) {
            List<Path> files = stream.filter(p -> p.toString().endsWith(".class")).sorted().toList();
            for (Path f : files) {
                total++;
                String rel = inDir.relativize(f).toString().replace('\\', '/');
                byte[] raw = Files.readAllBytes(f);
                ClassNode cn = new ClassNode();
                new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

                boolean isPatched = isClassPatched(cn);
                if ("check".equals(mode)) {
                    if (isPatched) already++;
                    else unpatched.add(rel);
                    continue;
                }

                byte[] outBytes;
                if (isPatched) {
                    already++;
                    outBytes = raw;
                } else {
                    if (!patchClass(cn)) {
                        throw new IllegalStateException("No transform applied to " + cn.name);
                    }
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    outBytes = cw.toByteArray();
                    try {
                        verifyClass(outBytes, cn.name);
                    } catch (Throwable t) {
                        throw new IllegalStateException("verifyClass failed on " + cn.name + ": " + t, t);
                    }
                    modified++;
                }

                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, outBytes);
            }
        }

        if ("check".equals(mode)) {
            System.out.printf("CHECK total=%d patched=%d unpatched=%d%n", total, already, unpatched.size());
            for (String u : unpatched) System.out.println("  UNPATCHED: " + u);
            System.exit(unpatched.isEmpty() ? 0 : 1);
        }
        System.out.printf("APPLY total=%d already=%d modified=%d%n", total, already, modified);
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String descOrNull) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (descOrNull == null || descOrNull.equals(m.desc))) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (name.equals(m.name)) return true;
        return false;
    }

    static boolean hasCall(MethodNode m, String owner, String name, String descOrNull) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && (owner == null || owner.equals(mi.owner))
                && name.equals(mi.name) && (descOrNull == null || descOrNull.equals(mi.desc))) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    static boolean isIntConst(AbstractInsnNode n, int v) {
        if (n == null) return false;
        return (v == 0 && n.getOpcode() == ICONST_0)
            || (v == 1 && n.getOpcode() == ICONST_1)
            || (v == 2 && n.getOpcode() == ICONST_2)
            || (v == 3 && n.getOpcode() == ICONST_3)
            || (n instanceof IntInsnNode ii && ii.operand == v);
    }

    static boolean isClassPatched(ClassNode cn) {
        return switch (cn.name) {
            case "giselle/jei_mekanism_multiblocks/client/jei/MultiblockWidget" ->
                hasMethod(cn, "oalgo$btn_marker") || isMultiblockWidgetPatched(cn);
            case "giselle/jei_mekanism_multiblocks/client/gui/FissionLayoutScreen" ->
                isFissionLayoutPatched(cn);
            case "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerCoolingSimulation" ->
                hasMethod(cn, "oalgo$safeCoolantTemp");
            case "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerWidget" ->
                hasMethod(cn, "oalgo$safeCoolantEnthalpy");
            case "giselle/jei_mekanism_multiblocks/client/jei/category/FissionReactorCategory$FissionReactorCategoryWidget" ->
                hasMethod(cn, "oalgo$safeCreateStableTemp");
            case "mekanism/common/lib/recipetransfer/PlaceMekanismRecipe" ->
                isPlaceMekanismRecipePatched(cn);
            case "mekanism/common/lib/recipetransfer/RecipeIngredientResolver" ->
                isRecipeIngredientResolverPatched(cn);
            case "mekanism/common/item/gear/ItemMekaTool" ->
                hasMethod(cn, "oalgo$silkEnergyIfEnabled");
            case "mekanism/common/tile/machine/TileEntityDigitalMiner" ->
                hasMethod(cn, "oalgo$s04_miner_marker");
            case "mekanism/common/tile/laser/TileEntityLaserTractorBeam" ->
                hasMethod(cn, "oalgo$s04_finally_marker");
            case "mekanism/common/item/block/ItemBlockCardboardBox" ->
                hasMethod(cn, "oalgo$s04_finally_marker");
            case "mekanism/common/tile/factory/TileEntityFactory" ->
                hasCall(findMethod(cn, "getAllRecipesUsed", "(Z)Lit/unimi/dsi/fastutil/objects/Reference2IntMap;"),
                    "it/unimi/dsi/fastutil/objects/Reference2IntOpenHashMap", "addTo", "(Ljava/lang/Object;I)I");
            case "mekanism/common/lib/transmitter/DynamicBufferedNetwork" ->
                isDynamicBufferedNetworkPatched(cn);
            case "mekanism/generators/common/content/fusion/FusionReactorMultiblockData" ->
                hasMethod(cn, "oalgo$initWaterSteam");
            case "mekanism/generators/common/content/fission/FissionReactorMultiblockData" ->
                hasMethod(cn, "oalgo$clampFiniteRate");
            case "mekanism/generators/client/gui/GuiFissionReactorStats$1" ->
                hasMethod(cn, "oalgo$safeRatio");
            case "mekanism/client/gui/GuiRadialSelector" ->
                hasMethod(cn, "oalgo$clampSelection") && !hasCall(findMethod(cn, "updateSelection", null), "java/util/Deque", "push", null);
            case "mekanism/common/util/StatUtils" ->
                hasMethod(cn, "oalgo$clamp360");
            case "mekanism/client/gui/element/custom/module/GuiModuleScreen" ->
                hasMethod(cn, "oalgo$s04_scissor_marker");
            case "mekanism/client/render/hud/RadiationOverlay" ->
                hasMethod(cn, "oalgo$argbRad");
            case "mekanism/client/render/hud/MekanismHUD" ->
                hasMethod(cn, "oalgo$s04_hud_marker");
            case "mekanism/client/render/tileentity/RenderFluidTank" ->
                isRenderFluidTankPatched(cn);
            case "mekanism/common/world/GenHandler" ->
                isGenHandlerPatched(cn);
            case "mekanism/common/network/to_client/PacketHitBlockEffect" ->
                hasMethod(cn, "oalgo$handleSafe");
            case "com/jerry/mekextras/common/tile/factory/TileEntityExtraFactory" ->
                hasMethod(cn, "oalgo$safeScaledProgress")
                    && !hasCall(findMethod(cn, "parseUpgradeData", null), "mekanism/common/tile/component/ITileComponent", "deserialize", null);
            case "com/jerry/mekextras/common/tile/TileEntityExtraChemicalTank",
                 "com/jerry/mekextras/common/tile/TileEntityExtraEnergyCube",
                 "com/jerry/mekextras/common/tile/TileEntityExtraFluidTank" ->
                hasCall(findMethod(cn, "parseUpgradeData", null), "mekanism/common/tile/component/ITileComponent", "read", null);
            case "com/jerry/mekextras/common/content/network/transmitter/ExtraLogisticalTransporter" ->
                hasMethod(cn, "oalgo$safePathfinderChanged");
            case "com/jerry/genextras/common/tile/naquadah/TileEntityNaquadahReactorLogicAdapter" ->
                hasMethod(cn, "oalgo$isOutsideOrNull");
            case "com/jerry/genextras/common/content/naquadah/NaquadahReactorMultiblockData" ->
                hasCall(findMethod(cn, "oalgo$initWaterSteam", null), "mekanism/common/config/value/CachedIntValue", "get", "()I")
                    && hasMethod(cn, "oalgo$insertPositive");
            case "it/hurts/shatterbyte/shatterlib/client/config/widget/ToggleWidget" ->
                hasCall(findMethod(cn, "animateToggle", "()V"), "it/hurts/shatterbyte/shatterlib/client/animation/Tween", "kill", "()V");
            case "meranha/mekaweapons/MekaWeaponsUtils" ->
                hasMethod(cn, "oalgo$mulAttackOrdinal");
            case "meranha/mekaweapons/items/ItemMekaBow" ->
                hasCall(findMethod(cn, "oalgo$getBowAmmo", null), "meranha/mekaweapons/MekaWeaponsUtils", "isModuleEnabled", "(Lnet/minecraft/core/TypedInstance;Lnet/minecraft/core/Holder;)Z")
                    && hasCall(findMethod(cn, "oalgo$getBowAmmo", null), "net/minecraft/world/item/ProjectileWeaponItem", "getDefaultCreativeAmmo", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;");
            case "com/folumo/mekanism_lasers/common/block_entity/ODECM_BlockEntity" ->
                hasMethod(cn, "oalgo$forceBuildIfServer") && hasMethod(cn, "oalgo$clampImplosionRadius");
            case "com/matyrobbrt/mekanisticrouters/item/ChemicalRefillModule$Compiled" ->
                hasMethod(cn, "oalgo$didTransfer");
            case "mekanism/common/command/builders/BuildCommand" ->
                hasMethod(cn, "oalgo$addBounded");
            case "mekanism/common/network/to_server/qio/PacketQIOFillCraftingWindow" ->
                hasMethod(cn, "oalgo$checkRange");
            case "it/hurts/shatterbyte/shatterlib/util/RenderUtils" ->
                isRenderUtilsPatched(cn);
            case "it/hurts/shatterbyte/shatterlib/client/shake/ShakeData" ->
                hasMethod(cn, "oalgo$isFinished");
            case "it/hurts/shatterbyte/shatterlib/client/shake/ShakeSystem" ->
                hasMethod(cn, "oalgo$applyOrRemove");
            case "it/hurts/shatterbyte/shatterlib/client/animation/Tween" ->
                isTweenPatched(cn);
            case "com/folumo/mekanism_lasers/common/block_entity/InterfaceBlockEntity" ->
                hasMethod(cn, "oalgo$switchAndSave");
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        };
    }

    static boolean patchClass(ClassNode cn) {
        return switch (cn.name) {
            case "giselle/jei_mekanism_multiblocks/client/jei/MultiblockWidget" -> patchMultiblockWidget(cn);
            case "giselle/jei_mekanism_multiblocks/client/gui/FissionLayoutScreen" -> patchFissionLayout(cn);
            case "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerCoolingSimulation" -> patchBoilerSim(cn);
            case "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerWidget" -> patchBoilerWidget(cn);
            case "giselle/jei_mekanism_multiblocks/client/jei/category/FissionReactorCategory$FissionReactorCategoryWidget" -> patchFissionCategoryWidget(cn);
            case "mekanism/common/lib/recipetransfer/PlaceMekanismRecipe" -> patchPlaceMekanismRecipe(cn);
            case "mekanism/common/lib/recipetransfer/RecipeIngredientResolver" -> patchRecipeIngredientResolver(cn);
            case "mekanism/common/item/gear/ItemMekaTool" -> patchItemMekaTool(cn);
            case "mekanism/common/tile/machine/TileEntityDigitalMiner" -> patchDigitalMiner(cn);
            case "mekanism/common/tile/laser/TileEntityLaserTractorBeam" -> patchLaserTractorBeam(cn);
            case "mekanism/common/item/block/ItemBlockCardboardBox" -> patchCardboardBox(cn);
            case "mekanism/common/tile/factory/TileEntityFactory" -> patchTileEntityFactory(cn);
            case "mekanism/common/lib/transmitter/DynamicBufferedNetwork" -> patchDynamicBufferedNetwork(cn);
            case "mekanism/generators/common/content/fusion/FusionReactorMultiblockData" -> patchFusionReactor(cn);
            case "mekanism/generators/common/content/fission/FissionReactorMultiblockData" -> patchFissionReactor(cn);
            case "mekanism/generators/client/gui/GuiFissionReactorStats$1" -> patchGuiFissionReactorStats(cn);
            case "mekanism/client/gui/GuiRadialSelector" -> patchGuiRadialSelector(cn);
            case "mekanism/common/util/StatUtils" -> patchStatUtils(cn);
            case "mekanism/client/gui/element/custom/module/GuiModuleScreen" -> patchGuiModuleScreen(cn);
            case "mekanism/client/render/hud/RadiationOverlay" -> patchRadiationOverlay(cn);
            case "mekanism/client/render/hud/MekanismHUD" -> patchMekanismHUD(cn);
            case "mekanism/client/render/tileentity/RenderFluidTank" -> patchRenderFluidTank(cn);
            case "mekanism/common/world/GenHandler" -> patchGenHandler(cn);
            case "mekanism/common/network/to_client/PacketHitBlockEffect" -> patchPacketHitBlockEffect(cn);
            case "com/jerry/mekextras/common/tile/factory/TileEntityExtraFactory" -> patchExtraFactory(cn);
            case "com/jerry/mekextras/common/tile/TileEntityExtraChemicalTank",
                 "com/jerry/mekextras/common/tile/TileEntityExtraEnergyCube",
                 "com/jerry/mekextras/common/tile/TileEntityExtraFluidTank" -> patchParseUpgradeRead(cn);
            case "com/jerry/mekextras/common/content/network/transmitter/ExtraLogisticalTransporter" -> patchExtraTransporter(cn);
            case "com/jerry/genextras/common/tile/naquadah/TileEntityNaquadahReactorLogicAdapter" -> patchNaquadahLogicAdapter(cn);
            case "com/jerry/genextras/common/content/naquadah/NaquadahReactorMultiblockData" -> patchNaquadahReactor(cn);
            case "it/hurts/shatterbyte/shatterlib/client/config/widget/ToggleWidget" -> patchToggleWidget(cn);
            case "meranha/mekaweapons/MekaWeaponsUtils" -> patchMekaWeaponsUtils(cn);
            case "meranha/mekaweapons/items/ItemMekaBow" -> patchItemMekaBow(cn);
            case "com/folumo/mekanism_lasers/common/block_entity/ODECM_BlockEntity" -> patchODECM(cn);
            case "com/matyrobbrt/mekanisticrouters/item/ChemicalRefillModule$Compiled" -> patchChemicalRefillModule(cn);
            case "mekanism/common/command/builders/BuildCommand" -> patchBuildCommand(cn);
            case "mekanism/common/network/to_server/qio/PacketQIOFillCraftingWindow" -> patchPacketQIOFillCraftingWindow(cn);
            case "it/hurts/shatterbyte/shatterlib/util/RenderUtils" -> patchRenderUtils(cn);
            case "it/hurts/shatterbyte/shatterlib/client/shake/ShakeData" -> patchShakeData(cn);
            case "it/hurts/shatterbyte/shatterlib/client/shake/ShakeSystem" -> patchShakeSystem(cn);
            case "it/hurts/shatterbyte/shatterlib/client/animation/Tween" -> patchTween(cn);
            case "com/folumo/mekanism_lasers/common/block_entity/InterfaceBlockEntity" -> patchInterfaceBlockEntity(cn);
            default -> false;
        };
    }

    static void addMarker(ClassNode cn, String name) {
        if (!hasMethod(cn, name)) {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, name, "()V", null, null);
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }
    }

    // Helper: wrap [putfield_set -> putfield_clear] with try/finally clearing static field
    static boolean wrapGlobalFlagFinally(ClassNode cn, MethodNode m, String fieldOwner, String fieldName, String fieldDesc, AbstractInsnNode clearValInsn) {
        FieldInsnNode setInsn = null;
        FieldInsnNode clrInsn = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && fieldOwner.equals(fi.owner) && fieldName.equals(fi.name)) {
                if (setInsn == null) setInsn = fi;
                else { clrInsn = fi; break; }
            }
        }
        if (setInsn == null || clrInsn == null) return false;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        m.instructions.insert(setInsn, tryStart);
        // Find GETSTATIC Mekanism.worldTickHandler before clrInsn
        AbstractInsnNode clrStart = clrInsn;
        while (clrStart != null && !(clrStart instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && "worldTickHandler".equals(fi.name))) {
            clrStart = clrStart.getPrevious();
        }
        if (clrStart == null) return false;
        m.instructions.insertBefore(clrStart, tryEnd);
        // Put handler at end of method
        // Store throwable in a fresh slot above maxLocals
        int exSlot = m.maxLocals;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi) {
                int sz = (vi.getOpcode() == LLOAD || vi.getOpcode() == LSTORE || vi.getOpcode() == DLOAD || vi.getOpcode() == DSTORE) ? 2 : 1;
                if (vi.var + sz > exSlot) exSlot = vi.var + sz;
            } else if (n instanceof IincInsnNode ii && ii.var + 1 > exSlot) {
                exSlot = ii.var + 1;
            }
        }
        m.instructions.add(handler);
        m.instructions.add(new FrameNode(F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        m.instructions.add(new VarInsnNode(ASTORE, exSlot));
        m.instructions.add(new FieldInsnNode(GETSTATIC, "mekanism/common/Mekanism", "worldTickHandler", "Lmekanism/common/CommonWorldTickHandler;"));
        m.instructions.add(clearValInsn);
        m.instructions.add(new FieldInsnNode(PUTFIELD, fieldOwner, fieldName, fieldDesc));
        m.instructions.add(new VarInsnNode(ALOAD, exSlot));
        m.instructions.add(new InsnNode(ATHROW));
        // Prepend so this finally runs BEFORE any enclosing try-with-resources catch-all handler
        m.tryCatchBlocks.add(0, new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        return true;
    }

    // 1. MultiblockWidget.updateInput: 0 -> 1 for mouseClicked/mouseReleased/mouseDragged
    static boolean isMultiblockWidgetPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "updateInput", "(DD)V");
        int ones = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)) {
                if ("mouseClicked".equals(mi.name) && "(DDI)Z".equals(mi.desc) && prevReal(n).getOpcode() == ICONST_1) ones++;
                if ("mouseReleased".equals(mi.name) && "(DDI)Z".equals(mi.desc) && prevReal(n).getOpcode() == ICONST_1) ones++;
                if ("mouseDragged".equals(mi.name) && "(DDIDD)Z".equals(mi.desc)) {
                    // find ICONST_1 before dload 1; dload 5; dsub
                    AbstractInsnNode p = prevReal(n);
                    for (int i = 0; i < 12 && p != null; i++) {
                        if (p.getOpcode() == ICONST_1 && nextReal(p) instanceof VarInsnNode vi && vi.getOpcode() == DLOAD && vi.var == 1) {
                            ones++;
                            break;
                        }
                        p = prevReal(p);
                    }
                }
            }
        }
        return ones == 3;
    }

    static boolean patchMultiblockWidget(ClassNode cn) {
        MethodNode m = findMethod(cn, "updateInput", "(DD)V");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)) {
                if (("mouseClicked".equals(mi.name) || "mouseReleased".equals(mi.name)) && "(DDI)Z".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(n);
                    if (p != null && p.getOpcode() == ICONST_0) {
                        m.instructions.set(p, new InsnNode(ICONST_1));
                        fixed++;
                    }
                } else if ("mouseDragged".equals(mi.name) && "(DDIDD)Z".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(n);
                    for (int i = 0; i < 12 && p != null; i++) {
                        if (p.getOpcode() == ICONST_0 && nextReal(p) instanceof VarInsnNode vi && vi.getOpcode() == DLOAD && vi.var == 1) {
                            m.instructions.set(p, new InsnNode(ICONST_1));
                            fixed++;
                            break;
                        }
                        p = prevReal(p);
                    }
                }
            }
        }
        if (fixed == 3) addMarker(cn, "oalgo$btn_marker");
        return fixed == 3;
    }

    // 2. FissionLayoutScreen: mouseClicked & mouseDragged (0->1, 1->3, keep 2)
    static boolean isFissionLayoutPatched(ClassNode cn) {
        for (String name : new String[]{"mouseClicked", "mouseDragged"}) {
            MethodNode m = findMethod(cn, name, null);
            if (m == null) return false;
            boolean has3 = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFNE && prevReal(n) instanceof VarInsnNode vi && vi.getOpcode() == ILOAD) {
                    return false; // still checking == 0
                }
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE && isIntConst(prevReal(n), 3)) {
                    has3 = true;
                }
            }
            if (!has3) return false;
        }
        return true;
    }

    static boolean patchFissionLayout(ClassNode cn) {
        int methodsFixed = 0;
        for (String name : new String[]{"mouseClicked", "mouseDragged"}) {
            MethodNode m = findMethod(cn, name, null);
            // Locate button var: invokevirtual MouseButtonEvent.button()I; istore <btnVar>
            int btnVar = -1;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/client/input/MouseButtonEvent".equals(mi.owner)
                    && "button".equals(mi.name) && nextReal(n) instanceof VarInsnNode vi && vi.getOpcode() == ISTORE) {
                    btnVar = vi.var;
                    break;
                }
            }
            if (btnVar == -1) throw new IllegalStateException("Missing button var in " + name);
            boolean f0 = false, f1 = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == btnVar) {
                    AbstractInsnNode a1 = nextReal(n);
                    if (!f0 && a1 instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                        // iload btnVar; ifne -> iload btnVar; iconst_1; if_icmpne
                        m.instructions.insert(n, new InsnNode(ICONST_1));
                        ji.setOpcode(IF_ICMPNE);
                        f0 = true;
                    } else if (!f1 && a1 != null && a1.getOpcode() == ICONST_1 && nextReal(a1) instanceof JumpInsnNode ji2 && ji2.getOpcode() == IF_ICMPNE) {
                        m.instructions.set(a1, new InsnNode(ICONST_3));
                        f1 = true;
                    }
                }
                n = nxt;
            }
            if (f0 && f1) methodsFixed++;
        }
        return methodsFixed == 2;
    }

    // 3. BoilerCoolingSimulation.tick: null-check getHeatedCoolant().temperature()
    static boolean patchBoilerSim(ClassNode cn) {
        MethodNode m = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "temperature".equals(mi.name)) {
                String ownerInternal = mi.owner;
                boolean wasItf = mi.itf;
                String retType = "L" + ownerInternal + ";";
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safeCoolantTemp";
                mi.desc = "(" + retType + ")D";
                mi.itf = false;
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeCoolantTemp", "(" + retType + ")D", null, null);
                LabelNode okLbl = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new JumpInsnNode(IFNONNULL, okLbl));
                h.instructions.add(new LdcInsnNode(Double.MAX_VALUE));
                h.instructions.add(new InsnNode(DRETURN));
                h.instructions.add(okLbl);
                h.instructions.add(new FrameNode(F_NEW, 1, new Object[]{ownerInternal}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new MethodInsnNode(wasItf ? INVOKEINTERFACE : INVOKEVIRTUAL, ownerInternal, "temperature", "()D", wasItf));
                h.instructions.add(new InsnNode(DRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 4. BoilerWidget.simulateSodiumCooling: null-check getHeatedCoolant().thermalEnthalpy()
    static boolean patchBoilerWidget(ClassNode cn) {
        MethodNode m = findMethod(cn, "simulateSodiumCooling", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "thermalEnthalpy".equals(mi.name)) {
                String ownerInternal = mi.owner;
                boolean wasItf = mi.itf;
                String retType = "L" + ownerInternal + ";";
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safeCoolantEnthalpy";
                mi.desc = "(" + retType + ")D";
                mi.itf = false;
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeCoolantEnthalpy", "(" + retType + ")D", null, null);
                LabelNode okLbl = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new JumpInsnNode(IFNONNULL, okLbl));
                h.instructions.add(new InsnNode(DCONST_0));
                h.instructions.add(new InsnNode(DRETURN));
                h.instructions.add(okLbl);
                h.instructions.add(new FrameNode(F_NEW, 1, new Object[]{ownerInternal}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new MethodInsnNode(wasItf ? INVOKEINTERFACE : INVOKEVIRTUAL, ownerInternal, "thermalEnthalpy", "()D", wasItf));
                h.instructions.add(new InsnNode(DRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 5. FissionReactorCategoryWidget.createStableTempWidget(..., IChemicalCoolant)
    static boolean patchFissionCategoryWidget(ClassNode cn) {
        MethodNode m = findMethod(cn, "createStableTempWidget", null);
        for (MethodNode cand : cn.methods) {
            if ("createStableTempWidget".equals(cand.name) && cand.desc.contains("IChemicalCoolant")) {
                m = cand;
                break;
            }
        }
        if (m == null) return false;
        m.instructions.clear(); m.tryCatchBlocks.clear(); m.localVariables = null;
        // (Consumer, Component, IChemicalCoolant) -> call oalgo$safeCreateStableTemp(this, consumer, comp, coolant)
        String coolantType = Type.getArgumentTypes(m.desc)[2].getDescriptor();
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeCreateStableTemp",
            "(L" + cn.name + ";Ljava/util/function/Consumer;Lnet/minecraft/network/chat/Component;" + coolantType + ")V", false));
        m.instructions.add(new InsnNode(RETURN));

        String coolantInternal = Type.getType(coolantType).getInternalName();
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeCreateStableTemp",
            "(L" + cn.name + ";Ljava/util/function/Consumer;Lnet/minecraft/network/chat/Component;" + coolantType + ")V", null, null);
        LabelNode done = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 3));
        h.instructions.add(new JumpInsnNode(IFNULL, done));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new VarInsnNode(ALOAD, 3));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, coolantInternal, "conductivity", "()D", true));
        h.instructions.add(new VarInsnNode(ALOAD, 3));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, coolantInternal, "thermalEnthalpy", "()D", true));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "createStableTempWidget",
            "(Ljava/util/function/Consumer;Lnet/minecraft/network/chat/Component;DD)V", false));
        h.instructions.add(done);
        h.instructions.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "java/util/function/Consumer", "net/minecraft/network/chat/Component", coolantInternal}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    // 6. PlaceMekanismRecipe.tryTransfer: target - stored -> stored - target
    static boolean isPlaceMekanismRecipePatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "tryTransfer", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && "Tried to transfer {} of {} out of slot: {}".equals(li.cst)) {
                // Walk back to ISUB; swap check: stored is loaded first
                AbstractInsnNode p = n;
                for (int i = 0; i < 20 && p != null; i++) {
                    if (p.getOpcode() == ISUB) {
                        // Look at the 2 ILOADs before ISUB: patched has stored (lower slot) first, wait — use marker!
                        return hasMethod(cn, "oalgo$s04_sign_fixed");
                    }
                    p = prevReal(p);
                }
            }
        }
        return false;
    }

    static boolean patchPlaceMekanismRecipe(ClassNode cn) {
        MethodNode m = findMethod(cn, "tryTransfer", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && "Tried to transfer {} of {} out of slot: {}".equals(li.cst)) {
                AbstractInsnNode p = prevReal(n);
                for (int i = 0; i < 20 && p != null; i++) {
                    if (p.getOpcode() == ISUB) {
                        AbstractInsnNode l2 = prevReal(p);
                        AbstractInsnNode l1 = prevReal(l2);
                        if (l1 instanceof VarInsnNode v1 && v1.getOpcode() == ILOAD
                            && l2 instanceof VarInsnNode v2 && v2.getOpcode() == ILOAD) {
                            int tmp = v1.var;
                            v1.var = v2.var;
                            v2.var = tmp;
                            addMarker(cn, "oalgo$s04_sign_fixed");
                            return true;
                        }
                    }
                    p = prevReal(p);
                }
            }
        }
        return false;
    }

    // 7. RecipeIngredientResolver.solveFor: remainingIndices.intIterator() -> info.ingredientsValidFor().intIterator()
    static boolean isRecipeIngredientResolverPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "solveFor", null);
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/ints/IntList".equals(mi.owner)
                && "intIterator".equals(mi.name) && "()Lit/unimi/dsi/fastutil/ints/IntIterator;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(n);
                return prev instanceof MethodInsnNode mp && "ingredientsValidFor".equals(mp.name);
            }
        }
        return false;
    }

    static boolean patchRecipeIngredientResolver(ClassNode cn) {
        MethodNode m = findMethod(cn, "solveFor", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/ints/IntList".equals(mi.owner)
                && "intIterator".equals(mi.name) && "()Lit/unimi/dsi/fastutil/ints/IntIterator;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(n);
                if (!(prev instanceof VarInsnNode pr && pr.getOpcode() == ALOAD)) continue;
                AbstractInsnNode k = prevReal(prev);
                for (int i = 0; i < 10 && k != null; i++) {
                    if (k instanceof MethodInsnNode mk && "ingredientsValidFor".equals(mk.name)) {
                        AbstractInsnNode obj = prevReal(k);
                        if (obj instanceof VarInsnNode vo && vo.getOpcode() == ALOAD) {
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(ALOAD, vo.var));
                            rep.add(new MethodInsnNode(INVOKEVIRTUAL, mk.owner, "ingredientsValidFor", "()Lit/unimi/dsi/fastutil/ints/IntList;", false));
                            m.instructions.insertBefore(prev, rep);
                            m.instructions.remove(prev);
                            return true;
                        }
                    }
                    k = prevReal(k);
                }
            }
        }
        return false;
    }

    // 8. ItemMekaTool.mineBlock: silkEnergy = silk ? silkEnergy : 0
    static boolean patchItemMekaTool(ClassNode cn) {
        MethodNode m = findMethod(cn, "mineBlock", null);
        // Pattern: mekaToolEnergyUsageSilk.get()I; istore <silkEnergy>; ... hasEnabled(SILK_TOUCH_UNIT)Z; istore <silk>
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "mekaToolEnergyUsageSilk".equals(fi.name)) {
                AbstractInsnNode get = nextReal(n);
                AbstractInsnNode stSilkE = nextReal(get);
                if (stSilkE instanceof VarInsnNode vsE && vsE.getOpcode() == ISTORE) {
                    int silkEVar = vsE.var;
                    // Walk forward to istore <silk> after hasEnabled
                    for (AbstractInsnNode k = stSilkE.getNext(); k != null; k = k.getNext()) {
                        if (k instanceof MethodInsnNode mk && "hasEnabled".equals(mk.name)) {
                            AbstractInsnNode stSilk = nextReal(k);
                            if (stSilk instanceof VarInsnNode vs && vs.getOpcode() == ISTORE) {
                                int silkVar = vs.var;
                                InsnList ins = new InsnList();
                                ins.add(new VarInsnNode(ILOAD, silkVar));
                                ins.add(new VarInsnNode(ILOAD, silkEVar));
                                ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$silkEnergyIfEnabled", "(ZI)I", false));
                                ins.add(new VarInsnNode(ISTORE, silkEVar));
                                m.instructions.insert(stSilk, ins);

                                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$silkEnergyIfEnabled", "(ZI)I", null, null);
                                LabelNode zero = new LabelNode();
                                h.instructions.add(new VarInsnNode(ILOAD, 0));
                                h.instructions.add(new JumpInsnNode(IFEQ, zero));
                                h.instructions.add(new VarInsnNode(ILOAD, 1));
                                h.instructions.add(new InsnNode(IRETURN));
                                h.instructions.add(zero);
                                h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{INTEGER, INTEGER}, 0, new Object[]{}));
                                h.instructions.add(new InsnNode(ICONST_0));
                                h.instructions.add(new InsnNode(IRETURN));
                                cn.methods.add(h);
                                return true;
                            }
                        }
                    }
                }
            }
        }
        return false;
    }

    // 9. TileEntityDigitalMiner: setReplace (pass subTransaction x2) + tryMineBlock (try/finally fallbackItemCollector)
    static boolean patchDigitalMiner(ClassNode cn) {
        MethodNode sr = findMethod(cn, "setReplace", null);
        int fixed = 0;
        // Local 5 is outer `transaction`, local 6 is `subTransaction` (verify via Transaction.open -> astore)
        int subSlot = -1;
        for (AbstractInsnNode n = sr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/neoforged/neoforge/transfer/transaction/Transaction".equals(mi.owner)
                && "open".equals(mi.name) && nextReal(n) instanceof VarInsnNode vs && vs.getOpcode() == ASTORE) {
                subSlot = vs.var;
                break;
            }
        }
        if (subSlot == -1) return false;
        for (AbstractInsnNode n = sr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "getReplace".equals(mi.name)) {
                AbstractInsnNode arg = prevReal(n);
                if (arg instanceof VarInsnNode va && va.getOpcode() == ALOAD && va.var != subSlot) {
                    va.var = subSlot;
                    fixed++;
                }
            }
        }
        boolean fin = wrapGlobalFlagFinally(cn, findMethod(cn, "tryMineBlock", null),
            "mekanism/common/CommonWorldTickHandler", "fallbackItemCollector", "Ljava/util/function/Predicate;",
            new InsnNode(ACONST_NULL));
        if (fixed == 2 && fin) {
            addMarker(cn, "oalgo$s04_miner_marker");
            return true;
        }
        return false;
    }

    // 10. TileEntityLaserTractorBeam.handleBreakBlock: try/finally fallbackItemCollector
    static boolean patchLaserTractorBeam(ClassNode cn) {
        boolean fin = wrapGlobalFlagFinally(cn, findMethod(cn, "handleBreakBlock", null),
            "mekanism/common/CommonWorldTickHandler", "fallbackItemCollector", "Ljava/util/function/Predicate;",
            new InsnNode(ACONST_NULL));
        if (fin) addMarker(cn, "oalgo$s04_finally_marker");
        return fin;
    }

    // 11. ItemBlockCardboardBox.onItemUseFirst: try/finally monitoringCardboardBox
    static boolean patchCardboardBox(ClassNode cn) {
        boolean fin = wrapGlobalFlagFinally(cn, findMethod(cn, "onItemUseFirst", null),
            "mekanism/common/CommonWorldTickHandler", "monitoringCardboardBox", "Z",
            new InsnNode(ICONST_0));
        if (fin) addMarker(cn, "oalgo$s04_finally_marker");
        return fin;
    }

    // 12. TileEntityFactory.getAllRecipesUsed: put -> addTo
    static boolean patchTileEntityFactory(ClassNode cn) {
        MethodNode m = findMethod(cn, "getAllRecipesUsed", "(Z)Lit/unimi/dsi/fastutil/objects/Reference2IntMap;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/objects/Reference2IntOpenHashMap".equals(mi.owner)
                && "put".equals(mi.name) && "(Ljava/lang/Object;I)I".equals(mi.desc)) {
                mi.name = "addTo";
                return true;
            }
        }
        return false;
    }

    // 13. DynamicBufferedNetwork.updateCapacity: this.capacity -> sum
    static boolean isDynamicBufferedNetworkPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "updateCapacity", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Long.valueOf(Long.MAX_VALUE).equals(li.cst)) {
                AbstractInsnNode nxt = nextReal(n);
                return nxt instanceof VarInsnNode vi && vi.getOpcode() == LLOAD;
            }
        }
        return false;
    }

    static boolean patchDynamicBufferedNetwork(ClassNode cn) {
        MethodNode m = findMethod(cn, "updateCapacity", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Long.valueOf(Long.MAX_VALUE).equals(li.cst)) {
                AbstractInsnNode a1 = nextReal(n);
                AbstractInsnNode a2 = nextReal(a1);
                if (a1 instanceof VarInsnNode va && va.getOpcode() == ALOAD && va.var == 0
                    && a2 instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && "capacity".equals(fi.name)) {
                    m.instructions.remove(a1);
                    m.instructions.set(a2, new VarInsnNode(LLOAD, 1)); // sum is local 1 (long)
                    return true;
                }
            }
        }
        return false;
    }

    // 14. FusionReactorMultiblockData.<init>: init maxWater/maxSteam for default injectionRate=2
    static boolean patchFusionReactor(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", null);
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$initWaterSteam", "(L" + cn.name + ";)V", false));
                init.instructions.insertBefore(n, ins);
                break;
            }
        }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$initWaterSteam", "(L" + cn.name + ";)V", null, null);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "injectionRate", "I"));
        h.instructions.add(new InsnNode(I2L));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "mekanism/generators/common/config/MekanismGeneratorsConfig", "generators", "Lmekanism/generators/common/config/GeneratorsConfig;"));
        h.instructions.add(new FieldInsnNode(GETFIELD, "mekanism/generators/common/config/GeneratorsConfig", "fusionWaterPerInjection", "Lmekanism/common/config/value/CachedLongValue;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "mekanism/common/config/value/CachedLongValue", "get", "()J", false));
        h.instructions.add(new InsnNode(LMUL));
        h.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "maxWater", "J"));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "injectionRate", "I"));
        h.instructions.add(new InsnNode(I2L));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "mekanism/generators/common/config/MekanismGeneratorsConfig", "generators", "Lmekanism/generators/common/config/GeneratorsConfig;"));
        h.instructions.add(new FieldInsnNode(GETFIELD, "mekanism/generators/common/config/GeneratorsConfig", "fusionSteamPerInjection", "Lmekanism/common/config/value/CachedLongValue;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "mekanism/common/config/value/CachedLongValue", "get", "()J", false));
        h.instructions.add(new InsnNode(LMUL));
        h.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "maxSteam", "J"));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    // 15. FissionReactorMultiblockData.setRateLimit: guard NaN/Inf
    static boolean patchFissionReactor(ClassNode cn) {
        MethodNode m = findMethod(cn, "setRateLimit", "(D)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "clamp".equals(mi.name) && "(DDD)D".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$clampFiniteRate";
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$clampFiniteRate", "(DDD)D", null, null);
                LabelNode ok = new LabelNode();
                h.instructions.add(new VarInsnNode(DLOAD, 0));
                h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
                h.instructions.add(new JumpInsnNode(IFNE, ok));
                h.instructions.add(new InsnNode(DCONST_0));
                h.instructions.add(new InsnNode(DRETURN));
                h.instructions.add(ok);
                h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{DOUBLE, DOUBLE, DOUBLE}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(DLOAD, 0));
                h.instructions.add(new VarInsnNode(DLOAD, 2));
                h.instructions.add(new VarInsnNode(DLOAD, 4));
                h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
                h.instructions.add(new InsnNode(DRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 16. GuiFissionReactorStats$1.getLevel: guard maxBurnRate == 0
    static boolean patchGuiFissionReactorStats(ClassNode cn) {
        MethodNode m = findMethod(cn, "getLevel", "()D");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == DDIV) {
                m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeRatio", "(DD)D", false));
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeRatio", "(DD)D", null, null);
                LabelNode zero = new LabelNode();
                h.instructions.add(new VarInsnNode(DLOAD, 2));
                h.instructions.add(new InsnNode(DCONST_0));
                h.instructions.add(new InsnNode(DCMPG));
                h.instructions.add(new JumpInsnNode(IFLE, zero));
                h.instructions.add(new VarInsnNode(DLOAD, 0));
                h.instructions.add(new VarInsnNode(DLOAD, 2));
                h.instructions.add(new InsnNode(DDIV));
                h.instructions.add(new InsnNode(DRETURN));
                h.instructions.add(zero);
                h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{DOUBLE, DOUBLE}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(DCONST_0));
                h.instructions.add(new InsnNode(DRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 17. GuiRadialSelector: parents.push -> addLast + clamp selectionDrawnPos
    static boolean patchGuiRadialSelector(ClassNode cn) {
        int pushes = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/Deque".equals(mi.owner) && "push".equals(mi.name) && "(Ljava/lang/Object;)V".equals(mi.desc)) {
                    mi.name = "addLast";
                    pushes++;
                }
            }
        }
        boolean clamped = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "get".equals(mi.name) && "(I)Ljava/lang/Object;".equals(mi.desc)) {
                    // Insert Math.clamp(idx, 0, modes.size() - 1) before get? Even simpler: helper oalgo$clampSelection(list, idx)
                    if (m.name.contains("extract") || m.name.contains("render")) {
                        mi.setOpcode(INVOKESTATIC);
                        mi.owner = cn.name;
                        mi.name = "oalgo$clampSelection";
                        mi.desc = "(Ljava/util/List;I)Ljava/lang/Object;";
                        mi.itf = false;
                        clamped = true;
                        break;
                    }
                }
            }
            if (clamped) break;
        }
        if (clamped) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$clampSelection", "(Ljava/util/List;I)Ljava/lang/Object;", null, null);
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new VarInsnNode(ILOAD, 1));
            h.instructions.add(new InsnNode(I2L));
            h.instructions.add(new InsnNode(ICONST_0));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            h.instructions.add(new InsnNode(ICONST_1));
            h.instructions.add(new InsnNode(ISUB));
            h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
            h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return pushes >= 1 && clamped;
    }

    // 18. StatUtils.wrapDegrees: guard angle >= 360.0F -> 0.0F
    static boolean patchStatUtils(ClassNode cn) {
        MethodNode m = findMethod(cn, "wrapDegrees", "(F)F");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == FRETURN) {
                m.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$clamp360", "(F)F", false));
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$clamp360", "(F)F", null, null);
                LabelNode ok = new LabelNode();
                h.instructions.add(new VarInsnNode(FLOAD, 0));
                h.instructions.add(new LdcInsnNode(360.0F));
                h.instructions.add(new InsnNode(FCMPG));
                h.instructions.add(new JumpInsnNode(IFLT, ok));
                h.instructions.add(new InsnNode(FCONST_0));
                h.instructions.add(new InsnNode(FRETURN));
                h.instructions.add(ok);
                h.instructions.add(new FrameNode(F_NEW, 1, new Object[]{FLOAT}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(FLOAD, 0));
                h.instructions.add(new InsnNode(FRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 19. GuiModuleScreen.scissorScreen: guiWidth() - relativeX -> relativeX + width
    static boolean patchGuiModuleScreen(ClassNode cn) {
        MethodNode m = findMethod(cn, "scissorScreen", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/client/gui/GuiGraphicsExtractor".equals(mi.owner)
                && "guiWidth".equals(mi.name) && "()I".equals(mi.desc)) {
                // Pattern: aload_1; invokevirtual guiWidth; aload_0; getfield relativeX; isub
                AbstractInsnNode pAl1 = prevReal(n);
                AbstractInsnNode nAl0 = nextReal(n);
                AbstractInsnNode nGf = nextReal(nAl0);
                AbstractInsnNode nSub = nextReal(nGf);
                if (pAl1 instanceof VarInsnNode vp && vp.getOpcode() == ALOAD
                    && nAl0 instanceof VarInsnNode va && va.getOpcode() == ALOAD && va.var == 0
                    && nGf instanceof FieldInsnNode fi && "relativeX".equals(fi.name)
                    && nSub != null && nSub.getOpcode() == ISUB) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new FieldInsnNode(GETFIELD, cn.name, "relativeX", "I"));
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new FieldInsnNode(GETFIELD, cn.name, "width", "I"));
                    rep.add(new InsnNode(IADD));
                    m.instructions.insertBefore(pAl1, rep);
                    m.instructions.remove(pAl1);
                    m.instructions.remove(n);
                    m.instructions.remove(nAl0);
                    m.instructions.remove(nGf);
                    m.instructions.remove(nSub);
                    addMarker(cn, "oalgo$s04_scissor_marker");
                    return true;
                }
            }
        }
        return false;
    }

    // 20. RadiationOverlay.render: 1881021952 + effect -> (effect << 24) | 0x701E1E
    static boolean patchRadiationOverlay(ClassNode cn) {
        MethodNode m = findMethod(cn, "render", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Integer.valueOf(1881021952).equals(li.cst)) {
                AbstractInsnNode nLoad = nextReal(n);
                AbstractInsnNode nAdd = nextReal(nLoad);
                if (nLoad instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && nAdd != null && nAdd.getOpcode() == IADD) {
                    m.instructions.remove(n);
                    m.instructions.set(nAdd, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$argbRad", "(I)I", false));
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$argbRad", "(I)I", null, null);
                    h.instructions.add(new VarInsnNode(ILOAD, 0));
                    h.instructions.add(new IntInsnNode(BIPUSH, 24));
                    h.instructions.add(new InsnNode(ISHL));
                    h.instructions.add(new LdcInsnNode(0x00701E1E));
                    h.instructions.add(new InsnNode(IOR));
                    h.instructions.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                    return true;
                }
            }
        }
        return false;
    }

    // 21. MekanismHUD.render: drawBackdrop height maxTextHeight -> start - 2
    static boolean patchMekanismHUD(ClassNode cn) {
        MethodNode m = findMethod(cn, "render", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "mekanism/client/gui/GuiUtils".equals(mi.owner) && "drawBackdrop".equals(mi.name)) {
                // Args: (graphics, mc, x, y, maxTextWidth, maxTextHeight, 1.0F)
                AbstractInsnNode fconst = prevReal(n); // 1.0F
                AbstractInsnNode hLoad = prevReal(fconst); // iload maxTextHeight
                // Locate `start`: `int y = yScale - start;` right before `iload start; isub; istore y`
                // Simpler: pass start - 2 where start is computed as `renderStrings.size() * 2 + count * 9` -> local before y
                if (hLoad instanceof VarInsnNode vh && vh.getOpcode() == ILOAD) {
                    // Find `istore y`: walk back to `int y = yScale - start` (iload yScale; iload start; isub; istore y)
                    int yVar = ((VarInsnNode) prevReal(prevReal(hLoad))).var;
                    for (AbstractInsnNode k = m.instructions.getFirst(); k != null; k = k.getNext()) {
                        if (k instanceof VarInsnNode vs && vs.getOpcode() == ISTORE && vs.var == yVar
                            && prevReal(k) != null && prevReal(k).getOpcode() == ISUB
                            && prevReal(prevReal(k)) instanceof VarInsnNode vStart && vStart.getOpcode() == ILOAD) {
                            int startVar = vStart.var;
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(ILOAD, startVar));
                            rep.add(new InsnNode(ICONST_2));
                            rep.add(new InsnNode(ISUB));
                            m.instructions.insertBefore(hLoad, rep);
                            m.instructions.remove(hLoad);
                            addMarker(cn, "oalgo$s04_hud_marker");
                            return true;
                        }
                    }
                }
            }
        }
        return false;
    }

    // 22. RenderFluidTank.extractRenderState: assign fluidScale BEFORE fluidTint
    static boolean isRenderFluidTankPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "extractRenderState", "(Lmekanism/common/tile/TileEntityFluidTank;Lmekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        int scaleIdx = -1, tintIdx = -1, i = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext(), i++) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD) {
                if ("fluidScale".equals(fi.name) && scaleIdx == -1) scaleIdx = i;
                if ("fluidTint".equals(fi.name) && tintIdx == -1) tintIdx = i;
            }
        }
        return scaleIdx != -1 && tintIdx != -1 && scaleIdx < tintIdx;
    }

    static boolean patchRenderFluidTank(ClassNode cn) {
        MethodNode m = findMethod(cn, "extractRenderState", "(Lmekanism/common/tile/TileEntityFluidTank;Lmekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        // Insert: state.fluidScale = fluid.isEmpty() ? 0.0F : tank.prevScale; right before `aload 2; aload 6; aload 2; getfield fluidScale; getColorARGB; putfield fluidTint`
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "fluidTint".equals(fi.name)) {
                AbstractInsnNode p = n;
                AbstractInsnNode startAl2 = null;
                for (int i = 0; i < 8 && p != null; i++) {
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 2) {
                        startAl2 = p;
                    }
                    p = prevReal(p);
                }
                if (startAl2 != null) {
                    InsnList ins = new InsnList();
                    LabelNode notEmpty = new LabelNode();
                    LabelNode storeScale = new LabelNode();
                    ins.add(new VarInsnNode(ALOAD, 2));
                    ins.add(new VarInsnNode(ALOAD, 6));
                    ins.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/fluid/FluidResource", "isEmpty", "()Z", false));
                    ins.add(new JumpInsnNode(IFEQ, notEmpty));
                    ins.add(new InsnNode(FCONST_0));
                    ins.add(new JumpInsnNode(GOTO, storeScale));
                    ins.add(notEmpty);
                    ins.add(new FrameNode(F_NEW, 7, new Object[]{
                        cn.name, "mekanism/common/tile/TileEntityFluidTank",
                        "mekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState",
                        FLOAT, "net/minecraft/world/phys/Vec3",
                        "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay",
                        "net/neoforged/neoforge/transfer/fluid/FluidResource"
                    }, 1, new Object[]{"mekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState"}));
                    ins.add(new VarInsnNode(ALOAD, 1));
                    ins.add(new FieldInsnNode(GETFIELD, "mekanism/common/tile/TileEntityFluidTank", "prevScale", "F"));
                    ins.add(storeScale);
                    ins.add(new FrameNode(F_NEW, 7, new Object[]{
                        cn.name, "mekanism/common/tile/TileEntityFluidTank",
                        "mekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState",
                        FLOAT, "net/minecraft/world/phys/Vec3",
                        "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay",
                        "net/neoforged/neoforge/transfer/fluid/FluidResource"
                    }, 2, new Object[]{"mekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState", FLOAT}));
                    ins.add(new FieldInsnNode(PUTFIELD, "mekanism/client/render/tileentity/RenderFluidTank$FluidTankRenderState", "fluidScale", "F"));
                    m.instructions.insertBefore(startAl2, ins);
                    return true;
                }
            }
        }
        return false;
    }

    // 23. GenHandler.generate: remove - 1 on Decoration.UNDERGROUND_ORES.ordinal()
    static boolean isGenHandlerPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "generate", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "UNDERGROUND_ORES".equals(fi.name)) {
                AbstractInsnNode ord = nextReal(n);
                AbstractInsnNode a = nextReal(ord);
                return !(a != null && a.getOpcode() == ICONST_1 && nextReal(a) != null && nextReal(a).getOpcode() == ISUB);
            }
        }
        return false;
    }

    static boolean patchGenHandler(ClassNode cn) {
        MethodNode m = findMethod(cn, "generate", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "UNDERGROUND_ORES".equals(fi.name)) {
                AbstractInsnNode ord = nextReal(n);
                AbstractInsnNode c1 = nextReal(ord);
                AbstractInsnNode sub = nextReal(c1);
                if (c1 != null && c1.getOpcode() == ICONST_1 && sub != null && sub.getOpcode() == ISUB) {
                    m.instructions.remove(c1);
                    m.instructions.remove(sub);
                    return true;
                }
            }
        }
        return false;
    }

    // 24. PacketHitBlockEffect.handle: null-check Minecraft.getInstance().level
    static boolean patchPacketHitBlockEffect(ClassNode cn) {
        MethodNode m = findMethod(cn, "handle", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/client/multiplayer/ClientLevel".equals(mi.owner)
                && "addBreakingBlockEffects".equals(mi.name)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$handleSafe";
                mi.desc = "(Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Z)V";
                mi.itf = false;
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$handleSafe",
                    "(Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Z)V", null, null);
                LabelNode done = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new JumpInsnNode(IFNULL, done));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new VarInsnNode(ALOAD, 2));
                h.instructions.add(new VarInsnNode(ILOAD, 3));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
                    "addBreakingBlockEffects", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Z)V", false));
                h.instructions.add(done);
                h.instructions.add(new FrameNode(F_NEW, 4, new Object[]{
                    "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/core/BlockPos", "net/minecraft/core/Direction", INTEGER
                }, 0, new Object[]{}));
                h.instructions.add(new InsnNode(RETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 25. TileEntityExtraFactory: deserialize->read, getTicksRequired 0->1, getScaledProgress guard <= 0
    static boolean patchParseUpgradeRead(ClassNode cn) {
        MethodNode m = findMethod(cn, "parseUpgradeData", null);
        if (m == null) return false;
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "mekanism/common/tile/component/ITileComponent".equals(mi.owner)
                && "deserialize".equals(mi.name)) {
                mi.name = "read";
                count++;
            }
        }
        return count > 0;
    }

    static boolean patchExtraFactory(ClassNode cn) {
        boolean r = patchParseUpgradeRead(cn);
        boolean t = false;
        MethodNode gt = findMethod(cn, "getTicksRequired", "()I");
        for (AbstractInsnNode n = gt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ICONST_0 && nextReal(n) != null && nextReal(n).getOpcode() == IRETURN) {
                gt.instructions.set(n, new InsnNode(ICONST_1));
                t = true;
                break;
            }
        }
        boolean s = false;
        MethodNode gs = findMethod(cn, "getScaledProgress", "(II)F");
        for (AbstractInsnNode n = gs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == FDIV) {
                gs.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeScaledProgress", "(FF)F", false));
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeScaledProgress", "(FF)F", null, null);
                LabelNode ok = new LabelNode();
                h.instructions.add(new VarInsnNode(FLOAD, 1));
                h.instructions.add(new InsnNode(FCONST_0));
                h.instructions.add(new InsnNode(FCMPG));
                h.instructions.add(new JumpInsnNode(IFGT, ok));
                h.instructions.add(new InsnNode(FCONST_0));
                h.instructions.add(new InsnNode(FRETURN));
                h.instructions.add(ok);
                h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{FLOAT, FLOAT}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(FLOAD, 0));
                h.instructions.add(new VarInsnNode(FLOAD, 1));
                h.instructions.add(new InsnNode(FDIV));
                h.instructions.add(new InsnNode(FRETURN));
                cn.methods.add(h);
                s = true;
                break;
            }
        }
        return r && t && s;
    }

    // 26. ExtraLogisticalTransporter.onConfigure: null-check getTransmitterNetwork + markForSave
    static boolean patchExtraTransporter(ClassNode cn) {
        MethodNode m = findMethod(cn, "onConfigure", null);
        boolean replaced = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "onChanged".equals(mi.name) && mi.owner.endsWith("PathfinderCache")) {
                String argType = Type.getArgumentTypes(mi.desc)[0].getDescriptor();
                String argInternal = Type.getType(argType).getInternalName();
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safePathfinderChanged";
                mi.desc = "(" + argType + "L" + cn.name + ";)V";
                mi.itf = false;
                m.instructions.insertBefore(n, new VarInsnNode(ALOAD, 0));

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safePathfinderChanged",
                    "(" + argType + "L" + cn.name + ";)V", null, null);
                LabelNode skip = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new JumpInsnNode(IFNULL, skip));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new MethodInsnNode(INVOKESTATIC, "mekanism/common/content/transporter/PathfinderCache",
                    "onChanged", "(" + argType + ")V", false));
                h.instructions.add(skip);
                h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{argInternal, cn.name}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getTransmitterTile", "()Lmekanism/common/tile/transmitter/TileEntityTransmitter;", false));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "mekanism/common/tile/transmitter/TileEntityTransmitter", "markForSave", "()V", false));
                h.instructions.add(new InsnNode(RETURN));
                cn.methods.add(h);
                replaced = true;
                break;
            }
        }
        return replaced;
    }

    // 27. TileEntityNaquadahReactorLogicAdapter.getRedstoneLevel: guard side == null
    static boolean patchNaquadahLogicAdapter(ClassNode cn) {
        MethodNode m = findMethod(cn, "getRedstoneLevel", "(Lnet/minecraft/core/Direction;)I");
        if (m == null) return false;
        LabelNode notNull = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(ALOAD, 1));
        pre.add(new JumpInsnNode(IFNONNULL, notNull));
        pre.add(new InsnNode(ICONST_0));
        pre.add(new InsnNode(IRETURN));
        pre.add(notNull);
        pre.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, "net/minecraft/core/Direction"}, 0, new Object[]{}));
        m.instructions.insert(pre);
        addMarker(cn, "oalgo$isOutsideOrNull");
        return true;
    }

    // 28. NaquadahReactorMultiblockData: init maxWater/maxSteam + only insert positive powerGen in transferHeat
    // Handles both unpatched and v1-patched (wrong CachedLongValue desc) classes cleanly.
    static boolean patchNaquadahReactor(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", null);
        boolean hasInitHook = hasCall(init, cn.name, "oalgo$initWaterSteam", "(L" + cn.name + ";)V");
        if (!hasInitHook) {
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == RETURN) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(ALOAD, 0));
                    ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$initWaterSteam", "(L" + cn.name + ";)V", false));
                    init.instructions.insertBefore(n, ins);
                    break;
                }
            }
        }
        cn.methods.removeIf(mn -> "oalgo$initWaterSteam".equals(mn.name));
        MethodNode hi = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$initWaterSteam", "(L" + cn.name + ";)V", null, null);
        hi.instructions.add(new VarInsnNode(ALOAD, 0));
        hi.instructions.add(new VarInsnNode(ALOAD, 0));
        hi.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "injectionRate", "I"));
        hi.instructions.add(new InsnNode(I2L));
        hi.instructions.add(new FieldInsnNode(GETSTATIC, "com/jerry/genextras/common/config/GeneratorsExtraConfig", "extraGenerators", "Lcom/jerry/genextras/common/config/ExtraGeneratorsConfig;"));
        hi.instructions.add(new FieldInsnNode(GETFIELD, "com/jerry/genextras/common/config/ExtraGeneratorsConfig", "reactorWaterPerInjection", "Lmekanism/common/config/value/CachedIntValue;"));
        hi.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "mekanism/common/config/value/CachedIntValue", "get", "()I", false));
        hi.instructions.add(new InsnNode(I2L));
        hi.instructions.add(new InsnNode(LMUL));
        hi.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "maxWater", "J"));
        hi.instructions.add(new VarInsnNode(ALOAD, 0));
        hi.instructions.add(new VarInsnNode(ALOAD, 0));
        hi.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "injectionRate", "I"));
        hi.instructions.add(new InsnNode(I2L));
        hi.instructions.add(new FieldInsnNode(GETSTATIC, "com/jerry/genextras/common/config/GeneratorsExtraConfig", "extraGenerators", "Lcom/jerry/genextras/common/config/ExtraGeneratorsConfig;"));
        hi.instructions.add(new FieldInsnNode(GETFIELD, "com/jerry/genextras/common/config/ExtraGeneratorsConfig", "reactorSteamPerInjection", "Lmekanism/common/config/value/CachedLongValue;"));
        hi.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "mekanism/common/config/value/CachedLongValue", "get", "()J", false));
        hi.instructions.add(new InsnNode(LMUL));
        hi.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "maxSteam", "J"));
        hi.instructions.add(new InsnNode(RETURN));
        cn.methods.add(hi);

        if (hasMethod(cn, "oalgo$insertPositive")) return true;
        boolean insOk = false;
        MethodNode th = findMethod(cn, "transferHeat", null);
        for (AbstractInsnNode n = th.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "insert".equals(mi.name) && mi.owner.contains("EnergyContainer")) {
                String ownerInternal = mi.owner;
                boolean itf = mi.itf;
                Type[] args = Type.getArgumentTypes(mi.desc);
                String ret = Type.getReturnType(mi.desc).getDescriptor();
                String newDesc = "(L" + ownerInternal + ";" + mi.desc.substring(1);
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$insertPositive";
                mi.desc = newDesc;
                mi.itf = false;
                MethodNode hp = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$insertPositive", newDesc, null, null);
                LabelNode pos = new LabelNode();
                hp.instructions.add(new VarInsnNode(ILOAD, 1));
                hp.instructions.add(new JumpInsnNode(IFGT, pos));
                hp.instructions.add(new InsnNode(ICONST_0));
                hp.instructions.add(new InsnNode(IRETURN));
                hp.instructions.add(pos);
                hp.instructions.add(new FrameNode(F_NEW, 4, new Object[]{ownerInternal, INTEGER, args[1].getInternalName(), args[2].getInternalName()}, 0, new Object[]{}));
                hp.instructions.add(new VarInsnNode(ALOAD, 0));
                hp.instructions.add(new VarInsnNode(ILOAD, 1));
                hp.instructions.add(new VarInsnNode(ALOAD, 2));
                hp.instructions.add(new VarInsnNode(ALOAD, 3));
                hp.instructions.add(new MethodInsnNode(itf ? INVOKEINTERFACE : INVOKEVIRTUAL, ownerInternal, "insert",
                    "(" + args[0].getDescriptor() + args[1].getDescriptor() + args[2].getDescriptor() + ")" + ret, itf));
                hp.instructions.add(new InsnNode(IRETURN));
                cn.methods.add(hp);
                insOk = true;
                break;
            }
        }
        return insOk;
    }

    // 29. ToggleWidget.animateToggle: stop() -> kill()
    static boolean patchToggleWidget(ClassNode cn) {
        MethodNode m = findMethod(cn, "animateToggle", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/hurts/shatterbyte/shatterlib/client/animation/Tween".equals(mi.owner)
                && "stop".equals(mi.name) && "()V".equals(mi.desc)) {
                mi.name = "kill";
                return true;
            }
        }
        return false;
    }

    // 30. MekaWeaponsUtils.getEnergyNeeded: energy *= ordinal only when ordinal > 0
    static boolean patchMekaWeaponsUtils(ClassNode cn) {
        MethodNode m = findMethod(cn, "getEnergyNeeded", null);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "ordinal".equals(mi.name) && "()I".equals(mi.desc)) {
                AbstractInsnNode i2l = nextReal(n);
                AbstractInsnNode lmul = nextReal(i2l);
                if (i2l != null && i2l.getOpcode() == I2L && lmul != null && lmul.getOpcode() == LMUL) {
                    m.instructions.remove(i2l);
                    m.instructions.set(lmul, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mulAttackOrdinal", "(JI)J", false));
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$mulAttackOrdinal", "(JI)J", null, null);
                    LabelNode pos = new LabelNode();
                    h.instructions.add(new VarInsnNode(ILOAD, 2));
                    h.instructions.add(new JumpInsnNode(IFGT, pos));
                    h.instructions.add(new VarInsnNode(LLOAD, 0));
                    h.instructions.add(new InsnNode(LRETURN));
                    h.instructions.add(pos);
                    h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{LONG, INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(LLOAD, 0));
                    h.instructions.add(new VarInsnNode(ILOAD, 2));
                    h.instructions.add(new InsnNode(I2L));
                    h.instructions.add(new InsnNode(LMUL));
                    h.instructions.add(new InsnNode(LRETURN));
                    cn.methods.add(h);
                    return true;
                }
            }
        }
        return false;
    }

    // 31. ItemMekaBow.releaseUsing: getDefaultCreativeAmmo only if ARROWENERGY_UNIT enabled
    // Handles both unpatched and v1-patched (wrong WeaponsModules/isModuleEnabled/getDefaultCreativeAmmo ABI) classes cleanly.
    static boolean patchItemMekaBow(ClassNode cn) {
        MethodNode m = findMethod(cn, "releaseUsing", null);
        boolean hooked = hasCall(m, cn.name, "oalgo$getBowAmmo", null);
        if (!hooked) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getDefaultCreativeAmmo".equals(mi.name)) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$getBowAmmo";
                    mi.desc = "(Lnet/minecraft/world/item/ProjectileWeaponItem;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;";
                    mi.itf = false;
                    hooked = true;
                    break;
                }
            }
        }
        if (!hooked) return false;
        cn.methods.removeIf(mn -> "oalgo$getBowAmmo".equals(mn.name));
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getBowAmmo",
            "(Lnet/minecraft/world/item/ProjectileWeaponItem;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;",
            null, null);
        LabelNode normalAmmo = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/entity/player/Player"));
        h.instructions.add(new JumpInsnNode(IFEQ, normalAmmo));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "meranha/mekaweapons/items/modules/WeaponsModules", "ARROWENERGY_UNIT", "Lmekanism/common/registration/impl/ModuleRegistryObject;"));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "meranha/mekaweapons/MekaWeaponsUtils", "isModuleEnabled",
            "(Lnet/minecraft/core/TypedInstance;Lnet/minecraft/core/Holder;)Z", false));
        h.instructions.add(new JumpInsnNode(IFEQ, normalAmmo));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/player/Player"));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ProjectileWeaponItem", "getDefaultCreativeAmmo",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
        h.instructions.add(new InsnNode(ARETURN));
        h.instructions.add(normalAmmo);
        h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{
            "net/minecraft/world/item/ProjectileWeaponItem", "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new VarInsnNode(ALOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getProjectile",
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
        h.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }

    // 32. ODECM_BlockEntity: onRightClick !isClientSide guard + startImplosion clamp radius <= 32
    static boolean patchODECM(ClassNode cn) {
        boolean a = false;
        MethodNode rc = findMethod(cn, "onRightClick", null);
        for (AbstractInsnNode n = rc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "forceBuild".equals(mi.name)) {
                String typeOwner = mi.owner;
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$forceBuildIfServer";
                mi.desc = "(L" + typeOwner + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;)V";
                mi.itf = false;
                // Remove CHECKCAST ServerLevel right before player load
                AbstractInsnNode p = prevReal(n); // player
                AbstractInsnNode cc = prevReal(p);
                if (cc instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "net/minecraft/server/level/ServerLevel".equals(ti.desc)) {
                    rc.instructions.remove(cc);
                }
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$forceBuildIfServer",
                    "(L" + typeOwner + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;)V", null, null);
                LabelNode done = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 2));
                h.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
                h.instructions.add(new JumpInsnNode(IFEQ, done));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new VarInsnNode(ALOAD, 2));
                h.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/server/level/ServerLevel"));
                h.instructions.add(new VarInsnNode(ALOAD, 3));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, typeOwner, "forceBuild",
                    "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;)V", false));
                h.instructions.add(done);
                h.instructions.add(new FrameNode(F_NEW, 4, new Object[]{typeOwner, "net/minecraft/core/BlockPos", "net/minecraft/world/level/Level", "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(RETURN));
                cn.methods.add(h);
                a = true;
                break;
            }
        }
        boolean b = false;
        MethodNode si = findMethod(cn, "startImplosion", "()V");
        for (AbstractInsnNode n = si.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "max".equals(mi.name) && "(II)I".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$clampImplosionRadius";
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$clampImplosionRadius", "(II)I", null, null);
                h.instructions.add(new VarInsnNode(ILOAD, 1));
                h.instructions.add(new InsnNode(I2L));
                h.instructions.add(new VarInsnNode(ILOAD, 0));
                h.instructions.add(new IntInsnNode(BIPUSH, 32));
                h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
                h.instructions.add(new InsnNode(IRETURN));
                cn.methods.add(h);
                b = true;
                break;
            }
        }
        return a && b;
    }

    // 33. ChemicalRefillModule$Compiled.execute: return rate[0] < origRate instead of false
    static boolean patchChemicalRefillModule(ClassNode cn) {
        MethodNode m = findMethod(cn, "execute", null);
        // rate array is local 5 (`int[] rate = new int[]{...};`)
        // Store origRate right after IASTORE creating rate[0], replace final ICONST_0; IRETURN with oalgo$didTransfer(rate, origRate)
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vs && vs.getOpcode() == ASTORE && vs.var == 5) {
                int origSlot = m.maxLocals;
                for (AbstractInsnNode k = m.instructions.getFirst(); k != null; k = k.getNext()) {
                    if (k instanceof VarInsnNode vk && vk.var + 1 > origSlot) origSlot = vk.var + 1;
                }
                InsnList save = new InsnList();
                save.add(new VarInsnNode(ALOAD, 5));
                save.add(new InsnNode(ICONST_0));
                save.add(new InsnNode(IALOAD));
                save.add(new VarInsnNode(ISTORE, origSlot));
                m.instructions.insert(n, save);

                // Replace LAST ICONST_0 before IRETURN (right after forEachItem)
                AbstractInsnNode lastRet = null;
                for (AbstractInsnNode k = n.getNext(); k != null; k = k.getNext()) {
                    if (k.getOpcode() == IRETURN && prevReal(k) != null && prevReal(k).getOpcode() == ICONST_0) {
                        lastRet = k;
                    }
                }
                if (lastRet == null) return false;
                AbstractInsnNode zero = prevReal(lastRet);
                InsnList ret = new InsnList();
                ret.add(new VarInsnNode(ALOAD, 5));
                ret.add(new VarInsnNode(ILOAD, origSlot));
                ret.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$didTransfer", "([II)Z", false));
                m.instructions.insertBefore(zero, ret);
                m.instructions.remove(zero);

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$didTransfer", "([II)Z", null, null);
                LabelNode no = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new InsnNode(ICONST_0));
                h.instructions.add(new InsnNode(IALOAD));
                h.instructions.add(new VarInsnNode(ILOAD, 1));
                h.instructions.add(new JumpInsnNode(IF_ICMPGE, no));
                h.instructions.add(new InsnNode(ICONST_1));
                h.instructions.add(new InsnNode(IRETURN));
                h.instructions.add(no);
                h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"[I", INTEGER}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(ICONST_0));
                h.instructions.add(new InsnNode(IRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 34. BuildCommand.destroy: cap BFS traversal at 4096 blocks (w3-log-5 #4248)
    static boolean patchBuildCommand(ClassNode cn) {
        MethodNode m = findMethod(cn, "destroy", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
        if (m == null) return false;
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner)
                && "add".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                // Only replace the neighbor loop Set.add (skip initial traversed.add(pos) which is followed by POP)
                AbstractInsnNode nxt = nextReal(n);
                if (nxt != null && nxt.getOpcode() == POP) continue;
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$addBounded";
                mi.desc = "(Ljava/util/Set;Ljava/lang/Object;)Z";
                mi.itf = false;
                replaced++;
            }
        }
        if (replaced != 1) return false;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$addBounded", "(Ljava/util/Set;Ljava/lang/Object;)Z", null, null);
        LabelNode full = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        h.instructions.add(new IntInsnNode(SIPUSH, 4096));
        h.instructions.add(new JumpInsnNode(IF_ICMPGE, full));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        h.instructions.add(new InsnNode(IRETURN));
        h.instructions.add(full);
        h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"java/util/Set", "java/lang/Object"}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(h);
        return true;
    }

    // 35. PacketQIOFillCraftingWindow.decode: bounds-check all client-controlled counts/slots
    static boolean patchPacketQIOFillCraftingWindow(ClassNode cn) {
        MethodNode m = findMethod(cn, "decode", "(Lio/netty/buffer/ByteBuf;)Lmekanism/common/network/to_server/qio/PacketQIOFillCraftingWindow;");
        if (m == null) return false;
        int[][] checks = {
            {4, 0, 9},    // slotCount
            {7, 0, 8},    // targetSlot
            {8, 0, 891},  // subSourceCount
            {11, -1, 44}, // sourceSlot
            {12, 1, 891}, // count
        };
        int found = 0;
        for (int[] c : checks) {
            int var = c[0], min = c[1], max = c[2];
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == var) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(ILOAD, var));
                    ins.add(new IntInsnNode(BIPUSH, min));
                    ins.add(new IntInsnNode(SIPUSH, max));
                    ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$checkRange", "(III)V", false));
                    m.instructions.insert(n, ins);
                    found++;
                    break;
                }
            }
        }
        if (found != checks.length) return false;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$checkRange", "(III)V", null, null);
        LabelNode bad = new LabelNode();
        LabelNode ok = new LabelNode();
        h.instructions.add(new VarInsnNode(ILOAD, 0));
        h.instructions.add(new VarInsnNode(ILOAD, 1));
        h.instructions.add(new JumpInsnNode(IF_ICMPLT, bad));
        h.instructions.add(new VarInsnNode(ILOAD, 0));
        h.instructions.add(new VarInsnNode(ILOAD, 2));
        h.instructions.add(new JumpInsnNode(IF_ICMPLE, ok));
        h.instructions.add(bad);
        h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        h.instructions.add(new TypeInsnNode(NEW, "java/lang/IllegalArgumentException"));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new LdcInsnNode("Invalid QIO crafting window transfer parameter"));
        h.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        h.instructions.add(new InsnNode(ATHROW));
        h.instructions.add(ok);
        h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    // 36. RenderUtils.renderTilingTexture: swap vStart (15) and uEnd (18) for MC 26.4 9-arg blit(u0, u1, v0, v1)
    static boolean isRenderUtilsPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "renderTilingTexture", null);
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "blit".equals(mi.name) && "(Lnet/minecraft/resources/Identifier;IIIIFFFF)V".equals(mi.desc)) {
                AbstractInsnNode v1 = prevReal(n); // 19
                AbstractInsnNode b = prevReal(v1); // should be 15 when patched
                AbstractInsnNode a = prevReal(b);  // should be 18 when patched
                return a instanceof VarInsnNode va && va.var == 18 && b instanceof VarInsnNode vb && vb.var == 15;
            }
        }
        return false;
    }

    static boolean patchRenderUtils(ClassNode cn) {
        MethodNode m = findMethod(cn, "renderTilingTexture", null);
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "blit".equals(mi.name) && "(Lnet/minecraft/resources/Identifier;IIIIFFFF)V".equals(mi.desc)) {
                AbstractInsnNode v1 = prevReal(n);
                AbstractInsnNode uEnd = prevReal(v1);
                AbstractInsnNode vStart = prevReal(uEnd);
                if (vStart instanceof VarInsnNode vs && vs.getOpcode() == FLOAD && vs.var == 15
                    && uEnd instanceof VarInsnNode ue && ue.getOpcode() == FLOAD && ue.var == 18) {
                    vs.var = 18;
                    ue.var = 15;
                    return true;
                }
            }
        }
        return false;
    }

    // 37. ShakeData.update: short-circuit durationMillis <= 0L + expose oalgo$isFinished()
    static boolean patchShakeData(ClassNode cn) {
        MethodNode m = findMethod(cn, "update", "()Lorg/joml/Vector2f;");
        if (m == null) return false;
        LabelNode ok = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new FieldInsnNode(GETFIELD, cn.name, "durationMillis", "J"));
        pre.add(new InsnNode(LCONST_0));
        pre.add(new InsnNode(LCMP));
        pre.add(new JumpInsnNode(IFGT, ok));
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new InsnNode(ICONST_1));
        pre.add(new FieldInsnNode(PUTFIELD, cn.name, "isFinished", "Z"));
        pre.add(new TypeInsnNode(NEW, "org/joml/Vector2f"));
        pre.add(new InsnNode(DUP));
        pre.add(new InsnNode(FCONST_0));
        pre.add(new InsnNode(FCONST_0));
        pre.add(new MethodInsnNode(INVOKESPECIAL, "org/joml/Vector2f", "<init>", "(FF)V", false));
        pre.add(new InsnNode(ARETURN));
        pre.add(ok);
        pre.add(new FrameNode(F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        m.instructions.insert(pre);

        MethodNode gf = new MethodNode(ACC_PUBLIC, "oalgo$isFinished", "()Z", null, null);
        gf.instructions.add(new VarInsnNode(ALOAD, 0));
        gf.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "isFinished", "Z"));
        gf.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(gf);
        return true;
    }

    // 38. ShakeSystem.updateAll: remove finished ShakeData entries via ConcurrentHashMap.remove(target, data)
    static boolean patchShakeSystem(ClassNode cn) {
        MethodNode m = findMethod(cn, "updateAll", "()V");
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/hurts/shatterbyte/shatterlib/client/shake/Shakeable".equals(mi.owner)
                && "setShakeOffset".equals(mi.name) && "(Lorg/joml/Vector2f;)V".equals(mi.desc)) {
                // Find data local variable from previous data.update() -> astore <dataVar>
                int dataVar = -1;
                for (AbstractInsnNode k = prevReal(n); k != null; k = prevReal(k)) {
                    if (k instanceof MethodInsnNode mk && "it/hurts/shatterbyte/shatterlib/client/shake/ShakeData".equals(mk.owner)
                        && "update".equals(mk.name)) {
                        AbstractInsnNode obj = prevReal(k);
                        if (obj instanceof VarInsnNode vo && vo.getOpcode() == ALOAD) {
                            dataVar = vo.var;
                            break;
                        }
                    }
                }
                if (dataVar == -1) return false;
                m.instructions.insertBefore(n, new VarInsnNode(ALOAD, dataVar));
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$applyOrRemove";
                mi.desc = "(Lit/hurts/shatterbyte/shatterlib/client/shake/Shakeable;Lorg/joml/Vector2f;Lit/hurts/shatterbyte/shatterlib/client/shake/ShakeData;)V";
                mi.itf = false;

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$applyOrRemove",
                    "(Lit/hurts/shatterbyte/shatterlib/client/shake/Shakeable;Lorg/joml/Vector2f;Lit/hurts/shatterbyte/shatterlib/client/shake/ShakeData;)V",
                    null, null);
                LabelNode keep = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "it/hurts/shatterbyte/shatterlib/client/shake/Shakeable",
                    "setShakeOffset", "(Lorg/joml/Vector2f;)V", true));
                h.instructions.add(new VarInsnNode(ALOAD, 2));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/hurts/shatterbyte/shatterlib/client/shake/ShakeData",
                    "oalgo$isFinished", "()Z", false));
                h.instructions.add(new JumpInsnNode(IFEQ, keep));
                h.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "ACTIVE_SHAKES", "Ljava/util/Map;"));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(ALOAD, 2));
                h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
                h.instructions.add(new InsnNode(POP));
                h.instructions.add(keep);
                h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{
                    "it/hurts/shatterbyte/shatterlib/client/shake/Shakeable", "org/joml/Vector2f",
                    "it/hurts/shatterbyte/shatterlib/client/shake/ShakeData"
                }, 0, new Object[]{}));
                h.instructions.add(new InsnNode(RETURN));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }

    // 39. Tween.step: cap infinite-loop 0-tick tweens to 1 wrap per step() call (goto loopStart -> goto returnTrue)
    static boolean isTweenPatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "step", "()Z");
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "currentStep".equals(fi.name)) {
                AbstractInsnNode al0 = nextReal(n);
                AbstractInsnNode st = nextReal(al0);
                AbstractInsnNode jmp = nextReal(st);
                if (st instanceof MethodInsnNode mi && "startTweeners".equals(mi.name)
                    && jmp != null && jmp.getOpcode() == ICONST_1 && nextReal(jmp) != null && nextReal(jmp).getOpcode() == IRETURN) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchTween(ClassNode cn) {
        MethodNode m = findMethod(cn, "step", "()Z");
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "currentStep".equals(fi.name)) {
                AbstractInsnNode al0 = nextReal(n);
                AbstractInsnNode st = nextReal(al0);
                AbstractInsnNode jmp = nextReal(st);
                if (st instanceof MethodInsnNode mi && "startTweeners".equals(mi.name)
                    && jmp instanceof JumpInsnNode ji && ji.getOpcode() == GOTO) {
                    AbstractInsnNode after = nextReal(jmp);
                    if (after != null && after.getOpcode() == ICONST_1) {
                        m.instructions.remove(jmp);
                        return true;
                    }
                }
            }
        }
        return false;
    }

    // 40. InterfaceBlockEntity.onUpdateServer: persist mutated ItemStack copy back to slot via Transaction.openRoot
    static boolean patchInterfaceBlockEntity(ClassNode cn) {
        MethodNode m = findMethod(cn, "onUpdateServer", null);
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "com/folumo/mekanism_lasers/common/item/RemoteControlItem".equals(mi.owner)
                && "switchLaserMode".equals(mi.name)) {
                m.instructions.insertBefore(n, new VarInsnNode(ALOAD, 5)); // slot (IInventorySlot)
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$switchAndSave";
                mi.desc = "(Lcom/folumo/mekanism_lasers/common/item/RemoteControlItem;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lmekanism/api/inventory/IInventorySlot;)V";
                mi.itf = false;

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$switchAndSave",
                    "(Lcom/folumo/mekanism_lasers/common/item/RemoteControlItem;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lmekanism/api/inventory/IInventorySlot;)V",
                    null, null);
                LabelNode tryStart = new LabelNode();
                LabelNode tryEnd = new LabelNode();
                LabelNode catchAll = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new VarInsnNode(ALOAD, 2));
                h.instructions.add(new VarInsnNode(ALOAD, 3));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "com/folumo/mekanism_lasers/common/item/RemoteControlItem",
                    "switchLaserMode", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;)V", false));
                h.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction",
                    "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false));
                h.instructions.add(new VarInsnNode(ASTORE, 5));
                h.instructions.add(tryStart);
                h.instructions.add(new VarInsnNode(ALOAD, 4));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemResource",
                    "of", "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/item/ItemResource;", false));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "count", "()I", false));
                h.instructions.add(new InsnNode(I2L));
                h.instructions.add(new VarInsnNode(ALOAD, 5));
                h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "mekanism/api/inventory/IInventorySlot",
                    "setContents", "(Lnet/neoforged/neoforge/transfer/resource/Resource;JLnet/neoforged/neoforge/transfer/transaction/TransactionContext;)V", true));
                h.instructions.add(new VarInsnNode(ALOAD, 5));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false));
                h.instructions.add(tryEnd);
                h.instructions.add(new VarInsnNode(ALOAD, 5));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
                h.instructions.add(new InsnNode(RETURN));
                h.instructions.add(catchAll);
                h.instructions.add(new FrameNode(F_NEW, 6, new Object[]{
                    "com/folumo/mekanism_lasers/common/item/RemoteControlItem",
                    "net/minecraft/world/item/ItemStack",
                    "net/minecraft/world/level/Level",
                    "net/minecraft/world/entity/player/Player",
                    "mekanism/api/inventory/IInventorySlot",
                    "net/neoforged/neoforge/transfer/transaction/Transaction"
                }, 1, new Object[]{"java/lang/Throwable"}));
                h.instructions.add(new VarInsnNode(ASTORE, 6));
                h.instructions.add(new VarInsnNode(ALOAD, 5));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
                h.instructions.add(new VarInsnNode(ALOAD, 6));
                h.instructions.add(new InsnNode(ATHROW));
                h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));
                cn.methods.add(h);
                return true;
            }
        }
        return false;
    }
}
"""


def _compile_helper(work_dir: Path, javac: str, asm_cp: str) -> None:
    src = work_dir / "PatchS04Mek.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(work_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def _run_helper(work_dir: Path, java: str, asm_cp: str, mode: str, in_dir: Path, out_dir: Path) -> subprocess.CompletedProcess[str]:
    cp = os.pathsep.join([str(work_dir), asm_cp])
    return subprocess.run([java, "-cp", cp, "PatchS04Mek", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def _check_jar(jar_path: Path) -> int:
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="s04mek_chk_") as tmp:
        td = Path(tmp)
        in_dir, out_dir = td / "in", td / "out"
        _compile_helper(td, javac, asm_cp)
        _extract_targets(jar_path, in_dir)
        res = _run_helper(td, java, asm_cp, "check", in_dir, out_dir)
        print(res.stdout, end="")
        if res.stderr:
            print(res.stderr, end="", file=sys.stderr)
        return res.returncode


def _apply_jar(jar_path: Path) -> tuple[bool, dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="s04mek_app_") as tmp:
        td = Path(tmp)
        in_dir, out_dir = td / "in", td / "out"
        _compile_helper(td, javac, asm_cp)
        _extract_targets(jar_path, in_dir)
        res = _run_helper(td, java, asm_cp, "apply", in_dir, out_dir)
        print(res.stdout, end="")
        if res.returncode != 0:
            raise RuntimeError(f"PatchS04Mek apply failed:\n{res.stderr}")
        repls: dict[str, bytes] = {}
        changed = False
        for rel in TARGET_CLASSES:
            old_b = (in_dir / rel).read_bytes()
            new_b = (out_dir / rel).read_bytes()
            if new_b != old_b:
                repls[rel] = new_b
                changed = True
        if changed:
            rewrite_jar_atomic(jar_path, repls)
        verify_zip_integrity(jar_path)
        return changed, repls


def _check_jij_and_dups(jar_path: Path) -> tuple[int, list[str], str | None]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        return dups, bad_jij, zf.testzip()


def _self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s04mek_st_") as tmp:
        td = Path(tmp)
        j1, j2 = td / "copy1.jar", td / "copy2.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        neg_ok = (_check_jar(j1) == 1)
        _apply_jar(j1)
        h1 = sha256_file(j1)
        chk1 = (_check_jar(j1) == 0)

        changed2, _ = _apply_jar(j1)
        h1b = sha256_file(j1)
        idem_ok = (not changed2) and (h1 == h1b) and chk1

        _apply_jar(j2)
        h2 = sha256_file(j2)
        det_ok = (h1 == h2)

        dups, bad_jij, tzip = _check_jij_and_dups(j1)
        print(f"SELF-TEST: IDEM={idem_ok} DET={det_ok} NEG={neg_ok} testzip={tzip} dups={dups} bad_jij={bad_jij} sha256={h1}")
        if not (idem_ok and det_ok and neg_ok and tzip is None and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    jar_path = args.jar.resolve()
    if args.check:
        sys.exit(_check_jar(jar_path))
    if args.self_test:
        _self_test(jar_path)
        return
    before_sha = sha256_file(jar_path)
    changed, repls = _apply_jar(jar_path)
    after_sha = sha256_file(jar_path)
    dups, bad_jij, tzip = _check_jij_and_dups(jar_path)
    print(f"DONE changed={changed} modified_classes={len(repls)} before={before_sha} after={after_sha} size={jar_path.stat().st_size} testzip={tzip} dups={dups} bad_jij={bad_jij}")


if __name__ == "__main__":
    main()
