#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Quark-Suite-26.4.jar.

Fixes the intermittent JEI-AsyncStart failure on `quark:tweaks/crafting/slab_to_block`
(`Found a broken recipe, failed to setRecipe with RecipeLayoutBuilder`):

  1. SlabsToBlocksModule.<clinit> + onVisitShaped:
     - Replaces the non-thread-safe `new HashMap<>()` backing `SlabsToBlocksModule.recipes`
       with `new ConcurrentHashMap<>()`. Reload worker (`RecipeCrawlHandler$1.prepare` ->
       `onReset` -> `clear()`), server tick (`RecipeCrawlHandler.onTick` -> `onVisitShaped`
       -> `put()`), and JEI async startup (`SlabToBlockExtension.setRecipe` -> `entrySet()`)
       all access this map without synchronization.
     - Routes `recipes.put(k, v)` through `oalgo$putRecipe(Map, Object, Object)` so null
       keys/values and `Items.AIR` can never enter the `ConcurrentHashMap`.

  2. SlabToBlockRecipe.matches + assemble:
     - Routes `recipes.containsKey(item)` in `matches` through `oalgo$containsKey(Map, Object)`
       so null keys never throw `NullPointerException` on `ConcurrentHashMap`.
     - Replaces `containsKey` + `get` TOCTOU in `assemble` with a single `map.get(item)` lookup
       checking non-null, `!= Items.AIR`, and `!result.isEmpty()`.

  3. SlabToBlockExtension.setRecipe:
     - Extracts map iteration into `oalgo$collectSlabPairs(List, List, List)` that guards
       `recipes != null`, skips null/`Items.AIR`/non-`ItemLike` entries, constructs `ItemStack`s,
       and only adds a `(slab, slab, block)` triple when both `inStack` and `outStack` are
       non-empty. This keeps input and output slot ingredient counts identical after
       JEI's `DisplayIngredientAcceptor.addIngredients` filters invalid/empty stacks,
       preventing `IllegalArgumentException` in `createFocusLink`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (no automatic frame
recomputation), explicit `Opcodes.F_NEW` frames, `CheckClassAdapter`, `BasicVerifier`, fixed
ZIP timestamps, and atomic JAR replacement.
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Quark-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "org/violetmoon/quark/content/tweaks/module/SlabsToBlocksModule.class",
    "org/violetmoon/quark/content/tweaks/recipe/SlabToBlockRecipe.class",
    "org/violetmoon/quark/integration/jei/SlabToBlockExtension.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW3QuarkSlabJei {
    static final String MARKER = "oalgo$W3SlabJei";

    static final String MOD_CLS = "org/violetmoon/quark/content/tweaks/module/SlabsToBlocksModule";
    static final String REC_CLS = "org/violetmoon/quark/content/tweaks/recipe/SlabToBlockRecipe";
    static final String EXT_CLS = "org/violetmoon/quark/integration/jei/SlabToBlockExtension";

    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_STACK_DESC = "L" + ITEM_STACK + ";";
    static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String ITEM_DESC = "Lnet/minecraft/world/item/Item;";
    static final String CRAFTING_INPUT = "net/minecraft/world/item/crafting/CraftingInput";
    static final String SLOT_BUILDER = "mezz/jei/api/gui/builder/IRecipeSlotBuilder";
    static final String GRID_HELPER = "mezz/jei/api/gui/ingredient/ICraftingGridHelper";
    static final String LAYOUT_BUILDER = "mezz/jei/api/gui/builder/IRecipeLayoutBuilder";
    static final String INGREDIENT_ACCEPTOR = "mezz/jei/api/gui/builder/IIngredientAcceptor";

    static final String[] TARGETS = {
        MOD_CLS + ".class",
        REC_CLS + ".class",
        EXT_CLS + ".class"
    };

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(vn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    static byte[] patchClass(String rel, byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        switch (rel) {
            case MOD_CLS + ".class" -> patchModule(cn);
            case REC_CLS + ".class" -> patchRecipe(cn);
            case EXT_CLS + ".class" -> patchExtension(cn);
            default -> throw new IllegalStateException("Unhandled class: " + rel);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, rel);
        return out;
    }

    // 1. SlabsToBlocksModule: HashMap -> ConcurrentHashMap + safe put helper
    static void patchModule(ClassNode cn) {
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        AbstractInsnNode[] insns = clinit.instructions.toArray();
        int mapHits = 0;
        for (int i = 0; i < insns.length; i++) {
            if (insns[i] instanceof TypeInsnNode tn
                    && tn.getOpcode() == Opcodes.NEW
                    && "java/util/HashMap".equals(tn.desc)) {
                // Confirm this HashMap is assigned to SlabsToBlocksModule.recipes.
                boolean assignsRecipes = false;
                int initIdx = -1;
                for (int j = i + 1; j < Math.min(insns.length, i + 6); j++) {
                    if (insns[j] instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/util/HashMap".equals(mi.owner)
                            && "<init>".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        initIdx = j;
                    } else if (insns[j] instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.PUTSTATIC
                            && MOD_CLS.equals(fi.owner)
                            && "recipes".equals(fi.name)
                            && "Ljava/util/Map;".equals(fi.desc)) {
                        assignsRecipes = true;
                        break;
                    }
                }
                if (assignsRecipes && initIdx != -1) {
                    tn.desc = "java/util/concurrent/ConcurrentHashMap";
                    MethodInsnNode mi = (MethodInsnNode) insns[initIdx];
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                    mapHits++;
                }
            }
        }
        if (mapHits != 1) {
            throw new IllegalStateException("Expected 1 HashMap -> ConcurrentHashMap for recipes in SlabsToBlocksModule.<clinit>, got " + mapHits);
        }

        MethodNode visit = reqMethod(cn, "onVisitShaped", "(Lorg/violetmoon/zeta/event/play/ZRecipeCrawl$Visit$Shaped;)V");
        int putHits = 0;
        for (AbstractInsnNode n : visit.instructions.toArray()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Map".equals(m.owner)
                    && "put".equals(m.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(m.desc)) {
                visit.instructions.set(m, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, MOD_CLS, "oalgo$putRecipe",
                    "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                putHits++;
            }
        }
        if (putHits != 1) {
            throw new IllegalStateException("Expected 1 Map.put in SlabsToBlocksModule.onVisitShaped, got " + putHits);
        }

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$putRecipe",
            "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            null, null);
        InsnList il = helper.instructions;
        LabelNode lSkip = new LabelNode();
        LabelNode lPut = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", ITEM_DESC));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSkip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", ITEM_DESC));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSkip));
        il.add(lPut);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lSkip);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
    }

    // 2. SlabToBlockRecipe: null-safe containsKey + atomic single-get assemble
    static void patchRecipe(ClassNode cn) {
        MethodNode matches = reqMethod(cn, "matches",
            "(L" + CRAFTING_INPUT + ";Lnet/minecraft/world/level/Level;)Z");
        int ckHits = 0;
        for (AbstractInsnNode n : matches.instructions.toArray()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Map".equals(m.owner)
                    && "containsKey".equals(m.name)
                    && "(Ljava/lang/Object;)Z".equals(m.desc)) {
                matches.instructions.set(m, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, REC_CLS, "oalgo$containsKey",
                    "(Ljava/util/Map;Ljava/lang/Object;)Z", false));
                ckHits++;
            }
        }
        if (ckHits != 1) {
            throw new IllegalStateException("Expected 1 Map.containsKey in SlabToBlockRecipe.matches, got " + ckHits);
        }

        MethodNode ckHelper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$containsKey",
            "(Ljava/util/Map;Ljava/lang/Object;)Z",
            null, null);
        InsnList ckl = ckHelper.instructions;
        LabelNode lFalse = new LabelNode();
        ckl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ckl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        ckl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ckl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        ckl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ckl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ckl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey",
            "(Ljava/lang/Object;)Z", true));
        ckl.add(new InsnNode(Opcodes.IRETURN));
        ckl.add(lFalse);
        ckl.add(new FrameNode(Opcodes.F_NEW, 2,
            new Object[]{"java/util/Map", "java/lang/Object"}, 0, new Object[]{}));
        ckl.add(new InsnNode(Opcodes.ICONST_0));
        ckl.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(ckHelper);

        MethodNode assemble = reqMethod(cn, "assemble",
            "(L" + CRAFTING_INPUT + ";)" + ITEM_STACK_DESC);
        boolean refsRecipes = false;
        for (AbstractInsnNode n : assemble.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi
                    && MOD_CLS.equals(fi.owner)
                    && "recipes".equals(fi.name)) {
                refsRecipes = true;
                break;
            }
        }
        if (!refsRecipes) {
            throw new IllegalStateException("Expected SlabsToBlocksModule.recipes ref in SlabToBlockRecipe.assemble");
        }
        clearBody(assemble);
        InsnList al = assemble.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        // local 0=this, 1=input, 2=i, 3=stack, 4=item, 5=map, 6=out, 7=result
        al.add(new InsnNode(Opcodes.ICONST_0));
        al.add(new VarInsnNode(Opcodes.ISTORE, 2));
        al.add(lLoop);
        al.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{REC_CLS, CRAFTING_INPUT, Opcodes.INTEGER}, 0, new Object[]{}));
        al.add(new VarInsnNode(Opcodes.ILOAD, 2));
        al.add(new VarInsnNode(Opcodes.ALOAD, 1));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CRAFTING_INPUT, "size", "()I", false));
        al.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        al.add(new VarInsnNode(Opcodes.ALOAD, 1));
        al.add(new VarInsnNode(Opcodes.ILOAD, 2));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CRAFTING_INPUT, "getItem",
            "(I)" + ITEM_STACK_DESC, false));
        al.add(new VarInsnNode(Opcodes.ASTORE, 3));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        al.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()" + ITEM_DESC, false));
        al.add(new VarInsnNode(Opcodes.ASTORE, 4));
        al.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_CLS, "recipes", "Ljava/util/Map;"));
        al.add(new VarInsnNode(Opcodes.ASTORE, 5));
        al.add(new VarInsnNode(Opcodes.ALOAD, 5));
        al.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        al.add(new VarInsnNode(Opcodes.ALOAD, 4));
        al.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        al.add(new VarInsnNode(Opcodes.ALOAD, 5));
        al.add(new VarInsnNode(Opcodes.ALOAD, 4));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        al.add(new VarInsnNode(Opcodes.ASTORE, 6));
        al.add(new VarInsnNode(Opcodes.ALOAD, 6));
        al.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_LIKE));
        al.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        al.add(new VarInsnNode(Opcodes.ALOAD, 6));
        al.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", ITEM_DESC));
        al.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNext));
        al.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        al.add(new InsnNode(Opcodes.DUP));
        al.add(new VarInsnNode(Opcodes.ALOAD, 6));
        al.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
        al.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        al.add(new VarInsnNode(Opcodes.ASTORE, 7));
        al.add(new VarInsnNode(Opcodes.ALOAD, 7));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        al.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        al.add(new VarInsnNode(Opcodes.ALOAD, 7));
        al.add(new InsnNode(Opcodes.ARETURN));
        al.add(lNext);
        al.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{REC_CLS, CRAFTING_INPUT, Opcodes.INTEGER}, 0, new Object[]{}));
        al.add(new IincInsnNode(2, 1));
        al.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        al.add(lDone);
        al.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{REC_CLS, CRAFTING_INPUT, Opcodes.INTEGER}, 0, new Object[]{}));
        al.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", ITEM_STACK_DESC));
        al.add(new InsnNode(Opcodes.ARETURN));
    }

    // 3. SlabToBlockExtension: safe paired collection before createFocusLink
    static void patchExtension(ClassNode cn) {
        String setRecipeDesc =
            "(Lnet/minecraft/world/item/crafting/RecipeHolder;"
            + "L" + LAYOUT_BUILDER + ";"
            + "L" + GRID_HELPER + ";"
            + "Lmezz/jei/api/recipe/IFocusGroup;)V";
        MethodNode mn = reqMethod(cn, "setRecipe", setRecipeDesc);
        boolean refsRecipes = false;
        boolean refsFocusLink = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && MOD_CLS.equals(fi.owner) && "recipes".equals(fi.name)) {
                refsRecipes = true;
            }
            if (n instanceof MethodInsnNode mi && LAYOUT_BUILDER.equals(mi.owner) && "createFocusLink".equals(mi.name)) {
                refsFocusLink = true;
            }
        }
        if (!refsRecipes || !refsFocusLink) {
            throw new IllegalStateException("Unexpected SlabToBlockExtension.setRecipe layout (recipes="
                + refsRecipes + ", focusLink=" + refsFocusLink + ")");
        }

        MethodNode collect = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$collectSlabPairs",
            "(Ljava/util/List;Ljava/util/List;Ljava/util/List;)V",
            null, null);
        InsnList cl = collect.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        // locals: 0=in1, 1=in2, 2=out, 3=map, 4=it, 5=rawEntry, 6=entry, 7=rawKey, 8=rawVal, 9=inStack, 10=outStack
        cl.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_CLS, "recipes", "Ljava/util/Map;"));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        cl.add(lLoop);
        cl.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/util/Map", "java/util/Iterator"},
            0, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/Map$Entry"));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 6));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 7));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 8));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cl.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_LIKE));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cl.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_LIKE));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cl.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", ITEM_DESC));
        cl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cl.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", ITEM_DESC));
        cl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop));
        cl.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 9));
        cl.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 10));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        cl.add(new InsnNode(Opcodes.POP));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cl.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        cl.add(new InsnNode(Opcodes.POP));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        cl.add(new InsnNode(Opcodes.POP));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        cl.add(lDone);
        cl.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/util/Map"},
            0, new Object[]{}));
        cl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(collect);

        clearBody(mn);
        InsnList sl = mn.instructions;
        // locals: 0=this, 1=holder, 2=builder, 3=gridHelper, 4=focuses, 5=in1, 6=in2, 7=out, 8=inputs, 9=outputSlot
        sl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        sl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 6));
        sl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 7));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EXT_CLS, "oalgo$collectSlabPairs",
            "(Ljava/util/List;Ljava/util/List;Ljava/util/List;)V", false));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new InsnNode(Opcodes.ICONST_2));
        sl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/util/List"));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "asList",
            "([Ljava/lang/Object;)Ljava/util/List;", false));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GRID_HELPER, "createAndSetInputs",
            "(L" + LAYOUT_BUILDER + ";Ljava/util/List;II)Ljava/util/List;", true));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 8));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GRID_HELPER, "createAndSetOutputs",
            "(L" + LAYOUT_BUILDER + ";Ljava/util/List;)L" + SLOT_BUILDER + ";", true));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 9));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new InsnNode(Opcodes.ICONST_3));
        sl.add(new TypeInsnNode(Opcodes.ANEWARRAY, SLOT_BUILDER));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get",
            "(I)Ljava/lang/Object;", true));
        sl.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_BUILDER));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sl.add(new InsnNode(Opcodes.ICONST_1));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get",
            "(I)Ljava/lang/Object;", true));
        sl.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_BUILDER));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LAYOUT_BUILDER, "createFocusLink",
            "([L" + INGREDIENT_ACCEPTOR + ";)V", true));
        sl.add(new InsnNode(Opcodes.RETURN));
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        if ("check".equals(mode)) {
            int patched = 0;
            for (String rel : TARGETS) {
                Path p = inDir.resolve(rel);
                if (!Files.exists(p)) {
                    throw new IllegalStateException("Missing class entry: " + rel);
                }
                ClassNode cn = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
                if (hasMarker(cn)) patched++;
            }
            if (patched == TARGETS.length) {
                System.out.println("CHECK_OK " + patched + "/" + TARGETS.length);
            } else {
                System.out.println("CHECK_PENDING " + patched + "/" + TARGETS.length);
                System.exit(1);
            }
            return;
        }
        int modified = 0;
        for (String rel : TARGETS) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing class entry: " + rel);
            }
            byte[] out = patchClass(rel, Files.readAllBytes(p));
            if (out != null) {
                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, out);
                modified++;
            }
        }
        System.out.println("PATCHED=" + modified);
    }
}
"""


def _run_java_helper(mode: str, in_dir: Path, out_dir: Path, wd: Path) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = wd / "PatchW3QuarkSlabJei.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchW3QuarkSlabJei", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class in {jar_path.name}: {rel}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def check_jar(jar_path: Path) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="w3_quark_slab_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode == 0 and "CHECK_OK" in msg:
            return True, msg
        if res.returncode == 1 and "CHECK_PENDING" in msg:
            return False, msg
        raise RuntimeError(f"Check failed (rc={res.returncode}): {msg}")


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nio = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nio.compress_type = (
                    zipfile.ZIP_STORED if zi.filename.endswith(".jar") else zi.compress_type
                )
                nio.external_attr = zi.external_attr
                zout.writestr(nio, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def apply_jar(jar_path: Path) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="w3_quark_slab_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        if not replacements:
            return "ALREADY_PATCHED", msg
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"classes={len(replacements)} {msg}"


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w3_quark_slab_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
