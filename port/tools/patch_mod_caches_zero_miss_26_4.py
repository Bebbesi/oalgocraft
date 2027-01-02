#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x JAR patcher for OalgoCraft 26.4
Wave 5 — Third-Party Mod Caches + BotanyPots O(540) + MoreCulling Lazy Reload:

  1. moonlight   (Supplementaries-Suite-26.4.jar)
     - GlobalCachedStrategy.computeTokens(): replace all-700-mod-versions hash with
       semantic BlockSetAPI + BlocksColorAPI + dynamic-pack owner mod versions +
       external non-mod packs + affectsDynamicPacks config value hash.
     - GlobalCachedStrategy & ForgeConfigHolder.onConfigChange(): persist dynamic
       config value hash sidecar (oalgo_cfg_hash.txt + OALGO_LAST_CFG_HASH) and
       skip cache invalidation when synced config values match cached values.
     - Preserves all patch_s50_jar_18_26_4.py anchors (ConcurrentHashMap fields,
       needsRegeneration IFNONNULL guard, Logger.debug in ForgeConfigHolder).

  2. marielib    (Nourished-Suite-26.4.jar)
     - BoundedLRU: add oalgo$remove(K) and synchronized oalgo$snapshot().
     - OalgoMarieResolverCache (new helper in dev/marie/framework/runtime/):
       diff-checked server sync/restore, deterministic binary disk backing in
       .oalgocraft-cache/marielib_runtime_resolver_<16hex>.bin (atomic move +
       LRU prune to 4 files), namespacePeers seeding from SourceRegistry, and
       server-side pre-resolution of DataComponents.FOOD items into
       SourceRegistry.snapshotExternalClassifications() (eliminates MP
       HARD_FALLBACK: unclassified regressions).
     - SourceRegistry & RuntimeResolver: diff-check replaceFromServerSync,
       restoreAfterServerSync, and applyFromScanner; lazy fingerprint-validated
       disk load and debounced async save (+ sync flush on disconnect).
     - Preserves all Nourished/MarieLib prior patch anchors.

  3. pointblank  (Firearms-Suite-26.4.jar)
     - PointBlankRecipe.onClientRecipesSynced() / clearClientRecipeCache():
       canonical SHA-256 deduplication across RecipeHolder IDs, groups, results,
       and ingredients so identical recipe payloads skip cache replacement and
       memoized cache invalidation.
     - CommonEventHandler.onPlayerLoggedIn(): remove redundant
       sendRecipeSyncPacket() call (NeoForge RecipesReceivedEvent already syncs
       all PointBlankRecipe entries on join).
     - EXCLUDES CraftingScreen.slotClicked (PR #1436).

  4. botanypots  (Darkhax-Suite-26.4.jar)
     - RecipeCache.lookup(): eliminate duplicate lookupCache.get(stack.getItem()).
     - RecipeCache.buildCache(): invert outer loop from O(53,715 items x 540
       recipes) + LinkedList.remove() to O(540) over recipes via Ingredient
       getValues()/items() + ReferenceOpenHashSet O(1) uncached tracking, with
       lazy fallback scan only for non-simple custom/unknown CacheableRecipes.

  5. moreculling (moreculling-neoforge-26.4-1.10.0-beta.1.jar)
     - MoreStateCulling / BlockStateBase_moreMixin & StateCullingShapeCache /
       BlockStateBase_cullShapeMixin: zero-RAM-overhead lazy sentinel reset
       methods (moreculling$oalgoResetLazyOpacity / moreculling$oalgoResetLazyCullShape).
     - CacheUtils.resetAllCache(): preserve boot #1 skip (oalgo$initialLoadSkipped)
       and ModernFix dynamic_resources guard; replace eager 2.25M BlockState
       model/translucency rebuild on F3+T/resourcepack/shader reloads with an
       O(states) lightweight lazy reset pass.
     - Preserves all patch_swarm_v21 anchors and does NOT touch SpriteUtils or
       TextureAtlasSprite_opacityMixin (Wave 7 MoreCullingSpriteGuardMixin).

Strictly enforces Java 25 + MC 26.4 invariants:
  - Pure OW2 ASM 9.x (no OALGO_GAME_LIBRARIES required at patch time)
  - ClassWriter(ClassWriter.COMPUTE_MAXS) with explicit FrameNodes
  - Verified at patch time with ASM BasicVerifier
  - Deterministic ZIP timestamps, ZIP_STORED preserved for META-INF/jarjar/*.jar
  - Strips META-INF/*.SF/.RSA/.DSA/.EC signatures; atomic replace + ZIP integrity
  - Idempotent --check (0=applied, 1=pending, 2=error) and --apply

Usage:
  py -3 port/tools/patch_mod_caches_zero_miss_26_4.py --check <mods_dir_or_jar>
  py -3 port/tools/patch_mod_caches_zero_miss_26_4.py --apply <mods_dir_or_jar>
  py -3 port/tools/patch_mod_caches_zero_miss_26_4.py --mods <mods_dir> --check|--apply [--target <name>]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

TARGET_SPECS: dict[str, dict[str, object]] = {
    "moonlight": {
        "jar": "Supplementaries-Suite-26.4.jar",
        "extract": (
            "net/mehvahdjukaar/moonlight/core/pack/DynamicResourcesInternals.class",
            "net/mehvahdjukaar/moonlight/api/platform/configs/platform/ForgeConfigHolder.class",
            "net/mehvahdjukaar/moonlight/api/resources/pack/GlobalCachedStrategy.class",
        ),
        "optional_extract": (),
        "additions": (),
    },
    "marielib": {
        "jar": "Nourished-Suite-26.4.jar",
        "extract": (
            "dev/marie/framework/cache/BoundedLRU.class",
            "dev/marie/framework/runtime/SourceRegistry.class",
            "dev/marie/framework/runtime/RuntimeResolver.class",
        ),
        "optional_extract": (
            "dev/marie/framework/runtime/OalgoMarieResolverCache.class",
        ),
        "additions": (
            "dev/marie/framework/runtime/OalgoMarieResolverCache.class",
        ),
    },
    "pointblank": {
        "jar": "Firearms-Suite-26.4.jar",
        "extract": (
            "com/vicmatskiv/pointblank/crafting/PointBlankIngredient$TagIngredient.class",
            "com/vicmatskiv/pointblank/crafting/PointBlankRecipe.class",
            "com/vicmatskiv/pointblank/CommonEventHandler.class",
        ),
        "optional_extract": (),
        "additions": (),
    },
    "botanypots": {
        "jar": "Darkhax-Suite-26.4.jar",
        "extract": (
            "net/darkhax/botanypots/common/api/data/recipes/RecipeCache.class",
        ),
        "optional_extract": (),
        "additions": (),
    },
    "moreculling": {
        "jar": "moreculling-neoforge-26.4-1.10.0-beta.1.jar",
        "extract": (
            "ca/fxco/moreculling/api/blockstate/MoreStateCulling.class",
            "ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin.class",
            "ca/fxco/moreculling/api/blockstate/StateCullingShapeCache.class",
            "ca/fxco/moreculling/mixin/models/cullshape/BlockStateBase_cullShapeMixin.class",
            "ca/fxco/moreculling/utils/CacheUtils.class",
        ),
        "optional_extract": (),
        "additions": (),
    },
}

TARGET_ORDER: tuple[str, ...] = (
    "moonlight",
    "marielib",
    "pointblank",
    "botanypots",
    "moreculling",
)

JAR_TO_TARGET: dict[str, str] = {
    str(spec["jar"]): name for name, spec in TARGET_SPECS.items()
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;

public final class ModCachesZeroMissPatcher implements Opcodes {
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String SB = "java/lang/StringBuilder";
    private static final String LIST = "java/util/List";
    private static final String ALIST = "java/util/ArrayList";
    private static final String SET = "java/util/Set";
    private static final String HSET = "java/util/HashSet";
    private static final String MAP = "java/util/Map";
    private static final String HMAP = "java/util/HashMap";
    private static final String LHMAP = "java/util/LinkedHashMap";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String MAP_ENTRY = "java/util/Map$Entry";
    private static final String ITER = "java/util/Iterator";
    private static final String COLL = "java/util/Collection";
    private static final String COL = "java/util/Collections";
    private static final String PATH = "java/nio/file/Path";
    private static final String FILES = "java/nio/file/Files";
    private static final String THROWABLE = "java/lang/Throwable";
    private static final String EXCEPTION = "java/lang/Exception";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEFAULTED_REG = "net/minecraft/core/DefaultedRegistry";
    private static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    private static final String RECIPE_MGR = "net/minecraft/world/item/crafting/RecipeManager";
    private static final String PACK_TYPE = "net/minecraft/server/packs/PackType";
    private static final String PACK_RES = "net/minecraft/server/packs/PackResources";
    private static final String MD = "java/security/MessageDigest";
    private static final String UTF8_CLS = "java/nio/charset/StandardCharsets";
    private static final String HEXFMT = "java/util/HexFormat";

    // Moonlight
    private static final String ML_DRI = "net/mehvahdjukaar/moonlight/core/pack/DynamicResourcesInternals";
    private static final String ML_DRP = "net/mehvahdjukaar/moonlight/api/resources/pack/DynamicResourcesProvider";
    private static final String ML_FCH = "net/mehvahdjukaar/moonlight/api/platform/configs/platform/ForgeConfigHolder";
    private static final String ML_MCH = "net/mehvahdjukaar/moonlight/api/platform/configs/ModConfigHolder";
    private static final String ML_TCV = "net/mehvahdjukaar/moonlight/api/platform/configs/platform/TrackedConfigValue";
    private static final String ML_GCS = "net/mehvahdjukaar/moonlight/api/resources/pack/GlobalCachedStrategy";
    private static final String ML_FRM = "net/mehvahdjukaar/moonlight/core/misc/FilteredResManager";
    private static final String ML_MAIN = "net/mehvahdjukaar/moonlight/core/Moonlight";
    private static final String ML_PLAT = "net/mehvahdjukaar/moonlight/api/platform/PlatHelper";
    private static final String ML_MTH = "net/mehvahdjukaar/moonlight/api/util/math/MthUtils";
    private static final String ML_BSET = "net/mehvahdjukaar/moonlight/api/set/BlockSetAPI";
    private static final String ML_BREG = "net/mehvahdjukaar/moonlight/api/set/BlockTypeRegistry";
    private static final String ML_BT = "net/mehvahdjukaar/moonlight/api/set/BlockType";
    private static final String ML_BCOL = "net/mehvahdjukaar/moonlight/api/set/BlocksColorAPI";

    // MarieLib / Nourished
    private static final String MR_LRU = "dev/marie/framework/cache/BoundedLRU";
    private static final String MR_AVG = "dev/marie/framework/cache/RunningAverage";
    private static final String MR_SRC = "dev/marie/framework/runtime/SourceRegistry";
    private static final String MR_RR = "dev/marie/framework/runtime/RuntimeResolver";
    private static final String MR_HELPER = "dev/marie/framework/runtime/OalgoMarieResolverCache";
    private static final String MR_RES = "dev/marie/framework/scan/ResolutionResult";
    private static final String MR_STAGE = "dev/marie/framework/scan/RuntimeCascadeStage";
    private static final String MR_MATH = "dev/marie/framework/scan/StageMath";
    private static final String MR_CTX = "dev/marie/framework/core/MarieContext";
    private static final String MR_SCAN = "dev/marie/framework/scanner/ItemScanner";
    private static final String NR_FOOD = "dev/maire/nourished/core/nutrition/FoodNutritionRegistry";

    // PointBlank
    private static final String PB_RECIPE = "com/vicmatskiv/pointblank/crafting/PointBlankRecipe";
    private static final String PB_ING = "com/vicmatskiv/pointblank/crafting/PointBlankIngredient";
    private static final String PB_ITEM_ING = "com/vicmatskiv/pointblank/crafting/PointBlankIngredient$ItemIngredient";
    private static final String PB_TAG_ING = "com/vicmatskiv/pointblank/crafting/PointBlankIngredient$TagIngredient";
    private static final String PB_CEH = "com/vicmatskiv/pointblank/CommonEventHandler";

    // BotanyPots
    private static final String BP_CACHE = "net/darkhax/botanypots/common/api/data/recipes/RecipeCache";
    private static final String BP_RECIPE = "net/darkhax/botanypots/common/api/data/recipes/BotanyPotRecipe";
    private static final String BP_CACHEABLE = "net/darkhax/botanypots/common/api/data/recipes/CacheableRecipe";
    private static final String BP_MOD = "net/darkhax/botanypots/common/impl/BotanyPotsMod";
    private static final String BP_SOIL = "net/darkhax/botanypots/common/impl/data/recipe/soil/BasicSoil";
    private static final String BP_SOIL_P = "net/darkhax/botanypots/common/impl/data/recipe/soil/BasicSoil$Properties";
    private static final String BP_CROP = "net/darkhax/botanypots/common/impl/data/recipe/crop/BasicCrop";
    private static final String BP_CROP_P = "net/darkhax/botanypots/common/impl/data/recipe/crop/BasicCrop$Properties";
    private static final String BP_FERT = "net/darkhax/botanypots/common/impl/data/recipe/fertilizer/BasicFertilizer";
    private static final String BP_FERT_P = "net/darkhax/botanypots/common/impl/data/recipe/fertilizer/BasicFertilizer$Properties";
    private static final String BP_INT = "net/darkhax/botanypots/common/impl/data/recipe/interaction/BasicPotInteraction";
    private static final String BP_INT_P = "net/darkhax/botanypots/common/impl/data/recipe/interaction/BasicPotInteraction$Properties";
    private static final String BP_REF_SET = "it/unimi/dsi/fastutil/objects/ReferenceOpenHashSet";

    // MoreCulling
    private static final String MC_IF_STATE = "ca/fxco/moreculling/api/blockstate/MoreStateCulling";
    private static final String MC_IF_SHAPE = "ca/fxco/moreculling/api/blockstate/StateCullingShapeCache";
    private static final String MC_MIX_STATE = "ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin";
    private static final String MC_MIX_SHAPE = "ca/fxco/moreculling/mixin/models/cullshape/BlockStateBase_cullShapeMixin";
    private static final String MC_CACHE = "ca/fxco/moreculling/utils/CacheUtils";
    private static final String MC_MAIN = "ca/fxco/moreculling/MoreCulling";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: ModCachesZeroMissPatcher <target> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        boolean pending;
        try {
            switch (target) {
                case "moonlight":
                    pending = patchMoonlight(dir, apply);
                    break;
                case "marielib":
                    pending = patchMarieLib(dir, apply);
                    break;
                case "pointblank":
                    pending = patchPointBlank(dir, apply);
                    break;
                case "botanypots":
                    pending = patchBotanyPots(dir, apply);
                    break;
                case "moreculling":
                    pending = patchMoreCulling(dir, apply);
                    break;
                default:
                    System.err.println("Unknown target: " + target);
                    System.exit(2);
                    return;
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
            return;
        }
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    // ==================== Common ASM Utilities ====================

    private static ClassNode readClass(Path p) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void verifyAndWriteClass(Path p, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // Verify every method via BasicVerifier (no game classpath needed)
        ClassNode checkCn = new ClassNode();
        new ClassReader(bytes).accept(checkCn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkCn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(checkCn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "ASM BasicVerifier failed on " + checkCn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        Files.createDirectories(p.getParent());
        Files.write(p, bytes);
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return fn;
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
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

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasLdc(MethodNode mn, String needle) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && needle.equals(ldc.cst)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static FrameNode ffull(Object[] locals, Object... stack) {
        return new FrameNode(F_FULL, locals.length, locals, stack.length, stack);
    }

    private static void emitSbAppendStr(InsnList il, String lit) {
        il.add(new LdcInsnNode(lit));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
    }

    private static void emitSbAppendChar(InsnList il, char ch) {
        il.add(new IntInsnNode(BIPUSH, ch));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(C)Ljava/lang/StringBuilder;", false));
    }

    // ==================== 1. MOONLIGHT ====================

    private static boolean patchMoonlight(Path dir, boolean apply) throws IOException {
        Path pDri = dir.resolve(ML_DRI + ".class");
        Path pFch = dir.resolve(ML_FCH + ".class");
        Path pGcs = dir.resolve(ML_GCS + ".class");

        ClassNode cnDri = readClass(pDri);
        ClassNode cnFch = readClass(pFch);
        ClassNode cnGcs = readClass(pGcs);

        boolean driDone = findMethod(cnDri, "oalgo$getProviderNamespaces", "()Ljava/util/Set;") != null;
        MethodNode fchOnChange = requireMethod(cnFch, "onConfigChange",
            "(Lnet/neoforged/fml/event/config/ModConfigEvent;)V");
        boolean fchDone = findMethod(cnFch, "oalgo$computeDynamicConfigHash",
                "(L" + PACK_TYPE + ";)Ljava/lang/String;") != null
            && findMethod(cnFch, "oalgo$getDynamicConfigOwnerMods", "()Ljava/util/Set;") != null
            && hasMethodCall(fchOnChange, ML_GCS, "oalgo$invalidateIfConfigChanged", "(L" + PACK_TYPE + ";)V")
            && !hasMethodCall(fchOnChange, ML_GCS, "forceInvalidateState", "(L" + PACK_TYPE + ";)V");

        MethodNode gcsCompute = requireMethod(cnGcs, "computeTokens", "(Ljava/util/Collection;)Ljava/util/List;");
        boolean gcsDone = findField(cnGcs, "OALGO_LAST_CFG_HASH") != null
            && findMethod(cnGcs, "oalgo$invalidateIfConfigChanged", "(L" + PACK_TYPE + ";)V") != null
            && hasLdc(gcsCompute, "oalgo_moonlight_semantic_v1");

        if (driDone && fchDone && gcsDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // 1A. DynamicResourcesInternals.oalgo$getProviderNamespaces()
        if (!driDone) {
            if (findField(cnDri, "PROVIDERS") == null) {
                throw new IllegalStateException("Precondition failed: DynamicResourcesInternals missing PROVIDERS");
            }
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                "oalgo$getProviderNamespaces", "()Ljava/util/Set;", null, null);
            InsnList il = m.instructions;
            LabelNode lOuter = new LabelNode();
            LabelNode lOuterEnd = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lInnerEnd = new LabelNode();
            // 0: HashSet out, 1: Iterator<Set>, 2: Set, 3: Iterator<DRP>, 4: DRP, 5: Identifier, 6: String
            il.add(new TypeInsnNode(NEW, HSET));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, HSET, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new LdcInsnNode("moonlight"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new FieldInsnNode(GETSTATIC, ML_DRI, "PROVIDERS", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));

            il.add(lOuter);
            il.add(ffull(new Object[]{HSET, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lOuterEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, SET));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lOuter));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lInner);
            il.add(ffull(new Object[]{HSET, ITER, SET, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lInnerEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ML_DRP));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lInner));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_DRP, "getName", "()L" + IDENTIFIER + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lInner));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lInner));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lInner));

            il.add(lInnerEnd);
            il.add(ffull(new Object[]{HSET, ITER, SET, ITER}));
            il.add(new JumpInsnNode(GOTO, lOuter));

            il.add(lOuterEnd);
            il.add(ffull(new Object[]{HSET, ITER}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            cnDri.methods.add(m);
            verifyAndWriteClass(pDri, cnDri);
        }

        // 1B. ForgeConfigHolder: oalgo$computeDynamicConfigHash, oalgo$getDynamicConfigOwnerMods, redirect onConfigChange
        if (!fchDone) {
            if (findField(cnFch, "trackedValues") == null) {
                throw new IllegalStateException("Precondition failed: ForgeConfigHolder missing trackedValues");
            }
            if (findMethod(cnFch, "oalgo$computeDynamicConfigHash", "(L" + PACK_TYPE + ";)Ljava/lang/String;") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                    "oalgo$computeDynamicConfigHash", "(L" + PACK_TYPE + ";)Ljava/lang/String;", null, null);
                InsnList il = m.instructions;
                // 0: PackType filterType, 1: ArrayList entries, 2: Iterator holders, 3: ModConfigHolder,
                // 4: ForgeConfigHolder, 5: String idStr, 6: List tvList, 7: int i, 8: int sz, 9: TrackedConfigValue
                LabelNode lLoopH = new LabelNode();
                LabelNode lEndH = new LabelNode();
                LabelNode lLoopTv = new LabelNode();
                LabelNode lNextTv = new LabelNode();
                LabelNode lTryS = new LabelNode();
                LabelNode lTryE = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lNoFilter = new LabelNode();

                il.add(new TypeInsnNode(NEW, ALIST));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_MCH, "getTrackedHolders", "()Ljava/util/Collection;", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(ASTORE, 2));

                il.add(lLoopH);
                il.add(ffull(new Object[]{PACK_TYPE, ALIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lEndH));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, ML_MCH));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new TypeInsnNode(INSTANCEOF, ML_FCH));
                il.add(new JumpInsnNode(IFEQ, lLoopH));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new TypeInsnNode(CHECKCAST, ML_FCH));
                il.add(new VarInsnNode(ASTORE, 4));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new JumpInsnNode(IFNULL, lNoFilter));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_FCH, "getPackType", "()L" + PACK_TYPE + ";", false));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new JumpInsnNode(IF_ACMPNE, lLoopH));

                il.add(lNoFilter);
                il.add(ffull(new Object[]{PACK_TYPE, ALIST, ITER, ML_MCH, ML_FCH}));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_FCH, "isLoaded", "()Z", false));
                il.add(new JumpInsnNode(IFEQ, lLoopH));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_FCH, "getId", "()L" + IDENTIFIER + ";", false));
                il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 5));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, ML_FCH, "trackedValues", "Ljava/util/List;"));
                il.add(new VarInsnNode(ASTORE, 6));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new JumpInsnNode(IFNULL, lLoopH));
                il.add(new InsnNode(ICONST_0));
                il.add(new VarInsnNode(ISTORE, 7));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
                il.add(new VarInsnNode(ISTORE, 8));

                il.add(lLoopTv);
                il.add(ffull(new Object[]{PACK_TYPE, ALIST, ITER, ML_MCH, ML_FCH, STR, LIST, INTEGER, INTEGER}));
                il.add(new VarInsnNode(ILOAD, 7));
                il.add(new VarInsnNode(ILOAD, 8));
                il.add(new JumpInsnNode(IF_ICMPGE, lLoopH));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new VarInsnNode(ILOAD, 7));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, ML_TCV));
                il.add(new VarInsnNode(ASTORE, 9));
                il.add(new VarInsnNode(ALOAD, 9));
                il.add(new JumpInsnNode(IFNULL, lNextTv));
                il.add(new VarInsnNode(ALOAD, 9));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ML_TCV, "affectsDynamicPacks", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lNextTv));

                il.add(lTryS);
                il.add(new VarInsnNode(ALOAD, 9));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
                il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 10));
                il.add(new TypeInsnNode(NEW, SB));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, '#');
                il.add(new VarInsnNode(ILOAD, 7));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, '=');
                il.add(new VarInsnNode(ALOAD, 10));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 10));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 10));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(POP));
                il.add(lTryE);
                il.add(new JumpInsnNode(GOTO, lNextTv));

                il.add(lCatch);
                il.add(ffull(new Object[]{PACK_TYPE, ALIST, ITER, ML_MCH, ML_FCH, STR, LIST, INTEGER, INTEGER, ML_TCV},
                    THROWABLE));
                il.add(new InsnNode(POP));

                il.add(lNextTv);
                il.add(ffull(new Object[]{PACK_TYPE, ALIST, ITER, ML_MCH, ML_FCH, STR, LIST, INTEGER, INTEGER}));
                il.add(new IincInsnNode(7, 1));
                il.add(new JumpInsnNode(GOTO, lLoopTv));

                il.add(lEndH);
                il.add(ffull(new Object[]{PACK_TYPE, ALIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_MTH, "sha256Digest", "(Ljava/util/List;)Ljava/lang/String;", false));
                il.add(new InsnNode(ARETURN));
                m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
                cnFch.methods.add(m);
            }

            if (findMethod(cnFch, "oalgo$getDynamicConfigOwnerMods", "()Ljava/util/Set;") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                    "oalgo$getDynamicConfigOwnerMods", "()Ljava/util/Set;", null, null);
                InsnList il = m.instructions;
                LabelNode lOuter = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lInner = new LabelNode();
                // 0: HashSet mods, 1: Iterator holders, 2: ModConfigHolder, 3: ForgeConfigHolder, 4: List, 5: Iterator tv, 6: TCV
                il.add(new TypeInsnNode(NEW, HSET));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, HSET, "<init>", "()V", false));
                il.add(new VarInsnNode(ASTORE, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_MCH, "getTrackedHolders", "()Ljava/util/Collection;", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(ASTORE, 1));

                il.add(lOuter);
                il.add(ffull(new Object[]{HSET, ITER}));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lEnd));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, ML_MCH));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new TypeInsnNode(INSTANCEOF, ML_FCH));
                il.add(new JumpInsnNode(IFEQ, lOuter));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new TypeInsnNode(CHECKCAST, ML_FCH));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new FieldInsnNode(GETFIELD, ML_FCH, "trackedValues", "Ljava/util/List;"));
                il.add(new VarInsnNode(ASTORE, 4));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new JumpInsnNode(IFNULL, lOuter));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(ASTORE, 5));

                il.add(lInner);
                il.add(ffull(new Object[]{HSET, ITER, ML_MCH, ML_FCH, LIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lOuter));
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, ML_TCV));
                il.add(new VarInsnNode(ASTORE, 6));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new JumpInsnNode(IFNULL, lInner));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ML_TCV, "affectsDynamicPacks", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lInner));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_FCH, "getModId", "()Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 7));
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new JumpInsnNode(IFNULL, lOuter));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(POP));
                il.add(new JumpInsnNode(GOTO, lOuter));

                il.add(lEnd);
                il.add(ffull(new Object[]{HSET, ITER}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new InsnNode(ARETURN));
                cnFch.methods.add(m);
            }

            // Redirect GlobalCachedStrategy.forceInvalidateState -> oalgo$invalidateIfConfigChanged
            int redirected = 0;
            for (AbstractInsnNode n = fchOnChange.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESTATIC
                        && ML_GCS.equals(mi.owner)
                        && "forceInvalidateState".equals(mi.name)
                        && ("(L" + PACK_TYPE + ";)V").equals(mi.desc)) {
                    mi.name = "oalgo$invalidateIfConfigChanged";
                    redirected++;
                }
            }
            if (redirected == 0 && !hasMethodCall(fchOnChange, ML_GCS, "oalgo$invalidateIfConfigChanged",
                    "(L" + PACK_TYPE + ";)V")) {
                throw new IllegalStateException("Precondition failed: ForgeConfigHolder.onConfigChange missing forceInvalidateState call");
            }
            verifyAndWriteClass(pFch, cnFch);
        }

        // 1C. GlobalCachedStrategy
        if (!gcsDone) {
            if (findField(cnGcs, "OALGO_LAST_CFG_HASH") == null) {
                cnGcs.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL,
                    "OALGO_LAST_CFG_HASH", "Ljava/util/Map;", null, null));
                MethodNode clinit = requireMethod(cnGcs, "<clinit>", "()V");
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
                    if (n.getOpcode() == RETURN) { ret = n; break; }
                }
                if (ret == null) throw new IllegalStateException("GlobalCachedStrategy.<clinit> missing RETURN");
                InsnList initHash = new InsnList();
                initHash.add(new TypeInsnNode(NEW, CHM));
                initHash.add(new InsnNode(DUP));
                initHash.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
                initHash.add(new FieldInsnNode(PUTSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                clinit.instructions.insertBefore(ret, initHash);
            }

            if (findMethod(cnGcs, "oalgo$getCfgHashPath", "(L" + PACK_TYPE + ";)L" + PATH + ";") == null) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$getCfgHashPath", "(L" + PACK_TYPE + ";)L" + PATH + ";", null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "getCachePath", "(L" + PACK_TYPE + ";)L" + PATH + ";", false));
                il.add(new LdcInsnNode("oalgo_cfg_hash.txt"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true));
                il.add(new InsnNode(ARETURN));
                cnGcs.methods.add(m);
            }

            if (findMethod(cnGcs, "oalgo$readCfgHash", "(L" + PACK_TYPE + ";)Ljava/lang/String;") == null) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$readCfgHash", "(L" + PACK_TYPE + ";)Ljava/lang/String;", null, null);
                InsnList il = m.instructions;
                LabelNode lExists = new LabelNode();
                LabelNode lTryS = new LabelNode();
                LabelNode lTryE = new LabelNode();
                LabelNode lCatch = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$getCfgHashPath", "(L" + PACK_TYPE + ";)L" + PATH + ";", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new InsnNode(ICONST_0));
                il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/LinkOption"));
                il.add(new MethodInsnNode(INVOKESTATIC, FILES, "exists", "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
                il.add(new JumpInsnNode(IFNE, lExists));
                il.add(new LdcInsnNode(""));
                il.add(new InsnNode(ARETURN));
                il.add(lExists);
                il.add(ffull(new Object[]{PACK_TYPE, PATH}));
                il.add(lTryS);
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new FieldInsnNode(GETSTATIC, UTF8_CLS, "UTF_8", "Ljava/nio/charset/Charset;"));
                il.add(new MethodInsnNode(INVOKESTATIC, FILES, "readString",
                    "(Ljava/nio/file/Path;Ljava/nio/charset/Charset;)Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "trim", "()Ljava/lang/String;", false));
                il.add(lTryE);
                il.add(new InsnNode(ARETURN));
                il.add(lCatch);
                il.add(ffull(new Object[]{PACK_TYPE, PATH}, EXCEPTION));
                il.add(new InsnNode(POP));
                il.add(new LdcInsnNode(""));
                il.add(new InsnNode(ARETURN));
                m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, EXCEPTION));
                cnGcs.methods.add(m);
            }

            if (findMethod(cnGcs, "oalgo$writeCfgHash", "(L" + PACK_TYPE + ";Ljava/lang/String;)V") == null) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$writeCfgHash", "(L" + PACK_TYPE + ";Ljava/lang/String;)V", null, null);
                InsnList il = m.instructions;
                LabelNode lTryS = new LabelNode();
                LabelNode lTryE = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lDone = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "getCachePath", "(L" + PACK_TYPE + ";)L" + PATH + ";", false));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$getCfgHashPath", "(L" + PACK_TYPE + ";)L" + PATH + ";", false));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(lTryS);
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new InsnNode(ICONST_0));
                il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/attribute/FileAttribute"));
                il.add(new MethodInsnNode(INVOKESTATIC, FILES, "createDirectories",
                    "(Ljava/nio/file/Path;[Ljava/nio/file/attribute/FileAttribute;)Ljava/nio/file/Path;", false));
                il.add(new InsnNode(POP));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new FieldInsnNode(GETSTATIC, UTF8_CLS, "UTF_8", "Ljava/nio/charset/Charset;"));
                il.add(new InsnNode(ICONST_2));
                il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/OpenOption"));
                il.add(new InsnNode(DUP));
                il.add(new InsnNode(ICONST_0));
                il.add(new FieldInsnNode(GETSTATIC, "java/nio/file/StandardOpenOption", "CREATE", "Ljava/nio/file/StandardOpenOption;"));
                il.add(new InsnNode(AASTORE));
                il.add(new InsnNode(DUP));
                il.add(new InsnNode(ICONST_1));
                il.add(new FieldInsnNode(GETSTATIC, "java/nio/file/StandardOpenOption", "TRUNCATE_EXISTING", "Ljava/nio/file/StandardOpenOption;"));
                il.add(new InsnNode(AASTORE));
                il.add(new MethodInsnNode(INVOKESTATIC, FILES, "writeString",
                    "(Ljava/nio/file/Path;Ljava/lang/CharSequence;Ljava/nio/charset/Charset;[Ljava/nio/file/OpenOption;)Ljava/nio/file/Path;", false));
                il.add(new InsnNode(POP));
                il.add(lTryE);
                il.add(new JumpInsnNode(GOTO, lDone));
                il.add(lCatch);
                il.add(ffull(new Object[]{PACK_TYPE, STR, PATH, PATH}, EXCEPTION));
                il.add(new InsnNode(POP));
                il.add(lDone);
                il.add(ffull(new Object[]{PACK_TYPE, STR, PATH, PATH}));
                il.add(new InsnNode(RETURN));
                m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, EXCEPTION));
                cnGcs.methods.add(m);
            }

            if (findMethod(cnGcs, "oalgo$invalidateIfConfigChanged", "(L" + PACK_TYPE + ";)V") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                    "oalgo$invalidateIfConfigChanged", "(L" + PACK_TYPE + ";)V", null, null);
                InsnList il = m.instructions;
                LabelNode lReadDisk = new LabelNode();
                LabelNode lHaveKnown = new LabelNode();
                LabelNode lInvalidate = new LabelNode();
                // 0: PackType, 1: String current, 2: String known
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_FCH, "oalgo$computeDynamicConfigHash",
                    "(L" + PACK_TYPE + ";)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new FieldInsnNode(GETSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, STR));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new JumpInsnNode(IFNULL, lReadDisk));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(IFEQ, lHaveKnown));

                il.add(lReadDisk);
                il.add(ffull(new Object[]{PACK_TYPE, STR, STR}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$readCfgHash",
                    "(L" + PACK_TYPE + ";)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(IFNE, lHaveKnown));
                il.add(new FieldInsnNode(GETSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(POP));

                il.add(lHaveKnown);
                il.add(ffull(new Object[]{PACK_TYPE, STR, STR}));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(IFNE, lInvalidate));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(IFEQ, lInvalidate));
                il.add(new FieldInsnNode(GETSTATIC, ML_MAIN, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
                il.add(new LdcInsnNode("Skipping resource cache invalidation for {} (synced config values match cache)"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "debug",
                    "(Ljava/lang/String;Ljava/lang/Object;)V", true));
                il.add(new InsnNode(RETURN));

                il.add(lInvalidate);
                il.add(ffull(new Object[]{PACK_TYPE, STR, STR}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "forceInvalidateState", "(L" + PACK_TYPE + ";)V", false));
                il.add(new InsnNode(RETURN));
                cnGcs.methods.add(m);
            }

            // Add helper oalgo$onRefreshCfg(PackType, boolean shouldRegen), oalgo$onWriteCfg(PackType), oalgo$onInvalidateCfg(PackType)
            if (findMethod(cnGcs, "oalgo$onRefreshCfg", "(L" + PACK_TYPE + ";Z)V") == null) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$onRefreshCfg", "(L" + PACK_TYPE + ";Z)V", null, null);
                InsnList il = m.instructions;
                LabelNode lDone = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_FCH, "oalgo$computeDynamicConfigHash",
                    "(L" + PACK_TYPE + ";)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new FieldInsnNode(GETSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(POP));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new JumpInsnNode(IFNE, lDone));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$readCfgHash", "(L" + PACK_TYPE + ";)Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(IFEQ, lDone));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$writeCfgHash", "(L" + PACK_TYPE + ";Ljava/lang/String;)V", false));
                il.add(lDone);
                il.add(ffull(new Object[]{PACK_TYPE, INTEGER, STR}));
                il.add(new InsnNode(RETURN));
                cnGcs.methods.add(m);
            }
            if (findMethod(cnGcs, "oalgo$onWriteCfg", "(L" + PACK_TYPE + ";)V") == null) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$onWriteCfg", "(L" + PACK_TYPE + ";)V", null, null);
                InsnList il = m.instructions;
                LabelNode lWrite = new LabelNode();
                il.add(new FieldInsnNode(GETSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, STR));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new JumpInsnNode(IFNONNULL, lWrite));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_FCH, "oalgo$computeDynamicConfigHash",
                    "(L" + PACK_TYPE + ";)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new FieldInsnNode(GETSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(POP));
                il.add(lWrite);
                il.add(ffull(new Object[]{PACK_TYPE, STR}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$writeCfgHash", "(L" + PACK_TYPE + ";Ljava/lang/String;)V", false));
                il.add(new InsnNode(RETURN));
                cnGcs.methods.add(m);
            }
            if (findMethod(cnGcs, "oalgo$onInvalidateCfg", "(L" + PACK_TYPE + ";)V") == null) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$onInvalidateCfg", "(L" + PACK_TYPE + ";)V", null, null);
                InsnList il = m.instructions;
                LabelNode lTryS = new LabelNode();
                LabelNode lTryE = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lDone = new LabelNode();
                il.add(lTryS);
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$getCfgHashPath", "(L" + PACK_TYPE + ";)L" + PATH + ";", false));
                il.add(new MethodInsnNode(INVOKESTATIC, FILES, "deleteIfExists", "(Ljava/nio/file/Path;)Z", false));
                il.add(new InsnNode(POP));
                il.add(lTryE);
                il.add(new JumpInsnNode(GOTO, lDone));
                il.add(lCatch);
                il.add(ffull(new Object[]{PACK_TYPE}, EXCEPTION));
                il.add(new InsnNode(POP));
                il.add(lDone);
                il.add(ffull(new Object[]{PACK_TYPE}));
                il.add(new FieldInsnNode(GETSTATIC, ML_GCS, "OALGO_LAST_CFG_HASH", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(POP));
                il.add(new InsnNode(RETURN));
                m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, EXCEPTION));
                cnGcs.methods.add(m);
            }

            // Hook refreshState, writeNewState, forceInvalidateState cleanly before RETURN
            MethodNode mRefresh = requireMethod(cnGcs, "refreshState", "(L" + PACK_TYPE + ";Ljava/util/Collection;)V");
            if (!hasMethodCall(mRefresh, ML_GCS, "oalgo$onRefreshCfg", "(L" + PACK_TYPE + ";Z)V")) {
                for (AbstractInsnNode n = mRefresh.instructions.getLast(); n != null; n = n.getPrevious()) {
                    if (n.getOpcode() == RETURN) {
                        InsnList hook = new InsnList();
                        hook.add(new VarInsnNode(ALOAD, 0));
                        hook.add(new VarInsnNode(ILOAD, 4));
                        hook.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$onRefreshCfg", "(L" + PACK_TYPE + ";Z)V", false));
                        mRefresh.instructions.insertBefore(n, hook);
                        break;
                    }
                }
            }
            MethodNode mWrite = requireMethod(cnGcs, "writeNewState", "(L" + PACK_TYPE + ";)V");
            if (!hasMethodCall(mWrite, ML_GCS, "oalgo$onWriteCfg", "(L" + PACK_TYPE + ";)V")) {
                for (AbstractInsnNode n = mWrite.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && ML_GCS.equals(mi.owner) && "writeFingerprint".equals(mi.name)) {
                        InsnList hook = new InsnList();
                        hook.add(new VarInsnNode(ALOAD, 0));
                        hook.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$onWriteCfg", "(L" + PACK_TYPE + ";)V", false));
                        mWrite.instructions.insert(mi, hook);
                        break;
                    }
                }
            }
            MethodNode mInval = requireMethod(cnGcs, "forceInvalidateState", "(L" + PACK_TYPE + ";)V");
            if (!hasMethodCall(mInval, ML_GCS, "oalgo$onInvalidateCfg", "(L" + PACK_TYPE + ";)V")) {
                for (AbstractInsnNode n = mInval.instructions.getLast(); n != null; n = n.getPrevious()) {
                    if (n.getOpcode() == RETURN) {
                        InsnList hook = new InsnList();
                        hook.add(new VarInsnNode(ALOAD, 0));
                        hook.add(new MethodInsnNode(INVOKESTATIC, ML_GCS, "oalgo$onInvalidateCfg", "(L" + PACK_TYPE + ";)V", false));
                        mInval.instructions.insertBefore(n, hook);
                        break;
                    }
                }
            }

            // Replace GlobalCachedStrategy.computeTokens(Collection<PackResources>)List<String>
            rewriteGlobalCachedComputeTokens(gcsCompute);
            verifyAndWriteClass(pGcs, cnGcs);
        }

        return true;
    }

    private static void rewriteGlobalCachedComputeTokens(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;

        // Locals:
        // 0: Collection<PackResources> packs
        // 1: ArrayList<String> tokens
        // 2: int idx
        // 3: Iterator packsIt (later ArrayList setTokens, ArrayList colorTokens, HashSet owners)
        // 4: PackResources p (later Iterator, ArrayList ownerList)
        // 5: String id
        // 6: String desc
        // 7: PackMetadataSection / Optional / String kp
        // 8..11: inner loop vars

        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new LdcInsnNode("oalgo_moonlight_semantic_v1"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));

        // Part 1: External non-dynamic, non-mod packs
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));

        LabelNode lPackLoop = new LabelNode();
        LabelNode lPackEnd = new LabelNode();
        LabelNode lMetaTryS = new LabelNode();
        LabelNode lMetaTryE = new LabelNode();
        LabelNode lMetaCatch = new LabelNode();
        LabelNode lMetaAfter = new LabelNode();
        LabelNode lKpTryS = new LabelNode();
        LabelNode lKpTryE = new LabelNode();
        LabelNode lKpCatch = new LabelNode();
        LabelNode lKpAfter = new LabelNode();

        il.add(lPackLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lPackEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, PACK_RES));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_FRM, "isDynamicPackResource", "(L" + PACK_RES + ";)Z", false));
        il.add(new JumpInsnNode(IFNE, lPackLoop));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_FRM, "isModResourcePack", "(L" + PACK_RES + ";)Z", false));
        il.add(new JumpInsnNode(IFNE, lPackLoop));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PACK_RES, "packId", "()Ljava/lang/String;", true));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new LdcInsnNode(""));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(lMetaTryS);
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/server/packs/metadata/pack/PackMetadataSection",
            "CLIENT_TYPE", "Lnet/minecraft/server/packs/metadata/MetadataSectionType;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PACK_RES, "getMetadataSection",
            "(Lnet/minecraft/server/packs/metadata/MetadataSectionType;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/server/packs/metadata/pack/PackMetadataSection"));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lMetaTryE));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/packs/metadata/pack/PackMetadataSection",
            "description", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/network/chat/Component",
            "getString", "()Ljava/lang/String;", true));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(lMetaTryE);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER, PACK_RES, STR, STR}));
        il.add(new JumpInsnNode(GOTO, lMetaAfter));
        il.add(lMetaCatch);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER, PACK_RES, STR, STR}, EXCEPTION));
        il.add(new InsnNode(POP));

        il.add(lMetaAfter);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER, PACK_RES, STR, STR}));
        il.add(new LdcInsnNode(""));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(lKpTryS);
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PACK_RES, "knownPackInfo", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lKpTryE));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lKpTryE));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(lKpTryE);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER, PACK_RES, STR, STR, STR}));
        il.add(new JumpInsnNode(GOTO, lKpAfter));
        il.add(lKpCatch);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER, PACK_RES, STR, STR, STR}, THROWABLE));
        il.add(new InsnNode(POP));

        il.add(lKpAfter);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER, PACK_RES, STR, STR, STR}));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        emitSbAppendStr(il, "pack[");
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new IincInsnNode(2, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
        emitSbAppendStr(il, "]=");
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        emitSbAppendChar(il, '@');
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        emitSbAppendChar(il, '|');
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lPackLoop));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lMetaTryS, lMetaTryE, lMetaCatch, EXCEPTION));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lKpTryS, lKpTryE, lKpCatch, THROWABLE));

        // Part 2: Semantic BlockSetAPI registries
        il.add(lPackEnd);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ITER}));
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        LabelNode lBsetTryS = new LabelNode();
        LabelNode lBsetTryE = new LabelNode();
        LabelNode lBsetCatch = new LabelNode();
        LabelNode lBsetAfter = new LabelNode();
        LabelNode lRegLoop = new LabelNode();
        LabelNode lBtLoop = new LabelNode();
        LabelNode lChildLoop = new LabelNode();
        LabelNode lChildEnd = new LabelNode();
        LabelNode lJoinLoop = new LabelNode();
        LabelNode lJoinEnd = new LabelNode();

        il.add(lBsetTryS);
        il.add(new MethodInsnNode(INVOKESTATIC, ML_BSET, "getRegistries", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 4));

        il.add(lRegLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lBsetTryE));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ML_BREG));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lRegLoop));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_BREG, "typeName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_BREG, "getValues", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(lBtLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER, ML_BREG, STR, ITER}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lRegLoop));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ML_BT));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lBtLoop));

        // Collect sorted child keys
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_BT, "getChildren", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 10));

        il.add(lChildLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER, ML_BREG, STR, ITER, ML_BT, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lChildEnd));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lChildLoop));

        il.add(lChildEnd);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER, ML_BREG, STR, ITER, ML_BT, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));

        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        emitSbAppendStr(il, "bset:");
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        emitSbAppendChar(il, ':');
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ML_BT, "getId", "()L" + IDENTIFIER + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        emitSbAppendChar(il, '#');
        il.add(new VarInsnNode(ASTORE, 10)); // reuse slot 10 as StringBuilder

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(lJoinLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER, ML_BREG, STR, ITER, ML_BT, ALIST, SB, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lJoinEnd));
        il.add(new VarInsnNode(ILOAD, 11));
        LabelNode lNoComma = new LabelNode();
        il.add(new JumpInsnNode(IFEQ, lNoComma));
        il.add(new VarInsnNode(ALOAD, 10));
        emitSbAppendChar(il, ',');
        il.add(new InsnNode(POP));
        il.add(lNoComma);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER, ML_BREG, STR, ITER, ML_BT, ALIST, SB, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(GOTO, lJoinLoop));

        il.add(lJoinEnd);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER, ML_BREG, STR, ITER, ML_BT, ALIST, SB, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lBtLoop));

        il.add(lBsetTryE);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST}));
        il.add(new JumpInsnNode(GOTO, lBsetAfter));
        il.add(lBsetCatch);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST}, THROWABLE));
        il.add(new InsnNode(POP));

        il.add(lBsetAfter);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lBsetTryS, lBsetTryE, lBsetCatch, THROWABLE));

        // Part 3: Semantic BlocksColorAPI keys
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        LabelNode lColTryS = new LabelNode();
        LabelNode lColTryE = new LabelNode();
        LabelNode lColCatch = new LabelNode();
        LabelNode lColAfter = new LabelNode();
        LabelNode lCblkLoop = new LabelNode();
        LabelNode lCblkEnd = new LabelNode();
        LabelNode lCitmLoop = new LabelNode();

        il.add(lColTryS);
        il.add(new MethodInsnNode(INVOKESTATIC, ML_BCOL, "getBlockKeys", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(lCblkLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lCblkEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        emitSbAppendStr(il, "cblk:");
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lCblkLoop));

        il.add(lCblkEnd);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER}));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_BCOL, "getItemKeys", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(lCitmLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lColTryE));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        emitSbAppendStr(il, "citm:");
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lCitmLoop));

        il.add(lColTryE);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST}));
        il.add(new JumpInsnNode(GOTO, lColAfter));
        il.add(lColCatch);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST}, THROWABLE));
        il.add(new InsnNode(POP));

        il.add(lColAfter);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, ALIST}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lColTryS, lColTryE, lColCatch, THROWABLE));

        // Part 4: Dynamic-pack owner mod versions ONLY
        il.add(new TypeInsnNode(NEW, HSET));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, HSET, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new LdcInsnNode("moonlight"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_DRI, "oalgo$getProviderNamespaces", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_FCH, "oalgo$getDynamicConfigOwnerMods", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));

        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 5));

        LabelNode lOwnerLoop = new LabelNode();
        LabelNode lOwnerEnd = new LabelNode();
        LabelNode lVerTryS = new LabelNode();
        LabelNode lVerTryE = new LabelNode();
        LabelNode lVerCatch = new LabelNode();
        LabelNode lVerAfter = new LabelNode();

        il.add(lOwnerLoop);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, HSET, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lOwnerEnd));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lOwnerLoop));
        il.add(new LdcInsnNode(""));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(lVerTryS);
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_PLAT, "getModVersion", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lVerTryE));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(lVerTryE);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, HSET, ALIST, ITER, STR, STR}));
        il.add(new JumpInsnNode(GOTO, lVerAfter));
        il.add(lVerCatch);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, HSET, ALIST, ITER, STR, STR}, THROWABLE));
        il.add(new InsnNode(POP));

        il.add(lVerAfter);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, HSET, ALIST, ITER, STR, STR}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        emitSbAppendStr(il, "owner:");
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        emitSbAppendChar(il, '@');
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lOwnerLoop));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lVerTryS, lVerTryE, lVerCatch, THROWABLE));

        // Part 5: Semantic affectsDynamicPacks config hash
        il.add(lOwnerEnd);
        il.add(ffull(new Object[]{COLL, ALIST, INTEGER, HSET, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        emitSbAppendStr(il, "cfg_hash=");
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKESTATIC, ML_FCH, "oalgo$computeDynamicConfigHash",
            "(L" + PACK_TYPE + ";)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
    }

    // ==================== 2. MARIELIB / NOURISHED ====================

    private static boolean patchMarieLib(Path dir, boolean apply) throws IOException {
        Path pLru = dir.resolve(MR_LRU + ".class");
        Path pSrc = dir.resolve(MR_SRC + ".class");
        Path pRr = dir.resolve(MR_RR + ".class");
        Path pHelper = dir.resolve(MR_HELPER + ".class");

        ClassNode cnLru = readClass(pLru);
        ClassNode cnSrc = readClass(pSrc);
        ClassNode cnRr = readClass(pRr);

        boolean lruDone = findMethod(cnLru, "oalgo$remove", "(Ljava/lang/Object;)Ljava/lang/Object;") != null
            && findMethod(cnLru, "oalgo$snapshot", "()Ljava/util/Map;") != null;
        MethodNode srcReplace = requireMethod(cnSrc, "replaceFromServerSync", "(Ljava/util/Map;)V");
        MethodNode srcRestore = requireMethod(cnSrc, "restoreAfterServerSync", "()V");
        MethodNode srcSnap = requireMethod(cnSrc, "snapshotExternalClassifications", "()Ljava/util/Map;");
        boolean srcDone = findMethod(cnSrc, "oalgo$externalMap", "()Ljava/util/Map;") != null
            && hasMethodCall(srcReplace, MR_HELPER, "diffAndApplyMap", "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;")
            && hasMethodCall(srcRestore, MR_HELPER, "diffAndApplyMap", "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;")
            && hasMethodCall(srcSnap, MR_HELPER, "buildServerSyncSnapshot", "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Map;");
        MethodNode rrResolve = requireMethod(cnRr, "resolve", "(L" + ITEM_STACK + ";L" + RECIPE_MGR + ";)Ljava/util/Map;");
        boolean rrDone = findMethod(cnRr, "oalgo$resolvedCache", "()L" + MR_LRU + ";") != null
            && findMethod(cnRr, "oalgo$onSourceDiff", "(Ljava/util/Set;)V") != null
            && hasMethodCall(rrResolve, MR_HELPER, "ensureLoaded", "(L" + MR_RR + ";L" + RECIPE_MGR + ";)V");
        boolean helperDone = Files.isRegularFile(pHelper)
            && findMethod(readClass(pHelper), "saveToDiskLocked", "(L" + MR_RR + ";Ljava/lang/String;)V") != null;

        if (lruDone && srcDone && rrDone && helperDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // 2A. BoundedLRU: oalgo$remove(Object) + oalgo$snapshot()
        if (!lruDone) {
            if (findField(cnLru, "inner") == null) {
                throw new IllegalStateException("Precondition failed: BoundedLRU missing inner field");
            }
            if (findMethod(cnLru, "oalgo$remove", "(Ljava/lang/Object;)Ljava/lang/Object;") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$remove", "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
                InsnList il = m.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, MR_LRU, "inner", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(ARETURN));
                cnLru.methods.add(m);
            }
            if (findMethod(cnLru, "oalgo$snapshot", "()Ljava/util/Map;") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$snapshot", "()Ljava/util/Map;", null, null);
                InsnList il = m.instructions;
                LabelNode lTryS = new LabelNode();
                LabelNode lTryE = new LabelNode();
                LabelNode lCatch = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, MR_LRU, "inner", "Ljava/util/Map;"));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new InsnNode(MONITORENTER));
                il.add(lTryS);
                il.add(new TypeInsnNode(NEW, LHMAP));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKESPECIAL, LHMAP, "<init>", "(Ljava/util/Map;)V", false));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new InsnNode(MONITOREXIT));
                il.add(lTryE);
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new InsnNode(ARETURN));
                il.add(lCatch);
                il.add(ffull(new Object[]{MR_LRU, MAP}, THROWABLE));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new InsnNode(MONITOREXIT));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new InsnNode(ATHROW));
                m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
                cnLru.methods.add(m);
            }
            verifyAndWriteClass(pLru, cnLru);
        }

        // 2B. Generate dev/marie/framework/runtime/OalgoMarieResolverCache
        if (!helperDone) {
            ClassNode cnHelper = buildMarieResolverCacheHelper();
            verifyAndWriteClass(pHelper, cnHelper);
        }

        // 2C. SourceRegistry
        if (!srcDone) {
            if (findMethod(cnSrc, "oalgo$externalMap", "()Ljava/util/Map;") == null) {
                MethodNode m = new MethodNode(ACC_STATIC, "oalgo$externalMap", "()Ljava/util/Map;", null, null);
                m.instructions.add(new FieldInsnNode(GETSTATIC, MR_SRC, "EXTERNAL_CLASSIFICATIONS", "Ljava/util/Map;"));
                m.instructions.add(new InsnNode(ARETURN));
                cnSrc.methods.add(m);
            }
            if (findMethod(cnSrc, "oalgo$scannerMap", "()Ljava/util/Map;") == null) {
                MethodNode m = new MethodNode(ACC_STATIC, "oalgo$scannerMap", "()Ljava/util/Map;", null, null);
                m.instructions.add(new FieldInsnNode(GETSTATIC, MR_SRC, "SCANNER_CLASSIFICATIONS", "Ljava/util/Map;"));
                m.instructions.add(new InsnNode(ARETURN));
                cnSrc.methods.add(m);
            }

            // Hook mutation methods to bumpSourceVersion()
            String[][] mutators = new String[][]{
                {"registerClassification", "(L" + IDENTIFIER + ";Ljava/lang/String;F)V"},
                {"applyAuthoritativeOverride", "(L" + IDENTIFIER + ";Ljava/util/Map;)V"},
                {"unregisterClassification", "(L" + IDENTIFIER + ";)V"},
                {"clearExternalClassifications", "()V"},
                {"clearScannerClassifications", "()V"},
            };
            for (String[] pair : mutators) {
                MethodNode m = findMethod(cnSrc, pair[0], pair[1]);
                if (m != null && !hasMethodCall(m, MR_HELPER, "bumpSourceVersion", "()V")) {
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == RETURN) {
                            m.instructions.insertBefore(n, new MethodInsnNode(
                                INVOKESTATIC, MR_HELPER, "bumpSourceVersion", "()V", false));
                        }
                    }
                }
            }

            // Rewrite replaceFromServerSync(Map)
            srcReplace.instructions.clear();
            srcReplace.tryCatchBlocks.clear();
            if (srcReplace.localVariables != null) srcReplace.localVariables.clear();
            {
                InsnList il = srcReplace.instructions;
                LabelNode lChanged = new LabelNode();
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "EXTERNAL_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "diffAndApplyMap",
                    "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new InsnNode(ICONST_1));
                il.add(new FieldInsnNode(PUTSTATIC, MR_SRC, "holdingServerSnapshot", "Z"));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new JumpInsnNode(IFNONNULL, lChanged));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_RR, "getInstance", "()L" + MR_RR + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$onUnchangedSync", "()V", false));
                il.add(new InsnNode(RETURN));
                il.add(lChanged);
                il.add(ffull(new Object[]{MAP, SET}));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_RR, "getInstance", "()L" + MR_RR + ";", false));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$onSourceDiff", "(Ljava/util/Set;)V", false));
                il.add(new InsnNode(RETURN));
            }

            // Rewrite restoreAfterServerSync()
            srcRestore.instructions.clear();
            srcRestore.tryCatchBlocks.clear();
            if (srcRestore.localVariables != null) srcRestore.localVariables.clear();
            {
                InsnList il = srcRestore.instructions;
                LabelNode lProceed = new LabelNode();
                LabelNode lDone = new LabelNode();
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "holdingServerSnapshot", "Z"));
                il.add(new JumpInsnNode(IFNE, lProceed));
                il.add(new InsnNode(RETURN));
                il.add(lProceed);
                il.add(ffull(new Object[]{}));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_RR, "getInstance", "()L" + MR_RR + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$flushDiskCacheSync", "()V", false));
                il.add(new InsnNode(ICONST_0));
                il.add(new FieldInsnNode(PUTSTATIC, MR_SRC, "holdingServerSnapshot", "Z"));
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "EXTERNAL_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "API_REGISTERED_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "diffAndApplyMap",
                    "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;", false));
                il.add(new VarInsnNode(ASTORE, 0));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new JumpInsnNode(IFNULL, lDone));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_RR, "getInstance", "()L" + MR_RR + ";", false));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$onSourceDiff", "(Ljava/util/Set;)V", false));
                il.add(lDone);
                il.add(ffull(new Object[]{SET}));
                il.add(new InsnNode(RETURN));
            }

            // Rewrite applyFromScanner(Map)
            MethodNode srcApplyScan = requireMethod(cnSrc, "applyFromScanner", "(Ljava/util/Map;)V");
            srcApplyScan.instructions.clear();
            srcApplyScan.tryCatchBlocks.clear();
            if (srcApplyScan.localVariables != null) srcApplyScan.localVariables.clear();
            {
                InsnList il = srcApplyScan.instructions;
                LabelNode lLog = new LabelNode();
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "EXTERNAL_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "SCANNER_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "applyFromScanner",
                    "(Ljava/util/Map;Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new JumpInsnNode(IFNULL, lLog));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_RR, "getInstance", "()L" + MR_RR + ";", false));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$onSourceDiff", "(Ljava/util/Set;)V", false));
                il.add(lLog);
                il.add(ffull(new Object[]{MAP, SET}));
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "LOGGER", "Lorg/slf4j/Logger;"));
                il.add(new LdcInsnNode("[SourceRegistry] Scanner applied {} classifications"));
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "SCANNER_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
                il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "info",
                    "(Ljava/lang/String;Ljava/lang/Object;)V", true));
                il.add(new InsnNode(RETURN));
            }

            // Rewrite snapshotExternalClassifications()
            srcSnap.instructions.clear();
            srcSnap.tryCatchBlocks.clear();
            if (srcSnap.localVariables != null) srcSnap.localVariables.clear();
            {
                InsnList il = srcSnap.instructions;
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "EXTERNAL_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new FieldInsnNode(GETSTATIC, MR_SRC, "SCANNER_CLASSIFICATIONS", "Ljava/util/Map;"));
                il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "buildServerSyncSnapshot",
                    "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Map;", false));
                il.add(new InsnNode(ARETURN));
            }
            verifyAndWriteClass(pSrc, cnSrc);
        }

        // 2D. RuntimeResolver
        if (!rrDone) {
            if (findMethod(cnRr, "oalgo$resolvedCache", "()L" + MR_LRU + ";") == null) {
                MethodNode m = new MethodNode(0, "oalgo$resolvedCache", "()L" + MR_LRU + ";", null, null);
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new FieldInsnNode(GETFIELD, MR_RR, "resolvedCache", "L" + MR_LRU + ";"));
                m.instructions.add(new InsnNode(ARETURN));
                cnRr.methods.add(m);
            }
            if (findMethod(cnRr, "oalgo$namespacePeers", "()Ljava/util/concurrent/ConcurrentHashMap;") == null) {
                MethodNode m = new MethodNode(0, "oalgo$namespacePeers", "()Ljava/util/concurrent/ConcurrentHashMap;", null, null);
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new FieldInsnNode(GETFIELD, MR_RR, "namespacePeers", "Ljava/util/concurrent/ConcurrentHashMap;"));
                m.instructions.add(new InsnNode(ARETURN));
                cnRr.methods.add(m);
            }
            if (findMethod(cnRr, "oalgo$onUnchangedSync", "()V") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$onUnchangedSync", "()V", null, null);
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "onUnchangedSync", "(L" + MR_RR + ";)V", false));
                m.instructions.add(new InsnNode(RETURN));
                cnRr.methods.add(m);
            }
            if (findMethod(cnRr, "oalgo$onSourceDiff", "(Ljava/util/Set;)V") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$onSourceDiff", "(Ljava/util/Set;)V", null, null);
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new VarInsnNode(ALOAD, 1));
                m.instructions.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "onSourceDiff", "(L" + MR_RR + ";Ljava/util/Set;)V", false));
                m.instructions.add(new InsnNode(RETURN));
                cnRr.methods.add(m);
            }
            if (findMethod(cnRr, "oalgo$flushDiskCacheSync", "()V") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$flushDiskCacheSync", "()V", null, null);
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "flushDiskCacheSync", "(L" + MR_RR + ";)V", false));
                m.instructions.add(new InsnNode(RETURN));
                cnRr.methods.add(m);
            }

            // Inject ensureLoaded(this, recipeManager) right before first `getfield resolvedCache` in resolve, resolveWithResult, resolveWithTrace
            String[][] lookupMethods = new String[][]{
                {"resolve", "(L" + ITEM_STACK + ";L" + RECIPE_MGR + ";)Ljava/util/Map;"},
                {"resolveWithResult", "(L" + ITEM_STACK + ";L" + RECIPE_MGR + ";)L" + MR_RES + ";"},
                {"resolveWithTrace", "(L" + ITEM_STACK + ";L" + RECIPE_MGR + ";)Ldev/marie/framework/classification/ClassificationTrace;"},
            };
            for (String[] pair : lookupMethods) {
                MethodNode m = requireMethod(cnRr, pair[0], pair[1]);
                if (!hasMethodCall(m, MR_HELPER, "ensureLoaded", "(L" + MR_RR + ";L" + RECIPE_MGR + ";)V")) {
                    AbstractInsnNode anchor = null;
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                                && MR_RR.equals(fi.owner) && "resolvedCache".equals(fi.name)) {
                            // Insert before preceding ALOAD 0
                            AbstractInsnNode prev = n.getPrevious();
                            while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                            if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                                anchor = prev;
                                break;
                            }
                        }
                    }
                    if (anchor == null) {
                        throw new IllegalStateException("Precondition failed: missing resolvedCache lookup in RuntimeResolver." + pair[0]);
                    }
                    InsnList hook = new InsnList();
                    hook.add(new VarInsnNode(ALOAD, 0));
                    hook.add(new VarInsnNode(ALOAD, 2));
                    hook.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "ensureLoaded",
                        "(L" + MR_RR + ";L" + RECIPE_MGR + ";)V", false));
                    m.instructions.insertBefore(anchor, hook);
                }
            }

            // Inject markDirtyAndScheduleSave(this) right after resolvedCache.put(...) + POP in resolveUncached(..., List)
            MethodNode mUncached = requireMethod(cnRr, "resolveUncached",
                "(L" + ITEM_STACK + ";L" + IDENTIFIER + ";L" + RECIPE_MGR + ";Ljava/util/List;)L" + MR_RES + ";");
            if (!hasMethodCall(mUncached, MR_HELPER, "markDirtyAndScheduleSave", "(L" + MR_RR + ";)V")) {
                boolean hooked = false;
                for (AbstractInsnNode n = mUncached.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && MR_LRU.equals(mi.owner) && "put".equals(mi.name)) {
                        AbstractInsnNode after = nextReal(mi.getNext());
                        if (after != null && after.getOpcode() == POP) {
                            InsnList hook = new InsnList();
                            hook.add(new VarInsnNode(ALOAD, 0));
                            hook.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "markDirtyAndScheduleSave",
                                "(L" + MR_RR + ";)V", false));
                            mUncached.instructions.insert(after, hook);
                            hooked = true;
                            break;
                        }
                    }
                }
                if (!hooked) {
                    throw new IllegalStateException("Precondition failed: missing resolvedCache.put in RuntimeResolver.resolveUncached");
                }
            }

            // Hook invalidateCache() -> onExplicitInvalidate()
            MethodNode mInval = requireMethod(cnRr, "invalidateCache", "()V");
            if (!hasMethodCall(mInval, MR_HELPER, "onExplicitInvalidate", "()V")) {
                for (AbstractInsnNode n = mInval.instructions.getLast(); n != null; n = n.getPrevious()) {
                    if (n.getOpcode() == RETURN) {
                        mInval.instructions.insertBefore(n, new MethodInsnNode(
                            INVOKESTATIC, MR_HELPER, "onExplicitInvalidate", "()V", false));
                        break;
                    }
                }
            }

            verifyAndWriteClass(pRr, cnRr);
        }

        return true;
    }

    private static ClassNode buildMarieResolverCacheHelper() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = MR_HELPER;
        cn.superName = OBJ;
        cn.interfaces.add("java/lang/Runnable");

        // Fields
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "MAGIC", "I", null, 0x4D524331));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "VERSION", "I", null, 1));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "SAVE_TASK", "L" + MR_HELPER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "IO_LOCK", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "SOURCE_VERSION", "Ljava/util/concurrent/atomic/AtomicLong;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "DIRTY", "Ljava/util/concurrent/atomic/AtomicBoolean;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "SAVE_SCHEDULED", "Ljava/util/concurrent/atomic/AtomicBoolean;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "loadedStateKey", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "loadedFingerprint", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "seededPeersVersion", "J", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "cachedItemRegSize", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "cachedItemRegDigest", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "cachedSyncKey", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "cachedSyncSnapshot", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "lastResolver", "L" + MR_RR + ";", null, null));

        // <init>()V
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKESPECIAL, OBJ, "<init>", "()V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // <clinit>()V
        {
            MethodNode m = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new TypeInsnNode(NEW, MR_HELPER));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, MR_HELPER, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "SAVE_TASK", "L" + MR_HELPER + ";"));
            il.add(new TypeInsnNode(NEW, OBJ));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "IO_LOCK", "Ljava/lang/Object;"));
            il.add(new TypeInsnNode(NEW, "java/util/concurrent/atomic/AtomicLong"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(LCONST_1));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/atomic/AtomicLong", "<init>", "(J)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "SOURCE_VERSION", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new TypeInsnNode(NEW, "java/util/concurrent/atomic/AtomicBoolean"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/atomic/AtomicBoolean", "<init>", "(Z)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "DIRTY", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new TypeInsnNode(NEW, "java/util/concurrent/atomic/AtomicBoolean"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/atomic/AtomicBoolean", "<init>", "(Z)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "SAVE_SCHEDULED", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new LdcInsnNode(-1L));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "seededPeersVersion", "J"));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedItemRegSize", "I"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public void run() -> debounced async save
        {
            MethodNode m = new MethodNode(ACC_PUBLIC, "run", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lSleepTryS = new LabelNode();
            LabelNode lSleepTryE = new LabelNode();
            LabelNode lSleepCatch = new LabelNode();
            LabelNode lAfterSleep = new LabelNode();
            LabelNode lDoFlush = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(lSleepTryS);
            il.add(new LdcInsnNode(600L));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
            il.add(lSleepTryE);
            il.add(new JumpInsnNode(GOTO, lAfterSleep));
            il.add(lSleepCatch);
            il.add(ffull(new Object[]{MR_HELPER}, "java/lang/InterruptedException"));
            il.add(new InsnNode(POP));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));

            il.add(lAfterSleep);
            il.add(ffull(new Object[]{MR_HELPER}));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "lastResolver", "L" + MR_RR + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lDoFlush));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SAVE_SCHEDULED", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
            il.add(new InsnNode(RETURN));

            il.add(lDoFlush);
            il.add(ffull(new Object[]{MR_HELPER, MR_RR}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "flushDiskCacheSync", "(L" + MR_RR + ";)V", false));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SAVE_SCHEDULED", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "DIRTY", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "get", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SAVE_SCHEDULED", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "compareAndSet", "(ZZ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SAVE_TASK", "L" + MR_HELPER + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/concurrent/CompletableFuture", "runAsync",
                "(Ljava/lang/Runnable;)Ljava/util/concurrent/CompletableFuture;", false));
            il.add(new InsnNode(POP));

            il.add(lDone);
            il.add(ffull(new Object[]{MR_HELPER, MR_RR}));
            il.add(new InsnNode(RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lSleepTryS, lSleepTryE, lSleepCatch, "java/lang/InterruptedException"));
            cn.methods.add(m);
        }

        // public static void bumpSourceVersion()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "bumpSourceVersion", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SOURCE_VERSION", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "incrementAndGet", "()J", false));
            il.add(new InsnNode(POP2));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedSyncKey", "Ljava/lang/String;"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedSyncSnapshot", "Ljava/util/Map;"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void onExplicitInvalidate()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "onExplicitInvalidate", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "loadedStateKey", "Ljava/lang/String;"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "loadedFingerprint", "Ljava/lang/String;"));
            il.add(new LdcInsnNode(-1L));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "seededPeersVersion", "J"));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "DIRTY", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // private static boolean floatMapsEqual(Map a, Map b)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "floatMapsEqual", "(Ljava/util/Map;Ljava/util/Map;)Z", null, null);
            InsnList il = m.instructions;
            LabelNode lNotSame = new LabelNode();
            LabelNode lNonNull = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lRetTrue = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lNotSame));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lNotSame);
            il.add(ffull(new Object[]{MAP, MAP}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPNE, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(ffull(new Object[]{MAP, MAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lRetTrue));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetFalse));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lRetTrue);
            il.add(ffull(new Object[]{MAP, MAP, ITER}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lRetFalse);
            il.add(ffull(new Object[]{MAP, MAP}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        // public static Set<Identifier> diffAndApplyMap(Map dst, Map src)
        // Returns null if maps are deeply identical; otherwise applies changes to dst (using ConcurrentHashMap inner copies),
        // bumps sourceVersion, and returns the Set<Identifier> of added/removed/modified keys.
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                "diffAndApplyMap", "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;", null, null);
            InsnList il = m.instructions;
            // 0: Map dst, 1: Map src, 2: HashSet changed, 3: Iterator, 4: Object/Map.Entry, 5: Object key, 6: Map val, 7: Map oldVal
            LabelNode lSrcOk = new LabelNode();
            LabelNode lRemLoop = new LabelNode();
            LabelNode lRemEnd = new LabelNode();
            LabelNode lAddLoop = new LabelNode();
            LabelNode lAddEnd = new LabelNode();
            LabelNode lNotEmpty = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lSrcOk));
            il.add(new MethodInsnNode(INVOKESTATIC, COL, "emptyMap", "()Ljava/util/Map;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lSrcOk);
            il.add(ffull(new Object[]{MAP, MAP}));

            il.add(new TypeInsnNode(NEW, HSET));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, HSET, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2));

            // 1) Remove keys in dst not in src (iterate snapshot of keySet)
            il.add(new TypeInsnNode(NEW, ALIST));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ALIST, "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lRemLoop);
            il.add(ffull(new Object[]{MAP, MAP, HSET, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lRemEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lRemLoop));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lRemLoop));

            // 2) Add / update keys from src
            il.add(lRemEnd);
            il.add(ffull(new Object[]{MAP, MAP, HSET, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lAddLoop);
            il.add(ffull(new Object[]{MAP, MAP, HSET, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lAddEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lAddLoop));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lAddLoop));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "floatMapsEqual", "(Ljava/util/Map;Ljava/util/Map;)Z", false));
            il.add(new JumpInsnNode(IFNE, lAddLoop));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(NEW, CHM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "(Ljava/util/Map;)V", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lAddLoop));

            il.add(lAddEnd);
            il.add(ffull(new Object[]{MAP, MAP, HSET, ITER}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lNotEmpty));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lNotEmpty);
            il.add(ffull(new Object[]{MAP, MAP, HSET, ITER}));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "bumpSourceVersion", "()V", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // public static Set<Identifier> applyFromScanner(Map ext, Map scanner, Map perItemValues)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                "applyFromScanner", "(Ljava/util/Map;Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;", null, null);
            InsnList il = m.instructions;
            // 0: ext, 1: scanner, 2: perItemValues, 3: HashMap filtered, 4: Iterator, 5: Entry, 6: Identifier, 7: ItemStack, 8: Map inner
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(new TypeInsnNode(NEW, HMAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, HMAP, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lLoop);
            il.add(ffull(new Object[]{MAP, MAP, MAP, HMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, IDENTIFIER));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lLoop));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lLoop));
            il.add(new TypeInsnNode(NEW, ITEM_STACK));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "getValue",
                "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/ItemLike"));
            il.add(new MethodInsnNode(INVOKESPECIAL, ITEM_STACK, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_SCAN, "hasValueTag", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lLoop));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lLoop));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(ffull(new Object[]{MAP, MAP, MAP, HMAP}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "diffAndApplyMap",
                "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Set;", false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // public static Map buildServerSyncSnapshot(Map ext, Map scanner)
        // Merges scanner + external + server-side pre-resolved DataComponents.FOOD items (when RecipeManager != null).
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                "buildServerSyncSnapshot", "(Ljava/util/Map;Ljava/util/Map;)Ljava/util/Map;", null, null);
            InsnList il = m.instructions;
            // 0: ext, 1: scanner, 2: RecipeManager rm, 3: String key, 4: Map cached, 5: HashMap out, 6: Iterator, ...
            LabelNode lRmTryS = new LabelNode();
            LabelNode lRmTryE = new LabelNode();
            LabelNode lRmCatch = new LabelNode();
            LabelNode lAfterRm = new LabelNode();
            LabelNode lBuild = new LabelNode();
            LabelNode lScanLoop = new LabelNode();
            LabelNode lScanEnd = new LabelNode();
            LabelNode lExtLoop = new LabelNode();
            LabelNode lExtEnd = new LabelNode();
            LabelNode lFoodTryS = new LabelNode();
            LabelNode lFoodTryE = new LabelNode();
            LabelNode lFoodCatch = new LabelNode();
            LabelNode lFoodAfter = new LabelNode();
            LabelNode lFoodLoop = new LabelNode();

            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lRmTryS);
            il.add(new MethodInsnNode(INVOKESTATIC, NR_FOOD, "getServerRecipeManager", "()L" + RECIPE_MGR + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(lRmTryE);
            il.add(new JumpInsnNode(GOTO, lAfterRm));
            il.add(lRmCatch);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR}, THROWABLE));
            il.add(new InsnNode(POP));

            il.add(lAfterRm);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR}));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SOURCE_VERSION", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "get", "()J", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(J)Ljava/lang/StringBuilder;", false));
            emitSbAppendChar(il, ':');
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "cachedSyncSnapshot", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lBuild));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "cachedSyncKey", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lBuild));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));

            il.add(lBuild);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP}));
            il.add(new TypeInsnNode(NEW, HMAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, HMAP, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 5));

            // Copy scanner entries first
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(lScanLoop);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lScanEnd));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lScanLoop));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lScanLoop));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(NEW, HMAP));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESPECIAL, HMAP, "<init>", "(Ljava/util/Map;)V", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lScanLoop));

            // Overlay authoritative external entries
            il.add(lScanEnd);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(lExtLoop);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lExtEnd));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lExtLoop));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(NEW, HMAP));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESPECIAL, HMAP, "<init>", "(Ljava/util/Map;)V", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lExtLoop));

            // Server-side pre-resolution of unclassified food items (when rm != null && MarieContext.isRegistered())
            il.add(lExtEnd);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP, ITER}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFoodAfter));
            il.add(lFoodTryS);
            il.add(new MethodInsnNode(INVOKESTATIC, MR_CTX, "isRegistered", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lFoodTryE));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_CTX, "get", "()L" + MR_CTX + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_CTX, "sourceItemFilter", "()Ljava/util/function/Predicate;", false));
            il.add(new VarInsnNode(ASTORE, 6)); // Predicate
            il.add(new MethodInsnNode(INVOKESTATIC, MR_RR, "getInstance", "()L" + MR_RR + ";", false));
            il.add(new VarInsnNode(ASTORE, 7)); // RuntimeResolver
            il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 8)); // Iterator<Item>
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 9)); // addedCount

            il.add(lFoodLoop);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP, "java/util/function/Predicate", MR_RR, ITER, INTEGER}));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new IntInsnNode(SIPUSH, 4096));
            il.add(new JumpInsnNode(IF_ICMPGE, lFoodTryE));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
            il.add(new IntInsnNode(SIPUSH, 16384));
            il.add(new JumpInsnNode(IF_ICMPGE, lFoodTryE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFoodTryE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ITEM));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/component/DataComponents", "FOOD",
                "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/component/DataComponentHolder", "get",
                "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/food/FoodProperties"));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new JumpInsnNode(IFNULL, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/food/FoodProperties", "nutrition", "()I", false));
            il.add(new JumpInsnNode(IFLE, lFoodLoop));
            il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "getKey", "(Ljava/lang/Object;)L" + IDENTIFIER + ";", true));
            il.add(new VarInsnNode(ASTORE, 13));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new JumpInsnNode(IFNULL, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKESTATIC, NR_FOOD, "getNutrientTagScores", "(L" + ITEM + ";)Ljava/util/Map;", false));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 14));
            LabelNode lTagEmpty = new LabelNode();
            il.add(new JumpInsnNode(IFNULL, lTagEmpty));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFoodLoop));
            il.add(lTagEmpty);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP, "java/util/function/Predicate", MR_RR, ITER, INTEGER,
                ITEM, ITEM_STACK, "net/minecraft/world/food/FoodProperties", IDENTIFIER, MAP}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "resolve", "(L" + ITEM_STACK + ";L" + RECIPE_MGR + ";)Ljava/util/Map;", false));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new JumpInsnNode(IFNULL, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lFoodLoop));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new TypeInsnNode(NEW, HMAP));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKESPECIAL, HMAP, "<init>", "(Ljava/util/Map;)V", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(GOTO, lFoodLoop));

            il.add(lFoodTryE);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP}));
            il.add(new JumpInsnNode(GOTO, lFoodAfter));
            il.add(lFoodCatch);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP}, THROWABLE));
            il.add(new InsnNode(POP));

            il.add(lFoodAfter);
            il.add(ffull(new Object[]{MAP, MAP, RECIPE_MGR, STR, MAP, HMAP}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, COL, "unmodifiableMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedSyncKey", "Ljava/lang/String;"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedSyncSnapshot", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lRmTryS, lRmTryE, lRmCatch, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lFoodTryS, lFoodTryE, lFoodCatch, THROWABLE));
            cn.methods.add(m);
        }

        // public static void seedNamespacePeers(RuntimeResolver rr, boolean force)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "seedNamespacePeers", "(L" + MR_RR + ";Z)V", null, null);
            InsnList il = m.instructions;
            // 0: rr, 1: force, 2-3: long ver, 4: ConcurrentHashMap peers, 5: Map[2] maps, 6: int idx, 7: Iterator, 8: Entry, 9: Identifier, 10: Map vals, 11: String ns, 12: RunningAverage
            LabelNode lDoSeed = new LabelNode();
            LabelNode lMapLoop = new LabelNode();
            LabelNode lMapEnd = new LabelNode();
            LabelNode lEntLoop = new LabelNode();
            LabelNode lEntNext = new LabelNode();
            LabelNode lHaveAvg = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SOURCE_VERSION", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "get", "()J", false));
            il.add(new VarInsnNode(LSTORE, 2));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFNE, lDoSeed));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "seededPeersVersion", "J"));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, lDoSeed));
            il.add(new InsnNode(RETURN));

            il.add(lDoSeed);
            il.add(ffull(new Object[]{MR_RR, INTEGER, LONG}));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "seededPeersVersion", "J"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$namespacePeers", "()Ljava/util/concurrent/ConcurrentHashMap;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(ICONST_2));
            il.add(new TypeInsnNode(ANEWARRAY, MAP));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_SRC, "oalgo$externalMap", "()Ljava/util/Map;", false));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_SRC, "oalgo$scannerMap", "()Ljava/util/Map;", false));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(lMapLoop);
            il.add(ffull(new Object[]{MR_RR, INTEGER, LONG, CHM, "[Ljava/util/Map;", INTEGER}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(ICONST_2));
            il.add(new JumpInsnNode(IF_ICMPGE, lMapEnd));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(lEntLoop);
            il.add(ffull(new Object[]{MR_RR, INTEGER, LONG, CHM, "[Ljava/util/Map;", INTEGER, ITER}));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEntNext));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, IDENTIFIER));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lEntLoop));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lEntLoop));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lEntLoop));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, MR_AVG));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new JumpInsnNode(IFNONNULL, lHaveAvg));
            il.add(new TypeInsnNode(NEW, MR_AVG));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, MR_AVG, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, MR_AVG));
            il.add(new VarInsnNode(ASTORE, 13));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new JumpInsnNode(IFNULL, lHaveAvg));
            il.add(new VarInsnNode(ALOAD, 13));
            il.add(new VarInsnNode(ASTORE, 12));
            il.add(lHaveAvg);
            il.add(ffull(new Object[]{MR_RR, INTEGER, LONG, CHM, "[Ljava/util/Map;", INTEGER, ITER, MAP_ENTRY, IDENTIFIER, MAP, STR, MR_AVG}));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_AVG, "add", "(Ljava/util/Map;)V", false));
            il.add(new JumpInsnNode(GOTO, lEntLoop));

            il.add(lEntNext);
            il.add(ffull(new Object[]{MR_RR, INTEGER, LONG, CHM, "[Ljava/util/Map;", INTEGER, ITER}));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lMapLoop));

            il.add(lMapEnd);
            il.add(ffull(new Object[]{MR_RR, INTEGER, LONG, CHM, "[Ljava/util/Map;", INTEGER}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void onUnchangedSync(RuntimeResolver rr)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "onUnchangedSync", "(L" + MR_RR + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "ensureLoaded", "(L" + MR_RR + ";L" + RECIPE_MGR + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "seedNamespacePeers", "(L" + MR_RR + ";Z)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void onSourceDiff(RuntimeResolver rr, Set changedKeys)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "onSourceDiff", "(L" + MR_RR + ";Ljava/util/Set;)V", null, null);
            InsnList il = m.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lAfterLoop = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$resolvedCache", "()L" + MR_LRU + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lAfterLoop));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lLoop);
            il.add(ffull(new Object[]{MR_RR, SET, MR_LRU, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lAfterLoop));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_LRU, "oalgo$remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lAfterLoop);
            il.add(ffull(new Object[]{MR_RR, SET, MR_LRU}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "seedNamespacePeers", "(L" + MR_RR + ";Z)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "ensureLoaded", "(L" + MR_RR + ";L" + RECIPE_MGR + ";)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // private static Path cacheDir()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "cacheDir", "()L" + PATH + ";", null, null);
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode();
            LabelNode lTryE = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lFallback = new LabelNode();
            il.add(lTryS);
            il.add(new FieldInsnNode(GETSTATIC, "net/neoforged/fml/loading/FMLPaths", "GAMEDIR",
                "Lnet/neoforged/fml/loading/FMLPaths;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/fml/loading/FMLPaths", "get", "()L" + PATH + ";", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFallback));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new LdcInsnNode(".oalgocraft-cache"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true));
            il.add(lTryE);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(ffull(new Object[]{}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(lFallback);
            il.add(ffull(new Object[]{}));
            il.add(new LdcInsnNode("oalgo.cache.dir"));
            il.add(new LdcInsnNode(".oalgocraft-cache"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "getProperty",
                "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, STR));
            il.add(new MethodInsnNode(INVOKESTATIC, PATH, "of", "(Ljava/lang/String;[Ljava/lang/String;)Ljava/nio/file/Path;", true));
            il.add(new InsnNode(ARETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // private static void updateSha(MessageDigest md, String s)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", null, null);
            InsnList il = m.instructions;
            LabelNode lNonNull = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new LdcInsnNode(""));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lNonNull);
            il.add(ffull(new Object[]{MD, STR}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, UTF8_CLS, "UTF_8", "Ljava/nio/charset/Charset;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "getBytes", "(Ljava/nio/charset/Charset;)[B", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "update", "([B)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "update", "(B)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // private static void hashNestedMap(MessageDigest md, String tag, Map<Identifier, Map<String, Float>> map)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "hashNestedMap",
                "(L" + MD + ";Ljava/lang/String;Ljava/util/Map;)V", null, null);
            InsnList il = m.instructions;
            // 0: md, 1: tag, 2: map, 3: ArrayList<String> lines, 4: Iterator, 5: Entry, 6: Map inner, 7: ArrayList<String> innerLines, 8: Iterator, 9: Entry, 10: StringBuilder
            LabelNode lOutLoop = new LabelNode();
            LabelNode lOutEnd = new LabelNode();
            LabelNode lInLoop = new LabelNode();
            LabelNode lInEnd = new LabelNode();
            LabelNode lWriteLoop = new LabelNode();
            LabelNode lWriteEnd = new LabelNode();
            LabelNode lFeedLoop = new LabelNode();
            LabelNode lFeedEnd = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFeedEnd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lFeedEnd));

            il.add(new TypeInsnNode(NEW, ALIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lOutLoop);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lOutEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lOutLoop));

            il.add(new TypeInsnNode(NEW, ALIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 8));

            il.add(lInLoop);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER, MAP_ENTRY, MAP, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lInEnd));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            emitSbAppendChar(il, '=');
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lInLoop));

            il.add(lInEnd);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER, MAP_ENTRY, MAP, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            emitSbAppendChar(il, '{');
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 11));
            il.add(lWriteLoop);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER, MAP_ENTRY, MAP, ALIST, ITER, TOP, SB, INTEGER}));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPGE, lWriteEnd));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, STR));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            emitSbAppendChar(il, ';');
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(GOTO, lWriteLoop));

            il.add(lWriteEnd);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER, MAP_ENTRY, MAP, ALIST, ITER, TOP, SB, INTEGER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lOutLoop));

            il.add(lOutEnd);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(lFeedLoop);
            il.add(ffull(new Object[]{MD, STR, MAP, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFeedEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, STR));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));
            il.add(new JumpInsnNode(GOTO, lFeedLoop));

            il.add(lFeedEnd);
            il.add(ffull(new Object[]{MD, STR, MAP}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // private static String itemRegistryDigest()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "itemRegistryDigest", "()Ljava/lang/String;", null, null);
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode();
            LabelNode lTryE = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lCompute = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lEndLoop = new LabelNode();
            LabelNode lFeed = new LabelNode();
            LabelNode lFeedEnd = new LabelNode();

            il.add(lTryS);
            il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/IdMap", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 0));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "cachedItemRegDigest", "Ljava/lang/String;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lCompute));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "cachedItemRegSize", "I"));
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new JumpInsnNode(IF_ICMPNE, lCompute));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lCompute);
            il.add(ffull(new Object[]{INTEGER, STR}));
            il.add(new TypeInsnNode(NEW, ALIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lLoop);
            il.add(ffull(new Object[]{INTEGER, STR, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEndLoop));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEndLoop);
            il.add(ffull(new Object[]{INTEGER, STR, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
            il.add(new LdcInsnNode("SHA-256"));
            il.add(new MethodInsnNode(INVOKESTATIC, MD, "getInstance", "(Ljava/lang/String;)L" + MD + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lFeed);
            il.add(ffull(new Object[]{INTEGER, STR, ALIST, ITER, MD}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lFeedEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, STR));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));
            il.add(new JumpInsnNode(GOTO, lFeed));

            il.add(lFeedEnd);
            il.add(ffull(new Object[]{INTEGER, STR, ALIST, ITER, MD}));
            il.add(new MethodInsnNode(INVOKESTATIC, HEXFMT, "of", "()L" + HEXFMT + ";", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "digest", "()[B", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HEXFMT, "formatHex", "([B)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedItemRegSize", "I"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "cachedItemRegDigest", "Ljava/lang/String;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(lTryE);
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(new LdcInsnNode("no_reg"));
            il.add(new InsnNode(ARETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // public static String computeFingerprint(boolean hasRecipeManager)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "computeFingerprint", "(Z)Ljava/lang/String;", null, null);
            InsnList il = m.instructions;
            LabelNode lTryS = new LabelNode();
            LabelNode lTryE = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lNoCtx = new LabelNode();
            LabelNode lVkLoop = new LabelNode();
            LabelNode lVkEnd = new LabelNode();
            il.add(lTryS);
            il.add(new LdcInsnNode("SHA-256"));
            il.add(new MethodInsnNode(INVOKESTATIC, MD, "getInstance", "(Ljava/lang/String;)L" + MD + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("marielib_rr_v1"));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 0));
            LabelNode lRmFalse = new LabelNode();
            LabelNode lRmDone = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, lRmFalse));
            il.add(new LdcInsnNode("rm=1"));
            il.add(new JumpInsnNode(GOTO, lRmDone));
            il.add(lRmFalse);
            il.add(ffull(new Object[]{INTEGER, MD}, MD));
            il.add(new LdcInsnNode("rm=0"));
            il.add(lRmDone);
            il.add(ffull(new Object[]{INTEGER, MD}, MD, STR));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "itemRegistryDigest", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));

            il.add(new MethodInsnNode(INVOKESTATIC, MR_CTX, "isRegistered", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNoCtx));
            il.add(new TypeInsnNode(NEW, ALIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_CTX, "get", "()L" + MR_CTX + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_CTX, "valueKeys", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lVkLoop);
            il.add(ffull(new Object[]{INTEGER, MD, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lVkEnd));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, STR));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));
            il.add(new JumpInsnNode(GOTO, lVkLoop));

            il.add(lVkEnd);
            il.add(ffull(new Object[]{INTEGER, MD, ALIST, ITER}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_MATH, "scannerConfidenceSpreadThreshold", "()F", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "floatToIntBits", "(F)I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "updateSha", "(L" + MD + ";Ljava/lang/String;)V", false));

            il.add(lNoCtx);
            il.add(ffull(new Object[]{INTEGER, MD}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("ext"));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_SRC, "oalgo$externalMap", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "hashNestedMap",
                "(L" + MD + ";Ljava/lang/String;Ljava/util/Map;)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("scan"));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_SRC, "oalgo$scannerMap", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "hashNestedMap",
                "(L" + MD + ";Ljava/lang/String;Ljava/util/Map;)V", false));

            il.add(new MethodInsnNode(INVOKESTATIC, HEXFMT, "of", "()L" + HEXFMT + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "digest", "()[B", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HEXFMT, "formatHex", "([B)Ljava/lang/String;", false));
            il.add(lTryE);
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{INTEGER}, THROWABLE));
            il.add(new InsnNode(POP));
            il.add(new LdcInsnNode("0000000000000000"));
            il.add(new InsnNode(ARETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        // Binary helpers: writeFloatMap, readFloatMap, writeStringMap, readStringMap, writeStringList, readStringList
        emitWriteFloatMap(cn);
        emitReadFloatMap(cn);
        emitWriteStringMap(cn);
        emitReadStringMap(cn);
        emitWriteStringList(cn);
        emitReadStringList(cn);

        // private static Path cacheFileFor(String fp)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "cacheFileFor", "(Ljava/lang/String;)L" + PATH + ";", null, null);
            InsnList il = m.instructions;
            LabelNode lSub = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "length", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new JumpInsnNode(IF_ICMPLE, lSub));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "substring", "(II)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(lSub);
            il.add(ffull(new Object[]{STR}));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "cacheDir", "()L" + PATH + ";", false));
            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            emitSbAppendStr(il, "marielib_runtime_resolver_");
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            emitSbAppendStr(il, ".bin");
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // public static void ensureLoaded(RuntimeResolver rr, RecipeManager rm)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "ensureLoaded",
                "(L" + MR_RR + ";L" + RECIPE_MGR + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lRm0 = new LabelNode();
            LabelNode lRmDone = new LabelNode();
            LabelNode lLoad = new LabelNode();
            LabelNode lTryS = new LabelNode();
            LabelNode lTryE = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lSyncExit = new LabelNode();
            // 0: rr, 1: rm, 2: boolean hasRm, 3: String stateKey, 4: String fp
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "lastResolver", "L" + MR_RR + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRm0));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lRmDone));
            il.add(lRm0);
            il.add(ffull(new Object[]{MR_RR, RECIPE_MGR}));
            il.add(new InsnNode(ICONST_0));
            il.add(lRmDone);
            il.add(ffull(new Object[]{MR_RR, RECIPE_MGR}, INTEGER));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(new TypeInsnNode(NEW, SB));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SOURCE_VERSION", "Ljava/util/concurrent/atomic/AtomicLong;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "get", "()J", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(J)Ljava/lang/StringBuilder;", false));
            emitSbAppendChar(il, ':');
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Z)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "loadedStateKey", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoad));
            il.add(new InsnNode(RETURN));

            il.add(lLoad);
            il.add(ffull(new Object[]{MR_RR, RECIPE_MGR, INTEGER, STR}));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "IO_LOCK", "Ljava/lang/Object;"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTryS);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "loadedStateKey", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lSyncExit));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "computeFingerprint", "(Z)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "loadedStateKey", "Ljava/lang/String;"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "loadedFingerprint", "Ljava/lang/String;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "seedNamespacePeers", "(L" + MR_RR + ";Z)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "loadFromDisk", "(L" + MR_RR + ";Ljava/lang/String;)V", false));

            il.add(lSyncExit);
            il.add(ffull(new Object[]{MR_RR, RECIPE_MGR, INTEGER, STR, TOP, OBJ}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryE);
            il.add(new InsnNode(RETURN));

            il.add(lCatch);
            il.add(ffull(new Object[]{MR_RR, RECIPE_MGR, INTEGER, STR, TOP, OBJ}, THROWABLE));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
            cn.methods.add(m);
        }

        // public static void markDirtyAndScheduleSave(RuntimeResolver rr)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "markDirtyAndScheduleSave", "(L" + MR_RR + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "lastResolver", "L" + MR_RR + ";"));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "DIRTY", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SAVE_SCHEDULED", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "compareAndSet", "(ZZ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "SAVE_TASK", "L" + MR_HELPER + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/concurrent/CompletableFuture", "runAsync",
                "(Ljava/lang/Runnable;)Ljava/util/concurrent/CompletableFuture;", false));
            il.add(new InsnNode(POP));
            il.add(lDone);
            il.add(ffull(new Object[]{MR_RR}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void flushDiskCacheSync(RuntimeResolver rr)
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "flushDiskCacheSync", "(L" + MR_RR + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lProceed = new LabelNode();
            LabelNode lHaveFp = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lProceed));
            il.add(new InsnNode(RETURN));
            il.add(lProceed);
            il.add(ffull(new Object[]{MR_RR}));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "DIRTY", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "compareAndSet", "(ZZ)Z", false));
            LabelNode lDoSave = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lDoSave));
            il.add(new InsnNode(RETURN));
            il.add(lDoSave);
            il.add(ffull(new Object[]{MR_RR}));
            il.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "loadedFingerprint", "Ljava/lang/String;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lHaveFp));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "computeFingerprint", "(Z)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTSTATIC, MR_HELPER, "loadedFingerprint", "Ljava/lang/String;"));
            il.add(lHaveFp);
            il.add(ffull(new Object[]{MR_RR, STR}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "saveToDisk", "(L" + MR_RR + ";Ljava/lang/String;)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void loadFromDisk(RuntimeResolver rr, String fp)
        emitMarieLoadFromDisk(cn);

        // public static void saveToDisk(RuntimeResolver rr, String fp)
        emitMarieSaveToDisk(cn);

        // private static void pruneOldCacheFiles(Path dir, Path keep)
        emitMariePruneOldCacheFiles(cn);

        return cn;
    }

    private static void emitWriteFloatMap(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "writeFloatMap",
            "(Ljava/io/DataOutputStream;Ljava/util/Map;)V", null, new String[]{"java/io/IOException"});
        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lNonNull));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(RETURN));
        il.add(lNonNull);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP}));
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "keySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 5));
        LabelNode lZero = new LabelNode();
        LabelNode lWr = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, lZero));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new JumpInsnNode(GOTO, lWr));
        il.add(lZero);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER, STR, "java/lang/Float"}, "java/io/DataOutputStream"));
        il.add(new InsnNode(FCONST_0));
        il.add(lWr);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER, STR, "java/lang/Float"}, "java/io/DataOutputStream", FLOAT));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeFloat", "(F)V", false));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER}));
        il.add(new InsnNode(RETURN));
        cn.methods.add(m);
    }

    private static void emitReadFloatMap(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "readFloatMap",
            "(Ljava/io/DataInputStream;)Ljava/util/Map;", null, new String[]{"java/io/IOException"});
        InsnList il = m.instructions;
        LabelNode lValid = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFGT, lValid));
        il.add(new MethodInsnNode(INVOKESTATIC, MAP, "of", "()Ljava/util/Map;", true));
        il.add(new InsnNode(ARETURN));
        il.add(lValid);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER}));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new IntInsnNode(SIPUSH, 1024));
        LabelNode lCapOk = new LabelNode();
        il.add(new JumpInsnNode(IF_ICMPLE, lCapOk));
        il.add(new TypeInsnNode(NEW, "java/io/IOException"));
        il.add(new InsnNode(DUP));
        il.add(new LdcInsnNode("Corrupt float map size"));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/IOException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));
        il.add(lCapOk);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER}));
        il.add(new TypeInsnNode(NEW, LHMAP));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, LHMAP, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER, LHMAP, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readFloat", "()F", false));
        il.add(new VarInsnNode(FSTORE, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(FLOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER, LHMAP, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(m);
    }

    private static void emitWriteStringMap(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "writeStringMap",
            "(Ljava/io/DataOutputStream;Ljava/util/Map;)V", null, new String[]{"java/io/IOException"});
        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lNonNull));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(RETURN));
        il.add(lNonNull);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP}));
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "keySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 5));
        LabelNode lEmpty = new LabelNode();
        LabelNode lWr = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(GOTO, lWr));
        il.add(lEmpty);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER, STR, STR}, "java/io/DataOutputStream"));
        il.add(new LdcInsnNode(""));
        il.add(lWr);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER, STR, STR}, "java/io/DataOutputStream", STR));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", MAP, ALIST, INTEGER}));
        il.add(new InsnNode(RETURN));
        cn.methods.add(m);
    }

    private static void emitReadStringMap(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "readStringMap",
            "(Ljava/io/DataInputStream;)Ljava/util/Map;", null, new String[]{"java/io/IOException"});
        InsnList il = m.instructions;
        LabelNode lValid = new LabelNode();
        LabelNode lCapOk = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFGT, lValid));
        il.add(new MethodInsnNode(INVOKESTATIC, MAP, "of", "()Ljava/util/Map;", true));
        il.add(new InsnNode(ARETURN));
        il.add(lValid);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER}));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new IntInsnNode(SIPUSH, 1024));
        il.add(new JumpInsnNode(IF_ICMPLE, lCapOk));
        il.add(new TypeInsnNode(NEW, "java/io/IOException"));
        il.add(new InsnNode(DUP));
        il.add(new LdcInsnNode("Corrupt string map size"));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/IOException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));
        il.add(lCapOk);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER}));
        il.add(new TypeInsnNode(NEW, LHMAP));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, LHMAP, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER, LHMAP, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER, LHMAP, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(m);
    }

    private static void emitWriteStringList(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "writeStringList",
            "(Ljava/io/DataOutputStream;Ljava/util/List;)V", null, new String[]{"java/io/IOException"});
        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lNonNull));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(RETURN));
        il.add(lNonNull);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", LIST}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(lLoop);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", LIST, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, STR));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        LabelNode lEmpty = new LabelNode();
        LabelNode lWr = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(GOTO, lWr));
        il.add(lEmpty);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", LIST, INTEGER, STR}, "java/io/DataOutputStream"));
        il.add(new LdcInsnNode(""));
        il.add(lWr);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", LIST, INTEGER, STR}, "java/io/DataOutputStream", STR));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        il.add(ffull(new Object[]{"java/io/DataOutputStream", LIST, INTEGER}));
        il.add(new InsnNode(RETURN));
        cn.methods.add(m);
    }

    private static void emitReadStringList(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "readStringList",
            "(Ljava/io/DataInputStream;)Ljava/util/List;", null, new String[]{"java/io/IOException"});
        InsnList il = m.instructions;
        LabelNode lValid = new LabelNode();
        LabelNode lCapOk = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFGT, lValid));
        il.add(new MethodInsnNode(INVOKESTATIC, LIST, "of", "()Ljava/util/List;", true));
        il.add(new InsnNode(ARETURN));
        il.add(lValid);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER}));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new IntInsnNode(SIPUSH, 1024));
        il.add(new JumpInsnNode(IF_ICMPLE, lCapOk));
        il.add(new TypeInsnNode(NEW, "java/io/IOException"));
        il.add(new InsnNode(DUP));
        il.add(new LdcInsnNode("Corrupt string list size"));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/IOException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));
        il.add(lCapOk);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER}));
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER, ALIST, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        il.add(ffull(new Object[]{"java/io/DataInputStream", INTEGER, ALIST, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(m);
    }

    private static void emitMarieLoadFromDisk(ClassNode cn) {
        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "loadFromDisk",
            "(L" + MR_RR + ";Ljava/lang/String;)V", null, null);
        InsnList il = m.instructions;
        // 0: rr, 1: fp, 2: Path file, 3: DataInputStream dis, 4: RuntimeCascadeStage[] stages,
        // 5: int count, 6: BoundedLRU lru, 7: ConcurrentHashMap peers, 8: int i,
        // 9: Identifier id, 10: Map values, 11: Map rawScores, 12: List tokens, 13: Map tokenWeights,
        // 14: Map rejected, 15: float conf, 16: RuntimeCascadeStage stage, 17: String reason, 18: ResolutionResult res
        LabelNode lExists = new LabelNode();
        LabelNode lOuterTryS = new LabelNode();
        LabelNode lOuterTryE = new LabelNode();
        LabelNode lOuterCatch = new LabelNode();
        LabelNode lInnerTryS = new LabelNode();
        LabelNode lInnerTryE = new LabelNode();
        LabelNode lInnerFin = new LabelNode();
        LabelNode lCloseOk = new LabelNode();
        LabelNode lCloseErr = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lNoReason = new LabelNode();
        LabelNode lHaveReason = new LabelNode();
        LabelNode lHaveAvg = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "cacheFileFor", "(Ljava/lang/String;)L" + PATH + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/LinkOption"));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "isRegularFile",
            "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
        il.add(new JumpInsnNode(IFNE, lExists));
        il.add(new InsnNode(RETURN));

        il.add(lExists);
        il.add(ffull(new Object[]{MR_RR, STR, PATH}));
        il.add(lOuterTryS);
        il.add(new TypeInsnNode(NEW, "java/io/DataInputStream"));
        il.add(new InsnNode(DUP));
        il.add(new TypeInsnNode(NEW, "java/io/BufferedInputStream"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/OpenOption"));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "newInputStream",
            "(Ljava/nio/file/Path;[Ljava/nio/file/OpenOption;)Ljava/io/InputStream;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/BufferedInputStream", "<init>", "(Ljava/io/InputStream;)V", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/DataInputStream", "<init>", "(Ljava/io/InputStream;)V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(lInnerTryS);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new LdcInsnNode(0x4D524331));
        il.add(new JumpInsnNode(IF_ICMPNE, lCloseOk));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lCloseOk));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCloseOk));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLT, lCloseOk));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new JumpInsnNode(IF_ICMPGT, lCloseOk));

        il.add(new MethodInsnNode(INVOKESTATIC, MR_STAGE, "values", "()[L" + MR_STAGE + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$resolvedCache", "()L" + MR_LRU + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$namespacePeers", "()Ljava/util/concurrent/ConcurrentHashMap;", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));

        il.add(lLoop);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lCloseOk));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, IDENTIFIER, "tryParse", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "readFloatMap", "(Ljava/io/DataInputStream;)Ljava/util/Map;", false));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "readFloatMap", "(Ljava/io/DataInputStream;)Ljava/util/Map;", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "readStringList", "(Ljava/io/DataInputStream;)Ljava/util/List;", false));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "readFloatMap", "(Ljava/io/DataInputStream;)Ljava/util/Map;", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "readStringMap", "(Ljava/io/DataInputStream;)Ljava/util/Map;", false));
        il.add(new VarInsnNode(ASTORE, 14));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readFloat", "()F", false));
        il.add(new VarInsnNode(FSTORE, 15));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readInt", "()I", false));
        il.add(new VarInsnNode(ISTORE, 19));
        // bounds check stage ordinal
        il.add(new VarInsnNode(ILOAD, 19));
        LabelNode lBadOrd = new LabelNode();
        LabelNode lStageOk = new LabelNode();
        il.add(new JumpInsnNode(IFLT, lBadOrd));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, lBadOrd));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 19));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(new JumpInsnNode(GOTO, lStageOk));
        il.add(lBadOrd);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER,
            IDENTIFIER, MAP, MAP, LIST, MAP, MAP, FLOAT}));
        il.add(new FieldInsnNode(GETSTATIC, MR_STAGE, "HARD_FALLBACK", "L" + MR_STAGE + ";"));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(lStageOk);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER,
            IDENTIFIER, MAP, MAP, LIST, MAP, MAP, FLOAT, MR_STAGE}));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readBoolean", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNoReason));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "readUTF", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 17));
        il.add(new JumpInsnNode(GOTO, lHaveReason));
        il.add(lNoReason);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER,
            IDENTIFIER, MAP, MAP, LIST, MAP, MAP, FLOAT, MR_STAGE}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 17));

        il.add(lHaveReason);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER,
            IDENTIFIER, MAP, MAP, LIST, MAP, MAP, FLOAT, MR_STAGE, STR}));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new JumpInsnNode(IFNULL, lNext));
        // Only insert if not already present in memory
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_LRU, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(IFNONNULL, lNext));

        il.add(new TypeInsnNode(NEW, MR_RES));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(FLOAD, 15));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new MethodInsnNode(INVOKESPECIAL, MR_RES, "<init>",
            "(Ljava/util/Map;Ljava/util/Map;Ljava/util/List;Ljava/util/Map;Ljava/util/Map;ZFL" + MR_STAGE + ";Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ASTORE, 18));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_LRU, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));

        // Update namespacePeers if non-empty and not HARD_FALLBACK / NAMESPACE_PEER
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lNext));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETSTATIC, MR_STAGE, "HARD_FALLBACK", "L" + MR_STAGE + ";"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETSTATIC, MR_STAGE, "NAMESPACE_PEER", "L" + MR_STAGE + ";"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 19));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, MR_AVG));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new JumpInsnNode(IFNONNULL, lHaveAvg));
        il.add(new TypeInsnNode(NEW, MR_AVG));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, MR_AVG, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, MR_AVG));
        il.add(new VarInsnNode(ASTORE, 21));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new JumpInsnNode(IFNULL, lHaveAvg));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new VarInsnNode(ASTORE, 20));
        il.add(lHaveAvg);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER,
            IDENTIFIER, MAP, MAP, LIST, MAP, MAP, FLOAT, MR_STAGE, STR, MR_RES, STR, MR_AVG}));
        il.add(new VarInsnNode(ALOAD, 20));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_AVG, "add", "(Ljava/util/Map;)V", false));

        il.add(lNext);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream", "[L" + MR_STAGE + ";", INTEGER, MR_LRU, CHM, INTEGER}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lCloseOk);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream"}));
        il.add(lInnerTryE);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "close", "()V", false));
        il.add(lOuterTryE);
        il.add(new InsnNode(RETURN));

        il.add(lInnerFin);
        il.add(ffull(new Object[]{MR_RR, STR, PATH, "java/io/DataInputStream"}, THROWABLE));
        il.add(new VarInsnNode(ASTORE, 22));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataInputStream", "close", "()V", false));
        il.add(new VarInsnNode(ALOAD, 22));
        il.add(new InsnNode(ATHROW));

        il.add(lOuterCatch);
        il.add(ffull(new Object[]{MR_RR, STR, PATH}, THROWABLE));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lInnerTryS, lInnerTryE, lInnerFin, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lOuterTryS, lOuterTryE, lOuterCatch, THROWABLE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lInnerFin, lOuterCatch, lOuterCatch, THROWABLE));
        cn.methods.add(m);
    }

    private static void emitMarieSaveToDisk(ClassNode cn) {
        // public static void saveToDisk(RuntimeResolver rr, String fp) -> synchronized on IO_LOCK
        {
            MethodNode syncM = new MethodNode(ACC_PUBLIC | ACC_STATIC, "saveToDisk",
                "(L" + MR_RR + ";Ljava/lang/String;)V", null, null);
            InsnList sil = syncM.instructions;
            LabelNode lSyncTryS = new LabelNode();
            LabelNode lSyncTryE = new LabelNode();
            LabelNode lSyncCatch = new LabelNode();
            LabelNode lSyncCatchE = new LabelNode();
            sil.add(new FieldInsnNode(GETSTATIC, MR_HELPER, "IO_LOCK", "Ljava/lang/Object;"));
            sil.add(new InsnNode(DUP));
            sil.add(new VarInsnNode(ASTORE, 2));
            sil.add(new InsnNode(MONITORENTER));
            sil.add(lSyncTryS);
            sil.add(new VarInsnNode(ALOAD, 0));
            sil.add(new VarInsnNode(ALOAD, 1));
            sil.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "saveToDiskLocked",
                "(L" + MR_RR + ";Ljava/lang/String;)V", false));
            sil.add(new VarInsnNode(ALOAD, 2));
            sil.add(new InsnNode(MONITOREXIT));
            sil.add(lSyncTryE);
            sil.add(new InsnNode(RETURN));
            sil.add(lSyncCatch);
            sil.add(ffull(new Object[]{MR_RR, STR, OBJ}, THROWABLE));
            sil.add(new VarInsnNode(ASTORE, 3));
            sil.add(new VarInsnNode(ALOAD, 2));
            sil.add(new InsnNode(MONITOREXIT));
            sil.add(lSyncCatchE);
            sil.add(new VarInsnNode(ALOAD, 3));
            sil.add(new InsnNode(ATHROW));
            syncM.tryCatchBlocks.add(new TryCatchBlockNode(lSyncTryS, lSyncTryE, lSyncCatch, null));
            syncM.tryCatchBlocks.add(new TryCatchBlockNode(lSyncCatch, lSyncCatchE, lSyncCatch, null));
            cn.methods.add(syncM);
        }

        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "saveToDiskLocked",
            "(L" + MR_RR + ";Ljava/lang/String;)V", null, null);
        InsnList il = m.instructions;
        // 0: rr, 1: fp, 2: Map snapshot, 3: ArrayList<Identifier> keys, 4: Path file, 5: Path dir,
        // 6: Path tmp, 7: DataOutputStream dos, 8: int i, 9: Identifier id, 10: ResolutionResult res, 11: String reason
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDosTryS = new LabelNode();
        LabelNode lDosTryE = new LabelNode();
        LabelNode lDosFin = new LabelNode();
        LabelNode lMoveTryS = new LabelNode();
        LabelNode lMoveTryE = new LabelNode();
        LabelNode lMoveCatch = new LabelNode();
        LabelNode lAfterMove = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lNoReason = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RR, "oalgo$resolvedCache", "()L" + MR_LRU + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_LRU, "oalgo$snapshot", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lNonEmpty));
        il.add(new InsnNode(RETURN));

        il.add(lNonEmpty);
        il.add(ffull(new Object[]{MR_RR, STR, MAP}));
        il.add(lTryS);
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "keySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(ASTORE, 3));
        // Identifier implements Comparable<Identifier>, so Collections.sort(keys) is deterministic!
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "cacheFileFor", "(Ljava/lang/String;)L" + PATH + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "getParent", "()Ljava/nio/file/Path;", true));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/attribute/FileAttribute"));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "createDirectories",
            "(Ljava/nio/file/Path;[Ljava/nio/file/attribute/FileAttribute;)Ljava/nio/file/Path;", false));
        il.add(new InsnNode(POP));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new TypeInsnNode(NEW, SB));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "getFileName", "()Ljava/nio/file/Path;", true));
        il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        emitSbAppendStr(il, ".tmp");
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "resolve", "(Ljava/lang/String;)Ljava/nio/file/Path;", true));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(new TypeInsnNode(NEW, "java/io/DataOutputStream"));
        il.add(new InsnNode(DUP));
        il.add(new TypeInsnNode(NEW, "java/io/BufferedOutputStream"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/OpenOption"));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "newOutputStream",
            "(Ljava/nio/file/Path;[Ljava/nio/file/OpenOption;)Ljava/io/OutputStream;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/BufferedOutputStream", "<init>", "(Ljava/io/OutputStream;)V", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/io/DataOutputStream", "<init>", "(Ljava/io/OutputStream;)V", false));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(lDosTryS);
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new LdcInsnNode(0x4D524331));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));

        il.add(lLoop);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream", INTEGER}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lDosTryE));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, IDENTIFIER));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MR_RES));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new JumpInsnNode(IFNULL, lNext));

        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, IDENTIFIER, "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "values", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "writeFloatMap", "(Ljava/io/DataOutputStream;Ljava/util/Map;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "rawScores", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "writeFloatMap", "(Ljava/io/DataOutputStream;Ljava/util/Map;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "tokens", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "writeStringList", "(Ljava/io/DataOutputStream;Ljava/util/List;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "tokenWeights", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "writeFloatMap", "(Ljava/io/DataOutputStream;Ljava/util/Map;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "rejectedSignals", "()Ljava/util/Map;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "writeStringMap", "(Ljava/io/DataOutputStream;Ljava/util/Map;)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "confidence", "()F", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeFloat", "(F)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "stage", "()L" + MR_STAGE + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_STAGE, "ordinal", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeInt", "(I)V", false));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MR_RES, "debugReason", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, lNoReason));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeBoolean", "(Z)V", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeUTF", "(Ljava/lang/String;)V", false));
        il.add(new JumpInsnNode(GOTO, lNext));
        il.add(lNoReason);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream", INTEGER, IDENTIFIER, MR_RES, STR}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "writeBoolean", "(Z)V", false));

        il.add(lNext);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream", INTEGER}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDosTryE);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream", INTEGER}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "close", "()V", false));

        // Atomic move tmp -> file (fallback non-atomic REPLACE_EXISTING)
        il.add(lMoveTryS);
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/CopyOption"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(GETSTATIC, "java/nio/file/StandardCopyOption", "REPLACE_EXISTING", "Ljava/nio/file/StandardCopyOption;"));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(GETSTATIC, "java/nio/file/StandardCopyOption", "ATOMIC_MOVE", "Ljava/nio/file/StandardCopyOption;"));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "move",
            "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;", false));
        il.add(new InsnNode(POP));
        il.add(lMoveTryE);
        il.add(new JumpInsnNode(GOTO, lAfterMove));

        il.add(lMoveCatch);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream", INTEGER}, THROWABLE));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_1));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/CopyOption"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(GETSTATIC, "java/nio/file/StandardCopyOption", "REPLACE_EXISTING", "Ljava/nio/file/StandardCopyOption;"));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "move",
            "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;", false));
        il.add(new InsnNode(POP));

        il.add(lAfterMove);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream", INTEGER}));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, MR_HELPER, "pruneOldCacheFiles", "(L" + PATH + ";L" + PATH + ";)V", false));
        il.add(lTryE);
        il.add(new InsnNode(RETURN));

        il.add(lDosFin);
        il.add(ffull(new Object[]{MR_RR, STR, MAP, ALIST, PATH, PATH, PATH, "java/io/DataOutputStream"}, THROWABLE));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/DataOutputStream", "close", "()V", false));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ATHROW));

        il.add(lCatch);
        il.add(ffull(new Object[]{MR_RR, STR, MAP}, THROWABLE));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lDosTryS, lDosTryE, lDosFin, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lMoveTryS, lMoveTryE, lMoveCatch, THROWABLE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lDosFin, lCatch, lCatch, THROWABLE));
        cn.methods.add(m);
    }

    private static void emitMariePruneOldCacheFiles(ClassNode cn) {
        // Keep newest 4 marielib_runtime_resolver_*.bin files in dir (always keeping `keep`)
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "pruneOldCacheFiles",
            "(L" + PATH + ";L" + PATH + ";)V", null, null);
        InsnList il = m.instructions;
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDirTryS = new LabelNode();
        LabelNode lDirTryE = new LabelNode();
        LabelNode lDirFin = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEndLoop = new LabelNode();
        LabelNode lDelLoop = new LabelNode();
        // 0: dir, 1: keep, 2: ArrayList<Path> files, 3: DirectoryStream ds, 4: Iterator, 5: Path p, 6: String name
        il.add(lTryS);
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode("marielib_runtime_resolver_*.bin"));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "newDirectoryStream",
            "(Ljava/nio/file/Path;Ljava/lang/String;)Ljava/nio/file/DirectoryStream;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lDirTryS);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/nio/file/DirectoryStream", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(lLoop);
        il.add(ffull(new Object[]{PATH, PATH, ALIST, "java/nio/file/DirectoryStream", ITER}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEndLoop));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, PATH));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "equals", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFNE, lLoop));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEndLoop);
        il.add(ffull(new Object[]{PATH, PATH, ALIST, "java/nio/file/DirectoryStream", ITER}));
        il.add(lDirTryE);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/nio/file/DirectoryStream", "close", "()V", true));

        // If > 3 other files (4 total including keep), delete oldest by name/mtime
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new InsnNode(ICONST_3));
        il.add(new JumpInsnNode(IF_ICMPLE, lTryE));
        // Find oldest iteratively while size > 3
        il.add(lDelLoop);
        il.add(ffull(new Object[]{PATH, PATH, ALIST}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new InsnNode(ICONST_3));
        il.add(new JumpInsnNode(IF_ICMPLE, lTryE));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4)); // oldestIdx
        il.add(new LdcInsnNode(Long.MAX_VALUE));
        il.add(new VarInsnNode(LSTORE, 5)); // oldestMs (slots 5,6)
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 7)); // i
        LabelNode lFind = new LabelNode();
        LabelNode lFindEnd = new LabelNode();
        LabelNode lNextFind = new LabelNode();
        il.add(lFind);
        il.add(ffull(new Object[]{PATH, PATH, ALIST, TOP, INTEGER, LONG, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lFindEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, PATH));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/LinkOption"));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "getLastModifiedTime",
            "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Ljava/nio/file/attribute/FileTime;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/file/attribute/FileTime", "toMillis", "()J", false));
        il.add(new VarInsnNode(LSTORE, 8)); // slots 8,9
        il.add(new VarInsnNode(LLOAD, 8));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFGE, lNextFind));
        il.add(new VarInsnNode(LLOAD, 8));
        il.add(new VarInsnNode(LSTORE, 5));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(lNextFind);
        il.add(ffull(new Object[]{PATH, PATH, ALIST, TOP, INTEGER, LONG, INTEGER}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lFind));
        il.add(lFindEnd);
        il.add(ffull(new Object[]{PATH, PATH, ALIST, TOP, INTEGER, LONG, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "remove", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, PATH));
        il.add(new MethodInsnNode(INVOKESTATIC, FILES, "deleteIfExists", "(Ljava/nio/file/Path;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lDelLoop));

        il.add(lTryE);
        il.add(ffull(new Object[]{PATH, PATH, ALIST}));
        il.add(new InsnNode(RETURN));

        il.add(lDirFin);
        il.add(ffull(new Object[]{PATH, PATH, ALIST, "java/nio/file/DirectoryStream"}, THROWABLE));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/nio/file/DirectoryStream", "close", "()V", true));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new InsnNode(ATHROW));

        il.add(lCatch);
        il.add(ffull(new Object[]{PATH, PATH}, THROWABLE));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(lDirTryS, lDirTryE, lDirFin, null));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, THROWABLE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lDirFin, lCatch, lCatch, THROWABLE));
        cn.methods.add(m);
    }

    // ==================== 3. POINTBLANK ====================

    private static boolean patchPointBlank(Path dir, boolean apply) throws IOException {
        Path pTag = dir.resolve(PB_TAG_ING + ".class");
        Path pRec = dir.resolve(PB_RECIPE + ".class");
        Path pCeh = dir.resolve(PB_CEH + ".class");

        ClassNode cnTag = readClass(pTag);
        ClassNode cnRec = readClass(pRec);
        ClassNode cnCeh = readClass(pCeh);

        boolean tagDone = findMethod(cnTag, "oalgo$getTagKey", "()Lnet/minecraft/tags/TagKey;") != null;
        MethodNode onSynced = requireMethod(cnRec, "onClientRecipesSynced", "(Ljava/lang/Iterable;)V");
        MethodNode clearCache = requireMethod(cnRec, "clearClientRecipeCache", "()V");
        boolean recDone = findField(cnRec, "oalgo$lastSyncedSignature") != null
            && findMethod(cnRec, "oalgo$computeRecipeSignature", "(Ljava/util/List;)Ljava/lang/String;") != null
            && hasMethodCall(onSynced, PB_RECIPE, "oalgo$computeRecipeSignature", "(Ljava/util/List;)Ljava/lang/String;");
        MethodNode onLogin = requireMethod(cnCeh, "onPlayerLoggedIn",
            "(Lcom/vicmatskiv/pointblank/event/PlayerEvent$PlayerLoggedInEvent;)V");
        boolean cehDone = !hasMethodCall(onLogin, PB_CEH, "sendRecipeSyncPacket",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)V");

        if (tagDone && recDone && cehDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // 3A. PointBlankIngredient$TagIngredient.oalgo$getTagKey()
        if (!tagDone) {
            if (findField(cnTag, "tagKey") == null) {
                throw new IllegalStateException("Precondition failed: TagIngredient missing tagKey field");
            }
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$getTagKey", "()Lnet/minecraft/tags/TagKey;", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, PB_TAG_ING, "tagKey", "Lnet/minecraft/tags/TagKey;"));
            m.instructions.add(new InsnNode(ARETURN));
            cnTag.methods.add(m);
            verifyAndWriteClass(pTag, cnTag);
        }

        // 3B. PointBlankRecipe dedup
        if (!recDone) {
            if (findField(cnRec, "oalgo$lastSyncedSignature") == null) {
                cnRec.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE,
                    "oalgo$lastSyncedSignature", "Ljava/lang/String;", null, null));
            }
            if (findMethod(cnRec, "oalgo$computeRecipeSignature", "(Ljava/util/List;)Ljava/lang/String;") == null) {
                MethodNode sig = new MethodNode(ACC_PRIVATE | ACC_STATIC,
                    "oalgo$computeRecipeSignature", "(Ljava/util/List;)Ljava/lang/String;", null, null);
                InsnList il = sig.instructions;
                // 0: List<RecipeHolder<PointBlankRecipe>>, 1: ArrayList<String> keys, 2: Iterator,
                // 3: RecipeHolder, 4: PointBlankRecipe, 5: StringBuilder, 6: Iterator ing, 7: PointBlankIngredient
                LabelNode lLoop = new LabelNode();
                LabelNode lLoopEnd = new LabelNode();
                LabelNode lIngLoop = new LabelNode();
                LabelNode lIngEnd = new LabelNode();
                LabelNode lNotItem = new LabelNode();
                LabelNode lNotTag = new LabelNode();
                LabelNode lShaTryS = new LabelNode();
                LabelNode lShaTryE = new LabelNode();
                LabelNode lShaCatch = new LabelNode();
                LabelNode lFeed = new LabelNode();
                LabelNode lFeedEnd = new LabelNode();

                il.add(new TypeInsnNode(NEW, ALIST));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
                il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "(I)V", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(ASTORE, 2));

                il.add(lLoop);
                il.add(ffull(new Object[]{LIST, ALIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lLoopEnd));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, RECIPE_HOLDER));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
                il.add(new TypeInsnNode(CHECKCAST, PB_RECIPE));
                il.add(new VarInsnNode(ASTORE, 4));

                il.add(new TypeInsnNode(NEW, SB));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, SB, "<init>", "()V", false));
                il.add(new VarInsnNode(ASTORE, 5));
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, RECIPE_HOLDER, "id", "()Lnet/minecraft/resources/ResourceKey;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()L" + IDENTIFIER + ";", false));
                il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, '|');
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, PB_RECIPE, "group", "Ljava/lang/String;"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, '|');
                il.add(new InsnNode(POP));

                LabelNode lAfterRes = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, PB_RECIPE, "result", "Lnet/minecraft/world/item/ItemStackTemplate;"));
                il.add(new JumpInsnNode(IFNULL, lAfterRes));
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, PB_RECIPE, "result", "Lnet/minecraft/world/item/ItemStackTemplate;"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate", "item", "()Lnet/minecraft/core/Holder;", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
                il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "getKey", "(Ljava/lang/Object;)L" + IDENTIFIER + ";", true));
                il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, 'x');
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, PB_RECIPE, "result", "Lnet/minecraft/world/item/ItemStackTemplate;"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate", "count", "()I", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
                il.add(new InsnNode(POP));

                il.add(lAfterRes);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, RECIPE_HOLDER, PB_RECIPE, SB}));
                il.add(new VarInsnNode(ALOAD, 5));
                emitSbAppendChar(il, '|');
                il.add(new InsnNode(POP));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, PB_RECIPE, "ingredients", "Lnet/minecraft/core/NonNullList;"));
                il.add(new JumpInsnNode(IFNULL, lIngEnd));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETFIELD, PB_RECIPE, "ingredients", "Lnet/minecraft/core/NonNullList;"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "iterator", "()Ljava/util/Iterator;", false));
                il.add(new VarInsnNode(ASTORE, 6));

                il.add(lIngLoop);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, RECIPE_HOLDER, PB_RECIPE, SB, ITER}));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lIngEnd));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, PB_ING));
                il.add(new VarInsnNode(ASTORE, 7));

                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new TypeInsnNode(INSTANCEOF, PB_ITEM_ING));
                il.add(new JumpInsnNode(IFEQ, lNotItem));
                il.add(new VarInsnNode(ALOAD, 5));
                emitSbAppendStr(il, "I:");
                il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new TypeInsnNode(CHECKCAST, PB_ITEM_ING));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, PB_ITEM_ING, "getItem", "()L" + ITEM + ";", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "getKey", "(Ljava/lang/Object;)L" + IDENTIFIER + ";", true));
                il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, 'x');
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new MethodInsnNode(INVOKEINTERFACE, PB_ING, "getCount", "()I", true));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, ',');
                il.add(new InsnNode(POP));
                il.add(new JumpInsnNode(GOTO, lIngLoop));

                il.add(lNotItem);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, RECIPE_HOLDER, PB_RECIPE, SB, ITER, PB_ING}));
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new TypeInsnNode(INSTANCEOF, PB_TAG_ING));
                il.add(new JumpInsnNode(IFEQ, lNotTag));
                il.add(new VarInsnNode(ALOAD, 5));
                emitSbAppendStr(il, "T:");
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new TypeInsnNode(CHECKCAST, PB_TAG_ING));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, PB_TAG_ING, "oalgo$getTagKey", "()Lnet/minecraft/tags/TagKey;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/tags/TagKey", "location", "()L" + IDENTIFIER + ";", false));
                il.add(new MethodInsnNode(INVOKESTATIC, STR, "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, 'x');
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new MethodInsnNode(INVOKEINTERFACE, PB_ING, "getCount", "()I", true));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, ',');
                il.add(new InsnNode(POP));
                il.add(new JumpInsnNode(GOTO, lIngLoop));

                il.add(lNotTag);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, RECIPE_HOLDER, PB_RECIPE, SB, ITER, PB_ING}));
                il.add(new VarInsnNode(ALOAD, 5));
                emitSbAppendStr(il, "O:");
                il.add(new VarInsnNode(ALOAD, 7));
                il.add(new MethodInsnNode(INVOKEINTERFACE, PB_ING, "getCount", "()I", true));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "append", "(I)Ljava/lang/StringBuilder;", false));
                emitSbAppendChar(il, ',');
                il.add(new InsnNode(POP));
                il.add(new JumpInsnNode(GOTO, lIngLoop));

                il.add(lIngEnd);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, RECIPE_HOLDER, PB_RECIPE, SB}));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 5));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, SB, "toString", "()Ljava/lang/String;", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(POP));
                il.add(new JumpInsnNode(GOTO, lLoop));

                il.add(lLoopEnd);
                il.add(ffull(new Object[]{LIST, ALIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKESTATIC, COL, "sort", "(Ljava/util/List;)V", false));

                il.add(lShaTryS);
                il.add(new LdcInsnNode("SHA-256"));
                il.add(new MethodInsnNode(INVOKESTATIC, MD, "getInstance", "(Ljava/lang/String;)L" + MD + ";", false));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(lFeed);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, MD}));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lFeedEnd));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, STR));
                il.add(new FieldInsnNode(GETSTATIC, UTF8_CLS, "UTF_8", "Ljava/nio/charset/Charset;"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "getBytes", "(Ljava/nio/charset/Charset;)[B", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "update", "([B)V", false));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new InsnNode(ICONST_0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "update", "(B)V", false));
                il.add(new JumpInsnNode(GOTO, lFeed));
                il.add(lFeedEnd);
                il.add(ffull(new Object[]{LIST, ALIST, ITER, MD}));
                il.add(new MethodInsnNode(INVOKESTATIC, HEXFMT, "of", "()L" + HEXFMT + ";", false));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MD, "digest", "()[B", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, HEXFMT, "formatHex", "([B)Ljava/lang/String;", false));
                il.add(lShaTryE);
                il.add(new InsnNode(ARETURN));
                il.add(lShaCatch);
                il.add(ffull(new Object[]{LIST, ALIST}, THROWABLE));
                il.add(new InsnNode(POP));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, ALIST, "toString", "()Ljava/lang/String;", false));
                il.add(new InsnNode(ARETURN));
                sig.tryCatchBlocks.add(new TryCatchBlockNode(lShaTryS, lShaTryE, lShaCatch, THROWABLE));
                cnRec.methods.add(sig);
            }

            // Rewrite onClientRecipesSynced(Iterable)
            onSynced.instructions.clear();
            onSynced.tryCatchBlocks.clear();
            if (onSynced.localVariables != null) onSynced.localVariables.clear();
            {
                InsnList il = onSynced.instructions;
                LabelNode lLoop = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lUpdate = new LabelNode();
                // 0: Iterable, 1: ArrayList filtered, 2: Iterator, 3: RecipeHolder, 4: String sig
                il.add(new TypeInsnNode(NEW, ALIST));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(lLoop);
                il.add(ffull(new Object[]{"java/lang/Iterable", ALIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, lEnd));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, RECIPE_HOLDER));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
                il.add(new TypeInsnNode(INSTANCEOF, PB_RECIPE));
                il.add(new JumpInsnNode(IFEQ, lLoop));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(POP));
                il.add(new JumpInsnNode(GOTO, lLoop));

                il.add(lEnd);
                il.add(ffull(new Object[]{"java/lang/Iterable", ALIST, ITER}));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKESTATIC, PB_RECIPE, "oalgo$computeRecipeSignature",
                    "(Ljava/util/List;)Ljava/lang/String;", false));
                il.add(new VarInsnNode(ASTORE, 4));
                il.add(new FieldInsnNode(GETSTATIC, PB_RECIPE, "clientSyncedRecipes", "Ljava/util/List;"));
                il.add(new JumpInsnNode(IFNULL, lUpdate));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(GETSTATIC, PB_RECIPE, "oalgo$lastSyncedSignature", "Ljava/lang/String;"));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(IFEQ, lUpdate));
                il.add(new InsnNode(RETURN));

                il.add(lUpdate);
                il.add(ffull(new Object[]{"java/lang/Iterable", ALIST, ITER, TOP, STR}));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new FieldInsnNode(PUTSTATIC, PB_RECIPE, "clientSyncedRecipes", "Ljava/util/List;"));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(PUTSTATIC, PB_RECIPE, "oalgo$lastSyncedSignature", "Ljava/lang/String;"));
                il.add(new FieldInsnNode(GETSTATIC, PB_RECIPE, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
                il.add(new LdcInsnNode("Client recipe cache updated with {} PointBlank recipes"));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
                il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "info",
                    "(Ljava/lang/String;Ljava/lang/Object;)V", true));
                il.add(new MethodInsnNode(INVOKESTATIC, PB_RECIPE, "resetMemoizedCaches", "()V", false));
                il.add(new InsnNode(RETURN));
            }

            // Update clearClientRecipeCache()
            clearCache.instructions.clear();
            clearCache.tryCatchBlocks.clear();
            if (clearCache.localVariables != null) clearCache.localVariables.clear();
            {
                InsnList il = clearCache.instructions;
                il.add(new InsnNode(ACONST_NULL));
                il.add(new FieldInsnNode(PUTSTATIC, PB_RECIPE, "clientSyncedRecipes", "Ljava/util/List;"));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new FieldInsnNode(PUTSTATIC, PB_RECIPE, "oalgo$lastSyncedSignature", "Ljava/lang/String;"));
                il.add(new MethodInsnNode(INVOKESTATIC, PB_RECIPE, "resetMemoizedCaches", "()V", false));
                il.add(new InsnNode(RETURN));
            }
            verifyAndWriteClass(pRec, cnRec);
        }

        // 3C. CommonEventHandler.onPlayerLoggedIn: remove redundant sendRecipeSyncPacket(player, level)
        if (!cehDone) {
            int removed = 0;
            for (AbstractInsnNode n = onLogin.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0) {
                    AbstractInsnNode a1 = nextReal(v0.getNext());
                    AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                    AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                    if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 2
                            && a2 instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD && v2.var == 3
                            && a3 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                            && PB_CEH.equals(mi.owner)
                            && "sendRecipeSyncPacket".equals(mi.name)
                            && "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)V".equals(mi.desc)) {
                        next = a3.getNext();
                        onLogin.instructions.remove(v0);
                        onLogin.instructions.remove(a1);
                        onLogin.instructions.remove(a2);
                        onLogin.instructions.remove(a3);
                        removed++;
                    }
                }
                n = next;
            }
            if (removed != 1) {
                throw new IllegalStateException(
                    "Precondition failed: expected 1 sendRecipeSyncPacket call in CommonEventHandler.onPlayerLoggedIn, found " + removed);
            }
            verifyAndWriteClass(pCeh, cnCeh);
        }

        return true;
    }

    // ==================== 4. BOTANYPOTS ====================

    private static boolean patchBotanyPots(Path dir, boolean apply) throws IOException {
        Path pCache = dir.resolve(BP_CACHE + ".class");
        ClassNode cn = readClass(pCache);

        MethodNode mLookup = requireMethod(cn, "lookup",
            "(L" + ITEM_STACK + ";Lnet/darkhax/botanypots/common/api/context/BotanyPotContext;Lnet/minecraft/world/level/Level;)L" + RECIPE_HOLDER + ";");
        MethodNode mBuild = requireMethod(cn, "buildCache", "(Lnet/minecraft/world/level/Level;)V");

        int lookupGets = 0;
        for (AbstractInsnNode n = mLookup.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "com/google/common/collect/Multimap".equals(mi.owner)
                    && "get".equals(mi.name)) {
                lookupGets++;
            }
        }
        boolean lookupDone = (lookupGets == 1);
        boolean buildDone = findMethod(cn, "oalgo$extractIngredient",
                "(L" + BP_RECIPE + ";)Lnet/minecraft/world/item/crafting/Ingredient;") != null
            && hasMethodCall(mBuild, BP_CACHE, "oalgo$extractIngredient",
                "(L" + BP_RECIPE + ";)Lnet/minecraft/world/item/crafting/Ingredient;");

        if (lookupDone && buildDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // 4A. Fix double lookupCache.get(stack.getItem()) in RecipeCache.lookup()
        if (!lookupDone) {
            if (lookupGets != 2) {
                throw new IllegalStateException("Precondition failed: expected 2 Multimap.get calls in RecipeCache.lookup, found " + lookupGets);
            }
            // Find `ASTORE 4` followed by `ALOAD 0; GETFIELD lookupCache; ALOAD 1; INVOKEVIRTUAL getItem; INVOKEINTERFACE Multimap.get`
            boolean fixed = false;
            for (AbstractInsnNode n = mLookup.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode st && st.getOpcode() == ASTORE && st.var == 4) {
                    AbstractInsnNode a1 = nextReal(st.getNext());
                    AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                    AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                    AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                    AbstractInsnNode a5 = a4 != null ? nextReal(a4.getNext()) : null;
                    if (a1 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                            && a2 instanceof FieldInsnNode gf && gf.getOpcode() == GETFIELD && "lookupCache".equals(gf.name)
                            && a3 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 1
                            && a4 instanceof MethodInsnNode gi && "getItem".equals(gi.name)
                            && a5 instanceof MethodInsnNode mg && "com/google/common/collect/Multimap".equals(mg.owner) && "get".equals(mg.name)) {
                        mLookup.instructions.insertBefore(a1, new VarInsnNode(ALOAD, 4));
                        mLookup.instructions.remove(a1);
                        mLookup.instructions.remove(a2);
                        mLookup.instructions.remove(a3);
                        mLookup.instructions.remove(a4);
                        mLookup.instructions.remove(a5);
                        fixed = true;
                        break;
                    }
                }
            }
            if (!fixed) {
                throw new IllegalStateException("Precondition failed: could not locate duplicate Multimap.get pattern in RecipeCache.lookup");
            }
        }

        // 4B. Add oalgo$extractIngredient(BotanyPotRecipe) and rewrite buildCache(Level)
        if (!buildDone) {
            if (findMethod(cn, "oalgo$extractIngredient", "(L" + BP_RECIPE + ";)Lnet/minecraft/world/item/crafting/Ingredient;") == null) {
                MethodNode ext = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$extractIngredient",
                    "(L" + BP_RECIPE + ";)Lnet/minecraft/world/item/crafting/Ingredient;", null, null);
                InsnList il = ext.instructions;
                LabelNode lCrop = new LabelNode();
                LabelNode lFert = new LabelNode();
                LabelNode lInt = new LabelNode();
                LabelNode lNone = new LabelNode();

                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(INSTANCEOF, BP_SOIL));
                il.add(new JumpInsnNode(IFEQ, lCrop));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(CHECKCAST, BP_SOIL));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_SOIL, "getProperties", "()L" + BP_SOIL_P + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_SOIL_P, "input", "()Lnet/minecraft/world/item/crafting/Ingredient;", false));
                il.add(new InsnNode(ARETURN));

                il.add(lCrop);
                il.add(ffull(new Object[]{BP_RECIPE}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(INSTANCEOF, BP_CROP));
                il.add(new JumpInsnNode(IFEQ, lFert));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(CHECKCAST, BP_CROP));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_CROP, "getBasicProperties", "()L" + BP_CROP_P + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_CROP_P, "input", "()Lnet/minecraft/world/item/crafting/Ingredient;", false));
                il.add(new InsnNode(ARETURN));

                il.add(lFert);
                il.add(ffull(new Object[]{BP_RECIPE}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(INSTANCEOF, BP_FERT));
                il.add(new JumpInsnNode(IFEQ, lInt));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(CHECKCAST, BP_FERT));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_FERT, "getProperties", "()L" + BP_FERT_P + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_FERT_P, "heldItem", "()Lnet/minecraft/world/item/crafting/Ingredient;", false));
                il.add(new InsnNode(ARETURN));

                il.add(lInt);
                il.add(ffull(new Object[]{BP_RECIPE}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(INSTANCEOF, BP_INT));
                il.add(new JumpInsnNode(IFEQ, lNone));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new TypeInsnNode(CHECKCAST, BP_INT));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_INT, "getProperties", "()L" + BP_INT_P + ";", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_INT_P, "heldTest", "()Lnet/minecraft/world/item/crafting/Ingredient;", false));
                il.add(new InsnNode(ARETURN));

                il.add(lNone);
                il.add(ffull(new Object[]{BP_RECIPE}));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));
                cn.methods.add(ext);
            }

            rewriteBotanyBuildCache(mBuild);
        }

        verifyAndWriteClass(pCache, cn);
        return true;
    }

    private static void rewriteBotanyBuildCache(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;

        // Locals:
        // 0: this (RecipeCache)
        // 1: Level level
        // 2-3: long startTime
        // 4: Map recipes
        // 5: ReferenceOpenHashSet uncachedSet
        // 6: ArrayList fallbackRecipes (lazy, initially null)
        // 7: Iterator recipeIt (later itemIt)
        // 8: RecipeHolder holder (later Item)
        // 9: BotanyPotRecipe recipeVal (later ItemStack)
        // 10: CacheableRecipe cacheable (later int fbIdx)
        // 11: Ingredient ing (later RecipeHolder)
        // 12: Iterator holderIt
        // 13: ReferenceOpenHashSet seenItems (lazy per-recipe dedup)
        // 14: int matched (boolean)
        // 15: Item item
        String ING = "net/minecraft/world/item/crafting/Ingredient";
        String MM = "com/google/common/collect/Multimap";
        String LVL = "net/minecraft/world/level/Level";

        LabelNode lNotNull = new LabelNode();
        LabelNode lDoneBuild = new LabelNode();
        LabelNode lRecLoop = new LabelNode();
        LabelNode lRecEnd = new LabelNode();
        LabelNode lCustomCheck = new LabelNode();
        LabelNode lAddFallback = new LabelNode();
        LabelNode lSimpleLoop = new LabelNode();
        LabelNode lSimpleEnd = new LabelNode();
        LabelNode lCustomLoop = new LabelNode();
        LabelNode lCustomEnd = new LabelNode();
        LabelNode lFbItemLoop = new LabelNode();
        LabelNode lFbRecLoop = new LabelNode();
        LabelNode lFbRecNext = new LabelNode();

        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "recipeCache", "Lnet/darkhax/botanypots/common/api/function/ReloadableCache;"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/darkhax/botanypots/common/api/function/ReloadableCache",
            "apply", "(L" + LVL + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, MAP));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNONNULL, lNotNull));
        il.add(new FieldInsnNode(GETSTATIC, BP_MOD, "LOG", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("Could not build {} cache. Entries do not exist?"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "recipeType", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        il.add(new InsnNode(RETURN));

        il.add(lNotNull);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "lookupCache", "L" + MM + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MM, "clear", "()V", true));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "uncached", "Ljava/util/List;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "clear", "()V", true));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lDoneBuild));

        il.add(new TypeInsnNode(NEW, BP_REF_SET));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, BP_REF_SET, "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 6));

        // Outer loop over recipes.values() — O(540) instead of O(53,715 x 540)!
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(lRecLoop);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lRecEnd));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, RECIPE_HOLDER));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new TypeInsnNode(CHECKCAST, BP_RECIPE));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new TypeInsnNode(INSTANCEOF, BP_CACHEABLE));
        il.add(new JumpInsnNode(IFEQ, lRecLoop));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new TypeInsnNode(CHECKCAST, BP_CACHEABLE));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BP_CACHEABLE, "canBeCached", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lRecLoop));

        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, BP_CACHE, "oalgo$extractIngredient", "(L" + BP_RECIPE + ";)L" + ING + ";", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, lAddFallback));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING, "isCustom", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lCustomCheck));

        // Fast path: standard vanilla Ingredient -> iterate getValues() HolderSet<Item> with zero ItemStack allocations
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING, "getValues", "()Lnet/minecraft/core/HolderSet;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/HolderSet", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 13)); // seenItems
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 14)); // matched

        il.add(lSimpleLoop);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lSimpleEnd));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ITEM));
        il.add(new VarInsnNode(ASTORE, 15));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new JumpInsnNode(IFNULL, lSimpleLoop));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/item/Items", "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lSimpleLoop));
        // Deduplicate per recipe if > 1 item (lazy allocate seenItems on 2nd match)
        LabelNode lSimplePut = new LabelNode();
        LabelNode lSimpleHaveSeen = new LabelNode();
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new JumpInsnNode(IFEQ, lSimplePut));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new JumpInsnNode(IFNONNULL, lSimpleHaveSeen));
        il.add(new TypeInsnNode(NEW, BP_REF_SET));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_4));
        il.add(new MethodInsnNode(INVOKESPECIAL, BP_REF_SET, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 13));
        // Add the first matched item? Actually simpler: check lookupCache or always put in seenItems when matched==1?
        // Even simpler: store firstItem in slot 16! When matched==0, store slot 16 = item; when matched>=1, check item == slot 16 (and allocate seenItems if !=)!
        // Let's keep it rock-simple and exact: allocate ReferenceOpenHashSet only when ing.getValues().size() > 1!
        il.add(lSimpleHaveSeen);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER, ITEM}));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_REF_SET, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lSimpleLoop));
        il.add(lSimplePut);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER, ITEM}));
        // If matched == 0 and values.size() > 1, record first item in seenItems too so duplicate of 1st item is caught!
        LabelNode lDoSimpleInsert = new LabelNode();
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new JumpInsnNode(IFNE, lDoSimpleInsert));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING, "getValues", "()Lnet/minecraft/core/HolderSet;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/HolderSet", "size", "()I", true));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPLE, lDoSimpleInsert));
        il.add(new TypeInsnNode(NEW, BP_REF_SET));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_4));
        il.add(new MethodInsnNode(INVOKESPECIAL, BP_REF_SET, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_REF_SET, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        il.add(lDoSimpleInsert);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER, ITEM}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "lookupCache", "L" + MM + ";"));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(new JumpInsnNode(GOTO, lSimpleLoop));

        il.add(lSimpleEnd);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new JumpInsnNode(IFEQ, lRecLoop));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_REF_SET, "remove", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lRecLoop));

        // Custom ingredient branch: if isSimple(), enumerate via ing.items() and verify isCacheKey(defaultStack)
        il.add(lCustomCheck);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING}));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING, "isSimple", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lAddFallback));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING, "items", "()Ljava/util/stream/Stream;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new TypeInsnNode(NEW, BP_REF_SET));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_4));
        il.add(new MethodInsnNode(INVOKESPECIAL, BP_REF_SET, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 14));

        il.add(lCustomLoop);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER}));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lCustomEnd));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ITEM));
        il.add(new VarInsnNode(ASTORE, 15));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new JumpInsnNode(IFNULL, lCustomLoop));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/item/Items", "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lCustomLoop));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_REF_SET, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCustomLoop));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BP_CACHEABLE, "isCacheKey", "(L" + ITEM_STACK + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lCustomLoop));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "lookupCache", "L" + MM + ";"));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(new JumpInsnNode(GOTO, lCustomLoop));

        il.add(lCustomEnd);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING, ITER, BP_REF_SET, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new JumpInsnNode(IFEQ, lRecLoop));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_REF_SET, "remove", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lRecLoop));

        // Fallback list for non-simple custom ingredients or unknown third-party CacheableRecipe subclasses
        il.add(lAddFallback);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING}));
        LabelNode lHaveFb = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNONNULL, lHaveFb));
        il.add(new TypeInsnNode(NEW, ALIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(lHaveFb);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, RECIPE_HOLDER, BP_RECIPE, BP_CACHEABLE, ING}));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lRecLoop));

        // Only scan BuiltInRegistries.ITEM if fallbackRecipes is non-empty!
        il.add(lRecEnd);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER}));
        LabelNode lCopyUncached = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lCopyUncached));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lCopyUncached));

        il.add(new FieldInsnNode(GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DEFAULTED_REG, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(lFbItemLoop);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lCopyUncached));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ITEM));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(lFbRecLoop);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, ITEM, ITEM_STACK, INTEGER}));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPGE, lFbItemLoop));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, RECIPE_HOLDER));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new TypeInsnNode(CHECKCAST, BP_CACHEABLE));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BP_CACHEABLE, "isCacheKey", "(L" + ITEM_STACK + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lFbRecNext));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "lookupCache", "L" + MM + ";"));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP_REF_SET, "remove", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(lFbRecNext);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER, ITEM, ITEM_STACK, INTEGER}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(GOTO, lFbRecLoop));

        il.add(lCopyUncached);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, BP_REF_SET, ALIST, ITER}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "uncached", "Ljava/util/List;"));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));

        // Exact original completion log
        il.add(lDoneBuild);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP}));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        il.add(new VarInsnNode(LSTORE, 5)); // slots 5-6
        il.add(new FieldInsnNode(GETSTATIC, BP_MOD, "LOG", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("Built {} {} cache in {}ms. {} / {} entries cached."));
        il.add(new InsnNode(ICONST_5));
        il.add(new TypeInsnNode(ANEWARRAY, OBJ));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
        LabelNode lServer = new LabelNode();
        LabelNode lSideDone = new LabelNode();
        il.add(new JumpInsnNode(IFEQ, lServer));
        il.add(new LdcInsnNode("Client"));
        il.add(new JumpInsnNode(GOTO, lSideDone));
        il.add(lServer);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, LONG}, "org/slf4j/Logger", STR, "[Ljava/lang/Object;", "[Ljava/lang/Object;", INTEGER));
        il.add(new LdcInsnNode("Server"));
        il.add(lSideDone);
        il.add(ffull(new Object[]{BP_CACHE, LVL, LONG, MAP, LONG}, "org/slf4j/Logger", STR, "[Ljava/lang/Object;", "[Ljava/lang/Object;", INTEGER, STR));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "recipeType", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_2));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new InsnNode(LSUB));
        il.add(new InsnNode(L2F));
        il.add(new LdcInsnNode(1000000.0f));
        il.add(new InsnNode(FDIV));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_CACHE, "uncached", "Ljava/util/List;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new InsnNode(ISUB));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;[Ljava/lang/Object;)V", true));
        il.add(new InsnNode(RETURN));
    }

    // ==================== 5. MORECULLING ====================

    private static boolean patchMoreCulling(Path dir, boolean apply) throws IOException {
        Path pIfState = dir.resolve(MC_IF_STATE + ".class");
        Path pMixState = dir.resolve(MC_MIX_STATE + ".class");
        Path pIfShape = dir.resolve(MC_IF_SHAPE + ".class");
        Path pMixShape = dir.resolve(MC_MIX_SHAPE + ".class");
        Path pCache = dir.resolve(MC_CACHE + ".class");

        ClassNode cnIfState = readClass(pIfState);
        ClassNode cnMixState = readClass(pMixState);
        ClassNode cnIfShape = readClass(pIfShape);
        ClassNode cnMixShape = readClass(pMixShape);
        ClassNode cnCache = readClass(pCache);

        boolean ifStateDone = findMethod(cnIfState, "moreculling$oalgoResetLazyOpacity", "()Z") != null;
        boolean mixStateDone = findMethod(cnMixState, "moreculling$oalgoResetLazyOpacity", "()Z") != null;
        boolean ifShapeDone = findMethod(cnIfShape, "moreculling$oalgoResetLazyCullShape", "()V") != null;
        boolean mixShapeDone = findMethod(cnMixShape, "moreculling$oalgoResetLazyCullShape", "()V") != null;
        MethodNode mReset = requireMethod(cnCache, "resetAllCache", "()V");
        boolean cacheDone = findField(cnCache, "oalgo$initialLoadSkipped") != null
            && hasMethodCall(mReset, MC_IF_STATE, "moreculling$oalgoResetLazyOpacity", "()Z")
            && hasMethodCall(mReset, MC_IF_SHAPE, "moreculling$oalgoResetLazyCullShape", "()V");

        if (ifStateDone && mixStateDone && ifShapeDone && mixShapeDone && cacheDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // 5A. MoreStateCulling default boolean moreculling$oalgoResetLazyOpacity() { return false; }
        if (!ifStateDone) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "moreculling$oalgoResetLazyOpacity", "()Z", null, null);
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new InsnNode(IRETURN));
            cnIfState.methods.add(m);
            verifyAndWriteClass(pIfState, cnIfState);
        }

        // 5B. BlockStateBase_moreMixin implements moreculling$oalgoResetLazyOpacity()
        if (!mixStateDone) {
            if (findField(cnMixState, "moreculling$emptyFaces") == null
                    || findField(cnMixState, "moreculling$hasTextureTranslucency") == null) {
                throw new IllegalStateException("Precondition failed: BlockStateBase_moreMixin missing expected fields");
            }
            MethodNode m = new MethodNode(ACC_PUBLIC, "moreculling$oalgoResetLazyOpacity", "()Z", null, null);
            InsnList il = m.instructions;
            LabelNode lAlready = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, MC_MIX_STATE, "moreculling$emptyFaces", "B"));
            il.add(new InsnNode(ICONST_M1));
            il.add(new JumpInsnNode(IF_ICMPEQ, lAlready));
            // Write conservative translucency=true BEFORE volatile emptyFaces=-1 sentinel
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, MC_MIX_STATE, "moreculling$hasTextureTranslucency", "Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, MC_MIX_STATE, "moreculling$emptyFaces", "B"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lAlready);
            il.add(ffull(new Object[]{MC_MIX_STATE}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            cnMixState.methods.add(m);
            verifyAndWriteClass(pMixState, cnMixState);
        }

        // 5C. StateCullingShapeCache default void moreculling$oalgoResetLazyCullShape() {}
        if (!ifShapeDone) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "moreculling$oalgoResetLazyCullShape", "()V", null, null);
            m.instructions.add(new InsnNode(RETURN));
            cnIfShape.methods.add(m);
            verifyAndWriteClass(pIfShape, cnIfShape);
        }

        // 5D. BlockStateBase_cullShapeMixin implements moreculling$oalgoResetLazyCullShape()
        if (!mixShapeDone) {
            if (findField(cnMixShape, "moreculling$cullingShapesByFace") == null) {
                throw new IllegalStateException("Precondition failed: BlockStateBase_cullShapeMixin missing expected field");
            }
            MethodNode m = new MethodNode(ACC_PUBLIC, "moreculling$oalgoResetLazyCullShape", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, MC_MIX_SHAPE, "moreculling$cullingShapesByFace",
                "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, MC_MIX_SHAPE, "moreculling$cullingShapesByFace",
                "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            il.add(lDone);
            il.add(ffull(new Object[]{MC_MIX_SHAPE}));
            il.add(new InsnNode(RETURN));
            cnMixShape.methods.add(m);
            verifyAndWriteClass(pMixShape, cnMixShape);
        }

        // 5E. CacheUtils.resetAllCache(): preserve oalgo$initialLoadSkipped boot #1 skip + ModernFix guard;
        // replace eager 2.25M BlockState/Model rebuild on reloads with O(states) lightweight lazy sentinel reset.
        if (!cacheDone) {
            if (findField(cnCache, "oalgo$initialLoadSkipped") == null) {
                cnCache.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE,
                    "oalgo$initialLoadSkipped", "Z", null, null));
            }
            mReset.instructions.clear();
            mReset.tryCatchBlocks.clear();
            if (mReset.localVariables != null) mReset.localVariables.clear();

            InsnList il = mReset.instructions;
            LabelNode lProceed = new LabelNode();
            LabelNode lDoReset = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLoopEnd = new LabelNode();
            LabelNode lCheckShape = new LabelNode();
            LabelNode lNext = new LabelNode();

            // Boot #1 fast skip (preserves patch_swarm_v21 behavior)
            il.add(new FieldInsnNode(GETSTATIC, MC_CACHE, "oalgo$initialLoadSkipped", "Z"));
            il.add(new JumpInsnNode(IFNE, lProceed));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, MC_CACHE, "oalgo$initialLoadSkipped", "Z"));
            il.add(new FieldInsnNode(GETSTATIC, MC_MAIN, "LOGGER", "Lorg/slf4j/Logger;"));
            il.add(new LdcInsnNode("Deferred initial MoreCulling cache init to lazy on-demand population"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;)V", true));
            il.add(new InsnNode(RETURN));

            // ModernFix perf.dynamic_resources guard
            il.add(lProceed);
            il.add(ffull(new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, "ca/fxco/moreculling/utils/CompatUtils", "IS_MODERNFIX_LOADED", "Z"));
            il.add(new JumpInsnNode(IFEQ, lDoReset));
            il.add(new FieldInsnNode(GETSTATIC, "org/embeddedt/modernfix/core/ModernFixMixinPlugin", "instance",
                "Lorg/embeddedt/modernfix/core/ModernFixMixinPlugin;"));
            il.add(new LdcInsnNode("perf.dynamic_resources"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "org/embeddedt/modernfix/core/ModernFixMixinPlugin",
                "isOptionEnabled", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lDoReset));
            il.add(new InsnNode(RETURN));

            // Lightweight O(states) lazy sentinel reset on ALL reloads (F3+T, resourcepack, shader switch)
            il.add(lDoReset);
            il.add(ffull(new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Block", "BLOCK_STATE_REGISTRY",
                "Lnet/minecraft/core/IdMapper;"));
            il.add(new VarInsnNode(ASTORE, 0)); // IdMapper reg
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/IdMapper", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 1)); // int n
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2)); // int cleared
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3)); // int i

            il.add(lLoop);
            il.add(ffull(new Object[]{"net/minecraft/core/IdMapper", INTEGER, INTEGER, INTEGER}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPGE, lLoopEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/IdMapper", "byId", "(I)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lNext));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(INSTANCEOF, MC_IF_STATE));
            il.add(new JumpInsnNode(IFEQ, lCheckShape));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(CHECKCAST, MC_IF_STATE));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MC_IF_STATE, "moreculling$oalgoResetLazyOpacity", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lCheckShape));
            il.add(new IincInsnNode(2, 1));

            il.add(lCheckShape);
            il.add(ffull(new Object[]{"net/minecraft/core/IdMapper", INTEGER, INTEGER, INTEGER, OBJ}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(INSTANCEOF, MC_IF_SHAPE));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(CHECKCAST, MC_IF_SHAPE));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MC_IF_SHAPE, "moreculling$oalgoResetLazyCullShape", "()V", true));

            il.add(lNext);
            il.add(ffull(new Object[]{"net/minecraft/core/IdMapper", INTEGER, INTEGER, INTEGER}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopEnd);
            il.add(ffull(new Object[]{"net/minecraft/core/IdMapper", INTEGER, INTEGER, INTEGER}));
            il.add(new FieldInsnNode(GETSTATIC, MC_MAIN, "LOGGER", "Lorg/slf4j/Logger;"));
            il.add(new LdcInsnNode("Deferred MoreCulling cache reload to lazy on-demand population (cleared {} populated states)"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
            il.add(new InsnNode(RETURN));

            verifyAndWriteClass(pCache, cnCache);
        }

        return true;
    }
}
"""


def rewrite_jar_with_additions(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    """Deterministically rewrite a JAR, stripping signatures, preserving ZIP_STORED for
    META-INF/jarjar/*.jar and directories, replacing modified classes, and appending any
    new classes with a fixed deterministic timestamp."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    if is_signature_entry(name):
                        continue
                    data = replacements.get(name)
                    if data is None:
                        data = additions.get(name)
                    if data is None:
                        data = zin.read(name)
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    is_jarjar = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or is_jarjar:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)

                for name in sorted(additions):
                    if name in seen:
                        continue
                    data = additions[name]
                    out_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    out_info.external_attr = 0o644 << 16
                    out_info.create_system = 3
                    out_info.extra = b""
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
                    seen.add(name)

        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_java_patcher(work_dir: Path, javac: str, asm_cp: str) -> Path:
    src_file = work_dir / "ModCachesZeroMissPatcher.java"
    src_file.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(work_dir), str(src_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")
    return work_dir


def run_target(
    target_name: str,
    jar_path: Path,
    apply: bool,
    java_exe: str,
    asm_cp: str,
    classes_dir: Path,
    work_dir: Path,
) -> int:
    spec = TARGET_SPECS[target_name]
    extract_list: tuple[str, ...] = spec["extract"]  # type: ignore[assignment]
    optional_list: tuple[str, ...] = spec["optional_extract"]  # type: ignore[assignment]
    additions_list: tuple[str, ...] = spec["additions"]  # type: ignore[assignment]

    target_dir = work_dir / target_name
    target_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in extract_list:
            if rel not in names:
                print(f"[ERROR] {jar_path.name} missing required entry {rel}", file=sys.stderr)
                return 2
            dst = target_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
        for rel in optional_list:
            if rel in names:
                dst = target_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

    cp = str(classes_dir) + os.pathsep + asm_cp

    # Always run --check first so --apply is strictly idempotent (never rewrites already-patched JAR)
    chk = subprocess.run(
        [java_exe, "-cp", cp, "ModCachesZeroMissPatcher", target_name, "check", str(target_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if chk.returncode == 2:
        print(f"[ERROR] {target_name} ({jar_path.name}) check failed:\n{chk.stdout}{chk.stderr}", file=sys.stderr)
        return 2
    if chk.returncode == 0:
        print(f"[OK] {target_name} ({jar_path.name}): already patched")
        return 0
    if not apply:
        print(f"[PENDING] {target_name} ({jar_path.name}): needs patch")
        return 1

    app = subprocess.run(
        [java_exe, "-cp", cp, "ModCachesZeroMissPatcher", target_name, "apply", str(target_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if app.returncode != 0:
        print(f"[ERROR] {target_name} ({jar_path.name}) apply failed:\n{app.stdout}{app.stderr}", file=sys.stderr)
        return 2

    # Post-apply verification check
    chk2 = subprocess.run(
        [java_exe, "-cp", cp, "ModCachesZeroMissPatcher", target_name, "check", str(target_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if chk2.returncode != 0:
        print(
            f"[ERROR] {target_name} ({jar_path.name}) post-apply check returned {chk2.returncode}:\n{chk2.stdout}{chk2.stderr}",
            file=sys.stderr,
        )
        return 2

    replacements: dict[str, bytes] = {}
    for rel in extract_list:
        replacements[rel] = (target_dir / rel).read_bytes()
    additions: dict[str, bytes] = {}
    for rel in additions_list:
        p = target_dir / rel
        if not p.is_file():
            print(f"[ERROR] {target_name} did not produce expected new class {rel}", file=sys.stderr)
            return 2
        additions[rel] = p.read_bytes()

    rewrite_jar_with_additions(jar_path, replacements, additions)
    print(f"[APPLIED] {target_name} ({jar_path.name}) sha256={sha256_file(jar_path)}")
    return 0


def resolve_targets(paths: list[str], target_filter: str) -> list[tuple[str, Path]]:
    resolved: list[tuple[str, Path]] = []
    seen_targets: set[str] = set()
    wanted = set(TARGET_ORDER) if target_filter == "all" else {target_filter}

    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for tname in TARGET_ORDER:
                if tname not in wanted:
                    continue
                jar_name = str(TARGET_SPECS[tname]["jar"])
                jar_path = p / jar_name
                if not jar_path.is_file():
                    raise FileNotFoundError(f"Missing target JAR in {p}: {jar_name}")
                if tname not in seen_targets:
                    resolved.append((tname, jar_path))
                    seen_targets.add(tname)
        elif p.is_file():
            tname = JAR_TO_TARGET.get(p.name)
            if tname is None:
                if target_filter != "all":
                    tname = target_filter
                else:
                    raise ValueError(
                        f"Unrecognized JAR name '{p.name}'. Expected one of: {', '.join(sorted(JAR_TO_TARGET))}"
                    )
            if tname in wanted and tname not in seen_targets:
                resolved.append((tname, p))
                seen_targets.add(tname)
        else:
            raise FileNotFoundError(f"Path not found: {p}")

    if not resolved:
        raise ValueError("No target JARs resolved for the given arguments.")
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 5 zero-miss mod cache patcher (Moonlight, MarieLib, PointBlank, BotanyPots, MoreCulling)"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="*", metavar="PATH", help="Check whether target JAR(s) or mods dir are patched")
    mode.add_argument("--apply", nargs="*", metavar="PATH", help="Apply patches to target JAR(s) or mods dir")
    parser.add_argument("--mods", metavar="DIR", help="Mods directory (alternative to passing path to --check/--apply)")
    parser.add_argument(
        "--target",
        default="all",
        choices=("all", *TARGET_ORDER),
        help="Restrict to one target mod (default: all)",
    )
    parser.add_argument("--asm-dir", metavar="DIR", help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("extra_paths", nargs="*", help=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    apply = args.apply is not None
    raw_paths: list[str] = []
    if args.mods:
        raw_paths.append(args.mods)
    if args.check:
        raw_paths.extend(args.check)
    if args.apply:
        raw_paths.extend(args.apply)
    if args.extra_paths:
        raw_paths.extend(args.extra_paths)
    if not raw_paths:
        parser.error("Provide a mods directory or JAR path via --mods or after --check/--apply")

    try:
        targets = resolve_targets(raw_paths, args.target)
        javac, java_exe = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="oalgo_w05_mod_cache_") as tmp:
        work_dir = Path(tmp)
        try:
            classes_dir = compile_java_patcher(work_dir, javac, asm_cp)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2

        overall = 0
        for tname, jar_path in targets:
            rc = run_target(tname, jar_path, apply, java_exe, asm_cp, classes_dir, work_dir)
            if rc == 2:
                return 2
            if rc == 1:
                overall = 1
        return overall


if __name__ == "__main__":
    raise SystemExit(main())
