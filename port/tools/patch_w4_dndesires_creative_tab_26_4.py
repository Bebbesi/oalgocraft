#!/usr/bin/env python3
"""Populate DnDesires creative mode tab (dndesires:base_tab) in Create-Suite-26.4.jar.

Root cause (DnDesires / Create-Suite-26.4.jar):
  Observed live on nerv, flyinguwu, and asus-rog:
    [JEI-AsyncStart/WARN] [ItemStackListFactory/]:
      Item Group has no display items and no search tab display items.
      Items from this group will be missing from the JEI ingredient list. DnDesires

  `dev.lopyluna.dndesires.DnDesires` calls `REG.setCreativeTab(DesiresCreativeTabs.BASE_TAB)`
  and registers `DesiresCreativeTabs::addCreative` for `BuildCreativeModeTabContentsEvent`.
  However:
    - `DesiresCreativeTabs.lambda$static$0()` builds `BASE_TAB` without `.displayItems(...)`.
    - `CreateRegistrate.setCreativeTab(...)` only writes `TAB_LOOKUP` and does not register
      any `creativeModeTabModifiers` or display items generator on `AbstractRegistrate`.
    - `DesiresCreativeTabs.addCreative(BuildCreativeModeTabContentsEvent)` only removes
      `BurstPackageItem` entries and never calls `event.accept(...)` for the remaining
      `DnDesires.REG.getAll(Registries.ITEM)` entries (~97 items/blocks/buckets).

Fix (idempotent, deterministic, OW2 ASM 9.x, no COMPUTE_FRAMES):
  Injects a private static synthetic helper `oalgo$acceptIfAbsent(BuildCreativeModeTabContentsEvent, Object)`
  into `dev/lopyluna/dndesires/register/DesiresCreativeTabs` that:
    - ignores non-`Item` objects and feature-disabled items (`FeatureElement.isEnabled`),
    - ignores null, empty, or non-unit-count default stacks,
    - checks `event.getParentEntries()` via `java.util.Set.contains` and calls
      `event.accept(stack, TabVisibility.PARENT_TAB_ONLY)` only when absent.
  Using `PARENT_TAB_ONLY` is critical: `AbstractRegistrate.defaultCreativeModeTab` is still
  `CreativeModeTabs.SEARCH`, so `ItemBuilder.lambda$tab$0` already adds DnDesires items to
  `CreativeModeTabs.SEARCH` (which copies `getSearchTabDisplayItems()` from every category tab).
  Emitting `PARENT_AND_SEARCH_TABS` from `BASE_TAB` caused the #5231 Creative Inventory crash
  (`IllegalArgumentException: Itemstack 1 dndesires:chocolate_milkshake already exists in the
  tab's list`). Using `PARENT_TAB_ONLY` populates `dndesires:base_tab` and clears the JEI empty-tab
  WARN while leaving `CreativeModeTabs.SEARCH` completely collision-free and keeping
  `patch_swarm_v25_01_create_26_4.py --check` green (`ALREADY`).
  Redirects the `IFEQ` fall-through of `obj instanceof BurstPackageItem` in `addCreative` to call
  `oalgo$acceptIfAbsent(event, obj)` before continuing the loop, preserving the existing
  `BurstPackageItem` removal branch unchanged.

Usage:
  python port/tools/patch_w4_dndesires_creative_tab_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w4_dndesires_creative_tab_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w4_dndesires_creative_tab_26_4.py --self-test [<jar_or_mods_dir>]
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "dev/lopyluna/dndesires/register/DesiresCreativeTabs.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchDnDesiresCreativeTab {
    static final String OWNER = "dev/lopyluna/dndesires/register/DesiresCreativeTabs";
    static final String EVENT = "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent";
    static final String EVENT_DESC = "L" + EVENT + ";";
    static final String BURST_PKG = "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_STACK_DESC = "L" + ITEM_STACK + ";";
    static final String FEATURE_ELEM = "net/minecraft/world/flag/FeatureElement";
    static final String FEATURE_SET = "net/minecraft/world/flag/FeatureFlagSet";
    static final String FEATURE_SET_DESC = "L" + FEATURE_SET + ";";
    static final String TAB_VIS = "net/minecraft/world/item/CreativeModeTab$TabVisibility";
    static final String TAB_VIS_DESC = "L" + TAB_VIS + ";";
    static final String OBJ_SORTED_SET_DESC = "Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;";
    static final String REG_ENTRY = "com/tterrag/registrate/util/entry/RegistryEntry";

    static final String ADD_CREATIVE = "addCreative";
    static final String ADD_CREATIVE_DESC = "(" + EVENT_DESC + ")V";
    static final String HELPER_NAME = "oalgo$acceptIfAbsent";
    static final String HELPER_DESC = "(" + EVENT_DESC + "Ljava/lang/Object;)V";
    static final int HELPER_ACCESS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("check".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(args[1])));
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + OWNER);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + OWNER);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE " + state);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] raw = Files.readAllBytes(inPath);
            ClassNode cn = readCn(raw);
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + OWNER);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + state);
            }
            patch(cn);
            byte[] out = writeAndVerify(cn);
            String after = inspect(readCn(out));
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + after);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED " + OWNER);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean isCall(AbstractInsnNode n, int op, String owner, String name, String desc, boolean itf) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == op
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc)
            && mi.itf == itf;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static String inspect(ClassNode cn) {
        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS " + cn.name);
        }
        MethodNode mn = findMethod(cn, ADD_CREATIVE, ADD_CREATIVE_DESC);
        if (mn == null) {
            throw new IllegalStateException("MISSING_METHOD " + ADD_CREATIVE + ADD_CREATIVE_DESC);
        }
        int helperCalls = 0;
        int burstIfs = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false)) {
                helperCalls++;
            }
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && BURST_PKG.equals(ti.desc)) {
                burstIfs++;
            }
        }
        MethodNode helper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        boolean helperOk = helper != null
            && helper.access == HELPER_ACCESS
            && countCall(helper, Opcodes.INVOKEVIRTUAL, EVENT, "accept", "(" + ITEM_STACK_DESC + TAB_VIS_DESC + ")V", false) == 1
            && countCall(helper, Opcodes.INVOKEINTERFACE, FEATURE_ELEM, "isEnabled", "(" + FEATURE_SET_DESC + ")Z", true) == 1
            && countCall(helper, Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true) == 1
            && hasFieldGet(helper, TAB_VIS, "PARENT_TAB_ONLY", TAB_VIS_DESC)
            && !hasFieldGet(helper, TAB_VIS, "PARENT_AND_SEARCH_TABS", TAB_VIS_DESC)
            && !hasFieldGet(helper, TAB_VIS, "SEARCH_TAB_ONLY", TAB_VIS_DESC);
        if (burstIfs == 1 && helperCalls == 1 && helperOk) {
            return "PATCHED";
        }
        if (burstIfs == 1 && helperCalls == 0 && helper == null) {
            return "UNPATCHED";
        }
        return "MIXED(burstIfs=" + burstIfs + ",helperCalls=" + helperCalls + ",helper=" + (helper != null) + ",helperOk=" + helperOk + ")";
    }

    static int countCall(MethodNode mn, int op, String owner, String name, String desc, boolean itf) {
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, op, owner, name, desc, itf)) c++;
        }
        return c;
    }

    static boolean hasFieldGet(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && owner.equals(fi.owner)
                && name.equals(fi.name)
                && desc.equals(fi.desc)) {
                return true;
            }
        }
        return false;
    }

    static void patch(ClassNode cn) {
        MethodNode mn = findMethod(cn, ADD_CREATIVE, ADD_CREATIVE_DESC);
        TypeInsnNode burstNode = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && BURST_PKG.equals(ti.desc)) {
                burstNode = ti;
                break;
            }
        }
        if (burstNode == null) {
            throw new IllegalStateException("MISSING_INSTANCEOF_BURST_PKG");
        }
        AbstractInsnNode objLoad = prevReal(burstNode);
        if (!(objLoad instanceof VarInsnNode objVar && objVar.getOpcode() == Opcodes.ALOAD)) {
            throw new IllegalStateException("UNEXPECTED_OBJ_LOAD " + objLoad);
        }
        int objSlot = objVar.var;
        AbstractInsnNode ifeqNode = nextReal(burstNode);
        if (!(ifeqNode instanceof JumpInsnNode ifeq && ifeq.getOpcode() == Opcodes.IFEQ)) {
            throw new IllegalStateException("UNEXPECTED_IFEQ " + ifeqNode);
        }

        // Find the existing GOTO immediately after event.remove(...) inside the if-branch.
        JumpInsnNode loopGoto = null;
        for (AbstractInsnNode cur = ifeq.getNext(); cur != null && cur != ifeq.label; cur = cur.getNext()) {
            if (isCall(cur, Opcodes.INVOKEVIRTUAL, EVENT, "remove", "(" + ITEM_STACK_DESC + TAB_VIS_DESC + ")V", false)) {
                AbstractInsnNode afterRemove = ifeq.label;
                AbstractInsnNode maybeGoto = nextReal(afterRemove);
                if (maybeGoto instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                    loopGoto = j;
                }
                break;
            }
        }
        if (loopGoto == null) {
            throw new IllegalStateException("MISSING_LOOP_GOTO");
        }
        LabelNode loopHead = loopGoto.label;

        // Insert an explicit else-block immediately after the existing `goto loopHead;`
        // and redirect `ifeq` to it. Leaving the original `ifeq.label` and `loopGoto` untouched
        // guarantees the `remove(...)` branch still merges cleanly and keeps all original frames valid.
        LabelNode acceptLabel = new LabelNode();
        InsnList elseBlock = new InsnList();
        elseBlock.add(acceptLabel);
        elseBlock.add(new FrameNode(
            Opcodes.F_NEW,
            5,
            new Object[]{EVENT, Opcodes.TOP, "java/util/Iterator", REG_ENTRY, "java/lang/Object"},
            0,
            new Object[]{}
        ));
        elseBlock.add(new VarInsnNode(Opcodes.ALOAD, 0));
        elseBlock.add(new VarInsnNode(Opcodes.ALOAD, objSlot));
        elseBlock.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        elseBlock.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
        mn.instructions.insert(loopGoto, elseBlock);
        ifeq.label = acceptLabel;

        cn.methods.add(buildHelper());
    }

    static MethodNode buildHelper() {
        MethodNode mn = new MethodNode(HELPER_ACCESS, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode isItemLbl = new LabelNode();
        LabelNode checkFlagsOkLbl = new LabelNode();
        LabelNode checkStackLbl = new LabelNode();
        LabelNode retLbl = new LabelNode();

        // 0: event, 1: obj
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM));
        il.add(new JumpInsnNode(Opcodes.IFNE, isItemLbl));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(isItemLbl);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{EVENT, "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // FeatureFlagSet flags = event.getFlags();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getFlags", "()" + FEATURE_SET_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, checkFlagsOkLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FEATURE_ELEM));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FEATURE_ELEM, "isEnabled", "(" + FEATURE_SET_DESC + ")Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, checkFlagsOkLbl));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(checkFlagsOkLbl);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{EVENT, "java/lang/Object", ITEM, FEATURE_SET}, 0, new Object[]{}));
        // ItemStack stack = item.getDefaultInstance();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()" + ITEM_STACK_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, checkStackLbl));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(checkStackLbl);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{EVENT, "java/lang/Object", ITEM, FEATURE_SET, ITEM_STACK}, 0, new Object[]{}));
        // boolean inParent = event.getParentEntries().contains(stack);
        // if (!inParent) event.accept(stack, PARENT_TAB_ONLY);
        // NOTE: Intentionally PARENT_TAB_ONLY (NOT PARENT_AND_SEARCH_TABS) because Registrate's
        // AbstractRegistrate.defaultCreativeModeTab is CreativeModeTabs.SEARCH, which copies
        // getSearchTabDisplayItems() from every category tab before firing ItemBuilder.lambda$tab$0.
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getParentEntries", "()" + OBJ_SORTED_SET_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, retLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAB_VIS, "PARENT_TAB_ONLY", TAB_VIS_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "accept", "(" + ITEM_STACK_DESC + TAB_VIS_DESC + ")V", false));

        il.add(retLbl);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{EVENT, "java/lang/Object", ITEM, FEATURE_SET},
            0,
            new Object[]{}
        ));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.maxStack = 3;
        mn.maxLocals = 5;
        return mn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);

        ClassNode verifyCn = readCn(out);
        for (MethodNode mn : verifyCn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyCn.name, mn);
        }
        return out;
    }
}
"""

RUNTIME_STUBS = {
    "net/minecraft/world/flag/FeatureFlagSet.java": """
package net.minecraft.world.flag;
public class FeatureFlagSet {
    public final String tag;
    public FeatureFlagSet(String tag) { this.tag = tag; }
}
""",
    "net/minecraft/world/flag/FeatureElement.java": """
package net.minecraft.world.flag;
public interface FeatureElement {
    default boolean isEnabled(FeatureFlagSet flags) { return true; }
}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public class ItemStack {
    public final String id;
    public final int count;
    public ItemStack(String id, int count) { this.id = id; this.count = count; }
    public boolean isEmpty() { return count <= 0 || "empty".equals(id); }
    public int getCount() { return count; }
    @Override public boolean equals(Object o) { return o instanceof ItemStack s && id.equals(s.id); }
    @Override public int hashCode() { return id.hashCode(); }
}
""",
    "net/minecraft/world/item/Item.java": """
package net.minecraft.world.item;
import net.minecraft.world.flag.FeatureElement;
import net.minecraft.world.flag.FeatureFlagSet;
public class Item implements FeatureElement {
    public final ItemStack stack;
    public final boolean enabled;
    public Item(ItemStack stack, boolean enabled) { this.stack = stack; this.enabled = enabled; }
    @Override public boolean isEnabled(FeatureFlagSet flags) { return enabled; }
    public ItemStack getDefaultInstance() { return stack; }
}
""",
    "net/minecraft/resources/ResourceKey.java": """
package net.minecraft.resources;
public class ResourceKey<T> {
    public final String id;
    public ResourceKey(String id) { this.id = id; }
}
""",
    "net/minecraft/core/registries/Registries.java": """
package net.minecraft.core.registries;
import net.minecraft.resources.ResourceKey;
public class Registries {
    public static final ResourceKey<Object> ITEM = new ResourceKey<>("minecraft:item");
}
""",
    "net/neoforged/neoforge/registries/DeferredHolder.java": """
package net.neoforged.neoforge.registries;
import net.minecraft.resources.ResourceKey;
public class DeferredHolder<R, T extends R> {
    private final ResourceKey<R> key;
    public DeferredHolder(ResourceKey<R> key) { this.key = key; }
    public ResourceKey<R> key() { return key; }
}
""",
    "net/neoforged/neoforge/registries/DeferredRegister.java": """
package net.neoforged.neoforge.registries;
import java.util.function.Supplier;
import net.minecraft.resources.ResourceKey;
public class DeferredRegister<T> {
    public <I extends T> DeferredHolder<T, I> register(String name, Supplier<? extends I> sup) {
        return new DeferredHolder<>(new ResourceKey<>("dndesires:" + name));
    }
}
""",
    "dev/lopyluna/dndesires/content/utils/DnDesiresRegistry.java": """
package dev.lopyluna.dndesires.content.utils;
import net.minecraft.world.item.CreativeModeTab;
import net.neoforged.neoforge.registries.DeferredRegister;
public class DnDesiresRegistry {
    public DeferredRegister<CreativeModeTab> creativeTab() { return new DeferredRegister<>(); }
}
""",
    "com/tterrag/registrate/util/entry/RegistryEntry.java": """
package com.tterrag.registrate.util.entry;
public class RegistryEntry<R, T extends R> {
    private final T val;
    public RegistryEntry(T val) { this.val = val; }
    public T get() { return val; }
}
""",
    "com/simibubi/create/foundation/data/CreateRegistrate.java": """
package com.simibubi.create.foundation.data;
import com.tterrag.registrate.util.entry.RegistryEntry;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import net.minecraft.resources.ResourceKey;
public class CreateRegistrate {
    public final List<RegistryEntry<Object, Object>> items = new ArrayList<>();
    public Collection<RegistryEntry<Object, Object>> getAll(ResourceKey<?> reg) { return items; }
}
""",
    "dev/lopyluna/dndesires/DnDesires.java": """
package dev.lopyluna.dndesires;
import com.simibubi.create.foundation.data.CreateRegistrate;
import dev.lopyluna.dndesires.content.utils.DnDesiresRegistry;
public class DnDesires {
    public static DnDesiresRegistry REGISTER = new DnDesiresRegistry();
    public static CreateRegistrate REG = new CreateRegistrate();
}
""",
    "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem.java": """
package dev.lopyluna.dndesires.content.items.packages;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
public class BurstPackageItem extends Item {
    public BurstPackageItem(ItemStack stack) { super(stack, true); }
}
""",
    "net/minecraft/network/chat/Component.java": """
package net.minecraft.network.chat;
public interface Component {}
""",
    "net/minecraft/world/item/CreativeModeTab.java": """
package net.minecraft.world.item;
public class CreativeModeTab {
    public enum TabVisibility {
        PARENT_AND_SEARCH_TABS,
        PARENT_TAB_ONLY,
        SEARCH_TAB_ONLY
    }
}
""",
    "it/unimi/dsi/fastutil/objects/ObjectSortedSet.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.SortedSet;
public interface ObjectSortedSet<K> extends SortedSet<K> {}
""",
    "it/unimi/dsi/fastutil/objects/ObjectAVLTreeSet.java": """
package it.unimi.dsi.fastutil.objects;
import java.util.TreeSet;
public class ObjectAVLTreeSet<K> extends TreeSet<K> implements ObjectSortedSet<K> {
    public ObjectAVLTreeSet(java.util.Comparator<? super K> c) { super(c); }
}
""",
    "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent.java": """
package net.neoforged.neoforge.event;
import it.unimi.dsi.fastutil.objects.ObjectAVLTreeSet;
import it.unimi.dsi.fastutil.objects.ObjectSortedSet;
import java.util.Comparator;
import net.minecraft.world.flag.FeatureFlagSet;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
public final class BuildCreativeModeTabContentsEvent {
    public final FeatureFlagSet flags = new FeatureFlagSet("vanilla");
    public final ObjectSortedSet<ItemStack> parent = new ObjectAVLTreeSet<>(Comparator.comparing(s -> s.id));
    public final ObjectSortedSet<ItemStack> search = new ObjectAVLTreeSet<>(Comparator.comparing(s -> s.id));
    public final net.minecraft.resources.ResourceKey<CreativeModeTab> tabKey;
    public BuildCreativeModeTabContentsEvent() { this(null); }
    public BuildCreativeModeTabContentsEvent(net.minecraft.resources.ResourceKey<CreativeModeTab> tabKey) { this.tabKey = tabKey; }
    public net.minecraft.resources.ResourceKey<CreativeModeTab> getTabKey() { return tabKey; }
    public FeatureFlagSet getFlags() { return flags; }
    public ObjectSortedSet<ItemStack> getParentEntries() { return parent; }
    public ObjectSortedSet<ItemStack> getSearchEntries() { return search; }
    public void accept(ItemStack stack, CreativeModeTab.TabVisibility vis) {
        if (stack.getCount() != 1) throw new IllegalArgumentException("count != 1");
        if (vis == CreativeModeTab.TabVisibility.PARENT_AND_SEARCH_TABS || vis == CreativeModeTab.TabVisibility.PARENT_TAB_ONLY) {
            if (!parent.add(stack)) throw new IllegalArgumentException("dup parent " + stack.id);
        }
        if (vis == CreativeModeTab.TabVisibility.PARENT_AND_SEARCH_TABS || vis == CreativeModeTab.TabVisibility.SEARCH_TAB_ONLY) {
            if (!search.add(stack)) throw new IllegalArgumentException("dup search " + stack.id);
        }
    }
    public void remove(ItemStack stack, CreativeModeTab.TabVisibility vis) {
        parent.remove(stack);
        search.remove(stack);
    }
}
""",
    "TestDnDesiresTab.java": """
import java.lang.reflect.*;
import net.minecraft.world.item.*;
import net.neoforged.neoforge.event.BuildCreativeModeTabContentsEvent;
public class TestDnDesiresTab {
    public static void main(String[] args) throws Exception {
        Class<?> cls = Class.forName("dev.lopyluna.dndesires.register.DesiresCreativeTabs", false, TestDnDesiresTab.class.getClassLoader());
        Method m = cls.getDeclaredMethod("oalgo$acceptIfAbsent", BuildCreativeModeTabContentsEvent.class, Object.class);
        m.setAccessible(true);
        BuildCreativeModeTabContentsEvent ev = new BuildCreativeModeTabContentsEvent();
        // 1. null and non-item ignored
        m.invoke(null, ev, null);
        m.invoke(null, ev, "not_an_item");
        // 2. disabled item skipped
        m.invoke(null, ev, new Item(new ItemStack("disabled", 1), false));
        // 3. null / empty / count!=1 skipped
        m.invoke(null, ev, new Item(null, true));
        m.invoke(null, ev, new Item(new ItemStack("empty", 0), true));
        m.invoke(null, ev, new Item(new ItemStack("two", 2), true));
        // 4. absent item added to parent ONLY (search must remain empty to avoid Registrate SEARCH collision)
        Item press = new Item(new ItemStack("hydraulic_press", 1), true);
        m.invoke(null, ev, press);
        // 5. repeat is safe no-op
        m.invoke(null, ev, press);
        // 6. item already in parent -> safe no-op
        ItemStack pOnly = new ItemStack("parent_only", 1);
        ev.parent.add(pOnly);
        m.invoke(null, ev, new Item(pOnly, true));
        // 7. item in search only -> added to parent without touching search
        ItemStack sOnly = new ItemStack("search_only", 1);
        ev.search.add(sOnly);
        m.invoke(null, ev, new Item(sOnly, true));
        if (ev.parent.size() != 3 || ev.search.size() != 1) {
            throw new AssertionError("parent=" + ev.parent.size() + " search=" + ev.search.size());
        }
        // 8. End-to-end test of patched DesiresCreativeTabs.addCreative:
        //    - normal item added to parent ONLY (search untouched)
        //    - BurstPackageItem removed from parent & search
        //    - disabled/empty/non-item entries skipped safely
        var baseHolder = (net.neoforged.neoforge.registries.DeferredHolder<?, ?>) cls.getField("BASE_TAB").get(null);
        BuildCreativeModeTabContentsEvent tabEv = new BuildCreativeModeTabContentsEvent((net.minecraft.resources.ResourceKey) baseHolder.key());
        var burst = new dev.lopyluna.dndesires.content.items.packages.BurstPackageItem(new ItemStack("cardboard_package_10x12", 1));
        tabEv.parent.add(burst.getDefaultInstance());
        tabEv.search.add(burst.getDefaultInstance());
        dev.lopyluna.dndesires.DnDesires.REG.items.add(new com.tterrag.registrate.util.entry.RegistryEntry<>(burst));
        dev.lopyluna.dndesires.DnDesires.REG.items.add(new com.tterrag.registrate.util.entry.RegistryEntry<>(new Item(new ItemStack("gold_mixer", 1), true)));
        dev.lopyluna.dndesires.DnDesires.REG.items.add(new com.tterrag.registrate.util.entry.RegistryEntry<>(new Item(new ItemStack("hydraulic_press", 1), true)));
        dev.lopyluna.dndesires.DnDesires.REG.items.add(new com.tterrag.registrate.util.entry.RegistryEntry<>(new Item(new ItemStack("disabled_item", 1), false)));
        dev.lopyluna.dndesires.DnDesires.REG.items.add(new com.tterrag.registrate.util.entry.RegistryEntry<>(new Item(new ItemStack("empty", 0), true)));
        dev.lopyluna.dndesires.DnDesires.REG.items.add(new com.tterrag.registrate.util.entry.RegistryEntry<>("non_item"));
        Method addCreative = cls.getDeclaredMethod("addCreative", BuildCreativeModeTabContentsEvent.class);
        addCreative.invoke(null, tabEv);
        if (tabEv.parent.size() != 2 || tabEv.search.size() != 0) {
            throw new AssertionError("addCreative parent=" + tabEv.parent.size() + " search=" + tabEv.search.size());
        }
        System.out.println("RUNTIME_OK parent=" + ev.parent.size() + " search=" + ev.search.size() + " addCreativeParent=" + tabEv.parent.size() + " addCreativeSearch=" + tabEv.search.size());
    }
}
""",
}


def compile_helper(tmp: Path) -> tuple[str, Path, Path]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    if not asm_cp:
        raise RuntimeError("OW2 ASM 9.x jars not found")
    src = tmp / "PatchDnDesiresCreativeTab.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    out_dir = tmp / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    cp_sep = ";" if sys.platform == "win32" else ":"
    subprocess.run(
        [str(javac_bin), "-cp", asm_cp, "-d", str(out_dir), str(src)],
        check=True,
        capture_output=True,
        text=True,
    )
    return f"{out_dir}{cp_sep}{asm_cp}", Path(java_bin), Path(javac_bin)


def run_helper(java_bin: Path, cp: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(java_bin), "-cp", cp, "PatchDnDesiresCreativeTab", *args],
        capture_output=True,
        text=True,
    )


def process_jar(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: missing {TARGET_CLASS} in {jar_path.name}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)

    with tempfile.TemporaryDirectory(prefix="w4_dnd_tab_") as td:
        tmp = Path(td)
        cp, java_bin, _ = compile_helper(tmp)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        if not apply:
            r = run_helper(java_bin, cp, ["check", str(in_cls)])
            if r.stdout.strip():
                print(r.stdout.strip())
            if r.stderr.strip():
                print(r.stderr.strip(), file=sys.stderr)
            return r.returncode if r.returncode in (0, 1) else 2

        r = run_helper(java_bin, cp, ["apply", str(in_cls), str(out_cls)])
        if r.stdout.strip():
            print(r.stdout.strip())
        if r.returncode != 0:
            if r.stderr.strip():
                print(r.stderr.strip(), file=sys.stderr)
            return 2
        if not out_cls.is_file():
            # Already patched (idempotent no-op)
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        verify_zip_integrity(jar_path)
        print(f"JAR_UPDATED: {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0


def run_runtime_test(patched_cls: bytes, tmp: Path, java_bin: Path, javac_bin: Path) -> bool:
    rt_src = tmp / "rt_src"
    rt_out = tmp / "rt_out"
    rt_out.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    for rel, code in RUNTIME_STUBS.items():
        fp = rt_src / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(code, encoding="utf-8")
        files.append(str(fp))
    subprocess.run([str(javac_bin), "-d", str(rt_out), *files], check=True, capture_output=True, text=True)
    dest = rt_out / TARGET_CLASS
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(patched_cls)
    r = subprocess.run(
        [str(java_bin), "-Xverify:all", "-cp", str(rt_out), "TestDnDesiresTab"],
        capture_output=True,
        text=True,
    )
    print(f"RUNTIME_TEST rc={r.returncode} out={r.stdout.strip()} err={r.stderr.strip()}")
    return r.returncode == 0 and "RUNTIME_OK parent=3 search=1" in r.stdout


def self_test(source_jar: Path) -> int:
    if not source_jar.is_file():
        print(f"ERROR: source JAR not found: {source_jar}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="w4_dnd_st_") as td:
        tmp = Path(td)
        jar_a = tmp / "a.jar"
        jar_b = tmp / "b.jar"
        shutil.copy2(source_jar, jar_a)
        shutil.copy2(source_jar, jar_b)

        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n")
        neg_ok = process_jar(neg_jar, apply=False) == 2

        rc_pre = process_jar(jar_a, apply=False)
        rc_app1 = process_jar(jar_a, apply=True)
        h1 = sha256_file(jar_a)
        rc_chk = process_jar(jar_a, apply=False)
        rc_app2 = process_jar(jar_a, apply=True)
        h2 = sha256_file(jar_a)
        rc_appb = process_jar(jar_b, apply=True)
        hb = sha256_file(jar_b)
        verify_zip_integrity(jar_a)

        with zipfile.ZipFile(jar_a, "r") as z:
            patched_cls = z.read(TARGET_CLASS)
        _, java_bin, javac_bin = compile_helper(tmp)
        rt_ok = run_runtime_test(patched_cls, tmp, java_bin, javac_bin)

        idem = rc_app1 == 0 and rc_chk == 0 and rc_app2 == 0 and h1 == h2
        det = rc_appb == 0 and h1 == hb
        ok = rc_pre in (0, 1) and idem and det and neg_ok and rt_ok
        print(f"SELF_TEST PRE={rc_pre} IDEM={idem} DET={det} NEG={neg_ok} RT={rt_ok} OK={ok} SHA256={h1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, help=f"Path to {TARGET_JAR_NAME}")
    ap.add_argument("target", nargs="?", type=Path, help="Optional jar path or mods directory")
    args = ap.parse_args()

    jar_path = args.jar or args.target
    if jar_path is not None and jar_path.is_dir():
        jar_path = jar_path / TARGET_JAR_NAME
    if jar_path is None:
        ap.error("--jar or target path is required")

    if args.self_test:
        return self_test(jar_path)
    return process_jar(jar_path, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
