#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Neon XHigh UI / Menus / JEI /
JourneyMap / FTB / QoL-Bundle / IPN / Nourished / GuideME deep bug hunt (MC 26.4).

Confirmed bytecode-proven defects fixed (30 classes across 10 JARs, 37 bugs):

  1. QoL-Bundle-26.4.jar (3 classes, 5 bugs):
     - tallestegg/guardvillagers/common/entities/GuardContainer.class (quickMoveStack):
       * Adds missing `!this.getSlot(0).hasItem()` check before attempting helmet slot 0
         transfer (matching chest/slot 1) so shift-clicking a second helmet falls through.
       * Retargets hotbar <-> main inventory and fallback `moveItemStackTo` success branches
         from `return ItemStack.EMPTY` to the cleanup block (`slot.set(EMPTY)` /
         `slot.setChanged()` / `return copy`), fixing desynced 0-count stacks on shift-click.
       * Fixes empty fallback range `moveItemStackTo(stack, L7, L7, false)` -> `[L6, L8)`.
     - de/maxhenkel/easyvillagers/gui/InventoryViewerContainer.class (getInventorySize):
       * Replaces hardcoded `return 12` with `Math.max(0, this.slots.size() - 36)` so
         `ContainerBase.quickMoveStack` boundaries match actual villager/armor slot counts
         when no villager is present or inventory has fewer than 8 slots.
     - net/nicguzzo/wands/client/screens/BlueprintSelectorScreen.class (keyPressed):
       * Replaces stale GLFW-only `keycode() == 256` escape check with
         `oalgo$isEscapeKey(KeyEvent)` matching SDL3 `KEY_ESCAPE` (41), `KEYCODE_ESCAPE`
         (27), and legacy 256 (aligned with WandScreen / WandToolScreen).

  2. InventoryProfilesNext-neoforge-26.4-2.3.9.jar (3 classes, 4 P0 crashes):
     - org/anti_ad/mc/ipnext/item/ItemTypeExtensionsKt.class:
       * `getPotionName`: replaces unguarded `Optional.get()` with `Optional.orElse(null)`
         (already followed by null-check), preventing `NoSuchElementException` on custom
         potions / tipped arrows with `PotionContents.potion() == Optional.empty()`.
       * `get(enchantments)`: replaces unguarded `Holder.unwrapKey().get()` with safe
         `oalgo$putEnchantment` helper that skips direct/unregistered `Holder<Enchantment>`.
     - org/anti_ad/mc/ipnext/item/rule/natives/DefinedNativeRulesKt.class:
       * `potion_name_delegate$lambda$0`: replaces unguarded `Optional.get()` with
         `Optional.orElse(null)`.
     - org/anti_ad/mc/ipnext/item/NbtUtils$WrappedTag.class:
       * `getAsNumber` & `getAsDouble`: replaces unguarded `NumericTag.asDouble().get()`
         with `Optional.orElse(null)`.

  3. libIPN-neoforge-26.4-6.10.0.jar (1 class, 1 crash):
     - org/anti_ad/mc/alias/village/VillageExKt.class (`get(professionId)(Holder)`):
       * Replaces unguarded `Holder.unwrapKey().get()` with `oalgo$safeProfessionId`
         returning `"none"` for direct/unregistered `Holder<VillagerProfession>`.

  4. journeymap-neoforge-26.4-6.0.12.jar (6 classes, 9 bugs):
     - journeymap/client/texture/IgnSkin.class:
       * Replaces unsynchronized `Maps.newHashMap()` caches (`faceImageCache`,
         `nativeImageCache`) with `ConcurrentHashMap` (mutated from async worker thread).
       * Adds 30s per-UUID cooldown (`oalgo$skinAttempts` capped at 4096 entries) and
         null-safe `lambda$getFace$0` cache insertion (closing replaced images), stopping
         per-frame (60-240x/s) async skin lookup storms on default Steve/Alex/offline skins.
       * Closes temporary off-heap `NativeImage copy` before returning from `cropToFace`
         (fixes native memory leak on every cropped skin).
     - journeymap/client/model/block/BiomeMD$CacheLoader.class (`load`):
       * Null-guards `Minecraft.getInstance()` / `mc.level` before `registryAccess()`
         (which sat outside the try/catch), returning `BiomeMD.THE_VOID`.
     - journeymap/common/helper/BiomeHelper.class (`getBiomeFromResource`, `getBiomeResource`):
       * Null-guards `mc.level` and checks `Optional.isPresent()` (returning `null` instead
         of NPE / `NoSuchElementException`).
     - journeymap/client/ui/component/screens/ScrollPaneScreen.class (`display`):
       * Guards `this.items == null || this.items.isEmpty()` before `this.items.get(0)`.
     - journeymap/client/ui/waypointmanager/group/GroupPanel.class (`setSelected`):
       * Returns early if `opt.isEmpty() && getRootSlots().isEmpty()`, preventing
         `NoSuchElementException` from `getRootSlots().getFirst()`.
     - journeymap/client/waypoint/ClientWaypointDAO.class:
       * Guards `getCompound(...).get()` in `decodeWaypoints`, `guidExistsInGroups`, and
         `guidExistsInWaypoints` with `oalgo$unwrapCompound`.
       * Wraps `Files.move(..., REPLACE_EXISTING)` in `save(boolean)` with Windows NTFS
         exponential-backoff retry + copy/delete fallback (`oalgo$moveWithRetry`).

  5. FTB-Suite-26.4.jar (6 classes, 6 bugs):
     - dev/ftb/mods/ftblibrary/client/config/gui/EditConfigScreen.class (`onInit`),
       EditConfigListScreen.class (`onInit`),
       dev/ftb/mods/ftblibrary/client/config/editable/EditableEnum$EnumSelectScreen.class (`onInit`),
       dev/ftb/mods/ftblibrary/client/config/gui/EditStringConfigOverlay.class (`<init>`):
       * Replaces `Math.clamp(long, int, int)` with `oalgo$safeClamp` (`if (max < min) return min;`)
         so resizing smaller or minimizing the window never throws `IllegalArgumentException`.
     - dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen$ButtonNBTMap.class (`addMouseOverText`, `toNBT`):
       * Replaces unguarded `ListTag.getString(i).orElseThrow()` + `mc.level.registryAccess()`
         with null/empty-safe `oalgo$deserializeListEntry`.
     - dev/ftb/mods/ftbquests/quest/ImageClickAction.class (`showRecipes`):
       * Guards `BuiltInRegistries.ITEM.get(id).orElseThrow()` (previously uncaught
         `NoSuchElementException` on unknown/removed item IDs since catch only caught
         `IdentifierException`).

  6. ftb-ultimine-neoforge-26.4.0.6.jar (1 class, 2 bugs):
     - dev/ftb/mods/ftbultimine/client/FTBUltimineClient.class:
       * `setShape`: null-guards `ClientUtils.getClientPlayer()` before `sendOverlayMessage`.
       * `isMenuSneaking`: replaces `keyBindUltimine.getDefaultKey()` with `.getKey()` so
         rebinding Ultimine to LShift/RShift works properly.

  7. JEI-Suite-26.4.jar (5 classes, 5 bugs):
     - mezz/jei/gui/overlay/ingredients/IngredientGridKeyboardNavigation.class (`navigate`):
       * Returns `false` if `this.grid.getFocusedSlot().isEmpty()` instead of throwing
         `NoSuchElementException` via `.orElseThrow()`.
     - mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipe.class (`getMinXpReward`):
       * Uses `oalgo$firstOrEmpty(List)` instead of unguarded `getFirst()` on `topInputs`
         and `bottomInputs`.
     - jeresources/util/VillagersHelper.class (`getPoiBlocks(Predicate)`):
       * Returns `Set.of()` when `findFirst()` is empty instead of `NoSuchElementException`.
     - net/mehvahdjukaar/jeed/plugin/jei/ingredient/EffectInstanceHelper.class (`getIdentifier`):
       * Guards `Holder.unwrapKey().get()` with `BuiltInRegistries.MOB_EFFECT.getKey` and
         `"jeed:unknown"` fallback.
     - net/mehvahdjukaar/jeed/common/EffectInfo.class (`computeItemProviders`, `getDescription`,
       and 3 comparator lambdas):
       * Replaces all 8 unguarded `Holder.unwrapKey().get().identifier()` sequences with
         `oalgo$holderId(Holder)`.

  8. Quark-Suite-26.4.jar (2 classes, 2 bugs):
     - org/violetmoon/zeta/integration/ZetaJeiPlugin.class (`registerRecipes`):
       * Null-guards `Minecraft.getInstance().level` before `registryAccess()` during
         async JEI reload/disconnect (preserves existing `oalgo$W4S14` marker).
     - org/violetmoon/quark/integration/jei/InfluenceEntry.class (`getBoostBook`,
       `getDampenBook`, `getAssociatedBooks`):
       * Replaces unguarded `Optional.get()` with `Optional.orElse(ItemStack.EMPTY)` /
         `Optional.orElse(List.of())` when `initializeBooks()` skipped due to null `mc.level`.

  9. Nourished-Suite-26.4.jar (2 classes, 2 bugs):
     - dev/marie/framework/client/config/importexport/MariesLibExportScreen.class (`init`):
       * Calls `this.rows.clear()` at start of `init()` to prevent stale duplicate checkbox
         rows accumulating on window resize.
     - dev/maire/nourished/client/ClientEvents$InventoryDietButton.class (`extractContents`):
       * Dynamically repositions button clear of the vanilla Recipe Book panel when toggled
         open, and restores its closed-state X (preserving `ContainerUiLayoutGuard`
         placement) when closed.

 10. AE2-Suite-26.4.jar (guideme/** ONLY; 1 class, 1 bug):
     - guideme/internal/screen/GuideScrollbar.class (`getThumbHeight`):
       * Replaces `Math.clamp(val, 32, this.height)` with `oalgo$safeClampThumb`
         (`if (max <= 0) return 0; if (max < min) return max;`) preventing
         `IllegalArgumentException` when GuideME window height < 32 or minimized.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES`),
explicit `Opcodes.F_NEW` stack-map frames, `CheckClassAdapter`, and `BasicVerifier`.

Usage:
  py -B port/tools/patch_xhbh_ui_menus_26_4.py --check <jar_or_dir> [...]
  py -B port/tools/patch_xhbh_ui_menus_26_4.py --apply <jar_or_dir> [...]
  py -B port/tools/patch_xhbh_ui_menus_26_4.py --self-test <jar_or_dir> [...]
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

# Jar filename -> tuple of internal .class paths patched in that JAR.
TARGETS: dict[str, tuple[str, ...]] = {
    "QoL-Bundle-26.4.jar": (
        "tallestegg/guardvillagers/common/entities/GuardContainer.class",
        "de/maxhenkel/easyvillagers/gui/InventoryViewerContainer.class",
        "net/nicguzzo/wands/client/screens/BlueprintSelectorScreen.class",
    ),
    "InventoryProfilesNext-neoforge-26.4-2.3.9.jar": (
        "org/anti_ad/mc/ipnext/item/ItemTypeExtensionsKt.class",
        "org/anti_ad/mc/ipnext/item/rule/natives/DefinedNativeRulesKt.class",
        "org/anti_ad/mc/ipnext/item/NbtUtils$WrappedTag.class",
    ),
    "libIPN-neoforge-26.4-6.10.0.jar": (
        "org/anti_ad/mc/alias/village/VillageExKt.class",
    ),
    "journeymap-neoforge-26.4-6.0.12.jar": (
        "journeymap/client/texture/IgnSkin.class",
        "journeymap/client/model/block/BiomeMD$CacheLoader.class",
        "journeymap/common/helper/BiomeHelper.class",
        "journeymap/client/ui/component/screens/ScrollPaneScreen.class",
        "journeymap/client/ui/waypointmanager/group/GroupPanel.class",
        "journeymap/client/waypoint/ClientWaypointDAO.class",
    ),
    "FTB-Suite-26.4.jar": (
        "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigScreen.class",
        "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigListScreen.class",
        "dev/ftb/mods/ftblibrary/client/config/editable/EditableEnum$EnumSelectScreen.class",
        "dev/ftb/mods/ftblibrary/client/config/gui/EditStringConfigOverlay.class",
        "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen$ButtonNBTMap.class",
        "dev/ftb/mods/ftbquests/quest/ImageClickAction.class",
    ),
    "ftb-ultimine-neoforge-26.4.0.6.jar": (
        "dev/ftb/mods/ftbultimine/client/FTBUltimineClient.class",
    ),
    "JEI-Suite-26.4.jar": (
        "mezz/jei/gui/overlay/ingredients/IngredientGridKeyboardNavigation.class",
        "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipe.class",
        "jeresources/util/VillagersHelper.class",
        "net/mehvahdjukaar/jeed/plugin/jei/ingredient/EffectInstanceHelper.class",
        "net/mehvahdjukaar/jeed/common/EffectInfo.class",
    ),
    "Quark-Suite-26.4.jar": (
        "org/violetmoon/zeta/integration/ZetaJeiPlugin.class",
        "org/violetmoon/quark/integration/jei/InfluenceEntry.class",
    ),
    "Nourished-Suite-26.4.jar": (
        "dev/marie/framework/client/config/importexport/MariesLibExportScreen.class",
        "dev/maire/nourished/client/ClientEvents$InventoryDietButton.class",
    ),
    "AE2-Suite-26.4.jar": (
        "guideme/internal/screen/GuideScrollbar.class",
    ),
}

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchXhbhUiMenus {

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            throw new IllegalArgumentException(
                "Usage: PatchXhbhUiMenus <check|apply> <inDir> <outDir> <classPath> [...]"
            );
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        int patched = 0;
        int alreadyOk = 0;
        List<String> notes = new ArrayList<>();

        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path inFile = inDir.resolve(rel);
            byte[] input = Files.readAllBytes(inFile);
            ClassNode cn = readClass(input);

            boolean isPatched = checkClass(rel, cn);
            if ("check".equals(mode)) {
                if (isPatched) {
                    alreadyOk++;
                } else {
                    pending++;
                    notes.add("PENDING:" + rel);
                }
            } else if ("apply".equals(mode)) {
                if (isPatched) {
                    alreadyOk++;
                    notes.add("OK:" + rel);
                } else {
                    boolean changed = applyClass(rel, cn);
                    if (!changed) {
                        throw new IllegalStateException("applyClass returned changed=false for unpatched " + rel);
                    }
                    byte[] output = writeAndVerify(cn, rel);
                    ClassNode verifyCn = readClass(output);
                    if (!checkClass(rel, verifyCn)) {
                        throw new IllegalStateException("Post-apply checkClass returned false for " + rel);
                    }
                    Path outFile = outDir.resolve(rel);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, output);
                    patched++;
                    notes.add("PATCHED:" + rel);
                }
            } else {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }
        }

        System.out.println(
            "mode=" + mode + " ok=" + alreadyOk + " patched=" + patched + " pending=" + pending
            + " details=" + String.join(",", notes)
        );
        if ("check".equals(mode) && pending > 0) {
            System.exit(1);
        }
    }

    static ClassNode readClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // 1. CheckClassAdapter structural check (no classloading of game types)
        ClassReader cr = new ClassReader(out);
        ClassNode checked = new ClassNode();
        CheckClassAdapter cca = new CheckClassAdapter(checked, true);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);

        // 2. BasicVerifier dataflow check across every method
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(checked.name, mn);
            } catch (Exception e) {
                StringWriter sw = new StringWriter();
                e.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + label + "::" + mn.name + mn.desc + "\n" + sw, e
                );
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return m;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == opcode && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) {
            n = n.getPrevious();
        }
        return n;
    }

    // ==================== DISPATCH ====================

    static boolean checkClass(String rel, ClassNode cn) {
        return switch (rel) {
            case "tallestegg/guardvillagers/common/entities/GuardContainer.class" -> checkGuardContainer(cn);
            case "de/maxhenkel/easyvillagers/gui/InventoryViewerContainer.class" -> checkInventoryViewer(cn);
            case "net/nicguzzo/wands/client/screens/BlueprintSelectorScreen.class" -> checkBlueprintSelector(cn);
            case "org/anti_ad/mc/ipnext/item/ItemTypeExtensionsKt.class" -> checkIpnItemTypeExt(cn);
            case "org/anti_ad/mc/ipnext/item/rule/natives/DefinedNativeRulesKt.class" -> checkIpnDefinedRules(cn);
            case "org/anti_ad/mc/ipnext/item/NbtUtils$WrappedTag.class" -> checkIpnWrappedTag(cn);
            case "org/anti_ad/mc/alias/village/VillageExKt.class" -> checkLibIpnVillageEx(cn);
            case "journeymap/client/texture/IgnSkin.class" -> checkJmIgnSkin(cn);
            case "journeymap/client/model/block/BiomeMD$CacheLoader.class" -> checkJmBiomeMdLoader(cn);
            case "journeymap/common/helper/BiomeHelper.class" -> checkJmBiomeHelper(cn);
            case "journeymap/client/ui/component/screens/ScrollPaneScreen.class" -> checkJmScrollPane(cn);
            case "journeymap/client/ui/waypointmanager/group/GroupPanel.class" -> checkJmGroupPanel(cn);
            case "journeymap/client/waypoint/ClientWaypointDAO.class" -> checkJmWaypointDao(cn);
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigScreen.class" ->
                checkSafeClampClass(cn, "onInit", "()Z");
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigListScreen.class" ->
                checkSafeClampClass(cn, "onInit", "()Z");
            case "dev/ftb/mods/ftblibrary/client/config/editable/EditableEnum$EnumSelectScreen.class" ->
                checkSafeClampClass(cn, "onInit", "()Z");
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditStringConfigOverlay.class" ->
                checkSafeClampClass(
                    cn, "<init>",
                    "(Ldev/ftb/mods/ftblibrary/client/gui/widget/Panel;"
                    + "Ldev/ftb/mods/ftblibrary/client/config/editable/EditableStringifiedConfig;"
                    + "Ldev/ftb/mods/ftblibrary/client/config/ConfigCallback;"
                    + "Lnet/minecraft/network/chat/Component;)V"
                );
            case "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen$ButtonNBTMap.class" -> checkFtbNbtEditorMap(cn);
            case "dev/ftb/mods/ftbquests/quest/ImageClickAction.class" -> checkFtbImageClickAction(cn);
            case "dev/ftb/mods/ftbultimine/client/FTBUltimineClient.class" -> checkFtbUltimineClient(cn);
            case "mezz/jei/gui/overlay/ingredients/IngredientGridKeyboardNavigation.class" -> checkJeiGridNav(cn);
            case "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipe.class" -> checkJeiGrindstone(cn);
            case "jeresources/util/VillagersHelper.class" -> checkJerVillagersHelper(cn);
            case "net/mehvahdjukaar/jeed/plugin/jei/ingredient/EffectInstanceHelper.class" -> checkJeedEffectHelper(cn);
            case "net/mehvahdjukaar/jeed/common/EffectInfo.class" -> checkJeedEffectInfo(cn);
            case "org/violetmoon/zeta/integration/ZetaJeiPlugin.class" -> checkZetaJeiPlugin(cn);
            case "org/violetmoon/quark/integration/jei/InfluenceEntry.class" -> checkQuarkInfluenceEntry(cn);
            case "dev/marie/framework/client/config/importexport/MariesLibExportScreen.class" -> checkMariesExportScreen(cn);
            case "dev/maire/nourished/client/ClientEvents$InventoryDietButton.class" -> checkNourishedDietButton(cn);
            case "guideme/internal/screen/GuideScrollbar.class" -> checkGuideScrollbar(cn);
            default -> throw new IllegalArgumentException("Unknown target class: " + rel);
        };
    }

    static boolean applyClass(String rel, ClassNode cn) {
        return switch (rel) {
            case "tallestegg/guardvillagers/common/entities/GuardContainer.class" -> applyGuardContainer(cn);
            case "de/maxhenkel/easyvillagers/gui/InventoryViewerContainer.class" -> applyInventoryViewer(cn);
            case "net/nicguzzo/wands/client/screens/BlueprintSelectorScreen.class" -> applyBlueprintSelector(cn);
            case "org/anti_ad/mc/ipnext/item/ItemTypeExtensionsKt.class" -> applyIpnItemTypeExt(cn);
            case "org/anti_ad/mc/ipnext/item/rule/natives/DefinedNativeRulesKt.class" -> applyIpnDefinedRules(cn);
            case "org/anti_ad/mc/ipnext/item/NbtUtils$WrappedTag.class" -> applyIpnWrappedTag(cn);
            case "org/anti_ad/mc/alias/village/VillageExKt.class" -> applyLibIpnVillageEx(cn);
            case "journeymap/client/texture/IgnSkin.class" -> applyJmIgnSkin(cn);
            case "journeymap/client/model/block/BiomeMD$CacheLoader.class" -> applyJmBiomeMdLoader(cn);
            case "journeymap/common/helper/BiomeHelper.class" -> applyJmBiomeHelper(cn);
            case "journeymap/client/ui/component/screens/ScrollPaneScreen.class" -> applyJmScrollPane(cn);
            case "journeymap/client/ui/waypointmanager/group/GroupPanel.class" -> applyJmGroupPanel(cn);
            case "journeymap/client/waypoint/ClientWaypointDAO.class" -> applyJmWaypointDao(cn);
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigScreen.class" ->
                applySafeClampClass(cn, "onInit", "()Z");
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigListScreen.class" ->
                applySafeClampClass(cn, "onInit", "()Z");
            case "dev/ftb/mods/ftblibrary/client/config/editable/EditableEnum$EnumSelectScreen.class" ->
                applySafeClampClass(cn, "onInit", "()Z");
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditStringConfigOverlay.class" ->
                applySafeClampClass(
                    cn, "<init>",
                    "(Ldev/ftb/mods/ftblibrary/client/gui/widget/Panel;"
                    + "Ldev/ftb/mods/ftblibrary/client/config/editable/EditableStringifiedConfig;"
                    + "Ldev/ftb/mods/ftblibrary/client/config/ConfigCallback;"
                    + "Lnet/minecraft/network/chat/Component;)V"
                );
            case "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen$ButtonNBTMap.class" -> applyFtbNbtEditorMap(cn);
            case "dev/ftb/mods/ftbquests/quest/ImageClickAction.class" -> applyFtbImageClickAction(cn);
            case "dev/ftb/mods/ftbultimine/client/FTBUltimineClient.class" -> applyFtbUltimineClient(cn);
            case "mezz/jei/gui/overlay/ingredients/IngredientGridKeyboardNavigation.class" -> applyJeiGridNav(cn);
            case "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipe.class" -> applyJeiGrindstone(cn);
            case "jeresources/util/VillagersHelper.class" -> applyJerVillagersHelper(cn);
            case "net/mehvahdjukaar/jeed/plugin/jei/ingredient/EffectInstanceHelper.class" -> applyJeedEffectHelper(cn);
            case "net/mehvahdjukaar/jeed/common/EffectInfo.class" -> applyJeedEffectInfo(cn);
            case "org/violetmoon/zeta/integration/ZetaJeiPlugin.class" -> applyZetaJeiPlugin(cn);
            case "org/violetmoon/quark/integration/jei/InfluenceEntry.class" -> applyQuarkInfluenceEntry(cn);
            case "dev/marie/framework/client/config/importexport/MariesLibExportScreen.class" -> applyMariesExportScreen(cn);
            case "dev/maire/nourished/client/ClientEvents$InventoryDietButton.class" -> applyNourishedDietButton(cn);
            case "guideme/internal/screen/GuideScrollbar.class" -> applyGuideScrollbar(cn);
            default -> throw new IllegalArgumentException("Unknown target class: " + rel);
        };
    }

    // ==================== 1. GuardContainer ====================

    static final String GUARD_QMS_DESC =
        "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;";

    static LabelNode findGuardCleanupLabel(MethodNode mn) {
        // Locate LabelNode immediately preceding `aload 5; invokevirtual ItemStack.isEmpty()Z`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/item/ItemStack")
                    && mi.name.equals("isEmpty")
                    && mi.desc.equals("()Z")) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                    for (AbstractInsnNode p = prev.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof LabelNode ln) {
                            return ln;
                        }
                        if (p.getOpcode() >= 0) {
                            break;
                        }
                    }
                }
            }
        }
        return null;
    }

    static List<MethodInsnNode> findGuardTailMoves(MethodNode mn) {
        // Find moveItemStackTo calls after `istore 8`
        boolean seenIstore8 = false;
        List<MethodInsnNode> moves = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 8) {
                seenIstore8 = true;
            }
            if (seenIstore8 && n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("moveItemStackTo")
                    && mi.desc.equals("(Lnet/minecraft/world/item/ItemStack;IIZ)Z")) {
                moves.add(mi);
            }
        }
        return moves;
    }

    static JumpInsnNode findGuardSlot0MayPlaceIfeq(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_0) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                if (n1 instanceof MethodInsnNode m1 && m1.name.equals("getSlot")
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 5
                        && n3 instanceof MethodInsnNode m3 && m3.name.equals("mayPlace")
                        && n4 instanceof JumpInsnNode j4 && j4.getOpcode() == Opcodes.IFEQ) {
                    return j4;
                }
            }
        }
        return null;
    }

    static boolean guardHasSlot0HasItem(JumpInsnNode slot0Ifeq) {
        AbstractInsnNode a0 = nextReal(slot0Ifeq.getNext());
        AbstractInsnNode a1 = a0 == null ? null : nextReal(a0.getNext());
        AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext());
        AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext());
        AbstractInsnNode a4 = a3 == null ? null : nextReal(a3.getNext());
        return a0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
            && a1 != null && a1.getOpcode() == Opcodes.ICONST_0
            && a2 instanceof MethodInsnNode m2 && m2.name.equals("getSlot")
            && a3 instanceof MethodInsnNode m3 && m3.name.equals("hasItem")
            && a4 instanceof JumpInsnNode j4 && j4.getOpcode() == Opcodes.IFNE && j4.label == slot0Ifeq.label;
    }

    static boolean checkGuardContainer(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "quickMoveStack", GUARD_QMS_DESC);
        LabelNode cleanup = findGuardCleanupLabel(mn);
        JumpInsnNode slot0Ifeq = findGuardSlot0MayPlaceIfeq(mn);
        List<MethodInsnNode> tailMoves = findGuardTailMoves(mn);
        if (cleanup == null || slot0Ifeq == null || tailMoves.size() != 3) {
            throw new IllegalStateException("GuardContainer.quickMoveStack structure mismatch");
        }
        if (!guardHasSlot0HasItem(slot0Ifeq)) {
            return false;
        }
        for (MethodInsnNode mv : tailMoves) {
            AbstractInsnNode nxt = nextReal(mv.getNext());
            if (!(nxt instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFNE || j.label != cleanup) {
                return false;
            }
        }
        // 3rd tail move must load var 6 and var 8 (not 7, 7)
        MethodInsnNode mv3 = tailMoves.get(2);
        AbstractInsnNode boolConst = prevReal(mv3.getPrevious());
        AbstractInsnNode endVar = boolConst == null ? null : prevReal(boolConst.getPrevious());
        AbstractInsnNode startVar = endVar == null ? null : prevReal(endVar.getPrevious());
        if (!(startVar instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ILOAD && sv.var == 6)
                || !(endVar instanceof VarInsnNode ev && ev.getOpcode() == Opcodes.ILOAD && ev.var == 8)) {
            return false;
        }
        return true;
    }

    static boolean applyGuardContainer(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "quickMoveStack", GUARD_QMS_DESC);
        LabelNode cleanup = findGuardCleanupLabel(mn);
        JumpInsnNode slot0Ifeq = findGuardSlot0MayPlaceIfeq(mn);
        List<MethodInsnNode> tailMoves = findGuardTailMoves(mn);
        if (cleanup == null || slot0Ifeq == null || tailMoves.size() != 3) {
            throw new IllegalStateException("GuardContainer.quickMoveStack structure mismatch");
        }
        if (!guardHasSlot0HasItem(slot0Ifeq)) {
            InsnList add = new InsnList();
            add.add(new VarInsnNode(Opcodes.ALOAD, 0));
            add.add(new InsnNode(Opcodes.ICONST_0));
            add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSlot", "(I)Lnet/minecraft/world/inventory/Slot;", false));
            add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "hasItem", "()Z", false));
            add.add(new JumpInsnNode(Opcodes.IFNE, slot0Ifeq.label));
            mn.instructions.insert(slot0Ifeq, add);
        }
        LabelNode oldEmptyLabel = null;
        for (MethodInsnNode mv : tailMoves) {
            AbstractInsnNode nxt = nextReal(mv.getNext());
            if (!(nxt instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFNE) {
                throw new IllegalStateException("Expected IFNE after GuardContainer moveItemStackTo");
            }
            if (j.label != cleanup) {
                oldEmptyLabel = j.label;
                j.label = cleanup;
            }
        }
        MethodInsnNode mv3 = tailMoves.get(2);
        AbstractInsnNode boolConst = prevReal(mv3.getPrevious());
        AbstractInsnNode endVar = prevReal(boolConst.getPrevious());
        AbstractInsnNode startVar = prevReal(endVar.getPrevious());
        if (!(startVar instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ILOAD)
                || !(endVar instanceof VarInsnNode ev && ev.getOpcode() == Opcodes.ILOAD)) {
            throw new IllegalStateException("Unexpected GuardContainer fallback moveItemStackTo args");
        }
        sv.var = 6;
        ev.var = 8;
        // Clean up unreachable `oldEmptyLabel: getstatic EMPTY; areturn` if unreferenced
        if (oldEmptyLabel != null) {
            boolean referenced = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.label == oldEmptyLabel) {
                    referenced = true;
                    break;
                }
            }
            if (!referenced) {
                AbstractInsnNode cur = oldEmptyLabel;
                while (cur != null && cur != cleanup) {
                    AbstractInsnNode next = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = next;
                }
            }
        }
        return true;
    }

    // ==================== 2. InventoryViewerContainer ====================

    static boolean checkInventoryViewer(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getInventorySize", "()I");
        return hasMethodCall(mn, Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I");
    }

    static boolean applyInventoryViewer(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getInventorySize", "()I");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lnet/minecraft/core/NonNullList;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 36));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // ==================== 3. BlueprintSelectorScreen ====================

    static boolean checkBlueprintSelector(ClassNode cn) {
        MethodNode kp = requireMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        return findMethod(cn, "oalgo$isEscapeKey", "(Lnet/minecraft/client/input/KeyEvent;)Z") != null
            && hasMethodCall(kp, Opcodes.INVOKESTATIC, cn.name, "oalgo$isEscapeKey", "(Lnet/minecraft/client/input/KeyEvent;)Z");
    }

    static boolean applyBlueprintSelector(ClassNode cn) {
        MethodNode kp = requireMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        if (findMethod(cn, "oalgo$isEscapeKey", "(Lnet/minecraft/client/input/KeyEvent;)Z") == null) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$isEscapeKey",
                "(Lnet/minecraft/client/input/KeyEvent;)Z",
                null, null
            );
            LabelNode lTrue = new LabelNode();
            InsnList il = helper.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "key", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 41));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "keycode", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 27));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTrue));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTrue));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lTrue);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/client/input/KeyEvent"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
        }
        boolean replaced = false;
        for (AbstractInsnNode n = kp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 256) {
                AbstractInsnNode prev = prevReal(ii.getPrevious());
                AbstractInsnNode next = nextReal(ii.getNext());
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2
                        && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$isEscapeKey",
                        "(Lnet/minecraft/client/input/KeyEvent;)Z", false
                    ));
                    rep.add(new JumpInsnNode(Opcodes.IFEQ, ji.label));
                    kp.instructions.insertBefore(vi, rep);
                    kp.instructions.remove(vi);
                    kp.instructions.remove(ii);
                    kp.instructions.remove(ji);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Could not find keycode == 256 in BlueprintSelectorScreen.keyPressed");
        }
        return true;
    }

    // ==================== 4-6. InventoryProfilesNext ====================

    static boolean replaceOptionalGetWithOrElseNull(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/util/Optional")
                    && mi.name.equals("get")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse",
                    "(Ljava/lang/Object;)Ljava/lang/Object;", false
                ));
                mn.instructions.insertBefore(mi, rep);
                mn.instructions.remove(mi);
                count++;
            }
            n = next;
        }
        return count > 0;
    }

    static boolean checkIpnItemTypeExt(ClassNode cn) {
        MethodNode mPot = requireMethod(cn, "getPotionName", "(Lorg/anti_ad/mc/ipnext/item/ItemType;)Ljava/lang/String;");
        MethodNode mEnc = requireMethod(cn, "get(enchantments)", "(Lorg/anti_ad/mc/ipnext/item/ItemType;)Ljava/util/Map;");
        boolean potOk = !hasMethodCall(mPot, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")
            && hasMethodCall(mPot, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;");
        boolean encOk = findMethod(cn, "oalgo$putEnchantment", "(Ljava/util/Map;Ljava/lang/Object;)V") != null
            && hasMethodCall(mEnc, Opcodes.INVOKESTATIC, cn.name, "oalgo$putEnchantment", "(Ljava/util/Map;Ljava/lang/Object;)V");
        return potOk && encOk;
    }

    static boolean applyIpnItemTypeExt(ClassNode cn) {
        MethodNode mPot = requireMethod(cn, "getPotionName", "(Lorg/anti_ad/mc/ipnext/item/ItemType;)Ljava/lang/String;");
        MethodNode mEnc = requireMethod(cn, "get(enchantments)", "(Lorg/anti_ad/mc/ipnext/item/ItemType;)Ljava/util/Map;");
        if (hasMethodCall(mPot, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")) {
            replaceOptionalGetWithOrElseNull(mPot);
        }
        if (findMethod(cn, "oalgo$putEnchantment", "(Ljava/util/Map;Ljava/lang/Object;)V") == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$putEnchantment",
                "(Ljava/util/Map;Ljava/lang/Object;)V",
                null, null
            );
            LabelNode lRet = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "it/unimi/dsi/fastutil/objects/Object2IntMap$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2IntMap$Entry",
                "getKey", "()Ljava/lang/Object;", true
            ));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder",
                "unwrapKey", "()Ljava/util/Optional;", true
            ));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2IntMap$Entry",
                "getIntValue", "()I", true
            ));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/Map",
                "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true
            ));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(
                Opcodes.F_NEW, 4,
                new Object[]{
                    "java/util/Map", "java/lang/Object",
                    "it/unimi/dsi/fastutil/objects/Object2IntMap$Entry", "java/util/Optional"
                },
                0, new Object[]{}
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        if (!hasMethodCall(mEnc, Opcodes.INVOKESTATIC, cn.name, "oalgo$putEnchantment", "(Ljava/util/Map;Ljava/lang/Object;)V")) {
            // Find `astore 2` right after `Iterator.next()` and `pop` right after `Map.put`
            AbstractInsnNode startAfter = null;
            AbstractInsnNode endInclusive = null;
            for (AbstractInsnNode n = mEnc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("next")) {
                    AbstractInsnNode st = nextReal(mi.getNext());
                    if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                        startAfter = st;
                    }
                }
                if (startAfter != null && n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("put")) {
                    AbstractInsnNode pop = nextReal(mi.getNext());
                    if (pop != null && pop.getOpcode() == Opcodes.POP) {
                        endInclusive = pop;
                        break;
                    }
                }
            }
            if (startAfter == null || endInclusive == null) {
                throw new IllegalStateException("Could not locate loop body in ItemTypeExtensionsKt.get(enchantments)");
            }
            AbstractInsnNode cur = startAfter.getNext();
            while (cur != null && cur != endInclusive) {
                AbstractInsnNode nxt = cur.getNext();
                if (!(cur instanceof LineNumberNode)) {
                    mEnc.instructions.remove(cur);
                }
                cur = nxt;
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
            rep.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$putEnchantment", "(Ljava/util/Map;Ljava/lang/Object;)V", false
            ));
            mEnc.instructions.insertBefore(endInclusive, rep);
            mEnc.instructions.remove(endInclusive);
        }
        return true;
    }

    static boolean checkIpnDefinedRules(ClassNode cn) {
        MethodNode mn = requireMethod(
            cn, "potion_name_delegate$lambda$0",
            "(Lorg/anti_ad/mc/ipnext/item/rule/Rule;Lorg/anti_ad/mc/ipnext/item/ItemType;)Ljava/lang/String;"
        );
        return !hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")
            && hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;");
    }

    static boolean applyIpnDefinedRules(ClassNode cn) {
        MethodNode mn = requireMethod(
            cn, "potion_name_delegate$lambda$0",
            "(Lorg/anti_ad/mc/ipnext/item/rule/Rule;Lorg/anti_ad/mc/ipnext/item/ItemType;)Ljava/lang/String;"
        );
        return replaceOptionalGetWithOrElseNull(mn);
    }

    static boolean checkIpnWrappedTag(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "getAsNumber", "()Ljava/lang/Number;");
        MethodNode m2 = requireMethod(cn, "getAsDouble", "()D");
        return !hasMethodCall(m1, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")
            && hasMethodCall(m1, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;")
            && !hasMethodCall(m2, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")
            && hasMethodCall(m2, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;");
    }

    static boolean applyIpnWrappedTag(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "getAsNumber", "()Ljava/lang/Number;");
        MethodNode m2 = requireMethod(cn, "getAsDouble", "()D");
        boolean c1 = replaceOptionalGetWithOrElseNull(m1);
        boolean c2 = replaceOptionalGetWithOrElseNull(m2);
        return c1 || c2;
    }

    // ==================== 7. libIPN VillageExKt ====================

    static boolean checkLibIpnVillageEx(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "get(professionId)", "(Lnet/minecraft/core/Holder;)Ljava/lang/String;");
        return findMethod(cn, "oalgo$safeProfessionId", "(Lnet/minecraft/core/Holder;)Ljava/lang/String;") != null
            && hasMethodCall(mn, Opcodes.INVOKESTATIC, cn.name, "oalgo$safeProfessionId", "(Lnet/minecraft/core/Holder;)Ljava/lang/String;");
    }

    static boolean applyLibIpnVillageEx(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "get(professionId)", "(Lnet/minecraft/core/Holder;)Ljava/lang/String;");
        if (findMethod(cn, "oalgo$safeProfessionId", "(Lnet/minecraft/core/Holder;)Ljava/lang/String;") == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$safeProfessionId",
                "(Lnet/minecraft/core/Holder;)Ljava/lang/String;",
                null, null
            );
            LabelNode lEmpty = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/core/Holder", "java/util/Optional"}, 0, new Object[]{}));
            il.add(new LdcInsnNode("none"));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("<this>"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics",
            "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$safeProfessionId",
            "(Lnet/minecraft/core/Holder;)Ljava/lang/String;", false
        ));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ==================== 8. JourneyMap IgnSkin ====================

    static boolean checkJmIgnSkin(ClassNode cn) {
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode getFace = requireMethod(cn, "getFace", "(Lcom/mojang/authlib/GameProfile;)Ljourneymap/client/texture/JmDynamicTexture;");
        MethodNode lam = requireMethod(cn, "lambda$getFace$0", "(Lcom/mojang/authlib/GameProfile;Lcom/mojang/authlib/GameProfile;)V");
        MethodNode crop = requireMethod(cn, "cropToFace", "(Lcom/mojang/blaze3d/platform/NativeImage;)Lcom/mojang/blaze3d/platform/NativeImage;");
        return hasField(cn, "oalgo$skinAttempts")
            && !hasMethodCall(clinit, Opcodes.INVOKESTATIC, "com/google/common/collect/Maps", "newHashMap", "()Ljava/util/HashMap;")
            && hasMethodCall(getFace, Opcodes.INVOKESTATIC, cn.name, "oalgo$shouldResolveSkin", "(Ljava/util/UUID;)Z")
            && hasMethodCall(lam, Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V")
            && hasMethodCall(crop, Opcodes.INVOKESTATIC, cn.name, "oalgo$closeQuietly", "(Lcom/mojang/blaze3d/platform/NativeImage;)V");
    }

    static boolean applyJmIgnSkin(ClassNode cn) {
        // 1. Add oalgo$skinAttempts field
        if (!hasField(cn, "oalgo$skinAttempts")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$skinAttempts", "Ljava/util/Map;", null, null
            ));
        }

        // 2. Patch <clinit>: Maps.newHashMap() -> new ConcurrentHashMap(), init oalgo$skinAttempts
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int replacedMaps = 0;
        boolean initedAttempts = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("com/google/common/collect/Maps")
                    && mi.name.equals("newHashMap")
                    && mi.desc.equals("()Ljava/util/HashMap;")) {
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
                clinit.instructions.insertBefore(mi, rep);
                clinit.instructions.remove(mi);
                replacedMaps++;
            } else if (n instanceof FieldInsnNode fi && fi.name.equals("oalgo$skinAttempts")) {
                initedAttempts = true;
            }
            n = nxt;
        }
        if (!initedAttempts) {
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    ret = n;
                    break;
                }
            }
            if (ret == null) {
                throw new IllegalStateException("Missing RETURN in IgnSkin.<clinit>");
            }
            InsnList add = new InsnList();
            add.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
            add.add(new InsnNode(Opcodes.DUP));
            add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            add.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$skinAttempts", "Ljava/util/Map;"));
            clinit.instructions.insertBefore(ret, add);
        }

        // 3. Add oalgo$shouldResolveSkin(UUID)Z (30s cooldown, max 4096 entries)
        if (findMethod(cn, "oalgo$shouldResolveSkin", "(Ljava/util/UUID;)Z") == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$shouldResolveSkin", "(Ljava/util/UUID;)Z", null, null
            );
            LabelNode lNonNull = new LabelNode();
            LabelNode lProceed = new LabelNode();
            LabelNode lPut = new LabelNode();
            InsnList il = h.instructions;
            // if (id == null) return false;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNonNull);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/UUID"}, 0, new Object[]{}));
            // long now = System.currentTimeMillis(); (slots 1..2)
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            // Long last = (Long) oalgo$skinAttempts.get(id); (slot 3)
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$skinAttempts", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // if (last != null && now - last.longValue() < 30000L) return false;
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lProceed));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new LdcInsnNode(30000L));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGE, lProceed));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lProceed);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/UUID", Opcodes.LONG, "java/lang/Long"}, 0, new Object[]{}));
            // if (oalgo$skinAttempts.size() > 4096) oalgo$skinAttempts.clear();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$skinAttempts", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lPut));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$skinAttempts", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            il.add(lPut);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/UUID", Opcodes.LONG, "java/lang/Long"}, 0, new Object[]{}));
            // oalgo$skinAttempts.put(id, Long.valueOf(now)); return true;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$skinAttempts", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // 4. Gate getFace async resolve with oalgo$shouldResolveSkin
        MethodNode getFace = requireMethod(cn, "getFace", "(Lcom/mojang/authlib/GameProfile;)Ljourneymap/client/texture/JmDynamicTexture;");
        if (!hasMethodCall(getFace, Opcodes.INVOKESTATIC, cn.name, "oalgo$shouldResolveSkin", "(Ljava/util/UUID;)Z")) {
            AbstractInsnNode mcGet = null;
            for (AbstractInsnNode n = getFace.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("net/minecraft/client/Minecraft")
                        && mi.name.equals("getInstance")) {
                    mcGet = mi;
                    break;
                }
            }
            if (mcGet == null) {
                throw new IllegalStateException("Could not find Minecraft.getInstance() in IgnSkin.getFace");
            }
            LabelNode lDoResolve = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/authlib/GameProfile", "id", "()Ljava/util/UUID;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$shouldResolveSkin", "(Ljava/util/UUID;)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lDoResolve));
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lDoResolve);
            guard.add(new FrameNode(
                Opcodes.F_NEW, 3,
                new Object[]{
                    "com/mojang/authlib/GameProfile",
                    "journeymap/client/texture/JmDynamicTexture",
                    "com/mojang/blaze3d/platform/NativeImage"
                },
                0, new Object[]{}
            ));
            getFace.instructions.insertBefore(mcGet, guard);
        }

        // 5. Rewrite lambda$getFace$0 to guard null key/value and close replaced NativeImage
        MethodNode lam = requireMethod(cn, "lambda$getFace$0", "(Lcom/mojang/authlib/GameProfile;Lcom/mojang/authlib/GameProfile;)V");
        lam.instructions.clear();
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;
        LabelNode lDone = new LabelNode();
        InsnList lil = lam.instructions;
        lil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lil.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/authlib/GameProfile", "id", "()Ljava/util/UUID;", false));
        lil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lil.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lil.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "getSkin",
            "(Lcom/mojang/authlib/GameProfile;)Lcom/mojang/blaze3d/platform/NativeImage;", false
        ));
        lil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        lil.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        lil.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "nativeImageCache", "Ljava/util/Map;"));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        lil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        lil.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/blaze3d/platform/NativeImage"));
        lil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        lil.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        lil.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDone));
        lil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        lil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false));
        lil.add(lDone);
        lil.add(new FrameNode(
            Opcodes.F_NEW, 2,
            new Object[]{"com/mojang/authlib/GameProfile", "com/mojang/authlib/GameProfile"},
            0, new Object[]{}
        ));
        lil.add(new InsnNode(Opcodes.RETURN));

        // 6. Close leaked `copy` (local 1) before every ARETURN in cropToFace
        if (findMethod(cn, "oalgo$closeQuietly", "(Lcom/mojang/blaze3d/platform/NativeImage;)V") == null) {
            MethodNode cq = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$closeQuietly", "(Lcom/mojang/blaze3d/platform/NativeImage;)V", null, null
            );
            LabelNode lRet = new LabelNode();
            InsnList cil = cq.instructions;
            cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cil.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false));
            cil.add(lRet);
            cil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/mojang/blaze3d/platform/NativeImage"}, 0, new Object[]{}));
            cil.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cq);
        }
        MethodNode crop = requireMethod(cn, "cropToFace", "(Lcom/mojang/blaze3d/platform/NativeImage;)Lcom/mojang/blaze3d/platform/NativeImage;");
        if (!hasMethodCall(crop, Opcodes.INVOKESTATIC, cn.name, "oalgo$closeQuietly", "(Lcom/mojang/blaze3d/platform/NativeImage;)V")) {
            int returnsPatched = 0;
            for (AbstractInsnNode n = crop.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.ARETURN) {
                    InsnList cl = new InsnList();
                    cl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    cl.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$closeQuietly",
                        "(Lcom/mojang/blaze3d/platform/NativeImage;)V", false
                    ));
                    crop.instructions.insertBefore(n, cl);
                    returnsPatched++;
                }
            }
            if (returnsPatched < 2) {
                throw new IllegalStateException("Expected >= 2 ARETURN in IgnSkin.cropToFace, found " + returnsPatched);
            }
        }
        return true;
    }

    // ==================== 9. JourneyMap BiomeMD$CacheLoader ====================

    static final String BIOME_MD_LOAD_DESC =
        "(Lnet/minecraft/resources/ResourceKey;)Ljourneymap/client/model/block/BiomeMD;";

    static boolean checkJmBiomeMdLoader(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "load", BIOME_MD_LOAD_DESC);
        // Check for null check on local 3 before registryAccess
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("registryAccess")) {
                return false;
            }
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                return true;
            }
        }
        return false;
    }

    static boolean applyJmBiomeMdLoader(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "load", BIOME_MD_LOAD_DESC);
        AbstractInsnNode astore3 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                astore3 = vi;
                break;
            }
        }
        if (astore3 == null) {
            throw new IllegalStateException("Could not find astore_3 in BiomeMD$CacheLoader.load");
        }
        LabelNode lVoid = new LabelNode();
        LabelNode lOk = new LabelNode();
        Object[] locals = new Object[]{
            cn.name,
            "net/minecraft/resources/ResourceKey",
            "java/lang/String",
            "net/minecraft/client/Minecraft"
        };
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 3));
        add.add(new JumpInsnNode(Opcodes.IFNULL, lVoid));
        add.add(new VarInsnNode(Opcodes.ALOAD, 3));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        add.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        add.add(lVoid);
        add.add(new FrameNode(Opcodes.F_NEW, 4, locals, 0, new Object[]{}));
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "journeymap/client/model/block/BiomeMD", "THE_VOID", "Ljourneymap/client/model/block/BiomeMD;"));
        add.add(new InsnNode(Opcodes.ARETURN));
        add.add(lOk);
        add.add(new FrameNode(Opcodes.F_NEW, 4, locals, 0, new Object[]{}));
        mn.instructions.insert(astore3, add);
        return true;
    }

    // ==================== 10. JourneyMap BiomeHelper ====================

    static boolean checkJmBiomeHelper(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "getBiomeFromResource", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/world/level/biome/Biome;");
        MethodNode m2 = requireMethod(cn, "getBiomeResource", "(Lnet/minecraft/world/level/biome/Biome;)Lnet/minecraft/resources/Identifier;");
        boolean m1Ok = hasMethodCall(m1, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z");
        boolean m2Ok = false;
        for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                m2Ok = true;
                break;
            }
        }
        return m1Ok && m2Ok;
    }

    static boolean applyJmBiomeHelper(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "getBiomeFromResource", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/world/level/biome/Biome;");
        m1.instructions.clear();
        m1.tryCatchBlocks.clear();
        m1.localVariables = null;
        LabelNode lNull1 = new LabelNode();
        InsnList il1 = m1.instructions;
        il1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il1.add(new JumpInsnNode(Opcodes.IFNULL, lNull1));
        il1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il1.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il1.add(new JumpInsnNode(Opcodes.IFNULL, lNull1));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il1.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il1.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il1.add(new JumpInsnNode(Opcodes.IFNULL, lNull1));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        il1.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "BIOME", "Lnet/minecraft/resources/ResourceKey;"));
        il1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "get", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", true));
        il1.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il1.add(new JumpInsnNode(Opcodes.IFEQ, lNull1));
        il1.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il1.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
        il1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "value", "()Ljava/lang/Object;", false));
        il1.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/biome/Biome"));
        il1.add(new InsnNode(Opcodes.ARETURN));
        il1.add(lNull1);
        il1.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/resources/Identifier"}, 0, new Object[]{}));
        il1.add(new InsnNode(Opcodes.ACONST_NULL));
        il1.add(new InsnNode(Opcodes.ARETURN));

        MethodNode m2 = requireMethod(cn, "getBiomeResource", "(Lnet/minecraft/world/level/biome/Biome;)Lnet/minecraft/resources/Identifier;");
        m2.instructions.clear();
        m2.tryCatchBlocks.clear();
        m2.localVariables = null;
        LabelNode lNull2 = new LabelNode();
        InsnList il2 = m2.instructions;
        il2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il2.add(new JumpInsnNode(Opcodes.IFNULL, lNull2));
        il2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il2.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il2.add(new JumpInsnNode(Opcodes.IFNULL, lNull2));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il2.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il2.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il2.add(new JumpInsnNode(Opcodes.IFNULL, lNull2));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        il2.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "BIOME", "Lnet/minecraft/resources/ResourceKey;"));
        il2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true));
        il2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il2.add(new InsnNode(Opcodes.ARETURN));
        il2.add(lNull2);
        il2.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/biome/Biome"}, 0, new Object[]{}));
        il2.add(new InsnNode(Opcodes.ACONST_NULL));
        il2.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ==================== 11. JourneyMap ScrollPaneScreen ====================

    static boolean checkJmScrollPane(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "display", "()V");
        return hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z");
    }

    static boolean applyJmScrollPane(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "display", "()V");
        LabelNode lEmpty = new LabelNode();
        LabelNode lOk = new LabelNode();
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Ljava/util/List;"));
        add.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Ljava/util/List;"));
        add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lOk));
        add.add(lEmpty);
        add.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(lOk);
        add.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        mn.instructions.insert(add);
        return true;
    }

    // ==================== 12. JourneyMap GroupPanel ====================

    static boolean checkJmGroupPanel(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "setSelected", "(Ljava/lang/String;)V");
        return hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z")
            && hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z");
    }

    static boolean applyJmGroupPanel(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "setSelected", "(Ljava/lang/String;)V");
        AbstractInsnNode astore3 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                astore3 = vi;
                break;
            }
        }
        if (astore3 == null) {
            throw new IllegalStateException("Could not find astore_3 in GroupPanel.setSelected");
        }
        LabelNode lContinue = new LabelNode();
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 3));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getRootSlots", "()Ljava/util/List;", false));
        add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(lContinue);
        add.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[]{cn.name, "java/lang/String", Opcodes.TOP, "java/util/Optional"},
            0, new Object[]{}
        ));
        mn.instructions.insert(astore3, add);
        return true;
    }

    // ==================== 13. JourneyMap ClientWaypointDAO ====================

    static final String UNWRAP_TAG_DESC = "(Ljava/util/Optional;)Lnet/minecraft/nbt/CompoundTag;";
    static final String MOVE_RETRY_DESC = "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;";

    static boolean checkJmWaypointDao(ClassNode cn) {
        MethodNode mDec = requireMethod(cn, "decodeWaypoints", "(Lnet/minecraft/nbt/CompoundTag;)Ljava/util/Map;");
        MethodNode mGrp = requireMethod(cn, "guidExistsInGroups", "(Ljava/lang/String;)Z");
        MethodNode mWpt = requireMethod(cn, "guidExistsInWaypoints", "(Ljava/lang/String;)Z");
        MethodNode mSave = requireMethod(cn, "save", "(Z)V");
        return findMethod(cn, "oalgo$unwrapCompound", UNWRAP_TAG_DESC) != null
            && findMethod(cn, "oalgo$moveWithRetry", MOVE_RETRY_DESC) != null
            && hasMethodCall(mDec, Opcodes.INVOKESTATIC, cn.name, "oalgo$unwrapCompound", UNWRAP_TAG_DESC)
            && hasMethodCall(mGrp, Opcodes.INVOKESTATIC, cn.name, "oalgo$unwrapCompound", UNWRAP_TAG_DESC)
            && hasMethodCall(mWpt, Opcodes.INVOKESTATIC, cn.name, "oalgo$unwrapCompound", UNWRAP_TAG_DESC)
            && hasMethodCall(mSave, Opcodes.INVOKESTATIC, cn.name, "oalgo$moveWithRetry", MOVE_RETRY_DESC);
    }

    static void replaceGetCompoundOptionalGet(MethodNode mn, String owner) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/util/Optional")
                    && mi.name.equals("get")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode after = nextReal(mi.getNext());
                mn.instructions.insertBefore(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, owner, "oalgo$unwrapCompound", UNWRAP_TAG_DESC, false
                ));
                mn.instructions.remove(mi);
                if (after instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && ti.desc.equals("net/minecraft/nbt/CompoundTag")) {
                    nxt = after.getNext();
                    mn.instructions.remove(after);
                }
            }
            n = nxt;
        }
    }

    static boolean applyJmWaypointDao(ClassNode cn) {
        if (findMethod(cn, "oalgo$unwrapCompound", UNWRAP_TAG_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$unwrapCompound", UNWRAP_TAG_DESC, null, null
            );
            LabelNode lEmpty = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Optional"}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        if (findMethod(cn, "oalgo$moveWithRetry", MOVE_RETRY_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$moveWithRetry", MOVE_RETRY_DESC, null, new String[]{"java/io/IOException"}
            );
            LabelNode lLoop = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatchIo = new LabelNode();
            LabelNode lSleepTry = new LabelNode();
            LabelNode lSleepEnd = new LabelNode();
            LabelNode lSleepCatch = new LabelNode();
            LabelNode lNextIter = new LabelNode();
            LabelNode lFallback = new LabelNode();
            LabelNode lCopyTry = new LabelNode();
            LabelNode lCopyEnd = new LabelNode();
            LabelNode lCopyCatch = new LabelNode();
            LabelNode lThrowCopy = new LabelNode();

            Object[] loopLocals = new Object[]{
                "java/nio/file/Path", "java/nio/file/Path", "[Ljava/nio/file/CopyOption;",
                Opcodes.INTEGER, "java/io/IOException"
            };

            h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIo, "java/io/IOException"));
            h.tryCatchBlocks.add(new TryCatchBlockNode(lSleepTry, lSleepEnd, lSleepCatch, "java/lang/InterruptedException"));
            h.tryCatchBlocks.add(new TryCatchBlockNode(lCopyTry, lCopyEnd, lCopyCatch, "java/io/IOException"));

            InsnList il = h.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 5, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "move", MOVE_RETRY_DESC, false));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lCatchIo);
            il.add(new FrameNode(Opcodes.F_NEW, 5, loopLocals, 1, new Object[]{"java/io/IOException"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lSleepTry);
            il.add(new LdcInsnNode(25L));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.LSHL));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
            il.add(lSleepEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lNextIter));
            il.add(lSleepCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 5, loopLocals, 1, new Object[]{"java/lang/InterruptedException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFallback));
            il.add(lNextIter);
            il.add(new FrameNode(Opcodes.F_NEW, 5, loopLocals, 0, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lFallback);
            il.add(new FrameNode(Opcodes.F_NEW, 5, loopLocals, 0, new Object[]{}));
            il.add(lCopyTry);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/CopyOption"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/file/StandardCopyOption", "REPLACE_EXISTING", "Ljava/nio/file/StandardCopyOption;"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "copy", MOVE_RETRY_DESC, false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "deleteIfExists", "(Ljava/nio/file/Path;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lCopyEnd);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lCopyCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 5, loopLocals, 1, new Object[]{"java/io/IOException"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lThrowCopy));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(lThrowCopy);
            il.add(new FrameNode(
                Opcodes.F_NEW, 6,
                new Object[]{
                    "java/nio/file/Path", "java/nio/file/Path", "[Ljava/nio/file/CopyOption;",
                    Opcodes.INTEGER, "java/io/IOException", "java/io/IOException"
                },
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(h);
        }

        replaceGetCompoundOptionalGet(requireMethod(cn, "decodeWaypoints", "(Lnet/minecraft/nbt/CompoundTag;)Ljava/util/Map;"), cn.name);
        replaceGetCompoundOptionalGet(requireMethod(cn, "guidExistsInGroups", "(Ljava/lang/String;)Z"), cn.name);
        replaceGetCompoundOptionalGet(requireMethod(cn, "guidExistsInWaypoints", "(Ljava/lang/String;)Z"), cn.name);

        MethodNode mSave = requireMethod(cn, "save", "(Z)V");
        for (AbstractInsnNode n = mSave.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/nio/file/Files")
                    && mi.name.equals("move")
                    && mi.desc.equals(MOVE_RETRY_DESC)) {
                mi.owner = cn.name;
                mi.name = "oalgo$moveWithRetry";
            }
        }
        return true;
    }

    // ==================== 14-17. FTB Safe Clamp ====================

    static boolean checkSafeClampClass(ClassNode cn, String methodName, String methodDesc) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        return findMethod(cn, "oalgo$safeClamp", "(JII)I") != null
            && !hasMethodCall(mn, Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I")
            && hasMethodCall(mn, Opcodes.INVOKESTATIC, cn.name, "oalgo$safeClamp", "(JII)I");
    }

    static boolean applySafeClampClass(ClassNode cn, String methodName, String methodDesc) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        if (findMethod(cn, "oalgo$safeClamp", "(JII)I") == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$safeClamp", "(JII)I", null, null
            );
            LabelNode lOk = new LabelNode();
            InsnList il = h.instructions;
            // slots: 0..1=long val, 2=int min, 3=int max
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOk));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Math")
                    && mi.name.equals("clamp")
                    && mi.desc.equals("(JII)I")) {
                mi.owner = cn.name;
                mi.name = "oalgo$safeClamp";
                replaced++;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No Math.clamp(JII)I found in " + cn.name + "." + methodName);
        }
        return true;
    }

    // ==================== 18. FTB NBTEditorScreen$ButtonNBTMap ====================

    static final String DESER_ENTRY_DESC = "(Lnet/minecraft/nbt/ListTag;I)Ljava/util/Optional;";

    static boolean checkFtbNbtEditorMap(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "addMouseOverText", "(Ldev/ftb/mods/ftblibrary/util/TooltipList;)V");
        MethodNode m2 = requireMethod(cn, "toNBT", "()Lnet/minecraft/nbt/CompoundTag;");
        return findMethod(cn, "oalgo$deserializeListEntry", DESER_ENTRY_DESC) != null
            && hasMethodCall(m1, Opcodes.INVOKESTATIC, cn.name, "oalgo$deserializeListEntry", DESER_ENTRY_DESC)
            && hasMethodCall(m2, Opcodes.INVOKESTATIC, cn.name, "oalgo$deserializeListEntry", DESER_ENTRY_DESC);
    }

    static boolean replaceNbtEditorDeserializeChain(MethodNode mn, String owner) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mGet
                    && mGet.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mGet.owner.equals("net/minecraft/nbt/ListTag")
                    && mGet.name.equals("getString")
                    && mGet.desc.equals("(I)Ljava/util/Optional;")) {
                AbstractInsnNode n1 = nextReal(mGet.getNext()); // orElseThrow
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext()); // checkcast String
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext()); // Minecraft.getInstance
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext()); // getfield level
                AbstractInsnNode n5 = n4 == null ? null : nextReal(n4.getNext()); // registryAccess
                AbstractInsnNode n6 = n5 == null ? null : nextReal(n5.getNext()); // deserializeComponent
                if (n1 instanceof MethodInsnNode mThrow && mThrow.name.equals("orElseThrow")
                        && n6 instanceof MethodInsnNode mDes && mDes.name.equals("deserializeComponent")) {
                    mn.instructions.insertBefore(mGet, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, owner, "oalgo$deserializeListEntry", DESER_ENTRY_DESC, false
                    ));
                    AbstractInsnNode cur = mGet;
                    while (cur != null) {
                        AbstractInsnNode nxt = cur.getNext();
                        mn.instructions.remove(cur);
                        if (cur == n6) {
                            break;
                        }
                        cur = nxt;
                    }
                    return true;
                }
            }
        }
        return false;
    }

    static boolean applyFtbNbtEditorMap(ClassNode cn) {
        if (findMethod(cn, "oalgo$deserializeListEntry", DESER_ENTRY_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$deserializeListEntry", DESER_ENTRY_DESC, null, null
            );
            LabelNode lEmpty = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "getString", "(I)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "dev/ftb/mods/ftblibrary/util/SerializationUtil",
                "deserializeComponent", "(Ljava/lang/String;Lnet/minecraft/core/HolderLookup$Provider;)Ljava/util/Optional;", false
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/nbt/ListTag", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        MethodNode m1 = requireMethod(cn, "addMouseOverText", "(Ldev/ftb/mods/ftblibrary/util/TooltipList;)V");
        MethodNode m2 = requireMethod(cn, "toNBT", "()Lnet/minecraft/nbt/CompoundTag;");
        boolean c1 = replaceNbtEditorDeserializeChain(m1, cn.name);
        boolean c2 = replaceNbtEditorDeserializeChain(m2, cn.name);
        if (!c1 || !c2) {
            throw new IllegalStateException("Could not patch NBTEditorScreen$ButtonNBTMap chains: c1=" + c1 + " c2=" + c2);
        }
        return true;
    }

    // ==================== 19. FTB Quests ImageClickAction ====================

    static boolean checkFtbImageClickAction(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "showRecipes", "(Ljava/lang/String;)V");
        return findMethod(cn, "oalgo$showRecipesById", "(Lnet/minecraft/resources/Identifier;)V") != null
            && !hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElseThrow", "()Ljava/lang/Object;")
            && hasMethodCall(mn, Opcodes.INVOKESTATIC, cn.name, "oalgo$showRecipesById", "(Lnet/minecraft/resources/Identifier;)V");
    }

    static boolean applyFtbImageClickAction(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "showRecipes", "(Ljava/lang/String;)V");
        if (findMethod(cn, "oalgo$showRecipesById", "(Lnet/minecraft/resources/Identifier;)V") == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$showRecipesById", "(Lnet/minecraft/resources/Identifier;)V", null, null
            );
            LabelNode lRet = new LabelNode();
            InsnList il = h.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "get", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "value", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "dev/ftb/mods/ftbquests/FTBQuests",
                "getRecipeModHelper", "()Ldev/ftb/mods/ftbquests/integration/RecipeModHelper;", false
            ));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/ItemStack"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStack", "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "dev/ftb/mods/ftbquests/integration/RecipeModHelper",
                "showRecipes", "(Lnet/minecraft/world/item/ItemStack;)V", true
            ));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/resources/Identifier", "java/util/Optional"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        // Replace from `getstatic BuiltInRegistries.ITEM` through `invokeinterface RecipeModHelper.showRecipes`
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/core/registries/BuiltInRegistries") && fi.name.equals("ITEM")) {
                start = fi;
            }
            if (start != null && n instanceof MethodInsnNode mi && mi.name.equals("showRecipes")) {
                end = mi;
                break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Could not find ITEM.get..showRecipes range in ImageClickAction.showRecipes");
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$showRecipesById", "(Lnet/minecraft/resources/Identifier;)V", false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) {
                break;
            }
            cur = nxt;
        }
        return true;
    }

    // ==================== 20. FTB Ultimine FTBUltimineClient ====================

    static final String SEND_OVERLAY_SAFE_DESC =
        "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/network/chat/Component;)V";

    static boolean checkFtbUltimineClient(ClassNode cn) {
        MethodNode mSet = requireMethod(cn, "setShape", "(ILjava/util/List;)V");
        MethodNode mSnk = requireMethod(cn, "isMenuSneaking", "()Z");
        boolean setOk = findMethod(cn, "oalgo$sendOverlaySafe", SEND_OVERLAY_SAFE_DESC) != null
            && !hasMethodCall(mSet, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "sendOverlayMessage", "(Lnet/minecraft/network/chat/Component;)V")
            && hasMethodCall(mSet, Opcodes.INVOKESTATIC, cn.name, "oalgo$sendOverlaySafe", SEND_OVERLAY_SAFE_DESC);
        boolean snkOk = !hasMethodCall(mSnk, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping", "getDefaultKey", "()Lcom/mojang/blaze3d/platform/InputConstants$Key;")
            && hasMethodCall(mSnk, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping", "getKey", "()Lcom/mojang/blaze3d/platform/InputConstants$Key;");
        return setOk && snkOk;
    }

    static boolean applyFtbUltimineClient(ClassNode cn) {
        MethodNode mSet = requireMethod(cn, "setShape", "(ILjava/util/List;)V");
        MethodNode mSnk = requireMethod(cn, "isMenuSneaking", "()Z");
        if (findMethod(cn, "oalgo$sendOverlaySafe", SEND_OVERLAY_SAFE_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$sendOverlaySafe", SEND_OVERLAY_SAFE_DESC, null, null
            );
            LabelNode lRet = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "sendOverlayMessage", "(Lnet/minecraft/network/chat/Component;)V", false
            ));
            il.add(lRet);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2,
                new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/network/chat/Component"},
                0, new Object[]{}
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        int overlayReplaced = 0;
        for (AbstractInsnNode n = mSet.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/entity/player/Player")
                    && mi.name.equals("sendOverlayMessage")
                    && mi.desc.equals("(Lnet/minecraft/network/chat/Component;)V")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$sendOverlaySafe";
                mi.desc = SEND_OVERLAY_SAFE_DESC;
                overlayReplaced++;
            }
        }
        int keyReplaced = 0;
        for (AbstractInsnNode n = mSnk.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/client/KeyMapping")
                    && mi.name.equals("getDefaultKey")
                    && mi.desc.equals("()Lcom/mojang/blaze3d/platform/InputConstants$Key;")) {
                mi.name = "getKey";
                keyReplaced++;
            }
        }
        if (overlayReplaced == 0 && keyReplaced == 0) {
            throw new IllegalStateException("No target calls found in FTBUltimineClient");
        }
        return true;
    }

    // ==================== 21. JEI IngredientGridKeyboardNavigation ====================

    static boolean checkJeiGridNav(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "navigate", "(IZ)Z");
        return hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z");
    }

    static boolean applyJeiGridNav(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "navigate", "(IZ)Z");
        LabelNode lHasFocus = new LabelNode();
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "grid", "Lmezz/jei/gui/overlay/ingredients/IngredientGrid;"));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientGrid", "getFocusedSlot", "()Ljava/util/Optional;", false));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lHasFocus));
        add.add(new InsnNode(Opcodes.ICONST_0));
        add.add(new InsnNode(Opcodes.IRETURN));
        add.add(lHasFocus);
        add.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.insert(add);
        return true;
    }

    // ==================== 22. JEI GrindstoneRecipe ====================

    static final String FIRST_OR_EMPTY_DESC = "(Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;";

    static boolean checkJeiGrindstone(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getMinXpReward", "()I");
        return findMethod(cn, "oalgo$firstOrEmpty", FIRST_OR_EMPTY_DESC) != null
            && !hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;")
            && hasMethodCall(mn, Opcodes.INVOKESTATIC, cn.name, "oalgo$firstOrEmpty", FIRST_OR_EMPTY_DESC);
    }

    static boolean applyJeiGrindstone(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getMinXpReward", "()I");
        if (findMethod(cn, "oalgo$firstOrEmpty", FIRST_OR_EMPTY_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$firstOrEmpty", FIRST_OR_EMPTY_DESC, null, null
            );
            LabelNode lEmpty = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("java/util/List")
                    && mi.name.equals("getFirst")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode after = nextReal(mi.getNext());
                mn.instructions.insertBefore(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$firstOrEmpty", FIRST_OR_EMPTY_DESC, false
                ));
                mn.instructions.remove(mi);
                if (after instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && ti.desc.equals("net/minecraft/world/item/ItemStack")) {
                    nxt = after.getNext();
                    mn.instructions.remove(after);
                }
                replaced++;
            }
            n = nxt;
        }
        if (replaced < 2) {
            throw new IllegalStateException("Expected 2 List.getFirst() in GrindstoneRecipe.getMinXpReward, found " + replaced);
        }
        return true;
    }

    // ==================== 23. JER VillagersHelper ====================

    static boolean checkJerVillagersHelper(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getPoiBlocks", "(Ljava/util/function/Predicate;)Ljava/util/Set;");
        return hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z");
    }

    static boolean applyJerVillagersHelper(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getPoiBlocks", "(Ljava/util/function/Predicate;)Ljava/util/Set;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lPresent = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "POINT_OF_INTEREST_TYPE", "Lnet/minecraft/core/Registry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "listElements", "()Ljava/util/stream/Stream;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "filter", "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "findFirst", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPresent));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lPresent);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/function/Predicate", "java/util/Optional"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "value", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/ai/village/poi/PoiType"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "getPoiBlocks",
            "(Lnet/minecraft/world/entity/ai/village/poi/PoiType;)Ljava/util/Set;", false
        ));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ==================== 24. JEED EffectInstanceHelper ====================

    static final String GET_ID_EFFECT_DESC =
        "(Lnet/minecraft/world/effect/MobEffectInstance;)Lnet/minecraft/resources/Identifier;";

    static boolean checkJeedEffectHelper(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getIdentifier", GET_ID_EFFECT_DESC);
        return hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z");
    }

    static boolean applyJeedEffectHelper(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getIdentifier", GET_ID_EFFECT_DESC);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lFallback = new LabelNode();
        LabelNode lUnknown = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/effect/MobEffectInstance", "getEffect", "()Lnet/minecraft/core/Holder;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lFallback);
        il.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[]{cn.name, "net/minecraft/world/effect/MobEffectInstance", "net/minecraft/core/Holder", "java/util/Optional"},
            0, new Object[]{}
        ));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "MOB_EFFECT", "Lnet/minecraft/core/Registry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUnknown));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lUnknown);
        il.add(new FrameNode(
            Opcodes.F_NEW, 5,
            new Object[]{
                cn.name, "net/minecraft/world/effect/MobEffectInstance", "net/minecraft/core/Holder",
                "java/util/Optional", "net/minecraft/resources/Identifier"
            },
            0, new Object[]{}
        ));
        il.add(new LdcInsnNode("jeed"));
        il.add(new LdcInsnNode("unknown"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "fromNamespaceAndPath",
            "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false
        ));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ==================== 25. JEED EffectInfo ====================

    static final String HOLDER_ID_DESC = "(Lnet/minecraft/core/Holder;)Lnet/minecraft/resources/Identifier;";

    static int countEffectInfoUnwrapChains(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$holderId")) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m0
                        && m0.getOpcode() == Opcodes.INVOKEINTERFACE
                        && m0.owner.equals("net/minecraft/core/Holder")
                        && m0.name.equals("unwrapKey")
                        && m0.desc.equals("()Ljava/util/Optional;")) {
                    AbstractInsnNode n1 = nextReal(m0.getNext());
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                    AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                    if (n1 instanceof MethodInsnNode m1 && m1.owner.equals("java/util/Optional") && m1.name.equals("get")
                            && n2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && t2.desc.equals("net/minecraft/resources/ResourceKey")
                            && n3 instanceof MethodInsnNode m3 && m3.owner.equals("net/minecraft/resources/ResourceKey") && m3.name.equals("identifier")) {
                        count++;
                    }
                }
            }
        }
        return count;
    }

    static boolean checkJeedEffectInfo(ClassNode cn) {
        return findMethod(cn, "oalgo$holderId", HOLDER_ID_DESC) != null
            && countEffectInfoUnwrapChains(cn) == 0;
    }

    static boolean applyJeedEffectInfo(ClassNode cn) {
        if (findMethod(cn, "oalgo$holderId", HOLDER_ID_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$holderId", HOLDER_ID_DESC, null, null
            );
            LabelNode lUnknown = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lUnknown));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUnknown));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lUnknown);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/core/Holder"}, 0, new Object[]{}));
            il.add(new LdcInsnNode("jeed"));
            il.add(new LdcInsnNode("unknown"));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$holderId")) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode m0
                        && m0.getOpcode() == Opcodes.INVOKEINTERFACE
                        && m0.owner.equals("net/minecraft/core/Holder")
                        && m0.name.equals("unwrapKey")
                        && m0.desc.equals("()Ljava/util/Optional;")) {
                    AbstractInsnNode n1 = nextReal(m0.getNext());
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                    AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                    if (n1 instanceof MethodInsnNode m1 && m1.owner.equals("java/util/Optional") && m1.name.equals("get")
                            && n2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && t2.desc.equals("net/minecraft/resources/ResourceKey")
                            && n3 instanceof MethodInsnNode m3 && m3.owner.equals("net/minecraft/resources/ResourceKey") && m3.name.equals("identifier")) {
                        mn.instructions.insertBefore(m0, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$holderId", HOLDER_ID_DESC, false
                        ));
                        nxt = m3.getNext();
                        mn.instructions.remove(m0);
                        mn.instructions.remove(m1);
                        mn.instructions.remove(t2);
                        mn.instructions.remove(m3);
                        replaced++;
                    }
                }
                n = nxt;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No Holder.unwrapKey().get().identifier() chains replaced in EffectInfo");
        }
        return true;
    }

    // ==================== 26. Quark ZetaJeiPlugin ====================

    static boolean checkZetaJeiPlugin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "registerRecipes", "(Lmezz/jei/api/registration/IRecipeRegistration;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("level")) {
                AbstractInsnNode a1 = nextReal(fi.getNext());
                return a1 != null && a1.getOpcode() == Opcodes.DUP;
            }
        }
        return false;
    }

    static boolean applyZetaJeiPlugin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "registerRecipes", "(Lmezz/jei/api/registration/IRecipeRegistration;)V");
        FieldInsnNode levelField = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("level")) {
                levelField = fi;
                break;
            }
        }
        if (levelField == null) {
            throw new IllegalStateException("Could not find Minecraft.level getfield in ZetaJeiPlugin.registerRecipes");
        }
        LabelNode lHasLevel = new LabelNode();
        InsnList add = new InsnList();
        add.add(new InsnNode(Opcodes.DUP));
        add.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
        add.add(new InsnNode(Opcodes.POP));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(lHasLevel);
        add.add(new FrameNode(
            Opcodes.F_NEW, 2,
            new Object[]{cn.name, "mezz/jei/api/registration/IRecipeRegistration"},
            1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}
        ));
        mn.instructions.insert(levelField, add);
        return true;
    }

    // ==================== 27. Quark InfluenceEntry ====================

    static boolean checkQuarkInfluenceEntry(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "getBoostBook", "()Lnet/minecraft/world/item/ItemStack;");
        MethodNode m2 = requireMethod(cn, "getDampenBook", "()Lnet/minecraft/world/item/ItemStack;");
        MethodNode m3 = requireMethod(cn, "getAssociatedBooks", "()Ljava/util/List;");
        return hasMethodCall(m1, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;")
            && hasMethodCall(m2, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;")
            && hasMethodCall(m3, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;");
    }

    static boolean replaceOptionalGetWithDefault(MethodNode mn, AbstractInsnNode defaultPush) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/util/Optional")
                    && mi.name.equals("get")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                InsnList rep = new InsnList();
                rep.add(defaultPush);
                rep.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse",
                    "(Ljava/lang/Object;)Ljava/lang/Object;", false
                ));
                mn.instructions.insertBefore(mi, rep);
                mn.instructions.remove(mi);
                return true;
            }
        }
        return false;
    }

    static boolean applyQuarkInfluenceEntry(ClassNode cn) {
        MethodNode m1 = requireMethod(cn, "getBoostBook", "()Lnet/minecraft/world/item/ItemStack;");
        MethodNode m2 = requireMethod(cn, "getDampenBook", "()Lnet/minecraft/world/item/ItemStack;");
        MethodNode m3 = requireMethod(cn, "getAssociatedBooks", "()Ljava/util/List;");
        boolean c1 = replaceOptionalGetWithDefault(
            m1, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;")
        );
        boolean c2 = replaceOptionalGetWithDefault(
            m2, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;")
        );
        boolean c3 = replaceOptionalGetWithDefault(
            m3, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true)
        );
        return c1 || c2 || c3;
    }

    // ==================== 28. Nourished MariesLibExportScreen ====================

    static boolean checkMariesExportScreen(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "init", "()V");
        return hasMethodCall(mn, Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V");
    }

    static boolean applyMariesExportScreen(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "init", "()V");
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "rows", "Ljava/util/List;"));
        add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        mn.instructions.insert(add);
        return true;
    }

    // ==================== 29. Nourished InventoryDietButton ====================

    static boolean checkNourishedDietButton(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        return hasField(cn, "oalgo$posInit")
            && hasField(cn, "oalgo$closedX")
            && findMethod(cn, "oalgo$syncPosition", "()V") != null
            && hasMethodCall(mn, Opcodes.INVOKESPECIAL, cn.name, "oalgo$syncPosition", "()V");
    }

    static boolean applyNourishedDietButton(ClassNode cn) {
        if (!hasField(cn, "oalgo$posInit")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$posInit", "Z", null, null));
        }
        if (!hasField(cn, "oalgo$closedX")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$closedX", "I", null, null));
        }
        if (findMethod(cn, "oalgo$syncPosition", "()V") == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$syncPosition", "()V", null, null);
            LabelNode lRet = new LabelNode();
            LabelNode lAfterInit = new LabelNode();
            LabelNode lInitClosed = new LabelNode();
            LabelNode lCxOk = new LabelNode();
            LabelNode lClosedBranch = new LabelNode();
            LabelNode lRightOk = new LabelNode();

            Object[] localsFull = new Object[]{
                cn.name,
                "net/minecraft/client/Minecraft",
                "net/minecraft/client/gui/screens/Screen",
                "net/minecraft/client/gui/screens/inventory/InventoryScreen",
                Opcodes.INTEGER, // closedLeft (4)
                Opcodes.INTEGER  // rbOpen (5)
            };

            InsnList il = h.instructions;
            // Minecraft mc = Minecraft.getInstance(); (1)
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gui", "Lnet/minecraft/client/gui/Gui;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            // Screen scr = mc.gui.screen(); (2)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gui", "Lnet/minecraft/client/gui/Gui;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Gui", "screen", "()Lnet/minecraft/client/gui/screens/Screen;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/gui/screens/inventory/InventoryScreen"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/gui/screens/inventory/InventoryScreen"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // int closedLeft = (inv.width - inv.getImageWidth()) / 2; (4)
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/gui/screens/inventory/InventoryScreen", "width", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/screens/inventory/InventoryScreen", "getImageWidth", "()I", false));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IDIV));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            // boolean rbOpen = inv.getLeftPos() > closedLeft; (5)
            LabelNode lRbFalse = new LabelNode();
            LabelNode lRbStore = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/screens/inventory/InventoryScreen", "getLeftPos", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRbFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRbStore));
            il.add(lRbFalse);
            il.add(new FrameNode(
                Opcodes.F_NEW, 5,
                new Object[]{
                    cn.name, "net/minecraft/client/Minecraft", "net/minecraft/client/gui/screens/Screen",
                    "net/minecraft/client/gui/screens/inventory/InventoryScreen", Opcodes.INTEGER
                },
                0, new Object[]{}
            ));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(lRbStore);
            il.add(new FrameNode(
                Opcodes.F_NEW, 5,
                new Object[]{
                    cn.name, "net/minecraft/client/Minecraft", "net/minecraft/client/gui/screens/Screen",
                    "net/minecraft/client/gui/screens/inventory/InventoryScreen", Opcodes.INTEGER
                },
                1, new Object[]{Opcodes.INTEGER}
            ));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            // if (!this.oalgo$posInit) { ... }
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$posInit", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterInit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$posInit", "Z"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lInitClosed));
            // rbOpen at init -> closedX = Math.max(2, closedLeft - 26)
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 26));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCxOk));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lCxOk);
            il.add(new FrameNode(
                Opcodes.F_NEW, 7,
                new Object[]{
                    cn.name, "net/minecraft/client/Minecraft", "net/minecraft/client/gui/screens/Screen",
                    "net/minecraft/client/gui/screens/inventory/InventoryScreen",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                },
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$closedX", "I"));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterInit));
            il.add(lInitClosed);
            il.add(new FrameNode(Opcodes.F_NEW, 6, localsFull, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()I", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$closedX", "I"));

            // After init: apply position for rbOpen vs closed
            il.add(lAfterInit);
            il.add(new FrameNode(Opcodes.F_NEW, 6, localsFull, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lClosedBranch));
            // int rightX = inv.getLeftPos() + inv.getImageWidth() + 4; (6)
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/screens/inventory/InventoryScreen", "getLeftPos", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/screens/inventory/InventoryScreen", "getImageWidth", "()I", false));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            // int maxX = inv.width - 22; (7)
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/gui/screens/inventory/InventoryScreen", "width", "I"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 22));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRightOk));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lRightOk);
            il.add(new FrameNode(
                Opcodes.F_NEW, 8,
                new Object[]{
                    cn.name, "net/minecraft/client/Minecraft", "net/minecraft/client/gui/screens/Screen",
                    "net/minecraft/client/gui/screens/inventory/InventoryScreen",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                },
                0, new Object[]{}
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setX", "(I)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

            il.add(lClosedBranch);
            il.add(new FrameNode(Opcodes.F_NEW, 6, localsFull, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$closedX", "I"));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$closedX", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setX", "(I)V", false));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        MethodNode mn = requireMethod(cn, "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (!hasMethodCall(mn, Opcodes.INVOKESPECIAL, cn.name, "oalgo$syncPosition", "()V")) {
            InsnList add = new InsnList();
            add.add(new VarInsnNode(Opcodes.ALOAD, 0));
            add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$syncPosition", "()V", false));
            mn.instructions.insert(add);
        }
        return true;
    }

    // ==================== 30. GuideME GuideScrollbar ====================

    static boolean checkGuideScrollbar(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getThumbHeight", "()I");
        return findMethod(cn, "oalgo$safeClampThumb", "(JII)I") != null
            && !hasMethodCall(mn, Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I")
            && hasMethodCall(mn, Opcodes.INVOKESTATIC, cn.name, "oalgo$safeClampThumb", "(JII)I");
    }

    static boolean applyGuideScrollbar(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getThumbHeight", "()I");
        if (findMethod(cn, "oalgo$safeClampThumb", "(JII)I") == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$safeClampThumb", "(JII)I", null, null
            );
            LabelNode lPos = new LabelNode();
            LabelNode lOk = new LabelNode();
            InsnList il = h.instructions;
            // slots: 0..1=long val, 2=int min, 3=int max
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFGT, lPos));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lPos);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOk));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Math")
                    && mi.name.equals("clamp")
                    && mi.desc.equals("(JII)I")) {
                mi.owner = cn.name;
                mi.name = "oalgo$safeClampThumb";
                replaced++;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No Math.clamp(JII)I found in GuideScrollbar.getThumbHeight");
        }
        return true;
    }
}
"""


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    kept: list[str] = []
    for idx, sec in enumerate(text.split("\n\n")):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not any(
                ln.upper().startswith(p)
                for p in (
                    "SHA-256-DIGEST",
                    "SHA256-DIGEST",
                    "SHA-1-DIGEST",
                    "SHA1-DIGEST",
                    "MD5-DIGEST",
                )
            )
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        elif any(ln.strip() and not ln.startswith("Name:") for ln in lines):
            kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    if not updates:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            has_sigs = any(is_signature_entry(info.filename) for info in zin.infolist())
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                    seen.add(name)
                    if name in updates:
                        data = updates[name]
                    else:
                        data = zin.read(name)
                        if has_sigs and name == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
                    out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.internal_attr = info.internal_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.extra = info.extra
                    if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _write_cp_argfile(path: Path, cp: str) -> Path:
    escaped = cp.replace("\\", "\\\\")
    path.write_text(f'-cp "{escaped}"\n', encoding="utf-8", newline="\n")
    return path


class _CompiledTool:
    def __init__(self, asm_dir: str | None) -> None:
        self.javac, self.java = find_java_tools()
        self.asm_cp = find_asm_classpath(asm_dir)
        self._td = tempfile.TemporaryDirectory(prefix="oalgo_xhbh_ui_tool_")
        tdir = Path(self._td.name)
        src_dir = tdir / "src"
        self.tool_dir = tdir / "tool"
        src_dir.mkdir()
        self.tool_dir.mkdir()

        java_src = src_dir / "PatchXhbhUiMenus.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        compile_af = _write_cp_argfile(tdir / "compile_cp.txt", self.asm_cp)
        rc_c = subprocess.run(
            [self.javac, f"@{compile_af}", "-d", str(self.tool_dir), str(java_src)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")
        self.run_af = _write_cp_argfile(tdir / "run_cp.txt", str(self.tool_dir) + os.pathsep + self.asm_cp)

    def run_on_jar(self, jar_path: Path, entries: tuple[str, ...], mode: str) -> tuple[int, dict[str, bytes], str]:
        with tempfile.TemporaryDirectory(prefix="oalgo_xhbh_ui_work_") as wd:
            wdir = Path(wd)
            in_dir = wdir / "in"
            out_dir = wdir / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for entry in entries:
                    if entry not in names:
                        raise RuntimeError(f"Missing {entry} in {jar_path.name}")
                    dst = in_dir / entry
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(entry))
            rc = subprocess.run(
                [self.java, f"@{self.run_af}", "PatchXhbhUiMenus", mode, str(in_dir), str(out_dir), *entries],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            msg = (rc.stdout + rc.stderr).strip()
            if mode == "check":
                if rc.returncode not in (0, 1):
                    raise RuntimeError(f"ASM check error on {jar_path.name} (rc={rc.returncode}):\n{msg}")
                return rc.returncode, {}, msg
            if rc.returncode != 0:
                raise RuntimeError(f"ASM apply failed on {jar_path.name} (rc={rc.returncode}):\n{msg}")
            updates: dict[str, bytes] = {}
            for entry in entries:
                out_f = out_dir / entry
                if out_f.is_file():
                    updates[entry] = out_f.read_bytes()
            return 0, updates, msg

    def close(self) -> None:
        self._td.cleanup()


def _collect_targets(paths: list[str]) -> list[tuple[Path, tuple[str, ...]]]:
    found: list[tuple[Path, tuple[str, ...]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for jn, entries in TARGETS.items():
                cand = p / jn
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append((cand, entries))
        elif p.is_file() and p.name in TARGETS and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append((p, TARGETS[p.name]))
    return found


def _verify_nested_stored(jar_path: Path) -> int:
    count = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JAR not ZIP_STORED in {jar_path.name}: {info.filename}")
                count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Neon XHigh UI/Menus/JEI/JourneyMap/FTB/QoL/IPN/Nourished/GuideME ASM patcher (MC 26.4)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if any pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    mode.add_argument("--self-test", action="store_true", help="Copy-only check/apply/idempotency/ZIP verification")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target jar path(s)")
    args = parser.parse_args(argv)

    targets = _collect_targets(args.paths)
    if not targets:
        print(f"[xhbh-ui-menus] ERROR: no target jars found in {args.paths}", file=sys.stderr)
        return 2

    tool = None
    pending = 0
    try:
        tool = _CompiledTool(args.asm_dir)
        for jar, entries in targets:
            if args.self_test:
                with tempfile.TemporaryDirectory(prefix="oalgo_xhbh_ui_st_") as td:
                    work = Path(td) / jar.name
                    shutil.copy2(jar, work)
                    rc0, _, m0 = tool.run_on_jar(work, entries, "check")
                    _, upd1, m1 = tool.run_on_jar(work, entries, "apply")
                    rewrite_jar(work, upd1)
                    sha1 = sha256_file(work)
                    rc1, _, mpost = tool.run_on_jar(work, entries, "check")
                    if rc1 != 0:
                        raise RuntimeError(f"Post-apply check failed on {jar.name}: {mpost}")
                    _, upd2, m2 = tool.run_on_jar(work, entries, "apply")
                    if upd2:
                        raise RuntimeError(f"Idempotency failed on {jar.name}: second apply returned {len(upd2)} updates")
                    sha2 = sha256_file(work)
                    if sha1 != sha2:
                        raise RuntimeError(f"Idempotency SHA mismatch on {jar.name}: {sha1} != {sha2}")
                    verify_zip_integrity(work)
                    stored_jij = _verify_nested_stored(work)
                    print(
                        f"[xhbh-ui-menus] SELF-TEST PASS {jar.name} ({len(entries)} classes, "
                        f"jij_stored={stored_jij}): pre_rc={rc0} post_rc={rc1} sha256={sha2[:16]}"
                    )
                continue

            rc, _, detail = tool.run_on_jar(jar, entries, "check")
            if args.check:
                status = "OK" if rc == 0 else "PENDING"
                print(f"[xhbh-ui-menus] CHECK {status}: {jar.name} ({detail})")
                if rc != 0:
                    pending += 1
                continue
            if rc == 0:
                print(f"[xhbh-ui-menus] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = tool.run_on_jar(jar, entries, "apply")
            rewrite_jar(jar, updates)
            rc_after, _, detail_after = tool.run_on_jar(jar, entries, "check")
            if rc_after != 0:
                raise RuntimeError(f"Post-apply check failed on {jar.name}: {detail_after}")
            stored_jij = _verify_nested_stored(jar)
            print(f"[xhbh-ui-menus] APPLIED: {jar.name} (updated={len(updates)}/{len(entries)}, jij_stored={stored_jij}; {msg})")
    except Exception as exc:
        print(f"[xhbh-ui-menus] ERROR: {exc}", file=sys.stderr)
        return 2
    finally:
        if tool is not None:
            tool.close()

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
