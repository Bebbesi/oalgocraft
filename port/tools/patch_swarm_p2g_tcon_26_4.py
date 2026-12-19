#!/usr/bin/env python3
"""Swarm Phase 2g (#380 / #385) TinkersConstruct & Mantle runtime crash patcher.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent --apply / --check script using OW2 ASM 9.x.
Every modified class is verified with CheckClassAdapter(..., true); archives are
written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED entries, verified
with testzip() and full entry (file_size, CRC32, compress_type) checks before
atomic replacement.

Fixes applied (2 jars, 12 classes, 13 methods):
  TinkersConstruct-26.4-3.12.1-port.11.jar (9 classes):
    1a. ProxyItemTank.getItemTank(ItemStack):
        Guard null/empty stack -> return EmptyFluidHandlerItem.INSTANCE before
        ItemAccess.forStack(stack) (fixes 7x scorched_proxy_tank cap_fluid_*
        IllegalArgumentException: Expected stack to be non-empty.).
    1b. ProxyItemTank.isItemValid(ItemStack):
        Guard null/empty stack -> return false before ItemAccess.forStack(stack).
    1c. HeatingStructureContainerMenu$BucketSlot.mayPlace(ItemStack):
        Guard null/empty stack -> return false before ItemAccess.forStack(stack).
    1d. TankItem.mayHaveFluid(ItemStack):
        Guard null/empty stack -> return false before ItemAccess.forStack(stack).
    1e. ContainerFillingRecipe.getFluidAmount(ICastingContainer):
        Guard null/empty stack -> return 0 before ItemAccess.forStack(stack).
    3a. HeatingStructureContainerMenu.calcColumns(int):
        Clamp return value with Math.max(1, ...) so 0-slot unformed controllers
        return 1 instead of 0.
    3b. SideInventoryContainer.<init>(..., Direction, int, int, int):
        Clamp columns (param slot 8) with Math.max(1, ...) before storing and
        dividing (fixes 2x foundry/smeltery_controller ArithmeticException: / by zero).
    3c. ControllerBlock.getMenuProvider(BlockState, Level, BlockPos):
        Add override returning null when !canOpenGui(state), else delegating to
        InventoryBlock.getMenuProvider (matches ControllerBlock.openGui).
    4a. TinkerTabsWidget.<init>(BaseTabbedScreen):
        Clamp imageWidth with Math.max(0, ...) before putfield (fixes negative
        width -2 when 0 tabs -> JEI ImmutableRect2i width must be >= 0 crash).
    4b. SideButtonsWidget.size(int, int):
        Clamp return value with Math.max(0, ...) (fixes -4 when count == 0).

  Mantle-26.4-1.11-port.5.jar (3 classes):
    2.  FluidTransferHelper.interactWithContainer(Level, BlockPos, ResourceHandler,
        Player, InteractionHand):
        Guard null/empty held stack -> return FluidInteractionResult.MISSING
        (matches the BlockHitResult overload; fixes 4x empty-hand click crash on
        seared/scorched casting basins and tables in StacksResourceHandler.set).
    4c. ModuleScreen.getArea():
        Clamp imageWidth and imageHeight with Math.max(0, ...) inside Rect2i
        construction so no module can pass negative dimensions to JEI.
    1f. SetFluidLootFunction.run(ItemStack, LootContext):
        Guard null/empty stack -> return stack before ItemAccess.forStack(stack).

Usage:
  python -B port/tools/patch_swarm_p2g_tcon_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2g_tcon_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar"
MANTLE_JAR = "Mantle-26.4-1.11-port.5.jar"
TARGET_JARS = (TCON_JAR, MANTLE_JAR)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

# jar_name -> [(op_name, internal_class_path)]
JAR_OPS: dict[str, tuple[tuple[str, str], ...]] = {
    TCON_JAR: (
        ("proxy_item_tank", "slimeknights/tconstruct/smeltery/block/entity/tank/ProxyItemTank"),
        ("calc_columns", "slimeknights/tconstruct/smeltery/menu/HeatingStructureContainerMenu"),
        ("bucket_slot", "slimeknights/tconstruct/smeltery/menu/HeatingStructureContainerMenu$BucketSlot"),
        ("tank_item", "slimeknights/tconstruct/smeltery/item/TankItem"),
        ("container_filling", "slimeknights/tconstruct/library/recipe/casting/container/ContainerFillingRecipe"),
        ("side_inventory", "slimeknights/tconstruct/tables/menu/module/SideInventoryContainer"),
        ("controller_menu", "slimeknights/tconstruct/smeltery/block/controller/ControllerBlock"),
        ("tinker_tabs", "slimeknights/tconstruct/tables/client/inventory/widget/TinkerTabsWidget"),
        ("side_buttons", "slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidget"),
    ),
    MANTLE_JAR: (
        ("fluid_transfer", "slimeknights/mantle/fluid/FluidTransferHelper"),
        ("module_screen", "slimeknights/mantle/client/screen/ModuleScreen"),
        ("set_fluid_loot", "slimeknights/mantle/loot/function/SetFluidLootFunction"),
    ),
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Args: <op> <classFile> [<op> <classFile> ...]
 * Rewrites changed class files in place, verifies with CheckClassAdapter(..., true),
 * and prints one integer (sites changed: 0 = already patched, >0 = patched) per job.
 */
public final class SwarmP2gTcon {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String EMPTY_FLUID = "slimeknights/tconstruct/library/fluid/EmptyFluidHandlerItem";
    private static final String EMPTY_FLUID_DESC = "L" + EMPTY_FLUID + ";";
    private static final String FLUID_RESULT = "slimeknights/mantle/fluid/FluidTransferHelper$FluidInteractionResult";
    private static final String FLUID_RESULT_DESC = "L" + FLUID_RESULT + ";";
    private static final String INV_BLOCK = "slimeknights/mantle/block/InventoryBlock";

    public static void main(String[] args) throws Exception {
        if (args.length % 2 != 0) {
            throw new IllegalArgumentException("Expected pairs of <op> <classFile>");
        }
        for (int i = 0; i < args.length; i += 2) {
            String op = args[i];
            Path p = Path.of(args[i + 1]);
            byte[] raw = Files.readAllBytes(p);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.EXPAND_FRAMES);
            int changed = switch (op) {
                case "proxy_item_tank" -> patchProxyItemTank(cn);
                case "calc_columns" -> patchCalcColumns(cn);
                case "bucket_slot" -> patchBucketSlot(cn);
                case "tank_item" -> patchTankItem(cn);
                case "container_filling" -> patchContainerFilling(cn);
                case "side_inventory" -> patchSideInventory(cn);
                case "controller_menu" -> patchControllerMenu(cn);
                case "tinker_tabs" -> patchTinkerTabs(cn);
                case "side_buttons" -> patchSideButtons(cn);
                case "fluid_transfer" -> patchFluidTransfer(cn);
                case "module_screen" -> patchModuleScreen(cn);
                case "set_fluid_loot" -> patchSetFluidLoot(cn);
                default -> throw new IllegalArgumentException("Unknown op: " + op);
            };
            if (changed > 0) {
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                Files.write(p, out);
            }
            System.out.println(changed);
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode firstReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() == -1) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() == -1) {
            n = n.getPrevious();
        }
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        return firstReal(n.getNext());
    }

    /** Returns true if insns starting at `start` match: ALOAD slot; IFNULL L; ALOAD slot; isEmpty(); IFNE L. */
    private static boolean hasNullOrEmptyGuard(AbstractInsnNode start, int slot) {
        AbstractInsnNode a = firstReal(start);
        if (!(a instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != slot) return false;
        AbstractInsnNode b = nextReal(a);
        if (!(b instanceof JumpInsnNode j1) || j1.getOpcode() != Opcodes.IFNULL) return false;
        AbstractInsnNode c = nextReal(b);
        if (!(c instanceof VarInsnNode v2) || v2.getOpcode() != Opcodes.ALOAD || v2.var != slot) return false;
        AbstractInsnNode d = nextReal(c);
        if (!(d instanceof MethodInsnNode mi) || mi.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !mi.owner.equals(ITEM_STACK) || !mi.name.equals("isEmpty") || !mi.desc.equals("()Z")) return false;
        AbstractInsnNode e = nextReal(d);
        if (!(e instanceof JumpInsnNode j2) || j2.getOpcode() != Opcodes.IFNE) return false;
        return j1.label == j2.label;
    }

    private static Object[] initialLocals(ClassNode cn, MethodNode mn) {
        List<Object> list = new ArrayList<>();
        if ((mn.access & Opcodes.ACC_STATIC) == 0) {
            list.add(mn.name.equals("<init>") ? Opcodes.UNINITIALIZED_THIS : cn.name);
        }
        for (Type t : Type.getArgumentTypes(mn.desc)) {
            list.add(switch (t.getSort()) {
                case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
                case Type.FLOAT -> Opcodes.FLOAT;
                case Type.LONG -> Opcodes.LONG;
                case Type.DOUBLE -> Opcodes.DOUBLE;
                default -> t.getInternalName();
            });
        }
        return list.toArray();
    }

    private static void prependNullOrEmptyGuard(ClassNode cn, MethodNode mn, int slot, InsnList returnBody) {
        AbstractInsnNode first = firstReal(mn.instructions.getFirst());
        if (first == null) {
            throw new IllegalStateException("Empty method " + cn.name + "." + mn.name);
        }
        LabelNode emptyLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, slot));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, emptyLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, slot));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, emptyLabel));
        mn.instructions.insertBefore(first, guard);

        Object[] locals = initialLocals(cn, mn);
        InsnList tail = new InsnList();
        tail.add(emptyLabel);
        tail.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        tail.add(returnBody);
        mn.instructions.add(tail);
    }

    private static boolean isMathMaxBefore(AbstractInsnNode anchor, int constOpcode) {
        AbstractInsnNode p1 = prevReal(anchor);
        if (!(p1 instanceof MethodInsnNode mi) || mi.getOpcode() != Opcodes.INVOKESTATIC
                || !mi.owner.equals("java/lang/Math") || !mi.name.equals("max") || !mi.desc.equals("(II)I")) return false;
        AbstractInsnNode p2 = prevReal(p1);
        return p2 != null && p2.getOpcode() == constOpcode;
    }

    private static boolean isMathMaxAfter(AbstractInsnNode anchor, int constOpcode) {
        AbstractInsnNode n1 = nextReal(anchor);
        if (n1 == null || n1.getOpcode() != constOpcode) return false;
        AbstractInsnNode n2 = nextReal(n1);
        return n2 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals("java/lang/Math") && mi.name.equals("max") && mi.desc.equals("(II)I");
    }

    private static int patchProxyItemTank(ClassNode cn) {
        int changed = 0;
        MethodNode getTank = requireMethod(cn, "getItemTank",
                "(L" + ITEM_STACK + ";)Lnet/neoforged/neoforge/transfer/ResourceHandler;");
        if (!hasNullOrEmptyGuard(getTank.instructions.getFirst(), 1)) {
            InsnList ret = new InsnList();
            ret.add(new FieldInsnNode(Opcodes.GETSTATIC, EMPTY_FLUID, "INSTANCE", EMPTY_FLUID_DESC));
            ret.add(new InsnNode(Opcodes.ARETURN));
            prependNullOrEmptyGuard(cn, getTank, 1, ret);
            changed++;
        }
        MethodNode valid = requireMethod(cn, "isItemValid", "(L" + ITEM_STACK + ";)Z");
        if (!hasNullOrEmptyGuard(valid.instructions.getFirst(), 1)) {
            InsnList ret = new InsnList();
            ret.add(new InsnNode(Opcodes.ICONST_0));
            ret.add(new InsnNode(Opcodes.IRETURN));
            prependNullOrEmptyGuard(cn, valid, 1, ret);
            changed++;
        }
        return changed;
    }

    private static int patchCalcColumns(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "calcColumns", "(I)I");
        int changed = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.IRETURN) {
                if (!isMathMaxBefore(insn, Opcodes.ICONST_1)) {
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.ICONST_1));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    mn.instructions.insertBefore(insn, clamp);
                    changed++;
                }
            }
        }
        return changed;
    }

    private static int patchBucketSlot(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "mayPlace", "(L" + ITEM_STACK + ";)Z");
        if (hasNullOrEmptyGuard(mn.instructions.getFirst(), 1)) return 0;
        InsnList ret = new InsnList();
        ret.add(new InsnNode(Opcodes.ICONST_0));
        ret.add(new InsnNode(Opcodes.IRETURN));
        prependNullOrEmptyGuard(cn, mn, 1, ret);
        return 1;
    }

    private static int patchTankItem(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "mayHaveFluid", "(L" + ITEM_STACK + ";)Z");
        if ((mn.access & Opcodes.ACC_STATIC) == 0) {
            throw new IllegalStateException("TankItem.mayHaveFluid must be static");
        }
        if (hasNullOrEmptyGuard(mn.instructions.getFirst(), 0)) return 0;
        InsnList ret = new InsnList();
        ret.add(new InsnNode(Opcodes.ICONST_0));
        ret.add(new InsnNode(Opcodes.IRETURN));
        prependNullOrEmptyGuard(cn, mn, 0, ret);
        return 1;
    }

    private static int patchContainerFilling(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getFluidAmount",
                "(Lslimeknights/tconstruct/library/recipe/casting/ICastingContainer;)I");
        AbstractInsnNode a1 = firstReal(mn.instructions.getFirst());
        AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
        AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
        if (!(a3 instanceof VarInsnNode st) || st.getOpcode() != Opcodes.ASTORE || st.var != 2
                || !(a2 instanceof MethodInsnNode mi) || !mi.name.equals("getStack")) {
            throw new IllegalStateException("Unexpected head of ContainerFillingRecipe.getFluidAmount");
        }
        if (hasNullOrEmptyGuard(a3.getNext(), 2)) return 0;
        LabelNode emptyLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, emptyLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, emptyLabel));
        mn.instructions.insert(a3, guard);

        Object[] locals = new Object[] {
            cn.name,
            "slimeknights/tconstruct/library/recipe/casting/ICastingContainer",
            ITEM_STACK
        };
        InsnList tail = new InsnList();
        tail.add(emptyLabel);
        tail.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        tail.add(new InsnNode(Opcodes.ICONST_0));
        tail.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(tail);
        return 1;
    }

    private static int patchSideInventory(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "<init>",
                "(Lnet/minecraft/world/inventory/MenuType;ILnet/minecraft/world/entity/player/Inventory;"
                + "Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/minecraft/core/Direction;III)V");
        int found = 0;
        int changed = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("columns") && fi.desc.equals("I")) {
                found++;
                AbstractInsnNode p1 = prevReal(fi);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                boolean already = p1 instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ISTORE && vst.var == 8
                        && p2 != null && p2.getOpcode() == Opcodes.DUP
                        && isMathMaxBefore(p2, Opcodes.ICONST_1);
                if (!already) {
                    if (!(p1 instanceof VarInsnNode vld) || vld.getOpcode() != Opcodes.ILOAD || vld.var != 8) {
                        throw new IllegalStateException("Unexpected insn before SideInventoryContainer.columns PUTFIELD");
                    }
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.ICONST_1));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    clamp.add(new InsnNode(Opcodes.DUP));
                    clamp.add(new VarInsnNode(Opcodes.ISTORE, 8));
                    mn.instructions.insertBefore(fi, clamp);
                    changed++;
                }
            }
        }
        if (found != 1) {
            throw new IllegalStateException("Expected 1 columns PUTFIELD in SideInventoryContainer.<init>, got " + found);
        }
        return changed;
    }

    private static int patchControllerMenu(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;"
                + "Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/MenuProvider;";
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getMenuProvider") && m.desc.equals(desc)) {
                boolean hasCanOpen = false;
                boolean hasSuper = false;
                for (AbstractInsnNode i : m.instructions) {
                    if (i instanceof MethodInsnNode mi) {
                        if (mi.name.equals("canOpenGui")) hasCanOpen = true;
                        if (mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals(INV_BLOCK)
                                && mi.name.equals("getMenuProvider") && mi.desc.equals(desc)) hasSuper = true;
                    }
                }
                if (hasCanOpen && hasSuper) return 0;
                throw new IllegalStateException("Unexpected existing ControllerBlock.getMenuProvider");
            }
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getMenuProvider", desc, null, null);
        LabelNode allow = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "canOpenGui",
                "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, allow));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(allow);
        Object[] locals = new Object[] {
            cn.name,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos"
        };
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, INV_BLOCK, "getMenuProvider", desc, false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);
        return 1;
    }

    private static int patchTinkerTabs(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "<init>",
                "(Lslimeknights/tconstruct/tables/client/inventory/BaseTabbedScreen;)V");
        int found = 0;
        int changed = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("imageWidth") && fi.desc.equals("I")) {
                found++;
                if (!isMathMaxBefore(fi, Opcodes.ICONST_0)) {
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.ICONST_0));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    mn.instructions.insertBefore(fi, clamp);
                    changed++;
                }
            }
        }
        if (found != 1) {
            throw new IllegalStateException("Expected 1 imageWidth PUTFIELD in TinkerTabsWidget.<init>, got " + found);
        }
        return changed;
    }

    private static int patchSideButtons(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "size", "(II)I");
        int changed = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.IRETURN) {
                if (!isMathMaxBefore(insn, Opcodes.ICONST_0)) {
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.ICONST_0));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    mn.instructions.insertBefore(insn, clamp);
                    changed++;
                }
            }
        }
        return changed;
    }

    private static int patchFluidTransfer(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
                + "Lnet/neoforged/neoforge/transfer/ResourceHandler;Lnet/minecraft/world/entity/player/Player;"
                + "Lnet/minecraft/world/InteractionHand;)" + FLUID_RESULT_DESC;
        MethodNode mn = requireMethod(cn, "interactWithContainer", desc);
        AbstractInsnNode a1 = firstReal(mn.instructions.getFirst());
        AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
        AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
        AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null;
        if (!(a4 instanceof VarInsnNode st) || st.getOpcode() != Opcodes.ASTORE || st.var != 5
                || !(a3 instanceof MethodInsnNode mi) || !mi.name.equals("getItemInHand")) {
            throw new IllegalStateException("Unexpected head of FluidTransferHelper.interactWithContainer");
        }
        if (hasNullOrEmptyGuard(a4.getNext(), 5)) return 0;
        LabelNode emptyLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, emptyLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, emptyLabel));
        mn.instructions.insert(a4, guard);

        Object[] locals = new Object[] {
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos",
            "net/neoforged/neoforge/transfer/ResourceHandler",
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/InteractionHand",
            ITEM_STACK
        };
        InsnList tail = new InsnList();
        tail.add(emptyLabel);
        tail.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_RESULT, "MISSING", FLUID_RESULT_DESC));
        tail.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(tail);
        return 1;
    }

    private static int patchModuleScreen(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getArea", "()Lnet/minecraft/client/renderer/Rect2i;");
        int found = 0;
        int changed = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.desc.equals("I") && (fi.name.equals("imageWidth") || fi.name.equals("imageHeight"))) {
                found++;
                if (!isMathMaxAfter(fi, Opcodes.ICONST_0)) {
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.ICONST_0));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    mn.instructions.insert(fi, clamp);
                    changed++;
                }
            }
        }
        if (found != 2) {
            throw new IllegalStateException("Expected 2 imageWidth/imageHeight GETFIELDs in ModuleScreen.getArea, got " + found);
        }
        return changed;
    }

    private static int patchSetFluidLoot(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "run",
                "(L" + ITEM_STACK + ";Lnet/minecraft/world/level/storage/loot/LootContext;)L" + ITEM_STACK + ";");
        if (hasNullOrEmptyGuard(mn.instructions.getFirst(), 1)) return 0;
        InsnList ret = new InsnList();
        ret.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ret.add(new InsnNode(Opcodes.ARETURN));
        prependNullOrEmptyGuard(cn, mn, 1, ret);
        return 1;
    }
}
"""


class PatchError(Exception):
    pass


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name)
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_asm_jobs(jobs: list[tuple[str, bytes]], asm_jars: list[Path]) -> list[tuple[int, bytes]]:
    with tempfile.TemporaryDirectory(prefix="swarm_p2g_tcon_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2gTcon.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, (op, data) in enumerate(jobs):
            (tmp / f"{idx}.class").write_bytes(data)
            cli.extend([op, f"{idx}.class"])
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run([find_jdk_java(), "-cp", cp, "SwarmP2gTcon.java", *cli], capture_output=True, cwd=tmp)
        if res.returncode != 0:
            raise PatchError("ASM helper failed:\n" + res.stderr.decode("utf-8", "replace"))
        counts = [int(tok) for tok in res.stdout.decode("utf-8", "replace").split()]
        if len(counts) != len(jobs):
            raise PatchError(f"ASM helper returned {len(counts)} counts for {len(jobs)} jobs")
        return [(cnt, (tmp / f"{idx}.class").read_bytes()) for idx, cnt in enumerate(counts)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path.name} after {retries} attempts: {last_exc}") from last_exc


def write_and_verify_jar(jar_path: Path, updates: dict[str, bytes]) -> tuple[int, int]:
    orig_size = jar_path.stat().st_size
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    expected: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    try:
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w", compresslevel=DEFLATE_LEVEL) as zout,
        ):
            for zi in zin.infolist():
                fn = zi.filename
                if SIG_RE.match(fn):
                    raise PatchError(f"Refusing to modify signed jar {jar_path.name} ({fn})")
                if fn in updates:
                    data = updates[fn]
                    nzi = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                    ct = zi.compress_type if zi.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) else zipfile.ZIP_DEFLATED
                    nzi.compress_type = ct
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    if ct == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, ct)
                else:
                    data = zin.read(zi)
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = zi.compress_type
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    nzi.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(nzi, data, compress_type=zi.compress_type, compresslevel=DEFLATE_LEVEL)
                    expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                    if fn.endswith(".jar") and not zi.is_dir():
                        nested_jars.append(fn)

        with zipfile.ZipFile(tmp_path, "r") as vzf:
            bad = vzf.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt ZIP entry after rewrite: {jar_path.name}::{bad}")
            out_names = {vi.filename for vi in vzf.infolist()}
            if out_names != set(expected):
                raise PatchError(f"Entry count mismatch after rewrite in {jar_path.name}")
            for fn, exp_meta in expected.items():
                vi = vzf.getinfo(fn)
                if (vi.file_size, vi.CRC, vi.compress_type) != exp_meta:
                    raise PatchError(f"Metadata mismatch {jar_path.name}::{fn}: {(vi.file_size, vi.CRC, vi.compress_type)} != {exp_meta}")
            for nfn in nested_jars:
                with zipfile.ZipFile(io.BytesIO(vzf.read(nfn)), "r") as nzf:
                    if nzf.testzip() is not None:
                        raise PatchError(f"Corrupt nested jar {jar_path.name}!{nfn}")

        new_size = tmp_path.stat().st_size
        atomic_replace(tmp_path, jar_path)
        return orig_size, new_size
    finally:
        tmp_path.unlink(missing_ok=True)


def collect_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file() and p.name in JAR_OPS:
            found[p.name] = p
    missing = [name for name in TARGET_JARS if name not in found]
    if missing and any(Path(r).is_dir() for r in paths):
        raise PatchError(f"Missing target jar(s): {', '.join(missing)}")
    return [found[name] for name in TARGET_JARS if name in found]


def process_jar(jar_path: Path, asm_jars: list[Path], apply: bool) -> int:
    ops = JAR_OPS[jar_path.name]
    with zipfile.ZipFile(jar_path, "r") as zf:
        sigs = [n for n in zf.namelist() if SIG_RE.match(n)]
        if sigs:
            raise PatchError(f"Signed jar not supported: {jar_path.name} ({sigs[0]})")
        names = set(zf.namelist())
        jobs: list[tuple[str, bytes]] = []
        cls_paths: list[str] = []
        for op, cls in ops:
            cp = cls + ".class"
            if cp not in names:
                raise PatchError(f"Missing class {jar_path.name}::{cp}")
            jobs.append((op, zf.read(cp)))
            cls_paths.append(cp)

    results = run_asm_jobs(jobs, asm_jars)
    updates: dict[str, bytes] = {}
    details: list[str] = []
    for (op, _), cp, (cnt, new_bytes) in zip(ops, cls_paths, results):
        if cnt > 0:
            updates[cp] = new_bytes
            details.append(f"{op}={cnt}")

    if not updates:
        print(f"[OK] {jar_path.name}: up to date ({len(ops)} class checks passed)")
        return 0

    tag = "PATCH" if apply else "PENDING"
    if apply:
        before, after = write_and_verify_jar(jar_path, updates)
        print(f"[{tag}] {jar_path.name}: {len(updates)} class(es) ({', '.join(details)}), {before:,} -> {after:,} B ({after - before:+,d} B)")
    else:
        print(f"[{tag}] {jar_path.name}: {len(updates)} class(es) ({', '.join(details)})")
    return len(updates)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2g TinkersConstruct & Mantle runtime crash patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to patch.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to check.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        asm_jars = find_asm_jars(args.asm_dir)
        targets = collect_targets(args.apply if args.apply else args.check)
        if not targets:
            raise PatchError("No target jars matched.")
        pending = 0
        for jp in targets:
            pending += bool(process_jar(jp, asm_jars, bool(args.apply)))
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    print(f"P2g-TCon {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed.")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
