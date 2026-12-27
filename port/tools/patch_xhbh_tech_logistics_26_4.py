#!/usr/bin/env python3
"""Neon XHigh Deep Bug Hunt (MC 26.4 / NeoForge 26.4.0.32-beta): Core Tech, Logistics,
Energy & Storage Suites patcher.

Deterministic, idempotent --check / --apply OW2 ASM 9.x patcher covering 14 JARs (57 classes):

  1. AE2-Suite-26.4.jar (10 classes)
     - appeng/parts/PartAdjacentApi:
       Guard 6-arg BlockCapabilityCache.getCapability() against NeoForge 26.4 invalid-cache
       IllegalStateException (resets cache to null on ISE so it rebuilds cleanly).
     - appeng/api/inventories/PlatformInventoryWrapper:
       Guard setItemDirect() and insertItem() against ItemStack.EMPTY (prevents
       TransferPreconditions.checkNonEmpty IllegalArgumentException, e.g. clearing a slot
       via setItemDirect(slot, ItemStack.EMPTY)), guard extractItem() against amount <= 0,
       and replace Transaction.open(null) with Transaction.open(Transaction.getCurrentOpenedTransaction()).
     - appeng/me/storage/ExternalStorageFacade$ResourceHandlerFacade,
       me/ramidzkh/mekae2/ae2/stack/ChemicalHandlerFacade,
       me/ramidzkh/mekae2/qio/QioStorageAdapter,
       es/degrassi/appex/me/strategy/AExpExternalStorageFacade$ExperienceHandlerFacade,
       com/moakiee/ae2lt/integration/mekanism/MekanismOutputChemicalStorage,
       com/moakiee/ae2lt/recipe/compat/LegacyItemHandlerView:
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction())
       to eliminate nested-Transaction IllegalStateException crashes on cross-mod transfers.
     - net/pedroksl/advanced_ae/common/items/armors/IUpgradeableItem:
       Guard isUpgradePowered(ItemStack, UpgradeType) against null/empty ItemStack before
       ItemAccess.forStack(stack) (throws IllegalArgumentException on empty stack in NF 26.4).
     - net/pedroksl/advanced_ae/common/items/upgrades/UpgradeCards:
       Guard rechargeItem(...) against null/empty ItemStack before ItemAccess.forStack(stack)
       and replace Transaction.openRoot().

  2. Mekanism-Suite-26.4.jar (7 classes)
     - mekanism/common/lib/transmitter/acceptor/AcceptorCache$CacheBasedInfo,
       mekanism/common/content/network/transmitter/LogisticalTransporterBase,
       mekanism/common/capabilities/proxy/BelowContainerCache:
       Guard 6-arg BlockCapabilityCache.getCapability() against invalid-cache IllegalStateException.
     - mekanism/common/content/network/transmitter/LogisticalTransporterBase (tryPull),
       mekanism/common/content/network/transmitter/UniversalCable (pullFromAcceptors),
       com/jerry/mekextras/common/content/network/transmitter/ExtraUniversalCable (pullFromAcceptors),
       com/jerry/mekextras/common/content/network/transmitter/ExtraMechanicalPipe (pullFromAcceptors),
       com/github/x3r/mekanism_turrets/common/capability/MTEnergyStorage (extractEnergy/receiveEnergy):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

  3. RefinedStorage-Suite-26.4.jar (4 classes)
     - com/refinedmods/refinedstorage/neoforge/support/containermenu/ContainerTransferDestination:
       Guard transfer(ItemStack) against null/empty ItemStack before ItemResource.of(stack) -> insert
       and replace Transaction.openRoot().
     - com/refinedmods/refinedstorage/neoforge/PlatformImpl (drainContainer/fillContainer/insertIntoContainer),
       com/refinedmods/refinedstorage/neoforge/autocrafting/ResourceHandlerPatternProviderExternalPatternSink (insertAll),
       com/refinedmods/refinedstorage/neoforge/support/energy/ItemAccessEnergyItemContext (setStack):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

  4. ImmersiveEngineering-Suite-26.4.jar (5 classes)
     - blusunrize/immersiveengineering/api/wires/ConnectorBlockEntityHelper:
       Null-guard remove(Level, IImmersiveConnectable) (fixes setRemoved() null-level NPE in
       ImmersiveConnectableBlockEntity and all 5 MoreWires AE/CC/RS connectors) and null-guard
       onChunkUnload(GlobalWireNetwork, IImmersiveConnectable).
     - com/tom/morewires/compat/cc/CCConnectorBlockEntity:
       Null-guard getLevel() in connectionsChanged() and guard 6-arg BlockCapabilityCache.getCapability()
       against IllegalStateException.
     - blusunrize/immersiveengineering/api/crafting/TagOutput:
       Guard get() against unbound HolderSet$Named (returns ItemStack.EMPTY without caching EMPTY
       until tags bind).
     - blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator$1:
       Null-guard MinecraftServer in fillInRecipes(MinecraftServer) (called from ServerTickEvent).
     - blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator$RecipeIterator:
       Wrap getRecipeResult(Recipe, RegistryAccess) in try/catch(RuntimeException) -> ItemStack.EMPTY
       so modded recipes that reject CraftingInput.EMPTY / SingleRecipeInput(EMPTY) cannot crash
       Arc Recycling generation.

  5. EnderIO-Suite-26.4.jar (2 classes)
     - com/enderio/enderio/content/conduits/type/fluid/FluidConduitTicker (doFluidTransfer),
       com/enderio/enderio/content/storage/fluid_tank/InternalTankTasks (drainIntoItem/fillUsingItem):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

  6. Powah-26.4.0-alpha.jar (5 classes)
     - owmii/powah/lib/block/PowahBaseEnergyBlock,
       owmii/powah/lib/item/EnergyItem:
       Guard appendHoverText(...) against null/empty ItemStack before ItemAccess.forStack(stack).
     - owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity (chargeItems/extractFromSides),
       owmii/powah/lib/logistics/inventory/Inventory (addNext),
       owmii/powah/lib/logistics/inventory/slot/SlotBase (mayPickup/remove):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

  7. oritech-2.0.0-exp18.jar (4 classes)
     - rearth/oritech/block/base/entity/FluidMultiblockGeneratorBlockEntity:
       Guard removeRecipeInputs(Transaction) against empty currentRecipe.fluidInput()
       (NoSuchElementException) and empty fluidStorage.getResource(0) (TransferPreconditions crash).
     - rearth/oritech/block/entity/processing/RefineryBlockEntity:
       Guard canInsertFluid(ResourceHandler, FluidStack) against null/empty FluidStack and
       replace Transaction.openRoot().
     - rearth/oritech/block/entity/processing/TaintedRefineryBlockEntity:
       Guard createFluidOutputs(Transaction) against empty output FluidStack before insert.
     - rearth/oritech/block/entity/interaction/TreeCutterBlockEntity:
       Guard lambda$breakTreeBlock$2(ItemStack) against null/empty ItemStack and replace
       Transaction.openRoot().

  8. pneumaticcraft-repressurized-8.2.25+mc26.4.jar (2 classes)
     - me/desht/pneumaticcraft/common/inventory/ProgrammerMenu:
       Fix off-by-one quickMoveStack range moveItemStackTo(stack, 1, 36, false) -> (stack, 1, 37, false)
       so hotbar slot 9 (index 36) is reachable on shift-click.
     - me/desht/pneumaticcraft/common/util/FluidUtils:
       Replace all 5 Transaction.openRoot() sites with Transaction.open(Transaction.getCurrentOpenedTransaction()).

  9. Storage-Addons-Suite-26.4.jar (4 classes)
     - de/maxhenkel/pipez/utils/WrappedGasStack:
       Fix Mekanism 26.4 Chemical ABI (dummyStack uses Holder<Chemical>+int ctor, getDisplayName
       uses Chemical.getTranslatedName, getTooltip uses ResourceKey.identifier instead of removed
       MekanismAPI.CHEMICAL_REGISTRY and ChemicalStack.getTextComponent).
     - de/maxhenkel/pipez/GasFilter:
       Remove dead MekanismAPI.CHEMICAL_REGISTRY.containsKey(...) dereference in lambda$static$1
       and lambda$static$3 (NoSuchFieldError).
     - com/tom/storagemod/inventory/InventorySlot:
       Guard insert(ItemStack) against null/empty stack, guard extract(int) and transferTo(int, InventorySlot)
       against amount <= 0 or empty slot ItemResource, and replace Transaction.open(null) with
       Transaction.open(Transaction.getCurrentOpenedTransaction()).
     - com/jaquadro/minecraft/storagedrawers/util/ItemStackTagMatcher:
       Guard HolderSet$Named.stream() with isBound() in refreshTagMatches().

 10. StorageNetwork-Suite-26.4.jar (3 classes)
     - com/lothrazar/storagenetwork/block/cable/export/ContainerCableExportFilter,
       com/lothrazar/storagenetwork/block/cable/inputfilter/ContainerCableImportFilter,
       com/lothrazar/storagenetwork/block/collection/ContainerCollectionFilter:
       Fix quickMoveStack broken slot range [0, 35) -> [4, slots.size()) (previously targeted
       upgrade slots 0..3 itself and skipped player hotbar slots 35..39), add index bounds check,
       ItemStack.copy(), slot.set(EMPTY)/setChanged(), count-change loop guard, and slot.onTake().

 11. Sophisticated-Suite-26.4.jar (3 classes)
     - net/p3pp3rf1y/sophisticatedcore/compat/create/MountedStorageBase:
       Guard insertItem() against null/empty ItemStack and replace Transaction.openRoot() in
       insertItem/extractItem.
     - net/p3pp3rf1y/sophisticatedcore/inventory/InventoryHandler (insertItem),
       net/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper (moveItems):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

 12. Titanium-Suite-26.4.jar (4 classes)
     - com/buuz135/functionalstorage/util/StorageTransferUtil (insert/extract),
       com/hrznstudio/titanium/component/inventory/InventoryComponent (insertItem/extractItem),
       com/buuz135/industrial/utils/FluidUtils (insert/extract/insertForced/extractForced/moveFromTank),
       com/buuz135/industrial/worlddata/BackpackDataManager$BackpackItemHandler (insertItem/extractItem):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

 13. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar (1 class)
     - sonar/fluxnetworks/common/device/TileFluxDevice:
       Null-guard this.level in onChunkUnloaded() (matching setRemoved()).

 14. ExtremeReactors-Suite-26.4.jar (3 classes)
     - it/zerono/mods/zerocore/lib/data/capability/BlockCapabilitySource:
       Guard 6-arg BlockCapabilityCache.getCapability() against invalid-cache IllegalStateException.
     - it/zerono/mods/zerocore/base/multiblock/part/io/fluid/FluidPortHandlerForge (inputFluid/outputFluid),
       it/zerono/mods/zerocore/base/multiblock/part/io/power/PowerPortHandlerForgeEnergy (outputEnergy):
       Replace Transaction.openRoot() with Transaction.open(Transaction.getCurrentOpenedTransaction()).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS only (never COMPUTE_FRAMES), explicit
F_FULL FrameNodes, CheckClassAdapter + BasicVerifier verification, ZIP_STORED preservation on all
stored entries (including nested META-INF/jarjar/*.jar), atomic replace, and testzip().

Usage:
  python port/tools/patch_xhbh_tech_logistics_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_xhbh_tech_logistics_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]

Exit codes:
  0  patched / already patched
  1  unpatched (--check)
  2  error
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    verify_zip_integrity,
)

AE2_JAR = "AE2-Suite-26.4.jar"
MEK_JAR = "Mekanism-Suite-26.4.jar"
RS_JAR = "RefinedStorage-Suite-26.4.jar"
IE_JAR = "ImmersiveEngineering-Suite-26.4.jar"
EIO_JAR = "EnderIO-Suite-26.4.jar"
POWAH_JAR = "Powah-26.4.0-alpha.jar"
ORITECH_JAR = "oritech-2.0.0-exp18.jar"
PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
STORAGE_ADDONS_JAR = "Storage-Addons-Suite-26.4.jar"
STORAGE_NET_JAR = "StorageNetwork-Suite-26.4.jar"
SOPH_JAR = "Sophisticated-Suite-26.4.jar"
TITANIUM_JAR = "Titanium-Suite-26.4.jar"
FLUX_JAR = "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"
ER_JAR = "ExtremeReactors-Suite-26.4.jar"

TARGET_JARS = (
    AE2_JAR,
    MEK_JAR,
    RS_JAR,
    IE_JAR,
    EIO_JAR,
    POWAH_JAR,
    ORITECH_JAR,
    PNC_JAR,
    STORAGE_ADDONS_JAR,
    STORAGE_NET_JAR,
    SOPH_JAR,
    TITANIUM_JAR,
    FLUX_JAR,
    ER_JAR,
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchXhbhTechLogistics implements Opcodes {
    private static final String MARKER = "oalgo$xhbhTechLogV1";
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String ISE = "java/lang/IllegalStateException";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String ITEM_RES = "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String FLUID_RES = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String RES_IFACE = "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String STREAM = "java/util/stream/Stream";

    private static final Map<String, List<String>> JAR_TARGETS = new LinkedHashMap<>();

    static {
        JAR_TARGETS.put("AE2-Suite-26.4.jar", List.of(
            "appeng/parts/PartAdjacentApi.class",
            "appeng/api/inventories/PlatformInventoryWrapper.class",
            "appeng/me/storage/ExternalStorageFacade$ResourceHandlerFacade.class",
            "me/ramidzkh/mekae2/ae2/stack/ChemicalHandlerFacade.class",
            "me/ramidzkh/mekae2/qio/QioStorageAdapter.class",
            "es/degrassi/appex/me/strategy/AExpExternalStorageFacade$ExperienceHandlerFacade.class",
            "com/moakiee/ae2lt/integration/mekanism/MekanismOutputChemicalStorage.class",
            "com/moakiee/ae2lt/recipe/compat/LegacyItemHandlerView.class",
            "net/pedroksl/advanced_ae/common/items/armors/IUpgradeableItem.class",
            "net/pedroksl/advanced_ae/common/items/upgrades/UpgradeCards.class"
        ));
        JAR_TARGETS.put("Mekanism-Suite-26.4.jar", List.of(
            "mekanism/common/lib/transmitter/acceptor/AcceptorCache$CacheBasedInfo.class",
            "mekanism/common/content/network/transmitter/LogisticalTransporterBase.class",
            "mekanism/common/capabilities/proxy/BelowContainerCache.class",
            "mekanism/common/content/network/transmitter/UniversalCable.class",
            "com/jerry/mekextras/common/content/network/transmitter/ExtraUniversalCable.class",
            "com/jerry/mekextras/common/content/network/transmitter/ExtraMechanicalPipe.class",
            "com/github/x3r/mekanism_turrets/common/capability/MTEnergyStorage.class"
        ));
        JAR_TARGETS.put("RefinedStorage-Suite-26.4.jar", List.of(
            "com/refinedmods/refinedstorage/neoforge/support/containermenu/ContainerTransferDestination.class",
            "com/refinedmods/refinedstorage/neoforge/PlatformImpl.class",
            "com/refinedmods/refinedstorage/neoforge/autocrafting/ResourceHandlerPatternProviderExternalPatternSink.class",
            "com/refinedmods/refinedstorage/neoforge/support/energy/ItemAccessEnergyItemContext.class"
        ));
        JAR_TARGETS.put("ImmersiveEngineering-Suite-26.4.jar", List.of(
            "blusunrize/immersiveengineering/api/wires/ConnectorBlockEntityHelper.class",
            "com/tom/morewires/compat/cc/CCConnectorBlockEntity.class",
            "blusunrize/immersiveengineering/api/crafting/TagOutput.class",
            "blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator$1.class",
            "blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator$RecipeIterator.class"
        ));
        JAR_TARGETS.put("EnderIO-Suite-26.4.jar", List.of(
            "com/enderio/enderio/content/conduits/type/fluid/FluidConduitTicker.class",
            "com/enderio/enderio/content/storage/fluid_tank/InternalTankTasks.class"
        ));
        JAR_TARGETS.put("Powah-26.4.0-alpha.jar", List.of(
            "owmii/powah/lib/block/PowahBaseEnergyBlock.class",
            "owmii/powah/lib/item/EnergyItem.class",
            "owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity.class",
            "owmii/powah/lib/logistics/inventory/Inventory.class",
            "owmii/powah/lib/logistics/inventory/slot/SlotBase.class"
        ));
        JAR_TARGETS.put("oritech-2.0.0-exp18.jar", List.of(
            "rearth/oritech/block/base/entity/FluidMultiblockGeneratorBlockEntity.class",
            "rearth/oritech/block/entity/processing/RefineryBlockEntity.class",
            "rearth/oritech/block/entity/processing/TaintedRefineryBlockEntity.class",
            "rearth/oritech/block/entity/interaction/TreeCutterBlockEntity.class"
        ));
        JAR_TARGETS.put("pneumaticcraft-repressurized-8.2.25+mc26.4.jar", List.of(
            "me/desht/pneumaticcraft/common/inventory/ProgrammerMenu.class",
            "me/desht/pneumaticcraft/common/util/FluidUtils.class"
        ));
        JAR_TARGETS.put("Storage-Addons-Suite-26.4.jar", List.of(
            "de/maxhenkel/pipez/utils/WrappedGasStack.class",
            "de/maxhenkel/pipez/GasFilter.class",
            "com/tom/storagemod/inventory/InventorySlot.class",
            "com/jaquadro/minecraft/storagedrawers/util/ItemStackTagMatcher.class"
        ));
        JAR_TARGETS.put("StorageNetwork-Suite-26.4.jar", List.of(
            "com/lothrazar/storagenetwork/block/cable/export/ContainerCableExportFilter.class",
            "com/lothrazar/storagenetwork/block/cable/inputfilter/ContainerCableImportFilter.class",
            "com/lothrazar/storagenetwork/block/collection/ContainerCollectionFilter.class"
        ));
        JAR_TARGETS.put("Sophisticated-Suite-26.4.jar", List.of(
            "net/p3pp3rf1y/sophisticatedcore/compat/create/MountedStorageBase.class",
            "net/p3pp3rf1y/sophisticatedcore/inventory/InventoryHandler.class",
            "net/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper.class"
        ));
        JAR_TARGETS.put("Titanium-Suite-26.4.jar", List.of(
            "com/buuz135/functionalstorage/util/StorageTransferUtil.class",
            "com/hrznstudio/titanium/component/inventory/InventoryComponent.class",
            "com/buuz135/industrial/utils/FluidUtils.class",
            "com/buuz135/industrial/worlddata/BackpackDataManager$BackpackItemHandler.class"
        ));
        JAR_TARGETS.put("FluxNetworks-26.4-8.1.0-SNAPSHOT.jar", List.of(
            "sonar/fluxnetworks/common/device/TileFluxDevice.class"
        ));
        JAR_TARGETS.put("ExtremeReactors-Suite-26.4.jar", List.of(
            "it/zerono/mods/zerocore/lib/data/capability/BlockCapabilitySource.class",
            "it/zerono/mods/zerocore/base/multiblock/part/io/fluid/FluidPortHandlerForge.class",
            "it/zerono/mods/zerocore/base/multiblock/part/io/power/PowerPortHandlerForgeEnergy.class"
        ));
    }

    // ==================== CORE ASM HELPERS ====================

    private static boolean hasMarker(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (MARKER.equals(m.name) && "()V".equals(m.desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, MARKER, "()V", null, null);
        m.instructions.add(new InsnNode(RETURN));
        m.maxStack = 0;
        m.maxLocals = 0;
        cn.methods.add(m);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static Object typeToFrameObj(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> INTEGER;
            case Type.FLOAT -> FLOAT;
            case Type.LONG -> LONG;
            case Type.DOUBLE -> DOUBLE;
            case Type.ARRAY, Type.OBJECT -> t.getInternalName();
            default -> throw new IllegalArgumentException("Unsupported frame type: " + t);
        };
    }

    private static Object[] initialLocals(ClassNode cn, MethodNode mn) {
        List<Object> locals = new ArrayList<>();
        if ((mn.access & ACC_STATIC) == 0) {
            locals.add(cn.name);
        }
        for (Type arg : Type.getArgumentTypes(mn.desc)) {
            locals.add(typeToFrameObj(arg));
        }
        return locals.toArray();
    }

    private static int loadAllArgs(InsnList insns, boolean isStatic, Type[] args) {
        int slot = 0;
        if (!isStatic) {
            insns.add(new VarInsnNode(ALOAD, 0));
            slot = 1;
        }
        for (Type arg : args) {
            insns.add(new VarInsnNode(arg.getOpcode(ILOAD), slot));
            slot += arg.getSize();
        }
        return slot;
    }

    private static int argSlot(boolean isStatic, Type[] args, int argIndex) {
        int slot = isStatic ? 0 : 1;
        for (int i = 0; i < argIndex; i++) slot += args[i].getSize();
        return slot;
    }

    private static int rewriteOpenRootInMethod(MethodNode mn) {
        if (mn.instructions == null) return 0;
        int count = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKESTATIC && insn instanceof MethodInsnNode mi) {
                if (TX.equals(mi.owner) && "openRoot".equals(mi.name) && ("()L" + TX + ";").equals(mi.desc)) {
                    mn.instructions.insertBefore(mi, new MethodInsnNode(
                        INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                    mi.name = "open";
                    mi.desc = "(L" + TX_CTX + ";)L" + TX + ";";
                    count++;
                }
            }
        }
        return count;
    }

    private static int rewriteOpenNullInMethod(MethodNode mn) {
        if (mn.instructions == null) return 0;
        int count = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKESTATIC && insn instanceof MethodInsnNode mi) {
                if (TX.equals(mi.owner) && "open".equals(mi.name) && ("(L" + TX_CTX + ";)L" + TX + ";").equals(mi.desc)) {
                    AbstractInsnNode prev = mi.getPrevious();
                    while (prev != null && (prev instanceof LabelNode || prev instanceof LineNumberNode || prev instanceof FrameNode)) {
                        prev = prev.getPrevious();
                    }
                    if (prev != null && prev.getOpcode() == ACONST_NULL) {
                        mn.instructions.set(prev, new MethodInsnNode(
                            INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                        count++;
                    }
                }
            }
        }
        return count;
    }

    private static int rewriteOpenRootMethods(ClassNode cn, Set<String> methodNames) {
        int total = 0;
        for (MethodNode mn : cn.methods) {
            if (methodNames.contains(mn.name)) {
                total += rewriteOpenRootInMethod(mn);
            }
        }
        if (total < 1) {
            throw new IllegalStateException("Expected >=1 Transaction.openRoot() in " + cn.name + " methods " + methodNames);
        }
        return total;
    }

    // Injects: private static synthetic Object oalgo$safeCapGet(BlockCapabilityCache cache)
    private static void injectSafeCapGetHelper(ClassNode cn) {
        String hname = "oalgo$safeCapGet";
        String hdesc = "(L" + BCC + ";)Ljava/lang/Object;";
        if (hasMethod(cn, hname, hdesc)) return;
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hname, hdesc, null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNull = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, ISE));
        InsnList il = m.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lNull));
        il.add(lStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", "()Ljava/lang/Object;", false));
        il.add(lEnd);
        il.add(new InsnNode(ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(F_FULL, 1, new Object[] { BCC }, 1, new Object[] { ISE }));
        il.add(new InsnNode(POP));
        il.add(lNull);
        il.add(new FrameNode(F_FULL, 1, new Object[] { BCC }, 0, new Object[] {}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(m);
    }

    private static int redirectCapCacheGet(ClassNode cn, Set<String> methodNames) {
        injectSafeCapGetHelper(cn);
        boolean isIface = (cn.access & ACC_INTERFACE) != 0;
        int total = 0;
        for (MethodNode mn : cn.methods) {
            if (!methodNames.contains(mn.name) || mn.instructions == null) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == INVOKEVIRTUAL && insn instanceof MethodInsnNode mi) {
                    if (BCC.equals(mi.owner) && "getCapability".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(
                            INVOKESTATIC, cn.name, "oalgo$safeCapGet", "(L" + BCC + ";)Ljava/lang/Object;", isIface));
                        total++;
                    }
                }
            }
        }
        if (total < 1) {
            throw new IllegalStateException("Expected >=1 BlockCapabilityCache.getCapability() in " + cn.name + " " + methodNames);
        }
        return total;
    }

    // Rename target method to private synthetic oalgo$<name>Impl and return a fresh wrapper with exact signature.
    // Returns [wrapper, impl].
    private static MethodNode[] splitForWrapper(ClassNode cn, String name, String desc, String implName) {
        MethodNode orig = findMethod(cn, name, desc);
        boolean isStatic = (orig.access & ACC_STATIC) != 0;
        int origAccess = orig.access;
        String origSig = orig.signature;
        List<String> origEx = orig.exceptions;

        orig.name = implName;
        orig.access = ACC_PRIVATE | ACC_SYNTHETIC | (isStatic ? ACC_STATIC : 0);

        MethodNode wrapper = new MethodNode(origAccess, name, desc, origSig,
            origEx == null ? null : origEx.toArray(new String[0]));
        wrapper.visibleAnnotations = orig.visibleAnnotations;
        wrapper.invisibleAnnotations = orig.invisibleAnnotations;
        wrapper.visibleParameterAnnotations = orig.visibleParameterAnnotations;
        wrapper.invisibleParameterAnnotations = orig.invisibleParameterAnnotations;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;
        orig.visibleParameterAnnotations = null;
        orig.invisibleParameterAnnotations = null;

        cn.methods.add(wrapper);
        return new MethodNode[] { wrapper, orig };
    }

    private static void emitDelegateToImpl(ClassNode cn, MethodNode wrapper, MethodNode impl) {
        boolean isStatic = (impl.access & ACC_STATIC) != 0;
        boolean isIface = (cn.access & ACC_INTERFACE) != 0;
        Type[] args = Type.getArgumentTypes(wrapper.desc);
        Type ret = Type.getReturnType(wrapper.desc);
        loadAllArgs(wrapper.instructions, isStatic, args);
        int op = isStatic ? INVOKESTATIC : INVOKESPECIAL;
        wrapper.instructions.add(new MethodInsnNode(op, cn.name, impl.name, impl.desc, isIface));
        wrapper.instructions.add(new InsnNode(ret.getOpcode(IRETURN)));
    }

    // Guard wrapper for an ItemStack/FluidStack parameter: if (param == null || param.isEmpty()) return <default>
    private static void wrapStackNotEmpty(
            ClassNode cn, String name, String desc, String implName,
            int paramIdx, String stackInternal, String emptyReturnKind) {
        MethodNode[] pair = splitForWrapper(cn, name, desc, implName);
        MethodNode wrapper = pair[0], impl = pair[1];
        boolean isStatic = (wrapper.access & ACC_STATIC) != 0;
        Type[] args = Type.getArgumentTypes(desc);
        int slot = argSlot(isStatic, args, paramIdx);
        Object[] locals = initialLocals(cn, wrapper);

        LabelNode lEmpty = new LabelNode();
        LabelNode lOk = new LabelNode();
        InsnList il = wrapper.instructions;
        il.add(new VarInsnNode(ALOAD, slot));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, slot));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, stackInternal, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lOk));

        il.add(lEmpty);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        switch (emptyReturnKind) {
            case "VOID" -> il.add(new InsnNode(RETURN));
            case "FALSE" -> { il.add(new InsnNode(ICONST_0)); il.add(new InsnNode(IRETURN)); }
            case "TRUE" -> { il.add(new InsnNode(ICONST_1)); il.add(new InsnNode(IRETURN)); }
            case "ITEM_EMPTY" -> {
                il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
                il.add(new InsnNode(ARETURN));
            }
            default -> throw new IllegalArgumentException(emptyReturnKind);
        }

        il.add(lOk);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        emitDelegateToImpl(cn, wrapper, impl);
    }

    // ==================== CLASS-SPECIFIC PATCHES ====================

    private static void patchPartAdjacentApi(ClassNode cn) {
        // Inject safe helper that resets this.cache = null on IllegalStateException
        String hname = "oalgo$safeFindCap";
        String hdesc = "(L" + cn.name + ";L" + BCC + ";)Ljava/lang/Object;";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hname, hdesc, null, null);
        LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lNull = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, ISE));
        InsnList hil = h.instructions;
        hil.add(new VarInsnNode(ALOAD, 1));
        hil.add(new JumpInsnNode(IFNULL, lNull));
        hil.add(lStart);
        hil.add(new VarInsnNode(ALOAD, 1));
        hil.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", "()Ljava/lang/Object;", false));
        hil.add(lEnd);
        hil.add(new InsnNode(ARETURN));
        hil.add(lCatch);
        hil.add(new FrameNode(F_FULL, 2, new Object[] { cn.name, BCC }, 1, new Object[] { ISE }));
        hil.add(new InsnNode(POP));
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new InsnNode(ACONST_NULL));
        hil.add(new FieldInsnNode(PUTFIELD, cn.name, "cache", "L" + BCC + ";"));
        hil.add(lNull);
        hil.add(new FrameNode(F_FULL, 2, new Object[] { cn.name, BCC }, 0, new Object[] {}));
        hil.add(new InsnNode(ACONST_NULL));
        hil.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        MethodNode find = findMethod(cn, "find", "()Ljava/lang/Object;");
        int replaced = 0;
        for (AbstractInsnNode insn = find.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKEVIRTUAL && insn instanceof MethodInsnNode mi
                    && BCC.equals(mi.owner) && "getCapability".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                // stack currently has [cache]; insert `aload 0; swap` -> [this, cache] then invokestatic
                find.instructions.insertBefore(mi, new VarInsnNode(ALOAD, 0));
                find.instructions.insertBefore(mi, new InsnNode(SWAP));
                find.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, hname, hdesc, false));
                replaced++;
            }
        }
        if (replaced != 1) throw new IllegalStateException("PartAdjacentApi.find expected 1 getCapability, got " + replaced);
    }

    private static void patchPlatformInventoryWrapper(ClassNode cn) {
        // 1. Rewrite Transaction.open(null) in setItemDirect, insertItem, extractItem
        int txFixed = 0;
        for (MethodNode mn : cn.methods) {
            txFixed += rewriteOpenNullInMethod(mn);
        }
        if (txFixed != 3) throw new IllegalStateException("PlatformInventoryWrapper expected 3 open(null), got " + txFixed);

        // 2. setItemDirect: replace handler.insert(slot, ItemResource.of(stack), stack.getCount(), tx)
        //    with safe helper that skips insert when stack is empty (avoids TransferPreconditions.checkNonEmpty crash).
        String hname = "oalgo$insertIfNonEmpty";
        String hdesc = "(L" + RES_HANDLER + ";IL" + ITEM_RES + ";IL" + TX_CTX + ";)I";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hname, hdesc, null, null);
        LabelNode lSkip = new LabelNode();
        InsnList hil = h.instructions;
        hil.add(new VarInsnNode(ALOAD, 2));
        hil.add(new JumpInsnNode(IFNULL, lSkip));
        hil.add(new VarInsnNode(ALOAD, 2));
        hil.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_RES, "isEmpty", "()Z", false));
        hil.add(new JumpInsnNode(IFNE, lSkip));
        hil.add(new VarInsnNode(ILOAD, 3));
        hil.add(new JumpInsnNode(IFLE, lSkip));
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new VarInsnNode(ILOAD, 1));
        hil.add(new VarInsnNode(ALOAD, 2));
        hil.add(new VarInsnNode(ILOAD, 3));
        hil.add(new VarInsnNode(ALOAD, 4));
        hil.add(new MethodInsnNode(INVOKEINTERFACE, RES_HANDLER, "insert",
            "(IL" + RES_IFACE + ";IL" + TX_CTX + ";)I", true));
        hil.add(new InsnNode(IRETURN));
        hil.add(lSkip);
        hil.add(new FrameNode(F_FULL, 5, new Object[] { RES_HANDLER, INTEGER, ITEM_RES, INTEGER, TX_CTX }, 0, new Object[] {}));
        hil.add(new InsnNode(ICONST_0));
        hil.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        MethodNode setDirect = findMethod(cn, "setItemDirect", "(IL" + ITEM_STACK + ";)V");
        int insReplaced = 0;
        for (AbstractInsnNode insn = setDirect.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKEINTERFACE && insn instanceof MethodInsnNode mi
                    && RES_HANDLER.equals(mi.owner) && "insert".equals(mi.name)
                    && ("(IL" + RES_IFACE + ";IL" + TX_CTX + ";)I").equals(mi.desc)) {
                setDirect.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, hname, hdesc, false));
                insReplaced++;
            }
        }
        if (insReplaced != 1) throw new IllegalStateException("setItemDirect expected 1 insert, got " + insReplaced);

        // 3. insertItem: wrap with empty-stack check
        wrapStackNotEmpty(cn, "insertItem", "(IL" + ITEM_STACK + ";Z)L" + ITEM_STACK + ";",
            "oalgo$insertItemImpl", 1, ITEM_STACK, "ITEM_EMPTY");

        // 4. extractItem: wrap with amount <= 0 check
        MethodNode[] pair = splitForWrapper(cn, "extractItem", "(IIZ)L" + ITEM_STACK + ";", "oalgo$extractItemImpl");
        MethodNode w = pair[0], impl = pair[1];
        Object[] locals = initialLocals(cn, w);
        LabelNode lOk = new LabelNode();
        w.instructions.add(new VarInsnNode(ILOAD, 2));
        w.instructions.add(new JumpInsnNode(IFGT, lOk));
        w.instructions.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        w.instructions.add(new InsnNode(ARETURN));
        w.instructions.add(lOk);
        w.instructions.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        emitDelegateToImpl(cn, w, impl);
    }

    private static void patchConnectorBlockEntityHelper(ClassNode cn) {
        // 1. remove(Level, IImmersiveConnectable): if (level == null) return;
        {
            String desc = "(Lnet/minecraft/world/level/Level;Lblusunrize/immersiveengineering/api/wires/IImmersiveConnectable;)V";
            MethodNode[] pair = splitForWrapper(cn, "remove", desc, "oalgo$removeImpl");
            MethodNode w = pair[0], impl = pair[1];
            Object[] locals = initialLocals(cn, w);
            LabelNode lOk = new LabelNode();
            w.instructions.add(new VarInsnNode(ALOAD, 0));
            w.instructions.add(new JumpInsnNode(IFNONNULL, lOk));
            w.instructions.add(new InsnNode(RETURN));
            w.instructions.add(lOk);
            w.instructions.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
            emitDelegateToImpl(cn, w, impl);
        }
        // 2. onChunkUnload(GlobalWireNetwork, IImmersiveConnectable): if (globalNet == null) return;
        {
            String desc = "(Lblusunrize/immersiveengineering/api/wires/GlobalWireNetwork;Lblusunrize/immersiveengineering/api/wires/IImmersiveConnectable;)V";
            MethodNode[] pair = splitForWrapper(cn, "onChunkUnload", desc, "oalgo$onChunkUnloadImpl");
            MethodNode w = pair[0], impl = pair[1];
            Object[] locals = initialLocals(cn, w);
            LabelNode lOk = new LabelNode();
            w.instructions.add(new VarInsnNode(ALOAD, 0));
            w.instructions.add(new JumpInsnNode(IFNONNULL, lOk));
            w.instructions.add(new InsnNode(RETURN));
            w.instructions.add(lOk);
            w.instructions.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
            emitDelegateToImpl(cn, w, impl);
        }
    }

    private static void patchCCConnectorBlockEntity(ClassNode cn) {
        redirectCapCacheGet(cn, Set.of("connectionsChanged"));
        MethodNode[] pair = splitForWrapper(cn, "connectionsChanged", "()V", "oalgo$connectionsChangedImpl");
        MethodNode w = pair[0], impl = pair[1];
        Object[] locals = initialLocals(cn, w);
        LabelNode lOk = new LabelNode();
        w.instructions.add(new VarInsnNode(ALOAD, 0));
        w.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        w.instructions.add(new JumpInsnNode(IFNONNULL, lOk));
        w.instructions.add(new InsnNode(RETURN));
        w.instructions.add(lOk);
        w.instructions.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        emitDelegateToImpl(cn, w, impl);
    }

    private static void patchTagOutput(ClassNode cn) {
        String desc = "()L" + ITEM_STACK + ";";
        MethodNode[] pair = splitForWrapper(cn, "get", desc, "oalgo$getImpl");
        MethodNode w = pair[0], impl = pair[1];
        // if (this.cachedStack == null && this.rawTag != null) {
        //     Optional opt = BuiltInRegistries.ITEM.get(this.rawTag);
        //     if (opt.isPresent() && !((HolderSet$Named) opt.get()).isBound()) return ItemStack.EMPTY;
        // }
        // return this.oalgo$getImpl();
        LabelNode lDelegate = new LabelNode();
        InsnList il = w.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "cachedStack", "L" + ITEM_STACK + ";"));
        il.add(new JumpInsnNode(IFNONNULL, lDelegate));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "rawTag", "Lnet/minecraft/tags/TagKey;"));
        il.add(new JumpInsnNode(IFNULL, lDelegate));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
            "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "rawTag", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry",
            "get", "(Lnet/minecraft/tags/TagKey;)Ljava/util/Optional;", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lDelegate));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, HOLDER_SET_NAMED));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "isBound", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lDelegate));
        il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(ARETURN));
        il.add(lDelegate);
        il.add(new FrameNode(F_FULL, 1, new Object[] { cn.name }, 0, new Object[] {}));
        emitDelegateToImpl(cn, w, impl);
    }

    private static void patchArcRecyclingFillIn(ClassNode cn) {
        String desc = "(Lnet/minecraft/server/MinecraftServer;)V";
        MethodNode[] pair = splitForWrapper(cn, "fillInRecipes", desc, "oalgo$fillInRecipesImpl");
        MethodNode w = pair[0], impl = pair[1];
        Object[] locals = initialLocals(cn, w);
        LabelNode lOk = new LabelNode();
        w.instructions.add(new VarInsnNode(ALOAD, 1));
        w.instructions.add(new JumpInsnNode(IFNONNULL, lOk));
        w.instructions.add(new InsnNode(RETURN));
        w.instructions.add(lOk);
        w.instructions.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        emitDelegateToImpl(cn, w, impl);
    }

    private static void patchArcRecyclingGetRecipeResult(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/item/crafting/Recipe;Lnet/minecraft/core/RegistryAccess;)L" + ITEM_STACK + ";";
        MethodNode[] pair = splitForWrapper(cn, "getRecipeResult", desc, "oalgo$getRecipeResultImpl");
        MethodNode w = pair[0], impl = pair[1];
        Object[] locals = initialLocals(cn, w);
        LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
        w.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/RuntimeException"));
        InsnList il = w.instructions;
        il.add(lStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, impl.name, impl.desc, false));
        il.add(lEnd);
        il.add(new InsnNode(ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(F_FULL, locals.length, locals, 1, new Object[] { "java/lang/RuntimeException" }));
        il.add(new InsnNode(POP));
        il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(ARETURN));
    }

    private static void patchFluidMultiblockGenerator(ClassNode cn) {
        String desc = "(L" + TX + ";)Z";
        MethodNode[] pair = splitForWrapper(cn, "removeRecipeInputs", desc, "oalgo$removeRecipeInputsImpl");
        MethodNode w = pair[0], impl = pair[1];
        Object[] locals = initialLocals(cn, w);
        LabelNode lNoFluid = new LabelNode();
        LabelNode lHasFluid = new LabelNode();
        LabelNode lEmptyTank = new LabelNode();
        InsnList il = w.instructions;

        // if (this.currentRecipe == null || this.currentRecipe.fluidInput().isEmpty()) return super.removeRecipeInputs(tx);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "currentRecipe", "Lrearth/oritech/init/recipes/OritechRecipe;"));
        il.add(new JumpInsnNode(IFNULL, lNoFluid));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "currentRecipe", "Lrearth/oritech/init/recipes/OritechRecipe;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/init/recipes/OritechRecipe",
            "fluidInput", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lHasFluid));

        il.add(lNoFluid);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESPECIAL, "rearth/oritech/block/base/entity/MultiblockGeneratorBlockEntity",
            "removeRecipeInputs", desc, false));
        il.add(new InsnNode(IRETURN));

        // FluidResource res = (FluidResource) this.fluidStorage.getResource(0);
        // if (res == null || res.isEmpty()) return false;
        il.add(lHasFluid);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "fluidStorage", "Lrearth/oritech/api/transfer/fluid/SimpleFluidStorage;"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/api/transfer/fluid/SimpleFluidStorage",
            "getResource", "(I)L" + RES_IFACE + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, FLUID_RES));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lEmptyTank));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FLUID_RES, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, new LabelNode())); // wait: bind cleanly below!

        // Let's rebuild lHasFluid cleanly with explicit lProceed label
        il.clear();
        LabelNode lProceed = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "currentRecipe", "Lrearth/oritech/init/recipes/OritechRecipe;"));
        il.add(new JumpInsnNode(IFNULL, lNoFluid));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "currentRecipe", "Lrearth/oritech/init/recipes/OritechRecipe;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/init/recipes/OritechRecipe",
            "fluidInput", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lHasFluid));

        il.add(lNoFluid);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESPECIAL, "rearth/oritech/block/base/entity/MultiblockGeneratorBlockEntity",
            "removeRecipeInputs", desc, false));
        il.add(new InsnNode(IRETURN));

        il.add(lHasFluid);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "fluidStorage", "Lrearth/oritech/api/transfer/fluid/SimpleFluidStorage;"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/api/transfer/fluid/SimpleFluidStorage",
            "getResource", "(I)L" + RES_IFACE + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, FLUID_RES));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lEmptyTank));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FLUID_RES, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lProceed));

        il.add(lEmptyTank);
        il.add(new FrameNode(F_FULL, 3, new Object[] { cn.name, TX, FLUID_RES }, 0, new Object[] {}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lProceed);
        il.add(new FrameNode(F_FULL, 3, new Object[] { cn.name, TX, FLUID_RES }, 0, new Object[] {}));
        emitDelegateToImpl(cn, w, impl);
    }

    private static void patchTaintedRefinery(ClassNode cn) {
        // Inject helper: private static int oalgo$insertFluidIfNonEmpty(ResourceHandler, FluidResource, int, TransactionContext)
        String hname = "oalgo$insertFluidIfNonEmpty";
        String hdesc = "(L" + RES_HANDLER + ";L" + FLUID_RES + ";IL" + TX_CTX + ";)I";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hname, hdesc, null, null);
        LabelNode lSkip = new LabelNode();
        InsnList hil = h.instructions;
        hil.add(new VarInsnNode(ALOAD, 1));
        hil.add(new JumpInsnNode(IFNULL, lSkip));
        hil.add(new VarInsnNode(ALOAD, 1));
        hil.add(new MethodInsnNode(INVOKEVIRTUAL, FLUID_RES, "isEmpty", "()Z", false));
        hil.add(new JumpInsnNode(IFNE, lSkip));
        hil.add(new VarInsnNode(ILOAD, 2));
        hil.add(new JumpInsnNode(IFLE, lSkip));
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new VarInsnNode(ALOAD, 1));
        hil.add(new VarInsnNode(ILOAD, 2));
        hil.add(new VarInsnNode(ALOAD, 3));
        hil.add(new MethodInsnNode(INVOKEINTERFACE, RES_HANDLER, "insert",
            "(L" + RES_IFACE + ";IL" + TX_CTX + ";)I", true));
        hil.add(new InsnNode(IRETURN));
        hil.add(lSkip);
        hil.add(new FrameNode(F_FULL, 4, new Object[] { RES_HANDLER, FLUID_RES, INTEGER, TX_CTX }, 0, new Object[] {}));
        hil.add(new InsnNode(ICONST_0));
        hil.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        MethodNode m = findMethod(cn, "createFluidOutputs", "(L" + TX + ";)Z");
        int replaced = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKEINTERFACE && insn instanceof MethodInsnNode mi
                    && RES_HANDLER.equals(mi.owner) && "insert".equals(mi.name)
                    && ("(L" + RES_IFACE + ";IL" + TX_CTX + ";)I").equals(mi.desc)) {
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, hname, hdesc, false));
                replaced++;
            }
        }
        if (replaced != 1) throw new IllegalStateException("TaintedRefinery.createFluidOutputs expected 1 insert, got " + replaced);
    }

    private static void patchProgrammerMenu(ClassNode cn) {
        MethodNode qms = findMethod(cn, "quickMoveStack",
            "(Lnet/minecraft/world/entity/player/Player;I)L" + ITEM_STACK + ";");
        int fixed = 0;
        for (AbstractInsnNode insn = qms.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKEVIRTUAL && insn instanceof MethodInsnNode mi
                    && "moveItemStackTo".equals(mi.name)
                    && ("(L" + ITEM_STACK + ";IIZ)Z").equals(mi.desc)) {
                AbstractInsnNode p1 = mi.getPrevious(); // iconst_0 (reverse)
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // bipush 36 (endIndex)
                AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null; // iconst_1 (startIndex)
                if (p1 != null && p1.getOpcode() == ICONST_0
                        && p2 instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 36
                        && p3 != null && p3.getOpcode() == ICONST_1) {
                    ii.operand = 37;
                    fixed++;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("ProgrammerMenu.quickMoveStack expected 1 [1,36,0] fix, got " + fixed);
    }

    private static void patchWrappedGasStack(ClassNode cn) {
        String chemStack = "mekanism/api/chemical/ChemicalStack";
        String chem = "mekanism/api/chemical/Chemical";
        String holder = "net/minecraft/core/Holder";
        String comp = "net/minecraft/network/chat/Component";
        String mcomp = "net/minecraft/network/chat/MutableComponent";
        String resKey = "net/minecraft/resources/ResourceKey";
        String ident = "net/minecraft/resources/Identifier";

        // 1. dummyStack(Object): if (obj instanceof Holder h && h.value() instanceof Chemical) return new WrappedGasStack(new ChemicalStack(h, 1000)); else return null;
        MethodNode dummy = findMethod(cn, "dummyStack", "(Ljava/lang/Object;)L" + cn.name + ";");
        dummy.instructions.clear();
        dummy.tryCatchBlocks.clear();
        dummy.localVariables = null;
        LabelNode lRetNull = new LabelNode();
        InsnList dil = dummy.instructions;
        dil.add(new VarInsnNode(ALOAD, 0));
        dil.add(new TypeInsnNode(INSTANCEOF, holder));
        dil.add(new JumpInsnNode(IFEQ, lRetNull));
        dil.add(new VarInsnNode(ALOAD, 0));
        dil.add(new TypeInsnNode(CHECKCAST, holder));
        dil.add(new VarInsnNode(ASTORE, 1));
        dil.add(new VarInsnNode(ALOAD, 1));
        dil.add(new MethodInsnNode(INVOKEINTERFACE, holder, "value", "()Ljava/lang/Object;", true));
        dil.add(new TypeInsnNode(INSTANCEOF, chem));
        dil.add(new JumpInsnNode(IFEQ, lRetNull));
        dil.add(new TypeInsnNode(NEW, cn.name));
        dil.add(new InsnNode(DUP));
        dil.add(new TypeInsnNode(NEW, chemStack));
        dil.add(new InsnNode(DUP));
        dil.add(new VarInsnNode(ALOAD, 1));
        dil.add(new IntInsnNode(SIPUSH, 1000));
        dil.add(new MethodInsnNode(INVOKESPECIAL, chemStack, "<init>", "(L" + holder + ";I)V", false));
        dil.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "<init>", "(L" + chemStack + ";)V", false));
        dil.add(new InsnNode(ARETURN));
        dil.add(lRetNull);
        dil.add(new FrameNode(F_FULL, 1, new Object[] { "java/lang/Object" }, 0, new Object[] {}));
        dil.add(new InsnNode(ACONST_NULL));
        dil.add(new InsnNode(ARETURN));

        // 2. getDisplayName(): ChemicalStack cs = (ChemicalStack) this.stack; if (cs == null || cs.isEmpty()) return Component.empty();
        //    Optional key = cs.typeHolder().unwrapKey(); if (key.isPresent()) return Component.empty().append(Chemical.getTranslatedName((ResourceKey) key.get()));
        //    return Component.empty();
        MethodNode disp = findMethod(cn, "getDisplayName", "()L" + comp + ";");
        disp.instructions.clear();
        disp.tryCatchBlocks.clear();
        disp.localVariables = null;
        LabelNode lEmptyName = new LabelNode();
        InsnList nil = disp.instructions;
        nil.add(new VarInsnNode(ALOAD, 0));
        nil.add(new FieldInsnNode(GETFIELD, cn.name, "stack", "Ljava/lang/Object;"));
        nil.add(new TypeInsnNode(CHECKCAST, chemStack));
        nil.add(new VarInsnNode(ASTORE, 1));
        nil.add(new VarInsnNode(ALOAD, 1));
        nil.add(new JumpInsnNode(IFNULL, lEmptyName));
        nil.add(new VarInsnNode(ALOAD, 1));
        nil.add(new MethodInsnNode(INVOKEVIRTUAL, chemStack, "isEmpty", "()Z", false));
        nil.add(new JumpInsnNode(IFNE, lEmptyName));
        nil.add(new VarInsnNode(ALOAD, 1));
        nil.add(new MethodInsnNode(INVOKEVIRTUAL, chemStack, "typeHolder", "()L" + holder + ";", false));
        nil.add(new MethodInsnNode(INVOKEINTERFACE, holder, "unwrapKey", "()Ljava/util/Optional;", true));
        nil.add(new VarInsnNode(ASTORE, 2));
        nil.add(new VarInsnNode(ALOAD, 2));
        nil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        nil.add(new JumpInsnNode(IFEQ, lEmptyName));
        nil.add(new MethodInsnNode(INVOKESTATIC, comp, "empty", "()L" + mcomp + ";", true));
        nil.add(new VarInsnNode(ALOAD, 2));
        nil.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        nil.add(new TypeInsnNode(CHECKCAST, resKey));
        nil.add(new MethodInsnNode(INVOKESTATIC, chem, "getTranslatedName", "(L" + resKey + ";)L" + comp + ";", true));
        nil.add(new MethodInsnNode(INVOKEVIRTUAL, mcomp, "append", "(L" + comp + ";)L" + mcomp + ";", false));
        nil.add(new InsnNode(ARETURN));
        nil.add(lEmptyName);
        nil.add(new FrameNode(F_FULL, 1, new Object[] { cn.name }, 0, new Object[] {}));
        nil.add(new MethodInsnNode(INVOKESTATIC, comp, "empty", "()L" + mcomp + ";", true));
        nil.add(new InsnNode(ARETURN));

        // 3. getTooltip(): clean rewrite using cs.typeHolder().unwrapKey() -> ResourceKey.identifier()
        MethodNode tip = findMethod(cn, "getTooltip", "()Ljava/util/List;");
        tip.instructions.clear();
        tip.tryCatchBlocks.clear();
        tip.localVariables = null;
        LabelNode lTipDone = new LabelNode();
        InsnList til = tip.instructions;
        til.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        til.add(new InsnNode(DUP));
        til.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        til.add(new VarInsnNode(ASTORE, 1));
        til.add(new VarInsnNode(ALOAD, 1));
        til.add(new VarInsnNode(ALOAD, 0));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getDisplayName", "()L" + comp + ";", false));
        til.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        til.add(new InsnNode(POP));
        til.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        til.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "options", "Lnet/minecraft/client/Options;"));
        til.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Options", "advancedItemTooltips", "Z"));
        til.add(new JumpInsnNode(IFEQ, lTipDone));
        til.add(new VarInsnNode(ALOAD, 0));
        til.add(new FieldInsnNode(GETFIELD, cn.name, "stack", "Ljava/lang/Object;"));
        til.add(new TypeInsnNode(CHECKCAST, chemStack));
        til.add(new VarInsnNode(ASTORE, 2));
        til.add(new VarInsnNode(ALOAD, 2));
        til.add(new JumpInsnNode(IFNULL, lTipDone));
        til.add(new VarInsnNode(ALOAD, 2));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, chemStack, "isEmpty", "()Z", false));
        til.add(new JumpInsnNode(IFNE, lTipDone));
        til.add(new VarInsnNode(ALOAD, 2));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, chemStack, "typeHolder", "()L" + holder + ";", false));
        til.add(new MethodInsnNode(INVOKEINTERFACE, holder, "unwrapKey", "()Ljava/util/Optional;", true));
        til.add(new VarInsnNode(ASTORE, 3));
        til.add(new VarInsnNode(ALOAD, 3));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        til.add(new JumpInsnNode(IFEQ, lTipDone));
        til.add(new VarInsnNode(ALOAD, 3));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        til.add(new TypeInsnNode(CHECKCAST, resKey));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, resKey, "identifier", "()L" + ident + ";", false));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, ident, "toString", "()Ljava/lang/String;", false));
        til.add(new MethodInsnNode(INVOKESTATIC, comp, "literal", "(Ljava/lang/String;)L" + mcomp + ";", true));
        til.add(new FieldInsnNode(GETSTATIC, "net/minecraft/ChatFormatting", "DARK_GRAY", "Lnet/minecraft/ChatFormatting;"));
        til.add(new MethodInsnNode(INVOKEVIRTUAL, mcomp, "withStyle", "(Lnet/minecraft/ChatFormatting;)L" + mcomp + ";", false));
        til.add(new VarInsnNode(ASTORE, 4));
        til.add(new VarInsnNode(ALOAD, 1));
        til.add(new VarInsnNode(ALOAD, 4));
        til.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        til.add(new InsnNode(POP));
        til.add(lTipDone);
        til.add(new FrameNode(F_FULL, 2, new Object[] { cn.name, "java/util/List" }, 0, new Object[] {}));
        til.add(new VarInsnNode(ALOAD, 1));
        til.add(new InsnNode(ARETURN));
    }

    private static void patchGasFilter(ClassNode cn) {
        String desc = "(Lde/maxhenkel/pipez/GasFilter$ChemicalTagData;)Lde/maxhenkel/pipez/corelib/tag/Tag;";
        int patched = 0;
        for (String mn : List.of("lambda$static$1", "lambda$static$3")) {
            MethodNode m = findMethod(cn, mn, desc);
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            m.instructions.add(new InsnNode(ACONST_NULL));
            m.instructions.add(new InsnNode(ARETURN));
            patched++;
        }
        if (patched != 2) throw new IllegalStateException("GasFilter expected 2 lambdas");
    }

    private static void patchInventorySlot(ClassNode cn) {
        // 1. Replace all Transaction.open(null) with Transaction.open(Transaction.getCurrentOpenedTransaction())
        int txFixed = 0;
        for (MethodNode mn : cn.methods) {
            txFixed += rewriteOpenNullInMethod(mn);
        }
        if (txFixed < 3) throw new IllegalStateException("InventorySlot expected >=3 open(null), got " + txFixed);

        // 2. insert(ItemStack): guard null/empty stack
        wrapStackNotEmpty(cn, "insert", "(L" + ITEM_STACK + ";)L" + ITEM_STACK + ";",
            "oalgo$insertImpl", 0, ITEM_STACK, "ITEM_EMPTY");

        // 3. extract(int): guard amount <= 0 or handler.getResource(id).isEmpty()
        {
            String desc = "(I)L" + ITEM_STACK + ";";
            MethodNode[] pair = splitForWrapper(cn, "extract", desc, "oalgo$extractImpl");
            MethodNode w = pair[0], impl = pair[1];
            Object[] locals = initialLocals(cn, w);
            LabelNode lEmpty = new LabelNode();
            LabelNode lOk = new LabelNode();
            InsnList il = w.instructions;
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFLE, lEmpty));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "handler", "L" + RES_HANDLER + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "id", "I"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RES_HANDLER, "getResource", "(I)L" + RES_IFACE + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, ITEM_RES));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_RES, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lOk));
            il.add(lEmpty);
            il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
            il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new InsnNode(ARETURN));
            il.add(lOk);
            il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
            emitDelegateToImpl(cn, w, impl);
        }

        // 4. transferTo(int, InventorySlot): guard amount <= 0 or target == null or handler.getResource(id).isEmpty()
        {
            String desc = "(IL" + cn.name + ";)Z";
            MethodNode[] pair = splitForWrapper(cn, "transferTo", desc, "oalgo$transferToImpl");
            MethodNode w = pair[0], impl = pair[1];
            Object[] locals = initialLocals(cn, w);
            LabelNode lFalse = new LabelNode();
            LabelNode lOk = new LabelNode();
            InsnList il = w.instructions;
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFLE, lFalse));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "handler", "L" + RES_HANDLER + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "id", "I"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RES_HANDLER, "getResource", "(I)L" + RES_IFACE + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, ITEM_RES));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_RES, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lOk));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lOk);
            il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
            emitDelegateToImpl(cn, w, impl);
        }
    }

    private static void patchItemStackTagMatcher(ClassNode cn) {
        String hname = "oalgo$safeStream";
        String hdesc = "(L" + HOLDER_SET_NAMED + ";)L" + STREAM + ";";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hname, hdesc, null, null);
        LabelNode lEmpty = new LabelNode();
        InsnList hil = h.instructions;
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new JumpInsnNode(IFNULL, lEmpty));
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "isBound", "()Z", false));
        hil.add(new JumpInsnNode(IFEQ, lEmpty));
        hil.add(new VarInsnNode(ALOAD, 0));
        hil.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "stream", "()L" + STREAM + ";", false));
        hil.add(new InsnNode(ARETURN));
        hil.add(lEmpty);
        hil.add(new FrameNode(F_FULL, 1, new Object[] { HOLDER_SET_NAMED }, 0, new Object[] {}));
        hil.add(new MethodInsnNode(INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
        hil.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        MethodNode m = findMethod(cn, "refreshTagMatches", "()V");
        int replaced = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKEVIRTUAL && insn instanceof MethodInsnNode mi
                    && HOLDER_SET_NAMED.equals(mi.owner) && "stream".equals(mi.name) && ("()L" + STREAM + ";").equals(mi.desc)) {
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, hname, hdesc, false));
                replaced++;
            }
        }
        if (replaced < 1) throw new IllegalStateException("ItemStackTagMatcher.refreshTagMatches expected >=1 HolderSet$Named.stream");
    }

    private static void patchSsnFilterQuickMoveStack(ClassNode cn) {
        String player = "net/minecraft/world/entity/player/Player";
        String slotCls = "net/minecraft/world/inventory/Slot";
        String nonNullList = "net/minecraft/core/NonNullList";
        String upgradeCls = "com/lothrazar/storagenetwork/item/ItemUpgrade";
        String qmsDesc = "(L" + player + ";I)L" + ITEM_STACK + ";";

        MethodNode qms = findMethod(cn, "quickMoveStack", qmsDesc);
        qms.instructions.clear();
        qms.tryCatchBlocks.clear();
        qms.localVariables = null;

        LabelNode lEmpty = new LabelNode();
        LabelNode lCheckUpgradeSlot = new LabelNode();
        LabelNode lAfterMove = new LabelNode();
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lAfterDirty = new LabelNode();

        InsnList il = qms.instructions;
        // int size = this.slots.size();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "slots", "L" + nonNullList + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, nonNullList, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 3));

        // if (index < 0 || index >= size) return ItemStack.EMPTY;
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IFLT, lEmpty));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lEmpty));

        // Slot slot = (Slot) this.slots.get(index);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "slots", "L" + nonNullList + ";"));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, nonNullList, "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, slotCls));
        il.add(new VarInsnNode(ASTORE, 4));

        // if (slot == null || !slot.hasItem()) return ItemStack.EMPTY;
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, slotCls, "hasItem", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lEmpty));

        // ItemStack stack = slot.getItem();
        // if (!(stack.getItem() instanceof ItemUpgrade)) return ItemStack.EMPTY;
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, slotCls, "getItem", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new TypeInsnNode(INSTANCEOF, upgradeCls));
        il.add(new JumpInsnNode(IFEQ, lEmpty));

        // ItemStack copy = stack.copy();
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));

        // if (index >= 4 && index < size) {
        //     if (!this.moveItemStackTo(stack, 0, Math.min(4, size), true)) return ItemStack.EMPTY;
        // } else if (index >= 0 && index < 4) {
        //     if (4 >= size || !this.moveItemStackTo(stack, 4, size, true)) return ItemStack.EMPTY;
        // } else return ItemStack.EMPTY;
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new InsnNode(ICONST_4));
        il.add(new JumpInsnNode(IF_ICMPLT, lCheckUpgradeSlot));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_4));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "moveItemStackTo", "(L" + ITEM_STACK + ";IIZ)Z", false));
        il.add(new JumpInsnNode(IFEQ, lEmpty));
        il.add(new JumpInsnNode(GOTO, lAfterMove));

        il.add(lCheckUpgradeSlot);
        il.add(new FrameNode(F_FULL, 7, new Object[] { cn.name, player, INTEGER, INTEGER, slotCls, ITEM_STACK, ITEM_STACK }, 0, new Object[] {}));
        il.add(new InsnNode(ICONST_4));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lEmpty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_4));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "moveItemStackTo", "(L" + ITEM_STACK + ";IIZ)Z", false));
        il.add(new JumpInsnNode(IFEQ, lEmpty));

        il.add(lAfterMove);
        il.add(new FrameNode(F_FULL, 7, new Object[] { cn.name, player, INTEGER, INTEGER, slotCls, ITEM_STACK, ITEM_STACK }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNotEmpty));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, slotCls, "set", "(L" + ITEM_STACK + ";)V", false));
        il.add(new JumpInsnNode(GOTO, lAfterDirty));

        il.add(lNotEmpty);
        il.add(new FrameNode(F_FULL, 7, new Object[] { cn.name, player, INTEGER, INTEGER, slotCls, ITEM_STACK, ITEM_STACK }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, slotCls, "setChanged", "()V", false));

        il.add(lAfterDirty);
        il.add(new FrameNode(F_FULL, 7, new Object[] { cn.name, player, INTEGER, INTEGER, slotCls, ITEM_STACK, ITEM_STACK }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPEQ, lEmpty));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, slotCls, "onTake", "(L" + player + ";L" + ITEM_STACK + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(F_FULL, 3, new Object[] { cn.name, player, INTEGER }, 0, new Object[] {}));
        il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(ARETURN));
    }

    private static void patchTileFluxDeviceOnChunkUnloaded(ClassNode cn) {
        // onChunkUnloaded(): super.onChunkUnloaded(); if (this.level != null) oalgo$onChunkUnloadedImpl();
        // Wait: oalgo$onChunkUnloadedImpl already calls super.onChunkUnloaded() at offset 0!
        // If this.level == null, call super.onChunkUnloaded() and return; else delegate to oalgo$onChunkUnloadedImpl().
        MethodNode[] pair = splitForWrapper(cn, "onChunkUnloaded", "()V", "oalgo$onChunkUnloadedImpl");
        MethodNode w = pair[0], impl = pair[1];
        Object[] locals = initialLocals(cn, w);
        LabelNode lHasLevel = new LabelNode();
        InsnList il = w.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new JumpInsnNode(IFNONNULL, lHasLevel));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/level/block/entity/BlockEntity",
            "onChunkUnloaded", "()V", false));
        il.add(new InsnNode(RETURN));
        il.add(lHasLevel);
        il.add(new FrameNode(F_FULL, locals.length, locals, 0, new Object[] {}));
        emitDelegateToImpl(cn, w, impl);
    }

    // ==================== DISPATCH ====================

    private static void applyClassPatch(String jarName, ClassNode cn) {
        switch (cn.name) {
            // 1. AE2-Suite
            case "appeng/parts/PartAdjacentApi" -> patchPartAdjacentApi(cn);
            case "appeng/api/inventories/PlatformInventoryWrapper" -> patchPlatformInventoryWrapper(cn);
            case "appeng/me/storage/ExternalStorageFacade$ResourceHandlerFacade" ->
                rewriteOpenRootMethods(cn, Set.of("insertExternal", "extractExternal", "getAvailableStacks"));
            case "me/ramidzkh/mekae2/ae2/stack/ChemicalHandlerFacade" ->
                rewriteOpenRootMethods(cn, Set.of("insert", "extract", "getAvailableStacks"));
            case "me/ramidzkh/mekae2/qio/QioStorageAdapter" ->
                rewriteOpenRootMethods(cn, Set.of("insert", "extract"));
            case "es/degrassi/appex/me/strategy/AExpExternalStorageFacade$ExperienceHandlerFacade" ->
                rewriteOpenRootMethods(cn, Set.of("insertExternal", "extractExternal", "getAvailableStacks"));
            case "com/moakiee/ae2lt/integration/mekanism/MekanismOutputChemicalStorage" ->
                rewriteOpenRootMethods(cn, Set.of("insert", "extract"));
            case "com/moakiee/ae2lt/recipe/compat/LegacyItemHandlerView" ->
                rewriteOpenRootMethods(cn, Set.of("insertItem", "extractItem"));
            case "net/pedroksl/advanced_ae/common/items/armors/IUpgradeableItem" ->
                wrapStackNotEmpty(cn, "isUpgradePowered",
                    "(L" + ITEM_STACK + ";Lnet/pedroksl/advanced_ae/common/items/upgrades/UpgradeType;)Z",
                    "oalgo$isUpgradePoweredImpl", 0, ITEM_STACK, "FALSE");
            case "net/pedroksl/advanced_ae/common/items/upgrades/UpgradeCards" -> {
                rewriteOpenRootMethods(cn, Set.of("rechargeItem"));
                wrapStackNotEmpty(cn, "rechargeItem",
                    "(Lnet/minecraft/world/entity/player/Player;L" + ITEM_STACK
                        + ";Lappeng/api/networking/IGrid;DLappeng/api/networking/energy/IEnergyService;)V",
                    "oalgo$rechargeItemImpl", 1, ITEM_STACK, "VOID");
            }

            // 2. Mekanism-Suite
            case "mekanism/common/lib/transmitter/acceptor/AcceptorCache$CacheBasedInfo" ->
                redirectCapCacheGet(cn, Set.of("acceptor"));
            case "mekanism/common/content/network/transmitter/LogisticalTransporterBase" -> {
                redirectCapCacheGet(cn, Set.of("getCapForSide", "getFallbackCapForSide"));
                rewriteOpenRootMethods(cn, Set.of("tryPull"));
            }
            case "mekanism/common/capabilities/proxy/BelowContainerCache" ->
                redirectCapCacheGet(cn, Set.of("getHandler", "getContainer"));
            case "mekanism/common/content/network/transmitter/UniversalCable" ->
                rewriteOpenRootMethods(cn, Set.of("pullFromAcceptors"));
            case "com/jerry/mekextras/common/content/network/transmitter/ExtraUniversalCable" ->
                rewriteOpenRootMethods(cn, Set.of("pullFromAcceptors"));
            case "com/jerry/mekextras/common/content/network/transmitter/ExtraMechanicalPipe" ->
                rewriteOpenRootMethods(cn, Set.of("pullFromAcceptors"));
            case "com/github/x3r/mekanism_turrets/common/capability/MTEnergyStorage" ->
                rewriteOpenRootMethods(cn, Set.of("extractEnergy", "receiveEnergy"));

            // 3. RefinedStorage-Suite
            case "com/refinedmods/refinedstorage/neoforge/support/containermenu/ContainerTransferDestination" -> {
                rewriteOpenRootMethods(cn, Set.of("transfer"));
                wrapStackNotEmpty(cn, "transfer", "(L" + ITEM_STACK + ";)L" + ITEM_STACK + ";",
                    "oalgo$transferImpl", 0, ITEM_STACK, "ITEM_EMPTY");
            }
            case "com/refinedmods/refinedstorage/neoforge/PlatformImpl" ->
                rewriteOpenRootMethods(cn, Set.of("drainContainer", "fillContainer", "insertIntoContainer"));
            case "com/refinedmods/refinedstorage/neoforge/autocrafting/ResourceHandlerPatternProviderExternalPatternSink" ->
                rewriteOpenRootMethods(cn, Set.of("insertAll"));
            case "com/refinedmods/refinedstorage/neoforge/support/energy/ItemAccessEnergyItemContext" ->
                rewriteOpenRootMethods(cn, Set.of("setStack"));

            // 4. ImmersiveEngineering-Suite
            case "blusunrize/immersiveengineering/api/wires/ConnectorBlockEntityHelper" ->
                patchConnectorBlockEntityHelper(cn);
            case "com/tom/morewires/compat/cc/CCConnectorBlockEntity" ->
                patchCCConnectorBlockEntity(cn);
            case "blusunrize/immersiveengineering/api/crafting/TagOutput" ->
                patchTagOutput(cn);
            case "blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator$1" ->
                patchArcRecyclingFillIn(cn);
            case "blusunrize/immersiveengineering/common/crafting/ArcRecyclingCalculator$RecipeIterator" ->
                patchArcRecyclingGetRecipeResult(cn);

            // 5. EnderIO-Suite
            case "com/enderio/enderio/content/conduits/type/fluid/FluidConduitTicker" ->
                rewriteOpenRootMethods(cn, Set.of("doFluidTransfer"));
            case "com/enderio/enderio/content/storage/fluid_tank/InternalTankTasks" ->
                rewriteOpenRootMethods(cn, Set.of("drainIntoItem", "fillUsingItem"));

            // 6. Powah
            case "owmii/powah/lib/block/PowahBaseEnergyBlock" ->
                wrapStackNotEmpty(cn, "appendHoverText",
                    "(L" + ITEM_STACK + ";Lnet/minecraft/world/item/Item$TooltipContext;"
                        + "Lnet/minecraft/world/item/component/TooltipDisplay;Ljava/util/function/Consumer;"
                        + "Lnet/minecraft/world/item/TooltipFlag;)V",
                    "oalgo$appendHoverTextImpl", 0, ITEM_STACK, "VOID");
            case "owmii/powah/lib/item/EnergyItem" ->
                wrapStackNotEmpty(cn, "appendHoverText",
                    "(L" + ITEM_STACK + ";Lnet/minecraft/world/item/Item$TooltipContext;"
                        + "Lnet/minecraft/world/item/component/TooltipDisplay;Ljava/util/function/Consumer;"
                        + "Lnet/minecraft/world/item/TooltipFlag;)V",
                    "oalgo$appendHoverTextImpl", 0, ITEM_STACK, "VOID");
            case "owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity" ->
                rewriteOpenRootMethods(cn, Set.of("chargeItems", "extractFromSides"));
            case "owmii/powah/lib/logistics/inventory/Inventory" ->
                rewriteOpenRootMethods(cn, Set.of("addNext"));
            case "owmii/powah/lib/logistics/inventory/slot/SlotBase" ->
                rewriteOpenRootMethods(cn, Set.of("mayPickup", "remove"));

            // 7. Oritech
            case "rearth/oritech/block/base/entity/FluidMultiblockGeneratorBlockEntity" ->
                patchFluidMultiblockGenerator(cn);
            case "rearth/oritech/block/entity/processing/RefineryBlockEntity" -> {
                rewriteOpenRootMethods(cn, Set.of("canInsertFluid"));
                wrapStackNotEmpty(cn, "canInsertFluid",
                    "(L" + RES_HANDLER + ";L" + FLUID_STACK + ";)Z",
                    "oalgo$canInsertFluidImpl", 1, FLUID_STACK, "TRUE");
            }
            case "rearth/oritech/block/entity/processing/TaintedRefineryBlockEntity" ->
                patchTaintedRefinery(cn);
            case "rearth/oritech/block/entity/interaction/TreeCutterBlockEntity" -> {
                rewriteOpenRootMethods(cn, Set.of("lambda$breakTreeBlock$2"));
                wrapStackNotEmpty(cn, "lambda$breakTreeBlock$2", "(L" + ITEM_STACK + ";)V",
                    "oalgo$breakTreeBlockDropImpl", 0, ITEM_STACK, "VOID");
            }

            // 8. PneumaticCraft
            case "me/desht/pneumaticcraft/common/inventory/ProgrammerMenu" ->
                patchProgrammerMenu(cn);
            case "me/desht/pneumaticcraft/common/util/FluidUtils" ->
                rewriteOpenRootMethods(cn, Set.of("drain", "fill", "transfer", "transferWithItemEntity"));

            // 9. Storage-Addons-Suite
            case "de/maxhenkel/pipez/utils/WrappedGasStack" ->
                patchWrappedGasStack(cn);
            case "de/maxhenkel/pipez/GasFilter" ->
                patchGasFilter(cn);
            case "com/tom/storagemod/inventory/InventorySlot" ->
                patchInventorySlot(cn);
            case "com/jaquadro/minecraft/storagedrawers/util/ItemStackTagMatcher" ->
                patchItemStackTagMatcher(cn);

            // 10. StorageNetwork-Suite
            case "com/lothrazar/storagenetwork/block/cable/export/ContainerCableExportFilter",
                 "com/lothrazar/storagenetwork/block/cable/inputfilter/ContainerCableImportFilter",
                 "com/lothrazar/storagenetwork/block/collection/ContainerCollectionFilter" ->
                patchSsnFilterQuickMoveStack(cn);

            // 11. Sophisticated-Suite
            case "net/p3pp3rf1y/sophisticatedcore/compat/create/MountedStorageBase" -> {
                rewriteOpenRootMethods(cn, Set.of("insertItem", "extractItem"));
                wrapStackNotEmpty(cn, "insertItem", "(IL" + ITEM_STACK + ";Z)L" + ITEM_STACK + ";",
                    "oalgo$insertItemImpl", 1, ITEM_STACK, "ITEM_EMPTY");
            }
            case "net/p3pp3rf1y/sophisticatedcore/inventory/InventoryHandler" ->
                rewriteOpenRootMethods(cn, Set.of("insertItem"));
            case "net/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper" ->
                rewriteOpenRootMethods(cn, Set.of("moveItems"));

            // 12. Titanium-Suite
            case "com/buuz135/functionalstorage/util/StorageTransferUtil" ->
                rewriteOpenRootMethods(cn, Set.of("insert", "extract"));
            case "com/hrznstudio/titanium/component/inventory/InventoryComponent" ->
                rewriteOpenRootMethods(cn, Set.of("insertItem", "extractItem"));
            case "com/buuz135/industrial/utils/FluidUtils" ->
                rewriteOpenRootMethods(cn, Set.of("insert", "extract", "insertForced", "extractForced", "moveFromTank"));
            case "com/buuz135/industrial/worlddata/BackpackDataManager$BackpackItemHandler" ->
                rewriteOpenRootMethods(cn, Set.of("insertItem", "extractItem"));

            // 13. FluxNetworks
            case "sonar/fluxnetworks/common/device/TileFluxDevice" ->
                patchTileFluxDeviceOnChunkUnloaded(cn);

            // 14. ExtremeReactors-Suite
            case "it/zerono/mods/zerocore/lib/data/capability/BlockCapabilitySource" ->
                redirectCapCacheGet(cn, Set.of("getCapability"));
            case "it/zerono/mods/zerocore/base/multiblock/part/io/fluid/FluidPortHandlerForge" ->
                rewriteOpenRootMethods(cn, Set.of("inputFluid", "outputFluid"));
            case "it/zerono/mods/zerocore/base/multiblock/part/io/power/PowerPortHandlerForgeEnergy" ->
                rewriteOpenRootMethods(cn, Set.of("outputEnergy"));

            default -> throw new IllegalStateException("Unhandled class: " + cn.name + " in " + jarName);
        }
        addMarker(cn);
    }

    private static byte[] verifyAndWrite(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        // Full re-read check + BasicVerifier analysis on every method
        ClassNode check = new ClassNode(ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : check.methods) {
            try {
                analyzer.analyze(check.name, m);
            } catch (Exception ex) {
                StringWriter sw = new StringWriter();
                ex.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + check.name + "." + m.name + m.desc + ": " + ex.getMessage() + "\n" + sw, ex);
            }
        }
        return out;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) baos.write(buf, 0, n);
        return baos.toByteArray();
    }

    private static void rewriteJarAtomic(Path jarPath, Map<String, byte[]> replacements) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".xhbh.tmp");
        Files.deleteIfExists(tmp);
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                zout.setLevel(6);
                Set<String> seen = new LinkedHashSet<>();
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String name = ze.getName();
                    if (isSignatureEntry(name)) continue;
                    if (!seen.add(name)) throw new IOException("Duplicate entry in source jar: " + name);
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zin.getInputStream(ze));
                    ZipEntry outZe = new ZipEntry(name);
                    if (ze.getTime() > 0) outZe.setTime(ze.getTime());
                    if (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED) {
                        outZe.setMethod(ZipEntry.STORED);
                        outZe.setSize(data.length);
                        outZe.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        outZe.setCrc(crc.getValue());
                    } else {
                        outZe.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outZe);
                    if (!ze.isDirectory()) zout.write(data);
                    zout.closeEntry();
                }
            }
            // Retry atomic move on Windows
            IOException last = null;
            for (int i = 0; i < 8; i++) {
                try {
                    try {
                        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                    } catch (AtomicMoveNotSupportedException e) {
                        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                    }
                    last = null;
                    break;
                } catch (IOException e) {
                    last = e;
                    try { Thread.sleep(250); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); }
                }
            }
            if (last != null) throw last;
        } catch (Throwable t) {
            try { Files.deleteIfExists(tmp); } catch (IOException ignored) {}
            if (t instanceof IOException ioe) throw ioe;
            throw new IOException(t);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchXhbhTechLogistics <check|apply> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        int unpatchedTotal = 0;
        int patchedTotal = 0;
        int alreadyTotal = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            List<String> targets = JAR_TARGETS.get(jarName);
            if (targets == null) {
                System.err.println("ERROR: Unrecognized target jar: " + jarName);
                System.exit(2);
            }
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("ERROR: Jar not found: " + jarPath);
                System.exit(2);
            }

            Map<String, byte[]> replacements = new LinkedHashMap<>();
            int jarUnpatched = 0;
            int jarAlready = 0;

            try (ZipFile zf = new ZipFile(jarPath.toFile())) {
                for (String entry : targets) {
                    ZipEntry ze = zf.getEntry(entry);
                    if (ze == null) {
                        System.err.println("ERROR: Missing class " + entry + " in " + jarName);
                        System.exit(2);
                    }
                    byte[] raw = readAll(zf.getInputStream(ze));
                    ClassNode cn = new ClassNode(ASM9);
                    new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
                    if (hasMarker(cn)) {
                        jarAlready++;
                        continue;
                    }
                    jarUnpatched++;
                    if (apply) {
                        applyClassPatch(jarName, cn);
                        byte[] out = verifyAndWrite(cn);
                        replacements.put(entry, out);
                    }
                }
            }

            if (apply && !replacements.isEmpty()) {
                rewriteJarAtomic(jarPath, replacements);
                patchedTotal += replacements.size();
                System.out.println("APPLIED " + jarName + ": " + replacements.size() + " patched, " + jarAlready + " already ok");
            } else if (jarUnpatched > 0) {
                unpatchedTotal += jarUnpatched;
                System.out.println("UNPATCHED " + jarName + ": " + jarUnpatched + " pending, " + jarAlready + " already ok");
            } else {
                alreadyTotal += jarAlready;
                System.out.println("OK " + jarName + ": " + jarAlready + "/" + targets.size() + " classes patched");
            }
        }

        if (!apply) {
            System.out.println("CHECK_SUMMARY: unpatched=" + unpatchedTotal + " ok=" + alreadyTotal);
            System.exit(unpatchedTotal == 0 ? 0 : 1);
        } else {
            System.out.println("APPLY_SUMMARY: patched=" + patchedTotal + " already=" + alreadyTotal);
            System.exit(0);
        }
    }
}
"""


def resolve_targets(inputs: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand.resolve()
        elif p.is_file():
            if p.name not in TARGET_SET:
                raise ValueError(f"Unsupported JAR argument: {p.name}")
            found[p.name] = p.resolve()
        else:
            raise FileNotFoundError(f"Path does not exist: {p}")
    if not found:
        raise FileNotFoundError("No target tech/logistics JARs found in given paths.")
    return [found[name] for name in TARGET_JARS if name in found]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target JARs are patched (exit 0=ok, 1=unpatched).")
    mode.add_argument("--apply", action="store_true", help="Apply deterministic bytecode patches to target JARs.")
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit target JAR path(s).")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    args = parser.parse_args(argv)

    try:
        jars = resolve_targets(args.targets)
        javac_exe, java_exe = find_java_tools()
        asm_jars = find_asm_jars(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    cp_asm = os.pathsep.join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="xhbh_tech_log_") as td:
        tmp = Path(td)
        src = tmp / "PatchXhbhTechLogistics.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")

        comp = subprocess.run(
            [javac_exe, "-cp", cp_asm, "-d", str(tmp), str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            print("ERROR: Failed to compile PatchXhbhTechLogistics.java:\n" + comp.stdout, file=sys.stderr)
            return 2

        run_mode = "apply" if args.apply else "check"
        cmd = [java_exe, "-cp", f"{tmp}{os.pathsep}{cp_asm}", "PatchXhbhTechLogistics", run_mode, *(str(j) for j in jars)]
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if res.stdout:
            print(res.stdout, end="")

        if res.returncode == 0 and args.apply:
            for jar in jars:
                try:
                    verify_zip_integrity(jar)
                except Exception as exc:
                    print(f"ERROR: Post-patch ZIP integrity check failed for {jar.name}: {exc}", file=sys.stderr)
                    return 2

        return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
