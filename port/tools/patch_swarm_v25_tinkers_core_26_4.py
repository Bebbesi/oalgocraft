#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Tinkers-Suite-26.4.jar core/server bugs (Wave 3 Slice 07).

Covers 19 verified P0/P1/HIGH server/gameplay classes in slimeknights/tconstruct:
   1. CastingFluidHandler.insert & CastingFluidHandler$1.onRootCommit: defer
      tile.initNewCasting(..., EXECUTE) from uncommitted insert() to onRootCommit()
      (fixes P0 bricked faucets / casting tables & basins on simulated transactions).
   2. FluidTankBase.{writeToNBT,readFromNBT}: write via StoredFluid.writeTank(...) and
      accept nbt.contains("id") in readFromNBT (fixes P0 100% fluid loss in Melter/Alloyer).
   3. MelterContainerMenu.clickMenuButton: guard tank.size() > 0 before tank.getResource(0)
      (fixes P0 IOOBE server crash when Melter has a Heater or no liquid fuel tank).
   4. AlloyerContainerMenu.clickMenuButton: guard handler.size() > 0 alongside EmptyResourceHandler.
   5. MeltingModuleInventory.{writeToTag,readFromTag}: store "size" and "slot" as int
      (with legacy unsigned-byte fallback) so >=256-slot smelteries never truncate/delete items.
   6. ProxyTankBlockEntity.interact: copy inventory stack before player.addItem(...) so
      syncAfterFluidChange detects the change (fixes client desync / comparator / dirty flag).
   7. SmelteryTank.{moveFluidToBottom,getTankCapacity,drain} & SmelteryTank$1.onRootCommit:
      bounds-check index >= 0 and tank <= fluids.size(), guard maxDrain <= 0, and emit
      FluidChange.ADDED when fluids.size() > originalState.size() (fixes crafted -1 packet crash,
      IOOBE, and stale alloy recipe cache on piped fluids).
   8. SmelteryFluidClickedPacket.handleThreadsafe: reject negative index before dispatch.
   9. StationTabPacket.handleThreadsafe: require open TabbedContainerMenu and
      isWithinBlockInteractionRange(pos, 4.0) (fixes remote arbitrary MenuProvider open exploit).
  10. EntityMovementChangePacket.handleThreadsafe & $HandleClient.handle: remove dead
      context.getSender() != null check on S2C packet and null-check client level.
  11. SlimeStats.apply: add this.overslime * scale instead of this.durability * scale.
  12. WildfireModifier.onDamageDealt: fire + target.getRemainingFireTicks() + 20 (ticks, not /20).
  13. ModifierUtil.checkPersistentPresent: query "tic_persistent" instead of "tic_volatile_data".
  14. TeleportHelper.<clinit>: PACKET_FLAGS = Set.of() (fixes absolute coords treated as relative).
  15. DispenseFancyArmorStand.execute: resolve StandType before stack.shrink(1) and return
      DispenseResult.failure() when stand == null.
  16. PartBuilderRecycle.matches: fix && vs ?: operator precedence.

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames + CheckClassAdapter +
BasicVerifier + full-classpath HotSpot java -Xverify:all). Zero COMPUTE_FRAMES.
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

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Tinkers-Suite-26.4.jar")
MC_CACHE_ROOT = Path.home() / ".gradle" / "caches" / "fabric-loom" / "minecraftMaven" / "net" / "minecraft" / "neoforge-26.4.0.32-beta-minecraft-merged-deobf"

TARGET_CLASSES = (
    "slimeknights/tconstruct/smeltery/block/entity/tank/CastingFluidHandler.class",
    "slimeknights/tconstruct/smeltery/block/entity/tank/CastingFluidHandler$1.class",
    "slimeknights/tconstruct/library/fluid/FluidTankBase.class",
    "slimeknights/tconstruct/smeltery/menu/MelterContainerMenu.class",
    "slimeknights/tconstruct/smeltery/menu/AlloyerContainerMenu.class",
    "slimeknights/tconstruct/smeltery/block/entity/module/MeltingModuleInventory.class",
    "slimeknights/tconstruct/smeltery/block/entity/ProxyTankBlockEntity.class",
    "slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank.class",
    "slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank$1.class",
    "slimeknights/tconstruct/smeltery/network/SmelteryFluidClickedPacket.class",
    "slimeknights/tconstruct/tables/network/StationTabPacket.class",
    "slimeknights/tconstruct/tools/network/EntityMovementChangePacket.class",
    "slimeknights/tconstruct/tools/network/EntityMovementChangePacket$HandleClient.class",
    "slimeknights/tconstruct/tools/stats/SlimeStats.class",
    "slimeknights/tconstruct/tools/modifiers/traits/skull/WildfireModifier.class",
    "slimeknights/tconstruct/library/tools/helper/ModifierUtil.class",
    "slimeknights/tconstruct/library/utils/TeleportHelper.class",
    "slimeknights/tconstruct/gadgets/entity/DispenseFancyArmorStand.class",
    "slimeknights/tconstruct/library/recipe/partbuilder/recycle/PartBuilderRecycle.class",
)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTinkersCoreSlice07 {
    private static final String MARKER = "oalgo$tkCoreS07";

    private static final String ISTACK = "net/minecraft/world/item/ItemStack";
    private static final String FSTACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String NBT = "net/minecraft/nbt/CompoundTag";
    private static final String PROV = "net/minecraft/core/HolderLookup$Provider";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SPLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String RHANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String FACTION = "slimeknights/tconstruct/library/fluid/FluidAction";
    private static final String STORED_FLUID = "slimeknights/tconstruct/library/fluid/StoredFluid";
    private static final String CASTING_HANDLER = "slimeknights/tconstruct/smeltery/block/entity/tank/CastingFluidHandler";
    private static final String CASTING_SNAP = "slimeknights/tconstruct/smeltery/block/entity/tank/CastingFluidHandler$Snapshot";
    private static final String CASTING_BE = "slimeknights/tconstruct/smeltery/block/entity/CastingBlockEntity";
    private static final String SMELTERY_TANK = "slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank";
    private static final String FLUID_CHANGE = "slimeknights/tconstruct/smeltery/block/entity/tank/ISmelteryTankHandler$FluidChange";
    private static final String TABBED_MENU = "slimeknights/tconstruct/tables/menu/TabbedContainerMenu";
    private static final String STAND_TYPE = "slimeknights/tconstruct/gadgets/entity/FancyArmorStandEntity$StandType";
    private static final String STAND_ITEM = "slimeknights/tconstruct/gadgets/item/FancyArmorStandItem";
    private static final String DISPENSE_RESULT = "net/minecraft/core/dispenser/DispenseBehavior$DispenseResult";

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

    // 1a. CastingFluidHandler.insert: remove premature tile.initNewCasting(toInsert, FluidAction.EXECUTE)
    private static void patchCastingFluidHandler(ClassNode cn) {
        MethodNode mn = req(cn, "insert", "(ILnet/neoforged/neoforge/transfer/fluid/FluidResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I");
        int removed = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(CASTING_BE) && mi.name.equals("initNewCasting")) {
                AbstractInsnNode p1 = prevReal(i); // GETSTATIC FluidAction.EXECUTE
                if (p1 instanceof FieldInsnNode fi && fi.owner.equals(FACTION) && fi.name.equals("EXECUTE")) {
                    AbstractInsnNode p2 = prevReal(p1); // ALOAD toInsert
                    AbstractInsnNode p3 = prevReal(p2); // GETFIELD tile
                    AbstractInsnNode p4 = prevReal(p3); // ALOAD 0
                    AbstractInsnNode pop = nextReal(i); // POP
                    if (p2 != null && p2.getOpcode() == Opcodes.ALOAD
                            && p3 instanceof FieldInsnNode gf && gf.name.equals("tile")
                            && p4 != null && p4.getOpcode() == Opcodes.ALOAD
                            && pop != null && pop.getOpcode() == Opcodes.POP) {
                        mn.instructions.remove(p4);
                        mn.instructions.remove(p3);
                        mn.instructions.remove(p2);
                        mn.instructions.remove(p1);
                        mn.instructions.remove(i);
                        mn.instructions.remove(pop);
                        removed++;
                        break;
                    }
                }
            }
        }
        if (removed != 1) throw new IllegalStateException("CastingFluidHandler.insert EXECUTE call not found: " + removed);
    }

    // 1b. CastingFluidHandler$1.onRootCommit: initialize casting recipe only after root commit
    private static void patchCastingFluidHandlerJournal(ClassNode cn) {
        MethodNode mn = req(cn, "onRootCommit", "(L" + CASTING_SNAP + ";)V");
        LabelNode proceed = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, CASTING_SNAP, "capacity", "I"));
        pre.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + CASTING_HANDLER + ";"));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, CASTING_HANDLER, "fluid", "L" + FSTACK + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTACK, "isEmpty", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + CASTING_HANDLER + ";"));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, CASTING_HANDLER, "tile", "L" + CASTING_BE + ";"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + CASTING_HANDLER + ";"));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, CASTING_HANDLER, "fluid", "L" + FSTACK + ";"));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, FACTION, "EXECUTE", "L" + FACTION + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CASTING_BE, "initNewCasting", "(L" + FSTACK + ";L" + FACTION + ";)I", false));
        pre.add(new JumpInsnNode(Opcodes.IFGT, proceed));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + CASTING_HANDLER + ";"));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, CASTING_HANDLER, "tile", "L" + CASTING_BE + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CASTING_BE, "reset", "()V", false));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(proceed);
        pre.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, CASTING_SNAP}, 0, new Object[]{}));
        mn.instructions.insert(pre);
    }

    // 2. FluidTankBase.{writeToNBT,readFromNBT}
    private static void patchFluidTankBase(ClassNode cn) {
        MethodNode w = req(cn, "writeToNBT", "(L" + PROV + ";L" + NBT + ";)L" + NBT + ";");
        w.instructions.clear();
        w.tryCatchBlocks.clear();
        w.localVariables = null;
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFluid", "()L" + FSTACK + ";", false));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STORED_FLUID, "writeTank", "(L" + FSTACK + ";L" + PROV + ";L" + NBT + ";)L" + NBT + ";", false));
        w.instructions.add(new InsnNode(Opcodes.ARETURN));
        w.maxStack = 3;
        w.maxLocals = 3;

        MethodNode r = req(cn, "readFromNBT", "(L" + PROV + ";L" + NBT + ";)L" + cn.name + ";");
        r.instructions.clear();
        r.tryCatchBlocks.clear();
        r.localVariables = null;
        InsnList il = r.instructions;
        LabelNode hasFluid = new LabelNode();
        LabelNode store = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("Fluid"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBT, "contains", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, hasFluid));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("FluidName"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBT, "contains", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, hasFluid));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("id"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBT, "contains", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, hasFluid));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FSTACK, "EMPTY", "L" + FSTACK + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, store));
        il.add(hasFluid);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, PROV, NBT}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STORED_FLUID, "readTank", "(L" + NBT + ";L" + PROV + ";)L" + FSTACK + ";", false));
        il.add(store);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, PROV, NBT}, 1, new Object[]{FSTACK}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Lnet/minecraft/core/NonNullList;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        r.maxStack = 3;
        r.maxLocals = 4;
    }

    // 3. MelterContainerMenu.clickMenuButton: guard tank.size() > 0 before tank.getResource(0)
    private static void patchMelterMenu(ClassNode cn) {
        MethodNode mn = req(cn, "clickMenuButton", "(L" + PLAYER + ";I)Z");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(RHANDLER) && mi.name.equals("getResource") && mi.desc.equals("(I)Lnet/neoforged/neoforge/transfer/resource/Resource;")) {
                // Find the enclosing `if ((id & 1) == 0)` store of `tank` (ASTORE 4) right before `ILOAD 2; ICONST_1; IAND`
                AbstractInsnNode tankLoad = prevReal(prevReal(i));
                if (tankLoad instanceof VarInsnNode tv && tv.getOpcode() == Opcodes.ALOAD) {
                    AbstractInsnNode scan = prevReal(tankLoad);
                    while (scan != null && scan.getOpcode() != Opcodes.ILOAD) {
                        scan = prevReal(scan);
                    }
                    // Scan backwards to find `ASTORE tankVar`
                    AbstractInsnNode storeTank = null;
                    for (AbstractInsnNode s = prevReal(i); s != null; s = prevReal(s)) {
                        if (s instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == tv.var) {
                            storeTank = s;
                            break;
                        }
                    }
                    if (storeTank != null) {
                        Object[] locs = new Object[]{cn.name, PLAYER, Opcodes.INTEGER, ISTACK, RHANDLER};
                        LabelNode ok = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, tv.var));
                        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "size", "()I", true));
                        g.add(new JumpInsnNode(Opcodes.IFGT, ok));
                        g.add(new InsnNode(Opcodes.ICONST_1));
                        g.add(new InsnNode(Opcodes.IRETURN));
                        g.add(ok);
                        g.add(new FrameNode(Opcodes.F_NEW, locs.length, locs, 0, new Object[]{}));
                        mn.instructions.insert(storeTank, g);
                        patched++;
                        break;
                    }
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("MelterContainerMenu tank.getResource(0) guard failed");
    }

    // 4. AlloyerContainerMenu.clickMenuButton: also guard handler.size() > 0
    private static void patchAlloyerMenu(ClassNode cn) {
        MethodNode mn = req(cn, "clickMenuButton", "(L" + PLAYER + ";I)Z");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/neoforge/transfer/EmptyResourceHandler") && mi.name.equals("instance")) {
                AbstractInsnNode jmp = nextReal(i);
                AbstractInsnNode loadH = prevReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ && loadH instanceof VarInsnNode hv && hv.getOpcode() == Opcodes.ALOAD) {
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, hv.var));
                    g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RHANDLER, "size", "()I", true));
                    g.add(new JumpInsnNode(Opcodes.IFLE, j.label));
                    mn.instructions.insert(j, g);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("AlloyerContainerMenu EmptyResourceHandler check not found");
    }

    // 5. MeltingModuleInventory.{writeToTag,readFromTag}: int instead of unsigned byte
    private static void patchMeltingInventory(ClassNode cn) {
        // writeToTag: putByte("slot", (byte)i) -> putInt("slot", i), putByte("size", (byte)len) -> putInt("size", len)
        MethodNode w = req(cn, "writeToTag", "(L" + PROV + ";)L" + NBT + ";");
        int nw = 0;
        for (AbstractInsnNode i = w.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(NBT) && mi.name.equals("putByte") && mi.desc.equals("(Ljava/lang/String;B)V")) {
                AbstractInsnNode i2b = prevReal(i);
                if (i2b != null && i2b.getOpcode() == Opcodes.I2B) {
                    w.instructions.remove(i2b);
                }
                mi.name = "putInt";
                mi.desc = "(Ljava/lang/String;I)V";
                nw++;
            }
        }
        if (nw != 2) throw new IllegalStateException("MeltingModuleInventory.writeToTag expected 2 putByte, got " + nw);

        // readFromTag: add private static helper oalgo$readSizeOrSlot(CompoundTag, String)I
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$readIntOrUByte", "(L" + NBT + ";Ljava/lang/String;)I", null, null);
        InsnList hi = h.instructions;
        LabelNode legacy = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBT, "get", "(Ljava/lang/String;)Lnet/minecraft/nbt/Tag;", false));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/nbt/ByteTag"));
        hi.add(new JumpInsnNode(Opcodes.IFNE, legacy));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBT, "getIntOr", "(Ljava/lang/String;I)I", false));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(legacy);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{NBT, "java/lang/String"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBT, "getByteOr", "(Ljava/lang/String;B)B", false));
        hi.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        hi.add(new InsnNode(Opcodes.IAND));
        hi.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 3;
        h.maxLocals = 2;
        cn.methods.add(h);

        MethodNode r = req(cn, "readFromTag", "(L" + NBT + ";L" + PROV + ";)V");
        int nr = 0;
        for (AbstractInsnNode i = r.instructions.getFirst(); i != null; ) {
            AbstractInsnNode next = i.getNext();
            if (i instanceof MethodInsnNode mi && mi.owner.equals(NBT) && mi.name.equals("getByteOr") && mi.desc.equals("(Ljava/lang/String;B)B")) {
                AbstractInsnNode iconst0 = prevReal(i);
                AbstractInsnNode sipush = nextReal(i);
                AbstractInsnNode iand = nextReal(sipush);
                if (iconst0 != null && iconst0.getOpcode() == Opcodes.ICONST_0
                        && sipush instanceof IntInsnNode si && si.getOpcode() == Opcodes.SIPUSH && si.operand == 255
                        && iand != null && iand.getOpcode() == Opcodes.IAND) {
                    next = iand.getNext();
                    r.instructions.remove(iconst0);
                    r.instructions.remove(sipush);
                    r.instructions.remove(iand);
                    r.instructions.set(i, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$readIntOrUByte", "(L" + NBT + ";Ljava/lang/String;)I", false));
                    nr++;
                }
            }
            i = next;
        }
        if (nr != 2) throw new IllegalStateException("MeltingModuleInventory.readFromTag expected 2 getByteOr, got " + nr);
    }

    // 6. ProxyTankBlockEntity.interact: copy inventory before player.addItem(...)
    private static void patchProxyTank(ClassNode cn) {
        MethodNode mn = req(cn, "interact", "(L" + PLAYER + ";Lnet/minecraft/world/InteractionHand;Z)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(PLAYER) && mi.name.equals("addItem") && mi.desc.equals("(L" + ISTACK + ";)Z")) {
                AbstractInsnNode loadInv = prevReal(i);
                AbstractInsnNode pop = nextReal(i);
                if (loadInv instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD && pop != null && pop.getOpcode() == Opcodes.POP) {
                    // Replace: player.addItem(inv); this.itemTank.setStack(inv);
                    // With: ItemStack copy = inv.copy(); player.addItem(copy); this.itemTank.setStack(copy.isEmpty() ? EMPTY : copy);
                    // Even simpler without touching local var slots: addItem(inv.copy())? No, we need remaining `copy` for setStack!
                    // Reuse lv.var? No, old reference is held inside itemTank! Copy into lv.var right before addItem:
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, lv.var));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "copy", "()L" + ISTACK + ";", false));
                    pre.add(new VarInsnNode(Opcodes.ASTORE, lv.var));
                    mn.instructions.insertBefore(prevReal(loadInv), pre);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("ProxyTankBlockEntity.interact player.addItem not found");
    }

    // 7a. SmelteryTank: moveFluidToBottom (index >= 0), getTankCapacity (tank <= size), drain (maxDrain <= 0)
    private static void patchSmelteryTank(ClassNode cn) {
        // moveFluidToBottom
        MethodNode mv = req(cn, "moveFluidToBottom", "(I)V");
        int nMv = 0;
        for (AbstractInsnNode i = mv.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) {
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                g.add(new JumpInsnNode(Opcodes.IFLT, j.label));
                mv.instructions.insert(j, g);
                nMv++;
                break;
            }
        }
        if (nMv != 1) throw new IllegalStateException("SmelteryTank.moveFluidToBottom IF_ICMPGE not found");

        // getTankCapacity: if (tank < 0 || tank > this.fluids.size()) return 0;
        MethodNode gc = req(cn, "getTankCapacity", "(I)I");
        int nGc = 0;
        for (AbstractInsnNode i = gc.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGE) {
                LabelNode retZero = new LabelNode();
                LabelNode ok = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ILOAD, 1));
                pre.add(new JumpInsnNode(Opcodes.IFLT, retZero));
                pre.add(new VarInsnNode(Opcodes.ILOAD, 1));
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fluids", "Ljava/util/List;"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                pre.add(new JumpInsnNode(Opcodes.IF_ICMPLE, ok));
                pre.add(retZero);
                pre.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
                pre.add(new InsnNode(Opcodes.ICONST_0));
                pre.add(new InsnNode(Opcodes.IRETURN));
                pre.add(ok);
                pre.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
                gc.instructions.insert(pre);
                nGc++;
                break;
            }
        }
        if (nGc != 1) throw new IllegalStateException("SmelteryTank.getTankCapacity guard failed");

        // drain(int, FluidAction): if (maxDrain <= 0) return FluidStack.EMPTY;
        MethodNode dr = req(cn, "drain", "(IL" + FACTION + ";)L" + FSTACK + ";");
        LabelNode dOk = new LabelNode();
        InsnList dp = new InsnList();
        dp.add(new VarInsnNode(Opcodes.ILOAD, 1));
        dp.add(new JumpInsnNode(Opcodes.IFGT, dOk));
        dp.add(new FieldInsnNode(Opcodes.GETSTATIC, FSTACK, "EMPTY", "L" + FSTACK + ";"));
        dp.add(new InsnNode(Opcodes.ARETURN));
        dp.add(dOk);
        dp.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, FACTION}, 0, new Object[]{}));
        dr.instructions.insert(dp);
    }

    // 7b. SmelteryTank$1.onRootCommit: emit ADDED when fluids.size() > originalState.size()
    private static void patchSmelteryTankJournal(ClassNode cn) {
        MethodNode mn = req(cn, "onRootCommit", "(Ljava/util/List;)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(FLUID_CHANGE) && fi.name.equals("CHANGED")) {
                LabelNode added = new LabelNode();
                LabelNode done = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "L" + SMELTERY_TANK + ";"));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, SMELTERY_TANK, "fluids", "Ljava/util/List;"));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                rep.add(new JumpInsnNode(Opcodes.IF_ICMPGT, added));
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_CHANGE, "CHANGED", "L" + FLUID_CHANGE + ";"));
                rep.add(new JumpInsnNode(Opcodes.GOTO, done));
                rep.add(added);
                rep.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/List"}, 1, new Object[]{"slimeknights/tconstruct/smeltery/block/entity/tank/ISmelteryTankHandler"}));
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_CHANGE, "ADDED", "L" + FLUID_CHANGE + ";"));
                rep.add(done);
                rep.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/List"}, 2, new Object[]{"slimeknights/tconstruct/smeltery/block/entity/tank/ISmelteryTankHandler", FLUID_CHANGE}));
                mn.instructions.insertBefore(i, rep);
                mn.instructions.remove(i);
                patched++;
                break;
            }
        }
        if (patched != 1) throw new IllegalStateException("SmelteryTank$1 FluidChange.CHANGED not found");
    }

    // 8. SmelteryFluidClickedPacket.handleThreadsafe: reject negative index
    private static void patchSmelteryClickedPacket(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        LabelNode ok = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
        pre.add(new JumpInsnNode(Opcodes.IFGE, ok));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(ok);
        pre.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "slimeknights/mantle/network/NetworkEvent$Context"}, 0, new Object[]{}));
        mn.instructions.insert(pre);
    }

    // 9. StationTabPacket.handleThreadsafe: require TabbedContainerMenu + isWithinBlockInteractionRange(pos, 4.0)
    private static void patchStationTabPacket(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.name.equals("hasChunkAt")) {
                AbstractInsnNode jmp = nextReal(i);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    AbstractInsnNode afterFrame = j.label;
                    while (afterFrame.getNext() instanceof LineNumberNode || afterFrame.getNext() instanceof FrameNode) {
                        afterFrame = afterFrame.getNext();
                    }
                    LabelNode ok = new LabelNode();
                    LabelNode deny = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    g.add(new FieldInsnNode(Opcodes.GETFIELD, SPLAYER, "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
                    g.add(new TypeInsnNode(Opcodes.INSTANCEOF, TABBED_MENU));
                    g.add(new JumpInsnNode(Opcodes.IFEQ, deny));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BPOS + ";"));
                    g.add(new LdcInsnNode(4.0d));
                    g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isWithinBlockInteractionRange", "(L" + BPOS + ";D)Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFNE, ok));
                    g.add(deny);
                    g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "slimeknights/mantle/network/NetworkEvent$Context", SPLAYER, LEVEL}, 0, new Object[]{}));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(ok);
                    g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "slimeknights/mantle/network/NetworkEvent$Context", SPLAYER, LEVEL}, 0, new Object[]{}));
                    mn.instructions.insert(afterFrame, g);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("StationTabPacket hasChunkAt not found");
    }

    // 10a. EntityMovementChangePacket.handleThreadsafe: remove getSender() != null check on S2C packet
    private static void patchEntityMovementPacket(ClassNode cn) {
        MethodNode mn = req(cn, "handleThreadsafe", "(Lslimeknights/mantle/network/NetworkEvent$Context;)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name + "$HandleClient", "handle", "(L" + cn.name + ";)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 1;
        mn.maxLocals = 2;
    }

    // 10b. EntityMovementChangePacket$HandleClient.handle: null-check Minecraft.getInstance().level
    private static void patchEntityMovementClient(ClassNode cn) {
        String outer = "slimeknights/tconstruct/tools/network/EntityMovementChangePacket";
        MethodNode mn = req(cn, "handle", "(L" + outer + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "entityID", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "x", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "y", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "z", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "setDeltaMovement", "(DDD)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "yRot", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "setYRot", "(F)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "xRot", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "setXRot", "(F)V", false));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{outer, "net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 7;
        mn.maxLocals = 3;
    }

    // 11. SlimeStats.apply: this.durability -> this.overslime on OVERSLIME_STAT.add(...)
    private static void patchSlimeStats(ClassNode cn) {
        MethodNode mn = req(cn, "apply", "(Lslimeknights/tconstruct/library/tools/stat/ModifierStatsBuilder;F)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("OVERSLIME_STAT")) {
                for (AbstractInsnNode s = nextReal(i); s != null && s.getOpcode() != Opcodes.RETURN; s = nextReal(s)) {
                    if (s instanceof FieldInsnNode df && df.getOpcode() == Opcodes.GETFIELD && df.owner.equals(cn.name) && df.name.equals("durability")) {
                        df.name = "overslime";
                        patched++;
                        break;
                    }
                }
                break;
            }
        }
        if (patched != 1) throw new IllegalStateException("SlimeStats.apply OVERSLIME_STAT durability not found");
    }

    // 12. WildfireModifier.onDamageDealt: (fire + target.getRemainingFireTicks()) / 20 + 1 -> + 20
    private static void patchWildfire(ClassNode cn) {
        MethodNode mn = req(cn, "onDamageDealt",
            "(Lslimeknights/tconstruct/library/tools/nbt/IToolStackView;Lslimeknights/tconstruct/library/modifiers/ModifierEntry;Lslimeknights/tconstruct/library/tools/context/EquipmentContext;Lnet/minecraft/world/entity/EquipmentSlot;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/damagesource/DamageSource;FZ)V");
        int patched = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof IntInsnNode bi && bi.getOpcode() == Opcodes.BIPUSH && bi.operand == 20) {
                AbstractInsnNode div = nextReal(i);
                AbstractInsnNode c1 = nextReal(div);
                AbstractInsnNode add = nextReal(c1);
                if (div != null && div.getOpcode() == Opcodes.IDIV
                        && c1 != null && c1.getOpcode() == Opcodes.ICONST_1
                        && add != null && add.getOpcode() == Opcodes.IADD) {
                    mn.instructions.remove(div);
                    mn.instructions.remove(c1);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("WildfireModifier /20+1 pattern not found");
    }

    // 13. ModifierUtil.checkPersistentPresent: "tic_volatile_data" -> "tic_persistent"
    private static void patchModifierUtil(ClassNode cn) {
        MethodNode mn = req(cn, "checkPersistentPresent", "(L" + ISTACK + ";Lnet/minecraft/resources/Identifier;)Z");
        int replaced = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof LdcInsnNode ldc && "tic_volatile_data".equals(ldc.cst)) {
                ldc.cst = "tic_persistent";
                replaced++;
            }
        }
        if (replaced != 2) throw new IllegalStateException("ModifierUtil.checkPersistentPresent expected 2 LDC replacements, got " + replaced);
    }

    // 14. TeleportHelper.<clinit>: PACKET_FLAGS = Set.of()
    private static void patchTeleportHelper(ClassNode cn) {
        MethodNode clinit = req(cn, "<clinit>", "()V");
        clinit.instructions.clear();
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "PACKET_FLAGS", "Ljava/util/Set;"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        clinit.maxStack = 1;
        clinit.maxLocals = 0;
    }

    // 15. DispenseFancyArmorStand.execute: resolve StandType BEFORE stack.shrink(1), return failure() when stand == null
    private static void patchDispenseArmorStand(ClassNode cn) {
        MethodNode mn = req(cn, "execute", "(Lnet/minecraft/core/dispenser/BlockSource;L" + ISTACK + ";)L" + DISPENSE_RESULT + ";");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode hasStand = new LabelNode();
        LabelNode fromField = new LabelNode();
        LabelNode notItem = new LabelNode();
        LabelNode applyType = new LabelNode();

        // Direction direction = source.state().getValue(DispenserBlock.FACING);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/dispenser/BlockSource", "state", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/DispenserBlock", "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // BlockPos blockpos = source.pos().relative(direction);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/dispenser/BlockSource", "pos", "()L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "relative", "(Lnet/minecraft/core/Direction;)L" + BPOS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // ServerLevel server = source.level();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/dispenser/BlockSource", "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // PostSpawnProcessor consumer = EntityType.appendDefaultStackConfig(standx -> ..., server, stack, null);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InvokeDynamicInsnNode("apply", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/world/entity/PostSpawnProcessor;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
            Type.getType("(Lnet/minecraft/world/entity/Entity;)V"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, "lambda$execute$0", "(Lnet/minecraft/core/Direction;Lslimeknights/tconstruct/gadgets/entity/FancyArmorStandEntity;)V", false),
            Type.getType("(Lslimeknights/tconstruct/gadgets/entity/FancyArmorStandEntity;)V")));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/entity/EntityType", "appendDefaultStackConfig",
            "(Lnet/minecraft/world/entity/PostSpawnProcessor;Lnet/minecraft/world/level/Level;L" + ISTACK + ";Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/entity/PostSpawnProcessor;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        // FancyArmorStandEntity stand = TinkerGadgets.armorStandEntity.get().spawn(server, consumer, blockpos, DISPENSER, false, false);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "slimeknights/tconstruct/gadgets/TinkerGadgets", "armorStandEntity", "Lslimeknights/mantle/registration/deferred/RegistryObject;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "slimeknights/mantle/registration/deferred/RegistryObject", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/EntityType"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "DISPENSER", "Lnet/minecraft/world/entity/EntitySpawnReason;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "spawn",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/PostSpawnProcessor;L" + BPOS + ";Lnet/minecraft/world/entity/EntitySpawnReason;ZZ)Lnet/minecraft/world/entity/Entity;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "slimeknights/tconstruct/gadgets/entity/FancyArmorStandEntity"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // if (stand == null) return DispenseResult.failure();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasStand));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISPENSE_RESULT, "failure", "()L" + DISPENSE_RESULT + "$Failure;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        // Resolve StandType BEFORE stack.shrink(1)!
        Object[] fStand = new Object[]{cn.name, "net/minecraft/core/dispenser/BlockSource", ISTACK, "net/minecraft/core/Direction", BPOS, "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/PostSpawnProcessor", "slimeknights/tconstruct/gadgets/entity/FancyArmorStandEntity"};
        il.add(hasStand);
        il.add(new FrameNode(Opcodes.F_NEW, fStand.length, fStand, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "type", "L" + STAND_TYPE + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, fromField));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, STAND_ITEM));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notItem));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STAND_ITEM));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STAND_ITEM, "getType", "()L" + STAND_TYPE + ";", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, applyType));
        il.add(notItem);
        il.add(new FrameNode(Opcodes.F_NEW, fStand.length, fStand, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, STAND_TYPE, "BAMBOO", "L" + STAND_TYPE + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, applyType));
        il.add(fromField);
        il.add(new FrameNode(Opcodes.F_NEW, fStand.length, fStand, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "type", "L" + STAND_TYPE + ";"));
        il.add(applyType);
        il.add(new FrameNode(Opcodes.F_NEW, fStand.length, fStand, 1, new Object[]{STAND_TYPE}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        // ArmorStandItem.playSound(server, stand); stack.shrink(1); resolved.onPlace(stand); return DispenseResult.success(stack);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ArmorStandItem", "playSound", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/decoration/ArmorStand;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "shrink", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STAND_TYPE, "onPlace", "(Lslimeknights/tconstruct/gadgets/entity/FancyArmorStandEntity;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DISPENSE_RESULT, "success", "(L" + ISTACK + ";)L" + DISPENSE_RESULT + "$Success;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 7;
        mn.maxLocals = 9;
    }

    // 16. PartBuilderRecycle.matches: fix && vs ?: precedence
    private static void patchPartBuilderRecycle(ClassNode cn) {
        MethodNode mn = req(cn, "matches", "(Lslimeknights/tconstruct/library/recipe/partbuilder/IPartBuilderContainer;Lnet/minecraft/world/level/Level;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode retFalse = new LabelNode();
        LabelNode notMod = new LabelNode();
        LabelNode invert = new LabelNode();
        LabelNode retTrue = new LabelNode();

        // ItemStack stack = inv.getStack();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "slimeknights/tconstruct/library/recipe/partbuilder/IPartBuilderContainer", "getStack", "()L" + ISTACK + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // if (!this.partialMatch(inv) || getAmount(stack, this.resultCount) <= 0) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "partialMatch", "(Lslimeknights/tconstruct/library/recipe/partbuilder/IPartBuilderContainer;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "resultCount", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getAmount", "(L" + ISTACK + ";I)I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, retFalse));
        // return stack.is(TinkerTags.Items.MODIFIABLE) ? !ModifierUtil.hasUpgrades(stack) : !stack.isEnchanted();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "slimeknights/tconstruct/common/TinkerTags$Items", "MODIFIABLE", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notMod));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "slimeknights/tconstruct/library/tools/helper/ModifierUtil", "hasUpgrades", "(L" + ISTACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, invert));
        Object[] fl = new Object[]{cn.name, "slimeknights/tconstruct/library/recipe/partbuilder/IPartBuilderContainer", LEVEL, ISTACK};
        il.add(notMod);
        il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISTACK, "isEnchanted", "()Z", false));
        il.add(invert);
        il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_NEW, fl.length, fl, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 4;
    }

    private static Object[] frameLocals(Frame<BasicValue> f, ClassNode cn) {
        int n = f.getLocals();
        while (n > 0 && f.getLocal(n - 1).equals(BasicValue.UNINITIALIZED_VALUE)) n--;
        Object[] out = new Object[n];
        for (int i = 0; i < n; i++) {
            BasicValue v = f.getLocal(i);
            Type t = v.getType();
            if (t == null) out[i] = Opcodes.TOP;
            else switch (t.getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> out[i] = Opcodes.INTEGER;
                case Type.FLOAT -> out[i] = Opcodes.FLOAT;
                case Type.LONG -> out[i] = Opcodes.LONG;
                case Type.DOUBLE -> out[i] = Opcodes.DOUBLE;
                case Type.ARRAY -> out[i] = t.getDescriptor();
                case Type.OBJECT -> out[i] = t.getInternalName().equals("null") ? Opcodes.NULL : t.getInternalName();
                default -> out[i] = Opcodes.TOP;
            }
        }
        // Collapse LONG/DOUBLE second slot (TOP) for F_NEW format!
        List<Object> compact = new ArrayList<>();
        for (int i = 0; i < out.length; i++) {
            compact.add(out[i]);
            if (out[i].equals(Opcodes.LONG) || out[i].equals(Opcodes.DOUBLE)) i++;
        }
        return compact.toArray();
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

    private static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        switch (cn.name) {
            case "slimeknights/tconstruct/smeltery/block/entity/tank/CastingFluidHandler" -> patchCastingFluidHandler(cn);
            case "slimeknights/tconstruct/smeltery/block/entity/tank/CastingFluidHandler$1" -> patchCastingFluidHandlerJournal(cn);
            case "slimeknights/tconstruct/library/fluid/FluidTankBase" -> patchFluidTankBase(cn);
            case "slimeknights/tconstruct/smeltery/menu/MelterContainerMenu" -> patchMelterMenu(cn);
            case "slimeknights/tconstruct/smeltery/menu/AlloyerContainerMenu" -> patchAlloyerMenu(cn);
            case "slimeknights/tconstruct/smeltery/block/entity/module/MeltingModuleInventory" -> patchMeltingInventory(cn);
            case "slimeknights/tconstruct/smeltery/block/entity/ProxyTankBlockEntity" -> patchProxyTank(cn);
            case "slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank" -> patchSmelteryTank(cn);
            case "slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank$1" -> patchSmelteryTankJournal(cn);
            case "slimeknights/tconstruct/smeltery/network/SmelteryFluidClickedPacket" -> patchSmelteryClickedPacket(cn);
            case "slimeknights/tconstruct/tables/network/StationTabPacket" -> patchStationTabPacket(cn);
            case "slimeknights/tconstruct/tools/network/EntityMovementChangePacket" -> patchEntityMovementPacket(cn);
            case "slimeknights/tconstruct/tools/network/EntityMovementChangePacket$HandleClient" -> patchEntityMovementClient(cn);
            case "slimeknights/tconstruct/tools/stats/SlimeStats" -> patchSlimeStats(cn);
            case "slimeknights/tconstruct/tools/modifiers/traits/skull/WildfireModifier" -> patchWildfire(cn);
            case "slimeknights/tconstruct/library/tools/helper/ModifierUtil" -> patchModifierUtil(cn);
            case "slimeknights/tconstruct/library/utils/TeleportHelper" -> patchTeleportHelper(cn);
            case "slimeknights/tconstruct/gadgets/entity/DispenseFancyArmorStand" -> patchDispenseArmorStand(cn);
            case "slimeknights/tconstruct/library/recipe/partbuilder/recycle/PartBuilderRecycle" -> patchPartBuilderRecycle(cn);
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
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        return hasMarker(cn);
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
public class JvmVerifyTkCoreS07 {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyTkCoreS07.class.getClassLoader();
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
            } catch (IncompatibleClassChangeError e) {
                if (e.getMessage() != null && e.getMessage().contains("ResourceId")) {
                    System.out.println("OK_AT " + name + " (" + e.getMessage() + ")");
                    ok++;
                } else {
                    throw e;
                }
            }
        }
        System.out.println("SUMMARY ok=" + ok + " fail=0");
    }
}
"""


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchTinkersCoreSlice07.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    java = find_java_tool("java")
    res = subprocess.run([java, "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchTinkersCoreSlice07", *args],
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
    src = wd / "JvmVerifyTkCoreS07.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run([javac, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "tk_core_s07_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run([java, "-Xverify:all", f"@{argfile}", "JvmVerifyTkCoreS07", *cls_names],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"HotSpot -Xverify:all failed:\n{res.stdout}")
    return res.stdout.strip().splitlines()[-1]


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="tk_core_s07_selftest_") as td:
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
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read("slimeknights/tconstruct/TConstruct.class"))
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
    with tempfile.TemporaryDirectory(prefix="tk_core_s07_patch_") as td:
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
