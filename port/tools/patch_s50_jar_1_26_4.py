#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x & resource patcher for Create-Suite-26.4.jar.

Fixes bugs, boot WARNs, dedicated-server reflection crashes, broken assets/lang,
unloaded-chunk force-loads, thread-safety hazards, and high-ROI Java 25 tick/render
hotspots across the Create mega-suite:

1. Boot WARNs & Mixin Compatibility:
   - Demotes unconditional `Azimuth.<init>` tracks+ banner WARN and 2x
     `CreateBitsnBobs.warnAboutCogwheelAssetReplacement` WARNs to INFO.
   - Upgrades 15 mixin JSON configs (`create.mixins.json`, `direct_chute.mixins.json`
     [JAVA_8], and 13 JAVA_21 configs) to `compatibilityLevel: "JAVA_25"`.

2. Dedicated-Server `NoClassDefFoundError` (Lithium & Rhino reflection) & JPMS Mixin Plugin:
   - Erases `PoseStack` -> `Object` in `OrientedContraptionEntity.{repositionOnContraption,
     repositionOnCart}` and `RocketContraptionEntity.applyLocalTransforms` (also fixes
     missing override of `AbstractContraptionEntity.applyLocalTransforms(Object, float)`).
   - Erases `AbstractClientPlayer`/`HumanoidModel$ArmPose` -> `LivingEntity`/`Object` in
     `CustomArmPoseItem`, `PotatoCannonItem`, `ZapperItem`, `ChemicalSprayerItem`, and
     `PlayerRendererMixin` (zero external callers across the pack).
   - Erases client-only params -> `Object` in `CustomRenderedArmorItem`,
     `LayeredArmorItem`, and `HumanoidArmorLayerMixin` (zero external callers).
   - Widens `BlockAndTintGetter` (client-only in MC 26.4) -> common `BlockGetter` in
     `ICustomCTBlocking`, its 8 implementing `Copycat*Block` classes, and
     `ConnectedTextureBehaviourMixin` (zero external callers across the pack).
   - Adds `MixinService.getService().getBytecodeProvider().getClassNode(target, false)`
     JPMS fallback to `FluidicTanksMixinPlugin.shouldApplyMixin`.

3. Stability, Unloaded-Chunk Safety, Assets & Thread Safety:
   - Guards `createdieselgenerators` `ClientGameEvents.addToItemTooltip` against
     `IllegalStateException` during early pre-config tooltip indexing.
   - Guards `cr_aero_structures` `ZombieEngineerNaturalSpawner.onServerTick` with
     `ServerLevel.isLoaded(pos)` before `getHeight`/`getBlockState` at player +/- 40 blocks.
   - Fixes `createatomic` `yellow_cake/slice0..6.json` texture paths (`yellow_cake_*` ->
     `yellow_cake/cake_*`), `simulated` `castor_wheel/block.json` texture paths, and
     missing `en_us.json` keys (`createbionics`, `extendedwrenches`, `garnished`).
   - Wraps 13 runtime static `Map` caches (8 classes) in `Collections.synchronizedMap(...)`.

4. Java 25 Tick, Packet-Flood, Physics, Shape & Render Optimizations:
   - Stops idle 2 Hz broadcast packet floods + FastUtil iterator allocs in
     `ServerChainConveyorHandler.tick()` and `ServerCogwheelChainRidingHandler.tick()`.
   - Eliminates per-tick `ChunkCuboidEntry` allocs and 3x empty TCP packets per chunk
     crossing in `ElectroEnergetics` `WireSync.handlePlayerEnterNewSection`, plus 5x
     idle iterators/tick/dim in `InfrastructureSavedData.{tick,updateAllNodePositions}`.
   - Eliminates 42-dimension idle per-tick `ArrayList`/iterator/lambda allocs in
     `CapabilityMinecartController.tick`, `ContraptionHandler.tick`,
     `CouplingPhysics.tick`, `LinkedControllerServerHandler.tick`,
     `ControlsServerHandler.tick`, `RedstoneLinkInstruction.tick`,
     `PortableEnergyManager.tick`, `MultiMiningServerManager.handleTicking`,
     `MultiMiningClientHandler.handleTick`, `WheelMountBlockEntity.applyAllBatchedForces`,
     `BalloonMap.physicsTick`, `MagnetMap.tick`, and `EndSeaPhysics.physicsTick`.
   - Eliminates per-contraption idle 2x `HashMap` + 2x lambda allocs in
     `MountedStorageManager.tick`.
   - Eliminates per-player 3x `HashMap`/`HashSet` + `ACTIVE` churn and empty-dim
     entity scans in `linktablet` (`TabletReceiverHandler`, `TabletTransmitterHandler`,
     `MonitorScanner`, `DroppedTabletHandler`).
   - Memoizes 15 strictly-pure `BlockState -> VoxelShape` `getShape`/`getCollisionShape`
     methods (rebuilding 4-18 `Block.box`/`Shapes.or`/`Shapes.join` + `Stream.of()` per
     call) in lock-free `ConcurrentHashMap<BlockState, VoxelShape>`.
   - Caches `Pattern.compile` in `PackagerRegexData.extra_gauges$rewriteAddress` via a
     bounded `ConcurrentHashMap` helper, and removes per-frame `Stream` pipeline in
     `AbstractLaserRenderer.renderSafe`.

Usage:
  python port/tools/patch_s50_jar_1_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_s50_jar_1_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"

MIXIN_JSONS_TO_JAVA25 = (
    "cccbridge.mixins.json",
    "create.mixins.json",
    "create_hypertube.mixins.json",
    "create_train_parts.mixins.json",
    "createshufflefilter.mixins.json",
    "deployer.mixins.json",
    "direct_chute.mixins.json",
    "dndesires.mixins.json",
    "extendedwrenches.mixins.json",
    "extra_gauges.mixins.json",
    "interiors.mixins.json",
    "numismatics-common.mixins.json",
    "numismatics.mixins.json",
    "smart_bounds.mixins.json",
    "trading_floor.mixins.json",
)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar1 {
    static final String REGEX_CACHE_CLS = "net/liukrast/eg/mixinExtension/OalgoPackagerRegexCache";
    static final String REGEX_CACHE_ENTRY = REGEX_CACHE_CLS + ".class";

    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String OLD_REPOS_DESC = "(L" + POSE_STACK + ";FLnet/minecraft/world/entity/Entity;)V";
    static final String NEW_REPOS_DESC = "(Ljava/lang/Object;FLnet/minecraft/world/entity/Entity;)V";
    static final String OLD_APPLY_LOCAL_DESC = "(L" + POSE_STACK + ";F)V";
    static final String NEW_APPLY_LOCAL_DESC = "(Ljava/lang/Object;F)V";

    static final String OLD_ARM_POSE_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/player/AbstractClientPlayer;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/client/model/HumanoidModel$ArmPose;";
    static final String NEW_ARM_POSE_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/InteractionHand;)Ljava/lang/Object;";

    static final String OLD_RENDER_ARMOR_DESC =
        "(Lnet/minecraft/client/renderer/entity/layers/HumanoidArmorLayer;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/EquipmentSlot;ILnet/minecraft/client/renderer/entity/state/HumanoidRenderState;)V";
    static final String NEW_RENDER_ARMOR_DESC =
        "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/EquipmentSlot;ILjava/lang/Object;)V";

    static final String CLIENT_TINT_GETTER = "net/minecraft/client/renderer/block/BlockAndTintGetter";
    static final String COMMON_BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    static final String OLD_CT_BLOCKING_DESC =
        "(L" + CLIENT_TINT_GETTER + ";Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;";
    static final String NEW_CT_BLOCKING_DESC =
        "(L" + COMMON_BLOCK_GETTER + ";Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;";

    static final String SHAPE_DESC =
        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";

    static final Map<String, Set<String>> SYNC_MAPS = new LinkedHashMap<>();
    static final Map<String, List<String>> SHAPE_CACHE_TARGETS = new LinkedHashMap<>();

    static {
        // 13 verified runtime static Map caches across 8 classes (descriptor Ljava/util/Map;)
        addSync("net/liukrast/chute/content/block/DirectChuteShapes", "cache", "collisionCache");
        addSync("org/antarcticgardens/cna/content/electricity/network/NetworkTicker", "networks");
        addSync("com/george_vi/electroenergetics/client/NodeVoltageHolder", "NODE_VOLTAGES");
        addSync("com/george_vi/electroenergetics/client/WireRenderer", "CATENARY_EFFECTS", "NODE_DATA", "WIRE_EFFECTS");
        addSync("com/kipti/bnb/content/trinkets/light/headlamp/rendering/pipeline/block_entity/HeadlampVertexBufferCache", "CACHE");
        addSync("com/mred231/aeroworks/content/controls/module/ModulePartials", "BOUNDS", "CACHE");
        addSync("com/cake/struts/content/StrutModelManipulator", "partialModels", "segmentMeshes");
        addSync("com/subset/fluidic_tanks/client/FluidicTankRenderer", "VISUAL_CACHES");

        // 15 strictly-pure BlockState -> VoxelShape methods (zero use of level/pos/ctx/this-fields)
        addShape("com/tiestoettoet/create_train_parts/content/trains/crossing/PoleBlock", "getShape");
        addShape("com/jesz/createdieselgenerators/content/basin_lid/BasinLidBlock", "getShape");
        addShape("org/antarcticgardens/cna/content/electricity/light/LampPostBlock", "getShape");
        addShape("org/antarcticgardens/cna/content/heat/pipe/HeatPipeBlock", "getShape");
        addShape("org/antarcticgardens/cna/content/heat/pump/HeatPumpBlock", "getShape");
        addShape("com/jesz/createdieselgenerators/content/diesel_engine/normal/DieselEngineBlock", "getShape");
        addShape("com/tiestoettoet/create_train_parts/content/trains/crossing/ArmExtenderBlock", "getShape");
        addShape("com/tiestoettoet/create_train_parts/content/trains/crossing/CrossingBlock", "getShape", "getCollisionShape");
        addShape("com/jesz/createdieselgenerators/content/pumpjack/PumpjackCrankBlock", "getShape");
        addShape("org/antarcticgardens/cna/content/electricity/connector/ElectricalConnectorBlock", "getShape");
        addShape("org/antarcticgardens/cna/content/electricity/light/StreetLightBlock", "getShape");
        addShape("systems/alexander/bellsandwhistles/block/custom/HeadlightBlock", "getShape");
        addShape("com/jesz/createdieselgenerators/content/diesel_engine/modular/ModularDieselEngineBlock", "getShape");
        addShape("com/jesz/createdieselgenerators/content/pumpjack/PumpjackHeadBlock", "getShape");
    }

    static void addSync(String cls, String... fields) {
        SYNC_MAPS.computeIfAbsent(cls, k -> new LinkedHashSet<>()).addAll(Arrays.asList(fields));
    }

    static void addShape(String cls, String... methods) {
        SHAPE_CACHE_TARGETS.computeIfAbsent(cls, k -> new ArrayList<>()).addAll(Arrays.asList(methods));
    }

    static final Set<String> CUSTOM_CLASSES = Set.of(
        "com/cake/azimuth/Azimuth",
        "com/kipti/bnb/CreateBitsnBobs",
        "com/simibubi/create/content/contraptions/OrientedContraptionEntity",
        "com/rae/creatingspace/content/rocket/RocketContraptionEntity",
        "com/simibubi/create/foundation/item/CustomArmPoseItem",
        "com/simibubi/create/content/equipment/potatoCannon/PotatoCannonItem",
        "com/simibubi/create/content/equipment/zapper/ZapperItem",
        "com/jesz/createdieselgenerators/content/tools/ChemicalSprayerItem",
        "com/simibubi/create/foundation/mixin/client/PlayerRendererMixin",
        "com/simibubi/create/foundation/item/CustomRenderedArmorItem",
        "com/simibubi/create/foundation/item/LayeredArmorItem",
        "com/simibubi/create/foundation/mixin/client/HumanoidArmorLayerMixin",
        "com/copycatsplus/copycats/foundation/copycat/ICustomCTBlocking",
        "com/copycatsplus/copycats/content/copycat/board/CopycatBoardBlock",
        "com/copycatsplus/copycats/content/copycat/flat_pane/CopycatFlatPaneBlock",
        "com/copycatsplus/copycats/content/copycat/pane/CopycatPaneBlock",
        "com/copycatsplus/copycats/content/copycat/shaft/CopycatShaftBlock",
        "com/copycatsplus/copycats/content/copycat/slope/CopycatSlopeBlock",
        "com/copycatsplus/copycats/content/copycat/stairs/CopycatStairsBlock",
        "com/copycatsplus/copycats/content/copycat/vertical_slope/CopycatVerticalSlopeBlock",
        "com/copycatsplus/copycats/content/copycat/vertical_stairs/CopycatVerticalStairBlock",
        "com/copycatsplus/copycats/mixin/foundation/copycat/ConnectedTextureBehaviourMixin",
        "com/subset/fluidic_tanks/mixin/FluidicTanksMixinPlugin",
        "com/jesz/createdieselgenerators/events/ClientGameEvents",
        "com/example/cr_aero_structures/event/ZombieEngineerNaturalSpawner",
        "com/simibubi/create/content/kinetics/chainConveyor/ServerChainConveyorHandler",
        "com/kipti/bnb/content/kinetics/cogwheel_chain/riding/ServerCogwheelChainRidingHandler",
        "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData",
        "com/george_vi/electroenergetics/content/wire/WireSync",
        "com/simibubi/create/content/contraptions/minecart/capability/CapabilityMinecartController",
        "com/simibubi/create/content/contraptions/ContraptionHandler",
        "com/simibubi/create/content/contraptions/minecart/CouplingPhysics",
        "com/simibubi/create/content/redstone/link/controller/LinkedControllerServerHandler",
        "com/simibubi/create/content/contraptions/actors/trainControls/ControlsServerHandler",
        "com/simibubi/create/content/contraptions/MountedStorageManager",
        "com/railwayteam/railways/content/schedule/RedstoneLinkInstruction",
        "com/mrh0/createaddition/blocks/portable_energy_interface/PortableEnergyManager",
        "dev/ryanhcode/offroad/handlers/server/MultiMiningServerManager",
        "dev/ryanhcode/offroad/handlers/client/MultiMiningClientHandler",
        "dev/ryanhcode/offroad/content/blocks/wheel_mount/WheelMountBlockEntity",
        "dev/eriksonn/aeronautics/content/blocks/hot_air/balloon/map/BalloonMap",
        "dev/simulated_team/simulated/content/end_sea/EndSeaPhysics",
        "dev/simulated_team/simulated/content/blocks/redstone_magnet/MagnetMap",
        "com/modpack/linktablet/compat/TabletReceiverHandler",
        "com/modpack/linktablet/compat/TabletTransmitterHandler",
        "com/modpack/linktablet/compat/MonitorScanner",
        "com/modpack/linktablet/compat/DroppedTabletHandler",
        "dev/simulated_team/simulated/content/blocks/lasers/AbstractLaserRenderer",
        "net/liukrast/eg/mixinExtension/PackagerRegexData"
    );

    static final class Stats {
        int classesPatched;
        int helpersAdded;
        int syncWrapped;
        int shapesCached;
        int customFixed;
        int rejected;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchS50Jar1 <check|apply> <in_dir> <out_dir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        Set<String> allTargets = new LinkedHashSet<>();
        allTargets.addAll(CUSTOM_CLASSES);
        allTargets.addAll(SYNC_MAPS.keySet());
        allTargets.addAll(SHAPE_CACHE_TARGETS.keySet());

        Stats st = new Stats();
        boolean anyPending = false;

        Path helperIn = inDir.resolve(REGEX_CACHE_ENTRY);
        if (!Files.exists(helperIn)) {
            anyPending = true;
            st.helpersAdded++;
            if (apply) {
                byte[] hb = buildRegexCacheClass();
                verifyClassBytes(REGEX_CACHE_CLS, hb);
                Path dest = outDir.resolve(REGEX_CACHE_ENTRY);
                Files.createDirectories(dest.getParent());
                Files.write(dest, hb);
            }
        }

        for (String cls : allTargets) {
            Path p = inDir.resolve(cls + ".class");
            if (!Files.exists(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(p);
            byte[] out = transformClass(cls, raw, st);
            if (out != null) {
                anyPending = true;
                st.classesPatched++;
                if (apply) {
                    Path dest = outDir.resolve(cls + ".class");
                    Files.createDirectories(dest.getParent());
                    Files.write(dest, out);
                }
            }
        }

        System.out.printf(
            "ASM_S50_JAR1 mode=%s pending=%s classes=%d helpers=%d custom=%d shapes=%d sync=%d rejected=%d%n",
            mode, anyPending, st.classesPatched, st.helpersAdded, st.customFixed, st.shapesCached, st.syncWrapped, st.rejected
        );
        if (st.rejected > 0) System.exit(2);
        if (!apply && anyPending) System.exit(1);
    }

    static byte[] transformClass(String clsName, byte[] raw, Stats st) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: read with 0 (NEVER EXPAND_FRAMES)
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            st.rejected++;
            System.err.println("BAD_MAJOR " + clsName + ": " + (cn.version & 0xFFFF));
            return null;
        }

        boolean modified = false;

        // 1. Runtime static Map synchronization
        Set<String> syncFields = SYNC_MAPS.get(clsName);
        if (syncFields != null) {
            int n = wrapSyncMaps(cn, syncFields);
            if (n > 0) {
                modified = true;
                st.syncWrapped += n;
            }
        }

        // 2. Strictly-pure BlockState -> VoxelShape memoization
        List<String> shapeMethods = SHAPE_CACHE_TARGETS.get(clsName);
        if (shapeMethods != null) {
            for (String mName : shapeMethods) {
                if (memoizePureShapeMethod(cn, mName)) {
                    modified = true;
                    st.shapesCached++;
                }
            }
        }

        // 3. Targeted bug fixes & Java 25 optimizations
        boolean customChanged = switch (clsName) {
            case "com/cake/azimuth/Azimuth" ->
                demoteLoggerWarn(cn, "<init>", "Azimuth is present!");
            case "com/kipti/bnb/CreateBitsnBobs" ->
                demoteLoggerWarn(cn, "warnAboutCogwheelAssetReplacement", "Bits 'n' bobs is replacing cogwheel assets");
            case "com/simibubi/create/content/contraptions/OrientedContraptionEntity" ->
                patchOrientedContraptionPoseStack(cn);
            case "com/rae/creatingspace/content/rocket/RocketContraptionEntity" ->
                patchRocketContraptionPoseStack(cn);
            case "com/simibubi/create/foundation/item/CustomArmPoseItem" ->
                eraseArmPoseInterface(cn);
            case "com/simibubi/create/content/equipment/potatoCannon/PotatoCannonItem",
                 "com/simibubi/create/content/equipment/zapper/ZapperItem",
                 "com/jesz/createdieselgenerators/content/tools/ChemicalSprayerItem" ->
                eraseArmPoseImpl(cn);
            case "com/simibubi/create/foundation/mixin/client/PlayerRendererMixin" ->
                eraseArmPoseCaller(cn);
            case "com/simibubi/create/foundation/item/CustomRenderedArmorItem" ->
                eraseArmorRenderInterface(cn);
            case "com/simibubi/create/foundation/item/LayeredArmorItem" ->
                eraseLayeredArmorDefault(cn);
            case "com/simibubi/create/foundation/mixin/client/HumanoidArmorLayerMixin" ->
                eraseArmorRenderCaller(cn);
            case "com/copycatsplus/copycats/foundation/copycat/ICustomCTBlocking",
                 "com/copycatsplus/copycats/content/copycat/board/CopycatBoardBlock",
                 "com/copycatsplus/copycats/content/copycat/flat_pane/CopycatFlatPaneBlock",
                 "com/copycatsplus/copycats/content/copycat/pane/CopycatPaneBlock",
                 "com/copycatsplus/copycats/content/copycat/shaft/CopycatShaftBlock",
                 "com/copycatsplus/copycats/content/copycat/slope/CopycatSlopeBlock",
                 "com/copycatsplus/copycats/content/copycat/stairs/CopycatStairsBlock",
                 "com/copycatsplus/copycats/content/copycat/vertical_slope/CopycatVerticalSlopeBlock",
                 "com/copycatsplus/copycats/content/copycat/vertical_stairs/CopycatVerticalStairBlock" ->
                widenCopycatCTBlocking(cn);
            case "com/copycatsplus/copycats/mixin/foundation/copycat/ConnectedTextureBehaviourMixin" ->
                retargetCopycatCTBlockingCalls(cn);
            case "com/subset/fluidic_tanks/mixin/FluidicTanksMixinPlugin" ->
                patchFluidicTanksMixinPlugin(cn);
            case "com/jesz/createdieselgenerators/events/ClientGameEvents" ->
                guardCdgTooltipConfig(cn);
            case "com/example/cr_aero_structures/event/ZombieEngineerNaturalSpawner" ->
                guardZombieSpawnerIsLoaded(cn);
            case "com/simibubi/create/content/kinetics/chainConveyor/ServerChainConveyorHandler" ->
                guardStaticMapEmpty(cn, "tick", "()V", "hangingPlayers",
                    "Lit/unimi/dsi/fastutil/objects/Object2IntMap;",
                    "it/unimi/dsi/fastutil/objects/Object2IntMap", true, new Object[0]);
            case "com/kipti/bnb/content/kinetics/cogwheel_chain/riding/ServerCogwheelChainRidingHandler" ->
                guardStaticMapEmpty(cn, "tick", "()V", "ridingPlayers",
                    "Lit/unimi/dsi/fastutil/objects/Object2IntMap;",
                    "it/unimi/dsi/fastutil/objects/Object2IntMap", true, new Object[0]);
            case "com/mrh0/createaddition/blocks/portable_energy_interface/PortableEnergyManager" ->
                guardStaticMapEmpty(cn, "tick", "()V", "CONTRAPTIONS",
                    "Ljava/util/Map;", "java/util/Map", true, new Object[0]);
            case "dev/ryanhcode/offroad/content/blocks/wheel_mount/WheelMountBlockEntity" ->
                guardStaticMapEmpty(cn, "applyAllBatchedForces",
                    "(Lnet/minecraft/server/level/ServerLevel;D)V", "queuedWheelMounts",
                    "Ljava/util/Collection;", "java/util/Collection", true,
                    new Object[]{"net/minecraft/server/level/ServerLevel", Opcodes.DOUBLE});
            case "com/modpack/linktablet/compat/MonitorScanner" ->
                guardStaticMapEmpty(cn, "onLevelTick",
                    "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V", "BLOCKS",
                    "Ljava/util/Set;", "java/util/Set", true,
                    new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post"});
            case "dev/ryanhcode/offroad/handlers/server/MultiMiningServerManager" ->
                guardTwoInstanceMapsEmpty(cn, "handleTicking", "(Lnet/minecraft/world/level/Level;)V",
                    "breakingDataMap", "dirtyBreakingData", "Ljava/util/Map;", "java/util/Map",
                    new Object[]{clsName, "net/minecraft/world/level/Level"});
            case "dev/ryanhcode/offroad/handlers/client/MultiMiningClientHandler" ->
                guardTwoInstanceMapsEmpty(cn, "handleTick", "(Lnet/minecraft/world/level/Level;)V",
                    "clientBlockBreakingData", "dirtyData", "Ljava/util/Map;", "java/util/Map",
                    new Object[]{clsName, "net/minecraft/world/level/Level"});
            case "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData" ->
                patchElectroInfraTick(cn);
            case "com/george_vi/electroenergetics/content/wire/WireSync" ->
                patchWireSync(cn);
            case "com/simibubi/create/content/contraptions/minecart/capability/CapabilityMinecartController" ->
                patchMinecartControllerTick(cn);
            case "com/simibubi/create/content/contraptions/ContraptionHandler" ->
                patchContraptionHandlerTick(cn);
            case "com/simibubi/create/content/contraptions/minecart/CouplingPhysics" ->
                patchCouplingPhysicsTick(cn);
            case "com/simibubi/create/content/redstone/link/controller/LinkedControllerServerHandler" ->
                patchLevelAttachedEmptyGuard(cn, "tick", "(Lnet/minecraft/world/level/LevelAccessor;)V",
                    "receivedInputs", "java/util/Map",
                    new Object[]{"net/minecraft/world/level/LevelAccessor"});
            case "com/simibubi/create/content/contraptions/actors/trainControls/ControlsServerHandler" ->
                patchLevelAttachedEmptyGuard(cn, "tick", "(Lnet/minecraft/world/level/LevelAccessor;)V",
                    "receivedInputs", "java/util/Map",
                    new Object[]{"net/minecraft/world/level/LevelAccessor"});
            case "com/railwayteam/railways/content/schedule/RedstoneLinkInstruction" ->
                patchLevelAttachedEmptyGuard(cn, "tick", "(Lnet/minecraft/world/level/Level;)V",
                    "customActors", "java/util/List",
                    new Object[]{"net/minecraft/world/level/Level"});
            case "dev/eriksonn/aeronautics/content/blocks/hot_air/balloon/map/BalloonMap" ->
                patchBalloonPhysicsTick(cn);
            case "dev/simulated_team/simulated/content/end_sea/EndSeaPhysics" ->
                patchEndSeaPhysicsTick(cn);
            case "dev/simulated_team/simulated/content/blocks/redstone_magnet/MagnetMap" ->
                patchMagnetMapTick(cn);
            case "com/simibubi/create/content/contraptions/MountedStorageManager" ->
                patchMountedStorageTick(cn);
            case "com/modpack/linktablet/compat/TabletReceiverHandler" ->
                patchLinkTabletPlayerTick(cn, "LAST_SENT");
            case "com/modpack/linktablet/compat/TabletTransmitterHandler" ->
                patchLinkTabletPlayerTick(cn, "HELD");
            case "com/modpack/linktablet/compat/DroppedTabletHandler" ->
                patchDroppedTabletTick(cn);
            case "dev/simulated_team/simulated/content/blocks/lasers/AbstractLaserRenderer" ->
                patchLaserRenderer(cn);
            case "net/liukrast/eg/mixinExtension/PackagerRegexData" ->
                patchPackagerRegex(cn);
            default -> false;
        };

        if (customChanged) {
            modified = true;
            st.customFixed++;
        }

        if (!modified) return null;

        // HARD INVARIANT: COMPUTE_MAXS ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        try {
            verifyClassBytes(clsName, outBytes);
        } catch (Throwable t) {
            st.rejected++;
            System.err.println("VERIFIER_REJECTED " + clsName + ": " + t);
            t.printStackTrace(System.err);
            return null;
        }
        return outBytes;
    }

    static void verifyClassBytes(String clsName, byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), 0);
        if ((chk.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + (chk.version & 0xFFFF));
        }
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : chk.methods) {
            if (!seenMethods.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + ":" + mn.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions != null && mn.instructions.size() > 0) {
                analyzer.analyze(chk.name, mn);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return mn;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            int acc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
            if ((cn.access & Opcodes.ACC_INTERFACE) != 0) {
                acc = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
            }
            cn.fields.add(new FieldNode(acc, name, "Z", null, Boolean.TRUE));
        }
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getNext();
        }
        return p;
    }

    static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && (owner == null || owner.equals(mi.owner))
                && name.equals(mi.name)
                && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 1. Demote noisy boot Logger.warn -> Logger.info
    // -------------------------------------------------------------------------
    static boolean demoteLoggerWarn(ClassNode cn, String methodName, String msgPrefix) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals(methodName) || mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "org/slf4j/Logger".equals(mi.owner)
                    && "warn".equals(mi.name)) {
                    AbstractInsnNode p = mi.getPrevious();
                    boolean match = false;
                    for (int k = 0; k < 5 && p != null; k++, p = p.getPrevious()) {
                        if (p instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.startsWith(msgPrefix)) {
                            match = true;
                            break;
                        }
                    }
                    if (match) {
                        mi.name = "info";
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // 2. Wrap runtime static Map fields in Collections.synchronizedMap
    // -------------------------------------------------------------------------
    static int wrapSyncMaps(ClassNode cn, Set<String> targetFields) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null || clinit.instructions == null) return 0;
        int wrapped = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.PUTSTATIC && n instanceof FieldInsnNode fi
                && fi.owner.equals(cn.name)
                && targetFields.contains(fi.name)
                && "Ljava/util/Map;".equals(fi.desc)) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "<init>".equals(mi.name)
                    && ("java/util/HashMap".equals(mi.owner)
                        || "java/util/WeakHashMap".equals(mi.owner)
                        || "java/util/LinkedHashMap".equals(mi.owner))) {
                    clinit.instructions.insertBefore(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "java/util/Collections",
                        "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                    wrapped++;
                }
            }
        }
        return wrapped;
    }

    // -------------------------------------------------------------------------
    // 3. Dedicated-server PoseStack / ArmPose / ArmorLayer erasure
    // -------------------------------------------------------------------------
    static boolean patchOrientedContraptionPoseStack(ClassNode cn) {
        boolean changed = false;
        for (String mName : new String[]{"repositionOnContraption", "repositionOnCart"}) {
            MethodNode mn = findMethod(cn, mName, OLD_REPOS_DESC);
            if (mn != null) {
                mn.desc = NEW_REPOS_DESC;
                mn.signature = null;
                if (mn.localVariables != null) {
                    for (LocalVariableNode lv : mn.localVariables) {
                        if (lv.index == 1 && ("L" + POSE_STACK + ";").equals(lv.desc)) {
                            lv.desc = "Ljava/lang/Object;";
                        }
                    }
                }
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                        mn.instructions.insert(vi, new TypeInsnNode(Opcodes.CHECKCAST, POSE_STACK));
                    }
                }
                changed = true;
            }
        }
        MethodNode alt = findMethod(cn, "applyLocalTransforms", NEW_APPLY_LOCAL_DESC);
        if (alt != null && alt.instructions != null) {
            for (AbstractInsnNode n = alt.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && cn.name.equals(mi.owner)
                    && ("repositionOnContraption".equals(mi.name) || "repositionOnCart".equals(mi.name))
                    && OLD_REPOS_DESC.equals(mi.desc)) {
                    mi.desc = NEW_REPOS_DESC;
                    changed = true;
                }
            }
        }
        return changed;
    }

    static boolean patchRocketContraptionPoseStack(ClassNode cn) {
        MethodNode mn = findMethod(cn, "applyLocalTransforms", OLD_APPLY_LOCAL_DESC);
        if (mn == null) return false;
        mn.desc = NEW_APPLY_LOCAL_DESC;
        mn.signature = null;
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (lv.index == 1 && ("L" + POSE_STACK + ";").equals(lv.desc)) {
                    lv.desc = "Ljava/lang/Object;";
                }
            }
        }
        return true;
    }

    static boolean eraseArmPoseInterface(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getArmPose", OLD_ARM_POSE_DESC);
        if (mn == null) return false;
        mn.desc = NEW_ARM_POSE_DESC;
        mn.signature = null;
        return true;
    }

    static boolean eraseArmPoseImpl(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getArmPose", OLD_ARM_POSE_DESC);
        if (mn == null) return false;
        mn.desc = NEW_ARM_POSE_DESC;
        mn.signature = null;
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (lv.index == 2 && "Lnet/minecraft/client/player/AbstractClientPlayer;".equals(lv.desc)) {
                    lv.desc = "Lnet/minecraft/world/entity/LivingEntity;";
                }
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/client/player/AbstractClientPlayer".equals(mi.owner)
                && "isSwinging".equals(mi.name) && "()Z".equals(mi.desc)) {
                mi.owner = "net/minecraft/world/entity/LivingEntity";
            }
        }
        return true;
    }

    static boolean eraseArmPoseCaller(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "com/simibubi/create/foundation/item/CustomArmPoseItem".equals(mi.owner)
                    && "getArmPose".equals(mi.name)
                    && OLD_ARM_POSE_DESC.equals(mi.desc)) {
                    mi.desc = NEW_ARM_POSE_DESC;
                    changed = true;
                }
            }
        }
        return changed;
    }

    static boolean eraseArmorRenderInterface(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderArmorPiece", OLD_RENDER_ARMOR_DESC);
        if (mn == null) return false;
        mn.desc = NEW_RENDER_ARMOR_DESC;
        mn.signature = null;
        return true;
    }

    static boolean eraseLayeredArmorDefault(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderArmorPiece", OLD_RENDER_ARMOR_DESC);
        if (mn == null) return false;
        mn.desc = NEW_RENDER_ARMOR_DESC;
        mn.signature = null;
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (lv.index == 1 || lv.index == 2 || lv.index == 3 || lv.index == 7) {
                    lv.desc = "Ljava/lang/Object;";
                    lv.signature = null;
                }
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                String cast = switch (vi.var) {
                    case 1 -> "net/minecraft/client/renderer/entity/layers/HumanoidArmorLayer";
                    case 2 -> "com/mojang/blaze3d/vertex/PoseStack";
                    case 3 -> "net/minecraft/client/renderer/SubmitNodeCollector";
                    case 7 -> "net/minecraft/client/renderer/entity/state/HumanoidRenderState";
                    default -> null;
                };
                if (cast != null) {
                    mn.instructions.insert(vi, new TypeInsnNode(Opcodes.CHECKCAST, cast));
                }
            }
        }
        return true;
    }

    static boolean eraseArmorRenderCaller(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "com/simibubi/create/foundation/item/CustomRenderedArmorItem".equals(mi.owner)
                    && "renderArmorPiece".equals(mi.name)
                    && OLD_RENDER_ARMOR_DESC.equals(mi.desc)) {
                    mi.desc = NEW_RENDER_ARMOR_DESC;
                    changed = true;
                }
            }
        }
        return changed;
    }

    // Widen BlockAndTintGetter (client-only in MC 26.4) -> common BlockGetter on ICustomCTBlocking & impls
    static boolean widenCopycatCTBlocking(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!("blockCTTowards".equals(mn.name) || "isCTBlocked".equals(mn.name))) continue;
            if (!OLD_CT_BLOCKING_DESC.equals(mn.desc)) continue;
            mn.desc = NEW_CT_BLOCKING_DESC;
            if (mn.signature != null) {
                mn.signature = mn.signature.replace("L" + CLIENT_TINT_GETTER + ";", "L" + COMMON_BLOCK_GETTER + ";");
            }
            if (mn.localVariables != null) {
                for (LocalVariableNode lv : mn.localVariables) {
                    if (("L" + CLIENT_TINT_GETTER + ";").equals(lv.desc)) {
                        lv.desc = "L" + COMMON_BLOCK_GETTER + ";";
                    }
                }
            }
            if (mn.instructions != null) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && CLIENT_TINT_GETTER.equals(mi.owner)) {
                        mi.owner = COMMON_BLOCK_GETTER;
                    } else if (n instanceof FrameNode fn) {
                        replaceFrameType(fn.local, CLIENT_TINT_GETTER, COMMON_BLOCK_GETTER);
                        replaceFrameType(fn.stack, CLIENT_TINT_GETTER, COMMON_BLOCK_GETTER);
                    }
                }
            }
            changed = true;
        }
        return changed;
    }

    static void replaceFrameType(List<Object> list, String from, String to) {
        if (list == null) return;
        for (int i = 0; i < list.size(); i++) {
            if (from.equals(list.get(i))) list.set(i, to);
        }
    }

    static boolean retargetCopycatCTBlockingCalls(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "com/copycatsplus/copycats/foundation/copycat/ICustomCTBlocking".equals(mi.owner)
                    && ("blockCTTowards".equals(mi.name) || "isCTBlocked".equals(mi.name))
                    && OLD_CT_BLOCKING_DESC.equals(mi.desc)) {
                    mi.desc = NEW_CT_BLOCKING_DESC;
                    changed = true;
                }
            }
        }
        return changed;
    }

    // FluidicTanksMixinPlugin: add JPMS-safe MixinService bytecode-provider fallback
    static boolean patchFluidicTanksMixinPlugin(ClassNode cn) {
        if (findMethod(cn, "oalgo$hasClassViaMixinService", "(Ljava/lang/String;)Z") != null) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$hasClassViaMixinService", "(Ljava/lang/String;)Z", null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode retFalse = new LabelNode();
        h.instructions.add(tryStart);
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "org/spongepowered/asm/service/MixinService", "getService",
            "()Lorg/spongepowered/asm/service/IMixinService;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "org/spongepowered/asm/service/IMixinService", "getBytecodeProvider",
            "()Lorg/spongepowered/asm/service/IClassBytecodeProvider;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "org/spongepowered/asm/service/IClassBytecodeProvider", "getClassNode",
            "(Ljava/lang/String;Z)Lorg/objectweb/asm/tree/ClassNode;", true));
        h.instructions.add(tryEnd);
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(catchHandler);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"},
            1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z");
        InsnList body = new InsnList();
        LabelNode fallback = new LabelNode();
        Object[] locals = new Object[]{cn.name, "java/lang/String", "java/lang/String"};
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new IntInsnNode(Opcodes.BIPUSH, 46));
        body.add(new IntInsnNode(Opcodes.BIPUSH, 47));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "replace", "(CC)Ljava/lang/String;", false));
        body.add(new LdcInsnNode(".class"));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ClassLoader", "getResource", "(Ljava/lang/String;)Ljava/net/URL;", false));
        body.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        body.add(new InsnNode(Opcodes.ICONST_1));
        body.add(new InsnNode(Opcodes.IRETURN));
        body.add(fallback);
        body.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasClassViaMixinService", "(Ljava/lang/String;)Z", false));
        body.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions = body;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. CreateDieselGenerators early-config tooltip guard
    // -------------------------------------------------------------------------
    static boolean guardCdgTooltipConfig(ClassNode cn) {
        if (hasField(cn, "oalgo$CdgTooltipConfigGuard")) return false;
        MethodNode mn = reqMethod(cn, "addToItemTooltip",
            "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
        }
        if (lastRet == null) throw new IllegalStateException("No RETURN in addToItemTooltip");

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();
        mn.instructions.insert(tryStart);
        mn.instructions.insertBefore(lastRet, tryEnd);

        InsnList catchCode = new InsnList();
        catchCode.add(handler);
        catchCode.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"},
            1, new Object[]{"java/lang/IllegalStateException"}));
        catchCode.add(new InsnNode(Opcodes.POP));
        catchCode.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.insert(lastRet, catchCode);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, "java/lang/IllegalStateException"));
        addMarker(cn, "oalgo$CdgTooltipConfigGuard");
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. ZombieEngineerNaturalSpawner isLoaded guard (zero new labels/frames!)
    // -------------------------------------------------------------------------
    static boolean guardZombieSpawnerIsLoaded(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onServerTick",
            "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        if (hasCall(mn, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z")) {
            return false;
        }
        AbstractInsnNode getHeightAload = null;
        LabelNode loopContinueLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "MOTION_BLOCKING_NO_LEAVES".equals(fi.name)) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    getHeightAload = prev;
                }
            }
            if (n instanceof IincInsnNode ii && ii.var == 9 && ii.incr == 1) {
                for (AbstractInsnNode p = ii.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof LabelNode ln) {
                        loopContinueLabel = ln;
                        break;
                    }
                    if (p.getOpcode() >= 0) break;
                }
            }
        }
        if (getHeightAload == null || loopContinueLabel == null) {
            throw new IllegalStateException("Could not locate anchors in ZombieEngineerNaturalSpawner.onServerTick");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 10));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 11));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/core/BlockPos$MutableBlockPos", "set",
            "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/server/level/ServerLevel", "isLoaded",
            "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopContinueLabel));
        mn.instructions.insertBefore(getHeightAload, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. Strictly-pure BlockState -> VoxelShape memoization (15 hot blocks)
    // -------------------------------------------------------------------------
    static boolean memoizePureShapeMethod(ClassNode cn, String methodName) {
        String computeName = "oalgo$compute_" + methodName;
        if (findMethod(cn, computeName, SHAPE_DESC) != null) return false;
        MethodNode orig = reqMethod(cn, methodName, SHAPE_DESC);

        String cacheField = "oalgo$shapeCache_" + methodName;
        String cacheGetter = "oalgo$getShapeCache_" + methodName;
        String chm = "java/util/concurrent/ConcurrentHashMap";
        String chmDesc = "Ljava/util/concurrent/ConcurrentHashMap;";

        // 1) Move original method body intact to private helper
        MethodNode moved = new MethodNode(Opcodes.ACC_PRIVATE, computeName, SHAPE_DESC, orig.signature,
            orig.exceptions == null ? null : orig.exceptions.toArray(new String[0]));
        moved.instructions = orig.instructions;
        moved.tryCatchBlocks = orig.tryCatchBlocks;
        moved.localVariables = orig.localVariables;
        moved.maxStack = orig.maxStack;
        moved.maxLocals = orig.maxLocals;
        cn.methods.add(moved);

        // 2) Add volatile static cache field + lazy getter (zero <clinit> side effects)
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            cacheField, chmDesc, null, null));

        MethodNode getter = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            cacheGetter, "()" + chmDesc, null, null);
        LabelNode hit = new LabelNode();
        getter.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, cacheField, chmDesc));
        getter.instructions.add(new InsnNode(Opcodes.DUP));
        getter.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));
        getter.instructions.add(new InsnNode(Opcodes.POP));
        getter.instructions.add(new TypeInsnNode(Opcodes.NEW, chm));
        getter.instructions.add(new InsnNode(Opcodes.DUP));
        getter.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, chm, "<init>", "()V", false));
        getter.instructions.add(new InsnNode(Opcodes.DUP));
        getter.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, cacheField, chmDesc));
        getter.instructions.add(hit);
        getter.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 1, new Object[]{chm}));
        getter.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getter);

        // 3) Replace orig with clean 20-insn memoized wrapper (explicit F_FULL frames)
        InsnList body = new InsnList();
        LabelNode miss = new LabelNode();
        LabelNode retComputed = new LabelNode();
        Object[] locals5 = new Object[]{
            cn.name,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/BlockGetter",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/phys/shapes/CollisionContext",
            chm
        };
        Object[] locals6 = new Object[]{
            cn.name,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/BlockGetter",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/phys/shapes/CollisionContext",
            chm,
            "net/minecraft/world/phys/shapes/VoxelShape"
        };

        body.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, cacheGetter, "()" + chmDesc, false));
        body.add(new VarInsnNode(Opcodes.ASTORE, 5));
        body.add(new VarInsnNode(Opcodes.ALOAD, 5));
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        body.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
        body.add(new VarInsnNode(Opcodes.ASTORE, 6));
        body.add(new VarInsnNode(Opcodes.ALOAD, 6));
        body.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        body.add(new VarInsnNode(Opcodes.ALOAD, 6));
        body.add(new InsnNode(Opcodes.ARETURN));
        body.add(miss);
        body.add(new FrameNode(Opcodes.F_FULL, locals5.length, locals5, 0, new Object[0]));
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new VarInsnNode(Opcodes.ALOAD, 2));
        body.add(new VarInsnNode(Opcodes.ALOAD, 3));
        body.add(new VarInsnNode(Opcodes.ALOAD, 4));
        body.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, computeName, SHAPE_DESC, false));
        body.add(new VarInsnNode(Opcodes.ASTORE, 6));
        body.add(new VarInsnNode(Opcodes.ALOAD, 6));
        body.add(new JumpInsnNode(Opcodes.IFNULL, retComputed));
        body.add(new VarInsnNode(Opcodes.ALOAD, 5));
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new VarInsnNode(Opcodes.ALOAD, 6));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "putIfAbsent",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        body.add(new InsnNode(Opcodes.POP));
        body.add(retComputed);
        body.add(new FrameNode(Opcodes.F_FULL, locals6.length, locals6, 0, new Object[0]));
        body.add(new VarInsnNode(Opcodes.ALOAD, 6));
        body.add(new InsnNode(Opcodes.ARETURN));

        orig.instructions = body;
        orig.tryCatchBlocks = new ArrayList<>();
        orig.localVariables = null;
        return true;
    }

    // -------------------------------------------------------------------------
    // 7. Entry-of-method idle guards (explicit F_FULL frames)
    // -------------------------------------------------------------------------
    static boolean guardStaticMapEmpty(ClassNode cn, String methodName, String desc,
            String fieldName, String fieldDesc, String invokeOwner, boolean isInterface, Object[] entryLocals) {
        MethodNode mn = reqMethod(cn, methodName, desc);
        if (hasCall(mn, invokeOwner, "isEmpty", "()Z")) return false;
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, fieldDesc));
        g.add(new MethodInsnNode(isInterface ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL,
            invokeOwner, "isEmpty", "()Z", isInterface));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    static boolean guardTwoInstanceMapsEmpty(ClassNode cn, String methodName, String desc,
            String fieldA, String fieldB, String fieldDesc, String invokeOwner, Object[] entryLocals) {
        String marker = "oalgo$idleGuard_" + methodName;
        if (hasField(cn, marker)) return false;
        MethodNode mn = reqMethod(cn, methodName, desc);
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, fieldA, fieldDesc));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, invokeOwner, "isEmpty", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, fieldB, fieldDesc));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, invokeOwner, "isEmpty", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        addMarker(cn, marker);
        return true;
    }

    // ElectroEnergetics InfrastructureSavedData.{updateAllNodePositions, tick}
    static boolean patchElectroInfraTick(ClassNode cn) {
        boolean changed = false;
        // 1) updateAllNodePositions(): skip both iterators when empty
        MethodNode upd = reqMethod(cn, "updateAllNodePositions", "()V");
        if (!hasField(cn, "oalgo$infraTickGuard")) {
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dynamicConnectionsToUpdate", "Ljava/util/List;"));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "DYNAMIC_POSITION_NODES", "Ljava/util/Set;"));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(cont);
            g.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
            upd.instructions.insertBefore(upd.instructions.getFirst(), g);

            // 2) tick(): right after `this.updateAllNodePositions()`, return if all 3 queues empty
            MethodNode tick = reqMethod(cn, "tick", "()V");
            AbstractInsnNode updCall = null;
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)
                    && "updateAllNodePositions".equals(mi.name) && "()V".equals(mi.desc)) {
                    updCall = mi;
                    break;
                }
            }
            if (updCall == null) throw new IllegalStateException("Missing updateAllNodePositions call in tick");
            LabelNode contTick = new LabelNode();
            InsnList tg = new InsnList();
            tg.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sableToUpdate", "Lit/unimi/dsi/fastutil/longs/LongList;"));
            tg.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongList", "isEmpty", "()Z", true));
            tg.add(new JumpInsnNode(Opcodes.IFEQ, contTick));
            tg.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sableNodesToUpdate", "Lit/unimi/dsi/fastutil/ints/IntList;"));
            tg.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/IntList", "isEmpty", "()Z", true));
            tg.add(new JumpInsnNode(Opcodes.IFEQ, contTick));
            tg.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nodesToRemove", "Ljava/util/List;"));
            tg.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            tg.add(new JumpInsnNode(Opcodes.IFEQ, contTick));
            tg.add(new InsnNode(Opcodes.RETURN));
            tg.add(contTick);
            tg.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
            tick.instructions.insert(updCall, tg);

            addMarker(cn, "oalgo$infraTickGuard");
            changed = true;
        }
        return changed;
    }

    // ElectroEnergetics WireSync.handlePlayerEnterNewSection:
    //  (a) zero-alloc cuboid check before new ChunkCuboidEntry
    //  (b) suppress 3 empty TCP packets on every chunk crossing
    static boolean patchWireSync(ClassNode cn) {
        if (findMethod(cn, "oalgo$isSameCuboid", "(Lnet/minecraft/server/level/ServerPlayer;J)Z") != null) {
            return false;
        }
        String cuboid = "com/george_vi/electroenergetics/content/wire/WireSync$ChunkCuboidEntry";
        String sp = "net/minecraft/server/level/ServerPlayer";

        // Helper 1: oalgo$isSameCuboid(ServerPlayer, long)Z
        MethodNode same = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$isSameCuboid", "(L" + sp + ";J)Z", null, null);
        LabelNode retFalse = new LabelNode();
        same.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "loadedChunks", "Ljava/util/Map;"));
        same.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        same.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sp, "getUUID", "()Ljava/util/UUID;", false));
        same.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        same.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, cuboid));
        same.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        same.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        same.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        same.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getViewDistance", "()I", false));
        same.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        same.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        same.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getX", "(J)I", false));
        same.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        same.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        same.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cuboid, "minX", "I"));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        same.instructions.add(new InsnNode(Opcodes.ISUB));
        same.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retFalse));
        same.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        same.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cuboid, "maxX", "I"));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        same.instructions.add(new InsnNode(Opcodes.IADD));
        same.instructions.add(new InsnNode(Opcodes.ICONST_1));
        same.instructions.add(new InsnNode(Opcodes.IADD));
        same.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retFalse));
        same.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        same.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getZ", "(J)I", false));
        same.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        same.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        same.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cuboid, "minZ", "I"));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        same.instructions.add(new InsnNode(Opcodes.ISUB));
        same.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retFalse));
        same.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        same.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cuboid, "maxZ", "I"));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        same.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        same.instructions.add(new InsnNode(Opcodes.IADD));
        same.instructions.add(new InsnNode(Opcodes.ICONST_1));
        same.instructions.add(new InsnNode(Opcodes.IADD));
        same.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retFalse));
        same.instructions.add(new InsnNode(Opcodes.ICONST_1));
        same.instructions.add(new InsnNode(Opcodes.IRETURN));
        same.instructions.add(retFalse);
        same.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{sp, Opcodes.LONG}, 0, new Object[0]));
        same.instructions.add(new InsnNode(Opcodes.ICONST_0));
        same.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(same);

        // Helpers 2-4: non-empty packet senders
        addNonEmptyPacketHelper(cn, "oalgo$sendCatenaryIfNonEmpty",
            "com/george_vi/electroenergetics/content/railway_electrification/catenary/SendCatenaryPacket",
            "(Ljava/util/List;)V", false);
        addNonEmptyPacketHelper(cn, "oalgo$clearWiresIfNonEmpty",
            "com/george_vi/electroenergetics/content/wire/ClearWireConnectionsPacket",
            "(Ljava/util/List;Z)V", true);
        addNonEmptyPacketHelper(cn, "oalgo$clearCatenaryIfNonEmpty",
            "com/george_vi/electroenergetics/content/railway_electrification/catenary/ClearCatenaryPacket",
            "(Ljava/util/List;Z)V", true);

        MethodNode mn = reqMethod(cn, "handlePlayerEnterNewSection", "(L" + sp + ";J)V");
        // Insert entry guard
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new VarInsnNode(Opcodes.LLOAD, 2));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isSameCuboid", "(L" + sp + ";J)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, sp, Opcodes.LONG}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);

        // Replace the 3 unconditional packet sends (0 branches, 0 frame changes!)
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "net/createmod/catnip/api/network/NetworkHelper".equals(fi.owner)
                && "INSTANCE".equals(fi.name)) {
                AbstractInsnNode i1 = nextReal(fi);
                AbstractInsnNode i2 = i1 != null ? nextReal(i1) : null;
                AbstractInsnNode i3 = i2 != null ? nextReal(i2) : null;
                AbstractInsnNode i4 = i3 != null ? nextReal(i3) : null;
                AbstractInsnNode i5 = i4 != null ? nextReal(i4) : null;
                AbstractInsnNode i6 = i5 != null ? nextReal(i5) : null;
                if (i1 instanceof VarInsnNode pVar && pVar.getOpcode() == Opcodes.ALOAD && pVar.var == 1
                    && i2 instanceof TypeInsnNode nw && nw.getOpcode() == Opcodes.NEW
                    && i3 != null && i3.getOpcode() == Opcodes.DUP
                    && i4 instanceof VarInsnNode listVar && listVar.getOpcode() == Opcodes.ALOAD) {
                    if ("com/george_vi/electroenergetics/content/railway_electrification/catenary/SendCatenaryPacket".equals(nw.desc)
                        && i5 instanceof MethodInsnNode init && "<init>".equals(init.name)
                        && i6 instanceof MethodInsnNode send && "sendToClient".equals(send.name)) {
                        next = i6.getNext();
                        mn.instructions.insertBefore(fi, new VarInsnNode(Opcodes.ALOAD, 1));
                        mn.instructions.insertBefore(fi, new VarInsnNode(Opcodes.ALOAD, listVar.var));
                        mn.instructions.insertBefore(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$sendCatenaryIfNonEmpty", "(L" + sp + ";Ljava/util/List;)V", false));
                        mn.instructions.remove(fi);
                        mn.instructions.remove(i1);
                        mn.instructions.remove(i2);
                        mn.instructions.remove(i3);
                        mn.instructions.remove(i4);
                        mn.instructions.remove(i5);
                        mn.instructions.remove(i6);
                        replaced++;
                    } else if (("com/george_vi/electroenergetics/content/wire/ClearWireConnectionsPacket".equals(nw.desc)
                            || "com/george_vi/electroenergetics/content/railway_electrification/catenary/ClearCatenaryPacket".equals(nw.desc))
                        && i5 != null && i5.getOpcode() == Opcodes.ICONST_0
                        && i6 instanceof MethodInsnNode init && "<init>".equals(init.name)) {
                        AbstractInsnNode i7 = nextReal(i6);
                        if (i7 instanceof MethodInsnNode send && "sendToClient".equals(send.name)) {
                            String hName = nw.desc.endsWith("ClearWireConnectionsPacket")
                                ? "oalgo$clearWiresIfNonEmpty" : "oalgo$clearCatenaryIfNonEmpty";
                            next = i7.getNext();
                            mn.instructions.insertBefore(fi, new VarInsnNode(Opcodes.ALOAD, 1));
                            mn.instructions.insertBefore(fi, new VarInsnNode(Opcodes.ALOAD, listVar.var));
                            mn.instructions.insertBefore(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                                hName, "(L" + sp + ";Ljava/util/List;)V", false));
                            mn.instructions.remove(fi);
                            mn.instructions.remove(i1);
                            mn.instructions.remove(i2);
                            mn.instructions.remove(i3);
                            mn.instructions.remove(i4);
                            mn.instructions.remove(i5);
                            mn.instructions.remove(i6);
                            mn.instructions.remove(i7);
                            replaced++;
                        }
                    }
                }
            }
            n = next;
        }
        if (replaced != 3) {
            throw new IllegalStateException("Expected 3 WireSync packet sends replaced, got " + replaced);
        }
        return true;
    }

    static void addNonEmptyPacketHelper(ClassNode cn, String helperName, String pktCls, String ctorDesc, boolean hasFalseFlag) {
        String sp = "net/minecraft/server/level/ServerPlayer";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            helperName, "(L" + sp + ";Ljava/util/List;)V", null, null);
        LabelNode send = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, send));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.instructions.add(send);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{sp, "java/util/List"}, 0, new Object[0]));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/createmod/catnip/api/network/NetworkHelper", "INSTANCE",
            "Lnet/createmod/catnip/api/network/NetworkHelper;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, pktCls));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        if (hasFalseFlag) h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, pktCls, "<init>", ctorDesc, false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/createmod/catnip/api/network/NetworkHelper", "sendToClient",
            "(L" + sp + ";Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", true));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
    }

    // Create CapabilityMinecartController.tick(Level): skip new ArrayList() + 4 iterators on idle dims
    static boolean patchMinecartControllerTick(ClassNode cn) {
        if (findMethod(cn, "oalgo$isIdle", "(Lnet/minecraft/world/level/Level;)Z") != null) return false;
        String lvl = "net/minecraft/world/level/Level";
        String la = "net/createmod/catnip/api/data/LevelAttached";
        String laDesc = "L" + la + ";";
        String laGet = "(Lnet/minecraft/world/level/LevelAccessor;)Ljava/lang/Object;";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isIdle", "(L" + lvl + ";)Z", null, null);
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "loadedMinecartsByUUID", laDesc));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, la, "get", laGet, false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "queuedAdditions", laDesc));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, la, "get", laGet, false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "queuedUnloads", laDesc));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, la, "get", laGet, false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{lvl}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "tick", "(L" + lvl + ";)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIdle", "(L" + lvl + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{lvl}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Create ContraptionHandler.tick(Level)
    static boolean patchContraptionHandlerTick(ClassNode cn) {
        if (findMethod(cn, "oalgo$isIdle", "(Lnet/minecraft/world/level/Level;)Z") != null) return false;
        String lvl = "net/minecraft/world/level/Level";
        String la = "net/createmod/catnip/api/data/LevelAttached";
        String laDesc = "L" + la + ";";
        String laGet = "(Lnet/minecraft/world/level/LevelAccessor;)Ljava/lang/Object;";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isIdle", "(L" + lvl + ";)Z", null, null);
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "loadedContraptions", laDesc));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, la, "get", laGet, false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "queuedAdditions", laDesc));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, la, "get", laGet, false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{lvl}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "tick", "(L" + lvl + ";)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIdle", "(L" + lvl + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{lvl}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Create CouplingPhysics.tick(Level): skip lambda allocation when loadedMinecartsWithCoupling is empty
    static boolean patchCouplingPhysicsTick(ClassNode cn) {
        String lvl = "net/minecraft/world/level/Level";
        MethodNode mn = reqMethod(cn, "tick", "(L" + lvl + ";)V");
        if (hasCall(mn, "java/util/Set", "isEmpty", "()Z")) return false;
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "com/simibubi/create/content/contraptions/minecart/capability/CapabilityMinecartController",
            "loadedMinecartsWithCoupling", "Lnet/createmod/catnip/api/data/LevelAttached;"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/createmod/catnip/api/data/LevelAttached", "get",
            "(Lnet/minecraft/world/level/LevelAccessor;)Ljava/lang/Object;", false));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{lvl}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Generic LevelAttached<Map/List> empty guard at entry of static tick(Level/LevelAccessor)
    static boolean patchLevelAttachedEmptyGuard(ClassNode cn, String methodName, String desc,
            String fieldName, String castType, Object[] entryLocals) {
        MethodNode mn = reqMethod(cn, methodName, desc);
        if (hasCall(mn, castType, "isEmpty", "()Z")) return false;
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName,
            "Lnet/createmod/catnip/api/data/LevelAttached;"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/createmod/catnip/api/data/LevelAttached", "get",
            "(Lnet/minecraft/world/level/LevelAccessor;)Ljava/lang/Object;", false));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, castType));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, castType, "isEmpty", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Aeronautics BalloonMap.physicsTick(ServerLevel, double)
    static boolean patchBalloonPhysicsTick(ClassNode cn) {
        String sl = "net/minecraft/server/level/ServerLevel";
        MethodNode mn = reqMethod(cn, "physicsTick", "(L" + sl + ";D)V");
        if (hasCall(mn, "it/unimi/dsi/fastutil/objects/ObjectSet", "isEmpty", "()Z")) return false;
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "MAP", "Lnet/createmod/catnip/api/data/LevelAttached;"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/createmod/catnip/api/data/LevelAttached", "get",
            "(Lnet/minecraft/world/level/LevelAccessor;)Ljava/lang/Object;", false));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "balloons", "Lit/unimi/dsi/fastutil/objects/ObjectSet;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectSet", "isEmpty", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{sl, Opcodes.DOUBLE}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Simulated EndSeaPhysics.physicsTick(double, ServerLevel): skip BoundingBox3d/getAllIntersecting/2x Vector3d when 0 sublevels
    static boolean patchEndSeaPhysicsTick(ClassNode cn) {
        String sl = "net/minecraft/server/level/ServerLevel";
        if (findMethod(cn, "oalgo$hasActiveSubLevels", "(L" + sl + ";)Z") != null) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$hasActiveSubLevels", "(L" + sl + ";)Z", null, null);
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "dev/ryanhcode/sable/api/sublevel/SubLevelContainer", "getContainer",
            "(L" + sl + ";)Ldev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer", "getAllSubLevels",
            "()Ljava/util/List;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{sl}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "physicsTick", "(DL" + sl + ";)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasActiveSubLevels", "(L" + sl + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, Opcodes.DOUBLE, sl}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Simulated MagnetMap.tick(Level): skip removeIf + iterator when pairSubMap is null or empty
    static boolean patchMagnetMapTick(ClassNode cn) {
        String lvl = "net/minecraft/world/level/Level";
        if (findMethod(cn, "oalgo$isIdle", "(L" + cn.name + ";L" + lvl + ";)Z") != null) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$isIdle", "(L" + cn.name + ";L" + lvl + ";)Z", null, null);
        LabelNode retTrue = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pairMap", "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retTrue);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, lvl}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "tick", "(L" + lvl + ";)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIdle", "(L" + cn.name + ";L" + lvl + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, lvl}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Create MountedStorageManager.tick: skip 2x HashMap + 2x lambda alloc when zero storages are dirty
    static boolean patchMountedStorageTick(ClassNode cn) {
        if (findMethod(cn, "oalgo$hasAnyDirty", "(L" + cn.name + ";)Z") != null) return false;
        String syncIface = "com/simibubi/create/api/contraption/storage/SyncedMountedStorage";
        String ce = "com/simibubi/create/content/contraptions/AbstractContraptionEntity";

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$hasAnyDirty", "(L" + cn.name + ";)Z", null, null);
        LabelNode loop1 = new LabelNode();
        LabelNode check2 = new LabelNode();
        LabelNode loop2 = new LabelNode();
        LabelNode retFalse = new LabelNode();

        // Loop 1: syncedItems.values()
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "syncedItems", "Lcom/google/common/collect/ImmutableMap;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(loop1);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, check2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, syncIface));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, syncIface, "isDirty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loop1));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Loop 2: syncedFluids.values()
        h.instructions.add(check2);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "syncedFluids", "Lcom/google/common/collect/ImmutableMap;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(loop2);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, syncIface));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, syncIface, "isDirty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loop2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));

        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        // Insert right before the first `new HashMap` (right after the F_SAME frame at offset 39)
        MethodNode mn = reqMethod(cn, "tick", "(L" + ce + ";)V");
        AbstractInsnNode newHashMap = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                newHashMap = ti;
                break;
            }
        }
        if (newHashMap == null) throw new IllegalStateException("Missing new HashMap in MountedStorageManager.tick");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasAnyDirty", "(L" + cn.name + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, ce}, 0, new Object[0]));
        mn.instructions.insertBefore(newHashMap, g);
        return true;
    }

    // LinkTablet TabletReceiverHandler & TabletTransmitterHandler: zero-alloc fast-skip when player has no tablet
    static boolean patchLinkTabletPlayerTick(ClassNode cn, String secondMapField) {
        String evt = "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post";
        String sp = "net/minecraft/server/level/ServerPlayer";
        String inv = "net/minecraft/world/entity/player/Inventory";
        if (findMethod(cn, "oalgo$canSkipPlayerTick", "(L" + evt + ";)Z") != null) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$canSkipPlayerTick", "(L" + evt + ";)Z", null, null);
        LabelNode retTrue = new LabelNode();
        LabelNode retFalse = new LabelNode();
        LabelNode loop = new LabelNode();

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evt, "getEntity",
            "()Lnet/minecraft/world/entity/player/Player;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, sp));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, sp));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sp, "getUUID", "()Ljava/util/UUID;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ACTIVE", "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));

        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, secondMapField, "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sp, "getInventory", "()L" + inv + ";", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inv, "getContainerSize", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));

        h.instructions.add(loop);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{evt, "net/minecraft/world/entity/player/Player", sp, "java/util/UUID", inv, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retTrue));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inv, "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/modpack/linktablet/item/TabletItem"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        h.instructions.add(new IincInsnNode(6, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{evt}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));

        h.instructions.add(retTrue);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{evt}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "onPlayerTick", "(L" + evt + ";)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canSkipPlayerTick", "(L" + evt + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{evt}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // LinkTablet DroppedTabletHandler.onLevelTick: skip empty/unloaded dimensions (0 loaded chunks & not in ACTIVE)
    static boolean patchDroppedTabletTick(ClassNode cn) {
        String evt = "net/neoforged/neoforge/event/tick/LevelTickEvent$Post";
        String sl = "net/minecraft/server/level/ServerLevel";
        if (findMethod(cn, "oalgo$canSkipLevel", "(L" + evt + ";)Z") != null) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$canSkipLevel", "(L" + evt + ";)Z", null, null);
        LabelNode retTrue = new LabelNode();
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, evt, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, sl));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, sl));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sl, "getGameTime", "()J", false));
        h.instructions.add(new LdcInsnNode(4L));
        h.instructions.add(new InsnNode(Opcodes.LREM));
        h.instructions.add(new InsnNode(Opcodes.LCONST_0));
        h.instructions.add(new InsnNode(Opcodes.LCMP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ACTIVE", "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sl, "getChunkSource",
            "()Lnet/minecraft/server/level/ServerChunkCache;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerChunkCache",
            "getLoadedChunksCount", "()I", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        h.instructions.add(retTrue);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{evt}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{evt}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "onLevelTick", "(L" + evt + ";)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canSkipLevel", "(L" + evt + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{evt}, 0, new Object[0]));
        mn.instructions.insertBefore(mn.instructions.getFirst(), g);
        return true;
    }

    // Simulated AbstractLaserRenderer.renderSafe: eliminate Stream/filter/map/findFirst/Optional per frame
    static boolean patchLaserRenderer(ClassNode cn) {
        String beCls = "dev/simulated_team/simulated/content/blocks/lasers/AbstractLaserBlockEntity";
        String lbCls = "dev/simulated_team/simulated/content/blocks/lasers/LaserBehaviour";
        if (findMethod(cn, "oalgo$findLaserBehaviour", "(L" + beCls + ";)L" + lbCls + ";") != null) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$findLaserBehaviour", "(L" + beCls + ";)L" + lbCls + ";", null, null);
        LabelNode loop = new LabelNode();
        LabelNode retNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, beCls, "getAllBehaviours", "()Ljava/util/Collection;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(loop);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{beCls, "java/util/Iterator"}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, lbCls));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, lbCls));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(retNull);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{beCls}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        MethodNode mn = reqMethod(cn, "renderSafe",
            "(L" + beCls + ";FLcom/mojang/blaze3d/vertex/PoseStack;Lcom/simibubi/create/foundation/render/MultiBufferSource;II)V");
        AbstractInsnNode startCall = null;
        AbstractInsnNode endCast = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (startCall == null && n instanceof MethodInsnNode mi && beCls.equals(mi.owner) && "getAllBehaviours".equals(mi.name)) {
                startCall = mi;
            } else if (startCall != null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && lbCls.equals(ti.desc)) {
                endCast = ti;
                break;
            }
        }
        if (startCall == null || endCast == null) {
            throw new IllegalStateException("Could not find stream pipeline in AbstractLaserRenderer.renderSafe");
        }
        mn.instructions.insertBefore(startCall, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$findLaserBehaviour", "(L" + beCls + ";)L" + lbCls + ";", false));
        AbstractInsnNode cur = startCall;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == endCast) break;
            cur = nxt;
        }
        return true;
    }

    // ExtraGauges PackagerRegexData.extra_gauges$rewriteAddress: route Pattern.compile -> bounded cache helper
    static boolean patchPackagerRegex(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "extra_gauges$rewriteAddress", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "java/util/regex/Pattern".equals(mi.owner)
                && "compile".equals(mi.name)
                && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                mi.owner = REGEX_CACHE_CLS;
                changed = true;
            }
        }
        return changed;
    }

    static byte[] buildRegexCacheClass() {
        String chm = "java/util/concurrent/ConcurrentHashMap";
        String pat = "java/util/regex/Pattern";
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
            REGEX_CACHE_CLS, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "CACHE", "L" + chm + ";", null, null).visitEnd();

        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitTypeInsn(Opcodes.NEW, chm);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, chm, "<init>", "()V", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, REGEX_CACHE_CLS, "CACHE", "L" + chm + ";");
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "compile", "(Ljava/lang/String;)L" + pat + ";", null, null);
        mv.visitCode();
        Label miss = new Label();
        Label skipClear = new Label();
        mv.visitFieldInsn(Opcodes.GETSTATIC, REGEX_CACHE_CLS, "CACHE", "L" + chm + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, pat);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, miss);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitInsn(Opcodes.ARETURN);

        mv.visitLabel(miss);
        mv.visitFrame(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, pat, "compile", "(Ljava/lang/String;)L" + pat + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, REGEX_CACHE_CLS, "CACHE", "L" + chm + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, chm, "size", "()I", false);
        mv.visitIntInsn(Opcodes.SIPUSH, 256);
        mv.visitJumpInsn(Opcodes.IF_ICMPLT, skipClear);
        mv.visitFieldInsn(Opcodes.GETSTATIC, REGEX_CACHE_CLS, "CACHE", "L" + chm + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, chm, "clear", "()V", false);

        mv.visitLabel(skipClear);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", pat}, 0, new Object[0]);
        mv.visitFieldInsn(Opcodes.GETSTATIC, REGEX_CACHE_CLS, "CACHE", "L" + chm + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, chm, "putIfAbsent",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""

YELLOW_CAKE_FILES = tuple(
    f"assets/createatomic/models/block/yellow_cake/slice{i}.json" for i in range(7)
)
YELLOW_CAKE_REPLACEMENTS = (
    ("createatomic:block/yellow_cake_bottom", "createatomic:block/yellow_cake/cake_bottom"),
    ("createatomic:block/yellow_cake_top", "createatomic:block/yellow_cake/cake_top"),
    ("createatomic:block/yellow_cake_side", "createatomic:block/yellow_cake/cake_side"),
    ("createatomic:block/yellow_cake_inner", "createatomic:block/yellow_cake/cake_inner"),
)
CASTOR_MODEL_FILE = "assets/simulated/models/block/castor_wheel/block.json"
LANG_ADDITIONS: dict[str, dict[str, str]] = {
    "assets/createbionics/lang/en_us.json": {
        "item.createbionics.headset": "Headset",
        "item.createbionics.inventory_preview": "Inventory Preview",
    },
    "assets/extendedwrenches/lang/en_us.json": {
        "item.extendedwrenches.extended_wrench": "Extended Wrench",
    },
    "assets/garnished/lang/en_us.json": {
        "item.garnished.nuts_package": "Nuts Package",
    },
}

ASM_CLASSES = (
    "com/cake/azimuth/Azimuth.class",
    "com/kipti/bnb/CreateBitsnBobs.class",
    "com/simibubi/create/content/contraptions/OrientedContraptionEntity.class",
    "com/rae/creatingspace/content/rocket/RocketContraptionEntity.class",
    "com/simibubi/create/foundation/item/CustomArmPoseItem.class",
    "com/simibubi/create/content/equipment/potatoCannon/PotatoCannonItem.class",
    "com/simibubi/create/content/equipment/zapper/ZapperItem.class",
    "com/jesz/createdieselgenerators/content/tools/ChemicalSprayerItem.class",
    "com/simibubi/create/foundation/mixin/client/PlayerRendererMixin.class",
    "com/simibubi/create/foundation/item/CustomRenderedArmorItem.class",
    "com/simibubi/create/foundation/item/LayeredArmorItem.class",
    "com/simibubi/create/foundation/mixin/client/HumanoidArmorLayerMixin.class",
    "com/copycatsplus/copycats/foundation/copycat/ICustomCTBlocking.class",
    "com/copycatsplus/copycats/content/copycat/board/CopycatBoardBlock.class",
    "com/copycatsplus/copycats/content/copycat/flat_pane/CopycatFlatPaneBlock.class",
    "com/copycatsplus/copycats/content/copycat/pane/CopycatPaneBlock.class",
    "com/copycatsplus/copycats/content/copycat/shaft/CopycatShaftBlock.class",
    "com/copycatsplus/copycats/content/copycat/slope/CopycatSlopeBlock.class",
    "com/copycatsplus/copycats/content/copycat/stairs/CopycatStairsBlock.class",
    "com/copycatsplus/copycats/content/copycat/vertical_slope/CopycatVerticalSlopeBlock.class",
    "com/copycatsplus/copycats/content/copycat/vertical_stairs/CopycatVerticalStairBlock.class",
    "com/copycatsplus/copycats/mixin/foundation/copycat/ConnectedTextureBehaviourMixin.class",
    "com/subset/fluidic_tanks/mixin/FluidicTanksMixinPlugin.class",
    "com/jesz/createdieselgenerators/events/ClientGameEvents.class",
    "com/example/cr_aero_structures/event/ZombieEngineerNaturalSpawner.class",
    "com/simibubi/create/content/kinetics/chainConveyor/ServerChainConveyorHandler.class",
    "com/kipti/bnb/content/kinetics/cogwheel_chain/riding/ServerCogwheelChainRidingHandler.class",
    "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData.class",
    "com/george_vi/electroenergetics/content/wire/WireSync.class",
    "com/simibubi/create/content/contraptions/minecart/capability/CapabilityMinecartController.class",
    "com/simibubi/create/content/contraptions/ContraptionHandler.class",
    "com/simibubi/create/content/contraptions/minecart/CouplingPhysics.class",
    "com/simibubi/create/content/redstone/link/controller/LinkedControllerServerHandler.class",
    "com/simibubi/create/content/contraptions/actors/trainControls/ControlsServerHandler.class",
    "com/simibubi/create/content/contraptions/MountedStorageManager.class",
    "com/railwayteam/railways/content/schedule/RedstoneLinkInstruction.class",
    "com/mrh0/createaddition/blocks/portable_energy_interface/PortableEnergyManager.class",
    "dev/ryanhcode/offroad/handlers/server/MultiMiningServerManager.class",
    "dev/ryanhcode/offroad/handlers/client/MultiMiningClientHandler.class",
    "dev/ryanhcode/offroad/content/blocks/wheel_mount/WheelMountBlockEntity.class",
    "dev/eriksonn/aeronautics/content/blocks/hot_air/balloon/map/BalloonMap.class",
    "dev/simulated_team/simulated/content/end_sea/EndSeaPhysics.class",
    "dev/simulated_team/simulated/content/blocks/redstone_magnet/MagnetMap.class",
    "com/modpack/linktablet/compat/TabletReceiverHandler.class",
    "com/modpack/linktablet/compat/TabletTransmitterHandler.class",
    "com/modpack/linktablet/compat/MonitorScanner.class",
    "com/modpack/linktablet/compat/DroppedTabletHandler.class",
    "dev/simulated_team/simulated/content/blocks/lasers/AbstractLaserRenderer.class",
    "net/liukrast/eg/mixinExtension/PackagerRegexData.class",
    # Sync Map classes
    "net/liukrast/chute/content/block/DirectChuteShapes.class",
    "org/antarcticgardens/cna/content/electricity/network/NetworkTicker.class",
    "com/george_vi/electroenergetics/client/NodeVoltageHolder.class",
    "com/george_vi/electroenergetics/client/WireRenderer.class",
    "com/kipti/bnb/content/trinkets/light/headlamp/rendering/pipeline/block_entity/HeadlampVertexBufferCache.class",
    "com/mred231/aeroworks/content/controls/module/ModulePartials.class",
    "com/cake/struts/content/StrutModelManipulator.class",
    "com/subset/fluidic_tanks/client/FluidicTankRenderer.class",
    # Pure VoxelShape memoization targets
    "com/tiestoettoet/create_train_parts/content/trains/crossing/PoleBlock.class",
    "com/jesz/createdieselgenerators/content/basin_lid/BasinLidBlock.class",
    "org/antarcticgardens/cna/content/electricity/light/LampPostBlock.class",
    "org/antarcticgardens/cna/content/heat/pipe/HeatPipeBlock.class",
    "org/antarcticgardens/cna/content/heat/pump/HeatPumpBlock.class",
    "com/jesz/createdieselgenerators/content/diesel_engine/normal/DieselEngineBlock.class",
    "com/tiestoettoet/create_train_parts/content/trains/crossing/ArmExtenderBlock.class",
    "com/tiestoettoet/create_train_parts/content/trains/crossing/CrossingBlock.class",
    "com/jesz/createdieselgenerators/content/pumpjack/PumpjackCrankBlock.class",
    "org/antarcticgardens/cna/content/electricity/connector/ElectricalConnectorBlock.class",
    "org/antarcticgardens/cna/content/electricity/light/StreetLightBlock.class",
    "systems/alexander/bellsandwhistles/block/custom/HeadlightBlock.class",
    "com/jesz/createdieselgenerators/content/diesel_engine/modular/ModularDieselEngineBlock.class",
    "com/jesz/createdieselgenerators/content/pumpjack/PumpjackHeadBlock.class",
)
HELPER_CLASS_ENTRY = "net/liukrast/eg/mixinExtension/OalgoPackagerRegexCache.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def compute_resource_replacements(zf) -> dict[str, bytes]:
    repl: dict[str, bytes] = {}
    names = set(zf.namelist())

    # 1. Mixin compatibilityLevel -> JAVA_25
    for m in MIXIN_JSONS_TO_JAVA25:
        if m not in names:
            continue
        raw = zf.read(m).decode("utf-8-sig")
        data = json.loads(raw)
        if data.get("compatibilityLevel") != "JAVA_25":
            data["compatibilityLevel"] = "JAVA_25"
            repl[m] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # 2. createatomic yellow_cake slice0..6 texture path fix
    for path in YELLOW_CAKE_FILES:
        if path not in names:
            continue
        txt = zf.read(path).decode("utf-8-sig")
        new_txt = txt
        for old, new in YELLOW_CAKE_REPLACEMENTS:
            new_txt = new_txt.replace(old, new)
        if new_txt != txt:
            repl[path] = new_txt.encode("utf-8")

    # 3. simulated castor_wheel/block.json texture path fix
    if CASTOR_MODEL_FILE in names:
        raw = zf.read(CASTOR_MODEL_FILE).decode("utf-8-sig")
        data = json.loads(raw)
        tex = data.get("textures")
        if isinstance(tex, dict):
            changed = False
            if tex.get("1") == "castor":
                tex["1"] = "simulated:block/castor_wheel/castor"
                changed = True
            if tex.get("3") == "block/castor_top":
                tex["3"] = "simulated:block/castor_wheel/castor_top"
                changed = True
            if changed:
                repl[CASTOR_MODEL_FILE] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # 4. Missing en_us.json lang keys
    for path, additions in LANG_ADDITIONS.items():
        if path not in names:
            continue
        raw = zf.read(path).decode("utf-8-sig")
        data = json.loads(raw)
        changed = False
        for k, v in additions.items():
            if k not in data:
                data[k] = v
                changed = True
        if changed:
            repl[path] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    return repl


def run_patch(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    import zipfile

    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar1_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            res_repl = compute_resource_replacements(zf)
            for rel in ASM_CLASSES:
                if rel not in names:
                    print(f"ERROR: missing target class {rel} in {jar_path}", file=sys.stderr)
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            if HELPER_CLASS_ENTRY in names:
                dest = in_dir / HELPER_CLASS_ENTRY
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(HELPER_CLASS_ENTRY))

        src = wd / "PatchS50Jar1.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
        cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
        mode = "apply" if apply else "check"
        proc = subprocess.run(
            [java, "-cp", cp, "PatchS50Jar1", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if proc.returncode == 2:
            return 2

        asm_pending = proc.returncode != 0
        if not apply:
            pending = asm_pending or bool(res_repl)
            print(f"CHECK {jar_path.name}: {'PENDING' if pending else 'APPLIED'} (asm_pending={asm_pending}, res_pending={len(res_repl)})")
            return 1 if pending else 0

        replacements: dict[str, bytes] = dict(res_repl)
        additions: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            if rel == HELPER_CLASS_ENTRY:
                additions[rel] = p.read_bytes()
            else:
                replacements[rel] = p.read_bytes()

        if not replacements and not additions:
            print(f"APPLY {jar_path.name}: ALREADY_APPLIED sha256={sha256_file(jar_path)}")
            return 0

        tmp_jar = jar_path.with_name(jar_path.name + ".s50_tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
                tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    fn = info.filename
                    fn_low = fn.lower()
                    if fn in seen:
                        continue
                    if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                        continue
                    seen.add(fn)
                    if fn in replacements:
                        data = replacements[fn]
                        dt = FIXED_ZIP_TIME
                        compress = zipfile.ZIP_DEFLATED
                    else:
                        data = zin.read(fn)
                        dt = info.date_time
                        compress = (
                            zipfile.ZIP_STORED
                            if (info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")))
                            else info.compress_type
                        )
                    out_info = zipfile.ZipInfo(fn, date_time=dt)
                    out_info.compress_type = compress
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    zout.writestr(out_info, data, compress_type=compress)
                for fn, data in additions.items():
                    if fn in seen:
                        continue
                    seen.add(fn)
                    out_info = zipfile.ZipInfo(fn, date_time=FIXED_ZIP_TIME)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            tmp_jar.unlink(missing_ok=True)

        print(
            f"APPLY {jar_path.name}: PATCHED (replaced={len(replacements)}, added={len(additions)}) "
            f"sha256={sha256_file(jar_path)}"
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Create-Suite bugfix & Java 25 optimizer.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is applied (read-only, exit 0 iff applied)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    args = parser.parse_args()

    target = resolve_jar(Path(args.check or args.apply))
    return run_patch(target, apply=bool(args.apply), asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
