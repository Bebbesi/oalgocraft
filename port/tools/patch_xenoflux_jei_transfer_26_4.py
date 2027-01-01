#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TechPower-Suite-26.4.jar.

Fixes the XenoFlux + JEI `BasicRecipeTransferInfo` client error spam and broken
`+` recipe transfer button on XenoFlux machines:

  [Render thread/ERROR]: Recipe View class mezz.jei.library.transfer.BasicRecipeTransferInfo
  does not work for container class com.triptech.xenoflux.machine.gui.XenoMachineMenu.
  The Recipe View has more input slots (3) than the number of inventory crafting slots (2)

Root cause:
  1. All XenoFlux machine GUIs share `XenoMachineMenu` (2 item input slots: indices
     0..1; 2 output slots: 2..3; 4 upgrade slots: 4..7; 36 player inventory slots:
     8..43). Six machines only accept recipe items in slot 0 (with slot 1 either
     fuel on `BasaltCrucibleBE` or non-placeable on `PhytogenicPyroDomeBE`,
     `CryoStabilizerBE`, `StellarCompressorBE`, `AutoFluidBottlerBE`, and
     `SlagCompactorPressBE`).
  2. `BaseMachineCategory.setRecipe` and `SlagSifterCategory.setRecipe` register
     BOTH item inputs (`item_in_*`) AND fluid inputs (`fluid_in_*`) as
     `RecipeIngredientRole.INPUT` slots.
  3. `XenoJeiPlugin.registerMachineTransfer` registered a raw
     `BasicRecipeTransferInfo(XenoMachineMenu, menuType, recipeType, 0, 2, 8, 36)`
     for all 20 recipe categories. JEI's `BasicRecipeTransferHandler` receives all
     `RecipeIngredientRole.INPUT` slots (items + fluids):
     - Recipes with 2 item inputs + 1..2 fluid inputs (or 1 item + 2..3 fluids)
       expose 3..4 `INPUT` slots > 2 crafting slots, tripping
       `BasicRecipeTransferHandler.validateRecipeView` on every frame and hiding `+`.
     - Recipes with 1 item input + 1 fluid input pass slot-count validation (`2 <= 2`)
       but fail `RecipeTransferUtil.getRecipeTransferOperations` because fluid
       ingredients cannot cast to `ItemStack`, marking the fluid slot as missing and
       disabling `+` on 100+ valid recipes.
     - Fluid-only recipes (0 item inputs) or mismatched open machine screens should
       not attempt item transfer.

Fix:
  1. Adds server-safe `com/triptech/xenoflux/compat/jei/XenoMachineRecipeTransferHandler`
     implementing `IRecipeTransferHandler<XenoMachineMenu, XenoJeiRecipe>`:
     - Resolves per-machine max item input slot count (`1` for the 6 single-input
       machines so `BasaltCrucibleBE` fuel in slot 1 is untouched; `2` for the 14
       dual-input machines) and wraps JEI's standard unregistered
       `BasicRecipeTransferHandler` created via `IRecipeTransferHandlerHelper`.
     - Filters `RecipeIngredientRole.INPUT` views to transferable `ItemStack` slots
       (`ITypedIngredient.castToItemStackType() != null`), cleanly excluding fluid
       slots while rejecting broken/unresolved `item_in_*` slots, fluid-only recipes
       (0 item inputs), and recipes exceeding `maxInputSlots` (e.g. 3+ item inputs)
       via `createInternalError()` before delegating.
     - Delegates via `transferHelper.transferRecipeWithInputAlternatives(...)` to
       preserve full JEI 26.4 `IRecipeTransferContext` / counted packet / listener
       lifecycle while keeping zero `net/minecraft/client/*` references in common
       classes.
     - Checks machine-type compatibility on the client through a reflective call to
       `XenoJeiClientBridge.oalgo$isCompatibleTransferContext` so opening Machine A
       hides `+` on Machine B's recipes (while preserving `+` on anvil-renamed
       machines).
  2. Patches `XenoJeiPlugin.registerMachineTransfer` to register
     `XenoMachineRecipeTransferHandler` instead of raw `BasicRecipeTransferInfo`.
  3. Patches `XenoJeiClientBridge` to cache the immutable `titleToRecipeType` map in
     `registerGuiHandlers` and expose `oalgo$isCompatibleTransferContext(Object, Object)`
     with zero hard JEI class references.
  - Adds marker field `private static final boolean oalgo$xenoJeiTransfer26 = true` on
    all 3 classes.

Invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` or
    `EXPAND_FRAMES`).
  - Explicit `FrameNode(F_FULL, ...)` at every generated branch target.
  - Verified with `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`,
    zero duplicate `(name, desc)` members, and `java -Xverify:all` in `--self-test`.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` /
    `META-INF/jars/*.jar`, strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP
    integrity, and replaces atomically.

Usage:
  python port/tools/patch_xenoflux_jei_transfer_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_xenoflux_jei_transfer_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_xenoflux_jei_transfer_26_4.py --self-test [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied/pass, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JAR = "TechPower-Suite-26.4.jar"
PLUGIN_ENTRY = "com/triptech/xenoflux/compat/jei/XenoJeiPlugin.class"
BRIDGE_ENTRY = "com/triptech/xenoflux/client/compat/XenoJeiClientBridge.class"
HANDLER_ENTRY = "com/triptech/xenoflux/compat/jei/XenoMachineRecipeTransferHandler.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchXenoJeiTransfer implements Opcodes {
    private static final String MARKER = "oalgo$xenoJeiTransfer26";

    private static final String PLUGIN = "com/triptech/xenoflux/compat/jei/XenoJeiPlugin";
    private static final String BRIDGE = "com/triptech/xenoflux/client/compat/XenoJeiClientBridge";
    private static final String HANDLER = "com/triptech/xenoflux/compat/jei/XenoMachineRecipeTransferHandler";
    private static final String MENU = "com/triptech/xenoflux/machine/gui/XenoMachineMenu";
    private static final String SCREEN = "com/triptech/xenoflux/client/gui/XenoMachineScreen";
    private static final String RECIPE = "com/triptech/xenoflux/compat/jei/AlloyAndThermalJeiCategories$XenoJeiRecipe";

    private static final String ABS_MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String MENU_TYPE = "net/minecraft/world/inventory/MenuType";
    private static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";

    private static final String I_REG = "mezz/jei/api/registration/IRecipeTransferRegistration";
    private static final String I_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    private static final String I_HANDLER = "mezz/jei/api/recipe/transfer/IRecipeTransferHandler";
    private static final String I_HELPER = "mezz/jei/api/recipe/transfer/IRecipeTransferHandlerHelper";
    private static final String I_INFO = "mezz/jei/api/recipe/transfer/IRecipeTransferInfo";
    private static final String I_CTX = "mezz/jei/api/recipe/transfer/IRecipeTransferContext";
    private static final String I_ERR = "mezz/jei/api/recipe/transfer/IRecipeTransferError";
    private static final String I_SLOTS_VIEW = "mezz/jei/api/gui/ingredient/IRecipeSlotsView";
    private static final String I_SLOT_VIEW = "mezz/jei/api/gui/ingredient/IRecipeSlotView";
    private static final String I_TYPED_ING = "mezz/jei/api/ingredients/ITypedIngredient";
    private static final String ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";

    private static final String OBJ = "java/lang/Object";
    private static final String CLS = "java/lang/Class";
    private static final String STR = "java/lang/String";
    private static final String BOOL = "java/lang/Boolean";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String LIST = "java/util/List";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String MAP = "java/util/Map";
    private static final String OPT = "java/util/Optional";
    private static final String METHOD = "java/lang/reflect/Method";

    private static final String BRIDGE_TITLE_MAP = "oalgo$titleToRecipeType";
    private static final String BRIDGE_GET_SCREEN = "oalgo$contextGetScreen";
    private static final String BRIDGE_COMPAT_METHOD = "oalgo$isCompatibleTransferContext";

    private static final String[] SINGLE_INPUT_UIDS = {
        "xenoflux:basalt_crucible",
        "xenoflux:phytogenic_pyro_dome",
        "xenoflux:cryo_stabilizer",
        "xenoflux:stellar_compressor",
        "xenoflux:auto_fluid_bottler",
        "xenoflux:slag_compactor_press"
    };

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static void verifyBytes(byte[] out, boolean checkNoClientRefs) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major + " in " + vcn.name);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + " " + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }
        if (checkNoClientRefs) {
            String ascii = new String(out, java.nio.charset.StandardCharsets.ISO_8859_1);
            if (ascii.contains("net/minecraft/client/")) {
                throw new IllegalStateException("Client class reference leaked into server-safe class " + vcn.name);
            }
        }
    }

    private static byte[] buildHandlerClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = V25;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = HANDLER;
        cn.signature = "L" + OBJ + ";L" + I_HANDLER + "<L" + MENU + ";L" + RECIPE + ";>;";
        cn.superName = OBJ;
        cn.interfaces = List.of(I_HANDLER);
        cn.sourceFile = "XenoMachineRecipeTransferHandler.java";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "transferHelper", "L" + I_HELPER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "delegate", "L" + I_HANDLER + ";",
                "L" + I_HANDLER + "<L" + MENU + ";L" + RECIPE + ";>;", null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "containerClass", "L" + CLS + ";",
                "L" + CLS + "<L" + MENU + ";>;", null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "menuType", "L" + OPT + ";",
                "L" + OPT + "<L" + MENU_TYPE + "<L" + MENU + ";>;>;", null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "recipeType", "L" + I_TYPE + ";",
                "L" + I_TYPE + "<L" + RECIPE + ";>;", null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "maxInputSlots", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "bridgeCompatMethod", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "bridgeLookupDone", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));

        cn.methods.add(buildHandlerCtor());
        cn.methods.add(buildResolveMaxInputSlots());
        cn.methods.add(buildGetter("getContainerClass", "()L" + CLS + ";", "()L" + CLS + "<+L" + MENU + ";>;", "containerClass", "L" + CLS + ";"));
        cn.methods.add(buildGetter("getMenuType", "()L" + OPT + ";", "()L" + OPT + "<L" + MENU_TYPE + "<L" + MENU + ";>;>;", "menuType", "L" + OPT + ";"));
        cn.methods.add(buildGetter("getRecipeType", "()L" + I_TYPE + ";", "()L" + I_TYPE + "<L" + RECIPE + ";>;", "recipeType", "L" + I_TYPE + ";"));
        cn.methods.add(buildHasItemIngredient());
        cn.methods.add(buildFilterSlots());
        cn.methods.add(buildIsCompatibleScreen());
        cn.methods.add(buildTransferContext());
        cn.methods.add(buildTransferLegacy());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, true);
        return out;
    }

    private static MethodNode buildHandlerCtor() {
        String desc = "(L" + I_REG + ";L" + MENU_TYPE + ";L" + I_TYPE + ";I)V";
        MethodNode mn = new MethodNode(ACC_PUBLIC, "<init>", desc, null, null);
        InsnList il = mn.instructions;

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, OBJ, "<init>", "()V", false));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_REG, "getTransferHelper", "()L" + I_HELPER + ";", true));
        il.add(new FieldInsnNode(PUTFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode(Type.getObjectType(MENU)));
        il.add(new FieldInsnNode(PUTFIELD, HANDLER, "containerClass", "L" + CLS + ";"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, OPT, "ofNullable", "(L" + OBJ + ";)L" + OPT + ";", false));
        il.add(new FieldInsnNode(PUTFIELD, HANDLER, "menuType", "L" + OPT + ";"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(PUTFIELD, HANDLER, "recipeType", "L" + I_TYPE + ";"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new FieldInsnNode(PUTFIELD, HANDLER, "maxInputSlots", "I"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));
        il.add(new LdcInsnNode(Type.getObjectType(MENU)));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 8));
        il.add(new IntInsnNode(BIPUSH, 36));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HELPER, "createBasicRecipeTransferInfo",
                "(L" + CLS + ";L" + MENU_TYPE + ";L" + I_TYPE + ";IIII)L" + I_INFO + ";", true));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HELPER, "createUnregisteredRecipeTransferHandler",
                "(L" + I_INFO + ";)L" + I_HANDLER + ";", true));
        il.add(new FieldInsnNode(PUTFIELD, HANDLER, "delegate", "L" + I_HANDLER + ";"));

        il.add(new InsnNode(RETURN));
        return mn;
    }

    private static MethodNode buildResolveMaxInputSlots() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "resolveMaxInputSlots", "(L" + I_TYPE + ";)I", null, null);
        InsnList il = mn.instructions;
        LabelNode lTwo = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lTwo));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_TYPE, "getUid", "()L" + IDENTIFIER + ";", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lTwo));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "toString", "()L" + STR + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));

        Object[] cmpLocals = new Object[] { I_TYPE, IDENTIFIER, STR };
        for (int i = 0; i < SINGLE_INPUT_UIDS.length; i++) {
            boolean last = (i == SINGLE_INPUT_UIDS.length - 1);
            LabelNode lNext = last ? lTwo : new LabelNode();
            il.add(new LdcInsnNode(SINGLE_INPUT_UIDS[i]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            if (!last) {
                il.add(lNext);
                il.add(new FrameNode(F_FULL, cmpLocals.length, cmpLocals, 0, new Object[0]));
            }
        }

        il.add(lTwo);
        il.add(new FrameNode(F_FULL, 1, new Object[] { I_TYPE }, 0, new Object[0]));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(IRETURN));
        return mn;
    }

    private static MethodNode buildGetter(String name, String desc, String sig, String field, String fieldDesc) {
        MethodNode mn = new MethodNode(ACC_PUBLIC, name, desc, sig, null);
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, HANDLER, field, fieldDesc));
        mn.instructions.add(new InsnNode(ARETURN));
        return mn;
    }

    private static MethodNode buildHasItemIngredient() {
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "hasItemIngredient", "(L" + I_SLOT_VIEW + ";)Z", null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFalse = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lFalse));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_SLOT_VIEW, "getAllIngredientsList", "()L" + LIST + ";", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lFalse));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));

        Object[] loopLocals = new Object[] { I_SLOT_VIEW, LIST, INTEGER, INTEGER };
        il.add(lLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lFalse));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(CHECKCAST, I_TYPED_ING));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lNext));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_TYPED_ING, "castToItemStackType", "()L" + I_TYPED_ING + ";", true));
        il.add(new JumpInsnNode(IFNULL, lNext));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lFalse);
        il.add(new FrameNode(F_FULL, 1, new Object[] { I_SLOT_VIEW }, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return mn;
    }

    private static MethodNode buildFilterSlots() {
        MethodNode mn = new MethodNode(ACC_PRIVATE, "buildFilteredRecipeSlotsView",
                "(L" + I_SLOTS_VIEW + ";)L" + I_SLOTS_VIEW + ";", null, null);
        InsnList il = mn.instructions;

        LabelNode lNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lCheckEmpty = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();

        // if (recipeSlotsView == null) return null;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lNull));

        // List allInputs = recipeSlotsView.getSlotViews(RecipeIngredientRole.INPUT);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, ROLE, "INPUT", "L" + ROLE + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_SLOTS_VIEW, "getSlotViews", "(L" + ROLE + ";)L" + LIST + ";", true));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lNull));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lNull));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 3));

        // ArrayList itemInputs = new ArrayList(Math.min(n, this.maxInputSlots));
        il.add(new TypeInsnNode(NEW, ARRAY_LIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "maxInputSlots", "I"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 4));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        Object[] loopLocals = new Object[] { HANDLER, I_SLOTS_VIEW, LIST, INTEGER, ARRAY_LIST, INTEGER };
        Object[] slotLocals = new Object[] { HANDLER, I_SLOTS_VIEW, LIST, INTEGER, ARRAY_LIST, INTEGER, I_SLOT_VIEW };

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterLoop));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(CHECKCAST, I_SLOT_VIEW));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lNext));

        // List ings = slot.getAllIngredientsList();
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_SLOT_VIEW, "getAllIngredientsList", "()L" + LIST + ";", true));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lCheckEmpty));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lNonEmpty));

        // Empty slot: abort transfer if it is an unresolved item_in_* slot; otherwise skip (e.g. fluid slot)
        il.add(lCheckEmpty);
        il.add(new FrameNode(F_FULL, slotLocals.length, slotLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_SLOT_VIEW, "getSlotName", "()L" + OPT + ";", true));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lNext));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new LdcInsnNode("item_in_"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "startsWith", "(L" + STR + ";)Z", false));
        il.add(new JumpInsnNode(IFNE, lNull));
        il.add(new JumpInsnNode(GOTO, lNext));

        // Non-empty slot: keep only if it contains at least one ItemStack ingredient
        il.add(lNonEmpty);
        il.add(new FrameNode(F_FULL, slotLocals.length, slotLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, HANDLER, "hasItemIngredient", "(L" + I_SLOT_VIEW + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "maxInputSlots", "I"));
        il.add(new JumpInsnNode(IF_ICMPGT, lNull));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lAfterLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lNull));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HELPER, "createRecipeSlotsView", "(L" + LIST + ";)L" + I_SLOTS_VIEW + ";", true));
        il.add(new InsnNode(ARETURN));

        il.add(lNull);
        il.add(new FrameNode(F_FULL, 2, new Object[] { HANDLER, I_SLOTS_VIEW }, 0, new Object[0]));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        return mn;
    }

    private static MethodNode buildIsCompatibleScreen() {
        MethodNode mn = new MethodNode(ACC_PRIVATE, "isCompatibleScreen", "(L" + OBJ + ";)Z", null, null);
        InsnList il = mn.instructions;

        LabelNode lTrue = new LabelNode();
        LabelNode lTryLookupStart = new LabelNode();
        LabelNode lTryLookupEnd = new LabelNode();
        LabelNode lCatchLookup = new LabelNode();
        LabelNode lAfterLookup = new LabelNode();
        LabelNode lTryInvokeStart = new LabelNode();
        LabelNode lTryInvokeEnd = new LabelNode();
        LabelNode lCatchInvoke = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryLookupStart, lTryLookupEnd, lCatchLookup, THROWABLE));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryInvokeStart, lTryInvokeEnd, lCatchInvoke, THROWABLE));

        Object[] mLocals = new Object[] { HANDLER, OBJ, METHOD };

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lTrue));

        il.add(new FieldInsnNode(GETSTATIC, HANDLER, "bridgeCompatMethod", "L" + METHOD + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNONNULL, lAfterLookup));
        il.add(new FieldInsnNode(GETSTATIC, HANDLER, "bridgeLookupDone", "Z"));
        il.add(new JumpInsnNode(IFNE, lAfterLookup));

        il.add(lTryLookupStart);
        il.add(new LdcInsnNode("com.triptech.xenoflux.client.compat.XenoJeiClientBridge"));
        il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(L" + STR + ";)L" + CLS + ";", false));
        il.add(new LdcInsnNode(BRIDGE_COMPAT_METHOD));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, CLS));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType(OBJ)));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new LdcInsnNode(Type.getObjectType(OBJ)));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)L" + METHOD + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTSTATIC, HANDLER, "bridgeCompatMethod", "L" + METHOD + ";"));
        il.add(lTryLookupEnd);
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, HANDLER, "bridgeLookupDone", "Z"));
        il.add(new JumpInsnNode(GOTO, lAfterLookup));

        il.add(lCatchLookup);
        il.add(new FrameNode(F_FULL, mLocals.length, mLocals, 1, new Object[] { THROWABLE }));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, HANDLER, "bridgeLookupDone", "Z"));

        il.add(lAfterLookup);
        il.add(new FrameNode(F_FULL, mLocals.length, mLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lTrue));

        il.add(lTryInvokeStart);
        il.add(new FieldInsnNode(GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, OBJ));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "recipeType", "L" + I_TYPE + ";"));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJ + ";[L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BOOL, "equals", "(L" + OBJ + ";)Z", false));
        il.add(lTryInvokeEnd);
        il.add(new InsnNode(IRETURN));

        il.add(lCatchInvoke);
        il.add(new FrameNode(F_FULL, mLocals.length, mLocals, 1, new Object[] { THROWABLE }));
        il.add(new InsnNode(POP));

        il.add(lTrue);
        il.add(new FrameNode(F_FULL, 2, new Object[] { HANDLER, OBJ }, 0, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        return mn;
    }

    private static MethodNode buildTransferContext() {
        String desc = "(L" + I_CTX + ";Z)L" + I_ERR + ";";
        String sig = "(L" + I_CTX + "<L" + RECIPE + ";L" + MENU + ";>;Z)L" + I_ERR + ";";
        MethodNode mn = new MethodNode(ACC_PUBLIC, "transferRecipe", desc, sig, null);
        InsnList il = mn.instructions;
        LabelNode lInternal = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lInternal));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_CTX, "getContainer", "()L" + ABS_MENU + ";", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(INSTANCEOF, MENU));
        il.add(new JumpInsnNode(IFEQ, lInternal));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, ABS_MENU, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new JumpInsnNode(IFNULL, lInternal));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, ABS_MENU, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NON_NULL_LIST, "size", "()I", false));
        il.add(new IntInsnNode(BIPUSH, 44));
        il.add(new JumpInsnNode(IF_ICMPLT, lInternal));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESPECIAL, HANDLER, "isCompatibleScreen", "(L" + OBJ + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lInternal));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_CTX, "getRecipeSlots", "()L" + I_SLOTS_VIEW + ";", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, HANDLER, "buildFilteredRecipeSlotsView",
                "(L" + I_SLOTS_VIEW + ";)L" + I_SLOTS_VIEW + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lInternal));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "delegate", "L" + I_HANDLER + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "singletonList", "(L" + OBJ + ";)L" + LIST + ";", false));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HELPER, "transferRecipeWithInputAlternatives",
                "(L" + I_HANDLER + ";L" + I_CTX + ";L" + LIST + ";Z)L" + I_ERR + ";", true));
        il.add(new InsnNode(ARETURN));

        il.add(lInternal);
        il.add(new FrameNode(F_FULL, 3, new Object[] { HANDLER, I_CTX, INTEGER }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HELPER, "createInternalError", "()L" + I_ERR + ";", true));
        il.add(new InsnNode(ARETURN));
        return mn;
    }

    private static MethodNode buildTransferLegacy() {
        String desc = "(L" + ABS_MENU + ";L" + OBJ + ";L" + I_SLOTS_VIEW + ";L" + PLAYER + ";ZZ)L" + I_ERR + ";";
        MethodNode mn = new MethodNode(ACC_PUBLIC, "transferRecipe", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lInternal = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(INSTANCEOF, MENU));
        il.add(new JumpInsnNode(IFEQ, lInternal));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, ABS_MENU, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new JumpInsnNode(IFNULL, lInternal));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, ABS_MENU, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, NON_NULL_LIST, "size", "()I", false));
        il.add(new IntInsnNode(BIPUSH, 44));
        il.add(new JumpInsnNode(IF_ICMPLT, lInternal));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESPECIAL, HANDLER, "buildFilteredRecipeSlotsView",
                "(L" + I_SLOTS_VIEW + ";)L" + I_SLOTS_VIEW + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lInternal));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "delegate", "L" + I_HANDLER + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HANDLER, "transferRecipe", desc, true));
        il.add(new InsnNode(ARETURN));

        il.add(lInternal);
        il.add(new FrameNode(F_FULL, 7, new Object[] { HANDLER, ABS_MENU, OBJ, I_SLOTS_VIEW, PLAYER, INTEGER, INTEGER }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HANDLER, "transferHelper", "L" + I_HELPER + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_HELPER, "createInternalError", "()L" + I_ERR + ";", true));
        il.add(new InsnNode(ARETURN));
        return mn;
    }

    private static MethodNode buildBridgeCompatMethod() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, BRIDGE_COMPAT_METHOD, "(L" + OBJ + ";L" + OBJ + ";)Z", null, null);
        InsnList il = mn.instructions;

        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lHaveMethod = new LabelNode();
        LabelNode lCheckPrefix = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROWABLE));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lTrue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lTrue));

        il.add(new FieldInsnNode(GETSTATIC, BRIDGE, BRIDGE_TITLE_MAP, "L" + MAP + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lTrue));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lTrue));

        Object[] mapLocals = new Object[] { OBJ, OBJ, MAP };
        Object[] gmLocals = new Object[] { OBJ, OBJ, MAP, METHOD };

        il.add(lTryStart);
        il.add(new FieldInsnNode(GETSTATIC, BRIDGE, BRIDGE_GET_SCREEN, "L" + METHOD + ";"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNONNULL, lHaveMethod));
        il.add(new LdcInsnNode("mezz.jei.api.recipe.transfer.IRecipeTransferContext"));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "getClass", "()L" + CLS + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, CLS, "forName", "(L" + STR + ";ZLjava/lang/ClassLoader;)L" + CLS + ";", false));
        il.add(new LdcInsnNode("getScreen"));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, CLS));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)L" + METHOD + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(PUTSTATIC, BRIDGE, BRIDGE_GET_SCREEN, "L" + METHOD + ";"));

        il.add(lHaveMethod);
        il.add(new FrameNode(F_FULL, gmLocals.length, gmLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, OBJ));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJ + ";[L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(lTryEnd);

        // if (!(screenObj instanceof XenoMachineScreen)) return true;
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new TypeInsnNode(INSTANCEOF, SCREEN));
        il.add(new JumpInsnNode(IFEQ, lTrue));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new TypeInsnNode(CHECKCAST, SCREEN));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SCREEN, "getTitle", "()L" + COMPONENT + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, BRIDGE, "extractTitleKey", "(L" + COMPONENT + ";)L" + STR + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lTrue));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lTrue));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lCheckPrefix));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "equals", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(IRETURN));

        Object[] keyLocals = new Object[] { OBJ, OBJ, MAP, METHOD, OBJ, STR, OBJ };
        il.add(lCheckPrefix);
        il.add(new FrameNode(F_FULL, keyLocals.length, keyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new LdcInsnNode("block.xenoflux."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "startsWith", "(L" + STR + ";)Z", false));
        il.add(new JumpInsnNode(IFNE, lFalse));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new LdcInsnNode("container.xenoflux."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "startsWith", "(L" + STR + ";)Z", false));
        il.add(new JumpInsnNode(IFNE, lFalse));
        il.add(new JumpInsnNode(GOTO, lTrue));

        il.add(lCatch);
        il.add(new FrameNode(F_FULL, mapLocals.length, mapLocals, 1, new Object[] { THROWABLE }));
        il.add(new InsnNode(POP));

        il.add(lTrue);
        il.add(new FrameNode(F_FULL, 2, new Object[] { OBJ, OBJ }, 0, new Object[0]));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lFalse);
        il.add(new FrameNode(F_FULL, 2, new Object[] { OBJ, OBJ }, 0, new Object[0]));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return mn;
    }

    private static byte[] patchPlugin(byte[] raw, String mode) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String targetDesc = "(L" + I_REG + ";L" + MENU_TYPE + ";L" + I_TYPE + ";)V";
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("registerMachineTransfer".equals(m.name) && targetDesc.equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing registerMachineTransfer" + targetDesc + " in " + cn.name);
        }

        boolean hasMarker = hasField(cn, MARKER);
        boolean callsHandler = false;
        boolean callsOldBasic = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (HANDLER.equals(mi.owner) && "<init>".equals(mi.name)) {
                    callsHandler = true;
                } else if (I_REG.equals(mi.owner) && "addRecipeTransferHandler".equals(mi.name)
                        && mi.desc.endsWith("IIII)V")) {
                    callsOldBasic = true;
                }
            }
        }

        if (hasMarker && callsHandler && !callsOldBasic) {
            return null; // already patched
        }
        if ("--check".equals(mode)) {
            return new byte[0]; // signal pending
        }

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(NEW, HANDLER));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, HANDLER, "resolveMaxInputSlots", "(L" + I_TYPE + ";)I", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, HANDLER, "<init>",
                "(L" + I_REG + ";L" + MENU_TYPE + ";L" + I_TYPE + ";I)V", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, I_REG, "addRecipeTransferHandler",
                "(L" + I_HANDLER + ";L" + I_TYPE + ";)V", true));
        il.add(new InsnNode(RETURN));

        if (!hasMarker) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, true);
        return out;
    }

    private static byte[] patchBridge(byte[] raw, String mode) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String regDesc = "(L" + OBJ + ";L" + MAP + ";)V";
        MethodNode regMn = null;
        for (MethodNode m : cn.methods) {
            if ("registerGuiHandlers".equals(m.name) && regDesc.equals(m.desc)) {
                regMn = m;
                break;
            }
        }
        if (regMn == null) {
            throw new IllegalStateException("Missing registerGuiHandlers" + regDesc + " in " + cn.name);
        }

        boolean hasMarker = hasField(cn, MARKER);
        boolean hasCompatMethod = hasMethod(cn, BRIDGE_COMPAT_METHOD, "(L" + OBJ + ";L" + OBJ + ";)Z");
        boolean storesMap = false;
        for (AbstractInsnNode n = regMn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && BRIDGE.equals(fi.owner) && BRIDGE_TITLE_MAP.equals(fi.name)) {
                storesMap = true;
                break;
            }
        }

        if (hasMarker && hasCompatMethod && storesMap) {
            return null; // already patched
        }
        if ("--check".equals(mode)) {
            return new byte[0]; // signal pending
        }

        if (!hasField(cn, BRIDGE_TITLE_MAP)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, BRIDGE_TITLE_MAP, "L" + MAP + ";", null, null));
        }
        if (!hasField(cn, BRIDGE_GET_SCREEN)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, BRIDGE_GET_SCREEN, "L" + METHOD + ";", null, null));
        }

        if (!storesMap) {
            // Find the early-return guard (`if (reg == null || map == null || map.isEmpty()) return;`),
            // then insert `oalgo$titleToRecipeType = map;` right after its trailing label/frame before the next opcode.
            AbstractInsnNode firstRet = null;
            for (AbstractInsnNode n = regMn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == RETURN) {
                    firstRet = n;
                    break;
                }
            }
            if (firstRet == null) {
                throw new IllegalStateException("Expected early RETURN guard in XenoJeiClientBridge.registerGuiHandlers");
            }
            AbstractInsnNode insertBefore = firstRet.getNext();
            while (insertBefore != null && insertBefore.getOpcode() < 0) {
                insertBefore = insertBefore.getNext();
            }
            if (insertBefore == null) {
                throw new IllegalStateException("Expected instructions after early RETURN in XenoJeiClientBridge.registerGuiHandlers");
            }
            InsnList inject = new InsnList();
            inject.add(new VarInsnNode(ALOAD, 1));
            inject.add(new FieldInsnNode(PUTSTATIC, BRIDGE, BRIDGE_TITLE_MAP, "L" + MAP + ";"));
            regMn.instructions.insertBefore(insertBefore, inject);
        }

        if (!hasCompatMethod) {
            cn.methods.add(buildBridgeCompatMethod());
        }
        if (!hasMarker) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, false);
        return out;
    }

    private static boolean checkHandlerBytes(byte[] raw) {
        if (raw == null || raw.length == 0) return false;
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return HANDLER.equals(cn.name)
                && hasField(cn, MARKER)
                && hasMethod(cn, "resolveMaxInputSlots", "(L" + I_TYPE + ";)I")
                && hasMethod(cn, "transferRecipe", "(L" + I_CTX + ";Z)L" + I_ERR + ";");
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);

        if ("handler".equals(kind)) {
            byte[] existing = Files.exists(inPath) ? Files.readAllBytes(inPath) : null;
            if (checkHandlerBytes(existing)) {
                System.out.println("STATUS=OK");
                return;
            }
            if ("--check".equals(mode)) {
                System.out.println("STATUS=PENDING");
                return;
            }
            byte[] built = buildHandlerClass();
            Files.write(outPath, built);
            System.out.println("STATUS=PATCHED");
            return;
        }

        byte[] raw = Files.readAllBytes(inPath);
        byte[] result;
        if ("plugin".equals(kind)) {
            result = patchPlugin(raw, mode);
        } else if ("bridge".equals(kind)) {
            result = patchBridge(raw, mode);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if (result == null) {
            System.out.println("STATUS=OK");
        } else if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
        } else {
            Files.write(outPath, result);
            System.out.println("STATUS=PATCHED");
        }
    }
}
"""


def _is_jij_entry(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def resolve_jar(target: Path | None) -> Path:
    if target is None:
        return Path(TARGET_JAR)
    if target.is_file():
        return target
    if target.is_dir():
        return target / TARGET_JAR
    return target


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED or _is_jij_entry(zi.filename):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
                written.add(zi.filename)

            for entry in sorted(replacements):
                if entry in written:
                    continue
                out_zi = zipfile.ZipInfo(entry, date_time=FIXED_ZIP_TIME)
                out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, replacements[entry])

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_all(mode: str, jar_path: Path, asm_cp: str) -> tuple[bool, dict[str, bytes]]:
    javac, java = find_java_tools()
    replacements: dict[str, bytes] = {}
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="oalgo_xeno_jei_") as td:
        tmp = Path(td)
        src = tmp / "PatchXenoJeiTransfer.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (PLUGIN_ENTRY, BRIDGE_ENTRY):
                if req not in names:
                    raise FileNotFoundError(f"Missing {req} in {jar_path.name}")

            tasks = [
                ("handler", HANDLER_ENTRY, False),
                ("plugin", PLUGIN_ENTRY, True),
                ("bridge", BRIDGE_ENTRY, True),
            ]
            for kind, entry, required in tasks:
                in_cls = tmp / f"{kind}_in.class"
                out_cls = tmp / f"{kind}_out.class"
                if entry in names:
                    in_cls.write_bytes(zf.read(entry))
                elif required:
                    raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                run = subprocess.run(
                    [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchXenoJeiTransfer", kind, mode, str(in_cls), str(out_cls)],
                    capture_output=True,
                    text=True,
                )
                if run.returncode != 0:
                    raise RuntimeError(f"java failed for {kind}:\n{run.stdout}\n{run.stderr}")
                status = ""
                for line in run.stdout.splitlines():
                    if line.startswith("STATUS="):
                        status = line.split("=", 1)[1].strip()
                if status == "PENDING":
                    all_ok = False
                elif status == "PATCHED":
                    all_ok = False
                    replacements[entry] = out_cls.read_bytes()
                elif status != "OK":
                    raise RuntimeError(f"Unexpected status '{status}' for {kind}")
    return all_ok, replacements


def _run_self_test(asm_cp: str) -> int:
    """Synthetic idempotency, determinism, ZIP invariant, and live `-Xverify:all` runtime test."""
    javac, java = find_java_tools()

    common_stubs = {
        "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public final class Identifier {
    private final String id;
    public Identifier(String id) { this.id = id; }
    @Override public String toString() { return id; }
}
""",
        "net/minecraft/core/NonNullList.java": r"""
package net.minecraft.core;
import java.util.ArrayList;
public class NonNullList<E> extends ArrayList<E> {}
""",
        "net/minecraft/world/inventory/Slot.java": r"""
package net.minecraft.world.inventory;
public class Slot { public final int index; public Slot(int index) { this.index = index; } }
""",
        "net/minecraft/world/inventory/AbstractContainerMenu.java": r"""
package net.minecraft.world.inventory;
import net.minecraft.core.NonNullList;
public abstract class AbstractContainerMenu {
    public final NonNullList<Slot> slots = new NonNullList<>();
}
""",
        "net/minecraft/world/inventory/MenuType.java": r"""
package net.minecraft.world.inventory;
public class MenuType<T extends AbstractContainerMenu> {}
""",
        "net/minecraft/world/entity/player/Player.java": r"""
package net.minecraft.world.entity.player;
public class Player {}
""",
        "net/minecraft/network/chat/Component.java": r"""
package net.minecraft.network.chat;
public interface Component { String getKey(); }
""",
        "mezz/jei/api/recipe/RecipeIngredientRole.java": r"""
package mezz.jei.api.recipe;
public enum RecipeIngredientRole { INPUT, OUTPUT, CATALYST, RENDER_ONLY }
""",
        "mezz/jei/api/recipe/types/IRecipeType.java": r"""
package mezz.jei.api.recipe.types;
import net.minecraft.resources.Identifier;
public interface IRecipeType<T> { Identifier getUid(); }
""",
        "mezz/jei/api/ingredients/ITypedIngredient.java": r"""
package mezz.jei.api.ingredients;
public interface ITypedIngredient<T> { ITypedIngredient<?> castToItemStackType(); }
""",
        "mezz/jei/api/gui/ingredient/IRecipeSlotView.java": r"""
package mezz.jei.api.gui.ingredient;
import java.util.*;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.recipe.RecipeIngredientRole;
public interface IRecipeSlotView {
    List<ITypedIngredient<?>> getAllIngredientsList();
    RecipeIngredientRole getRole();
    Optional<String> getSlotName();
}
""",
        "mezz/jei/api/gui/ingredient/IRecipeSlotsView.java": r"""
package mezz.jei.api.gui.ingredient;
import java.util.*;
import mezz.jei.api.recipe.RecipeIngredientRole;
public interface IRecipeSlotsView {
    List<IRecipeSlotView> getSlotViews();
    default List<IRecipeSlotView> getSlotViews(RecipeIngredientRole role) {
        List<IRecipeSlotView> out = new ArrayList<>();
        for (IRecipeSlotView v : getSlotViews()) {
            if (v.getRole() == role) out.add(v);
        }
        return out;
    }
}
""",
        "mezz/jei/api/recipe/transfer/IRecipeTransferError.java": r"""
package mezz.jei.api.recipe.transfer;
public interface IRecipeTransferError {
    enum Type { INTERNAL, USER_FACING, COSMETIC }
    Type getType();
}
""",
        "mezz/jei/api/recipe/transfer/IRecipeTransferInfo.java": r"""
package mezz.jei.api.recipe.transfer;
public interface IRecipeTransferInfo<C, R> { int getRecipeSlotCount(); }
""",
        "mezz/jei/api/recipe/transfer/IRecipeTransferContext.java": r"""
package mezz.jei.api.recipe.transfer;
import mezz.jei.api.gui.ingredient.IRecipeSlotsView;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
public interface IRecipeTransferContext<R, C extends AbstractContainerMenu> {
    R getRecipe();
    C getContainer();
    Object getScreen();
    IRecipeSlotsView getRecipeSlots();
    Player getPlayer();
    boolean isMaxTransfer();
}
""",
        "mezz/jei/api/recipe/transfer/IRecipeTransferHandler.java": r"""
package mezz.jei.api.recipe.transfer;
import java.util.Optional;
import mezz.jei.api.gui.ingredient.IRecipeSlotsView;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.*;
public interface IRecipeTransferHandler<C extends AbstractContainerMenu, R> {
    Class<? extends C> getContainerClass();
    Optional<MenuType<C>> getMenuType();
    IRecipeType<R> getRecipeType();
    default IRecipeTransferError transferRecipe(C container, R recipe, IRecipeSlotsView slots, Player player, boolean max, boolean doTransfer) {
        throw new UnsupportedOperationException();
    }
    default IRecipeTransferError transferRecipe(IRecipeTransferContext<R, C> ctx, boolean doTransfer) {
        return transferRecipe(ctx.getContainer(), ctx.getRecipe(), ctx.getRecipeSlots(), ctx.getPlayer(), ctx.isMaxTransfer(), doTransfer);
    }
}
""",
        "mezz/jei/api/recipe/transfer/IRecipeTransferHandlerHelper.java": r"""
package mezz.jei.api.recipe.transfer;
import java.util.List;
import mezz.jei.api.gui.ingredient.*;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.world.inventory.*;
public interface IRecipeTransferHandlerHelper {
    IRecipeTransferError createInternalError();
    <C extends AbstractContainerMenu, R> IRecipeTransferInfo<C, R> createBasicRecipeTransferInfo(
        Class<? extends C> containerClass, MenuType<C> menuType, IRecipeType<R> recipeType,
        int recipeSlotStart, int recipeSlotCount, int inventorySlotStart, int inventorySlotCount);
    <C extends AbstractContainerMenu, R> IRecipeTransferHandler<C, R> createUnregisteredRecipeTransferHandler(
        IRecipeTransferInfo<C, R> info);
    <C extends AbstractContainerMenu, R> IRecipeTransferError transferRecipeWithInputAlternatives(
        IRecipeTransferHandler<C, R> handler, IRecipeTransferContext<R, C> ctx,
        List<IRecipeSlotsView> inputAlternatives, boolean doTransfer);
    IRecipeSlotsView createRecipeSlotsView(List<IRecipeSlotView> slotViews);
}
""",
        "mezz/jei/api/registration/IRecipeTransferRegistration.java": r"""
package mezz.jei.api.registration;
import mezz.jei.api.recipe.transfer.*;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.world.inventory.*;
public interface IRecipeTransferRegistration {
    IRecipeTransferHandlerHelper getTransferHelper();
    <C extends AbstractContainerMenu, R> void addRecipeTransferHandler(
        Class<? extends C> containerClass, MenuType<C> menuType, IRecipeType<R> recipeType,
        int recipeSlotStart, int recipeSlotCount, int inventorySlotStart, int inventorySlotCount);
    <C extends AbstractContainerMenu, R> void addRecipeTransferHandler(
        IRecipeTransferHandler<C, R> handler, IRecipeType<R> recipeType);
}
""",
        "com/triptech/xenoflux/machine/gui/XenoMachineMenu.java": r"""
package com.triptech.xenoflux.machine.gui;
import net.minecraft.world.inventory.*;
public class XenoMachineMenu extends AbstractContainerMenu {
    public XenoMachineMenu(int slotCount) {
        for (int i = 0; i < slotCount; i++) this.slots.add(new Slot(i));
    }
}
""",
        "com/triptech/xenoflux/compat/jei/AlloyAndThermalJeiCategories.java": r"""
package com.triptech.xenoflux.compat.jei;
public final class AlloyAndThermalJeiCategories {
    public static final class XenoJeiRecipe {}
}
""",
        "com/triptech/xenoflux/compat/jei/XenoJeiPlugin.java": r"""
package com.triptech.xenoflux.compat.jei;
import com.triptech.xenoflux.machine.gui.XenoMachineMenu;
import mezz.jei.api.recipe.types.IRecipeType;
import mezz.jei.api.registration.IRecipeTransferRegistration;
import net.minecraft.world.inventory.MenuType;
public final class XenoJeiPlugin {
    private static void registerMachineTransfer(
            IRecipeTransferRegistration reg,
            MenuType<XenoMachineMenu> menuType,
            IRecipeType<AlloyAndThermalJeiCategories.XenoJeiRecipe> recipeType) {
        reg.addRecipeTransferHandler(XenoMachineMenu.class, menuType, recipeType, 0, 2, 8, 36);
    }
    public static void invokeForTest(
            IRecipeTransferRegistration reg,
            MenuType<XenoMachineMenu> menuType,
            IRecipeType<AlloyAndThermalJeiCategories.XenoJeiRecipe> recipeType) {
        registerMachineTransfer(reg, menuType, recipeType);
    }
}
""",
    }

    client_stubs = {
        "com/triptech/xenoflux/client/gui/XenoMachineScreen.java": r"""
package com.triptech.xenoflux.client.gui;
import net.minecraft.network.chat.Component;
public class XenoMachineScreen {
    private final Component title;
    public XenoMachineScreen(String key) { this.title = () -> key; }
    public Component getTitle() { return title; }
}
""",
        "com/triptech/xenoflux/client/compat/XenoJeiClientBridge.java": r"""
package com.triptech.xenoflux.client.compat;
import java.util.Map;
import net.minecraft.network.chat.Component;
public final class XenoJeiClientBridge {
    public static void registerGuiHandlers(Object registration, Map<String, Object> titleToRecipeType) {
        if (registration == null || titleToRecipeType == null || titleToRecipeType.isEmpty()) {
            return;
        }
        titleToRecipeType.size();
    }
    private static String extractTitleKey(Component title) {
        return title == null ? "" : title.getKey();
    }
}
""",
    }

    server_probe = r"""
import com.triptech.xenoflux.compat.jei.*;
import com.triptech.xenoflux.machine.gui.XenoMachineMenu;
import mezz.jei.api.gui.ingredient.*;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.recipe.RecipeIngredientRole;
import mezz.jei.api.recipe.transfer.*;
import mezz.jei.api.recipe.types.IRecipeType;
import mezz.jei.api.registration.IRecipeTransferRegistration;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.*;
import java.util.*;

public class ServerSafetyProbe {
    static final IRecipeTransferError INTERNAL = () -> IRecipeTransferError.Type.INTERNAL;
    static final List<Integer> LAST_DELEGATE_INPUTS = new ArrayList<>();
    static final List<Integer> REGISTERED_MAX_SLOTS = new ArrayList<>();

    static IRecipeSlotView itemSlot(String name) {
        ITypedIngredient<Object> ing = new ITypedIngredient<>() {
            @Override public ITypedIngredient<?> castToItemStackType() { return this; }
        };
        return new IRecipeSlotView() {
            @Override public List<ITypedIngredient<?>> getAllIngredientsList() { return List.of(ing); }
            @Override public RecipeIngredientRole getRole() { return RecipeIngredientRole.INPUT; }
            @Override public Optional<String> getSlotName() { return Optional.of(name); }
        };
    }

    static IRecipeSlotView fluidSlot(String name) {
        ITypedIngredient<Object> ing = () -> null;
        return new IRecipeSlotView() {
            @Override public List<ITypedIngredient<?>> getAllIngredientsList() { return List.of(ing); }
            @Override public RecipeIngredientRole getRole() { return RecipeIngredientRole.INPUT; }
            @Override public Optional<String> getSlotName() { return Optional.of(name); }
        };
    }

    static IRecipeSlotView emptySlot(String name) {
        return new IRecipeSlotView() {
            @Override public List<ITypedIngredient<?>> getAllIngredientsList() { return List.of(); }
            @Override public RecipeIngredientRole getRole() { return RecipeIngredientRole.INPUT; }
            @Override public Optional<String> getSlotName() { return Optional.of(name); }
        };
    }

    static IRecipeSlotsView viewOf(IRecipeSlotView... slots) {
        List<IRecipeSlotView> list = Arrays.asList(slots);
        return () -> list;
    }

    static IRecipeTransferContext<AlloyAndThermalJeiCategories.XenoJeiRecipe, XenoMachineMenu> ctx(
            XenoMachineMenu menu, Object screen, IRecipeSlotsView slots) {
        return new IRecipeTransferContext<>() {
            @Override public AlloyAndThermalJeiCategories.XenoJeiRecipe getRecipe() { return new AlloyAndThermalJeiCategories.XenoJeiRecipe(); }
            @Override public XenoMachineMenu getContainer() { return menu; }
            @Override public Object getScreen() { return screen; }
            @Override public IRecipeSlotsView getRecipeSlots() { return slots; }
            @Override public Player getPlayer() { return new Player(); }
            @Override public boolean isMaxTransfer() { return false; }
        };
    }

    public static void main(String[] args) throws Exception {
        boolean clientMode = args.length > 0 && "client".equals(args[0]);
        Map<String, IRecipeTransferHandler<XenoMachineMenu, AlloyAndThermalJeiCategories.XenoJeiRecipe>> handlers = new HashMap<>();

        IRecipeTransferHandlerHelper helper = new IRecipeTransferHandlerHelper() {
            @Override public IRecipeTransferError createInternalError() { return INTERNAL; }
            @Override
            public <C extends AbstractContainerMenu, R> IRecipeTransferInfo<C, R> createBasicRecipeTransferInfo(
                    Class<? extends C> c, MenuType<C> m, IRecipeType<R> rt, int rs, int rc, int is, int ic) {
                if (rs != 0 || is != 8 || ic != 36) throw new AssertionError("Bad slot offsets");
                REGISTERED_MAX_SLOTS.add(rc);
                return () -> rc;
            }
            @Override
            public <C extends AbstractContainerMenu, R> IRecipeTransferHandler<C, R> createUnregisteredRecipeTransferHandler(
                    IRecipeTransferInfo<C, R> info) {
                int maxSlots = info.getRecipeSlotCount();
                return new IRecipeTransferHandler<>() {
                    @Override public Class<? extends C> getContainerClass() { return null; }
                    @Override public Optional<MenuType<C>> getMenuType() { return Optional.empty(); }
                    @Override public IRecipeType<R> getRecipeType() { return null; }
                    @Override public IRecipeTransferError transferRecipe(IRecipeTransferContext<R, C> c, boolean doTransfer) {
                        List<IRecipeSlotView> ins = c.getRecipeSlots().getSlotViews(RecipeIngredientRole.INPUT);
                        if (ins.size() > maxSlots) {
                            throw new AssertionError("BasicRecipeTransferInfo overflow: " + ins.size() + " > " + maxSlots);
                        }
                        for (IRecipeSlotView sv : ins) {
                            if (sv.getAllIngredientsList().isEmpty() || sv.getAllIngredientsList().get(0).castToItemStackType() == null) {
                                throw new AssertionError("Non-item slot leaked to BasicRecipeTransferHandler: " + sv.getSlotName());
                            }
                        }
                        LAST_DELEGATE_INPUTS.add(ins.size());
                        return null;
                    }
                    @Override public IRecipeTransferError transferRecipe(C container, R recipe, IRecipeSlotsView slots, Player p, boolean max, boolean doT) {
                        List<IRecipeSlotView> ins = slots.getSlotViews(RecipeIngredientRole.INPUT);
                        if (ins.size() > maxSlots) throw new AssertionError("Legacy overflow");
                        LAST_DELEGATE_INPUTS.add(ins.size());
                        return null;
                    }
                };
            }
            @Override
            public <C extends AbstractContainerMenu, R> IRecipeTransferError transferRecipeWithInputAlternatives(
                    IRecipeTransferHandler<C, R> h, IRecipeTransferContext<R, C> c, List<IRecipeSlotsView> alts, boolean doT) {
                IRecipeSlotsView alt = alts.get(0);
                IRecipeTransferContext<R, C> copy = new IRecipeTransferContext<>() {
                    @Override public R getRecipe() { return c.getRecipe(); }
                    @Override public C getContainer() { return c.getContainer(); }
                    @Override public Object getScreen() { return c.getScreen(); }
                    @Override public IRecipeSlotsView getRecipeSlots() { return alt; }
                    @Override public Player getPlayer() { return c.getPlayer(); }
                    @Override public boolean isMaxTransfer() { return c.isMaxTransfer(); }
                };
                return h.transferRecipe(copy, doT);
            }
            @Override public IRecipeSlotsView createRecipeSlotsView(List<IRecipeSlotView> slotViews) {
                return () -> slotViews;
            }
        };

        IRecipeTransferRegistration reg = new IRecipeTransferRegistration() {
            @Override public IRecipeTransferHandlerHelper getTransferHelper() { return helper; }
            @Override public <C extends AbstractContainerMenu, R> void addRecipeTransferHandler(
                    Class<? extends C> c, MenuType<C> m, IRecipeType<R> rt, int rs, int rc, int is, int ic) {
                throw new AssertionError("Raw BasicRecipeTransferInfo registration should not be called!");
            }
            @SuppressWarnings("unchecked")
            @Override public <C extends AbstractContainerMenu, R> void addRecipeTransferHandler(
                    IRecipeTransferHandler<C, R> h, IRecipeType<R> rt) {
                handlers.put(rt.getUid().toString(), (IRecipeTransferHandler<XenoMachineMenu, AlloyAndThermalJeiCategories.XenoJeiRecipe>) h);
            }
        };

        IRecipeType<AlloyAndThermalJeiCategories.XenoJeiRecipe> crucible = () -> new Identifier("xenoflux:basalt_crucible");
        IRecipeType<AlloyAndThermalJeiCategories.XenoJeiRecipe> pyroDome = () -> new Identifier("xenoflux:phytogenic_pyro_dome");
        IRecipeType<AlloyAndThermalJeiCategories.XenoJeiRecipe> foundry = () -> new Identifier("xenoflux:alloy_foundry");
        MenuType<XenoMachineMenu> menuType = new MenuType<>();

        XenoJeiPlugin.invokeForTest(reg, menuType, crucible);
        XenoJeiPlugin.invokeForTest(reg, menuType, pyroDome);
        XenoJeiPlugin.invokeForTest(reg, menuType, foundry);
        if (!REGISTERED_MAX_SLOTS.equals(List.of(1, 1, 2))) {
            throw new AssertionError("Expected max slots [1, 1, 2], got " + REGISTERED_MAX_SLOTS);
        }

        XenoMachineMenu okMenu = new XenoMachineMenu(44);
        XenoMachineMenu shortMenu = new XenoMachineMenu(8);
        var hCrucible = handlers.get("xenoflux:basalt_crucible");
        var hPyro = handlers.get("xenoflux:phytogenic_pyro_dome");
        var hFoundry = handlers.get("xenoflux:alloy_foundry");

        // 1. 2 items + 1 fluid (the 5,598x error case!) -> passes with 2 item slots
        LAST_DELEGATE_INPUTS.clear();
        if (hFoundry.transferRecipe(ctx(okMenu, null, viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"), fluidSlot("fluid_in_0"))), false) != null)
            throw new AssertionError("2 items + 1 fluid should succeed");
        if (!LAST_DELEGATE_INPUTS.equals(List.of(2))) throw new AssertionError("Expected 2 delegated slots");

        // 2. 1 item + 1 fluid -> passes with 1 item slot (fluid excluded!)
        LAST_DELEGATE_INPUTS.clear();
        if (hFoundry.transferRecipe(ctx(okMenu, null, viewOf(itemSlot("item_in_0"), fluidSlot("fluid_in_0"))), true) != null)
            throw new AssertionError("1 item + 1 fluid should succeed");
        if (!LAST_DELEGATE_INPUTS.equals(List.of(1))) throw new AssertionError("Expected 1 delegated slot");

        // 3. 1 item + 3 fluids on 1-slot Pyro-Dome -> passes with 1 item slot
        LAST_DELEGATE_INPUTS.clear();
        if (hPyro.transferRecipe(ctx(okMenu, null, viewOf(itemSlot("item_in_0"), fluidSlot("fluid_in_0"), fluidSlot("fluid_in_1"), fluidSlot("fluid_in_2"))), false) != null)
            throw new AssertionError("Pyro-Dome 1 item + 3 fluids should succeed");
        if (!LAST_DELEGATE_INPUTS.equals(List.of(1))) throw new AssertionError("Expected 1 delegated slot");

        // 4. 2 items + 2 fluids on 2-slot machine -> passes with 2 item slots
        LAST_DELEGATE_INPUTS.clear();
        if (hFoundry.transferRecipe(ctx(okMenu, null, viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"), fluidSlot("fluid_in_0"), fluidSlot("fluid_in_1"))), false) != null)
            throw new AssertionError("2 items + 2 fluids should succeed");
        if (!LAST_DELEGATE_INPUTS.equals(List.of(2))) throw new AssertionError("Expected 2 delegated slots");

        // 5. 3 items -> INTERNAL error (never overflows delegate!)
        LAST_DELEGATE_INPUTS.clear();
        if (hFoundry.transferRecipe(ctx(okMenu, null, viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"), itemSlot("item_in_2"))), false) != INTERNAL)
            throw new AssertionError("3 items should return INTERNAL");
        if (!LAST_DELEGATE_INPUTS.isEmpty()) throw new AssertionError("Delegate must not be called for 3 items");

        // 6. 2 items on 1-slot Basalt Crucible -> INTERNAL error (slot 1 is fuel!)
        if (hCrucible.transferRecipe(ctx(okMenu, null, viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"))), false) != INTERNAL)
            throw new AssertionError("2 items on 1-slot crucible should return INTERNAL");

        // 7. Fluid-only (0 items + 2 fluids) -> INTERNAL error
        if (hFoundry.transferRecipe(ctx(okMenu, null, viewOf(fluidSlot("fluid_in_0"), fluidSlot("fluid_in_1"))), false) != INTERNAL)
            throw new AssertionError("Fluid-only should return INTERNAL");

        // 8. Unresolved empty item_in_0 -> INTERNAL error
        if (hFoundry.transferRecipe(ctx(okMenu, null, viewOf(emptySlot("item_in_0"), itemSlot("item_in_1"))), false) != INTERNAL)
            throw new AssertionError("Unresolved empty item_in_0 should return INTERNAL");

        // 9. Short container (<44 slots) -> INTERNAL error
        if (hFoundry.transferRecipe(ctx(shortMenu, null, viewOf(itemSlot("item_in_0"))), false) != INTERNAL)
            throw new AssertionError("Short menu should return INTERNAL");

        // 10. Legacy 6-arg overload -> also filters fluids cleanly
        LAST_DELEGATE_INPUTS.clear();
        if (hFoundry.transferRecipe(okMenu, new AlloyAndThermalJeiCategories.XenoJeiRecipe(),
                viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"), fluidSlot("fluid_in_0")),
                new Player(), false, true) != null)
            throw new AssertionError("Legacy 6-arg 2 items + 1 fluid should succeed");
        if (!LAST_DELEGATE_INPUTS.equals(List.of(2))) throw new AssertionError("Legacy expected 2 slots");

        // 11. Client machine-title matching test via XenoJeiClientBridge
        if (clientMode) {
            Class<?> bridgeCls = Class.forName("com.triptech.xenoflux.client.compat.XenoJeiClientBridge");
            Class<?> screenCls = Class.forName("com.triptech.xenoflux.client.gui.XenoMachineScreen");
            Map<String, Object> titleMap = Map.of(
                "block.xenoflux.alloy_foundry", foundry,
                "container.xenoflux.basalt_crucible", crucible
            );
            bridgeCls.getMethod("registerGuiHandlers", Object.class, Map.class).invoke(null, new Object(), titleMap);

            Object foundryScreen = screenCls.getConstructor(String.class).newInstance("block.xenoflux.alloy_foundry");
            Object crucibleScreen = screenCls.getConstructor(String.class).newInstance("container.xenoflux.basalt_crucible");
            Object harvesterScreen = screenCls.getConstructor(String.class).newInstance("block.xenoflux.auto_pyro_harvester");
            Object renamedScreen = screenCls.getConstructor(String.class).newInstance("");

            if (hFoundry.transferRecipe(ctx(okMenu, foundryScreen, viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"), fluidSlot("fluid_in_0"))), false) != null)
                throw new AssertionError("Matching Alloy Foundry screen should succeed");
            if (hFoundry.transferRecipe(ctx(okMenu, crucibleScreen, viewOf(itemSlot("item_in_0"), itemSlot("item_in_1"), fluidSlot("fluid_in_0"))), false) != INTERNAL)
                throw new AssertionError("Mismatched Basalt Crucible screen should return INTERNAL for Alloy Foundry recipe");
            if (hFoundry.transferRecipe(ctx(okMenu, harvesterScreen, viewOf(itemSlot("item_in_0"))), false) != INTERNAL)
                throw new AssertionError("Utility machine screen (auto_pyro_harvester) should return INTERNAL");
            if (hFoundry.transferRecipe(ctx(okMenu, renamedScreen, viewOf(itemSlot("item_in_0"), fluidSlot("fluid_in_0"))), false) != null)
                throw new AssertionError("Anvil-renamed machine screen should still allow transfer");
            if (hCrucible.transferRecipe(ctx(okMenu, crucibleScreen, viewOf(itemSlot("item_in_0"))), false) != null)
                throw new AssertionError("Matching Basalt Crucible screen with 1 item should succeed");
        }

        System.out.println("PROBE_PASS mode=" + (clientMode ? "client" : "server"));
    }
}
"""

    with tempfile.TemporaryDirectory(prefix="oalgo_xeno_jei_st_") as td:
        tdir = Path(td)
        common_src = tdir / "common_src"
        client_src = tdir / "client_src"
        common_out = tdir / "common_out"
        client_out = tdir / "client_out"
        probe_dir = tdir / "probe"
        for d in (common_src, client_src, common_out, client_out, probe_dir):
            d.mkdir(parents=True, exist_ok=True)

        common_files = []
        for rel, code in common_stubs.items():
            fp = common_src / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(code, encoding="utf-8")
            common_files.append(str(fp))

        client_files = []
        for rel, code in client_stubs.items():
            fp = client_src / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(code, encoding="utf-8")
            client_files.append(str(fp))

        c1 = subprocess.run([javac, "-d", str(common_out), *common_files], capture_output=True, text=True)
        if c1.returncode != 0:
            raise RuntimeError(f"self-test common javac failed:\n{c1.stdout}\n{c1.stderr}")
        c2 = subprocess.run([javac, "-cp", str(common_out), "-d", str(client_out), *client_files], capture_output=True, text=True)
        if c2.returncode != 0:
            raise RuntimeError(f"self-test client javac failed:\n{c2.stdout}\n{c2.stderr}")

        def make_jar(path: Path) -> None:
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for root in (common_out, client_out):
                    for cls_file in sorted(root.rglob("*.class")):
                        rel = cls_file.relative_to(root).as_posix()
                        zi = zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zf.writestr(zi, cls_file.read_bytes())
                sig = zipfile.ZipInfo("META-INF/TEST.SF", date_time=FIXED_ZIP_TIME)
                zf.writestr(sig, b"Signature-Version: 1.0\n")
                jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=FIXED_ZIP_TIME)
                jij.compress_type = zipfile.ZIP_STORED
                zf.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)

        j1 = tdir / "a.jar"
        j2 = tdir / "b.jar"
        make_jar(j1)
        make_jar(j2)

        ok_before, _ = run_all("--check", j1, asm_cp)
        assert not ok_before, "Expected --check to be PENDING before apply"

        _, repl1 = run_all("--apply", j1, asm_cp)
        assert len(repl1) == 3, f"Expected 3 patched/added classes, got {len(repl1)}"
        rewrite_jar(j1, repl1)

        ok_after, _ = run_all("--check", j1, asm_cp)
        assert ok_after, "Expected --check to be OK after apply"

        h1 = hashlib.sha256(j1.read_bytes()).hexdigest()
        ok_idem, repl_idem = run_all("--apply", j1, asm_cp)
        assert ok_idem and not repl_idem, "Second --apply must be idempotent no-op"
        assert hashlib.sha256(j1.read_bytes()).hexdigest() == h1, "SHA-256 drifted on second --apply"

        _, repl2 = run_all("--apply", j2, asm_cp)
        rewrite_jar(j2, repl2)
        h2 = hashlib.sha256(j2.read_bytes()).hexdigest()
        assert h1 == h2, "Patcher is not deterministic across identical JARs"

        with zipfile.ZipFile(j1, "r") as zf:
            names = set(zf.namelist())
            assert "META-INF/TEST.SF" not in names, "Signature was not stripped"
            assert HANDLER_ENTRY in names, "Missing generated handler class"
            assert zf.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED, "JiJ lost ZIP_STORED"

        # Extract common-only classes (no client classes!) to verify dedicated-server `-Xverify:all` safety
        srv_cp = tdir / "srv_cp"
        cli_cp = tdir / "cli_cp"
        srv_cp.mkdir()
        cli_cp.mkdir()
        with zipfile.ZipFile(j1, "r") as zf:
            for name in zf.namelist():
                if not name.endswith(".class"):
                    continue
                raw = zf.read(name)
                dest_cli = cli_cp / name
                dest_cli.parent.mkdir(parents=True, exist_ok=True)
                dest_cli.write_bytes(raw)
                if "/client/" not in name:
                    dest_srv = srv_cp / name
                    dest_srv.parent.mkdir(parents=True, exist_ok=True)
                    dest_srv.write_bytes(raw)

        probe_src = probe_dir / "ServerSafetyProbe.java"
        probe_src.write_text(server_probe, encoding="utf-8")
        cp = subprocess.run([javac, "-cp", str(srv_cp), "-d", str(probe_dir), str(probe_src)], capture_output=True, text=True)
        if cp.returncode != 0:
            raise RuntimeError(f"self-test probe javac failed:\n{cp.stdout}\n{cp.stderr}")

        # 1) Dedicated-server mode (zero client classes on classpath, `-Xverify:all`)
        r_srv = subprocess.run(
            [java, "-Xverify:all", "-cp", f"{probe_dir}{os.pathsep}{srv_cp}", "ServerSafetyProbe", "server"],
            capture_output=True,
            text=True,
        )
        if r_srv.returncode != 0 or "PROBE_PASS mode=server" not in r_srv.stdout:
            raise RuntimeError(f"Dedicated-server -Xverify:all probe failed:\n{r_srv.stdout}\n{r_srv.stderr}")

        # 2) Client mode (full bridge + screen matching, `-Xverify:all`)
        r_cli = subprocess.run(
            [java, "-Xverify:all", "-cp", f"{probe_dir}{os.pathsep}{cli_cp}", "ServerSafetyProbe", "client"],
            capture_output=True,
            text=True,
        )
        if r_cli.returncode != 0 or "PROBE_PASS mode=client" not in r_cli.stdout:
            raise RuntimeError(f"Client -Xverify:all probe failed:\n{r_cli.stdout}\n{r_cli.stderr}")

    print("SELF_TEST_PASS IDEM=True DET=True SERVER_XVERIFY=True CLIENT_XVERIFY=True")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fix XenoFlux + JEI recipe transfer slot mismatch for XenoMachineMenu")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check whether patch is applied (0=OK, 1=PENDING)")
    group.add_argument("--apply", action="store_true", help="Apply patch idempotently")
    group.add_argument("--self-test", action="store_true", help="Run synthetic + -Xverify:all runtime self-test")
    parser.add_argument("target", nargs="?", type=Path, default=None, help="Target JAR or mods directory")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    args = parser.parse_args(argv)

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            return _run_self_test(asm_cp)

        jar_path = resolve_jar(args.target)
        if not jar_path.is_file():
            print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
            return 2

        mode = "--check" if args.check else "--apply"
        all_ok, replacements = run_all(mode, jar_path, asm_cp)
        if args.check:
            print("CHECK=OK" if all_ok else "CHECK=PENDING")
            return 0 if all_ok else 1
        if replacements:
            rewrite_jar(jar_path, replacements)
            print(f"APPLIED {len(replacements)} classes to {jar_path.name}")
        else:
            print(f"ALREADY_APPLIED {jar_path.name}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
