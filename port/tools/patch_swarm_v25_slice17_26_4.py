#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset/data patcher for Wave 3 Slice 17 (MC 26.4).

Targets (--target):
  macaws         Macaws-Suite-26.4.jar
    - StorageTileEntity + StorageTileEntity$2: share StorageTileEntity.items with
      ItemStacksResourceHandler.stacks (NeoForge 26.4 removed getStack/setStack hooks),
      override onContentsChanged -> setChanged(), sync stacks in <init>/loadAdditional/setItems.
    - GarageDoor.toggleDoor: bound downward air-fill loop at level.getMinY() (prevents
      VOID_AIR infinite loop / server hang) and upward top-search at level.getMaxY().
    - RainGutter.useItemOn + GutterTall.useItemOn: use ItemUtils.createFilledResult for
      WATER_BUCKET/BUCKET/GLASS_BOTTLE (prevents stack deletion & creative overwrite),
      give PotionContents.createItemStack(Items.POTION, Potions.WATER) instead of empty
      untagged POTION, and null-guard DyeColor before switch.
    - DoubleGate.fenceGate: replace uncapped recursive 3D flood-fill with bounded BFS
      (max 64 visited blocks) to prevent StackOverflowError.
    - ConnectedWindow.setWasInteractedWith: stop setting singleton Block mutable field
      that permanently disables auto-connection for all windows globally.
    - RoofBlock.onRemove: replace infinite self-recursion with immediate return.
    - Bridge_Support.useItemOn: guard placePos.getY() <= level.getMaxY().
    - TallFurniture.getStateForPlacement + WideFurniture.getStateForPlacement: set FACING
      before computing TableState so newly placed cabinets connect immediately.
    - Move dead plural tag data/diagonalfences/tags/blocks/non_diagonal_fences.json to
      data/diagonalfences/tags/block/non_diagonal_fences.json.
    - Deduplicate identical "particle" keys in 13 mcwdoors dark_oak_*_door_*.json models.

  dramaticdoors  dramaticdoors-26.4.jar
    - TallDoorBlock.toggleDoor: set pos.below(2) to bottom.setValue(OPEN, open) instead of
      middle.setValue(OPEN, open) (prevents replacing LOWER part with duplicate MIDDLE).
    - TallDoorBlock.playerWillDestroy: pass otherPos2/blockstate2 on second levelEvent.
    - TallNetheriteDoorBlockEntity: call setChanged() in setPassword(String)/clearOwner();
      initialize hasKeyInInventory() found = KeyStatus.NO_KEY instead of INCORRECT_KEY.
    - TallFleshDoorBlock + TallFullFleshDoorBlock.getStateForPlacement: require BOTH
      pos.above() && pos.above(2) canBeReplaced(context) instead of ||.
    - Update 11 data/dramaticdoors/advancement/recipes/redstone/short_*_door.json from
      legacy forge:not/forge:mod_loaded to neoforge:not/neoforge:mod_loaded.
    - Remove stray duplicate "faces" object in tall_full_flesh_door_top_left_open.json.
    - Deduplicate 4 duplicate keys in assets/dramaticdoors/lang/en_us.json.
    - Point 44 unused missing "bottom" texture refs in macaw tall_*_barn_glass_door_top_*.json
      to existing dramaticdoors:block/macaw/tall_*_barn_door_lower.

  cluttered      cluttered-26.4.jar
    - ChairEntity: make CHAIR_POS non-final, persist ChairX/Y/Z + HasChairPos via
      ValueOutput/ValueInput, and guard kill() with hasChairPos && isLoaded(CHAIR_POS).
    - MultiblockStorage/FridgeBlock/CottageBookcaseBlock.useWithoutItem: null-check
      findBlockState1() before level.getBlockEntity().
    - FridgeBlockEntity$1.onOpen/onClose: use live BlockState param instead of
      constructor-captured stale BlockState.
    - Qualify 5 block models missing cluttered:block/ texture prefix (finial_base,
      picket_fence_post, picket_fence_side, small_spice_jar_1, small_spice_jar_2).

  framedblocks   FramedBlocks-12.0.0.jar
    - PaintRollerItem.onItemUseFirst: return InteractionResult.PASS instead of FAIL.
    - FramingSawWithEncoderMenu.tryEncodePattern: validate encoder mode & inputs length.
    - FramingSawCraftingMachine.pushPattern: reject inputs.length > 4, check transfer
      count before removing/committing, restore previous selectedRecipe on abort.
    - PoweredFramingSawBlockEntity.isValidItem + tick: null-guard cache in isValidItem;
      reset inhibitUpdate/internalAccess in finally.
    - FramingSawScreen.getRecipeAt + acceptSearchResult: idx >= 0 (slot 0 JEI fix) and
      bounds-check selectedRecipeIndex.
    - PoweredFramingSawScreen.getTargetStackArea: pass width=16, height=16 to Rect2i.
    - PoweredFramingSawMenu$RecipeIndexDataSlot.set: bounds-check value.
    - PaintRollerScreen.<init> + mouseScrolled: clamp maxScrollOffset >= 0 and guard
      mouseScrolled with needScroller.
    - ClientTaskQueue.enqueueClientTask + onClientTick + ClientNetworkHandler.handleOpenSignScreen:
      null-check Minecraft.level and keep lastDimension updated when queue is empty.
    - FramedChestRenderer.addClosedChest + ClientEventHandler.onClientDisconnect:
      use putAndMoveToLast and clear CLOSED_CHESTS on disconnect.
    - TankFluidResourceHandler.deserialize + FramedTankRenderer.extractRenderState:
      clear stale fluid when tag missing or tank empty.
    - CamoApplicatorMenu.setSelectedSlot: bounds-check [0, 16) instead of throwing IOOBE.
    - FramedBlueprintItem.checkMissingMaterials: aggregate counts per Item before checking.
    - ResourceCamoContainerFactory.applyCamo: use this.resourceAmount instead of 1000.

  supermartijn642 SuperMartijn642-Suite-26.4.jar
    - core: PictureInPictureRendererPoolMixin (@Shadow renderersThisFrame, VRAM OOM fix),
      MutableCustomItemRendererContext (return stored fields), ItemBaseContainer (capture
      player instead of ClientUtils.getPlayer()), BaseItem/BaseBlockItem (null-guard
      properties), GuiGraphicsHelper (border coords + null-guard cutoffPostfix),
      CustomSlotImpl (swap onInsert/onExtract), BlockEntityBasePacket (server-side
      alive/non-spectator/same-dim/reach<=10 check securing all 24 coil/collector/trashcan packets).
    - configlib: ConfigBuilders (fix inverted filename regex), JsonConfigFile (null-guard
      comment/hint/json/watch event context), JsonEnumConfigEntry/JsonStringConfigEntry/
      TomlStringConfigEntry (add missing buffer.get(bytes) + length < 0 check).
    - fusion: SubModelPart (missing return on dummy), CullableQuadsImpl$BuilderImpl
      (remove(i) not remove(i++), pass cullDirection), RandomTextureDataBuilderImpl
      (perTileAnimation param), TextureOrientation (quadFlipped), EntityRenderTypeHelper
      (entity_translucent_cull_item_target).
    - rechiseled: remove dev.DatagenModLoaderMixin from rechiseled.mixins.json,
      JEIScrollableSlotsWidget (SDL3 mouse button 1), MutableChiselingRecipeImpl (return this),
      BaseChiselingContainer (availableSpace + loop bound 36), BaseChiselingContainerScreen
      (strip '@' on mod name search), VegetationBlockMixin (exempt farmland).
    - simplemagnets: SimpleMagnetsClient (SDL3 KEY_H=11), MagnetContainer$1 (getContainerSlot()).
    - trashcans: TrashCanResourceHandlers$TrashCanItemHandler (deep-copy snapshot stacks),
      FluidFilterManager$FluidFilter (empty-stack guard), MutableItemAccess (resource max stack),
      PacketChangeLiquidFilter (null-guard filter & readNbt).
    - chunkloaders: ChunkLoaderBlockEntity (getY->getZ), ChunkLoadersClient (SDL3 KEY_C=6),
      ClientChunkLoadingCapability (chunkPos->otherChunk), ChunkGridCell (border alpha 1->255),
      ServerChunkLoadingCapability (only loadChunk when active).
    - durabilitytooltip: DurabilityTooltipClient (skip empty token before regex).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS with explicit F_NEW frames only
(never ClassWriter.COMPUTE_FRAMES), CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_ZIP_DATE = (1980, 1, 1, 0, 0, 0)

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice17 {
    static final int O = 0;

    static void die(String msg) {
        System.err.println("PRECONDITION_FAIL: " + msg);
        System.exit(2);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && (desc == null || fn.desc.equals(desc))) return fn;
        }
        return null;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Verify structure with CheckClassAdapter and BasicVerifier
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), 0);
        for (MethodNode mn : check.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("VERIFY_FAIL " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name) && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldRef(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals(owner) && fi.name.equals(name) && (desc == null || fi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean hasStringLdc(MethodNode mn, String s) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && s.equals(l.cst)) return true;
        }
        return false;
    }

    static void replaceIntConst(AbstractInsnNode target, MethodNode mn, int value) {
        if (value == -1) mn.instructions.set(target, new InsnNode(Opcodes.ICONST_M1));
        else if (value >= 0 && value <= 5) mn.instructions.set(target, new InsnNode(Opcodes.ICONST_0 + value));
        else if (value >= Byte.MIN_VALUE && value <= Byte.MAX_VALUE) mn.instructions.set(target, new IntInsnNode(Opcodes.BIPUSH, value));
        else if (value >= Short.MIN_VALUE && value <= Short.MAX_VALUE) mn.instructions.set(target, new IntInsnNode(Opcodes.SIPUSH, value));
        else mn.instructions.set(target, new LdcInsnNode(value));
    }

    static boolean isReal(AbstractInsnNode n) {
        return n.getOpcode() >= 0;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && !isReal(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && !isReal(n)) n = n.getPrevious();
        return n;
    }

    static void clearExceptionsAndCode(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
    }

    static FrameNode frameFull(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static int processFile(String target, String rel, Path inPath, Path outPath, boolean checkOnly) throws Exception {
        byte[] bytes = Files.readAllBytes(inPath);
        ClassNode cn = readClass(bytes);
        boolean[] changed = {false};

        switch (target) {
            case "macaws" -> patchMacaws(rel, cn, changed);
            case "dramaticdoors" -> patchDramaticDoors(rel, cn, changed);
            case "cluttered" -> patchCluttered(rel, cn, changed);
            case "framedblocks" -> patchFramedBlocks(rel, cn, changed);
            case "supermartijn642" -> patchSuperMartijn642(rel, cn, changed);
            default -> die("Unknown target: " + target);
        }

        if (!changed[0]) return 0; // already patched
        if (checkOnly) return 1;   // pending
        byte[] out = writeAndVerify(cn);
        Files.write(outPath, out);
        return 1;
    }

    // ==================== MACAWS ====================
    static void patchMacaws(String rel, ClassNode cn, boolean[] changed) {
        switch (rel) {
            case "com/mcwfurnitures/kikoz/storage/StorageTileEntity$2.class" -> {
                String ste = "com/mcwfurnitures/kikoz/storage/StorageTileEntity";
                if (findMethod(cn, "oalgo$setBackingStacks", "(Lnet/minecraft/core/NonNullList;)V") != null) return;
                // Remove dead getStack/setStack methods
                MethodNode gs = findMethod(cn, "getStack", "(I)Lnet/minecraft/world/item/ItemStack;");
                MethodNode ss = findMethod(cn, "setStack", "(ILnet/minecraft/world/item/ItemStack;)V");
                if (gs == null || ss == null) die("StorageTileEntity$2 missing legacy getStack/setStack");
                cn.methods.remove(gs);
                cn.methods.remove(ss);

                // Add oalgo$setBackingStacks(NonNullList)
                MethodNode sync = new MethodNode(0,
                        "oalgo$setBackingStacks", "(Lnet/minecraft/core/NonNullList;)V", null, null);
                sync.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sync.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                sync.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD,
                        "net/neoforged/neoforge/transfer/StacksResourceHandler", "stacks", "Lnet/minecraft/core/NonNullList;"));
                sync.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(sync);

                // Add onContentsChanged(int, ItemStack) -> this$0.setChanged()
                MethodNode occ = findMethod(cn, "onContentsChanged", "(ILnet/minecraft/world/item/ItemStack;)V");
                if (occ == null) {
                    occ = new MethodNode(Opcodes.ACC_PROTECTED, "onContentsChanged", "(ILnet/minecraft/world/item/ItemStack;)V", null, null);
                    occ.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    occ.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + ste + ";"));
                    occ.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ste, "setChanged", "()V", false));
                    occ.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(occ);
                }
                // Bridge onContentsChanged(int, Object)
                MethodNode occB = findMethod(cn, "onContentsChanged", "(ILjava/lang/Object;)V");
                if (occB == null) {
                    occB = new MethodNode(Opcodes.ACC_PROTECTED | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC,
                            "onContentsChanged", "(ILjava/lang/Object;)V", null, null);
                    occB.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    occB.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    occB.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    occB.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
                    occB.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name,
                            "onContentsChanged", "(ILnet/minecraft/world/item/ItemStack;)V", false));
                    occB.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(occB);
                }
                changed[0] = true;
            }
            case "com/mcwfurnitures/kikoz/storage/StorageTileEntity.class" -> {
                String ste2 = "com/mcwfurnitures/kikoz/storage/StorageTileEntity$2";
                MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
                MethodNode load = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
                MethodNode setItems = findMethod(cn, "setItems", "(Lnet/minecraft/core/NonNullList;)V");
                if (init == null || load == null || setItems == null) die("StorageTileEntity missing methods");
                if (hasMethodCall(init, ste2, "oalgo$setBackingStacks", null)) return;

                // In <init>, after PUTFIELD itemHandler, sync stacks
                boolean patchedInit = false;
                for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("itemHandler")) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemHandler", "Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;"));
                        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ste2));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Lnet/minecraft/core/NonNullList;"));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ste2, "oalgo$setBackingStacks", "(Lnet/minecraft/core/NonNullList;)V", false));
                        init.instructions.insert(n, ins);
                        patchedInit = true;
                        break;
                    }
                }
                if (!patchedInit) die("StorageTileEntity.<init> PUTFIELD itemHandler not found");

                // In loadAdditional and setItems, before RETURN sync stacks (guard non-null itemHandler in case super calls setItems)
                for (MethodNode mn : new MethodNode[]{load, setItems}) {
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.RETURN) {
                            LabelNode skip = new LabelNode();
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemHandler", "Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;"));
                            ins.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemHandler", "Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;"));
                            ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ste2));
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Lnet/minecraft/core/NonNullList;"));
                            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ste2, "oalgo$setBackingStacks", "(Lnet/minecraft/core/NonNullList;)V", false));
                            ins.add(skip);
                            String argDesc = mn == load ? "net/minecraft/world/level/storage/ValueInput" : "net/minecraft/core/NonNullList";
                            ins.add(frameFull(new Object[]{cn.name, argDesc}, new Object[]{}));
                            mn.instructions.insertBefore(n, ins);
                            break;
                        }
                    }
                }
                changed[0] = true;
            }
            case "com/mcwdoors/kikoz/objects/GarageDoor.class" -> {
                MethodNode td = findMethod(cn, "toggleDoor", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ZLnet/minecraft/core/Direction;)V");
                if (td == null) die("GarageDoor.toggleDoor missing");
                if (hasMethodCall(td, "net/minecraft/world/level/Level", "getMinY", "()I")) return;
                // Bound while topPos.above() with topPos.getY() < level.getMaxY()
                // and for current = topPos.below() with current.getY() >= level.getMinY()
                int patchedTop = 0, patchedDown = 0;
                for (AbstractInsnNode n = td.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("above") && mi.desc.equals("()Lnet/minecraft/core/BlockPos;")) {
                        // precedes level.getBlockState(topPos.above()) inside while condition
                        AbstractInsnNode p = prevReal(n); // aload topPos
                        AbstractInsnNode pp = prevReal(p); // aload level
                        if (pp != null && pp.getOpcode() == Opcodes.ALOAD && p != null && p.getOpcode() == Opcodes.ALOAD) {
                            // Find the IF_ICMPNE jumping out of while loop
                            AbstractInsnNode q = n;
                            JumpInsnNode exitJump = null;
                            for (int k = 0; k < 8 && q != null; k++, q = q.getNext()) {
                                if (q.getOpcode() == Opcodes.IF_ACMPNE && q instanceof JumpInsnNode ji) {
                                    exitJump = ji;
                                    break;
                                }
                            }
                            if (exitJump != null) {
                                int posVar = ((VarInsnNode) p).var;
                                int lvlVar = ((VarInsnNode) pp).var;
                                InsnList guard = new InsnList();
                                guard.add(new VarInsnNode(Opcodes.ALOAD, posVar));
                                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                                guard.add(new VarInsnNode(Opcodes.ALOAD, lvlVar));
                                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMaxY", "()I", false));
                                guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, exitJump.label));
                                td.instructions.insertBefore(pp, guard);
                                patchedTop++;
                                break;
                            }
                        }
                    }
                }
                for (AbstractInsnNode n = td.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/block/state/BlockState") && mi.name.equals("isAir") && mi.desc.equals("()Z")) {
                        AbstractInsnNode next = nextReal(n);
                        AbstractInsnNode prev1 = prevReal(n); // getBlockState
                        AbstractInsnNode prev2 = prev1 != null ? prevReal(prev1) : null; // aload current
                        AbstractInsnNode prev3 = prev2 != null ? prevReal(prev2) : null; // aload level
                        if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ && prev2 instanceof VarInsnNode vp && prev3 instanceof VarInsnNode vl) {
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, vp.var));
                            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                            guard.add(new VarInsnNode(Opcodes.ALOAD, vl.var));
                            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMinY", "()I", false));
                            guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ji.label));
                            td.instructions.insertBefore(prev3, guard);
                            patchedDown++;
                            break;
                        }
                    }
                }
                if (patchedTop != 1 || patchedDown != 1) die("GarageDoor.toggleDoor bounds match failed: top=" + patchedTop + " down=" + patchedDown);
                changed[0] = true;
            }
            case "com/mcwroofs/kikoz/objects/roofs/RoofBlock.class" -> {
                MethodNode or = findMethod(cn, "onRemove", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Z)V");
                if (or == null) die("RoofBlock.onRemove missing");
                if (!hasMethodCall(or, cn.name, "onRemove", null)) return;
                clearExceptionsAndCode(or);
                or.instructions.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "com/mcwwindows/kikoz/objects/ConnectedWindow.class" -> {
                MethodNode sw = findMethod(cn, "setWasInteractedWith", "(ZLnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
                if (sw == null) die("ConnectedWindow.setWasInteractedWith missing");
                if (!hasFieldRef(sw, cn.name, "wasInteractedWith", "Z")) return;
                clearExceptionsAndCode(sw);
                sw.instructions.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "com/mcwfences/kikoz/objects/DoubleGate.class" -> {
                MethodNode fg = findMethod(cn, "fenceGate", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ZLnet/minecraft/core/Direction;)V");
                if (fg == null) die("DoubleGate.fenceGate missing");
                if (hasMethodCall(fg, "java/util/ArrayDeque", "<init>", "()V")) return;
                // Rewrite to bounded iterative BFS (max 64 visited blocks)
                clearExceptionsAndCode(fg);
                InsnList ins = fg.instructions;
                String lvl = "net/minecraft/world/level/Level";
                String bp = "net/minecraft/core/BlockPos";
                String bs = "net/minecraft/world/level/block/state/BlockState";
                String dir = "net/minecraft/core/Direction";
                String deque = "java/util/ArrayDeque";
                String hset = "java/util/HashSet";
                Object[] locals = {cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, bp};

                // locals: 0=this, 1=world, 2=startPos, 3=openBool, 4=dir, 5=queue, 6=visited, 7=count
                ins.add(new TypeInsnNode(Opcodes.NEW, deque));
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, deque, "<init>", "()V", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

                ins.add(new TypeInsnNode(Opcodes.NEW, hset));
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, hset, "<init>", "()V", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, deque, "add", "(Ljava/lang/Object;)Z", false));
                ins.add(new InsnNode(Opcodes.POP));

                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 7));

                LabelNode loop = new LabelNode();
                LabelNode end = new LabelNode();
                ins.add(loop);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, deque, "isEmpty", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, end));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
                ins.add(new IntInsnNode(Opcodes.BIPUSH, 64));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));

                // BlockPos cur = (BlockPos) queue.poll();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, deque, "poll", "()Ljava/lang/Object;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, bp));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 8));

                // if (!visited.add(cur)) continue;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hset, "add", "(Ljava/lang/Object;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, loop));

                // if (!world.isLoaded(cur)) continue;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvl, "isLoaded", "(L" + bp + ";)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, loop));

                // BlockState state = world.getBlockState(cur);
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvl, "getBlockState", "(L" + bp + ";)L" + bs + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 9));

                // if (state.getBlock() != this) continue;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, loop));

                // if (((Boolean)state.getValue(OPEN)).booleanValue() == openBool) continue;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OPEN", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, loop));

                // if (!((Direction)state.getValue(FACING)).equals(dir)) continue;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, dir));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, dir, "equals", "(Ljava/lang/Object;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, loop));

                // world.setBlockAndUpdate(cur, (BlockState)state.setValue(OPEN, Boolean.valueOf(openBool)));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OPEN", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, bs));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvl, "setBlockAndUpdate", "(L" + bp + ";L" + bs + ";)Z", false));
                ins.add(new InsnNode(Opcodes.POP));
                ins.add(new IincInsnNode(7, 1));

                // 3D neighbor push (-1..1)^3 skipping (0,0,0)
                ins.add(new InsnNode(Opcodes.ICONST_M1));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 10));
                LabelNode lx = new LabelNode(), lxEnd = new LabelNode();
                LabelNode ly = new LabelNode(), lyEnd = new LabelNode();
                LabelNode lz = new LabelNode(), lzEnd = new LabelNode();
                LabelNode lzNext = new LabelNode();
                ins.add(lx);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 10));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lxEnd));
                ins.add(new InsnNode(Opcodes.ICONST_M1));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 11));
                ins.add(ly);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lyEnd));
                ins.add(new InsnNode(Opcodes.ICONST_M1));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 12));
                ins.add(lz);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lzEnd));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 10));
                ins.add(new JumpInsnNode(Opcodes.IFNE, lzNext));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new JumpInsnNode(Opcodes.IFNE, lzNext));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, lzEnd)); // wait skip just z=0
                // Fix: don't jump to lzEnd on (0,0,0), jump to lzSkip
                ins.remove(ins.getLast());
                LabelNode lzSkip = new LabelNode();
                ins.add(new JumpInsnNode(Opcodes.IFEQ, lzSkip));
                ins.add(lzNext);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 10));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bp, "offset", "(III)L" + bp + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 13));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 13));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hset, "contains", "(Ljava/lang/Object;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, lzSkip));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 13));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, deque, "add", "(Ljava/lang/Object;)Z", false));
                ins.add(new InsnNode(Opcodes.POP));
                ins.add(lzSkip);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(12, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, lz));
                ins.add(lzEnd);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(11, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, ly));
                ins.add(lyEnd);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(10, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, lx));
                ins.add(lxEnd);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER, bp, bs}, new Object[]{}));
                ins.add(new JumpInsnNode(Opcodes.GOTO, loop));

                ins.add(end);
                ins.add(frameFull(new Object[]{cn.name, lvl, bp, Opcodes.INTEGER, dir, deque, hset, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "com/mcwbridges/kikoz/objects/Bridge_Support.class" -> {
                MethodNode ui = findMethod(cn, "useItemOn", null);
                if (ui == null) die("Bridge_Support.useItemOn missing");
                if (hasMethodCall(ui, "net/minecraft/world/level/Level", "getMaxY", "()I")) return;
                // Guard placePos.getY() <= level.getMaxY() before level.getBlockState(placePos).isAir()
                boolean patched = false;
                for (AbstractInsnNode n = ui.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/block/state/BlockState") && mi.name.equals("isAir")) {
                        AbstractInsnNode next = nextReal(n);
                        AbstractInsnNode prev1 = prevReal(n); // getBlockState
                        AbstractInsnNode prev2 = prev1 != null ? prevReal(prev1) : null; // aload placePos
                        AbstractInsnNode prev3 = prev2 != null ? prevReal(prev2) : null; // aload level
                        if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ && prev2 instanceof VarInsnNode vp && prev3 instanceof VarInsnNode vl) {
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, vp.var));
                            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                            guard.add(new VarInsnNode(Opcodes.ALOAD, vl.var));
                            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMaxY", "()I", false));
                            guard.add(new JumpInsnNode(Opcodes.IF_ICMPGT, ji.label));
                            ui.instructions.insertBefore(prev3, guard);
                            patched = true;
                            break;
                        }
                    }
                }
                if (!patched) die("Bridge_Support.useItemOn isAir guard site missing");
                changed[0] = true;
            }
            case "com/mcwroofs/kikoz/objects/gutters/RainGutter.class",
                 "com/mcwroofs/kikoz/objects/gutters/GutterTall.class" -> {
                MethodNode ui = findMethod(cn, "useItemOn", null);
                if (ui == null) die(rel + " useItemOn missing");
                boolean c = false;
                if (!hasMethodCall(ui, "net/minecraft/world/item/ItemUtils", "createFilledResult", null)) {
                    // Patch the 3 setItemInHand calls to use ItemUtils.createFilledResult (+ water potion!)
                    int filled = 0;
                    for (AbstractInsnNode n = ui.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Player")
                                && mi.name.equals("setItemInHand")
                                && mi.desc.equals("(Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/item/ItemStack;)V")) {
                            AbstractInsnNode p = prevReal(n); // invokespecial ItemStack.<init>(ItemLike)
                            AbstractInsnNode pItem = p != null ? prevReal(p) : null; // getstatic Items.XXX
                            if (!(pItem instanceof FieldInsnNode fi2 && fi2.owner.equals("net/minecraft/world/item/Items"))) {
                                die(rel + " unexpected setItemInHand pattern");
                            }
                            String itemName = ((FieldInsnNode) pItem).name;
                            AbstractInsnNode pNew = prevReal(pItem); // dup
                            AbstractInsnNode pNew2 = pNew != null ? prevReal(pNew) : null; // new ItemStack
                            if (pNew2 == null || pNew2.getOpcode() != Opcodes.NEW) die(rel + " expected NEW ItemStack");
                            AbstractInsnNode beforeNew = prevReal(pNew2);
                            if (beforeNew instanceof MethodInsnNode sm && sm.owner.equals("net/minecraft/world/item/ItemStack") && sm.name.equals("shrink")) {
                                AbstractInsnNode iconst1 = prevReal(sm);
                                AbstractInsnNode aloadStk = iconst1 != null ? prevReal(iconst1) : null;
                                if (iconst1 != null && aloadStk != null) {
                                    ui.instructions.remove(aloadStk);
                                    ui.instructions.remove(iconst1);
                                    ui.instructions.remove(sm);
                                }
                            }
                            InsnList repl = new InsnList();
                            repl.add(new VarInsnNode(Opcodes.ALOAD, 1)); // itemstack
                            repl.add(new VarInsnNode(Opcodes.ALOAD, 5)); // player
                            if (itemName.equals("POTION")) {
                                repl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "POTION", "Lnet/minecraft/world/item/Item;"));
                                repl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/alchemy/Potions", "WATER", "Lnet/minecraft/core/Holder;"));
                                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/alchemy/PotionContents",
                                        "createItemStack", "(Lnet/minecraft/world/item/Item;Lnet/minecraft/core/Holder;)Lnet/minecraft/world/item/ItemStack;", false));
                            } else {
                                repl.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/ItemStack"));
                                repl.add(new InsnNode(Opcodes.DUP));
                                repl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", itemName, "Lnet/minecraft/world/item/Item;"));
                                repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStack", "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
                            }
                            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemUtils",
                                    "createFilledResult",
                                    "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
                            ui.instructions.insertBefore(pNew2, repl);
                            ui.instructions.remove(pNew2);
                            ui.instructions.remove(pNew);
                            ui.instructions.remove(pItem);
                            ui.instructions.remove(p);
                            filled++;
                        }
                    }
                    if (filled != 3) die(rel + " expected 3 setItemInHand sites, got " + filled);
                    c = true;
                }

                // Null-guard dyeColor BEFORE GETSTATIC $SwitchMap$... so stack is empty at the branch/frame!
                // Remove old guard (inserted between GETSTATIC $SwitchMap$ and aload dyeColor) if present from earlier run.
                for (AbstractInsnNode n = ui.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/DyeColor") && mi.name.equals("ordinal")) {
                        AbstractInsnNode aloadDye = prevReal(n);
                        AbstractInsnNode maybeAret = aloadDye != null ? prevReal(aloadDye) : null;
                        if (maybeAret != null && maybeAret.getOpcode() == Opcodes.ARETURN) {
                            // Strip old broken guard (aload, ifnonnull, getstatic PASS, areturn, cont label, frame)
                            AbstractInsnNode gPass = prevReal(maybeAret);
                            AbstractInsnNode ifnn = gPass != null ? prevReal(gPass) : null;
                            AbstractInsnNode oldAld = ifnn != null ? prevReal(ifnn) : null;
                            if (ifnn instanceof JumpInsnNode ji && oldAld instanceof VarInsnNode) {
                                AbstractInsnNode cur = oldAld;
                                while (cur != null && cur != aloadDye) {
                                    AbstractInsnNode nx = cur.getNext();
                                    ui.instructions.remove(cur);
                                    cur = nx;
                                }
                                c = true;
                            }
                        }
                        AbstractInsnNode getSw = prevReal(aloadDye);
                        if (!(getSw instanceof FieldInsnNode fiSw && fiSw.getOpcode() == Opcodes.GETSTATIC && fiSw.desc.equals("[I"))) {
                            die(rel + " expected GETSTATIC $SwitchMap$ before DyeColor.ordinal()");
                        }
                        AbstractInsnNode beforeSw = prevReal(getSw);
                        if (beforeSw != null && beforeSw.getOpcode() == Opcodes.ARETURN) {
                            break; // already guarded BEFORE GETSTATIC $SwitchMap$
                        }
                        if (aloadDye instanceof VarInsnNode vd) {
                            // Collect exact locals before GETSTATIC $SwitchMap$: prior frame + DyeColor + NULL
                            AbstractInsnNode fn = getSw.getPrevious();
                            while (fn != null && !(fn instanceof FrameNode)) fn = fn.getPrevious();
                            Object[] locals;
                            if (fn instanceof FrameNode prevF) {
                                locals = Arrays.copyOf(prevF.local.toArray(), prevF.local.size() + 2);
                                locals[prevF.local.size()] = "net/minecraft/world/item/DyeColor";
                                locals[prevF.local.size() + 1] = Opcodes.NULL;
                            } else {
                                die(rel + " no prior FrameNode for DyeColor guard");
                                return;
                            }
                            LabelNode cont = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ALOAD, vd.var));
                            g.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
                            g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult", "PASS", "Lnet/minecraft/world/InteractionResult$Pass;"));
                            g.add(new InsnNode(Opcodes.ARETURN));
                            g.add(cont);
                            g.add(frameFull(locals, new Object[]{}));
                            ui.instructions.insertBefore(getSw, g);
                            c = true;
                        }
                        break;
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/mcwfurnitures/kikoz/objects/TallFurniture.class",
                 "com/mcwfurnitures/kikoz/objects/WideFurniture.class" -> {
                MethodNode gsfp = findMethod(cn, "getStateForPlacement", "(Lnet/minecraft/world/item/context/BlockPlaceContext;)Lnet/minecraft/world/level/block/state/BlockState;");
                if (gsfp == null) die(rel + " getStateForPlacement missing");
                // Original computes TableState(super.getStateForPlacement(ctx), level, pos).setValue(FACING, dir)
                // Rewrite cleanly to set FACING first, then TableState(..., level, pos)
                boolean already = false;
                AbstractInsnNode firstCall = null;
                for (AbstractInsnNode n = gsfp.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("TableState")) {
                        firstCall = n;
                        break;
                    }
                    if (n instanceof FieldInsnNode fi && fi.name.equals("FACING")) {
                        already = true;
                        break;
                    }
                }
                if (already || firstCall == null) return;
                clearExceptionsAndCode(gsfp);
                String bs = "net/minecraft/world/level/block/state/BlockState";
                String ctx = "net/minecraft/world/item/context/BlockPlaceContext";
                InsnList ins = gsfp.instructions;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0)); // this (for TableState)
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mcwfurnitures/kikoz/objects/FurnitureObject",
                        "getStateForPlacement", "(L" + ctx + ";)L" + bs + ";", false));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getHorizontalDirection", "()Lnet/minecraft/core/Direction;", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getClockWise", "()Lnet/minecraft/core/Direction;", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, bs));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctx, "getClickedPos", "()Lnet/minecraft/core/BlockPos;", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "TableState", "(L" + bs + ";Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;)L" + bs + ";", false));
                ins.add(new InsnNode(Opcodes.ARETURN));
                changed[0] = true;
            }
        }
    }

    // ==================== DRAMATICDOORS ====================
    static void patchDramaticDoors(String rel, ClassNode cn, boolean[] changed) {
        switch (rel) {
            case "com/fizzware/dramaticdoors/blocks/TallDoorBlock.class" -> {
                // 1. toggleDoor: pos.below(2) uses middle.setValue (aload 5) instead of bottom.setValue (aload 6)
                MethodNode td = findMethod(cn, "toggleDoor", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Z)V");
                if (td == null) die("TallDoorBlock.toggleDoor missing");
                boolean tdChanged = false;
                for (AbstractInsnNode n = td.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("below") && mi.desc.equals("(I)Lnet/minecraft/core/BlockPos;")) {
                        AbstractInsnNode nxt = nextReal(n);
                        if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                            vi.var = 6;
                            tdChanged = true;
                            break;
                        }
                    }
                }
                // 2. playerWillDestroy: second levelEvent uses otherPos1/blockstate1 (slots 6,8) instead of otherPos2/blockstate2 (slots 7,9)
                MethodNode pwd = findMethod(cn, "playerWillDestroy", null);
                if (pwd == null) die("TallDoorBlock.playerWillDestroy missing");
                boolean pwdChanged = false;
                int evtCount = 0;
                for (AbstractInsnNode n = pwd.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("levelEvent")) {
                        evtCount++;
                        if (evtCount == 2) {
                            AbstractInsnNode getId = prevReal(n);
                            AbstractInsnNode bsLoad = getId != null ? prevReal(getId) : null;
                            AbstractInsnNode posLoad = bsLoad != null ? prevReal(bsLoad) : null;
                            if (bsLoad instanceof VarInsnNode vb && posLoad instanceof VarInsnNode vp) {
                                if (vb.var == 8 && vp.var == 6) {
                                    vb.var = 9;
                                    vp.var = 7;
                                    pwdChanged = true;
                                }
                            }
                            break;
                        }
                    }
                }
                if (evtCount < 2) die("TallDoorBlock.playerWillDestroy expected 2 levelEvent calls, got " + evtCount);
                if (tdChanged || pwdChanged) changed[0] = true;
            }
            case "com/fizzware/dramaticdoors/blockentities/TallNetheriteDoorBlockEntity.class" -> {
                MethodNode sp = findMethod(cn, "setPassword", "(Ljava/lang/String;)V");
                MethodNode co = findMethod(cn, "clearOwner", "()V");
                MethodNode hk = findMethod(cn, "hasKeyInInventory", null);
                if (sp == null || co == null || hk == null) die("TallNetheriteDoorBlockEntity missing methods");
                boolean c = false;
                if (!hasMethodCall(sp, cn.name, "setChanged", "()V")) {
                    for (AbstractInsnNode n = sp.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.RETURN) {
                            sp.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                            sp.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
                            c = true;
                            break;
                        }
                    }
                }
                if (!hasMethodCall(co, cn.name, "setChanged", "()V")) {
                    for (AbstractInsnNode n = co.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.RETURN) {
                            co.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                            co.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
                            c = true;
                            break;
                        }
                    }
                }
                // First GETSTATIC KeyStatus.INCORRECT_KEY -> NO_KEY (leaves loop body's INCORRECT_KEY intact)
                AbstractInsnNode first = hk.instructions.getFirst();
                while (first != null && !(first instanceof FieldInsnNode fi && fi.name.equals("INCORRECT_KEY"))) {
                    first = first.getNext();
                }
                if (first instanceof FieldInsnNode fi && !hasFieldRef(hk, fi.owner, "NO_KEY", fi.desc)) {
                    fi.name = "NO_KEY";
                    c = true;
                }
                if (c) changed[0] = true;
            }
            case "com/fizzware/dramaticdoors/blocks/TallFleshDoorBlock.class",
                 "com/fizzware/dramaticdoors/blocks/TallFullFleshDoorBlock.class" -> {
                MethodNode gsfp = findMethod(cn, "getStateForPlacement", null);
                if (gsfp == null) die(rel + " getStateForPlacement missing");
                // Original: if (pos.getY() < maxY - 2 && (above.canBeReplaced(ctx) || above(2).canBeReplaced(ctx)))
                // Bytecode: first canBeReplaced -> ifne okLabel; second canBeReplaced -> ifne okLabel; aconst_null; areturn
                // Fix: change first ifne okLabel -> ifeq failLabel (the if_icmpge target)
                LabelNode failLabel = null;
                JumpInsnNode firstCbrJump = null;
                for (AbstractInsnNode n = gsfp.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (failLabel == null && n.getOpcode() == Opcodes.IF_ICMPGE && n instanceof JumpInsnNode ji) {
                        failLabel = ji.label;
                    }
                    if (n instanceof MethodInsnNode mi && mi.name.equals("canBeReplaced")) {
                        AbstractInsnNode j = nextReal(n);
                        if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                            firstCbrJump = ji;
                        }
                        break;
                    }
                }
                if (firstCbrJump != null && failLabel != null) {
                    firstCbrJump.setOpcode(Opcodes.IFEQ);
                    firstCbrJump.label = failLabel;
                    changed[0] = true;
                }
            }
        }
    }

    // ==================== CLUTTERED ====================
    static void patchCluttered(String rel, ClassNode cn, boolean[] changed) {
        switch (rel) {
            case "net/redchujelly/cluttered/entity/ChairEntity.class" -> {
                String bp = "net/minecraft/core/BlockPos";
                boolean c = false;
                if (findField(cn, "oalgo$hasChairPos", "Z") == null) {
                    FieldNode cp = findField(cn, "CHAIR_POS", "Lnet/minecraft/core/BlockPos;");
                    if (cp == null) die("ChairEntity.CHAIR_POS missing");
                    cp.access &= ~Opcodes.ACC_FINAL;
                    cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$hasChairPos", "Z", null, null));

                    MethodNode ctor3 = findMethod(cn, "<init>", "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
                    if (ctor3 == null) die("ChairEntity 3-arg ctor missing");
                    for (AbstractInsnNode n = ctor3.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.RETURN) {
                            ctor3.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                            ctor3.instructions.insertBefore(n, new InsnNode(Opcodes.ICONST_1));
                            ctor3.instructions.insertBefore(n, new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$hasChairPos", "Z"));
                            break;
                        }
                    }

                    MethodNode save = findMethod(cn, "addAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
                    if (save == null) die("ChairEntity.addAdditionalSaveData missing");
                    clearExceptionsAndCode(save);
                    String vo = "net/minecraft/world/level/storage/ValueOutput";
                    LabelNode saveEnd = new LabelNode();
                    save.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    save.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$hasChairPos", "Z"));
                    save.instructions.add(new JumpInsnNode(Opcodes.IFEQ, saveEnd));
                    save.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    save.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "CHAIR_POS", "L" + bp + ";"));
                    save.instructions.add(new JumpInsnNode(Opcodes.IFNULL, saveEnd));
                    save.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    save.instructions.add(new LdcInsnNode("OalgoChairHasPos"));
                    save.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    save.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vo, "putBoolean", "(Ljava/lang/String;Z)V", true));
                    for (String[] axis : new String[][]{{"OalgoChairX", "getX"}, {"OalgoChairY", "getY"}, {"OalgoChairZ", "getZ"}}) {
                        save.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        save.instructions.add(new LdcInsnNode(axis[0]));
                        save.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        save.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "CHAIR_POS", "L" + bp + ";"));
                        save.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bp, axis[1], "()I", false));
                        save.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vo, "putInt", "(Ljava/lang/String;I)V", true));
                    }
                    save.instructions.add(saveEnd);
                    save.instructions.add(frameFull(new Object[]{cn.name, vo}, new Object[]{}));
                    save.instructions.add(new InsnNode(Opcodes.RETURN));

                    MethodNode read = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
                    if (read == null) die("ChairEntity.readAdditionalSaveData missing");
                    clearExceptionsAndCode(read);
                    String vi = "net/minecraft/world/level/storage/ValueInput";
                    LabelNode readEnd = new LabelNode();
                    read.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    read.instructions.add(new LdcInsnNode("OalgoChairHasPos"));
                    read.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    read.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vi, "getBooleanOr", "(Ljava/lang/String;Z)Z", true));
                    read.instructions.add(new JumpInsnNode(Opcodes.IFEQ, readEnd));
                    read.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    read.instructions.add(new TypeInsnNode(Opcodes.NEW, bp));
                    read.instructions.add(new InsnNode(Opcodes.DUP));
                    for (String key : new String[]{"OalgoChairX", "OalgoChairY", "OalgoChairZ"}) {
                        read.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        read.instructions.add(new LdcInsnNode(key));
                        read.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        read.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vi, "getIntOr", "(Ljava/lang/String;I)I", true));
                    }
                    read.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, bp, "<init>", "(III)V", false));
                    read.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "CHAIR_POS", "L" + bp + ";"));
                    read.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    read.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    read.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$hasChairPos", "Z"));
                    read.instructions.add(readEnd);
                    read.instructions.add(frameFull(new Object[]{cn.name, vi}, new Object[]{}));
                    read.instructions.add(new InsnNode(Opcodes.RETURN));
                    c = true;
                }

                // kill(ServerLevel): ensure guard branches jump to a clean 2-local bail block calling super.kill(level)
                MethodNode kill = findMethod(cn, "kill", "(Lnet/minecraft/server/level/ServerLevel;)V");
                if (kill == null) die("ChairEntity.kill missing");
                String superOwner = null;
                int superCount = 0;
                for (AbstractInsnNode n = kill.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("kill")) {
                        superOwner = mi.owner;
                        superCount++;
                    }
                }
                if (superOwner == null) die("ChairEntity.kill super.kill missing");
                if (superCount == 1) {
                    // Remove any old guard pointing to existingSuperLbl (which had 3 locals including BlockState!)
                    if (hasFieldRef(kill, cn.name, "oalgo$hasChairPos", "Z")) {
                        AbstractInsnNode first = kill.instructions.getFirst();
                        while (first != null && !isReal(first)) first = first.getNext();
                        // Remove up to and including the 3rd jump (isLoaded -> IFEQ)
                        int jumps = 0;
                        AbstractInsnNode cur = first;
                        while (cur != null && jumps < 3) {
                            AbstractInsnNode nx = cur.getNext();
                            if (cur instanceof JumpInsnNode) jumps++;
                            kill.instructions.remove(cur);
                            cur = nx;
                        }
                    }
                    LabelNode bail = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$hasChairPos", "Z"));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, bail));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "CHAIR_POS", "L" + bp + ";"));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, bail));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "CHAIR_LEVEL", "Lnet/minecraft/world/level/Level;"));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "CHAIR_POS", "L" + bp + ";"));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(L" + bp + ";)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, bail));
                    kill.instructions.insertBefore(kill.instructions.getFirst(), guard);
                    kill.instructions.add(bail);
                    kill.instructions.add(frameFull(new Object[]{cn.name, "net/minecraft/server/level/ServerLevel"}, new Object[]{}));
                    kill.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    kill.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    kill.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superOwner, "kill", "(Lnet/minecraft/server/level/ServerLevel;)V", false));
                    kill.instructions.add(new InsnNode(Opcodes.RETURN));
                    c = true;
                }
                if (c) changed[0] = true;
            }
            case "net/redchujelly/cluttered/block/multiblock/storage/MultiblockStorage.class",
                 "net/redchujelly/cluttered/block/multiblock/storage/FridgeBlock.class",
                 "net/redchujelly/cluttered/block/multiblock/storage/CottageBookcaseBlock.class" -> {
                MethodNode uwi = findMethod(cn, "useWithoutItem", null);
                if (uwi == null) die(rel + " useWithoutItem missing");
                // Repair any previously emitted InteractionResult$Consume -> InteractionResult$Success
                for (AbstractInsnNode n = uwi.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                            && fi.owner.equals("net/minecraft/world/InteractionResult")
                            && fi.name.equals("CONSUME")
                            && fi.desc.equals("Lnet/minecraft/world/InteractionResult$Consume;")) {
                        fi.desc = "Lnet/minecraft/world/InteractionResult$Success;";
                        changed[0] = true;
                    }
                }
                // Guard result of findBlockState1 before getBlockEntity
                for (AbstractInsnNode n = uwi.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("findBlockState1")) {
                        AbstractInsnNode astore = nextReal(n);
                        AbstractInsnNode next = astore != null ? nextReal(astore) : null;
                        AbstractInsnNode next2 = next != null ? nextReal(next) : null;
                        if (next2 instanceof JumpInsnNode && next2.getOpcode() == Opcodes.IFNONNULL) return; // already patched
                        if (astore instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                            LabelNode ok = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                            g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                            g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult", "CONSUME", "Lnet/minecraft/world/InteractionResult$Success;"));
                            g.add(new InsnNode(Opcodes.ARETURN));
                            g.add(ok);
                            // Collect local types: this, state, level, pos, player, hit, foundPos
                            g.add(frameFull(new Object[]{
                                cn.name,
                                "net/minecraft/world/level/block/state/BlockState",
                                "net/minecraft/world/level/Level",
                                "net/minecraft/core/BlockPos",
                                "net/minecraft/world/entity/player/Player",
                                "net/minecraft/world/phys/BlockHitResult",
                                "net/minecraft/core/BlockPos"
                            }, new Object[]{}));
                            uwi.instructions.insert(astore, g);
                            changed[0] = true;
                            return;
                        }
                    }
                }
                die(rel + " findBlockState1 site not found");
            }
            case "net/redchujelly/cluttered/block/entity/FridgeBlockEntity$1.class" -> {
                boolean c = false;
                for (String mname : new String[]{"onOpen", "onClose"}) {
                    MethodNode mn = findMethod(cn, mname, "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
                    if (mn == null) die("FridgeBlockEntity$1." + mname + " missing");
                    if (!hasFieldRef(mn, cn.name, "val$pBlockState", "Lnet/minecraft/world/level/block/state/BlockState;")) continue;
                    // Guard with instanceof FridgeBlock and replace this.val$pBlockState (2 occurrences) with live arg 3
                    int count = 0;
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                        AbstractInsnNode next = n.getNext();
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("val$pBlockState")) {
                            AbstractInsnNode prev = prevReal(n);
                            if (prev instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0) {
                                mn.instructions.remove(prev);
                                mn.instructions.set(n, new VarInsnNode(Opcodes.ALOAD, 3));
                                count++;
                            }
                        }
                        n = next;
                    }
                    if (count != 2) die("FridgeBlockEntity$1." + mname + " expected 2 val$pBlockState refs, got " + count);
                    // Add instanceof FridgeBlock guard before checkcast
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.endsWith("/FridgeBlock")) {
                            LabelNode ok = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new InsnNode(Opcodes.DUP));
                            g.add(new TypeInsnNode(Opcodes.INSTANCEOF, ti.desc));
                            g.add(new JumpInsnNode(Opcodes.IFNE, ok));
                            g.add(new InsnNode(Opcodes.POP));
                            g.add(new InsnNode(Opcodes.RETURN));
                            g.add(ok);
                            g.add(frameFull(new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState"},
                                    new Object[]{"net/minecraft/world/level/block/Block"}));
                            mn.instructions.insertBefore(ti, g);
                            break;
                        }
                    }
                    c = true;
                }
                if (c) changed[0] = true;
            }
        }
    }

    // ==================== FRAMEDBLOCKS ====================
    static void patchFramedBlocks(String rel, ClassNode cn, boolean[] changed) {
        switch (rel) {
            case "io/github/xfacthd/framedblocks/common/item/PaintRollerItem.class" -> {
                MethodNode m = findMethod(cn, "onItemUseFirst", null);
                if (m == null) die("PaintRollerItem.onItemUseFirst missing");
                int cnt = 0;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/InteractionResult") && fi.name.equals("FAIL")) {
                        fi.name = "PASS";
                        fi.desc = "Lnet/minecraft/world/InteractionResult$Pass;";
                        cnt++;
                    }
                }
                if (cnt > 0) changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/common/menu/FramingSawWithEncoderMenu.class" -> {
                MethodNode m = findMethod(cn, "tryEncodePattern", "(Lio/github/xfacthd/framedblocks/common/crafting/saw/FramingSawRecipe;[Lnet/minecraft/world/item/ItemStack;)V");
                if (m == null) die("FramingSawWithEncoderMenu.tryEncodePattern missing");
                if (hasMethodCall(m, cn.name, "isInEncoderMode", "()Z")) return;
                LabelNode ok = new LabelNode(), fail = new LabelNode();
                InsnList g = new InsnList();
                // if (!isInEncoderMode() || inputs == null || inputs.length < 1 || inputs[0] == null || inputs[0].isEmpty() || inputs.length > 1 + recipe.getAdditives().size()) return;
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isInEncoderMode", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, fail));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new JumpInsnNode(Opcodes.IFNULL, fail));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new InsnNode(Opcodes.ARRAYLENGTH));
                g.add(new InsnNode(Opcodes.ICONST_1));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPLT, fail));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.AALOAD));
                g.add(new JumpInsnNode(Opcodes.IFNULL, fail));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.AALOAD));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, fail));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new InsnNode(Opcodes.ARRAYLENGTH));
                g.add(new InsnNode(Opcodes.ICONST_1));
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/github/xfacthd/framedblocks/common/crafting/saw/FramingSawRecipe", "getAdditives", "()Ljava/util/List;", false));
                g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                g.add(new InsnNode(Opcodes.IADD));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPLE, ok));
                g.add(fail);
                g.add(frameFull(new Object[]{cn.name, "io/github/xfacthd/framedblocks/common/crafting/saw/FramingSawRecipe", "[Lnet/minecraft/world/item/ItemStack;"}, new Object[]{}));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(ok);
                g.add(frameFull(new Object[]{cn.name, "io/github/xfacthd/framedblocks/common/crafting/saw/FramingSawRecipe", "[Lnet/minecraft/world/item/ItemStack;"}, new Object[]{}));
                m.instructions.insertBefore(m.instructions.getFirst(), g);
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/common/compat/ae2/FramingSawCraftingMachine.class" -> {
                MethodNode m = findMethod(cn, "pushPattern", "(Lappeng/api/crafting/IPatternDetails;[Lappeng/api/stacks/KeyCounter;Lnet/minecraft/core/Direction;)Z");
                if (m == null) die("FramingSawCraftingMachine.pushPattern missing");
                if (hasMethodCall(m, "io/github/xfacthd/framedblocks/common/blockentity/special/PoweredFramingSawBlockEntity", "getSelectedRecipe", null)
                        && countIntCheck(m, 4) >= 2 && hasFieldRef(m, cn.name, "blockEntity", null)) {
                    // Check if already rewritten by verifying `if (inputs.length > 4)` guard exists
                    boolean hasLenGuard = false;
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.ARRAYLENGTH) {
                            AbstractInsnNode c4 = nextReal(n);
                            AbstractInsnNode j = c4 != null ? nextReal(c4) : null;
                            if (c4 != null && c4.getOpcode() == Opcodes.ICONST_4 && j != null && j.getOpcode() == Opcodes.IF_ICMPLE) {
                                hasLenGuard = true;
                                break;
                            }
                        }
                    }
                    if (hasLenGuard) return;
                }
                // Clean, verified rewrite preserving exact AE2/NF26.4 descriptors:
                // - Reject inputs.length > 4
                // - Save prevRecipe before selectRecipe
                // - Track ok flag; only remove from KeyCounter & commit when inserted == count
                // - Restore prevRecipe and return false on failure
                clearExceptionsAndCode(m);
                String pd = "io/github/xfacthd/framedblocks/common/compat/ae2/FramingSawPatternDetails";
                String pfs = "io/github/xfacthd/framedblocks/common/blockentity/special/PoweredFramingSawBlockEntity";
                String rh = "net/neoforged/neoforge/transfer/ResourceHandler";
                String ir = "net/neoforged/neoforge/transfer/item/ItemResource";
                String kc = "appeng/api/stacks/KeyCounter";
                String ent = "it/unimi/dsi/fastutil/objects/Object2LongMap$Entry";
                String ak = "appeng/api/stacks/AEItemKey";
                String aek = "appeng/api/stacks/AEKey";
                String tx = "net/neoforged/neoforge/transfer/transaction/Transaction";
                String txc = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
                String holder = "net/minecraft/world/item/crafting/RecipeHolder";
                String stk = "net/minecraft/world/item/ItemStack";

                InsnList ins = m.instructions;
                LabelNode retFalse = new LabelNode();
                LabelNode afterInputEmpty = new LabelNode();
                LabelNode loop1 = new LabelNode(), loop1Next = new LabelNode(), loop1End = new LabelNode();
                LabelNode checkLen = new LabelNode(), notEmptySlot = new LabelNode(), isItemKey = new LabelNode();
                LabelNode loop2 = new LabelNode(), loop2Next = new LabelNode(), loop2End = new LabelNode();
                LabelNode doCommit = new LabelNode(), doClose = new LabelNode(), doReturn = new LabelNode();
                LabelNode tryStart = new LabelNode(), tryEnd = new LabelNode(), catchLbl = new LabelNode();
                LabelNode catchClose = new LabelNode(), catchEnd = new LabelNode();
                LabelNode supStart = new LabelNode(), supEnd = new LabelNode(), supCatch = new LabelNode();

                // 0:this, 1:pattern, 2:inputs, 3:dir
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, pd));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
                ins.add(new InsnNode(Opcodes.ICONST_4));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPLE, checkLen));
                ins.add(retFalse);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction"}, new Object[]{}));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));

                ins.add(checkLen);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction"}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, pd));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 4)); // details

                // if (!be.isInputEmpty() && !details.getRecipe().equals(be.getSelectedRecipe())) return false;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "isInputEmpty", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, afterInputEmpty));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pd, "getRecipe", "()L" + holder + ";", false));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "getSelectedRecipe", "()L" + holder + ";", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, holder, "equals", "(Ljava/lang/Object;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, afterInputEmpty));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));

                ins.add(afterInputEmpty);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "getItemHandler", "()Lio/github/xfacthd/framedblocks/common/capability/item/RecipeInputItemResourceHandler;", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 5)); // inv
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 6)); // i

                // Pre-check loop 0..3
                ins.add(loop1);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new InsnNode(Opcodes.ICONST_4));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loop1End));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", true));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ir));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 7)); // existing
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPLT, notEmptySlot));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "isEmpty", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, loop1Next));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));

                ins.add(notEmptySlot);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, Opcodes.INTEGER, ir}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, kc, "getFirstEntry", "()L" + ent + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 8)); // entry
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, loop1Next));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getKey", "()Ljava/lang/Object;", true));
                ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, ak));
                ins.add(new JumpInsnNode(Opcodes.IFNE, isItemKey));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));

                ins.add(isItemKey);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, Opcodes.INTEGER, ir, ent}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getKey", "()Ljava/lang/Object;", true));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ak));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 9)); // itemKey
                ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "isEmpty", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, loop1Next));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "toStack", "()L" + stk + ";", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ak, "matches", "(L" + stk + ";)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "getAmountAsInt", "(I)I", true));
                ins.add(new InsnNode(Opcodes.I2L));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getLongValue", "()J", true));
                ins.add(new InsnNode(Opcodes.LADD));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "getMaxStackSize", "()I", false));
                ins.add(new InsnNode(Opcodes.I2L));
                ins.add(new InsnNode(Opcodes.LCMP));
                ins.add(new JumpInsnNode(Opcodes.IFGT, retFalse));

                ins.add(loop1Next);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(6, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, loop1));

                ins.add(loop1End);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh}, new Object[]{}));
                // RecipeHolder prevRecipe = be.getSelectedRecipe();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "getSelectedRecipe", "()L" + holder + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 6)); // prevRecipe
                // be.selectRecipe(details.getRecipe());
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pd, "getRecipe", "()L" + holder + ";", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "selectRecipe", "(L" + holder + ";)V", false));

                // boolean ok = true; Transaction tx = Transaction.open(null);
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 7)); // ok
                ins.add(new InsnNode(Opcodes.ACONST_NULL));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, tx, "open", "(L" + txc + ";)L" + tx + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 8)); // tx

                ins.add(tryStart);
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 9)); // i
                ins.add(loop2);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loop2End));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, kc, "getFirstEntry", "()L" + ent + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 10)); // entry
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, loop2Next));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getLongValue", "()J", true));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 11)); // count
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getKey", "()Ljava/lang/Object;", true));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ak));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ak, "toStack", "(I)L" + stk + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 12)); // stack
                ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ir, "of", "(L" + stk + ";)L" + ir + ";", false));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "insert", "(ILnet/neoforged/neoforge/transfer/resource/Resource;IL" + txc + ";)I", true));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, loop2Next));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 7)); // ok = false
                ins.add(new JumpInsnNode(Opcodes.GOTO, loop2End));
                // Do not mutate KeyCounter yet until all inserts succeed; loop3 removes after loop2 succeeds
                ins.add(loop2Next);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(9, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, loop2));

                ins.add(loop2End);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, doClose));
                // All inserts succeeded -> remove from KeyCounters & commit!
                LabelNode loop3 = new LabelNode(), loop3Next = new LabelNode(), loop3End = new LabelNode();
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 9));
                ins.add(loop3);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loop3End));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, kc, "getFirstEntry", "()L" + ent + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 10));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, loop3Next));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getLongValue", "()J", true));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 11));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ent, "getKey", "()Ljava/lang/Object;", true));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, aek));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
                ins.add(new InsnNode(Opcodes.I2L));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, kc, "remove", "(L" + aek + ";J)V", false));
                ins.add(loop3Next);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx, Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(9, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, loop3));
                ins.add(loop3End);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx}, new Object[]{}));
                ins.add(doCommit);
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "commit", "()V", false));
                ins.add(tryEnd);

                ins.add(doClose);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, doReturn));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
                ins.add(new JumpInsnNode(Opcodes.GOTO, doReturn));

                ins.add(catchLbl);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx}, new Object[]{"java/lang/Throwable"}));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 9));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, catchEnd));
                ins.add(supStart);
                ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
                ins.add(supEnd);
                ins.add(new JumpInsnNode(Opcodes.GOTO, catchEnd));
                ins.add(supCatch);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx, "java/lang/Throwable"}, new Object[]{"java/lang/Throwable"}));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 10));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
                ins.add(catchEnd);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx, "java/lang/Throwable"}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "selectRecipe", "(L" + holder + ";)V", false));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
                ins.add(new InsnNode(Opcodes.ATHROW));

                ins.add(doReturn);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
                LabelNode okRet = new LabelNode();
                ins.add(new JumpInsnNode(Opcodes.IFNE, okRet));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + pfs + ";"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pfs, "selectRecipe", "(L" + holder + ";)V", false));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(okRet);
                ins.add(frameFull(new Object[]{cn.name, "appeng/api/crafting/IPatternDetails", "[L" + kc + ";", "net/minecraft/core/Direction", pd, rh, holder, Opcodes.INTEGER, tx}, new Object[]{}));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IRETURN));

                m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/Throwable"));
                m.tryCatchBlocks.add(new TryCatchBlockNode(supStart, supEnd, supCatch, "java/lang/Throwable"));
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/common/blockentity/special/PoweredFramingSawBlockEntity.class" -> {
                MethodNode ivi = findMethod(cn, "isValidItem", null);
                MethodNode tick = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lio/github/xfacthd/framedblocks/common/blockentity/special/PoweredFramingSawBlockEntity;)V");
                if (ivi == null || tick == null) die("PoweredFramingSawBlockEntity missing methods");
                boolean c = false;
                // 1. Null-guard this.cache in isValidItem
                if (!hasInsnSeqNullCheckCache(ivi)) {
                    for (AbstractInsnNode n = ivi.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("cache")) {
                            AbstractInsnNode aload0 = prevReal(n);
                            LabelNode ok = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cache", fi.desc));
                            g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                            g.add(new InsnNode(Opcodes.ICONST_0));
                            g.add(new InsnNode(Opcodes.IRETURN));
                            g.add(ok);
                            g.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource"}, new Object[]{}));
                            ivi.instructions.insertBefore(aload0, g);
                            c = true;
                            break;
                        }
                    }
                }
                // 2. Wrap internalAccess=true..internalAccess=false in tick() with try/finally resetting inhibitUpdate & internalAccess
                boolean hasFinally = false;
                for (TryCatchBlockNode tcb : tick.tryCatchBlocks) {
                    if (tcb.type == null) { hasFinally = true; break; }
                }
                if (!hasFinally) {
                    AbstractInsnNode setTrue = null, setFalse = null;
                    for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("internalAccess")) {
                            AbstractInsnNode p = prevReal(n);
                            if (p != null && p.getOpcode() == Opcodes.ICONST_1) setTrue = n;
                            else if (p != null && p.getOpcode() == Opcodes.ICONST_0) setFalse = n;
                        }
                    }
                    if (setTrue == null || setFalse == null) die("PoweredFramingSawBlockEntity.tick internalAccess bounds missing");
                    LabelNode fStart = new LabelNode(), fEnd = new LabelNode(), fHandler = new LabelNode();
                    tick.instructions.insert(setTrue, fStart);
                    tick.instructions.insertBefore(prevReal(prevReal(setFalse)), fEnd);
                    InsnList handler = new InsnList();
                    handler.add(fHandler);
                    handler.add(frameFull(new Object[]{
                        "net/minecraft/world/level/Level",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/level/block/state/BlockState",
                        cn.name,
                        "net/neoforged/neoforge/transfer/item/ItemResource"
                    }, new Object[]{"java/lang/Throwable"}));
                    handler.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    handler.add(new InsnNode(Opcodes.ICONST_0));
                    handler.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "inhibitUpdate", "Z"));
                    handler.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    handler.add(new InsnNode(Opcodes.ICONST_0));
                    handler.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "internalAccess", "Z"));
                    handler.add(new InsnNode(Opcodes.ATHROW));
                    tick.instructions.add(handler);
                    tick.tryCatchBlocks.add(new TryCatchBlockNode(fStart, fEnd, fHandler, null));
                    c = true;
                }
                if (c) changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/screen/saw/FramingSawScreen.class" -> {
                MethodNode gra = findMethod(cn, "getRecipeAt", "(DD)Lio/github/xfacthd/framedblocks/client/screen/saw/FramingSawScreen$PointedRecipe;");
                MethodNode asr = findMethod(cn, "acceptSearchResult", "(Ljava/util/List;)V");
                if (gra == null || asr == null) die("FramingSawScreen missing methods");
                boolean c = false;
                // 1. getRecipeAt: IFLE (idx <= 0) -> IFLT (idx < 0)
                for (AbstractInsnNode n = gra.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.IFLE && n instanceof JumpInsnNode ji) {
                        ji.setOpcode(Opcodes.IFLT);
                        c = true;
                        break;
                    }
                }
                // 2. acceptSearchResult: guard getRecipes().get(selectedRecipeIndex) against -1 / out-of-bounds
                if (!hasMethodCall(asr, cn.name, "oalgo$isSelectedRecipeInRange", null)) {
                    for (AbstractInsnNode n = asr.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("get") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                            // Find preceding `getSelectedRecipeIndex()`
                            AbstractInsnNode sel = prevReal(n);
                            if (sel instanceof MethodInsnNode sm && sm.name.equals("getSelectedRecipeIndex")) {
                                // Replace `allRecipes.get(idx)` call check by inserting helper call before `if (hasEffectiveSearchQuery && ...)`
                                // Find JumpInsnNode right after `filteredRecipes.contains(...)` (IFEQ elseBranch)
                                AbstractInsnNode contCall = nextReal(n);
                                AbstractInsnNode ifeq = contCall != null ? nextReal(contCall) : null;
                                if (ifeq instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                                    // Replace `list.get(idx)` with `oalgo$safeGet(list, idx)`!
                                    MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                                            "oalgo$safeGet", "(Ljava/util/List;I)Ljava/lang/Object;", null, null);
                                    LabelNode bad = new LabelNode();
                                    helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                                    helper.instructions.add(new JumpInsnNode(Opcodes.IFLT, bad));
                                    helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                                    helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                    helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                                    helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, bad));
                                    helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                    helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                                    helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                                    helper.instructions.add(new InsnNode(Opcodes.ARETURN));
                                    helper.instructions.add(bad);
                                    helper.instructions.add(frameFull(new Object[]{"java/util/List", Opcodes.INTEGER}, new Object[]{}));
                                    helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                                    helper.instructions.add(new InsnNode(Opcodes.ARETURN));
                                    cn.methods.add(helper);
                                    asr.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeGet", "(Ljava/util/List;I)Ljava/lang/Object;", false));
                                    c = true;
                                    break;
                                }
                            }
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/screen/saw/PoweredFramingSawScreen.class" -> {
                MethodNode m = findMethod(cn, "getTargetStackArea", "()Lnet/minecraft/client/renderer/Rect2i;");
                if (m == null) die("PoweredFramingSawScreen.getTargetStackArea missing");
                if (hasMethodCall(m, "net/minecraft/client/renderer/Rect2i", "<init>", "(IIII)V")) {
                    // Check if already passing 16, 16
                    int s16 = 0;
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 16) s16++;
                    }
                    if (s16 == 2 && !hasInsnOpcode(m, Opcodes.IADD)) return;
                    clearExceptionsAndCode(m);
                    m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/renderer/Rect2i"));
                    m.instructions.add(new InsnNode(Opcodes.DUP));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "targetStackX", "I"));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "targetStackY", "I"));
                    m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                    m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/renderer/Rect2i", "<init>", "(IIII)V", false));
                    m.instructions.add(new InsnNode(Opcodes.ARETURN));
                    changed[0] = true;
                }
            }
            case "io/github/xfacthd/framedblocks/common/menu/PoweredFramingSawMenu$RecipeIndexDataSlot.class" -> {
                MethodNode m = findMethod(cn, "set", "(I)V");
                if (m == null) die("RecipeIndexDataSlot.set missing");
                if (hasMethodCall(m, "java/util/List", "size", "()I")) return;
                clearExceptionsAndCode(m);
                String menu = "io/github/xfacthd/framedblocks/common/menu/PoweredFramingSawMenu";
                String cache = "io/github/xfacthd/framedblocks/common/crafting/saw/FramingSawRecipeCache";
                String holder = "net/minecraft/world/item/crafting/RecipeHolder";
                LabelNode outOfBounds = new LabelNode(), doSet = new LabelNode();
                InsnList ins = m.instructions;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "index", "I"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + menu + ";"));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ins.add(new JumpInsnNode(Opcodes.IFLT, outOfBounds));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + menu + ";"));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, menu, "cache", "L" + cache + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cache, "getRecipes", "()Ljava/util/List;", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, outOfBounds));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, holder));
                ins.add(new JumpInsnNode(Opcodes.GOTO, doSet));
                ins.add(outOfBounds);
                ins.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{menu}));
                ins.add(new InsnNode(Opcodes.ACONST_NULL));
                ins.add(doSet);
                ins.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{menu, holder}));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, menu, "handleRecipeChange", "(L" + holder + ";)V", false));
                ins.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/screen/PaintRollerScreen.class" -> {
                MethodNode init = findMethod(cn, "<init>", null);
                MethodNode ms = findMethod(cn, "mouseScrolled", "(DDDD)Z");
                if (init == null || ms == null) die("PaintRollerScreen missing methods");
                boolean c = false;
                if (!hasMethodCall(init, "java/lang/Math", "max", "(II)I")) {
                    for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("maxScrollOffset")) {
                            InsnList g = new InsnList();
                            g.add(new InsnNode(Opcodes.ICONST_0));
                            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                            init.instructions.insertBefore(n, g);
                            c = true;
                            break;
                        }
                    }
                }
                if (!hasFieldRef(ms, cn.name, "needScroller", "Z")) {
                    for (AbstractInsnNode n = ms.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.name.equals("listArea")) {
                            // Find the jump (IFEQ elseBranch) right after listArea.contains(...)
                            AbstractInsnNode q = n;
                            JumpInsnNode elseJump = null;
                            for (int k = 0; k < 10 && q != null; k++, q = nextReal(q)) {
                                if (q instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                                    elseJump = ji;
                                    break;
                                }
                            }
                            if (elseJump != null) {
                                InsnList g = new InsnList();
                                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "needScroller", "Z"));
                                g.add(new JumpInsnNode(Opcodes.IFEQ, elseJump.label));
                                ms.instructions.insertBefore(ms.instructions.getFirst(), g);
                                c = true;
                                break;
                            }
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/util/ClientTaskQueue.class" -> {
                MethodNode enq = findMethod(cn, "enqueueClientTask", "(JLjava/lang/Runnable;)V");
                MethodNode tick = findMethod(cn, "onClientTick", null);
                if (enq == null || tick == null) die("ClientTaskQueue missing methods");
                String lvl = "net/minecraft/client/multiplayer/ClientLevel";
                String rk = "net/minecraft/resources/ResourceKey";
                MethodNode existing = findMethod(cn, "oalgo$syncDim", null);
                if (existing != null && existing.desc.equals("()L" + lvl + ";")) return;
                if (existing != null) {
                    // Upgrade previous Level return type to ClientLevel so enqueueClientTask stack frame matches getGameTime()
                    existing.desc = "()L" + lvl + ";";
                    for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")) mi.owner = lvl;
                        if (n instanceof FrameNode fn && fn.local != null) {
                            for (int i = 0; i < fn.local.size(); i++) {
                                if ("net/minecraft/world/level/Level".equals(fn.local.get(i))) fn.local.set(i, lvl);
                            }
                        }
                    }
                    for (MethodNode mn : new MethodNode[]{enq, tick}) {
                        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("oalgo$syncDim")) {
                                mi.desc = "()L" + lvl + ";";
                            }
                            if (n instanceof FrameNode fn && fn.stack != null) {
                                for (int i = 0; i < fn.stack.size(); i++) {
                                    if ("net/minecraft/world/level/Level".equals(fn.stack.get(i))) fn.stack.set(i, lvl);
                                }
                            }
                        }
                    }
                    changed[0] = true;
                    return;
                }
                // Add helper oalgo$syncDim() -> returns current ClientLevel or null, updating lastDimension and clearing stale tasks on dim change
                MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$syncDim", "()L" + lvl + ";", null, null);
                LabelNode notNull = new LabelNode(), sameDim = new LabelNode();
                helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
                helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                helper.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "lastDimension", "L" + rk + ";"));
                helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "tasks", "Ljava/util/List;"));
                helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                helper.instructions.add(new InsnNode(Opcodes.ARETURN));
                helper.instructions.add(notNull);
                helper.instructions.add(frameFull(new Object[]{lvl}, new Object[]{}));
                helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvl, "dimension", "()L" + rk + ";", false));
                helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lastDimension", "L" + rk + ";"));
                helper.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, sameDim));
                helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                helper.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "lastDimension", "L" + rk + ";"));
                helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "tasks", "Ljava/util/List;"));
                helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                helper.instructions.add(sameDim);
                helper.instructions.add(frameFull(new Object[]{lvl, rk}, new Object[]{}));
                helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                helper.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(helper);

                // In enqueueClientTask: call oalgo$syncDim() in else branch; if null return!
                for (AbstractInsnNode n = enq.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("level")) {
                        AbstractInsnNode mcCall = prevReal(n);
                        LabelNode lvlOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$syncDim", "()L" + lvl + ";", false));
                        g.add(new InsnNode(Opcodes.DUP));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lvlOk));
                        g.add(new InsnNode(Opcodes.POP));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(lvlOk);
                        g.add(frameFull(new Object[]{Opcodes.LONG, "java/lang/Runnable"}, new Object[]{lvl}));
                        enq.instructions.insertBefore(mcCall, g);
                        enq.instructions.remove(mcCall);
                        enq.instructions.remove(n);
                        break;
                    }
                }
                // At HEAD of onClientTick: always call oalgo$syncDim()
                InsnList tg = new InsnList();
                tg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$syncDim", "()L" + lvl + ";", false));
                tg.add(new InsnNode(Opcodes.POP));
                tick.instructions.insertBefore(tick.instructions.getFirst(), tg);
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/net/ClientNetworkHandler.class" -> {
                MethodNode m = findMethod(cn, "handleOpenSignScreen", null);
                if (m == null) die("ClientNetworkHandler.handleOpenSignScreen missing");
                if (hasInsnOpcode(m, Opcodes.IFNONNULL)) return;
                // Null-check Minecraft.getInstance().level right at HEAD
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(ok);
                g.add(frameFull(new Object[]{
                    "io/github/xfacthd/framedblocks/common/net/payload/clientbound/ClientboundOpenSignScreenPayload",
                    "net/neoforged/neoforge/network/handling/IPayloadContext"
                }, new Object[]{}));
                m.instructions.insertBefore(m.instructions.getFirst(), g);
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/render/block/FramedChestRenderer.class" -> {
                MethodNode m = findMethod(cn, "addClosedChest", "(Lnet/minecraft/core/BlockPos;J)V");
                if (m == null) die("FramedChestRenderer.addClosedChest missing");
                if (hasMethodCall(m, "it/unimi/dsi/fastutil/longs/Long2LongLinkedOpenHashMap", "putAndMoveToLast", "(JJ)J")
                        && findMethod(cn, "oalgo$clearClosedChests", "()V") != null) return;
                if (findMethod(cn, "oalgo$clearClosedChests", "()V") == null) {
                    MethodNode clr = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearClosedChests", "()V", null, null);
                    clr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CLOSED_CHESTS", "Lit/unimi/dsi/fastutil/longs/Long2LongMap;"));
                    clr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2LongMap", "clear", "()V", true));
                    clr.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(clr);
                    changed[0] = true;
                }
                if (hasMethodCall(m, "it/unimi/dsi/fastutil/longs/Long2LongLinkedOpenHashMap", "putAndMoveToLast", "(JJ)J")) return;
                clearExceptionsAndCode(m);
                String hm = "it/unimi/dsi/fastutil/longs/Long2LongLinkedOpenHashMap";
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CLOSED_CHESTS", "Lit/unimi/dsi/fastutil/longs/Long2LongMap;"));
                m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, hm));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "asLong", "()J", false));
                m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hm, "putAndMoveToLast", "(JJ)J", false));
                m.instructions.add(new InsnNode(Opcodes.POP2));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/common/capability/fluid/TankFluidResourceHandler.class" -> {
                MethodNode m = findMethod(cn, "deserialize", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
                if (m == null) die("TankFluidResourceHandler.deserialize missing");
                if (hasMethodCall(m, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;")) return;
                clearExceptionsAndCode(m);
                String vi = "net/minecraft/world/level/storage/ValueInput";
                String fs = "net/neoforged/neoforge/fluids/FluidStack";
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Lnet/minecraft/core/NonNullList;"));
                m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new LdcInsnNode("fluid"));
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, fs, "OPTIONAL_CODEC", "Lcom/mojang/serialization/Codec;"));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vi, "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, fs, "EMPTY", "L" + fs + ";"));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, fs));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
                m.instructions.add(new InsnNode(Opcodes.POP));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/client/render/block/FramedTankRenderer.class" -> {
                MethodNode m = findMethod(cn, "extractRenderState",
                        "(Lio/github/xfacthd/framedblocks/common/blockentity/special/FramedTankBlockEntity;Lio/github/xfacthd/framedblocks/client/render/block/state/FramedTankRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
                if (m == null) die("FramedTankRenderer.extractRenderState missing");
                String rs = "io/github/xfacthd/framedblocks/client/render/block/state/FramedTankRenderState";
                // Pre-clear fluidModel = null and fluidAmount = 0 right after super.extractRenderState(...)
                boolean already = false;
                AbstractInsnNode afterSuper = null;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("extractRenderState")) {
                        afterSuper = n;
                        AbstractInsnNode q = nextReal(n);
                        if (q instanceof VarInsnNode vi && vi.var == 2) already = true;
                        break;
                    }
                }
                if (already) return;
                if (afterSuper == null) die("FramedTankRenderer super.extractRenderState missing");
                InsnList clr = new InsnList();
                clr.add(new VarInsnNode(Opcodes.ALOAD, 2));
                clr.add(new InsnNode(Opcodes.ACONST_NULL));
                clr.add(new FieldInsnNode(Opcodes.PUTFIELD, rs, "fluidModel", "Lnet/minecraft/client/renderer/block/FluidModel;"));
                clr.add(new VarInsnNode(Opcodes.ALOAD, 2));
                clr.add(new InsnNode(Opcodes.ICONST_0));
                clr.add(new FieldInsnNode(Opcodes.PUTFIELD, rs, "fluidAmount", "I"));
                m.instructions.insert(afterSuper, clr);
                changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/common/menu/CamoApplicatorMenu.class" -> {
                MethodNode m = findMethod(cn, "setSelectedSlot", "(I)V");
                if (m == null) die("CamoApplicatorMenu.setSelectedSlot missing");
                if (!hasMethodCall(m, "java/util/Objects", "checkIndex", "(II)I")) return;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("checkIndex")) {
                        AbstractInsnNode bip16 = prevReal(n);
                        AbstractInsnNode iload = bip16 != null ? prevReal(bip16) : null;
                        AbstractInsnNode pop = nextReal(n);
                        LabelNode bad = new LabelNode(), ok = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                        g.add(new JumpInsnNode(Opcodes.IFLT, bad));
                        g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                        g.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                        g.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ok));
                        g.add(bad);
                        g.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{}));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(ok);
                        g.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{}));
                        m.instructions.insertBefore(iload, g);
                        m.instructions.remove(iload);
                        m.instructions.remove(bip16);
                        m.instructions.remove(n);
                        if (pop != null && pop.getOpcode() == Opcodes.POP) m.instructions.remove(pop);
                        changed[0] = true;
                        break;
                    }
                }
            }
            case "io/github/xfacthd/framedblocks/client/util/ClientEventHandler.class" -> {
                MethodNode m = findMethod(cn, "onClientDisconnect", "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
                if (m == null) die("ClientEventHandler.onClientDisconnect missing");
                String fcr = "io/github/xfacthd/framedblocks/client/render/block/FramedChestRenderer";
                if (hasMethodCall(m, fcr, "oalgo$clearClosedChests", "()V")) return;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("clearBiomeReference")) {
                        m.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, fcr, "oalgo$clearClosedChests", "()V", false));
                        changed[0] = true;
                        break;
                    }
                }
            }
            case "io/github/xfacthd/framedblocks/api/camo/resource/ResourceCamoContainerFactory.class" -> {
                MethodNode m = findMethod(cn, "applyCamo", "(Lnet/neoforged/neoforge/transfer/access/ItemAccess;Lnet/minecraft/world/entity/player/Player;ZZ)Lio/github/xfacthd/framedblocks/api/camo/resource/ResourceCamoContainer;");
                if (m == null) die("ResourceCamoContainerFactory.applyCamo missing");
                int cnt = 0;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 1000) {
                        m.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                        m.instructions.set(n, new FieldInsnNode(Opcodes.GETFIELD, cn.name, "resourceAmount", "I"));
                        cnt++;
                    }
                    n = next;
                }
                if (cnt > 0) changed[0] = true;
            }
            case "io/github/xfacthd/framedblocks/common/item/FramedBlueprintItem.class" -> {
                MethodNode m = findMethod(cn, "checkMissingMaterials", "(Lnet/minecraft/world/entity/player/Player;Lio/github/xfacthd/framedblocks/api/blueprint/BlueprintData;)Z");
                if (m == null) die("FramedBlueprintItem.checkMissingMaterials missing");
                if (hasMethodCall(m, cn.name, "oalgo$collectAggregatedMissing", null)) return;
                // Add helper that aggregates required counts per Item using LinkedHashMap<Item, Integer>
                MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                        "oalgo$collectAggregatedMissing",
                        "(Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)Ljava/util/List;", null, null);
                InsnList hi = helper.instructions;
                String lm = "java/util/LinkedHashMap";
                String al = "java/util/ArrayList";
                String stk = "net/minecraft/world/item/ItemStack";
                String item = "net/minecraft/world/item/Item";
                // LinkedHashMap<Item, Integer> totals = new LinkedHashMap<>();
                // LinkedHashMap<Item, ItemStack> samples = new LinkedHashMap<>();
                hi.add(new TypeInsnNode(Opcodes.NEW, lm));
                hi.add(new InsnNode(Opcodes.DUP));
                hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, lm, "<init>", "()V", false));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hi.add(new TypeInsnNode(Opcodes.NEW, lm));
                hi.add(new InsnNode(Opcodes.DUP));
                hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, lm, "<init>", "()V", false));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
                LabelNode l1 = new LabelNode(), l1End = new LabelNode();
                hi.add(l1);
                hi.add(frameFull(new Object[]{"net/minecraft/world/entity/player/Player", "java/util/List", lm, lm, "java/util/Iterator"}, new Object[]{}));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                hi.add(new JumpInsnNode(Opcodes.IFEQ, l1End));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(Opcodes.CHECKCAST, stk));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stk, "isEmpty", "()Z", false));
                hi.add(new JumpInsnNode(Opcodes.IFNE, l1));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stk, "getItem", "()L" + item + ";", false));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
                hi.add(new InsnNode(Opcodes.ICONST_0));
                hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lm, "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stk, "getCount", "()I", false));
                hi.add(new InsnNode(Opcodes.IADD));
                hi.add(new VarInsnNode(Opcodes.ISTORE, 7));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
                hi.add(new VarInsnNode(Opcodes.ILOAD, 7));
                hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lm, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                hi.add(new InsnNode(Opcodes.POP));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lm, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                hi.add(new InsnNode(Opcodes.POP));
                hi.add(new JumpInsnNode(Opcodes.GOTO, l1));
                hi.add(l1End);
                hi.add(frameFull(new Object[]{"net/minecraft/world/entity/player/Player", "java/util/List", lm, lm}, new Object[]{}));

                // ArrayList<ItemStack> missing = new ArrayList<>();
                hi.add(new TypeInsnNode(Opcodes.NEW, al));
                hi.add(new InsnNode(Opcodes.DUP));
                hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, al, "<init>", "()V", false));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lm, "entrySet", "()Ljava/util/Set;", false));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
                LabelNode l2 = new LabelNode(), l2End = new LabelNode();
                hi.add(l2);
                hi.add(frameFull(new Object[]{"net/minecraft/world/entity/player/Player", "java/util/List", lm, lm, al, "java/util/Iterator"}, new Object[]{}));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                hi.add(new JumpInsnNode(Opcodes.IFEQ, l2End));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(Opcodes.CHECKCAST, item));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 7));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                hi.add(new VarInsnNode(Opcodes.ISTORE, 8));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "countItem", "(L" + item + ";)I", false));
                hi.add(new VarInsnNode(Opcodes.ILOAD, 8));
                hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, l2));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                hi.add(new TypeInsnNode(Opcodes.CHECKCAST, stk));
                hi.add(new VarInsnNode(Opcodes.ILOAD, 8));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stk, "copyWithCount", "(I)L" + stk + ";", false));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, al, "add", "(Ljava/lang/Object;)Z", false));
                hi.add(new InsnNode(Opcodes.POP));
                hi.add(new JumpInsnNode(Opcodes.GOTO, l2));
                hi.add(l2End);
                hi.add(frameFull(new Object[]{"net/minecraft/world/entity/player/Player", "java/util/List", lm, lm, al}, new Object[]{}));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hi.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(helper);

                // Replace the `ArrayList missingMaterials = new ArrayList(); for (stack : materials) ...` block with call to helper
                AbstractInsnNode startLoop = null, endLoop = null;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(al)) {
                        startLoop = n;
                    }
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("isEmpty")) {
                        endLoop = prevReal(n); // aload missingMaterials
                        break;
                    }
                }
                if (startLoop == null || endLoop == null) die("FramedBlueprintItem loop bounds not found");
                VarInsnNode missLoad = (VarInsnNode) endLoop;
                int missVar = missLoad.var;
                // Find materials list var from preceding collectMaterials
                int matVar = -1;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("collectMaterials")) {
                        if (nextReal(n) instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                            matVar = vs.var;
                            break;
                        }
                    }
                }
                if (matVar < 0) die("FramedBlueprintItem matVar missing");
                AbstractInsnNode cur = startLoop;
                while (cur != null && cur != endLoop) {
                    AbstractInsnNode nx = cur.getNext();
                    m.instructions.remove(cur);
                    cur = nx;
                }
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new VarInsnNode(Opcodes.ALOAD, matVar));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectAggregatedMissing",
                        "(Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)Ljava/util/List;", false));
                call.add(new VarInsnNode(Opcodes.ASTORE, missVar));
                m.instructions.insertBefore(endLoop, call);
                changed[0] = true;
            }
        }
    }

    static boolean hasInsnOpcode(MethodNode mn, int op) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == op) return true;
        }
        return false;
    }

    static boolean hasInsnSeqNullCheckCache(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("cache")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.IFNONNULL) return true;
            }
        }
        return false;
    }

    static int countIntCheck(MethodNode mn, int v) {
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (v == 4 && n.getOpcode() == Opcodes.ICONST_4) c++;
        }
        return c;
    }

    // ==================== SUPERMARTIJN642 ====================
    static void patchSuperMartijn642(String rel, ClassNode cn, boolean[] changed) {
        switch (rel) {
            case "com/supermartijn642/core/mixin/PictureInPictureRendererPoolMixin.class" -> {
                FieldNode f = findField(cn, "renderersThisFrame", "Lit/unimi/dsi/fastutil/objects/Object2ObjectMap;");
                if (f == null) die("PictureInPictureRendererPoolMixin.renderersThisFrame missing");
                boolean c = false;
                boolean hasShadow = false;
                if (f.visibleAnnotations != null) {
                    for (AnnotationNode an : f.visibleAnnotations) {
                        if ("Lorg/spongepowered/asm/mixin/Shadow;".equals(an.desc)) { hasShadow = true; break; }
                    }
                }
                if (!hasShadow) {
                    if (f.visibleAnnotations == null) f.visibleAnnotations = new ArrayList<>();
                    f.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Shadow;"));
                    c = true;
                }
                MethodNode init = findMethod(cn, "<init>", "()V");
                if (init != null) {
                    for (AbstractInsnNode n = init.instructions.getFirst(); n != null; ) {
                        AbstractInsnNode nxt = n.getNext();
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("renderersThisFrame")) {
                            AbstractInsnNode inv = prevReal(n);
                            AbstractInsnNode dup = inv != null ? prevReal(inv) : null;
                            AbstractInsnNode nw = dup != null ? prevReal(dup) : null;
                            AbstractInsnNode al0 = nw != null ? prevReal(nw) : null;
                            if (al0 != null && nw != null && dup != null && inv != null) {
                                init.instructions.remove(al0);
                                init.instructions.remove(nw);
                                init.instructions.remove(dup);
                                init.instructions.remove(inv);
                                init.instructions.remove(n);
                                c = true;
                            }
                        }
                        n = nxt;
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/core/render/MutableCustomItemRendererContext.class" -> {
                boolean c = false;
                MethodNode ps = findMethod(cn, "poseStack", "()Lcom/mojang/blaze3d/vertex/PoseStack;");
                MethodNode pl = findMethod(cn, "packedLight", "()I");
                MethodNode po = findMethod(cn, "packedBreakingOverlay", "()I");
                if (ps == null || pl == null || po == null) die("MutableCustomItemRendererContext missing getters");
                if (!hasFieldRef(ps, cn.name, "poseStack", "Lcom/mojang/blaze3d/vertex/PoseStack;")) {
                    clearExceptionsAndCode(ps);
                    ps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ps.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "poseStack", "Lcom/mojang/blaze3d/vertex/PoseStack;"));
                    ps.instructions.add(new InsnNode(Opcodes.ARETURN));
                    c = true;
                }
                if (!hasFieldRef(pl, cn.name, "packedLight", "I")) {
                    clearExceptionsAndCode(pl);
                    pl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pl.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "packedLight", "I"));
                    pl.instructions.add(new InsnNode(Opcodes.IRETURN));
                    c = true;
                }
                if (!hasFieldRef(po, cn.name, "packedOverlay", "I")) {
                    clearExceptionsAndCode(po);
                    po.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    po.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "packedOverlay", "I"));
                    po.instructions.add(new InsnNode(Opcodes.IRETURN));
                    c = true;
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/core/gui/ItemBaseContainer.class" -> {
                MethodNode ctor = findMethod(cn, "<init>", "(Lcom/supermartijn642/core/gui/BaseContainerType;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Ljava/util/function/Predicate;)V");
                MethodNode lam = findMethod(cn, "lambda$new$1", "(Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;");
                if (ctor == null) die("ItemBaseContainer hand ctor missing");
                if (lam == null && findMethod(cn, "lambda$new$1", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;") != null) return;
                if (lam == null) die("ItemBaseContainer.lambda$new$1 missing");
                lam.desc = "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;";
                clearExceptionsAndCode(lam);
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getItemInHand", "(Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;", false));
                lam.instructions.add(new InsnNode(Opcodes.ARETURN));
                boolean patchedIndy = false;
                for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("get")) {
                        ctor.instructions.insertBefore(indy, new VarInsnNode(Opcodes.ALOAD, 2)); // player before hand? Wait: hand is already on stack!
                        // Remove inserted ALOAD 2 before hand? Better: remove ALOAD 3, push ALOAD 2, ALOAD 3
                        AbstractInsnNode aload2 = indy.getPrevious();
                        AbstractInsnNode aload3 = prevReal(aload2);
                        ctor.instructions.remove(aload2);
                        ctor.instructions.insertBefore(aload3, new VarInsnNode(Opcodes.ALOAD, 2));
                        indy.desc = "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Ljava/util/function/Supplier;";
                        Object[] bsm = indy.bsmArgs.clone();
                        Handle oldH = (Handle) bsm[1];
                        bsm[1] = new Handle(oldH.getTag(), oldH.getOwner(), oldH.getName(),
                                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;",
                                oldH.isInterface());
                        indy.bsmArgs = bsm;
                        patchedIndy = true;
                        break;
                    }
                }
                if (!patchedIndy) die("ItemBaseContainer invokedynamic site missing");
                changed[0] = true;
            }
            case "com/supermartijn642/core/item/BaseItem.class",
                 "com/supermartijn642/core/item/BaseBlockItem.class" -> {
                MethodNode m = findMethod(cn, "resolveRegistryDependencies", "()V");
                if (m == null) die(rel + " resolveRegistryDependencies missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("properties")) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx != null && nx.getOpcode() == Opcodes.IFNONNULL) return;
                        AbstractInsnNode aload0 = prevReal(n);
                        LabelNode ok = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "properties", fi.desc));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new InsnNode(Opcodes.ICONST_1));
                        g.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "resolvedRegistryDependencies", "Z"));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(ok);
                        g.add(frameFull(new Object[]{cn.name, "net/minecraft/resources/Identifier", "net/minecraft/resources/ResourceKey"}, new Object[]{}));
                        m.instructions.insertBefore(aload0, g);
                        changed[0] = true;
                        return;
                    }
                }
                die(rel + " GETFIELD properties not found");
            }
            case "com/supermartijn642/core/gui/GuiGraphicsHelper.class" -> {
                boolean c = false;
                // 1. submitText: guard cutoffPostfix == null before substrByWidth(null, ...)
                MethodNode st = findMethod(cn, "submitText", null);
                if (st == null) die("GuiGraphicsHelper.submitText missing");
                // Repair any previously emitted wrong descriptor on TextProperties.cutoffPostfix (Component, not FormattedText)
                for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                            && fi.owner.equals("com/supermartijn642/core/gui/GuiGraphicsHelper$TextProperties")
                            && fi.name.equals("cutoffPostfix")
                            && fi.desc.equals("Lnet/minecraft/network/chat/FormattedText;")) {
                        fi.desc = "Lnet/minecraft/network/chat/Component;";
                        c = true;
                    }
                }
                if (!hasFieldRef(st, "net/minecraft/network/chat/FormattedText", "EMPTY", "Lnet/minecraft/network/chat/FormattedText;")) {
                    for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.name.equals("cutoffPostfix")) {
                            // Find the 3rd occurrence (inside else branch before substrByWidth(cutoffPostfix, cutoffWidth))
                            AbstractInsnNode nx = nextReal(n);
                            if (nx instanceof VarInsnNode) {
                                AbstractInsnNode nx2 = nextReal(nx);
                                if (nx2 instanceof FieldInsnNode fi2 && fi2.name.equals("textProperties")) {
                                    AbstractInsnNode startSite = prevReal(prevReal(prevReal(n))); // aload font
                                    LabelNode nonNull = new LabelNode(), done = new LabelNode();
                                    AbstractInsnNode astore1 = null;
                                    for (AbstractInsnNode q = n; q != null; q = q.getNext()) {
                                        if (q instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) { astore1 = q; break; }
                                    }
                                    if (astore1 != null) {
                                        // Reuse existing merge label right after astore1 so we never emit duplicate FrameNodes at the same offset
                                        LabelNode existingMerge = null;
                                        for (AbstractInsnNode q = astore1.getNext(); q != null; q = q.getNext()) {
                                            if (q instanceof LabelNode ln) { existingMerge = ln; break; }
                                            if (isReal(q)) break;
                                        }
                                        InsnList g = new InsnList();
                                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "textProperties", "Lcom/supermartijn642/core/gui/GuiGraphicsHelper$TextProperties;"));
                                        g.add(new FieldInsnNode(Opcodes.GETFIELD, "com/supermartijn642/core/gui/GuiGraphicsHelper$TextProperties", "cutoffPostfix", "Lnet/minecraft/network/chat/Component;"));
                                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                                        g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/chat/FormattedText", "EMPTY", "Lnet/minecraft/network/chat/FormattedText;"));
                                        g.add(new VarInsnNode(Opcodes.ASTORE, 1));
                                        g.add(new JumpInsnNode(Opcodes.GOTO, existingMerge != null ? existingMerge : done));
                                        g.add(nonNull);
                                        FrameNode prevF = null;
                                        for (AbstractInsnNode f = startSite.getPrevious(); f != null; f = f.getPrevious()) {
                                            if (f instanceof FrameNode fn) { prevF = fn; break; }
                                        }
                                        if (prevF != null) {
                                            g.add(new FrameNode(Opcodes.F_NEW, prevF.local.size(), prevF.local.toArray(), 0, new Object[0]));
                                        }
                                        st.instructions.insertBefore(startSite, g);
                                        if (existingMerge == null) {
                                            InsnList endL = new InsnList();
                                            endL.add(done);
                                            if (prevF != null) {
                                                endL.add(new FrameNode(Opcodes.F_NEW, prevF.local.size(), prevF.local.toArray(), 0, new Object[0]));
                                            }
                                            st.instructions.insert(astore1, endL);
                                        }
                                        c = true;
                                        break;
                                    }
                                }
                            }
                        }
                    }
                }
                // 2. submitRectangle: fix bottom & right border fills (use y+height-border..y+height and x+width-border..x+width)
                MethodNode sr = findMethod(cn, "submitRectangle", "(FFFFLjava/util/function/Consumer;)V");
                if (sr == null) die("GuiGraphicsHelper.submitRectangle missing");
                int fills = 0;
                for (AbstractInsnNode n = sr.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/gui/GuiGraphicsExtractor") && mi.name.equals("fill")) {
                        fills++;
                    }
                }
                // Rewrite the 4 border fill calls cleanly (replace block from 1st fill's start to RETURN before line 226)
                AbstractInsnNode firstFillStart = null, borderRet = null;
                int seen = 0;
                for (AbstractInsnNode n = sr.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.name.equals("guiGraphics") && firstFillStart == null) {
                        firstFillStart = prevReal(n); // aload 0
                    }
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/gui/GuiGraphicsExtractor") && mi.name.equals("fill")) {
                        seen++;
                        if (seen == 4) {
                            AbstractInsnNode ret = nextReal(n);
                            if (ret != null && ret.getOpcode() == Opcodes.RETURN) borderRet = ret;
                            break;
                        }
                    }
                }
                if (firstFillStart != null && borderRet != null) {
                    // Check if already patched by seeing if 2nd fill uses fload 4 (height)
                    int f4Count = 0;
                    for (AbstractInsnNode q = firstFillStart; q != borderRet; q = q.getNext()) {
                        if (q instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FLOAD && vi.var == 4) f4Count++;
                    }
                    if (f4Count < 3) {
                        AbstractInsnNode cur = firstFillStart;
                        while (cur != null && cur != borderRet) {
                            AbstractInsnNode nx = cur.getNext();
                            sr.instructions.remove(cur);
                            cur = nx;
                        }
                        InsnList b = new InsnList();
                        String gge = "net/minecraft/client/gui/GuiGraphicsExtractor";
                        String gp = "net/minecraft/client/gui/GuiPipeline";
                        // top: (x, y, x+w, y+border)
                        b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiGraphics", "L" + gge + ";"));
                        b.add(new VarInsnNode(Opcodes.ALOAD, 8));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new VarInsnNode(Opcodes.FLOAD, 3)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.IADD));
                        b.add(new VarInsnNode(Opcodes.ILOAD, 7));
                        b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gge, "fill", "(L" + gp + ";IIIII)V", false));
                        // bottom: (x, y+h-border, x+w, y+h)
                        b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiGraphics", "L" + gge + ";"));
                        b.add(new VarInsnNode(Opcodes.ALOAD, 8));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new VarInsnNode(Opcodes.FLOAD, 4)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.ISUB));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new VarInsnNode(Opcodes.FLOAD, 3)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new VarInsnNode(Opcodes.FLOAD, 4)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.ILOAD, 7));
                        b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gge, "fill", "(L" + gp + ";IIIII)V", false));
                        // left: (x, y+border, x+border, y+h-border)
                        b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiGraphics", "L" + gge + ";"));
                        b.add(new VarInsnNode(Opcodes.ALOAD, 8));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.IADD));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.IADD));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new VarInsnNode(Opcodes.FLOAD, 4)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.ISUB));
                        b.add(new VarInsnNode(Opcodes.ILOAD, 7));
                        b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gge, "fill", "(L" + gp + ";IIIII)V", false));
                        // right: (x+w-border, y+border, x+w, y+h-border)
                        b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiGraphics", "L" + gge + ";"));
                        b.add(new VarInsnNode(Opcodes.ALOAD, 8));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new VarInsnNode(Opcodes.FLOAD, 3)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.ISUB));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.IADD));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 1)); b.add(new VarInsnNode(Opcodes.FLOAD, 3)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I));
                        b.add(new VarInsnNode(Opcodes.FLOAD, 2)); b.add(new VarInsnNode(Opcodes.FLOAD, 4)); b.add(new InsnNode(Opcodes.FADD)); b.add(new InsnNode(Opcodes.F2I)); b.add(new VarInsnNode(Opcodes.ILOAD, 6)); b.add(new InsnNode(Opcodes.ISUB));
                        b.add(new VarInsnNode(Opcodes.ILOAD, 7));
                        b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gge, "fill", "(L" + gp + ";IIIII)V", false));
                        sr.instructions.insertBefore(borderRet, b);
                        c = true;
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/core/gui/CustomSlotImpl.class" -> {
                MethodNode tr = findMethod(cn, "tryRemove", "(IILnet/minecraft/world/entity/player/Player;)Ljava/util/Optional;");
                MethodNode si = findMethod(cn, "safeInsert", "(Lnet/minecraft/world/item/ItemStack;I)Lnet/minecraft/world/item/ItemStack;");
                if (tr == null || si == null) die("CustomSlotImpl missing tryRemove/safeInsert");
                boolean c = false;
                for (AbstractInsnNode n = tr.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("onInsert")) {
                        fi.name = "onExtract";
                        c = true;
                    }
                }
                for (AbstractInsnNode n = si.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("onExtract")) {
                        fi.name = "onInsert";
                        c = true;
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/core/network/BlockEntityBasePacket.class" -> {
                MethodNode gt = findMethod(cn, "getTileEntity", "(Lcom/supermartijn642/core/network/PacketContext;)Lnet/minecraft/world/level/block/entity/BlockEntity;");
                if (gt == null) die("BlockEntityBasePacket.getTileEntity missing");
                if (hasMethodCall(gt, "net/minecraft/world/entity/player/Player", "distanceToSqr", "(DDD)D")) return;
                // Right before `world.getBlockEntity(this.pos)` add server-side security check:
                // if (context.getHandlingSide() == CoreSide.SERVER) {
                //   Player p = context.getPlayer();
                //   if (p == null || !p.isAlive() || p.isSpectator() || p.level() != world
                //       || p.distanceToSqr(pos.getX()+0.5, pos.getY()+0.5, pos.getZ()+0.5) > 100.0) return null;
                // }
                for (AbstractInsnNode n = gt.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("getBlockEntity")) {
                        AbstractInsnNode site = prevReal(prevReal(prevReal(n))); // aload 2 (world)
                        LabelNode ok = new LabelNode(), deny = new LabelNode();
                        String pl = "net/minecraft/world/entity/player/Player";
                        String bp = "net/minecraft/core/BlockPos";
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/supermartijn642/core/network/PacketContext", "getHandlingSide", "()Lcom/supermartijn642/core/CoreSide;", false));
                        g.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/supermartijn642/core/CoreSide", "SERVER", "Lcom/supermartijn642/core/CoreSide;"));
                        g.add(new JumpInsnNode(Opcodes.IF_ACMPNE, ok));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/supermartijn642/core/network/PacketContext", "getPlayer", "()L" + pl + ";", false));
                        g.add(new VarInsnNode(Opcodes.ASTORE, 3));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        g.add(new JumpInsnNode(Opcodes.IFNULL, deny));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pl, "isAlive", "()Z", false));
                        g.add(new JumpInsnNode(Opcodes.IFEQ, deny));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pl, "isSpectator", "()Z", false));
                        g.add(new JumpInsnNode(Opcodes.IFNE, deny));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pl, "level", "()Lnet/minecraft/world/level/Level;", false));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        g.add(new JumpInsnNode(Opcodes.IF_ACMPNE, deny));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + bp + ";"));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bp, "getX", "()I", false));
                        g.add(new InsnNode(Opcodes.I2D));
                        g.add(new LdcInsnNode(0.5D));
                        g.add(new InsnNode(Opcodes.DADD));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + bp + ";"));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bp, "getY", "()I", false));
                        g.add(new InsnNode(Opcodes.I2D));
                        g.add(new LdcInsnNode(0.5D));
                        g.add(new InsnNode(Opcodes.DADD));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + bp + ";"));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bp, "getZ", "()I", false));
                        g.add(new InsnNode(Opcodes.I2D));
                        g.add(new LdcInsnNode(0.5D));
                        g.add(new InsnNode(Opcodes.DADD));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pl, "distanceToSqr", "(DDD)D", false));
                        g.add(new LdcInsnNode(100.0D));
                        g.add(new InsnNode(Opcodes.DCMPL));
                        g.add(new JumpInsnNode(Opcodes.IFLE, ok));
                        g.add(deny);
                        g.add(frameFull(new Object[]{cn.name, "com/supermartijn642/core/network/PacketContext", "net/minecraft/world/level/Level"}, new Object[]{}));
                        g.add(new InsnNode(Opcodes.ACONST_NULL));
                        g.add(new InsnNode(Opcodes.ARETURN));
                        g.add(ok);
                        g.add(frameFull(new Object[]{cn.name, "com/supermartijn642/core/network/PacketContext", "net/minecraft/world/level/Level"}, new Object[]{}));
                        gt.instructions.insertBefore(site, g);
                        changed[0] = true;
                        return;
                    }
                }
                die("BlockEntityBasePacket.getTileEntity getBlockEntity site missing");
            }
            case "com/supermartijn642/configlib/api/ConfigBuilders.class" -> {
                boolean c = false;
                for (MethodNode m : cn.methods) {
                    if (m.name.equals("newJsonConfig") || m.name.equals("newTomlConfig")) {
                        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n instanceof LdcInsnNode l && "[^\\\\/:*?\"<>|]".equals(l.cst)) {
                                l.cst = ".*[\\\\/:*?\"<>|].*";
                                c = true;
                            }
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/configlib/json/JsonConfigFile.class" -> {
                boolean c = false;
                for (String mn : new String[]{"setComment", "setAllowedValuesHint"}) {
                    MethodNode m = findMethod(cn, mn, "([Ljava/lang/String;Ljava/lang/String;)V");
                    if (m == null) die("JsonConfigFile." + mn + " missing");
                    AbstractInsnNode first = m.instructions.getFirst();
                    while (first != null && !isReal(first)) first = first.getNext();
                    if (!(first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2)) {
                        LabelNode ok = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(ok);
                        g.add(frameFull(new Object[]{cn.name, "[Ljava/lang/String;", "java/lang/String"}, new Object[]{}));
                        m.instructions.insertBefore(m.instructions.getFirst(), g);
                        c = true;
                    }
                }
                // readFile: ensure this.json != null after GSON.fromJson
                MethodNode rf = findMethod(cn, "readFile", "()V");
                if (rf == null) die("JsonConfigFile.readFile missing");
                if (!hasInsnPutJsonNotNull(rf, cn.name)) {
                    for (AbstractInsnNode n = rf.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("json")) {
                            AbstractInsnNode prev = prevReal(n);
                            if (prev instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("com/google/gson/JsonObject")) {
                                LabelNode ok = new LabelNode();
                                InsnList g = new InsnList();
                                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "json", "Lcom/google/gson/JsonObject;"));
                                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                g.add(new TypeInsnNode(Opcodes.NEW, "com/google/gson/JsonObject"));
                                g.add(new InsnNode(Opcodes.DUP));
                                g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/google/gson/JsonObject", "<init>", "()V", false));
                                g.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "json", "Lcom/google/gson/JsonObject;"));
                                g.add(ok);
                                g.add(frameFull(new Object[]{cn.name, "com/google/gson/stream/JsonReader"}, new Object[]{}));
                                rf.instructions.insert(n, g);
                                c = true;
                                break;
                            }
                        }
                    }
                }
                // startTrackingFile lambda: null-check pollEvent.context()
                for (MethodNode m : cn.methods) {
                    if (m.name.startsWith("lambda$startTrackingFile$")) {
                        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/nio/file/WatchEvent") && mi.name.equals("context")) {
                                AbstractInsnNode cc = nextReal(n);
                                AbstractInsnNode st = cc != null ? nextReal(cc) : null;
                                AbstractInsnNode chk = st != null ? nextReal(st) : null;
                                if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                                    AbstractInsnNode after = nextReal(st);
                                    if (after instanceof VarInsnNode va && va.var == vs.var && nextReal(after) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                                        break;
                                    }
                                    // Find loop head label (target of continue)
                                    LabelNode cont = null;
                                    for (AbstractInsnNode q = n.getPrevious(); q != null; q = q.getPrevious()) {
                                        if (q instanceof LabelNode ln && q.getNext() instanceof FrameNode) { cont = ln; break; }
                                    }
                                    if (cont != null) {
                                        LabelNode ok = new LabelNode();
                                        InsnList g = new InsnList();
                                        g.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                                        g.add(new JumpInsnNode(Opcodes.GOTO, cont));
                                        g.add(ok);
                                        FrameNode prevF = (FrameNode) cont.getNext();
                                        Object[] loc = Arrays.copyOf(prevF.local.toArray(), Math.max(prevF.local.size(), vs.var + 1));
                                        for (int k = 0; k < loc.length; k++) if (loc[k] == null) loc[k] = Opcodes.TOP;
                                        loc[vs.var] = "java/nio/file/Path";
                                        g.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[0]));
                                        m.instructions.insert(st, g);
                                        c = true;
                                        break;
                                    }
                                }
                            }
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/configlib/json/JsonEnumConfigEntry.class",
                 "com/supermartijn642/configlib/json/JsonStringConfigEntry.class",
                 "com/supermartijn642/configlib/toml/TomlStringConfigEntry.class" -> {
                MethodNode r = findMethod(cn, "read", rel.contains("Enum") ? "(Ljava/nio/ByteBuffer;)Ljava/lang/Enum;" : "(Ljava/nio/ByteBuffer;)Ljava/lang/String;");
                if (r == null) die(rel + " read(ByteBuffer) missing");
                if (hasMethodCall(r, "java/nio/ByteBuffer", "get", "([B)Ljava/nio/ByteBuffer;")) return;
                // 1. Add length < 0 check right after `int length = buffer.getInt();` (`ISTORE 2`)
                for (AbstractInsnNode n = r.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/nio/ByteBuffer") && mi.name.equals("getInt")) {
                        AbstractInsnNode st = nextReal(n);
                        if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                            LabelNode nonNeg = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ILOAD, vi.var));
                            g.add(new JumpInsnNode(Opcodes.IFGE, nonNeg));
                            g.add(new InsnNode(Opcodes.ACONST_NULL));
                            g.add(new InsnNode(Opcodes.ARETURN));
                            g.add(nonNeg);
                            g.add(frameFull(new Object[]{cn.name, "java/nio/ByteBuffer", Opcodes.INTEGER}, new Object[]{}));
                            r.instructions.insert(st, g);
                            break;
                        }
                    }
                }
                // 2. Right after `NEWARRAY T_BYTE; ASTORE 3`, add `buffer.get(bytes);`
                for (AbstractInsnNode n = r.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.NEWARRAY) {
                        AbstractInsnNode st = nextReal(n);
                        if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            g.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "get", "([B)Ljava/nio/ByteBuffer;", false));
                            g.add(new InsnNode(Opcodes.POP));
                            r.instructions.insert(st, g);
                            changed[0] = true;
                            return;
                        }
                    }
                }
                die(rel + " NEWARRAY byte[] not found");
            }
            case "com/supermartijn642/fusion/entity/model/SubModelPart.class" -> {
                boolean c = false;
                for (String[] spec : new String[][]{
                        {"hasChild", "(Ljava/lang/String;)Z", "IRETURN"},
                        {"getChild", "(Ljava/lang/String;)Lnet/minecraft/client/model/geom/ModelPart;", "ARETURN"}
                }) {
                    MethodNode m = findMethod(cn, spec[0], spec[1]);
                    if (m == null) die("SubModelPart." + spec[0] + " missing");
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals(spec[0])) {
                            AbstractInsnNode nx = nextReal(n);
                            if (nx != null && nx.getOpcode() == Opcodes.POP) {
                                m.instructions.set(nx, new InsnNode(spec[2].equals("IRETURN") ? Opcodes.IRETURN : Opcodes.ARETURN));
                                c = true;
                            }
                            break;
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/fusion/model/custom/CullableQuadsImpl$BuilderImpl.class" -> {
                MethodNode mq = findMethod(cn, "mutateQuads", null);
                if (mq == null) die("CullableQuadsImpl$BuilderImpl.mutateQuads missing");
                boolean c = false;
                // 1. Replace remove(i++) -> remove(i): delete IINC right before List.remove(I)
                for (AbstractInsnNode n = mq.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("remove") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                        AbstractInsnNode p = prevReal(n);
                        if (p instanceof IincInsnNode ii && ii.incr == 1) {
                            mq.instructions.remove(p);
                            c = true;
                        }
                    }
                    n = nxt;
                }
                // 2. Second mutator.mutate(null, mutableQuad) -> mutator.mutate(cullDirection, mutableQuad)
                int calls = 0;
                for (AbstractInsnNode n = mq.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("mutate")) {
                        calls++;
                        if (calls == 2) {
                            AbstractInsnNode aloadMq = prevReal(n);
                            AbstractInsnNode arg1 = aloadMq != null ? prevReal(aloadMq) : null;
                            if (arg1 != null && arg1.getOpcode() == Opcodes.ACONST_NULL) {
                                mq.instructions.set(arg1, new VarInsnNode(Opcodes.ALOAD, 6)); // cullDirection loop var
                                c = true;
                            }
                            break;
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/fusion/texture/types/random/RandomTextureDataBuilderImpl.class" -> {
                MethodNode m = findMethod(cn, "perTileAnimation", "(Z)Lcom/supermartijn642/fusion/api/texture/types/random/RandomTextureData$Builder;");
                if (m == null) die("RandomTextureDataBuilderImpl.perTileAnimation missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("perTileAnimation")) {
                        AbstractInsnNode p = prevReal(n);
                        if (p != null && p.getOpcode() == Opcodes.ICONST_1) {
                            m.instructions.set(p, new VarInsnNode(Opcodes.ILOAD, 1));
                            changed[0] = true;
                        }
                        break;
                    }
                }
            }
            case "com/supermartijn642/fusion/texture/types/connecting/TextureOrientation.class" -> {
                MethodNode m = findMethod(cn, "findOrientation", null);
                if (m == null) die("TextureOrientation.findOrientation missing");
                // Line 90: int quadRotation = textureFlipped (slot 5) ? topLeftMostIndex : 4 - topLeftMostIndex;
                // Fix: use quadFlipped (slot 12) instead of textureFlipped (slot 5)!
                int matches = 0;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ICONST_4) {
                        AbstractInsnNode ld = nextReal(n);
                        AbstractInsnNode sub = ld != null ? nextReal(ld) : null;
                        AbstractInsnNode st = sub != null ? nextReal(sub) : null;
                        if (ld instanceof VarInsnNode vl && vl.var == 6 && sub != null && sub.getOpcode() == Opcodes.ISUB
                                && st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ISTORE && vs.var == 13) {
                            // Preceding `iload 5; ifeq ...; iload 6; goto ...`
                            for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD
                                        && nextReal(vi) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                                    if (vi.var == 5) {
                                        vi.var = 12;
                                        changed[0] = true;
                                        matches++;
                                    }
                                    break;
                                }
                            }
                            break;
                        }
                    }
                }
            }
            case "com/supermartijn642/fusion/entity/EntityRenderTypeHelper.class" -> {
                MethodNode cl = findMethod(cn, "<clinit>", "()V");
                if (cl == null) die("EntityRenderTypeHelper.<clinit> missing");
                for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof LdcInsnNode l && "entity_translucent_cull".equals(l.cst)) {
                        l.cst = "entity_translucent_cull_item_target";
                        changed[0] = true;
                        break;
                    }
                }
            }
            case "com/supermartijn642/rechiseled/compat/jei/JEIScrollableSlotsWidget.class" -> {
                MethodNode m = findMethod(cn, "handleInput", null);
                if (m == null) die("JEIScrollableSlotsWidget.handleInput missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("getValue") && mi.desc.equals("()I")) {
                        AbstractInsnNode nxt = nextReal(n);
                        if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                            InsnList g = new InsnList();
                            g.add(new InsnNode(Opcodes.ICONST_1));
                            g.add(new JumpInsnNode(Opcodes.IF_ICMPNE, ji.label));
                            m.instructions.insertBefore(ji, g);
                            m.instructions.remove(ji);
                            changed[0] = true;
                        }
                        break;
                    }
                }
            }
            case "com/supermartijn642/rechiseled/chiseling/plugin/MutableChiselingRecipeImpl$EntryBuilderImpl.class" -> {
                MethodNode m = findMethod(cn, "connectingItem", "(Lcom/supermartijn642/rechiseled/api/chiseling/ChiselingBlockShape;Lnet/minecraft/world/level/ItemLike;F)Lcom/supermartijn642/rechiseled/api/chiseling/plugin/MutableChiselingRecipe$EntryBuilder;");
                if (m == null) die("EntryBuilderImpl.connectingItem missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ARETURN) {
                        AbstractInsnNode p = prevReal(n);
                        if (p != null && p.getOpcode() == Opcodes.ACONST_NULL) {
                            m.instructions.set(p, new VarInsnNode(Opcodes.ALOAD, 0));
                            changed[0] = true;
                        }
                        break;
                    }
                }
            }
            case "com/supermartijn642/rechiseled/screen/BaseChiselingContainer.class" -> {
                MethodNode m = findMethod(cn, "chiselAll", "(Z)V");
                if (m == null) die("BaseChiselingContainer.chiselAll missing");
                boolean c = false;
                // 1. Replace `availableSpace + targetItem.getDefaultMaxStackSize()` (2 occurrences) with just `availableSpace`
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n instanceof MethodInsnNode mi && mi.name.equals("getDefaultMaxStackSize")) {
                        AbstractInsnNode add = nextReal(n);
                        AbstractInsnNode tgt = prevReal(n);
                        if (add != null && add.getOpcode() == Opcodes.IADD && tgt instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD) {
                            nxt = add.getNext();
                            m.instructions.remove(vt);
                            m.instructions.remove(n);
                            m.instructions.remove(add);
                            c = true;
                        }
                    }
                    n = nxt;
                }
                // 2. Second loop bound: `inventory.getContainerSize()` -> `36`
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Inventory") && mi.name.equals("getContainerSize")) {
                        AbstractInsnNode invLd = prevReal(n);
                        if (invLd != null) {
                            m.instructions.remove(invLd);
                            m.instructions.set(n, new IntInsnNode(Opcodes.BIPUSH, 36));
                            c = true;
                            break;
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/rechiseled/screen/BaseChiselingContainerScreen.class" -> {
                MethodNode m = findMethod(cn, "doesItemMatchSearch", "(Lnet/minecraft/world/item/Item;)Z");
                if (m == null) die("BaseChiselingContainerScreen.doesItemMatchSearch missing");
                int sw = 0;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("startsWith")) {
                        sw++;
                        if (sw == 2) {
                            AbstractInsnNode p = prevReal(n);
                            if (p instanceof FieldInsnNode fi && fi.name.equals("formattedSearchText")) {
                                InsnList g = new InsnList();
                                g.add(new InsnNode(Opcodes.ICONST_1));
                                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
                                m.instructions.insertBefore(n, g);
                                changed[0] = true;
                            }
                            break;
                        }
                    }
                }
            }
            case "com/supermartijn642/rechiseled/mixin/VegetationBlockMixin.class" -> {
                MethodNode m = findMethod(cn, "mayPlaceOn", null);
                if (m == null) die("VegetationBlockMixin.mayPlaceOn missing");
                // Repair previously emitted non-erased BlockState.is(Block)Z -> TypedInstance.is(Object)Z
                if (hasFieldRef(m, "net/minecraft/world/level/block/Blocks", "FARMLAND", null)) {
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi
                                && mi.owner.equals("net/minecraft/world/level/block/state/BlockState")
                                && mi.name.equals("is")
                                && mi.desc.equals("(Lnet/minecraft/world/level/block/Block;)Z")) {
                            mi.desc = "(Ljava/lang/Object;)Z";
                            changed[0] = true;
                        }
                    }
                    return;
                }
                clearExceptionsAndCode(m);
                LabelNode ok = new LabelNode(), nope = new LabelNode();
                InsnList ins = m.instructions;
                ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, nope));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "FARMLAND", "Lnet/minecraft/world/level/block/Block;"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Ljava/lang/Object;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, ok));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "UP", "Lnet/minecraft/core/Direction;"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "isFaceSturdy", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, nope));
                ins.add(ok);
                ins.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER, "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos"}, new Object[]{}));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(nope);
                ins.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER, "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos"}, new Object[]{}));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));
                changed[0] = true;
            }
            case "com/supermartijn642/simplemagnets/SimpleMagnetsClient.class" -> {
                MethodNode m = findMethod(cn, "registerKeyBindings", null);
                if (m == null) die("SimpleMagnetsClient.registerKeyBindings missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 72) {
                        ii.operand = 11; // SDL3 KEY_H
                        changed[0] = true;
                        break;
                    }
                }
            }
            case "com/supermartijn642/simplemagnets/gui/MagnetContainer$1.class" -> {
                MethodNode m = findMethod(cn, "mayPickup", "(Lnet/minecraft/world/entity/player/Player;)Z");
                if (m == null) die("MagnetContainer$1.mayPickup missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("index")) {
                        m.instructions.set(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getContainerSlot", "()I", false));
                        changed[0] = true;
                        break;
                    }
                }
            }
            case "com/supermartijn642/trashcans/TrashCanResourceHandlers$TrashCanItemHandler.class" -> {
                MethodNode m = findMethod(cn, "createSnapshot", "()Lcom/supermartijn642/trashcans/TrashCanResourceHandlers$TrashCanItemHandler$SnapShot;");
                if (m == null) die("TrashCanItemHandler.createSnapshot missing");
                if (hasMethodCall(m, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;")) return;
                clearExceptionsAndCode(m);
                String ss = "com/supermartijn642/trashcans/TrashCanResourceHandlers$TrashCanItemHandler$SnapShot";
                String stk = "net/minecraft/world/item/ItemStack";
                InsnList ins = m.instructions;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/supermartijn642/trashcans/TrashCanBlockEntity;"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/supermartijn642/trashcans/TrashCanBlockEntity", "getDeletedItems", "()Ljava/util/LinkedList;", false));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, stk));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + stk + ";"));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 2));
                LabelNode lp = new LabelNode(), skip = new LabelNode(), done = new LabelNode();
                ins.add(lp);
                ins.add(frameFull(new Object[]{cn.name, "[L" + stk + ";", Opcodes.INTEGER}, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
                ins.add(new InsnNode(Opcodes.AALOAD));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stk, "copy", "()L" + stk + ";", false));
                ins.add(new InsnNode(Opcodes.AASTORE));
                ins.add(skip);
                ins.add(frameFull(new Object[]{cn.name, "[L" + stk + ";", Opcodes.INTEGER}, new Object[]{}));
                ins.add(new IincInsnNode(2, 1));
                ins.add(new JumpInsnNode(Opcodes.GOTO, lp));
                ins.add(done);
                ins.add(frameFull(new Object[]{cn.name, "[L" + stk + ";"}, new Object[]{}));
                ins.add(new TypeInsnNode(Opcodes.NEW, ss));
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ss, "<init>", "([L" + stk + ";)V", false));
                ins.add(new InsnNode(Opcodes.ARETURN));
                changed[0] = true;
            }
            case "com/supermartijn642/trashcans/filter/FluidFilterManager$FluidFilter.class" -> {
                MethodNode m = findMethod(cn, "getFluid", "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/fluid/FluidResource;");
                if (m == null) die("FluidFilter.getFluid missing");
                if (hasMethodCall(m, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z")) return;
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, ok));
                g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/transfer/fluid/FluidResource", "EMPTY", "Lnet/neoforged/neoforge/transfer/fluid/FluidResource;"));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(ok);
                g.add(frameFull(new Object[]{"net/minecraft/world/item/ItemStack"}, new Object[]{}));
                m.instructions.insertBefore(m.instructions.getFirst(), g);
                changed[0] = true;
            }
            case "com/supermartijn642/trashcans/util/MutableItemAccess.class" -> {
                MethodNode m = findMethod(cn, "insert", "(Lnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I");
                if (m == null) die("MutableItemAccess.insert missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("getMaxStackSize")) {
                        AbstractInsnNode gf = prevReal(n);
                        AbstractInsnNode al0 = gf != null ? prevReal(gf) : null;
                        if (gf instanceof FieldInsnNode fi && fi.name.equals("resource") && al0 instanceof VarInsnNode va && va.var == 0) {
                            m.instructions.remove(al0);
                            m.instructions.set(gf, new VarInsnNode(Opcodes.ALOAD, 1));
                            changed[0] = true;
                        }
                        break;
                    }
                }
            }
            case "com/supermartijn642/trashcans/packet/PacketChangeLiquidFilter.class" -> {
                boolean c = false;
                MethodNode w = findMethod(cn, "write", "(Lnet/minecraft/network/FriendlyByteBuf;)V");
                MethodNode r = findMethod(cn, "read", "(Lnet/minecraft/network/FriendlyByteBuf;)V");
                if (w == null || r == null) die("PacketChangeLiquidFilter missing write/read");
                // write: skip LiquidTrashCanFilters.write if this.filter == null
                if (!hasInsnJumpNullCheck(w, "filter")) {
                    for (AbstractInsnNode n = w.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.owner.endsWith("LiquidTrashCanFilters") && mi.name.equals("write")) {
                            AbstractInsnNode alOut = prevReal(n);
                            AbstractInsnNode gf = alOut != null ? prevReal(alOut) : null;
                            AbstractInsnNode al0 = gf != null ? prevReal(gf) : null;
                            if (al0 != null && gf != null && alOut != null) {
                                LabelNode skip = new LabelNode();
                                InsnList g = new InsnList();
                                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filter", "Lcom/supermartijn642/trashcans/filter/ItemFilter;"));
                                g.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                                w.instructions.insertBefore(al0, g);
                                w.instructions.insert(n, skip);
                                w.instructions.insert(skip, frameFull(new Object[]{cn.name, "net/minecraft/network/FriendlyByteBuf", "net/minecraft/world/level/storage/TagValueOutput"}, new Object[]{}));
                                c = true;
                            }
                            break;
                        }
                    }
                }
                // read: null-check buffer.readNbt() before TagValueInput.create
                if (!hasInsnIfNullBeforeTagValueInput(r)) {
                    for (AbstractInsnNode n = r.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.name.equals("readNbt")) {
                            LabelNode nonNull = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new InsnNode(Opcodes.DUP));
                            g.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                            g.add(new InsnNode(Opcodes.POP));
                            g.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
                            g.add(new InsnNode(Opcodes.DUP));
                            g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
                            g.add(nonNull);
                            g.add(frameFull(new Object[]{cn.name, "net/minecraft/network/FriendlyByteBuf"},
                                    new Object[]{cn.name, "net/minecraft/util/ProblemReporter$Collector", "net/minecraft/core/HolderLookup$Provider", "net/minecraft/nbt/CompoundTag"}));
                            // Match actual stack: ProblemReporter is interface, use generic Object? No, check bytecode types!
                            // Use exact types from stack: ALOAD 0 (this), GETSTATIC ProblemReporter.DISCARDING (ProblemReporter), INVOKEINTERFACE registries (HolderLookup$Provider)
                            g.remove(g.getLast());
                            g.add(frameFull(new Object[]{cn.name, "net/minecraft/network/FriendlyByteBuf"},
                                    new Object[]{cn.name, "net/minecraft/util/ProblemReporter", "net/minecraft/core/HolderLookup$Provider", "net/minecraft/nbt/CompoundTag"}));
                            r.instructions.insert(n, g);
                            c = true;
                            break;
                        }
                    }
                }
                if (c) changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/ChunkLoaderBlockEntity.class" -> {
                for (MethodNode m : cn.methods) {
                    if (m.name.startsWith("lambda$setRemoved$")) {
                        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("getY")) {
                                mi.name = "getZ";
                                changed[0] = true;
                                return;
                            }
                        }
                    }
                }
            }
            case "com/supermartijn642/chunkloaders/ChunkLoadersClient.class" -> {
                MethodNode m = findMethod(cn, "registerKeyBindings", null);
                if (m == null) die("ChunkLoadersClient.registerKeyBindings missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 67) {
                        ii.operand = 6; // SDL3 KEY_C
                        changed[0] = true;
                        break;
                    }
                }
            }
            case "com/supermartijn642/chunkloaders/capability/ClientChunkLoadingCapability.class" -> {
                MethodNode m = findMethod(cn, "removeChunkLoader", null);
                if (m == null) die("ClientChunkLoadingCapability.removeChunkLoader missing");
                // Inside loop, replace `chunkPos` (slot 4) with `otherChunk` (slot 12) for inactivePlayersPerLoadedChunk & activePlayersPerLoadedChunk (4 refs)
                int repl = 0;
                boolean insideLoop = false;
                int otherVar = -1;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/ChunkPos") && mi.name.equals("<init>")) {
                        AbstractInsnNode st = nextReal(n);
                        if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                            otherVar = vs.var;
                            insideLoop = true;
                        }
                    }
                    if (insideLoop && n instanceof FieldInsnNode fi && (fi.name.equals("inactivePlayersPerLoadedChunk") || fi.name.equals("activePlayersPerLoadedChunk"))) {
                        AbstractInsnNode nxt = nextReal(n);
                        if (nxt instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 4 && otherVar >= 0) {
                            va.var = otherVar;
                            repl++;
                        }
                    }
                }
                if (repl > 0) changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/screen/ChunkGridCell.class" -> {
                int cnt = 0;
                for (MethodNode m : cn.methods) {
                    if (m.name.startsWith("lambda$drawOutline$") && m.desc.startsWith("(III")) {
                        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                            if (n.getOpcode() == Opcodes.ICONST_1) {
                                m.instructions.set(n, new IntInsnNode(Opcodes.SIPUSH, 255));
                                cnt++;
                                break;
                            }
                        }
                    }
                }
                if (cnt > 0) changed[0] = true;
            }
            case "com/supermartijn642/chunkloaders/capability/ServerChunkLoadingCapability.class" -> {
                MethodNode m = findMethod(cn, "startLoadingChunk", "(Ljava/util/UUID;Lnet/minecraft/world/level/ChunkPos;)V");
                if (m == null) die("ServerChunkLoadingCapability.startLoadingChunk missing");
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("loadChunk")) {
                        AbstractInsnNode al2 = prevReal(n);
                        AbstractInsnNode al0 = al2 != null ? prevReal(al2) : null;
                        AbstractInsnNode chk = al0 != null ? prevReal(al0) : null;
                        if (chk instanceof JumpInsnNode && chk.getOpcode() == Opcodes.IFEQ) return;
                        if (al0 != null) {
                            LabelNode skip = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ILOAD, 3)); // active
                            g.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                            m.instructions.insertBefore(al0, g);
                            m.instructions.insert(n, skip);
                            m.instructions.insert(skip, frameFull(new Object[]{cn.name, "java/util/UUID", "net/minecraft/world/level/ChunkPos", Opcodes.INTEGER}, new Object[]{}));
                            changed[0] = true;
                        }
                        break;
                    }
                }
            }
            case "com/supermartijn642/durabilitytooltip/DurabilityTooltipClient.class" -> {
                for (MethodNode m : cn.methods) {
                    if (m.name.startsWith("lambda$isBlackListed$") && m.desc.equals("(Ljava/lang/String;)Z")) {
                        if (hasMethodCall(m, "java/lang/String", "isEmpty", "()Z")) return;
                        LabelNode ok = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
                        g.add(new JumpInsnNode(Opcodes.IFEQ, ok));
                        g.add(new InsnNode(Opcodes.ICONST_0));
                        g.add(new InsnNode(Opcodes.IRETURN));
                        g.add(ok);
                        g.add(frameFull(new Object[]{"java/lang/String"}, new Object[]{}));
                        m.instructions.insertBefore(m.instructions.getFirst(), g);
                        changed[0] = true;
                        break;
                    }
                }
            }
        }
    }

    static boolean hasInsnPutJsonNotNull(MethodNode mn, String owner) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.owner.equals(owner) && fi.name.equals("json")) {
                return true;
            }
        }
        return false;
    }

    static boolean hasInsnJumpNullCheck(MethodNode mn, String fieldName) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals(fieldName)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.IFNULL) return true;
            }
        }
        return false;
    }

    static boolean hasInsnIfNullBeforeTagValueInput(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("readNbt")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DUP) return true;
            }
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        boolean checkOnly = Boolean.parseBoolean(args[1]);
        Path manifest = Path.of(args[2]);
        int pending = 0;
        for (String line : Files.readAllLines(manifest)) {
            if (line.isBlank()) continue;
            String[] parts = line.split("\t");
            int r = processFile(target, parts[0], Path.of(parts[1]), Path.of(parts[2]), checkOnly);
            if (r > 0) {
                System.out.println((checkOnly ? "PENDING " : "PATCHED ") + parts[0]);
                pending++;
            } else {
                System.out.println("ALREADY " + parts[0]);
            }
        }
        System.exit(checkOnly && pending > 0 ? 1 : 0);
    }
}
"""

TARGET_CLASSES = {
    "macaws": [
        "com/mcwfurnitures/kikoz/storage/StorageTileEntity$2.class",
        "com/mcwfurnitures/kikoz/storage/StorageTileEntity.class",
        "com/mcwdoors/kikoz/objects/GarageDoor.class",
        "com/mcwroofs/kikoz/objects/roofs/RoofBlock.class",
        "com/mcwwindows/kikoz/objects/ConnectedWindow.class",
        "com/mcwfences/kikoz/objects/DoubleGate.class",
        "com/mcwbridges/kikoz/objects/Bridge_Support.class",
        "com/mcwroofs/kikoz/objects/gutters/RainGutter.class",
        "com/mcwroofs/kikoz/objects/gutters/GutterTall.class",
        "com/mcwfurnitures/kikoz/objects/TallFurniture.class",
        "com/mcwfurnitures/kikoz/objects/WideFurniture.class",
    ],
    "dramaticdoors": [
        "com/fizzware/dramaticdoors/blocks/TallDoorBlock.class",
        "com/fizzware/dramaticdoors/blockentities/TallNetheriteDoorBlockEntity.class",
        "com/fizzware/dramaticdoors/blocks/TallFleshDoorBlock.class",
        "com/fizzware/dramaticdoors/blocks/TallFullFleshDoorBlock.class",
    ],
    "cluttered": [
        "net/redchujelly/cluttered/entity/ChairEntity.class",
        "net/redchujelly/cluttered/block/multiblock/storage/MultiblockStorage.class",
        "net/redchujelly/cluttered/block/multiblock/storage/FridgeBlock.class",
        "net/redchujelly/cluttered/block/multiblock/storage/CottageBookcaseBlock.class",
        "net/redchujelly/cluttered/block/entity/FridgeBlockEntity$1.class",
    ],
    "framedblocks": [
        "io/github/xfacthd/framedblocks/common/item/PaintRollerItem.class",
        "io/github/xfacthd/framedblocks/common/menu/FramingSawWithEncoderMenu.class",
        "io/github/xfacthd/framedblocks/common/compat/ae2/FramingSawCraftingMachine.class",
        "io/github/xfacthd/framedblocks/common/blockentity/special/PoweredFramingSawBlockEntity.class",
        "io/github/xfacthd/framedblocks/client/screen/saw/FramingSawScreen.class",
        "io/github/xfacthd/framedblocks/client/screen/saw/PoweredFramingSawScreen.class",
        "io/github/xfacthd/framedblocks/common/menu/PoweredFramingSawMenu$RecipeIndexDataSlot.class",
        "io/github/xfacthd/framedblocks/client/screen/PaintRollerScreen.class",
        "io/github/xfacthd/framedblocks/client/util/ClientTaskQueue.class",
        "io/github/xfacthd/framedblocks/client/net/ClientNetworkHandler.class",
        "io/github/xfacthd/framedblocks/client/render/block/FramedChestRenderer.class",
        "io/github/xfacthd/framedblocks/client/util/ClientEventHandler.class",
        "io/github/xfacthd/framedblocks/common/capability/fluid/TankFluidResourceHandler.class",
        "io/github/xfacthd/framedblocks/client/render/block/FramedTankRenderer.class",
        "io/github/xfacthd/framedblocks/common/menu/CamoApplicatorMenu.class",
        "io/github/xfacthd/framedblocks/api/camo/resource/ResourceCamoContainerFactory.class",
        "io/github/xfacthd/framedblocks/common/item/FramedBlueprintItem.class",
    ],
    "supermartijn642": [
        "com/supermartijn642/core/mixin/PictureInPictureRendererPoolMixin.class",
        "com/supermartijn642/core/render/MutableCustomItemRendererContext.class",
        "com/supermartijn642/core/gui/ItemBaseContainer.class",
        "com/supermartijn642/core/item/BaseItem.class",
        "com/supermartijn642/core/item/BaseBlockItem.class",
        "com/supermartijn642/core/gui/GuiGraphicsHelper.class",
        "com/supermartijn642/core/gui/CustomSlotImpl.class",
        "com/supermartijn642/core/network/BlockEntityBasePacket.class",
        "com/supermartijn642/configlib/api/ConfigBuilders.class",
        "com/supermartijn642/configlib/json/JsonConfigFile.class",
        "com/supermartijn642/configlib/json/JsonEnumConfigEntry.class",
        "com/supermartijn642/configlib/json/JsonStringConfigEntry.class",
        "com/supermartijn642/configlib/toml/TomlStringConfigEntry.class",
        "com/supermartijn642/fusion/entity/model/SubModelPart.class",
        "com/supermartijn642/fusion/model/custom/CullableQuadsImpl$BuilderImpl.class",
        "com/supermartijn642/fusion/texture/types/random/RandomTextureDataBuilderImpl.class",
        "com/supermartijn642/fusion/texture/types/connecting/TextureOrientation.class",
        "com/supermartijn642/fusion/entity/EntityRenderTypeHelper.class",
        "com/supermartijn642/rechiseled/compat/jei/JEIScrollableSlotsWidget.class",
        "com/supermartijn642/rechiseled/chiseling/plugin/MutableChiselingRecipeImpl$EntryBuilderImpl.class",
        "com/supermartijn642/rechiseled/screen/BaseChiselingContainer.class",
        "com/supermartijn642/rechiseled/screen/BaseChiselingContainerScreen.class",
        "com/supermartijn642/rechiseled/mixin/VegetationBlockMixin.class",
        "com/supermartijn642/simplemagnets/SimpleMagnetsClient.class",
        "com/supermartijn642/simplemagnets/gui/MagnetContainer$1.class",
        "com/supermartijn642/trashcans/TrashCanResourceHandlers$TrashCanItemHandler.class",
        "com/supermartijn642/trashcans/filter/FluidFilterManager$FluidFilter.class",
        "com/supermartijn642/trashcans/util/MutableItemAccess.class",
        "com/supermartijn642/trashcans/packet/PacketChangeLiquidFilter.class",
        "com/supermartijn642/chunkloaders/ChunkLoaderBlockEntity.class",
        "com/supermartijn642/chunkloaders/ChunkLoadersClient.class",
        "com/supermartijn642/chunkloaders/capability/ClientChunkLoadingCapability.class",
        "com/supermartijn642/chunkloaders/screen/ChunkGridCell.class",
        "com/supermartijn642/chunkloaders/capability/ServerChunkLoadingCapability.class",
        "com/supermartijn642/durabilitytooltip/DurabilityTooltipClient.class",
    ],
}


def compute_asset_changes(target: str, zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    """Return (replacements_or_additions, deletions) for data/assets fixes."""
    adds: dict[str, bytes] = {}
    dels: set[str] = set()
    names = set(zf.namelist())

    if target == "macaws":
        plural = "data/diagonalfences/tags/blocks/non_diagonal_fences.json"
        singular = "data/diagonalfences/tags/block/non_diagonal_fences.json"
        if plural in names:
            data = zf.read(plural)
            if singular not in names or zf.read(singular) != data:
                adds[singular] = data
            dels.add(plural)
        # Deduplicate identical "particle" keys in mcwdoors models
        for n in sorted(names):
            if n.startswith("assets/mcwdoors/models/") and n.endswith(".json"):
                raw = zf.read(n).decode("utf-8")
                seen_dup = False
                def hook(pairs):
                    nonlocal seen_dup
                    out = {}
                    for k, v in pairs:
                        if k in out:
                            seen_dup = True
                        out[k] = v
                    return out
                obj = json.loads(raw, object_pairs_hook=hook)
                if seen_dup:
                    adds[n] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

    elif target == "dramaticdoors":
        # 1. Fix 11 legacy forge:not / forge:mod_loaded conditions
        for n in sorted(names):
            if n.startswith("data/dramaticdoors/advancement/recipes/redstone/short_") and n.endswith("_door.json"):
                raw = zf.read(n).decode("utf-8")
                fixed = raw.replace('"forge:not"', '"neoforge:not"').replace('"forge:mod_loaded"', '"neoforge:mod_loaded"')
                if fixed != raw:
                    adds[n] = fixed.encode("utf-8")
        # 2. Remove stray duplicate "faces" object in tall_full_flesh_door_top_left_open.json
        ff = "assets/dramaticdoors/models/block/tall_full_flesh_door_top_left_open.json"
        if ff in names:
            raw = zf.read(ff).decode("utf-8")
            seen_dup = False
            def hook(pairs):
                nonlocal seen_dup
                out = {}
                for k, v in pairs:
                    if k in out:
                        seen_dup = True
                    out[k] = v
                return out
            obj = json.loads(raw, object_pairs_hook=hook)
            if seen_dup:
                adds[ff] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
        # 3. Deduplicate en_us.json keys
        lang = "assets/dramaticdoors/lang/en_us.json"
        if lang in names:
            raw = zf.read(lang).decode("utf-8")
            seen_dup = False
            def hook_lang(pairs):
                nonlocal seen_dup
                out = {}
                for k, v in pairs:
                    if k in out:
                        seen_dup = True
                    out[k] = v
                return out
            obj = json.loads(raw, object_pairs_hook=hook_lang)
            if seen_dup:
                adds[lang] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        # 4. Fix unused missing bottom texture ref in tall_*_barn_glass_door_top_*.json
        for n in sorted(names):
            if n.startswith("assets/dramaticdoors/models/block/macaw/") and "_barn_glass_door_top_" in n and n.endswith(".json"):
                raw = zf.read(n).decode("utf-8")
                obj = json.loads(raw)
                tex = obj.get("textures")
                if isinstance(tex, dict):
                    b = tex.get("bottom", "")
                    if isinstance(b, str) and b.endswith("_barn_glass_door_lower"):
                        cand = b.replace("_barn_glass_door_lower", "_barn_door_lower")
                        cand_path = "assets/" + cand.split(":", 1)[0] + "/textures/" + cand.split(":", 1)[1] + ".png"
                        if cand_path in names:
                            tex["bottom"] = cand
                            adds[n] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

    elif target == "cluttered":
        fixes = {
            "assets/cluttered/models/block/finial_base.json": {"chalcedony_finial": "cluttered:block/chalcedony_finial"},
            "assets/cluttered/models/block/picket_fence_post.json": {"deep_chalcedony_picket_fence": "cluttered:block/deep_chalcedony_picket_fence"},
            "assets/cluttered/models/block/picket_fence_side.json": {"deep_chalcedony_picket_fence": "cluttered:block/deep_chalcedony_picket_fence"},
            "assets/cluttered/models/block/small_spice_jar_1.json": {"small_spice_jars_1": "cluttered:block/small_spice_jar_1"},
            "assets/cluttered/models/block/small_spice_jar_2.json": {"small_spice_jars_1": "cluttered:block/small_spice_jar_1"},
        }
        for n, repl_map in fixes.items():
            if n in names:
                raw = zf.read(n).decode("utf-8")
                obj = json.loads(raw)
                tex = obj.get("textures")
                dirty = False
                if isinstance(tex, dict):
                    for k, v in list(tex.items()):
                        if v in repl_map:
                            tex[k] = repl_map[v]
                            dirty = True
                if dirty:
                    adds[n] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

    elif target == "supermartijn642":
        rm = "rechiseled.mixins.json"
        if rm in names:
            raw = zf.read(rm).decode("utf-8")
            obj = json.loads(raw)
            client_list = obj.get("client")
            if isinstance(client_list, list) and "dev.DatagenModLoaderMixin" in client_list:
                obj["client"] = [x for x in client_list if x != "dev.DatagenModLoaderMixin"]
                adds[rm] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

    return adds, dels


def rewrite_jar_with_adds_dels(jar_path: Path, replacements: dict[str, bytes], deletions: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            existing_names = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen = set()
                for zi in zin.infolist():
                    fn = zi.filename
                    if fn in seen or fn in deletions or is_signature_entry(fn):
                        continue
                    seen.add(fn)
                    existing_names.add(fn)
                    data = replacements[fn] if fn in replacements else zin.read(zi)
                    write_zip_entry(zout, zi, data)
                for fn in sorted(replacements.keys()):
                    if fn not in existing_names:
                        nzi = zipfile.ZipInfo(fn, date_time=FIXED_ZIP_DATE)
                        nzi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, nzi, replacements[fn])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_java_tool(tmp_dir: Path, asm_jars: list[Path]) -> list[str]:
    src = tmp_dir / "PatchSlice17.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    res = subprocess.run([javac, "-cp", cp, "-d", str(tmp_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return [str(tmp_dir), *(str(p) for p in asm_jars)]


def run_target(target: str, jar_path: Path, check_only: bool, asm_jars: list[Path]) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        classes = TARGET_CLASSES[target]
        missing = [c for c in classes if c not in names]
        if missing:
            print(f"PRECONDITION_FAIL: missing classes in {jar_path.name}: {missing}", file=sys.stderr)
            return 2
        asset_adds, asset_dels = compute_asset_changes(target, zf)

        with tempfile.TemporaryDirectory(prefix="s17_asm_") as td:
            td_path = Path(td)
            cp_parts = compile_java_tool(td_path, asm_jars)
            manifest = td_path / "manifest.tsv"
            lines = []
            for idx, cls_rel in enumerate(classes):
                in_p = td_path / f"in_{idx}.class"
                out_p = td_path / f"out_{idx}.class"
                in_p.write_bytes(zf.read(cls_rel))
                lines.append(f"{cls_rel}\t{in_p}\t{out_p}")
            manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")

            java = find_java_tool("java")
            res = subprocess.run(
                [java, "-cp", os.pathsep.join(cp_parts), "PatchSlice17", target, str(check_only).lower(), str(manifest)],
                capture_output=True,
                text=True,
            )
            if res.stdout:
                print(res.stdout, end="")
            if res.stderr:
                print(res.stderr, end="", file=sys.stderr)
            if res.returncode == 2:
                return 2
            class_pending = res.returncode == 1 if check_only else False

            if check_only:
                if asset_adds or asset_dels:
                    print(f"PENDING assets: add/repl={len(asset_adds)} del={len(asset_dels)}")
                    return 1
                return 1 if class_pending else 0

            replacements: dict[str, bytes] = dict(asset_adds)
            for idx, cls_rel in enumerate(classes):
                out_p = td_path / f"out_{idx}.class"
                if out_p.exists():
                    replacements[cls_rel] = out_p.read_bytes()

    if not replacements and not asset_dels:
        print(f"ALREADY_CLEAN {target} ({jar_path.name})")
        return 0

    rewrite_jar_with_adds_dels(jar_path, replacements, asset_dels)
    print(f"APPLIED {target} ({jar_path.name}): repl={len(replacements)} del={len(asset_dels)} sha256={sha256_file(jar_path)}")
    return 0


def check_bad_jij(jar_path: Path) -> list[str]:
    bad = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for n in zf.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                import io
                with zipfile.ZipFile(io.BytesIO(zf.read(n))) as jz:
                    if jz.testzip() is not None:
                        bad.append(n)
    return bad


def run_self_test(target: str, src_jar: Path, asm_jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory(prefix="s17_st_") as td:
        td_path = Path(td)
        a = td_path / "run_a.jar"
        b = td_path / "run_b.jar"
        neg = td_path / "neg.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("dummy.txt", b"not a mod")

        rc_a1 = run_target(target, a, False, asm_jars)
        sha_a1 = sha256_file(a)
        rc_a2 = run_target(target, a, False, asm_jars)
        sha_a2 = sha256_file(a)
        rc_chk = run_target(target, a, True, asm_jars)
        rc_b1 = run_target(target, b, False, asm_jars)
        sha_b1 = sha256_file(b)
        rc_neg = run_target(target, neg, True, asm_jars)

        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            tz = zf.testzip()
            dups = len(names) - len(set(names))
        bad_jij = check_bad_jij(a)

        idem = (rc_a1 == 0 and rc_a2 == 0 and sha_a1 == sha_a2 and rc_chk == 0)
        det = (rc_b1 == 0 and sha_a1 == sha_b1)
        neg_ok = (rc_neg == 2)
        print(f"SELF_TEST[{target}]: IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha_a1}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True, choices=sorted(TARGET_CLASSES.keys()))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", type=Path, default=None)
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()

    asm_jars = find_asm_jars(args.asm_dir)
    if args.self_test:
        return run_self_test(args.target, args.jar, asm_jars)
    if args.check:
        return run_target(args.target, args.jar, True, asm_jars)
    return run_target(args.target, args.jar, False, asm_jars)


if __name__ == "__main__":
    raise SystemExit(main())
