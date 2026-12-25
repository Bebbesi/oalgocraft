#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for McJty-Suite-26.4.jar (Wave 3, Slice 29).

Fixes real, proven MC 26.4 & gameplay bugs (zero speculative churn):
  1. `mcjty/lib/container/GenericContainer`: Call `slot.set(stack)` before `slot.setChanged()` in
     `quickMoveStack` partial-extract `else` branch AND both `moveItemStackTo` partial-merge branches
     (fixes P0 infinite item dupe / item void under NeoForge 26.4 `StackCopySlot` copy semantics).
  2. `mcjty/lib/blocks/BaseBlock`: Return `genericTileEntity.checkAccess(player)` in `checkAccess`
     instead of discarding it and always returning `false` (fixes P0 auth bypass).
  3. `mcjty/lib/varia/TeleportationTools`: Guard `facing != null` in `teleportEntity` before
     `BlockPos.relative(facing, 4)` (fixes P0 live NPE from `BuilderTileEntity:2026`).
  4. `mcjty/lib/container/CraftingSlot`: Move `this.removeCount = 0` AFTER `firePlayerSmeltedEvent`.
  5. `mcjty/lib/varia/Tools`: Save/set/restore `fakePlayer` main-hand stack with `blockStack` in
     `placeStackAt` and return `null` when `!place(...).consumesAction()`.
  6. `mcjty/rftoolsbuilder/modules/builder/blocks/SupportBlock`: Rewrite `removeBlock` to iterative
     BFS with `HashSet<BlockPos>` visited + `world.isLoaded(offset)` + cap `4096`.
  7. `mcjty/rftoolsbuilder/modules/builder/blocks/BuilderTileEntity`: Fix `chunkLoad` passing
     `add=false, ticking=false` to `TicketController.forceChunk` -> `true, true`.
  8. `mcjty/rftoolsbuilder/modules/scanner/blocks/{Composer,Projector,Scanner}TileEntity`: Remove
     duplicate `Containers.dropItemStack` loop in `preRemoveSideEffects` (loot tables already drop
     `ITEM_INVENTORY` -> fixes P0 100% inventory dupe on break).
  9. `mcjty/xnet/modules/controller/blocks/TileEntityController`: Add `tagCompound.put("channel" + i, channelTag)`
     inside `saveAdditional` loop (fixes P0 wipe of all channel/connector runtime NBT on save).
 10. `mcjty/xnet/modules/cables/client/GenericCableBakedModel`: Guard `!(mimic.getBlock() instanceof GenericCableBlock)`
     instead of `mimic.getBlock() != state.getBlock()` (prevents `StackOverflowError` on mutual mimics).
 11. `terrails/xnetgases/module/logic/ChemicalLogicChannelSettings`: Null-check `connectedBlock`
     before `this.outputs.add(connectedBlock)` in `updateCache` (fixes P0 guaranteed NPE every tick).
 12. `mcjty/rftoolsutility/modules/teleporter/network/PacketAllReceiversReady`: Assign
     `this.destinationList = List.copyOf(destinationList)` in record ctor (fixes P0 100% NPE).
 13. `mcjty/rftoolsutility/modules/environmental/blocks/EnvironmentalControllerTileEntity`: Wrap
     `new HashSet<>(data.players())` in `addPlayer`/`delPlayer` (fixes P0 `UnsupportedOperationException`),
     and null-check `this.environmentModules` in `deactivate`.
 14. `mcjty/rftoolsutility/modules/teleporter/blocks/MatterReceiverTileEntity`: Only construct
     `cachedPos` in `loadAdditional` when `tag.contains("cachedX")` (prevents wiping receiver at `(0,0,0)`).
 15. `mcjty/rftoolsutility/modules/teleporter/client/GuiDialingDevice`: Use `List.set` instead of
     `List.add` in `changeFavorite` (fixes duplicate row on every favorite toggle).
 16. `mcjty/rftoolsutility/modules/teleporter/blocks/MatterTransmitterBlock`: Use `Objects.equals`
     instead of boxed `Integer ==` in `getDialInfoClient` (fixes `"?"` tooltip for IDs >= 128).
 17. `mcjty/rftoolsutility/modules/screen/network/PacketGetScreenData`: Null-check `world` before
     `world.hasChunkAt(...)`.
 18. `mcjty/rftoolsutility/modules/logic/network/PacketSetRedstone`: Null-check `channel` and clamp
     `redstone` to `[0, 15]`.
 19. `mcjty/rftoolsutility/modules/logic/blocks/SensorTileEntity`: Guard `maxAge > 0` before
     `age * 100 / maxAge` (prevents `/ by zero`).
 20. `mcjty/lib/varia/BlockPosTools`: Check `array.length < 3` instead of `== 0` in `read`.

Uses OW2 ASM 9.x (`EXPAND_FRAMES` + `COMPUTE_MAXS` + explicit `F_NEW` frames; NEVER `COMPUTE_FRAMES`),
verified with `CheckClassAdapter` + `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\McJty-Suite-26.4.jar")

TARGET_CLASSES = (
    "mcjty/lib/container/GenericContainer.class",
    "mcjty/lib/blocks/BaseBlock.class",
    "mcjty/lib/varia/TeleportationTools.class",
    "mcjty/lib/container/CraftingSlot.class",
    "mcjty/lib/varia/Tools.class",
    "mcjty/lib/varia/BlockPosTools.class",
    "mcjty/rftoolsbuilder/modules/builder/blocks/SupportBlock.class",
    "mcjty/rftoolsbuilder/modules/builder/blocks/BuilderTileEntity.class",
    "mcjty/rftoolsbuilder/modules/scanner/blocks/ComposerTileEntity.class",
    "mcjty/rftoolsbuilder/modules/scanner/blocks/ProjectorTileEntity.class",
    "mcjty/rftoolsbuilder/modules/scanner/blocks/ScannerTileEntity.class",
    "mcjty/xnet/modules/controller/blocks/TileEntityController.class",
    "mcjty/xnet/modules/cables/client/GenericCableBakedModel.class",
    "terrails/xnetgases/module/logic/ChemicalLogicChannelSettings.class",
    "mcjty/rftoolsutility/modules/teleporter/network/PacketAllReceiversReady.class",
    "mcjty/rftoolsutility/modules/environmental/blocks/EnvironmentalControllerTileEntity.class",
    "mcjty/rftoolsutility/modules/teleporter/blocks/MatterReceiverTileEntity.class",
    "mcjty/rftoolsutility/modules/teleporter/client/GuiDialingDevice.class",
    "mcjty/rftoolsutility/modules/teleporter/blocks/MatterTransmitterBlock.class",
    "mcjty/rftoolsutility/modules/screen/network/PacketGetScreenData.class",
    "mcjty/rftoolsutility/modules/logic/network/PacketSetRedstone.class",
    "mcjty/rftoolsutility/modules/logic/blocks/SensorTileEntity.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMcJtyV25 {
    static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static Object[] computeLocalsAt(String owner, MethodNode mn, AbstractInsnNode target) {
        try {
            BasicInterpreter exact = new BasicInterpreter(Opcodes.ASM9) {
                @Override
                public BasicValue newValue(Type t) {
                    if (t == null) return BasicValue.UNINITIALIZED_VALUE;
                    if (t.getSort() == Type.VOID) return null;
                    if (t.getSort() == Type.OBJECT || t.getSort() == Type.ARRAY) return new BasicValue(t);
                    return super.newValue(t);
                }
                @Override
                public BasicValue merge(BasicValue v1, BasicValue v2) {
                    if (v1.equals(v2)) return v1;
                    Type t1 = v1.getType(), t2 = v2.getType();
                    if (t1 != null && t2 != null && (t1.getSort() == Type.OBJECT || t1.getSort() == Type.ARRAY)
                            && (t2.getSort() == Type.OBJECT || t2.getSort() == Type.ARRAY)) {
                        return BasicValue.REFERENCE_VALUE;
                    }
                    return BasicValue.UNINITIALIZED_VALUE;
                }
            };
            Frame<BasicValue>[] frames = new Analyzer<>(exact).analyze(owner, mn);
            int idx = mn.instructions.indexOf(target);
            Frame<BasicValue> f = frames[idx];
            if (f == null) throw new IllegalStateException("Null frame at " + owner + "." + mn.name);
            int n = f.getLocals();
            while (n > 0 && f.getLocal(n - 1) == BasicValue.UNINITIALIZED_VALUE) n--;
            Object[] out = new Object[n];
            for (int i = 0; i < n; i++) out[i] = toFrameType(f.getLocal(i));
            return out;
        } catch (AnalyzerException e) {
            throw new IllegalStateException("Analyze failed on " + owner + "." + mn.name + ": " + e.getMessage(), e);
        }
    }

    static Object toFrameType(BasicValue v) {
        if (v == null || v == BasicValue.UNINITIALIZED_VALUE) return Opcodes.TOP;
        Type t = v.getType();
        if (t == null) return Opcodes.TOP;
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.OBJECT -> t.getInternalName();
            case Type.ARRAY -> t.getDescriptor();
            default -> Opcodes.TOP;
        };
    }

    static byte[] fail(String msg) { throw new IllegalStateException(msg); }

    // 1. GenericContainer: slot.set(stack) before slot.setChanged() in quickMoveStack + moveItemStackTo
    static byte[] patchGenericContainer(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mQm = findMethod(cn, "quickMoveStack", null);
        MethodNode mMv = findMethod(cn, "moveItemStackTo", null);
        int qmFix = 0, mvFix = 0;
        // In quickMoveStack: look for `slot.setChanged()` right after `slot.set(ItemStack.EMPTY)` else-branch
        for (AbstractInsnNode n = mQm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/inventory/Slot") && mi.name.equals("setChanged")) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                    // Check if previous instruction is already `slot.set(origStack)`
                    AbstractInsnNode p2 = prevReal(prev);
                    if (p2 instanceof MethodInsnNode pm && pm.name.equals("set") && pm.owner.equals("net/minecraft/world/inventory/Slot")) continue;
                    // Find `origStack` var (from `slot.getItem(); astore origStack`)
                    int origVar = -1;
                    for (AbstractInsnNode k = mQm.instructions.getFirst(); k != null; k = k.getNext()) {
                        if (k instanceof MethodInsnNode km && km.name.equals("getItem")) {
                            AbstractInsnNode st = nextReal(km);
                            if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) { origVar = sv.var; break; }
                        }
                    }
                    if (origVar < 0) fail("GenericContainer.quickMoveStack missing origVar");
                    qmFix++;
                    if (!checkOnly) {
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ALOAD, v.var));
                        il.add(new VarInsnNode(Opcodes.ALOAD, origVar));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "set", "(Lnet/minecraft/world/item/ItemStack;)V", false));
                        mQm.instructions.insertBefore(prev, il);
                    }
                }
            }
        }
        // In moveItemStackTo: look for `itemstack1.setCount(...); slot.setChanged();`
        for (AbstractInsnNode n = mMv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/inventory/Slot") && mi.name.equals("setChanged")) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                    AbstractInsnNode p2 = prevReal(prev);
                    if (p2 instanceof MethodInsnNode pm && pm.name.equals("setCount")) {
                        mvFix++;
                        if (!checkOnly) {
                            // Find itemstack1 local: the ALOAD right before `setCount` arg calculation (first ALOAD after `slot.getItem()`)
                            int is1Var = -1;
                            for (AbstractInsnNode k = mMv.instructions.getFirst(); k != null; k = k.getNext()) {
                                if (k instanceof MethodInsnNode km && km.name.equals("getItem")) {
                                    AbstractInsnNode st = nextReal(km);
                                    if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) { is1Var = sv.var; break; }
                                }
                            }
                            if (is1Var < 0) fail("GenericContainer.moveItemStackTo missing is1Var");
                            InsnList il = new InsnList();
                            il.add(new VarInsnNode(Opcodes.ALOAD, v.var));
                            il.add(new VarInsnNode(Opcodes.ALOAD, is1Var));
                            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "set", "(Lnet/minecraft/world/item/ItemStack;)V", false));
                            mMv.instructions.insertBefore(prev, il);
                        }
                    }
                }
            }
        }
        if (qmFix == 0 && mvFix == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    // 2. BaseBlock.checkAccess: return genericTileEntity.checkAccess(player) instead of POP + ICONST_0
    static byte[] patchBaseBlock(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "checkAccess", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/block/entity/BlockEntity;)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("mcjty/lib/tileentity/GenericTileEntity") && mi.name.equals("checkAccess")) {
                AbstractInsnNode n1 = nextReal(mi);
                if (n1 != null && n1.getOpcode() == Opcodes.POP) {
                    if (checkOnly) return new byte[0];
                    mn.instructions.set(n1, new InsnNode(Opcodes.IRETURN));
                    return emitVerified(cn);
                }
                if (n1 != null && n1.getOpcode() == Opcodes.IRETURN) return null;
            }
        }
        return null;
    }

    // 3. TeleportationTools.fixOrientation: guard facing == null before facing != Direction.DOWN
    static byte[] patchTeleportationTools(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "fixOrientation", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/core/Direction") && fi.name.equals("DOWN")) {
                AbstractInsnNode loadFacing = prevReal(fi);
                AbstractInsnNode maybeNonNull = prevReal(loadFacing);
                if (maybeNonNull instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFNULL) return null;
                if (checkOnly) return new byte[0];
                JumpInsnNode cmpDown = (JumpInsnNode) nextReal(fi);
                if (!(loadFacing instanceof VarInsnNode)) fail("TeleportationTools missing facing load");
                VarInsnNode vf = (VarInsnNode) loadFacing;
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, vf.var));
                g.add(new JumpInsnNode(Opcodes.IFNULL, cmpDown.label));
                mn.instructions.insertBefore(loadFacing, g);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 4. CraftingSlot.checkTakeAchievements: swap removeCount=0 AFTER firePlayerSmeltedEvent
    static byte[] patchCraftingSlot(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "checkTakeAchievements", null);
        AbstractInsnNode putZero = null, fire = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("removeCount")) putZero = fi;
            if (n instanceof MethodInsnNode mi && mi.name.equals("firePlayerSmeltedEvent")) fire = mi;
        }
        if (putZero == null || fire == null) return null;
        if (mn.instructions.indexOf(putZero) > mn.instructions.indexOf(fire)) return null;
        if (checkOnly) return new byte[0];
        // Move `aload 0; iconst_0; putfield removeCount` to right after `fire`
        AbstractInsnNode zero = prevReal(putZero);
        AbstractInsnNode aload = prevReal(zero);
        mn.instructions.remove(aload);
        mn.instructions.remove(zero);
        mn.instructions.remove(putZero);
        InsnList tail = new InsnList();
        tail.add(aload);
        tail.add(zero);
        tail.add(putZero);
        mn.instructions.insert(fire, tail);
        return emitVerified(cn);
    }

    // 5. Tools.placeStackAt: set/restore fakePlayer main-hand stack with blockStack around BlockItem.place(BlockPlaceContext)
    static byte[] patchTools(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "placeStackAt", null);
        String oldDesc = "(Lnet/minecraft/world/item/BlockItem;Lnet/minecraft/world/item/context/UseOnContext;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/InteractionResult;";
        String newDesc = "(Lnet/minecraft/world/item/BlockItem;Lnet/minecraft/world/item/context/BlockPlaceContext;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/InteractionResult;";
        MethodNode existing = null;
        for (MethodNode m : cn.methods) if (m.name.equals("oalgo$placeBlockItem")) existing = m;
        if (existing != null && existing.desc.equals(newDesc)) return null;
        if (existing != null && !existing.desc.equals(oldDesc)) fail("Tools.oalgo$placeBlockItem unexpected desc: " + existing.desc);
        if (checkOnly) return new byte[0];
        if (existing != null) {
            cn.methods.remove(existing);
            boolean updatedCall = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(cn.name) && mi.name.equals("oalgo$placeBlockItem") && mi.desc.equals(oldDesc)) {
                    mi.desc = newDesc;
                    updatedCall = true;
                }
            }
            if (!updatedCall) fail("Tools.placeStackAt missing old oalgo$placeBlockItem call");
        } else {
            boolean replaced = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/BlockItem") && mi.name.equals("place")) {
                    // Replace `blockItem.place(ctx)` with `oalgo$placeBlockItem(blockItem, ctx, blockStack)` (blockStack is param 1 of placeStackAt!)
                    mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 1));
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$placeBlockItem", newDesc, false));
                    replaced = true;
                    break;
                }
            }
            if (!replaced) return null;
        }
        // Add helper oalgo$placeBlockItem(BlockItem item, BlockPlaceContext ctx, ItemStack stack) -> InteractionResult
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$placeBlockItem", newDesc, null, null);
        InsnList hi = h.instructions;
        LabelNode tStart = new LabelNode(), tEnd = new LabelNode(), tHandler = new LabelNode(), noPlayer = new LabelNode();
        // Player p = ctx.getPlayer(); (declared on UseOnContext, inherited by BlockPlaceContext)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/context/UseOnContext", "getPlayer", "()Lnet/minecraft/world/entity/player/Player;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, noPlayer));
        // ItemStack prev = p.getMainHandItem();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getMainHandItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionHand", "MAIN_HAND", "Lnet/minecraft/world/InteractionHand;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "setItemInHand", "(Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/item/ItemStack;)V", false));
        hi.add(tStart);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/BlockItem", "place", "(Lnet/minecraft/world/item/context/BlockPlaceContext;)Lnet/minecraft/world/InteractionResult;", false));
        hi.add(tEnd);
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionHand", "MAIN_HAND", "Lnet/minecraft/world/InteractionHand;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "setItemInHand", "(Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/item/ItemStack;)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(tHandler);
        hi.add(fNew(new Object[]{"net/minecraft/world/item/BlockItem", "net/minecraft/world/item/context/BlockPlaceContext", "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack"}, new Object[]{"java/lang/Throwable"}));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionHand", "MAIN_HAND", "Lnet/minecraft/world/InteractionHand;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "setItemInHand", "(Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/item/ItemStack;)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new InsnNode(Opcodes.ATHROW));
        hi.add(noPlayer);
        hi.add(fNew(new Object[]{"net/minecraft/world/item/BlockItem", "net/minecraft/world/item/context/BlockPlaceContext", "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player"}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/BlockItem", "place", "(Lnet/minecraft/world/item/context/BlockPlaceContext;)Lnet/minecraft/world/InteractionResult;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        h.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tHandler, null));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 6. BlockPosTools.read: array.length == 0 -> array.length < 3
    static byte[] patchBlockPosTools(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "read", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARRAYLENGTH) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    if (checkOnly) return new byte[0];
                    mn.instructions.insertBefore(j, new InsnNode(Opcodes.ICONST_3));
                    j.setOpcode(Opcodes.IF_ICMPGE);
                    return emitVerified(cn);
                }
                if (nxt != null && nxt.getOpcode() == Opcodes.ICONST_3) return null;
            }
        }
        return null;
    }

    // 7. SupportBlock.removeBlock: iterative BFS with HashSet visited + isLoaded + cap 4096
    static byte[] patchSupportBlock(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "removeBlock", "(Lnet/minecraft/world/level/Level;Ljava/util/Deque;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals("java/util/HashSet")) return null;
        }
        if (checkOnly) return new byte[0];
        // Clean full replacement of private void removeBlock(Level world, Deque<BlockPos> todo)
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
        LabelNode lDx = new LabelNode(), lDxEnd = new LabelNode();
        LabelNode lDy = new LabelNode(), lDyEnd = new LabelNode();
        LabelNode lDz = new LabelNode(), lDzEnd = new LabelNode();
        LabelNode lCheck = new LabelNode(), lNextZ = new LabelNode();
        // Set<BlockPos> visited = new HashSet<>(todo);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // int removed = 0;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        Object[] topLoc = {cn.name, "net/minecraft/world/level/Level", "java/util/Deque", "java/util/HashSet", Opcodes.INTEGER};
        il.add(lLoop);
        il.add(fNew(topLoc, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        // BlockPos c = (BlockPos) todo.pollFirst();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "pollFirst", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // if (!world.isLoaded(c)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        // world.setBlockAndUpdate(c, Blocks.AIR.defaultBlockState()); removed++;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "setBlockAndUpdate", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(4, 1));
        // for dx=-1..1, dy=-1..1, dz=-1..1
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] dxLoc = {cn.name, "net/minecraft/world/level/Level", "java/util/Deque", "java/util/HashSet", Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER};
        il.add(lDx);
        il.add(fNew(dxLoc, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDxEnd));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        Object[] dyLoc = {cn.name, "net/minecraft/world/level/Level", "java/util/Deque", "java/util/HashSet", Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lDy);
        il.add(fNew(dyLoc, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDyEnd));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        Object[] dzLoc = {cn.name, "net/minecraft/world/level/Level", "java/util/Deque", "java/util/HashSet", Opcodes.INTEGER, "net/minecraft/core/BlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lDz);
        il.add(fNew(dzLoc, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDzEnd));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheck));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheck));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(lCheck);
        il.add(fNew(dzLoc, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "offset", "(III)Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        // if (visited.size() < 4096 && world.isLoaded(offset) && !visited.contains(offset) && world.getBlockState(offset).getBlock() == this) { visited.add(offset); todo.addLast(offset); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "addLast", "(Ljava/lang/Object;)V", true));
        il.add(lNextZ);
        il.add(fNew(dzLoc, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDz));
        il.add(lDzEnd);
        il.add(fNew(dyLoc, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDy));
        il.add(lDyEnd);
        il.add(fNew(dxLoc, new Object[]{}));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDx));
        il.add(lDxEnd);
        il.add(fNew(topLoc, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(fNew(topLoc, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return emitVerified(cn);
    }

    // 8. BuilderTileEntity.chunkLoad: forceChunk(..., false, false) -> (..., true, true)
    static byte[] patchBuilderTileEntity(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "chunkLoad", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("forceChunk")) {
                AbstractInsnNode b2 = prevReal(mi);
                AbstractInsnNode b1 = prevReal(b2);
                if (b1.getOpcode() == Opcodes.ICONST_0 && b2.getOpcode() == Opcodes.ICONST_0) {
                    if (checkOnly) return new byte[0];
                    mn.instructions.set(b1, new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(b2, new InsnNode(Opcodes.ICONST_1));
                    return emitVerified(cn);
                }
                if (b1.getOpcode() == Opcodes.ICONST_1 && b2.getOpcode() == Opcodes.ICONST_1) return null;
            }
        }
        return null;
    }

    // 9-11. Scanner/Composer/Projector TileEntity.preRemoveSideEffects: remove Containers.dropItemStack loop (loot table drops ITEM_INVENTORY)
    static byte[] patchScannerDropDupe(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "preRemoveSideEffects", null);
        boolean hasDrop = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/Containers") && mi.name.equals("dropItemStack")) {
                hasDrop = true; break;
            }
        }
        if (!hasDrop) return null;
        if (checkOnly) return new byte[0];
        // Simply call super.preRemoveSideEffects(state, pos, moving) and return!
        // Find the `invokespecial super.preRemoveSideEffects` call and keep from its `aload 0` to `return`!
        MethodInsnNode superCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.name.equals("preRemoveSideEffects")) {
                superCall = mi; break;
            }
        }
        if (superCall == null) fail(cn.name + " missing super.preRemoveSideEffects");
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superCall.owner, superCall.name, superCall.desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return emitVerified(cn);
    }

    // 12. TileEntityController.saveAdditional: add tagCompound.put("channel" + i, channelTag)
    static byte[] patchTileEntityController(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "saveAdditional", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && idy.name.equals("makeConcatWithConstants")) {
                // Check if "channel\u0001" is already in saveAdditional
                for (Object bsmArg : idy.bsmArgs) {
                    if (bsmArg instanceof String s && s.startsWith("channel")) return null;
                }
            }
            if (n instanceof LdcInsnNode l && "channel".equals(l.cst)) return null;
        }
        if (checkOnly) return new byte[0];
        // Find `channelTag.put("connectors", connectorsTag); pop;` and insert `tagCompound.put("channel" + i, channelTag); pop;` right after!
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "connectors".equals(l.cst)) {
                AbstractInsnNode putCall = nextReal(nextReal(l));
                if (!(putCall instanceof MethodInsnNode pm && pm.name.equals("put"))) continue;
                AbstractInsnNode pop = nextReal(putCall);
                AbstractInsnNode chTagLoad = prevReal(l); // ALOAD channelTagVar
                if (!(chTagLoad instanceof VarInsnNode) || chTagLoad.getOpcode() != Opcodes.ALOAD) fail("TileEntityController missing channelTagVar");
                VarInsnNode cv = (VarInsnNode) chTagLoad;
                // Local 2 is tagCompound (local 1 is ValueOutput!); local 5 is loop var i (from ControllerData.channels().get(i)).
                int iVar = -1;
                for (AbstractInsnNode p = l.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof MethodInsnNode chm && chm.name.equals("channels") && chm.owner.endsWith("ControllerData")) {
                        AbstractInsnNode iload = nextReal(chm);
                        if (iload instanceof VarInsnNode iv && iv.getOpcode() == Opcodes.ILOAD) { iVar = iv.var; break; }
                    }
                }
                if (iVar < 0) fail("TileEntityController missing loop var i");
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 2)); // tagCompound (NOT local 1 which is ValueOutput!)
                add.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
                add.add(new InsnNode(Opcodes.DUP));
                add.add(new LdcInsnNode("channel"));
                add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
                add.add(new VarInsnNode(Opcodes.ILOAD, iVar));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
                add.add(new VarInsnNode(Opcodes.ALOAD, cv.var));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "put", "(Ljava/lang/String;Lnet/minecraft/nbt/Tag;)Lnet/minecraft/nbt/Tag;", false));
                add.add(new InsnNode(Opcodes.POP));
                mn.instructions.insert(pop, add);
                return emitVerified(cn);
            }
        }
        return fail("TileEntityController.saveAdditional missing connectors put");
    }

    // 13. GenericCableBakedModel: prevent mutual mimic recursion between distinct GenericCableBlock subclasses
    static byte[] patchGenericCableBakedModel(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/block/state/BlockState") && mi.name.equals("getBlock")) {
                    AbstractInsnNode n1 = nextReal(mi);
                    // Look for pattern: mimic.getBlock() != state.getBlock() (IF_ACMPEQ)
                    if (n1 instanceof VarInsnNode) {
                        AbstractInsnNode n2 = nextReal(n1);
                        AbstractInsnNode n3 = nextReal(n2);
                        if (n2 instanceof MethodInsnNode m2 && m2.name.equals("getBlock")
                                && n3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) {
                            if (checkOnly) return new byte[0];
                            // Replace `state.getBlock(); IF_ACMPEQ target` with `INSTANCEOF GenericCableBlock; IFNE target`!
                            mn.instructions.remove(n1);
                            mn.instructions.set(n2, new TypeInsnNode(Opcodes.INSTANCEOF, "mcjty/xnet/modules/cables/blocks/GenericCableBlock"));
                            j.setOpcode(Opcodes.IFNE);
                            return emitVerified(cn);
                        }
                    }
                }
            }
        }
        return null;
    }

    // 14. ChemicalLogicChannelSettings.updateCache: null-check connectedBlock before this.outputs.add
    static byte[] patchChemicalLogicChannelSettings(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "updateCache", null);
        // Find all `this.outputs.add(var)` calls; guard the last one (routed) if unguarded
        AbstractInsnNode lastAdd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("outputs")) {
                AbstractInsnNode load = nextReal(fi);
                AbstractInsnNode add = nextReal(load);
                if (add instanceof MethodInsnNode mi && mi.name.equals("add")) {
                    lastAdd = fi;
                }
            }
        }
        if (lastAdd == null) return null;
        AbstractInsnNode thisLoad = prevReal(lastAdd);
        AbstractInsnNode cbLoad = nextReal(lastAdd);
        // Check if already guarded by `if (cb != null)` right before thisLoad
        AbstractInsnNode prevCheck = prevReal(thisLoad);
        if (prevCheck instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFNULL) return null;
        if (checkOnly) return new byte[0];
        if (!(cbLoad instanceof VarInsnNode) || cbLoad.getOpcode() != Opcodes.ALOAD) fail("ChemicalLogicChannelSettings missing cbLoad");
        VarInsnNode cv = (VarInsnNode) cbLoad;
        // Reuse the existing IF_ACMPNE target label (L262: goto loop) so zero extra FrameNode is emitted!
        LabelNode skip = null;
        for (AbstractInsnNode p = thisLoad.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IF_ACMPNE) { skip = jj.label; break; }
        }
        if (skip == null) fail("ChemicalLogicChannelSettings missing skip label");
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, cv.var));
        g.add(new JumpInsnNode(Opcodes.IFNULL, skip));
        mn.instructions.insertBefore(thisLoad, g);
        return emitVerified(cn);
    }

    // 15. PacketAllReceiversReady.<init>: assign this.destinationList = List.copyOf(destinationList)
    static byte[] patchPacketAllReceiversReady(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "<init>", "(Ljava/util/List;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("copyOf")) return null;
        }
        if (checkOnly) return new byte[0];
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Record", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "destinationList", "Ljava/util/List;"));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return emitVerified(cn);
    }

    // 16. EnvironmentalControllerTileEntity: wrap new HashSet<>(data.players()) in addPlayer/delPlayer + null-check environmentModules in deactivate
    static byte[] patchEnvironmentalController(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        int fixed = 0;
        for (String mname : new String[]{"addPlayer", "delPlayer"}) {
            MethodNode mn = findMethod(cn, mname, null);
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.desc.equals("java/util/HashSet")) { already = true; break; }
            }
            if (already) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("players")) {
                    fixed++;
                    if (!checkOnly) {
                        // Replace `data.players()` with `new HashSet<>(data.players())`
                        AbstractInsnNode dataLoad = prevReal(mi);
                        mn.instructions.insertBefore(dataLoad, new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
                        mn.instructions.insertBefore(dataLoad, new InsnNode(Opcodes.DUP));
                        mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(Ljava/util/Collection;)V", false));
                    }
                    break;
                }
            }
        }
        // Null-check this.environmentModules in deactivate()
        MethodNode mDeact = findMethod(cn, "deactivate", null);
        boolean deactGuarded = false;
        for (AbstractInsnNode n = mDeact.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("environmentModules")) {
                AbstractInsnNode nxt = nextReal(fi);
                if (nxt instanceof JumpInsnNode j && (j.getOpcode() == Opcodes.IFNULL || j.getOpcode() == Opcodes.IFNONNULL)) { deactGuarded = true; break; }
            }
        }
        if (!deactGuarded) {
            fixed++;
            if (!checkOnly) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "environmentModules", "Ljava/util/List;"));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(ok);
                g.add(fNew(new Object[]{cn.name}, new Object[]{}));
                mDeact.instructions.insert(g);
            }
        }
        if (fixed == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    // 17. MatterReceiverTileEntity.loadAdditional: only set cachedPos if tag.contains("cachedX")
    static byte[] patchMatterReceiver(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "loadAdditional", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("contains")) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof LdcInsnNode l && "cachedX".equals(l.cst)) return null;
            }
        }
        if (checkOnly) return new byte[0];
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "cachedX".equals(l.cst)) {
                // Walk back to `aload 0; new BlockPos`
                AbstractInsnNode newPos = prevReal(prevReal(l));
                while (newPos != null && newPos.getOpcode() != Opcodes.NEW) newPos = prevReal(newPos);
                AbstractInsnNode aload0 = prevReal(newPos);
                AbstractInsnNode tagLoad = prevReal(l);
                if (!(tagLoad instanceof VarInsnNode)) fail("MatterReceiver missing tagVar");
                VarInsnNode tv = (VarInsnNode) tagLoad;
                AbstractInsnNode putCached = null;
                for (AbstractInsnNode k = l.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("cachedPos")) { putCached = fi; break; }
                }
                if (putCached == null) fail("MatterReceiver missing PUTFIELD cachedPos");
                Object[] locals = computeLocalsAt(cn.name, mn, aload0);
                LabelNode lSetNull = new LabelNode(), lDone = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, tv.var));
                g.add(new LdcInsnNode("cachedX"));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "contains", "(Ljava/lang/String;)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, lSetNull));
                mn.instructions.insertBefore(aload0, g);
                InsnList tail = new InsnList();
                tail.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                tail.add(lSetNull);
                tail.add(fNew(locals, new Object[]{}));
                tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
                tail.add(new InsnNode(Opcodes.ACONST_NULL));
                tail.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cachedPos", "Lnet/minecraft/core/BlockPos;"));
                tail.add(lDone);
                tail.add(fNew(locals, new Object[]{}));
                mn.instructions.insert(putCached, tail);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 18. GuiDialingDevice.changeFavorite: receivers.add(idx, dest) -> receivers.set(idx, dest)
    static byte[] patchGuiDialingDevice(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "changeFavorite", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("add") && mi.desc.equals("(ILjava/lang/Object;)V")) {
                if (checkOnly) return new byte[0];
                mi.name = "set";
                mi.desc = "(ILjava/lang/Object;)Ljava/lang/Object;";
                mn.instructions.insert(mi, new InsnNode(Opcodes.POP));
                return emitVerified(cn);
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("set")) return null;
        }
        return null;
    }

    // 19. MatterTransmitterBlock.getDialInfoClient: boxed Integer == -> Objects.equals
    static byte[] patchMatterTransmitterBlock(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "getDialInfoClient", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("equals")) return null;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPNE) {
                if (checkOnly) return new byte[0];
                mn.instructions.insertBefore(j, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                j.setOpcode(Opcodes.IFEQ);
                return emitVerified(cn);
            }
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) {
                if (checkOnly) return new byte[0];
                mn.instructions.insertBefore(j, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                j.setOpcode(Opcodes.IFNE);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 20. PacketGetScreenData: null-check world before hasChunkAt
    static byte[] patchPacketGetScreenData(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("hasChunkAt")) {
                // Sequence: aload_3; aload_0; getfield pos; invokevirtual GlobalPos.pos(); invokevirtual Level.hasChunkAt
                AbstractInsnNode aloadLvl = prevReal(prevReal(prevReal(prevReal(mi))));
                if (prevReal(aloadLvl) instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFNULL) return null;
                if (checkOnly) return new byte[0];
                JumpInsnNode ifeq = (JumpInsnNode) nextReal(mi);
                if (!(aloadLvl instanceof VarInsnNode) || aloadLvl.getOpcode() != Opcodes.ALOAD) fail("PacketGetScreenData missing lvl");
                VarInsnNode lvar = (VarInsnNode) aloadLvl;
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, lvar.var));
                g.add(new JumpInsnNode(Opcodes.IFNULL, ifeq.label));
                mn.instructions.insertBefore(aloadLvl, g);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 21. PacketSetRedstone: null-check channel + Math.clamp(redstone, 0, 15)
    static byte[] patchPacketSetRedstone(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        boolean hasClamp = false, hasNull = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("clamp")) hasClamp = true;
            if (n instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFNONNULL) hasNull = true;
        }
        if (hasClamp && hasNull) return null;
        if (checkOnly) return new byte[0];
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setValue")) {
                AbstractInsnNode intVal = prevReal(mi);
                AbstractInsnNode getField = prevReal(intVal);
                AbstractInsnNode loadThis = prevReal(getField);
                AbstractInsnNode loadCh = prevReal(loadThis);
                Object[] locals = hasNull ? null : computeLocalsAt(cn.name, mn, loadCh);
                if (!hasClamp) {
                    InsnList cl = new InsnList();
                    cl.add(new InsnNode(Opcodes.I2L));
                    cl.add(new InsnNode(Opcodes.ICONST_0));
                    cl.add(new IntInsnNode(Opcodes.BIPUSH, 15));
                    cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
                    mn.instructions.insertBefore(mi, cl);
                }
                if (!hasNull) {
                    if (!(loadCh instanceof VarInsnNode) || loadCh.getOpcode() != Opcodes.ALOAD) fail("PacketSetRedstone missing loadCh");
                    VarInsnNode cv = (VarInsnNode) loadCh;
                    LabelNode ok = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, cv.var));
                    g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(ok);
                    g.add(fNew(locals, new Object[]{}));
                    mn.instructions.insertBefore(loadCh, g);
                }
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 22. SensorTileEntity.checkGrowthLevel(BlockPos): Math.max(1, maxAge) before IDIV
    static byte[] patchSensorTileEntity(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "checkGrowthLevel", "(Lnet/minecraft/core/BlockPos;)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IDIV) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("max")) return null;
                if (checkOnly) return new byte[0];
                InsnList mx = new InsnList();
                mx.add(new InsnNode(Opcodes.ICONST_1));
                mx.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                mn.instructions.insertBefore(n, mx);
                return emitVerified(cn);
            }
        }
        return null;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path dir = Path.of(args[1]);
        String[] targets = {
            "mcjty/lib/container/GenericContainer.class",
            "mcjty/lib/blocks/BaseBlock.class",
            "mcjty/lib/varia/TeleportationTools.class",
            "mcjty/lib/container/CraftingSlot.class",
            "mcjty/lib/varia/Tools.class",
            "mcjty/lib/varia/BlockPosTools.class",
            "mcjty/rftoolsbuilder/modules/builder/blocks/SupportBlock.class",
            "mcjty/rftoolsbuilder/modules/builder/blocks/BuilderTileEntity.class",
            "mcjty/rftoolsbuilder/modules/scanner/blocks/ComposerTileEntity.class",
            "mcjty/rftoolsbuilder/modules/scanner/blocks/ProjectorTileEntity.class",
            "mcjty/rftoolsbuilder/modules/scanner/blocks/ScannerTileEntity.class",
            "mcjty/xnet/modules/controller/blocks/TileEntityController.class",
            "mcjty/xnet/modules/cables/client/GenericCableBakedModel.class",
            "terrails/xnetgases/module/logic/ChemicalLogicChannelSettings.class",
            "mcjty/rftoolsutility/modules/teleporter/network/PacketAllReceiversReady.class",
            "mcjty/rftoolsutility/modules/environmental/blocks/EnvironmentalControllerTileEntity.class",
            "mcjty/rftoolsutility/modules/teleporter/blocks/MatterReceiverTileEntity.class",
            "mcjty/rftoolsutility/modules/teleporter/client/GuiDialingDevice.class",
            "mcjty/rftoolsutility/modules/teleporter/blocks/MatterTransmitterBlock.class",
            "mcjty/rftoolsutility/modules/screen/network/PacketGetScreenData.class",
            "mcjty/rftoolsutility/modules/logic/network/PacketSetRedstone.class",
            "mcjty/rftoolsutility/modules/logic/blocks/SensorTileEntity.class",
        };
        int pending = 0, patched = 0;
        for (String t : targets) {
            Path p = dir.resolve(t.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out = switch (t) {
                case "mcjty/lib/container/GenericContainer.class" -> patchGenericContainer(in, checkOnly);
                case "mcjty/lib/blocks/BaseBlock.class" -> patchBaseBlock(in, checkOnly);
                case "mcjty/lib/varia/TeleportationTools.class" -> patchTeleportationTools(in, checkOnly);
                case "mcjty/lib/container/CraftingSlot.class" -> patchCraftingSlot(in, checkOnly);
                case "mcjty/lib/varia/Tools.class" -> patchTools(in, checkOnly);
                case "mcjty/lib/varia/BlockPosTools.class" -> patchBlockPosTools(in, checkOnly);
                case "mcjty/rftoolsbuilder/modules/builder/blocks/SupportBlock.class" -> patchSupportBlock(in, checkOnly);
                case "mcjty/rftoolsbuilder/modules/builder/blocks/BuilderTileEntity.class" -> patchBuilderTileEntity(in, checkOnly);
                case "mcjty/rftoolsbuilder/modules/scanner/blocks/ComposerTileEntity.class",
                     "mcjty/rftoolsbuilder/modules/scanner/blocks/ProjectorTileEntity.class",
                     "mcjty/rftoolsbuilder/modules/scanner/blocks/ScannerTileEntity.class" -> patchScannerDropDupe(in, checkOnly);
                case "mcjty/xnet/modules/controller/blocks/TileEntityController.class" -> patchTileEntityController(in, checkOnly);
                case "mcjty/xnet/modules/cables/client/GenericCableBakedModel.class" -> patchGenericCableBakedModel(in, checkOnly);
                case "terrails/xnetgases/module/logic/ChemicalLogicChannelSettings.class" -> patchChemicalLogicChannelSettings(in, checkOnly);
                case "mcjty/rftoolsutility/modules/teleporter/network/PacketAllReceiversReady.class" -> patchPacketAllReceiversReady(in, checkOnly);
                case "mcjty/rftoolsutility/modules/environmental/blocks/EnvironmentalControllerTileEntity.class" -> patchEnvironmentalController(in, checkOnly);
                case "mcjty/rftoolsutility/modules/teleporter/blocks/MatterReceiverTileEntity.class" -> patchMatterReceiver(in, checkOnly);
                case "mcjty/rftoolsutility/modules/teleporter/client/GuiDialingDevice.class" -> patchGuiDialingDevice(in, checkOnly);
                case "mcjty/rftoolsutility/modules/teleporter/blocks/MatterTransmitterBlock.class" -> patchMatterTransmitterBlock(in, checkOnly);
                case "mcjty/rftoolsutility/modules/screen/network/PacketGetScreenData.class" -> patchPacketGetScreenData(in, checkOnly);
                case "mcjty/rftoolsutility/modules/logic/network/PacketSetRedstone.class" -> patchPacketSetRedstone(in, checkOnly);
                case "mcjty/rftoolsutility/modules/logic/blocks/SensorTileEntity.class" -> patchSensorTileEntity(in, checkOnly);
                default -> null;
            };
            if (checkOnly) {
                if (out != null) { System.out.println("PENDING: " + t); pending++; }
            } else if (out != null) {
                Files.write(dir.resolve(t.replace('/', '_') + ".out"), out);
                System.out.println("PATCHED: " + t);
                patched++;
            }
        }
        if (checkOnly) {
            System.out.println("CHECK pending=" + pending + "/" + targets.length);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLY patched=" + patched + "/" + targets.length);
    }
}
"""


def _compile_helper(tmp: Path) -> str:
    asm_jars = find_asm_jars()
    sep = ";" if sys.platform == "win32" else ":"
    cp = sep.join(str(p) for p in asm_jars)
    src = tmp / "PatchMcJtyV25.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "--release", "25", "-cp", cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{tmp}{sep}{cp}"


def _run_on_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in TARGET_CLASSES if t not in names]
        if missing:
            print(f"NOT_TARGET: missing {missing[0]}", file=sys.stderr)
            return 2
        with tempfile.TemporaryDirectory(prefix="mcjty_v25_") as td:
            tmp = Path(td)
            cp = _compile_helper(tmp)
            work = tmp / "classes"
            work.mkdir()
            for t in TARGET_CLASSES:
                (work / t.replace("/", "_")).write_bytes(zf.read(t))
            java = find_java_tool("java")
            mode = "--check" if check_only else "--apply"
            proc = subprocess.run([java, "-cp", cp, "PatchMcJtyV25", mode, str(work)], capture_output=True, text=True)
            sys.stdout.write(proc.stdout)
            if proc.stderr:
                sys.stderr.write(proc.stderr)
            if check_only:
                return proc.returncode
            if proc.returncode != 0:
                return proc.returncode
            for t in TARGET_CLASSES:
                out_p = work / (t.replace("/", "_") + ".out")
                if out_p.is_file():
                    replacements[t] = out_p.read_bytes()
    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="mcjty_v25_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = _run_on_jar(a, False)
        if rc1 != 0:
            print(f"SELF_TEST FAIL apply A rc={rc1}", file=sys.stderr)
            return 1
        sha_a1 = sha256_file(a)
        rc_chk = _run_on_jar(a, True)
        if rc_chk != 0:
            print(f"SELF_TEST FAIL check A rc={rc_chk}", file=sys.stderr)
            return 1
        rc2 = _run_on_jar(a, False)
        sha_a2 = sha256_file(a)
        idem = (rc2 == 0 and sha_a1 == sha_a2)
        rc3 = _run_on_jar(b, False)
        sha_b = sha256_file(b)
        det = (rc3 == 0 and sha_a1 == sha_b)
        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
        neg = (_run_on_jar(neg_jar, True) == 2)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha_a1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return _self_test(args.jar)
    return _run_on_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
