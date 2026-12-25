#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + ZIP patcher for Wave 3 Slice 09:
  - Immersive-Suite-26.4.jar
  - Immersive-Vehicles-26.4-24.0.0.jar
  - VS2-Suite-26.4.jar

Fixes proven Wave 3 bugs (MC 26.4 / NeoForge 26.4.0.32-beta):

1. Immersive-Suite-26.4.jar:
   a) immersive_aircraft.mixins.json + new
      immersive_aircraft/mixin/ImmersiveAircraftMixinPlugin.class:
      Guard optional client.ControllableHintsMixin behind LoadingModList check
      for modid "controllable", eliminating CNFE ActionHintOverlay WARN on boot
      (p8_latest.log:485 / dims_latest.log:485).
   b) immersive_aircraft/neoforge/cobalt/registration/CobaltFuelRegistryImpl.class:
      Implement get(ItemStack) using MC 26.4 DataComponents.COOKING_FUEL /
      ResolvableInt resolution (was stubbed to return 0, breaking all vanilla
      solid fuels and lava_bucket fallback in Immersive Aircraft).
   c) assets/immersive_aircraft/lang/it_it.json (3 missing keys) and
      assets/immersive_machinery/lang/it_it.json (1 missing key) for en_us/it_it
      parity.

2. Immersive-Vehicles-26.4-24.0.0.jar:
   a) mcinterface261/InterfaceRender.class (<clinit>):
      Switch all 10 CompareOp.LESS_THAN_OR_EQUAL depth states to
      CompareOp.GREATER_THAN_OR_EQUAL for MC 26.4 RenderPearl Reverse-Z.
      (Note: InterfaceRender$BufferSource.endBatch still discards MeshData
      without drawing; that incomplete upstream RenderPearl port is not altered.)
   b) mcinterface261/WrapperItemStack.class (getFurnaceFuelValue):
      Resolve real MC 26.4 DataComponents.COOKING_FUEL / ResolvableInt burn time
      instead of hardcoded 200 ticks.
   c) mcinterface261/BuilderGUI.class (mouseClicked):
      Remap SDL3 mouse button (1=Left, 2=Middle, 3=Right) to MTS/GLFW button
      (0=Left, 1=Right, 2=Middle) before GUIComponentTextBox.handleMouseClicked
      (fixes GUIConfig mouse rebinding).
   d) mcinterface261/mixin/common/EntityMixin.class (wrap_getEntityCollisions):
      Synchronize mts$vehicleCollisionShapeCache / Tick access via a private
      static synchronized helper to eliminate CME / table-corruption hangs
      across client/server threads and dimensions.
   e) mcinterface261/BuilderTileEntityFluidTank.class (+ OalgoFluidJournal):
      Respect NeoForge TransactionContext rollback via SnapshotJournal and
      match fluidMod (not only path) in getResource(0).
   f) mcinterface261/BuilderTileEntityEnergyCharger.class (+ OalgoEnergyJournal):
      Respect NeoForge TransactionContext rollback via SnapshotJournal.
   g) mcinterface261/BuilderTileEntityInventoryContainer.class (+ OalgoInvJournal):
      Respect NeoForge TransactionContext rollback via SnapshotJournal, clamp
      empty-slot insert to ItemStack.getMaxStackSize(), copy stacks instead of
      mutating in-place, and bounds-check slot index/amount.

3. VS2-Suite-26.4.jar:
   a) org/valkyrienskies/eureka/compat264/EurekaCompat264.class (getFuelBurnTime):
      Build a real MC 26.4 LootContext instead of calling ResolvableInt.get(null, 0)
      (which threw NPE and returned 0 for every ResolvableInt.Reference fuel).
   b) org/valkyrienskies/mod/mixin/accessors/server/level/ChunkMapAccessor.class
      + org/valkyrienskies/mod/common/world/ChunkManagement.class:
      Make @Invoker("dropChunk") callDropChunk public static (matching target
      ChunkMap.dropChunk) and update its single call site to INVOKESTATIC,
      eliminating the Mixin boot warning.
   c) org/valkyrienskies/mod/forge/mixin/world/level/block/FireMixin.class:
      Wrap fireTickMixin body in try/finally so isModifyingFireTick cannot stick
      true on exception; return early from lambda$fireTickMixin$0 after removing
      extinguished fire; guard getIgniteOdds/setBlock with level.isLoaded.

Strict preconditions, ClassWriter.COMPUTE_MAXS with explicit F_NEW/F_FULL frames
(NO ClassWriter.COMPUTE_FRAMES), deterministic ZIP output.

Usage:
  python port/tools/patch_swarm_v25_s09_26_4.py --apply <mods_dir_or_jar>...
  python port/tools/patch_swarm_v25_s09_26_4.py --check <mods_dir_or_jar>...
  python port/tools/patch_swarm_v25_s09_26_4.py --self-test <mods_dir_or_jar>...
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

IMM_JAR = "Immersive-Suite-26.4.jar"
IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
VS2_JAR = "VS2-Suite-26.4.jar"
KNOWN_JARS = (IMM_JAR, IV_JAR, VS2_JAR)

ZIP_DT = (1980, 1, 1, 0, 0, 0)

IMM_MISSING_LANG = {
    "assets/immersive_aircraft/lang/it_it.json": {
        "tag.item.immersive_aircraft.aircraft": "Immersive Aircraft",
        "tag.item.immersive_aircraft.upgrades": "Potenziamenti per velivoli",
        "tag.item.immersive_aircraft.weapons": "Armi per velivoli",
    },
    "assets/immersive_machinery/lang/it_it.json": {
        "key.immersive_machinery.action": "Azione macchina",
    },
}

JAVA_PATCHER_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class V25Slice09Patcher {
    static final String MARKER_PREFIX = "oalgo$v25_s09_";

    // MC / NeoForge / Mixin / FML descriptors
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String COOKING_FUEL = "net/minecraft/world/item/component/CookingFuel";
    static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    static final String DATA_COMPONENT_TYPE = "net/minecraft/core/component/DataComponentType";
    static final String RESOLVABLE_INT = "net/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt";
    static final String RESOLVABLE_CONST = "net/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt$Constant";
    static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String SERVER_HOOKS = "net/neoforged/neoforge/server/ServerLifecycleHooks";
    static final String LOOT_PARAMS = "net/minecraft/world/level/storage/loot/LootParams";
    static final String LOOT_PARAMS_BUILDER = "net/minecraft/world/level/storage/loot/LootParams$Builder";
    static final String LOOT_CONTEXT = "net/minecraft/world/level/storage/loot/LootContext";
    static final String LOOT_CONTEXT_BUILDER = "net/minecraft/world/level/storage/loot/LootContext$Builder";
    static final String LOOT_PARAM_SETS = "net/minecraft/world/level/storage/loot/parameters/LootContextParamSets";
    static final String CONTEXT_KEY_SET = "net/minecraft/util/context/ContextKeySet";
    static final String SNAPSHOT_JOURNAL = "net/neoforged/neoforge/transfer/transaction/SnapshotJournal";
    static final String TX_CONTEXT = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String FLUID_RESOURCE = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    static final String ITEM_RESOURCE = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String COMPARE_OP = "com/mojang/renderpearl/api/pipeline/CompareOp";
    static final String LOADING_MOD_LIST = "net/neoforged/fml/loading/LoadingModList";
    static final String MOD_FILE_INFO = "net/neoforged/fml/loading/moddiscovery/ModFileInfo";
    static final String MIXIN_PLUGIN = "org/spongepowered/asm/mixin/extensibility/IMixinConfigPlugin";
    static final String MIXIN_INFO = "org/spongepowered/asm/mixin/extensibility/IMixinInfo";
    static final String CLASS_NODE = "org/objectweb/asm/tree/ClassNode";

    static final String FLUID_TANK_CLS = "mcinterface261/BuilderTileEntityFluidTank";
    static final String FLUID_JOURNAL_CLS = "mcinterface261/BuilderTileEntityFluidTank$OalgoFluidJournal";
    static final String MTS_FLUID_TANK = "minecrafttransportsimulator/entities/instances/EntityFluidTank";
    static final String CHARGER_CLS = "mcinterface261/BuilderTileEntityEnergyCharger";
    static final String CHARGER_JOURNAL_CLS = "mcinterface261/BuilderTileEntityEnergyCharger$OalgoEnergyJournal";
    static final String INV_CLS = "mcinterface261/BuilderTileEntityInventoryContainer";
    static final String INV_JOURNAL_CLS = "mcinterface261/BuilderTileEntityInventoryContainer$OalgoInvJournal";
    static final String MTS_INV = "minecrafttransportsimulator/entities/instances/EntityInventoryContainer";
    static final String WRAPPER_STACK = "mcinterface261/WrapperItemStack";
    static final String IWRAPPER_STACK = "minecrafttransportsimulator/mcinterface/IWrapperItemStack";
    static final String IV_ENTITY_MIXIN = "mcinterface261/mixin/common/EntityMixin";
    static final String IV_WRAPPER_WORLD = "mcinterface261/WrapperWorld";
    static final String MTS_BBOX = "minecrafttransportsimulator/baseclasses/BoundingBox";
    static final String MC_AABB = "net/minecraft/world/phys/AABB";
    static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    static final String MC_SHAPES = "net/minecraft/world/phys/shapes/Shapes";
    static final String IV_BUILDER_GUI = "mcinterface261/BuilderGUI";
    static final String IV_INTERFACE_RENDER = "mcinterface261/InterfaceRender";
    static final String CHUNK_MAP_ACCESSOR = "org/valkyrienskies/mod/mixin/accessors/server/level/ChunkMapAccessor";
    static final String CHUNK_MANAGEMENT = "org/valkyrienskies/mod/common/world/ChunkManagement";
    static final String FIRE_MIXIN = "org/valkyrienskies/mod/forge/mixin/world/level/block/FireMixin";
    static final String EUREKA_COMPAT = "org/valkyrienskies/eureka/compat264/EurekaCompat264";
    static final String COBALT_FUEL = "immersive_aircraft/neoforge/cobalt/registration/CobaltFuelRegistryImpl";
    static final String IA_PLUGIN = "immersive_aircraft/mixin/ImmersiveAircraftMixinPlugin";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V25Slice09Patcher <mode:imm|iv|vs2> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        int changed = 0;
        switch (mode) {
            case "imm" -> {
                changed += patchFile(inDir, outDir, COBALT_FUEL + ".class", V25Slice09Patcher::patchCobaltFuel);
                changed += emitFile(outDir, IA_PLUGIN + ".class", buildImmersiveAircraftMixinPlugin(), inDir);
            }
            case "iv" -> {
                changed += patchFile(inDir, outDir, IV_INTERFACE_RENDER + ".class", V25Slice09Patcher::patchInterfaceRender);
                changed += patchFile(inDir, outDir, WRAPPER_STACK + ".class", V25Slice09Patcher::patchWrapperItemStack);
                changed += patchFile(inDir, outDir, IV_BUILDER_GUI + ".class", V25Slice09Patcher::patchBuilderGUI);
                changed += patchFile(inDir, outDir, IV_ENTITY_MIXIN + ".class", V25Slice09Patcher::patchIvEntityMixin);
                changed += patchFile(inDir, outDir, FLUID_TANK_CLS + ".class", V25Slice09Patcher::patchFluidTank);
                changed += emitFile(outDir, FLUID_JOURNAL_CLS + ".class", buildFluidJournal(), inDir);
                changed += patchFile(inDir, outDir, CHARGER_CLS + ".class", V25Slice09Patcher::patchEnergyCharger);
                changed += emitFile(outDir, CHARGER_JOURNAL_CLS + ".class", buildEnergyJournal(), inDir);
                changed += patchFile(inDir, outDir, INV_CLS + ".class", V25Slice09Patcher::patchInvContainer);
                changed += emitFile(outDir, INV_JOURNAL_CLS + ".class", buildInvJournal(), inDir);
            }
            case "vs2" -> {
                changed += patchFile(inDir, outDir, EUREKA_COMPAT + ".class", V25Slice09Patcher::patchEurekaCompat);
                changed += patchFile(inDir, outDir, CHUNK_MAP_ACCESSOR + ".class", V25Slice09Patcher::patchChunkMapAccessor);
                changed += patchFile(inDir, outDir, CHUNK_MANAGEMENT + ".class", V25Slice09Patcher::patchChunkManagement);
                changed += patchFile(inDir, outDir, FIRE_MIXIN + ".class", V25Slice09Patcher::patchFireMixin);
            }
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        System.out.println("CHANGED=" + changed);
    }

    @FunctionalInterface
    interface ClassTransformer {
        byte[] apply(byte[] raw) throws Exception;
    }

    static int patchFile(Path inDir, Path outDir, String rel, ClassTransformer tx) throws Exception {
        Path in = inDir.resolve(rel);
        if (!Files.exists(in)) {
            throw new IllegalStateException("PRECOND_FAIL: missing input class " + rel);
        }
        byte[] orig = Files.readAllBytes(in);
        byte[] next = tx.apply(orig);
        if (Arrays.equals(orig, next)) {
            return 0;
        }
        Path out = outDir.resolve(rel);
        Files.createDirectories(out.getParent());
        Files.write(out, next);
        return 1;
    }

    static int emitFile(Path outDir, String rel, byte[] data, Path inDir) throws Exception {
        Path existing = inDir.resolve(rel);
        if (Files.exists(existing) && Arrays.equals(Files.readAllBytes(existing), data)) {
            return 0;
        }
        Path out = outDir.resolve(rel);
        Files.createDirectories(out.getParent());
        Files.write(out, data);
        return 1;
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeClass(ClassNode cn) {
        // Strictly NO COMPUTE_FRAMES; explicit FrameNodes everywhere.
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static boolean hasMarker(ClassNode cn, String tag) {
        String name = MARKER_PREFIX + tag;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String tag) {
        String name = MARKER_PREFIX + tag;
        if (!hasMarker(cn, tag)) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                name, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return fn;
        }
        return null;
    }

    static void clearMethod(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
    }

    // Shared MC 26.4 CookingFuel ResolvableInt resolver (static int method(ItemStack))
    // Fallback 200 when ServerLifecycleHooks.getCurrentServer() is null (multiplayer client FuelSlot.mayPlace).
    static void emitResolveBurnTimeBody(MethodNode mn) {
        clearMethod(mn);
        InsnList il = mn.instructions;
        LabelNode lZero = new LabelNode();
        LabelNode lNotConst = new LabelNode();
        LabelNode lFallback200 = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        // locals: 0=stack, 1=cookingFuel, 2=burnTime, 3=server, 4=overworld
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lZero));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "COOKING_FUEL", "L" + DATA_COMPONENT_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "get", "(L" + DATA_COMPONENT_TYPE + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, COOKING_FUEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COOKING_FUEL, "burnTime", "()L" + RESOLVABLE_INT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, RESOLVABLE_CONST));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotConst));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RESOLVABLE_CONST));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOLVABLE_CONST, "value", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNotConst);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ITEM_STACK, COOKING_FUEL, RESOLVABLE_INT}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SERVER_HOOKS, "getCurrentServer", "()L" + MC_SERVER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback200));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_SERVER, "overworld", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback200));

        il.add(lTryStart);
        il.add(new TypeInsnNode(Opcodes.NEW, LOOT_CONTEXT_BUILDER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, LOOT_PARAMS_BUILDER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LOOT_PARAMS_BUILDER, "<init>", "(L" + SERVER_LEVEL + ";)V", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_PARAM_SETS, "EMPTY", "L" + CONTEXT_KEY_SET + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "create", "(L" + CONTEXT_KEY_SET + ";)L" + LOOT_PARAMS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LOOT_CONTEXT_BUILDER, "<init>", "(L" + LOOT_PARAMS + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_CONTEXT_BUILDER, "create", "(Ljava/util/Optional;)L" + LOOT_CONTEXT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOLVABLE_INT, "get", "(L" + LOOT_CONTEXT + ";I)I", true));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{ITEM_STACK, COOKING_FUEL, RESOLVABLE_INT, MC_SERVER, SERVER_LEVEL}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lFallback200);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ITEM_STACK, COOKING_FUEL, RESOLVABLE_INT}, 0, new Object[]{}));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 200));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{ITEM_STACK}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
    }

    // -------------------------------------------------------------------------
    // 1a. ImmersiveAircraftMixinPlugin
    // -------------------------------------------------------------------------
    static byte[] buildImmersiveAircraftMixinPlugin() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER, IA_PLUGIN, null, "java/lang/Object", new String[]{MIXIN_PLUGIN});

        // <init>
        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // onLoad(String)V
        MethodNode onLoad = new MethodNode(Opcodes.ACC_PUBLIC, "onLoad", "(Ljava/lang/String;)V", null, null);
        onLoad.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(onLoad);

        // getRefMapperConfig()String
        MethodNode refMap = new MethodNode(Opcodes.ACC_PUBLIC, "getRefMapperConfig", "()Ljava/lang/String;", null, null);
        refMap.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        refMap.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(refMap);

        // shouldApplyMixin(String target, String mixin)Z
        MethodNode should = new MethodNode(Opcodes.ACC_PUBLIC, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z", null, null);
        InsnList il = should.instructions;
        LabelNode lTrue = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode(".ControllableHintsMixin"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        il.add(lTryStart);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADING_MOD_LIST, "get", "()L" + LOADING_MOD_LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("controllable"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOADING_MOD_LIST, "getModFileById", "(Ljava/lang/String;)L" + MOD_FILE_INFO + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{IA_PLUGIN, "java/lang/String", "java/lang/String"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{IA_PLUGIN, "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{IA_PLUGIN, "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        should.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        cn.methods.add(should);

        // acceptTargets(Set, Set)V
        MethodNode accept = new MethodNode(Opcodes.ACC_PUBLIC, "acceptTargets", "(Ljava/util/Set;Ljava/util/Set;)V", null, null);
        accept.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(accept);

        // getMixins()List
        MethodNode getMixins = new MethodNode(Opcodes.ACC_PUBLIC, "getMixins", "()Ljava/util/List;", null, null);
        getMixins.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        getMixins.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getMixins);

        // preApply / postApply
        String hookDesc = "(Ljava/lang/String;L" + CLASS_NODE + ";Ljava/lang/String;L" + MIXIN_INFO + ";)V";
        MethodNode pre = new MethodNode(Opcodes.ACC_PUBLIC, "preApply", hookDesc, null, null);
        pre.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(pre);
        MethodNode post = new MethodNode(Opcodes.ACC_PUBLIC, "postApply", hookDesc, null, null);
        post.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(post);

        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 1b. CobaltFuelRegistryImpl.get(ItemStack)
    // -------------------------------------------------------------------------
    static byte[] patchCobaltFuel(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cobalt_fuel")) return raw;
        MethodNode helper = findMethod(cn, "oalgo$resolveBurnTime", "(L" + ITEM_STACK + ";)I");
        if (helper == null) {
            helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$resolveBurnTime", "(L" + ITEM_STACK + ";)I", null, null);
            emitResolveBurnTimeBody(helper);
            cn.methods.add(helper);
        }
        MethodNode get = findMethod(cn, "get", "(L" + ITEM_STACK + ";)I");
        if (get == null) throw new IllegalStateException("PRECOND_FAIL: CobaltFuelRegistryImpl.get missing");
        clearMethod(get);
        get.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        get.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COBALT_FUEL, "oalgo$resolveBurnTime", "(L" + ITEM_STACK + ";)I", false));
        get.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn, "cobalt_fuel");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2a. InterfaceRender Reverse-Z depth (<clinit>)
    // -------------------------------------------------------------------------
    static byte[] patchInterfaceRender(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_reverse_z")) return raw;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("PRECOND_FAIL: InterfaceRender.<clinit> missing");
        int count = 0;
        for (AbstractInsnNode n : clinit.instructions) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && COMPARE_OP.equals(fi.owner)
                && "LESS_THAN_OR_EQUAL".equals(fi.name)) {
                fi.name = "GREATER_THAN_OR_EQUAL";
                count++;
            }
        }
        if (count != 10) {
            throw new IllegalStateException("PRECOND_FAIL: InterfaceRender.<clinit> LESS_THAN_OR_EQUAL count=" + count + " (expected 10)");
        }
        addMarker(cn, "iv_reverse_z");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2b. WrapperItemStack.getFurnaceFuelValue()
    // -------------------------------------------------------------------------
    static byte[] patchWrapperItemStack(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_fuel_value")) return raw;
        MethodNode helper = findMethod(cn, "oalgo$resolveBurnTime", "(L" + ITEM_STACK + ";)I");
        if (helper == null) {
            helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$resolveBurnTime", "(L" + ITEM_STACK + ";)I", null, null);
            emitResolveBurnTimeBody(helper);
            cn.methods.add(helper);
        }
        MethodNode m = findMethod(cn, "getFurnaceFuelValue", "()I");
        if (m == null) throw new IllegalStateException("PRECOND_FAIL: WrapperItemStack.getFurnaceFuelValue missing");
        clearMethod(m);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, WRAPPER_STACK, "stack", "L" + ITEM_STACK + ";"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WRAPPER_STACK, "oalgo$resolveBurnTime", "(L" + ITEM_STACK + ";)I", false));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn, "iv_fuel_value");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2c. BuilderGUI.mouseClicked SDL3 -> MTS/GLFW remap
    // -------------------------------------------------------------------------
    static byte[] patchBuilderGUI(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_sdl3_mouse")) return raw;
        // static int oalgo$sdlToMtsButton(int b): 1->0, 2->2, 3->1, >3->b-1, else->-1
        MethodNode remap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sdlToMtsButton", "(I)I", null, null);
        InsnList rl = remap.instructions;
        LabelNode lC2 = new LabelNode();
        LabelNode lC3 = new LabelNode();
        LabelNode lGt3 = new LabelNode();
        LabelNode lNeg = new LabelNode();
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new InsnNode(Opcodes.ICONST_1));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lC2));
        rl.add(new InsnNode(Opcodes.ICONST_0));
        rl.add(new InsnNode(Opcodes.IRETURN));
        rl.add(lC2);
        rl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new InsnNode(Opcodes.ICONST_2));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lC3));
        rl.add(new InsnNode(Opcodes.ICONST_2));
        rl.add(new InsnNode(Opcodes.IRETURN));
        rl.add(lC3);
        rl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new InsnNode(Opcodes.ICONST_3));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lGt3));
        rl.add(new InsnNode(Opcodes.ICONST_1));
        rl.add(new InsnNode(Opcodes.IRETURN));
        rl.add(lGt3);
        rl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new InsnNode(Opcodes.ICONST_3));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNeg));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new InsnNode(Opcodes.ICONST_1));
        rl.add(new InsnNode(Opcodes.ISUB));
        rl.add(new InsnNode(Opcodes.IRETURN));
        rl.add(lNeg);
        rl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        rl.add(new InsnNode(Opcodes.ICONST_M1));
        rl.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(remap);

        MethodNode mc = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        if (mc == null) throw new IllegalStateException("PRECOND_FAIL: BuilderGUI.mouseClicked missing");
        int patched = 0;
        for (AbstractInsnNode n = mc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/client/input/MouseButtonEvent".equals(mi.owner)
                && "button".equals(mi.name)
                && "()I".equals(mi.desc)) {
                AbstractInsnNode next = n.getNext();
                if (next instanceof MethodInsnNode mi2
                    && "minecrafttransportsimulator/guis/components/GUIComponentTextBox".equals(mi2.owner)
                    && "handleMouseClicked".equals(mi2.name)
                    && "(I)Z".equals(mi2.desc)) {
                    mc.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, IV_BUILDER_GUI, "oalgo$sdlToMtsButton", "(I)I", false));
                    patched++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("PRECOND_FAIL: BuilderGUI.mouseClicked remap count=" + patched);
        }
        addMarker(cn, "iv_sdl3_mouse");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2d. EntityMixin (IV) thread-safe collision shape cache
    // -------------------------------------------------------------------------
    static byte[] patchIvEntityMixin(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_collision_sync")) return raw;

        // private static synchronized VoxelShape mts$getOrCreateVehicleShape(long gameTime, BoundingBox box)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "mts$getOrCreateVehicleShape",
            "(JL" + MTS_BBOX + ";)L" + VOXEL_SHAPE + ";",
            null, null);
        InsnList hl = helper.instructions;
        LabelNode lSameTick = new LabelNode();
        LabelNode lHit = new LabelNode();
        // locals: 0-1=gameTime, 2=box, 3=shape
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, IV_ENTITY_MIXIN, "mts$vehicleCollisionShapeCacheTick", "J"));
        hl.add(new VarInsnNode(Opcodes.LLOAD, 0));
        hl.add(new InsnNode(Opcodes.LCMP));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lSameTick));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, IV_ENTITY_MIXIN, "mts$vehicleCollisionShapeCache", "Ljava/util/Map;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        hl.add(new VarInsnNode(Opcodes.LLOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.PUTSTATIC, IV_ENTITY_MIXIN, "mts$vehicleCollisionShapeCacheTick", "J"));
        hl.add(lSameTick);
        hl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, MTS_BBOX}, 0, new Object[]{}));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, IV_ENTITY_MIXIN, "mts$vehicleCollisionShapeCache", "Ljava/util/Map;"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, VOXEL_SHAPE));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IV_WRAPPER_WORLD, "convert", "(L" + MTS_BBOX + ";)L" + MC_AABB + ";", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_SHAPES, "create", "(L" + MC_AABB + ";)L" + VOXEL_SHAPE + ";", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, IV_ENTITY_MIXIN, "mts$vehicleCollisionShapeCache", "Ljava/util/Map;"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(lHit);
        hl.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, MTS_BBOX, VOXEL_SHAPE}, 0, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        MethodNode wrap = null;
        for (MethodNode mn : cn.methods) {
            if ("wrap_getEntityCollisions".equals(mn.name)) { wrap = mn; break; }
        }
        if (wrap == null) throw new IllegalStateException("PRECOND_FAIL: EntityMixin.wrap_getEntityCollisions missing");

        // 1. Neutralize the unsynchronized tick-check clear (GETSTATIC tick; LLOAD 7; LCMP; IFEQ target; ...; PUTSTATIC tick)
        int cleared = 0;
        for (AbstractInsnNode n = wrap.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && IV_ENTITY_MIXIN.equals(fi.owner)
                && "mts$vehicleCollisionShapeCacheTick".equals(fi.name)) {
                AbstractInsnNode a1 = fi.getNext();
                AbstractInsnNode a2 = a1 != null ? a1.getNext() : null;
                AbstractInsnNode a3 = a2 != null ? a2.getNext() : null;
                if (a1 instanceof VarInsnNode l && l.getOpcode() == Opcodes.LLOAD && l.var == 7
                    && a2 != null && a2.getOpcode() == Opcodes.LCMP
                    && a3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    // Replace the entire tick-clear sequence up to j.label with a direct GOTO to j.label
                    AbstractInsnNode cur = fi;
                    wrap.instructions.insertBefore(fi, new JumpInsnNode(Opcodes.GOTO, j.label));
                    while (cur != null && cur != j.label) {
                        AbstractInsnNode nxt = cur.getNext();
                        if (!(cur instanceof LabelNode) && !(cur instanceof FrameNode) && !(cur instanceof LineNumberNode)) {
                            wrap.instructions.remove(cur);
                        }
                        cur = nxt;
                    }
                    cleared++;
                    break;
                }
            }
        }
        if (cleared != 1) throw new IllegalStateException("PRECOND_FAIL: EntityMixin tick-clear match=" + cleared);

        // 2. Replace GETSTATIC cache; ALOAD 12; INVOKEDYNAMIC apply; INVOKEINTERFACE Map.computeIfAbsent; CHECKCAST VoxelShape
        //    with LLOAD 7; ALOAD 12; INVOKESTATIC EntityMixin.mts$getOrCreateVehicleShape
        int replaced = 0;
        for (AbstractInsnNode n = wrap.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && IV_ENTITY_MIXIN.equals(fi.owner)
                && "mts$vehicleCollisionShapeCache".equals(fi.name)) {
                AbstractInsnNode a1 = fi.getNext();
                AbstractInsnNode a2 = a1 != null ? a1.getNext() : null;
                AbstractInsnNode a3 = a2 != null ? a2.getNext() : null;
                if (a1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 12
                    && a2 instanceof InvokeDynamicInsnNode
                    && a3 instanceof MethodInsnNode mi && "computeIfAbsent".equals(mi.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.LLOAD, 7));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 12));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IV_ENTITY_MIXIN,
                        "mts$getOrCreateVehicleShape", "(JL" + MTS_BBOX + ";)L" + VOXEL_SHAPE + ";", false));
                    wrap.instructions.insertBefore(fi, rep);
                    wrap.instructions.remove(fi);
                    wrap.instructions.remove(a1);
                    wrap.instructions.remove(a2);
                    wrap.instructions.remove(a3);
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) throw new IllegalStateException("PRECOND_FAIL: EntityMixin computeIfAbsent match=" + replaced);

        addMarker(cn, "iv_collision_sync");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2e. BuilderTileEntityFluidTank + OalgoFluidJournal
    // -------------------------------------------------------------------------
    static byte[] buildFluidJournal() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, FLUID_JOURNAL_CLS, null, SNAPSHOT_JOURNAL, null);
        cn.fields.add(new FieldNode(Opcodes.ACC_FINAL, "tank", "L" + MTS_FLUID_TANK + ";", null, null));

        MethodNode init = new MethodNode(0, "<init>", "(L" + MTS_FLUID_TANK + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SNAPSHOT_JOURNAL, "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, FLUID_JOURNAL_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // createSnapshot() -> Object[]{tank.getFluid(), tank.getFluidMod(), Double.valueOf(tank.getFluidLevel())}
        MethodNode snap = new MethodNode(Opcodes.ACC_PROTECTED, "createSnapshot", "()Ljava/lang/Object;", null, null);
        InsnList sl = snap.instructions;
        sl.add(new InsnNode(Opcodes.ICONST_3));
        sl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_JOURNAL_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_FLUID_TANK, "getFluid", "()Ljava/lang/String;", false));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_JOURNAL_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_FLUID_TANK, "getFluidMod", "()Ljava/lang/String;", false));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new InsnNode(Opcodes.DUP));
        sl.add(new InsnNode(Opcodes.ICONST_2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_JOURNAL_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_FLUID_TANK, "getFluidLevel", "()D", false));
        sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(snap);

        // revertToSnapshot(Object)
        MethodNode rev = new MethodNode(Opcodes.ACC_PROTECTED, "revertToSnapshot", "(Ljava/lang/Object;)V", null, null);
        InsnList rl = rev.instructions;
        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/Object;"));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_JOURNAL_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new InsnNode(Opcodes.ICONST_0));
        rl.add(new InsnNode(Opcodes.AALOAD));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new InsnNode(Opcodes.ICONST_1));
        rl.add(new InsnNode(Opcodes.AALOAD));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new InsnNode(Opcodes.ICONST_2));
        rl.add(new InsnNode(Opcodes.AALOAD));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_FLUID_TANK, "manuallySet", "(Ljava/lang/String;Ljava/lang/String;D)V", false));
        rl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(rev);

        return writeClass(cn);
    }

    static byte[] patchFluidTank(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_fluid_tx")) return raw;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$fluidJournal", "L" + FLUID_JOURNAL_CLS + ";", null, null));

        // private void oalgo$updateSnapshot(TransactionContext tx)
        MethodNode upd = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$updateSnapshot", "(L" + TX_CONTEXT + ";)V", null, null);
        InsnList ul = upd.instructions;
        LabelNode lEnd = new LabelNode();
        LabelNode lCreate = new LabelNode();
        LabelNode lCall = new LabelNode();
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "oalgo$fluidJournal", "L" + FLUID_JOURNAL_CLS + ";"));
        ul.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "oalgo$fluidJournal", "L" + FLUID_JOURNAL_CLS + ";"));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_JOURNAL_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        ul.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCall));
        ul.add(lCreate);
        ul.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FLUID_TANK_CLS, TX_CONTEXT}, 0, new Object[]{}));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new TypeInsnNode(Opcodes.NEW, FLUID_JOURNAL_CLS));
        ul.add(new InsnNode(Opcodes.DUP));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        ul.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FLUID_JOURNAL_CLS, "<init>", "(L" + MTS_FLUID_TANK + ";)V", false));
        ul.add(new FieldInsnNode(Opcodes.PUTFIELD, FLUID_TANK_CLS, "oalgo$fluidJournal", "L" + FLUID_JOURNAL_CLS + ";"));
        ul.add(lCall);
        ul.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FLUID_TANK_CLS, TX_CONTEXT}, 0, new Object[]{}));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "oalgo$fluidJournal", "L" + FLUID_JOURNAL_CLS + ";"));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SNAPSHOT_JOURNAL, "updateSnapshots", "(L" + TX_CONTEXT + ";)V", false));
        ul.add(lEnd);
        ul.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FLUID_TANK_CLS, TX_CONTEXT}, 0, new Object[]{}));
        ul.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(upd);

        // Patch insert & extract to snapshot before fill/drain
        String txDesc = "(IL" + FLUID_RESOURCE + ";IL" + TX_CONTEXT + ";)I";
        for (String mname : new String[]{"insert", "extract"}) {
            MethodNode m = findMethod(cn, mname, txDesc);
            if (m == null) throw new IllegalStateException("PRECOND_FAIL: BuilderTileEntityFluidTank." + mname + " missing");
            int hits = 0;
            String target = mname.equals("insert") ? "fill" : "drain";
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && MTS_FLUID_TANK.equals(mi.owner)
                    && target.equals(mi.name)
                    && "(Ljava/lang/String;Ljava/lang/String;DZ)D".equals(mi.desc)) {
                    // Snapshot right at method entry (safe before calling fill/drain if tank != null && index == 0 && !resource.isEmpty() && amount > 0)
                    InsnList guard = new InsnList();
                    LabelNode lSkip = new LabelNode();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    guard.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_RESOURCE, "isEmpty", "()Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    guard.add(new JumpInsnNode(Opcodes.IFLE, lSkip));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_TANK_CLS, "oalgo$updateSnapshot", "(L" + TX_CONTEXT + ";)V", false));
                    guard.add(lSkip);
                    guard.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLUID_TANK_CLS, Opcodes.INTEGER, FLUID_RESOURCE, Opcodes.INTEGER, TX_CONTEXT}, 0, new Object[]{}));
                    m.instructions.insert(guard);
                    hits++;
                    break;
                }
            }
            if (hits != 1) throw new IllegalStateException("PRECOND_FAIL: FluidTank." + mname + " target=" + hits);
        }

        // Fix getResource(0) to match fluidMod (namespace) as well as path
        MethodNode getRes = findMethod(cn, "getResource", "(I)L" + FLUID_RESOURCE + ";");
        if (getRes == null) throw new IllegalStateException("PRECOND_FAIL: BuilderTileEntityFluidTank.getResource missing");
        clearMethod(getRes);
        // BuiltInRegistries.FLUID.keySet() loop matching (mod empty/wildcard/equals namespace) && path equals fluid
        InsnList gl = getRes.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lMatchMod = new LabelNode();
        // locals: 0=this, 1=index, 2=fluidName, 3=fluidMod, 4=it, 5=key, 6=fluid
        gl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_FLUID_TANK, "getFluid", "()Ljava/lang/String;", false));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        gl.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gl.add(new FieldInsnNode(Opcodes.GETFIELD, FLUID_TANK_CLS, "tank", "L" + MTS_FLUID_TANK + ";"));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_FLUID_TANK, "getFluidMod", "()Ljava/lang/String;", false));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "FLUID", "Lnet/minecraft/core/DefaultedRegistry;"));
        gl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "keySet", "()Ljava/util/Set;", true));
        gl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        gl.add(lLoop);
        gl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLUID_TANK_CLS, Opcodes.INTEGER, "java/lang/String", "java/lang/String", "java/util/Iterator"}, 0, new Object[]{}));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        gl.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        gl.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        gl.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, lMatchMod));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        gl.add(new JumpInsnNode(Opcodes.IFNE, lMatchMod));
        gl.add(new LdcInsnNode("wildcard"));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        gl.add(new JumpInsnNode(Opcodes.IFNE, lMatchMod));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        gl.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        gl.add(lMatchMod);
        gl.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{FLUID_TANK_CLS, Opcodes.INTEGER, "java/lang/String", "java/lang/String", "java/util/Iterator", IDENTIFIER}, 0, new Object[]{}));
        gl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "FLUID", "Lnet/minecraft/core/DefaultedRegistry;"));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getValue", "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true));
        gl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/Fluid"));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 6));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUID_RESOURCE, "of", "(Lnet/minecraft/world/level/material/Fluid;)L" + FLUID_RESOURCE + ";", false));
        gl.add(new InsnNode(Opcodes.ARETURN));
        gl.add(lNext);
        gl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLUID_TANK_CLS, Opcodes.INTEGER, "java/lang/String", "java/lang/String", "java/util/Iterator"}, 0, new Object[]{}));
        gl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        gl.add(lEmpty);
        gl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FLUID_TANK_CLS, Opcodes.INTEGER}, 0, new Object[]{}));
        gl.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_RESOURCE, "EMPTY", "L" + FLUID_RESOURCE + ";"));
        gl.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn, "iv_fluid_tx");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2f. BuilderTileEntityEnergyCharger + OalgoEnergyJournal
    // -------------------------------------------------------------------------
    static byte[] buildEnergyJournal() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, CHARGER_JOURNAL_CLS, null, SNAPSHOT_JOURNAL, null);
        cn.fields.add(new FieldNode(Opcodes.ACC_FINAL, "owner", "L" + CHARGER_CLS + ";", null, null));

        MethodNode init = new MethodNode(0, "<init>", "(L" + CHARGER_CLS + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SNAPSHOT_JOURNAL, "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CHARGER_JOURNAL_CLS, "owner", "L" + CHARGER_CLS + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode snap = new MethodNode(Opcodes.ACC_PROTECTED, "createSnapshot", "()Ljava/lang/Object;", null, null);
        snap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        snap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_JOURNAL_CLS, "owner", "L" + CHARGER_CLS + ";"));
        snap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_CLS, "buffer", "I"));
        snap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        snap.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(snap);

        MethodNode rev = new MethodNode(Opcodes.ACC_PROTECTED, "revertToSnapshot", "(Ljava/lang/Object;)V", null, null);
        rev.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rev.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_JOURNAL_CLS, "owner", "L" + CHARGER_CLS + ";"));
        rev.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rev.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        rev.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        rev.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CHARGER_CLS, "buffer", "I"));
        rev.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(rev);

        return writeClass(cn);
    }

    static byte[] patchEnergyCharger(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_energy_tx")) return raw;
        FieldNode buf = findField(cn, "buffer");
        if (buf == null) throw new IllegalStateException("PRECOND_FAIL: BuilderTileEntityEnergyCharger.buffer missing");
        buf.access &= ~Opcodes.ACC_PRIVATE; // package-private for OalgoEnergyJournal
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$energyJournal", "L" + CHARGER_JOURNAL_CLS + ";", null, null));

        MethodNode ins = findMethod(cn, "insert", "(IL" + TX_CONTEXT + ";)I");
        if (ins == null) throw new IllegalStateException("PRECOND_FAIL: BuilderTileEntityEnergyCharger.insert missing");
        clearMethod(ins);
        InsnList il = ins.instructions;
        LabelNode lZero = new LabelNode();
        LabelNode lHaveJ = new LabelNode();
        LabelNode lNoTx = new LabelNode();
        // locals: 0=this, 1=amount, 2=tx, 3=toStore
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_CLS, "buffer", "I"));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoTx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_CLS, "oalgo$energyJournal", "L" + CHARGER_JOURNAL_CLS + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveJ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, CHARGER_JOURNAL_CLS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHARGER_JOURNAL_CLS, "<init>", "(L" + CHARGER_CLS + ";)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CHARGER_CLS, "oalgo$energyJournal", "L" + CHARGER_JOURNAL_CLS + ";"));
        il.add(lHaveJ);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{CHARGER_CLS, Opcodes.INTEGER, TX_CONTEXT, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_CLS, "oalgo$energyJournal", "L" + CHARGER_JOURNAL_CLS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SNAPSHOT_JOURNAL, "updateSnapshots", "(L" + TX_CONTEXT + ";)V", false));
        il.add(lNoTx);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{CHARGER_CLS, Opcodes.INTEGER, TX_CONTEXT, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CHARGER_CLS, "buffer", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CHARGER_CLS, "buffer", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CHARGER_CLS, Opcodes.INTEGER, TX_CONTEXT}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        addMarker(cn, "iv_energy_tx");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 2g. BuilderTileEntityInventoryContainer + OalgoInvJournal
    // -------------------------------------------------------------------------
    static byte[] buildInvJournal() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, INV_JOURNAL_CLS, null, SNAPSHOT_JOURNAL, null);
        cn.fields.add(new FieldNode(Opcodes.ACC_FINAL, "inv", "L" + MTS_INV + ";", null, null));

        MethodNode init = new MethodNode(0, "<init>", "(L" + MTS_INV + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SNAPSHOT_JOURNAL, "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, INV_JOURNAL_CLS, "inv", "L" + MTS_INV + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // createSnapshot() -> ItemStack[] copy of all slots
        MethodNode snap = new MethodNode(Opcodes.ACC_PROTECTED, "createSnapshot", "()Ljava/lang/Object;", null, null);
        InsnList sl = snap.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        // locals: 0=this, 1=size, 2=arr, 3=i
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, INV_JOURNAL_CLS, "inv", "L" + MTS_INV + ";"));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "getSize", "()I", false));
        sl.add(new VarInsnNode(Opcodes.ISTORE, 1));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sl.add(new TypeInsnNode(Opcodes.ANEWARRAY, ITEM_STACK));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        sl.add(lLoop);
        sl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{INV_JOURNAL_CLS, Opcodes.INTEGER, "[L" + ITEM_STACK + ";", Opcodes.INTEGER}, 0, new Object[]{}));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, INV_JOURNAL_CLS, "inv", "L" + MTS_INV + ";"));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "getStack", "(I)L" + IWRAPPER_STACK + ";", false));
        sl.add(new TypeInsnNode(Opcodes.CHECKCAST, WRAPPER_STACK));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, WRAPPER_STACK, "stack", "L" + ITEM_STACK + ";"));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        sl.add(new InsnNode(Opcodes.AASTORE));
        sl.add(new IincInsnNode(3, 1));
        sl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        sl.add(lDone);
        sl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{INV_JOURNAL_CLS, Opcodes.INTEGER, "[L" + ITEM_STACK + ";", Opcodes.INTEGER}, 0, new Object[]{}));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(snap);

        // revertToSnapshot(Object)
        MethodNode rev = new MethodNode(Opcodes.ACC_PROTECTED, "revertToSnapshot", "(Ljava/lang/Object;)V", null, null);
        InsnList rl = rev.instructions;
        LabelNode rLoop = new LabelNode();
        LabelNode rDone = new LabelNode();
        // locals: 0=this, 1=obj, 2=arr, 3=i
        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + ITEM_STACK + ";"));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        rl.add(new InsnNode(Opcodes.ICONST_0));
        rl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        rl.add(rLoop);
        rl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{INV_JOURNAL_CLS, "java/lang/Object", "[L" + ITEM_STACK + ";", Opcodes.INTEGER}, 0, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, rDone));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new FieldInsnNode(Opcodes.GETFIELD, INV_JOURNAL_CLS, "inv", "L" + MTS_INV + ";"));
        rl.add(new TypeInsnNode(Opcodes.NEW, WRAPPER_STACK));
        rl.add(new InsnNode(Opcodes.DUP));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new InsnNode(Opcodes.AALOAD));
        rl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WRAPPER_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "setStack", "(L" + IWRAPPER_STACK + ";I)V", false));
        rl.add(new IincInsnNode(3, 1));
        rl.add(new JumpInsnNode(Opcodes.GOTO, rLoop));
        rl.add(rDone);
        rl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{INV_JOURNAL_CLS, "java/lang/Object", "[L" + ITEM_STACK + ";", Opcodes.INTEGER}, 0, new Object[]{}));
        rl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(rev);

        return writeClass(cn);
    }

    static byte[] patchInvContainer(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iv_inv_tx")) return raw;
        if (findField(cn, "inventory") == null) {
            throw new IllegalStateException("PRECOND_FAIL: BuilderTileEntityInventoryContainer.inventory missing");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$invJournal", "L" + INV_JOURNAL_CLS + ";", null, null));

        // private void oalgo$updateSnapshot(TransactionContext tx)
        MethodNode upd = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$updateSnapshot", "(L" + TX_CONTEXT + ";)V", null, null);
        InsnList ul = upd.instructions;
        LabelNode lEnd = new LabelNode();
        LabelNode lCreate = new LabelNode();
        LabelNode lCall = new LabelNode();
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "oalgo$invJournal", "L" + INV_JOURNAL_CLS + ";"));
        ul.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "oalgo$invJournal", "L" + INV_JOURNAL_CLS + ";"));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, INV_JOURNAL_CLS, "inv", "L" + MTS_INV + ";"));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        ul.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCall));
        ul.add(lCreate);
        ul.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{INV_CLS, TX_CONTEXT}, 0, new Object[]{}));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new TypeInsnNode(Opcodes.NEW, INV_JOURNAL_CLS));
        ul.add(new InsnNode(Opcodes.DUP));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        ul.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, INV_JOURNAL_CLS, "<init>", "(L" + MTS_INV + ";)V", false));
        ul.add(new FieldInsnNode(Opcodes.PUTFIELD, INV_CLS, "oalgo$invJournal", "L" + INV_JOURNAL_CLS + ";"));
        ul.add(lCall);
        ul.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{INV_CLS, TX_CONTEXT}, 0, new Object[]{}));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ul.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "oalgo$invJournal", "L" + INV_JOURNAL_CLS + ";"));
        ul.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ul.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SNAPSHOT_JOURNAL, "updateSnapshots", "(L" + TX_CONTEXT + ";)V", false));
        ul.add(lEnd);
        ul.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{INV_CLS, TX_CONTEXT}, 0, new Object[]{}));
        ul.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(upd);

        // insert(int index, ItemResource resource, int amount, TransactionContext tx)
        String txDesc = "(IL" + ITEM_RESOURCE + ";IL" + TX_CONTEXT + ";)I";
        MethodNode ins = findMethod(cn, "insert", txDesc);
        if (ins == null) throw new IllegalStateException("PRECOND_FAIL: InvContainer.insert missing");
        clearMethod(ins);
        InsnList il = ins.instructions;
        LabelNode iZero = new LabelNode();
        LabelNode iNotEmpty = new LabelNode();
        // locals: 0=this, 1=index, 2=resource, 3=amount, 4=tx, 5=existing, 6=template, 7=added, 8=copy
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, iZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, iZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLE, iZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, iZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "getSize", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, iZero));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "getStack", "(I)L" + IWRAPPER_STACK + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WRAPPER_STACK));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, WRAPPER_STACK, "stack", "L" + ITEM_STACK + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "toStack", "(I)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, iNotEmpty));
        // empty slot: clamp to template.getMaxStackSize()
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getMaxStackSize", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, iZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV_CLS, "oalgo$updateSnapshot", "(L" + TX_CONTEXT + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, WRAPPER_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "toStack", "(I)L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WRAPPER_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "setStack", "(L" + IWRAPPER_STACK + ";I)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IRETURN));

        // non-empty slot: check same item + components, copy instead of mutating in-place
        il.add(iNotEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{INV_CLS, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, TX_CONTEXT, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, iZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getMaxStackSize", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, iZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV_CLS, "oalgo$updateSnapshot", "(L" + TX_CONTEXT + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "setCount", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, WRAPPER_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WRAPPER_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "setStack", "(L" + IWRAPPER_STACK + ";I)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(iZero);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{INV_CLS, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, TX_CONTEXT}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // extract(int index, ItemResource resource, int amount, TransactionContext tx)
        MethodNode ext = findMethod(cn, "extract", txDesc);
        if (ext == null) throw new IllegalStateException("PRECOND_FAIL: InvContainer.extract missing");
        clearMethod(ext);
        InsnList el = ext.instructions;
        LabelNode eZero = new LabelNode();
        LabelNode eSetEmpty = new LabelNode();
        // locals: 0=this, 1=index, 2=resource, 3=amount, 4=tx, 5=stack, 6=extracted, 7=copy
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        el.add(new JumpInsnNode(Opcodes.IFNULL, eZero));
        el.add(new VarInsnNode(Opcodes.ALOAD, 2));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
        el.add(new JumpInsnNode(Opcodes.IFNE, eZero));
        el.add(new VarInsnNode(Opcodes.ILOAD, 3));
        el.add(new JumpInsnNode(Opcodes.IFLE, eZero));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new JumpInsnNode(Opcodes.IFLT, eZero));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "getSize", "()I", false));
        el.add(new JumpInsnNode(Opcodes.IF_ICMPGE, eZero));

        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "getStack", "(I)L" + IWRAPPER_STACK + ";", false));
        el.add(new TypeInsnNode(Opcodes.CHECKCAST, WRAPPER_STACK));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, WRAPPER_STACK, "stack", "L" + ITEM_STACK + ";"));
        el.add(new VarInsnNode(Opcodes.ASTORE, 5));

        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        el.add(new JumpInsnNode(Opcodes.IFNE, eZero));
        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new VarInsnNode(Opcodes.ALOAD, 2));
        el.add(new InsnNode(Opcodes.ICONST_1));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "toStack", "(I)L" + ITEM_STACK + ";", false));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
        el.add(new JumpInsnNode(Opcodes.IFEQ, eZero));

        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 3));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        el.add(new VarInsnNode(Opcodes.ISTORE, 6));
        el.add(new VarInsnNode(Opcodes.ILOAD, 6));
        el.add(new JumpInsnNode(Opcodes.IFLE, eZero));

        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ALOAD, 4));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV_CLS, "oalgo$updateSnapshot", "(L" + TX_CONTEXT + ";)V", false));

        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 6));
        el.add(new InsnNode(Opcodes.ISUB));
        el.add(new JumpInsnNode(Opcodes.IFLE, eSetEmpty));

        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        el.add(new VarInsnNode(Opcodes.ASTORE, 7));
        el.add(new VarInsnNode(Opcodes.ALOAD, 7));
        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 6));
        el.add(new InsnNode(Opcodes.ISUB));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "setCount", "(I)V", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        el.add(new TypeInsnNode(Opcodes.NEW, WRAPPER_STACK));
        el.add(new InsnNode(Opcodes.DUP));
        el.add(new VarInsnNode(Opcodes.ALOAD, 7));
        el.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WRAPPER_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "setStack", "(L" + IWRAPPER_STACK + ";I)V", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 6));
        el.add(new InsnNode(Opcodes.IRETURN));

        el.add(eSetEmpty);
        el.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{INV_CLS, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, TX_CONTEXT, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{}));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, INV_CLS, "inventory", "L" + MTS_INV + ";"));
        el.add(new TypeInsnNode(Opcodes.NEW, WRAPPER_STACK));
        el.add(new InsnNode(Opcodes.DUP));
        el.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        el.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WRAPPER_STACK, "<init>", "(L" + ITEM_STACK + ";)V", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MTS_INV, "setStack", "(L" + IWRAPPER_STACK + ";I)V", false));
        el.add(new VarInsnNode(Opcodes.ILOAD, 6));
        el.add(new InsnNode(Opcodes.IRETURN));

        el.add(eZero);
        el.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{INV_CLS, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, TX_CONTEXT}, 0, new Object[]{}));
        el.add(new InsnNode(Opcodes.ICONST_0));
        el.add(new InsnNode(Opcodes.IRETURN));

        addMarker(cn, "iv_inv_tx");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 3a. EurekaCompat264.getFuelBurnTime(ItemStack)
    // -------------------------------------------------------------------------
    static byte[] patchEurekaCompat(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "eureka_fuel")) return raw;
        MethodNode m = findMethod(cn, "getFuelBurnTime", "(L" + ITEM_STACK + ";)I");
        if (m == null) throw new IllegalStateException("PRECOND_FAIL: EurekaCompat264.getFuelBurnTime missing");
        emitResolveBurnTimeBody(m);
        addMarker(cn, "eureka_fuel");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 3b. ChunkMapAccessor.callDropChunk -> public static + ChunkManagement caller
    // -------------------------------------------------------------------------
    static byte[] patchChunkMapAccessor(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode m = findMethod(cn, "callDropChunk", "(L" + SERVER_PLAYER + ";L" + CHUNK_POS + ";)V");
        if (m == null) throw new IllegalStateException("PRECOND_FAIL: ChunkMapAccessor.callDropChunk missing");
        if ((m.access & Opcodes.ACC_STATIC) != 0 && (m.access & Opcodes.ACC_ABSTRACT) == 0) {
            return raw;
        }
        m.access = (m.access & ~Opcodes.ACC_ABSTRACT) | Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC;
        clearMethod(m);
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/AssertionError"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/AssertionError", "<init>", "()V", false));
        m.instructions.add(new InsnNode(Opcodes.ATHROW));
        // Do NOT add a private field to an interface (JVMS illegal modifier 0x101A).
        return writeClass(cn);
    }

    static byte[] patchChunkManagement(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "static_drop_chunk")) {
            // Upgrade prior v25 output that emitted Methodref (itf=false) for interface ChunkMapAccessor.
            int fixed = 0;
            int total = 0;
            for (MethodNode mn : cn.methods) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                        && CHUNK_MAP_ACCESSOR.equals(mi.owner)
                        && "callDropChunk".equals(mi.name)
                        && ("(L" + SERVER_PLAYER + ";L" + CHUNK_POS + ";)V").equals(mi.desc)
                        && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                        total++;
                        if (!mi.itf) {
                            mi.itf = true;
                            fixed++;
                        }
                    }
                }
            }
            if (total != 1) {
                throw new IllegalStateException("PRECOND_FAIL: ChunkManagement static callDropChunk count=" + total);
            }
            return fixed == 0 ? raw : writeClass(cn);
        }
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && CHUNK_MAP_ACCESSOR.equals(mi.owner)
                    && "callDropChunk".equals(mi.name)
                    && ("(L" + SERVER_PLAYER + ";L" + CHUNK_POS + ";)V").equals(mi.desc)
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE) {
                    // Walk back over real instructions (skipping LineNumberNode/LabelNode/FrameNode)
                    // expected: CHECKCAST ChunkMapAccessor, ALOAD player, ALOAD pos, INVOKEINTERFACE
                    AbstractInsnNode p = n.getPrevious();
                    while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) p = p.getPrevious();
                    AbstractInsnNode pPos = p;
                    p = p != null ? p.getPrevious() : null;
                    while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) p = p.getPrevious();
                    AbstractInsnNode pPlayer = p;
                    p = p != null ? p.getPrevious() : null;
                    while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) p = p.getPrevious();
                    AbstractInsnNode pCast = p;
                    if (!(pPos instanceof VarInsnNode && pPlayer instanceof VarInsnNode
                        && pCast instanceof TypeInsnNode tc && tc.getOpcode() == Opcodes.CHECKCAST && CHUNK_MAP_ACCESSOR.equals(tc.desc))) {
                        throw new IllegalStateException("PRECOND_FAIL: unexpected bytecode before callDropChunk");
                    }
                    mn.instructions.set(pCast, new InsnNode(Opcodes.POP));
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    // ChunkMapAccessor is an interface: INVOKESTATIC must use InterfaceMethodref (itf=true) to avoid ICCE.
                    mi.itf = true;
                    patched++;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("PRECOND_FAIL: ChunkManagement callDropChunk count=" + patched);
        addMarker(cn, "static_drop_chunk");
        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 3c. FireMixin try/finally + early return on water + isLoaded guard
    // -------------------------------------------------------------------------
    static byte[] patchFireMixin(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "fire_mixin_safe")) return raw;

        // 1. Wrap fireTickMixin body in try/finally resetting isModifyingFireTick = false
        MethodNode ft = findMethod(cn, "fireTickMixin",
            "(Lnet/minecraft/world/level/block/state/BlockState;L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/util/RandomSource;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (ft == null) throw new IllegalStateException("PRECOND_FAIL: FireMixin.fireTickMixin missing");
        AbstractInsnNode setTrue = null;
        AbstractInsnNode setFalse = null;
        for (AbstractInsnNode n = ft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && FIRE_MIXIN.equals(fi.owner) && "isModifyingFireTick".equals(fi.name)) {
                if (setTrue == null) setTrue = n;
                else setFalse = n;
            }
        }
        if (setTrue == null || setFalse == null) throw new IllegalStateException("PRECOND_FAIL: FireMixin flag puts missing");
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        ft.instructions.insert(setTrue, lTryStart);
        AbstractInsnNode resetStart = setFalse.getPrevious(); // ICONST_0
        if (resetStart != null && resetStart.getPrevious() != null) resetStart = resetStart.getPrevious(); // ALOAD 0
        ft.instructions.insertBefore(resetStart, lTryEnd);
        InsnList handler = new InsnList();
        handler.add(lCatch);
        handler.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            FIRE_MIXIN,
            "net/minecraft/world/level/block/state/BlockState",
            SERVER_LEVEL,
            BLOCK_POS,
            "net/minecraft/util/RandomSource",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
        }, 1, new Object[]{"java/lang/Throwable"}));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 0));
        handler.add(new InsnNode(Opcodes.ICONST_0));
        handler.add(new FieldInsnNode(Opcodes.PUTFIELD, FIRE_MIXIN, "isModifyingFireTick", "Z"));
        handler.add(new InsnNode(Opcodes.ATHROW));
        ft.instructions.add(handler);
        ft.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        // 2. lambda$fireTickMixin$0: return after removeBlock(pos, false) & guard getIgniteOdds with isLoaded(mutableBlockPos)
        MethodNode lam = null;
        for (MethodNode mn : cn.methods) {
            if ("lambda$fireTickMixin$0".equals(mn.name)) { lam = mn; break; }
        }
        if (lam == null) throw new IllegalStateException("PRECOND_FAIL: FireMixin.lambda$fireTickMixin$0 missing");

        int remPatched = 0;
        int loadGuarded = 0;
        LabelNode continueTarget = null;
        // Find the loop increment target (IINC 18, 1)
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode ii && ii.var == 18 && ii.incr == 1) {
                if (n.getPrevious() instanceof LabelNode ln) {
                    continueTarget = ln;
                } else {
                    continueTarget = new LabelNode();
                    lam.instructions.insertBefore(n, continueTarget);
                }
                break;
            }
        }
        if (continueTarget == null) throw new IllegalStateException("PRECOND_FAIL: FireMixin loop increment missing");

        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && SERVER_LEVEL.equals(mi.owner)
                && "removeBlock".equals(mi.name)
                && ("(L" + BLOCK_POS + ";Z)Z").equals(mi.desc)) {
                AbstractInsnNode pop = mi.getNext();
                if (pop != null && pop.getOpcode() == Opcodes.POP) {
                    lam.instructions.insert(pop, new InsnNode(Opcodes.RETURN));
                    remPatched++;
                }
            }
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/core/BlockPos$MutableBlockPos".equals(mi.owner)
                && "setWithOffset".equals(mi.name)) {
                AbstractInsnNode pop = mi.getNext();
                if (pop != null && pop.getOpcode() == Opcodes.POP) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 15));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, continueTarget));
                    lam.instructions.insert(pop, guard);
                    loadGuarded++;
                }
            }
        }
        if (remPatched != 1 || loadGuarded != 1) {
            throw new IllegalStateException("PRECOND_FAIL: FireMixin lambda rem=" + remPatched + " load=" + loadGuarded);
        }

        addMarker(cn, "fire_mixin_safe");
        return writeClass(cn);
    }
}
"""


def compile_java_patcher(work_dir: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    src = work_dir / "V25Slice09Patcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    out_cls = work_dir / "cls"
    out_cls.mkdir(parents=True, exist_ok=True)
    cmd = [javac, "--release", "21", "-cp", asm_cp, "-d", str(out_cls), str(src)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return java, f"{out_cls}{os.pathsep}{asm_cp}"


def patch_imm_mixin_json(raw: bytes) -> bytes:
    obj = json.loads(raw.decode("utf-8"))
    if obj.get("plugin") == "immersive_aircraft.mixin.ImmersiveAircraftMixinPlugin":
        return raw
    obj["plugin"] = "immersive_aircraft.mixin.ImmersiveAircraftMixinPlugin"
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def patch_lang_json(raw: bytes, additions: dict[str, str]) -> bytes:
    text = raw.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    obj = json.loads(text)
    changed = False
    for k, v in additions.items():
        if k not in obj:
            obj[k] = v
            changed = True
    if not changed:
        return raw
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").replace("\n", eol).encode("utf-8")


def rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    """Apply replacements and deterministically append sorted new entries."""
    if not additions:
        rewrite_jar_atomic(jar_path, replacements)
        return
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            existing = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in existing:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    existing.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = additions.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for name in sorted(additions):
                    if name in existing:
                        continue
                    out_info = zipfile.ZipInfo(name, date_time=ZIP_DT)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, additions[name])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def mode_for_jar(jar_path: Path) -> str | None:
    if jar_path.name == IMM_JAR:
        return "imm"
    if jar_path.name == IV_JAR:
        return "iv"
    if jar_path.name == VS2_JAR:
        return "vs2"
    return None


def target_entries(mode: str) -> tuple[list[str], list[str]]:
    if mode == "imm":
        return (
            ["immersive_aircraft/neoforge/cobalt/registration/CobaltFuelRegistryImpl.class"],
            ["immersive_aircraft/mixin/ImmersiveAircraftMixinPlugin.class"],
        )
    if mode == "iv":
        return (
            [
                "mcinterface261/InterfaceRender.class",
                "mcinterface261/WrapperItemStack.class",
                "mcinterface261/BuilderGUI.class",
                "mcinterface261/mixin/common/EntityMixin.class",
                "mcinterface261/BuilderTileEntityFluidTank.class",
                "mcinterface261/BuilderTileEntityEnergyCharger.class",
                "mcinterface261/BuilderTileEntityInventoryContainer.class",
            ],
            [
                "mcinterface261/BuilderTileEntityFluidTank$OalgoFluidJournal.class",
                "mcinterface261/BuilderTileEntityEnergyCharger$OalgoEnergyJournal.class",
                "mcinterface261/BuilderTileEntityInventoryContainer$OalgoInvJournal.class",
            ],
        )
    if mode == "vs2":
        return (
            [
                "org/valkyrienskies/eureka/compat264/EurekaCompat264.class",
                "org/valkyrienskies/mod/mixin/accessors/server/level/ChunkMapAccessor.class",
                "org/valkyrienskies/mod/common/world/ChunkManagement.class",
                "org/valkyrienskies/mod/forge/mixin/world/level/block/FireMixin.class",
            ],
            [],
        )
    raise ValueError(mode)


def process_jar(jar_path: Path, apply_changes: bool, java: str, cp: str, work_root: Path) -> int:
    mode = mode_for_jar(jar_path)
    if mode is None:
        raise ValueError(f"Unsupported jar name: {jar_path.name}")
    req_entries, new_entries = target_entries(mode)
    in_dir = work_root / f"in_{mode}"
    out_dir = work_root / f"out_{mode}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        znames = set(zf.namelist())
        for rel in req_entries + new_entries:
            if rel in znames:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        if mode == "imm":
            mj_raw = zf.read("immersive_aircraft.mixins.json")
            mj_new = patch_imm_mixin_json(mj_raw)
            if mj_new != mj_raw:
                replacements["immersive_aircraft.mixins.json"] = mj_new
            for lp, kv in IMM_MISSING_LANG.items():
                l_raw = zf.read(lp)
                l_new = patch_lang_json(l_raw, kv)
                if l_new != l_raw:
                    replacements[lp] = l_new

    r = subprocess.run([java, "-cp", cp, "V25Slice09Patcher", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(f"ERROR [{jar_path.name}]:\n{r.stdout}\n{r.stderr}\n")
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        znames = set(zf.namelist())
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            data = p.read_bytes()
            if rel in znames:
                replacements[rel] = data
            else:
                additions[rel] = data

    total = len(replacements) + len(additions)
    if total == 0:
        print(f"OK {jar_path.name} (already patched)")
        return 0
    if not apply_changes:
        print(f"NEEDS_PATCH {jar_path.name}: replace={sorted(replacements)} add={sorted(additions)}")
        return 1
    rewrite_jar_with_additions(jar_path, replacements, additions)
    verify_zip_integrity(jar_path)
    print(f"PATCHED {jar_path.name}: replace={len(replacements)} add={len(additions)} sha256={sha256_file(jar_path)}")
    return 0


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "META-INF/jarjar/metadata.json" not in names:
            return bad
        meta = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8"))
        for entry in meta.get("jars", []):
            p = entry.get("path", "")
            if p not in names:
                bad.append(f"MISSING:{p}")
                continue
            try:
                with zipfile.ZipFile(io.BytesIO(zf.read(p)), "r") as nz:
                    tz = nz.testzip()
                    if tz is not None:
                        bad.append(f"CORRUPT:{p}:{tz}")
            except Exception as exc:
                bad.append(f"ERR:{p}:{exc}")
    return bad


def resolve_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            for name in KNOWN_JARS:
                cand = p / name
                if cand.exists() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand)
        elif p.exists() and mode_for_jar(p) is not None and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(p)
        else:
            raise FileNotFoundError(f"Target not found or unsupported: {raw}")
    if not found:
        raise FileNotFoundError("No target Slice 09 jars found")
    return found


def run_self_test(jars: list[Path], java: str, cp: str, work_root: Path) -> int:
    ok_all = True
    for orig in jars:
        mode = mode_for_jar(orig)
        assert mode is not None
        tdir = work_root / f"selftest_{mode}"
        tdir.mkdir(parents=True, exist_ok=True)
        copy1 = tdir / f"a_{orig.name}"
        copy2 = tdir / f"b_{orig.name}"
        # Give copies exact original filename so mode_for_jar matches
        c1_dir = tdir / "c1"
        c2_dir = tdir / "c2"
        neg_dir = tdir / "neg"
        for d in (c1_dir, c2_dir, neg_dir):
            d.mkdir(parents=True, exist_ok=True)
        c1 = c1_dir / orig.name
        c2 = c2_dir / orig.name
        neg = neg_dir / orig.name
        shutil.copy2(orig, c1)
        shutil.copy2(orig, c2)
        shutil.copy2(orig, neg)

        rc1 = process_jar(c1, True, java, cp, work_root / f"st1_{mode}")
        sha1 = sha256_file(c1)
        rc_chk = process_jar(c1, False, java, cp, work_root / f"stchk_{mode}")
        rc_idem = process_jar(c1, True, java, cp, work_root / f"stidem_{mode}")
        sha1_b = sha256_file(c1)
        rc2 = process_jar(c2, True, java, cp, work_root / f"st2_{mode}")
        sha2 = sha256_file(c2)

        with zipfile.ZipFile(c1, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
        bad_jij = check_bad_jij(c1)

        # Negative test: corrupt a required target class entry inside neg jar and verify rc == 2
        req_entries, _ = target_entries(mode)
        rewrite_jar_atomic(neg, {req_entries[0]: b"NOT_A_CLASS"})
        rc_neg = process_jar(neg, False, java, cp, work_root / f"stneg_{mode}")

        idem = (rc1 == 0 and rc_chk == 0 and rc_idem == 0 and sha1 == sha1_b)
        det = (rc2 == 0 and sha1 == sha2)
        neg_ok = (rc_neg == 2)
        good = idem and det and neg_ok and (tz is None) and (dups == 0) and (not bad_jij)
        print(
            f"SELF_TEST {orig.name}: IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}"
        )
        if not good:
            ok_all = False
    return 0 if ok_all else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.targets)
    with tempfile.TemporaryDirectory(prefix="v25_s09_") as tmp:
        work_root = Path(tmp)
        java, cp = compile_java_patcher(work_root)
        if args.self_test:
            return run_self_test(jars, java, cp, work_root)
        rc = 0
        for jar in jars:
            r = process_jar(jar, args.apply, java, cp, work_root)
            if r > rc:
                rc = r
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
