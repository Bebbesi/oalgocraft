#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FarmersDelight-Suite-26.4.jar:
Cache ItemAbilityIngredient.items() and add cached ItemAbilityIngredient.display().

Root cause:
  In Farmer's Delight (`vectorwing/farmersdelight/common/crafting/ingredient/ItemAbilityIngredient`),
  `items()` streams all ~40,000 entries of `BuiltInRegistries.ITEM.listElements()`, allocating a
  fresh `new ItemStack(ref)` and invoking `canPerformAction(this.itemAbility)` on EVERY call,
  and inherits `ICustomIngredient.display()` which re-calls `items()` to build a fresh
  `SlotDisplay.Composite` every time.

  During JEI startup, ~425+ cutting/tool recipes across Farmer's Delight and Create Central Kitchen
  invoke `items()`/`display()` repeatedly (~48M ItemStack allocations), costing 4-15s per startup.

Bytecode fix (ClassWriter(COMPUTE_MAXS) + explicit FrameNodes + CheckClassAdapter/BasicVerifier):
  - Synthesize `vectorwing/farmersdelight/common/crafting/ingredient/OalgoItemAbilityCache` with
    `ConcurrentHashMap<ItemAbility, List<Holder<Item>>>` and
    `ConcurrentHashMap<ItemAbility, SlotDisplay>` caches.
  - Replace `ItemAbilityIngredient.items()` to delegate to `OalgoItemAbilityCache.items(this.itemAbility)`.
  - Add `ItemAbilityIngredient.display()` delegating to `OalgoItemAbilityCache.display(this.itemAbility)`.
  - Add marker field `oalgo$fdItemAbilityCache26:Z` on `ItemAbilityIngredient`.

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar and
existing stored entries kept ZIP_STORED, stale signatures stripped.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import atomic_replace, find_asm_classpath, find_java_tool, is_signature_entry, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

TARGET_CLASS = "vectorwing/farmersdelight/common/crafting/ingredient/ItemAbilityIngredient.class"
CACHE_CLASS = "vectorwing/farmersdelight/common/crafting/ingredient/OalgoItemAbilityCache.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class FdItemAbilityCachePatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String ING_OWNER = "vectorwing/farmersdelight/common/crafting/ingredient/ItemAbilityIngredient";
    static final String CACHE_OWNER = "vectorwing/farmersdelight/common/crafting/ingredient/OalgoItemAbilityCache";
    static final String MARKER_FIELD = "oalgo$fdItemAbilityCache26";

    static final String ITEM_ABILITY = "net/neoforged/neoforge/common/ItemAbility";
    static final String ITEM_ABILITY_DESC = "L" + ITEM_ABILITY + ";";
    static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DEFAULTED_REG = "net/minecraft/core/DefaultedRegistry";
    static final String DEFAULTED_REG_DESC = "L" + DEFAULTED_REG + ";";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_DESC = "L" + HOLDER + ";";
    static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String SLOT_DISPLAY = "net/minecraft/world/item/crafting/display/SlotDisplay";
    static final String SLOT_DISPLAY_DESC = "L" + SLOT_DISPLAY + ";";
    static final String SLOT_EMPTY = SLOT_DISPLAY + "$Empty";
    static final String SLOT_EMPTY_DESC = "L" + SLOT_EMPTY + ";";
    static final String SLOT_ITEM = SLOT_DISPLAY + "$ItemSlotDisplay";
    static final String SLOT_COMP = SLOT_DISPLAY + "$Composite";

    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String CHM_DESC = "L" + CHM + ";";
    static final String LIST = "java/util/List";
    static final String LIST_DESC = "L" + LIST + ";";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String COLLECTIONS = "java/util/Collections";
    static final String STREAM = "java/util/stream/Stream";
    static final String STREAM_DESC = "L" + STREAM + ";";
    static final String ITERATOR = "java/util/Iterator";
    static final String THROWABLE = "java/lang/Throwable";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: FdItemAbilityCachePatcher <check|apply> <ItemAbilityIngredient.class> <OalgoItemAbilityCache.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path ingPath = Path.of(args[1]);
        Path cachePath = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(ingPath);
        ClassNode cn = readClass(raw);
        if (!validatePreconditions(cn)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasMarker = findField(cn, MARKER_FIELD, "Z") != null;
        boolean hasCacheClass = Files.exists(cachePath);
        boolean hasDisplay = findMethod(cn, "display", "()" + SLOT_DISPLAY_DESC) != null;

        if ("check".equals(mode)) {
            System.exit((hasMarker && hasCacheClass && hasDisplay) ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (hasMarker && hasCacheClass && hasDisplay) {
                System.exit(RC_OK);
            }
            byte[] cacheBytes = buildCacheClass();
            verifyClassBytes(cacheBytes);
            Files.write(cachePath, cacheBytes);

            patchIngredient(cn);
            byte[] ingOut = writeAndVerify(raw, cn);
            Files.write(ingPath, ingOut);
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean validatePreconditions(ClassNode cn) {
        if (!ING_OWNER.equals(cn.name)) {
            System.err.println("Unexpected class name: " + cn.name);
            return false;
        }
        if (findField(cn, "itemAbility", ITEM_ABILITY_DESC) == null) {
            System.err.println("Missing ItemAbilityIngredient.itemAbility field");
            return false;
        }
        if (findMethod(cn, "items", "()" + STREAM_DESC) == null) {
            System.err.println("Missing ItemAbilityIngredient.items() method");
            return false;
        }
        return true;
    }

    static void patchIngredient(ClassNode cn) {
        if (findField(cn, MARKER_FIELD, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER_FIELD,
                    "Z",
                    null,
                    Integer.valueOf(1)));
        }

        MethodNode itemsMn = findMethod(cn, "items", "()" + STREAM_DESC);
        itemsMn.instructions.clear();
        itemsMn.tryCatchBlocks.clear();
        itemsMn.localVariables = null;
        itemsMn.instructions.add(new VarInsnNode(ALOAD, 0));
        itemsMn.instructions.add(new FieldInsnNode(GETFIELD, ING_OWNER, "itemAbility", ITEM_ABILITY_DESC));
        itemsMn.instructions.add(new MethodInsnNode(
                INVOKESTATIC, CACHE_OWNER, "items", "(" + ITEM_ABILITY_DESC + ")" + STREAM_DESC, false));
        itemsMn.instructions.add(new InsnNode(ARETURN));

        MethodNode displayMn = findMethod(cn, "display", "()" + SLOT_DISPLAY_DESC);
        if (displayMn == null) {
            displayMn = new MethodNode(ACC_PUBLIC, "display", "()" + SLOT_DISPLAY_DESC, null, null);
            cn.methods.add(displayMn);
        } else {
            displayMn.instructions.clear();
            displayMn.tryCatchBlocks.clear();
            displayMn.localVariables = null;
        }
        displayMn.instructions.add(new VarInsnNode(ALOAD, 0));
        displayMn.instructions.add(new FieldInsnNode(GETFIELD, ING_OWNER, "itemAbility", ITEM_ABILITY_DESC));
        displayMn.instructions.add(new MethodInsnNode(
                INVOKESTATIC, CACHE_OWNER, "display", "(" + ITEM_ABILITY_DESC + ")" + SLOT_DISPLAY_DESC, false));
        displayMn.instructions.add(new InsnNode(ARETURN));
    }

    static byte[] buildCacheClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = CACHE_OWNER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "ITEMS_CACHE", CHM_DESC, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "DISPLAY_CACHE", CHM_DESC, null, null));

        // private <init>()
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // static <clinit>()
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, CHM));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, CACHE_OWNER, "ITEMS_CACHE", CHM_DESC));
        clinit.instructions.add(new TypeInsnNode(NEW, CHM));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, CACHE_OWNER, "DISPLAY_CACHE", CHM_DESC));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // public static List getHolders(ItemAbility ability)
        // locals: 0=ability, 1=cached/list, 2=it/unmod, 3=ref/prev
        MethodNode getHolders = new MethodNode(
                ACC_PUBLIC | ACC_STATIC, "getHolders", "(" + ITEM_ABILITY_DESC + ")" + LIST_DESC, null, null);
        InsnList gh = getHolders.instructions;
        LabelNode ghNonNull = new LabelNode();
        LabelNode ghMiss = new LabelNode();
        LabelNode ghLoop = new LabelNode();
        LabelNode ghLoopEnd = new LabelNode();
        LabelNode ghTryStart = new LabelNode();
        LabelNode ghTryEnd = new LabelNode();
        LabelNode ghCatch = new LabelNode();
        LabelNode ghReturnNew = new LabelNode();

        getHolders.tryCatchBlocks.add(new TryCatchBlockNode(ghTryStart, ghTryEnd, ghCatch, THROWABLE));

        gh.add(new VarInsnNode(ALOAD, 0));
        gh.add(new JumpInsnNode(IFNONNULL, ghNonNull));
        gh.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyList", "()" + LIST_DESC, false));
        gh.add(new InsnNode(ARETURN));

        gh.add(ghNonNull);
        gh.add(new FrameNode(F_NEW, 1, new Object[] { ITEM_ABILITY }, 0, new Object[] {}));
        gh.add(new FieldInsnNode(GETSTATIC, CACHE_OWNER, "ITEMS_CACHE", CHM_DESC));
        gh.add(new VarInsnNode(ALOAD, 0));
        gh.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gh.add(new TypeInsnNode(CHECKCAST, LIST));
        gh.add(new VarInsnNode(ASTORE, 1));
        gh.add(new VarInsnNode(ALOAD, 1));
        gh.add(new JumpInsnNode(IFNULL, ghMiss));
        gh.add(new VarInsnNode(ALOAD, 1));
        gh.add(new InsnNode(ARETURN));

        gh.add(ghMiss);
        gh.add(new FrameNode(F_NEW, 1, new Object[] { ITEM_ABILITY }, 0, new Object[] {}));
        gh.add(new TypeInsnNode(NEW, ARRAY_LIST));
        gh.add(new InsnNode(DUP));
        gh.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
        gh.add(new VarInsnNode(ASTORE, 1));
        gh.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", DEFAULTED_REG_DESC));
        gh.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "listElements", "()" + STREAM_DESC, true));
        gh.add(new MethodInsnNode(INVOKEINTERFACE, STREAM, "iterator", "()Ljava/util/Iterator;", true));
        gh.add(new VarInsnNode(ASTORE, 2));

        gh.add(ghLoop);
        gh.add(new FrameNode(F_NEW, 3, new Object[] { ITEM_ABILITY, ARRAY_LIST, ITERATOR }, 0, new Object[] {}));
        gh.add(new VarInsnNode(ALOAD, 2));
        gh.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
        gh.add(new JumpInsnNode(IFEQ, ghLoopEnd));
        gh.add(new VarInsnNode(ALOAD, 2));
        gh.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
        gh.add(new TypeInsnNode(CHECKCAST, HOLDER_REF));
        gh.add(new VarInsnNode(ASTORE, 3));

        gh.add(ghTryStart);
        gh.add(new TypeInsnNode(NEW, ITEM_STACK));
        gh.add(new InsnNode(DUP));
        gh.add(new VarInsnNode(ALOAD, 3));
        gh.add(new MethodInsnNode(INVOKESPECIAL, ITEM_STACK, "<init>", "(" + HOLDER_DESC + ")V", false));
        gh.add(new VarInsnNode(ALOAD, 0));
        gh.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "canPerformAction", "(" + ITEM_ABILITY_DESC + ")Z", false));
        gh.add(new JumpInsnNode(IFEQ, ghTryEnd));
        gh.add(new VarInsnNode(ALOAD, 1));
        gh.add(new VarInsnNode(ALOAD, 3));
        gh.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        gh.add(new InsnNode(POP));
        gh.add(ghTryEnd);
        gh.add(new FrameNode(F_NEW, 3, new Object[] { ITEM_ABILITY, ARRAY_LIST, ITERATOR }, 0, new Object[] {}));
        gh.add(new JumpInsnNode(GOTO, ghLoop));

        gh.add(ghCatch);
        gh.add(new FrameNode(F_NEW, 3, new Object[] { ITEM_ABILITY, ARRAY_LIST, ITERATOR }, 1, new Object[] { THROWABLE }));
        gh.add(new InsnNode(POP));
        gh.add(new JumpInsnNode(GOTO, ghLoop));

        gh.add(ghLoopEnd);
        gh.add(new FrameNode(F_NEW, 2, new Object[] { ITEM_ABILITY, ARRAY_LIST }, 0, new Object[] {}));
        gh.add(new VarInsnNode(ALOAD, 1));
        gh.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "unmodifiableList", "(" + LIST_DESC + ")" + LIST_DESC, false));
        gh.add(new VarInsnNode(ASTORE, 2));
        gh.add(new FieldInsnNode(GETSTATIC, CACHE_OWNER, "ITEMS_CACHE", CHM_DESC));
        gh.add(new VarInsnNode(ALOAD, 0));
        gh.add(new VarInsnNode(ALOAD, 2));
        gh.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        gh.add(new TypeInsnNode(CHECKCAST, LIST));
        gh.add(new VarInsnNode(ASTORE, 3));
        gh.add(new VarInsnNode(ALOAD, 3));
        gh.add(new JumpInsnNode(IFNULL, ghReturnNew));
        gh.add(new VarInsnNode(ALOAD, 3));
        gh.add(new InsnNode(ARETURN));

        gh.add(ghReturnNew);
        gh.add(new FrameNode(F_NEW, 3, new Object[] { ITEM_ABILITY, ARRAY_LIST, LIST }, 0, new Object[] {}));
        gh.add(new VarInsnNode(ALOAD, 2));
        gh.add(new InsnNode(ARETURN));
        cn.methods.add(getHolders);

        // public static Stream items(ItemAbility ability)
        MethodNode items = new MethodNode(
                ACC_PUBLIC | ACC_STATIC, "items", "(" + ITEM_ABILITY_DESC + ")" + STREAM_DESC, null, null);
        items.instructions.add(new VarInsnNode(ALOAD, 0));
        items.instructions.add(new MethodInsnNode(
                INVOKESTATIC, CACHE_OWNER, "getHolders", "(" + ITEM_ABILITY_DESC + ")" + LIST_DESC, false));
        items.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "stream", "()" + STREAM_DESC, true));
        items.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(items);

        // public static SlotDisplay display(ItemAbility ability)
        // locals: 0=ability, 1=cached/holders, 2=n, 3=children/result, 4=i/prev
        MethodNode disp = new MethodNode(
                ACC_PUBLIC | ACC_STATIC, "display", "(" + ITEM_ABILITY_DESC + ")" + SLOT_DISPLAY_DESC, null, null);
        InsnList dp = disp.instructions;
        LabelNode dpNonNull = new LabelNode();
        LabelNode dpMiss = new LabelNode();
        LabelNode dpCheckOne = new LabelNode();
        LabelNode dpMany = new LabelNode();
        LabelNode dpLoop = new LabelNode();
        LabelNode dpLoopDone = new LabelNode();
        LabelNode dpStore = new LabelNode();
        LabelNode dpReturnNew = new LabelNode();

        dp.add(new VarInsnNode(ALOAD, 0));
        dp.add(new JumpInsnNode(IFNONNULL, dpNonNull));
        dp.add(new FieldInsnNode(GETSTATIC, SLOT_EMPTY, "INSTANCE", SLOT_EMPTY_DESC));
        dp.add(new InsnNode(ARETURN));

        dp.add(dpNonNull);
        dp.add(new FrameNode(F_NEW, 1, new Object[] { ITEM_ABILITY }, 0, new Object[] {}));
        dp.add(new FieldInsnNode(GETSTATIC, CACHE_OWNER, "DISPLAY_CACHE", CHM_DESC));
        dp.add(new VarInsnNode(ALOAD, 0));
        dp.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        dp.add(new TypeInsnNode(CHECKCAST, SLOT_DISPLAY));
        dp.add(new VarInsnNode(ASTORE, 1));
        dp.add(new VarInsnNode(ALOAD, 1));
        dp.add(new JumpInsnNode(IFNULL, dpMiss));
        dp.add(new VarInsnNode(ALOAD, 1));
        dp.add(new InsnNode(ARETURN));

        dp.add(dpMiss);
        dp.add(new FrameNode(F_NEW, 1, new Object[] { ITEM_ABILITY }, 0, new Object[] {}));
        dp.add(new VarInsnNode(ALOAD, 0));
        dp.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "getHolders", "(" + ITEM_ABILITY_DESC + ")" + LIST_DESC, false));
        dp.add(new VarInsnNode(ASTORE, 1));
        dp.add(new VarInsnNode(ALOAD, 1));
        dp.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        dp.add(new VarInsnNode(ISTORE, 2));

        dp.add(new VarInsnNode(ILOAD, 2));
        dp.add(new JumpInsnNode(IFNE, dpCheckOne));
        dp.add(new FieldInsnNode(GETSTATIC, SLOT_EMPTY, "INSTANCE", SLOT_EMPTY_DESC));
        dp.add(new VarInsnNode(ASTORE, 3));
        dp.add(new JumpInsnNode(GOTO, dpStore));

        dp.add(dpCheckOne);
        dp.add(new FrameNode(F_NEW, 3, new Object[] { ITEM_ABILITY, LIST, INTEGER }, 0, new Object[] {}));
        dp.add(new VarInsnNode(ILOAD, 2));
        dp.add(new InsnNode(ICONST_1));
        dp.add(new JumpInsnNode(IF_ICMPNE, dpMany));
        dp.add(new TypeInsnNode(NEW, SLOT_ITEM));
        dp.add(new InsnNode(DUP));
        dp.add(new VarInsnNode(ALOAD, 1));
        dp.add(new InsnNode(ICONST_0));
        dp.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        dp.add(new TypeInsnNode(CHECKCAST, HOLDER));
        dp.add(new MethodInsnNode(INVOKESPECIAL, SLOT_ITEM, "<init>", "(" + HOLDER_DESC + ")V", false));
        dp.add(new VarInsnNode(ASTORE, 3));
        dp.add(new JumpInsnNode(GOTO, dpStore));

        dp.add(dpMany);
        dp.add(new FrameNode(F_NEW, 3, new Object[] { ITEM_ABILITY, LIST, INTEGER }, 0, new Object[] {}));
        dp.add(new TypeInsnNode(NEW, ARRAY_LIST));
        dp.add(new InsnNode(DUP));
        dp.add(new VarInsnNode(ILOAD, 2));
        dp.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        dp.add(new VarInsnNode(ASTORE, 3));
        dp.add(new InsnNode(ICONST_0));
        dp.add(new VarInsnNode(ISTORE, 4));

        dp.add(dpLoop);
        dp.add(new FrameNode(F_NEW, 5, new Object[] { ITEM_ABILITY, LIST, INTEGER, ARRAY_LIST, INTEGER }, 0, new Object[] {}));
        dp.add(new VarInsnNode(ILOAD, 4));
        dp.add(new VarInsnNode(ILOAD, 2));
        dp.add(new JumpInsnNode(IF_ICMPGE, dpLoopDone));
        dp.add(new VarInsnNode(ALOAD, 3));
        dp.add(new TypeInsnNode(NEW, SLOT_ITEM));
        dp.add(new InsnNode(DUP));
        dp.add(new VarInsnNode(ALOAD, 1));
        dp.add(new VarInsnNode(ILOAD, 4));
        dp.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        dp.add(new TypeInsnNode(CHECKCAST, HOLDER));
        dp.add(new MethodInsnNode(INVOKESPECIAL, SLOT_ITEM, "<init>", "(" + HOLDER_DESC + ")V", false));
        dp.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        dp.add(new InsnNode(POP));
        dp.add(new IincInsnNode(4, 1));
        dp.add(new JumpInsnNode(GOTO, dpLoop));

        dp.add(dpLoopDone);
        dp.add(new FrameNode(F_NEW, 4, new Object[] { ITEM_ABILITY, LIST, INTEGER, ARRAY_LIST }, 0, new Object[] {}));
        dp.add(new TypeInsnNode(NEW, SLOT_COMP));
        dp.add(new InsnNode(DUP));
        dp.add(new VarInsnNode(ALOAD, 3));
        dp.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "unmodifiableList", "(" + LIST_DESC + ")" + LIST_DESC, false));
        dp.add(new MethodInsnNode(INVOKESPECIAL, SLOT_COMP, "<init>", "(" + LIST_DESC + ")V", false));
        dp.add(new VarInsnNode(ASTORE, 3));

        dp.add(dpStore);
        dp.add(new FrameNode(F_NEW, 4, new Object[] { ITEM_ABILITY, LIST, INTEGER, SLOT_DISPLAY }, 0, new Object[] {}));
        dp.add(new FieldInsnNode(GETSTATIC, CACHE_OWNER, "DISPLAY_CACHE", CHM_DESC));
        dp.add(new VarInsnNode(ALOAD, 0));
        dp.add(new VarInsnNode(ALOAD, 3));
        dp.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        dp.add(new TypeInsnNode(CHECKCAST, SLOT_DISPLAY));
        dp.add(new VarInsnNode(ASTORE, 4));
        dp.add(new VarInsnNode(ALOAD, 4));
        dp.add(new JumpInsnNode(IFNULL, dpReturnNew));
        dp.add(new VarInsnNode(ALOAD, 4));
        dp.add(new InsnNode(ARETURN));

        dp.add(dpReturnNew);
        dp.add(new FrameNode(F_NEW, 4, new Object[] { ITEM_ABILITY, LIST, INTEGER, SLOT_DISPLAY }, 0, new Object[] {}));
        dp.add(new VarInsnNode(ALOAD, 3));
        dp.add(new InsnNode(ARETURN));
        cn.methods.add(disp);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out);
        return out;
    }

    static void verifyClassBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + vcn.name);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            String key = mn.name + mn.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + vcn.name);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    javac = find_java_tool("javac")
    src = work_dir / "FdItemAbilityCachePatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    cmd = [javac, "--release", "21", "-cp", asm_cp, str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(f"[ERROR] javac failed:\n{res.stdout}\n{res.stderr}\n")
        sys.exit(2)
    return work_dir


def run_java_patcher(
    work_dir: pathlib.Path,
    asm_cp: str,
    mode: str,
    ing_path: pathlib.Path,
    cache_path: pathlib.Path,
) -> subprocess.CompletedProcess:
    java = find_java_tool("java")
    cp = f"{work_dir}{os.pathsep}{asm_cp}"
    cmd = [java, "-cp", cp, "FdItemAbilityCachePatcher", mode, str(ing_path), str(cache_path)]
    return subprocess.run(cmd, capture_output=True, text=True)


def resolve_jar(path_arg: str) -> pathlib.Path:
    p = pathlib.Path(path_arg)
    if p.is_dir():
        cand = p / "FarmersDelight-Suite-26.4.jar"
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"FarmersDelight-Suite-26.4.jar not found in {p}")
    if not p.is_file():
        raise FileNotFoundError(f"JAR not found: {p}")
    return p


def rewrite_jar(jar_path: pathlib.Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[bytes, int]] = {}
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in updates:
                entries[name] = (updates[name], zipfile.ZIP_DEFLATED)
                continue
            data = zin.read(name)
            compress = (
                zipfile.ZIP_STORED
                if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                or info.compress_type == zipfile.ZIP_STORED
                else zipfile.ZIP_DEFLATED
            )
            entries[name] = (data, compress)
        for name, data in updates.items():
            if name not in entries:
                entries[name] = (data, zipfile.ZIP_DEFLATED)

    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                data, compress = entries[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = compress
                zi.external_attr = 0o100644 << 16
                if compress == zipfile.ZIP_DEFLATED:
                    zout.writestr(zi, data, compress_type=compress, compresslevel=DEFLATE_LEVEL)
                else:
                    zout.writestr(zi, data, compress_type=compress)
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied")
    group.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    args = ap.parse_args()

    mode = "check" if args.check else "apply"
    jar_path = resolve_jar(args.check or args.apply)
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="fd_item_ability_cache_") as td:
        work = pathlib.Path(td)
        compile_java_patcher(work, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if TARGET_CLASS not in names:
                sys.stderr.write(f"[ERROR] Missing {TARGET_CLASS} in {jar_path}\n")
                return 2
            ing_path = work / "ItemAbilityIngredient.class"
            ing_path.write_bytes(zf.read(TARGET_CLASS))
            cache_path = work / "OalgoItemAbilityCache.class"
            if CACHE_CLASS in names:
                cache_path.write_bytes(zf.read(CACHE_CLASS))

        res = run_java_patcher(work, asm_cp, mode, ing_path, cache_path)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if mode == "check":
            return res.returncode

        if res.returncode != 0:
            return res.returncode

        before_sha = sha256_file(jar_path)
        with zipfile.ZipFile(jar_path, "r") as zf:
            old_ing = zf.read(TARGET_CLASS)
            old_cache = zf.read(CACHE_CLASS) if CACHE_CLASS in zf.namelist() else None
        new_ing = ing_path.read_bytes()
        new_cache = cache_path.read_bytes()
        if old_ing == new_ing and old_cache == new_cache:
            print(f"[OK] {jar_path.name} already patched (sha256={before_sha[:12]})")
            return 0

        rewrite_jar(jar_path, {TARGET_CLASS: new_ing, CACHE_CLASS: new_cache})
        after_sha = sha256_file(jar_path)
        print(f"[PATCHED] {jar_path.name} (sha256={before_sha[:12]} -> {after_sha[:12]})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
