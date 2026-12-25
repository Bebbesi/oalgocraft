#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing Sophisticated Backpacks & Storage stuck items on MC 26.4 (#3571).

Root cause (`net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase.class`):
1. `StorageScreenBase` shadows `AbstractContainerScreen` with `private boolean isQuickCrafting`
   and `private final Set<Slot> customQuickCraftSlots`, setting `this.isQuickCrafting = true`
   inside `superMouseClicked(...)` whenever `!menu.getCarried().isEmpty()`.
2. `StorageScreenBase.mouseReleased(MouseButtonEvent)` still calls `super.mouseReleased(event)`
   (`AbstractContainerScreen.mouseReleased`), which NEVER resets `StorageScreenBase.isQuickCrafting`
   to `false` (deadlocking all future clicks), uses stale MC 26.4 `SlotWidget`s stuck at `(0,0)`,
   never flushes `customQuickCraftSlots`, and bypasses `StorageScreenBase.slotClicked(Slot, ...)`.
3. `StorageScreenBase.keyPressed(KeyEvent)` also falls through to `AbstractContainerScreen.keyPressed`
   (stale `SlotWidget`), breaking `Q`/`F`/`1-9` hotkeys on backpack slots.

Fixes (`Sophisticated-Suite-26.4.jar`, `merged-suites-v4`):
- **Fix A:** Replaces `super.mouseReleased(event)` in `StorageScreenBase.mouseReleased` with
  `this.oalgo$superMouseReleased(event)` handling child release, `doubleclick` `PICKUP_ALL`,
  button mismatch abort, `skipNextRelease`, `customQuickCraftSlots` drag-distribute (`QUICK_CRAFT`),
  normal carried-item drop (`CLONE`/`QUICK_MOVE`/`PICKUP`), and always resetting `isQuickCrafting = false`
  and `customQuickCraftSlots.clear()`.
- **Fix B:** Overrides `protected void slotClicked(SlotWidget, int, int, ContainerInput)` to
  forward to `this.slotClicked(Slot, int, int, ContainerInput)`.
- **Fix C:** Intercepts `keyDrop` (`THROW`), `keySwapOffhand` (`SWAP 40`), and `keyHotbarSlots[0..8]`
  (`SWAP i`) on `this.hoveredSlot` in `StorageScreenBase.keyPressed(KeyEvent)` when `!isTextBoxFocused()`.

OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier` + real JVM `-Xverify:all` check).
Preserves `ZIP_STORED` on all nested `.jar` entries.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Sophisticated-Suite-26.4.jar")
TARGET_CLASS = "net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase.class"
TARGET_CLASSES = (
    "net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase.class",
    "net/p3pp3rf1y/sophisticatedcore/client/gui/SettingsScreen.class",
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSophisticatedMouseRelease {
    private static final String OWNER = "net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase";
    private static final String SETTINGS_OWNER = "net/p3pp3rf1y/sophisticatedcore/client/gui/SettingsScreen";
    private static final String SUPER_OWNER = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    private static final String MOUSE_EVT = "net/minecraft/client/input/MouseButtonEvent";
    private static final String KEY_EVT = "net/minecraft/client/input/KeyEvent";
    private static final String SLOT = "net/minecraft/world/inventory/Slot";
    private static final String SLOT_WIDGET = "net/minecraft/client/gui/components/inventory/SlotWidget";
    private static final String SLOT_GROUP = "net/minecraft/client/gui/components/inventory/SlotGroup";
    private static final String CONTAINER_INPUT = "net/minecraft/world/inventory/ContainerInput";
    private static final String MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String OPTIONS = "net/minecraft/client/Options";
    private static final String KEY_MAPPING = "net/minecraft/client/KeyMapping";
    private static final String PLAYER = "net/minecraft/client/player/LocalPlayer";
    private static final String INPUT_TYPE = "com/mojang/blaze3d/platform/InputConstants$Type";
    private static final String INPUT_KEY = "com/mojang/blaze3d/platform/InputConstants$Key";
    private static final String GUI_LISTENER = "net/minecraft/client/gui/components/events/GuiEventListener";

    private static final String MOUSE_REL_DESC = "(L" + MOUSE_EVT + ";)Z";
    private static final String KEY_PRESS_DESC = "(L" + KEY_EVT + ";)Z";
    private static final String SLOT_CLICK_DESC = "(L" + SLOT + ";IIL" + CONTAINER_INPUT + ";)V";
    private static final String WIDGET_CLICK_DESC = "(L" + SLOT_WIDGET + ";IIL" + CONTAINER_INPUT + ";)V";

    private static final String SUPER_REL_HELPER = "oalgo$superMouseReleased";
    private static final String KEY_HELPER = "oalgo$handleHoveredSlotKey";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, true), 0);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static MethodNode findContainerEventLambda(ClassNode cn) {
        String expectedDesc = "(L" + MOUSE_EVT + ";ZL" + GUI_LISTENER + ";)Ljava/lang/Boolean;";
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$containerEventHandlerMouseClicked") && expectedDesc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasSlotGroupGuard(MethodNode mn) {
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.INSTANCEOF && SLOT_GROUP.equals(t.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void injectSlotGroupGuard(String owner, MethodNode mn) {
        if (mn == null) {
            throw new IllegalStateException("Missing lambda$containerEventHandlerMouseClicked in " + owner);
        }
        if (hasSlotGroupGuard(mn)) {
            return;
        }
        LabelNode retFalse = new LabelNode();
        LabelNode cont = new LabelNode();
        Object[] locals = new Object[]{owner, MOUSE_EVT, Opcodes.INTEGER, GUI_LISTENER};
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_GROUP));
        guard.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_WIDGET));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(retFalse);
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        mn.instructions.insert(guard);
    }

    private static boolean isV1Patched(ClassNode cn) {
        return findMethod(cn, SUPER_REL_HELPER, MOUSE_REL_DESC) != null
            && findMethod(cn, KEY_HELPER, KEY_PRESS_DESC) != null
            && findMethod(cn, "slotClicked", WIDGET_CLICK_DESC) != null;
    }

    private static boolean isPatched(ClassNode cn) {
        if (OWNER.equals(cn.name)) {
            return isV1Patched(cn) && hasSlotGroupGuard(findContainerEventLambda(cn));
        }
        if (SETTINGS_OWNER.equals(cn.name)) {
            return hasSlotGroupGuard(findContainerEventLambda(cn));
        }
        throw new IllegalStateException("Unexpected class: " + cn.name);
    }

    private static MethodNode buildSuperMouseReleased() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, SUPER_REL_HELPER, MOUSE_REL_DESC, null, null);
        InsnList il = mn.instructions;

        // Locals:
        // 0: this (OWNER)
        // 1: event (MOUSE_EVT)
        // 2: childOpt (Optional) / reused as slot (SLOT)
        // Wait: keep dedicated non-overlapping locals for crystal-clear F_NEW frames!
        // 0: OWNER
        // 1: MOUSE_EVT
        // 2: java/util/Optional (childOpt)
        // 3: SLOT (slot)
        // 4: INTEGER (slotId)
        // 5: INTEGER (clickButton)
        // 6: java/util/Iterator (it) OR INPUT_KEY / INTEGER / CONTAINER_INPUT inside narrow blocks

        // this.setDragging(false);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "setDragging", "(Z)V", false));

        // Optional<GuiEventListener> childOpt = this.getChildAt(event.x(), event.y());
        // if (childOpt.isPresent()) ((GuiEventListener) childOpt.get()).mouseReleased(event);
        LabelNode afterChild = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "x", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "y", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getChildAt", "(DD)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterChild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, GUI_LISTENER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GUI_LISTENER, "mouseReleased", MOUSE_REL_DESC, true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(afterChild);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{OWNER, MOUSE_EVT, "java/util/Optional"}, 0, new Object[]{}));

        // Slot slot = this.getHoveredSlot(event.x(), event.y());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "x", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "y", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getHoveredSlot", "(DD)L" + SLOT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // int slotId = slot != null ? slot.index : (this.hasClickedOutside(event.x(), event.y(), this.leftPos, this.topPos) ? -999 : -1);
        LabelNode slotNull = new LabelNode();
        LabelNode outsideFalse = new LabelNode();
        LabelNode afterSlotId = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, slotNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, afterSlotId));

        il.add(slotNull);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{OWNER, MOUSE_EVT, "java/util/Optional", SLOT}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "x", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "y", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "leftPos", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "topPos", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "hasClickedOutside", "(DDII)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, outsideFalse));
        il.add(new IntInsnNode(Opcodes.SIPUSH, -999));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, afterSlotId));

        il.add(outsideFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{OWNER, MOUSE_EVT, "java/util/Optional", SLOT}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(afterSlotId);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{OWNER, MOUSE_EVT, "java/util/Optional", SLOT, Opcodes.INTEGER}, 0, new Object[]{}));

        // int clickButton = getContainerClickButton(event.button());
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "button", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "getContainerClickButton", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        Object[] base6 = new Object[]{OWNER, MOUSE_EVT, "java/util/Optional", SLOT, Opcodes.INTEGER, Opcodes.INTEGER};

        // 1. Double-click PICKUP_ALL
        LabelNode afterDoubleClick = new LabelNode();
        LabelNode skipPickupAllCall = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, afterDoubleClick));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "doubleclick", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterDoubleClick));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNE, afterDoubleClick));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "menu", "L" + MENU + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MENU, "canTakeItemForPickAll", "(L" + ITEM_STACK + ";L" + SLOT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterDoubleClick));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "hasShiftDown", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, skipPickupAllCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "PICKUP_ALL", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));

        il.add(skipPickupAllCall);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "doubleclick", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "customQuickCraftSlots", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(afterDoubleClick);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));

        // 2. Button mismatch abort
        LabelNode afterMismatch = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterMismatch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "quickCraftingButton", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "button", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, afterMismatch));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "customQuickCraftSlots", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "skipNextRelease", "Z"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(afterMismatch);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));

        // 3. Skip-next-release
        LabelNode afterSkipNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "skipNextRelease", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterSkipNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "skipNextRelease", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(afterSkipNext);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));

        // 4. Drag-distribute (isQuickCrafting && !customQuickCraftSlots.isEmpty())
        LabelNode afterDragDist = new LabelNode();
        LabelNode doDragDist = new LabelNode();
        LabelNode dragLoop = new LabelNode();
        LabelNode dragLoopEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterDragDist));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "customQuickCraftSlots", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, afterDragDist));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "menu", "L" + MENU + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MENU, "getCarried", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, doDragDist));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "quickCraftingType", "I"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, afterDragDist));

        il.add(doDragDist);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));
        // start QUICK_CRAFT
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new IntInsnNode(Opcodes.SIPUSH, -999));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "quickCraftingType", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MENU, "getQuickcraftMask", "(II)I", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "QUICK_CRAFT", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));

        // iterate customQuickCraftSlots
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "customQuickCraftSlots", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        Object[] dragLocals = new Object[]{
            OWNER, MOUSE_EVT, "java/util/Optional", SLOT, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"
        };
        il.add(dragLoop);
        il.add(new FrameNode(Opcodes.F_NEW, dragLocals.length, dragLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, dragLoopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "quickCraftingType", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MENU, "getQuickcraftMask", "(II)I", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "QUICK_CRAFT", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));
        il.add(new JumpInsnNode(Opcodes.GOTO, dragLoop));

        il.add(dragLoopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, dragLocals.length, dragLocals, 0, new Object[]{}));
        // end QUICK_CRAFT
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new IntInsnNode(Opcodes.SIPUSH, -999));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "quickCraftingType", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MENU, "getQuickcraftMask", "(II)I", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "QUICK_CRAFT", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "customQuickCraftSlots", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(afterDragDist);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));

        // 5. Normal carried-item drop (!this.menu.getCarried().isEmpty() && slotId != -1)
        LabelNode finishCleanup = new LabelNode();
        LabelNode notPick = new LabelNode();
        LabelNode notQuickMove = new LabelNode();
        LabelNode doDropClick = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "menu", "L" + MENU + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MENU, "getCarried", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, finishCleanup));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, finishCleanup));

        // check isPick
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "minecraft", "L" + MINECRAFT + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, notPick));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "minecraft", "L" + MINECRAFT + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "player", "L" + PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, notPick));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "minecraft", "L" + MINECRAFT + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "player", "L" + PLAYER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "hasInfiniteMaterials", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notPick));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "minecraft", "L" + MINECRAFT + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "options", "L" + OPTIONS + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OPTIONS, "keyPickItem", "L" + KEY_MAPPING + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, INPUT_TYPE, "MOUSE", "L" + INPUT_TYPE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "button", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INPUT_TYPE, "getOrCreate", "(I)L" + INPUT_KEY + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KEY_MAPPING, "isActiveAndMatches", "(L" + INPUT_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notPick));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "CLONE", "L" + CONTAINER_INPUT + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, doDropClick));

        il.add(notPick);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new IntInsnNode(Opcodes.SIPUSH, -999));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, notQuickMove));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVT, "hasShiftDown", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notQuickMove));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "QUICK_MOVE", "L" + CONTAINER_INPUT + ";"));
        il.add(new JumpInsnNode(Opcodes.GOTO, doDropClick));

        il.add(notQuickMove);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "PICKUP", "L" + CONTAINER_INPUT + ";"));

        il.add(doDropClick);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 1, new Object[]{CONTAINER_INPUT}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));

        // Always reset isQuickCrafting & customQuickCraftSlots before returning true
        il.add(finishCleanup);
        il.add(new FrameNode(Opcodes.F_NEW, base6.length, base6, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "isQuickCrafting", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "customQuickCraftSlots", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        return mn;
    }

    private static MethodNode buildSlotWidgetForwarder() {
        // protected void slotClicked(SlotWidget slotWidget, int slotId, int button, ContainerInput input)
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "slotClicked", WIDGET_CLICK_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode widgetNull = new LabelNode();
        LabelNode afterSlot = new LabelNode();
        LabelNode useSlotId = new LabelNode();
        LabelNode doCall = new LabelNode();

        Object[] base5 = new Object[]{OWNER, SLOT_WIDGET, Opcodes.INTEGER, Opcodes.INTEGER, CONTAINER_INPUT};

        // Slot s = slotWidget != null ? slotWidget.slot() : null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, widgetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_WIDGET, "slot", "()L" + SLOT + ";", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, afterSlot));
        il.add(widgetNull);
        il.add(new FrameNode(Opcodes.F_NEW, base5.length, base5, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));

        il.add(afterSlot);
        il.add(new FrameNode(Opcodes.F_NEW, base5.length, base5, 1, new Object[]{SLOT}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        Object[] withSlot = new Object[]{OWNER, SLOT_WIDGET, Opcodes.INTEGER, Opcodes.INTEGER, CONTAINER_INPUT, SLOT};
        // int idx = s != null ? s.index : slotId;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, useSlotId));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, doCall));
        il.add(useSlotId);
        il.add(new FrameNode(Opcodes.F_NEW, withSlot.length, withSlot, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));

        il.add(doCall);
        il.add(new FrameNode(Opcodes.F_NEW, withSlot.length, withSlot, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildKeyHelper() {
        // private boolean oalgo$handleHoveredSlotKey(KeyEvent event)
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, KEY_HELPER, KEY_PRESS_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode retFalse = new LabelNode();
        LabelNode checkSwap = new LabelNode();
        LabelNode dropNoCtrl = new LabelNode();
        LabelNode doDrop = new LabelNode();
        LabelNode checkHotbar = new LabelNode();
        LabelNode hotbarLoop = new LabelNode();
        LabelNode hotbarNext = new LabelNode();

        // Slot s = this.hoveredSlot; if (s == null || this.minecraft == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "hoveredSlot", "L" + SLOT + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "minecraft", "L" + MINECRAFT + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        // Options opts = this.minecraft.options;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "minecraft", "L" + MINECRAFT + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "options", "L" + OPTIONS + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        Object[] withOpts = new Object[]{OWNER, KEY_EVT, SLOT, OPTIONS};

        // if (opts.keyDrop.matches(event)) { slotClicked(s, s.index, hasControlDown ? 1 : 0, THROW); return true; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OPTIONS, "keyDrop", "L" + KEY_MAPPING + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KEY_MAPPING, "matches", KEY_PRESS_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkSwap));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KEY_EVT, "hasControlDown", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, dropNoCtrl));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.GOTO, doDrop));
        il.add(dropNoCtrl);
        il.add(new FrameNode(Opcodes.F_NEW, withOpts.length, withOpts, 3, new Object[]{OWNER, SLOT, Opcodes.INTEGER}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(doDrop);
        il.add(new FrameNode(Opcodes.F_NEW, withOpts.length, withOpts, 4, new Object[]{OWNER, SLOT, Opcodes.INTEGER, Opcodes.INTEGER}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "THROW", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // if (opts.keySwapOffhand.matches(event)) { slotClicked(s, s.index, 40, SWAP); return true; }
        il.add(checkSwap);
        il.add(new FrameNode(Opcodes.F_NEW, withOpts.length, withOpts, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OPTIONS, "keySwapOffhand", "L" + KEY_MAPPING + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KEY_MAPPING, "matches", KEY_PRESS_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkHotbar));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "SWAP", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // KeyMapping[] hotbar = opts.keyHotbarSlots; for (int i = 0; i < hotbar.length; i++) ...
        il.add(checkHotbar);
        il.add(new FrameNode(Opcodes.F_NEW, withOpts.length, withOpts, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OPTIONS, "keyHotbarSlots", "[L" + KEY_MAPPING + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        Object[] loopLocals = new Object[]{OWNER, KEY_EVT, SLOT, OPTIONS, "[L" + KEY_MAPPING + ";", Opcodes.INTEGER};
        il.add(hotbarLoop);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KEY_MAPPING, "matches", KEY_PRESS_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, hotbarNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "index", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER_INPUT, "SWAP", "L" + CONTAINER_INPUT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "slotClicked", SLOT_CLICK_DESC, false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(hotbarNext);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, hotbarLoop));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{OWNER, KEY_EVT}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static byte[] patchClass(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (isPatched(cn)) {
            return raw;
        }

        if (OWNER.equals(cn.name)) {
            if (!isV1Patched(cn)) {
                // Fix A: replace INVOKESPECIAL AbstractContainerScreen.mouseReleased in StorageScreenBase.mouseReleased
                MethodNode mouseRel = findMethod(cn, "mouseReleased", MOUSE_REL_DESC);
                if (mouseRel == null) {
                    throw new IllegalStateException("Missing mouseReleased in StorageScreenBase");
                }
                int replaced = 0;
                for (AbstractInsnNode n = mouseRel.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m
                            && m.getOpcode() == Opcodes.INVOKESPECIAL
                            && SUPER_OWNER.equals(m.owner)
                            && "mouseReleased".equals(m.name)
                            && MOUSE_REL_DESC.equals(m.desc)) {
                        m.setOpcode(Opcodes.INVOKEVIRTUAL);
                        m.owner = OWNER;
                        m.name = SUPER_REL_HELPER;
                        replaced++;
                    }
                }
                if (replaced != 1) {
                    throw new IllegalStateException("Expected 1 super.mouseReleased call, found " + replaced);
                }

                // Fix C: inject hotkey check right before super.keyPressed(event) in StorageScreenBase.keyPressed
                MethodNode keyPress = findMethod(cn, "keyPressed", KEY_PRESS_DESC);
                if (keyPress == null) {
                    throw new IllegalStateException("Missing keyPressed in StorageScreenBase");
                }
                AbstractInsnNode superKeyCall = null;
                for (AbstractInsnNode n = keyPress.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m
                            && m.getOpcode() == Opcodes.INVOKESPECIAL
                            && SUPER_OWNER.equals(m.owner)
                            && "keyPressed".equals(m.name)
                            && KEY_PRESS_DESC.equals(m.desc)) {
                        AbstractInsnNode p1 = m.getPrevious();
                        AbstractInsnNode p0 = p1 != null ? p1.getPrevious() : null;
                        if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                                && p0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                            superKeyCall = p0;
                            break;
                        }
                    }
                }
                if (superKeyCall == null) {
                    throw new IllegalStateException("Missing super.keyPressed anchor in StorageScreenBase");
                }
                LabelNode fallThrough = new LabelNode();
                InsnList keyGuard = new InsnList();
                keyGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                keyGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "isTextBoxFocused", "()Z", false));
                keyGuard.add(new JumpInsnNode(Opcodes.IFNE, fallThrough));
                keyGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                keyGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                keyGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, KEY_HELPER, KEY_PRESS_DESC, false));
                keyGuard.add(new JumpInsnNode(Opcodes.IFEQ, fallThrough));
                keyGuard.add(new InsnNode(Opcodes.ICONST_1));
                keyGuard.add(new InsnNode(Opcodes.IRETURN));
                keyGuard.add(fallThrough);
                keyGuard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{OWNER, KEY_EVT}, 0, new Object[]{}));
                keyPress.instructions.insertBefore(superKeyCall, keyGuard);

                // Add helper methods + Fix B SlotWidget forwarder
                cn.methods.add(buildSuperMouseReleased());
                cn.methods.add(buildSlotWidgetForwarder());
                cn.methods.add(buildKeyHelper());
            }

            // Fix D: Do not let MC 26.4 SlotGroup/SlotWidget swallow slot clicks in containerEventHandlerMouseClicked
            injectSlotGroupGuard(OWNER, findContainerEventLambda(cn));
        } else if (SETTINGS_OWNER.equals(cn.name)) {
            injectSlotGroupGuard(SETTINGS_OWNER, findContainerEventLambda(cn));
        } else {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Paths.get(args[1]));
        if ("check".equals(mode)) {
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            System.out.println(isPatched(cn) ? "PATCHED" : "NEEDS_PATCH");
            return;
        }
        if ("patch".equals(mode)) {
            byte[] out = patchClass(raw);
            if (Arrays.equals(raw, out)) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            Files.write(Paths.get(args[2]), out);
            System.out.println("PATCHED");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifySoph {
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Class<?> c = Class.forName(name, false, JvmVerifySoph.class.getClassLoader());
            c.getDeclaredMethods();
            System.out.println("VERIFIED:" + c.getName() + " methods=" + c.getDeclaredMethods().length);
        }
    }
}
"""


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\tools\asm"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path.home() / ".gradle" / "caches",
    ]
    jars: dict[str, Path] = {}
    needed = ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-commons-9.", "asm-util-9.")
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            for pref in needed:
                if name.startswith(pref):
                    if pref not in jars or name > jars[pref].name:
                        jars[pref] = p
    missing = [k for k in ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-util-9.") if k not in jars]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars: {missing}")
    return os.pathsep.join(str(p) for p in jars.values())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compile_helper(workdir: Path, asm_cp: str) -> None:
    src = workdir / "PatchSophisticatedMouseRelease.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(
        ["javac", "-cp", asm_cp, str(src)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def run_helper(workdir: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(workdir), asm_cp])
    res = subprocess.run(
        ["java", "-cp", cp, "PatchSophisticatedMouseRelease", *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def check_jar(jar_path: Path, workdir: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, cls_path in enumerate(TARGET_CLASSES):
            cls_in = workdir / f"chk_{i}.class"
            cls_in.write_bytes(zf.read(cls_path))
            if run_helper(workdir, asm_cp, "check", str(cls_in)) != "PATCHED":
                return "NEEDS_PATCH"
    return "PATCHED"


def apply_jar(jar_path: Path, workdir: Path, asm_cp: str) -> str:
    if check_jar(jar_path, workdir, asm_cp) == "PATCHED":
        return "ALREADY_PATCHED"

    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, cls_path in enumerate(TARGET_CLASSES):
            in_cls = workdir / f"in_{i}.class"
            out_cls = workdir / f"out_{i}.class"
            in_cls.write_bytes(zf.read(cls_path))
            res = run_helper(workdir, asm_cp, "patch", str(in_cls), str(out_cls))
            if res == "PATCHED":
                patched_map[cls_path] = out_cls.read_bytes()

    if not patched_map:
        return "ALREADY_PATCHED"

    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_map.get(info.filename, zin.read(info.filename))
            new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
            new_info.compress_type = (
                zipfile.ZIP_STORED if info.filename.endswith(".jar") else info.compress_type
            )
            new_info.external_attr = info.external_attr
            if info.filename in patched_map:
                new_info.date_time = FIXED_ZIP_TIME
            zout.writestr(new_info, data)

    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity check failed: testzip={bad}, bad_jij={bad_jij}")

    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def run_javap_check(jar_path: Path) -> None:
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run(
        ["javap", "-cp", str(jar_path), "-p", "-c", "-v", *cls_names],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap reported Error in {jar_path}")


def run_jvm_verify(jar_path: Path, workdir: Path) -> str:
    mc_client = Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4_client.jar"
    cp_parts = [str(workdir), str(jar_path)]
    if mc_client.exists():
        cp_parts.append(str(mc_client))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        for p in lib_dir.rglob("*.jar"):
            cp_parts.append(str(p))

    src = workdir / "JvmVerifySoph.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(
        ["javac", str(src)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    argfile = workdir / "verify_cp.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(
        [
            "java",
            "-Xverify:all",
            f"@{argfile}",
            "JvmVerifySoph",
            *[c[:-6].replace("/", ".") for c in TARGET_CLASSES],
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if "VerifyError" in res.stdout:
        raise RuntimeError(f"JVM VerifyError:\n{res.stdout}")
    if res.returncode != 0:
        raise RuntimeError(f"JVM verify failed (rc={res.returncode}):\n{res.stdout}")
    return "VERIFIED_ALL"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="soph_mouse_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)

        s1 = wd / "copy1.jar"
        s2 = wd / "copy2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r1_idem = apply_jar(s1, wd, asm_cp)
        h1_idem = sha256_file(s1)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)

        apply_jar(s2, wd, asm_cp)
        h2 = sha256_file(s2)
        det = h1 == h2

        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)

        # Negative test: unrelated class must fail cleanly
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read("net/p3pp3rf1y/sophisticatedcore/SophisticatedCore.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg_cls))
        except subprocess.CalledProcessError:
            neg_ok = True

        print(
            f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and bad is None and not bad_jij):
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

    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="soph_mouse_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
