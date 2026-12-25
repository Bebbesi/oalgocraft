#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Sophisticated-Suite-26.4.jar (Wave 3 Slice 24 audit).

Real, proven bugs fixed (sophisticatedcore 1.5.48, sophisticatedstorage 1.5.140,
sophisticatedbackpacks 3.26.29, sophisticatedbackpackscreateintegration 0.1.10.199+26.4):
  1. BatteryUpgradeWrapper.receiveFromStorage:
     - Passed requested `toReceive` instead of extracted `received` to innerReceiveEnergy (FREE FE DUPE).
  2. HopperUpgradeWrapper.{moveItems,getItemHandlerHolder}:
     - moveItems committed when `extracted > 0` instead of `extracted == inserted` (ITEM DUPE).
     - getItemHandlerHolder guarded unchecked `(ServerLevel) level` cast with `instanceof ServerLevel`.
  3. CompactingUpgradeWrapper.tryCompacting:
     - Subsequent loop iterations extracted `totalCount` instead of `totalCount - extracted` (overshoot/loss).
  4. RestockUpgradeWrapper & DepositUpgradeWrapper slot transfer lambdas:
     - Wrapped insert+extract in nested `Transaction.open(tx)` committing only when `extracted == moved`,
       and skipped empty resources (fixes item dupe/void on partial extract).
  5. ItemDisplaySettingsTab & NoSortSettingsTab `getSlotOverlayColor`:
     - Added `& 0x00FFFFFF` before `| 0x50000000` so selected-slot overlays are translucent instead of opaque.
  6. BackpackScreen, MountedBackpackScreen, DecorationTableScreen, SettingsScreen `keyPressed`:
     - Replaced legacy GLFW Escape key `256` with SDL3 scancode `41` (`InputConstants.KEY_ESCAPE`).
  7. AnvilUpgradeTab$1 & ColorPicker$1 `mouseClicked`:
     - Returns `true` when editable so clicking rename/hex inputs while holding an item does not drop it.
  8. CopyBackpackDataFunction.apply:
     - Returns `getBackpack().copy()` instead of aliasing the live BlockEntity backpack ItemStack.
  9. CraftingUpgradeTab.slotIsNotCoveredAt:
     - Null-checks `resultListPositionDimensions.getFirst()/getSecond()` before dereferencing (fixes NPE).
 10. BackpackGuiTransform.fit:
     - Clamps `halfWidth = Math.min(0.5, ...)` before `Math.clamp` (fixes float-rounding IAE).
 11. StorageScreenBase.{extractContents,extractSlot,mouseClicked}:
     - Restores dead `extractTooltip(g, mouseX, mouseY)` call when `modalOverlay == null`.
     - Fixes `this.quickCraftSlots.remove(slot)` typo -> `this.customQuickCraftSlots.remove(slot)`.
     - Calls `this.setFocused(null)` when unfocusing a `WidgetBase` (restores Q/F/1-9 and first Escape).
 12. SettingsScreen.extractContents:
     - Restores dead `extractTooltip(g, mouseX, mouseY)` call (restores tooltips + template input toggle).
 13. DecorationTableScreen.{extractContents,extractTooltip,mouseClicked}:
     - Restores dead `extractSlot` calls inside translated pose when `colorPicker == null`.
     - Restores dead `extractTooltip(g, mouseX, mouseY)` call and result parts-needed tooltip.
     - Calls `this.setFocused(null)` when unfocusing a `WidgetBase`.
 14. TankBlockEntity.lambda$getUpdateTag$0 & TankItemLinkedStorageEndpointAdapter.lambda$synchronizePrimaryCarrier$0:
     - Guards `getVirtualCarrierSnapshot()` with `isPresent()` instead of `.orElseThrow()` (fixes NSE).
 15. TankContainerHandler.{fillHandler,drainHandler} & SwapEmptyFluidContainerHandler.{lambda$insert$0,lambda$extract$0}:
     - fillHandler/drainHandler use nested `Transaction.open(tx)` requiring exact `extracted == filled` / `inserted == extracted`;
       drainHandler scans for first non-empty tank slot and caps empty-tank drain by tank capacity.
     - SwapEmptyFluidContainerHandler checks `itemAccess.exchange(...) == 1` before mutating `contents` and
       verifies held item matches `fullContainer.full()` on extract.
 16. PumpUpgradeWrapper.{fillFromBlockInRange,fillFromBlock}:
     - Adds `basePos` to `searchedPositions` on BFS start and guards `level.hasChunkAt(pos)`.
 17. ControllerBlockEntityBase.{addLinkedBlock,rebuildLinkedBlockConnections,lambda$verifyStoragesConnected$3}:
     - Uses `WorldHelper.getLoadedBlockEntity` instead of `getBlockEntity` to avoid force-loading linked chunks.
     - Skips removing unloaded single-block storages in `verifyStoragesConnected` (`hasChunkAt` for all keys).
 18. XpPumpUpgradeWrapper.{tryGivePlayerExperienceFromTank,tryFillTankWithPlayerExperience}:
     - Early-returns when `maxXpPoints <= 0` (prevents negative XP crash).
 19. ToolSwapperUpgradeWrapper (both `tryToSwapTool` overloads):
     - Requires `extracted == 1 && (mainHand.isEmpty() || inserted == mainHand.getCount())` before committing.
 20. MobCatcherUpgradeItem.canSwapUpgradeFor:
     - Delegates non-`MobCatcherUpgradeItem` swaps to `super.canSwapUpgradeFor` so `mob_catcher_contains_mobs` holds.
 21. StorageContainerMenuBase.setUpgradeEnabled:
     - Checks `wrapper.canBeDisabled()` before calling `wrapper.setEnabled(enabled)`.
 22. BackpackBlockEntityRenderer.getDisplayItemQuad:
     - Guards null `DataComponents.ITEM_MODEL` and returns the resolved quad directly instead of assigning then
       returning `null` / poisoning a single shared field across backpack tiers.
 23. GuiHelper.renderSlotsBackground:
     - Decrements `remainingSlotHeight` by `Math.min(remainingSlotHeight, 12)` instead of `Math.min(slotHeight, 12)`.
 24. ColorPicker$ColorGradientArea & ColorPicker$RainbowSlider:
     - Clamps saturation, value, and hue to `[0.0F, 1.0F]`.
 25. Resources:
     - `assets/sophisticatedcore/lang/en_us.json`: adds missing `"fluid.sophisticatedcore.xp_still": "Experience"`.
     - `assets/sophisticatedstorage/models/block/barrel_part/locked.json`: replaces `"minecraft:missingno"` particle
       with `"sophisticatedstorage:block/lock"`.

Note: Intentionally preserves all `patch_swarm_v23_sophisticated_mouse_release_26_4.py` markers
(`oalgo$superMouseReleased`, `oalgo$handleHoveredSlotKey`) and all other prior Sophisticated patcher markers.

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier). Preserves ZIP_STORED on nested JARs.
"""
from __future__ import annotations

import argparse
import json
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
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Sophisticated-Suite-26.4.jar")
HELPER_ENTRY = "net/p3pp3rf1y/sophisticatedcore/OalgoSophV25Helper.class"

TARGET_CLASSES = (
    "net/p3pp3rf1y/sophisticatedcore/upgrades/battery/BatteryUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedcore/upgrades/compacting/CompactingUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/restock/RestockUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/deposit/DepositUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedcore/settings/itemdisplay/ItemDisplaySettingsTab.class",
    "net/p3pp3rf1y/sophisticatedcore/settings/nosort/NoSortSettingsTab.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/client/gui/BackpackScreen.class",
    "net/p3pp3rf1y/sophisticatedbackpackscreateintegration/client/MountedBackpackScreen.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/SettingsScreen.class",
    "net/p3pp3rf1y/sophisticatedstorage/client/gui/DecorationTableScreen.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/anvil/AnvilUpgradeTab$1.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker$1.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker$ColorGradientArea.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker$RainbowSlider.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/data/CopyBackpackDataFunction.class",
    "net/p3pp3rf1y/sophisticatedcore/upgrades/crafting/CraftingUpgradeTab.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackGuiTransform.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/utils/GuiHelper.class",
    "net/p3pp3rf1y/sophisticatedstorage/block/TankBlockEntity.class",
    "net/p3pp3rf1y/sophisticatedstorage/block/TankItemLinkedStorageEndpointAdapter.class",
    "net/p3pp3rf1y/sophisticatedcore/upgrades/tank/TankContainerHandler.class",
    "net/p3pp3rf1y/sophisticatedcore/upgrades/tank/TankContainerHandler$SwapEmptyFluidContainerHandler.class",
    "net/p3pp3rf1y/sophisticatedcore/upgrades/pump/PumpUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedcore/controller/ControllerBlockEntityBase.class",
    "net/p3pp3rf1y/sophisticatedcore/upgrades/xppump/XpPumpUpgradeWrapper.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/mobcatcher/MobCatcherUpgradeItem.class",
    "net/p3pp3rf1y/sophisticatedcore/common/gui/StorageContainerMenuBase.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer.class",
    "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/toolswapper/ToolSwapperUpgradeWrapper.class",
)

LANG_ENTRY = "assets/sophisticatedcore/lang/en_us.json"
LANG_KEY = "fluid.sophisticatedcore.xp_still"
LANG_VAL = "Experience"
MODEL_ENTRY = "assets/sophisticatedstorage/models/block/barrel_part/locked.json"

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSophV25 {
    private static final String HELPER = "net/p3pp3rf1y/sophisticatedcore/OalgoSophV25Helper";
    private static final String ITEM_RESOURCE = "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String FLUID_RESOURCE = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String RESOURCE = "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String GUI_GFX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String SLOT = "net/minecraft/world/inventory/Slot";
    private static final String KEY_EVT = "net/minecraft/client/input/KeyEvent";
    private static final String MOUSE_EVT = "net/minecraft/client/input/MouseButtonEvent";
    private static final String WIDGET_BASE = "net/p3pp3rf1y/sophisticatedcore/client/gui/controls/WidgetBase";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    private static final String WORLD_HELPER = "net/p3pp3rf1y/sophisticatedcore/util/WorldHelper";
    private static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    private static final String TAG = "net/minecraft/nbt/Tag";

    private static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, true), 0);
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn, String name) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, name);
        return out;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        throw new RuntimeException("Method not found: " + cn.name + "." + name + desc);
    }

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static void moveSlot(ResourceHandler from, int slot, ItemResource res, int amount, ResourceHandler to, TransactionContext tx, List transferred)
        // Only commits child tx and appends to transferred when extracted == moved > 0.
        {
            String desc = "(L" + RES_HANDLER + ";IL" + ITEM_RESOURCE + ";IL" + RES_HANDLER + ";L" + TX_CTX + ";Ljava/util/List;)V";
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "moveSlot", desc, null, null);
            InsnList il = mn.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lStart = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lCloseOk = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "open", "(L" + TX_CTX + ";)L" + TX + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(lStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "insert", "(L" + RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFLE, lCloseOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "extract", "(IL" + RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCloseOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "toStack", "(I)L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lCloseOk);
            il.add(new FrameNode(Opcodes.F_NEW, 9,
                new Object[]{RES_HANDLER, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, RES_HANDLER, TX_CTX, "java/util/List", TX, Opcodes.INTEGER},
                0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRet));
            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 8,
                new Object[]{RES_HANDLER, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, RES_HANDLER, TX_CTX, "java/util/List", TX},
                1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{RES_HANDLER, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, RES_HANDLER, TX_CTX, "java/util/List"},
                0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lCloseOk, lCatch, "java/lang/Throwable"));
            cn.methods.add(mn);
        }

        // public static FluidResource findFirstNonEmptyFluid(ResourceHandler handler)
        {
            String desc = "(L" + RES_HANDLER + ";)L" + FLUID_RESOURCE + ";";
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "findFirstNonEmptyFluid", desc, null, null);
            InsnList il = mn.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{RES_HANDLER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "getResource", "(I)L" + RESOURCE + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID_RESOURCE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{RES_HANDLER, Opcodes.INTEGER, Opcodes.INTEGER, FLUID_RESOURCE}, 0, new Object[]{}));
            il.add(new IincInsnNode(1, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{RES_HANDLER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_RESOURCE, "EMPTY", "L" + FLUID_RESOURCE + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static int checkedSwapInsert(ResourceHandler inv, ItemStack mainHand, TransactionContext tx)
        // Returns 1 if mainHand is empty OR full mainHand count was inserted, else 0.
        {
            String desc = "(L" + RES_HANDLER + ";L" + ITEM_STACK + ";L" + TX_CTX + ";)Z";
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "swapInsertAll", desc, null, null);
            InsnList il = mn.instructions;
            LabelNode lOk = new LabelNode();
            LabelNode lFail = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_RESOURCE, "of", "(L" + ITEM_STACK + ";)L" + ITEM_RESOURCE + ";", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "insert", "(L" + RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFail));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{RES_HANDLER, ITEM_STACK, TX_CTX}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFail);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{RES_HANDLER, ITEM_STACK, TX_CTX, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // public static float clamp01(float v)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "clamp01", "(F)F", null, null);
            InsnList il = mn.instructions;
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new VarInsnNode(Opcodes.FLOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
            il.add(new InsnNode(Opcodes.FRETURN));
            cn.methods.add(mn);
        }

        // public static void putOptionalTag(CompoundTag tag, String key, Optional opt)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "putOptionalTag",
                "(L" + COMPOUND_TAG + ";Ljava/lang/String;Ljava/util/Optional;)V", null, null);
            InsnList il = mn.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "put", "(Ljava/lang/String;L" + TAG + ";)L" + TAG + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{COMPOUND_TAG, "java/lang/String", "java/util/Optional"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        return writeClass(cn, HELPER);
    }

    private static boolean isEscape256(AbstractInsnNode n) {
        return n instanceof IntInsnNode i && i.getOpcode() == Opcodes.SIPUSH && i.operand == 256;
    }

    private static int replaceEscape256(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isEscape256(n)) {
                ((IntInsnNode) n).operand = 41;
                count++;
            }
        }
        return count;
    }

    // 1. BatteryUpgradeWrapper.receiveFromStorage: iload 4 (toReceive) -> iload 5 (received)
    private static byte[] patchBattery(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "receiveFromStorage", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("innerReceiveEnergy")
                && n.getPrevious() != null && n.getPrevious().getPrevious() instanceof VarInsnNode vi
                && vi.getOpcode() == Opcodes.ILOAD && vi.var == 4) {
                vi.var = 5;
                changed = true;
            }
        }
        if (!changed) {
            // Check already patched
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("innerReceiveEnergy")
                    && n.getPrevious() != null && n.getPrevious().getPrevious() instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                    return b;
                }
            }
            throw new RuntimeException("BatteryUpgradeWrapper.receiveFromStorage pattern not found");
        }
        return writeClass(cn, cn.name);
    }

    // 2. HopperUpgradeWrapper: moveItems (extracted == inserted) + getItemHandlerHolder (instanceof ServerLevel)
    private static byte[] patchHopper(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode move = reqMethod(cn, "moveItems", null);
        for (AbstractInsnNode n = move.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 9
                && n.getNext() instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ILOAD && vi2.var == 9
                && vi2.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE) {
                move.instructions.insert(vi2, new VarInsnNode(Opcodes.ILOAD, 8));
                ji.setOpcode(Opcodes.IF_ICMPNE);
                changed = true;
                break;
            }
        }
        MethodNode get = reqMethod(cn, "getItemHandlerHolder",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/core/Direction;Z)Lnet/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper$ItemHandlerHolder;");
        for (AbstractInsnNode n = get.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(SERVER_LEVEL)) {
                AbstractInsnNode prev = ti.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    // Check if already guarded
                    boolean guarded = false;
                    for (AbstractInsnNode c = get.instructions.getFirst(); c != null; c = c.getNext()) {
                        if (c instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.INSTANCEOF && t2.desc.equals(SERVER_LEVEL)) {
                            guarded = true;
                            break;
                        }
                    }
                    if (!guarded) {
                        LabelNode lCast = new LabelNode();
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
                        guard.add(new JumpInsnNode(Opcodes.IFNE, lCast));
                        guard.add(new InsnNode(Opcodes.ACONST_NULL));
                        guard.add(new InsnNode(Opcodes.ARETURN));
                        guard.add(lCast);
                        guard.add(new FrameNode(Opcodes.F_NEW, 5,
                            new Object[]{cn.name, LEVEL, BLOCK_POS, "net/minecraft/core/Direction", Opcodes.INTEGER}, 0, new Object[]{}));
                        AbstractInsnNode aload0 = get.instructions.getFirst();
                        // Insert right before `aload_0; aload_1; aload_2; aload_3; aload_1; checkcast ServerLevel`
                        AbstractInsnNode anchor = prev.getPrevious().getPrevious().getPrevious().getPrevious();
                        get.instructions.insertBefore(anchor, guard);
                        changed = true;
                    }
                    break;
                }
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 3. CompactingUpgradeWrapper.tryCompacting: extract totalCount - extracted
    private static byte[] patchCompacting(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "tryCompacting", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("extract")
                && mi.desc.equals("(IL" + RESOURCE + ";IL" + TX_CTX + ";)I")) {
                AbstractInsnNode argAmt = n.getPrevious().getPrevious();
                if (argAmt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                    InsnList sub = new InsnList();
                    sub.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    sub.add(new InsnNode(Opcodes.ISUB));
                    mn.instructions.insert(argAmt, sub);
                    changed = true;
                    break;
                }
            }
        }
        if (!changed) {
            // Check already patched
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.ISUB && n.getPrevious() instanceof VarInsnNode vi && vi.var == 10) return b;
            }
            throw new RuntimeException("CompactingUpgradeWrapper.tryCompacting pattern not found");
        }
        return writeClass(cn, cn.name);
    }

    // 4a. RestockUpgradeWrapper.lambda$restockFromHandler$0 -> OalgoSophV25Helper.moveSlot(...)
    private static byte[] patchRestock(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "lambda$restockFromHandler$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("moveSlot")) return b;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); // handler
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false)); // slot
        il.add(new VarInsnNode(Opcodes.ALOAD, 5)); // resource
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false)); // amount
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); // filteredTarget
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); // tx
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); // transferredStacks
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "moveSlot",
            "(L" + RES_HANDLER + ";IL" + ITEM_RESOURCE + ";IL" + RES_HANDLER + ";L" + TX_CTX + ";Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return writeClass(cn, cn.name);
    }

    // 4b. DepositUpgradeWrapper.lambda$depositToHandler$0 -> OalgoSophV25Helper.moveSlot(...)
    private static byte[] patchDeposit(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "lambda$depositToHandler$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("moveSlot")) return b;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "storageWrapper", "Lnet/p3pp3rf1y/sophisticatedcore/api/IStorageWrapper;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/p3pp3rf1y/sophisticatedcore/api/IStorageWrapper",
            "getInventoryForUpgradeProcessing", "()Lnet/p3pp3rf1y/sophisticatedcore/inventory/ITrackedContentsItemResourceHandler;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "moveSlot",
            "(L" + RES_HANDLER + ";IL" + ITEM_RESOURCE + ";IL" + RES_HANDLER + ";L" + TX_CTX + ";Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return writeClass(cn, cn.name);
    }

    // 5. ItemDisplaySettingsTab & NoSortSettingsTab: add & 0x00FFFFFF before | 1342177280
    private static byte[] patchOverlayColor(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "getSlotOverlayColor", "(IZ)Ljava/util/Optional;");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Integer.valueOf(1342177280).equals(ldc.cst)
                && n.getNext() != null && n.getNext().getOpcode() == Opcodes.IOR) {
                AbstractInsnNode prev = n.getPrevious();
                if (!(prev != null && prev.getOpcode() == Opcodes.IAND)) {
                    InsnList mask = new InsnList();
                    mask.add(new LdcInsnNode(0x00FFFFFF));
                    mask.add(new InsnNode(Opcodes.IAND));
                    mn.instructions.insertBefore(n, mask);
                    changed = true;
                }
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 6. Escape 256 -> SDL3 41
    private static byte[] patchEscape(byte[] b) {
        ClassNode cn = readClass(b);
        int c = replaceEscape256(reqMethod(cn, "keyPressed", "(L" + KEY_EVT + ";)Z"));
        return c > 0 ? writeClass(cn, cn.name) : b;
    }

    // 7. AnvilUpgradeTab$1 & ColorPicker$1: return super.mouseClicked(...) | isEditable()
    private static byte[] patchTextBoxClick(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "mouseClicked", "(L" + MOUSE_EVT + ";Z)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IOR) return b;
        }
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IRETURN && n.getPrevious() instanceof MethodInsnNode mi && mi.name.equals("mouseClicked")) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isEditable", "()Z", false));
                il.add(new InsnNode(Opcodes.IOR));
                mn.instructions.insertBefore(n, il);
                changed = true;
                break;
            }
        }
        if (!changed) throw new RuntimeException(cn.name + ".mouseClicked pattern not found");
        return writeClass(cn, cn.name);
    }

    // 8. CopyBackpackDataFunction.apply: call .copy() on getBackpack()
    private static byte[] patchCopyBackpack(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "apply", "(L" + ITEM_STACK + ";Lnet/minecraft/world/level/storage/loot/LootContext;)L" + ITEM_STACK + ";");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getBackpack")
                && !(n.getNext() instanceof MethodInsnNode m2 && m2.name.equals("copy"))) {
                mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 9. CraftingUpgradeTab.slotIsNotCoveredAt: null-check pair.getFirst() and pair.getSecond()
    private static byte[] patchCraftingTab(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "slotIsNotCoveredAt", "(L" + SLOT + ";DD)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 6
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) return b;
        }
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 7) {
                LabelNode lNonNull = new LabelNode();
                LabelNode lOk = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, lNonNull));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                guard.add(lNonNull);
                guard.add(new FrameNode(Opcodes.F_NEW, 6,
                    new Object[]{cn.name, SLOT, Opcodes.DOUBLE, Opcodes.DOUBLE,
                        "net/p3pp3rf1y/sophisticatedcore/client/gui/utils/Position",
                        "net/p3pp3rf1y/sophisticatedcore/client/gui/utils/Dimension"},
                    0, new Object[]{}));
                guard.add(new InsnNode(Opcodes.ICONST_1));
                guard.add(new InsnNode(Opcodes.IRETURN));
                guard.add(lOk);
                guard.add(new FrameNode(Opcodes.F_NEW, 6,
                    new Object[]{cn.name, SLOT, Opcodes.DOUBLE, Opcodes.DOUBLE,
                        "net/p3pp3rf1y/sophisticatedcore/client/gui/utils/Position",
                        "net/p3pp3rf1y/sophisticatedcore/client/gui/utils/Dimension"},
                    0, new Object[]{}));
                // Wait: double occupies 2 slots! Slot indices: 0=this, 1=slot, 2-3=mouseX, 4-5=mouseY, 6=pos, 7=dim (6 logical entries in F_NEW)
                mn.instructions.insert(vi, guard);
                changed = true;
                break;
            }
        }
        if (!changed) throw new RuntimeException("CraftingUpgradeTab.slotIsNotCoveredAt pattern not found");
        return writeClass(cn, cn.name);
    }

    // 10. BackpackGuiTransform.fit: halfWidth = Math.min(0.5, ...)
    private static byte[] patchGuiTransform(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "fit", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Double.valueOf(0.5d).equals(ldc.cst)
                && n.getNext() instanceof MethodInsnNode mi && mi.name.equals("min")
                && mi.getNext() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DSTORE && vi.var == 11) {
                return b;
            }
        }
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DSTORE && vi.var == 11) {
                InsnList il = new InsnList();
                il.add(new LdcInsnNode(0.5d));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
                mn.instructions.insertBefore(vi, il);
                changed = true;
                break;
            }
        }
        if (!changed) throw new RuntimeException("BackpackGuiTransform.fit pattern not found");
        return writeClass(cn, cn.name);
    }

    // Helper: append `this.setFocused(null);` after `widgetBase.setFocused(false);`
    private static boolean patchUnfocusNull(ClassNode cn, MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(WIDGET_BASE) && mi.name.equals("setFocused")) {
                AbstractInsnNode next = n.getNext();
                if (next instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                    && next.getNext() instanceof InsnNode i && i.getOpcode() == Opcodes.ACONST_NULL
                    && next.getNext().getNext() instanceof MethodInsnNode m2 && m2.name.equals("setFocused")) {
                    return false;
                }
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setFocused",
                    "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)V", false));
                mn.instructions.insert(n, il);
                return true;
            }
        }
        return false;
    }

    // 11. StorageScreenBase: restore extractTooltip (when modalOverlay==null), fix quickCraftSlots typo, setFocused(null)
    private static byte[] patchStorageScreen(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode ec = reqMethod(cn, "extractContents", "(L" + GUI_GFX + ";)V");
        boolean hasTooltipCall = false;
        for (AbstractInsnNode n = ec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("extractTooltip")) { hasTooltipCall = true; break; }
        }
        if (!hasTooltipCall) {
            for (AbstractInsnNode n = ec.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("renderDebugExclusionAreas")) {
                    AbstractInsnNode anchor = n.getPrevious().getPrevious(); // aload_0; aload_1; invokevirtual
                    LabelNode lSkip = new LabelNode();
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "modalOverlay", "L" + WIDGET_BASE + ";"));
                    il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSkip));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "extractTooltip", "(L" + GUI_GFX + ";II)V", false));
                    il.add(lSkip);
                    il.add(new FrameNode(Opcodes.F_NEW, 5,
                        new Object[]{cn.name, GUI_GFX, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT}, 0, new Object[]{}));
                    ec.instructions.insertBefore(anchor, il);
                    changed = true;
                    break;
                }
            }
        }
        MethodNode es = reqMethod(cn, "extractSlot", "(L" + GUI_GFX + ";L" + SLOT + ";II)V");
        for (AbstractInsnNode n = es.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("quickCraftSlots")
                && n.getNext() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2
                && vi.getNext() instanceof MethodInsnNode mi && mi.name.equals("remove")) {
                fi.owner = cn.name;
                fi.name = "customQuickCraftSlots";
                changed = true;
                break;
            }
        }
        if (patchUnfocusNull(cn, reqMethod(cn, "mouseClicked", "(L" + MOUSE_EVT + ";Z)Z"))) changed = true;
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 12. SettingsScreen: Escape 256 -> 41 + restore extractTooltip in extractContents
    private static byte[] patchSettingsScreen(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = replaceEscape256(reqMethod(cn, "keyPressed", "(L" + KEY_EVT + ";)Z")) > 0;
        MethodNode ec = reqMethod(cn, "extractContents", "(L" + GUI_GFX + ";)V");
        boolean hasTip = false;
        for (AbstractInsnNode n = ec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("extractTooltip")) { hasTip = true; break; }
        }
        if (!hasTip) {
            AbstractInsnNode ret = ec.instructions.getLast();
            while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "extractTooltip", "(L" + GUI_GFX + ";II)V", false));
            ec.instructions.insertBefore(ret, il);
            changed = true;
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 13. DecorationTableScreen: Escape 256 -> 41, setFocused(null), restore extractSlot + extractTooltip + parts tooltip
    private static byte[] patchDecorationScreen(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = replaceEscape256(reqMethod(cn, "keyPressed", "(L" + KEY_EVT + ";)Z")) > 0;
        if (patchUnfocusNull(cn, reqMethod(cn, "mouseClicked", "(L" + MOUSE_EVT + ";Z)Z"))) changed = true;

        MethodNode ec = reqMethod(cn, "extractContents", "(L" + GUI_GFX + ";)V");
        boolean hasSlotLoop = false;
        for (AbstractInsnNode n = ec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("extractTooltip")) { hasSlotLoop = true; break; }
        }
        if (!hasSlotLoop) {
            // Insert before final RETURN
            AbstractInsnNode ret = ec.instructions.getLast();
            while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
            LabelNode lLoop = new LabelNode();
            LabelNode lEndLoop = new LabelNode();
            LabelNode lTip = new LabelNode();
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "colorPicker", "Lnet/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker;"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lTip));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GFX, "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "pushMatrix", "()Lorg/joml/Matrix3x2fStack;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GFX, "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "leftPos", "I"));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "topPos", "I"));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "translate", "(FF)Lorg/joml/Matrix3x2f;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "menu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/AbstractContainerMenu", "slots", "Lnet/minecraft/core/NonNullList;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{cn.name, GUI_GFX, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEndLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "extractSlot", "(L" + GUI_GFX + ";L" + SLOT + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEndLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, GUI_GFX, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GFX, "pose", "()Lorg/joml/Matrix3x2fStack;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3x2fStack", "popMatrix", "()Lorg/joml/Matrix3x2fStack;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lTip);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, GUI_GFX, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "extractTooltip", "(L" + GUI_GFX + ";II)V", false));
            ec.instructions.insertBefore(ret, il);
            changed = true;
        }
        // Also emit result parts-needed tooltip in extractTooltip when hovering non-empty slot
        MethodNode et = reqMethod(cn, "extractTooltip", "(L" + GUI_GFX + ";II)V");
        boolean hasResultTip = false;
        for (AbstractInsnNode n = et.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getTooltipFromContainerItem")) { hasResultTip = true; break; }
        }
        if (!hasResultTip) {
            AbstractInsnNode ret = et.instructions.getLast();
            while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
            LabelNode lDone = new LabelNode();
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getRawHoveredSlot", "()L" + SLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getTooltipFromContainerItem",
                "(L" + ITEM_STACK + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", "Lnet/minecraft/client/gui/Font;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GFX, "setComponentTooltipForNextFrame",
                "(Lnet/minecraft/client/gui/Font;Ljava/util/List;II)V", false));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, GUI_GFX, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            et.instructions.insertBefore(ret, il);
            changed = true;
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 14a. TankBlockEntity.lambda$getUpdateTag$0: guard getVirtualCarrierSnapshot().orElseThrow()
    private static byte[] patchTankBE(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "lambda$getUpdateTag$0", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getVirtualCarrierSnapshot")
                && n.getNext() instanceof MethodInsnNode m2 && m2.name.equals("orElseThrow")) {
                AbstractInsnNode chk = m2.getNext();
                AbstractInsnNode put = chk.getNext();
                AbstractInsnNode pop = put.getNext();
                mn.instructions.remove(m2);
                mn.instructions.remove(chk);
                mn.instructions.remove(put);
                mn.instructions.remove(pop);
                mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "putOptionalTag",
                    "(L" + COMPOUND_TAG + ";Ljava/lang/String;Ljava/util/Optional;)V", false));
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 14b. TankItemLinkedStorageEndpointAdapter.lambda$synchronizePrimaryCarrier$0: guard orElseThrow
    private static byte[] patchTankAdapter(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "lambda$synchronizePrimaryCarrier$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isEmpty")) return b;
        }
        // Check first call at line 67: host.getVirtualCarrierSnapshot().orElseThrow()
        AbstractInsnNode firstGet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getVirtualCarrierSnapshot")
                && n.getNext() instanceof MethodInsnNode m2 && m2.name.equals("orElseThrow")) {
                firstGet = n;
                break;
            }
        }
        if (firstGet == null) return b;
        // Replace both orElseThrow() calls by storing carrier snapshot into local 9 (after checking isPresent)
        LabelNode lPresent = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 3));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/p3pp3rf1y/sophisticatedstorage/block/TankLinkedStorageHostWrapper",
            "getVirtualCarrierSnapshot", "()Ljava/util/Optional;", false));
        prefix.add(new VarInsnNode(Opcodes.ASTORE, 9));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 9));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lPresent));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lPresent);
        prefix.add(new FrameNode(Opcodes.F_NEW, 10,
            new Object[]{ITEM_STACK,
                "net/p3pp3rf1y/sophisticatedcore/linkedstorage/LinkedStorageGroupManager",
                "net/p3pp3rf1y/sophisticatedcore/linkedstorage/LinkedStorageEndpointData",
                "net/p3pp3rf1y/sophisticatedstorage/block/TankLinkedStorageHostWrapper",
                "net/p3pp3rf1y/sophisticatedstorage/block/TankTier", Opcodes.INTEGER, COMPOUND_TAG,
                Opcodes.TOP, Opcodes.TOP, "java/util/Optional"}, 0, new Object[]{}));
        // Insert right before `aload_3; invokevirtual getVirtualCarrierSnapshot`
        mn.instructions.insertBefore(firstGet.getPrevious(), prefix);
        List<AbstractInsnNode> toReplace = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("orElseThrow")
                && n.getPrevious() instanceof MethodInsnNode mPrev && mPrev.name.equals("getVirtualCarrierSnapshot")) {
                toReplace.add(n);
            }
        }
        for (AbstractInsnNode orElse : toReplace) {
            AbstractInsnNode gvc = orElse.getPrevious();
            AbstractInsnNode aload3 = gvc.getPrevious();
            mn.instructions.set(aload3, new VarInsnNode(Opcodes.ALOAD, 9));
            mn.instructions.remove(gvc);
            mn.instructions.set(orElse, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        }
        // Keep local 9 (Optional) live across all original expanded frames after lPresent.
        boolean pastPresent = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n == lPresent) { pastPresent = true; continue; }
            if (pastPresent && n instanceof FrameNode fn) {
                List<Object> locs = new ArrayList<>();
                if (fn.local != null) locs.addAll(fn.local);
                while (locs.size() < 9) locs.add(Opcodes.TOP);
                if (locs.size() == 9) locs.add("java/util/Optional");
                else locs.set(9, "java/util/Optional");
                fn.type = Opcodes.F_NEW;
                fn.local = locs;
            }
        }
        mn.localVariables = null;
        return writeClass(cn, cn.name);
    }

    // 15a. TankContainerHandler: fillHandler & drainHandler use nested Transaction + exact check + findFirstNonEmptyFluid + empty cap
    private static byte[] patchTankContainerHandler(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;

        MethodNode fill = reqMethod(cn, "fillHandler", "(L" + RES_HANDLER + ";L" + TX_CTX + ";)I");
        boolean fillPatched = false;
        for (AbstractInsnNode n = fill.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(TX) && mi.name.equals("open")) { fillPatched = true; break; }
        }
        if (!fillPatched) {
            fill.instructions.clear();
            fill.tryCatchBlocks.clear();
            fill.localVariables = null;
            InsnList il = fill.instructions;
            LabelNode lRet0 = new LabelNode();
            LabelNode lStart = new LabelNode();
            LabelNode lClose0 = new LabelNode();
            LabelNode lCatch = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getContents", "()L" + FLUID_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isValidFluidHandler", "(L" + RES_HANDLER + ";Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUID_RESOURCE, "of", "(L" + FLUID_STACK + ";)L" + FLUID_RESOURCE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "open", "(L" + TX_CTX + ";)L" + TX + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(lStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getAmount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "insert", "(L" + RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFLE, lClose0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "extract", "(L" + FLUID_RESOURCE + ";IL" + TX_CTX + ";Z)I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lClose0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lClose0);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK, FLUID_RESOURCE, TX, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK, FLUID_RESOURCE, TX}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(lRet0);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            fill.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lClose0, lCatch, "java/lang/Throwable"));
            changed = true;
        }

        MethodNode drain = reqMethod(cn, "drainHandler", "(L" + RES_HANDLER + ";L" + TX_CTX + ";)I");
        boolean drainPatched = false;
        for (AbstractInsnNode n = drain.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("findFirstNonEmptyFluid")) { drainPatched = true; break; }
        }
        if (!drainPatched) {
            drain.instructions.clear();
            drain.tryCatchBlocks.clear();
            drain.localVariables = null;
            InsnList il = drain.instructions;
            LabelNode lRet0 = new LabelNode();
            LabelNode lHaveRes = new LabelNode();
            LabelNode lCapOk = new LabelNode();
            LabelNode lStart = new LabelNode();
            LabelNode lClose0 = new LabelNode();
            LabelNode lCatch = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getContents", "()L" + FLUID_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isValidFluidHandler", "(L" + RES_HANDLER + ";Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lHaveRes));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findFirstNonEmptyFluid", "(L" + RES_HANDLER + ";)L" + FLUID_RESOURCE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCapOk));
            il.add(lHaveRes);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUID_RESOURCE, "of", "(L" + FLUID_STACK + ";)L" + FLUID_RESOURCE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lCapOk);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK, FLUID_RESOURCE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet0));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getTankCapacity", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getAmount", "()I", false));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFLE, lRet0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "open", "(L" + TX_CTX + ";)L" + TX + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "extract", "(L" + RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFLE, lClose0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "insert", "(L" + FLUID_RESOURCE + ";IL" + TX_CTX + ";Z)I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lClose0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lClose0);
            il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK, FLUID_RESOURCE, Opcodes.INTEGER, TX, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK, FLUID_RESOURCE, Opcodes.INTEGER, TX}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(lRet0);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, RES_HANDLER, TX_CTX, FLUID_STACK}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            drain.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lClose0, lCatch, "java/lang/Throwable"));
            changed = true;
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 15b. SwapEmptyFluidContainerHandler: check exchange()==1 and match full item on extract
    private static byte[] patchSwapEmpty(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        String fcd = "net/p3pp3rf1y/sophisticatedcore/upgrades/tank/TankContainerHandler$SwapEmptyFluidContainerHandler$FullContainerDefinition";
        String ia = "net/neoforged/neoforge/transfer/access/ItemAccess";

        MethodNode ins = reqMethod(cn, "lambda$insert$0", null);
        boolean insDone = false;
        for (AbstractInsnNode n = ins.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) { insDone = true; break; }
        }
        if (!insDone) {
            ins.instructions.clear();
            ins.localVariables = null;
            InsnList il = ins.instructions;
            LabelNode lZero = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fcd, "capacity", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + ia + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fcd, "full", "()L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_RESOURCE, "of", "(L" + ITEM_STACK + ";)L" + ITEM_RESOURCE + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ia, "exchange", "(L" + ITEM_RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_RESOURCE, "toStack", "(I)L" + FLUID_STACK + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "contents", "L" + FLUID_STACK + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lZero);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, Opcodes.INTEGER, TX_CTX, FLUID_RESOURCE, fcd, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }

        MethodNode ext = reqMethod(cn, "lambda$extract$0", null);
        boolean extDone = false;
        boolean extAbiFix = false;
        for (AbstractInsnNode n = ext.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ia) && mi.name.equals("getResource")
                && mi.desc.equals("()L" + RESOURCE + ";")) {
                mi.desc = "()L" + ITEM_RESOURCE + ";";
                if (nxt instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(ITEM_RESOURCE)) {
                    ext.instructions.remove(ti);
                    nxt = mi.getNext();
                }
                extAbiFix = true;
                changed = true;
            }
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) { extDone = true; }
            n = nxt;
        }
        if (!extDone && !extAbiFix) {
            ext.instructions.clear();
            ext.localVariables = null;
            InsnList il = ext.instructions;
            LabelNode lZero = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isValid", "(IL" + FLUID_RESOURCE + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fcd, "capacity", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + ia + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ia, "getResource", "()L" + ITEM_RESOURCE + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fcd, "full", "()L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "matches", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + ia + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "empty", "Lnet/minecraft/world/item/Item;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_RESOURCE, "of", "(L" + ITEM_STACK + ";)L" + ITEM_RESOURCE + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ia, "exchange", "(L" + ITEM_RESOURCE + ";IL" + TX_CTX + ";)I", true));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_STACK, "EMPTY", "L" + FLUID_STACK + ";"));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "contents", "L" + FLUID_STACK + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lZero);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, FLUID_RESOURCE, Opcodes.INTEGER, TX_CTX, fcd}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 16. PumpUpgradeWrapper: add basePos to searchedPositions + guard level.hasChunkAt(pos) in fillFromBlock
    private static byte[] patchPump(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode range = reqMethod(cn, "fillFromBlockInRange", null);
        boolean hasBaseAdd = false;
        for (AbstractInsnNode n = range.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 6
                && vi.getNext() instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 2) {
                hasBaseAdd = true;
                break;
            }
        }
        if (!hasBaseAdd) {
            for (AbstractInsnNode n = range.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/LinkedList") && mi.name.equals("add")) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
                    il.add(new InsnNode(Opcodes.POP));
                    range.instructions.insert(n.getNext(), il); // after POP
                    changed = true;
                    break;
                }
            }
        }
        MethodNode ffb = reqMethod(cn, "fillFromBlock", null);
        boolean hasChunk = false;
        for (AbstractInsnNode n = ffb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("hasChunkAt")) { hasChunk = true; break; }
        }
        if (!hasChunk) {
            LabelNode lLoaded = new LabelNode();
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "hasChunkAt", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lLoaded);
            il.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{cn.name, LEVEL, BLOCK_POS, RES_HANDLER, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            ffb.instructions.insert(il);
            changed = true;
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 17. ControllerBlockEntityBase: getBlockEntity -> getLoadedBlockEntity + always check hasChunkAt in verifyStoragesConnected
    private static byte[] patchController(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        for (String name : new String[]{"addLinkedBlock", "rebuildLinkedBlockConnections"}) {
            MethodNode mn = reqMethod(cn, name, null);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(WORLD_HELPER) && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";Ljava/lang/Class;)Ljava/util/Optional;")) {
                    mi.name = "getLoadedBlockEntity";
                    mi.desc = "(L" + LEVEL + ";L" + BLOCK_POS + ";Ljava/lang/Class;)Ljava/util/Optional;";
                    changed = true;
                }
            }
        }
        MethodNode v = reqMethod(cn, "lambda$verifyStoragesConnected$3", "(L" + BLOCK_POS + ";)V");
        for (AbstractInsnNode n = v.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("groupId")
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                // Remove `getStorageKey().groupId() == null` short-circuit so hasChunkAt guards ALL storages
                AbstractInsnNode cur = ji;
                AbstractInsnNode aload0 = ji;
                while (aload0 != null && !(aload0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
                    aload0 = aload0.getPrevious();
                }
                if (aload0 != null) {
                    AbstractInsnNode p = aload0;
                    while (p != null) {
                        AbstractInsnNode next = p.getNext();
                        v.instructions.remove(p);
                        if (p == cur) break;
                        p = next;
                    }
                    changed = true;
                }
                break;
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 18. XpPumpUpgradeWrapper: guard maxXpPoints <= 0
    private static byte[] patchXpPump(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        for (String name : new String[]{"tryGivePlayerExperienceFromTank", "tryFillTankWithPlayerExperience"}) {
            MethodNode mn = reqMethod(cn, name, "(Lnet/minecraft/world/entity/player/Player;Lnet/p3pp3rf1y/sophisticatedcore/api/IStorageFluidHandler;IZ)V");
            boolean done = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5
                    && vi.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGT) {
                    done = true;
                    break;
                }
            }
            if (!done) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 5) {
                        LabelNode lPos = new LabelNode();
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                        il.add(new JumpInsnNode(Opcodes.IFGT, lPos));
                        il.add(new InsnNode(Opcodes.RETURN));
                        il.add(lPos);
                        il.add(new FrameNode(Opcodes.F_NEW, 6,
                            new Object[]{cn.name, "net/minecraft/world/entity/player/Player",
                                "net/p3pp3rf1y/sophisticatedcore/api/IStorageFluidHandler",
                                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                        mn.instructions.insert(vi, il);
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 19. ToolSwapperUpgradeWrapper: both tryToSwapTool overloads use swapInsertAll (no partial insert item loss)
    private static byte[] patchToolSwapper(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode m1 = reqMethod(cn, "tryToSwapTool",
            "(Lnet/minecraft/world/entity/player/Player;L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;DL" + ITEM_STACK + ";)Z");
        boolean m1Done = false;
        for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("swapInsertAll")) { m1Done = true; break; }
        }
        if (!m1Done) {
            for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("insert")
                    && mi.owner.equals("net/p3pp3rf1y/sophisticatedcore/inventory/InventoryHandler")
                    && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE) {
                    // Replace: aload 13; aload 6; ItemResource.of; aload 6; getCount; aload 15; insert; ifle
                    // with: aload 13; aload 6; aload 15; swapInsertAll; ifeq
                    AbstractInsnNode pCount = n.getPrevious().getPrevious(); // getCount
                    AbstractInsnNode pAload6b = pCount.getPrevious();
                    AbstractInsnNode pOf = pAload6b.getPrevious();
                    m1.instructions.remove(pOf);
                    m1.instructions.remove(pAload6b);
                    m1.instructions.remove(pCount);
                    m1.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "swapInsertAll",
                        "(L" + RES_HANDLER + ";L" + ITEM_STACK + ";L" + TX_CTX + ";)Z", false));
                    ji.setOpcode(Opcodes.IFEQ);
                    changed = true;
                    break;
                }
            }
        }
        MethodNode m2 = reqMethod(cn, "tryToSwapTool",
            "(Lnet/minecraft/world/entity/player/Player;Ljava/util/function/Predicate;Lnet/minecraft/resources/Identifier;)Z");
        boolean m2Done = false;
        for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("swapInsertAll")) { m2Done = true; break; }
        }
        if (!m2Done) {
            for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("insert")
                    && mi.owner.equals("net/p3pp3rf1y/sophisticatedcore/inventory/ITrackedContentsItemResourceHandler")
                    && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    AbstractInsnNode pCount = n.getPrevious().getPrevious();
                    AbstractInsnNode pAload4b = pCount.getPrevious();
                    AbstractInsnNode pOf = pAload4b.getPrevious();
                    m2.instructions.remove(pOf);
                    m2.instructions.remove(pAload4b);
                    m2.instructions.remove(pCount);
                    m2.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "swapInsertAll",
                        "(L" + RES_HANDLER + ";L" + ITEM_STACK + ";L" + TX_CTX + ";)Z", false));
                    // IFNE -> stay IFNE (true = ok)
                    changed = true;
                    break;
                }
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 20. MobCatcherUpgradeItem.canSwapUpgradeFor: delegate non-MobCatcherUpgradeItem swaps to super
    private static byte[] patchMobCatcher(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "canSwapUpgradeFor", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("canSwapUpgradeFor")) return b;
        }
        LabelNode lIsMob = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lIsMob));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "canSwapUpgradeFor", mn.desc, false));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lIsMob);
        guard.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{cn.name, ITEM_STACK, Opcodes.INTEGER, "net/p3pp3rf1y/sophisticatedcore/api/IStorageWrapper", Opcodes.INTEGER},
            0, new Object[]{}));
        mn.instructions.insert(guard);
        return writeClass(cn, cn.name);
    }

    // 21. StorageContainerMenuBase.setUpgradeEnabled: check wrapper.canBeDisabled()
    private static byte[] patchMenuSetEnabled(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "setUpgradeEnabled", "(IZ)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("canBeDisabled")) return b;
        }
        String iuw = "net/p3pp3rf1y/sophisticatedcore/upgrades/IUpgradeWrapper";
        LabelNode lCan = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, iuw));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iuw, "canBeDisabled", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCan));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCan);
        guard.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map"}, 0, new Object[]{}));
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("containsKey")
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                AbstractInsnNode after = ji.label.getNext();
                while (after instanceof FrameNode || after instanceof LineNumberNode || after instanceof LabelNode) {
                    after = after.getNext();
                }
                if (after != null) {
                    mn.instructions.insertBefore(after, guard);
                    return writeClass(cn, cn.name);
                }
            }
        }
        throw new RuntimeException("StorageContainerMenuBase.setUpgradeEnabled pattern not found");
    }

    // 22. BackpackBlockEntityRenderer.getDisplayItemQuad: null-guard ITEM_MODEL and return resolved quad directly
    private static byte[] patchBackpackBER(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "getDisplayItemQuad", "(L" + ITEM_STACK + ";)Lnet/minecraft/client/resources/model/geometry/BakedQuad;");
        boolean already = true;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("displayItemQuad")) { already = false; break; }
        }
        if (already) return b;
        mn.instructions.clear();
        mn.localVariables = null;
        String id = "net/minecraft/resources/Identifier";
        String bim = "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackItemModel";
        String bbm = "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockModel$BlockStateModel";
        InsnList il = mn.instructions;
        LabelNode lNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "ITEM_MODEL", "Lnet/minecraft/core/component/DataComponentType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, id));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getModelManager", "()Lnet/minecraft/client/resources/model/ModelManager;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/ModelManager", "getItemModel",
            "(L" + id + ";)Lnet/minecraft/client/renderer/item/ItemModel;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, bim));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, bim));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bim, "getBaseModel", "()L" + bbm + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bbm, "getDisplayItemQuad", "()Lnet/minecraft/client/resources/model/geometry/BakedQuad;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, ITEM_STACK}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return writeClass(cn, cn.name);
    }

    // 23. GuiHelper.renderSlotsBackground: iload 4 (slotHeight) -> iload 6 (remainingSlotHeight)
    private static byte[] patchGuiHelper(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "renderSlotsBackground", "(L" + GUI_GFX + ";IIII)V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("min")
                && n.getPrevious() instanceof IntInsnNode ii && ii.operand == 12
                && ii.getPrevious() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 4) {
                vi.var = 6;
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn, cn.name) : b;
    }

    // 24a. ColorPicker$ColorGradientArea: clamp saturation & value
    private static byte[] patchColorGrad(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "setColorBasedOnMouseCoords", "(DD)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("clamp01")) return b;
        }
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FSTORE && (vi.var == 9 || vi.var == 10)) {
                mn.instructions.insertBefore(vi, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "clamp01", "(F)F", false));
                c++;
            }
        }
        if (c != 2) throw new RuntimeException("ColorGradientArea clamp targets=" + c);
        return writeClass(cn, cn.name);
    }

    // 24b. ColorPicker$RainbowSlider: clamp hue
    private static byte[] patchColorSlider(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "setHueBasedOnMouseY", "(D)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("clamp01")) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("hue")) {
                mn.instructions.insertBefore(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "clamp01", "(F)F", false));
                return writeClass(cn, cn.name);
            }
        }
        throw new RuntimeException("RainbowSlider clamp target not found");
    }

    public static void main(String[] args) throws Exception {
        Path inDir = Paths.get(args[0]);
        Path outDir = Paths.get(args[1]);
        Files.createDirectories(outDir);

        Map<String, java.util.function.Function<byte[], byte[]>> handlers = new LinkedHashMap<>();
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/battery/BatteryUpgradeWrapper.class", PatchSophV25::patchBattery);
        handlers.put("net/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper.class", PatchSophV25::patchHopper);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/compacting/CompactingUpgradeWrapper.class", PatchSophV25::patchCompacting);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/upgrades/restock/RestockUpgradeWrapper.class", PatchSophV25::patchRestock);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/upgrades/deposit/DepositUpgradeWrapper.class", PatchSophV25::patchDeposit);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/settings/itemdisplay/ItemDisplaySettingsTab.class", PatchSophV25::patchOverlayColor);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/settings/nosort/NoSortSettingsTab.class", PatchSophV25::patchOverlayColor);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/client/gui/BackpackScreen.class", PatchSophV25::patchEscape);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpackscreateintegration/client/MountedBackpackScreen.class", PatchSophV25::patchEscape);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/client/gui/SettingsScreen.class", PatchSophV25::patchSettingsScreen);
        handlers.put("net/p3pp3rf1y/sophisticatedstorage/client/gui/DecorationTableScreen.class", PatchSophV25::patchDecorationScreen);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase.class", PatchSophV25::patchStorageScreen);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/upgrades/anvil/AnvilUpgradeTab$1.class", PatchSophV25::patchTextBoxClick);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker$1.class", PatchSophV25::patchTextBoxClick);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker$ColorGradientArea.class", PatchSophV25::patchColorGrad);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/client/gui/controls/ColorPicker$RainbowSlider.class", PatchSophV25::patchColorSlider);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/data/CopyBackpackDataFunction.class", PatchSophV25::patchCopyBackpack);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/crafting/CraftingUpgradeTab.class", PatchSophV25::patchCraftingTab);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackGuiTransform.class", PatchSophV25::patchGuiTransform);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/client/gui/utils/GuiHelper.class", PatchSophV25::patchGuiHelper);
        handlers.put("net/p3pp3rf1y/sophisticatedstorage/block/TankBlockEntity.class", PatchSophV25::patchTankBE);
        handlers.put("net/p3pp3rf1y/sophisticatedstorage/block/TankItemLinkedStorageEndpointAdapter.class", PatchSophV25::patchTankAdapter);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/tank/TankContainerHandler.class", PatchSophV25::patchTankContainerHandler);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/tank/TankContainerHandler$SwapEmptyFluidContainerHandler.class", PatchSophV25::patchSwapEmpty);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/pump/PumpUpgradeWrapper.class", PatchSophV25::patchPump);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/controller/ControllerBlockEntityBase.class", PatchSophV25::patchController);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/upgrades/xppump/XpPumpUpgradeWrapper.class", PatchSophV25::patchXpPump);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/upgrades/mobcatcher/MobCatcherUpgradeItem.class", PatchSophV25::patchMobCatcher);
        handlers.put("net/p3pp3rf1y/sophisticatedcore/common/gui/StorageContainerMenuBase.class", PatchSophV25::patchMenuSetEnabled);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer.class", PatchSophV25::patchBackpackBER);
        handlers.put("net/p3pp3rf1y/sophisticatedbackpacks/upgrades/toolswapper/ToolSwapperUpgradeWrapper.class", PatchSophV25::patchToolSwapper);

        int changed = 0;
        Path helperOut = outDir.resolve("net/p3pp3rf1y/sophisticatedcore/OalgoSophV25Helper.class");
        Files.createDirectories(helperOut.getParent());
        byte[] helperBytes = buildHelper();
        Path helperIn = inDir.resolve("net/p3pp3rf1y/sophisticatedcore/OalgoSophV25Helper.class");
        if (!Files.exists(helperIn) || !Arrays.equals(Files.readAllBytes(helperIn), helperBytes)) {
            Files.write(helperOut, helperBytes);
            changed++;
        }

        for (Map.Entry<String, java.util.function.Function<byte[], byte[]>> e : handlers.entrySet()) {
            Path p = inDir.resolve(e.getKey());
            if (!Files.exists(p)) throw new RuntimeException("Missing class: " + e.getKey());
            byte[] orig = Files.readAllBytes(p);
            byte[] updated = e.getValue().apply(orig);
            if (!Arrays.equals(orig, updated)) {
                Path o = outDir.resolve(e.getKey());
                Files.createDirectories(o.getParent());
                Files.write(o, updated);
                changed++;
            }
        }
        System.out.println("CHANGED=" + changed);
    }
}
"""


def _patch_resources(zf: zipfile.ZipFile) -> dict[str, bytes]:
    updates: dict[str, bytes] = {}
    lang_raw = zf.read(LANG_ENTRY)
    lang_data = json.loads(lang_raw.decode("utf-8"))
    if lang_data.get(LANG_KEY) != LANG_VAL:
        lang_data[LANG_KEY] = LANG_VAL
        updates[LANG_ENTRY] = (json.dumps(lang_data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    model_raw = zf.read(MODEL_ENTRY)
    model_data = json.loads(model_raw.decode("utf-8"))
    textures = model_data.get("textures", {})
    if textures.get("particle") == "minecraft:missingno":
        textures["particle"] = "sophisticatedstorage:block/lock"
        updates[MODEL_ENTRY] = (json.dumps(model_data, indent=2) + "\n").encode("utf-8")
    return updates


def _run_java_patcher(jar_path: Path) -> tuple[dict[str, bytes], int]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="soph_v25_") as tmp_str:
        tmp = Path(tmp_str)
        src_dir = tmp / "src"
        cls_dir = tmp / "cls"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        for d in (src_dir, cls_dir, in_dir, out_dir):
            d.mkdir(parents=True, exist_ok=True)
        java_file = src_dir / "PatchSophV25.java"
        java_file.write_text(PATCHER_JAVA, encoding="utf-8")
        subprocess.run(
            [str(javac), "-cp", asm_cp, "-d", str(cls_dir), str(java_file)],
            check=True,
        )
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in (*TARGET_CLASSES, HELPER_ENTRY):
                if entry in names:
                    dst = in_dir / entry
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(entry))
            res_updates = _patch_resources(zf)
        res = subprocess.run(
            [str(java), "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "PatchSophV25", str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"PatchSophV25 failed rc={res.returncode}:\n{res.stdout}\n{res.stderr}")
        changed = 0
        for line in res.stdout.splitlines():
            if line.startswith("CHANGED="):
                changed = int(line.split("=", 1)[1].strip())
        updates: dict[str, bytes] = dict(res_updates)
        for p in out_dir.rglob("*.class"):
            rel = p.relative_to(out_dir).as_posix()
            updates[rel] = p.read_bytes()
        return updates, changed + len(res_updates)


def check_jar(jar_path: Path) -> int:
    updates, pending = _run_java_patcher(jar_path)
    if pending == 0 and not updates:
        print(f"OK pending=0 {jar_path}")
        return 0
    print(f"PENDING={pending} entries={sorted(updates)} {jar_path}")
    return 1


def _verify_zip(jar_path: Path) -> tuple[str | None, int, list[str]]:
    verify_zip_integrity(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        seen: set[str] = set()
        dups = 0
        bad_jij: list[str] = []
        for info in zf.infolist():
            if info.filename in seen:
                dups += 1
            seen.add(info.filename)
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
        return bad, dups, bad_jij


def _rewrite_jar_with_new(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".v25tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in updates:
                    write_zip_entry(zout, info, updates[info.filename])
                    written.add(info.filename)
                else:
                    write_zip_entry(zout, info, zin.read(info.filename))
            for name in sorted(updates):
                if name not in written:
                    new_info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, updates[name])
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def apply_jar(jar_path: Path) -> int:
    updates, pending = _run_java_patcher(jar_path)
    if pending == 0 and not updates:
        print(f"ALREADY_PATCHED {jar_path} sha256={sha256_file(jar_path)}")
        return 0
    _rewrite_jar_with_new(jar_path, updates)
    bad, dups, bad_jij = _verify_zip(jar_path)
    if bad is not None or dups != 0 or bad_jij:
        raise RuntimeError(f"ZIP verify failed: testzip={bad} dups={dups} bad_jij={bad_jij}")
    print(f"APPLIED={len(updates)} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)} testzip=None dups=0 bad_jij=[]")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="soph_v25_test_") as tmp_str:
        tmp = Path(tmp_str)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)
        apply_jar(j1)
        sha1 = sha256_file(j1)
        updates_after, pending_after = _run_java_patcher(j1)
        idem = (pending_after == 0 and not updates_after)
        apply_jar(j1)
        idem = idem and (sha256_file(j1) == sha1)
        apply_jar(j2)
        det = (sha256_file(j2) == sha1)
        bad, dups, bad_jij = _verify_zip(j1)
        neg = False
        try:
            neg_jar = tmp / "neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as zf:
                zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n")
            _run_java_patcher(neg_jar)
        except Exception:
            neg = True
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={bad} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and bad is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    if args.self_test:
        return self_test(jar)
    if args.apply:
        return apply_jar(jar)
    return check_jar(jar)


if __name__ == "__main__":
    raise SystemExit(main())
