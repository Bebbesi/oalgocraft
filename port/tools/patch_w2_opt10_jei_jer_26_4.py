#!/usr/bin/env python3
"""Wave-2 OPT-10 deterministic, idempotent OW2 ASM 9.x startup-performance
optimizer for JEI-Suite-26.4.jar (MC 26.4 / Java 25).

Targets remaining hot allocation & CPU bottlenecks in JEI recipe indexing and
JER villager trade discovery (disjoint from all Wave-1 / Wave-6 / opt-3 classes):

1. RecipeIngredientRoleMap.addRecipe (size >= 2 same-type fast path):
   - Prior patch_swarm_v21 added oalgo$addSingle for size == 1 (preserved intact),
     but every multi-ingredient recipe (60K-120K+ recipes on JEI-AsyncStart) still
     allocated new IngredientUidIndex() + HashMap + Object2ObjectOpenHashMap +
     MatchBuckets + 3 capturing lambdas and resolved getIngredientHelper(type) N times.
   - Adds reusable transient ObjectOpenHashSet scratch fields (oalgo$opt10SeenExact,
     oalgo$opt10SeenGrouping) cleared in try/finally per call and nulled in compact()
     for zero retained heap after JEI boot.
   - When all SlotIngredients in a recipe share one IIngredientType (99%+ of recipes),
     resolves IIngredientHelper once and deduplicates exact/grouping UIDs in-place with
     zero per-recipe map/index/lambda allocations. Mixed-type recipes fall back cleanly
     to the existing IngredientUidIndex path.

2. IngredientSupplierBuilder.buildIngredientSupplier (zero-stream rewrite):
   - Replaces per-role List.stream().flatMap(...).filter(Objects::nonNull).toList()
     pipelines (200K+ pipelines) and focusLinkedSlots.stream() (even when empty on
     99% of recipes) with indexed loops, singleton List.of(x) / List.copyOf fast paths,
     and List.of() short-circuit when focusLinkedSlots is empty.

3. RecipeIngredientSupplier.<init>(Map, List) & getIngredients (zero-lambda/stream):
   - Replaces ingredientsByRole.forEach(capturing BiConsumer) with an explicit
     entrySet() loop (where List.copyOf is an O(1) no-op on already-immutable lists
     from IngredientSupplierBuilder) and empty focusLinks fast path.
   - Replaces getIngredients(role) stream pipeline with an indexed loop returning
     List.of() / List.of(single) / Collections.unmodifiableList(out).

4. jeresources.collection.TradeList.addTrades (streaming min/max + early exit):
   - Previously invoked villagerTrade.getOffer(ctx) 100 times per trade, storing all
     100 MerchantOffers (~300 ItemStacks) into new MerchantOffers() before scanning
     them just to compute scalar min/max stack counts (plus had an upstream typo
     copying costA count into maxCostB).
   - Streams min/max counts in scalar int locals (zero MerchantOffers list allocation),
     exits early after 12 consecutive non-null offers when counts are constant (cuts
     deterministic trades from 100 -> 12 calls, ~88% fewer offers), caps variable-count
     trades at 40 samples, exits early after 16 consecutive nulls on empty trades, and
     fixes maxCostB to read getCostB().getCount().

All bytecode edits use OW2 ASM 9.x with ClassReader(..., 0) (NEVER EXPAND_FRAMES),
ClassWriter.COMPUTE_MAXS ONLY (NEVER COMPUTE_FRAMES), explicit F_FULL FrameNodes,
CheckClassAdapter, BasicVerifier, and duplicate member checks. Reuses
jar_tools.rewrite_jar_atomic (preserving entry order, dates, attributes, and
ZIP_STORED nested Jar-in-Jar entries).

Usage:
  python -B port/tools/patch_w2_opt10_jei_jer_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_w2_opt10_jei_jer_26_4.py --apply <jar_or_dir>
Exit codes:
  0: already up to date (--check) or applied cleanly (--apply)
  1: pending changes (--check)
  2: error / precondition failure / missing target
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "JEI-Suite-26.4.jar"

TARGET_CLASSES = [
    "mezz/jei/library/recipes/collect/RecipeIngredientRoleMap.class",
    "mezz/jei/library/gui/recipes/supplier/builder/IngredientSupplierBuilder.class",
    "mezz/jei/library/ingredients/RecipeIngredientSupplier.class",
    "jeresources/collection/TradeList.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class W2Opt10JeiJerPatcher {
    static final String OBJ = "java/lang/Object";
    static final String ENUM = "java/lang/Enum";
    static final String THROWABLE = "java/lang/Throwable";
    static final String LIST = "java/util/List";
    static final String ALIST = "java/util/ArrayList";
    static final String COLL = "java/util/Collection";
    static final String COLLS = "java/util/Collections";
    static final String SET = "java/util/Set";
    static final String MAP = "java/util/Map";
    static final String MAP_ENTRY = "java/util/Map$Entry";
    static final String EMAP = "java/util/EnumMap";
    static final String ITER = "java/util/Iterator";
    static final String SUPPLIER = "java/util/function/Supplier";
    static final String OOHS = "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet";

    static final String ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
    static final String REC_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    static final String ITYPED = "mezz/jei/api/ingredients/ITypedIngredient";
    static final String ITYPE = "mezz/jei/api/ingredients/IIngredientType";
    static final String IHELPER = "mezz/jei/api/ingredients/IIngredientHelper";
    static final String IMGR = "mezz/jei/api/runtime/IIngredientManager";
    static final String UID_CTX = "mezz/jei/api/ingredients/subtypes/UidContext";
    static final String SLOT_ING = "mezz/jei/library/ingredients/SlotIngredient";
    static final String SLOT_DD = "mezz/jei/library/ingredients/SlotDisplayData";
    static final String SLOT_DI = "mezz/jei/library/ingredients/SlotDisplayInfo";
    static final String REC_SUP = "mezz/jei/library/ingredients/RecipeIngredientSupplier";
    static final String FOCUS_LINK = "mezz/jei/library/ingredients/RecipeIngredientSupplier$FocusLink";
    static final String FOCUS_SLOT = "mezz/jei/library/ingredients/RecipeIngredientSupplier$FocusLink$Slot";
    static final String UID_IDX = "mezz/jei/library/recipes/collect/IngredientUidIndex";
    static final String UID_IDX_EC = "mezz/jei/library/recipes/collect/IngredientUidIndex$EntryConsumer";
    static final String MATCH_BUCKETS = "mezz/jei/library/recipes/collect/MatchBuckets";
    static final String REC_TBL = "mezz/jei/library/recipes/collect/RecipeIngredientTable";
    static final String ROLE_MAP = "mezz/jei/library/recipes/collect/RecipeIngredientRoleMap";
    static final String ISB = "mezz/jei/library/gui/recipes/supplier/builder/IngredientSupplierBuilder";
    static final String SLOT_BUILDER = "mezz/jei/library/gui/recipes/supplier/builder/IngredientSlotBuilder";

    static final String TRADE_LIST = "jeresources/collection/TradeList";
    static final String TRADE_ITEM = "jeresources/collection/TradeList$Trade";
    static final String LOOT_PARAMS = "net/minecraft/world/level/storage/loot/LootParams";
    static final String LOOT_PARAMS_BUILDER = "net/minecraft/world/level/storage/loot/LootParams$Builder";
    static final String LOOT_PARAM_SETS = "net/minecraft/world/level/storage/loot/parameters/LootContextParamSets";
    static final String CTX_KEY_SET = "net/minecraft/util/context/ContextKeySet";
    static final String LOOT_CTX = "net/minecraft/world/level/storage/loot/LootContext";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String RANDOM_SOURCE = "net/minecraft/util/RandomSource";
    static final String HOLDER_PROVIDER = "net/minecraft/core/HolderGetter$Provider";
    static final String VILLAGER_TRADE = "net/minecraft/world/item/trading/VillagerTrade";
    static final String MERCHANT_OFFER = "net/minecraft/world/item/trading/MerchantOffer";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: W2Opt10JeiJerPatcher <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);

        String[] rels = new String[] {
            ROLE_MAP + ".class",
            ISB + ".class",
            REC_SUP + ".class",
            TRADE_LIST + ".class",
        };

        int pending = 0;
        for (String rel : rels) {
            Path src = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            // HARD INVARIANT: ClassReader(..., 0), never EXPAND_FRAMES!
            new ClassReader(raw).accept(cn, 0);

            boolean changed = dispatch(rel, cn);
            if (changed) {
                pending++;
                if (apply) {
                    assertNoDuplicateMembers(cn);
                    // HARD INVARIANT: COMPUTE_MAXS ONLY, never COMPUTE_FRAMES!
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(new CheckClassAdapter(cw, true));
                    byte[] out = cw.toByteArray();
                    verifyClassBytes(out);
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
            System.out.println((changed ? "CHANGE" : "OK") + ":" + rel);
        }
        System.out.println("MODE=" + mode + " PENDING=" + pending);
        if (!apply && pending > 0) {
            System.exit(1);
        }
    }

    static boolean dispatch(String rel, ClassNode cn) {
        if ((ROLE_MAP + ".class").equals(rel)) return patchRoleMap(cn);
        if ((ISB + ".class").equals(rel)) return patchIngredientSupplierBuilder(cn);
        if ((REC_SUP + ".class").equals(rel)) return patchRecipeIngredientSupplier(cn);
        if ((TRADE_LIST + ".class").equals(rel)) return patchTradeList(cn);
        throw new IllegalArgumentException("Unexpected class: " + rel);
    }

    static void assertNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + mn.name + mn.desc);
            }
        }
    }

    static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), 0);
        if ((check.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major version > 69 in " + check.name + ": " + (check.version & 0xFFFF));
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions.size() > 0) {
                analyzer.analyze(check.name, mn);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return fn;
        }
        return null;
    }

    static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
    }

    // =========================================================================
    // 1. RecipeIngredientRoleMap: zero-alloc multi-ingredient same-type fast path
    // =========================================================================
    static boolean patchRoleMap(ClassNode cn) {
        if (!ROLE_MAP.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        String addDesc = "(L" + REC_TYPE + ";L" + OBJ + ";L" + REC_SUP + ";)V";
        String singleDesc = "(L" + REC_TYPE + ";L" + OBJ + ";L" + SLOT_ING + ";)V";
        String multiDesc = "(L" + REC_TYPE + ";L" + OBJ + ";L" + LIST + ";IL" + ITYPE + ";)V";

        MethodNode addRecipe = requireMethod(cn, "addRecipe", addDesc);
        MethodNode compact = requireMethod(cn, "compact", "()V");
        // Precondition: v21 oalgo$addSingle must already exist (preserved intact!).
        requireMethod(cn, "oalgo$addSingle", singleDesc);
        requireMethod(cn, "addRecipeIngredient", "(L" + SLOT_ING + ";L" + UID_IDX + ";)V");

        boolean hasExact = findField(cn, "oalgo$opt10SeenExact") != null;
        boolean hasGroup = findField(cn, "oalgo$opt10SeenGrouping") != null;
        boolean hasMulti = findMethod(cn, "oalgo$opt10AddMultiSameType", multiDesc) != null;
        if (hasExact && hasGroup && hasMulti) {
            return false;
        }
        if (hasExact || hasGroup || hasMulti) {
            throw new IllegalStateException("RecipeIngredientRoleMap partially patched by opt10");
        }

        // Capture existing InvokeDynamic templates from addRecipe and lambda$addRecipe$0
        InvokeDynamicInsnNode forEachIndy = null;
        for (AbstractInsnNode n = addRecipe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "accept".equals(idy.name)) {
                forEachIndy = idy;
                break;
            }
        }
        MethodNode lam0 = requireMethod(
            cn, "lambda$addRecipe$0",
            "(L" + REC_TYPE + ";L" + OBJ + ";L" + ITYPE + ";L" + OBJ + ";L" + MATCH_BUCKETS + ";)V"
        );
        InvokeDynamicInsnNode setSupplierIndy = null;
        for (AbstractInsnNode n = lam0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "get".equals(idy.name)) {
                setSupplierIndy = idy;
                break;
            }
        }
        if (forEachIndy == null || setSupplierIndy == null) {
            throw new IllegalStateException("RecipeIngredientRoleMap: missing expected InvokeDynamic templates");
        }

        // Add lazy scratch fields (cleared after every call and nulled in compact())
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$opt10SeenExact", "L" + OOHS + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, "oalgo$opt10SeenGrouping", "L" + OOHS + ";", null, null));

        // Add private void oalgo$opt10AddMultiSameType(IRecipeType, Object, List, int, IIngredientType)
        // Locals:
        //   0=this, 1=recipeType, 2=recipe, 3=slots, 4=size, 5=firstType,
        //   6=helper, 7=seenExact, 8=seenGrouping, 9=usedExact, 10=usedGrouping,
        //   11=i, 12=si/ex, 13=dd, 14=ti, 15=uid
        MethodNode multi = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$opt10AddMultiSameType", multiDesc, null, null);
        InsnList mil = multi.instructions;
        LabelNode lHaveExact = new LabelNode();
        LabelNode lHaveGrouping = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lExact = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCleanGroup = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lCatch = new LabelNode();

        multi.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        // helper = this.ingredientManager.getIngredientHelper(firstType)
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "ingredientManager", "L" + IMGR + ";"));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMGR, "getIngredientHelper", "(L" + ITYPE + ";)L" + IHELPER + ";", true));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // seenExact = this.oalgo$opt10SeenExact; if (seenExact == null) ...
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "oalgo$opt10SeenExact", "L" + OOHS + ";"));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mil.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveExact));
        mil.add(new TypeInsnNode(Opcodes.NEW, OOHS));
        mil.add(new InsnNode(Opcodes.DUP));
        mil.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        mil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OOHS, "<init>", "(I)V", false));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mil.add(new FieldInsnNode(Opcodes.PUTFIELD, ROLE_MAP, "oalgo$opt10SeenExact", "L" + OOHS + ";"));

        mil.add(lHaveExact);
        mil.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, LIST, Opcodes.INTEGER, ITYPE, IHELPER, OOHS}, new Object[]{}));

        // seenGrouping = this.oalgo$opt10SeenGrouping; if (seenGrouping == null) ...
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "oalgo$opt10SeenGrouping", "L" + OOHS + ";"));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mil.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveGrouping));
        mil.add(new TypeInsnNode(Opcodes.NEW, OOHS));
        mil.add(new InsnNode(Opcodes.DUP));
        mil.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        mil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OOHS, "<init>", "(I)V", false));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mil.add(new FieldInsnNode(Opcodes.PUTFIELD, ROLE_MAP, "oalgo$opt10SeenGrouping", "L" + OOHS + ";"));

        mil.add(lHaveGrouping);
        mil.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, LIST, Opcodes.INTEGER, ITYPE, IHELPER, OOHS, OOHS}, new Object[]{}));

        mil.add(new InsnNode(Opcodes.ICONST_0));
        mil.add(new VarInsnNode(Opcodes.ISTORE, 9));  // usedExact = false
        mil.add(new InsnNode(Opcodes.ICONST_0));
        mil.add(new VarInsnNode(Opcodes.ISTORE, 10)); // usedGrouping = false
        mil.add(new InsnNode(Opcodes.ICONST_0));
        mil.add(new VarInsnNode(Opcodes.ISTORE, 11)); // i = 0

        Object[] loopLocals = new Object[]{
            ROLE_MAP, REC_TYPE, OBJ, LIST, Opcodes.INTEGER, ITYPE,
            IHELPER, OOHS, OOHS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        mil.add(lTryStart);
        mil.add(lLoop);
        mil.add(fullFrame(loopLocals, new Object[]{}));
        mil.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mil.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTryEnd));

        mil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mil.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        mil.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 12));

        mil.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "slotDisplayData", "()L" + SLOT_DD + ";", false));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 13));

        mil.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "typedIngredient", "()L" + ITYPED + ";", false));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 14));

        mil.add(new VarInsnNode(Opcodes.ALOAD, 13));
        mil.add(new JumpInsnNode(Opcodes.IFNULL, lExact));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 13));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DD, "info", "()L" + SLOT_DI + ";", false));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DI, "matchesAllSubtypes", "()Z", false));
        mil.add(new JumpInsnNode(Opcodes.IFEQ, lExact));

        // Grouping branch
        mil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "getGroupingUid", "(L" + ITYPED + ";)L" + OBJ + ";", true));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 15));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 15));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OOHS, "add", "(L" + OBJ + ";)Z", false));
        mil.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mil.add(new InsnNode(Opcodes.ICONST_1));
        mil.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "ingredientUidToCategoryMap", "L" + UID_IDX + ";"));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 15));
        mil.add(new InvokeDynamicInsnNode(setSupplierIndy.name, setSupplierIndy.desc, setSupplierIndy.bsm, setSupplierIndy.bsmArgs));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UID_IDX, "computeGroupingIfAbsent", "(L" + ITYPE + ";L" + OBJ + ";L" + SUPPLIER + ";)L" + OBJ + ";", false));
        mil.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        mil.add(new InsnNode(Opcodes.POP));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "recipeTable", "L" + REC_TBL + ";"));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 15));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_TBL, "addGrouping", "(L" + OBJ + ";L" + REC_TYPE + ";L" + ITYPE + ";L" + OBJ + ";)V", false));
        mil.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        // Exact branch
        mil.add(lExact);
        mil.add(fullFrame(new Object[]{
            ROLE_MAP, REC_TYPE, OBJ, LIST, Opcodes.INTEGER, ITYPE,
            IHELPER, OOHS, OOHS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            SLOT_ING, SLOT_DD, ITYPED
        }, new Object[]{}));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 14));
        mil.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
        mil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "getUid", "(L" + ITYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 15));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 15));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OOHS, "add", "(L" + OBJ + ";)Z", false));
        mil.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        mil.add(new InsnNode(Opcodes.ICONST_1));
        mil.add(new VarInsnNode(Opcodes.ISTORE, 9));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "ingredientUidToCategoryMap", "L" + UID_IDX + ";"));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 15));
        mil.add(new InvokeDynamicInsnNode(setSupplierIndy.name, setSupplierIndy.desc, setSupplierIndy.bsm, setSupplierIndy.bsmArgs));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UID_IDX, "computeExactIfAbsent", "(L" + ITYPE + ";L" + OBJ + ";L" + SUPPLIER + ";)L" + OBJ + ";", false));
        mil.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        mil.add(new InsnNode(Opcodes.POP));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "recipeTable", "L" + REC_TBL + ";"));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 15));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_TBL, "addExact", "(L" + OBJ + ";L" + REC_TYPE + ";L" + ITYPE + ";L" + OBJ + ";)V", false));

        mil.add(lNext);
        mil.add(fullFrame(loopLocals, new Object[]{}));
        mil.add(new IincInsnNode(11, 1));
        mil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // Normal finally cleanup
        mil.add(lTryEnd);
        mil.add(fullFrame(loopLocals, new Object[]{}));
        mil.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mil.add(new JumpInsnNode(Opcodes.IFEQ, lCleanGroup));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OOHS, "clear", "()V", false));
        mil.add(lCleanGroup);
        mil.add(fullFrame(loopLocals, new Object[]{}));
        mil.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mil.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OOHS, "clear", "()V", false));
        mil.add(lDone);
        mil.add(fullFrame(loopLocals, new Object[]{}));
        mil.add(new InsnNode(Opcodes.RETURN));

        // Exception finally cleanup
        mil.add(lCatch);
        mil.add(fullFrame(loopLocals, new Object[]{THROWABLE}));
        mil.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OOHS, "clear", "()V", false));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OOHS, "clear", "()V", false));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mil.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(multi);

        // Rewrite addRecipe(IRecipeType, Object, RecipeIngredientSupplier)
        // Locals: 0=this, 1=recipeType, 2=recipe, 3=supplier, 4=slots, 5=size, 6=firstType/idx, 7=i
        resetMethod(addRecipe);
        InsnList il = addRecipe.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lMulti = new LabelNode();
        LabelNode lCheckTypeLoop = new LabelNode();
        LabelNode lSameType = new LabelNode();
        LabelNode lFallbackMixed = new LabelNode();
        LabelNode lMixedLoop = new LabelNode();
        LabelNode lAfterMixed = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "role", "L" + ROLE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_SUP, "getSlotIngredients", "(L" + ROLE + ";)L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNotEmpty);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMulti));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROLE_MAP, "oalgo$addSingle", singleDesc, false));
        il.add(new InsnNode(Opcodes.RETURN));

        // size >= 2: verify whether all slots share one IIngredientType
        il.add(lMulti);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "typedIngredient", "()L" + ITYPED + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getType", "()L" + ITYPE + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(lCheckTypeLoop);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER, ITYPE, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSameType));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "typedIngredient", "()L" + ITYPED + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getType", "()L" + ITYPE + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallbackMixed));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheckTypeLoop));

        il.add(lSameType);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER, ITYPE, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROLE_MAP, "oalgo$opt10AddMultiSameType", multiDesc, false));
        il.add(new InsnNode(Opcodes.RETURN));

        // Rare mixed-type fallback: exact original IngredientUidIndex path
        il.add(lFallbackMixed);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, UID_IDX));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, UID_IDX, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(lMixedLoop);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER, UID_IDX, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterMixed));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROLE_MAP, "addRecipeIngredient", "(L" + SLOT_ING + ";L" + UID_IDX + ";)V", false));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lMixedLoop));

        il.add(lAfterMixed);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER, UID_IDX}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InvokeDynamicInsnNode(forEachIndy.name, forEachIndy.desc, forEachIndy.bsm, forEachIndy.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UID_IDX, "forEach", "(L" + UID_IDX_EC + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // Update compact() to release scratch sets for zero retained heap post-boot
        resetMethod(compact);
        InsnList cil = compact.instructions;
        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new InsnNode(Opcodes.ACONST_NULL));
        cil.add(new FieldInsnNode(Opcodes.PUTFIELD, ROLE_MAP, "oalgo$opt10SeenExact", "L" + OOHS + ";"));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new InsnNode(Opcodes.ACONST_NULL));
        cil.add(new FieldInsnNode(Opcodes.PUTFIELD, ROLE_MAP, "oalgo$opt10SeenGrouping", "L" + OOHS + ";"));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "recipeTable", "L" + REC_TBL + ";"));
        cil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_TBL, "compact", "()V", false));
        cil.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // =========================================================================
    // 2. IngredientSupplierBuilder: zero-stream buildIngredientSupplier()
    // =========================================================================
    static boolean patchIngredientSupplierBuilder(ClassNode cn) {
        if (!ISB.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode build = requireMethod(cn, "buildIngredientSupplier", "()L" + REC_SUP + ";");
        boolean hasCollect = findMethod(cn, "oalgo$opt10CollectRole", "(L" + LIST + ";)L" + LIST + ";") != null;
        boolean hasFocus = findMethod(cn, "oalgo$opt10BuildFocusLinks", "(L" + LIST + ";)L" + LIST + ";") != null;
        if (hasCollect && hasFocus) {
            return false;
        }
        if (hasCollect || hasFocus) {
            throw new IllegalStateException("IngredientSupplierBuilder partially patched by opt10");
        }

        // Helper 1: private static List oalgo$opt10CollectRole(List slotBuilders)
        // Locals: 0=slotBuilders, 1=n, 2=inner/out, 3=m/i, 4=item/inner, 5=j, 6=m2, 7=x
        MethodNode collect = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$opt10CollectRole", "(L" + LIST + ";)L" + LIST + ";", null, null
        );
        InsnList cl = collect.instructions;
        LabelNode lNotZero = new LabelNode();
        LabelNode lMultiBuilders = new LabelNode();
        LabelNode lSingleNotZero = new LabelNode();
        LabelNode lSingleMultiItems = new LabelNode();
        LabelNode lSingleItemNull = new LabelNode();
        LabelNode lSingleLoop = new LabelNode();
        LabelNode lSingleNext = new LabelNode();
        LabelNode lSingleDone = new LabelNode();
        LabelNode lSingleNonEmpty = new LabelNode();
        LabelNode lOuterLoop = new LabelNode();
        LabelNode lInnerLoop = new LabelNode();
        LabelNode lInnerNext = new LabelNode();
        LabelNode lOuterNext = new LabelNode();
        LabelNode lOuterDone = new LabelNode();
        LabelNode lOuterNonEmpty = new LabelNode();

        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 1));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new JumpInsnNode(Opcodes.IFNE, lNotZero));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));

        cl.add(lNotZero);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new InsnNode(Opcodes.ICONST_1));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMultiBuilders));

        // Single IngredientSlotBuilder fast path
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_BUILDER));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_BUILDER, "getAllSlotIngredients", "()L" + LIST + ";", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new JumpInsnNode(Opcodes.IFNE, lSingleNotZero));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));

        cl.add(lSingleNotZero);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new InsnNode(Opcodes.ICONST_1));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSingleMultiItems));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new JumpInsnNode(Opcodes.IFNULL, lSingleItemNull));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(L" + OBJ + ";)L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));
        cl.add(lSingleItemNull);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, OBJ}, new Object[]{}));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));

        // Single builder, m >= 2 items
        cl.add(lSingleMultiItems);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 5));

        cl.add(lSingleLoop);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSingleDone));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 6));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cl.add(new JumpInsnNode(Opcodes.IFNULL, lSingleNext));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        cl.add(new InsnNode(Opcodes.POP));
        cl.add(lSingleNext);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new IincInsnNode(5, 1));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lSingleLoop));

        cl.add(lSingleDone);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "isEmpty", "()Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lSingleNonEmpty));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));
        cl.add(lSingleNonEmpty);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));

        // Multiple IngredientSlotBuilders (n >= 2)
        cl.add(lMultiBuilders);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 2)); // out
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i = 0

        cl.add(lOuterLoop);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterDone));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_BUILDER));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_BUILDER, "getAllSlotIngredients", "()L" + LIST + ";", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 4)); // inner
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 5)); // m
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 6)); // j = 0

        cl.add(lInnerLoop);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterNext));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 7));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cl.add(new JumpInsnNode(Opcodes.IFNULL, lInnerNext));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        cl.add(new InsnNode(Opcodes.POP));

        cl.add(lInnerNext);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new IincInsnNode(6, 1));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lInnerLoop));

        cl.add(lOuterNext);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new IincInsnNode(3, 1));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lOuterLoop));

        cl.add(lOuterDone);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "isEmpty", "()Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lOuterNonEmpty));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));
        cl.add(lOuterNonEmpty);
        cl.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        cl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(collect);

        // Helper 2: private static List oalgo$opt10BuildFocusLinks(List linkedSlots)
        // Locals: 0=linkedSlots, 1=n, 2=links, 3=i, 4=group, 5=gSize, 6=slots, 7=j, 8=sb
        MethodNode fl = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$opt10BuildFocusLinks", "(L" + LIST + ";)L" + LIST + ";", null, null
        );
        InsnList fil = fl.instructions;
        LabelNode lFlOuter = new LabelNode();
        LabelNode lFlInner = new LabelNode();
        LabelNode lFlInnerDone = new LabelNode();
        LabelNode lFlDone = new LabelNode();

        fil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        fil.add(new VarInsnNode(Opcodes.ISTORE, 1));
        fil.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        fil.add(new InsnNode(Opcodes.DUP));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 1));
        fil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fil.add(new InsnNode(Opcodes.ICONST_0));
        fil.add(new VarInsnNode(Opcodes.ISTORE, 3));

        fil.add(lFlOuter);
        fil.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 1));
        fil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFlDone));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        fil.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        fil.add(new VarInsnNode(Opcodes.ISTORE, 5));
        fil.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        fil.add(new InsnNode(Opcodes.DUP));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 6));
        fil.add(new InsnNode(Opcodes.ICONST_0));
        fil.add(new VarInsnNode(Opcodes.ISTORE, 7));

        fil.add(lFlInner);
        fil.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 7));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFlInnerDone));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fil.add(new VarInsnNode(Opcodes.ILOAD, 7));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        fil.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_BUILDER));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 8));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fil.add(new TypeInsnNode(Opcodes.NEW, FOCUS_SLOT));
        fil.add(new InsnNode(Opcodes.DUP));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_BUILDER, "getRole", "()L" + ROLE + ";", false));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_BUILDER, "getAllSlotIngredients", "()L" + LIST + ";", false));
        fil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FOCUS_SLOT, "<init>", "(L" + ROLE + ";L" + LIST + ";)V", false));
        fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        fil.add(new InsnNode(Opcodes.POP));
        fil.add(new IincInsnNode(7, 1));
        fil.add(new JumpInsnNode(Opcodes.GOTO, lFlInner));

        fil.add(lFlInnerDone);
        fil.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fil.add(new TypeInsnNode(Opcodes.NEW, FOCUS_LINK));
        fil.add(new InsnNode(Opcodes.DUP));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        fil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FOCUS_LINK, "<init>", "(L" + LIST + ";)V", false));
        fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        fil.add(new InsnNode(Opcodes.POP));
        fil.add(new IincInsnNode(3, 1));
        fil.add(new JumpInsnNode(Opcodes.GOTO, lFlOuter));

        fil.add(lFlDone);
        fil.add(fullFrame(new Object[]{LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        fil.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fl);

        // Rewrite buildIngredientSupplier()
        // Locals: 0=this, 1=map(EnumMap), 2=it(Iterator), 3=entry/focusLinks
        resetMethod(build);
        InsnList bil = build.instructions;
        LabelNode lMapLoop = new LabelNode();
        LabelNode lMapDone = new LabelNode();
        LabelNode lHasFocus = new LabelNode();
        LabelNode lReturn = new LabelNode();

        bil.add(new TypeInsnNode(Opcodes.NEW, EMAP));
        bil.add(new InsnNode(Opcodes.DUP));
        bil.add(new LdcInsnNode(Type.getObjectType(ROLE)));
        bil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EMAP, "<init>", "(Ljava/lang/Class;)V", false));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 1));

        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, ISB, "ingredientSlotBuilders", "L" + MAP + ";"));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "entrySet", "()L" + SET + ";", true));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 2));

        bil.add(lMapLoop);
        bil.add(fullFrame(new Object[]{ISB, EMAP, ITER}, new Object[]{}));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        bil.add(new JumpInsnNode(Opcodes.IFEQ, lMapDone));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP_ENTRY));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getKey", "()L" + OBJ + ";", true));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, ROLE));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getValue", "()L" + OBJ + ";", true));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ISB, "oalgo$opt10CollectRole", "(L" + LIST + ";)L" + LIST + ";", false));
        bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EMAP, "put", "(L" + ENUM + ";L" + OBJ + ";)L" + OBJ + ";", false));
        bil.add(new InsnNode(Opcodes.POP));
        bil.add(new JumpInsnNode(Opcodes.GOTO, lMapLoop));

        bil.add(lMapDone);
        bil.add(fullFrame(new Object[]{ISB, EMAP, ITER}, new Object[]{}));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, ISB, "focusLinkedSlots", "L" + LIST + ";"));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        bil.add(new JumpInsnNode(Opcodes.IFEQ, lHasFocus));
        bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bil.add(new JumpInsnNode(Opcodes.GOTO, lReturn));

        bil.add(lHasFocus);
        bil.add(fullFrame(new Object[]{ISB, EMAP, ITER}, new Object[]{}));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, ISB, "focusLinkedSlots", "L" + LIST + ";"));
        bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ISB, "oalgo$opt10BuildFocusLinks", "(L" + LIST + ";)L" + LIST + ";", false));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 3));

        bil.add(lReturn);
        bil.add(fullFrame(new Object[]{ISB, EMAP, ITER, LIST}, new Object[]{}));
        bil.add(new TypeInsnNode(Opcodes.NEW, REC_SUP));
        bil.add(new InsnNode(Opcodes.DUP));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, REC_SUP, "<init>", "(L" + MAP + ";L" + LIST + ";)V", false));
        bil.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // =========================================================================
    // 3. RecipeIngredientSupplier: zero-lambda ctor + zero-stream getIngredients
    // =========================================================================
    static boolean patchRecipeIngredientSupplier(ClassNode cn) {
        if (!REC_SUP.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + MAP + ";L" + LIST + ";)V");
        MethodNode getIng = requireMethod(cn, "getIngredients", "(L" + ROLE + ";)L" + LIST + ";");
        if (findField(cn, "oalgo$opt10Patched") != null) {
            return false;
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt10Patched", "Z", null, Integer.valueOf(1)
        ));

        // Rewrite <init>(Map, List)
        // Locals: 0=this, 1=ingredientsByRole, 2=focusLinks, 3=map(EnumMap), 4=it(Iterator), 5=entry
        resetMethod(ctor);
        InsnList cil = ctor.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopDone = new LabelNode();
        LabelNode lCopyFocus = new LabelNode();
        LabelNode lSetFocus = new LabelNode();

        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
        cil.add(new TypeInsnNode(Opcodes.NEW, EMAP));
        cil.add(new InsnNode(Opcodes.DUP));
        cil.add(new LdcInsnNode(Type.getObjectType(ROLE)));
        cil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EMAP, "<init>", "(Ljava/lang/Class;)V", false));
        cil.add(new VarInsnNode(Opcodes.ASTORE, 3));

        cil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "entrySet", "()L" + SET + ";", true));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
        cil.add(new VarInsnNode(Opcodes.ASTORE, 4));

        cil.add(lLoop);
        cil.add(fullFrame(new Object[]{REC_SUP, MAP, LIST, EMAP, ITER}, new Object[]{}));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        cil.add(new JumpInsnNode(Opcodes.IFEQ, lLoopDone));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        cil.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP_ENTRY));
        cil.add(new VarInsnNode(Opcodes.ASTORE, 5));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getKey", "()L" + OBJ + ";", true));
        cil.add(new TypeInsnNode(Opcodes.CHECKCAST, ROLE));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getValue", "()L" + OBJ + ";", true));
        cil.add(new TypeInsnNode(Opcodes.CHECKCAST, COLL));
        cil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        cil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EMAP, "put", "(L" + ENUM + ";L" + OBJ + ";)L" + OBJ + ";", false));
        cil.add(new InsnNode(Opcodes.POP));
        cil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        cil.add(lLoopDone);
        cil.add(fullFrame(new Object[]{REC_SUP, MAP, LIST, EMAP, ITER}, new Object[]{}));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "unmodifiableMap", "(L" + MAP + ";)L" + MAP + ";", false));
        cil.add(new FieldInsnNode(Opcodes.PUTFIELD, REC_SUP, "ingredientsByRole", "L" + MAP + ";"));

        cil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        cil.add(new JumpInsnNode(Opcodes.IFEQ, lCopyFocus));
        cil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        cil.add(new JumpInsnNode(Opcodes.GOTO, lSetFocus));

        cil.add(lCopyFocus);
        cil.add(fullFrame(new Object[]{REC_SUP, MAP, LIST, EMAP, ITER}, new Object[]{REC_SUP}));
        cil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));

        cil.add(lSetFocus);
        cil.add(fullFrame(new Object[]{REC_SUP, MAP, LIST, EMAP, ITER}, new Object[]{REC_SUP, LIST}));
        cil.add(new FieldInsnNode(Opcodes.PUTFIELD, REC_SUP, "focusLinks", "L" + LIST + ";"));
        cil.add(new InsnNode(Opcodes.RETURN));

        // Rewrite getIngredients(RecipeIngredientRole) -> List<ITypedIngredient<?>>
        // Locals: 0=this, 1=role, 2=slotList, 3=n, 4=out/single, 5=i
        resetMethod(getIng);
        InsnList gil = getIng.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lMulti = new LabelNode();
        LabelNode lGetLoop = new LabelNode();
        LabelNode lGetDone = new LabelNode();

        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_SUP, "getSlotIngredients", "(L" + ROLE + ";)L" + LIST + ";", false));
        gil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        gil.add(new VarInsnNode(Opcodes.ISTORE, 3));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        gil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        gil.add(new InsnNode(Opcodes.ARETURN));

        gil.add(lNotEmpty);
        gil.add(fullFrame(new Object[]{REC_SUP, ROLE, LIST, Opcodes.INTEGER}, new Object[]{}));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new InsnNode(Opcodes.ICONST_1));
        gil.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMulti));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new InsnNode(Opcodes.ICONST_0));
        gil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        gil.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "typedIngredient", "()L" + ITYPED + ";", false));
        gil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gil.add(new JumpInsnNode(Opcodes.IFNULL, lMulti));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(L" + OBJ + ";)L" + LIST + ";", true));
        gil.add(new InsnNode(Opcodes.ARETURN));

        gil.add(lMulti);
        gil.add(fullFrame(new Object[]{REC_SUP, ROLE, LIST, Opcodes.INTEGER}, new Object[]{}));
        gil.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        gil.add(new InsnNode(Opcodes.DUP));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        gil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        gil.add(new InsnNode(Opcodes.ICONST_0));
        gil.add(new VarInsnNode(Opcodes.ISTORE, 5));

        gil.add(lGetLoop);
        gil.add(fullFrame(new Object[]{REC_SUP, ROLE, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lGetDone));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        gil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        gil.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "typedIngredient", "()L" + ITYPED + ";", false));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        gil.add(new InsnNode(Opcodes.POP));
        gil.add(new IincInsnNode(5, 1));
        gil.add(new JumpInsnNode(Opcodes.GOTO, lGetLoop));

        gil.add(lGetDone);
        gil.add(fullFrame(new Object[]{REC_SUP, ROLE, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "unmodifiableList", "(L" + LIST + ";)L" + LIST + ";", false));
        gil.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // =========================================================================
    // 4. jeresources.collection.TradeList: streaming min/max + early exit
    // =========================================================================
    static boolean patchTradeList(ClassNode cn) {
        if (!TRADE_LIST.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode addTrades = requireMethod(cn, "addTrades", "(L" + LIST + ";)V");
        if (findField(cn, "oalgo$opt10Patched") != null) {
            return false;
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$opt10Patched", "Z", null, Integer.valueOf(1)
        ));

        // Rewrite addTrades(List<VillagerTrade>)
        // Locals:
        //   0=this, 1=villagerTrades, 2=params, 3=ctx, 4=it, 5=trade,
        //   6=costA, 7=costB, 8=result, 9=hasCostB,
        //   10=minA, 11=maxA, 12=minB, 13=maxB, 14=minR, 15=maxR,
        //   16=nonNullCount, 17=itr, 18=offer, 19=tmpCount
        resetMethod(addTrades);
        InsnList il = addTrades.instructions;
        LabelNode lTradeLoop = new LabelNode();
        LabelNode lTradeDone = new LabelNode();
        LabelNode lSampleLoop = new LabelNode();
        LabelNode lOfferNonNull = new LabelNode();
        LabelNode lFirstEmptyB = new LabelNode();
        LabelNode lFirstDoneB = new LabelNode();
        LabelNode lSubseqOffer = new LabelNode();
        LabelNode lSkipMinA = new LabelNode();
        LabelNode lSkipMaxA = new LabelNode();
        LabelNode lSkipB = new LabelNode();
        LabelNode lSkipMinB = new LabelNode();
        LabelNode lSkipMinR = new LabelNode();
        LabelNode lSkipMaxR = new LabelNode();
        LabelNode lSampleNext = new LabelNode();
        LabelNode lSampleEnd = new LabelNode();
        LabelNode lEmitTrade = new LabelNode();

        // params = new LootParams.Builder(null).create(LootContextParamSets.EMPTY)
        il.add(new TypeInsnNode(Opcodes.NEW, LOOT_PARAMS_BUILDER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LOOT_PARAMS_BUILDER, "<init>", "(L" + SERVER_LEVEL + ";)V", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_PARAM_SETS, "EMPTY", "L" + CTX_KEY_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "create", "(L" + CTX_KEY_SET + ";)L" + LOOT_PARAMS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // ctx = new LootContext(params, RandomSource.create(), null)
        il.add(new TypeInsnNode(Opcodes.NEW, LOOT_CTX));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RANDOM_SOURCE, "create", "()L" + RANDOM_SOURCE + ";", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LOOT_CTX, "<init>", "(L" + LOOT_PARAMS + ";L" + RANDOM_SOURCE + ";L" + HOLDER_PROVIDER + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // it = villagerTrades.iterator()
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lTradeLoop);
        il.add(fullFrame(new Object[]{TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTradeDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, VILLAGER_TRADE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // Reset per-trade accumulators
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));  // costA = null
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));  // costB = null
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));  // result = null
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));  // hasCostB = 0
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // minA
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // maxA
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12)); // minB
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13)); // maxB
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14)); // minR
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15)); // maxR
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16)); // nonNullCount = 0
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17)); // itr = 0

        Object[] sampleLocals = new Object[]{
            TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER, VILLAGER_TRADE,
            ITEM_STACK, ITEM_STACK, ITEM_STACK, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] sampleWithOfferLocals = new Object[]{
            TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER, VILLAGER_TRADE,
            ITEM_STACK, ITEM_STACK, ITEM_STACK, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, MERCHANT_OFFER
        };

        il.add(lSampleLoop);
        il.add(fullFrame(sampleLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSampleEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VILLAGER_TRADE, "getOffer", "(L" + LOOT_CTX + ";)L" + MERCHANT_OFFER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOfferNonNull));
        // If 16 consecutive offers were all null, break early
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSampleNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSampleEnd));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSampleNext));

        il.add(lOfferNonNull);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));
        il.add(new IincInsnNode(16, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSubseqOffer));

        // First non-null offer: capture stacks + initialize min/max
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MERCHANT_OFFER, "getCostA", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MERCHANT_OFFER, "getCostB", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MERCHANT_OFFER, "getResult", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFirstEmptyB));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFirstDoneB));

        il.add(lFirstEmptyB);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        il.add(lFirstDoneB);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSampleNext));

        // Subsequent non-null offers: stream min/max
        il.add(lSubseqOffer);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));
        // costA count
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MERCHANT_OFFER, "getCostA", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkipMinA));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lSkipMinA);
        il.add(fullFrame(new Object[]{
            TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER, VILLAGER_TRADE,
            ITEM_STACK, ITEM_STACK, ITEM_STACK, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, MERCHANT_OFFER, Opcodes.INTEGER
        }, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lSkipMaxA));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(lSkipMaxA);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));

        // costB count (only if first offer had non-empty costB; fixes upstream getCostA typo!)
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MERCHANT_OFFER, "getCostB", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkipMinB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(lSkipMinB);
        il.add(fullFrame(new Object[]{
            TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER, VILLAGER_TRADE,
            ITEM_STACK, ITEM_STACK, ITEM_STACK, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, MERCHANT_OFFER, Opcodes.INTEGER
        }, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lSkipB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        il.add(lSkipB);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));

        // result count
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MERCHANT_OFFER, "getResult", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkipMinR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(lSkipMinR);
        il.add(fullFrame(new Object[]{
            TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER, VILLAGER_TRADE,
            ITEM_STACK, ITEM_STACK, ITEM_STACK, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, MERCHANT_OFFER, Opcodes.INTEGER
        }, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lSkipMaxR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(lSkipMaxR);
        il.add(fullFrame(sampleWithOfferLocals, new Object[]{}));

        // Deterministic early exit: after 12 non-null offers with zero variance, stop sampling
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lSampleNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSampleNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSampleNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lSampleEnd));

        il.add(lSampleNext);
        il.add(fullFrame(sampleLocals, new Object[]{}));
        il.add(new IincInsnNode(17, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSampleLoop));

        il.add(lSampleEnd);
        il.add(fullFrame(sampleLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lEmitTrade));
        // Preserve upstream behavior when a trade produces 0 offers
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lEmitTrade);
        il.add(fullFrame(sampleLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, TRADE_ITEM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL, TRADE_ITEM, "<init>",
            "(L" + ITEM_STACK + ";IIL" + ITEM_STACK + ";IIL" + ITEM_STACK + ";II)V", false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TRADE_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lTradeLoop));

        il.add(lTradeDone);
        il.add(fullFrame(new Object[]{TRADE_LIST, LIST, LOOT_PARAMS, LOOT_CTX, ITER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }
}
"""


def compile_patcher(work_dir: Path, asm_dir: str | None) -> str:
    asm_jars = find_asm_jars(asm_dir)
    javac, _ = find_java_tools()
    src = work_dir / "W2Opt10JeiJerPatcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    proc = subprocess.run([javac, "-cp", cp, "-d", str(work_dir), str(src)], capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + proc.stdout.decode("utf-8", errors="replace")
            + proc.stderr.decode("utf-8", errors="replace")
        )
    return os.pathsep.join([str(work_dir), cp])


def process_jar(jar_path: Path, apply: bool, cp: str, work_dir: Path) -> int:
    _, java = find_java_tools()
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"{jar_path.name} missing required entry {rel}")
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java, "-cp", cp, "W2Opt10JeiJerPatcher", mode, str(in_dir), str(out_dir)],
        capture_output=True,
    )
    out_text = proc.stdout.decode("utf-8", errors="replace").strip()
    err_text = proc.stderr.decode("utf-8", errors="replace").strip()
    if out_text:
        print(f"[{jar_path.name}] {out_text}")
    if err_text:
        print(f"[{jar_path.name}] {err_text}", file=sys.stderr)

    if mode == "check":
        if proc.returncode in (0, 1) and "MODE=check" in out_text:
            return proc.returncode
        raise RuntimeError(f"Check failed (rc={proc.returncode}): {err_text}")

    if proc.returncode != 0:
        raise RuntimeError(f"Apply failed (rc={proc.returncode}): {err_text}")

    replacements: dict[str, bytes] = {}
    for rel in TARGET_CLASSES:
        p = out_dir / rel
        if p.is_file():
            replacements[rel] = p.read_bytes()

    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"[{jar_path.name}] APPLIED {len(replacements)} class(es), sha256={sha256_file(jar_path)}")
    else:
        print(f"[{jar_path.name}] UP_TO_DATE, sha256={sha256_file(jar_path)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave-2 OPT-10 JEI/JER startup performance optimizer.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 1 if changes pending, 0 if up to date.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically in place.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs.")
    parser.add_argument("target", help="Path to JEI-Suite-26.4.jar or directory containing it.")
    args = parser.parse_args(argv)

    try:
        t = Path(args.target)
        jar = t / TARGET_JAR if t.is_dir() else t
        if not jar.is_file():
            print(f"ERROR: Target jar not found: {jar}", file=sys.stderr)
            return 2

        work_dir = Path(tempfile.mkdtemp(prefix="w2_opt10_jei_jer_"))
        try:
            cp = compile_patcher(work_dir, args.asm_dir)
            return process_jar(jar, args.apply, cp, work_dir)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
