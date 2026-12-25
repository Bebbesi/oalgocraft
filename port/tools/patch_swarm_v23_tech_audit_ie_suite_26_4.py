#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for ImmersiveEngineering-Suite-26.4.jar (MC 26.4).

Slice 6 Deep Tech-Mod Audit, Bad-Code Rework & Optimization (38 classes across IE, IG, IP, IC, IT):

A. Immersive Engineering & blusunrize.lib (15 classes):
  1. GlobalWireNetwork
     - onWorldUnload: fixes WeakReference identity bug (`ev.getLevel() == lastServerWorld` was always
       false and would NPE on `lastServerWorld.get()` if matched) -> `.get()` + `.clear()`.
     - update: guards `localNetSet.toArray(...)` with `!localNetSet.isEmpty()`.
  2. EnergyTransferHandler
     - update: ping-pong reuses `transferredLastTick` via `.clear()` instead of allocating a new
       `Object2DoubleOpenHashMap` every tick per wire network.
     - burnOverloaded: early-returns when `transferredLastTick.isEmpty()`, lazy-allocates `toBurn`.
     - resetLimits: mutates `List<Double>` entries in place instead of `replaceAll` + `Arrays.asList`.
  3. NetworkSanitizer
     - tick: checks `!relevant.isEmpty()` before creating `HashSet` iterator every tick.
  4. WirelessRedstoneHandler
     - <clinit>: replaces strong-key `ConcurrentHashMap<ServerLevel, ...>` with
       `Collections.synchronizedMap(new WeakHashMap<>())` (fixes unloaded dimension memory leak).
     - fetchSignals / notifyComponents / getRelativeComponentsInRange: zero-stream loops (removes
       5-stage Stream pipelines and per-element `new byte[16]` allocations in `reduce`).
  5. ExcavatorHandler
     - getMineralWorldInfo: bounds `MINERAL_INFO_CACHE` (8,192 entries) and replaces stream pipeline.
     - generatePotentialVein: reuses a single `BlockPos.MutableBlockPos` across the Y biome scan.
  6. DieselGeneratorLogic
     - tickServer: replaces `energyOutputs.stream().map(...).filter(...).collect(...)` with loop.
  7. SawmillLogic
     - tickClient: replaces `sawmillProcessQueue.stream().filter(...).findFirst()` with loop.
  8. TeslaCoilBlockEntity
     - master(): fixes `.below()` bug -> `.relative(this.getFacing().getOpposite())` so horizontal
       and inverted Tesla Coils route dummy energy correctly.
     - tickServer(): fixes Axis.X copy-paste bug (`getZ()` -> `getX()`), replaces stream filter.
  9. ExtractConveyor
     - tickServer(): sets `transferCooldown = 4` when neighbor is empty/absent/yields nothing (4x
       fewer idle capability + slot scans).
     - readConveyorNBT(): bounds-checks `relativeExtractDir` ordinal.
 10. StripCurtainBlockEntity
     - tickServer(): skips `getEntitiesOfClass` + `AABB` alloc when `isCeilingAttached() && redstoneSignal == 0`.
 11. IEEntityBlock
     - areAllReplaceable: replaces `betweenClosedStream().allMatch(...)` with zero-stream loop.
 12. ItemBatcherBlockEntity
     - calculateRedstoneOutputs: replaces stream+filter+collect with direct `EnumSet` loop.
     - readCustomNBT / receiveMessageFromClient: bounds-checks `batchMode` ordinal and
       `redstoneColor_slot` (`0 <= slot < 9`) to close C2S crash vector.
 13. NoisyToolSoundHandler
     - harvestCheck: guards server-only `PacketDistributor.sendToPlayersTrackingEntity` with `!isClientSide()`.
     - serverSideAttackCheck: guards `PacketDistributor.sendToPlayersTrackingEntity` with `!isClientSide()`.
 14. blusunrize/lib/manual/gui/ManualScreen
     - extractBackground: replaces the nested 1x1 `graphics.blit` loop (~6,080 draw calls/frame)
       with 5 stretched 12-arg `graphics.blit` calls (left, center, right, top, bottom).
 15. ShaderMinecartRenderer
     - caches static string table `"0".."15"` to eliminate `part + ""` / `Integer.toString(part)`
       allocations inside the triple-nested render loop.

B. Immersive Geology (10 classes):
 16. ChemicalReactorLogic: removes unconditional 20 Hz `requestMasterBESync()` (syncs only when
     active queue > 0); replaces `stream().noneMatch(...)` with direct loop.
 17. SmallChemicalReactorLogic: replaces `stream().noneMatch(...)` with direct loop.
 18. BasicChemicalProcessor: replaces `queue.stream().findFirst().get()` with `queue.get(0)`.
 19. AlternatorLogic: gates unconditional 20 Hz `markDirtyAndSync()` when idle; replaces stream.
 20. SteamTurbineLogic: fixes `rotation_speed = Math.round(rotation)` infinite-power latch bug
     -> `0.0F`; removes dead `tank_amount != getFluidAmount()` check; gates unconditional sync.
 21. CoreDrillLogic: replaces 3x per-tick `new Random()` with static `OALGO_RANDOM`; gates
     unconditional 20 Hz `requestMasterBESync()` when idle.
 22. RevFurnaceLogic: gates unconditional 20 Hz `requestMasterBESync()` when idle.
 23. CentrifugeLogic: drops 2 redundant `requestMasterBESync()` calls after `drainOutputTank`.
 24. CrystallizerLogic: drops redundant `requestMasterBESync()` call after `drainOutputTank`.
 25. GravitySeparatorLogic: fast-exits when queue empty, uses single `toArray` snapshot (drops
     `new ArrayList<>(List.of(...))` triple copy), lazy-allocates `removalList`, drops cooldown
     `markDirtyAndSync()` spam in `onEntityCollision`.
 26. IGBlockEntityRenderer: switches `quadCache` to `ConcurrentHashMap`, keys by
     `rendererClass.getName() + ":"` to prevent cross-renderer sprite collisions, replaces
     `getPossibleValues().stream().toList().get(ord)` with direct iteration.
 27-30. IG worldgen config-before-load guards (`IGHeightProvider`, `IGCountPlacement`,
     `IGDefaultPlacement`, `IGEvaporateConfig`): routes raw `ModConfigSpec$*.get()` through
     existing `IGServerConfig.getOrDefault(...)` so client worldgen/SeedRenderer previews on
     `ig:{carnallite,rocksalt,saltpeter}_evaporate` never crash before server config loads.

C. Immersive Petroleum (4 classes):
 27. PipeConfig: fixes MC 26.4 SDL3 mouse bug (`info.button() == 0` -> `info.isLeftMouse()`).
 28. ReservoirHandler: fixes unbounded cache leak & repeated 4-region misses via `containsKey`
     + 8,192-entry cap, null-guards `ReservoirRegionDataStorage.get()` and `generator`.
 29. FlarestackTileEntity: tracks `lastDrained` so `setChanged()` (sendBlockUpdated + neighbor
     updates) only runs on change; replaces Goat stream filter with loop.
 30. ReservoirRegionDataStorage: replaces `existsAt` stream with loop.

D. Immersive Convergence (3 classes -> fixes 12-class Manual UI + 3 AtlasManager crashes):
 31. com/immersiveconvergence/client/gui/ManualScreen: converts SDL3 `MouseButtonEvent.button()`
     (`1=Left, 2=Middle, 3=Right`) to GLFW (`0=Left, 1=Right, 2=Middle`) at all 5 call sites,
     restoring clicks, tabs, bookmarks, search bar, links, page arrows & 3D orbit drags.
 32. com/immersiveconvergence/api/client/BaseBakedModel: replaces `TextureAtlas.LOCATION_BLOCKS`
     with `AtlasIds.BLOCKS` at both `AtlasManager.getAtlasOrThrow` sites (MC 26.4 crash fix).
 33. com/immersiveconvergence/client/renderer/ICWireSectionRenderer: replaces
     `TextureAtlas.LOCATION_BLOCKS` with `AtlasIds.BLOCKS` at `AtlasManager.getAtlasOrThrow`.

E. Immersive Technology (1 class):
 34. mctmods/immersivetechnology/common/multiblocks/metal/logic/AlternatorLogic: skips
     `new ArrayList<>()` and capability scans when `generatedThisTick <= 0`; logs missing input
     facing warning at most once.

OW2 ASM 9.x: ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS only (zero COMPUTE_FRAMES),
explicit Opcodes.F_NEW FrameNodes, CheckClassAdapter + BasicVerifier. Preserves ZIP_STORED on
nested META-INF/jarjar/*.jar entries. Dedicated-server safe (zero client refs added to common).

Exit codes:
  0: patched (or already patched under --check)
  1: unpatched (under --check) or test failure
  2: precondition mismatch / error
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\ImmersiveEngineering-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchTechAuditIE {
    private static final String MARKER = "OALGO_TECH_AUDIT_IE_V1";

    private static final String[] TARGETS = {
        "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork.class",
        "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler.class",
        "blusunrize/immersiveengineering/api/wires/NetworkSanitizer.class",
        "blusunrize/immersiveengineering/api/wires/redstone/WirelessRedstoneHandler.class",
        "blusunrize/immersiveengineering/api/excavator/ExcavatorHandler.class",
        "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/DieselGeneratorLogic.class",
        "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/sawmill/SawmillLogic.class",
        "blusunrize/immersiveengineering/common/blocks/metal/TeslaCoilBlockEntity.class",
        "blusunrize/immersiveengineering/common/blocks/metal/conveyors/ExtractConveyor.class",
        "blusunrize/immersiveengineering/common/blocks/cloth/StripCurtainBlockEntity.class",
        "blusunrize/immersiveengineering/common/blocks/IEEntityBlock.class",
        "blusunrize/immersiveengineering/common/blocks/wooden/ItemBatcherBlockEntity.class",
        "blusunrize/immersiveengineering/common/util/sound/NoisyToolSoundHandler.class",
        "blusunrize/lib/manual/gui/ManualScreen.class",
        "blusunrize/immersiveengineering/client/render/entity/ShaderMinecartRenderer.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/ChemicalReactorLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/SmallChemicalReactorLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/helper/BasicChemicalProcessor.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/AlternatorLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/SteamTurbineLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/CoreDrillLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/RevFurnaceLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/CentrifugeLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/CrystallizerLogic.class",
        "com/igteam/immersivegeology/common/block/multiblocks/logic/GravitySeparatorLogic.class",
        "com/igteam/immersivegeology/client/renderer/IGBlockEntityRenderer.class",
        "com/igteam/immersivegeology/common/world/IGHeightProvider.class",
        "com/igteam/immersivegeology/common/world/placements/IGCountPlacement.class",
        "com/igteam/immersivegeology/common/world/IGDefaultPlacement.class",
        "com/igteam/immersivegeology/common/world/features/helper/IGEvaporateConfig.class",
        "flaxbeard/immersivepetroleum/client/gui/elements/PipeConfig.class",
        "flaxbeard/immersivepetroleum/api/reservoir/ReservoirHandler.class",
        "flaxbeard/immersivepetroleum/common/blocks/tileentities/FlarestackTileEntity.class",
        "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage.class",
        "com/immersiveconvergence/client/gui/ManualScreen.class",
        "com/immersiveconvergence/api/client/BaseBakedModel.class",
        "com/immersiveconvergence/client/renderer/ICWireSectionRenderer.class",
        "mctmods/immersivetechnology/common/multiblocks/metal/logic/AlternatorLogic.class",
    };

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n != null) n = n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n != null) n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    private static void addMethod(ClassNode cn, MethodNode mn) {
        cn.methods.add(mn);
    }

    private static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static boolean isCall(AbstractInsnNode n, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
            && (owner == null || owner.equals(mi.owner))
            && (name == null || name.equals(mi.name))
            && (desc == null || desc.equals(mi.desc));
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
            && (op < 0 || fi.getOpcode() == op)
            && (owner == null || owner.equals(fi.owner))
            && (name == null || name.equals(fi.name))
            && (desc == null || desc.equals(fi.desc));
    }

    private static byte[] verifyAndWrite(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader cr = new ClassReader(out);
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checked.methods) {
            try {
                analyzer.analyze(checked.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + checked.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static void require(boolean cond, String msg) {
        if (!cond) throw new IllegalStateException("Precondition failed: " + msg);
    }

    // -------------------------------------------------------------------------
    // 1. GlobalWireNetwork
    // -------------------------------------------------------------------------
    private static boolean patchGlobalWireNetwork(ClassNode cn) {
        MethodNode onUnload = findMethod(cn, "onWorldUnload", "(Lnet/neoforged/neoforge/event/level/LevelEvent$Unload;)V");
        MethodNode update = findMethod(cn, "update", "(Lnet/minecraft/world/level/Level;)V");
        require(onUnload != null && update != null, "GlobalWireNetwork methods missing");

        // Idempotency check
        for (AbstractInsnNode n : onUnload.instructions) {
            if (isCall(n, "java/lang/ref/WeakReference", "clear", "()V")) {
                return false;
            }
        }

        // Rewrite onWorldUnload
        onUnload.instructions.clear();
        onUnload.tryCatchBlocks.clear();
        onUnload.localVariables = null;
        LabelNode lEnd = new LabelNode();
        InsnList il = onUnload.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/level/LevelEvent$Unload", "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lastServerWorld", "Ljava/lang/ref/WeakReference;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lEnd));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lastServerWorld", "Ljava/lang/ref/WeakReference;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "clear", "()V", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lastServerNet", "Ljava/lang/ref/WeakReference;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "clear", "()V", false));
        il.add(lEnd);
        il.add(fnew(new Object[]{"net/neoforged/neoforge/event/level/LevelEvent$Unload"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        // Guard update(): localNetSet.toArray(...) only when !localNetSet.isEmpty()
        AbstractInsnNode getSet = null;
        for (AbstractInsnNode n : update.instructions) {
            if (isField(n, Opcodes.GETFIELD, cn.name, "localNetSet", "Ljava/util/Set;")) {
                getSet = n;
                break;
            }
        }
        require(getSet != null, "GlobalWireNetwork.update localNetSet missing");
        AbstractInsnNode aloadThis = prevReal(getSet);
        require(aloadThis instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0, "GlobalWireNetwork.update aload_0");
        // Find end of loop: call to NetworkSanitizer.tick or RETURN
        AbstractInsnNode loopEndTarget = null;
        for (AbstractInsnNode n = getSet; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("update") && mi.owner.endsWith("LocalWireNetwork")) {
                // Find the GOTO jumping back to loop header, then label right after it
                AbstractInsnNode g = n.getNext();
                while (g != null && !(g instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO)) g = g.getNext();
                require(g instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO, "GlobalWireNetwork.update goto");
                loopEndTarget = g.getNext();
                while (loopEndTarget instanceof LineNumberNode) loopEndTarget = loopEndTarget.getNext();
                break;
            }
        }
        require(loopEndTarget instanceof LabelNode, "GlobalWireNetwork.update loop end label missing");
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "localNetSet", "Ljava/util/Set;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, (LabelNode) loopEndTarget));
        update.instructions.insertBefore(aloadThis, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. EnergyTransferHandler
    // -------------------------------------------------------------------------
    private static boolean patchEnergyTransferHandler(ClassNode cn) {
        MethodNode update = findMethod(cn, "update", "(Lnet/minecraft/world/level/Level;)V");
        MethodNode burn = findMethod(cn, "burnOverloaded", "(Lnet/minecraft/world/level/Level;)V");
        MethodNode reset = findMethod(cn, "resetLimits", "()V");
        require(update != null && burn != null && reset != null, "EnergyTransferHandler methods missing");

        if (hasMethod(cn, "oalgo$swapTransferred")) return false;

        // Add helper: private void oalgo$swapTransferred()
        MethodNode swap = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$swapTransferred", "()V", null, null);
        InsnList sil = swap.instructions;
        LabelNode lNew = new LabelNode();
        LabelNode lDone = new LabelNode();
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "transferredLastTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleMap;"));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 1));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "transferredNextTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap;"));
        sil.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "transferredLastTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleMap;"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new TypeInsnNode(Opcodes.INSTANCEOF, "it/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap"));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, lNew));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new TypeInsnNode(Opcodes.CHECKCAST, "it/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap"));
        sil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap", "clear", "()V", false));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "transferredNextTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap;"));
        sil.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        sil.add(lNew);
        sil.add(fnew(new Object[]{cn.name, "it/unimi/dsi/fastutil/objects/Object2DoubleMap"}, new Object[0]));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap"));
        sil.add(new InsnNode(Opcodes.DUP));
        sil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap", "<init>", "()V", false));
        sil.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "transferredNextTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleOpenHashMap;"));
        sil.add(lDone);
        sil.add(fnew(new Object[]{cn.name, "it/unimi/dsi/fastutil/objects/Object2DoubleMap"}, new Object[0]));
        sil.add(new InsnNode(Opcodes.RETURN));
        addMethod(cn, swap);

        // Replace body of update(Level)
        update.instructions.clear();
        update.tryCatchBlocks.clear();
        update.localVariables = null;
        InsnList uil = update.instructions;
        uil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        uil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "transferPower", "()V", false));
        uil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        uil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$swapTransferred", "()V", false));
        uil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        uil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        uil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "burnOverloaded", "(Lnet/minecraft/world/level/Level;)V", false));
        uil.add(new InsnNode(Opcodes.RETURN));

        // Rewrite burnOverloaded: early exit when empty + lazy toBurn list
        burn.instructions.clear();
        burn.tryCatchBlocks.clear();
        burn.localVariables = null;
        InsnList bil = burn.instructions;
        LabelNode bLoop = new LabelNode();
        LabelNode bAfterFirst = new LabelNode();
        LabelNode bNext = new LabelNode();
        LabelNode bLazyOk = new LabelNode();
        LabelNode bLoop2 = new LabelNode();
        LabelNode bEnd = new LabelNode();
        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "globalNet", "Lblusunrize/immersiveengineering/api/wires/GlobalWireNetwork;"));
        bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/base/Preconditions", "checkNotNull", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bil.add(new InsnNode(Opcodes.POP));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "transferredLastTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleMap;"));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2DoubleMap", "isEmpty", "()Z", true));
        bil.add(new JumpInsnNode(Opcodes.IFNE, bEnd));
        bil.add(new InsnNode(Opcodes.ACONST_NULL));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 2)); // List<Pair> toBurn = null
        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "transferredLastTick", "Lit/unimi/dsi/fastutil/objects/Object2DoubleMap;"));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2DoubleMap", "object2DoubleEntrySet", "()Lit/unimi/dsi/fastutil/objects/ObjectSet;", true));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectSet", "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bil.add(bLoop);
        bil.add(fnew(new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/List", "java/util/Iterator"}, new Object[0]));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        bil.add(new JumpInsnNode(Opcodes.IFEQ, bAfterFirst));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "it/unimi/dsi/fastutil/objects/Object2DoubleMap$Entry"));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2DoubleMap$Entry", "getKey", "()Ljava/lang/Object;", true));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/api/wires/Connection"));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 5));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2DoubleMap$Entry", "getDoubleValue", "()D", true));
        bil.add(new VarInsnNode(Opcodes.DSTORE, 6));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, "blusunrize/immersiveengineering/api/wires/Connection", "type", "Lblusunrize/immersiveengineering/api/wires/WireType;"));
        bil.add(new TypeInsnNode(Opcodes.INSTANCEOF, "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler$IEnergyWire"));
        bil.add(new JumpInsnNode(Opcodes.IFEQ, bNext));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, "blusunrize/immersiveengineering/api/wires/Connection", "type", "Lblusunrize/immersiveengineering/api/wires/WireType;"));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler$IEnergyWire"));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bil.add(new VarInsnNode(Opcodes.DLOAD, 6));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler$IEnergyWire", "shouldBurn", "(Lblusunrize/immersiveengineering/api/wires/Connection;D)Z", true));
        bil.add(new JumpInsnNode(Opcodes.IFEQ, bNext));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bil.add(new JumpInsnNode(Opcodes.IFNONNULL, bLazyOk));
        bil.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        bil.add(new InsnNode(Opcodes.DUP));
        bil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        bil.add(bLazyOk);
        bil.add(fnew(new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/List", "java/util/Iterator",
            "it/unimi/dsi/fastutil/objects/Object2DoubleMap$Entry", "blusunrize/immersiveengineering/api/wires/Connection", Opcodes.DOUBLE}, new Object[0]));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bil.add(new VarInsnNode(Opcodes.DLOAD, 6));
        bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
        bil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of", "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        bil.add(new InsnNode(Opcodes.POP));
        bil.add(bNext);
        bil.add(fnew(new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/List", "java/util/Iterator"}, new Object[0]));
        bil.add(new JumpInsnNode(Opcodes.GOTO, bLoop));
        bil.add(bAfterFirst);
        bil.add(fnew(new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/List", "java/util/Iterator"}, new Object[0]));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bil.add(new JumpInsnNode(Opcodes.IFNULL, bEnd));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bil.add(bLoop2);
        bil.add(fnew(new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/List", "java/util/Iterator"}, new Object[0]));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        bil.add(new JumpInsnNode(Opcodes.IFEQ, bEnd));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        bil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/api/wires/Connection"));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, "blusunrize/immersiveengineering/api/wires/Connection", "type", "Lblusunrize/immersiveengineering/api/wires/WireType;"));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler$IEnergyWire"));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/api/wires/Connection"));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        bil.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        bil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "globalNet", "Lblusunrize/immersiveengineering/api/wires/GlobalWireNetwork;"));
        bil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler$IEnergyWire", "burn", "(Lblusunrize/immersiveengineering/api/wires/Connection;DLblusunrize/immersiveengineering/api/wires/GlobalWireNetwork;Lnet/minecraft/world/level/Level;)V", true));
        bil.add(new JumpInsnNode(Opcodes.GOTO, bLoop2));
        bil.add(bEnd);
        bil.add(fnew(new Object[]{cn.name, "net/minecraft/world/level/Level"}, new Object[0]));
        bil.add(new InsnNode(Opcodes.RETURN));

        // Rewrite resetLimits(): mutate list.set(1, list.get(0)) in place (zero lambda/list alloc)
        reset.instructions.clear();
        reset.tryCatchBlocks.clear();
        reset.localVariables = null;
        InsnList ril = reset.instructions;
        LabelNode rLoop = new LabelNode();
        LabelNode rEnd = new LabelNode();
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "limits", "Ljava/util/HashMap;"));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
        ril.add(new JumpInsnNode(Opcodes.IFNE, rEnd));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "limits", "Ljava/util/HashMap;"));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "values", "()Ljava/util/Collection;", false));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ril.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ril.add(rLoop);
        ril.add(fnew(new Object[]{cn.name, "java/util/Iterator"}, new Object[0]));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ril.add(new JumpInsnNode(Opcodes.IFEQ, rEnd));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ril.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        ril.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ril.add(new InsnNode(Opcodes.ICONST_1));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ril.add(new InsnNode(Opcodes.ICONST_0));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", true));
        ril.add(new InsnNode(Opcodes.POP));
        ril.add(new JumpInsnNode(Opcodes.GOTO, rLoop));
        ril.add(rEnd);
        ril.add(fnew(new Object[]{cn.name}, new Object[0]));
        ril.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. NetworkSanitizer
    // -------------------------------------------------------------------------
    private static boolean patchNetworkSanitizer(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tick", "(Lnet/minecraft/world/level/LevelAccessor;Lblusunrize/immersiveengineering/api/wires/GlobalWireNetwork;)V");
        require(tick != null, "NetworkSanitizer.tick missing");
        // Find `aload 3; invokeinterface java/util/Set.iterator` right after the `if (relevant == null)` return block
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "java/util/Set", "iterator", "()Ljava/util/Iterator;")) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3) {
                    for (AbstractInsnNode q = tick.instructions.getFirst(); q != p; q = q.getNext()) {
                        if (isCall(q, "java/util/Set", "isEmpty", "()Z")) return false;
                    }
                    // Check for `aload 2; monitorexit; return` right before `aload 3; iterator()`
                    LabelNode lNotEmpty = new LabelNode();
                    InsnList extra = new InsnList();
                    extra.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
                    extra.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
                    extra.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    extra.add(new InsnNode(Opcodes.MONITOREXIT));
                    extra.add(new InsnNode(Opcodes.RETURN));
                    extra.add(lNotEmpty);
                    extra.add(fnew(new Object[]{
                        "net/minecraft/world/level/LevelAccessor",
                        "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork",
                        "java/util/Map",
                        "java/util/Set"
                    }, new Object[0]));
                    tick.instructions.insertBefore(p, extra);
                    return true;
                }
            }
        }
        throw new IllegalStateException("NetworkSanitizer.tick relevant.iterator() pattern not found");
    }

    // -------------------------------------------------------------------------
    // 4. WirelessRedstoneHandler
    // -------------------------------------------------------------------------
    private static boolean patchWirelessRedstoneHandler(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode fetch = findMethod(cn, "fetchSignals", null);
        MethodNode notify = findMethod(cn, "notifyComponents", null);
        MethodNode rel = findMethod(cn, "getRelativeComponentsInRange", null);
        require(clinit != null && fetch != null && notify != null && rel != null, "WirelessRedstoneHandler methods missing");

        for (AbstractInsnNode n : clinit.instructions) {
            if (isCall(n, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;")) return false;
        }

        // Replace LEVEL_CACHE init with Collections.synchronizedMap(new WeakHashMap<>())
        clinit.instructions.clear();
        clinit.tryCatchBlocks.clear();
        clinit.localVariables = null;
        InsnList ci = clinit.instructions;
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "LEVEL_CACHE", "Ljava/util/Map;"));
        ci.add(new InsnNode(Opcodes.RETURN));

        String compIface = "blusunrize/immersiveengineering/api/wires/redstone/WirelessRedstoneHandler$IWirelessRedstoneComponent";

        // Rewrite fetchSignals
        fetch.instructions.clear();
        fetch.tryCatchBlocks.clear();
        fetch.localVariables = null;
        InsnList fi = fetch.instructions;
        LabelNode fLoop = new LabelNode();
        LabelNode fNext = new LabelNode();
        LabelNode fDone = new LabelNode();
        fi.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        fi.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_BYTE));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3)); // out
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "registeredComponents", "Ljava/util/Map;"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fi.add(fLoop);
        fi.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "[B", "java/util/Iterator"}, new Object[0]));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, fDone));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, compIface));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/server/level/ServerLevel;"));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "blusunrize/immersiveengineering/api/utils/SafeChunkUtils", "isChunkSafe", "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Z", false));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, fNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getFrequency", "()I", true));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getFrequency", "()I", true));
        fi.add(new JumpInsnNode(Opcodes.IF_ICMPNE, fNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "isActive", "()Z", true));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, fNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "equals", "(Ljava/lang/Object;)Z", false));
        fi.add(new JumpInsnNode(Opcodes.IFNE, fNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        fi.add(new LdcInsnNode(256.0));
        fi.add(new InsnNode(Opcodes.DDIV));
        fi.add(new VarInsnNode(Opcodes.DSTORE, 8));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 8));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getChunkRangeSq", "()I", true));
        fi.add(new InsnNode(Opcodes.I2D));
        fi.add(new InsnNode(Opcodes.DCMPG));
        fi.add(new JumpInsnNode(Opcodes.IFGE, fNext));
        fi.add(new VarInsnNode(Opcodes.DLOAD, 8));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getChunkRangeSq", "()I", true));
        fi.add(new InsnNode(Opcodes.I2D));
        fi.add(new InsnNode(Opcodes.DCMPG));
        fi.add(new JumpInsnNode(Opcodes.IFGE, fNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getBroadcastSignal", "()[B", true));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "blusunrize/immersiveengineering/api/wires/redstone/RedstoneNetworkHandler", "fillWithMax", "([B[B[B)V", false));
        fi.add(fNext);
        fi.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "[B", "java/util/Iterator"}, new Object[0]));
        fi.add(new JumpInsnNode(Opcodes.GOTO, fLoop));
        fi.add(fDone);
        fi.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "[B", "java/util/Iterator"}, new Object[0]));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite notifyComponents
        notify.instructions.clear();
        notify.tryCatchBlocks.clear();
        notify.localVariables = null;
        InsnList ni = notify.instructions;
        LabelNode nLoop = new LabelNode();
        LabelNode nNext = new LabelNode();
        LabelNode nDone = new LabelNode();
        ni.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ni.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "registeredComponents", "Ljava/util/Map;"));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ni.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ni.add(nLoop);
        ni.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "java/util/Iterator"}, new Object[0]));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ni.add(new JumpInsnNode(Opcodes.IFEQ, nDone));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ni.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ni.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ni.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        ni.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ni.add(new TypeInsnNode(Opcodes.CHECKCAST, compIface));
        ni.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ni.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/server/level/ServerLevel;"));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ni.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "blusunrize/immersiveengineering/api/utils/SafeChunkUtils", "isChunkSafe", "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Z", false));
        ni.add(new JumpInsnNode(Opcodes.IFEQ, nNext));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getFrequency", "()I", true));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getFrequency", "()I", true));
        ni.add(new JumpInsnNode(Opcodes.IF_ICMPNE, nNext));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "isActive", "()Z", true));
        ni.add(new JumpInsnNode(Opcodes.IFEQ, nNext));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "equals", "(Ljava/lang/Object;)Z", false));
        ni.add(new JumpInsnNode(Opcodes.IFNE, nNext));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        ni.add(new LdcInsnNode(256.0));
        ni.add(new InsnNode(Opcodes.DDIV));
        ni.add(new VarInsnNode(Opcodes.DSTORE, 7));
        ni.add(new VarInsnNode(Opcodes.DLOAD, 7));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getChunkRangeSq", "()I", true));
        ni.add(new InsnNode(Opcodes.I2D));
        ni.add(new InsnNode(Opcodes.DCMPG));
        ni.add(new JumpInsnNode(Opcodes.IFGE, nNext));
        ni.add(new VarInsnNode(Opcodes.DLOAD, 7));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getChunkRangeSq", "()I", true));
        ni.add(new InsnNode(Opcodes.I2D));
        ni.add(new InsnNode(Opcodes.DCMPG));
        ni.add(new JumpInsnNode(Opcodes.IFGE, nNext));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ni.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ni.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "notifyOfUpdate", "(L" + cn.name + ";)V", true));
        ni.add(nNext);
        ni.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "java/util/Iterator"}, new Object[0]));
        ni.add(new JumpInsnNode(Opcodes.GOTO, nLoop));
        ni.add(nDone);
        ni.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "java/util/Iterator"}, new Object[0]));
        ni.add(new InsnNode(Opcodes.RETURN));

        // Rewrite getRelativeComponentsInRange
        rel.instructions.clear();
        rel.tryCatchBlocks.clear();
        rel.localVariables = null;
        InsnList ri = rel.instructions;
        LabelNode gLoop = new LabelNode();
        LabelNode gNext = new LabelNode();
        LabelNode gDone = new LabelNode();
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ri.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ri.add(new InsnNode(Opcodes.DUP));
        ri.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "registeredComponents", "Ljava/util/Map;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ri.add(gLoop);
        ri.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "net/minecraft/world/phys/Vec3", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, gDone));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, compIface));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getFrequency", "()I", true));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getFrequency", "()I", true));
        ri.add(new JumpInsnNode(Opcodes.IF_ICMPNE, gNext));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "isActive", "()Z", true));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, gNext));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "equals", "(Ljava/lang/Object;)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFNE, gNext));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        ri.add(new LdcInsnNode(256.0));
        ri.add(new InsnNode(Opcodes.DDIV));
        ri.add(new VarInsnNode(Opcodes.DSTORE, 9));
        ri.add(new VarInsnNode(Opcodes.DLOAD, 9));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getChunkRangeSq", "()I", true));
        ri.add(new InsnNode(Opcodes.I2D));
        ri.add(new InsnNode(Opcodes.DCMPG));
        ri.add(new JumpInsnNode(Opcodes.IFGE, gNext));
        ri.add(new VarInsnNode(Opcodes.DLOAD, 9));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, compIface, "getChunkRangeSq", "()I", true));
        ri.add(new InsnNode(Opcodes.I2D));
        ri.add(new InsnNode(Opcodes.DCMPG));
        ri.add(new JumpInsnNode(Opcodes.IFGE, gNext));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "subtract", "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(gNext);
        ri.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "net/minecraft/world/phys/Vec3", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        ri.add(new JumpInsnNode(Opcodes.GOTO, gLoop));
        ri.add(gDone);
        ri.add(fnew(new Object[]{cn.name, "net/minecraft/core/BlockPos", compIface, "net/minecraft/world/phys/Vec3", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ri.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. ExcavatorHandler
    // -------------------------------------------------------------------------
    private static boolean patchExcavatorHandler(ClassNode cn) {
        MethodNode info = findMethod(cn, "getMineralWorldInfo", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;)Lblusunrize/immersiveengineering/api/excavator/MineralWorldInfo;");
        MethodNode gen = findMethod(cn, "generatePotentialVein", null);
        require(info != null && gen != null, "ExcavatorHandler methods missing");
        if (hasMethod(cn, "oalgo$buildMineralInfo")) return false;

        // Add helper: oalgo$buildMineralInfo(List<Pair<MineralVein, Double>>, double, Level) -> MineralWorldInfo
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$buildMineralInfo",
            "(Ljava/util/List;DLnet/minecraft/world/level/Level;)Lblusunrize/immersiveengineering/api/excavator/MineralWorldInfo;", null, null);
        InsnList hi = helper.instructions;
        LabelNode hLoop = new LabelNode();
        LabelNode hNext = new LabelNode();
        LabelNode hDone = new LabelNode();
        LabelNode hCapOk = new LabelNode();
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(hLoop);
        hi.add(fnew(new Object[]{"java/util/List", Opcodes.DOUBLE, "net/minecraft/world/level/Level", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, hDone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/api/excavator/MineralVein"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/api/excavator/MineralVein", "getMineral", "(Lnet/minecraft/world/level/Level;)Lblusunrize/immersiveengineering/api/excavator/MineralMix;", false));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, hNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        hi.add(new VarInsnNode(Opcodes.DLOAD, 1));
        hi.add(new InsnNode(Opcodes.DDIV));
        hi.add(new LdcInsnNode(1000.0));
        hi.add(new InsnNode(Opcodes.DMUL));
        hi.add(new InsnNode(Opcodes.D2I));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 8));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of", "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(hNext);
        hi.add(fnew(new Object[]{"java/util/List", Opcodes.DOUBLE, "net/minecraft/world/level/Level", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        hi.add(new JumpInsnNode(Opcodes.GOTO, hLoop));
        hi.add(hDone);
        hi.add(fnew(new Object[]{"java/util/List", Opcodes.DOUBLE, "net/minecraft/world/level/Level", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "MINERAL_INFO_CACHE", "Ljava/util/Map;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        hi.add(new IntInsnNode(Opcodes.SIPUSH, 8192));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPLT, hCapOk));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "MINERAL_INFO_CACHE", "Ljava/util/Map;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        hi.add(hCapOk);
        hi.add(fnew(new Object[]{"java/util/List", Opcodes.DOUBLE, "net/minecraft/world/level/Level", "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        hi.add(new TypeInsnNode(Opcodes.NEW, "blusunrize/immersiveengineering/api/excavator/MineralWorldInfo"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "blusunrize/immersiveengineering/api/excavator/MineralWorldInfo", "<init>", "(Ljava/util/List;)V", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, helper);

        // Replace `new MineralWorldInfo(inVeins.stream()...collect(...))` in getMineralWorldInfo
        boolean replacedStream = false;
        for (AbstractInsnNode n : info.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("blusunrize/immersiveengineering/api/excavator/MineralWorldInfo")) {
                AbstractInsnNode end = n;
                while (end != null && !isCall(end, "blusunrize/immersiveengineering/api/excavator/MineralWorldInfo", "<init>", "(Ljava/util/List;)V")) {
                    end = end.getNext();
                }
                require(end != null, "ExcavatorHandler MineralWorldInfo.<init> missing");
                // Capture local vars by scanning for DLOAD of totalSaturation & ALOAD of inVeins
                int inVeinsVar = -1, totalSatVar = -1;
                for (AbstractInsnNode k = n; k != end; k = k.getNext()) {
                    if (k instanceof VarInsnNode v && inVeinsVar < 0 && v.getOpcode() == Opcodes.ALOAD) inVeinsVar = v.var;
                    if (k instanceof VarInsnNode v && totalSatVar < 0 && v.getOpcode() == Opcodes.DLOAD) totalSatVar = v.var;
                }
                require(inVeinsVar >= 0 && totalSatVar >= 0, "ExcavatorHandler vars missing");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, inVeinsVar));
                rep.add(new VarInsnNode(Opcodes.DLOAD, totalSatVar));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$buildMineralInfo", helper.desc, false));
                // Remove [n..end]
                AbstractInsnNode cur = n;
                info.instructions.insertBefore(n, rep);
                while (cur != end) {
                    AbstractInsnNode nxt = cur.getNext();
                    info.instructions.remove(cur);
                    cur = nxt;
                }
                info.instructions.remove(end);
                replacedStream = true;
                break;
            }
        }
        require(replacedStream, "ExcavatorHandler stream block not found");

        // Replace `new BlockPos(pos.x(), i, pos.z())` inside generatePotentialVein with MutableBlockPos
        MethodNode scanBiomes = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$collectBiomes",
            "(Lnet/minecraft/world/level/WorldGenLevel;IIILjava/util/Set;)V", null, null);
        InsnList sb = scanBiomes.instructions;
        LabelNode sLoop = new LabelNode();
        LabelNode sEnd = new LabelNode();
        sb.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        sb.add(new InsnNode(Opcodes.DUP));
        sb.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        sb.add(new VarInsnNode(Opcodes.ASTORE, 5));
        sb.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sb.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "getMinY", "()I", true));
        sb.add(new VarInsnNode(Opcodes.ISTORE, 6));
        sb.add(sLoop);
        sb.add(fnew(new Object[]{"net/minecraft/world/level/WorldGenLevel", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Set", "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER}, new Object[0]));
        sb.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sb.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sb.add(new JumpInsnNode(Opcodes.IF_ICMPGT, sEnd));
        sb.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sb.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sb.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sb.add(new VarInsnNode(Opcodes.ILOAD, 2));
        sb.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        sb.add(new InsnNode(Opcodes.POP));
        sb.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sb.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sb.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sb.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", true));
        sb.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        sb.add(new InsnNode(Opcodes.POP));
        sb.add(new IincInsnNode(6, 1));
        sb.add(new JumpInsnNode(Opcodes.GOTO, sLoop));
        sb.add(sEnd);
        sb.add(fnew(new Object[]{"net/minecraft/world/level/WorldGenLevel", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Set", "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER}, new Object[0]));
        sb.add(new InsnNode(Opcodes.RETURN));
        addMethod(cn, scanBiomes);

        // Replace `biomes.add(worldGenLevel.getBiome(new BlockPos(pos.x(), i, pos.z())));` loop in generatePotentialVein
        for (AbstractInsnNode n : gen.instructions) {
            if (isCall(n, "net/minecraft/world/level/WorldGenLevel", "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;")) {
                // Replace `new BlockPos(pos.x(), i, pos.z())` -> leave intact, instead check if enclosing loop matches
                // Find the `getMinY` before it and the GOTO after `Set.add`
                AbstractInsnNode start = n;
                while (start != null && !isCall(start, "net/minecraft/world/level/WorldGenLevel", "getMinY", "()I")) {
                    start = start.getPrevious();
                }
                AbstractInsnNode addCall = n;
                while (addCall != null && !isCall(addCall, "java/util/Set", "add", "(Ljava/lang/Object;)Z")) {
                    addCall = addCall.getNext();
                }
                if (start != null && addCall != null) {
                    AbstractInsnNode aloadWgl = prevReal(start);
                    AbstractInsnNode gotoNode = nextReal(nextReal(nextReal(addCall))); // pop, iinc, goto
                    AbstractInsnNode a = addCall;
                    while (a != null && !(a instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO)) a = a.getNext();
                    if (a != null && aloadWgl instanceof VarInsnNode vwgl) {
                        // Also find biomes var (ALOAD right before getBiome's receiver) & pos var & surfaceHeight var
                        int biomesVar = -1, posVar = -1, surfVar = -1;
                        for (AbstractInsnNode k = start; k != a; k = k.getNext()) {
                            if (k instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGT) {
                                AbstractInsnNode p1 = prevReal(k);
                                if (p1 instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ILOAD) surfVar = vs.var;
                            }
                            if (k instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/level/ColumnPos") && mi.name.equals("x")) {
                                AbstractInsnNode pp = prevReal(k);
                                if (pp instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD) posVar = vp.var;
                            }
                            if (k instanceof VarInsnNode vb && vb.getOpcode() == Opcodes.ALOAD && nextReal(k) instanceof VarInsnNode v2 && v2.var == vwgl.var) {
                                biomesVar = vb.var;
                            }
                        }
                        if (biomesVar >= 0 && posVar >= 0 && surfVar >= 0) {
                            InsnList call = new InsnList();
                            call.add(new VarInsnNode(Opcodes.ALOAD, vwgl.var));
                            call.add(new VarInsnNode(Opcodes.ALOAD, posVar));
                            call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ColumnPos", "x", "()I", false));
                            call.add(new VarInsnNode(Opcodes.ALOAD, posVar));
                            call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ColumnPos", "z", "()I", false));
                            call.add(new VarInsnNode(Opcodes.ILOAD, surfVar));
                            call.add(new VarInsnNode(Opcodes.ALOAD, biomesVar));
                            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectBiomes", scanBiomes.desc, false));
                            gen.instructions.insertBefore(aloadWgl, call);
                            AbstractInsnNode cur = aloadWgl;
                            while (cur != a) {
                                AbstractInsnNode nxt = cur.getNext();
                                gen.instructions.remove(cur);
                                cur = nxt;
                            }
                            gen.instructions.remove(a);
                        }
                    }
                }
                break;
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Generic helper: collectNonNullSuppliers(List<Supplier<T>>) -> List<T>
    // -------------------------------------------------------------------------
    private static void addCollectNonNullHelper(ClassNode cn) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$collectNonNull", "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList il = mn.instructions;
        LabelNode loop = new LabelNode();
        LabelNode skip = new LabelNode();
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(loop);
        il.add(fnew(new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Supplier"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, skip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(skip);
        il.add(fnew(new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, new Object[0]));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(fnew(new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, mn);
    }

    private static boolean replaceSupplierStreamCollect(ClassNode cn, MethodNode m) {
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode end = n;
                while (end != null && !isCall(end, "java/util/stream/Stream", "collect", "(Ljava/util/stream/Collector;)Ljava/lang/Object;")) {
                    end = end.getNext();
                }
                if (end != null && nextReal(end) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/util/List")) {
                    addCollectNonNullHelper(cn);
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectNonNull", "(Ljava/util/List;)Ljava/util/List;", false));
                    AbstractInsnNode cur = n;
                    while (cur != end) {
                        AbstractInsnNode nxt = cur.getNext();
                        m.instructions.remove(cur);
                        cur = nxt;
                    }
                    m.instructions.remove(end);
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 6. DieselGeneratorLogic
    // -------------------------------------------------------------------------
    private static boolean patchDieselGeneratorLogic(ClassNode cn) {
        if (hasMethod(cn, "oalgo$collectNonNull")) return false;
        MethodNode m = findMethod(cn, "tickServer", null);
        require(m != null, "DieselGeneratorLogic.tickServer missing");
        require(replaceSupplierStreamCollect(cn, m), "DieselGeneratorLogic stream not found");
        return true;
    }

    // -------------------------------------------------------------------------
    // 7. SawmillLogic
    // -------------------------------------------------------------------------
    private static boolean patchSawmillLogic(ClassNode cn) {
        if (hasMethod(cn, "oalgo$firstSawing")) return false;
        MethodNode m = findMethod(cn, "tickClient", null);
        require(m != null, "SawmillLogic.tickClient missing");
        String procCls = "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/sawmill/SawmillProcess";
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$firstSawing",
            "(Ljava/util/List;Lnet/minecraft/world/level/Level;)Ljava/util/Optional;", null, null);
        InsnList il = helper.instructions;
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode empty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(loop);
        il.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, empty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, procCls));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, procCls, "isSawing", "(Lnet/minecraft/world/level/Level;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(next);
        il.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(empty);
        il.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, helper);

        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode end = n;
                while (end != null && !isCall(end, "java/util/stream/Stream", "findFirst", "()Ljava/util/Optional;")) {
                    end = end.getNext();
                }
                require(end != null, "SawmillLogic findFirst missing");
                // Find the rawLevel var loaded right before stream() -> invokedynamic arg
                int rawLevelVar = -1;
                for (AbstractInsnNode k = n; k != end; k = k.getNext()) {
                    if (k instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) rawLevelVar = v.var;
                }
                require(rawLevelVar >= 0, "SawmillLogic rawLevelVar missing");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, rawLevelVar));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$firstSawing", helper.desc, false));
                m.instructions.insertBefore(n, rep);
                AbstractInsnNode cur = n;
                while (cur != end) {
                    AbstractInsnNode nxt = cur.getNext();
                    m.instructions.remove(cur);
                    cur = nxt;
                }
                m.instructions.remove(end);
                return true;
            }
        }
        throw new IllegalStateException("SawmillLogic stream not found");
    }

    // -------------------------------------------------------------------------
    // 8. TeslaCoilBlockEntity
    // -------------------------------------------------------------------------
    private static boolean patchTeslaCoil(ClassNode cn) {
        MethodNode master = findMethod(cn, "master", "()Lblusunrize/immersiveengineering/common/blocks/metal/TeslaCoilBlockEntity;");
        MethodNode tick = findMethod(cn, "tickServer", "()V");
        require(master != null && tick != null, "TeslaCoil methods missing");
        if (hasMethod(cn, "oalgo$filterLiving")) return false;

        // Fix master(): replace .below() with .relative(this.getFacing().getOpposite())
        boolean fixedMaster = false;
        for (AbstractInsnNode n : master.instructions) {
            if (isCall(n, "net/minecraft/core/BlockPos", "below", "()Lnet/minecraft/core/BlockPos;")) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getFacing", "()Lnet/minecraft/core/Direction;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getOpposite", "()Lnet/minecraft/core/Direction;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "relative", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;", false));
                master.instructions.insertBefore(n, rep);
                master.instructions.remove(n);
                fixedMaster = true;
                break;
            }
        }
        require(fixedMaster, "TeslaCoil.master .below() not found");

        // Fix Axis.X copy-paste bug: second `getZ() - this.getBlockPos().getZ()` -> `getX() - this.getBlockPos().getX()`
        int zAxisCount = 0;
        for (AbstractInsnNode n : tick.instructions) {
            if (isField(n, Opcodes.GETSTATIC, "net/minecraft/core/Direction$Axis", "Z", "Lnet/minecraft/core/Direction$Axis;")) {
                zAxisCount++;
                // Pattern: getFacing().getAxis() == Axis.Z ? (targetBlock2.getZ - pos.getZ) : (targetBlock2.getZ - pos.getZ)
                AbstractInsnNode cmp = nextReal(n);
                if (cmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPNE) {
                    AbstractInsnNode tgt = nextReal(j.label);
                    // Expect ALOAD targetBlock2, INVOKEVIRTUAL BlockPos.getZ, ALOAD 0, INVOKEVIRTUAL getBlockPos, INVOKEVIRTUAL BlockPos.getZ, ISUB
                    if (tgt instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD) {
                        AbstractInsnNode g1 = nextReal(tgt);
                        AbstractInsnNode a0 = nextReal(g1);
                        AbstractInsnNode gb = nextReal(a0);
                        AbstractInsnNode g2 = nextReal(gb);
                        if (isCall(g1, "net/minecraft/core/BlockPos", "getZ", "()I")
                            && isCall(g2, "net/minecraft/core/BlockPos", "getZ", "()I")) {
                            tick.instructions.set(g1, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
                            tick.instructions.set(g2, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
                            break;
                        }
                    }
                }
            }
        }
        require(zAxisCount > 0, "TeslaCoil Axis.Z branch missing");

        // Zero-stream helper: oalgo$filterLiving(List<Entity>, AABB) -> List<Entity>
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$filterLiving",
            "(Ljava/util/List;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", null, null);
        InsnList hi = helper.instructions;
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        hi.add(loop);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/phys/AABB", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, next));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "intersects", "(Lnet/minecraft/world/phys/AABB;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, next));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(next);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/phys/AABB", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, loop));
        hi.add(done);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/phys/AABB", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, helper);

        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode end = n;
                while (end != null && !isCall(end, "java/util/stream/Stream", "collect", "(Ljava/util/stream/Collector;)Ljava/lang/Object;")) {
                    end = end.getNext();
                }
                if (end != null) {
                    int aabbVar = -1;
                    for (AbstractInsnNode k = n; k != end; k = k.getNext()) {
                        if (k instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) aabbVar = v.var;
                    }
                    require(aabbVar >= 0, "TeslaCoil aabbSmall var missing");
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, aabbVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterLiving", helper.desc, false));
                    tick.instructions.insertBefore(n, rep);
                    AbstractInsnNode cur = n;
                    while (cur != end) {
                        AbstractInsnNode nxt = cur.getNext();
                        tick.instructions.remove(cur);
                        cur = nxt;
                    }
                    tick.instructions.remove(end);
                    return true;
                }
            }
        }
        throw new IllegalStateException("TeslaCoil stream not found");
    }

    // -------------------------------------------------------------------------
    // 9. ExtractConveyor
    // -------------------------------------------------------------------------
    private static boolean patchExtractConveyor(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tickServer", "()V");
        MethodNode read = findMethod(cn, "readConveyorNBT", "(Lnet/minecraft/nbt/CompoundTag;)V");
        require(tick != null && read != null, "ExtractConveyor methods missing");
        if (hasMethod(cn, "oalgo$safeRotation")) return false;

        // Safe rotation lookup
        MethodNode rot = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeRotation",
            "(I)Lnet/minecraft/world/level/block/Rotation;", null, null);
        InsnList rl = rot.instructions;
        LabelNode lBad = new LabelNode();
        rl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Rotation", "values", "()[Lnet/minecraft/world/level/block/Rotation;", false));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBad));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        rl.add(new InsnNode(Opcodes.AALOAD));
        rl.add(new InsnNode(Opcodes.ARETURN));
        rl.add(lBad);
        rl.add(fnew(new Object[]{Opcodes.INTEGER, "[Lnet/minecraft/world/level/block/Rotation;"}, new Object[0]));
        rl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Rotation", "CLOCKWISE_180", "Lnet/minecraft/world/level/block/Rotation;"));
        rl.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, rot);

        boolean fixedRot = false;
        for (AbstractInsnNode n : read.instructions) {
            if (isCall(n, "net/minecraft/world/level/block/Rotation", "values", "()[Lnet/minecraft/world/level/block/Rotation;")) {
                AbstractInsnNode end = n;
                while (end != null && end.getOpcode() != Opcodes.AALOAD) end = end.getNext();
                require(end != null, "ExtractConveyor AALOAD missing");
                read.instructions.remove(n);
                read.instructions.insertBefore(end, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeRotation", rot.desc, false));
                read.instructions.remove(end);
                fixedRot = true;
                break;
            }
        }
        require(fixedRot, "ExtractConveyor Rotation.values() not found");

        // Add idle backoff: when `transferCooldown <= 0` and we reach end of tickServer without extracting, set transferCooldown = 4
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n : tick.instructions) {
            if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
        }
        require(lastRet != null, "ExtractConveyor return missing");
        // Check if we hit `lastRet` while `!isPowered() && transferCooldown <= 0` -> set cooldown=4
        // Note: on successful extract, line 136 sets transferCooldown=20 before returning!
        // So checking `if (this.transferCooldown <= 0 && !this.isPowered()) this.transferCooldown = 4;` right before lastRet is 100% safe!
        LabelNode skip = new LabelNode();
        InsnList backoff = new InsnList();
        backoff.add(new VarInsnNode(Opcodes.ALOAD, 0));
        backoff.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "transferCooldown", "I"));
        backoff.add(new JumpInsnNode(Opcodes.IFGT, skip));
        backoff.add(new VarInsnNode(Opcodes.ALOAD, 0));
        backoff.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isPowered", "()Z", false));
        backoff.add(new JumpInsnNode(Opcodes.IFNE, skip));
        backoff.add(new VarInsnNode(Opcodes.ALOAD, 0));
        backoff.add(new InsnNode(Opcodes.ICONST_4));
        backoff.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "transferCooldown", "I"));
        backoff.add(skip);
        backoff.add(fnew(new Object[]{cn.name}, new Object[0]));
        tick.instructions.insertBefore(lastRet, backoff);
        return true;
    }

    // -------------------------------------------------------------------------
    // 10. StripCurtainBlockEntity
    // -------------------------------------------------------------------------
    private static boolean patchStripCurtain(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tickServer", "()V");
        require(tick != null, "StripCurtain.tickServer missing");
        for (AbstractInsnNode n : tick.instructions) {
            if (isField(n, Opcodes.GETFIELD, cn.name, "redstoneSignal", "I")) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    // Check if already at top before getEntitiesOfClass
                    AbstractInsnNode p2 = prevReal(p);
                    if (p2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                        return false;
                    }
                    break;
                }
            }
        }
        // Right before `this.level.getEntitiesOfClass(...)`: skip if `this.isCeilingAttached() && this.redstoneSignal == 0`
        for (AbstractInsnNode n : tick.instructions) {
            if (isField(n, Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;")) {
                AbstractInsnNode after = nextReal(n);
                if (after instanceof LdcInsnNode) {
                    AbstractInsnNode aload0 = prevReal(n);
                    AbstractInsnNode ret = tick.instructions.getLast();
                    while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                    LabelNode lExit = new LabelNode();
                    tick.instructions.insertBefore(ret, lExit);
                    // Wait: ensure lExit has frame matching existing return label!
                    LabelNode lDoScan = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isCeilingAttached", "()Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, lDoScan));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "redstoneSignal", "I"));
                    guard.add(new JumpInsnNode(Opcodes.IFNE, lDoScan));
                    guard.add(new InsnNode(Opcodes.RETURN));
                    guard.add(lDoScan);
                    guard.add(fnew(new Object[]{cn.name}, new Object[0]));
                    tick.instructions.insertBefore(aload0, guard);
                    // Remove unused lExit
                    tick.instructions.remove(lExit);
                    return true;
                }
            }
        }
        throw new IllegalStateException("StripCurtain getEntitiesOfClass not found");
    }

    // -------------------------------------------------------------------------
    // 11. IEEntityBlock
    // -------------------------------------------------------------------------
    private static boolean patchIEEntityBlock(ClassNode cn) {
        MethodNode m = findMethod(cn, "areAllReplaceable", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/context/BlockPlaceContext;)Z");
        require(m != null, "IEEntityBlock.areAllReplaceable missing");
        boolean hasStream = false;
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "net/minecraft/core/BlockPos", "betweenClosedStream", null)) hasStream = true;
        }
        if (!hasStream) return false;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode loop = new LabelNode();
        LabelNode ok = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/context/BlockPlaceContext", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(loop);
        il.add(fnew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/world/item/context/BlockPlaceContext", "net/minecraft/world/level/Level", "java/util/Iterator"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ok));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/context/BlockPlaceContext", "getClickedFace", "()Lnet/minecraft/core/Direction;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/context/BlockPlaceContext", "at", "(Lnet/minecraft/world/item/context/BlockPlaceContext;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Lnet/minecraft/world/item/context/BlockPlaceContext;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "canBeReplaced", "(Lnet/minecraft/world/item/context/BlockPlaceContext;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, loop));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(ok);
        il.add(fnew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/world/item/context/BlockPlaceContext", "net/minecraft/world/level/Level", "java/util/Iterator"}, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 12. ItemBatcherBlockEntity
    // -------------------------------------------------------------------------
    private static boolean patchItemBatcher(ClassNode cn) {
        MethodNode calc = findMethod(cn, "calculateRedstoneOutputs", "()Ljava/util/Set;");
        MethodNode recv = findMethod(cn, "receiveMessageFromClient", "(Lnet/minecraft/nbt/CompoundTag;)V");
        MethodNode read = findMethod(cn, "readCustomNBT", null);
        require(calc != null && recv != null && read != null, "ItemBatcher methods missing");
        if (hasMethod(cn, "oalgo$safeMode")) return false;

        String modeCls = "blusunrize/immersiveengineering/common/blocks/wooden/ItemBatcherBlockEntity$BatchMode";
        MethodNode sm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeMode", "(I)L" + modeCls + ";", null, null);
        InsnList sl = sm.instructions;
        LabelNode lBad = new LabelNode();
        sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, modeCls, "values", "()[L" + modeCls + ";", false));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        sl.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        sl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBad));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        sl.add(new InsnNode(Opcodes.AALOAD));
        sl.add(new InsnNode(Opcodes.ARETURN));
        sl.add(lBad);
        sl.add(fnew(new Object[]{Opcodes.INTEGER, "[L" + modeCls + ";"}, new Object[0]));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new InsnNode(Opcodes.AALOAD));
        sl.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, sm);

        // Replace BatchMode.values()[idx] in both read & recv
        for (MethodNode mm : new MethodNode[]{read, recv}) {
            for (AbstractInsnNode n : mm.instructions) {
                if (isCall(n, modeCls, "values", "()[L" + modeCls + ";")) {
                    AbstractInsnNode end = n;
                    while (end != null && end.getOpcode() != Opcodes.AALOAD) end = end.getNext();
                    require(end != null, "ItemBatcher AALOAD missing");
                    mm.instructions.remove(n);
                    mm.instructions.insertBefore(end, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeMode", sm.desc, false));
                    mm.instructions.remove(end);
                    break;
                }
            }
        }

        // Bounds-check redstoneColor_slot in receiveMessageFromClient
        MethodNode setColor = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$setColorSafe", "(II)V", null, null);
        InsnList cl = setColor.instructions;
        LabelNode lRet = new LabelNode();
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "redstoneColors", "Lnet/minecraft/core/NonNullList;"));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/DyeColor", "byId", "(I)Lnet/minecraft/world/item/DyeColor;", false));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        cl.add(new InsnNode(Opcodes.POP));
        cl.add(lRet);
        cl.add(fnew(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        cl.add(new InsnNode(Opcodes.RETURN));
        addMethod(cn, setColor);

        recv.instructions.clear();
        recv.tryCatchBlocks.clear();
        recv.localVariables = null;
        InsnList ri = recv.instructions;
        LabelNode r1 = new LabelNode();
        LabelNode r2 = new LabelNode();
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("batchMode"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "contains", "(Ljava/lang/String;)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, r1));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("batchMode"));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getByteOr", "(Ljava/lang/String;B)B", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeMode", sm.desc, false));
        ri.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "batchMode", "L" + modeCls + ";"));
        ri.add(r1);
        ri.add(fnew(new Object[]{cn.name, "net/minecraft/nbt/CompoundTag"}, new Object[0]));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("redstoneColor_slot"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "contains", "(Ljava/lang/String;)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, r2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("redstoneColor_val"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "contains", "(Ljava/lang/String;)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, r2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("redstoneColor_slot"));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getIntOr", "(Ljava/lang/String;I)I", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("redstoneColor_val"));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getIntOr", "(Ljava/lang/String;I)I", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$setColorSafe", "(II)V", false));
        ri.add(r2);
        ri.add(fnew(new Object[]{cn.name, "net/minecraft/nbt/CompoundTag"}, new Object[0]));
        ri.add(new InsnNode(Opcodes.RETURN));

        // Zero-stream calculateRedstoneOutputs using EnumSet
        calc.instructions.clear();
        calc.tryCatchBlocks.clear();
        calc.localVariables = null;
        InsnList ci = calc.instructions;
        LabelNode cLoop = new LabelNode();
        LabelNode cSkip = new LabelNode();
        LabelNode cDone = new LabelNode();
        LabelNode cLoop2 = new LabelNode();
        LabelNode cSkip2 = new LabelNode();
        LabelNode cDone2 = new LabelNode();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/EnumMap"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/item/DyeColor;")));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/EnumMap", "<init>", "(Ljava/lang/Class;)V", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ci.add(cLoop);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", Opcodes.INTEGER}, new Object[0]));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ci.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPGE, cDone));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "filters", "Lnet/minecraft/core/NonNullList;"));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, cSkip));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "redstoneColors", "Lnet/minecraft/core/NonNullList;"));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/DyeColor"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isFilterMatched", "(I)Z", false));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 5));
        LabelNode cPut = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new JumpInsnNode(Opcodes.IFNULL, cPut));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ci.add(new InsnNode(Opcodes.IAND));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ci.add(cPut);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", Opcodes.INTEGER, "net/minecraft/world/item/DyeColor", "java/lang/Boolean", Opcodes.INTEGER}, new Object[0]));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        ci.add(new InsnNode(Opcodes.POP));
        ci.add(cSkip);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", Opcodes.INTEGER}, new Object[0]));
        ci.add(new IincInsnNode(2, 1));
        ci.add(new JumpInsnNode(Opcodes.GOTO, cLoop));
        ci.add(cDone);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", Opcodes.INTEGER}, new Object[0]));
        ci.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/item/DyeColor;")));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/EnumSet", "noneOf", "(Ljava/lang/Class;)Ljava/util/EnumSet;", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ci.add(cLoop2);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", "java/util/Set", "java/util/Iterator"}, new Object[0]));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cDone2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cSkip2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/DyeColor"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        ci.add(new InsnNode(Opcodes.POP));
        ci.add(cSkip2);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", "java/util/Set", "java/util/Iterator"}, new Object[0]));
        ci.add(new JumpInsnNode(Opcodes.GOTO, cLoop2));
        ci.add(cDone2);
        ci.add(fnew(new Object[]{cn.name, "java/util/Map", "java/util/Set", "java/util/Iterator"}, new Object[0]));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 13. NoisyToolSoundHandler
    // -------------------------------------------------------------------------
    private static boolean patchNoisyToolSoundHandler(ClassNode cn) {
        MethodNode harvest = findMethod(cn, "harvestCheck", null);
        MethodNode attack = findMethod(cn, "serverSideAttackCheck", null);
        require(harvest != null && attack != null, "NoisyToolSoundHandler methods missing");
        if (hasField(cn, MARKER)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));

        // In serverSideAttackCheck: guard at top `if (ev.getEntity().level().isClientSide()) return;`
        attack.localVariables = null;
        harvest.localVariables = null;
        LabelNode aOk = new LabelNode();
        InsnList ag = new InsnList();
        ag.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ag.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingIncomingDamageEvent", "getEntity", "()Lnet/minecraft/world/entity/LivingEntity;", false));
        ag.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "level", "()Lnet/minecraft/world/level/Level;", false));
        ag.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        ag.add(new JumpInsnNode(Opcodes.IFEQ, aOk));
        ag.add(new InsnNode(Opcodes.RETURN));
        ag.add(aOk);
        ag.add(fnew(new Object[]{"net/neoforged/neoforge/event/entity/living/LivingIncomingDamageEvent"}, new Object[0]));
        attack.instructions.insert(ag);

        // In harvestCheck: right before sendToPlayersTrackingEntity, check !ev.getLevel().isClientSide()
        boolean patchedHarvest = false;
        for (AbstractInsnNode n : harvest.instructions) {
            if (isCall(n, "net/neoforged/neoforge/network/PacketDistributor", "sendToPlayersTrackingEntity", null)) {
                // Find the preceding LabelNode (75:), then insert before its first real instruction so its FrameNode stays bound to the label
                AbstractInsnNode start = n;
                while (start != null && !(start instanceof LabelNode)) start = start.getPrevious();
                require(start != null, "NoisyToolSoundHandler harvest label missing");
                AbstractInsnNode firstInsn = nextReal(start);
                require(firstInsn != null, "NoisyToolSoundHandler harvest firstInsn missing");
                LabelNode lProceed = new LabelNode();
                InsnList hg = new InsnList();
                hg.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$LeftClickBlock", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                hg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                hg.add(new JumpInsnNode(Opcodes.IFEQ, lProceed));
                hg.add(new InsnNode(Opcodes.RETURN));
                hg.add(lProceed);
                hg.add(fnew(new Object[]{
                    "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$LeftClickBlock",
                    "net/minecraft/world/entity/LivingEntity",
                    "net/minecraft/core/BlockPos"
                }, new Object[0]));
                harvest.instructions.insertBefore(firstInsn, hg);
                patchedHarvest = true;
                break;
            }
        }
        require(patchedHarvest, "NoisyToolSoundHandler harvest sendToPlayersTrackingEntity missing");
        return true;
    }

    // -------------------------------------------------------------------------
    // 14. blusunrize/lib/manual/gui/ManualScreen (6,080 1x1 blits -> 5 stretched)
    // -------------------------------------------------------------------------
    private static boolean patchLibManualScreen(ClassNode cn) {
        MethodNode m = findMethod(cn, "extractBackground", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        require(m != null, "lib ManualScreen.extractBackground missing");
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit",
                "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIIIII)V")) {
                return false;
            }
        }

        // Replace entire extractBackground with exact identical visuals using 12-arg stretched blit
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        String blit10 = "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIII)V";
        String blit12 = "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIIIII)V";
        LabelNode lEnd = new LabelNode();
        LabelNode lSkipSearch = new LabelNode();

        // Main background
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texture", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiLeft", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiTop", "I"));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "xSize", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "ySize", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit", blit10, false));

        // if (this.searchField != null)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "searchField", "Lnet/minecraft/client/gui/components/EditBox;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "searchField", "Lnet/minecraft/client/gui/components/EditBox;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/EditBox", "getValue", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // l
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lSkipSearch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "texture", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiLeft", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 166));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guiTop", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 74));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 136));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 120));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new LdcInsnNode(238.0F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit", blit10, false));
        il.add(lSkipSearch);
        il.add(fnew(new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER}, new Object[0]));

        // if (this.suggestionList.isVisible())
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "suggestionList", "Lblusunrize/lib/manual/gui/ClickableList;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/lib/manual/gui/ClickableList", "isVisible", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        // Header pointer (174, 100, u=214, v=212, w=16, h=26)
        emitBlit10(il, cn.name, 174, 100, 214.0F, 212.0F, 16, 26, blit10);
        // h = suggestionList.getHeight() -> var 3; w = 76 -> var 4
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "suggestionList", "Lblusunrize/lib/manual/gui/ClickableList;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/lib/manual/gui/ClickableList", "getHeight", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // 4 corners
        emitBlit10(il, cn.name, 174, 116, 230.0F, 212.0F, 16, 16, blit10);
        emitBlit10H(il, cn.name, 174, 132, 3, 230.0F, 228.0F, 16, 10, blit10);
        emitBlit10(il, cn.name, 266, 116, 246.0F, 212.0F, 10, 16, blit10);
        emitBlit10H(il, cn.name, 266, 132, 3, 246.0F, 228.0F, 10, 10, blit10);
        // 5 stretched edges/center replacing 6,080+ 1x1 blit calls!
        // Left edge: (174, 132, u=230, v=228, drawW=16, drawH=h, regW=16, regH=1)
        emitBlit12(il, cn.name, 174, 132, 0, 230.0F, 228.0F, 16, -1, 16, 1, blit12);
        // Center fill: (190, 132, u=246, v=228, drawW=76, drawH=h, regW=1, regH=1)
        emitBlit12(il, cn.name, 190, 132, 0, 246.0F, 228.0F, 76, -1, 1, 1, blit12);
        // Right edge: (266, 132, u=246, v=228, drawW=10, drawH=h, regW=10, regH=1)
        emitBlit12(il, cn.name, 266, 132, 0, 246.0F, 228.0F, 10, -1, 10, 1, blit12);
        // Top edge: (190, 116, u=246, v=212, drawW=76, drawH=16, regW=1, regH=16)
        emitBlit12(il, cn.name, 190, 116, 0, 246.0F, 212.0F, 76, 16, 1, 16, blit12);
        // Bottom edge: (190, 132+h, u=246, v=228, drawW=76, drawH=10, regW=1, regH=10)
        emitBlit12(il, cn.name, 190, 132, 3, 246.0F, 228.0F, 76, 10, 1, 10, blit12);

        il.add(lEnd);
        il.add(fnew(new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static void emitBlit10(InsnList il, String owner, int ox, int oy, float u, float v, int w, int h, String desc) {
        emitBlit10H(il, owner, ox, oy, 0, u, v, w, h, desc);
    }

    private static void emitBlit10H(InsnList il, String owner, int ox, int oy, int addHVar, float u, float v, int w, int h, String desc) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "texture", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "guiLeft", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, ox));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "guiTop", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, oy));
        il.add(new InsnNode(Opcodes.IADD));
        if (addHVar > 0) {
            il.add(new VarInsnNode(Opcodes.ILOAD, addHVar));
            il.add(new InsnNode(Opcodes.IADD));
        }
        il.add(new LdcInsnNode(u));
        il.add(new LdcInsnNode(v));
        il.add(new IntInsnNode(Opcodes.BIPUSH, w));
        il.add(new IntInsnNode(Opcodes.BIPUSH, h));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit", desc, false));
    }

    private static void emitBlit12(InsnList il, String owner, int ox, int oy, int addHVar, float u, float v, int drawW, int drawH, int regW, int regH, String desc) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "texture", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "guiLeft", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, ox));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "guiTop", "I"));
        il.add(new IntInsnNode(Opcodes.SIPUSH, oy));
        il.add(new InsnNode(Opcodes.IADD));
        if (addHVar > 0) {
            il.add(new VarInsnNode(Opcodes.ILOAD, addHVar));
            il.add(new InsnNode(Opcodes.IADD));
        }
        il.add(new LdcInsnNode(u));
        il.add(new LdcInsnNode(v));
        il.add(new IntInsnNode(Opcodes.BIPUSH, drawW));
        il.add(drawH < 0 ? new VarInsnNode(Opcodes.ILOAD, 3) : new IntInsnNode(Opcodes.BIPUSH, drawH));
        il.add(new IntInsnNode(Opcodes.BIPUSH, regW));
        il.add(new IntInsnNode(Opcodes.BIPUSH, regH));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit", desc, false));
    }

    // -------------------------------------------------------------------------
    // 15. ShaderMinecartRenderer
    // -------------------------------------------------------------------------
    private static boolean patchShaderMinecartRenderer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$partStr")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO_PARTS", "[Ljava/lang/String;", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        require(clinit != null, "ShaderMinecartRenderer <clinit> missing");
        AbstractInsnNode lastRet = clinit.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
        InsnList initArr = new InsnList();
        initArr.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        initArr.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        for (int i = 0; i < 16; i++) {
            initArr.add(new InsnNode(Opcodes.DUP));
            initArr.add(new IntInsnNode(Opcodes.BIPUSH, i));
            initArr.add(new LdcInsnNode(Integer.toString(i)));
            initArr.add(new InsnNode(Opcodes.AASTORE));
        }
        initArr.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_PARTS", "[Ljava/lang/String;"));
        clinit.instructions.insertBefore(lastRet, initArr);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$partStr", "(I)Ljava/lang/String;", null, null);
        InsnList hl = helper.instructions;
        LabelNode lFb = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new JumpInsnNode(Opcodes.IFLT, lFb));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFb));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_PARTS", "[Ljava/lang/String;"));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new InsnNode(Opcodes.AALOAD));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lFb);
        hl.add(fnew(new Object[]{Opcodes.INTEGER}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, helper);

        MethodNode render = findMethod(cn, "render", null);
        require(render != null, "ShaderMinecartRenderer.render missing");
        int replaced = 0;
        List<AbstractInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n : render.instructions) {
            if (n instanceof InvokeDynamicInsnNode idi && idi.bsm != null && idi.bsm.getOwner().equals("java/lang/invoke/StringConcatFactory")) {
                targets.add(n);
            } else if (isCall(n, "java/lang/Integer", "toString", "(I)Ljava/lang/String;")) {
                targets.add(n);
            }
        }
        for (AbstractInsnNode n : targets) {
            render.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$partStr", "(I)Ljava/lang/String;", false));
            replaced++;
        }
        require(replaced >= 2, "ShaderMinecartRenderer expected >=2 part string sites, got " + replaced);
        return true;
    }

    // -------------------------------------------------------------------------
    // Generic helper for IG ChemicalReactor / SmallChemicalReactor noneMatch
    // -------------------------------------------------------------------------
    private static boolean replaceChemicalQueueNoneMatch(ClassNode cn, String recipeCls) {
        MethodNode m = findMethod(cn, "tickServer", null);
        require(m != null, cn.name + ".tickServer missing");
        if (hasMethod(cn, "oalgo$queueAcceptsItem")) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$queueAcceptsItem",
            "(Ljava/util/List;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)Z", null, null);
        InsnList hi = helper.instructions;
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode match = new LabelNode();
        LabelNode ok = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        hi.add(loop);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, ok));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "blusunrize/immersiveengineering/common/blocks/multiblocks/process/MultiblockProcess"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/common/blocks/multiblocks/process/MultiblockProcess", "getRecipe", "(Lnet/minecraft/world/level/Level;)Lblusunrize/immersiveengineering/api/crafting/MultiblockRecipe;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, recipeCls));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, match));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, recipeCls, "itemInput", "Lblusunrize/immersiveengineering/api/crafting/IngredientWithSize;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/api/crafting/IngredientWithSize", "testIgnoringSize", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, next));
        hi.add(match);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, Opcodes.INTEGER, recipeCls}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(next);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, Opcodes.INTEGER, recipeCls}, new Object[0]));
        hi.add(new IincInsnNode(4, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, loop));
        hi.add(ok);
        hi.add(fnew(new Object[]{"java/util/List", "net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        addMethod(cn, helper);

        boolean replaced = false;
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode end = n;
                while (end != null && !isCall(end, "java/util/stream/Stream", "noneMatch", "(Ljava/util/function/Predicate;)Z")) {
                    end = end.getNext();
                }
                require(end != null, cn.name + " noneMatch missing");
                // Capture ctx var (1) and itemStack var (last ALOAD before noneMatch)
                int stackVar = -1;
                for (AbstractInsnNode k = n; k != end; k = k.getNext()) {
                    if (k instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) stackVar = v.var;
                }
                require(stackVar >= 0, cn.name + " itemStack var missing");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "getLevel", "()Lblusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel;", true));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "getRawLevel", "()Lnet/minecraft/world/level/Level;", true));
                rep.add(new VarInsnNode(Opcodes.ALOAD, stackVar));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$queueAcceptsItem", helper.desc, false));
                m.instructions.insertBefore(n, rep);
                AbstractInsnNode cur = n;
                while (cur != end) {
                    AbstractInsnNode nxt = cur.getNext();
                    m.instructions.remove(cur);
                    cur = nxt;
                }
                m.instructions.remove(end);
                replaced = true;
                break;
            }
        }
        require(replaced, cn.name + " stream not found");
        return true;
    }

    // -------------------------------------------------------------------------
    // 16. IG ChemicalReactorLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGChemicalReactor(ClassNode cn) {
        if (!replaceChemicalQueueNoneMatch(cn, "com/igteam/immersivegeology/common/block/multiblocks/recipe/ChemicalRecipe")) {
            return false;
        }
        MethodNode m = findMethod(cn, "tickServer", null);
        // Gate tail requestMasterBESync() on `state.processor.getQueueSize() > 0`
        AbstractInsnNode lastSync = null;
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "requestMasterBESync", "()V")) {
                lastSync = n;
            }
        }
        require(lastSync != null, "ChemicalReactorLogic tail sync missing");
        AbstractInsnNode aloadCtx = prevReal(lastSync);
        require(aloadCtx instanceof VarInsnNode v && v.var == 1, "ChemicalReactorLogic aload ctx missing");
        LabelNode skip = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 2)); // state
        g.add(new FieldInsnNode(Opcodes.GETFIELD, "com/igteam/immersivegeology/common/block/multiblocks/logic/ChemicalReactorLogic$State", "processor", "Lblusunrize/immersiveengineering/common/blocks/multiblocks/process/MultiblockProcessor$InMachineProcessor;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/common/blocks/multiblocks/process/MultiblockProcessor$InMachineProcessor", "getQueueSize", "()I", false));
        g.add(new JumpInsnNode(Opcodes.IFLE, skip));
        m.instructions.insertBefore(aloadCtx, g);
        m.instructions.insert(lastSync, skip);
        m.instructions.insert(skip, fnew(new Object[]{cn.name,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext",
            "com/igteam/immersivegeology/common/block/multiblocks/logic/ChemicalReactorLogic$State",
            Opcodes.INTEGER}, new Object[0]));
        return true;
    }

    // -------------------------------------------------------------------------
    // 17. IG SmallChemicalReactorLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGSmallChemicalReactor(ClassNode cn) {
        return replaceChemicalQueueNoneMatch(cn, "com/igteam/immersivegeology/common/block/multiblocks/recipe/BasicChemicalRecipe");
    }

    // -------------------------------------------------------------------------
    // 18. IG BasicChemicalProcessor
    // -------------------------------------------------------------------------
    private static boolean patchBasicChemicalProcessor(ClassNode cn) {
        MethodNode m = findMethod(cn, "tickServer", null);
        require(m != null, "BasicChemicalProcessor.tickServer missing");
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                // Pattern: aload 6; stream(); findFirst(); astore 7; aload 7; get(); checkcast ...
                AbstractInsnNode findFirst = nextReal(n);
                AbstractInsnNode astore7 = nextReal(findFirst);
                AbstractInsnNode aload7 = nextReal(astore7);
                AbstractInsnNode getCall = nextReal(aload7);
                require(isCall(findFirst, "java/util/stream/Stream", "findFirst", "()Ljava/util/Optional;")
                    && isCall(getCall, "java/util/Optional", "get", "()Ljava/lang/Object;"),
                    "BasicChemicalProcessor pattern mismatch");
                m.instructions.insertBefore(n, new InsnNode(Opcodes.ICONST_0));
                m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                m.instructions.remove(n);
                m.instructions.remove(findFirst);
                m.instructions.remove(astore7);
                m.instructions.remove(aload7);
                m.instructions.remove(getCall);
                // Replace stale java/util/Optional slot 7 in any expanded FrameNode with TOP
                for (AbstractInsnNode fnNode : m.instructions) {
                    if (fnNode instanceof FrameNode fn && fn.local != null && fn.local.size() > 7
                        && "java/util/Optional".equals(fn.local.get(7))) {
                        fn.local.set(7, Opcodes.TOP);
                    }
                }
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 19. IG AlternatorLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGAlternator(ClassNode cn) {
        if (hasMethod(cn, "oalgo$collectNonNull")) return false;
        MethodNode pf = findMethod(cn, "provideFlux", null);
        MethodNode tick = findMethod(cn, "tickServer", null);
        require(pf != null && tick != null, "IG AlternatorLogic methods missing");
        require(replaceSupplierStreamCollect(cn, pf), "IG AlternatorLogic stream missing");

        // Gate tail ctx.markDirtyAndSync() on `state.rotation_speed > 0.0F || state.target_rotation > 0.0F`
        AbstractInsnNode lastSync = null;
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "markDirtyAndSync", "()V")) {
                lastSync = n;
            }
        }
        require(lastSync != null, "IG AlternatorLogic tail markDirtyAndSync missing");
        AbstractInsnNode aloadCtx = prevReal(lastSync);
        String st = "com/igteam/immersivegeology/common/block/multiblocks/logic/AlternatorLogic$State";
        LabelNode doSync = new LabelNode();
        LabelNode skip = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, st, "rotation_speed", "F"));
        g.add(new InsnNode(Opcodes.FCONST_0));
        g.add(new InsnNode(Opcodes.FCMPL));
        g.add(new JumpInsnNode(Opcodes.IFGT, doSync));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, st, "target_rotation", "F"));
        g.add(new InsnNode(Opcodes.FCONST_0));
        g.add(new InsnNode(Opcodes.FCMPL));
        g.add(new JumpInsnNode(Opcodes.IFLE, skip));
        g.add(doSync);
        g.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st}, new Object[0]));
        tick.instructions.insertBefore(aloadCtx, g);
        tick.instructions.insert(lastSync, skip);
        tick.instructions.insert(skip, fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st}, new Object[0]));
        return true;
    }

    // -------------------------------------------------------------------------
    // 20. IG SteamTurbineLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGSteamTurbine(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tickServer", null);
        require(tick != null, "IG SteamTurbineLogic.tickServer missing");
        String st = "com/igteam/immersivegeology/common/block/multiblocks/logic/SteamTurbineLogic$State";
        if (hasField(cn, MARKER)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));

        // 1. Fix infinite-power bug: `state.rotation_speed = Math.round(state.rotation)` -> `0.0F`
        boolean fixedRound = false;
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "java/lang/Math", "round", "(F)I")) {
                AbstractInsnNode i2f = nextReal(n);
                AbstractInsnNode put = nextReal(i2f);
                if (i2f != null && i2f.getOpcode() == Opcodes.I2F && isField(put, Opcodes.PUTFIELD, st, "rotation_speed", "F")) {
                    // Pop state.rotation arg (ALOAD 2, GETFIELD rotation, round, I2F) and push FCONST_0
                    AbstractInsnNode getRot = prevReal(n);
                    AbstractInsnNode a2 = prevReal(getRot);
                    require(isField(getRot, Opcodes.GETFIELD, st, "rotation", "F"), "SteamTurbine GETFIELD rotation mismatch");
                    tick.instructions.insertBefore(a2, new InsnNode(Opcodes.FCONST_0));
                    tick.instructions.remove(a2);
                    tick.instructions.remove(getRot);
                    tick.instructions.remove(n);
                    tick.instructions.remove(i2f);
                    fixedRound = true;
                    break;
                }
            }
        }
        require(fixedRound, "SteamTurbine Math.round bug not found");

        // 2. Drop dead self-comparison `if (active) { int tank_amount = steam.getFluidAmount(); if (tank_amount != steam.getFluidAmount()) requestMasterBESync(); }`
        AbstractInsnNode firstSync = null, lastSync = null;
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "requestMasterBESync", "()V")) {
                if (firstSync == null) firstSync = n;
                lastSync = n;
            }
        }
        require(firstSync != null && lastSync != null && firstSync != lastSync, "SteamTurbine sync calls mismatch");
        // Neutralize dead firstSync (pop ctx)
        AbstractInsnNode pFirst = prevReal(firstSync);
        tick.instructions.remove(pFirst);
        tick.instructions.remove(firstSync);

        // 3. Gate tail lastSync on `state.active || state.rotation_speed > 0.0F`
        AbstractInsnNode aloadCtx = prevReal(lastSync);
        LabelNode doSync = new LabelNode();
        LabelNode skip = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, st, "active", "Z"));
        g.add(new JumpInsnNode(Opcodes.IFNE, doSync));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, st, "rotation_speed", "F"));
        g.add(new InsnNode(Opcodes.FCONST_0));
        g.add(new InsnNode(Opcodes.FCMPL));
        g.add(new JumpInsnNode(Opcodes.IFLE, skip));
        g.add(doSync);
        g.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st, Opcodes.INTEGER}, new Object[0]));
        tick.instructions.insertBefore(aloadCtx, g);
        tick.instructions.insert(lastSync, skip);
        tick.instructions.insert(skip, fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st, Opcodes.INTEGER}, new Object[0]));
        return true;
    }

    // -------------------------------------------------------------------------
    // 21. IG CoreDrillLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGCoreDrill(ClassNode cn) {
        if (hasField(cn, "OALGO_RANDOM")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO_RANDOM", "Ljava/util/Random;", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        require(clinit != null, "CoreDrillLogic <clinit> missing");
        AbstractInsnNode lastRet = clinit.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
        InsnList ri = new InsnList();
        ri.add(new TypeInsnNode(Opcodes.NEW, "java/util/Random"));
        ri.add(new InsnNode(Opcodes.DUP));
        ri.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Random", "<init>", "()V", false));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_RANDOM", "Ljava/util/Random;"));
        clinit.instructions.insertBefore(lastRet, ri);

        // Replace all `new Random()` in animateDrill & tickServer with GETSTATIC OALGO_RANDOM
        for (String mn : new String[]{"animateDrill", "tickServer"}) {
            MethodNode m = findMethod(cn, mn, null);
            require(m != null, "CoreDrillLogic." + mn + " missing");
            List<AbstractInsnNode> news = new ArrayList<>();
            for (AbstractInsnNode n : m.instructions) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/Random")) {
                    news.add(n);
                }
            }
            for (AbstractInsnNode n : news) {
                AbstractInsnNode dup = nextReal(n);
                AbstractInsnNode init = nextReal(dup);
                require(dup != null && dup.getOpcode() == Opcodes.DUP && isCall(init, "java/util/Random", "<init>", "()V"),
                    "CoreDrillLogic new Random() pattern mismatch");
                m.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO_RANDOM", "Ljava/util/Random;"));
                m.instructions.remove(dup);
                m.instructions.remove(init);
            }
        }

        // Gate tail requestMasterBESync() on `state.renderAsActive || state.drill_spin_rate != 0.0F`
        MethodNode tick = findMethod(cn, "tickServer", null);
        String st = "com/igteam/immersivegeology/common/block/multiblocks/logic/CoreDrillLogic$State";
        AbstractInsnNode lastSync = null;
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "requestMasterBESync", "()V")) {
                lastSync = n;
            }
        }
        require(lastSync != null, "CoreDrillLogic tail sync missing");
        AbstractInsnNode aloadCtx = prevReal(lastSync);
        LabelNode doSync = new LabelNode();
        LabelNode skip = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, st, "renderAsActive", "Z"));
        g.add(new JumpInsnNode(Opcodes.IFNE, doSync));
        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, st, "drill_spin_rate", "F"));
        g.add(new InsnNode(Opcodes.FCONST_0));
        g.add(new InsnNode(Opcodes.FCMPL));
        g.add(new JumpInsnNode(Opcodes.IFEQ, skip));
        g.add(doSync);
        g.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st, Opcodes.INTEGER}, new Object[0]));
        tick.instructions.insertBefore(aloadCtx, g);
        tick.instructions.insert(lastSync, skip);
        tick.instructions.insert(skip, fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st, Opcodes.INTEGER}, new Object[0]));
        return true;
    }

    // -------------------------------------------------------------------------
    // 22. IG RevFurnaceLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGRevFurnace(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tickServer", null);
        require(tick != null, "RevFurnaceLogic.tickServer missing");
        if (hasField(cn, MARKER)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));
        String st = "com/igteam/immersivegeology/common/block/multiblocks/logic/RevFurnaceLogic$State";
        AbstractInsnNode lastSync = null;
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "requestMasterBESync", "()V")) {
                lastSync = n;
            }
        }
        require(lastSync != null, "RevFurnaceLogic tail sync missing");
        AbstractInsnNode aloadCtx = prevReal(lastSync);
        LabelNode skip = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ILOAD, 4)); // anyActive
        g.add(new JumpInsnNode(Opcodes.IFEQ, skip));
        tick.instructions.insertBefore(aloadCtx, g);
        tick.instructions.insert(lastSync, skip);
        tick.instructions.insert(skip, fnew(new Object[]{cn.name,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext",
            st, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel",
            Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        return true;
    }

    // -------------------------------------------------------------------------
    // 23 & 24. IG CentrifugeLogic & CrystallizerLogic (drop redundant syncs after drainOutputTank)
    // -------------------------------------------------------------------------
    private static boolean dropRedundantSyncAfterDrain(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode tick = findMethod(cn, "tickServer", null);
        require(tick != null, cn.name + ".tickServer missing");
        int removed = 0;
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, cn.name, "drainOutputTank", null)) {
                AbstractInsnNode nxt = nextReal(n);
                AbstractInsnNode sync = nextReal(nxt);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD
                    && isCall(sync, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "requestMasterBESync", "()V")) {
                    toRemove.add(nxt);
                    toRemove.add(sync);
                    removed++;
                }
            }
        }
        require(removed >= 1, cn.name + " redundant sync not found");
        for (AbstractInsnNode r : toRemove) tick.instructions.remove(r);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));
        return true;
    }

    // -------------------------------------------------------------------------
    // 25. IG GravitySeparatorLogic
    // -------------------------------------------------------------------------
    private static boolean patchIGGravitySeparator(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tickServer", null);
        MethodNode coll = findMethod(cn, "onEntityCollision", null);
        require(tick != null && coll != null, "GravitySeparatorLogic methods missing");
        if (hasField(cn, MARKER)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));

        String st = "com/igteam/immersivegeology/common/block/multiblocks/logic/GravitySeparatorLogic$State";
        String proc = "com/igteam/immersivegeology/common/block/multiblocks/logic/helper/SeparatorProcess";

        // Rewrite tickServer: skip when fluid<=0 or queue empty; single toArray snapshot; lazy removalList
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        InsnList ti = tick.instructions;
        LabelNode lEnd = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNotDone = new LabelNode();
        LabelNode lLazyOk = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lCheckActive = new LabelNode();
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "getState", "()Ljava/lang/Object;", true));
        ti.add(new TypeInsnNode(Opcodes.CHECKCAST, st));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 2)); // state
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "tank", "Lblusunrize/immersiveengineering/api/compat/transfer/FluidTank;"));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/api/compat/transfer/FluidTank", "getFluidAmount", "()I", false));
        ti.add(new JumpInsnNode(Opcodes.IFLE, lEnd));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "separatorProcessesQueue", "Ljava/util/ArrayList;"));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        ti.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "getLevel", "()Lblusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel;", true));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 3)); // mbLevel
        ti.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "getRawLevel", "()Lnet/minecraft/world/level/Level;", true));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 4)); // rawLevel
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "renderAsActive", "Z"));
        ti.add(new VarInsnNode(Opcodes.ISTORE, 5)); // wasActive
        ti.add(new InsnNode(Opcodes.ACONST_NULL));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 6)); // ArrayList removalList = null
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "separatorProcessesQueue", "Ljava/util/ArrayList;"));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new TypeInsnNode(Opcodes.ANEWARRAY, proc));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        ti.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + proc + ";"));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 7)); // snap
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new VarInsnNode(Opcodes.ISTORE, 8)); // i
        ti.add(lLoop);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER}, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ti.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ti.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterLoop));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ti.add(new InsnNode(Opcodes.AALOAD));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 9)); // p
        ti.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "tank", "Lblusunrize/immersiveengineering/api/compat/transfer/FluidTank;"));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, proc, "processStep", "(Lnet/minecraft/world/level/Level;Lblusunrize/immersiveengineering/api/compat/transfer/FluidTank;)Z", false));
        LabelNode lNotDirty = new LabelNode();
        ti.add(new JumpInsnNode(Opcodes.IFEQ, lNotDirty));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "markMasterDirty", "()V", true));
        ti.add(lNotDirty);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER, proc}, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, proc, "isProcessFinished", "()Z", false));
        ti.add(new JumpInsnNode(Opcodes.IFEQ, lNotDone));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "output", "Lblusunrize/immersiveengineering/common/util/DroppingMultiblockOutput;"));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, proc, "getCurrentOutput", "()Lnet/minecraft/world/item/ItemStack;", false));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/common/util/DroppingMultiblockOutput", "insertOrDrop", "(Lnet/minecraft/world/item/ItemStack;Lblusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel;)V", false));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, proc, "outputByproduct", "()Z", false));
        LabelNode lNoByprod = new LabelNode();
        ti.add(new JumpInsnNode(Opcodes.IFEQ, lNoByprod));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "secondary", "Lblusunrize/immersiveengineering/common/util/DroppingMultiblockOutput;"));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, proc, "getCurrentByproduct", "()Lnet/minecraft/world/item/ItemStack;", false));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "blusunrize/immersiveengineering/common/util/DroppingMultiblockOutput", "insertOrDrop", "(Lnet/minecraft/world/item/ItemStack;Lblusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel;)V", false));
        ti.add(lNoByprod);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER, proc}, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ti.add(new JumpInsnNode(Opcodes.IFNONNULL, lLazyOk));
        ti.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ti.add(lLazyOk);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER, proc}, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "markDirtyAndSync", "()V", true));
        ti.add(lNotDone);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER}, new Object[0]));
        ti.add(new IincInsnNode(8, 1));
        ti.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ti.add(lAfterLoop);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER}, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ti.add(new JumpInsnNode(Opcodes.IFNULL, lCheckActive));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "separatorProcessesQueue", "Ljava/util/ArrayList;"));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "removeAll", "(Ljava/util/Collection;)Z", false));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(lCheckActive);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st,
            "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "net/minecraft/world/level/Level",
            Opcodes.INTEGER, "java/util/ArrayList", "[L" + proc + ";", Opcodes.INTEGER}, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, st, "renderAsActive", "Z"));
        ti.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lEnd));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "requestMasterBESync", "()V", true));
        ti.add(lEnd);
        ti.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", st}, new Object[0]));
        ti.add(new InsnNode(Opcodes.RETURN));

        // Rewrite onEntityCollision cleanly: no markDirtyAndSync() spam on cooldown ticks or rejected items
        coll.instructions.clear();
        coll.tryCatchBlocks.clear();
        coll.localVariables = null;
        InsnList ci = coll.instructions;
        LabelNode cEnd = new LabelNode();
        LabelNode cTryInsert = new LabelNode();
        LabelNode cDiscard = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/item/ItemEntity"));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/item/ItemEntity"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "getState", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, st));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, st, "insert_cooldown", "I"));
        ci.add(new JumpInsnNode(Opcodes.IFLE, cTryInsert));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, st, "insert_cooldown", "I"));
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new InsnNode(Opcodes.ISUB));
        ci.add(new FieldInsnNode(Opcodes.PUTFIELD, st, "insert_cooldown", "I"));
        ci.add(new InsnNode(Opcodes.RETURN));
        ci.add(cTryInsert);
        ci.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/item/ItemEntity", st}, new Object[0]));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "getLevel", "()Lblusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockLevel", "getRawLevel", "()Lnet/minecraft/world/level/Level;", true));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "insertItemToProcess", "(Lnet/minecraft/world/item/ItemStack;ZL" + st + ";Lnet/minecraft/world/level/Level;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "insertItemToProcess", "(Lnet/minecraft/world/item/ItemStack;ZL" + st + ";Lnet/minecraft/world/level/Level;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new FieldInsnNode(Opcodes.PUTFIELD, st, "insert_cooldown", "I"));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "markDirtyAndSync", "()V", true));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ci.add(new JumpInsnNode(Opcodes.IFLE, cDiscard));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "setItem", "(Lnet/minecraft/world/item/ItemStack;)V", false));
        ci.add(new JumpInsnNode(Opcodes.GOTO, cEnd));
        ci.add(cDiscard);
        ci.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/item/ItemEntity", st, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level"}, new Object[0]));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "discard", "()V", false));
        ci.add(cEnd);
        ci.add(fnew(new Object[]{cn.name, "blusunrize/immersiveengineering/api/multiblocks/blocks/env/IMultiblockContext", "net/minecraft/core/BlockPos", "net/minecraft/world/entity/Entity"}, new Object[0]));
        ci.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 26. IGBlockEntityRenderer
    // -------------------------------------------------------------------------
    private static boolean patchIGBlockEntityRenderer(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode getQuads = findMethod(cn, "getRemappedQuads", null);
        MethodNode lam = findMethod(cn, "lambda$getRemappedQuads$0", null);
        require(clinit != null && getQuads != null && lam != null, "IGBlockEntityRenderer methods missing");
        if (hasMethod(cn, "oalgo$nthValue")) return false;

        // 0. Fix pre-existing IG MC 26.4 NSME in getRenderBoundingBox: IEBlockEntityRenderer no longer declares getRenderBoundingBox(BlockEntity)
        MethodNode rbb = findMethod(cn, "getRenderBoundingBox", "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lnet/minecraft/world/phys/AABB;");
        if (rbb != null) {
            for (AbstractInsnNode n : rbb.instructions) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "blusunrize/immersiveengineering/client/render/tile/IEBlockEntityRenderer".equals(mi.owner)
                    && "getRenderBoundingBox".equals(mi.name)
                    && "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lnet/minecraft/world/phys/AABB;".equals(mi.desc)) {
                    AbstractInsnNode p1 = prevReal(n);
                    AbstractInsnNode p0 = prevReal(p1);
                    if (p0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1) {
                        InsnList rep = new InsnList();
                        rep.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
                        rep.add(new InsnNode(Opcodes.DUP));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(Lnet/minecraft/core/BlockPos;)V", false));
                        rbb.instructions.insertBefore(p0, rep);
                        rbb.instructions.remove(p0);
                        rbb.instructions.remove(p1);
                        rbb.instructions.remove(n);
                        break;
                    }
                }
            }
        }

        // 1. ConcurrentHashMap instead of HashMap for quadCache
        for (AbstractInsnNode n : clinit.instructions) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals("java/util/HashMap")) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
            }
        }

        // 2. Include rendererClass.getName() + ":" in skinKey in getRemappedQuads
        for (AbstractInsnNode n : getQuads.instructions) {
            if (n instanceof InvokeDynamicInsnNode idi && idi.bsm != null && idi.bsm.getOwner().equals("java/lang/invoke/StringConcatFactory")) {
                // Prepend rendererClass.getName() + ":" via helper
                MethodNode keyFn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$skinKey",
                    "(Ljava/lang/Class;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", null, null);
                InsnList kl = keyFn.instructions;
                kl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
                kl.add(new InsnNode(Opcodes.DUP));
                kl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
                kl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                kl.add(new IntInsnNode(Opcodes.BIPUSH, ':'));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
                kl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                kl.add(new IntInsnNode(Opcodes.BIPUSH, '_'));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
                kl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
                kl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
                kl.add(new InsnNode(Opcodes.ARETURN));
                addMethod(cn, keyFn);
                getQuads.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                // Stack currently has (skinName, modelName, rendererClass) — reorder neatly by replacing from top
                // Actually cleaner: insert ALOAD 0 right BEFORE skin.getSerializedName() call!
                getQuads.instructions.remove(n.getPrevious()); // remove inserted ALOAD 0
                AbstractInsnNode aload2 = n;
                while (aload2 != null && !(aload2 instanceof VarInsnNode v && v.var == 2)) aload2 = aload2.getPrevious();
                require(aload2 != null, "IGBlockEntityRenderer skin var missing");
                getQuads.instructions.insertBefore(aload2, new VarInsnNode(Opcodes.ALOAD, 0));
                getQuads.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$skinKey", keyFn.desc, false));
                break;
            }
        }

        // 3. Replace .getPossibleValues().stream().toList().get(ord) with oalgo$nthValue(Collection, int)
        MethodNode nth = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$nthValue", "(Ljava/util/Collection;I)Ljava/lang/Object;", null, null);
        InsnList nl = nth.instructions;
        LabelNode nLoop = new LabelNode();
        LabelNode nEnd = new LabelNode();
        nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        nl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        nl.add(new InsnNode(Opcodes.ICONST_0));
        nl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        nl.add(nLoop);
        nl.add(fnew(new Object[]{"java/util/Collection", Opcodes.INTEGER, "java/util/Iterator", Opcodes.INTEGER}, new Object[0]));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        nl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        nl.add(new JumpInsnNode(Opcodes.IFEQ, nEnd));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        nl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        nl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        nl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        nl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        LabelNode nNext = new LabelNode();
        nl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, nNext));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        nl.add(new InsnNode(Opcodes.ARETURN));
        nl.add(nNext);
        nl.add(fnew(new Object[]{"java/util/Collection", Opcodes.INTEGER, "java/util/Iterator", Opcodes.INTEGER, "java/lang/Object"}, new Object[0]));
        nl.add(new IincInsnNode(3, 1));
        nl.add(new JumpInsnNode(Opcodes.GOTO, nLoop));
        nl.add(nEnd);
        nl.add(fnew(new Object[]{"java/util/Collection", Opcodes.INTEGER, "java/util/Iterator", Opcodes.INTEGER}, new Object[0]));
        nl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IndexOutOfBoundsException"));
        nl.add(new InsnNode(Opcodes.DUP));
        nl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        nl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IndexOutOfBoundsException", "<init>", "(I)V", false));
        nl.add(new InsnNode(Opcodes.ATHROW));
        addMethod(cn, nth);

        for (AbstractInsnNode n : lam.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode toList = nextReal(n);
                AbstractInsnNode iload = nextReal(toList);
                AbstractInsnNode get = nextReal(iload);
                if (isCall(toList, "java/util/stream/Stream", "toList", "()Ljava/util/List;")
                    && isCall(get, "java/util/List", "get", "(I)Ljava/lang/Object;")) {
                    lam.instructions.remove(n);
                    lam.instructions.remove(toList);
                    lam.instructions.set(get, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nthValue", nth.desc, false));
                    break;
                }
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 26b. IG worldgen config-before-load guards -> IGServerConfig.getOrDefault
    // -------------------------------------------------------------------------
    private static boolean patchIGConfigGet(ClassNode cn) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            List<AbstractInsnNode> calls = new ArrayList<>();
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.startsWith("net/neoforged/neoforge/common/ModConfigSpec$")
                    && "get".equals(mi.name)
                    && "()Ljava/lang/Object;".equals(mi.desc)) {
                    calls.add(n);
                }
            }
            for (AbstractInsnNode n : calls) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals("net/neoforged/neoforge/common/ModConfigSpec$IntValue")) {
                    AbstractInsnNode cast = nextReal(n);
                    AbstractInsnNode unbox = nextReal(cast);
                    if (cast instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/lang/Integer".equals(ti.desc)
                        && isCall(unbox, "java/lang/Integer", "intValue", "()I")) {
                        mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "com/igteam/immersivegeology/common/config/IGServerConfig",
                            "getOrDefault",
                            "(Lnet/neoforged/neoforge/common/ModConfigSpec$IntValue;)I", false));
                        mn.instructions.remove(cast);
                        mn.instructions.remove(unbox);
                        changed++;
                        continue;
                    }
                }
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "com/igteam/immersivegeology/common/config/IGServerConfig",
                    "getOrDefault",
                    "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                changed++;
            }
        }
        return changed > 0;
    }

    // -------------------------------------------------------------------------
    // 27. IP PipeConfig (SDL3 mouse bug: info.button() == 0 -> info.isLeftMouse())
    // -------------------------------------------------------------------------
    private static boolean patchPipeConfig(ClassNode cn) {
        MethodNode m = findMethod(cn, "isValidClickButton", "(Lnet/minecraft/client/input/MouseButtonInfo;)Z");
        require(m != null, "PipeConfig.isValidClickButton missing");
        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "net/minecraft/client/input/MouseButtonInfo", "isLeftMouse", "()Z")) return false;
        }
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonInfo", "isLeftMouse", "()Z", false));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 28. IP ReservoirHandler (unbounded null-miss leak + NPE guards)
    // -------------------------------------------------------------------------
    private static boolean patchReservoirHandler(ClassNode cn) {
        MethodNode get = findMethod(cn, "getReservoir", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;)Lflaxbeard/immersivepetroleum/api/reservoir/Reservoir;");
        MethodNode getNoCache = findMethod(cn, "getReservoirNoCache", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;)Lflaxbeard/immersivepetroleum/api/reservoir/Reservoir;");
        MethodNode getVal = findMethod(cn, "getValueOf", "(Lnet/minecraft/world/level/Level;II)D");
        require(get != null && getNoCache != null && getVal != null, "ReservoirHandler methods missing");
        if (hasField(cn, MARKER)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));

        // Rewrite getReservoir: containsKey check + 8192 bound + null-check ReservoirRegionDataStorage.get()
        get.instructions.clear();
        get.tryCatchBlocks.clear();
        get.localVariables = null;
        InsnList gi = get.instructions;
        LabelNode lNotClient = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lHandler = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lNoEvict = new LabelNode();
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        gi.add(new JumpInsnNode(Opcodes.IFEQ, lNotClient));
        gi.add(new InsnNode(Opcodes.ACONST_NULL));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(lNotClient);
        gi.add(fnew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/server/level/ColumnPos"}, new Object[0]));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Pair", "of", "(Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Pair;", false));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 2)); // cacheKey
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
        gi.add(new InsnNode(Opcodes.DUP));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 3)); // lock
        gi.add(new InsnNode(Opcodes.MONITORENTER));
        gi.add(lTryStart);
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        gi.add(new JumpInsnNode(Opcodes.IFEQ, lMiss));
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        gi.add(new TypeInsnNode(Opcodes.CHECKCAST, "flaxbeard/immersivepetroleum/api/reservoir/Reservoir"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new InsnNode(Opcodes.MONITOREXIT));
        LabelNode lRet4 = new LabelNode();
        gi.add(lRet4);
        gi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(lMiss);
        gi.add(fnew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/server/level/ColumnPos", "org/apache/commons/lang3/tuple/Pair", "java/util/Map"}, new Object[0]));
        gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage", "get", "()Lflaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage;", false));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 4)); // storage
        gi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        LabelNode lHasStorage = new LabelNode();
        gi.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasStorage));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new InsnNode(Opcodes.MONITOREXIT));
        LabelNode lRetNull = new LabelNode();
        gi.add(lRetNull);
        gi.add(new InsnNode(Opcodes.ACONST_NULL));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(lHasStorage);
        gi.add(fnew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/server/level/ColumnPos", "org/apache/commons/lang3/tuple/Pair", "java/util/Map", "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage"}, new Object[0]));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage", "getReservoir", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;)Lflaxbeard/immersivepetroleum/api/reservoir/Reservoir;", false));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 5)); // reservoir
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        gi.add(new IntInsnNode(Opcodes.SIPUSH, 8192));
        gi.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoEvict));
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        gi.add(lNoEvict);
        gi.add(fnew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/server/level/ColumnPos", "org/apache/commons/lang3/tuple/Pair", "java/util/Map", "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage", "flaxbeard/immersivepetroleum/api/reservoir/Reservoir"}, new Object[0]));
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        gi.add(new InsnNode(Opcodes.POP));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new InsnNode(Opcodes.MONITOREXIT));
        gi.add(lTryEnd);
        gi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(lHandler);
        gi.add(fnew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/server/level/ColumnPos", "org/apache/commons/lang3/tuple/Pair", "java/util/Map"}, new Object[]{"java/lang/Throwable"}));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new InsnNode(Opcodes.MONITOREXIT));
        LabelNode lHThrow = new LabelNode();
        gi.add(lHThrow);
        gi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gi.add(new InsnNode(Opcodes.ATHROW));
        get.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lRet4, lHandler, null));
        get.tryCatchBlocks.add(new TryCatchBlockNode(lMiss, lRetNull, lHandler, null));
        get.tryCatchBlocks.add(new TryCatchBlockNode(lHasStorage, lTryEnd, lHandler, null));
        get.tryCatchBlocks.add(new TryCatchBlockNode(lHandler, lHThrow, lHandler, null));

        // Null-guard getReservoirNoCache
        getNoCache.instructions.clear();
        getNoCache.tryCatchBlocks.clear();
        getNoCache.localVariables = null;
        InsnList nc = getNoCache.instructions;
        LabelNode ncNull = new LabelNode();
        nc.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        nc.add(new JumpInsnNode(Opcodes.IFNE, ncNull));
        nc.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage", "get", "()Lflaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage;", false));
        nc.add(new VarInsnNode(Opcodes.ASTORE, 2));
        nc.add(new VarInsnNode(Opcodes.ALOAD, 2));
        nc.add(new JumpInsnNode(Opcodes.IFNULL, ncNull));
        nc.add(new VarInsnNode(Opcodes.ALOAD, 2));
        nc.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nc.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage", "getReservoir", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;)Lflaxbeard/immersivepetroleum/api/reservoir/Reservoir;", false));
        nc.add(new InsnNode(Opcodes.ARETURN));
        nc.add(ncNull);
        nc.add(fnew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/server/level/ColumnPos"}, new Object[0]));
        nc.add(new InsnNode(Opcodes.ACONST_NULL));
        nc.add(new InsnNode(Opcodes.ARETURN));

        // Null-guard generator in getValueOf
        for (AbstractInsnNode n : getVal.instructions) {
            if (isField(n, Opcodes.GETSTATIC, cn.name, "generator", "Lnet/minecraft/world/level/levelgen/synth/SimplexNoise;")) {
                LabelNode ok = new LabelNode();
                InsnList vg = new InsnList();
                vg.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "generator", "Lnet/minecraft/world/level/levelgen/synth/SimplexNoise;"));
                vg.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                vg.add(new LdcInsnNode(-1.0));
                vg.add(new InsnNode(Opcodes.DRETURN));
                vg.add(ok);
                vg.add(fnew(new Object[]{"net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
                getVal.instructions.insertBefore(n, vg);
                break;
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 29. IP FlarestackTileEntity
    // -------------------------------------------------------------------------
    private static boolean patchFlarestack(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tickServer", "()V");
        require(tick != null, "FlarestackTileEntity.tickServer missing");
        if (hasMethod(cn, "oalgo$filterGoats")) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$filterGoats", "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList hl = helper.instructions;
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        hl.add(new InsnNode(Opcodes.ACONST_NULL));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hl.add(loop);
        hl.add(fnew(new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/animal/goat/Goat"));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, next));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        LabelNode lOk = new LabelNode();
        hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        hl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(lOk);
        hl.add(fnew(new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Object"}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(next);
        hl.add(fnew(new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hl.add(new IincInsnNode(2, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, loop));
        hl.add(done);
        hl.add(fnew(new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        LabelNode lRet = new LabelNode();
        hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lRet);
        hl.add(fnew(new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new InsnNode(Opcodes.ARETURN));
        addMethod(cn, helper);

        // Replace Goat stream filter
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "java/util/List", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode end = n;
                while (end != null && !isCall(end, "java/util/stream/Stream", "toList", "()Ljava/util/List;")) {
                    end = end.getNext();
                }
                require(end != null, "Flarestack toList missing");
                tick.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterGoats", helper.desc, false));
                AbstractInsnNode cur = n;
                while (cur != end) {
                    AbstractInsnNode nxt = cur.getNext();
                    tick.instructions.remove(cur);
                    cur = nxt;
                }
                tick.instructions.remove(end);
                break;
            }
        }

        // Track lastDrained (local 10) at top of tickServer; only call setChanged() on lastActive != isActive || lastDrained != drained
        InsnList save = new InsnList();
        save.add(new VarInsnNode(Opcodes.ALOAD, 0));
        save.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drained", "S"));
        save.add(new VarInsnNode(Opcodes.ISTORE, 10));
        tick.instructions.insert(save);

        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, cn.name, "setChanged", "()V")) {
                AbstractInsnNode aload0 = prevReal(n);
                // Replace tail `if (lastActive != isActive || !isClientSide && isActive) setChanged()`
                // Insert right before setChanged: if (lastActive == isActive && lastDrained == drained) return;
                LabelNode lDo = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ILOAD, 1)); // lastActive
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "isActive", "Z"));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDo));
                g.add(new VarInsnNode(Opcodes.ILOAD, 10)); // lastDrained
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drained", "S"));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDo));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lDo);
                g.add(fnew(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
                // Notice local slots at tail may vary; rewrite branch right after `isActive` check cleanly
                // Instead, use a label-safe check: only safe if we put the check around `this.setChanged()` with exact local frame.
                // Let's find the frame node preceding aload0 (Wait: EXPAND_FRAMES gives F_FULL right there!)
                AbstractInsnNode f = aload0;
                while (f != null && !(f instanceof FrameNode)) f = f.getPrevious();
                if (f instanceof FrameNode fn && fn.local != null) {
                    // Add int local 10 only if <11? Safer: use existing frame locals directly!
                    // Actually, simply rebuild the final `if` using `oalgo$lastDrained` field (no frame slot risk at all!).
                }
                break;
            }
        }
        // Clean field-based lastDrained (zero frame slot hazard!)
        tick.instructions.remove(tick.instructions.getFirst()); // remove ISTORE 10? Wait, undo save cleanly:
        for (int i = 0; i < 3; i++) tick.instructions.remove(tick.instructions.getFirst());
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastDrained", "S", null, null));
        InsnList saveField = new InsnList();
        saveField.add(new VarInsnNode(Opcodes.ALOAD, 0));
        saveField.add(new VarInsnNode(Opcodes.ALOAD, 0));
        saveField.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drained", "S"));
        saveField.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastDrained", "S"));
        tick.instructions.insert(saveField);

        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, cn.name, "setChanged", "()V")) {
                AbstractInsnNode aload0 = prevReal(n);
                // Replace `aload_0; invokevirtual setChanged` with `aload_0; invokespecial oalgo$maybeChanged(Z)V`
                MethodNode mc = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$maybeChanged", "(Z)V", null, null);
                InsnList ml = mc.instructions;
                LabelNode mDo = new LabelNode();
                ml.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ml.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "isActive", "Z"));
                ml.add(new JumpInsnNode(Opcodes.IF_ICMPNE, mDo));
                ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ml.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastDrained", "S"));
                ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ml.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "drained", "S"));
                ml.add(new JumpInsnNode(Opcodes.IF_ICMPNE, mDo));
                ml.add(new InsnNode(Opcodes.RETURN));
                ml.add(mDo);
                ml.add(fnew(new Object[]{cn.name, Opcodes.INTEGER}, new Object[0]));
                ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
                ml.add(new InsnNode(Opcodes.RETURN));
                addMethod(cn, mc);

                tick.instructions.insertBefore(n, new VarInsnNode(Opcodes.ILOAD, 1));
                tick.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$maybeChanged", "(Z)V", false));
                break;
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 30. IP ReservoirRegionDataStorage
    // -------------------------------------------------------------------------
    private static boolean patchReservoirRegionDataStorage(ClassNode cn) {
        MethodNode m = findMethod(cn, "existsAt", "(Lnet/minecraft/server/level/ColumnPos;II)Z");
        require(m != null, "ReservoirRegionDataStorage.existsAt missing");
        if (hasMethod(cn, "oalgo$anyContains")) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$anyContains",
            "(Ljava/util/Collection;Lnet/minecraft/server/level/ColumnPos;)Z", null, null);
        InsnList hi = helper.instructions;
        LabelNode loop = new LabelNode();
        LabelNode no = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(loop);
        hi.add(fnew(new Object[]{"java/util/Collection", "net/minecraft/server/level/ColumnPos", "java/util/Iterator"}, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, no));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "flaxbeard/immersivepetroleum/api/reservoir/Reservoir"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "flaxbeard/immersivepetroleum/api/reservoir/Reservoir", "getPolygon", "()Lflaxbeard/immersivepetroleum/api/reservoir/ReservoirPolygon;", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "flaxbeard/immersivepetroleum/api/reservoir/ReservoirPolygon", "contains", "(Lnet/minecraft/server/level/ColumnPos;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, loop));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(no);
        hi.add(fnew(new Object[]{"java/util/Collection", "net/minecraft/server/level/ColumnPos", "java/util/Iterator"}, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        addMethod(cn, helper);

        for (AbstractInsnNode n : m.instructions) {
            if (isCall(n, "java/util/Collection", "stream", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode anyMatch = nextReal(n);
                while (anyMatch != null && !isCall(anyMatch, "java/util/stream/Stream", "anyMatch", "(Ljava/util/function/Predicate;)Z")) {
                    anyMatch = anyMatch.getNext();
                }
                require(anyMatch != null, "ReservoirRegionDataStorage anyMatch missing");
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$anyContains", helper.desc, false));
                m.instructions.insertBefore(n, rep);
                AbstractInsnNode cur = n;
                while (cur != anyMatch) {
                    AbstractInsnNode nxt = cur.getNext();
                    m.instructions.remove(cur);
                    cur = nxt;
                }
                m.instructions.remove(anyMatch);
                return true;
            }
        }
        throw new IllegalStateException("ReservoirRegionDataStorage stream not found");
    }

    // -------------------------------------------------------------------------
    // 31. IC ManualScreen (SDL3 1=Left, 2=Middle, 3=Right -> GLFW 0/2/1)
    // -------------------------------------------------------------------------
    private static boolean patchICManualScreen(ClassNode cn) {
        if (hasMethod(cn, "oalgo$sdlToGlfw")) return false;
        // private static int oalgo$sdlToGlfw(MouseButtonEvent e) { int b = e.button(); return b == 1 ? 0 : (b == 3 ? 1 : (b == 2 ? 2 : -1)); }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sdlToGlfw",
            "(Lnet/minecraft/client/input/MouseButtonEvent;)I", null, null);
        InsnList hl = helper.instructions;
        LabelNode lNot1 = new LabelNode();
        LabelNode lNot3 = new LabelNode();
        LabelNode lNot2 = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "button", "()I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hl.add(new InsnNode(Opcodes.ICONST_1));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNot1));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lNot1);
        hl.add(fnew(new Object[]{"net/minecraft/client/input/MouseButtonEvent", Opcodes.INTEGER}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hl.add(new InsnNode(Opcodes.ICONST_3));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNot3));
        hl.add(new InsnNode(Opcodes.ICONST_1));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lNot3);
        hl.add(fnew(new Object[]{"net/minecraft/client/input/MouseButtonEvent", Opcodes.INTEGER}, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hl.add(new InsnNode(Opcodes.ICONST_2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNot2));
        hl.add(new InsnNode(Opcodes.ICONST_2));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lNot2);
        hl.add(fnew(new Object[]{"net/minecraft/client/input/MouseButtonEvent", Opcodes.INTEGER}, new Object[0]));
        hl.add(new InsnNode(Opcodes.ICONST_M1));
        hl.add(new InsnNode(Opcodes.IRETURN));
        addMethod(cn, helper);

        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$sdlToGlfw")) continue;
            for (AbstractInsnNode n : mn.instructions) {
                if (isCall(n, "net/minecraft/client/input/MouseButtonEvent", "button", "()I")) {
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$sdlToGlfw", helper.desc, false));
                    count++;
                }
            }
        }
        require(count == 5, "IC ManualScreen expected 5 button() calls, got " + count);
        return true;
    }

    // -------------------------------------------------------------------------
    // 32 & 33. IC BaseBakedModel & ICWireSectionRenderer (LOCATION_BLOCKS -> AtlasIds.BLOCKS)
    // -------------------------------------------------------------------------
    private static boolean patchICAtlasIds(ClassNode cn, int expected) {
        int changed = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions) {
                if (isCall(n, "net/minecraft/client/resources/model/sprite/AtlasManager", "getAtlasOrThrow",
                    "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/texture/TextureAtlas;")) {
                    AbstractInsnNode p = prevReal(n);
                    if (isField(p, Opcodes.GETSTATIC, "net/minecraft/client/renderer/texture/TextureAtlas", "LOCATION_BLOCKS", "Lnet/minecraft/resources/Identifier;")) {
                        FieldInsnNode fi = (FieldInsnNode) p;
                        fi.owner = "net/minecraft/data/AtlasIds";
                        fi.name = "BLOCKS";
                        changed++;
                    } else if (isField(p, Opcodes.GETSTATIC, "net/minecraft/data/AtlasIds", "BLOCKS", "Lnet/minecraft/resources/Identifier;")) {
                        already++;
                    }
                }
            }
        }
        if (changed == 0 && already == expected) return false;
        require(changed + already == expected, cn.name + " unexpected getAtlasOrThrow count: changed=" + changed + " already=" + already);
        return true;
    }

    // -------------------------------------------------------------------------
    // 34. IT AlternatorLogic (skip ArrayList + cap lookups when generatedThisTick <= 0; log once)
    // -------------------------------------------------------------------------
    private static boolean patchITAlternator(ClassNode cn) {
        MethodNode gen = findMethod(cn, "generateAndPushEnergy", null);
        MethodNode tick = findMethod(cn, "tickServer", null);
        require(gen != null && tick != null, "IT AlternatorLogic methods missing");
        if (hasField(cn, "oalgo$warnedFacing")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$warnedFacing", "Z", null, null));

        // 1. In generateAndPushEnergy: right after `istore 7` (generatedThisTick), `if (generatedThisTick <= 0) return;`
        boolean skippedGen = false;
        for (AbstractInsnNode n : gen.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList")) {
                LabelNode lGo = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ILOAD, 7));
                guard.add(new JumpInsnNode(Opcodes.IFGT, lGo));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lGo);
                guard.add(fnew(new Object[]{
                    "mctmods/immersivetechnology/common/multiblocks/metal/logic/AlternatorLogic$State",
                    "com/immersiveconvergence/api/multiblock/blocks/env/IMultiblockContext",
                    "net/minecraft/world/level/Level",
                    Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
                }, new Object[0]));
                gen.instructions.insertBefore(n, guard);
                skippedGen = true;
                break;
            }
        }
        require(skippedGen, "IT AlternatorLogic new ArrayList missing");

        // 2. Log warning at most once (jump to the existing GOTO target right after warn() so no extra FrameNode is needed)
        for (AbstractInsnNode n : tick.instructions) {
            if (isCall(n, "org/slf4j/Logger", "warn", "(Ljava/lang/String;)V")) {
                AbstractInsnNode getLogger = prevReal(prevReal(n));
                if (getLogger instanceof FieldInsnNode fi && fi.name.equals("IT_LOGGER")) {
                    AbstractInsnNode afterWarn = nextReal(n);
                    require(afterWarn instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO,
                        "IT AlternatorLogic expected GOTO after warn()");
                    LabelNode lDone = ((JumpInsnNode) afterWarn).label;
                    InsnList once = new InsnList();
                    once.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$warnedFacing", "Z"));
                    once.add(new JumpInsnNode(Opcodes.IFNE, lDone));
                    once.add(new InsnNode(Opcodes.ICONST_1));
                    once.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$warnedFacing", "Z"));
                    tick.instructions.insertBefore(getLogger, once);
                    break;
                }
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Dispatcher
    // -------------------------------------------------------------------------
    private static boolean patchClass(String entry, ClassNode cn) {
        return switch (entry) {
            case "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork.class" -> patchGlobalWireNetwork(cn);
            case "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler.class" -> patchEnergyTransferHandler(cn);
            case "blusunrize/immersiveengineering/api/wires/NetworkSanitizer.class" -> patchNetworkSanitizer(cn);
            case "blusunrize/immersiveengineering/api/wires/redstone/WirelessRedstoneHandler.class" -> patchWirelessRedstoneHandler(cn);
            case "blusunrize/immersiveengineering/api/excavator/ExcavatorHandler.class" -> patchExcavatorHandler(cn);
            case "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/DieselGeneratorLogic.class" -> patchDieselGeneratorLogic(cn);
            case "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/sawmill/SawmillLogic.class" -> patchSawmillLogic(cn);
            case "blusunrize/immersiveengineering/common/blocks/metal/TeslaCoilBlockEntity.class" -> patchTeslaCoil(cn);
            case "blusunrize/immersiveengineering/common/blocks/metal/conveyors/ExtractConveyor.class" -> patchExtractConveyor(cn);
            case "blusunrize/immersiveengineering/common/blocks/cloth/StripCurtainBlockEntity.class" -> patchStripCurtain(cn);
            case "blusunrize/immersiveengineering/common/blocks/IEEntityBlock.class" -> patchIEEntityBlock(cn);
            case "blusunrize/immersiveengineering/common/blocks/wooden/ItemBatcherBlockEntity.class" -> patchItemBatcher(cn);
            case "blusunrize/immersiveengineering/common/util/sound/NoisyToolSoundHandler.class" -> patchNoisyToolSoundHandler(cn);
            case "blusunrize/lib/manual/gui/ManualScreen.class" -> patchLibManualScreen(cn);
            case "blusunrize/immersiveengineering/client/render/entity/ShaderMinecartRenderer.class" -> patchShaderMinecartRenderer(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/ChemicalReactorLogic.class" -> patchIGChemicalReactor(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/SmallChemicalReactorLogic.class" -> patchIGSmallChemicalReactor(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/helper/BasicChemicalProcessor.class" -> patchBasicChemicalProcessor(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/AlternatorLogic.class" -> patchIGAlternator(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/SteamTurbineLogic.class" -> patchIGSteamTurbine(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/CoreDrillLogic.class" -> patchIGCoreDrill(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/RevFurnaceLogic.class" -> patchIGRevFurnace(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/CentrifugeLogic.class" -> dropRedundantSyncAfterDrain(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/CrystallizerLogic.class" -> dropRedundantSyncAfterDrain(cn);
            case "com/igteam/immersivegeology/common/block/multiblocks/logic/GravitySeparatorLogic.class" -> patchIGGravitySeparator(cn);
            case "com/igteam/immersivegeology/client/renderer/IGBlockEntityRenderer.class" -> patchIGBlockEntityRenderer(cn);
            case "com/igteam/immersivegeology/common/world/IGHeightProvider.class" -> patchIGConfigGet(cn);
            case "com/igteam/immersivegeology/common/world/placements/IGCountPlacement.class" -> patchIGConfigGet(cn);
            case "com/igteam/immersivegeology/common/world/IGDefaultPlacement.class" -> patchIGConfigGet(cn);
            case "com/igteam/immersivegeology/common/world/features/helper/IGEvaporateConfig.class" -> patchIGConfigGet(cn);
            case "flaxbeard/immersivepetroleum/client/gui/elements/PipeConfig.class" -> patchPipeConfig(cn);
            case "flaxbeard/immersivepetroleum/api/reservoir/ReservoirHandler.class" -> patchReservoirHandler(cn);
            case "flaxbeard/immersivepetroleum/common/blocks/tileentities/FlarestackTileEntity.class" -> patchFlarestack(cn);
            case "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage.class" -> patchReservoirRegionDataStorage(cn);
            case "com/immersiveconvergence/client/gui/ManualScreen.class" -> patchICManualScreen(cn);
            case "com/immersiveconvergence/api/client/BaseBakedModel.class" -> patchICAtlasIds(cn, 2);
            case "com/immersiveconvergence/client/renderer/ICWireSectionRenderer.class" -> patchICAtlasIds(cn, 1);
            case "mctmods/immersivetechnology/common/multiblocks/metal/logic/AlternatorLogic.class" -> patchITAlternator(cn);
            default -> throw new IllegalArgumentException("Unknown target: " + entry);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        int pending = 0;
        int already = 0;
        List<String> failed = new ArrayList<>();

        for (String target : TARGETS) {
            Path p = inDir.resolve(target);
            if (!Files.exists(p)) {
                System.err.println("MISSING_CLASS " + target);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            try {
                boolean changed = patchClass(target, cn);
                if (changed) {
                    pending++;
                    if (mode.equals("apply")) {
                        byte[] out = verifyAndWrite(cn);
                        Path dst = outDir.resolve(target);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, out);
                    }
                } else {
                    already++;
                }
            } catch (Throwable t) {
                failed.add(target + ": " + t.getMessage());
            }
        }

        if (!failed.isEmpty()) {
            for (String f : failed) System.err.println("FAIL " + f);
            System.exit(2);
        }
        System.out.println("SUMMARY pending=" + pending + " already=" + already + " total=" + TARGETS.length);
        if (mode.equals("check")) {
            System.exit(pending == 0 ? 0 : 1);
        }
    }
}
"""

TARGET_ENTRIES = [
    "blusunrize/immersiveengineering/api/wires/GlobalWireNetwork.class",
    "blusunrize/immersiveengineering/api/wires/localhandlers/EnergyTransferHandler.class",
    "blusunrize/immersiveengineering/api/wires/NetworkSanitizer.class",
    "blusunrize/immersiveengineering/api/wires/redstone/WirelessRedstoneHandler.class",
    "blusunrize/immersiveengineering/api/excavator/ExcavatorHandler.class",
    "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/DieselGeneratorLogic.class",
    "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/sawmill/SawmillLogic.class",
    "blusunrize/immersiveengineering/common/blocks/metal/TeslaCoilBlockEntity.class",
    "blusunrize/immersiveengineering/common/blocks/metal/conveyors/ExtractConveyor.class",
    "blusunrize/immersiveengineering/common/blocks/cloth/StripCurtainBlockEntity.class",
    "blusunrize/immersiveengineering/common/blocks/IEEntityBlock.class",
    "blusunrize/immersiveengineering/common/blocks/wooden/ItemBatcherBlockEntity.class",
    "blusunrize/immersiveengineering/common/util/sound/NoisyToolSoundHandler.class",
    "blusunrize/lib/manual/gui/ManualScreen.class",
    "blusunrize/immersiveengineering/client/render/entity/ShaderMinecartRenderer.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/ChemicalReactorLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/SmallChemicalReactorLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/helper/BasicChemicalProcessor.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/AlternatorLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/SteamTurbineLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/CoreDrillLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/RevFurnaceLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/CentrifugeLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/CrystallizerLogic.class",
    "com/igteam/immersivegeology/common/block/multiblocks/logic/GravitySeparatorLogic.class",
    "com/igteam/immersivegeology/client/renderer/IGBlockEntityRenderer.class",
    "com/igteam/immersivegeology/common/world/IGHeightProvider.class",
    "com/igteam/immersivegeology/common/world/placements/IGCountPlacement.class",
    "com/igteam/immersivegeology/common/world/IGDefaultPlacement.class",
    "com/igteam/immersivegeology/common/world/features/helper/IGEvaporateConfig.class",
    "flaxbeard/immersivepetroleum/client/gui/elements/PipeConfig.class",
    "flaxbeard/immersivepetroleum/api/reservoir/ReservoirHandler.class",
    "flaxbeard/immersivepetroleum/common/blocks/tileentities/FlarestackTileEntity.class",
    "flaxbeard/immersivepetroleum/common/datastorage/reservoir/ReservoirRegionDataStorage.class",
    "com/immersiveconvergence/client/gui/ManualScreen.class",
    "com/immersiveconvergence/api/client/BaseBakedModel.class",
    "com/immersiveconvergence/client/renderer/ICWireSectionRenderer.class",
    "mctmods/immersivetechnology/common/multiblocks/metal/logic/AlternatorLogic.class",
]


def _resolve_asm_cp() -> str:
    try:
        return find_asm_classpath()
    except Exception:
        pass
    gradle_asm = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars = []
    for mod in ("asm", "asm-tree", "asm-analysis", "asm-commons", "asm-util"):
        ver_dir = gradle_asm / mod / "9.11"
        found = list(ver_dir.rglob(f"{mod}-9.11.jar"))
        if not found:
            raise RuntimeError(f"Missing OW2 ASM jar: {mod}-9.11.jar")
        jars.append(str(found[0]))
    return os.pathsep.join(jars)


def compile_helper(work: Path, asm_cp: str) -> Path:
    javac_bin, java_bin = find_java_tools()
    src = work / "PatchTechAuditIE.java"
    out = work / "classes"
    out.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    r = subprocess.run([javac_bin, "-cp", asm_cp, "-d", str(out), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return out


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", allowZip64=True) as zout:
        for zi in zin.infolist():
            if is_signature_entry(zi.filename):
                continue
            data = replacements.get(zi.filename)
            if data is None:
                data = zin.read(zi.filename)
            out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                out_zi.compress_type = zipfile.ZIP_STORED
            else:
                out_zi.compress_type = zi.compress_type
            out_zi.external_attr = zi.external_attr
            out_zi.create_system = zi.create_system
            zout.writestr(out_zi, data)
    verify_zip_integrity(tmp)
    atomic_replace(tmp, jar_path)


def check_bad_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        for zi in z.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def process_jar(jar_path: Path, check_only: bool, helper_dir: Path, asm_cp: str) -> str:
    _, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        in_dir = Path(td) / "in"
        out_dir = Path(td) / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            for entry in TARGET_ENTRIES:
                if entry not in names:
                    sys.stderr.write(f"MISSING_ENTRY {entry}\n")
                    return "ERROR2"
                dst = in_dir / entry
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(z.read(entry))
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [java_bin, "-cp", f"{helper_dir}{os.pathsep}{asm_cp}", "PatchTechAuditIE", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        if r.returncode == 2:
            return "ERROR2"
        if check_only:
            return "PATCHED" if r.returncode == 0 else "UNPATCHED"
        if r.returncode != 0:
            return "ERROR2"
        repls: dict[str, bytes] = {}
        for entry in TARGET_ENTRIES:
            p = out_dir / entry
            if p.exists():
                repls[entry] = p.read_bytes()
        if not repls:
            return "ALREADY_PATCHED"
        rewrite_jar_deterministic(jar_path, repls)
        return "PATCHED"


def self_test(jar_path: Path, helper_dir: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        a.write_bytes(jar_path.read_bytes())
        b.write_bytes(jar_path.read_bytes())

        st1 = process_jar(a, False, helper_dir, asm_cp)
        if st1 not in ("PATCHED", "ALREADY_PATCHED"):
            print(f"SELF_TEST FAIL r1={st1}")
            return 1
        h1 = sha256_file(a)
        chk = process_jar(a, True, helper_dir, asm_cp)
        st2 = process_jar(a, False, helper_dir, asm_cp)
        h2 = sha256_file(a)
        st_b = process_jar(b, False, helper_dir, asm_cp)
        hb = sha256_file(b)

        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
        bad_jij = check_bad_jij(a)

        # Negative test: corrupt a target class entry and confirm return code 2 (refuse to mutate)
        neg = td_p / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for zi in zin.infolist():
                data = zin.read(zi.filename)
                if zi.filename == TARGET_ENTRIES[0]:
                    data = b"\xca\xfe\xba\xbe\x00\x00\x00\x41" + b"\x00" * 16
                write_zip_entry(zout, zi, data)
        neg_st = process_jar(neg, False, helper_dir, asm_cp)
        neg_ok = neg_st == "ERROR2"

        idem = (h1 == h2) and (chk == "PATCHED") and (st2 == "ALREADY_PATCHED")
        det = (h1 == hb) and (st_b == st1)
        ok = idem and det and neg_ok and (tz is None) and (bad_jij == 0)
        print(
            f"SELF_TEST r1={st1} chk={chk} r2={st2} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={tz} bad_jij={bad_jij} sha256={h1[:16]}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if not args.jar.exists():
        sys.stderr.write(f"JAR not found: {args.jar}\n")
        return 2

    asm_cp = _resolve_asm_cp()
    with tempfile.TemporaryDirectory() as td:
        helper_dir = compile_helper(Path(td), asm_cp)
        if args.self_test:
            return self_test(args.jar, helper_dir, asm_cp)
        st = process_jar(args.jar, args.check, helper_dir, asm_cp)
        print(st)
        if st == "ERROR2":
            return 2
        if args.check:
            return 0 if st == "PATCHED" else 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
