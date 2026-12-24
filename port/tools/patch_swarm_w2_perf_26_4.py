#!/usr/bin/env python3
"""Swarm Wave 2 (MC 26.4 / NeoForge 26.4.0.32-beta) hot-path perf & artifacts ABI patcher.

Deterministic, idempotent --apply / --check patcher covering ONLY these 13 owned jars:

Core 9 jars:
1. occultism-26.4-neoforge-1.272.1.jar
   - com/klikli_dev/occultism/common/entity/job/TraderJob :: update()V
     * Fast-path when main hand is empty: clears currentRecipe if non-empty, calls
       SpiritJob.update(), and returns without allocating TraderRecipeInput or
       calling getFactoryID().toString().
     * Replaces RecipeManager.getRecipes().stream() full-pack recipe scan with
       RecipeMap.byType(OccultismRecipes.SPIRIT_TRADE_TYPE.get()) filtered by
       trader ID and matches(input, level), caching the last unmatched
       (RecipeMap, factoryId, ItemStack) triple so repeated unmatched stacks
       never rescan recipes.
2. letsdo-herbalbrews-neoforge-26.4-1.1.4.jar
   - net/satisfy/herbalbrews/core/blocks/entity/TeaKettleBlockEntity :: tick(...)V
     * Replaces recipeMap().byType(TEA_KETTLE_RECIPE_TYPE).stream().toList() with
       a static helper that returns List.of() when ingredient slots 1..5 are all
       empty (preserving water-fill slot 6 & COOKING=false reset downstream) and
       otherwise caches List.copyOf(byType(...)) keyed by RecipeMap identity.
3. letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar
   - CookingPotBlockEntity :: tick(...)V (ingredient slots 0..5)
   - RoasterBlockEntity :: tick(...)V (ingredient slots 0..5)
   - StoveBlockEntity :: tick(...)V (ingredient slots 1..3; also skips redundant
     new ArrayList<>(collection) copy into getRecipe)
   - MincerBlockEntity :: tick(...)V (input slot 0, both sites inside tick)
     * Same empty-input guard + RecipeMap-identity-cached List.copyOf helper.
4. nourished-0.2.7-beta.5.jar
   - dev/maire/nourished/client/screen/diet/dynamic/modules/EatMoreComponent :: render(...)V
     * Replaces the per-frame BuiltInRegistries.ITEM full-registry scan loop
       with an instance-cached helper using BuiltInRegistries.ITEM.getTagOrEmpty(tag)
       (O(1) tag lookup, cached per EatMoreComponent instance with a sentinel
       for empty tags).
5. Iceberg-Suite-26.4.jar
   - com/anthonyhilyard/advancementplaques/ui/ToastManagerWrapper :: extractRenderState(...)V
     * Caches Services.getPlatformHelper().isModLoaded("waila"/"jade") and the
       reflective WailaHandler/JadeHandler enable/disable Method handles plus a
       shared zero-length Object[] once lazily, instead of calling Class.forName
       + getMethod + new Class[0] + new Object[0] on every HUD frame.
6. jegn-1.8.5+neoforge26.4.jar
   - ttv/migami/jeg/item/AnimatedGunItem :: rendererItemStack(AnimationTest)ItemStack
     * Lazily caches AnimatedGunRenderer.ITEM_STACK (preserving dedicated-server
       safety — no client class loading in <clinit>) and caches
       getDataOrDefault Method with a monomorphic volatile inline cache on
       AnimationTest's runtime class.
7. Re-Avaritia-neoforge-26.4-1.4.4-release.jar
   - committee/nova/mods/avaritia/compat/jei/JeiTooltipDeduplication
     :: isJadeItemModNameTooltipEnabled()Z
     * Lazily caches ModList.isLoaded("jade"), IWailaConfig.get(),
       IWailaConfig.general(), a monomorphic cache for
       general.getClass().getMethod("showItemModNameTooltip"), and an empty
       Object[] while still reading the live Jade config value.
8. artifacts-neoforge-15.1.3.jar
   - artifacts/integration/lootr/LootrCompat :: useVanillaTextures()Z
     * Lazily caches LootrAPI.isVanillaTextures() Method handle and empty Object[].
   - artifacts/config/screen/ItemSubCategoryListEntry :: extractRenderState
     * Updates override and INVOKESPECIAL SubCategoryListEntry.extractRenderState
       from MC 26.2 9-arg (GuiGraphicsExtractor,IIIIIIIZF)V to cloth-config 26.4
       6+1-arg (GuiGraphicsExtractor,IIIIIZ)V (dropping unused mouseX/mouseY/delta
       and remapping isHovered from slot 9 to slot 7).
9. bettercombat-neoforge-3.2.2+26.4.jar
   - net/bettercombat/utils/PatternMatching :: matches(String,String)Z
     * Caches compiled Pattern(regex, Pattern.CASE_INSENSITIVE) instances in a
       bounded (2048-entry) ConcurrentHashMap<String, Pattern>.

Optional 4 jars (safe, zero semantic change):
10. Create Encased-26.4-1.10.1-fix1.jar
    - fr/iglee42/createcasing/blockEntities/renderers/WoodenCogwheelBlockEntityRenderer
      :: renderSafe(...)V
      * Swaps both literal String.replaceAll("_large_cogwheel", "") calls to
        String.replace(CharSequence, CharSequence).
11. ars_nouveau-26.4-5.14.0.jar
    - com/hollingsworth/arsnouveau/client/jei/AlakarkinosRecipeCategory :: draw(...)V
      * Caches Pattern.compile("_[0-9]") lazily and swaps literal
        String.replaceAll("_", " ") to String.replace.
    - com/hollingsworth/arsnouveau/common/block/tile/VitalicSourcelinkTile :: tick()V
      * Lazily caches ModList.get().isLoaded("quark").
12. cataclysm_spellbooks-26.4-1.1.11.jar
    - net/acetheeldritchking/cataclysm_spellbooks/events/ServerEvents
      :: handleResistanceAttributeSpawn(EntityJoinLevelEvent)V
      * Lazily caches ModList.get().isLoaded("potatospellbookstweaks")
        (preserves patch_magic_26_4.py's safeGetBossesResistances call).
13. oritech-2.0.0-exp18.jar
    - rearth/oritech/client/ui/StabilizedEnchanterScreen :: tickExtra()V
      * Caches the Registries.ENCHANTMENT stream().anyMatch(...) boolean per
        ItemStack (keyed by ItemStack.isSameItemSameComponents) instead of
        streaming the full enchantment registry every tick while the GUI is open.

Usage:
  python port/tools/patch_swarm_w2_perf_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_w2_perf_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

OCC_JAR = "occultism-26.4-neoforge-1.272.1.jar"
HB_JAR = "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar"
FC_JAR = "letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar"
NR_JAR = "nourished-0.2.7-beta.5.jar"
ICE_JAR = "Iceberg-Suite-26.4.jar"
JEG_JAR = "jegn-1.8.5+neoforge26.4.jar"
AVAR_JAR = "Re-Avaritia-neoforge-26.4-1.4.4-release.jar"
ART_JAR = "artifacts-neoforge-15.1.3.jar"
BC_JAR = "bettercombat-neoforge-3.2.2+26.4.jar"
CE_JAR = "Create Encased-26.4-1.10.1-fix1.jar"
ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
CAT_JAR = "cataclysm_spellbooks-26.4-1.1.11.jar"
ORI_JAR = "oritech-2.0.0-exp18.jar"

OWNED_JARS = frozenset(
    {
        OCC_JAR,
        HB_JAR,
        FC_JAR,
        NR_JAR,
        ICE_JAR,
        JEG_JAR,
        AVAR_JAR,
        ART_JAR,
        BC_JAR,
        CE_JAR,
        ARS_JAR,
        CAT_JAR,
        ORI_JAR,
    }
)

ASM_SPECS: tuple[tuple[str, str, str], ...] = (
    ("occ_trader", OCC_JAR, "com/klikli_dev/occultism/common/entity/job/TraderJob.class"),
    ("hb_kettle", HB_JAR, "net/satisfy/herbalbrews/core/blocks/entity/TeaKettleBlockEntity.class"),
    ("fc_pot", FC_JAR, "net/satisfy/farm_and_charm/core/block/entity/CookingPotBlockEntity.class"),
    ("fc_roaster", FC_JAR, "net/satisfy/farm_and_charm/core/block/entity/RoasterBlockEntity.class"),
    ("fc_stove", FC_JAR, "net/satisfy/farm_and_charm/core/block/entity/StoveBlockEntity.class"),
    ("fc_mincer", FC_JAR, "net/satisfy/farm_and_charm/core/block/entity/MincerBlockEntity.class"),
    ("nr_eatmore", NR_JAR, "dev/maire/nourished/client/screen/diet/dynamic/modules/EatMoreComponent.class"),
    ("ice_toast", ICE_JAR, "com/anthonyhilyard/advancementplaques/ui/ToastManagerWrapper.class"),
    ("jeg_gun", JEG_JAR, "ttv/migami/jeg/item/AnimatedGunItem.class"),
    ("avar_jei", AVAR_JAR, "committee/nova/mods/avaritia/compat/jei/JeiTooltipDeduplication.class"),
    ("art_lootr", ART_JAR, "artifacts/integration/lootr/LootrCompat.class"),
    ("art_subcat", ART_JAR, "artifacts/config/screen/ItemSubCategoryListEntry.class"),
    ("bc_pat", BC_JAR, "net/bettercombat/utils/PatternMatching.class"),
    ("ce_cog", CE_JAR, "fr/iglee42/createcasing/blockEntities/renderers/WoodenCogwheelBlockEntityRenderer.class"),
    ("ars_ala", ARS_JAR, "com/hollingsworth/arsnouveau/client/jei/AlakarkinosRecipeCategory.class"),
    ("ars_vitalic", ARS_JAR, "com/hollingsworth/arsnouveau/common/block/tile/VitalicSourcelinkTile.class"),
    ("cat_srv", CAT_JAR, "net/acetheeldritchking/cataclysm_spellbooks/events/ServerEvents.class"),
    ("ori_ench", ORI_JAR, "rearth/oritech/client/ui/StabilizedEnchanterScreen.class"),
)

DETERMINISTIC_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_ENTRY_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.IdentityHashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.ParameterNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmW2PerfAsmPatcher {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    private static final String RECIPE_MANAGER = "net/minecraft/world/item/crafting/RecipeManager";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    private static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    private static final String MOD_LIST = "net/neoforged/fml/ModList";
    private static final String METHOD = "java/lang/reflect/Method";
    private static final String PATTERN = "java/util/regex/Pattern";
    private static final String MATCHER = "java/util/regex/Matcher";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmW2PerfAsmPatcher (--check|--apply) (<kind> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }

        int pending = 0;
        for (int i = 1; i < args.length; i += 2) {
            String kind = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            String summary;
            switch (kind) {
                case "occ_trader":
                    summary = patchOccultismTraderJob(cn);
                    break;
                case "hb_kettle":
                    summary = patchLetsdoRecipeTick(
                        cn,
                        "tick",
                        "(L" + LEVEL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V",
                        "inventory",
                        "net/satisfy/herbalbrews/core/registry/RecipeTypeRegistry",
                        "TEA_KETTLE_RECIPE_TYPE",
                        1,
                        5,
                        "stream_to_list",
                        1
                    );
                    break;
                case "fc_pot":
                    summary = patchLetsdoRecipeTick(
                        cn,
                        "tick",
                        "(L" + LEVEL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/satisfy/farm_and_charm/core/block/entity/CookingPotBlockEntity;)V",
                        "inventory",
                        "net/satisfy/farm_and_charm/core/registry/RecipeTypeRegistry",
                        "COOKING_POT_RECIPE_TYPE",
                        0,
                        5,
                        "new_arraylist",
                        1
                    );
                    break;
                case "fc_roaster":
                    summary = patchLetsdoRecipeTick(
                        cn,
                        "tick",
                        "(L" + LEVEL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/satisfy/farm_and_charm/core/block/entity/RoasterBlockEntity;)V",
                        "inventory",
                        "net/satisfy/farm_and_charm/core/registry/RecipeTypeRegistry",
                        "ROASTER_RECIPE_TYPE",
                        0,
                        5,
                        "new_arraylist",
                        1
                    );
                    break;
                case "fc_stove":
                    summary = patchLetsdoRecipeTick(
                        cn,
                        "tick",
                        "(L" + LEVEL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/satisfy/farm_and_charm/core/block/entity/StoveBlockEntity;)V",
                        "inventory",
                        "net/satisfy/farm_and_charm/core/registry/RecipeTypeRegistry",
                        "STOVE_RECIPE_TYPE",
                        1,
                        3,
                        "stove_bytype",
                        1
                    );
                    break;
                case "fc_mincer":
                    summary = patchLetsdoRecipeTick(
                        cn,
                        "tick",
                        "(L" + LEVEL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/satisfy/farm_and_charm/core/block/entity/MincerBlockEntity;)V",
                        "stacks",
                        "net/satisfy/farm_and_charm/core/registry/RecipeTypeRegistry",
                        "MINCER_RECIPE_TYPE",
                        0,
                        0,
                        "new_arraylist",
                        2
                    );
                    break;
                case "nr_eatmore":
                    summary = patchNourishedEatMore(cn);
                    break;
                case "ice_toast":
                    summary = patchIcebergToastManager(cn);
                    break;
                case "jeg_gun":
                    summary = patchJegnAnimatedGunItem(cn);
                    break;
                case "avar_jei":
                    summary = patchAvaritiaJeiDedup(cn);
                    break;
                case "art_lootr":
                    summary = patchArtifactsLootrCompat(cn);
                    break;
                case "art_subcat":
                    summary = patchArtifactsItemSubCategory(cn);
                    break;
                case "bc_pat":
                    summary = patchBetterCombatPatternMatching(cn);
                    break;
                case "ce_cog":
                    summary = patchCreateEncasedCogwheel(cn);
                    break;
                case "ars_ala":
                    summary = patchArsAlakarkinos(cn);
                    break;
                case "ars_vitalic":
                    summary = patchCachedModLoadedCall(
                        cn,
                        "tick",
                        "()V",
                        "quark",
                        "oalgo$quarkLoaded",
                        "oalgo$isQuarkLoaded"
                    );
                    break;
                case "cat_srv":
                    summary = patchCachedModLoadedCall(
                        cn,
                        "handleResistanceAttributeSpawn",
                        "(Lnet/neoforged/neoforge/event/entity/EntityJoinLevelEvent;)V",
                        "potatospellbookstweaks",
                        "oalgo$potatoLoaded",
                        "oalgo$isPotatoLoaded"
                    );
                    break;
                case "ori_ench":
                    summary = patchOritechEnchanterScreen(cn);
                    break;
                default:
                    throw new IllegalArgumentException("Unknown kind: " + kind);
            }

            if (summary == null) {
                checkStructure(orig, kind + " (existing)");
                System.out.println("ASM_OK " + kind + ": already patched");
                continue;
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] updated = cw.toByteArray();
            checkStructure(updated, kind + " (patched)");

            if (apply) {
                Files.write(clsPath, updated);
                System.out.println("ASM_PATCHED " + kind + ": " + summary);
            } else {
                pending++;
                System.out.println("ASM_NEEDED " + kind + ": " + summary);
            }
        }
        System.exit(pending > 0 ? 10 : 0);
    }

    // ---- Common utilities ----

    private static void checkStructure(byte[] bytecode, String label) {
        try {
            ClassReader cr = new ClassReader(bytecode);
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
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

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    private static void pushInt(InsnList il, int v) {
        if (v >= -1 && v <= 5) {
            il.add(new InsnNode(Opcodes.ICONST_0 + v));
        } else if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) {
            il.add(new IntInsnNode(Opcodes.BIPUSH, v));
        } else if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) {
            il.add(new IntInsnNode(Opcodes.SIPUSH, v));
        } else {
            il.add(new LdcInsnNode(v));
        }
    }

    private static void removeRange(InsnList il, AbstractInsnNode firstIncl, AbstractInsnNode lastIncl) {
        AbstractInsnNode cur = firstIncl;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            il.remove(cur);
            if (cur == lastIncl) {
                return;
            }
            cur = next;
        }
        throw new IllegalStateException("removeRange did not reach lastIncl");
    }

    private static void pruneInvalidLocalVars(MethodNode mn) {
        if (mn.localVariables == null) {
            return;
        }
        Map<LabelNode, Integer> pos = new IdentityHashMap<>();
        int idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) {
                pos.put(ln, idx++);
            }
        }
        Iterator<LocalVariableNode> it = mn.localVariables.iterator();
        while (it.hasNext()) {
            LocalVariableNode lv = it.next();
            Integer s = pos.get(lv.start);
            Integer e = pos.get(lv.end);
            if (s == null || e == null || s > e) {
                it.remove();
            }
        }
    }

    private static void removeFrameAfterLabel(MethodNode mn, LabelNode label) {
        AbstractInsnNode cur = label.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            AbstractInsnNode next = cur.getNext();
            if (cur instanceof FrameNode) {
                mn.instructions.remove(cur);
            } else if (cur instanceof LabelNode) {
                break;
            }
            cur = next;
        }
    }

    private static void ensureEmptyArgsField(ClassNode cn, String fieldName) {
        if (findField(cn, fieldName) != null) {
            return;
        }
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            fieldName,
            "[Ljava/lang/Object;",
            null,
            null
        ));
        InsnList init = new InsnList();
        init.add(new InsnNode(Opcodes.ICONST_0));
        init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "[Ljava/lang/Object;"));
        prependClinit(cn, init);
    }

    private static void prependClinit(ClassNode cn, InsnList init) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(init);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            clinit.maxStack = 2;
            clinit.maxLocals = 0;
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(init);
        }
    }

    private static FrameNode frameNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static void emitEmptyClassArray(InsnList il) {
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
    }

    // ---- 1. occultism TraderJob.update ----

    private static String patchOccultismTraderJob(ClassNode cn) {
        String owner = cn.name;
        if (findField(cn, "oalgo$lastMissStack") != null) {
            return null;
        }
        String traderInput = "com/klikli_dev/occultism/crafting/recipe/TraderRecipeInput";
        String spiritTrade = "com/klikli_dev/occultism/crafting/recipe/SpiritTradeRecipe";
        String occRecipes = "com/klikli_dev/occultism/registry/OccultismRecipes";
        String spiritJob = "com/klikli_dev/occultism/common/entity/job/SpiritJob";
        String findDesc = "(L" + LEVEL + ";L" + ITEM_STACK + ";L" + traderInput + ";)Ljava/util/List;";

        MethodNode mn = requireMethod(cn, "update", "()V");

        // Locate `astore 1` followed by `new TraderRecipeInput`
        VarInsnNode astore1 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                AbstractInsnNode nr = nextReal(n.getNext());
                if (nr instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && traderInput.equals(ti.desc)) {
                    astore1 = vi;
                    break;
                }
            }
        }
        if (astore1 == null) {
            throw new IllegalStateException("TraderJob.update: could not find astore_1 + new TraderRecipeInput");
        }

        // Locate `aload_3; checkcast ServerLevel; ... RecipeManager.getRecipes(); ... checkcast java/util/List; putfield currentRecipe`
        AbstractInsnNode scanStart = null;
        AbstractInsnNode scanEnd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && "currentRecipe".equals(fi.name)
                    && "Ljava/util/List;".equals(fi.desc)) {
                AbstractInsnNode cc = prevReal(fi.getPrevious());
                if (cc instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/util/List".equals(ti.desc)) {
                    // Walk backwards to find `aload_3; checkcast ServerLevel` containing `RecipeManager.getRecipes`
                    boolean sawGetRecipes = false;
                    AbstractInsnNode cur = prevReal(cc.getPrevious());
                    for (int steps = 0; cur != null && steps < 40; steps++, cur = prevReal(cur.getPrevious())) {
                        if (cur instanceof MethodInsnNode mi
                                && RECIPE_MANAGER.equals(mi.owner)
                                && "getRecipes".equals(mi.name)) {
                            sawGetRecipes = true;
                        }
                        if (cur instanceof TypeInsnNode t2
                                && t2.getOpcode() == Opcodes.CHECKCAST
                                && SERVER_LEVEL.equals(t2.desc)) {
                            AbstractInsnNode al3 = prevReal(t2.getPrevious());
                            if (al3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3 && sawGetRecipes) {
                                scanStart = al3;
                                scanEnd = cc;
                                break;
                            }
                        }
                    }
                    if (scanStart != null) {
                        break;
                    }
                }
            }
        }
        if (scanStart == null || scanEnd == null) {
            throw new IllegalStateException("TraderJob.update: could not find getRecipes() stream pipeline");
        }

        // Replace stream pipeline with `aload_0; aload_3; aload_1; aload_2; invokevirtual oalgo$findRecipes`
        // (Note: `aload_0` for `putfield currentRecipe` is immediately before `scanStart`.)
        InsnList callFind = new InsnList();
        callFind.add(new VarInsnNode(Opcodes.ALOAD, 0));
        callFind.add(new VarInsnNode(Opcodes.ALOAD, 3));
        callFind.add(new VarInsnNode(Opcodes.ALOAD, 1));
        callFind.add(new VarInsnNode(Opcodes.ALOAD, 2));
        callFind.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$findRecipes", findDesc, false));
        mn.instructions.insertBefore(scanStart, callFind);
        removeRange(mn.instructions, scanStart, scanEnd);

        // Insert idle empty-hand fast path right after `astore_1`
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lCallSuper = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "currentRecipe", "Ljava/util/List;"));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFNE, lCallSuper));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        fast.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "currentRecipe", "Ljava/util/List;"));
        fast.add(lCallSuper);
        fast.add(frameNew(new Object[] {owner, ITEM_STACK}, new Object[0]));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, spiritJob, "update", "()V", false));
        fast.add(new InsnNode(Opcodes.RETURN));
        fast.add(lNotEmpty);
        fast.add(frameNew(new Object[] {owner, ITEM_STACK}, new Object[0]));
        mn.instructions.insert(astore1, fast);
        pruneInvalidLocalVars(mn);

        // Add private transient synthetic cache fields
        int facc = Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC;
        cn.fields.add(new FieldNode(facc, "oalgo$lastMissMap", "L" + RECIPE_MAP + ";", null, null));
        cn.fields.add(new FieldNode(facc, "oalgo$lastMissTrader", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(facc, "oalgo$lastMissStack", "L" + ITEM_STACK + ";", null, null));

        // Add oalgo$findRecipes(Level, ItemStack, TraderRecipeInput)List
        // Locals: 0=this, 1=level, 2=stack, 3=input, 4=rm, 5=factoryId, 6=out, 7=it, 8=holder, 9=val, 10=trader
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            "oalgo$findRecipes",
            findDesc,
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lScan = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopNext = new LabelNode();
        LabelNode lMatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lHit = new LabelNode();

        // RecipeMap rm = ((ServerLevel) level).recipeAccess().recipeMap();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "recipeAccess", "()L" + RECIPE_MANAGER + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MANAGER, "recipeMap", "()L" + RECIPE_MAP + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // String factoryId = this.getFactoryID().toString();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getFactoryID", "()Lnet/minecraft/resources/Identifier;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // Miss cache check
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastMissMap", "L" + RECIPE_MAP + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lScan));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastMissStack", "L" + ITEM_STACK + ";"));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lScan));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastMissTrader", "Ljava/lang/String;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lScan));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastMissStack", "L" + ITEM_STACK + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lScan));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        hi.add(new InsnNode(Opcodes.ARETURN));

        // lScan:
        hi.add(lScan);
        hi.add(frameNew(new Object[] {owner, LEVEL, ITEM_STACK, traderInput, RECIPE_MAP, "java/lang/String"}, new Object[0]));
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, occRecipes, "SPIRIT_TRADE_TYPE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_TYPE));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)Ljava/util/Collection;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 7));

        Object[] loopLocals = new Object[] {owner, LEVEL, ITEM_STACK, traderInput, RECIPE_MAP, "java/lang/String", "java/util/ArrayList", "java/util/Iterator"};
        hi.add(lLoop);
        hi.add(frameNew(loopLocals, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 8));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, spiritTrade));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lLoopNext));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, spiritTrade));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 9));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spiritTrade, "getTrader", "()Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 10));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 10));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lMatch));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 10));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        hi.add(lMatch);
        hi.add(frameNew(new Object[] {owner, LEVEL, ITEM_STACK, traderInput, RECIPE_MAP, "java/lang/String", "java/util/ArrayList", "java/util/Iterator", RECIPE_HOLDER, spiritTrade, "java/lang/String"}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spiritTrade, "matches", "(L" + traderInput + ";L" + LEVEL + ";)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hi.add(lLoopNext);
        hi.add(frameNew(new Object[] {owner, LEVEL, ITEM_STACK, traderInput, RECIPE_MAP, "java/lang/String", "java/util/ArrayList", "java/util/Iterator", RECIPE_HOLDER}, new Object[] {"net/minecraft/world/item/crafting/Recipe"}));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hi.add(lDone);
        hi.add(frameNew(loopLocals, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lHit));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastMissMap", "L" + RECIPE_MAP + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastMissTrader", "Ljava/lang/String;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastMissStack", "L" + ITEM_STACK + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lHit);
        hi.add(frameNew(loopLocals, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastMissStack", "L" + ITEM_STACK + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 4;
        helper.maxLocals = 11;
        cn.methods.add(helper);

        return "added empty-hand fast path + byType(SPIRIT_TRADE_TYPE) + last-miss cache in TraderJob.update";
    }

    // ---- 2 & 3. letsdo TeaKettle / CookingPot / Roaster / Stove / Mincer ----

    private static String patchLetsdoRecipeTick(
        ClassNode cn,
        String methodName,
        String methodDesc,
        String invFieldName,
        String regOwner,
        String regFieldName,
        int startSlot,
        int endSlot,
        String patternMode,
        int expectedSites
    ) {
        if (findField(cn, "oalgo$cachedMap") != null) {
            return null;
        }
        String owner = cn.name;
        String helperDesc = "(L" + SERVER_LEVEL + ";L" + NON_NULL_LIST + ";)Ljava/util/List;";
        MethodNode mn = requireMethod(cn, methodName, methodDesc);

        int replaced = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && RECIPE_MAP.equals(mi.owner)
                    && "byType".equals(mi.name)
                    && ("(L" + RECIPE_TYPE + ";)Ljava/util/Collection;").equals(mi.desc)) {
                // Verify backwards: checkcast RecipeType <- invokeinterface RegistrySupplier.get <- getstatic regOwner.regFieldName <- recipeMap <- recipeAccess <- aload slVar
                AbstractInsnNode cc = prevReal(mi.getPrevious());
                AbstractInsnNode get = cc != null ? prevReal(cc.getPrevious()) : null;
                AbstractInsnNode gs = get != null ? prevReal(get.getPrevious()) : null;
                AbstractInsnNode rm = gs != null ? prevReal(gs.getPrevious()) : null;
                AbstractInsnNode ra = rm != null ? prevReal(rm.getPrevious()) : null;
                AbstractInsnNode alSl = ra != null ? prevReal(ra.getPrevious()) : null;
                if (!(cc instanceof TypeInsnNode && cc.getOpcode() == Opcodes.CHECKCAST)
                        || !(get instanceof MethodInsnNode && "get".equals(((MethodInsnNode) get).name))
                        || !(gs instanceof FieldInsnNode && regOwner.equals(((FieldInsnNode) gs).owner) && regFieldName.equals(((FieldInsnNode) gs).name))
                        || !(rm instanceof MethodInsnNode && "recipeMap".equals(((MethodInsnNode) rm).name))
                        || !(ra instanceof MethodInsnNode && "recipeAccess".equals(((MethodInsnNode) ra).name))
                        || !(alSl instanceof VarInsnNode && alSl.getOpcode() == Opcodes.ALOAD)) {
                    continue;
                }
                int slVar = ((VarInsnNode) alSl).var;

                AbstractInsnNode start;
                AbstractInsnNode end;
                if ("stream_to_list".equals(patternMode)) {
                    AbstractInsnNode st = nextReal(mi.getNext());
                    AbstractInsnNode tl = st != null ? nextReal(st.getNext()) : null;
                    if (!(st instanceof MethodInsnNode && "stream".equals(((MethodInsnNode) st).name))
                            || !(tl instanceof MethodInsnNode && "toList".equals(((MethodInsnNode) tl).name))) {
                        continue;
                    }
                    start = alSl;
                    end = tl;
                } else if ("new_arraylist".equals(patternMode)) {
                    AbstractInsnNode dup = prevReal(alSl.getPrevious());
                    AbstractInsnNode nw = dup != null ? prevReal(dup.getPrevious()) : null;
                    AbstractInsnNode ctor = nextReal(mi.getNext());
                    if (!(dup instanceof InsnNode && dup.getOpcode() == Opcodes.DUP)
                            || !(nw instanceof TypeInsnNode && nw.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(((TypeInsnNode) nw).desc))
                            || !(ctor instanceof MethodInsnNode && ctor.getOpcode() == Opcodes.INVOKESPECIAL && "java/util/ArrayList".equals(((MethodInsnNode) ctor).owner) && "(Ljava/util/Collection;)V".equals(((MethodInsnNode) ctor).desc))) {
                        continue;
                    }
                    start = nw;
                    end = ctor;
                } else if ("stove_bytype".equals(patternMode)) {
                    start = alSl;
                    end = mi;
                } else {
                    throw new IllegalArgumentException("Unknown patternMode: " + patternMode);
                }

                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, slVar));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, owner, invFieldName, "L" + NON_NULL_LIST + ";"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$recipes", helperDesc, false));
                mn.instructions.insertBefore(start, rep);
                removeRange(mn.instructions, start, end);
                replaced++;
            }
        }
        if (replaced != expectedSites) {
            throw new IllegalStateException(owner + "." + methodName + ": expected " + expectedSites + " byType site(s), found " + replaced);
        }

        // For StoveBlockEntity, also remove redundant `new ArrayList<>(local7)` before `getRecipe`
        if ("stove_bytype".equals(patternMode)) {
            int dropped = 0;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode ctor
                        && ctor.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/ArrayList".equals(ctor.owner)
                        && "<init>".equals(ctor.name)
                        && "(Ljava/util/Collection;)V".equals(ctor.desc)) {
                    AbstractInsnNode al = prevReal(ctor.getPrevious());
                    AbstractInsnNode dup = al != null ? prevReal(al.getPrevious()) : null;
                    AbstractInsnNode nw = dup != null ? prevReal(dup.getPrevious()) : null;
                    if (al instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                            && dup instanceof InsnNode && dup.getOpcode() == Opcodes.DUP
                            && nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc)) {
                        mn.instructions.remove(nw);
                        mn.instructions.remove(dup);
                        mn.instructions.set(ctor, new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
                        dropped++;
                        break;
                    }
                }
            }
            if (dropped != 1) {
                throw new IllegalStateException(owner + ": expected 1 redundant new ArrayList<>(Collection) in tick");
            }
        }

        pruneInvalidLocalVars(mn);

        int facc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        cn.fields.add(new FieldNode(facc, "oalgo$cachedMap", "L" + RECIPE_MAP + ";", null, null));
        cn.fields.add(new FieldNode(facc, "oalgo$cachedList", "Ljava/util/List;", null, null));

        // private static synthetic List oalgo$recipes(ServerLevel level, NonNullList inv)
        // Locals: 0=level, 1=inv, 2=any, 3=n, 4=i, 5=s / rm, 6=cached
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$recipes",
            helperDesc,
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        LabelNode lRebuild = new LabelNode();

        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "size", "()I", false));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.ISUB));
        pushInt(hi, endSlot);
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2)); // lastIdx
        pushInt(hi, startSlot);
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i

        Object[] lLocals = new Object[] {SERVER_LEVEL, NON_NULL_LIST, Opcodes.INTEGER, Opcodes.INTEGER};
        hi.add(lLoop);
        hi.add(frameNew(lLocals, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEmpty));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "get", "(I)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop));

        hi.add(lNext);
        hi.add(frameNew(lLocals, new Object[0]));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hi.add(lEmpty);
        hi.add(frameNew(new Object[] {SERVER_LEVEL, NON_NULL_LIST}, new Object[0]));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lAfterLoop);
        hi.add(frameNew(lLocals, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "recipeAccess", "()L" + RECIPE_MANAGER + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MANAGER, "recipeMap", "()L" + RECIPE_MAP + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4)); // rm
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cachedMap", "L" + RECIPE_MAP + ";"));
        hi.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRebuild));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cachedList", "Ljava/util/List;"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lRebuild);
        hi.add(frameNew(new Object[] {SERVER_LEVEL, NON_NULL_LIST, Opcodes.INTEGER, Opcodes.INTEGER, RECIPE_MAP}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, regOwner, regFieldName, "Ldev/architectury/registry/registries/RegistrySupplier;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/architectury/registry/registries/RegistrySupplier", "get", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_TYPE));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)Ljava/util/Collection;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // Write list before map (both volatile) for safe publication
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cachedList", "Ljava/util/List;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cachedMap", "L" + RECIPE_MAP + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 3;
        helper.maxLocals = 6;
        cn.methods.add(helper);

        return "replaced " + replaced + " byType(" + regFieldName + ") site(s) with empty-input [" + startSlot + ".." + endSlot + "] guard + RecipeMap-cached List";
    }

    // ---- 4. nourished EatMoreComponent.render ----

    private static String patchNourishedEatMore(ClassNode cn) {
        if (findField(cn, "oalgo$tagItemCache") != null) {
            return null;
        }
        String owner = cn.name;
        String tagKey = "net/minecraft/tags/TagKey";
        String helperDesc = "(L" + tagKey + ";)L" + ITEM + ";";
        MethodNode mn = requireMethod(
            cn,
            "render",
            "(Ldev/marie/framework/ui/RenderContext;Ldev/marie/framework/ui/geometry/Bounds;)V"
        );

        // Locate: astore 20 (TagKey); aconst_null; astore 21; getstatic BuiltInRegistries.ITEM; iterator; ... goto loopHead;
        // followed by: <L_after> [FrameNode] aload 21; ifnonnull
        AbstractInsnNode loopStart = null;
        int tagVar = -1;
        int foundVar = -1;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/core/registries/BuiltInRegistries".equals(fi.owner)
                    && "ITEM".equals(fi.name)) {
                AbstractInsnNode asFound = prevReal(fi.getPrevious());
                AbstractInsnNode acNull = asFound != null ? prevReal(asFound.getPrevious()) : null;
                AbstractInsnNode asTag = acNull != null ? prevReal(acNull.getPrevious()) : null;
                if (asFound instanceof VarInsnNode vf && vf.getOpcode() == Opcodes.ASTORE
                        && acNull instanceof InsnNode && acNull.getOpcode() == Opcodes.ACONST_NULL
                        && asTag instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ASTORE) {
                    loopStart = acNull;
                    foundVar = vf.var;
                    tagVar = vt.var;
                    break;
                }
            }
        }
        if (loopStart == null) {
            throw new IllegalStateException("EatMoreComponent.render: could not find BuiltInRegistries.ITEM loop start");
        }

        // Find the `aload foundVar; ifnonnull` after loopStart, and its immediately preceding LabelNode
        LabelNode afterLabel = null;
        AbstractInsnNode loopEndIncl = null;
        for (AbstractInsnNode n = loopStart.getNext(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == foundVar) {
                AbstractInsnNode nr = nextReal(vi.getNext());
                if (nr instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    // Find label immediately preceding vi (skipping metadata)
                    AbstractInsnNode back = vi.getPrevious();
                    while (back != null && back.getOpcode() < 0) {
                        if (back instanceof LabelNode ln) {
                            afterLabel = ln;
                        }
                        back = back.getPrevious();
                    }
                    loopEndIncl = afterLabel != null ? afterLabel.getPrevious() : vi.getPrevious();
                    break;
                }
            }
        }
        if (loopEndIncl == null || afterLabel == null) {
            throw new IllegalStateException("EatMoreComponent.render: could not find loop end label");
        }

        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, tagVar));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$firstItemForTag", helperDesc, false));
        rep.add(new VarInsnNode(Opcodes.ASTORE, foundVar));
        mn.instructions.insertBefore(loopStart, rep);
        removeRange(mn.instructions, loopStart, loopEndIncl);
        removeFrameAfterLabel(mn, afterLabel);
        pruneInvalidLocalVars(mn);

        // Fields: private static final synthetic Object oalgo$NONE = new Object();
        //         private transient synthetic HashMap oalgo$tagItemCache;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$NONE",
            "Ljava/lang/Object;",
            null,
            null
        ));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$tagItemCache",
            "Ljava/util/HashMap;",
            null,
            null
        ));
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$NONE", "Ljava/lang/Object;"));
        prependClinit(cn, init);

        // private synthetic Item oalgo$firstItemForTag(TagKey tag)
        // Locals: 0=this, 1=tag, 2=cache, 3=cached, 4=found, 5=it, 6=holder
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            "oalgo$firstItemForTag",
            helperDesc,
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lNonNullTag = new LabelNode();
        LabelNode lHasCache = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lReturnNull = new LabelNode();
        LabelNode lStore = new LabelNode();
        LabelNode lPutNone = new LabelNode();
        LabelNode lDoPut = new LabelNode();

        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNullTag));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lNonNullTag);
        hi.add(frameNew(new Object[] {owner, tagKey}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$tagItemCache", "Ljava/util/HashMap;"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasCache));
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$tagItemCache", "Ljava/util/HashMap;"));

        hi.add(lHasCache);
        hi.add(frameNew(new Object[] {owner, tagKey, "java/util/HashMap"}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$NONE", "Ljava/lang/Object;"));
        hi.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lReturnNull));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lReturnNull);
        hi.add(frameNew(new Object[] {owner, tagKey, "java/util/HashMap", "java/lang/Object"}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lMiss);
        hi.add(frameNew(new Object[] {owner, tagKey, "java/util/HashMap", "java/lang/Object"}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getTagOrEmpty", "(L" + tagKey + ";)Ljava/lang/Iterable;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lStore));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lStore));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));

        hi.add(lStore);
        hi.add(frameNew(new Object[] {owner, tagKey, "java/util/HashMap", "java/lang/Object", ITEM, "java/util/Iterator"}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lPutNone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lDoPut));

        hi.add(lPutNone);
        hi.add(frameNew(new Object[] {owner, tagKey, "java/util/HashMap", "java/lang/Object", ITEM, "java/util/Iterator"}, new Object[] {"java/util/HashMap", tagKey}));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$NONE", "Ljava/lang/Object;"));

        hi.add(lDoPut);
        hi.add(frameNew(new Object[] {owner, tagKey, "java/util/HashMap", "java/lang/Object", ITEM, "java/util/Iterator"}, new Object[] {"java/util/HashMap", tagKey, "java/lang/Object"}));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 3;
        helper.maxLocals = 7;
        cn.methods.add(helper);

        return "replaced per-frame BuiltInRegistries.ITEM scan with O(1) getTagOrEmpty + instance HashMap cache";
    }

    // ---- 5. Iceberg-Suite ToastManagerWrapper.extractRenderState ----

    private static String patchIcebergToastManager(ClassNode cn) {
        if (findField(cn, "oalgo$compatInit") != null) {
            return null;
        }
        String owner = cn.name;
        String plaqueArr = "[Lcom/anthonyhilyard/advancementplaques/ui/render/AdvancementPlaque;";
        String services = "com/anthonyhilyard/iceberg/services/Services";
        String platform = "com/anthonyhilyard/iceberg/services/IPlatformHelper";
        String apCfg = "com/anthonyhilyard/advancementplaques/config/AdvancementPlaquesConfig";
        String apMain = "com/anthonyhilyard/advancementplaques/AdvancementPlaques";

        MethodNode mn = requireMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");

        // Locate start: first `Services.getPlatformHelper()` (immediately before `ldc "waila"`)
        AbstractInsnNode blockStart = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && services.equals(mi.owner) && "getPlatformHelper".equals(mi.name)) {
                AbstractInsnNode nr = nextReal(mi.getNext());
                if (nr instanceof LdcInsnNode ldc && "waila".equals(ldc.cst)) {
                    blockStart = mi;
                    break;
                }
            }
        }
        if (blockStart == null) {
            throw new IllegalStateException("ToastManagerWrapper.extractRenderState: could not find Services.getPlatformHelper()");
        }

        // Locate end: the `TryCatchBlockNode.end` LabelNode right after the 4th reflective invoke (enableJade)
        LabelNode tryEnd = null;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if ("java/lang/Exception".equals(tcb.type)) {
                tryEnd = tcb.end;
                break;
            }
        }
        if (tryEnd == null) {
            throw new IllegalStateException("ToastManagerWrapper.extractRenderState: could not find Exception tryCatchBlock");
        }
        // Verify tryEnd is after blockStart and preceded by enableJade invokevirtual+pop
        boolean sawEnableJade = false;
        boolean reachedEnd = false;
        for (AbstractInsnNode n = blockStart; n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "enableJade".equals(ldc.cst)) {
                sawEnableJade = true;
            }
            if (n == tryEnd) {
                reachedEnd = true;
                break;
            }
        }
        if (!sawEnableJade || !reachedEnd) {
            throw new IllegalStateException("ToastManagerWrapper.extractRenderState: tryEnd did not follow enableJade");
        }

        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "plaques", plaqueArr));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$updateWailaJade", "(" + plaqueArr + ")V", false));
        mn.instructions.insertBefore(blockStart, rep);
        removeRange(mn.instructions, blockStart, tryEnd.getPrevious());
        removeFrameAfterLabel(mn, tryEnd);
        pruneInvalidLocalVars(mn);

        ensureEmptyArgsField(cn, "oalgo$EMPTY_ARGS");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$compatInit", "Z", null, null));
        int sf = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        cn.fields.add(new FieldNode(sf, "oalgo$hasWaila", "Z", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$hasJade", "Z", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$disableWaila", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$enableWaila", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$disableJade", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$enableJade", "L" + METHOD + ";", null, null));

        // Helper 1: private static synthetic Method oalgo$resolveZeroArg(String cls, String name)
        MethodNode res = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$resolveZeroArg",
            "(Ljava/lang/String;Ljava/lang/String;)L" + METHOD + ";",
            null,
            null
        );
        LabelNode rStart = new LabelNode();
        LabelNode rEnd = new LabelNode();
        LabelNode rCatch = new LabelNode();
        res.tryCatchBlocks.add(new TryCatchBlockNode(rStart, rEnd, rCatch, "java/lang/Exception"));
        InsnList ri = res.instructions;
        ri.add(rStart);
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        emitEmptyClassArray(ri);
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)L" + METHOD + ";", false));
        ri.add(rEnd);
        ri.add(new InsnNode(Opcodes.ARETURN));
        ri.add(rCatch);
        ri.add(frameNew(new Object[] {"java/lang/String", "java/lang/String"}, new Object[] {"java/lang/Exception"}));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, apMain, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/Object;)V", true));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new InsnNode(Opcodes.ARETURN));
        res.maxStack = 3;
        res.maxLocals = 3;
        cn.methods.add(res);

        // Helper 2: private static synthetic void oalgo$updateWailaJade(AdvancementPlaque[] plaques) throws Exception
        // Locals: 0=plaques, 1=w/hasPlaque, 2=j/i
        MethodNode upd = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$updateWailaJade",
            "(" + plaqueArr + ")V",
            null,
            new String[] {"java/lang/Exception"}
        );
        InsnList ui = upd.instructions;
        LabelNode uSkipWaila = new LabelNode();
        LabelNode uSkipJade = new LabelNode();
        LabelNode uInited = new LabelNode();
        LabelNode uCheckCfg = new LabelNode();
        LabelNode uLoop = new LabelNode();
        LabelNode uNext = new LabelNode();
        LabelNode uAfterLoop = new LabelNode();
        LabelNode uCheckDisJade = new LabelNode();
        LabelNode uEnable = new LabelNode();
        LabelNode uCheckEnJade = new LabelNode();
        LabelNode uRet = new LabelNode();

        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$compatInit", "Z"));
        ui.add(new JumpInsnNode(Opcodes.IFNE, uInited));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, services, "getPlatformHelper", "()L" + platform + ";", false));
        ui.add(new LdcInsnNode("waila"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, platform, "isModLoaded", "(Ljava/lang/String;)Z", true));
        ui.add(new InsnNode(Opcodes.DUP));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$hasWaila", "Z"));
        ui.add(new JumpInsnNode(Opcodes.IFEQ, uSkipWaila));
        ui.add(new LdcInsnNode("com.anthonyhilyard.advancementplaques.compat.WailaHandler"));
        ui.add(new LdcInsnNode("disableWaila"));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resolveZeroArg", "(Ljava/lang/String;Ljava/lang/String;)L" + METHOD + ";", false));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$disableWaila", "L" + METHOD + ";"));
        ui.add(new LdcInsnNode("com.anthonyhilyard.advancementplaques.compat.WailaHandler"));
        ui.add(new LdcInsnNode("enableWaila"));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resolveZeroArg", "(Ljava/lang/String;Ljava/lang/String;)L" + METHOD + ";", false));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$enableWaila", "L" + METHOD + ";"));

        ui.add(uSkipWaila);
        ui.add(frameNew(new Object[] {plaqueArr}, new Object[0]));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, services, "getPlatformHelper", "()L" + platform + ";", false));
        ui.add(new LdcInsnNode("jade"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, platform, "isModLoaded", "(Ljava/lang/String;)Z", true));
        ui.add(new InsnNode(Opcodes.DUP));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$hasJade", "Z"));
        ui.add(new JumpInsnNode(Opcodes.IFEQ, uSkipJade));
        ui.add(new LdcInsnNode("com.anthonyhilyard.advancementplaques.compat.JadeHandler"));
        ui.add(new LdcInsnNode("disableJade"));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resolveZeroArg", "(Ljava/lang/String;Ljava/lang/String;)L" + METHOD + ";", false));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$disableJade", "L" + METHOD + ";"));
        ui.add(new LdcInsnNode("com.anthonyhilyard.advancementplaques.compat.JadeHandler"));
        ui.add(new LdcInsnNode("enableJade"));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resolveZeroArg", "(Ljava/lang/String;Ljava/lang/String;)L" + METHOD + ";", false));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$enableJade", "L" + METHOD + ";"));

        ui.add(uSkipJade);
        ui.add(frameNew(new Object[] {plaqueArr}, new Object[0]));
        ui.add(new InsnNode(Opcodes.ICONST_1));
        ui.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$compatInit", "Z"));

        ui.add(uInited);
        ui.add(frameNew(new Object[] {plaqueArr}, new Object[0]));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$hasWaila", "Z"));
        ui.add(new JumpInsnNode(Opcodes.IFNE, uCheckCfg));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$hasJade", "Z"));
        ui.add(new JumpInsnNode(Opcodes.IFEQ, uRet));

        ui.add(uCheckCfg);
        ui.add(frameNew(new Object[] {plaqueArr}, new Object[0]));
        ui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, apCfg, "getInstance", "()L" + apCfg + ";", false));
        ui.add(new FieldInsnNode(Opcodes.GETFIELD, apCfg, "hideWaila", "Ljava/util/function/Supplier;"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        ui.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ui.add(new JumpInsnNode(Opcodes.IFEQ, uRet));

        ui.add(new InsnNode(Opcodes.ICONST_0));
        ui.add(new VarInsnNode(Opcodes.ISTORE, 1)); // hasPlaque
        ui.add(new InsnNode(Opcodes.ICONST_0));
        ui.add(new VarInsnNode(Opcodes.ISTORE, 2)); // i

        Object[] uLoopLocals = new Object[] {plaqueArr, Opcodes.INTEGER, Opcodes.INTEGER};
        ui.add(uLoop);
        ui.add(frameNew(uLoopLocals, new Object[0]));
        ui.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ui.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ui.add(new JumpInsnNode(Opcodes.IF_ICMPGE, uAfterLoop));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ui.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ui.add(new InsnNode(Opcodes.AALOAD));
        ui.add(new JumpInsnNode(Opcodes.IFNULL, uNext));
        ui.add(new InsnNode(Opcodes.ICONST_1));
        ui.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ui.add(new JumpInsnNode(Opcodes.GOTO, uAfterLoop));

        ui.add(uNext);
        ui.add(frameNew(uLoopLocals, new Object[0]));
        ui.add(new IincInsnNode(2, 1));
        ui.add(new JumpInsnNode(Opcodes.GOTO, uLoop));

        ui.add(uAfterLoop);
        ui.add(frameNew(new Object[] {plaqueArr, Opcodes.INTEGER}, new Object[0]));
        ui.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ui.add(new JumpInsnNode(Opcodes.IFEQ, uEnable));
        // disable
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$disableWaila", "L" + METHOD + ";"));
        ui.add(new InsnNode(Opcodes.DUP));
        ui.add(new JumpInsnNode(Opcodes.IFNULL, uCheckDisJade));
        ui.add(new InsnNode(Opcodes.ACONST_NULL));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ui.add(uCheckDisJade);
        ui.add(frameNew(new Object[] {plaqueArr, Opcodes.INTEGER}, new Object[] {"java/lang/Object"}));
        ui.add(new InsnNode(Opcodes.POP));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$disableJade", "L" + METHOD + ";"));
        ui.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ui.add(new JumpInsnNode(Opcodes.IFNULL, uRet));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ui.add(new InsnNode(Opcodes.ACONST_NULL));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ui.add(new InsnNode(Opcodes.POP));
        ui.add(new InsnNode(Opcodes.RETURN));

        // enable
        ui.add(uEnable);
        ui.add(frameNew(new Object[] {plaqueArr, Opcodes.INTEGER}, new Object[0]));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$enableWaila", "L" + METHOD + ";"));
        ui.add(new InsnNode(Opcodes.DUP));
        ui.add(new JumpInsnNode(Opcodes.IFNULL, uCheckEnJade));
        ui.add(new InsnNode(Opcodes.ACONST_NULL));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ui.add(uCheckEnJade);
        ui.add(frameNew(new Object[] {plaqueArr, Opcodes.INTEGER}, new Object[] {"java/lang/Object"}));
        ui.add(new InsnNode(Opcodes.POP));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$enableJade", "L" + METHOD + ";"));
        ui.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ui.add(new JumpInsnNode(Opcodes.IFNULL, uRet));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ui.add(new InsnNode(Opcodes.ACONST_NULL));
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        ui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ui.add(new InsnNode(Opcodes.POP));

        ui.add(uRet);
        ui.add(frameNew(new Object[] {plaqueArr}, new Object[0]));
        ui.add(new InsnNode(Opcodes.RETURN));
        upd.maxStack = 3;
        upd.maxLocals = 4;
        cn.methods.add(upd);

        return "cached waila/jade isModLoaded + reflective Method handles + empty Object[] in ToastManagerWrapper";
    }

    // ---- 6. jegn AnimatedGunItem.rendererItemStack ----

    private static String patchJegnAnimatedGunItem(ClassNode cn) {
        if (findField(cn, "oalgo$gunInit") != null) {
            return null;
        }
        String owner = cn.name;
        String animTest = "com/geckolib/animation/state/AnimationTest";
        MethodNode mn = requireMethod(cn, "rendererItemStack", "(L" + animTest + ";)L" + ITEM_STACK + ";");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$gunInit", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$itemStackTicket", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getDataOrDefault", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$lastAnimTestClass", "Ljava/lang/Class;", null, null));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }

        // Locals: 0=test, 1=ticket, 2=testCls, 3=method, 4=res
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lInited = new LabelNode();
        LabelNode lResolve = new LabelNode();
        LabelNode lInvoke = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/ReflectiveOperationException"));

        InsnList il = mn.instructions;
        il.add(lTryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$gunInit", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lInited));
        il.add(new LdcInsnNode("ttv.migami.jeg.client.render.gun.AnimatedGunRenderer"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("ITEM_STACK"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$itemStackTicket", "Ljava/lang/Object;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$gunInit", "Z"));

        il.add(lInited);
        il.add(frameNew(new Object[] {animTest}, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$itemStackTicket", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // Read volatile oalgo$lastAnimTestClass first, then oalgo$getDataOrDefault
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastAnimTestClass", "Ljava/lang/Class;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lResolve));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$getDataOrDefault", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInvoke));

        il.add(lResolve);
        il.add(frameNew(new Object[] {animTest, "java/lang/Object", "java/lang/Class"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("getDataOrDefault"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new LdcInsnNode(org.objectweb.asm.Type.getObjectType("java/lang/Object")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)L" + METHOD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // Write non-volatile method before volatile class
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$getDataOrDefault", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastAnimTestClass", "Ljava/lang/Class;"));

        il.add(lInvoke);
        il.add(frameNew(new Object[] {animTest, "java/lang/Object", "java/lang/Class", METHOD}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(frameNew(new Object[] {animTest}, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(frameNew(new Object[] {animTest}, new Object[] {"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$gunInit", "Z"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.maxStack = 6;
        mn.maxLocals = 5;
        return "lazily cached AnimatedGunRenderer.ITEM_STACK + getDataOrDefault Method in AnimatedGunItem.rendererItemStack";
    }

    // ---- 7. Re-Avaritia JeiTooltipDeduplication.isJadeItemModNameTooltipEnabled ----

    private static String patchAvaritiaJeiDedup(ClassNode cn) {
        if (findField(cn, "oalgo$jadeInit") != null) {
            return null;
        }
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, "isJadeItemModNameTooltipEnabled", "()Z");

        ensureEmptyArgsField(cn, "oalgo$EMPTY_ARGS");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$jadeInit", "Z", null, null));
        int sf = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        cn.fields.add(new FieldNode(sf, "oalgo$jadeLoaded", "Z", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$getMethod", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$generalMethod", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(sf, "oalgo$showMethod", "L" + METHOD + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$lastGeneralClass", "Ljava/lang/Class;", null, null));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }

        // Locals: 0=cls/cfg, 1=gen, 2=genCls, 3=showM
        LabelNode lInited = new LabelNode();
        LabelNode lInitTryStart = new LabelNode();
        LabelNode lInitTryEnd = new LabelNode();
        LabelNode lInitCatch = new LabelNode();
        LabelNode lSetInit = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lCallTryStart = new LabelNode();
        LabelNode lCallTryEnd = new LabelNode();
        LabelNode lCallCatch = new LabelNode();
        LabelNode lResolveShow = new LabelNode();
        LabelNode lInvokeShow = new LabelNode();

        for (String ex : new String[] {"java/lang/ClassNotFoundException", "java/lang/NoSuchMethodException", "java/lang/LinkageError"}) {
            mn.tryCatchBlocks.add(new TryCatchBlockNode(lInitTryStart, lInitTryEnd, lInitCatch, ex));
        }
        for (String ex : new String[] {"java/lang/ClassNotFoundException", "java/lang/IllegalAccessException", "java/lang/NoSuchMethodException", "java/lang/reflect/InvocationTargetException", "java/lang/LinkageError"}) {
            mn.tryCatchBlocks.add(new TryCatchBlockNode(lCallTryStart, lCallTryEnd, lCallCatch, ex));
        }

        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$jadeInit", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lInited));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOD_LIST, "get", "()L" + MOD_LIST + ";", false));
        il.add(new LdcInsnNode("jade"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_LIST, "isLoaded", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSetInit));

        il.add(lInitTryStart);
        il.add(new LdcInsnNode("snownee.jade.api.config.IWailaConfig"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("get"));
        emitEmptyClassArray(il);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)L" + METHOD + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$getMethod", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("general"));
        emitEmptyClassArray(il);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)L" + METHOD + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$generalMethod", "L" + METHOD + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$jadeLoaded", "Z"));
        il.add(lInitTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lSetInit));

        il.add(lInitCatch);
        il.add(frameNew(new Object[0], new Object[] {"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lSetInit);
        il.add(frameNew(new Object[0], new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$jadeInit", "Z"));

        il.add(lInited);
        il.add(frameNew(new Object[0], new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$jadeLoaded", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        il.add(lCallTryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$getMethod", "L" + METHOD + ";"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$generalMethod", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastGeneralClass", "Ljava/lang/Class;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lResolveShow));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$showMethod", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInvokeShow));

        il.add(lResolveShow);
        il.add(frameNew(new Object[] {"java/lang/Object", "java/lang/Object", "java/lang/Class"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("showItemModNameTooltip"));
        emitEmptyClassArray(il);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)L" + METHOD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$showMethod", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastGeneralClass", "Ljava/lang/Class;"));

        il.add(lInvokeShow);
        il.add(frameNew(new Object[] {"java/lang/Object", "java/lang/Object", "java/lang/Class", METHOD}, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(lCallTryEnd);
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCallCatch);
        il.add(frameNew(new Object[0], new Object[] {"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lFalse);
        il.add(frameNew(new Object[0], new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 4;
        mn.maxLocals = 4;
        return "lazily cached ModList.isLoaded(jade) + 3 IWailaConfig Method handles + empty Object[]";
    }

    // ---- 8a. artifacts LootrCompat.useVanillaTextures ----

    private static String patchArtifactsLootrCompat(ClassNode cn) {
        if (findField(cn, "oalgo$init") != null) {
            return null;
        }
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, "useVanillaTextures", "()Z");

        ensureEmptyArgsField(cn, "oalgo$EMPTY_ARGS");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$init", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$method", "L" + METHOD + ";", null, null));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }

        LabelNode lInitStart = new LabelNode();
        LabelNode lInitEnd = new LabelNode();
        LabelNode lInitCatch = new LabelNode();
        LabelNode lSetInit = new LabelNode();
        LabelNode lInited = new LabelNode();
        LabelNode lCallStart = new LabelNode();
        LabelNode lCallEnd = new LabelNode();
        LabelNode lCallCatch = new LabelNode();
        LabelNode lFalse = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lInitStart, lInitEnd, lInitCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCallStart, lCallEnd, lCallCatch, "java/lang/Throwable"));

        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$init", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lInited));
        il.add(lInitStart);
        il.add(new LdcInsnNode("noobanidus.mods.lootr.common.api.LootrAPI"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("isVanillaTextures"));
        emitEmptyClassArray(il);
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)L" + METHOD + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$method", "L" + METHOD + ";"));
        il.add(lInitEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lSetInit));
        il.add(lInitCatch);
        il.add(frameNew(new Object[0], new Object[] {"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lSetInit);
        il.add(frameNew(new Object[0], new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$init", "Z"));

        il.add(lInited);
        il.add(frameNew(new Object[0], new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$method", "L" + METHOD + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(lCallStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(lCallEnd);
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCallCatch);
        il.add(frameNew(new Object[] {METHOD}, new Object[] {"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lFalse);
        il.add(frameNew(new Object[0], new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 4;
        mn.maxLocals = 1;
        return "lazily cached LootrAPI.isVanillaTextures Method + empty Object[]";
    }

    // ---- 8b. artifacts ItemSubCategoryListEntry.extractRenderState (cloth-config 26.4 ABI) ----

    private static String patchArtifactsItemSubCategory(ClassNode cn) {
        String oldDesc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIIIIIIZF)V";
        String newDesc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIIIIZ)V";
        String superOwner = "me/shedaniel/clothconfig2/gui/entries/SubCategoryListEntry";

        MethodNode oldM = findMethod(cn, "extractRenderState", oldDesc);
        MethodNode newM = findMethod(cn, "extractRenderState", newDesc);
        if (oldM == null && newM != null) {
            return null;
        }
        if (oldM == null) {
            throw new IllegalStateException("ItemSubCategoryListEntry: missing extractRenderState " + oldDesc);
        }

        // Verify and remove iload 7 (mouseX), iload 8 (mouseY), fload 10 (delta); remap iload 9 (isHovered) -> iload 7
        boolean sawSuper = false;
        for (AbstractInsnNode n : oldM.instructions.toArray()) {
            if (n instanceof VarInsnNode vi) {
                if ((vi.getOpcode() == Opcodes.ILOAD && (vi.var == 7 || vi.var == 8))
                        || (vi.getOpcode() == Opcodes.FLOAD && vi.var == 10)) {
                    oldM.instructions.remove(vi);
                } else if (vi.getOpcode() == Opcodes.ILOAD && vi.var == 9) {
                    vi.var = 7;
                } else if (vi.var >= 7) {
                    throw new IllegalStateException("ItemSubCategoryListEntry: unexpected local var slot " + vi.var);
                }
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && superOwner.equals(mi.owner)
                    && "extractRenderState".equals(mi.name)
                    && oldDesc.equals(mi.desc)) {
                mi.desc = newDesc;
                sawSuper = true;
            }
        }
        if (!sawSuper) {
            throw new IllegalStateException("ItemSubCategoryListEntry: missing invokespecial " + superOwner + ".extractRenderState");
        }
        oldM.desc = newDesc;
        oldM.signature = null;
        if (oldM.localVariables != null) {
            Iterator<LocalVariableNode> it = oldM.localVariables.iterator();
            while (it.hasNext()) {
                LocalVariableNode lv = it.next();
                if (lv.index == 7 || lv.index == 8 || lv.index == 10) {
                    it.remove();
                } else if (lv.index == 9) {
                    lv.index = 7;
                }
            }
        }
        if (oldM.parameters != null && oldM.parameters.size() == 10) {
            List<ParameterNode> kept = new ArrayList<>(7);
            for (int i = 0; i < 10; i++) {
                if (i == 6 || i == 7 || i == 9) {
                    continue;
                }
                kept.add(oldM.parameters.get(i));
            }
            oldM.parameters = kept;
        }
        oldM.maxLocals = 8;
        return "updated extractRenderState override & super call from 10-param to 7-param cloth-config 26.4 descriptor";
    }

    // ---- 9. bettercombat PatternMatching.matches ----

    private static String patchBetterCombatPatternMatching(ClassNode cn) {
        if (findField(cn, "oalgo$CACHE") != null) {
            return null;
        }
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, "matches", "(Ljava/lang/String;Ljava/lang/String;)Z");

        int replaced = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && PATTERN.equals(mi.owner)
                    && "compile".equals(mi.name)
                    && ("(Ljava/lang/String;I)L" + PATTERN + ";").equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                if (prev instanceof InsnNode && prev.getOpcode() == Opcodes.ICONST_2) {
                    mn.instructions.remove(prev);
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, owner, "oalgo$compile", "(Ljava/lang/String;)L" + PATTERN + ";", false
                    ));
                    replaced++;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("PatternMatching.matches: expected 1 Pattern.compile(str, 2), found " + replaced);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$CACHE",
            "L" + CHM + ";",
            null,
            null
        ));
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, CHM));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$CACHE", "L" + CHM + ";"));
        prependClinit(cn, init);

        // private static synthetic Pattern oalgo$compile(String regex)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$compile",
            "(Ljava/lang/String;)L" + PATTERN + ";",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lRetP = new LabelNode();
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$CACHE", "L" + CHM + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, PATTERN));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lMiss);
        hi.add(frameNew(new Object[] {"java/lang/String", PATTERN}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new InsnNode(Opcodes.ICONST_2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PATTERN, "compile", "(Ljava/lang/String;I)L" + PATTERN + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$CACHE", "L" + CHM + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "size", "()I", false));
        pushInt(hi, 2048);
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetP));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$CACHE", "L" + CHM + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, PATTERN));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lRetP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lRetP);
        hi.add(frameNew(new Object[] {"java/lang/String", PATTERN}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 3;
        helper.maxLocals = 3;
        cn.methods.add(helper);

        return "cached Pattern.compile(regex, CASE_INSENSITIVE) in bounded 2048-entry ConcurrentHashMap";
    }

    // ---- 10. Create Encased WoodenCogwheelBlockEntityRenderer.renderSafe ----

    private static String patchCreateEncasedCogwheel(ClassNode cn) {
        MethodNode mn = requireMethod(
            cn,
            "renderSafe",
            "(Lcom/simibubi/create/content/kinetics/simpleRelays/BracketedKineticBlockEntity;FLcom/mojang/blaze3d/vertex/PoseStack;Lcom/simibubi/create/foundation/render/MultiBufferSource;II)V"
        );
        int replaced = 0;
        int already = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)) {
                AbstractInsnNode r2 = prevReal(mi.getPrevious());
                AbstractInsnNode r1 = r2 != null ? prevReal(r2.getPrevious()) : null;
                if (r1 instanceof LdcInsnNode l1 && "_large_cogwheel".equals(l1.cst)
                        && r2 instanceof LdcInsnNode l2 && "".equals(l2.cst)) {
                    if ("replaceAll".equals(mi.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                        mi.name = "replace";
                        mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                        replaced++;
                    } else if ("replace".equals(mi.name) && "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;".equals(mi.desc)) {
                        already++;
                    }
                }
            }
        }
        if (replaced == 0 && already == 2) {
            return null;
        }
        if (replaced != 2) {
            throw new IllegalStateException("WoodenCogwheelBlockEntityRenderer: expected 2 replaceAll sites, found " + replaced + " (already=" + already + ")");
        }
        return "swapped 2 literal String.replaceAll(\"_large_cogwheel\", \"\") calls to String.replace";
    }

    // ---- 11a. ars_nouveau AlakarkinosRecipeCategory.draw ----

    private static String patchArsAlakarkinos(ClassNode cn) {
        if (findField(cn, "oalgo$DIGIT_PAT") != null) {
            return null;
        }
        String owner = cn.name;
        MethodNode mn = requireMethod(
            cn,
            "draw",
            "(L" + RECIPE_HOLDER + ";Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V"
        );
        int repDigit = 0;
        int repUnder = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && "java/lang/String".equals(mi.owner)
                    && "replaceAll".equals(mi.name)
                    && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode r2 = prevReal(mi.getPrevious());
                AbstractInsnNode r1 = r2 != null ? prevReal(r2.getPrevious()) : null;
                if (r1 instanceof LdcInsnNode l1 && "_[0-9]".equals(l1.cst)
                        && r2 instanceof LdcInsnNode l2 && "".equals(l2.cst)) {
                    mn.instructions.remove(r1);
                    mn.instructions.remove(r2);
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, owner, "oalgo$stripDigit", "(Ljava/lang/String;)Ljava/lang/String;", false
                    ));
                    repDigit++;
                } else if (r1 instanceof LdcInsnNode l1 && "_".equals(l1.cst)
                        && r2 instanceof LdcInsnNode l2 && " ".equals(l2.cst)) {
                    mi.name = "replace";
                    mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                    repUnder++;
                }
            }
        }
        if (repDigit != 1 || repUnder != 1) {
            throw new IllegalStateException("AlakarkinosRecipeCategory.draw: expected 1 digit + 1 underscore replaceAll, found " + repDigit + "/" + repUnder);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$DIGIT_PAT",
            "L" + PATTERN + ";",
            null,
            null
        ));
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$stripDigit",
            "(Ljava/lang/String;)Ljava/lang/String;",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lReady = new LabelNode();
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$DIGIT_PAT", "L" + PATTERN + ";"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lReady));
        hi.add(new LdcInsnNode("_[0-9]"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PATTERN, "compile", "(Ljava/lang/String;)L" + PATTERN + ";", false));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$DIGIT_PAT", "L" + PATTERN + ";"));
        hi.add(lReady);
        hi.add(frameNew(new Object[] {"java/lang/String", PATTERN}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PATTERN, "matcher", "(Ljava/lang/CharSequence;)L" + MATCHER + ";", false));
        hi.add(new LdcInsnNode(""));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCHER, "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        return "cached Pattern(\"_[0-9]\") lazily + swapped literal replaceAll(\"_\", \" \") to String.replace";
    }

    // ---- 11b & 12. Cached ModList.get().isLoaded(modId) ----

    private static String patchCachedModLoadedCall(
        ClassNode cn,
        String methodName,
        String methodDesc,
        String modId,
        String fieldName,
        String helperName
    ) {
        if (findField(cn, fieldName) != null) {
            return null;
        }
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int replaced = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && MOD_LIST.equals(mi.owner)
                    && "isLoaded".equals(mi.name)
                    && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                AbstractInsnNode ldc = prevReal(mi.getPrevious());
                AbstractInsnNode get = ldc != null ? prevReal(ldc.getPrevious()) : null;
                if (ldc instanceof LdcInsnNode l && modId.equals(l.cst)
                        && get instanceof MethodInsnNode gm
                        && MOD_LIST.equals(gm.owner)
                        && "get".equals(gm.name)) {
                    mn.instructions.remove(get);
                    mn.instructions.remove(ldc);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, "()Z", false));
                    replaced++;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException(owner + "." + methodName + ": expected 1 ModList.isLoaded(\"" + modId + "\"), found " + replaced);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName,
            "I",
            null,
            null
        ));
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName,
            "()Z",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lSet = new LabelNode();
        LabelNode lFalseVal = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, "I"));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MOD_LIST, "get", "()L" + MOD_LIST + ";", false));
        hi.add(new LdcInsnNode(modId));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_LIST, "isLoaded", "(Ljava/lang/String;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lFalseVal));
        hi.add(new InsnNode(Opcodes.ICONST_2));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lSet));
        hi.add(lFalseVal);
        hi.add(frameNew(new Object[] {Opcodes.INTEGER}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(lSet);
        hi.add(frameNew(new Object[] {Opcodes.INTEGER}, new Object[] {Opcodes.INTEGER}));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 0));
        hi.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, fieldName, "I"));
        hi.add(lDone);
        hi.add(frameNew(new Object[] {Opcodes.INTEGER}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new InsnNode(Opcodes.ICONST_2));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRetFalse));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lRetFalse);
        hi.add(frameNew(new Object[] {Opcodes.INTEGER}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        return "lazily cached ModList.get().isLoaded(\"" + modId + "\") in " + fieldName;
    }

    // ---- 13. oritech StabilizedEnchanterScreen.tickExtra ----

    private static String patchOritechEnchanterScreen(ClassNode cn) {
        if (findField(cn, "oalgo$lastEnchStack") != null) {
            return null;
        }
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, "tickExtra", "()V");

        // Locate `getstatic Registries.ENCHANTMENT` -> walk back to `aload_0; getfield menu` right after pc 103's FrameNode
        AbstractInsnNode enchStart = null;
        FrameNode startFrame = null;
        VarInsnNode enchStore = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/core/registries/Registries".equals(fi.owner)
                    && "ENCHANTMENT".equals(fi.name)) {
                // Walk backwards to `aload_0` whose next is `getfield menu`
                AbstractInsnNode cur = prevReal(fi.getPrevious());
                for (int s = 0; cur != null && s < 10; s++, cur = prevReal(cur.getPrevious())) {
                    if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        AbstractInsnNode nr = nextReal(vi.getNext());
                        if (nr instanceof FieldInsnNode gf && "menu".equals(gf.name)) {
                            enchStart = vi;
                            AbstractInsnNode back = vi.getPrevious();
                            while (back != null && back.getOpcode() < 0) {
                                if (back instanceof FrameNode fn) {
                                    startFrame = fn;
                                    break;
                                }
                                back = back.getPrevious();
                            }
                            break;
                        }
                    }
                }
                // Walk forward to `anyMatch` -> `istore 6`
                AbstractInsnNode fwd = nextReal(fi.getNext());
                for (int s = 0; fwd != null && s < 25; s++, fwd = nextReal(fwd.getNext())) {
                    if (fwd instanceof MethodInsnNode am && "anyMatch".equals(am.name)) {
                        AbstractInsnNode is = nextReal(am.getNext());
                        if (is instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ISTORE) {
                            enchStore = vs;
                        }
                        break;
                    }
                }
                break;
            }
        }
        if (enchStart == null || startFrame == null || enchStore == null) {
            throw new IllegalStateException("StabilizedEnchanterScreen.tickExtra: could not locate ENCHANTMENT stream");
        }
        int resVar = enchStore.var;

        // Build frame at enchStart and afterStore by copying startFrame.local
        Object[] baseLocals = startFrame.local.toArray(new Object[0]);
        Object[] afterLocals = new Object[Math.max(baseLocals.length, resVar + 1)];
        for (int i = 0; i < afterLocals.length; i++) {
            afterLocals[i] = i < baseLocals.length ? baseLocals[i] : Opcodes.TOP;
        }
        afterLocals[resVar] = Opcodes.INTEGER;
        // Ensure local 5 (Registry) is compatible with TOP or Registry via aconst_null; astore 5 on fast path
        if (resVar > 5 && afterLocals.length > 5 && afterLocals[5] == Opcodes.TOP) {
            afterLocals[5] = "net/minecraft/core/Registry";
        }

        LabelNode lCompute = new LabelNode();
        LabelNode lAfterStore = new LabelNode();

        // Insert cache check right before enchStart:
        // int c = this.oalgo$checkCanEnchant(local1);
        // if (c >= 0) { local5 = null; local6 = c; goto lAfterStore; }
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$checkCanEnchant", "(L" + ITEM_STACK + ";)I", false));
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new JumpInsnNode(Opcodes.IFLT, lCompute));
        pre.add(new VarInsnNode(Opcodes.ISTORE, resVar));
        pre.add(new InsnNode(Opcodes.ACONST_NULL));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 5));
        pre.add(new JumpInsnNode(Opcodes.GOTO, lAfterStore));
        pre.add(lCompute);
        pre.add(frameNew(baseLocals, new Object[] {Opcodes.INTEGER}));
        pre.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(enchStart, pre);

        // Insert cache store right after `istore resVar`
        InsnList post = new InsnList();
        post.add(new VarInsnNode(Opcodes.ALOAD, 0));
        post.add(new VarInsnNode(Opcodes.ALOAD, 1));
        post.add(new VarInsnNode(Opcodes.ILOAD, resVar));
        post.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$storeCanEnchant", "(L" + ITEM_STACK + ";Z)V", false));
        post.add(lAfterStore);
        post.add(frameNew(afterLocals, new Object[0]));
        mn.instructions.insert(enchStore, post);

        int facc = Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC;
        cn.fields.add(new FieldNode(facc, "oalgo$lastEnchStack", "L" + ITEM_STACK + ";", null, null));
        cn.fields.add(new FieldNode(facc, "oalgo$lastCanEnchant", "Z", null, null));

        // private synthetic int oalgo$checkCanEnchant(ItemStack stack)
        MethodNode chk = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            "oalgo$checkCanEnchant",
            "(L" + ITEM_STACK + ";)I",
            null,
            null
        );
        InsnList ci = chk.instructions;
        LabelNode cMiss = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastEnchStack", "L" + ITEM_STACK + ";"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new JumpInsnNode(Opcodes.IFNULL, cMiss));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cMiss));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastCanEnchant", "Z"));
        ci.add(new InsnNode(Opcodes.IRETURN));
        ci.add(cMiss);
        ci.add(frameNew(new Object[] {owner, ITEM_STACK, ITEM_STACK}, new Object[0]));
        ci.add(new InsnNode(Opcodes.ICONST_M1));
        ci.add(new InsnNode(Opcodes.IRETURN));
        chk.maxStack = 2;
        chk.maxLocals = 3;
        cn.methods.add(chk);

        // private synthetic void oalgo$storeCanEnchant(ItemStack stack, boolean val)
        MethodNode sto = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            "oalgo$storeCanEnchant",
            "(L" + ITEM_STACK + ";Z)V",
            null,
            null
        );
        InsnList si = sto.instructions;
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        si.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastEnchStack", "L" + ITEM_STACK + ";"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ILOAD, 2));
        si.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastCanEnchant", "Z"));
        si.add(new InsnNode(Opcodes.RETURN));
        sto.maxStack = 2;
        sto.maxLocals = 3;
        cn.methods.add(sto);

        return "cached ENCHANTMENT registry stream().anyMatch result per ItemStack (isSameItemSameComponents)";
    }
}
"""


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    if not replacements:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".swarm_w2_perf.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in seen:
                    continue
                if SIG_ENTRY_RE.match(name):
                    continue
                seen.add(name)
                if name in replacements:
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, replacements[name])
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def find_asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    names = {Path(j).name for j in jars}
    for pref in ("asm-", "asm-tree-", "asm-util-"):
        if not any(n.startswith(pref) for n in names):
            raise FileNotFoundError(f"Missing {pref}*.jar under {asm_dir}")
    return os.pathsep.join(jars)


def run_asm(
    *,
    mods_dir: Path,
    apply: bool,
    asm_dir: Path,
    java_exe: Path,
    javac_exe: Path,
) -> tuple[list[str], list[str]]:
    cp = find_asm_classpath(asm_dir)
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac not found: {javac_exe}")
    if not java_exe.is_file():
        raise FileNotFoundError(f"java not found: {java_exe}")

    with tempfile.TemporaryDirectory(prefix="swarm_w2_perf_") as td:
        td_path = Path(td)
        src = td_path / "SwarmW2PerfAsmPatcher.java"
        src.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        cmd = [str(java_exe), "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmW2PerfAsmPatcher"]
        cmd.append("--apply" if apply else "--check")
        cls_files: dict[str, Path] = {}
        active_specs: list[tuple[str, str, str]] = []
        for kind, jar_name, entry in ASM_SPECS:
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                raise FileNotFoundError(f"Missing target jar: {jar_path}")
            with zipfile.ZipFile(jar_path, "r") as zf:
                data = zf.read(entry)
            p = td_path / f"{kind}.class"
            p.write_bytes(data)
            cls_files[kind] = p
            active_specs.append((kind, jar_name, entry))
            cmd.extend([kind, str(p)])

        run = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.returncode not in (0, 10):
            raise RuntimeError(f"ASM patcher failed (rc={run.returncode}):\n{run.stdout}\n{run.stderr}")

        needed: list[str] = []
        patched: list[str] = []
        pending_writes: dict[str, dict[str, bytes]] = {}
        for line in run.stdout.splitlines():
            if line.startswith("ASM_NEEDED "):
                msg = line[len("ASM_NEEDED "):]
                kind = msg.split(":", 1)[0].strip()
                jar_name = next(j for k, j, _ in active_specs if k == kind)
                needed.append(f"{jar_name}: {msg}")
            elif line.startswith("ASM_PATCHED "):
                msg = line[len("ASM_PATCHED "):]
                kind = msg.split(":", 1)[0].strip()
                jar_name, entry = next((j, e) for k, j, e in active_specs if k == kind)
                pending_writes.setdefault(jar_name, {})[entry] = cls_files[kind].read_bytes()
                patched.append(f"{jar_name}: {msg}")

        for jar_name, repls in pending_writes.items():
            rewrite_jar_atomic(mods_dir / jar_name, repls)
        return needed, patched


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Wave 2 hot-path perf & artifacts ABI patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify all 13 jars are patched.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply all 13 jar patches idempotently.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR, help="OW2 ASM 9.x library root.")
    parser.add_argument("--java", type=Path, default=DEFAULT_JAVA, help="Path to java executable.")
    parser.add_argument("--javac", type=Path, default=DEFAULT_JAVAC, help="Path to javac executable.")
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    needed, patched = run_asm(
        mods_dir=mods_dir,
        apply=is_apply,
        asm_dir=args.asm_dir,
        java_exe=args.java,
        javac_exe=args.javac,
    )

    if is_apply:
        if patched:
            for line in patched:
                print(f"[PATCHED] {line}")
            print(f"SUMMARY: applied {len(patched)} change(s) in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0
    if needed:
        for line in needed:
            print(f"[NEEDED] {line}")
        print(f"SUMMARY: {len(needed)} pending change(s) in {mods_dir}")
        return 1
    print(f"SUMMARY: OK (all {len(OWNED_JARS)} Wave 2 perf jars verified clean) in {mods_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
