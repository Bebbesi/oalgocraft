#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset/mixin patcher for OalgoCraft 26.4
Slice JAR-18 (Decor & Building):
  - Supplementaries-Suite-26.4.jar
  - Quark-Suite-26.4.jar
  - Macaws-Suite-26.4.jar
  - cluttered-26.4.jar
(FramedBlocks-12.0.0.jar and dramaticdoors-26.4.jar audited clean; untouched.)

Strictly enforces Java 25 + MC 26.4 invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES / EXPAND_FRAMES)
  - Explicit FrameNodes verified with CheckClassAdapter + BasicVerifier
  - Preserves ZIP_STORED for nested META-INF/jarjar/*.jar
  - Strips META-INF/*.SF/.RSA/.DSA/.EC signatures
  - Atomic temp-file write + ZIP integrity check + idempotent --check/--apply

Summary of fixes & optimizations:
  1. Supplementaries-Suite-26.4.jar:
     - Dedicated-server NoClassDefFoundError fix: erase client-only PoseStack /
       HumanoidModel / HumanoidRenderState parameter types to Object on
       IFirstPersonAnimationProvider#animateItemFirstPerson and
       IThirdPersonAnimationProvider#poseArm, update ClientAnimationExtension call sites,
       and insert CHECKCAST + F_FULL frame/LVT updates in all 9 implementors
       (ParachuteItem, AmethystTuningForkItem, BubbleBlowerAnimation, FluteAnimation,
       SlingshotAnimation, FlagAnimation, CandleHolderRendererExtension,
       LanternRendererExtension, TorchRendererExtension), plus erase client-only
       BlockAndTintGetter -> Object on BoilingWaterCauldronBlock#getWaterColor and
       update its call sites in BoilingWaterCauldronBlock &
       ClientBoundPlaySplashParticlesMessage.
     - Demote ForgeConfigHolder#onConfigChange boot log spam ("Sending changed configs
       to client") from LOGGER.info to LOGGER.debug.
     - Thread-safety fixes: RoadSignStructure.VALID_BIOMES -> ConcurrentHashMap.newKeySet(),
       WeakHashSet synchronized backing map + snapshot iterator(), HolderRef#getHolder &
       #invalidateCache synchronized, RegHelperImpl.RUN_LATER -> CopyOnWriteArrayList,
       Moonlight.DEPENDENTS -> ConcurrentHashMap.newKeySet(), GlobalCachedStrategy
       NEEDS_REGEN/LAST_KNOWN_HASH -> ConcurrentHashMap + null-safe needsRegeneration().
     - Hot-path opts: bounded CHM Pattern cache (cap 512) in BlockTypeResTransformer#
       replaceFullGenericType, lazy constant Block.box() hoisting in SaltBlock &
       WoodenRailBlock getCollisionShape(), lazy Enum.values() caching in 9 concrete
       classes (RenderUtil, RockSalt{Block,CrystalBlock,Slab,Stairs,Wall},
       NephriteSiphonBlock, FlammableLiquidBlock, SpringLauncherBlock).
     - Assets/data/mixins: bump 6 mixin JSONs to JAVA_25; mark "#amendments:wall_lanterns"
       required:false in mineable/pickaxe.json; fix suppsquared gold_lantern_wall{,_long}.json
       parent/textures to amendments:block/wall_lantern_template + wall_lantern_gold;
       add missing spelunkery en_us.json keys (polished_quartz_block, sulfur_geyser).

  2. Quark-Suite-26.4.jar:
     - Biolith VerifyError fix: repair ResilientPlacedFeatureIndexer#collectIndexedFeatures
       StackMapTable frame before `aload 11; astore 7` (change F_SAME -> F_APPEND
       [Holder, IndexedFeature]) so both @210 (`aload 11`) and @217 (`chop 3` -> 9 locals
       for `iinc 8, 1`) pass HotSpot `-Xverify:all`.
     - Biolith global lock-contention fix: replace Hashtable + synchronized
       BiomePerimetersImpl#getOrCreateInstance with lock-free ConcurrentHashMap get()/
       putIfAbsent(), and reuse existing $j25$get$0() for Direction8.values() in
       getPerimeterDistance & getEightWayClockwiseRotation.
     - Thread-safety fixes: GoldToolsHaveFortuneModule.BUILTIN_ENCHANTMENTS ->
       ConcurrentHashMap; PistonsMoveTileEntitiesModule private movements &
       delayedUpdates -> Collections.synchronizedMap(new WeakHashMap<>()) + inner
       ConcurrentHashMap.
     - Hot-path opts: MethodHandle.invokeExact acceleration (with automatic fallback)
       for ForgeEventsRemapper event constructor/field wrappers; zero-alloc per-frame
       Block -> SpriteId[6] fast cache + ConcurrentHashMap MATERIAL_MAP in
       VariantChestRenderer#getCustomSprite; zero-alloc bit-exact LCG + literal check
       for VariantAnimalTexturesModule$Client#getBeeTexture; lazy Enum.values() caching
       in 5 concrete classes (CopperPipeBlock, BasePipeBlock, WoodPostBlock, Stool,
       FoxhoundBegGoal).
     - Assets/mixins: bump 5 mixin JSONs to JAVA_25; fix quark feeding_trough.json
       parent -> quark:block/trough_empty and dyed_item_frame_frame.json parent ->
       quark:block/dyed_item_frame.

  3. Macaws-Suite-26.4.jar:
     - Uncached VoxelShape memoization (lazy bounded ConcurrentHashMap<BlockState,
       VoxelShape>, cap 4096) on BalconyRailing#{getShape,getCollisionShape} and
       FenceHitbox#getShape.
     - Asset fixes: fix 24 mcwfurnitures desk/*_desk.json missing parent ->
       mcwfurnitures:block/parent/desk_single, and mcwbridges rope/spruce_corner.json
       missing parent/textures -> mcwbridges:block/bridge/rope/parent/corner_clear.

  4. cluttered-26.4.jar:
     - Uncached VoxelShape memoization (lazy bounded ConcurrentHashMap<BlockState,
       VoxelShape>, cap 4096) on 10 verified pure-BlockState block shape methods
       (BirdhouseBlock#getCollisionShape, PastelChairBlock, SeaGemLanternBlock,
       ConfectioneryTableBlock, PastelBedBlock, SewingTableBlock, TableBlock,
       WeddingArchBlock, CardIndexBlock, PastelWardrobeBlock).
     - Lang fix: add missing block.cluttered.mushroom_flat key in en_us.json.

Usage:
  python -B port/tools/patch_s50_jar_18_26_4.py --check <mods_dir_or_jar> [--asm-dir <path>]
  python -B port/tools/patch_s50_jar_18_26_4.py --apply <mods_dir_or_jar> [--asm-dir <path>]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS: tuple[str, ...] = (
    "Supplementaries-Suite-26.4.jar",
    "Quark-Suite-26.4.jar",
    "Macaws-Suite-26.4.jar",
    "cluttered-26.4.jar",
)

SUPP_MIXINS: tuple[str, ...] = (
    "amendments-common.mixins.json",
    "amendments.mixins.json",
    "moonlight-common.mixins.json",
    "moonlight.mixins.json",
    "supplementaries-common.mixins.json",
    "supplementaries.mixins.json",
)

QUARK_MIXINS: tuple[str, ...] = (
    "biolith.mixins.json",
    "quark.mixins.json",
    "quark_integrations.mixins.json",
    "zeta.mixins.json",
    "zeta_forge.mixins.json",
)

SUPP_BYTECODE_CLASSES: tuple[str, ...] = (
    "net/mehvahdjukaar/moonlight/api/item/IFirstPersonAnimationProvider.class",
    "net/mehvahdjukaar/moonlight/api/item/IThirdPersonAnimationProvider.class",
    "net/mehvahdjukaar/moonlight/api/item/ClientAnimationExtension.class",
    "com/ordana/spelunkery/items/ParachuteItem.class",
    "com/ordana/spelunkery/items/AmethystTuningForkItem.class",
    "net/mehvahdjukaar/supplementaries/client/renderers/items/BubbleBlowerAnimation.class",
    "net/mehvahdjukaar/supplementaries/client/renderers/items/FluteAnimation.class",
    "net/mehvahdjukaar/supplementaries/client/renderers/items/SlingshotAnimation.class",
    "net/mehvahdjukaar/supplementaries/client/renderers/items/FlagAnimation.class",
    "net/mehvahdjukaar/amendments/client/renderers/CandleHolderRendererExtension.class",
    "net/mehvahdjukaar/amendments/client/renderers/LanternRendererExtension.class",
    "net/mehvahdjukaar/amendments/client/renderers/TorchRendererExtension.class",
    "net/mehvahdjukaar/amendments/common/block/BoilingWaterCauldronBlock.class",
    "net/mehvahdjukaar/amendments/common/network/ClientBoundPlaySplashParticlesMessage.class",
    "net/mehvahdjukaar/moonlight/api/platform/configs/platform/ForgeConfigHolder.class",
    "net/mehvahdjukaar/supplementaries/common/worldgen/RoadSignStructure.class",
    "net/mehvahdjukaar/moonlight/api/misc/WeakHashSet.class",
    "net/mehvahdjukaar/moonlight/api/misc/HolderRef.class",
    "net/mehvahdjukaar/moonlight/api/platform/platform/RegHelperImpl.class",
    "net/mehvahdjukaar/moonlight/core/Moonlight.class",
    "net/mehvahdjukaar/moonlight/api/resources/pack/GlobalCachedStrategy.class",
    "net/mehvahdjukaar/moonlight/api/resources/BlockTypeResTransformer.class",
    "com/ordana/spelunkery/blocks/rock_salt/SaltBlock.class",
    "com/ordana/spelunkery/blocks/WoodenRailBlock.class",
    "net/mehvahdjukaar/moonlight/api/client/util/RenderUtil.class",
    "com/ordana/spelunkery/blocks/rock_salt/RockSaltBlock.class",
    "com/ordana/spelunkery/blocks/rock_salt/RockSaltCrystalBlock.class",
    "com/ordana/spelunkery/blocks/rock_salt/RockSaltSlab.class",
    "com/ordana/spelunkery/blocks/rock_salt/RockSaltStairs.class",
    "com/ordana/spelunkery/blocks/rock_salt/RockSaltWall.class",
    "com/ordana/spelunkery/blocks/nephrite/NephriteSiphonBlock.class",
    "net/mehvahdjukaar/supplementaries/common/fluids/FlammableLiquidBlock.class",
    "net/mehvahdjukaar/supplementaries/common/block/blocks/SpringLauncherBlock.class",
)

QUARK_BYTECODE_CLASSES: tuple[str, ...] = (
    "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer.class",
    "com/terraformersmc/biolith/impl/biomeperimeters/BiomePerimetersImpl.class",
    "org/violetmoon/quark/content/tweaks/module/GoldToolsHaveFortuneModule.class",
    "org/violetmoon/quark/content/automation/module/PistonsMoveTileEntitiesModule.class",
    "org/violetmoon/zetaimplforge/event/ForgeEventsRemapper.class",
    "org/violetmoon/quark/content/building/client/render/be/VariantChestRenderer.class",
    "org/violetmoon/quark/content/client/module/VariantAnimalTexturesModule$Client.class",
    "org/violetmoon/quark/addons/oddities/block/pipe/CopperPipeBlock.class",
    "org/violetmoon/quark/addons/oddities/block/pipe/BasePipeBlock.class",
    "org/violetmoon/quark/content/building/block/WoodPostBlock.class",
    "org/violetmoon/quark/content/building/entity/Stool.class",
    "org/violetmoon/quark/content/mobs/ai/FoxhoundBegGoal.class",
)

MACAWS_BYTECODE_CLASSES: tuple[str, ...] = (
    "com/mcwstairs/kikoz/objects/BalconyRailing.class",
    "com/mcwfences/kikoz/objects/FenceHitbox.class",
)

CLUTTERED_BYTECODE_CLASSES: tuple[str, ...] = (
    "net/redchujelly/cluttered/block/custom/furniture/BirdhouseBlock.class",
    "net/redchujelly/cluttered/block/custom/furniture/PastelChairBlock.class",
    "net/redchujelly/cluttered/block/custom/furniture/SeaGemLanternBlock.class",
    "net/redchujelly/cluttered/block/multiblock/ConfectioneryTableBlock.class",
    "net/redchujelly/cluttered/block/multiblock/PastelBedBlock.class",
    "net/redchujelly/cluttered/block/multiblock/SewingTableBlock.class",
    "net/redchujelly/cluttered/block/multiblock/TableBlock.class",
    "net/redchujelly/cluttered/block/multiblock/WeddingArchBlock.class",
    "net/redchujelly/cluttered/block/multiblock/storage/CardIndexBlock.class",
    "net/redchujelly/cluttered/block/multiblock/storage/PastelWardrobeBlock.class",
)

JAR_CLASSES_MAP: dict[str, tuple[str, ...]] = {
    "Supplementaries-Suite-26.4.jar": SUPP_BYTECODE_CLASSES,
    "Quark-Suite-26.4.jar": QUARK_BYTECODE_CLASSES,
    "Macaws-Suite-26.4.jar": MACAWS_BYTECODE_CLASSES,
    "cluttered-26.4.jar": CLUTTERED_BYTECODE_CLASSES,
}


ASM_JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchS50Jar18 implements Opcodes {
    private static final String OLD_WC =
        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/client/renderer/block/BlockAndTintGetter;Lnet/minecraft/core/BlockPos;I)I";
    private static final String NEW_WC =
        "(Lnet/minecraft/world/level/block/state/BlockState;Ljava/lang/Object;Lnet/minecraft/core/BlockPos;I)I";
    private static final String OLD_FP =
        "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/entity/HumanoidArm;Lcom/mojang/blaze3d/vertex/PoseStack;FFFF)V";
    private static final String NEW_FP =
        "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/entity/HumanoidArm;Ljava/lang/Object;FFFF)V";
    private static final String OLD_TP =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/model/HumanoidModel;Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;Lnet/minecraft/world/entity/HumanoidArm;)Lnet/mehvahdjukaar/moonlight/api/item/IThirdPersonAnimationProvider$Result;";
    private static final String NEW_TP =
        "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/Object;Ljava/lang/Object;Lnet/minecraft/world/entity/HumanoidArm;)Lnet/mehvahdjukaar/moonlight/api/item/IThirdPersonAnimationProvider$Result;";

    private static final String SHAPE_DESC =
        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";

    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CHM_DESC = "Ljava/util/concurrent/ConcurrentHashMap;";
    private static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String VOXEL_SHAPE_DESC = "Lnet/minecraft/world/phys/shapes/VoxelShape;";

    private static final Handle LAMBDA_BSM = new Handle(
        H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
        false
    );

    private static final Set<String> FP_IMPLS = Set.of(
        "com/ordana/spelunkery/items/ParachuteItem",
        "com/ordana/spelunkery/items/AmethystTuningForkItem",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/BubbleBlowerAnimation",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/FluteAnimation",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/SlingshotAnimation"
    );

    private static final Set<String> TP_IMPLS = Set.of(
        "com/ordana/spelunkery/items/ParachuteItem",
        "com/ordana/spelunkery/items/AmethystTuningForkItem",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/BubbleBlowerAnimation",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/FluteAnimation",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/SlingshotAnimation",
        "net/mehvahdjukaar/supplementaries/client/renderers/items/FlagAnimation",
        "net/mehvahdjukaar/amendments/client/renderers/CandleHolderRendererExtension",
        "net/mehvahdjukaar/amendments/client/renderers/LanternRendererExtension",
        "net/mehvahdjukaar/amendments/client/renderers/TorchRendererExtension"
    );

    private static final Map<String, String[]> ENUM_TARGETS = new LinkedHashMap<>();
    static {
        // Supplementaries-Suite concrete hot classes
        ENUM_TARGETS.put("net/mehvahdjukaar/moonlight/api/client/util/RenderUtil",
            new String[]{"net/minecraft/client/renderer/chunk/ChunkSectionLayer", "submitModelDetached"});
        ENUM_TARGETS.put("com/ordana/spelunkery/blocks/rock_salt/RockSaltBlock",
            new String[]{"net/minecraft/core/Direction", "updateDistance"});
        ENUM_TARGETS.put("com/ordana/spelunkery/blocks/rock_salt/RockSaltCrystalBlock",
            new String[]{"net/minecraft/core/Direction", "updateDistance"});
        ENUM_TARGETS.put("com/ordana/spelunkery/blocks/rock_salt/RockSaltSlab",
            new String[]{"net/minecraft/core/Direction", "updateDistance"});
        ENUM_TARGETS.put("com/ordana/spelunkery/blocks/rock_salt/RockSaltStairs",
            new String[]{"net/minecraft/core/Direction", "updateDistance"});
        ENUM_TARGETS.put("com/ordana/spelunkery/blocks/rock_salt/RockSaltWall",
            new String[]{"net/minecraft/core/Direction", "updateDistance"});
        ENUM_TARGETS.put("com/ordana/spelunkery/blocks/nephrite/NephriteSiphonBlock",
            new String[]{"net/minecraft/core/Direction", "entityInside", "stepOn"});
        ENUM_TARGETS.put("net/mehvahdjukaar/supplementaries/common/fluids/FlammableLiquidBlock",
            new String[]{"net/minecraft/core/Direction", "tick"});
        ENUM_TARGETS.put("net/mehvahdjukaar/supplementaries/common/block/blocks/SpringLauncherBlock",
            new String[]{"net/minecraft/core/Direction", "shouldBeExtended"});
        // Quark-Suite concrete hot classes
        ENUM_TARGETS.put("org/violetmoon/quark/addons/oddities/block/pipe/CopperPipeBlock",
            new String[]{"net/minecraft/core/Direction", "getShape"});
        ENUM_TARGETS.put("org/violetmoon/quark/addons/oddities/block/pipe/BasePipeBlock",
            new String[]{"net/minecraft/core/Direction", "updateShape"});
        ENUM_TARGETS.put("org/violetmoon/quark/content/building/block/WoodPostBlock",
            new String[]{"net/minecraft/core/Direction", "getShape"});
        ENUM_TARGETS.put("org/violetmoon/quark/content/building/entity/Stool",
            new String[]{"net/minecraft/core/Direction", "tick"});
        ENUM_TARGETS.put("org/violetmoon/quark/content/mobs/ai/FoxhoundBegGoal",
            new String[]{"net/minecraft/world/InteractionHand", "playerHoldingInteresting"});
    }

    private static final Map<String, String[]> SHAPE_CACHE_TARGETS = new LinkedHashMap<>();
    static {
        // Macaws-Suite
        SHAPE_CACHE_TARGETS.put("com/mcwstairs/kikoz/objects/BalconyRailing",
            new String[]{"getShape", "getCollisionShape"});
        SHAPE_CACHE_TARGETS.put("com/mcwfences/kikoz/objects/FenceHitbox",
            new String[]{"getShape"});
        // cluttered
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/custom/furniture/BirdhouseBlock",
            new String[]{"getCollisionShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/custom/furniture/PastelChairBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/custom/furniture/SeaGemLanternBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/ConfectioneryTableBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/PastelBedBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/SewingTableBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/TableBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/WeddingArchBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/storage/CardIndexBlock",
            new String[]{"getShape"});
        SHAPE_CACHE_TARGETS.put("net/redchujelly/cluttered/block/multiblock/storage/PastelWardrobeBlock",
            new String[]{"getShape"});
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean apply = "apply".equals(mode);
        List<String> pending = new ArrayList<>();
        int changedCount = 0;

        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path inFile = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(inFile);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode(ASM9);
            // NEVER EXPAND_FRAMES!
            cr.accept(cn, 0);

            boolean changed = transform(cn);
            if (changed) {
                pending.add(cn.name);
                if (apply) {
                    // HARD INVARIANT: COMPUTE_MAXS ONLY, NEVER COMPUTE_FRAMES!
                    ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyClass(cn.name, out);
                    Path outFile = outDir.resolve(rel);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, out);
                    changedCount++;
                }
            }
        }

        if (apply) {
            System.out.println("APPLIED=" + changedCount);
            for (String p : pending) {
                System.out.println("PATCHED_CLASS=" + p);
            }
        } else {
            System.out.println("PENDING=" + pending.size());
            for (String p : pending) {
                System.out.println("PENDING_CLASS=" + p);
            }
        }
    }

    private static void verifyClass(String name, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        // 1. Structural CheckClassAdapter validation (no external classloading required)
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        // 2. BasicVerifier stack/type/local analysis + duplicate member + major version checks
        ClassNode chk = new ClassNode(ASM9);
        cr.accept(chk, 0);
        if ((chk.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69 in " + name + ": " + (chk.version & 0xFFFF));
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : chk.fields) {
            String k = f.name + ":" + f.desc;
            if (!fields.add(k)) {
                throw new IllegalStateException("Duplicate field " + k + " in " + name);
            }
        }
        Set<String> methods = new HashSet<>();
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : chk.methods) {
            String k = m.name + m.desc;
            if (!methods.add(k)) {
                throw new IllegalStateException("Duplicate method " + k + " in " + name);
            }
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) == 0) {
                analyzer.analyze(chk.name, m);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    private static boolean transform(ClassNode cn) {
        boolean changed = false;
        String name = cn.name;

        // --- 1. Supplementaries-Suite T2-12 animation descriptor erasure ---
        if ("net/mehvahdjukaar/moonlight/api/item/IFirstPersonAnimationProvider".equals(name)) {
            MethodNode m = findMethod(cn, "animateItemFirstPerson", OLD_FP);
            if (m != null) {
                m.desc = NEW_FP;
                m.signature = null;
                changed = true;
            }
        } else if ("net/mehvahdjukaar/moonlight/api/item/IThirdPersonAnimationProvider".equals(name)) {
            MethodNode m = findMethod(cn, "poseArm", OLD_TP);
            if (m != null) {
                m.desc = NEW_TP;
                m.signature = null;
                changed = true;
            }
        } else if ("net/mehvahdjukaar/moonlight/api/item/ClientAnimationExtension".equals(name)) {
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE) {
                        if ("net/mehvahdjukaar/moonlight/api/item/IFirstPersonAnimationProvider".equals(mi.owner)
                                && "animateItemFirstPerson".equals(mi.name) && OLD_FP.equals(mi.desc)) {
                            mi.desc = NEW_FP;
                            changed = true;
                        } else if ("net/mehvahdjukaar/moonlight/api/item/IThirdPersonAnimationProvider".equals(mi.owner)
                                && "poseArm".equals(mi.name) && OLD_TP.equals(mi.desc)) {
                            mi.desc = NEW_TP;
                            changed = true;
                        }
                    }
                }
            }
        }
        if (FP_IMPLS.contains(name)) {
            MethodNode m = findMethod(cn, "animateItemFirstPerson", OLD_FP);
            if (m != null) {
                eraseParamSlots(m, NEW_FP, Map.of(5, "com/mojang/blaze3d/vertex/PoseStack"));
                changed = true;
            }
        }
        if (TP_IMPLS.contains(name)) {
            MethodNode m = findMethod(cn, "poseArm", OLD_TP);
            if (m != null) {
                eraseParamSlots(m, NEW_TP, Map.of(
                    2, "net/minecraft/client/model/HumanoidModel",
                    3, "net/minecraft/client/renderer/entity/state/HumanoidRenderState"
                ));
                changed = true;
            }
        }
        if ("net/mehvahdjukaar/amendments/common/block/BoilingWaterCauldronBlock".equals(name)) {
            MethodNode wc = findMethod(cn, "getWaterColor", OLD_WC);
            if (wc != null) {
                eraseParamSlots(wc, NEW_WC, Map.of(1, "net/minecraft/client/renderer/block/BlockAndTintGetter"));
                changed = true;
            }
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                            && name.equals(mi.owner) && "getWaterColor".equals(mi.name) && OLD_WC.equals(mi.desc)) {
                        mi.desc = NEW_WC;
                        changed = true;
                    }
                }
            }
        } else if ("net/mehvahdjukaar/amendments/common/network/ClientBoundPlaySplashParticlesMessage".equals(name)) {
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                            && "net/mehvahdjukaar/amendments/common/block/BoilingWaterCauldronBlock".equals(mi.owner)
                            && "getWaterColor".equals(mi.name) && OLD_WC.equals(mi.desc)) {
                        mi.desc = NEW_WC;
                        changed = true;
                    }
                }
            }
        }

        // --- 2. Supplementaries-Suite ForgeConfigHolder log demotion ---
        if ("net/mehvahdjukaar/moonlight/api/platform/configs/platform/ForgeConfigHolder".equals(name)) {
            MethodNode m = findMethod(cn, "onConfigChange", "(Lnet/neoforged/fml/event/config/ModConfigEvent;)V");
            if (m != null) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof LdcInsnNode ldc && "Sending changed configs to client".equals(ldc.cst)) {
                        AbstractInsnNode cur = insn.getNext();
                        for (int k = 0; k < 6 && cur != null; k++, cur = cur.getNext()) {
                            if (cur instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                                    && "org/apache/logging/log4j/Logger".equals(mi.owner)
                                    && "info".equals(mi.name)
                                    && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)) {
                                mi.name = "debug";
                                changed = true;
                                break;
                            }
                        }
                    }
                }
            }
        }

        // --- 3. Supplementaries-Suite Concurrency fixes ---
        if ("net/mehvahdjukaar/supplementaries/common/worldgen/RoadSignStructure".equals(name)) {
            changed |= patchClinitSetToChmKeySet(cn, "net/mehvahdjukaar/moonlight/api/misc/WeakHashSet", "VALID_BIOMES");
        } else if ("net/mehvahdjukaar/moonlight/api/misc/WeakHashSet".equals(name)) {
            changed |= patchWeakHashSet(cn);
        } else if ("net/mehvahdjukaar/moonlight/api/misc/HolderRef".equals(name)) {
            MethodNode gh = findMethod(cn, "getHolder",
                "(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/core/Holder;");
            if (gh != null && (gh.access & ACC_SYNCHRONIZED) == 0) {
                gh.access |= ACC_SYNCHRONIZED;
                changed = true;
            }
            MethodNode inv = findMethod(cn, "invalidateCache", "()V");
            if (inv != null && (inv.access & ACC_SYNCHRONIZED) == 0) {
                inv.access |= ACC_SYNCHRONIZED;
                changed = true;
            }
        } else if ("net/mehvahdjukaar/moonlight/api/platform/platform/RegHelperImpl".equals(name)) {
            changed |= patchClinitNewClass(cn, "java/util/ArrayList", "java/util/concurrent/CopyOnWriteArrayList", "RUN_LATER");
        } else if ("net/mehvahdjukaar/moonlight/core/Moonlight".equals(name)) {
            changed |= patchClinitSetToChmKeySet(cn, "java/util/HashSet", "DEPENDENTS");
        } else if ("net/mehvahdjukaar/moonlight/api/resources/pack/GlobalCachedStrategy".equals(name)) {
            changed |= patchGlobalCachedStrategy(cn);
        }

        // --- 4. Supplementaries-Suite Hot-path opts ---
        if ("net/mehvahdjukaar/moonlight/api/resources/BlockTypeResTransformer".equals(name)) {
            changed |= patchBlockTypeResTransformer(cn);
        } else if ("com/ordana/spelunkery/blocks/rock_salt/SaltBlock".equals(name)) {
            changed |= patchHoistConstantBox(cn, "getCollisionShape", new double[]{0.0, 0.0, 0.0, 16.0, 24.0, 16.0});
        } else if ("com/ordana/spelunkery/blocks/WoodenRailBlock".equals(name)) {
            changed |= patchHoistConstantBox(cn, "getCollisionShape", new double[]{0.0, -1.0, 0.0, 16.0, 0.0, 16.0});
        }

        // --- 5. Quark-Suite Biolith + Concurrency + Hot-path opts ---
        if ("com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer".equals(name)) {
            changed |= patchResilientPlacedFeatureIndexer(cn);
        } else if ("com/terraformersmc/biolith/impl/biomeperimeters/BiomePerimetersImpl".equals(name)) {
            changed |= patchBiomePerimetersImpl(cn);
        } else if ("org/violetmoon/quark/content/tweaks/module/GoldToolsHaveFortuneModule".equals(name)) {
            changed |= patchClinitNewClass(cn, "java/util/HashMap", CHM, "BUILTIN_ENCHANTMENTS");
        } else if ("org/violetmoon/quark/content/automation/module/PistonsMoveTileEntitiesModule".equals(name)) {
            changed |= patchPistonsMoveTileEntities(cn);
        } else if ("org/violetmoon/zetaimplforge/event/ForgeEventsRemapper".equals(name)) {
            changed |= patchForgeEventsRemapper(cn);
        } else if ("org/violetmoon/quark/content/building/client/render/be/VariantChestRenderer".equals(name)) {
            changed |= patchVariantChestRenderer(cn);
        } else if ("org/violetmoon/quark/content/client/module/VariantAnimalTexturesModule$Client".equals(name)) {
            changed |= patchVariantAnimalTexturesClient(cn);
        }

        // --- 6. Lazy Enum.values() caching on verified concrete hot classes ---
        String[] enumSpec = ENUM_TARGETS.get(name);
        if (enumSpec != null) {
            String enumInternal = enumSpec[0];
            Set<String> methodNames = new HashSet<>(Arrays.asList(enumSpec).subList(1, enumSpec.length));
            changed |= patchLazyEnumValues(cn, enumInternal, methodNames);
        }

        // --- 7. Uncached VoxelShape memoization (Macaws-Suite & cluttered) ---
        String[] shapeMethods = SHAPE_CACHE_TARGETS.get(name);
        if (shapeMethods != null) {
            for (String mName : shapeMethods) {
                changed |= patchMemoizeBlockStateShape(cn, mName);
            }
        }

        return changed;
    }

    // ==================== Transform Implementations ====================

    private static void eraseParamSlots(MethodNode m, String newDesc, Map<Integer, String> slotToType) {
        m.desc = newDesc;
        m.signature = null;
        List<AbstractInsnNode> loads = new ArrayList<>();
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && slotToType.containsKey(vi.var)) {
                if (vi.getOpcode() == ASTORE) {
                    throw new IllegalStateException("Unexpected ASTORE to erased slot " + vi.var + " in " + m.name);
                }
                if (vi.getOpcode() == ALOAD) {
                    loads.add(vi);
                }
            } else if (insn instanceof FrameNode fn && fn.type == F_FULL && fn.local != null) {
                for (Map.Entry<Integer, String> e : slotToType.entrySet()) {
                    int slot = e.getKey();
                    if (slot < fn.local.size() && e.getValue().equals(fn.local.get(slot))) {
                        fn.local.set(slot, "java/lang/Object");
                    }
                }
            }
        }
        for (AbstractInsnNode aload : loads) {
            VarInsnNode vi = (VarInsnNode) aload;
            m.instructions.insert(vi, new TypeInsnNode(CHECKCAST, slotToType.get(vi.var)));
        }
        if (m.localVariables != null) {
            for (LocalVariableNode lv : m.localVariables) {
                if (slotToType.containsKey(lv.index)) {
                    lv.desc = "Ljava/lang/Object;";
                    lv.signature = null;
                }
            }
        }
    }

    private static boolean patchClinitSetToChmKeySet(ClassNode cn, String oldType, String fieldName) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && oldType.equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && oldType.equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)
                        && n3 instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                        && fieldName.equals(fi.name)) {
                    clinit.instructions.insertBefore(ti, new MethodInsnNode(
                        INVOKESTATIC, CHM, "newKeySet",
                        "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
                    clinit.instructions.remove(ti);
                    clinit.instructions.remove(n1);
                    clinit.instructions.remove(n2);
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchClinitNewClass(ClassNode cn, String oldType, String newType, String fieldName) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && oldType.equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && oldType.equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)
                        && n3 instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                        && fieldName.equals(fi.name)) {
                    ti.desc = newType;
                    mi.owner = newType;
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchWeakHashSet(ClassNode cn) {
        boolean changed = false;
        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init != null) {
            for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && "java/util/WeakHashMap".equals(mi.owner) && "<init>".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    AbstractInsnNode next = nextReal(mi);
                    if (!(next instanceof MethodInsnNode nmi && "java/util/Collections".equals(nmi.owner)
                            && "synchronizedMap".equals(nmi.name))) {
                        init.instructions.insert(mi, new MethodInsnNode(
                            INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                            "(Ljava/util/Map;)Ljava/util/Map;", false));
                        changed = true;
                    }
                    break;
                }
            }
        }
        MethodNode iter = findMethod(cn, "iterator", "()Ljava/util/Iterator;");
        if (iter != null) {
            boolean hasSync = false;
            for (AbstractInsnNode insn = iter.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == MONITORENTER) {
                    hasSync = true;
                    break;
                }
            }
            if (!hasSync) {
                iter.instructions.clear();
                iter.tryCatchBlocks.clear();
                iter.localVariables = null;
                LabelNode lTry = new LabelNode();
                LabelNode lTryEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                InsnList il = iter.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, cn.name, "map", "Ljava/util/Map;"));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new InsnNode(MONITORENTER));
                il.add(lTry);
                il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                il.add(new InsnNode(DUP));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
                il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new InsnNode(MONITOREXIT));
                il.add(lTryEnd);
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
                il.add(new InsnNode(ARETURN));
                il.add(lCatch);
                il.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, "java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new InsnNode(MONITOREXIT));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new InsnNode(ATHROW));
                iter.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, null));
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchGlobalCachedStrategy(ClassNode cn) {
        boolean changed = false;
        changed |= patchClinitNewClass(cn, "java/util/HashMap", CHM, "NEEDS_REGEN");
        changed |= patchClinitNewClass(cn, "java/util/HashMap", CHM, "LAST_KNOWN_HASH");
        MethodNode nr = findMethod(cn, "needsRegeneration", "(Lnet/minecraft/server/packs/PackType;)Z");
        if (nr != null) {
            boolean hasNullGuard = false;
            for (AbstractInsnNode insn = nr.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == IFNONNULL) {
                    hasNullGuard = true;
                    break;
                }
            }
            if (!hasNullGuard) {
                nr.instructions.clear();
                nr.tryCatchBlocks.clear();
                nr.localVariables = null;
                LabelNode lNonNull = new LabelNode();
                InsnList il = nr.instructions;
                il.add(new FieldInsnNode(GETSTATIC, cn.name, "NEEDS_REGEN", "Ljava/util/Map;"));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
                il.add(new InsnNode(DUP));
                il.add(new JumpInsnNode(IFNONNULL, lNonNull));
                il.add(new InsnNode(POP));
                il.add(new InsnNode(ICONST_1));
                il.add(new InsnNode(IRETURN));
                il.add(lNonNull);
                il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Boolean"}));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                il.add(new InsnNode(IRETURN));
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchBlockTypeResTransformer(ClassNode cn) {
        String targetDesc =
            "(Ljava/lang/String;Lnet/mehvahdjukaar/moonlight/api/set/BlockType;Lnet/minecraft/resources/Identifier;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;";
        MethodNode m = findMethod(cn, "replaceFullGenericType", targetDesc);
        if (m == null) return false;
        boolean changed = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && "java/util/regex/Pattern".equals(mi.owner)
                    && "compile".equals(mi.name)
                    && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                mi.owner = cn.name;
                mi.name = "oalgo$s50$compile";
                changed = true;
            }
        }
        if (changed) {
            if (!hasField(cn, "oalgo$s50$patCache")) {
                cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                    "oalgo$s50$patCache", CHM_DESC, null, null));
            }
            if (!hasMethod(cn, "oalgo$s50$compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;")) {
                MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50$compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", null, null);
                LabelNode lHasMap = new LabelNode();
                LabelNode lMiss = new LabelNode();
                LabelNode lPut = new LabelNode();
                InsnList il = helper.instructions;
                il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$s50$patCache", CHM_DESC));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new JumpInsnNode(IFNONNULL, lHasMap));
                il.add(new TypeInsnNode(NEW, CHM));
                il.add(new InsnNode(DUP));
                il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
                il.add(new InsnNode(DUP));
                il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$s50$patCache", CHM_DESC));
                il.add(new VarInsnNode(ASTORE, 1));
                il.add(lHasMap);
                il.add(new FrameNode(F_APPEND, 1, new Object[]{CHM}, 0, null));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(CHECKCAST, "java/util/regex/Pattern"));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new JumpInsnNode(IFNULL, lMiss));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new InsnNode(ARETURN));
                il.add(lMiss);
                il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/regex/Pattern"}, 0, null));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, "java/util/regex/Pattern", "compile",
                    "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
                il.add(new IntInsnNode(SIPUSH, 512));
                il.add(new JumpInsnNode(IF_ICMPLT, lPut));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
                il.add(lPut);
                il.add(new FrameNode(F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new InsnNode(POP));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new InsnNode(ARETURN));
                cn.methods.add(helper);
            }
        }
        return changed;
    }

    private static boolean patchHoistConstantBox(ClassNode cn, String methodName, double[] dims) {
        MethodNode m = findMethod(cn, methodName, SHAPE_DESC);
        if (m == null) return false;
        boolean changed = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && "net/minecraft/world/level/block/Block".equals(mi.owner)
                    && "box".equals(mi.name)
                    && "(DDDDDD)Lnet/minecraft/world/phys/shapes/VoxelShape;".equals(mi.desc)) {
                AbstractInsnNode[] prev = new AbstractInsnNode[6];
                AbstractInsnNode cur = mi;
                boolean ok = true;
                for (int k = 5; k >= 0; k--) {
                    cur = prevReal(cur);
                    if (cur == null) { ok = false; break; }
                    Double v = doubleConst(cur);
                    if (v == null || Double.compare(v, dims[k]) != 0) { ok = false; break; }
                    prev[k] = cur;
                }
                if (ok) {
                    m.instructions.insertBefore(prev[0], new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$s50$box", "()" + VOXEL_SHAPE_DESC, false));
                    for (AbstractInsnNode p : prev) m.instructions.remove(p);
                    m.instructions.remove(mi);
                    changed = true;
                    break;
                }
            }
        }
        if (changed) {
            if (!hasField(cn, "oalgo$s50$boxShape")) {
                cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                    "oalgo$s50$boxShape", VOXEL_SHAPE_DESC, null, null));
            }
            if (!hasMethod(cn, "oalgo$s50$box", "()" + VOXEL_SHAPE_DESC)) {
                MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50$box", "()" + VOXEL_SHAPE_DESC, null, null);
                LabelNode lRet = new LabelNode();
                InsnList il = helper.instructions;
                il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$s50$boxShape", VOXEL_SHAPE_DESC));
                il.add(new InsnNode(DUP));
                il.add(new JumpInsnNode(IFNONNULL, lRet));
                il.add(new InsnNode(POP));
                for (double d : dims) {
                    il.add(pushDouble(d));
                }
                il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/level/block/Block", "box",
                    "(DDDDDD)" + VOXEL_SHAPE_DESC, false));
                il.add(new InsnNode(DUP));
                il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$s50$boxShape", VOXEL_SHAPE_DESC));
                il.add(lRet);
                il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{VOXEL_SHAPE}));
                il.add(new InsnNode(ARETURN));
                cn.methods.add(helper);
            }
        }
        return changed;
    }

    private static boolean patchResilientPlacedFeatureIndexer(ClassNode cn) {
        MethodNode m = findMethod(cn, "collectIndexedFeatures",
            "(Ljava/util/List;Ljava/util/function/Function;)Ljava/util/List;");
        if (m == null) return false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FrameNode fn && fn.type == F_SAME) {
                AbstractInsnNode n1 = nextReal(fn);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 11
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == ASTORE && v2.var == 7
                        && n3 instanceof JumpInsnNode j && j.getOpcode() == GOTO) {
                    fn.type = F_APPEND;
                    fn.local = new ArrayList<>(Arrays.asList(
                        "net/minecraft/core/Holder",
                        "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer$IndexedFeature"
                    ));
                    fn.stack = null;
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchBiomePerimetersImpl(ClassNode cn) {
        boolean changed = false;
        String bpi = cn.name;
        String bpiDesc = "L" + bpi + ";";
        String dir8 = "net/minecraft/core/CompositeDirection$Direction8";
        String dir8Arr = "[L" + dir8 + ";";

        // 1. Field instances: Hashtable -> ConcurrentHashMap
        for (FieldNode f : cn.fields) {
            if ("instances".equals(f.name) && "Ljava/util/Hashtable;".equals(f.desc)) {
                f.desc = CHM_DESC;
                f.signature = null;
                changed = true;
            }
        }
        // 2. <clinit>: new Hashtable(4) -> new ConcurrentHashMap(4)
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit != null) {
            for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/Hashtable".equals(ti.desc)) {
                    ti.desc = CHM;
                    changed = true;
                } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && "java/util/Hashtable".equals(mi.owner) && "<init>".equals(mi.name)) {
                    mi.owner = CHM;
                    changed = true;
                } else if (insn instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                        && "instances".equals(fi.name) && "Ljava/util/Hashtable;".equals(fi.desc)) {
                    fi.desc = CHM_DESC;
                    changed = true;
                }
            }
        }
        // 3. getOrCreateInstance: remove synchronized + lock-free get()/putIfAbsent()
        MethodNode goci = findMethod(cn, "getOrCreateInstance",
            "(Lnet/minecraft/world/level/biome/Biome;I)" + bpiDesc);
        if (goci != null && ((goci.access & ACC_SYNCHRONIZED) != 0 || !hasOpcodeCall(goci, CHM, "putIfAbsent"))) {
            goci.access &= ~ACC_SYNCHRONIZED;
            goci.instructions.clear();
            goci.tryCatchBlocks.clear();
            goci.localVariables = null;
            LabelNode lMiss = new LabelNode();
            LabelNode lUseCreated = new LabelNode();
            InsnList il = goci.instructions;
            il.add(new FieldInsnNode(GETSTATIC, bpi, "instances", CHM_DESC));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, bpi));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            il.add(lMiss);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{bpi}, 0, null));
            il.add(new TypeInsnNode(NEW, bpi));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, bpi, "<init>", "(Lnet/minecraft/world/level/biome/Biome;I)V", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new FieldInsnNode(GETSTATIC, bpi, "instances", CHM_DESC));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, bpi));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lUseCreated));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));
            il.add(lUseCreated);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{bpi, bpi}, 0, null));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));
            changed = true;
        }
        // 4. Reuse existing $j25$get$0() for Direction8.values() in getPerimeterDistance & getEightWayClockwiseRotation
        if (hasMethod(cn, "$j25$get$0", "()" + dir8Arr)) {
            for (MethodNode m : cn.methods) {
                if ("getPerimeterDistance".equals(m.name) || "getEightWayClockwiseRotation".equals(m.name)) {
                    for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                                && dir8.equals(mi.owner) && "values".equals(mi.name)
                                && ("()" + dir8Arr).equals(mi.desc)) {
                            mi.owner = bpi;
                            mi.name = "$j25$get$0";
                            changed = true;
                        }
                    }
                }
            }
        }
        return changed;
    }

    private static boolean patchPistonsMoveTileEntities(ClassNode cn) {
        boolean changed = false;
        Set<String> targetFields = Set.of("movements", "delayedUpdates");
        for (FieldNode f : cn.fields) {
            if (targetFields.contains(f.name) && "Ljava/util/WeakHashMap;".equals(f.desc)) {
                f.desc = "Ljava/util/Map;";
                f.signature = null;
                changed = true;
            }
        }
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                            && targetFields.contains(fi.name) && "Ljava/util/WeakHashMap;".equals(fi.desc)) {
                        fi.desc = "Ljava/util/Map;";
                        AbstractInsnNode prev = prevReal(fi);
                        if (!(prev instanceof MethodInsnNode pmi && "java/util/Collections".equals(pmi.owner)
                                && "synchronizedMap".equals(pmi.name))) {
                            m.instructions.insertBefore(fi, new MethodInsnNode(
                                INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                                "(Ljava/util/Map;)Ljava/util/Map;", false));
                        }
                        changed = true;
                    }
                }
            } else {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                            && targetFields.contains(fi.name) && "Ljava/util/WeakHashMap;".equals(fi.desc)) {
                        fi.desc = "Ljava/util/Map;";
                        changed = true;
                    } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                            && "java/util/WeakHashMap".equals(mi.owner)) {
                        mi.setOpcode(INVOKEINTERFACE);
                        mi.owner = "java/util/Map";
                        mi.itf = true;
                        changed = true;
                    }
                }
            }
            if ("lambda$setMovingBlockEntityData$0".equals(m.name)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/HashMap".equals(ti.desc)) {
                        ti.desc = CHM;
                        changed = true;
                    } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                            && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                        mi.owner = CHM;
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    private static boolean patchForgeEventsRemapper(ClassNode cn) {
        String owner = cn.name;
        boolean changed = false;

        // 1. findForgeWrapper: after INVOKEDYNAMIC apply:(Constructor, Class)Function -> push ctor(6), cls(1), call fastCtorForge
        MethodNode mForge = findMethod(cn, "findForgeWrapper", "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/util/function/Function;");
        if (mForge != null && !hasOpcodeCall(mForge, owner, "oalgo$s50$fastCtorForge")) {
            for (AbstractInsnNode insn = mForge.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof InvokeDynamicInsnNode idy
                        && "(Ljava/lang/reflect/Constructor;Ljava/lang/Class;)Ljava/util/function/Function;".equals(idy.desc)) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(ALOAD, 6));
                    add.add(new VarInsnNode(ALOAD, 1));
                    add.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$s50$fastCtorForge",
                        "(Ljava/util/function/Function;Ljava/lang/reflect/Constructor;Ljava/lang/Class;)Ljava/util/function/Function;", false));
                    mForge.instructions.insert(idy, add);
                    changed = true;
                    break;
                }
            }
        }

        // 2. findZetaWrapper: after INVOKEDYNAMIC apply:(Constructor, Class)Function -> push ctor(5), cls(1), call fastCtorZeta
        MethodNode mZeta = findMethod(cn, "findZetaWrapper", "(Ljava/lang/Class;)Ljava/util/function/Function;");
        if (mZeta != null && !hasOpcodeCall(mZeta, owner, "oalgo$s50$fastCtorZeta")) {
            for (AbstractInsnNode insn = mZeta.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof InvokeDynamicInsnNode idy
                        && "(Ljava/lang/reflect/Constructor;Ljava/lang/Class;)Ljava/util/function/Function;".equals(idy.desc)) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(ALOAD, 5));
                    add.add(new VarInsnNode(ALOAD, 1));
                    add.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$s50$fastCtorZeta",
                        "(Ljava/util/function/Function;Ljava/lang/reflect/Constructor;Ljava/lang/Class;)Ljava/util/function/Function;", false));
                    mZeta.instructions.insert(idy, add);
                    changed = true;
                    break;
                }
            }
        }

        // 3. findWrappedForgeEvent: after INVOKEDYNAMIC apply:(Field)Function -> push field(3), call fastFieldForge
        MethodNode mWForge = findMethod(cn, "findWrappedForgeEvent", "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/util/function/Function;");
        if (mWForge != null && !hasOpcodeCall(mWForge, owner, "oalgo$s50$fastFieldForge")) {
            for (AbstractInsnNode insn = mWForge.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof InvokeDynamicInsnNode idy
                        && "(Ljava/lang/reflect/Field;)Ljava/util/function/Function;".equals(idy.desc)) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(ALOAD, 3));
                    add.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$s50$fastFieldForge",
                        "(Ljava/util/function/Function;Ljava/lang/reflect/Field;)Ljava/util/function/Function;", false));
                    mWForge.instructions.insert(idy, add);
                    changed = true;
                    break;
                }
            }
        }

        // 4. findWrappedZetaEvent: after INVOKEDYNAMIC apply:(Field)Function -> push field(3), call fastFieldZeta
        MethodNode mWZeta = findMethod(cn, "findWrappedZetaEvent", "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/util/function/Function;");
        if (mWZeta != null && !hasOpcodeCall(mWZeta, owner, "oalgo$s50$fastFieldZeta")) {
            for (AbstractInsnNode insn = mWZeta.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof InvokeDynamicInsnNode idy
                        && "(Ljava/lang/reflect/Field;)Ljava/util/function/Function;".equals(idy.desc)) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(ALOAD, 3));
                    add.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$s50$fastFieldZeta",
                        "(Ljava/util/function/Function;Ljava/lang/reflect/Field;)Ljava/util/function/Function;", false));
                    mWZeta.instructions.insert(idy, add);
                    changed = true;
                    break;
                }
            }
        }

        if (changed) {
            addCtorHelperPair(cn, "oalgo$s50$fastCtorForge", "oalgo$s50$callCtorForge", false);
            addCtorHelperPair(cn, "oalgo$s50$fastCtorZeta", "oalgo$s50$callCtorZeta", true);
            addFieldHelperPair(cn, "oalgo$s50$fastFieldForge", "oalgo$s50$callFieldForge", true);
            addFieldHelperPair(cn, "oalgo$s50$fastFieldZeta", "oalgo$s50$callFieldZeta", false);
        }
        return changed;
    }

    private static void addCtorHelperPair(ClassNode cn, String fastName, String callName, boolean castEvent) {
        String owner = cn.name;
        String fastDesc = "(Ljava/util/function/Function;Ljava/lang/reflect/Constructor;Ljava/lang/Class;)Ljava/util/function/Function;";
        String callDesc = "(Ljava/lang/invoke/MethodHandle;Ljava/lang/Class;Ljava/lang/Object;)Ljava/lang/Object;";
        if (!hasMethod(cn, callName, callDesc)) {
            MethodNode cm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, callName, callDesc, null, null);
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList il = cm.instructions;
            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            if (castEvent) {
                il.add(new TypeInsnNode(CHECKCAST, "net/neoforged/bus/api/Event"));
            }
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 3,
                new Object[]{"java/lang/invoke/MethodHandle", "java/lang/Class", "java/lang/Object"},
                1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new TypeInsnNode(NEW, "java/lang/RuntimeException"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/RuntimeException", "<init>",
                "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
            il.add(new InsnNode(ATHROW));
            cm.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(cm);
        }
        if (!hasMethod(cn, fastName, fastDesc)) {
            MethodNode fm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, fastName, fastDesc, null, null);
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList il = fm.instructions;
            il.add(lTry);
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup",
                "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflectConstructor",
                "(Ljava/lang/reflect/Constructor;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodType", "genericMethodType",
                "(I)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType",
                "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InvokeDynamicInsnNode(
                "apply",
                "(Ljava/lang/invoke/MethodHandle;Ljava/lang/Class;)Ljava/util/function/Function;",
                LAMBDA_BSM,
                Type.getMethodType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                new Handle(H_INVOKESTATIC, owner, callName, callDesc, false),
                Type.getMethodType("(Ljava/lang/Object;)Ljava/lang/Object;")
            ));
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 3,
                new Object[]{"java/util/function/Function", "java/lang/reflect/Constructor", "java/lang/Class"},
                1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            fm.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(fm);
        }
    }

    private static void addFieldHelperPair(ClassNode cn, String fastName, String callName, boolean castEvent) {
        String owner = cn.name;
        String fastDesc = "(Ljava/util/function/Function;Ljava/lang/reflect/Field;)Ljava/util/function/Function;";
        String callDesc = "(Ljava/lang/invoke/MethodHandle;Ljava/lang/Object;)Ljava/lang/Object;";
        if (!hasMethod(cn, callName, callDesc)) {
            MethodNode cm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, callName, callDesc, null, null);
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList il = cm.instructions;
            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            if (castEvent) {
                il.add(new TypeInsnNode(CHECKCAST, "net/neoforged/bus/api/Event"));
            }
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2,
                new Object[]{"java/lang/invoke/MethodHandle", "java/lang/Object"},
                1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new TypeInsnNode(NEW, "java/lang/RuntimeException"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/RuntimeException", "<init>",
                "(Ljava/lang/Throwable;)V", false));
            il.add(new InsnNode(ATHROW));
            cm.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(cm);
        }
        if (!hasMethod(cn, fastName, fastDesc)) {
            MethodNode fm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, fastName, fastDesc, null, null);
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList il = fm.instructions;
            il.add(lTry);
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup",
                "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflectGetter",
                "(Ljava/lang/reflect/Field;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodType", "genericMethodType",
                "(I)Ljava/lang/invoke/MethodType;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType",
                "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new InvokeDynamicInsnNode(
                "apply",
                "(Ljava/lang/invoke/MethodHandle;)Ljava/util/function/Function;",
                LAMBDA_BSM,
                Type.getMethodType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                new Handle(H_INVOKESTATIC, owner, callName, callDesc, false),
                Type.getMethodType("(Ljava/lang/Object;)Ljava/lang/Object;")
            ));
            il.add(lEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2,
                new Object[]{"java/util/function/Function", "java/lang/reflect/Field"},
                1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            fm.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(fm);
        }
    }

    private static boolean patchVariantChestRenderer(ClassNode cn) {
        boolean changed = false;
        changed |= patchClinitNewClass(cn, "java/util/HashMap", CHM, "MATERIAL_MAP");
        String desc =
            "(Lnet/minecraft/world/level/block/entity/ChestBlockEntity;Lnet/minecraft/client/renderer/blockentity/state/ChestRenderState;)Lnet/minecraft/client/resources/model/sprite/SpriteId;";
        String origName = "oalgo$s50$orig_getCustomSprite";
        if (hasMethod(cn, origName, desc)) {
            return changed;
        }
        MethodNode m = findMethod(cn, "getCustomSprite", desc);
        if (m == null) return changed;

        int origAccess = m.access;
        m.name = origName;
        m.access = (origAccess & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE | ACC_SYNTHETIC;

        if (!hasField(cn, "oalgo$s50$fastCache")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$s50$fastCache", CHM_DESC, null, null));
        }

        String sprite = "net/minecraft/client/resources/model/sprite/SpriteId";
        String spriteArr = "[L" + sprite + ";";
        String blockCls = "net/minecraft/world/level/block/Block";
        String chestType = "net/minecraft/world/level/block/state/properties/ChestType";
        String chestBe = "net/minecraft/world/level/block/entity/ChestBlockEntity";
        String chestRs = "net/minecraft/client/renderer/blockentity/state/ChestRenderState";

        MethodNode wrap = new MethodNode(origAccess, "getCustomSprite", desc, null, null);
        LabelNode lFallback = new LabelNode();
        LabelNode lNotTrap = new LabelNode();
        LabelNode lIdxReady = new LabelNode();
        LabelNode lHasCache = new LabelNode();
        LabelNode lLookup = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lHasArr = new LabelNode();
        LabelNode lKeepArr = new LabelNode();
        LabelNode lReturnRes = new LabelNode();

        InsnList il = wrap.instructions;
        // 3: Block block = be.getBlockState().getBlock();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chestBe, "getBlockState",
            "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getBlock", "()L" + blockCls + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        // 4: ChestType type = state.type;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETFIELD, chestRs, "type", "L" + chestType + ";"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lFallback));
        // 5: int idx = (this.isTrap ? 3 : 0) + type.ordinal();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "isTrap", "Z"));
        il.add(new JumpInsnNode(IFEQ, lNotTrap));
        il.add(new InsnNode(ICONST_3));
        il.add(new JumpInsnNode(GOTO, lIdxReady));
        il.add(lNotTrap);
        il.add(new FrameNode(F_APPEND, 2, new Object[]{blockCls, chestType}, 0, null));
        il.add(new InsnNode(ICONST_0));
        il.add(lIdxReady);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{INTEGER}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chestType, "ordinal", "()I", false));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLT, lFallback));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new JumpInsnNode(IF_ICMPGE, lFallback));
        // 6: ConcurrentHashMap cache = oalgo$s50$fastCache;
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$s50$fastCache", CHM_DESC));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNONNULL, lHasCache));
        il.add(new TypeInsnNode(NEW, CHM));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$s50$fastCache", CHM_DESC));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(lHasCache);
        il.add(new FrameNode(F_FULL, 7,
            new Object[]{cn.name, chestBe, chestRs, blockCls, chestType, INTEGER, CHM}, 0, null));
        // if (MATERIAL_MAP.isEmpty()) cache.clear(); else lookup
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "MATERIAL_MAP", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lLookup));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
        il.add(new JumpInsnNode(GOTO, lMiss));
        il.add(lLookup);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, spriteArr));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ARETURN));
        // lMiss: compute via orig and populate fastCache
        il.add(lMiss);
        il.add(new FrameNode(F_FULL, 7,
            new Object[]{cn.name, chestBe, chestRs, blockCls, chestType, INTEGER, CHM}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, origName, desc, false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lReturnRes));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, spriteArr));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNONNULL, lHasArr));
        il.add(new IntInsnNode(BIPUSH, 6));
        il.add(new TypeInsnNode(ANEWARRAY, sprite));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, spriteArr));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new JumpInsnNode(IFNULL, lKeepArr));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(lKeepArr);
        il.add(new FrameNode(F_FULL, 9,
            new Object[]{cn.name, chestBe, chestRs, blockCls, chestType, INTEGER, CHM, sprite, spriteArr}, 0, null));
        il.add(lHasArr);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(AASTORE));
        il.add(lReturnRes);
        il.add(new FrameNode(F_FULL, 8,
            new Object[]{cn.name, chestBe, chestRs, blockCls, chestType, INTEGER, CHM, sprite}, 0, null));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ARETURN));
        // lFallback: delegate directly
        il.add(lFallback);
        il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, chestBe, chestRs}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, origName, desc, false));
        il.add(new InsnNode(ARETURN));

        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchVariantAnimalTexturesClient(ClassNode cn) {
        MethodNode m = findMethod(cn, "getBeeTexture",
            "(Lnet/minecraft/world/entity/animal/bee/Bee;)Lnet/minecraft/resources/Identifier;");
        if (m == null) return false;
        boolean changed = false;

        // 1. Replace new Random(msb).nextDouble() with oalgo$s50$fastNextDouble(msb)
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/Random".equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof VarInsnNode vi && vi.getOpcode() == LLOAD
                        && n3 instanceof MethodInsnNode mi1 && mi1.getOpcode() == INVOKESPECIAL
                        && "java/util/Random".equals(mi1.owner) && "<init>".equals(mi1.name) && "(J)V".equals(mi1.desc)
                        && n4 instanceof MethodInsnNode mi2 && mi2.getOpcode() == INVOKEVIRTUAL
                        && "java/util/Random".equals(mi2.owner) && "nextDouble".equals(mi2.name) && "()D".equals(mi2.desc)) {
                    m.instructions.insertBefore(ti, new VarInsnNode(LLOAD, vi.var));
                    m.instructions.insertBefore(ti, new MethodInsnNode(INVOKESTATIC, cn.name,
                        "oalgo$s50$fastNextDouble", "(J)D", false));
                    m.instructions.remove(ti);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    m.instructions.remove(n4);
                    changed = true;
                    break;
                }
            }
        }
        // 2. Replace name.matches("wire(se|bee)gal") with oalgo$s50$isWiregal(name)
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && "wire(se|bee)gal".equals(ldc.cst)) {
                AbstractInsnNode next = nextReal(ldc);
                if (next instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && "java/lang/String".equals(mi.owner) && "matches".equals(mi.name)
                        && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                    m.instructions.insertBefore(ldc, new MethodInsnNode(INVOKESTATIC, cn.name,
                        "oalgo$s50$isWiregal", "(Ljava/lang/String;)Z", false));
                    m.instructions.remove(ldc);
                    m.instructions.remove(next);
                    changed = true;
                    break;
                }
            }
        }

        if (changed) {
            if (!hasMethod(cn, "oalgo$s50$fastNextDouble", "(J)D")) {
                MethodNode fn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50$fastNextDouble", "(J)D", null, null);
                InsnList il = fn.instructions;
                // long s = (seed ^ 0x5DEECE66DL) & 0xFFFFFFFFFFFFL;
                il.add(new VarInsnNode(LLOAD, 0));
                il.add(new LdcInsnNode(0x5DEECE66DL));
                il.add(new InsnNode(LXOR));
                il.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
                il.add(new InsnNode(LAND));
                // s = (s * 0x5DEECE66DL + 11L) & 0xFFFFFFFFFFFFL;
                il.add(new LdcInsnNode(0x5DEECE66DL));
                il.add(new InsnNode(LMUL));
                il.add(new LdcInsnNode(11L));
                il.add(new InsnNode(LADD));
                il.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
                il.add(new InsnNode(LAND));
                il.add(new VarInsnNode(LSTORE, 2));
                // long hi = (s >>> 22) << 27;
                il.add(new VarInsnNode(LLOAD, 2));
                il.add(new IntInsnNode(BIPUSH, 22));
                il.add(new InsnNode(LUSHR));
                il.add(new IntInsnNode(BIPUSH, 27));
                il.add(new InsnNode(LSHL));
                // s2 = (s * 0x5DEECE66DL + 11L) & 0xFFFFFFFFFFFFL; lo = s2 >>> 21;
                il.add(new VarInsnNode(LLOAD, 2));
                il.add(new LdcInsnNode(0x5DEECE66DL));
                il.add(new InsnNode(LMUL));
                il.add(new LdcInsnNode(11L));
                il.add(new InsnNode(LADD));
                il.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
                il.add(new InsnNode(LAND));
                il.add(new IntInsnNode(BIPUSH, 21));
                il.add(new InsnNode(LUSHR));
                il.add(new InsnNode(LADD));
                il.add(new InsnNode(L2D));
                il.add(new LdcInsnNode(0x1.0p-53));
                il.add(new InsnNode(DMUL));
                il.add(new InsnNode(DRETURN));
                cn.methods.add(fn);
            }
            if (!hasMethod(cn, "oalgo$s50$isWiregal", "(Ljava/lang/String;)Z")) {
                MethodNode iw = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50$isWiregal", "(Ljava/lang/String;)Z", null, null);
                LabelNode lTrue = new LabelNode();
                InsnList il = iw.instructions;
                il.add(new LdcInsnNode("wiresegal"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(IFNE, lTrue));
                il.add(new LdcInsnNode("wirebeegal"));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new InsnNode(IRETURN));
                il.add(lTrue);
                il.add(new FrameNode(F_SAME, 0, null, 0, null));
                il.add(new InsnNode(ICONST_1));
                il.add(new InsnNode(IRETURN));
                cn.methods.add(iw);
            }
        }
        return changed;
    }

    private static boolean patchLazyEnumValues(ClassNode cn, String enumInternal, Set<String> methodNames) {
        if ((cn.access & ACC_INTERFACE) != 0) return false;
        String arrDesc = "[L" + enumInternal + ";";
        String valuesDesc = "()" + arrDesc;
        String fieldName = "oalgo$s50$ev$0";
        String helperName = "oalgo$s50$getEv$0";
        boolean changed = false;

        for (MethodNode m : cn.methods) {
            if (!methodNames.contains(m.name)) continue;
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                        && enumInternal.equals(mi.owner) && "values".equals(mi.name)
                        && valuesDesc.equals(mi.desc)) {
                    mi.owner = cn.name;
                    mi.name = helperName;
                    changed = true;
                }
            }
        }
        if (changed) {
            if (!hasField(cn, fieldName)) {
                cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                    fieldName, arrDesc, null, null));
            }
            if (!hasMethod(cn, helperName, valuesDesc)) {
                MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    helperName, valuesDesc, null, null);
                LabelNode lRet = new LabelNode();
                InsnList il = helper.instructions;
                il.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, arrDesc));
                il.add(new InsnNode(DUP));
                il.add(new JumpInsnNode(IFNONNULL, lRet));
                il.add(new InsnNode(POP));
                il.add(new MethodInsnNode(INVOKESTATIC, enumInternal, "values", valuesDesc, false));
                il.add(new InsnNode(DUP));
                il.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, arrDesc));
                il.add(lRet);
                il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{arrDesc}));
                il.add(new InsnNode(ARETURN));
                cn.methods.add(helper);
            }
        }
        return changed;
    }

    private static boolean patchMemoizeBlockStateShape(ClassNode cn, String methodName) {
        String origName = "oalgo$s50$orig_" + methodName;
        String fieldName = "oalgo$s50$sc_" + methodName;
        if (hasMethod(cn, origName, SHAPE_DESC)) {
            return false;
        }
        MethodNode m = findMethod(cn, methodName, SHAPE_DESC);
        if (m == null) return false;

        int origAccess = m.access;
        m.name = origName;
        m.access = (origAccess & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE | ACC_SYNTHETIC;

        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                fieldName, CHM_DESC, null, null));
        }

        MethodNode wrap = new MethodNode(origAccess, methodName, SHAPE_DESC, null, null);
        LabelNode lHasMap = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lPut = new LabelNode();
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, CHM_DESC));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNONNULL, lHasMap));
        il.add(new TypeInsnNode(NEW, CHM));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, CHM_DESC));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(lHasMap);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{CHM}, 0, null));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, VOXEL_SHAPE));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ARETURN));
        il.add(lMiss);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{VOXEL_SHAPE}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, origName, SHAPE_DESC, false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new JumpInsnNode(IF_ICMPLT, lPut));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
        il.add(lPut);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(lRet);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(wrap);
        return true;
    }

    // ==================== Utility Helpers ====================

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LabelNode || c instanceof LineNumberNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode c = n.getPrevious();
        while (c != null && (c instanceof LabelNode || c instanceof LineNumberNode || c instanceof FrameNode)) {
            c = c.getPrevious();
        }
        return c;
    }

    private static boolean hasOpcodeCall(MethodNode m, String owner, String name) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static Double doubleConst(AbstractInsnNode n) {
        if (n.getOpcode() == DCONST_0) return 0.0;
        if (n.getOpcode() == DCONST_1) return 1.0;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Double d) return d;
        return null;
    }

    private static AbstractInsnNode pushDouble(double v) {
        if (Double.compare(v, 0.0) == 0) return new InsnNode(DCONST_0);
        if (Double.compare(v, 1.0) == 0) return new InsnNode(DCONST_1);
        return new LdcInsnNode(v);
    }
}
"""


def _json_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def compute_resource_patches(jar_path: Path) -> dict[str, bytes]:
    """Compute idempotent JSON / mixin / tag / lang patches for a target JAR.
    Returns a map of {zip_entry_name: new_bytes} ONLY for entries needing changes.
    """
    name = jar_path.name
    changes: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        entries = set(zf.namelist())

        if name == "Supplementaries-Suite-26.4.jar":
            for mfile in SUPP_MIXINS:
                if mfile in entries:
                    data = json.loads(zf.read(mfile).decode("utf-8"))
                    if data.get("compatibilityLevel") != "JAVA_25":
                        data["compatibilityLevel"] = "JAVA_25"
                        changes[mfile] = _json_bytes(data)

            pickaxe = "data/minecraft/tags/block/mineable/pickaxe.json"
            if pickaxe in entries:
                data = json.loads(zf.read(pickaxe).decode("utf-8"))
                vals = data.get("values")
                if isinstance(vals, list) and "#amendments:wall_lanterns" in vals:
                    data["values"] = [
                        {"id": "#amendments:wall_lanterns", "required": False}
                        if v == "#amendments:wall_lanterns"
                        else v
                        for v in vals
                    ]
                    changes[pickaxe] = _json_bytes(data)

            for wl in (
                "assets/suppsquared/models/block/gold_lantern_wall.json",
                "assets/suppsquared/models/block/gold_lantern_wall_long.json",
            ):
                if wl in entries:
                    data = json.loads(zf.read(wl).decode("utf-8"))
                    desired = {
                        "parent": "amendments:block/wall_lantern_template",
                        "textures": {
                            "particle": "amendments:block/wall_lanterns/wall_lantern_gold",
                            "1": "amendments:block/wall_lanterns/wall_lantern_gold",
                        },
                    }
                    if data != desired:
                        changes[wl] = _json_bytes(desired)

            sp_lang = "assets/spelunkery/lang/en_us.json"
            if sp_lang in entries:
                data = json.loads(zf.read(sp_lang).decode("utf-8"))
                dirty = False
                if "block.spelunkery.polished_quartz_block" not in data:
                    data["block.spelunkery.polished_quartz_block"] = "Polished Quartz Block"
                    dirty = True
                if "block.spelunkery.sulfur_geyser" not in data:
                    data["block.spelunkery.sulfur_geyser"] = "Sulfur Geyser"
                    dirty = True
                if dirty:
                    changes[sp_lang] = _json_bytes(data)

        elif name == "Quark-Suite-26.4.jar":
            for mfile in QUARK_MIXINS:
                if mfile in entries:
                    data = json.loads(zf.read(mfile).decode("utf-8"))
                    if data.get("compatibilityLevel") != "JAVA_25":
                        data["compatibilityLevel"] = "JAVA_25"
                        changes[mfile] = _json_bytes(data)

            trough = "assets/quark/models/block/feeding_trough.json"
            if trough in entries:
                data = json.loads(zf.read(trough).decode("utf-8"))
                desired = {"parent": "quark:block/trough_empty"}
                if data != desired:
                    changes[trough] = _json_bytes(desired)

            for df in (
                "assets/quark/models/extra/dyed_item_frame_frame.json",
                "assets/quark/models/item/extra/dyed_item_frame_frame.json",
            ):
                if df in entries:
                    data = json.loads(zf.read(df).decode("utf-8"))
                    if data.get("parent") == "quark:block/dyed_item_frame_frame":
                        data["parent"] = "quark:block/dyed_item_frame"
                        changes[df] = _json_bytes(data)

        elif name == "Macaws-Suite-26.4.jar":
            for entry in sorted(entries):
                if entry.startswith("assets/mcwfurnitures/models/block/desk/") and entry.endswith(".json"):
                    raw_text = zf.read(entry).decode("utf-8")
                    if '"mcwfurnitures:block/parent/desk"' in raw_text:
                        data = json.loads(raw_text)
                        if data.get("parent") == "mcwfurnitures:block/parent/desk":
                            data["parent"] = "mcwfurnitures:block/parent/desk_single"
                            changes[entry] = _json_bytes(data)

            sc = "assets/mcwbridges/models/block/bridge/rope/spruce_corner.json"
            if sc in entries:
                data = json.loads(zf.read(sc).decode("utf-8"))
                if data.get("parent") == "mcwbridges:block/bridge/rope/parent/corner":
                    desired = {
                        "parent": "mcwbridges:block/bridge/rope/parent/corner_clear",
                        "textures": {
                            "0": "mcwbridges:block/lead_knot_vert",
                            "3": "minecraft:block/spruce_planks",
                            "4": "minecraft:block/spruce_log",
                            "1_4": "mcwbridges:block/lead_knot",
                            "particle": "minecraft:block/spruce_planks",
                        },
                    }
                    changes[sc] = _json_bytes(desired)

        elif name == "cluttered-26.4.jar":
            cl_lang = "assets/cluttered/lang/en_us.json"
            if cl_lang in entries:
                data = json.loads(zf.read(cl_lang).decode("utf-8"))
                if "block.cluttered.mushroom_flat" not in data:
                    data["block.cluttered.mushroom_flat"] = "Flat Mushroom"
                    changes[cl_lang] = _json_bytes(data)

    return changes


def compile_asm_helper(work_dir: Path, javac: str, asm_cp: str) -> None:
    src = work_dir / "PatchS50Jar18.java"
    src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
    res = subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_asm_on_jar(
    jar_path: Path,
    mode: str,
    work_dir: Path,
    java_exe: str,
    asm_cp: str,
) -> tuple[list[str], dict[str, bytes]]:
    target_classes = JAR_CLASSES_MAP.get(jar_path.name, ())
    if not target_classes:
        return [], {}

    in_dir = work_dir / f"in_{jar_path.stem}"
    out_dir = work_dir / f"out_{jar_path.stem}"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    present: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in target_classes:
            if rel in names:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
                present.append(rel)

    if not present:
        return [], {}

    cmd = [
        java_exe,
        "-cp",
        f"{work_dir}{os.pathsep}{asm_cp}",
        "PatchS50Jar18",
        mode,
        str(in_dir),
        str(out_dir),
        *present,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ASM {mode} failed for {jar_path.name}:\n{res.stdout}\n{res.stderr}")

    flagged: list[str] = []
    for line in res.stdout.splitlines():
        if line.startswith("PENDING_CLASS=") or line.startswith("PATCHED_CLASS="):
            flagged.append(line.split("=", 1)[1])

    patched_bytes: dict[str, bytes] = {}
    if mode == "apply":
        for rel in present:
            out_file = out_dir / rel
            if out_file.is_file():
                patched_bytes[rel] = out_file.read_bytes()

    return flagged, patched_bytes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s50tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    # Enforce ZIP_STORED for nested jar-in-jar archives
                    if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                        zi.compress_type = zipfile.ZIP_STORED
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_targets(target: Path) -> list[Path]:
    if target.is_file():
        if target.name not in JAR_CLASSES_MAP:
            raise SystemExit(f"Unsupported JAR for slice JAR-18: {target.name}")
        return [target]
    if target.is_dir():
        found = [target / name for name in TARGET_JARS if (target / name).is_file()]
        if not found:
            raise SystemExit(f"No slice JAR-18 targets found in {target}")
        return found
    raise SystemExit(f"Target path not found: {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all patches are applied.")
    group.add_argument("--apply", action="store_true", help="Idempotently apply all patches in place.")
    parser.add_argument("target", type=Path, help="Path to mods directory or single target JAR.")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    args = parser.parse_args()

    jars = resolve_targets(args.target)
    javac, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    mode = "apply" if args.apply else "check"
    any_pending = False

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar18_") as td:
        work_dir = Path(td)
        compile_asm_helper(work_dir, javac, asm_cp)

        for jar_path in jars:
            res_changes = compute_resource_patches(jar_path)
            asm_flagged, asm_bytes = run_asm_on_jar(jar_path, mode, work_dir, java_exe, asm_cp)

            if args.check:
                if res_changes or asm_flagged:
                    any_pending = True
                    print(
                        f"NEEDS_PATCH {jar_path.name}: "
                        f"classes={len(asm_flagged)} resources={len(res_changes)}"
                    )
                else:
                    print(f"OK {jar_path.name}")
            else:
                all_replacements = {**res_changes, **asm_bytes}
                if all_replacements:
                    rewrite_jar(jar_path, all_replacements)
                    print(
                        f"APPLIED {jar_path.name}: "
                        f"classes={len(asm_bytes)} resources={len(res_changes)}"
                    )
                else:
                    print(f"ALREADY_PATCHED {jar_path.name}")

    if args.check and any_pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
