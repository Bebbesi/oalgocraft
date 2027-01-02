#!/usr/bin/env python3
"""Wave 5 (MC 26.4 / NeoForge 26.4.0.32-beta) Slow Non-Create JEI Plugin Optimizer & Disconnect-Race Fixer.

Deterministic, idempotent OW2 ASM 9.x patcher supporting --check and --apply on
the 8 slow non-Create, non-JEI mod suite JARs (KairaVK EXCLUDED):

  1. Macaws-Suite-26.4.jar (framedblocks — 36.26s -> <0.2s):
     - io/github/xfacthd/framedblocks/common/compat/jei/camo/CamoCraftingHelper:
       Rewrite scanForItems(IIngredientManager) with disconnect guard + direct
       single-pass BuiltInRegistries.BLOCK scan (zero ItemStack allocations for
       ~36.5k non-framed blocks once 100 camo examples are found, with early-break
       fallback on ingredientManager only if <100 camos found).

  2. TwilightForest-Suite-26.4.jar (twilightforest — 15.58s):
     - twilightforest/compat/RecipeViewerConstants:
       * getDisplayResult: fast-path ItemStackSlotDisplay, ItemSlotDisplay, and
         SlotDisplay$Empty before falling back to resolveForFirstStack.
       * getAllUncraftingRecipes: replace multi-stage Stream + removeIf with
         zero-Stream loop; hoist config flags & HashSet blacklists; skip
         id.toString() when recipe blacklist is empty; reject ShapelessRecipe
         and blacklisted mods/recipes BEFORE resolving display result.
     - twilightforest/compat/jei/categories/JEIUncraftingCategory:
       * setRecipe: call recipe.display() ONCE instead of 4x; fast-skip Empty,
         fast-path ItemSlotDisplay/ItemStackSlotDisplay (zero Stream/List), and
         filter general SlotDisplay stacks via zero-Stream loop helper.

  3. Mekanism-Suite-26.4.jar (mekanism — 13.49s + 514 disconnect-race exceptions):
     - mekanism/client/recipe_viewer/jei/MekanismSubtypeInterpreter:
       Guard getSubtypeData(ItemStack, UidContext) against null Minecraft/level
       and catch IllegalStateException|NullPointerException -> return null
       (eliminates 508x config-not-loaded ISE + 6x uninitialized chemical NPE).
     - mekanism/client/recipe_viewer/RecipeViewerUtils:
       Guard getLiquificationRecipes() on disconnect + pre-check
       item.components().get(DataComponents.FOOD) nutrition > 0 BEFORE
       item.getDefaultInstance() (~52,000 fewer ItemStack allocations).
     - mekanism/client/recipe_viewer/jei/BaseRecipeCategory:
       Fast-path FluidStackSlotDisplay / WithRemainder(FluidStackSlotDisplay)
       in init(...) to read FluidStackTemplate.amount() directly without
       SlotDisplay.resolve() -> Stream -> IntStream -> max().
     - mekanism/client/recipe_viewer/jei/machine/ItemStackToFluidOptionalItemRecipeCategory:
       In setRecipe(...), skip redundant SlotDisplay.resolve on outputItem slot
       when outputDisplay is a pure FluidStackSlotDisplay (no item remainder).

  4. Supplementaries-Suite-26.4.jar (supplementaries — 4.91s):
     - net/mehvahdjukaar/supplementaries/integration/JEICompat:
       Guard disconnect + batch all 18+ RecipeSpecialDisplayOutput emissions
       into ONE ArrayList and invoke registry.addRecipes(CRAFTING, list) ONCE.
     - net/mehvahdjukaar/supplementaries/common/items/crafting/SpecialRecipeDisplays:
       * createTippedBambooSpikesRecipes: hoist shared BambooSpikes &
         LingeringPotion Ingredients + CraftingBookInfo once outside loop; drop
         wasteful .toList() copy and per-potion dummy ItemStack allocations.
       * createSoapCleanRecipe: hoist SOAP_DYE_CLEAN_BLACKLIST into HashSet +
         hoist CraftingBookInfo; skip BlocksColorAPI.getKey(item) & List.contains
         when blacklist is empty.

  5. Tinkers-Suite-26.4.jar (tconstruct — 5.99s: 3.04s registerAdvanced + 2.95s registerRecipes):
     - slimeknights/tconstruct/plugin/jei/JEIPlugin:
       Add WeakReference<RecipeMap> session cache deduplicating expensive
       RecipeHelper.getJEIRecipes calls shared between registerAdvanced and
       registerRecipes (CASTING_BASIN, CASTING_TABLE, TINKER_STATION /
       IDisplayToolTinkering) and findFirstCraftingHolder(CraftingTableRepairKitRecipe);
       returns defensive ArrayList copy; guards level == null; clears cache in
       onRuntimeAvailable and adds onRuntimeUnavailable().
       PRESERVES oalgo$safeConfigString & oalgo$findFirst (patch_s50_jar_11_26_4.py).
     - slimeknights/tconstruct/plugin/jei/melting/MeltingFuelHandler:
       Shrink initial ArrayList & Object2IntOpenHashMap capacities from
       allStacks.size() (82k!) to 256; fast-skip stacks with empty component
       patch whose item lacks DataComponents.COOKING_FUEL.

  6. Occultism-Suite-26.4.jar (occultism — 2.34s):
     - com/klikli_dev/occultism/integration/jei/impl/recipes/BattlefieldRecipeCategory:
       Change slot (8, 4) (#c:tools) from RecipeIngredientRole.INPUT to
       RENDER_ONLY and cache safe TagSlotDisplay (eliminates ~1.2M ItemStack
       expansions & focus links at startup while preserving GUI display).
     - com/klikli_dev/occultism/integration/jei/impl/JeiPlugin:
       Guard registerRecipes on level == null; harden getRecipes against null
       RecipeMap or non-List Collection; add onRuntimeUnavailable() clearing
       static runtime.
       NEVER touches RitualRecipeCategory, OalgoOccultismJeiHelper, or SpiritTradeRecipeCategory.

  7. Magic-Suite-26.4.jar (hexerei — 2.68s):
     - net/joefoxe/hexerei/integration/jei/HexereiJei:
       Guard registerRecipes on level == null; merge 4 separate CRAFTING
       RecipeMap stream scans into ONE single pass; replace O(W^2)
       woodcutterList.contains(r) dedup with HashSet; add onRuntimeUnavailable()
       clearing runtime, jeiRuntime & recipeMap.
     - net/joefoxe/hexerei/integration/jei/BottlingRecipeJEI:
       Replace O(P*R) nested recipeList.forEach + AtomicBoolean scan with O(1)
       HashSet<FluidResource>; hoist Ingredient.of(Items.GLASS_BOTTLE) once.
     - net/joefoxe/hexerei/integration/jei/WoodcutterRecipeCategory:
       Fast-path ingredientCount == 1 -> slot.add(Ingredient) directly (zero
       Stream/ItemStack list expansion); zero-Stream loop when count > 1.

  8. AE2-Suite-26.4.jar (ae2 — bulk runtime removal + P2P 53.7k x N scan):
     - appeng/client/integrations/jei/JEIPlugin:
       * registerP2PAttunement: invert API-tunnel scan to ONE single pass over
         BuiltInRegistries.ITEM (53.7k ItemStacks once instead of 53.7k x N);
         PRESERVES oalgocraft$addTagAttunement (patch_swarm_run8_jei_26_4.py).
       * onRuntimeAvailable: merge debug tools + 8,475 facades into ONE single
         removeIngredientsAtRuntime call; PRESERVES Collection.isEmpty()Z
         (patch_swarm_v24_ae2_jei_empty_facades_26_4.py).
       * onRuntimeUnavailable: clear static jeiRuntime = null.

Safety invariants:
- Strictly uses ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
  ONLY (NEVER COMPUTE_FRAMES), with explicit F_FULL FrameNodes.
- Every modified class passes CheckClassAdapter + BasicVerifier before write.
- Preserves ZIP_STORED on all nested JARs (META-INF/jarjar/*.jar, META-INF/jars/*.jar)
  and directories; strips JAR signatures; atomic file replace + ZIP integrity check.

Usage:
  py -3 port/tools/patch_jei_slow_plugins_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -3 port/tools/patch_jei_slow_plugins_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit codes: 0 ok/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_jars, find_java_tools, verify_zip_integrity

TARGET_JARS = (
    "Macaws-Suite-26.4.jar",
    "TwilightForest-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "Supplementaries-Suite-26.4.jar",
    "Tinkers-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
    "Magic-Suite-26.4.jar",
    "AE2-Suite-26.4.jar",
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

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
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class JeiSlowPluginsPatcher {
    private static final int RC_OK = 0;
    private static final int RC_PENDING = 1;
    private static final int RC_ERROR = 2;

    private static final String MARKER_FIELD = "oalgo$w5JeiSlowPluginsPatched";

    // Target JAR filenames
    private static final String JAR_MACAWS = "Macaws-Suite-26.4.jar";
    private static final String JAR_TF = "TwilightForest-Suite-26.4.jar";
    private static final String JAR_MEK = "Mekanism-Suite-26.4.jar";
    private static final String JAR_SUPP = "Supplementaries-Suite-26.4.jar";
    private static final String JAR_TCON = "Tinkers-Suite-26.4.jar";
    private static final String JAR_OCC = "Occultism-Suite-26.4.jar";
    private static final String JAR_MAGIC = "Magic-Suite-26.4.jar";
    private static final String JAR_AE2 = "AE2-Suite-26.4.jar";

    // Common Java types
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String CLS = "java/lang/Class";
    private static final String LIST = "java/util/List";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String COLL = "java/util/Collection";
    private static final String SET = "java/util/Set";
    private static final String HASH_SET = "java/util/HashSet";
    private static final String MAP = "java/util/Map";
    private static final String MAP_ENTRY = "java/util/Map$Entry";
    private static final String HASH_MAP = "java/util/HashMap";
    private static final String ITER = "java/util/Iterator";
    private static final String OPT = "java/util/Optional";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String PRED = "java/util/function/Predicate";
    private static final String FUNC = "java/util/function/Function";
    private static final String TO_INT_FN = "java/util/function/ToIntFunction";
    private static final String SUPPLIER = "java/util/function/Supplier";
    private static final String CONSUMER = "java/util/function/Consumer";
    private static final String WEAK_REF = "java/lang/ref/WeakReference";

    // MC / NeoForge types
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String CLEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    private static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String DEF_REG = "net/minecraft/core/DefaultedRegistry";
    private static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    private static final String IDENT = "net/minecraft/resources/Identifier";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEMS = "net/minecraft/world/item/Items";
    private static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_TPL = "net/minecraft/world/item/ItemStackTemplate";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String COMP = "net/minecraft/network/chat/Component";
    private static final String MCOMP = "net/minecraft/network/chat/MutableComponent";
    private static final String DATA_COMPS = "net/minecraft/core/component/DataComponents";
    private static final String DC_TYPE = "net/minecraft/core/component/DataComponentType";
    private static final String DC_MAP = "net/minecraft/core/component/DataComponentMap";
    private static final String FOOD_PROPS = "net/minecraft/world/food/FoodProperties";
    private static final String CONTEXT_MAP = "net/minecraft/util/context/ContextMap";
    private static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    private static final String RECIPE_COMMON = "net/minecraft/world/item/crafting/Recipe$CommonInfo";
    private static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    private static final String CRAFT_RECIPE = "net/minecraft/world/item/crafting/CraftingRecipe";
    private static final String CRAFT_BOOK_INFO = "net/minecraft/world/item/crafting/CraftingRecipe$CraftingBookInfo";
    private static final String CRAFT_BOOK_CAT = "net/minecraft/world/item/crafting/CraftingBookCategory";
    private static final String SHAPELESS_RECIPE = "net/minecraft/world/item/crafting/ShapelessRecipe";
    private static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    private static final String REC_DISPLAY = "net/minecraft/world/item/crafting/display/RecipeDisplay";
    private static final String SHAPED_DISP = "net/minecraft/world/item/crafting/display/ShapedCraftingRecipeDisplay";
    private static final String SHAPELESS_DISP = "net/minecraft/world/item/crafting/display/ShapelessCraftingRecipeDisplay";
    private static final String SLOT_DISP = "net/minecraft/world/item/crafting/display/SlotDisplay";
    private static final String SLOT_DISP_EMPTY = "net/minecraft/world/item/crafting/display/SlotDisplay$Empty";
    private static final String SLOT_DISP_ITEM = "net/minecraft/world/item/crafting/display/SlotDisplay$ItemSlotDisplay";
    private static final String SLOT_DISP_STACK = "net/minecraft/world/item/crafting/display/SlotDisplay$ItemStackSlotDisplay";
    private static final String SLOT_DISP_TAG = "net/minecraft/world/item/crafting/display/SlotDisplay$TagSlotDisplay";
    private static final String SLOT_DISP_REM = "net/minecraft/world/item/crafting/display/SlotDisplay$WithRemainder";
    private static final String DISP_FACTORY = "net/minecraft/world/item/crafting/display/DisplayContentsFactory";
    private static final String POTION = "net/minecraft/world/item/alchemy/Potion";
    private static final String POTION_CONTENTS = "net/minecraft/world/item/alchemy/PotionContents";
    private static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String FLUID_STACK_TPL = "net/neoforged/neoforge/fluids/FluidStackTemplate";
    private static final String FLUID_RES = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String FLUID_SLOT_DISP = "net/neoforged/neoforge/fluids/crafting/display/FluidStackSlotDisplay";
    private static final String FLUID_FACTORY = "net/neoforged/neoforge/fluids/crafting/display/FluidStackContentsFactory";
    private static final String NF_TAGS_ITEMS = "net/neoforged/neoforge/common/Tags$Items";
    private static final String DEF_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";

    // JEI API types
    private static final String JEI_VANILLA = "mezz/jei/api/constants/VanillaTypes";
    private static final String JEI_REC_TYPES = "mezz/jei/api/constants/RecipeTypes";
    private static final String JEI_ING_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    private static final String JEI_ING_TYPE_SUB = "mezz/jei/api/ingredients/IIngredientTypeWithSubtypes";
    private static final String JEI_ING_MGR = "mezz/jei/api/runtime/IIngredientManager";
    private static final String JEI_RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    private static final String JEI_REG_REC = "mezz/jei/api/registration/IRecipeRegistration";
    private static final String JEI_REG_ADV = "mezz/jei/api/registration/IAdvancedRegistration";
    private static final String JEI_REC_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    private static final String JEI_HOLDER_TYPE = "mezz/jei/api/recipe/types/IRecipeHolderType";
    private static final String JEI_LAYOUT = "mezz/jei/api/gui/builder/IRecipeLayoutBuilder";
    private static final String JEI_SLOT = "mezz/jei/api/gui/builder/IRecipeSlotBuilder";
    private static final String JEI_ACCEPTOR = "mezz/jei/api/gui/builder/IIngredientAcceptor";
    private static final String JEI_ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
    private static final String JEI_FOCUS_GRP = "mezz/jei/api/recipe/IFocusGroup";
    private static final String JEI_UID_CTX = "mezz/jei/api/ingredients/subtypes/UidContext";

    private static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false);

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface ClassPatcher {
        int patch(ClassNode cn, boolean apply);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: JeiSlowPluginsPatcher <check|apply> <jar>...");
            System.exit(RC_ERROR);
        }
        String mode = args[0];
        boolean apply;
        if ("apply".equals(mode)) {
            apply = true;
        } else if ("check".equals(mode)) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + mode);
            System.exit(RC_ERROR);
            return;
        }

        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            int rc = processJar(jarPath, apply);
            if (rc == RC_ERROR) {
                System.exit(RC_ERROR);
            }
            if (rc == RC_PENDING) {
                anyPending = true;
            }
        }
        System.exit(!apply && anyPending ? RC_PENDING : RC_OK);
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String jarName = jarPath.getFileName().toString();
        Map<String, ClassPatcher> plan = new LinkedHashMap<>();

        if (JAR_MACAWS.equals(jarName)) {
            plan.put("io/github/xfacthd/framedblocks/common/compat/jei/camo/CamoCraftingHelper.class",
                JeiSlowPluginsPatcher::patchFramedCamoCraftingHelper);
        } else if (JAR_TF.equals(jarName)) {
            plan.put("twilightforest/compat/RecipeViewerConstants.class",
                JeiSlowPluginsPatcher::patchTfRecipeViewerConstants);
            plan.put("twilightforest/compat/jei/categories/JEIUncraftingCategory.class",
                JeiSlowPluginsPatcher::patchTfUncraftingCategory);
        } else if (JAR_MEK.equals(jarName)) {
            plan.put("mekanism/client/recipe_viewer/jei/MekanismSubtypeInterpreter.class",
                JeiSlowPluginsPatcher::patchMekSubtypeInterpreter);
            plan.put("mekanism/client/recipe_viewer/RecipeViewerUtils.class",
                JeiSlowPluginsPatcher::patchMekRecipeViewerUtils);
            plan.put("mekanism/client/recipe_viewer/jei/BaseRecipeCategory.class",
                JeiSlowPluginsPatcher::patchMekBaseRecipeCategory);
            plan.put("mekanism/client/recipe_viewer/jei/machine/ItemStackToFluidOptionalItemRecipeCategory.class",
                JeiSlowPluginsPatcher::patchMekLiquifierCategory);
        } else if (JAR_SUPP.equals(jarName)) {
            plan.put("net/mehvahdjukaar/supplementaries/integration/JEICompat.class",
                JeiSlowPluginsPatcher::patchSuppJeiCompat);
            plan.put("net/mehvahdjukaar/supplementaries/common/items/crafting/SpecialRecipeDisplays.class",
                JeiSlowPluginsPatcher::patchSuppSpecialRecipeDisplays);
        } else if (JAR_TCON.equals(jarName)) {
            plan.put("slimeknights/tconstruct/plugin/jei/JEIPlugin.class",
                JeiSlowPluginsPatcher::patchTconJeiPlugin);
            plan.put("slimeknights/tconstruct/plugin/jei/melting/MeltingFuelHandler.class",
                JeiSlowPluginsPatcher::patchTconMeltingFuelHandler);
        } else if (JAR_OCC.equals(jarName)) {
            plan.put("com/klikli_dev/occultism/integration/jei/impl/recipes/BattlefieldRecipeCategory.class",
                JeiSlowPluginsPatcher::patchOccBattlefieldCategory);
            plan.put("com/klikli_dev/occultism/integration/jei/impl/JeiPlugin.class",
                JeiSlowPluginsPatcher::patchOccJeiPlugin);
        } else if (JAR_MAGIC.equals(jarName)) {
            plan.put("net/joefoxe/hexerei/integration/jei/HexereiJei.class",
                JeiSlowPluginsPatcher::patchHexereiJei);
            plan.put("net/joefoxe/hexerei/integration/jei/BottlingRecipeJEI.class",
                JeiSlowPluginsPatcher::patchHexereiBottling);
            plan.put("net/joefoxe/hexerei/integration/jei/WoodcutterRecipeCategory.class",
                JeiSlowPluginsPatcher::patchHexereiWoodcutterCategory);
        } else if (JAR_AE2.equals(jarName)) {
            plan.put("appeng/client/integrations/jei/JEIPlugin.class",
                JeiSlowPluginsPatcher::patchAe2JeiPlugin);
        } else {
            return RC_OK;
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures;
        boolean pending = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSignatures = hasSignatureEntries(zf);
            for (Map.Entry<String, ClassPatcher> entry : plan.entrySet()) {
                int rc = applyClass(zf, jarName, entry.getKey(), apply, replacements, entry.getValue());
                if (rc == RC_ERROR) return RC_ERROR;
                if (rc == RC_PENDING) pending = true;
            }
        }

        if (!pending) {
            System.out.println("W5_JEI_PLUGINS OK (already patched): " + jarName);
            return RC_OK;
        }
        if (!apply) {
            System.out.println("W5_JEI_PLUGINS PENDING: " + jarName);
            return RC_PENDING;
        }

        rewriteJar(jarPath, replacements, hasSignatures);
        System.out.println("W5_JEI_PLUGINS PATCHED: " + jarName + " (" + replacements.size() + " classes: "
            + String.join(", ", replacements.keySet()) + ")");
        return RC_OK;
    }

    private static int applyClass(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        ClassPatcher patcher
    ) throws Exception {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return RC_ERROR;
        }
        byte[] orig = readEntry(zf, ze);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int rc = patcher.patch(cn, apply);
        if (rc == RC_ERROR || rc == RC_OK) return rc;
        if (!apply) return RC_PENDING;

        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(jarName + " :: " + entryName, out);
        replacements.put(entryName, out);
        return RC_PENDING;
    }

    // =========================================================================
    // 1. Macaws-Suite-26.4.jar — FramedBlocks CamoCraftingHelper
    // =========================================================================

    private static int patchFramedCamoCraftingHelper(ClassNode cn, boolean apply) {
        String owner = "io/github/xfacthd/framedblocks/common/compat/jei/camo/CamoCraftingHelper";
        String iFramed = "io/github/xfacthd/framedblocks/api/block/IFramedBlock";
        String camoHelper = "io/github/xfacthd/framedblocks/common/compat/jei/camo/CamoItemStackHelper";
        String camoFactory = "io/github/xfacthd/framedblocks/api/camo/CamoContainerFactory";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "scanForItems", "(L" + JEI_ING_MGR + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing CamoCraftingHelper.scanForItems");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        clearMethod(mn);
        InsnList il = mn.instructions;

        // locals: 0=this, 1=ingredientManager, 2=mc/camos, 3=emptyFramed, 4=emptyDouble, 5=iter, 6=block/stack, 7=item, 8=stack
        LabelNode lStart = new LabelNode();
        LabelNode lBlockLoop = new LabelNode();
        LabelNode lCheckCamo = new LabelNode();
        LabelNode lBlockNext = new LabelNode();
        LabelNode lBlockDone = new LabelNode();
        LabelNode lFallbackLoop = new LabelNode();
        LabelNode lFallbackNext = new LabelNode();
        LabelNode lFinish = new LabelNode();

        // Disconnect guard: Minecraft mc = Minecraft.getInstance(); if (mc == null || mc.level == null) { empty; return; }
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lStart));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
        LabelNode lHasLevel = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));

        il.add(lStart);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_ING_MGR}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "camoExamples", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "emptyFramedBlocks", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "emptyDoubleFramedBlocks", "L" + LIST + ";"));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lHasLevel);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_ING_MGR}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // camos

        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // emptyFramed

        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // emptyDouble

        // Direct single pass over BuiltInRegistries.BLOCK
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "BLOCK", "L" + DEF_REG + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        Object[] loopLocals = new Object[]{owner, JEI_ING_MGR, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ITER};
        il.add(lBlockLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // if (block instanceof IFramedBlock)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, iFramed));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckCamo));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "asItem", "()L" + ITEM + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lBlockNext));

        il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, camoHelper, "isEmptyFramedBlock", "(L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, iFramed));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, camoHelper, "isDoubleFramedBlock", "(L" + iFramed + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBlockNext));

        // else if (camos.size() < 100)
        il.add(lCheckCamo);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_ING_MGR, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ITER, BLOCK}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBlockNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "asItem", "()L" + ITEM + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lBlockNext));

        il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, camoHelper, "getCamoContainerFactory", "(L" + ITEM_STACK + ";)L" + camoFactory + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBlockNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lBlockNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6, loopLocals, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBlockLoop));

        // Fallback if <100 camos found from BuiltInRegistries.BLOCK
        il.add(lBlockDone);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, JEI_ING_MGR, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFinish));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_ING_MGR, "getAllItemStacks", "()L" + COLL + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(lFallbackLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, camoHelper, "getCamoContainerFactory", "(L" + ITEM_STACK + ";)L" + camoFactory + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallbackNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFinish));

        il.add(lFallbackNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6, loopLocals, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFallbackLoop));

        il.add(lFinish);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, JEI_ING_MGR, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "camoExamples", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "emptyFramedBlocks", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "emptyDoubleFramedBlocks", "L" + LIST + ";"));
        il.add(new InsnNode(Opcodes.RETURN));

        return RC_PENDING;
    }

    // =========================================================================
    // 2. TwilightForest-Suite-26.4.jar — RecipeViewerConstants & JEIUncraftingCategory
    // =========================================================================

    private static int patchTfRecipeViewerConstants(ClassNode cn, boolean apply) {
        String owner = "twilightforest/compat/RecipeViewerConstants";
        String tfCfg = "twilightforest/config/TFConfig";
        String tfTags = "twilightforest/tags/TFItemTags";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mGetAll = findMethod(cn, "getAllUncraftingRecipes",
            "(L" + RECIPE_MAP + ";L" + CONTEXT_MAP + ";)L" + LIST + ";");
        MethodNode mGetRes = findMethod(cn, "getDisplayResult",
            "(L" + RECIPE + ";L" + CONTEXT_MAP + ";)L" + ITEM_STACK + ";");
        if (mGetAll == null || mGetRes == null) {
            System.err.println("PRECOND_FAIL: missing RecipeViewerConstants methods");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // 2a. Rewrite getDisplayResult(Recipe, ContextMap) with SlotDisplay fast paths
        clearMethod(mGetRes);
        {
            InsnList il = mGetRes.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lNotStack = new LabelNode();
            LabelNode lNotItem = new LabelNode();
            LabelNode lFallback = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE, "display", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{RECIPE, CONTEXT_MAP, LIST}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "getFirst", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, REC_DISPLAY));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REC_DISPLAY, "result", "()L" + SLOT_DISP + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            // ItemStackSlotDisplay -> stack().create()
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_STACK));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotStack));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_STACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_STACK, "stack", "()L" + ITEM_STACK_TPL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK_TPL, "create", "()L" + ITEM_STACK + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            // ItemSlotDisplay -> new ItemStack(item())
            il.add(lNotStack);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{RECIPE, CONTEXT_MAP, LIST, SLOT_DISP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_ITEM));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotItem));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_ITEM));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_ITEM, "item", "()L" + HOLDER + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            // Empty -> ItemStack.EMPTY
            il.add(lNotItem);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{RECIPE, CONTEXT_MAP, LIST, SLOT_DISP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SLOT_DISP_EMPTY, "INSTANCE", "L" + SLOT_DISP_EMPTY + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));

            // Fallback -> sd.resolveForFirstStack(context)
            il.add(lFallback);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{RECIPE, CONTEXT_MAP, LIST, SLOT_DISP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SLOT_DISP, "resolveForFirstStack",
                "(L" + CONTEXT_MAP + ";)L" + ITEM_STACK + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 2b. Rewrite getAllUncraftingRecipes(RecipeMap, ContextMap)
        clearMethod(mGetAll);
        {
            InsnList il = mGetAll.instructions;
            // locals:
            // 0=recipes(RecipeMap), 1=context(ContextMap)
            // 2=allowShapeless(I), 3=revRecipe(I), 4=flipMod(I)
            // 5=disabledSet(HashSet|null), 6=modSet(HashSet|null)
            // 7=filtered(ArrayList), 8=iter(Iterator)
            // 9=holder(RecipeHolder), 10=val(Recipe), 11=id(Identifier), 12=res(ItemStack)
            LabelNode lOnly = new LabelNode();
            LabelNode lNoDisabled = new LabelNode();
            LabelNode lCheckModCfg = new LabelNode();
            LabelNode lNoMod = new LabelNode();
            LabelNode lStartLoop = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lCheckShapelessOk = new LabelNode();
            LabelNode lCheckRecipeBl = new LabelNode();
            LabelNode lCheckResult = new LabelNode();
            LabelNode lLoopNext = new LabelNode();
            LabelNode lLoopDone = new LabelNode();

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfCfg, "disableUncraftingOnly", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOnly));

            // Hoist booleans
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfCfg, "allowShapelessUncrafting", "Z"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfCfg, "reverseRecipeBlacklist", "Z"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfCfg, "flipUncraftingModIdList", "Z"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            // Build disabledSet if non-empty
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfCfg, "disableUncraftingRecipes", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNoDisabled));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNoDisabled));
            il.add(new TypeInsnNode(Opcodes.NEW, HASH_SET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_SET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCheckModCfg));

            il.add(lNoDisabled);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            // If disabled list is empty AND revRecipe == true -> no crafting recipe can match!
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOnly));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lCheckModCfg);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, HASH_SET}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfCfg, "blacklistedUncraftingModIds", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNoMod));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNoMod));
            il.add(new TypeInsnNode(Opcodes.NEW, HASH_SET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_SET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStartLoop));

            il.add(lNoMod);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, HASH_SET}, 0, new Object[]{}));
            // If mod list is empty AND flipMod == true -> no crafting recipe can match!
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOnly));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lStartLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, HASH_SET, HASH_SET}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_TYPE, "CRAFTING", "L" + RECIPE_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)L" + COLL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            Object[] loopLocals = new Object[]{
                RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                HASH_SET, HASH_SET, ARRAY_LIST, ITER
            };
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 9, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            // 1. Cheapest check first: if (!allowShapeless && holder.value() instanceof ShapelessRecipe) continue;
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCheckShapelessOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SHAPELESS_RECIPE));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoopNext));

            il.add(lCheckShapelessOk);
            il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                HASH_SET, HASH_SET, ARRAY_LIST, ITER, RECIPE_HOLDER, RECIPE
            }, 0, new Object[]{}));

            // 2. Mod ID blacklist check (O(1) HashSet, skipped if modSet == null)
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckRecipeBl));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "id", "()L" + RES_KEY + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "getNamespace", "()L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "contains", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoopNext));

            // 3. Recipe ID blacklist check (O(1) HashSet, skipped if disabledSet == null -> ZERO id.toString()!)
            il.add(lCheckRecipeBl);
            il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                HASH_SET, HASH_SET, ARRAY_LIST, ITER, RECIPE_HOLDER, RECIPE
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckResult));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "id", "()L" + RES_KEY + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "toString", "()L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "contains", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoopNext));

            // 4. Only now resolve display result & check !empty && !BANNED_UNCRAFTABLES
            il.add(lCheckResult);
            il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                HASH_SET, HASH_SET, ARRAY_LIST, ITER, RECIPE_HOLDER, RECIPE
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getDisplayResult",
                "(L" + RECIPE + ";L" + CONTEXT_MAP + ";)L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoopNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfTags, "BANNED_UNCRAFTABLES", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(L" + TAG_KEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoopNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lLoopNext);
            il.add(new FrameNode(Opcodes.F_FULL, 9, loopLocals, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lLoopDone);
            il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                RECIPE_MAP, CONTEXT_MAP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                HASH_SET, HASH_SET, ARRAY_LIST
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getUncraftingOnly",
                "(L" + RECIPE_MAP + ";)L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "addAll", "(L" + COLL + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lOnly);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RECIPE_MAP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getUncraftingOnly",
                "(L" + RECIPE_MAP + ";)L" + LIST + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        return RC_PENDING;
    }

    private static int patchTfUncraftingCategory(ClassNode cn, boolean apply) {
        String owner = "twilightforest/compat/jei/categories/JEIUncraftingCategory";
        String rvc = "twilightforest/compat/RecipeViewerConstants";
        String uncraftRec = "twilightforest/item/recipe/UncraftingRecipe";
        String tfTags = "twilightforest/tags/TFItemTags";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        String setDesc = "(L" + JEI_LAYOUT + ";L" + RECIPE_HOLDER + ";L" + JEI_FOCUS_GRP + ";)V";
        MethodNode mn = findMethod(cn, "setRecipe", setDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing JEIUncraftingCategory.setRecipe");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // Helper 1: private static boolean oalgo$isValidIngredientStack(ItemStack)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isValidIngredientStack", "(L" + ITEM_STACK + ";)Z", null, null);
            InsnList il = h.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, tfTags, "BANNED_UNCRAFTING_INGREDIENTS", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(L" + TAG_KEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCraftingRemainder", "()L" + ITEM_STACK_TPL + ";", false));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ITEM_STACK}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // Helper 2: private static void oalgo$fillSlotFast(IRecipeSlotBuilder, SlotDisplay, ContextMap)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$fillSlotFast", "(L" + JEI_SLOT + ";L" + SLOT_DISP + ";L" + CONTEXT_MAP + ";)V", null, null);
            InsnList il = h.instructions;
            LabelNode lNotEmpty = new LabelNode();
            LabelNode lNotItem = new LabelNode();
            LabelNode lNotStack = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lAllocCopy = new LabelNode();
            LabelNode lCopyLoop = new LabelNode();
            LabelNode lCopyNext = new LabelNode();
            LabelNode lCopyDone = new LabelNode();
            LabelNode lRet = new LabelNode();

            // Fast-skip Empty
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SLOT_DISP_EMPTY, "INSTANCE", "L" + SLOT_DISP_EMPTY + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotEmpty));
            il.add(new InsnNode(Opcodes.RETURN));

            // Fast-path ItemSlotDisplay -> single ItemStack, 0 Stream, 0 List!
            il.add(lNotEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_ITEM));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotItem));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_ITEM));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_ITEM, "item", "()L" + HOLDER + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isValidIngredientStack", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + ITEM_STACK + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // Fast-path ItemStackSlotDisplay -> single ItemStack, 0 Stream, 0 List!
            il.add(lNotItem);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_STACK));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotStack));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_STACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_STACK, "stack", "()L" + ITEM_STACK_TPL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK_TPL, "create", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isValidIngredientStack", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + ITEM_STACK + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // General SlotDisplay -> resolveForStacks + zero-alloc check; only allocate ArrayList if any stack is excluded!
            // locals: 3=resolved(List), 4=n(I), 5=i(I), 6=filtered(ArrayList), 7=st(ItemStack)
            il.add(lNotStack);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SLOT_DISP, "resolveForStacks", "(L" + CONTEXT_MAP + ";)L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFLE, lRet));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            LabelNode lAllValid = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAllValid));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isValidIngredientStack", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAllocCopy));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            // All elements valid -> addItemStacks(resolved) with ZERO copy!
            il.add(lAllValid);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // Element at index 5 failed -> copy [0..i-1] and filter [i+1..n-1]
            il.add(lAllocCopy);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            // copy 0..i-1 via subList or quick int loop using local 7=j
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            LabelNode lPreLoop = new LabelNode();
            LabelNode lPreDone = new LabelNode();
            il.add(lPreLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPreDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lPreLoop));

            il.add(lPreDone);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(lCopyLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCopyDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isValidIngredientStack", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCopyNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lCopyNext);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCopyLoop));

            il.add(lCopyDone);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{JEI_SLOT, SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        // Helper 3: private static ItemStack oalgo$resolveFirstFast(SlotDisplay, ContextMap)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$resolveFirstFast", "(L" + SLOT_DISP + ";L" + CONTEXT_MAP + ";)L" + ITEM_STACK + ";", null, null);
            InsnList il = h.instructions;
            LabelNode lNotStack = new LabelNode();
            LabelNode lNotItem = new LabelNode();
            LabelNode lFallback = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_STACK));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotStack));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_STACK));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_STACK, "stack", "()L" + ITEM_STACK_TPL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK_TPL, "create", "()L" + ITEM_STACK + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNotStack);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_ITEM));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotItem));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_ITEM));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_ITEM, "item", "()L" + HOLDER + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNotItem);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SLOT_DISP_EMPTY, "INSTANCE", "L" + SLOT_DISP_EMPTY + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lFallback);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SLOT_DISP, CONTEXT_MAP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SLOT_DISP, "resolveForFirstStack",
                "(L" + CONTEXT_MAP + ";)L" + ITEM_STACK + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Rewrite setRecipe(IRecipeLayoutBuilder, RecipeHolder, IFocusGroup) — single recipe.display() call!
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            // locals:
            // 0=this, 1=builder, 2=holder, 3=focuses
            // 4=recipe(CraftingRecipe), 5=gridSlots(IRecipeSlotBuilder[9])
            // 6=y/context, 7=x/firstDisp, 8=ingredients(List), 9=width(I), 10=height(I), 11=i/inputSlot, 12=n/uncraftRec, 13=tmp
            LabelNode lYLoop = new LabelNode();
            LabelNode lXLoop = new LabelNode();
            LabelNode lYNext = new LabelNode();
            LabelNode lGridDone = new LabelNode();
            LabelNode lNotShaped = new LabelNode();
            LabelNode lNotShapeless = new LabelNode();
            LabelNode lFillGrid = new LabelNode();
            LabelNode lIngLoop = new LabelNode();
            LabelNode lIngDone = new LabelNode();
            LabelNode lNotUncraft = new LabelNode();
            LabelNode lUncraftLoop = new LabelNode();
            LabelNode lUncraftDone = new LabelNode();
            LabelNode lResultEmpty = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CRAFT_RECIPE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            // IRecipeSlotBuilder[] gridSlots = new IRecipeSlotBuilder[9];
            il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, JEI_SLOT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // y=0
            il.add(lYLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lGridDone));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // x=0
            il.add(lXLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lYNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "OUTPUT", "L" + JEI_ROLE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 63));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "setStandardSlotBackground", "()L" + JEI_SLOT + ";", true));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lXLoop));

            il.add(lYNext);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lYLoop));

            il.add(lGridDone);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";"}, 0, new Object[]{}));

            // ContextMap context = gridSlots[0].getContextMap();
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "getContextMap", "()L" + CONTEXT_MAP + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            // Call recipe.display() ONCE!
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CRAFT_RECIPE, "display", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // firstDisplay
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11)); // ingredients (temp in 11, move to 8 after)
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9)); // width=0
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // height=0

            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFillGrid));

            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "getFirst", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, REC_DISPLAY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SHAPED_DISP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotShaped));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SHAPED_DISP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHAPED_DISP, "width", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHAPED_DISP, "height", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHAPED_DISP, "ingredients", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFillGrid));

            il.add(lNotShaped);
            il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, LIST, Opcodes.INTEGER, Opcodes.INTEGER, LIST
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SHAPELESS_DISP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFillGrid));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SHAPELESS_DISP));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SHAPELESS_DISP, "ingredients", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            // Fill 3x3 output grid slots
            il.add(lFillGrid);
            il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, LIST, Opcodes.INTEGER, Opcodes.INTEGER, LIST
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // 8 = ingredients
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12)); // n = min(size, 9)
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // i = 0

            il.add(lIngLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lIngDone));

            // gridSlots[RecipeViewerConstants.getCraftingIndex(width, height, i)]
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, rvc, "getCraftingIndex", "(III)I", false));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$fillSlotFast",
                "(L" + JEI_SLOT + ";L" + SLOT_DISP + ";L" + CONTEXT_MAP + ";)V", false));

            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lIngLoop));

            // Input slot at (5, 19)
            il.add(lIngDone);
            il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "INPUT", "L" + JEI_ROLE + ";"));
            il.add(new InsnNode(Opcodes.ICONST_5));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "setOutputSlotBackground", "()L" + JEI_SLOT + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // inputSlot

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, uncraftRec));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotUncraft));

            // UncraftingRecipe branch (zero-Stream loop)
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, uncraftRec));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, uncraftRec, "getCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, uncraftRec, "getInput", "()L" + ING + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "items", "()L" + STREAM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));

            il.add(lUncraftLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, JEI_SLOT, uncraftRec, Opcodes.INTEGER, ARRAY_LIST, ITER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUncraftDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";I)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lUncraftLoop));

            il.add(lUncraftDone);
            il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, JEI_SLOT, uncraftRec, Opcodes.INTEGER, ARRAY_LIST, ITER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // Standard CraftingRecipe -> reuse already-fetched firstDisplay.result()!
            il.add(lNotUncraft);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, JEI_SLOT
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lResultEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REC_DISPLAY, "result", "()L" + SLOT_DISP + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resolveFirstFast",
                "(L" + SLOT_DISP + ";L" + CONTEXT_MAP + ";)L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + ITEM_STACK + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lResultEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, CRAFT_RECIPE, "[L" + JEI_SLOT + ";",
                CONTEXT_MAP, REC_DISPLAY, JEI_SLOT
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + ITEM_STACK + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new InsnNode(Opcodes.RETURN));
        }

        return RC_PENDING;
    }

    // =========================================================================
    // 3. Mekanism-Suite-26.4.jar — SubtypeInterpreter, RecipeViewerUtils, BaseRecipeCategory, LiquifierCategory
    // =========================================================================

    private static int patchMekSubtypeInterpreter(ClassNode cn, boolean apply) {
        String owner = "mekanism/client/recipe_viewer/jei/MekanismSubtypeInterpreter";
        String desc = "(L" + ITEM_STACK + ";L" + JEI_UID_CTX + ";)L" + OBJ + ";";
        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode orig = findMethod(cn, "getSubtypeData", desc);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing MekanismSubtypeInterpreter.getSubtypeData");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        // Move original implementation to private helper verbatim (preserves every original insn/frame)
        orig.name = "oalgo$getSubtypeDataOrig";
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        // Add guarded public wrapper catching IllegalStateException | NullPointerException on disconnect
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC, "getSubtypeData", desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lRetNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        LabelNode lCatchNpe = new LabelNode();

        wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));
        wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchNpe, "java/lang/NullPointerException"));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_UID_CTX, "Ingredient", "L" + JEI_UID_CTX + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetNull));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, owner, "oalgo$getSubtypeDataOrig", desc, false));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatchIse);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, ITEM_STACK, JEI_UID_CTX}, 1, new Object[]{"java/lang/IllegalStateException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatchNpe);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, ITEM_STACK, JEI_UID_CTX}, 1, new Object[]{"java/lang/NullPointerException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetNull);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, ITEM_STACK, JEI_UID_CTX}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(wrap);
        return RC_PENDING;
    }

    private static int patchMekRecipeViewerUtils(ClassNode cn, boolean apply) {
        String mekRt = "mekanism/common/recipe/MekanismRecipeType";
        String rtRo = "mekanism/common/registration/impl/RecipeTypeRegistryObject";
        String tileLiq = "mekanism/common/tile/machine/TileEntityNutritionalLiquifier";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "getLiquificationRecipes", "()L" + LIST + ";");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing RecipeViewerUtils.getLiquificationRecipes");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        clearMethod(mn);
        InsnList il = mn.instructions;

        // locals: 0=mc, 1=recipes(ArrayList), 2=iter(Iterator), 3=item(Item), 4=food(FoodProperties), 5=holder(RecipeHolder)
        LabelNode lEmpty = new LabelNode();
        LabelNode lHasLevel = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lHasLevel);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{MC}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, mekRt, "LIQUIFICATION", "L" + rtRo + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rtRo, "getRecipes", "()L" + LIST + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLL + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEF_REG + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{MC, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        // Clean disconnect abort
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Pre-check item.components().get(DataComponents.FOOD) BEFORE allocating ItemStack!
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "components", "()L" + DC_MAP + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPS, "FOOD", "L" + DC_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DC_MAP, "get", "(L" + DC_TYPE + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FOOD_PROPS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FOOD_PROPS, "nutrition", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, lNext));

        // Only allocate default ItemStack for real food items with nutrition > 0!
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, tileLiq, "createDynamicRecipe",
            "(L" + ITEM_STACK + ";)L" + RECIPE_HOLDER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{MC, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{MC, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        return RC_PENDING;
    }

    private static int patchMekBaseRecipeCategory(ClassNode cn, boolean apply) {
        String owner = "mekanism/client/recipe_viewer/jei/BaseRecipeCategory";
        String guiElem = "mekanism/client/gui/element/GuiElement";
        String tankBuilder = owner + "$RecipeTankBuilder";
        String initDesc = "(L" + JEI_LAYOUT + ";L" + JEI_ING_TYPE + ";L" + JEI_ROLE + ";L" + guiElem
            + ";L" + SLOT_DISP + ";L" + DISP_FACTORY + ";L" + TO_INT_FN + ";)L" + tankBuilder + ";";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "init", initDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing BaseRecipeCategory.init");
            return RC_ERROR;
        }

        // Locate: ALOAD 5; ALOAD 12; getContextMap; ALOAD 6; SlotDisplay.resolve ... OptionalInt.orElse(1000); ISTORE 13
        AbstractInsnNode resolveCall = null;
        AbstractInsnNode orElseCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && SLOT_DISP.equals(mi.owner)
                    && "resolve".equals(mi.name)
                    && ("(L" + CONTEXT_MAP + ";L" + DISP_FACTORY + ";)L" + STREAM + ";").equals(mi.desc)) {
                resolveCall = mi;
            } else if (resolveCall != null && n instanceof MethodInsnNode mi
                    && "java/util/OptionalInt".equals(mi.owner)
                    && "orElse".equals(mi.name)
                    && "(I)I".equals(mi.desc)) {
                orElseCall = mi;
                break;
            }
        }
        if (resolveCall == null || orElseCall == null) {
            System.err.println("PRECOND_FAIL: BaseRecipeCategory.init resolve..orElse pattern not found");
            return RC_ERROR;
        }
        // Walk back 4 real insns from resolveCall: ALOAD 5, ALOAD 12, getContextMap, ALOAD 6
        AbstractInsnNode pAload6 = prevReal(resolveCall);
        AbstractInsnNode pGetCtx = prevReal(pAload6);
        AbstractInsnNode pAload12 = prevReal(pGetCtx);
        AbstractInsnNode pAload5 = prevReal(pAload12);
        if (!(pAload5 instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 5)
                || !(pAload12 instanceof VarInsnNode v12 && v12.getOpcode() == Opcodes.ALOAD && v12.var == 12)
                || !(pAload6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.ALOAD && v6.var == 6)) {
            System.err.println("PRECOND_FAIL: unexpected BaseRecipeCategory.init slotDisplay resolve prefix");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // Add helper: private static int oalgo$resolveMaxAmount(SlotDisplay, IRecipeSlotBuilder, DisplayContentsFactory, ToIntFunction)
        String hDesc = "(L" + SLOT_DISP + ";L" + JEI_SLOT + ";L" + DISP_FACTORY + ";L" + TO_INT_FN + ";)I";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$resolveMaxAmount", hDesc, null, null);
        {
            InsnList il = h.instructions;
            LabelNode lUnwrapped = new LabelNode();
            LabelNode lSlow = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            // Fast-path: if (factory == FluidStackContentsFactory.INSTANCE)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_FACTORY, "INSTANCE", "L" + FLUID_FACTORY + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSlow));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_DISP_REM));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUnwrapped));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_DISP_REM));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_DISP_REM, "input", "()L" + SLOT_DISP + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(lUnwrapped);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN, SLOT_DISP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FLUID_SLOT_DISP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID_SLOT_DISP));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_SLOT_DISP, "stack", "()L" + FLUID_STACK_TPL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK_TPL, "amount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            LabelNode lRetAmt = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFGT, lRetAmt));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lRetAmt);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN, SLOT_DISP, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.IRETURN));

            // General fallback: iterate display.resolve(slot.getContextMap(), factory) with 0 IntStream boxing
            il.add(lSlow);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // max = 0
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "getContextMap", "()L" + CONTEXT_MAP + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SLOT_DISP, "resolve",
                "(L" + CONTEXT_MAP + ";L" + DISP_FACTORY + ";)L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TO_INT_FN, "applyAsInt", "(L" + OBJ + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNext));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            LabelNode lRetMax = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFGT, lRetMax));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lRetMax);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{SLOT_DISP, JEI_SLOT, DISP_FACTORY, TO_INT_FN, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(h);

        // Replace pAload5..orElseCall with straight-line call to oalgo$resolveMaxAmount (ZERO branch/frame changes in init!)
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 12));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 6));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resolveMaxAmount", hDesc, false));
        mn.instructions.insertBefore(pAload5, rep);
        AbstractInsnNode cur = pAload5;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            boolean stop = (cur == orElseCall);
            if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) {
                mn.instructions.remove(cur);
            }
            if (stop) break;
            cur = nxt;
        }
        return RC_PENDING;
    }

    private static int patchMekLiquifierCategory(ClassNode cn, boolean apply) {
        String owner = "mekanism/client/recipe_viewer/jei/machine/ItemStackToFluidOptionalItemRecipeCategory";
        String guiSlot = "mekanism/client/gui/element/slot/GuiSlot";
        String guiGauge = "mekanism/client/gui/element/gauge/GuiGauge";
        String recCls = "mekanism/api/recipes/ItemStackToFluidOptionalItemRecipe";
        String inIng = "mekanism/api/recipes/ingredients/InputIngredient";
        String itemIng = "mekanism/api/recipes/ingredients/ItemStackIngredient";
        String withAmt = "mekanism/api/recipes/display/slot/WithAmountSlotDisplay";
        String setDesc = "(L" + JEI_LAYOUT + ";L" + RECIPE_HOLDER + ";L" + JEI_FOCUS_GRP + ";)V";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "setRecipe", setDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing ItemStackToFluidOptionalItemRecipeCategory.setRecipe");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        clearMethod(mn);
        InsnList il = mn.instructions;
        LabelNode lFullItem = new LabelNode();

        // recipe = (ItemStackToFluidOptionalItemRecipe) holder.value();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, recCls));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // initItem(builder, INPUT, this.input, ((ItemStackIngredient) recipe.getInput()).display());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "INPUT", "L" + JEI_ROLE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "input", "L" + guiSlot + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recCls, "getInput", "()L" + inIng + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, itemIng));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemIng, "display", "()L" + withAmt + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "initItem",
            "(L" + JEI_LAYOUT + ";L" + JEI_ROLE + ";L" + guiSlot + ";L" + SLOT_DISP + ";)L" + JEI_SLOT + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // outputDisplay = recipe.getOutputDisplay();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recCls, "getOutputDisplay", "()L" + SLOT_DISP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // initFluid(builder, OUTPUT, this.outputTank, outputDisplay);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "OUTPUT", "L" + JEI_ROLE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "outputTank", "L" + guiGauge + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "initFluid",
            "(L" + JEI_LAYOUT + ";L" + JEI_ROLE + ";L" + guiGauge + ";L" + SLOT_DISP + ";)L" + JEI_SLOT + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // If pure FluidStackSlotDisplay (no optional item), add empty slot without calling SlotDisplay.resolve!
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FLUID_SLOT_DISP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFullItem));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "OUTPUT", "L" + JEI_ROLE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "outputItem", "L" + guiSlot + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, guiSlot, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "outputItem", "L" + guiSlot + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, guiSlot, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lFullItem);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{owner, JEI_LAYOUT, RECIPE_HOLDER, JEI_FOCUS_GRP, recCls, SLOT_DISP}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "OUTPUT", "L" + JEI_ROLE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "outputItem", "L" + guiSlot + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "initItem",
            "(L" + JEI_LAYOUT + ";L" + JEI_ROLE + ";L" + guiSlot + ";L" + SLOT_DISP + ";)L" + JEI_SLOT + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        return RC_PENDING;
    }

    // =========================================================================
    // 4. Supplementaries-Suite-26.4.jar — JEICompat & SpecialRecipeDisplays
    // =========================================================================

    private static int patchSuppJeiCompat(ClassNode cn, boolean apply) {
        String owner = "net/mehvahdjukaar/supplementaries/integration/JEICompat";
        String compat = "net/mehvahdjukaar/supplementaries/integration/CompatHandler";
        String specialOut = "net/mehvahdjukaar/supplementaries/common/items/crafting/RecipeSpecialDisplayOutput";
        String specialDisp = "net/mehvahdjukaar/supplementaries/common/items/crafting/SpecialRecipeDisplays";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "registerRecipes", "(L" + JEI_REG_REC + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing Supplementaries JEICompat.registerRecipes");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // Add helper: private static void oalgo$collectBatch(ArrayList combined, List batch)
        String hName = "oalgo$collectBatch";
        String hDesc = "(L" + ARRAY_LIST + ";L" + LIST + ";)V";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, hName, hDesc, null, null);
        {
            InsnList il = h.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "addAll", "(L" + COLL + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ARRAY_LIST, LIST}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(h);

        // Rewrite registerRecipes to batch all 18+ addRecipes calls into ONE single call!
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, compat, "REI", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, compat, "EMI", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InvokeDynamicInsnNode(
                "accept",
                "(L" + ARRAY_LIST + ";)L" + CONSUMER + ";",
                LMF,
                Type.getMethodType("(L" + OBJ + ";)V"),
                new Handle(Opcodes.H_INVOKESTATIC, owner, hName, hDesc, false),
                Type.getMethodType("(L" + LIST + ";)V")));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, specialOut, "of", "(L" + CONSUMER + ";)L" + specialOut + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, specialDisp, "registerCraftingRecipes", "(L" + specialOut + ";)V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_REC_TYPES, "CRAFTING", "L" + JEI_HOLDER_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes",
                "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_REG_REC}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        return RC_PENDING;
    }

    private static int patchSuppSpecialRecipeDisplays(ClassNode cn, boolean apply) {
        String owner = "net/mehvahdjukaar/supplementaries/common/items/crafting/SpecialRecipeDisplays";
        String supp = "net/mehvahdjukaar/supplementaries/Supplementaries";
        String modReg = "net/mehvahdjukaar/supplementaries/reg/ModRegistry";
        String modTags = "net/mehvahdjukaar/supplementaries/reg/ModTags";
        String cfgFunc = "net/mehvahdjukaar/supplementaries/configs/CommonConfigs$Functional";
        String spikesItem = "net/mehvahdjukaar/supplementaries/common/items/BambooSpikesTippedItem";
        String soapRec = "net/mehvahdjukaar/supplementaries/common/items/crafting/SoapClearRecipe";
        String colorApi = "net/mehvahdjukaar/moonlight/api/set/BlocksColorAPI";
        String dyeColor = "net/minecraft/world/item/DyeColor";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mSpikes = findMethod(cn, "createTippedBambooSpikesRecipes", "()L" + LIST + ";");
        MethodNode mSoap = findMethod(cn, "createSoapCleanRecipe", "()L" + LIST + ";");
        if (mSpikes == null || mSoap == null) {
            System.err.println("PRECOND_FAIL: missing SpecialRecipeDisplays methods");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // 4a. Rewrite createTippedBambooSpikesRecipes: hoist shared Ingredients + CraftingBookInfo once outside loop!
        clearMethod(mSpikes);
        {
            InsnList il = mSpikes.instructions;
            // locals: 0=recipes(ArrayList), 1=sharedInputs(List), 2=bookInfo(CraftingBookInfo), 3=iter(Iterator), 4=holder(Holder$Reference), 5=stack(ItemStack), 6=id(Identifier)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));

            // sharedInputs = List.of(Ingredient.of(BAMBOO_SPIKES_ITEM.get()), Ingredient.of(Items.LINGERING_POTION))
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, modReg, "BAMBOO_SPIKES_ITEM", "L" + SUPPLIER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "(L" + ITEM_LIKE + ";)L" + ING + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "LINGERING_POTION", "L" + ITEM + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "(L" + ITEM_LIKE + ";)L" + ING + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(L" + OBJ + ";L" + OBJ + ";)L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            // bookInfo = new CraftingBookInfo(CraftingBookCategory.MISC, "tipped_spikes")
            il.add(new TypeInsnNode(Opcodes.NEW, CRAFT_BOOK_INFO));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CRAFT_BOOK_CAT, "MISC", "L" + CRAFT_BOOK_CAT + ";"));
            il.add(new LdcInsnNode("tipped_spikes"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CRAFT_BOOK_INFO, "<init>", "(L" + CRAFT_BOOK_CAT + ";L" + STR + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "POTION", "L" + REGISTRY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "listElements", "()L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            Object[] locals = new Object[]{ARRAY_LIST, LIST, CRAFT_BOOK_INFO, ITER};
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 4, locals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_REF));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "value", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, POTION));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POTION, "getEffects", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));

            il.add(new TypeInsnNode(Opcodes.NEW, POTION_CONTENTS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POTION_CONTENTS, "<init>", "(L" + HOLDER + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, spikesItem, "isPotionValid", "(L" + POTION_CONTENTS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, spikesItem, "createItemStack", "(L" + HOLDER + ";)L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new LdcInsnNode("/tipped_spikes_display_"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "unwrapKey", "()L" + OPT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "orElseThrow", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RES_KEY));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "getPath", "()L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "concat", "(L" + STR + ";)L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, supp, "res", "(L" + STR + ";)L" + IDENT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, RECIPE_HOLDER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create", "(L" + RES_KEY + ";L" + IDENT + ";)L" + RES_KEY + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, SHAPELESS_RECIPE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "DISPLAY_INFO", "L" + RECIPE_COMMON + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK_TPL, "fromNonEmptyStack", "(L" + ITEM_STACK + ";)L" + ITEM_STACK_TPL + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SHAPELESS_RECIPE, "<init>",
                "(L" + RECIPE_COMMON + ";L" + CRAFT_BOOK_INFO + ";L" + ITEM_STACK_TPL + ";L" + LIST + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RECIPE_HOLDER, "<init>", "(L" + RES_KEY + ";L" + RECIPE + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 4, locals, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 4, locals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 4b. Rewrite createSoapCleanRecipe: hoist blacklist HashSet & CraftingBookInfo; skip BlocksColorAPI.getKey when blacklist empty!
        clearMethod(mSoap);
        {
            InsnList il = mSoap.instructions;
            // locals:
            // 0=recipes(ArrayList), 1=bookInfo(CraftingBookInfo), 2=soapRecipe(SoapClearRecipe)
            // 3=blSet(HashSet|null), 4=iter(Iterator), 5=key(String), 6=item(Item)
            // 7=holderSet(HolderSet), 8=inputs(List), 9=id(Identifier)
            LabelNode lIsSoap = new LabelNode();
            LabelNode lNoBl = new LabelNode();
            LabelNode lStartLoop = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lBlOk = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));

            il.add(new LdcInsnNode("soap/clear"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getSynced", "(L" + STR + ";)L" + RECIPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, soapRec));
            il.add(new JumpInsnNode(Opcodes.IFNE, lIsSoap));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lIsSoap);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{ARRAY_LIST, Opcodes.TOP, Opcodes.TOP, RECIPE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, soapRec));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new TypeInsnNode(Opcodes.NEW, CRAFT_BOOK_INFO));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CRAFT_BOOK_CAT, "MISC", "L" + CRAFT_BOOK_CAT + ";"));
            il.add(new LdcInsnNode("supplementaries.soap"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CRAFT_BOOK_INFO, "<init>", "(L" + CRAFT_BOOK_CAT + ";L" + STR + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            // Hoist SOAP_DYE_CLEAN_BLACKLIST into HashSet (or null if empty)
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cfgFunc, "SOAP_DYE_CLEAN_BLACKLIST", "L" + SUPPLIER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNoBl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNoBl));
            il.add(new TypeInsnNode(Opcodes.NEW, HASH_SET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_SET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStartLoop));

            il.add(lNoBl);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{ARRAY_LIST, CRAFT_BOOK_INFO, soapRec}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lStartLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{ARRAY_LIST, CRAFT_BOOK_INFO, soapRec, HASH_SET}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, colorApi, "getBlockKeys", "()L" + SET + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            Object[] loopLocals = new Object[]{ARRAY_LIST, CRAFT_BOOK_INFO, soapRec, HASH_SET, ITER};
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 5, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, STR));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, colorApi, "getColoredItem", "(L" + STR + ";L" + dyeColor + ";)L" + ITEM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

            // Inline SoapWashableHelper.canCleanColor(item) using hoisted HashSet
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "builtInRegistryHolder", "()L" + HOLDER_REF + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, modTags, "SOAP_BLACKLIST_ITEM", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "is", "(L" + TAG_KEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lBlOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, colorApi, "getKey", "(L" + ITEM + ";)L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lBlOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "contains", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));

            il.add(lBlOk);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{ARRAY_LIST, CRAFT_BOOK_INFO, soapRec, HASH_SET, ITER, STR, ITEM}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, colorApi, "getItemHolderSet", "(L" + STR + ";)L" + HOLDER_SET + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "(L" + HOLDER_SET + ";)L" + ING + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, soapRec, "soap", "L" + ING + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(L" + OBJ + ";L" + OBJ + ";)L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            il.add(new LdcInsnNode("/soap_clean_"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new LdcInsnNode(":"));
            il.add(new LdcInsnNode("_"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "replace", "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "concat", "(L" + STR + ";)L" + STR + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, supp, "res", "(L" + STR + ";)L" + IDENT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, RECIPE_HOLDER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create", "(L" + RES_KEY + ";L" + IDENT + ";)L" + RES_KEY + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, SHAPELESS_RECIPE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "DISPLAY_INFO", "L" + RECIPE_COMMON + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK_TPL, "fromNonEmptyStack", "(L" + ITEM_STACK + ";)L" + ITEM_STACK_TPL + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SHAPELESS_RECIPE, "<init>",
                "(L" + RECIPE_COMMON + ";L" + CRAFT_BOOK_INFO + ";L" + ITEM_STACK_TPL + ";L" + LIST + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RECIPE_HOLDER, "<init>", "(L" + RES_KEY + ";L" + RECIPE + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 5, loopLocals, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 5, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        return RC_PENDING;
    }

    // =========================================================================
    // 5. Tinkers-Suite-26.4.jar — JEIPlugin & MeltingFuelHandler
    //    PRESERVES oalgo$safeConfigString & oalgo$findFirst (patch_s50_jar_11_26_4.py)!
    // =========================================================================

    private static int patchTconJeiPlugin(ClassNode cn, boolean apply) {
        String owner = "slimeknights/tconstruct/plugin/jei/JEIPlugin";
        String recipeHelper = "slimeknights/mantle/recipe/helper/RecipeHelper";
        String getJeiDesc = "(L" + REG_ACCESS + ";L" + RECIPE_MAP + ";L" + RECIPE_TYPE + ";L" + CLS + ";)L" + LIST + ";";
        String findCraftDesc = "(L" + RECIPE_MAP + ";L" + CLS + ";)L" + RECIPE_HOLDER + ";";
        String castDesc = "(L" + REG_ACCESS + ";L" + RECIPE_MAP + ";L" + SUPPLIER + ";)L" + LIST + ";";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;

        MethodNode mCast = findMethod(cn, "getCastingRecipes", castDesc);
        MethodNode mFiltCast = findMethod(cn, "getFilteredCastingRecipes", castDesc);
        MethodNode mRegRec = findMethod(cn, "registerRecipes", "(L" + JEI_REG_REC + ";)V");
        MethodNode mRegAdv = findMethod(cn, "registerAdvanced", "(L" + JEI_REG_ADV + ";)V");
        MethodNode mOnAvail = findMethod(cn, "onRuntimeAvailable", "(L" + JEI_RUNTIME + ";)V");
        if (mCast == null || mFiltCast == null || mRegRec == null || mRegAdv == null || mOnAvail == null) {
            System.err.println("PRECOND_FAIL: missing TCon JEIPlugin methods");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // Session cache static fields
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$cacheMapRef", "L" + WEAK_REF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$jeiRecipesCache", "L" + HASH_MAP + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$craftHolderCache", "L" + HASH_MAP + ";", null, null));

        // Helper 1: private static synchronized void oalgo$ensureCacheMap(RecipeMap)
        {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                "oalgo$ensureCacheMap", "(L" + RECIPE_MAP + ";)V", null, null);
            InsnList il = h.instructions;
            LabelNode lReset = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cacheMapRef", "L" + WEAK_REF + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lReset));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lReset));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$jeiRecipesCache", "L" + HASH_MAP + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lReset));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lReset);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RECIPE_MAP}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(L" + OBJ + ";)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cacheMapRef", "L" + WEAK_REF + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, HASH_MAP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_MAP, "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$jeiRecipesCache", "L" + HASH_MAP + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, HASH_MAP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_MAP, "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$craftHolderCache", "L" + HASH_MAP + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        // Helper 2: private static synchronized void oalgo$clearSessionCache()
        {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                "oalgo$clearSessionCache", "()V", null, null);
            InsnList il = h.instructions;
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cacheMapRef", "L" + WEAK_REF + ";"));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$jeiRecipesCache", "L" + HASH_MAP + ";"));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$craftHolderCache", "L" + HASH_MAP + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        // Helper 3: private static synchronized List oalgo$getJeiRecipesCached(RegistryAccess, RecipeMap, RecipeType, Class)
        {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                "oalgo$getJeiRecipesCached", getJeiDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lHit = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$ensureCacheMap", "(L" + RECIPE_MAP + ";)V", false));

            // key = List.of(recipeType, clazz)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(L" + OBJ + ";L" + OBJ + ";)L" + LIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$jeiRecipesCache", "L" + HASH_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, recipeHelper, "getJEIRecipes", getJeiDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$jeiRecipesCache", "L" + HASH_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));

            // Return defensive copy (ArrayList) so caller cannot mutate cached list
            il.add(lHit);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{REG_ACCESS, RECIPE_MAP, RECIPE_TYPE, CLS, LIST, LIST}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLL + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Helper 4: private static synchronized RecipeHolder oalgo$findFirstCraftingHolderCached(RecipeMap, Class)
        {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                "oalgo$findFirstCraftingHolderCached", findCraftDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lMiss = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$ensureCacheMap", "(L" + RECIPE_MAP + ";)V", false));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$craftHolderCache", "L" + HASH_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "containsKey", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lMiss));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$craftHolderCache", "L" + HASH_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RECIPE_MAP, CLS}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "findFirstCraftingHolder", findCraftDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$craftHolderCache", "L" + HASH_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Wire getCastingRecipes & getFilteredCastingRecipes -> oalgo$getJeiRecipesCached
        replaceStaticCall(mCast, recipeHelper, "getJEIRecipes", getJeiDesc, owner, "oalgo$getJeiRecipesCached");
        replaceStaticCall(mFiltCast, recipeHelper, "getJEIRecipes", getJeiDesc, owner, "oalgo$getJeiRecipesCached");

        // Wire registerAdvanced: IDisplayToolTinkering getJEIRecipes + findFirstCraftingHolder + level==null guard
        replaceStaticCall(mRegAdv, recipeHelper, "getJEIRecipes", getJeiDesc, owner, "oalgo$getJeiRecipesCached");
        replaceStaticCall(mRegAdv, owner, "findFirstCraftingHolder", findCraftDesc, owner, "oalgo$findFirstCraftingHolderCached");
        prependLevelNullGuard(mRegAdv, owner, JEI_REG_ADV);

        // Wire registerRecipes: IDisplayToolTinkering getJEIRecipes (only for IDisplayToolTinkering so other unique types stay zero-overhead) + findFirstCraftingHolder + level==null guard
        for (AbstractInsnNode n = mRegRec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && recipeHelper.equals(mi.owner)
                    && "getJEIRecipes".equals(mi.name)
                    && getJeiDesc.equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof Type t
                        && "slimeknights/tconstruct/library/recipe/tinkerstation/IDisplayToolTinkering".equals(t.getInternalName())) {
                    mi.owner = owner;
                    mi.name = "oalgo$getJeiRecipesCached";
                }
            }
        }
        replaceStaticCall(mRegRec, owner, "findFirstCraftingHolder", findCraftDesc, owner, "oalgo$findFirstCraftingHolderCached");
        prependLevelNullGuard(mRegRec, owner, JEI_REG_REC);

        // Clear session cache at end of onRuntimeAvailable (WITHOUT touching oalgo$safeConfigString!)
        for (AbstractInsnNode n = mOnAvail.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                mOnAvail.instructions.insertBefore(n,
                    new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$clearSessionCache", "()V", false));
            }
        }

        // Add or update onRuntimeUnavailable() to clear session cache
        MethodNode mUnavail = findMethod(cn, "onRuntimeUnavailable", "()V");
        if (mUnavail == null) {
            mUnavail = new MethodNode(Opcodes.ACC_PUBLIC, "onRuntimeUnavailable", "()V", null, null);
            mUnavail.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$clearSessionCache", "()V", false));
            mUnavail.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mUnavail);
        } else {
            mUnavail.instructions.insert(
                new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$clearSessionCache", "()V", false));
        }

        return RC_PENDING;
    }

    private static int patchTconMeltingFuelHandler(ClassNode cn, boolean apply) {
        String owner = "slimeknights/tconstruct/plugin/jei/melting/MeltingFuelHandler";
        String o2i = "it/unimi/dsi/fastutil/objects/Object2IntOpenHashMap";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "registerSolidFuels", "(L" + JEI_ING_MGR + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing MeltingFuelHandler.registerSolidFuels");
            return RC_ERROR;
        }

        // Find the two `aload_1; invokeinterface Collection.size()I; invokespecial <init>(I)V` sites
        List<AbstractInsnNode[]> capSites = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "<init>".equals(mi.name) && "(I)V".equals(mi.desc)
                    && (ARRAY_LIST.equals(mi.owner) || o2i.equals(mi.owner))) {
                AbstractInsnNode pSize = prevReal(mi);
                AbstractInsnNode pLoad = prevReal(pSize);
                if (pSize instanceof MethodInsnNode ms && COLL.equals(ms.owner) && "size".equals(ms.name)
                        && pLoad instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD && vl.var == 1) {
                    capSites.add(new AbstractInsnNode[]{pLoad, pSize});
                }
            }
        }

        // Find loop header (LabelNode right before `aload 4; invokeinterface Iterator.hasNext()Z`) and `astore 5`
        LabelNode loopLabel = null;
        AbstractInsnNode astore5 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ITER.equals(mi.owner) && "hasNext".equals(mi.name)) {
                AbstractInsnNode p = prevReal(mi);
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4) {
                    // Walk backwards across labels/frames to find the LabelNode
                    for (AbstractInsnNode q = p.getPrevious(); q != null; q = q.getPrevious()) {
                        if (q instanceof LabelNode ln) {
                            loopLabel = ln;
                            break;
                        }
                        if (q.getOpcode() >= 0) break;
                    }
                }
            } else if (loopLabel != null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 5) {
                astore5 = v;
                break;
            }
        }

        if (capSites.size() != 2 || loopLabel == null || astore5 == null) {
            System.err.println("PRECOND_FAIL: MeltingFuelHandler.registerSolidFuels unexpected layout (caps="
                + capSites.size() + ")");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // Add helper: private static boolean oalgo$mayBeCookingFuel(ItemStack)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$mayBeCookingFuel", "(L" + ITEM_STACK + ";)Z", null, null);
        {
            InsnList il = h.instructions;
            LabelNode lTrue = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isComponentsPatchEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "components", "()L" + DC_MAP + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPS, "COOKING_FUEL", "L" + DC_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DC_MAP, "has", "(L" + DC_TYPE + ";)Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lTrue);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ITEM_STACK}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(h);

        // 1. Replace initial capacities (82,000 -> 256)
        for (AbstractInsnNode[] pair : capSites) {
            mn.instructions.insertBefore(pair[0], new IntInsnNode(Opcodes.SIPUSH, 256));
            mn.instructions.remove(pair[0]);
            mn.instructions.remove(pair[1]);
        }

        // 2. Insert fast-skip after astore 5 jumping to existing loopLabel (which already has a valid frame!)
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$mayBeCookingFuel", "(L" + ITEM_STACK + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopLabel));
        mn.instructions.insert(astore5, guard);

        return RC_PENDING;
    }

    // =========================================================================
    // 6. Occultism-Suite-26.4.jar — BattlefieldRecipeCategory & JeiPlugin
    //    NEVER touches RitualRecipeCategory, OalgoOccultismJeiHelper, or SpiritTradeRecipeCategory!
    // =========================================================================

    private static int patchOccBattlefieldCategory(ClassNode cn, boolean apply) {
        String owner = "com/klikli_dev/occultism/integration/jei/impl/recipes/BattlefieldRecipeCategory";
        String recCls = "com/klikli_dev/occultism/integration/jei/impl/recipes/BattlefieldRecipeJEI";
        String setDesc = "(L" + JEI_LAYOUT + ";L" + recCls + ";L" + JEI_FOCUS_GRP + ";)V";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "setRecipe", setDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing BattlefieldRecipeCategory.setRecipe");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$toolsDisplay", "L" + SLOT_DISP + ";", null, null));

        // Add cached safe tools SlotDisplay helper
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getToolsDisplay", "()L" + SLOT_DISP + ";", null, null);
        {
            InsnList il = h.instructions;
            LabelNode lInit = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            LabelNode lStore = new LabelNode();

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$toolsDisplay", "L" + SLOT_DISP + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lInit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lInit);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEF_REG + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NF_TAGS_ITEMS, "TOOLS", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "get", "(L" + TAG_KEY + ";)L" + OPT + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new TypeInsnNode(Opcodes.NEW, SLOT_DISP_TAG));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SLOT_DISP_TAG, "<init>", "(L" + HOLDER_SET + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SLOT_DISP_EMPTY, "INSTANCE", "L" + SLOT_DISP_EMPTY + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));

            il.add(lStore);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SLOT_DISP}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$toolsDisplay", "L" + SLOT_DISP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(h);

        // Rewrite setRecipe: slot (8, 4) uses RENDER_ONLY + cached oalgo$getToolsDisplay(); other 3 slots identical!
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "RENDER_ONLY", "L" + JEI_ROLE + ";"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$getToolsDisplay", "()L" + SLOT_DISP + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + SLOT_DISP + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "INPUT", "L" + JEI_ROLE + ";"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 28));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recCls, "getInputItem", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "INPUT", "L" + JEI_ROLE + ";"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 48));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recCls, "getSoulItems", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "OUTPUT", "L" + JEI_ROLE + ";"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recCls, "getOutputItems", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        return RC_PENDING;
    }

    private static int patchOccJeiPlugin(ClassNode cn, boolean apply) {
        String owner = "com/klikli_dev/occultism/integration/jei/impl/JeiPlugin";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mReg = findMethod(cn, "registerRecipes", "(L" + JEI_REG_REC + ";)V");
        MethodNode mGet = findMethod(cn, "getRecipes", "(L" + RECIPE_MAP + ";L" + RECIPE_TYPE + ";)L" + LIST + ";");
        if (mReg == null || mGet == null) {
            System.err.println("PRECOND_FAIL: missing Occultism JeiPlugin methods");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        prependLevelNullGuard(mReg, owner, JEI_REG_REC);

        // Harden getRecipes against null RecipeMap or non-List Collection
        clearMethod(mGet);
        {
            InsnList il = mGet.instructions;
            LabelNode lNonNull = new LabelNode();
            LabelNode lNotList = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNonNull);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, RECIPE_MAP, RECIPE_TYPE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)L" + COLL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIST));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotList));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNotList);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{owner, RECIPE_MAP, RECIPE_TYPE, COLL}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLL + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Add or update onRuntimeUnavailable() clearing static runtime
        MethodNode mUnavail = findMethod(cn, "onRuntimeUnavailable", "()V");
        if (mUnavail == null) {
            mUnavail = new MethodNode(Opcodes.ACC_PUBLIC, "onRuntimeUnavailable", "()V", null, null);
            mUnavail.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            mUnavail.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "runtime", "L" + JEI_RUNTIME + ";"));
            mUnavail.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mUnavail);
        } else {
            InsnList clear = new InsnList();
            clear.add(new InsnNode(Opcodes.ACONST_NULL));
            clear.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "runtime", "L" + JEI_RUNTIME + ";"));
            mUnavail.instructions.insert(clear);
        }

        return RC_PENDING;
    }

    // =========================================================================
    // 7. Magic-Suite-26.4.jar — HexereiJei, BottlingRecipeJEI, WoodcutterRecipeCategory
    // =========================================================================

    private static int patchHexereiJei(ClassNode cn, boolean apply) {
        String owner = "net/joefoxe/hexerei/integration/jei/HexereiJei";
        String pkgRec = "net/joefoxe/hexerei/data/recipes/";
        String pkgJei = "net/joefoxe/hexerei/integration/jei/";
        String potionMix = "net/joefoxe/hexerei/fluid/PotionMixingRecipes";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "registerRecipes", "(L" + JEI_REG_REC + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing HexereiJei.registerRecipes");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // Helper: private static List oalgo$unwrapRecipes(RecipeMap, RecipeType)
        String unwrapDesc = "(L" + RECIPE_MAP + ";L" + RECIPE_TYPE + ";)L" + LIST + ";";
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$unwrapRecipes", unwrapDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)L" + COLL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{RECIPE_MAP, RECIPE_TYPE, COLL, ARRAY_LIST, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{RECIPE_MAP, RECIPE_TYPE, COLL, ARRAY_LIST, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Rewrite registerRecipes: 1 single crafting pass (not 4!) + HashSet woodcutter dedup + disconnect guard
        clearMethod(mn);
        {
            InsnList il = mn.instructions;
            // locals:
            // 0=this, 1=registration, 2=rm(RecipeMap), 3=addToCandle(ArrayList), 4=crowFlute(ArrayList),
            // 5=bookOfShadows(ArrayList), 6=keychain(ArrayList), 7=iter(Iterator), 8=holder(RecipeHolder), 9=val(Recipe)
            LabelNode lHasLevel = new LabelNode();
            LabelNode lCraftLoop = new LabelNode();
            LabelNode lNotCandle = new LabelNode();
            LabelNode lNotFlute = new LabelNode();
            LabelNode lNotBook = new LabelNode();
            LabelNode lCraftNext = new LabelNode();
            LabelNode lCraftDone = new LabelNode();
            LabelNode lPotionReady = new LabelNode();
            LabelNode lSkipPotion = new LabelNode();
            LabelNode lWcSame = new LabelNode();
            LabelNode lWcLoop2 = new LabelNode();
            LabelNode lWcNext2 = new LabelNode();
            LabelNode lWcDone2 = new LabelNode();
            LabelNode lWcAddAllDone = new LabelNode();

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            LabelNode lRetEarly = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEarly));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
            il.add(lRetEarly);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_REG_REC}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lHasLevel);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_REG_REC}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getClientRecipeMap", "()L" + RECIPE_MAP + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "recipeMap", "L" + RECIPE_MAP + ";"));

            // Allocate 4 ArrayLists for single-pass CRAFTING partition
            for (int slot = 3; slot <= 6; slot++) {
                il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, slot));
            }

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_TYPE, "CRAFTING", "L" + RECIPE_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)L" + COLL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            Object[] craftLocals = new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ITER};
            il.add(lCraftLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 8, craftLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCraftDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            // 1) AddToCandleRecipe
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, pkgRec + "AddToCandleRecipe"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotCandle));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCraftNext));

            // 2) CrowFluteRecipe
            il.add(lNotCandle);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ITER, RECIPE_HOLDER, RECIPE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, pkgRec + "CrowFluteRecipe"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotFlute));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCraftNext));

            // 3) BookOfShadowsRecipe (keeps RecipeHolder!)
            il.add(lNotFlute);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ITER, RECIPE_HOLDER, RECIPE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, pkgRec + "BookOfShadowsRecipe"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotBook));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCraftNext));

            // 4) KeychainRecipe
            il.add(lNotBook);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ITER, RECIPE_HOLDER, RECIPE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, pkgRec + "KeychainRecipe"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCraftNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lCraftNext);
            il.add(new FrameNode(Opcodes.F_FULL, 8, craftLocals, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCraftLoop));

            // Register recipes in exact original order
            il.add(lCraftDone);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST}, 0, new Object[]{}));

            // 1. AddToCandle
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "AddToCandleRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 2. CrowFlute
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "FluteRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 3. BookOfShadows (RecipeTypes.CRAFTING)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_REC_TYPES, "CRAFTING", "L" + JEI_HOLDER_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 4. MixingCauldron
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "MixingCauldronRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "MixingCauldronRecipe$Type", "INSTANCE", "L" + pkgRec + "MixingCauldronRecipe$Type;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$unwrapRecipes", unwrapDesc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 5. FluidMixing
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "FluidMixingRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "FluidMixingRecipe$Type", "INSTANCE", "L" + pkgRec + "FluidMixingRecipe$Type;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$unwrapRecipes", unwrapDesc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 6. PotionMixingRecipes.ALL
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, potionMix, "ALL", "L" + LIST + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPotionReady));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, potionMix, "ALL", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipPotion));
            il.add(lPotionReady);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPotion));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, potionMix, "createRecipes", "(L" + LEVEL + ";)L" + LIST + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, potionMix, "ALL", "L" + LIST + ";"));

            il.add(lSkipPotion);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, potionMix, "ALL", "L" + LIST + ";"));
            LabelNode lAfterPotion = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterPotion));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "FluidMixingRecipeCategory", "POTION_RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, potionMix, "ALL", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            il.add(lAfterPotion);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST}, 0, new Object[]{}));

            // 7. Bottling
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "BottlingRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, pkgJei + "BottlingRecipeJEI", "getRecipeList", "(L" + RECIPE_MAP + ";)L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 8. Dipper
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "DipperRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "DipperRecipe$Type", "INSTANCE", "L" + pkgRec + "DipperRecipe$Type;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$unwrapRecipes", unwrapDesc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 9. PestleAndMortar
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "PestleAndMortarRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "PestleAndMortarRecipe$Type", "INSTANCE", "L" + pkgRec + "PestleAndMortarRecipe$Type;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$unwrapRecipes", unwrapDesc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 10. DryingRack
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "DryingRackRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "DryingRackRecipe$Type", "INSTANCE", "L" + pkgRec + "DryingRackRecipe$Type;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$unwrapRecipes", unwrapDesc, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 11. Woodcutter (O(1) HashSet dedup instead of O(W^2) List.contains!)
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "ModRecipeTypes", "WOODCUTTING_TYPE", "L" + DEF_HOLDER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_TYPE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // woodType

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$unwrapRecipes", unwrapDesc, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // woodcutterList

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "WoodcutterRecipe$Type", "INSTANCE", "L" + pkgRec + "WoodcutterRecipe$Type;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lWcSame));

            il.add(new TypeInsnNode(Opcodes.NEW, HASH_SET));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_SET, "<init>", "(L" + COLL + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9)); // seenSet

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "WoodcutterRecipe$Type", "INSTANCE", "L" + pkgRec + "WoodcutterRecipe$Type;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)L" + COLL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(lWcLoop2);
            il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, RECIPE_TYPE, LIST, HASH_SET, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lWcDone2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "add", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lWcNext2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lWcNext2);
            il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, RECIPE_TYPE, LIST, HASH_SET, ITER}, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lWcLoop2));

            il.add(lWcDone2);
            il.add(lWcSame);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, RECIPE_TYPE, LIST}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "WoodcutterRecipes", "ALL", "L" + LIST + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lWcAddAllDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgRec + "WoodcutterRecipes", "ALL", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "addAll", "(L" + COLL + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lWcAddAllDone);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{owner, JEI_REG_REC, RECIPE_MAP, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, ARRAY_LIST, RECIPE_TYPE, LIST}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "WoodcutterRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 12. Keychain (already partitioned in single pass!)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "KeychainApplyRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 13. BloodSigil
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "BloodSigilRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, pkgJei + "BloodSigilRecipeJEI", "getRecipeList", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            // 14. PlantPicking
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, pkgJei + "PlantPickingRecipeCategory", "RECIPE_TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, pkgJei + "PlantPickingRecipeJEI", "getRecipeList", "()L" + LIST + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes", "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));

            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Add or update onRuntimeUnavailable() to clear static runtime, jeiRuntime, and recipeMap
        MethodNode mUnavail = findMethod(cn, "onRuntimeUnavailable", "()V");
        if (mUnavail == null) {
            mUnavail = new MethodNode(Opcodes.ACC_PUBLIC, "onRuntimeUnavailable", "()V", null, null);
            mUnavail.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            mUnavail.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "runtime", "Lmezz/jei/api/runtime/IRecipesGui;"));
            mUnavail.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            mUnavail.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "jeiRuntime", "L" + JEI_RUNTIME + ";"));
            mUnavail.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_MAP, "EMPTY", "L" + RECIPE_MAP + ";"));
            mUnavail.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "recipeMap", "L" + RECIPE_MAP + ";"));
            mUnavail.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mUnavail);
        } else {
            InsnList clear = new InsnList();
            clear.add(new InsnNode(Opcodes.ACONST_NULL));
            clear.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "runtime", "Lmezz/jei/api/runtime/IRecipesGui;"));
            clear.add(new InsnNode(Opcodes.ACONST_NULL));
            clear.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "jeiRuntime", "L" + JEI_RUNTIME + ";"));
            clear.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_MAP, "EMPTY", "L" + RECIPE_MAP + ";"));
            clear.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "recipeMap", "L" + RECIPE_MAP + ";"));
            mUnavail.instructions.insert(clear);
        }

        return RC_PENDING;
    }

    private static int patchHexereiBottling(ClassNode cn, boolean apply) {
        String modRt = "net/joefoxe/hexerei/data/recipes/ModRecipeTypes";
        String emptyRec = "net/joefoxe/hexerei/data/recipes/CauldronEmptyingRecipe";
        String mixRec = "net/joefoxe/hexerei/data/recipes/FluidMixingRecipe";
        String potionMix = "net/joefoxe/hexerei/fluid/PotionMixingRecipes";
        String potionHandler = "net/joefoxe/hexerei/fluid/PotionFluidHandler";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "getRecipeList", "(L" + RECIPE_MAP + ";)L" + LIST + ";");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing BottlingRecipeJEI.getRecipeList");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        clearMethod(mn);
        InsnList il = mn.instructions;

        // locals:
        // 0=rm, 1=recipeList(ArrayList), 2=seenFluids(HashSet<FluidResource>), 3=iter/all
        // 4=rec(CauldronEmptyingRecipe|FluidMixingRecipe), 5=bottleIng(Ingredient), 6=key(FluidResource)
        // 7=liquidOut(FluidStack), 8=potionItem(ItemStack), 9=fluidOut250(FluidStack)
        LabelNode lLoop1 = new LabelNode();
        LabelNode lDone1 = new LabelNode();
        LabelNode lLoop2 = new LabelNode();
        LabelNode lNext2 = new LabelNode();
        LabelNode lDone2 = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, modRt, "CAULDRON_EMPTYING_TYPE", "L" + DEF_HOLDER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "get", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_TYPE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)L" + COLL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new TypeInsnNode(Opcodes.NEW, HASH_SET));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_SET, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lLoop1);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{RECIPE_MAP, ARRAY_LIST, HASH_SET, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, emptyRec));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, emptyRec, "getFluid", "()L" + FLUID_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUID_RES, "of", "(L" + FLUID_STACK + ";)L" + FLUID_RES + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

        il.add(lDone1);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{RECIPE_MAP, ARRAY_LIST, HASH_SET}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, potionMix, "ALL", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDone2));

        // Hoist Ingredient.of(Items.GLASS_BOTTLE) ONCE outside loop!
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "GLASS_BOTTLE", "L" + ITEM + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "(L" + ITEM_LIKE + ";)L" + ING + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        Object[] loop2Locals = new Object[]{RECIPE_MAP, ARRAY_LIST, HASH_SET, ITER, Opcodes.TOP, ING};
        il.add(lLoop2);
        il.add(new FrameNode(Opcodes.F_FULL, 6, loop2Locals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, mixRec));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mixRec, "getLiquidOutput", "()L" + FLUID_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUID_RES, "of", "(L" + FLUID_STACK + ";)L" + FLUID_RES + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "contains", "(L" + OBJ + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, potionHandler, "fillBottle", "(L" + FLUID_STACK + ";)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 250));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "copyWithAmount", "(I)L" + FLUID_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, emptyRec));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUID_STACK_TPL, "fromNonEmptyStack", "(L" + FLUID_STACK + ";)L" + FLUID_STACK_TPL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK_TPL, "fromNonEmptyStack", "(L" + ITEM_STACK + ";)L" + ITEM_STACK_TPL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, emptyRec, "<init>",
            "(L" + ING + ";L" + FLUID_STACK_TPL + ";L" + ITEM_STACK_TPL + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_SET, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNext2);
        il.add(new FrameNode(Opcodes.F_FULL, 6, loop2Locals, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

        il.add(lDone2);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{RECIPE_MAP, ARRAY_LIST, HASH_SET}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        return RC_PENDING;
    }

    private static int patchHexereiWoodcutterCategory(ClassNode cn, boolean apply) {
        String owner = "net/joefoxe/hexerei/integration/jei/WoodcutterRecipeCategory";
        String wcRec = "net/joefoxe/hexerei/data/recipes/WoodcutterRecipe";
        String setDesc = "(L" + JEI_LAYOUT + ";L" + wcRec + ";L" + JEI_FOCUS_GRP + ";)V";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mn = findMethod(cn, "setRecipe", setDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing WoodcutterRecipeCategory.setRecipe");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);
        clearMethod(mn);
        InsnList il = mn.instructions;

        // locals: 0=this, 1=builder, 2=recipe, 3=focuses, 4=count(I), 5=input(Ingredient), 6=inSlot(IRecipeSlotBuilder), 7=stacks(ArrayList), 8=iter(Iterator)
        LabelNode lCountGt1 = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopDone = new LabelNode();
        LabelNode lOutput = new LabelNode();

        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, wcRec, "ingredientCount", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, wcRec, "input", "()L" + ING + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "INPUT", "L" + JEI_ROLE + ";"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 14));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Fast-path count == 1 -> slot.add(Ingredient) directly (0 Stream, 0 ItemStack list alloc!)
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCountGt1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + ING + ";)L" + JEI_ACCEPTOR + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lOutput));

        // count > 1 -> zero-lambda loop
        il.add(lCountGt1);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_LAYOUT, wcRec, JEI_FOCUS_GRP, Opcodes.INTEGER, ING, JEI_SLOT}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "items", "()L" + STREAM + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{owner, JEI_LAYOUT, wcRec, JEI_FOCUS_GRP, Opcodes.INTEGER, ING, JEI_SLOT, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";I)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lLoopDone);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{owner, JEI_LAYOUT, wcRec, JEI_FOCUS_GRP, Opcodes.INTEGER, ING, JEI_SLOT, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "addItemStacks", "(L" + LIST + ";)L" + JEI_ACCEPTOR + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lOutput);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_LAYOUT, wcRec, JEI_FOCUS_GRP, Opcodes.INTEGER, ING, JEI_SLOT}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ROLE, "OUTPUT", "L" + JEI_ROLE + ";"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 70));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_LAYOUT, "addSlot", "(L" + JEI_ROLE + ";II)L" + JEI_SLOT + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getResultItem", "(L" + wcRec + ";)L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_SLOT, "add", "(L" + ITEM_STACK + ";)L" + JEI_ACCEPTOR + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        return RC_PENDING;
    }

    // =========================================================================
    // 8. AE2-Suite-26.4.jar — JEIPlugin
    //    PRESERVES oalgocraft$addTagAttunement (patch_swarm_run8_jei_26_4.py)
    //    AND Collection.isEmpty()Z (patch_swarm_v24_ae2_jei_empty_facades_26_4.py)!
    // =========================================================================

    private static int patchAe2JeiPlugin(ClassNode cn, boolean apply) {
        String owner = "appeng/client/integrations/jei/JEIPlugin";
        String p2pInt = "appeng/api/features/P2PTunnelAttunementInternal";
        String resultant = p2pInt + "$Resultant";
        String attDisp = "appeng/client/integrations/jei/AttunementDisplay";
        String attCat = "appeng/client/integrations/jei/AttunementCategory";
        String itemModText = "appeng/core/localization/ItemModText";
        String aeCfg = "appeng/core/AEConfig";
        String aeBlocks = "appeng/core/definitions/AEBlocks";
        String aeItems = "appeng/core/definitions/AEItems";
        String blkDef = "appeng/core/definitions/BlockDefinition";
        String itemDef = "appeng/core/definitions/ItemDefinition";
        String facadeTab = "appeng/core/FacadeCreativeTab";
        String itemListMod = "appeng/integration/abstraction/ItemListMod";
        String itemListAdapter = "appeng/integration/abstraction/ItemListModAdapter";
        String jeiAdapter = "appeng/client/integrations/jei/JeiItemListModAdapter";

        if (hasField(cn, MARKER_FIELD)) return RC_OK;
        MethodNode mP2p = findMethod(cn, "registerP2PAttunement", "(L" + JEI_REG_REC + ";)V");
        MethodNode mAvail = findMethod(cn, "onRuntimeAvailable", "(L" + JEI_RUNTIME + ";)V");
        MethodNode mUnavail = findMethod(cn, "onRuntimeUnavailable", "()V");
        if (mP2p == null || mAvail == null || mUnavail == null) {
            System.err.println("PRECOND_FAIL: missing AE2 JEIPlugin methods");
            return RC_ERROR;
        }
        // Verify patch_swarm_run8's oalgocraft$addTagAttunement helper is present before rewriting registerP2PAttunement
        if (findMethod(cn, "oalgocraft$addTagAttunement", "(L" + LIST + ";L" + MAP_ENTRY + ";)V") == null) {
            System.err.println("PRECOND_FAIL: missing AE2 oalgocraft$addTagAttunement (run patch_swarm_run8 first)");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        addMarkerField(cn);

        // 8a. Rewrite registerP2PAttunement: single pass over BuiltInRegistries.ITEM (53.7k once instead of 53.7k * N!)
        //     and PRESERVE oalgocraft$addTagAttunement(attunementRecipes, entry) call!
        clearMethod(mP2p);
        {
            InsnList il = mP2p.instructions;
            // locals:
            // 0=this, 1=registration, 2=attunementRecipes(ArrayList), 3=apiTunnels(List),
            // 4=n(I), 5=buckets(ArrayList[]), 6=i/iter, 7=item/r, 8=stack/bucket, 9=j
            LabelNode lHasLevel = new LabelNode();
            LabelNode lRetEarly = new LabelNode();
            LabelNode lApiEmpty = new LabelNode();
            LabelNode lInitLoop = new LabelNode();
            LabelNode lInitDone = new LabelNode();
            LabelNode lItemLoop = new LabelNode();
            LabelNode lPredLoop = new LabelNode();
            LabelNode lPredNext = new LabelNode();
            LabelNode lItemNext = new LabelNode();
            LabelNode lItemDone = new LabelNode();
            LabelNode lBuildLoop = new LabelNode();
            LabelNode lBuildNext = new LabelNode();
            LabelNode lTagStart = new LabelNode();
            LabelNode lTagLoop = new LabelNode();
            LabelNode lTagDone = new LabelNode();

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEarly));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
            il.add(lRetEarly);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_REG_REC}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lHasLevel);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, JEI_REG_REC}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // attunementRecipes

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, p2pInt, "getApiTunnels", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFLE, lApiEmpty));

            // ArrayList[] buckets = new ArrayList[n];
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, ARRAY_LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lInitLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInitDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInitLoop));

            // Single pass over BuiltInRegistries.ITEM (ONE default ItemStack per item!)
            il.add(lInitDone);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEF_REG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REG, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(lItemLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItemDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lItemNext));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(lPredLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", ITER, ITEM, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lItemNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, resultant));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, resultant, "stackPredicate", "()L" + PRED + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PRED, "test", "(L" + OBJ + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lPredNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lPredNext);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", ITER, ITEM, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lPredLoop));

            il.add(lItemNext);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", ITER}, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lItemLoop));

            // Build AttunementDisplay for each non-empty bucket
            il.add(lItemDone);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lBuildLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTagStart));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lBuildNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, resultant));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, attDisp));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, ITEM_LIKE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "toArray", "([L" + OBJ + ";)[L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + ITEM_LIKE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "([L" + ITEM_LIKE + ";)L" + ING + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, resultant, "tunnelType", "()L" + ITEM + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, COMP));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, itemModText, "P2P_API_ATTUNEMENT", "L" + itemModText + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemModText, "text", "()L" + MCOMP + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, resultant, "description", "()L" + COMP + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, attDisp, "<init>",
                "(L" + ING + ";L" + ITEM + ";[L" + COMP + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lBuildNext);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, LIST, Opcodes.INTEGER, "[L" + ARRAY_LIST + ";", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBuildLoop));

            // Tag tunnels: PRESERVE exact INVOKESTATIC oalgocraft$addTagAttunement(List, Map$Entry)V anchor!
            il.add(lApiEmpty);
            il.add(lTagStart);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, JEI_REG_REC, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, p2pInt, "getTagTunnels", "()L" + MAP + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "entrySet", "()L" + SET + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lTagLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lTagDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgocraft$addTagAttunement",
                "(L" + LIST + ";L" + MAP_ENTRY + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lTagLoop));

            il.add(lTagDone);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{owner, JEI_REG_REC, ARRAY_LIST, ITER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, attCat, "TYPE", "L" + JEI_REC_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_REG_REC, "addRecipes",
                "(L" + JEI_REC_TYPE + ";L" + LIST + ";)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 8b. Rewrite onRuntimeAvailable: merge debug tools + facades into ONE single removeIngredientsAtRuntime call!
        //     EXPLICITLY keeps INVOKEINTERFACE java/util/Collection.isEmpty ()Z for patch_swarm_v24!
        clearMethod(mAvail);
        {
            InsnList il = mAvail.instructions;
            // locals: 0=this, 1=jeiRuntime, 2=toRemove(ArrayList), 3=facades(Collection)
            LabelNode lSkipDebug = new LabelNode();
            LabelNode lSkipFacades = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "jeiRuntime", "L" + JEI_RUNTIME + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, jeiAdapter));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, jeiAdapter, "<init>", "(L" + JEI_RUNTIME + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, itemListMod, "setAdapter", "(L" + itemListAdapter + ";)V", false));

            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // Debug tools (if !isDebugToolsEnabled())
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, aeCfg, "instance", "()L" + aeCfg + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, aeCfg, "isDebugToolsEnabled", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSkipDebug));

            String[] dbgBlocks = {"DEBUG_CUBE_GEN", "DEBUG_ENERGY_GEN", "DEBUG_ITEM_GEN", "DEBUG_PHANTOM_NODE"};
            for (String f : dbgBlocks) {
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, aeBlocks, f, "L" + blkDef + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, blkDef, "stack", "()L" + ITEM_STACK + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
                il.add(new InsnNode(Opcodes.POP));
            }
            String[] dbgItems = {"DEBUG_CARD", "DEBUG_ERASER", "DEBUG_METEORITE_PLACER", "DEBUG_REPLICATOR_CARD"};
            for (String f : dbgItems) {
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, aeItems, f, "L" + itemDef + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, itemDef, "stack", "()L" + ITEM_STACK + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
                il.add(new InsnNode(Opcodes.POP));
            }

            // Facades (if !isEnableFacadesInRecipeViewer())
            il.add(lSkipDebug);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, JEI_RUNTIME, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, aeCfg, "instance", "()L" + aeCfg + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, aeCfg, "isEnableFacadesInRecipeViewer", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSkipFacades));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, facadeTab, "getDisplayItems", "()L" + COLL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkipFacades));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            // Explicit INVOKEINTERFACE java/util/Collection.isEmpty ()Z anchor!
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSkipFacades));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "addAll", "(L" + COLL + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            // Single bulk removeIngredientsAtRuntime call!
            il.add(lSkipFacades);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, JEI_RUNTIME, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_RUNTIME, "getIngredientManager", "()L" + JEI_ING_MGR + ";", true));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_VANILLA, "ITEM_STACK", "L" + JEI_ING_TYPE_SUB + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_ING_MGR, "removeIngredientsAtRuntime",
                "(L" + JEI_ING_TYPE + ";L" + COLL + ";)V", true));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, JEI_RUNTIME, ARRAY_LIST}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 8c. Update onRuntimeUnavailable: also clear static jeiRuntime = null
        clearMethod(mUnavail);
        {
            InsnList il = mUnavail.instructions;
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "jeiRuntime", "L" + JEI_RUNTIME + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, itemListAdapter, "none", "()L" + itemListAdapter + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, itemListMod, "setAdapter", "(L" + itemListAdapter + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        return RC_PENDING;
    }

    // =========================================================================
    // Shared ASM & JAR Utilities
    // =========================================================================

    private static void addMarkerField(ClassNode cn) {
        if (!hasField(cn, MARKER_FIELD)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER_FIELD, "Z", null, Integer.valueOf(1)));
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static void clearMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }

    private static void replaceStaticCall(
        MethodNode mn, String oldOwner, String oldName, String desc, String newOwner, String newName
    ) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && oldOwner.equals(mi.owner)
                    && oldName.equals(mi.name)
                    && desc.equals(mi.desc)) {
                mi.owner = newOwner;
                mi.name = newName;
            }
        }
    }

    private static void prependLevelNullGuard(MethodNode mn, String thisOwner, String arg1Type) {
        InsnList pre = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lCont = new LabelNode();
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLEVEL + ";"));
        pre.add(new JumpInsnNode(Opcodes.IFNONNULL, lCont));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lRet);
        pre.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{thisOwner, arg1Type}, 1, new Object[]{MC}));
        pre.add(new InsnNode(Opcodes.POP));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lCont);
        pre.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{thisOwner, arg1Type}, 0, new Object[]{}));
        mn.instructions.insertBefore(mn.instructions.getFirst(), pre);
    }

    private static void verifyClassBytes(String label, byte[] bytes) throws AnalyzerException {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode m : cn.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if (m.instructions != null && m.instructions.size() > 0) {
                Analyzer<BasicValue> analyzer = new Analyzer<>(verifier);
                try {
                    analyzer.analyze(cn.name, m);
                } catch (AnalyzerException e) {
                    throw new AnalyzerException(e.node,
                        "Verify fail in " + label + " :: " + m.name + m.desc + ": " + e.getMessage(), e);
                }
            }
        }
    }

    private static boolean hasSignatureEntries(ZipFile zf) {
        Enumeration<? extends ZipEntry> e = zf.entries();
        while (e.hasMoreElements()) {
            if (isSignatureEntry(e.nextElement().getName())) return true;
        }
        return false;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean isNestedJar(String name) {
        return name.endsWith(".jar") && (name.startsWith("META-INF/jarjar/") || name.startsWith("META-INF/jars/"));
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream in = zf.getInputStream(ze); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) >= 0) out.write(buf, 0, n);
            return out.toByteArray();
        }
    }

    private static byte[] stripManifestDigests(byte[] data) {
        String text = new String(data, StandardCharsets.UTF_8);
        String[] lines = text.split("\\r?\\n", -1);
        StringBuilder sb = new StringBuilder(text.length());
        for (String line : lines) {
            if (DIGEST_LINE.matcher(line).matches()) continue;
            sb.append(line).append("\r\n");
        }
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry src, byte[] data, boolean stored) throws IOException {
        ZipEntry dst = new ZipEntry(src.getName());
        if (src.getTime() >= 0) dst.setTime(src.getTime());
        if (stored) {
            dst.setMethod(ZipEntry.STORED);
            dst.setSize(data.length);
            dst.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            dst.setCrc(crc.getValue());
        } else {
            dst.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(dst);
        if (!src.isDirectory() && data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements, boolean hasSignatures) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w5jeiplg.tmp");
        try {
            Set<String> written = new HashSet<>();
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                zos.setLevel(6);
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) continue;
                    written.add(name);
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readEntry(zf, in);
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    boolean store = in.isDirectory() || in.getMethod() == ZipEntry.STORED || isNestedJar(name);
                    writeEntry(zos, in, data, store);
                }
                List<String> newKeys = new ArrayList<>();
                for (String k : replacements.keySet()) {
                    if (!written.contains(k)) newKeys.add(k);
                }
                Collections.sort(newKeys);
                for (String k : newKeys) {
                    ZipEntry ze = new ZipEntry(k);
                    ze.setTime(1704067200000L);
                    writeEntry(zos, ze, replacements.get(k), false);
                }
            }
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            Files.deleteIfExists(tmp);
        }
    }
}
"""


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in TARGET_SET:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(p)
        elif p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
    return found


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Wave-5 slow non-Create JEI plugin optimizer & disconnect-race fixer"
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check only (0=patched, 1=pending, 2=error)")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently (0=ok, 2=error)")
    ap.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x jars")
    ap.add_argument("targets", nargs="+", help="Mods directory or target suite JAR path(s)")
    args = ap.parse_args(argv)

    jars = collect_target_jars(args.targets)
    if not jars:
        print(f"NO_TARGET_JARS: expected one or more of {', '.join(TARGET_JARS)}", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)

    with tempfile.TemporaryDirectory(prefix="w5_jei_slow_plugins_") as tmp:
        tmp_dir = Path(tmp)
        src_path = tmp_dir / "JeiSlowPluginsPatcher.java"
        src_path.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")

        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, "-d", str(tmp_dir), str(src_path)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print(comp.stdout, end="")
            print(comp.stderr, end="", file=sys.stderr)
            return 2

        run_cp = str(tmp_dir) + os.pathsep + asm_cp
        cmd = [
            java,
            "-cp",
            run_cp,
            "JeiSlowPluginsPatcher",
            "apply" if args.apply else "check",
            *(str(j) for j in jars),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        print(res.stdout, end="")
        print(res.stderr, end="", file=sys.stderr)
        if res.returncode != 0:
            return res.returncode

    if args.apply:
        for jar in jars:
            verify_zip_integrity(jar)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
