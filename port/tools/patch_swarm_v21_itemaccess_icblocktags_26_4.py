#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher (Wave 1B-2) for 9 MC 26.4 / NeoForge 26.4 JARs:
1. Guard all 139 ItemAccess.forStack(ItemStack) call sites across 82 classes in 9 staged JARs
   against null/empty ItemStacks (prevents IllegalArgumentException("Expected stack to be non-empty.")).
2. Guard OritechEnergyItem.getStoredEnergy(ItemStack, ItemAccess) against null EnergyHandler
   returned on empty ItemStacks.
3. Fix Immersive Convergence ICBlockTags.resolvePalette(ListTag) to support BOTH MC 26.4
   ("id"/"properties") and legacy ("Name"/"Properties") BlockState NBT schemas.

Targets (all already in merged-suites-v4/ or missing-mods-staged/; zero modlist edits):
  --target ie       (ImmersiveEngineering-Suite-26.4.jar): 2 caller classes (5 sites) + ICBlockTags
  --target goety    (goety-3.2.3.jar):                     7 caller classes (7 sites)
  --target titanium (Titanium-Suite-26.4.jar):            14 caller classes (27 sites)
  --target tinkers  (Tinkers-Suite-26.4.jar):             10 caller classes (14 sites)
  --target oritech  (oritech-2.0.0-exp18.jar):            11 caller classes (26 sites) + OritechEnergyItem#getStoredEnergy
  --target mekanism (Mekanism-Suite-26.4.jar):            32 caller classes (43 sites, incl. CuriosHelper INDY)
  --target bg2      (buildinggadgets2-26.4.0.1.jar):       2 caller classes (9 sites)
  --target qol      (QoL-Bundle-26.4.jar):                 3 caller classes (7 sites)
  --target compact  (compactmachines-neoforge-7.0.89.jar): 1 caller class   (1 site; preserves #305/#308/#339)

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar ZIP_STORED,
and strict bytecode precondition guards returning exit code 2 on mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

IC_BLOCK_TAGS_REL = "com/immersiveconvergence/api/multiblock/ICBlockTags.class"
ORITECH_ENERGY_ITEM_REL = "rearth/oritech/item/tools/util/OritechEnergyItem.class"

TARGETS: dict[str, dict[str, object]] = {
    "ie": {
        "helper": "blusunrize/immersiveengineering/api/compat/transfer/OalgoEmptyItemAccess",
        "callers": (
            ("blusunrize/immersiveengineering/api/compat/transfer/FluidUtil.class", 3),
            ("blusunrize/immersiveengineering/api/compat/transfer/IECapabilities.class", 2),
        ),
        "extra_classes": (IC_BLOCK_TAGS_REL,),
    },
    "goety": {
        "helper": "com/Polarice3/Goety/utils/OalgoEmptyItemAccess",
        "callers": (
            ("com/Polarice3/Goety/common/items/handler/BrewBagItemHandler.class", 1),
            ("com/Polarice3/Goety/common/items/handler/EternalCauldronItemHandler.class", 1),
            ("com/Polarice3/Goety/common/items/handler/FocusBagItemHandler.class", 1),
            ("com/Polarice3/Goety/common/items/handler/SoulUsingItemHandler.class", 1),
            ("com/Polarice3/Goety/common/items/handler/WitchStaffItemHandler.class", 1),
            ("com/Polarice3/Goety/utils/GoetyNbtHelper.class", 1),
            ("com/Vivideru/Goety/common/items/magic/FocusBagBinding.class", 1),
        ),
        "extra_classes": (),
    },
    "titanium": {
        "helper": "com/hrznstudio/titanium/util/OalgoEmptyItemAccess",
        "callers": (
            ("com/buuz135/functionalstorage/client/FunctionalStorageClient.class", 2),
            ("com/buuz135/functionalstorage/client/item/DrawerSpecialRenderer.class", 2),
            ("com/buuz135/functionalstorage/inventory/item/FluidDrawerStackItemHandler.class", 1),
            ("com/buuz135/industrial/block/misc/tile/InfinityChargerTile.class", 2),
            ("com/buuz135/industrial/block/tool/tile/InfinityBackpackTile.class", 3),
            ("com/buuz135/industrial/item/ItemStraw.class", 1),
            ("com/buuz135/industrial/item/MeatFeederItem.class", 3),
            ("com/buuz135/industrial/item/infinity/ItemInfinity.class", 2),
            ("com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack.class", 3),
            ("com/buuz135/industrial/module/ModuleTool.class", 3),
            ("com/buuz135/industrial/utils/ItemStackUtils.class", 1),
            ("com/hrznstudio/titanium/client/screen/addon/TankScreenAddon.class", 1),
            ("com/hrznstudio/titanium/component/bundle/TankInteractionBundle.class", 2),
            ("com/hrznstudio/titanium/item/EnergyItem.class", 1),
        ),
        "extra_classes": (),
    },
    "tinkers": {
        "helper": "slimeknights/mantle/util/OalgoEmptyItemAccess",
        "callers": (
            ("slimeknights/mantle/loot/function/SetFluidLootFunction.class", 1),
            ("slimeknights/tconstruct/library/recipe/casting/container/ContainerFillingRecipe.class", 2),
            ("slimeknights/tconstruct/library/tools/capability/inventory/ToolInventoryCapability.class", 3),
            ("slimeknights/tconstruct/plugin/jei/util/TankHidingIngredientListener.class", 1),
            ("slimeknights/tconstruct/shared/command/subcommand/GenerateMeltingRecipesCommand$MeltingCache.class", 1),
            ("slimeknights/tconstruct/smeltery/block/entity/CastingTankBlockEntity.class", 1),
            ("slimeknights/tconstruct/smeltery/block/entity/tank/ProxyItemTank.class", 2),
            ("slimeknights/tconstruct/smeltery/item/TankItem.class", 1),
            ("slimeknights/tconstruct/smeltery/menu/HeatingStructureContainerMenu$BucketSlot.class", 1),
            ("slimeknights/tconstruct/tools/menu/ToolContainerMenu.class", 1),
        ),
        "extra_classes": (),
    },
    "oritech": {
        "helper": "rearth/oritech/util/OalgoEmptyItemAccess",
        "callers": (
            ("rearth/oritech/api/screen/data/FluidDisplayWidget.class", 2),
            ("rearth/oritech/block/behavior/EndericLaserEntityBehavior$1.class", 1),
            ("rearth/oritech/client/renderers/EndericRailgunRenderer.class", 1),
            ("rearth/oritech/item/tools/ElectricMaceItem.class", 2),
            ("rearth/oritech/item/tools/EndericRailgunItem.class", 3),
            ("rearth/oritech/item/tools/ResonatorItem.class", 2),
            ("rearth/oritech/item/tools/armor/BackstorageExoArmorItem.class", 3),
            ("rearth/oritech/item/tools/armor/BaseJetpackItem.class", 3),
            ("rearth/oritech/item/tools/harvesting/ChainsawItem.class", 4),
            ("rearth/oritech/item/tools/harvesting/DrillItem.class", 4),
            (ORITECH_ENERGY_ITEM_REL, 1),
        ),
        "extra_classes": (),
    },
    "mekanism": {
        "helper": "mekanism/common/util/OalgoEmptyItemAccess",
        "callers": (
            ("com/jerry/genextras/common/content/naquadah/NaquadahReactorMultiblockData.class", 2),
            ("com/jerry/mekextras/common/recipe/bin/ExtraBinExtractRecipe.class", 3),
            ("com/jerry/mekextras/common/recipe/bin/ExtraBinInsertRecipe.class", 4),
            ("com/matyrobbrt/mekanisticrouters/MekRouters.class", 1),
            ("com/matyrobbrt/mekanisticrouters/item/ChemicalRefillModule$Compiled.class", 1),
            ("com/matyrobbrt/mekanisticrouters/jei/MRJeiPlugin.class", 1),
            ("dev/tonimatas/mekanismcurios/networking/QuickTeleportActionPacket.class", 1),
            ("mekanism/client/gui/element/custom/module/ColorSelection.class", 1),
            ("mekanism/common/block/BlockPersonalStorage.class", 1),
            ("mekanism/common/command/GiveGearCommand.class", 1),
            ("mekanism/common/content/gear/ModuleDispenseBehavior.class", 1),
            ("mekanism/common/content/gear/mekatool/ModuleFarmingUnit.class", 1),
            ("mekanism/common/content/gear/mekatool/ModuleShearingUnit.class", 1),
            ("mekanism/common/entity/EntityRobit.class", 1),
            ("mekanism/common/integration/curios/impl/CuriosHelper.class", 1),
            ("mekanism/common/item/block/ItemBlockFluidTank.class", 1),
            ("mekanism/common/item/block/ItemBlockPersonalStorage.class", 1),
            ("mekanism/common/item/gear/ItemAtomicDisassembler.class", 2),
            ("mekanism/common/item/gear/ItemCanteen.class", 1),
            ("mekanism/common/item/gear/ItemElectricBow.class", 1),
            ("mekanism/common/item/gear/ItemFlamethrower.class", 1),
            ("mekanism/common/item/gear/ItemMekaSuitArmor.class", 2),
            ("mekanism/common/item/gear/ItemMekaTool.class", 3),
            ("mekanism/common/item/loot/PersonalStorageContentsLootFunction.class", 1),
            ("mekanism/common/network/to_server/PacketModeChangeCurios.class", 1),
            ("mekanism/common/recipe/bin/BinInsertRecipe.class", 1),
            ("mekanism/common/recipe/upgrade/MekanismShapedRecipe.class", 1),
            ("mekanism/common/util/InventoryUtils.class", 1),
            ("meranha/mekaweapons/MekaWeaponsUtils.class", 1),
            ("meranha/mekaweapons/items/ItemMekaBow.class", 2),
            ("meranha/mekaweapons/items/ItemMekaGun.class", 1),
            ("meranha/mekaweapons/items/ItemMekaTana.class", 1),
        ),
        "extra_classes": (),
    },
    "bg2": {
        "helper": "com/direwolf20/buildinggadgets2/util/OalgoEmptyItemAccess",
        "callers": (
            ("com/direwolf20/buildinggadgets2/common/items/BaseGadget.class", 4),
            ("com/direwolf20/buildinggadgets2/util/BuildingUtils.class", 5),
        ),
        "extra_classes": (),
    },
    "qol": {
        "helper": "mrbysco/constructionstick/basics/OalgoEmptyItemAccess",
        "callers": (
            ("mrbysco/constructionstick/containers/handlers/HandlerCapability.class", 3),
            ("mrbysco/constructionstick/items/stick/ItemStick.class", 2),
            ("mrbysco/constructionstick/items/stick/ItemStickBasic.class", 2),
        ),
        "extra_classes": (),
    },
    "compact": {
        "helper": "dev/compactmods/machines/util/OalgoEmptyItemAccess",
        "callers": (
            ("dev/compactmods/machines/room/upgrade/example/TreeCutterUpgradeComponent.class", 1),
        ),
        "extra_classes": (),
    },
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ItemAccessAndICBlockTagsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String IA_OWNER = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String IR_OWNER = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String TC_OWNER = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String ICAP_OWNER = "net/neoforged/neoforge/capabilities/ItemCapability";
    static final String EH_OWNER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    static final String IS_OWNER = "net/minecraft/world/item/ItemStack";
    static final String FOR_STACK_DESC = "(L" + IS_OWNER + ";)L" + IA_OWNER + ";";

    static final String LIST_TAG = "net/minecraft/nbt/ListTag";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String NBT_TAG = "net/minecraft/nbt/Tag";
    static final String IC_TAGS_OWNER = "com/immersiveconvergence/api/multiblock/ICBlockTags";
    static final String IC_TAGS_REL = IC_TAGS_OWNER + ".class";
    static final String ORITECH_EI_OWNER = "rearth/oritech/item/tools/util/OritechEnergyItem";
    static final String ORITECH_EI_REL = ORITECH_EI_OWNER + ".class";

    public static void main(String[] args) throws Exception {
        if (args.length != 6) {
            System.err.println("Usage: V21ItemAccessAndICBlockTagsPatcher <target> <check|apply> <helperOwner> <manifestFile> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        if (!checkOnly && !"apply".equals(args[1])) {
            System.err.println("PRECOND_FAIL: invalid mode " + args[1]);
            System.exit(RC_PRECOND_FAIL);
        }
        String helperOwner = args[2];
        Path manifestFile = Paths.get(args[3]);
        Path inDir = Paths.get(args[4]);
        Path outDir = Paths.get(args[5]);

        List<String> lines = Files.readAllLines(manifestFile);
        List<String> callerRels = new ArrayList<>();
        List<Integer> callerExpected = new ArrayList<>();
        for (String ln : lines) {
            String t = ln.trim();
            if (t.isEmpty()) continue;
            int sep = t.lastIndexOf(':');
            if (sep <= 0) {
                System.err.println("PRECOND_FAIL: bad manifest line " + t);
                System.exit(RC_PRECOND_FAIL);
            }
            callerRels.add(t.substring(0, sep));
            callerExpected.add(Integer.parseInt(t.substring(sep + 1)));
        }

        boolean needsPatch = false;

        int stHelper = patchHelperClass(inDir, outDir, checkOnly, helperOwner);
        if (stHelper == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);
        if (stHelper == RC_NEEDS_PATCH) needsPatch = true;

        int totalSites = 0;
        for (int i = 0; i < callerRels.size(); i++) {
            String rel = callerRels.get(i);
            int expected = callerExpected.get(i);
            totalSites += expected;
            int st = patchCallerClass(inDir, outDir, checkOnly, helperOwner, rel, expected, "oritech".equals(target) && ORITECH_EI_REL.equals(rel));
            if (st == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);
            if (st == RC_NEEDS_PATCH) needsPatch = true;
        }

        if ("ie".equals(target)) {
            int stIc = patchICBlockTags(inDir, outDir, checkOnly);
            if (stIc == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);
            if (stIc == RC_NEEDS_PATCH) needsPatch = true;
        }

        if (checkOnly) {
            if (!needsPatch) {
                System.out.println("CHECK_OK[" + target + "]: helper=" + helperOwner
                        + " callers=" + callerRels.size() + " sites=" + totalSites
                        + ("ie".equals(target) ? " + ICBlockTags" : "")
                        + ("oritech".equals(target) ? " + OritechEnergyItem.getStoredEnergy" : ""));
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH[" + target + "]");
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static ClassNode readClass(Path p, ClassReader[] crOut) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        if (crOut != null) crOut[0] = cr;
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = cr != null
                ? new ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
                : new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode firstRealInsn(MethodNode mn) {
        AbstractInsnNode cur = mn.instructions.getFirst();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static byte[] buildEmptyItemAccessBytes(String helperOwner) {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = helperOwner;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(IA_OWNER);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "INSTANCE", "L" + helperOwner + ";", null, null
        ));

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // static <clinit>()
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, helperOwner));
        clinit.instructions.add(new InsnNode(Opcodes.DUP));
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, helperOwner, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, helperOwner, "INSTANCE", "L" + helperOwner + ";"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        // public static ItemAccess forStack(ItemStack stack)
        MethodNode forStack = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "forStack", FOR_STACK_DESC, null, null
        );
        LabelNode lEmpty = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        forStack.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        forStack.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        forStack.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        forStack.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "isEmpty", "()Z", false));
        forStack.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        forStack.instructions.add(lEmpty);
        forStack.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        forStack.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, helperOwner, "INSTANCE", "L" + helperOwner + ";"));
        forStack.instructions.add(new InsnNode(Opcodes.ARETURN));
        forStack.instructions.add(lNonEmpty);
        forStack.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        forStack.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        forStack.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IA_OWNER, "forStack", FOR_STACK_DESC, true));
        forStack.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(forStack);

        // public ItemAccess oneByOne() -> this
        MethodNode oneByOne = new MethodNode(Opcodes.ACC_PUBLIC, "oneByOne", "()L" + IA_OWNER + ";", null, null);
        oneByOne.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        oneByOne.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(oneByOne);

        // public Object getCapability(ItemCapability) -> null
        MethodNode getCap = new MethodNode(
                Opcodes.ACC_PUBLIC, "getCapability",
                "(L" + ICAP_OWNER + ";)Ljava/lang/Object;", null, null
        );
        getCap.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        getCap.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getCap);

        // public ItemResource getResource() -> ItemResource.EMPTY
        MethodNode getRes = new MethodNode(Opcodes.ACC_PUBLIC, "getResource", "()L" + IR_OWNER + ";", null, null);
        getRes.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, IR_OWNER, "EMPTY", "L" + IR_OWNER + ";"));
        getRes.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getRes);

        // public int getAmount() -> 0
        MethodNode getAmt = new MethodNode(Opcodes.ACC_PUBLIC, "getAmount", "()I", null, null);
        getAmt.instructions.add(new InsnNode(Opcodes.ICONST_0));
        getAmt.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(getAmt);

        // public int insert/extract/exchange(ItemResource, int, TransactionContext) -> 0
        String txDesc = "(L" + IR_OWNER + ";IL" + TC_OWNER + ";)I";
        for (String mName : new String[]{"insert", "extract", "exchange"}) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, mName, txDesc, null, null);
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static int patchHelperClass(Path inDir, Path outDir, boolean checkOnly, String helperOwner) throws Exception {
        String rel = helperOwner + ".class";
        byte[] expected = buildEmptyItemAccessBytes(helperOwner);
        Path inPath = inDir.resolve(rel);
        if (Files.isRegularFile(inPath)) {
            byte[] existing = Files.readAllBytes(inPath);
            if (Arrays.equals(existing, expected)) {
                return RC_OK;
            }
            System.err.println("PRECOND_FAIL: existing helper class bytes mismatch for " + rel);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, expected);
        return RC_OK;
    }

    static int checkOrPatchOritechGetStoredEnergy(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + IS_OWNER + ";L" + IA_OWNER + ";)J";
        MethodNode mn = findMethod(cn, "getStoredEnergy", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing OritechEnergyItem.getStoredEnergy");
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode i0 = firstRealInsn(mn);
        AbstractInsnNode i1 = nextRealInsn(i0);
        AbstractInsnNode i2 = nextRealInsn(i1);
        AbstractInsnNode i3 = nextRealInsn(i2);
        AbstractInsnNode i4 = nextRealInsn(i3);
        AbstractInsnNode i5 = nextRealInsn(i4);
        AbstractInsnNode i6 = nextRealInsn(i5);
        AbstractInsnNode i7 = nextRealInsn(i6);
        AbstractInsnNode i8 = nextRealInsn(i7);

        String getEsDesc = "(L" + IS_OWNER + ";L" + IA_OWNER + ";)L" + EH_OWNER + ";";
        boolean headMatches = (i0 instanceof VarInsnNode && i0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) i0).var == 0)
                && (i1 instanceof VarInsnNode && i1.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) i1).var == 1)
                && (i2 instanceof VarInsnNode && i2.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) i2).var == 2)
                && (i3 instanceof MethodInsnNode && i3.getOpcode() == Opcodes.INVOKEINTERFACE
                    && ORITECH_EI_OWNER.equals(((MethodInsnNode) i3).owner)
                    && "getEnergyStorage".equals(((MethodInsnNode) i3).name)
                    && getEsDesc.equals(((MethodInsnNode) i3).desc));
        if (!headMatches) {
            System.err.println("PRECOND_FAIL: unexpected head in OritechEnergyItem.getStoredEnergy");
            return RC_PRECOND_FAIL;
        }

        // Check already patched
        boolean alreadyPatched = (i4 instanceof VarInsnNode && i4.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) i4).var == 3)
                && (i5 instanceof VarInsnNode && i5.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) i5).var == 3)
                && (i6 instanceof JumpInsnNode && i6.getOpcode() == Opcodes.IFNONNULL)
                && (i7 != null && i7.getOpcode() == Opcodes.LCONST_0)
                && (i8 != null && i8.getOpcode() == Opcodes.LRETURN);
        if (alreadyPatched) return RC_OK;

        // Check unpatched
        boolean unpatched = (i4 instanceof MethodInsnNode && i4.getOpcode() == Opcodes.INVOKEINTERFACE
                    && EH_OWNER.equals(((MethodInsnNode) i4).owner)
                    && "getAmountAsInt".equals(((MethodInsnNode) i4).name)
                    && "()I".equals(((MethodInsnNode) i4).desc))
                && (i5 != null && i5.getOpcode() == Opcodes.I2L)
                && (i6 != null && i6.getOpcode() == Opcodes.LRETURN)
                && (i7 == null);
        if (!unpatched) {
            System.err.println("PRECOND_FAIL: unexpected body in OritechEnergyItem.getStoredEnergy");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lNonNull = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ORITECH_EI_OWNER, "getEnergyStorage", getEsDesc, true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.LRETURN));
        mn.instructions.add(lNonNull);
        mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{EH_OWNER}, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EH_OWNER, "getAmountAsInt", "()I", true));
        mn.instructions.add(new InsnNode(Opcodes.I2L));
        mn.instructions.add(new InsnNode(Opcodes.LRETURN));
        return RC_OK;
    }

    static int patchCallerClass(
            Path inDir, Path outDir, boolean checkOnly,
            String helperOwner, String rel, int expected, boolean patchOritechGetStored
    ) throws Exception {
        Path inPath = inDir.resolve(rel);
        if (!Files.isRegularFile(inPath)) {
            System.err.println("PRECOND_FAIL: missing caller class " + rel);
            return RC_PRECOND_FAIL;
        }
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inPath, crBox);

        List<MethodInsnNode> origCalls = new ArrayList<>();
        List<MethodInsnNode> patchedCalls = new ArrayList<>();
        List<InvokeDynamicInsnNode> origIndys = new ArrayList<>();
        List<Integer> origIndyArgIdx = new ArrayList<>();
        int patchedIndyCount = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode) {
                    MethodInsnNode mi = (MethodInsnNode) insn;
                    if (IA_OWNER.equals(mi.owner) && "forStack".equals(mi.name) && FOR_STACK_DESC.equals(mi.desc)) {
                        origCalls.add(mi);
                    } else if (helperOwner.equals(mi.owner) && "forStack".equals(mi.name) && FOR_STACK_DESC.equals(mi.desc)) {
                        patchedCalls.add(mi);
                    }
                } else if (insn instanceof InvokeDynamicInsnNode) {
                    InvokeDynamicInsnNode indy = (InvokeDynamicInsnNode) insn;
                    if (indy.bsmArgs != null) {
                        for (int j = 0; j < indy.bsmArgs.length; j++) {
                            if (indy.bsmArgs[j] instanceof Handle) {
                                Handle h = (Handle) indy.bsmArgs[j];
                                if (h.getTag() == Opcodes.H_INVOKESTATIC
                                        && "forStack".equals(h.getName())
                                        && FOR_STACK_DESC.equals(h.getDesc())) {
                                    if (IA_OWNER.equals(h.getOwner())) {
                                        origIndys.add(indy);
                                        origIndyArgIdx.add(j);
                                    } else if (helperOwner.equals(h.getOwner())) {
                                        patchedIndyCount++;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        int origTotal = origCalls.size() + origIndys.size();
        int patchedTotal = patchedCalls.size() + patchedIndyCount;
        int callsState;
        if (origTotal == 0 && patchedTotal == expected) {
            callsState = RC_OK;
        } else if (origTotal == expected && patchedTotal == 0) {
            callsState = RC_NEEDS_PATCH;
        } else {
            System.err.println("PRECOND_FAIL: " + rel + " orig=" + origTotal
                    + " patched=" + patchedTotal + " expected=" + expected);
            return RC_PRECOND_FAIL;
        }

        int extraState = RC_OK;
        if (patchOritechGetStored) {
            extraState = checkOrPatchOritechGetStoredEnergy(cn, true);
            if (extraState == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        }

        if (callsState == RC_OK && extraState == RC_OK) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        for (MethodInsnNode mi : origCalls) {
            mi.owner = helperOwner;
            mi.name = "forStack";
            mi.itf = false;
        }
        for (int k = 0; k < origIndys.size(); k++) {
            InvokeDynamicInsnNode indy = origIndys.get(k);
            int idx = origIndyArgIdx.get(k);
            indy.bsmArgs[idx] = new Handle(Opcodes.H_INVOKESTATIC, helperOwner, "forStack", FOR_STACK_DESC, false);
        }
        if (patchOritechGetStored && extraState == RC_NEEDS_PATCH) {
            if (checkOrPatchOritechGetStoredEnergy(cn, false) != RC_OK) {
                return RC_PRECOND_FAIL;
            }
        }
        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    static int patchICBlockTags(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        Path inPath = inDir.resolve(IC_TAGS_REL);
        if (!Files.isRegularFile(inPath)) {
            System.err.println("PRECOND_FAIL: missing " + IC_TAGS_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inPath, crBox);
        MethodNode mn = findMethod(cn, "resolvePalette", "(L" + LIST_TAG + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing ICBlockTags.resolvePalette(ListTag)V");
            return RC_PRECOND_FAIL;
        }

        boolean hasTagId = false;
        boolean hasId = false;
        boolean hasName = false;
        boolean hasPropsLower = false;
        boolean hasPropsUpper = false;
        boolean hasContains = false;
        boolean hasMember = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode) {
                Object cst = ((LdcInsnNode) insn).cst;
                if ("immersiveconvergence:tag".equals(cst)) hasTagId = true;
                else if ("id".equals(cst)) hasId = true;
                else if ("Name".equals(cst)) hasName = true;
                else if ("properties".equals(cst)) hasPropsLower = true;
                else if ("Properties".equals(cst)) hasPropsUpper = true;
            } else if (insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (COMPOUND_TAG.equals(mi.owner) && "contains".equals(mi.name) && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                    hasContains = true;
                } else if (IC_TAGS_OWNER.equals(mi.owner) && "member".equals(mi.name) && "(Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                    hasMember = true;
                }
            }
        }

        if (hasTagId && hasId && hasName && hasPropsLower && hasPropsUpper && hasContains && hasMember) {
            return RC_OK;
        }
        if (!(hasTagId && !hasId && hasName && !hasPropsLower && hasPropsUpper && !hasContains && hasMember)) {
            System.err.println("PRECOND_FAIL: unexpected ICBlockTags.resolvePalette shape");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lLoop = new LabelNode();
        LabelNode lCheckLegacy = new LabelNode();
        LabelNode lMatched = new LabelNode();
        LabelNode lPropsLegacy = new LabelNode();
        LabelNode lHaveProps = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // int i = 0;
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));

        // while (i < palette.size())
        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 2, new Object[]{LIST_TAG, Opcodes.INTEGER}, 0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIST_TAG, "size", "()I", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));

        // CompoundTag entry = palette.getCompoundOrEmpty(i);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIST_TAG, "getCompoundOrEmpty", "(I)L" + COMPOUND_TAG + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Check MC 26.4 "id" key first
        mn.instructions.add(new LdcInsnNode("immersiveconvergence:tag"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("id"));
        mn.instructions.add(new LdcInsnNode(""));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCheckLegacy));
        mn.instructions.add(new LdcInsnNode("id"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMatched));

        // Fallback to legacy "Name" key
        mn.instructions.add(lCheckLegacy);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3, new Object[]{LIST_TAG, Opcodes.INTEGER, COMPOUND_TAG}, 0, new Object[0]
        ));
        mn.instructions.add(new LdcInsnNode("immersiveconvergence:tag"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("Name"));
        mn.instructions.add(new LdcInsnNode(""));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mn.instructions.add(new LdcInsnNode("Name"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Matched: resolve properties compound ("properties" first, else "Properties")
        mn.instructions.add(lMatched);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 4, new Object[]{LIST_TAG, Opcodes.INTEGER, COMPOUND_TAG, "java/lang/String"}, 0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("properties"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "contains", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPropsLegacy));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("properties"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + COMPOUND_TAG + ";", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lHaveProps));

        mn.instructions.add(lPropsLegacy);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new LdcInsnNode("Properties"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + COMPOUND_TAG + ";", false));

        mn.instructions.add(lHaveProps);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{COMPOUND_TAG}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // entry.putString(nameKey, member(props.getStringOr("tag", "")));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new LdcInsnNode("tag"));
        mn.instructions.add(new LdcInsnNode(""));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IC_TAGS_OWNER, "member", "(Ljava/lang/String;)Ljava/lang/String;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", false));

        // props.remove("tag");
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new LdcInsnNode("tag"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "remove", "(Ljava/lang/String;)L" + NBT_TAG + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lNext);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 2, new Object[]{LIST_TAG, Opcodes.INTEGER}, 0, new Object[0]
        ));
        mn.instructions.add(new IincInsnNode(1, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 2, new Object[]{LIST_TAG, Opcodes.INTEGER}, 0, new Object[0]
        ));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        writeClass(outDir, IC_TAGS_REL, crBox[0], cn);
        return RC_OK;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path("C:/oalgocraft/_build/gradle-9.4.1/lib"),
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21ItemAccessAndICBlockTagsPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Wave 1B-2: Guard ItemAccess.forStack(ItemStack) across 9 JARs + fix ICBlockTags.resolvePalette."
    )
    ap.add_argument("--target", required=True, choices=sorted(TARGETS.keys()), help="Target mod key")
    ap.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    spec = TARGETS[args.target]
    helper_owner: str = spec["helper"]  # type: ignore[assignment]
    helper_rel = f"{helper_owner}.class"
    callers: tuple[tuple[str, int], ...] = spec["callers"]  # type: ignore[assignment]
    extra_classes: tuple[str, ...] = spec["extra_classes"]  # type: ignore[assignment]

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix=f"v21_ia_{args.target}_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        manifest_file = work / "manifest.txt"
        manifest_file.write_text(
            "\n".join(f"{rel}:{cnt}" for rel, cnt in callers) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        required_classes = [rel for rel, _ in callers] + list(extra_classes)
        known_classes = set(required_classes) | {helper_rel}

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in required_classes:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel} in {src_jar.name}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            if helper_rel in names:
                dest = in_dir / helper_rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(helper_rel))

            for name in sorted(names):
                if not name.endswith(".class") or name in known_classes:
                    continue
                raw = zf.read(name)
                if b"net/neoforged/neoforge/transfer/access/ItemAccess" in raw and b"forStack" in raw:
                    sys.stderr.write(
                        f"PRECOND_FAIL: unexpected unpatched ItemAccess.forStack reference in {name}\n"
                    )
                    return 2

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [
                java_exe, "-cp", cp, "V21ItemAccessAndICBlockTagsPatcher",
                args.target, mode, helper_owner, str(manifest_file), str(in_dir), str(out_dir),
            ],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode
        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(
                f"PATCHED[{args.target}] {len(replacements)} classes -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(
                f"ALREADY_PATCHED[{args.target}] -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
