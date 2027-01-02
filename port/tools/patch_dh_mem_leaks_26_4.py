#!/usr/bin/env python3
"""Wave 9 Distant Horizons L-21 memory leaks, DirectMem, lifecycle & thread hygiene patcher (MC 26.4 / Java 25).

Standalone, deterministic, idempotent OW2 ASM 9.x patcher for:
  DistantHorizons-Suite-26.4.jar

Fixes all 15 memory, DirectMem, lifecycle, SQLite & thread hygiene findings (22 existing
classes + 1 new Runnable helper class, 0 @Mixin classes, 0% overlap with Wave 9 peers
patch_dh_stringpool_sqlite_26_4.py, patch_dh_data_allocs_26_4.py, patch_dh_render_opt_26_4.py):

  M-01 / M-07: mobius/seedrenderer/dh/ClientWorldgen
    - Pairs loaded (RegistryAccess$Frozen) + stems (Registry<LevelStem>) + dataPackNames +
      fellBack in a single SoftReference<Object[]> and nulls strong static fields immediately
      after load(), fixing the 50-150 MiB permanent RegistryAccess$Frozen leak.
    - Fixes the `tried` flag trap so GC-evicted or cleared caches reload cleanly on demand.
    - Adds O(N) seedgen-datapacks directory fingerprint invalidation.
    - Tracks and closes every FileSystems.newFileSystem(.zip) opened in openDataPack(Path)
      inside attempt(ZZ) finally (fixes ZipFileSystem FD leak on reload).
    - Preserves oalgo$applyLithostitchedModifiers & OalgoClientSurfaceRuleHooks.apply anchors.
  M-02: mobius/seedrenderer/dh/{BiomeSurfaces,BiomeTrees,WorldUnloadCleanup} +
        mobius/seedrenderer/neoforge/SeedGenNeoForge$Client
    - Adds oalgo$clear() on BiomeSurfaces (read = Map.of()) and BiomeTrees (read = Map.of(),
      notGrown = Map.of()) to stop pinning old worlds' MaterialSystem & RegistryAccess$Frozen.
    - Invokes ClientWorldgen.oalgo$clear(), BiomeSurfaces.oalgo$clear(), BiomeTrees.oalgo$clear(),
      and SeedWorldGenerator.oalgo$clearVanillaRules() in both WorldUnloadCleanup.onWorldUnload
      and SeedGenNeoForge$Client.oalgo$onLogout (preserving all existing cleanup calls).
  M-03: com/seibel/distanthorizons/core/render/renderer/LodRenderer +
        com/seibel/distanthorizons/core/render/DhApiRenderProxy +
        com/seibel/distanthorizons/core/render/DhBlockTextureAtlasUploadHandler
    - Replaces unbounded static HashMap TEXTURE_UPLOAD_HANDLER_BY_RENDER_DEF usage with a
      synchronized WeakHashMap (oalgo$uploadHandlerByRenderDef) so replaced Iris/Blaze render
      definitions are GC-reclaimable.
    - Adds LodRenderer.oalgo$clearTextureUploadHandlers() (clears map + calls
      BlockRenderRegistry.INSTANCE.resetPendingUploads()) invoked on SharedApi.setDhWorld(null)
      and DhApiRenderProxy.reloadRenderDataCache(boolean).
    - Auto-heals uploadedTileCount in DhBlockTextureAtlasUploadHandler.uploadPendingTiles()
      whenever tileCount < uploadedTileCount.
  M-04: com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool
    - Sweeps GC-cleared OalgoTrackedSoftRef entries from pooledCheckoutsRefs inside
      runPhantomReferenceCleanupLoop() so idle pools never starve the 96 MiB global DirectMem
      budget or inflate oalgo$pooledCount.
    - Adds oalgo$drainAllPools() invoked on SharedApi.setDhWorld(null) to immediately release
      pooled DirectByteBuffers & primitive arrays on disconnect.
  M-05: com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter
    - Clears BIOME_BY_RESOURCE_STRING in clear() alongside COLOR_BY_BLOCK_BIOME_PAIR
      (releases 50-150 MiB RegistryAccess$Frozen pinned via Holder<Biome>; preserves setStaticColor).
  M-06: com/seibel/distanthorizons/common/wrappers/worldGeneration/params/ThreadWorldGenParams +
        com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor
    - Adds epoch-gated LOCAL_PARAM_REF cleanup (oalgo$bumpEpoch, oalgo$clearCurrentThread,
      oalgo$clearIfStale) wired into SharedApi.setDhWorld(...) and
      RateLimitedThreadPoolExecutor.afterExecute(...) (plus runStartTime.remove() on shutdown).
  M-08: com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil
    - Clears queues and nulls all 9 static executor fields in shutdownThreadPools(), and uses
      shutdownNow() on beaconCullingThreadPool & fullDataMigrationThreadPool.
  M-09: com/seibel/distanthorizons/core/util/threading/DhThreadFactory
    - Forces isDaemon = true in <init> (converts all 13+ DH pools to daemon threads without
      touching PriorityTaskPicker).
    - Synchronizes & prunes dead WeakReferences in newThread() and dumpAllThreadStacks().
  M-10: mobius/seedrenderer/dh/DurableSaveGuard
    - Tracks checkpoint DB URL (oalgo$checkpointUrl) so dimension switches open the right DB
      and close the prior connection; applies PRAGMA cache_size=-512, mmap_size=0,
      busy_timeout=3000.
  M-11: com/seibel/distanthorizons/core/level/AbstractDhLevel
    - Closes delayedBeaconSaveCache before beaconBeamRepo in close() and clears
      updatedChunkPosSetBySectionPos & updatedChunkHashesByChunkPos after cache flush.
  M-12: com/seibel/distanthorizons/core/api/internal/{SharedApi,OalgoDhMemReleaseTask}
    - On client disconnect (MC_RENDER != null), clears
      DhApiRenderProxy.activeBlazeDhBlockRatioAtlasTextureWrapper and queues
      BlazeDhMetaRenderer.oalgo$releaseTextures() on RenderThreadTaskHandler (zero dedicated
      server classloading of client Blaze classes).
  M-13: mobius/seedrenderer/dh/SeedWorldGenerator
    - Defers VanillaRegistries.createWorldLookup() from <clinit> into a lazy SoftReference
      getter (oalgo$getVanillaRules) cleared on unload (oalgo$clearVanillaRules).
  M-14: com/seibel/distanthorizons/core/world/{DhClientWorld,DhClientServerWorld,AbstractDhServerWorld}
    - Marks "level shutdown" threads as daemon before start().
  M-15: com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo
    - Widens per-connection close catch to Exception so one failing connection cannot abort
      closing remaining thread connections, and guarantees ACTIVE_CONNECTION_STRINGS_BY_REPO
      removal in a finally handler.

Usage:
  py -3 port/tools/patch_dh_mem_leaks_26_4.py --check <jar_or_mods_dir>
  py -3 port/tools/patch_dh_mem_leaks_26_4.py --apply <jar_or_mods_dir>
  py -3 port/tools/patch_dh_mem_leaks_26_4.py --check --jar <jar>
  py -3 port/tools/patch_dh_mem_leaks_26_4.py --apply --mods <mods_dir>
Exit codes: 0 = patched/applied, 1 = pending (--check), 2 = error.
"""

from __future__ import annotations

import argparse
import os
import struct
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
)

DH_SUITE_JAR = "DistantHorizons-Suite-26.4.jar"
CANONICAL_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
MAX_ALLOWED_MAJOR = 69

EXISTING_TARGETS = (
    "mobius/seedrenderer/dh/ClientWorldgen.class",
    "mobius/seedrenderer/dh/BiomeSurfaces.class",
    "mobius/seedrenderer/dh/BiomeTrees.class",
    "mobius/seedrenderer/dh/WorldUnloadCleanup.class",
    "mobius/seedrenderer/neoforge/SeedGenNeoForge$Client.class",
    "mobius/seedrenderer/dh/DurableSaveGuard.class",
    "mobius/seedrenderer/dh/SeedWorldGenerator.class",
    "com/seibel/distanthorizons/core/render/renderer/LodRenderer.class",
    "com/seibel/distanthorizons/core/render/DhApiRenderProxy.class",
    "com/seibel/distanthorizons/core/render/DhBlockTextureAtlasUploadHandler.class",
    "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool.class",
    "com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter.class",
    "com/seibel/distanthorizons/common/wrappers/worldGeneration/params/ThreadWorldGenParams.class",
    "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor.class",
    "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil.class",
    "com/seibel/distanthorizons/core/util/threading/DhThreadFactory.class",
    "com/seibel/distanthorizons/core/api/internal/SharedApi.class",
    "com/seibel/distanthorizons/core/level/AbstractDhLevel.class",
    "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo.class",
    "com/seibel/distanthorizons/core/world/DhClientWorld.class",
    "com/seibel/distanthorizons/core/world/DhClientServerWorld.class",
    "com/seibel/distanthorizons/core/world/AbstractDhServerWorld.class",
)

NEW_HELPER_CLASS = "com/seibel/distanthorizons/core/api/internal/OalgoDhMemReleaseTask.class"

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchDhMemLeaks implements Opcodes {
    static final String MARKER = "oalgo$w09DhMemLeaksV1";

    // SeedGen classes
    static final String CLIENT_WORLDGEN = "mobius/seedrenderer/dh/ClientWorldgen";
    static final String BIOME_SURFACES = "mobius/seedrenderer/dh/BiomeSurfaces";
    static final String BIOME_TREES = "mobius/seedrenderer/dh/BiomeTrees";
    static final String WORLD_UNLOAD_CLEANUP = "mobius/seedrenderer/dh/WorldUnloadCleanup";
    static final String SEEDGEN_CLIENT = "mobius/seedrenderer/neoforge/SeedGenNeoForge$Client";
    static final String DURABLE_SAVE_GUARD = "mobius/seedrenderer/dh/DurableSaveGuard";
    static final String SEED_WORLD_GEN = "mobius/seedrenderer/dh/SeedWorldGenerator";

    // DH classes
    static final String LOD_RENDERER = "com/seibel/distanthorizons/core/render/renderer/LodRenderer";
    static final String DH_API_RENDER_PROXY = "com/seibel/distanthorizons/core/render/DhApiRenderProxy";
    static final String ATLAS_UPLOAD_HANDLER = "com/seibel/distanthorizons/core/render/DhBlockTextureAtlasUploadHandler";
    static final String BLOCK_RENDER_REGISTRY = "com/seibel/distanthorizons/core/dataObjects/render/textures/BlockRenderRegistry";
    static final String PHANTOM_POOL = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListPool";
    static final String PHANTOM_CHECKOUT = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/PhantomArrayListCheckout";
    static final String TRACKED_SOFT_REF = "com/seibel/distanthorizons/core/util/objects/pooling/PhantomArrayList/OalgoTrackedSoftRef";
    static final String ABSTRACT_TINT_GETTER = "com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter";
    static final String THREAD_WG_PARAMS = "com/seibel/distanthorizons/common/wrappers/worldGeneration/params/ThreadWorldGenParams";
    static final String RATE_LIMITED_TPE = "com/seibel/distanthorizons/core/util/threading/RateLimitedThreadPoolExecutor";
    static final String THREAD_POOL_UTIL = "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil";
    static final String DH_THREAD_FACTORY = "com/seibel/distanthorizons/core/util/threading/DhThreadFactory";
    static final String SHARED_API = "com/seibel/distanthorizons/core/api/internal/SharedApi";
    static final String RELEASE_TASK = "com/seibel/distanthorizons/core/api/internal/OalgoDhMemReleaseTask";
    static final String ABSTRACT_DH_LEVEL = "com/seibel/distanthorizons/core/level/AbstractDhLevel";
    static final String ABSTRACT_DH_REPO = "com/seibel/distanthorizons/core/sql/repo/AbstractDhRepo";
    static final String DH_CLIENT_WORLD = "com/seibel/distanthorizons/core/world/DhClientWorld";
    static final String DH_CLIENT_SERVER_WORLD = "com/seibel/distanthorizons/core/world/DhClientServerWorld";
    static final String ABSTRACT_DH_SERVER_WORLD = "com/seibel/distanthorizons/core/world/AbstractDhServerWorld";

    // Referenced DH/MC/JDK types
    static final String PRIORITY_TASK_PICKER = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker";
    static final String PRIORITY_EXECUTOR = "com/seibel/distanthorizons/core/util/threading/PriorityTaskPicker$Executor";
    static final String BLAZE_META_RENDERER = "com/seibel/distanthorizons/common/render/blaze/BlazeDhMetaRenderer";
    static final String RENDER_THREAD_HANDLER = "com/seibel/distanthorizons/core/render/RenderThreadTaskHandler";
    static final String DELAYED_BEACON_CACHE = "com/seibel/distanthorizons/core/util/delayedSaveCache/DelayedBeaconSaveCache";
    static final String REG_ACCESS_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String HOLDER_PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    static final String VANILLA_REGISTRIES = "net/minecraft/data/registries/VanillaRegistries";
    static final String SERVICES = "mobius/seedrenderer/platform/Services";
    static final String PLATFORM = "mobius/seedrenderer/platform/Platform";

    static final String OBJECT = "java/lang/Object";
    static final String STRING = "java/lang/String";
    static final String BOOLEAN = "java/lang/Boolean";
    static final String THROWABLE = "java/lang/Throwable";
    static final String EXCEPTION = "java/lang/Exception";
    static final String THREAD = "java/lang/Thread";
    static final String RUNNABLE = "java/lang/Runnable";
    static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    static final String SOFT_REF = "java/lang/ref/SoftReference";
    static final String WEAK_REF = "java/lang/ref/WeakReference";
    static final String LIST = "java/util/List";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String LINKED_LIST = "java/util/LinkedList";
    static final String MAP = "java/util/Map";
    static final String HASH_MAP = "java/util/HashMap";
    static final String WEAK_HASH_MAP = "java/util/WeakHashMap";
    static final String COLLECTIONS = "java/util/Collections";
    static final String ITERATOR = "java/util/Iterator";
    static final String STREAM = "java/util/stream/Stream";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String CLQ = "java/util/concurrent/ConcurrentLinkedQueue";
    static final String TPE = "java/util/concurrent/ThreadPoolExecutor";
    static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    static final String ATOMIC_LONG = "java/util/concurrent/atomic/AtomicLong";
    static final String PATH = "java/nio/file/Path";
    static final String FILES = "java/nio/file/Files";
    static final String FILE_SYSTEM = "java/nio/file/FileSystem";
    static final String FILE_SYSTEMS = "java/nio/file/FileSystems";
    static final String LINK_OPTION = "java/nio/file/LinkOption";
    static final String FILE_TIME = "java/nio/file/attribute/FileTime";
    static final String SQL_CONN = "java/sql/Connection";
    static final String SQL_STMT = "java/sql/Statement";
    static final String SQL_META = "java/sql/DatabaseMetaData";
    static final String DRIVER_MGR = "java/sql/DriverManager";

    interface ClassPatcher {
        void patch(ClassNode cn);
    }

    static ClassNode readExpanded(byte[] raw) {
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Check major version <= 69
        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69 on " + cn.name + ": " + major);
        }

        // CheckClassAdapter + BasicVerifier
        ClassNode vcn = new ClassNode(ASM9);
        try {
            new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        } catch (Throwable ex) {
            throw new IllegalStateException("CheckClassAdapter failed on " + cn.name + ": " + ex, ex);
        }
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + name + desc);
        }
        return m;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    static void ensureField(ClassNode cn, int access, String name, String desc) {
        if (!hasField(cn, name, desc)) {
            cn.fields.add(new FieldNode(access, name, desc, null, null));
        }
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode getOrCreateClinit(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
        }
        return clinit;
    }

    static void insertBeforeAllReturns(MethodNode mn, int returnOpcode, java.util.function.Supplier<InsnList> supplier) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == returnOpcode) rets.add(n);
        }
        if (rets.isEmpty()) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: no return opcode " + returnOpcode + " in " + mn.name);
        }
        for (AbstractInsnNode ret : rets) {
            mn.instructions.insertBefore(ret, supplier.get());
        }
    }

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    // =========================================================================
    // Helper class: OalgoDhMemReleaseTask (M-12)
    // =========================================================================
    static byte[] buildReleaseTaskClass() {
        ClassNode cn = new ClassNode(ASM9);
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = RELEASE_TASK;
        cn.superName = OBJECT;
        cn.interfaces.add(RUNNABLE);
        addMarker(cn);
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + RELEASE_TASK + ";", null, null));

        // private <init>()
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, OBJECT, "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // static <clinit>()
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, RELEASE_TASK));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, RELEASE_TASK, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, RELEASE_TASK, "INSTANCE", "L" + RELEASE_TASK + ";"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // public void run() { try { BlazeDhMetaRenderer.oalgo$releaseTextures(); } catch (Throwable ignored) {} }
        MethodNode run = new MethodNode(ACC_PUBLIC, "run", "()V", null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        LabelNode done = new LabelNode();
        run.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, THROWABLE));
        InsnList il = run.instructions;
        il.add(tryStart);
        il.add(new MethodInsnNode(INVOKESTATIC, BLAZE_META_RENDERER, "oalgo$releaseTextures", "()V", false));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, done));
        il.add(catchAll);
        il.add(fNew(new Object[]{RELEASE_TASK}, new Object[]{THROWABLE}));
        il.add(new InsnNode(POP));
        il.add(done);
        il.add(fNew(new Object[]{RELEASE_TASK}, new Object[]{}));
        il.add(new InsnNode(RETURN));
        cn.methods.add(run);

        return writeAndVerify(cn);
    }

    // =========================================================================
    // 1. ClientWorldgen (M-01 + M-07)
    // =========================================================================
    static void patchClientWorldgen(ClassNode cn) {
        // Verify mandatory prior anchors exist
        reqMethod(cn, "oalgo$applyLithostitchedModifiers", "(Lnet/minecraft/core/RegistryAccess;L" + REGISTRY + ";)V");
        MethodNode attempt = reqMethod(cn, "attempt", "(ZZ)L" + REG_ACCESS_FROZEN + ";");
        MethodNode openDataPack = reqMethod(cn, "openDataPack", "(L" + PATH + ";)Lnet/minecraft/server/packs/PackResources;");
        reqMethod(cn, "load", "()L" + REG_ACCESS_FROZEN + ";");

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$cacheRef", "L" + SOFT_REF + ";");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$cachedFingerprint", "J");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$failedFingerprint", "J");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$openZipFs", "L" + THREAD_LOCAL + ";");

        // Init new static fields in <clinit>
        MethodNode clinit = getOrCreateClinit(cn);
        insertBeforeAllReturns(clinit, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cachedFingerprint", "J"));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$failedFingerprint", "J"));
            il.add(new TypeInsnNode(NEW, THREAD_LOCAL));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$openZipFs", "L" + THREAD_LOCAL + ";"));
            return il;
        });

        // Helper: private static void oalgo$beginZipFsScope()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$beginZipFsScope", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$openZipFs", "L" + THREAD_LOCAL + ";"));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "set", "(L" + OBJECT + ";)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Helper: private static FileSystem oalgo$openZipFs(Path) throws IOException
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$openZipFs",
                "(L" + PATH + ";)L" + FILE_SYSTEM + ";", null, new String[]{"java/io/IOException"});
            InsnList il = m.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, FILE_SYSTEMS, "newFileSystem", "(L" + PATH + ";)L" + FILE_SYSTEM + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$openZipFs", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, LIST));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, done));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "add", "(L" + OBJECT + ";)Z", true));
            il.add(new InsnNode(POP));
            il.add(done);
            il.add(fNew(new Object[]{PATH, FILE_SYSTEM, LIST}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }

        // Helper: private static void oalgo$endZipFsScope()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$endZipFsScope", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchT = new LabelNode();
            LabelNode done = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchT, THROWABLE));

            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$openZipFs", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, LIST));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$openZipFs", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, done));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 1));

            il.add(loop);
            il.add(fNew(new Object[]{LIST, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPGE, done));
            il.add(tryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, FILE_SYSTEM));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, tryEnd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FILE_SYSTEM, "close", "()V", false));
            il.add(tryEnd);
            il.add(fNew(new Object[]{LIST, INTEGER}, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, next));
            il.add(catchT);
            il.add(fNew(new Object[]{LIST, INTEGER}, new Object[]{THROWABLE}));
            il.add(new InsnNode(POP));
            il.add(next);
            il.add(fNew(new Object[]{LIST, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(1, 1));
            il.add(new JumpInsnNode(GOTO, loop));

            il.add(done);
            il.add(fNew(new Object[]{LIST}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Redirect FileSystems.newFileSystem(Path) -> oalgo$openZipFs(Path) in openDataPack
        int redirected = 0;
        for (AbstractInsnNode n = openDataPack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && FILE_SYSTEMS.equals(mi.owner)
                    && "newFileSystem".equals(mi.name)
                    && ("(L" + PATH + ";)L" + FILE_SYSTEM + ";").equals(mi.desc)) {
                mi.owner = CLIENT_WORLDGEN;
                mi.name = "oalgo$openZipFs";
                redirected++;
            }
        }
        if (redirected != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 1 FileSystems.newFileSystem in ClientWorldgen.openDataPack, found " + redirected);
        }

        // Wrap attempt(ZZ) with beginZipFsScope / endZipFsScope while preserving ALL existing instructions & anchors
        {
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchAny = new LabelNode();

            InsnList head = new InsnList();
            head.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$beginZipFsScope", "()V", false));
            head.add(tryStart);
            attempt.instructions.insert(head);

            insertBeforeAllReturns(attempt, ARETURN, () -> {
                InsnList il = new InsnList();
                il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$endZipFsScope", "()V", false));
                return il;
            });

            InsnList tail = new InsnList();
            tail.add(tryEnd);
            tail.add(catchAny);
            tail.add(fNew(new Object[]{INTEGER, INTEGER}, new Object[]{THROWABLE}));
            tail.add(new VarInsnNode(ASTORE, 2));
            tail.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$endZipFsScope", "()V", false));
            tail.add(new VarInsnNode(ALOAD, 2));
            tail.add(new InsnNode(ATHROW));
            attempt.instructions.add(tail);
            attempt.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAny, null));
        }

        // Helper: private static long oalgo$datapackFingerprint()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$datapackFingerprint", "()J", null, null);
            InsnList il = m.instructions;
            LabelNode outerTryStart = new LabelNode();
            LabelNode outerTryEnd = new LabelNode();
            LabelNode outerCatch = new LabelNode();
            LabelNode streamTryStart = new LabelNode();
            LabelNode streamTryEnd = new LabelNode();
            LabelNode streamCatch = new LabelNode();
            LabelNode retZero = new LabelNode();
            LabelNode streamClosed = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode loopEnd = new LabelNode();
            LabelNode nameNotNull = new LabelNode();
            LabelNode afterName = new LabelNode();
            LabelNode isFileBranch = new LabelNode();
            LabelNode afterSize = new LabelNode();
            LabelNode notSentinel = new LabelNode();

            m.tryCatchBlocks.add(new TryCatchBlockNode(streamTryStart, streamTryEnd, streamCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(outerTryStart, outerTryEnd, outerCatch, THROWABLE));

            il.add(outerTryStart);
            // Path cfg = Services.platform().configDir();
            il.add(new MethodInsnNode(INVOKESTATIC, SERVICES, "platform", "()L" + PLATFORM + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PLATFORM, "configDir", "()L" + PATH + ";", true));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, retZero));
            // Path parent = cfg.getParent();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "getParent", "()L" + PATH + ";", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, retZero));
            // Path dir = parent.resolve("seedgen-datapacks");
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode("seedgen-datapacks"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "resolve", "(L" + STRING + ";)L" + PATH + ";", true));
            il.add(new VarInsnNode(ASTORE, 2));
            // if (!Files.isDirectory(dir)) return 0L;
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, LINK_OPTION));
            il.add(new MethodInsnNode(INVOKESTATIC, FILES, "isDirectory", "(L" + PATH + ";[L" + LINK_OPTION + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, retZero));

            // Stream<Path> s = Files.list(dir);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, FILES, "list", "(L" + PATH + ";)L" + STREAM + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(streamTryStart);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, STREAM, "sorted", "()L" + STREAM + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, STREAM, "toList", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(streamTryEnd);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, streamClosed));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, STREAM, "close", "()V", true));
            il.add(new JumpInsnNode(GOTO, streamClosed));

            il.add(streamCatch);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM}, new Object[]{THROWABLE}));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 3));
            LabelNode rethrowStream = new LabelNode();
            il.add(new JumpInsnNode(IFNULL, rethrowStream));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, STREAM, "close", "()V", true));
            il.add(rethrowStream);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, TOP, THROWABLE}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ATHROW));

            il.add(streamClosed);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST}, new Object[]{}));
            // long h = -3750763034362895579L;
            il.add(new LdcInsnNode(Long.valueOf(-3750763034362895579L)));
            il.add(new VarInsnNode(LSTORE, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(loop);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPGE, loopEnd));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, PATH));
            il.add(new VarInsnNode(ASTORE, 8));

            // Path fn = p.getFileName();
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "getFileName", "()L" + PATH + ";", true));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNONNULL, nameNotNull));
            il.add(new InsnNode(ICONST_0));
            il.add(new JumpInsnNode(GOTO, afterName));
            il.add(nameNotNull);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER, PATH, PATH}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "toString", "()L" + STRING + ";", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STRING, "hashCode", "()I", false));
            il.add(afterName);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER, PATH, PATH}, new Object[]{INTEGER}));
            il.add(new InsnNode(I2L));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LXOR));
            il.add(new LdcInsnNode(Long.valueOf(1099511628211L)));
            il.add(new InsnNode(LMUL));
            il.add(new VarInsnNode(LSTORE, 5));

            // long sz = Files.isDirectory(p) ? -1L : Files.size(p);
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, LINK_OPTION));
            il.add(new MethodInsnNode(INVOKESTATIC, FILES, "isDirectory", "(L" + PATH + ";[L" + LINK_OPTION + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, isFileBranch));
            il.add(new LdcInsnNode(Long.valueOf(-1L)));
            il.add(new JumpInsnNode(GOTO, afterSize));
            il.add(isFileBranch);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER, PATH, PATH}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, FILES, "size", "(L" + PATH + ";)J", false));
            il.add(afterSize);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER, PATH, PATH}, new Object[]{LONG}));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LXOR));
            il.add(new LdcInsnNode(Long.valueOf(1099511628211L)));
            il.add(new InsnNode(LMUL));
            il.add(new VarInsnNode(LSTORE, 5));

            // long mt = Files.getLastModifiedTime(p).toMillis();
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, LINK_OPTION));
            il.add(new MethodInsnNode(INVOKESTATIC, FILES, "getLastModifiedTime", "(L" + PATH + ";[L" + LINK_OPTION + ";)L" + FILE_TIME + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FILE_TIME, "toMillis", "()J", false));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LXOR));
            il.add(new LdcInsnNode(Long.valueOf(1099511628211L)));
            il.add(new InsnNode(LMUL));
            il.add(new VarInsnNode(LSTORE, 5));

            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, loop));

            il.add(loopEnd);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, notSentinel));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LCONST_1));
            il.add(new InsnNode(LADD));
            il.add(new InsnNode(LRETURN));

            il.add(notSentinel);
            il.add(fNew(new Object[]{PATH, PATH, PATH, STREAM, LIST, LONG, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new InsnNode(LRETURN));

            il.add(retZero);
            il.add(fNew(new Object[]{}, new Object[]{}));
            il.add(new InsnNode(LCONST_0));
            il.add(outerTryEnd);
            il.add(new InsnNode(LRETURN));

            il.add(outerCatch);
            il.add(fNew(new Object[]{}, new Object[]{THROWABLE}));
            il.add(new InsnNode(POP));
            il.add(new LdcInsnNode(Long.valueOf(-1L)));
            il.add(new InsnNode(LRETURN));
            cn.methods.add(m);
        }

        // Helper: public static synchronized void oalgo$clear()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNCHRONIZED, "oalgo$clear", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cacheRef", "L" + SOFT_REF + ";"));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cachedFingerprint", "J"));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$failedFingerprint", "J"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "loaded", "L" + REG_ACCESS_FROZEN + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "stems", "L" + REGISTRY + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "tried", "Z"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "fellBack", "Z"));
            il.add(new MethodInsnNode(INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "dataPackNames", "L" + LIST + ";"));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Helper: private static Object[] oalgo$ensureLoaded()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$ensureLoaded", "()[L" + OBJECT + ";", null, null);
            InsnList il = m.instructions;
            String objArr = "[L" + OBJECT + ";";
            LabelNode fastCheckFail = new LabelNode();
            LabelNode slowPath = new LabelNode();
            LabelNode syncStart = new LabelNode();
            LabelNode syncCheckFail = new LabelNode();
            LabelNode doLoad = new LabelNode();
            LabelNode loadTryStart = new LabelNode();
            LabelNode loadTryEnd = new LabelNode();
            LabelNode loadFinally = new LabelNode();
            LabelNode regIsNull = new LabelNode();
            LabelNode namesNonNull = new LabelNode();
            LabelNode syncCatch = new LabelNode();
            LabelNode syncExit1 = new LabelNode();
            LabelNode syncExit2 = new LabelNode();
            LabelNode syncExit3 = new LabelNode();
            LabelNode syncExit4 = new LabelNode();

            m.tryCatchBlocks.add(new TryCatchBlockNode(loadTryStart, loadTryEnd, loadFinally, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(syncStart, syncExit1, syncCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(syncCheckFail, syncExit2, syncCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(doLoad, syncExit3, syncCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(regIsNull, syncExit4, syncCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(loadFinally, syncCatch, syncCatch, null));

            // 0..1: long fp = oalgo$datapackFingerprint();
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$datapackFingerprint", "()J", false));
            il.add(new VarInsnNode(LSTORE, 0));
            // 2: SoftReference ref = oalgo$cacheRef;
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$cacheRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, fastCheckFail));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, objArr));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, fastCheckFail));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$cachedFingerprint", "J"));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, fastCheckFail));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));

            il.add(fastCheckFail);
            il.add(fNew(new Object[]{LONG, SOFT_REF}, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$failedFingerprint", "J"));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, slowPath));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            // Synchronized slow path: monitor in local 4
            il.add(slowPath);
            il.add(fNew(new Object[]{LONG, SOFT_REF}, new Object[]{}));
            il.add(new LdcInsnNode(Type.getObjectType(CLIENT_WORLDGEN)));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(MONITORENTER));

            il.add(syncStart);
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$cacheRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, syncCheckFail));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, objArr));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, syncCheckFail));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$cachedFingerprint", "J"));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, syncCheckFail));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit1);
            il.add(new InsnNode(ARETURN));

            il.add(syncCheckFail);
            il.add(fNew(new Object[]{LONG, SOFT_REF, TOP, "java/lang/Class"}, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$failedFingerprint", "J"));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFNE, doLoad));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit2);
            il.add(new InsnNode(ARETURN));

            // Reset transient fields and invoke load() inside try/finally clearing loaded+stems
            il.add(doLoad);
            il.add(fNew(new Object[]{LONG, SOFT_REF, TOP, "java/lang/Class"}, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "loaded", "L" + REG_ACCESS_FROZEN + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "stems", "L" + REGISTRY + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "fellBack", "Z"));
            il.add(new MethodInsnNode(INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "dataPackNames", "L" + LIST + ";"));

            il.add(loadTryStart);
            // 5=reg, 6=stems, 7=names, 8=fb
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "load", "()L" + REG_ACCESS_FROZEN + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "stems", "L" + REGISTRY + ";"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "dataPackNames", "L" + LIST + ";"));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "fellBack", "Z"));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(loadTryEnd);
            // finally (normal path): immediately clear strong static fields
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "loaded", "L" + REG_ACCESS_FROZEN + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "stems", "L" + REGISTRY + ";"));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, regIsNull));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNONNULL, namesNonNull));
            il.add(new MethodInsnNode(INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(namesNonNull);
            il.add(fNew(new Object[]{LONG, SOFT_REF, TOP, "java/lang/Class", REG_ACCESS_FROZEN, REGISTRY, LIST, INTEGER}, new Object[]{}));

            // Object[] created = new Object[]{reg, s, names, Boolean.valueOf(fb)};
            il.add(new InsnNode(ICONST_4));
            il.add(new TypeInsnNode(ANEWARRAY, OBJECT));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_2));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_3));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, BOOLEAN, "valueOf", "(Z)L" + BOOLEAN + ";", false));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(new TypeInsnNode(NEW, SOFT_REF));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKESPECIAL, SOFT_REF, "<init>", "(L" + OBJECT + ";)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cacheRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cachedFingerprint", "J"));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$failedFingerprint", "J"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "tried", "Z"));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit3);
            il.add(new InsnNode(ARETURN));

            // reg == null -> cache failure for current fingerprint only
            il.add(regIsNull);
            il.add(fNew(new Object[]{LONG, SOFT_REF, TOP, "java/lang/Class", REG_ACCESS_FROZEN, REGISTRY, LIST, INTEGER}, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cacheRef", "L" + SOFT_REF + ";"));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$cachedFingerprint", "J"));
            il.add(new VarInsnNode(LLOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "oalgo$failedFingerprint", "J"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "tried", "Z"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit4);
            il.add(new InsnNode(ARETURN));

            // finally (exception path of load()): null strong static fields and rethrow
            il.add(loadFinally);
            il.add(fNew(new Object[]{LONG, SOFT_REF, TOP, "java/lang/Class"}, new Object[]{THROWABLE}));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "loaded", "L" + REG_ACCESS_FROZEN + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, CLIENT_WORLDGEN, "stems", "L" + REGISTRY + ";"));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new InsnNode(ATHROW));

            // monitor exit exception handler
            il.add(syncCatch);
            il.add(fNew(new Object[]{LONG, SOFT_REF, TOP, "java/lang/Class"}, new Object[]{THROWABLE}));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new InsnNode(ATHROW));

            cn.methods.add(m);
        }

        // Rewrite get()
        {
            MethodNode m = reqMethod(cn, "get", "()L" + REG_ACCESS_FROZEN + ";");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode isNull = new LabelNode();
            InsnList il = m.instructions;
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$ensureLoaded", "()[L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, isNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, REG_ACCESS_FROZEN));
            il.add(new InsnNode(ARETURN));
            il.add(isNull);
            il.add(fNew(new Object[]{"[L" + OBJECT + ";"}, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }

        // Rewrite dimensions()
        {
            MethodNode m = reqMethod(cn, "dimensions", "()L" + REGISTRY + ";");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode isNull = new LabelNode();
            InsnList il = m.instructions;
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$ensureLoaded", "()[L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, isNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, REGISTRY));
            il.add(new InsnNode(ARETURN));
            il.add(isNull);
            il.add(fNew(new Object[]{"[L" + OBJECT + ";"}, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }

        // Rewrite dataPackNames()
        {
            MethodNode m = reqMethod(cn, "dataPackNames", "()L" + LIST + ";");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode isNull = new LabelNode();
            InsnList il = m.instructions;
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$ensureLoaded", "()[L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, isNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, LIST));
            il.add(new InsnNode(ARETURN));
            il.add(isNull);
            il.add(fNew(new Object[]{"[L" + OBJECT + ";"}, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "dataPackNames", "L" + LIST + ";"));
            il.add(new InsnNode(ARETURN));
        }

        // Rewrite fellBack() — does not trigger load() if called before get()
        {
            MethodNode m = reqMethod(cn, "fellBack", "()Z");
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode fallback = new LabelNode();
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "oalgo$cacheRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, fallback));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, "[L" + OBJECT + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, fallback));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_3));
            il.add(new InsnNode(AALOAD));
            il.add(new TypeInsnNode(CHECKCAST, BOOLEAN));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BOOLEAN, "booleanValue", "()Z", false));
            il.add(new InsnNode(IRETURN));
            il.add(fallback);
            il.add(fNew(new Object[]{SOFT_REF}, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_WORLDGEN, "fellBack", "Z"));
            il.add(new InsnNode(IRETURN));
        }

        addMarker(cn);
    }

    // =========================================================================
    // 2. BiomeSurfaces (M-02)
    // =========================================================================
    static void patchBiomeSurfaces(ClassNode cn) {
        if (!hasField(cn, "read", "L" + MAP + ";")) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing BiomeSurfaces.read");
        }
        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clear", "()V", null, null);
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, MAP, "of", "()L" + MAP + ";", true));
        m.instructions.add(new FieldInsnNode(PUTSTATIC, BIOME_SURFACES, "read", "L" + MAP + ";"));
        m.instructions.add(new InsnNode(RETURN));
        cn.methods.add(m);
        addMarker(cn);
    }

    // =========================================================================
    // 3. BiomeTrees (M-02)
    // =========================================================================
    static void patchBiomeTrees(ClassNode cn) {
        if (!hasField(cn, "read", "L" + MAP + ";") || !hasField(cn, "notGrown", "L" + MAP + ";")) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing BiomeTrees.read/notGrown");
        }
        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clear", "()V", null, null);
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, MAP, "of", "()L" + MAP + ";", true));
        m.instructions.add(new FieldInsnNode(PUTSTATIC, BIOME_TREES, "read", "L" + MAP + ";"));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, MAP, "of", "()L" + MAP + ";", true));
        m.instructions.add(new FieldInsnNode(PUTSTATIC, BIOME_TREES, "notGrown", "L" + MAP + ";"));
        m.instructions.add(new InsnNode(RETURN));
        cn.methods.add(m);
        addMarker(cn);
    }

    // =========================================================================
    // 4. WorldUnloadCleanup (M-02)
    // =========================================================================
    static void patchWorldUnloadCleanup(ClassNode cn) {
        MethodNode m = reqMethod(cn, "onWorldUnload",
            "(Lcom/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiEventParam;)V");
        insertBeforeAllReturns(m, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$clear", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, BIOME_SURFACES, "oalgo$clear", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, BIOME_TREES, "oalgo$clear", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, SEED_WORLD_GEN, "oalgo$clearVanillaRules", "()V", false));
            return il;
        });
        addMarker(cn);
    }

    // =========================================================================
    // 5. SeedGenNeoForge$Client (M-02)
    // =========================================================================
    static void patchSeedGenClient(ClassNode cn) {
        MethodNode m = reqMethod(cn, "oalgo$onLogout",
            "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
        insertBeforeAllReturns(m, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new MethodInsnNode(INVOKESTATIC, CLIENT_WORLDGEN, "oalgo$clear", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, BIOME_SURFACES, "oalgo$clear", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, BIOME_TREES, "oalgo$clear", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, SEED_WORLD_GEN, "oalgo$clearVanillaRules", "()V", false));
            return il;
        });
        addMarker(cn);
    }

    // =========================================================================
    // 6. DurableSaveGuard (M-10)
    // =========================================================================
    static void patchDurableSaveGuard(ClassNode cn) {
        MethodNode ownConn = reqMethod(cn, "ownConnection", "(L" + SQL_CONN + ";)L" + SQL_CONN + ";");
        MethodNode reset = reqMethod(cn, "reset", "()V");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$checkpointUrl", "L" + STRING + ";");

        // In reset(): clear oalgo$checkpointUrl inside synchronized block AND unconditionally before RETURN
        int resetClears = 0;
        for (AbstractInsnNode n = reset.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTSTATIC
                    && DURABLE_SAVE_GUARD.equals(fi.owner)
                    && "checkpointConnection".equals(fi.name)) {
                InsnList il = new InsnList();
                il.add(new InsnNode(ACONST_NULL));
                il.add(new FieldInsnNode(PUTSTATIC, DURABLE_SAVE_GUARD, "oalgo$checkpointUrl", "L" + STRING + ";"));
                reset.instructions.insert(fi, il);
                resetClears++;
            }
        }
        if (resetClears == 0) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing checkpointConnection PUTSTATIC in DurableSaveGuard.reset");
        }
        insertBeforeAllReturns(reset, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, DURABLE_SAVE_GUARD, "oalgo$checkpointUrl", "L" + STRING + ";"));
            return il;
        });

        // Rewrite ownConnection(Connection) with URL tracking + bounded SQLite PRAGMAs
        ownConn.instructions.clear();
        ownConn.tryCatchBlocks.clear();
        ownConn.localVariables = null;
        InsnList il = ownConn.instructions;

        LabelNode urlTryStart = new LabelNode();
        LabelNode urlTryEnd = new LabelNode();
        LabelNode urlCatch = new LabelNode();
        LabelNode fastTryStart = new LabelNode();
        LabelNode fastTryEnd = new LabelNode();
        LabelNode fastCatch = new LabelNode();
        LabelNode slowPath = new LabelNode();
        LabelNode syncStart = new LabelNode();
        LabelNode syncExit1 = new LabelNode();
        LabelNode syncExit2 = new LabelNode();
        LabelNode syncExit3 = new LabelNode();
        LabelNode syncCatch = new LabelNode();
        LabelNode syncFastTryStart = new LabelNode();
        LabelNode syncFastTryEnd = new LabelNode();
        LabelNode syncFastCatch = new LabelNode();
        LabelNode closeOldCheck = new LabelNode();
        LabelNode closeTryStart = new LabelNode();
        LabelNode closeTryEnd = new LabelNode();
        LabelNode closeCatch = new LabelNode();
        LabelNode openNew = new LabelNode();
        LabelNode openTryStart = new LabelNode();
        LabelNode openTryEnd = new LabelNode();
        LabelNode openCatch = new LabelNode();
        LabelNode stmtTryStart = new LabelNode();
        LabelNode stmtTryEnd = new LabelNode();
        LabelNode stmtCatch = new LabelNode();
        LabelNode afterPragma = new LabelNode();
        LabelNode retNull = new LabelNode();

        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(urlTryStart, urlTryEnd, urlCatch, THROWABLE));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(fastTryStart, fastTryEnd, fastCatch, THROWABLE));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(syncFastTryStart, syncFastTryEnd, syncFastCatch, THROWABLE));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(closeTryStart, closeTryEnd, closeCatch, THROWABLE));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(stmtTryStart, stmtTryEnd, stmtCatch, null));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(openTryStart, openTryEnd, openCatch, THROWABLE));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(syncStart, syncExit1, syncCatch, null));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(closeOldCheck, syncExit2, syncCatch, null));
        ownConn.tryCatchBlocks.add(new TryCatchBlockNode(openCatch, syncExit3, syncCatch, null));

        // 0=source, 1=url, 2=existing, 3=monitor, 4=conn, 5=stmt
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, retNull));

        il.add(urlTryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "getMetaData", "()L" + SQL_META + ";", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_META, "getURL", "()L" + STRING + ";", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(urlTryEnd);
        LabelNode gotUrl = new LabelNode();
        il.add(new JumpInsnNode(GOTO, gotUrl));
        il.add(urlCatch);
        il.add(fNew(new Object[]{SQL_CONN}, new Object[]{THROWABLE}));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(gotUrl);
        il.add(fNew(new Object[]{SQL_CONN, STRING}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, retNull));

        // Fast path: existing != null && url.equals(oalgo$checkpointUrl) && !existing.isClosed()
        il.add(new FieldInsnNode(GETSTATIC, DURABLE_SAVE_GUARD, "checkpointConnection", "L" + SQL_CONN + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, slowPath));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, DURABLE_SAVE_GUARD, "oalgo$checkpointUrl", "L" + STRING + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STRING, "equals", "(L" + OBJECT + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, slowPath));
        il.add(fastTryStart);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "isClosed", "()Z", true));
        il.add(new JumpInsnNode(IFNE, fastTryEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        il.add(fastTryEnd);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN}, new Object[]{}));
        il.add(new JumpInsnNode(GOTO, slowPath));
        il.add(fastCatch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN}, new Object[]{THROWABLE}));
        il.add(new InsnNode(POP));

        // Slow synchronized path
        il.add(slowPath);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN}, new Object[]{}));
        il.add(new LdcInsnNode(Type.getObjectType(DURABLE_SAVE_GUARD)));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(MONITORENTER));

        il.add(syncStart);
        il.add(new FieldInsnNode(GETSTATIC, DURABLE_SAVE_GUARD, "checkpointConnection", "L" + SQL_CONN + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, closeOldCheck));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, DURABLE_SAVE_GUARD, "oalgo$checkpointUrl", "L" + STRING + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STRING, "equals", "(L" + OBJECT + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, closeOldCheck));
        il.add(syncFastTryStart);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "isClosed", "()Z", true));
        il.add(new JumpInsnNode(IFNE, syncFastTryEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(syncExit1);
        il.add(new InsnNode(ARETURN));
        il.add(syncFastTryEnd);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{}));
        il.add(new JumpInsnNode(GOTO, closeOldCheck));
        il.add(syncFastCatch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{THROWABLE}));
        il.add(new InsnNode(POP));

        // Close old connection if present
        il.add(closeOldCheck);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, openNew));
        il.add(closeTryStart);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "close", "()V", true));
        il.add(closeTryEnd);
        LabelNode clearOldFields = new LabelNode();
        il.add(new JumpInsnNode(GOTO, clearOldFields));
        il.add(closeCatch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{THROWABLE}));
        il.add(new InsnNode(POP));
        il.add(clearOldFields);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTSTATIC, DURABLE_SAVE_GUARD, "checkpointConnection", "L" + SQL_CONN + ";"));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTSTATIC, DURABLE_SAVE_GUARD, "oalgo$checkpointUrl", "L" + STRING + ";"));

        // Open new bounded connection
        il.add(openNew);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{}));
        il.add(openTryStart);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, DRIVER_MGR, "getConnection", "(L" + STRING + ";)L" + SQL_CONN + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, afterPragma));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_CONN, "createStatement", "()L" + SQL_STMT + ";", true));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(stmtTryStart);
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new LdcInsnNode("PRAGMA cache_size = -512"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new LdcInsnNode("PRAGMA mmap_size = 0"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new LdcInsnNode("PRAGMA busy_timeout = 3000"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "execute", "(L" + STRING + ";)Z", true));
        il.add(new InsnNode(POP));
        il.add(stmtTryEnd);
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, afterPragma));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "close", "()V", true));
        il.add(new JumpInsnNode(GOTO, afterPragma));

        il.add(stmtCatch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class", SQL_CONN, SQL_STMT}, new Object[]{THROWABLE}));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 5));
        LabelNode rethrowStmt = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, rethrowStmt));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SQL_STMT, "close", "()V", true));
        il.add(rethrowStmt);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class", SQL_CONN, SQL_STMT, THROWABLE}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ATHROW));

        il.add(afterPragma);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class", SQL_CONN}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(PUTSTATIC, DURABLE_SAVE_GUARD, "checkpointConnection", "L" + SQL_CONN + ";"));
        il.add(new VarInsnNode(ALOAD, 4));
        LabelNode urlNullBranch = new LabelNode();
        LabelNode setUrlField = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, urlNullBranch));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(GOTO, setUrlField));
        il.add(urlNullBranch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class", SQL_CONN}, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(setUrlField);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class", SQL_CONN}, new Object[]{STRING}));
        il.add(new FieldInsnNode(PUTSTATIC, DURABLE_SAVE_GUARD, "oalgo$checkpointUrl", "L" + STRING + ";"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(openTryEnd);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(syncExit2);
        il.add(new InsnNode(ARETURN));

        il.add(openCatch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{THROWABLE}));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(syncExit3);
        il.add(new InsnNode(ARETURN));

        il.add(syncCatch);
        il.add(fNew(new Object[]{SQL_CONN, STRING, SQL_CONN, "java/lang/Class"}, new Object[]{THROWABLE}));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ATHROW));

        il.add(retNull);
        il.add(fNew(new Object[]{SQL_CONN}, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        addMarker(cn);
    }

    // =========================================================================
    // 7. SeedWorldGenerator (M-13)
    // =========================================================================
    static void patchSeedWorldGenerator(ClassNode cn) {
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$vanillaRulesRef", "L" + SOFT_REF + ";");

        // Replace VanillaRegistries.createWorldLookup() before PUTSTATIC VANILLA_RULES with ACONST_NULL
        int clinitPatched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && VANILLA_REGISTRIES.equals(mi.owner)
                    && "createWorldLookup".equals(mi.name)
                    && ("()L" + HOLDER_PROVIDER + ";").equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi.getNext());
                if (next instanceof FieldInsnNode fi
                        && fi.getOpcode() == PUTSTATIC
                        && SEED_WORLD_GEN.equals(fi.owner)
                        && "VANILLA_RULES".equals(fi.name)) {
                    clinit.instructions.set(mi, new InsnNode(ACONST_NULL));
                    clinitPatched++;
                }
            }
        }
        if (clinitPatched != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 1 VANILLA_RULES init in SeedWorldGenerator.<clinit>, got " + clinitPatched);
        }

        // Redirect GETSTATIC VANILLA_RULES -> INVOKESTATIC oalgo$getVanillaRules()
        int readsPatched = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == GETSTATIC
                        && SEED_WORLD_GEN.equals(fi.owner)
                        && "VANILLA_RULES".equals(fi.name)
                        && ("L" + HOLDER_PROVIDER + ";").equals(fi.desc)) {
                    m.instructions.set(fi, new MethodInsnNode(
                        INVOKESTATIC, SEED_WORLD_GEN, "oalgo$getVanillaRules", "()L" + HOLDER_PROVIDER + ";", false));
                    readsPatched++;
                }
            }
        }
        if (readsPatched < 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected >=1 VANILLA_RULES read in SeedWorldGenerator, got " + readsPatched);
        }

        // private static HolderLookup$Provider oalgo$getVanillaRules()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getVanillaRules",
                "()L" + HOLDER_PROVIDER + ";", null, null);
            InsnList il = m.instructions;
            LabelNode slow = new LabelNode();
            LabelNode syncStart = new LabelNode();
            LabelNode syncBuild = new LabelNode();
            LabelNode syncExit1 = new LabelNode();
            LabelNode syncExit2 = new LabelNode();
            LabelNode syncCatch = new LabelNode();

            m.tryCatchBlocks.add(new TryCatchBlockNode(syncStart, syncExit1, syncCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(syncBuild, syncExit2, syncCatch, null));

            il.add(new FieldInsnNode(GETSTATIC, SEED_WORLD_GEN, "oalgo$vanillaRulesRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, slow));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, HOLDER_PROVIDER));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, slow));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(slow);
            il.add(fNew(new Object[]{SOFT_REF}, new Object[]{}));
            il.add(new LdcInsnNode(Type.getObjectType(SEED_WORLD_GEN)));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(MONITORENTER));

            il.add(syncStart);
            il.add(new FieldInsnNode(GETSTATIC, SEED_WORLD_GEN, "oalgo$vanillaRulesRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, syncBuild));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, HOLDER_PROVIDER));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, syncBuild));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit1);
            il.add(new InsnNode(ARETURN));

            il.add(syncBuild);
            il.add(fNew(new Object[]{SOFT_REF, TOP, "java/lang/Class"}, new Object[]{}));
            il.add(new MethodInsnNode(INVOKESTATIC, VANILLA_REGISTRIES, "createWorldLookup", "()L" + HOLDER_PROVIDER + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new TypeInsnNode(NEW, SOFT_REF));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, SOFT_REF, "<init>", "(L" + OBJECT + ";)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, SEED_WORLD_GEN, "oalgo$vanillaRulesRef", "L" + SOFT_REF + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit2);
            il.add(new InsnNode(ARETURN));

            il.add(syncCatch);
            il.add(fNew(new Object[]{SOFT_REF, TOP, "java/lang/Class"}, new Object[]{THROWABLE}));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ATHROW));
            cn.methods.add(m);
        }

        // public static void oalgo$clearVanillaRules()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearVanillaRules", "()V", null, null);
            m.instructions.add(new InsnNode(ACONST_NULL));
            m.instructions.add(new FieldInsnNode(PUTSTATIC, SEED_WORLD_GEN, "oalgo$vanillaRulesRef", "L" + SOFT_REF + ";"));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // =========================================================================
    // 8. LodRenderer (M-03)
    // =========================================================================
    static void patchLodRenderer(ClassNode cn) {
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        MethodNode renderTerrain = reqMethod(cn, "renderTerrain",
            "(Lcom/seibel/distanthorizons/core/render/RenderParam;Lcom/seibel/distanthorizons/core/wrapperInterfaces/minecraft/IProfilerWrapper;Z)V");

        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$uploadHandlerByRenderDef", "L" + MAP + ";");

        insertBeforeAllReturns(clinit, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new TypeInsnNode(NEW, WEAK_HASH_MAP));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, WEAK_HASH_MAP, "<init>", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "synchronizedMap", "(L" + MAP + ";)L" + MAP + ";", false));
            il.add(new FieldInsnNode(PUTSTATIC, LOD_RENDERER, "oalgo$uploadHandlerByRenderDef", "L" + MAP + ";"));
            return il;
        });

        // Redirect TEXTURE_UPLOAD_HANDLER_BY_RENDER_DEF HashMap.get/put -> oalgo$uploadHandlerByRenderDef Map.get/put
        int getPatched = 0;
        int putPatched = 0;
        for (AbstractInsnNode n = renderTerrain.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && LOD_RENDERER.equals(fi.owner)
                    && "TEXTURE_UPLOAD_HANDLER_BY_RENDER_DEF".equals(fi.name)
                    && ("L" + HASH_MAP + ";").equals(fi.desc)) {
                fi.name = "oalgo$uploadHandlerByRenderDef";
                fi.desc = "L" + MAP + ";";
                // Find the corresponding HashMap.get or HashMap.put shortly after
                AbstractInsnNode cur = fi.getNext();
                for (int steps = 0; cur != null && steps < 10; steps++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi && HASH_MAP.equals(mi.owner)) {
                        if ("get".equals(mi.name) && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                            mi.setOpcode(INVOKEINTERFACE);
                            mi.owner = MAP;
                            mi.itf = true;
                            getPatched++;
                            break;
                        } else if ("put".equals(mi.name) && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                            mi.setOpcode(INVOKEINTERFACE);
                            mi.owner = MAP;
                            mi.itf = true;
                            putPatched++;
                            break;
                        }
                    }
                }
            }
        }
        if (getPatched != 1 || putPatched != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: LodRenderer.renderTerrain expected 1 get + 1 put, got get=" + getPatched + " put=" + putPatched);
        }

        // public static void oalgo$clearTextureUploadHandlers()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearTextureUploadHandlers", "()V", null, null);
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, LOD_RENDERER, "oalgo$uploadHandlerByRenderDef", "L" + MAP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "clear", "()V", true));
            il.add(new FieldInsnNode(GETSTATIC, LOD_RENDERER, "TEXTURE_UPLOAD_HANDLER_BY_RENDER_DEF", "L" + HASH_MAP + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_MAP, "clear", "()V", false));
            il.add(new FieldInsnNode(GETSTATIC, BLOCK_RENDER_REGISTRY, "INSTANCE", "L" + BLOCK_RENDER_REGISTRY + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_RENDER_REGISTRY, "resetPendingUploads", "()V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // =========================================================================
    // 9. DhApiRenderProxy (M-03 Site 2)
    // =========================================================================
    static void patchDhApiRenderProxy(ClassNode cn) {
        MethodNode m = reqMethod(cn, "reloadRenderDataCache", "(Z)Lcom/seibel/distanthorizons/api/objects/DhApiResult;");
        int patched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && BLOCK_RENDER_REGISTRY.equals(mi.owner)
                    && "clear".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                m.instructions.insert(mi, new MethodInsnNode(
                    INVOKESTATIC, LOD_RENDERER, "oalgo$clearTextureUploadHandlers", "()V", false));
                patched++;
                break;
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing BlockRenderRegistry.clear() in DhApiRenderProxy.reloadRenderDataCache");
        }
        addMarker(cn);
    }

    // =========================================================================
    // 10. DhBlockTextureAtlasUploadHandler (M-03 defense-in-depth)
    // =========================================================================
    static void patchAtlasUploadHandler(ClassNode cn) {
        MethodNode m = reqMethod(cn, "uploadPendingTiles", "()V");
        // Insert right after: int tileCount = BlockRenderRegistry.INSTANCE.getTileCount(); (ISTORE 1)
        VarInsnNode storeTileCount = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && BLOCK_RENDER_REGISTRY.equals(mi.owner)
                    && "getTileCount".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == ISTORE) {
                    storeTileCount = vi;
                    break;
                }
            }
        }
        if (storeTileCount == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing getTileCount() ISTORE in DhBlockTextureAtlasUploadHandler.uploadPendingTiles");
        }
        int tileVar = storeTileCount.var;
        LabelNode skipReset = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ILOAD, tileVar));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, ATLAS_UPLOAD_HANDLER, "uploadedTileCount", "I"));
        il.add(new JumpInsnNode(IF_ICMPGE, skipReset));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new FieldInsnNode(PUTFIELD, ATLAS_UPLOAD_HANDLER, "uploadedTileCount", "I"));
        il.add(new FieldInsnNode(GETSTATIC, BLOCK_RENDER_REGISTRY, "INSTANCE", "L" + BLOCK_RENDER_REGISTRY + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_RENDER_REGISTRY, "resetPendingUploads", "()V", false));
        il.add(skipReset);
        il.add(fNew(new Object[]{ATLAS_UPLOAD_HANDLER, INTEGER}, new Object[]{}));
        m.instructions.insert(storeTileCount, il);
        addMarker(cn);
    }

    // =========================================================================
    // 11. PhantomArrayListPool (M-04)
    // =========================================================================
    static void patchPhantomArrayListPool(ClassNode cn) {
        // Verify prior patcher anchors exist
        if (!hasField(cn, "oalgo$dhDirectMemPoolCapV1", "Z") || !hasField(cn, "oalgo$s70DhMem", "Z")) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing prior pool cap markers on PhantomArrayListPool");
        }
        MethodNode loopMethod = reqMethod(cn, "runPhantomReferenceCleanupLoop", "()V");
        reqMethod(cn, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";");
        reqMethod(cn, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V");
        reqMethod(cn, "oalgo$poolSize", "(L" + ARRAY_LIST + ";)I");
        reqMethod(cn, "oalgo$poolGet", "(L" + ARRAY_LIST + ";I)L" + OBJECT + ";");

        // Add private void oalgo$sweepClearedSoftRefs()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "oalgo$sweepClearedSoftRefs", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode loop = new LabelNode();
            LabelNode done = new LabelNode();
            LabelNode deadRef = new LabelNode();
            LabelNode countOk = new LabelNode();
            LabelNode next = new LabelNode();

            // 0=this, 1=q, 2=limit, 3=i, 4=obj, 5=ref, 6=tracked, 7..8=bytes
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "pooledCheckoutsRefs", "L" + CLQ + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));

            il.add(loop);
            il.add(fNew(new Object[]{PHANTOM_POOL, CLQ, INTEGER, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, done));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "poll", "()L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, done));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(CHECKCAST, SOFT_REF));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new JumpInsnNode(IFNULL, deadRef));
            // Live ref -> offer back
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CLQ, "offer", "(L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, next));

            // Cleared SoftReference -> release pooledCount + per-pool & global direct bytes
            il.add(deadRef);
            il.add(fNew(new Object[]{PHANTOM_POOL, CLQ, INTEGER, INTEGER, OBJECT, SOFT_REF}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new JumpInsnNode(IFGE, countOk));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledCount", "L" + ATOMIC_INT + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));

            il.add(countOk);
            il.add(fNew(new Object[]{PHANTOM_POOL, CLQ, INTEGER, INTEGER, OBJECT, SOFT_REF}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(INSTANCEOF, TRACKED_SOFT_REF));
            il.add(new JumpInsnNode(IFEQ, next));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(CHECKCAST, TRACKED_SOFT_REF));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TRACKED_SOFT_REF, "takeTrackedBytes", "()J", false));
            il.add(new VarInsnNode(LSTORE, 7));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            LabelNode markOut = new LabelNode();
            il.add(new JumpInsnNode(IFLE, markOut));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PHANTOM_POOL, "oalgo$pooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, PHANTOM_POOL, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V", false));
            il.add(new FieldInsnNode(GETSTATIC, PHANTOM_POOL, "oalgo$globalPooledDirectBytes", "L" + ATOMIC_LONG + ";"));
            il.add(new VarInsnNode(LLOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, PHANTOM_POOL, "oalgo$releaseBytes", "(L" + ATOMIC_LONG + ";J)V", false));
            il.add(markOut);
            il.add(fNew(new Object[]{PHANTOM_POOL, CLQ, INTEGER, INTEGER, OBJECT, SOFT_REF, TRACKED_SOFT_REF, LONG}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TRACKED_SOFT_REF, "markCheckedOut", "()V", false));

            il.add(next);
            il.add(fNew(new Object[]{PHANTOM_POOL, CLQ, INTEGER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, loop));

            il.add(done);
            il.add(fNew(new Object[]{PHANTOM_POOL, CLQ, INTEGER, INTEGER}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Wire pool.oalgo$sweepClearedSoftRefs() right before oalgo$maybeRecalcDebug(pool) in runPhantomReferenceCleanupLoop()
        int wired = 0;
        for (AbstractInsnNode n = loopMethod.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && PHANTOM_POOL.equals(mi.owner)
                    && "oalgo$maybeRecalcDebug".equals(mi.name)
                    && ("(L" + PHANTOM_POOL + ";)V").equals(mi.desc)) {
                InsnList call = new InsnList();
                call.add(new InsnNode(DUP));
                call.add(new MethodInsnNode(INVOKESPECIAL, PHANTOM_POOL, "oalgo$sweepClearedSoftRefs", "()V", false));
                loopMethod.instructions.insertBefore(mi, call);
                wired++;
                break;
            }
        }
        if (wired != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing oalgo$maybeRecalcDebug call in PhantomArrayListPool.runPhantomReferenceCleanupLoop");
        }

        // Add public static void oalgo$drainAllPools()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$drainAllPools", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode outerLoop = new LabelNode();
            LabelNode outerNext = new LabelNode();
            LabelNode outerDone = new LabelNode();
            LabelNode innerLoop = new LabelNode();
            LabelNode clearRef = new LabelNode();

            // 0=count, 1=i, 2=pool, 3=obj, 4=sr, 5=co
            il.add(new FieldInsnNode(GETSTATIC, PHANTOM_POOL, "POOL_LIST", "L" + ARRAY_LIST + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, PHANTOM_POOL, "oalgo$poolSize", "(L" + ARRAY_LIST + ";)I", false));
            il.add(new VarInsnNode(ISTORE, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 1));

            il.add(outerLoop);
            il.add(fNew(new Object[]{INTEGER, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new JumpInsnNode(IF_ICMPGE, outerDone));
            il.add(new FieldInsnNode(GETSTATIC, PHANTOM_POOL, "POOL_LIST", "L" + ARRAY_LIST + ";"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, PHANTOM_POOL, "oalgo$poolGet", "(L" + ARRAY_LIST + ";I)L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, PHANTOM_POOL));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, outerNext));

            il.add(innerLoop);
            il.add(fNew(new Object[]{INTEGER, INTEGER, PHANTOM_POOL}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, PHANTOM_POOL, "oalgo$pollCheckoutRef", "()L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, outerNext));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(INSTANCEOF, SOFT_REF));
            il.add(new JumpInsnNode(IFEQ, innerLoop));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(CHECKCAST, SOFT_REF));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(INSTANCEOF, PHANTOM_CHECKOUT));
            il.add(new JumpInsnNode(IFEQ, clearRef));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(CHECKCAST, PHANTOM_CHECKOUT));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PHANTOM_CHECKOUT, "oalgo$clearDirectBuffers", "()V", false));
            il.add(clearRef);
            il.add(fNew(new Object[]{INTEGER, INTEGER, PHANTOM_POOL, OBJECT, SOFT_REF, OBJECT}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SOFT_REF, "clear", "()V", false));
            il.add(new JumpInsnNode(GOTO, innerLoop));

            il.add(outerNext);
            il.add(fNew(new Object[]{INTEGER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(1, 1));
            il.add(new JumpInsnNode(GOTO, outerLoop));

            il.add(outerDone);
            il.add(fNew(new Object[]{INTEGER, INTEGER}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // =========================================================================
    // 12. AbstractDhTintGetter (M-05)
    // =========================================================================
    static void patchAbstractDhTintGetter(ClassNode cn) {
        if (!hasField(cn, "BIOME_BY_RESOURCE_STRING", "L" + CHM + ";")) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing BIOME_BY_RESOURCE_STRING in AbstractDhTintGetter");
        }
        MethodNode clear = reqMethod(cn, "clear", "()V");
        insertBeforeAllReturns(clear, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new FieldInsnNode(GETSTATIC, ABSTRACT_TINT_GETTER, "BIOME_BY_RESOURCE_STRING", "L" + CHM + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            return il;
        });
        addMarker(cn);
    }

    // =========================================================================
    // 13. ThreadWorldGenParams (M-06)
    // =========================================================================
    static void patchThreadWorldGenParams(ClassNode cn) {
        MethodNode ctor = reqMethod(cn, "<init>",
            "(Lcom/seibel/distanthorizons/common/wrappers/worldGeneration/params/GlobalWorldGenParams;)V");
        ensureField(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$worldEpoch", "I");
        ensureField(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$createdEpoch", "I");

        insertBeforeAllReturns(ctor, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, THREAD_WG_PARAMS, "oalgo$worldEpoch", "I"));
            il.add(new FieldInsnNode(PUTFIELD, THREAD_WG_PARAMS, "oalgo$createdEpoch", "I"));
            return il;
        });

        // public static void oalgo$bumpEpoch()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$bumpEpoch", "()V", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, THREAD_WG_PARAMS, "oalgo$worldEpoch", "I"));
            m.instructions.add(new InsnNode(ICONST_1));
            m.instructions.add(new InsnNode(IADD));
            m.instructions.add(new FieldInsnNode(PUTSTATIC, THREAD_WG_PARAMS, "oalgo$worldEpoch", "I"));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void oalgo$clearCurrentThread()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearCurrentThread", "()V", null, null);
            m.instructions.add(new FieldInsnNode(GETSTATIC, THREAD_WG_PARAMS, "LOCAL_PARAM_REF", "L" + THREAD_LOCAL + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // public static void oalgo$clearIfStale()
        {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$clearIfStale", "()V", null, null);
            LabelNode done = new LabelNode();
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, THREAD_WG_PARAMS, "LOCAL_PARAM_REF", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "get", "()L" + OBJECT + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, THREAD_WG_PARAMS));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, THREAD_WG_PARAMS, "oalgo$createdEpoch", "I"));
            il.add(new FieldInsnNode(GETSTATIC, THREAD_WG_PARAMS, "oalgo$worldEpoch", "I"));
            il.add(new JumpInsnNode(IF_ICMPEQ, done));
            il.add(new FieldInsnNode(GETSTATIC, THREAD_WG_PARAMS, "LOCAL_PARAM_REF", "L" + THREAD_LOCAL + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
            il.add(done);
            il.add(fNew(new Object[]{THREAD_WG_PARAMS}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // =========================================================================
    // 14. RateLimitedThreadPoolExecutor (M-06)
    // =========================================================================
    static void patchRateLimitedTpe(ClassNode cn) {
        // Verify prior anchors
        reqMethod(cn, "oalgo$afterExecuteImpl", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V");
        MethodNode after = reqMethod(cn, "afterExecute", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V");

        after.instructions.clear();
        after.tryCatchBlocks.clear();
        after.localVariables = null;
        InsnList il = after.instructions;
        LabelNode notShutdown = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        after.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RATE_LIMITED_TPE, "isShutdown", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, notShutdown));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, RATE_LIMITED_TPE, "runStartTime", "L" + THREAD_LOCAL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, THREAD_WG_PARAMS, "oalgo$clearCurrentThread", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, TPE, "afterExecute", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V", false));
        il.add(new InsnNode(RETURN));

        il.add(notShutdown);
        il.add(fNew(new Object[]{RATE_LIMITED_TPE, RUNNABLE, THROWABLE}, new Object[]{}));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, RATE_LIMITED_TPE, "oalgo$afterExecuteImpl", "(L" + RUNNABLE + ";L" + THROWABLE + ";)V", false));
        il.add(tryEnd);
        il.add(new MethodInsnNode(INVOKESTATIC, THREAD_WG_PARAMS, "oalgo$clearIfStale", "()V", false));
        il.add(new InsnNode(RETURN));

        il.add(catchAll);
        il.add(fNew(new Object[]{RATE_LIMITED_TPE, RUNNABLE, THROWABLE}, new Object[]{THROWABLE}));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, THREAD_WG_PARAMS, "oalgo$clearIfStale", "()V", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ATHROW));

        addMarker(cn);
    }

    // =========================================================================
    // 15. ThreadPoolUtil (M-08)
    // =========================================================================
    static void patchThreadPoolUtil(ClassNode cn) {
        // Verify prior anchors
        reqMethod(cn, "oalgo$shutdownOldNettyPool", "()V");
        MethodNode shutdown = reqMethod(cn, "shutdownThreadPools", "()V");

        shutdown.instructions.clear();
        shutdown.tryCatchBlocks.clear();
        shutdown.localVariables = null;
        InsnList il = shutdown.instructions;

        // 1. networkClientHandlerThreadPool
        LabelNode afterNetty = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "networkClientHandlerThreadPool", "L" + TPE + ";"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTSTATIC, THREAD_POOL_UTIL, "networkClientHandlerThreadPool", "L" + TPE + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, afterNetty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdownNow", "()L" + LIST + ";", false));
        il.add(new InsnNode(POP));
        il.add(afterNetty);
        il.add(fNew(new Object[]{TPE}, new Object[]{}));

        // 2. taskPicker
        LabelNode afterPicker = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "taskPicker", "L" + PRIORITY_TASK_PICKER + ";"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTSTATIC, THREAD_POOL_UTIL, "taskPicker", "L" + PRIORITY_TASK_PICKER + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, afterPicker));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PRIORITY_TASK_PICKER, "shutdownNow", "()V", false));
        il.add(afterPicker);
        il.add(fNew(new Object[]{TPE, PRIORITY_TASK_PICKER}, new Object[]{}));

        // 3. All 6 PriorityTaskPicker$Executor static fields: clearQueue() + null
        String[] ptpFields = {
            "fileHandlerThreadPool",
            "renderSectionLoadThreadPool",
            "updatePropagatorThreadPool",
            "worldGenThreadPool",
            "networkCompressionThreadPool",
            "chunkToLodBuilderThreadPool"
        };
        for (String f : ptpFields) {
            LabelNode nextF = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, f, "L" + PRIORITY_EXECUTOR + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, THREAD_POOL_UTIL, f, "L" + PRIORITY_EXECUTOR + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, nextF));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PRIORITY_EXECUTOR, "clearQueue", "()V", false));
            il.add(nextF);
            il.add(fNew(new Object[]{TPE, PRIORITY_TASK_PICKER, PRIORITY_EXECUTOR}, new Object[]{}));
        }

        // 4. beaconCullingThreadPool -> shutdownNow() + null
        LabelNode afterBeacon = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "beaconCullingThreadPool", "L" + TPE + ";"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTSTATIC, THREAD_POOL_UTIL, "beaconCullingThreadPool", "L" + TPE + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, afterBeacon));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdownNow", "()L" + LIST + ";", false));
        il.add(new InsnNode(POP));
        il.add(afterBeacon);
        il.add(fNew(new Object[]{TPE, PRIORITY_TASK_PICKER, PRIORITY_EXECUTOR}, new Object[]{}));

        // 5. fullDataMigrationThreadPool -> shutdownNow() + null
        LabelNode afterMig = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, THREAD_POOL_UTIL, "fullDataMigrationThreadPool", "L" + TPE + ";"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTSTATIC, THREAD_POOL_UTIL, "fullDataMigrationThreadPool", "L" + TPE + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, afterMig));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TPE, "shutdownNow", "()L" + LIST + ";", false));
        il.add(new InsnNode(POP));
        il.add(afterMig);
        il.add(fNew(new Object[]{TPE, PRIORITY_TASK_PICKER, PRIORITY_EXECUTOR}, new Object[]{}));
        il.add(new InsnNode(RETURN));

        addMarker(cn);
    }

    // =========================================================================
    // 16. DhThreadFactory (M-09)
    // =========================================================================
    static void patchDhThreadFactory(ClassNode cn) {
        MethodNode ctor = reqMethod(cn, "<init>", "(L" + STRING + ";IZ)V");
        MethodNode newThread = reqMethod(cn, "newThread", "(L" + RUNNABLE + ";)L" + THREAD + ";");
        MethodNode dump = reqMethod(cn, "dumpAllThreadStacks", "()V");

        // 1. Force isDaemon = true in <init> (replace ILOAD 3 before PUTFIELD isDaemon:Z with ICONST_1)
        int daemonPatched = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTFIELD
                    && DH_THREAD_FACTORY.equals(fi.owner)
                    && "isDaemon".equals(fi.name)
                    && "Z".equals(fi.desc)) {
                AbstractInsnNode prev = fi.getPrevious();
                while (prev != null && isMeta(prev)) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 3) {
                    ctor.instructions.set(vi, new InsnNode(ICONST_1));
                    daemonPatched++;
                }
            }
        }
        if (daemonPatched != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 1 isDaemon init in DhThreadFactory.<init>, got " + daemonPatched);
        }

        // 2. Add private void oalgo$trackThread(Thread) synchronized on this.threads + pruning dead WeakRefs
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "oalgo$trackThread", "(L" + THREAD + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode syncStart = new LabelNode();
            LabelNode syncExit = new LabelNode();
            LabelNode syncCatch = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode removeIt = new LabelNode();
            LabelNode loopDone = new LabelNode();

            m.tryCatchBlocks.add(new TryCatchBlockNode(syncStart, syncExit, syncCatch, null));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, DH_THREAD_FACTORY, "threads", "L" + LINKED_LIST + ";"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(MONITORENTER));

            il.add(syncStart);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LINKED_LIST, "iterator", "()L" + ITERATOR + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(loop);
            il.add(fNew(new Object[]{DH_THREAD_FACTORY, THREAD, LINKED_LIST, ITERATOR}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, loopDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()L" + OBJECT + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, WEAK_REF));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, removeIt));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WEAK_REF, "get", "()L" + OBJECT + ";", false));
            il.add(new JumpInsnNode(IFNONNULL, loop));
            il.add(removeIt);
            il.add(fNew(new Object[]{DH_THREAD_FACTORY, THREAD, LINKED_LIST, ITERATOR, WEAK_REF}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, loop));

            il.add(loopDone);
            il.add(fNew(new Object[]{DH_THREAD_FACTORY, THREAD, LINKED_LIST, ITERATOR}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(NEW, WEAK_REF));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, WEAK_REF, "<init>", "(L" + OBJECT + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LINKED_LIST, "add", "(L" + OBJECT + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(syncExit);
            il.add(new InsnNode(RETURN));

            il.add(syncCatch);
            il.add(fNew(new Object[]{DH_THREAD_FACTORY, THREAD, LINKED_LIST}, new Object[]{THROWABLE}));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ATHROW));
            cn.methods.add(m);
        }

        // 3. In newThread(): replace this.threads.add(new WeakReference(t)); with this.oalgo$trackThread(t);
        AbstractInsnNode seqStart = null;
        AbstractInsnNode seqEnd = null;
        for (AbstractInsnNode n = newThread.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETFIELD
                    && DH_THREAD_FACTORY.equals(fi.owner)
                    && "threads".equals(fi.name)) {
                AbstractInsnNode prev = fi.getPrevious();
                while (prev != null && isMeta(prev)) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                    AbstractInsnNode cur = fi.getNext();
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode mi
                                && LINKED_LIST.equals(mi.owner)
                                && "add".equals(mi.name)) {
                            AbstractInsnNode pop = nextReal(mi.getNext());
                            if (pop != null && pop.getOpcode() == POP) {
                                seqStart = vi;
                                seqEnd = pop;
                            }
                            break;
                        }
                        cur = cur.getNext();
                    }
                }
            }
        }
        if (seqStart == null || seqEnd == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing threads.add(new WeakReference(t)) in DhThreadFactory.newThread");
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new VarInsnNode(ALOAD, 2));
        rep.add(new MethodInsnNode(INVOKESPECIAL, DH_THREAD_FACTORY, "oalgo$trackThread", "(L" + THREAD + ";)V", false));
        newThread.instructions.insertBefore(seqStart, rep);
        AbstractInsnNode cur = seqStart;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            newThread.instructions.remove(cur);
            if (cur == seqEnd) break;
            cur = nxt;
        }

        // 4. Synchronize dumpAllThreadStacks() on this.threads by delegating via oalgo$dumpAllThreadStacksImpl()
        dump.name = "oalgo$dumpAllThreadStacksImpl";
        dump.access = ACC_PRIVATE;
        MethodNode wrapper = new MethodNode(ACC_PUBLIC, "dumpAllThreadStacks", "()V", null, null);
        InsnList wil = wrapper.instructions;
        LabelNode ws = new LabelNode();
        LabelNode we = new LabelNode();
        LabelNode wc = new LabelNode();
        wrapper.tryCatchBlocks.add(new TryCatchBlockNode(ws, we, wc, null));
        wil.add(new VarInsnNode(ALOAD, 0));
        wil.add(new FieldInsnNode(GETFIELD, DH_THREAD_FACTORY, "threads", "L" + LINKED_LIST + ";"));
        wil.add(new InsnNode(DUP));
        wil.add(new VarInsnNode(ASTORE, 1));
        wil.add(new InsnNode(MONITORENTER));
        wil.add(ws);
        wil.add(new VarInsnNode(ALOAD, 0));
        wil.add(new MethodInsnNode(INVOKESPECIAL, DH_THREAD_FACTORY, "oalgo$dumpAllThreadStacksImpl", "()V", false));
        wil.add(new VarInsnNode(ALOAD, 1));
        wil.add(new InsnNode(MONITOREXIT));
        wil.add(we);
        wil.add(new InsnNode(RETURN));
        wil.add(wc);
        wil.add(fNew(new Object[]{DH_THREAD_FACTORY, LINKED_LIST}, new Object[]{THROWABLE}));
        wil.add(new VarInsnNode(ASTORE, 2));
        wil.add(new VarInsnNode(ALOAD, 1));
        wil.add(new InsnNode(MONITOREXIT));
        wil.add(new VarInsnNode(ALOAD, 2));
        wil.add(new InsnNode(ATHROW));
        cn.methods.add(wrapper);

        addMarker(cn);
    }

    // =========================================================================
    // 17. SharedApi (M-03, M-04, M-06, M-12)
    // =========================================================================
    static void patchSharedApi(ClassNode cn) {
        MethodNode setWorld = reqMethod(cn, "setDhWorld", "(Lcom/seibel/distanthorizons/core/world/AbstractDhWorld;)V");

        // Add private static void oalgo$onWorldCleanup(boolean isClientRender)
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$onWorldCleanup", "(Z)V", null, null);
            InsnList il = m.instructions;
            LabelNode done = new LabelNode();
            LabelNode t1s = new LabelNode(), t1e = new LabelNode(), t1c = new LabelNode(), a1 = new LabelNode();
            LabelNode t2s = new LabelNode(), t2e = new LabelNode(), t2c = new LabelNode(), a2 = new LabelNode();
            LabelNode t3s = new LabelNode(), t3e = new LabelNode(), t3c = new LabelNode();

            m.tryCatchBlocks.add(new TryCatchBlockNode(t1s, t1e, t1c, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(t2s, t2e, t2c, THROWABLE));
            m.tryCatchBlocks.add(new TryCatchBlockNode(t3s, t3e, t3c, THROWABLE));

            // Always (client + dedicated server): bump worldgen epoch & drain PhantomArrayListPools
            il.add(new MethodInsnNode(INVOKESTATIC, THREAD_WG_PARAMS, "oalgo$bumpEpoch", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, PHANTOM_POOL, "oalgo$drainAllPools", "()V", false));

            // Client-only render cleanup (never touches client classes when MC_RENDER == null on dedicated server!)
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new JumpInsnNode(IFEQ, done));

            il.add(t1s);
            il.add(new MethodInsnNode(INVOKESTATIC, LOD_RENDERER, "oalgo$clearTextureUploadHandlers", "()V", false));
            il.add(t1e);
            il.add(new JumpInsnNode(GOTO, a1));
            il.add(t1c);
            il.add(fNew(new Object[]{INTEGER}, new Object[]{THROWABLE}));
            il.add(new InsnNode(POP));

            il.add(a1);
            il.add(fNew(new Object[]{INTEGER}, new Object[]{}));
            il.add(t2s);
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTSTATIC, DH_API_RENDER_PROXY, "activeBlazeDhBlockRatioAtlasTextureWrapper",
                "Lcom/seibel/distanthorizons/api/interfaces/render/IDhApiBlazeTextureWrapper;"));
            il.add(t2e);
            il.add(new JumpInsnNode(GOTO, a2));
            il.add(t2c);
            il.add(fNew(new Object[]{INTEGER}, new Object[]{THROWABLE}));
            il.add(new InsnNode(POP));

            il.add(a2);
            il.add(fNew(new Object[]{INTEGER}, new Object[]{}));
            il.add(t3s);
            il.add(new FieldInsnNode(GETSTATIC, RENDER_THREAD_HANDLER, "INSTANCE", "L" + RENDER_THREAD_HANDLER + ";"));
            il.add(new LdcInsnNode("Oalgo disconnect texture release"));
            il.add(new FieldInsnNode(GETSTATIC, RELEASE_TASK, "INSTANCE", "L" + RELEASE_TASK + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RENDER_THREAD_HANDLER, "queueRunningOnRenderThread",
                "(L" + STRING + ";L" + RUNNABLE + ";)V", false));
            il.add(t3e);
            il.add(new JumpInsnNode(GOTO, done));
            il.add(t3c);
            il.add(fNew(new Object[]{INTEGER}, new Object[]{THROWABLE}));
            il.add(new InsnNode(POP));

            il.add(done);
            il.add(fNew(new Object[]{INTEGER}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Hook 1: right after oldWorld.close() inside setDhWorld, bump ThreadWorldGenParams epoch
        int closeHooked = 0;
        int clearHooked = 0;
        for (AbstractInsnNode n = setWorld.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == INVOKEVIRTUAL
                        && "com/seibel/distanthorizons/core/world/AbstractDhWorld".equals(mi.owner)
                        && "close".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    setWorld.instructions.insert(mi, new MethodInsnNode(
                        INVOKESTATIC, THREAD_WG_PARAMS, "oalgo$bumpEpoch", "()V", false));
                    closeHooked++;
                } else if (mi.getOpcode() == INVOKEVIRTUAL
                        && BLOCK_RENDER_REGISTRY.equals(mi.owner)
                        && "clear".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    // Invoke oalgo$onWorldCleanup(MC_RENDER != null) right after BlockRenderRegistry.INSTANCE.clear()
                    // (which is after ThreadPoolUtil.shutdownThreadPools() and before System.gc()!)
                    // Use a static helper oalgo$onWorldDisconnect() so we add ZERO branch/frame in setDhWorld!
                    setWorld.instructions.insert(mi, new MethodInsnNode(
                        INVOKESTATIC, SHARED_API, "oalgo$onWorldDisconnect", "()V", false));
                    clearHooked++;
                }
            }
        }
        if (closeHooked != 1 || clearHooked != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: SharedApi.setDhWorld closeHooked=" + closeHooked + " clearHooked=" + clearHooked);
        }

        // Add private static void oalgo$onWorldDisconnect() { oalgo$onWorldCleanup(MC_RENDER != null); }
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$onWorldDisconnect", "()V", null, null);
            LabelNode isNull = new LabelNode();
            LabelNode callIt = new LabelNode();
            InsnList il = m.instructions;
            il.add(new FieldInsnNode(GETSTATIC, SHARED_API, "MC_RENDER",
                "Lcom/seibel/distanthorizons/core/wrapperInterfaces/minecraft/IMinecraftRenderWrapper;"));
            il.add(new JumpInsnNode(IFNULL, isNull));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, callIt));
            il.add(isNull);
            il.add(fNew(new Object[]{}, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(callIt);
            il.add(fNew(new Object[]{}, new Object[]{INTEGER}));
            il.add(new MethodInsnNode(INVOKESTATIC, SHARED_API, "oalgo$onWorldCleanup", "(Z)V", false));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
    }

    // =========================================================================
    // 18. AbstractDhLevel (M-11)
    // =========================================================================
    static void patchAbstractDhLevel(ClassNode cn) {
        MethodNode close = reqMethod(cn, "close", "()V");
        if (!hasField(cn, "delayedBeaconSaveCache", "L" + DELAYED_BEACON_CACHE + ";")
                || !hasField(cn, "updatedChunkPosSetBySectionPos", "L" + CHM + ";")
                || !hasField(cn, "updatedChunkHashesByChunkPos", "L" + CHM + ";")) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing fields on AbstractDhLevel");
        }

        // private void oalgo$closeDelayedBeacon()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "oalgo$closeDelayedBeacon", "()V", null, null);
            LabelNode ts = new LabelNode(), te = new LabelNode(), tc = new LabelNode(), done = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(ts, te, tc, THROWABLE));
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABSTRACT_DH_LEVEL, "delayedBeaconSaveCache", "L" + DELAYED_BEACON_CACHE + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, done));
            il.add(ts);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DELAYED_BEACON_CACHE, "close", "()V", false));
            il.add(te);
            il.add(new JumpInsnNode(GOTO, done));
            il.add(tc);
            il.add(fNew(new Object[]{ABSTRACT_DH_LEVEL, DELAYED_BEACON_CACHE}, new Object[]{THROWABLE}));
            il.add(new InsnNode(POP));
            il.add(done);
            il.add(fNew(new Object[]{ABSTRACT_DH_LEVEL, DELAYED_BEACON_CACHE}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // private void oalgo$clearUpdatedChunkMaps()
        {
            MethodNode m = new MethodNode(ACC_PRIVATE, "oalgo$clearUpdatedChunkMaps", "()V", null, null);
            LabelNode c2 = new LabelNode(), done = new LabelNode();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABSTRACT_DH_LEVEL, "updatedChunkPosSetBySectionPos", "L" + CHM + ";"));
            il.add(new InsnNode(DUP));
            il.add(new JumpInsnNode(IFNULL, c2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(new JumpInsnNode(GOTO, done));
            il.add(c2);
            il.add(fNew(new Object[]{ABSTRACT_DH_LEVEL}, new Object[]{CHM}));
            il.add(new InsnNode(POP));
            il.add(done);
            il.add(fNew(new Object[]{ABSTRACT_DH_LEVEL}, new Object[]{}));

            LabelNode done2 = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ABSTRACT_DH_LEVEL, "updatedChunkHashesByChunkPos", "L" + CHM + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, done2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "clear", "()V", false));
            il.add(done2);
            il.add(fNew(new Object[]{ABSTRACT_DH_LEVEL, CHM}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        // Call oalgo$closeDelayedBeacon() at entry of close() (before beaconBeamRepo.close())
        InsnList head = new InsnList();
        head.add(new VarInsnNode(ALOAD, 0));
        head.add(new MethodInsnNode(INVOKESPECIAL, ABSTRACT_DH_LEVEL, "oalgo$closeDelayedBeacon", "()V", false));
        close.instructions.insert(head);

        // Call oalgo$clearUpdatedChunkMaps() before RETURN (after delayedFullDataSourceSaveCache.close())
        insertBeforeAllReturns(close, RETURN, () -> {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, ABSTRACT_DH_LEVEL, "oalgo$clearUpdatedChunkMaps", "()V", false));
            return il;
        });

        addMarker(cn);
    }

    // =========================================================================
    // 19. AbstractDhRepo (M-15)
    // =========================================================================
    static void patchAbstractDhRepo(ClassNode cn) {
        // Verify prior anchors
        reqMethod(cn, "oalgo$waitOpenClosables", "()V");
        MethodNode close = reqMethod(cn, "close", "()V");

        // 1. Widen per-connection close catch from java/sql/SQLException to java/lang/Exception
        int sqlTcbWidened = 0;
        for (TryCatchBlockNode tcb : close.tryCatchBlocks) {
            if ("java/sql/SQLException".equals(tcb.type)) {
                tcb.type = EXCEPTION;
                sqlTcbWidened++;
                // Update F_NEW stack frame right after handler label
                for (AbstractInsnNode n = tcb.handler.getNext(); n != null; n = n.getNext()) {
                    if (n instanceof FrameNode fn) {
                        if (fn.stack != null) {
                            for (int i = 0; i < fn.stack.size(); i++) {
                                if ("java/sql/SQLException".equals(fn.stack.get(i))) {
                                    fn.stack.set(i, EXCEPTION);
                                }
                            }
                        }
                        break;
                    }
                    if (!isMeta(n)) break;
                }
            }
        }
        if (sqlTcbWidened != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 1 SQLException handler in AbstractDhRepo.close, got " + sqlTcbWidened);
        }
        for (AbstractInsnNode n = close.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "java/sql/SQLException".equals(mi.owner)
                    && "getMessage".equals(mi.name)
                    && "()Ljava/lang/String;".equals(mi.desc)) {
                mi.owner = EXCEPTION;
            }
        }

        // 2. Guarantee ACTIVE_CONNECTION_STRINGS_BY_REPO.remove(this) runs on any throw via outer finally handler
        FieldInsnNode activeMapGet = null;
        for (AbstractInsnNode n = close.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && ABSTRACT_DH_REPO.equals(fi.owner)
                    && "ACTIVE_CONNECTION_STRINGS_BY_REPO".equals(fi.name)) {
                activeMapGet = fi;
            }
        }
        if (activeMapGet == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing ACTIVE_CONNECTION_STRINGS_BY_REPO in AbstractDhRepo.close");
        }

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode finallyThrow = new LabelNode();

        close.instructions.insert(tryStart);
        // Place tryEnd right before the label/frame preceding activeMapGet (or right before activeMapGet if no label)
        AbstractInsnNode anchor = activeMapGet;
        while (anchor.getPrevious() != null && isMeta(anchor.getPrevious())) {
            anchor = anchor.getPrevious();
        }
        close.instructions.insertBefore(anchor, tryEnd);

        InsnList tail = new InsnList();
        tail.add(finallyThrow);
        tail.add(fNew(new Object[]{ABSTRACT_DH_REPO}, new Object[]{THROWABLE}));
        tail.add(new VarInsnNode(ASTORE, 1));
        tail.add(new FieldInsnNode(GETSTATIC, ABSTRACT_DH_REPO, "ACTIVE_CONNECTION_STRINGS_BY_REPO", "L" + CHM + ";"));
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "remove", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
        tail.add(new InsnNode(POP));
        tail.add(new VarInsnNode(ALOAD, 1));
        tail.add(new InsnNode(ATHROW));
        close.instructions.add(tail);
        close.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, finallyThrow, null));

        addMarker(cn);
    }

    // =========================================================================
    // 20-22. DhClientWorld / DhClientServerWorld / AbstractDhServerWorld (M-14)
    // =========================================================================
    static void patchLevelShutdownDaemon(ClassNode cn, String methodName) {
        MethodNode m = reqMethod(cn, methodName, "()V");
        int patched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "level shutdown".equals(ldc.cst)) {
                AbstractInsnNode cur = ldc.getNext();
                for (int steps = 0; cur != null && steps < 12; steps++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && mi.getOpcode() == INVOKEVIRTUAL
                            && THREAD.equals(mi.owner)
                            && "start".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        InsnList il = new InsnList();
                        il.add(new InsnNode(DUP));
                        il.add(new InsnNode(ICONST_1));
                        il.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "setDaemon", "(Z)V", false));
                        m.instructions.insertBefore(mi, il);
                        patched++;
                        break;
                    }
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 1 'level shutdown' Thread.start() in "
                + cn.name + "." + methodName + ", got " + patched);
        }
        addMarker(cn);
    }

    static int processClass(Path inDir, Path outDir, String relPath, boolean apply, ClassPatcher patcher) throws Exception {
        Path inFile = inDir.resolve(relPath);
        if (!Files.isRegularFile(inFile)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing class " + relPath);
        }
        ClassNode cn = readExpanded(Files.readAllBytes(inFile));
        if (hasField(cn, MARKER, "Z")) {
            return 0;
        }
        if (!apply) {
            System.out.println("PENDING " + relPath);
            return 1;
        }
        patcher.patch(cn);
        byte[] outBytes = writeAndVerify(cn);
        Path outFile = outDir.resolve(relPath);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, outBytes);
        System.out.println("PATCHED " + relPath);
        return 1;
    }

    static int processNewHelper(Path inDir, Path outDir, boolean apply) throws Exception {
        String relPath = RELEASE_TASK + ".class";
        Path inFile = inDir.resolve(relPath);
        if (Files.isRegularFile(inFile)) {
            ClassNode cn = readExpanded(Files.readAllBytes(inFile));
            if (hasField(cn, MARKER, "Z")) {
                return 0;
            }
        }
        if (!apply) {
            System.out.println("PENDING " + relPath);
            return 1;
        }
        byte[] outBytes = buildReleaseTaskClass();
        Path outFile = outDir.resolve(relPath);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, outBytes);
        System.out.println("ADDED " + relPath);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchDhMemLeaks <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean apply;
        if ("apply".equals(args[0])) {
            apply = true;
        } else if ("check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += processNewHelper(inDir, outDir, apply);
        pending += processClass(inDir, outDir, CLIENT_WORLDGEN + ".class", apply, PatchDhMemLeaks::patchClientWorldgen);
        pending += processClass(inDir, outDir, BIOME_SURFACES + ".class", apply, PatchDhMemLeaks::patchBiomeSurfaces);
        pending += processClass(inDir, outDir, BIOME_TREES + ".class", apply, PatchDhMemLeaks::patchBiomeTrees);
        pending += processClass(inDir, outDir, WORLD_UNLOAD_CLEANUP + ".class", apply, PatchDhMemLeaks::patchWorldUnloadCleanup);
        pending += processClass(inDir, outDir, SEEDGEN_CLIENT + ".class", apply, PatchDhMemLeaks::patchSeedGenClient);
        pending += processClass(inDir, outDir, DURABLE_SAVE_GUARD + ".class", apply, PatchDhMemLeaks::patchDurableSaveGuard);
        pending += processClass(inDir, outDir, SEED_WORLD_GEN + ".class", apply, PatchDhMemLeaks::patchSeedWorldGenerator);
        pending += processClass(inDir, outDir, LOD_RENDERER + ".class", apply, PatchDhMemLeaks::patchLodRenderer);
        pending += processClass(inDir, outDir, DH_API_RENDER_PROXY + ".class", apply, PatchDhMemLeaks::patchDhApiRenderProxy);
        pending += processClass(inDir, outDir, ATLAS_UPLOAD_HANDLER + ".class", apply, PatchDhMemLeaks::patchAtlasUploadHandler);
        pending += processClass(inDir, outDir, PHANTOM_POOL + ".class", apply, PatchDhMemLeaks::patchPhantomArrayListPool);
        pending += processClass(inDir, outDir, ABSTRACT_TINT_GETTER + ".class", apply, PatchDhMemLeaks::patchAbstractDhTintGetter);
        pending += processClass(inDir, outDir, THREAD_WG_PARAMS + ".class", apply, PatchDhMemLeaks::patchThreadWorldGenParams);
        pending += processClass(inDir, outDir, RATE_LIMITED_TPE + ".class", apply, PatchDhMemLeaks::patchRateLimitedTpe);
        pending += processClass(inDir, outDir, THREAD_POOL_UTIL + ".class", apply, PatchDhMemLeaks::patchThreadPoolUtil);
        pending += processClass(inDir, outDir, DH_THREAD_FACTORY + ".class", apply, PatchDhMemLeaks::patchDhThreadFactory);
        pending += processClass(inDir, outDir, SHARED_API + ".class", apply, PatchDhMemLeaks::patchSharedApi);
        pending += processClass(inDir, outDir, ABSTRACT_DH_LEVEL + ".class", apply, PatchDhMemLeaks::patchAbstractDhLevel);
        pending += processClass(inDir, outDir, ABSTRACT_DH_REPO + ".class", apply, PatchDhMemLeaks::patchAbstractDhRepo);
        pending += processClass(inDir, outDir, DH_CLIENT_WORLD + ".class", apply, cn -> patchLevelShutdownDaemon(cn, "oalgo$closeImpl"));
        pending += processClass(inDir, outDir, DH_CLIENT_SERVER_WORLD + ".class", apply, cn -> patchLevelShutdownDaemon(cn, "close"));
        pending += processClass(inDir, outDir, ABSTRACT_DH_SERVER_WORLD + ".class", apply, cn -> patchLevelShutdownDaemon(cn, "close"));

        System.out.println("SUMMARY pending=" + pending);
        if (!apply) {
            System.exit(pending == 0 ? 0 : 1);
        }
    }
}
"""


def check_class_binary(data: bytes, rel_name: str) -> None:
    """Validate raw JVM classfile major <= 69 and zero duplicate (name, desc) fields/methods."""
    if len(data) < 24 or data[:4] != b"\xca\xfe\xba\xbe":
        raise RuntimeError(f"INVALID_CLASS_MAGIC: {rel_name}")
    _minor, major, cp_count = struct.unpack_from(">HHH", data, 4)
    if major > MAX_ALLOWED_MAJOR:
        raise RuntimeError(f"CLASS_MAJOR_TOO_HIGH: {rel_name} major={major} > {MAX_ALLOWED_MAJOR}")
    pos = 10
    utf8: dict[int, str] = {}
    idx = 1
    while idx < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:
            ln = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            utf8[idx] = data[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif tag in (3, 4):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            idx += 1
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag == 15:
            pos += 3
        else:
            raise RuntimeError(f"UNKNOWN_CP_TAG_{tag}: {rel_name}")
        idx += 1
    pos += 6
    iface_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2 + iface_count * 2
    for kind in ("field", "method"):
        count = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        seen: set[tuple[str, str]] = set()
        for _ in range(count):
            _acc, n_idx, d_idx, acnt = struct.unpack_from(">HHHH", data, pos)
            pos += 8
            key = (utf8.get(n_idx, f"#{n_idx}"), utf8.get(d_idx, f"#{d_idx}"))
            if key in seen:
                raise RuntimeError(f"DUPLICATE_{kind.upper()}: {rel_name} -> {key[0]}{key[1]}")
            seen.add(key)
            for _ in range(acnt):
                _an, alen = struct.unpack_from(">HI", data, pos)
                pos += 6 + alen


def rewrite_jar_canonical(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar in canonical sorted order matching Wave 9 bit-identical format."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        entries: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zin:
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in entries:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                entries[name] = zin.read(info)
        for name, data in replacements.items():
            check_class_binary(data, name)
            entries[name] = data

        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries):
                data = entries[name]
                out_info = zipfile.ZipInfo(name, date_time=CANONICAL_ZIP_TIME)
                out_info.create_system = 0
                out_info.external_attr = 0
                out_info.extra = b""
                lower = name.lower()
                is_jij = lower.startswith("meta-inf/jarjar/") and lower.endswith(".jar")
                is_dir = name.endswith("/")
                if is_dir or is_jij:
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data, compress_type=out_info.compress_type)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_target_jar(args: argparse.Namespace) -> Path:
    if args.jar:
        p = Path(args.jar)
        if not p.is_file():
            raise FileNotFoundError(f"Target JAR not found: {p}")
        return p
    if args.mods:
        m = Path(args.mods)
        if m.is_file():
            return m
        cand = m / DH_SUITE_JAR
        if cand.is_file():
            return cand
        matches = sorted(m.glob("DistantHorizons-Suite-*.jar"))
        if matches:
            return matches[0]
        raise FileNotFoundError(f"Could not locate {DH_SUITE_JAR} in {m}")
    if args.target:
        t = Path(args.target)
        if t.is_file():
            return t
        if t.is_dir():
            cand = t / DH_SUITE_JAR
            if cand.is_file():
                return cand
            matches = sorted(t.glob("DistantHorizons-Suite-*.jar"))
            if matches:
                return matches[0]
        raise FileNotFoundError(f"Could not locate {DH_SUITE_JAR} at {t}")
    raise ValueError("Provide a target path via --jar, --mods, or positional argument.")


def run_patcher(jar_path: Path, apply: bool, asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="w09_dh_mem_") as td:
        root = Path(td)
        in_dir = root / "in"
        out_dir = root / "out"
        cls_dir = root / "cls"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()

        src_file = root / "PatchDhMemLeaks.java"
        src_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")

        comp = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(cls_dir), str(src_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if comp.returncode != 0:
            sys.stderr.write(f"javac failed (rc={comp.returncode}):\n{comp.stderr}\n{comp.stdout}\n")
            return 2

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [rel for rel in EXISTING_TARGETS if rel not in names]
            if missing:
                sys.stderr.write(f"PRECONDITION_MISMATCH: missing {len(missing)} class(es) in {jar_path.name}: {missing[:5]}\n")
                return 2
            for rel in EXISTING_TARGETS:
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            if NEW_HELPER_CLASS in names:
                dest = in_dir / NEW_HELPER_CLASS
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(NEW_HELPER_CLASS))

        mode = "apply" if apply else "check"
        run = subprocess.run(
            [java, "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "PatchDhMemLeaks", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)

        if not apply:
            if run.returncode == 0:
                print(f"PATCHED {jar_path.name} (sha256={sha256_file(jar_path)})")
                return 0
            if run.returncode == 1:
                print(f"UNPATCHED {jar_path.name}")
                return 1
            return 2

        if run.returncode != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if not replacements:
            print(f"ALREADY_PATCHED {jar_path.name} (sha256={sha256_file(jar_path)})")
            return 0

        rewrite_jar_canonical(jar_path, replacements)
        print(f"APPLIED {jar_path.name} (updated={len(replacements)}, sha256={sha256_file(jar_path)})")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0=patched, 1=pending, 2=error)")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically (idempotent)")
    parser.add_argument("--jar", type=Path, default=None, help="Explicit path to DistantHorizons-Suite-26.4.jar")
    parser.add_argument("--mods", type=Path, default=None, help="Mods folder containing DistantHorizons-Suite-26.4.jar")
    parser.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("target", nargs="?", type=Path, default=None, help="Optional positional JAR or mods directory")
    args = parser.parse_args()

    try:
        jar_path = resolve_target_jar(args)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    try:
        return run_patcher(jar_path, apply=args.apply, asm_dir=args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
