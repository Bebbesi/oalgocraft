#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for OalgoCraft 26.4:
Allow Coal (minecraft:coal) and Charcoal (minecraft:charcoal) as fuel ONLY in
Immersive Aircraft Biplane (BiplaneEntity) and base Airship (AirshipEntity),
keeping ALL other aircraft (CargoAirshipEntity, WarshipEntity, BambooHopperEntity,
GyrodyneEntity, QuadrocopterEntity, etc.) strictly Biodiesel-only under IAIE.

Why this lives cleanly in Immersive-Suite-26.4.jar (zero edits to IAIE / IE):
  - IAIE's UtilsMixin hooks Utils.getFuelTime(ItemStack) and returns 0 for non-barrels.
  - IAIE's EngineVehicleMixin hooks EngineVehicle.refuel(I)V and cancels non-barrels.
  - FuelSlotDescription.getSlot(InventoryVehicleEntity, Container) already receives
    the owning vehicle, so we set a per-slot boolean flag using EXACT class identity:
      vehicle.getClass() == BiplaneEntity.class || vehicle.getClass() == AirshipEntity.class
    (subclasses CargoAirshipEntity & WarshipEntity evaluate to false!).
  - FuelSlot.mayPlace(ItemStack) runs on client GUI (manual + shift-click), server menu
    validation, and InventoryVehicleEntity.canPlaceItem (hoppers/pipes). When the flag
    is true, coal & charcoal are accepted; otherwise delegates to Utils.getFuelTime().
  - EngineVehicle.refuel()V (unhooked by IAIE) runs oalgo$refuelCoal(i) right after
    refuel(i) (so IE biodiesel barrels still take priority when present). Coal/charcoal
    adds 1600 ticks (vanilla furnace burn time; 80 mB biodiesel equiv at rate=20)
    and awards AircraftStats.FUEL_BURNED.

Usage:
  python -B port/tools/patch_ia_biplane_airship_coal_26_4.py --check <mods_dir_or_jar>
  python -B port/tools/patch_ia_biplane_airship_coal_26_4.py --apply <mods_dir_or_jar>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR = "Immersive-Suite-26.4.jar"
TARGETS: tuple[tuple[str, str], ...] = (
    ("immersive_aircraft/screen/slot/FuelSlot.class", "fuel_slot"),
    ("immersive_aircraft/entity/inventory/slots/FuelSlotDescription.class", "fuel_slot_desc"),
    ("immersive_aircraft/entity/EngineVehicle.class", "engine_vehicle"),
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class IaCoalFuelPatcher {
    private static final int ASM = Opcodes.ASM9;
    private static final String FUEL_SLOT = "immersive_aircraft/screen/slot/FuelSlot";
    private static final String FUEL_SLOT_DESC = "immersive_aircraft/entity/inventory/slots/FuelSlotDescription";
    private static final String ENGINE_VEH = "immersive_aircraft/entity/EngineVehicle";
    private static final String INV_VEH = "immersive_aircraft/entity/InventoryVehicleEntity";
    private static final String BIPLANE = "immersive_aircraft/entity/BiplaneEntity";
    private static final String AIRSHIP = "immersive_aircraft/entity/AirshipEntity";
    private static final String INV_DESC = "immersive_aircraft/entity/inventory/VehicleInventoryDescription";
    private static final String SLOT_DESC = "immersive_aircraft/entity/inventory/slots/SlotDescription";
    private static final String SPARSE_INV = "immersive_aircraft/entity/inventory/SparseSimpleInventory";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEMS = "net/minecraft/world/item/Items";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String LIST = "java/util/List";
    private static final String CONTAINER = "net/minecraft/world/Container";
    private static final String SLOT = "net/minecraft/world/inventory/Slot";
    private static final String STATS = "immersive_aircraft/AircraftStats";
    private static final String IDENT = "net/minecraft/resources/Identifier";
    private static final String UTILS = "immersive_aircraft/util/Utils";

    private static final int COAL_BURN_TICKS = 1600;
    private static final String FLAG_FIELD = "$oalgo$allowCoal";

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name)) return true;
        return false;
    }

    static void checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + cn.name + "." + fn.name + ":" + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + cn.name + "#" + mn.name + mn.desc);
            }
        }
    }

    static byte[] writeAndVerify(ClassReader cr, ClassNode cn) {
        checkNoDuplicateMembers(cn);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode chk = new ClassNode(ASM);
        new ClassReader(out).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        checkNoDuplicateMembers(chk);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier FAILED " + chk.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static void emitIsCoalFuelCheck(InsnList il, int stackLocal, LabelNode lNotCoal) {
        il.add(new VarInsnNode(Opcodes.ALOAD, stackLocal));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotCoal));
        LabelNode lIsCoal = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, stackLocal));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "COAL", "L" + ITEM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lIsCoal));
        il.add(new VarInsnNode(Opcodes.ALOAD, stackLocal));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "CHARCOAL", "L" + ITEM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotCoal));
        il.add(lIsCoal);
    }

    // ------------------------------------------------------------------
    // 1. FuelSlot: add public synthetic $oalgo$allowCoal + check in mayPlace
    // ------------------------------------------------------------------
    static boolean patchFuelSlot(ClassNode cn) {
        if (hasField(cn, FLAG_FIELD)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, FLAG_FIELD, "Z", null, null));
        MethodNode mn = reqMethod(cn, "mayPlace", "(L" + ITEM_STACK + ";)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode(), lIsCoal = new LabelNode(), lFalse = new LabelNode();
        // if (this.$oalgo$allowCoal && !stack.isEmpty() && (stack.is(COAL) || stack.is(CHARCOAL))) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FUEL_SLOT, FLAG_FIELD, "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "COAL", "L" + ITEM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lIsCoal));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "CHARCOAL", "L" + ITEM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(lIsCoal);
        il.add(fNew(new Object[]{FUEL_SLOT, ITEM_STACK}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFallback);
        il.add(fNew(new Object[]{FUEL_SLOT, ITEM_STACK}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, UTILS, "getFuelTime", "(L" + ITEM_STACK + ";)I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(fNew(new Object[]{FUEL_SLOT, ITEM_STACK}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 2. FuelSlotDescription: set slot.$oalgo$allowCoal using exact class check
    // ------------------------------------------------------------------
    static boolean patchFuelSlotDesc(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getSlot", "(L" + INV_VEH + ";L" + CONTAINER + ";)L" + SLOT + ";");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals(FLAG_FIELD)) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lSetTrue = new LabelNode(), lRet = new LabelNode();
        Object[] locals = new Object[]{FUEL_SLOT_DESC, INV_VEH, CONTAINER, FUEL_SLOT};
        il.add(new TypeInsnNode(Opcodes.NEW, FUEL_SLOT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FUEL_SLOT_DESC, "index", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FUEL_SLOT_DESC, "x", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FUEL_SLOT_DESC, "y", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FUEL_SLOT, "<init>", "(L" + CONTAINER + ";III)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // if (vehicle != null && (vehicle.getClass() == BiplaneEntity.class || vehicle.getClass() == AirshipEntity.class))
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode(Type.getObjectType(BIPLANE)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSetTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode(Type.getObjectType(AIRSHIP)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
        il.add(lSetTrue);
        il.add(fNew(new Object[]{FUEL_SLOT_DESC, INV_VEH, CONTAINER, FUEL_SLOT, "java/lang/Class"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, FUEL_SLOT, FLAG_FIELD, "Z"));
        il.add(lRet);
        il.add(fNew(locals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 3. EngineVehicle: add oalgo$refuelCoal(int) and invoke from refuel()V
    //    (leaves refuel(I)V completely untouched for IAIE's EngineVehicleMixin!)
    // ------------------------------------------------------------------
    static boolean patchEngineVehicle(ClassNode cn) {
        if (hasMethod(cn, "oalgo$refuelCoal")) return false;
        // Helper 1: oalgo$isCoalAllowed(EngineVehicle) -> exact BiplaneEntity or AirshipEntity
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$isCoalAllowed", "(L" + ENGINE_VEH + ";)Z", null, null);
            InsnList il = h.instructions;
            LabelNode lTrue = new LabelNode(), lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode(Type.getObjectType(BIPLANE)));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode(Type.getObjectType(AIRSHIP)));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
            il.add(lTrue);
            il.add(fNew(new Object[]{ENGINE_VEH, "java/lang/Class"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{ENGINE_VEH}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // Helper 2: oalgo$isCoalFuel(ItemStack)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$isCoalFuel", "(L" + ITEM_STACK + ";)Z", null, null);
            InsnList il = h.instructions;
            LabelNode lTrue = new LabelNode(), lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "COAL", "L" + ITEM + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "CHARCOAL", "L" + ITEM + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(lTrue);
            il.add(fNew(new Object[]{ITEM_STACK}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fNew(new Object[]{ITEM_STACK}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // Helper 3: oalgo$refuelCoal(int boilerIndex)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$refuelCoal", "(I)V", null, null);
            InsnList il = h.instructions;
            LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lNotEmpty = new LabelNode(), lNext = new LabelNode();
            // if (this.level().isClientSide() || !oalgo$isCoalAllowed(this)) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENGINE_VEH, "level", "()L" + LEVEL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ENGINE_VEH, "oalgo$isCoalAllowed", "(L" + ENGINE_VEH + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            // slots = getInventoryDescription().getSlots(BOILER)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENGINE_VEH, "getInventoryDescription", "()L" + INV_DESC + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, INV_DESC, "BOILER", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV_DESC, "getSlots", "(Ljava/lang/String;)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // bounds check: if (idx < 0 || idx >= fuel.length || idx >= slots.size()) return;
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENGINE_VEH, "fuel", "[I"));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            // slotIdx = slots.get(idx).index(); inv = getInventory();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DESC, "index", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENGINE_VEH, "getInventory", "()L" + SPARSE_INV + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            // while (this.fuel[idx] <= 1000)
            Object[] loopLocs = new Object[]{ENGINE_VEH, Opcodes.INTEGER, LIST, Opcodes.INTEGER, SPARSE_INV};
            il.add(lLoop);
            il.add(fNew(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENGINE_VEH, "fuel", "[I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPARSE_INV, "getItem", "(I)L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ENGINE_VEH, "oalgo$isCoalFuel", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            // stack.shrink(1); if (stack.isEmpty()) inv.setItem(slotIdx, EMPTY); else inv.setChanged();
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPARSE_INV, "setItem", "(IL" + ITEM_STACK + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lNext));
            il.add(lNotEmpty);
            il.add(fNew(new Object[]{ENGINE_VEH, Opcodes.INTEGER, LIST, Opcodes.INTEGER, SPARSE_INV, ITEM_STACK}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPARSE_INV, "setChanged", "()V", false));
            il.add(lNext);
            il.add(fNew(new Object[]{ENGINE_VEH, Opcodes.INTEGER, LIST, Opcodes.INTEGER, SPARSE_INV, ITEM_STACK}, new Object[]{}));
            // this.fuel[idx] += 1600;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ENGINE_VEH, "fuel", "[I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.DUP2));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new IntInsnNode(Opcodes.SIPUSH, COAL_BURN_TICKS));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.IASTORE));
            // if (getControllingPassenger() instanceof ServerPlayer sp) sp.awardStat(FUEL_BURNED, 1600);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENGINE_VEH, "getControllingPassenger", "()L" + LIVING + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATS, "FUEL_BURNED", "L" + IDENT + ";"));
            il.add(new IntInsnNode(Opcodes.SIPUSH, COAL_BURN_TICKS));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "awardStat", "(L" + IDENT + ";I)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lRet);
            il.add(fNew(new Object[]{ENGINE_VEH, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        // Hook inside refuel()V right after `this.refuel(i);` — zero FrameNode changes!
        MethodNode mRefuel = reqMethod(cn, "refuel", "()V");
        MethodInsnNode callRefuelInt = null;
        for (AbstractInsnNode n = mRefuel.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(ENGINE_VEH) && mi.name.equals("refuel") && mi.desc.equals("(I)V")) {
                callRefuelInt = mi;
                break;
            }
        }
        if (callRefuelInt == null) {
            throw new IllegalStateException("Missing refuel(I)V call inside EngineVehicle#refuel()V");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ILOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENGINE_VEH, "oalgo$refuelCoal", "(I)V", false));
        mRefuel.instructions.insert(callRefuelInt, call);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String key = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        boolean apply = "apply".equals(args[3]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed = switch (key) {
            case "fuel_slot" -> patchFuelSlot(cn);
            case "fuel_slot_desc" -> patchFuelSlotDesc(cn);
            case "engine_vehicle" -> patchEngineVehicle(cn);
            default -> throw new IllegalArgumentException("Unknown key: " + key);
        };

        if (changed) {
            byte[] out = writeAndVerify(cr, cn);
            if (apply) Files.write(outPath, out);
        }
        System.out.println(changed ? "CHANGED" : "CLEAN");
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".iacoaltmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or name.startswith("META-INF/jarjar/"):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Allow coal/charcoal fuel ONLY in Biplane & base Airship")
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--apply", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("target", type=Path, help="mods directory or path to Immersive-Suite-26.4.jar")
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    jar_path = args.target if args.target.is_file() else args.target / TARGET_JAR
    if not jar_path.is_file():
        print(f"SKIP missing: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    changed = 0
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="oalgo_ia_coal_") as td_str:
        td = Path(td_str)
        src = td / "IaCoalFuelPatcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=td,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        with zipfile.ZipFile(jar_path, "r") as zf:
            for entry, key in TARGETS:
                if entry not in zf.namelist():
                    sys.stderr.write(f"MISSING CLASS: {entry} in {jar_path}\n")
                    return 2
                in_f = td / f"{key}.in.class"
                out_f = td / f"{key}.out.class"
                in_f.write_bytes(zf.read(entry))
                run = subprocess.run(
                    [java, "-cp", f"{td}{sep}{asm_cp}", "IaCoalFuelPatcher", key, str(in_f), str(out_f), mode],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if run.returncode != 0:
                    sys.stderr.write(f"FAIL {key} ({entry}):\n{run.stdout}{run.stderr}\n")
                    return 2
                status = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else "UNKNOWN"
                print(f"  [{mode.upper()}] {status:7s} {key:15s} {entry}")
                if status == "CHANGED":
                    changed += 1
                    if args.apply:
                        replacements[entry] = out_f.read_bytes()

    if args.apply and replacements:
        rewrite_jar(jar_path, replacements)
        print(f"Applied {len(replacements)} classes to {jar_path}")
    else:
        print(f"Summary: mode={mode} changed={changed}")

    if not args.apply and changed > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
