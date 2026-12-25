#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Storage-Addons-Suite-26.4.jar (Wave 3 Slice 24 audit).

Real, proven bugs fixed (storagedrawers 26.4.0.2 + chameleon, toms_storage 2.13.0,
pipez 1.2.33+26.4, modularrouters 26.4.0.1):

Storage Drawers & Chameleon:
  1. CompactingHelper.findLowerTier:
     - Fixes IdentityHashMap lookup regression where findMatchingModCandidate returns a freshly
       allocated ItemStack(candidate), causing candidatesRate.get(modMatch) to return null -> NPE.
       Uses OalgoSaV25Helper.lookupRateByItem (preserves OalgoStorageAuditHelper.stacksToItems).
  2. StorageUtil.rebalanceDrawers(Stream<IDrawer>):
     - Uses long sums, aborts if aggCount > totalCap, breaks if availDrawers == 0, and uses
       availIdx++ < remainder (fixes 32-bit overflow wipe, / by zero, and infinite loop).
  3. AddUpgradeRecipe.assemble & UpgradeDetachedDrawerRecipe.assemble:
     - Uses ctx.drawer.copyWithCount(1) instead of ctx.drawer.copy() (fixes 16x/64x crafting dupe).
     - UpgradeDetachedDrawerRecipe saturates addedCap and writes data.getStorageMultiplier() instead
       of stale pre-upgrade cap into DetachedDrawerContents.
  4. BlockEntityFramingTable$BlockInventory.{removeItem,removeItemNoUpdate}:
     - Fixes slot <= getContainerSize() -> slot < getContainerSize() (prevents slot-5 OOB NPE).
  5. PlayerBoolConfigMessage.handleMessage:
     - Trusts server player.getUUID() instead of client-supplied uuid and allowlists only
       "invertShift" / "invertClick" keys (prevents spoofing and unbounded map DoS).
  6. chameleon.render.ReplacementBlockPart:
     - Buckets remapped quads per Direction ([0..5] + [6]=null) instead of flattening all 7 buckets
       into a single list returned for every face (fixes 7x overdraw / broken face culling).
       Preserves OalgoStorageAuditHelper.DIRECTIONS reference.
  7. ControllerData.getController & ItemUpgradeRemote.getBoundController:
     - Guards level.isLoaded(pos) so unloaded chunks are neither force-loaded nor permanently unbound.
  8. DrawerItemRepository.testPredicateExtract:
     - Calls drawer.canItemBeExtracted(stack, predicate) instead of canItemBeStored.

Tom's Simple Storage:
  9. OpenCrateBlockEntity$Handler.extract0:
     - Subtracts already-queued removals in this transaction for the same ItemEntity (prevents dupe).
 10. PlatformFilteredInventoryAccess.{getAmountAsLong,extract,getCapacityAsLong} & $1.getCount:
     - Clamps (count - 1L) and (cap - 1L) with Math.max(0L, ...) so keep-last never returns -1L.
 11. PolyFilter.lambda$updateState$1:
     - Filters out empty ItemStacks in addition to null.
 12. IInventoryAccess.pullMatchingStack:
     - Treats ext.isEmpty() like ext == null so later extracted items are not lost.
 13. BasicInventoryHopperBlock.useWithoutItem:
     - Drops filter item if player.getInventory().add(filter) returns false (no silent deletion).
 14. InventoryConfiguratorItem.action:
     - Uses (xSize+1)*(ySize+1)*(zSize+1) <= 64.0 so 1D/2D selections cannot bypass the 64-block cap.
 15. InventoryCableConnectorBlockEntity.{updateServer,isAccessibleFrom}:
     - Guards state.hasProperty(FACING) when getBlockStateIfLoaded returns Blocks.AIR.
     - Computes (long) range * (long) range before comparing distSqr (fixes int overflow).
 16. WorldPos.getBlockEntity & AdvWirelessTerminalItem.activateTerminal:
     - Null-guards server.getLevel(dim) for removed dimensions.
 17. FilingCabinetMenu.setRow:
     - Clamps row into valid range [0, maxRow] before calling LimitedContainer.setStartOffset.
 18. InventoryConfiguratorScreen.mouseClicked:
     - Checks SDL3 right-click (3) instead of left-click (1) on ItemFilterSlot.
 19. Resource assets/toms_storage/models/block/cable_connector/cable_connector.json:
     - Replaces legacy blocks/* texture refs with toms_storage:block/* and minecraft:block/white_wool.

Pipez:
 20. PipeLogicTileEntity.onRegisterCapability:
     - Fixes copy-paste Capabilities$Fluid.BLOCK -> Capabilities$Item.BLOCK on DummyItemHandler branch.
 21. UpgradeTileEntity.setExtracting:
     - Guards this.level != null before Containers.dropContents.
 22. FilterScreen.onItemTextChanged:
     - Resets this.item (not this.nbt) text color and clears filter.setTag(null) when trimmed text is empty.
 23. ExtractScreen.addQuickFilter:
     - Encodes fluidStack.getComponentsPatch() instead of container item's components in FluidFilter branch.
 24. EnergyPipeType.{receiveEqually,receiveOrdered}:
     - Ensures tileEntity.popRecursion() executes in a finally block on exceptions.

Modular Routers:
 25. Scheduler.{tick,WaitingTask.execute}:
     - Keeps local size synchronized with compaction and increments size on queue poll (fixes dropped
       tasks, null holes, and AIOOBE); checks --ticks <= 0L instead of == 0L (prevents underflow hang).
 26. ModularRouterBlockEntity.saveAdditional:
     - Fixes != EnergyDirection.FROM_ROUTER -> != EnergyDirection.TO_ROUTER (stops flipping on reload).
 27. MFLocator.lambda$setFilterStack$2:
     - Bounds-checks slot, writes modified module stack back via modules.set(...), calls recompileNeeded.
 28. Extruder2ModuleMenu$TemplateHandler.toTemplate:
     - Tracks actual built template count instead of checking this.stacks.size() (always 9).
 29. CompiledFluidModule.{tryPickupFluid,tryPourOutFluid,playFillSound}:
     - Guards world.isLoaded(pos) and checks !pickupBlock(...).isEmpty() (fixes INFINITE FLUID DUPE).
     - Only extracts/commits 1000 mB in tryPourOutFluid when fluid was actually placed or evaporated.
     - Uses Fluid.getPickupSound().orElse(null) in playFillSound (NeoForge 26.4 removed SoundActions.BUCKET_FILL).
 30. CompiledVacuumModule.{handleItemMode,handleXpMode}:
     - Skips item entity when computed transfer amount <= 0 before ItemStack.split (no negative split).
     - Uses xpBuffered >= xpRatio instead of >.
 31. InventoryUtils.transferItems:
     - Commits only when inserted == extracted (fixes partial-insert item deletion).
 32. RegexFilterScreen.{<init>,lambda$sendRegexToServer$0}:
     - Wraps RegexFilter.getRegexList(filterStack) in new ArrayList<>(...) (fixes immutable clear() UOE).
     - Calls RegexFilter.setRegexList instead of ModFilter.setModList.
 33. AbstractModuleScreen.init:
     - Initializes matchItemTagButton from flags().matchItemTags() instead of matchComponents().
 34. RouterMenu.quickMoveStack:
     - Uses moveItemStackTo(sourceStack, 0, 36, false) instead of 0..35 (includes hotbar slot 35).
 35. ModularRouterScreen.containerTick:
     - Loops module slots 37..45 (i < 46) instead of i < 45.

Note: Preserves all prior patcher markers (v23_storage_addons_audit, v23_pipez_mr_slice9, etc.)
and leaves pipez's verified MekanismUtils.oalgo$hasLegacyMekApi() guard intact.

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier). Preserves ZIP_STORED on nested JARs.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import shutil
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Storage-Addons-Suite-26.4.jar")
HELPER_ENTRY = "com/jaquadro/minecraft/storagedrawers/OalgoSaV25Helper.class"
TASK_ENTRY = "com/jaquadro/minecraft/storagedrawers/OalgoSaV25Helper$BoolConfigTask.class"
CABLE_MODEL_ENTRY = "assets/toms_storage/models/block/cable_connector/cable_connector.json"

TARGET_CLASSES = (
    "com/jaquadro/minecraft/storagedrawers/util/CompactingHelper.class",
    "com/jaquadro/minecraft/storagedrawers/storage/StorageUtil.class",
    "com/jaquadro/minecraft/storagedrawers/core/recipe/AddUpgradeRecipe.class",
    "com/jaquadro/minecraft/storagedrawers/core/recipe/UpgradeDetachedDrawerRecipe.class",
    "com/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityFramingTable$BlockInventory.class",
    "com/jaquadro/minecraft/storagedrawers/network/PlayerBoolConfigMessage.class",
    "com/texelsaurus/minecraft/chameleon/render/ReplacementBlockPart.class",
    "com/jaquadro/minecraft/storagedrawers/block/tile/tiledata/ControllerData.class",
    "com/jaquadro/minecraft/storagedrawers/item/ItemUpgradeRemote.class",
    "com/jaquadro/minecraft/storagedrawers/capabilities/DrawerItemRepository.class",
    "com/tom/storagemod/block/entity/OpenCrateBlockEntity$Handler.class",
    "com/tom/storagemod/inventory/PlatformFilteredInventoryAccess.class",
    "com/tom/storagemod/inventory/PlatformFilteredInventoryAccess$1.class",
    "com/tom/storagemod/inventory/filter/PolyFilter.class",
    "com/tom/storagemod/inventory/IInventoryAccess.class",
    "com/tom/storagemod/block/BasicInventoryHopperBlock.class",
    "com/tom/storagemod/item/InventoryConfiguratorItem.class",
    "com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class",
    "com/tom/storagemod/components/WorldPos.class",
    "com/tom/storagemod/item/AdvWirelessTerminalItem.class",
    "com/tom/storagemod/menu/FilingCabinetMenu.class",
    "com/tom/storagemod/screen/InventoryConfiguratorScreen.class",
    "de/maxhenkel/pipez/blocks/tileentity/PipeLogicTileEntity.class",
    "de/maxhenkel/pipez/blocks/tileentity/UpgradeTileEntity.class",
    "de/maxhenkel/pipez/gui/FilterScreen.class",
    "de/maxhenkel/pipez/gui/ExtractScreen.class",
    "de/maxhenkel/pipez/blocks/tileentity/types/EnergyPipeType.class",
    "me/desht/modularrouters/util/Scheduler.class",
    "me/desht/modularrouters/util/Scheduler$WaitingTask.class",
    "me/desht/modularrouters/block/tile/ModularRouterBlockEntity.class",
    "me/desht/modularrouters/util/MFLocator.class",
    "me/desht/modularrouters/container/Extruder2ModuleMenu$TemplateHandler.class",
    "me/desht/modularrouters/logic/compiled/CompiledFluidModule.class",
    "me/desht/modularrouters/logic/compiled/CompiledVacuumModule.class",
    "me/desht/modularrouters/util/InventoryUtils.class",
    "me/desht/modularrouters/client/gui/filter/RegexFilterScreen.class",
    "me/desht/modularrouters/client/gui/module/AbstractModuleScreen.class",
    "me/desht/modularrouters/container/RouterMenu.class",
    "me/desht/modularrouters/client/gui/ModularRouterScreen.class",
)

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSaV25 {
    private static final String HELPER = "com/jaquadro/minecraft/storagedrawers/OalgoSaV25Helper";
    private static final String TASK = HELPER + "$BoolConfigTask";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String IDRAWER = "com/jaquadro/minecraft/storagedrawers/api/storage/IDrawer";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_ACC = "net/minecraft/world/level/LevelAccessor";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String BAKED_QUAD = "net/minecraft/client/resources/model/geometry/BakedQuad";
    private static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    private static final String BSMP = "net/minecraft/client/renderer/block/dispatch/BlockStateModelPart";
    private static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String FLUID_RES = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String ITEM_RES = "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String MR_BE = "me/desht/modularrouters/block/tile/ModularRouterBlockEntity";
    private static final String MR_FLAG = MR_BE + "$RecompileFlag";
    private static final String PLAYER_CFG = "com/jaquadro/minecraft/storagedrawers/config/PlayerConfig";
    private static final String PLAYER_CFG_SET = "com/jaquadro/minecraft/storagedrawers/config/PlayerConfigSetting";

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

    private static ClassNode readClass(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        throw new RuntimeException("Method not found: " + cn.name + "." + name + desc);
    }

    private static byte[] buildBoolConfigTask() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = TASK;
        cn.superName = "java/lang/Object";
        cn.interfaces.add("java/lang/Runnable");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "uuid", "Ljava/util/UUID;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "key", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "value", "Z", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(Ljava/util/UUID;Ljava/lang/String;Z)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, TASK, "uuid", "Ljava/util/UUID;"));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, TASK, "key", "Ljava/lang/String;"));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, TASK, "value", "Z"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode run = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
        InsnList il = run.instructions;
        LabelNode lOkKey = new LabelNode();
        LabelNode lHaveMap = new LabelNode();
        LabelNode lRet = new LabelNode();
        il.add(new LdcInsnNode("invertShift"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "key", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOkKey));
        il.add(new LdcInsnNode("invertClick"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "key", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(lOkKey);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{TASK}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PLAYER_CFG, "serverPlayerConfigSettings", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "uuid", "Ljava/util/UUID;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(lHaveMap);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{TASK, "java/util/Map"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "key", "Ljava/lang/String;"));
        il.add(new TypeInsnNode(Opcodes.NEW, PLAYER_CFG_SET));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "key", "Ljava/lang/String;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "value", "Z"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "uuid", "Ljava/util/UUID;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PLAYER_CFG_SET, "<init>", "(Ljava/lang/String;Ljava/lang/Comparable;Ljava/util/UUID;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PLAYER_CFG, "serverPlayerConfigSettings", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "uuid", "Ljava/util/UUID;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{TASK}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(run);
        return writeClass(cn);
    }

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static Integer lookupRateByItem(Map map, ItemStack target)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "lookupRateByItem",
                "(Ljava/util/Map;L" + ITEM_STACK + ";)Ljava/lang/Integer;", null, null);
            InsnList il = mn.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", ITEM_STACK, "java/lang/Integer"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            LabelNode lIt = new LabelNode();
            il.add(lIt);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/Map", ITEM_STACK, "java/lang/Integer", "net/minecraft/world/item/Item", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/Map", ITEM_STACK, "java/lang/Integer", "net/minecraft/world/item/Item", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lIt));
            il.add(lEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/Map", ITEM_STACK, "java/lang/Integer", "net/minecraft/world/item/Item", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static Runnable boolConfigTask(UUID uuid, String key, boolean value)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "boolConfigTask",
                "(Ljava/util/UUID;Ljava/lang/String;Z)Ljava/lang/Runnable;", null, null);
            InsnList il = mn.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, TASK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TASK, "<init>", "(Ljava/util/UUID;Ljava/lang/String;Z)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static void rebalanceList(List drawers) - long sums, overflow/div0/hang-proof
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "rebalanceList", "(Ljava/util/List;)V", null, null);
            InsnList il = mn.instructions;
            // locals: 0=list, 1=n, 2=caps(int[]), 3=newAmt(int[]), 4-5=agg(long), 6-7=totalCap(long), 8=i
            LabelNode lRet = new LabelNode();
            LabelNode lSum = new LabelNode();
            LabelNode lSumDone = new LabelNode();
            LabelNode lOuter = new LabelNode();
            LabelNode lAvail = new LabelNode();
            LabelNode lAvailInc = new LabelNode();
            LabelNode lAvailDone = new LabelNode();
            LabelNode lDist = new LabelNode();
            LabelNode lDistRem0 = new LabelNode();
            LabelNode lDistRemOk = new LabelNode();
            LabelNode lDistNext = new LabelNode();
            LabelNode lDistDone = new LabelNode();
            LabelNode lWrite = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new VarInsnNode(Opcodes.LSTORE, 4));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new VarInsnNode(Opcodes.LSTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(lSum);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSumDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDRAWER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.LLOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDRAWER, "getStoredItemCount", "()I", true));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new VarInsnNode(Opcodes.LSTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDRAWER, "getMaxCapacity", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.LLOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new VarInsnNode(Opcodes.LSTORE, 6));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSum));
            il.add(lSumDone);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 4));
            il.add(new VarInsnNode(Opcodes.LLOAD, 6));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGT, lRet));
            il.add(lOuter);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 4));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLE, lDistDone));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // availDrawers
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9)); // i
            il.add(lAvail);
            il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAvailDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAvailInc));
            il.add(new IincInsnNode(8, 1));
            il.add(lAvailInc);
            il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAvail));
            il.add(lAvailDone);
            il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFLE, lDistDone));
            // dist (long) in 10-11, rem (long) in 12-13, availIdx in 14, i in 9
            il.add(new VarInsnNode(Opcodes.LLOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LDIV));
            il.add(new VarInsnNode(Opcodes.LSTORE, 10));
            il.add(new VarInsnNode(Opcodes.LLOAD, 4));
            il.add(new VarInsnNode(Opcodes.LLOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LMUL));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new VarInsnNode(Opcodes.LSTORE, 12));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(lDist);
            il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new JumpInsnNode(Opcodes.IFLE, lDistNext));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new VarInsnNode(Opcodes.LLOAD, 12));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGE, lDistRem0));
            il.add(new InsnNode(Opcodes.LCONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDistRemOk));
            il.add(lDistRem0);
            il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(lDistRemOk);
            il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 1, new Object[]{Opcodes.LONG}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 10));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
            il.add(new InsnNode(Opcodes.L2I));
            il.add(new VarInsnNode(Opcodes.ISTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.DUP2));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.LLOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new VarInsnNode(Opcodes.LSTORE, 4));
            il.add(new IincInsnNode(14, 1));
            il.add(lDistNext);
            il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDist));
            il.add(lDistDone);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(lWrite);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{"java/util/List", Opcodes.INTEGER, "[I", "[I", Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDRAWER));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDRAWER, "setStoredItemCount", "(I)V", true));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lWrite));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // public static int queuedRemovals(List stateList, ItemEntity entity)
        {
            String stCls = "com/tom/storagemod/block/entity/OpenCrateBlockEntity$State";
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "queuedRemovals",
                "(Ljava/util/List;Lnet/minecraft/world/entity/item/ItemEntity;)I", null, null);
            InsnList il = mn.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "net/minecraft/world/entity/item/ItemEntity", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, stCls));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, stCls, "entity", "Lnet/minecraft/world/entity/item/ItemEntity;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, stCls, "remove", "I"));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "net/minecraft/world/entity/item/ItemEntity", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "net/minecraft/world/entity/item/ItemEntity", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        // public static int satAdd(int a, int b)
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "satAdd", "(II)I", null, null);
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new LdcInsnNode((long) Integer.MAX_VALUE));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
            il.add(new InsnNode(Opcodes.L2I));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
        }

        return writeClass(cn);
    }

    // 1. CompactingHelper.findLowerTier: replace Map.get(modMatch) with OalgoSaV25Helper.lookupRateByItem(map, modMatch)
    private static byte[] patchCompactingHelper(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "findLowerTier", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("lookupRateByItem")) return b;
        }
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("get")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = HELPER;
                mi.name = "lookupRateByItem";
                mi.desc = "(Ljava/util/Map;L" + ITEM_STACK + ";)Ljava/lang/Integer;";
                mi.itf = false;
                if (mi.getNext() instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST) {
                    mn.instructions.remove(ti);
                }
                changed = true;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 2. StorageUtil.rebalanceDrawers(Stream) -> call OalgoSaV25Helper.rebalanceList(list)
    private static byte[] patchStorageUtil(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "rebalanceDrawers", "(Ljava/util/stream/Stream;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("rebalanceList")) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                AbstractInsnNode cur = vi.getNext();
                while (cur != null) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "rebalanceList", "(Ljava/util/List;)V", false));
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                return writeClass(cn);
            }
        }
        throw new RuntimeException("StorageUtil.rebalanceDrawers anchor not found");
    }

    // 3a. AddUpgradeRecipe.assemble: copy() -> copyWithCount(1)
    private static byte[] patchAddUpgradeRecipe(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "assemble", "(Lnet/minecraft/world/item/crafting/CraftingInput;)L" + ITEM_STACK + ";");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("copy")
                && n.getPrevious() instanceof FieldInsnNode fi && fi.name.equals("drawer")) {
                mn.instructions.insertBefore(n, new InsnNode(Opcodes.ICONST_1));
                mi.name = "copyWithCount";
                mi.desc = "(I)L" + ITEM_STACK + ";";
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 3b. UpgradeDetachedDrawerRecipe.assemble: copyWithCount(1), satAdd, pass updated multiplier to DetachedDrawerContents
    private static byte[] patchUpgradeDetached(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "assemble", "(Lnet/minecraft/world/item/crafting/CraftingInput;)L" + ITEM_STACK + ";");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("copy")
                && n.getPrevious() instanceof FieldInsnNode fi && fi.name.equals("drawer")) {
                mn.instructions.insertBefore(n, new InsnNode(Opcodes.ICONST_1));
                mi.name = "copyWithCount";
                mi.desc = "(I)L" + ITEM_STACK + ";";
                changed = true;
            } else if (n.getOpcode() == Opcodes.IADD && n.getNext() instanceof MethodInsnNode m2 && m2.name.equals("setStorageMultiplier")) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "satAdd", "(II)I", false));
                changed = true;
            } else if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 8
                && n.getNext() instanceof VarInsnNode v7 && v7.getOpcode() == Opcodes.ALOAD && v7.var == 7
                && v7.getNext() instanceof MethodInsnNode m3 && m3.name.equals("isHeavy")) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "com/jaquadro/minecraft/storagedrawers/block/tile/tiledata/DetachedDrawerData",
                    "getStorageMultiplier", "()I", false));
                mn.instructions.insertBefore(vi, rep);
                mn.instructions.remove(vi);
                changed = true;
                break;
            }
            n = nxt;
        }
        return changed ? writeClass(cn) : b;
    }

    // 4. BlockEntityFramingTable$BlockInventory: slot <= getContainerSize() -> slot < getContainerSize()
    private static byte[] patchFramingInv(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        for (String name : new String[]{"removeItem", "removeItemNoUpdate"}) {
            MethodNode mn = reqMethod(cn, name, null);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && n.getPrevious() instanceof MethodInsnNode mi && mi.name.equals("getContainerSize")) {
                    if (ji.getOpcode() == Opcodes.IF_ICMPGT) { ji.setOpcode(Opcodes.IF_ICMPGE); changed = true; }
                    else if (ji.getOpcode() == Opcodes.IF_ICMPLE) { ji.setOpcode(Opcodes.IF_ICMPLT); changed = true; }
                }
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 5. PlayerBoolConfigMessage.handleMessage: use player.getUUID() + allowlist keys via OalgoSaV25Helper.boolConfigTask
    private static byte[] patchPlayerBoolMsg(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode hm = reqMethod(cn, "handleMessage", "(Lnet/minecraft/world/entity/player/Player;Ljava/util/function/Consumer;)V");
        for (AbstractInsnNode n = hm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("boolConfigTask")) return b;
        }
        hm.instructions.clear();
        hm.localVariables = null;
        LabelNode lRet = new LabelNode();
        InsnList il = hm.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUUID", "()Ljava/util/UUID;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "key", "Ljava/lang/String;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "Z"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "boolConfigTask",
            "(Ljava/util/UUID;Ljava/lang/String;Z)Ljava/lang/Runnable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", "java/util/function/Consumer"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return writeClass(cn);
    }

    // 6. ReplacementBlockPart: bucket quads by Direction [0..5] + [6]=null (preserves OalgoStorageAuditHelper.DIRECTIONS)
    private static byte[] patchReplacementBlockPart(byte[] b) {
        ClassNode cn = readClass(b);
        for (FieldNode f : cn.fields) {
            if (f.name.equals("oalgo$byDir")) return b;
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$byDir", "[Ljava/util/List;", null, null));

        MethodNode init = reqMethod(cn, "<init>", "(L" + BSMP + ";L" + SPRITE + ";)V");
        init.instructions.clear();
        init.localVariables = null;
        InsnList il = init.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "quads", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(BipushNode(7));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/util/List"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$byDir", "[Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "parent", "L" + BSMP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sprite", "L" + SPRITE + ";"));

        // Populate bucket 6 (null direction)
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        LabelNode lNullLoop = new LabelNode();
        LabelNode lNullEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BSMP, "getQuads", "(L" + DIRECTION + ";)Ljava/util/List;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lNullLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, BSMP, SPRITE, "java/util/List", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNullEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BAKED_QUAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "remapQuad", "(L" + BAKED_QUAD + ";L" + SPRITE + ";)L" + BAKED_QUAD + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNullLoop));
        il.add(lNullEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, BSMP, SPRITE, "java/util/List", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byDir", "[Ljava/util/List;"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.AASTORE));

        // Populate buckets 0..5 using OalgoStorageAuditHelper.DIRECTIONS
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tom/storagemod/OalgoStorageAuditHelper", "DIRECTIONS", "[L" + DIRECTION + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        LabelNode lDirLoop = new LabelNode();
        LabelNode lDirEnd = new LabelNode();
        LabelNode lQLoop = new LabelNode();
        LabelNode lQEnd = new LabelNode();
        il.add(lDirLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, BSMP, SPRITE, "java/util/List", "[L" + DIRECTION + ";", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDirEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BSMP, "getQuads", "(L" + DIRECTION + ";)Ljava/util/List;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(lQLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{cn.name, BSMP, SPRITE, "java/util/List", "[L" + DIRECTION + ";", Opcodes.INTEGER, DIRECTION, "java/util/List", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lQEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BAKED_QUAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "remapQuad", "(L" + BAKED_QUAD + ";L" + SPRITE + ";)L" + BAKED_QUAD + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lQLoop));
        il.add(lQEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{cn.name, BSMP, SPRITE, "java/util/List", "[L" + DIRECTION + ";", Opcodes.INTEGER, DIRECTION, "java/util/List", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byDir", "[Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "get3DDataValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDirLoop));
        il.add(lDirEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, BSMP, SPRITE, "java/util/List", "[L" + DIRECTION + ";", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        MethodNode gq = reqMethod(cn, "getQuads", "(L" + DIRECTION + ";)Ljava/util/List;");
        gq.instructions.clear();
        gq.localVariables = null;
        LabelNode lDir = new LabelNode();
        gq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gq.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byDir", "[Ljava/util/List;"));
        gq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gq.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lDir));
        gq.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        gq.instructions.add(new InsnNode(Opcodes.AALOAD));
        gq.instructions.add(new InsnNode(Opcodes.ARETURN));
        gq.instructions.add(lDir);
        gq.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, DIRECTION}, 1, new Object[]{"[Ljava/util/List;"}));
        gq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gq.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "get3DDataValue", "()I", false));
        gq.instructions.add(new InsnNode(Opcodes.AALOAD));
        gq.instructions.add(new InsnNode(Opcodes.ARETURN));
        return writeClass(cn);
    }

    private static IntInsnNode BipushNode(int v) { return new IntInsnNode(Opcodes.BIPUSH, v); }

    // 7a. ControllerData.getController: guard isLoaded before getBlockEntity (do not unbind unloaded)
    private static byte[] patchControllerData(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "getController", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("getBlockEntity")) {
                AbstractInsnNode anchor = n.getPrevious().getPrevious().getPrevious().getPrevious(); // aload 1
                LabelNode lLoaded = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getLevel", "()L" + LEVEL + ";", false));
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "controllerCoord", "L" + BLOCK_POS + ";"));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
                g.add(new InsnNode(Opcodes.ACONST_NULL));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(lLoaded);
                g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/level/block/entity/BlockEntity"}, 0, new Object[]{}));
                mn.instructions.insertBefore(anchor, g);
                return writeClass(cn);
            }
        }
        throw new RuntimeException("ControllerData.getController anchor not found");
    }

    // 7b. ItemUpgradeRemote.getBoundController: guard level instanceof Level l && !l.isLoaded(pos)
    private static byte[] patchUpgradeRemote(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "getBoundController", "(L" + ITEM_STACK + ";L" + LEVEL_ACC + ";)Lcom/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityController;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL_ACC) && mi.name.equals("getBlockEntity")) {
                AbstractInsnNode anchor = n.getPrevious().getPrevious(); // aload 1
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new TypeInsnNode(Opcodes.INSTANCEOF, LEVEL));
                g.add(new JumpInsnNode(Opcodes.IFEQ, lOk));
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                g.add(new InsnNode(Opcodes.ACONST_NULL));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(lOk);
                g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ITEM_STACK, LEVEL_ACC, BLOCK_POS}, 0, new Object[]{}));
                mn.instructions.insertBefore(anchor, g);
                return writeClass(cn);
            }
        }
        throw new RuntimeException("ItemUpgradeRemote.getBoundController anchor not found");
    }

    // 8. DrawerItemRepository.testPredicateExtract: canItemBeStored -> canItemBeExtracted
    private static byte[] patchDrawerRepo(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "testPredicateExtract", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("canItemBeStored")) {
                mi.name = "canItemBeExtracted";
                changed = true;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 9. OpenCrateBlockEntity$Handler.extract0: subtract already-queued removals for same ItemEntity
    private static byte[] patchOpenCrate(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "extract0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(HELPER) && mi.name.equals("queuedRemovals")) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("getCount")) {
                LabelNode lPos = new LabelNode();
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "state", "Ljava/util/List;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "queuedRemovals",
                    "(Ljava/util/List;Lnet/minecraft/world/entity/item/ItemEntity;)I", false));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                mn.instructions.insert(n, il);
                return writeClass(cn);
            }
        }
        throw new RuntimeException("OpenCrateBlockEntity$Handler.extract0 anchor not found");
    }

    // 10. Clamp (x - 1L) with Math.max(0L, ...) in PlatformFilteredInventoryAccess and $1
    private static byte[] patchClampMinusOne(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("getAmountAsLong") && !mn.name.equals("extract") && !mn.name.equals("getCapacityAsLong") && !mn.name.equals("getCount")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.LSUB && n.getPrevious() != null && n.getPrevious().getOpcode() == Opcodes.LCONST_1) {
                    AbstractInsnNode nxt = n.getNext();
                    if (nxt != null && nxt.getOpcode() == Opcodes.LCONST_0) continue;
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.LCONST_0));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(JJ)J", false));
                    mn.instructions.insert(n, clamp);
                    changed = true;
                }
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 11. PolyFilter.lambda$updateState$1: also require !s.getStack().isEmpty()
    private static byte[] patchPolyFilter(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "lambda$updateState$1", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isEmpty")) return b;
        }
        mn.instructions.clear();
        mn.localVariables = null;
        LabelNode lFalse = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tom/storagemod/inventory/StoredItemStack", "getStack", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/tom/storagemod/inventory/StoredItemStack"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return writeClass(cn);
    }

    // 12. IInventoryAccess.pullMatchingStack: if (ext == null || ext.isEmpty()) ext = e;
    private static byte[] patchInvAccess(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "pullMatchingStack", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("isEmpty")) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 8
                && vi.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                LabelNode lAssign = new LabelNode();
                LabelNode origTarget = ji.label;
                ji.setOpcode(Opcodes.IFNULL);
                ji.label = lAssign;
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, origTarget));
                il.add(lAssign);
                il.add(new FrameNode(Opcodes.F_NEW, 10,
                    new Object[]{cn.name, ITEM_STACK, Opcodes.LONG,
                        "com/tom/storagemod/inventory/InventorySlot",
                        "com/tom/storagemod/inventory/IInventoryAccess$IInventoryChangeTracker",
                        "com/tom/storagemod/inventory/StoredItemStack",
                        "com/tom/storagemod/inventory/filter/ItemPredicate",
                        ITEM_STACK, Opcodes.LONG, ITEM_STACK}, 0, new Object[]{}));
                mn.instructions.insert(ji, il);
                return writeClass(cn);
            }
        }
        return b;
    }

    // 13. BasicInventoryHopperBlock.useWithoutItem: drop filter if inventory.add returns false
    private static byte[] patchHopperBlock(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "useWithoutItem", null);
        String dropDesc2 = "(L" + ITEM_STACK + ";Z)Lnet/minecraft/world/entity/item/ItemEntity;";
        String dropDesc3 = "(L" + ITEM_STACK + ";ZLnet/minecraft/util/Prediction;)Lnet/minecraft/world/entity/item/ItemEntity;";
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Player") && mi.name.equals("drop")) {
                if (mi.desc.equals(dropDesc3)) return b;
                if (mi.desc.equals(dropDesc2)) {
                    mn.instructions.insertBefore(mi, new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/util/Prediction", "SERVER_ONLY", "Lnet/minecraft/util/Prediction;"));
                    mi.desc = dropDesc3;
                    return writeClass(cn);
                }
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Inventory") && mi.name.equals("add")
                && n.getNext() != null && n.getNext().getOpcode() == Opcodes.POP) {
                AbstractInsnNode pop = n.getNext();
                // Reuse the existing LabelNode at bci 76 right after pop (already has a FrameNode).
                AbstractInsnNode afterPop = pop.getNext();
                while (afterPop != null && !(afterPop instanceof LabelNode)) afterPop = afterPop.getNext();
                LabelNode lDone = (LabelNode) afterPop;
                InsnList drop = new InsnList();
                drop.add(new JumpInsnNode(Opcodes.IFNE, lDone));
                drop.add(new VarInsnNode(Opcodes.ALOAD, 4));
                drop.add(new VarInsnNode(Opcodes.ALOAD, 6));
                drop.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tom/storagemod/block/entity/BasicInventoryHopperBlockEntity", "getFilter", "()L" + ITEM_STACK + ";", false));
                drop.add(new InsnNode(Opcodes.ICONST_0));
                drop.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/util/Prediction", "SERVER_ONLY", "Lnet/minecraft/util/Prediction;"));
                drop.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "drop", dropDesc3, false));
                drop.add(new InsnNode(Opcodes.POP));
                mn.instructions.insert(pop, drop);
                mn.instructions.remove(pop);
                return writeClass(cn);
            }
        }
        return b;
    }

    // 14. InventoryConfiguratorItem.action: (x+1)*(y+1)*(z+1) <= 64.0
    private static byte[] patchConfiguratorItem(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "action", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/phys/AABB")
                && (mi.name.equals("getXsize") || mi.name.equals("getYsize") || mi.name.equals("getZsize"))) {
                if (mi.getNext() != null && mi.getNext().getOpcode() == Opcodes.DCONST_1) continue;
                InsnList plus1 = new InsnList();
                plus1.add(new InsnNode(Opcodes.DCONST_1));
                plus1.add(new InsnNode(Opcodes.DADD));
                mn.instructions.insert(n, plus1);
                changed = true;
            } else if (n instanceof LdcInsnNode ldc && Double.valueOf(64.0d).equals(ldc.cst)
                && n.getNext() != null && n.getNext().getOpcode() == Opcodes.DCMPG) {
                ldc.cst = 65.0d;
                changed = true;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 15. InventoryCableConnectorBlockEntity: guard hasProperty(FACING) + long range*range
    private static byte[] patchCableConnectorBE(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode us = reqMethod(cn, "updateServer", "()V");
        boolean hasProp = false;
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("hasProperty")) { hasProp = true; break; }
        }
        if (!hasProp) {
            for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                    LabelNode lHas = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    g.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tom/storagemod/block/InventoryCableConnectorBlock", "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
                    g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFNE, lHas));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lHas);
                    g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.LONG, "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[]{}));
                    us.instructions.insert(vi, g);
                    changed = true;
                    break;
                }
            }
        }
        MethodNode ia = reqMethod(cn, "isAccessibleFrom", null);
        for (AbstractInsnNode n = ia.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IMUL && n.getNext() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 9) {
                // Replace `iload 9; iload 9; imul; istore 9; ... iload 9; i2d` with `iload 9; i2l; dup2; lmul; lstore 10; ... lload 10; l2d`
                AbstractInsnNode p1 = n.getPrevious();
                AbstractInsnNode p2 = p1.getPrevious();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ILOAD, 9));
                rep.add(new InsnNode(Opcodes.I2L));
                rep.add(new InsnNode(Opcodes.DUP2));
                rep.add(new InsnNode(Opcodes.LMUL));
                rep.add(new VarInsnNode(Opcodes.LSTORE, 10));
                ia.instructions.insertBefore(p2, rep);
                ia.instructions.remove(p2);
                ia.instructions.remove(p1);
                ia.instructions.remove(n);
                ia.instructions.remove(vi);
                for (AbstractInsnNode m = rep.getLast(); m != null; m = m.getNext()) {
                    if (m instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 9
                        && v2.getNext() != null && v2.getNext().getOpcode() == Opcodes.I2D) {
                        v2.setOpcode(Opcodes.LLOAD);
                        v2.var = 10;
                        ia.instructions.set(v2.getNext(), new InsnNode(Opcodes.L2D));
                        changed = true;
                        break;
                    }
                }
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 16a. WorldPos.getBlockEntity: null-guard server.getLevel(dim)
    private static byte[] patchWorldPos(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "getBlockEntity", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                g.add(new InsnNode(Opcodes.ACONST_NULL));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(lOk);
                g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/server/level/ServerLevel", "net/minecraft/server/level/ServerLevel"}, 0, new Object[]{}));
                mn.instructions.insert(vi, g);
                return writeClass(cn);
            }
        }
        throw new RuntimeException("WorldPos.getBlockEntity anchor not found");
    }

    // 16b. AdvWirelessTerminalItem.activateTerminal: null-guard server.getLevel(dim) -> jump to not_loaded
    private static byte[] patchAdvWireless(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "activateTerminal", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 8
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) return b;
        }
        LabelNode notLoaded = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                notLoaded = ji.label;
                break;
            }
        }
        if (notLoaded == null) throw new RuntimeException("AdvWirelessTerminalItem notLoaded label not found");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 8) {
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 8));
                g.add(new JumpInsnNode(Opcodes.IFNULL, notLoaded));
                mn.instructions.insert(vi, g);
                return writeClass(cn);
            }
        }
        throw new RuntimeException("AdvWirelessTerminalItem astore 8 not found");
    }

    // 17. FilingCabinetMenu.setRow: clamp row to [0, max(0, (containerParent.getContainerSize()+8)/9 - containerRows)]
    private static byte[] patchFilingCabinet(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "setRow", "(I)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("max")) return b;
        }
        mn.instructions.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "containerParent", "Lnet/minecraft/world/Container;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/Container", "getContainerSize", "()I", true));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "containerRows", "I"));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "container", "Lcom/tom/storagemod/util/LimitedContainer;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tom/storagemod/util/LimitedContainer", "setStartOffset", "(I)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return writeClass(cn);
    }

    // 18. InventoryConfiguratorScreen.mouseClicked: SDL3 button() == 1 -> button() == 3
    private static byte[] patchConfigScreen(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "mouseClicked", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("button")
                && n.getNext() instanceof InsnNode ic && ic.getOpcode() == Opcodes.ICONST_1
                && ic.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                mn.instructions.set(ic, new InsnNode(Opcodes.ICONST_3));
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 20. PipeLogicTileEntity.onRegisterCapability: Fluid.BLOCK -> Item.BLOCK on DummyItemHandler branch
    private static byte[] patchPipeLogic(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "onRegisterCapability", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/neoforged/neoforge/capabilities/Capabilities$Fluid") && fi.name.equals("BLOCK")) {
                // Check if this branch checks ItemPipeType.INSTANCE
                AbstractInsnNode c = n.getNext();
                for (int i = 0; i < 6 && c != null; i++, c = c.getNext()) {
                    if (c instanceof FieldInsnNode f2 && f2.owner.equals("de/maxhenkel/pipez/blocks/tileentity/types/ItemPipeType")) {
                        fi.owner = "net/neoforged/neoforge/capabilities/Capabilities$Item";
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 21. UpgradeTileEntity.setExtracting: guard this.level != null before Containers.dropContents
    private static byte[] patchUpgradeTE(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "setExtracting", "(L" + DIRECTION + ";Z)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("level") && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) return b;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("dropContents")) {
                // Find `aload 0; getfield level` before dropContents
                AbstractInsnNode p = mi.getPrevious();
                while (p != null && !(p instanceof FieldInsnNode fi && fi.name.equals("level"))) p = p.getPrevious();
                if (p != null) {
                    AbstractInsnNode aload0 = p.getPrevious();
                    LabelNode lSkip = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
                    g.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                    mn.instructions.insertBefore(aload0, g);
                    mn.instructions.insert(mi, lSkip);
                    mn.instructions.insert(lSkip, new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, DIRECTION, Opcodes.INTEGER, ITEM_STACK}, 0, new Object[]{}));
                    return writeClass(cn);
                }
            }
        }
        return b;
    }

    // 22. FilterScreen.onItemTextChanged: reset this.item (not this.nbt) and clear filter.setTag(null) on empty
    private static byte[] patchFilterScreen(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "onItemTextChanged", "(Ljava/lang/String;)V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("nbt")) {
                fi.name = "item";
                InsnList clearTag = new InsnList();
                clearTag.add(new VarInsnNode(Opcodes.ALOAD, 0));
                clearTag.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filter", "Lde/maxhenkel/pipez/Filter;"));
                clearTag.add(new InsnNode(Opcodes.ACONST_NULL));
                clearTag.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/pipez/Filter", "setTag", "(Lde/maxhenkel/pipez/corelib/tag/Tag;)V", false));
                mn.instructions.insertBefore(fi.getPrevious(), clearTag);
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 23. ExtractScreen.addQuickFilter: FluidFilter branch uses fluidStack (aload 3).getComponentsPatch()
    private static byte[] patchExtractScreen(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "addQuickFilter", "(L" + ITEM_STACK + ";)V");
        boolean changed = false;
        boolean inFluid = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.equals("de/maxhenkel/pipez/FluidFilter")) {
                inFluid = true;
            } else if (inFluid && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                && vi.getNext() instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("getComponentsPatch")) {
                vi.var = 3;
                mi.owner = FLUID_STACK;
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 24. EnergyPipeType.{receiveEqually,receiveOrdered}: popRecursion() in finally
    private static byte[] patchEnergyPipeType(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        for (String name : new String[]{"receiveEqually", "receiveOrdered"}) {
            MethodNode mn = reqMethod(cn, name, null);
            boolean hasFinally = false;
            for (TryCatchBlockNode t : mn.tryCatchBlocks) {
                if (t.type == null) { hasFinally = true; break; }
            }
            if (hasFinally) continue;
            // Find `if (tileEntity.pushRecursion()) return 0;` then wrap body up to `tileEntity.popRecursion()`
            AbstractInsnNode start = null;
            AbstractInsnNode end = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("pushRecursion")) {
                    AbstractInsnNode c = n.getNext();
                    while (c != null && c.getOpcode() != Opcodes.IRETURN) c = c.getNext();
                    if (c != null) start = c.getNext();
                } else if (n instanceof MethodInsnNode mi && mi.name.equals("popRecursion")) {
                    end = n.getPrevious(); // aload 1
                }
            }
            if (start != null && end != null) {
                LabelNode lStart = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                mn.instructions.insertBefore(start, lStart);
                mn.instructions.insertBefore(end, lEnd);
                AbstractInsnNode ret = mn.instructions.getLast();
                while (ret != null && ret.getOpcode() != Opcodes.IRETURN) ret = ret.getPrevious();
                InsnList fin = new InsnList();
                fin.add(lCatch);
                fin.add(new FrameNode(Opcodes.F_NEW, 6,
                    new Object[]{cn.name, "de/maxhenkel/pipez/blocks/tileentity/PipeLogicTileEntity",
                        DIRECTION, "java/util/List", Opcodes.INTEGER, TX_CTX},
                    1, new Object[]{"java/lang/Throwable"}));
                fin.add(new VarInsnNode(Opcodes.ASTORE, 15));
                fin.add(new VarInsnNode(Opcodes.ALOAD, 1));
                fin.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/pipez/blocks/tileentity/PipeLogicTileEntity", "popRecursion", "()V", false));
                fin.add(new VarInsnNode(Opcodes.ALOAD, 15));
                fin.add(new InsnNode(Opcodes.ATHROW));
                mn.instructions.insert(ret, fin);
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
                changed = true;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 25a. Scheduler.tick: update local size = free after compaction and size++ on inputQueue add
    private static byte[] patchScheduler(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "tick", "()V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("size")
                && n.getPrevious() instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ILOAD && v4.var == 4) {
                if (!(n.getNext() instanceof VarInsnNode vChk && vChk.getOpcode() == Opcodes.ILOAD && vChk.var == 4)) {
                    InsnList s = new InsnList();
                    s.add(new VarInsnNode(Opcodes.ILOAD, 4));
                    s.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    mn.instructions.insert(n, s);
                    changed = true;
                }
            } else if (n.getOpcode() == Opcodes.AASTORE && n.getPrevious() instanceof VarInsnNode v3 && v3.var == 3
                && v3.getPrevious() instanceof VarInsnNode v2 && v2.var == 2) {
                if (!(n.getNext() instanceof IincInsnNode ii && ii.var == 2)) {
                    mn.instructions.insert(n, new IincInsnNode(2, 1));
                    changed = true;
                    break;
                }
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 25b. Scheduler$WaitingTask.execute: == 0L -> <= 0L (IFNE -> IFGT)
    private static byte[] patchWaitingTask(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "execute", "()Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.LCMP && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                ji.setOpcode(Opcodes.IFGT);
                return writeClass(cn);
            }
        }
        return b;
    }

    // 26. ModularRouterBlockEntity.saveAdditional: FROM_ROUTER -> TO_ROUTER
    private static byte[] patchRouterBE(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "saveAdditional", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(MR_BE + "$EnergyDirection") && fi.name.equals("FROM_ROUTER")) {
                fi.name = "TO_ROUTER";
                return writeClass(cn);
            }
        }
        return b;
    }

    // 27. MFLocator.lambda$setFilterStack$2: bounds-check, write back moduleStack via setStackInSlot, recompileNeeded(MODULES)
    private static byte[] patchMFLocator(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "lambda$setFilterStack$2", null);
        boolean hasRecompile = false;
        boolean hasBadSet = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("recompileNeeded")) hasRecompile = true;
            if (n instanceof MethodInsnNode mi && mi.name.equals("set")
                && mi.desc.equals("(IL" + ITEM_RES + ";I)V")) hasBadSet = true;
        }
        if (hasRecompile && !hasBadSet) return b;
        mn.instructions.clear();
        mn.localVariables = null;
        String rsCls = "me/desht/modularrouters/util/MFLocator$RouterSlot";
        String mhCls = MR_BE + "$ModuleHandler";
        LabelNode lRet = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MR_BE, "getModules", "()L" + mhCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, rsCls, "slot", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mhCls, "size", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "getStack",
            "(L" + RES_HANDLER + ";I)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setFilterInModule", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mhCls, "setStackInSlot", "(IL" + ITEM_STACK + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MR_FLAG, "MODULES", "L" + MR_FLAG + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MR_BE, "recompileNeeded", "(L" + MR_FLAG + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MR_BE, "setChanged", "()V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, rsCls, ITEM_STACK, MR_BE, mhCls, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return writeClass(cn);
    }

    // 28. Extruder2ModuleMenu$TemplateHandler.toTemplate: track actual built count instead of stacks.size()
    private static byte[] patchExtruder2(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "toTemplate", "(I)Ljava/util/List;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 6) return b;
        }
        mn.instructions.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lOuter = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lNextSlot = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new TypeInsnNode(Opcodes.NEW, "com/google/common/collect/ImmutableList$Builder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/google/common/collect/ImmutableList$Builder", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // added count
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i
        il.add(lOuter);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, Opcodes.INTEGER, "com/google/common/collect/ImmutableList$Builder", Opcodes.INTEGER, Opcodes.TOP}, 0, new Object[]{}));
        // Rewrite cleanly with contiguous locals: 0=this, 1=limit, 2=b, 3=count, 4=i, 5=stack, 6=j
        mn.instructions.clear();
        LabelNode lO = new LabelNode();
        LabelNode lI = new LabelNode();
        LabelNode lN = new LabelNode();
        LabelNode lD = new LabelNode();
        il.add(new TypeInsnNode(Opcodes.NEW, "com/google/common/collect/ImmutableList$Builder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/google/common/collect/ImmutableList$Builder", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // count
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i
        il.add(lO);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, Opcodes.INTEGER, "com/google/common/collect/ImmutableList$Builder", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSlots", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getStackInSlot", "(I)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lD));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(lI);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, Opcodes.INTEGER, "com/google/common/collect/ImmutableList$Builder", Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lN));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lN));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/ImmutableList$Builder", "add", "(Ljava/lang/Object;)Lcom/google/common/collect/ImmutableList$Builder;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lI));
        il.add(lN);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, Opcodes.INTEGER, "com/google/common/collect/ImmutableList$Builder", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lO));
        il.add(lD);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, Opcodes.INTEGER, "com/google/common/collect/ImmutableList$Builder", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/ImmutableList$Builder", "build", "()Lcom/google/common/collect/ImmutableList;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return writeClass(cn);
    }

    // 29. CompiledFluidModule: pickup isLoaded + !pickupBlock.isEmpty(), pourOut only extract if placed, playFillSound BUCKET_FILL
    private static byte[] patchCompiledFluid(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;

        MethodNode pick = reqMethod(cn, "tryPickupFluid", null);
        boolean hasLoaded = false;
        for (AbstractInsnNode n = pick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")) { hasLoaded = true; break; }
        }
        if (!hasLoaded) {
            LabelNode lOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(lOk);
            g.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, MR_BE, RES_HANDLER, LEVEL, BLOCK_POS, Opcodes.INTEGER}, 0, new Object[]{}));
            pick.instructions.insert(g);
            changed = true;
        }
        for (AbstractInsnNode n = pick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("pickupBlock")
                && n.getNext() != null && n.getNext().getOpcode() == Opcodes.POP) {
                LabelNode lPicked = new LabelNode();
                InsnList chk = new InsnList();
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                chk.add(new JumpInsnNode(Opcodes.IFEQ, lPicked));
                chk.add(new InsnNode(Opcodes.ICONST_0));
                chk.add(new InsnNode(Opcodes.IRETURN));
                chk.add(lPicked);
                chk.add(new FrameNode(Opcodes.F_NEW, 11,
                    new Object[]{cn.name, MR_BE, RES_HANDLER, LEVEL, BLOCK_POS, Opcodes.INTEGER,
                        "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/BucketPickup",
                        "net/minecraft/world/level/material/FluidState", "net/minecraft/world/level/material/Fluid", FLUID_RES},
                    0, new Object[]{}));
                pick.instructions.insert(n.getNext(), chk);
                pick.instructions.remove(n.getNext());
                changed = true;
                break;
            }
        }

        MethodNode pour = reqMethod(cn, "tryPourOutFluid", null);
        boolean pourFixed = false;
        for (AbstractInsnNode n = pour.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("canPlaceLiquid")
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                AbstractInsnNode tgt = ji.label.getNext();
                while (tgt instanceof FrameNode || tgt instanceof LineNumberNode || tgt instanceof LabelNode) tgt = tgt.getNext();
                if (tgt != null && tgt.getOpcode() == Opcodes.ICONST_0 && tgt.getNext() != null && tgt.getNext().getOpcode() == Opcodes.IRETURN) {
                    pourFixed = true;
                }
                break;
            }
        }
        if (!pourFixed) {
            // Find the 3 `if` branches that fall through or jump to bci 435 (`Transaction.openRoot()`):
            // Wait: if `canPlaceLiquid` fails (bci 267 -> 435), return false instead of extracting!
            // If `placeLiquid` returns false (bci 371 -> 388 -> 435), return false instead of extracting!
            for (AbstractInsnNode n = pour.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("canPlaceLiquid")
                    && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    LabelNode lFalse = new LabelNode();
                    AbstractInsnNode target = ji.label;
                    // Also handle bci 236 (`instanceof LiquidBlockContainer` ifeq 435)
                    AbstractInsnNode c = n.getPrevious();
                    while (c != null) {
                        if (c instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFEQ && j2.label == target) {
                            j2.label = lFalse;
                            break;
                        }
                        c = c.getPrevious();
                    }
                    ji.label = lFalse;
                    InsnList ret0 = new InsnList();
                    ret0.add(lFalse);
                    ret0.add(new FrameNode(Opcodes.F_NEW, 12,
                        new Object[]{cn.name, MR_BE, RES_HANDLER, LEVEL, BLOCK_POS, Opcodes.INTEGER, FLUID_RES,
                            Opcodes.TOP, "net/minecraft/world/level/material/Fluid",
                            "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER, "net/minecraft/world/level/block/Block"},
                        0, new Object[]{}));
                    ret0.add(new InsnNode(Opcodes.ICONST_0));
                    ret0.add(new InsnNode(Opcodes.IRETURN));
                    // Insert right before `target` (after final return or at end of method)
                    pour.instructions.add(ret0);
                    changed = true;
                    break;
                }
            }
        }

        MethodNode pfs = reqMethod(cn, "playFillSound", null);
        boolean hasPickupSound = false;
        for (AbstractInsnNode n = pfs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getPickupSound")) { hasPickupSound = true; break; }
        }
        if (!hasPickupSound) {
            pfs.instructions.clear();
            pfs.localVariables = null;
            InsnList il = pfs.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/Fluid", "getPickupSound", "()Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/sounds/SoundEvent"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/sounds/SoundSource", "BLOCKS", "Lnet/minecraft/sounds/SoundSource;"));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "playSound",
                "(Lnet/minecraft/world/entity/Entity;L" + BLOCK_POS + ";Lnet/minecraft/sounds/SoundEvent;Lnet/minecraft/sounds/SoundSource;FF)V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, LEVEL, BLOCK_POS, "net/minecraft/world/level/material/Fluid", "net/minecraft/sounds/SoundEvent"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        return changed ? writeClass(cn) : b;
    }

    // 30. CompiledVacuumModule: guard toMove <= 0 before split; handleXpMode >= xpRatio
    private static byte[] patchCompiledVacuum(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode hi = reqMethod(cn, "handleItemMode", null);
        boolean guarded = false;
        for (AbstractInsnNode n = hi.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 17) { guarded = true; break; }
        }
        if (!guarded) {
            for (AbstractInsnNode n = hi.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("split")) {
                    // Replace `aload 10; <rate>; iload 12; Math.min; split` -> store to 17, ifle continue
                    AbstractInsnNode loopHead = null;
                    for (AbstractInsnNode c = hi.instructions.getFirst(); c != null; c = c.getNext()) {
                        if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO
                            && c.getPrevious() != null && c.getPrevious().getOpcode() == Opcodes.POP) {
                            loopHead = ji.label;
                        }
                    }
                    // Find `iload 12; invokestatic Math.min`
                    AbstractInsnNode minNode = n.getPrevious();
                    // Simpler: guard right before `aload 10` using `iload 12; ifle loopNext`
                    AbstractInsnNode a10 = minNode;
                    while (a10 != null && !(a10 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 10)) {
                        a10 = a10.getPrevious();
                    }
                    // Find iterator loop label (GOTO back-edge target right before end)
                    LabelNode iterHead = null;
                    for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
                        if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO && c.getNext() instanceof FrameNode) {
                            iterHead = ji.label;
                        }
                    }
                    if (a10 != null && iterHead != null) {
                        LabelNode lGo = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ILOAD, 12));
                        g.add(new JumpInsnNode(Opcodes.IFGT, lGo));
                        g.add(new JumpInsnNode(Opcodes.GOTO, iterHead));
                        g.add(lGo);
                        g.add(new FrameNode(Opcodes.F_NEW, 13,
                            new Object[]{cn.name, MR_BE, "me/desht/modularrouters/logic/ModuleTarget", ITEM_STACK,
                                BLOCK_POS, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER,
                                "java/util/Iterator", "net/minecraft/world/entity/item/ItemEntity", ITEM_STACK,
                                Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                        hi.instructions.insertBefore(a10, g);
                        changed = true;
                        break;
                    }
                }
            }
        }
        MethodNode hx = reqMethod(cn, "handleXpMode", null);
        for (AbstractInsnNode n = hx.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLE
                && n.getPrevious() instanceof MethodInsnNode mi && mi.name.equals("getXpRatio")) {
                ji.setOpcode(Opcodes.IF_ICMPLT);
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 31. InventoryUtils.transferItems: commit only when inserted == extracted
    private static byte[] patchInventoryUtils(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "transferItems", "(L" + RES_HANDLER + ";L" + RES_HANDLER + ";II)I");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 8
                && n.getNext() instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 8
                && v2.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE) {
                mn.instructions.insert(v2, new VarInsnNode(Opcodes.ILOAD, 7));
                ji.setOpcode(Opcodes.IF_ICMPNE);
                return writeClass(cn);
            }
        }
        return b;
    }

    // 32. RegexFilterScreen: mutable ArrayList copy in <init> + RegexFilter.setRegexList in lambda$sendRegexToServer$0
    private static byte[] patchRegexFilter(byte[] b) {
        ClassNode cn = readClass(b);
        boolean changed = false;
        MethodNode init = reqMethod(cn, "<init>", null);
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getRegexList")
                && !(n.getNext() instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList"))) {
                InsnList wrap = new InsnList();
                wrap.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                wrap.add(new InsnNode(Opcodes.DUP_X1));
                wrap.add(new InsnNode(Opcodes.SWAP));
                wrap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
                init.instructions.insert(n, wrap);
                changed = true;
                break;
            }
        }
        MethodNode lam = reqMethod(cn, "lambda$sendRegexToServer$0", null);
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("me/desht/modularrouters/item/smartfilter/ModFilter")
                && mi.name.equals("setModList")) {
                mi.owner = "me/desht/modularrouters/item/smartfilter/RegexFilter";
                mi.name = "setRegexList";
                changed = true;
                break;
            }
        }
        return changed ? writeClass(cn) : b;
    }

    // 33. AbstractModuleScreen.init: matchComponents -> matchItemTags for matchItemTagButton
    private static byte[] patchAbstractModuleScreen(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "init", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "match_item_tag".equals(ldc.cst)
                && n.getPrevious() instanceof MethodInsnNode mi && mi.name.equals("matchComponents")) {
                mi.name = "matchItemTags";
                return writeClass(cn);
            }
        }
        return b;
    }

    // 34. RouterMenu.quickMoveStack: bipush 35 -> bipush 36
    private static byte[] patchRouterMenu(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "quickMoveStack", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 35
                && n.getPrevious() != null && n.getPrevious().getOpcode() == Opcodes.ICONST_0) {
                ii.operand = 36;
                return writeClass(cn);
            }
        }
        return b;
    }

    // 35. ModularRouterScreen.containerTick: bipush 45 -> bipush 46
    private static byte[] patchRouterScreen(byte[] b) {
        ClassNode cn = readClass(b);
        MethodNode mn = reqMethod(cn, "containerTick", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 45
                && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                ii.operand = 46;
                return writeClass(cn);
            }
        }
        return b;
    }

    public static void main(String[] args) throws Exception {
        Path inDir = Paths.get(args[0]);
        Path outDir = Paths.get(args[1]);
        Files.createDirectories(outDir);

        Map<String, java.util.function.Function<byte[], byte[]>> handlers = new LinkedHashMap<>();
        handlers.put("com/jaquadro/minecraft/storagedrawers/util/CompactingHelper.class", PatchSaV25::patchCompactingHelper);
        handlers.put("com/jaquadro/minecraft/storagedrawers/storage/StorageUtil.class", PatchSaV25::patchStorageUtil);
        handlers.put("com/jaquadro/minecraft/storagedrawers/core/recipe/AddUpgradeRecipe.class", PatchSaV25::patchAddUpgradeRecipe);
        handlers.put("com/jaquadro/minecraft/storagedrawers/core/recipe/UpgradeDetachedDrawerRecipe.class", PatchSaV25::patchUpgradeDetached);
        handlers.put("com/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityFramingTable$BlockInventory.class", PatchSaV25::patchFramingInv);
        handlers.put("com/jaquadro/minecraft/storagedrawers/network/PlayerBoolConfigMessage.class", PatchSaV25::patchPlayerBoolMsg);
        handlers.put("com/texelsaurus/minecraft/chameleon/render/ReplacementBlockPart.class", PatchSaV25::patchReplacementBlockPart);
        handlers.put("com/jaquadro/minecraft/storagedrawers/block/tile/tiledata/ControllerData.class", PatchSaV25::patchControllerData);
        handlers.put("com/jaquadro/minecraft/storagedrawers/item/ItemUpgradeRemote.class", PatchSaV25::patchUpgradeRemote);
        handlers.put("com/jaquadro/minecraft/storagedrawers/capabilities/DrawerItemRepository.class", PatchSaV25::patchDrawerRepo);
        handlers.put("com/tom/storagemod/block/entity/OpenCrateBlockEntity$Handler.class", PatchSaV25::patchOpenCrate);
        handlers.put("com/tom/storagemod/inventory/PlatformFilteredInventoryAccess.class", PatchSaV25::patchClampMinusOne);
        handlers.put("com/tom/storagemod/inventory/PlatformFilteredInventoryAccess$1.class", PatchSaV25::patchClampMinusOne);
        handlers.put("com/tom/storagemod/inventory/filter/PolyFilter.class", PatchSaV25::patchPolyFilter);
        handlers.put("com/tom/storagemod/inventory/IInventoryAccess.class", PatchSaV25::patchInvAccess);
        handlers.put("com/tom/storagemod/block/BasicInventoryHopperBlock.class", PatchSaV25::patchHopperBlock);
        handlers.put("com/tom/storagemod/item/InventoryConfiguratorItem.class", PatchSaV25::patchConfiguratorItem);
        handlers.put("com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class", PatchSaV25::patchCableConnectorBE);
        handlers.put("com/tom/storagemod/components/WorldPos.class", PatchSaV25::patchWorldPos);
        handlers.put("com/tom/storagemod/item/AdvWirelessTerminalItem.class", PatchSaV25::patchAdvWireless);
        handlers.put("com/tom/storagemod/menu/FilingCabinetMenu.class", PatchSaV25::patchFilingCabinet);
        handlers.put("com/tom/storagemod/screen/InventoryConfiguratorScreen.class", PatchSaV25::patchConfigScreen);
        handlers.put("de/maxhenkel/pipez/blocks/tileentity/PipeLogicTileEntity.class", PatchSaV25::patchPipeLogic);
        handlers.put("de/maxhenkel/pipez/blocks/tileentity/UpgradeTileEntity.class", PatchSaV25::patchUpgradeTE);
        handlers.put("de/maxhenkel/pipez/gui/FilterScreen.class", PatchSaV25::patchFilterScreen);
        handlers.put("de/maxhenkel/pipez/gui/ExtractScreen.class", PatchSaV25::patchExtractScreen);
        handlers.put("de/maxhenkel/pipez/blocks/tileentity/types/EnergyPipeType.class", PatchSaV25::patchEnergyPipeType);
        handlers.put("me/desht/modularrouters/util/Scheduler.class", PatchSaV25::patchScheduler);
        handlers.put("me/desht/modularrouters/util/Scheduler$WaitingTask.class", PatchSaV25::patchWaitingTask);
        handlers.put("me/desht/modularrouters/block/tile/ModularRouterBlockEntity.class", PatchSaV25::patchRouterBE);
        handlers.put("me/desht/modularrouters/util/MFLocator.class", PatchSaV25::patchMFLocator);
        handlers.put("me/desht/modularrouters/container/Extruder2ModuleMenu$TemplateHandler.class", PatchSaV25::patchExtruder2);
        handlers.put("me/desht/modularrouters/logic/compiled/CompiledFluidModule.class", PatchSaV25::patchCompiledFluid);
        handlers.put("me/desht/modularrouters/logic/compiled/CompiledVacuumModule.class", PatchSaV25::patchCompiledVacuum);
        handlers.put("me/desht/modularrouters/util/InventoryUtils.class", PatchSaV25::patchInventoryUtils);
        handlers.put("me/desht/modularrouters/client/gui/filter/RegexFilterScreen.class", PatchSaV25::patchRegexFilter);
        handlers.put("me/desht/modularrouters/client/gui/module/AbstractModuleScreen.class", PatchSaV25::patchAbstractModuleScreen);
        handlers.put("me/desht/modularrouters/container/RouterMenu.class", PatchSaV25::patchRouterMenu);
        handlers.put("me/desht/modularrouters/client/gui/ModularRouterScreen.class", PatchSaV25::patchRouterScreen);

        int changed = 0;
        Map<String, byte[]> helpers = new LinkedHashMap<>();
        helpers.put(HELPER + ".class", buildHelper());
        helpers.put(TASK + ".class", buildBoolConfigTask());
        for (Map.Entry<String, byte[]> he : helpers.entrySet()) {
            Path inH = inDir.resolve(he.getKey());
            if (!Files.exists(inH) || !Arrays.equals(Files.readAllBytes(inH), he.getValue())) {
                Path outH = outDir.resolve(he.getKey());
                Files.createDirectories(outH.getParent());
                Files.write(outH, he.getValue());
                changed++;
            }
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
    if CABLE_MODEL_ENTRY in zf.namelist():
        data = json.loads(zf.read(CABLE_MODEL_ENTRY).decode("utf-8"))
        tex = data.get("textures", {})
        mapping = {
            "blocks/inventory_block": "toms_storage:block/inventory_block",
            "blocks/inv_cable_connector": "toms_storage:block/inv_cable_connector",
            "blocks/inventory_cable": "toms_storage:block/inventory_cable",
            "blocks/white_wool": "minecraft:block/white_wool",
        }
        dirty = False
        for k, v in list(tex.items()):
            if v in mapping:
                tex[k] = mapping[v]
                dirty = True
        if dirty:
            updates[CABLE_MODEL_ENTRY] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return updates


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


def _run_java_patcher(jar_path: Path) -> tuple[dict[str, bytes], int]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="sa_v25_") as tmp_str:
        tmp = Path(tmp_str)
        src_dir = tmp / "src"
        cls_dir = tmp / "cls"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        for d in (src_dir, cls_dir, in_dir, out_dir):
            d.mkdir(parents=True, exist_ok=True)
        java_file = src_dir / "PatchSaV25.java"
        java_file.write_text(PATCHER_JAVA, encoding="utf-8")
        subprocess.run([str(javac), "-cp", asm_cp, "-d", str(cls_dir), str(java_file)], check=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in (*TARGET_CLASSES, HELPER_ENTRY, TASK_ENTRY):
                if entry in names:
                    dst = in_dir / entry
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(entry))
            res_updates = _patch_resources(zf)
        res = subprocess.run(
            [str(java), "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "PatchSaV25", str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"PatchSaV25 failed rc={res.returncode}:\n{res.stdout}\n{res.stderr}")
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
    with tempfile.TemporaryDirectory(prefix="sa_v25_test_") as tmp_str:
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
