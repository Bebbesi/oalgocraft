#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for IronsSpellbooks-Suite-26.4.jar
(Wave 4 Slice 15 — deep audit follow-up to v25_s15).

Fixes proven runtime bugs verified in bytecode & MC 26.4 APIs:
  1. `net/acetheeldritchking/cataclysm_spellbooks/spells/evocation/PilferSpell.onCast`:
     In the `else if (!mainhandItem.isEmpty() && ...)` branch, checks `mainhandItem` against
     `ModTag.STICKY_ITEM` instead of `offhandItem` (which is always empty in the `else if`),
     stopping players from stealing sticky-protected mainhand weapons.
  2. `net/acetheeldritchking/aces_spell_utils/spells/ExtendedAbstractSpell`:
     - `getCastStartAnimation()`: guards empty `startAnimations()` before `Random.nextInt(size)`.
     - `getCastFinishAnimation()`: uses `endAnimations()` (not `startAnimations()`) and guards
       empty `endAnimations()` before `Random.nextInt(size)` (fixes IOOBE / bound=0 crash).
  3. `io/redspace/ironsspellbooks/item/SpellBook.lambda$getPages$0`:
     - Null-checks `Style.getColor()` before `.getValue()` (falls back to 0xFFFFFF).
     - Guards `scrollTooltip` removal/reduce against `< 2` lines (stops IOOBE / NoSuchElementException
       when opening a spellbook on a lectern).
  4. `io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu` (`$5.onTake`,
     `doInscription`, `clickMenuButton`):
     - Null-checks `ISpellContainer.get(stack)` via safe helper so missing `SPELL_CONTAINER`
       components never crash with NPE.
  5. `io/redspace/ironsspellbooks/gui/arcane_anvil/ArcaneAnvilMenu.createResult`:
     - Null-checks `ISpellContainer.get(stack)` for scroll & spellbook lookups via safe helpers
       (prevents NPE on malformed scrolls/spellbooks; skips slot upgrades when container is missing).
  6. `mod/azure/azurelib/config/io/FileWatchManager.stopService`:
     - Null-checks `this.service` before calling `close()` (matches `startService()`'s guard).
  7. Asset: nearest-neighbor 4x upscales `assets/irons_spellbooks/textures/entity/shield/shield_trim.png`
     from 16x16 to 64x64 so Tinkers' Construct's `ShieldBannerModifierSpriteSource` (`width / 64`)
     no longer warns `Unable to crop ... texture size is less than 64` (visually identical under
     `RenderTypes.energySwirl` normalized UV sampling).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\IronsSpellbooks-Suite-26.4.jar")

TARGET_CLASSES = (
    "net/acetheeldritchking/cataclysm_spellbooks/spells/evocation/PilferSpell.class",
    "net/acetheeldritchking/aces_spell_utils/spells/ExtendedAbstractSpell.class",
    "io/redspace/ironsspellbooks/item/SpellBook.class",
    "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu.class",
    "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu$5.class",
    "io/redspace/ironsspellbooks/gui/arcane_anvil/ArcaneAnvilMenu.class",
    "mod/azure/azurelib/config/io/FileWatchManager.class",
)

SHIELD_TRIM_PNG = "assets/irons_spellbooks/textures/entity/shield/shield_trim.png"

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4S15Irons {
    static final String M_ATTR = "oalgo$w4s15";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] bytes = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(vcn.name, m);
        }
        return bytes;
    }

    static ClassNode read(Path p) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] patchPilferSpell(ClassNode cn) throws Exception {
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("onCast")) continue;
            int stickyCount = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("com/github/L_Ender/cataclysm/init/ModTag")
                        && fi.name.equals("STICKY_ITEM")) {
                    stickyCount++;
                    if (stickyCount == 2) {
                        AbstractInsnNode prev = n.getPrevious();
                        while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode || prev instanceof FrameNode)) {
                            prev = prev.getPrevious();
                        }
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 8) {
                            vi.var = 9;
                            changed = true;
                        }
                    }
                }
            }
            if (stickyCount != 2) throw new IllegalStateException("Expected 2 STICKY_ITEM checks in PilferSpell.onCast, got " + stickyCount);
        }
        return changed ? writeAndVerify(cn) : null;
    }

    static void addPickAnimHelper(ClassNode cn) {
        String name = "oalgo$pickAnim";
        String desc = "(Ljava/util/List;Lio/redspace/ironsspellbooks/api/util/AnimationHolder;)Lio/redspace/ironsspellbooks/api/util/AnimationHolder;";
        if (hasMethod(cn, name, desc)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = h.instructions;
        LabelNode useFallback = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, useFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, useFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/Random"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Random", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Random", "nextInt", "(I)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "io/redspace/ironsspellbooks/api/util/AnimationHolder"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(useFallback);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", "io/redspace/ironsspellbooks/api/util/AnimationHolder"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 4;
        h.maxLocals = 2;
        cn.methods.add(h);
    }

    static byte[] patchExtendedAbstractSpell(ClassNode cn) throws Exception {
        String hName = "oalgo$pickAnim";
        String hDesc = "(Ljava/util/List;Lio/redspace/ironsspellbooks/api/util/AnimationHolder;)Lio/redspace/ironsspellbooks/api/util/AnimationHolder;";
        if (hasMethod(cn, hName, hDesc)) return null;
        addPickAnimHelper(cn);
        int patched = 0;
        for (MethodNode m : cn.methods) {
            boolean isStart = m.name.equals("getCastStartAnimation") && m.desc.equals("()Lio/redspace/ironsspellbooks/api/util/AnimationHolder;");
            boolean isEnd = m.name.equals("getCastFinishAnimation") && m.desc.equals("()Lio/redspace/ironsspellbooks/api/util/AnimationHolder;");
            if (!isStart && !isEnd) continue;
            String flagName = isStart ? "hasRandomStartAnim" : "hasRandomEndAnim";
            String listName = isStart ? "startAnimations" : "endAnimations";
            String superName = m.name;
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            if (m.localVariables != null) m.localVariables.clear();
            InsnList il = m.instructions;
            LabelNode useSuper = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, flagName, "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, useSuper));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, listName, "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "io/redspace/ironsspellbooks/api/spells/AbstractSpell", superName, m.desc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(useSuper);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "io/redspace/ironsspellbooks/api/spells/AbstractSpell", superName, m.desc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            m.maxStack = 2;
            m.maxLocals = 1;
            patched++;
        }
        if (patched != 2) throw new IllegalStateException("Expected 2 animation methods in ExtendedAbstractSpell, got " + patched);
        return writeAndVerify(cn);
    }

    static byte[] patchSpellBook(ClassNode cn) throws Exception {
        String cName = "oalgo$safeColorValue";
        String cDesc = "(Lnet/minecraft/network/chat/TextColor;)I";
        String oName = "oalgo$safeHoverComponent";
        String oDesc = "(Ljava/util/Optional;)Ljava/lang/Object;";
        String rName = "oalgo$safeRemoveFirst";
        String rDesc = "(Ljava/util/List;)Ljava/lang/Object;";
        if (hasMethod(cn, cName, cDesc)) return null;

        // oalgo$safeColorValue(TextColor) -> int (default 0xFFFFFF)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, cName, cDesc, null, null);
            InsnList il = h.instructions;
            LabelNode nonNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
            il.add(new LdcInsnNode(0xFFFFFF));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(nonNull);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/network/chat/TextColor"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/chat/TextColor", "getValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 1;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        // oalgo$safeRemoveFirst(List) -> Object (null if empty)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, rName, rDesc, null, null);
            InsnList il = h.instructions;
            LabelNode nonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(nonEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        // oalgo$safeHoverComponent(Optional) -> Object (Component.empty() if absent)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, oName, oDesc, null, null);
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "empty", "()Lnet/minecraft/network/chat/MutableComponent;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }

        int colorHits = 0, removeHits = 0, getHits = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("lambda$getPages$0")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi) {
                    if (mi.owner.equals("net/minecraft/network/chat/TextColor") && mi.name.equals("getValue") && mi.desc.equals("()I")) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, cName, cDesc, false));
                        colorHits++;
                    } else if (mi.owner.equals("java/util/List") && mi.name.equals("remove") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                        AbstractInsnNode prev = mi.getPrevious();
                        if (prev instanceof InsnNode ii && ii.getOpcode() == Opcodes.ICONST_0) {
                            m.instructions.remove(prev);
                            m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, rName, rDesc, false));
                            removeHits++;
                        }
                    } else if (mi.owner.equals("java/util/Optional") && mi.name.equals("get") && mi.desc.equals("()Ljava/lang/Object;")) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, oName, oDesc, false));
                        getHits++;
                    }
                }
                n = next;
            }
        }
        if (colorHits != 1 || removeHits != 1 || getHits != 1) {
            throw new IllegalStateException("SpellBook.lambda$getPages$0 mismatch: color=" + colorHits + " remove=" + removeHits + " get=" + getHits);
        }
        return writeAndVerify(cn);
    }

    static void addEmptySpellContainerHelper(ClassNode cn) {
        String name = "oalgo$spellContainerOrEmpty";
        String desc = "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;";
        if (hasMethod(cn, name, desc)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = h.instructions;
        LabelNode ret = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "get", desc, true));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, ret));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "create", "(IZZ)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
        il.add(ret);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/ItemStack"}, 1, new Object[]{"io/redspace/ironsspellbooks/api/spells/ISpellContainer"}));
        il.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 3;
        h.maxLocals = 1;
        cn.methods.add(h);
    }

    static byte[] patchInscriptionTableMenu(ClassNode cn) throws Exception {
        String hName = "oalgo$doInscriptionSafe";
        String hDesc = "(Lio/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu;I)V";
        if (hasMethod(cn, hName, hDesc)) return null;
        addEmptySpellContainerHelper(cn);

        // Guard doInscription with null check on BOTH spellBook and scroll ISpellContainer
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            InsnList il = h.instructions;
            LabelNode done = new LabelNode();
            // ItemStack book = menu.getSpellBookSlot().getItem();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSpellBookSlot", "()Lnet/minecraft/world/inventory/Slot;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // ItemStack scroll = menu.getScrollSlot().getItem();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getScrollSlot", "()Lnet/minecraft/world/inventory/Slot;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "io/redspace/ironsspellbooks/item/SpellBook"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "io/redspace/ironsspellbooks/item/Scroll"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "get", "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "get", "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "getSpellAtIndex", "(I)Lio/redspace/ironsspellbooks/api/spells/SpellData;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "mutableCopy", "()Lio/redspace/ironsspellbooks/api/spells/ISpellContainerMutable;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/redspace/ironsspellbooks/api/spells/SpellData", "getSpell", "()Lio/redspace/ironsspellbooks/api/spells/AbstractSpell;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/redspace/ironsspellbooks/api/spells/SpellData", "getLevel", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainerMutable", "addSpellAtIndex", "(Lio/redspace/ironsspellbooks/api/spells/AbstractSpell;IIZ)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getScrollSlot", "()Lnet/minecraft/world/inventory/Slot;", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "remove", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainerMutable", "toImmutable", "()Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "set", "(Lnet/minecraft/world/item/ItemStack;Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;)V", true));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 5;
            h.maxLocals = 8;
            cn.methods.add(h);
        }

        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("doInscription") && m.desc.equals("(I)V")) {
                m.instructions.clear();
                m.tryCatchBlocks.clear();
                if (m.localVariables != null) m.localVariables.clear();
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                m.maxStack = 2;
                m.maxLocals = 2;
                replaced++;
            } else if (m.name.equals("clickMenuButton")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("io/redspace/ironsspellbooks/api/spells/ISpellContainer") && mi.name.equals("get")) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$spellContainerOrEmpty", mi.desc, false));
                        replaced++;
                    }
                    n = next;
                }
            }
        }
        if (replaced < 2) throw new IllegalStateException("InscriptionTableMenu mismatch: replaced=" + replaced);
        return writeAndVerify(cn);
    }

    static byte[] patchInscriptionTableSlot5(ClassNode cn) throws Exception {
        String hName = "oalgo$removeSpellSafe";
        String hDesc = "(Lnet/minecraft/world/item/ItemStack;I)V";
        if (hasMethod(cn, hName, hDesc)) return null;
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            InsnList il = h.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "get", "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "mutableCopy", "()Lio/redspace/ironsspellbooks/api/spells/ISpellContainerMutable;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainerMutable", "removeSpellAtIndex", "(I)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainerMutable", "toImmutable", "()Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "set", "(Lnet/minecraft/world/item/ItemStack;Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;)V", true));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 2;
            h.maxLocals = 4;
            cn.methods.add(h);
        }
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("onTake")) continue;
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            if (m.localVariables != null) m.localVariables.clear();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "Lio/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu", "spellBookSlot", "Lnet/minecraft/world/inventory/Slot;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "this$0", "Lio/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu", "selectedSpellIndex", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/inventory/Slot", "onTake", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 3;
            m.maxLocals = 4;
            found = true;
        }
        if (!found) throw new IllegalStateException("onTake not found in InscriptionTableMenu$5");
        return writeAndVerify(cn);
    }

    static byte[] patchArcaneAnvilMenu(ClassNode cn) throws Exception {
        String hName = "oalgo$spellContainerSafe";
        String hDesc = "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;";
        if (hasMethod(cn, hName, hDesc)) return null;
        // Returns real container, or a read-only dummy with maxSpellCount = Integer.MAX_VALUE so:
        //  - getSpellAtIndex(0) returns SpellData.EMPTY
        //  - spellBookContainer.getMaxSpellCount() < max evaluates FALSE (skips upgrade safely)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            InsnList il = h.instructions;
            LabelNode ret = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "get", hDesc, true));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, ret));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "create", "(IZZ)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
            il.add(ret);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/ItemStack"}, 1, new Object[]{"io/redspace/ironsspellbooks/api/spells/ISpellContainer"}));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 3;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        String uName = "oalgo$maxSlotsForUpgrade";
        String uDesc = "(Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;)I";
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, uName, uDesc, null, null);
            InsnList il = h.instructions;
            LabelNode nonNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(nonNull);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"io/redspace/ironsspellbooks/api/spells/ISpellContainer"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "getMaxSpellCount", "()I", true));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 1;
            h.maxLocals = 1;
            cn.methods.add(h);
        }

        int hits = 0, maxHits = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("createResult")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("io/redspace/ironsspellbooks/api/spells/ISpellContainer")) {
                    if (mi.name.equals("getMaxSpellCount") && mi.desc.equals("()I")) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, uName, uDesc, false));
                        maxHits++;
                    } else if (mi.name.equals("get") && mi.desc.equals(hDesc)) {
                        // Only wrap get() calls that are NOT immediately stored into spellBookContainer for upgrade check;
                        // actually wrapping ALL get() is safe because maxSlotsForUpgrade only guards null, and
                        // if real container is missing, create(1,false,false) returns SpellData.EMPTY and empty active spells.
                        // Even better: check if followed by ASTORE 10 + getMaxSpellCount -> still safe if max > 1!
                        // Skip replacing if it's the SpellSlotUpgrade check by peeking for getMaxSpellCount within 10 insns.
                        boolean isUpgradeCheck = false;
                        AbstractInsnNode p = mi.getNext();
                        for (int k = 0; k < 10 && p != null; k++, p = p.getNext()) {
                            if (p instanceof MethodInsnNode m2 && m2.name.equals("getMaxSpellCount")) {
                                isUpgradeCheck = true;
                                break;
                            }
                        }
                        if (!isUpgradeCheck) {
                            m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                            hits++;
                        }
                    }
                }
                n = next;
            }
        }
        if (hits == 0) throw new IllegalStateException("No ISpellContainer.get calls wrapped in ArcaneAnvilMenu.createResult");
        return writeAndVerify(cn);
    }

    static byte[] patchFileWatchManager(ClassNode cn) throws Exception {
        String hName = "oalgo$closeWatchService";
        String hDesc = "(Ljava/nio/file/WatchService;)V";
        if (hasMethod(cn, hName, hDesc)) return null;
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, new String[]{"java/io/IOException"});
            InsnList il = h.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/WatchService", "close", "()V", true));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/nio/file/WatchService"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 1;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("stopService")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/nio/file/WatchService") && mi.name.equals("close") && mi.desc.equals("()V")) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                    found = true;
                }
                n = next;
            }
        }
        if (!found) throw new IllegalStateException("WatchService.close not found in FileWatchManager.stopService");
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path work = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path p = work.resolve(rel);
            ClassNode cn = read(p);
            byte[] out = switch (rel) {
                case "net/acetheeldritchking/cataclysm_spellbooks/spells/evocation/PilferSpell.class" -> patchPilferSpell(cn);
                case "net/acetheeldritchking/aces_spell_utils/spells/ExtendedAbstractSpell.class" -> patchExtendedAbstractSpell(cn);
                case "io/redspace/ironsspellbooks/item/SpellBook.class" -> patchSpellBook(cn);
                case "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu.class" -> patchInscriptionTableMenu(cn);
                case "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableMenu$5.class" -> patchInscriptionTableSlot5(cn);
                case "io/redspace/ironsspellbooks/gui/arcane_anvil/ArcaneAnvilMenu.class" -> patchArcaneAnvilMenu(cn);
                case "mod/azure/azurelib/config/io/FileWatchManager.class" -> patchFileWatchManager(cn);
                default -> throw new IllegalArgumentException("Unexpected class: " + rel);
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _upscale_png_nn_64(raw: bytes) -> bytes | None:
    """Nearest-neighbor upscale an RGBA/RGB 8-bit non-interlaced PNG to width/height >= 64."""
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    w = h = bd = ct = interlace = 0
    idat = bytearray()
    while pos < len(raw):
        ln = struct.unpack_from(">I", raw, pos)[0]
        ctype = raw[pos + 4 : pos + 8]
        chunk = raw[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if ctype == b"IHDR":
            w, h, bd, ct, _cm, _fm, interlace = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if w >= 64 and h >= 64:
        return None
    if bd != 8 or interlace != 0 or ct not in (2, 6):
        raise ValueError(f"Unsupported PNG format w={w} h={h} bd={bd} ct={ct} interlace={interlace}")
    bpp = 4 if ct == 6 else 3
    stride = w * bpp
    data = zlib.decompress(bytes(idat))
    rows: list[bytearray] = []
    off = 0
    for y in range(h):
        flt = data[off]
        off += 1
        cur = bytearray(data[off : off + stride])
        off += stride
        prev = rows[y - 1] if y > 0 else None
        for i in range(stride):
            a = cur[i - bpp] if i >= bpp else 0
            b = prev[i] if prev is not None else 0
            c = prev[i - bpp] if (prev is not None and i >= bpp) else 0
            if flt == 1:
                cur[i] = (cur[i] + a) & 0xFF
            elif flt == 2:
                cur[i] = (cur[i] + b) & 0xFF
            elif flt == 3:
                cur[i] = (cur[i] + ((a + b) >> 1)) & 0xFF
            elif flt == 4:
                cur[i] = (cur[i] + _paeth(a, b, c)) & 0xFF
            elif flt != 0:
                raise ValueError(f"Unsupported PNG filter {flt}")
        rows.append(cur)
    scale = max(1, (64 + w - 1) // w, (64 + h - 1) // h)
    nw, nh = w * scale, h * scale
    out_raw = bytearray()
    for y in range(h):
        scaled_row = bytearray([0])  # filter type 0
        src = rows[y]
        for x in range(w):
            px = src[x * bpp : (x + 1) * bpp]
            scaled_row.extend(px * scale)
        for _ in range(scale):
            out_raw.extend(scaled_row)

    def _chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", nw, nh, 8, ct, 0, 0, 0)
    comp = zlib.compress(bytes(out_raw), level=9)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", comp) + _chunk(b"IEND", b"")


def _run_java(jar_path: Path, check_only: bool) -> dict[str, bytes] | int:
    with tempfile.TemporaryDirectory(prefix="w4s15_is_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchW4S15Irons.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")
        asm_cp = ";".join(str(p) for p in find_asm_jars())
        rc = subprocess.run(
            [find_java_tool("javac"), "-cp", asm_cp, "-d", str(tdir), str(java_file)],
            capture_output=True,
            text=True,
        )
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stdout}\n{rc.stderr}")
        work = tdir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        cmd = [
            find_java_tool("java"),
            "-cp",
            f"{tdir};{asm_cp}",
            "PatchW4S15Irons",
            "--check" if check_only else "--apply",
            str(work),
            *TARGET_CLASSES,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchW4S15Irons failed rc={res.returncode}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        if check_only:
            for line in res.stdout.splitlines():
                if line.startswith("PENDING="):
                    return int(line.split("=", 1)[1])
            raise RuntimeError(f"No PENDING= in output: {res.stdout}")
        return {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def check_jar(jar_path: Path) -> bool:
    pending = _run_java(jar_path, True)
    asset_pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        if SHIELD_TRIM_PNG in zf.namelist():
            if _upscale_png_nn_64(zf.read(SHIELD_TRIM_PNG)) is not None:
                asset_pending = 1
    return (pending == 0) and (asset_pending == 0)


def apply_jar(jar_path: Path) -> int:
    repl = _run_java(jar_path, False)
    assert isinstance(repl, dict)
    with zipfile.ZipFile(jar_path, "r") as zf:
        if SHIELD_TRIM_PNG in zf.namelist():
            upd = _upscale_png_nn_64(zf.read(SHIELD_TRIM_PNG))
            if upd is not None:
                repl[SHIELD_TRIM_PNG] = upd
        changed = sum(1 for k, v in repl.items() if zf.read(k) != v)
    if changed == 0:
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    return changed


def self_test(src_jar: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4s15_is_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg = not check_jar(a)
        n1 = apply_jar(a)
        h1 = sha256_file(a)
        n2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [
                n
                for n in names
                if n.startswith("META-INF/jarjar/")
                and n.endswith(".jar")
                and zf.getinfo(n).compress_type != zipfile.ZIP_STORED
            ]
        ok = neg and check_jar(a) and n1 > 0 and n2 == 0 and h1 == h2 == hb and tz is None and not bad_jij and dups == 0
        print(
            f"SELF_TEST {'OK' if ok else 'FAIL'}: patched={n1} IDEM={n2==0 and h1==h2} "
            f"DET={h1==hb} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}"
        )
        if not ok:
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok = check_jar(args.jar)
        print("OK" if ok else "NEEDS_PATCH")
        return 0 if ok else 1
    if args.apply:
        n = apply_jar(args.jar)
        print(f"APPLIED={n} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
