#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x JAR patcher for OalgoCraft 26.4
Wave 7 — 47-Dimension SavedData / Per-Tick Storm Optimization:

Addresses dedicated-server Spark + JFR hotspots S3, S8, S10 across 7 disjoint
mod suites (14 classes total, 0% overlap with Wave 4 Create-Suite patchers —
all Wave 7 Create-Suite items [ElectroEnergetics InfrastructureSavedData /
DevicesSavedData / SimulationTicker / SimulatorProfiler / MinecraftServerMixin
/ GameEvents, Catnip/Flywheel LevelAttached, CreateThreadedTrains, BoilerData]
were already covered in Wave 4 and are deliberately NOT touched here):

  1. farmingforblockheads  (Balm-Suite-26.4.jar — 3 classes, S3 96ms):
     - HydratedFarmlandData: exact-ServerLevel ConcurrentHashMap cache in get()
       with lazy LevelEvent.Unload + ServerStoppedEvent eviction, plus
       oalgo$isEmpty() (preserves dailyReset() patch_srv_bottlenecks anchor).
     - ShippingBinSalesData: exact-ServerLevel ConcurrentHashMap cache in get()
       with eviction, oalgo$isEmpty(), and early-return in prune() when empty.
     - FarmingForBlockheads.lambda$initialize$3: skip dailyReset() and prune()
       when empty (eliminates 94x/tick computeIfAbsent + 47x/tick clock lambda
       + 47x/tick removeIf predicate allocations across 47 dimensions).

  2. enderio               (EnderIO-Suite-26.4.jar — 2 classes, S3 76ms+):
     - CapacitorBankSavedData: exact-ServerLevel ConcurrentHashMap cache in
       get() with eviction (preserves isDirty/oalgo$hadData/oalgo$opt_b6/tick
       anchors from patch_srv_bottlenecks, patch_opt_tech_extra, and
       patch_swarm_v23_tech_audit_enderio).
     - ConduitNetworkSavedData: exact-ServerLevel ConcurrentHashMap cache in
       get() with eviction (preserves isDirty/tick/OalgoConduitTickOpt/
       getNetworks/onNetworkChunksChanged anchors).

  3. pneumaticcraft        (TechPower-Suite-26.4.jar — 1 class, S3 52ms):
     - HackTickTracker: exact-ServerLevel ConcurrentHashMap cache in
       getInstance() with eviction, plus isEmpty() guards on hackedBlocks and
       hackedEntities in tick() (eliminates 47x/tick computeIfAbsent +
       entrySet/lambda allocations; disjoint from TextureUtils,
       GlobalVariableManager, and XenoFluxCodexScreen).

  4. macabre               (Eldritch-Suite-26.4.jar — 3 classes, S3 48ms):
     - MacabreModVariables$WorldVariables: exact-ServerLevel ConcurrentHashMap
       cache in get() with eviction.
     - MacabreModVariables$MapVariables: 1-slot volatile WeakReference[]
       (MinecraftServer, MapVariables) cache in get() (zero strong retention).
     - MacabreModVariables.onWorldTick: gate WorldVariables sync on
       !level.players().isEmpty() and MapVariables sync on Level.OVERWORLD
       (1x/tick instead of 47x/tick).

  5. forgeendertech        (SharedLibs-Suite-26.4.jar — 2 classes, S10 732ms + 71 MiB):
     - GameWorld.isFullChunkFutureReady: replace ServerChunkCache.getChunkFuture()
       (which invokes mainThreadProcessor.managedBlock(future::isDone) and
       allocates 59.3 MiB of lambdas) with non-blocking getChunkNow(x, z) != null.
     - GameWorld$WorldData.onLevelTick: guard biomeWindMap.values().iterator()
       with !biomeWindMap.isEmpty() (eliminates 47x/tick ValueIterator allocs),
       and prune orphaned unloaded entries from pendingChunks after 200t when
       !serverLevel.hasChunk(x, z) (preserves patch_swarm_v23_sharedlibs_rework
       Map.isEmpty and findFirstSortedBiome anchors).

  6. aether                (Aether-Suite-26.4.jar — 2 classes, S10 344ms):
     - DimensionListener.onWorldTick: check AETHER_DIMENSION_TYPE once before
       dispatching tickTime() and checkEternalDayConfig() (skips 46/47 dims).
     - DimensionHooks.tickTime: skip when serverLevel.players().isEmpty()
       (eliminating 20x/s ServerClockManager.setTotalTicks -> 47-dim
       EnvironmentAttributeSystem.invalidateTickCache storm and packet spam),
       snap back to noon cleanly upon player return during Eternal Day (zero
       sun-spin drift, zero persistent paused-clock mutation), eliminate
       Optional.ifPresent lambda allocation, and skip setTotalTicks() when
       clock totalTicks already equals target.

  7. supplementaries       (Supplementaries-Suite-26.4.jar — 1 class, S8 144ms):
     - ClockBlockTile: add zero-alloc oalgo$getDefaultClockTime(Level) using
       ClockManager.getInstance().totalTicks() (eliminates per-tick lambda +
       Optional.map + Long boxing on client and server); add server fast-path
       in tick() skipping ClockBlock.canReadTime() on 19/20 ticks; guard
       playSound() in updateTargetTime() with !serverLevel.players().isEmpty()
       (preserves redstone power and HOUR blockstate updates).

Strictly enforces Java 25 + MC 26.4 invariants:
  - Pure OW2 ASM 9.x (no OALGO_GAME_LIBRARIES required at patch time)
  - ClassReader flags 0 (never EXPAND_FRAMES) + ClassWriter(cr, COMPUTE_MAXS)
  - Verified at patch time with CheckClassAdapter + BasicVerifier + dup scan
  - Preserves original ZIP entry order, timestamps, and ZIP_STORED JiJ entries
  - Strips META-INF/*.SF/.RSA/.DSA/.EC signatures; atomic replace + testzip()
  - Idempotent --check (0=applied, 1=pending, 2=error) and --apply

Usage:
  py -3 port/tools/patch_server_saveddata_tick_26_4.py --check <mods_dir_or_jar>
  py -3 port/tools/patch_server_saveddata_tick_26_4.py --apply <mods_dir_or_jar>
  py -3 port/tools/patch_server_saveddata_tick_26_4.py --mods <mods_dir> --check|--apply [--target <name>]
"""
from __future__ import annotations

import argparse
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
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_SPECS: dict[str, dict[str, object]] = {
    "farmingforblockheads": {
        "jar": "Balm-Suite-26.4.jar",
        "classes": (
            "net/blay09/mods/farmingforblockheads/HydratedFarmlandData.class",
            "net/blay09/mods/farmingforblockheads/ShippingBinSalesData.class",
            "net/blay09/mods/farmingforblockheads/FarmingForBlockheads.class",
        ),
    },
    "enderio": {
        "jar": "EnderIO-Suite-26.4.jar",
        "classes": (
            "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class",
            "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class",
        ),
    },
    "pneumaticcraft": {
        "jar": "TechPower-Suite-26.4.jar",
        "classes": (
            "me/desht/pneumaticcraft/common/hacking/HackTickTracker.class",
        ),
    },
    "macabre": {
        "jar": "Eldritch-Suite-26.4.jar",
        "classes": (
            "com/curseforge/macabre/network/MacabreModVariables$WorldVariables.class",
            "com/curseforge/macabre/network/MacabreModVariables$MapVariables.class",
            "com/curseforge/macabre/network/MacabreModVariables.class",
        ),
    },
    "forgeendertech": {
        "jar": "SharedLibs-Suite-26.4.jar",
        "classes": (
            "com/endertech/minecraft/forge/world/GameWorld.class",
            "com/endertech/minecraft/forge/world/GameWorld$WorldData.class",
        ),
    },
    "aether": {
        "jar": "Aether-Suite-26.4.jar",
        "classes": (
            "com/aetherteam/aether/event/listeners/DimensionListener.class",
            "com/aetherteam/aether/event/hooks/DimensionHooks.class",
        ),
    },
    "supplementaries": {
        "jar": "Supplementaries-Suite-26.4.jar",
        "classes": (
            "net/mehvahdjukaar/supplementaries/common/block/tiles/ClockBlockTile.class",
        ),
    },
}

TARGET_ORDER: tuple[str, ...] = (
    "farmingforblockheads",
    "enderio",
    "pneumaticcraft",
    "macabre",
    "forgeendertech",
    "aether",
    "supplementaries",
)

JAR_TO_TARGET: dict[str, str] = {
    str(spec["jar"]): name for name, spec in TARGET_SPECS.items()
}

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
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
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchServerSavedDataTick implements Opcodes {
    private static final String SL = "net/minecraft/server/level/ServerLevel";
    private static final String LVL = "net/minecraft/world/level/Level";
    private static final String LVL_ACC = "net/minecraft/world/level/LevelAccessor";
    private static final String SL_ACC = "net/minecraft/world/level/ServerLevelAccessor";
    private static final String MCS = "net/minecraft/server/MinecraftServer";
    private static final String SDS = "net/minecraft/world/level/storage/SavedDataStorage";
    private static final String SDT = "net/minecraft/world/level/saveddata/SavedDataType";
    private static final String SD = "net/minecraft/world/level/saveddata/SavedData";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String ATOMIC_BOOL = "java/util/concurrent/atomic/AtomicBoolean";
    private static final String WEAK_REF = "java/lang/ref/WeakReference";
    private static final String NEOFORGE = "net/neoforged/neoforge/common/NeoForge";
    private static final String EV_BUS = "net/neoforged/bus/api/IEventBus";
    private static final String EV_UNLOAD = "net/neoforged/neoforge/event/level/LevelEvent$Unload";
    private static final String EV_STOPPED = "net/neoforged/neoforge/event/server/ServerStoppedEvent";
    private static final String EV_TICK_POST = "net/neoforged/neoforge/event/tick/LevelTickEvent$Post";
    private static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String DIM_TYPE = "net/minecraft/world/level/dimension/DimensionType";
    private static final String CLOCK_MGR = "net/minecraft/world/clock/ClockManager";
    private static final String CLOCK_INST = "net/minecraft/world/clock/ClockInstance";
    private static final String SRV_CLOCK_MGR = "net/minecraft/world/clock/ServerClockManager";
    private static final String SRV_CLOCK_INST = "net/minecraft/world/clock/ServerClockManager$ServerClockInstance";
    private static final String PKT_DIST = "net/neoforged/neoforge/network/PacketDistributor";
    private static final String CUSTOM_PAYLOAD = "net/minecraft/network/protocol/common/custom/CustomPacketPayload";
    private static final String SCC = "net/minecraft/server/level/ServerChunkCache";
    private static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    private static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    private static final String GAME_RULES = "net/minecraft/world/level/gamerules/GameRules";
    private static final String GAME_RULE = "net/minecraft/world/level/gamerules/GameRule";

    private static final Handle BSM_LMF = new Handle(
            H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;"
                    + "Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false);

    // Target internal names
    private static final String FFB_HYDRATED = "net/blay09/mods/farmingforblockheads/HydratedFarmlandData";
    private static final String FFB_SALES = "net/blay09/mods/farmingforblockheads/ShippingBinSalesData";
    private static final String FFB_MAIN = "net/blay09/mods/farmingforblockheads/FarmingForBlockheads";

    private static final String EIO_CAPBANK = "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData";
    private static final String EIO_CONDUIT = "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData";

    private static final String PNC_HACK = "me/desht/pneumaticcraft/common/hacking/HackTickTracker";

    private static final String MAC_VARS = "com/curseforge/macabre/network/MacabreModVariables";
    private static final String MAC_WORLD = "com/curseforge/macabre/network/MacabreModVariables$WorldVariables";
    private static final String MAC_MAP = "com/curseforge/macabre/network/MacabreModVariables$MapVariables";
    private static final String MAC_SYNC_MSG = "com/curseforge/macabre/network/MacabreModVariables$SavedDataSyncMessage";

    private static final String FET_GW = "com/endertech/minecraft/forge/world/GameWorld";
    private static final String FET_WD = "com/endertech/minecraft/forge/world/GameWorld$WorldData";

    private static final String AETHER_DL = "com/aetherteam/aether/event/listeners/DimensionListener";
    private static final String AETHER_DH = "com/aetherteam/aether/event/hooks/DimensionHooks";
    private static final String AETHER_DIMS = "com/aetherteam/aether/data/resources/registries/AetherDimensions";
    private static final String AETHER_ATT = "com/aetherteam/aether/attachment/AetherDataAttachments";
    private static final String AETHER_TIME = "com/aetherteam/aether/attachment/AetherTimeAttachment";

    private static final String SUPP_CLOCK_TILE = "net/mehvahdjukaar/supplementaries/common/block/tiles/ClockBlockTile";
    private static final String SUPP_CLOCK_BLK = "net/mehvahdjukaar/supplementaries/common/block/blocks/ClockBlock";

    // =========================================================================
    // Shared ASM Utilities
    // =========================================================================
    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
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

    private static boolean callsMethod(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static void resetMethodBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static byte[] writeAndVerify(byte[] origBytes, ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
        }
        ClassReader origCr = new ClassReader(origBytes);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<BasicValue>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    private static void emitAddEventListener(InsnList il, int busLocal, String eventInternal,
            String handlerOwner, String handlerName) {
        il.add(new VarInsnNode(ALOAD, busLocal));
        il.add(new LdcInsnNode(Type.getObjectType(eventInternal)));
        il.add(new InvokeDynamicInsnNode(
                "accept",
                "()Ljava/util/function/Consumer;",
                BSM_LMF,
                Type.getMethodType("(Ljava/lang/Object;)V"),
                new Handle(H_INVOKESTATIC, handlerOwner, handlerName, "(L" + eventInternal + ";)V", false),
                Type.getMethodType("(L" + eventInternal + ";)V")));
        il.add(new MethodInsnNode(INVOKEINTERFACE, EV_BUS, "addListener",
                "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
    }

    /**
     * Adds exact-ServerLevel ConcurrentHashMap cache fields, <clinit> initialization,
     * and lazy LevelEvent.Unload + ServerStoppedEvent eviction helpers to a SavedData class.
     */
    private static void addServerLevelCacheInfrastructure(ClassNode cn) {
        String owner = cn.name;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL,
                "oalgo$levelCache", "L" + CHM + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL,
                "oalgo$evictHooked", "L" + ATOMIC_BOOL + ";", null, null));

        // Initialize fields in <clinit> right before RETURN
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        boolean inserted = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                InsnList init = new InsnList();
                init.add(new TypeInsnNode(NEW, CHM));
                init.add(new InsnNode(DUP));
                init.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "()V", false));
                init.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
                init.add(new TypeInsnNode(NEW, ATOMIC_BOOL));
                init.add(new InsnNode(DUP));
                init.add(new InsnNode(ICONST_0));
                init.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_BOOL, "<init>", "(Z)V", false));
                init.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$evictHooked", "L" + ATOMIC_BOOL + ";"));
                clinit.instructions.insertBefore(n, init);
                inserted = true;
            }
        }
        if (!inserted) {
            throw new IllegalStateException("No RETURN in " + owner + ".<clinit>()V");
        }

        // public static void oalgo$clearCache()
        MethodNode mClear = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearCache", "()V", null, null);
        mClear.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
        mClear.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
        mClear.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mClear);

        // public static void oalgo$onLevelUnload(LevelEvent$Unload)
        MethodNode mUnload = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$onLevelUnload",
                "(L" + EV_UNLOAD + ";)V", null, null);
        {
            InsnList il = mUnload.instructions;
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, EV_UNLOAD, "getLevel", "()L" + LVL_ACC + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, SL));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove",
                    "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(new FrameNode(F_APPEND, 1, new Object[] { LVL_ACC }, 0, null));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mUnload);

        // public static void oalgo$onServerStopped(ServerStoppedEvent)
        MethodNode mStopped = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$onServerStopped",
                "(L" + EV_STOPPED + ";)V", null, null);
        mStopped.instructions.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
        mStopped.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
        mStopped.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mStopped);

        // public static void oalgo$ensureEvictHook()
        MethodNode mHook = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$ensureEvictHook", "()V", null, null);
        {
            InsnList il = mHook.instructions;
            LabelNode lEnd = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$evictHooked", "L" + ATOMIC_BOOL + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "compareAndSet", "(ZZ)Z", false));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new FieldInsnNode(GETSTATIC, NEOFORGE, "EVENT_BUS", "L" + EV_BUS + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            emitAddEventListener(il, 0, EV_UNLOAD, owner, "oalgo$onLevelUnload");
            emitAddEventListener(il, 0, EV_STOPPED, owner, "oalgo$onServerStopped");
            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 0, new Object[] {}, 0, new Object[] {}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mHook);
    }

    /**
     * Rewrites static T get(ServerLevel) to use oalgo$levelCache for exact ServerLevel.class.
     */
    private static void rewriteServerLevelGet(ClassNode cn, String methodName, String typeField) {
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, methodName, "(L" + SL + ";)L" + owner + ";");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lRetMiss = new LabelNode();
        LabelNode lFallback = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lFallback));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode(Type.getObjectType(SL)));
        il.add(new JumpInsnNode(IF_ACMPNE, lFallback));
        il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, owner));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(F_APPEND, 1, new Object[] { owner }, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getDataStorage", "()L" + SDS + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, owner, typeField, "L" + SDT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SDS, "computeIfAbsent", "(L" + SDT + ";)L" + SD + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, owner));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRetMiss));
        il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$ensureEvictHook", "()V", false));
        il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));

        il.add(lRetMiss);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));

        il.add(lFallback);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getDataStorage", "()L" + SDS + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, owner, typeField, "L" + SDT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SDS, "computeIfAbsent", "(L" + SDT + ";)L" + SD + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, owner));
        il.add(new InsnNode(ARETURN));
    }

    /**
     * Rewrites static T get(Level|LevelAccessor) with ServerLevel cache + static clientField fallback.
     */
    private static void rewriteLevelOrClientGet(ClassNode cn, String methodName, String argInternal,
            String typeField, String clientField) {
        String owner = cn.name;
        MethodNode mn = requireMethod(cn, methodName, "(L" + argInternal + ";)L" + owner + ";");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lRetMiss = new LabelNode();
        LabelNode lDirect = new LabelNode();
        LabelNode lClient = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, SL));
        il.add(new JumpInsnNode(IFEQ, lClient));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, SL));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode(Type.getObjectType(SL)));
        il.add(new JumpInsnNode(IF_ACMPNE, lDirect));
        il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, owner));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(F_APPEND, 2, new Object[] { SL, owner }, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getDataStorage", "()L" + SDS + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, owner, typeField, "L" + SDT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SDS, "computeIfAbsent", "(L" + SDT + ";)L" + SD + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, owner));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRetMiss));
        il.add(new MethodInsnNode(INVOKESTATIC, owner, "oalgo$ensureEvictHook", "()V", false));
        il.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$levelCache", "L" + CHM + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));

        il.add(lRetMiss);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        il.add(lDirect);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getDataStorage", "()L" + SDS + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, owner, typeField, "L" + SDT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SDS, "computeIfAbsent", "(L" + SDT + ";)L" + SD + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, owner));
        il.add(new InsnNode(ARETURN));

        il.add(lClient);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new FieldInsnNode(GETSTATIC, owner, clientField, "L" + owner + ";"));
        il.add(new InsnNode(ARETURN));
    }

    // =========================================================================
    // 1. FarmingForBlockheads (Balm-Suite-26.4.jar — 3 classes)
    // =========================================================================
    private static boolean isFfbHydratedPatched(ClassNode cn) {
        return hasField(cn, "oalgo$levelCache") && hasMethod(cn, "oalgo$isEmpty", "()Z");
    }

    private static void patchFfbHydrated(ClassNode cn) {
        addServerLevelCacheInfrastructure(cn);
        rewriteServerLevelGet(cn, "get", "TYPE");

        // public boolean oalgo$isEmpty() { return this.positions.isEmpty(); }
        MethodNode mEmpty = new MethodNode(ACC_PUBLIC, "oalgo$isEmpty", "()Z", null, null);
        mEmpty.instructions.add(new VarInsnNode(ALOAD, 0));
        mEmpty.instructions.add(new FieldInsnNode(GETFIELD, FFB_HYDRATED, "positions", "Ljava/util/Set;"));
        mEmpty.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        mEmpty.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEmpty);
    }

    private static boolean isFfbSalesPatched(ClassNode cn) {
        return hasField(cn, "oalgo$levelCache") && hasMethod(cn, "oalgo$isEmpty", "()Z");
    }

    private static void patchFfbSales(ClassNode cn) {
        addServerLevelCacheInfrastructure(cn);
        rewriteServerLevelGet(cn, "get", "TYPE");

        // public boolean oalgo$isEmpty() { return this.recentSales.isEmpty(); }
        MethodNode mEmpty = new MethodNode(ACC_PUBLIC, "oalgo$isEmpty", "()Z", null, null);
        mEmpty.instructions.add(new VarInsnNode(ALOAD, 0));
        mEmpty.instructions.add(new FieldInsnNode(GETFIELD, FFB_SALES, "recentSales", "Ljava/util/List;"));
        mEmpty.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mEmpty.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEmpty);

        // Prepend `if (this.recentSales.isEmpty()) return;` to prune(ServerLevel)
        MethodNode mPrune = requireMethod(cn, "prune", "(L" + SL + ";)V");
        if (!callsMethod(mPrune, "java/util/List", "isEmpty")) {
            LabelNode lCont = new LabelNode();
            InsnList head = new InsnList();
            head.add(new VarInsnNode(ALOAD, 0));
            head.add(new FieldInsnNode(GETFIELD, FFB_SALES, "recentSales", "Ljava/util/List;"));
            head.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            head.add(new JumpInsnNode(IFEQ, lCont));
            head.add(new InsnNode(RETURN));
            head.add(lCont);
            head.add(new FrameNode(F_SAME, 0, null, 0, null));
            mPrune.instructions.insert(head);
        }
    }

    private static boolean isFfbMainPatched(ClassNode cn) {
        MethodNode m = requireMethod(cn, "lambda$initialize$3", "(L" + SL + ";)V");
        return callsMethod(m, FFB_HYDRATED, "oalgo$isEmpty")
                && callsMethod(m, FFB_SALES, "oalgo$isEmpty");
    }

    private static void patchFfbMain(ClassNode cn) {
        MethodNode m = requireMethod(cn, "lambda$initialize$3", "(L" + SL + ";)V");
        resetMethodBody(m);
        InsnList il = m.instructions;
        LabelNode lSales = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, FFB_HYDRATED, "get", "(L" + SL + ";)L" + FFB_HYDRATED + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FFB_HYDRATED, "oalgo$isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lSales));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FFB_HYDRATED, "dailyReset", "(L" + SL + ";)V", false));

        il.add(lSales);
        il.add(new FrameNode(F_APPEND, 1, new Object[] { FFB_HYDRATED }, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, FFB_SALES, "get", "(L" + SL + ";)L" + FFB_SALES + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FFB_SALES, "oalgo$isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FFB_SALES, "prune", "(L" + SL + ";)V", false));

        il.add(lEnd);
        il.add(new FrameNode(F_APPEND, 1, new Object[] { FFB_SALES }, 0, null));
        il.add(new InsnNode(RETURN));
    }

    // =========================================================================
    // 2. EnderIO (EnderIO-Suite-26.4.jar — 2 classes)
    // =========================================================================
    private static boolean isEioCachedPatched(ClassNode cn) {
        return hasField(cn, "oalgo$levelCache");
    }

    private static void patchEioCached(ClassNode cn) {
        addServerLevelCacheInfrastructure(cn);
        rewriteServerLevelGet(cn, "get", "TYPE");
    }

    // =========================================================================
    // 3. PneumaticCraft HackTickTracker (TechPower-Suite-26.4.jar — 1 class)
    // =========================================================================
    private static boolean isPncHackPatched(ClassNode cn) {
        MethodNode tick = requireMethod(cn, "tick", "(L" + LVL + ";)V");
        return hasField(cn, "oalgo$levelCache")
                && callsMethod(tick, "java/util/Map", "isEmpty")
                && callsMethod(tick, "java/util/Set", "isEmpty");
    }

    private static void patchPncHack(ClassNode cn) {
        if (!hasField(cn, "oalgo$levelCache")) {
            addServerLevelCacheInfrastructure(cn);
            rewriteLevelOrClientGet(cn, "getInstance", LVL, "TYPE", "clientInstance");
        }
        MethodNode tick = requireMethod(cn, "tick", "(L" + LVL + ";)V");
        if (!callsMethod(tick, "java/util/Map", "isEmpty")) {
            // Find the existing label right after `setDirty()` before `aload_0; getfield hackedEntities`
            LabelNode entitiesLabel = null;
            FieldInsnNode firstEntitiesGet = null;
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && PNC_HACK.equals(fi.owner)
                        && "hackedEntities".equals(fi.name)) {
                    firstEntitiesGet = fi;
                    // Walk backwards past ALOAD 0, LineNumber, FrameNode to find the existing LabelNode
                    AbstractInsnNode cur = fi.getPrevious();
                    while (cur != null) {
                        if (cur instanceof LabelNode ln) {
                            entitiesLabel = ln;
                            break;
                        }
                        if (cur instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                            cur = cur.getPrevious();
                            continue;
                        }
                        if (cur instanceof LineNumberNode || cur instanceof FrameNode) {
                            cur = cur.getPrevious();
                            continue;
                        }
                        break;
                    }
                    break;
                }
            }
            if (entitiesLabel == null || firstEntitiesGet == null) {
                throw new IllegalStateException("Unexpected HackTickTracker.tick() layout");
            }
            // Locate final RETURN
            AbstractInsnNode retInsn = tick.instructions.getLast();
            while (retInsn != null && retInsn.getOpcode() != RETURN) {
                retInsn = retInsn.getPrevious();
            }
            if (retInsn == null) {
                throw new IllegalStateException("Missing RETURN in HackTickTracker.tick()");
            }
            // 1. Insert `if (this.hackedBlocks.isEmpty()) goto entitiesLabel;` at head (reuses existing F_SAME!)
            InsnList blockGuard = new InsnList();
            blockGuard.add(new VarInsnNode(ALOAD, 0));
            blockGuard.add(new FieldInsnNode(GETFIELD, PNC_HACK, "hackedBlocks", "Ljava/util/Map;"));
            blockGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            blockGuard.add(new JumpInsnNode(IFNE, entitiesLabel));
            tick.instructions.insert(blockGuard);

            // 2. Insert `if (this.hackedEntities.isEmpty()) goto lRet;` right before `aload_0; getfield hackedEntities`
            AbstractInsnNode entitiesLoad = prevReal(firstEntitiesGet.getPrevious());
            if (!(entitiesLoad instanceof VarInsnNode vi) || vi.getOpcode() != ALOAD || vi.var != 0) {
                throw new IllegalStateException("Expected ALOAD 0 before hackedEntities in HackTickTracker.tick()");
            }
            LabelNode lRet = new LabelNode();
            InsnList entGuard = new InsnList();
            entGuard.add(new VarInsnNode(ALOAD, 0));
            entGuard.add(new FieldInsnNode(GETFIELD, PNC_HACK, "hackedEntities", "Ljava/util/Set;"));
            entGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            entGuard.add(new JumpInsnNode(IFNE, lRet));
            tick.instructions.insertBefore(entitiesLoad, entGuard);

            InsnList retTarget = new InsnList();
            retTarget.add(lRet);
            retTarget.add(new FrameNode(F_SAME, 0, null, 0, null));
            tick.instructions.insertBefore(retInsn, retTarget);
        }
    }

    // =========================================================================
    // 4. Macabre WorldVariables / MapVariables (Eldritch-Suite-26.4.jar — 3 classes)
    // =========================================================================
    private static boolean isMacWorldPatched(ClassNode cn) {
        return hasField(cn, "oalgo$levelCache");
    }

    private static void patchMacWorld(ClassNode cn) {
        addServerLevelCacheInfrastructure(cn);
        rewriteLevelOrClientGet(cn, "get", LVL_ACC, "TYPE", "clientSide");
    }

    private static boolean isMacMapPatched(ClassNode cn) {
        return hasField(cn, "oalgo$cachedPair");
    }

    private static void patchMacMap(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE,
                "oalgo$cachedPair", "[L" + WEAK_REF + ";", null, null));
        MethodNode mn = requireMethod(cn, "get", "(L" + LVL_ACC + ";)L" + MAC_MAP + ";");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lRetMiss = new LabelNode();
        LabelNode lClient = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, SL_ACC));
        il.add(new JumpInsnNode(IFEQ, lClient));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, SL_ACC));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SL_ACC, "getLevel", "()L" + SL + ";", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lClient));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getServer", "()L" + MCS + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lClient));

        il.add(new FieldInsnNode(GETSTATIC, MAC_MAP, "oalgo$cachedPair", "[L" + WEAK_REF + ";"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPNE, lMiss));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, MAC_MAP));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(F_APPEND, 3, new Object[] { SL, MCS, "[L" + WEAK_REF + ";" }, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, LVL, "OVERWORLD", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MCS, "getLevel", "(L" + RES_KEY + ";)L" + SL + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lClient));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getDataStorage", "()L" + SDS + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, MAC_MAP, "TYPE", "L" + SDT + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SDS, "computeIfAbsent", "(L" + SDT + ";)L" + SD + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, MAC_MAP));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lRetMiss));

        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, WEAK_REF));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(NEW, WEAK_REF));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new TypeInsnNode(NEW, WEAK_REF));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new InsnNode(AASTORE));
        il.add(new FieldInsnNode(PUTSTATIC, MAC_MAP, "oalgo$cachedPair", "[L" + WEAK_REF + ";"));

        il.add(lRetMiss);
        il.add(new FrameNode(F_APPEND, 2, new Object[] { SL, MAC_MAP }, 0, null));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ARETURN));

        il.add(lClient);
        il.add(new FrameNode(F_FULL, 1, new Object[] { LVL_ACC }, 0, new Object[] {}));
        il.add(new FieldInsnNode(GETSTATIC, MAC_MAP, "clientSide", "L" + MAC_MAP + ";"));
        il.add(new InsnNode(ARETURN));
    }

    private static boolean isMacVarsPatched(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onWorldTick", "(L" + EV_TICK_POST + ";)V");
        return callsMethod(mn, SL, "players") && callsMethod(mn, SL, "dimension");
    }

    private static void patchMacVars(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onWorldTick", "(L" + EV_TICK_POST + ";)V");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lMapCheck = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, EV_TICK_POST, "getLevel", "()L" + LVL + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(INSTANCEOF, SL));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(CHECKCAST, SL));
        il.add(new VarInsnNode(ASTORE, 2));

        // WorldVariables: skip when dimension has 0 players
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "players", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lMapCheck));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, MAC_WORLD, "get", "(L" + LVL_ACC + ";)L" + MAC_WORLD + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, MAC_WORLD, "_syncDirty", "Z"));
        il.add(new JumpInsnNode(IFEQ, lMapCheck));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new TypeInsnNode(NEW, MAC_SYNC_MSG));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESPECIAL, MAC_SYNC_MSG, "<init>", "(IL" + SD + ";)V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, CUSTOM_PAYLOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, PKT_DIST, "sendToPlayersInDimension",
                "(L" + SL + ";L" + CUSTOM_PAYLOAD + ";[L" + CUSTOM_PAYLOAD + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, MAC_WORLD, "_syncDirty", "Z"));

        // MapVariables: check only on Overworld
        il.add(lMapCheck);
        il.add(new FrameNode(F_APPEND, 2, new Object[] { LVL, SL }, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "dimension", "()L" + RES_KEY + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, LVL, "OVERWORLD", "L" + RES_KEY + ";"));
        il.add(new JumpInsnNode(IF_ACMPNE, lEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, MAC_MAP, "get", "(L" + LVL_ACC + ";)L" + MAC_MAP + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, MAC_MAP, "_syncDirty", "Z"));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new TypeInsnNode(NEW, MAC_SYNC_MSG));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESPECIAL, MAC_SYNC_MSG, "<init>", "(IL" + SD + ";)V", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, CUSTOM_PAYLOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, PKT_DIST, "sendToAllPlayers",
                "(L" + CUSTOM_PAYLOAD + ";[L" + CUSTOM_PAYLOAD + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, MAC_MAP, "_syncDirty", "Z"));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 1, new Object[] { EV_TICK_POST }, 0, new Object[] {}));
        il.add(new InsnNode(RETURN));
    }

    // =========================================================================
    // 5. ForgeEndertech (SharedLibs-Suite-26.4.jar — 2 classes)
    // =========================================================================
    private static boolean isFetGameWorldPatched(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "isFullChunkFutureReady", "(L" + SL + ";II)Z");
        return callsMethod(mn, SCC, "getChunkNow") && !callsMethod(mn, SCC, "getChunkFuture");
    }

    private static void patchFetGameWorld(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "isFullChunkFutureReady", "(L" + SL + ";II)Z");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lSameThread = new LabelNode();
        LabelNode lFalse = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getServer", "()L" + MCS + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MCS, "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lSameThread));
        il.add(new TypeInsnNode(NEW, "java/lang/IllegalStateException"));
        il.add(new InsnNode(DUP));
        il.add(new LdcInsnNode("Must be called in the main thread"));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/IllegalStateException", "<init>",
                "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(ATHROW));

        il.add(lSameThread);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getChunkSource", "()L" + SCC + ";", false));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SCC, "getChunkNow", "(II)L" + LEVEL_CHUNK + ";", false));
        il.add(new JumpInsnNode(IFNULL, lFalse));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lFalse);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
    }

    private static boolean isFetWorldDataPatched(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onLevelTick", "(L" + LVL + ";)V");
        // Check BOTH: biomeWindMap isEmpty guard AND orphaned pending chunk hasChunk prune
        boolean hasWindEmpty = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && FET_WD.equals(fi.owner) && "biomeWindMap".equals(fi.name)) {
                AbstractInsnNode next = nextReal(fi.getNext());
                if (next instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner)
                        && "isEmpty".equals(mi.name)) {
                    hasWindEmpty = true;
                    break;
                }
            }
        }
        return hasWindEmpty && callsMethod(mn, SL, "hasChunk");
    }

    private static void patchFetWorldData(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onLevelTick", "(L" + LVL + ";)V");

        // 1. Guard biomeWindMap.values().iterator() with `if (!data.biomeWindMap.isEmpty())`
        //    jumping directly to the existing loop-exit label before `aload_0; instanceof ServerLevel`
        //    (whose StackMapTable frame is already [Level, WorldData], zero new frames!).
        FieldInsnNode windField = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && FET_WD.equals(fi.owner) && "biomeWindMap".equals(fi.name)) {
                windField = fi;
                break;
            }
        }
        if (windField == null) {
            throw new IllegalStateException("Missing biomeWindMap in GameWorld$WorldData.onLevelTick");
        }
        AbstractInsnNode windLoad = prevReal(windField.getPrevious());
        if (!(windLoad instanceof VarInsnNode wv) || wv.getOpcode() != ALOAD) {
            throw new IllegalStateException("Unexpected load before biomeWindMap in onLevelTick");
        }
        // Find the IFEQ jump target of the biomeWindMap iterator loop (`hasNext() -> ifeq loopEnd`)
        LabelNode windLoopEnd = null;
        for (AbstractInsnNode n = windField.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Iterator".equals(mi.owner)
                    && "hasNext".equals(mi.name)) {
                AbstractInsnNode j = nextReal(mi.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    windLoopEnd = ji.label;
                    break;
                }
            }
        }
        if (windLoopEnd == null) {
            throw new IllegalStateException("Missing biomeWindMap loop exit label in onLevelTick");
        }
        InsnList windGuard = new InsnList();
        windGuard.add(new VarInsnNode(ALOAD, wv.var));
        windGuard.add(new FieldInsnNode(GETFIELD, FET_WD, "biomeWindMap", "Ljava/util/Map;"));
        windGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        windGuard.add(new JumpInsnNode(IFNE, windLoopEnd));
        mn.instructions.insertBefore(windLoad, windGuard);

        // 2. Inside pendingChunks loop: after `(gameTime - addedTime) % 200L == 0L`,
        //    if `!serverLevel.hasChunk(chunkPos.x(), chunkPos.z())`, remove orphaned entry and continue.
        JumpInsnNode mod200Jump = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Long.valueOf(200L).equals(ldc.cst)) {
                AbstractInsnNode cur = nextReal(ldc.getNext()); // LREM
                cur = cur != null ? nextReal(cur.getNext()) : null; // LCONST_0
                cur = cur != null ? nextReal(cur.getNext()) : null; // LCMP
                cur = cur != null ? nextReal(cur.getNext()) : null; // IFNE loopContinue
                if (cur instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    mod200Jump = ji;
                    break;
                }
            }
        }
        if (mod200Jump == null) {
            throw new IllegalStateException("Missing 200L pendingChunks cadence check in onLevelTick");
        }
        LabelNode pendingContinue = mod200Jump.label;
        LabelNode lStillLoaded = new LabelNode();
        InsnList pruneOrphan = new InsnList();
        // Locals here: 2=ServerLevel, 5=Iterator, 7=ChunkPos (verified from javap -v)
        pruneOrphan.add(new VarInsnNode(ALOAD, 2));
        pruneOrphan.add(new VarInsnNode(ALOAD, 7));
        pruneOrphan.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        pruneOrphan.add(new VarInsnNode(ALOAD, 7));
        pruneOrphan.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        pruneOrphan.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "hasChunk", "(II)Z", false));
        pruneOrphan.add(new JumpInsnNode(IFNE, lStillLoaded));
        pruneOrphan.add(new VarInsnNode(ALOAD, 5));
        pruneOrphan.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        pruneOrphan.add(new JumpInsnNode(GOTO, pendingContinue));
        pruneOrphan.add(lStillLoaded);
        pruneOrphan.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(mod200Jump, pruneOrphan);
    }

    // =========================================================================
    // 6. Aether DimensionListener & DimensionHooks (Aether-Suite-26.4.jar — 2 classes)
    // =========================================================================
    private static boolean isAetherListenerPatched(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onWorldTick", "(L" + EV_TICK_POST + ";)V");
        return callsMethod(mn, LVL, "dimensionTypeRegistration");
    }

    private static void patchAetherListener(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onWorldTick", "(L" + EV_TICK_POST + ";)V");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lEnd = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, EV_TICK_POST, "getLevel", "()L" + LVL + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lEnd));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "dimensionTypeRegistration", "()L" + HOLDER + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, AETHER_DIMS, "AETHER_DIMENSION_TYPE", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, HOLDER, "is", "(L" + RES_KEY + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, AETHER_DH, "tickTime", "(L" + LVL + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, AETHER_DH, "checkEternalDayConfig", "(L" + LVL + ";)V", false));

        il.add(lEnd);
        il.add(new FrameNode(F_APPEND, 1, new Object[] { LVL }, 0, null));
        il.add(new InsnNode(RETURN));
    }

    private static boolean isAetherHooksPatched(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "tickTime", "(L" + LVL + ";)V");
        return hasField(cn, "oalgo$wasEmpty") && callsMethod(mn, SL, "players");
    }

    private static void patchAetherHooks(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE,
                "oalgo$wasEmpty", "Z", null, null));
        MethodNode mn = requireMethod(cn, "tickTime", "(L" + LVL + ";)V");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lHasPlayers = new LabelNode();
        LabelNode lNormalTick = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "dimensionTypeRegistration", "()L" + HOLDER + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, AETHER_DIMS, "AETHER_DIMENSION_TYPE", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, HOLDER, "is", "(L" + RES_KEY + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, SL));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, SL));
        il.add(new VarInsnNode(ASTORE, 1));

        // 0-player fast skip: avoid ServerClockManager.setTotalTicks -> 47-dim invalidateTickCache
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "players", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lHasPlayers));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, AETHER_DH, "oalgo$wasEmpty", "Z"));
        il.add(new InsnNode(RETURN));

        il.add(lHasPlayers);
        il.add(new FrameNode(F_APPEND, 1, new Object[] { SL }, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getGameRules", "()L" + GAME_RULES + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, GAME_RULES, "ADVANCE_TIME", "L" + GAME_RULE + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, GAME_RULES, "get",
                "(L" + GAME_RULE + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lEnd));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, AETHER_ATT, "AETHER_TIME",
                "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getData",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, AETHER_TIME));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "dimensionType", "()L" + DIM_TYPE + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DIM_TYPE, "defaultClock", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(ASTORE, 3));

        // On transition from empty -> occupied during Eternal Day (unsynced), snap directly to noon
        il.add(new FieldInsnNode(GETSTATIC, AETHER_DH, "oalgo$wasEmpty", "Z"));
        il.add(new JumpInsnNode(IFEQ, lNormalTick));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTSTATIC, AETHER_DH, "oalgo$wasEmpty", "Z"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AETHER_TIME, "isEternalDay", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNormalTick));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AETHER_TIME, "isTimeSynced", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lNormalTick));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNormalTick));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, HOLDER));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, AETHER_TIME, "getTicksPerDay", "()I", false));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IDIV));
        il.add(new InsnNode(I2L));
        il.add(new VarInsnNode(LSTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "clockManager", "()L" + SRV_CLOCK_MGR + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SRV_CLOCK_MGR, "getInstance",
                "(L" + HOLDER + ";)L" + SRV_CLOCK_INST + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SRV_CLOCK_INST, "totalTicks", "()J", false));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFEQ, lNormalTick));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SRV_CLOCK_MGR, "setTotalTicks",
                "(L" + HOLDER + ";J)V", false));

        il.add(lNormalTick);
        il.add(new FrameNode(F_FULL, 4, new Object[] { LVL, SL, AETHER_TIME, "java/util/Optional" }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AETHER_TIME, "tickTime", "(L" + LVL + ";)J", false));
        il.add(new VarInsnNode(LSTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, HOLDER));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "clockManager", "()L" + SRV_CLOCK_MGR + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SRV_CLOCK_MGR, "getInstance",
                "(L" + HOLDER + ";)L" + SRV_CLOCK_INST + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SRV_CLOCK_INST, "totalTicks", "()J", false));
        il.add(new VarInsnNode(LLOAD, 4));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(LLOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SRV_CLOCK_MGR, "setTotalTicks",
                "(L" + HOLDER + ";J)V", false));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 1, new Object[] { LVL }, 0, new Object[] {}));
        il.add(new InsnNode(RETURN));
    }

    // =========================================================================
    // 7. Supplementaries ClockBlockTile (Supplementaries-Suite-26.4.jar — 1 class)
    // =========================================================================
    private static boolean isSuppClockPatched(ClassNode cn) {
        return hasMethod(cn, "oalgo$getDefaultClockTime", "(L" + LVL + ";)J");
    }

    private static void patchSuppClock(ClassNode cn) {
        // 1. Add zero-alloc oalgo$getDefaultClockTime(Level)J
        MethodNode mClock = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getDefaultClockTime",
                "(L" + LVL + ";)J", null, null);
        {
            InsnList il = mClock.instructions;
            LabelNode lZero = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "dimensionType", "()L" + DIM_TYPE + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DIM_TYPE, "defaultClock", "()Ljava/util/Optional;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lZero));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "clockManager", "()L" + CLOCK_MGR + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, HOLDER));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CLOCK_MGR, "getInstance",
                    "(L" + HOLDER + ";)L" + CLOCK_INST + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CLOCK_INST, "totalTicks", "()J", true));
            il.add(new InsnNode(LRETURN));
            il.add(lZero);
            il.add(new FrameNode(F_APPEND, 1, new Object[] { "java/util/Optional" }, 0, null));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LRETURN));
        }
        cn.methods.add(mClock);

        // 2. Patch tick(Level, BlockPos, BlockState, ClockBlockTile):
        //    - Replace Level.getDefaultClockTime() -> oalgo$getDefaultClockTime(Level)
        //    - Insert server fast-path at HEAD: check time % 20 == 0 BEFORE ClockBlock.canReadTime(level)
        MethodNode mTick = requireMethod(cn, "tick",
                "(L" + LVL + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L"
                        + SUPP_CLOCK_TILE + ";)V");
        int tickClockReplaced = 0;
        for (AbstractInsnNode n = mTick.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && LVL.equals(mi.owner)
                    && "getDefaultClockTime".equals(mi.name) && "()J".equals(mi.desc)) {
                mTick.instructions.set(n, new MethodInsnNode(INVOKESTATIC, SUPP_CLOCK_TILE,
                        "oalgo$getDefaultClockTime", "(L" + LVL + ";)J", false));
                tickClockReplaced++;
            }
            n = next;
        }
        if (tickClockReplaced != 1) {
            throw new IllegalStateException("Expected 1 getDefaultClockTime() in ClockBlockTile.tick, found " + tickClockReplaced);
        }
        LabelNode lSrvRet = new LabelNode();
        LabelNode lClient = new LabelNode();
        InsnList srvHead = new InsnList();
        srvHead.add(new VarInsnNode(ALOAD, 0));
        srvHead.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
        srvHead.add(new JumpInsnNode(IFNE, lClient));
        srvHead.add(new VarInsnNode(ALOAD, 0));
        srvHead.add(new MethodInsnNode(INVOKESTATIC, SUPP_CLOCK_TILE, "oalgo$getDefaultClockTime",
                "(L" + LVL + ";)J", false));
        srvHead.add(new LdcInsnNode(24000L));
        srvHead.add(new InsnNode(LREM));
        srvHead.add(new InsnNode(L2I));
        srvHead.add(new IntInsnNode(BIPUSH, 20));
        srvHead.add(new InsnNode(IREM));
        srvHead.add(new JumpInsnNode(IFNE, lSrvRet));
        srvHead.add(new VarInsnNode(ALOAD, 0));
        srvHead.add(new MethodInsnNode(INVOKESTATIC, SUPP_CLOCK_BLK, "canReadTime", "(L" + LVL + ";)Z", false));
        srvHead.add(new JumpInsnNode(IFEQ, lSrvRet));
        srvHead.add(new VarInsnNode(ALOAD, 3));
        srvHead.add(new MethodInsnNode(INVOKEVIRTUAL, SUPP_CLOCK_TILE, "updateTargetTime", "()V", false));
        srvHead.add(lSrvRet);
        srvHead.add(new FrameNode(F_SAME, 0, null, 0, null));
        srvHead.add(new InsnNode(RETURN));
        srvHead.add(lClient);
        srvHead.add(new FrameNode(F_SAME, 0, null, 0, null));
        mTick.instructions.insert(srvHead);

        // 3. Patch updateTargetTime():
        //    - Replace Level.getDefaultClockTime() -> oalgo$getDefaultClockTime(Level)
        //    - Guard playSound(...) on server branch with `if (!serverLevel.players().isEmpty())`
        //      jumping directly to the existing GOTO end-of-server-branch label (zero new frames!).
        MethodNode mUpd = requireMethod(cn, "updateTargetTime", "()V");
        int updClockReplaced = 0;
        MethodInsnNode playSoundCall = null;
        JumpInsnNode serverEndJump = null;
        for (AbstractInsnNode n = mUpd.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && LVL.equals(mi.owner)
                    && "getDefaultClockTime".equals(mi.name) && "()J".equals(mi.desc)) {
                mUpd.instructions.set(n, new MethodInsnNode(INVOKESTATIC, SUPP_CLOCK_TILE,
                        "oalgo$getDefaultClockTime", "(L" + LVL + ";)J", false));
                updClockReplaced++;
            } else if (n instanceof MethodInsnNode mi && LVL.equals(mi.owner) && "playSound".equals(mi.name)) {
                playSoundCall = mi;
                AbstractInsnNode after = nextReal(next);
                if (after instanceof JumpInsnNode ji && ji.getOpcode() == GOTO) {
                    serverEndJump = ji;
                }
            }
            n = next;
        }
        if (updClockReplaced != 1 || playSoundCall == null || serverEndJump == null) {
            throw new IllegalStateException("Unexpected ClockBlockTile.updateTargetTime() layout");
        }
        // Locate start of playSound statement: `aload_0; getfield level; aconst_null; aload_0; getfield worldPosition`
        AbstractInsnNode playStart = null;
        for (AbstractInsnNode n = playSoundCall.getPrevious(); n != null; n = n.getPrevious()) {
            if (n instanceof FieldInsnNode fi && SUPP_CLOCK_TILE.equals(fi.owner) && "level".equals(fi.name)) {
                AbstractInsnNode load0 = prevReal(fi.getPrevious());
                if (load0 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                    playStart = load0;
                    break;
                }
            }
        }
        if (playStart == null) {
            throw new IllegalStateException("Could not locate playSound start in ClockBlockTile.updateTargetTime()");
        }
        // Local 7 is ServerLevel; serverEndJump.label is the final RETURN frame (valid prefix of locals).
        InsnList soundGuard = new InsnList();
        soundGuard.add(new VarInsnNode(ALOAD, 7));
        soundGuard.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "players", "()Ljava/util/List;", false));
        soundGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        soundGuard.add(new JumpInsnNode(IFNE, serverEndJump.label));
        mUpd.instructions.insertBefore(playStart, soundGuard);
    }

    // =========================================================================
    // Dispatcher
    // =========================================================================
    private static int processClass(Path file, String rel, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(file);
        ClassNode cn = readClass(orig);
        boolean patched;
        switch (rel) {
            case "net/blay09/mods/farmingforblockheads/HydratedFarmlandData.class":
                patched = isFfbHydratedPatched(cn);
                if (!patched && apply) patchFfbHydrated(cn);
                break;
            case "net/blay09/mods/farmingforblockheads/ShippingBinSalesData.class":
                patched = isFfbSalesPatched(cn);
                if (!patched && apply) patchFfbSales(cn);
                break;
            case "net/blay09/mods/farmingforblockheads/FarmingForBlockheads.class":
                patched = isFfbMainPatched(cn);
                if (!patched && apply) patchFfbMain(cn);
                break;
            case "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class":
            case "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class":
                patched = isEioCachedPatched(cn);
                if (!patched && apply) patchEioCached(cn);
                break;
            case "me/desht/pneumaticcraft/common/hacking/HackTickTracker.class":
                patched = isPncHackPatched(cn);
                if (!patched && apply) patchPncHack(cn);
                break;
            case "com/curseforge/macabre/network/MacabreModVariables$WorldVariables.class":
                patched = isMacWorldPatched(cn);
                if (!patched && apply) patchMacWorld(cn);
                break;
            case "com/curseforge/macabre/network/MacabreModVariables$MapVariables.class":
                patched = isMacMapPatched(cn);
                if (!patched && apply) patchMacMap(cn);
                break;
            case "com/curseforge/macabre/network/MacabreModVariables.class":
                patched = isMacVarsPatched(cn);
                if (!patched && apply) patchMacVars(cn);
                break;
            case "com/endertech/minecraft/forge/world/GameWorld.class":
                patched = isFetGameWorldPatched(cn);
                if (!patched && apply) patchFetGameWorld(cn);
                break;
            case "com/endertech/minecraft/forge/world/GameWorld$WorldData.class":
                patched = isFetWorldDataPatched(cn);
                if (!patched && apply) patchFetWorldData(cn);
                break;
            case "com/aetherteam/aether/event/listeners/DimensionListener.class":
                patched = isAetherListenerPatched(cn);
                if (!patched && apply) patchAetherListener(cn);
                break;
            case "com/aetherteam/aether/event/hooks/DimensionHooks.class":
                patched = isAetherHooksPatched(cn);
                if (!patched && apply) patchAetherHooks(cn);
                break;
            case "net/mehvahdjukaar/supplementaries/common/block/tiles/ClockBlockTile.class":
                patched = isSuppClockPatched(cn);
                if (!patched && apply) patchSuppClock(cn);
                break;
            default:
                throw new IllegalArgumentException("Unknown target class: " + rel);
        }
        if (patched) {
            return 0; // already patched
        }
        if (!apply) {
            return 1; // pending
        }
        byte[] out = writeAndVerify(orig, cn);
        Files.write(file, out);
        return 1; // patched now
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchServerSavedDataTick <check|apply> <dir> <rel1> [rel2 ...]");
            System.exit(2);
        }
        boolean apply;
        if ("apply".equals(args[0])) {
            apply = true;
        } else if ("check".equals(args[0])) {
            apply = false;
        } else {
            throw new IllegalArgumentException("Unknown mode: " + args[0]);
        }
        Path root = Path.of(args[1]);
        int pendingOrChanged = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path f = root.resolve(rel);
            if (!Files.isRegularFile(f)) {
                System.err.println("Missing extracted class: " + rel);
                System.exit(2);
            }
            int rc = processClass(f, rel, apply);
            if (rc == 1) {
                pendingOrChanged++;
                System.out.println((apply ? "PATCHED " : "PENDING ") + rel);
            } else {
                System.out.println("OK " + rel);
            }
        }
        if (!apply) {
            System.exit(pendingOrChanged == 0 ? 0 : 1);
        }
        System.exit(0);
    }
}
"""


def compile_java_patcher(work_dir: Path, javac: str, asm_cp: str) -> Path:
    src = work_dir / "PatchServerSavedDataTick.java"
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(classes_dir), str(src)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}{proc.stderr}")
    return classes_dir


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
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
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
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
    class_list: tuple[str, ...] = spec["classes"]  # type: ignore[assignment]
    target_dir = work_dir / f"extract_{target_name}"
    if target_dir.exists():
        for p in sorted(target_dir.rglob("*"), reverse=True):
            if p.is_file():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
    target_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in class_list:
            if rel not in names:
                print(f"[ERROR] {target_name} ({jar_path.name}): missing {rel}", file=sys.stderr)
                return 2
            dst = target_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    cp = f"{classes_dir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    chk = subprocess.run(
        [java_exe, "-cp", cp, "PatchServerSavedDataTick", "check", str(target_dir), *class_list],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if chk.returncode == 0:
        tag = "ALREADY_APPLIED" if apply else "OK"
        print(f"[{tag}] {target_name} ({jar_path.name}) ({len(class_list)} classes) sha256={sha256_file(jar_path)}")
        return 0
    if chk.returncode != 1:
        print(
            f"[ERROR] {target_name} ({jar_path.name}) check failed (rc={chk.returncode}):\n{chk.stdout}{chk.stderr}",
            file=sys.stderr,
        )
        return 2
    if not apply:
        print(f"[PENDING] {target_name} ({jar_path.name}):\n{chk.stdout.strip()}")
        return 1

    ap = subprocess.run(
        [java_exe, "-cp", cp, "PatchServerSavedDataTick", "apply", str(target_dir), *class_list],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if ap.returncode != 0:
        print(
            f"[ERROR] {target_name} ({jar_path.name}) apply failed (rc={ap.returncode}):\n{ap.stdout}{ap.stderr}",
            file=sys.stderr,
        )
        return 2

    chk2 = subprocess.run(
        [java_exe, "-cp", cp, "PatchServerSavedDataTick", "check", str(target_dir), *class_list],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if chk2.returncode != 0:
        print(
            f"[ERROR] {target_name} ({jar_path.name}) post-apply check failed (rc={chk2.returncode}):\n{chk2.stdout}{chk2.stderr}",
            file=sys.stderr,
        )
        return 2

    replacements = {rel: (target_dir / rel).read_bytes() for rel in class_list}
    rewrite_jar(jar_path, replacements)
    print(f"[APPLIED] {target_name} ({jar_path.name}) ({len(class_list)} classes) sha256={sha256_file(jar_path)}")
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
                        f"Unrecognized JAR '{p.name}'. Expected one of: {', '.join(sorted(JAR_TO_TARGET))}"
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
        description="Wave 7 47-dim SavedData & per-tick storm patcher (7 mod suites, 14 classes)"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="*", metavar="PATH", help="Check whether target JAR(s) or mods dir are patched")
    mode.add_argument("--apply", nargs="*", metavar="PATH", help="Apply patches to target JAR(s) or mods dir")
    parser.add_argument("--mods", metavar="DIR", help="Mods directory (alternative to positional path)")
    parser.add_argument(
        "--target",
        default="all",
        choices=("all", *TARGET_ORDER),
        help="Restrict to a single target mod (default: all)",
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

    with tempfile.TemporaryDirectory(prefix="oalgo_w07_saveddata_") as tmp:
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
