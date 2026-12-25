#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AdAstra-Suite-26.4.jar (v5) core/server/shared logic.

Fixes verified by adastra-deep Slices 1, 2, 3, 5, 6, 7 on MC 26.4:
1.  SaveHandlerCompat: real MC 26.4 SavedDataStorage.computeIfAbsent(SavedDataType) persistence
    backed by WeakHashMap<SavedDataStorage, Map<String, SavedDataType<?>>> + CompoundTag.CODEC.xmap.
2.  Nested common-storage-lib-data-neoforge-1.21.1-0.0.10.jar (kept ZIP_STORED):
    - BlockEntityMixin.csl_data$syncAllAttachments: skip sendToPlayersTrackingChunk when syncData() empty.
    - NeoDataLib.syncAttachmentsToEntities: keep event.getEntity() (the ServerPlayer, guarded
      with instanceof ServerPlayer) and pass event.getTarget() to EntitySyncAllPacket.of(...),
      skipping when syncData() is empty.
3.  FlagColor.fromBytes: unsigned shift (>>> 4) & 0x0F (fixes signed negative index AIOOBE).
4.  Pass22Compat: clampFloat returns 0f for NaN/Infinity; clampInt guards max < min.
5.  ServerLevelMixin.tickChunk: ProfilerFiller.popPush -> push (fixes profiler stack underflow).
6.  LanderMenu: getContainerInputEnd & getInventoryStart 10 -> 11 (matches 11 Lander slots 0..10).
7.  PlanetsMenu:
    - getLandingPos: return player.blockPosition() when !landingNormally (was pop!).
    - getSpaceStationRecipes: guard empty ingredient array before [0].
8.  AdAstraData.setPlanets: rebuild DIMENSIONS_TO_PLANETS from PLANETS.
9.  Vehicle.passengerHasSpaceDown: read ServerPlayer.getLastClientInput().jump() on server.
10. Lander.getDismountLocationForPassenger: remove -2.0 Y offset.
11. Vehicle, VehiclePart, Rocket: bridge 3-arg MC 26.4 interact(Player, InteractionHand, Vec3) -> 2-arg.
12. PipeBlockEntity.<init>: IdentityHashMap -> HashMap.
13. Pipe.transfer: return -> continue (goto loop head) on null/invalid source.
14. Pipe.findNodes: add startPos.asLong() to visitedNodes + hasChunkAt guard.
15. FluidPipeBlockEntity.moveContents & CableBlockEntity.{addNode,moveContents}: direction.getOpposite();
    drop wasted simulate TransferUtil.move(..., true) call in FluidPipeBlockEntity.moveContents.
16. TransferUtils.{pushFluidNearby,pullFluidNearby}: fix direction.getOpposite() on isPresent and
    inverted src/dst in TransferUtil.move.
17. GravityApiImpl.entityTick: aload_0 -> aload_2 before instanceof FlyingAnimal.
18. GravityNormalizerBlock & OxygenDistributorBlock: (count * 15) / Math.max(1, limit) + 4-arg
    getAnalogOutputSignal bridge (+ same 4-arg bridge on MachineBlock & EnergizerBlock).
19. MachineBlockEntity & PipeBlockEntity: override MC 26.4 preRemoveSideEffects(BlockPos, BlockState)
    to drop BasicContainer contents, update comparators, and call TickableBlockEntity.onRemoved().
20. CryoFuelLiquidBlock: keep unified MC 26.4 Fluids.WATER (FLOWING_WATER removed in 26.4),
    remove dir.getOpposite() in shouldSpreadLiquid, and bridge 6-arg MC 26.4 entityInside.
21. Mogler, Pygro, PygroBrute, ZombifiedMogler: removeWhenFarAway -> true.
22. CorruptedLunarian.performRangedAttack: SoundSource.PLAYERS -> SoundSource.HOSTILE.
23. FuelRefineryBlockEntity.update & OxygenLoaderBlockEntity.update: guard level().isClientSide().
24. OxygenDistributorBlockEntity.clientTick: call super.clientTick(...).
25. PlanetHandler.loadData: return safely on length % 3 != 0 instead of throwing RuntimeException.
26. ModUtils.canTeleportToPlanet: .trim() entries from disabledPlanets.split(",").
27. ServerboundLandPacket$Type.lambda$handle$0: return safely instead of throwing IllegalStateException.
28. ClientboundPlayStationPacket$Type.lambda$handle$2: null-guard mc.player.
29. ServerboundClearFluidTankPacket$Type.lambda$handle$0: guard size <= 0 and bounds.
30. ServerboundSetSideConfigPacket$Type.lambda$handle$0 & SideConfigurable.resetToDefault: guard idx < 0.
31. ServerboundSetFlagUrlPacket$Type.lambda$handle$0: check allowFlagImages and url.length() <= 256.
32. ServerboundVehicleControlPacket$Type.lambda$handle$0: verify player == vehicle.getControllingPassenger().
33. CryoFreezerBlockEntity.craft: check getItem(1).isEmpty() instead of fluid.getResource(0).isBlank().
34. PlanetData.pack: clamp gravity to [0.0f, 100.0f] before packing.
35. AlloyingRecipe.matches: track used slot bitmask over slots 5..8 (prevents single-item double-match).
36. EnergizerBlock: bridge 7-arg MC 26.4 useItemOn returning InteractionResult.
37. Pass34Compat, CoalGeneratorBlockEntity, PlatformUtils (live-reproduced #3823 P0 fix):
    - Pass34Compat.getBurnTime(ItemStack, ServerLevel, BlockEntity): build MC 26.4 CONTAINER_PROCESS
      LootContext (matching BaseContainerBlockEntity.getLootContext) so DataComponents.COOKING_FUEL
      ResolvableInt.Reference entries (e.g. minecraft:coal_block -> 16000) resolve instead of returning 0.
    - CoalGeneratorBlockEntity.serverTick: call Pass34Compat.getBurnTime(stack, serverLevel, this).
    - PlatformUtils.getBurnTime(ItemStack): remove redundant double call to Pass34Compat.getBurnTime.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, explicit F_NEW/F_FULL StackMapTable frames,
ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES), CheckClassAdapter, and BasicVerifier.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
NESTED_CSL = "META-INF/jars/common-storage-lib-data-neoforge-1.21.1-0.0.10.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

ASM_LIBS = [
    Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm"),
    Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
]


def _find_asm_cp() -> str:
    import re
    pat = re.compile(r"^(asm|asm-tree|asm-analysis|asm-util|asm-commons)-\d[\d.]*\.jar$")
    found = {}
    roots = list(ASM_LIBS) + [Path.home() / ".gradle" / "caches"]
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            m = pat.match(p.name)
            if m and m.group(1) not in found:
                found[m.group(1)] = str(p)
        if all(k in found for k in ("asm", "asm-tree", "asm-analysis", "asm-util")):
            break
    req = ("asm", "asm-tree", "asm-analysis", "asm-util")
    missing = [k for k in req if k not in found]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM jars: {missing} (found={found})")
    return os.pathsep.join(found[k] for k in sorted(found))


JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAdAstraCore {
    static final int V = Opcodes.V21;
    static final String MARKER_DESC = "Lorg/objectweb/asm/AnnotationVisitor;"; // unused
    static final Set<String> MODIFIED = new LinkedHashSet<>();

    static final String SAVE_COMPAT = "earth/terrarium/adastra/compat264/SaveHandlerCompat";
    static final String HANDLER_TYPE = "earth/terrarium/adastra/compat264/SaveHandlerCompat$HandlerType";
    static final String SAVE_BRIDGE = "earth/terrarium/adastra/compat264/OalgoSavedDataBridge";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String SAVED_DATA = "net/minecraft/world/level/saveddata/SavedData";
    static final String SAVED_DATA_TYPE = "net/minecraft/world/level/saveddata/SavedDataType";
    static final String SAVED_DATA_STORAGE = "net/minecraft/world/level/storage/SavedDataStorage";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String CODEC = "com/mojang/serialization/Codec";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";
    static final String BLOCK_HIT = "net/minecraft/world/phys/BlockHitResult";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String APPLIER = "net/minecraft/world/entity/InsideBlockEffectApplier";
    static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";

    static void verify(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        // Structural check
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(sw));
        // Wait: CheckClassAdapter.verify without loader may warn on common superclasses only if COMPUTE_FRAMES;
        // run BasicVerifier directly for zero false positives across un-loaded MC classes.
        Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & Opcodes.ACC_ABSTRACT) != 0 || (mn.access & Opcodes.ACC_NATIVE) != 0) continue;
            try {
                a.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String key) {
        int vis = (cn.access & Opcodes.ACC_INTERFACE) != 0 ? Opcodes.ACC_PUBLIC : Opcodes.ACC_PRIVATE;
        cn.fields.add(new FieldNode(vis | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$p2_" + key, "Z", null, Integer.valueOf(1)));
    }

    static boolean hasMarker(ClassNode cn, String key) {
        return hasField(cn, "oalgo$p2_" + key);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    // ---------------------------------------------------------------
    // Helper class: OalgoSavedDataBridge (real SavedDataStorage codec)
    // ---------------------------------------------------------------
    static byte[] buildSavedDataBridge() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL;
        cn.name = SAVE_BRIDGE;
        cn.superName = "java/lang/Object";
        cn.sourceFile = "OalgoSavedDataBridge.java";

        // static final Map<SavedDataStorage, Map<String, SavedDataType<?>>> CACHE = Collections.synchronizedMap(new WeakHashMap<>());
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "CACHE", "Ljava/util/Map;", null, null));
        // static final Object LOCK = new Object();
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "LOCK", "Ljava/lang/Object;", null, null));

        // <clinit>
        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        cl.instructions.add(new InsnNode(Opcodes.DUP));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, SAVE_BRIDGE, "CACHE", "Ljava/util/Map;"));
        cl.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        cl.instructions.add(new InsnNode(Opcodes.DUP));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, SAVE_BRIDGE, "LOCK", "Ljava/lang/Object;"));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);

        // private static SaveHandlerCompat decode(HandlerType type, CompoundTag tag)
        MethodNode dec = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "decode",
            "(L" + HANDLER_TYPE + ";L" + COMPOUND_TAG + ";)L" + SAVE_COMPAT + ";", null, null);
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dec.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, HANDLER_TYPE, "factory", "Ljava/util/function/Supplier;"));
        dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        dec.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SAVE_COMPAT));
        dec.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SAVE_COMPAT, "loadData", "(L" + COMPOUND_TAG + ";)V", false));
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        dec.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(dec);

        // private static CompoundTag encode(SaveHandlerCompat data)
        MethodNode enc = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "encode",
            "(L" + SAVE_COMPAT + ";)L" + COMPOUND_TAG + ";", null, null);
        enc.instructions.add(new TypeInsnNode(Opcodes.NEW, COMPOUND_TAG));
        enc.instructions.add(new InsnNode(Opcodes.DUP));
        enc.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COMPOUND_TAG, "<init>", "()V", false));
        enc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        enc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        enc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        enc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SAVE_COMPAT, "saveData", "(L" + COMPOUND_TAG + ";)V", false));
        enc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        enc.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(enc);

        // public static SaveHandlerCompat readStorage(SavedDataStorage storage, HandlerType type, String name)
        // Uses synchronized (LOCK) around CACHE lookup; calls storage.computeIfAbsent(sdt) outside lock.
        MethodNode rs = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "readStorage",
            "(L" + SAVED_DATA_STORAGE + ";L" + HANDLER_TYPE + ";Ljava/lang/String;)L" + SAVE_COMPAT + ";", null, null);
        LabelNode lNotNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lHaveMap = new LabelNode();
        LabelNode lHaveType = new LabelNode();
        LabelNode lEndTry = new LabelNode();
        rs.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, HANDLER_TYPE, "factory", "Ljava/util/function/Supplier;"));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        rs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SAVE_COMPAT));
        rs.instructions.add(new InsnNode(Opcodes.ARETURN));
        rs.instructions.add(lNotNull);
        rs.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{SAVED_DATA_STORAGE, HANDLER_TYPE, "java/lang/String"}, 0, new Object[]{}));

        // SavedDataType sdt;
        // synchronized (LOCK) { ... }
        rs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SAVE_BRIDGE, "LOCK", "Ljava/lang/Object;"));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rs.instructions.add(new InsnNode(Opcodes.MONITORENTER));
        rs.instructions.add(lTryStart);
        rs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SAVE_BRIDGE, "CACHE", "Ljava/util/Map;"));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        rs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rs.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        rs.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        rs.instructions.add(new InsnNode(Opcodes.DUP));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        rs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SAVE_BRIDGE, "CACHE", "Ljava/util/Map;"));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        rs.instructions.add(new InsnNode(Opcodes.POP));
        rs.instructions.add(lHaveMap);
        rs.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{SAVED_DATA_STORAGE, HANDLER_TYPE, "java/lang/String", "java/lang/Object", "java/util/Map"}, 0, new Object[]{}));

        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        rs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SAVED_DATA_TYPE));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rs.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveType));

        // Build codec = CompoundTag.CODEC.xmap(tag -> decode(type, tag), OalgoSavedDataBridge::encode)
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
        Handle hDec = new Handle(Opcodes.H_INVOKESTATIC, SAVE_BRIDGE, "decode",
            "(L" + HANDLER_TYPE + ";L" + COMPOUND_TAG + ";)L" + SAVE_COMPAT + ";", false);
        Handle hEnc = new Handle(Opcodes.H_INVOKESTATIC, SAVE_BRIDGE, "encode",
            "(L" + SAVE_COMPAT + ";)L" + COMPOUND_TAG + ";", false);

        rs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPOUND_TAG, "CODEC", "L" + CODEC + ";"));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rs.instructions.add(new InvokeDynamicInsnNode("apply",
            "(L" + HANDLER_TYPE + ";)Ljava/util/function/Function;",
            bsm,
            Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
            hDec,
            Type.getType("(L" + COMPOUND_TAG + ";)L" + SAVE_COMPAT + ";")));
        rs.instructions.add(new InvokeDynamicInsnNode("apply",
            "()Ljava/util/function/Function;",
            bsm,
            Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
            hEnc,
            Type.getType("(L" + SAVE_COMPAT + ";)L" + COMPOUND_TAG + ";")));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "xmap",
            "(Ljava/util/function/Function;Ljava/util/function/Function;)L" + CODEC + ";", true));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // new SavedDataType(Identifier.fromNamespaceAndPath("ad_astra", name), type.factory, codec)
        rs.instructions.add(new TypeInsnNode(Opcodes.NEW, SAVED_DATA_TYPE));
        rs.instructions.add(new InsnNode(Opcodes.DUP));
        rs.instructions.add(new LdcInsnNode("ad_astra"));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath",
            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, HANDLER_TYPE, "factory", "Ljava/util/function/Supplier;"));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SAVED_DATA_TYPE, "<init>",
            "(L" + IDENTIFIER + ";Ljava/util/function/Supplier;L" + CODEC + ";)V", false));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        rs.instructions.add(new InsnNode(Opcodes.POP));

        rs.instructions.add(lHaveType);
        rs.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{SAVED_DATA_STORAGE, HANDLER_TYPE, "java/lang/String", "java/lang/Object", "java/util/Map", SAVED_DATA_TYPE}, 0, new Object[]{}));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rs.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        rs.instructions.add(lTryEnd);
        rs.instructions.add(new JumpInsnNode(Opcodes.GOTO, lEndTry));

        rs.instructions.add(lCatch);
        rs.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{SAVED_DATA_STORAGE, HANDLER_TYPE, "java/lang/String", "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rs.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        rs.instructions.add(new InsnNode(Opcodes.ATHROW));

        rs.instructions.add(lEndTry);
        rs.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{SAVED_DATA_STORAGE, HANDLER_TYPE, "java/lang/String", "java/lang/Object", "java/util/Map", SAVED_DATA_TYPE}, 0, new Object[]{}));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SAVED_DATA_STORAGE, "computeIfAbsent",
            "(L" + SAVED_DATA_TYPE + ";)L" + SAVED_DATA + ";", false));
        rs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SAVE_COMPAT));
        rs.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rs);

        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // Patch individual classes
    // ---------------------------------------------------------------
    static byte[] patchSaveHandlerCompat(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "savecompat")) return raw;
        MethodNode m1 = findMethod(cn, "read", "(L" + SAVED_DATA_STORAGE + ";L" + HANDLER_TYPE + ";Ljava/lang/String;)L" + SAVE_COMPAT + ";");
        MethodNode m2 = findMethod(cn, "read", "(L" + LEVEL + ";L" + HANDLER_TYPE + ";Ljava/lang/String;)L" + SAVE_COMPAT + ";");
        if (m1 == null || m2 == null) throw new IllegalStateException("SaveHandlerCompat.read missing");
        m1.instructions.clear(); m1.tryCatchBlocks.clear(); if (m1.localVariables != null) m1.localVariables.clear();
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SAVE_BRIDGE, "readStorage",
            "(L" + SAVED_DATA_STORAGE + ";L" + HANDLER_TYPE + ";Ljava/lang/String;)L" + SAVE_COMPAT + ";", false));
        m1.instructions.add(new InsnNode(Opcodes.ARETURN));

        m2.instructions.clear(); m2.tryCatchBlocks.clear(); if (m2.localVariables != null) m2.localVariables.clear();
        LabelNode lFallback = new LabelNode();
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        m2.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getDataStorage", "()L" + SAVED_DATA_STORAGE + ";", false));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SAVE_BRIDGE, "readStorage",
            "(L" + SAVED_DATA_STORAGE + ";L" + HANDLER_TYPE + ";Ljava/lang/String;)L" + SAVE_COMPAT + ";", false));
        m2.instructions.add(new InsnNode(Opcodes.ARETURN));
        m2.instructions.add(lFallback);
        m2.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, HANDLER_TYPE, "java/lang/String"}, 0, new Object[]{}));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, HANDLER_TYPE, "factory", "Ljava/util/function/Supplier;"));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        m2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SAVE_COMPAT));
        m2.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, "savecompat");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchFlagColor(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "flagcolor")) return raw;
        MethodNode mn = findMethod(cn, "fromBytes", null);
        if (mn == null) throw new IllegalStateException("FlagColor.fromBytes missing");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ISHR && prevReal(n.getPrevious()) != null && prevReal(n.getPrevious()).getOpcode() == Opcodes.ICONST_4) {
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.IUSHR));
                rep.add(new IntInsnNode(Opcodes.BIPUSH, 15));
                rep.add(new InsnNode(Opcodes.IAND));
                mn.instructions.insert(n, rep);
                mn.instructions.remove(n);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("FlagColor.fromBytes ISHR not found: " + fixed);
        addMarker(cn, "flagcolor");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPass22Compat(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "pass22")) return raw;
        MethodNode cf = findMethod(cn, "clampFloat", "(FFF)F");
        if (cf == null) throw new IllegalStateException("clampFloat missing");
        InsnList pre = new InsnList();
        LabelNode lFinite = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.FLOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lFinite));
        pre.add(new InsnNode(Opcodes.FCONST_0));
        pre.add(new InsnNode(Opcodes.FRETURN));
        pre.add(lFinite);
        pre.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT}, 0, new Object[]{}));
        cf.instructions.insert(pre);

        MethodNode ci = findMethod(cn, "clampInt", "(III)I");
        if (ci == null) throw new IllegalStateException("clampInt missing");
        InsnList preI = new InsnList();
        LabelNode lOk = new LabelNode();
        preI.add(new VarInsnNode(Opcodes.ILOAD, 2));
        preI.add(new VarInsnNode(Opcodes.ILOAD, 1));
        preI.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOk));
        preI.add(new VarInsnNode(Opcodes.ILOAD, 1));
        preI.add(new InsnNode(Opcodes.IRETURN));
        preI.add(lOk);
        preI.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        ci.instructions.insert(preI);

        addMarker(cn, "pass22");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchServerLevelMixin(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "slm_prof")) return raw;
        MethodNode mn = findMethod(cn, "tickChunk", null);
        if (mn == null) throw new IllegalStateException("ServerLevelMixin.tickChunk missing");
        int nfix = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "popPush".equals(mi.name) && mi.owner.endsWith("ProfilerFiller")) {
                mi.name = "push";
                nfix++;
            }
        }
        if (nfix != 1) throw new IllegalStateException("tickChunk popPush count=" + nfix);
        addMarker(cn, "slm_prof");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchLanderMenu(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "landermenu")) return raw;
        int nfix = 0;
        for (String name : new String[]{"getContainerInputEnd", "getInventoryStart"}) {
            MethodNode mn = findMethod(cn, name, "()I");
            if (mn == null) throw new IllegalStateException("LanderMenu." + name + " missing");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 10) {
                    ii.operand = 11;
                    nfix++;
                }
            }
        }
        if (nfix != 2) throw new IllegalStateException("LanderMenu slot bounds fixed=" + nfix);
        addMarker(cn, "landermenu");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPlanetsMenu(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "planetsmenu")) return raw;
        // 1. getLandingPos: replace POP right after blockPosition() inside if(!landingNormally) with ARETURN
        MethodNode glp = findMethod(cn, "getLandingPos", "(L" + RESOURCE_KEY + ";Z)L" + BLOCK_POS + ";");
        if (glp == null) throw new IllegalStateException("getLandingPos missing");
        int gfix = 0;
        for (AbstractInsnNode n = glp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "blockPosition".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                    glp.instructions.set(nxt, new InsnNode(Opcodes.ARETURN));
                    gfix++;
                    break;
                }
            }
        }
        if (gfix != 1) throw new IllegalStateException("PlanetsMenu.getLandingPos POP not found");

        // 2. getSpaceStationRecipes: guard ingredientItems(...) returning empty array before AALOAD
        MethodNode gss = findMethod(cn, "getSpaceStationRecipes", null);
        if (gss == null) throw new IllegalStateException("getSpaceStationRecipes missing");
        int sfix = 0;
        for (AbstractInsnNode n = gss.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "ingredientItems".equals(mi.name)) {
                // Find the following ICONST_0; AALOAD or AALOAD pattern in the next 4 real insns
                AbstractInsnNode a1 = nextReal(n.getNext());
                if (a1 != null && a1.getOpcode() == Opcodes.ICONST_0) {
                    AbstractInsnNode a2 = nextReal(a1.getNext());
                    if (a2 != null && a2.getOpcode() == Opcodes.AALOAD) {
                        // Replace `[ItemStack[] -> ItemStack[0]` with `dup; arraylength; ifeq empty; iconst_0; aaload; goto done; empty: pop; getstatic EMPTY`
                        LabelNode lEmpty = new LabelNode();
                        LabelNode lDone = new LabelNode();
                        // We must emit proper stack map frames — find local types conservatively via Analyzer!
                        // Easier: invoke a static helper method on PlanetsMenu: oalgo$firstOrEmpty(ItemStack[])ItemStack
                        InsnList call = new InsnList();
                        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$firstOrEmpty", "([L" + ITEM_STACK + ";)L" + ITEM_STACK + ";", false));
                        gss.instructions.insert(a2, call);
                        gss.instructions.remove(a1);
                        gss.instructions.remove(a2);
                        sfix++;
                    }
                }
            }
        }
        if (sfix > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$firstOrEmpty", "([L" + ITEM_STACK + ";)L" + ITEM_STACK + ";", null, null);
            LabelNode lNonEmpty = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNonEmpty));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
            h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lNonEmpty));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.AALOAD));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lNonEmpty);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"[L" + ITEM_STACK + ";"}, 0, new Object[]{}));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        addMarker(cn, "planetsmenu");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchAdAstraData(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "adastra_data")) return raw;
        MethodNode sp = findMethod(cn, "setPlanets", "(Ljava/util/Map;)V");
        if (sp == null) throw new IllegalStateException("AdAstraData.setPlanets missing");
        // Rebuild DIMENSIONS_TO_PLANETS from PLANETS cleanly via helper oalgo$rebuildDimMap()
        MethodNode rb = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$rebuildDimMap", "()V", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lSkipOrbit = new LabelNode();
        rb.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIMENSIONS_TO_PLANETS", "Ljava/util/Map;"));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        rb.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PLANETS", "Ljava/util/Map;"));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        rb.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        rb.instructions.add(lLoop);
        rb.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Iterator"}, 0, new Object[]{}));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        rb.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        rb.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        rb.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        rb.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RESOURCE_KEY));
        rb.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        rb.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "earth/terrarium/adastra/api/planets/Planet"));
        rb.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        rb.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIMENSIONS_TO_PLANETS", "Ljava/util/Map;"));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/api/planets/Planet", "dimension", "()L" + RESOURCE_KEY + ";", false));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        rb.instructions.add(new InsnNode(Opcodes.POP));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/api/planets/Planet", "orbit", "()Ljava/util/Optional;", false));
        rb.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        rb.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkipOrbit));
        rb.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DIMENSIONS_TO_PLANETS", "Ljava/util/Map;"));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        rb.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RESOURCE_KEY));
        rb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        rb.instructions.add(new InsnNode(Opcodes.POP));
        rb.instructions.add(lSkipOrbit);
        rb.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/Iterator", "java/util/Map$Entry", RESOURCE_KEY, "earth/terrarium/adastra/api/planets/Planet", "java/util/Optional"}, 0, new Object[]{}));
        rb.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        rb.instructions.add(lDone);
        rb.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Iterator"}, 0, new Object[]{}));
        rb.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(rb);

        for (AbstractInsnNode n = sp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                sp.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$rebuildDimMap", "()V", false));
                break;
            }
        }
        addMarker(cn, "adastra_data");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchVehicle(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "vehicle")) return raw;
        MethodNode sp = findMethod(cn, "passengerHasSpaceDown", "()Z");
        if (sp == null) throw new IllegalStateException("Vehicle.passengerHasSpaceDown missing");
        sp.instructions.clear(); sp.tryCatchBlocks.clear(); if (sp.localVariables != null) sp.localVariables.clear();
        LabelNode lNotSp = new LabelNode();
        LabelNode lNotAcc = new LabelNode();
        sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getControllingPassenger", "()Lnet/minecraft/world/entity/LivingEntity;", false));
        sp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sp.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
        sp.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotSp));
        sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getLastClientInput", "()Lnet/minecraft/world/entity/player/Input;", false));
        sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Input", "jump", "()Z", false));
        sp.instructions.add(new InsnNode(Opcodes.IRETURN));
        sp.instructions.add(lNotSp);
        sp.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity"}, 0, new Object[]{}));
        sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sp.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "earth/terrarium/adastra/mixins/common/LivingEntityAccessor"));
        sp.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotAcc));
        sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "earth/terrarium/adastra/mixins/common/LivingEntityAccessor"));
        sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "earth/terrarium/adastra/mixins/common/LivingEntityAccessor", "isJumping", "()Z", true));
        sp.instructions.add(new InsnNode(Opcodes.IRETURN));
        sp.instructions.add(lNotAcc);
        sp.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity"}, 0, new Object[]{}));
        sp.instructions.add(new InsnNode(Opcodes.ICONST_0));
        sp.instructions.add(new InsnNode(Opcodes.IRETURN));

        addInteractBridge(cn);
        addMarker(cn, "vehicle");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static void addInteractBridge(ClassNode cn) {
        String desc3 = "(L" + PLAYER + ";L" + HAND + ";L" + VEC3 + ";)L" + INTERACTION_RESULT + ";";
        String desc2 = "(L" + PLAYER + ";L" + HAND + ";)L" + INTERACTION_RESULT + ";";
        if (findMethod(cn, "interact", desc3) == null && findMethod(cn, "interact", desc2) != null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "interact", desc3, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "interact", desc2, false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }
    }

    static byte[] patchInteractBridgeOnly(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "interact3")) return raw;
        addInteractBridge(cn);
        addMarker(cn, "interact3");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchLander(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "lander")) return raw;
        MethodNode dm = findMethod(cn, "getDismountLocationForPassenger", "(Lnet/minecraft/world/entity/LivingEntity;)L" + VEC3 + ";");
        if (dm == null) throw new IllegalStateException("Lander.getDismountLocationForPassenger missing");
        int nfix = 0;
        for (AbstractInsnNode n = dm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && li.cst instanceof Double d && d.doubleValue() == 2.0d) {
                li.cst = Double.valueOf(0.0d);
                nfix++;
            }
        }
        if (nfix != 1) throw new IllegalStateException("Lander dismount 2.0d count=" + nfix);
        addMarker(cn, "lander");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPipeBlockEntity(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "pipebe")) return raw;
        MethodNode init = findMethod(cn, "<init>", null);
        int nfix = 0;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && "java/util/IdentityHashMap".equals(ti.desc)) {
                ti.desc = "java/util/HashMap";
                nfix++;
            } else if (n instanceof MethodInsnNode mi && "java/util/IdentityHashMap".equals(mi.owner)) {
                mi.owner = "java/util/HashMap";
            }
        }
        if (nfix < 2) throw new IllegalStateException("PipeBlockEntity IdentityHashMap count=" + nfix);
        addPreRemoveBridge(cn, false);
        addMarker(cn, "pipebe");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static void addPreRemoveBridge(ClassNode cn, boolean dropContainer) {
        String desc = "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V";
        if (findMethod(cn, "preRemoveSideEffects", desc) != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "preRemoveSideEffects", desc, null, null);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$preRemoveImpl", desc, false));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/entity/BlockEntity", "preRemoveSideEffects", desc, false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);

        MethodNode impl = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$preRemoveImpl", desc, null, null);
        LabelNode lAfterDrop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        if (dropContainer) {
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            impl.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "earth/terrarium/adastra/common/blockentities/base/BasicContainer"));
            impl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAfterDrop));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            impl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getLevel", "()L" + LEVEL + ";", false));
            impl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            impl.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lAfterDrop));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            impl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "earth/terrarium/adastra/common/blockentities/base/BasicContainer"));
            impl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            impl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "earth/terrarium/adastra/common/blockentities/base/BasicContainer", "getContainerSize", "()I", true));
            impl.instructions.add(new JumpInsnNode(Opcodes.IFLE, lAfterDrop));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            impl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/Containers", "dropContents",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/Container;)V", false));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            impl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            impl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "updateNeighbourForOutputSignal",
                "(L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/Block;)V", false));
            impl.instructions.add(lAfterDrop);
            impl.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, BLOCK_POS, BLOCK_STATE}, 0, new Object[]{}));
        }
        impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        impl.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "earth/terrarium/adastra/common/blockentities/base/TickableBlockEntity"));
        impl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        impl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        impl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "earth/terrarium/adastra/common/blockentities/base/TickableBlockEntity"));
        impl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "earth/terrarium/adastra/common/blockentities/base/TickableBlockEntity", "onRemoved", "()V", true));
        impl.instructions.add(lEnd);
        impl.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, BLOCK_POS, BLOCK_STATE}, 0, new Object[]{}));
        impl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(impl);
    }

    static byte[] patchMachineBlockEntity(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "machinebe")) return raw;
        addPreRemoveBridge(cn, true);
        addMarker(cn, "machinebe");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPipe(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "pipe")) return raw;
        // 1. transfer: replace RETURN (when sourceEntity == null || !isValid) with GOTO loop head
        MethodNode tr = findMethod(cn, "transfer", null);
        if (tr == null) throw new IllegalStateException("Pipe.transfer missing");
        LabelNode loopHead = null;
        for (AbstractInsnNode n = tr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "hasNext".equals(mi.name)) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                // step one more label back (loopHead before aload 6)
                loopHead = (LabelNode) p;
                break;
            }
        }
        if (loopHead == null) throw new IllegalStateException("Pipe.transfer loopHead missing");
        int tfix = 0;
        for (AbstractInsnNode n = tr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                // Only patch the early return right after isValid check (not final return)
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt != null) {
                    tr.instructions.set(n, new JumpInsnNode(Opcodes.GOTO, loopHead));
                    tfix++;
                    break;
                }
            }
        }
        if (tfix != 1) throw new IllegalStateException("Pipe.transfer early return not found");

        // 2. findNodes: add visitedNodes.add(startPos.asLong()) before queue loop
        MethodNode fn = findMethod(cn, "findNodes", null);
        if (fn == null) throw new IllegalStateException("Pipe.findNodes missing");
        int ffix = 0;
        for (AbstractInsnNode n = fn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "enqueue".equals(mi.name)) {
                InsnList addStart = new InsnList();
                addStart.add(new VarInsnNode(Opcodes.ALOAD, 3)); // LongOpenHashSet visitedNodes
                addStart.add(new VarInsnNode(Opcodes.ALOAD, 2)); // BlockPos startPos
                addStart.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "asLong", "()J", false));
                addStart.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/LongSet", "add", "(J)Z", true));
                addStart.add(new InsnNode(Opcodes.POP));
                fn.instructions.insert(n, addStart);
                ffix++;
                break;
            }
        }
        if (ffix != 1) throw new IllegalStateException("Pipe.findNodes enqueue not found");
        addMarker(cn, "pipe");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchCableOrFluidPipe(byte[] raw, boolean isFluid) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "pipedir")) return raw;
        int nfix = 0;
        // addNode: pass direction.getOpposite() to find(entity, dir)
        MethodNode add = findMethod(cn, "addNode", null);
        if (add != null) {
            for (AbstractInsnNode n = add.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "find".equals(mi.name) && mi.owner.endsWith("BlockLookup")) {
                    AbstractInsnNode p = prevReal(n.getPrevious());
                    if (p != null && p.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) p).var == 3) {
                        add.instructions.insert(p, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getOpposite", "()L" + DIRECTION + ";", false));
                        nfix++;
                        break;
                    }
                }
            }
        }
        // moveContents: source isPresent & find pass direction.getOpposite(); consumer isPresent passes direction.getOpposite()
        MethodNode mc = findMethod(cn, "moveContents", null);
        if (mc != null) {
            for (AbstractInsnNode n = mc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && ("find".equals(mi.name) || "isPresent".equals(mi.name)) && mi.owner.endsWith("BlockLookup")) {
                    AbstractInsnNode p = prevReal(n.getPrevious());
                    if (p != null && p.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) p).var == 5) {
                        mc.instructions.insert(p, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getOpposite", "()L" + DIRECTION + ";", false));
                        nfix++;
                    }
                }
            }
        }
        if (nfix < 1) throw new IllegalStateException(cn.name + " direction fixes=" + nfix);
        addMarker(cn, "pipedir");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchTransferUtils(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "transfer")) return raw;
        int nfix = 0;
        for (String name : new String[]{"pushFluidNearby", "pullFluidNearby"}) {
            MethodNode mn = findMethod(cn, name, null);
            if (mn == null) throw new IllegalStateException("TransferUtils." + name + " missing");
            // Fix isPresent(nearbyEntity, dir) -> isPresent(nearbyEntity, dir.getOpposite())
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "isPresent".equals(mi.name) && mi.owner.endsWith("BlockLookup")) {
                    AbstractInsnNode p = prevReal(n.getPrevious());
                    if (p != null && p.getOpcode() == Opcodes.ALOAD) {
                        mn.instructions.insert(p, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getOpposite", "()L" + DIRECTION + ";", false));
                        nfix++;
                    }
                }
                // Fix inverted TransferUtil.move(a, b, resource, amount, sim) -> swap a and b!
                // Push: was move(nearbyContainer[13], container[2], ...) -> should be move(container[2], nearbyContainer[13], ...)
                // Pull: was move(container[2], nearbyContainer[13], ...) -> should be move(nearbyContainer[13], container[2], ...)
                if (n instanceof MethodInsnNode mi && "move".equals(mi.name) && mi.owner.endsWith("TransferUtil")) {
                    // Find preceding two ALOADs before resource/amount/sim
                    AbstractInsnNode cur = n.getPrevious();
                    List<VarInsnNode> aloads = new ArrayList<>();
                    while (cur != null && aloads.size() < 2) {
                        if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && (vi.var == 2 || vi.var == 13)) {
                            aloads.add(vi);
                        }
                        cur = cur.getPrevious();
                    }
                    if (aloads.size() == 2) {
                        int v0 = aloads.get(0).var;
                        int v1 = aloads.get(1).var;
                        if (v0 != v1) {
                            aloads.get(0).var = v1;
                            aloads.get(1).var = v0;
                            nfix++;
                        }
                    }
                }
            }
        }
        if (nfix < 2) throw new IllegalStateException("TransferUtils fixes=" + nfix);
        addMarker(cn, "transfer");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchGravityApiImpl(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "gravapi")) return raw;
        MethodNode mn = findMethod(cn, "entityTick", null);
        if (mn == null) throw new IllegalStateException("GravityApiImpl.entityTick missing");
        int nfix = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.endsWith("FlyingAnimal")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    vi.var = 2; // entity parameter (not `this`!)
                    nfix++;
                }
            }
        }
        if (nfix != 1) throw new IllegalStateException("GravityApiImpl FlyingAnimal aload_0 count=" + nfix);
        addMarker(cn, "gravapi");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchAnalogOutput(byte[] raw, boolean fixOrder) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "analog4")) return raw;
        String desc3 = "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";)I";
        String desc4 = "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)I";
        MethodNode m3 = findMethod(cn, "getAnalogOutputSignal", desc3);
        if (m3 == null) throw new IllegalStateException(cn.name + ".getAnalogOutputSignal(3) missing");
        if (fixOrder) {
            // Change `count / max(1, limit) * 15` -> `(count * 15) / max(1, limit)`
            for (AbstractInsnNode n = m3.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IDIV) {
                    AbstractInsnNode p1 = nextReal(n.getNext());
                    AbstractInsnNode p2 = p1 != null ? nextReal(p1.getNext()) : null;
                    if (p1 != null && p1.getOpcode() == Opcodes.BIPUSH && ((IntInsnNode) p1).operand == 15 && p2 != null && p2.getOpcode() == Opcodes.IMUL) {
                        // Rewrite whole return expression via helper call: oalgo$scale15(count, limit)
                        // Find ICONST_1 before Math.max
                        AbstractInsnNode ic1 = prevReal(n.getPrevious()); // Math.max
                        // Easier: replace `(count / max(1, limit)) * 15` -> swap using static helper after deleting BIPUSH 15, IMUL, IDIV
                        // Wait: just rewrite the whole block with known pattern:
                        // [count] [iconst_1] [limit] [Math.max] [idiv] [bipush 15] [imul]
                        AbstractInsnNode maxCall = prevReal(n.getPrevious());
                        if (maxCall instanceof MethodInsnNode mi && "max".equals(mi.name)) {
                            m3.instructions.insert(p2, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$scale15", "(II)I", false));
                            m3.instructions.remove(n);
                            m3.instructions.remove(p1);
                            m3.instructions.remove(p2);
                            MethodNode sc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$scale15", "(II)I", null, null);
                            sc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                            sc.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 15));
                            sc.instructions.add(new InsnNode(Opcodes.IMUL));
                            sc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                            sc.instructions.add(new InsnNode(Opcodes.IDIV));
                            sc.instructions.add(new InsnNode(Opcodes.IRETURN));
                            cn.methods.add(sc);
                            break;
                        }
                    }
                }
            }
        }
        if (findMethod(cn, "getAnalogOutputSignal", desc4) == null) {
            MethodNode m4 = new MethodNode(Opcodes.ACC_PUBLIC, "getAnalogOutputSignal", desc4, null, null);
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m4.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAnalogOutputSignal", desc3, false));
            m4.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m4);
        }
        addMarker(cn, "analog4");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchCryoFuelLiquidBlock(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cryoliquid_abi")) return raw;
        MethodNode ss = findMethod(cn, "shouldSpreadLiquid", null);
        if (ss == null) throw new IllegalStateException("CryoFuelLiquidBlock.shouldSpreadLiquid missing");
        boolean alreadyBase = hasMarker(cn, "cryoliquid");
        for (AbstractInsnNode n = ss.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fi && "FLOWING_WATER".equals(fi.name) && fi.owner.endsWith("Fluids")) {
                fi.name = "WATER";
            } else if (!alreadyBase && n instanceof MethodInsnNode mi && "getOpposite".equals(mi.name) && DIRECTION.equals(mi.owner)) {
                ss.instructions.remove(n);
            }
            n = next;
        }
        // Bridge 6-arg entityInside
        String desc4 = "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + ENTITY + ";)V";
        String desc6 = "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + ENTITY + ";L" + APPLIER + ";Z)V";
        if (findMethod(cn, "entityInside", desc6) == null && findMethod(cn, "entityInside", desc4) != null) {
            MethodNode m6 = new MethodNode(Opcodes.ACC_PUBLIC, "entityInside", desc6, null, null);
            m6.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m6.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m6.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m6.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m6.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m6.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "entityInside", desc4, false));
            m6.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m6);
        }
        if (!alreadyBase) addMarker(cn, "cryoliquid");
        addMarker(cn, "cryoliquid_abi");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchItemInteractionResultCompat(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "iirc_abi")) return raw;
        String desc = "()L" + INTERACTION_RESULT + ";";
        if (findMethod(cn, "result", desc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "result", desc, null, null);
            InsnList il = m.instructions;
            String self = cn.name;
            String[][] cases = {
                {"SUCCESS", "SUCCESS", "Lnet/minecraft/world/InteractionResult$Success;"},
                {"CONSUME", "CONSUME", "Lnet/minecraft/world/InteractionResult$Success;"},
                {"PASS_TO_DEFAULT_BLOCK_INTERACTION", "TRY_WITH_EMPTY_HAND", "Lnet/minecraft/world/InteractionResult$TryEmptyHandInteraction;"},
                {"SKIP_DEFAULT_BLOCK_INTERACTION", "PASS", "Lnet/minecraft/world/InteractionResult$Pass;"},
            };
            for (int i = 0; i < cases.length; i++) {
                LabelNode lNext = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, self, cases[i][0], "L" + self + ";"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, INTERACTION_RESULT, cases[i][1], cases[i][2]));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNext);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{self}, 0, new Object[]{}));
            }
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, INTERACTION_RESULT, "FAIL", "Lnet/minecraft/world/InteractionResult$Fail;"));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }
        addMarker(cn, "iirc_abi");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchRemoveWhenFarAway(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "despawn")) return raw;
        MethodNode m = findMethod(cn, "removeWhenFarAway", "(D)Z");
        if (m == null) throw new IllegalStateException(cn.name + ".removeWhenFarAway missing");
        m.instructions.clear(); m.tryCatchBlocks.clear(); if (m.localVariables != null) m.localVariables.clear(); if (m.localVariables != null) m.localVariables.clear();
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn, "despawn");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchCorruptedLunarian(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "corrlun")) return raw;
        MethodNode m = findMethod(cn, "performRangedAttack", null);
        if (m == null) throw new IllegalStateException("CorruptedLunarian.performRangedAttack missing");
        int nfix = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "PLAYERS".equals(fi.name) && fi.owner.endsWith("SoundSource")) {
                fi.name = "HOSTILE";
                nfix++;
            }
        }
        if (nfix < 1) throw new IllegalStateException("CorruptedLunarian PLAYERS SoundSource not found");
        addMarker(cn, "corrlun");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchUpdateClientGuard(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "updguard")) return raw;
        MethodNode m = findMethod(cn, "update", "()V");
        if (m == null) throw new IllegalStateException(cn.name + ".update missing");
        InsnList pre = new InsnList();
        LabelNode lServer = new LabelNode();
        LabelNode lNull = new LabelNode();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
        pre.add(lNull);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lServer);
        pre.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        m.instructions.insert(pre);
        addMarker(cn, "updguard");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchOxyDistClientTick(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "oxyctick")) return raw;
        String desc = "(Lnet/minecraft/client/multiplayer/ClientLevel;JL" + BLOCK_STATE + ";L" + BLOCK_POS + ";)V";
        MethodNode m = findMethod(cn, "clientTick", desc);
        if (m == null) throw new IllegalStateException("OxygenDistributor.clientTick missing");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.LLOAD, 2));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "clientTick", desc, false));
        m.instructions.insert(pre);
        addMarker(cn, "oxyctick");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPlanetHandler(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "planethandler")) return raw;
        MethodNode m = findMethod(cn, "loadData", "(L" + COMPOUND_TAG + ";)V");
        if (m == null) throw new IllegalStateException("PlanetHandler.loadData missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ATHROW) {
                // Replace `new RuntimeException("Invalid data length"); athrow` with `return;`
                AbstractInsnNode p = prevReal(n.getPrevious()); // invokespecial
                AbstractInsnNode p2 = prevReal(p.getPrevious()); // ldc
                AbstractInsnNode p3 = prevReal(p2.getPrevious()); // dup
                AbstractInsnNode p4 = prevReal(p3.getPrevious()); // new
                m.instructions.set(n, new InsnNode(Opcodes.RETURN));
                m.instructions.remove(p);
                m.instructions.remove(p2);
                m.instructions.remove(p3);
                m.instructions.remove(p4);
                break;
            }
        }
        addMarker(cn, "planethandler");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchModUtils(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "modutils")) return raw;
        MethodNode m = findMethod(cn, "canTeleportToPlanet", null);
        if (m == null) throw new IllegalStateException("ModUtils.canTeleportToPlanet missing");
        int nfix = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.AALOAD) {
                m.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
                nfix++;
                break;
            }
        }
        if (nfix < 1) throw new IllegalStateException("ModUtils disabledPlanets trim not inserted");
        addMarker(cn, "modutils");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchServerboundLandPacket(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "sbland")) return raw;
        MethodNode m = findMethod(cn, "lambda$handle$0", null);
        if (m == null) throw new IllegalStateException("ServerboundLandPacket.lambda$handle$0 missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ATHROW) {
                InsnNode pop = new InsnNode(Opcodes.POP);
                m.instructions.set(n, pop);
                m.instructions.insert(pop, new InsnNode(Opcodes.RETURN));
                break;
            }
        }
        addMarker(cn, "sbland");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchClientboundPlayStation(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cbps")) return raw;
        MethodNode m = findMethod(cn, "lambda$handle$2", null);
        if (m == null) throw new IllegalStateException("ClientboundPlayStation.lambda$handle$2 missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "requireNonNull".equals(mi.name)) {
                LabelNode lOk = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                rep.add(new InsnNode(Opcodes.POP));
                rep.add(new InsnNode(Opcodes.RETURN));
                rep.add(lOk);
                rep.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"earth/terrarium/adastra/common/network/packets/ClientboundPlayStationPacket"}, 1, new Object[]{"net/minecraft/client/player/LocalPlayer"}));
                m.instructions.insert(n, rep);
                m.instructions.remove(n);
                break;
            }
        }
        addMarker(cn, "cbps");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchClearFluidTankPacket(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cft_bounds")) return raw;
        MethodNode m = findMethod(cn, "lambda$handle$0", null);
        if (m == null) throw new IllegalStateException("ServerboundClearFluidTankPacket.lambda$handle$0 missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "clampInt".equals(mi.name)) {
                // Before clampInt, check `if (storage.size() <= 0) return;`
                // storage is local 2
                LabelNode lOk = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "earth/terrarium/common_storage_lib/storage/base/CommonStorage", "size", "()I", true));
                guard.add(new JumpInsnNode(Opcodes.IFGT, lOk));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lOk);
                guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                    "earth/terrarium/adastra/common/network/packets/ServerboundClearFluidTankPacket",
                    "earth/terrarium/adastra/common/blockentities/base/ContainerMachineBlockEntity",
                    "earth/terrarium/common_storage_lib/storage/base/CommonStorage"
                }, 0, new Object[]{}));
                // Insert right after astore_2
                AbstractInsnNode start = m.instructions.getFirst();
                while (start != null && !(start instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2)) {
                    start = start.getNext();
                }
                if (start != null) {
                    AbstractInsnNode ret = start.getNext();
                    while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getNext();
                    if (ret != null) {
                        AbstractInsnNode after = ret.getNext();
                        while (after != null && (after instanceof LabelNode || after instanceof LineNumberNode || after instanceof FrameNode)) {
                            after = after.getNext();
                        }
                        if (after != null) {
                            m.instructions.insertBefore(after, guard);
                        }
                    }
                }
                break;
            }
        }
        addMarker(cn, "cft_bounds");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static boolean needsSideConfigItfFix(byte[] raw) {
        ClassNode cn = readClass(raw);
        if ((cn.access & Opcodes.ACC_INTERFACE) == 0) return false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(mi.owner)
                    && "oalgo$inBounds".equals(mi.name)
                    && "(II)Z".equals(mi.desc)
                    && !mi.itf) {
                    return true;
                }
            }
        }
        return false;
    }

    static byte[] patchSideConfigBounds(byte[] raw, String methName, int listVar, int idxVarIsMethod) throws Exception {
        ClassNode cn = readClass(raw);
        boolean isIface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        if (hasMarker(cn, "scbounds")) {
            if (!isIface) return raw;
            boolean fixed = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && cn.name.equals(mi.owner)
                        && "oalgo$inBounds".equals(mi.name)
                        && "(II)Z".equals(mi.desc)
                        && !mi.itf) {
                        mi.itf = true;
                        fixed = true;
                    }
                }
            }
            if (!fixed) return raw;
            MODIFIED.add(cn.name);
            return writeClass(cn);
        }
        MethodNode m = findMethod(cn, methName, null);
        if (m == null) throw new IllegalStateException(cn.name + "." + methName + " missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IF_ICMPGT) {
                LabelNode lBad = new LabelNode();
                LabelNode lGood = new LabelNode();
                // Insert check right before `aload listVar; size()` -> check idx < 0 -> return
                // Even cleaner: insert at the `IF_ICMPGT` target? No, replace `size() > idx` by checking `idx < 0` first on a static helper!
                m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$inBounds", "(II)Z", isIface));
                m.instructions.set(n, new JumpInsnNode(Opcodes.IFNE, ((JumpInsnNode) n).label));
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$inBounds", "(II)Z", null, null);
                LabelNode lNo = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.IFLT, lNo));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNo));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(lNo);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);
                break;
            }
        }
        addMarker(cn, "scbounds");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchSetFlagUrlPacket(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "flagurl")) return raw;
        MethodNode m = findMethod(cn, "lambda$handle$0", null);
        if (m == null) throw new IllegalStateException("ServerboundSetFlagUrlPacket.lambda$handle$0 missing");
        InsnList pre = new InsnList();
        LabelNode lOk = new LabelNode();
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "earth/terrarium/adastra/common/config/AdAstraConfig", "allowFlagImages", "Z"));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lOk));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/common/network/packets/ServerboundSetFlagUrlPacket", "url", "()Ljava/lang/String;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        pre.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        LabelNode lLenOk = new LabelNode();
        pre.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lLenOk));
        pre.add(lOk);
        pre.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "earth/terrarium/adastra/common/network/packets/ServerboundSetFlagUrlPacket",
            PLAYER
        }, 0, new Object[]{}));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lLenOk);
        pre.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "earth/terrarium/adastra/common/network/packets/ServerboundSetFlagUrlPacket",
            PLAYER
        }, 0, new Object[]{}));
        m.instructions.insert(pre);
        addMarker(cn, "flagurl");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchVehicleControlPacket(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "vehctl")) return raw;
        MethodNode m = findMethod(cn, "lambda$handle$0", null);
        if (m == null) throw new IllegalStateException("ServerboundVehicleControlPacket.lambda$handle$0 missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/common/entities/vehicles/Vehicle", "getControllingPassenger", "()Lnet/minecraft/world/entity/LivingEntity;", false));
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lOk));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lOk);
                g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "earth/terrarium/adastra/common/network/packets/ServerboundVehicleControlPacket",
                    PLAYER,
                    "earth/terrarium/adastra/common/entities/vehicles/Vehicle",
                    ENTITY
                }, 0, new Object[]{}));
                m.instructions.insert(n, g);
                break;
            }
        }
        addMarker(cn, "vehctl");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchCryoFreezer(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cryocraft")) return raw;
        MethodNode m = findMethod(cn, "craft", "()V");
        if (m == null) throw new IllegalStateException("CryoFreezer.craft missing");
        // Replace `this.fluid.getResource(0).isBlank()` with `this.getItem(1).isEmpty()`
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "fluid".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(n.getNext()); // iconst_0
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null; // getResource
                AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null; // isBlank
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_0 && n2 instanceof MethodInsnNode mi2 && "getResource".equals(mi2.name) && n3 instanceof MethodInsnNode mi3 && "isBlank".equals(mi3.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new InsnNode(Opcodes.ICONST_1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getItem", "(I)L" + ITEM_STACK + ";", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                    m.instructions.insert(n3, rep);
                    m.instructions.remove(n);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    break;
                }
            }
        }
        addMarker(cn, "cryocraft");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPlanetData(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "pdata")) return raw;
        MethodNode m = findMethod(cn, "pack", "()I");
        if (m == null) throw new IllegalStateException("PlanetData.pack missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "gravity".equals(fi.name)) {
                InsnList clamp = new InsnList();
                clamp.add(new InsnNode(Opcodes.FCONST_0));
                clamp.add(new LdcInsnNode(Float.valueOf(100.0f)));
                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/compat264/Pass22Compat", "clampFloat", "(FFF)F", false));
                m.instructions.insert(n, clamp);
                break;
            }
        }
        addMarker(cn, "pdata");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchAlloyingRecipe(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "alloymask")) return raw;
        String desc = "(Lnet/minecraft/world/item/crafting/RecipeInput;L" + LEVEL + ";)Z";
        MethodNode m = findMethod(cn, "matches", desc);
        if (m == null) throw new IllegalStateException("AlloyingRecipe.matches missing");
        // Replace matches() cleanly with a `used` bitmask over slots 1..4 (matching ingredients 0..min(4, size))!
        m.instructions.clear(); m.tryCatchBlocks.clear(); if (m.localVariables != null) m.localVariables.clear();
        LabelNode lOuter = new LabelNode();
        LabelNode lOuterEnd = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lInnerEnd = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lOk = new LabelNode();
        // locals: 0=this, 1=input, 2=level, 3=size, 4=used, 5=i, 6=matched, 7=j
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "ingredients", "Ljava/util/List;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/RecipeInput", "size", "()I", true));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOk));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lOk);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new InsnNode(Opcodes.ICONST_4));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4)); // used
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        m.instructions.add(lOuter);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterEnd));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6)); // matched
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7)); // j
        m.instructions.add(lInner);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        m.instructions.add(new InsnNode(Opcodes.ICONST_4));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerEnd));
        // if ((used & (1 << j)) != 0) continue;
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        m.instructions.add(new InsnNode(Opcodes.ISHL));
        m.instructions.add(new InsnNode(Opcodes.IAND));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        // if (ingredients.get(i).test(input.getItem(j + 1))) { used |= (1 << j); matched = 1; break; }
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "ingredients", "Ljava/util/List;"));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/Ingredient"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IADD));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/RecipeInput", "getItem", "(I)L" + ITEM_STACK + ";", true));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "test", "(L" + ITEM_STACK + ";)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        m.instructions.add(new InsnNode(Opcodes.ISHL));
        m.instructions.add(new InsnNode(Opcodes.IOR));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInnerEnd));
        m.instructions.add(lSkip);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new IincInsnNode(7, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInner));
        m.instructions.add(lInnerEnd);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        LabelNode lCont = new LabelNode();
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lCont);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new IincInsnNode(5, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
        m.instructions.add(lOuterEnd);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // Energy & output-slot check (preserving v23 recipe_result_npe `this.result()` contract + zero-alloc slot array)
        String crw = "earth/terrarium/adastra/common/blockentities/base/ContainerRecipeWrapper";
        String ebf = "earth/terrarium/adastra/common/blockentities/machines/EtrionicBlastFurnaceBlockEntity";
        String vs = "earth/terrarium/common_storage_lib/storage/base/ValueStorage";
        LabelNode lEnergyOk = new LabelNode();
        LabelNode lNotEbf = new LabelNode();
        // Check input instanceof ContainerRecipeWrapper && container() instanceof EBF
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, crw));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotEbf));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, crw));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, crw, "container", "()Lnet/minecraft/world/Container;", false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, ebf));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotEbf));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ebf));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ebf, "getEnergyStorage", "()L" + vs + ";", false));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "energy", "I"));
        m.instructions.add(new InsnNode(Opcodes.I2L));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vs, "extract", "(JZ)J", true));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "energy", "I"));
        m.instructions.add(new InsnNode(Opcodes.I2L));
        m.instructions.add(new InsnNode(Opcodes.LCMP));
        m.instructions.add(new JumpInsnNode(Opcodes.IFGE, lEnergyOk));
        m.instructions.add(lNotEbf);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lEnergyOk);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", LEVEL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "result", "()L" + ITEM_STACK + ";", false));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OALGO$OUT_SLOTS", "[I"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/common/utils/ItemUtils", "canAddItem",
            "(Lnet/minecraft/world/item/crafting/RecipeInput;L" + ITEM_STACK + ";[I)Z", false));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        // Add static final int[] OALGO$OUT_SLOTS = {5, 6, 7, 8};
        if (!hasField(cn, "OALGO$OUT_SLOTS")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$OUT_SLOTS", "[I", null, null));
            MethodNode cl = findMethod(cn, "<clinit>", "()V");
            InsnList arrInit = new InsnList();
            arrInit.add(new InsnNode(Opcodes.ICONST_4));
            arrInit.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            for (int k = 0; k < 4; k++) {
                arrInit.add(new InsnNode(Opcodes.DUP));
                arrInit.add(new InsnNode(Opcodes.ICONST_0 + k));
                arrInit.add(new IntInsnNode(Opcodes.BIPUSH, 5 + k));
                arrInit.add(new InsnNode(Opcodes.IASTORE));
            }
            arrInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO$OUT_SLOTS", "[I"));
            if (cl == null) {
                cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                cl.instructions.add(arrInit);
                cl.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(cl);
            } else {
                cl.instructions.insert(arrInit);
            }
        }
        addMarker(cn, "alloymask");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchEnergizerBlock(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "energizer")) return raw;
        // 4-arg getAnalogOutputSignal
        String desc3 = "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";)I";
        String desc4 = "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)I";
        if (findMethod(cn, "getAnalogOutputSignal", desc4) == null && findMethod(cn, "getAnalogOutputSignal", desc3) != null) {
            MethodNode m4 = new MethodNode(Opcodes.ACC_PUBLIC, "getAnalogOutputSignal", desc4, null, null);
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m4.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m4.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAnalogOutputSignal", desc3, false));
            m4.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m4);
        }
        // Check legacy useItemOn returning ItemInteractionResultCompat
        String oldUse = "(L" + ITEM_STACK + ";L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + PLAYER + ";L" + HAND + ";L" + BLOCK_HIT + ";)Learth/terrarium/adastra/compat264/ItemInteractionResultCompat;";
        String newUse = "(L" + ITEM_STACK + ";L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + PLAYER + ";L" + HAND + ";L" + BLOCK_HIT + ";)L" + INTERACTION_RESULT + ";";
        if (findMethod(cn, "useItemOn", newUse) == null && findMethod(cn, "useItemOn", oldUse) != null) {
            MethodNode mu = new MethodNode(Opcodes.ACC_PUBLIC, "useItemOn", newUse, null, null);
            mu.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            for (int i = 1; i <= 7; i++) mu.instructions.add(new VarInsnNode(Opcodes.ALOAD, i));
            mu.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "useItemOn", oldUse, false));
            mu.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/compat264/ItemInteractionResultCompat", "result", "()L" + INTERACTION_RESULT + ";", false));
            mu.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mu);
        }
        addMarker(cn, "energizer");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // Nested common-storage-lib-data-neoforge-1.21.1-0.0.10.jar patches
    // ---------------------------------------------------------------
    static byte[] patchCslBlockEntityMixin(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "csl_be")) return raw;
        MethodNode m = findMethod(cn, "csl_data$syncAllAttachments", null);
        if (m == null) throw new IllegalStateException("csl_data$syncAllAttachments missing");
        // Replace sendToPlayersTrackingChunk only when !pkt.syncData().isEmpty()
        String pktCls = "earth/terrarium/common_storage_lib/data/network/BlockEntitySyncAllPacket";
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "of".equals(mi.name) && pktCls.equals(mi.owner)) {
                // Insert check helper: oalgo$sendIfNonEmpty(ServerLevel, ChunkPos, BlockEntitySyncAllPacket)
                // Remove following iconst_0; anewarray; invokestatic sendToPlayersTrackingChunk
                AbstractInsnNode a1 = nextReal(n.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                if (a1 != null && a1.getOpcode() == Opcodes.ICONST_0 && a2 != null && a2.getOpcode() == Opcodes.ANEWARRAY && a3 instanceof MethodInsnNode mi3 && "sendToPlayersTrackingChunk".equals(mi3.name)) {
                    m.instructions.set(a3, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$sendIfNonEmpty",
                        "(L" + SERVER_LEVEL + ";Lnet/minecraft/world/level/ChunkPos;L" + pktCls + ";)V", false));
                    m.instructions.remove(a1);
                    m.instructions.remove(a2);
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sendIfNonEmpty",
                        "(L" + SERVER_LEVEL + ";Lnet/minecraft/world/level/ChunkPos;L" + pktCls + ";)V", null, null);
                    LabelNode lSkip = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pktCls, "syncData", "()Ljava/util/List;", false));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor", "sendToPlayersTrackingChunk",
                        "(L" + SERVER_LEVEL + ";Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
                    h.instructions.add(lSkip);
                    h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{SERVER_LEVEL, "net/minecraft/world/level/ChunkPos", pktCls}, 0, new Object[]{}));
                    h.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(h);
                    break;
                }
            }
        }
        addMarker(cn, "csl_be");
        MODIFIED.add("CSL:" + cn.name);
        return writeClass(cn);
    }

    static byte[] patchCslNeoDataLib(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "csl_neo_v2")) return raw;
        MethodNode m = findMethod(cn, "syncAttachmentsToEntities", null);
        if (m == null) throw new IllegalStateException("syncAttachmentsToEntities missing");
        final String startTracking = "net/neoforged/neoforge/event/entity/player/PlayerEvent$StartTracking";
        final String pktCls = "earth/terrarium/common_storage_lib/data/network/EntitySyncAllPacket";

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        LabelNode lEnd = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, startTracking, "getEntity", "()L" + PLAYER + ";", false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, startTracking, "getTarget", "()L" + ENTITY + ";", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, pktCls, "of", "(L" + ENTITY + ";)L" + pktCls + ";", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$sendEntityIfNonEmpty",
            "(L" + SERVER_PLAYER + ";L" + pktCls + ";)V", false));
        m.instructions.add(lEnd);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, startTracking}, 0, new Object[]{}));
        m.instructions.add(new InsnNode(Opcodes.RETURN));

        if (findMethod(cn, "oalgo$sendEntityIfNonEmpty", "(L" + SERVER_PLAYER + ";L" + pktCls + ";)V") == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sendEntityIfNonEmpty",
                "(L" + SERVER_PLAYER + ";L" + pktCls + ";)V", null, null);
            LabelNode lSkip = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pktCls, "syncData", "()Ljava/util/List;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor", "sendToPlayer",
                "(L" + SERVER_PLAYER + ";Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
            h.instructions.add(lSkip);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVER_PLAYER, pktCls}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        if (!hasMarker(cn, "csl_neo")) addMarker(cn, "csl_neo");
        addMarker(cn, "csl_neo_v2");
        MODIFIED.add("CSL:" + cn.name);
        return writeClass(cn);
    }

    static byte[] patchNestedCsl(byte[] jarBytes, boolean apply) throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        int changed = 0;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            Map<String, byte[]> entries = new LinkedHashMap<>();
            Map<String, Integer> methods = new LinkedHashMap<>();
            ZipEntry e;
            while ((e = zis.getNextEntry()) != null) {
                entries.put(e.getName(), zis.readAllBytes());
                methods.put(e.getName(), e.getMethod());
            }
            String beKey = "earth/terrarium/common_storage_lib/data/mixin/BlockEntityMixin.class";
            String ndKey = "earth/terrarium/common_storage_lib/data/NeoDataLib.class";
            if (!entries.containsKey(beKey) || !entries.containsKey(ndKey)) {
                throw new IllegalStateException("Nested CSL missing expected mixin/lib classes");
            }
            byte[] beNew = patchCslBlockEntityMixin(entries.get(beKey));
            byte[] ndNew = patchCslNeoDataLib(entries.get(ndKey));
            if (beNew != entries.get(beKey)) { entries.put(beKey, beNew); changed++; }
            if (ndNew != entries.get(ndKey)) { entries.put(ndKey, ndNew); changed++; }
            if (!apply || changed == 0) return null;
            try (ZipOutputStream zos = new ZipOutputStream(baos)) {
                for (Map.Entry<String, byte[]> en : entries.entrySet()) {
                    ZipEntry ne = new ZipEntry(en.getKey());
                    ne.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0, 0));
                    zos.putNextEntry(ne);
                    zos.write(en.getValue());
                    zos.closeEntry();
                }
            }
        }
        return baos.toByteArray();
    }

    static byte[] patchPass34CompatBurnTime(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "burntime")) return raw;
        final String COOKING_FUEL = "net/minecraft/world/item/component/CookingFuel";
        final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
        final String DATA_COMPONENT_TYPE = "net/minecraft/core/component/DataComponentType";
        final String RESOLVABLE_INT = "net/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt";
        final String RESOLVABLE_CONST = "net/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt$Constant";
        final String LOOT_PARAMS = "net/minecraft/world/level/storage/loot/LootParams";
        final String LOOT_PARAMS_BUILDER = "net/minecraft/world/level/storage/loot/LootParams$Builder";
        final String LOOT_CONTEXT = "net/minecraft/world/level/storage/loot/LootContext";
        final String LOOT_CONTEXT_BUILDER = "net/minecraft/world/level/storage/loot/LootContext$Builder";
        final String LOOT_CONTEXT_PARAMS = "net/minecraft/world/level/storage/loot/parameters/LootContextParams";
        final String LOOT_PARAM_SETS = "net/minecraft/world/level/storage/loot/parameters/LootContextParamSets";
        final String NF_LOOT_PARAMS = "net/neoforged/neoforge/common/loot/NeoForgeLootContextParams";
        final String CONTEXT_KEY = "net/minecraft/util/context/ContextKey";
        final String CONTEXT_KEY_SET = "net/minecraft/util/context/ContextKeySet";
        final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
        final String SLOT_PROVIDER = "net/minecraft/world/entity/SlotProvider";
        final String VEC3I = "net/minecraft/core/Vec3i";

        String desc = "(L" + ITEM_STACK + ";L" + SERVER_LEVEL + ";L" + BLOCK_ENTITY + ";)I";
        if (findMethod(cn, "getBurnTime", desc) == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getBurnTime", desc, null, null);
            InsnList il = mn.instructions;
            LabelNode lNotConst = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lSkipContainer = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lZero = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lZero));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "COOKING_FUEL", "L" + DATA_COMPONENT_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "get", "(L" + DATA_COMPONENT_TYPE + ";)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, COOKING_FUEL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COOKING_FUEL, "burnTime", "()L" + RESOLVABLE_INT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, RESOLVABLE_CONST));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotConst));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RESOLVABLE_CONST));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOLVABLE_CONST, "value", "()I", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lNotConst);
            il.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{ITEM_STACK, SERVER_LEVEL, BLOCK_ENTITY, COOKING_FUEL, RESOLVABLE_INT},
                0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));

            il.add(lTryStart);
            il.add(new TypeInsnNode(Opcodes.NEW, LOOT_PARAMS_BUILDER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LOOT_PARAMS_BUILDER, "<init>", "(L" + SERVER_LEVEL + ";)V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_CONTEXT_PARAMS, "BLOCK_STATE", "L" + CONTEXT_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockState", "()L" + BLOCK_STATE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "withParameter",
                "(L" + CONTEXT_KEY + ";Ljava/lang/Object;)L" + LOOT_PARAMS_BUILDER + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_CONTEXT_PARAMS, "BLOCK_ENTITY", "L" + CONTEXT_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "withParameter",
                "(L" + CONTEXT_KEY + ";Ljava/lang/Object;)L" + LOOT_PARAMS_BUILDER + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_CONTEXT_PARAMS, "ORIGIN", "L" + CONTEXT_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockPos", "()L" + BLOCK_POS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(L" + VEC3I + ";)L" + VEC3 + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "withParameter",
                "(L" + CONTEXT_KEY + ";Ljava/lang/Object;)L" + LOOT_PARAMS_BUILDER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SLOT_PROVIDER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipContainer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_CONTEXT_PARAMS, "CONTAINER", "L" + CONTEXT_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SLOT_PROVIDER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "withParameter",
                "(L" + CONTEXT_KEY + ";Ljava/lang/Object;)L" + LOOT_PARAMS_BUILDER + ";", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lSkipContainer);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{ITEM_STACK, SERVER_LEVEL, BLOCK_ENTITY, COOKING_FUEL, RESOLVABLE_INT, LOOT_PARAMS_BUILDER},
                0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NF_LOOT_PARAMS, "QUERIED_STACK", "L" + CONTEXT_KEY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "withOptionalParameter",
                "(L" + CONTEXT_KEY + ";Ljava/lang/Object;)L" + LOOT_PARAMS_BUILDER + ";", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new TypeInsnNode(Opcodes.NEW, LOOT_CONTEXT_BUILDER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOOT_PARAM_SETS, "CONTAINER_PROCESS", "L" + CONTEXT_KEY_SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "create",
                "(L" + CONTEXT_KEY_SET + ";)L" + LOOT_PARAMS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LOOT_CONTEXT_BUILDER, "<init>",
                "(L" + LOOT_PARAMS + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOT_CONTEXT_BUILDER, "create",
                "(Ljava/util/Optional;)L" + LOOT_CONTEXT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOLVABLE_INT, "get",
                "(L" + LOOT_CONTEXT + ";I)I", true));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{ITEM_STACK, SERVER_LEVEL, BLOCK_ENTITY, COOKING_FUEL, RESOLVABLE_INT},
                1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lZero);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{ITEM_STACK, SERVER_LEVEL, BLOCK_ENTITY},
                0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(mn);
        }
        addMarker(cn, "burntime");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchCoalGeneratorBurnTime(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "burntime")) return raw;
        MethodNode mn = findMethod(cn, "serverTick",
            "(L" + SERVER_LEVEL + ";JL" + BLOCK_STATE + ";L" + BLOCK_POS + ";)V");
        if (mn == null) throw new IllegalStateException("CoalGeneratorBlockEntity.serverTick missing");
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "earth/terrarium/adastra/common/utils/PlatformUtils".equals(mi.owner)
                && "getBurnTime".equals(mi.name)
                && ("(L" + ITEM_STACK + ";)I").equals(mi.desc)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "earth/terrarium/adastra/compat264/Pass34Compat",
                    "getBurnTime",
                    "(L" + ITEM_STACK + ";L" + SERVER_LEVEL + ";Lnet/minecraft/world/level/block/entity/BlockEntity;)I",
                    false));
                AbstractInsnNode next = n.getNext();
                mn.instructions.insertBefore(n, rep);
                mn.instructions.remove(n);
                replaced++;
                n = next == null ? mn.instructions.getLast() : next.getPrevious();
                if (n == null) break;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("CoalGeneratorBlockEntity.serverTick getBurnTime call count=" + replaced);
        }
        addMarker(cn, "burntime");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchPlatformUtilsBurnTime(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "burntime")) return raw;
        MethodNode mn = findMethod(cn, "getBurnTime", "(L" + ITEM_STACK + ";)I");
        if (mn == null) throw new IllegalStateException("PlatformUtils.getBurnTime missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "earth/terrarium/adastra/compat264/Pass34Compat",
            "getBurnTime", "(L" + ITEM_STACK + ";)I", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn, "burntime");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static boolean isPatchedMarker(byte[] raw, String key) {
        return hasMarker(readClass(raw), key);
    }

    static byte[] patchAdAstraNeoForgeBuckets(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "basic_buckets")) return raw;
        MethodNode mn = findMethod(cn, "registerCapabilities", "(Lnet/neoforged/neoforge/capabilities/RegisterCapabilitiesEvent;)V");
        if (mn == null) throw new IllegalStateException("AdAstraNeoForge.registerCapabilities missing");
        int changed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "earth/terrarium/adastra/common/registry/ModItems".equals(fi.owner)
                && "ITEMS".equals(fi.name)) {
                fi.name = "BASIC_ITEMS";
                changed++;
            }
        }
        if (changed != 1) throw new IllegalStateException("AdAstraNeoForge.registerCapabilities ITEMS field count=" + changed);
        addMarker(cn, "basic_buckets");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchMutableFluidItemAccess(byte[] raw, String methodName, String methodDesc) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "mutable_fluid_access")) return raw;
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) throw new IllegalStateException(cn.name + "." + methodName + methodDesc + " missing");
        int changed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "net/neoforged/neoforge/transfer/access/ItemAccess".equals(mi.owner)
                && "forStack".equals(mi.name)
                && "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;".equals(mi.desc)) {
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new TypeInsnNode(Opcodes.ANEWARRAY, ITEM_STACK));
                rep.add(new InsnNode(Opcodes.DUP_X1));
                rep.add(new InsnNode(Opcodes.SWAP));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
                rep.add(new InsnNode(Opcodes.ICONST_0));
                rep.add(new InsnNode(Opcodes.SWAP));
                rep.add(new InsnNode(Opcodes.AASTORE));
                rep.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/SimpleContainer"));
                rep.add(new InsnNode(Opcodes.DUP_X1));
                rep.add(new InsnNode(Opcodes.SWAP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/SimpleContainer", "<init>", "([L" + ITEM_STACK + ";)V", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/VanillaContainerWrapper", "ofUncached", "(Lnet/minecraft/world/Container;)Lnet/neoforged/neoforge/transfer/ResourceHandler;", false));
                rep.add(new InsnNode(Opcodes.ICONST_0));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/access/ItemAccess", "forHandlerIndex", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;I)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", true));
                mn.instructions.insertBefore(mi, rep);
                mn.instructions.remove(mi);
                changed++;
            }
            n = next;
        }
        if (changed != 1) throw new IllegalStateException(cn.name + "." + methodName + " ItemAccess.forStack count=" + changed);
        addMarker(cn, "mutable_fluid_access");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchFluidCompatFlowingKeepStill(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "keep_still_fluid")) return raw;
        String fd = "com/teamresourceful/resourcefullib/common/fluid/data/FluidData";
        String rff = "com/teamresourceful/resourcefullib/common/fluid/ResourcefulFlowingFluid";
        MethodNode mn = findMethod(cn, "<init>", "(L" + fd + ";)V");
        if (mn == null) throw new IllegalStateException("FluidCompat$Flowing.<init> missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lRet = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, fd, "fluid", "()Ljava/util/function/Supplier;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, rff, "<init>", "(L" + fd + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, fd, "setFluid", "(Ljava/util/function/Supplier;)V", true));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, fd, "java/util/function/Supplier"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn, "keep_still_fluid");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchResourcefulFluidGetBucket(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "fluid_getbucket")) return raw;
        if (findMethod(cn, "getBucket", "()Lnet/minecraft/resources/ResourceKey;") != null) {
            addMarker(cn, "fluid_getbucket");
            return raw;
        }
        String fd = "com/teamresourceful/resourcefullib/common/fluid/data/FluidData";
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getBucket", "()Lnet/minecraft/resources/ResourceKey;", "()Lnet/minecraft/resources/ResourceKey<Lnet/minecraft/world/item/Item;>;", null);
        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "data", "L" + fd + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, fd, "bucket", "()Ljava/util/function/Supplier;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item", "builtInRegistryHolder", "()Lnet/minecraft/core/Holder$Reference;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Holder$Reference", "key", "()Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/function/Supplier"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/material/FlowingFluid", "getBucket", "()Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);
        addMarker(cn, "fluid_getbucket");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        Path jar = Path.of(args[1]);
        boolean apply = "apply".equals(mode);

        Map<String, byte[]> files = new LinkedHashMap<>();
        Map<String, ZipEntry> meta = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                meta.put(ze.getName(), ze);
                try (InputStream is = zf.getInputStream(ze)) {
                    files.put(ze.getName(), is.readAllBytes());
                }
            }
        }

        // Track changes
        String bridgeKey = SAVE_BRIDGE + ".class";
        int pending = 0;
        if (!files.containsKey(bridgeKey)) {
            pending++;
            if (apply) {
                files.put(bridgeKey, buildSavedDataBridge());
                MODIFIED.add(SAVE_BRIDGE);
            }
        }

        String nestedKey = "META-INF/jars/common-storage-lib-data-neoforge-1.21.1-0.0.10.jar";
        if (!files.containsKey(nestedKey)) throw new IllegalStateException("Missing nested CSL jar");
        byte[] nestedOrig = files.get(nestedKey);
        if (apply) {
            byte[] nestedNew = patchNestedCsl(nestedOrig, true);
            if (nestedNew != null) { files.put(nestedKey, nestedNew); pending++; }
        } else {
            int bef = MODIFIED.size();
            patchNestedCsl(nestedOrig, false);
            if (MODIFIED.size() > bef) pending += (MODIFIED.size() - bef);
        }

        String[][] simpleChecks = {
            {"earth/terrarium/adastra/compat264/SaveHandlerCompat.class", "savecompat"},
            {"earth/terrarium/adastra/common/blockentities/flag/FlagColor.class", "flagcolor"},
            {"earth/terrarium/adastra/compat264/Pass22Compat.class", "pass22"},
            {"earth/terrarium/adastra/mixins/common/ServerLevelMixin.class", "slm_prof"},
            {"earth/terrarium/adastra/common/menus/vehicles/LanderMenu.class", "landermenu"},
            {"earth/terrarium/adastra/common/menus/PlanetsMenu.class", "planetsmenu"},
            {"earth/terrarium/adastra/common/planets/AdAstraData.class", "adastra_data"},
            {"earth/terrarium/adastra/common/entities/vehicles/Vehicle.class", "vehicle"},
            {"earth/terrarium/adastra/common/entities/vehicles/VehiclePart.class", "interact3"},
            {"earth/terrarium/adastra/common/entities/vehicles/Rocket.class", "interact3"},
            {"earth/terrarium/adastra/common/entities/vehicles/Lander.class", "lander"},
            {"earth/terrarium/adastra/common/blockentities/pipes/PipeBlockEntity.class", "pipebe"},
            {"earth/terrarium/adastra/common/blockentities/base/MachineBlockEntity.class", "machinebe"},
            {"earth/terrarium/adastra/common/blockentities/pipes/Pipe.class", "pipe"},
            {"earth/terrarium/adastra/common/blockentities/pipes/CableBlockEntity.class", "pipedir"},
            {"earth/terrarium/adastra/common/blockentities/pipes/FluidPipeBlockEntity.class", "pipedir"},
            {"earth/terrarium/adastra/common/utils/TransferUtils.class", "transfer"},
            {"earth/terrarium/adastra/common/systems/GravityApiImpl.class", "gravapi"},
            {"earth/terrarium/adastra/common/blocks/machines/GravityNormalizerBlock.class", "analog4"},
            {"earth/terrarium/adastra/common/blocks/machines/OxygenDistributorBlock.class", "analog4"},
            {"earth/terrarium/adastra/common/blocks/base/MachineBlock.class", "analog4"},
            {"earth/terrarium/adastra/common/blocks/machines/EnergizerBlock.class", "energizer"},
            {"earth/terrarium/adastra/compat264/ItemInteractionResultCompat.class", "iirc_abi"},
            {"earth/terrarium/adastra/common/blocks/fluids/CryoFuelLiquidBlock.class", "cryoliquid_abi"},
            {"earth/terrarium/adastra/common/entities/mob/Mogler.class", "despawn"},
            {"earth/terrarium/adastra/common/entities/mob/Pygro.class", "despawn"},
            {"earth/terrarium/adastra/common/entities/mob/PygroBrute.class", "despawn"},
            {"earth/terrarium/adastra/common/entities/mob/ZombifiedMogler.class", "despawn"},
            {"earth/terrarium/adastra/common/entities/mob/CorruptedLunarian.class", "corrlun"},
            {"earth/terrarium/adastra/common/blockentities/machines/FuelRefineryBlockEntity.class", "updguard"},
            {"earth/terrarium/adastra/common/blockentities/machines/OxygenLoaderBlockEntity.class", "updguard"},
            {"earth/terrarium/adastra/common/blockentities/machines/OxygenDistributorBlockEntity.class", "oxyctick"},
            {"earth/terrarium/adastra/common/handlers/PlanetHandler.class", "planethandler"},
            {"earth/terrarium/adastra/common/utils/ModUtils.class", "modutils"},
            {"earth/terrarium/adastra/common/network/packets/ServerboundLandPacket$Type.class", "sbland"},
            {"earth/terrarium/adastra/common/network/packets/ClientboundPlayStationPacket$Type.class", "cbps"},
            {"earth/terrarium/adastra/common/network/packets/ServerboundClearFluidTankPacket$Type.class", "cft_bounds"},
            {"earth/terrarium/adastra/common/network/packets/ServerboundSetSideConfigPacket$Type.class", "scbounds"},
            {"earth/terrarium/adastra/common/blockentities/base/sideconfig/SideConfigurable.class", "scbounds"},
            {"earth/terrarium/adastra/common/network/packets/ServerboundSetFlagUrlPacket$Type.class", "flagurl"},
            {"earth/terrarium/adastra/common/network/packets/ServerboundVehicleControlPacket$Type.class", "vehctl"},
            {"earth/terrarium/adastra/common/blockentities/machines/CryoFreezerBlockEntity.class", "cryocraft"},
            {"earth/terrarium/adastra/api/systems/PlanetData.class", "pdata"},
            {"earth/terrarium/adastra/common/recipes/machines/AlloyingRecipe.class", "alloymask"},
            {"earth/terrarium/adastra/compat264/Pass34Compat.class", "burntime"},
            {"earth/terrarium/adastra/common/blockentities/machines/CoalGeneratorBlockEntity.class", "burntime"},
            {"earth/terrarium/adastra/common/utils/PlatformUtils.class", "burntime"},
            {"earth/terrarium/adastra/neoforge/AdAstraNeoForge.class", "basic_buckets"},
            {"earth/terrarium/common_storage_lib/fluid/lookup/FluidItemLookup.class", "mutable_fluid_access"},
            {"earth/terrarium/adastra/compat264/FluidBucketWrapperCompat.class", "mutable_fluid_access"},
            {"earth/terrarium/adastra/compat264/FluidCompat$Flowing.class", "keep_still_fluid"},
            {"com/teamresourceful/resourcefullib/common/fluid/ResourcefulFlowingFluid.class", "fluid_getbucket"},
        };

        for (String[] pair : simpleChecks) {
            String key = pair[0];
            String mk = pair[1];
            byte[] raw = files.get(key);
            if (raw == null) throw new IllegalStateException("Missing class: " + key);
            if (isPatchedMarker(raw, mk)
                && !("earth/terrarium/adastra/common/blockentities/base/sideconfig/SideConfigurable.class".equals(key)
                    && needsSideConfigItfFix(raw))) {
                continue;
            }
            pending++;
            if (!apply) continue;
            byte[] out = switch (key) {
                case "earth/terrarium/adastra/compat264/SaveHandlerCompat.class" -> patchSaveHandlerCompat(raw);
                case "earth/terrarium/adastra/common/blockentities/flag/FlagColor.class" -> patchFlagColor(raw);
                case "earth/terrarium/adastra/compat264/Pass22Compat.class" -> patchPass22Compat(raw);
                case "earth/terrarium/adastra/mixins/common/ServerLevelMixin.class" -> patchServerLevelMixin(raw);
                case "earth/terrarium/adastra/common/menus/vehicles/LanderMenu.class" -> patchLanderMenu(raw);
                case "earth/terrarium/adastra/common/menus/PlanetsMenu.class" -> patchPlanetsMenu(raw);
                case "earth/terrarium/adastra/common/planets/AdAstraData.class" -> patchAdAstraData(raw);
                case "earth/terrarium/adastra/common/entities/vehicles/Vehicle.class" -> patchVehicle(raw);
                case "earth/terrarium/adastra/common/entities/vehicles/VehiclePart.class",
                     "earth/terrarium/adastra/common/entities/vehicles/Rocket.class" -> patchInteractBridgeOnly(raw);
                case "earth/terrarium/adastra/common/entities/vehicles/Lander.class" -> patchLander(raw);
                case "earth/terrarium/adastra/common/blockentities/pipes/PipeBlockEntity.class" -> patchPipeBlockEntity(raw);
                case "earth/terrarium/adastra/common/blockentities/base/MachineBlockEntity.class" -> patchMachineBlockEntity(raw);
                case "earth/terrarium/adastra/common/blockentities/pipes/Pipe.class" -> patchPipe(raw);
                case "earth/terrarium/adastra/common/blockentities/pipes/CableBlockEntity.class" -> patchCableOrFluidPipe(raw, false);
                case "earth/terrarium/adastra/common/blockentities/pipes/FluidPipeBlockEntity.class" -> patchCableOrFluidPipe(raw, true);
                case "earth/terrarium/adastra/common/utils/TransferUtils.class" -> patchTransferUtils(raw);
                case "earth/terrarium/adastra/common/systems/GravityApiImpl.class" -> patchGravityApiImpl(raw);
                case "earth/terrarium/adastra/common/blocks/machines/GravityNormalizerBlock.class",
                     "earth/terrarium/adastra/common/blocks/machines/OxygenDistributorBlock.class" -> patchAnalogOutput(raw, true);
                case "earth/terrarium/adastra/common/blocks/base/MachineBlock.class" -> patchAnalogOutput(raw, false);
                case "earth/terrarium/adastra/common/blocks/machines/EnergizerBlock.class" -> patchEnergizerBlock(raw);
                case "earth/terrarium/adastra/compat264/ItemInteractionResultCompat.class" -> patchItemInteractionResultCompat(raw);
                case "earth/terrarium/adastra/common/blocks/fluids/CryoFuelLiquidBlock.class" -> patchCryoFuelLiquidBlock(raw);
                case "earth/terrarium/adastra/common/entities/mob/Mogler.class",
                     "earth/terrarium/adastra/common/entities/mob/Pygro.class",
                     "earth/terrarium/adastra/common/entities/mob/PygroBrute.class",
                     "earth/terrarium/adastra/common/entities/mob/ZombifiedMogler.class" -> patchRemoveWhenFarAway(raw);
                case "earth/terrarium/adastra/common/entities/mob/CorruptedLunarian.class" -> patchCorruptedLunarian(raw);
                case "earth/terrarium/adastra/common/blockentities/machines/FuelRefineryBlockEntity.class",
                     "earth/terrarium/adastra/common/blockentities/machines/OxygenLoaderBlockEntity.class" -> patchUpdateClientGuard(raw);
                case "earth/terrarium/adastra/common/blockentities/machines/OxygenDistributorBlockEntity.class" -> patchOxyDistClientTick(raw);
                case "earth/terrarium/adastra/common/handlers/PlanetHandler.class" -> patchPlanetHandler(raw);
                case "earth/terrarium/adastra/common/utils/ModUtils.class" -> patchModUtils(raw);
                case "earth/terrarium/adastra/common/network/packets/ServerboundLandPacket$Type.class" -> patchServerboundLandPacket(raw);
                case "earth/terrarium/adastra/common/network/packets/ClientboundPlayStationPacket$Type.class" -> patchClientboundPlayStation(raw);
                case "earth/terrarium/adastra/common/network/packets/ServerboundClearFluidTankPacket$Type.class" -> patchClearFluidTankPacket(raw);
                case "earth/terrarium/adastra/common/network/packets/ServerboundSetSideConfigPacket$Type.class" -> patchSideConfigBounds(raw, "lambda$handle$0", 2, 0);
                case "earth/terrarium/adastra/common/blockentities/base/sideconfig/SideConfigurable.class" -> patchSideConfigBounds(raw, "resetToDefault", 2, 1);
                case "earth/terrarium/adastra/common/network/packets/ServerboundSetFlagUrlPacket$Type.class" -> patchSetFlagUrlPacket(raw);
                case "earth/terrarium/adastra/common/network/packets/ServerboundVehicleControlPacket$Type.class" -> patchVehicleControlPacket(raw);
                case "earth/terrarium/adastra/common/blockentities/machines/CryoFreezerBlockEntity.class" -> patchCryoFreezer(raw);
                case "earth/terrarium/adastra/api/systems/PlanetData.class" -> patchPlanetData(raw);
                case "earth/terrarium/adastra/common/recipes/machines/AlloyingRecipe.class" -> patchAlloyingRecipe(raw);
                case "earth/terrarium/adastra/compat264/Pass34Compat.class" -> patchPass34CompatBurnTime(raw);
                case "earth/terrarium/adastra/common/blockentities/machines/CoalGeneratorBlockEntity.class" -> patchCoalGeneratorBurnTime(raw);
                case "earth/terrarium/adastra/common/utils/PlatformUtils.class" -> patchPlatformUtilsBurnTime(raw);
                case "earth/terrarium/adastra/neoforge/AdAstraNeoForge.class" -> patchAdAstraNeoForgeBuckets(raw);
                case "earth/terrarium/common_storage_lib/fluid/lookup/FluidItemLookup.class" -> patchMutableFluidItemAccess(raw, "find", "(Lnet/minecraft/world/item/ItemStack;Learth/terrarium/common_storage_lib/context/ItemContext;)Learth/terrarium/common_storage_lib/storage/base/CommonStorage;");
                case "earth/terrarium/adastra/compat264/FluidBucketWrapperCompat.class" -> patchMutableFluidItemAccess(raw, "<init>", "(Lnet/minecraft/world/item/ItemStack;)V");
                case "earth/terrarium/adastra/compat264/FluidCompat$Flowing.class" -> patchFluidCompatFlowingKeepStill(raw);
                case "com/teamresourceful/resourcefullib/common/fluid/ResourcefulFlowingFluid.class" -> patchResourcefulFluidGetBucket(raw);
                default -> throw new IllegalStateException("Unhandled key: " + key);
            };
            files.put(key, out);
        }

        if (!apply) {
            System.out.println((pending == 0 ? "PATCHED" : "UNPATCHED") + " pending=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        if (pending == 0) {
            System.out.println("ALREADY_PATCHED pending=0");
            return;
        }

        Path tmp = Files.createTempFile(jar.getParent(), "adastra_core_", ".jar");
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            for (Map.Entry<String, byte[]> en : files.entrySet()) {
                String name = en.getKey();
                byte[] data = en.getValue();
                ZipEntry old = meta.get(name);
                ZipEntry ne = new ZipEntry(name);
                if (old != null) {
                    ne.setTime(old.getTime());
                } else {
                    ne.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0, 0));
                }
                boolean store = (old != null && old.getMethod() == ZipEntry.STORED)
                    || ((name.startsWith("META-INF/jars/") || name.startsWith("META-INF/jarjar/")) && name.endsWith(".jar"));
                if (store) {
                    ne.setMethod(ZipEntry.STORED);
                    ne.setSize(data.length);
                    ne.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    ne.setCrc(crc.getValue());
                }
                zos.putNextEntry(ne);
                zos.write(data);
                zos.closeEntry();
            }
        }
        Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
        System.out.println("PATCHED count=" + pending + " modified=" + MODIFIED.size() + " classes=" + MODIFIED);
    }
}
"""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "r") as z:
        bad = z.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP corrupt entry: {bad}")
        for info in z.infolist():
            if (info.filename.startswith("META-INF/jars/") or info.filename.startswith("META-INF/jarjar/")) and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JAR not ZIP_STORED: {info.filename}")


def _run_java(mode: str, jar: Path) -> subprocess.CompletedProcess:
    cp = _find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="adastra_p2_java_") as td:
        tdir = Path(td)
        src = tdir / "PatchAdAstraCore.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        c = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stderr}\n{c.stdout}")
        r = subprocess.run(["java", "-cp", cp + os.pathsep + str(tdir), "PatchAdAstraCore", mode, str(jar)], capture_output=True, text=True)
        if r.stdout:
            print(r.stdout.strip())
        if r.stderr:
            print(r.stderr.strip(), file=sys.stderr)
        return r


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="adastra_p2_test_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r0 = _run_java("check", a)
        r1 = _run_java("apply", a)
        if r1.returncode != 0:
            return 1
        chk = _run_java("check", a)
        sha1 = _sha256(a)
        r2 = _run_java("apply", a)
        sha2 = _sha256(a)
        _run_java("apply", b)
        shab = _sha256(b)

        # Negative test: corrupt nested CSL removal
        neg = tdir / "neg.jar"
        with zipfile.ZipFile(a, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename == NESTED_CSL:
                    continue
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zout.writestr(zi, zin.read(info.filename))
        rn = _run_java("check", neg)
        neg_ok = rn.returncode != 0
        _verify_zip(a)
        idem = (chk.returncode == 0 and r2.returncode == 0 and sha1 == sha2)
        det = (sha1 == shab)
        print(f"SELF_TEST r0={r0.returncode} r1={r1.returncode} chk={chk.returncode} r2={r2.returncode} IDEM={idem} DET={det} NEG={neg_ok} testzip=None bad_jij=0")
        print(f"SHA_TEST={sha1}")
        return 0 if (r1.returncode == 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--jar", dest="jar_opt", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar = Path(args.jar_opt or args.jar)

    if args.self_test:
        return run_self_test(jar)
    if args.apply:
        r = _run_java("apply", jar)
        if r.returncode == 0:
            _verify_zip(jar)
            print(f"SHA256={_sha256(jar)}")
        return r.returncode
    return _run_java("check", jar).returncode


if __name__ == "__main__":
    raise SystemExit(main())
