#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Tom's Simple Storage (2.13.0) + JEI (32.4.0.8)
inside Storage-Addons-Suite-26.4.jar (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Fixes two bugs in Storage-Addons-Suite-26.4.jar (client-only; server classes untouched):
  1. Missing JEI plugin (`com/tom/storagemod/jei/*`) + disabled storage-slot hover:
     Tom's Simple Storage 2.13.0 (MIT License) shipped with `exclude "com/tom/storagemod/jei/**"`
     active and `fakeSlotUnderMouse` commented out in `AbstractStorageTerminalScreen.getHoveredSlot()`
     (upstream restored the plugin in 2.13.1 for MC 26.4.1, commit 4ca318c).
     This patcher generates the MIT-equivalent JEI plugin classes (`JEIHandler` with `@JeiPlugin`,
     `JeiGhostIngredientHandler`, `CraftingTerminalTransferHandler`, and named inner helper classes
     with zero lambdas/BSM) and patches `AbstractStorageTerminalScreen.getHoveredSlot()` using a
     lazy-initialized `OalgoFakeSlot` + `SlotWidget` (guarding `this.minecraft != null` to avoid the
     upstream 2.13.1 constructor NPE when `SlotWidget.<init>` reads `minecraft.font`).
  2. Clean-room durability / DataComponents JEI recipe transfer preview fix:
     In `CraftingTerminalTransferHandler.transferRecipe(...)`, instead of checking only exact
     `StoredItemStack` equality (which flags damaged tools/armor as falsely missing even though
     server-side `TerminalCraftingFiller.placeRecipe()` accepts them), match candidates 1:1 with
     `TerminalCraftingFiller`:
       - Skip `ItemStack`s with `DataComponents.CUSTOM_NAME`.
       - Accept exact `StoredItemStack` (`isSameItemSameComponents`) matches.
       - Accept any non-custom-named variant when the required stack has an empty `DataComponentPatch`.
       - For damageable items with non-empty patches, check `recipe.placementInfo().ingredients()`
         so both required and candidate stacks satisfy the same `Ingredient`.
     Non-damageable items with custom DataComponents still require an exact match.

ASM & JAR invariants enforced:
  - Generated classes use `ClassWriter(ClassWriter.COMPUTE_MAXS)` with explicit StackMapTable frames
    (major version 65 / Java 21, <= 69) — zero binary blobs, zero MC/JEI jars required at apply time.
  - Patched `AbstractStorageTerminalScreen.class` uses `ClassReader(bytes)` -> `ClassNode`
    (`accept(cn, 0)`) and `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` with explicit frames.
  - Every generated and patched class is verified by `CheckClassAdapter` + `BasicVerifier`
    (with no duplicate `(name, desc)` members and `major <= 69`).
  - Strips `META-INF/*.{SF,RSA,DSA,EC}` signatures, preserves `ZIP_STORED` on directories,
    `META-INF/jarjar/*.jar`, and pre-existing stored entries, writes atomically, and verifies
    ZIP integrity (`testzip() is None`, zero duplicate entries).
  - Idempotent `--apply` (exit 0) and read-only `--check` (exit 0 = applied, 1 = pending, 2 = error).

Usage:
  py -3.14 port/tools/patch_toms_storage_jei_nbt_26_4.py --check <jar-or-dir> [<jar-or-dir> ...]
  py -3.14 port/tools/patch_toms_storage_jei_nbt_26_4.py --apply <jar-or-dir> [<jar-or-dir> ...]
"""

from __future__ import annotations

import argparse
import os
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
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JAR_NAME = "Storage-Addons-Suite-26.4.jar"
REQUIRED_CLASS_PREFIX = "com/tom/storagemod/jei/"
MARKER_FIELD = "OALGO_JEI_PATCH_VERSION"
MARKER_VERSION = 1

JAVA_GENERATOR = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import static org.objectweb.asm.Opcodes.*;

public class TomsJeiAsmPatcher {
    static final int CLASS_VERSION = V21;
    static final int PATCH_VERSION = 1;

    static final String SCREEN = "com/tom/storagemod/screen/AbstractStorageTerminalScreen";
    static final String FAKE_SLOT = SCREEN + "$OalgoFakeSlot";
    static final String JEI_HANDLER = "com/tom/storagemod/jei/JEIHandler";
    static final String CLICKABLE = JEI_HANDLER + "$CraftingClickableHandler";
    static final String EXCLUSION = JEI_HANDLER + "$ExclusionAreaHandler";
    static final String BOX_COLLECTOR = JEI_HANDLER + "$BoxCollector";
    static final String SEARCH_SYNC = JEI_HANDLER + "$SearchSyncHandler";
    static final String GHOST = "com/tom/storagemod/jei/JeiGhostIngredientHandler";
    static final String SLOT_TARGET = GHOST + "$SlotTarget";
    static final String TRANSFER = "com/tom/storagemod/jei/CraftingTerminalTransferHandler";
    static final String INTERNAL_ERR = TRANSFER + "$InternalError";
    static final String TRANSFER_WARN = TRANSFER + "$TransferWarning";

    static final String SLOT = "net/minecraft/world/inventory/Slot";
    static final String SLOT_WIDGET = "net/minecraft/client/gui/components/inventory/SlotWidget";
    static final String SLOT_SECTION = "net/minecraft/world/inventory/Slot$Section";
    static final String CONTAINER = "net/minecraft/world/Container";
    static final String SIMPLE_CONTAINER = "net/minecraft/world/SimpleContainer";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    static final String MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    static final String MENU_TYPE = "net/minecraft/world/inventory/MenuType";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    static final String RECT2I = "net/minecraft/client/renderer/Rect2i";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String COMPONENT = "net/minecraft/network/chat/Component";
    static final String GUI_GFX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    static final String DATA_COMP_TYPE = "net/minecraft/core/component/DataComponentType";
    static final String DATA_COMP_PATCH = "net/minecraft/core/component/DataComponentPatch";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String PLACEMENT_INFO = "net/minecraft/world/item/crafting/PlacementInfo";
    static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String SCREEN_BASE = "net/minecraft/client/gui/screens/Screen";
    static final String ABS_CONT_SCREEN = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";

    static final String STOR_MOD = "com/tom/storagemod/StorageMod";
    static final String CONTENT = "com/tom/storagemod/Content";
    static final String GAME_OBJ = "com/tom/storagemod/platform/GameObject";
    static final String CRAFT_TERM_SCREEN = "com/tom/storagemod/screen/CraftingTerminalScreen";
    static final String ABS_FILT_SCREEN = "com/tom/storagemod/screen/AbstractFilteredScreen";
    static final String PLAT_CONT_SCREEN = "com/tom/storagemod/screen/PlatformContainerScreen";
    static final String TS_CONT_SCREEN = "com/tom/storagemod/screen/TSContainerScreen";
    static final String ISCREEN = "com/tom/storagemod/screen/IScreen";
    static final String ISCREEN_BOX = "com/tom/storagemod/screen/IScreen$Box";
    static final String ABS_FILT_MENU = "com/tom/storagemod/menu/AbstractFilteredMenu";
    static final String STOR_TERM_MENU = "com/tom/storagemod/menu/StorageTerminalMenu";
    static final String SLOT_STORAGE = "com/tom/storagemod/menu/StorageTerminalMenu$SlotStorage";
    static final String CRAFT_TERM_MENU = "com/tom/storagemod/menu/CraftingTerminalMenu";
    static final String PHANTOM_SLOT = "com/tom/storagemod/menu/slot/PhantomSlot";
    static final String FILTER_SLOT = "com/tom/storagemod/menu/slot/FilterSlot";
    static final String ITEM_FILTER = "com/tom/storagemod/item/IItemFilter";
    static final String AUTO_FILL = "com/tom/storagemod/util/IAutoFillTerminal";
    static final String SEARCH_HANDLER = "com/tom/storagemod/util/IAutoFillTerminal$ISearchHandler";
    static final String STORED_STACK = "com/tom/storagemod/inventory/StoredItemStack";
    static final String TERM_STACK = "com/tom/storagemod/inventory/TerminalItemStack";

    static final String IMOD_PLUGIN = "mezz/jei/api/IModPlugin";
    static final String JEI_PLUGIN_ANN = "Lmezz/jei/api/JeiPlugin;";
    static final String JEI_RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    static final String ING_FILTER = "mezz/jei/api/runtime/IIngredientFilter";
    static final String GUI_REG = "mezz/jei/api/registration/IGuiHandlerRegistration";
    static final String TRANSFER_REG = "mezz/jei/api/registration/IRecipeTransferRegistration";
    static final String CATALYST_REG = "mezz/jei/api/registration/IRecipeCatalystRegistration";
    static final String IGUI_CONT_HANDLER = "mezz/jei/api/gui/handlers/IGuiContainerHandler";
    static final String IGUI_CLICK_AREA = "mezz/jei/api/gui/handlers/IGuiClickableArea";
    static final String IGHOST_HANDLER = "mezz/jei/api/gui/handlers/IGhostIngredientHandler";
    static final String IGHOST_TARGET = "mezz/jei/api/gui/handlers/IGhostIngredientHandler$Target";
    static final String ITYPED_ING = "mezz/jei/api/ingredients/ITypedIngredient";
    static final String IING_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    static final String VANILLA_TYPES = "mezz/jei/api/constants/VanillaTypes";
    static final String RECIPE_TYPES = "mezz/jei/api/constants/RecipeTypes";
    static final String IRECIPE_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    static final String IRECIPE_HOLDER_TYPE = "mezz/jei/api/recipe/types/IRecipeHolderType";
    static final String TRANSFER_HANDLER = "mezz/jei/api/recipe/transfer/IRecipeTransferHandler";
    static final String TRANSFER_HELPER = "mezz/jei/api/recipe/transfer/IRecipeTransferHandlerHelper";
    static final String TRANSFER_ERROR = "mezz/jei/api/recipe/transfer/IRecipeTransferError";
    static final String TRANSFER_ERROR_TYPE = "mezz/jei/api/recipe/transfer/IRecipeTransferError$Type";
    static final String SLOT_VIEWS = "mezz/jei/api/gui/ingredient/IRecipeSlotsView";
    static final String SLOT_VIEW = "mezz/jei/api/gui/ingredient/IRecipeSlotView";
    static final String ING_ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
    static final String TOOLTIP_BUILDER = "mezz/jei/api/gui/builder/ITooltipBuilder";

    static byte[] buildFakeSlot() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, FAKE_SLOT, null, SLOT, null);
        cw.visitOuterClass(SCREEN, null, null);
        cw.visitInnerClass(FAKE_SLOT, SCREEN, "OalgoFakeSlot", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SLOT_SECTION, SLOT, "Section", ACC_PUBLIC | ACC_STATIC | ACC_FINAL | ACC_ENUM);

        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "DUMMY", "L" + CONTAINER + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, FAKE_SLOT, "DUMMY", "L" + CONTAINER + ";");
        mv.visitInsn(ICONST_0);
        mv.visitLdcInsn(Integer.MIN_VALUE);
        mv.visitLdcInsn(Integer.MIN_VALUE);
        mv.visitFieldInsn(GETSTATIC, SLOT_SECTION, "CONTAINER", "L" + SLOT_SECTION + ";");
        mv.visitMethodInsn(INVOKESPECIAL, SLOT, "<init>", "(L" + CONTAINER + ";IIIL" + SLOT_SECTION + ";)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "mayPlace", "(L" + ITEM_STACK + ";)Z", null, null);
        mv.visitCode();
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "mayPickup", "(L" + PLAYER + ";)Z", null, null);
        mv.visitCode();
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "set", "(L" + ITEM_STACK + ";)V", null, null);
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "remove", "(I)L" + ITEM_STACK + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, SIMPLE_CONTAINER);
        mv.visitInsn(DUP);
        mv.visitInsn(ICONST_1);
        mv.visitMethodInsn(INVOKESPECIAL, SIMPLE_CONTAINER, "<init>", "(I)V", false);
        mv.visitFieldInsn(PUTSTATIC, FAKE_SLOT, "DUMMY", "L" + CONTAINER + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] patchAbstractStorageTerminalScreen(byte[] src) {
        ClassReader cr = new ClassReader(src);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean hasFakeSlot = false;
        boolean hasFakeWidget = false;
        for (FieldNode fn : cn.fields) {
            if ("oalgo$fakeSlot".equals(fn.name)) hasFakeSlot = true;
            if ("oalgo$fakeWidget".equals(fn.name)) hasFakeWidget = true;
        }
        if (!hasFakeSlot) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC,
                "oalgo$fakeSlot",
                "L" + FAKE_SLOT + ";",
                null, null
            ));
        }
        if (!hasFakeWidget) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC,
                "oalgo$fakeWidget",
                "L" + SLOT_WIDGET + ";",
                null, null
            ));
        }

        boolean foundMethod = false;
        String hoveredDesc = "()L" + SLOT_WIDGET + ";";
        for (MethodNode mn : cn.methods) {
            if ("getHoveredSlot".equals(mn.name) && hoveredDesc.equals(mn.desc)) {
                foundMethod = true;
                InsnList il = new InsnList();
                LabelNode lCheckFake = new LabelNode();
                LabelNode lCheckWidget = new LabelNode();
                LabelNode lUseWidget = new LabelNode();
                LabelNode lRetNull = new LabelNode();

                // SlotWidget s = super.getHoveredSlot();
                // if (s != null) return s;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESPECIAL, TS_CONT_SCREEN, "getHoveredSlot", hoveredDesc, false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new JumpInsnNode(IFNULL, lCheckFake));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new InsnNode(ARETURN));

                // if (this.slotIDUnderMouse <= -1) return null;
                il.add(lCheckFake);
                il.add(new FrameNode(F_APPEND, 1, new Object[] { SLOT_WIDGET }, 0, null));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "slotIDUnderMouse", "I"));
                il.add(new InsnNode(ICONST_M1));
                il.add(new JumpInsnNode(IF_ICMPLE, lRetNull));

                // StorageTerminalMenu.SlotStorage ss = ((StorageTerminalMenu) this.getMenu()).getSlotByID(this.slotIDUnderMouse);
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SCREEN, "getMenu", "()L" + MENU + ";", false));
                il.add(new TypeInsnNode(CHECKCAST, STOR_TERM_MENU));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "slotIDUnderMouse", "I"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STOR_TERM_MENU, "getSlotByID", "(I)L" + SLOT_STORAGE + ";", false));
                il.add(new VarInsnNode(ASTORE, 2));

                // if (ss == null || ss.stack == null || this.minecraft == null) return null;
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new JumpInsnNode(IFNULL, lRetNull));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new FieldInsnNode(GETFIELD, SLOT_STORAGE, "stack", "L" + TERM_STACK + ";"));
                il.add(new JumpInsnNode(IFNULL, lRetNull));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "minecraft", "L" + MINECRAFT + ";"));
                il.add(new JumpInsnNode(IFNULL, lRetNull));

                // if (this.oalgo$fakeSlot == null) this.oalgo$fakeSlot = new OalgoFakeSlot();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "oalgo$fakeSlot", "L" + FAKE_SLOT + ";"));
                il.add(new JumpInsnNode(IFNONNULL, lCheckWidget));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(NEW, FAKE_SLOT));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, FAKE_SLOT, "<init>", "()V", false));
                il.add(new FieldInsnNode(PUTFIELD, SCREEN, "oalgo$fakeSlot", "L" + FAKE_SLOT + ";"));

                // if (this.oalgo$fakeWidget == null) this.oalgo$fakeWidget = new SlotWidget(this.oalgo$fakeSlot, this.minecraft, 0, 0, 0, null);
                il.add(lCheckWidget);
                il.add(new FrameNode(F_APPEND, 1, new Object[] { SLOT_STORAGE }, 0, null));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "oalgo$fakeWidget", "L" + SLOT_WIDGET + ";"));
                il.add(new JumpInsnNode(IFNONNULL, lUseWidget));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(NEW, SLOT_WIDGET));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "oalgo$fakeSlot", "L" + FAKE_SLOT + ";"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "minecraft", "L" + MINECRAFT + ";"));
                il.add(new InsnNode(ICONST_0));
                il.add(new InsnNode(ICONST_0));
                il.add(new InsnNode(ICONST_0));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new MethodInsnNode(INVOKESPECIAL, SLOT_WIDGET, "<init>",
                    "(L" + SLOT + ";L" + MINECRAFT + ";IIIL" + SLOT_WIDGET + "$TooltipProvider;)V", false));
                il.add(new FieldInsnNode(PUTFIELD, SCREEN, "oalgo$fakeWidget", "L" + SLOT_WIDGET + ";"));

                // this.oalgo$fakeSlot.container.setItem(0, ss.stack.getStack());
                // return this.oalgo$fakeWidget;
                il.add(lUseWidget);
                il.add(new FrameNode(F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "oalgo$fakeSlot", "L" + FAKE_SLOT + ";"));
                il.add(new FieldInsnNode(GETFIELD, FAKE_SLOT, "container", "L" + CONTAINER + ";"));
                il.add(new InsnNode(ICONST_0));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new FieldInsnNode(GETFIELD, SLOT_STORAGE, "stack", "L" + TERM_STACK + ";"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, TERM_STACK, "getStack", "()L" + ITEM_STACK + ";", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, CONTAINER, "setItem", "(IL" + ITEM_STACK + ";)V", true));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, SCREEN, "oalgo$fakeWidget", "L" + SLOT_WIDGET + ";"));
                il.add(new InsnNode(ARETURN));

                il.add(lRetNull);
                il.add(new FrameNode(F_FULL, 2, new Object[] { SCREEN, SLOT_WIDGET }, 0, new Object[] {}));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));

                mn.instructions = il;
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                break;
            }
        }
        if (!foundMethod) {
            throw new IllegalStateException("getHoveredSlot() not found in " + SCREEN);
        }

        boolean hasInner = false;
        if (cn.innerClasses != null) {
            for (InnerClassNode ic : cn.innerClasses) {
                if (FAKE_SLOT.equals(ic.name)) {
                    hasInner = true;
                    break;
                }
            }
        }
        if (!hasInner) {
            cn.innerClasses.add(new InnerClassNode(FAKE_SLOT, SCREEN, "OalgoFakeSlot", ACC_PUBLIC | ACC_STATIC | ACC_FINAL));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] buildJEIHandler() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_PUBLIC | ACC_SUPER, JEI_HANDLER, null, "java/lang/Object", new String[] { IMOD_PLUGIN });
        cw.visitAnnotation(JEI_PLUGIN_ANN, true).visitEnd();

        cw.visitInnerClass(CLICKABLE, JEI_HANDLER, "CraftingClickableHandler", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(EXCLUSION, JEI_HANDLER, "ExclusionAreaHandler", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(BOX_COLLECTOR, JEI_HANDLER, "BoxCollector", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SEARCH_SYNC, JEI_HANDLER, "SearchSyncHandler", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SEARCH_HANDLER, AUTO_FILL, "ISearchHandler", ACC_PUBLIC | ACC_STATIC | ACC_ABSTRACT | ACC_INTERFACE);

        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "OALGO_JEI_PATCH_VERSION", "I", null, Integer.valueOf(PATCH_VERSION)).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "jeiRuntime", "L" + JEI_RUNTIME + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getPluginUid", "()L" + IDENTIFIER + ";", null, null);
        mv.visitCode();
        mv.visitLdcInsn("toms_storage");
        mv.visitLdcInsn("jei");
        mv.visitMethodInsn(INVOKESTATIC, IDENTIFIER, "tryBuild", "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "registerGuiHandlers", "(L" + GUI_REG + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitLdcInsn(Type.getType("L" + CRAFT_TERM_SCREEN + ";"));
        mv.visitTypeInsn(NEW, CLICKABLE);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, CLICKABLE, "<init>", "()V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, GUI_REG, "addGuiContainerHandler", "(Ljava/lang/Class;L" + IGUI_CONT_HANDLER + ";)V", true);

        mv.visitVarInsn(ALOAD, 1);
        mv.visitLdcInsn(Type.getType("L" + ABS_FILT_SCREEN + ";"));
        mv.visitTypeInsn(NEW, GHOST);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, GHOST, "<init>", "()V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, GUI_REG, "addGhostIngredientHandler", "(Ljava/lang/Class;L" + IGHOST_HANDLER + ";)V", true);

        mv.visitVarInsn(ALOAD, 1);
        mv.visitLdcInsn(Type.getType("L" + PLAT_CONT_SCREEN + ";"));
        mv.visitTypeInsn(NEW, EXCLUSION);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, EXCLUSION, "<init>", "()V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, GUI_REG, "addGenericGuiContainerHandler", "(Ljava/lang/Class;L" + IGUI_CONT_HANDLER + ";)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "registerRecipeTransferHandlers", "(L" + TRANSFER_REG + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, TRANSFER, "registerTransferHandlers", "(L" + TRANSFER_REG + ";)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "registerRecipeCatalysts", "(L" + CATALYST_REG + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETSTATIC, RECIPE_TYPES, "CRAFTING", "L" + IRECIPE_HOLDER_TYPE + ";");
        mv.visitInsn(ICONST_1);
        mv.visitTypeInsn(ANEWARRAY, "net/minecraft/world/level/ItemLike");
        mv.visitInsn(DUP);
        mv.visitInsn(ICONST_0);
        mv.visitFieldInsn(GETSTATIC, CONTENT, "craftingTerminal", "L" + GAME_OBJ + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, GAME_OBJ, "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, "net/minecraft/world/level/ItemLike");
        mv.visitInsn(AASTORE);
        mv.visitMethodInsn(INVOKEINTERFACE, CATALYST_REG, "addCraftingStation", "(L" + IRECIPE_TYPE + ";[Lnet/minecraft/world/level/ItemLike;)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "onRuntimeAvailable", "(L" + JEI_RUNTIME + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTSTATIC, JEI_HANDLER, "jeiRuntime", "L" + JEI_RUNTIME + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "onRuntimeUnavailable", "()V", null, null);
        mv.visitCode();
        mv.visitInsn(ACONST_NULL);
        mv.visitFieldInsn(PUTSTATIC, JEI_HANDLER, "jeiRuntime", "L" + JEI_RUNTIME + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_STATIC, "getJeiRuntime", "()L" + JEI_RUNTIME + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, JEI_HANDLER, "jeiRuntime", "L" + JEI_RUNTIME + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, AUTO_FILL, "updateSearch", "Ljava/util/List;");
        mv.visitTypeInsn(NEW, SEARCH_SYNC);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, SEARCH_SYNC, "<init>", "()V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildCraftingClickableHandler() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, CLICKABLE,
            "Ljava/lang/Object;L" + IGUI_CONT_HANDLER + "<L" + CRAFT_TERM_SCREEN + ";>;",
            "java/lang/Object", new String[] { IGUI_CONT_HANDLER });
        cw.visitInnerClass(CLICKABLE, JEI_HANDLER, "CraftingClickableHandler", ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "rt", "[L" + IRECIPE_TYPE + ";", "[L" + IRECIPE_TYPE + "<*>;", null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ICONST_1);
        mv.visitTypeInsn(ANEWARRAY, IRECIPE_TYPE);
        mv.visitInsn(DUP);
        mv.visitInsn(ICONST_0);
        mv.visitFieldInsn(GETSTATIC, RECIPE_TYPES, "CRAFTING", "L" + IRECIPE_HOLDER_TYPE + ";");
        mv.visitInsn(AASTORE);
        mv.visitFieldInsn(PUTFIELD, CLICKABLE, "rt", "[L" + IRECIPE_TYPE + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getGuiClickableAreas",
            "(L" + CRAFT_TERM_SCREEN + ";DD)Ljava/util/Collection;",
            "(L" + CRAFT_TERM_SCREEN + ";DD)Ljava/util/Collection<L" + IGUI_CLICK_AREA + ";>;", null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, CRAFT_TERM_SCREEN, "getRowCount", "()I", false);
        mv.visitVarInsn(ISTORE, 6);
        mv.visitIntInsn(BIPUSH, 83);
        mv.visitIntInsn(BIPUSH, 35);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitIntInsn(BIPUSH, 18);
        mv.visitInsn(IMUL);
        mv.visitInsn(IADD);
        mv.visitIntInsn(BIPUSH, 28);
        mv.visitIntInsn(BIPUSH, 23);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, CLICKABLE, "rt", "[L" + IRECIPE_TYPE + ";");
        mv.visitMethodInsn(INVOKESTATIC, IGUI_CLICK_AREA, "createBasic", "(IIII[L" + IRECIPE_TYPE + ";)L" + IGUI_CLICK_AREA + ";", true);
        mv.visitMethodInsn(INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "getGuiClickableAreas",
            "(L" + ABS_CONT_SCREEN + ";DD)Ljava/util/Collection;", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, CRAFT_TERM_SCREEN);
        mv.visitVarInsn(DLOAD, 2);
        mv.visitVarInsn(DLOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, CLICKABLE, "getGuiClickableAreas", "(L" + CRAFT_TERM_SCREEN + ";DD)Ljava/util/Collection;", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildExclusionAreaHandler() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, EXCLUSION,
            "Ljava/lang/Object;L" + IGUI_CONT_HANDLER + "<L" + PLAT_CONT_SCREEN + "<*>;>;",
            "java/lang/Object", new String[] { IGUI_CONT_HANDLER });
        cw.visitInnerClass(EXCLUSION, JEI_HANDLER, "ExclusionAreaHandler", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(BOX_COLLECTOR, JEI_HANDLER, "BoxCollector", ACC_STATIC | ACC_FINAL);

        MethodVisitor mv = cw.visitMethod(0, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getGuiExtraAreas",
            "(L" + PLAT_CONT_SCREEN + ";)Ljava/util/List;",
            "(L" + PLAT_CONT_SCREEN + "<*>;)Ljava/util/List<L" + RECT2I + ";>;", null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, "java/util/ArrayList");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(NEW, BOX_COLLECTOR);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKESPECIAL, BOX_COLLECTOR, "<init>", "(Ljava/util/List;)V", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, PLAT_CONT_SCREEN, "getExclusionAreas", "(Ljava/util/function/Consumer;)V", false);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "getGuiExtraAreas",
            "(L" + ABS_CONT_SCREEN + ";)Ljava/util/List;", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, PLAT_CONT_SCREEN);
        mv.visitMethodInsn(INVOKEVIRTUAL, EXCLUSION, "getGuiExtraAreas", "(L" + PLAT_CONT_SCREEN + ";)Ljava/util/List;", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildBoxCollector() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, BOX_COLLECTOR,
            "Ljava/lang/Object;Ljava/util/function/Consumer<L" + ISCREEN_BOX + ";>;",
            "java/lang/Object", new String[] { "java/util/function/Consumer" });
        cw.visitInnerClass(BOX_COLLECTOR, JEI_HANDLER, "BoxCollector", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(ISCREEN_BOX, ISCREEN, "Box", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "rects", "Ljava/util/List;", "Ljava/util/List<L" + RECT2I + ";>;", null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "(Ljava/util/List;)V", "(Ljava/util/List<L" + RECT2I + ";>;)V", null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, BOX_COLLECTOR, "rects", "Ljava/util/List;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "accept", "(L" + ISCREEN_BOX + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, BOX_COLLECTOR, "rects", "Ljava/util/List;");
        mv.visitTypeInsn(NEW, RECT2I);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ISCREEN_BOX, "x", "()I", false);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ISCREEN_BOX, "y", "()I", false);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ISCREEN_BOX, "width", "()I", false);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ISCREEN_BOX, "height", "()I", false);
        mv.visitMethodInsn(INVOKESPECIAL, RECT2I, "<init>", "(IIII)V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "accept", "(Ljava/lang/Object;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, ISCREEN_BOX);
        mv.visitMethodInsn(INVOKEVIRTUAL, BOX_COLLECTOR, "accept", "(L" + ISCREEN_BOX + ";)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildSearchSyncHandler() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, SEARCH_SYNC, null, "java/lang/Object", new String[] { SEARCH_HANDLER });
        cw.visitInnerClass(SEARCH_SYNC, JEI_HANDLER, "SearchSyncHandler", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SEARCH_HANDLER, AUTO_FILL, "ISearchHandler", ACC_PUBLIC | ACC_STATIC | ACC_ABSTRACT | ACC_INTERFACE);

        MethodVisitor mv = cw.visitMethod(0, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "setSearch", "(Ljava/lang/String;)V", null, null);
        mv.visitCode();
        Label lRet = new Label();
        mv.visitMethodInsn(INVOKESTATIC, JEI_HANDLER, "getJeiRuntime", "()L" + JEI_RUNTIME + ";", false);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, lRet);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEINTERFACE, JEI_RUNTIME, "getIngredientFilter", "()L" + ING_FILTER + ";", true);
        mv.visitVarInsn(ASTORE, 3);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitJumpInsn(IFNULL, lRet);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, ING_FILTER, "setFilterText", "(Ljava/lang/String;)V", true);
        mv.visitLabel(lRet);
        mv.visitFrame(F_FULL, 3, new Object[] { SEARCH_SYNC, "java/lang/String", JEI_RUNTIME }, 0, new Object[] {});
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getSearch", "()Ljava/lang/String;", null, null);
        mv.visitCode();
        Label lEmpty = new Label();
        mv.visitMethodInsn(INVOKESTATIC, JEI_HANDLER, "getJeiRuntime", "()L" + JEI_RUNTIME + ";", false);
        mv.visitVarInsn(ASTORE, 1);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, lEmpty);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, JEI_RUNTIME, "getIngredientFilter", "()L" + ING_FILTER + ";", true);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, lEmpty);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEINTERFACE, ING_FILTER, "getFilterText", "()Ljava/lang/String;", true);
        mv.visitInsn(ARETURN);
        mv.visitLabel(lEmpty);
        mv.visitFrame(F_FULL, 2, new Object[] { SEARCH_SYNC, JEI_RUNTIME }, 0, new Object[] {});
        mv.visitLdcInsn("");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getName", "()Ljava/lang/String;", null, null);
        mv.visitCode();
        mv.visitLdcInsn("JEI");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildGhostIngredientHandler() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_PUBLIC | ACC_SUPER, GHOST,
            "Ljava/lang/Object;L" + IGHOST_HANDLER + "<L" + ABS_FILT_SCREEN + ";>;",
            "java/lang/Object", new String[] { IGHOST_HANDLER });
        cw.visitInnerClass(SLOT_TARGET, GHOST, "SlotTarget", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(IGHOST_TARGET, IGHOST_HANDLER, "Target", ACC_PUBLIC | ACC_STATIC | ACC_ABSTRACT | ACC_INTERFACE);

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getTargetsTyped",
            "(L" + ABS_FILT_SCREEN + ";L" + ITYPED_ING + ";Z)Ljava/util/List;",
            "<I:Ljava/lang/Object;>(L" + ABS_FILT_SCREEN + ";L" + ITYPED_ING + "<TI;>;Z)Ljava/util/List<L" + IGHOST_TARGET + "<TI;>;>;", null);
        mv.visitCode();
        Label lLoop = new Label();
        Label lCheckFilter = new Label();
        Label lNext = new Label();
        Label lDoneLoop = new Label();
        Label lRetEmpty = new Label();

        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEINTERFACE, ITYPED_ING, "getType", "()L" + IING_TYPE + ";", true);
        mv.visitFieldInsn(GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;");
        mv.visitJumpInsn(IF_ACMPNE, lRetEmpty);

        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEINTERFACE, ITYPED_ING, "getIngredient", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, ITEM_STACK);
        mv.visitVarInsn(ASTORE, 4);

        mv.visitTypeInsn(NEW, "java/util/ArrayList");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 5);

        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitTypeInsn(INSTANCEOF, ITEM_FILTER);
        mv.visitVarInsn(ISTORE, 6);

        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ABS_FILT_SCREEN, "getMenu", "()L" + MENU + ";", false);
        mv.visitFieldInsn(GETFIELD, MENU, "slots", "Lnet/minecraft/core/NonNullList;");
        mv.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "iterator", "()Ljava/util/Iterator;", false);
        mv.visitVarInsn(ASTORE, 7);

        mv.visitLabel(lLoop);
        mv.visitFrame(F_FULL, 8, new Object[] {
            GHOST, ABS_FILT_SCREEN, ITYPED_ING, INTEGER, ITEM_STACK, "java/util/List", INTEGER, "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 7);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lDoneLoop);

        mv.visitVarInsn(ALOAD, 7);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, SLOT);
        mv.visitVarInsn(ASTORE, 8);

        mv.visitVarInsn(ALOAD, 8);
        mv.visitTypeInsn(INSTANCEOF, PHANTOM_SLOT);
        mv.visitJumpInsn(IFEQ, lCheckFilter);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitTypeInsn(NEW, SLOT_TARGET);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitMethodInsn(INVOKESPECIAL, SLOT_TARGET, "<init>", "(L" + ABS_FILT_SCREEN + ";L" + SLOT + ";)V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);
        mv.visitJumpInsn(GOTO, lNext);

        mv.visitLabel(lCheckFilter);
        mv.visitFrame(F_APPEND, 1, new Object[] { SLOT }, 0, null);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitJumpInsn(IFNE, lNext);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitTypeInsn(INSTANCEOF, FILTER_SLOT);
        mv.visitJumpInsn(IFEQ, lNext);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitMethodInsn(INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false);
        mv.visitVarInsn(ASTORE, 9);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
        Label lAddFilter = new Label();
        mv.visitJumpInsn(IFNE, lAddFilter);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitTypeInsn(INSTANCEOF, ITEM_FILTER);
        mv.visitJumpInsn(IFNE, lNext);
        mv.visitLabel(lAddFilter);
        mv.visitFrame(F_APPEND, 1, new Object[] { ITEM_STACK }, 0, null);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitTypeInsn(NEW, SLOT_TARGET);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitMethodInsn(INVOKESPECIAL, SLOT_TARGET, "<init>", "(L" + ABS_FILT_SCREEN + ";L" + SLOT + ";)V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);

        mv.visitLabel(lNext);
        mv.visitFrame(F_FULL, 8, new Object[] {
            GHOST, ABS_FILT_SCREEN, ITYPED_ING, INTEGER, ITEM_STACK, "java/util/List", INTEGER, "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitJumpInsn(GOTO, lLoop);

        mv.visitLabel(lDoneLoop);
        mv.visitFrame(F_FULL, 6, new Object[] {
            GHOST, ABS_FILT_SCREEN, ITYPED_ING, INTEGER, ITEM_STACK, "java/util/List"
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 5);
        mv.visitInsn(ARETURN);

        mv.visitLabel(lRetEmpty);
        mv.visitFrame(F_FULL, 4, new Object[] { GHOST, ABS_FILT_SCREEN, ITYPED_ING, INTEGER }, 0, new Object[] {});
        mv.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "onComplete", "()V", null, null);
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "getTargetsTyped",
            "(L" + SCREEN_BASE + ";L" + ITYPED_ING + ";Z)Ljava/util/List;", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, ABS_FILT_SCREEN);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitMethodInsn(INVOKEVIRTUAL, GHOST, "getTargetsTyped", "(L" + ABS_FILT_SCREEN + ";L" + ITYPED_ING + ";Z)Ljava/util/List;", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildSlotTarget() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, SLOT_TARGET,
            "Ljava/lang/Object;L" + IGHOST_TARGET + "<L" + ITEM_STACK + ";>;",
            "java/lang/Object", new String[] { IGHOST_TARGET });
        cw.visitInnerClass(SLOT_TARGET, GHOST, "SlotTarget", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(IGHOST_TARGET, IGHOST_HANDLER, "Target", ACC_PUBLIC | ACC_STATIC | ACC_ABSTRACT | ACC_INTERFACE);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "slot", "L" + SLOT + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "area", "L" + RECT2I + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "gui", "L" + ABS_FILT_SCREEN + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "(L" + ABS_FILT_SCREEN + ";L" + SLOT + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(PUTFIELD, SLOT_TARGET, "slot", "L" + SLOT + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, SLOT_TARGET, "gui", "L" + ABS_FILT_SCREEN + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, RECT2I);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ABS_FILT_SCREEN, "getLeftPos", "()I", false);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, SLOT, "x", "I");
        mv.visitInsn(IADD);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ABS_FILT_SCREEN, "getTopPos", "()I", false);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, SLOT, "y", "I");
        mv.visitInsn(IADD);
        mv.visitIntInsn(BIPUSH, 16);
        mv.visitIntInsn(BIPUSH, 16);
        mv.visitMethodInsn(INVOKESPECIAL, RECT2I, "<init>", "(IIII)V", false);
        mv.visitFieldInsn(PUTFIELD, SLOT_TARGET, "area", "L" + RECT2I + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getArea", "()L" + RECT2I + ";", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SLOT_TARGET, "area", "L" + RECT2I + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "accept", "(L" + ITEM_STACK + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SLOT_TARGET, "gui", "L" + ABS_FILT_SCREEN + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, ABS_FILT_SCREEN, "getMenu", "()L" + MENU + ";", false);
        mv.visitTypeInsn(CHECKCAST, ABS_FILT_MENU);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SLOT_TARGET, "slot", "L" + SLOT + ";");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ABS_FILT_MENU, "setPhantom", "(L" + SLOT + ";L" + ITEM_STACK + ";)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "accept", "(Ljava/lang/Object;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, ITEM_STACK);
        mv.visitMethodInsn(INVOKEVIRTUAL, SLOT_TARGET, "accept", "(L" + ITEM_STACK + ";)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildInternalError() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, INTERNAL_ERR, null, "java/lang/Object", new String[] { TRANSFER_ERROR });
        cw.visitInnerClass(INTERNAL_ERR, TRANSFER, "InternalError", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(TRANSFER_ERROR_TYPE, TRANSFER_ERROR, "Type", ACC_PUBLIC | ACC_STATIC | ACC_FINAL | ACC_ENUM);

        MethodVisitor mv = cw.visitMethod(0, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getType", "()L" + TRANSFER_ERROR_TYPE + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, TRANSFER_ERROR_TYPE, "INTERNAL", "L" + TRANSFER_ERROR_TYPE + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildTransferWarning() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, TRANSFER_WARN, null, "java/lang/Object", new String[] { TRANSFER_ERROR });
        cw.visitInnerClass(TRANSFER_WARN, TRANSFER, "TransferWarning", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(TRANSFER_ERROR_TYPE, TRANSFER_ERROR, "Type", ACC_PUBLIC | ACC_STATIC | ACC_FINAL | ACC_ENUM);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "parent", "L" + TRANSFER_ERROR + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "(L" + TRANSFER_ERROR + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, TRANSFER_WARN, "parent", "L" + TRANSFER_ERROR + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getType", "()L" + TRANSFER_ERROR_TYPE + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, TRANSFER_ERROR_TYPE, "COSMETIC", "L" + TRANSFER_ERROR_TYPE + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "showError", "(L" + GUI_GFX + ";IIL" + SLOT_VIEWS + ";II)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRANSFER_WARN, "parent", "L" + TRANSFER_ERROR + ";");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ILOAD, 5);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitMethodInsn(INVOKEINTERFACE, TRANSFER_ERROR, "showError", "(L" + GUI_GFX + ";IIL" + SLOT_VIEWS + ";II)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "showError", "(L" + GUI_GFX + ";L" + SLOT_VIEWS + ";II)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRANSFER_WARN, "parent", "L" + TRANSFER_ERROR + ";");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitMethodInsn(INVOKEINTERFACE, TRANSFER_ERROR, "showError", "(L" + GUI_GFX + ";L" + SLOT_VIEWS + ";II)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "getTooltip", "(L" + TOOLTIP_BUILDER + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRANSFER_WARN, "parent", "L" + TRANSFER_ERROR + ";");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, TRANSFER_ERROR, "getTooltip", "(L" + TOOLTIP_BUILDER + ";)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildTransferHandler() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(CLASS_VERSION, ACC_PUBLIC | ACC_SUPER, TRANSFER,
            "<C:L" + MENU + ";:L" + AUTO_FILL + ";>Ljava/lang/Object;L" + TRANSFER_HANDLER + "<TC;L" + RECIPE_HOLDER + "<Lnet/minecraft/world/item/crafting/CraftingRecipe;>;>;",
            "java/lang/Object", new String[] { TRANSFER_HANDLER });
        cw.visitInnerClass(INTERNAL_ERR, TRANSFER, "InternalError", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(TRANSFER_WARN, TRANSFER, "TransferWarning", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "ERROR_INSTANCE", "L" + TRANSFER_ERROR + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "containerClass", "Ljava/lang/Class;", "Ljava/lang/Class<TC;>;", null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "helper", "L" + TRANSFER_HELPER + ";", null, null).visitEnd();

        // <init>
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(Ljava/lang/Class;L" + TRANSFER_HELPER + ";)V",
            "(Ljava/lang/Class<TC;>;L" + TRANSFER_HELPER + ";)V", null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, TRANSFER, "containerClass", "Ljava/lang/Class;");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(PUTFIELD, TRANSFER, "helper", "L" + TRANSFER_HELPER + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // getContainerClass
        mv = cw.visitMethod(ACC_PUBLIC, "getContainerClass", "()Ljava/lang/Class;", "()Ljava/lang/Class<TC;>;", null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRANSFER, "containerClass", "Ljava/lang/Class;");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // getMenuType
        mv = cw.visitMethod(ACC_PUBLIC, "getMenuType", "()Ljava/util/Optional;", "()Ljava/util/Optional<L" + MENU_TYPE + "<TC;>;>;", null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, CONTENT, "craftingTerminalMenu", "L" + GAME_OBJ + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, GAME_OBJ, "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, MENU_TYPE);
        mv.visitMethodInsn(INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // getRecipeType
        mv = cw.visitMethod(ACC_PUBLIC, "getRecipeType", "()L" + IRECIPE_TYPE + ";",
            "()L" + IRECIPE_TYPE + "<L" + RECIPE_HOLDER + "<Lnet/minecraft/world/item/crafting/CraftingRecipe;>;>;", null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, RECIPE_TYPES, "CRAFTING", "L" + IRECIPE_HOLDER_TYPE + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // transferRecipe(C, RecipeHolder, IRecipeSlotsView, Player, boolean, boolean)
        mv = cw.visitMethod(ACC_PUBLIC, "transferRecipe",
            "(L" + MENU + ";L" + RECIPE_HOLDER + ";L" + SLOT_VIEWS + ";L" + PLAYER + ";ZZ)L" + TRANSFER_ERROR + ";",
            "(TC;L" + RECIPE_HOLDER + "<Lnet/minecraft/world/item/crafting/CraftingRecipe;>;L" + SLOT_VIEWS + ";L" + PLAYER + ";ZZ)L" + TRANSFER_ERROR + ";",
            null);
        mv.visitCode();
        Label lTermOk = new Label();
        Label lProceed = new Label();
        Label lInvLoop = new Label();
        Label lInvDone = new Label();
        Label lStoredLoop = new Label();
        Label lStoredNext = new Label();
        Label lStoredDone = new Label();
        Label lAfterIngs = new Label();
        Label lSlotLoop = new Label();
        Label lSlotOkRole = new Label();
        Label lReqLoop = new Label();
        Label lReqFound = new Label();
        Label lReqCheckLoose = new Label();
        Label lReqCheckDmg = new Label();
        Label lReqNext = new Label();
        Label lReqLoopEnd = new Label();
        Label lSlotNext = new Label();
        Label lAfterSlots = new Label();
        Label lAfterSend = new Label();
        Label lRetNull = new Label();

        // if (!(container instanceof IAutoFillTerminal)) return ERROR_INSTANCE;
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(INSTANCEOF, AUTO_FILL);
        mv.visitJumpInsn(IFNE, lTermOk);
        mv.visitFieldInsn(GETSTATIC, TRANSFER, "ERROR_INSTANCE", "L" + TRANSFER_ERROR + ";");
        mv.visitInsn(ARETURN);

        mv.visitLabel(lTermOk);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, AUTO_FILL);
        mv.visitVarInsn(ASTORE, 7); // term

        // if (!term.isSmartSearch() && !doTransfer) return null;
        mv.visitVarInsn(ALOAD, 7);
        mv.visitMethodInsn(INVOKEINTERFACE, AUTO_FILL, "isSmartSearch", "()Z", true);
        mv.visitJumpInsn(IFNE, lProceed);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitJumpInsn(IFNE, lProceed);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);

        mv.visitLabel(lProceed);
        mv.visitFrame(F_APPEND, 1, new Object[] { AUTO_FILL }, 0, null);
        mv.visitTypeInsn(NEW, "java/util/HashSet");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 8); // exactStored

        mv.visitTypeInsn(NEW, "java/util/HashSet");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 9); // looseItems

        mv.visitTypeInsn(NEW, "java/util/HashMap");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 10); // byItem

        // for (ItemStack s : player.getInventory().getNonEquipmentItems()) accountAvailable(...)
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, PLAYER, "getInventory", "()L" + INVENTORY + ";", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, INVENTORY, "getNonEquipmentItems", "()Lnet/minecraft/core/NonNullList;", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "iterator", "()Ljava/util/Iterator;", false);
        mv.visitVarInsn(ASTORE, 11);

        mv.visitLabel(lInvLoop);
        mv.visitFrame(F_FULL, 12, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 11);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lInvDone);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, ITEM_STACK);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitVarInsn(ALOAD, 10);
        mv.visitMethodInsn(INVOKESTATIC, TRANSFER, "accountAvailable", "(L" + ITEM_STACK + ";Ljava/util/Set;Ljava/util/Set;Ljava/util/Map;)V", false);
        mv.visitJumpInsn(GOTO, lInvLoop);

        mv.visitLabel(lInvDone);
        mv.visitFrame(F_CHOP, 1, null, 0, null);
        // List<TerminalItemStack> storedItems = term.getStoredItems();
        mv.visitVarInsn(ALOAD, 7);
        mv.visitMethodInsn(INVOKEINTERFACE, AUTO_FILL, "getStoredItems", "()Ljava/util/List;", true);
        mv.visitVarInsn(ASTORE, 11);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitJumpInsn(IFNULL, lStoredDone);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 12);

        mv.visitLabel(lStoredLoop);
        mv.visitFrame(F_FULL, 13, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lStoredDone);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, TERM_STACK);
        mv.visitVarInsn(ASTORE, 13);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitJumpInsn(IFNULL, lStoredNext);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitMethodInsn(INVOKEVIRTUAL, TERM_STACK, "getQuantity", "()J", false);
        mv.visitInsn(LCONST_0);
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFLE, lStoredNext);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitMethodInsn(INVOKEVIRTUAL, TERM_STACK, "getStack", "()L" + ITEM_STACK + ";", false);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitVarInsn(ALOAD, 10);
        mv.visitMethodInsn(INVOKESTATIC, TRANSFER, "accountAvailable", "(L" + ITEM_STACK + ";Ljava/util/Set;Ljava/util/Set;Ljava/util/Map;)V", false);
        mv.visitLabel(lStoredNext);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitJumpInsn(GOTO, lStoredLoop);

        mv.visitLabel(lStoredDone);
        mv.visitFrame(F_FULL, 11, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map"
        }, 0, new Object[] {});
        // List<Ingredient> recipeIngredients = List.of();
        mv.visitMethodInsn(INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true);
        mv.visitVarInsn(ASTORE, 11);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, lAfterIngs);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false);
        mv.visitJumpInsn(IFNULL, lAfterIngs);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false);
        mv.visitMethodInsn(INVOKEINTERFACE, RECIPE, "placementInfo", "()L" + PLACEMENT_INFO + ";", true);
        mv.visitJumpInsn(IFNULL, lAfterIngs);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false);
        mv.visitMethodInsn(INVOKEINTERFACE, RECIPE, "placementInfo", "()L" + PLACEMENT_INFO + ";", true);
        mv.visitMethodInsn(INVOKEVIRTUAL, PLACEMENT_INFO, "ingredients", "()Ljava/util/List;", false);
        mv.visitVarInsn(ASTORE, 11);

        mv.visitLabel(lAfterIngs);
        mv.visitFrame(F_APPEND, 1, new Object[] { "java/util/List" }, 0, null);
        // List<IRecipeSlotView> missing = new ArrayList<>();
        mv.visitTypeInsn(NEW, "java/util/ArrayList");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 12);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEINTERFACE, SLOT_VIEWS, "getSlotViews", "()Ljava/util/List;", true);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 13);

        mv.visitLabel(lSlotLoop);
        mv.visitFrame(F_FULL, 14, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List", "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 13);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lAfterSlots);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, SLOT_VIEW);
        mv.visitVarInsn(ASTORE, 14); // view
        mv.visitVarInsn(ALOAD, 14);
        mv.visitMethodInsn(INVOKEINTERFACE, SLOT_VIEW, "getRole", "()L" + ING_ROLE + ";", true);
        mv.visitVarInsn(ASTORE, 15); // role
        mv.visitVarInsn(ALOAD, 15);
        mv.visitFieldInsn(GETSTATIC, ING_ROLE, "INPUT", "L" + ING_ROLE + ";");
        mv.visitJumpInsn(IF_ACMPEQ, lSlotOkRole);
        mv.visitVarInsn(ALOAD, 15);
        mv.visitFieldInsn(GETSTATIC, ING_ROLE, "CRAFTING_STATION", "L" + ING_ROLE + ";");
        mv.visitJumpInsn(IF_ACMPNE, lSlotNext);

        mv.visitLabel(lSlotOkRole);
        mv.visitFrame(F_FULL, 16, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List",
            "java/util/Iterator", SLOT_VIEW, ING_ROLE
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 14);
        mv.visitFieldInsn(GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;");
        mv.visitMethodInsn(INVOKEINTERFACE, SLOT_VIEW, "getIngredients", "(L" + IING_TYPE + ";)Ljava/util/stream/Stream;", true);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;", true);
        mv.visitVarInsn(ASTORE, 16); // list
        mv.visitVarInsn(ALOAD, 16);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        mv.visitJumpInsn(IFNE, lSlotNext);

        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ISTORE, 17); // found
        mv.visitVarInsn(ALOAD, 16);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 18);

        mv.visitLabel(lReqLoop);
        mv.visitFrame(F_FULL, 19, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List",
            "java/util/Iterator", SLOT_VIEW, ING_ROLE, "java/util/List", INTEGER, "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitVarInsn(ALOAD, 18);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lReqLoopEnd);
        mv.visitVarInsn(ALOAD, 18);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, ITEM_STACK);
        mv.visitVarInsn(ASTORE, 19); // req
        mv.visitVarInsn(ALOAD, 19);
        mv.visitJumpInsn(IFNULL, lReqNext);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
        mv.visitJumpInsn(IFNE, lReqNext);

        // 1. exactStored.contains(new StoredItemStack(req))
        mv.visitVarInsn(ALOAD, 8);
        mv.visitTypeInsn(NEW, STORED_STACK);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitMethodInsn(INVOKESPECIAL, STORED_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true);
        mv.visitJumpInsn(IFNE, lReqFound);

        // 2. req.getComponentsPatch().isEmpty() && looseItems.contains(req.getItem())
        mv.visitLabel(lReqCheckLoose);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getComponentsPatch", "()L" + DATA_COMP_PATCH + ";", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, DATA_COMP_PATCH, "isEmpty", "()Z", false);
        mv.visitJumpInsn(IFEQ, lReqCheckDmg);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true);
        mv.visitJumpInsn(IFNE, lReqFound);

        // 3. req.isDamageableItem() -> matchesAnyIngredient(req, cands, recipeIngredients)
        mv.visitLabel(lReqCheckDmg);
        mv.visitFrame(F_APPEND, 1, new Object[] { ITEM_STACK }, 0, null);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "isDamageableItem", "()Z", false);
        mv.visitJumpInsn(IFEQ, lReqNext);
        mv.visitVarInsn(ALOAD, 10);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/util/List");
        mv.visitVarInsn(ASTORE, 20);
        mv.visitVarInsn(ALOAD, 20);
        mv.visitJumpInsn(IFNULL, lReqNext);
        mv.visitVarInsn(ALOAD, 19);
        mv.visitVarInsn(ALOAD, 20);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitMethodInsn(INVOKESTATIC, TRANSFER, "matchesAnyIngredient", "(L" + ITEM_STACK + ";Ljava/util/List;Ljava/util/List;)Z", false);
        mv.visitJumpInsn(IFEQ, lReqNext);

        mv.visitLabel(lReqFound);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitInsn(ICONST_1);
        mv.visitVarInsn(ISTORE, 17);
        mv.visitJumpInsn(GOTO, lReqLoopEnd);

        mv.visitLabel(lReqNext);
        mv.visitFrame(F_FULL, 19, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List",
            "java/util/Iterator", SLOT_VIEW, ING_ROLE, "java/util/List", INTEGER, "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitJumpInsn(GOTO, lReqLoop);

        mv.visitLabel(lReqLoopEnd);
        mv.visitFrame(F_FULL, 18, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List",
            "java/util/Iterator", SLOT_VIEW, ING_ROLE, "java/util/List", INTEGER
        }, 0, new Object[] {});
        mv.visitVarInsn(ILOAD, 17);
        mv.visitJumpInsn(IFNE, lSlotNext);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitVarInsn(ALOAD, 14);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);

        mv.visitLabel(lSlotNext);
        mv.visitFrame(F_FULL, 14, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List", "java/util/Iterator"
        }, 0, new Object[] {});
        mv.visitJumpInsn(GOTO, lSlotLoop);

        mv.visitLabel(lAfterSlots);
        mv.visitFrame(F_FULL, 13, new Object[] {
            TRANSFER, MENU, RECIPE_HOLDER, SLOT_VIEWS, PLAYER, INTEGER, INTEGER,
            AUTO_FILL, "java/util/Set", "java/util/Set", "java/util/Map", "java/util/List", "java/util/List"
        }, 0, new Object[] {});
        // if (doTransfer && recipe != null && recipe.id() != null) { ... term.sendMessage(compound); }
        mv.visitVarInsn(ILOAD, 6);
        mv.visitJumpInsn(IFEQ, lAfterSend);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, lAfterSend);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, RECIPE_HOLDER, "id", "()L" + RESOURCE_KEY + ";", false);
        mv.visitJumpInsn(IFNULL, lAfterSend);
        mv.visitTypeInsn(NEW, COMPOUND_TAG);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, COMPOUND_TAG, "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 13);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitLdcInsn("fill");
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, RECIPE_HOLDER, "id", "()L" + RESOURCE_KEY + ";", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, RESOURCE_KEY, "identifier", "()L" + IDENTIFIER + ";", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, IDENTIFIER, "toString", "()Ljava/lang/String;", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, COMPOUND_TAG, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", false);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitMethodInsn(INVOKEINTERFACE, AUTO_FILL, "sendMessage", "(L" + COMPOUND_TAG + ";)V", true);

        mv.visitLabel(lAfterSend);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        // if (!missing.isEmpty()) return new TransferWarning(helper.createUserErrorForMissingSlots(...));
        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        mv.visitJumpInsn(IFNE, lRetNull);
        mv.visitTypeInsn(NEW, TRANSFER_WARN);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, TRANSFER, "helper", "L" + TRANSFER_HELPER + ";");
        mv.visitLdcInsn("tooltip.toms_storage.items_missing");
        mv.visitMethodInsn(INVOKESTATIC, COMPONENT, "translatable", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEINTERFACE, TRANSFER_HELPER, "createUserErrorForMissingSlots",
            "(L" + COMPONENT + ";Ljava/util/Collection;)L" + TRANSFER_ERROR + ";", true);
        mv.visitMethodInsn(INVOKESPECIAL, TRANSFER_WARN, "<init>", "(L" + TRANSFER_ERROR + ";)V", false);
        mv.visitInsn(ARETURN);

        mv.visitLabel(lRetNull);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // accountAvailable(ItemStack, Set, Set, Map)
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "accountAvailable",
            "(L" + ITEM_STACK + ";Ljava/util/Set;Ljava/util/Set;Ljava/util/Map;)V",
            "(L" + ITEM_STACK + ";Ljava/util/Set<L" + STORED_STACK + ";>;Ljava/util/Set<L" + ITEM + ";>;Ljava/util/Map<L" + ITEM + ";Ljava/util/List<L" + ITEM_STACK + ";>;>;)V",
            null);
        mv.visitCode();
        Label lAccRet = new Label();
        Label lAccHaveList = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, lAccRet);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
        mv.visitJumpInsn(IFNE, lAccRet);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, DATA_COMPONENTS, "CUSTOM_NAME", "L" + DATA_COMP_TYPE + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "has", "(L" + DATA_COMP_TYPE + ";)Z", false);
        mv.visitJumpInsn(IFNE, lAccRet);

        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(NEW, STORED_STACK);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, STORED_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);

        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);

        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/util/List");
        mv.visitVarInsn(ASTORE, 5);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitJumpInsn(IFNONNULL, lAccHaveList);
        mv.visitTypeInsn(NEW, "java/util/ArrayList");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitVarInsn(ASTORE, 5);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        mv.visitInsn(POP);

        mv.visitLabel(lAccHaveList);
        mv.visitFrame(F_APPEND, 2, new Object[] { ITEM, "java/util/List" }, 0, null);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);

        mv.visitLabel(lAccRet);
        mv.visitFrame(F_CHOP, 2, null, 0, null);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // matchesAnyIngredient(ItemStack, List, List)
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "matchesAnyIngredient",
            "(L" + ITEM_STACK + ";Ljava/util/List;Ljava/util/List;)Z",
            "(L" + ITEM_STACK + ";Ljava/util/List<L" + ITEM_STACK + ";>;Ljava/util/List<L" + INGREDIENT + ";>;)Z",
            null);
        mv.visitCode();
        Label lIngLoop = new Label();
        Label lCandLoop = new Label();
        Label lIngNext = new Label();
        Label lFalse = new Label();

        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 3);

        mv.visitLabel(lIngLoop);
        mv.visitFrame(F_APPEND, 1, new Object[] { "java/util/Iterator" }, 0, null);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lFalse);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, INGREDIENT);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitJumpInsn(IFNULL, lIngNext);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, INGREDIENT, "test", "(L" + ITEM_STACK + ";)Z", false);
        mv.visitJumpInsn(IFEQ, lIngNext);

        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 5);

        mv.visitLabel(lCandLoop);
        mv.visitFrame(F_APPEND, 2, new Object[] { INGREDIENT, "java/util/Iterator" }, 0, null);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, lIngNext);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, ITEM_STACK);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitMethodInsn(INVOKEVIRTUAL, INGREDIENT, "test", "(L" + ITEM_STACK + ";)Z", false);
        mv.visitJumpInsn(IFEQ, lCandLoop);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);

        mv.visitLabel(lIngNext);
        mv.visitFrame(F_FULL, 4, new Object[] { ITEM_STACK, "java/util/List", "java/util/List", "java/util/Iterator" }, 0, new Object[] {});
        mv.visitJumpInsn(GOTO, lIngLoop);

        mv.visitLabel(lFalse);
        mv.visitFrame(F_CHOP, 1, null, 0, null);
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // registerTransferHandlers
        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "registerTransferHandlers", "(L" + TRANSFER_REG + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(NEW, TRANSFER);
        mv.visitInsn(DUP);
        mv.visitLdcInsn(Type.getType("L" + CRAFT_TERM_MENU + ";"));
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEINTERFACE, TRANSFER_REG, "getTransferHelper", "()L" + TRANSFER_HELPER + ";", true);
        mv.visitMethodInsn(INVOKESPECIAL, TRANSFER, "<init>", "(Ljava/lang/Class;L" + TRANSFER_HELPER + ";)V", false);
        mv.visitFieldInsn(GETSTATIC, RECIPE_TYPES, "CRAFTING", "L" + IRECIPE_HOLDER_TYPE + ";");
        mv.visitMethodInsn(INVOKEINTERFACE, TRANSFER_REG, "addRecipeTransferHandler", "(L" + TRANSFER_HANDLER + ";L" + IRECIPE_TYPE + ";)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // bridge transferRecipe
        mv = cw.visitMethod(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "transferRecipe",
            "(L" + MENU + ";Ljava/lang/Object;L" + SLOT_VIEWS + ";L" + PLAYER + ";ZZ)L" + TRANSFER_ERROR + ";", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitTypeInsn(CHECKCAST, RECIPE_HOLDER);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ILOAD, 5);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSFER, "transferRecipe",
            "(L" + MENU + ";L" + RECIPE_HOLDER + ";L" + SLOT_VIEWS + ";L" + PLAYER + ";ZZ)L" + TRANSFER_ERROR + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // <clinit>
        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, INTERNAL_ERR);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, INTERNAL_ERR, "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, TRANSFER, "ERROR_INSTANCE", "L" + TRANSFER_ERROR + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static void verifyClass(String name, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        if (cn.version > 69) {
            throw new IllegalStateException(name + " class major version > 69: " + cn.version);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + name + ": " + m.name + ":" + m.desc);
            }
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        Path screenIn = Path.of(args[0]);
        Path outDir = Path.of(args[1]);
        Files.createDirectories(outDir);

        Map<String, byte[]> classes = new LinkedHashMap<>();
        classes.put(SCREEN + ".class", patchAbstractStorageTerminalScreen(Files.readAllBytes(screenIn)));
        classes.put(FAKE_SLOT + ".class", buildFakeSlot());
        classes.put(JEI_HANDLER + ".class", buildJEIHandler());
        classes.put(CLICKABLE + ".class", buildCraftingClickableHandler());
        classes.put(EXCLUSION + ".class", buildExclusionAreaHandler());
        classes.put(BOX_COLLECTOR + ".class", buildBoxCollector());
        classes.put(SEARCH_SYNC + ".class", buildSearchSyncHandler());
        classes.put(GHOST + ".class", buildGhostIngredientHandler());
        classes.put(SLOT_TARGET + ".class", buildSlotTarget());
        classes.put(TRANSFER + ".class", buildTransferHandler());
        classes.put(INTERNAL_ERR + ".class", buildInternalError());
        classes.put(TRANSFER_WARN + ".class", buildTransferWarning());

        for (Map.Entry<String, byte[]> e : classes.entrySet()) {
            verifyClass(e.getKey(), e.getValue());
            Path dest = outDir.resolve(e.getKey());
            Files.createDirectories(dest.getParent());
            Files.write(dest, e.getValue());
        }
        System.out.println("GENERATED_AND_VERIFIED=" + classes.size());
    }
}
"""

EXPECTED_ENTRIES = [
    "com/tom/storagemod/screen/AbstractStorageTerminalScreen$OalgoFakeSlot.class",
    "com/tom/storagemod/jei/JEIHandler.class",
    "com/tom/storagemod/jei/JEIHandler$CraftingClickableHandler.class",
    "com/tom/storagemod/jei/JEIHandler$ExclusionAreaHandler.class",
    "com/tom/storagemod/jei/JEIHandler$BoxCollector.class",
    "com/tom/storagemod/jei/JEIHandler$SearchSyncHandler.class",
    "com/tom/storagemod/jei/JeiGhostIngredientHandler.class",
    "com/tom/storagemod/jei/JeiGhostIngredientHandler$SlotTarget.class",
    "com/tom/storagemod/jei/CraftingTerminalTransferHandler.class",
    "com/tom/storagemod/jei/CraftingTerminalTransferHandler$InternalError.class",
    "com/tom/storagemod/jei/CraftingTerminalTransferHandler$TransferWarning.class",
]

SCREEN_ENTRY = "com/tom/storagemod/screen/AbstractStorageTerminalScreen.class"


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if SCREEN_ENTRY not in names:
            raise RuntimeError(f"Missing {SCREEN_ENTRY} in {jar_path}")
        for entry in EXPECTED_ENTRIES:
            if entry not in names:
                return False
        screen_bytes = zf.read(SCREEN_ENTRY)
        if b"oalgo$fakeWidget" not in screen_bytes or b"oalgo$fakeSlot" not in screen_bytes:
            return False
        jei_bytes = zf.read("com/tom/storagemod/jei/JEIHandler.class")
        if MARKER_FIELD.encode("ascii") not in jei_bytes:
            return False
        return True


def rewrite_with_additions(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    write_zip_entry(zout, info, data)
                for name in sorted(replacements):
                    if name in seen:
                        continue
                    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o100644 << 16
                    write_zip_entry(zout, zi, replacements[name])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_generator(screen_bytes: bytes, work_dir: Path, java_exe: str, javac_exe: str, asm_cp: str) -> dict[str, bytes]:
    gen_dir = work_dir / "gen"
    out_dir = work_dir / "out"
    gen_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    src_file = gen_dir / "TomsJeiAsmPatcher.java"
    if not src_file.exists():
        src_file.write_text(JAVA_GENERATOR, encoding="utf-8")
        proc = subprocess.run(
            [javac_exe, "-cp", asm_cp, "-d", str(gen_dir), str(src_file)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")

    screen_file = work_dir / "AbstractStorageTerminalScreen.class"
    screen_file.write_bytes(screen_bytes)
    cp = f"{gen_dir}{os.pathsep}{asm_cp}"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "TomsJeiAsmPatcher", str(screen_file), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"TomsJeiAsmPatcher failed:\n{proc.stdout}\n{proc.stderr}")

    replacements: dict[str, bytes] = {}
    for p in out_dir.rglob("*.class"):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()
    return replacements


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR_NAME
            if not cand.is_file():
                raise FileNotFoundError(f"{TARGET_JAR_NAME} not found in {p}")
            out.append(cand)
        elif p.is_file():
            out.append(p)
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Tom's Simple Storage 2.13.0 JEI plugin & NBT/durability preview.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0=patched, 1=pending, 2=error)")
    mode.add_argument("--apply", action="store_true", help="Apply idempotently (exit 0=ok, 2=error)")
    ap.add_argument("targets", nargs="+", help="Path(s) to Storage-Addons-Suite-26.4.jar or mods directory")
    args = ap.parse_args()

    try:
        targets = resolve_targets(args.targets)
        if args.check:
            pending = 0
            for jar_path in targets:
                ok = check_jar(jar_path)
                print(f"{'PATCHED' if ok else 'PENDING'}: {jar_path}")
                if not ok:
                    pending += 1
            return 0 if pending == 0 else 1

        javac_exe, java_exe = find_java_tools()
        asm_cp = find_asm_classpath()
        with tempfile.TemporaryDirectory(prefix="toms_jei_patch_") as td:
            work_dir = Path(td)
            for jar_path in targets:
                if check_jar(jar_path):
                    print(f"ALREADY_PATCHED: {jar_path} (sha256={sha256_file(jar_path)})")
                    continue
                with zipfile.ZipFile(jar_path, "r") as zf:
                    screen_bytes = zf.read(SCREEN_ENTRY)
                replacements = run_generator(screen_bytes, work_dir, java_exe, javac_exe, asm_cp)
                rewrite_with_additions(jar_path, replacements)
                if not check_jar(jar_path):
                    raise RuntimeError(f"Post-apply verification failed for {jar_path}")
                print(f"APPLIED ({len(replacements)} classes): {jar_path} (sha256={sha256_file(jar_path)})")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
