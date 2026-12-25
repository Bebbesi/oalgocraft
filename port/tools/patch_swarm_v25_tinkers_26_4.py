#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + JSON patcher for Tinkers-Suite-26.4.jar (Wave 3 Slice 07 audit).

Covers verified P0/P1/HIGH bugs across tconstruct, mantle, and ceramics (27 classes + 4 geode JSONs):
  [tconstruct]
   1. SideButtonsWidget.<init>: replace absent org.apache.commons.compress.utils.Lists.newArrayList()
      with new java.util.ArrayList<>() (fixes P0 NoClassDefFoundError on Tinkers table GUIs).
   2. data/tconstruct/worldgen/feature/{earth,ender,sky,ichor}_geode.json: clamp min_gen_offset=-15,
      max_gen_offset=15, outer_wall_distance.max_inclusive<=6, layers.outer_layer<=4.2 so
      GeodeFeature innerPlacements (+1 relative) stay strictly inside the 3x3 chunk write zone
      (fixes DevUtil far-chunk setBlock on tconstruct:earth_geode and prevents it on the other 3).
   3. GuiSmelteryTank.calcLiquidHeights: guard capacity <= 0 || liquids.isEmpty() (fixes P0 ~2.1B
      iteration render-thread freeze, also protecting SmelteryTankRenderer.renderFluids).
   4. ContentTool.load & build: clamp IMG_SLOTS_SHAPELESS index to 8 (array len 9) and cap slotPos loop.
   5. FluidEffectInjectingTransformer.addPages: continue instead of return when fluids.isEmpty().
   6. NoMilkEffectMixin.tconstruct$preserveNoMilkEffects: check beforeCount > preserved.size()
      and skip removing/re-adding when only NoMilkEffect is present.
   7. GuiContainerTankHandler.getClickableIngredientUnderMouse: offset Rect2i by (leftPos, topPos).
   8. TinkerStationScreen.needsDisplayUpdate: SDL3 KEY_LGUI=227 / KEY_RGUI=231 (was GLFW 343/347).
   9. ModifierClientEvents.playerLoggedOut: clear currentSleeve = ItemStack.EMPTY.
  [mantle]
  10. MultiModuleContainerMenu.{moveToAnyContainer,refillAnyContainer}: iterate all submodules
      combining nothingDone &= ... instead of returning true on first failure (fixes P0 item dupe).
  11. ConstantFluidContainerWrapper.extract: handle emptyStack.isEmpty() and count > 1 safely
      with extract / nested Transaction.open(tx) (fixes P0 IAE crash and multi-item consumption).
  12. ItemStackList.of(Container): use set(i, ...) instead of add(...) on fixed-size Arrays.asList.
  13. MantleItemLayerModel$FaceData: store uMax and compute v * uMax + u (fixes non-square sprites).
  14. ScalableElementScreen.drawScaledYUp: draw full tiles plus remainder (fixes fire bar vanishing at 100%).
  15. MultiModuleScreen.{mouseClicked,mouseDragged,mouseScrolled,mouseReleased}: return true when handled.
  16. BookScreen.removed: clear ClientAdvancements listener (setListener(null)) and call super.removed().
  17. ContentCrafting.load: index ShapedRecipe ingredients via PlacementInfo.slotsToIngredientIndex().
  18. DropLecternBookPacket.handleThreadsafe: require isWithinBlockInteractionRange(pos, 4.0) and ILecternBookItem.
  19. UpdateInventoryPagePacket.handleThreadsafe: bound slot < getContainerSize() and require AbstractBookItem.
  20. UpdateHeldPagePacket.handleThreadsafe: require AbstractBookItem.
  21. UpdateLecternPagePacket.handleThreadsafe: require isWithinBlockInteractionRange(pos, 4.0) and ILecternBookItem.
  [ceramics]
  22. knightminer/ceramics/mixin/ItemMixin.ceramics$blockDescription: call properties.useBlockDescriptionPrefix()
      before returning BLOCK_DESCRIPTION_ID so finalizeInitializer() sets block.ceramics.* ITEM_NAME.
  23. LegacyItemFluidResourceHandler: null-check factory.apply(...) in ctor and all 5 methods.
  24. EmptyFluidCopyDataTransfer.getFluid: copy() before applyComponents() (stops mutating cached stack).
  25. FluidTank.drain(int, FluidAction) & CisternTank.drain(int, FluidAction): guard maxDrain <= 0.
  26. FluidType.of: synchronize of() on TYPES (no FLOWING_LAVA field exists in MC 26.4;
      strip any legacy/prior FLOWING_LAVA check from fromExtended).
  27. FluidContainerTransferManager.setTransfers: reset this.containerItems = null (PUTFIELD).

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames + CheckClassAdapter +
BasicVerifier + full-classpath HotSpot java -Xverify:all). Zero COMPUTE_FRAMES.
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

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Tinkers-Suite-26.4.jar")
MC_CACHE_ROOT = Path.home() / ".gradle" / "caches" / "fabric-loom" / "minecraftMaven" / "net" / "minecraft" / "neoforge-26.4.0.32-beta-minecraft-merged-deobf"

TARGET_CLASSES = (
    "slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidget.class",
    "slimeknights/tconstruct/smeltery/client/screen/module/GuiSmelteryTank.class",
    "slimeknights/tconstruct/library/client/book/content/ContentTool.class",
    "slimeknights/tconstruct/library/client/book/sectiontransformer/FluidEffectInjectingTransformer.class",
    "slimeknights/tconstruct/mixin/NoMilkEffectMixin.class",
    "slimeknights/tconstruct/plugin/jei/util/GuiContainerTankHandler.class",
    "slimeknights/tconstruct/tables/client/inventory/TinkerStationScreen.class",
    "slimeknights/tconstruct/tools/client/ModifierClientEvents.class",
    "slimeknights/mantle/inventory/MultiModuleContainerMenu.class",
    "slimeknights/mantle/item/ConstantFluidContainerWrapper.class",
    "slimeknights/mantle/util/ItemStackList.class",
    "slimeknights/mantle/client/model/util/MantleItemLayerModel$FaceData.class",
    "slimeknights/mantle/client/screen/ScalableElementScreen.class",
    "slimeknights/mantle/client/screen/MultiModuleScreen.class",
    "slimeknights/mantle/client/screen/book/BookScreen.class",
    "slimeknights/mantle/client/book/data/content/ContentCrafting.class",
    "slimeknights/mantle/network/packet/DropLecternBookPacket.class",
    "slimeknights/mantle/network/packet/UpdateInventoryPagePacket.class",
    "slimeknights/mantle/network/packet/UpdateHeldPagePacket.class",
    "slimeknights/mantle/network/packet/UpdateLecternPagePacket.class",
    "knightminer/ceramics/mixin/ItemMixin.class",
    "knightminer/ceramics/mantle/transfer/fluid/LegacyItemFluidResourceHandler.class",
    "knightminer/ceramics/mantle/fluid/transfer/EmptyFluidCopyDataTransfer.class",
    "knightminer/ceramics/mantle/transfer/fluid/FluidTank.class",
    "knightminer/ceramics/util/tank/CisternTank.class",
    "knightminer/ceramics/mantle/fluid/type/FluidType.class",
    "knightminer/ceramics/mantle/fluid/transfer/FluidContainerTransferManager.class",
)

GEODE_JSONS = (
    "data/tconstruct/worldgen/feature/earth_geode.json",
    "data/tconstruct/worldgen/feature/ender_geode.json",
    "data/tconstruct/worldgen/feature/sky_geode.json",
    "data/tconstruct/worldgen/feature/ichor_geode.json",
)


def patch_geode_json(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    changed = False
    if data.get("min_gen_offset", -16) < -15:
        data["min_gen_offset"] = -15
        changed = True
    if data.get("max_gen_offset", 16) > 15:
        data["max_gen_offset"] = 15
        changed = True
    owd = data.get("outer_wall_distance")
    if isinstance(owd, dict) and owd.get("max_inclusive", 6) > 6:
        owd["max_inclusive"] = 6
        if owd.get("min_inclusive", 4) > 6:
            owd["min_inclusive"] = 6
        changed = True
    layers = data.get("layers")
    if isinstance(layers, dict) and layers.get("outer_layer", 4.2) > 4.2:
        layers["outer_layer"] = 4.2
        changed = True
    if not changed:
        return raw, False
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return out, True


JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTinkersSlice07 {
    private static final String MARKER = "oalgo$tkSlice07";

    private static final String ISTACK = "net/minecraft/world/item/ItemStack";
    private static final String FSTACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String FRES = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String IRES = "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String IACC = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SPLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String FLUID = "net/minecraft/world/level/material/Fluid";
    private static final String FLUIDS = "net/minecraft/world/level/material/Fluids";
    private static final String FFLUID = "net/minecraft/world/level/material/FlowingFluid";
    private static final String RECT2I = "net/minecraft/client/renderer/Rect2i";
    private static final String ITEM_PROPS = "net/minecraft/world/item/Item$Properties";
    private static final String ABSTRACT_CONTAINER = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    private static final String BOOK_ITEM = "slimeknights/mantle/item/AbstractBookItem";
    private static final String LECTERN_BOOK = "slimeknights/mantle/item/ILecternBookItem";
    private static final String CFH = "knightminer/ceramics/mantle/transfer/fluid/IFluidHandlerItem";

    private static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    private static MethodNode req(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getPrevious();
        }
        return c;
    }

    // 1. SideButtonsWidget.<init>: replace org/apache/commons/compress/utils/Lists.newArrayList() with new ArrayList<>()
    private static void patchSideButtons(ClassNode cn) {
        MethodNode mn = req(cn, "<init>", "(Lslimeknights/mantle/client/screen/MultiModuleScreen;IIIIII)V");
        int n = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) i;
                if (mi.owner.equals("org/apache/commons/compress/utils/Lists") && mi.name.equals("newArrayList") && mi.desc.equals("()Ljava/util/ArrayList;")) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                    mn.instructions.insertBefore(i, rep);
                    mn.instructions.remove(i);
                    n++;
                    break;
                }
            }
        }
        if (n != 1) throw new IllegalStateException("SideButtonsWidget Lists.newArrayList not found");
    }

    // 2. GuiSmelteryTank.calcLiquidHeights: guard capacity <= 0 || liquids.isEmpty()
    private static void patchGuiSmelteryTank(ClassNode cn) {
        MethodNode mn = req(cn, "calcLiquidHeights", "(Ljava/util/List;III)[I");
        LabelNode ok = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ILOAD, 1));
        pre.add(new JumpInsnNode(Opcodes.IFLE, new LabelNode())); // replaced below
        // simpler: check capacity <= 0 || liquids.isEmpty() -> return new int[liquids.size()]
        pre.clear();
        LabelNode retZero = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ILOAD, 1));
        pre.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, ok));
        pre.add(retZero);
        Object[] locals = new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pre.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(ok);
        pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        mn.instructions.insert(pre);
    }

    // 3. ContentTool: clamp IMG_SLOTS_SHAPELESS index 9->8 in load(), cap partsSize to slotPos.length in build()
    private static void patchContentTool(ClassNode cn) {
        MethodNode load = req(cn, "load", "()V");
        int clamped = 0;
        for (AbstractInsnNode i = load.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.BIPUSH && ((IntInsnNode) i).operand == 9) {
                AbstractInsnNode nxt = nextReal(i);
                if (nxt != null && nxt.getOpcode() == Opcodes.INVOKESTATIC) {
                    MethodInsnNode mi = (MethodInsnNode) nxt;
                    if (mi.owner.equals("java/lang/Math") && mi.name.equals("min") && mi.desc.equals("(II)I")) {
                        AbstractInsnNode nn = nextReal(nxt);
                        if (nn != null && nn.getOpcode() == Opcodes.AALOAD) {
                            ((IntInsnNode) i).operand = 8;
                            clamped++;
                        }
                    }
                }
            }
        }
        if (clamped != 1) throw new IllegalStateException("ContentTool.load bipush 9 not found: " + clamped);

        MethodNode build = req(cn, "build", "(Lslimeknights/mantle/client/book/data/BookData;Ljava/util/ArrayList;Z)V");
        int capped = 0;
        for (AbstractInsnNode i = build.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.GETFIELD) {
                FieldInsnNode fi = (FieldInsnNode) i;
                if (fi.owner.equals(cn.name) && fi.name.equals("slotPos") && fi.desc.equals("[Lslimeknights/tconstruct/library/client/book/content/ContentTool$SlotPos;")) {
                    // Right before the loop: `iload i; iload partsSize; if_icmpge end` -> cap `partsSize` when entering loop or cap right after `parts.size(); istore`
                    AbstractInsnNode prev = prevReal(i);
                    AbstractInsnNode next = nextReal(i);
                    if (prev != null && prev.getOpcode() == Opcodes.ALOAD && next != null && next.getOpcode() == Opcodes.ILOAD) {
                        AbstractInsnNode n2 = nextReal(next);
                        if (n2 != null && n2.getOpcode() == Opcodes.AALOAD) {
                            // Find the loop condition `ILOAD i; ILOAD partsSize; IF_ICMPGE` right before `ALOAD 0; GETFIELD slotPos`
                            AbstractInsnNode scan = prevReal(prev);
                            while (scan != null && scan.getOpcode() != Opcodes.IF_ICMPGE) {
                                scan = prevReal(scan);
                            }
                            if (scan != null && scan.getOpcode() == Opcodes.IF_ICMPGE) {
                                AbstractInsnNode loadParts = prevReal(scan);
                                AbstractInsnNode loadI = prevReal(loadParts);
                                if (loadParts != null && loadParts.getOpcode() == Opcodes.ILOAD && loadI != null && loadI.getOpcode() == Opcodes.ILOAD) {
                                    InsnList cap = new InsnList();
                                    cap.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                    cap.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slotPos", fi.desc));
                                    cap.add(new InsnNode(Opcodes.ARRAYLENGTH));
                                    cap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                                    build.instructions.insert(loadParts, cap);
                                    capped++;
                                    break;
                                }
                            }
                        }
                    }
                }
            }
        }
        if (capped != 1) throw new IllegalStateException("ContentTool.build slotPos loop cap not found");
    }

    // 4. FluidEffectInjectingTransformer.addPages: return -> goto loop head when fluids.isEmpty()
    private static void patchFluidEffectTransformer(ClassNode cn) {
        MethodNode mn = req(cn, "addPages", "(Lslimeknights/mantle/client/book/data/SectionData;Lcom/google/gson/JsonElement;)V");
        // Find loop header `Iterator.hasNext()Z` before `getFluids()` and replace `RETURN` after `fluids.isEmpty()` with `GOTO loopHead`
        LabelNode loopHead = null;
        int fixed = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.INVOKEINTERFACE) {
                MethodInsnNode mi = (MethodInsnNode) i;
                if (mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext") && mi.desc.equals("()Z")) {
                    // Find label immediately before `ALOAD iter; hasNext`
                    AbstractInsnNode prev = prevReal(i);
                    if (prev != null && prev.getOpcode() == Opcodes.ALOAD) {
                        AbstractInsnNode lbl = prev.getPrevious();
                        while (lbl != null && !(lbl instanceof LabelNode)) {
                            if (!(lbl instanceof LineNumberNode) && !(lbl instanceof FrameNode)) { lbl = null; break; }
                            lbl = lbl.getPrevious();
                        }
                        if (lbl instanceof LabelNode ln) {
                            loopHead = ln;
                        }
                    }
                } else if (mi.owner.equals("java/util/List") && mi.name.equals("isEmpty") && mi.desc.equals("()Z") && loopHead != null) {
                    AbstractInsnNode prev = prevReal(i);
                    AbstractInsnNode prev2 = prevReal(prev);
                    if (prev2 != null && prev2.getOpcode() == Opcodes.ASTORE) {
                        AbstractInsnNode prev3 = prevReal(prev2);
                        if (prev3 instanceof MethodInsnNode gm && gm.name.equals("getFluids")) {
                            AbstractInsnNode j = nextReal(i);
                            AbstractInsnNode ret = nextReal(j);
                            if (j != null && j.getOpcode() == Opcodes.IFEQ && ret != null && ret.getOpcode() == Opcodes.RETURN) {
                                mn.instructions.set(ret, new JumpInsnNode(Opcodes.GOTO, loopHead));
                                fixed++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("FluidEffectInjectingTransformer empty fluids return not found");
    }

    // 5. NoMilkEffectMixin.tconstruct$preserveNoMilkEffects
    private static void patchNoMilk(ClassNode cn) {
        MethodNode mn = req(cn, "tconstruct$preserveNoMilkEffects", "(L" + LIVING + ";L" + LEVEL + ";L" + ISTACK + ";L" + LIVING + ";)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        // (this, entity, level, stack, argEntity)
        InsnList il = mn.instructions;
        LabelNode notClient = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode loopNext = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        LabelNode readdLoop = new LabelNode();
        LabelNode readdEnd = new LabelNode();
        LabelNode retFalse = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notClient));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(notClient);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, LIVING, LEVEL, ISTACK, LIVING}, 0, new Object[]{}));
        // Collection active = entity.getActiveEffects(); int before = active.size();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getActiveEffects", "()Ljava/util/Collection;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        Object[] fLoop = new Object[]{cn.name, LIVING, LEVEL, ISTACK, LIVING, "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList", "java/util/Iterator"};
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/effect/MobEffectInstance", "getEffect", "()Lnet/minecraft/core/Holder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "slimeknights/tconstruct/tools/modifiers/effect/NoMilkEffect"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/effect/MobEffectInstance"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/effect/MobEffectInstance", "<init>", "(Lnet/minecraft/world/effect/MobEffectInstance;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(loopNext);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(loopEnd);
        Object[] fAfter = new Object[]{cn.name, LIVING, LEVEL, ISTACK, LIVING, "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList"};
        il.add(new FrameNode(Opcodes.F_NEW, fAfter.length, fAfter, 0, new Object[]{}));
        // If all active effects are preserved, skip removeAllEffects() so no spurious remove/add events fire!
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "removeAllEffects", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] fReadd = new Object[]{cn.name, LIVING, LEVEL, ISTACK, LIVING, "java/util/Collection", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"};
        il.add(readdLoop);
        il.add(new FrameNode(Opcodes.F_NEW, fReadd.length, fReadd, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, readdEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "addEffect", "(Lnet/minecraft/world/effect/MobEffectInstance;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, readdLoop));

        il.add(readdEnd);
        il.add(new FrameNode(Opcodes.F_NEW, fReadd.length, fReadd, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, LIVING, LEVEL, ISTACK, LIVING}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 5;
        mn.maxLocals = 11;
    }

    // 6. GuiContainerTankHandler: offset fluid.location() by (containerScreen.getLeftPos(), containerScreen.getTopPos())
    private static void patchGuiContainerTankHandler(ClassNode cn) {
        MethodNode mn = req(cn, "getClickableIngredientUnderMouse",
            "(Lmezz/jei/api/gui/builder/IClickableIngredientFactory;Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;DD)Ljava/util/Optional;");
        int n = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) i;
                if (mi.name.equals("location") && mi.desc.equals("()L" + RECT2I + ";")) {
                    // Add private static helper returning offset Rect2i
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$offsetRect", "(L" + RECT2I + ";L" + ABSTRACT_CONTAINER + ";)L" + RECT2I + ";", false));
                    mn.instructions.insert(i, rep);
                    n++;
                    break;
                }
            }
        }
        if (n != 1) throw new IllegalStateException("GuiContainerTankHandler location() not found");
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$offsetRect", "(L" + RECT2I + ";L" + ABSTRACT_CONTAINER + ";)L" + RECT2I + ";", null, null);
        InsnList hi = helper.instructions;
        hi.add(new TypeInsnNode(Opcodes.NEW, RECT2I));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT2I, "getX", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_CONTAINER, "getLeftPos", "()I", false));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT2I, "getY", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_CONTAINER, "getTopPos", "()I", false));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT2I, "getWidth", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT2I, "getHeight", "()I", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RECT2I, "<init>", "(IIII)V", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 6;
        helper.maxLocals = 2;
        cn.methods.add(helper);
    }

    // 7. TinkerStationScreen.needsDisplayUpdate: 343->227, 347->231
    private static void patchTinkerStationScreen(ClassNode cn) {
        MethodNode mn = req(cn, "needsDisplayUpdate", "(I)Z");
        int n343 = 0, n347 = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.SIPUSH) {
                IntInsnNode ii = (IntInsnNode) i;
                if (ii.operand == 343) { ii.operand = 227; n343++; }
                else if (ii.operand == 347) { ii.operand = 231; n347++; }
            }
        }
        if (n343 != 1 || n347 != 1) throw new IllegalStateException("TinkerStationScreen mac keys mismatch: " + n343 + "," + n347);
    }

    // 8. ModifierClientEvents.playerLoggedOut: clear currentSleeve = ItemStack.EMPTY
    private static void patchModifierClientEvents(ClassNode cn) {
        MethodNode mn = req(cn, "playerLoggedOut", "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode i = mn.instructions.getLast(); i != null; i = i.getPrevious()) {
            if (i.getOpcode() == Opcodes.RETURN) { ret = i; break; }
        }
        if (ret == null) throw new IllegalStateException("ModifierClientEvents.playerLoggedOut RETURN not found");
        InsnList ins = new InsnList();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ISTACK, "EMPTY", "L" + ISTACK + ";"));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "currentSleeve", "L" + ISTACK + ";"));
        mn.instructions.insertBefore(ret, ins);
    }

    // 9. MultiModuleContainerMenu: fix moveToAnyContainer & refillAnyContainer inversion dupe
    private static void patchMultiModuleAny(ClassNode cn, String methodName, String singleName) {
        MethodNode mn = req(cn, methodName, "(L" + ISTACK + ";Ljava/util/Collection;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode notEmpty = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode end = new LabelNode();
        LabelNode retFalse = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(notEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, ISTACK, "java/util/Collection"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // nothingDone = true
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        Object[] fLoop = new Object[]{cn.name, ISTACK, "java/util/Collection", Opcodes.INTEGER, "java/util/Iterator"};
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/inventory/AbstractContainerMenu"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, singleName, "(L" + ISTACK + ";Lnet/minecraft/world/inventory/AbstractContainerMenu;)Z", false));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(end);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 6;
    }

    private static void patchMultiModuleMenu(ClassNode cn) {
        patchMultiModuleAny(cn, "moveToAnyContainer", "moveToContainer");
        patchMultiModuleAny(cn, "refillAnyContainer", "refillContainer");
    }

    // 10. ConstantFluidContainerWrapper.extract
    private static void patchConstantFluidWrapper(ClassNode cn) {
        MethodNode mn = req(cn, "extract", "(IL" + FRES + ";IL" + TX_CTX + ";)I");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        LabelNode retZero = new LabelNode();
        LabelNode nonEmpty = new LabelNode();
        LabelNode multi = new LabelNode();
        LabelNode retAmt = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode closeFail = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/TransferPreconditions", "checkNonEmptyNonNegative", "(Lnet/neoforged/neoforge/transfer/resource/Resource;I)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "hasFluid", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fluid", "L" + FSTACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRES, "matches", "(L" + FSTACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fluid", "L" + FSTACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTACK, "getAmount", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, retZero));

        // emptyStack.isEmpty() -> extract(current, 1, tx) > 0 ? fluid.getAmount() : 0
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "emptyStack", "L" + ISTACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + IACC + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + IACC + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "getResource", "()L" + IRES + ";", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "extract", "(L" + IRES + ";IL" + TX_CTX + ";)I", true));
        il.add(new JumpInsnNode(Opcodes.IFGT, retAmt));
        il.add(new JumpInsnNode(Opcodes.GOTO, retZero));

        Object[] fBase = new Object[]{cn.name, Opcodes.INTEGER, FRES, Opcodes.INTEGER, TX_CTX};
        il.add(nonEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, fBase.length, fBase, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "emptyStack", "L" + ISTACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "emptyStack", "L" + ISTACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRES, "of", "(L" + ISTACK + ";)L" + IRES + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, multi));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + IACC + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "exchange", "(L" + IRES + ";IL" + TX_CTX + ";)I", true));
        il.add(new JumpInsnNode(Opcodes.IFGT, retAmt));
        il.add(new JumpInsnNode(Opcodes.GOTO, retZero));

        // count > 1: nested transaction extract(current, 1) + insert(rem, count)
        Object[] fMulti = new Object[]{cn.name, Opcodes.INTEGER, FRES, Opcodes.INTEGER, TX_CTX, Opcodes.INTEGER, IRES};
        il.add(multi);
        il.add(new FrameNode(Opcodes.F_NEW, fMulti.length, fMulti, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + IACC + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "getResource", "()L" + IRES + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "open", "(L" + TX_CTX + ";)L" + TX + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + IACC + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "extract", "(L" + IRES + ";IL" + TX_CTX + ";)I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, closeFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemAccess", "L" + IACC + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "insert", "(L" + IRES + ";IL" + TX_CTX + ";)I", true));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, closeFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, retAmt));

        Object[] fTry = new Object[]{cn.name, Opcodes.INTEGER, FRES, Opcodes.INTEGER, TX_CTX, Opcodes.INTEGER, IRES, IRES, TX};
        il.add(closeFail);
        il.add(new FrameNode(Opcodes.F_NEW, fTry.length, fTry, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        il.add(tryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, retZero));

        il.add(catchHandler);
        il.add(new FrameNode(Opcodes.F_NEW, fTry.length, fTry, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ATHROW));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, null));

        il.add(retAmt);
        il.add(new FrameNode(Opcodes.F_NEW, fBase.length, fBase, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fluid", "L" + FSTACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTACK, "getAmount", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_NEW, fBase.length, fBase, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 5;
        mn.maxLocals = 10;
    }

    // 11. ItemStackList.of(Container): .add -> .set(i, ...)
    private static void patchItemStackList(ClassNode cn) {
        MethodNode mn = req(cn, "of", "(Lnet/minecraft/world/Container;)L" + cn.name + ";");
        int n = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) i;
                if (mi.name.equals("add") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                    // stack: [list, item] -> insert ILOAD 2 before item? Easier: replace method body cleanly!
                    mn.instructions.clear();
                    mn.localVariables = null;
                    InsnList il = mn.instructions;
                    LabelNode loop = new LabelNode();
                    LabelNode done = new LabelNode();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/Container", "getContainerSize", "()I", true));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "withSize", "(I)L" + cn.name + ";", false));
                    il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    Object[] fl = new Object[]{"net/minecraft/world/Container", cn.name, Opcodes.INTEGER};
                    il.add(loop);
                    il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/Container", "getContainerSize", "()I", true));
                    il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/Container", "getItem", "(I)L" + ISTACK + ";", true));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new IincInsnNode(2, 1));
                    il.add(new JumpInsnNode(Opcodes.GOTO, loop));
                    il.add(done);
                    il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new InsnNode(Opcodes.ARETURN));
                    mn.maxStack = 4;
                    mn.maxLocals = 3;
                    n++;
                    break;
                }
            }
        }
        if (n != 1) throw new IllegalStateException("ItemStackList.of(Container) add not found");
    }

    // 12. MantleItemLayerModel$FaceData: store uMax in existing vMax slot (unused elsewhere!) so v * this.vMax + u == v * uMax + u
    private static void patchFaceData(ClassNode cn) {
        MethodNode init = req(cn, "<init>", "(II)V");
        int n = 0;
        for (AbstractInsnNode i = init.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.PUTFIELD) {
                FieldInsnNode fi = (FieldInsnNode) i;
                if (fi.owner.equals(cn.name) && fi.name.equals("vMax") && fi.desc.equals("I")) {
                    AbstractInsnNode prev = prevReal(i);
                    if (prev != null && prev.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) prev).var == 2) {
                        ((VarInsnNode) prev).var = 1; // uMax instead of vMax!
                        n++;
                        break;
                    }
                }
            }
        }
        if (n != 1) throw new IllegalStateException("FaceData PUTFIELD vMax <- ILOAD 2 not found");
    }

    // 13. ScalableElementScreen.drawScaledYUp: draw full tiles + remainder
    private static void patchScalableElement(ClassNode cn) {
        MethodNode mn = req(cn, "drawScaledYUp", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;III)I");
        mn.instructions.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode remCheck = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode loop = new LabelNode();
        // (this, graphics, xPos, yPos, height)
        // int full = height / this.h; int remainder = height % this.h;
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "h", "I"));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // full
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "h", "I"));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // remainder
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // i

        Object[] fLoop = new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, remCheck));
        // graphics.blit(TEXTURED, texture, xPos, yPos + height - (i + 1) * this.h, this.x, this.y, this.w, this.h, texW, texH)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texture", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "h", "I"));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "x", "I"));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "y", "I"));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "w", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "h", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texW", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texH", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit",
            "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIII)V", false));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(remCheck);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFLE, done));
        // draw remainder: at yPos if full > 0 (top tile), else yPos + (h - remainder) (bottom-aligned single tile)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "h", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // offset = h - remainder
        LabelNode drawTop = new LabelNode();
        LabelNode drawRem = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFGT, drawTop));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new JumpInsnNode(Opcodes.GOTO, drawRem));
        il.add(drawTop);
        Object[] fRem = new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new FrameNode(Opcodes.F_NEW, fRem.length, fRem, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(drawRem);
        il.add(new FrameNode(Opcodes.F_NEW, fRem.length, fRem, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9)); // remY
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texture", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "x", "I"));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "y", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "w", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texW", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texH", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit",
            "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIII)V", false));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "w", "I"));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 11;
        mn.maxLocals = 10;
    }

    // 14. MultiModuleScreen: flip return false -> true when module handled event
    private static void patchMultiModuleScreen(ClassNode cn) {
        String[][] targets = {
            {"mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"},
            {"mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z"},
            {"mouseScrolled", "(DDDD)Z"},
            {"mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"},
        };
        for (String[] t : targets) {
            MethodNode mn = req(cn, t[0], t[1]);
            int n = 0;
            for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i.getOpcode() == Opcodes.ICONST_0) {
                    AbstractInsnNode nxt = nextReal(i);
                    if (nxt != null && nxt.getOpcode() == Opcodes.IRETURN) {
                        mn.instructions.set(i, new InsnNode(Opcodes.ICONST_1));
                        n++;
                    }
                }
            }
            if (n != 1) throw new IllegalStateException("MultiModuleScreen." + t[0] + " expected 1 ICONST_0; IRETURN, found " + n);
        }
    }

    // 15. BookScreen.removed: clear advancements listener + call super.removed()
    private static void patchBookScreen(ClassNode cn) {
        MethodNode mn = req(cn, "removed", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode i = mn.instructions.getLast(); i != null; i = i.getPrevious()) {
            if (i.getOpcode() == Opcodes.RETURN) { ret = i; break; }
        }
        if (ret == null) throw new IllegalStateException("BookScreen.removed RETURN not found");
        LabelNode skipListener = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, skipListener));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, skipListener));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/LocalPlayer", "connection", "Lnet/minecraft/client/multiplayer/ClientPacketListener;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, skipListener));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/LocalPlayer", "connection", "Lnet/minecraft/client/multiplayer/ClientPacketListener;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientPacketListener", "getAdvancements", "()Lnet/minecraft/client/multiplayer/ClientAdvancements;", false));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientAdvancements", "setListener", "(Lnet/minecraft/client/multiplayer/ClientAdvancements$Listener;)V", false));
        ins.add(skipListener);
        ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "removed", "()V", false));
        mn.instructions.insertBefore(ret, ins);
    }

    // 16. ContentCrafting.load: index ShapedRecipe ingredients via PlacementInfo.slotsToIngredientIndex()
    private static void patchContentCrafting(ClassNode cn) {
        MethodNode mn = req(cn, "load", "()V");
        // Find bytecode pattern inside `if (crafting instanceof ShapedRecipe)`:
        // ILOAD 12; ALOAD 8; INVOKEINTERFACE List.size()I; IF_ICMPGE empty
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) i).var == 12) {
                AbstractInsnNode n1 = nextReal(i);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n1).var == 8
                        && n2 instanceof MethodInsnNode mi && mi.name.equals("size") && mi.owner.equals("java/util/List")
                        && n3 instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IF_ICMPGE) {
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/CraftingRecipe", "placementInfo", "()Lnet/minecraft/world/item/crafting/PlacementInfo;", true));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/PlacementInfo", "slotsToIngredientIndex", "()Lit/unimi/dsi/fastutil/ints/IntList;", false));
                    pre.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/IntList", "getInt", "(I)I", true));
                    pre.add(new VarInsnNode(Opcodes.ISTORE, 12));
                    pre.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    pre.add(new JumpInsnNode(Opcodes.IFLT, jmp.label));
                    mn.instructions.insertBefore(i, pre);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("ContentCrafting shaped idx check not found");
    }

    // 17. DropLecternBookPacket: require isWithinBlockInteractionRange(pos, 4.0) and ILecternBookItem
    private static void patchDropLecternPacket(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        // Insert reach check right after `ServerPlayer player = context.getSender(); if (player != null)` -> before `world.hasChunkAt(this.pos)`
        int nReach = 0, nBook = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.name.equals("hasChunkAt")) {
                AbstractInsnNode jmp = nextReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    // Replace IFNE ok; RETURN with: IFEQ ret; <reach check>; IFNE ok; ret: RETURN
                    // Even simpler: insert reach check right before `world.getBlockState` with explicit F_NEW frame.
                    AbstractInsnNode ret = nextReal(j);
                    if (ret != null && ret.getOpcode() == Opcodes.RETURN) {
                        LabelNode ok = new LabelNode();
                        InsnList reach = new InsnList();
                        reach.add(new VarInsnNode(Opcodes.ALOAD, 2)); // player
                        reach.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        reach.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BPOS + ";"));
                        reach.add(new LdcInsnNode(4.0d));
                        reach.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isWithinBlockInteractionRange", "(L" + BPOS + ";D)Z", false));
                        reach.add(new JumpInsnNode(Opcodes.IFNE, ok));
                        reach.add(new InsnNode(Opcodes.RETURN));
                        reach.add(ok);
                        reach.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "slimeknights/mantle/network/NetworkEvent$Context", SPLAYER, "net/minecraft/server/level/ServerLevel"}, 0, new Object[]{}));
                        AbstractInsnNode afterFrame = j.label;
                        while (afterFrame.getNext() instanceof LineNumberNode || afterFrame.getNext() instanceof FrameNode) {
                            afterFrame = afterFrame.getNext();
                        }
                        mn.instructions.insert(afterFrame, reach);
                        nReach++;
                    }
                }
            } else if (i instanceof MethodInsnNode mi && mi.name.equals("isEmpty") && mi.owner.equals(ISTACK)) {
                AbstractInsnNode jmp = nextReal(i);
                AbstractInsnNode loadBook = prevReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE && loadBook instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD) {
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, lv.var));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
                    chk.add(new TypeInsnNode(Opcodes.INSTANCEOF, LECTERN_BOOK));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insert(j, chk);
                    nBook++;
                }
            }
        }
        if (nReach != 1 || nBook != 1) throw new IllegalStateException("DropLecternBookPacket mismatch: reach=" + nReach + " book=" + nBook);
    }

    // 18. UpdateInventoryPagePacket: slot < getContainerSize() + AbstractBookItem
    private static void patchUpdateInventoryPage(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        int nBound = 0, nBook = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.name.equals("slot") && fi.owner.equals(cn.name)) {
                AbstractInsnNode jmp = nextReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFLT) {
                    InsnList b = new InsnList();
                    b.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    b.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slot", "I"));
                    b.add(new VarInsnNode(Opcodes.ALOAD, 2)); // player
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
                    b.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "getContainerSize", "()I", false));
                    b.add(new JumpInsnNode(Opcodes.IF_ICMPGE, j.label));
                    mn.instructions.insert(j, b);
                    nBound++;
                }
            } else if (i instanceof MethodInsnNode mi && mi.name.equals("isEmpty") && mi.owner.equals(ISTACK)) {
                AbstractInsnNode jmp = nextReal(i);
                AbstractInsnNode loadBook = prevReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE && loadBook instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD) {
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, lv.var));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
                    chk.add(new TypeInsnNode(Opcodes.INSTANCEOF, BOOK_ITEM));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insert(j, chk);
                    nBook++;
                }
            }
        }
        if (nBound != 1 || nBook != 1) throw new IllegalStateException("UpdateInventoryPagePacket mismatch: " + nBound + "," + nBook);
    }

    // 19. UpdateHeldPagePacket: AbstractBookItem
    private static void patchUpdateHeldPage(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        int nBook = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.name.equals("isEmpty") && mi.owner.equals(ISTACK)) {
                AbstractInsnNode jmp = nextReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
                    chk.add(new TypeInsnNode(Opcodes.INSTANCEOF, BOOK_ITEM));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insert(j, chk);
                    nBook++;
                }
            }
        }
        if (nBook != 1) throw new IllegalStateException("UpdateHeldPagePacket mismatch: " + nBook);
    }

    // 20. UpdateLecternPagePacket: isWithinBlockInteractionRange + ILecternBookItem
    private static void patchUpdateLecternPage(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        int nReach = 0, nBook = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.name.equals("isBlockLoaded")) {
                AbstractInsnNode jmp = nextReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    InsnList reach = new InsnList();
                    reach.add(new VarInsnNode(Opcodes.ALOAD, 2)); // player
                    reach.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    reach.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BPOS + ";"));
                    reach.add(new LdcInsnNode(4.0d));
                    reach.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isWithinBlockInteractionRange", "(L" + BPOS + ";D)Z", false));
                    LabelNode ok = new LabelNode();
                    reach.add(new JumpInsnNode(Opcodes.IFNE, ok));
                    reach.add(new InsnNode(Opcodes.RETURN));
                    reach.add(ok);
                    reach.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "slimeknights/mantle/network/NetworkEvent$Context", SPLAYER, LEVEL}, 0, new Object[]{}));
                    mn.instructions.insert(j, reach);
                    nReach++;
                }
            } else if (i instanceof MethodInsnNode mi && mi.name.equals("isEmpty") && mi.owner.equals(ISTACK)) {
                AbstractInsnNode jmp = nextReal(i);
                AbstractInsnNode loadBook = prevReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE && loadBook instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD) {
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, lv.var));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
                    chk.add(new TypeInsnNode(Opcodes.INSTANCEOF, LECTERN_BOOK));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insert(j, chk);
                    nBook++;
                }
            }
        }
        if (nReach != 1 || nBook != 1) throw new IllegalStateException("UpdateLecternPagePacket mismatch: reach=" + nReach + " book=" + nBook);
    }

    // 21. Ceramics ItemMixin: call properties.useBlockDescriptionPrefix() right before returning BLOCK_DESCRIPTION_ID
    private static void patchCeramicsItemMixin(ClassNode cn) {
        MethodNode mn = req(cn, "ceramics$blockDescription",
            "(L" + ITEM_PROPS + ";Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/resources/DependantName;");
        int n = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(ITEM_PROPS) && fi.name.equals("BLOCK_DESCRIPTION_ID")) {
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_PROPS, "useBlockDescriptionPrefix", "()L" + ITEM_PROPS + ";", false));
                pre.add(new InsnNode(Opcodes.POP));
                mn.instructions.insertBefore(i, pre);
                n++;
                break;
            }
        }
        if (n != 1) throw new IllegalStateException("Ceramics ItemMixin BLOCK_DESCRIPTION_ID not found");
    }

    // 22. Ceramics LegacyItemFluidResourceHandler: null-safe handler(ItemResource) across ctor + 5 methods
    private static void patchLegacyItemFluidHandler(ClassNode cn) {
        // Add private static helper oalgo$safeTanks(ItemAccess, Function)I
        MethodNode st = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeTanks", "(L" + IACC + ";Ljava/util/function/Function;)I", null, null);
        InsnList sil = st.instructions;
        LabelNode retOne = new LabelNode();
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "getResource", "()L" + IRES + ";", true));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "toStack", "()L" + ISTACK + ";", false));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "isEmpty", "()Z", false));
        sil.add(new JumpInsnNode(Opcodes.IFNE, retOne));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        sil.add(new TypeInsnNode(Opcodes.CHECKCAST, CFH));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new JumpInsnNode(Opcodes.IFNULL, retOne));
        sil.add(new InsnNode(Opcodes.ICONST_1));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CFH, "getTanks", "()I", true));
        sil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        sil.add(new InsnNode(Opcodes.IRETURN));
        sil.add(retOne);
        sil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{IACC, "java/util/function/Function"}, 0, new Object[]{}));
        sil.add(new InsnNode(Opcodes.ICONST_1));
        sil.add(new InsnNode(Opcodes.IRETURN));
        st.maxStack = 3;
        st.maxLocals = 4;
        cn.methods.add(st);

        // Patch <init>
        MethodNode init = req(cn, "<init>", "(L" + IACC + ";Ljava/util/function/Function;)V");
        init.instructions.clear();
        init.localVariables = null;
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeTanks", "(L" + IACC + ";Ljava/util/function/Function;)I", false));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "<init>", "(L" + IACC + ";I)V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "factory", "Ljava/util/function/Function;"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        init.maxStack = 4;
        init.maxLocals = 3;

        // Guard handler() == null in 5 methods
        // getResourceFrom: if (handler == null) return FluidResource.EMPTY
        MethodNode gr = req(cn, "getResourceFrom", "(L" + IRES + ";I)L" + FRES + ";");
        for (AbstractInsnNode i = gr.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) i).var == 3) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new FieldInsnNode(Opcodes.GETSTATIC, FRES, "EMPTY", "L" + FRES + ";"));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, IRES, Opcodes.INTEGER, CFH}, 0, new Object[]{}));
                gr.instructions.insert(i, g);
                break;
            }
        }
        // getAmountFrom: if (handler == null) return 0
        MethodNode ga = req(cn, "getAmountFrom", "(L" + IRES + ";I)I");
        for (AbstractInsnNode i = ga.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) i).var == 3) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.IRETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, IRES, Opcodes.INTEGER, CFH}, 0, new Object[]{}));
                ga.instructions.insert(i, g);
                break;
            }
        }
        // update: if (handler == null) return ItemResource.EMPTY
        MethodNode up = req(cn, "update", "(L" + IRES + ";IL" + FRES + ";I)L" + IRES + ";");
        for (AbstractInsnNode i = up.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) i).var == 5) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 5));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new FieldInsnNode(Opcodes.GETSTATIC, IRES, "EMPTY", "L" + IRES + ";"));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, IRES, Opcodes.INTEGER, FRES, Opcodes.INTEGER, CFH}, 0, new Object[]{}));
                up.instructions.insert(i, g);
                break;
            }
        }
        // isValid: if (handler == null) return false
        MethodNode iv = req(cn, "isValid", "(IL" + FRES + ";)Z");
        for (AbstractInsnNode i = iv.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.name.equals("handler")) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(Opcodes.DUP));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.POP));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.IRETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, FRES}, 1, new Object[]{CFH}));
                iv.instructions.insert(i, g);
                break;
            }
        }
        // getCapacity: if (handler == null) return 0
        MethodNode gc = req(cn, "getCapacity", "(IL" + FRES + ";)I");
        for (AbstractInsnNode i = gc.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.name.equals("handler")) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(Opcodes.DUP));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.POP));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.IRETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, FRES}, 1, new Object[]{CFH}));
                gc.instructions.insert(i, g);
                break;
            }
        }
    }

    // 23. Ceramics EmptyFluidCopyDataTransfer.getFluid: copy() before applyComponents()
    private static void patchEmptyFluidCopyData(ClassNode cn) {
        MethodNode mn = req(cn, "getFluid", "(L" + ISTACK + ";)L" + FSTACK + ";");
        int n = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(cn.superName) && mi.name.equals("getFluid")) {
                mn.instructions.insert(i, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTACK, "copy", "()L" + FSTACK + ";", false));
                n++;
                break;
            }
        }
        if (n != 1) throw new IllegalStateException("EmptyFluidCopyDataTransfer super.getFluid not found");
    }

    // 24. FluidTank & CisternTank drain(int, FluidAction): guard maxDrain <= 0
    private static void patchDrainGuard(ClassNode cn) {
        String actionDesc = "Lknightminer/ceramics/mantle/transfer/fluid/IFluidHandler$FluidAction;";
        MethodNode mn = req(cn, "drain", "(I" + actionDesc + ")L" + FSTACK + ";");
        LabelNode ok = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ILOAD, 1));
        pre.add(new JumpInsnNode(Opcodes.IFGT, ok));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, FSTACK, "EMPTY", "L" + FSTACK + ";"));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(ok);
        pre.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, "knightminer/ceramics/mantle/transfer/fluid/IFluidHandler$FluidAction"}, 0, new Object[]{}));
        mn.instructions.insert(pre);
    }

    // 25. Ceramics FluidType: synchronize of() on TYPES; MC 26.4 has no Fluids.FLOWING_LAVA
    private static boolean hasFlowingLavaRef(ClassNode cn) {
        MethodNode fe = req(cn, "fromExtended", "(L" + FLUID + ";)L" + cn.name + ";");
        for (AbstractInsnNode i = fe.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.owner.equals(FLUIDS) && fi.name.equals("FLOWING_LAVA")) {
                return true;
            }
        }
        return false;
    }

    private static void stripFlowingLava(ClassNode cn) {
        MethodNode fe = req(cn, "fromExtended", "(L" + FLUID + ";)L" + cn.name + ";");
        int fixed = 0;
        for (AbstractInsnNode i = fe.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(FLUIDS) && fi.name.equals("FLOWING_LAVA")) {
                AbstractInsnNode aload = prevReal(i);
                AbstractInsnNode prevJmp = prevReal(aload);
                AbstractInsnNode nextJmp = nextReal(i);
                if (aload instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD && lv.var == 0
                        && prevJmp instanceof JumpInsnNode pj && pj.getOpcode() == Opcodes.IF_ACMPEQ
                        && nextJmp instanceof JumpInsnNode nj && nj.getOpcode() == Opcodes.IF_ACMPNE) {
                    pj.setOpcode(Opcodes.IF_ACMPNE);
                    pj.label = nj.label;
                    // Remove dead FrameNode on the now-fallthrough old isLava label
                    for (AbstractInsnNode f = nj.getNext(); f != null; f = f.getNext()) {
                        if (f instanceof LabelNode) continue;
                        if (f instanceof LineNumberNode) continue;
                        if (f instanceof FrameNode) {
                            fe.instructions.remove(f);
                        }
                        break;
                    }
                    fe.instructions.remove(aload);
                    fe.instructions.remove(i);
                    fe.instructions.remove(nj);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("FluidType.fromExtended FLOWING_LAVA pattern not found: " + fixed);
    }

    private static void patchCeramicsFluidType(ClassNode cn) {
        if (hasMarker(cn)) {
            stripFlowingLava(cn);
            return;
        }
        MethodNode of = req(cn, "of", "(L" + FLUID + ";)L" + cn.name + ";");
        of.instructions.clear();
        of.tryCatchBlocks.clear();
        of.localVariables = null;
        InsnList il = of.instructions;
        LabelNode notEmpty = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode found = new LabelNode();
        LabelNode handler = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notEmpty));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "EMPTY", "L" + cn.name + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(notEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FLUID}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TYPES", "Ljava/util/Map;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.MONITORENTER));
        il.add(tryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TYPES", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, found));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "fromExtended", "(L" + FLUID + ";)L" + cn.name + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TYPES", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(found);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FLUID, "java/util/Map", cn.name}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(tryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(handler);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FLUID, "java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));
        of.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        of.maxStack = 3;
        of.maxLocals = 4;

        if (hasFlowingLavaRef(cn)) {
            stripFlowingLava(cn);
        }
    }

    // 26. Ceramics FluidContainerTransferManager.setTransfers: reset this.containerItems = null (PUTFIELD)
    private static boolean hasValidContainerItemsReset(ClassNode cn) {
        MethodNode mn = req(cn, "setTransfers", "(Ljava/util/List;)V");
        boolean hasPutField = false;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.owner.equals(cn.name) && fi.name.equals("containerItems")) {
                if (fi.getOpcode() == Opcodes.PUTSTATIC) return false;
                if (fi.getOpcode() == Opcodes.PUTFIELD) hasPutField = true;
            }
        }
        return hasPutField;
    }

    private static void patchCeramicsTransferManager(ClassNode cn) {
        MethodNode mn = req(cn, "setTransfers", "(Ljava/util/List;)V");
        // Fix any existing PUTSTATIC containerItems emitted by earlier v25 revision
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && fi.owner.equals(cn.name) && fi.name.equals("containerItems")) {
                AbstractInsnNode prev = prevReal(i);
                if (prev == null || prev.getOpcode() != Opcodes.ACONST_NULL) {
                    throw new IllegalStateException("Unexpected PUTSTATIC containerItems sequence");
                }
                mn.instructions.insertBefore(prev, new VarInsnNode(Opcodes.ALOAD, 0));
                fi.setOpcode(Opcodes.PUTFIELD);
                return;
            }
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode i = mn.instructions.getLast(); i != null; i = i.getPrevious()) {
            if (i.getOpcode() == Opcodes.RETURN) { ret = i; break; }
        }
        if (ret == null) throw new IllegalStateException("setTransfers RETURN not found");
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "containerItems", "Ljava/util/Set;"));
        mn.instructions.insertBefore(ret, ins);
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static boolean needsAbiHotfix(ClassNode cn) {
        if (cn.name.equals("knightminer/ceramics/mantle/fluid/type/FluidType")) {
            return hasFlowingLavaRef(cn);
        }
        if (cn.name.equals("knightminer/ceramics/mantle/fluid/transfer/FluidContainerTransferManager")) {
            return !hasValidContainerItemsReset(cn);
        }
        return false;
    }

    private static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn) && !needsAbiHotfix(cn)) return null;
        switch (cn.name) {
            case "slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidget" -> patchSideButtons(cn);
            case "slimeknights/tconstruct/smeltery/client/screen/module/GuiSmelteryTank" -> patchGuiSmelteryTank(cn);
            case "slimeknights/tconstruct/library/client/book/content/ContentTool" -> patchContentTool(cn);
            case "slimeknights/tconstruct/library/client/book/sectiontransformer/FluidEffectInjectingTransformer" -> patchFluidEffectTransformer(cn);
            case "slimeknights/tconstruct/mixin/NoMilkEffectMixin" -> patchNoMilk(cn);
            case "slimeknights/tconstruct/plugin/jei/util/GuiContainerTankHandler" -> patchGuiContainerTankHandler(cn);
            case "slimeknights/tconstruct/tables/client/inventory/TinkerStationScreen" -> patchTinkerStationScreen(cn);
            case "slimeknights/tconstruct/tools/client/ModifierClientEvents" -> patchModifierClientEvents(cn);
            case "slimeknights/mantle/inventory/MultiModuleContainerMenu" -> patchMultiModuleMenu(cn);
            case "slimeknights/mantle/item/ConstantFluidContainerWrapper" -> patchConstantFluidWrapper(cn);
            case "slimeknights/mantle/util/ItemStackList" -> patchItemStackList(cn);
            case "slimeknights/mantle/client/model/util/MantleItemLayerModel$FaceData" -> patchFaceData(cn);
            case "slimeknights/mantle/client/screen/ScalableElementScreen" -> patchScalableElement(cn);
            case "slimeknights/mantle/client/screen/MultiModuleScreen" -> patchMultiModuleScreen(cn);
            case "slimeknights/mantle/client/screen/book/BookScreen" -> patchBookScreen(cn);
            case "slimeknights/mantle/client/book/data/content/ContentCrafting" -> patchContentCrafting(cn);
            case "slimeknights/mantle/network/packet/DropLecternBookPacket" -> patchDropLecternPacket(cn);
            case "slimeknights/mantle/network/packet/UpdateInventoryPagePacket" -> patchUpdateInventoryPage(cn);
            case "slimeknights/mantle/network/packet/UpdateHeldPagePacket" -> patchUpdateHeldPage(cn);
            case "slimeknights/mantle/network/packet/UpdateLecternPagePacket" -> patchUpdateLecternPage(cn);
            case "knightminer/ceramics/mixin/ItemMixin" -> patchCeramicsItemMixin(cn);
            case "knightminer/ceramics/mantle/transfer/fluid/LegacyItemFluidResourceHandler" -> patchLegacyItemFluidHandler(cn);
            case "knightminer/ceramics/mantle/fluid/transfer/EmptyFluidCopyDataTransfer" -> patchEmptyFluidCopyData(cn);
            case "knightminer/ceramics/mantle/transfer/fluid/FluidTank" -> patchDrainGuard(cn);
            case "knightminer/ceramics/util/tank/CisternTank" -> patchDrainGuard(cn);
            case "knightminer/ceramics/mantle/fluid/type/FluidType" -> patchCeramicsFluidType(cn);
            case "knightminer/ceramics/mantle/fluid/transfer/FluidContainerTransferManager" -> patchCeramicsTransferManager(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        try {
            verify(out);
        } catch (Throwable t) {
            throw new RuntimeException("verify failed for " + cn.name, t);
        }
        return out;
    }

    private static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_DEBUG);
        if (!hasMarker(cn)) return false;
        return !needsAbiHotfix(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("check")) {
            for (int i = 1; i < args.length; i++) {
                if (!checkClass(Files.readAllBytes(Path.of(args[i])))) {
                    System.out.println("UNPATCHED:" + args[i]);
                    return;
                }
            }
            System.out.println("PATCHED");
        } else if (mode.equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) System.out.println("ALREADY_PATCHED");
            else {
                Files.write(Path.of(args[2]), res);
                System.out.println("PATCHED");
            }
        } else {
            throw new IllegalArgumentException("Bad mode: " + mode);
        }
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyTkS07 {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyTkS07.class.getClassLoader();
        int ok = 0;
        for (String name : args) {
            try {
                Class<?> c = Class.forName(name, false, cl);
                c.getDeclaredMethods();
                System.out.println("OK " + name);
                ok++;
            } catch (VerifyError | ClassFormatError e) {
                System.out.println("VERIFY_FAIL " + name + ": " + e);
                System.exit(1);
            } catch (NoClassDefFoundError | TypeNotPresentException e) {
                System.out.println("OK_LINK " + name + " (" + e.getMessage() + ")");
                ok++;
            }
        }
        System.out.println("SUMMARY ok=" + ok + " fail=0");
    }
}
"""


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchTinkersSlice07.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    java = find_java_tool("java")
    res = subprocess.run([java, "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchTinkersSlice07", *args],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, dups, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    files = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for idx, cls in enumerate(TARGET_CLASSES):
            p = wd / f"chk_{idx}.class"
            p.write_bytes(zf.read(cls))
            files.append(str(p))
        for gj in GEODE_JSONS:
            _, needs = patch_geode_json(zf.read(gj))
            if needs:
                return f"UNPATCHED:{gj}"
    return run_helper(wd, asm_cp, "check", *files)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for idx, cls in enumerate(TARGET_CLASSES):
            inp = wd / f"in_{idx}.class"
            outp = wd / f"out_{idx}.class"
            inp.write_bytes(zf.read(cls))
            st = run_helper(wd, asm_cp, "patch", str(inp), str(outp))
            if st == "PATCHED":
                replacements[cls] = outp.read_bytes()
        for gj in GEODE_JSONS:
            new_b, changed = patch_geode_json(zf.read(gj))
            if changed:
                replacements[gj] = new_b
    if not replacements:
        return "ALREADY_PATCHED"
    rewrite_jar_atomic(jar_path, replacements)
    bad, dups, bad_jij = verify_jar_integrity(jar_path)
    if bad is not None or dups != 0 or bad_jij:
        raise RuntimeError(f"Integrity failed: testzip={bad}, dups={dups}, bad_jij={bad_jij}")
    return f"PATCHED({len(replacements)})"


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp_parts = [str(wd), str(jar_path)]
    if MC_CACHE_ROOT.exists():
        for j in sorted(MC_CACHE_ROOT.rglob("*.jar")):
            if "-sources" not in j.name:
                cp_parts.append(str(j))
    for extra in (
        Path(r"C:\oalgocraft\_build\merged-suites-v4\JEI-Suite-26.4.jar"),
        Path(r"C:\oalgocraft\_build\merged-suites-v4\Create-Suite-26.4.jar"),
    ):
        if extra.exists():
            cp_parts.append(str(extra))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    src = wd / "JvmVerifyTkS07.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run([javac, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "tk_s07_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run([java, "-Xverify:all", f"@{argfile}", "JvmVerifyTkS07", *cls_names],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"HotSpot -Xverify:all failed:\n{res.stdout}")
    return res.stdout.strip().splitlines()[-1]


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="tk_s07_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, dups, bad_jij = verify_jar_integrity(s1)
        javap = find_java_tool("javap")
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        jp = subprocess.run([javap, "-cp", str(s1), "-p", "-c", "-v", *cls_names],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        javap_ok = jp.returncode == 0 and not any(line.lstrip().startswith("Error:") for line in jp.stdout.splitlines())
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read("slimeknights/mantle/Mantle.class"))
        neg_out = run_helper(wd, asm_cp, "check", str(neg))
        neg_ok = neg_out.startswith("UNPATCHED:")
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} dups={dups} bad_jij={bad_jij} javap_ok={javap_ok} jvm=[{jvm_v}] sha256={h1}")
        if not (idem and det and neg_ok and bad is None and dups == 0 and not bad_jij and javap_ok):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="tk_s07_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
