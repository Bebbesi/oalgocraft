#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Quark-Suite-26.4.jar (Wave 3 Slice 14).

Fixes 22 verified P0/P1/HIGH bugs across Quark, Zeta, and JEI integration:
  1. SlabToBlockExtension.setRecipe: replaces missing commons-compress `Lists.newArrayList()` with `new ArrayList<>()`.
  2. InventoryTransferHandler$Restock.transfer: closes simulation tx before `insertInHandler`, then commits extract
     in a fresh root tx (eliminates IllegalStateException nested root Transaction crash on every Restock click).
  3. MatrixEnchantingTableBlockEntity.preRemoveSideEffects: clears output preview slot 2 before `super.preRemoveSideEffects`.
  4. BackpackMenu.{saveCraftingInventory,quickMoveStack}: guards `instanceof InventoryMenu`, clears crafting slots
     after addItem/drop (stops CCE + full-inv dupe), guards 46..73 moveItemStackTo by `slots.size() >= 73`.
  5. HandleBackpackMessage.handle: calls `removed(player)` on BackpackMenu and checks `instanceof InventoryMenu`.
  6. RopeBlock.moveBlock: calls `world.removeBlockEntity(srcPos)` before `setBlockAndUpdate` (stops chest/furnace dupe).
  7. SeedPouchItem.{placeSeed,useOn}: checks `consumesAction()` instead of `== CONSUME` (stops infinite seeds/bonemeal)
     and uses `context.getClickedPos()` instead of `BlockPos.containing(getClickLocation())`.
  8. ShulkerPackingModule: uses `NonNullList.withSize(size, EMPTY)` + `set(i, stack)` instead of `create()` + `add(i, stack)`.
  9. ElytraDuplicationRecipe.getRemainingItems: sizes list to `inv.size()` (stops IOOBE) and preserves any `GLIDER` item.
 10. HarvestFarmlandMixin.harvestAndReplant: removes inverted `!` on `SimpleHarvestModule.staticEnabled`.
 11. OrePocketConfig.forEach: rolls fractional `clusterCount` into a local variable instead of mutating shared config.
 12. ChestSearchingModule$Client: fixes 0x00-alpha search text colors (`0xFFFF5555` / `0xFFFFFFFF`).
 13. AbstractEditBoxInputScreen: fixes 0x00-alpha VALID/INVALID colors and `< maxStringLength()` -> `<= maxStringLength()`.
 14. ChickenModelMixin.setupAnim: restores `rightLeg.visible = leftLeg.visible = true` before conditionally hiding.
 15. UtilityRecipesModule.worldTick: flips inverted `effectiveDragonBreath` branch so glass bottles are preserved.
 16. CustomEmoteIconResourcePack.getRootResource: streams `Quark.class.getResourceAsStream` instead of `Path.of(URI)`.
 17. SpiralSpireGenerator.makeSpike: guards `setBlock` with `WorldGenRegion.isWithinWriteZone`.
 18. HollowWoodBlock.getToolModifiedState: compares `itemAbility.name().equals("axe_strip")` and passes `itemAbility`
     directly instead of polluting `ItemAbility.actions`.
 19. CrateScreen.getPxPerScroll: returns `0.0F` when `fullyOccupiedRows() <= 0` instead of `Float.POSITIVE_INFINITY`.
 20. BasePipeBlock.useItemOn: caps stick-click BFS at 4096 blocks and checks `worldIn.isLoaded(pos)`.
 21. AccessorMerchantOffer: adds `@Mutable` on `quark$setRewardExp`.
 22. EmotesModule$Client: passes `gfx.mouseX(), gfx.mouseY()` to `NotButton.draw` and guards `onKeyInput` with
     `player != null && gui.screen() == null`.
 23. ExpandedItemInteractionsModule.tryAddToShulkerBox: blocks `!stack.getItem().canFitInsideContainerItems()`
     before fallback insert so shulker boxes cannot nest inside shulker boxes.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES),
explicit Opcodes.F_NEW frames, BasicVerifier, fixed timestamps, atomic replace.
"""
from __future__ import annotations

import argparse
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Quark-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "org/violetmoon/quark/integration/jei/SlabToBlockExtension.class",
    "org/violetmoon/quark/base/handler/InventoryTransferHandler$Restock.class",
    "org/violetmoon/quark/addons/oddities/block/be/MatrixEnchantingTableBlockEntity.class",
    "org/violetmoon/quark/addons/oddities/inventory/BackpackMenu.class",
    "org/violetmoon/quark/base/network/message/oddities/HandleBackpackMessage.class",
    "org/violetmoon/quark/content/building/block/RopeBlock.class",
    "org/violetmoon/quark/content/tools/item/SeedPouchItem.class",
    "org/violetmoon/quark/content/tweaks/module/ShulkerPackingModule.class",
    "org/violetmoon/quark/content/tweaks/recipe/ElytraDuplicationRecipe.class",
    "org/violetmoon/quark/mixin/mixins/HarvestFarmlandMixin.class",
    "org/violetmoon/zeta/config/type/OrePocketConfig.class",
    "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client.class",
    "org/violetmoon/zeta/client/config/screen/AbstractEditBoxInputScreen.class",
    "org/violetmoon/quark/mixin/mixins/client/variants/ChickenModelMixin.class",
    "org/violetmoon/quark/content/tweaks/module/UtilityRecipesModule.class",
    "org/violetmoon/quark/content/tweaks/client/emote/CustomEmoteIconResourcePack.class",
    "org/violetmoon/quark/content/world/gen/SpiralSpireGenerator.class",
    "org/violetmoon/quark/content/building/block/HollowWoodBlock.class",
    "org/violetmoon/quark/addons/oddities/client/screen/CrateScreen.class",
    "org/violetmoon/quark/addons/oddities/block/pipe/BasePipeBlock.class",
    "org/violetmoon/quark/mixin/mixins/accessor/AccessorMerchantOffer.class",
    "org/violetmoon/quark/content/tweaks/module/EmotesModule$Client.class",
    "org/violetmoon/quark/content/management/module/ExpandedItemInteractionsModule.class",
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchS14Quark {
    private static final String MARKER = "oalgo$S14";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] specs = {
            "org/violetmoon/quark/integration/jei/SlabToBlockExtension.class",
            "org/violetmoon/quark/base/handler/InventoryTransferHandler$Restock.class",
            "org/violetmoon/quark/addons/oddities/block/be/MatrixEnchantingTableBlockEntity.class",
            "org/violetmoon/quark/addons/oddities/inventory/BackpackMenu.class",
            "org/violetmoon/quark/base/network/message/oddities/HandleBackpackMessage.class",
            "org/violetmoon/quark/content/building/block/RopeBlock.class",
            "org/violetmoon/quark/content/tools/item/SeedPouchItem.class",
            "org/violetmoon/quark/content/tweaks/module/ShulkerPackingModule.class",
            "org/violetmoon/quark/content/tweaks/recipe/ElytraDuplicationRecipe.class",
            "org/violetmoon/quark/mixin/mixins/HarvestFarmlandMixin.class",
            "org/violetmoon/zeta/config/type/OrePocketConfig.class",
            "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client.class",
            "org/violetmoon/zeta/client/config/screen/AbstractEditBoxInputScreen.class",
            "org/violetmoon/quark/mixin/mixins/client/variants/ChickenModelMixin.class",
            "org/violetmoon/quark/content/tweaks/module/UtilityRecipesModule.class",
            "org/violetmoon/quark/content/tweaks/client/emote/CustomEmoteIconResourcePack.class",
            "org/violetmoon/quark/content/world/gen/SpiralSpireGenerator.class",
            "org/violetmoon/quark/content/building/block/HollowWoodBlock.class",
            "org/violetmoon/quark/addons/oddities/client/screen/CrateScreen.class",
            "org/violetmoon/quark/addons/oddities/block/pipe/BasePipeBlock.class",
            "org/violetmoon/quark/mixin/mixins/accessor/AccessorMerchantOffer.class",
            "org/violetmoon/quark/content/tweaks/module/EmotesModule$Client.class",
            "org/violetmoon/quark/content/management/module/ExpandedItemInteractionsModule.class",
        };

        int ok = 0, needs = 0, patched = 0;
        for (String rel : specs) {
            Path src = inDir.resolve(rel);
            if (!Files.exists(src)) throw new IllegalStateException("Missing class: " + rel);
            byte[] raw = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean marked = hasMarker(cn);
            boolean restockAbiFix = marked && needsRestockAbiFix(cn);
            if (marked && !restockAbiFix) {
                ok++;
                continue;
            }
            if (mode.equals("check")) {
                System.out.println((restockAbiFix ? "UNPATCHED_ABI " : "UNPATCHED_CLS ") + rel);
                needs++;
                continue;
            }
            if (restockAbiFix) {
                patchRestockAbi(cn);
            } else {
                applyTransform(rel, cn);
                addMarker(cn);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            ClassNode chk = new ClassNode();
            new ClassReader(out).accept(chk, ClassReader.EXPAND_FRAMES);
            verifyClass(chk);
            Path dst = outDir.resolve(rel);
            Files.createDirectories(dst.getParent());
            Files.write(dst, out);
            patched++;
        }
        System.out.println("SUMMARY mode=" + mode + " ok=" + ok + " needs=" + needs + " patched=" + patched);
        if (mode.equals("check") && needs > 0) System.exit(1);
    }

    private static boolean needsRestockAbiFix(ClassNode cn) {
        if (!cn.name.equals("org/violetmoon/quark/base/handler/InventoryTransferHandler$Restock")) return false;
        MethodNode mn = findMethod(cn, "transfer", "(Lorg/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESPECIAL
                    && m.owner.equals("org/violetmoon/quark/base/handler/InventoryTransferHandler$PlayerInvWrapper")
                    && m.name.equals("<init>")
                    && m.desc.equals("(Lnet/minecraft/world/entity/player/Inventory;)V")) {
                return true;
            }
        }
        return false;
    }

    private static void patchRestockAbi(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "transfer", "(Lorg/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate;)V");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESPECIAL
                    && m.owner.equals("org/violetmoon/quark/base/handler/InventoryTransferHandler$PlayerInvWrapper")
                    && m.name.equals("<init>")
                    && m.desc.equals("(Lnet/minecraft/world/entity/player/Inventory;)V")) {
                m.desc = "(Lnet/minecraft/world/Container;)V";
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 PlayerInvWrapper.<init>(Inventory) in Restock.transfer, got " + hits);
    }

    private static boolean hasMarker(ClassNode cn) {
        if (cn.name.endsWith("AccessorMerchantOffer")) {
            MethodNode mn = findMethod(cn, "quark$setRewardExp", "(Z)V");
            if (mn != null && mn.visibleAnnotations != null) {
                for (AnnotationNode an : mn.visibleAnnotations) {
                    if (an.desc.equals("Lorg/spongepowered/asm/mixin/Mutable;")) return true;
                }
            }
            return false;
        }
        for (FieldNode f : cn.fields) if (f.name.equals(MARKER)) return true;
        return false;
    }

    private static void addMarker(ClassNode cn) {
        // Mixin accessor interfaces cannot declare arbitrary fields
        if (cn.name.endsWith("AccessorMerchantOffer")) return;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Boolean.TRUE
        ));
    }

    private static void verifyClass(ClassNode cn) {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & Opcodes.ACC_ABSTRACT) != 0) continue;
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if ((name == null || mn.name.equals(name)) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return mn;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) n = n.getNext();
        return n;
    }

    private static void applyTransform(String rel, ClassNode cn) {
        switch (rel) {
            case "org/violetmoon/quark/integration/jei/SlabToBlockExtension.class" -> patchSlabToBlock(cn);
            case "org/violetmoon/quark/base/handler/InventoryTransferHandler$Restock.class" -> patchRestock(cn);
            case "org/violetmoon/quark/addons/oddities/block/be/MatrixEnchantingTableBlockEntity.class" -> patchMatrixBe(cn);
            case "org/violetmoon/quark/addons/oddities/inventory/BackpackMenu.class" -> patchBackpackMenu(cn);
            case "org/violetmoon/quark/base/network/message/oddities/HandleBackpackMessage.class" -> patchHandleBackpack(cn);
            case "org/violetmoon/quark/content/building/block/RopeBlock.class" -> patchRopeBlock(cn);
            case "org/violetmoon/quark/content/tools/item/SeedPouchItem.class" -> patchSeedPouch(cn);
            case "org/violetmoon/quark/content/tweaks/module/ShulkerPackingModule.class" -> patchShulkerPacking(cn);
            case "org/violetmoon/quark/content/tweaks/recipe/ElytraDuplicationRecipe.class" -> patchElytraDupe(cn);
            case "org/violetmoon/quark/mixin/mixins/HarvestFarmlandMixin.class" -> patchHarvestFarmland(cn);
            case "org/violetmoon/zeta/config/type/OrePocketConfig.class" -> patchOrePocket(cn);
            case "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client.class" -> patchChestSearching(cn);
            case "org/violetmoon/zeta/client/config/screen/AbstractEditBoxInputScreen.class" -> patchEditBoxScreen(cn);
            case "org/violetmoon/quark/mixin/mixins/client/variants/ChickenModelMixin.class" -> patchChickenModel(cn);
            case "org/violetmoon/quark/content/tweaks/module/UtilityRecipesModule.class" -> patchUtilityRecipes(cn);
            case "org/violetmoon/quark/content/tweaks/client/emote/CustomEmoteIconResourcePack.class" -> patchEmotePack(cn);
            case "org/violetmoon/quark/content/world/gen/SpiralSpireGenerator.class" -> patchSpiralSpire(cn);
            case "org/violetmoon/quark/content/building/block/HollowWoodBlock.class" -> patchHollowWood(cn);
            case "org/violetmoon/quark/addons/oddities/client/screen/CrateScreen.class" -> patchCrateScreen(cn);
            case "org/violetmoon/quark/addons/oddities/block/pipe/BasePipeBlock.class" -> patchBasePipe(cn);
            case "org/violetmoon/quark/mixin/mixins/accessor/AccessorMerchantOffer.class" -> patchAccessorMerchantOffer(cn);
            case "org/violetmoon/quark/content/tweaks/module/EmotesModule$Client.class" -> patchEmotesClient(cn);
            case "org/violetmoon/quark/content/management/module/ExpandedItemInteractionsModule.class" -> patchExpandedInteractions(cn);
            default -> throw new IllegalStateException("Unhandled class: " + rel);
        }
    }

    // 1. SlabToBlockExtension: commons-compress Lists.newArrayList() -> new ArrayList<>()
    private static void patchSlabToBlock(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "setRecipe", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("org/apache/commons/compress/utils/Lists") && m.name.equals("newArrayList")) {
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                mn.instructions.insertBefore(n, rep);
                mn.instructions.remove(n);
                hits++;
            }
        }
        if (hits != 3) throw new IllegalStateException("Expected 3 Lists.newArrayList in SlabToBlockExtension, got " + hits);
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    // 2. InventoryTransferHandler$Restock.transfer: simulate extract first, close tx, then insert, then commit real extract
    private static void patchRestock(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "transfer", "(Lorg/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate;)V");
        String self = cn.name;
        String rh = "net/neoforged/neoforge/transfer/ResourceHandler";
        String rhD = "L" + rh + ";";
        String ir = "net/neoforged/neoforge/transfer/item/ItemResource";
        String tx = "net/neoforged/neoforge/transfer/transaction/Transaction";
        String txD = "L" + tx + ";";
        String is = "net/minecraft/world/item/ItemStack";
        String isD = "L" + is + ";";
        String predD = "Lorg/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate;";

        // Add helper: oalgo$simulateExtract(ResourceHandler, int, ItemResource, int) -> int
        MethodNode sim = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$simulateExtract",
            "(" + rhD + "IL" + ir + ";I)I", null, null);
        InsnList si = sim.instructions;
        LabelNode st = new LabelNode(), se = new LabelNode(), sc = new LabelNode(), sEnd = new LabelNode(), sSup = new LabelNode();
        sim.tryCatchBlocks.add(new TryCatchBlockNode(st, se, sc, null));
        sim.tryCatchBlocks.add(new TryCatchBlockNode(sEnd, sSup, sSup, null));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, tx, "openRoot", "()" + txD, false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 4));
        si.add(st);
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ILOAD, 1));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new VarInsnNode(Opcodes.ILOAD, 3));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "extract", "(ILnet/neoforged/neoforge/transfer/resource/Resource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true));
        si.add(new VarInsnNode(Opcodes.ISTORE, 5));
        si.add(se);
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
        si.add(new VarInsnNode(Opcodes.ILOAD, 5));
        si.add(new InsnNode(Opcodes.IRETURN));
        si.add(sc);
        si.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx}, 1, new Object[]{"java/lang/Throwable"}));
        si.add(new VarInsnNode(Opcodes.ASTORE, 6));
        si.add(sEnd);
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
        LabelNode sThrow = new LabelNode();
        si.add(new JumpInsnNode(Opcodes.GOTO, sThrow));
        si.add(sSup);
        si.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx, Opcodes.TOP, "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
        si.add(new VarInsnNode(Opcodes.ASTORE, 7));
        si.add(new VarInsnNode(Opcodes.ALOAD, 6));
        si.add(new VarInsnNode(Opcodes.ALOAD, 7));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        si.add(sThrow);
        si.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx, Opcodes.TOP, "java/lang/Throwable"}, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ALOAD, 6));
        si.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(sim);

        // Add helper: oalgo$commitExtract(ResourceHandler, int, ItemResource, int) -> void
        MethodNode com = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$commitExtract",
            "(" + rhD + "IL" + ir + ";I)V", null, null);
        InsnList ci = com.instructions;
        LabelNode ct = new LabelNode(), ce = new LabelNode(), cc = new LabelNode(), cEnd = new LabelNode(), cSup = new LabelNode();
        com.tryCatchBlocks.add(new TryCatchBlockNode(ct, ce, cc, null));
        com.tryCatchBlocks.add(new TryCatchBlockNode(cEnd, cSup, cSup, null));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, tx, "openRoot", "()" + txD, false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ci.add(ct);
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "extract", "(ILnet/neoforged/neoforge/transfer/resource/Resource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 3));
        LabelNode cSkip = new LabelNode();
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPNE, cSkip));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "commit", "()V", false));
        ci.add(cSkip);
        ci.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx}, 0, new Object[]{}));
        ci.add(ce);
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
        ci.add(new InsnNode(Opcodes.RETURN));
        ci.add(cc);
        ci.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx}, 1, new Object[]{"java/lang/Throwable"}));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ci.add(cEnd);
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
        LabelNode cThrow = new LabelNode();
        ci.add(new JumpInsnNode(Opcodes.GOTO, cThrow));
        ci.add(cSup);
        ci.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx, "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        ci.add(cThrow);
        ci.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{rh, Opcodes.INTEGER, ir, Opcodes.INTEGER, tx, "java/lang/Throwable"}, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(com);

        // Rewrite transfer() cleanly
        clearBody(mn);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "itemHandlers", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/apache/commons/lang3/tuple/Pair"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/apache/commons/lang3/tuple/Pair", "getLeft", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, rh));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "org/violetmoon/quark/base/handler/InventoryTransferHandler$PlayerInvWrapper"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "player", "Lnet/minecraft/world/entity/player/Player;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/violetmoon/quark/base/handler/InventoryTransferHandler$PlayerInvWrapper", "<init>", "(Lnet/minecraft/world/Container;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{self, "org/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate", rh, rh, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLT, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ir));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "getAmountAsInt", "(I)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFLE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$simulateExtract", sim.desc, false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "toStack", "(I)" + isD, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, self, "insertInHandler", "(" + rhD + isD + predD + ")" + isD, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, is, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFLE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$commitExtract", com.desc, false));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{self, "org/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate", rh, rh, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(4, -1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{self, "org/violetmoon/quark/base/handler/InventoryTransferHandler$TransferPredicate", rh, rh, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // 3. MatrixEnchantingTableBlockEntity.preRemoveSideEffects: clear output preview slot 2 before super
    private static void patchMatrixBe(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "preRemoveSideEffects", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESPECIAL && m.name.equals("preRemoveSideEffects")) {
                AbstractInsnNode recv = n.getPrevious().getPrevious().getPrevious();
                InsnList clr = new InsnList();
                clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                clr.add(new InsnNode(Opcodes.ICONST_2));
                clr.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                clr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setItem", "(ILnet/minecraft/world/item/ItemStack;)V", false));
                mn.instructions.insertBefore(recv, clr);
                hits++;
                break;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 super.preRemoveSideEffects in MatrixEnchantingTableBlockEntity, got " + hits);
    }

    // 4. BackpackMenu: guard saveCraftingInventory + clear crafting slots; guard 46..73 moveItemStackTo by slots.size() >= 73
    private static void patchBackpackMenu(ClassNode cn) {
        MethodNode save = reqMethod(cn, "saveCraftingInventory", "(Lnet/minecraft/world/entity/player/Player;)V");
        clearBody(save);
        InsnList si = save.instructions;
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lSkip = new LabelNode(), lDrop = new LabelNode();
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        si.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/inventory/InventoryMenu"));
        si.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        si.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/inventory/InventoryMenu"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/InventoryMenu", "getCraftSlots", "()Lnet/minecraft/world/inventory/CraftingContainer;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 1));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new VarInsnNode(Opcodes.ISTORE, 2));
        si.add(lLoop);
        si.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/inventory/CraftingContainer", Opcodes.INTEGER}, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ILOAD, 2));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/inventory/CraftingContainer", "getContainerSize", "()I", true));
        si.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new VarInsnNode(Opcodes.ILOAD, 2));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/inventory/CraftingContainer", "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        si.add(new VarInsnNode(Opcodes.ASTORE, 3));
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        si.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new VarInsnNode(Opcodes.ILOAD, 2));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/inventory/CraftingContainer", "setItem", "(ILnet/minecraft/world/item/ItemStack;)V", true));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "addItem", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        si.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        si.add(lDrop);
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/util/Prediction", "SERVER_ONLY", "Lnet/minecraft/util/Prediction;"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "drop", "(Lnet/minecraft/world/item/ItemStack;ZLnet/minecraft/util/Prediction;)Lnet/minecraft/world/entity/item/ItemEntity;", false));
        si.add(new InsnNode(Opcodes.POP));
        si.add(lSkip);
        si.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/inventory/CraftingContainer", Opcodes.INTEGER}, 0, new Object[]{}));
        si.add(new IincInsnNode(2, 1));
        si.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        si.add(lRet);
        si.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        si.add(new InsnNode(Opcodes.RETURN));

        // Guard moveItemStackTo end index > slots.size() directly in BackpackMenu.moveItemStackTo!
        MethodNode mv = reqMethod(cn, "moveItemStackTo", "(Lnet/minecraft/world/item/ItemStack;IIZ)Z");
        InsnList guard = new InsnList();
        LabelNode lOk = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 3));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lnet/minecraft/core/NonNullList;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lOk));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lOk);
        guard.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mv.instructions.insert(guard);
    }

    // 5. HandleBackpackMessage.handle: call removed(player) when closing BackpackMenu
    private static void patchHandleBackpack(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "handle", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.endsWith("BackpackMenu") && m.name.equals("saveCraftingInventory")) {
                mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$closeAndSave", "(Lnet/minecraft/world/entity/player/Player;)V", false));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 saveCraftingInventory call in HandleBackpackMessage, got " + hits);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$closeAndSave", "(Lnet/minecraft/world/entity/player/Player;)V", null, null);
        InsnList il = h.instructions;
        LabelNode lNotBp = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/violetmoon/quark/addons/oddities/inventory/BackpackMenu", "saveCraftingInventory", "(Lnet/minecraft/world/entity/player/Player;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "org/violetmoon/quark/addons/oddities/inventory/BackpackMenu"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotBp));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/AbstractContainerMenu", "removed", "(Lnet/minecraft/world/entity/player/Player;)V", false));
        il.add(lNotBp);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
    }

    // 6. RopeBlock.moveBlock: removeBlockEntity(srcPos) before setBlockAndUpdate(srcPos, ...)
    private static void patchRopeBlock(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "moveBlock", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setBlockAndUpdate")) {
                // moveBlock(Level world=1, BlockPos srcPos=2, BlockPos dstPos=3) is an instance method
                InsnList rem = new InsnList();
                rem.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rem.add(new VarInsnNode(Opcodes.ALOAD, 2));
                rem.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "removeBlockEntity", "(Lnet/minecraft/core/BlockPos;)V", false));
                // Walk back past FluidState.createLegacyBlock() and srcPos to `aload_1` (world)
                AbstractInsnNode cur = n.getPrevious();
                while (cur != null && !(cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
                    cur = cur.getPrevious();
                }
                if (cur == null) throw new IllegalStateException("Could not find world load (ALOAD 1) before setBlockAndUpdate in RopeBlock");
                mn.instructions.insertBefore(cur, rem);
                hits++;
                break;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 first setBlockAndUpdate in RopeBlock.moveBlock, got " + hits);
    }

    // 7. SeedPouchItem: placeSeed uses consumesAction(); useOn uses getClickedPos()
    private static void patchSeedPouch(ClassNode cn) {
        MethodNode ps = reqMethod(cn, "placeSeed", null);
        int ph = 0;
        for (AbstractInsnNode n : ps.instructions.toArray()) {
            if (n instanceof FieldInsnNode f && f.owner.equals("net/minecraft/world/InteractionResult") && f.name.equals("CONSUME")) {
                AbstractInsnNode j = nextReal(n.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    mnRemove(ps, n);
                    MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/InteractionResult", "consumesAction", "()Z", true);
                    ps.instructions.insertBefore(ji, call);
                    ji.setOpcode(Opcodes.IFEQ);
                    ph++;
                }
            }
        }
        if (ph != 1) throw new IllegalStateException("Expected 1 InteractionResult.CONSUME in SeedPouchItem.placeSeed, got " + ph);

        int uh = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("lambda$useOn") || m.name.equals("useOn")) {
                for (AbstractInsnNode n : m.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("getClickLocation")) {
                        AbstractInsnNode nx = nextReal(n.getNext());
                        if (nx instanceof MethodInsnNode mi2 && mi2.name.equals("containing")) {
                            m.instructions.remove(mi2);
                            m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mi.owner, "getClickedPos", "()Lnet/minecraft/core/BlockPos;", false));
                            uh++;
                        }
                    }
                }
            }
        }
        if (uh != 1) throw new IllegalStateException("Expected 1 BlockPos.containing(getClickLocation()) in SeedPouchItem, got " + uh);
    }

    private static void mnRemove(MethodNode mn, AbstractInsnNode n) {
        mn.instructions.remove(n);
    }

    // 8. ShulkerPackingModule: NonNullList.create() + add(i, stack) -> withSize(container.getContainerSize(), EMPTY) + set(i, stack)
    private static void patchShulkerPacking(ClassNode cn) {
        int hitsCreate = 0, hitsAdd = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/NonNullList") && m.name.equals("create") && m.desc.equals("()Lnet/minecraft/core/NonNullList;")) {
                    // Load container var from next loop's getContainerSize call
                    int contVar = -1;
                    for (AbstractInsnNode scan = n; scan != null; scan = scan.getNext()) {
                        if (scan instanceof MethodInsnNode sm && sm.name.equals("getContainerSize")) {
                            if (scan.getPrevious() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                                contVar = vi.var;
                                break;
                            }
                        }
                    }
                    if (contVar < 0) throw new IllegalStateException("Could not find container var in ShulkerPackingModule");
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, contVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/Container", "getContainerSize", "()I", true));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                    mn.instructions.insertBefore(n, rep);
                    mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/NonNullList", "withSize", "(ILjava/lang/Object;)Lnet/minecraft/core/NonNullList;", false));
                    hitsCreate++;
                } else if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/NonNullList") && m.name.equals("add") && m.desc.equals("(ILjava/lang/Object;)V")) {
                    MethodInsnNode setCall = new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false);
                    mn.instructions.set(m, setCall);
                    mn.instructions.insert(setCall, new InsnNode(Opcodes.POP));
                    hitsAdd++;
                }
            }
        }
        if (hitsCreate != 1 || hitsAdd != 1) throw new IllegalStateException("ShulkerPackingModule unexpected: create=" + hitsCreate + " add=" + hitsAdd);
    }

    // 9. ElytraDuplicationRecipe.getRemainingItems: ingredientCount()->size(), == Items.ELYTRA -> has(DataComponents.GLIDER)
    private static void patchElytraDupe(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getRemainingItems", null);
        int sz = 0, gl = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("ingredientCount")) {
                m.name = "size";
                sz++;
            } else if (n instanceof FieldInsnNode f && f.owner.equals("net/minecraft/world/item/Items") && f.name.equals("ELYTRA")) {
                AbstractInsnNode prev = n.getPrevious();
                AbstractInsnNode j = nextReal(n.getNext());
                if (prev instanceof MethodInsnNode pm && pm.name.equals("getItem") && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    mn.instructions.remove(pm);
                    mn.instructions.remove(n);
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "GLIDER", "Lnet/minecraft/core/component/DataComponentType;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
                    mn.instructions.insertBefore(ji, rep);
                    ji.setOpcode(Opcodes.IFEQ);
                    gl++;
                }
            }
        }
        if (sz != 1 || gl != 1) throw new IllegalStateException("ElytraDuplicationRecipe unexpected: sz=" + sz + " gl=" + gl);
    }

    // 10. HarvestFarmlandMixin.harvestAndReplant: remove `!` on SimpleHarvestModule.staticEnabled
    private static void patchHarvestFarmland(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "harvestAndReplant", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode f && f.owner.endsWith("SimpleHarvestModule") && f.name.equals("staticEnabled")) {
                AbstractInsnNode j = nextReal(n.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    ji.setOpcode(Opcodes.IFEQ);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 inverted staticEnabled in HarvestFarmlandMixin, got " + hits);
    }

    // 11. OrePocketConfig.forEach: keep rolled clusterCount in local var 4 instead of mutating this.clusterCount
    private static void patchOrePocket(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "forEach", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;Ljava/util/function/Consumer;)V");
        clearBody(mn);
        InsnList il = mn.instructions;
        LabelNode lRollDone = new LabelNode(), lLoop = new LabelNode(), lEnd = new LabelNode(), lZero = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "clusterCount", "D"));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lRollDone));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRollDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextDouble", "()D", true));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lZero));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRollDone));
        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "java/util/function/Consumer", Opcodes.DOUBLE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4));
        il.add(lRollDone);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "java/util/function/Consumer", Opcodes.DOUBLE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "java/util/function/Consumer", Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getRandomHeight", "(Lnet/minecraft/util/RandomSource;)I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "java/util/function/Consumer", Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // 12. ChestSearchingModule$Client: fix 0x00 alpha on setTextColor(16733525 / 16777215)
    private static void patchChestSearching(ClassNode cn) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) {
                    if (iv == 16733525 || iv == 16777215) {
                        AbstractInsnNode nx = nextReal(n.getNext());
                        if (nx instanceof MethodInsnNode m && m.name.equals("setTextColor")) {
                            ldc.cst = iv | 0xFF000000;
                            hits++;
                        }
                    }
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("Expected 2 setTextColor LDCs in ChestSearchingModule$Client, got " + hits);
    }

    // 13. AbstractEditBoxInputScreen: fix 0x00 alpha colors and `< maxStringLength()` -> `<= maxStringLength()`
    private static void patchEditBoxScreen(ClassNode cn) {
        int col = 0, cmp = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) {
                    if (iv == 14737632 || iv == 14496546) {
                        ldc.cst = iv | 0xFF000000;
                        col++;
                    }
                } else if (mn.name.equals("onEdit") && n instanceof MethodInsnNode m && m.name.equals("maxStringLength")) {
                    AbstractInsnNode j = nextReal(n.getNext());
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                        ji.setOpcode(Opcodes.IF_ICMPGT);
                        cmp++;
                    }
                }
            }
        }
        if (col != 2 || cmp != 1) throw new IllegalStateException("AbstractEditBoxInputScreen unexpected: col=" + col + " cmp=" + cmp);
    }

    // 14. ChickenModelMixin.setupAnim: reset rightLeg/leftLeg visible=true at HEAD
    private static void patchChickenModel(ClassNode cn) {
        MethodNode mn = reqMethod(cn, null, "(Lnet/minecraft/client/renderer/entity/state/ChickenRenderState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        InsnList rst = new InsnList();
        rst.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rst.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "rightLeg", "Lnet/minecraft/client/model/geom/ModelPart;"));
        rst.add(new InsnNode(Opcodes.ICONST_1));
        rst.add(new FieldInsnNode(Opcodes.PUTFIELD, "net/minecraft/client/model/geom/ModelPart", "visible", "Z"));
        rst.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rst.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "leftLeg", "Lnet/minecraft/client/model/geom/ModelPart;"));
        rst.add(new InsnNode(Opcodes.ICONST_1));
        rst.add(new FieldInsnNode(Opcodes.PUTFIELD, "net/minecraft/client/model/geom/ModelPart", "visible", "Z"));
        mn.instructions.insert(rst);
    }

    // 15. UtilityRecipesModule.worldTick: flip inverted effectiveDragonBreath jump
    private static void patchUtilityRecipes(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "worldTick", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode f && f.name.equals("effectiveDragonBreath")) {
                AbstractInsnNode j = nextReal(n.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ji.setOpcode(Opcodes.IFNE);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 effectiveDragonBreath jump in UtilityRecipesModule, got " + hits);
    }

    // 16. CustomEmoteIconResourcePack.getRootResource: stream getResourceAsStream instead of Path.of(URI)
    private static void patchEmotePack(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getRootResource", "([Ljava/lang/String;)Lnet/minecraft/server/packs/resources/IoSupplier;");
        clearBody(mn);
        InsnList il = mn.instructions;
        LabelNode lCheckPng = new LabelNode(), lNull = new LabelNode(), lFound = new LabelNode();
        il.add(new LdcInsnNode("/"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "join", "(Ljava/lang/CharSequence;[Ljava/lang/CharSequence;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("pack.mcmeta"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckPng));
        il.add(new LdcInsnNode("/proxypack.mcmeta"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFound));
        il.add(lCheckPng);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "[Ljava/lang/String;", "java/lang/String"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("pack.png"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
        il.add(new LdcInsnNode("/proxypack.png"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lFound);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "[Ljava/lang/String;", "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        il.add(new LdcInsnNode(Type.getType("Lorg/violetmoon/quark/base/Quark;")));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getResource", "(Ljava/lang/String;)Ljava/net/URL;", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
        Handle impl = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$openResource", "(Ljava/lang/String;)Ljava/io/InputStream;", false);
        il.add(new InvokeDynamicInsnNode("get", "(Ljava/lang/String;)Lnet/minecraft/server/packs/resources/IoSupplier;", bsm,
            Type.getType("()Ljava/lang/Object;"), impl, Type.getType("()Ljava/io/InputStream;")));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "[Ljava/lang/String;", "java/lang/String"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$openResource", "(Ljava/lang/String;)Ljava/io/InputStream;", null, new String[]{"java/io/IOException"});
        InsnList hi = helper.instructions;
        LabelNode hOk = new LabelNode();
        hi.add(new LdcInsnNode(Type.getType("Lorg/violetmoon/quark/base/Quark;")));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getResourceAsStream", "(Ljava/lang/String;)Ljava/io/InputStream;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, hOk));
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/io/FileNotFoundException"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/io/FileNotFoundException", "<init>", "(Ljava/lang/String;)V", false));
        hi.add(new InsnNode(Opcodes.ATHROW));
        hi.add(hOk);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", "java/io/InputStream"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
    }

    // 17. SpiralSpireGenerator.makeSpike: guard setBlock via WorldGenRegion.isWithinWriteZone
    private static void patchSpiralSpire(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "makeSpike", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setBlock")) {
                mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeSetBlock",
                    "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
                hits++;
            }
        }
        if (hits < 1) throw new IllegalStateException("Expected setBlock calls in SpiralSpireGenerator.makeSpike");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeSetBlock",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", null, null);
        InsnList il = h.instructions;
        LabelNode lDo = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDo));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "isWithinWriteZone", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDo));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lDo);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/level/WorldGenLevel", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "setBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
    }

    // 18. HollowWoodBlock.getToolModifiedState: String.valueOf(itemAbility) -> itemAbility.name(), drop ItemAbility.get(...)
    private static void patchHollowWood(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getToolModifiedState", null);
        int h1 = 0, h2 = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/lang/String") && m.name.equals("valueOf") && m.desc.equals("(Ljava/lang/Object;)Ljava/lang/String;")) {
                mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ItemAbility", "name", "()Ljava/lang/String;", false));
                h1++;
            } else if (n instanceof MethodInsnNode m && m.owner.equals("net/neoforged/neoforge/common/ItemAbility") && m.name.equals("get")) {
                // preceding was aload 3 + invokevirtual name(); remove name() and get()
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof MethodInsnNode pm && pm.name.equals("name")) {
                    mn.instructions.remove(pm);
                    mn.instructions.remove(n);
                    h2++;
                }
            }
        }
        if (h1 != 2 || h2 != 1) throw new IllegalStateException("HollowWoodBlock unexpected: h1=" + h1 + " h2=" + h2);
    }

    // 19. CrateScreen.getPxPerScroll: guard rows <= 0 -> return 0.0F
    private static void patchCrateScreen(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getPxPerScroll", "()F");
        clearBody(mn);
        InsnList il = mn.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "fullyOccupiedRows", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new LdcInsnNode(95.0F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.FRETURN));
    }

    // 20. BasePipeBlock.useItemOn: guard stick-click BFS with isLoaded and visited cap 4096
    private static void patchBasePipe(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "useItemOn", null);
        // Replace `worldIn.getBlockState(blockpos1)` inside the BFS neighbor loop with oalgo$pipeStateIfLoaded(worldIn, blockpos1, visited, next)
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/level/Level") && m.name.equals("getBlockState")) {
                // Only first getBlockState is the neighbor lookup inside `for (Direction)`
                mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$stateIfLoaded",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                hits++;
                break;
            }
        }
        // Also cap `set2.add(blockpos1)` by checking `set.size() < 4096`
        int adds = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/util/Set") && m.name.equals("add")) {
                // Only second Set.add is inside `if (blockstate.getBlock() == this ...)` (first is set1.add(pos), second is set2.add(blockpos1))
                adds++;
                if (adds == 2) {
                    mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$cappedAdd",
                        "(Ljava/util/Set;Ljava/lang/Object;)Z", false));
                    break;
                }
            }
        }
        if (hits != 1 || adds < 2) throw new IllegalStateException("BasePipeBlock unexpected: hits=" + hits + " adds=" + adds);
        MethodNode sLoaded = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$stateIfLoaded",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
        InsnList li = sLoaded.instructions;
        LabelNode lOk = new LabelNode();
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new VarInsnNode(Opcodes.ALOAD, 1));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        li.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        li.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        li.add(new InsnNode(Opcodes.ARETURN));
        li.add(lOk);
        li.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new VarInsnNode(Opcodes.ALOAD, 1));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        li.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(sLoaded);

        MethodNode cap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cappedAdd",
            "(Ljava/util/Set;Ljava/lang/Object;)Z", null, null);
        InsnList ci = cap.instructions;
        LabelNode cOk = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        ci.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPLT, cOk));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new InsnNode(Opcodes.IRETURN));
        ci.add(cOk);
        ci.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/Set", "java/lang/Object"}, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        ci.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(cap);
    }

    // 21. AccessorMerchantOffer: add @Mutable to quark$setRewardExp
    private static void patchAccessorMerchantOffer(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "quark$setRewardExp", "(Z)V");
        if (mn.visibleAnnotations == null) mn.visibleAnnotations = new ArrayList<>();
        mn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Mutable;"));
    }

    // 22. EmotesModule$Client: pass gfx.mouseX()/mouseY() to NotButton.draw; guard onKeyInput with player!=null && gui.screen()==null
    private static void patchEmotesClient(ClassNode cn) {
        int drawHits = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.desc.equals("(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V") && mn.name.startsWith("lambda$initGui")) {
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof MethodInsnNode m && m.owner.endsWith("NotButton") && m.name.equals("draw")) {
                        AbstractInsnNode boolLoad = n.getPrevious();
                        AbstractInsnNode y0 = boolLoad.getPrevious();
                        AbstractInsnNode x0 = y0.getPrevious();
                        // Verify x0, y0 are iconst_0; note boolLoad may be aload 0 + getfield
                        while (boolLoad != null && boolLoad.getOpcode() != Opcodes.GETFIELD) boolLoad = boolLoad.getPrevious();
                        if (boolLoad != null) {
                            AbstractInsnNode thisLoad = boolLoad.getPrevious();
                            y0 = thisLoad.getPrevious();
                            x0 = y0.getPrevious();
                            if (x0.getOpcode() == Opcodes.ICONST_0 && y0.getOpcode() == Opcodes.ICONST_0) {
                                InsnList mx = new InsnList();
                                mx.add(new VarInsnNode(Opcodes.ALOAD, 1));
                                mx.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "mouseX", "()I", false));
                                InsnList my = new InsnList();
                                my.add(new VarInsnNode(Opcodes.ALOAD, 1));
                                my.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "mouseY", "()I", false));
                                mn.instructions.insertBefore(x0, mx);
                                mn.instructions.remove(x0);
                                mn.instructions.insertBefore(y0, my);
                                mn.instructions.remove(y0);
                                drawHits++;
                            }
                        }
                    }
                }
            }
        }
        if (drawHits != 2) throw new IllegalStateException("Expected 2 NotButton.draw in EmotesModule$Client, got " + drawHits);

        MethodNode key = reqMethod(cn, "onKeyInput", null);
        InsnList guard = new InsnList();
        LabelNode lOk = new LabelNode();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        LabelNode lRet = new LabelNode();
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gui", "Lnet/minecraft/client/gui/Gui;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Gui", "screen", "()Lnet/minecraft/client/gui/screens/Screen;", false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lOk));
        guard.add(lRet);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Type.getArgumentTypes(key.desc)[0].getInternalName()}, 0, new Object[]{}));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lOk);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Type.getArgumentTypes(key.desc)[0].getInternalName()}, 0, new Object[]{}));
        key.instructions.insert(guard);
    }

    // 23. ExpandedItemInteractionsModule.tryAddToShulkerBox: block nesting non-containerable items (shulkers inside shulkers)
    private static void patchExpandedInteractions(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tryAddToShulkerBox", null);
        // Find the fallback insertItemReturnRemaining call (the one after the shulker-dump block, right before `stack.setCount`)
        int calls = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.endsWith("ItemUtil") && m.name.equals("insertItemReturnRemaining")) {
                calls++;
                if (calls == 3) {
                    // Wrap `insertItemReturnRemaining(rh, stack, sim, tx)` with helper that returns `stack` unchanged if `!stack.getItem().canFitInsideContainerItems()`
                    mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeInsertInShulker", m.desc, false));
                    break;
                }
            }
        }
        if (calls != 3) throw new IllegalStateException("Expected 3 insertItemReturnRemaining in tryAddToShulkerBox, got " + calls);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeInsertInShulker",
            "(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lnet/minecraft/world/item/ItemStack;ZLnet/neoforged/neoforge/transfer/transaction/TransactionContext;)Lnet/minecraft/world/item/ItemStack;",
            null, null);
        InsnList il = h.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item", "canFitInsideContainerItems", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/neoforged/neoforge/transfer/ResourceHandler",
            "net/minecraft/world/item/ItemStack",
            Opcodes.INTEGER,
            "net/neoforged/neoforge/transfer/transaction/TransactionContext"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "insertItemReturnRemaining", h.desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }
}
"""


def _run_java_patcher(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="s14_quark_asm_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        cls_dir = work / "cls"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                p = in_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(zf.read(rel))
        src = work / "PatchS14Quark.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        c = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(cls_dir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        sep = ";" if sys.platform == "win32" else ":"
        r = subprocess.run([str(java), "-cp", f"{cls_dir}{sep}{asm_cp}", "PatchS14Quark", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
        out_text = (r.stdout + r.stderr).strip()
        reps: dict[str, bytes] = {}
        if mode == "apply":
            if r.returncode != 0:
                raise RuntimeError(f"Java patcher failed:\n{out_text}")
            for rel in TARGET_CLASSES:
                p = out_dir / rel
                if p.exists():
                    reps[rel] = p.read_bytes()
        return r.returncode, out_text, reps


def check_jar(jar_path: Path) -> tuple[bool, str]:
    rc, msg, _ = _run_java_patcher(jar_path, "check")
    return (rc == 0), (("PATCHED " if rc == 0 else "NEEDS_PATCH ") + f"{jar_path.name} ({msg})")


def apply_jar(jar_path: Path) -> tuple[str, str]:
    ok, msg = check_jar(jar_path)
    if ok:
        return "ALREADY_PATCHED", msg
    _, asm_msg, reps = _run_java_patcher(jar_path, "apply")
    tmp = jar_path.with_name(jar_path.name + ".s14.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise RuntimeError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = reps.get(info.filename)
                replaced = data is not None
                if not replaced:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if replaced else info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.compress_type = zipfile.ZIP_STORED if (info.filename.endswith(".jar") or info.is_dir()) else zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        with zipfile.ZipFile(tmp, "r") as zchk:
            bad_jij = [zi.filename for zi in zchk.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]
            if bad_jij:
                raise RuntimeError(f"Bad JiJ compression: {bad_jij}")
            if len(zchk.namelist()) != len(set(zchk.namelist())):
                raise RuntimeError("Duplicate zip entries produced")
        atomic_replace(tmp, jar_path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return "PATCHED", asm_msg


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s14_quark_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [zi.filename for zi in zf.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}")
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
