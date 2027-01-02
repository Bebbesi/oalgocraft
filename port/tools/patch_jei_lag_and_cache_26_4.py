#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for JEI-Suite-26.4.jar (MC 26.4).

Wave 5 JEI core startup lag, bulk runtime visibility storm, overlay render/typing FPS,
and clean interrupt-free JEI-AsyncStart disconnect cancellation patcher (KairaVK excluded).

Patches 17 classes in JEI-Suite-26.4.jar (strictly 0-overlap with Wave 2's
RecipeTransferButtonController$PinnedTransferState, w05-jei-disk-cache's cache/search
classes + module-info.class, and all prior JEI-Suite UI/async/perf anchors):

  1. mezz/jei/library/ingredients/IngredientBlacklistInternal:
     - Batches visibility notifications in onIngredientsAdded, onIngredientsRemoved, and
       onIngredientsVisibilityChanged into at most 3 UidContext buckets (both / Ingredient /
       Recipe), collapsing 26,574-53,634 per-item notifyListeners / filter-rebuild cascades
       into a single batched notification.
     - Adds empty-set fast paths in isIngredientRemoved & isIngredientHidden, hoists
       IIngredientHelper by IIngredientType, and replaces per-item EnumSet allocation with
       a 2-bit UidContext bitmask helper.
  2. mezz/jei/library/ingredients/IngredientManager:
     - Replaces unbounded LOGGER.isDebugEnabled() stream/joining dumps in
       addIngredientsAtRuntime & removeIngredientsAtRuntime with a 16-item capped summary
       (preserves removeIngredientsAtRuntime's empty-collection guard &
       oalgo$getSlotDisplayInterpreterRegistry).
  3. mezz/jei/library/ingredients/IngredientVisibility:
     - Replaces unbounded LOGGER.isDebugEnabled() stream/joining dump in
       setIngredientsVisible with a 16-item capped summary.
  4. mezz/jei/library/util/BrewingRecipeMakerCommon:
     - Eliminates the 52s brewing startup bottleneck: memoizes PotionIngredient -> List<ItemStack>
       per getVanillaBrewingRecipes run, lazily pre-filters getAllItemStacks() once to stacks
       carrying DataComponents.POTION_CONTENTS (~300 vs 82,000), skips unused SlotDisplay.resolve
       on effect-only predicates, skips reagent resolution on empty inputs, and checks
       OalgoJeiAsyncStart.isAborted().
  5. mezz/jei/library/plugins/vanilla/brewing/BrewingRecipeUtil:
     - Fast cache lookup before new HashSet<>() in getBrewingSteps(ItemStack), zero-stream
       loop in getBrewingSteps(Object, Set), and skips clearCache() in addRecipe when no new
       edges were added.
  6. mezz/jei/library/plugins/jei/tags/TagInfoRecipeMaker:
     - Skips empty HolderSet$Named tags (named.size() == 0; ~1,670 empty tags) before tag key
       lookup / cache / debug logging, iterates HolderSet$Named directly into a pre-sized
       ArrayList, and checks OalgoJeiAsyncStart.isAborted() (preserves oalgo$MISSING &
       oalgo$getIngredientsCached).
  7. mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker:
     - Adds OalgoJeiAsyncStart.isAborted() checks in getBookEnchantmentRecipes &
       lambda$getRepairRecipes$0 and deduplicates unpatched base ItemStacks by Item when
       stack.isComponentsPatchEmpty() (preserves oalgo$CUSTOM_ENCHANT_CACHE,
       oalgo$hasCustomEnchantmentSupport, oalgo$indexByItem, oalgo$nullSafeAnvil, and
       EnchantmentData.canEnchant untouched).
  8. mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipeMaker:
     - Adds OalgoJeiAsyncStart.isAborted() checks in getDisenchantRecipes (preserving v21
       IdentityHashMap caches) and replaces getRepairRecipes stream pipeline with a direct
       loop featuring abort check and unpatched-Item dedup.
  9. jeresources/entry/DungeonEntry:
     - Lazily caches full drop ItemStack list for focus == null, fixes O(N^2) 3x/iteration
       stream rebuilds in getItems to a single O(N/slots) pass, and replaces streams in
       getItemStacks / getChestDrop / containsItem with direct loops (preserves all v25/w4
       safeRatio & cycle-guard anchors).
 10. jeresources/jei/dungeon/DungeonCategory:
     - Hoists IFocus lookup and DungeonTooltip allocation outside the per-slot loop in
       setRecipe.
 11. mezz/jei/gui/ingredients/IngredientFilter:
     - Fast-returns ingredientListCached before Translator.toLowercaseWithLocale; caches
       the sorted, visible unfiltered list (oalgo$cachedAllVisible) built via zero-stream
       in-place sort and invalidated only on ingredient/visibility/sort mutations (NOT on
       filter-text changes), making search clearing O(1) instant (preserves
       oalgo$s50j22IntersectionOpt, intersection, oalgo$seqFilter, and
       onIngredientsVisibilityChanged helper hoist).
 12. mezz/jei/gui/overlay/ingredients/IngredientGrid:
     - Replaces per-frame/per-tick Stream + Optional + lambda pipelines in drawContents,
       getHighlightedSlot, drawTooltips, isMouseOver, tick, getFocusedSlot, and hasRoom
       with zero-allocation indexed loops over getAllSlots().
 13. mezz/jei/gui/overlay/ingredients/IngredientListRenderer:
     - Replaces Optional.ifPresent lambda in addRenderElement, uses indexed RandomAccess
       fast path in set(), and uses indexed overlay rendering in render().
 14. mezz/jei/gui/overlay/ingredients/IngredientGridWithNavigation:
     - Replaces per-frame guiExclusionAreas.stream() lambdas in isMouseOver &
       isResizeExcluded with direct loops.
 15. mezz/jei/gui/filter/FilterTextSource:
     - Adds 75 ms typing debounce helpers (oalgo$setFilterTextDebounced & oalgo$flushPending)
       with immediate commit on clear/same and immediate cancellation on programmatic
       setFilterText.
 16. mezz/jei/gui/overlay/IngredientListOverlay:
     - Routes searchField.setResponder through FilterTextSource.oalgo$setFilterTextDebounced,
       flushes pending search in tick() and before dirty screen-property updates.
 17. mezz/jei/library/startup/OalgoJeiAsyncStart:
     - Replaces blocking CompletableFuture.join() calls in invokePlugin main-thread
       trampoline with a 50 ms abort-polling CompletableFuture.get(50, MILLISECONDS) loop
       that cancels cleanly on disconnect without calling Thread.interrupt() (preserves all
       prior async lifecycle/phase/JEED/dimSafeStale26 fields and methods).

Uses ClassReader(raw).accept(cn, 0), ClassWriter(cr, ClassWriter.COMPUTE_MAXS) (never
COMPUTE_FRAMES or EXPAND_FRAMES), explicit Opcodes.F_FULL FrameNodes, CheckClassAdapter,
BasicVerifier, duplicate-(name,desc) guard, and classfile major <= 69 verification.

Usage:
  py -3 port/tools/patch_jei_lag_and_cache_26_4.py --check <jar-or-dir>... [--jar <path>] [--asm-dir <dir>]
  py -3 port/tools/patch_jei_lag_and_cache_26_4.py --apply <jar-or-dir>... [--jar <path>] [--asm-dir <dir>]

Exit codes:
  0  all targets patched (--check) or applied cleanly (--apply)
  1  one or more targets pending (--check)
  2  error / anchor mismatch
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "JEI-Suite-26.4.jar"
DEFLATE_LEVEL = 6

TARGET_CLASSES: tuple[str, ...] = (
    "mezz/jei/library/ingredients/IngredientBlacklistInternal.class",
    "mezz/jei/library/ingredients/IngredientManager.class",
    "mezz/jei/library/ingredients/IngredientVisibility.class",
    "mezz/jei/library/util/BrewingRecipeMakerCommon.class",
    "mezz/jei/library/plugins/vanilla/brewing/BrewingRecipeUtil.class",
    "mezz/jei/library/plugins/jei/tags/TagInfoRecipeMaker.class",
    "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker.class",
    "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipeMaker.class",
    "jeresources/entry/DungeonEntry.class",
    "jeresources/jei/dungeon/DungeonCategory.class",
    "mezz/jei/gui/ingredients/IngredientFilter.class",
    "mezz/jei/gui/overlay/ingredients/IngredientGrid.class",
    "mezz/jei/gui/overlay/ingredients/IngredientListRenderer.class",
    "mezz/jei/gui/overlay/ingredients/IngredientGridWithNavigation.class",
    "mezz/jei/gui/filter/FilterTextSource.class",
    "mezz/jei/gui/overlay/IngredientListOverlay.class",
    "mezz/jei/library/startup/OalgoJeiAsyncStart.class",
)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchJeiLagAndCache {
    // Target internal names
    static final String BLACKLIST = "mezz/jei/library/ingredients/IngredientBlacklistInternal";
    static final String ING_MGR = "mezz/jei/library/ingredients/IngredientManager";
    static final String ING_VIS = "mezz/jei/library/ingredients/IngredientVisibility";
    static final String BREW_COMMON = "mezz/jei/library/util/BrewingRecipeMakerCommon";
    static final String BREW_UTIL = "mezz/jei/library/plugins/vanilla/brewing/BrewingRecipeUtil";
    static final String TAG_MAKER = "mezz/jei/library/plugins/jei/tags/TagInfoRecipeMaker";
    static final String ANVIL_MAKER = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker";
    static final String GRIND_MAKER = "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipeMaker";
    static final String DUNGEON_ENTRY = "jeresources/entry/DungeonEntry";
    static final String DUNGEON_CAT = "jeresources/jei/dungeon/DungeonCategory";
    static final String ING_FILTER = "mezz/jei/gui/ingredients/IngredientFilter";
    static final String ING_GRID = "mezz/jei/gui/overlay/ingredients/IngredientGrid";
    static final String ING_RENDERER = "mezz/jei/gui/overlay/ingredients/IngredientListRenderer";
    static final String ING_NAV = "mezz/jei/gui/overlay/ingredients/IngredientGridWithNavigation";
    static final String FILTER_SRC = "mezz/jei/gui/filter/FilterTextSource";
    static final String LIST_OVERLAY = "mezz/jei/gui/overlay/IngredientListOverlay";
    static final String ASYNC_START = "mezz/jei/library/startup/OalgoJeiAsyncStart";

    // Common JDK types
    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";
    static final String SB = "java/lang/StringBuilder";
    static final String LIST = "java/util/List";
    static final String ALIST = "java/util/ArrayList";
    static final String SET = "java/util/Set";
    static final String HSET = "java/util/HashSet";
    static final String MAP = "java/util/Map";
    static final String HMAP = "java/util/HashMap";
    static final String IHM = "java/util/IdentityHashMap";
    static final String COLL = "java/util/Collection";
    static final String COLLS = "java/util/Collections";
    static final String ITER = "java/util/Iterator";
    static final String LIST_ITER = "java/util/ListIterator";
    static final String OPT = "java/util/Optional";
    static final String STREAM = "java/util/stream/Stream";
    static final String FUNC = "java/util/function/Function";
    static final String CONS = "java/util/function/Consumer";
    static final String COMP = "java/util/Comparator";
    static final String INT = "java/lang/Integer";
    static final String BOOL = "java/lang/Boolean";
    static final String CF = "java/util/concurrent/CompletableFuture";
    static final String TU = "java/util/concurrent/TimeUnit";

    // Common MC / JEI types
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    static final String TAG_KEY = "net/minecraft/tags/TagKey";
    static final String DCM = "net/minecraft/core/component/DataComponentMap";
    static final String DCT = "net/minecraft/core/component/DataComponentType";
    static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    static final String CTX_MAP = "net/minecraft/util/context/ContextMap";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String GUI_G = "net/minecraft/client/gui/GuiGraphicsExtractor";

    static final String I_ING_MGR = "mezz/jei/api/runtime/IIngredientManager";
    static final String I_TYPED = "mezz/jei/api/ingredients/ITypedIngredient";
    static final String I_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    static final String I_HELPER = "mezz/jei/api/ingredients/IIngredientHelper";
    static final String UID_CTX = "mezz/jei/api/ingredients/subtypes/UidContext";
    static final String I_ELEM = "mezz/jei/gui/overlay/elements/IElement";
    static final String ING_ELEM = "mezz/jei/gui/overlay/elements/IngredientElement";
    static final String I_LIST_ELEM = "mezz/jei/gui/ingredients/IListElement";
    static final String I_ELEM_SEARCH = "mezz/jei/gui/search/IElementSearch";
    static final String SLOT = "mezz/jei/gui/overlay/ingredients/IngredientListSlot";
    static final String RECT = "mezz/jei/common/util/ImmutableRect2i";
    static final String I_FILTER_SRC = "mezz/jei/gui/filter/IFilterTextSource";
    static final String LOGGER = "org/apache/logging/log4j/Logger";

    static final Handle LMF_HANDLE = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false
    );

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchJeiLagAndCache <check|apply> <workDir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        String[] targets = {
            BLACKLIST, ING_MGR, ING_VIS, BREW_COMMON, BREW_UTIL, TAG_MAKER,
            ANVIL_MAKER, GRIND_MAKER, DUNGEON_ENTRY, DUNGEON_CAT, ING_FILTER,
            ING_GRID, ING_RENDERER, ING_NAV, FILTER_SRC, LIST_OVERLAY, ASYNC_START
        };
        int already = 0;
        int changed = 0;
        for (String cls : targets) {
            Path p = dir.resolve(cls.replace('/', File.separatorChar) + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(p);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            boolean isAlready = switch (cls) {
                case BLACKLIST -> patchBlacklist(cn, !apply);
                case ING_MGR -> patchIngredientManager(cn, !apply);
                case ING_VIS -> patchIngredientVisibility(cn, !apply);
                case BREW_COMMON -> patchBrewingCommon(cn, !apply);
                case BREW_UTIL -> patchBrewingUtil(cn, !apply);
                case TAG_MAKER -> patchTagInfoMaker(cn, !apply);
                case ANVIL_MAKER -> patchAnvilMaker(cn, !apply);
                case GRIND_MAKER -> patchGrindstoneMaker(cn, !apply);
                case DUNGEON_ENTRY -> patchDungeonEntry(cn, !apply);
                case DUNGEON_CAT -> patchDungeonCategory(cn, !apply);
                case ING_FILTER -> patchIngredientFilter(cn, !apply);
                case ING_GRID -> patchIngredientGrid(cn, !apply);
                case ING_RENDERER -> patchIngredientListRenderer(cn, !apply);
                case ING_NAV -> patchIngredientGridWithNavigation(cn, !apply);
                case FILTER_SRC -> patchFilterTextSource(cn, !apply);
                case LIST_OVERLAY -> patchIngredientListOverlay(cn, !apply);
                case ASYNC_START -> patchOalgoJeiAsyncStart(cn, !apply);
                default -> throw new IllegalStateException("Unexpected class: " + cls);
            };
            if (isAlready) {
                already++;
            } else {
                changed++;
                if (apply) {
                    byte[] out = emitAndVerify(cr, cn);
                    Files.write(p, out);
                }
            }
        }
        System.out.println("MODE=" + mode + " ALREADY=" + already + " CHANGED=" + changed);
        if (!apply && changed > 0) {
            System.exit(1);
        }
    }

    static byte[] emitAndVerify(ClassReader cr, ClassNode cn) {
        checkUniqueMembers(cn);
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69 for " + cn.name + ": " + major);
        }
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        try {
            cn.accept(cw);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("ClassWriter failed for " + cn.name + ": " + ex, ex);
        }
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier + duplicate-member check on emitted bytes
        ClassReader vcr = new ClassReader(out);
        vcr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        checkUniqueMembers(vcn);
        int outMajor = vcn.version & 0xFFFF;
        if (outMajor > 69) {
            throw new IllegalStateException("Emitted class major > 69 for " + vcn.name + ": " + outMajor);
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vcn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fkeys = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fkeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + f.name + " " + f.desc);
            }
        }
        Set<String> mkeys = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mkeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
        }
    }

    static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
        }
        return m;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        if (!hasMethod(cn, name)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, "()V", null, null);
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
    }

    static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    // =========================================================================
    // 1. IngredientBlacklistInternal: 3-bucket batched visibility notifications
    // =========================================================================
    static boolean patchBlacklist(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5BulkBlacklist")) return true;
        MethodNode mRemCheck = requireMethod(cn, "isIngredientRemoved",
            "(L" + I_TYPED + ";L" + I_HELPER + ";)Z");
        MethodNode mHidCheck = requireMethod(cn, "isIngredientHidden",
            "(L" + I_TYPED + ";L" + I_HELPER + ";L" + UID_CTX + ";)Z");
        MethodNode mAdded = requireMethod(cn, "onIngredientsAdded",
            "(L" + I_HELPER + ";L" + COLL + ";)V");
        MethodNode mRemoved = requireMethod(cn, "onIngredientsRemoved",
            "(L" + I_HELPER + ";L" + COLL + ";)V");
        MethodNode mVisChg = requireMethod(cn, "onIngredientsVisibilityChanged",
            "(L" + COLL + ";L" + COLL + ";Z)V");
        if (checkOnly) return false;

        // 1a. isIngredientRemoved: fast empty check
        resetMethod(mRemCheck);
        {
            InsnList il = mRemCheck.instructions;
            LabelNode lNonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "removedIngredientUids", "L" + SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNonEmpty);
            il.add(fullFrame(new Object[]{BLACKLIST, I_TYPED, I_HELPER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + I_TYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getGroupingUid",
                "(L" + I_TYPED + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "removedIngredientUids", "L" + SET + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLACKLIST, "containsUid",
                "(L" + SET + ";L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // 1b. isIngredientHidden: fast null/empty check
        resetMethod(mHidCheck);
        {
            InsnList il = mHidCheck.instructions;
            LabelNode lNonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + I_TYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getGroupingUid",
                "(L" + I_TYPED + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLACKLIST, "containsUid",
                "(L" + SET + ";L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNonEmpty);
            il.add(fullFrame(new Object[]{BLACKLIST, I_TYPED, I_HELPER, UID_CTX, SET}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // 1c. Helper: private void oalgo$flushVisibilityBuckets(ArrayList both, ArrayList ingOnly, ArrayList recOnly, boolean visible)
        MethodNode mFlush = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$flushVisibilityBuckets",
            "(L" + ALIST + ";L" + ALIST + ";L" + ALIST + ";Z)V", null, null);
        {
            InsnList il = mFlush.instructions;
            // 0=this, 1=both, 2=ingOnly, 3=recOnly, 4=visible(I), 5=vis(ING_VIS)
            LabelNode lRet = new LabelNode();
            LabelNode lChkIng = new LabelNode();
            LabelNode lChkRec = new LabelNode();
            Object[] locs = new Object[]{BLACKLIST, ALIST, ALIST, ALIST, Opcodes.INTEGER, ING_VIS};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "ingredientVisibilityRef", "Ljava/lang/ref/WeakReference;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_VIS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lChkIng));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lChkIng));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SET, "of", "(L" + OBJ + ";L" + OBJ + ";)L" + SET + ";", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_VIS, "notifyListeners",
                "(L" + COLL + ";L" + COLL + ";Z)V", false));

            il.add(lChkIng);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lChkRec));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lChkRec));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SET, "of", "(L" + OBJ + ";)L" + SET + ";", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_VIS, "notifyListeners",
                "(L" + COLL + ";L" + COLL + ";Z)V", false));

            il.add(lChkRec);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SET, "of", "(L" + OBJ + ";)L" + SET + ";", true));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_VIS, "notifyListeners",
                "(L" + COLL + ";L" + COLL + ";Z)V", false));

            il.add(lRet);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mFlush);

        // 1d. Helper: private int oalgo$updateHiddenBitmask(ITypedIngredient, IIngredientHelper, boolean hasIng, boolean hasRec, boolean visible)
        MethodNode mMask = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$updateHiddenBitmask",
            "(L" + I_TYPED + ";L" + I_HELPER + ";ZZZ)I", null, null);
        {
            InsnList il = mMask.instructions;
            // 0=this, 1=ing, 2=helper, 3=hasIng(I), 4=hasRec(I), 5=visible(I), 6=mask(I), 7=uid(OBJ), 8=set(SET)
            Object[] baseLocs = new Object[]{BLACKLIST, I_TYPED, I_HELPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] setLocs = new Object[]{BLACKLIST, I_TYPED, I_HELPER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, OBJ, SET};
            LabelNode lRec = new LabelNode();
            LabelNode lIngHide = new LabelNode();
            LabelNode lIngHaveSet = new LabelNode();
            LabelNode lRecHide = new LabelNode();
            LabelNode lRecHaveSet = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            // Ingredient context
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRec));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + I_TYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lIngHide));
            // visible == true -> remove from set if present
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRec));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "remove", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRec));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRec));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "remove", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRec));

            il.add(lIngHide);
            il.add(fullFrame(setLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lIngHaveSet));
            il.add(new TypeInsnNode(Opcodes.NEW, HSET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HSET, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lIngHaveSet);
            il.add(fullFrame(setLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRec));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            // Recipe context
            il.add(lRec);
            il.add(fullFrame(baseLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + I_TYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRecHide));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "remove", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "remove", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

            il.add(lRecHide);
            il.add(fullFrame(setLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRecHaveSet));
            il.add(new TypeInsnNode(Opcodes.NEW, HSET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HSET, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRecHaveSet);
            il.add(fullFrame(setLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(lRet);
            il.add(fullFrame(baseLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(mMask);

        // 1e. Rewrite onIngredientsAdded & onIngredientsRemoved with batched buckets
        emitBulkAddOrRemove(mAdded, true);
        emitBulkAddOrRemove(mRemoved, false);

        // 1f. Rewrite onIngredientsVisibilityChanged with type-hoisted helper + 3-bucket batching
        resetMethod(mVisChg);
        {
            InsnList il = mVisChg.instructions;
            // 0=this, 1=ingredients, 2=contexts, 3=visible(I), 4=hasIng(I), 5=hasRec(I),
            // 6=both(ALIST), 7=ingOnly(ALIST), 8=recOnly(ALIST), 9=lastType(I_TYPE),
            // 10=lastHelper(I_HELPER), 11=hasRemoved(I), 12=it(ITER), 13=ing(I_TYPED),
            // 14=type(I_TYPE), 15=mask(I)
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lHaveHelper = new LabelNode();
            LabelNode lRoute = new LabelNode();
            LabelNode lChk1 = new LabelNode();
            LabelNode lChk2 = new LabelNode();
            LabelNode lHasBoth = new LabelNode();
            LabelNode lHasIngOnly = new LabelNode();
            LabelNode lHasRecOnly = new LabelNode();
            LabelNode lDone = new LabelNode();

            Object[] loopLocs = new Object[]{
                BLACKLIST, COLL, COLL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                ALIST, ALIST, ALIST, I_TYPE, I_HELPER, Opcodes.INTEGER, ITER
            };
            Object[] iterLocs = new Object[]{
                BLACKLIST, COLL, COLL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                ALIST, ALIST, ALIST, I_TYPE, I_HELPER, Opcodes.INTEGER, ITER, I_TYPED, I_TYPE
            };
            Object[] routeLocs = new Object[]{
                BLACKLIST, COLL, COLL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                ALIST, ALIST, ALIST, I_TYPE, I_HELPER, Opcodes.INTEGER, ITER, I_TYPED, I_TYPE, Opcodes.INTEGER
            };

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "contains", "(L" + OBJ + ";)Z", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "contains", "(L" + OBJ + ";)Z", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            LabelNode lHasRemFalse = new LabelNode();
            LabelNode lHasRemStore = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "removedIngredientUids", "L" + SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHasRemFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHasRemStore));
            il.add(lHasRemFalse);
            il.add(fullFrame(new Object[]{BLACKLIST, COLL, COLL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, I_TYPE, I_HELPER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(lHasRemStore);
            il.add(fullFrame(new Object[]{BLACKLIST, COLL, COLL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, I_TYPE, I_HELPER}, new Object[]{Opcodes.INTEGER}));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_TYPED));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_TYPED, "getType", "()L" + I_TYPE + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));

            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lHaveHelper));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "ingredientManager", "L" + I_ING_MGR + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ING_MGR, "getIngredientHelper",
                "(L" + I_TYPE + ";)L" + I_HELPER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(lHaveHelper);
            il.add(fullFrame(iterLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLACKLIST, "oalgo$updateHiddenBitmask",
                "(L" + I_TYPED + ";L" + I_HELPER + ";ZZZ)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRoute));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLACKLIST, "isIngredientRemoved",
                "(L" + I_TYPED + ";L" + I_HELPER + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            il.add(lRoute);
            il.add(fullFrame(routeLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lChk1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasBoth));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lHasBoth);
            il.add(fullFrame(routeLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lChk1);
            il.add(fullFrame(routeLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lChk2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasIngOnly));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(lHasIngOnly);
            il.add(fullFrame(routeLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lChk2);
            il.add(fullFrame(routeLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasRecOnly));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(lHasRecOnly);
            il.add(fullFrame(routeLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLACKLIST, "oalgo$flushVisibilityBuckets",
                "(L" + ALIST + ";L" + ALIST + ";L" + ALIST + ";Z)V", false));

            il.add(lRet);
            il.add(fullFrame(new Object[]{BLACKLIST, COLL, COLL, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        addMarker(cn, "oalgo$w5BulkBlacklist");
        return false;
    }

    static void emitBulkAddOrRemove(MethodNode mn, boolean isAdd) {
        resetMethod(mn);
        InsnList il = mn.instructions;
        // 0=this, 1=helper, 2=ingredients, 3=both(ALIST), 4=ingOnly(ALIST), 5=recOnly(ALIST),
        // 6=hidIngEmpty(I), 7=hidRecEmpty(I), 8=it(ITER), 9=ing(I_TYPED), 10=uid(OBJ), 11=mask(I)
        LabelNode lRet = new LabelNode();
        LabelNode lIngSet = new LabelNode();
        LabelNode lIngEmpty1 = new LabelNode();
        LabelNode lRecSet = new LabelNode();
        LabelNode lRecEmpty1 = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lChkRec = new LabelNode();
        LabelNode lRoute = new LabelNode();
        LabelNode lChk1 = new LabelNode();
        LabelNode lChk2 = new LabelNode();
        LabelNode lHasBoth = new LabelNode();
        LabelNode lHasIngOnly = new LabelNode();
        LabelNode lHasRecOnly = new LabelNode();
        LabelNode lDone = new LabelNode();

        Object[] preLocs = new Object[]{BLACKLIST, I_HELPER, COLL, ALIST, ALIST, ALIST};
        Object[] loopLocs = new Object[]{BLACKLIST, I_HELPER, COLL, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ITER};
        Object[] itemLocs = new Object[]{BLACKLIST, I_HELPER, COLL, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ITER, I_TYPED, OBJ, Opcodes.INTEGER};

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        if (isAdd) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "removedIngredientUids", "L" + SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        }

        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // hidIngEmpty (slot 6)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lIngEmpty1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lIngSet));
        il.add(lIngEmpty1);
        il.add(fullFrame(preLocs, new Object[]{SET}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lIngSet);
        il.add(fullFrame(preLocs, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // hidRecEmpty (slot 7)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "hiddenIngredientUids", "L" + MAP + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRecEmpty1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRecSet));
        il.add(lRecEmpty1);
        il.add(fullFrame(new Object[]{BLACKLIST, I_HELPER, COLL, ALIST, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{SET}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lRecSet);
        il.add(fullFrame(new Object[]{BLACKLIST, I_HELPER, COLL, ALIST, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(lLoop);
        il.add(fullFrame(loopLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_TYPED));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
            "(L" + I_TYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BLACKLIST, "removedIngredientUids", "L" + SET + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, isAdd ? "remove" : "add", "(L" + OBJ + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        // compute bitmask: bit 1 if !hidden(Ingredient), bit 2 if !hidden(Recipe)
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        LabelNode lSetIngBit = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSetIngBit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLACKLIST, "isIngredientHidden",
            "(L" + I_TYPED + ";L" + I_HELPER + ";L" + UID_CTX + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lChkRec));
        il.add(lSetIngBit);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(lChkRec);
        il.add(fullFrame(itemLocs, new Object[]{}));
        LabelNode lSetRecBit = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSetRecBit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLACKLIST, "isIngredientHidden",
            "(L" + I_TYPED + ";L" + I_HELPER + ";L" + UID_CTX + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRoute));
        il.add(lSetRecBit);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(lRoute);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lChk1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasBoth));
        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lHasBoth);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lChk1);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lChk2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasIngOnly));
        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lHasIngOnly);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lChk2);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasRecOnly));
        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lHasRecOnly);
        il.add(fullFrame(itemLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fullFrame(loopLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(isAdd ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLACKLIST, "oalgo$flushVisibilityBuckets",
            "(L" + ALIST + ";L" + ALIST + ";L" + ALIST + ";Z)V", false));

        il.add(lRet);
        il.add(fullFrame(new Object[]{BLACKLIST, I_HELPER, COLL}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // =========================================================================
    // 2 & 3. IngredientManager & IngredientVisibility: capped debug formatter
    // =========================================================================
    static MethodNode buildCappedDebugFormatter() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$formatDebugSummary", "(L" + COLL + ";L" + I_HELPER + ";)L" + STR + ";", null, null);
        InsnList il = m.instructions;
        // 0=ingredients, 1=helper, 2=sb(SB), 3=it(ITER), 4=count(I), 5=total(I), 6=ing(OBJ)
        LabelNode lLoop = new LabelNode();
        LabelNode lNoComma = new LabelNode();
        LabelNode lMore = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] locs = new Object[]{COLL, I_HELPER, SB, ITER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new TypeInsnNode(Opcodes.NEW, SB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SB, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '['));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(C)L" + SB + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(lLoop);
        il.add(fullFrame(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lMore));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNoComma));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode(", "));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNoComma);
        il.add(fullFrame(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getErrorInfo", "(L" + OBJ + ";)L" + STR + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lMore);
        il.add(fullFrame(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode(", ... (+"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(I)L" + SB + ";", false));
        il.add(new LdcInsnNode(" more)"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lDone);
        il.add(fullFrame(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, ']'));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(C)L" + SB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "toString", "()L" + STR + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static boolean replaceDebugStreamWithHelper(MethodNode mn, String owner, int collVar, int helperVar) {
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (start == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == collVar) {
                AbstractInsnNode nx = vi.getNext();
                if (nx instanceof MethodInsnNode mi && COLL.equals(mi.owner) && "stream".equals(mi.name)) {
                    start = vi;
                }
            } else if (start != null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && STR.equals(ti.desc)) {
                end = ti;
                break;
            }
        }
        if (start == null || end == null) {
            return false;
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, collVar));
        rep.add(new VarInsnNode(Opcodes.ALOAD, helperVar));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$formatDebugSummary",
            "(L" + COLL + ";L" + I_HELPER + ";)L" + STR + ";", false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }
        return true;
    }

    static boolean patchIngredientManager(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5CappedDebugLog")) return true;
        MethodNode mAdd = requireMethod(cn, "addIngredientsAtRuntime", "(L" + I_TYPE + ";L" + COLL + ";)V");
        MethodNode mRem = requireMethod(cn, "removeIngredientsAtRuntime", "(L" + I_TYPE + ";L" + COLL + ";)V");
        if (checkOnly) return false;
        cn.methods.add(buildCappedDebugFormatter());
        if (!replaceDebugStreamWithHelper(mAdd, ING_MGR, 2, 4)) {
            throw new IllegalStateException("Pattern mismatch in IngredientManager.addIngredientsAtRuntime debug stream");
        }
        if (!replaceDebugStreamWithHelper(mRem, ING_MGR, 2, 4)) {
            throw new IllegalStateException("Pattern mismatch in IngredientManager.removeIngredientsAtRuntime debug stream");
        }
        addMarker(cn, "oalgo$w5CappedDebugLog");
        return false;
    }

    static boolean patchIngredientVisibility(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5CappedDebugLog")) return true;
        MethodNode mSet = requireMethod(cn, "setIngredientsVisible",
            "(L" + I_TYPE + ";L" + COLL + ";L" + COLL + ";Z)V");
        if (checkOnly) return false;
        cn.methods.add(buildCappedDebugFormatter());
        if (!replaceDebugStreamWithHelper(mSet, ING_VIS, 2, 6)) {
            throw new IllegalStateException("Pattern mismatch in IngredientVisibility.setIngredientsVisible debug stream");
        }
        addMarker(cn, "oalgo$w5CappedDebugLog");
        return false;
    }

    // =========================================================================
    // 4. BrewingRecipeMakerCommon: memoization + POTION_CONTENTS pre-filter + abort
    // =========================================================================
    static boolean patchBrewingCommon(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastBrewing")) return true;
        String getVanillaDesc = "(Lmezz/jei/api/recipe/vanilla/IVanillaRecipeFactory;L" + I_ING_MGR + ";L" + COLL + ";L" + CTX_MAP + ";)L" + LIST + ";";
        MethodNode mGetVanilla = requireMethod(cn, "getVanillaBrewingRecipes", getVanillaDesc);
        if (checkOnly) return false;

        final String PI = "net/minecraft/world/item/crafting/PotionIngredient";
        final String PP = "net/minecraft/core/component/predicates/PotionsPredicate";
        final String BREW_REC = "net/minecraft/world/item/crafting/BrewingRecipe";
        final String REC_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
        final String ING = "net/minecraft/world/item/crafting/Ingredient";
        final String SD = "net/minecraft/world/item/crafting/display/SlotDisplay";
        final String SD_FACTORY = "net/minecraft/world/item/crafting/display/SlotDisplay$ItemStackContentsFactory";
        final String DISPLAY_FACTORY = "net/minecraft/world/item/crafting/display/DisplayContentsFactory";
        final String TEMPLATE = "net/minecraft/world/item/ItemStackTemplate";
        final String VRF = "mezz/jei/api/recipe/vanilla/IVanillaRecipeFactory";
        final String IJEI_BREW = "mezz/jei/api/recipe/vanilla/IJeiBrewingRecipe";

        // Helper: private static List oalgo$getItemStacksCached(PotionIngredient, IIngredientManager, ContextMap, HashMap, List[])
        String cachedDesc = "(L" + PI + ";L" + I_ING_MGR + ";L" + CTX_MAP + ";L" + HMAP + ";[L" + LIST + ";)L" + LIST + ";";
        MethodNode mCached = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getItemStacksCached", cachedDesc, null, null);
        {
            InsnList il = mCached.instructions;
            // 0=pi, 1=mgr, 2=ctx, 3=cache, 4=potionHolder(List[]), 5=cached(List), 6=predOpt(Optional),
            // 7=pred(PotionsPredicate), 8=potsOpt(Optional), 9=res(List), 10=allPotions(List),
            // 11=it(Iterator) / idx(I), 12=n(I) / stack(ItemStack)
            LabelNode lCacheMiss = new LabelNode();
            LabelNode lNoPotPred = new LabelNode();
            LabelNode lEffectOnly = new LabelNode();
            LabelNode lBuildPotLoop = new LabelNode();
            LabelNode lBuildPotDone = new LabelNode();
            LabelNode lHavePotList = new LabelNode();
            LabelNode lFilterLoop = new LabelNode();
            LabelNode lFilterNext = new LabelNode();
            LabelNode lStoreReturn = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HMAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCacheMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCacheMiss);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PI, "potions", "()L" + OPT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNoPotPred));

            // predOpt is present
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PP, "potions", "()L" + OPT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEffectOnly));

            // Specific potions HolderSet present -> resolve baseStacks & createPotionStacks
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PI, "ingredient", "()L" + ING + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "display", "()L" + SD + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SD_FACTORY, "INSTANCE", "L" + SD_FACTORY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SD, "resolve",
                "(L" + CTX_MAP + ";L" + DISPLAY_FACTORY + ";)L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "toList", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "stream", "()L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "toList", "()L" + LIST + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BREW_COMMON, "createPotionStacks",
                "(L" + PI + ";L" + LIST + ";L" + LIST + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStoreReturn));

            // No PotionsPredicate -> just resolve ingredient display
            il.add(lNoPotPred);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PI, "ingredient", "()L" + ING + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "display", "()L" + SD + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SD_FACTORY, "INSTANCE", "L" + SD_FACTORY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SD, "resolve",
                "(L" + CTX_MAP + ";L" + DISPLAY_FACTORY + ";)L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "toList", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStoreReturn));

            // Effect-only predicate: lazily pre-filter getAllItemStacks() once for DataComponents.POTION_CONTENTS
            il.add(lEffectOnly);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, PP, OPT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHavePotList));

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ING_MGR, "getAllItemStacks", "()L" + COLL + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            il.add(lBuildPotLoop);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, PP, OPT, Opcodes.TOP, LIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lBuildPotDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lBuildPotLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lBuildPotLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getComponents", "()L" + DCM + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "POTION_CONTENTS", "L" + DCT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DCM, "has", "(L" + DCT + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lBuildPotLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBuildPotLoop));

            il.add(lBuildPotDone);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, PP, OPT, Opcodes.TOP, LIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.AASTORE));

            il.add(lHavePotList);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, PP, OPT, Opcodes.TOP, LIST}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12));

            il.add(lFilterLoop);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, PP, OPT, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lStoreReturn));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PI, "test", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFilterNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lFilterNext);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, PP, OPT, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFilterLoop));

            il.add(lStoreReturn);
            il.add(fullFrame(new Object[]{PI, I_ING_MGR, CTX_MAP, HMAP, "[L" + LIST + ";", LIST, OPT, Opcodes.TOP, Opcodes.TOP, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HMAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mCached);

        // Rewrite getVanillaBrewingRecipes with zero-stream loop + memoization + abort check
        resetMethod(mGetVanilla);
        {
            InsnList il = mGetVanilla.instructions;
            // 0=recipeFactory, 1=ingredientManager, 2=brewingRecipes, 3=contextMap,
            // 4=out(ALIST), 5=cache(HMAP), 6=potionHolder(List[]), 7=it(ITER),
            // 8=holder(RecipeHolder), 9=recipe(BrewingRecipe), 10=potionInputs(List), 11=reagents(List)
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lAbort = new LabelNode();
            Object[] loopLocs = new Object[]{VRF, I_ING_MGR, COLL, CTX_MAP, ALIST, HMAP, "[L" + LIST + ";", ITER};

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new TypeInsnNode(Opcodes.NEW, HMAP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HMAP, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAbort));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, REC_HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BREW_REC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BREW_REC, "getInput", "()L" + PI + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BREW_COMMON, "oalgo$getItemStacksCached", cachedDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BREW_REC, "getReagent", "()L" + PI + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BREW_COMMON, "oalgo$getItemStacksCached", cachedDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            // recipeFactory.createBrewingRecipe(reagents, potionInputs, recipe.getOutput().create(), holder.id().identifier())
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BREW_REC, "getOutput", "()L" + TEMPLATE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEMPLATE, "create", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_HOLDER, "id", "()L" + RES_KEY + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VRF, "createBrewingRecipe",
                "(L" + LIST + ";L" + LIST + ";L" + ITEM_STACK + ";L" + IDENT + ";)L" + IJEI_BREW + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lAbort);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, "oalgo$w5FastBrewing");
        return false;
    }

    // =========================================================================
    // 5. BrewingRecipeUtil: fast cache hit + zero-stream loop + dirty-only clearCache
    // =========================================================================
    static boolean patchBrewingUtil(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastBrewingUtil")) return true;
        MethodNode mAdd = requireMethod(cn, "addRecipe", "(L" + LIST + ";L" + ITEM_STACK + ";)V");
        MethodNode mStepsPub = requireMethod(cn, "getBrewingSteps", "(L" + ITEM_STACK + ";)I");
        MethodNode mStepsPriv = requireMethod(cn, "getBrewingSteps", "(L" + OBJ + ";L" + SET + ";)I");
        if (checkOnly) return false;

        final String SMM = "mezz/jei/common/collect/SetMultiMap";

        // 5a. addRecipe: track changed flag and only clearCache if changed
        resetMethod(mAdd);
        {
            InsnList il = mAdd.instructions;
            // 0=this, 1=inputs, 2=output, 3=outUid, 4=changed(I), 5=i(I), 6=n(I), 7=inStack, 8=inUid
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lRet = new LabelNode();
            Object[] locs = new Object[]{BREW_UTIL, LIST, ITEM_STACK, OBJ, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "itemStackHelper", "L" + I_HELPER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + OBJ + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(lLoop);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "itemStackHelper", "L" + I_HELPER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + OBJ + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "potionMap", "L" + SMM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMM, "put", "(L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.IOR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BREW_UTIL, "clearCache", "()V", false));

            il.add(lRet);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 5b. getBrewingSteps(ItemStack): check cache BEFORE new HashSet()
        resetMethod(mStepsPub);
        {
            InsnList il = mStepsPub.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "itemStackHelper", "L" + I_HELPER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "getUid",
                "(L" + OBJ + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "brewingStepCache", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT, "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{BREW_UTIL, ITEM_STACK, OBJ, INT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, HSET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HSET, "<init>", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BREW_UTIL, "getBrewingSteps", "(L" + OBJ + ";L" + SET + ";)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // 5c. getBrewingSteps(Object, Set): zero-stream loop
        resetMethod(mStepsPriv);
        {
            InsnList il = mStepsPriv.instructions;
            // 0=this, 1=uid, 2=visited, 3=cached(Integer), 4=prevSet(Set), 5=minPrev(I), 6=it(ITER), 7=steps(I)
            LabelNode lMiss = new LabelNode();
            LabelNode lNotCycle = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lStore = new LabelNode();
            Object[] loopLocs = new Object[]{BREW_UTIL, OBJ, SET, INT, SET, Opcodes.INTEGER, ITER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "brewingStepCache", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT, "intValue", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{BREW_UTIL, OBJ, SET, INT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNotCycle));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lNotCycle);
            il.add(fullFrame(new Object[]{BREW_UTIL, OBJ, SET, INT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "potionMap", "L" + SMM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SMM, "get", "(L" + OBJ + ";)L" + SET + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BREW_UTIL, "getBrewingSteps", "(L" + OBJ + ";L" + SET + ";)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new LdcInsnNode(Integer.MAX_VALUE));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lStore));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(lStore);
            il.add(fullFrame(new Object[]{BREW_UTIL, OBJ, SET, INT, SET, Opcodes.INTEGER, ITER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, BREW_UTIL, "brewingStepCache", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INT, "valueOf", "(I)L" + INT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        addMarker(cn, "oalgo$w5FastBrewingUtil");
        return false;
    }

    // =========================================================================
    // 6. TagInfoRecipeMaker: skip 1,670 empty tags + direct HolderSet$Named + abort
    //    (preserves v21 oalgo$MISSING & oalgo$getIngredientsCached anchors!)
    // =========================================================================
    static boolean patchTagInfoMaker(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastTags")) return true;
        String createDesc = "(L" + I_TYPE + ";L" + RES_KEY + ";L" + FUNC + ";L" + I_ING_MGR + ";)L" + LIST + ";";
        MethodNode mCreate = requireMethod(cn, "createTagInfoRecipes", createDesc);
        if (!hasField(cn, "oalgo$MISSING")) {
            throw new IllegalStateException("TagInfoRecipeMaker missing v21 anchor oalgo$MISSING");
        }
        if (checkOnly) return false;

        final String TAG_REC = "mezz/jei/library/plugins/jei/tags/TagInfoRecipe";
        final String TYPED_ING = "mezz/jei/common/ingredients/TypedIngredient";

        // Helper: private static List oalgo$getIngredientsFromNamed(HolderSet$Named, IIngredientType, Function, IIngredientHelper, IdentityHashMap)
        String fromNamedDesc = "(L" + HOLDER_SET_NAMED + ";L" + I_TYPE + ";L" + FUNC + ";L" + I_HELPER + ";L" + IHM + ";)L" + LIST + ";";
        MethodNode mFromNamed = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getIngredientsFromNamed", fromNamedDesc, null, null);
        {
            InsnList il = mFromNamed.instructions;
            // 0=named, 1=ingType, 2=baseToIng, 3=ingHelper, 4=cache, 5=out(ALIST), 6=it(ITER), 7=val(OBJ), 8=cached(OBJ), 9=ing(OBJ), 10=typed(I_TYPED)
            LabelNode lLoop = new LabelNode();
            LabelNode lMiss = new LabelNode();
            LabelNode lStoreMiss = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "size", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "iterator", "()L" + ITER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{HOLDER_SET_NAMED, I_TYPE, FUNC, I_HELPER, IHM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAG_MAKER, "oalgo$MISSING", "L" + OBJ + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{HOLDER_SET_NAMED, I_TYPE, FUNC, I_HELPER, IHM, ALIST, ITER, OBJ, OBJ}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FUNC, "apply", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TYPED_ING, "createAndFilterInvalid",
                "(L" + I_HELPER + ";L" + I_TYPE + ";L" + OBJ + ";Z)L" + I_TYPED + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lStoreMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_HELPER, "isHiddenFromRecipeViewersByTags", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lStoreMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lStoreMiss);
            il.add(fullFrame(new Object[]{HOLDER_SET_NAMED, I_TYPE, FUNC, I_HELPER, IHM, ALIST, ITER, OBJ, OBJ, OBJ, I_TYPED}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAG_MAKER, "oalgo$MISSING", "L" + OBJ + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{HOLDER_SET_NAMED, I_TYPE, FUNC, I_HELPER, IHM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mFromNamed);

        // Rewrite createTagInfoRecipes: check named.size() == 0 & isAborted() before doing any work
        resetMethod(mCreate);
        {
            InsnList il = mCreate.instructions;
            // 0=ingType, 1=regKey, 2=baseToIng, 3=ingMgr, 4=registry, 5=ingHelper, 6=cache(IHM),
            // 7=hiddenPath(STR), 8=recipes(ALIST), 9=tagIt(ITER), 10=named(HOLDER_SET_NAMED), 11=tagKey(TAG_KEY), 12=ingredients(LIST)
            LabelNode lLoop = new LabelNode();
            LabelNode lAbort = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] loopLocs = new Object[]{I_TYPE, RES_KEY, FUNC, I_ING_MGR, REGISTRY, I_HELPER, IHM, STR, ALIST, ITER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/RegistryUtil", "getRegistry",
                "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ING_MGR, "getIngredientHelper",
                "(L" + I_TYPE + ";)L" + I_HELPER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/constants/Tags", "HIDDEN_FROM_RECIPE_VIEWERS", "L" + IDENT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "getPath", "()L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "getTags", "()L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAbort));

            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            // Skip empty tags immediately!
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "key", "()L" + TAG_KEY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAG_KEY, "location", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "getPath", "()L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TAG_MAKER, "oalgo$getIngredientsFromNamed", fromNamedDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, TAG_REC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TAG_REC, "<init>", "(L" + TAG_KEY + ";L" + LIST + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lAbort);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, "oalgo$w5FastTags");
        return false;
    }

    // =========================================================================
    // 7. AnvilRecipeMaker: abort checks + unpatched-Item dedup (preserves all v21/v23 anchors)
    // =========================================================================
    static boolean patchAnvilMaker(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastAnvil")) return true;
        MethodNode getBook = requireMethod(cn, "getBookEnchantmentRecipes", "()L" + STREAM + ";");
        MethodNode repairLam = requireMethod(cn, "lambda$getRepairRecipes$0",
            "(Lmezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker$RepairData;L" + CONS + ";)V");
        if (!hasField(cn, "oalgo$CUSTOM_ENCHANT_CACHE") || !hasMethod(cn, "oalgo$indexByItem")) {
            throw new IllegalStateException("AnvilRecipeMaker missing v21 anchors");
        }
        // Capture existing EnchantmentData::new indy from getBookEnchantmentRecipes
        InvokeDynamicInsnNode edNewIndy = null;
        for (AbstractInsnNode n = getBook.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "apply".equals(idy.name)) {
                edNewIndy = idy;
                break;
            }
        }
        if (edNewIndy == null) {
            throw new IllegalStateException("AnvilRecipeMaker.getBookEnchantmentRecipes missing EnchantmentData::new indy");
        }
        if (checkOnly) return false;

        final String ANVIL_ED = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker$EnchantmentData";
        final String ANVIL_REC = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipe";
        final String ITEM_STACK_HELPER = "mezz/jei/common/platform/IPlatformItemStackHelper";

        // 7a. Rewrite getBookEnchantmentRecipes with abort check + seenPlain dedup
        resetMethod(getBook);
        {
            InsnList il = getBook.instructions;
            // locals:
            // 0=this, 1=registry, 2=enchantments(LIST), 3=byItem(IHM), 4=result(ALIST),
            // 5=stackIt(ITER), 6=stack(ITEM_STACK), 7=item(ITEM), 8=candidates(LIST),
            // 9=leftInput(LIST), 10=i(I), 11=cSize(I), 12=ed(ANVIL_ED), 13=books(LIST),
            // 14=outputs(LIST), 15=seenPlain(IHM)
            LabelNode lStackLoop = new LabelNode();
            LabelNode lNotPlainDup = new LabelNode();
            LabelNode lUseAll = new LabelNode();
            LabelNode lHaveCand = new LabelNode();
            LabelNode lCandLoop = new LabelNode();
            LabelNode lCandNext = new LabelNode();
            LabelNode lHaveLeft = new LabelNode();
            LabelNode lAbort = new LabelNode();
            LabelNode lDone = new LabelNode();

            Object[] stackLoopLocs = new Object[]{
                ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER,
                Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
                Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, IHM
            };
            Object[] itemLocs = new Object[]{
                ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER,
                ITEM_STACK, ITEM, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
                Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, IHM
            };
            Object[] candLocs = new Object[]{
                ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER,
                ITEM_STACK, ITEM, LIST, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
                Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, IHM
            };
            Object[] candLoopLocs = new Object[]{
                ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER,
                ITEM_STACK, ITEM, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, IHM
            };
            Object[] haveLeftLocs = new Object[]{
                ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER,
                ITEM_STACK, ITEM, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER,
                ANVIL_ED, LIST, LIST, IHM
            };

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ENCHANTMENT", "L" + RES_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/RegistryUtil", "getRegistry",
                "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "listElements", "()L" + STREAM + ";", true));
            il.add(new InvokeDynamicInsnNode(edNewIndy.name, edNewIndy.desc, edNewIndy.bsm, edNewIndy.bsmArgs));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "map", "(L" + FUNC + ";)L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "toList", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ANVIL_MAKER, "oalgo$indexByItem", "(L" + LIST + ";)L" + IHM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MAKER, "ingredientManager", "L" + I_ING_MGR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ING_MGR, "getAllItemStacks", "()L" + COLL + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lStackLoop);
            il.add(fullFrame(stackLoopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAbort));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lStackLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEnchantable", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lStackLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            // Dedup identical unpatched base ItemStacks by Item (custom-patched variants still run)
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isComponentsPatchEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotPlainDup));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lStackLoop));

            il.add(lNotPlainDup);
            il.add(fullFrame(itemLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "ENCHANTED_BOOK", "L" + ITEM + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lUseAll));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ANVIL_MAKER, "oalgo$hasCustomEnchantmentSupport", "(L" + ITEM + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lUseAll));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lStackLoop));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHaveCand));

            il.add(lUseAll);
            il.add(fullFrame(itemLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(lHaveCand);
            il.add(fullFrame(candLocs, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            il.add(lCandLoop);
            il.add(fullFrame(candLoopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lStackLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ANVIL_ED));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));

            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MAKER, "itemStackHelper", "L" + ITEM_STACK_HELPER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_ED, "canEnchant",
                "(L" + ITEM_STACK_HELPER + ";L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCandNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_ED, "getEnchantedBooks", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_MAKER, "getEnchantedIngredients",
                "(L" + ITEM_STACK + ";L" + LIST + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));

            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCandNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveLeft));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(L" + OBJ + ";)L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(lHaveLeft);
            il.add(fullFrame(haveLeftLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, ANVIL_REC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ANVIL_REC, "<init>",
                "(L" + LIST + ";L" + LIST + ";L" + LIST + ";L" + IDENT + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lCandNext);
            il.add(fullFrame(candLoopLocs, new Object[]{}));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCandLoop));

            il.add(lAbort);
            il.add(fullFrame(stackLoopLocs, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lDone);
            il.add(fullFrame(stackLoopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "stream", "()L" + STREAM + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 7b. Add early abort check to lambda$getRepairRecipes$0
        {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lCont);
            guard.add(fullFrame(new Object[]{
                ANVIL_MAKER,
                "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker$RepairData",
                CONS
            }, new Object[]{}));
            repairLam.instructions.insert(guard);
        }

        addMarker(cn, "oalgo$w5FastAnvil");
        return false;
    }

    // =========================================================================
    // 8. GrindstoneRecipeMaker: abort checks + zero-stream getRepairRecipes + dedup
    // =========================================================================
    static boolean patchGrindstoneMaker(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastGrindstone")) return true;
        final String PRH = "mezz/jei/common/platform/IPlatformRecipeHelper";
        final String GM = "net/minecraft/world/inventory/GrindstoneMenu";
        final String IJEI_GRIND = "mezz/jei/api/recipe/vanilla/IJeiGrindstoneRecipe";

        MethodNode mDis = requireMethod(cn, "getDisenchantRecipes", "(L" + PRH + ";L" + GM + ";)L" + STREAM + ";");
        MethodNode mRep = requireMethod(cn, "getRepairRecipes", "(L" + PRH + ";L" + I_ING_MGR + ";L" + GM + ";)L" + STREAM + ";");
        if (checkOnly) return false;

        // 8a. Splice OalgoJeiAsyncStart.isAborted() inside getDisenchantRecipes right after enchIt.hasNext() IFEQ jump
        // Notice: getDisenchantRecipes uses explicit F_FULL frames (from v21), so inserting a label + F_FULL matching
        // the exact loop frame locals right after IFEQ is 100% frame-safe!
        AbstractInsnNode hasNextJump = null;
        for (AbstractInsnNode n = mDis.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ITER.equals(mi.owner) && "hasNext".equals(mi.name)
                    && n.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                hasNextJump = ji;
                break;
            }
        }
        if (hasNextJump == null) {
            throw new IllegalStateException("GrindstoneRecipeMaker.getDisenchantRecipes missing outer iterator loop");
        }
        {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lCont);
            guard.add(fullFrame(new Object[]{
                PRH, GM, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper",
                LIST, ALIST, IHM, IHM, ITER
            }, new Object[]{}));
            mDis.instructions.insert(hasNextJump, guard);
        }

        // 8b. Rewrite getRepairRecipes with zero-stream loop, abort check & unpatched-Item dedup
        resetMethod(mRep);
        {
            InsnList il = mRep.instructions;
            // 0=platformHelper, 1=ingredientManager, 2=grindstoneMenu, 3=out(ALIST), 4=seenPlain(IHM),
            // 5=it(ITER), 6=stack(ITEM_STACK), 7=item(ITEM), 8=top(ITEM_STACK), 9=bottom(ITEM_STACK),
            // 10=uid(IDENT), 11=rec(IJEI_GRIND)
            LabelNode lLoop = new LabelNode();
            LabelNode lNotDup = new LabelNode();
            LabelNode lAbort = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] loopLocs = new Object[]{PRH, I_ING_MGR, GM, ALIST, IHM, ITER};
            Object[] itemLocs = new Object[]{PRH, I_ING_MGR, GM, ALIST, IHM, ITER, ITEM_STACK, ITEM};

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ING_MGR, "getAllItemStacks", "()L" + COLL + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAbort));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isDamageableItem", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isComponentsPatchEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotDup));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lLoop));

            il.add(lNotDup);
            il.add(fullFrame(itemLocs, new Object[]{}));
            // Match vanilla behavior: copy stack, setDamageValue(maxDamage * 3 / 4), make top & bottom copies
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getMaxDamage", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.IDIV));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "setDamageValue", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new LdcInsnNode("/grindstone.self_repair."));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDescriptionId", "()L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "concat", "(L" + STR + ";)L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/library/util/ResourceLocationUtil", "sanitizePath",
                "(L" + STR + ";)L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENT, "withDefaultNamespace", "(L" + STR + ";)L" + IDENT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GRIND_MAKER, "getGrindstoneRecipe",
                "(L" + PRH + ";L" + GM + ";L" + ITEM_STACK + ";L" + ITEM_STACK + ";L" + IDENT + ";)L" + IJEI_GRIND + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lAbort);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "stream", "()L" + STREAM + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, "oalgo$w5FastGrindstone");
        return false;
    }

    // =========================================================================
    // 9. jeresources/entry/DungeonEntry: cached drops + O(N) single-pass getItems
    // =========================================================================
    static boolean patchDungeonEntry(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastDungeon")) return true;
        final String IFOCUS = "mezz/jei/api/recipe/IFocus";
        final String LOOT_DROP = "jeresources/api/drop/LootDrop";
        MethodNode mGetStacks = requireMethod(cn, "getItemStacks", "(L" + IFOCUS + ";)L" + LIST + ";");
        MethodNode mAmount = requireMethod(cn, "amountOfItems", "(L" + IFOCUS + ";)I");
        MethodNode mGetItems = requireMethod(cn, "getItems", "(L" + IFOCUS + ";II)L" + LIST + ";");
        MethodNode mGetDrop = requireMethod(cn, "getChestDrop", "(L" + ITEM_STACK + ";)L" + LOOT_DROP + ";");
        MethodNode mContains = requireMethod(cn, "containsItem", "(L" + ITEM_STACK + ";)Z");
        if (checkOnly) return false;

        if (!hasField(cn, "oalgo$cachedAllStacks")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT,
                "oalgo$cachedAllStacks", "L" + LIST + ";", null, null));
        }

        // Helper: private List oalgo$getAllStacks()
        MethodNode mAll = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getAllStacks", "()L" + LIST + ";", null, null);
        {
            InsnList il = mAll.instructions;
            LabelNode lBuild = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DUNGEON_ENTRY, "oalgo$cachedAllStacks", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lBuild);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DUNGEON_ENTRY, "drops", "L" + SET + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, LIST, SET, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LOOT_DROP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LOOT_DROP, "item", "L" + ITEM_STACK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, LIST, SET, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, DUNGEON_ENTRY, "oalgo$cachedAllStacks", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mAll);

        // Helper: private List oalgo$getMatchingStacks(IFocus focus)
        MethodNode mMatch = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getMatchingStacks",
            "(L" + IFOCUS + ";)L" + LIST + ";", null, null);
        {
            InsnList il = mMatch.instructions;
            // 0=this, 1=focus, 2=all(LIST), 3=focusStack(ITEM_STACK), 4=focusCount(I), 5=out(ALIST), 6=i(I), 7=n(I), 8=s(ITEM_STACK), 9=cmp(ITEM_STACK)
            LabelNode lFilter = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lUseCopy = new LabelNode();
            LabelNode lCompare = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DUNGEON_ENTRY, "oalgo$getAllStacks", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFilter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lFilter);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, IFOCUS, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IFOCUS, "getTypedValue", "()L" + I_TYPED + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_TYPED, "getIngredient", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            Object[] loopLocs = new Object[]{DUNGEON_ENTRY, IFOCUS, LIST, ITEM_STACK, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFLE, lUseCopy));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCompare));

            il.add(lUseCopy);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, IFOCUS, LIST, ITEM_STACK, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "jeresources/api/util/ItemHelper", "copyStackWithSize",
                "(L" + ITEM_STACK + ";I)L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(lCompare);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, IFOCUS, LIST, ITEM_STACK, Opcodes.INTEGER, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK, ITEM_STACK}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItem",
                "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lNext);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mMatch);

        // getItemStacks(IFocus): defensive shallow copy of cached list when focus==null, direct when filtered
        resetMethod(mGetStacks);
        {
            InsnList il = mGetStacks.instructions;
            LabelNode lNonNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DUNGEON_ENTRY, "oalgo$getAllStacks", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(L" + COLL + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNonNull);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, IFOCUS}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DUNGEON_ENTRY, "oalgo$getMatchingStacks",
                "(L" + IFOCUS + ";)L" + LIST + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // amountOfItems(IFocus): O(1) when focus==null
        resetMethod(mAmount);
        {
            InsnList il = mAmount.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DUNGEON_ENTRY, "oalgo$getMatchingStacks",
                "(L" + IFOCUS + ";)L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // getItems(IFocus, int slot, int slots): single-pass strided loop
        resetMethod(mGetItems);
        {
            InsnList il = mGetItems.instructions;
            // 0=this, 1=focus, 2=slot(I), 3=slots(I), 4=all(LIST), 5=total(I), 6=out(ALIST), 7=idx(I), 8=s(ITEM_STACK)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locs = new Object[]{DUNGEON_ENTRY, IFOCUS, Opcodes.INTEGER, Opcodes.INTEGER, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DUNGEON_ENTRY, "oalgo$getMatchingStacks",
                "(L" + IFOCUS + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFLE, lDone));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFLT, lDone));

            il.add(lLoop);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lNext);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // getChestDrop: zero-stream loop
        resetMethod(mGetDrop);
        {
            InsnList il = mGetDrop.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DUNGEON_ENTRY, "drops", "L" + SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lLoop);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, ITEM_STACK, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LOOT_DROP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LOOT_DROP, "item", "L" + ITEM_STACK + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItem",
                "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lDone);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, ITEM_STACK, ITER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // containsItem: zero-stream loop
        resetMethod(mContains);
        {
            InsnList il = mContains.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DUNGEON_ENTRY, "drops", "L" + SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(lLoop);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, ITEM_STACK, ITEM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LOOT_DROP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LOOT_DROP, "item", "L" + ITEM_STACK + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lDone);
            il.add(fullFrame(new Object[]{DUNGEON_ENTRY, ITEM_STACK, ITEM, ITER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        addMarker(cn, "oalgo$w5FastDungeon");
        return false;
    }

    // =========================================================================
    // 10. jeresources/jei/dungeon/DungeonCategory: hoist focus & DungeonTooltip
    // =========================================================================
    static boolean patchDungeonCategory(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastDungeonCat")) return true;
        final String RLB = "mezz/jei/api/gui/builder/IRecipeLayoutBuilder";
        final String RSB = "mezz/jei/api/gui/builder/IRecipeSlotBuilder";
        final String FG = "mezz/jei/api/recipe/IFocusGroup";
        final String IFOCUS = "mezz/jei/api/recipe/IFocus";
        final String DT = "jeresources/jei/dungeon/DungeonTooltip";
        final String DW = "jeresources/jei/dungeon/DungeonWrapper";
        final String ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
        MethodNode mSet = requireMethod(cn, "setRecipe", "(L" + RLB + ";L" + DUNGEON_ENTRY + ";L" + FG + ";)V");
        if (checkOnly) return false;

        resetMethod(mSet);
        {
            InsnList il = mSet.instructions;
            // 0=this, 1=builder, 2=recipe, 3=focuses, 4=x(I), 5=y(I), 6=focus(IFocus), 7=slots(I), 8=tooltip(DT), 9=i(I), 10=maxX(I)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] loopLocs = new Object[]{DUNGEON_CAT, RLB, DUNGEON_ENTRY, FG, Opcodes.INTEGER, Opcodes.INTEGER, IFOCUS, Opcodes.INTEGER, DT, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 44));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/constants/VanillaTypes", "ITEM_STACK",
                "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FG, "getFocuses", "(L" + I_TYPE + ";)L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "findFirst", "()L" + OPT + ";", true));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "orElse", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, IFOCUS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DUNGEON_ENTRY, "amountOfItems", "(L" + IFOCUS + ";)I", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DUNGEON_CAT, "ITEMS_PER_PAGE", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(new TypeInsnNode(Opcodes.NEW, DT));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DT, "<init>", "(L" + DUNGEON_ENTRY + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DUNGEON_CAT, "SPACING_X", "I"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "jeresources/config/Settings", "ITEMS_PER_ROW", "I"));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROLE, "OUTPUT", "L" + ROLE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RLB, "addSlot", "(L" + ROLE + ";II)L" + RSB + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RSB, "addRichTooltipCallback",
                "(Lmezz/jei/api/gui/ingredient/IRecipeSlotRichTooltipCallback;)L" + RSB + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DUNGEON_ENTRY, "getItems", "(L" + IFOCUS + ";II)L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RSB, "addItemStacks",
                "(L" + LIST + ";)Lmezz/jei/api/gui/builder/IIngredientAcceptor;", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DUNGEON_CAT, "SPACING_X", "I"));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNext));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DUNGEON_CAT, "SPACING_Y", "I"));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(lNext);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, DUNGEON_CAT, "recipeCategoryExtension",
                "Lmezz/jei/api/recipe/category/extensions/IRecipeCategoryExtension;"));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, DW));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DW, "resetLid", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        addMarker(cn, "oalgo$w5FastDungeonCat");
        return false;
    }

    // =========================================================================
    // 11. IngredientFilter: O(1) cache check before lowercase + cached unfiltered list
    // =========================================================================
    static boolean patchIngredientFilter(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5FastFilter")) return true;
        MethodNode mInv = requireMethod(cn, "invalidateCache", "()V");
        MethodNode mGetElems = requireMethod(cn, "getElements", "()L" + LIST + ";");
        MethodNode mLam0 = requireMethod(cn, "lambda$new$0", "(L" + STR + ";L" + STR + ";)V");
        if (checkOnly) return false;

        if (!hasField(cn, "oalgo$cachedAllVisible")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$cachedAllVisible", "L" + LIST + ";", null, null));
        }

        // private void oalgo$invalidateFilterOnly(): clears ONLY ingredientListCached (preserves oalgo$cachedAllVisible)
        MethodNode mInvFilterOnly = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$invalidateFilterOnly", "()V", null, null);
        mInvFilterOnly.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mInvFilterOnly.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mInvFilterOnly.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_FILTER, "ingredientListCached", "L" + LIST + ";"));
        mInvFilterOnly.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mInvFilterOnly);

        // invalidateCache(): clears BOTH ingredientListCached & oalgo$cachedAllVisible
        resetMethod(mInv);
        mInv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mInv.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mInv.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_FILTER, "ingredientListCached", "L" + LIST + ";"));
        mInv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mInv.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mInv.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_FILTER, "oalgo$cachedAllVisible", "L" + LIST + ";"));
        mInv.instructions.add(new InsnNode(Opcodes.RETURN));

        // Retarget lambda$new$0 (filter text change listener) from invalidateCache -> oalgo$invalidateFilterOnly
        boolean retargeted = false;
        for (AbstractInsnNode n = mLam0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ING_FILTER.equals(mi.owner)
                    && "invalidateCache".equals(mi.name) && "()V".equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESPECIAL);
                mi.name = "oalgo$invalidateFilterOnly";
                retargeted = true;
                break;
            }
        }
        if (!retargeted) {
            throw new IllegalStateException("IngredientFilter.lambda$new$0 missing invalidateCache call");
        }

        // Helper: private List oalgo$getAllVisibleElements()
        MethodNode mAllVis = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getAllVisibleElements", "()L" + LIST + ";", null, null);
        {
            InsnList il = mAllVis.instructions;
            // 0=this, 1=cached(LIST), 2=all(COLL), 3=visible(ALIST), 4=it(ITER)/i(I), 5=elem(I_LIST_ELEM)/n(I), 6=out(ALIST)
            LabelNode lMiss = new LabelNode();
            LabelNode lVisLoop = new LabelNode();
            LabelNode lVisDone = new LabelNode();
            LabelNode lWrapLoop = new LabelNode();
            LabelNode lWrapDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_FILTER, "oalgo$cachedAllVisible", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_FILTER, "elementSearch", "L" + I_ELEM_SEARCH + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM_SEARCH, "getAllIngredients", "()L" + COLL + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(lVisLoop);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST, COLL, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lVisDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_LIST_ELEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_LIST_ELEM, "isVisible", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lVisLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lVisLoop));

            il.add(lVisDone);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST, COLL, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_FILTER, "ingredientComparator", "L" + COMP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "sort", "(L" + COMP + ";)V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(lWrapLoop);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST, COLL, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ALIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lWrapDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new TypeInsnNode(Opcodes.NEW, ING_ELEM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "get", "(I)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_LIST_ELEM));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_LIST_ELEM, "getTypedIngredient", "()L" + I_TYPED + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_ELEM, "<init>", "(L" + I_TYPED + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lWrapLoop));

            il.add(lWrapDone);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST, COLL, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ALIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "unmodifiableList", "(L" + LIST + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_FILTER, "oalgo$cachedAllVisible", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mAllVis);

        // Helper: private static List oalgo$wrapTypedStream(Stream)
        MethodNode mWrap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$wrapTypedStream", "(L" + STREAM + ";)L" + LIST + ";", null, null);
        {
            InsnList il = mWrap.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lLoop);
            il.add(fullFrame(new Object[]{STREAM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, ING_ELEM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_TYPED));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_ELEM, "<init>", "(L" + I_TYPED + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fullFrame(new Object[]{STREAM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "unmodifiableList", "(L" + LIST + ";)L" + LIST + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mWrap);

        // Rewrite getElements(): check ingredientListCached BEFORE toLowercaseWithLocale, fast empty path
        resetMethod(mGetElems);
        {
            InsnList il = mGetElems.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lBlank = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_FILTER, "updateDirtyState", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_FILTER, "ingredientListCached", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_FILTER, "filterTextSource", "L" + I_FILTER_SRC + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_FILTER_SRC, "getFilterText", "()L" + STR + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lBlank));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "isBlank", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lBlank));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/Translator", "toLowercaseWithLocale",
                "(L" + STR + ";)L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_FILTER, "getIngredientListUncached",
                "(L" + STR + ";)L" + STREAM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING_FILTER, "oalgo$wrapTypedStream",
                "(L" + STREAM + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_FILTER, "ingredientListCached", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lBlank);
            il.add(fullFrame(new Object[]{ING_FILTER, LIST, STR}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_FILTER, "oalgo$getAllVisibleElements", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_FILTER, "ingredientListCached", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, "oalgo$w5FastFilter");
        return false;
    }

    // =========================================================================
    // 12. IngredientGrid: zero-alloc per-frame rendering/hover/tooltip/tick loops
    // =========================================================================
    static boolean patchIngredientGrid(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5ZeroAllocGrid")) return true;
        MethodNode mDrawContents = requireMethod(cn, "drawContents", "(L" + MC + ";L" + GUI_G + ";Z)V");
        MethodNode mGetHl = requireMethod(cn, "getHighlightedSlot", "(L" + MC + ";II)L" + OPT + ";");
        MethodNode mDrawTip = requireMethod(cn, "drawTooltips", "(L" + MC + ";L" + GUI_G + ";)V");
        MethodNode mMouseOver = requireMethod(cn, "isMouseOver", "(DD)Z");
        MethodNode mTick = requireMethod(cn, "tick", "()V");
        MethodNode mFocused = requireMethod(cn, "getFocusedSlot", "()L" + OPT + ";");
        MethodNode mHasRoom = requireMethod(cn, "hasRoom", "()Z");
        if (checkOnly) return false;

        final String DEL_HANDLER = "mezz/jei/gui/input/handlers/DeleteItemInputHandler";
        final String DRAW_STATIC = "mezz/jei/api/gui/drawable/IDrawableStatic";
        final String PLAT_SCREEN = "mezz/jei/common/platform/IPlatformScreenHelper";
        final String CTP = "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipPositioner";
        final String BAWTP = "net/minecraft/client/gui/screens/inventory/tooltip/BelowOrAboveWidgetTooltipPositioner";

        // Helper 12a: private IngredientListSlot oalgo$findFocusedSlot()
        MethodNode mFindFocused = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$findFocusedSlot", "()L" + SLOT + ";", null, null);
        {
            InsnList il = mFindFocused.instructions;
            // 0=this, 1=sel(I_ELEM), 2=slots(LIST), 3=i(I), 4=n(I), 5=slot(SLOT), 6=opt(OPT)
            LabelNode lNull = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            Object[] loopLocs = new Object[]{ING_GRID, I_ELEM, LIST, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "selectedElement", "L" + I_ELEM + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM, "isVisible", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "getAllSlots", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getOptionalElement", "()L" + OPT + ";", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "orElse", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNext);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lNull);
            il.add(fullFrame(new Object[]{ING_GRID, I_ELEM}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mFindFocused);

        // Helper 12b: private IngredientListSlot oalgo$findHighlightedSlot(Minecraft, int mouseX, int mouseY)
        MethodNode mFindHl = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$findHighlightedSlot",
            "(L" + MC + ";II)L" + SLOT + ";", null, null);
        {
            InsnList il = mFindHl.instructions;
            // 0=this, 1=mc, 2=mx(I), 3=my(I), 4=focused(SLOT), 5=slots(LIST), 6=i(I), 7=n(I), 8=slot(SLOT)
            LabelNode lNotFocused = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lNull = new LabelNode();
            Object[] loopLocs = new Object[]{ING_GRID, MC, Opcodes.INTEGER, Opcodes.INTEGER, SLOT, LIST, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "oalgo$findFocusedSlot", "()L" + SLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNotFocused));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNotFocused);
            il.add(fullFrame(new Object[]{ING_GRID, MC, Opcodes.INTEGER, Opcodes.INTEGER, SLOT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_GRID, "isMouseOver", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "deleteItemHandler", "L" + DEL_HANDLER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEL_HANDLER, "shouldDeleteItemOnClick", "(L" + MC + ";DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNull));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "getAllSlots", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            // slot.isMouseOver(mx, my) checks element != null && area.contains(mx, my) with zero Optional alloc!
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isMouseOver", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNext);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lNull);
            il.add(fullFrame(new Object[]{ING_GRID, MC, Opcodes.INTEGER, Opcodes.INTEGER, SLOT}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mFindHl);

        // 12c. getFocusedSlot -> Optional.ofNullable(oalgo$findFocusedSlot())
        resetMethod(mFocused);
        mFocused.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mFocused.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "oalgo$findFocusedSlot", "()L" + SLOT + ";", false));
        mFocused.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "ofNullable", "(L" + OBJ + ";)L" + OPT + ";", false));
        mFocused.instructions.add(new InsnNode(Opcodes.ARETURN));

        // 12d. getHighlightedSlot -> Optional.ofNullable(oalgo$findHighlightedSlot(mc, mx, my))
        resetMethod(mGetHl);
        mGetHl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mGetHl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mGetHl.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mGetHl.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mGetHl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "oalgo$findHighlightedSlot",
            "(L" + MC + ";II)L" + SLOT + ";", false));
        mGetHl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "ofNullable", "(L" + OBJ + ";)L" + OPT + ";", false));
        mGetHl.instructions.add(new InsnNode(Opcodes.ARETURN));

        // 12e. drawContents: zero-stream, zero-Optional, zero-lambda
        resetMethod(mDrawContents);
        {
            InsnList il = mDrawContents.instructions;
            // 0=this, 1=mc, 2=gui, 3=drawBg(I), 4=mx(I), 5=my(I), 6=slotBg(DRAW_STATIC)/hl(SLOT),
            // 7=slots(LIST)/screenHelper(PLAT_SCREEN), 8=i(I), 9=n(I), 10=slot(SLOT), 11=area(RECT)
            LabelNode lBgLoop = new LabelNode();
            LabelNode lBgNext = new LabelNode();
            LabelNode lAfterBg = new LabelNode();
            LabelNode lRender = new LabelNode();
            LabelNode lRet = new LabelNode();
            Object[] bgLocs = new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, DRAW_STATIC, LIST, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_G, "mouseX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_G, "mouseY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterBg));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/Internal", "getTextures",
                "()Lmezz/jei/common/gui/textures/Textures;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/gui/textures/Textures", "getSlot",
                "()L" + DRAW_STATIC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "getAllSlots", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));

            il.add(lBgLoop);
            il.add(fullFrame(bgLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterBg));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lBgNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getArea", "()L" + RECT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "x", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "y", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DRAW_STATIC, "draw", "(L" + GUI_G + ";II)V", true));
            il.add(lBgNext);
            il.add(fullFrame(bgLocs, new Object[]{}));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBgLoop));

            il.add(lAfterBg);
            il.add(fullFrame(new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "oalgo$findHighlightedSlot",
                "(L" + MC + ";II)L" + SLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRender));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/common/platform/Services", "PLATFORM",
                "Lmezz/jei/common/platform/IPlatformHelper;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformHelper", "getScreenHelper",
                "()L" + PLAT_SCREEN + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getArea", "()L" + RECT + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLAT_SCREEN, "getSlotHighlightBackSprite",
                "()L" + IDENT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING_GRID, "drawHighlight",
                "(L" + GUI_G + ";L" + RECT + ";L" + IDENT + ";)V", false));

            il.add(lRender);
            il.add(fullFrame(new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SLOT, PLAT_SCREEN}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "render", "(L" + GUI_G + ";)V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getArea", "()L" + RECT + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PLAT_SCREEN, "getSlotHighlightFrontSprite",
                "()L" + IDENT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING_GRID, "drawHighlight",
                "(L" + GUI_G + ";L" + RECT + ";L" + IDENT + ";)V", false));

            il.add(lRet);
            il.add(fullFrame(new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SLOT, PLAT_SCREEN}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 12f. drawTooltips: zero-stream, zero-lambda
        resetMethod(mDrawTip);
        {
            InsnList il = mDrawTip.instructions;
            // 0=this, 1=mc, 2=gui, 3=mx(I), 4=my(I), 5=focused(SLOT), 6=opt(OPT)/slots(LIST),
            // 7=area(RECT)/i(I), 8=n(I), 9=slot(SLOT), 10=opt2(OPT)
            LabelNode lNotFocused = new LabelNode();
            LabelNode lScanSlots = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lRet = new LabelNode();
            Object[] loopLocs = new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, SLOT, LIST, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_G, "mouseX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_G, "mouseY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "oalgo$findFocusedSlot", "()L" + SLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNotFocused));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getOptionalElement", "()L" + OPT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getArea", "()L" + RECT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_ELEM));
            il.add(new TypeInsnNode(Opcodes.NEW, BAWTP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "toScreenRectangle",
                "()Lnet/minecraft/client/gui/navigation/ScreenRectangle;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BAWTP, "<init>",
                "(Lnet/minecraft/client/gui/navigation/ScreenRectangle;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "drawTooltip",
                "(L" + GUI_G + ";IIL" + I_ELEM + ";L" + CTP + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lNotFocused);
            il.add(fullFrame(new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, SLOT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_GRID, "isMouseOver", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "deleteItemHandler", "L" + DEL_HANDLER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEL_HANDLER, "shouldDeleteItemOnClick", "(L" + MC + ";DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lScanSlots));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "deleteItemHandler", "L" + DEL_HANDLER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEL_HANDLER, "drawTooltips", "(L" + GUI_G + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lScanSlots);
            il.add(fullFrame(new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, SLOT}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "getAllSlots", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));

            il.add(lLoop);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.I2D));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isMouseOver", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getOptionalElement", "()L" + OPT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_ELEM));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_GRID, "drawTooltip",
                "(L" + GUI_G + ";IIL" + I_ELEM + ";L" + CTP + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lNext);
            il.add(fullFrame(loopLocs, new Object[]{}));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lRet);
            il.add(fullFrame(new Object[]{ING_GRID, MC, GUI_G, Opcodes.INTEGER, Opcodes.INTEGER, SLOT}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 12g. isMouseOver(double, double): plain loop over guiExclusionAreas
        resetMethod(mMouseOver);
        {
            InsnList il = mMouseOver.instructions;
            // 0=this, 1-2=mx(D), 3-4=my(D), 5=ex(SET), 6=it(ITER)
            LabelNode lFalse = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lTrue = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "area", "L" + RECT + ";"));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "contains", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "guiExclusionAreas", "L" + SET + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lLoop);
            il.add(fullFrame(new Object[]{ING_GRID, Opcodes.DOUBLE, Opcodes.DOUBLE, SET, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECT));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "contains", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lTrue);
            il.add(fullFrame(new Object[]{ING_GRID, Opcodes.DOUBLE, Opcodes.DOUBLE, SET}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fullFrame(new Object[]{ING_GRID, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // 12h. tick(): zero-stream indexed loop
        resetMethod(mTick);
        {
            InsnList il = mTick.instructions;
            // 0=this, 1=slots(LIST), 2=i(I), 3=n(I), 4=slot(SLOT), 5=opt(OPT)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locs = new Object[]{ING_GRID, LIST, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "getAllSlots", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            il.add(lLoop);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getOptionalElement", "()L" + OPT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_ELEM));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM, "tick", "()V", true));
            il.add(lNext);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 12i. hasRoom(): zero-stream indexed loop
        resetMethod(mHasRoom);
        {
            InsnList il = mHasRoom.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            Object[] locs = new Object[]{ING_GRID, LIST, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "area", "L" + RECT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_GRID, "ingredientListRenderer", "L" + ING_RENDERER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_RENDERER, "getAllSlots", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            il.add(lLoop);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNext);
            il.add(fullFrame(locs, new Object[]{}));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lFalse);
            il.add(fullFrame(new Object[]{ING_GRID}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        addMarker(cn, "oalgo$w5ZeroAllocGrid");
        return false;
    }

    // =========================================================================
    // 13. IngredientListRenderer: zero-lambda addRenderElement, RandomAccess set(), indexed render()
    // =========================================================================
    static boolean patchIngredientListRenderer(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5ZeroAllocRenderer")) return true;
        MethodNode mAddRE = requireMethod(cn, "addRenderElement", "(L" + SLOT + ";)V");
        MethodNode mSet = requireMethod(cn, "set", "(IL" + LIST + ";)V");
        MethodNode mRender = requireMethod(cn, "render", "(L" + GUI_G + ";)V");
        if (checkOnly) return false;

        final String LMM = "mezz/jei/common/collect/ListMultiMap";
        final String BRE = "mezz/jei/api/ingredients/rendering/BatchRenderElement";
        final String IDRAW = "mezz/jei/api/gui/drawable/IDrawable";

        // Helper 13a: private void oalgo$addRenderElementDirect(IngredientListSlot, IElement)
        MethodNode mDirect = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$addRenderElementDirect",
            "(L" + SLOT + ";L" + I_ELEM + ";)V", null, null);
        {
            InsnList il = mDirect.instructions;
            // 0=this, 1=slot, 2=elem, 3=typed, 4=type, 5=renderArea, 6=overlay
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM, "getTypedIngredient", "()L" + I_TYPED + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_TYPED, "getType", "()L" + I_TYPE + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getRenderArea", "()L" + RECT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "renderElementsByType", "L" + LMM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, BRE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_TYPED, "getIngredient", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "x", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "y", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BRE, "<init>", "(L" + OBJ + ";II)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LMM, "put", "(L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM, "createRenderOverlay", "()L" + IDRAW + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "renderOverlays", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "x", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "y", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/gui/elements/OffsetDrawable", "create",
                "(L" + IDRAW + ";II)L" + IDRAW + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRet);
            il.add(fullFrame(new Object[]{ING_RENDERER, SLOT, I_ELEM, I_TYPED, I_TYPE, RECT, IDRAW}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mDirect);

        // 13b. addRenderElement(IngredientListSlot): zero lambda
        resetMethod(mAddRE);
        {
            InsnList il = mAddRE.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getOptionalElement", "()L" + OPT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_ELEM));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_RENDERER, "oalgo$addRenderElementDirect",
                "(L" + SLOT + ";L" + I_ELEM + ";)V", false));
            il.add(lRet);
            il.add(fullFrame(new Object[]{ING_RENDERER, SLOT, OPT}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 13c. set(int startIndex, List<IElement<?>> ingredientList): RandomAccess indexed fast path + direct addRenderElement
        resetMethod(mSet);
        {
            InsnList il = mSet.instructions;
            // 0=this, 1=startIndex(I), 2=list(LIST), 3=slots(LIST), 4=slotCount(I), 5=i(I),
            // 6=elemIdx(I)/it(LIST_ITER), 7=elemCount(I), 8=slot(SLOT), 9=elem(I_ELEM)
            LabelNode lSlow = new LabelNode();
            LabelNode lFastLoop = new LabelNode();
            LabelNode lFastUnblocked = new LabelNode();
            LabelNode lFastVisScan = new LabelNode();
            LabelNode lFastClear = new LabelNode();
            LabelNode lFastNext = new LabelNode();
            LabelNode lSlowLoop = new LabelNode();
            LabelNode lSlowUnblocked = new LabelNode();
            LabelNode lSlowVisScan = new LabelNode();
            LabelNode lSlowClear = new LabelNode();
            LabelNode lSlowNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            Object[] fastLocs = new Object[]{ING_RENDERER, Opcodes.INTEGER, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] fastSlotLocs = new Object[]{ING_RENDERER, Opcodes.INTEGER, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, SLOT};
            Object[] slowLocs = new Object[]{ING_RENDERER, Opcodes.INTEGER, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, LIST_ITER};
            Object[] slowSlotLocs = new Object[]{ING_RENDERER, Opcodes.INTEGER, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, LIST_ITER, Opcodes.TOP, SLOT};

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_RENDERER, "blocked", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "renderElementsByType", "L" + LMM + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LMM, "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "renderOverlays", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "clear", "()V", true));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "slots", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/RandomAccess"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));

            // Fast path: RandomAccess list (ArrayList / List.of / unmodifiableList(ArrayList))
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(lFastLoop);
            il.add(fullFrame(fastLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFastUnblocked));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "blocked", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_RENDERER, "blocked", "I"));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFastNext));

            il.add(lFastUnblocked);
            il.add(lFastVisScan);
            il.add(fullFrame(fastSlotLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFastClear));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new IincInsnNode(6, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_ELEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM, "isVisible", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFastVisScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "setElement", "(L" + I_ELEM + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_RENDERER, "oalgo$addRenderElementDirect",
                "(L" + SLOT + ";L" + I_ELEM + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFastNext));

            il.add(lFastClear);
            il.add(fullFrame(fastSlotLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "clear", "()V", false));

            il.add(lFastNext);
            il.add(fullFrame(fastLocs, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFastLoop));

            // Fallback path for non-RandomAccess list
            il.add(lSlow);
            il.add(fullFrame(new Object[]{ING_RENDERER, Opcodes.INTEGER, LIST, LIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "listIterator", "(I)L" + LIST_ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lSlowLoop);
            il.add(fullFrame(slowLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "isBlocked", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlowUnblocked));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "blocked", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ING_RENDERER, "blocked", "I"));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSlowNext));

            il.add(lSlowUnblocked);
            il.add(lSlowVisScan);
            il.add(fullFrame(slowSlotLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST_ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlowClear));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST_ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, I_ELEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_ELEM, "isVisible", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlowVisScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "setElement", "(L" + I_ELEM + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_RENDERER, "oalgo$addRenderElementDirect",
                "(L" + SLOT + ";L" + I_ELEM + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSlowNext));

            il.add(lSlowClear);
            il.add(fullFrame(slowSlotLocs, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "clear", "()V", false));

            il.add(lSlowNext);
            il.add(fullFrame(slowLocs, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSlowLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{ING_RENDERER, Opcodes.INTEGER, LIST, LIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 13d. render(GuiGraphicsExtractor): skip empty overlay iterator allocation
        resetMethod(mRender);
        {
            InsnList il = mRender.instructions;
            // 0=this, 1=gui, 2=it(ITER)/overlays(LIST), 3=i(I), 4=n(I)
            LabelNode lBatches = new LabelNode();
            LabelNode lBatchLoop = new LabelNode();
            LabelNode lOverlays = new LabelNode();
            LabelNode lOvLoop = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "searchable", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lBatches));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/Internal", "getClientToggleState",
                "()Lmezz/jei/common/config/IClientToggleState;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/config/IClientToggleState",
                "isEditModeEnabled", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lBatches));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_RENDERER, "renderEditMode", "(L" + GUI_G + ";)V", false));

            il.add(lBatches);
            il.add(fullFrame(new Object[]{ING_RENDERER, GUI_G}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "renderElementsByType", "L" + LMM + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LMM, "entrySet", "()L" + SET + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(lBatchLoop);
            il.add(fullFrame(new Object[]{ING_RENDERER, GUI_G, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOverlays));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_RENDERER, "renderBatch",
                "(L" + GUI_G + ";Ljava/util/Map$Entry;)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBatchLoop));

            il.add(lOverlays);
            il.add(fullFrame(new Object[]{ING_RENDERER, GUI_G}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_RENDERER, "renderOverlays", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            il.add(lOvLoop);
            il.add(fullFrame(new Object[]{ING_RENDERER, GUI_G, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDRAW));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDRAW, "draw", "(L" + GUI_G + ";)V", true));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOvLoop));

            il.add(lRet);
            il.add(fullFrame(new Object[]{ING_RENDERER, GUI_G}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        addMarker(cn, "oalgo$w5ZeroAllocRenderer");
        return false;
    }

    // =========================================================================
    // 14. IngredientGridWithNavigation: zero-stream isMouseOver & isResizeExcluded
    // =========================================================================
    static boolean patchIngredientGridWithNavigation(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5ZeroAllocNav")) return true;
        MethodNode mMouseOver = requireMethod(cn, "isMouseOver", "(DD)Z");
        MethodNode mResEx = requireMethod(cn, "isResizeExcluded", "(DD)Z");
        if (checkOnly) return false;

        final String RESIZER = "mezz/jei/gui/overlay/ingredients/IngredientGridResizer";
        final String PT2I = "mezz/jei/common/util/ImmutablePoint2i";

        // 14a. isMouseOver(double, double)
        resetMethod(mMouseOver);
        {
            InsnList il = mMouseOver.instructions;
            LabelNode lInBounds = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lTrue = new LabelNode();
            LabelNode lFalse = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ING_NAV, "updateLayoutIfDirty", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_NAV, "active", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_NAV, "backgroundArea", "L" + RECT + ";"));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "contains", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lInBounds));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_NAV, "resizer", "L" + RESIZER + ";"));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESIZER, "isOverResizeHandle", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

            il.add(lInBounds);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_NAV, "guiExclusionAreas", "L" + SET + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE, SET, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECT));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "contains", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lTrue);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lFalse);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // 14b. isResizeExcluded(double, double)
        resetMethod(mResEx);
        {
            InsnList il = mResEx.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lCheckPt = new LabelNode();
            LabelNode lTrue = new LabelNode();
            LabelNode lFalse = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_NAV, "guiExclusionAreas", "L" + SET + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCheckPt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE, SET, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckPt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECT));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT, "contains", "(DD)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lCheckPt);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ING_NAV, "mouseExclusionPoint", "L" + PT2I + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PT2I, "x", "()I", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new InsnNode(Opcodes.D2I));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PT2I, "y", "()I", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new InsnNode(Opcodes.D2I));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));

            il.add(lTrue);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lFalse);
            il.add(fullFrame(new Object[]{ING_NAV, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        addMarker(cn, "oalgo$w5ZeroAllocNav");
        return false;
    }

    // =========================================================================
    // 15. FilterTextSource: 75 ms search typing debounce helpers
    // =========================================================================
    static boolean patchFilterTextSource(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5Debounce")) return true;
        MethodNode mSet = requireMethod(cn, "setFilterText", "(L" + STR + ";)Z");
        if (checkOnly) return false;

        if (!hasField(cn, "oalgo$pendingText")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$pendingText", "L" + STR + ";", null, null));
        }
        if (!hasField(cn, "oalgo$pendingAtMs")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$pendingAtMs", "J", null, null));
        }

        // Clear any pending debounced text on direct setFilterText (zero new branches/frames!)
        InsnList clr = new InsnList();
        clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clr.add(new InsnNode(Opcodes.ACONST_NULL));
        clr.add(new FieldInsnNode(Opcodes.PUTFIELD, FILTER_SRC, "oalgo$pendingText", "L" + STR + ";"));
        mSet.instructions.insert(clr);

        // public void oalgo$setFilterTextDebounced(String text)
        MethodNode mDeb = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$setFilterTextDebounced", "(L" + STR + ";)V", null, null);
        {
            InsnList il = mDeb.instructions;
            LabelNode lNonNull = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lSchedule = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new LdcInsnNode(""));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            il.add(lNonNull);
            il.add(fullFrame(new Object[]{FILTER_SRC, STR}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_SRC, "setFilterText", "(L" + STR + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lNonEmpty);
            il.add(fullFrame(new Object[]{FILTER_SRC, STR}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_SRC, "filterText", "L" + STR + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSchedule));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, FILTER_SRC, "oalgo$pendingText", "L" + STR + ";"));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lSchedule);
            il.add(fullFrame(new Object[]{FILTER_SRC, STR}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, FILTER_SRC, "oalgo$pendingText", "L" + STR + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new LdcInsnNode(75L));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, FILTER_SRC, "oalgo$pendingAtMs", "J"));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mDeb);

        // public void oalgo$flushPending(boolean force)
        MethodNode mFlush = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$flushPending", "(Z)V", null, null);
        {
            InsnList il = mFlush.instructions;
            LabelNode lCommit = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_SRC, "oalgo$pendingText", "L" + STR + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCommit));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_SRC, "oalgo$pendingAtMs", "J"));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRet));

            il.add(lCommit);
            il.add(fullFrame(new Object[]{FILTER_SRC, Opcodes.INTEGER, STR}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, FILTER_SRC, "oalgo$pendingText", "L" + STR + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_SRC, "setFilterText", "(L" + STR + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRet);
            il.add(fullFrame(new Object[]{FILTER_SRC, Opcodes.INTEGER, STR}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mFlush);

        addMarker(cn, "oalgo$w5Debounce");
        return false;
    }

    // =========================================================================
    // 16. IngredientListOverlay: route search responder through debounce & flush on tick/dirty
    // =========================================================================
    static boolean patchIngredientListOverlay(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5DebounceOverlay")) return true;
        MethodNode ctor = null;
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name) && m.desc.contains("L" + I_FILTER_SRC + ";")) {
                ctor = m;
                break;
            }
        }
        if (ctor == null) {
            throw new IllegalStateException("IngredientListOverlay.<init> not found");
        }
        MethodNode mTick = requireMethod(cn, "tick", "()V");
        MethodNode mDirty = requireMethod(cn, "updateScreenPropertiesIfDirty", "()V");

        // Locate searchField.setResponder(...) sequence in <init>
        MethodInsnNode setRespCall = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "mezz/jei/gui/input/GuiTextFieldFilter".equals(mi.owner)
                    && "setResponder".equals(mi.name) && ("(L" + CONS + ";)V").equals(mi.desc)) {
                setRespCall = mi;
                break;
            }
        }
        if (setRespCall == null) {
            throw new IllegalStateException("IngredientListOverlay.<init> missing searchField.setResponder");
        }
        // Expect: aload_2; dup; invokestatic Objects.requireNonNull; pop; invokedynamic accept
        AbstractInsnNode nIndy = setRespCall.getPrevious();
        AbstractInsnNode nPop = nIndy != null ? nIndy.getPrevious() : null;
        AbstractInsnNode nReq = nPop != null ? nPop.getPrevious() : null;
        AbstractInsnNode nDup = nReq != null ? nReq.getPrevious() : null;
        AbstractInsnNode nLd2 = nDup != null ? nDup.getPrevious() : null;
        if (!(nIndy instanceof InvokeDynamicInsnNode) || nPop == null || nPop.getOpcode() != Opcodes.POP
                || !(nReq instanceof MethodInsnNode) || nDup == null || nDup.getOpcode() != Opcodes.DUP
                || !(nLd2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2)) {
            throw new IllegalStateException("IngredientListOverlay.<init> setResponder pattern mismatch");
        }
        if (checkOnly) return false;

        if (!hasField(cn, "oalgo$filterTextSource")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "oalgo$filterTextSource", "L" + I_FILTER_SRC + ";", null, null));
        }

        // Store filterTextSource right after super.<init>()
        MethodInsnNode superInit = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && OBJ.equals(mi.owner) && "<init>".equals(mi.name)) {
                superInit = mi;
                break;
            }
        }
        if (superInit == null) {
            throw new IllegalStateException("IngredientListOverlay.<init> missing Object.<init>");
        }
        InsnList storeField = new InsnList();
        storeField.add(new VarInsnNode(Opcodes.ALOAD, 0));
        storeField.add(new VarInsnNode(Opcodes.ALOAD, 2));
        storeField.add(new FieldInsnNode(Opcodes.PUTFIELD, LIST_OVERLAY, "oalgo$filterTextSource", "L" + I_FILTER_SRC + ";"));
        ctor.instructions.insert(superInit, storeField);

        // Replace responder arg with this::oalgo$onSearchTextChanged
        InsnList newArg = new InsnList();
        newArg.add(new VarInsnNode(Opcodes.ALOAD, 0));
        newArg.add(new InvokeDynamicInsnNode(
            "accept",
            "(L" + LIST_OVERLAY + ";)L" + CONS + ";",
            LMF_HANDLE,
            Type.getType("(L" + OBJ + ";)V"),
            new Handle(Opcodes.H_INVOKESPECIAL, LIST_OVERLAY, "oalgo$onSearchTextChanged", "(L" + STR + ";)V", false),
            Type.getType("(L" + STR + ";)V")
        ));
        ctor.instructions.insertBefore(nLd2, newArg);
        ctor.instructions.remove(nLd2);
        ctor.instructions.remove(nDup);
        ctor.instructions.remove(nReq);
        ctor.instructions.remove(nPop);
        ctor.instructions.remove(nIndy);

        // private void oalgo$onSearchTextChanged(String text)
        MethodNode mOnChg = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$onSearchTextChanged", "(L" + STR + ";)V", null, null);
        {
            InsnList il = mOnChg.instructions;
            LabelNode lOther = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LIST_OVERLAY, "oalgo$filterTextSource", "L" + I_FILTER_SRC + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FILTER_SRC));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOther));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FILTER_SRC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_SRC, "oalgo$setFilterTextDebounced", "(L" + STR + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lOther);
            il.add(fullFrame(new Object[]{LIST_OVERLAY, STR, I_FILTER_SRC}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_FILTER_SRC, "setFilterText", "(L" + STR + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRet);
            il.add(fullFrame(new Object[]{LIST_OVERLAY, STR, I_FILTER_SRC}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mOnChg);

        // private void oalgo$flushSearchDebounce(boolean force)
        MethodNode mFlush = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$flushSearchDebounce", "(Z)V", null, null);
        {
            InsnList il = mFlush.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LIST_OVERLAY, "oalgo$filterTextSource", "L" + I_FILTER_SRC + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FILTER_SRC));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FILTER_SRC));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_SRC, "oalgo$flushPending", "(Z)V", false));
            il.add(lRet);
            il.add(fullFrame(new Object[]{LIST_OVERLAY, Opcodes.INTEGER, I_FILTER_SRC}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mFlush);

        // Call oalgo$flushSearchDebounce(false) at entry of tick() (zero frame impact!)
        InsnList tickCall = new InsnList();
        tickCall.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tickCall.add(new InsnNode(Opcodes.ICONST_0));
        tickCall.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LIST_OVERLAY, "oalgo$flushSearchDebounce", "(Z)V", false));
        mTick.instructions.insert(tickCall);

        // Call oalgo$flushSearchDebounce(true) right after screenPropertiesDirty = false inside updateScreenPropertiesIfDirty()
        FieldInsnNode putDirty = null;
        for (AbstractInsnNode n = mDirty.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && LIST_OVERLAY.equals(fi.owner) && "screenPropertiesDirty".equals(fi.name)) {
                putDirty = fi;
                break;
            }
        }
        if (putDirty == null) {
            throw new IllegalStateException("IngredientListOverlay.updateScreenPropertiesIfDirty missing screenPropertiesDirty PUTFIELD");
        }
        InsnList dirtyFlush = new InsnList();
        dirtyFlush.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dirtyFlush.add(new InsnNode(Opcodes.ICONST_1));
        dirtyFlush.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LIST_OVERLAY, "oalgo$flushSearchDebounce", "(Z)V", false));
        mDirty.instructions.insert(putDirty, dirtyFlush);

        addMarker(cn, "oalgo$w5DebounceOverlay");
        return false;
    }

    // =========================================================================
    // 17. OalgoJeiAsyncStart: interrupt-free 50 ms abort-polling trampoline wait
    // =========================================================================
    static boolean patchOalgoJeiAsyncStart(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$w5CleanAsyncCancel")) return true;
        MethodNode mInvoke = requireMethod(cn, "invokePlugin",
            "(L" + CONS + ";Lmezz/jei/api/IModPlugin;)V");
        List<MethodInsnNode> joins = new ArrayList<>();
        for (AbstractInsnNode n = mInvoke.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && CF.equals(mi.owner)
                    && "join".equals(mi.name) && ("()L" + OBJ + ";").equals(mi.desc)) {
                joins.add(mi);
            }
        }
        if (joins.isEmpty()) {
            throw new IllegalStateException("OalgoJeiAsyncStart.invokePlugin missing CompletableFuture.join() calls");
        }
        if (checkOnly) return false;

        // Add private static void oalgo$awaitTrampoline(CompletableFuture future)
        MethodNode mAwait = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$awaitTrampoline", "(L" + CF + ";)V", null, null);
        {
            InsnList il = mAwait.instructions;
            // 0=future(CF), 1=ex(ExecutionException), 2=cause(Throwable)
            LabelNode lLoop = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatchTimeout = new LabelNode();
            LabelNode lCatchInt = new LabelNode();
            LabelNode lCatchExec = new LabelNode();
            LabelNode lCatchCancel = new LabelNode();
            LabelNode lCheckErr = new LabelNode();
            LabelNode lWrap = new LabelNode();
            LabelNode lCancelRet = new LabelNode();

            mAwait.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchTimeout, "java/util/concurrent/TimeoutException"));
            mAwait.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchInt, "java/lang/InterruptedException"));
            mAwait.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchExec, "java/util/concurrent/ExecutionException"));
            mAwait.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchCancel, "java/util/concurrent/CancellationException"));

            il.add(new InsnNode(Opcodes.NOP));
            il.add(lLoop);
            il.add(fullFrame(new Object[]{CF}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ASYNC_START, "CANCELLED", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCancelRet));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCancelRet));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode(50L));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TU, "MILLISECONDS", "L" + TU + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CF, "get", "(JL" + TU + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatchTimeout);
            il.add(fullFrame(new Object[]{CF}, new Object[]{"java/util/concurrent/TimeoutException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lCatchInt);
            il.add(fullFrame(new Object[]{CF}, new Object[]{"java/lang/InterruptedException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ASYNC_START, "CANCELLED", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCancelRet));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCancelRet));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lCatchExec);
            il.add(fullFrame(new Object[]{CF}, new Object[]{"java/util/concurrent/ExecutionException"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ASYNC_START, "CANCELLED", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCancelRet));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCancelRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ExecutionException",
                "getCause", "()Ljava/lang/Throwable;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/RuntimeException"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckErr));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/RuntimeException"));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lCheckErr);
            il.add(fullFrame(new Object[]{CF, "java/util/concurrent/ExecutionException", "java/lang/Throwable"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Error"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lWrap));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Error"));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lWrap);
            il.add(fullFrame(new Object[]{CF, "java/util/concurrent/ExecutionException", "java/lang/Throwable"}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/Throwable;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lCatchCancel);
            il.add(fullFrame(new Object[]{CF}, new Object[]{"java/util/concurrent/CancellationException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCancelRet);
            il.add(fullFrame(new Object[]{CF}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mAwait);

        // Replace each CompletableFuture.join() [+ POP] with oalgo$awaitTrampoline(CompletableFuture)V (zero frame changes!)
        for (MethodInsnNode joinCall : joins) {
            AbstractInsnNode next = joinCall.getNext();
            if (next != null && next.getOpcode() == Opcodes.POP) {
                mInvoke.instructions.remove(next);
            } else {
                // If caller didn't pop, push null to keep stack balanced
                mInvoke.instructions.insert(joinCall, new InsnNode(Opcodes.ACONST_NULL));
            }
            mInvoke.instructions.set(joinCall, new MethodInsnNode(
                Opcodes.INVOKESTATIC, ASYNC_START, "oalgo$awaitTrampoline", "(L" + CF + ";)V", false));
        }

        addMarker(cn, "oalgo$w5CleanAsyncCancel");
        return false;
    }
}
"""


def strip_manifest_digests(raw: bytes) -> bytes:
    """Remove per-entry digest sections from META-INF/MANIFEST.MF after modifying JAR entries."""
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    parts = text.split("\n\n")
    kept: list[str] = []
    for idx, section in enumerate(parts):
        if idx == 0:
            kept.append(section.strip("\n"))
        else:
            lines = [ln for ln in section.split("\n") if ln.strip()]
            if any(re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest\s*:", ln, re.I) for ln in lines):
                continue
            if lines:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar_path with replacements, preserving ZIP_STORED JiJ/dirs and stripping signatures."""
    out_fd, out_name = tempfile.mkstemp(prefix=".w5_jei_core_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn):
                    continue
                if fn in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                if fn == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                lower = fn.lower()
                is_jij = (lower.startswith("meta-inf/jarjar/") or lower.startswith("meta-inf/jars/")) and lower.endswith(".jar")
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or is_jij:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
        with zipfile.ZipFile(out_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten {jar_path.name}")
        verify_zip_integrity(out_path)
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def compile_patcher(tmp_dir: Path, asm_cp: str, javac: str) -> str:
    src = tmp_dir / "PatchJeiLagAndCache.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp_dir}"


def collect_target_jars(raw_targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(rp)
        elif p.is_dir():
            exact = p / TARGET_JAR
            if exact.is_file():
                rp = exact.resolve()
                if rp not in seen:
                    seen.add(rp)
                    found.append(rp)
            else:
                for cand in sorted(p.glob("*.jar")):
                    try:
                        with zipfile.ZipFile(cand, "r") as zf:
                            if TARGET_CLASSES[0] in zf.namelist():
                                rp = cand.resolve()
                                if rp not in seen:
                                    seen.add(rp)
                                    found.append(rp)
                    except zipfile.BadZipFile:
                        continue
        else:
            raise FileNotFoundError(f"Target path not found: {raw}")
    return found


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, work_root: Path) -> int:
    work_dir = work_root / f"work_{abs(hash(str(jar_path))) % 100000}"
    if work_dir.exists():
        for root, dirs, files in os.walk(work_dir, topdown=False):
            for f in files:
                Path(root, f).unlink()
            for d in dirs:
                Path(root, d).rmdir()
    work_dir.mkdir(parents=True, exist_ok=True)

    orig_bytes: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in TARGET_CLASSES if c not in names]
        if missing:
            raise RuntimeError(f"Missing target classes in {jar_path.name}: {missing}")
        for cls in TARGET_CLASSES:
            data = zf.read(cls)
            orig_bytes[cls] = data
            dst = work_dir / cls
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchJeiLagAndCache", mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.returncode == 1 and not apply:
        print(f"PENDING: {jar_path.name} ({res.stdout.strip()})")
        return 1
    if res.returncode != 0:
        raise RuntimeError(f"Patcher failed ({res.returncode}) on {jar_path}:\n{res.stdout}\n{res.stderr}")

    if not apply:
        print(f"PATCHED: {jar_path.name} ({res.stdout.strip()})")
        return 0

    replacements: dict[str, bytes] = {}
    for cls in TARGET_CLASSES:
        new_data = (work_dir / cls).read_bytes()
        if new_data != orig_bytes[cls]:
            replacements[cls] = new_data

    if not replacements:
        print(f"NOOP (already patched): {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0

    rewrite_jar_deterministic(jar_path, replacements)
    print(f"APPLIED: {jar_path.name} ({len(replacements)} classes updated) sha256={sha256_file(jar_path)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff patched, 1 if pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently and deterministically")
    ap.add_argument("targets", nargs="*", help="JEI-Suite-26.4.jar path(s) or mods directory")
    ap.add_argument("--jar", action="append", default=[], help="Explicit target JAR path (repeatable)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9 jars")
    args = ap.parse_args()

    raw_targets = list(args.targets) + list(args.jar)
    if not raw_targets:
        ap.error("Provide at least one target JAR or mods directory (positional or --jar).")

    try:
        jars = collect_target_jars(raw_targets)
        if not jars:
            print(f"ERROR: No {TARGET_JAR} found in {raw_targets}", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
        javac, java = find_java_tools()
        with tempfile.TemporaryDirectory(prefix="w5_jei_core_") as td:
            tdir = Path(td)
            cp = compile_patcher(tdir, asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, tdir)
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
