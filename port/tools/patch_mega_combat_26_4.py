#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for OalgoCraft 26.4 SLICE 5
(Combat, Guns, Vehicles, Food, Decor, FramedBlocks, Quark, Supplementaries,
Balm, Fuzs, QoL, KubeJS, Compass, AntiqueAtlas & OPAC).

Phase 1: Runs shared zero-risk Java 25 lazy-helper optimizer (`j25_opt_core.py`):
  read-only escape-analyzed Enum.values() caching, constant Pattern.compile(String)
  hoisting, Math.random() -> ThreadLocalRandom.current().nextDouble(), and local
  non-escaping StringBuffer -> StringBuilder across all 25 slice JARs (15 pending,
  208 classes; preserves GunRefitScreen & @Mixin exclusions and META-INF/jarjar STORED).

Phase 2: Verified hot-path bytecode optimizations, thread-safety fixes, and live
bug fixes across 19 JARs (40 classes, strictly ClassWriter(COMPUTE_MAXS) + explicit
FrameNodes, zero COMPUTE_FRAMES, verified with CheckClassAdapter + BasicVerifier):

  BUG FIXES (from Master Defect Ledger #6280):
    - D33 `FarmersDelight-Suite-26.4.jar` (`TooltipEvents#addTooltipToVanillaSoups`):
      Guard early `ItemTooltipEvent` access with `COMMON_CONFIG.isLoaded()` and
      `CLIENT_CONFIG.isLoaded()` to prevent `Cannot get config value before config is loaded`.
    - D34 `Quark-Suite-26.4.jar` (`ZetaModCommonProxy`):
      Fix `ClassCastException: ZFurnaceFuelBurnTime$Simple -> ForgeZFurnaceFuelBurnTime`
      (disconnects players on furnace quick-move of `naturalist:morsel`) by replacing
      the identity cast lambda in `registerWrapper` with a safe wrapper helper:
      `e instanceof ForgeZFurnaceFuelBurnTime f ? f : new ForgeZFurnaceFuelBurnTime(e)`.
    - D38 `BetterCombat-Suite-26.4.jar` (`ServerNetwork#handleAttackRequest`):
      Downgrade 5x spurious `LOGGER.error(...)` calls on `attackHand == null`
      (empty-hand / hotbar slot-switch race) to `LOGGER.debug(...)`.

  HOT-PATH PERFORMANCE & THREAD-SAFETY FIXES:
    - `tacz-neoforge-26.4-1.2.0-hotfix2.jar`:
      * `SyncedEntityData#hasSyncedDataKey`: CHM `get()` fast-path before capturing lambda.
      * `ObjectAnimationRunner#transition`: replace `stream().filter().findAny()` in nested
        channel loop with zero-alloc `oalgo$findMatchingChannel(List, ObjectAnimationChannel)`.
    - `jegn-1.8.5+neoforge26.4.jar`:
      * `AnimatedGunItem`: cache `Method`/`Field` lookups in `minecraftInstance`,
        `minecraftPlayer`, `isAttackKeyDown`, and `isFirstPersonCamera` (eliminates
        repeated `Class.forName` / `getField` / `getMethod` / `new Object[0]`); replace
        `stream().map().anyMatch()` in `hasAnyAnimation` with indexed loop.
      * `VehicleEntity`: cache `Method`/`Field` lookups in `minecraftInstance` and
        `syncClientMousePosition` (eliminates `Class.forName("...VehicleClientState")`,
        `getMethod("xpos"/"ypos"/"syncMousePosition")`, and `getField("mouseHandler")` per call).
      * `MagazineLoaderBlockEntity#serverTick`: throttle `setChanged()` on progress tick
        to `progress % 20 == 0` (still marks dirty on output move, reset, and round load).
      * `GunnerMobSpawner#hasGunAttackGoal` & `#hasTargetGoal`, `BomberGunnerHelper#hasBomberGoal`,
        `TerrorRaidManager#hasGunAttackGoal`: replace `Set.stream().anyMatch()` with loop.
    - `ntgl-26.4-3.1.8.jar`:
      * `WearableChassis#isJumping(LivingEntity)`: cache `LivingEntity.jumping` `Field` once
        instead of `Class.getDeclaredField("jumping")` + `setAccessible(true)` per call.
      * `ShootTracker#getShootTracker`: `WeakHashMap.get()` fast-path before capturing lambda.
    - `pointblank-neoforge-26.4-2.2.0.jar`:
      * `GenericThrowableProjectile#tick` & `SlowProjectile#tick`: replace 2x per-tick client
        `stream().filter().map().toList()` pipelines with zero-alloc `oalgo$filterEffects`.
      * `TimerController#getActiveHandlers`: replace 5-arg capturing-lambda `stream().filter().map().toList()`
        with indexed loop returning `List.of()` when no handlers match.
    - `Immersive-Suite-26.4.jar`:
      * `TickScheduler#shouldTick(Level, long)`: CHM `get()` fast-path before 2-arg capturing
        lambda on every BlockEntity chunk tick check.
      * `RedstoneSheep#tick`: replace `IntStream.range().allMatch()` and `stream().map().toList()`
        with zero-alloc indexed helpers.
    - `epic-knights-26.4.jar`:
      * `ArmorDecorationLayer#renderPiece`: replace per-frame `layers.stream().map(Pair::of).collect()`
        with pre-sized `ArrayList` indexed loop.
    - `LetsDo-Suite-26.4.jar`:
      * `GeneralUtil$GrowthSpeedUtil#getGrowthSpeed`: cache `MethodHandle` instead of
        allocating `new Object[3]` + `Method.invoke` on every crop growth check.
    - `Nourished-Suite-26.4.jar`:
      * `MicroHud#onRenderGuiPost`: replace per-HUD-frame `defs.stream().noneMatch(lambda)`
        with zero-alloc indexed helper `oalgo$anyLow`.
    - `Macaws-Suite-26.4.jar`:
      * `MetalFence` & `MetalFenceMiddle`: upgrade `SHAPE_CACHE` & `COLLISION_SHAPE_CACHE`
        from `HashMap` to `ConcurrentHashMap` (fixes chunk-builder race) + `get()` fast-path.
    - `Supplementaries-Suite-26.4.jar`:
      * `FiniteFluid`: upgrade `shapes` from `IdentityHashMap` to `ConcurrentHashMap`
        (fixes chunk-builder race) + `get()` fast-path eliminating 2-arg capturing lambda.
    - `Quark-Suite-26.4.jar`:
      * `ChestSearchingModule$Client#lambda$namesMatch$0`: bounded CHM (cap 256) `Pattern` cache.
      * `PigLittersModule#onPigAppear`: replace 2x `goalSelector.getAvailableGoals().stream()`
        and per-goal `new ItemStack(Items.GOLDEN_CARROT)` with single loop hoisting `ItemStack`.
    - `Balm-Suite-26.4.jar`:
      * `ChickenSinkBlockEntity#serverTick`, `FishingBarrelBlockEntity#tick`,
        `ShippingBinBlockEntity#tickSales`: throttle per-tick `setChanged()` to `% 20 == 0`.
    - `Fuzs-Suite-26.4.jar`:
      * `TooltipRenderHelper#createClientComponents(List, List, int)`: replace 2x
        `stream().map().collect()` pipelines with single pre-sized `ArrayList` loop.
    - `QoL-Bundle-26.4.jar`:
      * `IronFarmTileentity#tick`, `BreederTileentity#tickServer`, `FarmerTileentity#tickServer`,
        `TraderTileentityBase#tickServer`: throttle per-tick `setChanged()` to `% 20L == 0L`.
      * `StringFunctions#sequenceCount` (`neoforge`): bounded CHM (cap 512) `Pattern` cache.
    - `KubeJS-Suite-26.4.jar`:
      * `KubeJSErrorScreen#extractRenderState`: replace `tooltip.stream().map().toList()`
        with indexed `ArrayList` helper.
    - `Compass-Suite-26.4.jar`:
      * `StructureUtils#structureIsBlacklisted` & `BiomeUtils#biomeIsBlacklisted`: hoist
        `id.toString()` out of loop + bounded CHM (cap 256) compiled `Pattern` cache.
    - `AntiqueAtlas-Suite-26.4.jar`:
      * `MarkersData#getMarkersDataInWorld`: CHM `get()` fast-path before 2-arg capturing lambda.
    - `open-parties-and-claims-neoforge-26.4-0.34.1.jar`:
      * `WildcardResolver#resolveIdentifiers`: bounded CHM (cap 1024) compiled `Pattern` cache.

Usage:
  python -B port/tools/patch_mega_combat_26_4.py --check <mods_dir> [--skip-j25] [--asm-dir <path>]
  python -B port/tools/patch_mega_combat_26_4.py --apply <mods_dir> [--skip-j25] [--asm-dir <path>]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j25_opt_core
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

ALL_SLICE_JARS: tuple[str, ...] = (
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
    "jegn-1.8.5+neoforge26.4.jar",
    "ntgl-26.4-3.1.8.jar",
    "pointblank-neoforge-26.4-2.2.0.jar",
    "Immersive-Vehicles-26.4-24.0.0.jar",
    "Immersive-Suite-26.4.jar",
    "BetterCombat-Suite-26.4.jar",
    "epic-knights-26.4.jar",
    "armoroftheages-neoforge-26.4-1.8.0.jar",
    "FarmersDelight-Suite-26.4.jar",
    "LetsDo-Suite-26.4.jar",
    "Nourished-Suite-26.4.jar",
    "Macaws-Suite-26.4.jar",
    "FramedBlocks-12.0.0.jar",
    "Supplementaries-Suite-26.4.jar",
    "Quark-Suite-26.4.jar",
    "cluttered-26.4.jar",
    "dramaticdoors-26.4.jar",
    "Balm-Suite-26.4.jar",
    "Fuzs-Suite-26.4.jar",
    "QoL-Bundle-26.4.jar",
    "KubeJS-Suite-26.4.jar",
    "Compass-Suite-26.4.jar",
    "AntiqueAtlas-Suite-26.4.jar",
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar",
)

# (jar_name, class_entry, patch_key)
PHASE2_TARGETS: tuple[tuple[str, str, str], ...] = (
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/entity/sync/core/SyncedEntityData.class", "tacz_synced"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/api/client/animation/ObjectAnimationRunner.class", "tacz_anim"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/item/AnimatedGunItem.class", "jeg_anim_gun"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/vehicle/entity/base/VehicleEntity.class", "jeg_vehicle"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/block/entity/MagazineLoaderBlockEntity.class", "jeg_mag"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/faction/GunnerMobSpawner.class", "jeg_spawner"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/faction/BomberGunnerHelper.class", "jeg_bomber"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/entity/monster/phantom/TerrorRaidManager.class", "jeg_terror"),
    ("ntgl-26.4-3.1.8.jar", "com/nukateam/chassis_core/common/foundation/entity/WearableChassis.class", "ntgl_chassis"),
    ("ntgl-26.4-3.1.8.jar", "com/nukateam/ntgl/common/util/trackers/ShootTracker.class", "ntgl_shoot"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/entity/GenericThrowableProjectile.class", "pb_throwable"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/entity/SlowProjectile.class", "pb_slow"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/client/controller/TimerController.class", "pb_timer"),
    ("Immersive-Suite-26.4.jar", "net/conczin/immersive_optimization/TickScheduler.class", "imm_sched"),
    ("Immersive-Suite-26.4.jar", "immersive_machinery/entity/RedstoneSheep.class", "imm_sheep"),
    ("BetterCombat-Suite-26.4.jar", "net/bettercombat/network/ServerNetwork.class", "bc_net_d38"),
    ("epic-knights-26.4.jar", "com/magistuarmory/client/render/entity/layer/ArmorDecorationLayer.class", "ek_armor"),
    ("FarmersDelight-Suite-26.4.jar", "vectorwing/farmersdelight/client/event/TooltipEvents.class", "fd_tooltip_d33"),
    ("LetsDo-Suite-26.4.jar", "net/satisfy/farm_and_charm/core/util/GeneralUtil$GrowthSpeedUtil.class", "letsdo_growth"),
    ("Nourished-Suite-26.4.jar", "dev/maire/nourished/client/micro/MicroHud.class", "nour_hud"),
    ("Macaws-Suite-26.4.jar", "com/mcwfences/kikoz/objects/MetalFence.class", "mcw_fence"),
    ("Macaws-Suite-26.4.jar", "com/mcwfences/kikoz/objects/MetalFenceMiddle.class", "mcw_fence_mid"),
    ("Supplementaries-Suite-26.4.jar", "net/mehvahdjukaar/supplementaries/common/fluids/FiniteFluid.class", "supp_fluid"),
    ("Quark-Suite-26.4.jar", "org/violetmoon/zetaimplforge/mod/ZetaModCommonProxy.class", "quark_zeta_d34"),
    ("Quark-Suite-26.4.jar", "org/violetmoon/quark/content/client/module/ChestSearchingModule$Client.class", "quark_search"),
    ("Quark-Suite-26.4.jar", "org/violetmoon/quark/content/tweaks/module/PigLittersModule.class", "quark_pig"),
    ("Balm-Suite-26.4.jar", "net/blay09/mods/cookingforblockheads/block/entity/ChickenSinkBlockEntity.class", "balm_chicken"),
    ("Balm-Suite-26.4.jar", "net/blay09/mods/farmingforblockheads/block/entity/FishingBarrelBlockEntity.class", "balm_fishing"),
    ("Balm-Suite-26.4.jar", "net/blay09/mods/farmingforblockheads/block/entity/ShippingBinBlockEntity.class", "balm_shipping"),
    ("Fuzs-Suite-26.4.jar", "fuzs/puzzleslib/common/api/client/gui/v2/tooltip/TooltipRenderHelper.class", "fuzs_tooltip"),
    ("QoL-Bundle-26.4.jar", "de/maxhenkel/easyvillagers/blocks/tileentity/IronFarmTileentity.class", "qol_ev_iron"),
    ("QoL-Bundle-26.4.jar", "de/maxhenkel/easyvillagers/blocks/tileentity/BreederTileentity.class", "qol_ev_breed"),
    ("QoL-Bundle-26.4.jar", "de/maxhenkel/easyvillagers/blocks/tileentity/FarmerTileentity.class", "qol_ev_farm"),
    ("QoL-Bundle-26.4.jar", "de/maxhenkel/easyvillagers/blocks/tileentity/TraderTileentityBase.class", "qol_ev_trade"),
    ("QoL-Bundle-26.4.jar", "com/serilum/collective_common_neoforge/functions/StringFunctions.class", "qol_coll_seq"),
    ("KubeJS-Suite-26.4.jar", "dev/latvian/mods/kubejs/client/KubeJSErrorScreen.class", "kjs_err"),
    ("Compass-Suite-26.4.jar", "com/chaosthedude/explorerscompass/util/StructureUtils.class", "cmp_struct"),
    ("Compass-Suite-26.4.jar", "com/chaosthedude/naturescompass/util/BiomeUtils.class", "cmp_biome"),
    ("AntiqueAtlas-Suite-26.4.jar", "hunternif/mc/impl/atlas/marker/MarkersData.class", "aa_markers"),
    ("open-parties-and-claims-neoforge-26.4-0.34.1.jar", "xaero/pac/common/server/claims/protection/WildcardResolver.class", "opac_wild"),
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class MegaCombatPatcher {
    private static final int ASM = Opcodes.ASM9;
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String MAP = "java/util/Map";
    private static final String LIST = "java/util/List";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String ITER = "java/util/Iterator";
    private static final String PATTERN = "java/util/regex/Pattern";
    private static final String MATCHER = "java/util/regex/Matcher";

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + (desc == null ? "" : desc));
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name)) return true;
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && c.getOpcode() < 0) c = c.getNext();
        return c;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && c.getOpcode() < 0) c = c.getPrevious();
        return c;
    }

    static void ensureField(ClassNode cn, int access, String name, String desc) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(access, name, desc, null, null));
        }
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static void addBoundedPatternHelper(ClassNode cn, String fieldName, String helperName, int cap) {
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, fieldName, "L" + CHM + ";");
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, "(Ljava/lang/String;)L" + PATTERN + ";", null, null);
        InsnList il = m.instructions;
        LabelNode lHaveMap = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lDone = new LabelNode();
        // map = field; if (map == null) { map = new CHM(); field = map; }
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        il.add(new TypeInsnNode(Opcodes.NEW, CHM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "L" + CHM + ";"));
        il.add(lHaveMap);
        il.add(fNew(new Object[]{"java/lang/String", CHM}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PATTERN));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMiss);
        il.add(fNew(new Object[]{"java/lang/String", CHM, PATTERN}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PATTERN, "compile", "(Ljava/lang/String;)L" + PATTERN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, cap));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lDone);
        il.add(fNew(new Object[]{"java/lang/String", CHM, PATTERN}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
    }

    static byte[] writeAndVerify(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode chk = new ClassNode(ASM);
        new ClassReader(out).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier FAILED " + chk.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // Helper: replace `new HashMap()` / `Maps.newIdentityHashMap()` assigned to a field with `new ConcurrentHashMap()`
    static boolean upgradeFieldToCHM(MethodNode mn, String owner, String fieldName, boolean isStatic) {
        boolean changed = false;
        int putOp = isStatic ? Opcodes.PUTSTATIC : Opcodes.PUTFIELD;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == putOp && f.owner.equals(owner) && f.name.equals(fieldName)) {
                AbstractInsnNode p1 = prevReal(f);
                if (p1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.name.equals("<init>") && mi.desc.equals("()V") && mi.owner.equals("java/util/HashMap")) {
                    AbstractInsnNode p2 = prevReal(p1);
                    AbstractInsnNode p3 = prevReal(p2);
                    if (p2 != null && p2.getOpcode() == Opcodes.DUP && p3 instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("java/util/HashMap")) {
                        t.desc = CHM;
                        mi.owner = CHM;
                        changed = true;
                    }
                } else if (p1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("com/google/common/collect/Maps") && mi.name.equals("newIdentityHashMap")) {
                    InsnList repl = new InsnList();
                    repl.add(new TypeInsnNode(Opcodes.NEW, CHM));
                    repl.add(new InsnNode(Opcodes.DUP));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
                    mn.instructions.insertBefore(mi, repl);
                    mn.instructions.remove(mi);
                    changed = true;
                }
            }
        }
        return changed;
    }

    // Helper: rewrite `GoalSelector.getAvailableGoals().stream().anyMatch(...)` into iterator loop
    static boolean patchGoalAnyMatch(ClassNode cn, MethodNode mn, String targetGoalInternal) {
        if (!hasCall(mn, "java/util/Set", "stream", "()Ljava/util/stream/Stream;")) return false;
        boolean usesTargetSelector = hasCall(mn, "net/minecraft/world/entity/ai/goal/GoalSelector", "getAvailableGoals", "()Ljava/util/Set;");
        if (!usesTargetSelector) return false;
        boolean isGoalSelectorArg = mn.desc.equals("(Lnet/minecraft/world/entity/ai/goal/GoalSelector;)Z");
        boolean isTargetSel = mn.name.contains("Target");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        String gsCls = "net/minecraft/world/entity/ai/goal/GoalSelector";
        String wgCls = "net/minecraft/world/entity/ai/goal/WrappedGoal";
        if (isGoalSelectorArg) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        } else {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/PathfinderMob",
                    isTargetSel ? "targetSelector" : "goalSelector", "L" + gsCls + ";"));
        }
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gsCls, "getAvailableGoals", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        LabelNode lLoop = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        Object[] locals = new Object[]{isGoalSelectorArg ? gsCls : "net/minecraft/world/entity/PathfinderMob", ITER};
        il.add(lLoop);
        il.add(fNew(locals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, wgCls));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, wgCls, "getGoal", "()Lnet/minecraft/world/entity/ai/goal/Goal;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, targetGoalInternal));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lRetFalse);
        il.add(fNew(locals, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 1. tacz: SyncedEntityData#hasSyncedDataKey
    // ------------------------------------------------------------------
    static boolean patchTaczSynced(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "hasSyncedDataKey", "(Lnet/minecraft/world/entity/Entity;)Z");
        if (!hasCall(mn, MAP, "computeIfAbsent", null)) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lHit = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getClassNameCapabilityCache", "(Z)L" + MAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$hasSyncedDataKey$0", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Boolean;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lHit);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/Entity", "java/lang/Class", MAP, "java/lang/String", "java/lang/Boolean"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 2. tacz: ObjectAnimationRunner#transition (replace stream().filter().findAny())
    // ------------------------------------------------------------------
    static boolean patchTaczAnim(ClassNode cn) {
        if (hasMethod(cn, "oalgo$findMatchingChannel")) return false;
        MethodNode mn = reqMethod(cn, "transition", "(Lcom/tacz/guns/api/client/animation/ObjectAnimationRunner;J)V");
        String chan = "com/tacz/guns/api/client/animation/ObjectAnimationChannel";
        String chanType = chan + "$ChannelType";
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(mi);          // aload targetChan
                AbstractInsnNode i2 = nextReal(i1);          // invokedynamic test
                AbstractInsnNode i3 = nextReal(i2);          // stream.filter
                AbstractInsnNode i4 = nextReal(i3);          // stream.findAny
                if (i1 instanceof VarInsnNode && i2 instanceof InvokeDynamicInsnNode
                        && i3 instanceof MethodInsnNode m3 && m3.name.equals("filter")
                        && i4 instanceof MethodInsnNode m4 && m4.name.equals("findAny")) {
                    mn.instructions.remove(i2);
                    mn.instructions.remove(i3);
                    mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                    mn.instructions.set(i4, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findMatchingChannel",
                            "(L" + LIST + ";L" + chan + ";)Ljava/util/Optional;", false));
                    replaced++;
                    next = i4.getNext();
                }
            }
            n = next;
        }
        if (replaced == 0) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$findMatchingChannel", "(L" + LIST + ";L" + chan + ";)Ljava/util/Optional;", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lInc = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, chan, "type", "L" + chanType + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(fNew(new Object[]{LIST, chan, chanType, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, chan));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, chan, "type", "L" + chanType + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chanType, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lInc);
        il.add(fNew(new Object[]{LIST, chan, chanType, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEmpty);
        il.add(fNew(new Object[]{LIST, chan, chanType, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // ------------------------------------------------------------------
    // 3. jegn: AnimatedGunItem (cache 4 reflection helpers + hasAnyAnimation loop)
    // ------------------------------------------------------------------
    static void emitCachedGetMethod(InsnList il, String owner, String cacheField, String targetExprType,
                                    boolean loadFromObj, int objLocal, String methodName, LabelNode lCached) {
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, cacheField, "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCached));
        if (loadFromObj) {
            il.add(new VarInsnNode(Opcodes.ALOAD, objLocal));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        } else {
            il.add(new LdcInsnNode(targetExprType));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        }
        il.add(new LdcInsnNode(methodName));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, cacheField, "Ljava/lang/reflect/Method;"));
    }

    static boolean patchJegAnimGun(ClassNode cn) {
        if (hasField(cn, "$oalgo$mcGetInst")) return false;
        int acc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        ensureField(cn, acc, "$oalgo$mcGetInst", "Ljava/lang/reflect/Method;");
        ensureField(cn, acc, "$oalgo$mcPlayer", "Ljava/lang/reflect/Field;");
        ensureField(cn, acc, "$oalgo$mcOptions", "Ljava/lang/reflect/Field;");
        ensureField(cn, acc, "$oalgo$optKeyAttack", "Ljava/lang/reflect/Field;");
        ensureField(cn, acc, "$oalgo$keyIsDown", "Ljava/lang/reflect/Method;");
        ensureField(cn, acc, "$oalgo$optGetCamType", "Ljava/lang/reflect/Method;");
        ensureField(cn, acc, "$oalgo$camIsFP", "Ljava/lang/reflect/Method;");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;");
        // Init $oalgo$EMPTY_ARGS lazily via null-check? Safer: use static helper or existing <clinit>.
        MethodNode cl = null;
        for (MethodNode m : cn.methods) if ("<clinit>".equals(m.name)) { cl = m; break; }
        if (cl != null) {
            InsnList ci = new InsnList();
            ci.add(new InsnNode(Opcodes.ICONST_0));
            ci.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            cl.instructions.insert(ci);
        }

        // a. minecraftInstance()
        MethodNode mInst = reqMethod(cn, "minecraftInstance", "()Ljava/lang/Object;");
        mInst.instructions.clear();
        mInst.tryCatchBlocks.clear();
        mInst.localVariables = null;
        {
            LabelNode lStart = new LabelNode();
            LabelNode lCached = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList il = mInst.instructions;
            il.add(lStart);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$mcGetInst", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCached));
            il.add(new LdcInsnNode("net.minecraft.client.Minecraft"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("getInstance"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$mcGetInst", "Ljava/lang/reflect/Method;"));
            il.add(lCached);
            il.add(fNew(new Object[]{"java/lang/reflect/Method"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(lEnd);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lCatch);
            il.add(fNew(new Object[]{}, new Object[]{"java/lang/ReflectiveOperationException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            mInst.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/ReflectiveOperationException"));
        }

        // b. minecraftPlayer(Object)
        MethodNode mPlayer = reqMethod(cn, "minecraftPlayer", "(Ljava/lang/Object;)Ljava/lang/Object;");
        mPlayer.instructions.clear();
        mPlayer.tryCatchBlocks.clear();
        mPlayer.localVariables = null;
        {
            LabelNode lOk = new LabelNode();
            LabelNode lStart = new LabelNode();
            LabelNode lCached = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList il = mPlayer.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lOk);
            il.add(fNew(new Object[]{"java/lang/Object"}, new Object[]{}));
            il.add(lStart);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$mcPlayer", "Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCached));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("player"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$mcPlayer", "Ljava/lang/reflect/Field;"));
            il.add(lCached);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(lEnd);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lCatch);
            il.add(fNew(new Object[]{"java/lang/Object"}, new Object[]{"java/lang/ReflectiveOperationException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            mPlayer.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/ReflectiveOperationException"));
        }

        // c. isAttackKeyDown(Object)
        MethodNode mAtk = reqMethod(cn, "isAttackKeyDown", "(Ljava/lang/Object;)Z");
        mAtk.instructions.clear();
        mAtk.tryCatchBlocks.clear();
        mAtk.localVariables = null;
        {
            LabelNode lS = new LabelNode(), lOpt = new LabelNode(), lKey = new LabelNode(), lM = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
            InsnList il = mAtk.instructions;
            il.add(lS);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$mcOptions", "Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOpt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("options"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$mcOptions", "Ljava/lang/reflect/Field;"));
            il.add(lOpt);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$optKeyAttack", "Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lKey));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("keyAttack"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$optKeyAttack", "Ljava/lang/reflect/Field;"));
            il.add(lKey);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field", "java/lang/Object"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$keyIsDown", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lM));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("isDown"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$keyIsDown", "Ljava/lang/reflect/Method;"));
            il.add(lM);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field", "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(lE);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lC);
            il.add(fNew(new Object[]{"java/lang/Object"}, new Object[]{"java/lang/ReflectiveOperationException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            mAtk.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/ReflectiveOperationException"));
        }

        // d. isFirstPersonCamera(Object)
        MethodNode mFP = reqMethod(cn, "isFirstPersonCamera", "(Ljava/lang/Object;)Z");
        mFP.instructions.clear();
        mFP.tryCatchBlocks.clear();
        mFP.localVariables = null;
        {
            LabelNode lS = new LabelNode(), lOpt = new LabelNode(), lCam = new LabelNode(), lM = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
            InsnList il = mFP.instructions;
            il.add(lS);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$mcOptions", "Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOpt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("options"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$mcOptions", "Ljava/lang/reflect/Field;"));
            il.add(lOpt);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$optGetCamType", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCam));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("getCameraType"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$optGetCamType", "Ljava/lang/reflect/Method;"));
            il.add(lCam);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field", "java/lang/Object", "java/lang/reflect/Method"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$camIsFP", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lM));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("isFirstPerson"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$camIsFP", "Ljava/lang/reflect/Method;"));
            il.add(lM);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Field", "java/lang/Object", "java/lang/reflect/Method", "java/lang/Object"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(lE);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lC);
            il.add(fNew(new Object[]{"java/lang/Object"}, new Object[]{"java/lang/ReflectiveOperationException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            mFP.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/ReflectiveOperationException"));
        }

        // e. hasAnyAnimation(RawAnimation, String...) -> indexed loop
        MethodNode mHas = reqMethod(cn, "hasAnyAnimation", "(Lcom/geckolib/animation/RawAnimation;[Ljava/lang/String;)Z");
        mHas.instructions.clear();
        mHas.tryCatchBlocks.clear();
        mHas.localVariables = null;
        {
            LabelNode lOk = new LabelNode(), lOuter = new LabelNode(), lInner = new LabelNode(), lNextO = new LabelNode(), lNextI = new LabelNode(), lFalse = new LabelNode();
            InsnList il = mHas.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lOk);
            il.add(fNew(new Object[]{"com/geckolib/animation/RawAnimation", "[Ljava/lang/String;"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/RawAnimation", "getAnimationStages", "()L" + LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(lOuter);
            il.add(fNew(new Object[]{"com/geckolib/animation/RawAnimation", "[Ljava/lang/String;", LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/animation/RawAnimation$Stage"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/RawAnimation$Stage", "animationName", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(lInner);
            il.add(fNew(new Object[]{"com/geckolib/animation/RawAnimation", "[Ljava/lang/String;", LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextO));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNextI));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNextI);
            il.add(fNew(new Object[]{"com/geckolib/animation/RawAnimation", "[Ljava/lang/String;", LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));
            il.add(lNextO);
            il.add(fNew(new Object[]{"com/geckolib/animation/RawAnimation", "[Ljava/lang/String;", LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
            il.add(lFalse);
            il.add(fNew(new Object[]{"com/geckolib/animation/RawAnimation", "[Ljava/lang/String;", LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        return true;
    }

    // ------------------------------------------------------------------
    // 4. jegn: VehicleEntity (cache minecraftInstance + syncClientMousePosition)
    // ------------------------------------------------------------------
    static boolean patchJegVehicle(ClassNode cn) {
        if (hasField(cn, "$oalgo$vMcGetInst")) return false;
        int acc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        ensureField(cn, acc, "$oalgo$vMcGetInst", "Ljava/lang/reflect/Method;");
        ensureField(cn, acc, "$oalgo$vXpos", "Ljava/lang/reflect/Method;");
        ensureField(cn, acc, "$oalgo$vYpos", "Ljava/lang/reflect/Method;");
        ensureField(cn, acc, "$oalgo$vSyncMouse", "Ljava/lang/reflect/Method;");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;");
        MethodNode cl = null;
        for (MethodNode m : cn.methods) if ("<clinit>".equals(m.name)) { cl = m; break; }
        if (cl != null) {
            InsnList ci = new InsnList();
            ci.add(new InsnNode(Opcodes.ICONST_0));
            ci.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            cl.instructions.insert(ci);
        }

        MethodNode mInst = reqMethod(cn, "minecraftInstance", "()Ljava/lang/Object;");
        mInst.instructions.clear();
        mInst.tryCatchBlocks.clear();
        mInst.localVariables = null;
        {
            LabelNode lS = new LabelNode(), lCached = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
            InsnList il = mInst.instructions;
            il.add(lS);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$vMcGetInst", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCached));
            il.add(new LdcInsnNode("net.minecraft.client.Minecraft"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("getInstance"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$vMcGetInst", "Ljava/lang/reflect/Method;"));
            il.add(lCached);
            il.add(fNew(new Object[]{"java/lang/reflect/Method"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(lE);
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lC);
            il.add(fNew(new Object[]{}, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            mInst.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/ReflectiveOperationException"));
            mInst.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/LinkageError"));
            mInst.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/RuntimeException"));
        }

        MethodNode mSync = reqMethod(cn, "syncClientMousePosition", "()V");
        mSync.instructions.clear();
        mSync.tryCatchBlocks.clear();
        mSync.localVariables = null;
        {
            LabelNode lOk = new LabelNode(), lS = new LabelNode(), lX = new LabelNode(), lY = new LabelNode(), lSM = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
            InsnList il = mSync.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "minecraftInstance", "()Ljava/lang/Object;", false));
            il.add(new LdcInsnNode("mouseHandler"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "readField", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lOk);
            il.add(fNew(new Object[]{"java/lang/Object"}, new Object[]{}));
            il.add(lS);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$vXpos", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lX));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("xpos"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$vXpos", "Ljava/lang/reflect/Method;"));
            il.add(lX);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Method"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "doubleValue", "()D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 2));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$vYpos", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lY));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("ypos"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$vYpos", "Ljava/lang/reflect/Method;"));
            il.add(lY);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Method", Opcodes.DOUBLE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "doubleValue", "()D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 4));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$vSyncMouse", "Ljava/lang/reflect/Method;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSM));
            il.add(new LdcInsnNode("ttv.migami.jeg.vehicle.client.VehicleClientState"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("syncMousePosition"));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Double", "TYPE", "Ljava/lang/Class;"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Double", "TYPE", "Ljava/lang/Class;"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$vSyncMouse", "Ljava/lang/reflect/Method;"));
            il.add(lSM);
            il.add(fNew(new Object[]{"java/lang/Object", "java/lang/reflect/Method", Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.DLOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lE);
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lC);
            il.add(fNew(new Object[]{"java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            mSync.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/ReflectiveOperationException"));
            mSync.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/LinkageError"));
            mSync.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/RuntimeException"));
        }
        return true;
    }

    // ------------------------------------------------------------------
    // 5. jegn: MagazineLoaderBlockEntity#serverTick throttle setChanged
    // ------------------------------------------------------------------
    static boolean patchJegMagLoader(ClassNode cn) {
        return replaceSetChangedByIntField(cn, "serverTick", null, "progress", new int[]{2}, 3, "$oalgo$maybeDirtyProgress");
    }

    // ------------------------------------------------------------------
    // 6. ntgl: WearableChassis#isJumping (cache LivingEntity.jumping Field)
    // ------------------------------------------------------------------
    static boolean patchNtglChassis(ClassNode cn) {
        if (hasField(cn, "$oalgo$jumpingField")) return false;
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "$oalgo$jumpingField", "Ljava/lang/reflect/Field;");
        MethodNode mn = reqMethod(cn, "isJumping", "(Lnet/minecraft/world/entity/LivingEntity;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lS = new LabelNode(), lCached = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
        InsnList il = mn.instructions;
        il.add(lS);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$jumpingField", "Ljava/lang/reflect/Field;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCached));
        il.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/LivingEntity")));
        il.add(new LdcInsnNode("jumping"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$jumpingField", "Ljava/lang/reflect/Field;"));
        il.add(lCached);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity", "java/lang/reflect/Field"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "getBoolean", "(Ljava/lang/Object;)Z", false));
        il.add(lE);
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lC);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity"}, new Object[]{"java/lang/Exception"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/Exception"));
        return true;
    }

    // ------------------------------------------------------------------
    // 7. ntgl: ShootTracker#getShootTracker (WeakHashMap.get fast-path)
    // ------------------------------------------------------------------
    static boolean patchNtglShoot(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getShootTracker",
                "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/InteractionHand;)Lcom/nukateam/ntgl/common/util/trackers/ShootTracker;");
        if (!hasCall(mn, MAP, "computeIfAbsent", null)) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lHit = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Pair", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Pair;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SHOOT_TRACKER_MAP", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new TypeInsnNode(Opcodes.NEW, cn.name));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(Lnet/minecraft/world/InteractionHand;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SHOOT_TRACKER_MAP", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lHit);
        il.add(fNew(new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/InteractionHand", "org/apache/commons/lang3/tuple/Pair", cn.name}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 8. pointblank: GenericThrowableProjectile & SlowProjectile tick() stream->loop
    // ------------------------------------------------------------------
    static boolean patchPbProjectileEffects(ClassNode cn) {
        if (hasMethod(cn, "oalgo$filterEffects")) return false;
        MethodNode mn = reqMethod(cn, "tick", "()V");
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(mi);       // aload 0
                AbstractInsnNode i2 = nextReal(i1);       // indy test
                AbstractInsnNode i3 = nextReal(i2);       // filter
                AbstractInsnNode i4 = nextReal(i3);       // indy apply
                AbstractInsnNode i5 = nextReal(i4);       // map
                AbstractInsnNode i6 = nextReal(i5);       // toList
                if (i1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                        && i2 instanceof InvokeDynamicInsnNode
                        && i3 instanceof MethodInsnNode m3 && m3.name.equals("filter")
                        && i4 instanceof InvokeDynamicInsnNode
                        && i5 instanceof MethodInsnNode m5 && m5.name.equals("map")
                        && i6 instanceof MethodInsnNode m6 && m6.name.equals("toList")) {
                    mn.instructions.remove(i2);
                    mn.instructions.remove(i3);
                    mn.instructions.remove(i4);
                    mn.instructions.remove(i5);
                    mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                    mn.instructions.set(i6, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterEffects",
                            "(L" + LIST + ";L" + cn.name + ";)L" + LIST + ";", false));
                    replaced++;
                    next = i6.getNext();
                }
            }
            n = next;
        }
        if (replaced == 0) return false;
        String effInfo = "com/vicmatskiv/pointblank/entity/ProjectileLike$EffectInfo";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$filterEffects", "(L" + LIST + ";L" + cn.name + ";)L" + LIST + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lSkip = new LabelNode(), lHaveList = new LabelNode(), lDone = new LabelNode(), lRetEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lLoop);
        il.add(fNew(new Object[]{LIST, cn.name, Opcodes.INTEGER, Opcodes.INTEGER, LIST}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, effInfo));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, effInfo, "predicate", "()Ljava/util/function/Predicate;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveList));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lHaveList);
        il.add(fNew(new Object[]{LIST, cn.name, Opcodes.INTEGER, Opcodes.INTEGER, LIST, effInfo}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, effInfo, "effect", "()Lcom/vicmatskiv/pointblank/client/effect/Effect;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lSkip);
        il.add(fNew(new Object[]{LIST, cn.name, Opcodes.INTEGER, Opcodes.INTEGER, LIST, effInfo}, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(new Object[]{LIST, cn.name, Opcodes.INTEGER, Opcodes.INTEGER, LIST}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetEmpty);
        il.add(fNew(new Object[]{LIST, cn.name, Opcodes.INTEGER, Opcodes.INTEGER, LIST}, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // ------------------------------------------------------------------
    // 9. pointblank: TimerController#getActiveHandlers (zero-alloc loop)
    // ------------------------------------------------------------------
    static boolean patchPbTimer(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getActiveHandlers",
                "(Lnet/minecraft/world/entity/player/Player;Lcom/vicmatskiv/pointblank/client/GunClientState;Lnet/minecraft/world/item/ItemStack;)L" + LIST + ";");
        if (!hasCall(mn, LIST, "stream", "()Ljava/util/stream/Stream;")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String entry = cn.name + "$ScheduleEntry";
        String state = "com/vicmatskiv/pointblank/client/GunClientState";
        String ctx = "com/vicmatskiv/pointblank/feature/ConditionContext";
        String phase = "com/vicmatskiv/pointblank/item/GunItem$ReloadPhase";
        String handler = "com/vicmatskiv/pointblank/client/controller/AbstractProceduralAnimationController";
        String disp = "net/minecraft/world/item/ItemDisplayContext";
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lHave = new LabelNode(), lDone = new LabelNode(), lEmpty = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "startTime", "J"));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new VarInsnNode(Opcodes.LSTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/vicmatskiv/pointblank/item/GunItem", "getOperableFirstPersonDisplayContext", "(Lnet/minecraft/world/entity/player/Player;)L" + disp + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, state, "getReloadPhase", "()L" + phase + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "eventHandlers", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        Object[] loopLocs = new Object[]{cn.name, "net/minecraft/world/entity/player/Player", state, "net/minecraft/world/item/ItemStack", Opcodes.LONG, disp, phase, LIST, Opcodes.INTEGER, Opcodes.INTEGER, LIST};
        il.add(lLoop);
        il.add(fNew(loopLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, entry));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, entry, "reloadPhase", "L" + phase + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, entry, "time", "J"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGT, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, entry, "handler", "L" + handler + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, handler, "isDone", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, entry, "condition", "Ljava/util/function/Predicate;"));
        il.add(new TypeInsnNode(Opcodes.NEW, ctx));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ctx, "<init>", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;L" + state + ";L" + disp + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(lHave);
        Object[] innerLocs = new Object[]{cn.name, "net/minecraft/world/entity/player/Player", state, "net/minecraft/world/item/ItemStack", Opcodes.LONG, disp, phase, LIST, Opcodes.INTEGER, Opcodes.INTEGER, LIST, entry};
        il.add(fNew(innerLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, entry, "handler", "L" + handler + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNext);
        il.add(fNew(innerLocs, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(loopLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEmpty);
        il.add(fNew(loopLocs, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 10. Immersive-Suite: TickScheduler#shouldTick(Level, long) CHM get fast-path
    // ------------------------------------------------------------------
    static boolean patchImmSched(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "shouldTick", "(Lnet/minecraft/world/level/Level;J)Z");
        if (!hasCall(mn, MAP, "computeIfAbsent", null)) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String ld = cn.name + "$LevelData";
        InsnList il = mn.instructions;
        LabelNode lEnabled = new LabelNode(), lHasLd = new LabelNode(), lCheckMap = new LabelNode(), lHit = new LabelNode(), lTrue = new LabelNode(), lFalse = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/conczin/immersive_optimization/config/Config", "getInstance", "()Lnet/conczin/immersive_optimization/config/Config;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/conczin/immersive_optimization/config/Config", "enableBlockEntities", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnabled));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lEnabled);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.LONG}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getLevelData", "(Lnet/minecraft/world/level/Level;)L" + ld + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLd));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lHasLd);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.LONG, ld}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ld, "forcedChunks", "Lit/unimi/dsi/fastutil/longs/LongSet;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongSet", "contains", "(J)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMap));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCheckMap);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.LONG, ld}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ld, "blockEntityPriorities", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBlockEntityPriority", "(Lnet/minecraft/world/level/Level;J)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lHit);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.LONG, ld, MAP, "java/lang/Long", "java/lang/Integer"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LREM));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(lTrue);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.LONG, ld, MAP, "java/lang/Long", "java/lang/Integer", Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.LONG, ld, MAP, "java/lang/Long", "java/lang/Integer", Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 11. Immersive-Suite: RedstoneSheep#tick (replace IntStream + stream().map().toList())
    // ------------------------------------------------------------------
    static boolean patchImmSheep(ClassNode cn) {
        if (hasMethod(cn, "oalgo$invMatches")) return false;
        MethodNode mn = reqMethod(cn, "tick", "()V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/IntStream") && mi.name.equals("range")) {
                AbstractInsnNode i1 = nextReal(mi);      // aload 0
                AbstractInsnNode i2 = nextReal(i1);      // aload 5
                AbstractInsnNode i3 = nextReal(i2);      // indy
                AbstractInsnNode i4 = nextReal(i3);      // allMatch
                if (i1 instanceof VarInsnNode && i2 instanceof VarInsnNode && i3 instanceof InvokeDynamicInsnNode
                        && i4 instanceof MethodInsnNode m4 && m4.name.equals("allMatch")) {
                    // Find `iconst_0; aload 5; List.size` right before `IntStream.range`
                    AbstractInsnNode pSize = prevReal(mi);
                    AbstractInsnNode pLoad = prevReal(pSize);
                    AbstractInsnNode pZero = prevReal(pLoad);
                    if (pZero != null && pZero.getOpcode() == Opcodes.ICONST_0 && pLoad instanceof VarInsnNode && pSize instanceof MethodInsnNode) {
                        mn.instructions.remove(pZero);
                        mn.instructions.remove(pSize);
                        mn.instructions.remove(i3);
                        mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                        mn.instructions.set(i4, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$invMatches",
                                "(L" + LIST + ";L" + cn.name + ";L" + LIST + ";)Z", false));
                        changed = true;
                        next = i4.getNext();
                        continue;
                    }
                }
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(mi); // indy ItemStack::copy
                AbstractInsnNode i2 = nextReal(i1); // map
                AbstractInsnNode i3 = nextReal(i2); // toList
                if (i1 instanceof InvokeDynamicInsnNode && i2 instanceof MethodInsnNode m2 && m2.name.equals("map")
                        && i3 instanceof MethodInsnNode m3 && m3.name.equals("toList")) {
                    mn.instructions.remove(i1);
                    mn.instructions.remove(i2);
                    mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                    mn.instructions.set(i3, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$copyStacks",
                            "(L" + LIST + ";)L" + LIST + ";", false));
                    changed = true;
                    next = i3.getNext();
                    continue;
                }
            }
            n = next;
        }
        if (!changed) return false;
        // oalgo$invMatches(List a, RedstoneSheep self, List b) -> checks a[i] matches self.reloadingInventory[i]
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$invMatches", "(L" + LIST + ";L" + cn.name + ";L" + LIST + ";)Z", null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode(), lOk = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "reloadingInventory", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(lLoop);
            il.add(fNew(new Object[]{LIST, cn.name, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack", "matches",
                    "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
            LabelNode lCont = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNE, lCont));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCont);
            il.add(fNew(new Object[]{LIST, cn.name, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lOk);
            il.add(fNew(new Object[]{LIST, cn.name, LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        // oalgo$copyStacks(List) -> pre-sized ArrayList of stack.copy()
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$copyStacks", "(L" + LIST + ";)L" + LIST + ";", null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lLoop);
            il.add(fNew(new Object[]{LIST, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fNew(new Object[]{LIST, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        return true;
    }

    // ------------------------------------------------------------------
    // 12. BetterCombat D38: downgrade spurious attackHand==null LOGGER.error -> debug
    // ------------------------------------------------------------------
    static boolean patchBcNetD38(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "handleAttackRequest", null);
        boolean found = false;
        boolean insideNullBranch = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("No current attack hand")) {
                insideNullBranch = true;
            }
            if (insideNullBranch && n instanceof MethodInsnNode mi && mi.owner.equals("org/slf4j/Logger") && mi.name.equals("error")) {
                mi.name = "debug";
                found = true;
            }
            if (insideNullBranch && n.getOpcode() == Opcodes.RETURN) {
                break;
            }
        }
        return found;
    }

    // ------------------------------------------------------------------
    // 13. epic-knights: ArmorDecorationLayer#renderPiece stream->loop
    // ------------------------------------------------------------------
    static boolean patchEkArmor(ClassNode cn) {
        if (hasMethod(cn, "oalgo$layerPairs")) return false;
        MethodNode mn = reqMethod(cn, "renderPiece", null);
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(mi); // indy
                AbstractInsnNode i2 = nextReal(i1); // map
                AbstractInsnNode i3 = nextReal(i2); // Collectors.toList
                AbstractInsnNode i4 = nextReal(i3); // collect
                AbstractInsnNode i5 = nextReal(i4); // checkcast List
                if (i1 instanceof InvokeDynamicInsnNode && i2 instanceof MethodInsnNode m2 && m2.name.equals("map")
                        && i3 instanceof MethodInsnNode m3 && m3.name.equals("toList")
                        && i4 instanceof MethodInsnNode m4 && m4.name.equals("collect")
                        && i5 instanceof TypeInsnNode t5 && t5.desc.equals(LIST)) {
                    mn.instructions.remove(i1);
                    mn.instructions.remove(i2);
                    mn.instructions.remove(i3);
                    mn.instructions.remove(i5);
                    mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                    mn.instructions.set(i4, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$layerPairs",
                            "(L" + LIST + ";)L" + LIST + ";", false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) return false;
        String layer = "net/minecraft/world/level/block/entity/BannerPatternLayers$Layer";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$layerPairs", "(L" + LIST + ";)L" + LIST + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(fNew(new Object[]{LIST, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, layer));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, layer, "pattern", "()Lnet/minecraft/core/Holder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, layer, "color", "()Lnet/minecraft/world/item/DyeColor;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(new Object[]{LIST, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // ------------------------------------------------------------------
    // 14. FarmersDelight D33: guard TooltipEvents#addTooltipToVanillaSoups
    // ------------------------------------------------------------------
    static boolean patchFdTooltipD33(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "addTooltipToVanillaSoups", "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        if (hasCall(mn, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z")) return false;
        String cfg = "vectorwing/farmersdelight/common/Configuration";
        String spec = "Lnet/neoforged/neoforge/common/ModConfigSpec;";
        LabelNode lRet = new LabelNode(), lGo = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cfg, "COMMON_CONFIG", spec));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cfg, "COMMON_CONFIG", spec));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cfg, "CLIENT_CONFIG", spec));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cfg, "CLIENT_CONFIG", spec));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lGo));
        g.add(lRet);
        g.add(fNew(new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"}, new Object[]{}));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lGo);
        g.add(fNew(new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"}, new Object[]{}));
        mn.instructions.insert(g);
        return true;
    }

    // ------------------------------------------------------------------
    // 15. LetsDo: GeneralUtil$GrowthSpeedUtil#getGrowthSpeed (MethodHandle cache)
    // ------------------------------------------------------------------
    static boolean patchLetsDoGrowth(ClassNode cn) {
        if (hasField(cn, "$oalgo$gsHandle")) return false;
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "$oalgo$gsHandle", "Ljava/lang/invoke/MethodHandle;");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "$oalgo$gsIsBlockState", "Z");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "$oalgo$gsMhInit", "Z");
        MethodNode mn = reqMethod(cn, "getGrowthSpeed",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)F");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String sl = "net/minecraft/server/level/ServerLevel";
        String bp = "net/minecraft/core/BlockPos";
        String mh = "java/lang/invoke/MethodHandle";
        LabelNode lInited = new LabelNode(), lChkBlock = new LabelNode(), lResolved = new LabelNode(),
                  lNoHandle = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(),
                  lUseBlock = new LabelNode(), lCatch = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "init", "()V", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$gsMhInit", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lInited));
        // Resolve MethodHandle once via lookup().unreflect(...)
        LabelNode lUnrefS = new LabelNode(), lUnrefE = new LabelNode(), lUnrefC = new LabelNode();
        il.add(lUnrefS);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockStateMethod", "Ljava/lang/reflect/Method;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lChkBlock));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockStateMethod", "Ljava/lang/reflect/Method;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)L" + mh + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$gsHandle", "L" + mh + ";"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$gsIsBlockState", "Z"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lResolved));
        il.add(lChkBlock);
        il.add(fNew(new Object[]{bs, sl, bp}, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockMethod", "Ljava/lang/reflect/Method;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lResolved));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockMethod", "Ljava/lang/reflect/Method;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)L" + mh + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$gsHandle", "L" + mh + ";"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$gsIsBlockState", "Z"));
        il.add(lResolved);
        il.add(fNew(new Object[]{bs, sl, bp}, new Object[]{}));
        il.add(lUnrefE);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$gsMhInit", "Z"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lInited));
        il.add(lUnrefC);
        il.add(fNew(new Object[]{bs, sl, bp}, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$oalgo$gsMhInit", "Z"));
        il.add(lInited);
        il.add(fNew(new Object[]{bs, sl, bp}, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$gsHandle", "L" + mh + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoHandle));
        il.add(lTryS);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$oalgo$gsIsBlockState", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUseBlock));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mh, "invoke", "(L" + bs + ";L" + sl + ";L" + bp + ";)F", false));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lUseBlock);
        il.add(fNew(new Object[]{bs, sl, bp, mh}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mh, "invoke", "(Lnet/minecraft/world/level/block/Block;L" + sl + ";L" + bp + ";)F", false));
        il.add(lTryE);
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lCatch);
        il.add(fNew(new Object[]{bs, sl, bp, mh}, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Unable to invoke CropBlock.getGrowthSpeed"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(lNoHandle);
        il.add(fNew(new Object[]{bs, sl, bp, mh}, new Object[]{}));
        // Fallback to original Method.invoke if unreflect ever failed (never silently return 1.0f)
        LabelNode lFbBlock = new LabelNode(), lFbEnd = new LabelNode(), lFbTryS = new LabelNode(), lFbCatch = new LabelNode();
        il.add(lFbTryS);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockStateMethod", "Ljava/lang/reflect/Method;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFbBlock));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockStateMethod", "Ljava/lang/reflect/Method;"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lFbBlock);
        il.add(fNew(new Object[]{bs, sl, bp, mh}, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockMethod", "Ljava/lang/reflect/Method;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFbEnd));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "blockMethod", "Ljava/lang/reflect/Method;"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lFbEnd);
        il.add(fNew(new Object[]{bs, sl, bp, mh}, new Object[]{}));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(lFbCatch);
        il.add(fNew(new Object[]{bs, sl, bp, mh}, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Unable to invoke CropBlock.getGrowthSpeed"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lUnrefS, lUnrefE, lUnrefC, "java/lang/IllegalAccessException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lFbTryS, lFbEnd, lFbCatch, "java/lang/Exception"));
        return true;
    }

    // ------------------------------------------------------------------
    // 16. Nourished: MicroHud#onRenderGuiPost (noneMatch -> indexed loop)
    // ------------------------------------------------------------------
    static boolean patchNourHud(ClassNode cn) {
        if (hasMethod(cn, "oalgo$noneLow")) return false;
        MethodNode mn = reqMethod(cn, "onRenderGuiPost", null);
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(mi); // aload 5
                AbstractInsnNode i2 = nextReal(i1); // indy
                AbstractInsnNode i3 = nextReal(i2); // noneMatch
                if (i1 instanceof VarInsnNode && i2 instanceof InvokeDynamicInsnNode
                        && i3 instanceof MethodInsnNode m3 && m3.name.equals("noneMatch")) {
                    mn.instructions.remove(i2);
                    mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                    mn.instructions.set(i3, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$noneLow",
                            "(L" + LIST + ";L" + MAP + ";)Z", false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) return false;
        String def = "dev/maire/nourished/core/micro/MicroDef";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$noneLow", "(L" + LIST + ";L" + MAP + ";)Z", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lRetTrue = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(fNew(new Object[]{LIST, MAP, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, def));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, def, "key", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        LabelNode lHave = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        il.add(new InsnNode(Opcodes.FCONST_0));
        LabelNode lCmp = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.GOTO, lCmp));
        il.add(lHave);
        il.add(fNew(new Object[]{LIST, MAP, Opcodes.INTEGER, Opcodes.INTEGER, def, "java/lang/Float"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(lCmp);
        il.add(fNew(new Object[]{LIST, MAP, Opcodes.INTEGER, Opcodes.INTEGER, def, "java/lang/Float"}, new Object[]{Opcodes.FLOAT}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, def, "lowThreshold", "()F", false));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNext);
        il.add(fNew(new Object[]{LIST, MAP, Opcodes.INTEGER, Opcodes.INTEGER, def, "java/lang/Float"}, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lRetTrue);
        il.add(fNew(new Object[]{LIST, MAP, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    // ------------------------------------------------------------------
    // 17. Macaws: MetalFence & MetalFenceMiddle (HashMap->CHM + get() fast-path)
    // ------------------------------------------------------------------
    static boolean patchMcwFence(ClassNode cn) {
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        boolean c1 = upgradeFieldToCHM(cl, cn.name, "SHAPE_CACHE", true);
        boolean c2 = upgradeFieldToCHM(cl, cn.name, "COLLISION_SHAPE_CACHE", true);
        boolean c3 = addStaticShapeGetFastPath(cn, "getShape", "SHAPE_CACHE");
        boolean c4 = addStaticShapeGetFastPath(cn, "getCollisionShape", "COLLISION_SHAPE_CACHE");
        return c1 || c2 || c3 || c4;
    }

    static boolean addStaticShapeGetFastPath(ClassNode cn, String methodName, String fieldName) {
        MethodNode mn = reqMethod(cn, methodName, null);
        if (hasCall(mn, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) return false;
        LabelNode lMiss = new LabelNode();
        InsnList g = new InsnList();
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "L" + MAP + ";"));
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
        g.add(new InsnNode(Opcodes.DUP));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        g.add(new InsnNode(Opcodes.ARETURN));
        g.add(lMiss);
        g.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext"}, new Object[]{"net/minecraft/world/phys/shapes/VoxelShape"}));
        g.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(g);
        return true;
    }

    // ------------------------------------------------------------------
    // 18. Supplementaries: FiniteFluid (IdentityHashMap->CHM + get() fast-path)
    // ------------------------------------------------------------------
    static boolean patchSuppFluid(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) changed |= upgradeFieldToCHM(mn, cn.name, "shapes", false);
        }
        MethodNode mGet = reqMethod(cn, "getShape",
                "(Lnet/minecraft/world/level/material/FluidState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/shapes/VoxelShape;");
        if (!hasCall(mGet, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
            LabelNode lMiss = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "shapes", "L" + MAP + ";"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            g.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
            g.add(new InsnNode(Opcodes.DUP));
            g.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(lMiss);
            g.add(fNew(new Object[]{cn.name, "net/minecraft/world/level/material/FluidState",
                    "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos"},
                    new Object[]{"net/minecraft/world/phys/shapes/VoxelShape"}));
            g.add(new InsnNode(Opcodes.POP));
            mGet.instructions.insert(g);
            changed = true;
        }
        return changed;
    }

    // ------------------------------------------------------------------
    // 19. Quark D34: ZetaModCommonProxy ZFurnaceFuelBurnTime wrapper fix
    // ------------------------------------------------------------------
    static boolean patchQuarkZetaD34(ClassNode cn) {
        if (hasMethod(cn, "oalgo$wrapFurnaceFuel")) return false;
        String zf = "org/violetmoon/zeta/event/play/ZFurnaceFuelBurnTime";
        String ff = "org/violetmoon/zetaimplforge/event/play/ForgeZFurnaceFuelBurnTime";
        // Add safe wrapper method accepting ZFurnaceFuelBurnTime (handles ZFurnaceFuelBurnTime$Simple!)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$wrapFurnaceFuel", "(L" + zf + ";)L" + ff + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lWrap = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ff));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lWrap));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ff));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lWrap);
        il.add(fNew(new Object[]{zf}, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, ff));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ff, "<init>", "(L" + zf + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        // Retarget InvokeDynamic calling lambda$addKnownZetaPlayEvents$4 -> oalgo$wrapFurnaceFuel
        Handle newHandle = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$wrapFurnaceFuel", "(L" + zf + ";)L" + ff + ";", false);
        Type newInstType = Type.getMethodType("(L" + zf + ";)L" + ff + ";");
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode id && id.bsmArgs != null && id.bsmArgs.length >= 3) {
                    if (id.bsmArgs[1] instanceof Handle mh && mh.getName().equals("lambda$addKnownZetaPlayEvents$4")
                            && mh.getDesc().contains("ForgeZFurnaceFuelBurnTime")) {
                        id.bsmArgs[1] = newHandle;
                        id.bsmArgs[2] = newInstType;
                        patched++;
                    }
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 ZFurnaceFuelBurnTime indy in ZetaModCommonProxy, got " + patched);
        }
        return true;
    }

    // ------------------------------------------------------------------
    // 20. Quark: ChestSearchingModule$Client#lambda$namesMatch$0 Pattern cache
    // ------------------------------------------------------------------
    static boolean patchQuarkSearch(ClassNode cn) {
        if (hasMethod(cn, "$oalgo$compilePat")) return false;
        MethodNode mn = reqMethod(cn, "lambda$namesMatch$0", "(Ljava/lang/String;Ljava/lang/String;)Z");
        boolean found = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(PATTERN) && mi.name.equals("compile")
                    && mi.desc.equals("(Ljava/lang/String;)L" + PATTERN + ";")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "$oalgo$compilePat";
                found = true;
            }
        }
        if (!found) return false;
        addBoundedPatternHelper(cn, "$oalgo$patCache", "$oalgo$compilePat", 256);
        return true;
    }

    // ------------------------------------------------------------------
    // 21. Quark: PigLittersModule#onPigAppear (2x stream -> 1 loop, hoist ItemStack)
    // ------------------------------------------------------------------
    static boolean patchQuarkPig(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onPigAppear", "(Lorg/violetmoon/zeta/event/play/entity/ZEntityJoinLevel;)V");
        if (!hasCall(mn, "java/util/Set", "stream", "()Ljava/util/stream/Stream;")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String ev = "org/violetmoon/zeta/event/play/entity/ZEntityJoinLevel";
        String pig = "net/minecraft/world/entity/animal/pig/Pig";
        String gs = "net/minecraft/world/entity/ai/goal/GoalSelector";
        String wg = "net/minecraft/world/entity/ai/goal/WrappedGoal";
        String tg = "net/minecraft/world/entity/ai/goal/TemptGoal";
        String stack = "net/minecraft/world/item/ItemStack";
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lInc = new LabelNode(), lDone = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "pigsEatGoldenCarrots", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ev, "getEntity", "()Lnet/minecraft/world/entity/Entity;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, pig));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, pig));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // Hoist single golden carrot ItemStack outside goal loop
        il.add(new TypeInsnNode(Opcodes.NEW, stack));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "GOLDEN_CARROT", "Lnet/minecraft/world/item/Item;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, stack, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // firstTemptPrio
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, pig, "goalSelector", "L" + gs + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gs, "getAvailableGoals", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        Object[] loopLocs = new Object[]{cn.name, ev, "net/minecraft/world/entity/Entity", pig, stack, Opcodes.INTEGER, ITER};
        il.add(lLoop);
        il.add(fNew(loopLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, wg));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, wg, "getGoal", "()Lnet/minecraft/world/entity/ai/goal/Goal;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, tg));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, tg));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, tg, "items", "Ljava/util/function/Predicate;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInc));
        il.add(new InsnNode(Opcodes.RETURN)); // already eats golden carrots
        il.add(lInc);
        il.add(fNew(new Object[]{cn.name, ev, "net/minecraft/world/entity/Entity", pig, stack, Opcodes.INTEGER, ITER, wg, "net/minecraft/world/entity/ai/goal/Goal"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFGE, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, wg, "getPriority", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(loopLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, pig, "goalSelector", "L" + gs + ";"));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new TypeInsnNode(Opcodes.NEW, tg));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode(1.2d));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "GOLDEN_CARROT", "Lnet/minecraft/world/item/Item;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/crafting/Ingredient", "of", "(Lnet/minecraft/world/level/ItemLike;)Lnet/minecraft/world/item/crafting/Ingredient;", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, tg, "<init>", "(Lnet/minecraft/world/entity/PathfinderMob;DLjava/util/function/Predicate;Z)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/violetmoon/zeta/util/MiscUtil", "addGoalJustAfterLatestWithPriority",
                "(L" + gs + ";ILnet/minecraft/world/entity/ai/goal/Goal;)V", false));
        il.add(lRet);
        il.add(fNew(new Object[]{cn.name, ev}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 22. Zero-frame-touch static helpers: replace specific setChanged()
    //     call sites with invokestatic cn.$oalgo$maybeDirty*(Lcn;)V
    // ------------------------------------------------------------------
    static void ensureIntDirtyHelper(ClassNode cn, String helperName, String fieldName) {
        if (hasMethod(cn, helperName)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, "(L" + cn.name + ";)V", null, null);
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, fieldName, "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
        il.add(lRet);
        il.add(fNew(new Object[]{cn.name}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
    }

    static boolean replaceSetChangedByIntField(ClassNode cn, String methodName, String desc,
                                               String fieldName, int[] targetIndices, int expectedTotal, String helperName) {
        if (hasMethod(cn, helperName)) return false;
        MethodNode mn = reqMethod(cn, methodName, desc);
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("setChanged") && mi.desc.equals("()V") && mi.owner.equals(cn.name)) {
                calls.add(mi);
            }
        }
        if (calls.size() != expectedTotal) {
            throw new IllegalStateException("Unexpected setChanged() count in " + cn.name + "#" + methodName
                    + ": expected " + expectedTotal + ", got " + calls.size());
        }
        ensureIntDirtyHelper(cn, helperName, fieldName);
        for (int idx : targetIndices) {
            MethodInsnNode mi = calls.get(idx);
            mi.setOpcode(Opcodes.INVOKESTATIC);
            mi.owner = cn.name;
            mi.name = helperName;
            mi.desc = "(L" + cn.name + ";)V";
        }
        return true;
    }

    static boolean patchBalmChicken(ClassNode cn) {
        // calls in serverTick(Level): 0=chickenAge++ (<0), 1=eggLayTime++, 2=egg produced (keep!), 3=incubating chickenAge++, 4=reset to 0 (keep!)
        if (hasMethod(cn, "$oalgo$maybeDirtyAge")) return false;
        MethodNode mn = reqMethod(cn, "serverTick", "(Lnet/minecraft/world/level/Level;)V");
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("setChanged") && mi.desc.equals("()V") && mi.owner.equals(cn.name)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 5) {
            throw new IllegalStateException("Unexpected setChanged() count in ChickenSinkBlockEntity#serverTick: " + calls.size());
        }
        ensureIntDirtyHelper(cn, "$oalgo$maybeDirtyAge", "chickenAge");
        ensureIntDirtyHelper(cn, "$oalgo$maybeDirtyEgg", "eggLayTime");
        for (int idx : new int[]{0, 3}) {
            MethodInsnNode mi = calls.get(idx);
            mi.setOpcode(Opcodes.INVOKESTATIC);
            mi.owner = cn.name;
            mi.name = "$oalgo$maybeDirtyAge";
            mi.desc = "(L" + cn.name + ";)V";
        }
        {
            MethodInsnNode mi = calls.get(1);
            mi.setOpcode(Opcodes.INVOKESTATIC);
            mi.owner = cn.name;
            mi.name = "$oalgo$maybeDirtyEgg";
            mi.desc = "(L" + cn.name + ";)V";
        }
        return true;
    }

    static boolean patchBalmShipping(ClassNode cn) {
        // calls in tickSales(ServerLevel): 0=saleCooldown--, 1=saleProgress++ (and 0 on cycle completion)
        if (hasMethod(cn, "$oalgo$maybeDirtyCooldown")) return false;
        MethodNode mn = reqMethod(cn, "tickSales", "(Lnet/minecraft/server/level/ServerLevel;)V");
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("setChanged") && mi.desc.equals("()V") && mi.owner.equals(cn.name)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 2) {
            throw new IllegalStateException("Unexpected setChanged() count in ShippingBinBlockEntity#tickSales: " + calls.size());
        }
        ensureIntDirtyHelper(cn, "$oalgo$maybeDirtyCooldown", "saleCooldown");
        ensureIntDirtyHelper(cn, "$oalgo$maybeDirtyProgress", "saleProgress");
        calls.get(0).setOpcode(Opcodes.INVOKESTATIC);
        calls.get(0).owner = cn.name;
        calls.get(0).name = "$oalgo$maybeDirtyCooldown";
        calls.get(0).desc = "(L" + cn.name + ";)V";
        calls.get(1).setOpcode(Opcodes.INVOKESTATIC);
        calls.get(1).owner = cn.name;
        calls.get(1).name = "$oalgo$maybeDirtyProgress";
        calls.get(1).desc = "(L" + cn.name + ";)V";
        return true;
    }

    // Zero-frame-touch helper: replace setChanged() call site with invokestatic cn.$oalgo$maybeDirtyGT(Lcn;)V
    static boolean replaceSetChangedByGameTime(ClassNode cn, String methodName, String desc,
                                               int targetIndex, int expectedTotal) {
        String helperName = "$oalgo$maybeDirtyGT";
        if (hasMethod(cn, helperName)) return false;
        MethodNode mn = reqMethod(cn, methodName, desc);
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("setChanged") && mi.desc.equals("()V") && mi.owner.equals(cn.name)) {
                calls.add(mi);
            }
        }
        if (calls.size() != expectedTotal) {
            throw new IllegalStateException("Unexpected setChanged() count in " + cn.name + "#" + methodName
                    + ": expected " + expectedTotal + ", got " + calls.size());
        }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, "(L" + cn.name + ";)V", null, null);
        InsnList hi = h.instructions;
        LabelNode lDo = new LabelNode(), lRet = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lDo));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        hi.add(new LdcInsnNode(Long.valueOf(20L)));
        hi.add(new InsnNode(Opcodes.LREM));
        hi.add(new InsnNode(Opcodes.LCONST_0));
        hi.add(new InsnNode(Opcodes.LCMP));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        hi.add(lDo);
        hi.add(fNew(new Object[]{cn.name}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
        hi.add(lRet);
        hi.add(fNew(new Object[]{cn.name}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        MethodInsnNode mi = calls.get(targetIndex);
        mi.setOpcode(Opcodes.INVOKESTATIC);
        mi.owner = cn.name;
        mi.name = helperName;
        mi.desc = "(L" + cn.name + ";)V";
        return true;
    }

    // ------------------------------------------------------------------
    // 23. Fuzs: TooltipRenderHelper#createClientComponents(List, List, int)
    // ------------------------------------------------------------------
    static boolean patchFuzsTooltip(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "createClientComponents", "(L" + LIST + ";L" + LIST + ";I)L" + LIST + ";");
        if (!hasCall(mn, LIST, "stream", "()Ljava/util/stream/Stream;")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String comp = "net/minecraft/network/chat/Component";
        String tc = "net/minecraft/world/inventory/tooltip/TooltipComponent";
        String ctc = "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent";
        LabelNode lL1 = new LabelNode(), lD1 = new LabelNode(), lEndPos = new LabelNode(),
                  lL2 = new LabelNode(), lD2 = new LabelNode(), lTail = new LabelNode(), lD3 = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // insertAt = (idx == -1) ? n0 : Math.min(n0, idx)
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lEndPos));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        LabelNode lHaveIns = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveIns));
        il.add(lEndPos);
        il.add(fNew(new Object[]{LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(lHaveIns);
        il.add(fNew(new Object[]{LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST}, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        // First loop: i = 0..insertAt
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        Object[] locs = new Object[]{LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lL1);
        il.add(fNew(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lD1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, comp));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, comp, "getVisualOrderText", "()Lnet/minecraft/util/FormattedCharSequence;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ctc, "create", "(Lnet/minecraft/util/FormattedCharSequence;)L" + ctc + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lL1));
        // Second loop: j = 0..n1 (image components)
        il.add(lD1);
        il.add(fNew(locs, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        Object[] locs2 = new Object[]{LIST, LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lL2);
        il.add(fNew(locs2, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lD2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, tc));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "createImageComponent", "(L" + tc + ";)L" + ctc + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lL2));
        // Third loop: i = insertAt..n0
        il.add(lD2);
        il.add(fNew(locs2, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lD3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, comp));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, comp, "getVisualOrderText", "()Lnet/minecraft/util/FormattedCharSequence;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ctc, "create", "(Lnet/minecraft/util/FormattedCharSequence;)L" + ctc + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lD2));
        il.add(lD3);
        il.add(fNew(locs2, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 24. QoL: Collective StringFunctions#sequenceCount Pattern cache
    // ------------------------------------------------------------------
    static boolean patchQolCollSeq(ClassNode cn) {
        if (hasMethod(cn, "$oalgo$compileSeqPat")) return false;
        MethodNode mn = reqMethod(cn, "sequenceCount", "(Ljava/lang/String;Ljava/lang/String;)I");
        boolean found = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(PATTERN) && mi.name.equals("compile")
                    && mi.desc.equals("(Ljava/lang/String;)L" + PATTERN + ";")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "$oalgo$compileSeqPat";
                found = true;
            }
        }
        if (!found) return false;
        addBoundedPatternHelper(cn, "$oalgo$seqPatCache", "$oalgo$compileSeqPat", 512);
        return true;
    }

    // ------------------------------------------------------------------
    // 25. KubeJS: KubeJSErrorScreen#extractRenderState tooltip stream->loop
    // ------------------------------------------------------------------
    static boolean patchKjsErr(ClassNode cn) {
        if (hasMethod(cn, "oalgo$toTooltips")) return false;
        MethodNode mn = reqMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(mi);
                AbstractInsnNode i2 = nextReal(i1);
                AbstractInsnNode i3 = nextReal(i2);
                if (i1 instanceof InvokeDynamicInsnNode && i2 instanceof MethodInsnNode m2 && m2.name.equals("map")
                        && i3 instanceof MethodInsnNode m3 && m3.name.equals("toList")) {
                    mn.instructions.remove(i1);
                    mn.instructions.remove(i2);
                    mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                    mn.instructions.set(i3, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$toTooltips",
                            "(L" + LIST + ";)L" + LIST + ";", false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) return false;
        String fcs = "net/minecraft/util/FormattedCharSequence";
        String ctc = "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$toTooltips", "(L" + LIST + ";)L" + LIST + ";", null, null);
        InsnList il = h.instructions;
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(fNew(new Object[]{LIST, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, fcs));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ctc, "create", "(L" + fcs + ";)L" + ctc + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(new Object[]{LIST, Opcodes.INTEGER, ARRAY_LIST, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    // ------------------------------------------------------------------
    // 26. Compass: StructureUtils#structureIsBlacklisted & BiomeUtils#biomeIsBlacklisted
    // ------------------------------------------------------------------
    static boolean patchCompassStruct(ClassNode cn) {
        if (hasMethod(cn, "$oalgo$compilePat")) return false;
        MethodNode mn = reqMethod(cn, "structureIsBlacklisted",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/levelgen/structure/Structure;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String sl = "net/minecraft/server/level/ServerLevel";
        String st = "net/minecraft/world/level/levelgen/structure/Structure";
        String ch = "com/chaosthedude/explorerscompass/config/ConfigHandler";
        LabelNode lLoop = new LabelNode(), lFalse = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ch, "GENERAL", "L" + ch + "$General;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ch + "$General", "structureBlacklist", "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getIdForStructure", "(L" + sl + ";L" + st + ";)Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(lLoop);
        il.add(fNew(new Object[]{sl, st, LIST, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "convertToRegex", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "$oalgo$compilePat", "(Ljava/lang/String;)L" + PATTERN + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PATTERN, "matcher", "(Ljava/lang/CharSequence;)L" + MATCHER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCHER, "matches", "()Z", false));
        LabelNode lNext = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNext);
        il.add(fNew(new Object[]{sl, st, LIST, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lFalse);
        il.add(fNew(new Object[]{sl, st, LIST, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        addBoundedPatternHelper(cn, "$oalgo$patCache", "$oalgo$compilePat", 256);
        return true;
    }

    static boolean patchCompassBiome(ClassNode cn) {
        if (hasMethod(cn, "$oalgo$compilePat")) return false;
        MethodNode mn = reqMethod(cn, "biomeIsBlacklisted",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/resources/Identifier;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String lv = "net/minecraft/world/level/Level";
        String id = "net/minecraft/resources/Identifier";
        String ch = "com/chaosthedude/naturescompass/config/ConfigHandler";
        LabelNode lLoop = new LabelNode(), lFalse = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ch, "GENERAL", "L" + ch + "$General;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ch + "$General", "biomeBlacklist", "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, id, "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(lLoop);
        il.add(fNew(new Object[]{lv, id, LIST, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "convertToRegex", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "$oalgo$compilePat", "(Ljava/lang/String;)L" + PATTERN + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PATTERN, "matcher", "(Ljava/lang/CharSequence;)L" + MATCHER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCHER, "matches", "()Z", false));
        LabelNode lNext = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNext);
        il.add(fNew(new Object[]{lv, id, LIST, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lFalse);
        il.add(fNew(new Object[]{lv, id, LIST, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        addBoundedPatternHelper(cn, "$oalgo$patCache", "$oalgo$compilePat", 256);
        return true;
    }

    // ------------------------------------------------------------------
    // 27. AntiqueAtlas: MarkersData#getMarkersDataInWorld (CHM get fast-path)
    // ------------------------------------------------------------------
    static boolean patchAaMarkers(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getMarkersDataInWorld",
                "(Lnet/minecraft/resources/ResourceKey;)Lhunternif/mc/impl/atlas/marker/DimensionMarkersData;");
        if (!hasCall(mn, MAP, "computeIfAbsent", null)) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String rk = "net/minecraft/resources/ResourceKey";
        String dm = "hunternif/mc/impl/atlas/marker/DimensionMarkersData";
        LabelNode lHit = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldMap", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, dm));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$getMarkersDataInWorld$0", "(L" + rk + ";L" + rk + ";)L" + dm + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldMap", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, dm));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lHit);
        il.add(fNew(new Object[]{cn.name, rk, dm}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // ------------------------------------------------------------------
    // 28. OPAC: WildcardResolver#resolveIdentifiers Pattern cache
    // ------------------------------------------------------------------
    static boolean patchOpacWild(ClassNode cn) {
        if (hasMethod(cn, "$oalgo$compilePat")) return false;
        MethodNode mn = reqMethod(cn, "resolveIdentifiers", null);
        boolean found = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(PATTERN) && mi.name.equals("compile")
                    && mi.desc.equals("(Ljava/lang/String;)L" + PATTERN + ";")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "$oalgo$compilePat";
                found = true;
            }
        }
        if (!found) return false;
        addBoundedPatternHelper(cn, "$oalgo$patCache", "$oalgo$compilePat", 1024);
        return true;
    }

    public static void main(String[] args) throws Exception {
        // args: <key> <inClass> <outClass> <check|apply>
        String key = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        boolean apply = "apply".equals(args[3]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed = switch (key) {
            case "tacz_synced" -> patchTaczSynced(cn);
            case "tacz_anim" -> patchTaczAnim(cn);
            case "jeg_anim_gun" -> patchJegAnimGun(cn);
            case "jeg_vehicle" -> patchJegVehicle(cn);
            case "jeg_mag" -> patchJegMagLoader(cn);
            case "jeg_spawner" -> patchGoalAnyMatch(cn, reqMethod(cn, "hasGunAttackGoal", null), "ttv/migami/jeg/entity/ai/GunAttackGoal")
                                | patchGoalAnyMatch(cn, reqMethod(cn, "hasTargetGoal", null), "net/minecraft/world/entity/ai/goal/target/NearestAttackableTargetGoal");
            case "jeg_bomber" -> patchGoalAnyMatch(cn, reqMethod(cn, "hasBomberGoal", "(Lnet/minecraft/world/entity/ai/goal/GoalSelector;)Z"), "ttv/migami/jeg/entity/ai/BomberDetonateGoal");
            case "jeg_terror" -> patchGoalAnyMatch(cn, reqMethod(cn, "hasGunAttackGoal", null), "ttv/migami/jeg/entity/ai/GunAttackGoal");
            case "ntgl_chassis" -> patchNtglChassis(cn);
            case "ntgl_shoot" -> patchNtglShoot(cn);
            case "pb_throwable" -> patchPbProjectileEffects(cn);
            case "pb_slow" -> patchPbProjectileEffects(cn);
            case "pb_timer" -> patchPbTimer(cn);
            case "imm_sched" -> patchImmSched(cn);
            case "imm_sheep" -> patchImmSheep(cn);
            case "bc_net_d38" -> patchBcNetD38(cn);
            case "ek_armor" -> patchEkArmor(cn);
            case "fd_tooltip_d33" -> patchFdTooltipD33(cn);
            case "letsdo_growth" -> patchLetsDoGrowth(cn);
            case "nour_hud" -> patchNourHud(cn);
            case "mcw_fence" -> patchMcwFence(cn);
            case "mcw_fence_mid" -> patchMcwFence(cn);
            case "supp_fluid" -> patchSuppFluid(cn);
            case "quark_zeta_d34" -> patchQuarkZetaD34(cn);
            case "quark_search" -> patchQuarkSearch(cn);
            case "quark_pig" -> patchQuarkPig(cn);
            case "balm_chicken" -> patchBalmChicken(cn);
            case "balm_fishing" -> replaceSetChangedByIntField(cn, "tick", "(Lnet/minecraft/server/level/ServerLevel;)V", "remainingFishingTicks", new int[]{2}, 5, "$oalgo$maybeDirtyFish");
            case "balm_shipping" -> patchBalmShipping(cn);
            case "fuzs_tooltip" -> patchFuzsTooltip(cn);
            case "qol_ev_iron" -> replaceSetChangedByGameTime(cn, "tick", "()V", 0, 1);
            case "qol_ev_breed" -> replaceSetChangedByGameTime(cn, "tickServer", "()V", 0, 1);
            case "qol_ev_farm" -> replaceSetChangedByGameTime(cn, "tickServer", "()V", 0, 2);
            case "qol_ev_trade" -> replaceSetChangedByGameTime(cn, "tickServer", "()V", 0, 1);
            case "qol_coll_seq" -> patchQolCollSeq(cn);
            case "kjs_err" -> patchKjsErr(cn);
            case "cmp_struct" -> patchCompassStruct(cn);
            case "cmp_biome" -> patchCompassBiome(cn);
            case "aa_markers" -> patchAaMarkers(cn);
            case "opac_wild" -> patchOpacWild(cn);
            default -> throw new IllegalArgumentException("Unknown patch key: " + key);
        };

        if (changed && apply) {
            byte[] out = writeAndVerify(cr, cn);
            Files.write(outPath, out);
        } else if (changed) {
            // Self-verify even during --check to ensure valid bytecode generation
            writeAndVerify(cr, cn);
        }
        System.out.println(changed ? "CHANGED" : "CLEAN");
    }
}
"""


def rewrite_jar_preserving_jarjar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".megatmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or name.startswith("META-INF/jarjar/"):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SLICE 5 combat/vehicles/decor/QoL Java 25 patcher")
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--apply", action="store_true")
    parser.add_argument("--skip-j25", action="store_true", help="Skip Phase 1 j25_opt_core pass")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("mods_dir", type=Path)
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    mods_dir = args.mods_dir.resolve()
    if not mods_dir.is_dir():
        print(f"ERROR: not a directory: {mods_dir}", file=sys.stderr)
        return 2

    j25_pending = False
    if not args.skip_j25:
        jar_paths = [mods_dir / j for j in ALL_SLICE_JARS if (mods_dir / j).is_file()]
        if jar_paths:
            print(f"=== Phase 1: j25_opt_core ({mode}) on {len(jar_paths)} JARs ===")
            rc = j25_opt_core.run_engine(mode, jar_paths, asm_dir=args.asm_dir)
            if rc == 2:
                return 2
            if rc == 1:
                j25_pending = True

    print(f"=== Phase 2: targeted combat/decor/QoL bytecode patches ({mode}) ===")
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    pending_count = 0
    applied_count = 0
    by_jar: dict[str, list[tuple[str, str]]] = {}
    for jar_name, entry, key in PHASE2_TARGETS:
        by_jar.setdefault(jar_name, []).append((entry, key))

    with tempfile.TemporaryDirectory(prefix="oalgo_mega_combat_") as td_str:
        td = Path(td_str)
        src = td / "MegaCombatPatcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=td,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        for jar_name, items in by_jar.items():
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                print(f"  SKIP missing: {jar_name}")
                continue
            replacements: dict[str, bytes] = {}
            with zipfile.ZipFile(jar_path, "r") as zf:
                for entry, key in items:
                    if entry not in zf.namelist():
                        print(f"  MISSING_CLASS {jar_name} :: {entry}")
                        return 2
                    in_f = td / f"{key}.in.class"
                    out_f = td / f"{key}.out.class"
                    in_f.write_bytes(zf.read(entry))
                    run = subprocess.run(
                        [java, "-cp", f"{td}{sep}{asm_cp}", "MegaCombatPatcher", key, str(in_f), str(out_f), mode],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                    )
                    if run.returncode != 0:
                        sys.stderr.write(f"FAIL {key} ({jar_name} :: {entry}):\n{run.stdout}{run.stderr}\n")
                        return 2
                    status = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else "UNKNOWN"
                    if status == "CHANGED":
                        pending_count += 1
                        print(f"  [{mode.upper()}] CHANGED {key:16s} {jar_name} :: {entry}")
                        if args.apply:
                            replacements[entry] = out_f.read_bytes()
                    else:
                        print(f"  [{mode.upper()}] CLEAN   {key:16s} {jar_name} :: {entry}")
            if args.apply and replacements:
                rewrite_jar_preserving_jarjar(jar_path, replacements)
                applied_count += len(replacements)

    print(f"=== SUMMARY: mode={mode} j25_pending={j25_pending} phase2_changed={pending_count} phase2_applied={applied_count} ===")
    if not args.apply and (j25_pending or pending_count > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
