#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AE2-Suite-26.4.jar
MEGA Cells CompressionService.loadRecipes O(N) performance optimization.

Root cause:
  gripe._90.megacells.misc.CompressionService.loadRecipes filters
  `compressionRecipes` (~5k) and `decompressionRecipes` (~6k) via:
    compressionRecipes.removeIf(r -> isIrreversible(r, decompressionRecipes, ...));
    decompressionRecipes.removeIf(r -> isIrreversible(r, compressionRecipes, ...));
  `isIrreversible` scans all `others` for every recipe (~30M iterations) and
  recomputes Stream-backed `ingredients(other)`, `stacks(...)`, and `result(other)`
  inside the inner loop, stalling singleplayer world load by ~9.0s and dedicated
  server startup/reload by ~5.4s.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
  1. Adds `private static void oalgo$filterIrreversible(ArrayList, List, List,
     RegistryAccess)` to `CompressionService`, indexing `others` once in O(M)
     into `HashMap<Item, HashMap<Long, HashSet<Item>>>` keyed by
     `(otherResultItem, (otherResultCount << 32) | otherIngCount)` and filtering
     `list` in place in O(N) via `kept` + `clear()`/`addAll(kept)`, preserving
     100% identical `overrideRecipe`, `isBlacklisted`, count-matching, and
     ordering semantics.
  2. Replaces the two O(N^2) `removeIf(lambda$loadRecipes$0/$1)` call sites in
     `loadRecipes` with `oalgo$filterIrreversible`.

Strict bytecode precondition guards return exit code 2 on mismatch.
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

TARGET_CLASS = "gripe/_90/megacells/misc/CompressionService.class"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21MegaCellsCompressionPerfPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CS_OWNER = "gripe/_90/megacells/misc/CompressionService";
    static final String LOAD_NAME = "loadRecipes";
    static final String LOAD_DESC =
        "(Lnet/minecraft/world/item/crafting/RecipeManager;Lnet/minecraft/core/RegistryAccess;)V";
    static final String FILTER_NAME = "oalgo$filterIrreversible";
    static final String FILTER_DESC =
        "(Ljava/util/ArrayList;Ljava/util/List;Ljava/util/List;Lnet/minecraft/core/RegistryAccess;)V";

    static final String RECIPE_OWNER = "net/minecraft/world/item/crafting/CraftingRecipe";
    static final String ING_OWNER = "net/minecraft/world/item/crafting/Ingredient";
    static final String STACK_OWNER = "net/minecraft/world/item/ItemStack";
    static final String ITEM_OWNER = "net/minecraft/world/item/Item";
    static final String REG_OWNER = "net/minecraft/core/RegistryAccess";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean isTargetIndy(AbstractInsnNode insn, String expectedLambda) {
        if (!(insn instanceof InvokeDynamicInsnNode indy)) {
            return false;
        }
        if (!"test".equals(indy.name)) {
            return false;
        }
        if (!"(Ljava/util/ArrayList;Ljava/util/ArrayList;Lnet/minecraft/core/RegistryAccess;)Ljava/util/function/Predicate;"
                .equals(indy.desc)) {
            return false;
        }
        if (indy.bsmArgs != null) {
            for (Object arg : indy.bsmArgs) {
                if (arg instanceof Handle h
                        && CS_OWNER.equals(h.getOwner())
                        && expectedLambda.equals(h.getName())) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean isRemoveIfPop(AbstractInsnNode indy) {
        AbstractInsnNode n1 = indy.getNext();
        if (!(n1 instanceof MethodInsnNode m1)
                || m1.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !"java/util/ArrayList".equals(m1.owner)
                || !"removeIf".equals(m1.name)
                || !"(Ljava/util/function/Predicate;)Z".equals(m1.desc)) {
            return false;
        }
        AbstractInsnNode n2 = n1.getNext();
        return n2 != null && n2.getOpcode() == Opcodes.POP;
    }

    static boolean verifyRequiredHelpers(ClassNode cn) {
        return findMethod(cn, "ingredients", "(L" + RECIPE_OWNER + ";)Ljava/util/List;") != null
            && findMethod(cn, "result", "(L" + RECIPE_OWNER + ";)L" + STACK_OWNER + ";") != null
            && findMethod(cn, "stacks", "(L" + ING_OWNER + ";)Ljava/util/List;") != null
            && findMethod(cn, "isBlacklisted", "(L" + STACK_OWNER + ";)Z") != null
            && findMethod(cn, "overrideRecipe",
                "(L" + RECIPE_OWNER + ";Ljava/util/List;L" + REG_OWNER + ";)Z") != null;
    }

    static int countFilterCalls(MethodNode loadRecipes) {
        int c = 0;
        for (AbstractInsnNode insn : loadRecipes.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && CS_OWNER.equals(mi.owner)
                    && FILTER_NAME.equals(mi.name)
                    && FILTER_DESC.equals(mi.desc)) {
                c++;
            }
        }
        return c;
    }

    static MethodNode buildFilterIrreversibleMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            FILTER_NAME,
            FILTER_DESC,
            null,
            null
        );
        InsnList il = mn.instructions;

        // Params:
        // 0: ArrayList list
        // 1: List others
        // 2: List overrides
        // 3: RegistryAccess registries
        //
        // Phase 1 locals:
        // 4: HashMap index
        // 5: Iterator oIt
        // 6: CraftingRecipe other
        // 7: List oIngs
        // 8: ItemStack oRes
        // 9: Item oResItem
        // 10: Long key
        // 11: HashMap inner
        // 12: HashSet set
        // 13: Iterator sIt
        // 14: ItemStack st

        LabelNode lOLoop = new LabelNode();
        LabelNode lSLoop = new LabelNode();
        LabelNode lInnerReady = new LabelNode();
        LabelNode lSetReady = new LabelNode();
        LabelNode lODone = new LabelNode();

        LabelNode lRLoop = new LabelNode();
        LabelNode lNotOverride = new LabelNode();
        LabelNode lRSLoop = new LabelNode();
        LabelNode lRDone = new LabelNode();

        // HashMap index = new HashMap();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Iterator oIt = others.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // while (oIt.hasNext())
        il.add(lOLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/Iterator"
        }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lODone));

        // CraftingRecipe other = (CraftingRecipe) oIt.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // List oIngs = ingredients(other); if (oIngs.isEmpty()) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "ingredients",
            "(L" + RECIPE_OWNER + ";)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOLoop));

        // ItemStack oRes = result(other); Item oResItem = oRes.getItem();
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "result",
            "(L" + RECIPE_OWNER + ";)L" + STACK_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK_OWNER, "getItem",
            "()L" + ITEM_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // Long key = Long.valueOf((((long) oRes.getCount()) << 32) | (((long) oIngs.size()) & 0xffffffffL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK_OWNER, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new InsnNode(Opcodes.LSHL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new LdcInsnNode(Long.valueOf(0xffffffffL)));
        il.add(new InsnNode(Opcodes.LAND));
        il.add(new InsnNode(Opcodes.LOR));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // HashMap inner = (HashMap) index.get(oResItem); HashSet set = null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // Iterator sIt = stacks((Ingredient) oIngs.getFirst()).iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst",
            "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "stacks",
            "(L" + ING_OWNER + ";)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator",
            "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // while (sIt.hasNext())
        il.add(lSLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 14, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/Iterator", RECIPE_OWNER, "java/util/List",
            STACK_OWNER, ITEM_OWNER, "java/lang/Long", "java/util/HashMap",
            "java/util/HashSet", "java/util/Iterator"
        }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOLoop));

        // ItemStack st = (ItemStack) sIt.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STACK_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));

        // if (isBlacklisted(st)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "isBlacklisted",
            "(L" + STACK_OWNER + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSLoop));

        // if (inner == null) { inner = new HashMap(); index.put(oResItem, inner); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInnerReady));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lInnerReady);
        il.add(new FrameNode(Opcodes.F_FULL, 15, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/Iterator", RECIPE_OWNER, "java/util/List",
            STACK_OWNER, ITEM_OWNER, "java/lang/Long", "java/util/HashMap",
            "java/util/HashSet", "java/util/Iterator", STACK_OWNER
        }, 0, new Object[] {}));

        // if (set == null) { set = (HashSet) inner.get(key); if (set == null) { set = new HashSet(); inner.put(key, set); } }
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSetReady));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashSet"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSetReady));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lSetReady);
        il.add(new FrameNode(Opcodes.F_FULL, 15, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/Iterator", RECIPE_OWNER, "java/util/List",
            STACK_OWNER, ITEM_OWNER, "java/lang/Long", "java/util/HashMap",
            "java/util/HashSet", "java/util/Iterator", STACK_OWNER
        }, 0, new Object[] {}));

        // set.add(st.getItem());
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK_OWNER, "getItem",
            "()L" + ITEM_OWNER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add",
            "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSLoop));

        // Phase 2: Filter `list` in O(N) into `kept`, then list.clear(); list.addAll(kept);
        // 5: ArrayList kept
        // 6: Iterator rIt
        // 7: CraftingRecipe r
        // 8: List rIngs
        // 9: ItemStack rRes
        // 10: Item rResItem
        // 11: Long needKey
        // 12: Iterator rsIt
        // 13: ItemStack st
        // 14: HashMap inner
        // 15: HashSet set
        il.add(lODone);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap"
        }, 0, new Object[] {}));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator",
            "()Ljava/util/Iterator;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // while (rIt.hasNext())
        il.add(lRLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRDone));

        // CraftingRecipe r = (CraftingRecipe) rIt.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (overrideRecipe(r, overrides, registries)) { kept.add(r); continue; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "overrideRecipe",
            "(L" + RECIPE_OWNER + ";Ljava/util/List;L" + REG_OWNER + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotOverride));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add",
            "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRLoop));

        il.add(lNotOverride);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/ArrayList", "java/util/Iterator", RECIPE_OWNER
        }, 0, new Object[] {}));

        // List rIngs = ingredients(r); if (rIngs.isEmpty()) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "ingredients",
            "(L" + RECIPE_OWNER + ";)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRLoop));

        // ItemStack rRes = result(r); Item rResItem = rRes.getItem();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "result",
            "(L" + RECIPE_OWNER + ";)L" + STACK_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK_OWNER, "getItem",
            "()L" + ITEM_OWNER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // Long needKey = Long.valueOf((((long) rIngs.size()) << 32) | (((long) rRes.getCount()) & 0xffffffffL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new InsnNode(Opcodes.LSHL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK_OWNER, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new LdcInsnNode(Long.valueOf(0xffffffffL)));
        il.add(new InsnNode(Opcodes.LAND));
        il.add(new InsnNode(Opcodes.LOR));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // Iterator rsIt = stacks((Ingredient) rIngs.getFirst()).iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst",
            "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "stacks",
            "(L" + ING_OWNER + ";)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator",
            "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // while (rsIt.hasNext())
        il.add(lRSLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/ArrayList", "java/util/Iterator", RECIPE_OWNER,
            "java/util/List", STACK_OWNER, ITEM_OWNER, "java/lang/Long", "java/util/Iterator"
        }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRLoop));

        // ItemStack st = (ItemStack) rsIt.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STACK_OWNER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // if (isBlacklisted(st)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, "isBlacklisted",
            "(L" + STACK_OWNER + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRSLoop));

        // HashMap inner = (HashMap) index.get(st.getItem()); if (inner == null) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK_OWNER, "getItem",
            "()L" + ITEM_OWNER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRSLoop));

        // HashSet set = (HashSet) inner.get(needKey); if (set == null) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashSet"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRSLoop));

        // if (!set.contains(rResItem)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "contains",
            "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRSLoop));

        // Reversible! kept.add(r); goto lRLoop;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add",
            "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRLoop));

        // list.clear(); list.addAll(kept); return;
        il.add(lRDone);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[] {
            "java/util/ArrayList", "java/util/List", "java/util/List", REG_OWNER,
            "java/util/HashMap", "java/util/ArrayList"
        }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll",
            "(Ljava/util/Collection;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        return mn;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "--check".equals(args[0]);
        Path clsPath = Path.of(args[1]);
        if (!Files.exists(clsPath)) {
            System.err.println("PRECOND_FAIL: missing " + clsPath);
            System.exit(RC_PRECOND_FAIL);
        }

        byte[] origBytes = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!CS_OWNER.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode loadRecipes = findMethod(cn, LOAD_NAME, LOAD_DESC);
        if (loadRecipes == null || !verifyRequiredHelpers(cn)) {
            System.err.println("PRECOND_FAIL: CompressionService missing expected methods");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, FILTER_NAME, FILTER_DESC) != null;
        int filterCalls = countFilterCalls(loadRecipes);

        AbstractInsnNode site0 = null;
        AbstractInsnNode site1 = null;
        int extraIndys = 0;
        for (AbstractInsnNode insn : loadRecipes.instructions) {
            if (isTargetIndy(insn, "lambda$loadRecipes$0")) {
                if (site0 == null && isRemoveIfPop(insn)) {
                    site0 = insn;
                } else {
                    extraIndys++;
                }
            } else if (isTargetIndy(insn, "lambda$loadRecipes$1")) {
                if (site1 == null && isRemoveIfPop(insn)) {
                    site1 = insn;
                } else {
                    extraIndys++;
                }
            }
        }

        if (hasHelper && filterCalls == 2 && site0 == null && site1 == null && extraIndys == 0) {
            System.out.println("ALREADY_PATCHED: CompressionService O(N) filterIrreversible present");
            System.exit(RC_OK);
        }

        if (hasHelper || filterCalls != 0 || site0 == null || site1 == null || extraIndys != 0) {
            System.err.println("PRECOND_FAIL: unexpected CompressionService state (hasHelper="
                + hasHelper + ", filterCalls=" + filterCalls + ", site0=" + (site0 != null)
                + ", site1=" + (site1 != null) + ", extra=" + extraIndys + ")");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            System.out.println("NEEDS_PATCH: CompressionService has 2 O(N^2) removeIf(isIrreversible) sites");
            System.exit(RC_NEEDS_PATCH);
        }

        // Replace both (invokedynamic + removeIf + pop) triplets with single invokestatic
        for (AbstractInsnNode site : new AbstractInsnNode[] { site0, site1 }) {
            AbstractInsnNode mRemoveIf = site.getNext();
            AbstractInsnNode popInsn = mRemoveIf.getNext();
            loadRecipes.instructions.insertBefore(
                site,
                new MethodInsnNode(Opcodes.INVOKESTATIC, CS_OWNER, FILTER_NAME, FILTER_DESC, false)
            );
            loadRecipes.instructions.remove(site);
            loadRecipes.instructions.remove(mRemoveIf);
            loadRecipes.instructions.remove(popInsn);
        }

        cn.methods.add(buildFilterIrreversibleMethod());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(clsPath, cw.toByteArray());
        System.out.println("PATCHED: CompressionService.loadRecipes (2 O(N^2) sites -> O(N) oalgo$filterIrreversible)");
        System.exit(RC_OK);
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        jars = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p]
        if jars and all(p.exists() for p in jars):
            return jars
    search_roots = [
        pathlib.Path(r"C:\oalgocraft\tools\asm"),
        pathlib.Path(r"C:\oalgocraft\_tools\asm"),
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path(r"C:\oalgocraft\servers\oalgocraft-26.4\libraries\org\ow2\asm"),
        pathlib.Path(r"C:\oalgocraft\prism\libraries\org\ow2\asm"),
    ]
    needed = ("asm-9.", "asm-tree-9.")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = p
        if len(found) == len(needed):
            break
    if len(found) != len(needed):
        raise RuntimeError(
            "OW2 ASM 9.x jars (asm, asm-tree) not found. Set OALGO_ASM_CP."
        )
    return [found[k] for k in needed]


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes]
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for zi in entries:
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if zi.filename.endswith(".jar") or zi.is_dir()
                    else zipfile.ZIP_DEFLATED
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
    os.replace(tmp_jar, jar_path)


def run_patcher(jar_path: pathlib.Path, check_only: bool) -> int:
    if not jar_path.exists():
        print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"PRECOND_FAIL: {TARGET_CLASS} missing in {jar_path}", file=sys.stderr)
            return 2
        orig_bytes = zf.read(TARGET_CLASS)

    asm_jars = find_asm_jars()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_megacells_perf_") as td:
        tdir = pathlib.Path(td)
        java_src = tdir / "V21MegaCellsCompressionPerfPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")

        cls_file = tdir / "CompressionService.class"
        cls_file.write_bytes(orig_bytes)

        c_res = subprocess.run(
            ["javac", "-cp", cp, "-d", str(tdir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print("javac failed:\n" + c_res.stderr, file=sys.stderr)
            return 2

        run_cp = f"{tdir}{os.pathsep}{cp}"
        mode_flag = "--check" if check_only else "--apply"
        r_res = subprocess.run(
            ["java", "-cp", run_cp, "V21MegaCellsCompressionPerfPatcher", mode_flag, str(cls_file)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout.strip())
        if r_res.stderr:
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if not check_only:
            new_bytes = cls_file.read_bytes()
            if new_bytes != orig_bytes:
                rewrite_jar_deterministic(jar_path, {TARGET_CLASS: new_bytes})
                print(f"SHA256: {sha256_file(jar_path)}  ({jar_path.stat().st_size} bytes)")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Path to AE2-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check status without modifying JAR")
    args = ap.parse_args()
    return run_patcher(args.jar, args.check)


if __name__ == "__main__":
    sys.exit(main())
