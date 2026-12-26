#!/usr/bin/env python3
"""Wave 6 (MC 26.4 / NeoForge 26.4.0.32-beta) Create-Suite & Tinkers-Suite JEI optimizer.

Deterministic, idempotent OW2 ASM 9.x patcher supporting --check and --apply:
  mods/Create-Suite-26.4.jar
  mods/Tinkers-Suite-26.4.jar

Create-Suite-26.4.jar (leaves OalgoCreateJeiPerf.class and all v21 check anchors untouched):
  1. Synthesize com/simibubi/create/compat/jei/OalgoCreateJeiPerfW6:
     - getItemsFast(Ingredient): direct HolderSet<Item> loop for non-custom ingredients
       (eliminates Stream + lambda + toArray allocations across 14,406 stonecutting recipes),
       falling back to CreateRecipeHelper.oalgo$getItemsImpl for custom ingredients and
       OalgoCreateRecipeTagGuard.resolveUnboundItems for unbound tags.
     - matchIngredientsFast(Ingredient, Ingredient): direct HolderSet<Item> identity/value
       comparison for non-custom ingredients (zero ItemStack[] allocations).
     - matchAllIngredientsList(List<Ingredient>): checks size without NonNullList.copyOf.
     - getFluidKey(Fluid), getItemKey(Item), ingredientFromStackCached(ItemStack):
       ConcurrentHashMap caches for immutable registry keys and plain-item Ingredients.
     - canFillSimulate(ResourceHandler, FluidStack): runs TransferHelper.fill(..., true)
       against the already-open FluidHandler before copying ItemStack/ItemAccess.
  2. CreateRecipeHelper.getItems -> rename original untouched to oalgo$getItemsImpl + wrapper.
  3. ItemHelper.matchIngredients -> delegate to OalgoCreateJeiPerfW6.matchIngredientsFast.
  4. MechanicalPressBlockEntity.canCompress -> check size 4 or 9 before matching, no copyOf.
  5. SpoutCategory.consumeRecipes -> simulate fill before stack.copy()/ItemAccess, cache
     item/fluid registry keys and plain-item Ingredients, use FluidStack.copyWithAmount(1000)
     on match. Preserves all v21 OalgoCreateJeiPerf calls and both oalgo$forStack calls.
  6. Synthesize plus/dragons/createdragonsplus/integration/jei/OalgoCdpJeiPerf:
     - Level+RecipeMap+DyeVariantRegistry weak-ref cache (returns defensive ArrayList copy).
     - Item -> dye index map with long bitmask (safe fallback to full list for custom
       ingredients, >32-value tags, or >64 dye variants) in exact registry order.
  7. FanColoringCategory.getAllRecipes -> rename original untouched to oalgo$getAllRecipesImpl,
     replace both DyeVariantRegistry.all() calls with OalgoCdpJeiPerf.candidateDyes(ings),
     and wrap with cache lookup/store (AutomatedColoringCategory reuses it automatically).

Tinkers-Suite-26.4.jar:
  1. Synthesize slimeknights/tconstruct/library/recipe/tinkerstation/building/OalgoTconJeiPerf:
     - getMaterialsWithStats(Collection, IMaterialRegistry, MaterialStatsId) cache keyed by
       weak refs to (registry, visibleMaterials, visibleSize), eliminating repeated
       stream-filter scans over all visible materials per (tool, part slot).
  2. ToolMaterialSwappingRecipe: use OalgoTconJeiPerf.getMaterialsWithStats in
     lambda$getRecipes$0 and drop redundant .copy() after ToolStack.createStack() in
     lambda$getRecipes$0 and lambda$getRecipes$4.
  3. TinkerStationPartSwapping: use OalgoTconJeiPerf.getMaterialsWithStats in
     lambda$getRecipes$2 and drop redundant .copy() after withMaterial() in
     lambda$getRecipes$2 and lambda$getRecipes$5.

Note on Create disconnect payloads and Tinkers log lines:
  - Client disconnect payload race (create:clientbound_chain_conveyor, create:server_speed)
    is addressed centrally in the client disconnect queue; no Create-Suite edit needed.
  - "Added recipe category decorator:" INFO spam is logged by JEI's AdvancedRegistration,
    outside Create-Suite and Tinkers-Suite.

Usage:
  py port/tools/patch_w6_jei_create_tcon_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_w6_jei_create_tcon_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tools, is_signature_entry, verify_zip_integrity

CREATE_JAR = "Create-Suite-26.4.jar"
TINKERS_JAR = "Tinkers-Suite-26.4.jar"
TARGET_SET = {CREATE_JAR, TINKERS_JAR}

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
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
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

public final class W6JeiCreateTconPatcher {
    private static final String CREATE_JAR = "Create-Suite-26.4.jar";
    private static final String TINKERS_JAR = "Tinkers-Suite-26.4.jar";

    private static final int RC_OK = 0;
    private static final int RC_PENDING = 1;
    private static final int RC_ERROR = 2;

    // Common MC / Java types
    private static final String OBJ = "java/lang/Object";
    private static final String LIST = "java/util/List";
    private static final String COLL = "java/util/Collection";
    private static final String ITER = "java/util/Iterator";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String HASH_MAP = "java/util/HashMap";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String WEAK_REF = "java/lang/ref/WeakReference";
    private static final String OPT = "java/util/Optional";
    private static final String COLLECTIONS = "java/util/Collections";

    private static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    private static final String IS = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String FLUID = "net/minecraft/world/level/material/Fluid";
    private static final String FS = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String RH = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String IDENT = "net/minecraft/resources/Identifier";
    private static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    private static final String CRAFTING_RECIPE = "net/minecraft/world/item/crafting/CraftingRecipe";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String DCP = "net/minecraft/core/component/DataComponentPatch";

    // Create / CDP types
    private static final String C_PERF_W6 = "com/simibubi/create/compat/jei/OalgoCreateJeiPerfW6";
    private static final String C_CRH = "com/simibubi/create/foundation/data/datagen/CreateRecipeHelper";
    private static final String C_TAG_GUARD = "com/simibubi/create/foundation/recipe/trie/OalgoCreateRecipeTagGuard";
    private static final String C_ITEM_HELPER = "com/simibubi/create/foundation/item/ItemHelper";
    private static final String C_PRESS_BE = "com/simibubi/create/content/kinetics/press/MechanicalPressBlockEntity";
    private static final String C_SPOUT = "com/simibubi/create/compat/jei/category/SpoutCategory";
    private static final String C_TH = "com/simibubi/create/foundation/transfer/TransferHelper";
    private static final String C_ROH = "net/createmod/catnip/api/registry/RegisteredObjectsHelper";
    private static final String C_ALL_CFG = "com/simibubi/create/infrastructure/config/AllConfigs";
    private static final String C_CSERVER = "com/simibubi/create/infrastructure/config/CServer";
    private static final String C_CRECIPES = "com/simibubi/create/infrastructure/config/CRecipes";
    private static final String C_CFG_BOOL = "com/simibubi/create/infrastructure/config/ConfigBase$ConfigBool";

    private static final String CDP_PERF = "plus/dragons/createdragonsplus/integration/jei/OalgoCdpJeiPerf";
    private static final String CDP_FAN = "plus/dragons/createdragonsplus/integration/jei/category/FanColoringCategory";
    private static final String CDP_PLUGIN = "plus/dragons/createdragonsplus/integration/jei/CDPJeiPlugin";
    private static final String CDP_DYE = "plus/dragons/createdragonsplus/common/fluids/dye/DyeVariant";
    private static final String CDP_DYE_REG = "plus/dragons/createdragonsplus/common/fluids/dye/DyeVariantRegistry";

    // Tinkers types
    private static final String T_PERF = "slimeknights/tconstruct/library/recipe/tinkerstation/building/OalgoTconJeiPerf";
    private static final String T_TOOL_SWAP = "slimeknights/tconstruct/library/recipe/tinkerstation/building/ToolMaterialSwappingRecipe";
    private static final String T_PART_SWAP = "slimeknights/tconstruct/tables/recipe/TinkerStationPartSwapping";
    private static final String T_MAT_REG = "slimeknights/tconstruct/library/materials/IMaterialRegistry";
    private static final String T_MAT_STATS_ID = "slimeknights/tconstruct/library/materials/stats/MaterialStatsId";
    private static final String T_MAT_ID = "slimeknights/tconstruct/library/materials/definition/MaterialId";
    private static final String T_IMAT = "slimeknights/tconstruct/library/materials/definition/IMaterial";
    private static final String T_TOOL_PART = "slimeknights/tconstruct/library/tools/part/IToolPart";
    private static final String T_TOOL_STACK = "slimeknights/tconstruct/library/tools/nbt/ToolStack";
    private static final String T_MAT_SWAP = "slimeknights/tconstruct/library/recipe/tinkerstation/building/MaterialSwappingRecipe";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: W6JeiCreateTconPatcher <check|apply> <jar>...");
            System.exit(RC_ERROR);
        }
        String mode = args[0];
        if (!"check".equals(mode) && !"apply".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(RC_ERROR);
        }
        boolean apply = "apply".equals(mode);
        boolean anyPending = false;
        boolean anyError = false;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String name = jarPath.getFileName().toString();
            int rc;
            if (CREATE_JAR.equals(name)) {
                rc = processCreateJar(jarPath, apply);
            } else if (TINKERS_JAR.equals(name)) {
                rc = processTinkersJar(jarPath, apply);
            } else {
                continue;
            }
            if (rc == RC_PENDING) anyPending = true;
            else if (rc == RC_ERROR) anyError = true;
        }
        if (anyError) System.exit(RC_ERROR);
        if (anyPending) System.exit(RC_PENDING);
        System.exit(RC_OK);
    }

    // -------------------------------------------------------------------------
    // Jar processing
    // -------------------------------------------------------------------------
    private static int processCreateJar(Path jarPath, boolean apply) throws Exception {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int pending = 0;
        boolean hasSignatures = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSignatures = hasSignatureEntries(zf);

            byte[] perfBytes = buildCreatePerfW6Bytes();
            verifyClassBytes(C_PERF_W6, perfBytes);
            pending += checkSynthEntry(zf, C_PERF_W6 + ".class", perfBytes, apply, replacements);

            byte[] cdpPerfBytes = buildCdpPerfBytes();
            verifyClassBytes(CDP_PERF, cdpPerfBytes);
            pending += checkSynthEntry(zf, CDP_PERF + ".class", cdpPerfBytes, apply, replacements);

            int r;
            r = checkOrPatchClass(zf, C_CRH + ".class", W6JeiCreateTconPatcher::patchCreateRecipeHelper, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;

            r = checkOrPatchClass(zf, C_ITEM_HELPER + ".class", W6JeiCreateTconPatcher::patchItemHelper, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;

            r = checkOrPatchClass(zf, C_PRESS_BE + ".class", W6JeiCreateTconPatcher::patchMechanicalPressBE, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;

            r = checkOrPatchClass(zf, C_SPOUT + ".class", W6JeiCreateTconPatcher::patchSpoutCategory, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;

            r = checkOrPatchClass(zf, CDP_FAN + ".class", W6JeiCreateTconPatcher::patchFanColoringCategory, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;
        }

        if (!apply) {
            if (pending == 0) {
                System.out.println("CHECK_OK: " + CREATE_JAR + " (all 7 classes patched)");
                return RC_OK;
            }
            System.out.println("CHECK_PENDING: " + CREATE_JAR + " (pending=" + pending + ")");
            return RC_PENDING;
        }
        if (replacements.isEmpty() && !hasSignatures) {
            System.out.println("ALREADY_PATCHED: " + CREATE_JAR);
            return RC_OK;
        }
        rewriteJar(jarPath, replacements, hasSignatures);
        System.out.println("PATCHED: " + CREATE_JAR + " (changed=" + replacements.size() + ")");
        return RC_OK;
    }

    private static int processTinkersJar(Path jarPath, boolean apply) throws Exception {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int pending = 0;
        boolean hasSignatures = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSignatures = hasSignatureEntries(zf);

            byte[] perfBytes = buildTconPerfBytes();
            verifyClassBytes(T_PERF, perfBytes);
            pending += checkSynthEntry(zf, T_PERF + ".class", perfBytes, apply, replacements);

            int r;
            r = checkOrPatchClass(zf, T_TOOL_SWAP + ".class", W6JeiCreateTconPatcher::patchToolMaterialSwapping, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;

            r = checkOrPatchClass(zf, T_PART_SWAP + ".class", W6JeiCreateTconPatcher::patchTinkerStationPartSwapping, apply, replacements);
            if (r == RC_ERROR) return RC_ERROR;
            pending += r;
        }

        if (!apply) {
            if (pending == 0) {
                System.out.println("CHECK_OK: " + TINKERS_JAR + " (all 3 classes patched)");
                return RC_OK;
            }
            System.out.println("CHECK_PENDING: " + TINKERS_JAR + " (pending=" + pending + ")");
            return RC_PENDING;
        }
        if (replacements.isEmpty() && !hasSignatures) {
            System.out.println("ALREADY_PATCHED: " + TINKERS_JAR);
            return RC_OK;
        }
        rewriteJar(jarPath, replacements, hasSignatures);
        System.out.println("PATCHED: " + TINKERS_JAR + " (changed=" + replacements.size() + ")");
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Create-Suite: synthesize OalgoCreateJeiPerfW6
    // -------------------------------------------------------------------------
    private static byte[] buildCreatePerfW6Bytes() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = C_PERF_W6;
        cn.superName = OBJ;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "EMPTY_ITEMS", "[L" + IS + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "FLUID_KEY_CACHE", "L" + CHM + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "ITEM_KEY_CACHE", "L" + CHM + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "ITEM_ING_CACHE", "L" + CHM + ";", null, null));

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // static <clinit>()
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(Opcodes.ICONST_0));
        clinit.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, IS));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_PERF_W6, "EMPTY_ITEMS", "[L" + IS + ";"));
        for (String f : new String[]{"FLUID_KEY_CACHE", "ITEM_KEY_CACHE", "ITEM_ING_CACHE"}) {
            clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, CHM));
            clinit.instructions.add(new InsnNode(Opcodes.DUP));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, C_PERF_W6, f, "L" + CHM + ";"));
        }
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        cn.methods.add(buildGetItemsFast());
        cn.methods.add(buildMatchIngredientsFast());
        cn.methods.add(buildMatchAllIngredientsList());
        cn.methods.add(buildGetCachedKey("getFluidKey", FLUID, "FLUID_KEY_CACHE"));
        cn.methods.add(buildGetCachedKey("getItemKey", ITEM, "ITEM_KEY_CACHE"));
        cn.methods.add(buildIngredientFromStackCached());
        cn.methods.add(buildCanFillSimulate());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // public static ItemStack[] getItemsFast(Ingredient ing)
    private static MethodNode buildGetItemsFast() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "getItemsFast", "(L" + ING + ";)[L" + IS + ";", null, null
        );
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchUoe = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        LabelNode lCustom = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchUoe, "java/lang/UnsupportedOperationException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));

        mn.instructions.add(lTryStart);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "isCustom", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCustom));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "getValues", "()L" + HOLDER_SET + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C_PERF_W6, "EMPTY_ITEMS", "[L" + IS + ";"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lNonEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{ING, HOLDER_SET, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, IS));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{ING, HOLDER_SET, Opcodes.INTEGER, "[L" + IS + ";", Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, IS));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "get", "(I)L" + HOLDER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IS, "<init>", "(L" + HOLDER + ";)V", false));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));
        mn.instructions.add(new IincInsnNode(4, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lDone);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{ING, HOLDER_SET, Opcodes.INTEGER, "[L" + IS + ";", Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(lTryEnd);
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCatchUoe);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 1, new Object[]{"java/lang/UnsupportedOperationException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_TAG_GUARD, "resolveUnboundItems", "(L" + ING + ";)[L" + IS + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCatchIse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 1, new Object[]{"java/lang/IllegalStateException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_TAG_GUARD, "resolveUnboundItems", "(L" + ING + ";)[L" + IS + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCustom);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CRH, "oalgo$getItemsImpl", "(L" + ING + ";)[L" + IS + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // public static boolean matchIngredientsFast(Ingredient a, Ingredient b)
    private static MethodNode buildMatchIngredientsFast() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "matchIngredientsFast", "(L" + ING + ";L" + ING + ";)Z", null, null
        );
        LabelNode lNotSame = new LabelNode();
        LabelNode lBothNonNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchUoe = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lDiffSet = new LabelNode();
        LabelNode lFastLoop = new LabelNode();
        LabelNode lFastTrue = new LabelNode();
        LabelNode lFbDiff = new LabelNode();
        LabelNode lFbLoop = new LabelNode();
        LabelNode lFbTrue = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchUoe, "java/lang/UnsupportedOperationException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));

        // if (a == b) return true;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotSame));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // if (a == null || b == null) return false;
        mn.instructions.add(lNotSame);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ING, ING}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lBothNonNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lTryStart));
        mn.instructions.add(lBothNonNull);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ING, ING}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // if (!a.isCustom() && !b.isCustom()) { HolderSet compare }
        mn.instructions.add(lTryStart);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ING, ING}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "isCustom", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "isCustom", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFallback));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "getValues", "()L" + HOLDER_SET + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "getValues", "()L" + HOLDER_SET + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDiffSet));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lDiffSet);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{ING, ING, HOLDER_SET, HOLDER_SET}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        LabelNode lFastLenOk = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lFastLenOk));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFastLenOk);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{ING, ING, HOLDER_SET, HOLDER_SET, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));

        mn.instructions.add(lFastLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{ING, ING, HOLDER_SET, HOLDER_SET, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFastTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "get", "(I)L" + HOLDER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "get", "(I)L" + HOLDER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        LabelNode lFastNext = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lFastNext));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFastNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{ING, ING, HOLDER_SET, HOLDER_SET, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(5, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lFastLoop));

        mn.instructions.add(lFastTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{ING, ING, HOLDER_SET, HOLDER_SET, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(lTryEnd);
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lCatchUoe);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ING, ING}, 1, new Object[]{"java/lang/UnsupportedOperationException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lFallback));

        mn.instructions.add(lCatchIse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ING, ING}, 1, new Object[]{"java/lang/IllegalStateException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        // Fallback via CreateRecipeHelper.getItems
        mn.instructions.add(lFallback);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{ING, ING}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CRH, "getItems", "(L" + ING + ";)[L" + IS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CRH, "getItems", "(L" + ING + ";)[L" + IS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFbDiff));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFbDiff);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{ING, ING, "[L" + IS + ";", "[L" + IS + ";"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        LabelNode lFbLenOk = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lFbLenOk));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFbLenOk);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{ING, ING, "[L" + IS + ";", "[L" + IS + ";"}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

        mn.instructions.add(lFbLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{ING, ING, "[L" + IS + ";", "[L" + IS + ";", Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFbTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IS, "isSameItem", "(L" + IS + ";L" + IS + ";)Z", false));
        LabelNode lFbNext = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFbNext));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFbNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{ING, ING, "[L" + IS + ";", "[L" + IS + ";", Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(4, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lFbLoop));

        mn.instructions.add(lFbTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{ING, ING, "[L" + IS + ";", "[L" + IS + ";", Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // public static boolean matchAllIngredientsList(List list)
    private static MethodNode buildMatchAllIngredientsList() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "matchAllIngredientsList", "(L" + LIST + ";)Z", null, null
        );
        LabelNode lCheckLoop = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lTrue = new LabelNode();
        LabelNode lNext = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCheckLoop));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lCheckLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIST, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));

        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LIST, Opcodes.INTEGER, ING, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_PERF_W6, "matchIngredientsFast", "(L" + ING + ";L" + ING + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LIST, Opcodes.INTEGER, ING, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(3, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LIST, Opcodes.INTEGER, ING, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // public static Identifier getFluidKey(Fluid) / getItemKey(Item)
    private static MethodNode buildGetCachedKey(String methodName, String argType, String cacheField) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            methodName, "(L" + argType + ";)L" + IDENT + ";", null, null
        );
        LabelNode lMiss = new LabelNode();
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C_PERF_W6, cacheField, "L" + CHM + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENT));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lMiss);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{argType, IDENT}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_ROH, "getKeyOrThrow", "(L" + argType + ";)L" + IDENT + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C_PERF_W6, cacheField, "L" + CHM + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // public static Ingredient ingredientFromStackCached(ItemStack stack)
    private static MethodNode buildIngredientFromStackCached() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "ingredientFromStackCached", "(L" + IS + ";)L" + ING + ";", null, null
        );
        LabelNode lFallback = new LabelNode();
        LabelNode lMiss = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getComponentsPatch", "()L" + DCP + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DCP, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getItem", "()L" + ITEM + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C_PERF_W6, "ITEM_ING_CACHE", "L" + CHM + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lMiss);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{IS, ITEM, ING}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CRH, "ingredientFromStack", "(L" + IS + ";)L" + ING + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C_PERF_W6, "ITEM_ING_CACHE", "L" + CHM + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lFallback);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{IS}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CRH, "ingredientFromStack", "(L" + IS + ";)L" + ING + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // public static boolean canFillSimulate(ResourceHandler fhi, FluidStack fluid)
    private static MethodNode buildCanFillSimulate() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "canFillSimulate", "(L" + RH + ";L" + FS + ";)Z", null, null
        );
        LabelNode lCopy = new LabelNode();
        LabelNode lReady = new LabelNode();
        LabelNode lFalse = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS, "getAmount", "()I", false));
        mn.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCopy));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lReady));

        mn.instructions.add(lCopy);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RH, FS}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS, "copyWithAmount", "(I)L" + FS + ";", false));

        mn.instructions.add(lReady);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RH, FS}, 1, new Object[]{FS}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_TH, "fill", "(L" + RH + ";L" + FS + ";Z)I", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFalse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{RH, FS, FS}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // -------------------------------------------------------------------------
    // Create-Suite: synthesize OalgoCdpJeiPerf
    // -------------------------------------------------------------------------
    private static byte[] buildCdpPerfBytes() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = CDP_PERF;
        cn.superName = OBJ;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedLevelRef", "L" + WEAK_REF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedMapRef", "L" + WEAK_REF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedDyesRef", "L" + LIST + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedRecipes", "L" + LIST + ";", null, null));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "indexDyesRef", "L" + LIST + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "indexDyesArr", "[L" + CDP_DYE + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "indexByItem", "L" + HASH_MAP + ";", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        cn.methods.add(buildCdpGetCachedRecipes());
        cn.methods.add(buildCdpCacheRecipes());
        cn.methods.add(buildCdpEnsureDyeIndex());
        cn.methods.add(buildCdpCandidateDyes());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildCdpGetCachedRecipes() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "getCachedRecipes", "(L" + LEVEL + ";L" + RECIPE_MAP + ";)L" + LIST + ";", null, null
        );
        LabelNode lMiss = new LabelNode();
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "cachedRecipes", "L" + LIST + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "cachedLevelRef", "L" + WEAK_REF + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lMiss));

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "cachedMapRef", "L" + WEAK_REF + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lMiss));

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "cachedDyesRef", "L" + LIST + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_DYE_REG, "all", "()L" + LIST + ";", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lMiss));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLL + ";)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lMiss);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LEVEL, RECIPE_MAP}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildCdpCacheRecipes() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "cacheRecipes", "(L" + LEVEL + ";L" + RECIPE_MAP + ";L" + LIST + ";)V", null, null
        );
        LabelNode lRet = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(L" + COLL + ";)V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "cachedRecipes", "L" + LIST + ";"));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "cachedLevelRef", "L" + WEAK_REF + ";"));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "cachedMapRef", "L" + WEAK_REF + ";"));

        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_DYE_REG, "all", "()L" + LIST + ";", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "cachedDyesRef", "L" + LIST + ";"));

        mn.instructions.add(lRet);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{LEVEL, RECIPE_MAP, LIST}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // private static synchronized void ensureDyeIndex(List all)
    private static MethodNode buildCdpEnsureDyeIndex() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "ensureDyeIndex", "(L" + LIST + ";)V", null, null
        );
        // locals: 0=all, 1=n, 2=arr, 3=map, 4=i, 5=dv, 6=stack, 7=item, 8=prevArr, 9=newArr
        LabelNode lBuild = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lHasPrev = new LabelNode();
        LabelNode lStore = new LabelNode();

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "indexDyesRef", "L" + LIST + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBuild));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "indexByItem", "L" + HASH_MAP + ";"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.add(lBuild);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LIST}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, CDP_DYE));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, HASH_MAP));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HASH_MAP, "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{LIST, Opcodes.INTEGER, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CDP_DYE));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.AASTORE));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CDP_DYE, "dyeItemStack", "()L" + IS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getItem", "()L" + ITEM + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasPrev));

        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.IASTORE));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));

        mn.instructions.add(lHasPrev);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{LIST, Opcodes.INTEGER, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.INTEGER, CDP_DYE, IS, ITEM, "[I"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", "([II)[I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.IASTORE));

        mn.instructions.add(lStore);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{LIST, Opcodes.INTEGER, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.INTEGER, CDP_DYE, IS, ITEM, "[I", "[I"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{LIST, Opcodes.INTEGER, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(4, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lDone);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{LIST, Opcodes.INTEGER, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "indexDyesArr", "[L" + CDP_DYE + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "indexByItem", "L" + HASH_MAP + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CDP_PERF, "indexDyesRef", "L" + LIST + ";"));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // public static List candidateDyes(List ings)
    private static MethodNode buildCdpCandidateDyes() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "candidateDyes", "(L" + LIST + ";)L" + LIST + ";", null, null
        );
        // locals: 0=ings, 1=all, 2=arr, 3=byItem, 4..5=mask(long), 6=i, 7=ingCount, 8=ing, 9=vs, 10=vsLen, 11=j, 12=idxs, 13=k
        LabelNode lHaveLen = new LabelNode();
        LabelNode lRetEmpty = new LabelNode();
        LabelNode lIndexed = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchUoe = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        LabelNode lIngLoop = new LabelNode();
        LabelNode lIngDone = new LabelNode();
        LabelNode lVsLoop = new LabelNode();
        LabelNode lIdxLoop = new LabelNode();
        LabelNode lVsNext = new LabelNode();
        LabelNode lIngNext = new LabelNode();
        LabelNode lCollect = new LabelNode();
        LabelNode lCollectLoop = new LabelNode();
        LabelNode lCollectNext = new LabelNode();
        LabelNode lCollectDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchUoe, "java/lang/UnsupportedOperationException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));

        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_DYE_REG, "all", "()L" + LIST + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetEmpty));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lHaveLen));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lHaveLen);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIST, LIST}, 0, new Object[0]));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "indexDyesRef", "L" + LIST + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lIndexed));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_PERF, "ensureDyeIndex", "(L" + LIST + ";)V", false));

        mn.instructions.add(lIndexed);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIST, LIST}, 0, new Object[0]));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "indexDyesArr", "[L" + CDP_DYE + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CDP_PERF, "indexByItem", "L" + HASH_MAP + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetEmpty));

        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 4));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));

        mn.instructions.add(lTryStart);
        mn.instructions.add(lIngLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lIngDone));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "isCustom", "()Z", false));
        LabelNode lNotCustom = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotCustom));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lNotCustom);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ING}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "getValues", "()L" + HOLDER_SET + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        LabelNode lVsLenOk = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lVsLenOk));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lVsLenOk);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ING, HOLDER_SET, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));

        mn.instructions.add(lVsLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ING, HOLDER_SET, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lIngNext));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "get", "(I)L" + HOLDER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HASH_MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lVsNext));

        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 13));
        mn.instructions.add(lIdxLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ING, HOLDER_SET, Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lVsNext));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
        mn.instructions.add(new InsnNode(Opcodes.IALOAD));
        mn.instructions.add(new InsnNode(Opcodes.LSHL));
        mn.instructions.add(new InsnNode(Opcodes.LOR));
        mn.instructions.add(new VarInsnNode(Opcodes.LSTORE, 4));
        mn.instructions.add(new IincInsnNode(13, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIdxLoop));

        mn.instructions.add(lVsNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ING, HOLDER_SET, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(11, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lVsLoop));

        mn.instructions.add(lIngNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(6, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIngLoop));

        mn.instructions.add(lIngDone);
        mn.instructions.add(lTryEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCollect));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCollect);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "bitCount", "(J)I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));

        mn.instructions.add(lCollectLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCollectDone));
        mn.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new InsnNode(Opcodes.LSHL));
        mn.instructions.add(new InsnNode(Opcodes.LAND));
        mn.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.LCMP));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCollectNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lCollectNext);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new IincInsnNode(9, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCollectLoop));

        mn.instructions.add(lCollectDone);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{LIST, LIST, "[L" + CDP_DYE + ";", HASH_MAP, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCatchUoe);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIST, LIST}, 1, new Object[]{"java/lang/UnsupportedOperationException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCatchIse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIST, LIST}, 1, new Object[]{"java/lang/IllegalStateException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lRetEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LIST, LIST}, 0, new Object[0]));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // -------------------------------------------------------------------------
    // Create-Suite: patchers
    // -------------------------------------------------------------------------
    private static int patchCreateRecipeHelper(ClassNode cn, boolean apply) {
        String desc = "(L" + ING + ";)[L" + IS + ";";
        MethodNode mImpl = findMethod(cn, "oalgo$getItemsImpl", desc);
        MethodNode mOrig = findMethod(cn, "getItems", desc);
        if (mOrig == null) {
            System.err.println("PRECOND_FAIL: CreateRecipeHelper.getItems missing");
            return RC_ERROR;
        }
        if (mImpl != null && callsOwnerMethod(mOrig, C_PERF_W6, "getItemsFast")) return RC_OK;
        if (mImpl != null) {
            System.err.println("PRECOND_FAIL: CreateRecipeHelper partially patched");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        mOrig.name = "oalgo$getItemsImpl";
        mOrig.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getItems", desc, null, null);
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_PERF_W6, "getItemsFast", desc, false));
        wrapper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrapper);
        return RC_PENDING;
    }

    private static int patchItemHelper(ClassNode cn, boolean apply) {
        String desc = "(L" + ING + ";L" + ING + ";)Z";
        MethodNode mn = findMethod(cn, "matchIngredients", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ItemHelper.matchIngredients missing");
            return RC_ERROR;
        }
        if (callsOwnerMethod(mn, C_PERF_W6, "matchIngredientsFast")) return RC_OK;
        if (!callsOwnerMethod(mn, C_CRH, "getItems")) {
            System.err.println("PRECOND_FAIL: ItemHelper.matchIngredients unexpected body");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_PERF_W6, "matchIngredientsFast", desc, false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return RC_PENDING;
    }

    private static int patchMechanicalPressBE(ClassNode cn, boolean apply) {
        String desc = "(L" + RECIPE + ";)Z";
        MethodNode mn = findMethod(cn, "canCompress", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: MechanicalPressBlockEntity.canCompress missing");
            return RC_ERROR;
        }
        if (callsOwnerMethod(mn, C_PERF_W6, "matchAllIngredientsList")) return RC_OK;
        if (!callsOwnerMethod(mn, "net/minecraft/core/NonNullList", "copyOf")) {
            System.err.println("PRECOND_FAIL: MechanicalPressBlockEntity.canCompress unexpected body");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lFalse = new LabelNode();
        LabelNode lCheckCfg = new LabelNode();
        LabelNode lCheckSize = new LabelNode();
        LabelNode lMatch = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, CRAFTING_RECIPE));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        mn.instructions.add(lCheckCfg);
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_ALL_CFG, "server", "()L" + C_CSERVER + ";", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C_CSERVER, "recipes", "L" + C_CRECIPES + ";"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C_CRECIPES, "allowShapedSquareInPress", "L" + C_CFG_BOOL + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_CFG_BOOL, "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        mn.instructions.add(lCheckSize);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CRH, "getIngredients", "(L" + RECIPE + ";)L" + LIST + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lMatch));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));

        mn.instructions.add(lMatch);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{RECIPE, LIST, Opcodes.INTEGER}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_PERF_W6, "matchAllIngredientsList", "(L" + LIST + ";)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lFalse);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RECIPE}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return RC_PENDING;
    }

    private static int patchSpoutCategory(ClassNode cn, boolean apply) {
        String desc = "(Ljava/util/function/Consumer;Lmezz/jei/api/runtime/IIngredientManager;)V";
        MethodNode mn = findMethod(cn, "consumeRecipes", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: SpoutCategory.consumeRecipes missing");
            return RC_ERROR;
        }
        boolean hasSim = callsOwnerMethod(mn, C_PERF_W6, "canFillSimulate");
        boolean hasFluidKey = callsOwnerMethod(mn, C_PERF_W6, "getFluidKey");
        boolean hasItemKey = callsOwnerMethod(mn, C_PERF_W6, "getItemKey");
        boolean hasIng = callsOwnerMethod(mn, C_PERF_W6, "ingredientFromStackCached");
        if (hasSim && hasFluidKey && hasItemKey && hasIng) return RC_OK;
        if (hasSim || hasFluidKey || hasItemKey || hasIng) {
            System.err.println("PRECOND_FAIL: SpoutCategory partially patched");
            return RC_ERROR;
        }

        // Find inner fluid loop header label (immediately before aload 8; invokeinterface Iterator.hasNext)
        LabelNode fluidLoopLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 8) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode && "hasNext".equals(((MethodInsnNode) nxt).name)) {
                    for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof LabelNode) { fluidLoopLabel = (LabelNode) p; break; }
                    }
                    break;
                }
            }
        }

        // Find `aload 4; invokevirtual ItemStack.copy(); astore 10`
        AbstractInsnNode copyAnchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 4) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof MethodInsnNode && IS.equals(((MethodInsnNode) n1).owner) && "copy".equals(((MethodInsnNode) n1).name)
                        && n2 instanceof VarInsnNode && n2.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) n2).var == 10) {
                    copyAnchor = n;
                    break;
                }
            }
        }

        // Find `aload 9; invokevirtual FluidStack.copy(); astore 13; aload 13; sipush 1000; invokevirtual FluidStack.setAmount(I)V`
        AbstractInsnNode fs0 = null, fs1 = null, fs2 = null, fs3 = null, fs4 = null, fs5 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 9) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                if (n1 instanceof MethodInsnNode && FS.equals(((MethodInsnNode) n1).owner) && "copy".equals(((MethodInsnNode) n1).name)
                        && n2 instanceof VarInsnNode && n2.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) n2).var == 13
                        && n3 instanceof VarInsnNode && n3.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n3).var == 13
                        && n4 instanceof IntInsnNode && n4.getOpcode() == Opcodes.SIPUSH && ((IntInsnNode) n4).operand == 1000
                        && n5 instanceof MethodInsnNode && FS.equals(((MethodInsnNode) n5).owner) && "setAmount".equals(((MethodInsnNode) n5).name)) {
                    fs0 = n; fs1 = n1; fs2 = n2; fs3 = n3; fs4 = n4; fs5 = n5;
                    break;
                }
            }
        }

        MethodInsnNode ingCall = findMethodCall(mn, C_CRH, "ingredientFromStack", "(L" + IS + ";)L" + ING + ";");
        MethodInsnNode itemKeyCall = findMethodCall(mn, C_ROH, "getKeyOrThrow", "(L" + ITEM + ";)L" + IDENT + ";");
        MethodInsnNode fluidKeyCall = findMethodCall(mn, C_ROH, "getKeyOrThrow", "(L" + FLUID + ";)L" + IDENT + ";");

        if (fluidLoopLabel == null || copyAnchor == null || fs0 == null || ingCall == null || itemKeyCall == null || fluidKeyCall == null) {
            System.err.println("PRECOND_FAIL: SpoutCategory anchors missing");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        // 1. Simulate fill on already-open fhi (local 5) before copying stack/ItemAccess
        InsnList simCheck = new InsnList();
        simCheck.add(new VarInsnNode(Opcodes.ALOAD, 5));
        simCheck.add(new VarInsnNode(Opcodes.ALOAD, 9));
        simCheck.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_PERF_W6, "canFillSimulate", "(L" + RH + ";L" + FS + ";)Z", false));
        simCheck.add(new JumpInsnNode(Opcodes.IFEQ, fluidLoopLabel));
        mn.instructions.insertBefore(copyAnchor, simCheck);

        // 2. Replace fluid.copy() + setAmount(1000) with fluid.copyWithAmount(1000)
        InsnList copyWithAmt = new InsnList();
        copyWithAmt.add(new VarInsnNode(Opcodes.ALOAD, 9));
        copyWithAmt.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        copyWithAmt.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS, "copyWithAmount", "(I)L" + FS + ";", false));
        copyWithAmt.add(new VarInsnNode(Opcodes.ASTORE, 13));
        mn.instructions.insertBefore(fs0, copyWithAmt);
        mn.instructions.remove(fs0);
        mn.instructions.remove(fs1);
        mn.instructions.remove(fs2);
        mn.instructions.remove(fs3);
        mn.instructions.remove(fs4);
        mn.instructions.remove(fs5);

        // 3. Cached registry keys + plain-item Ingredient
        ingCall.owner = C_PERF_W6;
        ingCall.name = "ingredientFromStackCached";
        itemKeyCall.owner = C_PERF_W6;
        itemKeyCall.name = "getItemKey";
        fluidKeyCall.owner = C_PERF_W6;
        fluidKeyCall.name = "getFluidKey";
        return RC_PENDING;
    }

    private static int patchFanColoringCategory(ClassNode cn, boolean apply) {
        String desc = "()L" + LIST + ";";
        MethodNode mImpl = findMethod(cn, "oalgo$getAllRecipesImpl", desc);
        MethodNode mOrig = findMethod(cn, "getAllRecipes", desc);
        if (mOrig == null) {
            System.err.println("PRECOND_FAIL: FanColoringCategory.getAllRecipes missing");
            return RC_ERROR;
        }
        if (mImpl != null && callsOwnerMethod(mOrig, CDP_PERF, "getCachedRecipes") && callsOwnerMethod(mImpl, CDP_PERF, "candidateDyes")) {
            return RC_OK;
        }
        if (mImpl != null) {
            System.err.println("PRECOND_FAIL: FanColoringCategory partially patched");
            return RC_ERROR;
        }

        List<MethodInsnNode> allCalls = new ArrayList<>();
        for (AbstractInsnNode n = mOrig.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (CDP_DYE_REG.equals(mi.owner) && "all".equals(mi.name) && ("()L" + LIST + ";").equals(mi.desc)) {
                    allCalls.add(mi);
                }
            }
        }
        if (allCalls.size() != 2) {
            System.err.println("PRECOND_FAIL: FanColoringCategory expected 2 DyeVariantRegistry.all() calls, got " + allCalls.size());
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        // Replace both DyeVariantRegistry.all() calls with OalgoCdpJeiPerf.candidateDyes(ings /* local 6 */)
        for (MethodInsnNode mi : allCalls) {
            mOrig.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 6));
            mi.owner = CDP_PERF;
            mi.name = "candidateDyes";
            mi.desc = "(L" + LIST + ";)L" + LIST + ";";
        }
        mOrig.name = "oalgo$getAllRecipesImpl";
        mOrig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        // Add caching wrapper getAllRecipes()
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getAllRecipes", desc, null, null);
        LabelNode lMiss = new LabelNode();
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_PLUGIN, "getLevel", "()L" + LEVEL + ";", false));
        wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_PLUGIN, "getRecipeManager", "()L" + RECIPE_MAP + ";", false));
        wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_PERF, "getCachedRecipes", "(L" + LEVEL + ";L" + RECIPE_MAP + ";)L" + LIST + ";", false));
        wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrap.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrap.instructions.add(new InsnNode(Opcodes.ARETURN));

        wrap.instructions.add(lMiss);
        wrap.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{LEVEL, RECIPE_MAP, LIST}, 0, new Object[0]));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_FAN, "oalgo$getAllRecipesImpl", desc, false));
        wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CDP_PERF, "cacheRecipes", "(L" + LEVEL + ";L" + RECIPE_MAP + ";L" + LIST + ";)V", false));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrap.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrap);
        return RC_PENDING;
    }

    // -------------------------------------------------------------------------
    // Tinkers-Suite: synthesize OalgoTconJeiPerf
    // -------------------------------------------------------------------------
    private static byte[] buildTconPerfBytes() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = T_PERF;
        cn.superName = OBJ;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "lastRegRef", "L" + WEAK_REF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "lastVisibleRef", "L" + WEAK_REF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "lastVisibleSize", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "cachedByStat", "L" + CHM + ";", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // private static synchronized ConcurrentHashMap getOrResetCache(Collection visible, IMaterialRegistry reg)
        MethodNode mCache = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "getOrResetCache", "(L" + COLL + ";L" + T_MAT_REG + ";)L" + CHM + ";", null, null
        );
        LabelNode lReset = new LabelNode();
        mCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, T_PERF, "cachedByStat", "L" + CHM + ";"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mCache.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lReset));

        mCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, T_PERF, "lastRegRef", "L" + WEAK_REF + ";"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mCache.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lReset));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mCache.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lReset));

        mCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, T_PERF, "lastVisibleRef", "L" + WEAK_REF + ";"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mCache.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lReset));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCache.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lReset));

        mCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, T_PERF, "lastVisibleSize", "I"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
        mCache.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lReset));

        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mCache.instructions.add(new InsnNode(Opcodes.ARETURN));

        mCache.instructions.add(lReset);
        mCache.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{COLL, T_MAT_REG}, 0, new Object[0]));
        mCache.instructions.add(new TypeInsnNode(Opcodes.NEW, CHM));
        mCache.instructions.add(new InsnNode(Opcodes.DUP));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        mCache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mCache.instructions.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
        mCache.instructions.add(new InsnNode(Opcodes.DUP));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        mCache.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, T_PERF, "lastRegRef", "L" + WEAK_REF + ";"));
        mCache.instructions.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
        mCache.instructions.add(new InsnNode(Opcodes.DUP));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        mCache.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, T_PERF, "lastVisibleRef", "L" + WEAK_REF + ";"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
        mCache.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, T_PERF, "lastVisibleSize", "I"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mCache.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, T_PERF, "cachedByStat", "L" + CHM + ";"));
        mCache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mCache.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mCache);

        // public static List getMaterialsWithStats(Collection visible, IMaterialRegistry reg, MaterialStatsId statId)
        MethodNode mGet = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "getMaterialsWithStats", "(L" + COLL + ";L" + T_MAT_REG + ";L" + T_MAT_STATS_ID + ";)L" + LIST + ";", null, null
        );
        LabelNode lHaveMap = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, T_PERF, "getOrResetCache", "(L" + COLL + ";L" + T_MAT_REG + ";)L" + CHM + ";", false));
        mGet.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mGet.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        mGet.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mGet.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lHaveMap));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mGet.instructions.add(new InsnNode(Opcodes.ARETURN));

        mGet.instructions.add(lHaveMap);
        mGet.instructions.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{COLL, T_MAT_REG, T_MAT_STATS_ID, CHM, LIST}, 0, new Object[0]));
        mGet.instructions.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        mGet.instructions.add(new InsnNode(Opcodes.DUP));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
        mGet.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        mGet.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        mGet.instructions.add(lLoop);
        mGet.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{COLL, T_MAT_REG, T_MAT_STATS_ID, CHM, LIST, ARRAY_LIST, ITER}, 0, new Object[0]));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        mGet.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        mGet.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, T_IMAT));
        mGet.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, T_IMAT, "getIdentifier", "()L" + T_MAT_ID + ";", true));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, T_MAT_REG, "getMaterialStats", "(L" + T_MAT_ID + ";L" + T_MAT_STATS_ID + ";)L" + OPT + ";", true));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
        mGet.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        mGet.instructions.add(new InsnNode(Opcodes.POP));
        mGet.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mGet.instructions.add(lDone);
        mGet.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{COLL, T_MAT_REG, T_MAT_STATS_ID, CHM, LIST, ARRAY_LIST, ITER}, 0, new Object[0]));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
        mGet.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mGet.instructions.add(new InsnNode(Opcodes.POP));
        mGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mGet.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mGet);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // Tinkers-Suite: patchers
    // -------------------------------------------------------------------------
    private static int patchToolMaterialSwapping(ClassNode cn, boolean apply) {
        MethodNode m0 = findMethod(cn, "lambda$getRecipes$0", "(L" + COLL + ";L" + T_MAT_REG + ";L" + IS + ";)Ljava/util/stream/Stream;");
        MethodNode m4 = findMethod(cn, "lambda$getRecipes$4", "(L" + T_TOOL_STACK + ";IL" + T_IMAT + ";)L" + IS + ";");
        if (m0 == null || m4 == null) {
            System.err.println("PRECOND_FAIL: ToolMaterialSwappingRecipe lambdas missing");
            return RC_ERROR;
        }
        boolean hasCache = callsOwnerMethod(m0, T_PERF, "getMaterialsWithStats");
        boolean m0HasCopy = hasCopyAfter(m0, T_TOOL_STACK, "createStack");
        boolean m4HasCopy = hasCopyAfter(m4, T_TOOL_STACK, "createStack");
        if (hasCache && !m0HasCopy && !m4HasCopy) return RC_OK;
        if (hasCache && (m0HasCopy || m4HasCopy)) {
            System.err.println("PRECOND_FAIL: ToolMaterialSwappingRecipe partially patched");
            return RC_ERROR;
        }

        // Locate stream filter block in m0:
        // aload 1; invokeinterface Collection.stream; aload 2; aload 10; indy; invokeinterface Stream.filter; invokeinterface Stream.toList
        AbstractInsnNode[] seq = findStreamFilterSequence(m0, 1, 2, 10, -1);
        if (seq == null || !m0HasCopy || !m4HasCopy) {
            System.err.println("PRECOND_FAIL: ToolMaterialSwappingRecipe anchors missing");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new VarInsnNode(Opcodes.ALOAD, 10));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, T_PERF, "getMaterialsWithStats", "(L" + COLL + ";L" + T_MAT_REG + ";L" + T_MAT_STATS_ID + ";)L" + LIST + ";", false));
        m0.instructions.insertBefore(seq[0], call);
        for (AbstractInsnNode rem : seq) m0.instructions.remove(rem);

        removeCopyAfter(m0, T_TOOL_STACK, "createStack");
        removeCopyAfter(m4, T_TOOL_STACK, "createStack");
        return RC_PENDING;
    }

    private static int patchTinkerStationPartSwapping(ClassNode cn, boolean apply) {
        MethodNode m2 = findMethod(cn, "lambda$getRecipes$2", "(L" + LIST + ";L" + T_TOOL_STACK + ";L" + COLL + ";L" + T_MAT_REG + ";I)Lslimeknights/tconstruct/library/recipe/tinkerstation/IDisplayToolTinkering;");
        MethodNode m5 = findMethod(cn, "lambda$getRecipes$5", "(L" + T_TOOL_STACK + ";IL" + T_IMAT + ";)L" + IS + ";");
        if (m2 == null || m5 == null) {
            System.err.println("PRECOND_FAIL: TinkerStationPartSwapping lambdas missing");
            return RC_ERROR;
        }
        boolean hasCache = callsOwnerMethod(m2, T_PERF, "getMaterialsWithStats");
        boolean m2HasCopy = hasCopyAfter(m2, T_PART_SWAP, "withMaterial");
        boolean m5HasCopy = hasCopyAfter(m5, T_PART_SWAP, "withMaterial");
        if (hasCache && !m2HasCopy && !m5HasCopy) return RC_OK;
        if (hasCache && (m2HasCopy || m5HasCopy)) {
            System.err.println("PRECOND_FAIL: TinkerStationPartSwapping partially patched");
            return RC_ERROR;
        }

        AbstractInsnNode[] seq = findStreamFilterSequence(m2, 3, 4, 6, -1);
        if (seq == null || !m2HasCopy || !m5HasCopy) {
            System.err.println("PRECOND_FAIL: TinkerStationPartSwapping anchors missing");
            return RC_ERROR;
        }
        if (!apply) return RC_PENDING;

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
        call.add(new VarInsnNode(Opcodes.ALOAD, 6));
        call.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, T_TOOL_PART, "getStatType", "()L" + T_MAT_STATS_ID + ";", true));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, T_PERF, "getMaterialsWithStats", "(L" + COLL + ";L" + T_MAT_REG + ";L" + T_MAT_STATS_ID + ";)L" + LIST + ";", false));
        m2.instructions.insertBefore(seq[0], call);
        for (AbstractInsnNode rem : seq) m2.instructions.remove(rem);

        removeCopyAfter(m2, T_PART_SWAP, "withMaterial");
        removeCopyAfter(m5, T_PART_SWAP, "withMaterial");
        return RC_PENDING;
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------
    private static AbstractInsnNode[] findStreamFilterSequence(MethodNode mn, int colVar, int regVar, int argVar, int unused) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == colVar) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                if (n1 instanceof MethodInsnNode && COLL.equals(((MethodInsnNode) n1).owner) && "stream".equals(((MethodInsnNode) n1).name)
                        && n2 instanceof VarInsnNode && n2.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n2).var == regVar
                        && n3 instanceof VarInsnNode && n3.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n3).var == argVar
                        && n4 instanceof InvokeDynamicInsnNode
                        && n5 instanceof MethodInsnNode && "java/util/stream/Stream".equals(((MethodInsnNode) n5).owner) && "filter".equals(((MethodInsnNode) n5).name)
                        && n6 instanceof MethodInsnNode && "java/util/stream/Stream".equals(((MethodInsnNode) n6).owner) && "toList".equals(((MethodInsnNode) n6).name)) {
                    return new AbstractInsnNode[]{n, n1, n2, n3, n4, n5, n6};
                }
            }
        }
        return null;
    }

    private static boolean hasCopyAfter(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof MethodInsnNode && IS.equals(((MethodInsnNode) nxt).owner)
                            && "copy".equals(((MethodInsnNode) nxt).name) && ("()L" + IS + ";").equals(((MethodInsnNode) nxt).desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static void removeCopyAfter(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof MethodInsnNode && IS.equals(((MethodInsnNode) nxt).owner)
                            && "copy".equals(((MethodInsnNode) nxt).name) && ("()L" + IS + ";").equals(((MethodInsnNode) nxt).desc)) {
                        mn.instructions.remove(nxt);
                        return;
                    }
                }
            }
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static MethodInsnNode findMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) return mi;
            }
        }
        return null;
    }

    private static boolean callsOwnerMethod(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name)) return true;
            }
        }
        return false;
    }

    @FunctionalInterface
    private interface ClassPatcher {
        int patch(ClassNode cn, boolean apply);
    }

    private static int checkSynthEntry(ZipFile zf, String entryName, byte[] expected, boolean apply, Map<String, byte[]> replacements) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze != null) {
            byte[] existing = readEntry(zf, ze);
            if (java.util.Arrays.equals(existing, expected)) return RC_OK;
            if (!apply) return RC_PENDING;
        } else if (!apply) {
            return RC_PENDING;
        }
        replacements.put(entryName, expected);
        return RC_PENDING;
    }

    private static int checkOrPatchClass(ZipFile zf, String entryName, ClassPatcher patcher, boolean apply, Map<String, byte[]> replacements) throws Exception {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("PRECOND_FAIL: missing entry " + entryName);
            return RC_ERROR;
        }
        byte[] orig = readEntry(zf, ze);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        int rc = patcher.patch(cn, apply);
        if (rc == RC_ERROR || rc == RC_OK) return rc;
        if (!apply) return RC_PENDING;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(entryName, out);
        replacements.put(entryName, out);
        return RC_PENDING;
    }

    private static void verifyClassBytes(String label, byte[] bytes) throws AnalyzerException {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode m : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(verifier);
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new AnalyzerException(e.node, "Verify fail in " + label + " :: " + m.name + m.desc + ": " + e.getMessage(), e);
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
        String u = name.toUpperCase(java.util.Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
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
        dst.setTime(src.getTime());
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
        zos.write(data);
        zos.closeEntry();
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements, boolean hasSignatures) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w6jei.tmp");
        try {
            java.util.Set<String> written = new java.util.HashSet<>();
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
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
                    writeEntry(zos, in, data, in.isDirectory() || in.getMethod() == ZipEntry.STORED);
                }
                List<String> newKeys = new ArrayList<>();
                for (String k : replacements.keySet()) {
                    if (!written.contains(k)) newKeys.add(k);
                }
                java.util.Collections.sort(newKeys);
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
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in TARGET_SET:
            found[p.name] = p
        elif p.is_dir():
            for name in sorted(TARGET_SET):
                cand = p / name
                if cand.is_file():
                    found[name] = cand
    return [found[k] for k in sorted(found)]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Wave-6 Create-Suite & Tinkers-Suite JEI optimizer")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check only (0=patched, 1=pending, 2=error)")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently (0=ok, 2=error)")
    ap.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x jars")
    ap.add_argument("targets", nargs="+", help="Mods directory or target jar paths")
    args = ap.parse_args(argv)

    jars = collect_target_jars(args.targets)
    if not jars:
        print("NO_TARGET_JARS: expected Create-Suite-26.4.jar and/or Tinkers-Suite-26.4.jar", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)

    with tempfile.TemporaryDirectory(prefix="w6_jei_create_tcon_") as tmp:
        tmp_dir = Path(tmp)
        src_path = tmp_dir / "W6JeiCreateTconPatcher.java"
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
        cmd = [java, "-cp", run_cp, "W6JeiCreateTconPatcher", "apply" if args.apply else "check", *(str(j) for j in jars)]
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
