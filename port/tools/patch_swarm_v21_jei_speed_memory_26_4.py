#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 deep-Java startup speed and recipe-memory
optimizer for JEI-Suite-26.4.jar.

Optimizations applied strictly inside JEI-Suite-26.4.jar (preserving ALL prior
JEI-Suite patches including PR #314 ItemStackHelper/EnchantmentRegistry and
PR #320 JEED Shift CTD, plus JER LootTableHelper.oalgo$safeAdd,
VillagersHelper.oalgocraft$hasTradeRegistries, JEIConfig.oalgo$resetCategoriesNow):

1. SubtypeManager.getSubtypeData zero-allocation fast path:
   - Adds TypedItemStack.oalgo$hasEmptyComponentsPatch() (true on NormalizedTypedItem)
     and skips TypedItemStack.getIngredient() (which thrashed TypedItemStack.CACHE
     and allocated millions of ItemStack + PatchedDataComponentMap objects) whenever
     the resolved interpreter is ItemStackSubtypeInterpreter and either
     context != UidContext.Ingredient (all UidContext.Recipe lookups across all
     50+ JEI plugins) or the ingredient is a NormalizedTypedItem (empty patch).
2. Canonical interning of NormalizedTypedItem, NormalizedTypedItemStack, and
   null-display SlotIngredient:
   - NormalizedTypedItem.oalgo$intern(Holder<Item>) collapses ~1.11M duplicate
     immutable NormalizedTypedItem instances down to ~1 per Item (~25K) and turns
     TypedItemStack.CACHE from ~0% hit rate into high hit rate across recipes.
   - NormalizedTypedItemStack.create(Holder<Item>, DataComponentPatch) interns
     identical non-empty component stacks (bounded at 131,072 entries) across
     enchanted books, potions, and recipe outputs.
   - SlotIngredient.oalgo$of(ITypedIngredient) caches the immutable null-display
     SlotIngredient directly on TypedItemStack.oalgo$cachedSlotIngredient, eliminating
     hundreds of thousands of duplicate SlotIngredient objects in SimpleIngredientAcceptor
     and DisplayIngredientAcceptor.
   - VanillaPlugin.clearPlayerDependentCaches() invokes TypedItemStack.oalgo$clearCaches()
     so stopping/reloading JEI retains zero stale interned references.
3. RecipeIngredientRoleMap.addRecipe zero-overhead fast paths:
   - Immediately returns on empty slot lists (skipping ~250K wasted
     IngredientUidIndex + HashMap allocations for CRAFTING_STATION).
   - Direct single-ingredient fast path when size == 1 (skipping per-recipe
     IngredientUidIndex / HashMap / Object2ObjectOpenHashMap / MatchBuckets /
     forEach lambda allocations across hundreds of thousands of recipes).
4. AnvilRecipeMaker + AnvilHelper (jei:minecraft #1 startup hog):
   - Pre-indexes EnchantmentData by supported Item via IdentityHashMap (plus
     ENCHANTED_BOOK and a per-Class cached custom supportsEnchantment check),
     replacing ~60K x ~200 (~12M) linear canEnchant scans with O(1) lookup for
     non-enchantable items while preserving 100% identical recipe set and order.
   - Pre-filters AnvilRecipeMaker.lambda$getRepairableItems$0 by MAX_DAMAGE /
     REPAIRABLE component presence before allocating new ItemStack(holder).
   - AnvilHelper.setAnvilMenu updates slot 0 silently via
     SimpleContainer.setItem(slot, left, true) when both slots change, avoiding
     redundant intermediate AnvilMenu.createResult() + AnvilUpdateEvent calls.
5. GrindstoneRecipeMaker + neoforge IngredientHelper:
   - IngredientHelper caches hasCustomEnchantmentSupport per Item Class<?> and
     performs single-pass supported-item filtering without calling
     getDefaultInstance() twice per item.
   - GrindstoneRecipeMaker.getDisenchantRecipes caches base ItemStacks and
     canonical disenchanted output ItemStacks per Holder<Item>, eliminating
     ~200K redundant GrindstoneMenu.computeResult() simulations and ~200K
     permanently retained duplicate output ItemStack + PatchedDataComponentMap
     objects.
6. TagInfoRecipeMaker (jei:internal 1.676s):
   - Caches resolved ITypedIngredient + hidden-by-tags status per registry entry
     across all ~14K tags in createTagInfoRecipes instead of allocating
     Item.getDefaultInstance() + validating + checking tags on every tag entry.
7. ElementSearch + LimitedStringStorageBuilder (Building ingredient filter):
   - Extracts all search strings on the caller/render thread (100% safe for
     MC/mod tooltips & colors) and pipelines/parallelizes pure in-memory
     LuceneSearchStorageBuilder / LimitedStringStorageBuilder.build() calls
     across CPU cores, joining in deterministic enum order.
   - Routes ElementSearch.getUid and ElementSearch.findElement through
     IIngredientHelper.getUid(ITypedIngredient, UidContext) to avoid 60K+
     unnecessary ItemStack materializations.
8. jeresources LootTableHelper + EnchantmentWrapper:
   - LootTableHelper.getEntryWeight caches the reflected UniformContainerBase.weight
     Field once (preserving oalgo$safeAdd).
   - EnchantmentWrapper.create skips list allocation when empty and shares
     immutable List.copyOf(set) per cached EnchantmentRegistry Set instead of
     allocating 60,516 LinkedLists and ~800K LinkedList$Node objects.

All bytecode edits use OW2 ASM 9.x with ClassReader.accept(cn, 0),
ClassWriter.COMPUTE_MAXS, explicit FrameNode stack frames only, strict
precondition guards (exit code 2 on mismatch), and deterministic ZIP output
(timestamps 1980-01-01 00:00:00, sorted entries, ZIP_STORED for Jar-in-Jar).

Usage:
  python -B port/tools/patch_swarm_v21_jei_speed_memory_26_4.py --check <jar_or_dir>...
  python -B port/tools/patch_swarm_v21_jei_speed_memory_26_4.py --apply <jar_or_dir>...
Exit codes:
  0: already up to date (--check) or applied cleanly (--apply)
  1: pending changes (--check)
  2: error / precondition failure / missing target
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ZIP_DT = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|DSA|RSA|EC)$", re.IGNORECASE)

TARGET_CLASSES = [
    ("typed_item_stack", "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class"),
    ("norm_typed_item", "mezz/jei/common/ingredients/itemStacks/NormalizedTypedItem.class"),
    ("norm_typed_stack", "mezz/jei/common/ingredients/itemStacks/NormalizedTypedItemStack.class"),
    ("slot_ingredient", "mezz/jei/library/ingredients/SlotIngredient.class"),
    ("simple_acceptor", "mezz/jei/library/ingredients/SimpleIngredientAcceptor.class"),
    ("display_acceptor", "mezz/jei/library/ingredients/DisplayIngredientAcceptor.class"),
    ("subtype_manager", "mezz/jei/library/ingredients/subtypes/SubtypeManager.class"),
    ("role_map", "mezz/jei/library/recipes/collect/RecipeIngredientRoleMap.class"),
    ("vanilla_plugin", "mezz/jei/library/plugins/vanilla/VanillaPlugin.class"),
    ("anvil_helper", "mezz/jei/library/plugins/vanilla/anvil/AnvilHelper.class"),
    ("anvil_ench_data", "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker$EnchantmentData.class"),
    ("anvil_maker", "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker.class"),
    ("nf_ingredient_helper", "mezz/jei/neoforge/platform/IngredientHelper.class"),
    ("grindstone_maker", "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipeMaker.class"),
    ("tag_info_maker", "mezz/jei/library/plugins/jei/tags/TagInfoRecipeMaker.class"),
    ("limited_builder", "mezz/jei/common/search/LimitedStringStorageBuilder.class"),
    ("element_search", "mezz/jei/gui/search/ElementSearch.class"),
    ("jer_loot_helper", "jeresources/util/LootTableHelper.class"),
    ("jer_ench_wrapper", "jeresources/jei/enchantment/EnchantmentWrapper.class"),
]

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchJeiSpeedMemory {
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String CLS = "java/lang/Class";
    private static final String BOOL = "java/lang/Boolean";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    private static final String IHM = "java/util/IdentityHashMap";
    private static final String ALIST = "java/util/ArrayList";
    private static final String LIST = "java/util/List";
    private static final String COLL = "java/util/Collection";
    private static final String SET = "java/util/Set";
    private static final String MAP = "java/util/Map";
    private static final String ITER = "java/util/Iterator";
    private static final String ITERABLE = "java/lang/Iterable";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String CF = "java/util/concurrent/CompletableFuture";
    private static final String SUPPLIER = "java/util/function/Supplier";
    private static final String FUNC = "java/util/function/Function";
    private static final String CONS = "java/util/function/Consumer";

    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEMS = "net/minecraft/world/item/Items";
    private static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String HOLDER_SET_DIRECT = "net/minecraft/core/HolderSet$Direct";
    private static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    private static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    private static final String IDENT = "net/minecraft/resources/Identifier";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String DCP = "net/minecraft/core/component/DataComponentPatch";
    private static final String DCM = "net/minecraft/core/component/DataComponentMap";
    private static final String DCT = "net/minecraft/core/component/DataComponentType";
    private static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    private static final String ENCH = "net/minecraft/world/item/enchantment/Enchantment";
    private static final String ENCH_DEF = "net/minecraft/world/item/enchantment/Enchantment$EnchantmentDefinition";
    private static final String ENCH_TAGS = "net/minecraft/tags/EnchantmentTags";
    private static final String ANVIL_MENU = "net/minecraft/world/inventory/AnvilMenu";
    private static final String GRINDSTONE_MENU = "net/minecraft/world/inventory/GrindstoneMenu";
    private static final String SLOT = "net/minecraft/world/inventory/Slot";
    private static final String SIMPLE_CONTAINER = "net/minecraft/world/SimpleContainer";
    private static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    private static final String IITEM_EXT = "net/neoforged/neoforge/common/extensions/IItemExtension";

    private static final String TIS = "mezz/jei/common/ingredients/itemStacks/TypedItemStack";
    private static final String NTI = "mezz/jei/common/ingredients/itemStacks/NormalizedTypedItem";
    private static final String NTIS = "mezz/jei/common/ingredients/itemStacks/NormalizedTypedItemStack";
    private static final String ITYPED = "mezz/jei/api/ingredients/ITypedIngredient";
    private static final String ITYPE = "mezz/jei/api/ingredients/IIngredientType";
    private static final String ITYPE_SUB = "mezz/jei/api/ingredients/IIngredientTypeWithSubtypes";
    private static final String IHELPER = "mezz/jei/api/ingredients/IIngredientHelper";
    private static final String IMGR = "mezz/jei/api/runtime/IIngredientManager";
    private static final String ISUB_INTERP = "mezz/jei/api/ingredients/subtypes/ISubtypeInterpreter";
    private static final String UID_CTX = "mezz/jei/api/ingredients/subtypes/UidContext";
    private static final String ITEM_SUB_INTERP = "mezz/jei/library/plugins/vanilla/ingredients/subtypes/ItemStackSubtypeInterpreter";
    private static final String SLOT_ING = "mezz/jei/library/ingredients/SlotIngredient";
    private static final String SLOT_DD = "mezz/jei/library/ingredients/SlotDisplayData";
    private static final String SLOT_DI = "mezz/jei/library/ingredients/SlotDisplayInfo";
    private static final String REC_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    private static final String REC_SUP = "mezz/jei/library/ingredients/RecipeIngredientSupplier";
    private static final String UID_IDX = "mezz/jei/library/recipes/collect/IngredientUidIndex";
    private static final String REC_TBL = "mezz/jei/library/recipes/collect/RecipeIngredientTable";
    private static final String ROLE_MAP = "mezz/jei/library/recipes/collect/RecipeIngredientRoleMap";
    private static final String SUB_MGR = "mezz/jei/library/ingredients/subtypes/SubtypeManager";
    private static final String SUB_INTERPS = "mezz/jei/library/ingredients/subtypes/SubtypeInterpreters";
    private static final String ANVIL_HELPER = "mezz/jei/library/plugins/vanilla/anvil/AnvilHelper";
    private static final String ANVIL_MAKER = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker";
    private static final String ANVIL_ED = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker$EnchantmentData";
    private static final String ANVIL_REC = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipe";
    private static final String NF_ING_HELPER = "mezz/jei/neoforge/platform/IngredientHelper";
    private static final String GRIND_MAKER = "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipeMaker";
    private static final String GRIND_REC = "mezz/jei/library/plugins/vanilla/grindstone/GrindstoneRecipe";
    private static final String TAG_MAKER = "mezz/jei/library/plugins/jei/tags/TagInfoRecipeMaker";
    private static final String TAG_REC = "mezz/jei/library/plugins/jei/tags/TagInfoRecipe";
    private static final String LIM_BUILDER = "mezz/jei/common/search/LimitedStringStorageBuilder";
    private static final String LUC_BUILDER = "mezz/jei/common/search/LuceneSearchStorageBuilder";
    private static final String ELEM_SEARCH = "mezz/jei/gui/search/ElementSearch";
    private static final String ELEM_IDX = "mezz/jei/gui/search/ElementSearchIndex";
    private static final String PREFIX_INFO = "mezz/jei/common/search/PrefixInfo";
    private static final String PREF_SEARCH = "mezz/jei/common/search/PrefixedSearchable";
    private static final String SEARCH_MODE = "mezz/jei/common/config/SearchMode";
    private static final String ISB = "mezz/jei/api/search/ISearchStorageBuilder";
    private static final String ISS = "mezz/jei/api/search/ISearchStorage";
    private static final String ILIST_INFO = "mezz/jei/gui/ingredients/IListElementInfo";
    private static final String ILIST_ELEM = "mezz/jei/gui/ingredients/IListElement";
    private static final String ELEM_PREFIX_PARSER = "mezz/jei/gui/search/ElementPrefixParser";
    private static final String JER_LOOT = "jeresources/util/LootTableHelper";
    private static final String JER_WRAP = "jeresources/jei/enchantment/EnchantmentWrapper";
    private static final String JER_REG = "jeresources/registry/EnchantmentRegistry";

    private static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: PatchJeiSpeedMemory <check|apply> (<op> <classFile>)...");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        int totalChanged = 0;
        for (int i = 1; i < args.length; i += 2) {
            String op = args[i];
            Path path = Path.of(args[i + 1]);
            byte[] raw = Files.readAllBytes(path);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, 0);

            int changed = dispatch(op, cn);
            totalChanged += changed;
            if (changed > 0 && apply) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                byte[] out = cw.toByteArray();
                new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                Files.write(path, out);
            }
            System.out.println(op + ":" + changed);
        }
        System.out.println("TOTAL:" + totalChanged);
    }

    private static int dispatch(String op, ClassNode cn) {
        switch (op) {
            case "typed_item_stack": return patchTypedItemStack(cn);
            case "norm_typed_item": return patchNormalizedTypedItem(cn);
            case "norm_typed_stack": return patchNormalizedTypedItemStack(cn);
            case "slot_ingredient": return patchSlotIngredient(cn);
            case "simple_acceptor": return patchSlotIngredientCallers(cn, "mezz/jei/library/ingredients/SimpleIngredientAcceptor", 6);
            case "display_acceptor": return patchSlotIngredientCallers(cn, "mezz/jei/library/ingredients/DisplayIngredientAcceptor", 3);
            case "subtype_manager": return patchSubtypeManager(cn);
            case "role_map": return patchRoleMap(cn);
            case "vanilla_plugin": return patchVanillaPlugin(cn);
            case "anvil_helper": return patchAnvilHelper(cn);
            case "anvil_ench_data": return patchAnvilEnchData(cn);
            case "anvil_maker": return patchAnvilMaker(cn);
            case "nf_ingredient_helper": return patchNfIngredientHelper(cn);
            case "grindstone_maker": return patchGrindstoneMaker(cn);
            case "tag_info_maker": return patchTagInfoMaker(cn);
            case "limited_builder": return patchLimitedBuilder(cn);
            case "element_search": return patchElementSearch(cn);
            case "jer_loot_helper": return patchJerLootHelper(cn);
            case "jer_ench_wrapper": return patchJerEnchWrapper(cn);
            default:
                throw new IllegalArgumentException("Unknown op: " + op);
        }
    }

    private static void requireClass(ClassNode cn, String expected) {
        if (!expected.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class " + cn.name + ", expected " + expected);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    private static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
    }

    // -------------------------------------------------------------------------
    // 1. TypedItemStack
    // -------------------------------------------------------------------------
    private static int patchTypedItemStack(ClassNode cn) {
        requireClass(cn, TIS);
        MethodNode createItemLike = requireMethod(cn, "create", "(L" + ITEM_LIKE + ";)L" + ITYPED + ";");
        boolean hasField = findField(cn, "oalgo$cachedSlotIngredient") != null;
        boolean hasEmptyMethod = findMethod(cn, "oalgo$hasEmptyComponentsPatch", "()Z") != null;
        boolean hasClearMethod = findMethod(cn, "oalgo$clearCaches", "()V") != null;

        boolean usesIntern = false;
        boolean usesNewNti = false;
        for (AbstractInsnNode n = createItemLike.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && NTI.equals(mi.owner)) {
                if ("oalgo$intern".equals(mi.name)) usesIntern = true;
                if ("<init>".equals(mi.name)) usesNewNti = true;
            }
        }
        if (hasField && hasEmptyMethod && hasClearMethod && usesIntern && !usesNewNti) {
            return 0;
        }
        if (!usesNewNti && !usesIntern) {
            throw new IllegalStateException("TypedItemStack.create(ItemLike) unexpected body");
        }

        if (!hasField) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT,
                "oalgo$cachedSlotIngredient",
                "L" + OBJ + ";",
                null,
                null
            ));
        }
        if (!hasEmptyMethod) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$hasEmptyComponentsPatch", "()Z", null, null);
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        if (!hasClearMethod) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearCaches", "()V", null, null);
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NTI, "oalgo$clearCache", "()V", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NTIS, "oalgo$clearCache", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        resetMethod(createItemLike);
        InsnList il = createItemLike.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_LIKE, "asItem", "()L" + ITEM + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "builtInRegistryHolder", "()L" + HOLDER_REF + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NTI, "oalgo$intern", "(L" + HOLDER + ";)L" + NTI + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 2. NormalizedTypedItem
    // -------------------------------------------------------------------------
    private static int patchNormalizedTypedItem(ClassNode cn) {
        requireClass(cn, NTI);
        requireMethod(cn, "<init>", "(L" + HOLDER + ";)V");
        boolean hasCache = findField(cn, "oalgo$CACHE") != null;
        boolean hasIntern = findMethod(cn, "oalgo$intern", "(L" + HOLDER + ";)L" + NTI + ";") != null;
        boolean hasClear = findMethod(cn, "oalgo$clearCache", "()V") != null;
        boolean hasEmpty = findMethod(cn, "oalgo$hasEmptyComponentsPatch", "()Z") != null;
        if (hasCache && hasIntern && hasClear && hasEmpty) {
            return 0;
        }
        if (hasCache || hasIntern || hasClear || hasEmpty) {
            throw new IllegalStateException("NormalizedTypedItem partially patched");
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$CACHE",
            "L" + CHM + ";",
            null,
            null
        ));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, CHM));
            clinit.instructions.add(new InsnNode(Opcodes.DUP));
            clinit.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, NTI, "oalgo$CACHE", "L" + CHM + ";"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, CHM));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, NTI, "oalgo$CACHE", "L" + CHM + ";"));
            insertBeforeAllReturns(clinit, init);
        }

        // static NormalizedTypedItem oalgo$intern(Holder<Item> holder)
        MethodNode intern = new MethodNode(
            Opcodes.ACC_STATIC, "oalgo$intern", "(L" + HOLDER + ";)L" + NTI + ";", null, null
        );
        InsnList il = intern.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lRetCreated = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NTI, "oalgo$CACHE", "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, NTI));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMiss);
        il.add(fullFrame(new Object[]{HOLDER, NTI}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, NTI));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, NTI, "<init>", "(L" + HOLDER + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NTI, "oalgo$CACHE", "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, NTI));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetCreated));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetCreated);
        il.add(fullFrame(new Object[]{HOLDER, NTI, NTI, NTI}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(intern);

        MethodNode clear = new MethodNode(Opcodes.ACC_STATIC, "oalgo$clearCache", "()V", null, null);
        clear.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, NTI, "oalgo$CACHE", "L" + CHM + ";"));
        clear.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "clear", "()V", false));
        clear.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clear);

        MethodNode empty = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$hasEmptyComponentsPatch", "()Z", null, null);
        empty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        empty.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(empty);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 3. NormalizedTypedItemStack
    // -------------------------------------------------------------------------
    private static int patchNormalizedTypedItemStack(ClassNode cn) {
        requireClass(cn, NTIS);
        MethodNode create = requireMethod(cn, "create", "(L" + HOLDER + ";L" + DCP + ";)L" + TIS + ";");
        boolean hasCache = findField(cn, "oalgo$CACHE") != null;
        boolean hasSize = findField(cn, "oalgo$CACHE_SIZE") != null;
        boolean hasClear = findMethod(cn, "oalgo$clearCache", "()V") != null;
        if (hasCache && hasSize && hasClear) {
            return 0;
        }
        if (hasCache || hasSize || hasClear) {
            throw new IllegalStateException("NormalizedTypedItemStack partially patched");
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$CACHE", "L" + CHM + ";", null, null
        ));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$CACHE_SIZE", "L" + ATOMIC_INT + ";", null, null
        ));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, CHM));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, NTIS, "oalgo$CACHE", "L" + CHM + ";"));
        init.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_INT));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_INT, "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, NTIS, "oalgo$CACHE_SIZE", "L" + ATOMIC_INT + ";"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(init);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            insertBeforeAllReturns(clinit, init);
        }

        MethodNode clear = new MethodNode(Opcodes.ACC_STATIC, "oalgo$clearCache", "()V", null, null);
        clear.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, NTIS, "oalgo$CACHE", "L" + CHM + ";"));
        clear.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "clear", "()V", false));
        clear.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, NTIS, "oalgo$CACHE_SIZE", "L" + ATOMIC_INT + ";"));
        clear.instructions.add(new InsnNode(Opcodes.ICONST_0));
        clear.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));
        clear.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clear);

        // Rewrite create(Holder<Item>, DataComponentPatch) -> TypedItemStack
        // locals: 0=holder, 1=patch, 2=inner(CHM), 3=existing(NTIS), 4=created(NTIS), 5=fresh/raced
        resetMethod(create);
        InsnList il = create.instructions;
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lCreate = new LabelNode();
        LabelNode lHaveInner = new LabelNode();
        LabelNode lReturnCreated = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DCP, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NTI, "oalgo$intern", "(L" + HOLDER + ";)L" + NTI + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNonEmpty);
        il.add(fullFrame(new Object[]{HOLDER, DCP}, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NTIS, "oalgo$CACHE", "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, NTIS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCreate);
        il.add(fullFrame(new Object[]{HOLDER, DCP, CHM}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, NTIS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, NTIS, "<init>", "(L" + HOLDER + ";L" + DCP + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Bound total interned entries at 131072
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NTIS, "oalgo$CACHE_SIZE", "L" + ATOMIC_INT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "get", "()I", false));
        il.add(new LdcInsnNode(131072));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReturnCreated));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveInner));
        il.add(new TypeInsnNode(Opcodes.NEW, CHM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NTIS, "oalgo$CACHE", "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveInner));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lHaveInner);
        il.add(fullFrame(new Object[]{HOLDER, DCP, CHM, Opcodes.TOP, NTIS}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, NTIS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnCreated));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Note: increment only when putIfAbsent returned null — track via separate label
        // Rewrite lReturnCreated cleanly:
        // Actually let's split lInserted vs lReturnCreated so CACHE_SIZE only increments when inserted!
        LabelNode lInserted = new LabelNode();
        // Patch the IFNULL jump above to point to lInserted:
        AbstractInsnNode prev = il.getLast(); // ARETURN
        AbstractInsnNode jumpNode = prev.getPrevious().getPrevious(); // IFNULL
        ((JumpInsnNode) jumpNode).label = lInserted;

        il.add(lInserted);
        il.add(fullFrame(new Object[]{HOLDER, DCP, CHM, Opcodes.TOP, NTIS, NTIS}, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NTIS, "oalgo$CACHE_SIZE", "L" + ATOMIC_INT + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lReturnCreated);
        il.add(fullFrame(new Object[]{HOLDER, DCP, CHM, Opcodes.TOP, NTIS}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 4. SlotIngredient.oalgo$of(ITypedIngredient)
    // -------------------------------------------------------------------------
    private static int patchSlotIngredient(ClassNode cn) {
        requireClass(cn, SLOT_ING);
        requireMethod(cn, "<init>", "(L" + ITYPED + ";)V");
        if (findMethod(cn, "oalgo$of", "(L" + ITYPED + ";)L" + SLOT_ING + ";") != null) {
            return 0;
        }
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "oalgo$of",
            "(L" + ITYPED + ";)L" + SLOT_ING + ";",
            null,
            null
        );
        InsnList il = m.instructions;
        LabelNode lSlow = new LabelNode();
        LabelNode lMiss = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TIS));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TIS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TIS, "oalgo$cachedSlotIngredient", "L" + OBJ + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lMiss);
        il.add(fullFrame(new Object[]{ITYPED, TIS, OBJ}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, SLOT_ING));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SLOT_ING, "<init>", "(L" + ITYPED + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, TIS, "oalgo$cachedSlotIngredient", "L" + OBJ + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lSlow);
        il.add(fullFrame(new Object[]{ITYPED}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, SLOT_ING));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SLOT_ING, "<init>", "(L" + ITYPED + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(m);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 5. SimpleIngredientAcceptor & DisplayIngredientAcceptor SlotIngredient reuse
    // -------------------------------------------------------------------------
    private static int patchSlotIngredientCallers(ClassNode cn, String expectedClass, int expectedCount) {
        requireClass(cn, expectedClass);
        int oldCount = 0;
        int newCount = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && SLOT_ING.equals(mi.owner)) {
                    if ("<init>".equals(mi.name) && ("(L" + ITYPED + ";)V").equals(mi.desc)) {
                        oldCount++;
                    } else if ("oalgo$of".equals(mi.name) && ("(L" + ITYPED + ";)L" + SLOT_ING + ";").equals(mi.desc)) {
                        newCount++;
                    }
                }
            }
        }
        if (oldCount == 0 && newCount == expectedCount) {
            return 0;
        }
        if (oldCount != expectedCount || newCount != 0) {
            throw new IllegalStateException(
                expectedClass + ": unexpected SlotIngredient ctor count old=" + oldCount
                    + " new=" + newCount + " expected=" + expectedCount
            );
        }

        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            AbstractInsnNode n = mn.instructions.getFirst();
            while (n != null) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && SLOT_ING.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && ("(L" + ITYPED + ";)V").equals(mi.desc)) {
                    AbstractInsnNode argLoad = prevReal(mi);
                    AbstractInsnNode dupInsn = prevReal(argLoad);
                    AbstractInsnNode newInsn = prevReal(dupInsn);
                    if (!(argLoad instanceof VarInsnNode && argLoad.getOpcode() == Opcodes.ALOAD)
                            || dupInsn == null || dupInsn.getOpcode() != Opcodes.DUP
                            || !(newInsn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && SLOT_ING.equals(ti.desc))) {
                        throw new IllegalStateException(expectedClass + "." + mn.name + ": unexpected SlotIngredient init sequence");
                    }
                    mn.instructions.remove(newInsn);
                    mn.instructions.remove(dupInsn);
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SLOT_ING, "oalgo$of", "(L" + ITYPED + ";)L" + SLOT_ING + ";", false
                    ));
                    replaced++;
                }
                n = next;
            }
        }
        if (replaced != expectedCount) {
            throw new IllegalStateException(expectedClass + ": replaced=" + replaced + " expected=" + expectedCount);
        }
        return replaced;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LINE || p.getType() == AbstractInsnNode.LABEL || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    // -------------------------------------------------------------------------
    // 6. SubtypeManager.getSubtypeData zero-allocation fast path
    // -------------------------------------------------------------------------
    private static int patchSubtypeManager(ClassNode cn) {
        requireClass(cn, SUB_MGR);
        String targetDesc = "(L" + ITYPE_SUB + ";L" + ITYPED + ";L" + UID_CTX + ";)L" + OBJ + ";";
        MethodNode m = requireMethod(cn, "getSubtypeData", targetDesc);
        String helperDesc = "(L" + ISUB_INTERP + ";L" + ITYPED + ";L" + UID_CTX + ";)Z";
        if (findMethod(cn, "oalgo$isFastNullSubtype", helperDesc) != null) {
            return 0;
        }

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isFastNullSubtype", helperDesc, null, null
        );
        InsnList hil = helper.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lCheckEmpty = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_SUB_INTERP));
        hil.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hil.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
        hil.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCheckEmpty));
        hil.add(new InsnNode(Opcodes.ICONST_1));
        hil.add(new InsnNode(Opcodes.IRETURN));

        hil.add(lCheckEmpty);
        hil.add(fullFrame(new Object[]{ISUB_INTERP, ITYPED, UID_CTX}, new Object[]{}));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new TypeInsnNode(Opcodes.INSTANCEOF, TIS));
        hil.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new TypeInsnNode(Opcodes.CHECKCAST, TIS));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIS, "oalgo$hasEmptyComponentsPatch", "()Z", false));
        hil.add(new InsnNode(Opcodes.IRETURN));

        hil.add(lFalse);
        hil.add(fullFrame(new Object[]{ISUB_INTERP, ITYPED, UID_CTX}, new Object[]{}));
        hil.add(new InsnNode(Opcodes.ICONST_0));
        hil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Rewrite getSubtypeData(IIngredientTypeWithSubtypes, ITypedIngredient, UidContext) cleanly
        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lReturnNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("ingredientType"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/ErrorUtil", "checkNotNull", "(L" + OBJ + ";L" + STR + ";)L" + OBJ + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("typedIngredient"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/ErrorUtil", "checkNotNull", "(L" + OBJ + ";L" + STR + ";)L" + OBJ + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("context"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/ErrorUtil", "checkNotNull", "(L" + OBJ + ";L" + STR + ";)L" + OBJ + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/ingredients/TypedIngredientUtil", "checkTypedIngredientFromApi", "(L" + ITYPED + ";)L" + ITYPED + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getBaseIngredient", "(L" + ITYPE_SUB + ";)L" + OBJ + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SUB_MGR, "interpreters", "L" + SUB_INTERPS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUB_INTERPS, "getFromBase", "(L" + ITYPE_SUB + ";L" + OBJ + ";)L" + ISUB_INTERP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SUB_MGR, "oalgo$isFastNullSubtype", helperDesc, false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lReturnNull));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getIngredient", "()L" + OBJ + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ISUB_INTERP, "getSubtypeData", "(L" + OBJ + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lReturnNull);
        il.add(fullFrame(new Object[]{SUB_MGR, ITYPE_SUB, ITYPED, UID_CTX, ITYPED, OBJ, ISUB_INTERP}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 7. RecipeIngredientRoleMap.addRecipe empty + single-ingredient fast paths
    // -------------------------------------------------------------------------
    private static int patchRoleMap(ClassNode cn) {
        requireClass(cn, ROLE_MAP);
        String addDesc = "(L" + REC_TYPE + ";L" + OBJ + ";L" + REC_SUP + ";)V";
        MethodNode addRecipe = requireMethod(cn, "addRecipe", addDesc);
        String singleDesc = "(L" + REC_TYPE + ";L" + OBJ + ";L" + SLOT_ING + ";)V";
        if (findMethod(cn, "oalgo$addSingle", singleDesc) != null) {
            return 0;
        }

        // Capture existing InvokeDynamic nodes from addRecipe and lambda$addRecipe$0
        InvokeDynamicInsnNode forEachIndy = null;
        for (AbstractInsnNode n = addRecipe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && "accept".equals(idy.name)) {
                forEachIndy = idy;
                break;
            }
        }
        MethodNode lam0 = requireMethod(
            cn, "lambda$addRecipe$0",
            "(L" + REC_TYPE + ";L" + OBJ + ";L" + ITYPE + ";L" + OBJ + ";Lmezz/jei/library/recipes/collect/MatchBuckets;)V"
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

        // Add private void oalgo$addSingle(IRecipeType, Object, SlotIngredient)
        MethodNode single = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$addSingle", singleDesc, null, null);
        InsnList sil = single.instructions;
        LabelNode lExact = new LabelNode();
        // locals: 0=this, 1=recipeType, 2=recipe, 3=slotIngredient, 4=slotDisplayData, 5=typedIng, 6=ingType, 7=helper, 8=uid
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "slotDisplayData", "()L" + SLOT_DD + ";", false));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_ING, "typedIngredient", "()L" + ITYPED + ";", false));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 5));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getType", "()L" + ITYPE + ";", true));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 6));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "ingredientManager", "L" + IMGR + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMGR, "getIngredientHelper", "(L" + ITYPE + ";)L" + IHELPER + ";", true));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 7));

        sil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sil.add(new JumpInsnNode(Opcodes.IFNULL, lExact));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DD, "info", "()L" + SLOT_DI + ";", false));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DI, "matchesAllSubtypes", "()Z", false));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, lExact));

        // Grouping branch
        sil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "getGroupingUid", "(L" + ITYPED + ";)L" + OBJ + ";", true));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 8));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "ingredientUidToCategoryMap", "L" + UID_IDX + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sil.add(new InvokeDynamicInsnNode(setSupplierIndy.name, setSupplierIndy.desc, setSupplierIndy.bsm, setSupplierIndy.bsmArgs));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UID_IDX, "computeGroupingIfAbsent", "(L" + ITYPE + ";L" + OBJ + ";L" + SUPPLIER + ";)L" + OBJ + ";", false));
        sil.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        sil.add(new InsnNode(Opcodes.POP));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "recipeTable", "L" + REC_TBL + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_TBL, "addGrouping", "(L" + OBJ + ";L" + REC_TYPE + ";L" + ITYPE + ";L" + OBJ + ";)V", false));
        sil.add(new InsnNode(Opcodes.RETURN));

        // Exact branch
        sil.add(lExact);
        sil.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, SLOT_ING, SLOT_DD, ITYPED, ITYPE, IHELPER}, new Object[]{}));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 7));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sil.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Recipe", "L" + UID_CTX + ";"));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "getUid", "(L" + ITYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 8));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "ingredientUidToCategoryMap", "L" + UID_IDX + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sil.add(new InvokeDynamicInsnNode(setSupplierIndy.name, setSupplierIndy.desc, setSupplierIndy.bsm, setSupplierIndy.bsmArgs));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UID_IDX, "computeExactIfAbsent", "(L" + ITYPE + ";L" + OBJ + ";L" + SUPPLIER + ";)L" + OBJ + ";", false));
        sil.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "add", "(L" + OBJ + ";)Z", true));
        sil.add(new InsnNode(Opcodes.POP));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "recipeTable", "L" + REC_TBL + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 6));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_TBL, "addExact", "(L" + OBJ + ";L" + REC_TYPE + ";L" + ITYPE + ";L" + OBJ + ";)V", false));
        sil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(single);

        // Rewrite addRecipe(IRecipeType, Object, RecipeIngredientSupplier)
        // locals: 0=this, 1=recipeType, 2=recipe, 3=supplier, 4=slots(List), 5=size(int), 6=idx(UID_IDX), 7=i(int)
        resetMethod(addRecipe);
        InsnList il = addRecipe.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lMulti = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ROLE_MAP, "role", "Lmezz/jei/api/recipe/RecipeIngredientRole;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REC_SUP, "getSlotIngredients", "(Lmezz/jei/api/recipe/RecipeIngredientRole;)L" + LIST + ";", false));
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

        il.add(lMulti);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, UID_IDX));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, UID_IDX, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(lLoop);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER, UID_IDX, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_ING));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROLE_MAP, "addRecipeIngredient", "(L" + SLOT_ING + ";L" + UID_IDX + ";)V", false));
        il.add(new org.objectweb.asm.tree.IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lAfterLoop);
        il.add(fullFrame(new Object[]{ROLE_MAP, REC_TYPE, OBJ, REC_SUP, LIST, Opcodes.INTEGER, UID_IDX}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InvokeDynamicInsnNode(forEachIndy.name, forEachIndy.desc, forEachIndy.bsm, forEachIndy.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UID_IDX, "forEach", "(Lmezz/jei/library/recipes/collect/IngredientUidIndex$EntryConsumer;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 8. VanillaPlugin.clearPlayerDependentCaches -> also clear TypedItemStack caches
    // -------------------------------------------------------------------------
    private static int patchVanillaPlugin(ClassNode cn) {
        requireClass(cn, "mezz/jei/library/plugins/vanilla/VanillaPlugin");
        MethodNode m = requireMethod(cn, "clearPlayerDependentCaches", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && TIS.equals(mi.owner) && "oalgo$clearCaches".equals(mi.name)) {
                return 0;
            }
        }
        InsnList add = new InsnList();
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TIS, "oalgo$clearCaches", "()V", false));
        insertBeforeAllReturns(m, add);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 9. AnvilHelper.setAnvilMenu avoid double createResult() when both slots change
    // -------------------------------------------------------------------------
    private static int patchAnvilHelper(ClassNode cn) {
        requireClass(cn, ANVIL_HELPER);
        String desc = "(L" + ANVIL_MENU + ";L" + ITEM_STACK + ";L" + ITEM_STACK + ";)L" + ANVIL_MENU + ";";
        MethodNode m = requireMethod(cn, "setAnvilMenu", desc);
        int setItemCount = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && SIMPLE_CONTAINER.equals(mi.owner) && "setItem".equals(mi.name)
                    && ("(IL" + ITEM_STACK + ";Z)V").equals(mi.desc)) {
                setItemCount++;
            }
        }
        if (setItemCount >= 2) {
            return 0;
        }

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lS0NotEq = new LabelNode();
        LabelNode lS0Done = new LabelNode();
        LabelNode lS1NotEq = new LabelNode();
        LabelNode lS1Done = new LabelNode();
        LabelNode lSlot0Fallback = new LabelNode();
        LabelNode lCheckSlot1 = new LabelNode();
        LabelNode lSlot1Fallback = new LabelNode();
        LabelNode lRet = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/RuntimeException"));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/LinkageError"));

        // locals: 0=menu, 1=left, 2=right, 3=slot0, 4=slot1, 5=s0Changed(int), 6=s1Changed(int)
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MENU, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "get", "(I)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MENU, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "get", "(I)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // s0Changed = (slot0.getItem() != left)
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lS0NotEq));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, lS0Done));
        il.add(lS0NotEq);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lS0Done);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT}, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        // s1Changed = (slot1.getItem() != right)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lS1NotEq));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, lS1Done));
        il.add(lS1NotEq);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT, Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lS1Done);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT, Opcodes.INTEGER}, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // if (s0Changed): use SimpleContainer.setItem(slot, left, s1Changed) so setChanged fires 0x if s1 also changes, or 1x (not 2x) if only s0 changes
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckSlot1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "container", "Lnet/minecraft/world/Container;"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SIMPLE_CONTAINER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSlot0Fallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "container", "Lnet/minecraft/world/Container;"));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SIMPLE_CONTAINER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getContainerSlot", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIMPLE_CONTAINER, "setItem", "(IL" + ITEM_STACK + ";Z)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheckSlot1));

        il.add(lSlot0Fallback);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "set", "(L" + ITEM_STACK + ";)V", false));

        // if (s1Changed): use SimpleContainer.setItem(slot, right, false) so setChanged fires EXACTLY 1x (not 2x via Slot.set!)
        il.add(lCheckSlot1);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "container", "Lnet/minecraft/world/Container;"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SIMPLE_CONTAINER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSlot1Fallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SLOT, "container", "Lnet/minecraft/world/Container;"));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SIMPLE_CONTAINER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getContainerSlot", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIMPLE_CONTAINER, "setItem", "(IL" + ITEM_STACK + ";Z)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lSlot1Fallback);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "set", "(L" + ITEM_STACK + ";)V", false));

        il.add(lRet);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK, SLOT, SLOT, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(fullFrame(new Object[]{ANVIL_MENU, ITEM_STACK, ITEM_STACK}, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/ErrorUtil", "getItemStackInfo", "(L" + ITEM_STACK + ";)L" + STR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/ErrorUtil", "getItemStackInfo", "(L" + ITEM_STACK + ";)L" + STR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ANVIL_HELPER, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        il.add(new LdcInsnNode("Could not set anvil recipe for: ({} and {})."));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(L" + STR + ";L" + OBJ + ";L" + OBJ + ";L" + OBJ + ";)V", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 10. AnvilRecipeMaker$EnchantmentData getter
    // -------------------------------------------------------------------------
    private static int patchAnvilEnchData(ClassNode cn) {
        requireClass(cn, ANVIL_ED);
        if (findField(cn, "enchantment") == null) {
            throw new IllegalStateException("AnvilRecipeMaker$EnchantmentData.enchantment missing");
        }
        if (findMethod(cn, "oalgo$getEnchantment", "()L" + HOLDER + ";") != null) {
            return 0;
        }
        MethodNode g = new MethodNode(0, "oalgo$getEnchantment", "()L" + HOLDER + ";", null, null);
        g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_ED, "enchantment", "L" + HOLDER + ";"));
        g.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(g);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 11. AnvilRecipeMaker pre-indexed EnchantmentData + getRepairableItems pre-filter
    // -------------------------------------------------------------------------
    private static int patchAnvilMaker(ClassNode cn) {
        requireClass(cn, ANVIL_MAKER);
        MethodNode getBook = requireMethod(cn, "getBookEnchantmentRecipes", "()L" + STREAM + ";");
        MethodNode getEnchIng = requireMethod(cn, "getEnchantedIngredients", "(L" + ITEM_STACK + ";L" + LIST + ";)L" + LIST + ";");
        MethodNode repairLam = requireMethod(cn, "lambda$getRepairableItems$0", "(L" + HOLDER_REF + ";L" + CONS + ";)V");
        boolean hasCache = findField(cn, "oalgo$CUSTOM_ENCHANT_CACHE") != null;
        boolean hasCustomM = findMethod(cn, "oalgo$hasCustomEnchantmentSupport", "(L" + ITEM + ";)Z") != null;
        boolean hasIndex = findMethod(cn, "oalgo$indexByItem", "(L" + LIST + ";)L" + IHM + ";") != null;
        boolean hasEnchCheck = callsMethod(getBook, ITEM_STACK, "isEnchantable", "()Z");
        boolean fastEnchIng = !callsMethod(getEnchIng, LIST, "stream", "()L" + STREAM + ";");
        if (hasCache && hasCustomM && hasIndex && hasEnchCheck && fastEnchIng) {
            return 0;
        }

        if (!hasCache) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$CUSTOM_ENCHANT_CACHE", "L" + CHM + ";", null, null
            ));
            MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
            InsnList cinit = new InsnList();
            cinit.add(new TypeInsnNode(Opcodes.NEW, CHM));
            cinit.add(new InsnNode(Opcodes.DUP));
            cinit.add(new IntInsnNode(Opcodes.SIPUSH, 512));
            cinit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, ANVIL_MAKER, "oalgo$CUSTOM_ENCHANT_CACHE", "L" + CHM + ";"));
            insertBeforeAllReturns(clinit, cinit);
        }

        // private static boolean oalgo$hasCustomEnchantmentSupport(Item item)
        if (!hasCustomM) {
            MethodNode hasCustom = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$hasCustomEnchantmentSupport",
                "(L" + ITEM + ";)Z",
                null, null
            );
            {
                InsnList il = hasCustom.instructions;
                LabelNode lMiss = new LabelNode();
                LabelNode lTryStart = new LabelNode();
                LabelNode lTryEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lNotCustom = new LabelNode();
                LabelNode lStore = new LabelNode();
                hasCustom.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/NoSuchMethodException"));

                // 0=item, 1=cls, 2=cached(Boolean), 3=res(int/bool), 4=decl(Class)
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJ, "getClass", "()L" + CLS + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ANVIL_MAKER, "oalgo$CUSTOM_ENCHANT_CACHE", "L" + CHM + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOOL));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
                il.add(new InsnNode(Opcodes.IRETURN));

                il.add(lMiss);
                il.add(fullFrame(new Object[]{ITEM, CLS, BOOL}, new Object[]{}));
                il.add(lTryStart);
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new LdcInsnNode("supportsEnchantment"));
                il.add(new InsnNode(Opcodes.ICONST_2));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, CLS));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new LdcInsnNode(Type.getObjectType(ITEM_STACK)));
                il.add(new InsnNode(Opcodes.AASTORE));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new LdcInsnNode(Type.getObjectType(HOLDER)));
                il.add(new InsnNode(Opcodes.AASTORE));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)Ljava/lang/reflect/Method;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "getDeclaringClass", "()L" + CLS + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new LdcInsnNode(Type.getObjectType(ITEM)));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNotCustom));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new LdcInsnNode(Type.getObjectType(IITEM_EXT)));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNotCustom));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

                il.add(lNotCustom);
                il.add(fullFrame(new Object[]{ITEM, CLS, BOOL, Opcodes.TOP, CLS}, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(lTryEnd);
                il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

                il.add(lCatch);
                il.add(fullFrame(new Object[]{ITEM, CLS, BOOL}, new Object[]{"java/lang/NoSuchMethodException"}));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));

                il.add(lStore);
                il.add(fullFrame(new Object[]{ITEM, CLS, BOOL, Opcodes.INTEGER}, new Object[]{}));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ANVIL_MAKER, "oalgo$CUSTOM_ENCHANT_CACHE", "L" + CHM + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOOL, "valueOf", "(Z)L" + BOOL + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new InsnNode(Opcodes.IRETURN));
            }
            cn.methods.add(hasCustom);
        }

        // private static IdentityHashMap oalgo$indexByItem(List enchantments)
        if (!hasIndex) {
            MethodNode indexByItem = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$indexByItem",
                "(L" + LIST + ";)L" + IHM + ";",
                null, null
            );
            {
                InsnList il = indexByItem.instructions;
                // 0=enchantments, 1=map(IHM), 2=i(int), 3=n(int), 4=ed(ANVIL_ED), 5=it(Iterator), 6=h(Holder), 7=item(Item), 8=list(ALIST)
                LabelNode lOuter = new LabelNode();
                LabelNode lInner = new LabelNode();
                LabelNode lNextOuter = new LabelNode();
                LabelNode lHasList = new LabelNode();
                LabelNode lDone = new LabelNode();

                il.add(new TypeInsnNode(Opcodes.NEW, IHM));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));

                il.add(lOuter);
                il.add(fullFrame(new Object[]{LIST, IHM, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ANVIL_ED));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_ED, "oalgo$getEnchantment", "()L" + HOLDER + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENCH));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH, "definition", "()L" + ENCH_DEF + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH_DEF, "supportedItems", "()L" + HOLDER_SET + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()L" + ITER + ";", true));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));

                il.add(lInner);
                il.add(fullFrame(new Object[]{LIST, IHM, Opcodes.INTEGER, Opcodes.INTEGER, ANVIL_ED, ITER}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lNextOuter));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
                il.add(new VarInsnNode(Opcodes.ASTORE, 7));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "ENCHANTED_BOOK", "L" + ITEM + ";"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lInner));

                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ALIST));
                il.add(new VarInsnNode(Opcodes.ASTORE, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
                il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
                il.add(new InsnNode(Opcodes.POP));

                il.add(lHasList);
                il.add(fullFrame(new Object[]{LIST, IHM, Opcodes.INTEGER, Opcodes.INTEGER, ANVIL_ED, ITER, Opcodes.TOP, ITEM, ALIST}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

                il.add(lNextOuter);
                il.add(fullFrame(new Object[]{LIST, IHM, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

                il.add(lDone);
                il.add(fullFrame(new Object[]{LIST, IHM, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
            cn.methods.add(indexByItem);
        }

        // Capture EnchantmentData::new Indy from getBookEnchantmentRecipes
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

        // Rewrite getBookEnchantmentRecipes() -> Stream<IJeiAnvilRecipe>
        resetMethod(getBook);
        {
            InsnList il = getBook.instructions;
            // locals:
            // 0=this, 1=registry, 2=enchantments(List), 3=byItem(IHM), 4=result(ALIST),
            // 5=stackIt(Iterator), 6=stack(ItemStack), 7=item(Item), 8=candidates(List),
            // 9=leftInput(List), 10=i(int), 11=cSize(int), 12=ed(ANVIL_ED), 13=books(List), 14=outputs(List)
            LabelNode lStackLoop = new LabelNode();
            LabelNode lUseAll = new LabelNode();
            LabelNode lHaveCand = new LabelNode();
            LabelNode lCandLoop = new LabelNode();
            LabelNode lCandNext = new LabelNode();
            LabelNode lHaveLeft = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ENCHANTMENT", "L" + RES_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/RegistryUtil", "getRegistry", "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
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

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MAKER, "ingredientManager", "L" + IMGR + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMGR, "getAllItemStacks", "()L" + COLL + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lStackLoop);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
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
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER, ITEM_STACK, ITEM}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(lHaveCand);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER, ITEM_STACK, ITEM, LIST}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            il.add(lCandLoop);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER, ITEM_STACK, ITEM, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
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
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MAKER, "itemStackHelper", "Lmezz/jei/common/platform/IPlatformItemStackHelper;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_ED, "canEnchant", "(Lmezz/jei/common/platform/IPlatformItemStackHelper;L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCandNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_ED, "getEnchantedBooks", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_MAKER, "getEnchantedIngredients", "(L" + ITEM_STACK + ";L" + LIST + ";)L" + LIST + ";", false));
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
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER, ITEM_STACK, ITEM, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ANVIL_ED, LIST, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, ANVIL_REC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ANVIL_REC, "<init>", "(L" + LIST + ";L" + LIST + ";L" + LIST + ";L" + IDENT + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lCandNext);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER, ITEM_STACK, ITEM, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCandLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, REGISTRY, LIST, IHM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "stream", "()L" + STREAM + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite getEnchantedIngredients(ItemStack, List<ItemStack>) with a tight indexed loop (zero Stream/lambda churn)
        resetMethod(getEnchIng);
        {
            InsnList il = getEnchIng.instructions;
            // locals: 0=this, 1=left(ItemStack), 2=books(List), 3=size(int), 4=out(ALIST), 5=i(int), 6=book(ItemStack), 7=menu(AnvilMenu), 8=res(ItemStack)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, ITEM_STACK, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MAKER, "anvilMenu", "L" + ANVIL_MENU + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ANVIL_HELPER, "setAnvilMenu", "(L" + ANVIL_MENU + ";L" + ITEM_STACK + ";L" + ITEM_STACK + ";)L" + ANVIL_MENU + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ANVIL_MENU, "slots", "L" + NON_NULL_LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANVIL_MENU, "getResultSlot", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "get", "(I)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lNext);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, ITEM_STACK, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{ANVIL_MAKER, ITEM_STACK, LIST, Opcodes.INTEGER, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Also optimize lambda$getRepairableItems$0 to skip non-damageable & non-repairable items BEFORE allocating ItemStack
        resetMethod(repairLam);
        {
            InsnList il = repairLam.instructions;
            // 0=holder(Holder$Reference), 1=consumer(Consumer), 2=comps(DCM), 3=repairable(Repairable), 4=repairItems(HolderSet), 5=stack(ItemStack), 6=selfRepair(int)
            LabelNode lHasRepairable = new LabelNode();
            LabelNode lProceed = new LabelNode();
            LabelNode lSelfFalse = new LabelNode();
            LabelNode lAfterSelf = new LabelNode();
            LabelNode lEmit = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "components", "()L" + DCM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "REPAIRABLE", "L" + DCT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DCM, "get", "(L" + DCT + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/enchantment/Repairable"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasRepairable));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "MAX_DAMAGE", "L" + DCT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DCM, "has", "(L" + DCT + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lHasRepairable);
            il.add(fullFrame(new Object[]{HOLDER_REF, CONS, DCM, "net/minecraft/world/item/enchantment/Repairable"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/enchantment/Repairable", "items", "()L" + HOLDER_SET + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            LabelNode lAlloc = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.GOTO, lAlloc));

            il.add(lProceed);
            il.add(fullFrame(new Object[]{HOLDER_REF, CONS, DCM, "net/minecraft/world/item/enchantment/Repairable"}, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER_SET, "empty", "()L" + HOLDER_SET + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(lAlloc);
            il.add(fullFrame(new Object[]{HOLDER_REF, CONS, DCM, "net/minecraft/world/item/enchantment/Repairable", HOLDER_SET}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isDamageableItem", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSelfFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/enchantment/EnchantmentHelper", "canStoreEnchantments", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSelfFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterSelf));

            il.add(lSelfFalse);
            il.add(fullFrame(new Object[]{HOLDER_REF, CONS, DCM, "net/minecraft/world/item/enchantment/Repairable", HOLDER_SET, ITEM_STACK}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(lAfterSelf);
            il.add(fullFrame(new Object[]{HOLDER_REF, CONS, DCM, "net/minecraft/world/item/enchantment/Repairable", HOLDER_SET, ITEM_STACK, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
            il.add(new JumpInsnNode(Opcodes.IFGT, lEmit));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lEmit);
            il.add(fullFrame(new Object[]{HOLDER_REF, CONS, DCM, "net/minecraft/world/item/enchantment/Repairable", HOLDER_SET, ITEM_STACK, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, ANVIL_MAKER + "$RepairData"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ANVIL_MAKER + "$RepairData", "<init>", "(L" + ITEM_STACK + ";ZL" + HOLDER_SET + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONS, "accept", "(L" + OBJ + ";)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // 12. mezz.jei.neoforge.platform.IngredientHelper single-pass + Class cache
    // -------------------------------------------------------------------------
    private static int patchNfIngredientHelper(ClassNode cn) {
        requireClass(cn, NF_ING_HELPER);
        MethodNode hasCustom = requireMethod(cn, "hasCustomEnchantmentSupport", "(L" + HOLDER + ";)Z");
        MethodNode getSupported = requireMethod(cn, "getSupportedItems", "(L" + HOLDER + ";)L" + HOLDER_SET + ";");
        boolean hasCache = findField(cn, "oalgo$CLASS_CACHE") != null;
        MethodNode existingFilter = findMethod(cn, "oalgo$filterSinglePass", "(L" + HOLDER_SET + ";L" + HOLDER + ";)L" + HOLDER_SET + ";");
        if (hasCache && existingFilter != null && !callsMethod(existingFilter, HOLDER_SET, "get", "(I)L" + HOLDER + ";")) {
            return 0;
        }

        if (!hasCache) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$CLASS_CACHE", "L" + CHM + ";", null, null
            ));
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            InsnList cinit = new InsnList();
            cinit.add(new TypeInsnNode(Opcodes.NEW, CHM));
            cinit.add(new InsnNode(Opcodes.DUP));
            cinit.add(new IntInsnNode(Opcodes.SIPUSH, 512));
            cinit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, NF_ING_HELPER, "oalgo$CLASS_CACHE", "L" + CHM + ";"));
            if (clinit == null) {
                clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                clinit.instructions.add(cinit);
                clinit.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(clinit);
            } else {
                insertBeforeAllReturns(clinit, cinit);
            }
        }

        // Rewrite hasCustomEnchantmentSupport(Holder<Item>) to cache per Item Class<?>
        resetMethod(hasCustom);
        {
            InsnList il = hasCustom.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lNotCustom = new LabelNode();
            LabelNode lStore = new LabelNode();
            hasCustom.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/NoSuchMethodException"));

            // 0=holder, 1=cls, 2=cached(Boolean), 3=res(int), 4=decl(Class)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJ, "getClass", "()L" + CLS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NF_ING_HELPER, "oalgo$CLASS_CACHE", "L" + CHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BOOL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{HOLDER, CLS, BOOL}, new Object[]{}));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode("supportsEnchantment"));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, CLS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new LdcInsnNode(Type.getObjectType(ITEM_STACK)));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new LdcInsnNode(Type.getObjectType(HOLDER)));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLS, "getMethod", "(L" + STR + ";[L" + CLS + ";)Ljava/lang/reflect/Method;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "getDeclaringClass", "()L" + CLS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode(Type.getObjectType(ITEM)));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNotCustom));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode(Type.getObjectType(IITEM_EXT)));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNotCustom));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

            il.add(lNotCustom);
            il.add(fullFrame(new Object[]{HOLDER, CLS, BOOL, Opcodes.TOP, CLS}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

            il.add(lCatch);
            il.add(fullFrame(new Object[]{HOLDER, CLS, BOOL}, new Object[]{"java/lang/NoSuchMethodException"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Unable to find supportsEnchantment method on Item"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(L" + STR + ";Ljava/lang/Throwable;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lStore);
            il.add(fullFrame(new Object[]{HOLDER, CLS, BOOL, Opcodes.INTEGER}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NF_ING_HELPER, "oalgo$CLASS_CACHE", "L" + CHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOOL, "valueOf", "(Z)L" + BOOL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // Add/upgrade O(N) iterator-based single-pass filter helper (avoids AnyHolderSet.get(int) O(N^2)):
        // private static HolderSet oalgo$filterSinglePass(HolderSet supported, Holder enchantment)
        MethodNode filterSP;
        if (existingFilter != null) {
            filterSP = existingFilter;
            resetMethod(filterSP);
        } else {
            filterSP = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$filterSinglePass",
                "(L" + HOLDER_SET + ";L" + HOLDER + ";)L" + HOLDER_SET + ";",
                null, null
            );
            cn.methods.add(filterSP);
        }
        {
            InsnList il = filterSP.instructions;
            // 0=supported, 1=ench, 2=kept(ALIST), 3=rejected(int), 4=it(ITER), 5=h(HOLDER)
            LabelNode lLoop = new LabelNode();
            LabelNode lKeep = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lRetOrig = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{HOLDER_SET, HOLDER, ALIST, Opcodes.INTEGER, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NF_ING_HELPER, "hasCustomEnchantmentSupport", "(L" + HOLDER + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NF_ING_HELPER, "supportsEnchantment", "(L" + HOLDER + ";L" + HOLDER + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lKeep));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lKeep);
            il.add(fullFrame(new Object[]{HOLDER_SET, HOLDER, ALIST, Opcodes.INTEGER, ITER, HOLDER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{HOLDER_SET, HOLDER, ALIST, Opcodes.INTEGER, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER_SET, "direct", "(L" + LIST + ";)L" + HOLDER_SET_DIRECT + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lRetOrig);
            il.add(fullFrame(new Object[]{HOLDER_SET, HOLDER, ALIST, Opcodes.INTEGER, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite getSupportedItems to use oalgo$filterSinglePass
        resetMethod(getSupported);
        {
            InsnList il = getSupported.instructions;
            LabelNode lCombine = new LabelNode();
            // 0=this, 1=ench, 2=supported, 3=custom(List), 4=combined(ALIST), 5=it(Iterator)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENCH));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH, "definition", "()L" + ENCH_DEF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH_DEF, "supportedItems", "()L" + HOLDER_SET + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NF_ING_HELPER, "oalgo$filterSinglePass", "(L" + HOLDER_SET + ";L" + HOLDER + ";)L" + HOLDER_SET + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NF_ING_HELPER, "getCustomSupportedItems", "(L" + HOLDER_SET + ";L" + HOLDER + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCombine));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCombine);
            il.add(fullFrame(new Object[]{NF_ING_HELPER, HOLDER, HOLDER_SET, LIST}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            LabelNode lAddLoop = new LabelNode();
            LabelNode lAddDone = new LabelNode();
            il.add(lAddLoop);
            il.add(fullFrame(new Object[]{NF_ING_HELPER, HOLDER, HOLDER_SET, LIST, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAddDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAddLoop));

            il.add(lAddDone);
            il.add(fullFrame(new Object[]{NF_ING_HELPER, HOLDER, HOLDER_SET, LIST, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "addAll", "(L" + COLL + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER_SET, "direct", "(L" + LIST + ";)L" + HOLDER_SET_DIRECT + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // 13. GrindstoneRecipeMaker.getDisenchantRecipes canonical output + base cache
    // -------------------------------------------------------------------------
    private static int patchGrindstoneMaker(ClassNode cn) {
        requireClass(cn, GRIND_MAKER);
        String desc = "(Lmezz/jei/common/platform/IPlatformRecipeHelper;L" + GRINDSTONE_MENU + ";)L" + STREAM + ";";
        MethodNode m = requireMethod(cn, "getDisenchantRecipes", desc);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && IHM.equals(ti.desc)) {
                return 0;
            }
        }

        resetMethod(m);
        InsnList il = m.instructions;
        // locals:
        // 0=recipeHelper, 1=grindstoneMenu, 2=registry, 3=platIngHelper, 4=enchList(List),
        // 5=recipes(ALIST), 6=baseCache(IHM), 7=outCache(IHM), 8=enchIt(Iterator),
        // 9=enchRef(Holder$Reference), 10=ench(Enchantment), 11=enchId(Identifier),
        // 12=supported(ALIST), 13=itemIt(Iterator), 14=itemHolder(Holder), 15=baseStack(ItemStack),
        // 16=level(int), 17=maxLvl(int), 18=inputs1(ALIST), 19=inputs2(ALIST), 20=outputs(ALIST),
        // 21=idx(int), 22=supSize(int), 23=enchanted(ItemStack), 24=out(ItemStack)
        LabelNode lEnchLoop = new LabelNode();
        LabelNode lItemLoop = new LabelNode();
        LabelNode lHaveBase = new LabelNode();
        LabelNode lAfterItems = new LabelNode();
        LabelNode lLvlLoop = new LabelNode();
        LabelNode lSupLoop = new LabelNode();
        LabelNode lHaveOut = new LabelNode();
        LabelNode lSupNext = new LabelNode();
        LabelNode lAfterSup = new LabelNode();
        LabelNode lLvlNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ENCHANTMENT", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/RegistryUtil", "getRegistry", "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/common/platform/Services", "PLATFORM", "Lmezz/jei/common/platform/IPlatformHelper;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformHelper", "getIngredientHelper", "()Lmezz/jei/common/platform/IPlatformIngredientHelper;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "listElements", "()L" + STREAM + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "toList", "()L" + LIST + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new TypeInsnNode(Opcodes.NEW, IHM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new TypeInsnNode(Opcodes.NEW, IHM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(lEnchLoop);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_REF));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ENCH_TAGS, "CURSE", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnchLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "value", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENCH));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "key", "()L" + RES_KEY + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformIngredientHelper", "getSupportedItems", "(L" + HOLDER + ";)L" + HOLDER_SET + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        il.add(lItemLoop);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, ITER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterItems));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));

        // baseStack = baseCache.get(itemHolder); if null -> create & put (or ItemStack.EMPTY if !isEnchantable)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBase));

        il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        LabelNode lEnchOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEnchantable", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnchOk));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(lEnchOk);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, ITER, HOLDER, ITEM_STACK}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHaveBase);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, ITER, HOLDER, ITEM_STACK}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lItemLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GRIND_MAKER, "canEnchant", "(Lmezz/jei/common/platform/IPlatformRecipeHelper;L" + ITEM_STACK + ";L" + HOLDER + ";L" + IDENT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lItemLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lItemLoop));

        il.add(lAfterItems);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnchLoop));

        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH, "getMaxLevel", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17));

        il.add(lLvlLoop);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEnchLoop));

        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));

        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));

        il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));

        il.add(lSupLoop);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterSup));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "get", "(I)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));

        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "enchant", "(L" + HOLDER + ";I)V", false));

        // Canonical output cache keyed by baseStack.typeHolder()
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "typeHolder", "()L" + HOLDER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 24));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveOut));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformRecipeHelper", "getGrindstoneResult", "(L" + GRINDSTONE_MENU + ";L" + ITEM_STACK + ";L" + ITEM_STACK + ";)L" + ITEM_STACK + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 24));
        LabelNode lOutStore = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOutStore));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 24));
        il.add(lOutStore);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, HOLDER, ITEM_STACK, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK, ITEM_STACK}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHaveOut);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, HOLDER, ITEM_STACK, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK, ITEM_STACK}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSupNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new VarInsnNode(Opcodes.ALOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lSupNext);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new org.objectweb.asm.tree.IincInsnNode(21, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSupLoop));

        il.add(lAfterSup);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, ALIST, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLvlNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GRIND_MAKER, "getDisenchantmentRecipeUid", "(L" + IDENT + ";I)L" + IDENT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.NEW, GRIND_REC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 20));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, GRIND_REC, "<init>", "(L" + LIST + ";L" + LIST + ";L" + LIST + ";IIL" + IDENT + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lLvlNext);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER, HOLDER_REF, ENCH, IDENT, ALIST, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER}, new Object[]{}));
        il.add(new org.objectweb.asm.tree.IincInsnNode(16, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLvlLoop));

        il.add(lDone);
        il.add(fullFrame(new Object[]{"mezz/jei/common/platform/IPlatformRecipeHelper", GRINDSTONE_MENU, REGISTRY, "mezz/jei/common/platform/IPlatformIngredientHelper", LIST, ALIST, IHM, IHM, ITER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "stream", "()L" + STREAM + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 14. TagInfoRecipeMaker per-registry element cache
    // -------------------------------------------------------------------------
    private static int patchTagInfoMaker(ClassNode cn) {
        requireClass(cn, TAG_MAKER);
        String createDesc = "(L" + ITYPE + ";L" + RES_KEY + ";L" + FUNC + ";L" + IMGR + ";)L" + LIST + ";";
        MethodNode create = requireMethod(cn, "createTagInfoRecipes", createDesc);
        if (findField(cn, "oalgo$MISSING") != null) {
            return 0;
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$MISSING", "L" + OBJ + ";", null, null
        ));
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        InsnList cinit = new InsnList();
        cinit.add(new TypeInsnNode(Opcodes.NEW, OBJ));
        cinit.add(new InsnNode(Opcodes.DUP));
        cinit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
        cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, TAG_MAKER, "oalgo$MISSING", "L" + OBJ + ";"));
        insertBeforeAllReturns(clinit, cinit);

        // private static List oalgo$getIngredientsCached(Registry, TagKey, IIngredientType, Function, IIngredientManager, IIngredientHelper, IdentityHashMap)
        String cachedDesc = "(L" + REGISTRY + ";L" + TAG_KEY + ";L" + ITYPE + ";L" + FUNC + ";L" + IMGR + ";L" + IHELPER + ";L" + IHM + ";)L" + LIST + ";";
        MethodNode getCached = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getIngredientsCached", cachedDesc, null, null);
        {
            InsnList il = getCached.instructions;
            // 0=reg, 1=tagKey, 2=ingType, 3=baseToIng, 4=ingMgr, 5=ingHelper, 6=cache, 7=out(ALIST), 8=it(Iterator), 9=val(Object), 10=cached(Object), 11=ing(Object), 12=typed(ITypedIngredient)
            LabelNode lLoop = new LabelNode();
            LabelNode lMiss = new LabelNode();
            LabelNode lStoreMissing = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "getTagOrEmpty", "(L" + TAG_KEY + ";)L" + ITERABLE + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITERABLE, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(lLoop);
            il.add(fullFrame(new Object[]{REGISTRY, TAG_KEY, ITYPE, FUNC, IMGR, IHELPER, IHM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAG_MAKER, "oalgo$MISSING", "L" + OBJ + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lMiss);
            il.add(fullFrame(new Object[]{REGISTRY, TAG_KEY, ITYPE, FUNC, IMGR, IHELPER, IHM, ALIST, ITER, OBJ, OBJ}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FUNC, "apply", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/ingredients/TypedIngredient", "createAndFilterInvalid", "(L" + IHELPER + ";L" + ITYPE + ";L" + OBJ + ";Z)L" + ITYPED + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lStoreMissing));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "isHiddenFromRecipeViewersByTags", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lStoreMissing));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lStoreMissing);
            il.add(fullFrame(new Object[]{REGISTRY, TAG_KEY, ITYPE, FUNC, IMGR, IHELPER, IHM, ALIST, ITER, OBJ, OBJ, OBJ, ITYPED}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAG_MAKER, "oalgo$MISSING", "L" + OBJ + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{REGISTRY, TAG_KEY, ITYPE, FUNC, IMGR, IHELPER, IHM, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(getCached);

        // Rewrite createTagInfoRecipes(IIngredientType, ResourceKey, Function, IIngredientManager) -> List
        resetMethod(create);
        {
            InsnList il = create.instructions;
            // 0=ingType, 1=regKey, 2=baseToIng, 3=ingMgr, 4=registry, 5=ingHelper, 6=cache(IHM), 7=hiddenPath(String), 8=recipes(ALIST), 9=tagIt(Iterator), 10=tagKey(TagKey), 11=ingredients(List)
            LabelNode lLoop = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/RegistryUtil", "getRegistry", "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMGR, "getIngredientHelper", "(L" + ITYPE + ";)L" + IHELPER + ";", true));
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
            il.add(fullFrame(new Object[]{ITYPE, RES_KEY, FUNC, IMGR, REGISTRY, IHELPER, IHM, STR, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "key", "()L" + TAG_KEY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAG_KEY, "location", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "getPath", "()L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TAG_MAKER, "oalgo$getIngredientsCached", cachedDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));

            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, TAG_REC));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TAG_REC, "<init>", "(L" + TAG_KEY + ";L" + LIST + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lEmpty);
            il.add(fullFrame(new Object[]{ITYPE, RES_KEY, FUNC, IMGR, REGISTRY, IHELPER, IHM, STR, ALIST, ITER, TAG_KEY, LIST}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAG_MAKER, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "isDebugEnabled", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/common/platform/Services", "PLATFORM", "Lmezz/jei/common/platform/IPlatformHelper;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformHelper", "getRenderHelper", "()Lmezz/jei/common/platform/IPlatformRenderHelper;", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformRenderHelper", "getName", "(L" + TAG_KEY + ";)Lnet/minecraft/network/chat/Component;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAG_MAKER, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
            il.add(new LdcInsnNode("No valid ingredients found for {} tag: {} ({})"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()L" + STR + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAG_KEY, "location", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "debug", "(L" + STR + ";L" + OBJ + ";L" + OBJ + ";L" + OBJ + ";)V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{ITYPE, RES_KEY, FUNC, IMGR, REGISTRY, IHELPER, IHM, STR, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // 15. LimitedStringStorageBuilder.oalgo$isLuceneBacked()
    // -------------------------------------------------------------------------
    private static int patchLimitedBuilder(ClassNode cn) {
        requireClass(cn, LIM_BUILDER);
        if (findField(cn, "storageBuilder") == null) {
            throw new IllegalStateException("LimitedStringStorageBuilder.storageBuilder missing");
        }
        if (findMethod(cn, "oalgo$isLuceneBacked", "()Z") != null) {
            return 0;
        }
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isLuceneBacked", "()Z", null, null);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, LIM_BUILDER, "storageBuilder", "L" + ISB + ";"));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, LUC_BUILDER));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 16. ElementSearch parallel pure-Java Lucene build + ITypedIngredient getUid/findElement
    // -------------------------------------------------------------------------
    private static int patchElementSearch(ClassNode cn) {
        requireClass(cn, ELEM_SEARCH);
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + ELEM_PREFIX_PARSER + ";L" + COLL + ";L" + IMGR + ";)V");
        MethodNode rebuildAll = requireMethod(cn, "rebuildSearchIndexes", "(L" + SET + ";L" + COLL + ";)V");
        MethodNode getUid = requireMethod(cn, "getUid", "(L" + ITYPED + ";L" + IMGR + ";)L" + OBJ + ";");
        MethodNode findElem = requireMethod(cn, "findElement", "(L" + ITYPED + ";L" + IHELPER + ";)L" + ILIST_ELEM + ";");
        if (findMethod(cn, "oalgo$rebuildIndexesParallel", "(L" + COLL + ";L" + COLL + ";)V") != null) {
            return 0;
        }

        // Helper: private static ISearchStorage oalgo$populateAndBuild(ISearchStorageBuilder, ArrayList, ArrayList)
        MethodNode buildHelper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$populateAndBuild", "(L" + ISB + ";L" + ALIST + ";L" + ALIST + ";)L" + ISS + ";", null, null
        );
        {
            InsnList bil = buildHelper.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lBuild = new LabelNode();
            bil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bil.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
            bil.add(new InsnNode(Opcodes.ICONST_0));
            bil.add(new VarInsnNode(Opcodes.ISTORE, 3));
            bil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "size", "()I", false));
            bil.add(new VarInsnNode(Opcodes.ISTORE, 4));
            bil.add(lLoop);
            bil.add(fullFrame(new Object[]{ISB, ALIST, ALIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            bil.add(new VarInsnNode(Opcodes.ILOAD, 3));
            bil.add(new VarInsnNode(Opcodes.ILOAD, 4));
            bil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBuild));
            bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bil.add(new VarInsnNode(Opcodes.ILOAD, 3));
            bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "get", "(I)L" + OBJ + ";", false));
            bil.add(new TypeInsnNode(Opcodes.CHECKCAST, STR));
            bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
            bil.add(new VarInsnNode(Opcodes.ILOAD, 3));
            bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "get", "(I)L" + OBJ + ";", false));
            bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ELEM_SEARCH, "putIfNotBlank", "(L" + ISB + ";L" + STR + ";L" + OBJ + ";)V", false));
            bil.add(new IincInsnNode(3, 1));
            bil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            bil.add(lBuild);
            bil.add(fullFrame(new Object[]{ISB, ALIST, ALIST}, new Object[]{}));
            bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ISB, "build", "()L" + ISS + ";", true));
            bil.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(buildHelper);

        // Helper: private static boolean oalgo$isSafeParallelBuilder(ISearchStorageBuilder)
        MethodNode safeCheck = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isSafeParallelBuilder", "(L" + ISB + ";)Z", null, null
        );
        {
            InsnList il = safeCheck.instructions;
            LabelNode lCheckLim = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LUC_BUILDER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckLim));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lCheckLim);
            il.add(fullFrame(new Object[]{ISB}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIM_BUILDER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIM_BUILDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIM_BUILDER, "oalgo$isLuceneBacked", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lFalse);
            il.add(fullFrame(new Object[]{ISB}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(safeCheck);

        // Helper: private void oalgo$rebuildIndexesParallel(Collection<ElementSearchIndex> indexes, Collection<IListElementInfo<?>> elements)
        MethodNode par = new MethodNode(
            Opcodes.ACC_PRIVATE, "oalgo$rebuildIndexesParallel", "(L" + COLL + ";L" + COLL + ";)V", null, null
        );
        {
            InsnList il = par.instructions;
            // locals:
            // 0=this, 1=indexes(Collection), 2=elements(Collection),
            // 3=idxCount(int), 4=prefixInfos(ALIST), 5=futures(ALIST), 6=idxIt(Iterator),
            // 7=idx(ElementSearchIndex), 8=info(PrefixInfo), 9=builder(ISB),
            // 10=elemIt(Iterator), 11=elemInfo(IListElementInfo), 12=elem(IListElement), 13=strIt(Iterator), 14=str(String),
            // 15=keys(ALIST), 16=vals(ALIST), 17=isPar(int)
            LabelNode lSingleLoop = new LabelNode();
            LabelNode lMulti = new LabelNode();
            LabelNode lIdxLoop = new LabelNode();
            LabelNode lNoBuf = new LabelNode();
            LabelNode lElemLoop = new LabelNode();
            LabelNode lStrLoop = new LabelNode();
            LabelNode lPutSync = new LabelNode();
            LabelNode lDispatchBuild = new LabelNode();
            LabelNode lSyncBuild = new LabelNode();
            LabelNode lJoinStart = new LabelNode();
            LabelNode lJoinLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lMulti));

            // Sequential path for 0 or 1 index
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lSingleLoop);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ELEM_IDX));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_SEARCH, "rebuildSearchIndex", "(L" + ELEM_IDX + ";L" + COLL + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSingleLoop));

            // Parallel pipelined path for >= 2 indexes
            il.add(lMulti);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lIdxLoop);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lJoinStart));

            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ELEM_IDX));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ELEM_SEARCH, "elementPrefixParser", "L" + ELEM_PREFIX_PARSER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_PREFIX_PARSER, "getPrefixInfo", "(L" + ELEM_IDX + ";)L" + PREFIX_INFO + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PREFIX_INFO, "createStorageBuilder", "()L" + ISB + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ELEM_SEARCH, "oalgo$isSafeParallelBuilder", "(L" + ISB + ";)Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));

            // Extract strings on caller/render thread if mode != DISABLED
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PREFIX_INFO, "getMode", "()L" + SEARCH_MODE + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SEARCH_MODE, "DISABLED", "L" + SEARCH_MODE + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDispatchBuild));

            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNoBuf));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new TypeInsnNode(Opcodes.NEW, ALIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));

            il.add(lNoBuf);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, ELEM_IDX, PREFIX_INFO, ISB, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(lElemLoop);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, ELEM_IDX, PREFIX_INFO, ISB, ITER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDispatchBuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ILIST_INFO));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ILIST_INFO, "getElement", "()L" + ILIST_ELEM + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PREFIX_INFO, "getStrings", "(L" + OBJ + ";)L" + COLL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));

            il.add(lStrLoop);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, ELEM_IDX, PREFIX_INFO, ISB, ITER, ILIST_INFO, ILIST_ELEM, ITER, Opcodes.TOP, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lElemLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, STR));
            il.add(new VarInsnNode(Opcodes.ASTORE, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPutSync));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStrLoop));

            il.add(lPutSync);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, ELEM_IDX, PREFIX_INFO, ISB, ITER, ILIST_INFO, ILIST_ELEM, ITER, STR, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ELEM_SEARCH, "putIfNotBlank", "(L" + ISB + ";L" + STR + ";L" + OBJ + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStrLoop));

            il.add(lDispatchBuild);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, ELEM_IDX, PREFIX_INFO, ISB, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSyncBuild));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new InvokeDynamicInsnNode(
                "get",
                "(L" + ISB + ";L" + ALIST + ";L" + ALIST + ";)L" + SUPPLIER + ";",
                LMF,
                Type.getMethodType("()L" + OBJ + ";"),
                new Handle(Opcodes.H_INVOKESTATIC, ELEM_SEARCH, "oalgo$populateAndBuild", "(L" + ISB + ";L" + ALIST + ";L" + ALIST + ";)L" + ISS + ";", false),
                Type.getMethodType("()L" + ISS + ";")
            ));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CF, "supplyAsync", "(L" + SUPPLIER + ";)L" + CF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lIdxLoop));

            il.add(lSyncBuild);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, ELEM_IDX, PREFIX_INFO, ISB, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, ALIST, ALIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ISB, "build", "()L" + ISS + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CF, "completedFuture", "(L" + OBJ + ";)L" + CF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lIdxLoop));

            // Join in deterministic order
            il.add(lJoinStart);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // reuse slot 7 as int i
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // reuse slot 8 as int n

            il.add(lJoinLoop);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER, ALIST, ALIST, ITER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "get", "(I)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PREFIX_INFO));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALIST, "get", "(I)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CF));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CF, "join", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ISS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ELEM_SEARCH, "prefixedSearchables", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new TypeInsnNode(Opcodes.NEW, PREF_SEARCH));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PREF_SEARCH, "<init>", "(L" + ISS + ";L" + PREFIX_INFO + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new org.objectweb.asm.tree.IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lJoinLoop));

            il.add(lDone);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, COLL, COLL, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(par);

        // Rewrite ElementSearch.<init>
        resetMethod(ctor);
        {
            InsnList il = ctor.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lAfter = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ELEM_SEARCH, "prefixedSearchables", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "mezz/jei/common/search/CombinedSearchables"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "mezz/jei/common/search/CombinedSearchables", "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ELEM_SEARCH, "combinedSearchables", "Lmezz/jei/common/search/CombinedSearchables;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ELEM_SEARCH, "allElements", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ELEM_SEARCH, "elementPrefixParser", "L" + ELEM_PREFIX_PARSER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_PREFIX_PARSER, "getNoPrefix", "()L" + PREFIX_INFO + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, ELEM_SEARCH, "noPrefix", "L" + PREFIX_INFO + ";"));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lLoop);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, ELEM_PREFIX_PARSER, COLL, IMGR, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ILIST_INFO));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ILIST_INFO, "getElement", "()L" + ILIST_ELEM + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ILIST_INFO, "getTypedIngredient", "()L" + ITYPED + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ELEM_SEARCH, "getUid", "(L" + ITYPED + ";L" + IMGR + ";)L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ELEM_SEARCH, "allElements", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lAfter);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, ELEM_PREFIX_PARSER, COLL, IMGR, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ELEM_IDX, "values", "()[L" + ELEM_IDX + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "asList", "([L" + OBJ + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_SEARCH, "oalgo$rebuildIndexesParallel", "(L" + COLL + ";L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_SEARCH, "updateCombinedSearchables", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Rewrite rebuildSearchIndexes(Set, Collection)
        resetMethod(rebuildAll);
        {
            InsnList il = rebuildAll.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            rebuildAll.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_SEARCH, "oalgo$rebuildIndexesParallel", "(L" + COLL + ";L" + COLL + ";)V", false));
            il.add(lTryEnd);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_SEARCH, "updateCombinedSearchables", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lCatch);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, SET, COLL}, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ELEM_SEARCH, "updateCombinedSearchables", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ATHROW));
        }

        // Rewrite getUid to use ITypedIngredient overload (zero ItemStack materialization!)
        resetMethod(getUid);
        {
            InsnList il = getUid.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getType", "()L" + ITYPE + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IMGR, "getIngredientHelper", "(L" + ITYPE + ";)L" + IHELPER + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "getUid", "(L" + ITYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite findElement to use ITypedIngredient overload
        resetMethod(findElem);
        {
            InsnList il = findElem.instructions;
            LabelNode lRetNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UID_CTX, "Ingredient", "L" + UID_CTX + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IHELPER, "getUid", "(L" + ITYPED + ";L" + UID_CTX + ";)L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, ELEM_SEARCH, "allElements", "L" + MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ILIST_ELEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ILIST_ELEM, "getTypedIngredient", "()L" + ITYPED + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getType", "()L" + ITYPE + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPED, "getType", "()L" + ITYPE + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITYPE, "equals", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lRetNull);
            il.add(fullFrame(new Object[]{ELEM_SEARCH, ITYPED, IHELPER, OBJ, ILIST_ELEM}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // 17. jeresources.util.LootTableHelper.getEntryWeight cached reflection Field
    //     (preserves existing oalgo$safeAdd untouched!)
    // -------------------------------------------------------------------------
    private static int patchJerLootHelper(ClassNode cn) {
        requireClass(cn, JER_LOOT);
        String ucb = "net/minecraft/world/level/storage/loot/entries/UniformContainerBase";
        MethodNode m = requireMethod(cn, "getEntryWeight", "(L" + ucb + ";)I");
        if (findField(cn, "oalgo$weightField") != null) {
            return 0;
        }
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$weightField", "Ljava/lang/reflect/Field;", null, null
        ));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$weightFieldInit", "Z", null, null
        ));

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lTryInit = new LabelNode();
        LabelNode lTryInitEnd = new LabelNode();
        LabelNode lCatchInit = new LabelNode();
        LabelNode lAfterInit = new LabelNode();
        LabelNode lTryRead = new LabelNode();
        LabelNode lTryReadEnd = new LabelNode();
        LabelNode lCatchRead = new LabelNode();
        LabelNode lRetOne = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryInit, lTryInitEnd, lCatchInit, "java/lang/ReflectiveOperationException"));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryRead, lTryReadEnd, lCatchRead, "java/lang/ReflectiveOperationException"));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JER_LOOT, "oalgo$weightFieldInit", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAfterInit));

        il.add(lTryInit);
        il.add(new LdcInsnNode(Type.getObjectType(ucb)));
        il.add(new LdcInsnNode("weight"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLS, "getDeclaredField", "(L" + STR + ";)Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JER_LOOT, "oalgo$weightField", "Ljava/lang/reflect/Field;"));
        il.add(lTryInitEnd);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JER_LOOT, "oalgo$weightFieldInit", "Z"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterInit));

        il.add(lCatchInit);
        il.add(fullFrame(new Object[]{ucb}, new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, JER_LOOT, "oalgo$weightFieldInit", "Z"));

        il.add(lAfterInit);
        il.add(fullFrame(new Object[]{ucb}, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JER_LOOT, "oalgo$weightField", "Ljava/lang/reflect/Field;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetOne));
        il.add(lTryRead);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "getInt", "(L" + OBJ + ";)I", false));
        il.add(lTryReadEnd);
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCatchRead);
        il.add(fullFrame(new Object[]{ucb, "java/lang/reflect/Field"}, new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRetOne);
        il.add(fullFrame(new Object[]{ucb, "java/lang/reflect/Field"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return 1;
    }

    // -------------------------------------------------------------------------
    // 18. jeresources.jei.enchantment.EnchantmentWrapper.create shared List cache
    // -------------------------------------------------------------------------
    private static int patchJerEnchWrapper(ClassNode cn) {
        requireClass(cn, JER_WRAP);
        MethodNode m = requireMethod(cn, "create", "(L" + ITEM_STACK + ";)L" + JER_WRAP + ";");
        if (findField(cn, "oalgo$LIST_CACHE") != null) {
            return 0;
        }
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$LIST_CACHE", "L" + IHM + ";", null, null
        ));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList cinit = new InsnList();
        cinit.add(new TypeInsnNode(Opcodes.NEW, IHM));
        cinit.add(new InsnNode(Opcodes.DUP));
        cinit.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        cinit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
        cinit.add(new FieldInsnNode(Opcodes.PUTSTATIC, JER_WRAP, "oalgo$LIST_CACHE", "L" + IHM + ";"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(cinit);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            insertBeforeAllReturns(clinit, cinit);
        }

        // Rewrite create(ItemStack):
        // Set set = EnchantmentRegistry.getInstance().getEnchantments(stack);
        // if (set == null || set.isEmpty()) return null;
        // List list;
        // synchronized (oalgo$LIST_CACHE) {
        //   list = (List) oalgo$LIST_CACHE.get(set);
        //   if (list == null) {
        //     if (oalgo$LIST_CACHE.size() >= 16384) oalgo$LIST_CACHE.clear();
        //     list = List.copyOf(set);
        //     oalgo$LIST_CACHE.put(set, list);
        //   }
        // }
        // return new EnchantmentWrapper(stack, list);
        resetMethod(m);
        InsnList il = m.instructions;
        // 0=stack, 1=set(Set), 2=lock(IHM), 3=list(List), 4=ex(Throwable)
        LabelNode lRetNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNoClear = new LabelNode();
        LabelNode lHaveList = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JER_REG, "getInstance", "()L" + JER_REG + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JER_REG, "getEnchantments", "(L" + ITEM_STACK + ";)L" + SET + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetNull));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JER_WRAP, "oalgo$LIST_CACHE", "L" + IHM + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITORENTER));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveList));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 16384));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "clear", "()V", false));

        il.add(lNoClear);
        il.add(fullFrame(new Object[]{ITEM_STACK, SET, IHM, LIST}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHaveList);
        il.add(fullFrame(new Object[]{ITEM_STACK, SET, IHM, LIST}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lTryEnd);

        il.add(new TypeInsnNode(Opcodes.NEW, JER_WRAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JER_WRAP, "<init>", "(L" + ITEM_STACK + ";L" + LIST + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(fullFrame(new Object[]{ITEM_STACK, SET, IHM}, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lRetNull);
        il.add(fullFrame(new Object[]{ITEM_STACK, SET}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    private static void insertBeforeAllReturns(MethodNode mn, InsnList snippet) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                rets.add(n);
            }
        }
        if (rets.isEmpty()) {
            throw new IllegalStateException("No RETURN found in " + mn.name);
        }
        for (int i = 0; i < rets.size(); i++) {
            AbstractInsnNode ret = rets.get(i);
            if (i == rets.size() - 1) {
                mn.instructions.insertBefore(ret, snippet);
            } else {
                InsnList clone = new InsnList();
                for (AbstractInsnNode c = snippet.getFirst(); c != null; c = c.getNext()) {
                    clone.add(c.clone(null));
                }
                mn.instructions.insertBefore(ret, clone);
            }
        }
    }
}
"""


def find_asm_jars() -> list[Path]:
    needed = ("asm", "asm-tree", "asm-util", "asm-analysis", "asm-commons")
    roots: list[Path] = []
    gradle_home = os.environ.get("GRADLE_USER_HOME")
    if gradle_home:
        roots.append(Path(gradle_home) / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for art in needed:
            art_dir = root / art
            if not art_dir.is_dir():
                continue
            candidates = sorted(
                p for p in art_dir.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if candidates:
                found[art] = candidates[-1]
        if len(found) == len(needed):
            return [found[a] for a in needed]
    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis, asm-commons)")


def compile_java_patcher(tmp_dir: Path, asm_jars: list[Path]) -> tuple[Path, str]:
    src_file = tmp_dir / "PatchJeiSpeedMemory.java"
    src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    proc = subprocess.run(
        ["javac", "-cp", cp, "-d", str(tmp_dir), str(src_file)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    run_cp = os.pathsep.join([str(tmp_dir), *[str(p) for p in asm_jars]])
    return tmp_dir, run_cp


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.oalgo_tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[zipfile.ZipInfo, bytes]] = {}
        for info in zin.infolist():
            name = info.filename
            if SIG_RE.match(name):
                continue
            data = replacements.get(name)
            if data is None:
                data = zin.read(name)
            entries[name] = (info, data)
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            orig_info, data = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.create_system = 0
            zi.external_attr = orig_info.external_attr & 0xFFFF0000
            if name.endswith("/") or (name.startswith("META-INF/jarjar/") and name.endswith(".jar")):
                zi.compress_type = zipfile.ZIP_STORED
                zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
    os.replace(tmp_jar, jar_path)


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            jars.append(p)
        elif p.is_dir():
            matched = sorted(
                j for j in p.glob("*.jar")
                if "jei-suite" in j.name.lower()
            )
            jars.extend(matched)
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return jars


def process_jar(jar_path: Path, mode: str, run_cp: str, work_dir: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        missing = [cls for _, cls in TARGET_CLASSES if cls not in names]
        if missing:
            sys.stderr.write(f"[ERROR] {jar_path.name}: missing required classes: {missing[:5]}\n")
            return 2
        extracted: list[tuple[str, str, Path]] = []
        cmd_args = ["java", "-cp", run_cp, "PatchJeiSpeedMemory", mode]
        for idx, (op, cls) in enumerate(TARGET_CLASSES):
            out_path = work_dir / f"cls_{idx}_{op}.class"
            out_path.write_bytes(zin.read(cls))
            extracted.append((op, cls, out_path))
            cmd_args.extend([op, str(out_path)])

    proc = subprocess.run(cmd_args, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(f"[ERROR] {jar_path.name}: java patcher failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}\n")
        return 2

    total_changed = -1
    changed_ops: list[str] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("TOTAL:"):
            total_changed = int(line.split(":", 1)[1])
        elif ":" in line:
            op_name, cnt_s = line.split(":", 1)
            if int(cnt_s) > 0:
                changed_ops.append(f"{op_name}={cnt_s}")

    if total_changed < 0:
        sys.stderr.write(f"[ERROR] {jar_path.name}: unexpected patcher output:\n{proc.stdout}\n")
        return 2

    if mode == "check":
        if total_changed == 0:
            print(f"[jei-speed] {jar_path.name}: UP_TO_DATE")
            return 0
        print(f"[jei-speed] {jar_path.name}: PENDING (sites={total_changed}: {', '.join(changed_ops)})")
        return 1

    # apply mode
    if total_changed == 0:
        print(f"[jei-speed] {jar_path.name}: UP_TO_DATE (no rewrite needed)")
        return 0

    replacements: dict[str, bytes] = {}
    for _, cls, out_path in extracted:
        replacements[cls] = out_path.read_bytes()
    rewrite_jar_deterministic(jar_path, replacements)
    print(f"[jei-speed] {jar_path.name}: APPLIED (sites={total_changed}: {', '.join(changed_ops)})")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Deep-Java JEI startup speed & recipe-memory optimizer for JEI-Suite-26.4.jar")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Check whether target JAR(s) need patching")
    g.add_argument("--apply", action="store_true", help="Apply optimizations deterministically")
    parser.add_argument("paths", nargs="+", help="Path(s) to JEI-Suite-26.4.jar or directory containing it")
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    try:
        jars = collect_target_jars(args.paths)
        if not jars:
            sys.stderr.write("[ERROR] No matching JEI-Suite JAR found in target paths\n")
            return 2
        asm_jars = find_asm_jars()
        with tempfile.TemporaryDirectory(prefix="oalgo_jei_speed_") as td:
            td_path = Path(td)
            _, run_cp = compile_java_patcher(td_path, asm_jars)
            worst_rc = 0
            for idx, jar_path in enumerate(jars):
                jar_work = td_path / f"jar_{idx}"
                jar_work.mkdir(parents=True, exist_ok=True)
                rc = process_jar(jar_path, mode, run_cp, jar_work)
                if rc == 2:
                    return 2
                if rc > worst_rc:
                    worst_rc = rc
            return worst_rc
    except Exception as exc:
        sys.stderr.write(f"[ERROR] {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
