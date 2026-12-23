#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Fix Create RecipeTrie unbound TagKey UnsupportedOperationException / IllegalStateException.

Root cause:
  Legacy Create / addon recipes referencing fluid or item tags (e.g.
  TagKey[minecraft:fluid / c:plantoil]) decoded via FluidIngredientOld or
  CreateCodecs wrap HolderSet.emptyNamed(BuiltInRegistries.{FLUID,ITEM}, tagKey)
  (MC 26.4 HolderSet$1), whose contents() unconditionally throws
  UnsupportedOperationException("Tag ... can't be dereferenced during construction").
  When BasinOperatingBlockEntity.getMatchingRecipes() builds the cached RecipeTrie
  via RecipeTrieFinder.get(), RecipeTrie$Builder.createRecipe() calls
  CreateRecipeHelper.getFluids(SizedFluidIngredient) / getItems(Ingredient) /
  Ingredient.isEmpty(), throwing inside Guava Cache.get() so the RecipeTrie is
  NEVER cached. Every basin tick then re-runs RecipeTrie construction, allocates
  stacktraces, logs ERROR, and falls back to slow full-recipe scans.

Fix (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  1. Synthesize com/simibubi/create/foundation/recipe/trie/OalgoCreateRecipeTagGuard:
     - isIngredientEmpty(Ingredient) / isIngredientSimple(Ingredient): catch
       UnsupportedOperationException | IllegalStateException (returning false on
       unbound tags so RecipeTrie$Builder never treats an unbound tag as Universal).
     - resolveUnboundFluids(SizedFluidIngredient) / resolveUnboundItems(Ingredient):
       on UOE/ISE, unwrap TagKey via HolderSet.unwrapKey() and resolve the live
       bound HolderSet$Named from BuiltInRegistries.{FLUID,ITEM}.get(tagKey)
       (supporting SimpleFluidIngredient, DataComponentFluidIngredient,
       CustomDisplayFluidIngredient, and CompoundFluidIngredient), returning empty
       arrays when a tag has no bound entries in this pack.
     - fluidTagHolderSet(HolderOwner, TagKey) / itemTagHolderSet(HolderOwner, TagKey):
       prefer live BuiltInRegistries.{FLUID,ITEM}.get(tagKey) before falling back
       to HolderSet.emptyNamed(owner, tagKey).
  2. CreateRecipeHelper.{getIngredients, getItems, getFluids}: wrap original bodies
     in try/catch (UnsupportedOperationException | IllegalStateException) with
     explicit F_FULL handler frames delegating to List.of() /
     OalgoCreateRecipeTagGuard.{resolveUnboundItems, resolveUnboundFluids}.
  3. RecipeTrie$Builder.createRecipe: route Ingredient.isEmpty() and
     Ingredient.isSimple() through OalgoCreateRecipeTagGuard.
  4. FluidIngredientOld (4 lambda sites) and CreateCodecs (1 lambda site): route
     HolderSet.emptyNamed through OalgoCreateRecipeTagGuard.{fluid,item}TagHolderSet.

Preserves ALL prior Create-Suite fixes (#284-#386) and META-INF/jarjar + META-INF/jars
nested JAR ZIP_STORED entries. Strict precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

GUARD_HELPER_REL = "com/simibubi/create/foundation/recipe/trie/OalgoCreateRecipeTagGuard.class"

TARGET_CLASSES: tuple[str, ...] = (
    "com/simibubi/create/foundation/data/datagen/CreateRecipeHelper.class",
    "com/simibubi/create/foundation/recipe/trie/RecipeTrie$Builder.class",
    "com/simibubi/create/foundation/fluid/FluidIngredientOld.class",
    "com/simibubi/create/foundation/codec/CreateCodecs.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V22CreateRecipeTriePatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String GUARD_OWNER = "com/simibubi/create/foundation/recipe/trie/OalgoCreateRecipeTagGuard";
    static final String GUARD_REL = GUARD_OWNER + ".class";

    static final String CRH_OWNER = "com/simibubi/create/foundation/data/datagen/CreateRecipeHelper";
    static final String TRIE_BUILDER_OWNER = "com/simibubi/create/foundation/recipe/trie/RecipeTrie$Builder";
    static final String FIO_OWNER = "com/simibubi/create/foundation/fluid/FluidIngredientOld";
    static final String CODECS_OWNER = "com/simibubi/create/foundation/codec/CreateCodecs";

    static final String ING_OWNER = "net/minecraft/world/item/crafting/Ingredient";
    static final String RECIPE_OWNER = "net/minecraft/world/item/crafting/Recipe";
    static final String IS_OWNER = "net/minecraft/world/item/ItemStack";
    static final String FS_OWNER = "net/neoforged/neoforge/fluids/FluidStack";
    static final String SFI_OWNER = "net/neoforged/neoforge/fluids/crafting/SizedFluidIngredient";
    static final String FI_OWNER = "net/neoforged/neoforge/fluids/crafting/FluidIngredient";
    static final String SIMPLE_FI_OWNER = "net/neoforged/neoforge/fluids/crafting/SimpleFluidIngredient";
    static final String DC_FI_OWNER = "net/neoforged/neoforge/fluids/crafting/DataComponentFluidIngredient";
    static final String CUSTOM_FI_OWNER = "net/neoforged/neoforge/fluids/crafting/CustomDisplayFluidIngredient";
    static final String COMPOUND_FI_OWNER = "net/neoforged/neoforge/fluids/crafting/CompoundFluidIngredient";

    static final String BUILTIN_REG_OWNER = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DEF_REG_OWNER = "net/minecraft/core/DefaultedRegistry";
    static final String HOLDER_OWNER = "net/minecraft/core/Holder";
    static final String HOLDER_OWNER_OWNER = "net/minecraft/core/HolderOwner";
    static final String HOLDER_SET_OWNER = "net/minecraft/core/HolderSet";
    static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    static final String TAG_KEY_OWNER = "net/minecraft/tags/TagKey";

    static final String OPTIONAL_OWNER = "java/util/Optional";
    static final String ARRAYLIST_OWNER = "java/util/ArrayList";
    static final String ITERATOR_OWNER = "java/util/Iterator";
    static final String LIST_OWNER = "java/util/List";
    static final String UOE_OWNER = "java/lang/UnsupportedOperationException";
    static final String ISE_OWNER = "java/lang/IllegalStateException";
    static final String RTE_OWNER = "java/lang/RuntimeException";

    static final String EMPTY_NAMED_DESC = "(Lnet/minecraft/core/HolderOwner;Lnet/minecraft/tags/TagKey;)Lnet/minecraft/core/HolderSet$Named;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V22CreateRecipeTriePatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        if (!checkOnly && !"apply".equals(args[0])) {
            System.err.println("PRECOND_FAIL: invalid mode " + args[0]);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int[] st = new int[5];
        st[0] = patchGuardHelper(inDir, outDir, checkOnly);
        st[1] = patchCreateRecipeHelper(inDir, outDir, checkOnly);
        st[2] = patchRecipeTrieBuilder(inDir, outDir, checkOnly);
        st[3] = patchFluidIngredientOld(inDir, outDir, checkOnly);
        st[4] = patchCreateCodecs(inDir, outDir, checkOnly);

        boolean needsPatch = false;
        for (int i = 0; i < st.length; i++) {
            if (st[i] == RC_PRECOND_FAIL) {
                System.err.println("PRECOND_FAIL: step " + i);
                System.exit(RC_PRECOND_FAIL);
            }
            if (st[i] == RC_NEEDS_PATCH) {
                needsPatch = true;
            }
        }
        if (checkOnly) {
            if (!needsPatch) {
                System.out.println("CHECK_OK: OalgoCreateRecipeTagGuard + CreateRecipeHelper + RecipeTrie$Builder + FluidIngredientOld + CreateCodecs patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: statuses=" + Arrays.toString(st));
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static ClassNode readClass(Path p, ClassReader[] crOut) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        if (crOut != null) {
            crOut[0] = cr;
        }
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = cr != null
                ? new ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
                : new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    static boolean hasTryCatchType(MethodNode mn, String exType) {
        if (mn.tryCatchBlocks == null) {
            return false;
        }
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (exType.equals(tcb.type)) {
                return true;
            }
        }
        return false;
    }

    static boolean callsOwnerMethod(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Step 0: Synthesize com/simibubi/create/foundation/recipe/trie/OalgoCreateRecipeTagGuard
    // -------------------------------------------------------------------------
    static byte[] buildGuardHelperBytes() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = GUARD_OWNER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "EMPTY_ITEMS", "[L" + IS_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "EMPTY_FLUIDS", "[L" + FS_OWNER + ";", null, null));

        // private <init>()V
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // static <clinit>()V
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(Opcodes.ICONST_0));
        clinit.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, IS_OWNER));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, GUARD_OWNER, "EMPTY_ITEMS", "[L" + IS_OWNER + ";"));
        clinit.instructions.add(new InsnNode(Opcodes.ICONST_0));
        clinit.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, FS_OWNER));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, GUARD_OWNER, "EMPTY_FLUIDS", "[L" + FS_OWNER + ";"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        // public static boolean isIngredientEmpty(Ingredient ing)
        cn.methods.add(buildIngredientBoolGuard("isIngredientEmpty", "isEmpty", true, false));

        // public static boolean isIngredientSimple(Ingredient ing)
        cn.methods.add(buildIngredientBoolGuard("isIngredientSimple", "isSimple", true, false));

        // public static HolderSet$Named fluidTagHolderSet(HolderOwner owner, TagKey tag)
        cn.methods.add(buildTagHolderSetMethod("fluidTagHolderSet", "FLUID"));

        // public static HolderSet$Named itemTagHolderSet(HolderOwner owner, TagKey tag)
        cn.methods.add(buildTagHolderSetMethod("itemTagHolderSet", "ITEM"));

        // public static ItemStack[] resolveUnboundItems(Ingredient ing)
        cn.methods.add(buildResolveUnboundItems());

        // private static void collectHolderSetFluids(HolderSet hs, ArrayList out)
        cn.methods.add(buildCollectHolderSetFluids());

        // private static void collectFluidIngredientSafe(FluidIngredient child, ArrayList out)
        cn.methods.add(buildCollectFluidIngredientSafe());

        // private static void collectFluidHolders(FluidIngredient fi, ArrayList out)
        cn.methods.add(buildCollectFluidHolders());

        // public static FluidStack[] resolveUnboundFluids(SizedFluidIngredient sfi)
        cn.methods.add(buildResolveUnboundFluids());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static MethodNode buildIngredientBoolGuard(String methodName, String targetMethod, boolean onNull, boolean onCatch) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                methodName,
                "(L" + ING_OWNER + ";)Z",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(onNull ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, targetMethod, "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{RTE_OWNER}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(onCatch ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE_OWNER));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE_OWNER));
        return mn;
    }

    static MethodNode buildTagHolderSetMethod(String methodName, String registryField) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                methodName,
                EMPTY_NAMED_DESC,
                null, null);
        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG_OWNER, registryField, "L" + DEF_REG_OWNER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG_OWNER, "get", "(L" + TAG_KEY_OWNER + ";)L" + OPTIONAL_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{HOLDER_OWNER_OWNER, TAG_KEY_OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER_SET_OWNER, "emptyNamed", EMPTY_NAMED_DESC, true));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildResolveUnboundItems() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "resolveUnboundItems",
                "(L" + ING_OWNER + ";)[L" + IS_OWNER + ";",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "isCustom", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "getValues", "()L" + HOLDER_SET_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET_OWNER, "unwrapKey", "()L" + OPTIONAL_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG_OWNER, "ITEM", "L" + DEF_REG_OWNER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG_OWNER, "get", "(L" + TAG_KEY_OWNER + ";)L" + OPTIONAL_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "isBound", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));

        il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST_OWNER, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "iterator", "()L" + ITERATOR_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                ING_OWNER, HOLDER_SET_OWNER, OPTIONAL_OWNER, DEF_REG_OWNER,
                OPTIONAL_OWNER, HOLDER_SET_NAMED, ARRAYLIST_OWNER, ITERATOR_OWNER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR_OWNER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, IS_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR_OWNER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IS_OWNER, "<init>", "(L" + HOLDER_OWNER + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                ING_OWNER, HOLDER_SET_OWNER, OPTIONAL_OWNER, DEF_REG_OWNER,
                OPTIONAL_OWNER, HOLDER_SET_NAMED, ARRAYLIST_OWNER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "size", "()I", false));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, IS_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + IS_OWNER + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING_OWNER}, 1, new Object[]{RTE_OWNER}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING_OWNER}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, GUARD_OWNER, "EMPTY_ITEMS", "[L" + IS_OWNER + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE_OWNER));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE_OWNER));
        return mn;
    }

    static MethodNode buildCollectHolderSetFluids() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "collectHolderSetFluids",
                "(L" + HOLDER_SET_OWNER + ";L" + ARRAYLIST_OWNER + ";)V",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET_OWNER, "unwrapKey", "()L" + OPTIONAL_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG_OWNER, "FLUID", "L" + DEF_REG_OWNER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG_OWNER, "get", "(L" + TAG_KEY_OWNER + ";)L" + OPTIONAL_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL_OWNER, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "isBound", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "iterator", "()L" + ITERATOR_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                HOLDER_SET_OWNER, ARRAYLIST_OWNER, OPTIONAL_OWNER, DEF_REG_OWNER,
                OPTIONAL_OWNER, HOLDER_SET_NAMED, ITERATOR_OWNER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR_OWNER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR_OWNER, "next", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{HOLDER_SET_OWNER, ARRAYLIST_OWNER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildCollectFluidIngredientSafe() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "collectFluidIngredientSafe",
                "(L" + FI_OWNER + ";L" + ARRAYLIST_OWNER + ";)V",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FI_OWNER, "fluids", "()L" + LIST_OWNER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "addAll", "(Ljava/util/Collection;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 1, new Object[]{RTE_OWNER}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "collectFluidHolders", "(L" + FI_OWNER + ";L" + ARRAYLIST_OWNER + ";)V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE_OWNER));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE_OWNER));
        return mn;
    }

    static MethodNode buildCollectFluidHolders() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "collectFluidHolders",
                "(L" + FI_OWNER + ";L" + ARRAYLIST_OWNER + ";)V",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lNotSimple = new LabelNode();
        LabelNode lNotDcfi = new LabelNode();
        LabelNode lNotCustom = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(lTryStart);
        // SimpleFluidIngredient
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SIMPLE_FI_OWNER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotSimple));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SIMPLE_FI_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIMPLE_FI_OWNER, "fluidSet", "()L" + HOLDER_SET_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "collectHolderSetFluids", "(L" + HOLDER_SET_OWNER + ";L" + ARRAYLIST_OWNER + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // DataComponentFluidIngredient
        il.add(lNotSimple);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, DC_FI_OWNER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotDcfi));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DC_FI_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DC_FI_OWNER, "fluidSet", "()L" + HOLDER_SET_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "collectHolderSetFluids", "(L" + HOLDER_SET_OWNER + ";L" + ARRAYLIST_OWNER + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // CustomDisplayFluidIngredient
        il.add(lNotDcfi);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CUSTOM_FI_OWNER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotCustom));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CUSTOM_FI_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CUSTOM_FI_OWNER, "base", "()L" + FI_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "collectFluidHolders", "(L" + FI_OWNER + ";L" + ARRAYLIST_OWNER + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // CompoundFluidIngredient
        il.add(lNotCustom);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, COMPOUND_FI_OWNER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND_FI_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_FI_OWNER, "children", "()L" + LIST_OWNER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST_OWNER, "iterator", "()L" + ITERATOR_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{FI_OWNER, ARRAYLIST_OWNER, ITERATOR_OWNER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR_OWNER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERATOR_OWNER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FI_OWNER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "collectFluidIngredientSafe", "(L" + FI_OWNER + ";L" + ARRAYLIST_OWNER + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 1, new Object[]{RTE_OWNER}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FI_OWNER, ARRAYLIST_OWNER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE_OWNER));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE_OWNER));
        return mn;
    }

    static MethodNode buildResolveUnboundFluids() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "resolveUnboundFluids",
                "(L" + SFI_OWNER + ";)[L" + FS_OWNER + ";",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SFI_OWNER, "ingredient", "()L" + FI_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SFI_OWNER, "amount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));

        il.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST_OWNER, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "collectFluidHolders", "(L" + FI_OWNER + ";L" + ARRAYLIST_OWNER + ";)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));

        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, FS_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                SFI_OWNER, FI_OWNER, Opcodes.INTEGER, ARRAYLIST_OWNER,
                Opcodes.INTEGER, "[L" + FS_OWNER + ";", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, FS_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAYLIST_OWNER, "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_OWNER));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FS_OWNER, "<init>", "(L" + HOLDER_OWNER + ";I)V", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                SFI_OWNER, FI_OWNER, Opcodes.INTEGER, ARRAYLIST_OWNER,
                Opcodes.INTEGER, "[L" + FS_OWNER + ";"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SFI_OWNER}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, GUARD_OWNER, "EMPTY_FLUIDS", "[L" + FS_OWNER + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static int patchGuardHelper(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] expected = buildGuardHelperBytes();
        Path existing = inDir.resolve(GUARD_REL);
        if (Files.isRegularFile(existing) && Arrays.equals(Files.readAllBytes(existing), expected)) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        Path dest = outDir.resolve(GUARD_REL);
        Files.createDirectories(dest.getParent());
        Files.write(dest, expected);
        return RC_NEEDS_PATCH;
    }

    // -------------------------------------------------------------------------
    // Step 1: CreateRecipeHelper.{getIngredients, getItems, getFluids}
    // -------------------------------------------------------------------------
    static void wrapMethodWithGuard(MethodNode mn, String argType, InsnList handlerBody) {
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        mn.instructions.insertBefore(mn.instructions.getFirst(), lStart);
        mn.instructions.add(lEnd);
        mn.instructions.add(lCatch);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{argType}, 1, new Object[]{RTE_OWNER}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(handlerBody);
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        if (mn.tryCatchBlocks == null) {
            mn.tryCatchBlocks = new ArrayList<>();
        }
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, UOE_OWNER));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, ISE_OWNER));
    }

    static int patchCreateRecipeHelper(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = CRH_OWNER + ".class";
        ClassReader[] crRef = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crRef);

        MethodNode mIngs = findMethod(cn, "getIngredients", "(L" + RECIPE_OWNER + ";)L" + LIST_OWNER + ";");
        MethodNode mItems = findMethod(cn, "getItems", "(L" + ING_OWNER + ";)[L" + IS_OWNER + ";");
        MethodNode mFluids = findMethod(cn, "getFluids", "(L" + SFI_OWNER + ";)[L" + FS_OWNER + ";");
        if (mIngs == null || mItems == null || mFluids == null) {
            System.err.println("PRECOND_FAIL: CreateRecipeHelper missing expected method(s)");
            return RC_PRECOND_FAIL;
        }

        boolean ingsDone = hasTryCatchType(mIngs, UOE_OWNER) && hasTryCatchType(mIngs, ISE_OWNER);
        boolean itemsDone = hasTryCatchType(mItems, UOE_OWNER) && hasTryCatchType(mItems, ISE_OWNER)
                && callsOwnerMethod(mItems, GUARD_OWNER, "resolveUnboundItems");
        boolean fluidsDone = hasTryCatchType(mFluids, UOE_OWNER) && hasTryCatchType(mFluids, ISE_OWNER)
                && callsOwnerMethod(mFluids, GUARD_OWNER, "resolveUnboundFluids");

        if (ingsDone && itemsDone && fluidsDone) {
            return RC_OK;
        }
        if (ingsDone || itemsDone || fluidsDone) {
            System.err.println("PRECOND_FAIL: CreateRecipeHelper partially patched");
            return RC_PRECOND_FAIL;
        }
        if (!callsOwnerMethod(mItems, ING_OWNER, "items") || !callsOwnerMethod(mFluids, FI_OWNER, "fluids")) {
            System.err.println("PRECOND_FAIL: CreateRecipeHelper unexpected method bodies");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        InsnList hIngs = new InsnList();
        hIngs.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST_OWNER, "of", "()L" + LIST_OWNER + ";", true));
        wrapMethodWithGuard(mIngs, RECIPE_OWNER, hIngs);

        InsnList hItems = new InsnList();
        hItems.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hItems.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "resolveUnboundItems", "(L" + ING_OWNER + ";)[L" + IS_OWNER + ";", false));
        wrapMethodWithGuard(mItems, ING_OWNER, hItems);

        InsnList hFluids = new InsnList();
        hFluids.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hFluids.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "resolveUnboundFluids", "(L" + SFI_OWNER + ";)[L" + FS_OWNER + ";", false));
        wrapMethodWithGuard(mFluids, SFI_OWNER, hFluids);

        writeClass(outDir, rel, crRef[0], cn);
        return RC_NEEDS_PATCH;
    }

    // -------------------------------------------------------------------------
    // Step 2: RecipeTrie$Builder.createRecipe
    // -------------------------------------------------------------------------
    static int patchRecipeTrieBuilder(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = TRIE_BUILDER_OWNER + ".class";
        ClassReader[] crRef = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crRef);

        MethodNode mCreate = findMethod(
                cn,
                "createRecipe",
                "(L" + RECIPE_OWNER + ";)Lcom/simibubi/create/foundation/recipe/trie/AbstractRecipe;");
        if (mCreate == null) {
            System.err.println("PRECOND_FAIL: RecipeTrie$Builder.createRecipe not found");
            return RC_PRECOND_FAIL;
        }

        int origEmpty = 0, origSimple = 0, patEmpty = 0, patSimple = 0;
        MethodInsnNode emptyNode = null;
        MethodInsnNode simpleNode = null;

        for (AbstractInsnNode n = mCreate.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && ING_OWNER.equals(mi.owner) && "isEmpty".equals(mi.name) && "()Z".equals(mi.desc)) {
                    origEmpty++;
                    emptyNode = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && ING_OWNER.equals(mi.owner) && "isSimple".equals(mi.name) && "()Z".equals(mi.desc)) {
                    origSimple++;
                    simpleNode = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && GUARD_OWNER.equals(mi.owner) && "isIngredientEmpty".equals(mi.name)) {
                    patEmpty++;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && GUARD_OWNER.equals(mi.owner) && "isIngredientSimple".equals(mi.name)) {
                    patSimple++;
                }
            }
        }

        if (patEmpty == 1 && patSimple == 1 && origEmpty == 0 && origSimple == 0) {
            return RC_OK;
        }
        if (origEmpty != 1 || origSimple != 1 || patEmpty != 0 || patSimple != 0) {
            System.err.println("PRECOND_FAIL: RecipeTrie$Builder.createRecipe unexpected counts orig=("
                    + origEmpty + "," + origSimple + ") pat=(" + patEmpty + "," + patSimple + ")");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        mCreate.instructions.set(emptyNode, new MethodInsnNode(
                Opcodes.INVOKESTATIC, GUARD_OWNER, "isIngredientEmpty", "(L" + ING_OWNER + ";)Z", false));
        mCreate.instructions.set(simpleNode, new MethodInsnNode(
                Opcodes.INVOKESTATIC, GUARD_OWNER, "isIngredientSimple", "(L" + ING_OWNER + ";)Z", false));

        writeClass(outDir, rel, crRef[0], cn);
        return RC_NEEDS_PATCH;
    }

    // -------------------------------------------------------------------------
    // Step 3 & 4: FluidIngredientOld (4 sites) and CreateCodecs (1 site)
    // -------------------------------------------------------------------------
    static int patchEmptyNamedCalls(
            Path inDir,
            Path outDir,
            boolean checkOnly,
            String owner,
            String guardMethod,
            int expectedCount) throws Exception {
        String rel = owner + ".class";
        ClassReader[] crRef = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crRef);

        List<MethodInsnNode> origSites = new ArrayList<>();
        int patchedCount = 0;

        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode) {
                    MethodInsnNode mi = (MethodInsnNode) n;
                    if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && HOLDER_SET_OWNER.equals(mi.owner)
                            && "emptyNamed".equals(mi.name)
                            && EMPTY_NAMED_DESC.equals(mi.desc)) {
                        origSites.add(mi);
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && GUARD_OWNER.equals(mi.owner)
                            && guardMethod.equals(mi.name)
                            && EMPTY_NAMED_DESC.equals(mi.desc)) {
                        patchedCount++;
                    }
                }
            }
        }

        if (patchedCount == expectedCount && origSites.isEmpty()) {
            return RC_OK;
        }
        if (origSites.size() != expectedCount || patchedCount != 0) {
            System.err.println("PRECOND_FAIL: " + owner + " emptyNamed counts orig="
                    + origSites.size() + " pat=" + patchedCount + " expected=" + expectedCount);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode) {
                    MethodInsnNode mi = (MethodInsnNode) n;
                    if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && HOLDER_SET_OWNER.equals(mi.owner)
                            && "emptyNamed".equals(mi.name)
                            && EMPTY_NAMED_DESC.equals(mi.desc)) {
                        MethodInsnNode rep = new MethodInsnNode(
                                Opcodes.INVOKESTATIC, GUARD_OWNER, guardMethod, EMPTY_NAMED_DESC, false);
                        mn.instructions.set(mi, rep);
                        n = rep;
                    }
                }
            }
        }

        writeClass(outDir, rel, crRef[0], cn);
        return RC_NEEDS_PATCH;
    }

    static int patchFluidIngredientOld(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        return patchEmptyNamedCalls(inDir, outDir, checkOnly, FIO_OWNER, "fluidTagHolderSet", 4);
    }

    static int patchCreateCodecs(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        return patchEmptyNamedCalls(inDir, outDir, checkOnly, CODECS_OWNER, "itemTagHolderSet", 1);
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path("C:/oalgocraft/_build/gradle-9.4.1/lib"),
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V22CreateRecipeTriePatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Fix Create RecipeTrie unbound TagKey UnsupportedOperationException in Create-Suite-26.4.jar."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 patched, rc=1 needs patch, rc=2 precond fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v22_create_recipetrie_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            if GUARD_HELPER_REL in names:
                dest = in_dir / GUARD_HELPER_REL
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(GUARD_HELPER_REL))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V22CreateRecipeTriePatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode == 2:
            return 2
        if args.check:
            return proc.returncode
        if proc.returncode != 0:
            return proc.returncode

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(
                f"PATCHED {len(replacements)} entries -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
